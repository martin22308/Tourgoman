"""Source books are independent of the Arabic reference index."""

import io, json, logging, posixpath, re, zipfile, time
from urllib.parse import unquote
from lxml import etree
from docx import Document
from docx.oxml import OxmlElement
from PIL import Image
from fastapi import UploadFile, File, Form, Depends, Response
from pydantic import BaseModel, Field
from typing import Literal
from store import db, run, first, file, js, uid, Path, take_chunks
from engine import Problem, REMOTE, AR, copied, ocr, validate
import style_memory

HEADING = re.compile(
    r"^(?:chapter|part|book|section|cap[ií]tulo|parte|libro|secci[oó]n|prologue|pr[oó]logo|epilogue|ep[ií]logo|introduction|introducci[oó]n)\b.{0,95}$",
    re.I,
)
LATIN = re.compile(r"[a-zA-ZÀ-ÿ]")


def epub(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if (
            sum(x.file_size for x in z.infolist()) > 120000000
            or z.read("mimetype").strip() != b"application/epub+zip"
        ):
            raise Problem("كتاب EPUB غير صالح أو كبير جدًا")

        def xml(name):
            return etree.fromstring(
                z.read(name),
                parser=etree.XMLParser(
                    resolve_entities=False, load_dtd=False, no_network=True
                ),
            )

        path = xml("META-INF/container.xml").find(".//{*}rootfile").get("full-path")
        package = xml(path)
        items = {x.get("id"): x.get("href") for x in package.findall(".//{*}item")}
        spine = package.findall(".//{*}itemref")
        if len(spine) > 1500:
            raise Problem("عدد أقسام الكتاب يتجاوز 1500")
        for i, node in enumerate(spine, 1):
            href = unquote(items[node.get("idref")].split("#")[0])
            name = posixpath.normpath(posixpath.join(posixpath.dirname(path), href))
            body = xml(name).find(".//{*}body")
            if body is None:
                raise Problem("تعذر قراءة قسم EPUB")
            for el in body.iter():
                if not isinstance(el.tag, str):
                    continue
                tag = etree.QName(el).localname.lower()
                if tag in ("script", "style"):
                    el.clear()
                if tag in ("p", "br", "li", "h1", "h2", "h3", "div", "tr", "section"):
                    el.tail = "\n" + (el.tail or "")
            yield i, "".join(body.itertext()), None, len(spine)


def sources(data, ext, lang):
    if ext == "epub":
        yield from epub(data)
        return
    if ext == "txt":
        yield 1, data.decode("utf-8-sig"), None, 1
        return
    if ext == "docx":
        parts = []
        for block in Document(io.BytesIO(data)).iter_inner_content():
            if hasattr(block, "text"):
                parts.append(block.text)
            else:
                parts.extend(
                    " | ".join(c.text for c in row.cells) for row in block.rows
                )
        yield 1, "\n\n".join(parts), None, 1
        return
    import gc
    import os
    import tempfile
    import pymupdf

    pymupdf.TOOLS.store_maxsize = 32 * 1024 * 1024
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
        tf.write(data)
        tmp_path = tf.name
    try:
        with pymupdf.open(tmp_path) as doc:
            if doc.needs_pass or not 0 < len(doc) <= 1500:
                raise Problem("تحقق من تشفير الكتاب وعدد الصفحات (حتى 1500)")
            total = len(doc)
            for n, p in enumerate(doc, 1):
                t = p.get_text(sort=True)
                conf = None
                if (len(LATIN.findall(t)) < 30 and p.get_images()) or t.count("\ufffd") > 4:
                    scale = min(1.8, 1800 / max(p.rect.width, p.rect.height, 1))
                    pix = p.get_pixmap(
                        matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB
                    )
                    im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                    del pix
                    t, conf = ocr(im, "eng" if lang == "en" else "spa")
                    del im
                yield n, t, conf, total
                if n % 5 == 0:
                    pymupdf.TOOLS.store_shrink(100)
                    gc.collect()
    finally:
        pymupdf.TOOLS.store_shrink(100)
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        gc.collect()


def split(text, limit=720):
    # No overlap: every source word belongs to exactly one translation request.
    buf = ""
    for line in text.splitlines():
        line = " ".join(line.split())
        if not line:
            continue
        if HEADING.fullmatch(line):
            if buf:
                yield buf
                buf = ""
            yield line
            continue
        while line:
            if len(line) > limit:
                stops = list(re.finditer(r"[.!?;][”\"]?\s", line[:limit]))
                end = stops[-1].end() if stops else line.rfind(" ", 0, limit)
                if end < 1:
                    end = limit
            else:
                end = len(line)
            part, line = line[:end].strip(), line[end:].strip()
            if len(part) + len(buf) + 2 > limit and buf:
                yield buf
                buf = ""
            buf = (buf + "\n\n" + part).strip()
    if buf:
        yield buf


def prepare(v):
    id = v["id"]
    opts = json.loads(v["options"])
    rows = []
    chapter = ""
    words = 0
    review = False
    letters = False
    for page, raw, conf, total in sources(file(id), v["ext"], opts["source_lang"]):
        raw = re.sub(r"[\x00-\x08\x0b-\x1f]", " ", raw)
        letters |= bool(LATIN.search(raw))
        if conf is not None:
            review = True
        for part in split(raw):
            if HEADING.fullmatch(part):
                chapter = part
            words += len(part.split())
            rows.append((id, len(rows) + 1, page, chapter, part, conf, None))
            if len(rows) > 10000:
                raise Problem("الكتاب يتجاوز 10 آلاف مقطع. قسّمه إلى مجلدات.")
        if conf is not None and not raw.strip():
            rows.append((id, len(rows) + 1, page, chapter, "", conf, None))
        if page % 5 == 0:
            run("update jobs set progress=? where id=?", int(8 * page / total), id)
    if not rows or (not letters and not review):
        raise Problem("لا يوجد نص إنجليزي أو إسباني قابل للترجمة")
    with db() as sql:
        for row in rows:
            sql("insert into sections values(?,?,?,?,?,?,?)", *row)
        sql("update volumes set words=?,total=? where id=?", words, len(rows), id)
    return review


def process(id, u, translate, Query, enqueue):
    # A worker holds one segment only, so other jobs can use the queue too.
    with db() as sql:
        if not sql(
            "update jobs set status='running' where id=? and owner=? and status='queued'",
            id,
            u,
        ).rowcount:
            return
    try:
        v = first("select * from volumes where id=? and owner=?", id, u)
        if not v:
            return
        seq = v["finished"] + 1
        review = False
        done = False
        if not v["total"]:
            review = prepare(v)
            progress = 8
        else:
            row = first("select * from sections where volume=? and seq=?", id, seq)
            source = row["source"]
            opts = json.loads(v["options"])
            if not source.strip():
                raise Problem(
                    "صحّح النص غير المقروء قبل الاستئناف، أو ضع شرطة للصفحة الفارغة"
                )
            if LATIN.search(source):
                continuity = None
                if seq > 1:
                    prev = first(
                        "select result from sections where volume=? and seq=?",
                        id,
                        seq - 1,
                    )
                    if prev and prev["result"]:
                        prev_tr = json.loads(prev["result"]).get("translation", "")
                        if prev_tr:
                            continuity = prev_tr[-220:].strip()
                goal_parts = []
                if opts.get("book_goal"):
                    goal_parts.append(opts["book_goal"].strip())
                elif v["title"]:
                    goal_parts.append("عنوان الكتاب: " + v["title"])
                if row["chapter"]:
                    goal_parts.append("القسم الحالي: " + row["chapter"])
                goal_text = " — ".join(goal_parts) if goal_parts else None
                draft = translate(
                    Query(text=source, **opts),
                    u,
                    None,
                    book_goal=goal_text,
                    continuity=continuity,
                )
            else:
                draft = {
                    "translation": source,
                    "model": "original",
                    "notes": ["نص غير لاتيني احتُفظ به كما هو"],
                    "retrieved_chunks": [],
                    "glossary_used": {},
                    "tm_used": {},
                }
            with db() as sql:
                sql(
                    "update sections set result=? where volume=? and seq=?",
                    js(draft),
                    id,
                    seq,
                )
                sql("update volumes set finished=? where id=?", seq, id)
            done = seq == v["total"]
            progress = 8 + int(92 * seq / v["total"])
        state = "done" if done else "review" if review else "queued"
        run(
            "update jobs set progress=?,status=case when status='pausing' and ?<100 then 'paused' else ? end where id=?",
            progress,
            progress,
            state,
            id,
        )
        if state == "queued":
            enqueue(id, u, "volume", id)
    except Exception as e:
        logging.error("Book %s: %s", id, type(e).__name__)
        reason = (
            str(e)
            if isinstance(e, Problem)
            else "تعذر إكمال المعالجة. تحقق من الملف أو إعدادات النموذج ثم استأنف."
        )
        run("update jobs set status='failed',error=? where id=?", reason, id)


class MemoryLink(BaseModel):
    book_ids: list[str] | None = Field(default=None, max_length=1000)
    use_style_memory: bool = True
    christian_theology: bool | None = None
    book_goal: str | None = Field(default=None, max_length=1000)
    consent: bool = False


class Correction(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    approve: bool = False


def install(api, user, own, rate, Query, enqueue, check, save, Pair):
    U = Depends(user)

    @api.get("/volumes")
    def projects(u=U):
        rows = run(
            "select v.*,j.status,j.progress,j.error from volumes v join jobs j on j.id=v.id where v.owner=? order by v.stamp desc",
            u,
        )
        for v in rows:
            v["options"] = json.loads(v["options"])
        return rows

    @api.post("/volumes", status_code=202)
    def create(
        file_in: UploadFile | None = File(None),
        options: str = Form(...),
        upload_id: str = Form(""),
        upload_chunks: int = Form(0),
        filename: str = Form(""),
        u=U,
    ):
        rate("volume" + u, 6)
        try:
            q = Query(text="book", **json.loads(options))
        except Exception:
            raise Problem("تحقق من إعدادات الكتاب")
        if REMOTE and not q.consent:
            raise Problem("يلزم السماح بإرسال نص الكتاب إلى المزوّد الخارجي")
        q.book_ids = style_memory.bind(u, q.book_ids)
        if upload_id:
            data = take_chunks(u, upload_id, upload_chunks)
            name = Path(filename or "")
        else:
            check(file_in is not None, "اختر كتابًا مدعومًا حتى 250 ميغابايت", 400)
            data = file_in.file.read(250 * 1024**2 + 1)
            name = Path(file_in.filename or "")
        ext = name.suffix[1:].lower()
        check(
            0 < len(data) <= 250 * 1024**2 and ext in ("epub", "pdf", "docx", "txt"),
            "اختر كتابًا مدعومًا حتى 250 ميغابايت",
            400,
        )
        if ext == "epub":
            check(zipfile.is_zipfile(io.BytesIO(data)), "ملف EPUB غير صالح", 400)
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                check(
                    "mimetype" in z.namelist()
                    and z.getinfo("mimetype").file_size < 100
                    and z.read("mimetype").strip() == b"application/epub+zip",
                    "تحقق من صيغة EPUB",
                    400,
                )
        else:
            validate(data, ext)
        id = uid()
        file(id, "put", data)
        ts = time.time_ns()
        with db() as sql:
            sql(
                "insert into volumes values(?,?,?,?,?,?,?,?,?)",
                id,
                u,
                name.stem,
                ext,
                js(q.model_dump(exclude={"text"})),
                0,
                0,
                0,
                ts,
            )
            sql(
                "insert into jobs values(?,?,?,?,?,?,?,?)",
                id,
                u,
                "volume",
                "queued",
                0,
                "",
                id,
                ts,
            )
        enqueue(id, u, "volume", id)
        return {"job_id": id, "id": id}

    @api.patch("/volumes/{id}/memory")
    def relink(id: str, config: MemoryLink, u=U):
        v = own("volumes", id, u)
        ids = style_memory.bind(u, config.book_ids)
        if REMOTE and not config.consent:
            raise Problem("تتطلب المراجع الجديدة موافقة على الإرسال")
        opts = json.loads(v["options"])
        if config.christian_theology is not None:
            opts["christian_theology"] = config.christian_theology
        if config.book_goal is not None:
            opts["book_goal"] = config.book_goal
        opts.update(
            book_ids=ids,
            use_style_memory=config.use_style_memory,
            consent=config.consent,
        )
        with db() as sql:
            changed = sql(
                "update volumes set options=? where id=? and owner=? and exists (select 1 from jobs where id=? and status in ('review','failed','paused'))",
                js(opts),
                id,
                u,
                id,
            ).rowcount
            check(changed, "أوقف الترجمة قبل تغيير المراجع", 409)
        return opts

    @api.post("/volumes/{id}/{action}")
    def control(id: str, action: Literal["pause", "resume"], u=U):
        own("volumes", id, u)
        if action == "pause":
            run(
                "update jobs set status=case when status='running' then 'pausing' else 'paused' end where id=? and status in ('queued','running')",
                id,
            )
        else:
            with db() as sql:
                changed = sql(
                    "update jobs set status='queued',error='' where id=? and status in ('review','paused','failed')",
                    id,
                ).rowcount
            if changed:
                enqueue(id, u, "volume", id)
        return True

    @api.get("/volumes/{id}/page/{page}")
    def original(id: str, page: int, u=U):
        check(own("volumes", id, u)["ext"] == "pdf")
        rate("preview" + u, 60)
        import pymupdf

        with pymupdf.open(stream=file(id), filetype="pdf") as doc:
            check(0 < page <= len(doc))
            p = doc[page - 1]
            scale = min(2.5, 1800 / max(p.rect.width, p.rect.height))
            return Response(
                p.get_pixmap(matrix=pymupdf.Matrix(scale, scale)).tobytes("png"),
                media_type="image/png",
            )

    @api.get("/volumes/{id}/sections/{seq}")
    def section(id: str, seq: int, u=U):
        own("volumes", id, u)
        row = first("select * from sections where volume=? and seq=?", id, seq)
        check(row)
        row["result"] = json.loads(row["result"]) if row["result"] else None
        return row

    @api.patch("/volumes/{id}/sections/{seq}")
    def update(id: str, seq: int, edit: Correction, u=U):
        row = section(id, seq, u)
        t = edit.text.strip()
        check(t, "لا يمكن الحفظ دون نص", 400)
        if row["result"]:
            r = row["result"]
            check(not copied(t, r["retrieved_chunks"]), "تطابق حرفي مع المرجع", 400)
            if edit.approve:
                lang = json.loads(own("volumes", id, u)["options"])["source_lang"]
                save("tm", Pair(source=row["source"], target=t, lang=lang), u)
            r.update(translation=t, approved=edit.approve)
            run("update sections set result=? where volume=? and seq=?", js(r), id, seq)
        else:
            check(
                own("jobs", id, u)["status"] in ("paused", "review", "failed"),
                "أوقف المهمة قبل التصحيح",
                409,
            )
            with db() as sql:
                changed = sql(
                    "update sections set source=? where volume=? and seq=? and result is null",
                    t,
                    id,
                    seq,
                ).rowcount
                if changed:
                    sql(
                        "update volumes set words=words+? where id=?",
                        len(t.split()) - len(row["source"].split()),
                        id,
                    )
        return section(id, seq, u)

    @api.get("/volumes/{id}/export")
    def export(id: str, format: Literal["docx", "txt", "json"] = "docx", u=U):
        v = own("volumes", id, u)
        check(
            v["total"] and v["finished"] == v["total"], "انتظر اكتمال ترجمة الكتاب", 409
        )
        rows = run("select * from sections where volume=? order by seq", id)
        for r in rows:
            r["result"] = json.loads(r["result"])
        if format == "json":
            body = js({"title": v["title"], "sections": rows})
            mime = "application/json"
        elif format == "txt":
            body = "\n\n".join(r["result"]["translation"] for r in rows)
            mime = "text/plain"
        else:
            d = Document()
            last = 1
            for r in rows:
                if v["ext"] == "pdf" and r["page"] != last:
                    d.add_page_break()
                last = r["page"]
                p = d.add_paragraph(
                    style="Heading 1" if HEADING.fullmatch(r["source"]) else "Normal"
                )
                p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
                p.add_run(r["result"]["translation"]).font.rtl = True
            buf = io.BytesIO()
            d.save(buf)
            body = buf.getvalue()
            mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        return Response(
            body,
            media_type=mime,
            headers={
                "Content-Disposition": "attachment; filename=tarjuman-book." + format
            },
        )

    @api.delete("/volumes/{id}")
    def remove(id: str, u=U):
        own("volumes", id, u)
        check(
            own("jobs", id, u)["status"] not in ("running", "queued", "pausing"),
            "أوقف المهمة أولًا",
            409,
        )
        with db() as sql:
            sql("delete from sections where volume=?", id)
            sql("delete from volumes where id=?", id)
            sql("delete from jobs where id=?", id)
        file(id, "delete")
        return True
