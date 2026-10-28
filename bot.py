"""
Kunlik vazifalar boti + Telegram Mini App (maktab guruhi uchun)

  • Ota-ona: guruhdagi tugma orqali botga kiradi, "Ochish" tugmasi bilan ilovani ochadi,
    vazifalarni belgilaydi, kitob betini yozadi, "Guruhga yuborish" ni bosadi.
  • O'qituvchi (guruh admini): ilovadagi "Sinf" bo'limida bugungi va oylik natijalarni ko'radi.
  • Ota-ona faqat bugungi kunni, soat DEADLINE_HOUR (20:00) gacha belgilaydi.
  • Admin ilovada istalgan bolaning o'tgan kunlarini tuzata oladi.
  • Har kuni REMIND_HOUR (10:00) da ota-onalarga eslatma, DEADLINE_HOUR (20:00) da guruhga kunlik natijalar.
  • Guruh buyruqlari: /ulash, /hisobot, /oylik, /oylik 9
  • Har oyning 1-kuni 09:00 da o'tgan oy hisoboti guruhga avtomatik yuboriladi.

Ishga tushirish:
  • Serverda (Render): BASE_URL yoki RENDER_EXTERNAL_URL bo'lsa — webhook rejimi.
  • Kompyuterda: BASE_URL bo'lmasa — polling rejimi; ilova http://localhost:8080/app da namuna sifatida ochiladi.
  • DATABASE_URL (postgres://...) bo'lsa — Postgres, bo'lmasa — vazifalar.db (SQLite).
"""

import asyncio
import calendar
import hashlib
import html
import json
import logging
import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from aiohttp import web
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatType, ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.filters import JOIN_TRANSITION, ChatMemberUpdatedFilter, Command, CommandObject, CommandStart
from aiogram.types import (
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonWebApp,
    Message,
    WebAppInfo,
)
from aiogram.utils.deep_linking import create_start_link
from aiogram.utils.web_app import safe_parse_webapp_init_data
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from dotenv import load_dotenv

# ============================================================
#  SOZLAMALAR — vazifalar ro'yxatini shu yerda o'zgartiring
# ============================================================
TASKS = [
    "Erta uyg‘onish (quyoshdan oldin uyg‘onish)",
    "Badantarbiya / Yugurish",
    "Xonasini tartiblash",
    "Ota-onadan duosini olish, yaxshi ko‘rishini aytib, qo‘llaridan o‘pib ko‘ziga surish",
    "Kitob o‘qish",
    "Ota-onaga yaxshilik qilish",
    "Ehson qilish (2 000 so‘m)",
]
WAKE_TASK_INDEX = 0          # Uyg'onish vaqti yoziladigan vazifa (0 = 1-vazifa). Kerak bo'lmasa: None
BOOK_TASK_INDEX = 4          # Kitob betlari yoziladigan vazifa (4 = 5-vazifa). Kerak bo'lmasa: None
MONTHLY_SEND_HOUR = 9        # Oylik hisobot oyning oxirgi kuni DEADLINE_HOUR da yuboriladi; o'tkazib yuborilsa — 1-kuni shu soatda
REMIND_HOUR = 10             # Shu soatda ota-onalarga eslatma yuboriladi
DEADLINE_HOUR = 20           # Shu soatgacha ota-ona belgilay oladi; shu soatda guruhga kunlik natijalar e'lon qilinadi
ADMIN_EDIT_DAYS = 45         # Admin necha kun orqaga qarab tuzata oladi
WEEKLY_ITEMS = {             # Haftalik baholar (faqat sinf rahbari qo'yadi, 100 ballik shkala).
    "insho": "Insho",        # 100 ball = 7 kunlik bitta vazifa og'irligi
    "xulq": "Xulq-atvor",
}
XULQ_NOTE = "Ustozga hurmat, o‘quvchilarga hurmat, maktab qoidalariga rioya qilish"
TT_DAYS = 6                  # Dars jadvali: dushanba–shanba (shanba sukut bo'yicha o'chiq, admin yoqishi mumkin)
TT_MAX_LESSONS = 10          # Kuniga eng ko'p darslar
TT_MAX_TEACHERS = 3          # Bir fanga eng ko'p ustozlar
TIMEZONE = ZoneInfo("Asia/Tashkent")
SQLITE_PATH = "vazifalar.db"
# ============================================================

MONTHS = ["", "Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun",
          "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"]

load_dotenv()
BOT_TOKEN = (os.getenv("BOT_TOKEN") or "").strip()
DATABASE_URL = (os.getenv("DATABASE_URL") or "").strip()
BASE_URL = (os.getenv("BASE_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
PORT = int(os.getenv("PORT", "8080"))
WEBAPP_DIR = Path(__file__).parent / "webapp"
WEBHOOK_SECRET = hashlib.sha256(BOT_TOKEN.encode()).hexdigest()[:32]

logging.basicConfig(level=logging.INFO)
router = Router()
GROUP_TYPES = {ChatType.GROUP, ChatType.SUPERGROUP}
ANON_ADMIN_ID = 1087968824  # Telegram'ning "Group Anonymous Bot" id'si


def esc(text) -> str:
    return html.escape(str(text or ""))


def now_local() -> datetime:
    return datetime.now(TIMEZONE)


def today() -> str:
    return now_local().date().isoformat()


def yesterday() -> str:
    return (now_local().date() - timedelta(days=1)).isoformat()


def pretty_date(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{d}.{m}.{y}"


def fit_tasks(tasks) -> list:
    """Vazifalar ro'yxati o'zgargan bo'lsa, eski yozuvlarni ekranda ko'rsatish uchun moslaydi."""
    return ([bool(x) for x in tasks] + [False] * len(TASKS))[: len(TASKS)]


def day_full(stored) -> bool:
    """Kun to'liq bajarilganmi — o'sha kuni amalda bo'lgan vazifalar soni bo'yicha.
    (Yangi vazifa qo'shilganda o'tgan kunlardagi 6/6 natijalar 6/7 ga aylanib qolmasin.)"""
    tasks = [bool(x) for x in stored][: len(TASKS)]
    return bool(tasks) and all(tasks)


# ---------------------------- Ma'lumotlar bazasi ----------------------------
SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS groups (chat_id INTEGER PRIMARY KEY, title TEXT);
CREATE TABLE IF NOT EXISTS parents (user_id INTEGER PRIMARY KEY, group_id INTEGER);
CREATE TABLE IF NOT EXISTS parent_groups (user_id INTEGER NOT NULL, group_id INTEGER NOT NULL, PRIMARY KEY (user_id, group_id));
CREATE TABLE IF NOT EXISTS children (
    id INTEGER PRIMARY KEY AUTOINCREMENT, parent_id INTEGER NOT NULL,
    group_id INTEGER NOT NULL, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reports (
    child_id INTEGER NOT NULL, day TEXT NOT NULL, tasks TEXT NOT NULL, wake_time TEXT,
    message_id INTEGER, pages INTEGER, submitted_at TEXT, PRIMARY KEY (child_id, day));
CREATE TABLE IF NOT EXISTS monthly_sent (group_id INTEGER NOT NULL, ym TEXT NOT NULL, PRIMARY KEY (group_id, ym));
CREATE TABLE IF NOT EXISTS jobs_done (job TEXT NOT NULL, scope INTEGER NOT NULL, day TEXT NOT NULL, PRIMARY KEY (job, scope, day));
CREATE TABLE IF NOT EXISTS timetable (group_id INTEGER PRIMARY KEY, data TEXT NOT NULL, year TEXT, updated_at TEXT, updated_by TEXT);
CREATE TABLE IF NOT EXISTS weekly_grades (child_id INTEGER NOT NULL, week TEXT NOT NULL, insho INTEGER, xulq INTEGER, updated_at TEXT, updated_by TEXT, PRIMARY KEY (child_id, week));
"""

PG_SCHEMA = """
CREATE TABLE IF NOT EXISTS groups (chat_id BIGINT PRIMARY KEY, title TEXT);
CREATE TABLE IF NOT EXISTS parents (user_id BIGINT PRIMARY KEY, group_id BIGINT);
CREATE TABLE IF NOT EXISTS parent_groups (user_id BIGINT NOT NULL, group_id BIGINT NOT NULL, PRIMARY KEY (user_id, group_id));
CREATE TABLE IF NOT EXISTS children (
    id SERIAL PRIMARY KEY, parent_id BIGINT NOT NULL,
    group_id BIGINT NOT NULL, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reports (
    child_id INTEGER NOT NULL, day TEXT NOT NULL, tasks TEXT NOT NULL, wake_time TEXT,
    message_id BIGINT, pages INTEGER, submitted_at TEXT, PRIMARY KEY (child_id, day));
CREATE TABLE IF NOT EXISTS monthly_sent (group_id BIGINT NOT NULL, ym TEXT NOT NULL, PRIMARY KEY (group_id, ym));
CREATE TABLE IF NOT EXISTS jobs_done (job TEXT NOT NULL, scope BIGINT NOT NULL, day TEXT NOT NULL, PRIMARY KEY (job, scope, day));
CREATE TABLE IF NOT EXISTS timetable (group_id BIGINT PRIMARY KEY, data TEXT NOT NULL, year TEXT, updated_at TEXT, updated_by TEXT);
CREATE TABLE IF NOT EXISTS weekly_grades (child_id INTEGER NOT NULL, week TEXT NOT NULL, insho INTEGER, xulq INTEGER, updated_at TEXT, updated_by TEXT, PRIMARY KEY (child_id, week));
"""


def _clean_pg_url(url: str) -> str:
    """asyncpg tushunmaydigan parametrlarni (channel_binding) olib tashlaydi."""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query) if k != "channel_binding"]
    scheme = "postgresql" if parts.scheme.startswith("postgres") else parts.scheme
    return urlunsplit((scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


class DB:
    """Postgres (asyncpg) yoki SQLite (aiosqlite) ustida bir xil interfeys.
    SQL'da '?' ishlatiladi — Postgres uchun $1, $2... ga aylantiriladi."""

    def __init__(self):
        self.pg = None
        self.lite = None

    async def connect(self):
        if DATABASE_URL.startswith("postgres"):
            import asyncpg
            self.pg = await asyncpg.create_pool(
                _clean_pg_url(DATABASE_URL), min_size=1, max_size=4, statement_cache_size=0
            )
            async with self.pg.acquire() as con:
                # boshqacha tuzilgan eski "timetable" jadvali bo'lsa — chetga olib qo'yamiz
                old_tt = await con.fetchval(
                    "SELECT 1 FROM information_schema.columns WHERE table_name='timetable' AND column_name='weekday'")
                if old_tt:
                    await con.execute("ALTER TABLE timetable RENAME TO timetable_old_" + str(int(time.time())))
                await con.execute(PG_SCHEMA)
                await con.execute("ALTER TABLE reports ADD COLUMN IF NOT EXISTS message_chat BIGINT")
                await con.execute("ALTER TABLE reports ADD COLUMN IF NOT EXISTS parent_name TEXT")
            logging.info("Postgres bazasiga ulandi")
        else:
            import aiosqlite
            self.lite = await aiosqlite.connect(SQLITE_PATH)
            self.lite.row_factory = aiosqlite.Row
            tt_cols = {r["name"] for r in await (await self.lite.execute("PRAGMA table_info(timetable)")).fetchall()}
            if "weekday" in tt_cols:
                await self.lite.execute(f"ALTER TABLE timetable RENAME TO timetable_old_{int(time.time())}")
            await self.lite.executescript(SQLITE_SCHEMA)
            cols = {r["name"] for r in await (await self.lite.execute("PRAGMA table_info(reports)")).fetchall()}
            for col, typ in (("pages", "INTEGER"), ("submitted_at", "TEXT"), ("message_chat", "INTEGER"), ("parent_name", "TEXT")):
                if col not in cols:
                    await self.lite.execute(f"ALTER TABLE reports ADD COLUMN {col} {typ}")
            await self.lite.commit()
            logging.info("SQLite bazasi: %s", SQLITE_PATH)
        # Eski versiyadan: har bir ota-onaning ulangan guruhini va farzandlari guruhlarini ko'chirish
        await self.execute(
            "INSERT INTO parent_groups(user_id, group_id) SELECT user_id, group_id FROM parents "
            "WHERE group_id IS NOT NULL ON CONFLICT DO NOTHING")
        await self.execute(
            "INSERT INTO parent_groups(user_id, group_id) SELECT DISTINCT parent_id, group_id FROM children "
            "WHERE true ON CONFLICT DO NOTHING")
        # "Topshirilgan" endi submitted_at bo'yicha aniqlanadi (eski yozuvlarda faqat message_id bo'lishi mumkin)
        await self.execute(
            "UPDATE reports SET submitted_at='—' WHERE message_id IS NOT NULL AND submitted_at IS NULL")

    async def close(self):
        if self.pg:
            await self.pg.close()
        if self.lite:
            await self.lite.close()

    @staticmethod
    def _pg_sql(sql: str) -> str:
        n = 0

        def repl(_):
            nonlocal n
            n += 1
            return f"${n}"
        return re.sub(r"\?", repl, sql)

    async def fetch(self, sql: str, *args) -> list:
        if self.pg:
            async with self.pg.acquire() as con:
                return [dict(r) for r in await con.fetch(self._pg_sql(sql), *args)]
        cur = await self.lite.execute(sql, args)
        return [dict(r) for r in await cur.fetchall()]

    async def fetchrow(self, sql: str, *args):
        rows = await self.fetch(sql, *args)
        return rows[0] if rows else None

    async def execute(self, sql: str, *args):
        if self.pg:
            async with self.pg.acquire() as con:
                await con.execute(self._pg_sql(sql), *args)
            return
        await self.lite.execute(sql, args)
        await self.lite.commit()

    async def insert_returning(self, sql: str, *args):
        if self.pg:
            return await self.fetchrow(sql, *args)
        cur = await self.lite.execute(sql, args)
        row = await cur.fetchone()
        await self.lite.commit()
        return dict(row) if row else None

    # --- guruhlar ---
    async def save_group(self, chat_id: int, title: str):
        await self.execute(
            "INSERT INTO groups(chat_id, title) VALUES(?, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title", chat_id, title)

    async def get_group(self, chat_id: int):
        return await self.fetchrow("SELECT * FROM groups WHERE chat_id=?", chat_id)

    async def all_groups(self):
        return await self.fetch("SELECT * FROM groups")

    # --- ota-onalar ---
    async def link_parent_group(self, user_id: int, group_id: int):
        """Ota-onani guruhga ulaydi. Bir ota-ona bir nechta guruhga ulanishi mumkin."""
        await self.execute(
            "INSERT INTO parent_groups(user_id, group_id) VALUES(?, ?) ON CONFLICT DO NOTHING", user_id, group_id)

    async def parent_groups(self, user_id: int) -> list:
        rows = await self.fetch(
            "SELECT g.chat_id AS id, g.title AS title FROM parent_groups p JOIN groups g ON g.chat_id = p.group_id "
            "WHERE p.user_id=? ORDER BY g.title", user_id)
        return rows

    # --- farzandlar ---
    async def add_child(self, parent_id: int, group_id: int, name: str) -> dict:
        return await self.insert_returning(
            "INSERT INTO children(parent_id, group_id, name) VALUES(?, ?, ?) RETURNING id, name, group_id",
            parent_id, group_id, name)

    async def children_of(self, parent_id: int):
        """Ota-onaning barcha farzandlari (har biri o'z guruhi bilan)."""
        return await self.fetch(
            "SELECT c.id, c.name, c.group_id, COALESCE(g.title, 'Guruh') AS group_title FROM children c "
            "LEFT JOIN groups g ON g.chat_id = c.group_id WHERE c.parent_id=? ORDER BY c.name", parent_id)

    async def move_child(self, child_id: int, parent_id: int, group_id: int):
        child = await self.get_child(child_id, parent_id)
        if not child:
            return
        # eski yozuvlarda xabar qaysi guruhda ekani yozilmagan — ko'chirishdan oldin belgilab qo'yamiz
        await self.execute(
            "UPDATE reports SET message_chat=? WHERE child_id=? AND message_id IS NOT NULL AND message_chat IS NULL",
            child["group_id"], child_id)
        await self.execute("UPDATE children SET group_id=? WHERE id=? AND parent_id=?", group_id, child_id, parent_id)

    async def group_children(self, group_id: int):
        return await self.fetch("SELECT * FROM children WHERE group_id=? ORDER BY name", group_id)

    async def get_child(self, child_id: int, parent_id: int):
        return await self.fetchrow("SELECT * FROM children WHERE id=? AND parent_id=?", child_id, parent_id)

    async def get_child_any(self, child_id: int):
        return await self.fetchrow(
            "SELECT c.*, COALESCE(g.title, 'Guruh') AS group_title FROM children c "
            "LEFT JOIN groups g ON g.chat_id = c.group_id WHERE c.id=?", child_id)

    async def delete_child(self, child_id: int, parent_id: int):
        child = await self.get_child(child_id, parent_id)
        if child:
            await self.execute("DELETE FROM reports WHERE child_id=?", child_id)
            await self.execute("DELETE FROM weekly_grades WHERE child_id=?", child_id)
            await self.execute("DELETE FROM children WHERE id=?", child_id)

    # --- kunlik hisobotlar ---
    async def get_report(self, child_id: int, day: str) -> dict:
        row = await self.fetchrow("SELECT * FROM reports WHERE child_id=? AND day=?", child_id, day)
        if not row:
            return {"day": day, "tasks": [False] * len(TASKS), "wake_time": None, "pages": None,
                    "message_id": None, "message_chat": None, "submitted_at": None, "parent_name": None}
        return {"day": day, "tasks": fit_tasks(json.loads(row["tasks"])), "wake_time": row["wake_time"],
                "pages": row["pages"], "message_id": row["message_id"], "message_chat": row.get("message_chat"),
                "submitted_at": row["submitted_at"], "parent_name": row.get("parent_name")}

    async def save_report(self, child_id: int, day: str, rep: dict):
        await self.execute(
            "INSERT INTO reports(child_id, day, tasks, wake_time, pages, message_id, message_chat, submitted_at, parent_name) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(child_id, day) DO UPDATE SET tasks=excluded.tasks, "
            "wake_time=excluded.wake_time, pages=excluded.pages, "
            # navbatdagi yuborish message_id ni yozgan bo'lsa, parallel saqlash uni o'chirib yubormasin
            "message_id=COALESCE(excluded.message_id, reports.message_id), "
            "message_chat=COALESCE(excluded.message_chat, reports.message_chat), "
            "submitted_at=excluded.submitted_at, parent_name=excluded.parent_name",
            child_id, day, json.dumps(rep["tasks"]), rep["wake_time"], rep["pages"],
            rep["message_id"], rep.get("message_chat"), rep["submitted_at"], rep.get("parent_name"))

    async def month_rows(self, child_id: int, year: int, month: int):
        """Faqat topshirilgan kunlar (ota-ona yuborgan yoki admin kiritgan)."""
        return await self.fetch(
            "SELECT day, tasks, pages FROM reports WHERE child_id=? AND day BETWEEN ? AND ? "
            "AND submitted_at IS NOT NULL",
            child_id, f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-31")

    async def child_month(self, child_id: int, year: int, month: int) -> dict:
        rows = await self.month_rows(child_id, year, month)
        full = sum(1 for r in rows if day_full(json.loads(r["tasks"])))
        pages = sum(r["pages"] or 0 for r in rows)
        return {"submitted": len(rows), "full": full, "pages": pages}

    async def monthly_sent(self, group_id: int, ym: str) -> bool:
        return bool(await self.fetchrow("SELECT 1 AS x FROM monthly_sent WHERE group_id=? AND ym=?", group_id, ym))

    async def mark_monthly_sent(self, group_id: int, ym: str):
        await self.execute(
            "INSERT INTO monthly_sent(group_id, ym) VALUES(?, ?) ON CONFLICT DO NOTHING", group_id, ym)

    # --- dars jadvali ---
    async def set_message(self, child_id: int, day: str, message_id, message_chat):
        await self.execute("UPDATE reports SET message_id=?, message_chat=? WHERE child_id=? AND day=?",
                           message_id, message_chat, child_id, day)

    # --- kunlik ishlar (eslatma, natijalar) bir marta bajarilishi uchun ---
    async def jobs_done_set(self, job: str, day: str) -> set:
        return {r["scope"] for r in await self.fetch("SELECT scope FROM jobs_done WHERE job=? AND day=?", job, day)}

    async def mark_job(self, job: str, scope: int, day: str):
        await self.execute(
            "INSERT INTO jobs_done(job, scope, day) VALUES(?, ?, ?) ON CONFLICT DO NOTHING", job, scope, day)

    async def parents_with_children(self):
        return await self.fetch("SELECT id, name, parent_id, group_id FROM children ORDER BY parent_id, name")


db = DB()


# ---------------------------- Hisob-kitob ----------------------------
def month_days(year: int, month: int) -> int:
    """Oy kunlari. Joriy oy uchun — bugungacha o'tgan kunlar. Kelajak oy — 0."""
    now = now_local()
    if (year, month) == (now.year, now.month):
        return now.day
    if (year, month) > (now.year, now.month):
        return 0
    return calendar.monthrange(year, month)[1]


def prev_month(year: int, month: int):
    return (year - 1, 12) if month == 1 else (year, month - 1)


def parse_month(arg: str):
    """'' -> joriy oy; '9' -> shu yilning sentabri (kelajak bo'lsa o'tgan yil); '2026-09', '09.2026'."""
    now = now_local()
    arg = (arg or "").strip()
    if not arg:
        return now.year, now.month
    m = re.fullmatch(r"(\d{4})[-./](\d{1,2})", arg)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
    else:
        m = re.fullmatch(r"(\d{1,2})(?:[-./](\d{4}))?", arg)
        if not m:
            return None
        mo = int(m.group(1))
        y = int(m.group(2)) if m.group(2) else (now.year if mo <= now.month else now.year - 1)
    return (y, mo) if 1 <= mo <= 12 else None


def percent(full: int, days: int) -> int:
    return round(full * 100 / days) if days else 0


def week_start(d) -> "date":
    """Haftaning dushanbasi."""
    return d - timedelta(days=d.weekday())


async def period_scores(children: list, start, end) -> dict:
    """Davr bo'yicha har bir bola foizi — HAR BIR VAZIFA ULUSHI bilan:
      • kunlik vazifalar: bajarilgan vazifa-kunlar / mumkin bo'lgan vazifa-kunlar
        (yuborilmagan kun — hammasi bajarilmagan deb hisoblanadi);
      • insho va xulq: har biri bitta vazifa og'irligida — 100 ball = haftaning 7 kuni.
        Sinf rahbari shu haftani shu sinfda umuman baholamagan bo'lsa, u hafta hisobga kirmaydi
        (baho qo'yilmaguncha bolalar foizi pasaymasin).
    children: [{"id", "group_id"}]."""
    days = max(0, (end - start).days + 1)
    ids = [c["id"] for c in children]
    out = {i: {"done": 0.0, "possible": 0.0, "submitted": 0, "full": 0, "pages": 0,
               "insho": [], "xulq": []} for i in ids}
    if not ids or not days:
        for v in out.values():
            v["pct"] = 0
        return out
    rows = await db.fetch(
        "SELECT child_id, tasks, pages FROM reports WHERE day BETWEEN ? AND ? AND submitted_at IS NOT NULL",
        start.isoformat(), end.isoformat())
    for r in rows:
        st = out.get(r["child_id"])
        if st is None:
            continue
        stored = [bool(x) for x in json.loads(r["tasks"])][: len(TASKS)]
        st["submitted"] += 1
        st["full"] += day_full(stored)
        st["done"] += sum(stored)
        st["possible"] += len(stored) or len(TASKS)
        st["pages"] += r["pages"] or 0
    for st in out.values():
        st["possible"] += (days - st["submitted"]) * len(TASKS)

    w_first = week_start(start)
    grades = await db.fetch("SELECT child_id, week, insho, xulq FROM weekly_grades WHERE week BETWEEN ? AND ?",
                            w_first.isoformat(), end.isoformat())
    group_of = {c["id"]: c["group_id"] for c in children}
    by_child: dict = {}
    graded: dict = {}          # (group, item) -> {hafta}
    for g in grades:
        if g["child_id"] not in group_of:
            continue
        by_child[(g["child_id"], g["week"])] = g
        for item in WEEKLY_ITEMS:
            if g[item] is not None:
                graded.setdefault((group_of[g["child_id"]], item), set()).add(g["week"])
    for (gid, item), weeks in graded.items():
        for w in weeks:
            ws = datetime.strptime(w, "%Y-%m-%d").date()
            overlap = (min(end, ws + timedelta(days=6)) - max(start, ws)).days + 1
            if overlap <= 0:
                continue
            for cid in ids:
                if group_of[cid] != gid:
                    continue
                st = out[cid]
                st["possible"] += overlap
                val = (by_child.get((cid, w)) or {}).get(item)
                if val is not None:
                    st["done"] += overlap * val / 100
                    st[item].append(val)
    for st in out.values():
        st["pct"] = round(100 * st["done"] / st["possible"]) if st["possible"] else 0
        for item in WEEKLY_ITEMS:
            vals = st.pop(item)
            st[item] = round(sum(vals) / len(vals)) if vals else None
        st.pop("done"); st.pop("possible")
    return out


def month_range(year: int, month: int):
    start = datetime(year, month, 1).date()
    return start, start + timedelta(days=month_days(year, month) - 1)


async def class_month(group_id: int, year: int, month: int) -> dict:
    days = month_days(year, month)
    kids = await db.group_children(group_id)
    sc = await period_scores(kids, *month_range(year, month)) if days else {}
    ranking = []
    for c in kids:
        s = sc.get(c["id"]) or {"pct": 0, "submitted": 0, "full": 0, "pages": 0, "insho": None, "xulq": None}
        ranking.append({"id": c["id"], "name": c["name"], **s})
    ranking.sort(key=lambda s: (-s["pct"], -s["pages"], s["name"]))
    avg = round(sum(s["pct"] for s in ranking) / len(ranking)) if ranking else 0
    return {"days": days, "avg": avg, "pages": sum(s["pages"] for s in ranking), "ranking": ranking}


async def format_month_report(group_id: int, year: int, month: int) -> str:
    cm = await class_month(group_id, year, month)
    now = now_local()
    title = f"{MONTHS[month]} {year}"
    if (year, month) == (now.year, now.month) and cm["days"] < calendar.monthrange(year, month)[1]:
        title += f" (1–{cm['days']}-kun holatiga)"
    lines = [f"📊 <b>Oylik hisobot — {title}</b>", f"📅 Kunlar soni: {cm['days']}", ""]
    medals = {0: "🥇", 1: "🥈", 2: "🥉"}
    for i, s in enumerate(cm["ranking"]):
        medal = medals.get(i, f"{i + 1}.") if s["pct"] else f"{i + 1}."
        lines.append(f"{medal} <b>{esc(s['name'])}</b> — <b>{s['pct']}%</b>")
        detail = f"     ✅ To‘liq: {s['full']}/{cm['days']} kun · 📝 Topshirgan: {s['submitted']} kun"
        if BOOK_TASK_INDEX is not None:
            detail += f" · 📖 {s['pages']} bet"
        if s.get("insho") is not None:
            detail += f" · ✍️ Insho {s['insho']}"
        if s.get("xulq") is not None:
            detail += f" · 🤝 Xulq {s['xulq']}"
        lines.append(detail)
    if not cm["ranking"]:
        lines.append("Hali hech kim ro‘yxatdan o‘tmagan.")
    else:
        lines += ["", f"📈 Sinf o‘rtacha natijasi: <b>{cm['avg']}%</b>"]
        if BOOK_TASK_INDEX is not None:
            lines.append(f"📚 Jami o‘qilgan: <b>{cm['pages']} bet</b>")
        lines += ["", "<i>Foiz — har bir vazifa ulushi bo‘yicha; insho va xulq (haftalik, 100 ballik) har biri "
                  "7 kunlik bitta vazifa og‘irligida. To‘liq kun — barcha vazifalar ✅ bajarilgan kun.</i>"]
    return "\n".join(lines)


def format_report(child_name: str, parent_name: str, day: str, rep: dict) -> str:
    lines = [f"<b>{esc(child_name)}</b>", "<b>KUNLIK VAZIFALAR</b>", "📌📌📌📌📌", f"📅 {pretty_date(day)}", ""]
    for i, task in enumerate(TASKS):
        mark = "✅" if rep["tasks"][i] else "❌"
        prefix = "☀️" if i == WAKE_TASK_INDEX else ("📖" if i == BOOK_TASK_INDEX else "")
        extra = ""
        if i == WAKE_TASK_INDEX and rep["wake_time"]:
            extra = f" {esc(rep['wake_time'])}"
        if i == BOOK_TASK_INDEX and rep["pages"]:
            extra = f" ({rep['pages']} bet)"
        lines += [f"{prefix}{i + 1}. {esc(task)}{extra} {mark}", ""]
    done = sum(rep["tasks"])
    lines.append(f"📊 Natija: {done}/{len(TASKS)} ({percent(done, len(TASKS))}%)")
    lines.append(f"👤 Ota-ona: {esc(parent_name)}")
    return "\n".join(lines)


def split_message(text: str, limit: int = 4000):
    chunks, cur = [], ""
    for line in text.split("\n"):
        if len(cur) + len(line) + 1 > limit:
            chunks.append(cur)
            cur = ""
        cur += line + "\n"
    if cur.strip():
        chunks.append(cur)
    return chunks


async def send_long(bot: Bot, chat_id: int, text: str):
    for chunk in split_message(text):
        await bot.send_message(chat_id, chunk)


async def publish_report(bot: Bot, child: dict, day: str, rep: dict, allow_new: bool = True) -> dict:
    """Guruhga yuboradi yoki shu kungi eski xabarni yangilaydi.
    allow_new=False (admin tuzatishi): faqat mavjud xabarni yangilaydi, yangisini yubormaydi."""
    text = format_report(child["name"], rep.get("parent_name") or "—", day, rep)
    group_id = child["group_id"]
    # Xabarni faqat o'sha guruhda tahrirlaymiz. Farzand boshqa guruhga ko'chgan bo'lsa — yangisini yuboramiz.
    same_chat = rep.get("message_chat") in (None, group_id)
    if rep["message_id"] and same_chat:
        try:
            await bot.edit_message_text(text, chat_id=group_id, message_id=rep["message_id"])
            return rep
        except TelegramBadRequest as e:
            if "not modified" in str(e):
                return rep
            # xabar o'chirilgan bo'lsa — yangisini yuboramiz
    if not allow_new:
        return rep
    msg = await bot.send_message(group_id, text)
    rep["message_id"] = msg.message_id
    rep["message_chat"] = group_id
    return rep


# --- Telegram cheklovi: bitta guruhga daqiqasiga ~20 xabar. Ko'p ota-ona birdan yuborsa,
# xabar navbatga qo'yiladi va Telegram ruxsat bergach yuboriladi. Ota-ona darhol "Yuborildi" ni ko'radi.
_group_locks: dict = {}
_bg_tasks: set = set()


def group_lock(group_id: int) -> asyncio.Lock:
    lock = _group_locks.get(group_id)
    if lock is None:
        lock = _group_locks[group_id] = asyncio.Lock()
    return lock


async def _publish_later(bot: Bot, child_id: int, day: str, wait: float):
    await asyncio.sleep(wait)
    for _ in range(8):
        child = await db.get_child_any(child_id)
        if not child:
            return
        async with group_lock(child["group_id"]):
            rep = await db.get_report(child_id, day)   # eng so'nggi holat bilan yuboramiz
            try:
                rep = await publish_report(bot, child, day, rep)
                await db.set_message(child_id, day, rep["message_id"], rep.get("message_chat"))
                return
            except TelegramRetryAfter as e:
                wait = e.retry_after + 1
            except Exception:
                logging.exception("Navbatdagi xabarni yuborib bo'lmadi (bola %s, %s)", child_id, day)
                return
        await asyncio.sleep(wait)
    logging.warning("Xabar 8 urinishdan keyin ham yuborilmadi (bola %s, %s)", child_id, day)


def queue_publish(bot: Bot, child_id: int, day: str, wait: float = 0):
    t = asyncio.create_task(_publish_later(bot, child_id, day, wait))
    _bg_tasks.add(t)
    t.add_done_callback(_bg_tasks.discard)


async def publish_or_queue(bot: Bot, child: dict, day: str, rep: dict) -> dict:
    """Odatda darhol yuboradi; guruh band bo'lsa yoki Telegram kuting desa — navbatga qo'yadi."""
    lock = group_lock(child["group_id"])
    if lock.locked():
        queue_publish(bot, child["id"], day, 0.5)
        return rep
    async with lock:
        try:
            return await publish_report(bot, child, day, rep)
        except TelegramRetryAfter as e:
            queue_publish(bot, child["id"], day, e.retry_after + 1)
            return rep


def thanks_text(child_name: str, group_title: str, rep: dict) -> str:
    done, total = sum(rep["tasks"]), len(TASKS)
    g = f"«{esc(group_title)}» guruhiga" if group_title else "guruhga"
    if done == total:
        head = f"🌟 <b>Barakalla!</b> {esc(child_name)} bugun barcha vazifalarni bajardi — {done}/{total} (100%)."
    else:
        head = (f"✅ <b>Rahmat!</b> {esc(child_name)}ning bugungi natijasi — "
                f"{done}/{total} ({percent(done, total)}%).")
    extra = f"\n📖 Bugun {rep['pages']} bet kitob o‘qildi." if rep.get("pages") else ""
    return (f"{head}{extra}\n\nNatija {g} yuborildi. Farzandingiz tarbiyasiga e’tibor berib, har kuni "
            f"belgilab borayotganingiz uchun katta rahmat! 🤲")


def deadline_passed() -> bool:
    return now_local().hour >= DEADLINE_HOUR


def seconds_to_deadline() -> int:
    now = now_local()
    dl = now.replace(hour=DEADLINE_HOUR, minute=0, second=0, microsecond=0)
    return max(0, int((dl - now).total_seconds()))


async def daily_summary_text(group_id: int, day: str, final: bool = False):
    """Guruh uchun kunlik natijalar matni. Bolalar bo'lmasa — None."""
    children = await db.group_children(group_id)
    if not children:
        return None
    done, missing = [], []
    for c in children:
        rep = await db.get_report(c["id"], day)
        if rep["submitted_at"]:
            done.append((sum(rep["tasks"]), rep["pages"] or 0, c["name"]))
        else:
            missing.append(c["name"])
    done.sort(key=lambda x: (-x[0], -x[1], x[2]))
    full = sum(1 for d in done if d[0] == len(TASKS))
    title = "Kunlik natijalar" if final else "Hisobot"
    lines = [f"📋 <b>{title} — {pretty_date(day)}</b>", ""]
    lines.append(f"<b>✅ Topshirganlar ({len(done)}/{len(children)}):</b>")
    for i, (n, pg, name) in enumerate(done, 1):
        line = f"{i}. {esc(name)} — {n}/{len(TASKS)} ({percent(n, len(TASKS))}%)"
        if BOOK_TASK_INDEX is not None and pg:
            line += f" · 📖 {pg} bet"
        lines.append(line)
    if not done:
        lines.append("—")
    lines += ["", f"<b>❌ Topshirmaganlar ({len(missing)}):</b>"]
    lines += [f"• {esc(n)}" for n in missing] or ["—"]
    lines += ["", f"🌟 Barcha vazifani bajarganlar: <b>{full}</b> nafar"]
    if BOOK_TASK_INDEX is not None:
        lines.append(f"📚 Bugun jami o‘qilgan: <b>{sum(d[1] for d in done)} bet</b>")
    return "\n".join(lines)


# ---------------------------- O'qituvchini aniqlash ----------------------------
_teacher_cache: dict = {}


async def teacher_groups(bot: Bot, user_id: int) -> list:
    """Foydalanuvchi admin bo'lgan guruhlar (5 daqiqa keshlanadi)."""
    hit = _teacher_cache.get(user_id)
    if hit and time.time() - hit[0] < 300:
        return hit[1]
    result = []
    for g in await db.all_groups():
        try:
            member = await bot.get_chat_member(g["chat_id"], user_id)
            if member.status in ("creator", "administrator"):
                result.append({"id": g["chat_id"], "title": g["title"]})
        except Exception:
            pass
    _teacher_cache[user_id] = (time.time(), result)
    return result


# ---------------------------- Jadval: eslatma, kunlik natijalar, oylik hisobot ----------------------------
# Bazaga faqat kerakli paytda murojaat qilinadi (bepul Neon limitini tejash uchun):
# bajarilgan ishlar xotirada belgilanadi, qayta ishga tushganda esa jobs_done jadvalidan tekshiriladi.
_done_mem: set = set()


async def send_reminders(bot: Bot, day: str):
    """Farzandi bor ota-onalarga bir martalik eslatma (bugun topshirib bo'lganlarga yuborilmaydi)."""
    already = await db.jobs_done_set("remind", day)
    by_parent: dict = {}
    for c in await db.parents_with_children():
        by_parent.setdefault(c["parent_id"], []).append(c)
    groups = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    for parent_id, kids in by_parent.items():
        if parent_id in already:
            continue
        pending = []
        for k in kids:
            if not (await db.get_report(k["id"], day))["submitted_at"]:
                pending.append(f"• {esc(k['name'])} ({esc(groups.get(k['group_id'], 'guruh'))})")
        if pending:
            text = ("☀️ Assalomu alaykum!\n\n"
                    f"Bugungi kunlik vazifalarni soat <b>{DEADLINE_HOUR}:00</b> gacha belgilashni unutmang:\n"
                    + "\n".join(pending)
                    + f"\n\nSoat {DEADLINE_HOUR}:00 da barcha natijalar guruhda e’lon qilinadi.")
            try:
                kb = InlineKeyboardMarkup(inline_keyboard=[[app_button("✍️ Belgilash")]]) if BASE_URL else None
                await bot.send_message(parent_id, text, reply_markup=kb)
            except Exception as e:  # ota-ona botni bloklagan bo'lishi mumkin
                logging.info("Eslatma %s ga yetmadi: %s", parent_id, e)
            await asyncio.sleep(0.05)  # Telegram cheklovi
        await db.mark_job("remind", parent_id, day)


async def send_daily_summaries(bot: Bot, day: str):
    already = await db.jobs_done_set("summary", day)
    for g in await db.all_groups():
        gid = g["chat_id"]
        if gid in already:
            continue
        text = await daily_summary_text(gid, day, final=True)
        if text:
            try:
                await send_long(bot, gid, text)
            except Exception:
                logging.exception("Kunlik natijani %s guruhga yuborib bo'lmadi", gid)
                continue
        await db.mark_job("summary", gid, day)


async def send_monthly(bot: Bot, py: int, pm: int):
    ym = f"{py:04d}-{pm:02d}"
    for g in await db.all_groups():
        gid = g["chat_id"]
        if await db.monthly_sent(gid, ym):
            continue
        has_data = False
        for c in await db.group_children(gid):
            if (await db.child_month(c["id"], py, pm))["submitted"]:
                has_data = True
                break
        if has_data:
            try:
                await send_long(bot, gid, await format_month_report(gid, py, pm))
            except Exception:
                logging.exception("Oylik hisobotni %s guruhga yuborib bo'lmadi", gid)
                continue
        await db.mark_monthly_sent(gid, ym)


async def scheduler_tick(bot: Bot):
    now = now_local()
    day = now.date().isoformat()
    if REMIND_HOUR <= now.hour < DEADLINE_HOUR and ("remind", day) not in _done_mem:
        await send_reminders(bot, day)
        _done_mem.add(("remind", day))
    if now.hour >= DEADLINE_HOUR and ("summary", day) not in _done_mem:
        await send_daily_summaries(bot, day)
        _done_mem.add(("summary", day))
    # oy tugashi bilan: oyning oxirgi kuni, kunlik natijalardan so'ng — shu oy hisoboti
    if now.hour >= DEADLINE_HOUR and (now.date() + timedelta(days=1)).day == 1 \
            and ("monthly", now.year, now.month) not in _done_mem:
        await send_monthly(bot, now.year, now.month)
        _done_mem.add(("monthly", now.year, now.month))
    # zaxira: server oy oxirida ishlamay qolgan bo'lsa — keyingi oyning boshida yuboriladi
    py, pm = prev_month(now.year, now.month)
    if now.day <= 7 and now.hour >= MONTHLY_SEND_HOUR and ("monthly", py, pm) not in _done_mem:
        await send_monthly(bot, py, pm)
        _done_mem.add(("monthly", py, pm))


async def scheduler_loop(bot: Bot):
    while True:
        try:
            await scheduler_tick(bot)
        except Exception:
            logging.exception("Jadval xatosi")
        await asyncio.sleep(60)


# ---------------------------- Telegram: guruh ----------------------------
def app_button(text: str = "📱 Ilovani ochish"):
    return InlineKeyboardButton(text=text, web_app=WebAppInfo(url=f"{BASE_URL}/app"))


async def post_group_button(bot: Bot, chat_id: int, title: str):
    await db.save_group(chat_id, title)
    link = await create_start_link(bot, f"g{chat_id}")
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✍️ Vazifalarni belgilash", url=link)]])
    await bot.send_message(
        chat_id,
        "Assalomu alaykum, hurmatli ota-onalar! 👋\n\n"
        "Farzandingizning kunlik vazifalarini belgilash uchun pastdagi tugmani bosing. "
        "Belgilangan vazifalar shu guruhga avtomatik yuboriladi.",
        reply_markup=kb,
    )


@router.my_chat_member(ChatMemberUpdatedFilter(JOIN_TRANSITION), F.chat.type.in_(GROUP_TYPES))
async def bot_added(event: ChatMemberUpdated, bot: Bot):
    await post_group_button(bot, event.chat.id, event.chat.title or "Guruh")


@router.message(Command("ulash", "start"), F.chat.type.in_(GROUP_TYPES))
async def group_link(message: Message, bot: Bot):
    await post_group_button(bot, message.chat.id, message.chat.title or "Guruh")


async def is_admin(message: Message, bot: Bot) -> bool:
    if message.sender_chat and message.sender_chat.id == message.chat.id:
        return True
    if message.from_user.id == ANON_ADMIN_ID:
        return True
    member = await bot.get_chat_member(message.chat.id, message.from_user.id)
    return member.status in ("creator", "administrator")


@router.message(Command("hisobot"), F.chat.type.in_(GROUP_TYPES))
async def group_report(message: Message, bot: Bot):
    if not await is_admin(message, bot):
        await message.reply("Bu buyruq faqat guruh adminlari uchun.")
        return
    await db.save_group(message.chat.id, message.chat.title or "Guruh")
    text = await daily_summary_text(message.chat.id, today())
    if not text:
        await message.reply("Hali hech kim farzandini ro‘yxatdan o‘tkazmagan.")
        return
    await send_long(bot, message.chat.id, text)


@router.message(Command("oylik"), F.chat.type.in_(GROUP_TYPES))
async def group_monthly(message: Message, command: CommandObject, bot: Bot):
    if not await is_admin(message, bot):
        await message.reply("Bu buyruq faqat guruh adminlari uchun.")
        return
    ym = parse_month(command.args)
    if not ym:
        await message.reply("Oyni to‘g‘ri yozing. Masalan: <code>/oylik</code>, <code>/oylik 9</code> "
                            "yoki <code>/oylik 2026-09</code>")
        return
    if month_days(*ym) == 0:
        await message.reply("Bu oy hali boshlanmagan.")
        return
    await send_long(bot, message.chat.id, await format_month_report(message.chat.id, *ym))


# ---------------------------- Telegram: shaxsiy chat ----------------------------
@router.message(CommandStart(), F.chat.type == ChatType.PRIVATE)
async def start_private(message: Message, command: CommandObject):
    args = command.args or ""
    new_group = None
    if args.startswith("g"):
        try:
            gid = int(args[1:])
            new_group = await db.get_group(gid)
            if new_group:
                await db.link_parent_group(message.from_user.id, gid)
        except ValueError:
            pass
    groups = await db.parent_groups(message.from_user.id)
    if not BASE_URL:
        await message.answer("Ilova faqat bot serverda ishlaganda ochiladi. README dagi yo‘riqnomaga qarang.")
        return
    text = "Assalomu alaykum! 👋\n\n"
    if new_group:
        text += f"✅ <b>{esc(new_group['title'])}</b> guruhiga ulandingiz.\n\n"
    if groups:
        text += "🏫 Ulangan guruhlaringiz:\n" + "\n".join(f"• {esc(g['title'])}" for g in groups) + "\n\n"
    text += ("Farzandingizning kunlik vazifalarini belgilash, kitob betlarini yozish va oylik natijani "
             "ko‘rish uchun ilovani oching.")
    if not groups:
        text += "\n\nAgar ota-ona bo‘lsangiz, avval maktab guruhidagi «✍️ Vazifalarni belgilash» tugmasini bosing."
    else:
        text += ("\n\nFarzandlaringiz turli guruhlarda o‘qisa, har bir guruhdagi «✍️ Vazifalarni belgilash» "
                 "tugmasini bir marta bosing. Har bir farzandning natijasi o‘z guruhiga yuboriladi.")
    await message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[app_button()]]))


@router.message(F.chat.type == ChatType.PRIVATE)
async def any_private(message: Message):
    if BASE_URL:
        await message.answer("Ilovani ochish uchun pastdagi tugmani bosing.",
                             reply_markup=InlineKeyboardMarkup(inline_keyboard=[[app_button()]]))


# ---------------------------- Mini App API ----------------------------
class ApiError(Exception):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


@web.middleware
async def api_middleware(request: web.Request, handler):
    if not request.path.startswith("/api/"):
        return await handler(request)
    try:
        init = request.headers.get("X-Init-Data", "")
        try:
            data = safe_parse_webapp_init_data(BOT_TOKEN, init)
        except ValueError:
            raise ApiError("Ilovani Telegram ichidan oching.", 401)
        if not data.user or time.time() - data.auth_date.timestamp() > 7 * 86400:
            raise ApiError("Sessiya eskirgan. Ilovani yopib, qayta oching.", 401)
        request["user"] = data.user
        return await handler(request)
    except ApiError as e:
        return web.json_response({"error": str(e)}, status=e.status)
    except Exception:
        logging.exception("API xatosi: %s", request.path)
        return web.json_response({"error": "Serverda xatolik. Birozdan keyin qayta urinib ko‘ring."}, status=500)


def _int(value, name="id") -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ApiError(f"Noto‘g‘ri {name}.")


async def _own_child(request, child_id) -> dict:
    child = await db.get_child(_int(child_id), request["user"].id)
    if not child:
        raise ApiError("Farzand topilmadi.", 404)
    return child


def _public(rep: dict) -> dict:
    return {k: rep[k] for k in ("day", "tasks", "wake_time", "pages", "submitted_at")}


async def api_me(request: web.Request):
    user = request["user"]
    groups = await db.parent_groups(user.id)
    children = await db.children_of(user.id)
    return web.json_response({
        "user": {"id": user.id, "name": user.first_name},
        "today": today(),
        "deadline": f"{DEADLINE_HOUR}:00", "locked": deadline_passed(), "seconds_left": seconds_to_deadline(),
        "admin_edit_days": ADMIN_EDIT_DAYS,
        "tasks": TASKS, "wake_idx": WAKE_TASK_INDEX, "book_idx": BOOK_TASK_INDEX,
        "parent": {"groups": groups} if (groups or children) else None,
        "children": children,
        "teacher_groups": await teacher_groups(request.app["bot"], user.id),
    })


def _apply_body(rep: dict, body: dict) -> dict:
    """Ilovadan kelgan vazifalar, uyg'onish vaqti va betlarni tekshirib, yozuvga qo'yadi."""
    tasks = body.get("tasks")
    if not isinstance(tasks, list) or len(tasks) != len(TASKS):
        raise ApiError("Vazifalar ro‘yxati noto‘g‘ri. Ilovani qayta oching.")
    rep["tasks"] = [bool(x) for x in tasks]

    wake = body.get("wake_time")
    if wake:
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(wake))
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            raise ApiError("Uyg‘onish vaqti noto‘g‘ri.")
        wake = f"{int(m.group(1))}:{m.group(2)}"
    rep["wake_time"] = wake or None

    pages = body.get("pages")
    if pages not in (None, ""):
        pages = _int(pages, "bet soni")
        if not 0 <= pages <= 2000:
            raise ApiError("Bet soni 0 dan 2000 gacha bo‘lishi kerak.")
    rep["pages"] = pages or None
    return rep


def _parent_day(day: str) -> str:
    if day != today():
        raise ApiError("Faqat bugungi kun uchun belgilash mumkin. O‘tgan kunlarni sinf rahbari tuzatadi.", 403)
    return day


async def api_get_report(request: web.Request):
    child = await _own_child(request, request.query.get("child_id"))
    day = _parent_day(request.query.get("day", ""))
    return web.json_response(_public(await db.get_report(child["id"], day)))


async def api_post_report(request: web.Request):
    body = await request.json()
    child = await _own_child(request, body.get("child_id"))
    day = _parent_day(str(body.get("day", "")))
    if deadline_passed():
        raise ApiError(f"Bugungi muddat soat {DEADLINE_HOUR}:00 da tugadi. O‘zgartirish kerak bo‘lsa, "
                       "sinf rahbariga murojaat qiling.", 403)
    rep = _apply_body(await db.get_report(child["id"], day), body)
    user = request["user"]
    rep["parent_name"] = " ".join(x for x in (user.first_name, user.last_name) if x)
    first_submit = False
    if body.get("submit"):
        first_submit = not rep["submitted_at"]
        rep["submitted_at"] = now_local().strftime("%H:%M")
        try:
            rep = await publish_or_queue(request.app["bot"], child, day, rep)
        except Exception:
            logging.exception("Guruhga yuborib bo'lmadi")
            rep["submitted_at"] = None if first_submit else rep["submitted_at"]
            await db.save_report(child["id"], day, rep)
            raise ApiError("Guruhga yuborib bo‘lmadi. Bot guruhda borligini tekshiring.", 502)
    await db.save_report(child["id"], day, rep)
    if first_submit:
        # kunning birinchi yuborishida — botdan shaxsiy minnatdorchilik
        try:
            group = await db.get_group(child["group_id"])
            await request.app["bot"].send_message(user.id, thanks_text(child["name"], group["title"] if group else "", rep))
        except Exception as e:
            logging.info("Minnatdorchilik xabari yetmadi: %s", e)
    return web.json_response(_public(rep))


# --- Admin (sinf rahbari): istalgan kunni tuzatish ---
async def _admin_child(request, child_id) -> dict:
    child = await db.get_child_any(_int(child_id))
    if not child:
        raise ApiError("Farzand topilmadi.", 404)
    await _teacher_group(request, child["group_id"])
    return child


def _admin_day(day: str) -> str:
    try:
        d = datetime.strptime(day, "%Y-%m-%d").date()
    except ValueError:
        raise ApiError("Sana noto‘g‘ri.")
    t = now_local().date()
    if d > t or (t - d).days > ADMIN_EDIT_DAYS:
        raise ApiError(f"Faqat oxirgi {ADMIN_EDIT_DAYS} kun ichidagi kunlarni tuzatish mumkin.")
    return day


async def api_admin_get_report(request: web.Request):
    child = await _admin_child(request, request.query.get("child_id"))
    day = _admin_day(request.query.get("day", ""))
    rep = await db.get_report(child["id"], day)
    return web.json_response({**_public(rep), "child": {"id": child["id"], "name": child["name"],
                                                        "group_title": child["group_title"]},
                              "parent_name": rep.get("parent_name")})


async def api_admin_post_report(request: web.Request):
    body = await request.json()
    child = await _admin_child(request, body.get("child_id"))
    day = _admin_day(str(body.get("day", "")))
    rep = _apply_body(await db.get_report(child["id"], day), body)
    if not rep["submitted_at"]:
        rep["submitted_at"] = now_local().strftime("%H:%M")
    try:
        # guruhda shu kungi xabar bo'lsa — yangilanadi; yangi xabar yuborilmaydi
        rep = await publish_report(request.app["bot"], child, day, rep, allow_new=False)
    except Exception:
        logging.exception("Admin tuzatishi: guruh xabarini yangilab bo'lmadi")
    await db.save_report(child["id"], day, rep)
    return web.json_response(_public(rep))


async def api_month(request: web.Request):
    child = await _own_child(request, request.query.get("child_id"))
    ym = parse_month(request.query.get("ym", ""))
    if not ym:
        raise ApiError("Oy noto‘g‘ri.")
    year, month = ym
    days = month_days(year, month)
    rows = {r["day"]: r for r in await db.month_rows(child["id"], year, month)}
    cal, full, pages = [], 0, 0
    for d in range(1, calendar.monthrange(year, month)[1] + 1):
        iso = f"{year:04d}-{month:02d}-{d:02d}"
        r = rows.get(iso)
        if d > days:
            status, pg = "future", 0
        elif r:
            ok = day_full(json.loads(r["tasks"]))
            status, pg = ("full" if ok else "part"), (r["pages"] or 0)
            full += ok
            pages += pg
        else:
            status, pg = "none", 0
        cal.append({"day": d, "day_iso": iso, "status": status, "pages": pg})
    sc = (await period_scores([child], *month_range(year, month)))[child["id"]] if days else {"pct": 0}
    # oyga tushadigan haftalar va ularning baholari
    weeks = []
    if days:
        m_start, m_end = month_range(year, month)
        grades = {g["week"]: g for g in await db.fetch(
            "SELECT week, insho, xulq FROM weekly_grades WHERE child_id=? AND week BETWEEN ? AND ?",
            child["id"], week_start(m_start).isoformat(), m_end.isoformat())}
        w = week_start(m_start)
        while w <= m_end:
            g = grades.get(w.isoformat()) or {}
            weeks.append({"week": w.isoformat(), "label": f"{_uz_day(w)} – {_uz_day(w + timedelta(days=6))}",
                          "insho": g.get("insho"), "xulq": g.get("xulq")})
            w += timedelta(days=7)
    return web.json_response({"ym": f"{year:04d}-{month:02d}", "days": days, "full": full,
                              "submitted": len(rows), "pages": pages, "pct": sc["pct"],
                              "calendar": cal, "weeks": weeks})


# --- Reyting: kunlik / haftalik / oylik / umumiy ---
UZ_MONTHS_GEN = ["", "yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust",
                 "sentabr", "oktabr", "noyabr", "dekabr"]


def _uz_day(d) -> str:
    return f"{d.day}-{UZ_MONTHS_GEN[d.month]}"


async def period_range(period: str, ym=None, group_id=None):
    """Davr chegaralari. group_id=None — butun maktab ("umumiy" uchun birinchi kun maktab bo'yicha)."""
    t = now_local().date()
    if period == "day":
        start = end = t
        label = f"Bugun, {_uz_day(t)}"
    elif period == "week":
        start, end = t - timedelta(days=t.weekday()), t
        label = f"Shu hafta, {_uz_day(start)} – {_uz_day(end)}" if start != end else f"Shu hafta, {_uz_day(t)}"
    elif period == "month":
        y, m = ym or (t.year, t.month)
        start = datetime(y, m, 1).date()
        end = min(t, datetime(y, m, calendar.monthrange(y, m)[1]).date())
        label = f"{MONTHS[m]} {y}"
    elif period == "all":
        if group_id is None:
            row = await db.fetchrow("SELECT MIN(day) AS d FROM reports WHERE submitted_at IS NOT NULL")
        else:
            row = await db.fetchrow(
                "SELECT MIN(r.day) AS d FROM reports r JOIN children c ON c.id = r.child_id "
                "WHERE c.group_id=? AND r.submitted_at IS NOT NULL", group_id)
        start = datetime.strptime(row["d"], "%Y-%m-%d").date() if row and row["d"] else t
        end = t
        label = f"Umumiy, {_uz_day(start)}dan beri"
    else:
        raise ApiError("Davr noto‘g‘ri.")
    return start, end, max(0, (end - start).days + 1), label


async def class_ranking(group_id: int, period: str, ym=None, highlight=None) -> dict:
    """period: day | week | month | all. Foiz: kunlik — bugungi vazifalar ulushi;
    qolganlari — period_scores (har vazifa ulushi + haftalik insho va xulq)."""
    start, end, days, label = await period_range(period, ym, group_id)
    kids = await db.group_children(group_id)
    sc = await period_scores(kids, start, end) if period != "day" else {}
    rows = await db.fetch(
        "SELECT r.child_id, r.tasks, r.pages FROM reports r JOIN children c ON c.id = r.child_id "
        "WHERE c.group_id=? AND r.day BETWEEN ? AND ? AND r.submitted_at IS NOT NULL",
        group_id, start.isoformat(), end.isoformat())
    stat: dict = {}
    for r in rows:
        stored = [bool(x) for x in json.loads(r["tasks"])][: len(TASKS)]
        st = stat.setdefault(r["child_id"], {"full": 0, "submitted": 0, "pages": 0, "done": 0, "of": len(TASKS)})
        st["submitted"] += 1
        st["full"] += day_full(stored)
        st["done"] += sum(stored)
        st["of"] = len(stored) or len(TASKS)
        st["pages"] += r["pages"] or 0
    items = []
    for c in kids:
        st = stat.get(c["id"], {"full": 0, "submitted": 0, "pages": 0, "done": 0, "of": len(TASKS)})
        pct = percent(st["done"], st["of"]) if period == "day" else sc[c["id"]]["pct"]
        extra = {k: sc[c["id"]][k] for k in WEEKLY_ITEMS} if period != "day" else {k: None for k in WEEKLY_ITEMS}
        items.append({"id": c["id"], "name": c["name"], "pct": pct, **st, **extra})
    items.sort(key=lambda x: (-x["pct"], -x["pages"], x["name"]))
    out, place, prev = [], 0, None
    for i, x in enumerate(items, 1):
        if (x["pct"], x["pages"]) != prev:   # teng natija — teng o'rin
            place, prev = i, (x["pct"], x["pages"])
        out.append({"place": place, "name": x["name"], "pct": x["pct"], "full": x["full"],
                    "submitted": x["submitted"], "done": x["done"], "pages": x["pages"],
                    "insho": x["insho"], "xulq": x["xulq"], "me": x["id"] == highlight})
    mine = next((x for x in out if x["me"]), None)
    group = await db.get_group(group_id)
    return {"period": period, "label": label, "days": days, "total": len(out),
            "avg": round(sum(x["pct"] for x in out) / len(out)) if out else 0,
            "pages": sum(x["pages"] for x in out), "group_title": group["title"] if group else "",
            "place": mine["place"] if mine else None, "list": out}


def _hm(minutes: float) -> str:
    m = int(round(minutes))
    return f"{m // 60}:{m % 60:02d}"


def _leaders(items: list, key, reverse=True, top=3, show_max=5):
    """Eng yaxshilar: birinchi `top` o'rin va ular bilan teng natijalilar (ko'pi bilan show_max)."""
    items = sorted(items, key=lambda x: (-key(x) if reverse else key(x), x["name"]))
    if not items:
        return [], 0
    cut = key(items[min(top, len(items)) - 1])
    tied = [x for x in items if (key(x) >= cut if reverse else key(x) <= cut)]
    return tied[:show_max], max(0, len(tied) - show_max)


async def school_stats(period: str, ym=None, my_groups=(), my_children=()) -> dict:
    start, end, days, label = await period_range(period, ym)
    groups = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    kids = [c for c in await db.fetch("SELECT id, name, group_id FROM children") if c["group_id"] in groups]
    rows = await db.fetch(
        "SELECT child_id, tasks, pages, wake_time FROM reports WHERE day BETWEEN ? AND ? AND submitted_at IS NOT NULL",
        start.isoformat(), end.isoformat())
    n = len(TASKS)
    st = {c["id"]: {"full": 0, "submitted": 0, "done": 0, "of": n, "pages": 0, "wakes": [],
                    "tdone": [0] * n, "tdays": [0] * n} for c in kids}
    for r in rows:
        s_ = st.get(r["child_id"])
        if s_ is None:
            continue
        stored = [bool(x) for x in json.loads(r["tasks"])][:n]
        s_["submitted"] += 1
        s_["full"] += day_full(stored)
        s_["done"] += sum(stored)
        s_["of"] = len(stored) or n
        s_["pages"] += r["pages"] or 0
        for i, v in enumerate(stored):
            s_["tdays"][i] += 1
            s_["tdone"][i] += v
        if r["wake_time"]:
            h, m = r["wake_time"].split(":")
            s_["wakes"].append(int(h) * 60 + int(m))

    sc = await period_scores(kids, start, end) if period != "day" else {}
    pupils = []
    for c in kids:
        s_ = st[c["id"]]
        pct = percent(s_["done"], s_["of"]) if period == "day" else sc[c["id"]]["pct"]
        pupils.append({"id": c["id"], "name": c["name"], "group_id": c["group_id"], "cls": groups[c["group_id"]],
                       "pct": pct, "me": c["id"] in my_children, **s_})

    classes = []
    for gid, title in groups.items():
        ps = [p for p in pupils if p["group_id"] == gid]
        if not ps:
            continue
        trate = []
        for i in range(n):
            td = sum(p["tdays"][i] for p in ps)
            trate.append(percent(sum(p["tdone"][i] for p in ps), td) if td else None)
        classes.append({"id": gid, "title": title, "pupils": len(ps),
                        "active": sum(1 for p in ps if p["submitted"]),
                        "avg": round(sum(p["pct"] for p in ps) / len(ps)),
                        "pages": sum(p["pages"] for p in ps), "me": gid in my_groups, "trate": trate})
    classes.sort(key=lambda c: (-c["avg"], -c["active"], c["title"]))
    place, prev = 0, None
    for i, c in enumerate(classes, 1):
        if (c["avg"], c["active"]) != prev:
            place, prev = i, (c["avg"], c["active"])
        c["place"] = place

    def pub(p, value):
        return {"name": p["name"], "cls": p["cls"], "value": value, "me": p["me"]}

    tasks_out = []
    min_wakes = 1 if days <= 7 else 5
    for i, title in enumerate(TASKS):
        rated = [c for c in classes if c["trate"][i] is not None]
        best_pct = max((c["trate"][i] for c in rated), default=None)
        best_titles = [c["title"] for c in rated if c["trate"][i] == best_pct] if best_pct else []
        did = sum(1 for p in pupils if p["tdone"][i])
        item = {"i": i, "title": title, "did": did,
                # teng natijali sinflarning hammasi (adolatli bo'lishi uchun)
                "best_class": {"titles": best_titles, "pct": best_pct} if best_titles else None,
                "kind": "count", "leaders": [], "more": 0, "note": ""}
        if i == WAKE_TASK_INDEX:
            ws = [dict(p, _w=sum(p["wakes"]) / len(p["wakes"])) for p in pupils if len(p["wakes"]) >= min_wakes]
            top, more = _leaders(ws, key=lambda x: x["_w"], reverse=False)
            item.update(kind="wake", leaders=[pub(p, _hm(p["_w"])) for p in top], more=more,
                        note="eng erta uyg‘onganlar" + ("" if days <= 1 else " (o‘rtacha vaqt)"))
        elif i == BOOK_TASK_INDEX:
            top, more = _leaders([p for p in pupils if p["pages"]], key=lambda x: x["pages"])
            item.update(kind="book", leaders=[pub(p, f"{p['pages']} bet") for p in top], more=more,
                        note="eng ko‘p o‘qiganlar")
        elif period != "day":
            top, more = _leaders([p for p in pupils if p["tdone"][i]], key=lambda x: x["tdone"][i])
            item.update(leaders=[pub(p, f"{p['tdone'][i]} kun") for p in top], more=more,
                        note="eng ko‘p kun bajarganlar")
        tasks_out.append(item)

    best = sorted((p for p in pupils if p["submitted"]), key=lambda x: (-x["pct"], -x["pages"], x["name"]))[:10]

    # --- Sizning holatingiz: o'z sinflari va farzandlarining maktabdagi o'rni (faqat so'ragan odamga) ---
    def ranks(items, key):
        """Teng natija — teng o'rin. {id: o'rin}"""
        out, place, prev = {}, 0, object()
        for j, x in enumerate(sorted(items, key=key), 1):
            k = key(x)[:-1] if isinstance(key(x), tuple) else key(x)
            if k != prev:
                place, prev = j, k
            out[x["id"]] = place
        return out
    overall = ranks(pupils, lambda x: (-x["pct"], -x["pages"], x["name"]))
    woken = [dict(p, _w=sum(p["wakes"]) / len(p["wakes"])) for p in pupils if len(p["wakes"]) >= min_wakes]
    wake_rank = ranks(woken, lambda x: (round(x["_w"]), x["name"]))
    wake_val = {p["id"]: p["_w"] for p in woken}
    readers = [p for p in pupils if p["pages"]]
    read_rank = ranks(readers, lambda x: (-x["pages"], x["name"]))
    my_kids = []
    for p in pupils:
        if not p["me"]:
            continue
        cls = next(c for c in classes if c["id"] == p["group_id"])
        my_kids.append({
            "name": p["name"], "cls": p["cls"], "place": overall[p["id"]], "total": len(pupils),
            "pct": p["pct"], "submitted": p["submitted"], "full": p["full"],
            "done": p["done"], "of": p["of"],
            "wake": _hm(wake_val[p["id"]]) if p["id"] in wake_val else None,
            "wake_place": wake_rank.get(p["id"]), "wake_total": len(woken),
            "pages": p["pages"], "pages_place": read_rank.get(p["id"]), "pages_total": len(readers),
            "class_place": cls["place"], "class_place_in": None,
        })
        # sinf ichidagi o'rni
        mates = [q for q in pupils if q["group_id"] == p["group_id"]]
        my_kids[-1]["class_place_in"] = ranks(mates, lambda x: (-x["pct"], -x["pages"], x["name"]))[p["id"]]
        my_kids[-1]["class_size"] = len(mates)
    my_classes = [{k: c[k] for k in ("place", "title", "pupils", "active", "avg", "pages")}
                  for c in classes if c["me"]]
    return {
        "period": period, "label": label, "days": days,
        "totals": {"pupils": len(pupils), "classes": len(classes),
                   "active": sum(1 for p in pupils if p["submitted"]),
                   "avg": round(sum(p["pct"] for p in pupils) / len(pupils)) if pupils else 0,
                   "pages": sum(p["pages"] for p in pupils)},
        "classes": [{k: c[k] for k in ("place", "title", "pupils", "active", "avg", "pages", "me")} for c in classes],
        "top": [{"place": j + 1, "name": p["name"], "cls": p["cls"], "pct": p["pct"], "pages": p["pages"],
                 "me": p["me"]} for j, p in enumerate(best)],
        "tasks": tasks_out,
        "mine": {"classes": my_classes, "children": sorted(my_kids, key=lambda k: k["name"]), "classes_total": len(classes)},
    }


# ---------------------------- Dars jadvali ----------------------------
def school_year(d=None) -> str:
    """O'quv yili: sentabrdan avgustgacha. 2026-10 -> '2026–2027'."""
    d = d or now_local().date()
    y = d.year if d.month >= 9 else d.year - 1
    return f"{y}–{y + 1}"


def _hhmm(v, what):
    if v in (None, ""):
        return None
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(v).strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ApiError(f"{what} noto‘g‘ri: {v}")
    return f"{int(m.group(1))}:{m.group(2)}"


def _clean_text(v, limit):
    return " ".join(str(v or "").split())[:limit]


def clean_timetable(data) -> dict:
    """Ilovadan kelgan jadvalni tekshiradi va tozalaydi."""
    if not isinstance(data, dict):
        raise ApiError("Jadval noto‘g‘ri.")
    bells = []
    for i, b in enumerate((data.get("bells") or [])[:TT_MAX_LESSONS]):
        b = b if isinstance(b, dict) else {}
        start, end = _hhmm(b.get("start"), f"{i + 1}-dars boshlanishi"), _hhmm(b.get("end"), f"{i + 1}-dars tugashi")
        bells.append({"start": start, "end": end})
    days = []
    raw_days = data.get("days") or []
    for di in range(TT_DAYS):
        lessons = raw_days[di] if di < len(raw_days) and isinstance(raw_days[di], list) else []
        out = []
        for li, l in enumerate(lessons[:TT_MAX_LESSONS]):
            l = l if isinstance(l, dict) else {}
            subject = _clean_text(l.get("subject"), 50)
            teachers = [t for t in (_clean_text(x, 60) for x in (l.get("teachers") or [])) if t]
            if len(teachers) > TT_MAX_TEACHERS:
                raise ApiError(f"Bir fanga ko‘pi bilan {TT_MAX_TEACHERS} ta ustoz kiritiladi.")
            room = _clean_text(l.get("room"), 20)
            out.append({"subject": subject, "teachers": teachers, "room": room} if subject else None)
        while out and out[-1] is None:      # oxiridagi bo'sh darslar kerak emas
            out.pop()
        days.append(out)
    week = 6 if data.get("week") == 6 else 5   # sukut bo'yicha 5 kunlik (shanbasiz); admin shanbani yoqishi mumkin
    if week == 5:
        days[5] = []
    lunch = None
    raw_l = data.get("lunch")
    if isinstance(raw_l, dict) and raw_l.get("enabled"):
        after = _int(raw_l.get("after"), "tushlik o‘rni")
        if not 1 <= after <= TT_MAX_LESSONS:
            raise ApiError(f"Tushlik 1- va {TT_MAX_LESSONS}-darslar oralig‘ida bo‘lishi kerak.")
        lunch = {"enabled": True, "after": after,
                 "start": _hhmm(raw_l.get("start"), "Tushlik boshlanishi"),
                 "end": _hhmm(raw_l.get("end"), "Tushlik tugashi")}
    return {"week": week, "bells": bells, "days": days, "lunch": lunch}


async def _timetable_access(request, group_id) -> tuple:
    """(guruh_id, tahrirlay oladimi). Ota-ona — farzandi shu sinfda yoki shu guruhga ulangan; admin — tahrirlaydi."""
    gid = _int(group_id, "guruh")
    user = request["user"]
    admin = any(g["id"] == gid for g in await teacher_groups(request.app["bot"], user.id))
    if admin:
        return gid, True
    linked = any(g["id"] == gid for g in await db.parent_groups(user.id)) or \
        any(k["group_id"] == gid for k in await db.children_of(user.id))
    if not linked:
        raise ApiError("Bu sinf jadvalini ko‘rish uchun shu guruhga ulaning.", 403)
    return gid, False


async def api_timetable_groups(request: web.Request):
    """Foydalanuvchi ko'ra oladigan sinflar ro'yxati (jadval bo'limi uchun)."""
    user = request["user"]
    teach = await teacher_groups(request.app["bot"], user.id)
    seen, out = set(), []
    for g in teach:
        out.append({"id": g["id"], "title": g["title"], "can_edit": True}); seen.add(g["id"])
    for k in await db.children_of(user.id):
        if k["group_id"] not in seen:
            out.append({"id": k["group_id"], "title": k["group_title"], "can_edit": False}); seen.add(k["group_id"])
    for g in await db.parent_groups(user.id):
        if g["id"] not in seen:
            out.append({"id": g["id"], "title": g["title"], "can_edit": False}); seen.add(g["id"])
    return web.json_response({"groups": out, "year": school_year(), "weekday": now_local().weekday(),
                              "max_lessons": TT_MAX_LESSONS, "max_teachers": TT_MAX_TEACHERS, "days": TT_DAYS})


async def api_timetable_get(request: web.Request):
    gid, can_edit = await _timetable_access(request, request.query.get("group_id"))
    row = await db.fetchrow("SELECT * FROM timetable WHERE group_id=?", gid)
    group = await db.get_group(gid)
    data = json.loads(row["data"]) if row else {"week": 5, "bells": [], "days": [[] for _ in range(TT_DAYS)], "lunch": None}
    data["week"] = 6 if data.get("week") == 6 else 5
    data.setdefault("lunch", None)
    return web.json_response({"group_id": gid, "title": group["title"] if group else "", "can_edit": can_edit,
                              "year": (row or {}).get("year") or school_year(), "data": data,
                              "updated_at": (row or {}).get("updated_at"), "updated_by": (row or {}).get("updated_by")})


async def api_timetable_save(request: web.Request):
    body = await request.json()
    gid, can_edit = await _timetable_access(request, body.get("group_id"))
    if not can_edit:
        raise ApiError("Jadvalni faqat guruh admini o‘zgartira oladi.", 403)
    data = clean_timetable(body.get("data"))
    user = request["user"]
    who = " ".join(x for x in (user.first_name, user.last_name) if x)
    when = now_local().strftime("%d.%m.%Y %H:%M")
    year = school_year()
    await db.execute(
        "INSERT INTO timetable(group_id, data, year, updated_at, updated_by) VALUES(?, ?, ?, ?, ?) "
        "ON CONFLICT(group_id) DO UPDATE SET data=excluded.data, year=excluded.year, "
        "updated_at=excluded.updated_at, updated_by=excluded.updated_by",
        gid, json.dumps(data, ensure_ascii=False), year, when, who)
    return web.json_response({"ok": True, "data": data, "year": year, "updated_at": when, "updated_by": who})


async def api_school(request: web.Request):
    """Butun maktab bo'yicha solishtiruv — guruhga ulangan har bir ota-ona va o'qituvchiga ochiq."""
    user = request["user"]
    pg = [g["id"] for g in await db.parent_groups(user.id)]
    kids = await db.children_of(user.id)
    tg_ = [g["id"] for g in await teacher_groups(request.app["bot"], user.id)]
    if not (pg or kids or tg_):
        raise ApiError("Maktab bo‘limini ko‘rish uchun avval guruhdagi «Vazifalarni belgilash» tugmasini bosing.", 403)
    period = request.query.get("period", "week")
    ym = parse_month(request.query.get("ym", "")) if request.query.get("ym") else None
    my_groups = set(pg) | set(tg_) | {k["group_id"] for k in kids}
    return web.json_response(await school_stats(period, ym, my_groups, {k["id"] for k in kids}))


async def api_rank(request: web.Request):
    """Ota-ona: child_id bilan (o'z farzandi belgilanadi). Admin: group_id bilan."""
    period = request.query.get("period", "month")
    ym = parse_month(request.query.get("ym", "")) if request.query.get("ym") else None
    if request.query.get("child_id"):
        child = await _own_child(request, request.query.get("child_id"))
        return web.json_response(await class_ranking(child["group_id"], period, ym, highlight=child["id"]))
    gid = await _teacher_group(request, request.query.get("group_id"))
    return web.json_response(await class_ranking(gid, period, ym))


async def api_add_child(request: web.Request):
    body = await request.json()
    name = " ".join(str(body.get("name", "")).split())
    if not 2 <= len(name) <= 60:
        raise ApiError("Familiya va ismni yozing (2–60 belgi).")
    gid = await _parent_group(request, body.get("group_id"))
    child = await db.add_child(request["user"].id, gid, name)
    group = await db.get_group(gid)
    return web.json_response({**child, "group_title": group["title"]})


async def _parent_group(request, group_id) -> int:
    """Ota-ona ulangan guruhlardan birini tekshiradi."""
    groups = await db.parent_groups(request["user"].id)
    if not groups:
        raise ApiError("Avval maktab guruhidagi «Vazifalarni belgilash» tugmasini bosing.")
    if group_id in (None, "") and len(groups) == 1:
        return groups[0]["id"]
    gid = _int(group_id, "guruh")
    if not any(g["id"] == gid for g in groups):
        raise ApiError("Bu guruhga ulanmagansiz. Avval shu guruhdagi «Vazifalarni belgilash» tugmasini bosing.")
    return gid


async def api_move_child(request: web.Request):
    child = await _own_child(request, request.match_info["child_id"])
    body = await request.json()
    gid = await _parent_group(request, body.get("group_id"))
    await db.move_child(child["id"], request["user"].id, gid)
    group = await db.get_group(gid)
    return web.json_response({"id": child["id"], "name": child["name"], "group_id": gid, "group_title": group["title"]})


async def api_delete_child(request: web.Request):
    await _own_child(request, request.match_info["child_id"])
    await db.delete_child(int(request.match_info["child_id"]), request["user"].id)
    return web.json_response({"ok": True})


async def _teacher_group(request, group_id) -> int:
    gid = _int(group_id, "guruh")
    groups = await teacher_groups(request.app["bot"], request["user"].id)
    if not any(g["id"] == gid for g in groups):
        raise ApiError("Bu bo‘lim faqat guruh adminlari uchun.", 403)
    return gid


async def api_class(request: web.Request):
    gid = await _teacher_group(request, request.query.get("group_id"))
    ym = parse_month(request.query.get("ym", "")) or (now_local().year, now_local().month)
    day = today()
    items = []
    for c in await db.group_children(gid):
        rep = await db.get_report(c["id"], day)
        items.append({"id": c["id"], "name": c["name"], "submitted": bool(rep["submitted_at"]),
                      "done": sum(rep["tasks"]), "total": len(TASKS), "pages": rep["pages"] or 0})
    items.sort(key=lambda x: (not x["submitted"], x["name"]))
    return web.json_response({
        "today": {"total": len(items), "submitted": sum(x["submitted"] for x in items), "list": items},
        "month": await class_month(gid, *ym),
    })


# --- Haftalik baholar: insho va xulq (faqat sinf rahbari; muddatsiz tahrirlanadi) ---
def _parse_week(v) -> "date":
    try:
        d = datetime.strptime(str(v or ""), "%Y-%m-%d").date()
    except ValueError:
        d = now_local().date()
    w = week_start(d)
    if w > week_start(now_local().date()):
        raise ApiError("Kelajakdagi haftaga baho qo‘yib bo‘lmaydi.")
    return w


async def api_grades_get(request: web.Request):
    gid = await _teacher_group(request, request.query.get("group_id"))
    w = _parse_week(request.query.get("week"))
    grades = {g["child_id"]: g for g in await db.fetch(
        "SELECT g.child_id, g.insho, g.xulq FROM weekly_grades g JOIN children c ON c.id = g.child_id "
        "WHERE c.group_id=? AND g.week=?", gid, w.isoformat())}
    kids = [{"id": c["id"], "name": c["name"],
             "insho": (grades.get(c["id"]) or {}).get("insho"), "xulq": (grades.get(c["id"]) or {}).get("xulq")}
            for c in await db.group_children(gid)]
    cur = week_start(now_local().date())
    return web.json_response({
        "week": w.isoformat(), "label": f"{_uz_day(w)} – {_uz_day(w + timedelta(days=6))}",
        "is_current": w == cur, "prev": (w - timedelta(days=7)).isoformat(),
        "next": (w + timedelta(days=7)).isoformat() if w < cur else None,
        "items": WEEKLY_ITEMS, "xulq_note": XULQ_NOTE, "children": kids})


async def api_grades_save(request: web.Request):
    body = await request.json()
    gid = await _teacher_group(request, body.get("group_id"))
    w = _parse_week(body.get("week"))
    own = {c["id"] for c in await db.group_children(gid)}
    user = request["user"]
    who = " ".join(x for x in (user.first_name, user.last_name) if x)
    when = now_local().strftime("%d.%m.%Y %H:%M")
    rows = body.get("grades")
    if not isinstance(rows, list):
        raise ApiError("Baholar ro‘yxati noto‘g‘ri.")
    saved = 0
    for g in rows:
        cid = _int((g or {}).get("child_id"), "o‘quvchi")
        if cid not in own:
            raise ApiError("O‘quvchi bu sinfda emas.", 403)
        vals = {}
        for item, title in WEEKLY_ITEMS.items():
            v = g.get(item)
            if v in (None, ""):
                vals[item] = None
                continue
            v = _int(v, f"{title.lower()} bali")
            if not 0 <= v <= 100:
                raise ApiError(f"{title} bali 0 dan 100 gacha bo‘lishi kerak.")
            vals[item] = v
        if vals["insho"] is None and vals["xulq"] is None:
            await db.execute("DELETE FROM weekly_grades WHERE child_id=? AND week=?", cid, w.isoformat())
            continue
        await db.execute(
            "INSERT INTO weekly_grades(child_id, week, insho, xulq, updated_at, updated_by) VALUES(?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(child_id, week) DO UPDATE SET insho=excluded.insho, xulq=excluded.xulq, "
            "updated_at=excluded.updated_at, updated_by=excluded.updated_by",
            cid, w.isoformat(), vals["insho"], vals["xulq"], when, who)
        saved += 1
    return web.json_response({"ok": True, "saved": saved, "week": w.isoformat()})


async def api_send_month(request: web.Request):
    body = await request.json()
    gid = await _teacher_group(request, body.get("group_id"))
    ym = parse_month(str(body.get("ym", "")))
    if not ym or month_days(*ym) == 0:
        raise ApiError("Oy noto‘g‘ri.")
    await send_long(request.app["bot"], gid, await format_month_report(gid, *ym))
    return web.json_response({"ok": True})


async def page_app(request: web.Request):
    return web.FileResponse(WEBAPP_DIR / "index.html", headers={"Cache-Control": "no-cache"})


async def page_health(request: web.Request):
    return web.Response(text="ok")


def build_web_app(bot: Bot) -> web.Application:
    app = web.Application(middlewares=[api_middleware], client_max_size=64 * 1024)
    app["bot"] = bot
    async def root(request):
        raise web.HTTPFound("/app")
    app.router.add_get("/", root)
    app.router.add_get("/app", page_app)
    app.router.add_get("/health", page_health)
    app.router.add_get("/api/me", api_me)
    app.router.add_get("/api/report", api_get_report)
    app.router.add_post("/api/report", api_post_report)
    app.router.add_get("/api/month", api_month)
    app.router.add_post("/api/children", api_add_child)
    app.router.add_delete("/api/children/{child_id}", api_delete_child)
    app.router.add_patch("/api/children/{child_id}", api_move_child)
    app.router.add_get("/api/class", api_class)
    app.router.add_post("/api/class/send_month", api_send_month)
    app.router.add_get("/api/rank", api_rank)
    app.router.add_get("/api/grades", api_grades_get)
    app.router.add_post("/api/grades", api_grades_save)
    app.router.add_get("/api/school", api_school)
    app.router.add_get("/api/timetable/groups", api_timetable_groups)
    app.router.add_get("/api/timetable", api_timetable_get)
    app.router.add_post("/api/timetable", api_timetable_save)
    app.router.add_get("/api/admin/report", api_admin_get_report)
    app.router.add_post("/api/admin/report", api_admin_post_report)
    return app


# ---------------------------- Ishga tushirish ----------------------------
async def on_startup(bot: Bot, dispatcher: Dispatcher):
    await db.connect()
    asyncio.create_task(scheduler_loop(bot))
    if BASE_URL:
        await bot.set_webhook(f"{BASE_URL}/webhook", secret_token=WEBHOOK_SECRET,
                              allowed_updates=dispatcher.resolve_used_update_types())
        await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(
            text="Ochish", web_app=WebAppInfo(url=f"{BASE_URL}/app")))
        logging.info("Webhook o'rnatildi: %s/webhook", BASE_URL)
    logging.info("Bot ishga tushdi")


async def on_shutdown():
    await db.close()
    logging.info("Bot to'xtadi")


def main():
    if not BOT_TOKEN:
        raise SystemExit("BOT_TOKEN topilmadi. .env faylga (yoki serverda Environment bo'limiga) BOT_TOKEN=... yozing.")
    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)
    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)
    app = build_web_app(bot)

    if BASE_URL:
        # Server rejimi: Telegram yangiliklarni webhook orqali yuboradi
        SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=WEBHOOK_SECRET).register(app, path="/webhook")
        setup_application(app, dp, bot=bot)
        web.run_app(app, host="0.0.0.0", port=PORT)
    else:
        # Kompyuter rejimi: polling + ilova namunasi http://localhost:PORT/app
        async def run():
            await bot.delete_webhook()
            runner = web.AppRunner(app)
            await runner.setup()
            await web.TCPSite(runner, "127.0.0.1", PORT).start()
            logging.info("Ilova namunasi: http://localhost:%s/app", PORT)
            await dp.start_polling(bot)
        asyncio.run(run())


if __name__ == "__main__":
    main()
