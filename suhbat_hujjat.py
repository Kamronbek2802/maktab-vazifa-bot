"""📄 Alohida ishlash: o'quvchi bilan suhbat bayonnomasi (Word). Bazaga tegmaydi.

items — [{child_id, child, group, day, kind, note, said, result, next_step, minutes, by}]. Kiritilgan matnlar o'zgartirilmaydi.
"""
import re
from datetime import datetime

from huquqiy import W, kun

YON = {"read": "Kitob öqiş", "study": "Darslar, uy vazifasi", "behav": "Xulq-odob", "att": "Davomat, keçikiş", "parent": "Ota-ona bilan suhbat",
       "talk": "Şaxsiy suhbat", "talent": "Iqtidor, olimpiada", "other": "Boşqa"}
NAT = {"better": "Yaxşilandi", "same": "Özgarmadi", "watch": "E’tibor kerak"}
BAD = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _c(x) -> str:
    return BAD.sub("", str(x or "")).strip()


def _qa(said: str):
    """«Savol? — javob» qatorlari -> (savol, javob); savolsiz qator oldingi javobning davomi yoki alohida gap."""
    out = []
    for ln in (x.strip() for x in said.splitlines()):
        if not ln:
            continue
        m = re.match(r"(.+?\?)\s+[—–-]\s*(.*)", ln)
        if m:
            out.append([m[1], m[2]])
        elif out:
            out[-1][1] = f"{out[-1][1]}\n{ln}".strip()
        else:
            out.append(["", ln])
    return out


def _yozuv(w, x):
    if x["note"]:
        w.h("Nima qilindi")
        for ln in _c(x["note"]).splitlines():
            w.p(ln)
    qa = _qa(_c(x["said"]))
    if qa:
        w.h("Ota-onaning sözlari" if x["kind"] == "parent" else "Öquvçining sözlari")
        if any(q for q, _ in qa):
            w.t(["Savol", "Javob"], qa, (6, 11))
        else:
            for _, a in qa:
                for ln in a.splitlines():
                    w.p(f"— {ln}")
    if x.get("voices"):
        w.h("Taklif va murojaatlari")
        w.t(["Turi va mavzusi", "Mazmuni", "Natijasi"], [(f"{v['kind'].split(' ', 1)[1]}: {v['cat'].split(' ', 1)[1]}", _c(v["text"]),
                                                          "\n".join(y for y in (v["status"].split(" ", 1)[-1], _c(v["answer"])) if y)) for v in x["voices"]], (4.5, 8, 4.5))
    due = x.get("due") and kun(datetime.strptime(x["due"], "%Y-%m-%d").date())
    tail = [(a, v) for a, v in (("Natija", NAT.get(x["result"], "")), ("Keyingi qadam", _c(x["next_step"])), ("Qadam sanasi", due)) if v]
    if tail:
        w.kv(tail)


def build(items: list, label: str, one: bool, req: dict, blank: bytes = None) -> bytes:
    w = W(blank)
    by: dict = {}
    for x in sorted(items, key=lambda x: (x["child"], x["day"], x["id"])):
        by.setdefault(x["child_id"], []).append(x)
    for rows in by.values():
        x = rows[0]
        w.page(req, True)
        w.title("ÖQUVÇI BILAN SUHBAT BAYONNOMASI" if one else "ÖQUVÇI BILAN ALOHIDA IŞLAŞ")
        day = lambda r: kun(datetime.strptime(r["day"], "%Y-%m-%d").date())
        head = [("Öquvçi", x["child"]), ("Sinf", x["group"])]
        if one:
            head += [("Sana", day(x)), ("Yönaliş", YON.get(x["kind"], x["kind"]))] + ([("Davomiyligi", f"{x['minutes']} daqiqa")] if x["minutes"] else [])
            w.kv(head)
            _yozuv(w, x)
        else:
            w.kv(head + [("Davr", label), ("Suhbatlar soni", str(len(rows)))])
            for i, r in enumerate(rows, 1):
                w.p(f"{i}. {day(r)} · {YON.get(r['kind'], r['kind'])}" + (f" · {r['minutes']} daqiqa" if r["minutes"] else ""), "l", True, 13, before=10, after=2, keep=True)
                _yozuv(w, r)
        w.sign([("Suhbatni ötkazdi", n) for n in dict.fromkeys(_c(r["by"]) for r in rows)])
    return w.out()


def partalar(sinf: str, rows: int, cols: int, names: list, req: dict, blank) -> bytes:
    """🪑 Partalar sxemasi: 1-qator doskaga yaqin. Sabablar (munosabat, sog'liq) hujjatga yozilmaydi."""
    w = W(blank)
    w.page(req, True)
    w.title("PARTALAR SXEMASI", _c(sinf))
    w.p("DOSKA", "c", True, 13, before=4, after=6)
    k = cols * 2
    while rows > 1 and not any(names[(rows - 1) * k:rows * k]):       # orqadagi bo'sh qatorlar chiqmaydi
        rows -= 1
    w.t([""] + [f"{c + 1}-parta, {s}" for c in range(cols) for s in ("çap", "öng")], [[f"{r + 1}"] + [_c(x) for x in names[r * k:r * k + k]] for r in range(rows)],
        [.6] + [2] * k, 10 if cols > 2 else 11, True)
    return w.out()


def aytdingiz(items: list, oy: str, req: dict, blank) -> bytes:
    """📢 «Siz aytdingiz — biz qildik» plakati (ismsiz)."""
    w = W(blank)
    w.page(req, True)
    w.title("SIZ AYTDINGIZ — BIZ QILDIK", oy)
    w.t(["Siz aytdingiz", "Biz qildik"], [(_c(x["said"]), _c(x["did"])) for x in items], (1, 1), 13)
    w.p("Fikringizni sinfdagi «Bolalar qutisi» QR kodi orqali yozing. Ismingiz ixtiyoriy.", "c", False, 12, before=8)
    return w.out()
