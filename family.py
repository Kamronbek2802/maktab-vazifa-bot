"""
Oilaviy reja boti — er-xotin uchun kundalik vazifalar, maqsadlar, xarid ro'yxati va eslatmalar.

Maktab boti bilan BITTA Render servisida ishlaydi, lekin hamma narsasi alohida:
  • o'z tokeni      — FAMILY_BOT_TOKEN
  • o'z bazasi      — FAMILY_DATABASE_URL (alohida Neon loyihasi); bo'lmasa — oila.db (SQLite)
  • o'z manzillari  — /oila (ilova), /oila/webhook, /fapi/... (API)
  • kirish          — FAMILY_IDS (er-xotin, teng huquqli) va FAMILY_MANAGER_IDS (Menejer — hammasini tahrirlaydi)
Maktab boti kodi va bazasiga tegmaydi. Bu yerda xato bo'lsa ham maktab boti ishlashda davom etadi.
"""
import asyncio
import hashlib
import html
import json
import logging
import os
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from aiohttp import web
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatType, ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, MenuButtonWebApp, Message,
                           WebAppInfo)
from aiogram.utils.web_app import safe_parse_webapp_init_data
from aiogram.webhook.aiohttp_server import SimpleRequestHandler

TOKEN = (os.getenv("FAMILY_BOT_TOKEN") or "").strip()
DATABASE_URL = (os.getenv("FAMILY_DATABASE_URL") or "").strip()
FAMILY_IDS = [int(x) for x in re.findall(r"\d+", os.getenv("FAMILY_IDS") or "")][:2]          # er-xotin
# Menejer alohida odam bo'lishi ham, er-xotindan biri bo'lishi ham mumkin (o'sha holda — a'zo + Menejer huquqlari)
MANAGER_IDS = list(dict.fromkeys(int(x) for x in re.findall(r"\d+", os.getenv("FAMILY_MANAGER_IDS") or "")))[:3]
ALL_IDS = list(dict.fromkeys(FAMILY_IDS + MANAGER_IDS))
QURAN_PAGES = 604
BASE_URL = (os.getenv("BASE_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
SQLITE_PATH = "oila.db"
TZ = ZoneInfo("Asia/Tashkent")
WEBAPP = Path(__file__).parent / "webapp" / "oila.html"
SECRET = hashlib.sha256(("oila:" + TOKEN).encode()).hexdigest()[:32]
WD = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"]
WD_SHORT = ["Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya"]
MONTHS = ["", "yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"]
MONTHS_T = ["", "Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"]
REPEATS = ("none", "daily", "weekdays", "days")
REMIND_WINDOW = 15            # vaqti o'tib ketgan eslatma shu daqiqagacha yuboriladi (server qayta yongan bo'lsa)
router = Router()
log = logging.getLogger("oila")

SCHEMA = """
CREATE TABLE IF NOT EXISTS members (user_id BIGINT PRIMARY KEY, name TEXT, emoji TEXT, morning TEXT, evening TEXT, remind_before INTEGER);
CREATE TABLE IF NOT EXISTS tasks (id {pk}, title TEXT NOT NULL, note TEXT, owner_id BIGINT, start_date TEXT NOT NULL, end_date TEXT,
  time TEXT, repeat TEXT NOT NULL DEFAULT 'none', days TEXT, created_by BIGINT, created_at TEXT);
CREATE TABLE IF NOT EXISTS done (task_id INTEGER NOT NULL, day TEXT NOT NULL, by_id BIGINT, at TEXT, PRIMARY KEY (task_id, day));
CREATE TABLE IF NOT EXISTS skips (task_id INTEGER NOT NULL, day TEXT NOT NULL, PRIMARY KEY (task_id, day));
CREATE TABLE IF NOT EXISTS goals (id {pk}, title TEXT NOT NULL, unit TEXT, target INTEGER NOT NULL, progress INTEGER NOT NULL DEFAULT 0,
  owner_id BIGINT, period TEXT NOT NULL, period_start TEXT NOT NULL, created_by BIGINT, created_at TEXT);
CREATE TABLE IF NOT EXISTS shop (id {pk}, title TEXT NOT NULL, added_by BIGINT, created_at TEXT, bought INTEGER NOT NULL DEFAULT 0,
  bought_by BIGINT, bought_at TEXT);
CREATE TABLE IF NOT EXISTS sent (key TEXT PRIMARY KEY, day TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS books (id {pk}, user_id BIGINT NOT NULL, title TEXT NOT NULL, author TEXT, pages INTEGER, current INTEGER NOT NULL DEFAULT 0,
  start_page INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL, started TEXT, due TEXT, finished TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS book_log (book_id INTEGER NOT NULL, day TEXT NOT NULL, page INTEGER NOT NULL, PRIMARY KEY (book_id, day));
CREATE TABLE IF NOT EXISTS norms (user_id BIGINT PRIMARY KEY, quran_pages INTEGER, qazo_per_day INTEGER, qazo_total INTEGER, quran_start INTEGER,
  set_by BIGINT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS spirit_log (user_id BIGINT NOT NULL, day TEXT NOT NULL, quran INTEGER NOT NULL DEFAULT 0, qazo INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (user_id, day));
"""


def esc(t) -> str:
    return html.escape(str(t or ""))


def now() -> datetime:
    return datetime.now(TZ)


def today() -> date:
    return now().date()


def d_iso(d) -> str:
    return d.isoformat() if isinstance(d, date) else str(d)


def d_parse(s) -> date:
    return datetime.strptime(str(s)[:10], "%Y-%m-%d").date()


def uz_day(d: date) -> str:
    return f"{d.day}-{MONTHS[d.month]}"


# ---------------------------- Baza ----------------------------
class FamDB:
    """Postgres (asyncpg) yoki SQLite. SQL'da '?' — Postgres uchun $1, $2 ga aylanadi."""

    def __init__(self):
        self.pg = self.lite = None

    async def connect(self, url: str = None):
        url = DATABASE_URL if url is None else url
        if url.startswith("postgres"):
            import asyncpg
            p = urlsplit(url)
            q = [(k, v) for k, v in parse_qsl(p.query) if k != "channel_binding"]
            clean = urlunsplit(("postgresql", p.netloc, p.path, urlencode(q), p.fragment))
            self.pg = await asyncpg.create_pool(clean, min_size=0, max_size=3, statement_cache_size=0,
                                                max_inactive_connection_lifetime=60)
            async with self.pg.acquire() as con:
                await con.execute(SCHEMA.format(pk="SERIAL PRIMARY KEY"))
        else:
            import aiosqlite
            self.lite = await aiosqlite.connect(SQLITE_PATH)
            self.lite.row_factory = aiosqlite.Row
            await self.lite.executescript(SCHEMA.format(pk="INTEGER PRIMARY KEY AUTOINCREMENT").replace("BIGINT", "INTEGER"))
            await self.lite.commit()

    async def close(self):
        if self.pg:
            await self.pg.close()
        if self.lite:
            await self.lite.close()
        self.pg = self.lite = None

    @staticmethod
    def _pg(sql):
        n = 0

        def r(_):
            nonlocal n
            n += 1
            return f"${n}"
        return re.sub(r"\?", r, sql)

    async def fetch(self, sql, *a):
        if self.pg:
            async with self.pg.acquire() as c:
                return [dict(r) for r in await c.fetch(self._pg(sql), *a)]
        cur = await self.lite.execute(sql, a)
        return [dict(r) for r in await cur.fetchall()]

    async def fetchrow(self, sql, *a):
        rows = await self.fetch(sql, *a)
        return rows[0] if rows else None

    async def execute(self, sql, *a):
        if self.pg:
            async with self.pg.acquire() as c:
                await c.execute(self._pg(sql), *a)
            return
        await self.lite.execute(sql, a)
        await self.lite.commit()

    async def insert(self, sql, *a) -> int:
        """INSERT ... RETURNING id"""
        if self.pg:
            return (await self.fetchrow(sql, *a))["id"]
        cur = await self.lite.execute(sql, a)
        row = await cur.fetchone()
        await self.lite.commit()
        return row["id"]


db = FamDB()

# Xotiradagi nusxa: eslatmalar uchun har daqiqa bazaga murojaat qilinmaydi — Neon bepul tarifda "uxlab" turadi
_members: dict = {}      # user_id -> dict
_tasks: dict = {}        # id -> dict
_skips: set = set()      # (task_id, day)
_sent: set = set()       # eslatma kalitlari


async def load_cache():
    _members.clear(); _tasks.clear(); _skips.clear()
    for r in await db.fetch("SELECT * FROM members"):
        _members[r["user_id"]] = r
    for uid in ALL_IDS:
        if uid not in _members:
            _members[uid] = {"user_id": uid, "name": None, "emoji": None, "morning": "07:00", "evening": "21:00", "remind_before": 0}
            await db.execute("INSERT INTO members(user_id, morning, evening, remind_before) VALUES(?, '07:00', '21:00', 0) "
                             "ON CONFLICT(user_id) DO NOTHING", uid)
    for r in await db.fetch("SELECT * FROM tasks"):
        _tasks[r["id"]] = r
    for r in await db.fetch("SELECT task_id, day FROM skips WHERE day >= ?", d_iso(today() - timedelta(days=62))):
        _skips.add((r["task_id"], r["day"]))
    t = d_iso(today())
    for r in await db.fetch("SELECT key FROM sent WHERE day >= ?", d_iso(today() - timedelta(days=1))):
        _sent.add(r["key"])
    await db.execute("DELETE FROM sent WHERE day < ?", d_iso(today() - timedelta(days=3)))
    log.info("Oila: %s a'zo, %s vazifa (%s)", len(_members), len(_tasks), t)


def member_name(uid) -> str:
    m = _members.get(uid) or {}
    return m.get("name") or "A’zo"


def spouse_of(uid):
    return next((x for x in FAMILY_IDS if x != uid), None) if uid in FAMILY_IDS else None


def is_manager(uid) -> bool:
    return uid in MANAGER_IDS


def can_edit_person(uid, person) -> bool:
    """O'z ma'lumotini — o'zi; Menejer — hammanikini."""
    return uid == person or is_manager(uid)


def can_set_norms(uid, person) -> bool:
    """Majburiy me'yorlarni Menejer belgilaydi; Menejer bo'lmasa — har kim o'zinikini."""
    return is_manager(uid) or (not MANAGER_IDS and uid == person)


def who_title(uid) -> str:
    return ("Menejer " if is_manager(uid) else "") + member_name(uid)


def others(uid, owner=None) -> list:
    """Xabar kimga boradi: vazifa egasi (yoki umumiy bo'lsa — er-xotin), o'zidan boshqa."""
    targets = [owner] if owner else FAMILY_IDS
    return [x for x in targets if x != uid]


# ---------------------------- Vazifa qachon bo'ladi ----------------------------
def occurs(t: dict, d: date) -> bool:
    iso = d_iso(d)
    if iso < t["start_date"] or (t["end_date"] and iso > t["end_date"]) or (t["id"], iso) in _skips:
        return False
    rep = t["repeat"]
    if rep == "none":
        return iso == t["start_date"]
    if rep == "daily":
        return True
    if rep == "weekdays":
        return d.weekday() < 5
    if rep == "days":
        return str(d.weekday()) in (t["days"] or "").split(",")
    return False


def tasks_on(d: date, uid=None) -> list:
    """Shu kungi vazifalar; uid berilsa — o'ziniki va umumiylar."""
    out = [t for t in _tasks.values() if occurs(t, d) and (uid is None or t["owner_id"] in (None, uid))]
    return sorted(out, key=lambda t: (t["time"] is None, t["time"] or "", t["id"]))


async def done_map(d_from: date, d_to: date) -> dict:
    return {(r["task_id"], r["day"]): r for r in await db.fetch(
        "SELECT task_id, day, by_id, at FROM done WHERE day BETWEEN ? AND ?", d_iso(d_from), d_iso(d_to))}


def repeat_label(t: dict) -> str:
    r = t["repeat"]
    if r == "daily":
        return "har kuni"
    if r == "weekdays":
        return "ish kunlari"
    if r == "days":
        return ", ".join(WD_SHORT[int(x)] for x in sorted((t["days"] or "").split(",")) if x.isdigit())
    return ""


def task_out(t: dict, dm: dict = None, d: date = None) -> dict:
    x = {"id": t["id"], "title": t["title"], "note": t["note"] or "", "owner": t["owner_id"], "time": t["time"],
         "repeat": t["repeat"], "days": [int(v) for v in (t["days"] or "").split(",") if v.isdigit()],
         "start": t["start_date"], "repeat_label": repeat_label(t)}
    if dm is not None and d is not None:
        r = dm.get((t["id"], d_iso(d)))
        x["done"] = {"by": r["by_id"], "at": r["at"]} if r else None
    return x


# ---------------------------- Mini-ilova API ----------------------------
class FamError(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.status = status


def api(fn):
    async def wrapper(request: web.Request):
        try:
            init = request.headers.get("X-Init-Data", "")
            try:
                data = safe_parse_webapp_init_data(TOKEN, init)
            except ValueError:
                raise FamError("Ilovani Telegram ichidan oching.", 401)
            if not data.user or time.time() - data.auth_date.timestamp() > 7 * 86400:
                raise FamError("Sessiya eskirgan. Ilovani yopib, qayta oching.", 401)
            if data.user.id not in ALL_IDS:
                raise FamError("Bu ilova faqat oila a’zolari uchun.", 403)
            request["uid"] = data.user.id
            m = _members.get(data.user.id)
            if m is not None and not m.get("name"):
                m["name"] = (data.user.first_name or "")[:40] or "A’zo"
                await db.execute("UPDATE members SET name=? WHERE user_id=?", m["name"], data.user.id)
            body = {}
            if request.method == "POST":
                try:
                    body = await request.json()
                except Exception:
                    body = {}
            return web.json_response(await fn(request, body))
        except FamError as e:
            return web.json_response({"error": str(e)}, status=e.status)
        except Exception:
            log.exception("Oila API xatosi: %s", request.path)
            return web.json_response({"error": "Serverda xatolik. Birozdan keyin qayta urinib ko‘ring."}, status=500)
    return wrapper


def _hhmm(v, what="Vaqt", empty_ok=True):
    if v in (None, ""):
        if empty_ok:
            return None
        raise FamError(f"{what}ni kiriting.")
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(v).strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise FamError(f"{what} noto‘g‘ri (masalan 07:30).")
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def _date(v, default=None) -> date:
    if not v:
        return default or today()
    try:
        return d_parse(v)
    except ValueError:
        raise FamError("Sana noto‘g‘ri.")


def _owner(uid, v):
    if v in ("both", None, ""):
        return None
    if v == "me":
        if uid not in FAMILY_IDS:
            raise FamError("Kimniki ekanini tanlang.")
        return uid
    if v == "spouse":
        s = spouse_of(uid)
        if not s:
            raise FamError("Turmush o‘rtog‘ingiz hali qo‘shilmagan (FAMILY_IDS).")
        return s
    try:
        v = int(v)
    except (TypeError, ValueError):
        raise FamError("Kimniki ekanini tanlang.")
    if v not in FAMILY_IDS:
        raise FamError("Kimniki ekanini tanlang.")
    return v


def _members_out():
    return [{"id": u, "name": member_name(u), "emoji": (_members.get(u) or {}).get("emoji") or ""} for u in FAMILY_IDS]


def _managers_out():
    return [{"id": u, "name": member_name(u)} for u in MANAGER_IDS]


@api
async def f_me(request, body):
    uid = request["uid"]
    m = _members.get(uid) or {}
    return {"me": {"id": uid, "name": member_name(uid), "emoji": m.get("emoji") or "", "morning": m.get("morning") or "07:00",
                   "evening": m.get("evening") or "21:00", "before": m.get("remind_before") or 0},
            "role": "manager" if is_manager(uid) else "member", "spouse": spouse_of(uid), "members": _members_out(),
            "managers": _managers_out(), "norms_by_manager": bool(MANAGER_IDS), "today": d_iso(today())}


@api
async def f_day(request, body):
    d = _date(request.query.get("d"))
    dm = await done_map(d, d)
    items = [task_out(t, dm, d) for t in tasks_on(d)]
    return {"day": d_iso(d), "label": f"{WD[d.weekday()]}, {uz_day(d)}", "items": items,
            "is_today": d == today(), "members": _members_out()}


@api
async def f_task(request, body):
    uid = request["uid"]
    if body.get("delete"):
        t = _tasks.get(int(body.get("id") or 0))
        if not t:
            raise FamError("Vazifa topilmadi.", 404)
        scope = body.get("scope") or "all"
        day = d_iso(_date(body.get("day")))
        if t["repeat"] != "none" and scope == "one":
            await db.execute("INSERT INTO skips(task_id, day) VALUES(?, ?) ON CONFLICT DO NOTHING", t["id"], day)
            _skips.add((t["id"], day))
        elif t["repeat"] != "none" and day > t["start_date"]:
            # takrorlanuvchi: o'tgan kunlar statistikada qoladi, shu kundan boshlab to'xtaydi
            end = d_iso(d_parse(day) - timedelta(days=1))
            await db.execute("UPDATE tasks SET end_date=? WHERE id=?", end, t["id"])
            t["end_date"] = end
        else:
            await db.execute("DELETE FROM tasks WHERE id=?", t["id"])
            await db.execute("DELETE FROM done WHERE task_id=?", t["id"])
            _tasks.pop(t["id"], None)
        return {"ok": True}
    title = " ".join(str(body.get("title") or "").split())[:200]
    if len(title) < 2:
        raise FamError("Vazifani yozing.")
    note = str(body.get("note") or "").strip()[:500]
    owner = _owner(uid, body.get("owner"))
    start = _date(body.get("date"))
    tm = _hhmm(body.get("time"))
    rep = body.get("repeat") if body.get("repeat") in REPEATS else "none"
    days = ",".join(str(int(x)) for x in sorted({int(x) for x in (body.get("days") or []) if str(x).isdigit() and 0 <= int(x) <= 6}))
    if rep == "days" and not days:
        raise FamError("Hafta kunlarini tanlang.")
    if body.get("id"):
        t = _tasks.get(int(body["id"]))
        if not t:
            raise FamError("Vazifa topilmadi.", 404)
        await db.execute("UPDATE tasks SET title=?, note=?, owner_id=?, start_date=?, time=?, repeat=?, days=? WHERE id=?",
                         title, note or None, owner, d_iso(start), tm, rep, days or None, t["id"])
        t.update({"title": title, "note": note or None, "owner_id": owner, "start_date": d_iso(start), "time": tm,
                  "repeat": rep, "days": days or None})
        return {"ok": True, "id": t["id"]}
    tid = await db.insert("INSERT INTO tasks(title, note, owner_id, start_date, time, repeat, days, created_by, created_at) "
                          "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id", title, note or None, owner, d_iso(start), tm, rep,
                          days or None, uid, now().strftime("%Y-%m-%d %H:%M"))
    _tasks[tid] = {"id": tid, "title": title, "note": note or None, "owner_id": owner, "start_date": d_iso(start), "end_date": None,
                   "time": tm, "repeat": rep, "days": days or None, "created_by": uid}
    if request.app.get("fam_bot"):
        when = (f"{uz_day(start)}" if rep == "none" else repeat_label(_tasks[tid])) + (f", {tm}" if tm else "")
        for other in others(uid, owner):
            whom = "sizga" if owner == other else "umumiy rejaga"
            await _notify(request.app["fam_bot"], other, f"📝 {esc(who_title(uid))} {whom} vazifa qo‘shdi:\n<b>{esc(title)}</b>\n<i>{esc(when)}</i>")
    return {"ok": True, "id": tid}


@api
async def f_done(request, body):
    uid = request["uid"]
    t = _tasks.get(int(body.get("task_id") or 0))
    if not t:
        raise FamError("Vazifa topilmadi.", 404)
    d = _date(body.get("day"))
    if d > today():
        raise FamError("Kelajakdagi vazifani hali belgilab bo‘lmaydi.")
    if body.get("done", True):
        await db.execute("INSERT INTO done(task_id, day, by_id, at) VALUES(?, ?, ?, ?) ON CONFLICT DO NOTHING",
                         t["id"], d_iso(d), uid, now().strftime("%Y-%m-%d %H:%M"))
    else:
        await db.execute("DELETE FROM done WHERE task_id=? AND day=?", t["id"], d_iso(d))
    return {"ok": True}


def period_bounds(period: str, offset: int = 0):
    t = today()
    if period == "month":
        y, m = t.year, t.month - offset
        while m < 1:
            m += 12; y -= 1
        start = date(y, m, 1)
        nxt = date(y + (m == 12), m % 12 + 1, 1)
        end = nxt - timedelta(days=1)
        return start, end, f"{MONTHS_T[m]} {y}"
    start = t - timedelta(days=t.weekday()) - timedelta(days=7 * offset)
    end = start + timedelta(days=6)
    return start, end, f"{uz_day(start)} – {uz_day(end)}"


@api
async def f_goals(request, body):
    period = request.query.get("period") if request.query.get("period") in ("week", "month") else "week"
    off = max(0, min(24, int(request.query.get("offset") or 0)))
    start, end, label = period_bounds(period, off)
    rows = await db.fetch("SELECT * FROM goals WHERE period=? AND period_start=? ORDER BY id", period, d_iso(start))
    return {"period": period, "offset": off, "label": label, "start": d_iso(start),
            "items": [{"id": r["id"], "title": r["title"], "unit": r["unit"] or "", "target": r["target"], "progress": r["progress"],
                       "owner": r["owner_id"], "pct": min(100, round(100 * r["progress"] / r["target"])) if r["target"] else 0}
                      for r in rows]}


@api
async def f_goal(request, body):
    uid = request["uid"]
    if body.get("id"):
        g = await db.fetchrow("SELECT * FROM goals WHERE id=?", int(body["id"]))
        if not g:
            raise FamError("Maqsad topilmadi.", 404)
        if body.get("delete"):
            await db.execute("DELETE FROM goals WHERE id=?", g["id"])
            return {"ok": True}
        if "delta" in body:
            p = max(0, min(100000, g["progress"] + int(body["delta"])))
            await db.execute("UPDATE goals SET progress=? WHERE id=?", p, g["id"])
            if p >= g["target"] > g["progress"] and request.app.get("fam_bot"):
                for other in dict.fromkeys(others(uid) + [m for m in MANAGER_IDS if m != uid]):
                    await _notify(request.app["fam_bot"], other, f"🎉 Maqsadga erishildi: <b>{esc(g['title'])}</b> ({esc(who_title(uid))} belgiladi)")
            return {"ok": True, "progress": p}
    title = " ".join(str(body.get("title") or "").split())[:150]
    if len(title) < 2:
        raise FamError("Maqsadni yozing.")
    try:
        target = int(body.get("target") or 0)
    except (TypeError, ValueError):
        target = 0
    if not 1 <= target <= 100000:
        raise FamError("Nechta/necha marta ekanini kiriting (1 dan katta).")
    unit = " ".join(str(body.get("unit") or "").split())[:30]
    owner = _owner(uid, body.get("owner"))
    if body.get("id"):
        await db.execute("UPDATE goals SET title=?, unit=?, target=?, owner_id=? WHERE id=?", title, unit or None, target, owner, int(body["id"]))
        return {"ok": True}
    period = body.get("period") if body.get("period") in ("week", "month") else "week"
    start, _e, _l = period_bounds(period, max(0, int(body.get("offset") or 0)))
    gid = await db.insert("INSERT INTO goals(title, unit, target, progress, owner_id, period, period_start, created_by, created_at) "
                          "VALUES(?, ?, ?, 0, ?, ?, ?, ?, ?) RETURNING id", title, unit or None, target, owner, period, d_iso(start),
                          uid, now().strftime("%Y-%m-%d %H:%M"))
    return {"ok": True, "id": gid}


@api
async def f_shop(request, body):
    rows = await db.fetch("SELECT * FROM shop ORDER BY bought, id DESC")
    return {"items": [{"id": r["id"], "title": r["title"], "by": r["added_by"], "bought": bool(r["bought"]),
                       "bought_by": r["bought_by"], "bought_at": r["bought_at"]} for r in rows if not r["bought"] or
                      (r["bought_at"] or "") >= d_iso(today() - timedelta(days=7))]}


@api
async def f_shop_save(request, body):
    uid = request["uid"]
    if body.get("clear_bought"):
        await db.execute("DELETE FROM shop WHERE bought=1")
        return {"ok": True}
    if body.get("id"):
        sid = int(body["id"])
        if body.get("delete"):
            await db.execute("DELETE FROM shop WHERE id=?", sid)
        else:
            b = 1 if body.get("bought") else 0
            await db.execute("UPDATE shop SET bought=?, bought_by=?, bought_at=? WHERE id=?", b, uid if b else None,
                             now().strftime("%Y-%m-%d %H:%M") if b else None, sid)
        return {"ok": True}
    have = {r["title"].lower() for r in await db.fetch("SELECT title FROM shop WHERE bought=0")}
    added = []
    for line in str(body.get("text") or "").splitlines()[:100]:
        t = " ".join(re.sub(r"^\s*(?:\d+[.)]|[-•*])\s*", "", line).split())[:100]
        if len(t) < 2 or t.lower() in have:
            continue
        have.add(t.lower())
        await db.execute("INSERT INTO shop(title, added_by, created_at) VALUES(?, ?, ?)", t, uid, now().strftime("%Y-%m-%d %H:%M"))
        added.append(t)
    if not added:
        raise FamError("Nima olish kerakligini yozing (har qatorda bittadan).")
    if request.app.get("fam_bot"):
        for other in others(uid):
            await _notify(request.app["fam_bot"], other, f"🛒 {esc(who_title(uid))} xarid ro‘yxatiga qo‘shdi: " + esc(", ".join(added[:10]))
                          + (f" va yana {len(added) - 10} ta" if len(added) > 10 else ""))
    return {"ok": True, "added": len(added)}


@api
async def f_stats(request, body):
    period = request.query.get("period") if request.query.get("period") in ("week", "month") else "week"
    start, end, label = period_bounds(period, max(0, int(request.query.get("offset") or 0)))
    last = min(end, today())
    dm = await done_map(start, last) if start <= last else {}
    people = {u: {"id": u, "name": member_name(u), "own": 0, "own_done": 0, "did": 0} for u in FAMILY_IDS}
    common = {"total": 0, "done": 0}
    days, missed = [], {}
    d = start
    while d <= last:
        occ = tasks_on(d)
        n_done = 0
        for t in occ:
            r = dm.get((t["id"], d_iso(d)))
            n_done += bool(r)
            if t["owner_id"] in people:
                people[t["owner_id"]]["own"] += 1
                people[t["owner_id"]]["own_done"] += bool(r)
            else:
                common["total"] += 1
                common["done"] += bool(r)
            if r and r["by_id"] in people:
                people[r["by_id"]]["did"] += 1
            if not r and d < today():
                missed[t["id"]] = missed.get(t["id"], 0) + 1
        days.append({"day": d_iso(d), "wd": WD_SHORT[d.weekday()], "label": f"{d.day}.{d.month:02d}", "total": len(occ), "done": n_done})
        d += timedelta(days=1)
    # ketma-ket kunlar: o'zining va umumiy vazifalari to'liq bajarilgan kunlar (bugun — tugagan bo'lsa)
    look = await done_map(today() - timedelta(days=120), today())
    for u, p in people.items():
        s, d = 0, today()
        for _ in range(120):
            occ = tasks_on(d, u)
            full = bool(occ) and all((t["id"], d_iso(d)) in look for t in occ)
            if d == today() and not full:
                d -= timedelta(days=1)
                continue
            if not occ:
                d -= timedelta(days=1)
                continue
            if not full:
                break
            s += 1
            d -= timedelta(days=1)
        p["streak"] = s
        p["rate"] = round(100 * p["own_done"] / p["own"]) if p["own"] else None
    # ruhiyat: Qur'on, qazo, kitob betlari
    nd = (last - start).days + 1 if start <= last else 0
    for u, p in people.items():
        n = await norms_of(u)
        lg = await db.fetch("SELECT quran, qazo FROM spirit_log WHERE user_id=? AND day BETWEEN ? AND ?", u, d_iso(start), d_iso(last))
        pages = 0
        for b in await db.fetch("SELECT id, start_page FROM books WHERE user_id=?", u):
            logs = await db.fetch("SELECT day, page FROM book_log WHERE book_id=? ORDER BY day", b["id"])
            before = [x["page"] for x in logs if x["day"] < d_iso(start)]
            inside = [x["page"] for x in logs if d_iso(start) <= x["day"] <= d_iso(last)]
            if inside:
                pages += max(0, max(inside) - (before[-1] if before else (b["start_page"] or 0)))
        fin = (await db.fetchrow("SELECT COUNT(*) AS n FROM books WHERE user_id=? AND finished BETWEEN ? AND ?", u, d_iso(start), d_iso(last)))["n"]
        q, z = sum(x["quran"] for x in lg), sum(x["qazo"] for x in lg)
        p["spirit"] = {"quran": q, "quran_need": n["quran_pages"] * nd, "qazo": z, "qazo_need": n["qazo_per_day"] * nd,
                       "quran_days": sum(1 for x in lg if n["quran_pages"] and x["quran"] >= n["quran_pages"]),
                       "qazo_days": sum(1 for x in lg if n["qazo_per_day"] and x["qazo"] >= n["qazo_per_day"]),
                       "days": nd, "book_pages": pages, "books_done": fin}
    tot = sum(x["total"] for x in days)
    dn = sum(x["done"] for x in days)
    g = await db.fetch("SELECT target, progress FROM goals WHERE period=? AND period_start=?", period, d_iso(start))
    return {"period": period, "label": label, "days": days, "people": list(people.values()),
            "common": {**common, "rate": round(100 * common["done"] / common["total"]) if common["total"] else None},
            "total": tot, "done": dn, "rate": round(100 * dn / tot) if tot else None,
            "missed": [{"title": _tasks[k]["title"], "n": v} for k, v in sorted(missed.items(), key=lambda x: -x[1])[:5] if k in _tasks],
            "goals": {"total": len(g), "reached": sum(1 for x in g if x["progress"] >= x["target"])}}


@api
async def f_settings(request, body):
    uid = request["uid"]
    m = _members[uid]
    name = " ".join(str(body.get("name") or "").split())[:40] or m.get("name") or "A’zo"
    emoji = str(body.get("emoji") or "")[:4]
    morning = _hhmm(body.get("morning"), "Ertalabki vaqt", empty_ok=False)
    evening = _hhmm(body.get("evening"), "Kechki vaqt", empty_ok=False)
    before = int(body.get("before") or 0)
    if before not in (0, 5, 10, 15, 30, 60):
        before = 0
    await db.execute("UPDATE members SET name=?, emoji=?, morning=?, evening=?, remind_before=? WHERE user_id=?",
                     name, emoji, morning, evening, before, uid)
    m.update({"name": name, "emoji": emoji, "morning": morning, "evening": evening, "remind_before": before})
    return {"ok": True}


async def page(request):
    return web.FileResponse(WEBAPP, headers={"Cache-Control": "no-cache"})



# ---------------------------- Ruhiyat: kitoblar, Qur'on, qazo ----------------------------
def _person(uid, v) -> int:
    """So'rovdagi odam: berilmasa — o'zi (Menejer uchun — er-xotindan birinchisi)."""
    if v in (None, "", "me"):
        if uid in FAMILY_IDS:
            return uid
        if not FAMILY_IDS:
            raise FamError("FAMILY_IDS kiritilmagan.")
        return FAMILY_IDS[0]
    try:
        v = int(v)
    except (TypeError, ValueError):
        raise FamError("Kim ekanini tanlang.")
    if v not in FAMILY_IDS:
        raise FamError("Kim ekanini tanlang.")
    return v


def _pint(v, what, lo=0, hi=100000, empty=None):
    if v in (None, ""):
        return empty
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise FamError(f"{what}: raqam kiriting.")
    if not lo <= n <= hi:
        raise FamError(f"{what}: {lo} dan {hi} gacha bo‘lsin.")
    return n


async def norms_of(person) -> dict:
    r = await db.fetchrow("SELECT * FROM norms WHERE user_id=?", person) or {}
    return {"quran_pages": r.get("quran_pages") or 0, "qazo_per_day": r.get("qazo_per_day") or 0,
            "qazo_total": r.get("qazo_total") or 0, "quran_start": r.get("quran_start") or 1}


async def spirit_day(person, d: date) -> dict:
    r = await db.fetchrow("SELECT quran, qazo FROM spirit_log WHERE user_id=? AND day=?", person, d_iso(d)) or {}
    return {"quran": r.get("quran") or 0, "qazo": r.get("qazo") or 0}


def _book_calc(b: dict, base_today: int) -> dict:
    """O'qilayotgan kitob: qolgan bet, muddatgacha kuniga kerakli bet, haqiqiy sur'at, taxminiy tugash."""
    t = today()
    pages, cur = b["pages"] or 0, b["current"] or 0
    left = max(0, pages - cur) if pages else None
    out = {"left": left, "today_read": max(0, cur - base_today), "need_per_day": None, "days_left": None, "overdue": False,
           "pace": None, "eta": None, "state": None, "pct": round(100 * cur / pages) if pages else None}
    if b["due"] and left is not None:
        due = d_parse(b["due"])
        days_left = (due - t).days + 1
        out["days_left"] = days_left
        if days_left <= 0:
            out["overdue"] = left > 0
        else:
            out["need_per_day"] = -(-left // days_left)
    if b["started"]:
        spent = max(1, (t - d_parse(b["started"])).days + 1)
        read = cur - (b["start_page"] or 0)
        if read > 0:
            out["pace"] = round(read / spent, 1)
            if left:
                out["eta"] = d_iso(t + timedelta(days=int(-(-left // max(0.1, read / spent))) - 1))
        if b["due"] and pages:
            due = d_parse(b["due"])
            total_days = max(1, (due - d_parse(b["started"])).days + 1)
            plan = (b["start_page"] or 0) + (pages - (b["start_page"] or 0)) * min(spent, total_days) / total_days
            out["state"] = "ahead" if cur >= plan + 1 else ("behind" if cur < plan - 1 else "ontrack")
    return out


async def books_of(person) -> dict:
    rows = await db.fetch("SELECT * FROM books WHERE user_id=? ORDER BY id", person)
    t = d_iso(today())
    base = {}
    if rows:
        for r in await db.fetch("SELECT book_id, page FROM book_log WHERE book_id IN (SELECT id FROM books WHERE user_id=?) AND day < ? "
                                "ORDER BY day", person, t):
            base[r["book_id"]] = r["page"]
    out = {"reading": [], "want": [], "done": []}
    for b in rows:
        x = {k: b[k] for k in ("id", "title", "author", "pages", "current", "status", "started", "due", "finished")}
        x["author"] = x["author"] or ""
        if b["status"] == "reading":
            x.update(_book_calc(b, base.get(b["id"], b["start_page"] or 0)))
        out[b["status"] if b["status"] in out else "want"].append(x)
    out["done"].sort(key=lambda x: x["finished"] or "", reverse=True)
    return out


async def quran_state(person, n: dict) -> dict:
    total = (await db.fetchrow("SELECT COALESCE(SUM(quran), 0) AS s FROM spirit_log WHERE user_id=?", person))["s"] or 0
    start = n["quran_start"] or 1
    pos0 = start - 1 + total
    return {"pos": pos0 % QURAN_PAGES + 1, "xatm": pos0 // QURAN_PAGES, "total": total}


async def qazo_state(person, n: dict) -> dict:
    done = (await db.fetchrow("SELECT COALESCE(SUM(qazo), 0) AS s FROM spirit_log WHERE user_id=?", person))["s"] or 0
    left = max(0, n["qazo_total"] - done) if n["qazo_total"] else None
    eta = d_iso(today() + timedelta(days=-(-left // n["qazo_per_day"]) - 1)) if left and n["qazo_per_day"] else None
    return {"done_total": done, "left": left, "eta": eta}


@api
async def f_spirit(request, body):
    uid = request["uid"]
    person = _person(uid, request.query.get("user"))
    n = await norms_of(person)
    t = today()
    week = []
    rows = {r["day"]: r for r in await db.fetch("SELECT day, quran, qazo FROM spirit_log WHERE user_id=? AND day >= ?",
                                                person, d_iso(t - timedelta(days=6)))}
    for i in range(6, -1, -1):
        d = t - timedelta(days=i)
        r = rows.get(d_iso(d)) or {}
        week.append({"day": d_iso(d), "wd": WD_SHORT[d.weekday()], "quran": r.get("quran") or 0, "qazo": r.get("qazo") or 0})
    return {"user": person, "name": member_name(person), "norms": n, "today": await spirit_day(person, t),
            "quran": await quran_state(person, n), "qazo": await qazo_state(person, n), "books": await books_of(person),
            "week": week, "can_edit": can_edit_person(uid, person), "can_norms": can_set_norms(uid, person)}


@api
async def f_spirit_log(request, body):
    uid = request["uid"]
    person = _person(uid, body.get("user"))
    if not can_edit_person(uid, person):
        raise FamError("Faqat o‘zingiznikini belgilaysiz.", 403)
    kind = body.get("kind")
    if kind not in ("quran", "qazo"):
        raise FamError("Nimani belgilashni tanlang.")
    d = _date(body.get("day"))
    if d > today():
        raise FamError("Kelajakdagi kunni belgilab bo‘lmaydi.")
    cur = (await spirit_day(person, d))[kind]
    if "value" in body:
        val = _pint(body.get("value"), "Soni", 0, 2000, 0)
    else:
        val = max(0, min(2000, cur + _pint(body.get("delta"), "Soni", -2000, 2000, 0)))
    await db.execute(f"INSERT INTO spirit_log(user_id, day, {kind}) VALUES(?, ?, ?) "
                     f"ON CONFLICT(user_id, day) DO UPDATE SET {kind}=excluded.{kind}", person, d_iso(d), val)
    return {"ok": True, "value": val}


@api
async def f_norms(request, body):
    uid = request["uid"]
    person = _person(uid, body.get("user"))
    if not can_set_norms(uid, person):
        raise FamError("Majburiy me’yorlarni Menejer belgilaydi.", 403)
    q = _pint(body.get("quran_pages"), "Qur’on, kuniga bet", 0, 604, 0)
    z = _pint(body.get("qazo_per_day"), "Qazo, kuniga", 0, 100, 0)
    total = _pint(body.get("qazo_total"), "Qazo, jami", 0, 200000, 0)
    start = _pint(body.get("quran_start"), "Qur’on, qaysi betdan", 1, QURAN_PAGES, 1)
    await db.execute("INSERT INTO norms(user_id, quran_pages, qazo_per_day, qazo_total, quran_start, set_by, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?) "
                     "ON CONFLICT(user_id) DO UPDATE SET quran_pages=excluded.quran_pages, qazo_per_day=excluded.qazo_per_day, "
                     "qazo_total=excluded.qazo_total, quran_start=excluded.quran_start, set_by=excluded.set_by, updated_at=excluded.updated_at",
                     person, q, z, total, start, uid, now().strftime("%Y-%m-%d %H:%M"))
    if person != uid and request.app.get("fam_bot"):
        parts = [f"📖 Qur’on — kuniga {q} bet" if q else "", f"🕋 Qazo namoz — kuniga {z} ta" if z else ""]
        txt = ", ".join(x for x in parts if x) or "me’yorlar olib tashlandi"
        await _notify(request.app["fam_bot"], person, f"🌿 {esc(who_title(uid))} ruhiyat me’yorlarini belgiladi: {esc(txt)}")
    return {"ok": True}


async def _book_row(uid, bid):
    b = await db.fetchrow("SELECT * FROM books WHERE id=?", int(bid))
    if not b:
        raise FamError("Kitob topilmadi.", 404)
    if not can_edit_person(uid, b["user_id"]):
        raise FamError("Faqat o‘z kitoblaringizni o‘zgartirasiz.", 403)
    return b


async def _log_page(bid, page):
    await db.execute("INSERT INTO book_log(book_id, day, page) VALUES(?, ?, ?) ON CONFLICT(book_id, day) DO UPDATE SET page=excluded.page",
                     bid, d_iso(today()), page)


@api
async def f_book(request, body):
    """{user, title, author, pages, status: reading|want, current, due} — yangi; {id, page} — qaysi betga yetdi;
    {id, start, due, pages} — o'qishni boshlash; {id, finish}; {id, delete}; {id, title, author, pages, due} — tahrir."""
    uid = request["uid"]
    t = d_iso(today())
    if body.get("id"):
        b = await _book_row(uid, body["id"])
        if body.get("delete"):
            await db.execute("DELETE FROM books WHERE id=?", b["id"])
            await db.execute("DELETE FROM book_log WHERE book_id=?", b["id"])
            return {"ok": True}
        if "page" in body:
            page = _pint(body.get("page"), "Bet", 0, 20000, 0)
            if b["pages"] and page > b["pages"]:
                page = b["pages"]
            done = bool(b["pages"]) and page >= b["pages"]
            await db.execute("UPDATE books SET current=?, status=?, finished=? WHERE id=?", page, "done" if done else b["status"],
                             t if done else b["finished"], b["id"])
            await _log_page(b["id"], page)
            if done and request.app.get("fam_bot"):
                for other in [x for x in ALL_IDS if x != uid]:
                    await _notify(request.app["fam_bot"], other, f"📗 {esc(member_name(b['user_id']))} «{esc(b['title'])}» kitobini o‘qib tugatdi!")
            return {"ok": True, "done": done}
        if body.get("finish"):
            await db.execute("UPDATE books SET status='done', finished=?, current=COALESCE(pages, current) WHERE id=?", t, b["id"])
            if b["pages"]:
                await _log_page(b["id"], b["pages"])
            return {"ok": True}
        if body.get("start"):
            pages = _pint(body.get("pages"), "Kitob necha bet", 1, 20000, b["pages"])
            due = d_iso(_date(body["due"])) if body.get("due") else None
            if due and due < t:
                raise FamError("Tugatish sanasi bugundan oldin bo‘lmasin.")
            await db.execute("UPDATE books SET status='reading', started=?, due=?, pages=?, current=0, start_page=0 WHERE id=?", t, due, pages, b["id"])
            return {"ok": True}
        title = " ".join(str(body.get("title") or "").split())[:150]
        if len(title) < 2:
            raise FamError("Kitob nomini yozing.")
        author = " ".join(str(body.get("author") or "").split())[:100]
        pages = _pint(body.get("pages"), "Kitob necha bet", 1, 20000, None)
        due = d_iso(_date(body["due"])) if body.get("due") else None
        await db.execute("UPDATE books SET title=?, author=?, pages=?, due=? WHERE id=?", title, author or None, pages, due, b["id"])
        return {"ok": True}
    person = _person(uid, body.get("user"))
    if not can_edit_person(uid, person):
        raise FamError("Faqat o‘zingizga kitob qo‘shasiz.", 403)
    title = " ".join(str(body.get("title") or "").split())[:150]
    if len(title) < 2:
        raise FamError("Kitob nomini yozing.")
    author = " ".join(str(body.get("author") or "").split())[:100]
    status = body.get("status") if body.get("status") in ("reading", "want", "done") else "reading"
    pages = _pint(body.get("pages"), "Kitob necha bet", 1, 20000, None)
    if status == "reading" and not pages:
        raise FamError("Kitob necha betligini yozing — kuniga qancha o‘qish kerakligi shundan hisoblanadi.")
    cur = _pint(body.get("current"), "Hozirgi bet", 0, 20000, 0) if status == "reading" else 0
    if pages and cur > pages:
        raise FamError("Hozirgi bet kitob betidan ko‘p bo‘lmasin.")
    due = d_iso(_date(body["due"])) if body.get("due") and status == "reading" else None
    if due and due < t:
        raise FamError("Tugatish sanasi bugundan oldin bo‘lmasin.")
    bid = await db.insert("INSERT INTO books(user_id, title, author, pages, current, start_page, status, started, due, finished, created_at) "
                          "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id", person, title, author or None, pages, cur, cur, status,
                          t if status == "reading" else None, due, t if status == "done" else None, now().strftime("%Y-%m-%d %H:%M"))
    if status == "reading":
        await _log_page(bid, cur)
    return {"ok": True, "id": bid}


async def spirit_lines(person, d: date, evening=False) -> list:
    """Ertalabki/kechki xabarga ruhiyat qatorlari."""
    n = await norms_of(person)
    day = await spirit_day(person, d)
    out = []
    if n["quran_pages"]:
        out.append(f"📖 Qur’on: {day['quran']}/{n['quran_pages']} bet" + (" ✅" if day["quran"] >= n["quran_pages"] else (" ❗" if evening else ""))
                   if evening else f"📖 Qur’on: {n['quran_pages']} bet")
    if n["qazo_per_day"]:
        out.append(f"🕋 Qazo namoz: {day['qazo']}/{n['qazo_per_day']} ta" + (" ✅" if day["qazo"] >= n["qazo_per_day"] else " ❗")
                   if evening else f"🕋 Qazo namoz: {n['qazo_per_day']} ta")
    for b in (await books_of(person))["reading"][:3]:
        need = b.get("need_per_day")
        if evening:
            out.append(f"📚 «{esc(b['title'])}»: bugun {b['today_read']} bet" + (f" (kerak: {need})" if need else ""))
        elif need:
            out.append(f"📚 «{esc(b['title'])}»: {need} bet")
    return out


# ---------------------------- Bot ----------------------------
def app_kb(extra=None):
    rows = [extra] if extra else []
    if BASE_URL:
        rows.append([InlineKeyboardButton(text="📱 Ilovani ochish", web_app=WebAppInfo(url=f"{BASE_URL}/oila"))])
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


async def _notify(bot: Bot, uid: int, text: str, kb=None):
    try:
        await bot.send_message(uid, text, reply_markup=kb)
    except Exception as e:
        log.info("Oila: %s ga yuborib bo‘lmadi: %s", uid, e)


@router.message(Command("myid"))
async def cmd_myid(message: Message):
    await message.answer(f"Telegram ID: <code>{message.from_user.id}</code>")


@router.message(CommandStart(), F.chat.type == ChatType.PRIVATE)
async def cmd_start(message: Message):
    uid = message.from_user.id
    if uid not in ALL_IDS:
        await message.answer(f"Bu bot faqat oila a’zolari uchun.\nTelegram ID'ingiz: <code>{uid}</code>")
        return
    if is_manager(uid) and uid not in FAMILY_IDS:
        await message.answer("🏡 <b>Oilaviy reja — Menejer</b>\n\nIkkalasining vazifalari, maqsadlari, ruhiyati va xarid ro‘yxatini "
                             "ko‘rasiz va tahrirlaysiz. Kechqurun oila kuni yakuni keladi.", reply_markup=app_kb())
        return
    await message.answer("🏡 <b>Oilaviy reja</b>" + (" — siz Menejersiz" if is_manager(uid) else "") +
                         "\n\nKundalik vazifalar, ruhiyat (kitob, Qur’on, qazo), maqsadlar va xarid ro‘yxati shu yerda. "
                         "Ertalab bugungi reja, vazifa vaqtida eslatma va kechqurun kun yakuni keladi."
                         + ("\nMenejer sifatida turmush o‘rtog‘ingizning ma’lumotlarini ham tahrirlaysiz va ruhiyat me’yorlarini belgilaysiz."
                            if is_manager(uid) else ""), reply_markup=app_kb())


@router.message(Command("bugun"), F.chat.type == ChatType.PRIVATE)
async def cmd_today(message: Message):
    uid = message.from_user.id
    if uid not in FAMILY_IDS:
        return
    await message.answer(await morning_text(uid, today(), greet=False), reply_markup=app_kb())


@router.callback_query(F.data.startswith("fd:"))
async def cb_done(call: CallbackQuery):
    uid = call.from_user.id
    if uid not in ALL_IDS:
        await call.answer()
        return
    _p, tid, day = call.data.split(":", 2)
    t = _tasks.get(int(tid))
    if not t:
        await call.answer("Vazifa o‘chirilgan", show_alert=True)
        return
    await db.execute("INSERT INTO done(task_id, day, by_id, at) VALUES(?, ?, ?, ?) ON CONFLICT DO NOTHING",
                     t["id"], day, uid, now().strftime("%Y-%m-%d %H:%M"))
    await call.answer("✅ Bajarildi")
    try:
        await call.message.edit_text(call.message.html_text + f"\n\n✅ <b>Bajarildi</b> — {esc(member_name(uid))}", reply_markup=app_kb())
    except Exception:
        pass


def _line(t: dict, uid, done: bool = False) -> str:
    who = "" if t["owner_id"] == uid else (" · umumiy" if t["owner_id"] is None else f" · {esc(member_name(t['owner_id']))}")
    return f"{'✅' if done else ('🕗 ' + t['time'] if t['time'] else '▫️')} {esc(t['title'])}{who}"


async def morning_text(uid, d: date, greet=True) -> str:
    occ = tasks_on(d, uid)
    dm = await done_map(d, d)
    head = f"☀️ <b>Xayrli tong, {esc(member_name(uid))}!</b>\n" if greet else ""
    sp = await spirit_lines(uid, d)
    sp_txt = ("\n\n🌿 <b>Ruhiyat</b>\n" + "\n".join(sp)) if sp else ""
    if not occ:
        return head + f"Bugun ({WD[d.weekday()].lower()}, {uz_day(d)}) rejada vazifa yo‘q." + sp_txt
    lines = "\n".join(_line(t, uid, (t["id"], d_iso(d)) in dm) for t in occ)
    return head + f"Bugungi reja — {WD[d.weekday()].lower()}, {uz_day(d)}:\n\n{lines}{sp_txt}\n\nJami: {len(occ)} ta vazifa. Omad!"


async def evening_text(uid, d: date):
    occ = tasks_on(d, uid)
    sp = await spirit_lines(uid, d, evening=True)
    if not occ and not sp:
        return None
    if not occ:
        return f"🌙 <b>Kun yakuni, {esc(member_name(uid))}</b>\n\n🌿 <b>Ruhiyat</b>\n" + "\n".join(sp)
    dm = await done_map(d, d)
    done = [t for t in occ if (t["id"], d_iso(d)) in dm]
    left = [t for t in occ if (t["id"], d_iso(d)) not in dm]
    tm = tasks_on(d + timedelta(days=1), uid)
    txt = f"🌙 <b>Kun yakuni, {esc(member_name(uid))}</b>\n\n✅ Bajarildi: {len(done)}/{len(occ)}"
    if left:
        txt += "\n\nQolganlar:\n" + "\n".join(f"▫️ {esc(t['title'])}" for t in left)
    else:
        txt += " — barakalla, hammasi bajarildi! 🎉"
    if sp:
        txt += "\n\n🌿 <b>Ruhiyat</b>\n" + "\n".join(sp)
    txt += f"\n\nErtaga: {len(tm)} ta vazifa." if tm else "\n\nErtaga hali vazifa yo‘q."
    return txt


async def manager_text(d: date):
    """Menejerga: oila kuni yakuni — har birining vazifalari va ruhiyati."""
    dm = await done_map(d, d)
    parts = []
    for u in FAMILY_IDS:
        occ = tasks_on(d, u)
        done = sum(1 for t in occ if (t["id"], d_iso(d)) in dm)
        sp = await spirit_lines(u, d, evening=True)
        parts.append(f"<b>{esc(member_name(u))}</b>: vazifalar {done}/{len(occ)}" + ("\n" + "\n".join(sp) if sp else ""))
    return f"🏡 <b>Oila kuni yakuni — {uz_day(d)}</b>\n\n" + "\n\n".join(parts)


async def _mark(key: str):
    _sent.add(key)
    await db.execute("INSERT INTO sent(key, day) VALUES(?, ?) ON CONFLICT DO NOTHING", key, d_iso(today()))


async def tick(bot: Bot):
    n = now()
    d = n.date()
    iso = d_iso(d)
    hm = n.strftime("%H:%M")
    for uid in MANAGER_IDS:
        ev = (_members.get(uid) or {}).get("evening") or "21:30"
        k = f"f:{uid}:{iso}"
        if uid in FAMILY_IDS:
            ev = _plus(ev, 1)           # o'zining kun yakunidan keyin
        if FAMILY_IDS and k not in _sent and ev <= hm < _plus(ev, 180):
            await _mark(k)
            await _notify(bot, uid, await manager_text(d), app_kb())
    for uid in FAMILY_IDS:
        m = _members.get(uid) or {}
        mo, ev = m.get("morning") or "07:00", m.get("evening") or "21:00"
        k = f"m:{uid}:{iso}"
        if k not in _sent and mo <= hm < _plus(mo, 180):
            await _mark(k)
            await _notify(bot, uid, await morning_text(uid, d), app_kb())
        k = f"e:{uid}:{iso}"
        if k not in _sent and ev <= hm < _plus(ev, 180):
            await _mark(k)
            txt = await evening_text(uid, d)
            if txt:
                await _notify(bot, uid, txt, app_kb())
    # vazifa vaqtida eslatma
    due = []
    for t in tasks_on(d):
        if not t["time"]:
            continue
        for uid in ([t["owner_id"]] if t["owner_id"] else FAMILY_IDS):
            before = (_members.get(uid) or {}).get("remind_before") or 0
            at = _plus(t["time"], -before)
            k = f"t:{t['id']}:{uid}:{iso}"
            if k not in _sent and at <= hm < _plus(at, REMIND_WINDOW):
                due.append((t, uid, k, before))
    if due:
        dm = await done_map(d, d)
        for t, uid, k, before in due:
            await _mark(k)
            if (t["id"], iso) in dm:
                continue
            soon = f" ({before} daqiqadan keyin)" if before else ""
            txt = f"⏰ <b>{t['time']}{soon}</b> — {esc(t['title'])}" + (f"\n<i>{esc(t['note'])}</i>" if t["note"] else "")
            if t["owner_id"] is None:
                txt += "\n👥 umumiy vazifa"
            await _notify(bot, uid, txt, app_kb([InlineKeyboardButton(text="✅ Bajarildi", callback_data=f"fd:{t['id']}:{iso}")]))


def _plus(hm: str, minutes: int) -> str:
    h, m = map(int, hm.split(":"))
    v = max(0, min(23 * 60 + 59, h * 60 + m + minutes))
    return f"{v // 60:02d}:{v % 60:02d}"


async def loop(bot: Bot):
    while True:
        try:
            await tick(bot)
        except Exception:
            log.exception("Oila eslatmalarida xato")
        await asyncio.sleep(30)


# ---------------------------- Maktab boti servisiga ulash ----------------------------
def add_routes(app: web.Application, bot):
    app["fam_bot"] = bot
    app.router.add_get("/oila", page)
    for path, fn in (("me", f_me), ("day", f_day), ("goals", f_goals), ("shop", f_shop), ("stats", f_stats), ("spirit", f_spirit)):
        app.router.add_get(f"/fapi/{path}", fn)
    for path, fn in (("task", f_task), ("done", f_done), ("goal", f_goal), ("shop", f_shop_save), ("settings", f_settings),
                     ("spirit/log", f_spirit_log), ("norms", f_norms), ("book", f_book)):
        app.router.add_post(f"/fapi/{path}", fn)


def attach(app: web.Application):
    """bot.py dagi main() chaqiradi. FAMILY_BOT_TOKEN bo'lmasa — hech narsa qilmaydi."""
    if not TOKEN:
        return None
    bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)
    add_routes(app, bot)
    if BASE_URL:
        SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=SECRET).register(app, path="/oila/webhook")

    async def on_start(_app):
        try:
            await db.connect()
            await load_cache()
            asyncio.create_task(loop(bot))
            if BASE_URL:
                await bot.set_webhook(f"{BASE_URL}/oila/webhook", secret_token=SECRET,
                                      allowed_updates=["message", "callback_query"])
                await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Reja", web_app=WebAppInfo(url=f"{BASE_URL}/oila")))
            else:
                asyncio.create_task(dp.start_polling(bot, handle_signals=False))
            log.info("Oilaviy bot ishga tushdi (%s a'zo)", len(FAMILY_IDS))
            if BASE_URL and not DATABASE_URL.startswith("postgres"):
                for uid in FAMILY_IDS:
                    await _notify(bot, uid, "⚠️ FAMILY_DATABASE_URL kiritilmagan: rejalar vaqtinchalik faylda turibdi va server "
                                            "qayta ishga tushganda o‘chib ketadi. Render → Environment bo‘limiga Neon manzilini qo‘shing.")
        except Exception:
            log.exception("Oilaviy botni ishga tushirib bo'lmadi — maktab boti ishlashda davom etadi")

    async def on_stop(_app):
        try:
            await db.close()
            await bot.session.close()
        except Exception:
            pass
    app.on_startup.append(on_start)
    app.on_cleanup.append(on_stop)
    return bot
