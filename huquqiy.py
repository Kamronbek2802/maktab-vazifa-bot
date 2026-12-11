"""⚖️ Sayohat va tadbirlarning huquqiy hujjatlari (Word). Bazaga tegmaydi: hammasi ctx lug'atidan quriladi.

Asos: Maktabgacha va maktab ta'limi vazirining 2026-yil 6-avgustdagi 288-son buyrug'i, 1-ilova (6–9, 16, 17, 19, 20-bandlar)
va maktabning Buxoro safari buyrug'i (shakli). Matnlar yangi alifboda; F.I.Sh. va kiritilgan ma'lumotlar o'zgartirilmaydi.

ctx: kind ("trip" | "event"), title, place, address, goal, day, day_to (date), dep, ret, meet, time, dur, cls, n, lead {name, post, phone},
     staff [{name, post, phone, duty}], transport {kind, label, plate, driver, phone, license, company, insurance, tech}, stay, food, medic,
     clinic, kit, program [qator], risks, rules, emerg, escort, evac, cond, phone, guests, audience,
     kids [{fio, birth, cls, parent, phone, note, consent, consent_by, consent_at}],
     checks [{label, at, missing, total, by}], report {goal, active, mood, safety, org, cases, ideas}, costs [{item, qty, amount}]
"""
from copy import deepcopy
from io import BytesIO

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

OY = ["", "yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"]
BOSH = "________________"
ASOS = ("Özbekiston Respublikasining «Bola huquqlarining kafolatlari töğrisida»gi 2008-yil 7-yanvardagi ÖRQ-139-son va «Ta’lim töğrisida»gi "
        "2020-yil 23-sentabrdagi ÖRQ-637-son qonunlari, Maktabgaça va maktab ta’limi vazirining 2026-yil 6-avgustdagi 288-son buyruği "
        "bilan tasdiqlangan Tartib (1-ilova) asosida")
DOCS = {
    "buyruq": "Buyruq loyihasi",
    "reja": "Taşkiliy reja va xavfsizlik çoralari",
    "royxat": "Iştirokçilar röyxati",
    "rozilik": "Ota-ona xabarnomasi va rozilik xati",
    "yoriqnoma": "Xavfsizlik yöriqnomasi va imzo varaqasi",
    "masul": "Mas’ul şaxslar majburiyatnomasi",
    "transport": "Transport tekşiruv varaqasi",
    "malumotnoma": "Yakuniy tahliliy ma’lumotnoma",
}
TRIP_DOCS = list(DOCS)
EVENT_DOCS = [k for k in DOCS if k != "transport"]
HEADED = {"buyruq", "reja", "royxat", "malumotnoma"}           # maktab blankida chiqadiganlari
RULES_TRIP = [
    "Guruhdan ajralmang, rahbarning ruxsatisiz heç qayerga ketmang; belgilangan joy va vaqtda yiğiling.",
    "Transportga faqat rahbar ruxsati bilan çiqing va tuşing; harakat paytida örningizdan turmang, xavfsizlik kamarini taqing, derazadan qöl va boş çiqarmang.",
    "Yöl harakati qoidalariga amal qiling, yöldan faqat piyodalar ötiş joyidan, guruh bilan öting.",
    "Suv havzalari, tik qiyaliklar, qurilişlar va elektr jihozlariga yaqinlaşmang.",
    "Notaniş şaxslar bilan ketmang, ulardan ovqat, içimlik yoki buyum olmang.",
    "Notaniş ösimlik, meva va qöziqorinlarni yemang, hayvonlarga tegmang.",
    "Olov yoqiş, pirotexnika, ötkir va xavfli buyumlar olib yuriş taqiqlanadi.",
    "Muzey, yodgorlik va jamoat joylarida tartib saqlang, buyumlarga zarar yetkazmang, atrof-muhitni toza tuting.",
    "Özingizni yomon his qilsangiz yoki jarohat olsangiz, darhol rahbarga ayting.",
    "Adaşib qolsangiz, joyingizdan jilmang, guruh rahbariga telefon qiling yoki joy xodimlaridan yordam sörang.",
]
RULES_EVENT = [
    "Zalga tartib bilan kiring va çiqing, özingizga belgilangan joyga ötiring.",
    "Sahna, ovoz va yoritiş jihozlariga, rozetka va simlarga tegmang.",
    "Evakuatsiya yölaklari va çiqiş eşiklarini tösmang, zinapoyada yugurmang.",
    "Olov, pirotexnika va xavfli buyumlardan foydalaniş taqiqlanadi.",
    "Xavf belgisi berilsa, vahimaga tuşmang, mas’ul xodim körsatmasi bilan eng yaqin çiqişdan çiqing.",
    "Tadbir vaqtida binodan ruxsatsiz çiqmang.",
    "Özingizni yomon his qilsangiz, darhol mas’ul xodimga ayting.",
    "Bir-biringizga hurmat bilan munosabatda böling; haqorat, kamsitiş va majburlaşga yöl qöyilmaydi.",
]
EMERG = ("Bolalar hayoti yoki soğliğiga xavf tuğilsa, {t} darhol töxtatiladi; bolalar xavfsiz joyga olib çiqiladi; birinçi yordam körsatiladi; 103 (tez yordam), "
         "101 (yonğin), 102 (içki işlar) yoki 112 ga qönğiroq qilinadi; ota-onalar va maktab ma’muriyati darhol xabardor qilinadi; holat belgilangan tartibda qayd etiladi.")
SANA_JOYI = "«___» ______________ 20___-yil"


def kun(d) -> str:
    return f"{d.year}-yil {d.day}-{OY[d.month]}"


def _v(x) -> str:
    return str(x or "").strip() or BOSH


def _ga(x) -> str:
    """Jo'nalish qo'shimchasi: Buxoroga, Samarqandga, bog'ga, Chorvoqqa, parkka."""
    x = _v(x)
    return x + ("qa" if x[-1] in "qQ" else "ka" if x[-1] in "kK" else "ga")


def _kunlar(c) -> str:
    a, b = c["day"], c.get("day_to") or c["day"]
    if a == b:
        return f"{kun(a)} kuni"
    if (a.year, a.month) == (b.year, b.month):
        return f"{a.year}-yil {a.day}–{b.day}-{OY[a.month]} kunlari"
    return f"{kun(a)}dan {kun(b)}gaça"


def _xodim(p, tel=True) -> str:
    return ", ".join(x for x in (p.get("name"), p.get("post"), f"tel.: {p['phone']}" if tel and p.get("phone") else "") if x)


def _som(n) -> str:
    return f"{int(n or 0):,}".replace(",", " ")


class W:
    """Word yozuvchi: blank (logotipli sarlavha) kerakli hujjatlar boshida takrorlanadi."""

    def __init__(self, blank):
        self.doc = Document(BytesIO(blank)) if blank else Document()
        self.body = self.doc.element.body
        self.head = [deepcopy(e) for e in self.body if not e.tag.endswith("}sectPr")] if blank else []
        for e in list(self.body):
            if not e.tag.endswith("}sectPr"):
                self.body.remove(e)
        if not blank:
            for s in self.doc.sections:
                s.page_height, s.page_width = Cm(29.7), Cm(21)
                s.top_margin, s.bottom_margin, s.left_margin, s.right_margin = Cm(2), Cm(1.8), Cm(2.5), Cm(1.5)
        s = self.doc.sections[-1]
        self.width = (s.page_width - s.left_margin - s.right_margin) / 360000      # sm
        st = self.doc.styles["Normal"]
        st.font.name, st.font.size = "Times New Roman", Pt(12)
        st.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "Times New Roman")
        self.started = False
        self.brk = False

    def page(self, req, head=False):
        """Yangi sahifa (birinchisidan tashqari); head — maktab blanki yoki nomi."""
        self.brk = self.started
        self.started = True
        if head and self.head:
            if self.brk:
                p = self.doc.add_paragraph()
                p.paragraph_format.space_after = Pt(0)
                p.add_run().add_break(WD_BREAK.PAGE)
                self.brk = False
            for e in self.head:
                self.body.insert(len(self.body) - 1, deepcopy(e))
        elif head:
            self.p((req.get("maktab") or BOSH).upper(), "c", True, 13, after=2)

    def p(self, text="", al="j", bold=False, size=None, before=0, after=4, indent=0.0, left=0.0, italic=False, keep=False):
        q = self.doc.add_paragraph()
        if al == "j" and "____" in text:              # chiziqli qator kengaytirilmaydi
            al = "l"
        q.alignment = {"c": WD_ALIGN_PARAGRAPH.CENTER, "l": WD_ALIGN_PARAGRAPH.LEFT, "r": WD_ALIGN_PARAGRAPH.RIGHT, "j": WD_ALIGN_PARAGRAPH.JUSTIFY}[al]
        f = q.paragraph_format
        f.space_before, f.space_after = Pt(before), Pt(after)
        f.page_break_before, self.brk = self.brk, False
        f.keep_with_next = keep
        if indent:
            f.first_line_indent = Cm(indent)
        if left:
            f.left_indent = Cm(left)
        r = q.add_run(text)
        r.bold, r.italic = bold, italic
        if size:
            r.font.size = Pt(size)
        return q

    def title(self, *lines):
        for i, t in enumerate(lines):
            self.p(t, "c", True, 14 if i == 0 else 13, before=6 if i == 0 else 0, after=3 if i < len(lines) - 1 else 8, keep=True)

    def h(self, t):
        self.p(t, "l", True, before=6, after=3, keep=True)

    def t(self, head, rows, widths, size=11, firstbold=False):
        tb = self.doc.add_table(rows=1 if head else 0, cols=len(widths))
        tb.style = "Table Grid"
        tb.autofit = False
        k = self.width / sum(widths)
        if head:
            for i, x in enumerate(head):
                tb.rows[0].cells[i].paragraphs[0].add_run(x).bold = True
            e = OxmlElement("w:tblHeader")
            e.set(qn("w:val"), "true")
            tb.rows[0]._tr.get_or_add_trPr().append(e)
        for row in rows:
            cs = tb.add_row().cells
            for i, x in enumerate(row):
                cs[i].paragraphs[0].add_run(str(x if x is not None else "")).bold = firstbold and i == 0
        for row in tb.rows:
            e = OxmlElement("w:cantSplit")
            e.set(qn("w:val"), "true")
            row._tr.get_or_add_trPr().append(e)
            cells = row.cells
            for i, w in enumerate(widths):
                cells[i].width = Cm(w * k)
                for q in cells[i].paragraphs:
                    q.paragraph_format.space_after = Pt(0)
                    for r in q.runs:
                        r.font.size = Pt(size)
        self.p("", after=0, size=5)
        return tb

    def kv(self, rows, size=11.5):
        self.t(None, [(a, _v(b)) for a, b in rows], (5.2, 11.8), size, True)

    def sign(self, rows):
        """Imzo qatorlari: (lavozim, F.I.Sh.)"""
        self.p("", after=2, size=6, keep=True)
        tb = self.doc.add_table(rows=0, cols=3)
        tb.autofit = False
        for a, b in rows:
            cs = tb.add_row().cells
            for c, x, w, al in zip(cs, (a, "" if b == " " else "____________", b or BOSH), (.46, .2, .34), (WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.RIGHT)):
                c.width = Cm(self.width * w)
                q = c.paragraphs[0]
                q.alignment = al
                q.paragraph_format.space_after = Pt(8)
                r = q.add_run(x)
                r.bold = c is cs[0]
                r.font.size = Pt(12)

    def approve(self, req):
        for i, x in enumerate(("TASDIQLAYMAN", f"{req.get('maktab') or 'Maktab'} direktori", f"____________ {req.get('direktor') or BOSH}", SANA_JOYI)):
            self.p(x, "l", i == 0, 12, after=0, left=self.width * .56)
        self.p("", after=0, size=6)

    def out(self):
        b = BytesIO()
        self.doc.save(b)
        return b.getvalue()


def _trip(c) -> bool:
    return c["kind"] == "trip"


def _n(c) -> int:
    return c.get("n") or len(c.get("kids") or [])


def _team(c) -> list:
    return [x for x in [c.get("lead") or {}] + (c.get("staff") or []) if x.get("name")]


def _transport_txt(c) -> str:
    t = c.get("transport") or {}
    return ", ".join(x for x in (t.get("label"), f"davlat raqami {t['plate']}" if t.get("plate") else "", f"haydovçi {t['driver']}" if t.get("driver") else "",
                                 f"tel.: {t['phone']}" if t.get("phone") else "", t.get("company")) if x)


def d_buyruq(w, c, req):
    trip, L, S = _trip(c), c.get("lead") or {}, c.get("staff") or []
    place, n = _v(c.get("place")), _n(c)
    w.p("BUYRUQ", "c", True, 16, before=4, after=6, keep=True)
    tb = w.doc.add_table(rows=1, cols=2)
    for q, x, al in zip(tb.rows[0].cells, ("№ ________", SANA_JOYI), (WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.RIGHT)):
        q.paragraphs[0].alignment = al
        q.paragraphs[0].add_run(x)
    w.p(f"Öquvçilarni {_ga(place)} sayohatga olib boriş töğrisida" if trip else f"«{c['title']}» tadbirini ötkaziş töğrisida", "l", True, before=6, after=8)
    goal = str(c.get("goal") or "").strip().rstrip(".")
    if goal.lower().endswith("maqsadida"):
        goal = goal[:-9].strip()
    w.p(ASOS + (f", {goal[:1].lower() + goal[1:]} maqsadida" if goal else ", öquvçilarning bilimi va dunyoqaraşini kengaytiriş, ma’naviy-ma’rifiy tarbiyasini kuçaytiriş maqsadida"), indent=1)
    w.p("BUYURAMAN:", "c", True, before=4, after=4, keep=True)
    b = []
    if trip:
        b.append(f"{_kunlar(c)} {_v(c.get('cls'))} öquvçilaridan iborat {n or '____'} nafar guruhning {_ga(place)} sayohati taşkil etilsin (öquvçilar röyxati ilova qilinadi).")
        b.append(f"Guruhning yölga çiqişi {kun(c['day'])} kuni soat {c.get('dep') or '____'} da, yiğiliş joyi — {c.get('meet') or 'maktab hovlisi'} etib belgilansin. "
                 f"Sayohat {kun(c.get('day_to') or c['day'])} kuni soat {c.get('ret') or '____'} da yakunlansin, öquvçilar ota-onalariga (qonuniy vakillariga) yiğiliş joyida topşirilsin.")
        b.append(f"Guruh rahbari etib {_v(_xodim(L, False))}" + (f", yordamçi rahbarlar etib {'; '.join(_xodim(x, False) for x in S)}" if S else "") + " tayinlansin.")
        b.append("Guruh rahbari va yordamçi rahbarlar sayohat davomida öquvçilarning hayoti, soğliği va xavfsizligi uçun mas’ul etib belgilansin.")
        b.append("Guruh rahbari Tartibning 7-bandiga köra xavf darajasini baholasin; 9-bandiga köra ota-onalarni (qonuniy vakillarni) xabardor qilib, yozma yoki elektron "
                 "roziligini olsin; öquvçilarni xavfsizlik yöriqnomasi bilan imzo qöydirib taniştirsin; yölga çiqişda, manzilda va qaytişda yöqlama ötkazsin; birinçi yordam dori qutisi bölişini ta’minlasin.")
        if (c.get("transport") or {}).get("kind") in ("bus", "car"):
            b.append(f"Transport ({_transport_txt(c) or 'avtobus'}) texnik soz holatda, suğurta va haydovçi hujjatlari tekşirilgan holda jalb qilinsin; transport tekşiruv varaqasi rasmiylaştirilsin.")
        more = "; ".join(x for x in (f"tunaş joyi — {c['stay']}" if c.get("stay") else "", f"ovqatlaniş — {c['food']}" if c.get("food") else "") if x)
        if c.get("day_to") and c["day_to"] != c["day"]:
            b.append("Tunaş joyi va ovqatlaniş masalalari oldindan kelişib olinsin" + (f" ({more})." if more else "."))
        elif more:
            b.append(f"Ovqatlaniş taşkil etilsin: {c.get('food')}.")
    else:
        b.append(f"{_kunlar(c)} soat {c.get('time') or '____'} da «{c['title']}» tadbiri ötkazilsin. Joyi: {place}. Iştirokçilar: {_v(c.get('audience') or c.get('cls'))}" + (f", {n} nafar." if n else "."))
        b.append("Tadbirning taşkiliy rejasi tasdiqlansin (ilova qilinadi).")
        b.append(f"Tadbir mas’uli etib {_v(_xodim(L, False))}" + (f", yordamçi mas’ullar etib {'; '.join(_xodim(x, False) for x in S)}" if S else "") + " tayinlansin.")
        b.append("Mas’ul şaxslar tadbir davomida öquvçilarning hayoti, soğliği va xavfsizligi uçun javobgar etib belgilansin.")
        b.append("Tadbir mas’uli Tartibning 7-bandiga köra xavf darajasini baholasin; 9-bandida nazarda tutilgan hollarda ota-onalarni xabardor qilib, roziligini olsin; "
                 "tadbir oldidan joyning evakuatsiya yölaklari, yonğin xavfsizligi vositalari va jihozlarini tekşirsin.")
        if c.get("costs"):
            b.append(f"Tadbir uçun {_som(sum(x['amount'] for x in c['costs']))} söm xarajat belgilansin (smeta taşkiliy rejada).")
    b.append("Favqulodda holatda Tartibning 19-bandiga muvofiq harakat qilinsin, ota-onalar va maktab ma’muriyati darhol xabardor qilinsin.")
    b.append(f"{'Sayohat' if trip else 'Tadbir'} yakunlari böyiça uç iş kuni içida tahliliy ma’lumotnoma taqdim etilsin.")
    b.append(f"Buyruq ijrosini nazorat qiliş ma’naviy-ma’rifiy işlar böyiça direktor örinbosari {_v(req.get('mmibdo'))} zimmasiga yuklansin.")
    for i, x in enumerate(b, 1):
        w.p(f"{i}. {x}", indent=1, after=3)
    w.p("Ilova: öquvçilar röyxati, taşkiliy reja.", "l", before=4)
    w.sign([("Maktab direktori", req.get("direktor"))])
    w.p("Buyruq bilan tanişdim:", "l", True, before=4, after=2, keep=True)
    w.sign([(x.get("post") or ("Guruh rahbari" if i == 0 and trip else "Mas’ul şaxs"), x["name"]) for i, x in enumerate(_team(c))] or [("Guruh rahbari" if trip else "Tadbir mas’uli", "")])


def d_reja(w, c, req):
    trip, L, S = _trip(c), c.get("lead") or {}, c.get("staff") or []
    w.approve(req)
    w.title("SAYOHATNING TAŞKILIY REJASI" if trip else "TADBIRNING TAŞKILIY REJASI", f"«{c['title']}»")
    n = _n(c)
    when = f"{_kunlar(c)}: yölga çiqiş {c.get('dep') or '____'}, qaytiş {c.get('ret') or '____'}" if trip else f"{_kunlar(c)}, soat {c.get('time') or '____'}" + (f", davomiyligi {c['dur']}" if c.get("dur") else "")
    rows = [("Maqsad va vazifalar", c.get("goal")), ("Sana va vaqt", when), ("Joyi", ", ".join(x for x in (c.get("place"), c.get("address")) if x))]
    if trip:
        rows += [("Yiğiliş joyi", c.get("meet") or "Maktab hovlisi"), ("Transport", _transport_txt(c))]
        if c.get("stay") or (c.get("day_to") and c["day_to"] != c["day"]):
            rows.append(("Tunaş joyi", c.get("stay")))
        rows.append(("Ovqatlaniş va suv", c.get("food")))
    rows += [("Iştirokçilar", ", ".join(x for x in (c.get("audience") or c.get("cls"), f"{n} nafar" if n else "") if x)), ("Rahbar (mas’ul)", _xodim(L)),
             ("Yordamçilar", "\n".join(_xodim(x) + (f" — {x['duty']}" if x.get("duty") else "") for x in S))]
    if c.get("guests"):
        rows.append(("Taklif etilganlar", c["guests"]))
    rows.append(("Kutilayotgan natija", "Öquvçilarning bilimi va dunyoqaraşi kengayadi, jamoaviylik va mas’uliyat könikmalari mustahkamlanadi"))
    w.kv(rows)
    w.h("1. Dastur")
    prog = [x.strip() for x in (c.get("program") or []) if x.strip()]
    w.t(("№", "Nima qilinadi (vaqti bilan)", "Mas’ul"), [(i, x, "") for i, x in enumerate(prog or [""] * 5, 1)], (1, 11.5, 4.5))
    w.h("2. Xavfsizlik çoralari")
    w.kv([("Bolalarni kuzatib boriş", c.get("escort") or ("Har bir yordamçi rahbarga öquvçilar guruhi biriktiriladi; yölga çiqişda, har töxtaşda va qaytişda yöqlama qilinadi" if trip
                                                           else "Har sinf bilan sinf rahbari birga böladi")),
          ("Birinçi yordam", "; ".join(x for x in (c.get("medic"), "dori qutisi bor" if c.get("kit") else "") if x)),
          ("Eng yaqin şifoxona" if trip else "Evakuatsiya", c.get("clinic") if trip else c.get("evac")), ("Boşqa çoralar", c.get("risks"))])
    w.h("3. Favqulodda vaziyatda harakat tartibi")
    w.p(c.get("emerg") or EMERG.format(t="sayohat" if trip else "tadbir"), indent=1)
    w.p(f"Aloqa uçun: {_v(c.get('phone') or L.get('phone'))}.", indent=1)
    if c.get("costs"):
        w.h("4. Xarajatlar smetasi")
        w.t(("№", "Nomi", "Soni", "Summa, söm"), [(i, x["item"], x.get("qty") or "", _som(x["amount"])) for i, x in enumerate(c["costs"], 1)]
            + [("", "Jami", "", _som(sum(x["amount"] for x in c["costs"])))], (1, 9, 2.5, 4.5))
    w.sign([("Tuzdi: guruh rahbari" if trip else "Tuzdi: tadbir mas’uli", L.get("name")), ("Kelişildi: tibbiy xodim", ""), ("Kelişildi: MMIBDÖ", req.get("mmibdo"))])


def d_royxat(w, c, req):
    trip, K = _trip(c), c.get("kids") or []
    w.title("ÖQUVÇILAR RÖYXATI" if trip else "IŞTIROKÇILAR RÖYXATI", f"«{c['title']}»", _kunlar(c))
    many = len({k.get("cls") for k in K}) > 1
    head = ["№", "Öquvçining F.I.Ş."] + (["Sinfi"] if many else []) + ["Tuğilgan sanasi", "Ota-onasi", "Telefon", "Rozilik"]
    rows = [[i, k["fio"]] + ([k.get("cls", "")] if many else []) + [k.get("birth", ""), k.get("parent", ""), k.get("phone", ""), {"yes": "bor", "no": "yöq"}.get(k.get("consent"), "")]
            for i, k in enumerate(K or [{"fio": ""}] * 20, 1)]
    w.t(head, rows, [1, 5] + ([2.6] if many else []) + [2.4, 4, 3.4, 1.7], 10)
    w.p(f"Jami: {len(K) or '____'} nafar öquvçi." + (f" Sinf: {c['cls']}." if c.get("cls") and not many else ""), "l", True)
    A = _team(c)
    if A:
        w.h("Kuzatib boruvçi kattalar" if trip else "Mas’ul şaxslar")
        w.t(("№", "F.I.Ş.", "Lavozimi", "Telefon", "Vazifasi"), [(i, x["name"], x.get("post", ""), x.get("phone", ""), x.get("duty") or ("guruh rahbari" if trip and i == 1 else ""))
                                                                 for i, x in enumerate(A, 1)], (1, 5.5, 4, 3.5, 3.5), 10.5)
    w.sign([("Guruh rahbari" if trip else "Tadbir mas’uli", (c.get("lead") or {}).get("name")), ("Maktab direktori", req.get("direktor"))])


def d_rozilik(w, c, req):
    trip, L = _trip(c), c.get("lead") or {}
    safe = "; ".join(x for x in (c.get("escort"), c.get("medic"), c.get("risks")) if x) or "Kattalar kuzatuvi, xavfsizlik yöriqnomasi, dori qutisi" + (", yöqlama" if trip else "")
    for i, k in enumerate(c.get("kids") or [{}]):
        if i:
            w.page(req)
        fio, ota = _v(k.get("fio")), _v(k.get("parent"))
        w.p(f"{_v(req.get('maktab'))} direktori {_v(req.get('direktor'))}ga", "l", size=12, left=w.width * .5, after=0)
        w.p(f"{_v(k.get('cls'))} öquvçisi {fio}ning ota-onasi (qonuniy vakili) {ota}dan", "l", size=12, left=w.width * .5, after=6)
        w.title("XABARNOMA VA ROZILIK XATI")
        w.p(f"Men, {ota}, farzandim {fio}ning" + (f" ({k['birth']} yilda tuğilgan)" if k.get("birth") else "")
            + f" quyidagi {'sayohatda' if trip else 'tadbirda'} iştirok etişi haqida xabardor qilindim:", indent=1)
        rows = [("Nomi", c["title"]), ("Maqsadi", c.get("goal")),
                ("Sana va vaqt", _kunlar(c) + (f", {c.get('dep') or '____'} – {c.get('ret') or '____'}" if trip else f", soat {c.get('time') or '____'}")),
                ("Joyi", ", ".join(x for x in (c.get("place"), c.get("address")) if x))]
        if trip:
            rows += [("Transport", _transport_txt(c)), ("Yiğiliş joyi", c.get("meet") or "Maktab hovlisi")]
        if c.get("cond"):
            rows.append(("Iştirok şartlari", c["cond"]))
        rows += [("Mas’ul şaxs", _xodim(L)), ("Xavfsizlik çoralari", safe)]
        w.kv(rows, 11)
        w.p("Farzandimning iştirok etişiga:   ☐ roziman    ☐ rozi emasman", "l", True, before=2)
        w.p("Foto va videotasvirga olişga:   ☐ roziman    ☐ rozi emasman", "l")
        w.p("Zarurat tuğilsa, birinçi va şoşilinç tibbiy yordam körsatilişiga:   ☐ roziman    ☐ rozi emasman", "l")
        w.p(f"Soğliğidagi çeklovlar, allergiya, qabul qiladigan dorilari: {k.get('note') or BOSH * 3}", "l")
        w.p(f"Şoşilinç aloqa uçun telefon: {_v(k.get('phone'))}   qöşimça: {BOSH}", "l")
        w.p("Farzandimga xavfsizlik va odob-axloq qoidalariga rioya qilişni tuşuntirdim" + (", uni yiğiliş joyiga olib keliş va belgilangan vaqtda kutib oliş majburiyatini oldim." if trip else "."), indent=1, before=4)
        w.sign([("Ota-ona (qonuniy vakil)", k.get("parent")), (f"Sana: {SANA_JOYI}", " ")])
        if k.get("consent") in ("yes", "no") and k.get("consent_at"):
            w.p(f"Elektron javob (Telegram bot): {'roziman' if k['consent'] == 'yes' else 'rozi emasman'} — {k.get('consent_by') or ''}, {k['consent_at']}.", "l", size=10.5, italic=True)


def d_yoriqnoma(w, c, req):
    trip, K = _trip(c), c.get("kids") or [{"fio": ""}] * 25
    w.title("XAVFSIZLIK YÖRIQNOMASI VA TANIŞTIRIŞ VARAQASI", f"«{c['title']}», {_kunlar(c)}")
    for i, x in enumerate(RULES_TRIP if trip else RULES_EVENT, 1):
        w.p(f"{i}. {x}", after=2, size=12)
    if c.get("rules"):
        w.p("Qöşimça: " + c["rules"], after=2, size=12)
    w.p("Favqulodda telefonlar: 101 — yonğin, 102 — içki işlar, 103 — tez yordam, 112 — yagona. Rahbar: " + _v(_xodim(c.get("lead") or {})) + ".", "l", True, size=12, before=4)
    w.p(f"Yöriqnomani ötkazdi: {_v((c.get('lead') or {}).get('name'))}      Sana: {SANA_JOYI}      Imzo: ____________", "l", size=12, before=4)
    w.t(("№", "Öquvçining F.I.Ş.", "Sinfi", "Sana", "Imzo"), [(i, k["fio"], k.get("cls", ""), "", "") for i, k in enumerate(K, 1)], (1, 7.5, 3, 2.5, 3), 11)


def d_masul(w, c, req):
    trip = _trip(c)
    for i, x in enumerate(_team(c) or [{}]):
        if i:
            w.page(req)
        w.p(f"{_v(req.get('maktab'))} direktori {_v(req.get('direktor'))}ga", "l", size=12, left=w.width * .5, after=8)
        w.title("MAJBURIYATNOMA", "(öquvçilar hayoti va xavfsizligi uçun mas’ullik haqida)")
        what = f"{_ga(c.get('place'))} sayohat" if trip else f"«{c['title']}» tadbiri"
        w.p(f"Men, {_v(x.get('name'))}" + (f" ({x['post']})" if x.get("post") else "") + f", {_kunlar(c)} {what} davomida {'guruh rahbari' if trip and i == 0 else 'mas’ul şaxs'}"
            + (f" ({x['duty']})" if x.get("duty") else "") + " sifatida quyidagilarni öz zimmamga olaman:", indent=1)
        L = ["menga biriktirilgan öquvçilarning hayoti, soğliği, xavfsizligi, şa’ni va qadr-qimmatini himoya qilaman;",
             "yölga çiqişda, har bir töxtaşda va qaytişda öquvçilar sonini tekşiraman, ularni nazoratsiz qoldirmayman;" if trip else "tadbir boşlanişidan tugagunça öquvçilarni nazoratsiz qoldirmayman;",
             "öquvçilarni xavfsizlik yöriqnomasi bilan imzo orqali taniştiraman;",
             "288-son buyruq bilan tasdiqlangan Tartib talablariga, sanitariya, yonğin va yöl harakati xavfsizligi qoidalariga amal qilaman;",
             "bolalarni kamsitiş, majburlaş va ruhiy bosimga yöl qöymayman;",
             "favqulodda holatda birinçi yordam körsataman, 103 yoki 112 ga, ota-onaga va maktab ma’muriyatiga darhol xabar beraman;",
             "öquvçilarni belgilangan vaqtda ota-onalariga topşiraman." if trip else "tadbir yakunida öquvçilarning tartibli tarqalişini ta’minlayman."]
        for j, y in enumerate(L, 1):
            w.p(f"{j}) {y}", indent=1, after=2)
        w.p("Majburiyatlarni bajarmaganlik uçun qonunçilikda belgilangan tartibda javobgar ekanimni bilaman.", indent=1, before=4)
        w.sign([(x.get("post") or "Mas’ul şaxs", x.get("name")), (f"Sana: {SANA_JOYI}", " ")])


def d_transport(w, c, req):
    t = c.get("transport") or {}
    w.title("TRANSPORT TEKŞIRUV VARAQASI", f"«{c['title']}», {_kunlar(c)}")
    meet = c.get("meet") or "Maktab"
    w.kv([("Transport turi", t.get("label")), ("Davlat raqami", t.get("plate")), ("Taşuvçi taşkilot (egasi)", t.get("company")), ("Haydovçi (F.I.Ş.)", t.get("driver")), ("Haydovçi telefoni", t.get("phone")),
          ("Haydovçilik guvohnomasi", t.get("license")), ("Suğurta polisi", t.get("insurance")), ("Texnik körik", t.get("tech")),
          ("Yönaliş", f"{meet} → {_v(c.get('place'))} → {meet}"), ("Yölovçilar", f"{_n(c) or '____'} nafar öquvçi, {len(_team(c)) or '____'} nafar katta")])
    w.h("Yölga çiqişdan oldin tekşirildi")
    L = ["Haydovçi guvohnomasi (toifasi mos) va yöl varaqasi bor", "Haydovçi soğlom, dam olgan", "Texnik körik va suğurta muddati ötmagan", "Tormoz, çiroqlar, şinalar soz",
         "Xavfsizlik kamarlari soz, örindiqlar yetarli", "Öt öçirgiç va dori qutisi bor", "Favqulodda çiqişlar oçiladi", "Salon toza, harorat me’yorida", "Bolalar taşilayotgani haqida belgi örnatilgan"]
    w.t(("№", "Nima tekşirildi", "Ha", "Yöq", "Izoh"), [(i, x, "", "", "") for i, x in enumerate(L, 1)], (1, 9.5, 1.5, 1.5, 3.5))
    w.p("Kamçilik bartaraf etilmagunça yölga çiqişga ruxsat berilmaydi.", "l", True)
    w.sign([("Haydovçi", t.get("driver")), ("Guruh rahbari", (c.get("lead") or {}).get("name")), ("Sana va vaqt: ____________________", " ")])


def d_malumotnoma(w, c, req):
    trip, r, n = _trip(c), c.get("report") or {}, _n(c)
    w.title("TAHLILIY MA’LUMOTNOMA", f"{_ga(c.get('place'))} sayohat yakunlari töğrisida" if trip else f"«{c['title']}» tadbiri yakunlari töğrisida")
    goal = str(c.get("goal") or "").strip().rstrip(".")
    what = f"{_ga(c.get('place'))} sayohat uyuştirildi" if trip else f"«{c['title']}» tadbiri ötkazildi (joyi: {_v(c.get('place'))})"
    w.p(f"{_kunlar(c)} {what}. Iştirokçilar: {_v(c.get('audience') or c.get('cls'))}" + (f", {n} nafar öquvçi" if n else "") + f". Mas’ul: {_v(_xodim(c.get('lead') or {}, False))}." + (f" Maqsad: {goal}." if goal else ""), indent=1)
    w.kv([("Maqsadga erişganlik", r.get("goal")), ("Bolalarning iştirok faolligi", r.get("active")), ("Emotsional holati", r.get("mood")), ("Xavfsizlik ta’minoti", r.get("safety")), ("Taşkiliy sifati", r.get("org")),
          ("Favqulodda holatlar", r.get("cases") or ("Kuzatilmadi" if r else "")), ("Taklif va xulosalar", r.get("ideas"))])
    if c.get("checks"):
        w.h("Yöqlama natijalari")
        w.t(("Bosqiç", "Vaqti", "Bor", "Yöq", "Kim ötkazdi"), [(x["label"], x["at"], x["total"] - len(x["missing"]), ", ".join(x["missing"]) or "—", x.get("by", "")) for x in c["checks"]], (3.5, 3.5, 1.5, 5, 3.5), 10.5)
    w.p("Asos: Maktabgaça va maktab ta’limi vazirining 2026-yil 6-avgustdagi 288-son buyruği, 1-ilova, 20-band.", "l", size=10, before=4)
    w.sign([("Guruh rahbari" if trip else "Tadbir mas’uli", (c.get("lead") or {}).get("name")), ("Ma’naviy-ma’rifiy işlar böyiça direktor örinbosari", req.get("mmibdo"))])


_BUILD = {"buyruq": d_buyruq, "reja": d_reja, "royxat": d_royxat, "rozilik": d_rozilik, "yoriqnoma": d_yoriqnoma, "masul": d_masul, "transport": d_transport, "malumotnoma": d_malumotnoma}


def build(c: dict, keys: list, req: dict, blank: bytes = None) -> bytes:
    w = W(blank)
    for k in keys:
        w.page(req, k in HEADED)
        _BUILD[k](w, c, req)
    return w.out()


def jurnal_xlsx(rows: list, label: str) -> bytes:
    """Sayohatlar jurnali: rows — [sana, sinf, sayohat, joy, rahbar, o'quvchilar, rozilik, transport, holat, yakuni]."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    wb = Workbook()
    ws = wb.active
    ws.title = "Sayohatlar"
    ws["A1"] = f"Sayohatlar jurnali — {label}"
    ws["A1"].font = Font(bold=True, size=14)
    head = [("№", 5), ("Sana", 16), ("Sinf", 18), ("Sayohat", 30), ("Joyi", 24), ("Rahbar", 24), ("Öquvçi", 9), ("Rozilik", 10), ("Transport", 24), ("Holati", 16), ("Yakuni", 40)]
    th = Side(style="thin", color="BBBBBB")
    for j, (h, wd) in enumerate(head, 1):
        x = ws.cell(3, j, h)
        x.font, x.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="C25F00")
        ws.column_dimensions[x.column_letter].width = wd
    for i, row in enumerate(rows, 1):
        for j, v in enumerate([i, *row], 1):
            x = ws.cell(i + 3, j, "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") else v)
            x.alignment, x.border = Alignment(wrap_text=True, vertical="top"), Border(th, th, th, th)
    ws.freeze_panes = "A4"
    ws.page_setup.orientation, ws.page_setup.fitToHeight = "landscape", 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    b = BytesIO()
    wb.save(b)
    return b.getvalue()
