"""Opt-in bilingual Christian terminology and reference hints, not a Bible edition."""

import re
from engine import clean

# Canonical names and common citation abbreviations; not a claim about canon.
BOOKS = """التكوين|Genesis|Génesis|Gen|Gén|Gn|Ge
الخروج|Exodus|Éxodo|Exodo|Exod|Exo|Ex|Éx
اللاويين|Leviticus|Levítico|Levitico|Lev|Lv|Le
العدد|Numbers|Números|Numeros|Num|Núm|Nm|Nu
التثنية|Deuteronomy|Deuteronomio|Deut|Deu|Dt
يشوع|Joshua|Josué|Josue|Josh|Jos
القضاة|Judges|Jueces|Judg|Jdg|Jue|Jg
راعوث|Ruth|Rut|Rth|Rt
عزرا|Ezra|Esdras|Ezr|Esd
نحميا|Nehemiah|Nehemías|Nehemias|Neh|Ne
أستير|Esther|Ester|Esth|Est
أيوب|Job|Jb
المزامير|Psalms|Psalm|Salmos|Salmo|Pss|Psa|Psm|Ps|Salm|Sal
الأمثال|Proverbs|Proverbios|Prov|Pro|Pr
الجامعة|Ecclesiastes|Eclesiastés|Eclesiastes|Eccles|Eccl|Ecc|Ecl|Qoh|Ec
نشيد الأنشاد|Song of Solomon|Song of Songs|Cantar de los Cantares|Canticles|Cantares|Cantar|Song|Cant|SoS|SS
إشعياء|Isaiah|Isaías|Isaias|Isa|Is
إرميا|Jeremiah|Jeremías|Jeremias|Jer|Jr|Je
مراثي إرميا|Lamentations|Lamentaciones|Lam|Lm|La
حزقيال|Ezekiel|Ezequiel|Ezek|Eze|Ez
دانيال|Daniel|Dan|Dn|Da
هوشع|Hosea|Oseas|Hos|Os|Ho
يوئيل|Joel|Jl
عاموس|Amos|Amós|Am
عوبديا|Obadiah|Abdías|Abdias|Obad|Abd|Ob
يونان|Jonah|Jonás|Jonas|Jon|Jnh
ميخا|Micah|Miqueas|Mic|Miq|Mi
ناحوم|Nahum|Nahúm|Nah|Na
حبقوق|Habakkuk|Habacuc|Hab
صفنيا|Zephaniah|Sofonías|Sofonias|Zeph|Zep|Sof
حجي|Haggai|Hageo|Hag|Hg|Ag
زكريا|Zechariah|Zacarías|Zacarias|Zech|Zec|Zac
ملاخي|Malachi|Malaquías|Malaquias|Mal|Ml
متى|Matthew|Mateo|Matt|Mat|Mt
مرقس|Mark|Marcos|Mrk|Mk|Mc|Mar
لوقا|Luke|Lucas|Luk|Lk|Lc|Lu
يوحنا|John|Juan|Jhn|Jn|Joh
أعمال الرسل|Acts of the Apostles|Hechos de los Apóstoles|Acts|Hechos|Hech|Hch|Act|Ac
رومية|Romans|Romanos|Rom|Rm|Ro
غلاطية|Galatians|Gálatas|Galatas|Gal|Gál|Ga
أفسس|Ephesians|Efesios|Eph|Ef|Ep
فيلبي|Philippians|Filipenses|Phil|Php|Fil|Flp
كولوسي|Colossians|Colosenses|Col
تيطس|Titus|Tito|Tit
فليمون|Philemon|Filemón|Filemon|Phlm|Phm|Flm
العبرانيين|Hebrews|Hebreos|Heb|He
يعقوب|James|Santiago|Jas|Sant|Stg|Jm
يهوذا|Jude|Judas|Jud|Jds
الرؤيا|Revelation|Apocalipsis|Rev|Apoc|Ap|Re
طوبيا|Tobit|Tobías|Tobias|Tob
يهوديت|Judith|Judit|Jdt
الحكمة|Wisdom of Solomon|Wisdom|Sabiduría|Sabiduria|Wis|Sab
يشوع بن سيراخ|Ecclesiasticus|Sirach|Eclesiástico|Eclesiastico|Sir|Eclo
باروخ|Baruch|Baruc|Bar"""
NUMBERED = """صموئيل|Samuel|Sam|Sm|Sa
ملوك|Kings|Reyes|Kgs|Kg|Ki|Rey|Re
أخبار الأيام|Chronicles|Crónicas|Cronicas|Chron|Chr|Ch|Crón|Cr
كورنثوس|Corinthians|Corintios|Cor|Co
تسالونيكي|Thessalonians|Tesalonicenses|Thess|Thes|Th|Tes
تيموثاوس|Timothy|Timoteo|Tim|Ti|Tm
بطرس|Peter|Pedro|Pet|Pt|Pe
يوحنا|John|Juan|Jhn|Jn|Joh
مكابيين|Maccabees|Macabeos|Macc|Mac"""
NAMES = {}
for numbered, rows in enumerate([BOOKS, NUMBERED]):
    for row in rows.splitlines():
        ar, *aliases = row.split("|")
        for alias in aliases:
            for prefix in (
                (["1", "2", "3"] if ar == "يوحنا" else ["1", "2"]) if numbered else [""]
            ):
                NAMES[prefix + alias.casefold()] = (
                    (prefix + " ") if prefix else ""
                ) + ar
_NUM_WORDS = {
    "1": "1", "i": "1", "1st": "1", "first": "1", "1ª": "1", "1a": "1", "1º": "1", "1o": "1", "primera": "1", "primero": "1",
    "2": "2", "ii": "2", "2nd": "2", "second": "2", "2ª": "2", "2a": "2", "2º": "2", "2o": "2", "segunda": "2", "segundo": "2",
    "3": "3", "iii": "3", "3rd": "3", "third": "3", "3ª": "3", "3a": "3", "3º": "3", "3o": "3", "tercera": "3", "tercero": "3",
}
_ORD_RE = r"(?:III|II|I|1st|2nd|3rd|first|second|third|primera|primero|segunda|segundo|tercera|tercero|[123](?:[ªaºo]|\.)?)"
_BASE_ALIASES = "|".join(
    re.escape(x)
    for x in sorted(
        {k.lstrip("123") for k in NAMES} | set(NAMES),
        key=len,
        reverse=True,
    )
)
_VERSE_NUM = r"\d{1,3}(?:\s*[:]\s*\d{1,3}(?:\s*[-–]\s*\d{1,3}(?:\s*[:]\s*\d{1,3})?)?(?:\s*,\s*\d{1,3}(?:\s*[-–]\s*\d{1,3})?)*|\s*,\s*\d{1,3}(?:\s*[-–]\s*\d{1,3})?)"
REF = re.compile(
    r"(?<!\w)(?:(?P<ord>" + _ORD_RE + r")\s*)?(?P<name>" + _BASE_ALIASES + r")\.?\s+(?P<num>" + _VERSE_NUM + r")(?!\d)",
    re.I,
)
_PAREN_CH = re.compile(
    r"\(\s*(?:(?P<ord>" + _ORD_RE + r")\s*)?(?P<name>" + _BASE_ALIASES + r")\.?\s+(?P<num>\d{1,3}(?:\s*[-–]\s*\d{1,3})?)\s*\)",
    re.I,
)


def _norm_num(raw):
    # Preserve chapter:verse and comma-lists cleanly; convert Spanish "3,16" to "3:16".
    s = re.sub(r"\s+", "", raw)
    if ":" not in s and "," in s:
        s = s.replace(",", ":", 1)
    else:
        s = s.replace(",", "، ")
    return s


def _resolve_book(ord_raw, name_raw):
    name = name_raw.casefold()
    if ord_raw:
        digit = _NUM_WORDS.get(ord_raw.rstrip(".").casefold(), "")
        if digit and (digit + name) in NAMES:
            return NAMES[digit + name]
        return None
    return NAMES.get(name)


def references(text):
    result = []
    seen_spans = []
    for m in REF.finditer(text):
        ar_book = _resolve_book(m["ord"], m["name"])
        if not ar_book:
            continue
        seen_spans.append(m.span())
        result.append(
            {
                "source": m[0],
                "target": ar_book + " " + _norm_num(m["num"]),
                "span": m.span(),
            }
        )
    for m in _PAREN_CH.finditer(text):
        if any(a < m.end() and b > m.start() for a, b in seen_spans):
            continue
        if len(m["name"]) < 3:
            continue
        ar_book = _resolve_book(m["ord"], m["name"])
        if not ar_book:
            continue
        result.append(
            {
                "source": m[0][1:-1].strip(),
                "target": ar_book + " " + re.sub(r"\s+", "", m["num"]),
                "span": m.span(),
            }
        )
    result.sort(key=lambda x: x["span"][0])
    return [{"source": r["source"], "target": r["target"]} for r in result]


# Specific phrases win over their components. Alternatives are suggestions, not equivalences across traditions.
ENTRIES = """the Word became flesh|el Verbo se hizo carne|الكلمة صار جسدًا|تعبير يوحنّاوي عن التجسد، لا عن اللحم بالمعنى المادي.
the Word was made flesh|el Verbo fue hecho carne|الكلمة صار جسدًا|تعبير يوحنّاوي عن التجسد.
in the beginning|en el principio|في البدء|تعبير افتتاحي في سياق الخلق أو مقدمة إنجيل يوحنا.
three persons|tres personas|ثلاثة أقانيم|يُقصد بالأقانيم التمييز في الثالوث لا ثلاثة أفراد بشريين.
one God|un solo Dios|إله واحد|حافظ على دلالة الوحدانية ولا تجعلها علاقة تبعيض.
one essence|una esencia|جوهر واحد|الوحدة هنا للجوهر، لا للأقنوم.
through faith|por medio de la fe|بالإيمان|بيان الواسطة لا الاستحقاق.
you have been saved|sois salvos|خلصتم|الفعل في سياق الخلاص، ولا يضاف إليه تفسير مذهبي.
by grace|por gracia|بالنعمة|في سياق الخلاص تشير إلى النعمة لا الرشاقة.
justification by faith|justificación por la fe|التبرير بالإيمان|حافظ على علاقة التبرير بالإيمان دون إضافة قيد مذهبي.
body of Christ|cuerpo de Cristo|جسد المسيح|لا تحسم بين المعنى الكنسي والأسراري والجسدي بلا قرينة.
fruit of the Spirit|fruto del Espíritu|ثمر الروح|تعبير كتابي عن الثمر الروحي.
original sin|pecado original|الخطيئة الأصلية|انقل اصطلاح المصدر بلا استنتاج عن وراثة الذنب.
forgiveness of sins|perdón de los pecados|مغفرة الخطايا|تعبير خلاصي عن الغفران.
Holy Spirit|Espíritu Santo|الروح القدس|اسم أقنومي؛ لا يُترجم بالروح المعنوية.
Holy Ghost|Santo Espíritu|الروح القدس|تعبير كتابي عن الروح القدس، لا عن شبح.
Son of Man|Hijo del Hombre|ابن الإنسان|لقب كتابي؛ احفظ الصيغة دون تفسير زائد.
Son of God|Hijo de Dios|ابن الله|لقب في النص المسيحي؛ لا تضف تفسيرًا للبنوّة.
Lamb of God|Cordero de Dios|حمل الله|لقب رمزي، لا وصف حيواني حرفي.
Kingdom of God|reino de Dios|ملكوت الله|مصطلح إنجيلي لا اسم دولة.
kingdom of heaven|reino de los cielos|ملكوت السماوات|حافظ على التمييز بين الصيغ الكتابية.
Word of God|Palabra de Dios|كلمة الله|قد يُقصد الإعلان أو شخص المسيح؛ لا تحسم ما لم يحسمه النص.
only begotten Son|Hijo unigénito|الابن الوحيد|تعبير عن بنوّة المسيح؛ لا تضف شرحًا لطبيعتها.
only-begotten Son|unigénito Hijo|الابن الوحيد|تعبير عن بنوّة المسيح.
Jesus Christ|Jesucristo|يسوع المسيح|الاسم واللقب معًا.
Christ|Cristo|المسيح|لقب المسيح لا اسم عائلة.
Jesus|Jesús|يسوع|اسم علم في الاستعمال المسيحي.
Trinity|Trinidad|الثالوث|لا تخلط بين الجوهر والأقنوم.
hypostatic union|unión hipostática|الاتحاد الأقنومي|مصطلح مسيحاني يختلف عن الاتحاد المعنوي.
hypostasis|hipóstasis|الأقنوم|في الاصطلاح الثالوثي، لا يُساوى بالجوهر.
consubstantial|consustancial|مساوٍ في الجوهر|تعبير اصطلاحي في سياق قانون الإيمان.
incarnation|encarnación|التجسد|مصطلح مسيحاني، لا التناسخ.
resurrection|resurrección|القيامة|في سياق القيامة من الأموات.
ascension|ascensión|الصعود|في سياق صعود المسيح.
second coming|segunda venida|المجيء الثاني|تعبير إسخاتولوجي.
atonement|expiación|الكفارة|لا تضف نظرية محددة للكفارة.
redemption|redención|الفداء|ميّز الفداء عن الخلاص والتبرير.
salvation|salvación|الخلاص|في الحديث عن عمل الخلاص.
justification|justificación|التبرير|ميّز التبرير عن التقديس.
sanctification|santificación|التقديس|مصطلح مستقل عن التبرير.
righteousness|justicia|البر|في سياق البر أمام الله، لا كل استعمال للعدالة.
repentance|arrepentimiento|التوبة|مصطلح روحي يختلف عن مجرد الندم.
eternal life|vida eterna|الحياة الأبدية|تعبير كتابي.
new covenant|nuevo pacto|العهد الجديد|العهد بمعنى الميثاق، لا مجموعة الأسفار.
old covenant|antiguo pacto|العهد القديم|العهد بمعنى الميثاق.
New Testament|Nuevo Testamento|العهد الجديد|تسمية مجموعة أسفار.
Old Testament|Antiguo Testamento|العهد القديم|تسمية مجموعة أسفار.
covenant|pacto|العهد|ميثاق لا وصية ميراث.
scripture|Escritura|الكتاب المقدس|عند الإشارة للنص الكتابي، وليس فعل الكتابة.
Scriptures|Escrituras|الكتب المقدسة|تسمية كتابية للأسفار.
gospel|evangelio|الإنجيل|قد يدل على البشارة أو السفر بحسب السياق.
baptism|bautismo|المعمودية|اصطلاح كنسي. لا تضف موقفًا من كيفية الممارسة.
Eucharist|Eucaristía|الإفخارستيا/الإفخارستية|تسمية كنسية؛ يُراعى اصطلاح المرجع.
Lord's Supper|Cena del Señor|عشاء الرب|احتفظ بتسمية المصدر دون استنتاج مذهبي.
Paraclete|Paráclito|المعزّي/البارقليط|لقب في سياق خطاب الوداع؛ يختلف التعريب بين المراجع.
apostle|apóstol|رسول|اصطلاح رسولي في السياق الكنسي.
disciple|discípulo|تلميذ|ميّز التلميذ عن الرسول.
faith|fe|الإيمان|في سياق الإيمان بالله.
sin|pecado|الخطيئة/الخطية|تختلف الصياغة العربية بين المراجع.
grace|gracia|النعمة|في السياق الخلاصي لا الأناقة أو المهلة.
flesh|carne|الجسد|قد يدل على الجسد أو البشرية أو ميل الإنسان؛ لا تفسره بالخطيئة تلقائيًا.
Spirit|Espíritu|الروح|لا تضف وصف «القدس» من عندك.
Word|Verbo|الكلمة|لقب للمسيح في سياق مقدمة إنجيل يوحنا.
Logos|Logos|الكلمة/اللوغوس|المعنى اليوحنّاوي يختلف عن المعنى الفلسفي.
persons|personas|أقانيم|في الحديث عن الثالوث لا تعني أشخاصًا بشريين.
person|persona|أقنوم|في السياق الثالوثي والمسيحاني فقط.
essence|esencia|الجوهر|في سياق وحدة الجوهر لا مرادف للأقنوم.
substance|sustancia|الجوهر|في الاصطلاح الثالوثي لا المادة.
two natures|dos naturalezas|طبيعتان|حافظ على العدد والمعنى كما وردا دون إعادة تفسير عقائدي."""
ANCHOR = r"\b(?:god|lord|christ|jesus|sin|faith|saved|salvation|bible|gospel|church|apostle|scripture|baptism|prayer|cross|holy|paul|trinity|grace|dios|señor|cristo|jesucristo|jesús|pecado|fe|salvación|salvos?|salvados?|biblia|evangelio|iglesia|santo|pablo|cruz|gracia)\b"
TRI = r"\b(?:trinity|triune|godhead|divine|hypostasis|one god|one essence|one substance|father.{0,30}son|trinidad|trino|divin[oa]s?|un solo dios|una esencia|una sustancia|padre.{0,30}hijo)\b"
JOHN = r"\b(?:in the beginning|en el principio|al principio|became flesh|was made flesh|se hizo carne|fue hecho carne|was god|era dios|with god|con dios|incarnation|encarnación|john 1:|juan 1:)"
RULES = {
    "Word": (
        JOHN,
        r"\b(?:a word|last word|first word|password|verbo regular)\b",
        "اللفظ قد يعني كلمة عادية أو فعلًا نحويًا، فلا يُفرض اللقب.",
    ),
    "Logos": (
        JOHN + "|" + ANCHOR,
        r"philosoph|filosof|brand|company",
        "قد يكون مفهومًا فلسفيًا أو شعارًا.",
    ),
    "grace": (
        r"\b(?:god|jesus|christ|saved|salvation|faith|sin|lord|divine|dios|jesús|cristo|señor|fe|salvación|salvos?|salvados?|divina)\b",
        r"grace period|with grace|saving grace of the|per[ií]odo de gracia|con gracia|hace gracia|bail[aó]|danc",
        "قد تكون نعمة أو مهلة أو رشاقة حسب الجملة.",
    ),
    "flesh": (
        JOHN + "|" + ANCHOR,
        r"fruit|meat|food|fruta|comida|asada",
        "ميّز بين اللحم والجسد والاستعمال المجازي.",
    ),
    "Spirit": (
        ANCHOR,
        r"team spirit|spirit of the law|espíritu de equipo",
        "قد يكون روح الإنسان أو المعنى المجازي.",
    ),
    "righteousness": (
        ANCHOR,
        r"court|social justice|justicia social|tribunal",
        "ميّز البر عن العدل بحسب السياق.",
    ),
    "justification": (
        ANCHOR,
        r"cost|expense|gasto|budget",
        "هل المقصود التبرير اللاهوتي أم تسويغ فعل؟",
    ),
    "faith": (
        ANCHOR,
        r"good faith|buena fe|lost faith in the",
        "قد تعني الثقة أو حسن النية.",
    ),
    "scripture": (
        ANCHOR,
        r"writing|handwriting|escritura pública",
        "قد تعني الكتابة أو الوثيقة لا الكتاب المقدس.",
    ),
}
for term in (
    "person",
    "persons",
    "three persons",
    "essence",
    "substance",
    "two natures",
    "one essence",
):
    RULES[term] = (
        TRI + r"|\b(?:christ|cristo|christology|cristología)\b",
        r"chemical|química|people|cada persona",
        "لا تُفرض دلالة أقنومية أو جوهرية دون قرينة لاهوتية.",
    )
LEX = []
for row in ENTRIES.splitlines():
    en, es, targets, note = row.split("|")
    LEX.append((en, es, targets.split("/"), note))
LEX.sort(key=lambda x: -max(len(x[0]), len(x[1])))


def analyze(text, lang, terms, refs):
    citations = references(text)
    matched = []
    taken = []
    local_terms = {s.casefold(): v for s, v in terms.items()}
    for en, es, targets, note in sorted(
        LEX, key=lambda x: -len(x[0 if lang == "en" else 1])
    ):
        key = en if lang == "en" else es
        for m in re.finditer(r"(?<!\w)" + re.escape(key) + r"(?!\w)", text, re.I):
            if any(a < m.end() and b > m.start() for a, b in taken):
                continue
            if key.casefold() not in local_terms and any(
                re.search(r"(?<!\w)" + re.escape(s) + r"(?!\w)", key, re.I)
                for s in terms
            ):
                continue
            taken.append(m.span())
            src = m[0]
            selected = targets[0]
            origin = "اصطلاح مسيحي"
            ref_id = None
            left = re.split(r"[.!?;\n]", text[: m.start()])[-1]
            right = re.split(r"[.!?;\n]", text[m.end() :])[0]
            context = (left + src + right).strip()
            if src.casefold() in local_terms:
                selected = local_terms[src.casefold()]
                origin = "قاموسك"
                note_used = "الأولوية للمقابل الذي اعتمدته."
            elif any(
                re.search(r"(?<!\w)" + re.escape(key) + r"(?!\w)", s, re.I)
                for s in terms
            ):
                continue
            else:
                note_used = note
                if en in RULES:
                    pos, neg, uncertain = RULES[en]
                    if re.search(neg, context, re.I) or not re.search(
                        pos, context, re.I
                    ):
                        selected = None
                        origin = "يحتاج سياقًا"
                        note_used = uncertain
                if selected and len(targets) > 1:
                    for ref in refs:
                        found = [
                            t
                            for t in targets
                            if clean(t, True) in clean(ref["text"], True)
                        ]
                        if len(found) == 1:
                            selected = found[0]
                            ref_id = ref["id"]
                            origin = "مصطلح وارد في " + ref["title"]
                            break
            if any(
                x["source"].casefold() == src.casefold() and x["target"] == selected
                for x in matched
            ):
                continue
            matched.append(
                dict(
                    source=src,
                    target=selected,
                    reason=note_used,
                    origin=origin,
                    chunk_id=ref_id,
                    variants=len(targets) > 1,
                )
            )
    return dict(terms=matched, citations=citations)


def instruction(hints):
    guidance = " ترجم بمصطلحات عربية مسيحية كتابية. التزم بموقف المؤلف دون فرض مذهب أو إضافة شرح أو آية. لا تنسب ترجمتك لنسخة كتابية. احفظ الشواهد وأرقامها. قاموس المستخدم أولى."
    pairs = [
        x["source"] + " = " + x["target"]
        for x in hints["terms"]
        if x["target"] and x["origin"] != "قاموسك"
    ]
    if pairs:
        guidance += " بحسب سياق كل ورود ومع مراعاة الإعراب: " + "؛ ".join(pairs) + "."
    if hints["citations"]:
        guidance += " الشواهد: " + "؛ ".join(x["target"] for x in hints["citations"])
    return guidance


def direct(text, hints):
    # Only render fully covered clauses; anything not matched stays with the LLM.
    source = text.strip()
    key = source.rstrip(".!").casefold()
    end = source[len(key) :]
    for entry in hints["citations"] + hints["terms"]:
        if entry["target"] and key == entry["source"].casefold():
            return entry["target"] + end
    if hints["citations"]:
        # Render inputs consisting solely of one or more Bible citations (with delimiters/parentheses).
        candidate = replace_citations(source, hints["citations"])
        remainder = candidate
        for c in hints["citations"]:
            remainder = remainder.replace(c["target"], "")
        if re.fullmatch(r"[\s()\[\].,;؛،:–\-/&]+|(?:[\s()\[\].,;؛،:–\-/&]*(?:and|y|و|cf\.?|see|véase))+[\s()\[\].,;؛،:–\-/&]*", remainder, re.I):
            candidate = re.sub(r"\s*;\s*", "؛ ", candidate)
            candidate = re.sub(r"\b(?:and|y)\b", "و", candidate, flags=re.I)
            candidate = re.sub(r"\b(?:cf\.?|see|véase)\b", "انظر", candidate, flags=re.I)
            return candidate
    if len(key) > 220:
        return None
    covered = key
    for term in sorted(hints["terms"], key=lambda x: -len(x["source"])):
        if term["target"]:
            covered = re.sub(
                r"(?<!\w)" + re.escape(term["source"].casefold()) + r"(?!\w)",
                term["target"],
                covered,
            )
    # Small, closed set of bilingual grammatical frames. No free-text additions.
    for pattern, translation in [
        (r"في البدء (?:was the|era el) (الكلمة)", r"في البدء كان \1"),
        (
            r"(?:the |la )?(الثالوث|الله) (?:is|es) (إله واحد|جوهر واحد) (?:in|en) (ثلاثة أقانيم)",
            r"\1 \2 في \3",
        ),
        (r"(بالنعمة) (خلصتم) (بالإيمان)", r"\1 \2 \3"),
    ]:
        m = re.fullmatch(pattern, covered)
        if m:
            return m.expand(translation) + end
    return None


def citation_suffix(text, hints):
    # Protect terminal citations from changes by the generative model.
    for c in reversed(hints["citations"]):
        match = re.search(
            r"\s*\(\s*" + re.escape(c["source"]) + r"\s*\)([.!?]?)\s*$", text, re.I
        )
        if match and match.start() > 0:
            return text[: match.start()], " (" + c["target"] + ")" + match[1]
    return text, ""


def replace_citations(text, citations):
    """Translate inline Bible citations in text to Arabic so the LLM keeps them exact."""
    out = text
    for c in sorted(citations, key=lambda x: -len(x["source"])):
        out = re.sub(
            r"(?<!\w)" + re.escape(c["source"]) + r"(?!\w)",
            c["target"],
            out,
            flags=re.I,
        )
    return out


def citation_instruction(citations):
    if not citations:
        return ""
    return " حافظ على الشواهد الكتابية المترجمة وأرقامها كما وردت تمامًا: " + "؛ ".join(
        c["target"] for c in citations
    )


def check_output(hints, out):
    normalized = clean(out, True)
    for ref in hints["citations"]:
        if re.sub(r"\s", "", ref["target"]) not in re.sub(r"\s", "", normalized):
            yield "راجع اسم السفر وأرقام الشاهد: " + ref["target"]
    for term in hints["terms"]:
        if not term["target"] or term["origin"] == "قاموسك":
            continue
        # Conservative surface check; do not rewrite inflected Arabic.
        words = clean(term["target"], True).split()
        if not all(w.removeprefix("ال") in normalized for w in words):
            yield (
                "راجع صياغة المصطلح في السياق: "
                + term["source"]
                + " ← "
                + term["target"]
            )
