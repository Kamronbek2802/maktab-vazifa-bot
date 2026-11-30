"""🔗 Oila boti ⇄ English kurs boti: kurs, lug'at va kitob natijalari ikki tomonga ko'chadi.

Faqat er-xotinning (COUPLE_IDS) ma'lumoti yuboriladi. Jadval versiyasi (db._tv) o'zgarsa, keyingi aylanishda faqat
o'zgargan qatorlar ketadi. Server qayta ishga tushsa hammasi bir marta qayta yuboriladi — qabul qiluvchi takrorni o'tkazib yuboradi.
Har aylanishda avval yuboriladi, keyin English botda qilingan ish so'rab olinadi (pull): yozuv faqat bu yerdagi qator
English bot bilgan holatda (base) turgan bo'lsa qabul qilinadi — orada bu yerda o'zgargan bo'lsa, bu yerdagisi qoladi.
English botda a'zo o'chirgan kitob va chiqqan kurs bu yerda ham o'chadi (_take_dels). Bu yerda yo'q kurslar (arab) kelmaydi.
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
_pver: dict = {}         # uid -> English botdagi oxirgi olingan versiya
_state = {"ok": None, "err": None, "rows": 0, "got": 0, "perr": None}
PK = {"lugat_srs": ("b", "w")}                    # birlamchi kaliti boshqacha jadval
LINK_RX = re.compile(r"https?://(?:www[.])?mutolaa[.](?:com|uz)/(?:[a-z]{2}/)?book/[A-Za-z0-9_%.-]{1,250}", re.I)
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


def _same(a, b) -> bool:
    return (a or None) == (b or None)


async def _take_row(uid, t, e) -> bool:
    keys, cols, _ = TABLES[t]
    al = keys + cols
    if t == "kurs_coins":
        r = dict(zip(al, e["row"]))
        if r["kind"] not in {x for g in COIN_SEND for x in K.COIN_GROUPS[g]} or type(r["amount"]) is not int or not 0 < r["amount"] <= 1000 or not r["ref"]:
            return False
        if await K.db.fetchrow("SELECT 1 AS x FROM kurs_coins WHERE user_id=? AND ref=?", uid, r["ref"]):
            return False
        await K.db.execute("INSERT INTO kurs_coins(user_id, course, at, d, kind, ref, amount, note) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                           uid, r["course"], r["at"], r["d"], r["kind"], r["ref"], r["amount"], r["note"])
        return True
    if t == "book_quiz_try":
        r = dict(zip(al, e["row"]))
        if await K.db.fetchrow("SELECT 1 AS x FROM book_quiz_try WHERE user_id=? AND book=? AND at=?", uid, r["book"], r["at"]):
            return False
        await K.db.execute("INSERT INTO book_quiz_try(user_id, book, score, total, secs, at) VALUES(?, ?, ?, ?, ?, ?)",
                           uid, *(r[c] for c in al))
        return True
    kv = dict(zip(keys, json.loads(e["k"])))
    if "course" in kv and kv["course"] not in K._kurs:
        return False
    pk = PK.get(t, keys)
    w = " AND ".join(f"{c}=?" for c in pk)
    old = await K.db.fetchrow(f"SELECT {', '.join(al)} FROM {t} WHERE user_id=? AND {w}", uid, *(kv[c] for c in pk))
    if not old:
        if e.get("base") or e.get("del"):
            return False                          # bu yerda o'chirilgan — qaytarilmaydi
        if len(e["row"]) != len(al):
            return False
        await K.db.execute(f"INSERT INTO {t}(user_id, {', '.join(al)}) VALUES({', '.join('?' * (len(al) + 1))}) ON CONFLICT DO NOTHING", uid, *e["row"])
        return True
    if not e.get("base") or _h(json.loads(_js([old[c] for c in al]))) != e["base"]:
        return False                              # orada bu yerda o'zgargan — keyingi yuborishda hal bo'ladi
    if e.get("del"):
        if t != "kurs_mist":
            return False
        await K.db.execute(f"DELETE FROM {t} WHERE user_id=? AND {w}", uid, *(kv[c] for c in pk))
        return True
    r = dict(zip(al, e["row"]))
    n = {c: r[c] for c in cols if old[c] != r[c]}
    if not n:
        return False
    await K.db.execute(f"UPDATE {t} SET {', '.join(c + '=?' for c in n)} WHERE user_id=? AND {w}", *n.values(), uid, *(kv[c] for c in pk))
    return True


async def _take_kids(uid, bid, log_, quotes, sess):
    for d, pg in log_:
        await K.db.execute("INSERT INTO book_log(book_id, day, page) VALUES(?, ?, ?) ON CONFLICT(book_id, day) DO UPDATE SET page=excluded.page", bid, d, pg)
    qs = {y["text"] for y in await K.db.fetch("SELECT text FROM book_quotes WHERE book_id=?", bid)}
    for text, page, at in quotes:
        if text not in qs:
            await K.db.execute("INSERT INTO book_quotes(book_id, text, page, created_at) VALUES(?, ?, ?, ?)", bid, text, page, at)
    ss = {(y["day"], y["at"]) for y in await K.db.fetch("SELECT day, at FROM book_session WHERE book_id=?", bid)}
    for day, mins, pages, at in sess:
        if (day, at) not in ss:
            await K.db.execute("INSERT INTO book_session(user_id, book_id, day, minutes, pages, at) VALUES(?, ?, ?, ?, ?, ?)", uid, bid, day, mins, pages, at)


async def _take_book(uid, e) -> bool:
    new = e.get("new")
    if new:
        bk = K.book_key(new["title"])
        for y in await K.db.fetch("SELECT * FROM books WHERE user_id=?", uid):
            if K.book_key(y["title"]) == bk and _same(y["fmt"], new.get("fmt")) and _same(y["created_at"], new.get("created_at")):
                return False                      # oldingi aylanishda qo'shilgan, hali bog'lanmagan
        new = {c: new.get(c) for c in (*BOOK_COLS, "log", "quotes", "sess")}
        if new["link"] and not LINK_RX.fullmatch(str(new["link"])):
            new["link"] = None
        new["current"], new["start_page"] = new["current"] or 0, new["start_page"] or 0
        bid = await K.db.insert(f"INSERT INTO books(user_id, {', '.join(BOOK_COLS)}) VALUES({', '.join('?' * (len(BOOK_COLS) + 1))}) RETURNING id",
                                uid, *(new[c] for c in BOOK_COLS))
        await _take_kids(uid, bid, new["log"] or [], new["quotes"] or [], new["sess"] or [])
        return True
    bid, _, at = str(e["k"]).partition("|")
    b = await K.db.fetchrow("SELECT * FROM books WHERE id=? AND user_id=?", int(bid), uid)
    if not b or (b["created_at"] or "") != at:
        return False
    bid, done = b["id"], False
    n = {c: v for c, (was, v) in (e.get("set") or {}).items()
         if c in BOOK_COLS and c != "created_at" and _same(b[c], was) and not _same(b[c], v)}
    if n.get("link") and not LINK_RX.fullmatch(str(n["link"])):
        n.pop("link")
    for c in ("title", "status", "current", "start_page"):
        if c in n and n[c] is None:
            n.pop(c)
    if n:
        await K.db.execute(f"UPDATE books SET {', '.join(c + '=?' for c in n)} WHERE id=?", *n.values(), bid)
        done = True
    have = {y["day"]: y["page"] for y in await K.db.fetch("SELECT day, page FROM book_log WHERE book_id=?", bid)}
    put = []
    for d, (was, v) in (e.get("log") or {}).items():
        if have.get(d) != was or have.get(d) == v:
            continue
        done = True
        if v is None:
            await K.db.execute("DELETE FROM book_log WHERE book_id=? AND day=?", bid, d)
        else:
            put.append((d, v))
    for text in e.get("q_del") or []:
        await K.db.execute("DELETE FROM book_quotes WHERE book_id=? AND text=?", bid, text)
    for d, at in e.get("s_del") or []:
        await K.db.execute("DELETE FROM book_session WHERE book_id=? AND day=? AND at=?", bid, d, at)
    await _take_kids(uid, bid, put, e.get("q_add") or [], e.get("s_add") or [])
    return done or any(e.get(x) for x in ("q_add", "q_del", "s_add", "s_del"))


async def _del_book(uid, z) -> int:
    n = 0
    for b in await K.db.fetch("SELECT * FROM books WHERE user_id=?", uid):
        if z["k"]:
            hit = z["k"] == f"{b['id']}|{b['created_at'] or ''}"
        else:                                     # hali bog'lanmagan kitob
            hit = K.book_key(b["title"]) == z["n"] and (b["fmt"] or "") == z["fmt"] and (b["created_at"] or "") == z["at"]
        if not hit:
            continue
        bid = b["id"]
        lg = [dict(x) for x in await K.db.fetch("SELECT day, page FROM book_log WHERE book_id=?", bid)]
        qs = [dict(x) for x in await K.db.fetch("SELECT text, page, created_at FROM book_quotes WHERE book_id=?", bid)]
        await K.audit(uid, "delete", "book", bid, b["title"], {"row": b, "children": {"log": lg, "quotes": qs}})      # jurnaldan tiklash mumkin
        for sql in ("DELETE FROM books WHERE id=?", "DELETE FROM book_log WHERE book_id=?", "DELETE FROM book_quotes WHERE book_id=?"):
            await K.db.execute(sql, bid)
        _sent[uid].get("books", {}).pop(f"{bid}|{b['created_at'] or ''}", None)
        n += 1
    return n


async def _take_dels(c, uid) -> int:
    """English botda o'chirilgan kitob va chiqilgan kurs shu yerda ham o'chadi."""
    try:
        r = await _post(c, {"uid": uid, "dels": 1})
    except RuntimeError as e:
        if "HTTP 400" in str(e):                  # English bot eski versiyada
            return 0
        raise
    dels, n = r.get("dels") or [], 0
    if not dels:
        return 0
    if not K._kurs:
        K.kurs_load()
    for z in dels:
        if z["t"] == "books":
            n += await _del_book(uid, z)
        elif z["t"] == "course" and z["course"] in K._kurs:
            for t in ("kurs_enroll", "kurs_prog", "kurs_words", "kurs_chat", "kurs_mist", "kurs_log", "kurs_mock", "kurs_coins"):
                await K.db.execute(f"DELETE FROM {t} WHERE user_id=? AND course=?", uid, z["course"])
            for t, (keys, _, _) in TABLES.items():
                if "course" in keys:              # shu jadvallar qaytadan solishtiriladi
                    _sent[uid].pop(t, None)
                    _vers.pop((uid, t), None)
                    _gone.pop((uid, t), None)
                    _full.discard((uid, t))
            n += 1
    await _post(c, {"uid": uid, "dels": 1, "ack": [z["id"] for z in dels]})
    return n


async def _pull(c, uid) -> int:
    """English botda qilingan ishlarni olib keladi."""
    if not K._kurs:
        K.kurs_load()
    skip, total, ver, bad = 0, 0, None, 0
    while skip is not None:
        r = await _post(c, {"uid": uid, "pull": 1, "courses": sorted(K._kurs), "ver": _pver.get(uid) if not skip else None, "skip": skip})
        if not r.get("ok"):
            return total
        ver = ver or r["ver"]
        for t, e in r["rows"]:
            try:
                if t == "books":
                    total += await _take_book(uid, e)
                elif t == "kvseen":
                    kk = f"kvseen:{uid}:{e['row'][0]}"
                    if not await K.kv_get(kk):
                        await K.kv_set(kk, str(e["row"][1]))
                        total += 1
                elif t in TABLES:
                    total += await _take_row(uid, t, e)
            except Exception as x:                # bitta buzuq yozuv qolganini to'xtatmasin
                bad += 1
                log.warning("pull %s: %s: %s", t, type(x).__name__, x)
        skip = r.get("next")
    _pver[uid] = ver
    _state["perr"] = f"{bad} yozuv olinmadi" if bad else None
    return total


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
            _state["got"] += await _take_dels(c, uid)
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
            if uid in _sent:
                try:
                    _state["got"] += await _pull(c, uid)
                except Exception as e:
                    _state["perr"] = f"{type(e).__name__}: {e}"[:200]
                    log.warning("English botdan olinmadi: %s", _state["perr"])
    _state.update(ok=time.time(), err=None, rows=_state["rows"] + total)
    return total


def reset():
    for d in (_sent, _vers, _absent, _gone, _full, _pver):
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
    await message.answer("🔗 English kurs botiga ulandi. Kurs, lug‘at va kitob natijalari endi ikki tomonga o‘zi ko‘chadi.\n" + "\n".join(lines) +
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
    await message.answer(f"🔗 English bot ulangan\nOxirgi muvaffaqiyatli tekshiruv: {ok}\nYuborilgan yozuvlar: {_state['rows']}\nEnglish botdan olingan: {_state['got']}" +
                         (f"\n⚠️ {K.esc(_state['perr'])}" if _state["perr"] else "") +
                         (f"\n⚠️ {K.esc(_state['err'])}" if _state["err"] else "") +
                         "".join(f"\n⏳ {K.esc(K.member_name(u))} English botga hali kirmagan" for u in K.COUPLE_IDS if u in _absent and u not in _sent))


def setup(module):
    global K
    K = module
    for name, fn in (("kurs_ulash", cmd_link), ("kurs_uzish", cmd_unlink), ("kurs_holat", cmd_state)):
        module.router.message.register(fn, Command(name), F.chat.type == ChatType.PRIVATE, F.func(_allowed))
    hs = module.router.message.handlers           # matn kutayotgan ishlovchilardan oldin tursin — kalit kitob nomi bo'lib yozilmasin
    hs[:] = hs[-3:] + hs[:-3]
