"""🎬 Yil sarhisobi videosi (MP4, 720×1280): hikoya sahifasidagi sahnalar + musiqa. Botdan ALOHIDA jarayon bo'lib ishga tushadi:
    python sarhisob_video.py kirish.json chiqish.mp4      (kirish: {"d": karta, "fonts": {serif, sans}, "logo": png yo'li, "audio": papka})
Tezlik siri: joyiga tushgan element fonga «yopishtiriladi», har kadrda faqat harakatdagilar chiziladi."""
import functools
import json
import math
import os
import random
import shutil
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

from sarhisob import clean, num

W, H, FPS, U = 720, 1280, 25, 7.2
INK, CREAM, O, SAND, GREEN, BLUE, WHITE = "#1E1E22", "#FFF6EA", "#FB8204", "#FFD9A8", "#0F4F3C", "#1F3A6E", "#FFFFFF"
SP = [(O, INK), (BLUE, WHITE), (GREEN, WHITE), ("#B4432F", WHITE), ("#6B4A8C", WHITE)]
X = round(7 * U)
FONTS: dict = {}


def ffmpeg_exe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg")


@functools.lru_cache(maxsize=300)
def font(kind, size, weight):
    try:
        f = ImageFont.truetype(FONTS[kind], size)
        try:
            f.set_variation_by_axes([weight])
        except Exception:
            pass
        return f
    except Exception:
        pass
    try:
        return ImageFont.truetype(f"/usr/share/fonts/truetype/dejavu/DejaVu{'Serif' if kind == 'serif' else 'Sans'}{'-Bold' if weight >= 600 else ''}.ttf", size)
    except Exception:
        return ImageFont.load_default(size)


def width(s, f):
    return f.getlength(s)


def text(s, size, color, weight=700, kind="sans", max_w=W - 2 * X, lines=1, gap=1.25, low=20):
    """Matn rasmi (shaffof fonda): sig'masa qatorga bo'linadi, keyin kichrayadi, oxirida … bilan kesiladi."""
    size = round(size)
    while True:
        f, L = font(kind, size, weight), [""]
        for w in s.split():
            t = (L[-1] + " " + w).strip()
            if L[-1] and width(t, f) > max_w:
                L.append(w)
            else:
                L[-1] = t
        if size <= low or (len(L) <= lines and all(width(x, f) <= max_w for x in L)):
            break
        size -= 1
    L = L[:lines]
    for i, x in enumerate(L):
        while width(x, f) > max_w and len(x) > 2:
            x = x[:-2].rstrip() + "…"
        L[i] = x
    step, pad = round(size * gap), round(size * .22)
    im = Image.new("RGBA", (max(1, math.ceil(max(width(x, f) for x in L)) + 2 * pad), step * len(L) + 2 * pad), color + "00")
    d = ImageDraw.Draw(im)
    for i, x in enumerate(L):
        d.text((pad, pad + i * step + step / 2), x, font=f, fill=color, anchor="lm")
    im.pad = pad
    return im


def shape(w, h, fn, k=3):
    im = Image.new("RGBA", (round(w) * k, round(h) * k))
    fn(ImageDraw.Draw(im), k)
    return im.resize((round(w), round(h)), Image.LANCZOS)


def rrect(w, h, r, fill=None, line=None, lw=2):
    return shape(w, h, lambda d, k: d.rounded_rectangle([0, 0, round(w) * k - 1, round(h) * k - 1], r * k, fill=fill, outline=line, width=lw * k))


def star(s, color):
    pts = [(.5 + (.48 if i % 2 == 0 else .22) * math.sin(i * math.pi / 5), .52 - (.48 if i % 2 == 0 else .22) * math.cos(i * math.pi / 5)) for i in range(10)]
    return shape(s, s, lambda d, k: d.polygon([(x * s * k, y * s * k) for x, y in pts], fill=color))


def ease(p):
    return 1 - (1 - p) ** 3


def back(p, s=1.7):
    return 1 + (s + 1) * (p - 1) ** 3 + s * (p - 1) ** 2


class Scene:
    def __init__(self, bg, sec):
        self.bg, self.sec, self.els, self.base, self.conf, self.last = bg, sec, [], Image.new("RGB", (W, H), bg), [], None

    def add(self, im, x, y, t=0.0, kind="up", dur=.7, rot=0.0, fn=None):
        p = getattr(im, "pad", 0) if im else 0
        self.els.append({"im": im, "x": round(x) - p, "y": round(y) - p, "t": t, "k": kind, "d": dur, "r": rot, "fn": fn})
        return self

    def count(self, n, x, y, size, color, t=.2, dur=1.5):
        while width(num(n), font("sans", size, 800)) > W - 2 * X:
            size -= 4
        f = font("sans", size, 800)
        self.add(None, x, y, t, "count", dur, fn=lambda d, e: d.text((x - size * .04, y), num(n * e), font=f, fill=color, anchor="lm"))

    def burst(self, t, n):
        rnd = random.Random(int(t * 100) + n)
        for i in range(n):
            s = i % 2
            a, v = (-.62 if s else -.38) * math.pi + (rnd.random() - .5) * .7, H * (.5 + rnd.random() * .62)
            self.conf.append((t, W if s else 0, H * .74, math.cos(a) * v, math.sin(a) * v, rnd.random() * 6, (rnd.random() - .5) * 9, 9 + rnd.random() * 9, (O, SAND, WHITE, "#3E7F69", "#5B7CC0")[i % 5]))

    def put(self, img, el, p):
        im, k, x, y = el["im"], el["k"], el["x"], el["y"]
        if k == "count":
            el["fn"](ImageDraw.Draw(img), ease(p))
            return
        if p >= 1:
            img.paste(im, (x, y), im)
            return
        if k == "up":
            y += round(50 * (1 - ease(p)))
            a = im.getchannel("A").point([round(v * p) for v in range(256)])
            img.paste(im, (x, y), a)
        elif k == "pop":
            s = max(.02, back(p))
            q = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.BILINEAR)
            img.paste(q, (x + (im.width - q.width) // 2, y + (im.height - q.height) // 2), q)
        elif k == "drop":
            e = back(p, 1.1)
            q = im.rotate(el["r"] * (1 - e), Image.BILINEAR, expand=True) if el["r"] else im
            img.paste(q, (x - (q.width - im.width) // 2, y - (q.height - im.height) // 2 - round(760 * (1 - e))), q)
        elif k == "grow":
            q = im.crop((0, 0, max(1, round(im.width * ease(p))), im.height))
            img.paste(q, (x, y), q)

    def frame(self, t):
        """Kadr; hech narsa qimirlamayotgan bo'lsa — oldingi kadrning o'zi qaytadi."""
        live = []
        for el in list(self.els):
            p = (t - el["t"]) / el["d"]
            if p >= 1:
                self.put(self.base, el, 1)
                self.els.remove(el)
                self.last = None
            elif p > 0:
                live.append((el, p))
        fly = [c for c in self.conf if 0 < t - c[0] < 4]
        if not live and not fly:
            if self.last is None:
                self.last = self.base.copy()
            return self.last
        self.last = None
        img = self.base.copy()
        for el, p in live:
            self.put(img, el, p)
        d = ImageDraw.Draw(img)
        for t0, x, y, vx, vy, a, s, w, c in fly:
            q = t - t0
            z = (1 - math.exp(-q * .9)) / .9                       # havo qarshiligi
            px, py, a = x + vx * z, y + vy * z + 330 * q * q, a + s * q
            if py < H + 20:
                dx, dy = math.cos(a) * w / 2, math.sin(a) * w / 2
                d.line([(px - dx, py - dy), (px + dx, py + dy)], fill=c, width=6)
        return img


def head(s, title, color):
    s.add(text(title, 4.6 * U, color), X, 11 * U, 0, dur=.4)


def stats(s, items, color, t):
    w = (W - 2 * X) / len(items)
    for i, (v, lb) in enumerate(items):
        x = X + i * w
        s.add(rrect(w - 20, 3, 1, color), x, 137 * U, t + i * .12)
        s.add(text(num(v), 8 * U, color, 800, max_w=w - 20), x, 139.5 * U, t + i * .12)
        s.add(text(lb, 3.5 * U, color, 500, max_w=w - 16, lines=2), x, 150 * U, t + i * .12)


def scenes(d, logo):
    out = []
    s = Scene(INK, 5)
    if logo:
        k = min(200 / logo.width, 84 / logo.height)
        lg, card = logo.resize((round(logo.width * k), round(logo.height * k)), Image.LANCZOS), rrect(250, 116, 22, CREAM)
        card.paste(lg, ((250 - lg.width) // 2, (116 - lg.height) // 2), lg)
        s.add(card, X, 12 * U, .1)
    f = font("sans", round(38 * U), 800)
    x = X - 10
    for i, c in enumerate("2026"):
        im = Image.new("RGBA", (round(width(c, f)) + 30, round(40 * U)), O + "00")
        ImageDraw.Draw(im).text((15, 20 * U), c, font=f, fill=O, anchor="lm")
        s.add(im, x - 15, 42 * U, .15 + i * .14, "drop", .8, -14)
        x += width(c, f) - 12
    s.add(text("Yil sarhisobi", 9.6 * U, WHITE), X, 82 * U, .9)
    nm = text(d["name"], 8.4 * U, SAND, 600, "serif", lines=2, gap=1.15)
    s.add(nm, X, 102 * U, 1.3)
    s.add(text(d["cls"], 4.2 * U, WHITE, 600), X, 104 * U + nm.height - nm.pad * 2, 1.6)
    s.add(text(d["period"], 3.8 * U, "#C9C9CF", 600), X, 160 * U, 1.9)
    s.burst(.8, 60)
    out.append(s)
    if d["done"]:
        s = Scene(O, 7)
        head(s, "Kunlik vazifalar", INK)
        s.count(d["done"], X, 34 * U, round(28 * U), INK)
        s.add(text("ta vazifa bajarildi", 6 * U, INK), X, 50 * U, .3)
        off, n = d["days"][0][0], len(d["days"])
        cols = math.ceil((n + off) / 7)
        cw, step = min(8.4 * U, (W - 2 * X - 8 * U) / cols), min(.05, 2.4 / n)
        for i, a in enumerate(("Du", "Se", "Ço", "Pa", "Ju", "Şa", "Ya")):
            s.add(text(a, 3.3 * U, INK, 600), X, (67.4 + i * 7.6) * U, .3)
        for i, (_wd, v) in enumerate(d["days"]):
            px, py = X + 8 * U + (i + off) // 7 * cw, (66 + (i + off) % 7 * 7.6) * U
            if v is None:
                s.add(rrect(cw - 7, 6.6 * U, 9, None, "#B25C08"), px, py, .3)
            else:
                k = max(0, min(1, v)) ** 1.5
                s.add(rrect(cw - 7, 6.6 * U, 9, "#%02X%02X%02X" % tuple(round(p + (q - p) * k) for p, q in ((255, 30), (233, 30), (207, 34)))), px, py, .9 + i * step, "pop", .35)
        s.add(text("Har katak — bir kun", 3.8 * U, INK, 600), X, 121 * U, 1)
        stats(s, [(a, b) for a, b in ((d["submitted"], "kun belgilandi"), (d["full"], "kun hammasi bajarildi"), (d["streak"] if d["streak"] > 1 else 0, "kun ketma-ket")) if a], INK, 3)
        out.append(s)
    if d["pages"]:
        s = Scene(CREAM, 7)
        head(s, "Kitoblar", INK)
        s.count(d["pages"], X, 34 * U, round(28 * U), O)
        s.add(text("bet öqildi", 6 * U, INK), X, 50 * U, .3)
        if d["book_top"]:
            s.add(text(d["book_top"], 3.9 * U, "#A34F00", 600, lines=2), X, 60 * U, .6)
        L = d["books"][:5]
        if L:
            s.add(rrect(W - 2 * X, 5, 1, INK), X, 125 * U, .3)
            for i, t in enumerate(L):
                w, (bg, fg) = (W - 2 * X) * (.94, .94, .9, .9, .88)[i], SP[i]
                b = rrect(w, 8.6 * U, 9, bg)
                g = ImageDraw.Draw(b)
                for z in (20, b.width - 24):
                    g.rectangle([z, 0, z + 4, b.height], fill=fg if bg != O else "#6A3A08")
                q = text(t, 4.2 * U, fg, 600, "serif", max_w=w - 90)
                b.paste(q, (40 - q.pad, (b.height - q.height) // 2), q)
                s.add(b, X + (W - 2 * X) * (0, .05, .02, .07, .03)[i], (125 - (i + 1) * 9.2) * U, .9 + i * .35, "drop", .65, 9 if i % 2 else -8)
            if d["n_books"] > len(L):
                q = text(f"va yana {d['n_books'] - len(L)} ta kitob", 3.8 * U, INK, 600)
                s.add(q, W - X - q.width + 2 * q.pad, 127.5 * U, 2.8)
        else:
            s.add(text("Har bir oçilgan sahifa — yangi bir dunyo.", 9 * U, INK, 500, "serif", lines=4), X, 80 * U, 1)
        stats(s, [(a, b) for a, b in ((d["n_books"], "kitob tugatildi"), (d["read_days"], "kun kitob öqildi"), (d["best_pages"], f"bet bir kunda, {d['best_day']}")) if a], INK, 3)
        out.append(s)
    if d["habits"]:
        s = Scene(GREEN, 6.5)
        L = d["habits"][:7]
        head(s, "Yaxşi odatlar", WHITE)
        s.add(text("Eng mustahkam odat", 4 * U, "#C6D6D1", 600), X, 25 * U, .1)
        s.add(text(L[0][0], 10 * U, SAND, 800, lines=2, gap=1.1), X, 32 * U, .4)
        for i, (a, n) in enumerate(L):
            y = (62 + i * 14) * U
            q = text(f"{n} kun", 4.1 * U, WHITE if i else SAND)
            s.add(text(a, 4.1 * U, WHITE, 600, max_w=W * .6), X, y, .3)
            s.add(q, W - X - q.width + 2 * q.pad, y, .3)
            s.add(rrect(W - 2 * X, 2.6 * U, 9, "#35695A"), X, y + 6.6 * U, .3)
            s.add(rrect(max(24, (W - 2 * X) * n / L[0][1]), 2.6 * U, 9, SAND if i else O), X, y + 6.6 * U, .9 + i * .2, "grow", 1)
        out.append(s)
    if d["present"]:
        s = Scene(BLUE, 6.5)
        n = d["present"]
        head(s, "Maktabda", WHITE)
        s.count(n, X, 34 * U, round(28 * U), WHITE)
        s.add(text("kun darsda birga böldik", 6 * U, SAND), X, 50 * U, .3)
        cols = 13 if n > 70 else 10 if n > 40 else 8
        z, step = (W - 2 * X) / cols, min(.09, 2.6 / n)
        a, b = star(z * .84, SAND), star(z * .84, O)
        y0 = 104 * U - math.ceil(n / cols) * z / 2
        for i in range(n):
            s.add(b if i % 7 == 3 else a, X + i % cols * z, y0 + i // cols * z, .9 + i * step, "pop", .45)
        if d["att_note"]:
            s.add(text(d["att_note"], 5.6 * U, WHITE, lines=2), X, 148 * U, 3.3)
        out.append(s)
    s = Scene(INK, 9.8)
    head(s, "Yil unvoni", WHITE)
    s.add(text("2026-yilda", 4 * U, "#C9C9CF", 600), X, 25 * U, .2)
    q = text(d["title"], 13 * U, O, 800, lines=2, gap=1.08)
    s.add(q, X, 32 * U, 1.35, "pop", .7)
    y = 36 * U + q.height - 2 * q.pad
    q = text(d["title_why"], 4.1 * U, WHITE, 600, lines=3)
    s.add(q, X, y, 2.2)
    y += q.height + 4 * U
    for i, t in enumerate(d["wins"][:4]):
        q = text(t, 4.1 * U, WHITE, 600, max_w=W - 2 * X - 5 * U, lines=2)
        if y + q.height - 2 * q.pad > 124 * U:          # pastdagi tilakka tegmasin
            break
        s.add(rrect(2.6 * U, 2.6 * U, 9, O), X, y + 1.3 * U, 2.6 + i * .3, "pop", .4)
        s.add(q, X + 5 * U, y, 2.6 + i * .3)
        y += q.height - 2 * q.pad + 2.6 * U
    s.add(text("Har bir kiçik qadam uçun rahmat. 2027-yilda yangi marralar sari birga boramiz!", 5 * U, SAND, 500, "serif", lines=4, gap=1.35), X, 126 * U, 4)
    s.add(text(d["name"], 3.8 * U, "#C9C9CF", 600, max_w=W * .42, low=14), X, 160 * U, 4.4)
    q = text("Yuksaliş maktabi", 3.8 * U, O)
    s.add(q, W - X - q.width + 2 * q.pad, 160 * U, 4.4)
    s.burst(1.45, 100)
    s.burst(2.6, 60)
    out.append(s)
    return out


def render(inp, out):
    J = json.load(open(inp, encoding="utf-8"))
    FONTS.update(J["fonts"])
    d = J["d"]
    d = {**d, "name": clean(d["name"]), "cls": clean(d["cls"]), "books": [clean(b) or "Kitob" for b in d["books"]], "wins": [clean(w) for w in d["wins"]]}
    logo = Image.open(J["logo"]).convert("RGBA") if J.get("logo") else None
    S = scenes(d, logo)
    total = sum(s.sec for s in S)
    F = total - S[-1].sec
    tmp = out + ".part.mp4"
    au = [os.path.join(J["audio"], x) for x in ("musiqa.mp3", "yakun.mp3")]
    P = subprocess.Popen(
        [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", au[0], "-i", au[1], "-filter_complex",
         f"[1:a]atrim=0:{F + .5:.2f},afade=t=out:st={F:.2f}:d=0.5[a];[2:a]adelay={int(F * 1000)}|{int(F * 1000)}[b];[a][b]amix=inputs=2:duration=longest:normalize=0[m]",
         "-map", "0:v", "-map", "[m]", "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-threads", "2", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
         "-movflags", "+faststart", tmp], stdin=subprocess.PIPE)
    prev, seen, raw = None, None, b""
    for s in S:
        for i in range(round(s.sec * FPS)):
            t = i / FPS
            im = s.frame(t)
            if prev is not None and t < .36:                      # yangi sahna o'ngdan surilib kiradi
                x = round(W * (1 - ease(t / .36)))
                mix = Image.new("RGB", (W, H))
                mix.paste(prev, (x - W, 0))
                mix.paste(im, (x, 0))
                im = mix
            if im is not seen:
                raw, seen = im.tobytes(), im
            P.stdin.write(raw)
        prev = s.frame(s.sec + 9).copy()
        if s is S[0]:
            t_ = prev.copy()
            t_.thumbnail((320, 320))
            t_.save(out + ".jpg", "JPEG", quality=85)
    P.stdin.close()
    if P.wait():
        raise SystemExit("ffmpeg xatosi")
    os.replace(tmp, out)
    print(json.dumps({"sec": round(total)}))


if __name__ == "__main__":
    render(sys.argv[1], sys.argv[2])
