"""📽 Pedagogik kengash uchun choraklik taqdimot (PowerPoint). Ma'lumot — bot.py _qx_data (Word hisobot bilan bitta manba),
xulosa va sinflar tahlili — chorak_hisobot.py. Diagrammalar haqiqiy PowerPoint diagrammasi (tahrirlasa bo'ladi).
Muammoli o'quvchi va past o'rindagi koordinator ismi chiqmaydi; slaydga sig'magan jadval keyingi slaydga o'tadi."""
import re
import unicodedata
from io import BytesIO
from math import ceil

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_TICK_LABEL_POSITION, XL_TICK_MARK
from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml import parse_xml
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from chorak_hisobot import BOSH, _lines, _t, nf, pc, sinflar, xulosa
from toplam_hujjat import yangi

# mavzu ranglari: Dizayn → Ranglar'dan butun taqdimotni birdan o'zgartirsa bo'ladi
THEME = {"dk1": "1E1E22", "lt1": "FFFFFF", "dk2": "5F636A", "lt2": "F4F4F5", "accent1": "E87400", "accent2": "2E9E5B", "accent3": "C8402F",
         "accent4": "2F6FB0", "accent5": "F6C99B", "accent6": "D99A00", "hlink": "2F6FB0", "folHlink": "5F636A"}
INK, WHITE, GREY, SOFT, OR, GREEN, RED, BLUE, PEACH = (TC.TEXT_1, TC.BACKGROUND_1, TC.TEXT_2, TC.BACKGROUND_2, TC.ACCENT_1, TC.ACCENT_2, TC.ACCENT_3, TC.ACCENT_4, TC.ACCENT_5)
X0, W, Y0, YB = .6, 12.13, 1.5, 6.75          # dyuym: chap chet, kenglik, mazmun boshi va oxiri
KOP = 14                                       # shundan ko'p sinf bitta diagrammada mayda bo'lib ketadi
AL = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}


def cut(x, n):
    x = _t(x)
    return x if len(x) <= n else x[:n - 1].rsplit(" ", 1)[0].rstrip(" ,.;:«(") + "…"


def nb(x):
    return nf(x).replace(" ", "\u00a0")               # son o'rtasidan bo'linmasin


def _h(text, size, width, em=.48):
    """Matnning taxminiy balandligi (dyuym): Calibri harfi o'rtacha 0,42 em, qolgani — zaxira."""
    per = max(1, int(width * 72 / (size * em)))
    return sum(max(1, ceil(len(s) / per)) for s in str(text).split("\n")) * size * 1.2 / 72


class P:
    def __init__(self, footer):
        self.prs = prs = Presentation()
        prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
        m = prs.slide_master
        for rel in m.part.rels.values():
            if rel.reltype.endswith("/theme"):
                x = rel.target_part._blob.decode("utf-8")
                for k, v in THEME.items():
                    x = re.sub(rf"<a:{k}>.*?</a:{k}>", f'<a:{k}><a:srgbClr val="{v}"/></a:{k}>', x, flags=re.S)
                rel.target_part._blob = x.encode("utf-8")
        ls = prs.slide_layouts
        self.dark, self.light = ls.get_by_name("Title Slide"), ls.get_by_name("Title Only")
        for lay in list(ls):
            if lay not in (self.dark, self.light):
                ls.remove(lay)
        for own in (m, self.light, self.dark):               # sana/kolontitul joylari keraksiz: raqam va nom maketda turadi
            for s in list(own.placeholders):
                if s.placeholder_format.type in (13, 15, 16):
                    s._element.getparent().remove(s._element)
        for s in list(m.placeholders) + list(self.light.placeholders) + list(self.dark.placeholders):
            s.text_frame.margin_left = s.text_frame.margin_right = 0      # sarlavha kartalar bilan bir chiziqda
        for s in m.placeholders:
            s.left, s.width = Inches(X0), Inches(W)
            s.top, s.height = (Inches(.5), Inches(.8)) if s.placeholder_format.type == 1 else (Inches(Y0), Inches(YB - Y0))
        ts = m._element.find(qn("p:txStyles")).find(qn("p:titleStyle")).find(qn("a:lvl1pPr"))
        ts.set("algn", "l")
        ts.find(qn("a:defRPr")).set("sz", "3000")
        ts.find(qn("a:defRPr")).set("b", "1")
        self._foot(footer)
        self.dark.background.fill.solid()
        self.dark.background.fill.fore_color.theme_color = INK
        for s in self.dark.placeholders:
            one = s.placeholder_format.type == 3
            s.left, s.width, s.top, s.height = Inches(.9), Inches(11.2), Inches(2.5 if one else 4.35), Inches(1.7 if one else 1.3)

    def _foot(self, text):
        tree = self.light._element.cSld.spTree
        for i, (x, w, al, body) in enumerate(((X0, 9, "l", None), (11.73, 1, "r", "num"))):
            run = '<a:fld id="{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}" type="slidenum"><a:rPr lang="uz-Latn-UZ" sz="1100"><a:solidFill><a:schemeClr val="tx2"/></a:solidFill></a:rPr><a:t>‹#›</a:t></a:fld>' if body else \
                '<a:r><a:rPr lang="uz-Latn-UZ" sz="1100"><a:solidFill><a:schemeClr val="tx2"/></a:solidFill></a:rPr><a:t/></a:r>'
            el = parse_xml('<p:sp xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                           f'<p:nvSpPr><p:cNvPr id="{90 + i}" name="{"Slayd raqami" if body else "Maktab nomi"}"/><p:cNvSpPr txBox="1"/><p:nvPr userDrawn="1"/></p:nvSpPr><p:spPr><a:xfrm><a:off x="{Inches(x)}" y="{Inches(6.98)}"/><a:ext cx="{Inches(w)}" cy="{Inches(.28)}"/></a:xfrm>'
                           f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr><p:txBody><a:bodyPr lIns="0" tIns="0" rIns="0" bIns="0" anchor="ctr"/><a:lstStyle/><a:p><a:pPr algn="{al}"/>{run}</a:p></p:txBody></p:sp>')
            if not body:
                el.find(".//" + qn("a:t")).text = text
            tree.append(el)

    def slide(self, title, notes=""):
        s = self.s = self.prs.slides.add_slide(self.light)
        s.shapes.title.text = title
        s.shapes.title.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        self._note(notes)
        return s

    def _note(self, notes):
        t = "\n".join(notes) if isinstance(notes, list) else notes
        if t:
            self.s.notes_slide.notes_text_frame.text = t

    def _para(self, tf, first, text, size, color, bold, al, after=0):
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        p.alignment, p.space_after = AL[al], Pt(after)
        for part in text if isinstance(text, list) else [(text, color, bold)]:
            r = p.add_run()
            r.text, r.font.size, r.font.bold = _t(part[0]), Pt(size), part[2]
            r.font.color.theme_color = part[1]
        return p

    def text(self, x, y, w, h, lines, anchor="t", name="Matn"):
        """lines: [(matn | [(matn, rang, qalin)…], o'lcham, rang, qalin, tekislash, keyingi oraliq)]"""
        b = self.s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        b.name = name
        tf = b.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE}[anchor]
        for i, ln in enumerate(lines):
            t, size, color, bold, al, after = (tuple(ln) + (INK, False, "l", 0)[len(ln) - 2:])[:6]
            self._para(tf, not i, t, size, color, bold, al, after)
        return b

    def card(self, x, y, w, h, fill=SOFT, name="Karta"):
        c = self.s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        c.name, c.adjustments[0], c.shadow.inherit = name, min(.5, .12 / min(w, h)), False
        c.fill.solid()
        c.fill.fore_color.theme_color = fill
        c.line.fill.background()
        return c

    def stat(self, x, y, w, h, val, lab, sub="", color=OR, fill=SOFT, size=40):
        self.card(x, y, w, h, fill)
        on = fill != SOFT
        self.text(x + .28, y + .1, w - .56, h - .2, [(val, size, WHITE if on else color, True), (lab, 16, WHITE if on else INK, True)] + ([(sub, 16 if on else 13, WHITE if on else GREY)] if sub else []), "m", lab)

    def dots(self, x, y, w, h, title, lines, color, mark, tall=0):
        """Kartada belgili ro'yxat; sig'magani tushib qoladi, qaytadi: nechta sig'di."""
        need = 1.0 + sum(max(.42, _h(t, 15, w - 1.35)) + .2 for t in lines)
        self.card(x, y, w, min(h, max(need, tall)))
        self.text(x + .35, y + .25, w - .7, .45, [(title, 20, color, True)])
        yy, k = y + .9, 0
        for t in lines:
            hh = max(.42, _h(t, 15, w - 1.35))
            if yy + hh > y + h - .2:
                break
            o = self.s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x + .35), Inches(yy), Inches(.36), Inches(.36))
            o.shadow.inherit, o.name = False, "Belgi"
            o.fill.solid()
            o.fill.fore_color.theme_color = color
            o.line.fill.background()
            tf = o.text_frame
            tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
            tf.vertical_anchor = MSO_ANCHOR.MIDDLE
            self._para(tf, True, mark, 14, WHITE, True, "c")
            self.text(x + .9, yy + .04, w - 1.25, hh, [(t, 15)])
            yy, k = yy + hh + .2, k + 1
        return k

    def chart(self, x, y, w, h, cats, vals, kind="bar", colors=None, fmt="0", color=OR, mn=0, mx=None, size=13, title=""):
        """bar — yotiq, col — tik, line — chiziq. colors: ustunma-ustun rang (mavzu rangi)."""
        cd = CategoryChartData(number_format=fmt)
        cd.categories = cats
        cd.add_series(title or "Qiymat", vals)
        T = {"bar": XL_CHART_TYPE.BAR_CLUSTERED, "col": XL_CHART_TYPE.COLUMN_CLUSTERED, "line": XL_CHART_TYPE.LINE_MARKERS}[kind]
        f = self.s.shapes.add_chart(T, Inches(x), Inches(y), Inches(w), Inches(h), cd)
        f.name = title or "Diagramma"
        f._element.nvGraphicFramePr.cNvPr.set("descr", f"{title}: " + ", ".join(f"{a} {b}" for a, b in zip(cats, vals)))
        c = f.chart
        c.has_legend = c.has_title = False
        c.font.size = Pt(size)
        c.font.color.theme_color = INK
        va, ca = c.value_axis, c.category_axis
        va.visible = va.has_major_gridlines = ca.has_major_gridlines = False
        va.minimum_scale = mn
        if mx:
            va.maximum_scale = mx
        ca.major_tick_mark, ca.tick_label_position = XL_TICK_MARK.NONE, XL_TICK_LABEL_POSITION.LOW
        ca.format.line.color.theme_color = SOFT
        if kind == "bar":
            ca.reverse_order = True
        pl = c.plots[0]
        pl.has_data_labels = True
        dl = pl.data_labels
        dl.number_format, dl.number_format_is_linked, dl.font.size, dl.font.bold = fmt, False, Pt(size), True
        dl.font.color.theme_color = INK
        dl.position = XL_LABEL_POSITION.ABOVE if kind == "line" else XL_LABEL_POSITION.OUTSIDE_END
        se = pl.series[0]
        if kind == "line":
            se.smooth = False
            se.format.line.width = Pt(3)
            se.format.line.color.theme_color = color
            se.marker.size = 9
            se.marker.format.fill.solid()
            se.marker.format.fill.fore_color.theme_color = color
            se.marker.format.line.color.theme_color = color
            return
        pl.gap_width = 45
        se.format.fill.solid()
        se.format.fill.fore_color.theme_color = color
        for i, q in enumerate(colors or []):
            if q != color:
                se.points[i].format.fill.solid()
                se.points[i].format.fill.fore_color.theme_color = q

    def table(self, title, head, rows, widths, al="", size=14, notes="", sub=""):
        """Jadval; balandligi hisoblanadi, sig'masa keyingi slaydga bo'linadi. Katak: matn | (matn, rang, qalin)."""
        k = W / sum(widths)
        ws, al = [w * k for w in widths], al or "l" * len(widths)
        tx = lambda c: _t(c[0] if isinstance(c, tuple) else c)
        hs = [max(_h(tx(c), size, w - .24, .42) for c, w in zip(r, ws)) + .2 for r in rows]
        y0 = Y0 + (.4 if sub else 0)
        room = YB - y0 - .45
        cnt = max(1, ceil(sum(hs) / room))
        while True:                                             # teng bo'lamiz; birortasi sig'masa — bitta slayd ko'proq
            pages, i = [], 0
            for left in range(cnt, 0, -1):
                m = ceil((len(rows) - i) / left)
                pages.append(list(zip(rows[i:i + m], hs[i:i + m])))
                i += m
            if cnt >= len(rows) or all(sum(x[1] for x in g) <= room for g in pages):
                break
            cnt += 1
        for i, pg in enumerate(pages):
            self.slide(title + (f" ({i + 1}/{len(pages)})" if len(pages) > 1 else ""), notes if not i else "")
            if sub:
                self.text(X0, Y0 - .08, W, .35, [(sub, 13, GREY)])
            f = self.s.shapes.add_table(len(pg) + 1, len(ws), Inches(X0), Inches(y0), Inches(W), Inches(.45 + sum(x[1] for x in pg)))
            f.name = title
            t = f.table
            st = f._element.graphic.graphicData.tbl.tblPr
            st.find(qn("a:tableStyleId")).text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"      # uslubsiz, to'rsiz
            for c, w in zip(t.columns, ws):
                c.width = Inches(w)
            for ri, (row, hh) in enumerate([(head, .45)] + pg):
                t.rows[ri].height = Inches(hh)
                for ci, v in enumerate(row):
                    c = t.cell(ri, ci)
                    c.margin_left = c.margin_right = Inches(.12)
                    c.margin_top = c.margin_bottom = Inches(.05)
                    c.vertical_anchor = MSO_ANCHOR.MIDDLE
                    c.fill.solid()
                    c.fill.fore_color.theme_color = INK if not ri else WHITE if ri % 2 else SOFT
                    q = v if isinstance(v, tuple) else (v, INK, False)
                    self._para(c.text_frame, True, q[0], size, WHITE if not ri else q[1], True if not ri else q[2], al[ci])


def build(d: dict, logo: bytes = None) -> bytes:
    n, s, A, R, prev, man = d["n"], d["school"], d["att"], d["read"], d.get("prev") or {}, d.get("man") or {}
    tot, pro, ak, rk = s["totals"], s["pro"], A["kpi"], R["kpi"]
    good, iss = xulosa({**d, "ped": True})
    pl = prev.get("label")
    h = P(f"{d['school_name']}  ·  {n}-çorak yakunlari")

    # 1. Muqova
    m = h.s = h.prs.slides.add_slide(h.dark)
    m.shapes.title.text = f"{n}-çorak yakunlari"
    p = m.shapes.title.text_frame.paragraphs[0]
    m.shapes.title.text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM
    p.runs[0].font.size, p.runs[0].font.color.theme_color = Pt(60), WHITE
    tf = m.placeholders[1].text_frame
    tf.vertical_anchor = MSO_ANCHOR.TOP
    h._para(tf, True, f"Pedagogik kengaş  ·  {d['ys']}–{d['ys'] + 1} öquv yili", 24, OR, True, "l", 6)
    h._para(tf, False, f"{d['range']}  ·  {d['asof']} holatiga", 18, WHITE, False, "l")
    if logo:
        h.card(.9, .8, 1.35, 1.35, WHITE, "Logotip foni")
        pic = m.shapes.add_picture(BytesIO(logo), 0, 0)
        k = Inches(1.05) / max(pic.width, pic.height)
        pic.width, pic.height = int(pic.width * k), int(pic.height * k)
        pic.left, pic.top, pic.name = Inches(1.575) - pic.width // 2, Inches(1.475) - pic.height // 2, "Maktab logotipi"
    h.text(2.55 if logo else .9, .8, 9, 1.35, [(d["school_name"], 22, WHITE, True)], "m", "Maktab nomi")
    h.text(.9, 6.4, 11.2, .4, [(f"Ma’ruzaçi: {_t(d.get('signer'))}, Boş koordinator" if d.get("signer") else "Ma’ruzaçi: Boş koordinator", 16, WHITE)], name="Ma’ruzaçi")
    h._note([f"Botda bu çorak böyiça ma’lumot {d['since']}dan boşlangan, undan oldingi kunlar hisobga kirmagan."] if d.get("since") else "")

    # 2. Raqamlar
    h.slide("Çorak raqamlarda", "Hamma raqam ilovadagi ma’lumotdan olingan. Batafsil jadvallar Word hisobotda.")
    was = lambda k, u="": f"{pl}da: {nf(prev[k]) if not u else f'{prev[k]:g}{u}'}" if prev.get(k) else ""
    big = [(pc(ak["rate"]), "Davomat", was("rate", "%") or f"{nf(ak['unexcused'])} ta sababsiz holat", WHITE, OR),
           (pc(tot["avg"]), "Kunlik vazifalar", f"{pro['prev_label']}ka nisbatan {pro['delta']:+d}%" if pro.get("delta") else "örtaça natija", WHITE, INK)]
    for i, (v, a, b, c, f) in enumerate(big):
        h.stat(X0 + i * 6.165, Y0, 5.965, 2.55, v, a, b, c, f, 66)
    sm = [(nf(tot["pupils"]), "Öquvçi", f"{tot['classes']} ta sinf"), (nf(rk["pages"]), "Öqilgan bet", was("pages") or f"öquvçi boşiga {nf(rk['per_child'])}"),
          (nf(rk["finished"]), "Tugatilgan kitob", was("finished")), (nf(len(d["events"]["done"])), "Ötkazilgan tadbir", f"{d['trips']} ta sayohat" if d["trips"] else "")]
    for i, (v, a, b) in enumerate(sm):
        h.stat(X0 + i * 3.0825, 4.25, 2.8825, 2.4, v, a, b, INK if not i else OR)

    # 3. Yutuq va muammolar
    good, bad = good + _lines(man.get("achievements")), [x[0] for x in iss] + _lines(man.get("problems"))
    if good or bad:
        sl = h.slide("Yutuqlar va e’tibor talab qiladigan masalalar" if good and bad else "Yutuqlar" if good else "E’tibor talab qiladigan masalalar")
        w = 5.965 if good and bad else W
        a = h.dots(X0, Y0, w, YB - Y0, "Yutuqlar", good, GREEN, "✓", YB - Y0 if bad else 0) if good else 0
        b = h.dots(X0 + (6.165 if good else 0), Y0, w, YB - Y0, "E’tibor kerak", bad, RED, "!", YB - Y0 if good else 0) if bad else 0
        if good[a:] or bad[b:]:
            h.s = sl
            h._note(["Slaydga siğmaganlari:"] + good[a:] + bad[b:])

    # 4. Reyting
    cl = d["cls"]
    if cl and any(x["total"] for x in cl):
        one = [x for x in cl if x["rank"] == 1]
        h.slide("Sinflar reytingi" + (f": 1-örin {one[0]['title']}" if len(cl) > KOP and len(one) == 1 else ""), "Reytingga kunlik vazifalar, kitobxonlik, davomat, inşo, xulq va boşqa mezonlar kiradi.")
        fmt = "0.0" if any(x["total"] % 1 for x in cl) else "0"
        if len(cl) > KOP:                                       # sinf ko'p: ikki ustun, bir xil o'lchovda
            k, mx = ceil(len(cl) / 2), max(x["total"] for x in cl) * 1.15
            for i, part in enumerate((cl[:k], cl[k:])):
                h.chart(X0 - .1 + i * 6.165, Y0 - .1, 6.1, YB - Y0 + .15, [cut(f"{x['rank']}. {x['title']}", 34) for x in part], [round(x["total"], 1) for x in part],
                        colors=[OR if x["rank"] <= 3 else PEACH for x in part], color=PEACH, fmt=fmt, mx=mx, size=12, title="Sinflar reytingi, ball")
        else:
            h.chart(X0 - .1, Y0 - .1, 8.4, YB - Y0 + .15, [cut(x["title"], 32) for x in cl], [round(x["total"], 1) for x in cl], colors=[OR if x["rank"] <= 3 else PEACH for x in cl],
                    color=PEACH, fmt=fmt, title="Sinflar reytingi, ball")
            h.card(9.1, Y0, 3.63, YB - Y0, INK)
            h.text(9.4, Y0 + .35, 3.05, YB - Y0 - .7, [("1-örin", 18, OR, True, "l", 6)] + [(x["title"], 24 if len(one) < 3 else 18, WHITE, True, "l", 4) for x in one[:3]]
                   + [(f"{one[0]['total']:g} ball", 20, OR, True, "l", 22)] + [(f"{x['rank']}-örin: {x['title']}", 16, WHITE, False, "l", 6) for x in cl if 1 < x["rank"] <= 3][:3]
                   + [(f"Eng yuqori ball: {d['cls_max']:g}", 13, PEACH)], "m", "Ğoliblar")

    # 5. Davomat
    if ak["records"]:
        low = sorted((c for c in A["classes"] if c["rate"] is not None and c["rate"] < 90), key=lambda c: c["rate"])
        ab = A["absent"]
        h.slide(f"Davomat {pc(ak['rate'])}" + (f", {len(low)} ta sinfda 90% dan past" if low else ", barça sinflarda 90% dan yuqori"),
                ([f"Kamida bir marta sababsiz dars qoldirgan öquvçilar: {ab['any']} nafar, şundan 3 va undan köp marta: {ab['many']} nafar."] if ab["any"] else [])
                + (["Davomati 90% dan past sinflar: " + ", ".join(f"{c['title']} {c['rate']}%" for c in low) + "."] if low else []))
        wk = d["weeks"]
        if len(wk) > 1:
            L = [w["rate"] for w in wk]
            h.text(X0, Y0 - .05, 8.2, .35, [("Haftalar böyiça, %", 15, GREY, True)])
            mon = lambda t: "\n".join(t.split(" – ")[0].rsplit(" ", 1)) if " " in t else t
            h.chart(X0 - .1, Y0 + .3, 8.4, YB - Y0 - .3, [mon(w["label"]) for w in wk], L, "line", mn=max(0, min(L) // 10 * 10 - 10), mx=102, size=12, title="Haftalik davomat, %")
        else:
            C = [c for c in A["classes"] if c["rate"] is not None]
            big = len(C) > KOP
            C = sorted(C, key=lambda c: c["rate"])[:12] if big else C
            h.text(X0, Y0 - .05, 8.2, .35, [("Davomati eng past 12 sinf, %" if big else "Sinflar böyiça, %", 15, GREY, True)])
            h.chart(X0 - .1, Y0 + .3, 8.4, YB - Y0 - .3, [cut(c["title"], 32) for c in C], [c["rate"] for c in C], mx=112, title="Sinflar davomati, %")
        h.stat(9.1, Y0, 3.63, 1.55, nf(ak["unexcused"]), "Sababsiz holat", "", RED if ak["unexcused"] else GREEN, size=36)
        h.stat(9.1, Y0 + 1.75, 3.63, 1.55, nf(ak["excused"]), "Sababli holat", "", INK, size=36)
        h.card(9.1, Y0 + 3.5, 3.63, 1.75)
        h.text(9.38, Y0 + 3.6, 3.1, 1.55, [("Eng past davomat" if low else "Belgilangan kunlar", 14, INK, True, "l", 4)]
               + ([(cut(f"{c['title']}", 27) + f": {c['rate']}%", 13) for c in low[:3]] if low else [(pc(ak["coverage"]), 28, OR, True)]), "m")

    # 6. Vazifalar
    tasks = sorted((t for t in s["tasks"] if t.get("rate") is not None), key=lambda t: -t["rate"])
    if tasks and tot["active"]:
        hi, lo = tasks[0], tasks[-1]
        h.slide("Kunlik vazifalar bajarilişi", [f"Eng yaxşi bajarilgani: «{yangi(hi['title'])}», {hi['rate']}%.", f"Eng kam bajarilgani: «{yangi(lo['title'])}», {lo['rate']}%.",
                                                "Taqsimot: a’lo 90–100%, yaxşi 70–89%, örta 50–69%, past 1–49%."])
        h.text(X0, Y0 - .05, 6.5, .35, [("Vazifalar böyiça, %", 15, GREY, True)])
        h.chart(X0 - .1, Y0 + .3, 6.9, YB - Y0 - .3, [cut(re.sub(r"\s*\(.*\)$", "", yangi(t["title"])), 34) for t in tasks], [t["rate"] for t in tasks], colors=[RED if t["rate"] < 50 else PEACH if t["rate"] < 70 else OR for t in tasks],
                mx=112, size=13 if len(tasks) <= 12 else 11, title="Vazifalar bajarilişi, %")
        h.card(7.7, Y0, 5.03, YB - Y0)
        h.text(8, Y0 + .25, 4.5, .35, [("Öquvçilar natijasi, nafar", 15, GREY, True)])
        h.chart(7.85, Y0 + .65, 4.75, YB - Y0 - .8, ["A’lo", "Yaxşi", "Örta", "Past", "Natija yöq"], pro["dist"], "col", [GREEN, GREEN, TC.ACCENT_6, RED, GREY], size=13, title="Öquvçilar natijasi taqsimoti")

    # 7. Kitobxonlik
    if rk["pages"]:
        C = sorted(R["classes"], key=lambda c: c["place"])
        big = len(C) > KOP
        C = C[:12] if big else C
        up = round(100 * (rk["pages"] - prev["pages"]) / prev["pages"]) if prev.get("pages") else 0
        h.slide(f"Kitobxonlik: {nf(rk['pages'])} bet öqildi", [f"Bu {pl}dan {up}% köp." if up > 0 else f"Bu {pl}dan {-up}% kam." if up < 0 else ""]
                + (["Eng köp öqilgan kitoblar: " + ", ".join(f"«{x['title']}»" for x in R["popular"][:5]) + "."] if R["popular"] else []))
        h.text(X0, Y0 - .05, 8, .35, [("Bir öquvçiga töğri kelgan bet" + (", eng faol 12 sinf" if big else ""), 15, GREY, True)])
        h.chart(X0 - .1, Y0 + .3, 8.4, YB - Y0 - .3, [cut(c["title"], 32) for c in C], [round(c["per_child"]) for c in C], fmt="# ##0", color=BLUE, title="Bir öquvçiga öqilgan bet")
        for i, (v, a, b) in enumerate(((nf(rk["finished"]), "Tugatilgan kitob", was("finished")), (pc(rk["readers_pct"]), "Kitob öqiganlar", f"{nf(rk['readers'])} nafar öquvçi"), (nf(rk["per_child"]), "Öquvçi boşiga bet", ""))):
            h.stat(9.1, Y0 + i * 1.8, 3.63, 1.65, v, a, b, BLUE, size=34)

    # 8. Faxrlanamiz
    cols = [(t, L) for t, L in (("Eng yaxşi natija", [(x["name"], f"{pc(x['pct'])}, {x['cls']}") for x in s["top"][:5]]),
                                ("Eng faol kitobxonlar", [(x["name"], f"{nb(x['pages'])} bet, {x['group']}") for x in (R["top"][:5] if rk["pages"] else [])]),
                                ("Eng yaxşi koordinatorlar", [(unicodedata.normalize("NFKC", x["coordinator"]["name"]), f"{x['score']:g} ball") for x in d["coords"][:3] if x["score"]])) if L]
    if cols:
        h.slide("Çorakning eng yaxşilari")
        w = (W - .2 * (len(cols) - 1)) / len(cols)
        for i, (t, L) in enumerate(cols):
            x = X0 + i * (w + .2)
            h.card(x, Y0, w, YB - Y0)
            h.text(x + .3, Y0 + .25, w - .6, .4, [(t, 19, OR, True)])
            for j, (a, b) in enumerate(L):
                y = Y0 + .95 + j * .84
                h.text(x + .3, y, .5, .6, [(str(j + 1), 26, OR if not j else GREY, True)], "m", "Örin")
                h.text(x + .8, y, w - 1, .62, [(cut(a, 32), 15, INK, True), (cut(b, 36), 12, GREY)], "m", a)

    # 9. Tadbirlar va tanlovlar
    ev = d["events"]
    L = [(x["day"], x["title"], x["group"] or "Butun maktab") for x in ev["done"]]
    Z = [(x["title"], f"{x['stage']}, {x['place']}") for x in d["wins"]] + [(x["title"], f"{x['level']}, {x['result']}".strip(", ")) for x in d["olymp"]] + [(x["title"], f"ğolib: {x['winner']}") for x in d["contests"]]
    if L or Z:
        h.slide("Tadbirlar va tanlovlar" if L and Z else "Ötkazilgan tadbirlar" if L else "Tanlov va musobaqalar",
                ([f"Muddati ötgan, ötkazildi deb belgilanmagan tadbirlar: {len(ev['late'])} ta."] if ev["late"] else []) + ([f"Yana {len(L) - 7} ta tadbir Word hisobotda."] if len(L) > 7 else []) + ([f"Yana {len(Z) - 7} ta tanlov natijasi Word hisobotda."] if len(Z) > 7 else []))
        bl = [(t, q) for t, q in ((f"Ötkazildi: {len(L)} ta tadbir", [(b, f"{a}, {c}") for a, b, c in L]), (f"Tanlov natijalari: {len(Z)} ta", Z)) if q]
        w = 5.965 if len(bl) == 2 else W
        tall = 1.05 + .61 * min(7, max(len(q) for _t0, q in bl))
        for i, (t, q) in enumerate(bl):
            x = X0 + i * 6.165
            h.card(x, Y0, w, min(tall, YB - Y0))
            h.text(x + .35, Y0 + .25, w - .7, .4, [(t, 19, OR if not i else BLUE, True)])
            for j, (a, b) in enumerate(q[:7]):
                h.text(x + .35, Y0 + .85 + j * .61, w - .7, .55, [(cut(a, int(w * 9)), 15, INK, True), (cut(b, int(w * 11)), 12, GREY)], name=cut(a, 40))

    # 10. Sinflar tahlili
    short = lambda t: re.sub(r" \(maktabda.*\)$", "", t).replace("maktab örtaçasi atrofida", "örtaça atrofida").replace("örtaçadan past yönaliş", "past yönaliş")
    rows = [((x["title"], INK, True), (short(x["good"]), GREEN if ":" in x["good"] else GREY, False), (short(x["bad"]), RED if ":" in x["bad"] else GREY, False), x["act"]) for x in sinflar(d)]
    if rows:
        h.table("Har sinfning kuçli va zaif tomoni", ["Sinf", "Kuçli tomoni", "Zaif tomoni", "Tavsiya"], rows, [3.4, 2.2, 2.4, 5.2], sub="Maktab örtaçasiga nisbatan")

    # 11. Keyingi chorak rejasi
    nx, plans = d.get("next"), _lines(man.get("plans"))
    if plans:
        h.slide(f"{nx['n']}-çorakdagi asosiy vazifalar" if nx else "Asosiy vazifalar")
        k = h.dots(X0, Y0, W, YB - Y0, nx["range"] if nx else "Reja", plans, OR, "→")
        h._note(["Slaydga siğmaganlari:"] + plans[k:] if plans[k:] else "")
    if nx and nx["events"]:
        ref = any(x["ref"] for x in nx["events"])
        h.table(f"{nx['n']}-çorak tadbirlari", ["Sana", "Tadbir", "Kimlar uçun"], [((x["day"] + (" *" if x["ref"] else ""), OR, True), cut(x["title"], 150), x["group"]) for x in nx["events"]], [2.2, 7.6, 2.6],
                sub=nx["range"] + (".  * 288-son buyruqdagi namunaviy rejadan, sanasi taxminiy" if ref else ""))

    # 12. Qaror loyihasi
    qr = [("Hisobot ma’lumot uçun qabul qilinsin.", BOSH)] + [x[1:] for x in iss] + ([(f"{nx['n']}-çorak tadbirlari rejasi tasdiqlansin.", BOSH)] if nx else []) + [("Qaror bajarilişi keyingi kengaşda körib çiqilsin.", BOSH)]
    h.table("Qaror loyihasi", ["№", "Qaror", "Mas’ul", "Muddat"], [((i, OR, True), a.replace(" (röyxat 2-bölimda)", ""), b, "________") for i, (a, b) in enumerate(qr, 1)], [.7, 7.4, 2.7, 1.8], "clll", 16,
            "Muddat ustuni böş: kengaşda kelişilgan sanani şu yerga yozing.", "Mas’ul va muddatlar kengaşda tasdiqlanadi")

    cp = h.prs.core_properties
    cp.title, cp.author, cp.comments = f"{n}-çorak yakunlari", d["school_name"], ""
    b = BytesIO()
    h.prs.save(b)
    return b.getvalue()
