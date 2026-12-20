import hashlib, inspect, logging, secrets, threading, re, difflib
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from typing import Literal
from fastapi import (
    FastAPI,
    Request,
    UploadFile,
    File,
    Form,
    Depends,
    HTTPException,
    APIRouter,
    Response,
)
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict
from argon2 import PasswordHasher
from docx import Document
from docx.oxml import OxmlElement
from store import *
from engine import (
    Problem,
    RateLimited,
    embed,
    clean,
    chunks,
    validate,
    extract,
    generate,
    REMOTE,
    LOCAL,
    AR,
    copied,
)
import volumes
import style_memory
import theology
import pdf2word

init()
app = FastAPI(title="ترجمان")
api = APIRouter(prefix="/api/v1")
pool = ThreadPoolExecutor(1)
limits = defaultdict(deque)
lock = threading.Lock()
if os.getenv("REDIS_URL"):
    from celery import Celery

    celery = Celery("tarjuman", broker=os.environ["REDIS_URL"])


def check(ok, msg="غير موجود", status=404):
    if not ok:
        raise HTTPException(status, msg)


def rate(k, n):
    with lock:
        q = limits[k]
        now = time.time()
        while q and q[0] < now - 60:
            q.popleft()
        check(len(q) < n, "طلبات كثيرة، حاول بعد دقيقة", 429)
        q.append(now)


@app.middleware("http")
async def guard(req: Request, call_next):
    if req.method not in ("HEAD", "GET") and req.headers.get("x-tarjuman") != "1":
        return JSONResponse({"detail": "طلب غير صالح"}, 403)
    if int(req.headers.get("content-length", "0")) > 260 * 1024**2:
        return JSONResponse({"detail": "الحد الأقصى 250 ميغابايت"}, 413)
    res = await call_next(req)
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["Referrer-Policy"] = "no-referrer"
    if req.url.path.startswith("/api"):
        res.headers["Cache-Control"] = "no-store"
    return res


@app.exception_handler(Problem)
async def problem(req, exc):
    return JSONResponse({"detail": str(exc)}, 400)


@app.exception_handler(RateLimited)
async def rate_limited(req, exc):
    return JSONResponse(
        {"detail": str(exc), "retry_after": exc.retry_after},
        429,
        headers={"Retry-After": str(int(exc.retry_after))},
    )


@app.exception_handler(Exception)
async def unhandled(req, exc):
    logging.exception("Unhandled error on %s", req.url.path)
    return JSONResponse(
        {"detail": f"خطأ داخلي ({type(exc).__name__}): {str(exc)[:180]}"},
        500,
    )


def digest(t):
    return hashlib.sha256(t.encode()).hexdigest()


def login_cookie(res, u):
    t = secrets.token_urlsafe(32)
    run("insert into sessions values(?,?,?)", digest(t), u, int(time.time()) + 604800)
    secure = os.getenv("HTTPS") == "1"
    res.set_cookie(
        "tj",
        t,
        httponly=True,
        samesite="none" if secure else "lax",
        secure=secure,
        max_age=604800,
    )
    if secure:
        res.headers["set-cookie"] += "; Partitioned"


def user(req: Request):
    row = first(
        "select owner from sessions where token=? and expires>?",
        digest(req.cookies.get("tj", "")),
        int(time.time()),
    )
    if not row and req.headers.get("x-guest"):
        row = first(
            "select owner from sessions join users on users.id=sessions.owner where users.email is null and token=? and expires>?",
            digest("guest:" + req.headers["x-guest"]),
            int(time.time()),
        )
    check(row, "انتهت الجلسة", 401)
    return row["owner"]


U = Depends(user)


class Auth(BaseModel):
    email: str = Field(default="", max_length=200)
    password: str = Field(default="", max_length=200)


@api.post("/auth/{mode}")
def auth(
    mode: Literal["guest", "login", "register", "logout"],
    body: Auth,
    req: Request,
    res: Response,
):
    if mode == "logout":
        run("delete from sessions where token=?", digest(req.cookies.get("tj", "")))
        res.delete_cookie(
            "tj",
            secure=os.getenv("HTTPS") == "1",
            samesite="none" if os.getenv("HTTPS") == "1" else "lax",
        )
        if os.getenv("HTTPS") == "1":
            res.headers["set-cookie"] += "; Partitioned"
        return
    rate(req.client.host if req.client else "guest", 20)
    u = uid()
    email = body.email.lower().strip()
    if mode == "guest":
        run("insert into users values(?,null,null)", u)
        guest = req.headers.get("x-guest", "")
        if re.fullmatch("[a-f0-9]{64}", guest):
            run(
                "insert into sessions values(?,?,?) on conflict(token) do nothing",
                digest("guest:" + guest),
                u,
                int(time.time()) + 604800,
            )
    else:
        check(
            "@" in email and len(body.password) >= 8,
            "تحقق من البريد وكلمة المرور (8 أحرف على الأقل)",
            400,
        )
        row = first("select * from users where email=?", email)
        ph = PasswordHasher()
        if mode == "register":
            check(not row, "هذا البريد مسجّل بالفعل", 409)
            run("insert into users values(?,?,?)", u, email, ph.hash(body.password))
        else:
            try:
                ph.verify(row["hash"], body.password)
                u = row["id"]
            except Exception:
                raise HTTPException(401, "بيانات الدخول غير صحيحة")
    login_cookie(res, u)
    return {"ok": True}


@api.get("/auth/me")
def me(u=U):
    return dict(
        **first("select email from users where id=?", u),
        provider="external" if REMOTE else "local" if LOCAL else "none",
    )


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class Pair(Input):
    source: str = Field(min_length=1, max_length=5000)
    target: str = Field(min_length=1, max_length=5000)
    lang: Literal["en", "es"] = "en"
    book: str = ""


class Query(Input):
    text: str = Field(min_length=1, max_length=5000)
    source_lang: Literal["en", "es"] = "en"
    book_ids: list[str] | None = Field(default=None, max_length=1000)
    top_k: int = Field(default=3, ge=1, le=25)
    style_mode: Literal["فصحى معيارية", "أدبي", "أكاديمي", "تقني", "صحفي", "مبسّط"] = (
        "فصحى معيارية"
    )
    consent: bool = False
    use_style_memory: bool = True
    christian_theology: bool = False
    book_goal: str = Field(default="", max_length=1000)


class Edit(Input):
    text: str = Field(min_length=1, max_length=1_500_000)


def own(table, id, u):
    row = first(f"select * from {table} where id=? and owner=?", id, u)
    check(row)
    return row


def progress(j, p):
    run("update jobs set progress=?,status=? where id=?", p, "running", j)


def index(b, j):
    rows = run("select * from pages where book=? order by num", b)
    chapter = ""
    n = 0
    pending = False
    run("delete from chunks where book=?", b)
    for i, r in enumerate(rows):
        if not r["approved"]:
            pending = True
            continue
        match = re.search(r"^(?:الفصل|الباب) [^\n]{1,90}", r["body"], re.M)
        if match:
            chapter = match.group()
        parts = list(chunks(r["body"]))
        for a in range(0, len(parts), 6):
            batch = parts[a : a + 6]
            vectors = embed(batch)
            with db() as sql:
                for t, v in zip(batch, vectors):
                    sql(
                        "insert into chunks values(?,?,?,?,?,?)",
                        uid(),
                        b,
                        r["num"],
                        chapter,
                        t,
                        js([round(float(x), 7) for x in v]),
                    )
                    n += 1
        progress(j, 40 + int(58 * (i + 1) / len(rows)))
    if not n and not pending:
        raise Problem("لم نجد نصًا عربيًا للفهرسة")
    style_memory.rebuild(b, rows)
    run("update books set status=? where id=?", "review" if pending else "ready", b)
    return b


def ingest(b, j, u):
    info = own("books", b, u)
    data = file(b)
    for i, (raw, conf, total) in enumerate(extract(data, info["ext"])):
        t = clean(raw)
        accepted = int(
            conf is None
            and bool(re.search(AR, t))
            and len(re.findall(r"\b(?:يف|نم|ىلع|ىلإ)\b", t)) < 3
        )
        run(
            "insert into pages values(?,?,?,?,?,?,?)",
            uid(),
            b,
            i + 1,
            raw.replace("\x00", ""),
            t,
            conf,
            accepted,
        )
        progress(j, 1 + int(38 * (i + 1) / total))
    res = index(b, j)
    if PG and not os.getenv("S3_HOST") and len(data) > 2 * 1024 * 1024:
        file(b, "delete")
    return res


def retrieve(q, u):
    ids = [
        x["id"]
        for x in run(
            "select id from books where owner=? and status in (?,?)",
            u,
            "ready",
            "review",
        )
        if q.book_ids is None or x["id"] in q.book_ids
    ]
    if not ids:
        return []
    v = embed([q.text], True)[0]
    params = [js([float(x) for x in v])] if PG else []
    score = "1-(c.embedding <=> ?::vector) as score" if PG else "c.embedding"
    sql = f"select c.id,c.body as text,c.page,c.chapter,c.book as book_id,b.title,b.author,b.genre,{score} from chunks c join books b on b.id=c.book where b.owner=? and c.book in ({','.join('?' for _ in ids)})"
    rows = run(sql + (" order by score desc limit 60" if PG else ""), *params, u, *ids)
    if not PG:
        for r in rows:
            r["score"] = float(sum(a * b for a, b in zip(v, json.loads(r.pop("embedding")))))
        rows.sort(key=lambda r: -r["score"])
    min_score = float(os.getenv("MIN_SCORE", "0.68"))
    eligible = []
    seen = set()
    for r in rows:
        if r["text"] not in seen and r["score"] >= min_score:
            eligible.append(r)
            seen.add(r["text"])
    if len(ids) == 1 or q.top_k < 3:
        return eligible[: q.top_k]
    per_book_cap = max(2, (q.top_k + len(ids) - 1) // len(ids) + 1)
    out = []
    used_ids = set()
    per_book = defaultdict(int)
    for r in eligible:
        if per_book[r["book_id"]] < per_book_cap:
            out.append(r)
            used_ids.add(r["id"])
            per_book[r["book_id"]] += 1
            if len(out) >= q.top_k:
                return out
    for r in eligible:
        if r["id"] not in used_ids:
            out.append(r)
            if len(out) >= q.top_k:
                break
    return out


@api.post("/retrieve")
def search(q: Query, u=U):
    rate("r" + u, 60)
    return retrieve(q, u)


def translate(q, u, j, book_goal=None, continuity=None):
    linked = []
    guide = None
    if q.book_ids != []:
        profiles = style_memory.available(u)
        if q.book_ids is None:
            q.book_ids = list(profiles)
        elif not j and any(i not in profiles for i in q.book_ids):
            raise Problem("مرجع مرتبط بالكتاب لم يعد متاحًا. حدّث الربط قبل الاستئناف.")
        if q.use_style_memory:
            linked = [profiles[i] for i in q.book_ids if i in profiles]
    pairs = run("select * from pairs where owner=? and lang=?", u, q.source_lang)
    terms = {}
    fuzzy = []
    exact = None
    exact_book = None
    notes = []
    scope = {}
    for p in sorted(pairs, key=lambda x: bool(x["book"])):
        if p["book"] and p["book"] not in (q.book_ids or []):
            continue
        s = p["source"]
        t = p["target"]
        if p["kind"] == "glossary" and re.search(
            r"(?<!\w)" + re.escape(s) + r"(?!\w)", q.text, re.I
        ):
            if s in terms and scope[s] and terms[s] != t:
                raise Problem("تعارض المصطلح بين الكتب: " + s)
            terms[s] = t
            scope[s] = p["book"]
        if p["kind"] == "tm":
            if s.casefold() == q.text.casefold():
                if exact_book and p["book"] and exact != t:
                    raise Problem(
                        "تعارض ترجمتين معتمدتين بين المراجع. اختر مرجعًا واحدًا."
                    )
                exact = t
                exact_book = p["book"]
            else:
                ratio = difflib.SequenceMatcher(None, s.lower(), q.text.lower()).ratio()
                if ratio > 0.75:
                    fuzzy.append((ratio, s, t))
    memory = {s: t for _, s, t in sorted(fuzzy, key=lambda x: -x[0])[:3]}
    if j:
        progress(j, 25)
    refs = []
    hints = (
        theology.analyze(q.text, q.source_lang, terms, [])
        if q.christian_theology
        else None
    )
    cite_hints = hints if hints else {"terms": [], "citations": theology.references(q.text)}
    direct = theology.direct(q.text, cite_hints) if not terms else None
    if exact and all(v in exact for v in terms.values()):
        out = exact
        memory = {q.text: out}
        model = "TM"
    elif any(k.casefold() == q.text.casefold() for k in terms):
        out = next(t for k, t in terms.items() if k.casefold() == q.text.casefold())
        model = "Glossary"
        memory = {}
    elif direct and not (
        hints and q.book_ids != [] and any(t["variants"] for t in hints["terms"])
    ):
        model = "المعجم الكتابي"
        out = direct
        memory = {}
    else:
        refs = retrieve(q, u)
        if j:
            progress(j, 55)
        model = os.getenv("LLM_MODEL") if REMOTE else "Qwen local"
        guide = style_memory.guide(linked, q.text)
        source, suffix = q.text, ""
        kwargs = {}
        if guide:
            kwargs["style_guide"] = guide
        effective_goal = (book_goal or q.book_goal or "").strip()
        if effective_goal:
            kwargs["book_goal"] = effective_goal
        if continuity:
            kwargs["continuity"] = continuity
        if hints:
            hints = theology.analyze(q.text, q.source_lang, terms, refs)
            cite_hints = hints
            source, suffix = theology.citation_suffix(q.text, cite_hints)
            source = theology.replace_citations(source, cite_hints["citations"])
            kwargs["theological_context"] = theology.instruction(
                {
                    **hints,
                    "citations": hints["citations"][:-1]
                    if suffix
                    else hints["citations"],
                }
            )
        elif cite_hints["citations"]:
            source, suffix = theology.citation_suffix(q.text, cite_hints)
            source = theology.replace_citations(source, cite_hints["citations"])
            remaining = cite_hints["citations"][:-1] if suffix else cite_hints["citations"]
            if remaining:
                kwargs["theological_context"] = theology.citation_instruction(remaining)
        rendered = theology.direct(source, cite_hints) if not terms else None
        if rendered:
            out = rendered + suffix
            model = "المعجم الكتابي"
            memory = {}
            guide = None
            refs = (
                [
                    r
                    for r in refs
                    if any(x["chunk_id"] == r["id"] for x in hints["terms"])
                ]
                if hints
                else []
            )
        else:
            if REMOTE and not q.consent:
                raise Problem("تتطلب الترجمة الخارجية موافقتك على إرسال النص والمراجع")
            sig = inspect.signature(generate)
            accepts_var = any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
            )
            call_kwargs = (
                kwargs
                if accepts_var
                else {k: v for k, v in kwargs.items() if k in sig.parameters}
            )
            draft = generate(
                source, q.source_lang, q.style_mode, refs, terms, memory, **call_kwargs
            )
            if hints and not REMOTE:
                notes.append(
                    "هذه مسودة نموذج محلي. راجع المعنى اللاهوتي والنفي والأعداد قبل الاعتماد."
                )
            out = draft.translation + suffix
            notes.extend(draft.notes)
    if cite_hints["citations"] or hints:
        notes.extend(theology.check_output(cite_hints, out))
    for s, t in terms.items():
        if clean(t, True) not in clean(out, True):
            notes.append("راجع المصطلح: " + s + " ← " + t)
    if re.findall("[0-9]+", clean(q.text)) != re.findall("[0-9]+", clean(out)):
        notes.append("تحقق من تطابق الأرقام")
    id = uid()
    result = dict(
        id=id,
        **q.model_dump(),
        translation=out,
        style_memory=guide,
        theology=hints,
        tm_book_id=exact_book if model == "TM" else None,
        retrieved_chunks=refs,
        glossary_used=terms,
        used_terms=[s for s, t in terms.items() if clean(t, True) in clean(out, True)],
        tm_used=memory,
        model=model,
        notes=notes,
        approved=False,
    )
    if not j:
        return result
    run("insert into translations values(?,?,?,?)", id, u, js(result), time.time_ns())
    return id


def work(j, u, kind, arg):
    if kind == "volume":
        return volumes.process(j, u, translate, Query, enqueue)
    try:
        progress(j, 2)
        if kind == "translation":
            res = translate(Query(**arg), u, j)
        elif kind == "book":
            res = ingest(arg, j, u)
        else:
            res = index(arg, j)
        run("update jobs set status=?,result=?,progress=100 where id=?", "done", res, j)
    except Exception as e:
        logging.error("Job %s: %s", j, type(e).__name__)
        if kind != "translation":
            run("update books set status=? where id=?", "failed", arg)
        run(
            "update jobs set status=?,error=? where id=?",
            "failed",
            str(e)
            if isinstance(e, Problem)
            else "تعذرت المعالجة، تحقق من الملف أو إعدادات النموذج وأعد المحاولة",
            j,
        )


if os.getenv("REDIS_URL"):
    task = celery.task(name="tarjuman.work", time_limit=3600)(work)


def submit(u, kind, arg):
    j = uid()
    run(
        "insert into jobs values(?,?,?,?,?,?,?,?)",
        j,
        u,
        kind,
        "queued",
        0,
        "",
        "",
        time.time_ns(),
    )
    enqueue(j, u, kind, arg)
    return {"job_id": j}


def enqueue(j, u, kind, arg):
    if os.getenv("REDIS_URL"):
        task.delay(j, u, kind, arg)
    elif VERCEL:
        work(j, u, kind, arg)
    else:
        pool.submit(work, j, u, kind, arg)


@api.post("/translate", status_code=202)
def request_translation(q: Query, u=U):
    rate(u, 30)
    return submit(u, "translation", q.model_dump())


@api.get("/jobs")
def jobs(u=U):
    return run("select * from jobs where owner=? order by stamp desc limit 100", u)


@api.get("/jobs/{id}")
def job(id: str, u=U):
    return own("jobs", id, u)


@api.post("/uploads/chunk")
def upload_chunk(
    chunk: UploadFile,
    index: int = Form(...),
    total: int = Form(...),
    upload_id: str = Form(""),
    u=U,
):
    check(0 <= index < total <= 110, "عدد الأجزاء غير صالح", 400)
    if index == 0 and not upload_id and PG and not os.getenv("S3_HOST"):
        reclaim_storage(aggressive=False)
    up = upload_id or uid()
    data = chunk.file.read(4 * 1024**2 + 1)
    check(0 < len(data) <= 4 * 1024**2, "حجم الجزء غير صالح", 400)
    put_chunk(u, up, index, data)
    return {"upload_id": up}


@api.post("/books/upload", status_code=202)
def upload(
    file_in: UploadFile | None = File(None),
    author: str = Form(""),
    genre: str = Form(""),
    title: str = Form(""),
    upload_id: str = Form(""),
    upload_chunks: int = Form(0),
    filename: str = Form(""),
    u=U,
):
    rate("b" + u, 10)
    if upload_id:
        data = take_chunks(u, upload_id, upload_chunks)
        name = Path(filename or "")
    else:
        check(file_in is not None, "اختر ملفًا للرفع", 400)
        data = file_in.file.read(250 * 1024**2 + 1)
        name = Path(file_in.filename or "")
    check(0 < len(data) <= 250 * 1024**2, "ملف فارغ أو يتجاوز 250 ميغابايت", 400)
    ext = name.suffix.lower()[1:]
    validate(data, ext)
    b = uid()
    file(b, "put", data)
    run(
        "insert into books values(?,?,?,?,?,?,?,?)",
        b,
        u,
        title or name.stem,
        author,
        genre,
        ext,
        "processing",
        time.time_ns(),
    )
    return dict(book_id=b, **submit(u, "book", b))


@api.get("/books")
def books(u=U):
    profiles = style_memory.available(u)
    rows = run(
        "select b.*,(select count(*) from chunks where book=b.id) as count from books b where owner=? order by stamp desc",
        u,
    )

    return [dict(**r, style_memory=profiles.get(r["id"])) for r in rows]


@api.get("/books/{id}")
def book(id: str, u=U):
    return dict(
        **own("books", id, u),
        pages=run(
            "select id,num,body,confidence,approved from pages where book=? order by num",
            id,
        ),
    )


@api.get("/books/{id}/preview/{page}")
def page_image(id: str, page: int, u=U):
    from PIL import Image

    book = own("books", id, u)
    check(page > 0 and book["ext"] not in ("txt", "docx"))
    data = file(id)
    if book["ext"] == "pdf":
        import pymupdf

        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            check(page <= len(pdf))
            p = pdf[page - 1]
            s = min(2, 1700 / max(p.rect.width, p.rect.height))
            pix = p.get_pixmap(matrix=pymupdf.Matrix(s, s))
            return Response(pix.tobytes("png"), media_type="image/png")
    with Image.open(io.BytesIO(data)) as img:
        img.thumbnail((1500, 1700))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "PNG")
        return Response(buf.getvalue(), media_type="image/png")


@api.patch("/books/{id}/pages/{pid}", status_code=202)
def correct(id: str, pid: str, q: Edit, u=U):
    check(own("books", id, u)["status"] != "processing", "انتظر انتهاء المعالجة", 409)
    check(first("select id from pages where id=? and book=?", pid, id))
    check(re.search(AR, q.text), "أدخل نصاً عربيًا", 400)
    run(
        "update pages set body=?,approved=1 where id=? and book=?",
        clean(q.text),
        pid,
        id,
    )
    run("update books set status=? where id=?", "processing", id)
    return submit(u, "index", id)


@api.delete("/books/{id}")
def remove(id: str, u=U):
    check(own("books", id, u)["status"] != "processing", "انتظر انتهاء المعالجة", 409)
    with db() as sql:
        for t in ["pages", "chunks", "pairs", "style_profiles"]:
            sql(f"delete from {t} where book=?", id)
        sql("delete from books where id=? and owner=?", id, u)
    file(id, "delete")
    return True


@api.get("/translations")
def history(u=U):
    return [
        json.loads(r["body"])
        for r in run(
            "select body from translations where owner=? order by stamp desc limit 100",
            u,
        )
    ]


@api.get("/translations/{id}")
def result(id: str, u=U):
    return json.loads(own("translations", id, u)["body"])


@api.patch("/translations/{id}")
def revise(id: str, q: Edit, approve: bool = False, u=U):
    r = result(id, u)
    check(
        re.search(AR, q.text) and len(q.text) <= 5000,
        "أدخل نصًا عربيًا لا يتجاوز 5000 حرف",
        400,
    )
    check(not copied(q.text, r["retrieved_chunks"]), "تطابق حرفي مع المرجع", 400)
    r.update(translation=q.text, approved=approve)
    run("update translations set body=? where id=?", js(r), id)
    if approve:
        save("tm", Pair(source=r["text"], target=q.text, lang=r["source_lang"]), u)
    return r


@api.get("/export/{id}")
def export(id: str, format: Literal["txt", "docx", "json"] = "txt", u=U):
    r = result(id, u)
    body = r["translation"]
    mime = "text/plain"
    if format == "json":
        body = js(r)
        mime = "application/json"
    if format == "docx":
        d = Document()
        p = d.add_paragraph(body)
        p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
        p.runs[0].font.rtl = True
        buf = io.BytesIO()
        d.save(buf)
        body = buf.getvalue()
        mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return Response(
        body,
        media_type=mime,
        headers={"Content-Disposition": "attachment; filename=tarjuman." + format},
    )


Kind = Literal["tm", "glossary"]


@api.get("/health")
def health():
    return first("select 1 as ok")


@api.get("/{kind}")
def pairs(kind: Kind, u=U):
    return run("select * from pairs where owner=? and kind=?", u, kind)


@api.post("/{kind}")
def save(kind: Kind, q: Pair, u=U, id: str = ""):
    check(re.search(AR, q.target), "أدخل المقابل باللغة العربية", 400)
    if q.book:
        own("books", q.book, u)
    if id:
        own("pairs", id, u)
    with db() as sql:
        sql(
            "delete from pairs where owner=? and kind=? and (id=? or (source=? and lang=? and book=?))",
            u,
            kind,
            id,
            q.source,
            q.lang,
            q.book,
        )
        sql(
            "insert into pairs values(?,?,?,?,?,?,?)",
            uid(),
            u,
            kind,
            q.source,
            q.target,
            q.lang,
            q.book,
        )
    return True


class BulkPairs(Input):
    text: str = Field(min_length=1, max_length=500000)
    lang: Literal["en", "es"] = "en"
    book: str = ""


@api.post("/{kind}/bulk")
def save_bulk(kind: Kind, q: BulkPairs, u=U):
    if q.book:
        own("books", q.book, u)
    added = 0
    skipped = 0
    rows = []
    for raw in q.text.splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = None
        for sep in ("\t", "|", "←", "="):
            if sep in line:
                left, right = line.split(sep, 1)
                parts = (left.strip(), right.strip())
                break
        if not parts and "," in line:
            left, right = line.split(",", 1)
            parts = (left.strip().strip('"'), right.strip().strip('"'))
        if not parts or not parts[0] or not parts[1] or not re.search(AR, parts[1]):
            skipped += 1
            continue
        rows.append((parts[0][:5000], parts[1][:5000]))
    if not rows:
        raise Problem("لم يُعثر على أزواج صالحة. استخدم الفاصل | أو = أو Tab، مع مقابل عربي.")
    with db() as sql:
        for src, tgt in rows:
            sql(
                "delete from pairs where owner=? and kind=? and source=? and lang=? and book=?",
                u,
                kind,
                src,
                q.lang,
                q.book,
            )
            sql(
                "insert into pairs values(?,?,?,?,?,?,?)",
                uid(),
                u,
                kind,
                src,
                tgt,
                q.lang,
                q.book,
            )
            added += 1
    return {"added": added, "skipped": skipped}


@api.delete("/{kind}/{id}")
def drop(kind: Kind, id: str, u=U):
    run("delete from pairs where owner=? and kind=? and id=?", u, kind, id)
    return True


if not os.getenv("REDIS_URL"):
    run(
        "update jobs set status='paused' where kind='volume' and status in ('queued','running','pausing')"
    )
volume_routes = APIRouter(prefix="/api/v1")
volumes.install(volume_routes, user, own, rate, Query, enqueue, check, save, Pair)
pdf2word.install(volume_routes, user, rate, check)
app.include_router(volume_routes)
app.include_router(api)
app.mount("/", StaticFiles(directory="dist", html=True, check_dir=False))
