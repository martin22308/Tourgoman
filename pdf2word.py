"""PDF to editable Word (.docx) converter with smart Vision OCR fallback."""

import base64
import gc
import io
import json
import os
import re
import unicodedata
from pathlib import Path

import httpx
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from fastapi import Depends, File, Form, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from PIL import Image

from engine import AR, REMOTE, Problem, ocr as local_ocr, vision_ocr_bytes
from store import DATA, delete_chunks, file, stream_chunks_to_file, uid

_AR_RX = re.compile(AR)
_LATIN_RX = re.compile(r"[A-Za-zÀ-ÿ]")


def _is_rtl(text: str) -> bool:
    ar = len(_AR_RX.findall(text))
    lat = len(_LATIN_RX.findall(text))
    return ar > 0 and ar >= lat


def _set_rtl_para(p):
    pPr = p._p.get_or_add_pPr()
    bidi = OxmlElement("w:bidi")
    pPr.append(bidi)
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT


def _set_rtl_table(table):
    tblPr = table._tbl.tblPr
    bidi = OxmlElement("w:bidiVisual")
    tblPr.append(bidi)


def _image_coverage(page) -> float:
    page_area = max(float(page.rect.width * page.rect.height), 1.0)
    covered = 0.0
    try:
        for info in page.get_image_info(xrefs=True):
            bbox = info.get("bbox")
            if bbox and len(bbox) == 4:
                w = max(0.0, float(bbox[2]) - float(bbox[0]))
                h = max(0.0, float(bbox[3]) - float(bbox[1]))
                covered += w * h
    except Exception:
        if page.get_images():
            return 0.5
    return min(1.0, covered / page_area)


def _needs_ocr(text: str, page) -> bool:
    cleaned = text.strip()
    imgs = page.get_images()
    if cleaned.count("\ufffd") > 4:
        return True
    if not imgs:
        return len(cleaned) < 5
    cov = _image_coverage(page)
    readable = len(_AR_RX.findall(cleaned)) + len(_LATIN_RX.findall(cleaned))
    # Page has a large image (scanned page or figure with text) and limited selectable text
    if cov >= 0.25 and readable < 350:
        return True
    if readable < 60:
        return True
    return False


def _vision_ocr_page(jpeg_bytes: bytes) -> str:
    if not REMOTE:
        with Image.open(io.BytesIO(jpeg_bytes)) as im:
            text, _ = local_ocr(im)
            return text.strip()
    return vision_ocr_bytes(jpeg_bytes, structured=True)


def _extract_native_page(page) -> dict:
    """Extract structured paragraphs & tables from a text-based PDF page."""
    raw = page.get_text("dict")
    sizes = []
    for b in raw.get("blocks", []):
        if b.get("type") != 0:
            continue
        for line in b.get("lines", []):
            for span in line.get("spans", []):
                if span.get("text", "").strip():
                    sizes.append(span.get("size", 11.0))
    median_size = sorted(sizes)[len(sizes) // 2] if sizes else 11.0

    blocks = []
    for b in raw.get("blocks", []):
        if b.get("type") != 0:
            continue
        lines_text = []
        max_size = 0.0
        bold_chars = 0
        total_chars = 0
        for line in b.get("lines", []):
            parts = []
            for span in line.get("spans", []):
                txt = unicodedata.normalize("NFKC", span.get("text", ""))
                if not txt:
                    continue
                sz = float(span.get("size", median_size))
                if sz > max_size:
                    max_size = sz
                is_bold = bool(span.get("flags", 0) & 16) or "bold" in span.get("font", "").lower()
                n = len(txt.strip())
                total_chars += n
                if is_bold:
                    bold_chars += n
                parts.append(txt)
            joined = "".join(parts).strip()
            if joined:
                lines_text.append(joined)
        text = " ".join(lines_text).strip()
        text = re.sub(r"\s+", " ", text)
        if not text:
            continue
        is_heading = max_size >= median_size * 1.22 or (
            max_size >= median_size * 1.1 and total_chars > 0 and bold_chars / total_chars > 0.7 and len(text) < 160
        )
        level = 1 if max_size >= median_size * 1.45 else (2 if is_heading else 0)
        blocks.append(
            {
                "kind": "heading" if level else "para",
                "level": level,
                "text": text,
                "bold": total_chars > 0 and bold_chars / total_chars > 0.75,
            }
        )

    tables = []
    try:
        found = page.find_tables()
        for t in found.tables:
            rows = [[(c or "").strip() for c in r] for r in t.extract()]
            if any(any(c for c in r) for r in rows):
                tables.append(rows)
    except Exception:
        pass

    return {"mode": "native", "blocks": blocks, "tables": tables}


def _extract_ocr_page(page, pdf_mod) -> dict:
    scale = min(1.5, 1400 / max(page.rect.width, page.rect.height, 1))
    pix = page.get_pixmap(matrix=pdf_mod.Matrix(scale, scale), colorspace=pdf_mod.csRGB)
    im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    del pix
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=78, optimize=True)
    del im
    jpeg = buf.getvalue()
    del buf
    md = _vision_ocr_page(jpeg)
    del jpeg
    return {"mode": "ocr", "markdown": md}


def _add_inline_runs(p, text: str, default_bold: bool = False):
    tokens = re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*)", text)
    for tok in tokens:
        if not tok:
            continue
        if tok.startswith("**") and tok.endswith("**") and len(tok) > 4:
            r = p.add_run(tok[2:-2])
            r.bold = True
        elif tok.startswith("*") and tok.endswith("*") and len(tok) > 2:
            r = p.add_run(tok[1:-1])
            r.italic = True
            if default_bold:
                r.bold = True
        else:
            r = p.add_run(tok)
            if default_bold:
                r.bold = True


def _write_markdown_to_doc(doc: Document, md: str):
    lines = md.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue

        # Markdown table
        if line.startswith("|") and line.endswith("|") and i + 1 < len(lines) and re.match(
            r"^\|[\s:\-|]+\|$", lines[i + 1].strip()
        ):
            table_rows = []
            while i < len(lines) and lines[i].strip().startswith("|") and lines[i].strip().endswith("|"):
                row_str = lines[i].strip()
                if not re.match(r"^\|[\s:\-|]+\|$", row_str):
                    cells = [c.strip() for c in row_str.strip("|").split("|")]
                    table_rows.append(cells)
                i += 1
            if table_rows:
                cols = max(len(r) for r in table_rows)
                tbl = doc.add_table(rows=len(table_rows), cols=cols)
                tbl.style = "Table Grid"
                rtl_tbl = _is_rtl(" ".join(" ".join(r) for r in table_rows))
                if rtl_tbl:
                    _set_rtl_table(tbl)
                for r_idx, r in enumerate(table_rows):
                    for c_idx in range(cols):
                        val = r[c_idx] if c_idx < len(r) else ""
                        p = tbl.cell(r_idx, c_idx).paragraphs[0]
                        _add_inline_runs(p, val, default_bold=(r_idx == 0))
                        if _is_rtl(val) or rtl_tbl:
                            _set_rtl_para(p)
            continue

        # Heading
        hm = re.match(r"^(#{1,4})\s+(.+)$", line)
        if hm:
            level = min(len(hm.group(1)), 3)
            txt = hm.group(2).strip()
            p = doc.add_heading(level=level)
            _add_inline_runs(p, txt)
            if _is_rtl(txt):
                _set_rtl_para(p)
            i += 1
            continue

        # Bullet list
        bm = re.match(r"^[-*•]\s+(.+)$", line)
        if bm:
            txt = bm.group(1).strip()
            p = doc.add_paragraph(style="List Bullet")
            _add_inline_runs(p, txt)
            if _is_rtl(txt):
                _set_rtl_para(p)
            i += 1
            continue

        # Numbered list
        nm = re.match(r"^\d+[.)\-]\s+(.+)$", line)
        if nm:
            txt = nm.group(1).strip()
            p = doc.add_paragraph(style="List Number")
            _add_inline_runs(p, txt)
            if _is_rtl(txt):
                _set_rtl_para(p)
            i += 1
            continue

        # Regular paragraph
        p = doc.add_paragraph()
        _add_inline_runs(p, line)
        if _is_rtl(line):
            _set_rtl_para(p)
        i += 1


def build_docx(pages_data: list[dict]) -> bytes:
    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = "Arial"
    normal.font.size = Pt(12)
    rPr = normal.element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.append(rFonts)
    rFonts.set(qn("w:cs"), "Arial")
    rFonts.set(qn("w:ascii"), "Arial")
    rFonts.set(qn("w:hAnsi"), "Arial")

    for idx, pdata in enumerate(pages_data):
        if idx > 0:
            doc.add_page_break()
        if pdata.get("mode") == "ocr":
            _write_markdown_to_doc(doc, pdata.get("markdown") or "")
        else:
            for b in pdata.get("blocks") or []:
                txt = b.get("text", "")
                if not txt:
                    continue
                if b.get("kind") == "heading":
                    p = doc.add_heading(level=min(max(int(b.get("level", 1)), 1), 3))
                    _add_inline_runs(p, txt)
                else:
                    p = doc.add_paragraph()
                    _add_inline_runs(p, txt, default_bold=bool(b.get("bold")))
                if _is_rtl(txt):
                    _set_rtl_para(p)
            for rows in pdata.get("tables") or []:
                cols = max(len(r) for r in rows)
                if not cols:
                    continue
                tbl = doc.add_table(rows=len(rows), cols=cols)
                tbl.style = "Table Grid"
                rtl_tbl = _is_rtl(" ".join(" ".join(r) for r in rows))
                if rtl_tbl:
                    _set_rtl_table(tbl)
                for r_idx, r in enumerate(rows):
                    for c_idx in range(cols):
                        val = r[c_idx] if c_idx < len(r) else ""
                        p = tbl.cell(r_idx, c_idx).paragraphs[0]
                        _add_inline_runs(p, val, default_bold=(r_idx == 0))
                        if _is_rtl(val) or rtl_tbl:
                            _set_rtl_para(p)

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def _ensure_pdf_path(u: str, doc_id: str, meta: dict) -> Path:
    tmp = DATA / f"p2w_{doc_id}.pdf"
    if tmp.exists() and tmp.stat().st_size > 0:
        return tmp
    if meta.get("upload_id"):
        stream_chunks_to_file(
            u,
            meta["upload_id"],
            int(meta.get("upload_chunks") or 0),
            tmp,
            delete_chunks=False,
        )
        return tmp
    pdf_bytes = file(f"p2w_pdf_{u}_{doc_id}")
    if not pdf_bytes:
        raise Problem("تعذر العثور على الملف الأصلي، أعد رفع الملف")
    tmp.write_bytes(pdf_bytes)
    del pdf_bytes
    return tmp


class BuildWordReq(BaseModel):
    filename: str = Field(default="document", max_length=200)
    pages: list[str] = Field(min_length=1, max_length=2000)


def install(api, user, rate, check):
    U = Depends(user)

    @api.post("/pdf2word/build")
    def p2w_build(body: BuildWordReq, u=U):
        rate("p2w_build" + u, 20)
        pages_data = [{"mode": "ocr", "markdown": (p or "").strip()} for p in body.pages]
        docx_bytes = build_docx(pages_data)
        fname = (
            re.sub(r"[^\w\-. \u0600-\u06FF]+", "_", body.filename or "document").strip()
            or "document"
        )
        from urllib.parse import quote

        return Response(
            docx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={
                "Content-Disposition": f"attachment; filename=\"converted.docx\"; filename*=UTF-8''{quote(fname)}.docx"
            },
        )

    @api.post("/pdf2word/init")
    def p2w_init(
        file_in: UploadFile | None = File(None),
        upload_id: str = Form(""),
        upload_chunks: int = Form(0),
        filename: str = Form(""),
        force_ocr: str = Form("0"),
        u=U,
    ):
        rate("p2w" + u, 12)
        doc_id = uid()
        tmp = DATA / f"p2w_{doc_id}.pdf"
        if upload_id:
            size = stream_chunks_to_file(
                u, upload_id, upload_chunks, tmp, delete_chunks=False
            )
            name = Path(filename or "document.pdf")
        else:
            check(file_in is not None, "اختر ملف PDF للتحويل", 400)
            data = file_in.file.read(250 * 1024**2 + 1)
            size = len(data)
            name = Path(file_in.filename or "document.pdf")
            check(
                0 < size <= 250 * 1024**2 and data.startswith(b"%PDF-"),
                "يرجى رفع ملف PDF صالح بحد أقصى 250 ميغابايت",
                400,
            )
            tmp.write_bytes(data)
            file(f"p2w_pdf_{u}_{doc_id}", "put", data)
            del data
        with open(tmp, "rb") as f:
            head = f.read(5)
        if not (0 < size <= 250 * 1024**2 and head == b"%PDF-"):
            tmp.unlink(missing_ok=True)
            if upload_id:
                delete_chunks(u, upload_id, upload_chunks)
            check(False, "يرجى رفع ملف PDF صالح بحد أقصى 250 ميغابايت", 400)

        import pymupdf as pdf

        pdf.TOOLS.store_maxsize = 32 * 1024 * 1024
        force = force_ocr in ("1", "true", "True", "yes")
        with pdf.open(str(tmp)) as doc:
            check(
                not doc.needs_pass and 0 < len(doc) <= 1500,
                "الملف مشفر أو يتجاوز 1500 صفحة",
                400,
            )
            total = len(doc)
        pdf.TOOLS.store_shrink(100)
        gc.collect()

        meta = {
            "filename": name.stem,
            "total": total,
            "force_ocr": force,
            "upload_id": upload_id,
            "upload_chunks": upload_chunks,
            "ocr_done": 0,
            "pages": [None] * total,
        }
        file(
            f"p2w_meta_{u}_{doc_id}",
            "put",
            json.dumps(meta, ensure_ascii=False).encode("utf-8"),
        )
        return {
            "doc_id": doc_id,
            "filename": name.stem,
            "total_pages": total,
            "force_ocr": force,
        }

    @api.post("/pdf2word/{doc_id}/batch")
    def p2w_batch(doc_id: str, start: int = Form(...), count: int = Form(15), u=U):
        check(doc_id.isalnum() and len(doc_id) <= 64, "معرّف غير صالح", 400)
        raw_meta = file(f"p2w_meta_{u}_{doc_id}")
        check(bool(raw_meta), "انتهت صلاحية الجلسة، أعد رفع الملف", 404)
        meta = json.loads(raw_meta.decode("utf-8"))
        total = meta["total"]
        check(0 <= start < total, "رقم الصفحة غير صالح", 400)

        tmp = _ensure_pdf_path(u, doc_id, meta)

        import pymupdf as pdf

        pdf.TOOLS.store_maxsize = 32 * 1024 * 1024
        end = min(total, start + max(1, min(count, 20)))
        processed = 0
        next_idx = start
        used_ocr = False
        with pdf.open(str(tmp)) as doc:
            for idx in range(start, end):
                next_idx = idx + 1
                if meta["pages"][idx] is not None:
                    continue
                page = doc[idx]
                needs = bool(meta.get("force_ocr")) or _needs_ocr(page.get_text(), page)
                if needs:
                    if processed > 0:
                        next_idx = idx
                        break
                    meta["pages"][idx] = _extract_ocr_page(page, pdf)
                    meta["ocr_done"] = int(meta.get("ocr_done", 0)) + 1
                    used_ocr = True
                    processed += 1
                    pdf.TOOLS.store_shrink(100)
                    break
                meta["pages"][idx] = _extract_native_page(page)
                processed += 1
                pdf.TOOLS.store_shrink(100)
        gc.collect()

        file(
            f"p2w_meta_{u}_{doc_id}",
            "put",
            json.dumps(meta, ensure_ascii=False).encode("utf-8"),
        )
        done = sum(1 for p in meta["pages"] if p is not None)
        return {
            "done": done,
            "total": total,
            "processed": processed,
            "next": next_idx,
            "used_ocr": used_ocr,
            "ocr_done": int(meta.get("ocr_done", 0)),
        }

    @api.get("/pdf2word/{doc_id}/download")
    def p2w_download(doc_id: str, u=U):
        check(doc_id.isalnum() and len(doc_id) <= 64, "معرّف غير صالح", 400)
        raw_meta = file(f"p2w_meta_{u}_{doc_id}")
        check(bool(raw_meta), "تعذر العثور على الملف المحوّل", 404)
        meta = json.loads(raw_meta.decode("utf-8"))
        pages = [p or {"mode": "native", "blocks": [], "tables": []} for p in meta["pages"]]
        docx_bytes = build_docx(pages)

        # Clean up temporary storage & local cache after export
        if meta.get("upload_id"):
            delete_chunks(u, meta["upload_id"], int(meta.get("upload_chunks") or 0))
        else:
            file(f"p2w_pdf_{u}_{doc_id}", "delete")
        file(f"p2w_meta_{u}_{doc_id}", "delete")
        (DATA / f"p2w_{doc_id}.pdf").unlink(missing_ok=True)
        gc.collect()

        fname = re.sub(r"[^\w\-. \u0600-\u06FF]+", "_", meta.get("filename") or "document").strip() or "document"
        from urllib.parse import quote

        return Response(
            docx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={
                "Content-Disposition": f"attachment; filename=\"converted.docx\"; filename*=UTF-8''{quote(fname)}.docx"
            },
        )
