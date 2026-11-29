"""🔗 Oila boti → English kurs boti: kurs, lug'at va kitob natijalari bir tomonlama ko'chadi.

Faqat er-xotinning (COUPLE_IDS) ma'lumoti yuboriladi. Jadval versiyasi (db._tv) o'zgarsa, keyingi aylanishda faqat
o'zgargan qatorlar ketadi. Server qayta ishga tushsa hammasi bir marta qayta yuboriladi — qabul qiluvchi takrorni o'tkazib yuboradi.
Ulash: English botda admin /oila_ulash → chiqqan qatorni oila botiga yuborish (/kurs_ulash <manzil> <kalit>).
"""
import asyncio
import hashlib
import json
import logging
import re
import time

import aiohttp
from aiogram import F
from aiogram.enums import ChatType
from aiogram.filters import Command

log = logging.getLogger("oila.kurs_sync")
CFG = "kurs_sync"
EVERY, RETRY_ABSENT, CHUNK_ROWS, CHUNK_CHARS, CONFIRM = 90, 600, 250, 1_500_000, 60

# jadval -> (kalit ustunlar, qolgan ustunlar, qo'shimcha shart)
TABLES = {
    "kurs_enroll": (("course",), ("start", "exam", "target", "created_at"), ""),
    "kurs_prog": (("course", "day", "block"), ("score", "total", "data", "feedback", "band", "at"), ""),
    "kurs_words": (("course", "w"), ("uz", "ex", "box", "due"), ""),
    "kurs_wcard": (("course", "k"), ("wrong", "rightv", "why", "cat", "box", "due", "created", "source"), ""),
    "kurs_mist": (("course", "day", "block", "qi"), ("wrong", "hits", "at"), ""),
    "kurs_log": (("course", "d", "kind"), ("n", "ok"), ""),
    "kurs_mock": (("course", "n", "part"), ("data", "score", "total", "band", "feedback", "started", "finished"), " AND finished IS NOT NULL"),
    "lugat_prog": (("b", "u", "ex"), ("best", "total", "tries", "at"), ""),
    "lugat_srs": (("b", "u", "w"), ("box", "due"), ""),
    "kurs_coins": (("course", "at", "d", "kind", "ref", "amount", "note"), (), " AND amount > 0"),
    "book_quiz": (("book",), ("best", "total", "tries", "last_at"), ""),
    "book_quiz_try": (("book", "score", "total", "secs", "at"), (), ""),
}
COIN_SEND = ("kurs", "lugat", "kitob")            # duel, vazifa va ruhiyat tangalari ko'chmaydi
BOOK_TABS = ("books", "book_log", "book_quotes", "book_session")
BOOK_COLS = ("title", "author", "pages", "current", "start_page", "status", "started", "due", "finished", "created_at", "rating", "summary", "private", "fmt", "link")
BOOK_KIDS = (("log", "SELECT l.book_id, l.day, l.page FROM book_log l JOIN books b ON b.id = l.book_id WHERE b.user_id=? ORDER BY l.day"),
             ("quotes", "SELECT q.book_id, q.text, q.page, q.created_at FROM book_quotes q JOIN books b ON b.id = q.book_id WHERE b.user_id=? ORDER BY q.id"),
             ("sess", "SELECT s.book_id, s.day, s.minutes, s.pages, s.at FROM book_session s JOIN books b ON b.id = s.book_id WHERE b.user_id=? ORDER BY s.id"))

K = None                 # family moduli
_sent: dict = {}         # uid -> {jadval: {kalit: hash}}
_vers: dict = {}         # (uid, jadval) -> oxirgi yuborilgan versiya
_gone: dict = {}         # (uid, jadval) -> {kalit: qachondan beri yo'q}
_full: set = set()       # (uid, jadval) — ishga tushgandan beri to'liq solishtirilgan
_absent: dict = {}       # uid -> qachon qayta so'raladi (English botga hali kirmagan)
_state = {"ok": None, "err": None, "rows": 0}
_lock = asyncio.Lock()


def _js(x) -> str:
    return json.dumps(x, ensure_ascii=False, default=str)


def _h(x) -> str:
    return hashlib.md5(_js(x).encode()).hexdigest()


async def cfg():
    try:
        c = json.loads(await K.kv_get(CFG) or "null")
    except ValueError:
        return None
    return c if c and c.get("url") and c.get("key") else None


async def _post(c, payload):
    async with aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=120)) as s:
        async with s.post(c["url"] + "/fapi/oila_sync", data=_js(payload).encode(), allow_redirects=False,
                          headers={"Authorization": "Bearer " + c["key"], "Content-Type": "application/json"}) as r:
            if r.status != 200:
                raise RuntimeError(f"HTTP {r.status}: {(await r.text())[:120]}")
            return await r.json()


def _ver(t):
    return tuple(K.db._tv.get(x, 0) for x in (BOOK_TABS if t == "books" else (t,)))


async def _rows(t, uid) -> list:
    """Jadvalning shu odamga tegishli qatorlari: [(kalit, qator)]."""
    if t == "kvseen":                             # 🎬 ko'rilgan videolar
        pre = f"kvseen:{uid}:"
        return [(k[len(pre):], [k[len(pre):], v]) for k, v in sorted((await K.kv_like(pre)).items())]
    if t == "books":                              # kitob o'z jurnali, iqtiboslari va mutolaa vaqti bilan bitta yozuv
        kids = {}
        for name, sql in BOOK_KIDS:
            for r in await K.db.fetch(sql, uid):
                kids.setdefault(r["book_id"], {}).setdefault(name, []).append([v for c, v in r.items() if c != "book_id"])
        out = []
        for b in await K.db.fetch("SELECT * FROM books WHERE user_id=? ORDER BY id", uid):
            row = {c: b.get(c) for c in BOOK_COLS}
            for name, _ in BOOK_KIDS:
                row[name] = (kids.get(b["id"]) or {}).get(name, [])
            out.append((f"{b['id']}|{b['created_at'] or ''}", row))
        return out
    keys, cols, cond = TABLES[t]
    al = keys + cols
    rows = await K.db.fetch(f"SELECT {', '.join(al)} FROM {t} WHERE user_id=?{cond}", uid)
    if t == "kurs_coins":
        kinds = {x for g in COIN_SEND for x in K.COIN_GROUPS[g]}
        rows = [r for r in rows if r["kind"] in kinds]
    seen, out = {}, []
    for r in rows:
        k = _js([r[c] for c in keys])
        n = seen[k] = seen.get(k, 0) + 1          # aynan bir xil yozuvlar ham alohida sanaladi
        out.append((k if n == 1 else f"{k}#{n}", [r[c] for c in al]))
    return out


async def _send_table(c, uid, t):
    """O'zgargan va o'chirilgan qatorlarni yuboradi: (yuborilgan soni, kutayotgan o'chirish bormi). None — a'zo hozircha qabul qilinmadi."""
    have = _sent[uid].setdefault(t, {})
    rows = await _rows(t, uid)
    cur = {k for k, _ in rows}
    new = [(k, row, h) for k, row in rows for h in (_h(row),) if have.get(k) != h]
    # o'chirilgan: ikki tekshiruvda ham yo'q bo'lsa yuboriladi (o'rtada tiklash yoki almashtirish ketayotgan bo'lishi mumkin)
    at, pend = time.time(), _gone.get((uid, t), {})
    pend = _gone[(uid, t)] = {k: pend.get(k, at) for k in have if k not in cur}
    due = [k for k, since in pend.items() if at - since >= CONFIRM]
    full = (uid, t) not in _full and bool(cur)    # ishga tushgandan keyin birinchi marta: o'chiq paytda o'chirilganlari ham topilsin
    i = total = 0
    first = True
    while i < len(new) or (first and (due or full)):
        part, size = [], 0
        while i < len(new) and len(part) < CHUNK_ROWS and (not part or size < CHUNK_CHARS):
            part.append(new[i])
            size += len(_js(new[i][1]))
            i += 1
        p = {"uid": uid, "t": t, "rows": [[k, row] for k, row, _ in part]}
        first = i < len(new)
        if not first:                             # oxirgi bo'lak
            if due:
                p["gone"] = due
            if full:
                p["keep"] = sorted(cur)
        r = await _post(c, p)
        if not r.get("ok"):
            return None
        have.update({k: h for k, _, h in part})
        total += len(part)
        if not first:
            for k in due:
                have.pop(k, None)
                pend.pop(k, None)
            total += len(due)
    _full.add((uid, t))
    return total, bool(pend)


async def push() -> int:
    total = 0
    async with _lock:
        c = await cfg()
        if not c:
            return 0
        for uid in list(K.COUPLE_IDS):
            if _absent.get(uid, 0) > time.time():
                continue
            if uid not in _sent:
                r = await _post(c, {"hello": [uid]})
                if uid not in (r.get("ready") or []):
                    _absent[uid] = time.time() + RETRY_ABSENT
                    continue
                _sent[uid] = {}
                _absent.pop(uid, None)
            for t in [*TABLES, "books", "kvseen"]:
                v = _ver("kv" if t == "kvseen" else t)
                if t != "kvseen" and _vers.get((uid, t)) == v:
                    continue
                n = await _send_table(c, uid, t)
                if n is None:
                    _sent.pop(uid, None)
                    _absent[uid] = time.time() + RETRY_ABSENT
                    for d in (_vers, _gone):
                        for k in [k for k in d if k[0] == uid]:
                            d.pop(k)
                    _full.difference_update([k for k in _full if k[0] == uid])
                    break
                total += n[0]
                if n[1]:
                    _vers.pop((uid, t), None)     # o'chirish tasdig'i kutilmoqda — keyingi aylanishda yana qaraladi
                else:
                    _vers[(uid, t)] = v
    _state.update(ok=time.time(), err=None, rows=_state["rows"] + total)
    return total


def reset():
    for d in (_sent, _vers, _absent, _gone, _full):
        d.clear()


async def _try_push() -> bool:
    try:
        await push()
        return True
    except Exception as e:
        _state["err"] = f"{type(e).__name__}: {e}"[:200]
        log.warning("English botga yuborilmadi: %s", _state["err"])
        return False


async def loop():
    await asyncio.sleep(60)
    wait = EVERY
    while True:
        wait = EVERY if await _try_push() else min(wait * 2, 1800)
        await asyncio.sleep(wait)


def _allowed(m) -> bool:
    return bool(m.from_user) and m.from_user.id in (K.MANAGER_IDS or K.COUPLE_IDS)


async def cmd_link(message):
    parts = (message.text or "").split()
    try:
        await message.delete()                    # kalit chatda qolmasin
    except Exception:
        pass
    if len(parts) != 3 or not re.fullmatch(r"https://[A-Za-z0-9.-]+(:[0-9]+)?", parts[1].rstrip("/")) or len(parts[2]) < 24:
        await message.answer("English botda /oila_ulash yozing va u bergan qatorni shu yerga to‘liq yuboring.")
        return
    c = {"url": parts[1].rstrip("/"), "key": parts[2]}
    try:
        r = await _post(c, {"hello": list(K.COUPLE_IDS)})
    except Exception as e:
        log.warning("kurs_ulash: %s", e)
        await message.answer("❌ Ulanmadi. English botda /oila_ulash ni qaytadan yozib, yangi qatorni yuboring.")
        return
    async with _lock:
        await K.kv_set(CFG, json.dumps(c))
        reset()
    ready = r.get("ready") or []
    lines = [f"{'✅' if u in ready else '⏳'} {K.esc(K.member_name(u))}" for u in K.COUPLE_IDS]
    await message.answer("🔗 English kurs botiga ulandi. Kurs, lug‘at va kitob natijalari endi o‘zi ko‘chadi.\n" + "\n".join(lines) +
                         ("" if len(ready) == len(K.COUPLE_IDS) else "\n⏳ — English botga bir marta kirsin, 10 daqiqada ko‘chadi."))
    asyncio.get_running_loop().create_task(_try_push())


async def cmd_unlink(message):
    async with _lock:
        await K.kv_del(CFG)
        reset()
    await message.answer("English bot bilan bog‘lanish uzildi. Ko‘chgan natijalar o‘sha botda qoladi.")


async def cmd_state(message):
    if not await cfg():
        await message.answer("English bot ulanmagan. English botda /oila_ulash yozing.")
        return
    ok = f"{int((time.time() - _state['ok']) // 60)} daqiqa oldin" if _state["ok"] else "hali yo‘q"
    await message.answer(f"🔗 English bot ulangan\nOxirgi muvaffaqiyatli tekshiruv: {ok}\nYuborilgan yozuvlar: {_state['rows']}" +
                         (f"\n⚠️ {K.esc(_state['err'])}" if _state["err"] else "") +
                         "".join(f"\n⏳ {K.esc(K.member_name(u))} English botga hali kirmagan" for u in K.COUPLE_IDS if u in _absent and u not in _sent))


def setup(module):
    global K
    K = module
    for name, fn in (("kurs_ulash", cmd_link), ("kurs_uzish", cmd_unlink), ("kurs_holat", cmd_state)):
        module.router.message.register(fn, Command(name), F.chat.type == ChatType.PRIVATE, F.func(_allowed))
    hs = module.router.message.handlers           # matn kutayotgan ishlovchilardan oldin tursin — kalit kitob nomi bo'lib yozilmasin
    hs[:] = hs[-3:] + hs[:-3]
