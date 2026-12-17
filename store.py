import os, sqlite3, uuid, json, time, io
from contextlib import contextmanager
from pathlib import Path
from functools import lru_cache

PG = os.getenv("DATABASE_URL")
VERCEL = bool(os.getenv("VERCEL"))
DATA = Path(os.getenv("DATA") or ("/tmp/tarjuman_data" if VERCEL else "data"))
DATA.mkdir(parents=True, exist_ok=True)


def uid():
    return uuid.uuid4().hex


def js(x):
    return json.dumps(x, ensure_ascii=False)


@contextmanager
def db():
    if PG:
        import psycopg
        from psycopg.rows import dict_row

        c = psycopg.connect(PG, row_factory=dict_row)
    else:
        c = sqlite3.connect(DATA / "app.db", timeout=20)
        c.row_factory = sqlite3.Row
    try:
        yield lambda q, *a: c.execute(q.replace("?", "%s") if PG else q, a)
        c.commit()
    finally:
        c.close()


def run(q, *a):
    with db() as sql:
        r = sql(q, *a)
        return [dict(x) for x in r.fetchall()] if r.description else []


def first(q, *a):
    return next(iter(run(q, *a)), None)


def reclaim_storage(aggressive: bool = False):
    """Remove stale temporary upload chunks / pdf2word blobs and vacuum Postgres."""
    if not PG or os.getenv("S3_HOST"):
        return
    try:
        import psycopg

        with psycopg.connect(PG, autocommit=True) as c:
            c.execute("delete from files where id like 'chunk_%' or id like 'p2w_%'")
            if aggressive:
                c.execute(
                    "delete from files where id not in (select id from books) and id not in (select id from volumes)"
                )
                c.execute(
                    "delete from files where length(data) > 2097152 and id in (select id from books where status in ('ready','review','failed'))"
                )
            c.execute("vacuum (full) files")
    except Exception:
        try:
            import psycopg

            with psycopg.connect(PG, autocommit=True) as c:
                c.execute("delete from files where id like 'chunk_%' or id like 'p2w_%'")
                c.execute("vacuum files")
        except Exception:
            pass


def init():
    with db() as sql:
        if PG:
            sql("create extension if not exists vector")
        for schema in [
            "users(id text primary key,email text unique,hash text)",
            "sessions(token text primary key,owner text,expires bigint)",
            "books(id text primary key,owner text,title text,author text,genre text,ext text,status text,stamp bigint)",
            "style_profiles(book text primary key references books(id) on delete cascade,body text)",
            "pages(id text primary key,book text references books on delete cascade,num int,raw text,body text,confidence int,approved int)",
            "chunks(id text primary key,book text references books on delete cascade,page int,chapter text,body text,embedding "
            + ("vector(384)" if PG else "text")
            + ")",
            "volumes(id text primary key,owner text,title text,ext text,options text,total int,words int,finished int,stamp bigint)",
            "sections(volume text references volumes on delete cascade,seq int,page int,chapter text,source text,confidence int,result text,primary key(volume,seq))",
            "jobs(id text primary key,owner text,kind text,status text,progress int,error text,result text,stamp bigint)",
            "pairs(id text primary key,owner text,kind text,source text,target text,lang text,book text)",
            "translations(id text primary key,owner text,body text,stamp bigint)",
            "files(id text primary key,data bytea)" if PG else "files(id text primary key,data blob)",
        ]:
            sql("create table if not exists " + schema)
        if PG:
            sql(
                "create index if not exists hnsw_chunks on chunks using hnsw (embedding vector_cosine_ops)"
            )
        for table in ("books", "jobs", "pairs", "translations"):
            sql(f"create index if not exists {table}_owner on {table}(owner)")


@lru_cache
def storage():
    from minio import Minio

    m = Minio(
        os.environ["S3_HOST"],
        os.environ["S3_USER"],
        os.environ["S3_PASSWORD"],
        secure=False,
    )
    if not m.bucket_exists("books"):
        m.make_bucket("books")
    return m


def file(key, op="get", data=None):
    if os.getenv("S3_HOST"):
        m = storage()
        if op == "put":
            m.put_object("books", key, io.BytesIO(data), len(data))
        elif op == "delete":
            m.remove_object("books", key)
        else:
            r = m.get_object("books", key)
            try:
                return r.read()
            finally:
                r.close()
                r.release_conn()
    elif PG:
        if op == "put":
            try:
                run(
                    "insert into files(id,data) values(?,?) on conflict(id) do update set data=excluded.data",
                    key,
                    data,
                )
            except Exception as e:
                if "DiskFull" in type(e).__name__ or "1024 MB" in str(e) or "size limit" in str(e):
                    reclaim_storage(aggressive=True)
                    run(
                        "insert into files(id,data) values(?,?) on conflict(id) do update set data=excluded.data",
                        key,
                        data,
                    )
                else:
                    raise
        elif op == "delete":
            run("delete from files where id=?", key)
        else:
            row = first("select data from files where id=?", key)
            return bytes(row["data"]) if row else b""
    else:
        p = DATA / key
        if op == "put":
            p.write_bytes(data)
        elif op == "delete":
            p.unlink(missing_ok=True)
        else:
            return p.read_bytes()


def put_chunk(owner: str, upload_id: str, index: int, data: bytes):
    if not upload_id.isalnum() or len(upload_id) > 64:
        raise ValueError("invalid upload_id")
    file(f"chunk_{owner}_{upload_id}_{index}", "put", data)


def stream_chunks_to_file(
    owner: str, upload_id: str, total: int, dest: Path, delete_chunks: bool = True
) -> int:
    if not upload_id.isalnum() or len(upload_id) > 64 or not (0 < total <= 110):
        raise ValueError("invalid chunked upload")
    keys = [f"chunk_{owner}_{upload_id}_{i}" for i in range(total)]
    written = 0
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "wb") as f:
        if PG and not os.getenv("S3_HOST"):
            with db() as sql:
                for k in keys:
                    r = sql("select data from files where id=?", k).fetchone()
                    if r and r["data"]:
                        b = bytes(r["data"])
                        f.write(b)
                        written += len(b)
                        del b
                    if delete_chunks:
                        sql("delete from files where id=?", k)
        else:
            for k in keys:
                b = file(k)
                f.write(b)
                written += len(b)
                del b
                if delete_chunks:
                    file(k, "delete")
    return written


def delete_chunks(owner: str, upload_id: str, total: int):
    if not upload_id or not upload_id.isalnum() or len(upload_id) > 64:
        return
    keys = [f"chunk_{owner}_{upload_id}_{i}" for i in range(min(max(total, 0), 110))]
    if not keys:
        return
    if PG and not os.getenv("S3_HOST"):
        with db() as sql:
            for k in keys:
                sql("delete from files where id=?", k)
    else:
        for k in keys:
            file(k, "delete")


def take_chunks(owner: str, upload_id: str, total: int) -> bytes:
    if not upload_id.isalnum() or len(upload_id) > 64 or not (0 < total <= 110):
        raise ValueError("invalid chunked upload")
    tmp = DATA / f"assemble_{upload_id}.bin"
    try:
        stream_chunks_to_file(owner, upload_id, total, tmp, delete_chunks=True)
        return tmp.read_bytes()
    finally:
        tmp.unlink(missing_ok=True)
