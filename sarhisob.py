"""🎉 Yil sarhisobi — o'quvchining yil yakunidagi rasmli kartalari (1080×1350). Faqat chizish: baza va yuborish — bot.py da (ys_*).
build(d, font, logo) -> [jpg bytes]; ma'lumoti yo'q karta chiqmaydi. Matn yangi alifboda, ismlar va kitob nomlari — bazadagidek."""
import io
import math
import random
import re

W, H = 1080, 1350
INK, CREAM, ORANGE, SAND = "#1E1E22", "#FFF6EA", "#FB8204", "#FFD9A8"
GREEN, BLUE = "#0F4F3C", "#1F3A6E"
SPINES = ["#FB8204", "#1F3A6E", "#0F4F3C", "#B4432F", "#6B4A8C"]


def clean(s) -> str:
    """Shriftda yo'q belgilar (emoji) kvadrat bo'lib chiqmasin."""
    return re.sub(r"\s+", " ", re.sub(r"[^\u0020-\u024F\u02B0-\u02FF\u0400-\u04FF\u2010-\u2026]", "", str(s or ""))).strip()


def num(n) -> str:
    return f"{int(n):,}".replace(",", " ")


class Card:
    def __init__(self, bg, fg, font):
        from PIL import Image, ImageDraw
        self.img = Image.new("RGB", (W, H), bg)
        self.d = ImageDraw.Draw(self.img)
        self.bg, self.fg, self.font = bg, fg, font

    def mix(self, a, b, t):
        p = [int(x[i:i + 2], 16) for x in (a, b) for i in (1, 3, 5)]
        return "#%02X%02X%02X" % tuple(round(p[i] + (p[i + 3] - p[i]) * t) for i in range(3))

    def soft(self, t=.7):
        return self.mix(self.bg, self.fg, t)

    def text(self, x, y, s, size, weight=500, fill=None, kind="sans", anchor="lm", max_w=W - 160, low=24):
        while True:
            f = self.font(kind, size, weight)
            if size <= low or self.d.textlength(s, font=f) <= max_w:
                break
            size -= 2
        if self.d.textlength(s, font=f) > max_w:
            while s and self.d.textlength(s + "…", font=f) > max_w:
                s = s[:-1]
            s = s.rstrip() + "…"
        self.d.text((x, y), s, font=f, fill=fill or self.fg, anchor=anchor)
        return self.d.textlength(s, font=f)

    def wrap(self, s, size, weight, kind, max_w):
        f, lines = self.font(kind, size, weight), [""]
        for w in s.split():
            t = (lines[-1] + " " + w).strip()
            if lines[-1] and self.d.textlength(t, font=f) > max_w:
                lines.append(w)
            else:
                lines[-1] = t
        return lines

    def para(self, x, y, s, size, weight=500, fill=None, kind="sans", max_w=W - 160, most=3, anchor="lm", gap=1.3):
        """Bir necha qatorli matn; sig'masa kichrayadi. Oxirgi qatordan keyingi y ni qaytaradi."""
        while size > 30 and len(self.wrap(s, size, weight, kind, max_w)) > most:
            size -= 2
        for ln in self.wrap(s, size, weight, kind, max_w)[:most]:
            self.text(x, y, ln, size, weight, fill, kind, anchor, max_w)
            y += round(size * gap)
        return y

    def head(self, title, page, name):
        self.text(80, 100, title, 38, 700, max_w=620)
        self.text(W - 80, 100, f"{page}", 32, 600, self.soft(.75), anchor="rm")
        self.text(80, H - 74, name, 30, 600, self.soft(.8), max_w=620)
        self.text(W - 80, H - 74, "Yuksaliş · 2026", 30, 600, self.soft(.8), anchor="rm")

    def big(self, y, s, size=290, fill=None):
        self.text(70, y, s, size, 800, fill, max_w=W - 150)

    def stats(self, y, items):
        """Pastdagi 2–3 ta raqam ustunlari."""
        w = (W - 160) / max(1, len(items))
        for i, (v, label) in enumerate(items):
            x = 80 + i * w
            self.d.line([(x, y - 62), (x + w - 34, y - 62)], fill=self.soft(.4), width=3)
            self.text(x, y, v, 68, 800, max_w=w - 34)
            self.para(x, y + 66, label, 30, 500, self.soft(.85), max_w=w - 34, most=2, gap=1.22)

    def out(self) -> bytes:
        b = io.BytesIO()
        self.img.save(b, "JPEG", quality=92, subsampling=0)
        return b.getvalue()


def cover(d, font, logo):
    c = Card(INK, "#FFFFFF", font)
    rnd = random.Random(2026)
    for _ in range(46):                 # yuqoridagi konfetti
        x, y, r, a = rnd.randint(0, W), rnd.randint(0, 520), rnd.randint(9, 22), rnd.random() * math.pi
        dx, dy = math.cos(a) * r, math.sin(a) * r
        c.d.line([(x - dx, y - dy), (x + dx, y + dy)], fill=rnd.choice([ORANGE, SAND, "#FFFFFF", "#3E7F69", "#5B7CC0"]), width=10)
    c.d.rounded_rectangle([80, 84, 80 + 330, 84 + 150], 28, fill=CREAM)
    if logo:
        k = min(270 / logo.width, 106 / logo.height)
        lg = logo.resize((round(logo.width * k), round(logo.height * k)))
        c.img.paste(lg, (80 + (330 - lg.width) // 2, 84 + (150 - lg.height) // 2), lg)
    else:
        c.text(245, 159, "Yuksaliş", 50, 700, INK, anchor="mm", max_w=280)
    c.text(66, 640, "2026", 370, 800, ORANGE, max_w=W - 130)
    c.text(80, 850, "Yil sarhisobi", 92, 700)
    y = c.para(80, 985, d["name"], 72, 600, SAND, "serif", most=2, gap=1.15)
    c.text(80, y + 12, d["cls"], 38, 500, c.soft(.8))
    c.text(80, H - 74, d["period"], 30, 600, c.soft(.8))
    return c.out()


def tasks(d, font, page):
    c = Card(ORANGE, INK, font)
    c.head("Kunlik vazifalar", page, d["name"])
    c.big(300, num(d["done"]), 260)
    c.text(80, 465, "ta vazifa bajarildi", 50, 700)
    # har kun — bitta katak: qancha to'q bo'lsa, shuncha ko'p vazifa bajarilgan
    days = d["days"]                    # [(hafta kuni 0–6, ulush 0–1 yoki None)]
    cols = math.ceil((len(days) + days[0][0]) / 7)
    cell = min(74, (W - 160 - 64) // max(1, cols))
    x0, y0 = 80 + 64, 543
    for i, nm in enumerate(["Du", "Se", "Ço", "Pa", "Ju", "Şa", "Ya"]):
        c.text(80, y0 + i * 62 + 26, nm, 26, 600)
    for i, (wd, v) in enumerate(days):
        x, y = x0 + (i + days[0][0]) // 7 * cell, y0 + wd * 62
        box = [x, y, x + cell - 10, y + 52]
        if v is None:
            c.d.rounded_rectangle(box, 12, outline=c.mix(ORANGE, INK, .35), width=2)
        else:
            c.d.rounded_rectangle(box, 12, fill=c.mix("#FFE9CF", INK, max(0, min(1, v)) ** 1.5))
    c.text(x0, y0 + 7 * 62 + 24, "Har katak — bir kun: töqroq bölsa, köproq vazifa bajarilgan", 26, 500)
    c.stats(1105, [(num(d["submitted"]), "kun belgilandi"), (num(d["full"]), "kun hammasi bajarildi"), (num(d["streak"]), "kun ketma-ket")])
    return c.out()


def books(d, font, page):
    c = Card(CREAM, INK, font)
    c.head("Kitoblar", page, d["name"])
    c.big(300, num(d["pages"]), 260, ORANGE)
    c.text(80, 465, "bet öqildi", 50, 700)
    if d["book_top"]:
        c.text(80, 535, d["book_top"], 34, 600, "#A34F00")
    L = d["books"][:5]
    base = 985
    if L:                               # tugatilgan kitoblar — ustma-ust taxlangan
        h, rnd = 78, random.Random(len(d["name"]))
        for i, t in enumerate(L):
            y = base - (i + 1) * h
            x, w = 80 + rnd.randint(0, 50), W - 160 - rnd.randint(50, 150)
            col = SPINES[i % len(SPINES)]
            tx = INK if col == ORANGE else "#FFFFFF"
            c.d.rounded_rectangle([x, y, x + w, y + h - 6], 10, fill=col)
            c.d.line([(x + 26, y + 2), (x + 26, y + h - 9)], fill=c.mix(col, tx, .55), width=5)
            c.d.line([(x + w - 26, y + 2), (x + w - 26, y + h - 9)], fill=c.mix(col, tx, .55), width=5)
            c.text(x + 54, y + h // 2 - 3, t, 34, 600, tx, "serif", max_w=w - 108)
        c.d.line([(80, base), (W - 80, base)], fill=INK, width=6)
        if d["n_books"] > len(L):
            c.text(W - 80, base + 28, f"va yana {d['n_books'] - len(L)} ta kitob", 28, 600, c.soft(.75), anchor="rm")
    else:
        c.para(80, 700, "Har bir oçilgan sahifa — yangi bir dunyo.", 62, 500, None, "serif", most=3)
    s = [(num(d["n_books"]), "kitob tugatildi")] if d["n_books"] else []
    s.append((num(d["read_days"]), "kun kitob öqildi"))
    if d["best_pages"]:
        s.append((num(d["best_pages"]), f"bet bir kunda, {d['best_day']}"))
    c.stats(1105, s)
    return c.out()


def habits(d, font, page):
    c = Card(GREEN, "#FFFFFF", font)
    c.head("Yaxşi odatlar", page, d["name"])
    L = d["habits"][:7]                 # [(nom, necha kun)] kamayish tartibida
    c.text(80, 235, "Eng mustahkam odat", 40, 500, c.soft(.85))
    y = c.para(80, 320, L[0][0], 88, 800, SAND, most=2, gap=1.1)
    top, step = y + 55, min(118, (H - 150 - y - 55) // len(L))
    for i, (nm, n) in enumerate(L):
        yy = top + i * step
        c.text(80, yy, nm, 34, 600, max_w=700)
        c.text(W - 80, yy, f"{n} kun", 34, 700, SAND if not i else None, anchor="rm")
        c.d.rounded_rectangle([80, yy + 30, W - 80, yy + 50], 10, fill=c.mix(GREEN, "#FFFFFF", .16))
        if n:
            c.d.rounded_rectangle([80, yy + 30, 80 + max(20, (W - 160) * n / L[0][1]), yy + 50], 10, fill=ORANGE if not i else SAND)
    return c.out()


def attend(d, font, page):
    c = Card(BLUE, "#FFFFFF", font)
    c.head("Maktabda", page, d["name"])
    c.big(320, num(d["present"]), 300)
    c.text(80, 510, "kun darsda birga böldik", 50, 700, SAND)
    n, cols = d["present"], 10          # har kelgan kun — bitta yulduzcha
    size = min(92, 560 // math.ceil(n / cols))
    for i in range(n):
        x, y = 80 + (i % cols) * 92 + 46, 640 + (i // cols) * size + size / 2
        r = min(30, size * .4)
        pts = [(x + (r if k % 2 == 0 else r * .46) * math.sin(k * math.pi / 5), y - (r if k % 2 == 0 else r * .46) * math.cos(k * math.pi / 5)) for k in range(10)]
        c.d.polygon(pts, fill=ORANGE if i % 7 == 3 else SAND)
    if d["att_note"]:
        c.para(80, 1200, d["att_note"], 38, 600, max_w=W - 160, most=1)
    return c.out()


def final(d, font, page):
    c = Card(INK, "#FFFFFF", font)
    c.head("Yil unvoni", page, d["name"])
    c.text(80, 240, "2026-yilda sizning farzandingiz —", 40, 500, c.soft(.85))
    y = c.para(80, 345, d["title"], 112, 800, ORANGE, most=2, gap=1.1)
    y = c.para(80, y - 5, d["title_why"], 38, 500, most=3) + 45
    for t in d["wins"][:4]:             # yutuqlar
        c.d.ellipse([80, y - 15, 110, y + 15], fill=ORANGE)
        c.text(134, y, t, 36, 600, max_w=W - 214)
        y += 68
    c.d.line([(80, 985), (W - 80, 985)], fill=c.soft(.3), width=3)
    c.para(80, 1050, "Har bir kiçik qadam uçun rahmat. 2027-yilda yangi marralar sari birga boramiz!", 48, 500, SAND, "serif", most=3)
    return c.out()


def build(d: dict, font, logo=None, only_cover: bool = False) -> list:
    d = {**d, "name": clean(d["name"]), "cls": clean(d["cls"]), "books": [clean(b) or "Kitob" for b in d["books"]], "wins": [clean(w) for w in d["wins"]]}
    if only_cover:
        return [cover(d, font, logo)]
    parts = [f for f, ok in ((tasks, d["done"]), (books, d["pages"]), (habits, d["habits"]), (attend, d["present"])) if ok] + [final]
    n = len(parts) + 1
    return [cover(d, font, logo)] + [f(d, font, f"{i}/{n}") for i, f in enumerate(parts, 2)]
