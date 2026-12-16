"""Deterministic Arabic construction memory. No training or generated terminology."""

import json
import re
from collections import Counter
from engine import clean, Problem
from store import run, js

# Only a construction attested in approved Arabic prose AND licensed by the
# source relationship can be suggested. Never interpolate raw book text here.
PATTERNS = [
    (
        "استدراك",
        "غير أن …",
        r"غير أن",
        r"but|yet|however|nevertheless|pero|sin embargo|no obstante",
    ),
    (
        "استدراك",
        "ومع ذلك، …",
        r"مع ذلك",
        r"however|still|nevertheless|nonetheless|yet|sin embargo|aun así|no obstante",
    ),
    (
        "استدراك",
        "على الرغم من …",
        r"على الرغم من",
        r"although|even though|despite|in spite of|aunque|a pesar de",
    ),
    ("استدراك", "إلا أن …", r"إلا أن", r"but|yet|however|pero|sin embargo"),
    (
        "تقابل",
        "أمّا … فـ…",
        r"أما\s+[^.؟!\n]{1,85}?\s+ف[ء-ي]+",
        r"as for|whereas|en cuanto a|por su parte",
    ),
    (
        "تقابل",
        "من جهة … ومن جهة أخرى …",
        r"من جهة[^.!؟\n]{1,160}ومن جهة أخرى",
        r"on the one hand|on the other hand|por un lado|por otro lado",
    ),
    (
        "إضافة",
        "ليس … فحسب، بل …",
        r"ليس[^.؟!\n]{1,120}فحسب[، ]+بل",
        r"not only|no s[oó]lo|no solamente",
    ),
    ("إضافة", "فضلًا عن …", r"فضلا عن", r"in addition to|as well as|besides|además de"),
    (
        "تعليل",
        "إذ إنّ …",
        r"إذ إن",
        r"because|since|for this reason|porque|ya que|puesto que",
    ),
    (
        "نتيجة",
        "ومن ثمّ …",
        r"من ثم",
        r"therefore|thus|consequently|hence|por tanto|por lo tanto|así pues",
    ),
    (
        "نتيجة",
        "ولذلك …",
        r"لذلك",
        r"therefore|thus|consequently|so|por ello|por eso|por lo tanto",
    ),
    ("شرط", "إذا … فإنّ …", r"إذا\s+[^.؟!\n]{1,130}فإن", r"if|when|si|cuando"),
    ("تدرّج", "كلما … ازداد …", r"كلما\s+[^.؟!\n]{1,130}ازداد", r"the more|cuanto más"),
    (
        "زمن",
        "ما إن … حتى …",
        r"ما إن\s+[^.؟!\n]{1,100}حتى",
        r"as soon as|no sooner|apenas|en cuanto",
    ),
    ("غاية", "كي …", r"كي", r"in order to|so that|para que|a fin de"),
    (
        "تمثيل",
        "على سبيل المثال، …",
        r"على سبيل المثال",
        r"for example|for instance|por ejemplo",
    ),
    ("تفسير", "بعبارة أخرى، …", r"بعبارة أخرى", r"in other words|en otras palabras"),
    ("توكيد", "لا شكّ أن …", r"لا شك (?:في )?أن", r"no doubt|undoubtedly|sin duda"),
    ("استمرار", "لا يزال …", r"لا يزال", r"still|continues to|sigue|aún"),
    ("مقارنة", "كما لو أنّ …", r"كما لو أن", r"as if|as though|como si"),
    ("استدراك", "بيد أن …", r"بيد أن", r"however|yet|nevertheless|though|sin embargo|pero|no obstante"),
    ("استدراك", "على أن …", r"على أن", r"though|yet|however|although|aunque|sin embargo"),
    ("تخصيص", "لا سيّما …", r"لا سيما", r"especially|particularly|above all|especialmente|sobre todo"),
    ("توكيد", "في واقع الأمر، …", r"في واقع الأمر|في حقيقة الأمر", r"in fact|actually|indeed|de hecho|en realidad"),
    ("توصيف", "على نحوٍ …", r"على نحو", r"in a .{1,20} way|in such a way|de modo|de manera"),
    ("سياق", "في ضوء …", r"في ضوء", r"in light of|in the light of|a la luz de"),
    ("تحييد", "بغضّ النظر عن …", r"بغض النظر عن", r"regardless of|irrespective of|sin importar|independientemente de"),
    ("بديل", "بدلًا من …", r"بدلا من", r"instead of|rather than|en lugar de|en vez de"),
    ("تقابل", "على النقيض من …", r"على النقيض من|بخلاف", r"in contrast to|unlike|contrary to|a diferencia de|por el contrario"),
    ("معاصرة", "بينما …", r"بينما", r"while|whereas|mientras que"),
    ("إسناد", "تبعًا لـ…", r"تبعا ل", r"according to|depending on|según"),
    ("توصيف", "بوصفه …", r"بوصفه|بوصفها|باعتباره|باعتبارها", r"as a|as an|as being|como"),
]
AR_RX = [re.compile(r"(?<!\w)[وف]?(?:" + p + r")(?!\w)") for _, _, p, _ in PATTERNS]
CUES = {f: re.compile(r"\b(?:" + cue + r")\b", re.I) for _, f, _, cue in PATTERNS}
MAX_LINKED_BOOKS = 1000
_STOP = {
    "في", "من", "على", "إلى", "عن", "أن", "إن", "كان", "كانت", "هذا", "هذه",
    "ذلك", "تلك", "التي", "الذي", "الذين", "ما", "لا", "لم", "لن", "قد", "هو",
    "هي", "هم", "مع", "كل", "أو", "ثم", "بل", "حتى", "إذا", "عند", "بين", "بعد",
    "قبل", "غير", "دون", "كما", "لكن", "و", "ف", "ب", "ل", "ك",
}


def _extract_phrases(texts):
    """Extract recurring 2-3 word Arabic phrasing collocations without copying prose."""
    grams = Counter()
    for text in texts:
        for sentence in re.split(r"[.!؟!…\n]+", text):
            words = re.findall(r"[ء-ي]+", sentence)
            for size in (2, 3):
                for i in range(len(words) - size + 1):
                    gram = words[i : i + size]
                    if all(w in _STOP for w in gram):
                        continue
                    if len(" ".join(gram)) < 7:
                        continue
                    grams[" ".join(gram)] += 1
    out = []
    for phrase, n in grams.most_common(40):
        if n < 2:
            break
        if any(rx.search(phrase) for rx in AR_RX):
            continue
        if not any(phrase in existing for existing in out):
            out.append(phrase)
        if len(out) >= 12:
            break
    return out


def profile(rows):
    counts = Counter()
    pages = {}
    sentences = words = commas = semicolons = dashes = verbal = 0
    approved_texts = []
    for row in rows:
        if not row["approved"]:
            continue
        text = clean(row["body"], True)
        approved_texts.append(text)
        semicolons += text.count("؛")
        dashes += text.count("—") + text.count("–")
        for sentence in re.split("[.!؟!…]+", text):
            toks = re.findall("[ء-ي]+", sentence)
            n = len(toks)
            if n >= 3:
                sentences += 1
                words += n
                commas += sentence.count("،")
                if re.match(r"^(?:و|ف)?(?:قد|لقد|كان|كانت|يكون|تكون|يعد|تعد|يظهر|تظهر|يبقى|تبقى|بدأ|بدأت|يبدو|تبدو|[يتنأ][ء-ي]{2,})", toks[0]):
                    verbal += 1
        for i, rx in enumerate(AR_RX):
            n = sum(1 for _ in rx.finditer(text))
            if n:
                counts[i] += n
                pages.setdefault(i, row["num"])
    return dict(
        sentences=sentences,
        words=words,
        commas=commas,
        semicolons=semicolons,
        dashes=dashes,
        verbal=verbal,
        phrases=_extract_phrases(approved_texts),
        patterns=[
            dict(kind=PATTERNS[i][0], form=PATTERNS[i][1], count=n, page=pages[i])
            for i, n in counts.most_common()
        ],
    )


def rebuild(book, rows):
    data = profile(rows)
    run(
        "insert into style_profiles(book,body) values(?,?) on conflict(book) do update set body=excluded.body",
        book,
        js(data),
    )
    return data


def available(owner):
    rows = run(
        "select b.id,b.title,p.body from books b left join style_profiles p on p.book=b.id where b.owner=? and b.status in ('ready','review') and exists(select 1 from chunks c where c.book=b.id) order by b.stamp desc",
        owner,
    )
    result = {}
    for r in rows:
        id = r["id"]
        # Backfill existing indexed books on first use, not on every request.
        data = (
            json.loads(r["body"])
            if r["body"]
            else rebuild(
                id,
                run(
                    "select num,body,approved from pages where book=? order by num", id
                ),
            )
        )
        result[id] = dict(book_id=id, title=r["title"], **data)
    return result


def bind(owner, ids):
    valid = available(owner)
    if ids is None:
        ids = list(valid)
    if len(ids) > MAX_LINKED_BOOKS:
        raise Problem(f"اختر {MAX_LINKED_BOOKS} مرجع أو أقل")
    if any(i not in valid for i in ids):
        raise Problem("أحد المراجع غير متاح. اختر كتبًا مفهرسة من مكتبتك.")
    return list(dict.fromkeys(ids))


def guide(profiles, text):
    if not profiles:
        return None
    ranked = []
    sources = []
    lengths = []
    densities = []
    semi_rates = []
    verbal_rates = []
    phrase_counts = Counter()
    for p in profiles:
        sources.append({"book_id": p["book_id"], "title": p["title"]})
        if p["sentences"]:
            lengths.append(p["words"] / p["sentences"])
            densities.append(p["commas"] / p["sentences"])
            semi_rates.append(p.get("semicolons", 0) / p["sentences"])
            if "verbal" in p:
                verbal_rates.append(p["verbal"] / p["sentences"])
        for ph in p.get("phrases", []):
            phrase_counts[ph] += 1
        for pattern in p["patterns"]:
            if CUES[pattern["form"]].search(text):
                ranked.append({**pattern, "book_id": p["book_id"], "title": p["title"]})
    mean = round(sum(lengths) / len(lengths)) if lengths else None
    cadence = (
        (
            "جمل قصيرة"
            if mean < 11
            else "جمل متوسطة الطول"
            if mean < 22
            else "جمل طويلة مترابطة"
        )
        if mean
        else None
    )
    if cadence and densities and sum(densities) / len(densities) >= 1:
        cadence += " مع فصل الجمل الفرعية بالفاصلة العربية"
    if cadence and semi_rates and sum(semi_rates) / len(semi_rates) >= 0.2:
        cadence += " والربط بالفاصلة المنقوطة"
    if cadence and verbal_rates:
        vr = sum(verbal_rates) / len(verbal_rates)
        if vr >= 0.6:
            cadence += " والميل إلى استهلال الجمل بالأفعال"
        elif vr <= 0.35:
            cadence += " والميل إلى التصدير الاسمي وتوكيد المعنى"
    forms = []
    used = set()
    for x in sorted(ranked, key=lambda x: -x["count"]):
        if x["kind"] not in used:
            forms.append(x)
            used.add(x["kind"])
        if len(forms) >= 4:
            break
    phrases = [ph for ph, _ in phrase_counts.most_common(6)]
    if not cadence and not forms and not phrases:
        return None
    out = dict(sources=sources, average_words=mean, cadence=cadence, patterns=forms)
    if phrases:
        out["phrases"] = phrases
    return out
