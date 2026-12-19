"""🪑 Partaga o'tqazish sxemasi. Bazaga tegmaydi, sof hisob.

O'rinlar ro'yxati: qator × parta × 2 (chap, o'ng); 0 — bo'sh o'rin. 1-qator — doskaga eng yaqin.
"""
import random


def joy(i: int, cols: int) -> tuple:
    """O'rin raqami -> (qator, parta, tomon)."""
    return i // (cols * 2), i % (cols * 2) // 2, i % 2


def yaqin(a: int, b: int, cols: int) -> int:
    """2 — bitta partada; 1 — yonma-yon yo'lakda yoki oldinma-ketin; 0 — uzoq."""
    (r1, c1, _), (r2, c2, _) = joy(a, cols), joy(b, cols)
    if r1 == r2 and c1 == c2:
        return 2
    return 1 if (r1 == r2 and abs(a - b) == 1) or (c1 == c2 and abs(r1 - r2) == 1) else 0


def _narx(seats, at, dis, like, front, alone, cols) -> int:
    n = 0
    for a, b in dis:
        n += (0, 40, 200)[yaqin(at[a], at[b], cols)]
    for k in front:
        n += joy(at[k], cols)[0] * 60
    for k in alone:
        m = seats[at[k] ^ 1]
        n += 0 if m and ((k, m) in like or (m, k) in like) else 25 if m else 35
    return n


def tuz(kids: list, rows: int, cols: int, like: set, dis: set, front: set, alone: set, seed: int = 0) -> list:
    """Eng yaxshi joylashuv (mahalliy qidiruv). Hamma bola bir martadan joylashadi; ortiqcha o'rin orqada bo'sh qoladi."""
    n = rows * cols * 2
    if len(kids) > n:
        raise ValueError("o'rin yetmaydi")
    rnd = random.Random(seed)
    have = set(kids)
    dis = {tuple(sorted(p)) for p in dis if p[0] in have and p[1] in have}
    front, alone = [k for k in kids if k in front], [k for k in kids if k in alone]
    best, bn = None, None
    used = min(n, (len(kids) + 1) // 2 * 2)                  # oldingi partalar to'ladi, orqadagilari bo'sh
    for _ in range(4):
        order = list(kids)
        rnd.shuffle(order)
        order.sort(key=lambda k: k not in front)
        seats = order + [0] * (n - len(order))
        at = {k: i for i, k in enumerate(seats) if k}
        cur = _narx(seats, at, dis, like, front, alone, cols)
        for step in range(4000):
            if not cur:
                break
            i, j = rnd.randrange(used), rnd.randrange(used)
            if i == j or not (seats[i] or seats[j]):
                continue
            seats[i], seats[j] = seats[j], seats[i]
            for x in (i, j):
                if seats[x]:
                    at[seats[x]] = x
            new = _narx(seats, at, dis, like, front, alone, cols)
            if new <= cur or rnd.random() < .02 * (1 - step / 4000) and new - cur < 60:
                cur = new
            else:
                seats[i], seats[j] = seats[j], seats[i]
                for x in (i, j):
                    if seats[x]:
                        at[seats[x]] = x
        if bn is None or cur < bn:
            best, bn = list(seats), cur
        if not bn:
            break
    return best


def tekshir(seats: list, cols: int, like: set, dis: set, front: set, alone: set) -> dict:
    """Koordinatorga izoh: {clash: [(a, b, yaqinlik)], back: [orqada qolgan, oldinda o'tirishi kerak bo'lganlar], pal: [yoqtirgan sherigi bor]}."""
    at = {k: i for i, k in enumerate(seats) if k}
    clash = {tuple(sorted(p)) for p in dis if p[0] in at and p[1] in at}
    near = [(a, b, yaqin(at[a], at[b], cols)) for a, b in sorted(clash)]
    return {"clash": [x for x in near if x[2]], "back": [k for k in front if k in at and joy(at[k], cols)[0] > 0],
            "pal": [k for k in alone if k in at and ((k, seats[at[k] ^ 1]) in like or (seats[at[k] ^ 1], k) in like)]}
