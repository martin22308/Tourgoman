import time, tempfile, os, io
from pathlib import Path
from fastapi.testclient import TestClient

os.environ["DATA"] = tempfile.mkdtemp()
for k in ["DATABASE_URL", "REDIS_URL", "S3_HOST", "LLM_KEY"]:
    os.environ.pop(k, None)
import api, engine

root = "/api/v1/"


def client():
    c = TestClient(
        api.app, headers={"x-tarjuman": "1"}, base_url="https://example.test" + root
    )
    assert c.post("auth/guest", json={}).status_code == 200
    return c


def finish(c, r):
    assert r.status_code == 202, r.text
    for i in range(1200):
        job = c.get("jobs/" + r.json()["job_id"]).json()
        assert job["status"] != "failed", job
        if job["status"] == "done":
            return job["result"]
        time.sleep(0.2)
    raise TimeoutError


def test_normalization():
    assert engine.clean(" سَـلام   ١٢٣ ", True) == "سلام 123"
    parts = list(engine.chunks("هذا نص عربي. " * 100, 40, 5))
    assert len(parts) > 5
    assert all(len(engine.tokenizer().encode(x).ids) <= 42 for x in parts)
    assert engine.copied(
        "هذا نص طويل للتأكد من سلامة فحص التطابق النصي.",
        [{"text": "هذا نص طويل للتأكد من سلامة فحص التطابق النصي."}],
    )


def test_library(monkeypatch):
    c = client()
    other = client()
    assert (
        c.post("books/upload", files={"file_in": ("book.pdf", b"not pdf")}).status_code
        == 400
    )
    b = finish(
        c,
        c.post(
            "books/upload",
            files={"file_in": ("book.pdf", Path("samples/book.pdf").read_bytes())},
        ),
    )
    assert c.get("books").json()[0]["count"] == 2
    assert c.get("books/" + b + "/preview/1").content.startswith(b"\x89PNG")
    assert other.get("books/" + b + "/preview/1").status_code == 404
    assert other.get("books/" + b).status_code == 404
    q = {"text": "Knowledge is the key to a better future.", "top_k": 1}
    assert c.post("retrieve", json=q).json()[0]["page"] == 1
    assert (
        c.post("retrieve", json={"text": "Los peces viven en el mar."}).json()[0][
            "page"
        ]
        == 2
    )
    assert other.post("retrieve", json=q).json() == []
    c.post("glossary", json={"source": "Knowledge", "target": "المعرفة"})
    if not engine.LOCAL:

        def mock(t, l, s, r, g, m):
            assert g["Knowledge"] == "المعرفة" and r[0]["page"] == 1
            return engine.ModelResult(translation="المعرفة مفتاح مستقبل أفضل.")

        monkeypatch.setattr(api, "generate", mock)
    tid = finish(c, c.post("translate", json=q))
    result = c.get("translations/" + tid).json()
    print(result)
    assert (
        "المعرفة" in result["translation"]
        and result["retrieved_chunks"][0]["book_id"] == b
    )
    assert other.get("export/" + tid).status_code == 404
    assert (
        c.patch(
            "translations/" + tid + "?approve=true",
            json={"text": "المعرفة مفتاح مستقبل أفضل."},
        ).status_code
        == 200
    )
    assert c.get("export/" + tid + "?format=docx").content.startswith(b"PK")
    tid = finish(c, c.post("translate", json=q))
    assert c.get("translations/" + tid).json()["model"] == "TM"
    assert c.delete("books/" + b).status_code == 200
    assert c.post("retrieve", json=q).json() == []


def test_ocr():
    import pymupdf

    with pymupdf.open("samples/book.pdf") as d:
        img = d[0].get_pixmap(matrix=pymupdf.Matrix(2, 2)).tobytes("png")
    c = client()
    b = finish(c, c.post("books/upload", files={"file_in": ("page.png", img)}))
    row = c.get("books/" + b).json()
    assert row["status"] == "review"
    page = row["pages"][0]
    assert page["confidence"] is not None
    finish(
        c,
        c.patch(
            f"books/{b}/pages/{page['id']}", json={"text": "هذا نص عربي مصحح ومعتمد."}
        ),
    )
    assert c.get("books").json()[0]["count"] == 1


def test_volume_recovery(monkeypatch):
    c = client()
    other = client()
    seen = []

    def mock(t, *args):
        seen.append(t)
        if len(seen) == 2:
            raise engine.Problem("توقف للاختبار")
        return engine.ModelResult(translation="ترجمة المقطع " + str(len(seen)))

    monkeypatch.setattr(api, "generate", mock)
    text = "Chapter One\n" + " ".join(
        "This is test sentence " + str(i) + "." for i in range(400)
    )
    r = c.post(
        "volumes",
        data={"options": "{}"},
        files={"file_in": ("long.txt", text.encode())},
    )
    assert r.status_code == 202
    id = r.json()["id"]
    url = "volumes/" + id
    for i in range(100):
        if c.get("jobs/" + id).json()["status"] == "failed":
            break
        time.sleep(0.02)
    assert c.get("volumes").json()[0]["finished"] == 1
    assert c.get(url + "/export").status_code == 409
    assert other.post(url + "/resume").status_code == 404
    assert c.post(url + "/resume").status_code == 200
    finish(c, r)
    assert seen.count("Chapter One") == 1
    assert other.get(url + "/sections/1").status_code == 404
    assert (
        c.patch(
            url + "/sections/1", json={"text": "الفصل الأول", "approve": True}
        ).status_code
        == 200
    )
    sections = c.get(url + "/export?format=json").json()["sections"]
    assert " ".join(" ".join(x["source"] for x in sections).split()) == " ".join(
        text.split()
    )
    assert c.get(url + "/export?format=txt").text.startswith("الفصل الأول")
    assert c.get(url + "/export?format=docx").content.startswith(b"PK")
    assert other.get(url + "/export").status_code == 404
    assert c.delete(url).status_code == 200
    assert not c.get("volumes").json()


def test_source_formats():
    from volumes import sources
    from docx import Document
    import zipfile

    data = io.BytesIO()
    doc = Document()
    doc.add_paragraph("La vida es bella.")
    doc.save(data)
    assert list(sources(data.getvalue(), "docx", "es"))[0][1] == "La vida es bella."
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr(
            "META-INF/container.xml",
            '<container><rootfiles><rootfile full-path="pkg/content.opf"/></rootfiles></container>',
        )
        z.writestr(
            "pkg/content.opf",
            '<package><manifest><item id="ch1" href="1.xhtml"/></manifest><spine><itemref idref="ch1"/></spine></package>',
        )
        z.writestr("pkg/1.xhtml", "<html><body><p>The first page.</p></body></html>")
    assert "The first page." in list(sources(data.getvalue(), "epub", "en"))[0][1]
    assert (
        len(list(sources(Path("samples/English.pdf").read_bytes(), "pdf", "en"))) == 2
    )


def test_guest_without_cookies():
    c = TestClient(
        api.app,
        headers={"x-tarjuman": "1", "x-guest": "a" * 64},
        base_url="https://example.test" + root,
    )
    assert c.post("auth/guest", json={}).status_code == 200
    c.cookies.clear()
    assert c.get("volumes").status_code == 200
    assert c.get("volumes", headers={"x-guest": "b" * 64}).status_code == 401


def test_style_link(monkeypatch):
    import json
    from style_memory import profile, guide

    c = client()
    other = client()
    seen = []

    def mock(t, l, s, refs, terms, memory, style_guide=None):
        seen.append((style_guide, terms))
        return engine.ModelResult(translation="ومع ذلك، لم تنته الرحلة.")

    monkeypatch.setattr(api, "generate", mock)

    def upload(title, body):
        return finish(c, c.post("books/upload", files={"file_in": (title, body)}))

    b = upload("guide.txt", Path("samples/style-ar.txt").read_bytes())
    otherbook = upload("other.txt", "غير أن الطريق ما زال مفتوحًا.".encode())
    assert (
        c.post(
            "glossary", json={"book": b, "source": "journey", "target": "الرحلة"}
        ).status_code
        == 200
    )

    def volume(client, opts):
        return client.post(
            "volumes",
            data={"options": json.dumps(opts)},
            files={
                "file_in": ("source.txt", Path("samples/style-en.txt").read_bytes())
            },
        )

    assert volume(other, {"book_ids": [b]}).status_code == 400
    id = finish(c, volume(c, {}))
    g, terms = seen[-1]
    assert terms["journey"] == "الرحلة"
    assert [x["form"] for x in g["patterns"]] == ["ومع ذلك، …"]
    assert g["patterns"][0]["count"] == 2
    assert (
        c.get("volumes/" + id + "/export?format=json").json()["sections"][0]["result"][
            "style_memory"
        ]
        == g
    )
    finish(c, volume(c, {"book_ids": [otherbook]}))
    g, terms = seen[-1]
    assert terms == {} and g["patterns"][0]["form"] == "غير أن …"
    finish(c, volume(c, {"book_ids": []}))
    assert seen[-1] == (None, {})
    finish(c, volume(c, {"book_ids": [b], "use_style_memory": False}))
    assert seen[-1] == (None, {"journey": "الرحلة"})
    page = c.get("books/" + b).json()["pages"][0]["id"]
    finish(
        c,
        c.patch(
            f"books/{b}/pages/{page}",
            json={"text": "غير أن المسافرين وصلوا في موعدهم."},
        ),
    )
    assert (
        next(r for r in c.get("books").json() if r["id"] == b)["style_memory"][
            "patterns"
        ][0]["form"]
        == "غير أن …"
    )
    assert (
        profile([{"approved": 0, "body": "ومع ذلك، لا تعتمد هذه الصفحة.", "num": 2}])[
            "patterns"
        ]
        == []
    )
    assert (
        guide(
            [
                dict(
                    book_id=b,
                    title="ref",
                    **profile(
                        [
                            {
                                "approved": 1,
                                "body": "ومع ذلك، سيأتي فصل الشتاء.",
                                "num": 2,
                            }
                        ]
                    ),
                )
            ],
            "Sin embargo, no había llegado aún.",
        )["patterns"][0]["page"]
        == 2
    )
    c.delete("books/" + b)
    assert api.first("select * from style_profiles where book=?", b) is None


def test_theological_context():
    from theology import analyze, references

    def terms(s, lang="en", gloss=None, refs=None):
        return {
            x["source"]: x for x in analyze(s, lang, gloss or {}, refs or [])["terms"]
        }

    assert terms("A word on the page.")["word"]["target"] is None
    assert terms("She danced with grace.")["grace"]["target"] is None
    assert terms("The grace of God")["grace"]["target"] == "النعمة"
    assert terms("El Espíritu Santo", "es")["Espíritu Santo"]["target"] == "الروح القدس"
    assert terms("The three persons arrived.")["three persons"]["target"] is None
    assert (
        terms("Three persons of the Trinity")["Three persons"]["target"]
        == "ثلاثة أقانيم"
    )
    assert terms("The Word was with God.")["Word"]["target"] == "الكلمة"
    assert (
        terms("grace of God", gloss={"Grace": "نعمة الله"})["grace"]["origin"]
        == "قاموسك"
    )
    assert (
        terms(
            "The Paraclete",
            refs=[
                {"id": "x", "title": "دراسة", "text": "وعد التلاميذ بمجيء البارقليط"}
            ],
        )["Paraclete"]["target"]
        == "البارقليط"
    )
    assert [x["target"] for x in references("1 John 4:8; Rom. 5:1–2; Juan 3,16")] == [
        "1 يوحنا 4:8",
        "رومية 5:1–2",
        "يوحنا 3:16",
    ]


def test_theology_in_project(monkeypatch):
    import json

    c = client()
    calls = []

    def mock(text, lang, style, refs, terms, memory, **kwargs):
        calls.append((text, kwargs))
        return engine.ModelResult(translation="أرسل الآب الروح القدس")

    monkeypatch.setattr(api, "generate", mock)
    opts = {"christian_theology": True, "book_ids": []}

    def trans(text, **kw):
        tid = finish(c, c.post("translate", json={**opts, "text": text, **kw}))
        return c.get("translations/" + tid).json()

    assert trans("Holy Spirit")["translation"] == "الروح القدس"
    assert (
        trans("El Verbo se hizo carne (Juan 1:14).", source_lang="es")["translation"]
        == "الكلمة صار جسدًا (يوحنا 1:14)."
    )
    assert (
        trans("In the beginning was the Word (John 1:1).")["translation"]
        == "في البدء كان الكلمة (يوحنا 1:1)."
    )
    assert trans("The Word became flesh.", christian_theology=False)["theology"] is None
    assert not calls[-1][1]
    v = finish(
        c,
        c.post(
            "volumes",
            files={
                "file_in": (
                    "john.txt",
                    b"The Father sent the Holy Spirit (John 14:26).",
                )
            },
            data={"options": json.dumps(opts)},
        ),
    )
    s = c.get("volumes/" + v + "/export?format=json").json()["sections"][0]["result"]
    assert (
        "الروح القدس" in calls[-1][1]["theological_context"]
        and "14:26" not in calls[-1][0]
    )
    assert (
        s["translation"].endswith("(يوحنا 14:26).")
        and s["theology"]["terms"][0]["target"] == "الروح القدس"
    )
    c.post("glossary", json={"source": "Paraclete", "target": "البارقليط"})
    assert trans("paraclete")["translation"] == "البارقليط"


def test_bible_citations_expanded(monkeypatch):
    from theology import references

    assert [x["target"] for x in references("I John 4:8; II Cor. 5:17; 1st Peter 2:9; 1ª Juan 4:8")] == [
        "1 يوحنا 4:8",
        "2 كورنثوس 5:17",
        "1 بطرس 2:9",
        "1 يوحنا 4:8",
    ]
    assert [x["target"] for x in references("Gen 1:1-2:3; John 3:16, 18; (Psalm 23)")] == [
        "التكوين 1:1-2:3",
        "يوحنا 3:16، 18",
        "المزامير 23",
    ]

    c = client()
    seen = []

    def mock(text, lang, style, refs, terms, memory, **kwargs):
        seen.append((text, kwargs))
        return engine.ModelResult(translation="كما كتب بولس في 1 كورنثوس 13:4-7 عن المحبة.")

    monkeypatch.setattr(api, "generate", mock)
    # Direct Bible citations translate automatically even when christian_theology=False
    tid = finish(c, c.post("translate", json={"text": "1 Cor. 13:4-7; Rom 8:28"}))
    res = c.get("translations/" + tid).json()
    assert res["translation"] == "1 كورنثوس 13:4-7؛ رومية 8:28"
    assert res["theology"] is None

    # Inline and terminal citations are both translated cleanly
    tid2 = finish(
        c,
        c.post(
            "translate",
            json={
                "text": "As Paul wrote in 1 Cor. 13:4-7 about love (John 3:16).",
                "christian_theology": False,
            },
        ),
    )
    res2 = c.get("translations/" + tid2).json()
    assert "1 كورنثوس 13:4-7" in seen[-1][0]
    assert "3:16" not in seen[-1][0]
    assert res2["translation"].endswith("(يوحنا 3:16).")


def test_style_fidelity_and_bulk(monkeypatch):
    import json

    c = client()
    b1 = finish(
        c,
        c.post(
            "books/upload",
            files={
                "file_in": (
                    "ref1.txt",
                    (
                        "في واقع الأمر، تمضي المسيرة نحو غايتها؛ بيد أن الطريق يحتاج إلى صبرٍ جميل. "
                        "في واقع الأمر، لا بدّ من حفظ المعنى الأصيل."
                    ).encode(),
                )
            },
        ),
    )
    b2 = finish(
        c,
        c.post(
            "books/upload",
            files={
                "file_in": (
                    "ref2.txt",
                    "على نحوٍ متزايد، تتجلى حكمة الكاتب في سياق الحديث عن الرجاء.".encode(),
                )
            },
        ),
    )

    bulk = c.post(
        "glossary/bulk",
        json={"text": "hope | الرجاء\ncovenant = العهد\ninvalid line", "lang": "en"},
    )
    assert bulk.status_code == 200
    assert bulk.json() == {"added": 2, "skipped": 1}

    calls = []

    def mock(text, lang, style, refs, terms, memory, **kwargs):
        calls.append((text, kwargs))
        return engine.ModelResult(translation="في واقع الأمر، يمنحنا الرجاء قوة في المسير.")

    monkeypatch.setattr(api, "generate", mock)
    tid = finish(
        c,
        c.post(
            "translate",
            json={
                "text": "In fact, hope sustains the journey.",
                "book_goal": "كتاب روحي تأملي في الرجاء",
            },
        ),
    )
    r = c.get("translations/" + tid).json()
    assert r["style_memory"] is not None
    assert "style_guide" in calls[-1][1]
    assert calls[-1][1]["book_goal"] == "كتاب روحي تأملي في الرجاء"
    assert r["glossary_used"]["hope"] == "الرجاء"

    # Whole book continuity across sections
    v = finish(
        c,
        c.post(
            "volumes",
            files={
                "file_in": (
                    "book.txt",
                    b"First section about hope.\n\n" + b"This is another sentence. " * 40,
                )
            },
            data={
                "options": json.dumps(
                    {
                        "book_ids": [b1, b2],
                        "book_goal": "حفظ روح المؤلف الهادئة",
                    }
                )
            },
        ),
    )
    assert len(calls) >= 2
    assert "حفظ روح المؤلف الهادئة" in calls[-1][1]["book_goal"]
    assert calls[-1][1].get("continuity")
