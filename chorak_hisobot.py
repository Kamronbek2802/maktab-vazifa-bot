"""📊 Bosh koordinator uchun to'liq choraklik hisobot (Word): muqova, ko'rsatkichlar, 10 bo'lim, xulosa.

Ma'lumotni bot.py yig'adi (_qx_data), bu yerda faqat hujjat tuziladi. Diagrammalar — rangli katakchalar (jadval ichidagi
jadval): rasm emas, shuning uchun telefonda ham aniq chiqadi va tahrirlash mumkin. Matn yangi alifboda, ismlar va sinf nomlari o'zgarmaydi.
"""
import re
from io import BytesIO

from docx import Document
from docx.enum.table import WD_ROW_HEIGHT_RULE, WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from toplam_hujjat import yangi

FONT = "Calibri"
OR, INK, GREY, LINE, SOFT, PALE = "E87400", "1E1E22", "6B6F76", "E6E1DA", "FFF3E6", "FAF8F5"
GREEN, RED, BLUE, AMBER, TRACK = "2E9E5B", "C8402F", "2F6FB0", "D99A00", "EFEBE5"
WIDTH = 17.4                                   # sm: 21 − 1,8 − 1,8
BAD = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
AL = {"l": WD_ALIGN_PARAGRAPH.LEFT, "c": WD_ALIGN_PARAGRAPH.CENTER, "r": WD_ALIGN_PARAGRAPH.RIGHT}


def nf(x) -> str:
    return f"{int(x or 0):,}".replace(",", " ")


def _t(x) -> str:
    return BAD.sub("", "—" if x is None or x == "" else str(x)).strip()


def pc(x) -> str:
    return "—" if x is None else f"{x:g}%"


def tone(v, good=90, mid=70) -> str:
    return GREY if v is None else GREEN if v >= good else AMBER if v >= mid else RED


def _shade(cell, color):
    e = OxmlElement("w:shd")
    for k, v in (("w:val", "clear"), ("w:color", "auto"), ("w:fill", color)):
        e.set(qn(k), v)
    cell._tc.get_or_add_tcPr().append(e)


def _tbl(tb, borders=None, pad=(60, 100)):
    """Chegaralar ({top,bottom,insideH,...: (qalinlik, rang)}) va katak ichki bo'shlig'i (tepa/past, chap/o'ng — twip)."""
    pr = tb._tbl.tblPr
    for tag in ("w:tblBorders", "w:tblCellMar"):
        for old in pr.findall(qn(tag)):
            pr.remove(old)
    b = OxmlElement("w:tblBorders")
    for k in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{k}")
        w, c = (borders or {}).get(k, (0, "auto"))
        for a, v in (("w:val", "single" if w else "nil"), ("w:sz", str(w)), ("w:space", "0"), ("w:color", c)):
            e.set(qn(a), v)
        b.append(e)
    m = OxmlElement("w:tblCellMar")
    for k, v in (("top", pad[0]), ("left", pad[1]), ("bottom", pad[0]), ("right", pad[1])):
        e = OxmlElement(f"w:{k}")
        e.set(qn("w:w"), str(v))
        e.set(qn("w:type"), "dxa")
        m.append(e)
    lay = pr.find(qn("w:tblLayout"))               # sxemadagi tartib: borders → layout → cellMar → look
    if lay is not None:
        lay.addprevious(b)
        lay.addnext(m)
    else:
        look = pr.find(qn("w:tblLook"))
        (look.addprevious if look is not None else pr.append)(b)
        b.addnext(m)


def _keep(row, header=False):
    pr = row._tr.get_or_add_trPr()
    for tag in ["w:cantSplit"] + (["w:tblHeader"] if header else []):
        e = OxmlElement(tag)
        e.set(qn("w:val"), "true")
        pr.append(e)


def _grid(tb, widths):
    tb.autofit = False
    for g, w in zip(tb._tbl.tblGrid.findall(qn("w:gridCol")), widths):
        g.set(qn("w:w"), str(int(w * 567)))
    for r in tb.rows:
        for c, w in zip(r.cells, widths):
            c.width = Cm(w)


class H:
    def __init__(self):
        self.doc = d = Document()
        s = d.sections[0]
        s.page_height, s.page_width = Cm(29.7), Cm(21)
        s.top_margin, s.bottom_margin, s.left_margin, s.right_margin = Cm(1.6), Cm(1.7), Cm(1.8), Cm(1.8)
        for name, size, color in (("Normal", 10.5, INK), ("Heading 1", 15, OR), ("Heading 2", 11.5, INK)):
            st = d.styles[name]
            st.font.name, st.font.size, st.font.color.rgb = FONT, Pt(size), RGBColor.from_string(color)
            st.font.bold = name != "Normal"
            f = st.element.get_or_add_rPr().get_or_add_rFonts()
            for k in list(f.attrib):
                if "Theme" in k:
                    del f.attrib[k]
            for k in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
                f.set(qn(k), FONT)
        d.styles["Normal"].paragraph_format.space_after = Pt(4)
        for name, a, b in (("Heading 1", 16, 5), ("Heading 2", 9, 3)):
            pf = d.styles[name].paragraph_format
            pf.space_before, pf.space_after, pf.keep_with_next = Pt(a), Pt(b), True
        self.n = 0

    def run(self, p, text, size=None, bold=None, color=None, italic=False):
        r = p.add_run(BAD.sub("", "—" if text is None else str(text)))
        r.bold, r.italic = bold, italic or None
        if size:
            r.font.size = Pt(size)
        if color:
            r.font.color.rgb = RGBColor.from_string(color)
        return r

    def p(self, text="", size=None, bold=None, color=None, al="l", before=0, after=4, italic=False, keep=False):
        p = self.doc.add_paragraph()
        p.alignment = AL[al]
        p.paragraph_format.space_before, p.paragraph_format.space_after, p.paragraph_format.keep_with_next = Pt(before), Pt(after), keep
        self.run(p, text, size, bold, color, italic)
        return p

    def gap(self, pt=4):
        p = self.p(after=0)
        p.paragraph_format.line_spacing = Pt(pt)
        return p

    def h1(self, text):
        self.n += 1
        p = self.doc.add_heading(f"{self.n}. {text}", 1)
        bd, b = OxmlElement("w:pBdr"), OxmlElement("w:bottom")
        for k, v in (("w:val", "single"), ("w:sz", "8"), ("w:space", "2"), ("w:color", OR)):
            b.set(qn(k), v)
        bd.append(b)
        pr = p._p.get_or_add_pPr()
        st = pr.find(qn("w:pStyle"))
        st.addnext(bd)

    def h2(self, text):
        self.doc.add_heading(text, 2)

    def note(self, text):
        self.p(text, 9, color=GREY, after=5)

    def cell(self, c, text, size=10, bold=None, color=None, al="l"):
        p = c.paragraphs[0]
        p.alignment = AL[al]
        p.paragraph_format.space_after = Pt(0)
        c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        self.run(p, text, size, bold, color)
        return p

    def bar(self, c, share, color, w):
        """Katak ichida gorizontal ustun: share 0..1, w — katak ichki kengligi (sm)."""
        k = max(0.0, min(1.0, share or 0))
        a = round(w * k, 2)
        parts = [(w, TRACK)] if a < 0.06 else [(w, color)] if w - a < 0.06 else [(a, color), (w - a, TRACK)]
        tb = c.add_table(1, len(parts))
        _tbl(tb, pad=(0, 0))
        _grid(tb, [x for x, _ in parts])
        tb.rows[0].height, tb.rows[0].height_rule = Pt(8), WD_ROW_HEIGHT_RULE.EXACTLY
        for q, (_w, col) in zip(tb.rows[0].cells, parts):
            _shade(q, col)
            self._tiny(q.paragraphs[0])
        c._tc.remove(c.paragraphs[0]._p)                       # jadvaldan oldingi bo'sh qator (oxirgisi Word uchun shart)
        self._tiny(c.paragraphs[-1])
        c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER

    @staticmethod
    def _tiny(p):
        f = p.paragraph_format
        f.space_before = f.space_after = Pt(0)
        f.line_spacing = Pt(1)

    def table(self, head, rows, widths, al="", size=9.5):
        """Qator elementi: matn | ("bar", ulush 0..1, rang) | ("b", matn, rang). al — ustunlar tekislanishi: «lcr…»."""
        k = WIDTH / sum(widths)
        ws = [w * k for w in widths]
        al = al or "l" * len(ws)
        tb = self.doc.add_table(rows=1, cols=len(ws))
        tb.alignment = WD_TABLE_ALIGNMENT.CENTER
        for c, x, a in zip(tb.rows[0].cells, head, al):
            _shade(c, INK)
            self.cell(c, x, size - .5, True, "FFFFFF", a)
        _keep(tb.rows[0], True)
        for i, row in enumerate(rows):
            r = tb.add_row()
            _keep(r)
            for c, x, a, w in zip(r.cells, row, al, ws):
                if i % 2:
                    _shade(c, PALE)
                if isinstance(x, tuple) and x[0] == "bar":
                    self.bar(c, x[1], x[2], w - .36)
                elif isinstance(x, tuple):
                    self.cell(c, x[1], size, True, x[2], a)
                else:
                    self.cell(c, x, size, al=a)
        _grid(tb, ws)
        _tbl(tb, {"bottom": (4, LINE), "insideH": (4, LINE)})
        for r in tb.rows[:2]:                                  # sarlavha birinchi qatordan ajralib qolmasin
            for c in r.cells:
                for p in c.paragraphs:
                    p.paragraph_format.keep_with_next = True
        self.gap(6)

    def cards(self, items, cols=4):
        """Ko'rsatkich kartalari: (qiymat, nomi, izoh, rang)."""
        for s in range(0, len(items), cols):
            part = items[s:s + cols]
            tb = self.doc.add_table(rows=1, cols=cols)
            tb.alignment = WD_TABLE_ALIGNMENT.CENTER
            _keep(tb.rows[0])
            for c, x in zip(tb.rows[0].cells, part):
                val, lab, sub, col = (tuple(x) + ("", None))[:4]
                _shade(c, SOFT)
                self.cell(c, val, 20, True, col or OR).paragraph_format.keep_with_next = True
                q = c.add_paragraph()
                q.paragraph_format.space_after = Pt(0)
                self.run(q, lab, 9.5, True)
                q = c.add_paragraph()
                q.paragraph_format.space_after = Pt(0)
                self.run(q, sub or "\u00a0", 8.5, color=GREY)
                c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
            _grid(tb, [WIDTH / cols] * cols)
            _tbl(tb, {"insideV": (48, "FFFFFF")}, (90, 130))
            self.gap(6)

    def box(self, title, lines, color=OR, fill=SOFT):
        """Chap chizig'i rangli quti."""
        if not lines:
            return
        tb = self.doc.add_table(rows=1, cols=1)
        tb.alignment = WD_TABLE_ALIGNMENT.CENTER
        _keep(tb.rows[0])
        c = tb.rows[0].cells[0]
        _shade(c, fill)
        self.cell(c, title, 11, True, color).paragraph_format.space_after = Pt(2)
        for x in lines:
            q = c.add_paragraph()
            q.paragraph_format.left_indent, q.paragraph_format.first_line_indent = Cm(.45), Cm(-.45)
            q.paragraph_format.space_after = Pt(2.5)
            self.run(q, "•  ", color=color, bold=True)
            self.run(q, x, 10.5)
        c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
        _grid(tb, [WIDTH])
        _tbl(tb, {"left": (36, color)}, (110, 190))
        self.gap(8)

    def footer(self, text):
        p = self.doc.sections[0].footer.paragraphs[0]
        p.alignment = AL["c"]
        self.run(p, text + "  ·  ", 8.5, color=GREY)
        for t, s in (("begin", None), (None, "PAGE"), ("end", None)):
            r = self.run(p, "", 8.5, color=GREY)
            if t:
                e = OxmlElement("w:fldChar")
                e.set(qn("w:fldCharType"), t)
            else:
                e = OxmlElement("w:instrText")
                e.text = s
            r._r.append(e)


# ---------------------------- Xulosa: raqamlardan yutuq / muammo / tavsiya ----------------------------
KOORD, BOSH, FAN = "Sinf koordinatorlari", "Boş koordinator", "Fan ustozlari"


def xulosa(d: dict) -> tuple:
    """(yutuqlar, [(muammo, qaror taklifi, mas'ul)]) — faqat ma'lumotdagi raqamlardan; taxmin yozilmaydi."""
    good, bad = [], []
    s, at, rd, prev = d["school"], d["att"]["kpi"], d["read"]["kpi"], d.get("prev") or {}
    tot, pro, pl = s["totals"], s["pro"], prev.get("label")
    add = lambda *x: bad.append(x)
    if pro.get("delta") and pro["delta"] > 0:
        good.append(f"Kunlik vazifalar natijasi {pro['prev_label']}ka nisbatan {pro['delta']}% ga oşdi (hozir örtaça {tot['avg']}%).")
    elif pro.get("delta") and pro["delta"] < 0:
        add(f"Kunlik vazifalar natijasi {pro['prev_label']}ka nisbatan {-pro['delta']}% ga pasaydi (hozir örtaça {tot['avg']}%).",
            "Natijasi pasaygan öquvçilarning ota-onalari bilan sinf koordinatorlari boğlansin.", KOORD)
    cls = d["cls"]
    if cls and tot["active"]:
        one = [x["title"] for x in cls if x["rank"] == 1]
        good.append(f"Sinflar reytingida birinçi örin: {', '.join(one[:3])}, {cls[0]['total']:g} ball.")
    if at["rate"] is not None:
        if at["rate"] >= 90:
            good.append(f"Maktab böyiça davomat {at['rate']}% ni taşkil etdi.")
        low = sorted((c for c in d["att"]["classes"] if c["rate"] is not None and c["rate"] < 90), key=lambda c: c["rate"])
        if low or at["rate"] < 90:
            add((f"Maktab böyiça davomat {at['rate']}%, 90% dan past. " if at["rate"] < 90 else "")
                + (f"Davomati 90% dan past sinflar: {len(low)} ta. Eng past: " + ", ".join(f"{c['title']} ({c['rate']}%)" for c in low[:3]) + "." if low else ""),
                "Davomati past sinflarda sabablar ota-onalar bilan alohida körib çiqilsin.", KOORD)
        if at["unexcused"]:
            add(f"Sababsiz dars qoldiriş: {nf(at['unexcused'])} ta holat.",
                "Sababsiz köp dars qoldirgan öquvçilar ota-onalari bilan suhbat ötkazilsin" + ("." if d.get("ped") else " (röyxat 2-bölimda)."), KOORD)
        if at["coverage"] is not None and at["coverage"] < 95:
            add(f"Davomat kunlarning {at['coverage']}% ida belgilangan, qolgan kunlar kiritilmagan.", "Davomatni har kuni belgilaş barça sinflarda nazoratga olinsin.", BOSH)
    if rd["pages"]:
        up = f", bu {pl}dan {round(100 * (rd['pages'] - prev['pages']) / prev['pages'])}% köp" if prev.get("pages") and rd["pages"] > prev["pages"] else ""
        good.append(f"Öquvçilar {nf(rd['finished'])} ta kitobni tugatdi va {nf(rd['pages'])} bet kitob öqidi{up}.")
    if rd["readers_pct"] is not None and rd["readers_pct"] < 80:
        add(f"Kitob öqigan öquvçilar uluşi {rd['readers_pct']}%: {nf(rd['children'] - rd['readers'])} nafar öquvçida çorak davomida öqilgan bet yozilmagan.",
            "Kitob öqimayotgan öquvçilar uçun sinf kutubxonasidan kitob tanlab berilsin.", KOORD)
    tasks = [t for t in s["tasks"] if t.get("rate") is not None]
    if len(tasks) > 1:
        lo = min(tasks, key=lambda t: t["rate"])
        hi = max(tasks, key=lambda t: t["rate"])
        good.append(f"Eng yaxşi bajarilgan vazifa: «{yangi(hi['title'])}», {hi['rate']}%.")
        if lo["rate"] < 70:
            add(f"Eng kam bajarilgan vazifa: «{yangi(lo['title'])}», {lo['rate']}%.", f"«{yangi(lo['title'])}» vazifasi böyiça ota-onalarga tuşuntiriş berilsin.", KOORD)
    if pro["low"]:
        add(f"{pro['low']} nafar öquvçining kunlik vazifalar natijasi 50% dan past.", "Natijasi 50% dan past öquvçilar bilan alohida işlaş rejasi tuzilsin.", KOORD)
    if d["wins"] or d["olymp"]:
        good.append("Tanlov va olimpiadalar: " + " va ".join(x for x in (f"{len(d['wins'])} ta ğoliblik" if d["wins"] else "", f"{len(d['olymp'])} ta olimpiada qatnaşuvi" if d["olymp"] else "") if x) + " qayd etildi.")
    ev = d["events"]
    if ev["done"]:
        good.append(f"{len(ev['done'])} ta tadbir ötkazildi.")
    if ev["late"]:
        add(f"Muddati ötgan, lekin ötkazildi deb belgilanmagan tadbirlar: {len(ev['late'])} ta.", "Muddati ötgan tadbirlar ötkazilsin yoki yangi sanaga köçirilsin.", BOSH)
    fb = d["fb"]
    if fb["n"] and fb["n"] == fb["ans"]:
        good.append(f"Ota-onalarning barça {fb['n']} ta murojaatiga javob berildi.")
    elif fb["n"]:
        add(f"Ota-onalarning {fb['n'] - fb['ans']} ta murojaati javobsiz qolgan ({fb['n']} tadan).", "Javobsiz murojaatlar bir hafta içida yopilsin.", BOSH)
    un = tot["pupils"] - d["linked"]
    if tot["pupils"] and un * 100 / tot["pupils"] >= 5:
        add(f"{un} nafar öquvçining ota-onasi botga ulanmagan ({round(un * 100 / tot['pupils'])}%).", "Ulanmagan ota-onalarga QR kod tarqatilsin.", KOORD)
    return good[:8], bad[:9]


# Sinf xulosasi: yo'nalish -> (nomi, birligi, tavsiya)
YON = {"vaz": ("kunlik vazifalar", "%", "Vazifa yubormayotgan oilalar bilan boğlaniş"), "dav": ("davomat", "%", "Dars qoldiriş sabablarini ota-onalar bilan körib çiqiş"),
       "kit": ("kitobxonlik", " bet", "Sinfda haftalik kitob muhokamasini yölga qöyiş"), "insho": ("inşo", " ball", "Inşo yoziş böyiça qöşimça maşğulot"),
       "xulq": ("xulq", " ball", "Tarbiyaviy soat va şaxsiy suhbat ötkaziş")}


def besh(x) -> bool:
    """O'rtacha 5 dan oshmasa — 100 ballik joyga 5 ballik baho qo'yilgan."""
    return x is not None and x <= 5


def sinflar(d: dict) -> list:
    """Har sinf: maktab o'rtachasidan eng yuqori va eng past yo'nalishi, o'zgarishi, tavsiya."""
    A = {c["title"]: c["rate"] for c in d["att"]["classes"]}
    K = {c["title"]: c["per_child"] for c in d["read"]["classes"]} if d["read"]["kpi"]["pages"] else {}
    E = {c["title"]: c for c in d["essays"]["classes"]}
    R = {x["title"]: x["rank"] for x in d["cls"]}
    V = {c["title"]: {"vaz": c["avg"] if c["active"] else None, "dav": A.get(c["title"]), "kit": K.get(c["title"]),
                      "insho": (E.get(c["title"]) or {}).get("insho"), "xulq": (E.get(c["title"]) or {}).get("xulq")} for c in d["school"]["classes"]}
    for v in V.values():                                      # 100 ballik joyga 5 ballik baho qo'yilgan sinf solishtirilmaydi
        for k in ("insho", "xulq"):
            v[k] = None if besh(v[k]) else v[k]
    avg, sd = {}, {}
    for k in YON:
        L = [v[k] for v in V.values() if v[k] is not None]
        avg[k] = sum(L) / len(L) if len(L) > 2 and sum(L) else None
        sd[k] = (sum((x - avg[k]) ** 2 for x in L) / len(L)) ** .5 if avg[k] else 0
    out = []
    for c in sorted(d["school"]["classes"], key=lambda c: (R.get(c["title"], 999), c["title"])):
        v = V[c["title"]]
        f = sorted(((v[k] - avg[k]) / sd[k] if sd[k] and round(v[k]) != round(avg[k]) else 0, k) for k in YON if v[k] is not None and avg[k])   # tarqoqlikka nisbatan
        say = lambda k: f"{YON[k][0]}: {v[k]:g}{YON[k][1]} (maktabda {avg[k]:.0f}{YON[k][1]})"
        hi = f[-1][1] if f and f[-1][0] > .2 else None
        lo = f[0][1] if f and f[0][0] < -.2 else None
        out.append({"title": c["title"], "rank": R.get(c["title"]), "delta": c["delta"], "good": say(hi) if hi else "ma’lumot yetarli emas" if not f else "maktab örtaçasi atrofida",
                    "bad": say(lo) if lo else "ma’lumot yetarli emas" if not f else "örtaçadan past yönaliş yöq",
                    "act": YON[lo][2] if lo else "Ma’lumot kiritişni yölga qöyiş" if not f else "Natijani saqlab qoliş"})
    return out


def _lines(v) -> list:
    return [x.strip(" –-•") for x in re.split(r"\n|;\s+", str(v or "")) if x.strip(" –-•")]


# ---------------------------- Hujjat ----------------------------
def build(d: dict, logo: bytes = None) -> bytes:
    h = H()
    s, tot, pro = d["school"], d["school"]["totals"], d["school"]["pro"]
    A, R, prev, man = d["att"], d["read"], d.get("prev") or {}, d.get("man") or {}
    ak, rk = A["kpi"], R["kpi"]
    ped, (good, iss) = bool(d.get("ped")), xulosa(d)       # ped — jamoa oldida ko'rsatiladigan nusxa: muammoli o'quvchi va koordinator ismi chiqmaydi
    bad, todo = [x[0] for x in iss], [x[1] for x in iss]

    def cmp(cur, old, unit="%"):
        """O'tgan chorak bilan farq."""
        if cur is None or old is None:
            return ""
        x = round(cur - old, 1)
        return f"{prev['label']}: {old:g}{unit}" + (f" ({'+' if x > 0 else ''}{x:g})" if x else "")

    # ---- Muqova qismi ----
    if logo:
        p = h.p(al="c", after=6)
        p.add_run().add_picture(BytesIO(logo), height=Cm(1.7))
    tb = h.doc.add_table(rows=1, cols=1)
    tb.alignment = WD_TABLE_ALIGNMENT.CENTER
    c = tb.rows[0].cells[0]
    _shade(c, OR)
    h.cell(c, d["school_name"], 11, True, "FFFFFF", "c")
    for text, size in ((f"{d['n']}-ÇORAK HISOBOTI", 27), (f"{d['ys']}–{d['ys'] + 1} öquv yili  ·  {d['range']}", 12.5)):
        q = c.add_paragraph()
        q.alignment = AL["c"]
        q.paragraph_format.space_after = Pt(1)
        h.run(q, text, size, True, "FFFFFF")
    _grid(tb, [WIDTH])
    _tbl(tb, pad=(230, 200))
    h.gap(6)
    h.p(("Pedagogik kengaş uçun tayyorlandi" if ped else "Boş koordinator uçun tayyorlandi") + f"  ·  {d['asof']} holatiga", 10, color=GREY, al="c", after=3)
    if d.get("since"):
        h.p(f"Eslatma: botda bu çorak böyiça ma’lumot {d['since']}dan boşlangan. Undan oldingi kunlar hisobotga kirmagan.", 9, color=GREY, al="c", italic=True, after=6)
    h.gap(4)
    h.cards([
        (nf(tot["pupils"]), "Öquvçi", f"{tot['classes']} ta sinf", INK),
        (pc(tot["avg"]), "Kunlik vazifalar", f"{pro['prev_label']}ka nisbatan {pro['delta']:+d}%" if pro.get("delta") else f"örtaça natija, mediana {pro['median']}%"),
        (pc(ak["rate"]), "Davomat", cmp(ak["rate"], prev.get("rate")) or f"{nf(ak['unexcused'])} ta sababsiz", tone(ak["rate"], 90, 80)),
        (nf(rk["pages"]), "Öqilgan bet", f"{prev['label']}: {nf(prev['pages'])}" if prev.get("pages") else f"öquvçi boşiga {nf(rk['per_child'])}"),
        (nf(rk["finished"]), "Tugatilgan kitob", f"{prev['label']}: {nf(prev['finished'])}" if prev.get("finished") else f"{nf(rk['reading_now'])} ta öqilmoqda"),
        (nf(d["essays"]["n"]), "Inşo", f"{nf(d['essays']['kids'])} nafar öquvçi"),
        (nf(len(d["events"]["done"])), "Tadbir", f"{d['trips']} ta sayohat"),
        (nf(d["fb"]["n"]), "Murojaat", f"{d['fb']['ans']} tasiga javob berilgan"),
    ])
    h.box("Asosiy yutuqlar", good[:5], GREEN, "EEF8F1")
    h.box("E’tibor talab qiladi", bad[:5], RED, "FCF0EE")

    # ---- 1. Sinflar ----
    h.h1("Sinflar natijasi")
    if d["cls"]:
        mx = max(x["total"] for x in d["cls"]) or 1
        h.note(f"Sinflar reytingi: kunlik vazifalar, kitobxonlik, davomat, inşo, xulq va boşqa mezonlar yiğindisi. Eng yuqori ball: {d['cls_max']:g}.")
        cut = lambda row: [x for i, x in enumerate(row) if i != 2] if ped else list(row)
        h.table(cut(["Örin", "Sinf", "Koordinator", "Ball", ""]),
                [cut((("b", x["rank"], OR if x["rank"] <= 3 else INK), x["title"], x["coordinator"], ("b", f"{x['total']:g}", INK), ("bar", x["total"] / mx, OR if x["rank"] <= 3 else "F3B273"))) for x in d["cls"]],
                cut([1.2, 4.6, 5, 1.6, 5]), "clrl" if ped else "cllrl")
    h.h2("Kunlik vazifalar sinflar kesimida")
    h.table(["Sinf", "Öquvçi", "Örtaça", "", "A’loçi", "50% dan past", "Farq"],
            [(c["title"], c["pupils"], ("b", pc(c["avg"]), INK), ("bar", c["avg"] / 100, tone(c["avg"], 80, 50)), c["excellent"], c["low"],
              ("b", f"{c['delta']:+d}%", GREEN if c["delta"] > 0 else RED) if c["delta"] else "—") for c in s["classes"]],
            [4.6, 1.5, 1.6, 4.3, 1.5, 2.1, 1.5], "lcrlccc")
    h.note(f"A’loçi: natijasi 90% va undan yuqori öquvçi. Farq: {pro['prev_label']} bilan soliştirilgan." if pro.get("prev_label") and pro.get("delta") is not None
           else "A’loçi: natijasi 90% va undan yuqori öquvçi. Oldingi çorak ma’lumoti yetarli emas, farq körsatilmadi.")

    # ---- 2. Davomat ----
    h.h1("Davomat")
    if ak["records"]:
        h.cards([(pc(ak["rate"]), "Örtaça davomat", cmp(ak["rate"], prev.get("rate")), tone(ak["rate"], 90, 80)), (nf(ak["excused"]), "Sababli", "ta holat", INK),
                 (nf(ak["unexcused"]), "Sababsiz", "ta holat", RED if ak["unexcused"] else GREEN), (pc(ak["coverage"]), "Belgilangan kunlar", f"vaqtida: {pc(ak['ontime'])}", INK)])
        if len(d["weeks"]) > 1:
            h.h2("Haftalar böyiça davomat")
            h.table(["Hafta", "Davomat", "", "Sababli", "Sababsiz"], [(w["label"], ("b", pc(w["rate"]), INK), ("bar", w["rate"] / 100, tone(w["rate"], 90, 80)), w["excused"], w["unexcused"]) for w in d["weeks"]],
                    [4.6, 2, 6.4, 2, 2.2], "lrlcc")
        h.h2("Sinflar böyiça davomat")
        h.table(["Sinf", "Davomat", "", "Sababli", "Sababsiz", "Belgilangan"], [(c["title"], ("b", pc(c["rate"]), INK), ("bar", (c["rate"] or 0) / 100, tone(c["rate"], 90, 80)), c["excused"], c["unexcused"], pc(c["coverage"]))
                                                                               for c in A["classes"]], [4.6, 1.8, 4.6, 1.8, 2, 2.4], "lrlccc")
        top = [x for x in A["top"] if x["unexcused"]][:10]
        if ped and A["absent"]["any"]:
            h.p(f"Kamida bir marta sababsiz dars qoldirgan öquvçilar: {A['absent']['any']} nafar, şundan 3 va undan köp marta: {A['absent']['many']} nafar.")
        elif top:
            h.h2("Sababsiz köp dars qoldirgan öquvçilar")
            h.table(["№", "Öquvçi", "Sinf", "Sababsiz", "Sababli"], [(i, x["name"], x["group"], ("b", x["unexcused"], RED), x["excused"]) for i, x in enumerate(top, 1)], [1, 7, 4.8, 2.2, 2.2], "cllcc")
    else:
        h.p("Bu çorakda davomat belgilanmagan.")
    if ped and (d["moves"]["in"] or d["moves"]["out"]):
        h.p(f"Çorak davomida {len(d['moves']['in'])} nafar öquvçi keldi, {len(d['moves']['out'])} nafar öquvçi ketdi.")
    elif d["moves"]["in"] or d["moves"]["out"]:
        h.h2("Kelgan va ketgan öquvçilar")
        h.table(["Holat", "Öquvçi", "Sinf", "Sana", "Izoh"], [(("b", "Keldi" if x["kind"] == "in" else "Ketdi", GREEN if x["kind"] == "in" else RED), x["name"], x["group"], x["day"], x["why"])
                                                              for x in d["moves"]["in"] + d["moves"]["out"]], [1.6, 5.4, 3.6, 2.4, 4.4], "lllll")

    # ---- 3. Vazifalar va o'quvchilar ----
    h.h1("Kunlik vazifalar va öquvçilar")
    tasks = sorted((t for t in s["tasks"] if t.get("rate") is not None), key=lambda t: -t["rate"])
    if tasks:
        h.table(["Vazifa", "Bajarilişi", "", "Eng yaxşi sinf"], [(yangi(t["title"]), ("b", pc(t["rate"]), INK), ("bar", t["rate"] / 100, tone(t["rate"], 80, 60)),
                 f"{', '.join(t['best_class']['titles'][:2])} ({t['best_class']['pct']}%)" if t["best_class"] else "—") for t in tasks], [5.6, 1.8, 4.4, 5.4], "lrll")
    h.h2("Öquvçilar natijasi taqsimoti")
    BN, n = [("A’lo (90–100%)", GREEN), ("Yaxşi (70–89%)", "7DBE8E"), ("Örta (50–69%)", AMBER), ("Past (1–49%)", "DE7A5F"), ("Natija yöq (0%)", "A9A5A0")], max(1, tot["pupils"])
    h.table(["Daraja", "Öquvçi", "Uluş", ""], [(b, x, pc(round(100 * x / n)), ("bar", x / n, col)) for (b, col), x in zip(BN, pro["dist"])], [4.6, 2, 2, 8.6], "lccl")
    if s["top"]:
        h.h2("Maktabning eng yaxşi 10 öquvçisi")
        h.table(["Örin", "Öquvçi", "Sinf", "Natija", "Öqigan beti"], [(("b", x["place"], OR if x["place"] <= 3 else INK), x["name"], x["cls"], ("b", pc(x["pct"]), INK), nf(x["pages"])) for x in s["top"][:10]],
                [1.2, 7, 4.8, 2, 2.4], "cllcr")
    if s["improved"]:
        h.h2("Eng köp ösgan öquvçilar")
        k = 3 if ped else 4                                    # past foiz jamoa oldida ko'rinmasin
        h.table(["Öquvçi", "Sinf", "Ösiş", "Hozirgi natija"][:k], [(x["name"], x["cls"], ("b", f"+{x['delta']}%", GREEN), pc(x["pct"]))[:k] for x in s["improved"][:5]], [7, 5, 2.4, 3][:k], "llcc"[:k])

    # ---- 4. Kitobxonlik ----
    h.h1("Kitobxonlik va inşo")
    h.cards([(nf(rk["pages"]), "Öqilgan bet", f"{prev['label']}: {nf(prev['pages'])}" if prev.get("pages") else ""), (nf(rk["finished"]), "Tugatilgan kitob", f"{prev['label']}: {nf(prev['finished'])}" if prev.get("finished") else ""),
             (pc(rk["readers_pct"]), "Kitob öqiganlar", f"{nf(rk['readers'])} nafar öquvçi"), (nf(rk["per_child"]), "Öquvçi boşiga", "bet")])
    if rk["pages"]:
        mx = max(c["per_child"] for c in R["classes"]) or 1
        h.table(["Örin", "Sinf", "Öquvçi boşiga", "", "Jami bet", "Kitob", "Öqiganlar"], [(c["place"], c["title"], ("b", f"{nf(c['per_child'])} bet", INK), ("bar", c["per_child"] / mx, BLUE), nf(c["pages"]), c["finished"], pc(c["readers_pct"]))
                                                                                          for c in R["classes"]], [1.2, 4.2, 2.4, 3.8, 2, 1.5, 2], "clrlrcc")
        h.h2("Eng faol kitobxonlar")
        h.table(["№", "Öquvçi", "Sinf", "Bet", "Kitob"], [(i, x["name"], x["group"], ("b", nf(x["pages"]), INK), x["finished"]) for i, x in enumerate(R["top"][:10], 1)], [1, 7.2, 5, 2.2, 1.8], "cllrc")
        if R["popular"]:
            h.h2("Eng köp öqilgan kitoblar")
            h.table(["Kitob", "Muallif", "Öquvçi"], [(x["title"], x["author"], x["readers"]) for x in R["popular"][:7]], [8.4, 6.4, 2.4], "llc")
    es = d["essays"]
    if es["classes"]:
        h.h2("Inşo va xulq baholari (örtaça ball)")
        h.table(["Sinf", "Inşo", "", "Xulq", ""], [(x["title"], ("b", x["insho"], INK), ("bar", (x["insho"] or 0) / 100, OR), ("b", x["xulq"], INK), ("bar", (x["xulq"] or 0) / 100, BLUE)) for x in es["classes"]],
                [4.6, 1.6, 4.8, 1.6, 4.8], "lrlrl")
        b5 = [x["title"] for x in es["classes"] if besh(x["insho"]) or besh(x["xulq"])]
        if b5:
            h.note(f"5 ballik baho qöyilgan sinflar: {', '.join(b5)}. Boşqalarida 100 ballik, şuning uçun ular özaro soliştirilmaydi.")
    if es["best"]:
        h.h2("Eng yaxşi inşo egalari")
        h.table(["Öquvçi", "Sinf", "Inşolar", "Örtaça"], [(x["name"], x["group"], x["n"], ("b", x["avg"], OR)) for x in es["best"]], [7.4, 5.4, 2.2, 2.2], "llcc")

    # ---- 5. Fanlar, tanlovlar ----
    if d["subj"] or d["qmon"] or d["wins"] or d["olymp"] or d["contests"]:
        h.h1("Fanlar, tanlov va musobaqalar")
        if d["subj"]:
            h.h2("Fan ustozlari qöygan baholar (5 ballik)")
            h.table(["Fan", "Uy vazifasi", "Dars oxiri", "Baholar soni", "Baholangan öquvçi"], [(x["title"], x["hw"], x["les"], nf(x["n"]), x["kids"]) for x in d["subj"]], [5, 3, 3, 3, 3.4], "lcccc")
        if d["qmon"]:
            h.h2("Çoraklik monitoring (100 ball)")
            h.table(["Sinf", "Kiritilgan", "1-fan", "2-fan", "Tarbiya", "Jami"], [(x["title"], f"{x['filled']} / {x['n']}", f"{yangi(x['s1n'])}: {_t(x['s1'])}", f"{yangi(x['s2n'])}: {_t(x['s2'])}", x["tarb"], ("b", x["total"], OR)) for x in d["qmon"]],
                    [4.2, 2.2, 3.8, 3.8, 1.8, 1.6], "lcllcc")
        if d["wins"]:
            h.h2("Tanlov ğoliblari")
            h.table(["Tanlov", "Bosqiç", "Örin", "Öquvçilar"], [(x["title"], x["stage"], ("b", x["place"], OR), x["pupils"]) for x in d["wins"]], [6, 3.4, 1.6, 6.4], "llcl")
        if d["olymp"]:
            h.h2("Olimpiadalar")
            h.table(["Olimpiada", "Sinf", "Bosqiç", "Natija", "Iştirokçi"], [(x["title"], x["group"], x["level"], x["result"], x["n"]) for x in d["olymp"]], [5.6, 4, 2.8, 2.8, 2.2], "llllc")
        if d["contests"]:
            h.h2("Sinflararo musobaqalar")
            h.table(["Musobaqa", "Ğolib sinf", "Natijasi", "Maktab örtaçasi"], [(x["title"], x["winner"], pc(x["pct"]), pc(x["avg"])) for x in d["contests"]], [6.6, 5.4, 2.4, 3], "llcc")

    # ---- 6. Tadbirlar ----
    h.h1("Tadbirlar va yiğilişlar")
    ev = d["events"]
    if ev["done"]:
        h.table(["Sana", "Tadbir", "Sinf", "Baho"], [(x["day"], x["title"], x["group"] or "Butun maktab", x["rating"]) for x in ev["done"]], [2.8, 8.2, 4.6, 1.6], "lllc")
    else:
        h.p("Bu çorakda ötkazilgan tadbir qayd etilmagan.")
    if ev["late"]:
        h.h2("Muddati ötgan, ötkazildi deb belgilanmagan")
        h.table(["Sana", "Tadbir", "Sinf"], [(x["day"], x["title"], x["group"] or "Butun maktab") for x in ev["late"]], [2.8, 9.4, 5], "lll")
    rows = [("Sayohat va ekskursiyalar", d["trips"]), ("Koordinatorlar yiğilişi", d["meet"])]
    rows += [(a, man[k]) for a, k in (("Ota-onalar majlisi", "pm_n"), ("Majlisda qatnaşgan ota-onalar", "pm_people"), ("Onalar klubi tadbirlari", "mc_n"), ("Uçraşuvlar", "meet_n")) if _t(man.get(k)) not in ("—", "0")]
    if d["clubs"]:
        cl = d["clubs"]
        rows += [("Töğaraklar", cl["n"]), ("Töğarakka qatnaşayotgan öquvçilar", f"{cl['busy']} / {cl['total']} ({cl['pct']}%)")]
        if cl.get("att_pct") is not None:
            rows.append(("Töğarak davomati", pc(cl["att_pct"])))
    h.table(["Körsatkiç", "Soni"], [(a, ("b", b, INK)) for a, b in rows], [12, 5], "lc")
    for t, k in (("Majlislarda körilgan masalalar", "pm_topics"), ("Onalar klubi mavzulari", "mc_topics"), ("Taklif etilgan mehmonlar", "guests"), ("Uçraşuvlar mavzusi", "meet_topics")):
        if _lines(man.get(k)):
            h.box(t, _lines(man[k])[:12], INK, PALE)

    # ---- 7. Koordinatorlar ----
    if d["coords"]:
        h.h1("Eng yaxşi koordinatorlar" if ped else "Koordinatorlar işi")
        h.table(["Örin", "Koordinator", "Sinflari", "Ball", ""], [(("b", x["rank"], OR if x["rank"] <= 3 else INK), x["coordinator"]["name"], ", ".join(c["title"] for c in x["classes"]), ("b", f"{x['score']:g}", INK), ("bar", x["score"] / 100, OR if x["rank"] <= 3 else "F3B273"))
                                                                    for x in (d["coords"][:3] if ped else d["coords"])], [1.2, 5, 5.6, 1.6, 4], "cllrl")
        dis = [] if ped else [x for x in A["discipline"] if x["missed"]]
        if dis:
            h.h2("Davomat belgilanmagan kunlar")
            h.table(["Koordinator", "Belgilanmagan kun", "Belgilangan", "Vaqtida"], [(x["name"], ("b", x["missed"], RED), pc(x["coverage"]), pc(x["ontime"])) for x in sorted(dis, key=lambda x: -x["missed"])[:10]], [7, 3.8, 3.2, 3.2], "lccc")

    # ---- 8. Ota-onalar ----
    h.h1("Ota-onalar bilan iş")
    fb = d["fb"]
    h.cards([(f"{round(100 * d['linked'] / n)}%", "Botga ulangan", f"{nf(d['linked'])} / {nf(tot['pupils'])} öquvçi"), (nf(fb["n"]), "Murojaat", f"javob berilgan: {fb['ans']}", INK),
             (nf(fb["kinds"].get("shikoyat", 0)), "Şikoyat", f"taklif: {fb['kinds'].get('taklif', 0)}, savol: {fb['kinds'].get('savol', 0)}", INK), (f"{fb['hours']:g} soat" if fb["hours"] is not None else "—", "Javob vaqti", "örtaça", INK)])
    cw = d["cw"]
    if cw and cw["n"]:
        h.h2("Öquvçilar bilan alohida işlaş")
        h.table(["Körsatkiç", "Natija"], [("Alohida işlangan öquvçilar", f"{cw['kids']} nafar"), ("Işlar soni", f"{cw['n']} ta"), ("Yaxşilaniş kuzatilgan", f"{cw['better']} ta"), ("Yönalişlar", yangi(cw["kinds"])),
                                             ("E’tibor davom etadigan öquvçilar", (f"{len(cw['watch'])} nafar" if ped else ", ".join(cw["watch"])) if cw["watch"] else "yöq")] + ([("Bolalar aytgan masalalar", yangi(cw["voice"]))] if cw.get("voice") and not ped else []), [6.4, 11], "ll")

    # ---- 9. Ehson ----
    if d["ehson"]["sum"] or d["ehson"]["out"]:
        h.h1("Xayriya işlari")
        h.cards([(nf(d["ehson"]["sum"]), "Yiğilgan ehson, söm", d["ehson"]["months"]), (nf(sum(x["amount"] for x in d["ehson"]["out"])), "Sarflangan, söm", f"{len(d['ehson']['out'])} ta yordam", INK)], 2)
        if d["ehson"]["out"]:
            k = 4 if ped else 5                                # izohda oila nomi bo'lishi mumkin
            h.table(["Sana", "Yordam turi", "Kişi", "Summa (söm)", "Izoh"][:k], [(x["day"], yangi(x["kind"]), x["people"], nf(x["amount"]) if x["amount"] else "—", x["note"])[:k] for x in d["ehson"]["out"]], [2.6, 4.2, 1.6, 3, 6][:k], "llcrl"[:k])

    # ---- Yakun ----
    h.h1("Har sinf böyiça xulosa")
    h.note("Kuçli va zaif tomon maktab örtaçasiga nisbatan aniqlangan: kunlik vazifalar, davomat, öquvçi boşiga öqilgan bet, inşo va xulq." + (f" Farq: {pro['prev_label']}ka nisbatan kunlik vazifalar natijasi." if pro.get("delta") is not None else ""))
    h.table(["Sinf", "Kuçli tomoni", "Zaif tomoni", "Farq", "Tavsiya"], [(("b", x["title"], INK), x["good"], x["bad"], ("b", f"{x['delta']:+d}%", GREEN if x["delta"] > 0 else RED) if x["delta"] else "—", x["act"]) for x in sinflar(d)],
            [3.5, 4.2, 4.2, 1.3, 4.2], "lllcl", 9)
    h.h1("Xulosa")
    h.box("Yutuqlar", good + _lines(man.get("achievements")), GREEN, "EEF8F1")
    h.box("Muammolar", bad + _lines(man.get("problems")), RED, "FCF0EE")
    h.box("Tavsiyalar", todo, BLUE, "EEF4FA")
    nx, plans = d.get("next"), _lines(man.get("plans"))
    if nx or plans:
        h.h1(f"{nx['n']}-çorak rejasi" if nx else "Keyingi reja")
        h.box("Asosiy vazifalar", plans, OR, SOFT)
        if nx and nx["events"]:
            h.note(f"{nx['range']}. Sanalar ilovadagi tadbirlar rejasidan." + (" * — 288-son buyruqdagi namunaviy rejadan olingan, ilovaga hali kiritilmagan; sana taxminiy." if any(x["ref"] for x in nx["events"]) else ""))
            h.table(["Sana", "Tadbir", "Kimlar uçun", "Mas’ul"], [(x["day"] + (" *" if x["ref"] else ""), x["title"], x["group"], x["resp"] or "______________") for x in nx["events"]], [2.7, 7.7, 3.4, 3.6], "llll")
        elif nx:
            h.p(f"{nx['range']}. Bu çorak uçun ilovaga tadbir kiritilmagan.")
    h.h1("Qaror loyihasi")
    h.note("Loyiha hisobotdagi raqamlardan tuzilgan. Muddat va mas’ullar kengaşda tasdiqlanadi.")
    qr = [(f"{d['n']}-çorak yakunlari", "Hisobot ma’lumot uçun qabul qilinsin.", BOSH)] + iss
    if nx:
        qr.append((f"{nx['n']}-çorak rejasi", f"{nx['n']}-çorak tadbirlari rejasi tasdiqlansin.", BOSH))
    qr.append(("Qaror ijrosi", "Qaror bajarilişi keyingi kengaşda körib çiqilsin.", BOSH))
    h.table(["№", "Eşitildi", "Qaror", "Mas’ul", "Muddat"], [(i, a, b_, w, "__________") for i, (a, b_, w) in enumerate(qr, 1)], [.9, 5.6, 5.6, 3, 2.3], "cllll")
    for c in h.doc.tables[-1].rows[-1].cells:                  # imzo yolg'iz sahifada qolmasin
        c.paragraphs[0].paragraph_format.keep_with_next = True
    h.doc.paragraphs[-1].paragraph_format.keep_with_next = True
    h.gap(10).paragraph_format.keep_with_next = True
    sg = ([("Kengaş raisi", d.get("director")), ("Kengaş kotibi", "")] if ped else []) + [("Boş koordinator", d.get("signer"))]
    tb = h.doc.add_table(rows=len(sg), cols=3)
    for row, (who, name) in zip(tb.rows, sg):
        _keep(row)
        for c, x, a in zip(row.cells, (who, "____________________", name or "____________________"), "lcr"):
            h.cell(c, x, 11, a == "l", al=a).paragraph_format.space_before = Pt(8)
            c.paragraphs[0].paragraph_format.keep_with_next = row is not tb.rows[-1]
    _grid(tb, [WIDTH * .34, WIDTH * .3, WIDTH * .36])
    _tbl(tb)
    h.footer(f"{d['school_name']}  ·  {d['n']}-çorak hisoboti")
    cp = h.doc.core_properties
    cp.title, cp.author, cp.comments = f"{d['n']}-çorak hisoboti", d["school_name"], ""
    b = BytesIO()
    h.doc.save(b)
    return b.getvalue()
