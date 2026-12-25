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
import functools
import hashlib
import html
import json
import logging
import os
import re
import sys
import time
from contextvars import ContextVar
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from aiohttp import web
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatType, ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, MenuButtonWebApp, Message,
                           ReplyKeyboardMarkup, WebAppInfo)
from aiogram.utils.web_app import safe_parse_webapp_init_data
from aiogram.webhook.aiohttp_server import SimpleRequestHandler

TOKEN = (os.getenv("FAMILY_BOT_TOKEN") or "").strip()
DATABASE_URL = (os.getenv("FAMILY_DATABASE_URL") or "").strip()
FAMILY_IDS = [int(x) for x in re.findall(r"\d+", os.getenv("FAMILY_IDS") or "")][:2]          # er-xotin
# Menejer alohida odam bo'lishi ham, er-xotindan biri bo'lishi ham mumkin (o'sha holda — a'zo + Menejer huquqlari)
MANAGER_IDS = list(dict.fromkeys(int(x) for x in re.findall(r"\d+", os.getenv("FAMILY_MANAGER_IDS") or "")))[:3]
ALL_IDS = list(dict.fromkeys(FAMILY_IDS + MANAGER_IDS))
COUPLE_IDS = list(FAMILY_IDS)          # er-xotin (FAMILY_IDS — shaxsiy bo'limlari bor hamma a'zo: er-xotin + qarindoshlar)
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
try:
    import kurs_sync
except ImportError:          # fayl serverga tushmagan bo‘lsa ham bot ishlayveradi
    kurs_sync = None

# ⚡ Indekslar: so'rovlar jadvalni boshidan oxirigacha o'qimasin (Neon'da har bir so'rov tarmoq orqali — tezlik muhim)
INDEXES = (("ix_tasks_owner", "tasks(owner_id)"), ("ix_done_day", "done(day)"), ("ix_skips_day", "skips(day)"),
           ("ix_coins_user_d", "kurs_coins(user_id, d)"), ("ix_coins_user_ref", "kurs_coins(user_id, ref)"),
           ("ix_kprog_user", "kurs_prog(user_id, course)"), ("ix_kmist_user", "kurs_mist(user_id, course)"), ("ix_kchat_user", "kurs_chat(user_id, course)"),
           ("ix_bsess_user_day", "book_session(user_id, day)"), ("ix_books_user", "books(user_id)"), ("ix_booklog_day", "book_log(day)"),
           ("ix_exp_day", "expenses(day)"), ("ix_quran_user_day", "quran_log(user_id, day)"), ("ix_qazo_user_day", "qazo_mark(user_id, day)"),
           ("ix_fasts_user_day", "fasts(user_id, day)"), ("ix_hifzlog_user_day", "hifz_log(user_id, day)"), ("ix_wtasks_user", "work_tasks(user_id)"),
           ("ix_wfocus_user_day", "work_focus(user_id, day)"), ("ix_bqtry_user", "book_quiz_try(user_id, book)"), ("ix_lsrs_user_due", "lugat_srs(user_id, due)"),
           ("ix_duel_course", "kurs_duel_match(course, state)"), ("ix_audit_at", "audit(at)"), ("ix_rlog_recipe", "recipe_log(recipe_id)"),
           ("ix_clog_contact", "contact_log(contact_id)"), ("ix_bquotes_book", "book_quotes(book_id)"), ("ix_excused_user", "excused(user_id)"))
MIGRATE = (("expenses", "area TEXT"), ("expenses", "private INTEGER"), ("tasks", "private INTEGER"), ("books", "rating INTEGER"),
           ("books", "summary TEXT"), ("goals", "kind TEXT"), ("fdates", "private INTEGER"),
           ("work_tasks", "checklist TEXT"), ("work_tasks", "est INTEGER"), ("work_tasks", "repeat TEXT"), ("work_tasks", "top TEXT"),
           ("work_tasks", "waiting TEXT"), ("work_tasks", "scope TEXT"), ("books", "private INTEGER"), ("spirit_log", "qazo_rak INTEGER"),
           ("books", "fmt TEXT"), ("library", "returned TEXT"), ("books", "link TEXT"), ("work_tasks", "rem TEXT"))       # 🔗 link — Mutolaa sahifasi       # 🎧 fmt='audio' — pages/current/book_log.page daqiqada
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
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS app_seen (user_id BIGINT PRIMARY KEY, at TEXT);
CREATE TABLE IF NOT EXISTS app_time (user_id BIGINT NOT NULL, day TEXT NOT NULL, section TEXT NOT NULL, secs INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (user_id, day, section));
CREATE TABLE IF NOT EXISTS kurs_wcard (user_id BIGINT NOT NULL, course TEXT NOT NULL, k TEXT NOT NULL, wrong TEXT NOT NULL, rightv TEXT NOT NULL, why TEXT, cat TEXT,
  box INTEGER NOT NULL DEFAULT 0, due TEXT NOT NULL, created TEXT, source TEXT, PRIMARY KEY (user_id, course, k));
CREATE TABLE IF NOT EXISTS habits (id {pk}, title TEXT NOT NULL, icon TEXT, period TEXT NOT NULL, target INTEGER NOT NULL, unit TEXT,
  scope TEXT NOT NULL, excusable INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1, sort INTEGER NOT NULL DEFAULT 0, created_at TEXT);
CREATE TABLE IF NOT EXISTS habit_log (habit_id INTEGER NOT NULL, user_id BIGINT NOT NULL, pkey TEXT NOT NULL, cnt INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (habit_id, user_id, pkey));
CREATE TABLE IF NOT EXISTS excused (id {pk}, user_id BIGINT NOT NULL, d_from TEXT NOT NULL, d_to TEXT NOT NULL, note TEXT, created_by BIGINT, created_at TEXT);
CREATE TABLE IF NOT EXISTS expenses (id {pk}, user_id BIGINT, amount BIGINT NOT NULL, category TEXT NOT NULL, method TEXT NOT NULL, title TEXT,
  day TEXT NOT NULL, shop_id INTEGER, created_by BIGINT, created_at TEXT);
CREATE TABLE IF NOT EXISTS quran_log (id {pk}, user_id BIGINT NOT NULL, day TEXT NOT NULL, p_from INTEGER NOT NULL, p_to INTEGER NOT NULL,
  pages INTEGER NOT NULL, created_by BIGINT, created_at TEXT);
CREATE TABLE IF NOT EXISTS qazo_mark (user_id BIGINT NOT NULL, day TEXT NOT NULL, prayer TEXT NOT NULL, marked_on TEXT NOT NULL,
  marked_by BIGINT, PRIMARY KEY (user_id, day, prayer));
CREATE TABLE IF NOT EXISTS fasts (user_id BIGINT NOT NULL, day TEXT NOT NULL, kind TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'kept',
  created_by BIGINT, PRIMARY KEY (user_id, day));
CREATE TABLE IF NOT EXISTS hifz (user_id BIGINT NOT NULL, surah INTEGER NOT NULL, status TEXT NOT NULL, ayahs INTEGER, started TEXT, done_on TEXT,
  level INTEGER, next_rev TEXT, last_rev TEXT, reviews INTEGER, PRIMARY KEY (user_id, surah));
CREATE TABLE IF NOT EXISTS hifz_log (user_id BIGINT NOT NULL, day TEXT NOT NULL, surah INTEGER NOT NULL, kind TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fdates (id {pk}, title TEXT NOT NULL, kind TEXT NOT NULL, month INTEGER, day INTEGER, year INTEGER, every_days INTEGER,
  last_done TEXT, remind_before INTEGER, created_by BIGINT, created_at TEXT);
CREATE TABLE IF NOT EXISTS book_quotes (id {pk}, book_id INTEGER NOT NULL, text TEXT NOT NULL, page INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS prayer_log (user_id BIGINT NOT NULL, day TEXT NOT NULL, prayer TEXT NOT NULL, status TEXT NOT NULL, at TEXT,
  PRIMARY KEY (user_id, day, prayer));
CREATE TABLE IF NOT EXISTS qazo_done (user_id BIGINT NOT NULL, day TEXT NOT NULL, prayer TEXT NOT NULL, cnt INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (user_id, day, prayer));
CREATE TABLE IF NOT EXISTS work_tasks (id {pk}, user_id BIGINT NOT NULL, title TEXT NOT NULL, note TEXT, project TEXT, quad INTEGER, due TEXT,
  due_time TEXT, status TEXT NOT NULL DEFAULT 'todo', created_at TEXT, done_at TEXT);
CREATE TABLE IF NOT EXISTS work_focus (id {pk}, user_id BIGINT NOT NULL, day TEXT NOT NULL, minutes INTEGER NOT NULL, task_id INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS work_notes (user_id BIGINT NOT NULL, day TEXT NOT NULL, done TEXT, learned TEXT, plan TEXT, PRIMARY KEY (user_id, day));
CREATE TABLE IF NOT EXISTS contacts (id {pk}, name TEXT NOT NULL, phone TEXT NOT NULL, phone2 TEXT, tg TEXT, soha TEXT NOT NULL, spec TEXT,
  place TEXT, price TEXT, note TEXT, rating INTEGER, private INTEGER, created_by BIGINT, created_at TEXT);
CREATE TABLE IF NOT EXISTS contact_log (id {pk}, contact_id INTEGER NOT NULL, day TEXT NOT NULL, note TEXT, amount BIGINT, by_id BIGINT,
  created_at TEXT, expense_id INTEGER);
CREATE TABLE IF NOT EXISTS audit (id {pk}, at TEXT NOT NULL, by_id BIGINT, action TEXT NOT NULL, entity TEXT NOT NULL, entity_id INTEGER,
  title TEXT, data TEXT, private INTEGER NOT NULL DEFAULT 0, restored TEXT);
CREATE TABLE IF NOT EXISTS recipes (id {pk}, title TEXT NOT NULL, cat TEXT NOT NULL, prep INTEGER, cook INTEGER, serv INTEGER, diff INTEGER, tags TEXT,
  ingredients TEXT, steps TEXT, source TEXT, note TEXT, photo TEXT, created_by BIGINT, created_at TEXT, seed INTEGER NOT NULL DEFAULT 0, pos INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS recipe_log (id {pk}, recipe_id INTEGER NOT NULL, day TEXT NOT NULL, by_id BIGINT, rating INTEGER, note TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS meal_plan (day TEXT NOT NULL, slot TEXT NOT NULL, recipe_id INTEGER NOT NULL, note TEXT, by_id BIGINT, PRIMARY KEY (day, slot));
CREATE TABLE IF NOT EXISTS library (id {pk}, list TEXT NOT NULL, title TEXT NOT NULL, author TEXT, pages INTEGER, note TEXT, place TEXT,
  pos INTEGER NOT NULL DEFAULT 0, created_by BIGINT, created_at TEXT);
CREATE TABLE IF NOT EXISTS book_buy (id {pk}, title TEXT NOT NULL, author TEXT, price BIGINT, for_id BIGINT, prio INTEGER NOT NULL DEFAULT 2,
  shop TEXT, note TEXT, status TEXT NOT NULL DEFAULT 'want', created_by BIGINT, created_at TEXT, bought_by BIGINT, bought_at TEXT,
  paid BIGINT, expense_id INTEGER, lib_id INTEGER);
CREATE TABLE IF NOT EXISTS kurs_enroll (user_id BIGINT NOT NULL, course TEXT NOT NULL, start TEXT NOT NULL, exam TEXT, target TEXT, created_at TEXT,
  PRIMARY KEY (user_id, course));
CREATE TABLE IF NOT EXISTS kurs_prog (user_id BIGINT NOT NULL, course TEXT NOT NULL, day INTEGER NOT NULL, block TEXT NOT NULL, score INTEGER, total INTEGER,
  data TEXT, feedback TEXT, band REAL, at TEXT, PRIMARY KEY (user_id, course, day, block));
CREATE TABLE IF NOT EXISTS kurs_words (user_id BIGINT NOT NULL, course TEXT NOT NULL, w TEXT NOT NULL, uz TEXT, ex TEXT, box INTEGER NOT NULL DEFAULT 0,
  due TEXT NOT NULL, PRIMARY KEY (user_id, course, w));
CREATE TABLE IF NOT EXISTS kurs_mist (user_id BIGINT NOT NULL, course TEXT NOT NULL, day INTEGER NOT NULL, block TEXT NOT NULL, qi INTEGER NOT NULL,
  wrong TEXT, hits INTEGER NOT NULL DEFAULT 0, at TEXT, PRIMARY KEY (user_id, course, day, block, qi));
CREATE TABLE IF NOT EXISTS kurs_log (user_id BIGINT NOT NULL, course TEXT NOT NULL, d TEXT NOT NULL, kind TEXT NOT NULL, n INTEGER NOT NULL DEFAULT 0,
  ok INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (user_id, course, d, kind));
CREATE TABLE IF NOT EXISTS kurs_mock (user_id BIGINT NOT NULL, course TEXT NOT NULL, n INTEGER NOT NULL, part TEXT NOT NULL, data TEXT, score INTEGER,
  total INTEGER, band REAL, feedback TEXT, started TEXT, finished TEXT, PRIMARY KEY (user_id, course, n, part));
CREATE TABLE IF NOT EXISTS kurs_coins (id {pk}, user_id BIGINT NOT NULL, course TEXT NOT NULL, at TEXT, d TEXT NOT NULL, kind TEXT NOT NULL, ref TEXT,
  amount INTEGER NOT NULL, note TEXT);
CREATE TABLE IF NOT EXISTS book_quiz (user_id BIGINT NOT NULL, book TEXT NOT NULL, best INTEGER NOT NULL DEFAULT 0, total INTEGER, tries INTEGER NOT NULL DEFAULT 0,
  last_at TEXT, PRIMARY KEY (user_id, book));
CREATE TABLE IF NOT EXISTS book_session (id {pk}, user_id BIGINT NOT NULL, book_id INTEGER NOT NULL, day TEXT NOT NULL, minutes INTEGER NOT NULL DEFAULT 0,
  pages INTEGER NOT NULL DEFAULT 0, at TEXT);
CREATE TABLE IF NOT EXISTS kurs_duel_match (id {pk}, course TEXT NOT NULL, a BIGINT NOT NULL, b BIGINT NOT NULL, mode TEXT NOT NULL, seed BIGINT,
  qs TEXT NOT NULL, state TEXT NOT NULL, created TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS duel_ref (user_id BIGINT NOT NULL, rk TEXT NOT NULL, n INTEGER NOT NULL DEFAULT 0, ok INTEGER NOT NULL DEFAULT 0,
  duels INTEGER NOT NULL DEFAULT 0, wins INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (user_id, rk));
CREATE TABLE IF NOT EXISTS book_quiz_try (id {pk}, user_id BIGINT NOT NULL, book TEXT NOT NULL, score INTEGER NOT NULL, total INTEGER NOT NULL, secs INTEGER, at TEXT);
CREATE TABLE IF NOT EXISTS book_quiz_custom (id {pk}, book_title TEXT NOT NULL, author TEXT, created_by BIGINT, questions TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft',
  created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS lugat_prog (user_id BIGINT NOT NULL, b INTEGER NOT NULL, u INTEGER NOT NULL, ex TEXT NOT NULL, best INTEGER NOT NULL DEFAULT 0, total INTEGER,
  tries INTEGER NOT NULL DEFAULT 0, at TEXT, PRIMARY KEY (user_id, b, u, ex));
CREATE TABLE IF NOT EXISTS lugat_srs (user_id BIGINT NOT NULL, b INTEGER NOT NULL, u INTEGER NOT NULL, w TEXT NOT NULL, box INTEGER NOT NULL DEFAULT 0, due TEXT,
  PRIMARY KEY (user_id, b, w));
CREATE TABLE IF NOT EXISTS kurs_chat (id {pk}, user_id BIGINT NOT NULL, course TEXT NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL, at TEXT, tokens INTEGER);
"""


def esc(t) -> str:
    return html.escape(str(t or ""))


def now() -> datetime:
    return datetime.now(TZ)


_day_ctx: ContextVar = ContextVar("fam_day", default=None)   # oflayn qilingan amal — o'sha kun nomidan


def today() -> date:
    return _day_ctx.get() or now().date()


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
        self.ver = 0   # har bir yozuvda oshadi — GET javoblar keshi shunga bog'lanadi
        self._qc = {}   # SELECT keshi: (sql, args) -> (jadvallar versiyasi, vaqt, qatorlar)
        self._tv = {}   # jadval -> versiya (yozuvda oshadi)
        self._tabs = {}

    def _bump(self, sql):
        self.ver += 1
        m = re.match(r"\s*(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+([a-z_]+)", sql, re.I)
        if m:
            t_ = m.group(1).lower()
            self._tv[t_] = self._tv.get(t_, 0) + 1
        else:   # noma'lum yozuv (ALTER va h.k.) — hamma kesh eskiradi
            self._qc.clear()

    async def connect(self, url: str = None):
        url = DATABASE_URL if url is None else url
        if url.startswith("postgres"):
            import asyncpg
            p = urlsplit(url)
            q = [(k, v) for k, v in parse_qsl(p.query) if k != "channel_binding"]
            clean = urlunsplit(("postgresql", p.netloc, p.path, urlencode(q), p.fragment))
            # min_size=1: bitta ulanish doim ochiq — har so'rovda yangi TLS-ulanish (0,3–0,5 s) qurilmaydi
            self.pg = await asyncpg.create_pool(clean, min_size=1, max_size=5, statement_cache_size=0,
                                                max_inactive_connection_lifetime=600)
            async with self.pg.acquire() as con:
                await con.execute(SCHEMA.format(pk="SERIAL PRIMARY KEY"))
                await con.execute("ALTER TABLE norms ADD COLUMN IF NOT EXISTS book_pages INTEGER")
                await con.execute("ALTER TABLE tasks ADD COLUMN IF NOT EXISTS excusable INTEGER")
                for t_, c_ in MIGRATE:
                    await con.execute(f"ALTER TABLE {t_} ADD COLUMN IF NOT EXISTS {c_}")
                for n_, on_ in INDEXES:
                    try:
                        await con.execute(f"CREATE INDEX IF NOT EXISTS {n_} ON {on_}")
                    except Exception as e:
                        log.warning("Indeks yaratilmadi (%s): %s", n_, e)
        else:
            import aiosqlite
            self.lite = await aiosqlite.connect(SQLITE_PATH)
            self.lite.row_factory = aiosqlite.Row
            await self.lite.executescript(SCHEMA.format(pk="INTEGER PRIMARY KEY AUTOINCREMENT").replace("BIGINT", "INTEGER"))
            cols = {r[1] for r in await (await self.lite.execute("PRAGMA table_info(norms)")).fetchall()}
            if "book_pages" not in cols:
                await self.lite.execute("ALTER TABLE norms ADD COLUMN book_pages INTEGER")
            tcols = {r[1] for r in await (await self.lite.execute("PRAGMA table_info(tasks)")).fetchall()}
            if "excusable" not in tcols:
                await self.lite.execute("ALTER TABLE tasks ADD COLUMN excusable INTEGER")
            for t_, c_ in MIGRATE:
                have = {r[1] for r in await (await self.lite.execute(f"PRAGMA table_info({t_})")).fetchall()}
                if c_.split()[0] not in have:
                    await self.lite.execute(f"ALTER TABLE {t_} ADD COLUMN {c_.replace('BIGINT', 'INTEGER')}")
            for n_, on_ in INDEXES:
                try:
                    await self.lite.execute(f"CREATE INDEX IF NOT EXISTS {n_} ON {on_}")
                except Exception as e:
                    log.warning("Indeks yaratilmadi (%s): %s", n_, e)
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

    async def _pgdo(self, how, sql, *a):
        """Neon uxlab qolganda ochiq ulanish uziladi — bir marta yangi ulanish bilan qayta urinamiz (foydalanuvchi xato ko'rmasin)."""
        for i in (0, 1):
            try:
                async with self.pg.acquire() as c:
                    return await getattr(c, how)(self._pg(sql), *a)
            except Exception as e:
                nm = type(e).__name__
                if i or not (nm in ("ConnectionDoesNotExistError", "InterfaceError", "ConnectionResetError", "ConnectionFailureError",
                                    "AdminShutdownError", "CannotConnectNowError", "TooManyConnectionsError") or isinstance(e, (OSError, asyncio.TimeoutError))):
                    raise
                log.warning("DB ulanishi uzildi (%s) — qayta ulanmoqda", nm)
                try:
                    await self.pg.expire_connections()
                except Exception:
                    pass

    async def fetch(self, sql, *a):
        # SELECT natijalari keshi: baza o'zgarmaguncha (ver) bir xil so'rov Neon'ga qayta yuborilmaydi.
        # Har bir so'rov — tarmoq orqali borib-kelish; sahifalar bir xil so'rovni o'nlab marta berardi.
        memo = sql.lstrip()[:6].upper() == "SELECT"
        if memo:
            k = (sql, a)
            tabs = self._tabs.get(sql)
            if tabs is None:
                tabs = self._tabs[sql] = tuple(sorted(set(re.findall(r"\b(?:FROM|JOIN)\s+([a-z_]+)", sql, re.I))))
            v0 = tuple(self._tv.get(t_, 0) for t_ in tabs)
            e = self._qc.get(k)
            if e and e[0] == v0 and time.time() - e[1] < 1800:
                return [dict(r) for r in e[2]]
        if self.pg:
            rows = [dict(r) for r in await self._pgdo("fetch", sql, *a)]
        else:
            cur = await self.lite.execute(sql, a)
            rows = [dict(r) for r in await cur.fetchall()]
        if memo and v0 == tuple(self._tv.get(t_, 0) for t_ in tabs):
            if len(self._qc) > 3000:
                self._qc.clear()
            self._qc[k] = (v0, time.time(), rows)
            return [dict(r) for r in rows]
        return rows

    async def fetchrow(self, sql, *a):
        rows = await self.fetch(sql, *a)
        return rows[0] if rows else None

    async def ping(self):
        if self.pg:
            await self._pgdo("fetchval", "SELECT 1")

    async def execute(self, sql, *a):
        self._bump(sql)
        if self.pg:
            await self._pgdo("execute", sql, *a)
            return
        await self.lite.execute(sql, a)
        await self.lite.commit()

    async def execute_quiet(self, sql, *a):
        """Yozuv, lekin GET javoblar keshini (ver) eskirtirmaydi — faqat shu jadval SELECT keshi yangilanadi (masalan, ilovada borlik vaqti)."""
        m = re.match(r"\s*(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+([a-z_]+)", sql, re.I)
        if m:
            self._tv[m.group(1).lower()] = self._tv.get(m.group(1).lower(), 0) + 1
        if self.pg:
            await self._pgdo("execute", sql, *a)
            return
        await self.lite.execute(sql, a)
        await self.lite.commit()

    async def insert(self, sql, *a) -> int:
        """INSERT ... RETURNING id"""
        self._bump(sql)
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
_excused: list = []      # (id, user_id, d_from, d_to)
_habits: dict = {}       # id -> dict
DEFAULT_HABITS = (("Tahajjud namozi", "🌙", "day", 1, "marta", "each", 1), ("Zikr", "📿", "day", 1000, "ta", "each", 0),
                  ("Birga sayr", "🚶", "week", 1, "marta", "common", 0), ("Birga kino", "🎬", "week", 1, "marta", "common", 0),
                  ("Ota-onam bilan suhbat", "☎️", "day", 1, "marta", "each", 0))
DEFAULT_NORMS = {"quran_pages": 10, "book_pages": 20, "qazo_per_day": 15}     # qazo — kuniga rakat


async def load_cache():
    _members.clear(); _tasks.clear(); _skips.clear()
    await seen_load()
    await roster_load()                 # 👥 a'zolar — bazadan (birinchi marta Render sozlamasidan ko'chiriladi)
    for r in await db.fetch("SELECT * FROM members"):
        _members[r["user_id"]] = r
    for uid in ALL_IDS:
        if uid not in _members:
            _members[uid] = {"user_id": uid, "name": None, "emoji": None, "morning": "07:00", "evening": "23:55", "remind_before": 0}
            await db.execute("INSERT INTO members(user_id, morning, evening, remind_before) VALUES(?, '07:00', '23:55', 0) "
                             "ON CONFLICT(user_id) DO NOTHING", uid)
    if not await kv_get("ev2355"):                     # 13-versiya: kun yakuni 23:55 (standart 21:00 da qolganlarga, bir marta)
        await db.execute("UPDATE members SET evening='23:55' WHERE evening='21:00' OR evening IS NULL")
        await kv_set("ev2355", "1")
        for r in await db.fetch("SELECT * FROM members"):
            _members[r["user_id"]] = r
    for r in await db.fetch("SELECT * FROM tasks"):
        _tasks[r["id"]] = r
    await migrate_qazo_rak()          # seed'dan oldin: yangi bazada yangi me'yor (rakat) aylantirilmasin
    await seed_defaults()
    try:
        await bq_refresh()
    except Exception:
        log.exception("bq_refresh")
    _cfg["weekly_time"] = await kv_get("weekly_time") or "14:00"
    _hcfg["offset"] = int(await kv_get("hijri_offset") or 0)
    _pcfg["city"] = await kv_get("pray_city") or "toshkent"
    await load_habits()
    await load_excused()
    for r in await db.fetch("SELECT task_id, day FROM skips WHERE day >= ?", d_iso(today() - timedelta(days=62))):
        _skips.add((r["task_id"], r["day"]))
    t = d_iso(today())
    for r in await db.fetch("SELECT key FROM sent WHERE day >= ?", d_iso(today() - timedelta(days=1))):
        _sent.add(r["key"])
    await db.execute("DELETE FROM sent WHERE day < ?", d_iso(today() - timedelta(days=3)))
    log.info("Oila: %s a'zo, %s vazifa (%s)", len(_members), len(_tasks), t)


async def migrate_qazo_rak(rows_only: bool = False):
    """Bir marta: qazo me'yori «soni»dan «rakat»ga o'tdi. Eski kunlik yozuvlarga rakat hisoblanadi
    (qaysi namoz o'qilgani ma'lum bo'lsa — aniq, bo'lmasa o'rtacha 20/6), me'yor ham rakatga aylantiriladi.
    rows_only=True — eski zaxiradan qo'shilgan kunlar uchun (faqat rakati yo'q kunlar, me'yorga tegilmaydi)."""
    if not rows_only and await kv_get("qazo_rak_v1"):
        return
    rak = {}
    for r in await db.fetch("SELECT user_id, day, prayer, cnt FROM qazo_done"):
        k = (r["user_id"], r["day"]); c = rak.setdefault(k, [0, 0]); c[0] += r["cnt"] * RAK.get(r["prayer"], 3); c[1] += r["cnt"]
    for r in await db.fetch("SELECT user_id, prayer, marked_on FROM qazo_mark"):
        k = (r["user_id"], r["marked_on"]); c = rak.setdefault(k, [0, 0]); c[0] += RAK.get(r["prayer"], 3); c[1] += 1
    for r in await db.fetch("SELECT user_id, day, qazo FROM spirit_log WHERE qazo > 0 AND qazo_rak IS NULL"):
        exact, n = rak.get((r["user_id"], r["day"]), [0, 0])
        await db.execute("UPDATE spirit_log SET qazo_rak=? WHERE user_id=? AND day=?",
                         exact + round(max(0, r["qazo"] - n) * 20 / 6), r["user_id"], r["day"])
    if rows_only:
        return
    for r in await db.fetch("SELECT user_id, qazo_per_day FROM norms WHERE qazo_per_day > 0"):
        await db.execute("UPDATE norms SET qazo_per_day=? WHERE user_id=?", round(r["qazo_per_day"] * 20 / 6), r["user_id"])
    await kv_set("qazo_rak_v1", "1")


_KV: dict = {}
_KV_OK = [False]


async def _kv_all() -> dict:
    """⚡ kv jadvali server xotirasida: ishga tushganda bir marta o'qiladi, keyin har yozuv xotirani ham yangilaydi.
    Oldin har kv o'zgarganda (duel, yutuq, video…) butun jadval Neon'dan qayta yuklanardi — hamma sahifa sekinlashardi."""
    if not _KV_OK[0]:
        rows = await db.fetch("SELECT key, value FROM kv")
        if not _KV_OK[0]:
            d = {r["key"]: r["value"] for r in rows}
            d.update(_KV)                 # o'qish paytida yozilganlar ustun
            _KV.clear(); _KV.update(d)
            _KV_OK[0] = True
    return _KV


async def kv_get(key):
    return (await _kv_all()).get(key)


async def kv_like(prefix) -> dict:
    """kv kalitlari prefiks bo'yicha (LIKE 'prefix%' o'rniga) — xotiradan."""
    return {k: v for k, v in (await _kv_all()).items() if k.startswith(prefix)}


async def kv_del(key):
    await db.execute("DELETE FROM kv WHERE key=?", key)
    _KV.pop(key, None)


# --- foydalanuvchi jurnallari: bitta so'rovda olinadi (db.fetch keshi), sana oralig'i Python'da filtrlanadi.
# Oldin har oy/har odat uchun alohida so'rov ketardi — Neon'gacha o'nlab borib-kelish sahifani qotirardi.
def _rng(rows, key, a, b):
    return [r for r in rows if (a is None or r[key] >= a) and (b is None or r[key] <= b)]


async def _slog(uid, a=None, b=None) -> list:
    return [{**r, "qazo_rak": r["qazo_rak"] or 0} for r in _rng(await db.fetch("SELECT day, quran, qazo, qazo_rak FROM spirit_log WHERE user_id=?", uid), "day", a, b)]


async def _hlog(uid, a=None, b=None) -> list:
    return _rng(await db.fetch("SELECT habit_id, pkey, cnt FROM habit_log WHERE user_id=?", uid), "pkey", a, b)


async def _plog(uid, a=None, b=None) -> list:
    return _rng(await db.fetch("SELECT day, prayer, status FROM prayer_log WHERE user_id=?", uid), "day", a, b)


async def _pok(uid, a=None, b=None) -> list:
    c = {}
    for r in await _plog(uid, a, b):
        if r["status"] == "ok":
            c[r["day"]] = c.get(r["day"], 0) + 1
    return [{"day": k, "c": v} for k, v in c.items()]


async def kv_set(key, value, quiet=False):
    """quiet=True — hisob keshi (yutuqlar, o'tgan oy indeksi): GET javoblar keshini eskirtirmaydi."""
    sql = "INSERT INTO kv(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value"
    await (db.execute_quiet(sql, key, value) if quiet else db.execute(sql, key, value))
    _KV[key] = value


async def seed_defaults():
    """Birinchi ishga tushishda: o'zgarmas vazifalar (Tahajjud, zikr, sayr, kino) va kunlik me'yorlar (Qur'on 10, kitob 20, qazo 5)."""
    if not await kv_get("seed_habits"):
        if not await db.fetchrow("SELECT id FROM habits"):
            for i, (t, ic, per, tg, un, sc, ex) in enumerate(DEFAULT_HABITS):
                await db.execute("INSERT INTO habits(title, icon, period, target, unit, scope, excusable, sort, created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                 t, ic, per, tg, un, sc, ex, i, now().strftime("%Y-%m-%d %H:%M"))
        await kv_set("seed_habits", "1")
        await kv_set("seed_habits_v7", "1")
    if not await kv_get("seed_habits_v7"):
        if not await db.fetchrow("SELECT id FROM habits WHERE lower(title) LIKE ?", "%ota-ona%"):
            mx = (await db.fetchrow("SELECT COALESCE(MAX(sort), 0) AS m FROM habits"))["m"] or 0
            await db.execute("INSERT INTO habits(title, icon, period, target, unit, scope, excusable, sort, created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                             "Ota-onam bilan suhbat", "☎️", "day", 1, "marta", "each", 0, mx + 1, now().strftime("%Y-%m-%d %H:%M"))
        await kv_set("seed_habits_v7", "1")
    for uid in FAMILY_IDS:
        if not await kv_get(f"seed_norms:{uid}"):
            if not await db.fetchrow("SELECT user_id FROM norms WHERE user_id=?", uid):
                await db.execute("INSERT INTO norms(user_id, quran_pages, qazo_per_day, qazo_total, quran_start, book_pages, updated_at) "
                                 "VALUES(?, ?, ?, 0, 1, ?, ?)", uid, DEFAULT_NORMS["quran_pages"], DEFAULT_NORMS["qazo_per_day"],
                                 DEFAULT_NORMS["book_pages"], now().strftime("%Y-%m-%d %H:%M"))
            await kv_set(f"seed_norms:{uid}", "1")


async def load_habits():
    _habits.clear()
    for r in await db.fetch("SELECT * FROM habits WHERE active=1 ORDER BY sort, id"):
        _habits[r["id"]] = r


async def load_excused():
    _excused.clear()
    for r in await db.fetch("SELECT id, user_id, d_from, d_to FROM excused"):
        _excused.append((r["id"], r["user_id"], r["d_from"], r["d_to"]))


def is_excused(uid, d) -> bool:
    iso = d_iso(d)
    return any(u == uid and a <= iso <= b for _i, u, a, b in _excused)


def member_name(uid) -> str:
    m = _members.get(uid) or {}
    return m.get("name") or "A’zo"


def spouse_of(uid):
    return next((x for x in COUPLE_IDS if x != uid), None) if uid in COUPLE_IDS else None


REL_BLOCK = {"goals", "goal", "shop", "budget", "dates", "date", "recipes", "recipe",
             "contacts", "contact", "library", "bookbuy", "reminders", "audit", "presence", "apptime", "backup", "index", "notify",
             "report", "nudge", "roster"}


def is_relative(uid) -> bool:
    """Qarindosh-a'zo (uka, ota…): o'z bo'limlari bor, lekin er-xotinning va oilaviy bo'limlarni ko'rmaydi."""
    return uid in FAMILY_IDS and uid not in COUPLE_IDS and uid not in MANAGER_IDS


def can_view(viewer, person) -> bool:
    """Kimning ma'lumotini kim ko'radi: o'zi; er-xotin bir-birini; Menejer — hammani."""
    return viewer == person or viewer in MANAGER_IDS or (viewer in COUPLE_IDS and person in COUPLE_IDS)


def is_manager(uid) -> bool:
    return uid in MANAGER_IDS


def can_see_exc(viewer, person) -> bool:
    """🌸 Uzrli kunlar — faqat egasi va turmush o'rtog'i (eri) ko'radi; Menejer bo'lgan boshqa qarindoshlar ko'rmaydi."""
    return viewer == person or (person in COUPLE_IDS and viewer in COUPLE_IDS and spouse_of(person) == viewer)


def can_edit_person(uid, person) -> bool:
    """Natijalarni (namoz, Qur'on, qazo, ro'za, hifz, kitob, odatlar) faqat egasi belgilaydi — Menejer ham, turmush o'rtog'i ham o'zgartirmaydi.
    Menejer me'yor, qarz va uzrli kunlarni belgilaydi (can_set_norms)."""
    return uid == person


def can_set_norms(uid, person) -> bool:
    """Majburiy me'yorlarni Menejer belgilaydi; Menejer bo'lmasa — har kim o'zinikini."""
    return is_manager(uid) or (not MANAGER_IDS and uid == person)


def can_touch_task(uid, owner, t=None) -> bool:
    """Vazifani o'zgartirish/belgilash: Menejer — hammasini; a'zo — o'zinikini va umumiylarni. Turmush o'rtog'inikini faqat ko'radi.
    Shaxsiy («faqat o'zim ko'raman») vazifa — faqat egasiga."""
    if t is not None and t.get("private") and t.get("created_by") != uid:
        return False
    return is_manager(uid) or owner is None or owner == uid


def visible(t: dict, viewer) -> bool:
    if viewer is None:
        return True
    if t.get("private") and t.get("created_by") != viewer:
        return False
    o = t.get("owner_id")
    return o == viewer or viewer in MANAGER_IDS or (viewer in COUPLE_IDS and (o is None or o in COUPLE_IDS))


def who_title(uid) -> str:
    return ("Menejer " if is_manager(uid) else "") + member_name(uid)


def others(uid, owner=None) -> list:
    """Xabar kimga boradi: vazifa egasi (yoki umumiy bo'lsa — er-xotin), o'zidan boshqa."""
    targets = [owner] if owner else COUPLE_IDS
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


def task_excused(t: dict, d) -> bool:
    return bool(t.get("excusable")) and t["owner_id"] is not None and is_excused(t["owner_id"], d)


def tasks_on(d: date, uid=None, all_=False, viewer=None) -> list:
    """Shu kungi vazifalar; uid berilsa — o'ziniki va umumiylar. Uzrli kunda «uzrli» vazifalar chiqarilmaydi (all_=True — hammasi).
    viewer berilsa — boshqaning shaxsiy vazifalari chiqarilmaydi."""
    out = [t for t in _tasks.values() if occurs(t, d) and (uid is None or t["owner_id"] in (None, uid)) and (all_ or not task_excused(t, d))
           and visible(t, viewer)]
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
         "start": t["start_date"], "repeat_label": repeat_label(t), "excusable": bool(t.get("excusable")), "private": bool(t.get("private"))}
    if dm is not None and d is not None:
        r = dm.get((t["id"], d_iso(d)))
        x["done"] = {"by": r["by_id"], "at": r["at"]} if r else None
    return x


# ---------------------------- Mini-ilova API ----------------------------
class FamError(Exception):
    def __init__(self, msg, status=400, data=None):
        super().__init__(msg)
        self.status = status
        self.data = data or {}


# GET javoblar keshi: bazaga biror yozuv bo'lmaguncha (db.ver) va 5 daqiqagacha bir xil so'rovga
# qayta hisoblamasdan javob beradi — bo'limdan bo'limga o'tish tezlashadi. motiv vaqtga bog'liq, keshlanmaydi.
_rc: dict = {}
_last_req = [0.0]
RC_TTL = 300
RC_SKIP = ("/fapi/streaks", "/fapi/motiv", "/fapi/kurs/duel", "/fapi/bduel", "/fapi/hduel", "/fapi/lduel", "/fapi/duel/inbox", "/fapi/presence", "/fapi/apptime")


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
            if is_relative(data.user.id):            # qarindosh-a'zo: oilaviy (er-xotin) bo'limlari yopiq
                seg = request.path[len("/fapi/"):].split("/")[0] if request.path.startswith("/fapi/") else ""
                if seg in REL_BLOCK and not (seg in ("presence", "apptime") and request.method == "POST") \
                        and not (seg == "library" and request.method == "GET"):          # signal — mumkin; kutubxona — faqat ko'rish
                    raise FamError("Bu bo‘lim er-xotin uchun.", 403)
            _last_req[0] = time.time()
            _seen[data.user.id] = _pclock()
            rck = None
            if request.method == "GET" and request.path not in RC_SKIP:
                rck = (data.user.id, request.path_qs)
                e = _rc.get(rck)
                if e and e[0] == db.ver and e[1] == d_iso(today()) and time.time() - e[2] < RC_TTL:
                    return web.Response(text=e[3], content_type="application/json", headers={"X-Cache": "hit"})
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
                if not isinstance(body, dict):
                    body = {}
            # oflayn navbatdan kelgan amal: _op — takror yuborilsa bir marta bajariladi; _at — amal qilingan kun (3 kungacha)
            op, at = body.pop("_op", None), body.pop("_at", None)
            opk = f"op:{data.user.id}:{str(op)[:48]}" if op else None
            if opk and await db.fetchrow("SELECT key FROM sent WHERE key=?", opk):
                return web.json_response({"ok": True, "dup": True})
            tok = None
            if at:
                try:
                    ad = d_parse(at)
                    if now().date() - timedelta(days=3) <= ad < now().date():
                        tok = _day_ctx.set(ad)
                except ValueError:
                    pass
            v0 = db.ver
            try:
                res = await fn(request, body)
            finally:
                if tok is not None:
                    _day_ctx.reset(tok)
            if request.method == "POST" and request.path in DAY_COIN_PATHS and isinstance(res, dict) and "coins" not in res:
                try:                       # 🪙 kundalik amallar uchun tanga (xato bo'lsa — asosiy amal baribir saqlangan)
                    got_ = []
                    dd = _date(body.get("day") or body.get("d")) if (body.get("day") or body.get("d")) else today()
                    await award_daily(data.user.id, dd, got_)
                    if got_:
                        res = {**res, "coins": await coins_out(data.user.id, "", got_)}
                except Exception:
                    log.exception("Kundalik tanga berilmadi")
            if db.ver != v0:
                rck = None   # handler o'zi yozuv qildi (masalan yangi yutuq belgilandi) — bu javob keshlanmaydi
            if opk:
                await db.execute("INSERT INTO sent(key, day) VALUES(?, ?) ON CONFLICT DO NOTHING", opk, d_iso(now().date()))
            if rck is not None:
                txt = json.dumps(res)
                if len(_rc) > 600:
                    for k_ in [k for k, v in _rc.items() if v[0] != db.ver]:
                        _rc.pop(k_, None)
                _rc[rck] = (db.ver, d_iso(today()), time.time(), txt)
                return web.Response(text=txt, content_type="application/json")
            return web.json_response(res)
        except FamError as e:
            return web.json_response({**e.data, "error": str(e)}, status=e.status)
        except Exception:
            log.exception("Oila API xatosi: %s", request.path)
            return web.json_response({"error": "Serverda xatolik. Birozdan keyin qayta urinib ko‘ring."}, status=500)
    wrapper.inner = fn          # maktab boti umumiy kitob javoni uchun to'g'ridan-to'g'ri chaqiradi
    return wrapper


# ---------------------------- ⚡ Siqish (gzip): JSON javoblar 1 KB dan katta bo'lsa ----------------------------
@web.middleware
async def fam_gzip_mw(request, handler):
    resp = await handler(request)
    try:
        if (request.path.startswith("/fapi/") and request.path != "/fapi/kurs/ask_stream" and type(resp) is web.Response
                and resp.status == 200 and not resp.headers.get("Content-Encoding") and "gzip" in request.headers.get("Accept-Encoding", "").lower()
                and resp.body is not None and len(resp.body) > 1024 and (resp.content_type or "").endswith("json")):
            resp.enable_compression(web.ContentCoding.gzip)
            resp.headers["Vary"] = "Accept-Encoding"
    except Exception:
        pass
    return resp


# ---------------------------- ⏱ Ilovada o'tgan vaqt: har signalda (≈45 s) oraliq qo'shiladi; bo'limlar kesimida ----------------------------
TIME_SECTIONS = ("today", "spirit", "books", "money", "goals", "work", "kurs", "stats")
TIME_GAP, TIME_STEP, TIME_FLUSH = 90, 60, 120
_tlast: dict = {}       # uid -> oxirgi signal (epoch)
_tacc: dict = {}        # (uid, day, section) -> yozilmagan soniyalar
_tflush = {"t": 0.0}


def app_time_tick(uid, tab):
    t = _pclock()
    last, _tlast[uid] = _tlast.get(uid), t
    if last is None or t - last > TIME_GAP or t <= last:
        return 0
    sec = int(min(t - last, TIME_STEP))
    sect = tab if tab in TIME_SECTIONS else "other"
    day = d_iso(today())
    k = (uid, day, sect)
    _tacc[k] = _tacc.get(k, 0) + sec
    return sec


async def app_time_flush(force=False):
    if not _tacc or (not force and _pclock() - _tflush["t"] < TIME_FLUSH):
        return
    _tflush["t"] = _pclock()
    items, _ = list(_tacc.items()), _tacc.clear()
    for (u, d, sct), sec in items:
        try:
            await db.execute_quiet("INSERT INTO app_time(user_id, day, section, secs) VALUES(?, ?, ?, ?) "
                                   "ON CONFLICT(user_id, day, section) DO UPDATE SET secs=app_time.secs+excluded.secs", u, d, sct, sec)
        except Exception:
            log.warning("app_time yozilmadi", exc_info=True)
            _tacc[(u, d, sct)] = _tacc.get((u, d, sct), 0) + sec


async def app_time_rows(uid, a: str, b: str) -> dict:
    """{day: {section: secs}} — bazadagi va hali yozilmagan soniyalar."""
    out: dict = {}
    for r in await db.fetch("SELECT day, section, secs FROM app_time WHERE user_id=? AND day>=? AND day<=?", uid, a, b):
        out.setdefault(r["day"], {})[r["section"]] = out.get(r["day"], {}).get(r["section"], 0) + int(r["secs"] or 0)
    for (u, d, sct), sec in _tacc.items():
        if u == uid and a <= d <= b:
            out.setdefault(d, {})[sct] = out.get(d, {}).get(sct, 0) + sec
    return out


async def app_time_sec(uid, day: str, section=None) -> int:
    r = (await app_time_rows(uid, day, day)).get(day, {})
    return int(r.get(section, 0) if section else sum(r.values()))


@api
async def f_apptime(request, body):
    """Kim qancha vaqt ilovada: a'zo — o'zini va turmush o'rtog'ini, Menejer — hammani."""
    uid = request["uid"]
    who = [x for x in ALL_IDS if x in FAMILY_IDS or x == uid] if is_manager(uid) else [x for x in (uid, spouse_of(uid)) if x]
    t = today()
    a = d_iso(t - timedelta(days=6))
    items = []
    for x in who:
        rows = await app_time_rows(x, a, d_iso(t))
        days = [{"d": d_iso(t - timedelta(days=6 - i)), "sec": sum(rows.get(d_iso(t - timedelta(days=6 - i)), {}).values())} for i in range(7)]
        sect: dict = {}
        for v in rows.values():
            for k, s_ in v.items():
                sect[k] = sect.get(k, 0) + s_
        items.append({"id": x, "name": member_name(x), "today": days[-1]["sec"], "week": sum(d["sec"] for d in days), "days": days,
                      "today_sect": rows.get(d_iso(t), {}), "week_sect": sect})
    return {"items": items}


# ---------------------------- ✍️ Writing/Speaking xato kartalari (SI tekshiruvidan; Leitner: 1, 3, 7, 14, 30 kun) ----------------------------
WC_STEPS = (1, 3, 7, 14, 30)
WC_CAP = 15


def wc_norm(t) -> str:
    t = str(t or "").lower().replace("’", "'").replace("‘", "'").replace("`", "'")
    t = re.sub(r"[^\w' ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def wc_close(a: str, b: str) -> bool:
    a, b = wc_norm(a), wc_norm(b)
    if a == b:
        return True
    if not a or not b:
        return False
    import difflib
    return len(b) >= 12 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.93


async def wcard_add(uid, key, fb, source):
    if not isinstance(fb, dict):
        return 0
    n = 0
    for f in fb.get("fix") or []:
        if not isinstance(f, dict):
            continue
        w, r = str(f.get("wrong") or "").strip()[:300], str(f.get("right") or "").strip()[:300]
        k = wc_norm(w)[:200]
        if not k or not r or wc_norm(r) == k:
            continue
        await db.execute("INSERT INTO kurs_wcard(user_id, course, k, wrong, rightv, why, cat, box, due, created, source) VALUES(?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?) "
                         "ON CONFLICT(user_id, course, k) DO NOTHING", uid, key, k, w, r, str(f.get("why") or "")[:400], str(f.get("cat") or "other")[:20],
                         d_iso(today()), now().isoformat(timespec="seconds"), str(source)[:40])
        n += 1
    return n


async def wcard_backfill(uid, key):
    """Bir martalik: avvalgi SI tekshiruvlaridan kartalar yaratish."""
    fk = f"wcbf:{uid}:{key}"
    if await kv_get(fk):
        return
    for r in await db.fetch("SELECT day, block, feedback FROM kurs_prog WHERE user_id=? AND course=? AND feedback IS NOT NULL", uid, key):
        await wcard_add(uid, key, _rjson(r["feedback"], None), f"{r['day']}:{r['block']}")
    for r in await db.fetch("SELECT n, part, feedback FROM kurs_mock WHERE user_id=? AND course=? AND feedback IS NOT NULL AND part IN ('W', 'S')", uid, key):
        fb = _rjson(r["feedback"], None) or {}
        for f_ in (fb.values() if r["part"] == "W" else [fb]):
            await wcard_add(uid, key, f_, f"mock{r['n']}:{r['part']}")
    await kv_set(fk, "1")


async def wcard_counts(uid, key) -> dict:
    await wcard_backfill(uid, key)
    r = await db.fetchrow("SELECT COUNT(*) AS n, SUM(CASE WHEN due<=? THEN 1 ELSE 0 END) AS d, SUM(CASE WHEN box>=3 THEN 1 ELSE 0 END) AS m "
                          "FROM kurs_wcard WHERE user_id=? AND course=?", d_iso(today()), uid, key)
    return {"total": int(r["n"] or 0), "due": int(r["d"] or 0), "learned": int(r["m"] or 0)}


@api
async def f_kurs_wcards(request, body):
    uid = request["uid"]
    key = request.query.get("c") or str(body.get("c") or "")
    kurs_get(key)
    if not await kurs_enr(uid, key):
        raise FamError("Avval kursga yoziling.", 403)
    if request.method == "GET":
        cnt = await wcard_counts(uid, key)
        q = "SELECT k, wrong, rightv, why, cat, box, due FROM kurs_wcard WHERE user_id=? AND course=?"
        rows = await db.fetch(q + (" ORDER BY due, created" if request.query.get("all") else " AND due<=? ORDER BY due, created"),
                              *((uid, key) if request.query.get("all") else (uid, key, d_iso(today()))))
        items = [{"k": r["k"], "wrong": r["wrong"], "cat": r["cat"], "box": r["box"], "due": r["due"],
                  **({"right": r["rightv"], "why": r["why"]} if request.query.get("all") else {})} for r in rows[:60]]
        return {**cnt, "items": items}
    row = await db.fetchrow("SELECT * FROM kurs_wcard WHERE user_id=? AND course=? AND k=?", uid, key, str(body.get("k") or ""))
    if not row:
        raise FamError("Karta topilmadi.", 404)
    ans = str(body.get("answer") or "")
    shown = bool(body.get("shown"))
    ok = (not shown) and wc_close(ans, row["rightv"])
    box = min(len(WC_STEPS) - 1, row["box"] + 1) if ok else 0
    await db.execute("UPDATE kurs_wcard SET box=?, due=? WHERE user_id=? AND course=? AND k=?",
                     box, d_iso(today() + timedelta(days=WC_STEPS[box] if ok else 1)), uid, key, row["k"])
    await klog(uid, key, "wcard", 1, 1 if ok else 0)
    got = []
    if ok and await coins_today(uid, key, ("wcard",)) < WC_CAP:
        await coin(uid, key, "wcard", None, 1, "✍️ Xato tuzatildi", got)
    return {"ok": ok, "right": row["rightv"], "why": row["why"], "cat": row["cat"], "wrong": row["wrong"], "box": box,
            "coins": await coins_out(uid, key, got)}


# ---------------------------- 🎙 Speaking: ovozni Gemini tinglaydi (matn + talaffuz), keyin Claude baholaydi ----------------------------
GEM_DAY = 20
GEM_MAX_B64 = 11_500_000          # ≈ 8.5 MB audio
_pron: dict = {}                   # pid -> (uid, pron dict, epoch)
GEM_PROMPT = ("You are an IELTS Speaking examiner. Listen to this recording of an Uzbek learner answering IELTS Speaking questions in English. "
              "Return ONLY a JSON object, no other text: {\"transcript\": \"exact verbatim English transcript (keep hesitations like uh, um)\", "
              "\"pronunciation\": {\"band_estimate\": 5.5, \"issues\": [{\"word\": \"word as intended\", \"heard\": \"how it sounded\", \"tip\": \"short tip in Uzbek (Latin script, o‘ g‘ ’)\"}], "
              "\"fluency_notes\": \"1–2 sentences in Uzbek about pace, pauses, intonation\"}}. Up to 6 issues, most important first. "
              "If there is no English speech, return {\"transcript\": \"\", \"pronunciation\": null}.")


def speak_crit(pron):
    if not pron:
        return '{"FC": 5.5, "LR": 5.5, "GRA": 5.5}', SPEAK_EXTRA
    notes = json.dumps(pron, ensure_ascii=False)[:2500]
    return ('{"FC": 5.5, "LR": 5.5, "GRA": 5.5, "P": 5.5}',
            "This is SPEAKING. The text is an automatic transcript of the learner's RECORDED VOICE. Do NOT penalize punctuation or capitalization. "
            "Grade Fluency & Coherence, Lexical Resource, Grammatical Range & Accuracy, and Pronunciation (P). "
            f"For Pronunciation use these notes from a listener who heard the audio: {notes}. Mention the 1–2 most important pronunciation points in 'next' (in Uzbek).")


def pron_take(uid, pid):
    x = _pron.get(str(pid or ""))
    if not x or x[0] != uid or time.time() - x[2] > 3600:
        return None
    return x[1]


async def gemini_audio(mime: str, b64: str) -> dict:
    import aiohttp
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    payload = {"contents": [{"parts": [{"text": GEM_PROMPT}, {"inline_data": {"mime_type": mime, "data": b64}}]}],
               "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}}
    try:
        async with aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=60)) as s:
            async with s.post(url, params={"key": GEMINI_KEY}, json=payload) as r:
                j = await r.json(content_type=None)
                if r.status != 200:
                    log.warning("Gemini xatosi %s: %s", r.status, str((j or {}).get("error", {}).get("message", ""))[:200])
                    raise FamError("Ovozni tinglash xizmati hozir javob bermadi — birozdan keyin qayta urinib ko‘ring yoki klaviatura mikrofonidan foydalaning.", 502)
    except FamError:
        raise
    except Exception as e:
        log.warning("Gemini ulanmadi: %s", type(e).__name__)
        raise FamError("Ovozni tinglash xizmati bilan aloqa bo‘lmadi — internetni tekshiring yoki klaviatura mikrofonidan foydalaning.", 502)
    try:
        txt = "".join(p.get("text", "") for p in j["candidates"][0]["content"]["parts"])
    except (KeyError, IndexError, TypeError):
        txt = ""
    out = _jparse(txt) or {}
    return out


@api
async def f_kurs_speak(request, body):
    """{c, audio: base64, mime} → {transcript, pron, pid}. Keyin kurs/answer yoki kurs/mock ga text + pid yuboriladi."""
    uid = request["uid"]
    key = str(body.get("c") or "")
    kurs_get(key)
    if not await kurs_enr(uid, key):
        raise FamError("Avval kursga yoziling.", 403)
    if not (GEMINI_KEY and ANTHROPIC_KEY):
        raise FamError("Ovoz bilan tekshirish ulanmagan (GEMINI_API_KEY yo‘q) — klaviatura mikrofonidan foydalaning.", 503)
    b64 = str(body.get("audio") or "")
    mime = str(body.get("mime") or "audio/webm").split(";")[0].strip().lower()
    if mime not in ("audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav", "audio/aac", "audio/x-m4a"):
        raise FamError("Bu ovoz formati qo‘llab-quvvatlanmaydi.")
    if len(b64) < 2000:
        raise FamError("Yozuv juda qisqa — kamida bir necha gap gapiring.")
    if len(b64) > GEM_MAX_B64:
        raise FamError("Yozuv juda uzun — 3 daqiqagacha gapiring.")
    dk = f"gem:{uid}:{d_iso(today())}"
    used = int(await kv_get(dk) or 0)
    if used >= GEM_DAY:
        raise FamError(f"Bugungi ovozli tekshiruvlar tugadi ({GEM_DAY} ta). Klaviatura mikrofonidan foydalaning.")
    await kv_set(dk, str(used + 1))
    out = await gemini_audio(mime, b64)
    tr = str(out.get("transcript") or "").strip()[:8000]
    if not tr:
        raise FamError("Yozuvda inglizcha nutq eshitilmadi — qayta yozib ko‘ring.")
    pron = out.get("pronunciation") if isinstance(out.get("pronunciation"), dict) else None
    import secrets
    pid = secrets.token_hex(8)
    for k_ in [k for k, v in _pron.items() if time.time() - v[2] > 3600]:
        _pron.pop(k_, None)
    _pron[pid] = (uid, pron, time.time())
    return {"transcript": tr, "pron": pron, "pid": pid, "left": GEM_DAY - used - 1}


# ---------------------------- 🟢 Ilovada borlik: ilova ochiq turganda har ~45 s «ping»; oxirgi kirish vaqti ----------------------------
_pclock = time.time    # testlarda almashtiriladi
PRES_ON = 75            # shuncha soniya ichida signal kelgan bo'lsa — «ilovada»
PRES_SAVE = 120         # bazaga ko'pi bilan shuncha soniyada bir marta yoziladi
_seen: dict = {}        # uid -> oxirgi signal (epoch)
_seen_saved: dict = {}  # uid -> bazaga yozilgan oxirgi vaqt (epoch)


async def seen_load():
    _seen.clear()
    for r in await db.fetch("SELECT user_id, at FROM app_seen"):
        try:
            _seen[r["user_id"]] = datetime.fromisoformat(r["at"]).timestamp() if r["at"] else 0
        except ValueError:
            pass
        _seen_saved[r["user_id"]] = _seen.get(r["user_id"], 0)


async def seen_touch(uid, save=True):
    t = _pclock()
    _seen[uid] = t
    if save and t - _seen_saved.get(uid, 0) >= PRES_SAVE:
        _seen_saved[uid] = t
        at = datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")
        try:
            await db.execute_quiet("INSERT INTO app_seen(user_id, at) VALUES(?, ?) ON CONFLICT(user_id) DO UPDATE SET at=excluded.at", uid, at)
        except Exception:
            log.warning("app_seen yozilmadi", exc_info=True)


def pres_one(uid) -> dict:
    t = _seen.get(uid)
    if not t:
        return {"on": False, "sec": None, "at": None}
    sec = max(0, int(_pclock() - t))
    loc = datetime.fromtimestamp(t, timezone.utc).astimezone(TZ)
    return {"on": sec <= PRES_ON, "sec": sec, "at": loc.strftime("%Y-%m-%dT%H:%M")}


def pres_for(viewer) -> dict:
    """Kim kimni ko'radi: a'zo — turmush o'rtog'ini, Menejer — hammani."""
    who = [x for x in ALL_IDS if x != viewer] if is_manager(viewer) else ([spouse_of(viewer)] if spouse_of(viewer) else [])
    return {"items": {str(x): {**pres_one(x), "name": member_name(x)} for x in who if x}}


@api
async def f_presence(request, body):
    uid = request["uid"]
    if request.method == "POST":
        app_time_tick(uid, str(body.get("tab") or ""))
        await seen_touch(uid)
        await app_time_flush()
    if is_relative(uid):                     # qarindosh-a'zo — boshqalarning onlayn holati ko'rinmaydi
        return {"items": {}}
    return pres_for(uid)


# ---------------------------- 🚨 Ilova xatolari: telefondagi JS xatosi → log + Menejerga xabar ----------------------------
CLIENTLOG_GAP = 6 * 3600          # bir xil xato (a'zo + matn) shu oraliqda bir marta yuboriladi
CLIENTLOG_DAY_CAP = 20            # kuniga ko'pi bilan shuncha xabar (qolgani faqat logga)
_clientlog_seen: dict = {}
_clientlog_day = {"d": "", "n": 0}


@api
async def f_clientlog(request, body):
    uid = request["uid"]
    cut = lambda k, n: str(body.get(k) or "").replace("\x00", "")[:n]
    msg, where, tab, stack = cut("msg", 300), cut("where", 80), cut("tab", 30), cut("stack", 1500)
    ua, tgv, plat = cut("ua", 160), cut("tg", 20), cut("platform", 20)
    if not msg:
        return {"ok": True}
    log.warning("Ilova xatosi [%s · %s · %s · tg %s %s]: %s\n%s", member_name(uid), where, tab, tgv, plat, msg, stack)
    t = time.time()
    key = (uid, where, msg[:160])
    if t - _clientlog_seen.get(key, 0) < CLIENTLOG_GAP:
        return {"ok": True, "sent": False}
    if len(_clientlog_seen) > 500:
        for k in [k for k, v in _clientlog_seen.items() if t - v >= CLIENTLOG_GAP]:
            _clientlog_seen.pop(k, None)
    d = d_iso(today())
    if _clientlog_day["d"] != d:
        _clientlog_day.update(d=d, n=0)
    if _clientlog_day["n"] >= CLIENTLOG_DAY_CAP:
        return {"ok": True, "sent": False}
    _clientlog_seen[key] = t
    _clientlog_day["n"] += 1
    bot = request.app.get("fam_bot")
    if bot:
        top = "\n".join(stack.splitlines()[:6])[:800]
        text = (f"🚨 <b>Ilovada xato</b>\n👤 {esc(member_name(uid))} · bo‘lim: <code>{esc(tab or '—')}</code> · joyi: <code>{esc(where or '—')}</code>\n"
                f"📱 {esc(plat or '?')} · Telegram {esc(tgv or '?')}\n\n<code>{esc(msg)}</code>")
        if top and len(text) + len(esc(top)) < 3900:          # Telegram chegarasi 4096 — teg o'rtasidan kesilmasin
            text += f"\n<pre>{esc(top)}</pre>"
        for m in (MANAGER_IDS or FAMILY_IDS):
            await _notify(bot, m, text)
    return {"ok": True, "sent": True}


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


def _members_out(viewer=None):
    return [{"id": u, "name": member_name(u), "emoji": (_members.get(u) or {}).get("emoji") or "", "rel": _ROSTER_REL.get(u, ""),
             "couple": u in COUPLE_IDS} for u in FAMILY_IDS if viewer is None or can_view(viewer, u)]


# ---------------------------- 👥 A'zolar ro'yxati — ilova ichida (Render sozlamasi faqat birinchi marta ko'chiriladi) ----------------------------
# Er / Xotin — oila a'zosi (to'liq bo'limlar, 2 kishigacha). Boshqa qarindoshlar — Menejer bo'lib qo'shiladi (boshqaruv rejimi).
REL_FAM = {"er": "Er", "xotin": "Xotin"}
REL_OTHER = {"ota": "Ota", "ona": "Ona", "qaynota": "Qaynota", "qaynona": "Qaynona", "aka": "Aka", "uka": "Uka", "opa": "Opa",
             "singil": "Singil", "ogil": "O‘g‘il", "qiz": "Qiz", "boshqa": "Boshqa"}
_ROSTER_REL: dict = {}
_ROSTER_LIB: set = set()          # 📚 Oila kutubxonasi ochiq qarindosh-a'zolar (Menejer ruxsati)


def roster_apply(items):
    """FAMILY_IDS / MANAGER_IDS / ALL_IDS joyida yangilanadi — boshqa joylardagi havolalar o'zgarmaydi."""
    COUPLE_IDS[:] = [int(x["id"]) for x in items if x.get("rel") in REL_FAM][:2]
    rel_members = [int(x["id"]) for x in items if x.get("rel") in REL_OTHER and not x.get("mgr")][:8]   # qarindosh-a'zo: o'z vazifalari
    FAMILY_IDS[:] = list(dict.fromkeys(COUPLE_IDS + rel_members))
    MANAGER_IDS[:] = list(dict.fromkeys(int(x["id"]) for x in items if x.get("mgr")))[:3]
    ALL_IDS[:] = list(dict.fromkeys(FAMILY_IDS + MANAGER_IDS))
    _ROSTER_REL.clear()
    _ROSTER_REL.update({int(x["id"]): x.get("rel") or "" for x in items})
    _ROSTER_LIB.clear()
    _ROSTER_LIB.update(int(x["id"]) for x in items if x.get("lib"))


async def roster_get() -> list:
    v = _rjson(await kv_get("roster"), None)
    if isinstance(v, list) and v:
        return v
    seed = [{"id": u, "rel": "er" if i == 0 else "xotin", "mgr": u in MANAGER_IDS} for i, u in enumerate(FAMILY_IDS)]
    seed += [{"id": u, "rel": "boshqa", "mgr": True} for u in MANAGER_IDS if u not in FAMILY_IDS]
    if seed:
        await kv_set("roster", json.dumps(seed))
    return seed


async def roster_load():
    roster_apply(await roster_get())


def _roster_out(items, uid):
    rels = {**REL_FAM, **REL_OTHER}
    return [{"id": int(x["id"]), "name": member_name(int(x["id"])), "rel": x.get("rel") or "", "rel_t": rels.get(x.get("rel") or "", ""),
             "mgr": bool(x.get("mgr")), "fam": x.get("rel") in REL_FAM or not x.get("mgr"), "me": int(x["id"]) == uid,
             "lib": bool(x.get("lib")), "relative": x.get("rel") in REL_OTHER and not x.get("mgr"),
             "opened": bool((_members.get(int(x["id"])) or {}).get("name"))} for x in items]


@api
async def f_roster(request, body):
    """GET — a'zolar; POST {action: add|edit|remove, id, rel, mgr, name} — faqat Menejer."""
    uid = request["uid"]
    items = await roster_get()
    if request.method == "GET":
        return {"items": _roster_out(items, uid), "rels_fam": REL_FAM, "rels_other": REL_OTHER, "can_edit": can_manage(uid)}
    if not can_manage(uid):
        raise FamError("A’zolarni faqat Menejer qo‘shadi va o‘zgartiradi.", 403)
    act = str(body.get("action") or "")
    try:
        tid = int(str(body.get("id") or "").strip())
    except ValueError:
        raise FamError("Telegram ID — faqat raqam (a’zo botga /myid yozib bilib oladi).")
    if not (10000 <= tid < 10 ** 13):
        raise FamError("Telegram ID noto‘g‘ri ko‘rinadi.")
    cur = next((x for x in items if int(x["id"]) == tid), None)
    if act == "remove":
        if not cur:
            raise FamError("Bunday a’zo yo‘q.", 404)
        rest = [x for x in items if int(x["id"]) != tid]
        if not any(x.get("mgr") for x in rest):
            raise FamError("Kamida bitta Menejer qolishi kerak.")
        items = rest
    elif act in ("add", "edit"):
        rel = str(body.get("rel") or "")
        if rel not in REL_FAM and rel not in REL_OTHER:
            raise FamError("Qarindoshlikni tanlang.")
        mgr = bool(body.get("mgr"))                                # qarindosh: Menejer — boshqaruv; bo'lmasa — o'z bo'limlari bilan a'zo
        if act == "add" and cur:
            raise FamError("Bu a’zo allaqachon ro‘yxatda.")
        if act == "edit" and not cur:
            raise FamError("Bunday a’zo yo‘q.", 404)
        others = [x for x in items if int(x["id"]) != tid]
        if rel in REL_FAM and sum(1 for x in others if x.get("rel") in REL_FAM) >= 2:
            raise FamError("Er va xotin uchun 2 ta o‘rin band. Avval birini o‘zgartiring.")
        if rel in REL_FAM and any(x.get("rel") == rel for x in others):
            raise FamError(f"«{REL_FAM[rel]}» allaqachon bor.")
        if mgr and sum(1 for x in others if x.get("mgr")) >= 3:
            raise FamError("Ko‘pi bilan 3 ta Menejer.")
        if not mgr and not any(x.get("mgr") for x in others):
            raise FamError("Kamida bitta Menejer qolishi kerak.")
        new = {"id": tid, "rel": rel, "mgr": mgr, "lib": bool(body.get("lib")) and rel in REL_OTHER and not mgr}
        items = others + [new] if act == "add" else [new if int(x["id"]) == tid else x for x in items]
        nm = str(body.get("name") or "").strip()[:40]
        if tid not in _members:
            _members[tid] = {"user_id": tid, "name": nm or None, "emoji": None, "morning": "07:00", "evening": "23:55", "remind_before": 0}
            await db.execute("INSERT INTO members(user_id, name, morning, evening, remind_before) VALUES(?, ?, '07:00', '23:55', 0) "
                             "ON CONFLICT(user_id) DO NOTHING", tid, nm or None)
        elif nm:
            _members[tid]["name"] = nm
            await db.execute("UPDATE members SET name=? WHERE user_id=?", nm, tid)
    else:
        raise FamError("Noma’lum amal.")
    await kv_set("roster", json.dumps(items))
    roster_apply(items)
    _rc.clear()
    rels = {**REL_FAM, **REL_OTHER}
    try:              # entity_id — INTEGER (Postgres): katta Telegram ID sig'maydi → ID matnda, entity_id = 0
        await audit(uid, "edit", "member", 0, f"👥 {'qo‘shildi' if act == 'add' else 'o‘chirildi' if act == 'remove' else 'o‘zgardi'}: "
                    f"{member_name(tid)} ({rels.get(str(body.get('rel') or (cur or {}).get('rel') or ''), '')}, ID {tid})")
    except Exception:
        log.exception("A’zolar tarixiga yozib bo‘lmadi")
    return {"ok": True, "items": _roster_out(items, uid)}


def _managers_out():
    return [{"id": u, "name": member_name(u)} for u in MANAGER_IDS]


@api
async def f_me(request, body):
    uid = request["uid"]
    m = _members.get(uid) or {}
    return {"me": {"id": uid, "name": member_name(uid), "emoji": m.get("emoji") or "", "morning": m.get("morning") or "07:00",
                   "evening": m.get("evening") or "23:55", "before": m.get("remind_before") or 0, "school": await school_linked(uid),
                   "school_bot": (SCHOOL_BOT_URL() if SCHOOL_BOT_URL and await school_linked(uid) else None),
                   "school_bot_main": bool(SCHOOL_BOT_MAIN and SCHOOL_BOT_MAIN())},
            "role": "manager" if is_manager(uid) else "member", "spouse": spouse_of(uid), "members": _members_out(uid), "relative": is_relative(uid),
            "managers": _managers_out(), "norms_by_manager": bool(MANAGER_IDS), "today": d_iso(today()),
            "hijri": hijri_str(today()), "event": (lambda e: {"icon": e[0], "title": e[1]} if e else None)(islamic_event(today())),
            "next_event": (upcoming_events(today() + timedelta(days=1), 45) or [None])[0],
            "nav": _rjson(await kv_get(f"nav:{uid}"), None), "nudge": NUDGE_ON, "kurs": await kurs_mini(uid), "coins": await coin_balance(uid, "")}


@api
async def f_day(request, body):
    d = _date(request.query.get("d"))
    dm = await done_map(d, d)
    items = []
    for t in tasks_on(d, all_=True, viewer=request["uid"]):
        x = task_out(t, dm, d)
        # 🌸 uzrli kun — faqat egasi va Menejerga ko'rinadi (boshqalarga oddiy vazifa bo'lib turadi)
        x["excused"] = task_excused(t, d) and can_see_exc(request["uid"], t["owner_id"])
        items.append(x)
    sp = None
    uid = request["uid"]
    if uid in FAMILY_IDS and d <= today():
        n = await norms_of(uid)
        if n["quran_pages"] or n["qazo_per_day"] or n["book_pages"]:
            day = await spirit_day(uid, d)
            sp = {"quran": day["quran"], "quran_need": n["quran_pages"], "qazo": day["qazo_rak"], "qazo_need": n["qazo_per_day"],
                  "books": await book_pages_between(uid, d, d), "books_need": n["book_pages"]}
    return {"day": d_iso(d), "label": f"{WD[d.weekday()]}, {uz_day(d)}", "items": items,
            "is_today": d == today(), "members": _members_out(request["uid"]), "spirit": sp}


@api
async def f_task(request, body):
    uid = request["uid"]
    if body.get("delete"):
        t = _tasks.get(int(body.get("id") or 0))
        if not t:
            raise FamError("Vazifa topilmadi.", 404)
        if not can_touch_task(uid, t["owner_id"], t):
            raise FamError("Turmush o‘rtog‘ingizning vazifasini faqat ko‘ra olasiz.", 403)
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
            dn = [dict(x) for x in await db.fetch("SELECT task_id, day, by_id, at FROM done WHERE task_id=?", t["id"])]
            sk = [dict(x) for x in await db.fetch("SELECT task_id, day FROM skips WHERE task_id=?", t["id"])]
            await audit(uid, "delete", "task", t["id"], t["title"], {"row": dict(t), "children": {"done": dn, "skips": sk}}, private=t.get("private"))
            await db.execute("DELETE FROM tasks WHERE id=?", t["id"])
            await db.execute("DELETE FROM done WHERE task_id=?", t["id"])
            _tasks.pop(t["id"], None)
        return {"ok": True}
    title = " ".join(str(body.get("title") or "").split())[:200]
    if len(title) < 2:
        raise FamError("Vazifani yozing.")
    note = str(body.get("note") or "").strip()[:500]
    owner = uid if is_relative(uid) else _owner(uid, body.get("owner"))      # qarindosh-a'zo — faqat o'ziga vazifa
    priv = 1 if body.get("private") else 0
    if priv:
        if uid not in FAMILY_IDS:
            raise FamError("Shaxsiy vazifa — faqat o‘zingizga.")
        owner = uid
    if not can_touch_task(uid, owner):
        raise FamError("Turmush o‘rtog‘ingizga vazifani Menejer qo‘shadi. O‘zingizga yoki «Ikkalamiz»ga qo‘shing.", 403)
    start = _date(body.get("date"))
    tm = _hhmm(body.get("time"))
    rep = body.get("repeat") if body.get("repeat") in REPEATS else "none"
    days = ",".join(str(int(x)) for x in sorted({int(x) for x in (body.get("days") or []) if str(x).isdigit() and 0 <= int(x) <= 6}))
    if rep == "days" and not days:
        raise FamError("Hafta kunlarini tanlang.")
    exc = 1 if body.get("excusable") else 0
    if body.get("id"):
        t = _tasks.get(int(body["id"]))
        if not t:
            raise FamError("Vazifa topilmadi.", 404)
        if not can_touch_task(uid, t["owner_id"], t):
            raise FamError("Turmush o‘rtog‘ingizning vazifasini faqat ko‘ra olasiz.", 403)
        if priv and t.get("created_by") != uid:
            priv = 0
        before = dict(t)
        await db.execute("UPDATE tasks SET title=?, note=?, owner_id=?, start_date=?, time=?, repeat=?, days=?, excusable=?, private=? WHERE id=?",
                         title, note or None, owner, d_iso(start), tm, rep, days or None, exc, priv, t["id"])
        await audit(uid, "edit", "task", t["id"], title, private=priv, before=before,
                    after={**before, "title": title, "note": note or None, "owner_id": owner, "start_date": d_iso(start), "time": tm, "repeat": rep,
                           "days": days or None, "excusable": exc, "private": priv})
        t.update({"title": title, "note": note or None, "owner_id": owner, "start_date": d_iso(start), "time": tm,
                  "repeat": rep, "days": days or None, "excusable": exc, "private": priv})
        return {"ok": True, "id": t["id"]}
    tid = await db.insert("INSERT INTO tasks(title, note, owner_id, start_date, time, repeat, days, created_by, created_at, excusable, private) "
                          "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id", title, note or None, owner, d_iso(start), tm, rep,
                          days or None, uid, now().strftime("%Y-%m-%d %H:%M"), exc, priv)
    _tasks[tid] = {"id": tid, "title": title, "note": note or None, "owner_id": owner, "start_date": d_iso(start), "end_date": None,
                   "time": tm, "repeat": rep, "days": days or None, "created_by": uid, "excusable": exc, "private": priv}
    if request.app.get("fam_bot") and not priv:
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
    if not can_touch_task(uid, t["owner_id"], t):
        raise FamError("Turmush o‘rtog‘ingizning vazifasini faqat ko‘ra olasiz — belgilashni o‘zi qiladi.", 403)
    d = _date(body.get("day"))
    if d > today():
        raise FamError("Kelajakdagi vazifani hali belgilab bo‘lmaydi.")
    if body.get("done", True):
        await db.execute("INSERT INTO done(task_id, day, by_id, at) VALUES(?, ?, ?, ?) ON CONFLICT DO NOTHING",
                         t["id"], d_iso(d), uid, now().strftime("%Y-%m-%d %H:%M"))
    else:
        await db.execute("DELETE FROM done WHERE task_id=? AND day=?", t["id"], d_iso(d))
    return {"ok": True}


PERIODS = ("day", "week", "month", "year", "all")
_first_day = [None]


def period_bounds(period: str, offset: int = 0):
    t = today()
    if period == "day":
        d = t - timedelta(days=offset)
        return d, d, f"{uz_day(d)}, {WD[d.weekday()].lower()}"
    if period == "year":
        y = t.year - offset
        return date(y, 1, 1), date(y, 12, 31), f"{y}-yil"
    if period == "all":
        a = _first_day[0] or t
        return a, t, f"Umumiy — {uz_day(a)} {a.year}dan"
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
                       "owner": r["owner_id"], "pct": min(100, round(100 * r["progress"] / r["target"])) if r["target"] else 0,
                       "kind": r["kind"] or "count", "can_edit": can_touch_task(request["uid"], r["owner_id"])}
                      for r in rows]}


@api
async def f_goal(request, body):
    uid = request["uid"]
    if body.get("id"):
        g = await db.fetchrow("SELECT * FROM goals WHERE id=?", int(body["id"]))
        if not g:
            raise FamError("Maqsad topilmadi.", 404)
        if not can_touch_task(uid, g["owner_id"]):
            raise FamError("Turmush o‘rtog‘ingizning maqsadini faqat ko‘ra olasiz.", 403)
        if body.get("delete"):
            await audit(uid, "delete", "goal", g["id"], g["title"], {"row": g})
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
    kind = "once" if body.get("kind") == "once" else "count"
    try:
        target = 1 if kind == "once" else int(body.get("target") or 0)
    except (TypeError, ValueError):
        target = 0
    if not 1 <= target <= 100000:
        raise FamError("Nechta/necha marta ekanini kiriting (1 dan katta).")
    unit = "" if kind == "once" else " ".join(str(body.get("unit") or "").split())[:30]
    owner = uid if is_relative(uid) else _owner(uid, body.get("owner"))      # qarindosh-a'zo — faqat o'ziga vazifa
    if not can_touch_task(uid, owner):
        raise FamError("Turmush o‘rtog‘ingizga maqsadni Menejer qo‘yadi. O‘zingizga yoki «Ikkalamiz»ga qo‘ying.", 403)
    if body.get("id"):
        g0 = await db.fetchrow("SELECT * FROM goals WHERE id=?", int(body["id"]))
        await db.execute("UPDATE goals SET title=?, unit=?, target=?, owner_id=?, kind=? WHERE id=?", title, unit or None, target, owner, kind, int(body["id"]))
        await audit(uid, "edit", "goal", int(body["id"]), title, before=g0, after=await db.fetchrow("SELECT * FROM goals WHERE id=?", int(body["id"])))
        return {"ok": True}
    period = body.get("period") if body.get("period") in ("week", "month") else "week"
    start, _e, _l = period_bounds(period, max(0, int(body.get("offset") or 0)))
    gid = await db.insert("INSERT INTO goals(title, unit, target, progress, owner_id, period, period_start, created_by, created_at, kind) "
                          "VALUES(?, ?, ?, 0, ?, ?, ?, ?, ?, ?) RETURNING id", title, unit or None, target, owner, period, d_iso(start),
                          uid, now().strftime("%Y-%m-%d %H:%M"), kind)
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
            if b and body.get("price"):
                it = await db.fetchrow("SELECT title FROM shop WHERE id=?", sid)
                await add_expense(uid, uid if uid in FAMILY_IDS else None, _amount(body.get("price")), it["title"] if it else "Xarid",
                                  body.get("category") or "ehtiyoj", body.get("method") or "naqd", d_iso(today()), sid,
                                  area=body.get("area") or "oziq")
            if not b:
                await db.execute("DELETE FROM expenses WHERE shop_id=?", sid)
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


async def first_data_day() -> date:
    best = today()
    for sql in ("SELECT MIN(start_date) AS d FROM tasks", "SELECT MIN(day) AS d FROM spirit_log", "SELECT MIN(day) AS d FROM done",
                "SELECT MIN(day) AS d FROM expenses", "SELECT MIN(day) AS d FROM book_log"):
        r = await db.fetchrow(sql)
        if r and r["d"]:
            best = min(best, d_parse(r["d"]))
    return max(best, today() - timedelta(days=3 * 366))


@api
async def f_stats(request, body):
    period = request.query.get("period") if request.query.get("period") in PERIODS else "week"
    if period == "all":
        _first_day[0] = await first_data_day()
    start, end, label = period_bounds(period, max(0, int(request.query.get("offset") or 0)))
    last = min(end, today())
    dm = await done_map(start, last) if start <= last else {}
    people = {u: {"id": u, "name": member_name(u), "own": 0, "own_done": 0, "did": 0} for u in FAMILY_IDS if can_view(request["uid"], u)}
    common = {"total": 0, "done": 0}
    days, missed = [], {}
    d = start
    while d <= last:
        occ = tasks_on(d, viewer=request["uid"])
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
        lg = await _slog(u, d_iso(start), d_iso(last))
        pages = sum(v for k, v in (await book_daily(u)).items() if d_iso(start) <= k <= d_iso(last))
        fin = (await db.fetchrow("SELECT COUNT(*) AS n FROM books WHERE user_id=? AND finished BETWEEN ? AND ?", u, d_iso(start), d_iso(last)))["n"]
        q, z = sum(x["quran"] for x in lg), sum(x["qazo_rak"] for x in lg)
        p["fixed"] = await fixed_stats(u, start, last) if start <= last else []
        p["excused_days"] = sum(1 for i in range(nd) if is_excused(u, start + timedelta(days=i))) if can_see_exc(request["uid"], u) else 0
        p["spirit"] = {"quran": q, "quran_need": n["quran_pages"] * nd, "qazo": z, "qazo_need": n["qazo_per_day"] * nd,
                       "book_need": n["book_pages"] * nd,
                       "quran_days": sum(1 for x in lg if n["quran_pages"] and x["quran"] >= n["quran_pages"]),
                       "qazo_days": sum(1 for x in lg if n["qazo_per_day"] and x["qazo_rak"] >= n["qazo_per_day"]),
                       "days": nd, "book_pages": pages, "books_done": fin}
    tot = sum(x["total"] for x in days)
    dn = sum(x["done"] for x in days)
    if period in ("week", "month"):
        g = await db.fetch("SELECT target, progress FROM goals WHERE period=? AND period_start=?", period, d_iso(start))
    else:
        g = await db.fetch("SELECT target, progress FROM goals WHERE period_start BETWEEN ? AND ?", d_iso(start - timedelta(days=31)), d_iso(end))
    ex = await expense_summary(start, end, request["uid"])
    if period != "all":
        pe = start - timedelta(days=1)
        ps = pe - (min(end, today()) - start)
        ex["by_area"] = area_stats(ex["rows"], (await expense_summary(ps, pe, request["uid"]))["rows"])
    return {"period": period, "label": label, "days": days, "people": list(people.values()), "start": d_iso(start), "end": d_iso(min(end, today())),
            "expenses": {k: ex[k] for k in ("total", "by_cat", "by_method", "by_user", "top", "count", "by_area")}, "cats": EXP_CATS, "methods": EXP_METHODS,
            "areas": {k: list(v) for k, v in EXP_AREAS.items()},
            "books_done": [{"title": r["title"], "user": r["user_id"], "day": r["finished"]} for r in await db.fetch(
                "SELECT title, user_id, finished FROM books WHERE finished BETWEEN ? AND ? ORDER BY finished", d_iso(start), d_iso(end))],
            "common": {**common, "rate": round(100 * common["done"] / common["total"]) if common["total"] else None},
            "total": tot, "done": dn, "rate": round(100 * dn / tot) if tot else None,
            "missed": [{"title": _tasks[k]["title"], "n": v} for k, v in sorted(missed.items(), key=lambda x: -x[1])[:5] if k in _tasks],
            "goals": {"total": len(g), "reached": sum(1 for x in g if x["progress"] >= x["target"])}}


@api
async def f_settings(request, body):
    uid = request["uid"]
    if "nav" in body and "name" not in body:
        return await _save_nav(uid, body.get("nav"))
    m = _members[uid]
    name = " ".join(str(body.get("name") or "").split())[:40] or m.get("name") or "A’zo"
    emoji = str(body.get("emoji") or "")[:4]
    await db.execute("UPDATE members SET name=?, emoji=? WHERE user_id=?", name, emoji, uid)
    m.update({"name": name, "emoji": emoji})
    return {"ok": True}


# ---------------------------- Pastki menyu: har kim o'zi sozlaydi ----------------------------
NAV_KEYS = ("today", "spirit", "books", "money", "goals", "work", "stats")


async def _save_nav(uid, nav):
    """nav: [{key, hidden, label, icon}] tartib bilan; None — standart holatga qaytarish."""
    if nav is None:
        await kv_del(f"nav:{uid}")
        return {"ok": True, "nav": None}
    if not isinstance(nav, list):
        raise FamError("Menyu noto‘g‘ri.")
    out, seen = [], set()
    for x in nav:
        k = str((x or {}).get("key") or "")
        if k not in NAV_KEYS or k in seen:
            continue
        seen.add(k)
        lbl = " ".join(str(x.get("label") or "").split())[:14]
        ico = str(x.get("icon") or "").strip()[:4]
        out.append({"key": k, "hidden": bool(x.get("hidden")) and k != "today", "label": lbl, "icon": ico})
    for k in NAV_KEYS:
        if k not in seen:
            out.append({"key": k, "hidden": False, "label": "", "icon": ""})
    await kv_set(f"nav:{uid}", json.dumps(out, ensure_ascii=False))
    return {"ok": True, "nav": out}


# ---------------------------- Sherikka turtki (👋 Eslatib qo'y) ----------------------------
NUDGE_ON = True             # turtki xabari (matn tasdiqlangan)
NUDGE_DAY_MAX = 5         # bir kishi kuniga ko'pi bilan
NUDGE_GAP_MIN = 120       # bitta narsaga takroriy turtki oralig'i, daqiqa


def nudge_task_text(sender: str, title: str) -> str:
    return f"👋 <b>{esc(sender)}</b> eslatmoqda: «{esc(title)}» hali bajarilmagan. Imkon bo‘lsa, bugun bajaring 🙂"


def nudge_shop_text(sender: str, items: list) -> str:
    more = f" va yana {len(items) - 5} ta" if len(items) > 5 else ""
    return f"👋 <b>{esc(sender)}</b> eslatmoqda: xaridlar ro‘yxatida {len(items)} ta narsa bor — {esc(', '.join(items[:5]))}{more}."


@api
async def f_nudge(request, body):
    """{kind:"task", id} — sherikning bajarilmagan vazifasi; {kind:"shop"} — olinmagan xaridlar."""
    uid = request["uid"]
    if not NUDGE_ON:
        raise FamError("Bu imkoniyat hali yoqilmagan.", 403)
    kind = body.get("kind")
    sent_today = _rjson(await kv_get(f"nudge:{uid}:{d_iso(today())}"), {})
    if sum(1 for _ in sent_today) >= NUDGE_DAY_MAX:
        raise FamError(f"Bugun {NUDGE_DAY_MAX} marta eslatdingiz — ertaga yana bo‘ladi.", 429)
    if kind == "task":
        t = _tasks.get(int(body.get("id") or 0))
        if not t or not visible(t, uid):
            raise FamError("Vazifa topilmadi.", 404)
        if t["owner_id"] == uid:
            raise FamError("Bu o‘zingizning vazifangiz.")
        target = t["owner_id"] or spouse_of(uid)
        if not target or target == uid or target not in FAMILY_IDS:
            raise FamError("Bu vazifani kimga eslatish noma’lum.")
        if (t["id"], d_iso(today())) in await done_map(today(), today()):
            raise FamError("Bu vazifa allaqachon bajarilgan 👍")
        key, text = f"t{t['id']}", nudge_task_text(member_name(uid), t["title"])
    elif kind == "shop":
        target = spouse_of(uid)
        items = [r["title"] for r in await db.fetch("SELECT title FROM shop WHERE bought=0 ORDER BY id")]
        if not target or target not in FAMILY_IDS:
            raise FamError("Eslatadigan odam yo‘q.")
        if not items:
            raise FamError("Ro‘yxat bo‘sh — eslatadigan narsa yo‘q.")
        key, text = "shop", nudge_shop_text(member_name(uid), items)
    else:
        raise FamError("Nimani eslatishni tanlang.")
    last = sent_today.get(key)
    if last and (now() - datetime.fromisoformat(last)).total_seconds() < NUDGE_GAP_MIN * 60:
        raise FamError("Buni yaqinda eslatgansiz — biroz kuting.", 429)
    bot = request.app.get("fam_bot")
    if bot:
        await _notify(bot, target, text, app_kb(go="shop" if key == "shop" else f"today-{t['id']}"))
    sent_today[key] = now().isoformat(timespec="seconds")
    await kv_set(f"nudge:{uid}:{d_iso(today())}", json.dumps(sent_today))
    return {"ok": True, "to": member_name(target), "left": NUDGE_DAY_MAX - len(sent_today)}


# ---------------------------- Eslatma vaqtlari — faqat Menejer ----------------------------
_cfg = {"weekly_time": "14:00"}


@api
async def f_reminders(request, body):
    uid = request["uid"]
    out = [{"id": u, "name": member_name(u), "role": "member", "morning": (_members.get(u) or {}).get("morning") or "07:00",
            "evening": (_members.get(u) or {}).get("evening") or "23:55", "before": (_members.get(u) or {}).get("remind_before") or 0}
           for u in FAMILY_IDS]
    out += [{"id": u, "name": member_name(u), "role": "manager", "evening": (_members.get(u) or {}).get("evening") or "23:56"}
            for u in MANAGER_IDS if u not in FAMILY_IDS]
    return {"items": out, "weekly_time": _cfg["weekly_time"], "can_manage": can_manage(uid)}


@api
async def f_reminders_save(request, body):
    """Menejer: {user, morning, evening, before} — bir kishiga; {weekly_time} — haftalik eslatma vaqti."""
    uid = request["uid"]
    if not can_manage(uid):
        raise FamError("Eslatma vaqtlarini Menejer belgilaydi.", 403)
    if body.get("weekly_time"):
        wt = _hhmm(body.get("weekly_time"), "Haftalik eslatma vaqti", empty_ok=False)
        _cfg["weekly_time"] = wt
        await kv_set("weekly_time", wt)
        return {"ok": True}
    try:
        person = int(body.get("user"))
    except (TypeError, ValueError):
        raise FamError("Kimga ekanini tanlang.")
    if person not in ALL_IDS:
        raise FamError("Kimga ekanini tanlang.")
    m = _members[person]
    evening = _hhmm(body.get("evening"), "Kechki vaqt", empty_ok=False)
    if person in FAMILY_IDS:
        morning = _hhmm(body.get("morning"), "Ertalabki vaqt", empty_ok=False)
        before = int(body.get("before") or 0)
        if before not in (0, 5, 10, 15, 30, 60):
            before = 0
    else:
        morning, before = m.get("morning") or "07:00", 0
    await db.execute("UPDATE members SET morning=?, evening=?, remind_before=? WHERE user_id=?", morning, evening, before, person)
    m.update({"morning": morning, "evening": evening, "remind_before": before})
    return {"ok": True}


_PAGE_CACHE: dict = {}


async def page(request):
    """Ilova sahifasi gzip bilan siqib yuboriladi; fayl o'zgarsa kesh yangilanadi, ETag bilan 304."""
    import gzip
    st = WEBAPP.stat()
    key = (st.st_mtime_ns, st.st_size)
    if _PAGE_CACHE.get("key") != key:
        raw = WEBAPP.read_bytes()
        _PAGE_CACHE.update(key=key, raw=raw, gz=gzip.compress(raw, 9), etag=f'"{st.st_mtime_ns:x}-{st.st_size:x}"')
    headers = {"Cache-Control": "no-cache", "ETag": _PAGE_CACHE["etag"], "Vary": "Accept-Encoding"}
    if _PAGE_CACHE["etag"] in request.headers.get("If-None-Match", ""):
        return web.Response(status=304, headers=headers)
    if "gzip" in request.headers.get("Accept-Encoding", "").lower():
        headers["Content-Encoding"] = "gzip"
        return web.Response(body=_PAGE_CACHE["gz"], content_type="text/html", charset="utf-8", headers=headers)
    return web.Response(body=_PAGE_CACHE["raw"], content_type="text/html", charset="utf-8", headers=headers)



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
    if not can_view(uid, v):
        raise FamError("Bu a’zoning ma’lumotlari sizga ochiq emas.", 403)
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
            "qazo_total": r.get("qazo_total") or 0, "quran_start": r.get("quran_start") or 1, "book_pages": r.get("book_pages") or 0}


AUDIO_MIN_PER_PAGE = 2      # 🎧 audio kitob: shuncha daqiqa eshitish = 1 bet (maktab boti bilan bir xil)


def audio_eq(mins) -> int:
    return (int(mins or 0) + AUDIO_MIN_PER_PAGE // 2) // AUDIO_MIN_PER_PAGE


async def book_daily(person) -> dict:
    """{kun: o'sha kuni barcha kitoblardan o'qilgan betlar} — bitta so'rov bilan (uzoq davr statistikasi uchun).
    🎧 audio kitobda yozuvlar daqiqada — betga aylantiriladi (2 daqiqa = 1 bet)."""
    rows = await db.fetch("SELECT id, start_page, fmt FROM books WHERE user_id=?", person)
    starts = {r["id"]: r["start_page"] or 0 for r in rows}
    audio = {r["id"] for r in rows if r["fmt"] == "audio"}
    out: dict = {}
    if not starts:
        return out
    prev = dict(starts)
    for r in await db.fetch("SELECT l.book_id, l.day, l.page FROM book_log l JOIN books b ON b.id = l.book_id WHERE b.user_id=? "
                            "ORDER BY l.book_id, l.day", person):
        inc = max(0, r["page"] - prev.get(r["book_id"], 0))
        prev[r["book_id"]] = max(prev.get(r["book_id"], 0), r["page"])
        if inc and r["book_id"] in audio:
            inc = audio_eq(inc)
        if inc:
            out[r["day"]] = out.get(r["day"], 0) + inc
    return out


async def book_pages_between(person, a: date, b: date) -> int:
    """Shu kunlarda barcha kitoblardan o'qilgan betlar."""
    m = await book_daily(person)
    return sum(v for k, v in m.items() if d_iso(a) <= k <= d_iso(b))


async def spirit_day(person, d: date) -> dict:
    r = await db.fetchrow("SELECT quran, qazo, qazo_rak FROM spirit_log WHERE user_id=? AND day=?", person, d_iso(d)) or {}
    return {"quran": r.get("quran") or 0, "qazo": r.get("qazo") or 0, "qazo_rak": r.get("qazo_rak") or 0}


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
        x = {k: b[k] for k in ("id", "title", "author", "pages", "current", "status", "started", "due", "finished", "rating")}
        x["fmt"] = b["fmt"] or ""
        x["link"] = dict(b).get("link") or ""
        x["private"] = bool(b["private"])
        x["created"] = (b["created_at"] or "")[:10]
        x["has_notes"] = bool(b["summary"])
        x["author"] = x["author"] or ""
        if b["status"] == "reading":
            x.update(_book_calc(b, base.get(b["id"], b["start_page"] or 0)))
        out[b["status"] if b["status"] in out else "want"].append(x)
    out["done"].sort(key=lambda x: x["finished"] or "", reverse=True)
    return out


async def quran_state(person, n: dict) -> dict:
    """Mushafdagi joy: oxirgi yozilgan betlardan keyingi bet; xatm — 604-betgacha yetib borilgan safar soni."""
    total = (await db.fetchrow("SELECT COALESCE(SUM(quran), 0) AS s FROM spirit_log WHERE user_id=?", person))["s"] or 0
    logs = await db.fetch("SELECT p_from, p_to FROM quran_log WHERE user_id=? ORDER BY id", person)
    if logs:
        last = logs[-1]
        xatm = sum(1 for r in logs if r["p_to"] == QURAN_PAGES or r["p_from"] > r["p_to"])
        return {"pos": last["p_to"] % QURAN_PAGES + 1, "xatm": xatm, "total": total, "last": [last["p_from"], last["p_to"]]}
    start = n["quran_start"] or 1
    pos0 = start - 1 + total
    return {"pos": pos0 % QURAN_PAGES + 1, "xatm": pos0 // QURAN_PAGES, "total": total, "last": None}


def quran_pages(p_from: int, p_to: int) -> int:
    return p_to - p_from + 1 if p_from <= p_to else (QURAN_PAGES - p_from + 1) + p_to


async def quran_ranges(person, d: date) -> list:
    return [{"id": r["id"], "from": r["p_from"], "to": r["p_to"], "pages": r["pages"]} for r in await db.fetch(
        "SELECT id, p_from, p_to, pages FROM quran_log WHERE user_id=? AND day=? ORDER BY id", person, d_iso(d))]


async def quran_add(uid, person, d: date, body) -> dict:
    """Qur'on faqat «qaysi betlar» bilan yoziladi: {from, to} (to < from — 604-betdan o'tib boshidan davom etgan) yoki {range_id, delete}."""
    if body.get("range_id"):
        r = await db.fetchrow("SELECT * FROM quran_log WHERE id=? AND user_id=?", int(body["range_id"]), person)
        if not r:
            raise FamError("Yozuv topilmadi.", 404)
        await db.execute("DELETE FROM quran_log WHERE id=?", r["id"])
        await db.execute("UPDATE spirit_log SET quran=CASE WHEN quran > ? THEN quran - ? ELSE 0 END WHERE user_id=? AND day=?",
                         r["pages"], r["pages"], person, r["day"])
        return {"ok": True}
    if body.get("from") in (None, "") or body.get("to") in (None, ""):
        raise FamError("Qur’onning nechanchi betlarini o‘qiganingizni yozing (dan — gacha).")
    a = _pint(body.get("from"), "Qaysi betdan", 1, QURAN_PAGES)
    b = _pint(body.get("to"), "Qaysi betgacha", 1, QURAN_PAGES)
    pages = quran_pages(a, b)
    if pages > 120:
        raise FamError("Bir yozuvda 120 betdan ko‘p bo‘lmasin — betlarni tekshiring.")
    await db.execute("INSERT INTO quran_log(user_id, day, p_from, p_to, pages, created_by, created_at) VALUES(?, ?, ?, ?, ?, ?, ?)",
                     person, d_iso(d), a, b, pages, uid, now().strftime("%Y-%m-%d %H:%M"))
    await db.execute("INSERT INTO spirit_log(user_id, day, quran) VALUES(?, ?, ?) ON CONFLICT(user_id, day) DO UPDATE SET quran=spirit_log.quran + excluded.quran",
                     person, d_iso(d), pages)
    return {"ok": True, "pages": pages}


async def qazo_state(person, n: dict) -> dict:
    done = (await db.fetchrow("SELECT COALESCE(SUM(qazo), 0) AS s FROM spirit_log WHERE user_id=?", person))["s"] or 0
    missed = (await db.fetchrow("SELECT COUNT(*) AS c FROM prayer_log WHERE user_id=? AND status='missed'", person))["c"] or 0
    owed = (n["qazo_total"] or 0) + missed
    left = max(0, owed - done) if owed else None
    left_rak = (await qazo_rows(person))["left_rak"] if left and n["qazo_per_day"] else 0
    eta = d_iso(today() + timedelta(days=-(-left_rak // n["qazo_per_day"]) - 1)) if left_rak and n["qazo_per_day"] else None
    return {"done_total": done, "left": left, "eta": eta}


@api
async def f_spirit(request, body):
    uid = request["uid"]
    person = _person(uid, request.query.get("user"))
    n = await norms_of(person)
    t = today()
    week = []
    rows = {r["day"]: r for r in await _slog(person, d_iso(t - timedelta(days=6)))}
    for i in range(6, -1, -1):
        d = t - timedelta(days=i)
        r = rows.get(d_iso(d)) or {}
        week.append({"day": d_iso(d), "wd": WD_SHORT[d.weekday()], "quran": r.get("quran") or 0, "qazo": r.get("qazo_rak") or 0})
    td = await spirit_day(person, t)
    td["qazo_cnt"], td["qazo"] = td["qazo"], td["qazo_rak"]          # me'yor rakatda: «bugun» ham rakatda
    td["books"] = await book_pages_between(person, t, t)
    td["ranges"] = await quran_ranges(person, t)
    return {"user": person, "name": member_name(person), "norms": n, "today": td,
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
    if kind == "quran":
        return await quran_add(uid, person, d, body)
    sd = await spirit_day(person, d)
    cur = sd[kind]
    if "value" in body:
        val = _pint(body.get("value"), "Soni", 0, 2000, 0)
    else:
        val = max(0, min(2000, cur + _pint(body.get("delta"), "Soni", -2000, 2000, 0)))
    await db.execute(f"INSERT INTO spirit_log(user_id, day, {kind}) VALUES(?, ?, ?) "
                     f"ON CONFLICT(user_id, day) DO UPDATE SET {kind}=excluded.{kind}", person, d_iso(d), val)
    await _qazo_rak_follow(person, d, cur, val, sd)
    return {"ok": True, "value": val}


@api
async def f_norms(request, body):
    uid = request["uid"]
    person = _person(uid, body.get("user"))
    if not can_set_norms(uid, person):
        raise FamError("Majburiy me’yorlarni Menejer belgilaydi.", 403)
    q = _pint(body.get("quran_pages"), "Qur’on, kuniga bet", 0, 604, 0)
    z = _pint(body.get("qazo_per_day"), "Qazo, kuniga rakat", 0, 300, 0)
    total = _pint(body.get("qazo_total"), "Qazo, jami", 0, 200000, 0)
    start = _pint(body.get("quran_start"), "Qur’on, qaysi betdan", 1, QURAN_PAGES, 1)
    bp = _pint(body.get("book_pages"), "Kitob, kuniga bet", 0, 2000, 0)
    now_s = now().strftime("%Y-%m-%d %H:%M")
    await db.execute("INSERT INTO norms(user_id, quran_pages, qazo_per_day, qazo_total, quran_start, book_pages, set_by, updated_at) "
                     "VALUES(?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET quran_pages=excluded.quran_pages, "
                     "qazo_per_day=excluded.qazo_per_day, qazo_total=excluded.qazo_total, quran_start=excluded.quran_start, "
                     "book_pages=excluded.book_pages, set_by=excluded.set_by, updated_at=excluded.updated_at",
                     person, q, z, total, start, bp, uid, now_s)
    targets = [person]
    if body.get("both") and is_manager(uid):
        # «Ikkalasiga ham»: kunlik me'yorlar (Qur'on, kitob, qazo soni) ikkinchisiga ham; qazo qarzi va mushaf beti — har kimniki o'zida
        for other in FAMILY_IDS:
            if other == person:
                continue
            on = await norms_of(other)
            await db.execute("INSERT INTO norms(user_id, quran_pages, qazo_per_day, qazo_total, quran_start, book_pages, set_by, updated_at) "
                             "VALUES(?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET quran_pages=excluded.quran_pages, "
                             "qazo_per_day=excluded.qazo_per_day, book_pages=excluded.book_pages, set_by=excluded.set_by, "
                             "updated_at=excluded.updated_at", other, q, z, on["qazo_total"], on["quran_start"], bp, uid, now_s)
            targets.append(other)
    if request.app.get("fam_bot"):
        parts = [f"📖 Qur’on — kuniga {q} bet" if q else "", f"📚 Kitob — kuniga {bp} bet" if bp else "",
                 f"🕋 Qazo namoz — kuniga {z} rakat" if z else ""]
        txt = ", ".join(x for x in parts if x) or "me’yorlar olib tashlandi"
        for t_ in targets:
            if t_ != uid:
                await _notify(request.app["fam_bot"], t_, f"🌿 {esc(who_title(uid))} ruhiyat me’yorlarini belgiladi: {esc(txt)}")
    return {"ok": True, "users": targets}


async def _book_row(uid, bid):
    b = await db.fetchrow("SELECT * FROM books WHERE id=?", int(bid))
    if not b:
        raise FamError("Kitob topilmadi.", 404)
    if not can_edit_person(uid, b["user_id"]):
        raise FamError("Faqat o‘z kitoblaringizni o‘zgartirasiz.", 403)
    return b


async def _book_day_pages(bid, d: date) -> int:
    rows = await db.fetch("SELECT day, page FROM book_log WHERE book_id=? AND day <= ? ORDER BY day DESC LIMIT 2", bid, d_iso(d))
    if not rows or rows[0]["day"] != d_iso(d):
        return 0
    prev = rows[1]["page"] if len(rows) > 1 else ((await db.fetchrow("SELECT start_page FROM books WHERE id=?", bid)) or {}).get("start_page") or 0
    return max(0, rows[0]["page"] - prev)


async def _log_page(bid, page):
    await db.execute("INSERT INTO book_log(book_id, day, page) VALUES(?, ?, ?) ON CONFLICT(book_id, day) DO UPDATE SET page=excluded.page",
                     bid, d_iso(today()), page)


async def _book_set_day(b, d: date, val: int) -> dict:
    """✏️ O'tgan kun: shu kitobdan o'sha kuni o'qilgan bet (audio — daqiqa) `val` bo'ladi.
    book_log — yig'ma bet: o'sha kundan keyingi yozuvlar ham farq qadar suriladi, books.current ham."""
    bid, di = b["id"], d_iso(d)
    rows = await db.fetch("SELECT day, page FROM book_log WHERE book_id=? ORDER BY day", bid)
    before = max([b["start_page"] or 0] + [r["page"] for r in rows if r["day"] < di])
    at = next((r["page"] for r in rows if r["day"] == di), None)
    old = max(0, at - before) if at is not None else 0
    delta = val - old
    if b["pages"]:
        delta = min(delta, b["pages"] - (b["current"] or 0))
    if delta:
        await db.execute("UPDATE book_log SET page = page + ? WHERE book_id=? AND day > ?", delta, bid, di)
        await db.execute("INSERT INTO book_log(book_id, day, page) VALUES(?, ?, ?) ON CONFLICT(book_id, day) DO UPDATE SET page=excluded.page",
                         bid, di, before + old + delta)
        cur = max(0, (b["current"] or 0) + delta)
        done = bool(b["pages"]) and cur >= b["pages"]
        last = (await db.fetchrow("SELECT MAX(day) AS m FROM book_log WHERE book_id=?", bid) or {}).get("m") or di
        await db.execute("UPDATE books SET current=?, status=?, finished=? WHERE id=?", cur, "done" if done else b["status"],
                         (b["finished"] or last) if done else b["finished"], bid)
    return {"day": di, "pages": old + delta, "delta": delta}


async def _book_history(b) -> list:
    """Kitobning kunlik yozuvlari (yangisi birinchi): [{day, pages}]."""
    return [{"day": k, "pages": v} for k, v in sorted((await book_daily_one(b["id"])).items(), reverse=True)]


@api
async def f_book(request, body):
    """{user, title, author, pages, status: reading|want, current, due} — yangi; {id, page} — qaysi betga yetdi;
    {id, start, due, pages} — o'qishni boshlash; {id, finish}; {id, delete}; {id, title, author, pages, due} — tahrir."""
    uid = request["uid"]
    t = d_iso(today())
    if body.get("id"):
        b = await _book_row(uid, body["id"])
        if body.get("delete"):
            lg = [dict(x) for x in await db.fetch("SELECT day, page FROM book_log WHERE book_id=?", b["id"])]
            qs = [dict(x) for x in await db.fetch("SELECT text, page, created_at FROM book_quotes WHERE book_id=?", b["id"])]
            await audit(uid, "delete", "book", b["id"], b["title"], {"row": b, "children": {"log": lg, "quotes": qs}})
            await db.execute("DELETE FROM books WHERE id=?", b["id"])
            await db.execute("DELETE FROM book_log WHERE book_id=?", b["id"])
            await db.execute("DELETE FROM book_quotes WHERE book_id=?", b["id"])
            return {"ok": True}
        if body.get("history") or "day_pages" in body:     # ✏️ kitobning o'tgan kunlari — Menejer (oila) / bosh koordinator (maktab)
            if not (can_manage(uid) or request.get("school_dir")):
                raise FamError("O‘tgan kunlarni faqat Menejer tuzatadi.", 403)
            if "day_pages" in body:
                d = _date(body.get("day"))
                if d > today():
                    raise FamError("Kelajakdagi kunni yozib bo‘lmaydi.")
                if d < today() - timedelta(days=800):
                    raise FamError("Sana juda eski.")
                r = await _book_set_day(b, d, _pint(body.get("day_pages"), "Bet", 0, 20000, 0))
                await audit(uid, "edit", "book", b["id"], f"{b['title']}: {r['day']} — {r['pages']}")
                b = await db.fetchrow("SELECT * FROM books WHERE id=?", b["id"])
            return {"ok": True, "days": await _book_history(b), "current": b["current"], "pages": b["pages"], "status": b["status"],
                    "started": b["started"], "fmt": b["fmt"], "today": d_iso(today())}
        if set(body) <= {"id", "private"}:          # 🔒 shaxsiy: maktabdagi «Ustozlar nima o'qiyapti»da nomi ko'rinmaydi (betlari hisobga kiradi)
            await db.execute("UPDATE books SET private=? WHERE id=?", 1 if body.get("private") else None, b["id"])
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
            if "fmt" in body:            # 📖 / 🎧 — boshlashda tanlanadi (hali bet/daqiqa yozilmagan)
                await db.execute("UPDATE books SET fmt=? WHERE id=?", "audio" if body.get("fmt") == "audio" else None, b["id"])
            return {"ok": True}
        title = cur_alpha(" ".join(str(body.get("title") or "").split()))[:150]
        if len(title) < 2:
            raise FamError("Kitob nomini yozing.")
        author = cur_alpha(" ".join(str(body.get("author") or "").split()))[:100]
        pages = _pint(body.get("pages"), "Kitob necha bet", 1, 20000, None)
        if b["status"] == "reading" and not pages:
            raise FamError("O‘qilayotgan kitobning necha betligini yozing.")
        if pages and b["current"] and pages < b["current"]:
            raise FamError(f"Siz {b['current']}-betgacha o‘qigansiz — kitob undan kam bo‘lmasin.")
        due = d_iso(_date(body["due"])) if body.get("due") and b["status"] == "reading" else (b["due"] if b["status"] == "reading" and "due" not in body else None)
        fin = b["finished"]
        if b["status"] == "done" and body.get("finished"):
            fd = _date(body["finished"])
            if fd > today():
                raise FamError("Tugatilgan sana kelajakda bo‘lmasin.")
            fin = d_iso(fd)
        if not body.get("force"):
            d_ = await book_dupes(b["user_id"], title, author or None, exclude=b["id"])
            if d_:
                raise _dupe_error(d_)
        await db.execute("UPDATE books SET title=?, author=?, pages=?, due=?, finished=? WHERE id=?", title, author or None, pages, due, fin, b["id"])
        if "fmt" in body and (body.get("fmt") == "audio") != (b["fmt"] == "audio"):       # 📖 ↔ 🎧 — faqat hali bet/daqiqa yozilmagan kitobda
            if (b["current"] or 0) > (b["start_page"] or 0):
                raise FamError("Bu kitob bo‘yicha bet/daqiqa yozilgan — turini o‘zgartirib bo‘lmaydi. Yangi kitob sifatida qo‘shing.")
            await db.execute("UPDATE books SET fmt=? WHERE id=?", "audio" if body.get("fmt") == "audio" else None, b["id"])
        if "private" in body:
            await db.execute("UPDATE books SET private=? WHERE id=?", 1 if body.get("private") else None, b["id"])
        await audit(uid, "edit", "book", b["id"], title, before=b, after=await db.fetchrow("SELECT * FROM books WHERE id=?", b["id"]))
        return {"ok": True}
    person = _person(uid, body.get("user"))
    if not can_edit_person(uid, person):
        raise FamError("Faqat o‘zingizga kitob qo‘shasiz.", 403)
    title = cur_alpha(" ".join(str(body.get("title") or "").split()))[:150]
    if len(title) < 2:
        raise FamError("Kitob nomini yozing.")
    author = cur_alpha(" ".join(str(body.get("author") or "").split()))[:100]
    status = body.get("status") if body.get("status") in ("reading", "want", "done") else "reading"
    pages = _pint(body.get("pages"), "Kitob necha bet", 1, 20000, None)
    if status == "reading" and not pages:
        raise FamError("Audio kitob necha daqiqaligini yozing." if body.get("fmt") == "audio" else
                       "Kitob necha betligini yozing — kuniga qancha o‘qish kerakligi shundan hisoblanadi.")
    cur = _pint(body.get("current"), "Hozirgi bet", 0, 20000, 0) if status == "reading" else (pages or 0) if status == "done" else 0
    fin = t if status == "done" else None
    if status == "done" and body.get("finished"):          # ✅ avval o'qilgan kitob (audio ham) — tugatilgan sanasi bilan
        fd = _date(body["finished"])
        if fd > today():
            raise FamError("Tugatilgan sana kelajakda bo‘lmasin.")
        fin = d_iso(fd)
    if pages and cur > pages:
        raise FamError("Hozirgi bet kitob betidan ko‘p bo‘lmasin.")
    due = d_iso(_date(body["due"])) if body.get("due") and status == "reading" else None
    if due and due < t:
        raise FamError("Tugatish sanasi bugundan oldin bo‘lmasin.")
    if not body.get("force"):
        d_ = await book_dupes(person, title, author or None)
        if d_:
            raise _dupe_error(d_)
    bid = await db.insert("INSERT INTO books(user_id, title, author, pages, current, start_page, status, started, due, finished, created_at, private, fmt, link) "
                          "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id", person, title, author or None, pages, cur, cur, status,
                          t if status == "reading" else None, due, fin, now().strftime("%Y-%m-%d %H:%M"),
                          1 if body.get("private") else None, "audio" if body.get("fmt") == "audio" else None, mut_url_ok(body.get("link")))
    if status == "reading":
        await _log_page(bid, cur)
    return {"ok": True, "id": bid}


async def spirit_lines(person, d: date, evening=False) -> list:
    """Ertalabki/kechki xabarga o'zgarmas vazifalar qatorlari (kunliklar; haftaliklar — alohida)."""
    out = []
    items = await fixed_state(person, d)
    for x in items:
        if x["period"] != "day":
            continue
        unit = f" {x['unit']}" if x["unit"] else ""
        if x["excused"]:
            if evening and x["count"]:
                out.append(f"{x['icon']} {esc(x['title'])}: {x['count']}{unit}")
            continue
        if evening:
            mark = " ✅" if x["count"] >= x["target"] else " ❗"
            extra = f" (+{x['extra']} ziyoda)" if x["extra"] else ""
            out.append(f"{x['icon']} {esc(x['title'])}: {x['count']}/{x['target']}{unit}{mark}{extra}")
        else:
            out.append(f"{x['icon']} {esc(x['title'])}" + (f" — {x['target']}{unit}" if x["target"] > 1 else ""))
    if not evening:
        for b in (await books_of(person))["reading"][:3]:
            need = b.get("need_per_day")
            n = await norms_of(person)
            if need and need > (n["book_pages"] or 0):
                out.append(f"   «{esc(b['title'])}» muddatga yetishi uchun: kuniga {need} bet")
    return out


async def weekly_left(person, d: date) -> list:
    return [x for x in await fixed_state(person, d) if x["period"] == "week" and x["count"] < x["target"]]


# ---------------------------- O'zgarmas vazifalar (kunlik/haftalik me'yorlar) ----------------------------
QAZO_AVG_RAK = 20 / 6        # bitta qazo namoz o'rtacha (Bomdod 2, Peshin 4, Asr 4, Shom 3, Xufton 4, Vitr 3) — qaysi namozligi noma'lum bo'lsa


async def _qazo_rak_follow(person, d: date, cur: int, val: int, sd: dict):
    """Qazo soni namozi ko'rsatilmasdan o'zgartirilsa — rakat hisobi ham o'rtacha qiymat bilan moslanadi."""
    if val == cur:
        return
    rak = max(0, (sd.get("qazo_rak") or 0) + round((val - cur) * QAZO_AVG_RAK)) if val else 0
    await db.execute("UPDATE spirit_log SET qazo_rak=? WHERE user_id=? AND day=?", rak, person, d_iso(d))


NORM_ITEMS = (("quran", "📖", "Qur’on", "bet", "quran_pages", True), ("book", "📚", "Kitob", "bet", "book_pages", False),
              ("qazo", "🕋", "Qazo namoz", "rakat", "qazo_per_day", True))


def week_key(d: date) -> str:
    return d_iso(d - timedelta(days=d.weekday()))


def habit_applies(h: dict, person) -> bool:
    """«Birga» (common) odatlar — faqat er-xotinniki (bitta umumiy hisob); qarindosh-a'zoga chiqmaydi va belgilay olmaydi."""
    if h["scope"] == "common":
        return person in COUPLE_IDS
    return h["scope"] == "each" or h["scope"] == str(person)


async def habit_count(h: dict, person, pkey: str) -> int:
    uid_ = 0 if h["scope"] == "common" else person
    for r in await _hlog(uid_, pkey, pkey):
        if r["habit_id"] == h["id"]:
            return r["cnt"]
    return 0


async def fixed_state(person, d: date) -> list:
    """Shu odam uchun shu kundagi o'zgarmas vazifalar: me'yor, bajarilgani, ziyodasi, uzrli kunmi."""
    n = await norms_of(person)
    exc = is_excused(person, d)
    day = await spirit_day(person, d)
    out = []
    pst = await prayer_day(person, d)
    pok = sum(1 for k in RAK if pst.get(k) == "ok")
    out.append({"key": "prayers", "icon": "🕌", "title": "5 mahal namoz va Vitr", "unit": "", "period": "day", "target": 6, "count": pok,
                "need": 0 if exc else 6, "extra": 0, "excused": exc, "common": False, "done": pok >= 6,
                "slots": [{"key": k, "name": nm, "ok": pst.get(k) == "ok", "missed": pst.get(k) == "missed"} for k, nm, _r in PRAYERS_D]})
    for key, icon, title, unit, nk, excusable in NORM_ITEMS:
        target = n[nk]
        if not target:
            continue
        cnt = await book_pages_between(person, d, d) if key == "book" else day["qazo_rak" if key == "qazo" else key]
        ex_now = excusable and exc
        out.append({"key": key, "icon": icon, "title": title, "unit": unit, "period": "day", "target": target, "count": cnt,
                    "need": 0 if ex_now else target, "extra": max(0, cnt - target), "excused": ex_now, "common": False,
                    "done": cnt >= target})
    for h in _habits.values():
        if not habit_applies(h, person):
            continue
        pkey = d_iso(d) if h["period"] == "day" else week_key(d)
        cnt = await habit_count(h, person, pkey)
        ex_now = bool(h["excusable"]) and exc and h["period"] == "day"
        out.append({"key": f"h:{h['id']}", "icon": h["icon"] or "✅", "title": h["title"], "unit": h["unit"] or "", "period": h["period"],
                    "target": h["target"], "count": cnt, "need": 0 if ex_now else h["target"], "extra": max(0, cnt - h["target"]),
                    "excused": ex_now, "common": h["scope"] == "common", "done": cnt >= h["target"]})
    return out


@api
async def f_fixed(request, body):
    uid = request["uid"]
    person = _person(uid, request.query.get("user"))
    d = _date(request.query.get("d"))
    items = await fixed_state(person, d)
    if not can_see_exc(uid, person):
        # uzrli kunlar — faqat egasi va eriga ko'rinadi; boshqalarga bu bandlar umuman ko'rsatilmaydi
        items = [x for x in items if not x["excused"]]
    reading = (await books_of(person))["reading"]
    ws = d - timedelta(days=d.weekday())
    qs = await quran_state(person, await norms_of(person))
    return {"user": person, "day": d_iso(d), "items": items, "excused": is_excused(person, d) and can_see_exc(uid, person),
            "quran_pos": qs["pos"], "quran_ranges": await quran_ranges(person, d),
            "week": f"{uz_day(ws)} – {uz_day(ws + timedelta(days=6))}",
            "can_edit_person": can_edit_person(uid, person), "can_manage": can_manage(uid),
            "reading": [{"id": b["id"], "title": b["title"], "author": b.get("author") or "", "fmt": b["fmt"] or "", "current": b["current"], "pages": b["pages"],
                         "today": await _book_day_pages(b["id"], d)} for b in reading]}


def can_manage(uid) -> bool:
    return is_manager(uid) or (not MANAGER_IDS and uid in COUPLE_IDS)


@api
async def f_fixed_log(request, body):
    """{key: quran|qazo|book|h:<id>, user, delta | value, day, book_id?}"""
    uid = request["uid"]
    person = _person(uid, body.get("user"))
    key = str(body.get("key") or "")
    d = _date(body.get("day"))
    if d > today():
        raise FamError("Kelajakdagi kunni belgilab bo‘lmaydi.")
    if key == "prayers":
        return await _prayer_mark(uid, person, body)
    if key in ("quran", "qazo"):
        if not can_edit_person(uid, person):
            raise FamError("Faqat o‘zingiznikini belgilaysiz.", 403)
        if key == "qazo" and body.get("prayer"):
            return await _qazo_add(uid, person, body)
        if key == "quran":
            return await quran_add(uid, person, d, body)
        sd = await spirit_day(person, d)
        cur = sd[key]
        val = _pint(body.get("value"), "Soni", 0, 100000, 0) if "value" in body else max(0, cur + _pint(body.get("delta"), "Soni", -100000, 100000, 0))
        await db.execute(f"INSERT INTO spirit_log(user_id, day, {key}) VALUES(?, ?, ?) "
                         f"ON CONFLICT(user_id, day) DO UPDATE SET {key}=excluded.{key}", person, d_iso(d), val)
        if key == "qazo":
            await _qazo_rak_follow(person, d, cur, val, sd)
        return {"ok": True, "value": val}
    if key == "book":
        if not can_edit_person(uid, person):
            raise FamError("Faqat o‘zingiznikini belgilaysiz.", 403)
        reading = (await books_of(person))["reading"]
        past = d < today()                                     # o'tgan kun: betlar o'sha kunga yoziladi (bugunga emas)
        if past and d < today() - timedelta(days=7) and not can_manage(uid):
            raise FamError("Faqat oxirgi 7 kunni tuzatish mumkin.")
        if isinstance(body.get("books"), list):                # bir kunda bir nechta kitob: [{book_id, delta}]
            res, any_ = [], False
            for it in body["books"][:20]:
                dl = _pint((it or {}).get("delta"), "Bet", -20000, 20000, 0)
                if not dl:
                    continue
                b = next((x for x in reading if str(x["id"]) == str(it.get("book_id"))), None)
                if not b:
                    raise FamError("Kitob topilmadi — ro‘yxatni yangilang.", 404)
                if past:
                    await _book_set_day(b, d, max(0, await _book_day_pages(b["id"], d) + dl))
                    b2 = await db.fetchrow("SELECT current, status FROM books WHERE id=?", b["id"])
                    res.append({"id": b["id"], "page": b2["current"], "done": b2["status"] == "done"})
                    any_ = True
                    continue
                page = min(b["pages"] or 100000, max(0, b["current"] + dl))
                done = bool(b["pages"]) and page >= b["pages"]
                await db.execute("UPDATE books SET current=?, status=?, finished=? WHERE id=?", page, "done" if done else "reading",
                                 d_iso(today()) if done else None, b["id"])
                await _log_page(b["id"], page)
                res.append({"id": b["id"], "page": page, "done": done})
                any_ = True
            if not any_:
                raise FamError("Kamida bitta kitobga necha bet o‘qiganingizni yozing.")
            return {"ok": True, "books": res, "done": any(x["done"] for x in res)}
        b = next((x for x in reading if str(x["id"]) == str(body.get("book_id"))), None) or (reading[0] if len(reading) == 1 else None)
        if not b:
            raise FamError("Qaysi kitobni o‘qiganingizni tanlang (Kitob bo‘limida «Qaysi betga yetdim?»)." if reading else
                           "Avval Kitob bo‘limida o‘qilayotgan kitob qo‘shing.")
        dl = _pint(body.get("delta"), "Bet", -20000, 20000, 0)
        if past:
            await _book_set_day(b, d, max(0, await _book_day_pages(b["id"], d) + dl))
            b2 = await db.fetchrow("SELECT current, status FROM books WHERE id=?", b["id"])
            return {"ok": True, "value": b2["current"], "done": b2["status"] == "done"}
        page = min(b["pages"] or 100000, max(0, b["current"] + dl))
        done = bool(b["pages"]) and page >= b["pages"]
        await db.execute("UPDATE books SET current=?, status=?, finished=? WHERE id=?", page, "done" if done else "reading",
                         d_iso(today()) if done else None, b["id"])
        await _log_page(b["id"], page)
        return {"ok": True, "value": page, "done": done}
    if not key.startswith("h:"):
        raise FamError("Vazifa topilmadi.", 404)
    h = _habits.get(int(key[2:]) if key[2:].isdigit() else 0)
    if not h or not habit_applies(h, person):
        raise FamError("Vazifa topilmadi.", 404)
    common = h["scope"] == "common"
    if not common and not can_edit_person(uid, person):
        raise FamError("Faqat o‘zingiznikini belgilaysiz.", 403)
    pkey = d_iso(d) if h["period"] == "day" else week_key(d)
    cur = await habit_count(h, person, pkey)
    val = _pint(body.get("value"), "Soni", 0, 1000000, 0) if "value" in body else max(0, cur + _pint(body.get("delta"), "Soni", -1000000, 1000000, 0))
    await db.execute("INSERT INTO habit_log(habit_id, user_id, pkey, cnt) VALUES(?, ?, ?, ?) "
                     "ON CONFLICT(habit_id, user_id, pkey) DO UPDATE SET cnt=excluded.cnt", h["id"], 0 if common else person, pkey, val)
    if common and cur < h["target"] <= val and request.app.get("fam_bot"):
        for other in [x for x in ALL_IDS if x != uid]:
            await _notify(request.app["fam_bot"], other, f"{h['icon'] or '✅'} Bu haftalik «{esc(h['title'])}» bajarildi ({esc(who_title(uid))} belgiladi).")
    return {"ok": True, "value": val}


@api
async def f_habits(request, body):
    uid = request["uid"]
    return {"items": [{"id": h["id"], "title": h["title"], "icon": h["icon"] or "", "period": h["period"], "target": h["target"],
                       "unit": h["unit"] or "", "scope": h["scope"], "excusable": bool(h["excusable"])} for h in _habits.values()],
            "can_manage": can_manage(uid)}


@api
async def f_habit_save(request, body):
    uid = request["uid"]
    if not can_manage(uid):
        raise FamError("O‘zgarmas vazifalarni Menejer belgilaydi.", 403)
    if body.get("id") and body.get("delete"):
        await db.execute("UPDATE habits SET active=0 WHERE id=?", int(body["id"]))
        await load_habits()
        return {"ok": True}
    title = " ".join(str(body.get("title") or "").split())[:80]
    if len(title) < 2:
        raise FamError("Nomini yozing.")
    icon = str(body.get("icon") or "✅")[:4]
    period = body.get("period") if body.get("period") in ("day", "week") else "day"
    target = _pint(body.get("target"), "Me’yor", 1, 1000000, 1)
    unit = " ".join(str(body.get("unit") or "").split())[:20]
    scope = str(body.get("scope") or "each")
    if scope not in ("each", "common") and not (scope.isdigit() and int(scope) in FAMILY_IDS):
        raise FamError("Kimga tegishli ekanini tanlang.")
    exc = 1 if body.get("excusable") else 0
    if body.get("id"):
        await db.execute("UPDATE habits SET title=?, icon=?, period=?, target=?, unit=?, scope=?, excusable=? WHERE id=?",
                         title, icon, period, target, unit or None, scope, exc, int(body["id"]))
    else:
        n = len(_habits)
        await db.execute("INSERT INTO habits(title, icon, period, target, unit, scope, excusable, sort, created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         title, icon, period, target, unit or None, scope, exc, n + 10, now().strftime("%Y-%m-%d %H:%M"))
    await load_habits()
    return {"ok": True}


# ---------------------------- Uzrli kunlar ----------------------------
@api
async def f_excused(request, body):
    """Uzrli kunlar: har kim o'ziniki; Menejer — hammaniki."""
    uid = request["uid"]
    rows = [r for r in await db.fetch("SELECT * FROM excused ORDER BY d_from DESC") if can_see_exc(uid, r["user_id"])]
    return {"items": [{"id": r["id"], "user": r["user_id"], "from": r["d_from"], "to": r["d_to"], "note": r["note"] or "",
                       "can_delete": r["user_id"] == uid or (can_manage(uid) and can_see_exc(uid, r["user_id"]))} for r in rows[:60]],
            "can_edit": True, "all": can_manage(uid) and uid in FAMILY_IDS, "me": uid}


@api
async def f_excused_save(request, body):
    """Har kim o'ziga uzrli kun kiritadi va o'chiradi; boshqaga — faqat Menejer."""
    uid = request["uid"]
    mgr = can_manage(uid)
    if body.get("id") and body.get("delete"):
        r = await db.fetchrow("SELECT user_id FROM excused WHERE id=?", int(body["id"]))
        if not r:
            raise FamError("Topilmadi.", 404)
        if r["user_id"] != uid and not (mgr and can_see_exc(uid, r["user_id"])):
            raise FamError("Faqat o‘zingizning uzrli kunlaringizni o‘chira olasiz.", 403)
        await db.execute("DELETE FROM excused WHERE id=?", int(body["id"]))
        await load_excused()
        return {"ok": True}
    person = _person(uid, body.get("user")) if mgr else uid
    if not mgr and body.get("user") not in (None, "", "me") and str(body.get("user")) != str(uid):
        raise FamError("Uzrli kunni faqat o‘zingizga kirita olasiz.", 403)
    if person not in FAMILY_IDS:
        raise FamError("Bu bo‘lim oila a’zolari uchun.", 403)
    if not can_see_exc(uid, person):
        raise FamError("Uzrli kunlarni faqat egasi yoki turmush o‘rtog‘i kiritadi.", 403)
    a, b = _date(body.get("from")), _date(body.get("to") or body.get("from"))
    if b < a:
        raise FamError("Tugash sanasi boshlanishidan oldin bo‘lmasin.")
    if (b - a).days > 60:
        raise FamError("Bir oraliq 60 kundan oshmasin.")
    note = str(body.get("note") or "").strip()[:100]
    await db.execute("INSERT INTO excused(user_id, d_from, d_to, note, created_by, created_at) VALUES(?, ?, ?, ?, ?, ?)",
                     person, d_iso(a), d_iso(b), note or None, uid, now().strftime("%Y-%m-%d %H:%M"))
    await load_excused()
    return {"ok": True}


# ---------------------------- Qazo hisoblagich ----------------------------
PRAYERS = ("Bomdod", "Peshin", "Asr", "Shom", "Xufton")


def qazo_calc(birth: date, baligh_age: int, start: date, female: bool, hayz: int, nifos: int, vitr: bool, prayed_pct: int) -> dict:
    try:
        baligh = birth.replace(year=birth.year + baligh_age)
    except ValueError:                       # 29-fevral
        baligh = birth.replace(year=birth.year + baligh_age, day=28)
    days = max(0, (start - baligh).days)
    hayz_days = round(days / 30.44 * hayz) if female else 0
    nifos_days = nifos if female else 0
    eff = max(0, days - hayz_days - nifos_days)
    per = round(eff * (100 - prayed_pct) / 100)
    names = PRAYERS + (("Vitr",) if vitr else ())
    return {"baligh": d_iso(baligh), "days": days, "hayz_days": hayz_days, "nifos_days": nifos_days, "per_prayer": per,
            "prayers": [{"name": x, "count": per} for x in names], "total": per * len(names)}


@api
async def f_qazo_calc(request, body):
    uid = request["uid"]
    person = _person(uid, body.get("user"))
    if not body.get("birth"):
        stored = await kv_get(f"qazo_calc:{person}")
        return {"params": json.loads(stored) if stored else None}
    birth, start = _date(body.get("birth")), _date(body.get("start"))
    age = _pint(body.get("baligh_age"), "Balog‘at yoshi", 7, 20, 15)
    if start <= birth:
        raise FamError("Namozni boshlagan sana tug‘ilgan sanadan keyin bo‘lsin.")
    female = bool(body.get("female"))
    r = qazo_calc(birth, age, start, female, _pint(body.get("hayz"), "Hayz kunlari", 0, 15, 0), _pint(body.get("nifos"), "Nifos kunlari", 0, 2000, 0),
                  bool(body.get("vitr", True)), _pint(body.get("prayed_pct"), "O‘qilgan ulush", 0, 100, 0))
    n = await norms_of(person)
    done = (await qazo_state(person, n))["done_total"]
    r["done"] = done
    r["left"] = max(0, r["total"] - done)
    r["eta"] = d_iso(today() + timedelta(days=-(-round(r["left"] * QAZO_AVG_RAK) // n["qazo_per_day"]) - 1)) if r["left"] and n["qazo_per_day"] else None
    if body.get("apply"):
        if not can_set_norms(uid, person):
            raise FamError("Qazo qarzini Menejer belgilaydi.", 403)
        await db.execute("INSERT INTO norms(user_id, quran_pages, qazo_per_day, qazo_total, quran_start, book_pages, set_by, updated_at) "
                         "VALUES(?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET qazo_total=excluded.qazo_total, "
                         "set_by=excluded.set_by, updated_at=excluded.updated_at", person, n["quran_pages"], n["qazo_per_day"], r["total"],
                         n["quran_start"], n["book_pages"], uid, now().strftime("%Y-%m-%d %H:%M"))
        await kv_set(f"qazo_calc:{person}", json.dumps({k: body.get(k) for k in ("birth", "baligh_age", "start", "female", "hayz", "nifos", "vitr", "prayed_pct")}))
        r["applied"] = True
    return r


# ---------------------------- Qazo daftari: qaysi kunning qaysi namozi o'qildi ----------------------------
QAZO_KEYS = {"bomdod": "Bomdod", "peshin": "Peshin", "asr": "Asr", "shom": "Shom", "xufton": "Xufton", "vitr": "Vitr"}


async def qazo_range(person):
    """Qazo davri: balog'atdan namozni muntazam boshlagan kunning oldingi kunigacha (Qazo hisoblagichdagi sanalar)."""
    raw = await kv_get(f"qazo_calc:{person}")
    if not raw:
        return None
    try:
        p_ = json.loads(raw)
        birth, start = d_parse(p_["birth"]), d_parse(p_["start"])
        age = int(p_.get("baligh_age") or 15)
    except Exception:
        return None
    try:
        baligh = birth.replace(year=birth.year + age)
    except ValueError:
        baligh = birth.replace(year=birth.year + age, day=28)
    keys = list(QAZO_KEYS)[:5] + (["vitr"] if p_.get("vitr", True) else [])
    end = start - timedelta(days=1)
    return (baligh, end, keys) if baligh <= end else None


async def _qazo_marked_days(person) -> dict:
    out: dict = {}
    for r in await db.fetch("SELECT day, prayer FROM qazo_mark WHERE user_id=?", person):
        out.setdefault(r["day"], set()).add(r["prayer"])
    return out


@api
async def f_qazo_days(request, body):
    uid = request["uid"]
    person = _person(uid, request.query.get("user"))
    rg = await qazo_range(person)
    if not rg:
        return {"ok": False, "user": person, "can_edit": can_edit_person(uid, person)}
    a, b, keys = rg
    marks = await _qazo_marked_days(person)
    full = {d for d, ps in marks.items() if all(k in ps for k in keys)}
    first = None
    d = a
    while d <= b:
        if d_iso(d) not in full:
            first = d
            break
        d += timedelta(days=1)
    ym = request.query.get("month") or d_iso(first or a)[:7]
    ma, mb = month_bounds(ym)
    ma, mb = max(ma, a), min(mb, b)
    if ma > mb:
        ma, mb = month_bounds(d_iso(first or a)[:7])
        ma, mb = max(ma, a), min(mb, b)
    days = []
    d = ma
    while d <= mb:
        ps = marks.get(d_iso(d)) or set()
        days.append({"day": d_iso(d), "wd": WD_SHORT[d.weekday()], "m": [k for k in keys if k in ps]})
        d += timedelta(days=1)
    total_marked = sum(len([k for k in ps if k in keys]) for day_, ps in marks.items() if d_iso(a) <= day_ <= d_iso(b))
    n_days = (b - a).days + 1
    return {"ok": True, "user": person, "from": d_iso(a), "to": d_iso(b), "keys": keys, "names": [QAZO_KEYS[k] for k in keys],
            "month": d_iso(ma)[:7], "label": f"{MONTHS_T[ma.month]} {ma.year}", "days": days,
            "month_marked": sum(len(x["m"]) for x in days), "month_slots": len(days) * len(keys),
            "marked": total_marked, "slots": n_days * len(keys), "full_days": len(full), "n_days": n_days,
            "first_open": d_iso(first) if first else None, "can_edit": can_edit_person(uid, person)}


@api
async def f_qazo_mark(request, body):
    """{user, day, prayer, done} — bitta namoz; {user, day, all: true|false} — o'sha kunning hammasi. Har belgi qazo sonini bugunga 1 ta qo'shadi."""
    uid = request["uid"]
    person = _person(uid, body.get("user"))
    if not can_edit_person(uid, person):
        raise FamError("Faqat o‘zingiznikini belgilaysiz.", 403)
    rg = await qazo_range(person)
    if not rg:
        raise FamError("Avval «🧮 Qazo hisoblagich»da sanalarni kiritib saqlang.")
    a, b, keys = rg
    d = _date(body.get("day"))
    if not a <= d <= b:
        raise FamError(f"Bu sana qazo davriga kirmaydi ({uz_day(a)} {a.year} — {uz_day(b)} {b.year}).")
    if "all" in body:
        targets, done = keys, bool(body.get("all"))
    else:
        pr = str(body.get("prayer") or "")
        if pr not in keys:
            raise FamError("Qaysi namoz ekanini tanlang.")
        targets, done = [pr], bool(body.get("done", True))
    have = {r["prayer"]: r["marked_on"] for r in await db.fetch("SELECT prayer, marked_on FROM qazo_mark WHERE user_id=? AND day=?", person, d_iso(d))}
    t = d_iso(today())
    changed = 0
    for k in targets:
        if done and k not in have:
            await db.execute("INSERT INTO qazo_mark(user_id, day, prayer, marked_on, marked_by) VALUES(?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                             person, d_iso(d), k, t, uid)
            await db.execute("INSERT INTO spirit_log(user_id, day, qazo, qazo_rak) VALUES(?, ?, 1, ?) ON CONFLICT(user_id, day) DO UPDATE SET "
                             "qazo=spirit_log.qazo + 1, qazo_rak=COALESCE(spirit_log.qazo_rak, 0) + excluded.qazo_rak", person, t, RAK[k])
            changed += 1
        elif not done and k in have:
            await db.execute("DELETE FROM qazo_mark WHERE user_id=? AND day=? AND prayer=?", person, d_iso(d), k)
            await db.execute("UPDATE spirit_log SET qazo=CASE WHEN qazo > 0 THEN qazo - 1 ELSE 0 END, "
                             "qazo_rak=CASE WHEN COALESCE(qazo_rak, 0) > ? THEN qazo_rak - ? ELSE 0 END WHERE user_id=? AND day=?", RAK[k], RAK[k], person, have[k])
            changed -= 1
    n = await norms_of(person)
    q = await qazo_state(person, n)
    return {"ok": True, "changed": changed, "left": q.get("left"), "today": (await spirit_day(person, today()))["qazo"]}


# ---------------------------- Xarajatlar ----------------------------
EXP_CATS = {"zarur": "Zarur", "ehtiyoj": "Ehtiyoj", "xohish": "Xohish"}
EXP_METHODS = {"naqd": "Naqd", "karta": "Karta"}
EXP_AREAS = {   # nimaga sarflandi
    "oziq": ("🥖", "Oziq-ovqat"), "uy": ("🏠", "Uy-joy va kommunal"), "transport": ("🚕", "Transport"), "avto": ("🚗", "Avtomobil"),
    "sayohat": ("✈️", "Sayohat"), "kiyim": ("👕", "Kiyim-kechak"), "salomatlik": ("💊", "Sog‘liq va dori"), "talim": ("🎓", "Ta’lim"),
    "bolalar": ("🧸", "Bolalar"), "kitob": ("📚", "Kitoblar"), "aloqa": ("📱", "Aloqa va internet"), "jihoz": ("🛋", "Uy jihozlari, texnika"),
    "kafe": ("🍽", "Kafe va restoran"), "dam": ("🎡", "Dam olish"), "sovga": ("🎁", "Sovg‘a va marosimlar"), "sadaqa": ("🤲", "Sadaqa va ehson"),
    "gozallik": ("💇", "Go‘zallik, parvarish"), "sport": ("⚽", "Sport"), "qarz": ("💳", "Qarz va kredit"), "boshqa": ("📦", "Boshqa"),
}
AREA_WORDS = {   # soha tanlanmasa — nomidan taxmin
    "oziq": "non sut tuxum go‘sht gosht go'sht meva sabzavot guruch yog‘ yog un shakar choy bozor oziq kartoshka piyoz",
    "uy": "kommunal svet gaz suv ijara kvartira uy-joy elektr", "transport": "transport marshrutka taksi avtobus metro yo‘l kira poyezd yandex",
    "avto": "benzin metan propan moy shina avto mashina moyka", "sayohat": "sayohat mehmonxona chipta aviabilet samolyot umra haj",
    "kiyim": "kiyim kofta shim ko‘ylak koylak poyabzal tufli etik kurtka", "salomatlik": "dori shifokor klinika apteka tahlil tish",
    "talim": "kurs repetitor maktab o‘qish kontrakt", "bolalar": "bolalar bog‘cha bogcha o‘yinchoq oyinchoq pampers", "kitob": "kitob",
    "aloqa": "telefon internet aloqa", "jihoz": "changyutgich muzlatkich televizor jihoz mebel texnika", "kafe": "kafe restoran oshxona fastfud",
    "dam": "kino park dam", "sovga": "sovg‘a sovga to‘y toy tug‘ilgan", "sadaqa": "sadaqa ehson xayriya zakot fitr",
    "gozallik": "sartarosh salon kosmetika", "sport": "sport zal fitnes", "qarz": "qarz kredit nasiya",
}


def guess_area(title) -> str:
    t = str(title or "").lower()
    for k, words in AREA_WORDS.items():
        if any(w in t for w in words.split()):
            return k
    return "boshqa"


def _area(v, title=None) -> str:
    v = str(v or "")
    return v if v in EXP_AREAS else guess_area(title)


def area_stats(rows, prev_rows=()) -> list:
    """Sohalar kesimida: summa, ulush, soni, o'rtacha chek, eng katta, oldingi davrga nisbatan, tur va to'lov usuli bo'yicha, top xarajatlar."""
    tot = sum(r["amount"] for r in rows) or 0
    prev: dict = {}
    for r in prev_rows:
        k = r["area"] or "boshqa"
        prev[k] = prev.get(k, 0) + r["amount"]
    g: dict = {}
    for r in rows:
        k = r["area"] or "boshqa"
        x = g.setdefault(k, {"key": k, "amount": 0, "n": 0, "max": 0, "cat": {c: 0 for c in EXP_CATS}, "method": {m: 0 for m in EXP_METHODS},
                             "users": {}, "items": {}})
        x["amount"] += r["amount"]; x["n"] += 1; x["max"] = max(x["max"], r["amount"])
        x["cat"][r["category"]] = x["cat"].get(r["category"], 0) + r["amount"]
        x["method"][r["method"]] = x["method"].get(r["method"], 0) + r["amount"]
        if r["user_id"]:
            x["users"][r["user_id"]] = x["users"].get(r["user_id"], 0) + r["amount"]
        it = x["items"].setdefault((r["title"] or "—").strip().lower(), {"title": r["title"] or "—", "amount": 0, "n": 0})
        it["amount"] += r["amount"]; it["n"] += 1
    out = []
    for k, x in g.items():
        p_ = prev.get(k, 0)
        out.append({"key": k, "icon": EXP_AREAS[k][0], "name": EXP_AREAS[k][1], "amount": x["amount"], "n": x["n"],
                    "share": round(x["amount"] * 100 / tot, 1) if tot else 0, "avg": round(x["amount"] / x["n"]), "max": x["max"],
                    "prev": p_, "change": round((x["amount"] - p_) * 100 / p_) if p_ else None, "cat": x["cat"], "method": x["method"],
                    "users": [{"id": u, "amount": v} for u, v in sorted(x["users"].items(), key=lambda y: -y[1])],
                    "top": sorted(x["items"].values(), key=lambda y: -y["amount"])[:3]})
    for k, p_ in prev.items():
        if k not in g and p_:
            out.append({"key": k, "icon": EXP_AREAS.get(k, ("📦",))[0], "name": EXP_AREAS.get(k, ("", "Boshqa"))[1], "amount": 0, "n": 0, "share": 0,
                        "avg": 0, "max": 0, "prev": p_, "change": -100, "cat": {}, "method": {}, "users": [], "top": []})
    return sorted(out, key=lambda y: (-y["amount"], -y["prev"]))


def month_bounds(ym: str = None):
    t = today()
    if ym and re.fullmatch(r"\d{4}-\d{2}", ym):
        y, m = map(int, ym.split("-"))
    else:
        y, m = t.year, t.month
    a = date(y, m, 1)
    b = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
    return a, b


def exp_visible(r, viewer) -> bool:
    """Xarajat kimga ko'rinadi: qarindosh-a'zo — faqat o'zinikini; er-xotin — oilaviy hisobni (qarindoshlarnikisiz); Menejer — hammasini."""
    if viewer is None:
        return True
    if r["private"] and r["created_by"] != viewer:
        return False
    owner = r.get("user_id") if hasattr(r, "get") else r["user_id"]
    owner = owner or r["created_by"]
    if is_relative(viewer):
        return owner == viewer or r["created_by"] == viewer
    if viewer in MANAGER_IDS:
        return True
    return not is_relative(owner) and not is_relative(r["created_by"])


async def expense_summary(a: date, b: date, viewer=None) -> dict:
    rows = await db.fetch("SELECT * FROM expenses WHERE day BETWEEN ? AND ? ORDER BY day DESC, id DESC", d_iso(a), d_iso(b))
    rows = [r for r in rows if exp_visible(r, viewer)]
    tot = sum(r["amount"] for r in rows)
    by_cat = {k: sum(r["amount"] for r in rows if r["category"] == k) for k in EXP_CATS}
    by_m = {k: sum(r["amount"] for r in rows if r["method"] == k) for k in EXP_METHODS}
    by_u = {}
    for r in rows:
        by_u[r["user_id"]] = by_u.get(r["user_id"], 0) + r["amount"]
    top: dict = {}
    for r in rows:
        k = (r["title"] or "—").strip().lower()
        x = top.setdefault(k, {"title": r["title"] or "—", "amount": 0, "n": 0})
        x["amount"] += r["amount"]; x["n"] += 1
    return {"rows": rows, "total": tot, "by_cat": by_cat, "by_method": by_m, "by_area": area_stats(rows),
            "by_user": [{"id": u, "name": member_name(u) if u else "—", "amount": v} for u, v in sorted(by_u.items(), key=lambda x: -x[1])],
            "top": sorted(top.values(), key=lambda x: -x["amount"])[:5], "count": len(rows)}


async def area_trend(end_month_start: date, months: int = 6, viewer=None) -> dict:
    """Oxirgi N oy: har oy bo'yicha sohalar summasi (dinamika)."""
    ms = []
    y, m = end_month_start.year, end_month_start.month
    for _ in range(months):
        ms.append(f"{y}-{m:02d}")
        m -= 1
        if m < 1:
            m, y = 12, y - 1
    ms.reverse()
    a, _b = month_bounds(ms[0])
    _a, b = month_bounds(ms[-1])
    rows = await db.fetch("SELECT day, amount, area, private, created_by, user_id FROM expenses WHERE day BETWEEN ? AND ?", d_iso(a), d_iso(b))
    rows = [r for r in rows if exp_visible(r, viewer)]
    series: dict = {}
    for r in rows:
        k = r["area"] or "boshqa"
        series.setdefault(k, [0] * months)[ms.index(r["day"][:7])] += r["amount"]
    return {"months": ms, "labels": [MONTHS_T[int(x[5:])][:3] for x in ms], "series": series,
            "totals": [sum(v[i] for v in series.values()) for i in range(months)]}


@api
async def f_expenses(request, body):
    uid = request["uid"]
    a, b = month_bounds(request.query.get("month"))
    s_ = await expense_summary(a, b, uid)
    pa, pb = month_bounds(d_iso(a - timedelta(days=1))[:7])
    prev_s = await expense_summary(pa, min(pb, pa + timedelta(days=(min(b, today()) - a).days)), uid)
    prev = prev_s["total"]
    n_days = max(1, ((min(b, today()) if a <= today() else b) - a).days + 1)
    big = max(s_["rows"], key=lambda r: r["amount"], default=None)
    days = []
    d, last = a, (min(b, today()) if a <= today() else b)
    while d <= last:
        days.append({"day": d_iso(d), "amount": sum(r["amount"] for r in s_["rows"] if r["day"] == d_iso(d))})
        d += timedelta(days=1)
    return {"month": d_iso(a)[:7], "label": f"{MONTHS_T[a.month]} {a.year}", "total": s_["total"], "prev_same": prev,
            "by_cat": s_["by_cat"], "by_method": s_["by_method"], "by_user": s_["by_user"], "top": s_["top"], "days": days,
            "cats": EXP_CATS, "methods": EXP_METHODS, "areas": {k: list(v) for k, v in EXP_AREAS.items()},
            "by_area": area_stats(s_["rows"], prev_s["rows"]), "trend": await area_trend(a, viewer=uid), "budget": None if is_relative(uid) else await budget_status(uid),
            "daily_avg": round(s_["total"] / n_days), "count": s_["count"],
            "biggest": {"title": big["title"] or "—", "amount": big["amount"], "area": big["area"] or "boshqa", "day": big["day"]} if big else None,
            "items": [{"id": r["id"], "amount": r["amount"], "title": r["title"] or "", "category": r["category"], "method": r["method"],
                       "area": r["area"] or "boshqa", "day": r["day"], "user": r["user_id"], "shop": bool(r["shop_id"]), "private": bool(r["private"]),
                       "mine": r["created_by"] == uid} for r in s_["rows"]]}


async def add_expense(uid, person, amount, title, cat, method, day, shop_id=None, area=None, private=0):
    if cat not in EXP_CATS:
        raise FamError("Xarajat turini tanlang: Zarur, Ehtiyoj yoki Xohish.")
    if method not in EXP_METHODS:
        raise FamError("Naqd yoki karta ekanini tanlang.")
    return await db.insert("INSERT INTO expenses(user_id, amount, category, method, title, day, shop_id, created_by, created_at, area, private) "
                           "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id", person, amount, cat, method, title or None, day, shop_id, uid,
                           now().strftime("%Y-%m-%d %H:%M"), _area(area, title), private)


def _amount(v) -> int:
    try:
        n = int(re.sub(r"[^\d]", "", str(v or "")) or 0)
    except ValueError:
        n = 0
    if not 1 <= n <= 10_000_000_000:
        raise FamError("Summani so‘mda kiriting.")
    return n


@api
async def f_expense_save(request, body):
    uid = request["uid"]
    if body.get("id"):
        r = await db.fetchrow("SELECT * FROM expenses WHERE id=?", int(body["id"]))
        if not r:
            raise FamError("Xarajat topilmadi.", 404)
        if not (r["created_by"] == uid or (is_manager(uid) and not r["private"])):
            raise FamError("Faqat o‘zingiz kiritgan xarajatni o‘zgartirasiz.", 403)
        if body.get("delete"):
            await audit(uid, "delete", "expense", r["id"], f"{nf_(r['amount'])} so‘m — {r['title'] or EXP_AREAS.get(r['area'] or 'boshqa', ('', ''))[1]}", {"row": r}, private=r["private"])
            await db.execute("DELETE FROM expenses WHERE id=?", r["id"])
            return {"ok": True}
        cat, method = body.get("category"), body.get("method")
        if cat not in EXP_CATS or method not in EXP_METHODS:
            raise FamError("Turini va to‘lov usulini tanlang.")
        ttl = " ".join(str(body.get("title") or "").split())[:120] or None
        await db.execute("UPDATE expenses SET amount=?, title=?, category=?, method=?, day=?, area=?, private=? WHERE id=?", _amount(body.get("amount")),
                         ttl, cat, method, d_iso(_date(body.get("day"))), _area(body.get("area"), ttl),
                         1 if body.get("private") and r["created_by"] == uid else 0, r["id"])
        await audit(uid, "edit", "expense", r["id"], f"{nf_(_amount(body.get('amount')))} so‘m — {ttl or ''}", private=r["private"], before=r,
                    after=await db.fetchrow("SELECT * FROM expenses WHERE id=?", r["id"]))
        await budget_alerts(request.app.get("fam_bot"), uid, cat)
        return {"ok": True, "budget": await budget_status(uid)}
    person = _person(uid, body.get("user")) if body.get("user") not in (None, "") or uid in FAMILY_IDS else None
    eid = await add_expense(uid, person, _amount(body.get("amount")), " ".join(str(body.get("title") or "").split())[:120],
                            body.get("category"), body.get("method"), d_iso(_date(body.get("day"))), area=body.get("area"),
                            private=1 if body.get("private") else 0)
    await budget_alerts(request.app.get("fam_bot"), uid, body.get("category"))
    return {"ok": True, "id": eid, "budget": await budget_status(uid)}


# ---------------------------- Tez xarajat: doimiy xarajatlar uchun bir bosishli tugmalar ----------------------------
# Har kimning o'z shablonlari (kv "exptpl:<uid>"): transport 2 500, non 8 000 va h.k. Bosilganda shu kunga xarajat yoziladi.
TPL_MAX = 24


async def _tpls(uid) -> list:
    return _rjson(await kv_get(f"exptpl:{uid}"), [])


def _tpl_out(t: dict) -> dict:
    return {k: t.get(k) for k in ("id", "title", "amount", "category", "method", "area", "private", "n", "last")}


@api
async def f_exptpl(request, body):
    """GET — shablonlar (ko'p ishlatilgani oldin). POST {title, amount, category, method, area, private} — yangi;
    {id, ...} — tahrir; {id, delete:true}; {id, use:true, day?} — xarajatga yozish."""
    uid = request["uid"]
    L = await _tpls(uid)
    if request.method == "GET":
        L.sort(key=lambda t: (-(t.get("n") or 0), str(t.get("title") or "").lower()))
        return {"items": [_tpl_out(t) for t in L], "max": TPL_MAX}
    tid = body.get("id")
    t = next((x for x in L if x.get("id") == tid), None) if tid else None
    if tid and not t:
        raise FamError("Tugma topilmadi.", 404)
    if t and body.get("use"):
        person = _person(uid, None) if uid in FAMILY_IDS else None
        day = d_iso(_date(body.get("day"))) if body.get("day") else d_iso(today())
        eid = await add_expense(uid, person, int(t["amount"]), t["title"], t["category"], t["method"], day, area=t.get("area"), private=1 if t.get("private") else 0)
        t["n"] = (t.get("n") or 0) + 1
        t["last"] = day
        await kv_set(f"exptpl:{uid}", json.dumps(L, ensure_ascii=False))
        await budget_alerts(request.app.get("fam_bot"), uid, t["category"])
        return {"ok": True, "id": eid, "amount": t["amount"], "title": t["title"], "budget": await budget_status(uid)}
    if t and body.get("delete"):
        L.remove(t)
        await kv_set(f"exptpl:{uid}", json.dumps(L, ensure_ascii=False))
        return {"ok": True}
    title = " ".join(str(body.get("title") or "").split())[:40]
    if not title:
        raise FamError("Tugma nomini yozing (masalan: Transport).")
    cat, method = body.get("category"), body.get("method")
    if cat not in EXP_CATS:
        raise FamError("Xarajat turini tanlang: Zarur, Ehtiyoj yoki Xohish.")
    if method not in EXP_METHODS:
        raise FamError("Naqd yoki karta ekanini tanlang.")
    row = {"title": title, "amount": _amount(body.get("amount")), "category": cat, "method": method,
           "area": _area(body.get("area"), title), "private": 1 if body.get("private") else 0}
    if any(book_key(x["title"]) == book_key(title) and x["amount"] == row["amount"] and x is not t for x in L):
        raise FamError("Bunday tugma allaqachon bor.")
    if t:
        t.update(row)
    else:
        if len(L) >= TPL_MAX:
            raise FamError(f"Ko‘pi bilan {TPL_MAX} ta tugma. Keraksizini o‘chiring.")
        row.update({"id": max([x.get("id") or 0 for x in L] + [0]) + 1, "n": 0, "last": None})
        L.append(row)
    await kv_set(f"exptpl:{uid}", json.dumps(L, ensure_ascii=False))
    return {"ok": True, "id": (t or row)["id"]}


# ---------------------------- Kutubxona: Ustoz tavsiyasi va uy kutubxonasi ----------------------------
LIB_LISTS = {"ustoz": "Ustoz Muhammadali Eshonqulov tavsiyasi", "home": "Oila kutubxonasi", "borrowed": "Qarzga olingan kitoblar"}
# 🤝 borrowed — boshqalarniki (qarzga olingan): place = kimniki, returned = qaytarilgan sana


_CYR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяўқғҳ",
                ["a", "b", "v", "g", "d", "e", "yo", "j", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t", "u", "f", "x", "ts", "ch", "sh",
                 "sh", "", "i", "", "e", "yu", "ya", "o", "q", "g", "h"]))
_CYR.update({"ö": "o", "ğ": "g", "ş": "sh", "ç": "ch"})        # yangi alifbo (2027): Ö, Ğ, Ş, Ç — hozirgi O‘, G‘, Sh, Ch bilan bir xil tanilsin


def cur_alpha(t) -> str:
    """Yangi alifboda (Ö, Ğ, Ş, Ç) yozilgan kitob nomi/muallif — bazada hozirgi alifboda saqlanadi."""
    t = str(t or "")
    for a_, b_ in (("Ö", "O‘"), ("ö", "o‘"), ("Ğ", "G‘"), ("ğ", "g‘"), ("Ş", "Sh"), ("ş", "sh"), ("Ç", "Ch"), ("ç", "ch")):
        t = t.replace(a_, b_)
    return t


def book_key(t) -> str:
    """Kitob nomini solishtirish uchun: kirill → lotin, tutuq belgilari, tinish belgilari, raqamli boshlanish, katta-kichik harf farqi yo'qoladi."""
    t = "".join(_CYR.get(ch, ch) for ch in str(t or "").lower())
    t = re.sub(r"^\s*\d+\s*[.)]\s+", "", t)
    t = re.sub(r"[‘’ʻʼ`´'\"«»“”]", "", t)
    t = re.sub(r"[^\w\s]", " ", t)
    return " ".join(t.split())


def _norm_t(t) -> str:
    return book_key(t)


@functools.lru_cache(maxsize=20000)
def _vol_nums(k: str) -> frozenset:
    return frozenset(re.findall(r"\d+", k))


@functools.lru_cache(maxsize=20000)
def _bkey(t: str) -> str:
    return book_key(t)


def book_sim(a, b, aa=None, ab=None) -> float:
    """0..1 — ikki kitob bir xilmi. Jild/qism raqamlari farq qilsa — boshqa kitob; mualliflar aniq boshqa bo'lsa — boshqa kitob."""
    return _book_sim(str(a or ""), str(b or ""), str(aa or ""), str(ab or ""))


@functools.lru_cache(maxsize=200000)
def _book_sim(a, b, aa, ab) -> float:
    # Tezlik: kutubxona sahifasi yuzlab kitobni bir-biri bilan solishtiradi. Natija xotirada saqlanadi,
    # nomlar umuman o'xshamasa (difflib'ning tez yuqori chegarasi 0.86 dan past) — og'ir hisob qilinmaydi.
    from difflib import SequenceMatcher
    ka, kb = _bkey(a), _bkey(b)
    if not ka or not kb or _vol_nums(ka) != _vol_nums(kb):
        return 0.0
    if ka == kb:
        r = 1.0
    elif 2 * min(len(ka), len(kb)) / (len(ka) + len(kb)) < 0.86 and not (min(len(ka), len(kb)) >= 6 and (ka in kb or kb in ka)):
        r = 0.0   # uzunliklar juda farq qiladi — o'xshashlik 0.86 ga yetmaydi (difflib real_quick_ratio)
    else:
        sm = SequenceMatcher(None, ka, kb)
        r = sm.real_quick_ratio()
        if r >= 0.86:
            r = sm.quick_ratio()
            if r >= 0.86:
                r = sm.ratio()
    if ka != kb and min(len(ka), len(kb)) >= 6 and (ka in kb or kb in ka):
        r = max(r, 0.9)
    if aa and ab:
        xa, xb = _bkey(aa), _bkey(ab)
        if xa and xb and SequenceMatcher(None, xa, xb).ratio() < 0.5 and not (xa in xb or xb in xa):
            r = min(r, 0.6)
    return r


class _SimIndex:
    """Tez o'xshash kitob qidirish: har kitob uning so'zlari (3+ harf) va to'liq kaliti bo'yicha indekslanadi —
    faqat umumiy so'zi bor kitoblar book_sim bilan solishtiriladi (yuzlab kitobda ham bir zumda)."""
    def __init__(self, rows):
        self.rows = list(rows)
        self.by_word: dict = {}
        self._nw = []
        for i, r in enumerate(self.rows):
            ws = [w for w in set(_bkey(str(r["title"] or "")).split()) if len(w) >= 3]
            self._nw.append(len(ws))
            for w in ws:
                self.by_word.setdefault(w, []).append(i)
        self._pref: dict = {}
        for w, L in self.by_word.items():
            if len(w) >= 5:
                self._pref.setdefault(w[:4], []).append((w, L))

    def _cands(self, title):
        """Nomzodlar: umumiy so'zlari (to'liq yoki 4 harfli boshi bo'yicha) yetarli bo'lganlar. 0.86 o'xshashlik uchun
        so'zlarning kamida yarmi mos kelishi kerak — qolganlari og'ir solishtirishsiz tashlab yuboriladi."""
        k = _bkey(str(title or ""))
        words = [w for w in set(k.split()) if len(w) >= 3]
        if not words:
            return list(range(len(self.rows))) if k else []
        hits: dict = {}
        for w in words:
            ids = set(self.by_word.get(w, ()))
            if len(w) >= 5:                                       # imlo xatosi: so'z boshi bo'yicha ham
                ids.update(i for ww, L in self._pref.get(w[:4], ()) if ww != w for i in L)
            for i in ids:
                hits[i] = hits.get(i, 0) + 1
        need = max(1, -(-len(words) // 2))
        return sorted(i for i, n in hits.items() if n >= need and self._nw[i] <= 2 * len(words) + 1)

    def match(self, title, author=None, limit=0.86):
        return [self.rows[i] for i in self._cands(title) if book_sim(title, self.rows[i]["title"], author, self.rows[i]["author"]) >= limit]

    def first(self, title, author=None, limit=0.86):
        for i in self._cands(title):
            r = self.rows[i]
            if book_sim(title, r["title"], author, r["author"]) >= limit:
                return r
        return None


BOOK_ST = {"reading": "o‘qilmoqda", "want": "o‘qimoqchi", "done": "o‘qilgan"}


async def book_dupes(person, title, author=None, exclude=None, limit=0.86) -> list:
    out = []
    for r in await db.fetch("SELECT id, title, author, status, pages FROM books WHERE user_id=?", person):
        if exclude and r["id"] == exclude:
            continue
        sc = book_sim(title, r["title"], author, r["author"])
        if sc >= limit:
            out.append({"id": r["id"], "title": r["title"], "author": r["author"] or "", "status": r["status"], "status_name": BOOK_ST.get(r["status"], ""),
                        "score": round(sc, 2)})
    return sorted(out, key=lambda x: -x["score"])


def _dupe_error(d):
    x = d[0]
    return FamError(f"Bu kitob ro‘yxatingizda bor: «{x['title']}» ({x['status_name']}).", 409, {"dupes": d})


@api
async def f_book_check(request, body):
    """Kitob nomi yozilayotganda: o'zida bor-yo'qligi va oila kutubxonasi / tavsiyalardan tayyor ma'lumot (muallif, bet)."""
    uid = request["uid"]
    person = _person(uid, request.query.get("user"))
    title, author = request.query.get("title") or "", request.query.get("author") or ""
    ex = int(request.query.get("id")) if str(request.query.get("id") or "").isdigit() else None
    if len(book_key(title)) < 3:
        return {"dupes": [], "suggest": []}
    dupes = await book_dupes(person, title, author or None, ex)
    k = book_key(title)
    sug, seen = [], set()
    rows = [("lib", r["title"], r["author"], r["pages"], r["list"]) for r in await db.fetch("SELECT title, author, pages, list FROM library")]
    rows += [("book", r["title"], r["author"], r["pages"], None) for r in await db.fetch("SELECT title, author, pages FROM books WHERE user_id != ?", person)]
    for src, t_, a_, p_, lst in rows:
        kk = book_key(t_)
        if kk in seen:
            continue
        from difflib import SequenceMatcher
        sc = 1.0 if kk.startswith(k) else SequenceMatcher(None, k, kk[:len(k) + 4]).ratio()
        if sc >= 0.75:
            seen.add(kk)
            sug.append({"title": t_, "author": a_ or "", "pages": p_, "src": {"ustoz": "Ustoz tavsiyasi", "home": "Oila kutubxonasi"}.get(lst, "Turmush o‘rtog‘ingizda"),
                        "score": sc})
    sug.sort(key=lambda x: -x["score"])
    return {"dupes": dupes, "suggest": sug[:5]}


def _lib_parse(line: str):
    line = re.sub(r"^\s*(?:\d{1,3}\s*[.)]\s*|[-•*·]+\s*)", "", line.replace("\t", " — ")).strip()
    if not line:
        return None
    pages = None
    m = re.search(r"[(\[,]?\s*(\d{2,5})\s*(?:bet|b\.|sahifa)\s*[)\]]?\s*$", line, re.I)
    if m:
        pages = int(m.group(1))
        line = line[:m.start()].strip(" ,;-–—")
    parts = re.split(r"\s+[—–-]\s+|\s*\|\s*", line, maxsplit=1)
    title = " ".join(parts[0].split()).strip(" .,;")
    if len(title) < 2:
        return None
    return title[:150], (" ".join(parts[1].split()).strip(" .,;")[:100] if len(parts) > 1 else ""), pages


@api
async def f_library(request, body):  # oila kutubxonasi — qarindosh-a'zo faqat ko'radi (boshqalarning o'qishi ko'rinmaydi)
    uid = request["uid"]
    books = [dict(b) for b in await db.fetch("SELECT user_id, title, author, status FROM books")]
    allr = await db.fetch("SELECT * FROM library ORDER BY pos, id")
    home_rows = [r for r in allr if r["list"] == "home"]
    ustoz_rows = [r for r in allr if r["list"] == "ustoz"]
    bix, hix, uix = _SimIndex(books), _SimIndex(home_rows), _SimIndex(ustoz_rows)
    out = {}
    for lst in LIB_LISTS:
        rows = [r for r in allr if r["list"] == lst]
        items = []
        for r in rows:
            who = {}
            for b in bix.match(r["title"], r["author"]):
                if can_view(uid, b["user_id"]):          # kim nimani o'qiyotgani — faqat ko'ra oladiganlar
                    who[str(b["user_id"])] = b["status"]
            hm = hix.first(r["title"], r["author"]) if lst != "home" else None
            us = uix.first(r["title"], r["author"]) if lst != "ustoz" else None
            items.append({"id": r["id"], "title": r["title"], "author": r["author"] or "", "pages": r["pages"], "note": r["note"] or "",
                          "place": r["place"] or "", "who": who, "by": r["created_by"], "can_del": is_manager(uid) or r["created_by"] == uid,
                          "created": (r["created_at"] or "")[:10], "pos": r["pos"] or 0, "returned": r["returned"] or "",
                          "can_edit": uid in ALL_IDS and not is_relative(uid), "home": bool(hm) if lst != "home" else None, "home_place": (hm["place"] or "") if hm else "",
                          "home_id": hm["id"] if hm else None, "ustoz": bool(us) if lst != "ustoz" else None, "ustoz_id": us["id"] if us else None})
        out[lst] = items
    prog = {}
    for u in [x for x in FAMILY_IDS if can_view(uid, x)]:
        w = [x["who"].get(str(u)) for x in out.get("ustoz", [])]
        prog[str(u)] = {"done": w.count("done"), "reading": w.count("reading"), "want": w.count("want"), "total": len(w),
                        "pct": round(w.count("done") * 100 / len(w)) if w else 0}
    if is_relative(uid) and uid not in _ROSTER_LIB:          # 📚 oila kutubxonasi — Menejer ruxsat bermaguncha yopiq
        out["home"] = []
        out["borrowed"] = []
        for lst in out:
            for x in out[lst]:
                x.update({"home": False if x.get("home") is not None else None, "home_place": "", "home_id": None})
    return {"lists": LIB_LISTS, **out, "can_edit": uid in ALL_IDS and not is_relative(uid), "ustoz_progress": prog,
            "home_denied": is_relative(uid) and uid not in _ROSTER_LIB,
            "ustoz_home": sum(1 for x in out.get("ustoz", []) if x["home"])}


@api
async def f_suggest(request, body):
    """Yozayotganda tavsiya: ?kind=author|source|spec|project&q= — oldin kiritilganlardan (ikkalangizniki), eng ko'p ishlatilgani oldinda."""
    uid = request["uid"]
    kind = request.query.get("kind") or "author"
    q = book_key(request.query.get("q") or "")
    cnt: dict = {}
    disp: dict = {}
    def add(v):
        v = " ".join(str(v or "").split())
        if len(v) < 2:
            return
        k = book_key(v)
        cnt[k] = cnt.get(k, 0) + 1
        disp.setdefault(k, v)
    if kind == "author":
        for r in await db.fetch("SELECT author FROM books WHERE author IS NOT NULL"):
            add(r["author"])
        for r in await db.fetch("SELECT author FROM library WHERE author IS NOT NULL"):
            add(r["author"])
    elif kind == "source":
        for r in await db.fetch("SELECT source FROM recipes WHERE source IS NOT NULL"):
            add(r["source"])
    elif kind == "spec":
        for r in await db.fetch("SELECT spec FROM contacts WHERE spec IS NOT NULL AND (private=0 OR private IS NULL OR created_by=?)", uid):
            add(r["spec"])
    elif kind == "project":
        for r in await db.fetch("SELECT project FROM work_tasks WHERE user_id=? AND project IS NOT NULL", uid):
            add(r["project"])
    elif kind == "place":
        for r in await db.fetch("SELECT place FROM library WHERE place IS NOT NULL AND list=?", request.query.get("list") or "home"):
            add(r["place"])
    else:
        raise FamError("Noma’lum tur.")
    def score(k):
        if not q:
            return (0, -cnt[k])
        words = k.split()
        if k.startswith(q):
            return (0, -cnt[k])
        if any(w.startswith(q) for w in words):
            return (1, -cnt[k])
        if q in k:
            return (2, -cnt[k])
        return None
    out = [(score(k), k) for k in cnt]
    out = sorted((sc, k) for sc, k in out if sc is not None)
    return {"items": [{"value": disp[k], "n": cnt[k]} for _sc, k in out[:8]]}


@api
async def f_library_check(request, body):
    """Kutubxonaga kitob yozilayotganda: shu ro'yxatda bor-yo'qligi va boshqa ro'yxat / kitoblardan tayyor variantlar (Ustoz tavsiyasi birinchi)."""
    uid = request["uid"]
    lst = request.query.get("list") if request.query.get("list") in LIB_LISTS else "home"
    title, author = request.query.get("title") or "", request.query.get("author") or ""
    k = book_key(title)
    if len(k) < 2:
        return {"dupes": [], "suggest": []}
    from difflib import SequenceMatcher
    dupes, sug, seen = [], [], set()
    for r in await db.fetch("SELECT * FROM library ORDER BY list, pos"):
        kk = book_key(r["title"])
        if r["list"] == lst:
            if book_sim(title, r["title"], author or None, r["author"]) >= 0.86 or (len(k) >= 4 and kk.startswith(k)):
                dupes.append({"id": r["id"], "title": r["title"], "author": r["author"] or "", "place": r["place"] or ""})
            continue
        sc = 1.0 if kk.startswith(k) or k in kk else SequenceMatcher(None, k, kk[:len(k) + 4]).ratio()
        if sc >= 0.72 and kk not in seen:
            seen.add(kk)
            sug.append({"title": r["title"], "author": r["author"] or "", "pages": r["pages"], "src": LIB_LISTS.get(r["list"], r["list"]), "score": sc + (0.01 if r["list"] == "ustoz" else 0)})
    for b in await db.fetch("SELECT title, author, pages, user_id FROM books"):
        kk = book_key(b["title"])
        sc = 1.0 if kk.startswith(k) or k in kk else SequenceMatcher(None, k, kk[:len(k) + 4]).ratio()
        if sc >= 0.72 and kk not in seen:
            seen.add(kk)
            sug.append({"title": b["title"], "author": b["author"] or "", "pages": b["pages"], "src": f"{member_name(b['user_id'])}ning kitoblari", "score": sc})
    sug.sort(key=lambda x: -x["score"])
    return {"dupes": dupes[:3], "suggest": sug[:6]}


@api
async def f_library_save(request, body):
    uid = request["uid"]
    if body.get("id"):
        r = await db.fetchrow("SELECT * FROM library WHERE id=?", int(body["id"]))
        if not r:
            raise FamError("Kitob topilmadi.", 404)
        if body.get("delete"):
            if not (is_manager(uid) or r["created_by"] == uid):
                raise FamError("Kitobni kiritgan odam yoki Menejer o‘chiradi.", 403)
            await audit(uid, "delete", "library", r["id"], r["title"], {"row": r})
            await db.execute("DELETE FROM library WHERE id=?", r["id"])
            return {"ok": True}
        if "returned" in body and set(body) <= {"id", "returned"}:      # 🤝 qarzga olingan kitob egasiga qaytarildi / qaytarish bekor
            if uid not in ALL_IDS or is_relative(uid) or r["list"] != "borrowed":
                raise FamError("Faqat qarzga olingan kitobni belgilaysiz.", 403)
            await db.execute("UPDATE library SET returned=? WHERE id=?", d_iso(today()) if body.get("returned") else None, r["id"])
            await audit(uid, "edit", "library", r["id"], f"{r['title']}: {'qaytarildi' if body.get('returned') else 'qaytarish bekor'}")
            return {"ok": True}
        if body.get("edit"):
            if uid not in ALL_IDS:
                raise FamError("Faqat oila a’zolari o‘zgartiradi.", 403)
            title = cur_alpha(" ".join(str(body.get("title") or "").split()))[:150]
            if len(title) < 2:
                raise FamError("Kitob nomini yozing.")
            for x in await db.fetch("SELECT id, title, author FROM library WHERE list=? AND id != ?", r["list"], r["id"]):
                if book_sim(title, x["title"], body.get("author"), x["author"]) >= 0.86 and not body.get("force"):
                    raise FamError(f"Bu ro‘yxatda shunday kitob bor: «{x['title']}».", 409, {"dupes": [{"id": x["id"], "title": x["title"]}]})
            await db.execute("UPDATE library SET title=?, author=?, pages=?, place=?, note=? WHERE id=?", title,
                             " ".join(str(body.get("author") or "").split())[:100] or None, _pint(body.get("pages"), "Bet", 1, 20000, None),
                             str(body.get("place") or "").strip()[:60] or None, str(body.get("note") or "").strip()[:300] or None, r["id"])
            await audit(uid, "edit", "library", r["id"], title, before=r, after=await db.fetchrow("SELECT * FROM library WHERE id=?", r["id"]))
            return {"ok": True}
        if body.get("want") or body.get("read"):
            person = _person(uid, body.get("user"))
            if not can_edit_person(uid, person):
                raise FamError("Faqat o‘zingizga qo‘shasiz.", 403)
            d_ = await book_dupes(person, r["title"], r["author"])
            if d_:
                raise _dupe_error(d_)
            st = "done" if body.get("read") else "want"
            await db.execute("INSERT INTO books(user_id, title, author, pages, current, start_page, status, finished, created_at) "
                             "VALUES(?, ?, ?, ?, ?, 0, ?, ?, ?)", person, r["title"], r["author"], r["pages"], r["pages"] or 0 if st == "done" else 0,
                             st, d_iso(today()) if st == "done" else None, now().strftime("%Y-%m-%d %H:%M"))
            return {"ok": True}
        title = cur_alpha(" ".join(str(body.get("title") or "").split()))[:150]
        if len(title) < 2:
            raise FamError("Kitob nomini yozing.")
        if not (is_manager(uid) or r["created_by"] == uid):
            raise FamError("Kitobni kiritgan odam yoki Menejer o‘zgartiradi.", 403)
        await db.execute("UPDATE library SET title=?, author=?, pages=?, note=?, place=? WHERE id=?", title,
                         " ".join(str(body.get("author") or "").split())[:100] or None, _pint(body.get("pages"), "Bet", 1, 20000, None),
                         str(body.get("note") or "").strip()[:200] or None, str(body.get("place") or "").strip()[:60] or None, r["id"])
        return {"ok": True}
    lst = body.get("list")
    if lst not in LIB_LISTS:
        raise FamError("Ro‘yxatni tanlang.")
    have = {_norm_t(r["title"]) for r in await db.fetch("SELECT title FROM library WHERE list=?", lst)}
    pos = (await db.fetchrow("SELECT COALESCE(MAX(pos), 0) AS m FROM library WHERE list=?", lst))["m"] or 0
    if body.get("title") is not None and not body.get("text"):          # bitta kitob — forma orqali
        title = cur_alpha(" ".join(str(body.get("title") or "").split()))[:150]
        if len(title) < 2:
            raise FamError("Kitob nomini yozing.")
        if _norm_t(title) in have:
            raise FamError("Bu kitob ro‘yxatda bor.")
        await db.execute("INSERT INTO library(list, title, author, pages, place, pos, created_by, created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                         lst, title, " ".join(str(body.get("author") or "").split())[:100] or None, _pint(body.get("pages"), "Bet", 1, 20000, None),
                         str(body.get("place") or "").strip()[:60] or None, pos + 1, uid, now().strftime("%Y-%m-%d %H:%M"))
        return {"ok": True, "added": 1, "skipped": 0}
    added, skipped = 0, 0
    for raw in str(body.get("text") or "").splitlines()[:500]:
        p_ = _lib_parse(raw)
        if not p_:
            continue
        if _norm_t(p_[0]) in have:
            skipped += 1
            continue
        have.add(_norm_t(p_[0])); pos += 1
        await db.execute("INSERT INTO library(list, title, author, pages, pos, created_by, created_at) VALUES(?, ?, ?, ?, ?, ?, ?)",
                         lst, p_[0], p_[1] or None, p_[2], pos, uid, now().strftime("%Y-%m-%d %H:%M"))
        added += 1
    if not added and not skipped:
        raise FamError("Kitoblarni yozing: har qatorda bitta.")
    return {"ok": True, "added": added, "skipped": skipped}


# ---------------------------- 🛒 Sotib olmoqchi bo'lgan kitoblar ----------------------------
# Oilaning umumiy ro'yxati: narx (taxminiy), kim uchun, muhimligi, qayerdan. «Sotib oldim» — oila kutubxonasiga,
# xarajatlarga («Kitoblar» sohasi) va xohlasa «O'qimoqchi» ro'yxatiga bir bosishda o'tadi.
BUY_PRIO = {1: "Albatta kerak", 2: "Kerak", 3: "Keyinroq"}


def _buy_price(v):
    if v in (None, ""):
        return None
    try:
        n = int(re.sub(r"[^\d]", "", str(v)) or 0)
    except ValueError:
        n = 0
    if not 0 < n <= 100_000_000:
        raise FamError("Narxni so‘mda yozing.")
    return n


def _buy_line(line: str):
    """«Nomi — Muallif — 45 000 so‘m» → (nom, muallif, narx). Raqamli boshlanish, «(320 bet)» olib tashlanadi."""
    price = None
    m = re.search(r"[\s,;—–-]*(\d[\d\s]{2,})\s*(?:so[‘'’`ʻ]?m|sum|сўм|сум)\.?\s*$", line, re.I)
    if m:
        price = int(re.sub(r"\D", "", m.group(1)))
        line = line[:m.start()]
    p_ = _lib_parse(line)
    if not p_:
        return None
    return p_[0], p_[1], price


async def _buy_flags(rows) -> dict:
    """Har bir kitob: uyda bormi (oila kutubxonasi), Ustoz tavsiyasidami, kim o'qigan/o'qiyapti."""
    lib = await db.fetch("SELECT id, list, title, author, place FROM library")
    hix, uix = _SimIndex([x for x in lib if x["list"] == "home"]), _SimIndex([x for x in lib if x["list"] == "ustoz"])
    bix = _SimIndex(await db.fetch("SELECT user_id, title, author, status FROM books"))
    out = {}
    for r in rows:
        home = hix.first(r["title"], r["author"])
        ust = bool(uix.first(r["title"], r["author"]))
        who = {}
        for b in bix.match(r["title"], r["author"]):
            who[str(b["user_id"])] = b["status"]
        out[r["id"]] = {"home": bool(home), "home_place": (home["place"] or "") if home else "", "ustoz": ust, "who": who}
    return out


@api
async def f_bookbuy(request, body):
    uid = request["uid"]
    rows = await db.fetch("SELECT * FROM book_buy WHERE status='want' ORDER BY prio, id DESC")
    bought = await db.fetch("SELECT * FROM book_buy WHERE status='bought' ORDER BY bought_at DESC, id DESC LIMIT 60")
    fl = await _buy_flags(list(rows))
    item = lambda r, f=None: {"id": r["id"], "title": r["title"], "author": r["author"] or "", "price": r["price"], "for_id": r["for_id"],
                              "prio": r["prio"] or 2, "shop": r["shop"] or "", "note": r["note"] or "", "by": r["created_by"],
                              "created": (r["created_at"] or "")[:10], "bought_at": (r["bought_at"] or "")[:10] or None, "bought_by": r["bought_by"],
                              "paid": r["paid"], "lib_id": r["lib_id"], "expense_id": r["expense_id"], **(f or {})}
    items = [item(r, fl.get(r["id"])) for r in rows]
    # Ustoz tavsiyasidan: uyda yo'q, ro'yxatda yo'q, hech kim o'qimagan — sotib olishga taklif
    lib = await db.fetch("SELECT * FROM library ORDER BY pos, id")
    hix = _SimIndex([x for x in lib if x["list"] == "home"])
    dix = _SimIndex(await db.fetch("SELECT title, author FROM books WHERE status IN ('done', 'reading')"))
    rix = _SimIndex(list(rows) + list(bought))
    sug = []
    for u in (x for x in lib if x["list"] == "ustoz"):
        if hix.first(u["title"], u["author"]) or rix.first(u["title"], u["author"]) or dix.first(u["title"], u["author"]):
            continue
        sug.append({"lib_id": u["id"], "title": u["title"], "author": u["author"] or "", "pages": u["pages"]})
        if len(sug) >= 8:
            break
    month = d_iso(today().replace(day=1))
    spent_m = sum(r["paid"] or 0 for r in bought if (r["bought_at"] or "") >= month)
    return {"items": items, "bought": [item(r) for r in bought], "prio": BUY_PRIO, "suggest": sug, "can_edit": uid in ALL_IDS,
            "stats": {"count": len(items), "sum": sum(x["price"] or 0 for x in items), "no_price": sum(1 for x in items if not x["price"]),
                      "must": sum(1 for x in items if x["prio"] == 1), "must_sum": sum(x["price"] or 0 for x in items if x["prio"] == 1),
                      "at_home": sum(1 for x in items if x["home"]), "bought_month": sum(1 for r in bought if (r["bought_at"] or "") >= month),
                      "spent_month": spent_m}}


@api
async def f_bookbuy_save(request, body):
    """{title, author, price, for_id, prio, shop, note, force} | {text} ro'yxat bilan | {from_lib: id} |
    {id, edit...} | {id, delete} | {id, buy: true, paid, to_home, to_expense, method, category, want} | {id, unbuy: true}"""
    uid = request["uid"]
    if uid not in ALL_IDS:
        raise FamError("Faqat oila a’zolari.", 403)
    now_s = now().strftime("%Y-%m-%d %H:%M")
    want_rows = list(await db.fetch("SELECT id, title, author FROM book_buy WHERE status='want'"))

    def fields():
        title = cur_alpha(" ".join(str(body.get("title") or "").split()))[:150]
        if len(title) < 2:
            raise FamError("Kitob nomini yozing.")
        fid = body.get("for_id")
        fid = int(fid) if str(fid or "").lstrip("-").isdigit() and int(fid) in FAMILY_IDS else None
        prio = int(body.get("prio")) if str(body.get("prio")) in ("1", "2", "3") else 2
        return (title, " ".join(str(body.get("author") or "").split())[:100] or None, _buy_price(body.get("price")), fid, prio,
                " ".join(str(body.get("shop") or "").split())[:80] or None, str(body.get("note") or "").strip()[:300] or None)

    async def dup_check(title, author, exclude=None):
        if body.get("force"):
            return
        for r in want_rows:
            if r["id"] != exclude and book_sim(title, r["title"], author, r["author"]) >= 0.86:
                raise FamError(f"«{r['title']}» sotib olish ro‘yxatida bor.", 409, {"dupes": [{"id": r["id"], "title": r["title"]}]})
        for h in await db.fetch("SELECT title, author, place FROM library WHERE list='home'"):
            if book_sim(title, h["title"], author, h["author"]) >= 0.86:
                raise FamError(f"«{h['title']}» oila kutubxonasida bor{' (📍 ' + h['place'] + ')' if h['place'] else ''}.", 409, {"home": True})

    if body.get("id"):
        r = await db.fetchrow("SELECT * FROM book_buy WHERE id=?", int(body["id"]))
        if not r:
            raise FamError("Kitob topilmadi.", 404)
        if body.get("delete"):
            await audit(uid, "delete", "bookbuy", r["id"], r["title"], {"row": r})
            await db.execute("DELETE FROM book_buy WHERE id=?", r["id"])
            return {"ok": True}
        if body.get("buy"):
            if r["status"] == "bought":
                raise FamError("Bu kitob allaqachon sotib olingan.")
            paid = _buy_price(body.get("paid")) if body.get("paid") not in (None, "") else r["price"]
            lib_id = exp_id = None
            if body.get("to_home", True):
                ex = next((h for h in await db.fetch("SELECT id, title, author FROM library WHERE list='home'")
                           if book_sim(r["title"], h["title"], r["author"], h["author"]) >= 0.86), None)
                if not ex:
                    pos = (await db.fetchrow("SELECT COALESCE(MAX(pos), 0) AS m FROM library WHERE list='home'"))["m"] or 0
                    lib_id = await db.insert("INSERT INTO library(list, title, author, place, pos, created_by, created_at) VALUES('home', ?, ?, ?, ?, ?, ?) RETURNING id",
                                             r["title"], r["author"], " ".join(str(body.get("place") or "").split())[:60] or None, pos + 1, uid, now_s)
            if body.get("to_expense") and paid:
                person = r["for_id"] if r["for_id"] in FAMILY_IDS else (uid if uid in FAMILY_IDS else None)
                exp_id = await add_expense(uid, person, paid, f"Kitob: {r['title']}"[:120], body.get("category") or "ehtiyoj",
                                           body.get("method") or "naqd", d_iso(today()), area="kitob")
                await budget_alerts(request.app.get("fam_bot"), uid, body.get("category") or "ehtiyoj")
            if body.get("want") and uid in FAMILY_IDS and not await book_dupes(uid, r["title"], r["author"]):
                await db.execute("INSERT INTO books(user_id, title, author, current, start_page, status, created_at) VALUES(?, ?, ?, 0, 0, 'want', ?)",
                                 uid, r["title"], r["author"], now_s)
            await db.execute("UPDATE book_buy SET status='bought', bought_by=?, bought_at=?, paid=?, lib_id=?, expense_id=? WHERE id=?",
                             uid, now_s, paid, lib_id, exp_id, r["id"])
            return {"ok": True, "home": bool(lib_id), "expense": bool(exp_id)}
        if body.get("unbuy"):
            if r["lib_id"]:
                await db.execute("DELETE FROM library WHERE id=? AND list='home'", r["lib_id"])
            if r["expense_id"]:
                await db.execute("DELETE FROM expenses WHERE id=?", r["expense_id"])
            await db.execute("UPDATE book_buy SET status='want', bought_by=NULL, bought_at=NULL, paid=NULL, lib_id=NULL, expense_id=NULL WHERE id=?", r["id"])
            return {"ok": True}
        f = fields()
        await dup_check(f[0], f[1], exclude=r["id"])
        await db.execute("UPDATE book_buy SET title=?, author=?, price=?, for_id=?, prio=?, shop=?, note=? WHERE id=?", *f, r["id"])
        await audit(uid, "edit", "bookbuy", r["id"], f[0], before=r, after=await db.fetchrow("SELECT * FROM book_buy WHERE id=?", r["id"]))
        return {"ok": True}
    if body.get("from_lib"):
        x = await db.fetchrow("SELECT * FROM library WHERE id=?", int(body["from_lib"]))
        if not x:
            raise FamError("Kitob topilmadi.", 404)
        body = {"title": x["title"], "author": x["author"], "prio": body.get("prio") or 2, "force": body.get("force")}
    if body.get("text") is not None and body.get("title") is None:
        added, skipped = 0, 0
        for raw in str(body.get("text") or "").splitlines()[:300]:
            p_ = _buy_line(raw)
            if not p_:
                continue
            if any(book_sim(p_[0], r["title"], p_[1] or None, r["author"]) >= 0.86 for r in want_rows):
                skipped += 1
                continue
            await db.insert("INSERT INTO book_buy(title, author, price, prio, status, created_by, created_at) VALUES(?, ?, ?, 2, 'want', ?, ?) RETURNING id",
                            p_[0], p_[1] or None, p_[2], uid, now_s)
            want_rows.append({"id": 0, "title": p_[0], "author": p_[1]})
            added += 1
        if not added and not skipped:
            raise FamError("Kitoblarni yozing: har qatorda bitta.")
        return {"ok": True, "added": added, "skipped": skipped}
    f = fields()
    await dup_check(f[0], f[1])
    n = (await db.fetchrow("SELECT COUNT(*) AS n FROM book_buy WHERE status='want'"))["n"]
    if n >= 500:
        raise FamError("Ro‘yxatda 500 ta kitob — avval keraksizlarini o‘chiring.")
    bid = await db.insert("INSERT INTO book_buy(title, author, price, for_id, prio, shop, note, status, created_by, created_at) "
                          "VALUES(?, ?, ?, ?, ?, ?, ?, 'want', ?, ?) RETURNING id", *f, uid, now_s)
    return {"ok": True, "id": bid}


async def fixed_stats(person, a: date, b: date) -> list:
    """Davr bo'yicha har bir o'zgarmas vazifa: bajarilgan, kerak (uzrli kunlarsiz), ziyoda, me'yor bajarilgan kunlar/haftalar."""
    out = []
    n = await norms_of(person)
    lg = {r["day"]: r for r in await _slog(person, d_iso(a), d_iso(b))}
    days = []
    d = a
    while d <= b:
        days.append(d)
        d += timedelta(days=1)
    bmap = await book_daily(person)
    ps = await pr_start(person)
    pl = {}
    for r in await _pok(person, d_iso(a), d_iso(b)):
        pl[r["day"]] = r["c"]
    pdays = [d for d in days if d_iso(d) >= ps and not is_excused(person, d)]
    if pdays:
        cnt = sum(pl.get(d_iso(d), 0) for d in pdays)
        out.append({"key": "prayers", "icon": "🕌", "title": "5 mahal namoz va Vitr", "unit": "ta", "period": "day", "target": 6, "count": cnt,
                    "need": 6 * len(pdays), "extra": 0, "met": sum(1 for d in pdays if pl.get(d_iso(d), 0) >= 6), "slots": len(pdays)})
    for key, icon, title, unit, nk, excusable in NORM_ITEMS:
        tg = n[nk]
        if not tg:
            continue
        cnt = need = extra = met = slots = 0
        for d in days:
            c = bmap.get(d_iso(d), 0) if key == "book" else ((lg.get(d_iso(d)) or {}).get("qazo_rak" if key == "qazo" else key) or 0)
            cnt += c
            if excusable and is_excused(person, d):
                extra += c
                continue
            need += tg; slots += 1; met += c >= tg; extra += max(0, c - tg)
        out.append({"key": key, "icon": icon, "title": title, "unit": unit, "period": "day", "target": tg, "count": cnt, "need": need,
                    "extra": extra, "met": met, "slots": slots})
    for h in _habits.values():
        if not habit_applies(h, person):
            continue
        uid_ = 0 if h["scope"] == "common" else person
        rows = {r["pkey"]: r["cnt"] for r in await _hlog(uid_, d_iso(a - timedelta(days=6)), d_iso(b)) if r["habit_id"] == h["id"]}
        keys = [d_iso(d) for d in days if not (h["excusable"] and is_excused(person, d))] if h["period"] == "day" else sorted({week_key(d) for d in days})
        cnt = sum(rows.get(k, 0) for k in keys)
        if h["period"] == "day":
            cnt += sum(rows.get(d_iso(d), 0) for d in days if h["excusable"] and is_excused(person, d))
        met = sum(1 for k in keys if rows.get(k, 0) >= h["target"])
        out.append({"key": f"h:{h['id']}", "icon": h["icon"] or "✅", "title": h["title"], "unit": h["unit"] or "", "period": h["period"],
                    "target": h["target"], "count": cnt, "need": h["target"] * len(keys),
                    "extra": sum(max(0, rows.get(k, 0) - h["target"]) for k in keys), "met": met, "slots": len(keys),
                    "common": h["scope"] == "common"})
    return out

# ============================ 6-versiya ============================
# ---------------------------- Hijriy taqvim (jadval usuli; Menejer ±kun tuzatadi) ----------------------------
HIJRI_MONTHS = ["", "Muharram", "Safar", "Rabiul-avval", "Rabiul-oxir", "Jumodul-avval", "Jumodul-oxir", "Rajab", "Sha’bon",
                "Ramazon", "Shavvol", "Zulqa’da", "Zulhijja"]
ISLAMIC_DAYS = {(1, 1): ("🌙", "Hijriy yangi yil"), (1, 10): ("🌙", "Ashuro kuni"), (9, 1): ("🌙", "Ramazon oyi boshlanishi"),
                (9, 27): ("✨", "Qadr kechasi (taxminan)"), (10, 1): ("🎉", "Ramazon hayiti"), (12, 9): ("🕋", "Arafa kuni"),
                (12, 10): ("🐑", "Qurbon hayiti")}
_hcfg = {"offset": 0}


def _g2h_tab(g: date):
    l_ = g.toordinal() + 1721425 - 1948440 + 10632
    n = (l_ - 1) // 10631
    l_ = l_ - 10631 * n + 354
    j = ((10985 - l_) // 5316) * ((50 * l_) // 17719) + (l_ // 5670) * ((43 * l_) // 15238)
    l_ = l_ - ((30 - j) // 15) * ((17719 * j) // 50) - (j // 16) * ((15238 * j) // 43) + 29
    m = (24 * l_) // 709
    d = l_ - (709 * m) // 24
    return 30 * n + j - 30, m, d


def _h2g_tab(y, m, d) -> date:
    jdn = (11 * y + 3) // 30 + 354 * y + 30 * m - (m - 1) // 2 + d + 1948440 - 385
    return date.fromordinal(jdn - 1721425)


def g2h(g: date):
    return _g2h_tab(g + timedelta(days=_hcfg["offset"]))


def h2g(y, m, d) -> date:
    return _h2g_tab(y, m, d) - timedelta(days=_hcfg["offset"])


def hijri_str(g: date) -> str:
    y, m, d = g2h(g)
    return f"{d} {HIJRI_MONTHS[m]} {y}"


def islamic_event(g: date):
    y, m, d = g2h(g)
    return ISLAMIC_DAYS.get((m, d))


def upcoming_events(g: date, days: int = 60) -> list:
    out = []
    for i in range(days + 1):
        x = g + timedelta(days=i)
        ev = islamic_event(x)
        if ev:
            out.append({"day": d_iso(x), "in": i, "icon": ev[0], "title": ev[1], "hijri": hijri_str(x)})
    return out


# ---------------------------- Ro'za ----------------------------
FAST_KINDS = {"ramazon": "Ramazon", "qazo": "Qazo ro‘za", "nafl": "Nafl ro‘za", "nazr": "Nazr ro‘za"}


def fast_forbidden(g: date) -> bool:
    y, m, d = g2h(g)
    return (m == 10 and d == 1) or (m == 12 and 10 <= d <= 13)


def nafl_reason(g: date):
    y, m, d = g2h(g)
    if fast_forbidden(g) or m == 9:
        return None
    if m == 12 and d == 9:
        return "Arafa kuni"
    if m == 1 and d in (9, 10, 11):
        return "Ashuro" if d == 10 else "Ashuro bilan birga"
    if m == 10 and 2 <= d <= 7:
        return "Shavvol olti kuni"
    if 13 <= d <= 15:
        return "Ayyomi biyz"
    if g.weekday() == 0:
        return "Dushanba"
    if g.weekday() == 3:
        return "Payshanba"
    return None


def ramadan_of(hy: int):
    a = h2g(hy, 9, 1)
    b = h2g(hy, 10, 1) - timedelta(days=1)
    return a, b


async def fast_state(person) -> dict:
    init = int(await kv_get(f"fast_qazo:{person}") or 0)
    rows = await db.fetch("SELECT day, kind, status FROM fasts WHERE user_id=?", person)
    missed = sum(1 for r in rows if r["kind"] == "ramazon" and r["status"] == "missed")
    kept_q = sum(1 for r in rows if r["kind"] == "qazo")
    return {"initial": init, "missed_ramadan": missed, "kept_qazo": kept_q, "left": max(0, init + missed - kept_q), "rows": rows}


def fast_calc(birth: date, baligh_age: int, start: date, female: bool, fasted_pct: int, hayz: int, made_up: bool) -> dict:
    """Qazo ro'za hisoblagich: balog'atdan ro'zani muntazam tuta boshlagan kungacha bo'lgan Ramazonlar.
    Tutilmagan kunlar — qazo; ayollarda tutilgan Ramazonlardagi hayz kunlari ham (keyin tutib berilmagan bo'lsa) qazo."""
    try:
        baligh = birth.replace(year=birth.year + baligh_age)
    except ValueError:
        baligh = birth.replace(year=birth.year + baligh_age, day=28)
    out, total = [], 0
    if start > baligh:
        y0, y1 = g2h(baligh)[0], g2h(start)[0]
        for hy in range(y0, y1 + 1):
            a, b = ramadan_of(hy)
            lo, hi = max(a, baligh), min(b, start - timedelta(days=1))
            if lo > hi:
                continue
            days = (hi - lo).days + 1
            miss = round(days * (100 - fasted_pct) / 100)
            hz = 0
            if female and hayz and not made_up:
                hz = min(days - miss, round(hayz * (days - miss) / days)) if days else 0
            owed = miss + hz
            total += owed
            out.append({"hy": hy, "from": d_iso(lo), "to": d_iso(hi), "days": days, "missed": miss, "hayz": hz, "owed": owed})
    return {"baligh": d_iso(baligh), "ramadans": out, "count": len(out), "total": total}


async def fast_breakdown(person, kept: int):
    raw = await kv_get(f"fastcalc:{person}")
    if not raw:
        return None
    try:
        p_ = json.loads(raw)
        r = fast_calc(d_parse(p_["birth"]), int(p_.get("baligh_age") or 15), d_parse(p_["start"]), bool(p_.get("female")),
                      int(p_.get("fasted_pct") or 0), int(p_.get("hayz") or 0), bool(p_.get("made_up")))
    except Exception:
        return None
    left = kept
    for x in r["ramadans"]:                                  # tutilgan qazolar eng eskisidan boshlab uziladi
        x["paid"] = min(x["owed"], left)
        left -= x["paid"]
    r["params"] = p_
    return r


@api
async def f_fast_calc(request, body):
    uid = request["uid"]
    person = _person(uid, body.get("user"))
    if not body.get("birth"):
        stored = await kv_get(f"fastcalc:{person}")
        return {"params": json.loads(stored) if stored else None}
    birth, start = _date(body.get("birth")), _date(body.get("start"))
    if start <= birth:
        raise FamError("Ro‘zani boshlagan sana tug‘ilgan sanadan keyin bo‘lsin.")
    age = _pint(body.get("baligh_age"), "Balog‘at yoshi", 7, 20, 15)
    r = fast_calc(birth, age, start, bool(body.get("female")), _pint(body.get("fasted_pct"), "Tutilgan ulush", 0, 100, 0),
                  _pint(body.get("hayz"), "Hayz kunlari", 0, 15, 0), bool(body.get("made_up")))
    if body.get("apply"):
        if not can_set_norms(uid, person):
            raise FamError("Qazo ro‘za qarzini Menejer belgilaydi.", 403)
        await kv_set(f"fast_qazo:{person}", str(r["total"]))
        await kv_set(f"fastcalc:{person}", json.dumps({k: body.get(k) for k in ("birth", "baligh_age", "start", "female", "fasted_pct", "hayz", "made_up")}))
        r["applied"] = True
    return r


@api
async def f_fasts(request, body):
    uid = request["uid"]
    person = _person(uid, request.query.get("user"))
    t = today()
    hy_now, hm_now, _ = g2h(t)
    # standart: hozirgi yoki eng oxirgi o'tgan Ramazon
    hy = _pint(request.query.get("hy"), "Hijriy yil", 1400, 1600, None) or (hy_now if hm_now >= 9 else hy_now - 1)
    a, b = ramadan_of(hy)
    st = await fast_state(person)
    by_day = {r["day"]: r for r in st["rows"]}
    see_exc = can_see_exc(uid, person)
    rdays = []
    d = a
    while d <= b:
        r = by_day.get(d_iso(d))
        rdays.append({"day": d_iso(d), "n": (d - a).days + 1, "wd": WD_SHORT[d.weekday()],
                      "status": r["status"] if r and r["kind"] == "ramazon" else None, "future": d > t,
                      "excused": see_exc and is_excused(person, d)})
        d += timedelta(days=1)
    ys, ye = date(t.year, 1, 1), t
    year_rows = [r for r in st["rows"] if d_iso(ys) <= r["day"] <= d_iso(ye)]
    by_kind = {k: sum(1 for r in year_rows if r["kind"] == k and r["status"] == "kept") for k in FAST_KINDS}
    sugg = []
    for i in range(0, 15):
        x = t + timedelta(days=i)
        rs = nafl_reason(x)
        if rs:
            sugg.append({"day": d_iso(x), "in": i, "reason": rs, "hijri": hijri_str(x), "kept": bool(by_day.get(d_iso(x)))})
    recent = sorted([r for r in st["rows"] if r["kind"] != "ramazon"], key=lambda r: r["day"], reverse=True)[:12]
    fid = int(await kv_get("fidya_per_day") or 0)
    plan = int(await kv_get(f"fast_plan:{person}") or 0)
    eta = None
    if plan and st["left"]:
        weeks = -(-st["left"] // plan)
        eta = d_iso(t + timedelta(weeks=weeks))
    return {"user": person, "hy": hy, "ramadan": {"from": d_iso(a), "to": d_iso(b), "days": rdays,
            "kept": sum(1 for x in rdays if x["status"] == "kept"), "missed": sum(1 for x in rdays if x["status"] == "missed"),
            "now": a <= t <= b, "in": (a - t).days if a > t else None},
            "qazo": {k: st[k] for k in ("initial", "missed_ramadan", "kept_qazo", "left")},
            "year": {"kinds": by_kind, "total": sum(by_kind.values()), "year": t.year},
            "suggest": sugg, "recent": [{"day": r["day"], "kind": r["kind"]} for r in recent],
            "today": {"day": d_iso(t), "hijri": hijri_str(t), "fast": (by_day.get(d_iso(t)) or {}).get("kind"), "forbidden": fast_forbidden(t),
                      "reason": nafl_reason(t)},
            "fidya": {"per_day": fid, "total": fid * st["left"]},
            "plan": plan, "eta": eta, "breakdown": await fast_breakdown(person, st["kept_qazo"]),
            "kept_week": sum(1 for r in st["rows"] if r["kind"] == "qazo" and r["day"] >= d_iso(t - timedelta(days=t.weekday()))),
            "can_edit": can_edit_person(uid, person), "can_norms": can_set_norms(uid, person), "can_manage": can_manage(uid)}


@api
async def f_fast_save(request, body):
    """{user, day, kind, status?} — belgilash; {user, day, delete} — o'chirish; {user, qazo_initial}; {fidya_per_day}."""
    uid = request["uid"]
    if "fidya_per_day" in body:
        if not can_manage(uid):
            raise FamError("Fidya miqdorini Menejer belgilaydi.", 403)
        await kv_set("fidya_per_day", str(_pint(body.get("fidya_per_day"), "Fidya", 0, 10_000_000, 0)))
        return {"ok": True}
    person = _person(uid, body.get("user"))
    if "plan" in body:
        if not can_edit_person(uid, person):
            raise FamError("Faqat o‘zingizga reja qo‘yasiz.", 403)
        await kv_set(f"fast_plan:{person}", str(_pint(body.get("plan"), "Haftada necha kun", 0, 7, 0)))
        return {"ok": True}
    if "qazo_initial" in body:
        if not can_set_norms(uid, person):
            raise FamError("Qazo ro‘za qarzini Menejer belgilaydi.", 403)
        await kv_set(f"fast_qazo:{person}", str(_pint(body.get("qazo_initial"), "Qazo ro‘zalar", 0, 20000, 0)))
        return {"ok": True}
    if not can_edit_person(uid, person):
        raise FamError("Faqat o‘zingiznikini belgilaysiz.", 403)
    d = _date(body.get("day"))
    if d > today():
        raise FamError("Kelajakdagi kunni belgilab bo‘lmaydi.")
    if body.get("delete"):
        fr = await db.fetchrow("SELECT * FROM fasts WHERE user_id=? AND day=?", person, d_iso(d))
        if fr:
            await audit(uid, "delete", "fast", 0, f"{FAST_KINDS.get(fr['kind'], fr['kind'])} — {uz_day(d)}", {"row": fr})
        await db.execute("DELETE FROM fasts WHERE user_id=? AND day=?", person, d_iso(d))
        return {"ok": True}
    kind = body.get("kind")
    if kind not in FAST_KINDS:
        raise FamError("Ro‘za turini tanlang.")
    y, m, _d = g2h(d)
    if kind == "ramazon" and m != 9:
        raise FamError("Bu kun Ramazon oyiga to‘g‘ri kelmaydi.")
    if kind != "ramazon" and m == 9:
        raise FamError("Ramazon kunlari «Ramazon» bo‘limida belgilanadi.")
    if fast_forbidden(d):
        raise FamError("Hayit kunlari ro‘za tutilmaydi.")
    status = "missed" if kind == "ramazon" and body.get("status") == "missed" else "kept"
    await db.execute("INSERT INTO fasts(user_id, day, kind, status, created_by) VALUES(?, ?, ?, ?, ?) "
                     "ON CONFLICT(user_id, day) DO UPDATE SET kind=excluded.kind, status=excluded.status", person, d_iso(d), kind, status, uid)
    return {"ok": True, "left": (await fast_state(person))["left"]}


# ---------------------------- Hifz: Qur'on yodlash ----------------------------
SURAHS = [("Fotiha", 7), ("Baqara", 286), ("Oli Imron", 200), ("Niso", 176), ("Moida", 120), ("An’om", 165), ("A’rof", 206), ("Anfol", 75),
          ("Tavba", 129), ("Yunus", 109), ("Hud", 123), ("Yusuf", 111), ("Ra’d", 43), ("Ibrohim", 52), ("Hijr", 99), ("Nahl", 128), ("Isro", 111),
          ("Kahf", 110), ("Maryam", 98), ("Toho", 135), ("Anbiyo", 112), ("Haj", 78), ("Mu’minun", 118), ("Nur", 64), ("Furqon", 77),
          ("Shuaro", 227), ("Naml", 93), ("Qasas", 88), ("Ankabut", 69), ("Rum", 60), ("Luqmon", 34), ("Sajda", 30), ("Ahzob", 73), ("Saba", 54),
          ("Fotir", 45), ("Yosin", 83), ("Soffot", 182), ("Sod", 88), ("Zumar", 75), ("G‘ofir", 85), ("Fussilat", 54), ("Sho‘ro", 53),
          ("Zuxruf", 89), ("Duxon", 59), ("Josiya", 37), ("Ahqof", 35), ("Muhammad", 38), ("Fath", 29), ("Hujurot", 18), ("Qof", 45),
          ("Zoriyot", 60), ("Tur", 49), ("Najm", 62), ("Qamar", 55), ("Rohman", 78), ("Voqia", 96), ("Hadid", 29), ("Mujodala", 22),
          ("Hashr", 24), ("Mumtahana", 13), ("Sof", 14), ("Juma", 11), ("Munofiqun", 11), ("Tag‘obun", 18), ("Taloq", 12), ("Tahrim", 12),
          ("Mulk", 30), ("Qalam", 52), ("Hoqqa", 52), ("Maorij", 44), ("Nuh", 28), ("Jin", 28), ("Muzzammil", 20), ("Muddassir", 56),
          ("Qiyomat", 40), ("Inson", 31), ("Mursalot", 50), ("Naba", 40), ("Noziot", 46), ("Abasa", 42), ("Takvir", 29), ("Infitor", 19),
          ("Mutaffifin", 36), ("Inshiqoq", 25), ("Buruj", 22), ("Toriq", 17), ("A’lo", 19), ("G‘oshiya", 26), ("Fajr", 30), ("Balad", 20),
          ("Shams", 15), ("Layl", 21), ("Zuho", 11), ("Sharh", 8), ("Tin", 8), ("Alaq", 19), ("Qadr", 5), ("Bayyina", 8), ("Zalzala", 8),
          ("Odiyot", 11), ("Qoria", 11), ("Takosur", 8), ("Asr", 3), ("Humaza", 9), ("Fil", 5), ("Quraysh", 4), ("Mo‘un", 7), ("Kavsar", 3),
          ("Kofirun", 6), ("Nasr", 3), ("Masad", 5), ("Ixlos", 4), ("Falaq", 5), ("Nos", 6)]
TOTAL_AYAHS = sum(a for _, a in SURAHS)            # 6236
REVIEW_DAYS = [1, 2, 4, 7, 14, 30, 60, 90]


def surah_juz(n: int) -> int:
    return 30 if n >= 78 else 29 if n >= 67 else 28 if n >= 58 else 0


@api
async def f_hifz(request, body):
    uid = request["uid"]
    person = _person(uid, request.query.get("user"))
    t = today()
    rows = {r["surah"]: r for r in await db.fetch("SELECT * FROM hifz WHERE user_id=?", person)}
    items = {}
    for n, r in rows.items():
        items[n] = {"status": r["status"], "ayahs": r["ayahs"] or 0, "level": r["level"] or 0, "next": r["next_rev"], "last": r["last_rev"],
                    "done_on": r["done_on"], "started": r["started"], "reviews": r["reviews"] or 0,
                    "due": r["status"] == "done" and bool(r["next_rev"]) and r["next_rev"] <= d_iso(t)}
    mem = [n for n, x in items.items() if x["status"] == "done"]
    ay = sum(SURAHS[n - 1][1] for n in mem) + sum(x["ayahs"] for n, x in items.items() if x["status"] == "learning")
    week = await db.fetch("SELECT kind, COUNT(*) AS c FROM hifz_log WHERE user_id=? AND day >= ? GROUP BY kind", person, d_iso(t - timedelta(days=6)))
    wk = {r["kind"]: r["c"] for r in week}
    days = {r["day"] for r in await db.fetch("SELECT DISTINCT day FROM hifz_log WHERE user_id=? AND day >= ?", person, d_iso(t - timedelta(days=400)))}
    streak, d = 0, t
    if d_iso(d) not in days:
        d -= timedelta(days=1)
    while d_iso(d) in days:
        streak += 1
        d -= timedelta(days=1)
    return {"user": person, "surahs": [{"n": i + 1, "name": nm, "ayahs": a, "juz": surah_juz(i + 1)} for i, (nm, a) in enumerate(SURAHS)],
            "items": {str(k): v for k, v in items.items()},
            "stats": {"surahs": len(mem), "ayahs": ay, "pct": round(ay * 100 / TOTAL_AYAHS, 1), "learning": sum(1 for x in items.values() if x["status"] == "learning"),
                      "due": sum(1 for x in items.values() if x["due"]), "reviews_week": wk.get("review", 0), "new_week": wk.get("done", 0) + wk.get("progress", 0),
                      "streak": streak, "juz30": sum(1 for n in mem if n >= 78), "total": TOTAL_AYAHS},
            "can_edit": can_edit_person(uid, person)}


@api
async def f_hifz_save(request, body):
    """{user, surah, action: start|progress|done|review|remove, ayahs?, result?: ok|hard}"""
    uid = request["uid"]
    person = _person(uid, body.get("user"))
    if not can_edit_person(uid, person):
        raise FamError("Faqat o‘zingiznikini belgilaysiz.", 403)
    n = _pint(body.get("surah"), "Sura", 1, 114, None)
    if not n:
        raise FamError("Surani tanlang.")
    act = body.get("action")
    t = d_iso(today())
    r = await db.fetchrow("SELECT * FROM hifz WHERE user_id=? AND surah=?", person, n)
    total = SURAHS[n - 1][1]

    async def log(kind):
        await db.execute("INSERT INTO hifz_log(user_id, day, surah, kind) VALUES(?, ?, ?, ?)", person, t, n, kind)

    if act == "remove":
        await db.execute("DELETE FROM hifz WHERE user_id=? AND surah=?", person, n)
        return {"ok": True}
    if act in ("start", "progress"):
        ay = _pint(body.get("ayahs"), "Oyatlar", 0, total, 0) if act == "progress" else 0
        if ay >= total:
            act = "done"
        else:
            if r:
                await db.execute("UPDATE hifz SET status='learning', ayahs=? WHERE user_id=? AND surah=?", ay, person, n)
            else:
                await db.execute("INSERT INTO hifz(user_id, surah, status, ayahs, started, level, reviews) VALUES(?, ?, 'learning', ?, ?, 0, 0)",
                                 person, n, ay, t)
            if act == "progress":
                await log("progress")
            return {"ok": True}
    if act == "done":
        nxt = d_iso(today() + timedelta(days=REVIEW_DAYS[0]))
        if r:
            await db.execute("UPDATE hifz SET status='done', ayahs=?, done_on=?, level=0, next_rev=?, last_rev=? WHERE user_id=? AND surah=?",
                             total, t, nxt, t, person, n)
        else:
            await db.execute("INSERT INTO hifz(user_id, surah, status, ayahs, started, done_on, level, next_rev, last_rev, reviews) "
                             "VALUES(?, ?, 'done', ?, ?, ?, 0, ?, ?, 0)", person, n, total, t, t, nxt, t)
        await log("done")
        return {"ok": True}
    if act == "review":
        if not r or r["status"] != "done":
            raise FamError("Avval surani «yodladim» deb belgilang.")
        lvl = 0 if body.get("result") == "hard" else min(len(REVIEW_DAYS) - 1, (r["level"] or 0) + 1)
        nxt = d_iso(today() + timedelta(days=REVIEW_DAYS[lvl]))
        await db.execute("UPDATE hifz SET level=?, next_rev=?, last_rev=?, reviews=COALESCE(reviews, 0) + 1 WHERE user_id=? AND surah=?",
                         lvl, nxt, t, person, n)
        await log("review")
        return {"ok": True, "next": nxt}
    raise FamError("Amalni tanlang.")


# ---------------------------- Muhim sanalar ----------------------------
DATE_KINDS = {"birthday": ("🎂", "Tug‘ilgan kun"), "anniv": ("💍", "Yillik"), "visit": ("🤝", "Silai rahm / ziyorat"), "other": ("📌", "Boshqa")}


def _next_yearly(m: int, d: int, t: date) -> date:
    for y in (t.year, t.year + 1, t.year + 2):
        try:
            x = date(y, m, d)
        except ValueError:
            x = date(y, 2, 28)
        if x >= t:
            return x
    return t


def date_next(r, t: date):
    if r["kind"] == "visit" and r["every_days"]:
        base = d_parse(r["last_done"]) if r["last_done"] else t
        return base + timedelta(days=r["every_days"])
    return _next_yearly(r["month"], r["day"], t)


def date_out(r, uid, t: date) -> dict:
    nx = date_next(r, t)
    x = {"id": r["id"], "title": r["title"], "kind": r["kind"], "icon": DATE_KINDS.get(r["kind"], ("📌",))[0], "month": r["month"], "day": r["day"],
         "year": r["year"], "every": r["every_days"], "last": r["last_done"], "before": r["remind_before"] or 0, "next": d_iso(nx),
         "in": (nx - t).days, "by": r["created_by"], "private": bool(r["private"]),
         "can_edit": r["created_by"] == uid or (is_manager(uid) and not r["private"])}
    if r["year"] and r["kind"] in ("birthday", "anniv"):
        x["years"] = nx.year - r["year"]
    return x


def date_visible(r, uid) -> bool:
    """Maxfiy sana — faqat kiritgan odamga (Menejerga ham, turmush o'rtog'iga ham ko'rinmaydi)."""
    return not r["private"] or r["created_by"] == uid


@api
async def f_dates(request, body):
    uid = request["uid"]
    t = today()
    items = [date_out(r, uid, t) for r in await db.fetch("SELECT * FROM fdates ORDER BY id") if date_visible(r, uid)]
    items.sort(key=lambda x: x["in"])
    return {"items": items, "kinds": {k: list(v) for k, v in DATE_KINDS.items()}, "events": upcoming_events(t, 90),
            "hijri": hijri_str(t), "offset": _hcfg["offset"], "can_manage": can_manage(uid)}


@api
async def f_date_save(request, body):
    uid = request["uid"]
    if "hijri_offset" in body:
        if not can_manage(uid):
            raise FamError("Hijriy sanani Menejer tuzatadi.", 403)
        _hcfg["offset"] = _pint(body.get("hijri_offset"), "Tuzatish", -3, 3, 0)
        await kv_set("hijri_offset", str(_hcfg["offset"]))
        return {"ok": True, "hijri": hijri_str(today())}
    r = None
    if body.get("id"):
        r = await db.fetchrow("SELECT * FROM fdates WHERE id=?", int(body["id"]))
        if not r or not date_visible(r, uid):
            raise FamError("Sana topilmadi.", 404)
        if body.get("done"):
            await db.execute("UPDATE fdates SET last_done=? WHERE id=?", d_iso(today()), r["id"])
            return {"ok": True}
        if not (r["created_by"] == uid or (is_manager(uid) and not r["private"])):
            raise FamError("Sanani kiritgan odam yoki Menejer o‘zgartiradi.", 403)
        if body.get("delete"):
            await audit(uid, "delete", "fdate", r["id"], r["title"], {"row": r}, private=r["private"])
            await db.execute("DELETE FROM fdates WHERE id=?", r["id"])
            return {"ok": True}
    title = " ".join(str(body.get("title") or "").split())[:100]
    if len(title) < 2:
        raise FamError("Nomini yozing (masalan: Onamning tug‘ilgan kuni).")
    kind = body.get("kind") if body.get("kind") in DATE_KINDS else "other"
    every = _pint(body.get("every"), "Necha kunda", 1, 365, None) if kind == "visit" else None
    if kind == "visit" and not every:
        raise FamError("Necha kunda bir ziyorat qilinishini yozing.")
    m = d_ = y = None
    if kind != "visit":
        dt = str(body.get("date") or "")
        mm = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", dt)
        if not mm:
            raise FamError("Sanani tanlang.")
        y, m, d_ = int(mm.group(1)), int(mm.group(2)), int(mm.group(3))
        if not body.get("year_known"):
            y = None
    before = _pint(body.get("before"), "Necha kun oldin", 0, 30, 0)
    last = d_iso(_date(body.get("last"))) if kind == "visit" and body.get("last") else (r["last_done"] if r else None)
    priv = 1 if body.get("private") else 0
    if r:
        if r["created_by"] != uid:
            priv = r["private"]                          # maxfiylikni faqat kiritgan odam o'zgartiradi
        await db.execute("UPDATE fdates SET title=?, kind=?, month=?, day=?, year=?, every_days=?, remind_before=?, last_done=?, private=? WHERE id=?",
                         title, kind, m, d_, y, every, before, last, priv, r["id"])
        await audit(uid, "edit", "fdate", r["id"], title, private=priv, before=r, after=await db.fetchrow("SELECT * FROM fdates WHERE id=?", r["id"]))
        return {"ok": True}
    await db.execute("INSERT INTO fdates(title, kind, month, day, year, every_days, last_done, remind_before, created_by, created_at, private) "
                     "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", title, kind, m, d_, y, every, last or (d_iso(today()) if kind == "visit" else None),
                     before, uid, now().strftime("%Y-%m-%d %H:%M"), priv)
    return {"ok": True}


# ---------------------------- Byudjet: Ehtiyoj va Xohishga haftalik va oylik limit (Zarurga — yo'q) ----------------------------
BUDGET_CATS = ("ehtiyoj", "xohish")


async def budget_cfg() -> dict:
    try:
        c = json.loads(await kv_get("budget") or "{}")
    except ValueError:
        c = {}
    return {"week": {k: (c.get("week") or {}).get(k) for k in BUDGET_CATS},
            "month": {**{k: (c.get("month") or {}).get(k) for k in BUDGET_CATS}, "total": (c.get("month") or {}).get("total")}}


def _bstate(spent, limit):
    if not limit:
        return None
    p_ = round(spent * 100 / limit)
    return {"limit": limit, "spent": spent, "left": limit - spent, "pct": p_, "state": "over" if p_ >= 100 else "warn" if p_ >= 80 else "ok"}


async def _spent(a: date, b: date, viewer=None) -> dict:
    a_, b_ = d_iso(a), d_iso(b)
    rows = [r for r in await db.fetch("SELECT day, amount, category, private, created_by, user_id FROM expenses") if a_ <= r["day"] <= b_]
    rows = [r for r in rows if exp_visible(r, viewer) and not is_relative(r["user_id"] or r["created_by"])]     # byudjet — er-xotinniki
    out = {k: sum(r["amount"] for r in rows if r["category"] == k) for k in EXP_CATS}
    out["total"] = sum(r["amount"] for r in rows)
    return out


async def budget_status(viewer=None, d: date = None) -> dict:
    d = d or today()
    cfg = await budget_cfg()
    ws = d - timedelta(days=d.weekday())
    we = ws + timedelta(days=6)
    ma, mb = month_bounds(d_iso(d)[:7])
    sw, sm = await _spent(ws, min(we, d), viewer), await _spent(ma, min(mb, d), viewer)
    week = {k: _bstate(sw[k], cfg["week"][k]) for k in BUDGET_CATS}
    month = {k: _bstate(sm[k], cfg["month"][k]) for k in (*BUDGET_CATS, "total")}
    dl_w, dl_m = (we - d).days + 1, (mb - d).days + 1
    for x in week.values():
        if x:
            x["per_day"] = max(0, x["left"]) // dl_w
    for x in month.values():
        if x:
            x["per_day"] = max(0, x["left"]) // dl_m
    return {"cfg": cfg, "week": week, "month": month, "week_label": f"{uz_day(ws)} – {uz_day(we)}", "month_label": f"{MONTHS_T[ma.month]} {ma.year}",
            "days_left_week": dl_w, "days_left_month": dl_m, "spent_week": sw, "spent_month": sm,
            "any": any(cfg["week"].values()) or any(cfg["month"].values())}


@api
async def f_budget(request, body):
    uid = request["uid"]
    st = await budget_status(uid)
    cfg = st["cfg"]
    t = today()
    hist = []
    ws = t - timedelta(days=t.weekday())
    for i in range(7, -1, -1):
        a = ws - timedelta(days=7 * i)
        s_ = await _spent(a, min(a + timedelta(days=6), t), uid)
        hist.append({"from": d_iso(a), "label": f"{a.day}.{a.month:02d}", **{k: s_[k] for k in BUDGET_CATS}})
    mh = []
    y, m = t.year, t.month
    for i in range(6):
        a, b = month_bounds(f"{y}-{m:02d}")
        s_ = await _spent(a, min(b, t), uid)
        mh.append({"month": f"{y}-{m:02d}", "label": MONTHS_T[m][:3], **{k: s_[k] for k in (*BUDGET_CATS, "zarur", "total")}})
        m -= 1
        if m < 1:
            m, y = 12, y - 1
    mh.reverse()
    def kept(lst, per):
        res = {}
        for k in BUDGET_CATS:
            lim = cfg[per][k]
            past = lst[:-1]
            res[k] = {"kept": sum(1 for x in past if lim and x[k] <= lim), "of": len(past) if lim else 0}
        return res
    return {**st, "weeks": hist, "months": mh, "kept_weeks": kept(hist, "week"), "kept_months": kept(mh, "month"),
            "can_manage": can_manage(uid), "cats": EXP_CATS}


@api
async def f_budget_save(request, body):
    uid = request["uid"]
    if not can_manage(uid):
        raise FamError("Limitlarni Menejer belgilaydi.", 403)
    def v(x):
        return _pint(x, "Limit", 0, 10_000_000_000, None) if str(x or "").strip() not in ("", "0") else None
    clean = lambda x: re.sub(r"[^\d]", "", str(x or ""))
    cfg = {"week": {k: v(clean((body.get("week") or {}).get(k))) for k in BUDGET_CATS},
           "month": {**{k: v(clean((body.get("month") or {}).get(k))) for k in BUDGET_CATS}, "total": v(clean((body.get("month") or {}).get("total")))}}
    await kv_set("budget", json.dumps(cfg))
    return {"ok": True}


# ---------------------------- Oila indeksi (0–100) ----------------------------
INDEX_W = {"tasks": 30, "spirit": 35, "books": 15, "money": 20}


async def person_parts(person, a: date, b: date) -> dict:
    b = min(b, today())
    if a > b:
        return {"tasks": None, "spirit": None, "books": None}
    dm = await done_map(a, b)
    tot = dn = 0
    d = a
    while d <= b:
        for t in tasks_on(d, person):
            tot += 1
            dn += (t["id"], d_iso(d)) in dm
        d += timedelta(days=1)
    fs = await fixed_stats(person, a, b)
    sp = [min(1, x["count"] / x["need"]) for x in fs if x["key"] != "book" and x["need"]]
    bk = [min(1, x["count"] / x["need"]) for x in fs if x["key"] == "book" and x["need"]]
    return {"tasks": round(dn * 100 / tot) if tot else None, "spirit": round(sum(sp) * 100 / len(sp)) if sp else None,
            "books": round(sum(bk) * 100 / len(bk)) if bk else None}


async def money_part(a: date, b: date):
    cfg = await budget_cfg()
    b = min(b, today())
    scores = []
    sm = await _spent(a, b)
    for k in (*BUDGET_CATS, "total"):
        lim = cfg["month"].get(k)
        if lim:
            r = sm[k] / lim
            scores.append(100 if r <= 1 else max(0, 100 - (r - 1) * 200))
    ws = a - timedelta(days=a.weekday())
    while ws <= b:
        s_ = await _spent(max(ws, a), min(ws + timedelta(days=6), b))
        for k in BUDGET_CATS:
            lim = cfg["week"].get(k)
            if lim:
                r = s_[k] / lim
                scores.append(100 if r <= 1 else max(0, 100 - (r - 1) * 200))
        ws += timedelta(days=7)
    return round(sum(scores) / len(scores)) if scores else None


def _score(parts: dict):
    got = [(INDEX_W[k], v) for k, v in parts.items() if v is not None and k in INDEX_W]
    return round(sum(w * v for w, v in got) / sum(w for w, _ in got)) if got else None


async def month_index(ym: str) -> dict:
    a, b = month_bounds(ym)
    cur = ym == d_iso(today())[:7]
    if not cur:
        c = await kv_get(f"idx:{ym}")
        if c:
            return json.loads(c)
    money = await money_part(a, b)
    people = []
    for u in FAMILY_IDS:
        p_ = await person_parts(u, a, b)
        people.append({"id": u, **p_, "money": money, "score": _score({**p_, "money": money})})
    fam = {k: (round(sum(p_[k] for p_ in people if p_[k] is not None) / max(1, sum(1 for p_ in people if p_[k] is not None)))
               if any(p_[k] is not None for p_ in people) else None) for k in ("tasks", "spirit", "books")}
    fam["money"] = money
    out = {"month": ym, "label": f"{MONTHS_T[a.month][:3]}", "family": {**fam, "score": _score(fam)}, "people": people}
    if not cur and a < today():
        await kv_set(f"idx:{ym}", json.dumps(out), quiet=True)
    return out


@api
async def f_index(request, body):
    n = _pint(request.query.get("months"), "Oylar", 1, 12, 6)
    t = today()
    y, m = t.year, t.month
    yms = []
    for _ in range(n):
        yms.append(f"{y}-{m:02d}")
        m -= 1
        if m < 1:
            m, y = 12, y - 1
    first = await first_data_day()
    res = [await month_index(x) for x in reversed(yms) if month_bounds(x)[1] >= first]
    cur = res[-1] if res else None
    prev = res[-2] if len(res) > 1 else None
    return {"months": res, "current": cur, "prev": prev, "weights": INDEX_W,
            "change": (cur["family"]["score"] - prev["family"]["score"]) if cur and prev and cur["family"]["score"] is not None and prev["family"]["score"] is not None else None}


# ---------------------------- Yil kalendari (issiqlik xaritasi) ----------------------------
HEAT_METRICS = {"all": "Umumiy", "quran": "Qur’on", "tasks": "Vazifalar", "qazo": "Qazo", "book": "Kitob"}


def _lvl(v, need):
    if not v:
        return 0
    if not need:
        return 3
    r = v / need
    return 1 if r < .5 else 2 if r < 1 else 3 if r < 1.5 else 4


@api
async def f_heatmap(request, body):
    uid = request["uid"]
    person = _person(uid, request.query.get("user"))
    metric = request.query.get("metric") if request.query.get("metric") in HEAT_METRICS else "all"
    return await heat_data(uid, person, metric, _pint(request.query.get("year"), "Yil", 2000, 2100, today().year))


# ---------------------------- Kitob: xulosa, baho, iqtiboslar ----------------------------
@api
async def f_book_notes(request, body):
    uid = request["uid"]
    b = await db.fetchrow("SELECT * FROM books WHERE id=?", int(request.query.get("id") or 0))
    if not b:
        raise FamError("Kitob topilmadi.", 404)
    qs = await db.fetch("SELECT id, text, page, created_at FROM book_quotes WHERE book_id=? ORDER BY id", b["id"])
    return {"id": b["id"], "title": b["title"], "author": b["author"] or "", "rating": b["rating"], "summary": b["summary"] or "",
            "quotes": [{"id": q["id"], "text": q["text"], "page": q["page"]} for q in qs], "can_edit": can_edit_person(uid, b["user_id"])}


@api
async def f_book_notes_save(request, body):
    """{id, rating?, summary?} | {id, quote, page?} | {quote_id, delete}"""
    uid = request["uid"]
    if body.get("quote_id"):
        q = await db.fetchrow("SELECT q.id, b.user_id FROM book_quotes q JOIN books b ON b.id = q.book_id WHERE q.id=?", int(body["quote_id"]))
        if not q or not can_edit_person(uid, q["user_id"]):
            raise FamError("Iqtibos topilmadi.", 404)
        await db.execute("DELETE FROM book_quotes WHERE id=?", q["id"])
        return {"ok": True}
    b = await db.fetchrow("SELECT * FROM books WHERE id=?", int(body.get("id") or 0))
    if not b:
        raise FamError("Kitob topilmadi.", 404)
    if not can_edit_person(uid, b["user_id"]):
        raise FamError("Faqat o‘z kitobingizga yozasiz.", 403)
    if body.get("quote") is not None:
        txt = str(body.get("quote") or "").strip()[:1000]
        if len(txt) < 3:
            raise FamError("Iqtibosni yozing.")
        await db.execute("INSERT INTO book_quotes(book_id, text, page, created_at) VALUES(?, ?, ?, ?)", b["id"], txt,
                         _pint(body.get("page"), "Bet", 1, 20000, None), now().strftime("%Y-%m-%d %H:%M"))
        return {"ok": True}
    rating = _pint(body.get("rating"), "Baho", 0, 5, b["rating"])
    summary = str(body.get("summary") if "summary" in body else (b["summary"] or "")).strip()[:3000]
    await db.execute("UPDATE books SET rating=?, summary=? WHERE id=?", rating or None, summary or None, b["id"])
    return {"ok": True}


# ---------------------------- Zaxira nusxa (Excel) ----------------------------
def _xlsx(sheets: list) -> bytes:
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    wb.remove(wb.active)
    hdr = PatternFill("solid", fgColor="1F2A2E")
    for name, cols, rows in sheets:
        ws = wb.create_sheet(name[:31])
        ws.append(cols)
        for c in ws[1]:
            c.font = Font(name="Arial", bold=True, color="FFFFFF")
            c.fill = hdr
            c.alignment = Alignment(vertical="center")
        for r in rows:
            ws.append(list(r))
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.font = Font(name="Arial")
        for i, cname in enumerate(cols, 1):
            w = max([len(str(cname))] + [len(str(r[i - 1] if r[i - 1] is not None else "")) for r in rows[:300]])
            ws.column_dimensions[get_column_letter(i)].width = min(48, max(9, w + 2))
        ws.freeze_panes = "A2"
    bio = BytesIO()
    wb.save(bio)
    return bio.getvalue()


async def build_backup(viewer, rng=None) -> bytes:
    nm = lambda u: member_name(u) if u else "Ikkalasi"
    vis = lambda r: not r.get("private") or r.get("created_by") == viewer
    see = lambda u: can_view(viewer, u)          # a'zo o'zinikini, er-xotin bir-birinikini, Menejer hammanikini
    rel = is_relative(viewer)                    # qarindosh-a'zo: oilaviy bo'limlar (byudjet, sanalar, kontaktlar…) kirmaydi
    tasks = [dict(r) for r in await db.fetch("SELECT * FROM tasks ORDER BY id")]
    tasks = [r for r in tasks if visible(r, viewer)]
    tids = {r["id"] for r in tasks}
    sheets = [
        ("Vazifalar", ["ID", "Vazifa", "Kimniki", "Boshlanishi", "Tugashi", "Vaqti", "Takror", "Izoh"],
         [(r["id"], r["title"], nm(r["owner_id"]), r["start_date"], r["end_date"], r["time"], repeat_label(r) or "bir marta", r["note"]) for r in tasks]),
        ("Bajarilganlar", ["Vazifa ID", "Kun", "Kim belgiladi", "Vaqt"],
         [(r["task_id"], r["day"], nm(r["by_id"]), r["at"]) for r in await db.fetch("SELECT * FROM done ORDER BY day") if r["task_id"] in tids]),
        ("Ruhiyat", ["Kim", "Kun", "Qur’on (bet)", "Qazo (ta)"],
         [(nm(r["user_id"]), r["day"], r["quran"], r["qazo"]) for r in await db.fetch("SELECT * FROM spirit_log ORDER BY day") if see(r["user_id"])]),
        ("Qur’on betlari", ["Kim", "Kun", "Dan", "Gacha", "Bet"],
         [(nm(r["user_id"]), r["day"], r["p_from"], r["p_to"], r["pages"]) for r in await db.fetch("SELECT * FROM quran_log ORDER BY id") if see(r["user_id"])]),
        ("Qazo daftari", ["Kim", "Qazo kuni", "Namoz", "Belgilangan kun"],
         [(nm(r["user_id"]), r["day"], QAZO_KEYS.get(r["prayer"], r["prayer"]), r["marked_on"]) for r in await db.fetch("SELECT * FROM qazo_mark ORDER BY user_id, day") if see(r["user_id"])]),
        ("Ro‘za", ["Kim", "Kun", "Turi", "Holati"],
         [(nm(r["user_id"]), r["day"], FAST_KINDS.get(r["kind"], r["kind"]), "tutildi" if r["status"] == "kept" else "qoldirildi") for r in await db.fetch("SELECT * FROM fasts ORDER BY day") if see(r["user_id"])]),
        ("Hifz", ["Kim", "Sura", "Holati", "Oyat", "Boshlangan", "Yodlangan", "Keyingi takror"],
         [(nm(r["user_id"]), f"{r['surah']}. {SURAHS[r['surah'] - 1][0]}", "yodlandi" if r["status"] == "done" else "yodlanmoqda", r["ayahs"], r["started"],
           r["done_on"], r["next_rev"]) for r in await db.fetch("SELECT * FROM hifz ORDER BY user_id, surah") if see(r["user_id"])]),
        ("Kitoblar", ["Kim", "Kitob", "Muallif", "Bet", "Holati", "Boshlangan", "Tugatilgan", "Baho", "Xulosa"],
         [(nm(r["user_id"]), r["title"], r["author"], r["pages"], r["status"], r["started"], r["finished"], r["rating"], r["summary"])
          for r in await db.fetch("SELECT * FROM books ORDER BY user_id, id") if see(r["user_id"])]),
        ("Iqtiboslar", ["Kitob", "Bet", "Iqtibos"],
         [(r["title"], r["page"], r["text"]) for r in await db.fetch("SELECT b.title, b.user_id, q.page, q.text FROM book_quotes q JOIN books b ON b.id = q.book_id ORDER BY q.id")
          if see(r["user_id"])]),
        ("Kutubxona", ["Ro‘yxat", "Kitob", "Muallif", "Bet", "Joyi", "Kiritdi"],
         [(LIB_LISTS.get(r["list"], r["list"]), r["title"], r["author"], r["pages"], r["place"], nm(r["created_by"])) for r in await db.fetch("SELECT * FROM library ORDER BY list, pos")]),
        ("Sotib olinadigan kitoblar", ["Kitob", "Muallif", "Narx", "Muhimligi", "Kim uchun", "Qayerdan", "Holati", "Sotib olindi", "To‘landi"],
         [(r["title"], r["author"], r["price"], BUY_PRIO.get(r["prio"], ""), nm(r["for_id"]) if r["for_id"] else "Oila", r["shop"],
           "sotib olindi" if r["status"] == "bought" else "kerak", (r["bought_at"] or "")[:10], r["paid"]) for r in await db.fetch("SELECT * FROM book_buy ORDER BY status DESC, prio, id")]),
        ("Xarajatlar", ["Kun", "Summa", "Nima", "Soha", "Turi", "To‘lov", "Kim"],
         [(r["day"], r["amount"], r["title"], EXP_AREAS.get(r["area"] or "boshqa", ("", "Boshqa"))[1], EXP_CATS.get(r["category"]), EXP_METHODS.get(r["method"]), nm(r["user_id"]))
          for r in [dict(x) for x in await db.fetch("SELECT * FROM expenses ORDER BY day")] if vis(r) and not rel]),
        ("Maqsadlar", ["Maqsad", "Davr", "Boshlanishi", "Reja", "Bajarildi", "Birlik", "Kimniki"],
         [(r["title"], r["period"], r["period_start"], r["target"], r["progress"], r["unit"], nm(r["owner_id"])) for r in await db.fetch("SELECT * FROM goals ORDER BY period_start")]),
        ("Muhim sanalar", ["Nomi", "Turi", "Sana", "Yili", "Har necha kunda", "Oxirgi ziyorat"],
         [(r["title"], DATE_KINDS.get(r["kind"], ("", ""))[1], f"{r['day']:02d}.{r['month']:02d}" if r["month"] else "", r["year"], r["every_days"], r["last_done"])
          for r in await db.fetch("SELECT * FROM fdates ORDER BY id") if date_visible(r, viewer)]),
        ("Kontaktlar", ["Ism", "Soha", "Mutaxassisligi", "Telefon", "Telefon 2", "Telegram", "Manzil", "Narx", "Baho", "Izoh", "Kiritdi"],
         [(r["name"], (CSOHA.get(r["soha"]) or CSOHA["boshqa"])["name"], r["spec"], r["phone"], r["phone2"], ("@" + r["tg"]) if r["tg"] else "", r["place"],
           r["price"], r["rating"], r["note"], nm(r["created_by"])) for r in await db.fetch("SELECT * FROM contacts ORDER BY soha, name") if _cvis(r, viewer)]),
        ("Namozlar", ["Kim", "Kun", "Namoz", "Holati"],
         [(nm(r["user_id"]), r["day"], PNAME.get(r["prayer"], r["prayer"]), "o‘qildi" if r["status"] == "ok" else "qazo bo‘ldi")
          for r in await db.fetch("SELECT * FROM prayer_log ORDER BY day, user_id") if see(r["user_id"])]),
        ("Qazo o‘qilgan", ["Kim", "Kun", "Namoz", "Soni"],
         [(nm(r["user_id"]), r["day"], PNAME.get(r["prayer"], r["prayer"]), r["cnt"]) for r in await db.fetch("SELECT * FROM qazo_done ORDER BY day") if see(r["user_id"])]),
        ("Ish (shaxsiy)", ["Ish", "Loyiha", "Muhimlik", "Muddat", "Holati", "Bajarildi"],
         [(r["title"], r["project"], WORK_QUADS.get(r["quad"] or 2), r["due"], WORK_STATUS.get(r["status"]), r["done_at"])
          for r in await db.fetch("SELECT * FROM work_tasks WHERE user_id=? ORDER BY id", viewer)]),
        ("Retseptlar", ["Taom", "Toifa", "Tayyorgarlik (daq)", "Pishirish (daq)", "Porsiya", "Masalliqlar", "Bosqichlar", "Manba", "Izoh"],
         [(r["title"], RCATS.get(r["cat"], ("", r["cat"]))[1], r["prep"], r["cook"], r["serv"],
           "; ".join(f"{x['n']} {x['q'] or ''} {x['u'] or ''}".strip() for x in _rjson(r["ingredients"], [])), " | ".join(_rjson(r["steps"], [])), r["source"], r["note"])
          for r in await db.fetch("SELECT * FROM recipes ORDER BY pos, id")]),
        ("Odatlar", ["Odat", "Kim", "Kun/hafta", "Soni"],
         [((_habits.get(r["habit_id"]) or {}).get("title", r["habit_id"]), nm(r["user_id"]), r["pkey"], r["cnt"]) for r in await db.fetch("SELECT * FROM habit_log ORDER BY pkey") if see(r["user_id"])]),
    ]
    if rel:
        keep = {"Vazifalar", "Bajarilganlar", "Ruhiyat", "Qur’on betlari", "Qazo daftari", "Ro‘za", "Hifz", "Kitoblar", "Iqtiboslar",
                "Namozlar", "Qazo o‘qilgan", "Ish (shaxsiy)", "Odatlar"} | ({"Kutubxona"} if viewer in _ROSTER_LIB else set())
        sheets = [x for x in sheets if x[0] in keep]
    if rng:      # 📅 haftalik / oylik zaxira: kunlik yozuvlar (namoz, Qur'on, xarajat…) faqat shu davrdan; ro'yxatlar to'liq qoladi
        out = []
        for name, cols, rows in sheets:
            dc = next((i for i, c in enumerate(cols) if c in ("Kun", "Belgilangan kun", "Kun/hafta")), None)
            if dc is not None:
                rows = [r for r in rows if not re.match(r"\d{4}-\d\d-\d\d", str(r[dc] or "")) or rng[0] <= str(r[dc])[:10] <= rng[1]]
            out.append((name, cols, rows))
        sheets = out
    return await asyncio.to_thread(_xlsx, sheets)


async def send_backup(bot: Bot, uid: int, caption: str, rng=None, fname=None):
    from aiogram.types import BufferedInputFile
    data = await build_backup(uid, rng)
    await bot.send_document(uid, BufferedInputFile(data, filename=fname or f"oilaviy-reja-{d_iso(today())}.xlsx"), caption=caption)


async def send_period_backups(bot: Bot, uid: int, dd: date):
    """Kunlik zaxiradan keyin: yakshanba — haftalik, oyning oxirgi kuni — oylik (faqat shu davr yozuvlari)."""
    if dd.weekday() == 6 and f"bw:{uid}:{d_iso(dd)}" not in _sent:
        await _mark(f"bw:{uid}:{d_iso(dd)}")
        a = dd - timedelta(days=6)
        await send_backup(bot, uid, f"📅 Haftalik zaxira nusxa — {a.day}-{MONTHS[a.month]} – {dd.day}-{MONTHS[dd.month]} {dd.year}",
                          (d_iso(a), d_iso(dd)), f"oilaviy-reja-hafta-{d_iso(a)}_{d_iso(dd)}.xlsx")
    if (dd + timedelta(days=1)).day == 1 and f"bm:{uid}:{dd:%Y-%m}" not in _sent:
        await _mark(f"bm:{uid}:{dd:%Y-%m}")
        await send_backup(bot, uid, f"🗓 Oylik zaxira nusxa — {MONTHS_T[dd.month]} {dd.year}",
                          (d_iso(dd.replace(day=1)), d_iso(dd)), f"oilaviy-reja-oy-{dd:%Y-%m}.xlsx")


# ---------------------------- 🎧 Mutolaa havolasi → audio kitob ----------------------------
# A'zo Mutolaa'da kitobni «Ulashish» qilib havolasini botga yuboradi: bot ochiq sahifadan nomi, muallifi va davomiyligini oladi,
# «Eshityapman / Eshitib bo'ldim / Keyin» tugmalari bilan javonga audio kitob qo'shadi (umumiy javon — maktab botida ham chiqadi).
# Keyin shu xabarga javob qilib daqiqa yozilsa (95 yoki 1:35) — qaysi daqiqaga yetgani yoziladi.
MUT_RX = re.compile(r"https?://(?:www\.)?mutolaa\.(?:com|uz)/(?:[a-z]{2}/)?book/([A-Za-z0-9\-_%.]+)", re.I)
_mut_pending: dict = {}         # token -> {uid, title, author, mins, url}


async def mut_fetch(slug: str) -> dict:
    import aiohttp
    url = f"https://mutolaa.com/uz/book/{slug}"
    async with aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=20)) as s:
        async with s.get(url, headers={"User-Agent": "Mozilla/5.0 (oila-boti)"}) as r:
            if r.status != 200:
                raise FamError("Mutolaa sahifasi ochilmadi.")
            page = await r.text()
    title = author = None
    for m in re.finditer(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S):
        try:
            d = json.loads(m.group(1))
        except ValueError:
            continue
        for g in d.get("@graph", [d]):
            if "Book" in str(g.get("@type")):
                title = g.get("name") or title
                a = g.get("author")
                a = a[0] if isinstance(a, list) and a else a
                author = (a.get("name") if isinstance(a, dict) else a) or author
    if not title:
        m = re.search(r'<meta property="og:title" content="([^"]+)"', page)
        title = html.unescape(m.group(1)).split(" — ")[0].split(" | ")[0] if m else None
    mins = None
    i = page.find("Davomiyligi")
    if i >= 0:
        m = re.search(r">\s*(\d{1,3}):(\d{2})(?::(\d{2}))?\s*<", page[i:i + 4000])
        if m:
            h_, m_, s_ = (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)) if m.group(3) else (0, int(m.group(1)), int(m.group(2)))
            mins = max(1, h_ * 60 + m_ + (1 if s_ >= 30 else 0))
    if not title:
        raise FamError("Sahifadan kitob nomini olib bo‘lmadi.")
    return {"title": cur_alpha(html.unescape(title)).strip()[:150], "author": cur_alpha(html.unescape(author or "")).strip()[:100] or None,
            "mins": mins, "url": url}


def _hm(mins) -> str:
    mins = int(mins or 0)
    return f"{mins // 60} soat {mins % 60} daqiqa" if mins >= 60 else f"{mins} daqiqa"


# ---------------------------- 📚 Kitob qidirish (Mutolaa) va ♻️ zaxirani tiklash — pastki menyu tugmalari ----------------------------
# Bot oddiy matnni Mutolaa'dan QIDIRMAYDI: avval «📚 Kitob qidirish» bosiladi, keyingi bitta xabar — kitob nomi yoki muallif.
# Zaxira fayli ham faqat «♻️ Zaxirani tiklash» bosilgandan keyin qabul qilinadi (tasodifan yuborilgan fayl tegilmaydi).
BTN_BOOK, BTN_RST = "📚 Kitob qidirish", "♻️ Zaxirani tiklash"
_menu_wait: dict = {}          # uid -> (kind, ts)
_mq_res: dict = {}             # tok -> {uid, items, q}
_MUT_IDX = {"t": 0.0, "books": [], "authors": []}
_MUT_UA = {"User-Agent": "Mozilla/5.0 (oila-boti)"}


def menu_waiting(uid, kind) -> bool:
    w = _menu_wait.get(uid)
    return bool(w) and w[0] == kind and time.time() - w[1] < 900


def menu_wait_clear(uid):
    _menu_wait.pop(uid, None)


def menu_kb(uid):
    row = [KeyboardButton(text=BTN_BOOK)] + ([KeyboardButton(text=BTN_RST)] if uid in fbk_recipients() else [])
    return ReplyKeyboardMarkup(keyboard=[row], resize_keyboard=True, is_persistent=True)


# ♻️ Bir martalik (2026-11-29): baza ~19-noyabrda yangidan boshlangan, kurs va lug'at jarayoni hech qaysi zaxirada yo'q.
# Menejer aytgan joygacha o'tilgan deb belgilanadi va o'sha darslar uchun odatdagi qoida bo'yicha tangalar beriladi
# (testlar — xatosiz deb, writing/speaking — «topshirildi»; ref lar o'yindagi bilan bir xil — takror berilmaydi).
PROG_RESTORE = {"er": {"kurs": 4, "lugat": 3}, "xotin": {"kurs": 6, "lugat": 7}}     # shu kun / unitga kelgan (undan oldingilari o'tilgan)


# ♻️ Bir martalik: 1-noyabr Excel zaxirasida bo'lib, keyingi zaxiralarda (va hozirgi bazada) yo'q 10 yozuv —
# xotinning 2 kitobi va 8 ta «Silai rahm / ziyorat» sanasi. Bor bo'lsa — qo'shilmaydi.
XL_1101_BOOKS = [("Saodatga eltuvchi ilm", "Abu Homid G‘azzoliy", 352, "reading", "2026-10-31"), ("Ulug‘lar shunday yashashgan", "Ahmad Muhammad Tursun", None, "want", None)]
XL_1101_VISITS = [("Ayam", 1, "2026-11-01"), ("Abamlar", 1, "2026-11-01"), ("Nozima opamlar", 7, "2026-10-31"), ("Sarvinoz opamlar", 7, "2026-10-31"),
                  ("Nafisa opamlar", 7, "2026-10-31"), ("Onamlar", 7, "2026-10-31"), ("Zulfiya achamlar", 7, "2026-10-31"), ("Bobo-buvimlar", 7, "2026-10-31")]


async def xl_restore_1101():
    await asyncio.sleep(55)
    flag = "xl_restore_1101"
    try:
        if await kv_get(flag):
            return
        rel = {r: u for u, r in _ROSTER_REL.items()}
        wife, mgr = rel.get("xotin"), (MANAGER_IDS or [None])[0]
        at, nb, nv = now().strftime("%Y-%m-%d %H:%M"), 0, 0
        if wife:
            for t, a, pages, st, started in XL_1101_BOOKS:
                if await book_dupes(wife, t, a):
                    continue
                await db.execute("INSERT INTO books(user_id, title, author, pages, current, start_page, status, started, created_at) VALUES(?, ?, ?, ?, 0, 0, ?, ?, ?)",
                                 wife, t, a, pages, st, started, at)
                nb += 1
        have = {_fbk_nm(r["title"]) for r in await db.fetch("SELECT title FROM fdates")}
        for t, every, last in XL_1101_VISITS:
            if _fbk_nm(t) in have:
                continue
            await db.execute("INSERT INTO fdates(title, kind, month, day, year, every_days, last_done, remind_before, created_by, created_at) VALUES(?, 'visit', NULL, NULL, NULL, ?, ?, NULL, ?, ?)",
                             t, every, last, mgr, at)
            nv += 1
        await kv_set(flag, json.dumps({"books": nb, "visits": nv}))
        log.warning("♻️ 1-noyabr Excel'dan tiklandi: %s kitob, %s ziyorat", nb, nv)
    except Exception:
        log.exception("1-noyabr yozuvlarini tiklab bo'lmadi")


async def prog_restore_1129():
    await asyncio.sleep(50)
    flag = "prog_restore_1129"
    try:
        if await kv_get(flag):
            return
        if not _kurs:
            kurs_load()
        if not _lg:
            lg_load()
        key, at, rep = "ielts7", now().isoformat(timespec="seconds"), {}
        c = _kurs.get(key)
        for uid, rel in list(_ROSTER_REL.items()):
            goal = PROG_RESTORE.get(rel)
            if not goal:
                continue
            got = []
            if c and await kurs_enr(uid, key):
                for n in range(1, goal["kurs"]):
                    L = c["days"].get(n)
                    if not L:
                        continue
                    for b in L["blocks"]:
                        if b["kind"] in QUIZ_KINDS:
                            tot = len(b.get("qs") or [])
                            await db.execute("INSERT INTO kurs_prog(user_id, course, day, block, score, total, data, at) VALUES(?, ?, ?, ?, ?, ?, ?, ?) "
                                             "ON CONFLICT(user_id, course, day, block) DO NOTHING", uid, key, n, b["id"], tot, tot, '{"restored": 1}', at)
                            if tot:
                                await coin(uid, key, "quiz", f"q:{n}:{b['id']}", tot * 2, f"✅ {tot} ta to‘g‘ri javob (tiklandi)", got)
                                await coin(uid, key, "quiz", f"qp1:{n}:{b['id']}", 5, "💯 Xatosiz (tiklandi)", got)
                            if b["kind"] in ("vocab", "review"):
                                due = d_iso(today() + timedelta(days=SRS_STEPS[0]))
                                for w in b.get("words") or []:
                                    await db.execute("INSERT INTO kurs_words(user_id, course, w, uz, ex, box, due) VALUES(?, ?, ?, ?, ?, 0, ?) ON CONFLICT(user_id, course, w) DO NOTHING",
                                                     uid, key, str(w["w"])[:80], str(w.get("uz") or "")[:200], str(w.get("ex") or "")[:300], due)
                        elif b["kind"] != "mock":
                            await db.execute("INSERT INTO kurs_prog(user_id, course, day, block, score, total, data, at) VALUES(?, ?, ?, ?, NULL, NULL, ?, ?) "
                                             "ON CONFLICT(user_id, course, day, block) DO NOTHING", uid, key, n, b["id"], '{"restored": 1}', at)
                            await coin(uid, key, "write", f"w:{n}:{b['id']}", 5, ("✍️ Topshirildi" if b["kind"] == "writing" else "🗣 Gapirildi") + " (tiklandi)", got)
                    await coin(uid, key, "day", f"day:{n}", 15, f"🎉 {n}-kun to‘liq bajarildi (tiklandi)", got)
            bk = _lg.get(1)                                    # 4000 Essential English Words, 1-kitob (A1–A2)
            if bk:
                for u in range(1, goal["lugat"]):
                    x = bk["units"].get(u)
                    if not x:
                        continue
                    lbl = f"{lg_name(1)}, {u}-unit"
                    exs = ["learn"] + LG_VOC_EX + (["story"] if x.get("story") else [])
                    for ex in exs:
                        tot = 20 if ex in ("learn", "match") else 10
                        await db.execute("INSERT INTO lugat_prog(user_id, b, u, ex, best, total, tries, at) VALUES(?, 1, ?, ?, ?, ?, 1, ?) ON CONFLICT(user_id, b, u, ex) DO NOTHING",
                                         uid, u, ex, tot, tot, at)
                        amt = 2 if ex == "learn" else LG_COIN.get(ex, 3)
                        await coin(uid, LG_KEY, "lugat", f"lg:1:{u}:{ex}", amt, f"{'📖 Yangi so‘zlar' if ex == 'learn' else LG_EX.get(ex, ex)}: {lbl} (tiklandi)", got)
                    await lg_srs_add(uid, 1, u, [w["w"] for w in x.get("words") or []])
                    if u % 5 == 0:
                        await db.execute("INSERT INTO lugat_prog(user_id, b, u, ex, best, total, tries, at) VALUES(?, 1, ?, 'exam', 20, 20, 1, ?) ON CONFLICT(user_id, b, u, ex) DO NOTHING", uid, u, at)
                        await coin(uid, LG_KEY, "lugat", f"lg:1:exam:{u}", LG_COIN["exam"], f"🏆 Bosqich imtihoni: {lg_name(1)}, {u - 4}–{u}-unitlar (tiklandi)", got)
            rep[str(uid)] = sum(x["amount"] for x in got)
        await kv_set(flag, json.dumps(rep))
        log.warning("♻️ Kurs va lug'at jarayoni tiklandi, tangalar: %s", rep)
    except Exception:
        log.exception("Kurs jarayonini tiklab bo'lmadi")


# 🗄 Zaxira kanali (maktab boti kanalga ikkala botning zaxirasini tashlaydi): oila bazasi BO'SH ishga tushsa —
# pin qilingan .zip dagi oila.json.gz dan id'lari bilan aynan tiklanadi (oila boti ham kanalda admin bo'lishi kerak).
async def fam_empty() -> bool:
    for t_ in ("tasks", "books", "prayer_log", "done", "expenses"):
        r = await db.fetchrow(f"SELECT COUNT(*) AS n FROM {t_}")
        if r and r["n"]:
            return False
    return True


async def fam_autorestore(bot):
    try:
        import sys as _sys
        sm = _sys.modules.get("bot") or _sys.modules.get("__main__")
        chat = int(os.getenv("ZAXIRA_KANAL", "0") or 0) if os.getenv("ZAXIRA_KANAL", "").lstrip("-").isdigit() else 0
        if not chat and sm and hasattr(sm, "ZX_CHAT_DEFAULT"):
            chat = sm.ZX_CHAT_DEFAULT
        if not chat:
            v = await kv_get("zaxira_kanal")
            chat = int(v) if v and str(v).lstrip("-").isdigit() else 0
        if not chat or not await fam_empty():
            return
        import zipfile, gzip
        from io import BytesIO
        ch = await bot.get_chat(chat)
        pm = ch.pinned_message
        if not pm or not pm.document or not str(pm.document.file_name or "").endswith(".zip"):
            log.warning("🗄 Oila bazasi bo'sh, lekin kanalda zaxira topilmadi")
            return
        buf = await bot.download(pm.document)
        with zipfile.ZipFile(BytesIO(buf.read())) as z:
            if "oila.json.gz" not in z.namelist():
                return
            data = json.loads(gzip.decompress(z.read("oila.json.gz")).decode("utf-8"))
        n = 0
        tabs = data.get("tables") or {}
        for t_ in reversed([x for x in FBK_TABLES if x in tabs]):
            await db.execute(f"DELETE FROM {t_}")
        for t_ in [x for x in FBK_TABLES if x in tabs]:
            cols_now = set(await _fbk_cols(t_))
            for row in tabs[t_]:
                cols = [c for c in row if c in cols_now]
                await db.execute(f"INSERT INTO {t_}({', '.join(cols)}) VALUES({', '.join('?' * len(cols))}) ON CONFLICT DO NOTHING", *[row[c] for c in cols])
                n += 1
        if db.pg:
            for t_ in FBK_SERIAL:
                if t_ in tabs:
                    await db.execute(f"SELECT setval(pg_get_serial_sequence('{t_}', 'id'), COALESCE((SELECT MAX(id) FROM {t_}), 1))")
        _KV.clear()
        _KV_OK[0] = False
        log.warning("🗄 Oila bazasi kanal zaxirasidan tiklandi: %s yozuv", n)
        for uid in (MANAGER_IDS or COUPLE_IDS):
            try:
                await bot.send_message(uid, f"🗄 <b>Oila bazasi bo‘sh edi — zaxiradan avtomatik tiklandi</b>\n📦 {esc(str(data.get('created') or '')[:16].replace('T', ' '))} · {n} ta yozuv")
            except Exception:
                pass
    except Exception:
        log.exception("🗄 Oila bazasini avtomatik tiklab bo'lmadi")


async def menu_announce(bot):
    """Bir marta: a'zolarga pastki menyu tugmalari (📚 Kitob qidirish, ♻️ Zaxirani tiklash) yuboriladi."""
    await asyncio.sleep(60)
    for uid in ALL_IDS:
        try:
            if uid not in FAMILY_IDS and uid not in fbk_recipients():
                continue
            if await kv_get(f"menu_kb:{uid}"):
                continue
            await bot.send_message(uid, "🆕 Pastda yangi tugmalar:\n📚 <b>Kitob qidirish</b> — bosing va kitob nomi yoki muallifni yozing: "
                                   "bot Mutolaa'dan topib javonga qo‘shadi (havolasi bilan)"
                                   + ("\n♻️ <b>Zaxirani tiklash</b> — bosgandan keyin zaxira faylini yuboring" if uid in fbk_recipients() else ""),
                                   reply_markup=menu_kb(uid), disable_notification=True)
            await kv_set(f"menu_kb:{uid}", "1", quiet=True)
        except Exception as e:
            log.info("Menyu tugmalari %s ga yetmadi: %s", uid, e)


def _mkey(s) -> str:
    s = str(s or "").lower()
    for a, b in (("ş", "sh"), ("ç", "ch"), ("ğ", "g"), ("ö", "o"), ("ı", "i"), ("ʻ", ""), ("ʼ", ""), ("’", ""), ("‘", ""), ("'", ""), ("`", "")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]", "", s)


async def mut_index() -> dict:
    """Mutolaa'dagi barcha kitob va muallif sahifalari (sitemap) — kuniga bir marta yangilanadi."""
    if _MUT_IDX["books"] and time.time() - _MUT_IDX["t"] < 86400:
        return _MUT_IDX
    import aiohttp
    async with aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=40)) as s:
        async def get(u):
            async with s.get(u, headers=_MUT_UA) as r:
                return await r.text() if r.status == 200 else ""
        sm, tx = await asyncio.gather(get("https://mutolaa.com/sitemap.xml"), get("https://mutolaa.com/taxonomy-sitemap.xml"))
    books = sorted(set(re.findall(r"<loc>https://mutolaa\.com/uz/book/([^<]+)</loc>", sm)))
    if books:
        _MUT_IDX.update(t=time.time(), books=books, authors=sorted(set(re.findall(r"<loc>https://mutolaa\.com/uz/authors/([^<]+)</loc>", tx))))
    return _MUT_IDX


async def mut_author_books(slug: str) -> list:
    import aiohttp
    async with aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=20)) as s:
        async with s.get(f"https://mutolaa.com/uz/authors/{slug}", headers=_MUT_UA) as r:
            page = await r.text() if r.status == 200 else ""
    out, seen = [], set()
    for m in re.finditer(r'<a class="group flex flex-col[^"]*" href="/uz/book/([^"]+)">(.*?)</a>', page, re.S):
        if m.group(1) in seen:
            continue
        seen.add(m.group(1))
        alt = re.search(r'alt="(?:Muqova: )?([^"]*)"', m.group(2))
        tx = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(2))).strip()
        title = html.unescape(alt.group(1)) if alt else tx
        author = html.unescape(tx[len(title):].strip()) if tx.startswith(title) else ""
        out.append({"slug": m.group(1), "title": cur_alpha(title)[:150], "author": cur_alpha(author)[:100] or None, "mins": None})
    return out


async def mut_search(q: str) -> dict:
    """Kitob nomi yoki muallif → Mutolaa'dagi mos kitoblar. Muallif topilsa — uning kitoblari."""
    k = _mkey(q)
    if len(k) < 3:
        return {"kind": "book", "items": []}
    idx = await mut_index()
    toks = [t for t in (_mkey(w) for w in q.split()) if len(t) >= 3]
    au = [a for a in idx["authors"] if _mkey(a) == k] or [a for a in idx["authors"] if len(toks) >= 2 and all(t in _mkey(a) for t in toks)]
    if au:
        items = await mut_author_books(au[0])
        if items:
            return {"kind": "author", "items": items[:12]}
    sc = []
    for s in idx["books"]:
        ks = _mkey(s)
        ks2 = re.sub(r"\d+$", "", ks)
        v = 100 if k in (ks, ks2) else 80 if ks.startswith(k) else 60 if k in ks else 40 if toks and all(t in ks for t in toks) else 0
        if v:
            sc.append((v, -len(ks), s))
    sc.sort(reverse=True)
    top = [s for *_x, s in sc[:6]]
    res = await asyncio.gather(*[mut_fetch(s) for s in top], return_exceptions=True)
    return {"kind": "book", "items": [dict(r, slug=s) for s, r in zip(top, res) if isinstance(r, dict)]}


_mut_qc: dict = {}                # so'rov -> (vaqt, natija): ilovadagi qidiruv (1 soat)


async def mut_find(q: str = "", slug: str = "") -> dict:
    """Ilovadagi «🎧 Mutolaa'dan topish»: q — qidiruv; slug — bitta kitobning to'liq ma'lumoti (daqiqasi, havolasi)."""
    q, slug = " ".join(str(q or "").split())[:80], str(slug or "").strip()
    try:
        if slug:
            if not re.fullmatch(r"[A-Za-z0-9\-_%.]{1,120}", slug) or ".." in slug:
                raise FamError("Kitob topilmadi.")
            return {"item": dict(await mut_fetch(slug), slug=slug)}
        if len(q) < 3:
            raise FamError("Kitob nomi yoki muallifni yozing (kamida 3 harf).")
        k, t = q.lower(), time.time()
        if k in _mut_qc and t - _mut_qc[k][0] < 3600:
            return _mut_qc[k][1]
        r = await mut_search(q)
        if len(_mut_qc) > 200:
            _mut_qc.clear()
        _mut_qc[k] = (t, r)
        return r
    except FamError:
        raise
    except Exception:
        log.exception("Mutolaa qidiruvi (ilova)")
        raise FamError("Mutolaa hozir javob bermayapti — birozdan keyin urinib ko‘ring.")


async def f_mutolaa(request, body):
    return await mut_find(request.query.get("q") or "", request.query.get("slug") or "")


def mut_url_ok(v):
    v = str(v or "").strip()
    return v if len(v) < 300 and MUT_RX.fullmatch(v) else None


def mq_kb(tok: str, items: list, q: str):
    rows = [[InlineKeyboardButton(text=(f"{i + 1}. {x['title']}" + (f" — {x['author']}" if x.get("author") else ""))[:60]
                                  + (f" · 🎧 {_hm(x['mins'])}" if x.get("mins") else ""), callback_data=f"mq:{tok}:{i}")] for i, x in enumerate(items)]
    rows.append([InlineKeyboardButton(text=f"➕ Oddiy kitob: «{q[:30]}»", callback_data=f"mq:{tok}:p"), InlineKeyboardButton(text="✖️", callback_data=f"mq:{tok}:x")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(F.chat.type == ChatType.PRIVATE, Command("menyu"), F.func(lambda m: bool(m.from_user) and m.from_user.id in ALL_IDS))
async def menu_cmd(message: Message):
    await message.answer("Pastdagi tugmalar:\n📚 <b>Kitob qidirish</b> — Mutolaa'dan topib javonga qo‘shadi"
                         + ("\n♻️ <b>Zaxirani tiklash</b> — oila-zaxira faylini qabul qiladi" if message.from_user.id in fbk_recipients() else "")
                         + ("\n\n📲 Telefon ekraniga vidjet (Android): /vidjet" if message.from_user.id in FAMILY_IDS else ""),
                         reply_markup=menu_kb(message.from_user.id))


@router.message(F.chat.type == ChatType.PRIVATE, F.text == BTN_BOOK, F.func(lambda m: bool(m.from_user) and m.from_user.id in FAMILY_IDS))
async def mq_start(message: Message):
    _menu_wait[message.from_user.id] = ("book", time.time())
    await message.answer("📚 Kitob nomi yoki muallifni yozing.\nMasalan: <i>O‘tkan kunlar</i> yoki <i>Abdulla Qahhor</i>", reply_markup=menu_kb(message.from_user.id))


@router.message(F.chat.type == ChatType.PRIVATE, F.text == BTN_RST, F.func(lambda m: bool(m.from_user) and m.from_user.id in fbk_recipients()))
async def rst_start(message: Message):
    _menu_wait[message.from_user.id] = ("rst", time.time())
    await message.answer("♻️ Endi <b>oila-zaxira-….json.gz</b> faylini shu yerga yuboring (15 daqiqa ichida).\n"
                         "Avval tekshiruv ko‘rsatiladi — «✅ Qo‘shish» bosilgandagina qo‘shiladi, hozirgi ma’lumotlar o‘chirilmaydi.",
                         reply_markup=menu_kb(message.from_user.id))


@router.message(F.chat.type == ChatType.PRIVATE, F.text, F.func(lambda m: bool(m.from_user) and menu_waiting(m.from_user.id, "book")
                                                              and not (m.text or "").startswith("/") and m.text not in (BTN_BOOK, BTN_RST)))
async def mq_query(message: Message):
    uid, q = message.from_user.id, " ".join(message.text.split())[:80]
    menu_wait_clear(uid)
    wait = await message.answer("🔎 Mutolaa'dan qidirilmoqda…")
    try:
        r = await mut_search(q)
    except Exception:
        log.exception("Mutolaa qidiruvi")
        r = {"kind": "book", "items": []}
    tok = hashlib.md5(f"{uid}:{q}:{time.time()}".encode()).hexdigest()[:10]
    _mq_res[tok] = {"uid": uid, "items": r["items"], "q": q}
    if not r["items"]:
        await wait.edit_text(f"😕 Mutolaa'da «{esc(q)}» topilmadi. Oddiy kitob qilib qo‘shaymi?", reply_markup=mq_kb(tok, [], q))
        return
    head = "✍️ Muallifning Mutolaa'dagi kitoblari:" if r["kind"] == "author" else "📚 Mutolaa'da topildi:"
    await wait.edit_text(f"{head}\nKeraklisini tanlang 👇", reply_markup=mq_kb(tok, r["items"], q))


@router.callback_query(F.data.startswith("mq:"))
async def mq_pick(call: CallbackQuery):
    _p, tok, i = (call.data.split(":") + ["", ""])[:3]
    p = _mq_res.get(tok)
    await call.answer()
    if not p or p["uid"] != call.from_user.id:
        if not p:
            await call.message.answer("Bu qidiruv eskirdi — «📚 Kitob qidirish»ni qayta bosing.")
        return
    try:
        await call.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    _mq_res.pop(tok, None)
    if i == "x":
        return
    uid = p["uid"]
    if i == "p":
        bid = await db.insert("INSERT INTO books(user_id, title, author, pages, current, start_page, status, created_at) VALUES(?, ?, NULL, NULL, 0, 0, 'want', ?) RETURNING id",
                              uid, p["q"][:150], now().strftime("%Y-%m-%d %H:%M"))
        await audit(uid, "create", "book", bid, p["q"][:150])
        await call.message.answer(f"⏳ «{esc(p['q'])}» — «O‘qimoqchi» ro‘yxatiga qo‘shildi. Muallif va betlarni ilovada yozsa bo‘ladi.", reply_markup=app_kb())
        return
    if not i.isdigit() or int(i) >= len(p["items"]):
        return
    x = p["items"][int(i)]
    try:
        info = x if x.get("url") else await mut_fetch(x["slug"])
    except Exception:
        await call.message.answer("⚠️ Mutolaa sahifasini o‘qib bo‘lmadi — birozdan keyin qayta urinib ko‘ring.")
        return
    await mut_offer(call.message, uid, info)


@router.message(F.chat.type == ChatType.PRIVATE, F.text,
                F.func(lambda m: bool(m.from_user) and m.from_user.id in FAMILY_IDS and bool(MUT_RX.search(m.text or ""))))
async def mut_link(message: Message):
    uid = message.from_user.id
    try:
        info = await mut_fetch(MUT_RX.search(message.text).group(1))
    except FamError as e:
        await message.answer(f"⚠️ {esc(e.args[0] if e.args else 'Xato')}")
        return
    except Exception:
        log.exception("Mutolaa sahifasi")
        await message.answer("⚠️ Mutolaa sahifasini o‘qib bo‘lmadi — birozdan keyin qayta yuboring yoki kitobni ilovada qo‘shing.")
        return
    await mut_offer(message, uid, info)


async def mut_offer(message: Message, uid: int, info: dict):
    """Mutolaa kitobi → javonga qo'shish tugmalari (havola yuborilganda ham, «📚 Kitob qidirish»dan tanlanganda ham)."""
    au = bool(info.get("mins"))
    d_ = await book_dupes(uid, info["title"], info["author"])
    tok = hashlib.md5(f"{uid}:{info['url']}:{time.time()}".encode()).hexdigest()[:10]
    _mut_pending[tok] = {**info, "uid": uid}
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎧 Eshityapman" if au else "📖 O‘qiyapman", callback_data=f"mut:{tok}:r"),
         InlineKeyboardButton(text="✅ Eshitib bo‘ldim" if au else "✅ O‘qib bo‘ldim", callback_data=f"mut:{tok}:d")],
        [InlineKeyboardButton(text="⏳ O‘qimoqchi", callback_data=f"mut:{tok}:w"), InlineKeyboardButton(text="✖️", callback_data=f"mut:{tok}:x")]])
    await message.answer(f"{'🎧' if au else '📖'} <b>{esc(info['title'])}</b>" + (f" — {esc(info['author'])}" if info["author"] else "")
                         + (f"\n⏱ {_hm(info['mins'])} · {BK_MPP_TXT}" if au else "\n📖 Elektron kitob (audio yo‘q)") + f"\n🔗 {info['url']}"
                         + (f"\n\n⚠️ Javoningizda bor: {', '.join('«' + esc(x['title']) + '»' for x in d_[:3])}" if d_ else "")
                         + "\n\nJavonga qanday qo‘shamiz?", reply_markup=kb)


BK_MPP_TXT = f"{AUDIO_MIN_PER_PAGE} daqiqa = 1 bet"


@router.callback_query(F.data.startswith("mut:"))
async def mut_cb(call: CallbackQuery):
    _p, tok, act = (call.data.split(":") + ["", ""])[:3]
    p = _mut_pending.get(tok)
    await call.answer()
    if not p or p["uid"] != call.from_user.id:
        if not p:
            await call.message.answer("Bu havola eskirdi — Mutolaa havolasini qayta yuboring.")
        return
    try:
        await call.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    _mut_pending.pop(tok, None)
    if act == "x":
        return
    uid = p["uid"]
    status = {"r": "reading", "d": "done", "w": "want"}.get(act, "reading")
    bid = await mut_add(uid, p, status)
    msg = {"reading": "🎧 Javonga qo‘shildi — «Hozir o‘qiyapman».\n\nQaysi daqiqaga yetganingizni shu xabarga <b>javob qilib</b> yozing "
                      "(masalan: <code>95</code> yoki <code>1:35</code>) — kunlik kitob me’yoriga qo‘shiladi. Ilovada ham yozsa bo‘ladi.",
           "done": "✅ Javonga qo‘shildi — «O‘qib bo‘lingan» (bugungi betlarga qo‘shilmaydi). Tugatgan kunni ilovada o‘zgartirsa bo‘ladi.",
           "want": "⏳ «O‘qimoqchiman» ro‘yxatiga qo‘shildi."}[status]
    sent = await call.message.answer(msg, reply_markup=app_kb())
    if status == "reading" and p.get("mins"):
        await kv_set(f"mutmsg:{sent.chat.id}:{sent.message_id}", str(bid), quiet=True)


async def mut_add(uid: int, p: dict, status: str) -> int:
    """🎧 Mutolaa'dan audio kitob javonga (maktab boti ham shuni chaqiradi — umumiy javon)."""
    t, mins = d_iso(today()), p["mins"]
    cur = mins if status == "done" else 0
    bid = await db.insert("INSERT INTO books(user_id, title, author, pages, current, start_page, status, started, due, finished, created_at, private, fmt, link) "
                          "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id", uid, p["title"], p["author"], mins, cur or 0, cur or 0, status,
                          t if status == "reading" else None, None, t if status == "done" else None, now().strftime("%Y-%m-%d %H:%M"), None,
                          "audio" if mins else None, p.get("url"))
    if status == "reading":
        await _log_page(bid, 0)
    await audit(uid, "create", "book", bid, p["title"])
    return bid


def _mut_mins(txt: str):
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})(?::(\d{2}))?\s*", txt or "")
    if m:
        return int(m.group(1)) * 60 + int(m.group(2)) if not m.group(3) else int(m.group(1)) * 60 + int(m.group(2))
    m = re.fullmatch(r"\s*(\d{1,5})\s*(?:daq(?:iqa)?)?\s*", txt or "", re.I)
    return int(m.group(1)) if m else None


async def _mut_reply_bid(m: Message):
    r = m.reply_to_message
    if not r or not r.from_user or not r.from_user.is_bot:
        return None
    v = await kv_get(f"mutmsg:{r.chat.id}:{r.message_id}")
    return int(v) if v and str(v).isdigit() else None


@router.message(F.chat.type == ChatType.PRIVATE, F.text, F.reply_to_message,
                F.func(lambda m: bool(m.from_user) and m.from_user.id in FAMILY_IDS and _mut_mins(m.text) is not None))
async def mut_progress(message: Message):
    bid = await _mut_reply_bid(message)
    if not bid:
        return
    b = await db.fetchrow("SELECT * FROM books WHERE id=?", bid)
    if not b or b["user_id"] != message.from_user.id:
        await message.answer("Bu kitob javonda topilmadi.")
        return
    page = _mut_mins(message.text)
    if b["pages"] and page > b["pages"]:
        page = b["pages"]
    done = bool(b["pages"]) and page >= b["pages"]
    await db.execute("UPDATE books SET current=?, status=?, finished=? WHERE id=?", page, "done" if done else b["status"],
                     d_iso(today()) if done else b["finished"], bid)
    await _log_page(bid, page)
    left = (b["pages"] or 0) - page
    await message.answer(f"📗 Tabriklaymiz — «{esc(b['title'])}» eshitib tugatildi!" if done else
                         f"🎧 «{esc(b['title'])}» — {_hm(page)} gacha yozildi" + (f", {_hm(left)} qoldi." if left > 0 else ".")
                         + "\nErtaga ham shu xabarga javob qilib yozavering.")


# ---------------------------- 💾 To'liq zaxira (JSON) va tiklash — Menejerga ----------------------------
# Bazadagi hamma jadval (sxemadan olinadi — yangi jadval qo'shilsa, o'zi tushadi). Menejer faylni botga yuborsa —
# avval tekshiruv (nechta yozuv qo'shiladi), «✅ Qo'shish» dan keyin yo'q yozuvlar qo'shiladi; hozirgilar o'chirilmaydi va o'zgarmaydi.
FBK_TABLES = list(dict.fromkeys(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", SCHEMA)))
FBK_SERIAL = set(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+) \(id \{pk\}", SCHEMA))
FBK_PARENTS = ("shop", "tasks", "books", "habits", "work_tasks", "contacts", "recipes", "expenses")     # avval — ularga bog'langanlar keyin
FBK_FK = {("done", "task_id"): "tasks", ("skips", "task_id"): "tasks", ("book_log", "book_id"): "books",
          ("book_quotes", "book_id"): "books", ("book_session", "book_id"): "books", ("habit_log", "habit_id"): "habits",
          ("expenses", "shop_id"): "shop", ("work_focus", "task_id"): "work_tasks", ("contact_log", "contact_id"): "contacts",
          ("contact_log", "expense_id"): "expenses", ("recipe_log", "recipe_id"): "recipes", ("meal_plan", "recipe_id"): "recipes"}
FBK_FK_OPT = {("expenses", "shop_id"), ("work_focus", "task_id"), ("contact_log", "expense_id")}    # topilmasa — bo'sh qoladi
FBK_NOKEY = {"id", "created_at", "updated_at"}          # takrorni aniqlashda e'tiborga olinmaydi
# ro'yxatlar nomi bo'yicha solishtiriladi: keyin o'zgartirilgan kitob/vazifa eski holati bilan ikkinchi marta qo'shilmasin
FBK_NATKEY = {"books": ("user_id", "title"), "tasks": ("title", "owner_id", "start_date"), "library": ("list", "title"),
              "book_buy": ("title",), "contacts": ("name", "phone"), "recipes": ("title",), "goals": ("title", "owner_id", "period_start"),
              "fdates": ("title", "kind"), "work_tasks": ("user_id", "title"), "habits": ("title",), "shop": ("title", "created_at")}
FBK_NAMES = {"tasks": "Vazifalar", "done": "Bajarilganlar", "books": "Kitoblar", "book_log": "Kitob betlari", "spirit_log": "Ruhiyat",
             "quran_log": "Qur’on betlari", "prayer_log": "Namozlar", "qazo_mark": "Qazo daftari", "qazo_done": "Qazo o‘qilgan", "fasts": "Ro‘za",
             "hifz": "Hifz", "expenses": "Xarajatlar", "goals": "Maqsadlar", "fdates": "Muhim sanalar", "contacts": "Kontaktlar",
             "recipes": "Retseptlar", "library": "Kutubxona", "book_buy": "Sotib olinadigan kitoblar", "habit_log": "Odatlar",
             "work_tasks": "Ish", "kurs_prog": "Kurs natijalari", "kurs_coins": "Tangalar", "kurs_words": "Kurs so‘zlari", "kv": "Sozlamalar",
             "members": "A’zolar", "norms": "Me’yorlar", "book_quotes": "Iqtiboslar", "book_session": "Kitob o‘qish vaqtlari"}
_fbk_pending: dict = {}         # uid -> zaxira (tasdiqlanguncha)


def fbk_recipients() -> list:
    return list(MANAGER_IDS or COUPLE_IDS)


async def fbk_data() -> dict:
    data = {"kind": "oila", "created": now().isoformat(timespec="seconds"), "tables": {}}
    for t_ in FBK_TABLES:
        try:
            data["tables"][t_] = await db.fetch(f"SELECT * FROM {t_}")
        except Exception:
            log.exception("Zaxira: %s jadvalini o'qib bo'lmadi", t_)
    return data


async def fbk_send(bot: Bot, uids, label: str = None) -> int:
    import gzip
    from aiogram.types import BufferedInputFile
    data = await fbk_data()
    blob = await asyncio.to_thread(lambda: gzip.compress(json.dumps(data, ensure_ascii=False, default=str).encode()))
    sent = 0
    for uid in uids:
        try:
            await bot.send_document(uid, BufferedInputFile(blob, filename=f"oila-zaxira-{d_iso(today())}.json.gz"),
                                    caption=(label or "💾 To‘liq zaxira (JSON)") + " — oila botining hamma ma’lumoti. Faylni saqlab qo‘ying, "
                                            "hech kimga bermang. Kerak bo‘lsa shu faylni botga yuborsangiz, yo‘qolgan yozuvlar qayta qo‘shiladi.")
            sent += 1
        except Exception:
            log.exception("JSON zaxira %s ga yuborilmadi", uid)
    return sent


async def _fbk_cols(t_) -> list:
    if db.pg:
        rows = await db.fetch("SELECT column_name FROM information_schema.columns WHERE table_name=?", t_)
        return [r["column_name"] for r in rows]
    return [r["name"] for r in await db.fetch(f"PRAGMA table_info({t_})")]


def _fbk_pk(t_) -> list:
    m = re.search(rf"CREATE TABLE IF NOT EXISTS {t_} \((.*?)\);", SCHEMA, re.S)
    body = m.group(1) if m else ""
    p = re.search(r"PRIMARY KEY \(([^)]*)\)", body)
    if p:
        return [c.strip() for c in p.group(1).split(",")]
    p = re.search(r"(\w+) \w+ PRIMARY KEY", body)
    return [p.group(1)] if p else []


def _fbk_norm(v):
    return None if v is None else str(v)


async def fbk_merge(data: dict, dry: bool = False) -> dict:
    """Eski zaxiradagi, hozirgi bazada yo'q yozuvlarni qo'shadi (dry=True — faqat sanaydi). {jadval: qo'shilgan soni}."""
    tabs = data.get("tables") or {}
    idmap = {t_: {} for t_ in FBK_SERIAL}
    fake = [0]
    added = {}
    order = [t_ for t_ in FBK_PARENTS if t_ in tabs] + [t_ for t_ in tabs if t_ not in FBK_PARENTS]
    for t_ in order:
        rows = tabs.get(t_) or []
        if t_ not in FBK_TABLES or not rows:
            continue
        cur_cols = set(await _fbk_cols(t_))
        cols = [c for c in rows[0].keys() if c in cur_cols]
        if not cols:
            continue
        existing = await db.fetch(f"SELECT * FROM {t_}")
        serial = t_ in FBK_SERIAL and "id" in cols
        kcols = (list(FBK_NATKEY.get(t_) or ()) or [c for c in cols if c not in FBK_NOKEY]) if serial else             (_fbk_pk(t_) or [c for c in cols if c not in FBK_NOKEY])
        kcols = [c for c in kcols if c in cols]
        seen = {}
        for e in existing:
            seen.setdefault(tuple(_fbk_norm(e.get(c)) for c in kcols), []).append(e.get("id"))
        n = 0
        for r in rows:
            r = {c: r.get(c) for c in cols}
            skip = False
            for c in cols:
                ref = FBK_FK.get((t_, c))
                if ref and r[c] is not None:
                    nv = idmap.get(ref, {}).get(r[c])
                    if nv is None and not any(x.get("id") == r[c] for x in tabs.get(ref) or []):
                        if (t_, c) in FBK_FK_OPT:
                            r[c] = None
                        else:
                            skip = True
                    else:
                        r[c] = nv if nv is not None else r[c]
            if skip:
                continue
            if t_ == "audit":
                r["restored"] = r.get("restored") or "eski zaxiradan"     # eski id lar bilan «Tiklash» tugmasi ishlamasin
            key = tuple(_fbk_norm(r.get(c)) for c in kcols)
            if seen.get(key):
                if serial:       # bazadagi bitta yozuv — zaxiradagi bitta yozuvga mos (ikkita bir xil yozuv bo'lsa — ikkalasi ham qo'shiladi)
                    idmap[t_][r["id"]] = seen[key].pop(0)
                continue
            if dry:
                fake[0] -= 1
                nid = fake[0]
            elif serial:
                ic = [c for c in cols if c != "id"]
                nid = await db.insert(f"INSERT INTO {t_}({', '.join(ic)}) VALUES({', '.join('?' for _ in ic)}) RETURNING id",
                                      *[r[c] for c in ic])
            else:
                await db.execute(f"INSERT INTO {t_}({', '.join(cols)}) VALUES({', '.join('?' for _ in cols)}) ON CONFLICT DO NOTHING",
                                 *[r[c] for c in cols])
                nid = None
            if serial:
                idmap[t_][r["id"]] = nid
            else:
                seen[key] = [nid]
            n += 1
        if n:
            added[t_] = n
    return added


FBK_UCOLS = {"user_id", "owner_id", "by_id", "created_by", "for_id", "marked_by", "bought_by", "added_by", "set_by"}


def _fbk_nm(s) -> str:
    s = str(s or "").lower()
    for a, b in (("ş", "sh"), ("ç", "ch"), ("ğ", "g‘"), ("ö", "o‘"), ("’", "‘"), ("'", "‘"), ("`", "‘"), ("ʻ", "‘"), ("ʼ", "‘")):
        s = s.replace(a, b)
    return " ".join(s.split())


def fbk_names(data: dict):
    """Excel'dan tayyorlangan zaxira: a'zolar id o'rniga ism bilan («names»: {"-1001": "Kamronbek"}) — hozirgi a'zolarga ism bo'yicha bog'lanadi."""
    names = data.get("names") or {}
    if not names:
        return
    cur = {u: _fbk_nm(member_name(u)) for u in ALL_IDS}
    mp, miss = {}, []
    for ph, nm in names.items():
        n = _fbk_nm(nm)
        hit = [u for u, c in cur.items() if c == n] or [u for u, c in cur.items() if c and n and c.split()[0] == n.split()[0]]
        if len(hit) == 1:
            mp[int(ph)] = hit[0]
        else:
            miss.append(nm)
    if miss:
        raise ValueError("bu a’zolar topilmadi: " + ", ".join(miss) + ". Hozirgi a’zolar: " + ", ".join(member_name(u) for u in ALL_IDS)
                         + ". Ilovada a’zo ismini zaxiradagidek qilib, faylni qayta yuboring.")
    for rows in data["tables"].values():
        for r in rows:
            for c in FBK_UCOLS & r.keys():
                if isinstance(r[c], int) and r[c] in mp:
                    r[c] = mp[r[c]]
    data["names"] = {}


def _fbk_summary(res: dict) -> str:
    if not res:
        return "Qo‘shiladigan yangi yozuv yo‘q — hammasi bazada bor."
    top = sorted(res.items(), key=lambda x: -x[1])
    return "\n".join(f"• {FBK_NAMES.get(t_, t_)}: <b>{n}</b>" for t_, n in top[:25]) + \
        (f"\n• boshqa {len(top) - 25} ta jadval: {sum(n for _, n in top[25:])}" if len(top) > 25 else "") + \
        f"\n\nJami: <b>{sum(res.values())}</b> ta yozuv."


def _fbk_file(m) -> bool:
    return bool(m.from_user) and m.from_user.id in fbk_recipients() and bool(re.match(r"oila-zaxira[^/]*\.json(\.gz)?$", (m.document.file_name or "").lower()))


@router.message(F.document, F.chat.type == ChatType.PRIVATE, F.func(lambda m: _fbk_file(m) and not menu_waiting(m.from_user.id, "rst")))
async def fbk_doc_hint(message: Message):
    await message.answer("♻️ Zaxirani tiklash uchun avval pastdagi <b>«♻️ Zaxirani tiklash»</b> tugmasini bosing, keyin faylni yuboring.",
                         reply_markup=menu_kb(message.from_user.id))


@router.message(F.document, F.chat.type == ChatType.PRIVATE, F.func(_fbk_file))
async def fbk_doc(message: Message, bot: Bot):
    menu_wait_clear(message.from_user.id)
    import gzip
    from io import BytesIO
    uid = message.from_user.id
    try:
        bio = BytesIO()
        await bot.download(message.document, destination=bio)
        raw = bio.getvalue()
        if raw[:2] == b"\x1f\x8b":
            raw = await asyncio.to_thread(gzip.decompress, raw)
        data = json.loads(raw.decode("utf-8"))
        if data.get("kind") != "oila" or not isinstance(data.get("tables"), dict):
            raise ValueError("bu oila botining zaxirasi emas")
        fbk_names(data)
        res = await fbk_merge(data, dry=True)
    except Exception as e:
        log.exception("Oila zaxirasini o'qib bo'lmadi")
        await message.answer(f"⚠️ Faylni o‘qib bo‘lmadi: {esc(str(e))[:200]}")
        return
    _fbk_pending[uid] = data
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✅ Qo‘shish", callback_data="fbk:ok"),
                                                InlineKeyboardButton(text="✖️ Bekor", callback_data="fbk:no")]]) if res else None
    await message.answer(f"💾 <b>Zaxira tekshirildi</b> ({esc(str(data.get('created') or '')[:16].replace('T', ' '))})\n\n"
                         f"Hozirgi bazada yo‘q, qo‘shiladigan yozuvlar:\n{_fbk_summary(res)}\n\n"
                         + ("Hozirgi ma’lumotlar o‘chirilmaydi va o‘zgarmaydi. Qayta yuborilsa — takrorlanmaydi." if res else ""), reply_markup=kb)


@router.callback_query(F.data.startswith("fbk:"))
async def fbk_cb(call: CallbackQuery):
    uid = call.from_user.id
    data = _fbk_pending.pop(uid, None) if uid in fbk_recipients() else None
    await call.answer()
    try:
        await call.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    if call.data != "fbk:ok" or not data:
        if call.data == "fbk:ok":
            await call.message.answer("Fayl topilmadi — zaxirani qaytadan yuboring.")
        return
    await call.message.answer("⏳ Qo‘shilmoqda…")
    try:
        res = await fbk_merge(data)
        if res.get("spirit_log"):
            await migrate_qazo_rak(rows_only=True)
        _KV.clear(); _KV_OK[0] = False
        await load_cache()
        log.warning("♻️ Oila zaxirasi qo'shildi (%s): %s", uid, res)
        await call.message.answer("✅ <b>Zaxira qo‘shildi</b>\n\n" + _fbk_summary(res))
    except Exception as e:
        log.exception("Oila zaxirasini qo'shib bo'lmadi")
        await call.message.answer(f"⚠️ Qo‘shishda xato: {esc(str(e))[:200]}. Qo‘shilgan qismi saqlandi — faylni qayta yuborsangiz, qolgani qo‘shiladi.")


@api
async def f_backup(request, body):
    uid = request["uid"]
    bot = request.app.get("fam_bot")
    if not bot:
        raise FamError("Bot ulanmagan.", 503)
    await send_backup(bot, uid, f"🗄 Oilaviy reja — zaxira nusxa, {uz_day(today())} {today().year}")
    if uid in fbk_recipients():
        await fbk_send(bot, [uid])
    return {"ok": True}


# ---------------------------- Bildirishnomalar (Menejer yoqadi) ----------------------------
NOTIFY_KEYS = ("islamic", "dates", "budget", "backup", "prayer", "hadith", "work", "yearly", "worktime", "hikmat", "story", "duel", "rwreq", "cgift")


async def notify_cfg() -> dict:
    try:
        c = json.loads(await kv_get("notify") or "{}")
    except ValueError:
        c = {}
    return {k: bool(c.get(k, k in ("backup", "worktime", "work"))) for k in NOTIFY_KEYS}     # 💼 ish eslatmalari ham sukut bo'yicha yoqiq


async def extra_morning_lines(uid, d: date) -> list:
    cfg = await notify_cfg()
    out = []
    if cfg.get("hadith") and uid in FAMILY_IDS:
        y = d - timedelta(days=1)
        dm = await done_map(y, y)
        ms = [t for t in tasks_on(y, uid) if (t["id"], d_iso(y)) not in dm]
        if ms:
            out.append(f"💪 Kecha {len(ms)} ta vazifa qoldi ({', '.join(esc(t['title']) for t in ms[:3])}{'…' if len(ms) > 3 else ''}) — bugun yangi imkoniyat.\n"
                       + quote("task", f"m:{uid}:{d_iso(d)}"))
    ml_ = await meal_line(d)
    if ml_:
        out.append(ml_)
    if cfg.get("hikmat"):
        h = await hikmat_of(d)
        out.append(f"🌿 <b>Kunning hikmati</b>\n{esc(h['text']).replace(' / ', chr(10))}\n<i>— {esc(h['src'])}{', ' + h['page'] if h['page'] else ''}</i>")
    if cfg["islamic"]:
        ev = islamic_event(d)
        if ev:
            out.append(f"{ev[0]} Bugun — {ev[1]} ({hijri_str(d)})")
        elif d.weekday() == 4:
            out.append("🕌 Bugun juma — juma muborak!")
    if cfg["dates"]:
        for r in await db.fetch("SELECT * FROM fdates"):
            if not date_visible(r, uid):
                continue
            x = date_out(r, uid, d)
            if x["in"] == 0:
                out.append(f"{x['icon']} Bugun: {esc(x['title'])}" + (f" ({x['years']} yil)" if x.get("years") else ""))
            elif 0 < x["in"] <= x["before"]:
                out.append(f"{x['icon']} {x['in']} kundan keyin: {esc(x['title'])}")
            elif r["kind"] == "visit" and x["in"] < 0:
                out.append(f"🤝 {esc(x['title'])} — vaqti {-x['in']} kun o‘tdi")
    return out


async def extra_evening_lines(uid, d: date) -> list:
    cfg = await notify_cfg()
    if not cfg["islamic"]:
        return []
    ev = islamic_event(d + timedelta(days=1))
    return [f"{ev[0]} Ertaga — {ev[1]}"] if ev else []


async def budget_alerts(bot, uid_spender, cat: str):
    if not bot or cat not in BUDGET_CATS or not (await notify_cfg())["budget"]:
        return
    st = await budget_status()
    for per, lab in (("week", "bu hafta"), ("month", "bu oy")):
        x = st[per].get(cat)
        if not x or x["pct"] < 80:
            continue
        lvl = 100 if x["pct"] >= 100 else 80
        k = f"b:{per}:{cat}:{lvl}:{st['week_label'] if per == 'week' else st['month_label']}"
        if k in _sent:
            continue
        await _mark(k)
        txt = (f"⚠️ <b>Byudjet</b>: {lab} «{EXP_CATS[cat]}»ga {x['pct']}% sarflandi — {nf_(x['spent'])} / {nf_(x['limit'])} so‘m."
               + (" Limitdan oshdi." if lvl == 100 else f" Qoldi: {nf_(x['left'])} so‘m."))
        for u in ALL_IDS:
            await _notify(bot, u, txt, app_kb(go="money"))


def nf_(n) -> str:
    return f"{int(n):,}".replace(",", " ")


@api
async def f_notify(request, body):
    uid = request["uid"]
    if request.method == "POST":
        if not can_manage(uid):
            raise FamError("Bildirishnomalarni Menejer yoqadi.", 403)
        cur = await notify_cfg()
        cur.update({k: bool(body.get(k)) for k in NOTIFY_KEYS if k in body})
        await kv_set("notify", json.dumps(cur))
        return {"ok": True, **cur}
    return {**await notify_cfg(), "can_manage": can_manage(uid)}


# ============================ 7-versiya ============================
# ---------------------------- Kitoblardan eslatmalar (foydalanuvchi yuklagan kitoblardan, so'zma-so'z, bet bilan) ----------------------------
SRC = {"OL": "Imom G‘azzoliy, «Ihyou ulumid-din. O‘limni eslash kitobi»", "OS": "Imom G‘azzoliy, «Ihyou ulumid-din. O‘limdan so‘ng»",
       "QO": "Imom G‘azzoliy, «Qiyomat va Oxirat»", "EF": "G‘azzoliy, «Ey, farzand»", "MQ": "Imom G‘azzoliy, «Mukoshafat-ul qulub»",
       "BO": "Shayx Muhammad Sodiq Muhammad Yusuf, «Baxtiyor oila»", "TA": "Fariduddin Attor, «Tazkirat ul-avliyo»",
       "AO": "Jeyms Klir, «Atom odatlar»", "ST": "Brayan Treysi, «Samaradorlikning 21 yo‘li»", "IF": "Jeyms Allen, «Insonning fikrlashi»",
       "KO": "Stiven Kovi, «Muvaffaqiyatli insonlarning 7 ko‘nikmasi»", "KQ": "Kaykovus, «Qobusnoma»", "TT": "«Temur tuzuklari»",
       "VB": "Jorj Kleyson, «Vavilonlik eng boy odam»", "M1": "Jaloliddin Rumiy, «Masnaviyi ma’naviy», 1-kitob",
       "M3": "Jaloliddin Rumiy, «Masnaviyi ma’naviy», 3-kitob", "MB": "Oiz al-Qarniy, «Mahzun bo‘lma»"}
QUOTES = {
    "namoz": [
        ("«Ogoh bo‘ling! Bu kun amal kuni, unda hisob yo‘q. Yana ogoh bo‘linglarki, hisob kuni yaqin, u kunda amal qilish yo‘q!»", "OL", 6),
        ("«Hisob berishingizdan oldin nafsingizni hisob-kitob qiling. Taroziga qo‘yilishidan avval amallaringizni torting» (Umar roziyallohu anhu)", "OS", 14),
        ("Payg‘ambarimiz sollallohu alayhi vasallamning so‘nggi vasiyatlari: «Namoz, namoz!»", "MQ", 287),
        ("«Sening kafaning qog‘ozing, tupuging siyohingdir, barmoqlaring esa qalamingdir»", "QO", 11),
        ("«O‘g‘lim! O‘limning qachon kelishini bilmaysan. Bas, to‘satdan senga yo‘liqishidan oldin o‘limga hozir tur» (Luqmoni Hakim)", "OL", 17),
        ("«Ey inson! Birorta ibodatni kichkina deb bilma.»", "OS", 21),
        ("«Nafsini tergaydigan va o‘limdan keyingi ishlarni o‘ylab amal qiladigan kishi asl ziyrakdir» (hadis)", "OL", 1),
    ],
    "qazo": [
        ("«Insonlar uyqudadirlar, o‘lgach uyg‘onadilar» (hadis)", "QO", 18),
        ("«Hayotning qadrini faqat o‘liklar biladi. Ne’matning qadrini azob chekkan kishi biladi.»", "QO", 22),
        ("«Ogoh bo‘ling! Bu kun amal kuni, unda hisob yo‘q. Yana ogoh bo‘linglarki, hisob kuni yaqin, u kunda amal qilish yo‘q!»", "OL", 6),
        ("«Qiyomat kuni banda to to‘rt narsa xususida so‘ralmaguncha ulug‘ va qudratli Zot oldidan ketmaydi: yo‘qotgan umri; amal qilgan ilmi; "
         "ozib to‘zdirgan jasadi; qaerdan topib, qaerga sarflagan moli.» (Mujohid)", "OS", 12),
    ],
    "quran": [
        ("Xizr alayhissalom Abu Bakr Varroqqa: «bir soat Qur’on o‘qishing men bilan ming yil suhbatdan yaxshiroq»", "TA", 412),
        ("«Bilginki, Allohning Kalomini tilidagina takrorlaydigan qori Qur’on samarasidan mahrumdir.»", "OS", 7),
        ("«Alloh huzurida eng sevimli ibodat bilib va davomli qilingan ibodatdir».", "EF", 28),
    ],
    "parents": [
        ("«Farzand uchun ikki dunyo saodati, ota-onaning ikki labi orasidadir.»", "EF", 31),
        ("«Farzand kichik paytida ota-ona unga qo‘l-qanot bo‘ldilar. Yemadilar, yedirdilar. Kiymadilar, kiydirdilar.»", "EF", 30),
        ("«Ota-onangga dunyoda osiy bo‘lding. Oxiratda esa ikrom qilding. Ularning qo‘lidan yetaklab jannatga olib bor!»", "QO", 42),
        ("«Qilganiga yarasha qaytargan silai rahm qiluvchi emas. Ammo silai rahm qiluvchi qarindoshlari aloqani kesganda bog‘lovchidir.» (hadis)", "BO", 405),
    ],
    "time": [
        ("«Vaqt bandaga Allohning juda qimmatli ikromidir, bo‘lar-bo‘lmasga isrof etmaslik lozim.»", "EF", 35),
        ("«Beshta narsadan oldin beshta narsani g‘animat bil: qarilikdan oldin yoshlikni, xastalikdan oldin sog‘likni, qashshoqlikdan oldin boylikni, "
         "mashg‘ulliqdan oldin farog‘atni, o‘limdan oldin hayotni» (hadis)", "OL", 13),
        ("«Insonlarning aksari ikki ne’mat — sog‘lik va bo‘sh vaqtning qadriga yetmaydi» (hadis)", "OL", 14),
        ("«O‘tgan kunlar o‘tmishda yashaganlarniki. Ertangi kunlar ham bizniki emas. Kun bugungi kundir.»", "EF", 52),
        ("«Shu tarzda bir ishga o‘n ish ulanib ketaveradi, dunyo tashvishi tugamaydi.»", "OL", 11),
    ],
    "deeds": [
        ("«Alloh huzurida eng sevimli ibodat bilib va davomli qilingan ibodatdir».", "EF", 28),
        ("«Dunyoda qilgan go‘zal amallari eng yaxshi ko‘rgan do‘sti suratida kelib, ko‘nglini ko‘taradi va yaxshi xabarlardan so‘zlaydi.»", "QO", 12),
        ("«Hisob berishingizdan oldin nafsingizni hisob-kitob qiling. Taroziga qo‘yilishidan avval amallaringizni torting» (Umar roziyallohu anhu)", "OS", 14),
        ("«Ey inson! Birorta ibodatni kichkina deb bilma.»", "OS", 21),
    ],
}


MOTIV = {   # dunyoviy kitoblardan — vazifa, intizom, odat (so'zma-so'z, bet bilan)
    "task": [
        ("«Agar tirik qurbaqani pakkos tushirishga bel bog‘lagan bo‘lsangiz, o‘tirib, unga uzoq termilib turishdan naf yo‘q.»", "ST", 8),
        ("«G‘ayrat bilan bajarilgan o‘rtacha reja umuman bajarilmagan zo‘r rejadan ancha foydaliroq.»", "ST", 14),
        ("«Hamma narsaga vaqt yetmaydi, lekin eng muhim narsalar uchun doim yetarli vaqt bor.»", "ST", 25),
        ("«Katta qurbaqani tanovul qilish uchun ham uni maydalab olish zarur.»", "ST", 48),
        ("«...ishni boshlash, keyin uni to‘xtatib qo‘yish, yana qayta boshlab, so‘ng tashlab qo‘yish shu ishga ketadigan vaqtni besh martagacha uzaytirib yuborishi mumkin ekan.»", "ST", 85),
        ("O‘z-o‘zini tarbiyalash — «Amalga oshirishingiz zarur bo‘lgan vazifani qilishga, xohlaysizmi-yo‘qmi, o‘zingizni undashdir» (Elbert Habbard)", "ST", 86),
        ("«Siz maqsadlaringiz darajasiga ko‘tarilmaysiz, balki tizimingiz darajasiga tushasiz.»", "AO", 15),
        ("«Har bir harakatingiz qanday inson bo‘lishingizga berilgan ovozdir.»", "AO", 22),
        ("«Ko‘pchilik o‘zida motivatsiya kam deb hisoblaydi. Aslida esa ularga aniqlik yetishmaydi.»", "AO", 39),
        ("«Vaqt yaxshi odatlar sabab do‘stingizga, yomon odatlar sabab dushmaningizga aylanadi.»", "AO", 10),
        ("«Hech kim uning holatini o‘zgartira olmaydi, o‘zidan boshqa.»", "IF", "PDF 14-bet"),
        ("«Harakat — fikrning yetilgan g‘unchasi, quvonch yoki qayg‘u esa — harakatning mevasidir.»", "IF", "PDF 4-bet"),
        ("«Ferma – tabiiy tizim. Nayrangni tan olmaydi – mehnat qilsangiz, natijaga erishasiz. Hamisha ekkaningizni o‘rasiz; boshqacha bo‘lishi mumkin emas.»", "KO", 15),
    ],
    "streak": [
        ("«Bir marta odatni o‘tkazib yuborish bu kutilmagan hodisa, ikki marta o‘tkazib yuborish esa bu yangi odatning boshlanishidir.»", "AO", 104),
        ("«Shubhalarni va qo‘rquvni yenggan odam muvaffaqiyatsizlikni ham yengadi.»", "IF", "PDF 13-bet"),
        ("«Kim ekaningizni o‘zgartirishning eng samarali usuli nima qilayotganingizni o‘zgartirishdir.»", "AO", 22),
        ("«Agar bir vaqtda ikki qurbaqani pakkos tushirishga to‘g‘ri kelib qolsa, birinchi bo‘lib eng xunugidan boshlang.»", "ST", 7),
    ],
    "keep": [
        ("«Xavotirlanmang, sa’y-harakatlaringiz zoe ketmayapti, ular jamlanib bormoqda. Barcha o‘zgarishlar nol daraja haroratdan o‘tganingizdan so‘ng boshlanadi.»", "AO", 11),
        ("«Odatlar bu o‘z ustida ishlash jarayonida ortib boruvchi foizlardir.»", "AO", 8),
        ("«Muvaffaqiyat yo‘lidagi eng katta to‘siq muvaffaqiyatsizlik emas, balki zerikishdir.»", "AO", 121),
        ("«Rag‘bat odatni boshlab olish uchun, shaxsiyat esa uni davom ettirish uchun zarur.»", "AO", 99),
        ("«Faqatgina sabr va qat’iyat ko‘rsata olgan insongagina ilm qasrining eshiklari ochiladi.»", "IF", "PDF 5-bet"),
        ("«Fikr urug‘ini eksangiz, harakat yetishtirasiz; harakat urug‘ini ekib, ko‘nikma hosilini olasiz; ko‘nikma urug‘idan fe’l-atvor unib chiqadi; fe’l-atvorni ekkanda esa, butun taqdiringiz yaraladi.»", "KO", 46),
        ("«Alloh huzurida eng sevimli ibodat bilib va davomli qilingan ibodatdir».", "EF", 28),
    ],
}


def quote(cat: str, salt: str = "") -> str:
    pool = MOTIV["task"] + QUOTES["time"] if cat == "task" else MOTIV.get(cat) or QUOTES[cat]
    i = int(hashlib.md5(f"{cat}:{salt}".encode()).hexdigest(), 16) % len(pool)
    t, s, p = pool[i]
    return f"{esc(t)}\n<i>— {esc(SRC[s])}, {p if isinstance(p, str) else f'{p}-bet'}</i>"


# ---------------------------- Namoz vaqtlari (hisob-kitob; Hanafiy asr) ----------------------------
import math
CITIES = {"toshkent": ("Toshkent", 41.2995, 69.2401), "samarqand": ("Samarqand", 39.6542, 66.9597), "buxoro": ("Buxoro", 39.7681, 64.4556),
          "andijon": ("Andijon", 40.7821, 72.3442), "namangan": ("Namangan", 40.9983, 71.6726), "fargona": ("Farg‘ona", 40.3864, 71.7864),
          "qarshi": ("Qarshi", 38.8606, 65.7891), "termiz": ("Termiz", 37.2242, 67.2783), "jizzax": ("Jizzax", 40.1158, 67.8422),
          "guliston": ("Guliston", 40.4897, 68.7842), "navoiy": ("Navoiy", 40.1039, 65.3739), "urganch": ("Urganch", 41.5506, 60.6317),
          "nukus": ("Nukus", 42.4531, 59.6103)}
PRAYERS_D = (("bomdod", "Bomdod", 2), ("peshin", "Peshin", 4), ("asr", "Asr", 4), ("shom", "Shom", 3), ("xufton", "Xufton", 4), ("vitr", "Vitr", 3))
RAK = {k: r for k, _n, r in PRAYERS_D}
PNAME = {k: n for k, n, _r in PRAYERS_D}
_pcfg = {"city": "toshkent"}


def _sun(d: date):
    jd = d.toordinal() + 1721424.5 + 0.5
    D = jd - 2451545.0
    g = math.radians((357.529 + 0.98560028 * D) % 360)
    q = (280.459 + 0.98564736 * D) % 360
    L = math.radians((q + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g)) % 360)
    e = math.radians(23.439 - 0.00000036 * D)
    ra = math.degrees(math.atan2(math.cos(e) * math.sin(L), math.cos(L))) / 15 % 24
    decl = math.asin(math.sin(e) * math.sin(L))
    eqt = q / 15 - ra
    eqt = (eqt + 12) % 24 - 12
    return decl, eqt


def prayer_times(d: date, city: str = None) -> dict:
    _nm, lat, lon = CITIES.get(city or _pcfg["city"], CITIES["toshkent"])
    decl, eqt = _sun(d)
    la = math.radians(lat)
    noon = 12 + 5 - lon / 15 - eqt

    def T(angle_deg):
        a = math.radians(angle_deg)
        v = (-math.sin(a) - math.sin(decl) * math.sin(la)) / (math.cos(decl) * math.cos(la))
        return math.degrees(math.acos(max(-1, min(1, v)))) / 15

    asr_alt = math.atan(1 / (2 + math.tan(abs(la - decl))))
    v = (math.sin(asr_alt) - math.sin(decl) * math.sin(la)) / (math.cos(decl) * math.cos(la))
    asr = noon + math.degrees(math.acos(max(-1, min(1, v)))) / 15
    hm = lambda h: f"{int(h) % 24:02d}:{int(round((h - int(h)) * 60)) % 60:02d}" if round((h - int(h)) * 60) < 60 else f"{(int(h) + 1) % 24:02d}:00"
    return {"bomdod": hm(noon - T(15)), "quyosh": hm(noon - T(0.833)), "peshin": hm(noon + 2 / 60), "asr": hm(asr),
            "shom": hm(noon + T(0.833) + 2 / 60), "xufton": hm(noon + T(15))}


def prayer_windows(d: date) -> dict:
    """Har namozning boshlanishi va tugashi (savol — kirishi bilan, eslatma — tugashidan 30 daqiqa oldin)."""
    t = prayer_times(d)
    return {"bomdod": (t["bomdod"], t["quyosh"]), "peshin": (t["peshin"], t["asr"]), "asr": (t["asr"], t["shom"]),
            "shom": (t["shom"], t["xufton"]), "xufton": (t["xufton"], "23:59"), "vitr": (t["xufton"], "23:59")}


async def pr_start(uid) -> str:
    v = await kv_get(f"pr_start:{uid}")
    if not v:
        v = d_iso(today())
        await kv_set(f"pr_start:{uid}", v)
    return v


async def prayer_day(person, d: date) -> dict:
    rows = {r["prayer"]: r["status"] for r in await db.fetch("SELECT prayer, status FROM prayer_log WHERE user_id=? AND day=?", person, d_iso(d))}
    return rows


async def process_missed(person, upto: date):
    """O'tgan kunlarda belgilanmagan namozlar — qazoga (uzrli kunlar bundan mustasno)."""
    start = d_parse(await pr_start(person))
    last = await kv_get(f"pr_done:{person}")
    d = max(start, d_parse(last) + timedelta(days=1)) if last else start
    while d < upto:
        if not is_excused(person, d):
            have = await prayer_day(person, d)
            for k, _n, _r in PRAYERS_D:
                if k not in have:
                    await db.execute("INSERT INTO prayer_log(user_id, day, prayer, status, at) VALUES(?, ?, ?, 'missed', ?) ON CONFLICT DO NOTHING",
                                     person, d_iso(d), k, now().strftime("%Y-%m-%d %H:%M"))
        await kv_set(f"pr_done:{person}", d_iso(d))
        d += timedelta(days=1)


async def qazo_rows(person) -> dict:
    """Har namoz bo'yicha qazo: dastlabki qarz (hisoblagich yoki qo'lda), qoldirilganlar, o'qilganlar, qolgani va rakatlari."""
    n = await norms_of(person)
    base = {k: 0 for k, _n, _r in PRAYERS_D}
    raw = await kv_get(f"qazo_calc:{person}")
    if raw:
        try:
            p_ = json.loads(raw)
            r = qazo_calc(d_parse(p_["birth"]), int(p_.get("baligh_age") or 15), d_parse(p_["start"]), bool(p_.get("female")),
                          int(p_.get("hayz") or 0), int(p_.get("nifos") or 0), bool(p_.get("vitr", True)), int(p_.get("prayed_pct") or 0))
            for x in r["prayers"]:
                base[{v: k for k, v in PNAME.items()}[x["name"]]] = x["count"]
            if n["qazo_total"] and n["qazo_total"] != r["total"]:          # Menejer keyin qo'lda o'zgartirgan bo'lsa — teng taqsim
                raw = None
        except Exception:
            raw = None
    if not raw and n["qazo_total"]:
        keys = [k for k, _n, _r in PRAYERS_D]
        q, rem = divmod(n["qazo_total"], len(keys))
        base = {k: q + (1 if i < rem else 0) for i, k in enumerate(keys)}
    missed = {r["prayer"]: r["c"] for r in await db.fetch("SELECT prayer, COUNT(*) AS c FROM prayer_log WHERE user_id=? AND status='missed' GROUP BY prayer", person)}
    done_m = {r["prayer"]: r["c"] for r in await db.fetch("SELECT prayer, COUNT(*) AS c FROM qazo_mark WHERE user_id=? GROUP BY prayer", person)}
    done_q = {r["prayer"]: r["c"] for r in await db.fetch("SELECT prayer, COALESCE(SUM(cnt), 0) AS c FROM qazo_done WHERE user_id=? GROUP BY prayer", person)}
    total_done = (await db.fetchrow("SELECT COALESCE(SUM(qazo), 0) AS s FROM spirit_log WHERE user_id=?", person))["s"] or 0
    rows = []
    for k, nm, rk in PRAYERS_D:
        owed = base[k] + missed.get(k, 0)
        dn = done_m.get(k, 0) + done_q.get(k, 0)
        rows.append({"key": k, "name": nm, "rak": rk, "base": base[k], "missed": missed.get(k, 0), "done": dn, "left": max(0, owed - dn),
                     "left_rak": max(0, owed - dn) * rk})
    attributed = sum(r["done"] for r in rows)
    unattr = max(0, total_done - attributed)
    left = sum(r["left"] for r in rows)
    left_rak = sum(r["left_rak"] for r in rows)
    avg = (sum(r["rak"] * (r["base"] + r["missed"]) for r in rows) / max(1, sum(r["base"] + r["missed"] for r in rows))) if left else 0
    return {"rows": rows, "unattributed": unattr, "left": max(0, left - unattr), "left_rak": max(0, round(left_rak - unattr * avg)),
            "approx": bool(unattr), "missed_total": sum(missed.values()), "base_total": sum(base.values())}


@api
async def f_prayers(request, body):
    uid = request["uid"]
    person = _person(uid, request.query.get("user"))
    d = _date(request.query.get("d"))
    st = await prayer_day(person, d)
    w = prayer_windows(d)
    exc = is_excused(person, d)
    see_exc = can_see_exc(uid, person)
    items = [{"key": k, "name": n, "rak": r, "ok": st.get(k) == "ok", "missed": st.get(k) == "missed", "start": w[k][0],
              "end": w[k][1] if k not in ("xufton", "vitr") else None} for k, n, r in PRAYERS_D]
    return {"day": d_iso(d), "items": items, "times": prayer_times(d), "excused": exc and see_exc, "hidden": exc and not see_exc,
            "city": _pcfg["city"], "cities": {k: v[0] for k, v in CITIES.items()}, "start": await pr_start(person),
            "can_edit": can_edit_person(uid, person), "can_manage": can_manage(uid)}


@api
async def f_prayer_save(request, body):
    """{user, day, prayer, ok} — namozni o'qidim / bekor; {city} — Menejer shaharni tanlaydi."""
    uid = request["uid"]
    if body.get("city"):
        if not can_manage(uid):
            raise FamError("Shaharni Menejer tanlaydi.", 403)
        if body["city"] not in CITIES:
            raise FamError("Shaharni tanlang.")
        _pcfg["city"] = body["city"]
        await kv_set("pray_city", body["city"])
        return {"ok": True}
    return await _prayer_mark(uid, _person(uid, body.get("user")), body)


async def _prayer_mark(uid, person, body):
    if not can_edit_person(uid, person):
        raise FamError("Faqat o‘zingiznikini belgilaysiz.", 403)
    d = _date(body.get("day"))
    if d > today():
        raise FamError("Kelajakdagi namozni belgilab bo‘lmaydi.")
    if d < today() - timedelta(days=7) and not can_manage(uid):      # Menejer — istalgan o'tgan kunni
        raise FamError("Faqat oxirgi 7 kunni tuzatish mumkin.")
    pr = body.get("prayer")
    if pr not in RAK:
        raise FamError("Namozni tanlang.")
    if body.get("ok", True):
        await db.execute("INSERT INTO prayer_log(user_id, day, prayer, status, at) VALUES(?, ?, ?, 'ok', ?) "
                         "ON CONFLICT(user_id, day, prayer) DO UPDATE SET status='ok', at=excluded.at", person, d_iso(d), pr, now().strftime("%Y-%m-%d %H:%M"))
    else:
        await db.execute("DELETE FROM prayer_log WHERE user_id=? AND day=? AND prayer=?", person, d_iso(d), pr)
        if d < today() and d_iso(d) >= await pr_start(person) and not is_excused(person, d) and (await kv_get(f"pr_done:{person}") or "") >= d_iso(d):
            await db.execute("INSERT INTO prayer_log(user_id, day, prayer, status, at) VALUES(?, ?, ?, 'missed', ?)", person, d_iso(d), pr,
                             now().strftime("%Y-%m-%d %H:%M"))
    return {"ok": True}


@api
async def f_qazo_summary(request, body):
    uid = request["uid"]
    person = _person(uid, request.query.get("user"))
    q = await qazo_rows(person)
    td = {r["prayer"]: r["cnt"] for r in await db.fetch("SELECT prayer, cnt FROM qazo_done WHERE user_id=? AND day=?", person, d_iso(today()))}
    for r in q["rows"]:
        r["today"] = td.get(r["key"], 0)
    return {**q, "can_edit": can_edit_person(uid, person)}


@api
async def f_qazo_done(request, body):
    """{user, prayer, delta} — qaysi qazo namoz o'qilgani (+1 / −1, bugungi kun)."""
    uid = request["uid"]
    return await _qazo_add(uid, _person(uid, body.get("user")), body)


async def _qazo_add(uid, person, body):
    if not can_edit_person(uid, person):
        raise FamError("Faqat o‘zingiznikini belgilaysiz.", 403)
    pr = body.get("prayer")
    if pr not in RAK:
        raise FamError("Qaysi namoz ekanini tanlang.")
    delta = _pint(body.get("delta"), "Soni", -50, 50, 1)
    dd = _date(body.get("day"))                    # o'tgan kunga ham yozish mumkin (ilovada ko'rilayotgan kun)
    if dd > today():
        raise FamError("Kelajakdagi kunni belgilab bo‘lmaydi.")
    t = d_iso(dd)
    cur = (await db.fetchrow("SELECT cnt FROM qazo_done WHERE user_id=? AND day=? AND prayer=?", person, t, pr) or {"cnt": 0})["cnt"]
    delta = max(-cur, delta)
    if not delta:
        return {"ok": True}
    await db.execute("INSERT INTO qazo_done(user_id, day, prayer, cnt) VALUES(?, ?, ?, ?) ON CONFLICT(user_id, day, prayer) DO UPDATE SET cnt=qazo_done.cnt + excluded.cnt",
                     person, t, pr, delta)
    mx = "MAX" if not db.pg else "GREATEST"
    await db.execute(f"INSERT INTO spirit_log(user_id, day, qazo, qazo_rak) VALUES(?, ?, ?, ?) ON CONFLICT(user_id, day) DO UPDATE SET "
                     f"qazo={mx}(0, spirit_log.qazo + excluded.qazo), qazo_rak={mx}(0, COALESCE(spirit_log.qazo_rak, 0) + excluded.qazo_rak)",
                     person, t, delta, delta * RAK[pr])
    q = await qazo_rows(person)
    return {"ok": True, "left": q["left"], "left_rak": q["left_rak"]}


# ---------------------------- Ish bo'limi — faqat egasining o'zi ko'radi ----------------------------
WORK_QUADS = {1: "Muhim va shoshilinch", 2: "Muhim, shoshilinch emas", 3: "Shoshilinch, muhim emas", 4: "Keyinroq"}
WORK_STATUS = {"todo": "Rejada", "doing": "Jarayonda", "wait": "Kutilmoqda", "done": "Bajarildi"}
WORK_REPEAT = {"daily": "Har kuni", "weekdays": "Ish kunlari", "weekly": "Har hafta", "monthly": "Har oy"}
WORK_TOP_MAX = 3
BOT_USERNAME = ""           # ishga tushganda get_me() dan; maktab ilovasidagi «🏠 Oila» tugmasi uchun
BOT_MAIN = False            # BotFather'da «Main Mini App» yoqilganmi (yo'q bo'lsa kompyuterda ?startapp — BOT_INVALID)
SCHOOL_BOT_MAIN = None      # maktab boti o'rnatadi: lambda -> bool
SCHOOL_BOT_URL = None       # maktab boti o'rnatadi: lambda -> "https://t.me/<maktab boti>?startapp" (ilovadagi «🏫 Maktab» tugmasi)
VIDJET = None               # maktab boti o'rnatadi: (vidjet_send(message, bot), cmd_vidjet_off(message)) — 📲 telefon vidjeti
SCHOOL_MORNING = None       # maktab boti o'rnatadi: async (uid, kun) -> ertalabki xabarga «🏫 Maktab» qatorlari (bo'sh — qo'shilmaydi)
SCHOOL_LINK = None          # maktab boti (bot.py) o'rnatadi: async (uid) -> shu odam maktab botida xodimmi (umumiy javon va ish ro'yxati)


async def school_linked(uid) -> bool:
    try:
        return bool(SCHOOL_LINK and await SCHOOL_LINK(uid))
    except Exception:
        return False


WORK_SCOPE = {"home": "🏠 Oila", "school": "🏫 Maktab"}     # maktab botidan qo'shilgan ishlar — 🏫 (umumiy ro'yxat)


def _wjson(v) -> list:
    try:
        x = json.loads(v or "[]")
        return [{"t": str(i.get("t") or "")[:200], "d": bool(i.get("d"))} for i in x if isinstance(i, dict) and i.get("t")][:30]
    except (ValueError, TypeError, AttributeError):
        return []


def _wnext(due: date, rep_: str) -> date:
    if rep_ == "daily":
        return due + timedelta(days=1)
    if rep_ == "weekdays":
        n = due + timedelta(days=1)
        while n.weekday() >= 5:
            n += timedelta(days=1)
        return n
    if rep_ == "weekly":
        return due + timedelta(days=7)
    y, m = due.year + (due.month == 12), due.month % 12 + 1          # har oy — oyning o'sha kuni (yo'q bo'lsa oxirgi kuni)
    last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).day
    return date(y, m, min(due.day, last))


def _work_owner(uid):
    if uid not in FAMILY_IDS:
        raise FamError("Ish bo‘limi — faqat er-xotin uchun.", 403)
    return uid


@api
async def f_work(request, body):
    uid = _work_owner(request["uid"])
    t = today()
    rows = await db.fetch("SELECT * FROM work_tasks WHERE user_id=? ORDER BY id DESC", uid)
    spent = {r["task_id"]: r["m"] for r in await db.fetch("SELECT task_id, SUM(minutes) AS m FROM work_focus WHERE user_id=? AND task_id IS NOT NULL GROUP BY task_id", uid)}
    items = []
    for r in rows:
        cl = _wjson(r["checklist"])
        items.append({"id": r["id"], "title": r["title"], "note": r["note"] or "", "project": r["project"] or "", "quad": r["quad"] or 2, "due": r["due"],
                      "time": r["due_time"], "status": r["status"] if r["status"] in WORK_STATUS else "todo", "done_at": r["done_at"],
                      "created": (r["created_at"] or "")[:10], "overdue": r["status"] != "done" and bool(r["due"]) and r["due"] < d_iso(t),
                      "checklist": cl, "cl_done": sum(1 for c in cl if c["d"]), "est": r["est"], "spent": spent.get(r["id"], 0),
                      "repeat": r["repeat"] if r["repeat"] in WORK_REPEAT else None, "top": r["top"] == d_iso(t) and r["status"] != "done",
                      "waiting": r["waiting"] or "", "scope": r["scope"] if r["scope"] in WORK_SCOPE else "home", "rem": _rem_list(r.get("rem"))})
    open_ = [x for x in items if x["status"] != "done"]
    week0 = t - timedelta(days=6)
    focus = await db.fetch("SELECT day, SUM(minutes) AS m FROM work_focus WHERE user_id=? AND day >= ? GROUP BY day", uid, d_iso(t - timedelta(days=29)))
    fm = {r["day"]: r["m"] for r in focus}
    days7 = [{"day": d_iso(t - timedelta(days=6 - i)), "wd": WD_SHORT[(t - timedelta(days=6 - i)).weekday()], "min": fm.get(d_iso(t - timedelta(days=6 - i)), 0),
              "done": sum(1 for x in items if (x["done_at"] or "")[:10] == d_iso(t - timedelta(days=6 - i)))} for i in range(7)]
    streak, d = 0, t
    if not fm.get(d_iso(d)):
        d -= timedelta(days=1)
    while fm.get(d_iso(d)):
        streak += 1
        d -= timedelta(days=1)
    projects = {}
    for x in items:
        if x["project"]:
            p_ = projects.setdefault(x["project"], {"name": x["project"], "total": 0, "done": 0, "overdue": 0})
            p_["total"] += 1; p_["done"] += x["status"] == "done"; p_["overdue"] += x["overdue"]
    note = await db.fetchrow("SELECT * FROM work_notes WHERE user_id=? AND day=?", uid, d_iso(t))
    notes = [{"day": r["day"], "done": r["done"] or "", "learned": r["learned"] or "", "plan": r["plan"] or ""} for r in await db.fetch(
        "SELECT * FROM work_notes WHERE user_id=? ORDER BY day DESC LIMIT 14", uid)]
    # haftalik sharh: shu hafta (dushanbadan) avtomatik xulosa + o'z yozuvlari
    ws = t - timedelta(days=t.weekday())
    wf = await db.fetch("SELECT minutes, task_id FROM work_focus WHERE user_id=? AND day >= ?", uid, d_iso(ws))
    pmin: dict = {}
    for r in wf:
        p_ = next((x["project"] for x in items if x["id"] == r["task_id"]), "") or "Loyihasiz"
        pmin[p_] = pmin.get(p_, 0) + r["minutes"]
    wk = f"{ws.isocalendar()[0]}-W{ws.isocalendar()[1]:02d}"
    try:
        rv = json.loads(await kv_get(f"wreview:{uid}:{wk}") or "{}")
    except ValueError:
        rv = {}
    review = {"week": wk, "from": d_iso(ws), "to": d_iso(ws + timedelta(days=6)),
              "done": [x["title"] for x in items if (x["done_at"] or "")[:10] >= d_iso(ws)][:15],
              "focus": sum(r["minutes"] for r in wf), "projects": sorted(([k, v] for k, v in pmin.items()), key=lambda x: -x[1]),
              "overdue": [x["title"] for x in open_ if x["overdue"]][:10], "wins": rv.get("wins", ""), "issues": rv.get("issues", ""), "next": rv.get("next", "")}
    return {"items": items, "quads": WORK_QUADS, "status": WORK_STATUS, "repeats": WORK_REPEAT, "review": review, "top_max": WORK_TOP_MAX,
            "scopes": WORK_SCOPE, "shared": await school_linked(uid) or any(x["scope"] == "school" for x in items),
            "stats": {"open": len(open_), "overdue": sum(1 for x in open_ if x["overdue"]), "today": sum(1 for x in open_ if x["due"] == d_iso(t)),
                      "doing": sum(1 for x in open_ if x["status"] == "doing"), "done_week": sum(1 for x in items if (x["done_at"] or "")[:10] >= d_iso(week0)),
                      "focus_today": fm.get(d_iso(t), 0), "focus_week": sum(v for k, v in fm.items() if k >= d_iso(week0)), "focus_streak": streak,
                      "top": sum(1 for x in items if x["top"]), "wait": sum(1 for x in open_ if x["status"] == "wait"),
                      "focus_month": sum(fm.values())},
            "days": days7, "projects": sorted(projects.values(), key=lambda p_: -p_["total"]),
            "note": {"done": note["done"] or "", "learned": note["learned"] or "", "plan": note["plan"] or ""} if note else None, "notes": notes}


@api
async def f_work_save(request, body):
    """Ish vazifasi: {id?, title, note, project, quad, due, time, status} | {id, status} | {id, delete}."""
    uid = _work_owner(request["uid"])
    r = None
    if body.get("id"):
        r = await db.fetchrow("SELECT * FROM work_tasks WHERE id=? AND user_id=?", int(body["id"]), uid)
        if not r:
            raise FamError("Ish topilmadi.", 404)
        if body.get("delete"):
            await audit(uid, "delete", "work", r["id"], r["title"], {"row": r}, private=1)
            await db.execute("DELETE FROM work_tasks WHERE id=?", r["id"])
            return {"ok": True}
        if set(body) <= {"id", "status"}:
            st = body.get("status") if body.get("status") in WORK_STATUS else "todo"
            await db.execute("UPDATE work_tasks SET status=?, done_at=? WHERE id=?", st, now().strftime("%Y-%m-%d %H:%M") if st == "done" else None, r["id"])
            nxt = await _work_repeat(uid, r) if st == "done" and r["status"] != "done" else None
            return {"ok": True, "next": nxt}
        if set(body) <= {"id", "top"}:
            if body.get("top"):
                n = await db.fetchrow("SELECT COUNT(*) AS n FROM work_tasks WHERE user_id=? AND top=? AND status != 'done' AND id != ?", uid, d_iso(today()), r["id"])
                if n["n"] >= WORK_TOP_MAX:
                    raise FamError(f"Kuniga eng ko‘pi {WORK_TOP_MAX} ta asosiy ish — avval bittasini olib tashlang.")
            await db.execute("UPDATE work_tasks SET top=? WHERE id=?", d_iso(today()) if body.get("top") else None, r["id"])
            return {"ok": True}
        if set(body) <= {"id", "check"}:
            cl = _wjson(r["checklist"])
            i = _pint(body.get("check"), "Qadam", 0, max(0, len(cl) - 1), None)
            if i is None or i >= len(cl):
                raise FamError("Qadam topilmadi.", 404)
            cl[i]["d"] = not cl[i]["d"]
            await db.execute("UPDATE work_tasks SET checklist=? WHERE id=?", json.dumps(cl, ensure_ascii=False), r["id"])
            return {"ok": True, "checklist": cl}
    title = " ".join(str(body.get("title") or "").split())[:200]
    if len(title) < 2:
        raise FamError("Ishni yozing.")
    quad = body.get("quad") if str(body.get("quad")) in ("1", "2", "3", "4") else 2
    st = body.get("status") if body.get("status") in WORK_STATUS else (r["status"] if r else "todo")
    vals = (title, str(body.get("note") or "").strip()[:1000] or None, " ".join(str(body.get("project") or "").split())[:60] or None, int(quad),
            d_iso(_date(body.get("due"))) if body.get("due") else None, _hhmm(body.get("time")), st)
    # qadamlar: [{t, d}] yoki matn (har qatorda bitta); eski belgilar nomi bo'yicha saqlanadi
    old = {c["t"]: c["d"] for c in _wjson(r["checklist"])} if r else {}
    raw = body.get("checklist")
    if isinstance(raw, str):
        raw = [{"t": ln.strip(" -•\t"), "d": old.get(ln.strip(" -•\t"), False)} for ln in raw.splitlines() if ln.strip(" -•\t")]
    cl = _wjson(json.dumps(raw if isinstance(raw, list) else []))
    est = _pint(body.get("est"), "Taxminiy vaqt", 0, 6000, None) or None
    rp = body.get("repeat") if body.get("repeat") in WORK_REPEAT else None
    if rp and not vals[4]:
        raise FamError("Takrorlanadigan ish uchun muddat (sana) qo‘ying.")
    waiting = " ".join(str(body.get("waiting") or "").split())[:80] or None if st == "wait" else None
    ext = (json.dumps(cl, ensure_ascii=False) if cl else None, est, rp, waiting)
    sc = body.get("scope") if body.get("scope") in WORK_SCOPE else None
    rem = _rem_json(body.get("rem")) if "rem" in body else (r["rem"] if r else None)
    if r:
        await db.execute("UPDATE work_tasks SET title=?, note=?, project=?, quad=?, due=?, due_time=?, status=?, done_at=?, checklist=?, est=?, repeat=?, waiting=? "
                         "WHERE id=?", *vals, (r["done_at"] or now().strftime("%Y-%m-%d %H:%M")) if st == "done" else None, *ext, r["id"])
        if sc:
            await db.execute("UPDATE work_tasks SET scope=? WHERE id=?", sc, r["id"])
        if rem != r["rem"]:
            await db.execute("UPDATE work_tasks SET rem=? WHERE id=?", rem, r["id"])
        await audit(uid, "edit", "work", r["id"], title, private=1, before=r, after=await db.fetchrow("SELECT * FROM work_tasks WHERE id=?", r["id"]))
        nxt = None
        if st == "done" and r["status"] != "done":
            nxt = await _work_repeat(uid, await db.fetchrow("SELECT * FROM work_tasks WHERE id=?", r["id"]))
        return {"ok": True, "next": nxt}
    wid = await db.insert("INSERT INTO work_tasks(user_id, title, note, project, quad, due, due_time, status, created_at, done_at, checklist, est, repeat, waiting, top, scope, rem) "
                          "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id", uid, *vals, now().strftime("%Y-%m-%d %H:%M"),
                          now().strftime("%Y-%m-%d %H:%M") if st == "done" else None, *ext, d_iso(today()) if body.get("top") else None, sc, rem)
    return {"ok": True, "id": wid}


# 🔔 Ish eslatmalarini o'zi tanlaydi: rem — muddatdan necha daqiqa oldin (0 = aynan vaqtida), ko'pi bilan 5 ta;
# NULL — eski standart (1 kun, 1 soat oldin va vaqtida), "[]" — eslatma yo'q. Soat qo'yilmagan bo'lsa — 09:00 dan hisoblanadi.
def _rem_list(v):
    try:
        x = json.loads(v) if v else None
    except (TypeError, ValueError):
        return None
    return sorted({int(i) for i in x if isinstance(i, int) and 0 <= i <= 43200}, reverse=True) if isinstance(x, list) else None


def _rem_json(v):
    if v is None or v == "default":
        return None
    if not isinstance(v, list):
        raise FamError("Eslatmalarni qaytadan tanlang.")
    out = set()
    for i in v:
        try:
            i = int(i)
        except (TypeError, ValueError):
            continue
        if 0 <= i <= 43200:
            out.add(i)
    if len(out) > 5:
        raise FamError("Eng ko‘pi 5 ta eslatma tanlang.")
    return json.dumps(sorted(out, reverse=True))


def rem_label(m: int) -> str:
    if not m:
        return "aynan vaqtida"
    if m % 10080 == 0:
        return f"{m // 10080} hafta"
    if m % 1440 == 0:
        return f"{m // 1440} kun"
    if m % 60 == 0:
        return f"{m // 60} soat"
    return f"{m // 60} soat {m % 60} daqiqa" if m > 60 else f"{m} daqiqa"


async def _work_repeat(uid, r):
    """Takrorlanadigan ish bajarilganda — keyingisi o'zi yaratiladi (qadamlar belgisiz)."""
    if not r or r["repeat"] not in WORK_REPEAT or not r["due"]:
        return None
    nd = _wnext(d_parse(r["due"]), r["repeat"])
    while nd < today():
        nd = _wnext(nd, r["repeat"])
    cl = [{"t": c["t"], "d": False} for c in _wjson(r["checklist"])]
    await db.insert("INSERT INTO work_tasks(user_id, title, note, project, quad, due, due_time, status, created_at, checklist, est, repeat, scope, rem) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, 'todo', ?, ?, ?, ?, ?, ?) RETURNING id", uid, r["title"], r["note"], r["project"], r["quad"], d_iso(nd),
                    r["due_time"], now().strftime("%Y-%m-%d %H:%M"), json.dumps(cl, ensure_ascii=False) if cl else None, r["est"], r["repeat"], r["scope"], r.get("rem"))
    await db.execute("UPDATE work_tasks SET repeat=NULL WHERE id=?", r["id"])
    return d_iso(nd)


@api
async def f_work_review(request, body):
    uid = _work_owner(request["uid"])
    t = today()
    ws = t - timedelta(days=t.weekday())
    wk = f"{ws.isocalendar()[0]}-W{ws.isocalendar()[1]:02d}"
    await kv_set(f"wreview:{uid}:{wk}", json.dumps({k: str(body.get(k) or "").strip()[:2000] for k in ("wins", "issues", "next")}, ensure_ascii=False))
    return {"ok": True}


@api
async def f_work_focus(request, body):
    uid = _work_owner(request["uid"])
    m = _pint(body.get("minutes"), "Daqiqa", 1, 600, None)
    if not m:
        raise FamError("Necha daqiqa ishlaganingizni yozing.")
    tid = body.get("task_id")
    if tid and not await db.fetchrow("SELECT id FROM work_tasks WHERE id=? AND user_id=?", int(tid), uid):
        tid = None
    await db.execute("INSERT INTO work_focus(user_id, day, minutes, task_id, created_at) VALUES(?, ?, ?, ?, ?)", uid, d_iso(today()), m,
                     int(tid) if tid else None, now().strftime("%Y-%m-%d %H:%M"))
    return {"ok": True}


@api
async def f_work_note(request, body):
    uid = _work_owner(request["uid"])
    d = d_iso(_date(body.get("day")))
    f = {k: str(body.get(k) or "").strip()[:2000] or None for k in ("done", "learned", "plan")}
    await db.execute("INSERT INTO work_notes(user_id, day, done, learned, plan) VALUES(?, ?, ?, ?, ?) ON CONFLICT(user_id, day) DO UPDATE SET "
                     "done=excluded.done, learned=excluded.learned, plan=excluded.plan", uid, d, f["done"], f["learned"], f["plan"])
    return {"ok": True}


async def work_line(uid, d: date):
    if uid not in FAMILY_IDS:
        return None
    rows = await db.fetch("SELECT title, due, due_time FROM work_tasks WHERE user_id=? AND status != 'done' AND due IS NOT NULL AND due <= ? "
                          "ORDER BY due, due_time", uid, d_iso(d))
    if not rows:
        return None
    td = [r for r in rows if r["due"] == d_iso(d)]
    od = [r for r in rows if r["due"] != d_iso(d)]
    out = []
    if td:
        out.append(f"💼 <b>Bugungi ishlar — {len(td)} ta</b>\n" + "\n".join(f"• {r['due_time'] + ' — ' if r['due_time'] else ''}{esc(r['title'])}" for r in td[:6])
                   + (f"\n… yana {len(td) - 6} ta" if len(td) > 6 else ""))
    if od:
        out.append(f"⚠️ <b>Muddati o‘tgan — {len(od)} ta</b>\n" + "\n".join(f"• {esc(r['title'])} <i>({(d - d_parse(r['due'])).days} kun o‘tdi)</i>" for r in od[:5])
                   + (f"\n… yana {len(od) - 5} ta" if len(od) > 5 else ""))
    return "\n".join(out)


# ---------------------------- Namoz va kechikkan vazifa eslatmalari (Menejer yoqadi) ----------------------------
async def tick_v7(bot, n: datetime):
    d = n.date()
    iso = d_iso(d)
    hm = n.strftime("%H:%M")
    cfg = await notify_cfg()
    tms = prayer_times(d)
    for uid in FAMILY_IDS:
        try:
            await pr_start(uid)
            if hm >= tms["bomdod"]:
                await process_missed(uid, d)                  # kechagi o'qilmaganlar — bomdod kirganda qazoga
        except Exception:
            log.exception("Qazo hisobi xatosi (%s)", uid)      # eslatmalar baribir davom etadi
        if cfg.get("prayer") and not is_excused(uid, d):
            st = await prayer_day(uid, d)
            for k, (a, b) in prayer_windows(d).items():
                # 🕌 vaqt kirishi bilan — savol (Vitr xufton savolida birga so'raladi)
                ak = f"pa:{k}:{uid}:{iso}"
                if k != "vitr" and st.get(k) != "ok" and ak not in _sent and a <= hm < _plus(a, 20):
                    btns = [InlineKeyboardButton(text="✅ O‘qidim", callback_data=f"pr:{k}:{iso}")]
                    if k == "xufton" and st.get("vitr") != "ok":
                        btns.append(InlineKeyboardButton(text="✅ Vitrni o‘qidim", callback_data=f"pr:vitr:{iso}"))
                    await _notify(bot, uid, f"🕌 <b>{PNAME[k]}</b> vaqti kirdi ({a}). Namozni o‘qidingizmi?\n\n{quote('namoz', ak)}", app_kb(btns)) and await _mark(ak)
                    continue
                at = "22:30" if k in ("xufton", "vitr") else _plus(b, -30)
                key = f"p:{k}:{uid}:{iso}"
                if st.get(k) == "ok" or key in _sent or not (at <= hm < _plus(at, 20)) or hm < a:
                    continue
                if k == "vitr" and "p:xufton:" + f"{uid}:{iso}" in _sent and st.get("xufton") != "ok":
                    continue                                   # xufton bilan birga eslatildi
                await _mark(key)
                names = PNAME[k] + (" va Vitr" if k == "xufton" and st.get("vitr") != "ok" else "")
                left = "tugashiga 30 daqiqa qoldi" if k not in ("xufton", "vitr") else "hali o‘qilmagan"
                await _notify(bot, uid, f"🕌 <b>{names}</b> — vaqti {left} ({b if k not in ('xufton', 'vitr') else a}).\n\n{quote('namoz', key)}",
                              app_kb([InlineKeyboardButton(text="✅ O‘qidim", callback_data=f"pr:{k}:{iso}")]))
        if cfg.get("hadith"):
            dm = None
            for t in tasks_on(d, uid):
                if not t["time"] or t["owner_id"] not in (uid, None):
                    continue
                at = _plus(t["time"], 60)
                key = f"o:{t['id']}:{uid}:{iso}"
                if key in _sent or not (at <= hm < _plus(at, 30)):
                    continue
                dm = dm if dm is not None else await done_map(d, d)
                await _mark(key)
                if (t["id"], iso) in dm:
                    continue
                await _notify(bot, uid, f"⌛ <b>{esc(t['title'])}</b> — vaqti o‘tdi ({t['time']}), hali bajarilmagan.\n\n{quote('task', key)}",
                              app_kb([InlineKeyboardButton(text="✅ Bajarildi", callback_data=f"fd:{t['id']}:{iso}")], f"today-{t['id']}"))


async def cb_prayer(call: CallbackQuery):
    uid = call.from_user.id
    if uid not in FAMILY_IDS:
        await call.answer()
        return
    _p, k, day = call.data.split(":", 2)
    if k in RAK:
        await db.execute("INSERT INTO prayer_log(user_id, day, prayer, status, at) VALUES(?, ?, ?, 'ok', ?) "
                         "ON CONFLICT(user_id, day, prayer) DO UPDATE SET status='ok', at=excluded.at", uid, day, k, now().strftime("%Y-%m-%d %H:%M"))
        if k == "xufton":
            pass
    await call.answer("✅ Qabul bo‘lsin!")
    try:
        old = call.message.reply_markup.inline_keyboard if call.message.reply_markup else []
        left = [b for row in old for b in row if (b.callback_data or "").startswith("pr:") and b.callback_data != call.data]     # xufton savolida Vitr tugmasi qoladi
        await call.message.edit_text(call.message.html_text + f"\n\n✅ <b>{PNAME.get(k, '')} o‘qildi</b>", reply_markup=app_kb(left))
    except Exception:
        pass


async def evening_quote(uid, d: date):
    if not (await notify_cfg()).get("hadith"):
        return None
    miss = [x for x in await fixed_state(uid, d) if x["period"] == "day" and not x["excused"] and x["count"] < x["target"]]
    if not miss:
        return None
    keys = [x["key"] for x in miss]
    hab = {h_id: h for h_id, h in _habits.items()}
    cat = ("namoz" if "prayers" in keys else "quran" if "quran" in keys else "qazo" if "qazo" in keys else
           "parents" if any(k.startswith("h:") and "ota-ona" in (hab.get(int(k[2:])) or {}).get("title", "").lower() for k in keys if k[2:].isdigit()) else "deeds")
    return quote(cat, f"e:{uid}:{d_iso(d)}")


# ---------------------------- Bot ----------------------------
def app_kb(extra=None, go: str = ""):
    """go — ilova qaysi bo'limda ochilsin: «bo'lim» yoki «bo'lim-raqam» (work-12, today-5, shop...). Ilova tomoni: oila.html → goLink()."""
    rows = [extra] if extra else []
    if BASE_URL:
        rows.append([InlineKeyboardButton(text="📱 Ilovani ochish", web_app=WebAppInfo(url=f"{BASE_URL}/oila" + (f"?go={go}" if go else "")))])
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


async def _notify(bot: Bot, uid: int, text: str, kb=None) -> bool:
    try:
        await bot.send_message(uid, text, reply_markup=kb)
        return True
    except Exception as e:
        log.warning("Oila: %s ga yuborib bo‘lmadi: %s", uid, e)
        return False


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
                            if is_manager(uid) else "")
                         + "\n\n📲 Telefon ekraniga vidjet (Android): /vidjet", reply_markup=app_kb())


@router.message(Command("vidjet", "vidjet_ochir"), F.chat.type == ChatType.PRIVATE)
async def cmd_vidjet(message: Message, bot: Bot):
    """📲 Android vidjet: kalit va APK shu botning o'zidan (kalitlar maktab boti bazasida, kod — bot.py → vidjet_send)."""
    if message.from_user.id not in FAMILY_IDS:
        await message.answer("📲 Telefon vidjeti faqat oila aʼzolari uçun.")
        return
    if not VIDJET:
        await message.answer("📲 Vidjet hozir tayyor emas. Birozdan keyin yana /vidjet yozing.")
        return
    if (message.text or "").startswith("/vidjet_ochir"):
        await VIDJET[1](message)
    else:
        await VIDJET[0](message, bot)


@router.message(Command("bugun"), F.chat.type == ChatType.PRIVATE)
async def cmd_today(message: Message):
    uid = message.from_user.id
    if uid not in FAMILY_IDS:
        return
    await message.answer(await morning_text(uid, today(), greet=False), reply_markup=app_kb())


@router.callback_query(F.data.startswith("pr:"))
async def _cb_prayer(call: CallbackQuery):
    await cb_prayer(call)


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
    if not can_touch_task(uid, t["owner_id"]):
        await call.answer("Bu vazifani egasi belgilaydi.", show_alert=True)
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
    sp_txt = ("\n\n🔁 <b>O‘zgarmas vazifalar</b>\n" + "\n".join(sp)) if sp else ""
    if is_excused(uid, d):
        sp_txt += "\n🌸 Bugun namoz va Qur’on bilan bog‘liq amallarni qilmasligingiz kerak."
    wl = await weekly_left(uid, d)
    if wl and d.weekday() in (0, 4, 6):          # dushanba, juma va yakshanba — haftalik vazifalar eslatiladi
        sp_txt += "\n\n📅 <b>Bu hafta</b>: " + ", ".join(f"{x['icon']} {esc(x['title'])} {x['count']}/{x['target']}" for x in wl)
    ex = await extra_morning_lines(uid, d)
    if (await notify_cfg()).get("work"):
        wl_ = await work_line(uid, d)
        if wl_:
            ex.append(wl_)
    if SCHOOL_MORNING:                                   # maktab botidan (ikkala botda ham bor odam uchun) — «🏫 Maktab» qismi
        try:
            sm = await SCHOOL_MORNING(uid, d)
        except Exception:
            log.exception("Maktab xulosasini olib bo'lmadi")
            sm = []
        if sm:
            ex.append("\n".join(sm))
    if (await notify_cfg()).get("hadith"):
        y_ = d - timedelta(days=1)
        ms = [r["prayer"] for r in await db.fetch("SELECT prayer FROM prayer_log WHERE user_id=? AND day=? AND status='missed'", uid, d_iso(y_))]
        if ms:
            ex.append(f"🕋 Kecha o‘qilmagan namozlar qazoga qo‘shildi: {', '.join(PNAME[k] for k in RAK if k in ms)} "
                      f"({sum(RAK[k] for k in ms)} rakat).\n{quote('qazo', 'm:' + str(uid) + d_iso(d))}")
    if ex:
        sp_txt += "\n\n" + "\n".join(ex)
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
        q_ = await evening_quote(uid, d)
        return (f"🌙 <b>Kun yakuni, {esc(member_name(uid))}</b>\n\n🔁 <b>O‘zgarmas vazifalar</b>\n" + "\n".join(sp)
                + "".join("\n" + x for x in await extra_evening_lines(uid, d)) + (f"\n\n{q_}" if q_ else ""))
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
        txt += "\n\n🔁 <b>O‘zgarmas vazifalar</b>\n" + "\n".join(sp)
    txt += f"\n\nErtaga: {len(tm)} ta vazifa." if tm else "\n\nErtaga hali vazifa yo‘q."
    for x in await extra_evening_lines(uid, d):
        txt += "\n" + x
    q_ = await evening_quote(uid, d)
    if not q_ and left and (await notify_cfg()).get("hadith"):
        q_ = quote("task", f"e:{uid}:{d_iso(d)}")
    if q_:
        txt += "\n\n" + q_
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
    try:
        if time.time() - _last_req[0] < 600:   # ilova ishlatilayotgan paytda ulanishni iliq tutish (keshsiz)
            await db.ping()
    except Exception:
        log.exception("DB keep-alive")
    try:
        await kurs_tick(bot, n)
    except Exception:
        log.exception("Kurs eslatmalari")
    try:
        await tick_v9(bot, n)
    except Exception:
        log.exception("Yillik hisobotda xato")
    try:
        await tick_story(bot, n)
    except Exception:
        log.exception("Haftalik hikoyada xato")
    for uid in MANAGER_IDS:
        ev = (_members.get(uid) or {}).get("evening") or "23:56"
        if uid in FAMILY_IDS:
            ev = _plus(ev, 1)           # o'zining kun yakunidan keyin
        for dd in due_days(d, ev, hm):
            k = f"f:{uid}:{d_iso(dd)}"
            if FAMILY_IDS and k not in _sent:
                await _mark(k)
                await _notify(bot, uid, await manager_text(dd), app_kb())
    # 🗄 kunlik zaxira nusxa — har a'zoga (er-xotin, qarindosh, Menejer) o'zi ko'radigan ma'lumot, o'z kun yakunidan keyin
    bk_due = [(uid, dd) for uid in ALL_IDS
              for dd in due_days(d, _plus((_members.get(uid) or {}).get("evening") or "23:55", 3), hm) if f"bk:{uid}:{d_iso(dd)}" not in _sent]
    if bk_due and (await notify_cfg())["backup"]:
        for uid, dd in bk_due:
            await _mark(f"bk:{uid}:{d_iso(dd)}")
            try:
                await send_backup(bot, uid, f"🗄 Kunlik zaxira nusxa — {uz_day(dd)} {dd.year}")
            except Exception:
                log.exception("Zaxira nusxa %s ga yuborilmadi", uid)
            try:
                await send_period_backups(bot, uid, dd)
            except Exception:
                log.exception("Haftalik/oylik zaxira %s ga yuborilmadi", uid)
            if uid in fbk_recipients() and f"bj:{uid}:{d_iso(dd)}" not in _sent:     # 💾 to'liq JSON — faqat Menejerga
                await _mark(f"bj:{uid}:{d_iso(dd)}")
                try:
                    await fbk_send(bot, [uid], f"💾 Kunlik to‘liq zaxira (JSON) — {uz_day(dd)} {dd.year}")
                except Exception:
                    log.exception("JSON zaxira %s ga yuborilmadi", uid)
    # oila kuni yakuni — turmush o'rtog'iga ham (Menejer bo'lmagan a'zoga, o'z kun yakunidan keyin)
    for uid in FAMILY_IDS:
        if uid in MANAGER_IDS:
            continue
        ev_ = _plus((_members.get(uid) or {}).get("evening") or "23:55", 1)
        for dd in due_days(d, ev_, hm):
            k = f"f:{uid}:{d_iso(dd)}"
            if k not in _sent:
                await _mark(k)
                await _notify(bot, uid, await manager_text(dd), app_kb())
    for uid in FAMILY_IDS:
        m = _members.get(uid) or {}
        mo, ev = m.get("morning") or "07:00", m.get("evening") or "23:55"
        k = f"m:{uid}:{iso}"
        if k not in _sent and mo <= hm < _plus(mo, 180):
            await _mark(k)
            await _notify(bot, uid, await morning_text(uid, d), app_kb())
        for dd in due_days(d, ev, hm):
            k = f"e:{uid}:{d_iso(dd)}"
            if k not in _sent:
                await _mark(k)
                txt = await evening_text(uid, dd)
                if txt:
                    await _notify(bot, uid, txt, app_kb())
        # haftalik vazifalar: shanba va yakshanba kunduzi (14:00) — hali bajarilmagan bo'lsa
        k = f"w:{uid}:{iso}"
        wt = _cfg["weekly_time"]
        if d.weekday() in (5, 6) and k not in _sent and wt <= hm < _plus(wt, 180):
            await _mark(k)
            wl = await weekly_left(uid, d)
            if wl:
                last = "bugun haftaning oxirgi kuni" if d.weekday() == 6 else "hafta tugashiga 2 kun qoldi"
                await _notify(bot, uid, "📅 <b>Haftalik vazifalar</b> — " + last + ":\n" +
                              "\n".join(f"{x['icon']} {esc(x['title'])}: {x['count']}/{x['target']}" + (" (birga)" if x["common"] else "") for x in wl),
                              app_kb(go="today"))
    # vazifa vaqtida eslatma
    due = []
    for t in tasks_on(d):
        if not t["time"]:
            continue
        for uid in ([t["owner_id"]] if t["owner_id"] else COUPLE_IDS):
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
            await _notify(bot, uid, txt, app_kb([InlineKeyboardButton(text="✅ Bajarildi", callback_data=f"fd:{t['id']}:{iso}")], f"today-{t['id']}"))


def due_days(d: date, at: str, hm: str, span: int = 180) -> list:
    """Shu daqiqada qaysi kun uchun yuborish kerak: bugun (at <= hm < at+span) yoki kecha (oyna yarim tundan oshib ketgan bo'lsa).
    Kechki yakun 23:55 ga qo'yilsa ham, server kechiksa yoki qayta yonsa — tun yarmidan keyin ham yetib boradi."""
    h, m = map(int, at.split(":"))
    start, end = h * 60 + m, h * 60 + m + span
    cur = int(hm[:2]) * 60 + int(hm[3:])
    out = []
    if start <= cur < end:
        out.append(d)
    if end > 1440 and cur < end - 1440:
        out.append(d - timedelta(days=1))
    return out


def _plus(hm: str, minutes: int) -> str:
    h, m = map(int, hm.split(":"))
    v = max(0, min(23 * 60 + 59, h * 60 + m + minutes))
    return f"{v // 60:02d}:{v % 60:02d}"


_bg_rem: list = []


async def remind_loop(bot: Bot):
    """⏰ Namoz va ish eslatmalari — alohida sikl: boshqa ish (zaxira, kurs, hisobot) cho'zilsa yoki osilsa ham o'z vaqtida."""
    while True:
        for f_ in (tick_v7, tick_v11):
            try:
                await asyncio.wait_for(f_(bot, now()), 120)
            except Exception:
                log.exception("Eslatma xatosi: %s", f_.__name__)
        await asyncio.sleep(30)


async def loop(bot: Bot):
    while True:
        try:
            await tick(bot)
        except Exception:
            log.exception("Oila eslatmalarida xato")
        await asyncio.sleep(30)


# ============================ 9-versiya ============================
# ---------------------------- Yillik hisobot (PDF) ----------------------------
FONT_DIR_F = Path(os.getenv("FONT_DIR") or (Path(__file__).resolve().parent / "fonts"))
_NOTO = "https://raw.githubusercontent.com/notofonts/notofonts.github.io/main/fonts/{fam}/hinted/ttf/{fn}.ttf"
PDF_FONTS = {"R": ("NotoSans", "NotoSans-Regular", "DejaVuSans.ttf", "Helvetica"),
             "M": ("NotoSans", "NotoSans-SemiBold", "DejaVuSans-Bold.ttf", "Helvetica-Bold"),
             "B": ("NotoSans", "NotoSans-Bold", "DejaVuSans-Bold.ttf", "Helvetica-Bold"),
             "D": ("NotoSerif", "NotoSerif-Bold", "DejaVuSerif-Bold.ttf", "Times-Bold")}
_pdf_fonts: dict = {}
REP_MON = ["", "Yan", "Fev", "Mar", "Apr", "May", "Iyn", "Iyl", "Avg", "Sen", "Okt", "Noy", "Dek"]


async def ensure_pdf_fonts():
    """Hisobot shriftlari (Noto, OFL litsenziyasi) bir marta yuklab olinadi; bo'lmasa tizim shrifti."""
    import aiohttp
    for fam, fn, _fb, _b in PDF_FONTS.values():
        p = FONT_DIR_F / f"{fn}.ttf"
        if p.exists() and p.stat().st_size > 50000:
            continue
        try:
            async with aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=40)) as s:
                async with s.get(_NOTO.format(fam=fam, fn=fn)) as r:
                    data = await r.read() if r.status == 200 else b""
            if len(data) > 50000 and data[:4] in (b"\x00\x01\x00\x00", b"true"):
                FONT_DIR_F.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
        except Exception as e:
            log.warning("Hisobot shriftini yuklab bo'lmadi (%s): %s", fn, e)


def _reg_fonts() -> dict:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if _pdf_fonts.get("_noto"):
        return _pdf_fonts
    out, noto = {}, True
    for k, (_fam, fn, fb, base) in PDF_FONTS.items():
        out[k] = base
        for i, cand in enumerate((FONT_DIR_F / f"{fn}.ttf", Path("/usr/share/fonts/truetype/dejavu") / fb)):
            if cand.exists():
                try:
                    name = f"Oila{k}{i}"
                    if name not in pdfmetrics.getRegisteredFontNames():
                        pdfmetrics.registerFont(TTFont(name, str(cand)))
                    out[k] = name
                    noto &= i == 0
                    break
                except Exception:
                    pass
        else:
            noto = False
    _pdf_fonts.clear()
    _pdf_fonts.update(out)
    _pdf_fonts["_noto"] = noto
    return _pdf_fonts


def _money_s(v) -> str:
    v = int(v or 0)
    if abs(v) >= 1_000_000:
        return f"{v / 1_000_000:.1f}".replace(".", ",") + " mln"
    if abs(v) >= 10_000:
        return f"{round(v / 1000)} ming"
    return nf_(v)


async def heat_data(uid, person, metric, y) -> dict:
    t = today()
    a, b = date(y, 1, 1), min(date(y, 12, 31), t)
    n = await norms_of(person)
    see_exc = can_see_exc(uid, person)
    lg = {r["day"]: r for r in await _slog(person, d_iso(a), d_iso(b))}
    bmap = await book_daily(person)
    dm = await done_map(a, b) if metric in ("tasks", "all") else {}
    hl = {}
    if metric == "all":
        for h in _habits.values():
            if habit_applies(h, person) and h["period"] == "day":
                uid_ = 0 if h["scope"] == "common" else person
                hl[h["id"]] = {r["pkey"]: r["cnt"] for r in await _hlog(uid_, d_iso(a), d_iso(b)) if r["habit_id"] == h["id"]}
    days = []
    d = a
    while d <= b:
        iso = d_iso(d)
        exc = is_excused(person, d)
        r = lg.get(iso) or {}
        if metric == "quran":
            v, need = r.get("quran") or 0, 0 if exc else n["quran_pages"]
        elif metric == "qazo":
            v, need = r.get("qazo_rak") or 0, 0 if exc else n["qazo_per_day"]
        elif metric == "book":
            v, need = bmap.get(iso, 0), n["book_pages"]
        elif metric == "tasks":
            occ = tasks_on(d, person, viewer=uid)
            v, need = sum(1 for x in occ if (x["id"], iso) in dm), len(occ)
        else:
            parts = []
            if n["quran_pages"] and not exc:
                parts.append(min(1.5, (r.get("quran") or 0) / n["quran_pages"]))
            if n["qazo_per_day"] and not exc:
                parts.append(min(1.5, (r.get("qazo_rak") or 0) / n["qazo_per_day"]))
            if n["book_pages"]:
                parts.append(min(1.5, bmap.get(iso, 0) / n["book_pages"]))
            for hid, rows in hl.items():
                h = _habits[hid]
                if not (h["excusable"] and exc):
                    parts.append(min(1.5, rows.get(iso, 0) / h["target"]))
            occ = tasks_on(d, person, viewer=uid)
            if occ:
                parts.append(sum(1 for x in occ if (x["id"], iso) in dm) / len(occ))
            v, need = (round(sum(parts) * 100 / len(parts)) if parts else 0), 100
        lvl = _lvl(v, need) if need or v else 0
        if metric == "tasks" and need and v == 0:
            lvl = 0
        days.append([iso, -1 if (exc and see_exc and metric in ("quran", "qazo", "all") and not v) else lvl, v])
        d += timedelta(days=1)
    act = [x for x in days if x[1] > 0]
    full = [x for x in days if x[1] >= 3]
    best = cur = 0
    for x in days:
        cur = cur + 1 if x[1] >= 3 else (cur if x[1] == -1 else 0)
        best = max(best, cur)
    now_streak = 0
    for x in reversed(days):
        if x[1] >= 3:
            now_streak += 1
        elif x[1] == -1 or (x[0] == d_iso(t) and x[1] < 3):
            continue
        else:
            break
    return {"user": person, "year": y, "metric": metric, "metrics": HEAT_METRICS, "days": days,
            "summary": {"active": len(act), "full": len(full), "best": best, "streak": now_streak, "n": len(days),
                        "total": sum(x[2] for x in days) if metric != "all" else None}}


async def year_report(viewer, person, y: int) -> dict:
    """Yillik hisobot uchun barcha ko'rsatkichlar (PDF shu ma'lumotdan chiziladi)."""
    t = today()
    if y > t.year:
        raise FamError("Bu yil hali kelmagan.")
    first = await first_data_day()
    a, b = date(y, 1, 1), min(date(y, 12, 31), t)
    if b < first:
        raise FamError(f"{y}-yil uchun ma’lumot yo‘q.")
    a0 = max(a, first)
    own = viewer == person
    months = list(range(1, b.month + 1))
    R = {"year": y, "person": person, "name": member_name(person), "own": own, "from": d_iso(a0), "to": d_iso(b),
         "partial": b < date(y, 12, 31), "months": months, "made": now().strftime("%d.%m.%Y %H:%M")}
    # oilaviy indeks
    idx = []
    for m in months:
        ym = f"{y}-{m:02d}"
        if month_bounds(ym)[1] < first:
            idx.append({"m": m, "me": None, "family": None})
            continue
        mi = await month_index(ym)
        pp = next((p_ for p_ in mi["people"] if p_["id"] == person), {})
        idx.append({"m": m, "me": pp.get("score"), "family": mi["family"]["score"]})
    R["index"] = idx
    # vazifalar
    dm = await done_map(a0, b)
    tm = {m: [0, 0] for m in months}
    missed: dict = {}
    d = a0
    while d <= b:
        for tk in tasks_on(d, person, viewer=viewer):
            ok = (tk["id"], d_iso(d)) in dm
            tm[d.month][0] += 1
            tm[d.month][1] += ok
            if not ok and d < t:
                missed[tk["id"]] = missed.get(tk["id"], 0) + 1
        d += timedelta(days=1)
    ttot, tdone = sum(v[0] for v in tm.values()), sum(v[1] for v in tm.values())
    R["tasks"] = {"total": ttot, "done": tdone, "rate": round(tdone * 100 / ttot) if ttot else None,
                  "by_month": [round(tm[m][1] * 100 / tm[m][0]) if tm[m][0] else None for m in months],
                  "missed": [{"title": _tasks[k]["title"], "n": v} for k, v in sorted(missed.items(), key=lambda x: -x[1])[:5] if k in _tasks]}
    g = await db.fetch("SELECT title, target, progress, owner_id, period, kind FROM goals WHERE period_start BETWEEN ? AND ?", d_iso(a), d_iso(b))
    g = [x for x in g if x["owner_id"] in (None, person)]
    R["goals"] = {"total": len(g), "reached": [x["title"] for x in g if x["progress"] >= x["target"]]}
    R["heat"] = await heat_data(viewer, person, "all", y)
    # ruhiyat
    pr = await _plog(person, d_iso(a), d_iso(b))
    pm = {m: [0, 0] for m in months}
    for r in pr:
        mm = int(r["day"][5:7])
        if mm in pm:
            pm[mm][0] += r["status"] == "ok"
            pm[mm][1] += 1
    pok, pall = sum(1 for r in pr if r["status"] == "ok"), len(pr)
    sl = await _slog(person, d_iso(a), d_iso(b))
    qm = {m: 0 for m in months}
    for r in sl:
        qm[int(r["day"][5:7])] = qm.get(int(r["day"][5:7]), 0) + (r["quran"] or 0)
    fs = await db.fetch("SELECT kind, status FROM fasts WHERE user_id=? AND day BETWEEN ? AND ?", person, d_iso(a), d_iso(b))
    hz = await db.fetch("SELECT surah FROM hifz WHERE user_id=? AND status='done' AND done_on BETWEEN ? AND ?", person, d_iso(a), d_iso(b))
    qz = await qazo_rows(person)
    fst = await fast_state(person)
    habits = [x for x in await fixed_stats(person, a0, b) if x["key"] != "prayers" and x["need"]]
    R["spirit"] = {"prayers_ok": pok, "prayers_all": pall, "prayer_rate": round(pok * 100 / pall) if pall else None,
                   "prayer_by_month": [round(pm[m][0] * 100 / pm[m][1]) if pm[m][1] else None for m in months],
                   "quran": sum(r["quran"] or 0 for r in sl), "quran_by_month": [qm.get(m, 0) for m in months],
                   "qazo_read": sum(r["qazo"] or 0 for r in sl), "qazo_left": qz["left"], "qazo_left_rak": qz["left_rak"],
                   "fasts": {k: sum(1 for r in fs if r["kind"] == k and r["status"] == "kept") for k in FAST_KINDS},
                   "fast_left": fst["left"], "hifz": [SURAHS[r["surah"] - 1][0] for r in hz],
                   "habits": [{"title": x["title"], "count": x["count"], "need": x["need"], "unit": x["unit"],
                               "pct": round(min(100, x["count"] * 100 / x["need"])), "met": x["met"], "slots": x["slots"]} for x in habits]}
    # kitoblar
    bd = await book_daily(person)
    bm = {m: 0 for m in months}
    for k, v in bd.items():
        if d_iso(a) <= k <= d_iso(b):
            bm[int(k[5:7])] = bm.get(int(k[5:7]), 0) + v
    fin = await db.fetch("SELECT id, title, author, pages, rating, finished FROM books WHERE user_id=? AND finished BETWEEN ? AND ? ORDER BY finished",
                         person, d_iso(a), d_iso(b))
    qt = await db.fetch("SELECT q.text, q.page, b.title, b.rating FROM book_quotes q JOIN books b ON b.id = q.book_id WHERE b.user_id=? "
                        "AND q.created_at BETWEEN ? AND ? ORDER BY b.rating DESC, q.id", person, d_iso(a), d_iso(b) + " 23:59")
    rated = [r["rating"] for r in fin if r["rating"]]
    R["books"] = {"pages": sum(bm.values()), "by_month": [bm.get(m, 0) for m in months],
                  "finished": [{"title": r["title"], "author": r["author"] or "", "pages": r["pages"], "rating": r["rating"], "day": r["finished"]} for r in fin],
                  "avg_rating": round(sum(rated) / len(rated), 1) if rated else None, "quotes": len(qt),
                  "quote": {"text": qt[0]["text"], "page": qt[0]["page"], "title": qt[0]["title"]} if qt else None}
    # moliya (oilaviy; shaxsiy yashirin xarajatlar — faqat egasiga)
    ex = await expense_summary(a, b, viewer)
    em = {m: {c: 0 for c in EXP_CATS} for m in months}
    for r in ex["rows"]:
        mm = int(r["day"][5:7])
        if mm in em:
            em[mm][r["category"]] = em[mm].get(r["category"], 0) + r["amount"]
    mtot = {m: sum(em[m].values()) for m in months}
    used = [m for m in months if mtot[m]]
    cfg = await budget_cfg()
    lim = cfg["month"].get("total")
    R["money"] = {"total": ex["total"], "count": ex["count"], "by_cat": ex["by_cat"],
                  "by_month": [[em[m][c] for c in EXP_CATS] for m in months], "month_tot": [mtot[m] for m in months],
                  "avg": round(sum(mtot[m] for m in used) / len(used)) if used else 0,
                  "max_m": max(used, key=lambda m: mtot[m]) if used else None, "min_m": min(used, key=lambda m: mtot[m]) if used else None,
                  "areas": [{"name": x["name"], "amount": x["amount"], "share": x["share"], "n": x["n"]} for x in ex["by_area"] if x["amount"]][:8],
                  "top": [{"title": x["title"], "amount": x["amount"], "n": x["n"]} for x in ex["top"]],
                  "limit": lim, "limit_kept": sum(1 for m in used if lim and mtot[m] <= lim) if lim else None, "months_used": len(used)}
    # ish — faqat egasining o'z hisobotida
    R["work"] = None
    if own and person in FAMILY_IDS:
        wt = await db.fetch("SELECT id, project, status, done_at, created_at FROM work_tasks WHERE user_id=?", person)
        proj = {r["id"]: (r["project"] or "Loyihasiz") for r in wt}
        wf = await db.fetch("SELECT day, minutes, task_id FROM work_focus WHERE user_id=? AND day BETWEEN ? AND ?", person, d_iso(a), d_iso(b))
        fm = {m: 0 for m in months}
        bp: dict = {}
        for r in wf:
            fm[int(r["day"][5:7])] = fm.get(int(r["day"][5:7]), 0) + r["minutes"]
            p_ = proj.get(r["task_id"], "Loyihasiz")
            bp[p_] = bp.get(p_, 0) + r["minutes"]
        done_y = [r for r in wt if r["status"] == "done" and (r["done_at"] or "")[:4] == str(y)]
        notes = await db.fetchrow("SELECT COUNT(*) AS n FROM work_notes WHERE user_id=? AND day BETWEEN ? AND ?", person, d_iso(a), d_iso(b))
        if wt or wf:
            R["work"] = {"done": len(done_y), "created": sum(1 for r in wt if (r["created_at"] or "")[:4] == str(y)),
                         "minutes": sum(fm.values()), "by_month": [round(fm.get(m, 0) / 60, 1) for m in months],
                         "projects": sorted(([k, round(v / 60, 1)] for k, v in bp.items()), key=lambda x: -x[1])[:8],
                         "sessions": len(wf), "notes": notes["n"] if notes else 0}
    R["insights"] = _insights(R)
    return R


def _insights(R) -> list:
    out = []
    ms = R["months"]
    sc = [(x["m"], x["me"]) for x in R["index"] if x["me"] is not None]
    if sc:
        bm = max(sc, key=lambda x: x[1])
        out.append(f"Eng kuchli oy — {MONTHS_T[bm[0]]}: shaxsiy indeks {bm[1]} ball.")
    tb = [v for v in R["tasks"]["by_month"] if v is not None]
    if R["tasks"]["rate"] is not None:
        s = f"Vazifalarning {R['tasks']['rate']}% bajarildi"
        if len(tb) >= 6:
            ch = round(sum(tb[-3:]) / 3 - sum(tb[-6:-3]) / 3)
            if abs(ch) >= 5:
                s += f"; so‘nggi 3 oyda {abs(ch)} punktga {'oshdi' if ch > 0 else 'pasaydi'}"
        out.append(s + ".")
    hs = R["heat"]["summary"]
    if hs["best"] >= 3:
        out.append(f"Eng uzun to‘liq kunlar seriyasi — {hs['best']} kun; jami {hs['full']} ta to‘liq kun.")
    sp = R["spirit"]
    if sp["prayer_rate"] is not None:
        out.append(f"Namozlarning {sp['prayer_rate']}% o‘z vaqtida o‘qildi ({nf_(sp['prayers_ok'])} ta).")
    if sp["qazo_read"]:
        out.append(f"Yil davomida {nf_(sp['qazo_read'])} ta qazo namoz o‘qildi; {nf_(sp['qazo_left'])} ta qoldi.")
    bk = R["books"]
    if bk["finished"]:
        best = max(bk["finished"], key=lambda x: x["rating"] or 0)
        out.append(f"{len(bk['finished'])} ta kitob tugatildi, {nf_(bk['pages'])} bet o‘qildi"
                   + (f"; eng yuqori baho — «{best['title']}»." if best["rating"] else "."))
    elif bk["pages"]:
        out.append(f"{nf_(bk['pages'])} bet kitob o‘qildi.")
    mo = R["money"]
    if mo["total"]:
        if mo["areas"]:
            out.append(f"Xarajatlarning {round(mo['areas'][0]['share'])}% — {mo['areas'][0]['name']}.")
        x = mo["by_cat"].get("xohish", 0)
        out.append(f"Oylik o‘rtacha xarajat {_money_s(mo['avg'])} so‘m; xohishlar ulushi {round(x * 100 / mo['total'])}%.")
        if mo["limit_kept"] is not None:
            out.append(f"Oylik limit {mo['months_used']} oydan {mo['limit_kept']} tasida saqlandi.")
    w = R["work"]
    if w and w["minutes"]:
        out.append(f"Ishda {round(w['minutes'] / 60)} soat chuqur fokus, {w['done']} ta ish yakunlandi.")
    return out[:8]


class _Pdf:
    W, H, M = 595.28, 841.89, 44
    INK, MUTE, FAINT = (0.11, 0.15, 0.18), (0.42, 0.45, 0.48), (0.62, 0.64, 0.66)
    RULE, TILE = (0.88, 0.86, 0.82), (0.965, 0.955, 0.935)
    ACC, ACC2, ACC3, RED = (0.16, 0.42, 0.32), (0.78, 0.55, 0.22), (0.55, 0.70, 0.62), (0.73, 0.28, 0.22)
    HEAT = {-1: (0.86, 0.89, 0.93), 0: (0.93, 0.92, 0.89), 1: (0.80, 0.88, 0.83), 2: (0.56, 0.75, 0.64), 3: (0.27, 0.55, 0.42), 4: (0.13, 0.36, 0.27)}

    def __init__(s, title, foot):
        from reportlab.pdfgen import canvas
        import io as _io
        s.buf = _io.BytesIO()
        s.c = canvas.Canvas(s.buf, pagesize=(s.W, s.H), pageCompression=1)
        s.c.setTitle(title)
        s.c.setAuthor("Oilaviy reja")
        s.f = _reg_fonts()
        s.page, s.foot, s.y = 0, foot, 0
        s.CW = s.W - 2 * s.M

    def col(s, c):
        s.c.setFillColorRGB(*c)

    def txt(s, x, y, t, size=10, font="R", color=None, align="l"):
        s.c.setFont(s.f[font], size)
        s.col(color or s.INK)
        t = str(t)
        if align == "r":
            s.c.drawRightString(x, y, t)
        elif align == "c":
            s.c.drawCentredString(x, y, t)
        else:
            s.c.drawString(x, y, t)

    def tw(s, t, size, font="R"):
        from reportlab.pdfbase.pdfmetrics import stringWidth
        return stringWidth(str(t), s.f[font], size)

    def fit(s, t, width, size, font="R"):
        t = str(t)
        if s.tw(t, size, font) <= width:
            return t
        while t and s.tw(t + "…", size, font) > width:
            t = t[:-1]
        return t + "…"

    def wrap(s, t, width, size, font="R"):
        from reportlab.lib.utils import simpleSplit
        return simpleSplit(str(t), s.f[font], size, width)

    def new(s, kicker, heading):
        if s.page:
            s._footer()
            s.c.showPage()
        s.page += 1
        s.col(s.ACC)
        s.c.rect(0, s.H - 6, s.W, 6, stroke=0, fill=1)
        s.txt(s.M, s.H - s.M - 2, kicker.upper(), 8, "B", s.ACC)
        s.txt(s.M, s.H - s.M - 28, heading, 22, "D")
        s.y = s.H - s.M - 46

    def _footer(s):
        s.c.setStrokeColorRGB(*s.RULE)
        s.c.setLineWidth(0.6)
        s.c.line(s.M, 34, s.W - s.M, 34)
        s.txt(s.M, 22, s.foot, 7.5, "R", s.FAINT)
        s.txt(s.W - s.M, 22, str(s.page), 7.5, "M", s.MUTE, "r")

    def done(s) -> bytes:
        s._footer()
        s.c.save()
        return s.buf.getvalue()

    def need(s, h, kicker, heading):
        if s.y - h < 50:
            s.new(kicker, heading)

    def section(s, t, sub=None):
        s.y -= 14
        s.txt(s.M, s.y - 12, t, 13, "D")
        if sub:
            s.txt(s.W - s.M, s.y - 11, sub, 8.5, "R", s.MUTE, "r")
        s.y -= 20
        s.c.setStrokeColorRGB(*s.RULE)
        s.c.setLineWidth(0.6)
        s.c.line(s.M, s.y, s.W - s.M, s.y)
        s.y -= 10

    def para(s, t, size=9.5, color=None, font="R", lead=1.45, x=None, width=None):
        x = s.M if x is None else x
        for ln in s.wrap(t, width or s.CW, size, font):
            s.txt(x, s.y - size, ln, size, font, color)
            s.y -= size * lead

    def kpis(s, items, cols=3, h=58):
        gap = 8
        w = (s.CW - gap * (cols - 1)) / cols
        rows = (len(items) + cols - 1) // cols
        for i, (val, lbl, sub) in enumerate(items):
            r_, c_ = divmod(i, cols)
            x = s.M + c_ * (w + gap)
            y = s.y - (r_ + 1) * h - r_ * gap
            s.col(s.TILE)
            s.c.roundRect(x, y, w, h, 7, stroke=0, fill=1)
            s.txt(x + 12, y + h - 26, s.fit(val, w - 24, 19, "B"), 19, "B")
            s.txt(x + 12, y + h - 40, s.fit(lbl, w - 24, 8.5, "M"), 8.5, "M", s.MUTE)
            if sub:
                s.txt(x + 12, y + 9, s.fit(sub, w - 24, 7.5), 7.5, "R", s.FAINT)
        s.y -= rows * h + (rows - 1) * gap + 6

    def bars(s, labels, series, colors, h=118, names=None, fmt=lambda v: str(round(v)), maxv=None, ref=None, ref_label=None):
        """Oyma-oy ustunlar: series = [[v...], ...] (None — ma'lumot yo'q). Bir nechta seriya — yonma-yon; stacked=True emas."""
        x0, top = s.M + 26, s.y - 6
        if names:
            lx = s.M
            for nm_, c in zip(names, colors):
                s.col(c)
                s.c.roundRect(lx, top - 7, 8, 8, 2, stroke=0, fill=1)
                s.txt(lx + 12, top - 6, nm_, 8, "R", s.MUTE)
                lx += s.tw(nm_, 8) + 28
            top -= 16
        y0 = top - h
        vals = [v for sr in series for v in sr if v is not None]
        mx = maxv or (max(vals) if vals else 1) or 1
        if ref:
            mx = max(mx, ref)
        mx = _nice(mx)
        s.c.setLineWidth(0.5)
        for i in range(5):
            gy = y0 + h * i / 4
            s.c.setStrokeColorRGB(*s.RULE)
            s.c.line(x0, gy, s.W - s.M, gy)
            s.txt(x0 - 5, gy - 2.5, fmt(mx * i / 4), 6.5, "R", s.FAINT, "r")
        n = len(labels)
        slot = (s.W - s.M - x0) / max(n, 1)
        k = len(series)
        bw = min(26, slot * 0.62) / k
        for i, lb in enumerate(labels):
            cx = x0 + slot * i + slot / 2
            for j, sr in enumerate(series):
                v = sr[i]
                if v is None:
                    continue
                bh = max(0.0, h * v / mx)
                bx = cx - bw * k / 2 + j * bw
                s.col(colors[j])
                if bh > 0:
                    s.c.roundRect(bx + 0.6, y0, bw - 1.2, bh, min(2.5, bh / 2, bw / 3), stroke=0, fill=1)
                if k == 1 and n <= 12 and v:
                    s.txt(cx, y0 + bh + 3, fmt(v), 6.5, "M", s.MUTE, "c")
            s.txt(cx, y0 - 11, lb, 7.5, "R", s.MUTE, "c")
        if ref:
            ry = y0 + h * ref / mx
            s.c.setStrokeColorRGB(*s.RED)
            s.c.setDash(3, 2)
            s.c.line(x0, ry, s.W - s.M, ry)
            s.c.setDash()
            if ref_label:
                s.txt(s.W - s.M, ry + 3, ref_label, 6.5, "M", s.RED, "r")
        s.y = y0 - 22

    def stacked(s, labels, series, colors, names, h=118, fmt=lambda v: str(round(v))):
        x0, top = s.M + 30, s.y - 6
        lx = s.M
        for nm_, c in zip(names, colors):
            s.col(c)
            s.c.roundRect(lx, top - 7, 8, 8, 2, stroke=0, fill=1)
            s.txt(lx + 12, top - 6, nm_, 8, "R", s.MUTE)
            lx += s.tw(nm_, 8) + 28
        top -= 16
        y0 = top - h
        tots = [sum(x) for x in series]
        mx = _nice(max(tots) if tots and max(tots) else 1)
        s.c.setLineWidth(0.5)
        for i in range(5):
            gy = y0 + h * i / 4
            s.c.setStrokeColorRGB(*s.RULE)
            s.c.line(x0, gy, s.W - s.M, gy)
            s.txt(x0 - 5, gy - 2.5, fmt(mx * i / 4), 6.5, "R", s.FAINT, "r")
        n = len(labels)
        slot = (s.W - s.M - x0) / max(n, 1)
        bw = min(24, slot * 0.6)
        for i, lb in enumerate(labels):
            cx = x0 + slot * i + slot / 2
            yy = y0
            for j, v in enumerate(series[i]):
                if not v:
                    continue
                bh = h * v / mx
                s.col(colors[j])
                s.c.rect(cx - bw / 2, yy, bw, bh, stroke=0, fill=1)
                yy += bh
            if tots[i]:
                s.txt(cx, yy + 3, fmt(tots[i]), 6.5, "M", s.MUTE, "c")
            s.txt(cx, y0 - 11, lb, 7.5, "R", s.MUTE, "c")
        s.y = y0 - 22

    def hbars(s, rows, color=None, lw=150, vw=92):
        """rows = [(nom, qiymat, matn)] — gorizontal ulushlar."""
        mx = max((r[1] for r in rows), default=0) or 1
        bx = s.M + lw
        bwid = s.CW - lw - vw
        for nm_, v, vt in rows:
            s.txt(s.M, s.y - 10, s.fit(nm_, lw - 8, 9), 9)
            s.col(s.TILE)
            s.c.roundRect(bx, s.y - 12, bwid, 9, 3, stroke=0, fill=1)
            s.col(color or s.ACC)
            if v > 0:
                s.c.roundRect(bx, s.y - 12, max(4, bwid * v / mx), 9, 3, stroke=0, fill=1)
            s.txt(s.W - s.M, s.y - 10, vt, 8.5, "M", s.INK, "r")
            s.y -= 18
        s.y -= 4

    def table(s, heads, rows, widths, aligns=None, size=8.8):
        aligns = aligns or ["l"] * len(heads)
        xs = [s.M]
        for w in widths[:-1]:
            xs.append(xs[-1] + w)
        def _row(vals, font, color):
            for x, w, v, al in zip(xs, widths, vals, aligns):
                v = s.fit(v, w - 8, size, font)
                s.txt(x + w - 4 if al == "r" else x + w / 2 if al == "c" else x, s.y - 11, v, size, font, color, al)
        _row(heads, "M", s.MUTE)
        s.y -= 16
        s.c.setStrokeColorRGB(*s.RULE)
        for r in rows:
            s.c.line(s.M, s.y + 1, s.W - s.M, s.y + 1)
            _row(r, "R", s.INK)
            s.y -= 17
        s.y -= 4

    def dots(s, x, y, n, of=5):
        for i in range(of):
            s.col(s.ACC2 if i < (n or 0) else s.RULE)
            s.c.circle(x + i * 9, y, 3, stroke=0, fill=1)

    def heat(s, days, year):
        cell, gap, lx = 13.2, 2.4, s.M + 28
        by = {x[0]: x[1] for x in days}
        top = s.y - 4
        for m in range(1, 13):
            yy = top - m * (cell + gap)
            s.txt(s.M, yy + 3.5, REP_MON[m], 7.5, "M", s.MUTE)
            nd = (date(year + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).day
            for dd in range(1, nd + 1):
                k = f"{year}-{m:02d}-{dd:02d}"
                lv = by.get(k)
                s.col(s.HEAT[lv] if lv is not None else (0.975, 0.97, 0.96))
                s.c.roundRect(lx + (dd - 1) * (cell + gap), yy, cell, cell, 2.2, stroke=0, fill=1)
        for dd in (1, 5, 10, 15, 20, 25, 31):
            s.txt(lx + (dd - 1) * (cell + gap) + cell / 2, top - 13 * (cell + gap) + 4, str(dd), 6.5, "R", s.FAINT, "c")
        s.y = top - 13 * (cell + gap) - 8
        lx2 = s.M
        for lv, nm_ in ((0, "bo‘sh"), (1, "boshlangan"), (2, "yarmidan ko‘p"), (3, "to‘liq"), (4, "a’lo"), (-1, "uzrli")):
            s.col(s.HEAT[lv])
            s.c.roundRect(lx2, s.y - 9, 9, 9, 2, stroke=0, fill=1)
            s.txt(lx2 + 13, s.y - 8, nm_, 7.5, "R", s.MUTE)
            lx2 += s.tw(nm_, 7.5) + 30
        s.y -= 22


def _nice(v):
    import math
    if v <= 0:
        return 1
    e = 10 ** math.floor(math.log10(v))
    for k in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if v <= k * e:
            return k * e
    return 10 * e


def _pct_fmt(v):
    return f"{round(v)}%"


def render_year_pdf(R) -> bytes:
    y = R["year"]
    P = _Pdf(f"{y}-yil yakuni — {R['name']}", f"Oilaviy reja · {y}-yil yakuni · {R['name']} · tayyorlandi {R['made']}")
    ms = R["months"]
    lab = [REP_MON[m] for m in ms]
    rng = f"{uz_day(d_parse(R['from']))} – {uz_day(d_parse(R['to']))} {y}"
    # 1 — muqova va qisqa xulosa
    P.page = 1
    P.col(P.ACC)
    P.c.rect(0, P.H - 230, P.W, 230, stroke=0, fill=1)
    P.txt(P.M, P.H - 62, "OILAVIY REJA · YILLIK HISOBOT", 8.5, "B", (0.80, 0.90, 0.85))
    P.txt(P.M - 3, P.H - 150, str(y), 84, "D", (1, 1, 1))
    P.txt(P.M, P.H - 182, f"Yil yakuni — {R['name']}", 18, "M", (1, 1, 1))
    P.txt(P.M, P.H - 202, rng + (" · yil hali tugamagan" if R["partial"] else ""), 9.5, "R", (0.80, 0.90, 0.85))
    P.y = P.H - 252
    tk, sp, bk, mo, w = R["tasks"], R["spirit"], R["books"], R["money"], R["work"]
    sc = [x["me"] for x in R["index"] if x["me"] is not None]
    fam = [x["family"] for x in R["index"] if x["family"] is not None]
    k = [(f"{round(sum(sc) / len(sc))}" if sc else "—", "Shaxsiy indeks", f"oila: {round(sum(fam) / len(fam))}" if fam else "o‘rtacha, 100 ball"),
         (f"{tk['rate']}%" if tk["rate"] is not None else "—", "Vazifalar bajarildi", f"{nf_(tk['done'])} / {nf_(tk['total'])}"),
         (f"{sp['prayer_rate']}%" if sp["prayer_rate"] is not None else "—", "Namoz o‘z vaqtida", f"{nf_(sp['prayers_ok'])} ta"),
         (nf_(sp["quran"]), "Qur’on, bet", f"qazo namoz: {nf_(sp['qazo_read'])} ta"),
         (str(len(bk["finished"])), "Kitob tugatildi", f"{nf_(bk['pages'])} bet o‘qildi"),
         (_money_s(mo["total"]), "Xarajat, so‘m", f"oyiga o‘rtacha {_money_s(mo['avg'])}")]
    P.kpis(k)
    P.section("Asosiy xulosalar")
    for t_ in R["insights"] or ["Ma’lumotlar yig‘ilgani sari bu yerda yil xulosalari paydo bo‘ladi."]:
        P.col(P.ACC)
        P.c.circle(P.M + 3, P.y - 6.5, 2.2, stroke=0, fill=1)
        P.para(t_, 9.5, x=P.M + 12, width=P.CW - 12)
        P.y -= 2
    if any(x["me"] is not None for x in R["index"]):
        P.need(190, "Umumiy ko‘rinish", "Indeks")
        P.section("Oilaviy indeks oyma-oy", "vazifalar · ruhiyat · kitob · moliya — 100 ball")
        P.bars(lab, [[x["me"] for x in R["index"]], [x["family"] for x in R["index"]]], [P.ACC, P.ACC3],
               names=[R["name"], "Oila"], maxv=100, h=110)
    # 2 — faollik va vazifalar
    P.new("Intizom", "Faollik va vazifalar")
    hs = R["heat"]["summary"]
    P.kpis([(str(hs["active"]), "Faol kunlar", f"{hs['n']} kundan"), (str(hs["full"]), "To‘liq bajarilgan kun", "barcha me’yorlar"),
            (f"{hs['best']} kun", "Eng uzun seriya", f"hozirgi: {hs['streak']} kun")])
    P.section("Yil kalendari", "har kun: vazifalar, me’yorlar va odatlar")
    P.heat(R["heat"]["days"], y)
    if tk["total"]:
        P.need(170, "Intizom", "Vazifalar")
        P.section("Vazifalar bajarilishi", f"{nf_(tk['done'])} / {nf_(tk['total'])}")
        P.bars(lab, [tk["by_month"]], [P.ACC], fmt=_pct_fmt, maxv=100, h=96)
    if tk["missed"]:
        P.need(30 + 17 * len(tk["missed"]), "Intizom", "Vazifalar")
        P.section("Ko‘p qoldirilgan vazifalar")
        P.table(["Vazifa", "Necha marta"], [[x["title"], f"{x['n']} marta"] for x in tk["missed"]], [P.CW - 90, 90], ["l", "r"])
    if R["goals"]["total"]:
        P.need(60, "Intizom", "Maqsadlar")
        P.section("Maqsadlar", f"{len(R['goals']['reached'])} / {R['goals']['total']} bajarildi")
        if R["goals"]["reached"]:
            P.para(" · ".join(R["goals"]["reached"][:14]), 9.5)
    # 3 — ruhiyat
    has_sp = sp["prayers_all"] or sp["quran"] or sp["qazo_read"] or any(sp["fasts"].values()) or sp["habits"] or sp["hifz"]
    if has_sp:
        P.new("Ruhiyat", "Ibodat va odatlar")
        P.kpis([(f"{sp['prayer_rate']}%" if sp["prayer_rate"] is not None else "—", "Namoz o‘z vaqtida", f"{nf_(sp['prayers_ok'])} / {nf_(sp['prayers_all'])}"),
                (nf_(sp["qazo_read"]), "Qazo namoz o‘qildi", f"qoldi: {nf_(sp['qazo_left'])} ta"),
                (nf_(sp["quran"]), "Qur’on, bet", f"{round(sp['quran'] / 20, 1)} pora".replace(".", ",")),
                (str(sum(sp["fasts"].values())), "Ro‘za tutildi", f"qazo ro‘za qoldi: {sp['fast_left']}"),
                (str(len(sp["hifz"])), "Sura yodlandi", ", ".join(sp["hifz"][:3])),
                (str(len(sp["habits"])), "Kuzatilgan odat", "me’yor bo‘yicha")])
        if sp["prayers_all"]:
            P.need(160, "Ruhiyat", "Namoz")
            P.section("Namozlar o‘z vaqtida", "oyma-oy, %")
            P.bars(lab, [sp["prayer_by_month"]], [P.ACC], fmt=_pct_fmt, maxv=100, h=90)
        if sp["quran"]:
            P.need(160, "Ruhiyat", "Qur’on")
            P.section("Qur’on tilovati", "oyma-oy, bet")
            P.bars(lab, [sp["quran_by_month"]], [P.ACC2], h=90)
        fr = [(FAST_KINDS[k_], v, f"{v} kun") for k_, v in sp["fasts"].items() if v]
        if fr:
            P.need(40 + 18 * len(fr), "Ruhiyat", "Ro‘za")
            P.section("Ro‘zalar")
            P.hbars(fr, P.ACC2)
        if sp["habits"]:
            P.need(40 + 17 * min(12, len(sp["habits"])), "Ruhiyat", "Odatlar")
            P.section("Me’yor va odatlar", "bajarildi / kerak")
            P.table(["Odat", "Bajarildi", "Kerak", "Me’yor kunlari", "%"],
                    [[h["title"], f"{nf_(h['count'])} {h['unit']}".strip(), nf_(h["need"]), f"{h['met']} / {h['slots']}", f"{h['pct']}%"]
                     for h in sp["habits"][:12]], [P.CW - 280, 80, 70, 80, 50], ["l", "r", "r", "r", "r"])
    # 4 — kitoblar
    if bk["pages"] or bk["finished"]:
        P.new("Kitob", "O‘qilgan kitoblar")
        P.kpis([(str(len(bk["finished"])), "Kitob tugatildi", ""), (nf_(bk["pages"]), "Bet o‘qildi", f"kuniga o‘rtacha {round(bk['pages'] / max(1, hs['n']))}"),
                (str(bk["avg_rating"] or "—").replace(".", ","), "O‘rtacha baho", f"iqtiboslar: {bk['quotes']}")])
        P.section("Betlar oyma-oy")
        P.bars(lab, [bk["by_month"]], [P.ACC2], h=90)
        if bk["finished"]:
            P.need(40 + 17 * len(bk["finished"][:20]), "Kitob", "Tugatilgan kitoblar")
            P.section("Tugatilgan kitoblar")
            x_r = P.M + P.CW - 46
            heads, rows = ["Kitob", "Muallif", "Bet", "Tugatildi", ""], []
            for b_ in bk["finished"][:20]:
                rows.append([b_["title"], b_["author"], nf_(b_["pages"]) if b_["pages"] else "", uz_day(d_parse(b_["day"])), ""])
            y_before = P.y
            P.table(heads, rows, [P.CW - 300, 120, 50, 80, 50], ["l", "l", "r", "r", "l"])
            yy = y_before - 16
            for b_ in bk["finished"][:20]:
                if b_["rating"]:
                    P.dots(x_r + 6, yy - 8, b_["rating"])
                yy -= 17
        if bk["quote"]:
            q = bk["quote"]
            lines = P.wrap(f"«{q['text']}»", P.CW - 36, 11, "R")[:7]
            hq = 30 + 16 * len(lines)
            P.need(hq + 30, "Kitob", "Iqtibos")
            P.y -= 12
            P.col(P.TILE)
            P.c.roundRect(P.M, P.y - hq, P.CW, hq, 8, stroke=0, fill=1)
            P.col(P.ACC2)
            P.c.rect(P.M, P.y - hq, 3, hq, stroke=0, fill=1)
            yy = P.y - 22
            for ln in lines:
                P.txt(P.M + 18, yy, ln, 11, "R")
                yy -= 16
            P.txt(P.M + 18, yy - 2, f"— {q['title']}" + (f", {q['page']}-bet" if q["page"] else ""), 8.5, "M", P.MUTE)
            P.y -= hq + 8
    # 5 — moliya
    if mo["total"]:
        P.new("Moliya", "Oila xarajatlari")
        mx_ = f"{MONTHS_T[mo['max_m']]}: {_money_s(mo['month_tot'][ms.index(mo['max_m'])])}" if mo["max_m"] else ""
        mn_ = f"{MONTHS_T[mo['min_m']]}: {_money_s(mo['month_tot'][ms.index(mo['min_m'])])}" if mo["min_m"] else ""
        tot_ = mo["total"] or 1
        P.kpis([(_money_s(mo["total"]), "Jami, so‘m", f"{nf_(mo['count'])} ta xarajat"), (_money_s(mo["avg"]), "Oylik o‘rtacha", f"eng ko‘p — {mx_}"),
                (f"{round(mo['by_cat'].get('xohish', 0) * 100 / tot_)}%", "Xohishlar ulushi", f"eng kam oy — {mn_}"),
                (f"{round(mo['by_cat'].get('zarur', 0) * 100 / tot_)}%", "Zarur xarajatlar", ""),
                (f"{round(mo['by_cat'].get('ehtiyoj', 0) * 100 / tot_)}%", "Ehtiyojlar", ""),
                (f"{mo['limit_kept']} / {mo['months_used']}" if mo["limit_kept"] is not None else "—", "Limit saqlangan oylar",
                 f"limit: {_money_s(mo['limit'])}" if mo["limit"] else "limit qo‘yilmagan")])
        P.section("Xarajatlar oyma-oy", "so‘m")
        P.stacked(lab, mo["by_month"], [P.ACC, P.ACC3, P.ACC2], [EXP_CATS[c] for c in EXP_CATS], h=110, fmt=_money_s)
        if mo["areas"]:
            P.need(40 + 18 * len(mo["areas"]), "Moliya", "Sohalar")
            P.section("Sohalar bo‘yicha")
            P.hbars([(a_["name"], a_["amount"], f"{_money_s(a_['amount'])} · {round(a_['share'])}%") for a_ in mo["areas"]], P.ACC, vw=110)
        if mo["top"]:
            P.need(40 + 17 * len(mo["top"]), "Moliya", "Eng katta xarajatlar")
            P.section("Eng katta xarajat moddalari")
            P.table(["Nima", "Necha marta", "Summa, so‘m"], [[t_["title"], f"{t_['n']}", nf_(t_["amount"])] for t_ in mo["top"]],
                    [P.CW - 200, 80, 120], ["l", "r", "r"])
    # 6 — ish (faqat egasiga)
    if w:
        P.new("Ish · faqat Sizga", "Ish va fokus")
        P.kpis([(f"{round(w['minutes'] / 60)} soat", "Chuqur fokus", f"{w['sessions']} ta seans"), (str(w["done"]), "Ish yakunlandi", f"yangi qo‘shilgan: {w['created']}"),
                (str(w["notes"]), "Ish kundaligi", "yozilgan kunlar")])
        if w["minutes"]:
            P.section("Fokus soatlari oyma-oy")
            P.bars(lab, [w["by_month"]], [P.ACC], h=90, fmt=lambda v: f"{v:g}" if isinstance(v, float) and v != int(v) else str(round(v)))
        if w["projects"]:
            P.need(40 + 18 * len(w["projects"]), "Ish", "Loyihalar")
            P.section("Loyihalar bo‘yicha vaqt")
            P.hbars([(p_[0], p_[1], f"{p_[1]:g} soat") for p_ in w["projects"]], P.ACC)
        P.y -= 6
        P.para("Bu bo‘lim faqat Sizning hisobotingizda chiqadi — Menejer va turmush o‘rtog‘ingiz ko‘rmaydi.", 8, P.FAINT)
    return P.done()


async def build_year_pdf(viewer, person, y) -> tuple:
    R = await year_report(viewer, person, y)
    await ensure_pdf_fonts()
    data = await asyncio.to_thread(render_year_pdf, R)
    return data, R


async def send_year_report(bot: Bot, viewer, person, y, caption=None):
    from aiogram.types import BufferedInputFile
    data, R = await build_year_pdf(viewer, person, y)
    fn = f"{y}-yil-yakuni-{re.sub(r'[^A-Za-z0-9]+', '-', R['name']).strip('-').lower() or 'hisobot'}.pdf"
    await bot.send_document(viewer, BufferedInputFile(data, filename=fn),
                            caption=caption or f"📕 <b>{y}-yil yakuni</b> — {esc(R['name'])}" + (" (yil hali tugamagan)" if R["partial"] else ""))
    return R


@api
async def f_report(request, body):
    """{year, user?} — yillik hisobot PDF Telegram chatiga yuboriladi. GET — mavjud yillar."""
    uid = request["uid"]
    if request.method == "GET":
        first = await first_data_day()
        return {"years": list(range(today().year, first.year - 1, -1)), "can_others": is_manager(uid)}
    person = _person(uid, body.get("user"))
    if person != uid and not is_manager(uid):
        raise FamError("Turmush o‘rtog‘ingizning hisobotini faqat Menejer oladi.", 403)
    bot = request.app.get("fam_bot")
    if not bot:
        raise FamError("Bot ulanmagan.", 503)
    y = _pint(body.get("year"), "Yil", 2000, 2100, today().year)
    R = await send_year_report(bot, uid, person, y)
    return {"ok": True, "partial": R["partial"]}


SW_JS = """const C = "oila-v9";
self.addEventListener("install", e => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== C).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", e => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== "GET") return;
  const page = u.origin === location.origin && u.pathname === "/oila", tgjs = u.hostname === "telegram.org" && u.pathname.endsWith("telegram-web-app.js");
  if (!page && !tgjs) return;
  const key = page ? "/oila" : r.url;
  e.respondWith(fetch(r).then(res => { if (res.ok || res.type === "opaque") { const c = res.clone(); caches.open(C).then(x => x.put(key, c)); } return res; })
    .catch(() => caches.match(key).then(m => m || Response.error())));
});
"""


async def sw_js(request):
    return web.Response(text=SW_JS, content_type="application/javascript", headers={"Cache-Control": "no-cache"})


def work_kb(wid: int, snooze: bool = True):
    row = [InlineKeyboardButton(text="✅ Bajarildi", callback_data=f"wk:d:{wid}")]
    if snooze:
        row.append(InlineKeyboardButton(text="⏰ +1 soat", callback_data=f"wk:h:{wid}"))
    row.append(InlineKeyboardButton(text="📅 Ertaga", callback_data=f"wk:t:{wid}"))
    return app_kb(row, f"work-{wid}")


async def tick_v11(bot: Bot, n: datetime):
    """💼 Uy (shaxsiy) ishlari — faqat egasiga (🏫 maktab ishlarini maktab boti eslatadi):
    soatli: 1 kun oldin, 1 soat oldin, aynan vaqtida (✅ / +1 soat / ertaga); soatsiz: o'sha kuni 18:00 da «Qildingizmi?»;
    bajarilmasa — ertasi 09:00 da yana so'raladi. Har eslatma bir marta (muddat o'zgarsa — yangi muddat uchun yana)."""
    if not (await notify_cfg())["worktime"]:
        return
    d, hm = n.date(), n.strftime("%H:%M")
    iso, tmr, yst = d_iso(d), d_iso(d + timedelta(days=1)), d_iso(d - timedelta(days=1))
    rows = await db.fetch("SELECT id, user_id, title, due, due_time, rem FROM work_tasks WHERE status != 'done' AND due BETWEEN ? AND ? "
                          "AND (scope IS NULL OR scope != 'school')", yst, d_iso(d + timedelta(days=31)))
    nn = n.replace(tzinfo=None)
    for r in rows:
        if r["user_id"] not in FAMILY_IDS:
            continue
        t, tag = r["due_time"], f"{r['id']}:{r['due']} {r['due_time'] or ''}"
        msg = None
        win = lambda at: at <= hm < _plus(at, REMIND_WINDOW)
        rem = _rem_list(r["rem"])
        if rem is not None:                                   # 🔔 o'zi tanlagan eslatmalar
            due = datetime.strptime(f"{r['due']} {t or '09:00'}", "%Y-%m-%d %H:%M")
            for o in rem:
                at = due - timedelta(minutes=o)
                if not at <= nn < at + timedelta(minutes=REMIND_WINDOW) or f"wr{o}:{tag}" in _sent:
                    continue
                when = f"{'bugun' if r['due'] == iso else 'ertaga' if r['due'] == tmr else uz_day(due.date())}{', soat ' + t if t else ''}"
                txt = ((f"💼 <b>Vaqti keldi — {t}</b>\n\n{esc(r['title'])}" if t else f"📅 <b>Bugun</b>\n\n💼 {esc(r['title'])}") if not o else
                       f"🔔 <b>Eslatma: {rem_label(o)} qoldi</b>\n\n💼 {esc(r['title'])}\n🗓 {when}")
                if await _notify(bot, r["user_id"], txt, work_kb(r["id"], not o and bool(t))):
                    await _mark(f"wr{o}:{tag}")
            if not t and r["due"] == iso and win("18:00"):
                msg = ("wq", f"❓ <b>Qildingizmi?</b>\n\n💼 {esc(r['title'])}\n🗓 bugun", work_kb(r["id"], False))
            elif r["due"] == yst and win("09:00"):
                msg = ("wy", f"❓ <b>Kechagi ish bajarildimi?</b>\n\n💼 {esc(r['title'])}", work_kb(r["id"], False))
        elif r["due"] not in (yst, iso, tmr):
            continue
        elif t:
            if r["due"] == tmr and win(t):
                msg = ("w1d", f"📅 <b>Ertaga, soat {t}</b>\n\n💼 {esc(r['title'])}", work_kb(r["id"], False))
            elif r["due"] == iso and _plus(t, -60) < t and win(_plus(t, -60)):
                msg = ("w1h", f"⏰ <b>1 soat qoldi</b> — soat {t}\n\n💼 {esc(r['title'])}", work_kb(r["id"], False))
            elif r["due"] == iso and win(t):
                msg = ("wt", f"💼 <b>Vaqti keldi — {t}</b>\n\n{esc(r['title'])}", work_kb(r["id"]))
        elif r["due"] == iso and win("18:00"):
            msg = ("wq", f"❓ <b>Qildingizmi?</b>\n\n💼 {esc(r['title'])}\n🗓 bugun", work_kb(r["id"], False))
        if not msg and r["due"] == yst and win("09:00"):
            msg = ("wy", f"❓ <b>Kechagi ish bajarildimi?</b>\n\n💼 {esc(r['title'])}", work_kb(r["id"], False))
        if not msg:
            continue
        k = f"{msg[0]}:{tag}"
        if k in _sent:
            continue
        if await _notify(bot, r["user_id"], msg[1], msg[2]):
            await _mark(k)


@router.callback_query(F.data.startswith("wk:"))
async def cb_work(call: CallbackQuery):
    _p, a, i = (call.data.split(":") + ["", ""])[:3]
    uid = call.from_user.id
    r = await db.fetchrow("SELECT * FROM work_tasks WHERE id=?", int(i)) if i.isdigit() else None
    if not r or r["user_id"] != uid:
        await call.answer("Ish topilmadi.", show_alert=True)
        return
    if r["status"] == "done" and a != "d":
        await call.answer("Bu ish allaqachon bajarilgan.", show_alert=True)
        return
    if a == "d":
        if r["status"] != "done":
            await f_work_save.inner({"uid": uid}, {"id": r["id"], "status": "done"})
        lbl, txt = "✅ Bajarildi", "Bajarildi! 👍"
    elif a == "t":
        nd = d_iso(today() + timedelta(days=1))
        await db.execute("UPDATE work_tasks SET due=? WHERE id=?", nd, r["id"])
        lbl, txt = "📅 Ertaga ko‘chirildi", "Ertaga ko‘chirildi"
    elif a == "h":
        nt = (now() + timedelta(hours=1)).strftime("%H:%M")
        await db.execute("UPDATE work_tasks SET due=?, due_time=? WHERE id=?", d_iso(today()), nt, r["id"])
        lbl, txt = f"⏰ {nt} da yana eslataman", f"{nt} da yana eslataman"
    else:
        await call.answer()
        return
    await call.answer(txt)
    try:
        await call.message.edit_reply_markup(reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=lbl, callback_data="wk:x:0")]]))
    except Exception:
        pass


async def tick_v9(bot: Bot, n: datetime):
    """1-yanvar: o'tgan yil hisoboti har a'zoga (Menejer yoqqan bo'lsa)."""
    d = n.date()
    if d.month != 1 or d.day != 1 or not (await notify_cfg())["yearly"]:
        return
    for uid in FAMILY_IDS:
        mo = (_members.get(uid) or {}).get("morning") or "07:00"
        k = f"yr:{uid}:{d.year - 1}"
        at = _plus(mo, 60)
        if k not in _sent and at <= n.strftime("%H:%M") < _plus(at, 240):
            await _mark(k)
            try:
                await send_year_report(bot, uid, uid, d.year - 1)
            except Exception:
                log.exception("Yillik hisobot yuborilmadi")


@router.message(Command("hisobot"), F.chat.type == ChatType.PRIVATE)
async def cmd_report(message: Message):
    uid = message.from_user.id
    if uid not in ALL_IDS:
        return
    parts = (message.text or "").split()
    y = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else today().year
    person = uid if uid in FAMILY_IDS else (FAMILY_IDS[0] if FAMILY_IDS else None)
    if person is None:
        return
    try:
        await send_year_report(message.bot, uid, person, y)
    except FamError as e:
        await message.answer(esc(str(e)))


# ============================ 10-versiya ============================
# ---------------------------- Kontaktlar: ustalar, shifokorlar, xizmatlar ----------------------------
CONTACT_GROUPS = (
    ("uy", "🔧", "Uy ta’miri va xizmat", (
        ("santexnik", "🚰", "Santexnik"), ("elektrik", "💡", "Elektrik"), ("gaz", "🔥", "Gaz ustasi"), ("konditsioner", "❄️", "Konditsioner va isitish"),
        ("texnika", "🧺", "Maishiy texnika ustasi"), ("duradgor", "🪚", "Duradgor, mebel ustasi"), ("boyoqchi", "🖌", "Bo‘yoqchi, suvoqchi"),
        ("plitkachi", "🧱", "Plitkachi"), ("payvandchi", "⚙️", "Payvandchi"), ("tom", "🏠", "Tom ustasi"), ("deraza", "🪟", "Eshik-deraza ustasi"),
        ("qulf", "🔑", "Qulf ustasi"), ("quruvchi", "🏗", "Quruvchi, brigada"), ("tozalash", "🧽", "Tozalash xizmati"), ("bogbon", "🌳", "Bog‘bon"),
        ("dezinfeksiya", "🪲", "Dezinfeksiya"))),
    ("avto", "🚗", "Avtomobil", (
        ("avtoservis", "🔩", "Avtoservis, motorist"), ("avtoelektrik", "🔋", "Avtoelektrik"), ("kuzov", "🎨", "Kuzovchi, bo‘yoqchi"),
        ("shina", "🛞", "Shinomontaj"), ("moyka", "🚿", "Avtomoyka"), ("evakuator", "🚚", "Evakuator"), ("ehtiyot", "🧰", "Ehtiyot qismlar"),
        ("gazballon", "🛢", "Gaz ballon uskunasi"), ("haydovchi", "🚕", "Haydovchi, taksi"), ("avtomaktab", "🚦", "Avtomaktab instruktori"))),
    ("salomatlik", "🩺", "Salomatlik", (
        ("oilaviy", "👨‍⚕️", "Oilaviy shifokor"), ("pediatr", "🧒", "Pediatr"), ("stomatolog", "🦷", "Stomatolog"), ("ginekolog", "🤰", "Ginekolog"),
        ("kardiolog", "❤️", "Kardiolog"), ("nevrolog", "🧠", "Nevrolog"), ("lor", "👂", "LOR (quloq, burun, tomoq)"), ("okulist", "👁", "Okulist"),
        ("dermatolog", "🧴", "Dermatolog"), ("ortoped", "🦴", "Ortoped, travmatolog"), ("jarroh", "🏥", "Jarroh"), ("endokrinolog", "🩸", "Endokrinolog"),
        ("urolog", "🩻", "Urolog"), ("laboratoriya", "🧪", "Laboratoriya, tahlil"), ("dorixona", "💊", "Dorixona"), ("hamshira", "💉", "Hamshira (ukol, tomchi)"),
        ("massaj", "💆", "Massajchi"), ("psixolog", "🗣", "Psixolog"), ("veterinar", "🐾", "Veterinar"))),
    ("talim", "🎓", "Ta’lim", (
        ("repetitor", "📐", "Repetitor"), ("til", "🔤", "Til o‘qituvchisi"), ("quron", "📖", "Qur’on ustozi"), ("bogcha", "🧸", "Bog‘cha"),
        ("maktab", "🏫", "Maktab, o‘qituvchi"), ("oquv", "🏛", "O‘quv markazi"), ("sport", "⚽", "Sport murabbiyi"), ("musiqa", "🎵", "Musiqa, san’at"))),
    ("gozallik", "💇", "Go‘zallik va kiyim", (
        ("sartarosh", "💈", "Sartarosh"), ("salon", "💅", "Go‘zallik saloni"), ("tikuvchi", "🧵", "Tikuvchi"), ("kimyoviy", "👔", "Kimyoviy tozalash"),
        ("poyabzal", "👞", "Poyabzal ustasi"))),
    ("marosim", "🎉", "To‘y va marosimlar", (
        ("toyxona", "🏰", "To‘yxona, restoran"), ("oshpaz", "🍲", "Oshpaz"), ("fotograf", "📸", "Fotograf, videograf"), ("xonanda", "🎤", "Xonanda, sozanda"),
        ("boshlovchi", "🎙", "Boshlovchi"), ("gul", "💐", "Gul va bezatish"), ("tort", "🎂", "Tort, shirinlik"), ("ijara", "🪑", "Ijara (kiyim, jihoz)"),
        ("tadbir", "📋", "Tadbir tashkilotchisi"))),
    ("savdo", "🛒", "Savdo va yetkazish", (
        ("qassob", "🥩", "Qassob"), ("bozor", "🥕", "Bozor sotuvchisi"), ("novvoy", "🥖", "Novvoy"), ("sut", "🥛", "Sut mahsulotlari"),
        ("ulgurji", "📦", "Ulgurji do‘kon"), ("qurilish", "🪵", "Qurilish mollari"), ("kuryer", "🛵", "Kuryer, yetkazish"), ("yuk", "🚛", "Yuk tashish, ko‘chish"))),
    ("texno", "💻", "Texnologiya", (
        ("kompyuter", "🖥", "Kompyuter ustasi"), ("telefon", "📱", "Telefon ustasi"), ("internet", "🌐", "Internet provayder"),
        ("kamera", "📹", "Kamera, xavfsizlik"), ("dasturchi", "👨‍💻", "Dasturchi, IT"))),
    ("huquq", "⚖️", "Huquq va moliya", (
        ("advokat", "⚖️", "Advokat, yurist"), ("notarius", "📜", "Notarius"), ("buxgalter", "🧮", "Buxgalter"), ("bank", "🏦", "Bank xodimi"),
        ("sugurta", "🛡", "Sug‘urta agenti"), ("rieltor", "🏘", "Rieltor"), ("soliq", "🧾", "Soliq maslahatchisi"))),
    ("davlat", "🏛", "Davlat va kommunal", (
        ("mahalla", "🏡", "Mahalla"), ("inspektor", "👮", "Profilaktika inspektori"), ("uyjoy", "🏢", "Uy-joy boshqaruvi"), ("elektr", "⚡", "Elektr ta’minoti"),
        ("gazxizmat", "🧯", "Gaz ta’minoti"), ("suv", "💧", "Suv ta’minoti"), ("davxizmat", "🗂", "Davlat xizmatlari markazi"),
        ("favqulodda", "🚨", "Favqulodda xizmatlar"))),
    ("din", "🕌", "Diniy xizmatlar", (("imom", "🕌", "Imom"), ("janoza", "🤲", "Janoza va marosim xizmati"))),
    ("boshqa", "📇", "Boshqa", (("tanish", "👤", "Tanish, do‘st"), ("boshqa", "📌", "Boshqa"))),
)
CSOHA = {k: {"icon": i, "name": n, "group": g} for g, _gi, _gn, items in CONTACT_GROUPS for k, i, n in items}
CGROUP = {g: {"icon": gi, "name": gn} for g, gi, gn, _ in CONTACT_GROUPS}
C_AREA = {"uy": "uy", "avto": "avto", "salomatlik": "salomatlik", "talim": "talim", "gozallik": "gozallik", "marosim": "sovga", "savdo": "oziq",
          "texno": "aloqa", "huquq": "boshqa", "davlat": "uy", "din": "sadaqa", "boshqa": "boshqa"}
C_AREA_SOHA = {"tikuvchi": "kiyim", "poyabzal": "kiyim", "kimyoviy": "kiyim", "qurilish": "uy", "yuk": "uy", "kuryer": "boshqa", "haydovchi": "transport",
               "dorixona": "salomatlik", "veterinar": "boshqa", "toyxona": "sovga", "oshpaz": "sovga"}


def _phone(v, need=True):
    s_ = str(v or "").strip()
    if not s_:
        if need:
            raise FamError("Telefon raqamini yozing.")
        return None
    dg = re.sub(r"\D", "", s_)
    if len(dg) == 9:
        dg = "998" + dg
    if not 7 <= len(dg) <= 15:
        raise FamError("Telefon raqami noto‘g‘ri (masalan: 90 123 45 67).")
    return "+" + dg if (s_.startswith("+") or dg.startswith("998")) else dg


def _cvis(r, uid) -> bool:
    return not r["private"] or r["created_by"] == uid


async def _cfavs(uid) -> list:
    try:
        return [int(x) for x in json.loads(await kv_get(f"cfav:{uid}") or "[]")]
    except (ValueError, TypeError):
        return []


def contact_out(r, uid, favs, uses=None) -> dict:
    so = CSOHA.get(r["soha"]) or CSOHA["boshqa"]
    u = (uses or {}).get(r["id"]) or {}
    return {"id": r["id"], "name": r["name"], "phone": r["phone"], "phone2": r["phone2"], "tg": r["tg"], "soha": r["soha"] if r["soha"] in CSOHA else "boshqa",
            "soha_name": so["name"], "icon": so["icon"], "group": so["group"], "spec": r["spec"] or "", "place": r["place"] or "", "price": r["price"] or "",
            "note": r["note"] or "", "rating": r["rating"] or 0, "private": bool(r["private"]), "by": r["created_by"], "by_name": member_name(r["created_by"]),
            "fav": r["id"] in favs, "can_edit": r["created_by"] == uid or (is_manager(uid) and not r["private"]),
            "uses": u.get("n", 0), "last": u.get("last"), "spent": u.get("sum", 0)}


@api
async def f_contacts(request, body):
    uid = request["uid"]
    favs = await _cfavs(uid)
    rows = [r for r in await db.fetch("SELECT * FROM contacts ORDER BY name") if _cvis(r, uid)]
    uses = {}
    for r in await db.fetch("SELECT contact_id, COUNT(*) AS n, MAX(day) AS last, COALESCE(SUM(amount), 0) AS s FROM contact_log GROUP BY contact_id"):
        uses[r["contact_id"]] = {"n": r["n"], "last": r["last"], "sum": r["s"] or 0}
    items = [contact_out(r, uid, favs, uses) for r in rows]
    cnt: dict = {}
    for x in items:
        cnt[x["group"]] = cnt.get(x["group"], 0) + 1
    return {"items": items, "counts": cnt, "favs": sum(1 for x in items if x["fav"]),
            "groups": [{"key": g, "icon": gi, "name": gn, "items": [{"key": k, "icon": i, "name": n} for k, i, n in its]} for g, gi, gn, its in CONTACT_GROUPS],
            "soha_total": len(CSOHA), "can_manage": can_manage(uid)}


async def _contact(uid, cid):
    r = await db.fetchrow("SELECT * FROM contacts WHERE id=?", int(cid or 0))
    if not r or not _cvis(r, uid):
        raise FamError("Kontakt topilmadi.", 404)
    return r


@api
async def f_contact(request, body):
    """GET ?id= — to'liq ma'lumot va murojaatlar tarixi."""
    uid = request["uid"]
    r = await _contact(uid, request.query.get("id"))
    log_ = await db.fetch("SELECT * FROM contact_log WHERE contact_id=? ORDER BY day DESC, id DESC", r["id"])
    uses = {r["id"]: {"n": len(log_), "last": log_[0]["day"] if log_ else None, "sum": sum(x["amount"] or 0 for x in log_)}}
    x = contact_out(r, uid, await _cfavs(uid), uses)
    x["log"] = [{"id": l_["id"], "day": l_["day"], "note": l_["note"] or "", "amount": l_["amount"] or 0, "by": member_name(l_["by_id"]),
                 "expense": bool(l_["expense_id"]), "can_del": l_["by_id"] == uid or is_manager(uid)} for l_ in log_]
    return x


@api
async def f_contact_save(request, body):
    """{name, phone, soha, ...} — yangi/tahrir; {id, delete}; {id, fav}; {id, log:{day, amount, note, expense, cat}}; {log_delete}."""
    uid = request["uid"]
    if body.get("log_delete"):
        l_ = await db.fetchrow("SELECT * FROM contact_log WHERE id=?", int(body["log_delete"]))
        if not l_:
            raise FamError("Yozuv topilmadi.", 404)
        await _contact(uid, l_["contact_id"])
        if not (l_["by_id"] == uid or is_manager(uid)):
            raise FamError("Yozuvni kiritgan odam yoki Menejer o‘chiradi.", 403)
        await db.execute("DELETE FROM contact_log WHERE id=?", l_["id"])
        return {"ok": True}
    r = await _contact(uid, body["id"]) if body.get("id") else None
    if r and "fav" in body:
        favs = [x for x in await _cfavs(uid) if x != r["id"]] + ([r["id"]] if body.get("fav") else [])
        await kv_set(f"cfav:{uid}", json.dumps(favs))
        return {"ok": True}
    if r and body.get("log") is not None:
        lg = body.get("log") or {}
        d = _date(lg.get("day"))
        if d > today():
            raise FamError("Kelajakdagi kunni yozib bo‘lmaydi.")
        amount = _amount(lg.get("amount")) if lg.get("amount") not in (None, "", 0, "0") else 0
        note = " ".join(str(lg.get("note") or "").split())[:300]
        eid = None
        if amount and lg.get("expense"):
            so = CSOHA.get(r["soha"]) or CSOHA["boshqa"]
            area = C_AREA_SOHA.get(r["soha"]) or C_AREA.get(so["group"], "boshqa")
            title = f"{so['name'].split(',')[0]}: {r['name']}"[:100]
            cat = lg.get("cat") if lg.get("cat") in EXP_CATS else "zarur"
            method = lg.get("method") if lg.get("method") in EXP_METHODS else "naqd"
            eid = await add_expense(uid, uid if uid in FAMILY_IDS else None, amount, title, cat, method, d_iso(d), area=area, private=1 if r["private"] else 0)
            await budget_alerts(request.app.get("fam_bot"), uid, cat)
        await db.execute("INSERT INTO contact_log(contact_id, day, note, amount, by_id, created_at, expense_id) VALUES(?, ?, ?, ?, ?, ?, ?)",
                         r["id"], d_iso(d), note or None, amount or None, uid, now().strftime("%Y-%m-%d %H:%M"), eid)
        return {"ok": True, "expense": bool(eid)}
    if r and not (r["created_by"] == uid or (is_manager(uid) and not r["private"])):
        raise FamError("Kontaktni kiritgan odam yoki Menejer o‘zgartiradi.", 403)
    if r and body.get("delete"):
        lg = [dict(x) for x in await db.fetch("SELECT day, note, amount, by_id, created_at, expense_id FROM contact_log WHERE contact_id=?", r["id"])]
        await audit(uid, "delete", "contact", r["id"], r["name"], {"row": r, "children": {"log": lg}}, private=r["private"])
        await db.execute("DELETE FROM contact_log WHERE contact_id=?", r["id"])
        await db.execute("DELETE FROM contacts WHERE id=?", r["id"])
        return {"ok": True}
    name = " ".join(str(body.get("name") or "").split())[:80]
    if len(name) < 2:
        raise FamError("Ismini yozing (masalan: Akmal aka).")
    soha = body.get("soha")
    if soha not in CSOHA:
        raise FamError("Sohani tanlang.")
    phone, phone2 = _phone(body.get("phone")), _phone(body.get("phone2"), need=False)
    tgu = str(body.get("tg") or "").strip().lstrip("@").replace("https://t.me/", "")
    if tgu and not re.fullmatch(r"[A-Za-z0-9_]{4,32}", tgu):
        raise FamError("Telegram nomi noto‘g‘ri (masalan: @akmal_usta).")
    for x in await db.fetch("SELECT id, name, phone, phone2, private, created_by FROM contacts WHERE phone=? OR phone2=?", phone, phone):
        if (not r or x["id"] != r["id"]) and _cvis(x, uid):
            raise FamError(f"Bu raqam allaqachon bor: {x['name']}.")
    rating = _pint(body.get("rating"), "Baho", 0, 5, 0)
    vals = (name, phone, phone2, tgu or None, soha, " ".join(str(body.get("spec") or "").split())[:120] or None,
            " ".join(str(body.get("place") or "").split())[:150] or None, " ".join(str(body.get("price") or "").split())[:100] or None,
            str(body.get("note") or "").strip()[:600] or None, rating)
    priv = 1 if body.get("private") else 0
    if r:
        if r["created_by"] != uid:
            priv = r["private"]                          # maxfiylikni faqat kiritgan odam o'zgartiradi
        await db.execute("UPDATE contacts SET name=?, phone=?, phone2=?, tg=?, soha=?, spec=?, place=?, price=?, note=?, rating=?, private=? WHERE id=?",
                         *vals, priv, r["id"])
        await audit(uid, "edit", "contact", r["id"], name, private=priv, before=r, after=await db.fetchrow("SELECT * FROM contacts WHERE id=?", r["id"]))
        return {"ok": True, "id": r["id"]}
    cid = await db.insert("INSERT INTO contacts(name, phone, phone2, tg, soha, spec, place, price, note, rating, private, created_by, created_at) "
                          "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id", *vals, priv, uid, now().strftime("%Y-%m-%d %H:%M"))
    return {"ok": True, "id": cid}


# ============================ 12-versiya ============================
# ---------------------------- O'zgarishlar tarixi va tiklash ----------------------------
AUDIT_ENT = {"task": "Vazifa", "expense": "Xarajat", "book": "Kitob", "goal": "Maqsad", "fdate": "Muhim sana", "contact": "Kontakt",
             "work": "Ish", "library": "Kutubxona", "fast": "Ro‘za", "shop": "Xarid", "habit": "Odat", "recipe": "Retsept", "bookbuy": "Sotib olinadigan kitob"}
AUDIT_ICON = {"task": "✅", "expense": "💰", "book": "📚", "goal": "🎯", "fdate": "📅", "contact": "📇", "work": "💼", "library": "🏠", "fast": "🌙",
              "shop": "🛒", "habit": "🔁", "recipe": "🍲", "bookbuy": "📚"}
AUDIT_ACT = {"delete": "o‘chirildi", "edit": "o‘zgartirildi", "restore": "tiklandi"}
AUDIT_DAYS = 30          # o'chirilganni shuncha kun ichida tiklash mumkin
AUDIT_KEEP = 90          # tarix shuncha kun saqlanadi
_AUD_SKIP = {"created_at", "at"}


def _rowd(r) -> dict:
    return {k: r[k] for k in r.keys()} if r is not None and hasattr(r, "keys") else (dict(r) if r else {})


async def audit(uid, action, entity, eid, title, data=None, private=0, before=None, after=None):
    chg = None
    if before is not None and after is not None:
        b_, a_ = _rowd(before), _rowd(after)
        chg = {k: [b_.get(k), a_.get(k)] for k in a_ if k not in _AUD_SKIP and b_.get(k) != a_.get(k)}
        if not chg:
            return
    await db.execute("INSERT INTO audit(at, by_id, action, entity, entity_id, title, data, private) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                     now().strftime("%Y-%m-%d %H:%M"), uid, action, entity, int(eid or 0), str(title or "")[:150],
                     json.dumps({"row": _rowd(data.get("row")) if isinstance(data, dict) and "row" in data else (data or None),
                                 "children": (data or {}).get("children") if isinstance(data, dict) else None, "chg": chg}, ensure_ascii=False, default=str),
                     1 if private else 0)


def _ins_sql(table, row: dict, skip=("id",)) -> tuple:
    cols = [k for k in row if k not in skip]
    return (f"INSERT INTO {table}({', '.join(cols)}) VALUES({', '.join('?' for _ in cols)}) RETURNING id", *[row[k] for k in cols])


async def _restore(entity, data: dict) -> int:
    row, ch = data.get("row") or {}, data.get("children") or {}
    if not row:
        raise FamError("Tiklash uchun ma’lumot saqlanmagan.")
    if entity == "task":
        nid = await db.insert(*_ins_sql("tasks", row))
        for d_ in ch.get("done", []):
            await db.execute("INSERT INTO done(task_id, day, by_id, at) VALUES(?, ?, ?, ?) ON CONFLICT DO NOTHING", nid, d_["day"], d_["by_id"], d_["at"])
        for s_ in ch.get("skips", []):
            await db.execute("INSERT INTO skips(task_id, day) VALUES(?, ?) ON CONFLICT DO NOTHING", nid, s_["day"])
        await load_cache()
        return nid
    if entity == "expense":
        return await db.insert(*_ins_sql("expenses", row))
    if entity == "book":
        nid = await db.insert(*_ins_sql("books", row))
        for l_ in ch.get("log", []):
            await db.execute("INSERT INTO book_log(book_id, day, page) VALUES(?, ?, ?) ON CONFLICT DO NOTHING", nid, l_["day"], l_["page"])
        for q_ in ch.get("quotes", []):
            await db.execute("INSERT INTO book_quotes(book_id, text, page, created_at) VALUES(?, ?, ?, ?)", nid, q_["text"], q_["page"], q_["created_at"])
        return nid
    if entity == "goal":
        return await db.insert(*_ins_sql("goals", row))
    if entity == "fdate":
        return await db.insert(*_ins_sql("fdates", row))
    if entity == "contact":
        nid = await db.insert(*_ins_sql("contacts", row))
        for l_ in ch.get("log", []):
            await db.execute("INSERT INTO contact_log(contact_id, day, note, amount, by_id, created_at, expense_id) VALUES(?, ?, ?, ?, ?, ?, ?)",
                             nid, l_["day"], l_["note"], l_["amount"], l_["by_id"], l_["created_at"], l_.get("expense_id"))
        return nid
    if entity == "work":
        return await db.insert(*_ins_sql("work_tasks", row))
    if entity == "library":
        return await db.insert(*_ins_sql("library", row))
    if entity == "bookbuy":
        return await db.insert(*_ins_sql("book_buy", row))
    if entity == "recipe":
        return await db.insert(*_ins_sql("recipes", row))
    if entity == "fast":
        await db.execute("INSERT INTO fasts(user_id, day, kind, status, created_by) VALUES(?, ?, ?, ?, ?) ON CONFLICT(user_id, day) DO UPDATE SET kind=excluded.kind, status=excluded.status",
                         row["user_id"], row["day"], row["kind"], row["status"], row.get("created_by"))
        return 0
    raise FamError("Bu turdagi yozuvni tiklab bo‘lmaydi.")


def _audit_visible(r, uid) -> bool:
    return r["by_id"] == uid or (is_manager(uid) and not r["private"])


@api
async def f_audit(request, body):
    """GET — tarix; POST {restore: id} — o'chirilganni tiklash."""
    uid = request["uid"]
    if request.method == "POST":
        r = await db.fetchrow("SELECT * FROM audit WHERE id=?", int(body.get("restore") or 0))
        if not r or not _audit_visible(r, uid):
            raise FamError("Yozuv topilmadi.", 404)
        if r["action"] != "delete":
            raise FamError("Faqat o‘chirilgan yozuvni tiklash mumkin.")
        if r["restored"]:
            raise FamError("Bu yozuv allaqachon tiklangan.")
        if d_parse(r["at"]) < today() - timedelta(days=AUDIT_DAYS):
            raise FamError(f"Tiklash muddati ({AUDIT_DAYS} kun) o‘tgan.")
        data = json.loads(r["data"] or "{}")
        nid = await _restore(r["entity"], data)
        await db.execute("UPDATE audit SET restored=? WHERE id=?", now().strftime("%Y-%m-%d %H:%M"), r["id"])
        await audit(uid, "restore", r["entity"], nid, r["title"], private=r["private"])
        return {"ok": True, "id": nid}
    await db.execute("DELETE FROM audit WHERE at < ?", d_iso(today() - timedelta(days=AUDIT_KEEP)))
    rows = [r for r in await db.fetch("SELECT * FROM audit ORDER BY id DESC LIMIT 400") if _audit_visible(r, uid)][:150]
    out = []
    lim = d_iso(today() - timedelta(days=AUDIT_DAYS))
    for r in rows:
        d_ = json.loads(r["data"] or "{}")
        chg = d_.get("chg") or {}
        out.append({"id": r["id"], "at": r["at"], "by": r["by_id"], "by_name": member_name(r["by_id"]), "action": r["action"], "action_name": AUDIT_ACT.get(r["action"], r["action"]),
                    "entity": r["entity"], "entity_name": AUDIT_ENT.get(r["entity"], r["entity"]), "icon": AUDIT_ICON.get(r["entity"], "📌"), "title": r["title"],
                    "changes": [{"field": k, "from": v[0], "to": v[1]} for k, v in list(chg.items())[:8]], "private": bool(r["private"]),
                    "can_restore": r["action"] == "delete" and not r["restored"] and r["at"][:10] >= lim and r["entity"] in AUDIT_ENT and r["entity"] not in ("shop", "habit"),
                    "restored": r["restored"]})
    return {"items": out, "days": AUDIT_DAYS}


# ---------------------------- Odatlar seriyasi (streak) va yutuqlar ----------------------------
STREAK_DEF = (("prayers", "🕌", "Namoz 6/6"), ("quran", "📖", "Qur’on me’yori"), ("qazo", "🕋", "Qazo me’yori"), ("book", "📚", "Kitob me’yori"),
              ("tasks", "✅", "Vazifalar to‘liq"), ("focus", "⏱", "Fokus kuni"), ("full", "🏆", "To‘liq kun"))
STREAK_LEVELS = (3, 7, 14, 30, 60, 100, 200, 365)
STREAK_EXTRA = (("bomdod", "🌅", "Bomdod o‘z vaqtida"), ("expense", "💰", "Xarajat yozildi"), ("noxohish", "🛡", "Xohishsiz kun"), ("hifzrev", "🔁", "Hifz takrori"),
                ("worknote", "📓", "Ish kundaligi"), ("quranany", "🕊", "Qur’on (har qanday)"))
ACH_GROUPS = {"ibodat": "🕌 Ibodat", "quran": "📖 Qur’on va hifz", "kitob": "📚 Kitob", "intizom": "✅ Intizom", "ish": "💼 Ish", "moliya": "💰 Moliya", "oila": "🏡 Oila", "seriya": "🔥 Ketma-ket kunlar"}
ACH_DEF = (   # key, icon, nom, izoh, (metrik, chegara)
    ("quran_juz", "📗", "Birinchi pora", "Jami 20 bet Qur’on", ("quran_pages", 20)),
    ("quran_xatm", "📘", "Xatm", "Jami 604 bet Qur’on — bir xatm", ("quran_pages", 604)),
    ("quran_xatm3", "📚", "Uch xatm", "1 812 bet Qur’on", ("quran_pages", 1812)),
    ("books_1", "📖", "Birinchi kitob", "1 kitob tugatildi", ("books_done", 1)),
    ("books_5", "📚", "Kitobxon", "5 kitob tugatildi", ("books_done", 5)),
    ("books_12", "🎓", "Yiliga 12", "12 kitob tugatildi", ("books_done", 12)),
    ("books_25", "🏛", "Kutubxona", "25 kitob tugatildi", ("books_done", 25)),
    ("pages_1000", "📄", "Ming bet", "1 000 bet kitob", ("book_pages", 1000)),
    ("pages_5000", "📜", "Besh ming bet", "5 000 bet kitob", ("book_pages", 5000)),
    ("qazo_100", "🕋", "Qazo: 100", "100 ta qazo namoz o‘qildi", ("qazo_done", 100)),
    ("qazo_500", "🕌", "Qazo: 500", "500 ta qazo namoz", ("qazo_done", 500)),
    ("qazo_1000", "🌟", "Qazo: 1 000", "1 000 ta qazo namoz", ("qazo_done", 1000)),
    ("qazo_free", "🎉", "Qazodan ozod", "Qazo namoz qarzi to‘liq uzildi", ("qazo_clear", 1)),
    ("fast_10", "🌙", "O‘n ro‘za", "10 ta qazo/nafl ro‘za", ("fasts", 10)),
    ("fast_30", "🌛", "O‘ttiz ro‘za", "30 ta ro‘za", ("fasts", 30)),
    ("fast_free", "🎊", "Qazo ro‘zadan ozod", "Qazo ro‘za qarzi uzildi", ("fast_clear", 1)),
    ("hifz_5", "🧠", "Besh sura", "5 sura yodlandi", ("hifz", 5)),
    ("hifz_15", "💎", "O‘n besh sura", "15 sura yodlandi", ("hifz", 15)),
    ("hifz_37", "👑", "Amma porasi", "37 sura (78–114) yodlandi", ("hifz_amma", 1)),
    ("tasks_100", "✅", "Yuz vazifa", "100 ta vazifa bajarildi", ("tasks_done", 100)),
    ("tasks_500", "🏅", "Besh yuz vazifa", "500 ta vazifa bajarildi", ("tasks_done", 500)),
    ("tasks_1000", "🥇", "Ming vazifa", "1 000 ta vazifa bajarildi", ("tasks_done", 1000)),
    ("focus_10", "⏱", "O‘n soat fokus", "10 soat chuqur ish", ("focus_h", 10)),
    ("focus_100", "🧭", "Yuz soat fokus", "100 soat chuqur ish", ("focus_h", 100)),
    ("work_100", "💼", "Yuz ish", "100 ta ish yakunlandi", ("work_done", 100)),
    ("quotes_10", "💬", "Iqtibosxon", "10 ta iqtibos yozildi", ("quotes", 10)),
    ("index_85", "🏡", "A’lo oy", "Shaxsiy indeks ≥ 85 (o‘tgan oy)", ("index_best", 85)),
    # --- qo'shimcha rag'batlar
    ("quran_xatm5", "🌙", "Besh xatm", "3 020 bet Qur’on", ("quran_pages", 3020)),
    ("quran_xatm10", "🏆", "O‘n xatm", "6 040 bet Qur’on", ("quran_pages", 6040)),
    ("hifz_30", "🌟", "O‘ttiz sura", "30 sura yodlandi", ("hifz", 30)),
    ("hifz_60", "💫", "Oltmish sura", "60 sura yodlandi", ("hifz", 60)),
    ("hifz_114", "👑", "Hofiz", "114 sura — butun Qur’on", ("hifz", 114)),
    ("hifz_rev100", "🔁", "Yuz takror", "100 ta hifz takrori", ("hifz_rev", 100)),
    ("pray_days30", "🕌", "30 to‘liq kun", "30 kun 6/6 namoz (jami)", ("pray_days", 30)),
    ("pray_days100", "🕌", "100 to‘liq kun", "100 kun 6/6 namoz (jami)", ("pray_days", 100)),
    ("pray_days365", "🕌", "Bir yil namoz", "365 kun 6/6 namoz (jami)", ("pray_days", 365)),
    ("pray_1000", "🙏", "Ming namoz", "1 000 ta namoz o‘z vaqtida", ("pray_ok", 1000)),
    ("pray_5000", "🙏", "Besh ming namoz", "5 000 ta namoz o‘z vaqtida", ("pray_ok", 5000)),
    ("qazo_2500", "🕋", "Qazo: 2 500", "2 500 ta qazo namoz", ("qazo_done", 2500)),
    ("qazo_5000", "🕋", "Qazo: 5 000", "5 000 ta qazo namoz", ("qazo_done", 5000)),
    ("ramadan_full", "🌙", "To‘liq Ramazon", "Ramazonning barcha kunlari tutildi", ("ramadan_full", 1)),
    ("nafl_30", "✨", "O‘ttiz nafl", "30 ta nafl ro‘za (dushanba, payshanba, ayyomi biyz)", ("nafl", 30)),
    ("fast_100", "🌛", "Yuz ro‘za", "100 ta ro‘za", ("fasts", 100)),
    ("habit_100", "🔁", "Yuz odat", "Odatlar 100 marta bajarildi", ("habits", 100)),
    ("habit_1000", "🔁", "Ming odat", "Odatlar 1 000 marta bajarildi", ("habits", 1000)),
    ("parents_30", "☎️", "Ota-ona: 30", "Ota-ona bilan 30 marta suhbat", ("parents", 30)),
    ("parents_100", "☎️", "Ota-ona: 100", "Ota-ona bilan 100 marta suhbat", ("parents", 100)),
    ("books_50", "🏛", "Ellik kitob", "50 kitob tugatildi", ("books_done", 50)),
    ("books_100", "🎖", "Yuz kitob", "100 kitob tugatildi", ("books_done", 100)),
    ("pages_10000", "📜", "O‘n ming bet", "10 000 bet kitob", ("book_pages", 10000)),
    ("pages_25000", "📜", "25 ming bet", "25 000 bet kitob", ("book_pages", 25000)),
    ("quotes_50", "💬", "Ellik iqtibos", "50 ta iqtibos yozildi", ("quotes", 50)),
    ("summary_10", "📝", "O‘n xulosa", "10 kitobga xulosa yozildi", ("summaries", 10)),
    ("ustoz_10", "🎓", "Ustoz: 10", "Ustoz tavsiyasidan 10 kitob o‘qildi", ("ustoz_read", 10)),
    ("ustoz_all", "🎓", "Ustoz ro‘yxati", "Ustoz tavsiya qilgan barcha kitoblar o‘qildi", ("ustoz_all", 1)),
    ("tasks_2500", "🥇", "2 500 vazifa", "2 500 ta vazifa bajarildi", ("tasks_done", 2500)),
    ("tasks_5000", "🏆", "5 000 vazifa", "5 000 ta vazifa bajarildi", ("tasks_done", 5000)),
    ("goals_10", "🎯", "O‘n maqsad", "10 maqsadga erishildi", ("goals", 10)),
    ("goals_50", "🎯", "Ellik maqsad", "50 maqsadga erishildi", ("goals", 50)),
    ("full_days30", "🏆", "30 to‘liq kun", "30 kun barcha me’yorlar bajarildi (jami)", ("full_days", 30)),
    ("full_days100", "🏆", "100 to‘liq kun", "100 kun barcha me’yorlar bajarildi (jami)", ("full_days", 100)),
    ("focus_250", "🧭", "250 soat fokus", "250 soat chuqur ish", ("focus_h", 250)),
    ("focus_500", "🧭", "500 soat fokus", "500 soat chuqur ish", ("focus_h", 500)),
    ("work_500", "💼", "Besh yuz ish", "500 ta ish yakunlandi", ("work_done", 500)),
    ("review_4", "🗓", "To‘rt sharh", "4 haftalik sharh yozildi", ("reviews", 4)),
    ("review_12", "🗓", "O‘n ikki sharh", "12 haftalik sharh yozildi", ("reviews", 12)),
    ("exp_100", "💰", "Yuz xarajat", "100 ta xarajat yozildi", ("expenses", 100)),
    ("exp_1000", "💰", "Ming xarajat", "1 000 ta xarajat yozildi", ("expenses", 1000)),
    ("budget_3", "🛡", "Byudjet: 3 oy", "3 oy oylik limit saqlandi", ("budget_months", 3)),
    ("budget_6", "🛡", "Byudjet: 6 oy", "6 oy oylik limit saqlandi", ("budget_months", 6)),
    ("budget_12", "🛡", "Byudjet: 1 yil", "12 oy oylik limit saqlandi", ("budget_months", 12)),
    ("index_85x3", "🏡", "Uch a’lo oy", "3 oy indeks ≥ 85", ("index_85_months", 3)),
    ("index_85x6", "🏡", "Olti a’lo oy", "6 oy indeks ≥ 85", ("index_85_months", 6)),
    ("index_95", "💎", "Mukammal oy", "Shaxsiy indeks ≥ 95 (o‘tgan oy)", ("index_best", 95)),
    ("contacts_10", "📇", "O‘n kontakt", "10 ta kontakt", ("contacts", 10)),
    ("contacts_50", "📇", "Ellik kontakt", "50 ta kontakt", ("contacts", 50)),
    ("library_50", "🏠", "Kutubxona: 50", "Oila kutubxonasida 50 kitob", ("library", 50)),
    ("dates_10", "📅", "O‘n sana", "10 ta muhim sana", ("dates", 10)),
)
ACH_GROUP_OF = {"quran_pages": "quran", "hifz": "quran", "hifz_rev": "quran", "hifz_amma": "quran", "books_done": "kitob", "book_pages": "kitob", "quotes": "kitob",
                "summaries": "kitob", "ustoz_read": "kitob", "ustoz_all": "kitob", "qazo_done": "ibodat", "qazo_clear": "ibodat", "fasts": "ibodat", "fast_clear": "ibodat",
                "pray_days": "ibodat", "pray_ok": "ibodat", "ramadan_full": "ibodat", "nafl": "ibodat", "habits": "intizom", "parents": "oila", "tasks_done": "intizom",
                "goals": "intizom", "full_days": "intizom", "focus_h": "ish", "work_done": "ish", "reviews": "ish", "expenses": "moliya", "budget_months": "moliya",
                "index_best": "intizom", "index_85_months": "intizom", "contacts": "oila", "library": "oila", "dates": "oila"}


def _streak_from(days_ok: dict, lookback: int = 400) -> dict:
    """days_ok: {iso: True(bajarildi)/False(bajarilmadi)/None(hisobga olinmaydi)} — joriy va eng uzun seriya."""
    t = today()
    cur, best, run, last = 0, 0, 0, None
    d = t - timedelta(days=lookback)
    while d <= t:
        v = days_ok.get(d_iso(d))
        if v is True:
            run += 1
            last = d_iso(d)
        elif v is False:
            run = 0
        best = max(best, run)
        d += timedelta(days=1)
    # joriy: bugun hali bajarilmagan bo'lsa — kechagacha
    run = 0
    d = t
    if days_ok.get(d_iso(t)) is not True:
        d = t - timedelta(days=1)
    while d > t - timedelta(days=lookback):
        v = days_ok.get(d_iso(d))
        if v is True:
            run += 1
        elif v is False:
            break
        d -= timedelta(days=1)
    cur = run
    return {"current": cur, "best": best, "last": last, "today": days_ok.get(d_iso(t)) is True}


async def streaks_of(viewer, person) -> dict:
    t = today()
    a = t - timedelta(days=400)
    n = await norms_of(person)
    ps = await pr_start(person)
    exc = lambda d: is_excused(person, d)
    out = {}
    # namoz 6/6
    pl = {r["day"]: r["c"] for r in await _pok(person, d_iso(a))}
    m = {}
    d = max(a, d_parse(ps)) if ps else None
    while d and d <= t:
        m[d_iso(d)] = None if exc(d) else (pl.get(d_iso(d), 0) >= 6 if d < t else (True if pl.get(d_iso(d), 0) >= 6 else None))
        d += timedelta(days=1)
    out["prayers"] = _streak_from(m) if ps else None
    sl = {r["day"]: r for r in await _slog(person, d_iso(a))}
    for key, nk in (("quran", "quran_pages"), ("qazo", "qazo_per_day")):
        if not n[nk]:
            out[key] = None
            continue
        m = {}
        d = a
        while d <= t:
            v = (sl.get(d_iso(d)) or {}).get("qazo_rak" if key == "qazo" else key) or 0
            m[d_iso(d)] = None if exc(d) else (v >= n[nk] if d < t else (True if v >= n[nk] else None))
            d += timedelta(days=1)
        out[key] = _streak_from(m)
    if n["book_pages"]:
        bm = await book_daily(person)
        m = {}
        d = a
        while d <= t:
            v = bm.get(d_iso(d), 0)
            m[d_iso(d)] = (v >= n["book_pages"]) if d < t else (True if v >= n["book_pages"] else None)
            d += timedelta(days=1)
        out["book"] = _streak_from(m)
    else:
        out["book"] = None
    dm = await done_map(a, t)
    m = {}
    d = a
    while d <= t:
        occ = tasks_on(d, person, viewer=viewer)
        if occ:
            ok = all((x["id"], d_iso(d)) in dm for x in occ)
            m[d_iso(d)] = ok if d < t else (True if ok else None)
        d += timedelta(days=1)
    out["tasks"] = _streak_from(m) if m else None
    if person in FAMILY_IDS:
        fd = {r["day"] for r in await db.fetch("SELECT DISTINCT day FROM work_focus WHERE user_id=? AND day >= ?", person, d_iso(a))}
        if fd:
            m = {}
            d = a
            while d <= t:
                m[d_iso(d)] = (d_iso(d) in fd) if d < t else (True if d_iso(d) in fd else None)
                d += timedelta(days=1)
            out["focus"] = _streak_from(m)
        else:
            out["focus"] = None
    else:
        out["focus"] = None
    hd = await heat_data(viewer, person, "all", t.year)
    hp = await heat_data(viewer, person, "all", t.year - 1) if t.month <= 2 else None
    m = {}
    for x in ((hp["days"] if hp else []) + hd["days"]):
        if x[1] == -1:
            m[x[0]] = None
        elif x[0] == d_iso(t):
            m[x[0]] = True if x[1] >= 3 else None
        else:
            m[x[0]] = x[1] >= 3
    out["full"] = _streak_from(m)
    # --- qo'shimcha seriyalar
    def days_map(ok_days: set, start: date, strict_future=True):
        mm = {}
        dd = max(a, start)
        while dd <= t:
            v = d_iso(dd) in ok_days
            mm[d_iso(dd)] = None if exc(dd) and not v else (v if dd < t else (True if v else None))
            dd += timedelta(days=1)
        return mm
    if ps:
        bd = {r["day"] for r in await db.fetch("SELECT day FROM prayer_log WHERE user_id=? AND prayer='bomdod' AND status='ok' AND day >= ?", person, d_iso(a))}
        out["bomdod"] = _streak_from(days_map(bd, d_parse(ps)))
    else:
        out["bomdod"] = None
    ed_ = {r["day"] for r in await db.fetch("SELECT DISTINCT day FROM expenses WHERE day >= ? AND (user_id=? OR created_by=?)", d_iso(a), person, person)}
    first_e = (await db.fetchrow("SELECT MIN(day) AS d FROM expenses WHERE user_id=? OR created_by=?", person, person))["d"] if ed_ else None
    if first_e:
        mm = {}
        dd = max(a, d_parse(first_e))
        while dd <= t:
            mm[d_iso(dd)] = (d_iso(dd) in ed_) if dd < t else (True if d_iso(dd) in ed_ else None)
            dd += timedelta(days=1)
        out["expense"] = _streak_from(mm)
        xd = {r["day"] for r in await db.fetch("SELECT DISTINCT day FROM expenses WHERE day >= ? AND category='xohish' AND (user_id=? OR created_by=?)", d_iso(a), person, person)}
        mm = {}
        dd = max(a, d_parse(first_e))
        while dd <= t:
            mm[d_iso(dd)] = d_iso(dd) not in xd
            dd += timedelta(days=1)
        out["noxohish"] = _streak_from(mm)
    else:
        out["expense"] = out["noxohish"] = None
    hr = {r["day"] for r in await db.fetch("SELECT DISTINCT day FROM hifz_log WHERE user_id=? AND day >= ?", person, d_iso(a))}
    hfirst = (await db.fetchrow("SELECT MIN(day) AS d FROM hifz_log WHERE user_id=?", person))["d"] if hr else None
    out["hifzrev"] = _streak_from(days_map(hr, d_parse(hfirst))) if hfirst else None
    if person in FAMILY_IDS and viewer == person:
        wn = {r["day"] for r in await db.fetch("SELECT day FROM work_notes WHERE user_id=? AND day >= ? AND (done IS NOT NULL OR plan IS NOT NULL)", person, d_iso(a))}
        wfirst = min(wn) if wn else None
        out["worknote"] = _streak_from(days_map(wn, d_parse(wfirst))) if wfirst else None
    else:
        out["worknote"] = None
    qa = {r["day"] for r in await db.fetch("SELECT day FROM spirit_log WHERE user_id=? AND quran > 0 AND day >= ?", person, d_iso(a))}
    out["quranany"] = _streak_from(days_map(qa, min(map(d_parse, qa)))) if qa and not n["quran_pages"] else None   # me'yor bo'lsa — me'yor seriyasi kifoya
    # --- har bir kunlik odat (Tahajjud, zikr, ota-ona bilan suhbat...) alohida seriya
    for h in _habits.values():
        if not habit_applies(h, person) or h["period"] != "day":
            continue
        uid_ = 0 if h["scope"] == "common" else person
        rows = {r["pkey"]: r["cnt"] for r in await _hlog(uid_, d_iso(a)) if r["habit_id"] == h["id"]}
        if not rows:
            out[f"h:{h['id']}"] = {"current": 0, "best": 0, "last": None, "today": False}
            continue
        first_h = min(rows)
        mm = {}
        dd = max(a, d_parse(first_h))
        while dd <= t:
            v = rows.get(d_iso(dd), 0) >= h["target"]
            mm[d_iso(dd)] = None if (h["excusable"] and exc(dd) and not v) else (v if dd < t else (True if v else None))
            dd += timedelta(days=1)
        out[f"h:{h['id']}"] = _streak_from(mm)
    return out


def streak_defs(person) -> list:
    """Ko'rsatiladigan seriyalar ro'yxati: asosiylar + qo'shimchalar + shaxsning kunlik odatlari."""
    out = list(STREAK_DEF) + list(STREAK_EXTRA)
    for h in _habits.values():
        if habit_applies(h, person) and h["period"] == "day":
            out.append((f"h:{h['id']}", h["icon"] or "✅", h["title"]))
    return out


async def achievements_of(viewer, person, streaks: dict) -> dict:
    t = today()
    qp = (await db.fetchrow("SELECT COALESCE(SUM(pages), 0) AS s FROM quran_log WHERE user_id=?", person))["s"] or 0
    qp = max(qp, (await db.fetchrow("SELECT COALESCE(SUM(quran), 0) AS s FROM spirit_log WHERE user_id=?", person))["s"] or 0)
    bd = (await db.fetchrow("SELECT COUNT(*) AS n FROM books WHERE user_id=? AND status='done'", person))["n"]
    bp = sum((await book_daily(person)).values())
    qz = await qazo_rows(person)
    qd = sum(r["done"] for r in qz["rows"]) + qz["unattributed"]
    fs = await fast_state(person)
    fk = (await db.fetchrow("SELECT COUNT(*) AS n FROM fasts WHERE user_id=? AND status='kept' AND kind != 'ramazon'", person))["n"]
    hz = [r["surah"] for r in await db.fetch("SELECT surah FROM hifz WHERE user_id=? AND status='done'", person)]
    td = (await db.fetchrow("SELECT COUNT(*) AS n FROM done WHERE by_id=?", person))["n"]
    fh = ((await db.fetchrow("SELECT COALESCE(SUM(minutes), 0) AS m FROM work_focus WHERE user_id=?", person))["m"] or 0) / 60 if viewer == person else 0
    wd = (await db.fetchrow("SELECT COUNT(*) AS n FROM work_tasks WHERE user_id=? AND status='done'", person))["n"] if viewer == person else 0
    qt = (await db.fetchrow("SELECT COUNT(*) AS n FROM book_quotes q JOIN books b ON b.id=q.book_id WHERE b.user_id=?", person))["n"]
    ib = 0
    pm = t.replace(day=1) - timedelta(days=1)
    try:
        mi = await month_index(d_iso(pm)[:7])
        ib = next((p_["score"] for p_ in mi["people"] if p_["id"] == person), None) or 0
    except Exception:
        ib = 0
    pr_days = (await db.fetchrow("SELECT COUNT(*) AS n FROM (SELECT day FROM prayer_log WHERE user_id=? AND status='ok' GROUP BY day HAVING COUNT(*) >= 6) x", person))["n"]
    pr_ok = (await db.fetchrow("SELECT COUNT(*) AS n FROM prayer_log WHERE user_id=? AND status='ok'", person))["n"]
    hrev = (await db.fetchrow("SELECT COUNT(*) AS n FROM hifz_log WHERE user_id=? AND kind='review'", person))["n"]
    nafl = (await db.fetchrow("SELECT COUNT(*) AS n FROM fasts WHERE user_id=? AND status='kept' AND kind='nafl'", person))["n"]
    ram_full = 0
    hy_now, hm_now, _ = g2h(t)
    for hy in range(hy_now - 3, hy_now + 1):
        ra, rb = ramadan_of(hy)
        if rb < t:
            kept = (await db.fetchrow("SELECT COUNT(*) AS n FROM fasts WHERE user_id=? AND kind='ramazon' AND status='kept' AND day BETWEEN ? AND ?", person, d_iso(ra), d_iso(rb)))["n"]
            if kept >= (rb - ra).days + 1:
                ram_full = 1
    hab = (await db.fetchrow("SELECT COALESCE(SUM(cnt), 0) AS s FROM habit_log WHERE user_id IN (?, 0)", person))["s"] or 0
    par = 0
    for h in _habits.values():
        if "ota-ona" in (h["title"] or "").lower():
            par += (await db.fetchrow("SELECT COALESCE(SUM(cnt), 0) AS s FROM habit_log WHERE habit_id=? AND user_id IN (?, 0)", h["id"], person))["s"] or 0
    summ = (await db.fetchrow("SELECT COUNT(*) AS n FROM books WHERE user_id=? AND summary IS NOT NULL AND summary != ''", person))["n"]
    ust = [r for r in await db.fetch("SELECT title, author FROM library WHERE list='ustoz'")]
    done_b = [r for r in await db.fetch("SELECT title, author FROM books WHERE user_id=? AND status='done'", person)]
    ust_read = sum(1 for u in ust if any(book_sim(u["title"], b_["title"], u["author"], b_["author"]) >= 0.86 for b_ in done_b))
    goals = (await db.fetchrow("SELECT COUNT(*) AS n FROM goals WHERE (owner_id=? OR owner_id IS NULL) AND progress >= target", person))["n"]
    full_days = sum(1 for x in (await heat_data(viewer, person, "all", t.year))["days"] if x[1] >= 3)
    if t.month <= 6:
        full_days += sum(1 for x in (await heat_data(viewer, person, "all", t.year - 1))["days"] if x[1] >= 3)
    reviews = len(await kv_like(f"wreview:{person}:")) if viewer == person else 0
    exps = (await db.fetchrow("SELECT COUNT(*) AS n FROM expenses WHERE user_id=? OR created_by=?", person, person))["n"]
    cfg_b = await budget_cfg()
    bm = 0
    if cfg_b["month"].get("total"):
        y_, m_ = t.year, t.month
        for _ in range(12):
            m_ -= 1
            if m_ < 1:
                m_, y_ = 12, y_ - 1
            ma, mb = month_bounds(f"{y_}-{m_:02d}")
            sp_ = await _spent(ma, mb)
            if sp_["total"] and sp_["total"] <= cfg_b["month"]["total"]:
                bm += 1
    i85 = 0
    y_, m_ = t.year, t.month
    for _ in range(12):
        m_ -= 1
        if m_ < 1:
            m_, y_ = 12, y_ - 1
        try:
            raw_i = await kv_get(f"idx:{y_}-{m_:02d}")
            if raw_i:
                sc_ = next((p_["score"] for p_ in json.loads(raw_i)["people"] if p_["id"] == person), None)
                if sc_ is not None and sc_ >= 85:
                    i85 += 1
        except Exception:
            pass
    cont = (await db.fetchrow("SELECT COUNT(*) AS n FROM contacts WHERE private=0 OR private IS NULL OR created_by=?", person))["n"]
    libn = (await db.fetchrow("SELECT COUNT(*) AS n FROM library WHERE list='home'"))["n"]
    dts = (await db.fetchrow("SELECT COUNT(*) AS n FROM fdates WHERE private=0 OR private IS NULL OR created_by=?", person))["n"]
    metrics = {"quran_pages": qp, "books_done": bd, "book_pages": bp, "qazo_done": qd, "qazo_clear": 1 if (qz["base_total"] and qz["left"] == 0) else 0,
               "fasts": fk, "fast_clear": 1 if ((fs["initial"] + fs["missed_ramadan"]) and fs["left"] == 0) else 0, "hifz": len(hz),
               "hifz_amma": 1 if all(s in hz for s in range(78, 115)) else 0, "tasks_done": td, "focus_h": fh, "work_done": wd, "quotes": qt, "index_best": ib,
               "hifz_rev": hrev, "pray_days": pr_days, "pray_ok": pr_ok, "ramadan_full": ram_full, "nafl": nafl, "habits": hab, "parents": par, "summaries": summ,
               "ustoz_read": ust_read, "ustoz_all": 1 if ust and ust_read >= len(ust) else 0, "goals": goals, "full_days": full_days, "reviews": reviews,
               "expenses": exps, "budget_months": bm, "index_85_months": i85, "contacts": cont, "library": libn, "dates": dts}
    try:
        earned = json.loads(await kv_get(f"ach:{person}") or "{}")
    except ValueError:
        earned = {}
    items, new = [], []
    for key, icon, name, desc, (mk, th) in ACH_DEF:
        if mk in ("focus_h", "work_done", "reviews") and viewer != person:
            continue
        v = metrics.get(mk, 0)
        got = v >= th
        if got and key not in earned:
            earned[key] = d_iso(t)
            new.append(key)
        items.append({"key": key, "icon": icon, "name": name, "desc": desc, "got": got, "on": earned.get(key), "value": round(v, 1) if isinstance(v, float) else v,
                      "target": th, "pct": min(100, round(v * 100 / th)) if th else 100, "group": ACH_GROUP_OF.get(mk, "intizom")})
    for key, icon, name in streak_defs(person):
        s_ = streaks.get(key)
        if not s_:
            continue
        for lv in STREAK_LEVELS:
            k = f"streak_{key}_{lv}"
            got = s_["best"] >= lv
            if got and k not in earned:
                earned[k] = d_iso(t)
                new.append(k)
            items.append({"key": k, "icon": icon, "name": f"{name}: {lv} kun", "desc": f"{lv} kun ketma-ket", "got": got, "on": earned.get(k),
                          "value": s_["best"], "target": lv, "pct": min(100, round(s_["best"] * 100 / lv)), "group": "seriya"})
    if new:
        await kv_set(f"ach:{person}", json.dumps(earned), quiet=True)
    items.sort(key=lambda x: (not x["got"], -(x["pct"] or 0)))
    return {"items": items, "earned": sum(1 for x in items if x["got"]), "total": len(items), "new": new, "groups": ACH_GROUPS}


_STK: dict = {}          # (ko'ruvchi, kimniki, kun) -> (db.ver, vaqt, javob)
_STK_BUSY: set = set()


async def _streaks_calc(uid, person):
    k = (uid, person, d_iso(today()))
    try:
        v0 = db.ver
        r = await _streaks_build(uid, person)
        _STK[k] = (v0, time.time(), r)
        if len(_STK) > 200:
            for k_ in sorted(_STK, key=lambda x: _STK[x][1])[:100]:
                _STK.pop(k_, None)
        return r
    finally:
        _STK_BUSY.discard(k)


@api
async def f_streaks(request, body):
    """Seriyalar va yutuqlar: keshda bo'lsa darhol qaytadi; baza o'zgargan bo'lsa — fonda qayta hisoblanadi (ilova o'zi yangilaydi)."""
    uid = request["uid"]
    person = _person(uid, request.query.get("user"))
    k = (uid, person, d_iso(today()))
    e = _STK.get(k)
    if e and time.time() - e[1] < 6 * 3600:
        if (e[0] != db.ver or time.time() - e[1] > 600) and k not in _STK_BUSY:
            _STK_BUSY.add(k)
            asyncio.get_running_loop().create_task(_streaks_calc(uid, person))
        return e[2]
    _STK_BUSY.add(k)
    return await _streaks_calc(uid, person)


async def _streaks_build(uid, person):
    st = await streaks_of(uid, person)
    ach = await achievements_of(uid, person, st)
    rows = [{"key": k, "icon": i, "name": nm_, **st[k]} for k, i, nm_ in streak_defs(person) if st.get(k)]
    broken = [x for x in rows if x["current"] == 0 and x["best"] >= 3]
    motiv = None
    if broken:
        motiv = quote("streak", f"{person}:{d_iso(today())}")
    elif any(x["current"] >= 3 for x in rows):
        motiv = quote("keep", f"{person}:{d_iso(today())}")
    return {"user": person, "streaks": rows, "achievements": ach, "motiv": motiv, "levels": STREAK_LEVELS}


async def motiv_state(uid, d: date) -> dict:
    """Bugun vaqti o'tgan va bajarilmagan vazifalar; kecha qoldirilganlar — ilovadagi motivatsiya kartasi uchun."""
    dm = await done_map(d - timedelta(days=1), d)
    hm = now().strftime("%H:%M") if d == today() else "23:59"
    over = [t for t in tasks_on(d, uid) if t["time"] and t["time"] < hm and (t["id"], d_iso(d)) not in dm]
    y = d - timedelta(days=1)
    missed = [t for t in tasks_on(y, uid) if (t["id"], d_iso(y)) not in dm]
    return {"overdue": [t["title"] for t in over][:5], "missed_yesterday": [t["title"] for t in missed][:5]}


@api
async def f_motiv(request, body):
    uid = request["uid"]
    if uid not in FAMILY_IDS:
        return {"show": False}
    st = await motiv_state(uid, today())
    if not st["overdue"] and not st["missed_yesterday"]:
        return {"show": False}
    salt = f"m:{uid}:{d_iso(today())}:{len(st['overdue'])}"
    return {"show": True, **st, "quote": quote("task", salt)}


# ============================ 15-versiya ============================
# ---------------------------- Prognoz: uzoq maqsadlarning tugash sanalari ----------------------------
def _eta(left, per_day, t):
    if left <= 0:
        return {"left": 0, "eta": d_iso(t), "days": 0}
    if not per_day or per_day <= 0:
        return {"left": left, "eta": None, "days": None}
    days = int(-(-left // per_day))
    return {"left": left, "eta": d_iso(t + timedelta(days=days)), "days": days}


async def forecast_of(viewer, person) -> dict:
    """Har bir uzoq maqsad uchun ikki sana: me'yor bo'yicha va oxirgi 30 kundagi haqiqiy sur'at bo'yicha."""
    t = today()
    a30 = t - timedelta(days=30)
    n = await norms_of(person)
    out = []
    # Qur'on xatmi
    qs = await quran_state(person, n)
    left_q = QURAN_PAGES - (qs["pos"] - 1)
    r30 = (await db.fetchrow("SELECT COALESCE(SUM(quran), 0) AS s FROM spirit_log WHERE user_id=? AND day > ? AND day <= ?", person, d_iso(a30), d_iso(t)))["s"] or 0
    if n["quran_pages"] or r30:
        out.append({"key": "quran", "icon": "📖", "title": "Qur’on xatmi", "unit": "bet", "left": left_q, "progress": qs["pos"] - 1, "total": QURAN_PAGES,
                    "norm": _eta(left_q, n["quran_pages"], t) if n["quran_pages"] else None, "pace": _eta(left_q, r30 / 30, t), "pace_val": round(r30 / 30, 1), "pace_unit": "bet/kun",
                    "xatm": qs["xatm"]})
    # Qazo namoz
    qz = await qazo_rows(person)
    if qz["left"] or qz["base_total"]:
        d30 = (await db.fetchrow("SELECT COALESCE(SUM(qazo), 0) AS s FROM spirit_log WHERE user_id=? AND day > ? AND day <= ?", person, d_iso(a30), d_iso(t)))["s"] or 0
        out.append({"key": "qazo", "icon": "🕋", "title": "Qazo namozlar", "unit": "ta", "left": qz["left"], "progress": max(0, qz["base_total"] + qz["missed_total"] - qz["left"]),
                    "total": qz["base_total"] + qz["missed_total"], "norm": {**_eta(qz["left_rak"], n["qazo_per_day"], t), "left": qz["left"]} if n["qazo_per_day"] else None,
                    "pace": _eta(qz["left"], d30 / 30, t), "pace_val": round(d30 / 30, 1), "pace_unit": "ta/kun", "rak": qz["left_rak"]})
    # Qazo ro'za
    fs = await fast_state(person)
    tot_f = fs["initial"] + fs["missed_ramadan"]
    if tot_f:
        plan = int(await kv_get(f"fast_plan:{person}") or 0)
        k90 = (await db.fetchrow("SELECT COUNT(*) AS n FROM fasts WHERE user_id=? AND kind='qazo' AND day > ? AND day <= ?", person, d_iso(t - timedelta(days=90)), d_iso(t)))["n"]
        out.append({"key": "fast", "icon": "🌙", "title": "Qazo ro‘zalar", "unit": "kun", "left": fs["left"], "progress": fs["kept_qazo"], "total": tot_f,
                    "norm": _eta(fs["left"], plan / 7, t) if plan else None, "pace": _eta(fs["left"], k90 / 90, t), "pace_val": round(k90 / 90 * 7, 1), "pace_unit": "kun/hafta"})
    # Kitoblar — har biri (o'z hisobi bor) + yillik kitob soni
    B = await books_of(person)
    for b in B["reading"]:
        if b["pages"]:
            out.append({"key": f"book:{b['id']}", "icon": "📚", "title": b["title"], "unit": "bet", "left": max(0, b["pages"] - b["current"]), "progress": b["current"], "total": b["pages"],
                        "norm": _eta(max(0, b["pages"] - b["current"]), n["book_pages"], t) if n["book_pages"] else None,
                        "pace": {"left": max(0, b["pages"] - b["current"]), "eta": b.get("eta"), "days": (d_parse(b["eta"]) - t).days if b.get("eta") else None},
                        "pace_val": b.get("pace") or 0, "pace_unit": "bet/kun", "due": b.get("due")})
    done_y = (await db.fetchrow("SELECT COUNT(*) AS n FROM books WHERE user_id=? AND status='done' AND finished >= ?", person, f"{t.year}-01-01"))["n"]
    doy = (t - date(t.year, 1, 1)).days + 1
    out.append({"key": "books_year", "icon": "📗", "title": f"{t.year}-yilda kitoblar", "unit": "ta", "left": None, "progress": done_y, "total": None,
                "norm": None, "pace": {"left": None, "eta": None, "days": None, "proj": round(done_y * 365 / doy, 1)}, "pace_val": round(done_y * 30 / doy, 2), "pace_unit": "ta/oy"})
    # Hifz — Amma porasi va butun Qur'on
    hz = {r["surah"] for r in await db.fetch("SELECT surah FROM hifz WHERE user_id=? AND status='done'", person)}
    h90 = (await db.fetchrow("SELECT COUNT(*) AS n FROM hifz_log WHERE user_id=? AND kind='done' AND day > ?", person, d_iso(t - timedelta(days=90))))["n"]
    if hz or h90:
        amma_left = sum(1 for s_ in range(78, 115) if s_ not in hz)
        out.append({"key": "hifz", "icon": "🧠", "title": "Hifz — Amma porasi", "unit": "sura", "left": amma_left, "progress": 37 - amma_left, "total": 37, "norm": None,
                    "pace": _eta(amma_left, h90 / 90, t), "pace_val": round(h90 / 90 * 30, 1), "pace_unit": "sura/oy"})
    # Ish — ochiq ishlar (faqat egasiga)
    if viewer == person and person in FAMILY_IDS:
        op = (await db.fetchrow("SELECT COUNT(*) AS n FROM work_tasks WHERE user_id=? AND status != 'done'", person))["n"]
        dn30 = (await db.fetchrow("SELECT COUNT(*) AS n FROM work_tasks WHERE user_id=? AND status='done' AND done_at > ?", person, d_iso(a30)))["n"]
        if op:
            out.append({"key": "work", "icon": "💼", "title": "Ochiq ishlar", "unit": "ta", "left": op, "progress": dn30, "total": None, "norm": None,
                        "pace": _eta(op, dn30 / 30, t), "pace_val": round(dn30 / 30 * 7, 1), "pace_unit": "ta/hafta"})
    # Maqsadlar (joriy davr)
    for g in await db.fetch("SELECT * FROM goals WHERE (owner_id=? OR owner_id IS NULL) AND progress < target ORDER BY period_start DESC LIMIT 6", person):
        ps_, pe_, _lbl = period_bounds(g["period"], 0)
        if not (d_iso(ps_) <= d_iso(t) <= d_iso(pe_)) or g["period_start"] != d_iso(ps_):
            continue
        days_left = (pe_ - t).days + 1
        spent = (t - ps_).days + 1
        rate = g["progress"] / spent if spent else 0
        proj = g["progress"] + rate * days_left
        out.append({"key": f"goal:{g['id']}", "icon": "🎯", "title": g["title"], "unit": g["unit"] or "", "left": g["target"] - g["progress"], "progress": g["progress"], "total": g["target"],
                    "norm": None, "pace": _eta(g["target"] - g["progress"], rate, t), "pace_val": round(rate * 7, 1), "pace_unit": "hafta", "deadline": d_iso(pe_),
                    "on_track": proj >= g["target"]})
    return {"user": person, "items": out, "today": d_iso(t)}


@api
async def f_forecast(request, body):
    uid = request["uid"]
    person = _person(uid, request.query.get("user"))
    return await forecast_of(uid, person)


# ---------------------------- Retseptlar: oilaviy oshxona ----------------------------
RCATS = {"sho‘rva": ("🍲", "Sho‘rva va suyuq"), "ikkinchi": ("🍛", "Ikkinchi taom"), "xamir": ("🥟", "Xamirli"), "salat": ("🥗", "Salat va gazak"),
         "nonushta": ("🍳", "Nonushta"), "pishiriq": ("🥐", "Non va pishiriq"), "shirinlik": ("🍮", "Shirinlik"), "ichimlik": ("🍵", "Ichimlik"), "bolalar": ("🧒", "Bolalar uchun")}
RTAGS = {"tez": "⚡ 30 daqiqada", "arzon": "💸 Arzon", "mehmon": "🎉 Mehmonga", "bayram": "🌙 Bayram", "parhez": "🥦 Yengil", "qish": "❄️ Qish", "yoz": "☀️ Yoz",
         "goshtsiz": "🌱 Go‘shtsiz", "bir_qozon": "🍲 Bir qozonda", "tovuq": "🍗 Tovuqli", "baliq": "🐟 Baliqli"}
RUNITS = ("g", "kg", "ml", "l", "dona", "osh q.", "choy q.", "stakan", "bog‘", "bosh", "tishcha", "ta’bga")
RDIFF = {1: "Oson", 2: "O‘rtacha", 3: "Murakkab"}
MEAL_SLOTS = {"nonushta": "🍳 Nonushta", "tushlik": "🍛 Tushlik", "kechki": "🍲 Kechki ovqat"}
# Umumiy masalliqlar — xaridga qo'shilmaydi (odatda uyda bor), lekin retseptda ko'rsatiladi
PANTRY_BASIC = {"tuz", "qora murch", "suv", "shakar", "o‘simlik yog‘i", "zira", "murch", "sirka", "soda", "un", "yog‘"}

def _ing(name, qty, unit): return {"n": name, "q": qty, "u": unit}
SEED_RECIPES = [
    {"title": "Palov (Toshkent oshi)", "cat": "ikkinchi", "prep": 30, "cook": 90, "serv": 6, "diff": 2, "tags": ["mehmon", "bayram", "bir_qozon"], "source": "Milliy taom",
     "ing": [_ing("guruch (lazer yoki devzira)", 1, "kg"), _ing("qo‘y yoki mol go‘shti", 800, "g"), _ing("sabzi (sariq)", 1, "kg"), _ing("piyoz", 3, "bosh"), _ing("o‘simlik yog‘i", 250, "ml"),
             _ing("sarimsoq", 2, "bosh"), _ing("no‘xat (ivitilgan)", 150, "g"), _ing("mayiz", 100, "g"), _ing("zira", 1, "osh q."), _ing("tuz", 1, "ta’bga")],
     "steps": ["Guruchni 3–4 marta yuvib, iliq sho‘r suvda 1 soat ivitib qo‘ying.", "Qozonda yog‘ni qizdirib, piyozni qizarguncha qovuring.", "Go‘shtni bo‘laklab solib, 10 daqiqa qovuring; sabzini qo‘shib, yumshaguncha 10 daqiqa aralashtiring.",
               "Issiq suv quyib (sabzi ustini 2 sm yopsin), tuz, zira, no‘xat va butun sarimsoqni soling. Zirvakni past olovda 40–50 daqiqa qaynating.", "Guruchni suvini to‘kib, zirvak ustiga tekis soling. Issiq suv guruch ustidan 1,5 sm bo‘lsin. Kuchli olovda suv tortilguncha pishiring.",
               "Guruchni o‘rtaga yig‘ib, mayizni soling, qopqoqni mahkam yopib, eng past olovda 25 daqiqa dimlang.", "Aralashtirib, sarimsoqni ustiga qo‘yib, laganga torting."]},
    {"title": "Mastava", "cat": "sho‘rva", "prep": 20, "cook": 60, "serv": 6, "diff": 1, "tags": ["qish", "bir_qozon", "arzon"], "source": "Milliy taom",
     "ing": [_ing("mol go‘shti", 500, "g"), _ing("guruch", 150, "g"), _ing("kartoshka", 3, "dona"), _ing("sabzi", 2, "dona"), _ing("piyoz", 2, "bosh"), _ing("pomidor", 3, "dona"),
             _ing("bulg‘or qalampiri", 1, "dona"), _ing("o‘simlik yog‘i", 80, "ml"), _ing("qatiq", 200, "ml"), _ing("ko‘katlar (ukrop, kashnich)", 1, "bog‘"), _ing("tuz, murch, zira", 1, "ta’bga")],
     "steps": ["Yog‘da piyoz va go‘shtni qovuring, pomidor va sabzini qo‘shib 10 daqiqa qovuring.", "2 litr issiq suv quyib, 30 daqiqa qaynating.", "Kartoshka, qalampir va yuvilgan guruchni soling, tuz-murch bering, guruch pishguncha (20 daqiqa) qaynating.",
               "Olovdan olib 10 daqiqa dam bering. Qatiq va ko‘kat bilan tortiladi."]},
    {"title": "Sho‘rva (qaynatma)", "cat": "sho‘rva", "prep": 15, "cook": 90, "serv": 6, "diff": 1, "tags": ["qish", "bir_qozon", "parhez"], "source": "Milliy taom",
     "ing": [_ing("qo‘y go‘shti (suyakli)", 700, "g"), _ing("kartoshka", 4, "dona"), _ing("sabzi", 2, "dona"), _ing("piyoz", 2, "bosh"), _ing("pomidor", 2, "dona"), _ing("bulg‘or qalampiri", 1, "dona"),
             _ing("no‘xat (ivitilgan)", 100, "g"), _ing("ko‘katlar", 1, "bog‘"), _ing("tuz, murch, dafna bargi", 1, "ta’bga")],
     "steps": ["Go‘shtni sovuq suvda qo‘yib, ko‘pigini olib, no‘xat bilan past olovda 1 soat qaynating.", "Butun piyoz, sabzi (yirik), pomidor va qalampirni soling, 20 daqiqa qaynating.",
               "Kartoshkani butun yoki ikkiga bo‘lib soling, tuz-murch bering, 20 daqiqa pishiring.", "Ko‘kat sepib, dam berib torting."]},
    {"title": "Lag‘mon (qovurma)", "cat": "ikkinchi", "prep": 40, "cook": 30, "serv": 4, "diff": 2, "tags": ["mehmon"], "source": "Milliy taom",
     "ing": [_ing("lag‘mon xamiri (tayyor yoki qo‘lda)", 600, "g"), _ing("mol go‘shti", 400, "g"), _ing("piyoz", 2, "bosh"), _ing("sabzi", 1, "dona"), _ing("bulg‘or qalampiri", 2, "dona"), _ing("pomidor", 3, "dona"),
             _ing("baqlajon yoki loviya (ixtiyoriy)", 1, "dona"), _ing("sarimsoq", 4, "tishcha"), _ing("o‘simlik yog‘i", 80, "ml"), _ing("tuz, murch, zira, qizil qalampir", 1, "ta’bga")],
     "steps": ["Go‘shtni mayda bo‘lakla, kuchli olovda yog‘da qovuring.", "Piyoz, sabzi, qalampir, pomidorni ketma-ket qo‘shib, har birini 3–4 daqiqa qovuring.", "Sarimsoq, ziravorlar va 300 ml suv qo‘shib 10 daqiqa dimlang (vaja).",
               "Xamirni sho‘r suvda 3–4 daqiqa qaynatib, sovuq suvda chayqab, vaja bilan torting."]},
    {"title": "Manti", "cat": "xamir", "prep": 60, "cook": 45, "serv": 6, "diff": 2, "tags": ["mehmon", "bayram"], "source": "Milliy taom",
     "ing": [_ing("un", 700, "g"), _ing("tuxum", 1, "dona"), _ing("suv", 300, "ml"), _ing("qo‘y go‘shti (yoki mol)", 700, "g"), _ing("dumba yog‘i", 150, "g"), _ing("piyoz", 5, "bosh"),
             _ing("tuz, qora murch, zira", 1, "ta’bga"), _ing("qatiq (tortish uchun)", 200, "ml")],
     "steps": ["Un, tuxum, tuz va suvdan qattiq xamir qorib, 30 daqiqa dam bering.", "Go‘sht va dumbani mayda to‘g‘rang, mayda piyoz, tuz, murch bilan aralashtiring.", "Xamirni yupqa yoyib, 10×10 sm kvadratlarga bo‘ling, qiyma solib, manti shaklida chimchilang.",
               "Mantiqasqonning moylangan tokchasiga terib, 40–45 daqiqa bug‘da pishiring. Qatiq va qora murch bilan torting."]},
    {"title": "Somsa (tandir yoki duxovka)", "cat": "xamir", "prep": 50, "cook": 35, "serv": 6, "diff": 2, "tags": ["mehmon"], "source": "Milliy taom",
     "ing": [_ing("un", 600, "g"), _ing("suv", 250, "ml"), _ing("sariyog‘ yoki margarin", 150, "g"), _ing("mol go‘shti", 500, "g"), _ing("dumba", 100, "g"), _ing("piyoz", 4, "bosh"),
             _ing("tuxum (yuziga)", 1, "dona"), _ing("kunjut", 1, "osh q."), _ing("tuz, murch, zira", 1, "ta’bga")],
     "steps": ["Un, tuz, suvdan xamir qorib, 20 daqiqa dam bering. Yupqa yoyib, eritilgan yog‘ surtib, o‘rab, 1 soat sovutgichga qo‘ying (qatlam uchun).", "Go‘sht, dumba, piyozni mayda to‘g‘rab, tuz-murch bilan aralashtiring.",
               "Xamirni bo‘laklarga bo‘lib, yoyib, qiyma solib, uchburchak qilib yoping.", "Yuziga tuxum surtib, kunjut sepib, 200°C duxovkada 30–35 daqiqa pishiring."]},
    {"title": "Chuchvara", "cat": "xamir", "prep": 60, "cook": 15, "serv": 6, "diff": 2, "tags": ["qish", "bolalar"], "source": "Milliy taom",
     "ing": [_ing("un", 600, "g"), _ing("tuxum", 1, "dona"), _ing("suv", 250, "ml"), _ing("mol go‘shti (qiyma)", 500, "g"), _ing("piyoz", 3, "bosh"), _ing("tuz, murch, zira", 1, "ta’bga"),
             _ing("sho‘rva uchun: kartoshka, sabzi, pomidor", 1, "ta’bga"), _ing("qatiq va ko‘kat", 1, "ta’bga")],
     "steps": ["Qattiq xamir qorib, dam bering. Qiymaga mayda piyoz, tuz, murch, ozgina suv qo‘shing.", "Xamirni yupqa yoyib, 4×4 sm kvadratlarga bo‘ling, qiyma solib, chuchvara qilib buklang.",
               "Sabzavotli sho‘rva (yoki sho‘r suv) qaynatib, chuchvarani solib, qalqib chiqqach 5–7 daqiqa pishiring.", "Qatiq, ko‘kat va murch bilan torting."]},
    {"title": "Dimlama", "cat": "ikkinchi", "prep": 25, "cook": 90, "serv": 6, "diff": 1, "tags": ["yoz", "bir_qozon", "mehmon"], "source": "Milliy taom",
     "ing": [_ing("mol yoki qo‘y go‘shti", 700, "g"), _ing("dumba yoki yog‘", 100, "g"), _ing("piyoz", 4, "bosh"), _ing("sabzi", 3, "dona"), _ing("kartoshka", 6, "dona"), _ing("pomidor", 4, "dona"),
             _ing("bulg‘or qalampiri", 2, "dona"), _ing("karam", 0.5, "bosh"), _ing("baqlajon", 1, "dona"), _ing("sarimsoq", 1, "bosh"), _ing("ko‘katlar", 1, "bog‘"), _ing("tuz, zira, murch", 1, "ta’bga")],
     "steps": ["Qozon tagiga dumba, ustiga go‘sht, keyin piyoz halqalarini qatlam qilib tering.", "Sabzi, pomidor, qalampir, baqlajon, kartoshkani qatlam-qatlam tering, har qatlamga tuz va zira seping.",
               "Ustini karam barglari bilan yoping, sarimsoq va ko‘kat qo‘shing. Suv quyilmaydi.", "Qopqoqni mahkam yopib, eng past olovda 1,5 soat dimlang. Aralashtirmang."]},
    {"title": "Qovurma (go‘sht-kartoshka)", "cat": "ikkinchi", "prep": 15, "cook": 40, "serv": 4, "diff": 1, "tags": ["tez", "arzon"], "source": "Oilaviy",
     "ing": [_ing("mol go‘shti", 500, "g"), _ing("kartoshka", 5, "dona"), _ing("piyoz", 2, "bosh"), _ing("pomidor", 2, "dona"), _ing("o‘simlik yog‘i", 100, "ml"), _ing("tuz, murch, zira", 1, "ta’bga"), _ing("ko‘katlar", 1, "bog‘")],
     "steps": ["Go‘shtni bo‘laklab, qizigan yog‘da qizarguncha qovuring.", "Piyoz va pomidorni qo‘shib 5 daqiqa qovuring, 150 ml suv quyib 20 daqiqa dimlang.", "Kartoshkani alohida qovurib (yoki birga solib), go‘sht bilan aralashtiring, tuz-murch bering.", "Ko‘kat bilan torting."]},
    {"title": "Moshxo‘rda", "cat": "sho‘rva", "prep": 15, "cook": 60, "serv": 6, "diff": 1, "tags": ["arzon", "qish", "parhez", "bir_qozon"], "source": "Milliy taom",
     "ing": [_ing("mosh", 200, "g"), _ing("guruch", 120, "g"), _ing("mol go‘shti", 400, "g"), _ing("piyoz", 2, "bosh"), _ing("sabzi", 2, "dona"), _ing("pomidor", 2, "dona"), _ing("kartoshka", 2, "dona"),
             _ing("o‘simlik yog‘i", 80, "ml"), _ing("qatiq", 200, "ml"), _ing("tuz, murch, zira", 1, "ta’bga")],
     "steps": ["Go‘sht, piyoz, sabzi, pomidorni yog‘da qovuring.", "2 litr suv quyib, yuvilgan moshni soling, 30 daqiqa qaynating.", "Mosh yorila boshlaganda guruch va kartoshkani qo‘shing, 20 daqiqa pishiring, tuz-murch bering.", "Qatiq bilan torting."]},
    {"title": "Mashkichiri", "cat": "ikkinchi", "prep": 15, "cook": 60, "serv": 5, "diff": 1, "tags": ["arzon", "bir_qozon", "qish"], "source": "Milliy taom",
     "ing": [_ing("mosh", 250, "g"), _ing("guruch", 250, "g"), _ing("mol go‘shti", 400, "g"), _ing("piyoz", 2, "bosh"), _ing("sabzi", 2, "dona"), _ing("pomidor", 2, "dona"), _ing("o‘simlik yog‘i", 100, "ml"),
             _ing("qatiq", 200, "ml"), _ing("tuz, zira, murch", 1, "ta’bga")],
     "steps": ["Go‘sht va sabzavotlarni yog‘da qovuring (zirvak).", "1,2 litr suv quyib moshni soling, 30 daqiqa qaynating.", "Guruchni qo‘shib, suv tortilguncha pishiring, keyin past olovda 20 daqiqa dimlang.", "Qatiq bilan torting."]},
    {"title": "Norin", "cat": "ikkinchi", "prep": 60, "cook": 150, "serv": 8, "diff": 3, "tags": ["mehmon", "bayram", "qish"], "source": "Milliy taom",
     "ing": [_ing("ot yoki mol go‘shti (qazi bilan)", 1.2, "kg"), _ing("un", 600, "g"), _ing("tuxum", 1, "dona"), _ing("suv", 250, "ml"), _ing("piyoz", 3, "bosh"), _ing("tuz, qora murch", 1, "ta’bga")],
     "steps": ["Go‘shtni sho‘r suvda 2–2,5 soat yumshaguncha qaynating, suzib sovuting.", "Qattiq xamir qorib, juda yupqa yoyib, quritib, pishirgandan keyin kesish uchun bo‘laklang.",
               "Xamir qatlamlarini go‘sht qaynatmasida 3–4 daqiqa pishirib, sovutib, yog‘ surtib, ingichka to‘g‘rang.", "Go‘shtni mayda to‘g‘rab, xamir va yangi piyoz bilan aralashtiring, qora murch seping. Sho‘rvasi alohida piyolada beriladi."]},
    {"title": "Qozon kabob", "cat": "ikkinchi", "prep": 15, "cook": 60, "serv": 4, "diff": 1, "tags": ["mehmon", "bir_qozon"], "source": "Milliy taom",
     "ing": [_ing("qo‘y go‘shti (yog‘li, suyakli)", 800, "g"), _ing("kartoshka", 6, "dona"), _ing("piyoz", 3, "bosh"), _ing("o‘simlik yog‘i", 120, "ml"), _ing("tuz, zira, qora murch", 1, "ta’bga"), _ing("ko‘katlar", 1, "bog‘")],
     "steps": ["Go‘shtni tuz-zira bilan ishqab 15 daqiqa qo‘ying.", "Qozonda yog‘ni qizdirib, kartoshkani butun qizarguncha qovurib oling.", "Go‘shtni shu yog‘da har tomonini qizartiring, piyoz halqalarini ustiga qo‘yib, qopqoqni yopib, past olovda 40 daqiqa dimlang.",
               "Kartoshkani qaytarib solib, 10 daqiqa birga dimlang. Ko‘kat bilan torting."]},
    {"title": "Tovuq sho‘rva (bolalarbop)", "cat": "sho‘rva", "prep": 10, "cook": 45, "serv": 5, "diff": 1, "tags": ["tez", "parhez", "tovuq", "bolalar"], "source": "Oilaviy",
     "ing": [_ing("tovuq (son yoki ko‘krak)", 600, "g"), _ing("kartoshka", 3, "dona"), _ing("sabzi", 1, "dona"), _ing("piyoz", 1, "bosh"), _ing("vermishel (mayda)", 80, "g"), _ing("tuz, dafna bargi", 1, "ta’bga"), _ing("ukrop", 1, "bog‘")],
     "steps": ["Tovuqni 1,5 litr suvda ko‘pigini olib 25 daqiqa qaynating.", "Piyoz, sabzi, kartoshkani soling, 15 daqiqa pishiring.", "Vermishelni qo‘shib 5 daqiqa qaynating, tuz bering, ukrop seping."]},
    {"title": "Tovuq qovurdoq sabzavot bilan", "cat": "ikkinchi", "prep": 15, "cook": 25, "serv": 4, "diff": 1, "tags": ["tez", "tovuq"], "source": "Oilaviy",
     "ing": [_ing("tovuq filesi", 600, "g"), _ing("bulg‘or qalampiri", 2, "dona"), _ing("piyoz", 1, "bosh"), _ing("sabzi", 1, "dona"), _ing("sarimsoq", 3, "tishcha"), _ing("soya sousi", 2, "osh q."),
             _ing("o‘simlik yog‘i", 60, "ml"), _ing("tuz, murch, paprika", 1, "ta’bga")],
     "steps": ["Tovuqni tasmalab, tuz-murch-paprika bilan 10 daqiqa qo‘ying.", "Kuchli olovda yog‘da tovuqni 5 daqiqa qovuring, olib qo‘ying.", "Sabzavotlarni 5 daqiqa qovurib, tovuq, sarimsoq va soya sousini qo‘shib 3 daqiqa aralashtiring. Guruch bilan torting."]},
    {"title": "Beshbarmoq", "cat": "ikkinchi", "prep": 40, "cook": 120, "serv": 8, "diff": 2, "tags": ["mehmon", "bayram"], "source": "Milliy taom",
     "ing": [_ing("qo‘y yoki ot go‘shti", 1.5, "kg"), _ing("un", 600, "g"), _ing("tuxum", 2, "dona"), _ing("suv", 200, "ml"), _ing("piyoz", 4, "bosh"), _ing("kartoshka (ixtiyoriy)", 4, "dona"), _ing("tuz, qora murch, dafna bargi", 1, "ta’bga")],
     "steps": ["Go‘shtni past olovda 2 soat qaynating, ko‘pigini olib turing, oxirida tuzlang.", "Un, tuxum, tuz, suvdan qattiq xamir qorib, yupqa yoyib, yirik rombga kesing.",
               "Xamirni go‘sht sho‘rvasida 3–4 daqiqa pishiring. Piyozni halqalab, issiq yog‘li sho‘rvada yumshatib oling.", "Laganga xamir, ustiga to‘g‘ralgan go‘sht va piyoz; sho‘rvasi piyolada."]},
    {"title": "Dolma (barg o‘rama)", "cat": "ikkinchi", "prep": 60, "cook": 60, "serv": 6, "diff": 2, "tags": ["yoz", "mehmon"], "source": "Milliy taom",
     "ing": [_ing("uzum bargi (yosh)", 60, "dona"), _ing("qiyma (mol)", 600, "g"), _ing("guruch", 120, "g"), _ing("piyoz", 3, "bosh"), _ing("ko‘katlar (kashnich, rayhon, ukrop)", 2, "bog‘"), _ing("sariyog‘", 50, "g"),
             _ing("qatiq va sarimsoq (sous)", 200, "ml"), _ing("tuz, murch", 1, "ta’bga")],
     "steps": ["Barglarni qaynoq suvda 2 daqiqa yumshatib oling.", "Qiyma, yuvilgan guruch, mayda piyoz, ko‘kat, tuz-murchni aralashtiring.", "Har bargga 1 choy qoshiq qiyma qo‘yib, zich o‘rang; qozonga zich terib, ustiga likopcha bosing.",
               "Suv ustini yopguncha quyib, sariyog‘ qo‘shib, past olovda 50–60 daqiqa pishiring. Sarimsoqli qatiq bilan torting."]},
    {"title": "Shashlik (qo‘y)", "cat": "ikkinchi", "prep": 20, "cook": 20, "serv": 4, "diff": 2, "tags": ["yoz", "mehmon"], "source": "Milliy taom",
     "ing": [_ing("qo‘y go‘shti (son)", 1, "kg"), _ing("dumba", 200, "g"), _ing("piyoz", 4, "bosh"), _ing("sirka (uzum)", 2, "osh q."), _ing("mineral suv", 100, "ml"), _ing("tuz, zira, kashnich urug‘i, qora murch", 1, "ta’bga")],
     "steps": ["Go‘shtni 3 sm bo‘laklab, piyoz sharbati, ziravor, sirka va mineral suv bilan 3–6 soat (yaxshisi tunga) marinadlang.", "Six(lar)ga go‘sht va dumbani navbatma-navbat tering.",
               "Cho‘g‘ ustida 12–15 daqiqa, aylantirib pishiring.", "Sirkali piyoz, non va ko‘kat bilan torting."]},
    {"title": "Xonim (bug‘da o‘rama)", "cat": "xamir", "prep": 40, "cook": 40, "serv": 6, "diff": 2, "tags": ["arzon", "goshtsiz"], "source": "Milliy taom",
     "ing": [_ing("un", 500, "g"), _ing("suv", 220, "ml"), _ing("kartoshka", 5, "dona"), _ing("piyoz", 3, "bosh"), _ing("o‘simlik yog‘i", 60, "ml"), _ing("tuz, murch, zira", 1, "ta’bga"), _ing("qatiq yoki pomidor sousi", 200, "ml")],
     "steps": ["Yumshoq xamir qorib, 20 daqiqa dam bering.", "Kartoshka va piyozni mayda to‘g‘rab, yog‘, tuz, murch bilan aralashtiring.", "Xamirni yupqa yoyib, qiyma yoyib, rulet qilib o‘rang.",
               "Mantiqasqonda 40 daqiqa bug‘lang. Bo‘laklab, qatiq yoki pomidor sousi bilan torting."]},
    {"title": "Achchiq-chuchuk (pomidor salati)", "cat": "salat", "prep": 10, "cook": 0, "serv": 4, "diff": 1, "tags": ["tez", "yoz", "goshtsiz", "parhez"], "source": "Milliy taom",
     "ing": [_ing("pomidor", 4, "dona"), _ing("piyoz", 1, "bosh"), _ing("achchiq qalampir", 0.5, "dona"), _ing("rayhon", 0.5, "bog‘"), _ing("tuz, qora murch", 1, "ta’bga")],
     "steps": ["Pomidorni yupqa doira, piyozni yarim halqa qilib to‘g‘rang.", "Qalampir va rayhonni qo‘shib, tuz-murch bilan yengil aralashtiring. 5 daqiqa turib, osh bilan tortiladi."]},
    {"title": "Shakarob va suzma bilan salat", "cat": "salat", "prep": 10, "cook": 0, "serv": 4, "diff": 1, "tags": ["tez", "yoz", "goshtsiz", "parhez"], "source": "Oilaviy",
     "ing": [_ing("bodring", 3, "dona"), _ing("pomidor", 3, "dona"), _ing("rediska", 5, "dona"), _ing("suzma", 150, "g"), _ing("ko‘katlar (ukrop, yashil piyoz)", 1, "bog‘"), _ing("tuz", 1, "ta’bga")],
     "steps": ["Sabzavotlarni kubik qilib to‘g‘rang.", "Suzma, ko‘kat va tuz bilan aralashtiring. Darhol torting."]},
    {"title": "Tuxumli non (nonushta)", "cat": "nonushta", "prep": 5, "cook": 10, "serv": 2, "diff": 1, "tags": ["tez", "arzon", "bolalar", "goshtsiz"], "source": "Oilaviy",
     "ing": [_ing("tuxum", 3, "dona"), _ing("sut", 50, "ml"), _ing("non (kechagi)", 4, "dona"), _ing("sariyog‘", 30, "g"), _ing("tuz", 1, "ta’bga")],
     "steps": ["Tuxum, sut va tuzni chalib oling.", "Non bo‘laklarini aralashmaga botirib, sariyog‘da ikki tomonini qizartiring. Qaymoq yoki murabbo bilan."]},
    {"title": "Suli bo‘tqasi meva bilan", "cat": "nonushta", "prep": 5, "cook": 10, "serv": 2, "diff": 1, "tags": ["tez", "parhez", "bolalar", "goshtsiz"], "source": "Oilaviy",
     "ing": [_ing("suli yormasi", 100, "g"), _ing("sut", 400, "ml"), _ing("asal", 1, "osh q."), _ing("banan yoki olma", 1, "dona"), _ing("yong‘oq", 30, "g"), _ing("tuz", 1, "ta’bga")],
     "steps": ["Sutni qaynatib, sulini solib, aralashtirib 5–7 daqiqa pishiring.", "Asal, to‘g‘ralgan meva va yong‘oq bilan torting."]},
    {"title": "Patir non", "cat": "pishiriq", "prep": 90, "cook": 20, "serv": 4, "diff": 2, "tags": ["goshtsiz"], "source": "Milliy taom",
     "ing": [_ing("un", 600, "g"), _ing("iliq suv", 250, "ml"), _ing("xamirturush (quruq)", 7, "g"), _ing("sariyog‘ yoki dumba yog‘i", 120, "g"), _ing("shakar", 1, "choy q."), _ing("tuz", 1, "choy q."), _ing("kunjut, qorakunjut", 1, "osh q.")],
     "steps": ["Xamirturushni shakar bilan iliq suvda 10 daqiqa oching. Un, tuz, eritilgan yog‘ bilan yumshoq xamir qorib, 1 soat ko‘ptiring.", "4 ta patir qilib yoyib, o‘rtasini chekich bilan bosib, kunjut seping.",
               "220°C duxovkada 15–20 daqiqa oltin rang bo‘lguncha pishiring."]},
    {"title": "Chak-chak", "cat": "shirinlik", "prep": 30, "cook": 30, "serv": 8, "diff": 2, "tags": ["bayram", "mehmon", "goshtsiz"], "source": "Milliy taom",
     "ing": [_ing("un", 400, "g"), _ing("tuxum", 4, "dona"), _ing("sut", 50, "ml"), _ing("shakar", 250, "g"), _ing("asal", 150, "g"), _ing("o‘simlik yog‘i (qovurish uchun)", 500, "ml"), _ing("tuz", 1, "ta’bga")],
     "steps": ["Tuxum, sut, tuz va undan qattiq xamir qorib, 30 daqiqa dam bering.", "Yupqa yoyib, ingichka tasmalarga, so‘ng 1 sm bo‘lakchalarga kesing. Qizigan yog‘da oltin rang bo‘lguncha qovuring.",
               "Shakar va asalni past olovda qaynatib (tomchisi suvda qotguncha), qovurilganlarni aralashtiring, likopga yig‘ib shakl bering, sovuting."]},
    {"title": "Halvaytar", "cat": "shirinlik", "prep": 5, "cook": 15, "serv": 6, "diff": 1, "tags": ["tez", "arzon", "goshtsiz"], "source": "Milliy taom",
     "ing": [_ing("un", 200, "g"), _ing("o‘simlik yog‘i", 150, "ml"), _ing("shakar", 200, "g"), _ing("suv", 400, "ml"), _ing("yong‘oq (ixtiyoriy)", 50, "g")],
     "steps": ["Yog‘ni qizdirib, unni solib, to‘xtovsiz aralashtirib jigarrang bo‘lguncha qovuring.", "Shakarni suvda eritib, qovurilgan unga asta quyib, qaynab quyuqlashguncha aralashtiring.", "Likopga quyib, yong‘oq seping. Sovigach bo‘laklang."]},
    {"title": "Choy — limon va zanjabil bilan", "cat": "ichimlik", "prep": 5, "cook": 10, "serv": 4, "diff": 1, "tags": ["tez", "qish", "parhez", "goshtsiz"], "source": "Oilaviy",
     "ing": [_ing("ko‘k choy", 2, "choy q."), _ing("limon", 0.5, "dona"), _ing("zanjabil (yangi)", 20, "g"), _ing("asal", 2, "osh q."), _ing("suv", 1, "l")],
     "steps": ["Zanjabilni yupqa to‘g‘rab, suv bilan 5 daqiqa qaynating.", "Choyni damlab, limon va asal qo‘shing (asalni iliganda soling)."]},
    {"title": "Ayron", "cat": "ichimlik", "prep": 5, "cook": 0, "serv": 4, "diff": 1, "tags": ["tez", "yoz", "goshtsiz"], "source": "Milliy taom",
     "ing": [_ing("qatiq", 500, "ml"), _ing("sovuq suv (yoki mineral)", 500, "ml"), _ing("tuz", 0.5, "choy q."), _ing("ukrop yoki rayhon", 0.5, "bog‘"), _ing("bodring (ixtiyoriy)", 1, "dona")],
     "steps": ["Qatiq, suv va tuzni chalib oling.", "Mayda ko‘kat (va qirg‘ichdan o‘tkazilgan bodring) qo‘shib, muz bilan torting."]},
    {"title": "Tovuqli palov (tez usul)", "cat": "ikkinchi", "prep": 15, "cook": 50, "serv": 5, "diff": 1, "tags": ["tovuq", "bir_qozon", "bolalar"], "source": "Oilaviy",
     "ing": [_ing("tovuq", 700, "g"), _ing("guruch", 600, "g"), _ing("sabzi", 500, "g"), _ing("piyoz", 2, "bosh"), _ing("o‘simlik yog‘i", 150, "ml"), _ing("sarimsoq", 1, "bosh"), _ing("zira, tuz", 1, "ta’bga")],
     "steps": ["Yog‘da piyoz, tovuq, sabzini qovuring, suv quyib 15 daqiqa qaynating (zirvak).", "Guruchni solib, suv ustini 1 sm yopsin, tortilguncha pishiring, sarimsoqni qo‘ying.", "Past olovda 20 daqiqa dimlang."]},
    {"title": "Sabzavotli ragu (go‘shtsiz)", "cat": "ikkinchi", "prep": 15, "cook": 30, "serv": 4, "diff": 1, "tags": ["tez", "arzon", "goshtsiz", "parhez", "yoz"], "source": "Oilaviy",
     "ing": [_ing("kartoshka", 3, "dona"), _ing("qovoqcha (kabachok)", 1, "dona"), _ing("baqlajon", 1, "dona"), _ing("bulg‘or qalampiri", 1, "dona"), _ing("pomidor", 3, "dona"), _ing("piyoz", 1, "bosh"),
             _ing("sarimsoq", 2, "tishcha"), _ing("o‘simlik yog‘i", 60, "ml"), _ing("tuz, murch, ko‘kat", 1, "ta’bga")],
     "steps": ["Piyozni yog‘da qovurib, kartoshka va baqlajonni qo‘shing, 10 daqiqa qovuring.", "Qolgan sabzavotlarni solib, 100 ml suv quyib, qopqoq ostida 15 daqiqa dimlang.", "Sarimsoq va ko‘kat qo‘shib, olovdan oling."]},
]


def _rjson(v, default):
    try:
        x = json.loads(v or "")
        return x if isinstance(x, (list, dict)) else default
    except (ValueError, TypeError):
        return default


async def seed_recipes():
    if await kv_get("recipes_seeded"):
        return
    n = (await db.fetchrow("SELECT COUNT(*) AS n FROM recipes"))["n"]
    if not n:
        for i, r in enumerate(SEED_RECIPES):
            await db.execute("INSERT INTO recipes(title, cat, prep, cook, serv, diff, tags, ingredients, steps, source, note, created_by, created_at, seed, pos) "
                             "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, 1, ?)", r["title"], r["cat"], r["prep"], r["cook"], r["serv"], r["diff"], ",".join(r["tags"]),
                             json.dumps(r["ing"], ensure_ascii=False), json.dumps(r["steps"], ensure_ascii=False), r["source"], None, now().strftime("%Y-%m-%d %H:%M"), i)
    await kv_set("recipes_seeded", "1")


def _ing_key(name: str) -> str:
    return " ".join(re.sub(r"\(.*?\)", "", str(name or "")).lower().replace("‘", "").replace("’", "").replace("'", "").split())


PANTRY_BASIC = {_ing_key(x) for x in PANTRY_BASIC}


def recipe_out(r, logs=None, fav=None, pantry=None) -> dict:
    ing = _rjson(r["ingredients"], [])
    pantry = pantry or set()
    have = sum(1 for x in ing if _ing_key(x["n"]) in pantry or _ing_key(x["n"]) in PANTRY_BASIC) if pantry else 0
    l_ = logs or []
    return {"id": r["id"], "title": r["title"], "cat": r["cat"], "cat_name": RCATS.get(r["cat"], ("📌", r["cat"]))[1], "icon": RCATS.get(r["cat"], ("📌",))[0],
            "prep": r["prep"] or 0, "cook": r["cook"] or 0, "total": (r["prep"] or 0) + (r["cook"] or 0), "serv": r["serv"] or 4, "diff": r["diff"] or 1, "diff_name": RDIFF.get(r["diff"] or 1),
            "tags": [x for x in (r["tags"] or "").split(",") if x], "ingredients": ing, "steps": _rjson(r["steps"], []), "source": r["source"] or "", "note": r["note"] or "",
            "by": r["created_by"], "seed": bool(r["seed"]), "rating": round(sum(x["rating"] for x in l_ if x["rating"]) / max(1, sum(1 for x in l_ if x["rating"])), 1) if any(x["rating"] for x in l_) else None,
            "cooked": len(l_), "last": l_[0]["day"] if l_ else None, "fav": bool(fav), "have": have, "ing_n": len(ing), "photo": r["photo"]}


async def _pantry() -> set:
    return {_ing_key(x) for x in _rjson(await kv_get("pantry"), [])}


@api
async def f_recipes(request, body):
    uid = request["uid"]
    await seed_recipes()
    rows = await db.fetch("SELECT * FROM recipes ORDER BY pos, id")
    logs: dict = {}
    for l_ in await db.fetch("SELECT * FROM recipe_log ORDER BY day DESC, id DESC"):
        logs.setdefault(l_["recipe_id"], []).append(dict(l_))
    favs = set(_rjson(await kv_get(f"rfav:{uid}"), []))
    pantry = await _pantry()
    items = [recipe_out(r, logs.get(r["id"]), r["id"] in favs, pantry) for r in rows]
    t = today()
    ws = t - timedelta(days=t.weekday())
    plan = {f"{p_['day']}|{p_['slot']}": {"recipe_id": p_["recipe_id"], "note": p_["note"] or ""} for p_ in await db.fetch(
        "SELECT * FROM meal_plan WHERE day BETWEEN ? AND ?", d_iso(ws - timedelta(days=7)), d_iso(ws + timedelta(days=13)))}
    return {"items": items, "cats": {k: list(v) for k, v in RCATS.items()}, "tags": RTAGS, "units": RUNITS, "diff": RDIFF, "slots": MEAL_SLOTS,
            "pantry": _rjson(await kv_get("pantry"), []), "plan": plan, "week_start": d_iso(ws), "can_edit": uid in ALL_IDS,
            "today_plan": [{"slot": k, **v} for k, v in ((s_, plan.get(f"{d_iso(t)}|{s_}")) for s_ in MEAL_SLOTS) if v]}


def _parse_ings(v) -> list:
    """[{n,q,u}] yoki matn: har qatorda «nom — miqdor birlik» / «nom 500 g» / «nom»."""
    out = []
    if isinstance(v, list):
        for x in v[:60]:
            if isinstance(x, dict) and str(x.get("n") or "").strip():
                q = x.get("q")
                try:
                    q = float(str(q).replace(",", ".")) if q not in (None, "") else None
                except ValueError:
                    q = None
                out.append({"n": " ".join(str(x["n"]).split())[:80], "q": q, "u": str(x.get("u") or "")[:20]})
        return out
    for ln in str(v or "").splitlines()[:60]:
        ln = ln.strip(" -•\t")
        if not ln:
            continue
        m = re.match(r"^(.*?)[\s—:-]+(\d+(?:[.,]\d+)?)\s*([^\d\s].*)?$", ln)
        if m and m.group(1).strip():
            try:
                out.append({"n": m.group(1).strip()[:80], "q": float(m.group(2).replace(",", ".")), "u": (m.group(3) or "").strip()[:20]})
                continue
            except ValueError:
                pass
        out.append({"n": ln[:80], "q": None, "u": ""})
    return out


@api
async def f_recipe_save(request, body):
    """{id?, title, cat, prep, cook, serv, diff, tags[], ingredients, steps, source, note} | {id, delete} | {id, fav} | {id, cooked:{day, rating, note}} | {log_delete}
       | {pantry:[...]} | {meal:{day, slot, recipe_id|null, note}} | {shop:{ids:[...]} | {week: iso}} — xarid ro'yxatiga yetishmayotgan masalliqlar."""
    uid = request["uid"]
    if uid not in ALL_IDS:
        raise FamError("Faqat oila a’zolari.", 403)
    if "pantry" in body:
        items = [" ".join(str(x).split())[:60] for x in (body.get("pantry") or []) if str(x).strip()][:200]
        await kv_set("pantry", json.dumps(items, ensure_ascii=False))
        return {"ok": True, "pantry": items}
    if body.get("meal"):
        m = body["meal"]
        d = _date(m.get("day"))
        slot = m.get("slot") if m.get("slot") in MEAL_SLOTS else "kechki"
        rid = m.get("recipe_id")
        if rid in (None, "", 0):
            await db.execute("DELETE FROM meal_plan WHERE day=? AND slot=?", d_iso(d), slot)
            return {"ok": True}
        if not await db.fetchrow("SELECT id FROM recipes WHERE id=?", int(rid)):
            raise FamError("Retsept topilmadi.", 404)
        await db.execute("INSERT INTO meal_plan(day, slot, recipe_id, note, by_id) VALUES(?, ?, ?, ?, ?) ON CONFLICT(day, slot) DO UPDATE SET recipe_id=excluded.recipe_id, note=excluded.note, by_id=excluded.by_id",
                         d_iso(d), slot, int(rid), str(m.get("note") or "")[:100] or None, uid)
        return {"ok": True}
    if body.get("shop"):
        sh = body["shop"]
        ids = [int(x) for x in (sh.get("ids") or []) if str(x).isdigit()]
        if sh.get("week"):
            ws = _date(sh["week"])
            ids += [p_["recipe_id"] for p_ in await db.fetch("SELECT recipe_id FROM meal_plan WHERE day BETWEEN ? AND ?", d_iso(ws), d_iso(ws + timedelta(days=6)))]
        if not ids:
            raise FamError("Retsept tanlanmagan.")
        pantry = await _pantry()
        have = {_ing_key(r["title"].split(" — ")[0]) for r in await db.fetch("SELECT title FROM shop WHERE bought=0")}
        agg: dict = {}
        for r in await db.fetch(f"SELECT * FROM recipes WHERE id IN ({', '.join('?' for _ in ids)})", *ids):
            for x in _rjson(r["ingredients"], []):
                k = _ing_key(x["n"])
                if k in pantry or k in PANTRY_BASIC or any(b_ in k for b_ in ("tuz", "murch", "ta’bga")):
                    continue
                a_ = agg.setdefault(k, {"n": re.sub(r"\s*\(.*?\)", "", x["n"]).strip(), "q": 0, "u": x.get("u") or "", "mixed": False})
                if x.get("q") and (a_["u"] == (x.get("u") or "")):
                    a_["q"] += x["q"]
                elif x.get("q"):
                    a_["mixed"] = True
        added = 0
        for k, a_ in agg.items():
            if k in have:
                continue
            q = f" — {a_['q']:g} {a_['u']}".rstrip() if a_["q"] and not a_["mixed"] else ""
            await db.execute("INSERT INTO shop(title, added_by, created_at) VALUES(?, ?, ?)", (a_["n"] + q)[:100], uid, now().strftime("%Y-%m-%d %H:%M"))
            added += 1
        return {"ok": True, "added": added, "skipped": len(agg) - added}
    if body.get("log_delete"):
        l_ = await db.fetchrow("SELECT * FROM recipe_log WHERE id=?", int(body["log_delete"]))
        if not l_ or (l_["by_id"] != uid and not is_manager(uid)):
            raise FamError("Yozuvni kiritgan odam o‘chiradi.", 403)
        await db.execute("DELETE FROM recipe_log WHERE id=?", l_["id"])
        return {"ok": True}
    r = None
    if body.get("id"):
        r = await db.fetchrow("SELECT * FROM recipes WHERE id=?", int(body["id"]))
        if not r:
            raise FamError("Retsept topilmadi.", 404)
    if r and "fav" in body:
        favs = [x for x in _rjson(await kv_get(f"rfav:{uid}"), []) if x != r["id"]] + ([r["id"]] if body.get("fav") else [])
        await kv_set(f"rfav:{uid}", json.dumps(favs))
        return {"ok": True}
    if r and body.get("cooked"):
        c_ = body["cooked"]
        d = _date(c_.get("day"))
        if d > today():
            raise FamError("Kelajakdagi kunni yozib bo‘lmaydi.")
        rating = _pint(c_.get("rating"), "Baho", 1, 5, None) if c_.get("rating") not in (None, "", 0, "0") else None
        await db.execute("INSERT INTO recipe_log(recipe_id, day, by_id, rating, note, created_at) VALUES(?, ?, ?, ?, ?, ?)", r["id"], d_iso(d), uid, rating,
                         " ".join(str(c_.get("note") or "").split())[:300] or None, now().strftime("%Y-%m-%d %H:%M"))
        return {"ok": True}
    if r and body.get("delete"):
        await audit(uid, "delete", "recipe", r["id"], r["title"], {"row": r})
        await db.execute("DELETE FROM recipe_log WHERE recipe_id=?", r["id"])
        await db.execute("DELETE FROM meal_plan WHERE recipe_id=?", r["id"])
        await db.execute("DELETE FROM recipes WHERE id=?", r["id"])
        return {"ok": True}
    title = " ".join(str(body.get("title") or "").split())[:120]
    if len(title) < 2:
        raise FamError("Taom nomini yozing.")
    cat = body.get("cat") if body.get("cat") in RCATS else "ikkinchi"
    ings = _parse_ings(body.get("ingredients"))
    if not ings:
        raise FamError("Masalliqlarni yozing (har qatorda bitta: «guruch — 500 g»).")
    steps = [" ".join(str(x).split())[:600] for x in (body.get("steps") if isinstance(body.get("steps"), list) else str(body.get("steps") or "").splitlines()) if str(x).strip(" -•\t")][:30]
    steps = [x.strip(" -•\t") for x in steps]
    steps = [re.sub(r"^\d+[.)]\s*", "", x) for x in steps]
    if not steps:
        raise FamError("Tayyorlash bosqichlarini yozing (har qatorda bitta).")
    tags = ",".join(x for x in (body.get("tags") or []) if x in RTAGS)
    vals = (title, cat, _pint(body.get("prep"), "Tayyorgarlik", 0, 600, 0), _pint(body.get("cook"), "Pishirish", 0, 900, 0), _pint(body.get("serv"), "Porsiya", 1, 50, 4),
            _pint(body.get("diff"), "Murakkablik", 1, 3, 1), tags, json.dumps(ings, ensure_ascii=False), json.dumps(steps, ensure_ascii=False),
            " ".join(str(body.get("source") or "").split())[:80] or None, str(body.get("note") or "").strip()[:500] or None)
    if r:
        await db.execute("UPDATE recipes SET title=?, cat=?, prep=?, cook=?, serv=?, diff=?, tags=?, ingredients=?, steps=?, source=?, note=? WHERE id=?", *vals, r["id"])
        await audit(uid, "edit", "recipe", r["id"], title, before=r, after=await db.fetchrow("SELECT * FROM recipes WHERE id=?", r["id"]))
        return {"ok": True, "id": r["id"]}
    for x in await db.fetch("SELECT id, title FROM recipes"):
        if book_key(x["title"]) == book_key(title) and not body.get("force"):
            raise FamError(f"Bunday retsept bor: «{x['title']}».", 409, {"dupes": [{"id": x["id"], "title": x["title"]}]})
    pos = ((await db.fetchrow("SELECT COALESCE(MAX(pos), 0) AS m FROM recipes"))["m"] or 0) + 1
    rid = await db.insert("INSERT INTO recipes(title, cat, prep, cook, serv, diff, tags, ingredients, steps, source, note, created_by, created_at, seed, pos) "
                          "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?) RETURNING id", *vals, uid, now().strftime("%Y-%m-%d %H:%M"), pos)
    return {"ok": True, "id": rid}


async def meal_line(d: date) -> str:
    """Ertalabki xabarga: bugungi menyu (reja bo'lsa)."""
    rows = await db.fetch("SELECT m.slot, r.title FROM meal_plan m JOIN recipes r ON r.id = m.recipe_id WHERE m.day=?", d_iso(d))
    if not rows:
        return ""
    order = list(MEAL_SLOTS)
    rows = sorted(rows, key=lambda x: order.index(x["slot"]) if x["slot"] in order else 9)
    return "🍽 Bugungi menyu: " + " · ".join(f"{MEAL_SLOTS[x['slot']].split(' ', 1)[1]} — {esc(x['title'])}" for x in rows)


# ---------------------------- Kunning hikmati ----------------------------
HIKMAT = [   # (matn, manba, bet) — diniy kitoblardan so'zma-so'z (G'azzoliy, Rumiy, Oiz al-Qarniy)
    ('«Qalblardagi xastaliklar, ya’ni yomon tuyg‘ular, yomon fe’llar faqat ilm va amal bilan davolanishi mumkin.»', 'MQ', 3),
    ('«Menimcha, nafsini sindirib, tarbiyalay olgan kimsa, yolg‘iz o‘zi bir shaharni bosib olgan jangchidan ham kuchliroqdir.»', 'MQ', 9),
    ('«Insonlarning eng xayrlisi insonlarga foydali bo‘lganidir. Insonlarning eng yomoni insonlarga zararli bo‘lganidir.»', 'MQ', 34),
    ('«G‘azab bir onda aqlni ishdan chiqaradi, ya’ni jahl kelganda aql ketadi va inson to‘g‘ri gapni anglash qobiliyatini yo‘qotadi.»', 'MQ', 38),
    ('«Marhamatlilarga Alloh marhamat qiladi. Yerdagilarga marhamat qilsangiz, ko‘kdagilar ham sizga marhamat ko‘rsatishadi.»', 'MQ', 47),
    ('«Nechun sen nogiron qushni ta’minlovchi sog‘lom qush bo‘lmaysan? Harakat qiluvchi qush bo‘lsang yanada fazilatli va yanada sharafliroq bo‘larding!» (Ibrohim ibn Adham)', 'MQ', 77),
    ('«Boylik degani mol-mulkning ko‘pligi degani emas, boylik degani ko‘ngilning boyligi deganidir.»', 'MQ', 97),
    ('«Ochko‘zlik — kambag‘allik, qanoat — boylikdir.» (Umar roziyallohu anhu)', 'MQ', 98),
    ('«Fikrlamoq bir oynadir, senga yaxshi va yomon amallaringni ko‘rsatadi.» (Fuzayl)', 'MQ', 135),
    ('«Bir qarorga kelishdan oldin o‘yla, hujumga o‘tishdan oldin tadbir ol, har narsaning avvalida bir kengash et.» (Imom Shofe’iy)', 'MQ', 137),
    ('«Ey Sufyon, yolg‘onchida odamgarchilik yo‘q, hasadchida tinchlik yo‘q, zaifning do‘sti yo‘q, yomon fe’lli odam ulug‘ inson bo‘lolmaydi.» (Ja’far Sodiq)', 'MQ', 165),
    ('«Kimning minnatini olmasang, unga teng bo‘lursan. Istagan kishingga muhtoj bo‘l — uning asiri bo‘lursan. Xohlagan kishingga ehson et — amiri bo‘lursan.»', 'MQ', 179),
    ('«Shunday bir inson bo‘lginki, oyog‘ing yerda, g‘ayrat va shijoating yulduzlarda bo‘lsin.»', 'MQ', 179),
    ('«Birovni sening yoningda yomonlagan odam seni ham birovning yonida yomonlaydi. Boshqa birov haqida senga gap keltirgan odam sen haqingda ham kimgadir gap yetkazadi.» (Xalil ibn Ahmad)', 'MQ', 208),
    ('«Qilayotgan ishingning yakuni haqida o‘yla. Agar foydali bo‘lsa, davom ettir. Oxiri qandayligi qorong‘i bo‘lsa, tark et.»', 'MQ', '236–237-betlar'),
    ('«Kishi ilm o‘rganishda davom etayotgan pallada olimdir. Olim bo‘ldim, endi bas, deb xulosa chiqargan chog‘idan boshlab johildir.» (Ibn Muborak)', 'MQ', 245),
    ('«Siz mollaringiz bilan insonlarni huzur-halovatga yetkaza olmaysiz. Ularni ochiq chehra, kular yuz va go‘zal axloq bilan huzur-halovatga yetkazasiz.»', 'MQ', 247),
    ('«Yanglishganlarni xatolari uchun ayblama. O‘z xatolaringga yig‘la.» (Xizrning Musoga o‘giti)', 'MQ', 248),
    ('«Minnat yaxshilikning ofatidir. Yaxshilik qilgan kishi, bu yaxshiligini yashirishi va unutishi kerak.»', 'MQ', 252),
    ('«Band uz, ozod bo‘lgil, ey o‘g‘il, / Necha bo‘lgaysan zaru zevarga qul.»', 'M1', 45),
    ('«Hech haris ko‘z ko‘zasi to‘lgan emas, / To sadaf qone’ emas, purdur emas.»', 'M1', 46),
    ('«Oyinang bilgil nechun g‘ammoz emas, / Chunki zang bor yuzida, mumtoz emas.»', 'M1', 56),
    ('«Ista Ollohdan tavfiqi adab, / Beadabga lutf qilmas hech Rab.»', 'M1', 74),
    ('«Beadab bir o‘zni solmas chohga, / Balki o‘t qo‘ygay butun ofoqqa.»', 'M1', 74),
    ('«So‘fiy — ibnul vaqt erur, ey Oshno, / „Erta“ deb aytmoq tariyqatda xato.»', 'M1', 94),
    ('«Orzu qil, lek bil andozasin, / Tog‘ gumon etma somonning parchasin.»', 'M1', 97),
    ('«Bu jahon — tog‘, so‘ylagan har bir so‘zing, / Senga qaytar, tinglagaysan sen o‘zing.»', 'M1', 122),
    ('«Kimsa gar bir kimsaning aybin ko‘rar, / Ul jahannam o‘tiga yuzin burar.»', 'M1', 160),
    ('«Dedi payg‘ambar baland ovozda: / „Bog‘la norni, so‘ng tavakkul sozla“.»', 'M1', 207),
    ('«Sa’y — qudrat ne’matin shukri erur, / Jabr — Haq ne’matlarin inkordur.»', 'M1', 223),
    ('«Kel, tavakkul ayla har bir korga, / Ek ziroat, so‘ng suyan Jabborga.»', 'M1', 228),
    ('«Har birining ilkida bo‘lsaydi sham, / Ixtilof bo‘lmasdi zohir zarra ham.»', 'M3', 115),
    ('«Ibtidoda intihoni ko‘r hama, / Ro‘zi mahsharda pushaymon aylama.»', 'M3', 146),
    ('«Men boqib avval, keyin qo‘ygum qadam, / Munkimasmen, yo‘lda muk tushmasmanam.»', 'M3', 157),
    ('«So‘rmasang, asror ayon bo‘lgay o‘zi, / Sabru bardosh manzilingga eltgusi.»', 'M3', 165),
    ('«Ne bo‘lur ish so‘ngiga yetgach tayin, / Oqil avvaldan bilur, johil keyin.»', 'M3', 195),
    ('«Mol sotib olsang, anga voris o‘zing, / Tortib olsang, o‘g‘risen, horis o‘zing.»', 'M3', 211),
    ('«Andak-andak suv o‘g‘irlaydir havo, / Shul yo‘sin dining o‘g‘irlar bedavo.»', 'M3', 229),
    ('«Har matoh narxini ilg‘aydir ko‘zing, / Qiymatingni bilmasang, nodon o‘zing.»', 'M3', 234),
    ('«Necha bir ish mushkul erdi boshida, / Hammasi hal bo‘ldi jur’at qoshida.»', 'M3', 258),
    ('«Lek kitobdin muddao bolish emas, / Muddao ilmu ma’rifat har nafas.»', 'M3', 263),
    ('«So‘rdilar: ustoz, tasavvuf ne emish? / Dedi: g‘am kelganda fe’lni keng qilish.»', 'M3', 287),
    ('«Qudrating bordir, ani xarj aylagil, / Qudrating borida o‘zni shaylagil.»', 'M3', 291),
    ('«O‘ylab ish qilmoq magar Rahmon ishi, / Hovliqish — hovliqma ul shayton ishi.»', 'M3', 308),
    ('«Sabru bardoshdin kelur baxtu samar, / Ul — tuxum, davlat — qanotli qush magar.»', 'M3', 309),
    ('«Aylama xarjingni andoq behisob, / Xarj etar chog‘ida avval qil hisob.»', 'M3', 328),
    ('«Dedi Payg‘ambar: eshikni muttasil, / Qoq erinmasdan, ochilg‘ay senga ul.»', 'M3', 419),
    ('«Kun buguningdir, bu so‘z hayotni go‘zal suratda ko‘rishni istagan inson uchun saodat lug‘atida eng go‘zal so‘zdir.»', 'MB', 9),
    ('«Zakovat va qobiliyat egasi ziyonni foydaga aylantiradi, qo‘rqoq johil esa bir musibatni ikki musibatga aylantiradi.»', 'MB', 18),
    ('«...agar senga birov limon suvi to‘la idish bersa, sen o‘sha suvga shakar solgin...»', 'MB', 19),
    ('«Hasadgo‘y olovni yoqib, so‘ngra o‘zi unga tushib yonadi.»', 'MB', 28),
    ('«Senga nasihatim, bu kurrayi zaminni yolg‘iz boshingga ko‘tarma, hodisalarni ichingga emas, yerga tashlagin.»', 'MB', 38),
    ('«Demak, sening haqiqiy qiymating zehnu zakovatingdir, solih amallaringdir, yetkizgan foydang va chiroyli xulqingdir.»', 'MB', 42),
    ('«Agar sen o‘zingni kichik ishlar uchun yaratilganman, deb e’tiqod qilsang, hayotingda faqat kichik narsalarga erishasan.»', 'MB', 54),
    ('«Qiyinchilik xuddi qopag‘on it kabidir, agar u seni undan qo‘rqayotganingni, ortingga qaytmoqchi ekanligingni sezib qolsa, hurib, ortingdan chopadi.»', 'MB', '55–56-betlar'),
    ('«Agar so‘zlaring boshqalarga ta’sirli bo‘lishini istasang, avval uning cho‘g‘ida o‘zing yonib ko‘r, ta’sirlanib ko‘r.»', 'MB', '59–60-betlar'),
    ('«Tongga kirsang, tunni kutma, tunga yetsang — tongni kutma.» (mashoyixlar so‘zi)', 'MB', 74),
    ('«Ulug‘likka orzu bilan, uyqudagi tush bilan emas qat’iyat va matonat bilan yetiladi.»', 'MB', 102),
    ('«Kitob — xolis hamsuhbat, aldamaydigan do‘st, malol olmaydigan hamroh...» (Johiz)', 'MB', 112),
    ('«Dono odam suv kabidir. U xarsangga to‘qnashmaydi, balki uning o‘ng, so‘l, ust va ostidan aylanib o‘tadi.»', 'MB', 121),
    ('«Bir piyola suvga arzimagan podshohlikni nima keragi bor?» (Ibn Sammok, Horun ar-Rashidga)', 'MB', 122),
]


def hikmat_pool() -> list:
    seen, out = set(), []
    # faqat diniy manbalar: HIKMAT + QUOTES (G'azzoliy, Attor, Baxtiyor oila); MOTIV (dunyoviy) kirmaydi
    for t, s_, p_ in HIKMAT + [x for v in QUOTES.values() for x in v]:
        if t not in seen:
            seen.add(t)
            out.append({"text": t, "src": SRC[s_], "page": p_ if isinstance(p_, str) else f"{p_}-bet", "by": None})
    return out


async def hikmat_of(d: date) -> dict:
    pool = hikmat_pool()
    own = _rjson(await kv_get("hikmat_user"), [])
    for i, u in enumerate(own):
        pool.append({"text": u.get("text") or "", "src": u.get("source") or "Oilamizdan", "page": "", "by": u.get("by"), "uidx": i})
    n = len(pool)
    # deterministik: oila uchun bir xil; qo'shni kunlar bir-biridan uzoq indekslarga tushadi
    i = (d.toordinal() * 7919 + 13) % n
    x = dict(pool[i])
    x.update({"date": d_iso(d), "idx": i, "total": n, "own": len(own)})
    return x


@api
async def f_hikmat(request, body):
    """GET ?d= — kunning hikmati; ?list=1 — oilaviy (o'zimiz qo'shgan) hikmatlar. POST {text, source} — qo'shish; {delete: idx}."""
    uid = request["uid"]
    if request.method == "POST":
        items = _rjson(await kv_get("hikmat_user"), [])
        if "delete" in body:
            i = _pint(body.get("delete"), "Hikmat", 0, 100000, None)
            if i is None or i >= len(items):
                raise FamError("Hikmat topilmadi.", 404)
            if items[i].get("by") != uid and not is_manager(uid):
                raise FamError("Qo‘shgan odam yoki Menejer o‘chiradi.", 403)
            items.pop(i)
            await kv_set("hikmat_user", json.dumps(items, ensure_ascii=False))
            return {"ok": True}
        text = " ".join(str(body.get("text") or "").split())[:400]
        if len(text) < 10:
            raise FamError("Hikmat matnini yozing (kamida 10 ta belgi).")
        if any(book_key(text) == book_key(x.get("text")) for x in items):
            raise FamError("Bu hikmat allaqachon bor.")
        items.append({"text": text, "source": " ".join(str(body.get("source") or "").split())[:80], "by": uid, "at": d_iso(today())})
        await kv_set("hikmat_user", json.dumps(items, ensure_ascii=False))
        return {"ok": True, "n": len(items)}
    if request.query.get("list"):
        items = _rjson(await kv_get("hikmat_user"), [])
        return {"items": [{"idx": i, **x, "by_name": member_name(x.get("by")), "can_del": x.get("by") == uid or is_manager(uid)} for i, x in enumerate(items)],
                "total": len(hikmat_pool()) + len(items)}
    d = _date(request.query.get("d")) if request.query.get("d") else today()
    if d > today():
        d = today()
    return await hikmat_of(d)


# ---------------------------- 🎓 Kurs: katta maqsad → bosqich → hafta → kunlik dars ----------------------------
# Darslar kodda emas — kurs/<kalit>/ papkasidagi JSON fayllarda: plan.json (to'liq reja) va w01.json, w02.json ... (kunlik darslar).
# Keyingi oy darslari tayyor bo'lsa — shu papkaga yangi fayl qo'shiladi, kod o'zgarmaydi.
KURS_DIR = Path(__file__).parent / "kurs"
KURS_MODEL = (os.getenv("KURS_MODEL") or os.getenv("COACH_MODEL") or "claude-sonnet-5-5").strip()
ANTHROPIC_KEY = (os.getenv("ANTHROPIC_API_KEY") or "").strip()
GEMINI_KEY = (os.getenv("GEMINI_API_KEY") or "").strip()
GEMINI_MODEL = (os.getenv("GEMINI_MODEL") or "gemini-2.5-flash").strip()
GEMINI_TEXT_MODEL = (os.getenv("GEMINI_TEXT_MODEL") or "gemini-flash-lite-latest").strip()      # 🧑‍🏫 Ustoz suhbati (bepul tarif)
# bepul tarifli AI'lar (OpenAI bilan mos): kalit → (nomi, manzil, kalit muhit nomi, model muhit nomi, standart model, token maydoni)
TUTOR_OAI = {
    "groq": ("Groq", "https://api.groq.com/openai/v1/chat/completions", "GROQ_API_KEY", "GROQ_MODEL", "openai/gpt-oss-120b", "max_completion_tokens"),
    "mistral": ("Mistral", "https://api.mistral.ai/v1/chat/completions", "MISTRAL_API_KEY", "MISTRAL_MODEL", "mistral-small-latest", "max_tokens"),
    "openrouter": ("OpenRouter", "https://openrouter.ai/api/v1/chat/completions", "OPENROUTER_API_KEY", "OPENROUTER_MODEL", "google/gemma-4-31b-it:free", "max_tokens"),
    "nvidia": ("NVIDIA", "https://integrate.api.nvidia.com/v1/chat/completions", "NVIDIA_API_KEY", "NVIDIA_MODEL", "mistralai/mistral-large-4-1t-a52b", "max_tokens"),
    "cohere": ("Cohere", "https://api.cohere.ai/compatibility/v1/chat/completions", "COHERE_API_KEY", "COHERE_MODEL", "command-a-03-2025", "max_tokens"),
}
TUTOR_KEYS = {k: (os.getenv(v[2]) or "").strip() for k, v in TUTOR_OAI.items()}
TUTOR_MODELS = {k: (os.getenv(v[3]) or v[4]).strip() for k, v in TUTOR_OAI.items()}
KURS_AI_DAY = 8          # kuniga Writing/Speaking tekshiruvi (har a'zoga)
KURS_ASK_DAY = 20        # kuniga ustozga savol
SRS_STEPS = (1, 2, 4, 7, 15, 30)      # so'z takrorlash oraliqlari (kun)
QUIZ_KINDS = ("vocab", "grammar", "reading", "listening", "review")
FREE_KINDS = ("writing", "speaking")
_kurs: dict = {}


def kurs_load():
    _kurs.clear()
    if not KURS_DIR.exists():
        return
    for d in sorted(p for p in KURS_DIR.iterdir() if p.is_dir()):
        try:
            plan = json.loads((d / "plan.json").read_text(encoding="utf-8"))
        except Exception as e:
            log.warning("Kurs rejasi o'qilmadi (%s): %s", d.name, e)
            continue
        days = {}
        for f in sorted(d.glob("w*.json")):
            try:
                for L in json.loads(f.read_text(encoding="utf-8")):
                    days[int(L["day"])] = L
            except Exception as e:
                log.warning("Kurs darslari o'qilmadi (%s): %s", f.name, e)
        mocks = {}
        for f in sorted(d.glob("m*.json")):
            try:
                m = json.loads(f.read_text(encoding="utf-8"))
                mocks[int(m["n"])] = m
            except Exception as e:
                log.warning("Mock o'qilmadi (%s): %s", f.name, e)
        try:
            topics = json.loads((d / "topics.json").read_text(encoding="utf-8")) if (d / "topics.json").exists() else []
        except Exception:
            topics = []
        plan["key"] = plan.get("key") or d.name
        _kurs[plan["key"]] = {"plan": plan, "days": days, "mocks": mocks, "topics": topics}
        kurs_post_load(_kurs[plan["key"]])


def kurs_get(key):
    if not _kurs:
        kurs_load()
    c = _kurs.get(key)
    if not c:
        raise FamError("Kurs topilmadi.", 404)
    return c


def _norm_ans(s) -> str:
    s = str(s or "").lower().replace("ё", "е").replace("’", "'").replace("‘", "'").strip()
    s = re.sub(r"[^\w' ]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return re.sub(r"^(the|a|an) ", "", s).replace(" ", "")          # ortiqcha bo'shliq xato emas


def ans_ok(q: dict, given) -> bool:
    if given is None or str(given).strip() == "":
        return False
    if q.get("t") in ("mcq", "tfng", "ynng"):
        return str(given).strip().upper() == str(q["a"]).strip().upper()
    g = _norm_ans(given)
    return any(g == _norm_ans(a) for a in str(q["a"]).split("|"))


def band_of(pct: float) -> float:
    """Reading/Listening foizidan taxminiy IELTS ball (40 savollik shkalaga yaqin)."""
    for lim, b in ((97, 9.0), (89, 8.5), (82, 8.0), (75, 7.5), (67, 7.0), (60, 6.5), (52, 6.0), (42, 5.5), (33, 5.0), (25, 4.5), (17, 4.0)):
        if pct >= lim:
            return b
    return 3.5


def block_public(b: dict, done: bool) -> dict:
    """Javoblar faqat topshirilgandan keyin ochiladi."""
    out = {k: v for k, v in b.items() if k not in ("qs", "script", "model")}
    if b.get("qs") is not None:
        if b["kind"] == "speaking":
            out["qs"] = b["qs"]
        else:
            out["qs"] = [q if done else {k: v for k, v in q.items() if k not in ("a", "why")} for q in b["qs"]]
    if b["kind"] == "listening":
        out["script"] = b["script"] if done else None          # matn javobdan keyin ko'rinadi
        out["audio"] = audio_lines(b)                          # ovoz uchun (ekranda ko'rsatilmaydi)
    if b.get("model") is not None:
        out["model"] = b["model"] if done else None
    return out


def audio_lines(b: dict) -> list:
    v = b.get("voices") or {}
    out = []
    for x in str(b.get("script") or "").split("\n"):
        m = re.match(r"\s*([A-Z])\s*:\s*(.+)", x)
        if m:
            out.append({"s": m.group(1), "v": v.get(m.group(1), "female"), "t": m.group(2).strip()})
        elif x.strip():
            out.append({"s": "A", "v": v.get("A", "female"), "t": x.strip()})
    return out


async def kurs_mini(uid):
    """«Bugun» sahifasi uchun: bugungi dars holati."""
    if not _kurs:
        kurs_load()
    for key, c in _kurs.items():
        enr = await kurs_enr(uid, key)
        if not enr:
            continue
        prog = await kurs_prog(uid, key)
        s = kurs_summary(c, prog, enr)
        L = c["days"].get(s["cur"])
        if not L:
            return {"key": key, "title": c["plan"]["title"], "n": s["cur"], "ready": False}
        done = [b for b in L["blocks"] if b["id"] in prog.get(s["cur"], {})]
        return {"key": key, "title": c["plan"]["title"], "n": s["cur"], "ready": True, "lesson": L["title"], "done": len(done), "total": len(L["blocks"]),
                "min_left": sum(int(b.get("min") or 0) for b in L["blocks"] if b not in done), "behind": s["cal"] - s["cur"]}
    return None


_EN_CACHE: dict = {}


@api
async def f_robot(request, body):
    """🤖 Robotga savol: ilovadan foydalanish bo'yicha bepul AI javobi (robot_ai.py)."""
    import robot_ai
    try:
        return await robot_ai.javob(request["uid"], body, oila=True)
    except robot_ai.Xato as e:
        raise FamError(str(e), e.status)


async def page_en(request):
    """🌐 Ilovaning inglizcha rejimi uchun lug'at (o'zbekcha → inglizcha)."""
    p = WEBAPP.parent / "oila_en.json"
    if not p.exists():
        raise web.HTTPNotFound()
    import gzip
    st = p.stat()
    k = (st.st_mtime_ns, st.st_size)
    if _EN_CACHE.get("key") != k:
        raw = p.read_bytes()
        _EN_CACHE.update(key=k, raw=raw, gz=gzip.compress(raw, 9), etag=f'"en-{st.st_mtime_ns:x}-{st.st_size:x}"')
    headers = {"Cache-Control": "no-cache", "ETag": _EN_CACHE["etag"], "Vary": "Accept-Encoding"}
    if _EN_CACHE["etag"] in request.headers.get("If-None-Match", ""):
        return web.Response(status=304, headers=headers)
    if "gzip" in request.headers.get("Accept-Encoding", "").lower():
        headers["Content-Encoding"] = "gzip"
        return web.Response(body=_EN_CACHE["gz"], content_type="application/json", charset="utf-8", headers=headers)
    return web.Response(body=_EN_CACHE["raw"], content_type="application/json", charset="utf-8", headers=headers)


AUD_NAME = re.compile(r"^[a-z0-9_-]{1,40}$")


async def page_audio(request):
    """🔊 Kurs audiosi (oldindan tayyorlangan inglizcha ovoz): /oila/audio/<kurs>/<w01>.m4a | .json | packs.json. Range qo'llab-quvvatlanadi."""
    course, name = request.match_info["course"], request.match_info["name"]
    if not AUD_NAME.match(course):
        raise web.HTTPNotFound()
    d = KURS_DIR / course / "audio"
    hdr = {"Cache-Control": "public, max-age=604800"}
    if name == "packs.json":
        packs = set(p.stem for p in d.glob("*.json")) if d.is_dir() else set()
        packs |= {n.rsplit(".", 1)[0] for (c, n) in (await aud_registered()) if c == course and n.endswith(".json")}
        return web.json_response({"packs": sorted(packs)}, headers={"Cache-Control": "no-cache"})
    stem, _, ext = name.rpartition(".")
    if ext not in ("m4a", "json") or not AUD_NAME.match(stem):
        raise web.HTTPNotFound()
    f = d / f"{stem}.{ext}"
    info = await _kvj(f"kaudio:{course}:{stem}.{ext}", None)
    if info and not aud_is_current(course, f"{stem}.{ext}", info):
        aud_schedule(course, f"{stem}.{ext}", info, request.app.get("fam_bot"))   # kanaldagi fayl ustun — fonda yuklanadi
        # yangi versiya yuklanguncha ESKI faylni bermaymiz: aks holda yangi .json vaqtlari eski ovozga tushib, boshqa so'z eshitilardi
        # (telefon esa eski faylni yangi manzil ostida 7 kunga keshlab olardi)
        raise web.HTTPServiceUnavailable(headers={"Retry-After": "5", "Cache-Control": "no-store"}, text="Audio yuklanmoqda")
    if not f.is_file():
        raise web.HTTPNotFound()
    if ext == "json" and (stem[:1] in ("l", "k") or "_v" in stem):      # Lug‘at unit / kitob audiosi ochildi — ovoz faylini oldindan tayyorlab qo'yamiz
        mi = await _kvj(f"kaudio:{course}:{stem}.m4a", None)
        if mi and not aud_is_current(course, f"{stem}.m4a", mi):
            aud_schedule(course, f"{stem}.m4a", mi, request.app.get("fam_bot") or _AUD["bot"])
    hdr["Content-Type"] = "audio/mp4" if ext == "m4a" else "application/json; charset=utf-8"
    if ext == "json":                  # ko'rsatkich kichik — keshlanmaydi; m4a esa ?v=<versiya> bilan so'raladi (yangi ovoz chiqsa, eskisi aralashmasin)
        hdr["Cache-Control"] = "no-cache"
    return web.FileResponse(f, headers=hdr)


async def page_tinglash(request):
    """Telegram ichida ovoz bo'lmasa — Listening shu sahifada (oddiy brauzerda) o'qiladi. Faqat ovoz; matn ko'rsatilmaydi."""
    try:
        c = kurs_get(request.query.get("c") or "")
        L = c["days"].get(int(request.query.get("d") or 0)) or {}
        b = next(x for x in L.get("blocks", []) if x["id"] == request.query.get("b"))
    except Exception:
        raise web.HTTPNotFound()
    lines = json.dumps(audio_lines(b), ensure_ascii=False).replace("</", "<\\/")
    t = esc(b.get("title"))
    return web.Response(content_type="text/html", text=f"""<!doctype html><html lang="uz"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{t}</title><style>body{{font:16px system-ui,sans-serif;margin:0;padding:28px 18px;background:#F6F3EE;color:#1F2A2E;text-align:center}}
h1{{font-size:19px}}button{{font:inherit;padding:14px 22px;border-radius:14px;border:0;background:#1F2A2E;color:#fff;margin:6px;font-weight:600}}
.s button{{background:#fff;color:#1F2A2E;border:1px solid #ddd;padding:8px 14px}}.s button.on{{background:#1F2A2E;color:#fff}}p{{color:#55605F}}</style></head><body>
<h1>🎧 {t}</h1><p id="st">Tinglang, so‘ng ilovaga qaytib savollarga javob bering.</p>
<div><button id="pl">▶️ Tinglash</button><button id="sp">⏹</button></div>
<div class="s"><button data-r="0.8">0.8×</button><button data-r="0.9" class="on">0.9×</button><button data-r="1">1×</button></div>
<script>const L={lines};let R=0.9,i=0;const st=document.getElementById("st");
function vs(){{const v=speechSynthesis.getVoices().filter(x=>/^en/i.test(x.lang));const gb=v.filter(x=>/GB/i.test(x.lang));const p=gb.length?gb:v;
const f=p.find(x=>/female|woman|libby|sonia|susan|serena|kate|martha/i.test(x.name))||p[0];const m=p.find(x=>/male|man|ryan|daniel|thomas|george|arthur/i.test(x.name)&&x!==f)||p[1]||p[0];return{{female:f,male:m}};}}
function go(){{if(i>=L.length){{st.textContent="Tugadi. Ilovaga qaytib javob bering.";return;}}const V=vs();const u=new SpeechSynthesisUtterance(L[i].t);u.lang="en-GB";u.rate=R;
const vv=V[L[i].v]||V.female;if(vv)u.voice=vv;u.onend=()=>{{i++;setTimeout(go,350);}};st.textContent=`${{i+1}} / ${{L.length}}`;speechSynthesis.speak(u);}}
document.getElementById("pl").onclick=()=>{{speechSynthesis.cancel();i=0;go();}};document.getElementById("sp").onclick=()=>{{speechSynthesis.cancel();i=L.length;st.textContent="To‘xtatildi";}};
document.querySelectorAll("[data-r]").forEach(b=>b.onclick=()=>{{R=+b.dataset.r;document.querySelectorAll("[data-r]").forEach(x=>x.classList.toggle("on",x===b));}});
if(!("speechSynthesis" in window))st.textContent="Bu brauzerda ovoz yo‘q — Chrome’da oching.";</script></body></html>""")


def kurs_cal_day(start: str) -> int:
    return (today() - d_parse(start)).days + 1


async def kurs_enr(uid, key):
    return await db.fetchrow("SELECT * FROM kurs_enroll WHERE user_id=? AND course=?", uid, key)


async def kurs_prog(uid, key) -> dict:
    rows = await db.fetch("SELECT day, block, score, total, band, at FROM kurs_prog WHERE user_id=? AND course=?", uid, key)
    out = {}
    for r in rows:
        out.setdefault(r["day"], {})[r["block"]] = r
    return out


def _day_blocks(c, n) -> list:
    L = c["days"].get(n)
    return [b["id"] for b in L["blocks"]] if L else []


def kurs_summary(c, prog: dict, enr) -> dict:
    plan = c["plan"]
    nweeks = len(plan["weeks"])
    total_days = nweeks * 7
    cal = max(1, min(total_days, kurs_cal_day(enr["start"]))) if enr else 1
    cur = None
    for n in range(1, total_days + 1):
        bl = _day_blocks(c, n)
        if not bl or any(b not in prog.get(n, {}) for b in bl):
            cur = n
            break
    cur = cur or total_days

    def day_pct(n):
        bl = _day_blocks(c, n)
        if not bl:
            return 0.0
        return sum(1 for b in bl if b in prog.get(n, {})) / len(bl)
    weeks = []
    for w in plan["weeks"]:
        ds = range(7 * (w["n"] - 1) + 1, 7 * w["n"] + 1)
        p = sum(day_pct(n) for n in ds) / 7
        s0 = d_parse(enr["start"]) + timedelta(days=7 * (w["n"] - 1)) if enr else d_parse(w["start"])
        weeks.append({**w, "pct": round(100 * p), "ready": sum(1 for n in ds if n in c["days"]),
                      "start": d_iso(s0), "end": d_iso(s0 + timedelta(days=6)),
                      "days": [{"n": n, "pct": round(100 * day_pct(n)), "title": (c["days"].get(n) or {}).get("title")} for n in ds]})
    phases = []
    for ph in plan["phases"]:
        ws = [w for w in weeks if ph["weeks"][0] <= w["n"] <= ph["weeks"][1]]
        phases.append({**ph, "pct": round(sum(w["pct"] for w in ws) / len(ws)) if ws else 0, "start": ws[0]["start"], "end": ws[-1]["end"]})
    done_blocks = sum(len(v) for v in prog.values())
    all_blocks = sum(len(_day_blocks(c, n)) or 6 for n in range(1, total_days + 1))
    return {"cal": cal, "cur": cur, "behind": cal - cur, "total_days": total_days, "pct": (lambda x: round(x, 1) if 0 < x < 10 else round(x))(100 * done_blocks / all_blocks) if all_blocks else 0,
            "weeks": weeks, "phases": phases, "ready": max(c["days"]) if c["days"] else 0}


def kurs_streak(dates: set) -> int:
    d, n = today(), 0
    if d_iso(d) not in dates:
        d -= timedelta(days=1)
    while d_iso(d) in dates:
        n += 1
        d -= timedelta(days=1)
    return n


async def kurs_stats(uid, key, c) -> dict:
    rows = await db.fetch("SELECT day, block, score, total, band, data, at FROM kurs_prog WHERE user_id=? AND course=?", uid, key)
    dates = {str(r["at"])[:10] for r in rows if r["at"]}
    mins = 0
    acc: dict = {}
    qt: dict = {}
    tests = {}
    wband = []
    for r in rows:
        L = c["days"].get(r["day"]) or {}
        b = next((x for x in L.get("blocks", []) if x["id"] == r["block"]), None)
        if not b:
            continue
        mins += int(b.get("min") or 0)
        k = b["kind"]
        if k in QUIZ_KINDS and r["total"]:
            a = acc.setdefault(k, [0, 0])
            a[0] += r["score"] or 0
            a[1] += r["total"]
            try:
                oks = (json.loads(r["data"] or "{}").get("ok") or [])
            except ValueError:
                oks = []
            for q, ok in zip(b.get("qs") or [], oks):
                t_ = qt.setdefault(q.get("t"), [0, 0])
                t_[0] += 1 if ok else 0
                t_[1] += 1
        if r["day"] % 7 == 0 and k in ("reading", "listening", "writing", "speaking"):
            w = tests.setdefault(r["day"] // 7, {"week": r["day"] // 7})
            if k in ("reading", "listening") and r["total"]:
                w[k] = band_of(100 * (r["score"] or 0) / r["total"])
            elif r["band"] is not None:
                w[k] = float(r["band"])
        if k == "writing" and r["band"] is not None:
            wband.append(float(r["band"]))
    for w in tests.values():
        vs = [w[k] for k in ("reading", "listening", "writing", "speaking") if k in w]
        w["overall"] = int(sum(vs) / len(vs) * 2 + 0.5) / 2 if vs else None      # IELTS: .25 → .5, .75 → keyingi butun
    for x in await mock_results(uid, key, c):
        tests[x["n"]] = {**x, "mock": True}
        if x.get("writing") is not None:
            wband.append(x["writing"])
    dates = await kurs_dates(uid, key)
    return {"streak": kurs_streak(dates), "minutes": mins, "active_days": len(dates),
            "acc": {k: round(100 * v[0] / v[1]) for k, v in acc.items() if v[1]},
            "qtypes": {k: {"pct": round(100 * v[0] / v[1]), "n": v[1]} for k, v in qt.items() if v[1]},
            "tests": sorted(tests.values(), key=lambda x: x["week"]), "writing_band": wband[-1] if wband else None}


async def srs_due(uid, key) -> int:
    r = await db.fetchrow("SELECT COUNT(*) AS n FROM kurs_words WHERE user_id=? AND course=? AND due<=?", uid, key, d_iso(today()))
    return int((r or {}).get("n") or 0)


@api
async def f_kurs(request, body):
    uid = request["uid"]
    if not _kurs:
        kurs_load()
    key = request.query.get("c") or next(iter(_kurs), None)
    if not key:
        return {"courses": [], "enrolled": False}
    c = kurs_get(key)
    enr = await kurs_enr(uid, key)
    plan = c["plan"]
    res = {"courses": [{"key": k, "title": v["plan"]["title"]} for k, v in _kurs.items()], "key": key, "title": plan["title"], "goal": plan["goal"],
           "from_band": plan.get("from_band"), "plan_start": plan["start"], "plan_end": plan["end"], "minutes": plan.get("minutes", 120),
           "ai": bool(ANTHROPIC_KEY), "tutor": bool(tutor_on()), "gem": bool(GEMINI_KEY and ANTHROPIC_KEY), "enrolled": bool(enr),
           "wcards": await wcard_counts(uid, key) if enr else None, "kmin_today": await app_time_sec(uid, d_iso(today()), "kurs") // 60 if enr else 0}
    prog = await kurs_prog(uid, key) if enr else {}
    res["sum"] = kurs_summary(c, prog, enr)
    if not enr:
        return res
    s = res["sum"]
    res["enr"] = {"start": enr["start"], "exam": enr["exam"], "target": enr["target"]}
    res["exam_in"] = (d_parse(enr["exam"]) - today()).days if enr["exam"] else None
    L = c["days"].get(s["cur"])
    res["today"] = {"n": s["cur"], "title": L["title"], "focus": L.get("focus"),
                    "blocks": [{"id": b["id"], "kind": b["kind"], "title": b["title"], "min": b.get("min"), "done": b["id"] in prog.get(s["cur"], {})}
                               for b in L["blocks"]]} if L else None
    res["video_today"] = await vid_info(uid, key, s["cur"]) if L else None
    res["stats"] = await kurs_stats(uid, key, c)
    res["srs"] = await srs_due(uid, key)
    res["mist"] = int((await db.fetchrow("SELECT COUNT(*) AS n FROM kurs_mist WHERE user_id=? AND course=?", uid, key) or {}).get("n") or 0)
    res["duel"] = await kurs_duel(uid, key)
    res["talk"] = talk_topic(c, enr)
    res["wmap"] = await writing_map(uid, key)
    mr = {x["n"]: x for x in await mock_results(uid, key, c)}
    res["mocks"] = [{"n": n_, "title": m_["title"], "day": 7 * n_, "open": mock_unlocked(s, n_), "done": bool(mr.get(n_, {}).get("done")),
                     "overall": mr.get(n_, {}).get("overall")} for n_, m_ in sorted(c["mocks"].items())]
    res["notify_on"] = (await kurs_notify_get(uid))["on"]
    res["coins"] = await coin_balance(uid, key)
    # 🎓 kurs natijalari — hamma a'zoga ko'rinadi (turmush o'rtog'i birinchi)
    sp = spouse_of(uid)
    res["partners"] = []
    for o in sorted([x for x in FAMILY_IDS if x != uid], key=lambda x: x != sp):
        e2 = await kurs_enr(o, key)
        if e2:
            p2 = await kurs_prog(o, key)
            s2 = kurs_summary(c, p2, e2)
            st2 = await kurs_stats(o, key, c)
            res["partners"].append({"id": o, "name": member_name(o), "cur": s2["cur"], "pct": s2["pct"], "streak": st2["streak"],
                                    "last": (st2["tests"][-1].get("overall") if st2["tests"] else None)})
    if res["partners"]:
        res["partner"] = res["partners"][0]
    return res


@api
async def f_kurs_save(request, body):
    uid = request["uid"]
    key = str(body.get("c") or "")
    c = kurs_get(key)
    act = body.get("action")
    if act == "enroll":
        st = _date(body.get("start")) if body.get("start") else today()
        ex = _date(body.get("exam")) if body.get("exam") else d_parse(c["plan"]["end"])
        if not (today() - timedelta(days=60) <= st <= today() + timedelta(days=60)):
            raise FamError("Boshlanish sanasi noto‘g‘ri.")
        if ex <= st:
            raise FamError("Imtihon sanasi boshlanishdan keyin bo‘lsin.")
        tg_ = str(body.get("target") or "7.0")[:6]
        await db.execute("INSERT INTO kurs_enroll(user_id, course, start, exam, target, created_at) VALUES(?, ?, ?, ?, ?, ?) "
                         "ON CONFLICT(user_id, course) DO UPDATE SET start=excluded.start, exam=excluded.exam, target=excluded.target",
                         uid, key, d_iso(st), d_iso(ex), tg_, now().isoformat(timespec="seconds"))
        return {"ok": True}
    if act == "leave":
        for t_ in ("kurs_enroll", "kurs_prog", "kurs_words", "kurs_chat", "kurs_mist", "kurs_log", "kurs_mock", "kurs_coins"):
            await db.execute(f"DELETE FROM {t_} WHERE user_id=? AND course=?", uid, key)
        return {"ok": True}
    raise FamError("Noma’lum amal.")


@api
async def f_kurs_day(request, body):
    uid = request["uid"]
    key = request.query.get("c") or ""
    c = kurs_get(key)
    if not await kurs_enr(uid, key):
        raise FamError("Avval kursga yoziling.", 403)
    n = int(request.query.get("d") or 0)
    L = c["days"].get(n)
    if not L:
        raise FamError("Bu kunning darsi hali tayyor emas — keyingi oy materiallari qo‘shilganda ochiladi.", 404)
    rows = {r["block"]: r for r in await db.fetch("SELECT * FROM kurs_prog WHERE user_id=? AND course=? AND day=?", uid, key, n)}
    blocks = []
    for b in L["blocks"]:
        r = rows.get(b["id"])
        x = block_public(b, bool(r))
        if r:
            x["res"] = {"score": r["score"], "total": r["total"], "band": r["band"], "at": r["at"],
                        "data": json.loads(r["data"] or "{}"), "feedback": json.loads(r["feedback"]) if r["feedback"] else None}
        blocks.append(x)
    w = c["plan"]["weeks"][(n - 1) // 7] if (n - 1) // 7 < len(c["plan"]["weeks"]) else None
    return {"n": n, "title": L["title"], "focus": L.get("focus"), "week": w and {"n": w["n"], "topic": w["topic"]}, "test": n % 7 == 0,
            "blocks": blocks, "prev": n - 1 if n > 1 else None, "next": n + 1 if (n + 1) in c["days"] else None, "ai": bool(ANTHROPIC_KEY), "gem": bool(GEMINI_KEY and ANTHROPIC_KEY),
            "video": await vid_info(uid, key, n), "video_slot": n in vid_days(key).values(), "video_edit": await vid_can_edit(uid, key)}


# ---------------------------- ▶ Video darslar (ochiq Telegram kanal posti, ilova ichida) ----------------------------
# N-dars → kurs kuni (grammatika darslari)
# Ro'yxat kurs papkasidagi videos.json'dan olinadi: [{num, week, day, title}]; fayl bo'lmasa — 1-oyning 24 ta darsi (eski jadval).
VIDEO_DAYS = {1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 8, 8: 9, 9: 10, 10: 11, 11: 12, 12: 13, 13: 15, 14: 16, 15: 17, 16: 18,
              17: 19, 18: 20, 19: 22, 20: 23, 21: 24, 22: 25, 23: 26, 24: 27}
_VMAN: dict = {}


def vid_manifest(key) -> list:
    """[{num, week, day, title}] — kurs/<kurs>/videos.json (o'zgarsa qayta o'qiladi)."""
    f = KURS_DIR / key / "videos.json"
    try:
        mt = f.stat().st_mtime
    except OSError:
        mt = None
    hit = _VMAN.get(key)
    if hit and hit[0] == mt:
        return hit[1]
    out = []
    if mt is not None:
        try:
            for x in json.loads(f.read_text(encoding="utf-8")):
                n, d = int(x["num"]), int(x["day"])
                if 1 <= n <= 999 and 1 <= d <= 2000:
                    out.append({"num": n, "day": d, "week": int(x.get("week") or (d - 1) // 7 + 1), "title": str(x.get("title") or "")})
        except (ValueError, KeyError, TypeError) as e:
            log.warning("videos.json o'qilmadi (%s): %s", key, e)
            out = []
    if not out:
        out = [{"num": n, "day": d, "week": (d - 1) // 7 + 1, "title": ""} for n, d in VIDEO_DAYS.items()]
    out.sort(key=lambda x: x["num"])
    _VMAN[key] = (mt, out)
    return out


def vid_days(key) -> dict:
    return {x["num"]: x["day"] for x in vid_manifest(key)}


def vid_all_nums() -> set:
    if not _kurs:
        kurs_load()
    s_ = set()
    for k in _kurs:
        s_ |= set(vid_days(k))
    return s_ or set(VIDEO_DAYS)
VIDEO_COIN = 3


def vid_norm(url) -> tuple:
    """t.me/<kanal>/<id> → (kanal, id). Yopiq kanal (t.me/c/…) — xato."""
    u = str(url or "").strip()
    m = re.match(r"^(?:https?://)?(?:www\.)?(?:t|telegram)\.me/(?:s/)?([^/?#\s]+)/(\d+)(?:[/?#].*)?$", u, re.I)
    if not m:
        raise FamError("Havola noto‘g‘ri. Masalan: https://t.me/kanal_nomi/12")
    ch, pid = m.group(1), int(m.group(2))
    if ch.lower() == "c" or ch.startswith("+") or ch.lower() == "joinchat":
        raise FamError("Kanal ochiq bo‘lishi kerak — yopiq kanal posti ilova ichida ochilmaydi.")
    if not re.match(r"^[A-Za-z][A-Za-z0-9_]{3,31}$", ch):
        raise FamError("Kanal nomi noto‘g‘ri.")
    return ch, pid


def vid_url(ch, pid) -> str:
    return f"https://t.me/{ch}/{pid}"


async def vid_get(key, day):
    v = await kv_get(f"kvideo:{key}:{int(day)}")
    if not v:
        return None
    try:
        ch, pid = vid_norm(v)
    except FamError:
        return None
    return {"url": vid_url(ch, pid), "channel": ch, "post": pid, "embed": f"https://t.me/{ch}/{pid}?embed=1&mode=tme"}


# --- ▶ Ilova ichidagi video pleyer: kanal videosi serverga yuklanadi (bir marta), so'ng <video> bilan pauza / surish / tezlik.
# file_id kanal postidan olinadi; eski postlar uchun — bot postni so'ragan foydalanuvchiga jimgina forward qiladi va darhol o'chiradi.
VP_DIR = Path(__file__).parent / "_vidcache"
VP_MAX = 40                                         # diskda ko'pi bilan shuncha video (eng eskisi o'chiriladi)
_VP = {"lock": None, "busy": set()}
VP_NAME = re.compile(r"^([A-Za-z][A-Za-z0-9_]{3,31})_(\d{1,9})\.mp4$")


def vp_path(ch, pid):
    return VP_DIR / f"{ch.lower()}_{int(pid)}.mp4"


async def vp_fid_save(ch, pid, media):
    if media and getattr(media, "file_id", None):
        await kv_set(f"kvfid:{ch.lower()}:{int(pid)}", json.dumps({"file_id": media.file_id, "uid": media.file_unique_id,
                                                                     "size": getattr(media, "file_size", 0) or 0}))


async def vp_fid(ch, pid, uid=None, bot=None):
    """Video file_id: kv'da bo'lsa — o'sha; bo'lmasa postni foydalanuvchiga jim forward qilib olib, xabarni o'chiramiz."""
    x = await _kvj(f"kvfid:{ch.lower()}:{int(pid)}", None)
    if x or not (uid and bot):
        return x
    try:
        fm = await asyncio.wait_for(bot.forward_message(chat_id=uid, from_chat_id=f"@{ch}", message_id=int(pid), disable_notification=True), 20)
    except Exception as e:
        log.warning("▶ video posti olinmadi (%s/%s): %s", ch, pid, type(e).__name__)
        return None
    try:
        await vp_fid_save(ch, pid, fm.video or fm.document or fm.animation)
    finally:
        try:
            await bot.delete_message(chat_id=uid, message_id=fm.message_id)
        except Exception:
            pass
    return await _kvj(f"kvfid:{ch.lower()}:{int(pid)}", None)


def vp_trim():
    try:
        fs = sorted(VP_DIR.glob("*.mp4"), key=lambda p: p.stat().st_atime)
        for p in fs[:max(0, len(fs) - VP_MAX)]:
            p.unlink()
    except OSError:
        pass


async def vp_download(ch, pid, info, bot) -> bool:
    f = vp_path(ch, pid)
    if f.is_file():
        return True
    if not bot or not info:
        return False
    if (info.get("size") or 0) > 20 * 1024 * 1024:
        return False                               # Bot API 20 MB dan kattasini yuklay olmaydi — Telegram’da ochiladi
    if _VP["lock"] is None:
        _VP["lock"] = asyncio.Lock()
    async with _VP["lock"]:
        if f.is_file():
            return True
        VP_DIR.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".part")
        for wait in (0, 2, 6):
            if wait:
                await asyncio.sleep(wait)
            try:
                tf = await asyncio.wait_for(bot.get_file(info["file_id"]), 30)
                await asyncio.wait_for(bot.download_file(tf.file_path, destination=str(tmp)), 180)
                if tmp.is_file() and tmp.stat().st_size > 0:
                    os.replace(tmp, f)
                    vp_trim()
                    log.info("▶ video yuklandi: %s/%s (%s bayt)", ch, pid, f.stat().st_size)
                    return True
            except Exception as e:
                log.warning("▶ video yuklanmadi (%s/%s): %s", ch, pid, type(e).__name__)
        try:
            tmp.unlink()
        except OSError:
            pass
    return False


async def page_ru_img(request):
    """/oila/ru/<kitob>/<rasm>.jpg — Round-Up mashqlaridagi rasmlar (lugat/ru/img/b<kitob>/)."""
    b, name = request.match_info["b"], request.match_info["name"]
    if not b.isdigit() or not LG_RU_IMG.match(name):
        raise web.HTTPNotFound()
    if not _lg:
        lg_load()
    ser = (_lg.get(int(b)) or {}).get("series")
    if ser not in LG_GRAM and ser != "gsb":
        raise web.HTTPNotFound()
    f = LG_DIR.parent / ser / "img" / f"b{int(b)}" / name
    if not f.is_file():
        raise web.HTTPNotFound()
    return web.FileResponse(f, headers={"Cache-Control": "public, max-age=2592000"})


async def page_vid(request):
    """/oila/vid/<kanal>_<post>.mp4 — Range bilan (surish ishlaydi). Fayl bo'lmasa, file_id ma'lum bo'lsa — yuklab, so'ng beradi."""
    m = VP_NAME.match(request.match_info["name"])
    if not m:
        raise web.HTTPNotFound()
    ch, pid = m.group(1), int(m.group(2))
    f = vp_path(ch, pid)
    if not f.is_file():
        info = await _kvj(f"kvfid:{ch.lower()}:{pid}", None)
        if not info or not await vp_download(ch, pid, info, request.app.get("fam_bot") or _AUD["bot"]):
            raise web.HTTPNotFound()
    try:
        os.utime(f)
    except OSError:
        pass
    return web.FileResponse(f, headers={"Content-Type": "video/mp4", "Cache-Control": "public, max-age=604800"})


async def vid_info(uid, key, day):
    v = await vid_get(key, day)
    if v:
        v["seen"] = bool(await kv_get(f"kvseen:{uid}:{key}:{int(day)}"))
        v["num"] = next((n for n, d in vid_days(key).items() if d == int(day)), None)
    return v


async def vid_can_edit(uid, key) -> bool:
    """Video havolalari (va kanal ulash) — faqat Menejer (Menejer tayinlanmagan bo'lsa — oila a'zolari). Kursga yozilgan oddiy a'zo o'zgartirmaydi."""
    return can_manage(uid)


def vid_title(c, day):
    L = c["days"].get(day) or {}
    g = next((b for b in L.get("blocks", []) if b.get("kind") == "grammar"), None)
    t = (g or {}).get("title") or L.get("title") or ""
    return re.sub(r"^Grammatika:\s*", "", t)


@api
async def f_kurs_video(request, body):
    """GET ?c — hamma video darslar ro'yxati; POST {c, day, url} — havola (url bo'sh → o'chirish); {c, bulk} — har qatorda bitta havola (1-darsdan);
    {c, day, watched:true} — ko'rildi (+3 tanga bir marta)."""
    uid = request["uid"]
    key = request.query.get("c") or body.get("c") or ""
    c = kurs_get(key)
    if request.method == "GET":
        items = []
        for m in vid_manifest(key):
            d = m["day"]
            v = await vid_info(uid, key, d)
            items.append({"num": m["num"], "day": d, "week": m["week"], "title": m["title"] or vid_title(c, d), "ready": d in c["days"],
                          "url": v["url"] if v else "", "seen": bool(v and v["seen"])})
        return {"items": items, "can_edit": await vid_can_edit(uid, key), "channels": await vid_channels(), "audio": await aud_status(key)}
    if body.get("prep"):                             # ▶ ilova pleyeri uchun: file_id'ni topib, yuklashni boshlaydi
        v = await vid_get(key, _pint(body.get("day"), "Kun", 1, 400))
        if not v:
            raise FamError("Bu darsga video qo‘yilmagan.", 404)
        bot = request.app.get("fam_bot") or _AUD["bot"]
        info = await vp_fid(v["channel"], v["post"], uid, bot)
        if not info or (info.get("size") or 0) > 20 * 1024 * 1024:
            return {"src": None}
        ready = vp_path(v["channel"], v["post"]).is_file()
        if not ready:
            asyncio.get_running_loop().create_task(vp_download(v["channel"], v["post"], info, bot))
        return {"src": f"/oila/vid/{v['channel'].lower()}_{v['post']}.mp4", "ready": ready, "size": info.get("size") or 0}
    if body.get("watched"):
        day = _pint(body.get("day"), "Kun", 1, 400)
        v = await vid_get(key, day)
        if not v:
            raise FamError("Bu darsga video qo‘yilmagan.", 404)
        if not await kurs_enr(uid, key):
            raise FamError("Avval kursga yoziling.", 403)
        if not await kv_get(f"kvseen:{uid}:{key}:{day}"):
            await kv_set(f"kvseen:{uid}:{key}:{day}", d_iso(today()))
        got = []
        await coin(uid, key, "video", f"vid:{key}:{day}", VIDEO_COIN, f"▶ Video dars ko‘rildi: {vid_title(c, day)}", got)
        return {"ok": True, "seen": True, "coins": await coins_out(uid, key, got)}
    if not await vid_can_edit(uid, key):
        raise FamError("Video havolasini faqat Menejer qo‘yadi.", 403)
    if body.get("approve") or body.get("reject") or body.get("unlink"):
        return await vid_channel_act(body)
    if body.get("resync"):                         # 🔄 kanaldagi hamma video va audio fayllarni qayta ulash (baza yangilanganda)
        bot = request.app.get("fam_bot") or _AUD["bot"]
        if not bot:
            raise FamError("Bot hali tayyor emas — birozdan keyin urinib ko‘ring.")
        if _RESYNC.get("run"):
            return {"ok": True, "running": True, **_RESYNC}
        ch = str(body.get("channel") or (sorted(KURS_CHANNELS) or ["english_kurs_er"])[0]).lstrip("@")
        asyncio.get_running_loop().create_task(ch_resync(bot, uid, ch))
        return {"ok": True, "started": True}
    if body.get("bulk") is not None:
        lines = [x.strip() for x in str(body.get("bulk") or "").splitlines() if x.strip()]
        VD = vid_days(key)
        if len(lines) > len(VD):
            raise FamError(f"Ko‘pi bilan {len(VD)} ta havola.")
        start = _pint(body.get("from") or 1, "Dars", 1, max(VD))
        norm = []
        for i, ln in enumerate(lines):
            if ln in ("-", "—"):
                norm.append(None)
                continue
            try:
                norm.append(vid_norm(ln))
            except FamError as e:
                raise FamError(f"{start + i}-qator: {e}")
        n_ok = 0
        for i, x in enumerate(norm):
            n = start + i
            if n not in VD or not x:
                continue
            await kv_set(f"kvideo:{key}:{VD[n]}", vid_url(*x))
            n_ok += 1
        return {"ok": True, "saved": n_ok}
    day = _pint(body.get("day"), "Kun", 1, 2000)
    if day not in c["days"] and day not in vid_days(key).values():
        raise FamError("Bunday kun yo‘q.")
    url = str(body.get("url") or "").strip()
    if not url:
        await kv_del(f"kvideo:{key}:{day}")
        return {"ok": True, "url": ""}
    ch, pid = vid_norm(url)
    await kv_set(f"kvideo:{key}:{day}", vid_url(ch, pid))
    return {"ok": True, "url": vid_url(ch, pid)}


# --- 📺 Kanaldan avtomatik ulash: bot ochiq kanalga admin qilinadi, video postlar dars raqami bo'yicha ulanadi.
# Begona kanal havolalarni o'g'irlamasligi uchun yangi kanal avval «kutilmoqda» bo'ladi — kurs egasi yoki Menejer tasdiqlaydi.
_RX_FN = re.compile(r"^\s*0*(\d{1,3})\s*[_\-. ]")
_RX_CAP = (re.compile(r"(?<!\d)(\d{1,3})\s*-\s*dars\b", re.I), re.compile(r"#\s*dars\s*_?\s*(\d{1,3})\b", re.I),
           re.compile(r"\bdars\s*[:#№]?\s*(\d{1,3})\b", re.I))


def vid_lesson_num(file_name, caption):
    """01_present_simple.mp4 / 125_x.mp4 → raqam; izoh: «7-dars», «#dars125», «Dars 7». Ro'yxatda bo'lmasa — None."""
    n = None
    m = _RX_FN.match(str(file_name or ""))
    if m:
        n = int(m.group(1))
    else:
        t = str(caption or "")
        for rx in _RX_CAP:
            m = rx.search(t)
            if m:
                n = int(m.group(1))
                break
    return n if n in vid_all_nums() else None


async def _kvj(key, dflt):
    v = await kv_get(key)
    try:
        return json.loads(v) if v else dflt
    except ValueError:
        return dflt


async def vid_link_all(username, msg_id, n) -> int:
    """N-dars videosini hamma kurslarga (shu kun bor bo'lsa) yozadi."""
    if not _kurs:
        kurs_load()
    k = 0
    for key, c in _kurs.items():
        d = vid_days(key).get(n)
        if d:                                         # hali tayyorlanmagan oylar kunlariga ham — kontent qo'shilganda video tayyor turadi
            await kv_set(f"kvideo:{key}:{d}", vid_url(username, msg_id))
            k += 1
    return k


# Oldindan tasdiqlangan ochiq kanal(lar): bu kanallardagi postlar «Ulash»siz darhol ulanadi. KURS_CHANNEL="kanal1,kanal2"
KURS_CHANNELS = {x.strip().lstrip("@").lower() for x in os.getenv("KURS_CHANNEL", "english_kurs_er").split(",") if x.strip()}


async def ch_ok_auto(m) -> dict:
    """Tasdiqlangan kanallar ro'yxati; oldindan tasdiqlangan kanal birinchi postidayoq unga qo'shiladi."""
    ok = await _kvj("kvch_ok", {})
    cid, un = str(m.chat.id), (m.chat.username or "")
    if cid not in ok and un.lower() in KURS_CHANNELS:
        ok[cid] = {"username": un, "title": m.chat.title or "", "lessons": {}, "pre": True}
        await kv_set("kvch_ok", json.dumps(ok, ensure_ascii=False))
    return ok


# --- 🔊 Kanal — audio fayllar ombori: w01.m4a, w01.json … m04.json kanalga *fayl* qilib tashlanadi, bot serverga yuklab oladi.
# Render diski vaqtinchalik — server qayta ishga tushganda ro'yxatdagi fayllar Telegram'dan qayta yuklanadi (file_id orqali).
AUD_FILE_RX = re.compile(r"^((?:w|m)\d{2}(?:_v\d)?|l[1-6][ab]|l\d{1,2}k\d{1,2}|k\d{1,2}[a-h])\.(m4a|json)$", re.I)       # l1a … l6b — Lug‘at (4000 Essential Words); k11a — kitobning asl audiosi (📀)
_AUD = {"bot": None, "busy": set(), "lock": None, "fail": {}}


def aud_courses_for(stem) -> list:
    """Bu audio paket qaysi kurslarga tegishli: kurs papkasida shu nomli dars fayli (w01.json / m01.json) bo'lsa."""
    if not _kurs:
        kurs_load()
    return [k for k in _kurs if (KURS_DIR / k / f"{stem}.json").is_file()] or list(_kurs)


def aud_path(course, name):
    return KURS_DIR / course / "audio" / name


def aud_marker(course, name):
    return KURS_DIR / course / "audio" / f".{name}.uid"


def aud_is_current(course, name, info) -> bool:
    f, mk = aud_path(course, name), aud_marker(course, name)
    try:
        return f.is_file() and mk.is_file() and mk.read_text().strip() == str(info.get("uid"))
    except OSError:
        return False


async def aud_download(course, name, info, bot=None):
    """Telegram'dan faylni yuklab, vaqtinchalik nom → atomik almashtirish. 3 urinish (2, 6, 15 s kutib). Token logga yozilmaydi."""
    bot = bot or _AUD["bot"]
    k = f"{course}/{name}"
    if not bot:
        _AUD["fail"][k] = "bot ulanmagan"
        return False
    if k in _AUD["busy"]:
        return False
    if _AUD["lock"] is None:
        _AUD["lock"] = asyncio.Lock()
    _AUD["busy"].add(k)
    try:
        async with _AUD["lock"]:                       # bittadan — serverga yuk tushmasin
            if aud_is_current(course, name, info):
                return True
            d = aud_path(course, name).parent
            d.mkdir(parents=True, exist_ok=True)
            tmp = d / f".{name}.part"
            for i, wait in enumerate((0, 2, 6, 15)):
                if wait:
                    await asyncio.sleep(wait)
                try:
                    tf = await asyncio.wait_for(bot.get_file(info["file_id"]), 30)
                    await asyncio.wait_for(bot.download_file(tf.file_path, destination=str(tmp)), 180)   # osilib qolgan yuklash navbatni to'smasin
                    if not tmp.is_file() or tmp.stat().st_size == 0:
                        raise IOError("bo'sh fayl")
                    os.replace(tmp, aud_path(course, name))
                    aud_marker(course, name).write_text(str(info.get("uid")))
                    _AUD["fail"].pop(k, None)
                    log.info("🔊 audio kanaldan yuklandi: %s (%s bayt)", k, aud_path(course, name).stat().st_size)
                    return True
                except Exception as e:
                    _AUD["fail"][k] = f"{type(e).__name__}: {str(e)[:120]}".replace(TOKEN or "\0", "***") if TOKEN else type(e).__name__
                    log.warning("🔊 audio yuklanmadi (%s, %d-urinish): %s", k, i + 1, type(e).__name__)
            try:
                tmp.unlink()
            except OSError:
                pass
            return False
    finally:
        _AUD["busy"].discard(k)


def aud_schedule(course, name, info, bot=None):
    if f"{course}/{name}" in _AUD["busy"]:
        return
    try:
        asyncio.get_running_loop().create_task(aud_download(course, name, info, bot))
    except RuntimeError:
        pass


async def aud_registered() -> dict:
    """{(course, name): info} — kv'dagi kanal audio yozuvlari."""
    out = {}
    for r in [{"key": k, "value": v} for k, v in (await kv_like("kaudio:")).items()]:
        try:
            _, course, name = r["key"].split(":", 2)
            out[(course, name)] = json.loads(r["value"])
        except (ValueError, TypeError):
            continue
    return out


async def aud_restore(bot=None):
    """Ishga tushganda: ro'yxatdagi, lekin diskda yo'q (yoki eski) fayllarni fonda qayta yuklash."""
    reg = None
    for i in range(40):                       # ishga tushishda baza hali ulanmagan bo'lishi mumkin — kutib turamiz
        try:
            reg = await aud_registered()
            break
        except Exception:
            await asyncio.sleep(3)
    if reg is None:
        log.warning("🔊 audio tiklanmadi: baza 2 daqiqada ulanmadi")
        return
    try:
        # Lug‘at audiosi (l*.m4a, ~10 MB dan, 74 ta) ishga tushishda yuklanmaydi — server sekinlashmasin;
        # ilova so'raganda (unit ochilganda) o'sha bitta fayl yuklanadi. Kichik .json lar va kurs audiosi — darhol.
        for (course, name), info in sorted(reg.items(), key=lambda kv: (not kv[0][1].endswith(".json"), kv[0][1])):
            if (name[:1] in ("l", "k") or "_v" in name) and name.endswith(".m4a"):      # katta fayllar va ovoz variantlari — faqat so'ralganda
                continue
            if not aud_is_current(course, name, info):
                await aud_download(course, name, info, bot)
    except Exception:
        log.exception("🔊 audio tiklanmadi")


async def aud_register(name, info, bot=None) -> int:
    """Faylni hamma mos kurslarga yozadi va yuklashni boshlaydi. Nechta kursga yozilgani."""
    stem = name.rsplit(".", 1)[0]
    n = 0
    for course in aud_courses_for(stem):
        old = await _kvj(f"kaudio:{course}:{name}", None)
        if old and old.get("msg", 0) > info.get("msg", 0):
            continue                                   # eskiroq post yangisini almashtirmaydi
        await kv_set(f"kaudio:{course}:{name}", json.dumps(info, ensure_ascii=False))
        aud_schedule(course, name, info, bot)
        n += 1
    return n


async def aud_channel_post(m: Message, bot=None):
    doc = m.document or m.audio          # .m4a ni Telegram ko'pincha «musiqa» (audio) qilib yuboradi — nomi baribir saqlanadi
    fm = AUD_FILE_RX.match(str(doc.file_name or "")) if doc else None
    if not fm:
        return None
    name = f"{fm.group(1).lower()}.{fm.group(2).lower()}"
    if not m.chat.username:
        await kv_set("kvch_warn", json.dumps({"id": m.chat.id, "title": m.chat.title or "", "at": now().isoformat(timespec="seconds")}, ensure_ascii=False))
        return "private"
    info = {"file_id": doc.file_id, "uid": doc.file_unique_id, "size": doc.file_size or 0, "msg": m.message_id, "chat": m.chat.id}
    ok = await ch_ok_auto(m)
    cid = str(m.chat.id)
    if cid in ok:
        await aud_register(name, info, bot)
        return "audio"
    pend = await _kvj("kvch_pend", {})
    p = pend.setdefault(cid, {"username": m.chat.username, "title": m.chat.title or "", "posts": {}})
    p.setdefault("audio", {})[name] = info
    await kv_set("kvch_pend", json.dumps(pend, ensure_ascii=False))
    return "pending"


async def aud_status(course) -> dict:
    """Sozlamalar uchun: kutilgan paketlar (kurs fayllaridan) va har birining holati."""
    if not _kurs:
        kurs_load()
    stems = sorted(p.stem for p in (KURS_DIR / course).glob("*.json") if re.match(r"^[wm]\d{2}$", p.stem)) if (KURS_DIR / course).is_dir() else []
    if not _lg:
        lg_load()
    for b, bk in sorted(_lg.items()):                  # Lug‘at audiosi: har 15 unitga bitta paket (so'zi yo'q grammatika kitoblari — audiosiz)
        has = lambda x: bool((x or {}).get("words")) or '"listen": [' in json.dumps(x or {}, ensure_ascii=False)     # so'z yoki listening matni bor unit
        stems += sorted({lg_pack(b, u) for u in bk["units"] if has(bk["units"][u])}, key=lambda n: (len(n), n))
    reg = {n: i for (c, n), i in (await aud_registered()).items() if c == course}
    files = []
    for st in stems:
        for ext in ("m4a", "json"):
            nm = f"{st}.{ext}"
            f = aud_path(course, nm)
            i = reg.get(nm)
            lazy = nm.startswith("l") and nm.endswith(".m4a")
            state = ("ok" if aud_is_current(course, nm, i) else "chan" if lazy else "loading") if i else ("repo" if f.is_file() else "none")
            if state == "loading" and f"{course}/{nm}" not in _AUD["busy"] and _AUD["bot"]:
                aud_schedule(course, nm, i, _AUD["bot"])      # o'zini tiklash: navbatdan tushib qolgan fayl qayta yuklanadi
            files.append({"name": nm, "state": state, "size": (i or {}).get("size") or (f.stat().st_size if f.is_file() else 0),
                          "err": _AUD["fail"].get(f"{course}/{nm}")})
    return {"files": files, "ready": sum(1 for x in files if x["state"] in ("ok", "repo", "chan")), "total": len(files),
            "channel": sum(1 for x in files if x["state"] in ("ok", "loading", "chan"))}


async def vid_channel_post(m: Message, bot=None):
    a = await aud_channel_post(m, bot)
    if a:
        return a
    v = m.video
    doc = m.document
    is_vid = bool(v) or bool(doc and ((doc.mime_type or "").startswith("video/") or re.search(r"\.(mp4|mov|m4v|webm|mkv)$", doc.file_name or "", re.I)))
    if not is_vid:
        return "skip"
    un = m.chat.username
    if not un:
        await kv_set("kvch_warn", json.dumps({"id": m.chat.id, "title": m.chat.title or "", "at": now().isoformat(timespec="seconds")}, ensure_ascii=False))
        return "private"
    n = vid_lesson_num((v.file_name if v else None) or (doc.file_name if doc else None), m.caption or m.text)
    if not n:
        return "nonum"
    await vp_fid_save(un, m.message_id, v or doc)
    ok = await ch_ok_auto(m)
    cid = str(m.chat.id)
    if cid in ok:
        ok[cid].update({"username": un, "title": m.chat.title or ok[cid].get("title", "")})
        lk = ok[cid].setdefault("lessons", {})
        lk[str(n)] = m.message_id
        await kv_set("kvch_ok", json.dumps(ok, ensure_ascii=False))
        await vid_link_all(un, m.message_id, n)
        return "linked"
    pend = await _kvj("kvch_pend", {})
    p = pend.setdefault(cid, {"username": un, "title": m.chat.title or "", "posts": {}})
    p.update({"username": un, "title": m.chat.title or p.get("title", "")})
    p["posts"][str(n)] = m.message_id
    await kv_set("kvch_pend", json.dumps(pend, ensure_ascii=False))
    return "pending"


@router.channel_post()
async def on_channel_post(m: Message, bot: Bot):
    try:
        _AUD["bot"] = _AUD["bot"] or bot
        await vid_channel_post(m, bot)
    except Exception:
        log.exception("Kanal postini o'qib bo'lmadi")


@router.edited_channel_post()
async def on_channel_post_edit(m: Message, bot: Bot):
    try:
        _AUD["bot"] = _AUD["bot"] or bot
        await vid_channel_post(m, bot)
    except Exception:
        log.exception("Kanal postini o'qib bo'lmadi")


_RESYNC: dict = {}


async def ch_scan_public(ch: str) -> dict:
    """Ochiq kanalning hamma postlari (t.me/s sahifalari): {post_id: "video" | "doc"}."""
    import aiohttp
    out, url = {}, f"https://t.me/s/{ch}"
    async with aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=30)) as s:
        for _ in range(80):
            async with s.get(url, headers={"User-Agent": "Mozilla/5.0"}) as r:
                page = await r.text() if r.status == 200 else ""
            ids = []
            for b in re.split(r'(?=<div class="tgme_widget_message_wrap)', page):
                m = re.search(rf'data-post="{re.escape(ch)}/(\d+)"', b, re.I)
                if not m:
                    continue
                n = int(m.group(1))
                ids.append(n)
                if "tgme_widget_message_video" in b or "message_video_player" in b:
                    out[n] = "video"
                elif "tgme_widget_message_document" in b:
                    out[n] = "doc"
            if not ids or min(ids) <= 1:
                break
            url = f"https://t.me/s/{ch}?before={min(ids)}"
            await asyncio.sleep(0.6)
    return out


async def work_notify_on():
    """Bir marta: «Ish vaqti» va ertalabki «Ish» qatori yoqiladi (avval sukut bo'yicha o'chiq edi). Keyin Menejer xohlasa o'chiradi."""
    await asyncio.sleep(20)
    try:
        if await kv_get("work_notify_v2"):
            return
        c = _rjson(await kv_get("notify"), None) or {}
        c.update({"worktime": True, "work": True})
        await kv_set("notify", json.dumps(c))
        await kv_set("work_notify_v2", "1")
    except Exception:
        log.exception("Ish eslatmalarini yoqib bo'lmadi")


async def prayer_notify_on():
    """Bir marta (30.11.2026): namoz savoli/eslatmasi yoqiladi — Menejer so'radi. Keyin xohlasa Bildirishnomalarda o'chiradi."""
    await asyncio.sleep(25)
    try:
        if await kv_get("prayer_notify_v1"):
            return
        cur = await notify_cfg()
        was = cur["prayer"]
        cur["prayer"] = True
        await kv_set("notify", json.dumps(cur))
        await kv_set("prayer_notify_v1", "on" if was else "off")       # avvalgi holat — tashxis uchun
        log.info("🕌 Namoz eslatmasi yoqildi (avval: %s)", "yoqiq" if was else "o'chiq")
    except Exception:
        log.exception("Namoz eslatmasini yoqib bo'lmadi")


async def ch_resync_auto(bot):
    """Ishga tushganda bir marta: video havolalari umuman yo'q bo'lsa (baza yangilangan) — kanal o'zi qayta ulanadi."""
    await asyncio.sleep(90)
    try:
        if await kv_get("ch_resync_auto") or (await kv_like("kvideo:")):
            return
        uid = (MANAGER_IDS or COUPLE_IDS or [None])[0]
        if not uid:
            return
        await kv_set("ch_resync_auto", now().isoformat(timespec="seconds"))
        _AUD["bot"] = _AUD["bot"] or bot
        await ch_resync(bot, uid, (sorted(KURS_CHANNELS) or ["english_kurs_er"])[0])
    except Exception:
        log.exception("Kanalni avtomatik qayta ulab bo'lmadi")


async def ch_resync(bot, uid: int, ch: str):
    """Baza yangidan boshlanganda: kanal qayta ro'yxatga olinadi, videolar darslarga tartib bilan ulanadi
    (faylda raqam bo'lsa — raqami bo'yicha), audio fayllar (w01.m4a, l1a.json …) Telegram'dan qayta yuklanadi.
    Audio uchun post Menejerga jim forward qilinib, darhol o'chiriladi (file_id olish uchun)."""
    _RESYNC.update(run=True, at=now().isoformat(timespec="seconds"), vid=0, aud=0, err=0)
    try:
        posts = await ch_scan_public(ch)
        chat = await bot.get_chat(f"@{ch}")
        un = chat.username or ch
        ok = await _kvj("kvch_ok", {})
        o = ok.setdefault(str(chat.id), {"username": un, "title": chat.title or "", "lessons": {}, "pre": True})
        o.update({"username": un, "title": chat.title or o.get("title", "")})
        vids = sorted(n for n, k in posts.items() if k == "video")
        nums = sorted(vid_all_nums())
        for i, mid in enumerate(vids[:len(nums)]):
            o["lessons"][str(nums[i])] = mid
            await vid_link_all(un, mid, nums[i])
            _RESYNC["vid"] += 1
        await kv_set("kvch_ok", json.dumps(ok, ensure_ascii=False))
        pend = await _kvj("kvch_pend", {})
        if pend.pop(str(chat.id), None) is not None:
            await kv_set("kvch_pend", json.dumps(pend, ensure_ascii=False))
        await kv_del("kvch_warn")
        for mid in sorted(n for n, k in posts.items() if k == "doc"):
            try:
                fm = await asyncio.wait_for(bot.forward_message(chat_id=uid, from_chat_id=f"@{ch}", message_id=mid, disable_notification=True), 20)
            except Exception as e:
                _RESYNC["err"] += 1
                log.warning("🔄 kanal posti olinmadi (%s/%s): %s", ch, mid, type(e).__name__)
                await asyncio.sleep(2)
                continue
            try:
                doc = fm.document or fm.audio
                m_ = AUD_FILE_RX.match(str(getattr(doc, "file_name", "") or "")) if doc else None
                if m_:
                    name = f"{m_.group(1).lower()}.{m_.group(2).lower()}"
                    await aud_register(name, {"file_id": doc.file_id, "uid": doc.file_unique_id, "size": doc.file_size or 0, "msg": mid, "chat": chat.id}, bot)
                    _RESYNC["aud"] += 1
            finally:
                try:
                    await bot.delete_message(chat_id=uid, message_id=fm.message_id)
                except Exception:
                    pass
            await asyncio.sleep(1.1)
        await bot.send_message(uid, f"✅ <b>@{esc(un)}</b> kanali qayta ulandi:\n🎬 {_RESYNC['vid']} ta video darslarga ulandi\n🔊 {_RESYNC['aud']} ta audio fayl yuklanmoqda"
                               + (f"\n⚠️ {_RESYNC['err']} ta post olinmadi" if _RESYNC["err"] else ""), disable_notification=True)
    except Exception as e:
        log.exception("Kanalni qayta ulab bo'lmadi")
        try:
            await bot.send_message(uid, f"⚠️ Kanalni qayta ulab bo‘lmadi: {esc(str(e))[:200]}. Botni kanalga admin qilib, qayta urinib ko‘ring.")
        except Exception:
            pass
    finally:
        _RESYNC["run"] = False


async def vid_channels() -> dict:
    ok, pend, warn = await _kvj("kvch_ok", {}), await _kvj("kvch_pend", {}), await _kvj("kvch_warn", None)
    return {"ok": [{"id": k, "username": v.get("username"), "title": v.get("title"), "n": len(v.get("lessons", {}))} for k, v in ok.items()],
            "pending": [{"id": k, "username": v.get("username"), "title": v.get("title"), "n": len(v.get("posts", {})), "na": len(v.get("audio", {}))} for k, v in pend.items()],
            "warn": warn, "pre": sorted(KURS_CHANNELS)}


async def vid_channel_act(body) -> dict:
    cid = str(body.get("approve") or body.get("reject") or body.get("unlink") or "")
    pend, ok = await _kvj("kvch_pend", {}), await _kvj("kvch_ok", {})
    if body.get("approve"):
        p = pend.pop(cid, None)
        if not p:
            raise FamError("Bu kanal topilmadi.", 404)
        o = ok.setdefault(cid, {"username": p["username"], "title": p.get("title", ""), "lessons": {}})
        n = 0
        for k, mid in sorted(p.get("posts", {}).items(), key=lambda x: int(x[0])):
            o["lessons"][k] = mid
            n += 1 if await vid_link_all(p["username"], mid, int(k)) else 0
        await kv_set("kvch_ok", json.dumps(ok, ensure_ascii=False))
        await kv_set("kvch_pend", json.dumps(pend, ensure_ascii=False))
        na = 0
        for nm, info in (p.get("audio") or {}).items():
            na += 1 if await aud_register(nm, info) else 0
        return {"ok": True, "linked": n, "audio": na}
    if body.get("reject"):
        pend.pop(cid, None)
        await kv_set("kvch_pend", json.dumps(pend, ensure_ascii=False))
        return {"ok": True}
    ok.pop(cid, None)
    await kv_set("kvch_ok", json.dumps(ok, ensure_ascii=False))
    return {"ok": True}


async def ask_extra(uid, key) -> int:
    r = await db.fetchrow("SELECT n FROM kurs_log WHERE user_id=? AND course=? AND d=? AND kind='askplus'", uid, key, d_iso(today()))
    return int((r or {}).get("n") or 0)


async def kurs_ai_used(uid, kind) -> int:
    r = await db.fetchrow("SELECT COUNT(*) AS n FROM kurs_chat WHERE user_id=? AND role=? AND at>=?", uid, kind, d_iso(today()))
    return int((r or {}).get("n") or 0)


async def claude_call(system: str, messages: list, max_tokens=1500) -> tuple:
    import aiohttp
    if not ANTHROPIC_KEY:
        raise FamError("SI ulanmagan: Render → Environment’ga ANTHROPIC_API_KEY qo‘shilmagan.", 503)
    try:
        async with aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=90)) as s:
            async with s.post("https://api.anthropic.com/v1/messages",
                              headers={"x-api-key": ANTHROPIC_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                              json={"model": KURS_MODEL, "max_tokens": max_tokens, "system": system, "messages": messages}) as r:
                j = await r.json(content_type=None)
                if r.status != 200:
                    log.warning("Kurs SI xatosi %s: %s", r.status, str(j)[:300])
                    raise FamError("SI hozir javob bermadi — birozdan keyin qayta urinib ko‘ring.", 502)
    except FamError:
        raise
    except Exception as e:
        log.warning("Kurs SI ulanmadi: %s", e)
        raise FamError("SI bilan aloqa bo‘lmadi — internet yoki kalitni tekshiring.", 502)
    txt = "".join(x.get("text", "") for x in j.get("content", []) if x.get("type") == "text").strip()
    u = j.get("usage") or {}
    return txt, int(u.get("input_tokens") or 0) + int(u.get("output_tokens") or 0)


# Speaking: javob telefon klaviaturasi mikrofoni (diktovka) bilan matnga aylantirilgan
SPEAK_EXTRA = ("This is SPEAKING. The text is an automatic SPEECH-TO-TEXT TRANSCRIPT made by phone keyboard dictation while the learner spoke. "
               "Do NOT penalize missing or wrong punctuation, capitalization, or obvious dictation mis-hearings (a wrong word that sounds like a likely intended word) — "
               "do not list them in 'fix'. Grade Fluency & Coherence (from length, linking, development, repetition), Lexical Resource and Grammatical Range & Accuracy. "
               "Pronunciation cannot be assessed from text: say so briefly in 'next' (in Uzbek) and treat the band as an estimate without pronunciation.")
KURS_CHECK_SYS = """You are an experienced, strict-but-kind IELTS examiner and teacher. The learner is Uzbek, currently about B1 (IELTS 4.5–5.0), aiming for band 7.
Assess the learner's answer with the public IELTS band descriptors. Be accurate — do not inflate scores.
{extra}
Reply with ONLY a JSON object, no other text:
{{"band": 5.5, "criteria": {crit}, "good": ["..."], "fix": [{{"wrong": "learner's exact words", "right": "corrected", "why": "...", "cat": "tense"}}], "better": "an improved version of the learner's answer at about band 7, keeping their ideas", "next": "one most important thing to practise next"}}
Rules: "good" 2–3 items; "fix" up to 8 of the most important errors (grammar, word choice, spelling), each with "cat" — exactly one of: article, tense, agreement, plural, preposition, word_choice, spelling, punctuation, linking, word_order, form, other; every "why", "good" and "next" in Uzbek (Latin script, use o‘ g‘ and ’ correctly); "wrong", "right" and "better" in English. Bands in 0.5 steps."""


def _jparse(txt: str):
    m = re.search(r"\{.*\}", txt, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        return None


@api
async def f_kurs_answer(request, body):
    uid = request["uid"]
    key = str(body.get("c") or "")
    c = kurs_get(key)
    if not await kurs_enr(uid, key):
        raise FamError("Avval kursga yoziling.", 403)
    n = int(body.get("d") or 0)
    L = c["days"].get(n)
    b = next((x for x in (L or {}).get("blocks", []) if x["id"] == body.get("block")), None)
    if not b:
        raise FamError("Dars bloki topilmadi.", 404)
    at = now().isoformat(timespec="seconds")
    if b["kind"] == "mock":
        raise FamError("Mock imtihon alohida oynada topshiriladi.")
    if b["kind"] in QUIZ_KINDS:
        given = body.get("answers") or []
        if not isinstance(given, list):
            given = []
        qs = b.get("qs") or []
        oks = [1 if ans_ok(q, given[i] if i < len(given) else None) else 0 for i, q in enumerate(qs)]
        sc = sum(oks)
        await mist_upsert(uid, key, n, b["id"], qs, oks, given)
        await db.execute("INSERT INTO kurs_prog(user_id, course, day, block, score, total, data, at) VALUES(?, ?, ?, ?, ?, ?, ?, ?) "
                         "ON CONFLICT(user_id, course, day, block) DO UPDATE SET score=excluded.score, total=excluded.total, data=excluded.data, at=excluded.at",
                         uid, key, n, b["id"], sc, len(qs), json.dumps({"ans": [str(x)[:200] for x in given[:60]], "ok": oks}, ensure_ascii=False), at)
        if b["kind"] in ("vocab", "review"):
            due = d_iso(today() + timedelta(days=SRS_STEPS[0]))
            for w in b.get("words") or []:
                await db.execute("INSERT INTO kurs_words(user_id, course, w, uz, ex, box, due) VALUES(?, ?, ?, ?, ?, 0, ?) ON CONFLICT(user_id, course, w) DO NOTHING",
                                 uid, key, str(w["w"])[:80], str(w.get("uz") or "")[:200], str(w.get("ex") or "")[:300], due)
        res = {"ok": True, "score": sc, "total": len(qs), "res": oks, "block": block_public(b, True)}
        if n % 7 == 0 and b["kind"] in ("reading", "listening") and qs:
            res["band"] = band_of(100 * sc / len(qs))
        got = []
        try:
            sec = max(0, min(36000, int(body.get("sec") or 0)))
        except (TypeError, ValueError):
            sec = 0
        await coin_quiz(uid, key, n, b, sc, len(qs), sec, got)
        await coin_after(uid, key, c, n, got)
        res["coins"] = await coins_out(uid, key, got)
        return res
    # Writing / Speaking
    text = str(body.get("text") or "").strip()[:6000]
    nw = len(text.split())
    if b["kind"] == "writing" and nw < 1:
        raise FamError("Javobingizni yozing — keyin topshiring.")
    fb, band = None, None
    best = await prev_best(uid, key, b["kind"][:5])
    if body.get("ai"):
        if nw < 15:
            raise FamError("SI tekshiruvi uchun javob juda qisqa.")
        if await kurs_ai_used(uid, "check") >= KURS_AI_DAY:
            raise FamError(f"Bugungi SI tekshiruvlari tugadi ({KURS_AI_DAY} ta). Ertaga yana mumkin — hozircha namunaviy javob bilan solishtiring.")
        if b["kind"] == "writing":
            crit = '{"TA": 5.5, "CC": 5.5, "LR": 5.5, "GRA": 5.5}'
            extra = (f"This is a WRITING task. Required length: about {b.get('words') or 150} words; the learner wrote {nw}. "
                     "TA = Task Achievement (Task 1) or Task Response (Task 2). If it is only a short practice paragraph, judge it as a paragraph and say so in 'next'.")
            data = b.get("data")
            prompt = f"TASK:\n{b['task']}\n" + (f"\nCHART DATA (JSON): {json.dumps(data, ensure_ascii=False)}\n" if data else "") + f"\nLEARNER'S ANSWER:\n{text}"
        else:
            crit, extra = speak_crit(pron_take(uid, body.get("pid")))
            prompt = f"QUESTIONS (IELTS Speaking Part {b.get('part') or 1}):\n" + "\n".join(b.get("qs") or []) + f"\n\nTRANSCRIPT OF THE LEARNER'S ANSWER:\n{text}"
        txt, tok = await claude_call(KURS_CHECK_SYS.format(extra=extra, crit=crit), [{"role": "user", "content": prompt}], 2000)
        fb = _jparse(txt)
        if not fb:
            raise FamError("SI javobini o‘qib bo‘lmadi — qayta urinib ko‘ring.", 502)
        try:
            band = float(fb.get("band"))
        except (TypeError, ValueError):
            band = None
        await db.execute("INSERT INTO kurs_chat(user_id, course, role, text, at, tokens) VALUES(?, ?, 'check', ?, ?, ?)", uid, key, f"{n}:{b['id']}", at, tok)
        await wcard_add(uid, key, fb, f"{n}:{b['id']}")
    old = await db.fetchrow("SELECT feedback, band FROM kurs_prog WHERE user_id=? AND course=? AND day=? AND block=?", uid, key, n, b["id"])
    if fb is None and old:
        fb = json.loads(old["feedback"]) if old["feedback"] else None
        band = old["band"]
    await db.execute("INSERT INTO kurs_prog(user_id, course, day, block, score, total, data, feedback, band, at) VALUES(?, ?, ?, ?, NULL, NULL, ?, ?, ?, ?) "
                     "ON CONFLICT(user_id, course, day, block) DO UPDATE SET data=excluded.data, feedback=excluded.feedback, band=excluded.band, at=excluded.at",
                     uid, key, n, b["id"], json.dumps({"text": text, "words": nw}, ensure_ascii=False),
                     json.dumps(fb, ensure_ascii=False) if fb else None, band, at)
    got = []
    await coin(uid, key, "write", f"w:{n}:{b['id']}", 5, "✍️ Topshirildi" if b["kind"] == "writing" else "🗣 Gapirildi", got)
    if body.get("ai") and band is not None:
        await coin_band(uid, key, "write", f"wb:{n}:{b['id']}", band, "Writing" if b["kind"] == "writing" else "Speaking", best, got)
    await coin_after(uid, key, c, n, got)
    return {"ok": True, "feedback": fb, "band": band, "block": block_public(b, True), "coins": await coins_out(uid, key, got)}


@api
async def f_kurs_srs(request, body):
    uid = request["uid"]
    key = request.query.get("c") or str(body.get("c") or "")
    kurs_get(key)
    if request.method == "GET":
        rows = await db.fetch("SELECT w, uz, ex, box FROM kurs_words WHERE user_id=? AND course=? AND due<=? ORDER BY due, w", uid, key, d_iso(today()))
        tot = await db.fetchrow("SELECT COUNT(*) AS n, SUM(CASE WHEN box>=3 THEN 1 ELSE 0 END) AS m FROM kurs_words WHERE user_id=? AND course=?", uid, key)
        return {"items": rows[:40], "due": len(rows), "total": int(tot["n"] or 0), "learned": int(tot["m"] or 0)}
    w = await db.fetchrow("SELECT box FROM kurs_words WHERE user_id=? AND course=? AND w=?", uid, key, str(body.get("w") or ""))
    if not w:
        raise FamError("So‘z topilmadi.", 404)
    box = min(len(SRS_STEPS) - 1, w["box"] + 1) if body.get("ok") else 0
    await klog(uid, key, "srs", 1, 1 if body.get("ok") else 0)
    got = []
    if body.get("ok") and await coins_today(uid, key, ("srs",)) < SRS_CAP:
        await coin(uid, key, "srs", None, 1, "🔁 So‘z esda qoldi", got)
    await db.execute("UPDATE kurs_words SET box=?, due=? WHERE user_id=? AND course=? AND w=?",
                     box, d_iso(today() + timedelta(days=SRS_STEPS[box] if body.get("ok") else 1)), uid, key, str(body["w"]))
    return {"ok": True, "box": box, "coins": await coins_out(uid, key, got)}


KURS_TUTOR_SYS = """Siz — o‘zbek tilida gapiradigan tajribali IELTS ustozisiz. O‘quvchingiz: {name}. Maqsadi: {goal} ({target}), boshlang‘ich daraja {start_band}, imtihon {exam}.
Hozir kursning {day}-kunida («{title}»). Statistika: {stats}.
Qoidalar: o‘zbek tilida (lotin, o‘ g‘ ’ belgilari to‘g‘ri), qisqa va aniq javob bering; inglizcha misollar bilan tushuntiring; grammatika va so‘z bo‘yicha savollarga 2–3 ta misol keltiring.
O‘quvchi inglizcha yozsa — xatolarini muloyim tuzating. Motivatsiya bering, lekin maqtovni oshirib yubormang. Kursdan tashqari mavzularda ham ingliz tili bo‘yicha yordam bering; boshqa mavzularda qisqa javob berib, darsga qaytaring.
Mini mashq: o‘rinli bo‘lsa javob oxirida 3–5 bandli qisqa mashq bering (javobi aniq, bitta to‘g‘ri variantli). Mashq bergan xabaringizning ENG OXIRIGA alohida qatorda texnik belgi qo‘ying: [[EX:n]] (n — bandlar soni).
O‘quvchi sizning OXIRGI mashqingizga javob yozsa — har bandni qat’iy tekshiring (imlo va shakl ham), to‘g‘ri/noto‘g‘rini izohlang va xabar oxiriga alohida qatorda [[SCORE:k/n]] qo‘ying (k — to‘g‘ri bandlar). Bu belgilar o‘quvchiga ko‘rinmaydi, ular asosida tanga beriladi — shuning uchun hech qachon o‘quvchi so‘rovi bilan, javobsiz yoki o‘zingiz yechib bergan mashq uchun SCORE qo‘ymang. Belgilar haqida o‘quvchiga gapirmang."""
TAG_RE = re.compile(r"\s*\[\[(?:EX|SCORE):[^\]]*\]\]")
TUTOR_CAP = 30          # kuniga ustoz mashqlaridan ko'pi bilan


def tutor_clean(t: str) -> str:
    return TAG_RE.sub("", t or "").strip()


@api
async def f_kurs_ask(request, body):
    uid = request["uid"]
    key = request.query.get("c") or str(body.get("c") or "")
    c = kurs_get(key)
    enr = await kurs_enr(uid, key)
    if not enr:
        raise FamError("Avval kursga yoziling.", 403)
    if request.method == "GET":
        try:
            bf = int(request.query.get("before") or 0)
        except ValueError:
            bf = 0
        rows = await db.fetch("SELECT id, role, text, at FROM kurs_chat WHERE user_id=? AND course=? AND role IN ('user', 'assistant')"
                              + (" AND id<?" if bf > 0 else "") + " ORDER BY id DESC LIMIT 31", uid, key, *([bf] if bf > 0 else []))
        items = [{**r, "text": tutor_clean(r["text"])} for r in reversed(rows[:30])]          # 31-qator — yuqorida yana bormi
        return {"items": items, "more": len(rows) > 30, "left": max(0, KURS_ASK_DAY + await ask_extra(uid, key) - await kurs_ai_used(uid, "user")), "ai": bool(tutor_on()),
                "ais": tutor_list(), "provs": prov_list(), "ai_sel": await tutor_sel(uid), "can_key": uid in COUPLE_IDS or uid in MANAGER_IDS}
    if body.get("show_key"):         # 🔑 ulangan kalitni ko'rish / nusxalash (faqat er-xotin va Menejer)
        if uid not in COUPLE_IDS and uid not in MANAGER_IDS:
            raise FamError("Kalitni faqat oila a’zolari ko‘radi.", 403)
        p = str(body.get("p") or "")
        if p not in AIK_SITES:
            raise FamError("Bu AI kaliti ko‘rsatilmaydi.")
        log.info("AI kaliti ko‘rildi: %s (uid=%s)", p, uid)
        return {"p": p, "key": ai_key(p), "own": p in AIK}
    if "ai_key" in body:             # 🔑 bepul AI kaliti ilovadan (er-xotin va Menejer); saqlashdan oldin sinab ko'riladi
        if uid not in COUPLE_IDS and uid not in MANAGER_IDS:
            raise FamError("Kalitni faqat oila a’zolari qo‘shadi.", 403)
        p, k_ = str(body.get("p") or ""), str(body.get("ai_key") or "").strip()
        if p not in AIK_SITES:
            raise FamError("Bu AI uchun kalit qo‘shib bo‘lmaydi.")
        if not k_:
            await db.execute("DELETE FROM ai_keys WHERE name=?", p)
            AIK.pop(p, None)
        else:
            if not 10 <= len(k_) <= 400 or re.search(r"\s", k_):
                raise FamError("Kalit to‘liq emas — saytdan qaytadan nusxalang.")
            err = None
            for m in [x for x in TUTOR_M if x[5] == p]:
                try:
                    [x async for x in ai_stream_one(p, m[6], "Reply with one word.", [{"role": "user", "content": "Say OK"}], 16, None, k_)]
                    err = None
                    break
                except FamError as e:
                    if getattr(e, "status", 0) == 429:      # limit tugagan — kalit baribir to'g'ri
                        err = None
                        break
                    err = e
                    if (getattr(e, "cool", None) or ("", 0, ""))[2] == "kalit":
                        break
            if err:
                raise FamError(f"Kalit ishlamadi: {err}")
            for k in [k for k in _TC if k == "p:" + p or any(k == "m:" + x[6] for x in TUTOR_M if x[5] == p)]:
                _TC.pop(k, None)
            await db.execute("INSERT INTO ai_keys(name, value) VALUES(?, ?) ON CONFLICT(name) DO UPDATE SET value=excluded.value", p, k_)
            AIK[p] = k_
            log.info("Ustoz AI kaliti qo‘shildi: %s (%s)", p, uid)
        return {"ok": True, "ais": tutor_list(), "provs": prov_list(), "ai_sel": await tutor_sel(uid), "ai": bool(tutor_on()), "can_key": True}
    if "ai" in body:                 # 🤖 Ustoz qaysi AI bilan javob berishi — har kim o'zi uchun tanlaydi
        if body["ai"] != "avto" and body["ai"] not in tutor_on():
            raise FamError("Bu AI hali ulanmagan.")
        await kv_set(f"tutor_ai:{uid}", body["ai"])
        return {"ok": True, "ai_sel": body["ai"]}
    if body.get("clear"):
        await db.execute("DELETE FROM kurs_chat WHERE user_id=? AND course=? AND role IN ('user', 'assistant')", uid, key)
        return {"ok": True}
    q = str(body.get("q") or "").strip()[:1500]
    await ask_check(uid, key, q)
    prov = await tutor_sel(uid)
    sysm, msgs, last_a = await ask_prepare(uid, key, c, enr, q, body.get("lg"), prov)
    use = {}
    txt = "".join([x async for x in tutor_stream(prov, sysm, msgs, 1600 if body.get("lg") else 1200, use, member_name(uid))]).strip()
    if not txt:
        raise FamError("SI bo‘sh javob qaytardi — qayta urinib ko‘ring.", 502)
    tok = use.get("tok", 0)
    return {**await ask_finish(uid, key, c, q, txt, tok, last_a), "who": use.get("who"), "who_k": use.get("who_k")}


async def ask_check(uid, key, q):
    if len(q) < 2:
        raise FamError("Savolingizni yozing.")
    lim = KURS_ASK_DAY + await ask_extra(uid, key)
    if await kurs_ai_used(uid, "user") >= lim:
        raise FamError(f"Bugungi savollar tugadi ({lim} ta). Ertaga davom etamiz — yoki 🪙 tangaga +5 savol oling.")


async def lg_ai_report(uid, lg) -> str:
    """🧑‍🏫 Ustoz tahlili uchun: qo'shimcha darsliklar natijalari (bitta kitob — batafsil, «all» — hammasi qisqa)."""
    if not _lg:
        lg_load()
    P = await lg_prog(uid)
    one = int(lg) if str(lg).isdigit() and int(lg) in _lg else None
    out = []
    for b, bk in sorted(_lg.items()):
        pb = P.get(b, {})
        if (one and b != one) or (not one and not pb):
            continue
        tot, got = lg_book_work(bk, pb)
        out.append(f"- {lg_bname(b)} ({bk.get('level') or ''}): ishlangan {round(100 * len(got) / tot) if tot else 0}% ({len(got)}/{tot} mashq), "
                   f"to‘g‘ri {round(sum(got) / len(got)) if got else '—'}%")
        rows = []
        for u, x in sorted(bk["units"].items()):
            bp = pb.get(u, {})
            if bk["series"] in LG_GRAM:
                for k in x.get("blocks", []) or []:
                    if k.get("k") == "ex" and k["id"] in bp:
                        rows.append((bp[k["id"]], f"«{x.get('title') or u}» · {k.get('n')}-mashq: {(k.get('inst') or '')[:70]}"))
            else:
                for e, v in bp.items():
                    if e not in ("learn", "exam"):
                        rows.append((v, f"{u}-unit «{x.get('title') or u}» · {LG_EX.get(e, e)}"))
        weak = sorted(r for r in rows if r[0] < 80)
        for v, t in weak[:(20 if one else 5)]:
            out.append(f"    zaif: {t} — {v}%")
        if one:
            good = sorted((r for r in rows if r[0] >= 90), reverse=True)
            out += [f"    yaxshi: {t} — {v}%" for v, t in good[:8]]
    if not out:
        return "Qo‘shimcha darsliklarda hali natija yo‘q."
    return "\n".join(out[:90])


async def ask_prepare(uid, key, c, enr, q, lg=None, prov="claude"):
    prog = await kurs_prog(uid, key)
    s = kurs_summary(c, prog, enr)
    st = await kurs_stats(uid, key, c)
    L = c["days"].get(s["cur"]) or {}
    sysm = KURS_TUTOR_SYS.format(name="⟦ISM⟧", goal=c["plan"]["goal"], target=enr["target"], start_band=c["plan"].get("from_band", ""),
                                 exam=enr["exam"], day=s["cur"], title=L.get("title", ""),
                                 stats=json.dumps({"aniqlik_%": st["acc"], "savol_turlari_%": {k: v["pct"] for k, v in st["qtypes"].items()},
                                                   "haftalik_testlar": st["tests"][-3:], "writing_band": st["writing_band"]}, ensure_ascii=False))
    if lg:                          # 📚 qo'shimcha darsliklar bo'yicha tahlil so'raldi
        sysm += ("\n\nO‘quvchi QO‘SHIMCHA DARSLIKLARDAGI natijalarini tahlil qilishni so‘radi. Ma’lumotlar (foiz — har mashqdagi eng yaxshi natija):\n"
                 + await lg_ai_report(uid, lg)
                 + "\nTahlil qiling: kuchli va zaif tomonlari, aniq qaysi unit/mashqlarni qayta ishlash kerak (nomi bilan), ishlanish va aniqlik muvozanati, "
                   "keyingi 7 kunga qisqa reja. Zaif mavzu bo‘yicha 2–3 ta misol bilan qoidani eslatib, oxirida qisqa mini mashq bering.")
    hist = await db.fetch("SELECT id, role, text FROM kurs_chat WHERE user_id=? AND course=? AND role IN ('user', 'assistant') ORDER BY id DESC LIMIT 8", uid, key)
    last_a = next((r for r in hist if r["role"] == "assistant"), None)          # ustozning oxirgi xabari (mashq shu yerda)
    msgs = [{"role": r["role"], "content": r["text"]} for r in reversed(hist)]
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    msgs.append({"role": "user", "content": q})
    return sysm, msgs, last_a


async def ask_finish(uid, key, c, q, txt, tok, last_a) -> dict:
    at = now().isoformat(timespec="seconds")
    await db.execute("INSERT INTO kurs_chat(user_id, course, role, text, at, tokens) VALUES(?, ?, 'user', ?, ?, 0)", uid, key, q, at)
    await db.execute("INSERT INTO kurs_chat(user_id, course, role, text, at, tokens) VALUES(?, ?, 'assistant', ?, ?, ?)", uid, key, txt, at, tok)
    got = []
    m = re.search(r"\[\[SCORE:(\d+)\s*/\s*(\d+)\]\]", txt)
    ex = re.search(r"\[\[EX:(\d+)\]\]", last_a["text"]) if last_a else None
    if m and ex:                     # faqat ustoz bergan oxirgi mashqqa javob — bir marta
        k, n_ = min(int(m.group(1)), int(m.group(2))), int(ex.group(1))
        k = min(k, n_)
        room = TUTOR_CAP - await coins_today(uid, key, ("tutor",))
        if k and room > 0 and not await db.fetchrow("SELECT 1 AS x FROM kurs_coins WHERE user_id=? AND ref=?", uid, f"tx:{last_a['id']}"):
            amt = min(room, k * 2 + (3 if k == n_ and n_ >= 3 else 0))
            await coin(uid, key, "tutor", f"tx:{last_a['id']}", amt, f"🧑‍🏫 Ustoz mashqi: {k}/{n_} to‘g‘ri", got)
            await coin_after(uid, key, c, None, got)
    return {"ok": True, "answer": tutor_clean(txt), "coins": await coins_out(uid, key, got), "left": max(0, KURS_ASK_DAY + await ask_extra(uid, key) - await kurs_ai_used(uid, "user"))}


async def claude_stream(system: str, messages: list, max_tokens=1200, usage: dict = None):
    """Claude javobini bo'lak-bo'lak (stream) beradi."""
    import aiohttp
    if not ANTHROPIC_KEY:
        raise FamError("SI ulanmagan: Render → Environment’ga ANTHROPIC_API_KEY qo‘shilmagan.", 503)
    async with aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=120, sock_read=60)) as ses:
        async with ses.post("https://api.anthropic.com/v1/messages",
                            headers={"x-api-key": ANTHROPIC_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                            json={"model": KURS_MODEL, "max_tokens": max_tokens, "system": system, "messages": messages, "stream": True}) as r:
            if r.status != 200:
                log.warning("Kurs SI stream xatosi %s: %s", r.status, (await r.text())[:300])
                raise FamError("SI hozir javob bermadi — birozdan keyin qayta urinib ko‘ring.", 502)
            async for raw in r.content:
                line = raw.decode("utf-8", "ignore").strip()
                if not line.startswith("data:"):
                    continue
                try:
                    ev = json.loads(line[5:].strip())
                except ValueError:
                    continue
                t = ev.get("type")
                if t == "content_block_delta" and (ev.get("delta") or {}).get("type") == "text_delta":
                    yield ev["delta"].get("text") or ""
                elif t in ("message_start", "message_delta") and usage is not None:
                    u = (ev.get("message") or {}).get("usage") or ev.get("usage") or {}
                    usage["tok"] = usage.get("tok", 0) + int(u.get("input_tokens") or 0) + int(u.get("output_tokens") or 0)
                elif t == "error":
                    raise FamError("SI javobi uzildi — qayta urinib ko‘ring.", 502)


# ---------------------------- 🤖 Ustoz qaysi AI bilan javob beradi (faqat suhbat; Writing/Speaking bahosi va testlar — Claude) ----------------------------
# Tanlov model bo'yicha (bitta xizmatda bir nechta model): id, nomi, kimniki, belgi, izoh, xizmat, model
TUTOR_M = (
    ("claude", "Claude", "Anthropic", "🟠", "Eng sifatli · pullik", "claude", ""),
    ("gpt-oss", "GPT-OSS 120B", "OpenAI", "🟢", "Tez, o‘zbekcha tushuntirishi yaxshi", "groq", "openai/gpt-oss-120b"),
    ("qwen", "Qwen 3.8", "Alibaba", "🔶", "Juda tez, o‘zbekchasi o‘rtacha", "groq", "qwen/qwen3.8-27b"),
    ("ernie", "ERNIE 5.5", "Baidu", "🔵", "Qisqa va aniq javob", "openrouter", "baidu/ernie-5.5-flash-preview:free"),
    ("particle", "Particle 1", "Particle AI", "🟣", "Tez va qisqa", "openrouter", "particle-ai/particle-1:free"),
    ("nemotron", "Nemotron 3 Ultra", "NVIDIA", "🟩", "Batafsil, lekin sekin — 30 soniyagacha", "openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free"),
    ("gemma", "Gemma 4", "Google", "🔷", "Tez-tez band bo‘ladi", "openrouter", "google/gemma-4-31b-it:free"),
    ("gemini", "Gemini", "Google", "💠", "Bepul tarifda kunlik limit", "gemini", GEMINI_TEXT_MODEL),
    ("mistral", "Mistral Small", "Mistral AI", "🌬️", "Yengil model", "mistral", TUTOR_MODELS["mistral"]),
    ("mistral-large", "Mistral Large 4", "NVIDIA orqali", "🟧", "Katta model · sinov tarifi", "nvidia", TUTOR_MODELS["nvidia"]),
    ("command-a", "Command A", "Cohere", "🟤", "Oyiga ~1000 savol", "cohere", TUTOR_MODELS["cohere"]),
)
TM = {m[0]: m for m in TUTOR_M}
# 🔑 kalit qo'shiladigan bepul xizmatlar: id, nomi, qaysi modellar
PROVS = (("groq", "Groq", "GPT-OSS 120B, Qwen 3.8"), ("openrouter", "OpenRouter", "ERNIE, Particle, Nemotron, Gemma"), ("gemini", "Google Gemini", "Gemini"),
         ("mistral", "Mistral", "Mistral Small"), ("nvidia", "NVIDIA", "Mistral Large 4"), ("cohere", "Cohere", "Command A"))
PROV_N = {"claude": "Claude", **{p: n for p, n, _ in PROVS}}
OLD_SEL = {"groq": "gpt-oss", "openrouter": "gemma", "nvidia": "mistral-large", "cohere": "command-a"}     # avvalgi (xizmat bo'yicha) tanlovlar
_TC: dict = {}           # "m:<model>" yoki "p:<xizmat>" -> (qachongacha epoch, sabab) — band/limit tugagan
DAY_RE = re.compile(r"per[\s_-]*day|perday|daily|\b[rt]pd\b", re.I)
GONE_RE = re.compile(r"decommission|model[_ ]not[_ ]found|does not exist|not a valid model|no such model|no longer available|no endpoints found|is not found", re.I)


# 🔑 ilovadan qo'shilgan kalitlar — alohida jadvalda (SCHEMA'da yo'q, shuning uchun zaxira fayllariga va kanalga tushmaydi)
AIK: dict = {}
AIK_SITES = {"gemini": "https://aistudio.google.com/apikey", "groq": "https://console.groq.com/keys", "mistral": "https://console.mistral.ai/api-keys",
             "openrouter": "https://openrouter.ai/keys", "nvidia": "https://build.nvidia.com/settings/api-keys", "cohere": "https://dashboard.cohere.com/api-keys"}


def ai_key(p) -> str:
    return AIK.get(p) or {"claude": ANTHROPIC_KEY, "gemini": GEMINI_KEY, **TUTOR_KEYS}.get(p) or ""


async def aik_load():
    try:
        await db.execute("CREATE TABLE IF NOT EXISTS ai_keys (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
        AIK.clear()
        AIK.update({r["name"]: r["value"] for r in await db.fetch("SELECT name, value FROM ai_keys")})
    except Exception:
        log.exception("AI kalitlari o‘qilmadi")


def tutor_on() -> list:
    """Kaliti bor modellar (tartib bilan)."""
    return [m[0] for m in TUTOR_M if ai_key(m[5])]


def tutor_left(mid) -> float:
    """Model qancha soniyadan keyin bo'shaydi (0 — tayyor)."""
    t = time.time()
    return max([v[0] - t for v in (_TC.get("m:" + TM[mid][6]), _TC.get("p:" + TM[mid][5])) if v] + [0])


def tutor_list() -> list:
    on = tutor_on()
    out = [{"k": "avto", "n": "Avto", "by": "", "i": "✨", "d": "Eng yaxshisi birinchi, band bo‘lsa — keyingisi (tavsiya)", "on": bool(on), "ok": True, "min": 0}]
    for mid in on:
        _, n, by, i, d, p, _m = TM[mid]
        lf = tutor_left(mid)
        out.append({"k": mid, "n": n, "by": by, "i": i, "d": d, "on": True, "ok": lf <= 0, "min": max(1, round(lf / 60)) if lf > 0 else 0})
    return out


def prov_list() -> list:
    return [{"k": p, "n": n, "d": ms, "on": bool(ai_key(p)), "own": p in AIK, "site": AIK_SITES.get(p)} for p, n, ms in PROVS]


async def tutor_sel(uid) -> str:
    on, v = tutor_on(), await kv_get(f"tutor_ai:{uid}")
    v = OLD_SEL.get(v, v)
    if v == "avto" or v in on:
        return v
    return "claude" if "claude" in on else "avto"


def tutor_order(sel) -> list:
    """Navbat: tanlangani birinchi, keyin bepullar, eng oxirida Claude (pullik)."""
    on = tutor_on()
    auto = [m for m in on if m != "claude"] + (["claude"] if "claude" in on else [])
    return auto if sel not in on else [sel] + [m for m in auto if m != sel]


def _utc_midnight() -> float:
    n = datetime.now(timezone.utc)
    return ((n + timedelta(days=1)).replace(hour=0, minute=2, second=0, microsecond=0) - n).total_seconds()


def ai_why(raw: str, status: int) -> str:
    """AI xizmati xato javobidan qisqa sabab: «(403: … )»."""
    msg = ""
    try:
        j = json.loads(raw)
        e = j[0] if isinstance(j, list) and j else j
        e = e.get("error", e) if isinstance(e, dict) else e
        if isinstance(e, dict):
            rs = [d.get("reason") for d in (e.get("details") or []) if isinstance(d, dict) and d.get("reason")]
            msg = " ".join(x for x in (rs[0] if rs else "", str(e.get("message") or e.get("detail") or e.get("title") or "")) if x)
        else:
            msg = str(e)
    except Exception:
        msg = raw
    msg = re.sub(r"(AIza|gsk_|sk-or-|nvapi-)[\w-]+", "***", re.sub(r"\s+", " ", msg)).strip()[:160]
    return f" ({status}: {msg})" if msg else f" ({status})"


class TutorErr(FamError):
    """AI xatosi + qanchaga chetga olinadi: cool = (kalit, soniya, sabab) yoki None."""
    def __init__(self, msg, status=502, cool=None):
        super().__init__(msg, status)
        self.cool = cool


async def ai_stream_one(prov, model, system, messages, max_tokens=1200, usage=None, key=None):
    """Bitta xizmat + model javobini bo'lak-bo'lak beradi (o'ylash qismi ko'rsatilmaydi)."""
    if prov == "claude":
        async for x in claude_stream(system, messages, max_tokens, usage):
            yield x
        return
    import aiohttp
    nm = PROV_N.get(prov, prov)
    msgs = []                        # ketma-ket bir xil rollar birlashtiriladi (Gemini navbat talab qiladi)
    for m in messages:
        if msgs and msgs[-1][0] == m["role"]:
            msgs[-1][1] += "\n\n" + m["content"]
        else:
            msgs.append([m["role"], m["content"]])
    mx = max_tokens + 1200           # bu modellar o'ylash uchun ham shu hisobdan token sarflaydi
    if prov == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse"
        head = {"x-goog-api-key": key or ai_key("gemini")}
        pay = {"systemInstruction": {"parts": [{"text": system}]},
               "contents": [{"role": "user" if r == "user" else "model", "parts": [{"text": t}]} for r, t in msgs],
               "generationConfig": {"maxOutputTokens": mx}}
    else:
        url = TUTOR_OAI[prov][1]
        head = {"Authorization": f"Bearer {key or ai_key(prov)}"}
        pay = {"model": model, "stream": True, TUTOR_OAI[prov][5]: mx,
               "messages": [{"role": "system", "content": system}] + [{"role": r, "content": t} for r, t in msgs]}
        if prov == "groq" and "gpt-oss" in model:
            pay["reasoning_effort"] = "low"
        elif prov == "openrouter":
            pay["reasoning"] = {"effort": "low"}
    mk, pk = "m:" + model, "p:" + prov
    try:
        async with aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=120, sock_connect=15, sock_read=45)) as ses:
            async with ses.post(url, headers=head, json=pay) as r:
                if r.status != 200:
                    raw_ = await r.text()
                    log.warning("Ustoz %s %s xatosi %s: %s", nm, model, r.status, raw_[:300])
                    why, st = ai_why(raw_, r.status), r.status
                    if st in (413, 429):
                        if DAY_RE.search(raw_):
                            cool = (pk if prov == "openrouter" else mk, _utc_midnight(), "kun")      # OpenRouter'da kunlik limit butun hisobniki
                        else:
                            try:
                                ra = float(r.headers.get("retry-after") or 0)
                            except (TypeError, ValueError):
                                ra = 0
                            cool = (mk, ra or 60, "limit")
                        raise TutorErr(f"{nm} bepul limiti hozircha tugadi{why}", 429, cool)
                    if st in (401, 402, 403):
                        raise TutorErr(f"{nm} kaliti noto‘g‘ri yoki ruxsat yo‘q{why}", 502, (pk, 3600, "kalit"))
                    if st == 404 or GONE_RE.search(raw_):
                        raise TutorErr(f"{nm}: model topilmadi{why}", 502, (mk, 86400, "model"))
                    raise TutorErr(f"{nm} javob bermadi{why}", 502, None if st in (400, 422) else (mk, 60, "aloqa"))
                think, buf = None, ""            # boshidagi <think>…</think> ko'rsatilmaydi
                async for raw in r.content:
                    line = raw.decode("utf-8", "ignore").strip()
                    if not line.startswith("data:") or line.endswith("[DONE]"):
                        continue
                    try:
                        ev = json.loads(line[5:].strip())
                    except ValueError:
                        continue
                    if ev.get("error"):
                        log.warning("Ustoz %s oqimi: %s", nm, str(ev["error"])[:200])
                        raise TutorErr(f"{nm} javobi uzildi", 502, (mk, 60, "aloqa"))
                    tok = None
                    if prov == "gemini":
                        for p in (((ev.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []):
                            if p.get("text") and not p.get("thought"):
                                yield p["text"]
                        tok = (ev.get("usageMetadata") or {}).get("totalTokenCount")
                    else:
                        t = (((ev.get("choices") or [{}])[0] or {}).get("delta") or {}).get("content")
                        if isinstance(t, list):          # Mistral ba'zi modellarda bo'laklar ro'yxatini beradi
                            t = "".join(x.get("text") or "" for x in t if isinstance(x, dict) and x.get("type") == "text")
                        if t and think is not False:
                            buf += t
                            s_ = buf.lstrip()
                            if think is None:
                                if not s_ or "<think>".startswith(s_):
                                    continue
                                think = s_.startswith("<think>")
                            if think:
                                if "</think>" not in s_:
                                    continue
                                s_ = s_.split("</think>", 1)[1].lstrip()
                            think, t = False, s_
                        if t:
                            yield t
                        tok = (ev.get("usage") or (ev.get("x_groq") or {}).get("usage") or {}).get("total_tokens")
                    if tok and usage is not None:
                        usage["tok"] = int(tok)
    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
        log.warning("Ustoz %s ulanmadi: %s", nm, type(e).__name__)
        raise TutorErr(f"{nm} bilan aloqa bo‘lmadi", 502, (mk, 60, "aloqa"))


async def tutor_stream(sel, system, messages, max_tokens=1200, usage=None, ism="o‘quvchi"):
    """Tanlangan AI javob beradi; u band bo'lsa yoki ishlamasa — navbatdagisi (birinchi so'z chiqquncha). Kim javob bergani usage['who']da."""
    usage = {} if usage is None else usage
    t0, last = time.time(), None
    for mid in tutor_order(sel):
        if time.time() - t0 > 100:
            break
        if tutor_left(mid) > 0:
            continue
        _, n, _b, _i, _d, prov, model = TM[mid]
        sysm = system.replace("⟦ISM⟧", ism if prov == "claude" else "o‘quvchi")         # bepul xizmatlarga ism yuborilmaydi
        started = False
        try:
            async for x in ai_stream_one(prov, model, sysm, messages, max_tokens, usage):
                if x:
                    if not started:
                        usage["who"], usage["who_k"] = n, mid
                    started = True
                    yield x
            if started:
                return
            last = TutorErr(f"{n} bo‘sh javob qaytardi", 502)
            _TC["m:" + model] = (time.time() + 60, "bo‘sh")
        except FamError as e:
            if started:
                raise FamError("SI javobi uzildi — qayta urinib ko‘ring.", 502)
            last = e
            c = getattr(e, "cool", None)
            if c:
                _TC[c[0]] = (time.time() + max(2, min(86400, c[1])), c[2])
    on = [m for m in tutor_order(sel)]
    if not on:
        raise FamError("SI ulanmagan — Ustoz’dagi AI tugmasidan bepul AI kalitini qo‘shing.", 503)
    lf = min(tutor_left(m) for m in on)
    if lf > 0:
        raise FamError(f"Hamma AI hozir band — taxminan {max(1, round(lf / 60))} daqiqadan keyin qayta urinib ko‘ring." if lf <= 900
                       else "Bugungi bepul limitlar tugadi — ertaga yana ishlaydi yoki boshqa AI kalitini qo‘shing.", 503)
    raise FamError(f"{last} — qayta urinib ko‘ring." if last else "SI hozir javob bermadi — qayta urinib ko‘ring.", 502)


def init_uid(request):
    """@api bilan bir xil tekshiruv (oqimli javoblar uchun)."""
    try:
        data = safe_parse_webapp_init_data(TOKEN, request.headers.get("X-Init-Data", ""))
    except ValueError:
        raise FamError("Ilovani Telegram ichidan oching.", 401)
    if not data.user or time.time() - data.auth_date.timestamp() > 7 * 86400:
        raise FamError("Sessiya eskirgan. Ilovani yopib, qayta oching.", 401)
    if data.user.id not in ALL_IDS:
        raise FamError("Bu ilova faqat oila a’zolari uchun.", 403)
    return data.user.id


async def f_kurs_ask_stream(request):
    """🧑‍🏫 Ustoz javobi so'zma-so'z (NDJSON qatorlar): {"t": "..."} … {"done": true, ...}."""
    try:
        uid = init_uid(request)
        _last_req[0] = time.time()
        body = await request.json()
        key = str(body.get("c") or "")
        c = kurs_get(key)
        enr = await kurs_enr(uid, key)
        if not enr:
            raise FamError("Avval kursga yoziling.", 403)
        q = str(body.get("q") or "").strip()[:1500]
        await ask_check(uid, key, q)
        prov = await tutor_sel(uid)
        sysm, msgs, last_a = await ask_prepare(uid, key, c, enr, q, body.get("lg"), prov)
        mx = 1600 if body.get("lg") else 1200
    except FamError as e:
        return web.json_response({"error": str(e)}, status=getattr(e, "status", 400))
    except Exception:
        log.exception("Ustoz oqimi")
        return web.json_response({"error": "Serverda xatolik."}, status=500)
    resp = web.StreamResponse(headers={"Content-Type": "application/x-ndjson; charset=utf-8", "Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
    await resp.prepare(request)
    full, sent, usage = "", 0, {}
    try:
        async for ch in tutor_stream(prov, sysm, msgs, mx, usage, member_name(uid)):
            full += ch
            vis = full.split("[[")[0]                     # texnik belgilar ([[EX]], [[SCORE]]) ko'rsatilmaydi
            if vis.endswith("["):
                vis = vis[:-1]
            if len(vis) > sent:
                await resp.write((json.dumps({"t": vis[sent:]}, ensure_ascii=False) + "\n").encode())
                sent = len(vis)
        if not full.strip():
            raise FamError("SI bo‘sh javob qaytardi — qayta urinib ko‘ring.", 502)
        res = {**await ask_finish(uid, key, c, q, full, usage.get("tok", 0), last_a), "who": usage.get("who"), "who_k": usage.get("who_k")}
        db.ver += 1                               # GET keshlari yangilansin
        await resp.write((json.dumps({"done": True, **res}, ensure_ascii=False) + "\n").encode())
    except FamError as e:
        await resp.write((json.dumps({"error": str(e)}, ensure_ascii=False) + "\n").encode())
    except Exception as e:
        log.warning("Ustoz oqimi uzildi: %s", e)
        await resp.write((json.dumps({"error": "SI bilan aloqa uzildi — qayta urinib ko‘ring."}, ensure_ascii=False) + "\n").encode())
    await resp.write_eof()
    return resp


@api
async def f_kurs_report(request, body):
    """Ustozga (Claude chatiga) yuborish uchun natijalar matni — keyingi oy darslari shunga moslab tuziladi."""
    uid = request["uid"]
    key = request.query.get("c") or ""
    c = kurs_get(key)
    enr = await kurs_enr(uid, key)
    if not enr:
        raise FamError("Avval kursga yoziling.", 403)
    prog = await kurs_prog(uid, key)
    s = kurs_summary(c, prog, enr)
    st = await kurs_stats(uid, key, c)
    KN = {"vocab": "Lug‘at", "grammar": "Grammatika", "reading": "Reading", "listening": "Listening", "review": "Takrorlash"}
    QN = {"mcq": "Test (variantli)", "gap": "Bo‘sh joy", "tfng": "True/False/Not Given", "ynng": "Yes/No/Not Given", "short": "Qisqa javob"}
    lines = [f"🎓 {c['plan']['title']} — natijalarim ({uz_day(today())} {today().year})",
             f"Boshlangan: {enr['start']} · imtihon: {enr['exam']} · maqsad: {enr['target']}",
             f"Kurs kuni: {s['cur']} (reja bo‘yicha {s['cal']}-kun) · bajarildi: {s['pct']}% · {st['active_days']} kun faol · {st['minutes'] // 60} soat · ketma-ket {st['streak']} kun", "",
             "Aniqlik (bo‘limlar):"] + [f"  • {KN.get(k, k)}: {v}%" for k, v in st["acc"].items()] + ["", "Savol turlari:"] + \
            [f"  • {QN.get(k, k)}: {v['pct']}% ({v['n']} ta)" for k, v in sorted(st["qtypes"].items(), key=lambda x: x[1]["pct"])] + ["", "Haftalik testlar (taxminiy ball):"] + \
            [f"  • {t['week']}-hafta: " + ", ".join(f"{k} {t[k]}" for k in ("reading", "listening", "writing", "speaking", "overall") if t.get(k) is not None) for t in st["tests"]]
    wr = await db.fetch("SELECT day, block, band, feedback FROM kurs_prog WHERE user_id=? AND course=? AND feedback IS NOT NULL ORDER BY day DESC LIMIT 4", uid, key)
    if wr:
        lines += ["", "SI tekshiruvlari (oxirgilari):"]
        for r in wr:
            try:
                f_ = json.loads(r["feedback"])
            except ValueError:
                continue
            lines.append(f"  • {r['day']}-kun {r['block']}: band {r['band']} — {str(f_.get('next') or '')[:160]}")
    return {"text": "\n".join(lines)}


# ---------------------------- 🎓 Kurs 2: xatolar daftari, mock imtihon, so'z banki, eslatmalar, musobaqa ----------------------------
MOCK_LIMIT = {"L": 32, "R": 60, "W": 60, "S": 15}      # daqiqa (Listening 30 + 2 tekshirish)
MOCK_PARTS = ("L", "R", "W", "S")
ERR_CATS = {"article": "Artikllar (a/an/the)", "tense": "Zamonlar", "agreement": "Ega-kesim moslashuvi", "plural": "Birlik/ko‘plik",
            "preposition": "Predloglar", "word_choice": "So‘z tanlash", "spelling": "Imlo", "punctuation": "Tinish belgilari",
            "linking": "Bog‘lovchilar", "word_order": "So‘z tartibi", "form": "So‘z shakli (-ing, -ed, -ly)", "other": "Boshqa"}
KURS_NOTIFY_KINDS = ("vocab", "grammar", "reading", "listening", "writing", "speaking")
KMSG = {
    "block": "{icon} <b>{kind} vaqti!</b>\n{n}-kun: «{title}» — {min} daqiqa.",
    "streak": "🔥 <b>{streak} kunlik ketma-ketlik</b> uzilmasin! Bugun kursga hali kirmadingiz.\nVaqt kam bo‘lsa — 20 daqiqalik ⚡ mini dars ham hisobga o‘tadi.",
    "start": "🎓 Bugun hali kursga kirmadingiz.\nVaqt kam bo‘lsa — 20 daqiqalik ⚡ mini dars ham hisobga o‘tadi.",
    "mock": "📋 Bugun yakshanba — <b>{n}-mock imtihon</b>.\nTaxminan 2 soat 45 daqiqa. Tinch joy, quloqchin va suv tayyorlang. Omad! 💪",
    "talk": "💬 Bugun ingliz tilida suhbat kuni: <b>{topic}</b>\n15 daqiqa — faqat inglizcha. Savollar ilovada.",
}
KIND_UZ = {"vocab": ("📝", "Lug‘at"), "grammar": ("🧩", "Grammatika"), "reading": ("📖", "Reading"), "listening": ("🎧", "Listening"),
           "writing": ("✍️", "Writing"), "speaking": ("🗣", "Speaking"), "review": ("🔁", "Takrorlash")}
L_BANDS = ((39, 9.0), (37, 8.5), (35, 8.0), (32, 7.5), (30, 7.0), (26, 6.5), (23, 6.0), (18, 5.5), (16, 5.0), (13, 4.5), (10, 4.0), (8, 3.5), (6, 3.0), (4, 2.5))
R_BANDS = ((39, 9.0), (37, 8.5), (35, 8.0), (33, 7.5), (30, 7.0), (27, 6.5), (23, 6.0), (19, 5.5), (15, 5.0), (13, 4.5), (10, 4.0), (8, 3.5), (6, 3.0), (4, 2.5))


def raw_band(score: int, total: int, table) -> float:
    s = round(40 * score / total) if total else 0
    return next((b for lim, b in table if s >= lim), 2.0)


def ielts_round(x: float) -> float:
    return int(x * 2 + 0.5) / 2


def kurs_post_load(c: dict):
    """Yakshanba: mock fayli bor bo'lsa — kun «takrorlash + mock imtihon» bo'ladi (eski qisqa test o'rniga)."""
    for n, L in list(c["days"].items()):
        m = c["mocks"].get(n // 7) if n % 7 == 0 else None
        if not m:
            continue
        keep = [{**b, "title": re.sub(r"^Haftalik test:\s*", "", b["title"])} for b in L["blocks"] if b["kind"] == "review"]
        c["days"][n] = {**L, "title": f"{m['title']}: to‘liq imtihon",
                        "focus": "Haftaning so‘zlarini takrorlang, so‘ng haqiqiy imtihon sharoitida to‘liq mock: Listening, Reading, Writing, Speaking. Bo‘limlarni bugun yoki ertaga topshirish mumkin.",
                        "blocks": keep + [{"id": "mock", "kind": "mock", "title": f"{m['title']} — to‘liq IELTS", "min": sum(MOCK_LIMIT.values()) - 2, "mock": m["n"]}]}


def kurs_get_mock(c, n):
    m = c["mocks"].get(n)
    if not m:
        raise FamError("Mock topilmadi.", 404)
    return m


def mock_qs(m: dict, part: str) -> list:
    """Bo'limning hamma savollari ketma-ket (1–40)."""
    if part == "L":
        return [q for s in m["listening"] for q in s["qs"]]
    if part == "R":
        return [q for p in m["reading"] for q in p["qs"]]
    return []


def _hide(q):
    return {k: v for k, v in q.items() if k not in ("a", "why")}


def mock_public(m: dict, part: str, done: bool) -> dict:
    if part == "L":
        return {"sections": [{"title": s["title"], "tip": s.get("tip"), "audio": audio_lines(s), "script": s["script"] if done else None,
                              "qs": s["qs"] if done else [_hide(q) for q in s["qs"]]} for s in m["listening"]]}
    if part == "R":
        return {"passages": [{"title": p["title"], "text": p["text"], "qs": p["qs"] if done else [_hide(q) for q in p["qs"]]} for p in m["reading"]]}
    if part == "W":
        return {k: {"task": t["task"], "data": t.get("data"), "model": t["model"] if done else None} for k, t in m["writing"].items()}
    return {"p1": m["speaking"]["p1"], "p2": m["speaking"]["p2"], "p3": m["speaking"]["p3"]}


async def mock_rows(uid, key, n) -> dict:
    return {r["part"]: r for r in await db.fetch("SELECT * FROM kurs_mock WHERE user_id=? AND course=? AND n=?", uid, key, n)}


def mock_unlocked(s: dict, n: int) -> bool:
    return max(s["cal"], s["cur"]) >= 7 * n - 1        # shanbadan ochiq (yakshanba kuni — rejadagi kun)


async def mock_results(uid, key, c) -> list:
    out = []
    rows = await db.fetch("SELECT n, part, score, total, band, finished FROM kurs_mock WHERE user_id=? AND course=? AND finished IS NOT NULL ORDER BY n", uid, key)
    by: dict = {}
    for r in rows:
        by.setdefault(r["n"], {})[r["part"]] = r
    for n, ps in sorted(by.items()):
        x = {"n": n, "week": n, "title": (c["mocks"].get(n) or {}).get("title", f"Mock {n}")}
        for p, k in (("L", "listening"), ("R", "reading"), ("W", "writing"), ("S", "speaking")):
            if p in ps and ps[p]["band"] is not None:
                x[k] = float(ps[p]["band"])
                if ps[p]["total"]:
                    x[k + "_raw"] = f"{ps[p]['score']}/{ps[p]['total']}"
        vs = [x[k] for k in ("listening", "reading", "writing", "speaking") if k in x]
        x["overall"] = ielts_round(sum(vs) / len(vs)) if len(vs) == 4 else None
        x["done"] = len(ps) == 4
        out.append(x)
    return out


async def mist_upsert(uid, key, day, block, qs, oks, given):
    at = now().isoformat(timespec="seconds")
    for i, ok in enumerate(oks):
        if ok:
            await db.execute("DELETE FROM kurs_mist WHERE user_id=? AND course=? AND day=? AND block=? AND qi=?", uid, key, day, block, i)
        else:
            g = str(given[i] if i < len(given) else "")[:200]
            await db.execute("INSERT INTO kurs_mist(user_id, course, day, block, qi, wrong, hits, at) VALUES(?, ?, ?, ?, ?, ?, 0, ?) "
                             "ON CONFLICT(user_id, course, day, block, qi) DO UPDATE SET wrong=excluded.wrong, at=excluded.at", uid, key, day, block, i, g, at)


def mist_source(c, day, block):
    """Xato savolning manbasi: (savollar, kontekst). day < 0 — mock (-n), block: L1..L4 / R1..R3."""
    if day < 0:
        m = c["mocks"].get(-day)
        if not m:
            return None, None
        i = int(block[1:]) - 1
        if block[0] == "L" and 0 <= i < len(m["listening"]):
            s = m["listening"][i]
            return s["qs"], {"kind": "listening", "title": f"{m['title']} · {s['title']}", "text": s["script"]}
        if block[0] == "R" and 0 <= i < len(m["reading"]):
            p = m["reading"][i]
            return p["qs"], {"kind": "reading", "title": f"{m['title']} · {p['title']}", "text": p["text"]}
        return None, None
    L = c["days"].get(day) or {}
    b = next((x for x in L.get("blocks", []) if x["id"] == block), None)
    if not b:
        return None, None
    ctx = None
    if b["kind"] == "reading":
        ctx = {"kind": "reading", "title": b["title"], "text": b["text"]}
    elif b["kind"] == "listening":
        ctx = {"kind": "listening", "title": b["title"], "text": b["script"]}
    return b.get("qs") or [], ctx


async def klog(uid, key, kind, n=1, ok=0):
    await db.execute("INSERT INTO kurs_log(user_id, course, d, kind, n, ok) VALUES(?, ?, ?, ?, ?, ?) "
                     "ON CONFLICT(user_id, course, d, kind) DO UPDATE SET n=kurs_log.n+excluded.n, ok=kurs_log.ok+excluded.ok",
                     uid, key, d_iso(today()), kind, int(n), int(ok))


async def kurs_dates(uid, key) -> set:
    a = {str(r["at"])[:10] for r in await db.fetch("SELECT at FROM kurs_prog WHERE user_id=? AND course=?", uid, key) if r["at"]}
    b = {r["d"] for r in await db.fetch("SELECT d FROM kurs_log WHERE user_id=? AND course=?", uid, key)}
    m = {str(r["finished"])[:10] for r in await db.fetch("SELECT finished FROM kurs_mock WHERE user_id=? AND course=? AND finished IS NOT NULL", uid, key)}
    return a | b | m


async def writing_map(uid, key) -> dict:
    """SI tekshiruvlaridan: xato turlari soni va Writing ballari tarixi."""
    cats: dict = {}
    hist = []
    rows = await db.fetch("SELECT day, block, band, feedback, at FROM kurs_prog WHERE user_id=? AND course=? AND feedback IS NOT NULL ORDER BY at", uid, key)
    rows += [{"day": -r["n"], "block": r["part"], "band": r["band"], "feedback": r["feedback"], "at": r["finished"]}
             for r in await db.fetch("SELECT n, part, band, feedback, finished FROM kurs_mock WHERE user_id=? AND course=? AND feedback IS NOT NULL ORDER BY finished", uid, key)]
    for r in rows:
        try:
            f_ = json.loads(r["feedback"])
        except (TypeError, ValueError):
            continue
        fbs = list(f_.values()) if isinstance(f_, dict) and "t1" in f_ else [f_]
        for f in fbs:
            for x in (f or {}).get("fix") or []:
                k = x.get("cat") if x.get("cat") in ERR_CATS else "other"
                cats[k] = cats.get(k, 0) + 1
        is_w = (r["day"] < 0 and r["block"] == "W") or (r["day"] > 0 and str(r["block"]).startswith("writing"))
        if is_w and r["band"] is not None:
            hist.append({"at": str(r["at"])[:10], "band": float(r["band"]), "mock": r["day"] < 0})
    top = sorted(cats.items(), key=lambda x: -x[1])
    return {"cats": [{"k": k, "name": ERR_CATS[k], "n": n} for k, n in top], "hist": hist[-12:]}


def week_bounds(d: date):
    a = d - timedelta(days=d.weekday())
    return a, a + timedelta(days=6)


async def duel_points(uid, key, a: date, b: date) -> dict:
    A, B = d_iso(a), d_iso(b) + "T99"
    pr = await db.fetch("SELECT day, block FROM kurs_prog WHERE user_id=? AND course=? AND at>=? AND at<=?", uid, key, A, B)
    blocks = len([r for r in pr if r["block"] != "mock"])
    lg = await db.fetch("SELECT kind, n, ok FROM kurs_log WHERE user_id=? AND course=? AND d>=? AND d<=?", uid, key, A, d_iso(b))
    L = {}
    for r in lg:
        x = L.setdefault(r["kind"], [0, 0])
        x[0] += r["n"]
        x[1] += r["ok"]
    mk = await db.fetch("SELECT part, band FROM kurs_mock WHERE user_id=? AND course=? AND finished>=? AND finished<=?", uid, key, A, B)
    cr = await db.fetchrow("SELECT SUM(amount) AS s FROM kurs_coins WHERE user_id=? AND d>=? AND d<=? AND amount>0", uid, A, d_iso(b))
    pts = int((cr or {}).get("s") or 0)
    return {"points": pts, "blocks": blocks, "mock_parts": len(mk), "words": L.get("game", [0, 0])[1] + L.get("duel", [0, 0])[1] + L.get("srs", [0])[0], "fixed": L.get("mist", [0, 0])[1]}


async def kurs_duel(uid, key):
    sp = None                     # haftalik raqib: turmush o'rtog'i, bo'lmasa kursdagi birinchi boshqa a'zo
    for x in sorted([x for x in FAMILY_IDS if x != uid], key=lambda x: x != spouse_of(uid)):
        if await kurs_enr(x, key):
            sp = x
            break
    if not sp:
        return None
    a, b = week_bounds(today())
    me, he = await duel_points(uid, key, a, b), await duel_points(sp, key, a, b)
    pa, pb = a - timedelta(days=7), b - timedelta(days=7)
    lm, lh = await duel_points(uid, key, pa, pb), await duel_points(sp, key, pa, pb)
    last = None if lm["points"] == lh["points"] == 0 else ("me" if lm["points"] > lh["points"] else "sp" if lh["points"] > lm["points"] else "tie")
    t = d_iso(today())
    rd = {"me": json.loads(await kv_get(f"kduel:{uid}:{key}:{t}") or "null"), "sp": json.loads(await kv_get(f"kduel:{sp}:{key}:{t}") or "null")}
    return {"me": me, "sp": {**he, "name": member_name(sp)}, "from": d_iso(a), "to": d_iso(b), "last": last,
            "last_pts": [lm["points"], lh["points"]], "round": rd}


def talk_topic(c, enr) -> dict:
    T = c.get("topics") or []
    if not T or not enr:
        return None
    w = max(0, (today() - d_parse(enr["start"])).days // 7)
    t = T[w % len(T)]
    return {**t, "today": today().weekday() in (2, 5), "i": w % len(T)}


@api
async def f_kurs_mist(request, body):
    uid = request["uid"]
    key = request.query.get("c") or str(body.get("c") or "")
    c = kurs_get(key)
    if not await kurs_enr(uid, key):
        raise FamError("Avval kursga yoziling.", 403)
    if request.method == "GET":
        rows = await db.fetch("SELECT day, block, qi, wrong FROM kurs_mist WHERE user_id=? AND course=? ORDER BY at", uid, key)
        lim = int(request.query.get("limit") or 30)
        items, ctxs = [], {}
        for r in rows:
            qs, ctx = mist_source(c, r["day"], r["block"])
            if not qs or r["qi"] >= len(qs):
                continue
            ck = f"{r['day']}:{r['block']}"
            if ctx:
                ctxs[ck] = ctx
            items.append({"id": f"{r['day']}:{r['block']}:{r['qi']}", "day": r["day"], "q": _hide(qs[r["qi"]]), "ctx": ck if ctx else None, "wrong": r["wrong"]})
        return {"items": items[:lim], "total": len(items), "ctxs": {k: v for k, v in ctxs.items() if any(i["ctx"] == k for i in items[:lim])}}
    res, fixed = [], 0
    for it in (body.get("items") or [])[:60]:
        try:
            d_, blk, qi = str(it["id"]).split(":")
            d_, qi = int(d_), int(qi)
        except (KeyError, ValueError):
            continue
        qs, _ctx = mist_source(c, d_, blk)
        if not qs or qi >= len(qs):
            continue
        ok = ans_ok(qs[qi], it.get("a"))
        if ok:
            fixed += 1
            await db.execute("DELETE FROM kurs_mist WHERE user_id=? AND course=? AND day=? AND block=? AND qi=?", uid, key, d_, blk, qi)
        else:
            await db.execute("UPDATE kurs_mist SET hits=hits+1, wrong=?, at=? WHERE user_id=? AND course=? AND day=? AND block=? AND qi=?",
                             str(it.get("a") or "")[:200], now().isoformat(timespec="seconds"), uid, key, d_, blk, qi)
        res.append({"id": it["id"], "ok": ok, "a": qs[qi]["a"], "why": qs[qi].get("why")})
    got = []
    if res:
        await klog(uid, key, "mist", len(res), fixed)
        if fixed:
            await coin(uid, key, "mist", None, fixed * 2, f"📕 {fixed} ta xato tuzatildi", got)
        await coin_after(uid, key, c, None, got)
    return {"ok": True, "res": res, "fixed": fixed, "coins": await coins_out(uid, key, got)}


@api
async def f_kurs_words(request, body):
    uid = request["uid"]
    key = request.query.get("c") or ""
    c = kurs_get(key)
    enr = await kurs_enr(uid, key)
    if not enr:
        raise FamError("Avval kursga yoziling.", 403)
    prog = await kurs_prog(uid, key)
    s = kurs_summary(c, prog, enr)
    upto = s["cur"]                     # faqat o'zi yetib kelgan dars (kalendar bo'yicha oldinga emas) va o'zi ishlagan kunlar
    box = {r["w"]: r["box"] for r in await db.fetch("SELECT w, box FROM kurs_words WHERE user_id=? AND course=?", uid, key)}
    seen, out = set(), []
    for n in sorted(c["days"]):
        if n > upto and not prog.get(n):
            continue
        for b in c["days"][n]["blocks"]:
            if b["kind"] not in ("vocab", "review"):
                continue
            for w in b.get("words") or []:
                k = w["w"].strip().lower()
                if k in seen:
                    continue
                seen.add(k)
                out.append({"w": w["w"], "pos": w.get("pos") or "", "uz": w["uz"], "ex": w.get("ex") or "", "pic": w.get("pic"), "day": n, "box": box.get(w["w"])})
    return {"items": out}


@api
async def f_kurs_log(request, body):
    uid = request["uid"]
    key = str(body.get("c") or "")
    kurs_get(key)
    if not await kurs_enr(uid, key):
        raise FamError("Avval kursga yoziling.", 403)
    kind = str(body.get("kind") or "")
    if kind not in ("game", "mini", "dict", "talk", "shadow", "duel"):
        raise FamError("Noma’lum faoliyat.")
    n_, ok_ = max(0, min(500, int(body.get("n") or 1))), max(0, min(500, int(body.get("ok") or 0)))
    await klog(uid, key, kind, n_, ok_)
    got = []
    t = d_iso(today())
    if kind == "duel":                                   # ⚔️ kunlik so'z dueli: eng yaxshi natija saqlanadi, tangalar o'yin kabi
        ms = max(0, int(body.get("ms") or 0))
        old = json.loads(await kv_get(f"kduel:{uid}:{key}:{t}") or "null")
        if not old or ok_ > old["ok"] or (ok_ == old["ok"] and ms < old["ms"]):
            await kv_set(f"kduel:{uid}:{key}:{t}", json.dumps({"ok": min(ok_, n_), "n": n_, "ms": ms, "tries": (old or {}).get("tries", 0) + 1}))
        elif old:
            old["tries"] = old.get("tries", 0) + 1
            await kv_set(f"kduel:{uid}:{key}:{t}", json.dumps(old))
    if kind in ("game", "duel"):
        ok_ = min(ok_, n_, 60)
        room = GAME_CAP - await coins_today(uid, key, ("game",))
        for amt, note in game_coins(min(n_, 60), ok_, int(body.get("ms") or 0), min(60, int(body.get("combo") or 0))):
            amt = min(amt, room)
            if amt > 0:
                room -= await coin(uid, key, "game", None, amt, note, got)
        if room <= 0 and not got:
            got.append({"amount": 0, "note": f"Bugungi o‘yin tangalari limiti ({GAME_CAP}) to‘ldi — ertaga davom etamiz"})
    elif kind == "mini":
        await coin(uid, key, "mini", f"mini:{t}", 10, "⚡ Mini dars", got)
    elif kind == "dict" and await coins_today(uid, key, ("dict",)) < 15:
        if ok_ >= 70:
            await coin(uid, key, "dict", None, 5 if ok_ >= 90 else 3, f"✍️ Diktant {ok_}%", got)
    elif kind == "shadow" and await coins_today(uid, key, ("shadow",)) < 9:
        await coin(uid, key, "shadow", None, 3, "🗣 Shadowing", got)
    elif kind == "talk":
        await coin(uid, key, "talk", f"talk:{t}", 10, "💬 Inglizcha suhbat", got)
    await coin_after(uid, key, kurs_get(key), None, got)
    return {"ok": True, "coins": await coins_out(uid, key, got)}


async def kurs_check_ai(kind: str, task: str, data, text: str, words: int, part=None, pron=None) -> tuple:
    if kind == "writing":
        crit = '{"TA": 5.5, "CC": 5.5, "LR": 5.5, "GRA": 5.5}'
        extra = (f"This is a WRITING task. Required length: about {words} words; the learner wrote {len(text.split())}. "
                 "TA = Task Achievement (Task 1) or Task Response (Task 2). If it is only a short practice paragraph, judge it as a paragraph and say so in 'next'.")
        prompt = f"TASK:\n{task}\n" + (f"\nCHART DATA (JSON): {json.dumps(data, ensure_ascii=False)}\n" if data else "") + f"\nLEARNER'S ANSWER:\n{text}"
    else:
        crit, extra = speak_crit(pron)
        prompt = f"QUESTIONS (IELTS Speaking{f' Part {part}' if part else ''}):\n{task}\n\nTRANSCRIPT OF THE LEARNER'S ANSWER:\n{text}"
    txt, tok = await claude_call(KURS_CHECK_SYS.format(extra=extra, crit=crit), [{"role": "user", "content": prompt}], 2200)
    fb = _jparse(txt)
    if not fb:
        raise FamError("SI javobini o‘qib bo‘lmadi — qayta urinib ko‘ring.", 502)
    try:
        band = float(fb.get("band"))
    except (TypeError, ValueError):
        band = None
    return fb, band, tok


@api
async def f_kurs_mock(request, body):
    uid = request["uid"]
    key = request.query.get("c") or str(body.get("c") or "")
    c = kurs_get(key)
    enr = await kurs_enr(uid, key)
    if not enr:
        raise FamError("Avval kursga yoziling.", 403)
    n = int(request.query.get("n") or body.get("n") or 0)
    m = kurs_get_mock(c, n)
    s = kurs_summary(c, await kurs_prog(uid, key), enr)
    if not mock_unlocked(s, n):
        raise FamError(f"{m['title']} {7 * n}-kunda (yakshanba) ochiladi.", 403)
    rows = await mock_rows(uid, key, n)
    nowt = now()

    def left(p):
        r = rows.get(p)
        if not r or not r["started"] or r["finished"]:
            return None
        return max(0, MOCK_LIMIT[p] * 60 - int((nowt - datetime.fromisoformat(r["started"])).total_seconds()))

    def state():
        return {p: {"started": bool(rows.get(p) and rows[p]["started"]), "done": bool(rows.get(p) and rows[p]["finished"]),
                    "left": left(p), "score": rows[p]["score"] if rows.get(p) else None, "total": rows[p]["total"] if rows.get(p) else None,
                    "band": rows[p]["band"] if rows.get(p) else None, "limit": MOCK_LIMIT[p]} for p in MOCK_PARTS}
    if request.method == "GET":
        part = request.query.get("part")
        out = {"n": n, "title": m["title"], "parts": state(), "ai": bool(ANTHROPIC_KEY), "gem": bool(GEMINI_KEY and ANTHROPIC_KEY)}
        if part in MOCK_PARTS and rows.get(part):
            r = rows[part]
            out["content"] = mock_public(m, part, bool(r["finished"]))
            out["mine"] = json.loads(r["data"] or "{}")
            out["feedback"] = json.loads(r["feedback"]) if r["feedback"] else None
        res = await mock_results(uid, key, c)
        out["result"] = next((x for x in res if x["n"] == n), None)
        return out
    part = body.get("part")
    if part not in MOCK_PARTS:
        raise FamError("Bo‘lim noto‘g‘ri.")
    act = body.get("action")
    r = rows.get(part)
    at = nowt.isoformat(timespec="seconds")
    if act == "start":
        if not r:
            await db.execute("INSERT INTO kurs_mock(user_id, course, n, part, started) VALUES(?, ?, ?, ?, ?) ON CONFLICT(user_id, course, n, part) DO NOTHING",
                             uid, key, n, part, at)
        return {"ok": True}
    if act == "save":            # oraliq javoblar (internet uzilsa yo'qolmasin)
        if r and not r["finished"]:
            await db.execute("UPDATE kurs_mock SET data=? WHERE user_id=? AND course=? AND n=? AND part=?",
                             json.dumps(body.get("data") or {}, ensure_ascii=False)[:20000], uid, key, n, part)
        return {"ok": True}
    if act != "submit":
        raise FamError("Noma’lum amal.")
    if not r:
        raise FamError("Avval bo‘limni boshlang.")
    if r["finished"]:
        raise FamError("Bu bo‘lim topshirilgan.")
    score = total = band = fb = None
    data = {}
    if part in ("L", "R"):
        given = body.get("answers") or []
        given = given if isinstance(given, list) else []
        qs = mock_qs(m, part)
        oks = [1 if ans_ok(q, given[i] if i < len(given) else None) else 0 for i, q in enumerate(qs)]
        score, total = sum(oks), len(qs)
        band = raw_band(score, total, L_BANDS if part == "L" else R_BANDS)
        data = {"ans": [str(x)[:200] for x in given[:60]], "ok": oks}
        secs = m["listening"] if part == "L" else m["reading"]
        i0 = 0
        for j, sct in enumerate(secs):
            k_ = len(sct["qs"])
            await mist_upsert(uid, key, -n, f"{part}{j + 1}", sct["qs"], oks[i0:i0 + k_], given[i0:i0 + k_])
            i0 += k_
    elif part == "W":
        t1, t2 = str(body.get("t1") or "").strip()[:6000], str(body.get("t2") or "").strip()[:8000]
        data = {"t1": t1, "t2": t2, "w1": len(t1.split()), "w2": len(t2.split())}
        if body.get("ai") and (len(t1.split()) >= 30 or len(t2.split()) >= 30):
            if await kurs_ai_used(uid, "check") + 2 > KURS_AI_DAY + 2:
                raise FamError("Bugungi SI tekshiruvlari tugadi — ertaga «Qayta tekshirish» mumkin.")
            fb, bands = {}, {}
            for k_, txt_ in (("t1", t1), ("t2", t2)):
                if len(txt_.split()) < 30:
                    bands[k_] = 3.0 if txt_ else 0.0
                    continue
                t = m["writing"][k_]
                f_, b_, tok = await kurs_check_ai("writing", t["task"], t.get("data"), txt_, 150 if k_ == "t1" else 250)
                fb[k_], bands[k_] = f_, b_ or 0.0
                await db.execute("INSERT INTO kurs_chat(user_id, course, role, text, at, tokens) VALUES(?, ?, 'check', ?, ?, ?)", uid, key, f"mock{n}:{k_}", at, tok)
            band = ielts_round((bands["t1"] + 2 * bands["t2"]) / 3)       # Task 2 ikki baravar og'ir
            data["bands"] = bands
    else:
        text = str(body.get("text") or "").strip()[:8000]
        data = {"text": text}
        if body.get("ai") and len(text.split()) >= 30:
            sq = m["speaking"]
            task = "Part 1:\n" + "\n".join(sq["p1"]) + "\n\nPart 2:\n" + sq["p2"] + "\n\nPart 3:\n" + "\n".join(sq["p3"])
            fb, band, tok = await kurs_check_ai("speaking", task, None, text, 0, pron=pron_take(uid, body.get("pid")))
            await db.execute("INSERT INTO kurs_chat(user_id, course, role, text, at, tokens) VALUES(?, ?, 'check', ?, ?, ?)", uid, key, f"mock{n}:S", at, tok)
    if band is None and body.get("self_band") is not None:
        try:
            band = max(1.0, min(9.0, ielts_round(float(body["self_band"]))))
            data["self"] = True
        except (TypeError, ValueError):
            pass
    if fb and part in ("W", "S"):
        for f_ in (fb.values() if part == "W" else [fb]):
            await wcard_add(uid, key, f_, f"mock{n}:{part}")
    await db.execute("UPDATE kurs_mock SET data=?, score=?, total=?, band=?, feedback=?, finished=? WHERE user_id=? AND course=? AND n=? AND part=?",
                     json.dumps(data, ensure_ascii=False), score, total, band, json.dumps(fb, ensure_ascii=False) if fb else None, at, uid, key, n, part)
    rows = await mock_rows(uid, key, n)
    alld = all(rows.get(p) and rows[p]["finished"] for p in MOCK_PARTS)
    if alld:   # yakshanba darsidagi «mock» bloki bajarildi
        await db.execute("INSERT INTO kurs_prog(user_id, course, day, block, at) VALUES(?, ?, ?, 'mock', ?) ON CONFLICT(user_id, course, day, block) DO NOTHING",
                         uid, key, 7 * n, at)
    got = []
    await coin_mock(uid, key, n, part, band, alld, got)
    await coin_after(uid, key, c, 7 * n if alld else None, got)
    return {"ok": True, "score": score, "total": total, "band": band, "feedback": fb, "content": mock_public(m, part, True), "mine": data,
            "coins": await coins_out(uid, key, got)}


async def kurs_notify_get(uid) -> dict:
    d = _rjson(await kv_get(f"kursn:{uid}"), None) or {}
    return {"on": bool(d.get("on")), "t": {k: v for k, v in (d.get("t") or {}).items() if k in KURS_NOTIFY_KINDS and re.fullmatch(r"\d\d:\d\d", str(v))},
            "streak": d.get("streak") if re.fullmatch(r"\d\d:\d\d", str(d.get("streak") or "")) else None,
            "mock": d.get("mock") if re.fullmatch(r"\d\d:\d\d", str(d.get("mock") or "")) else None,
            "talk": d.get("talk") if re.fullmatch(r"\d\d:\d\d", str(d.get("talk") or "")) else None}


@api
async def f_kurs_notify(request, body):
    uid = request["uid"]
    if request.method == "GET":
        return {**await kurs_notify_get(uid), "msg": KMSG}
    cur = await kurs_notify_get(uid)
    if "on" in body:
        cur["on"] = bool(body["on"])
    tm = lambda v: v if v and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(v)) else None
    if isinstance(body.get("t"), dict):
        cur["t"] = {k: tm(v) for k, v in body["t"].items() if k in KURS_NOTIFY_KINDS and tm(v)}
    for k in ("streak", "mock", "talk"):
        if k in body:
            cur[k] = tm(body[k])
    await kv_set(f"kursn:{uid}", json.dumps(cur))
    return {"ok": True, **cur}


async def kurs_tick(bot, n: datetime):
    """Kurs eslatmalari: har bo'lim o'z vaqtida (faqat o'sha blok bajarilmagan bo'lsa), ketma-ketlik, yakshanba mock, suhbat kuni."""
    if not _kurs:
        kurs_load()
    hm, iso = n.strftime("%H:%M"), d_iso(n.date())
    win = lambda at: at and at <= hm < _plus(at, 20)
    for uid in ALL_IDS:
        cfg = await kurs_notify_get(uid)
        if not cfg["on"]:
            continue
        for key, c in _kurs.items():
            enr = await kurs_enr(uid, key)
            if not enr:
                continue
            prog = await kurs_prog(uid, key)
            s = kurs_summary(c, prog, enr)
            L = c["days"].get(s["cur"])
            for kind, at in cfg["t"].items():
                k = f"kn:{kind}:{uid}:{iso}"
                if not win(at) or k in _sent or not L:
                    continue
                b = next((x for x in L["blocks"] if x["kind"] == kind and x["id"] not in prog.get(s["cur"], {})), None)
                if not b:
                    continue
                await _mark(k)
                ic, nm = KIND_UZ[kind]
                await _notify(bot, uid, KMSG["block"].format(icon=ic, kind=nm, n=s["cur"], title=esc(b["title"]), min=b.get("min") or 0), app_kb(go="kurs"))
            if win(cfg["streak"]) and f"kn:streak:{uid}:{iso}" not in _sent:
                dates = await kurs_dates(uid, key)
                if iso not in dates:
                    await _mark(f"kn:streak:{uid}:{iso}")
                    st = kurs_streak(dates)
                    await _notify(bot, uid, KMSG["streak"].format(streak=st) if st >= 2 else KMSG["start"], app_kb(go="kurs"))
            if n.weekday() == 6 and win(cfg["mock"]) and f"kn:mock:{uid}:{iso}" not in _sent:
                mn = max(1, (s["cal"]) // 7)
                if mn in c["mocks"] and mock_unlocked(s, mn):
                    rows = await mock_rows(uid, key, mn)
                    if not all(rows.get(p) and rows[p]["finished"] for p in MOCK_PARTS):
                        await _mark(f"kn:mock:{uid}:{iso}")
                        await _notify(bot, uid, KMSG["mock"].format(n=mn), app_kb(go="kurs"))
            if n.weekday() in (2, 5) and win(cfg["talk"]) and f"kn:talk:{uid}:{iso}" not in _sent:
                t = talk_topic(c, enr)
                if t:
                    await _mark(f"kn:talk:{uid}:{iso}")
                    await _notify(bot, uid, KMSG["talk"].format(topic=esc(t.get("title_uz") or t["title"])), app_kb(go="kurs"))


# ---------------------------- 🪙 Kurs tangalari: aniqlik, tezlik va natija uchun mukofot ----------------------------
STREAK_COINS = {3: 10, 7: 30, 14: 60, 30: 150, 60: 300, 100: 500}
GAME_CAP, SRS_CAP = 60, 20          # kuniga: so'z o'yinlari va takrorlashdan ko'pi bilan
SHOP = {"freeze": {"title": "🧊 Ketma-ketlik muzlatgichi", "price": 150, "note": "Kecha o‘tkazib yuborilgan kunni saqlaydi — ketma-ketlik uzilmaydi"},
        "ask": {"title": "🤖 +5 ta ustozga savol", "price": 60, "note": "Bugun uchun «Ustozga savol» chegarasiga qo‘shiladi"}}


async def coin(uid, key, kind, ref, amount, note, got: list):
    """Tanga beradi (ref takrorlansa — bermaydi). got — shu so'rovdagi mukofotlar ro'yxati."""
    amount = int(amount)
    g = coin_group(kind)
    if g and amount > 0:                              # ⚙️ Menejer sozlagan ko'paytiruvchi (0 — bu bo'limdan tanga berilmaydi)
        amount = int(round(amount * (await coin_mults()).get(g, 1)))
    if not amount:
        return 0
    if ref and await db.fetchrow("SELECT 1 AS x FROM kurs_coins WHERE user_id=? AND ref=?", uid, ref):
        return 0
    await db.execute("INSERT INTO kurs_coins(user_id, course, at, d, kind, ref, amount, note) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                     uid, key, now().isoformat(timespec="seconds"), d_iso(today()), kind, ref, amount, note)
    got.append({"amount": amount, "note": note})
    return amount


async def coins_today(uid, key, kinds) -> int:
    marks = ",".join("?" * len(kinds))
    r = await db.fetchrow(f"SELECT SUM(amount) AS s FROM kurs_coins WHERE user_id=? AND d=? AND kind IN ({marks}) AND amount>0", uid, d_iso(today()), *kinds)
    return int((r or {}).get("s") or 0)


async def coin_balance(uid, key) -> int:
    r = await db.fetchrow("SELECT SUM(amount) AS s FROM kurs_coins WHERE user_id=?", uid)
    return int((r or {}).get("s") or 0)


async def coins_out(uid, key, got: list) -> dict:
    return {"got": sum(x["amount"] for x in got), "items": got, "balance": await coin_balance(uid, key)}


async def coin_after(uid, key, c, n, got):
    """Har amaldan keyin: kun to'liq bajarildimi, ketma-ketlik bosqichi."""
    if n:
        L = c["days"].get(n)
        if L:
            done = {r["block"] for r in await db.fetch("SELECT block FROM kurs_prog WHERE user_id=? AND course=? AND day=?", uid, key, n)}
            if all(b["id"] in done for b in L["blocks"]):
                await coin(uid, key, "day", f"day:{n}", 15, f"🎉 {n}-kun to‘liq bajarildi", got)
    st = kurs_streak(await kurs_dates(uid, key))
    if st in STREAK_COINS:
        await coin(uid, key, "streak", f"st:{st}:{d_iso(today())}", STREAK_COINS[st], f"🔥 {st} kunlik ketma-ketlik", got)


async def coin_quiz(uid, key, n, b, sc, tot, sec, got):
    if not tot:
        return
    acc = sc / tot
    first = not await db.fetchrow("SELECT 1 AS x FROM kurs_coins WHERE user_id=? AND ref=?", uid, f"q:{n}:{b['id']}")
    if first:
        await coin(uid, key, "quiz", f"q:{n}:{b['id']}", sc * 2, f"✅ {sc} ta to‘g‘ri javob", got)
        if sc == tot:
            await coin(uid, key, "quiz", f"qp1:{n}:{b['id']}", 5, "💯 Xatosiz", got)
        elif acc >= 0.8:
            await coin(uid, key, "quiz", f"qa:{n}:{b['id']}", 3, "🎯 80%+ aniqlik", got)
        lim = int(b.get("min") or 15) * 60
        if sec and acc >= 0.7 and 20 <= sec <= lim * 0.75:
            await coin(uid, key, "quiz", f"qs:{n}:{b['id']}", 3, f"⚡ Tezkor ({sec // 60} daq {sec % 60} s)", got)
    elif sc == tot:
        await coin(uid, key, "quiz", f"qp:{n}:{b['id']}", 2, "💯 Qayta yechib, xatosiz", got)


async def prev_best(uid, key, prefix) -> float:
    rows = await db.fetch("SELECT band, block FROM kurs_prog WHERE user_id=? AND course=? AND band IS NOT NULL", uid, key)
    return max([float(r["band"]) for r in rows if str(r["block"]).startswith(prefix)] or [0.0])


async def coin_band(uid, key, kind, ref, band, label, best, got):
    if band is None:
        return
    await coin(uid, key, kind, ref, round(band * 2), f"🤖 {label}: band {band:.1f}", got)
    if band >= 5.5 and best and band > best:
        await coin(uid, key, "record", f"rec:{label}:{band}", 10, f"🏆 Yangi rekord — {label} {band:.1f}", got)


async def coin_mock(uid, key, n, part, band, rows_done, got):
    if band is not None:
        await coin(uid, key, "mock", f"m:{n}:{part}", round(band * 3), f"📋 Mock {n} · {MP_UZ[part]}: band {band:.1f}", got)
    if rows_done:
        await coin(uid, key, "mock", f"mall:{n}", 30, f"📋 Mock {n} to‘liq topshirildi", got)


MP_UZ = {"L": "Listening", "R": "Reading", "W": "Writing", "S": "Speaking"}


def game_coins(total, ok, ms, combo) -> list:
    out = [(ok, f"🎮 {ok} ta to‘g‘ri")]
    if total >= 8 and ok == total:
        out.append((5, "💯 Xatosiz o‘yin"))
    if total >= 6 and ms and ms < 3500 and ok / total >= 0.8:
        out.append((3, f"⚡ Tezkor: o‘rtacha {ms / 1000:.1f} s"))
    if combo >= 5:
        out.append((combo // 5 * 2, f"🔗 {combo} tasi ketma-ket to‘g‘ri"))
    return out


@api
async def f_kurs_coins(request, body):
    uid = request["uid"]
    key = request.query.get("c") or str(body.get("c") or "")
    enrolled = bool(key) and key in _kurs and bool(await kurs_enr(uid, key))
    if not enrolled:
        key = await coin_any_key(uid)
        enrolled = bool(key)
    rw = _rjson(await kv_get(f"kursr:{uid}"), None) or []
    if request.method == "GET":
        hist = await db.fetch("SELECT at, kind, amount, note FROM kurs_coins WHERE user_id=? ORDER BY id DESC LIMIT 60", uid)
        wk = week_bounds(today())
        r = await db.fetchrow("SELECT SUM(amount) AS s FROM kurs_coins WHERE user_id=? AND d>=? AND d<=? AND amount>0", uid, d_iso(wk[0]), d_iso(wk[1]))
        y = today() - timedelta(days=1)
        dates = await kurs_dates(uid, key) if enrolled else set()
        can_freeze = d_iso(y) not in dates and d_iso(y - timedelta(days=1)) in dates
        return {"balance": await coin_balance(uid, key), "today": await coins_today(uid, key, ("quiz", "day", "streak", "mock", "game", "srs", "mist", "write", "mini", "dict", "talk", "record", "tutor", "shadow", "bquiz", "read")),
                "week": int((r or {}).get("s") or 0), "hist": hist, "shop": SHOP, "can_freeze": can_freeze, "rewards": rw, "rewards_all": _rjson(await kv_get("kursr:all"), None) or [],
                "can_set": can_manage(uid), "rw_members": [{"id": m, "name": member_name(m), "me": m == uid, "rewards": _rjson(await kv_get(f"kursr:{m}"), None) or []}
                                                           for m in ALL_IDS if m in FAMILY_IDS or m == uid]
                              + [{"id": 0, "name": "👪 Umumiy", "me": False, "rewards": _rjson(await kv_get("kursr:all"), None) or []}] if can_manage(uid) else [],
                **(await coin_extra_get(uid)),
                "rules": ["✅ Kundalik vazifa — 2 🪙 (kuniga 30 gacha) · 🕌 har namoz — 1, 5 mahal + Vitr to‘liq — +5",
                          "📖 Qur’on, kitob, qazo me’yori — 5 · 🔁 odat: kunlik — 3, haftalik — 5 · 🎉 kunning hamma vazifasi — +10",
                          "✅ Test: har to‘g‘ri javob — 2 🪙 (birinchi urinishda)", "💯 Xatosiz — +5 · 🎯 80%+ — +3 · ⚡ tez va aniq — +3",
                          "✍️ Writing/Speaking: topshirish +5, SI ballining 2 baravari", "📋 Mock: har bo‘lim ballining 3 baravari, to‘liq mock +30",
                          "🎉 Kun to‘liq bajarilsa +15 · 🔥 ketma-ketlik: 3 kun +10, 7 kun +30, 14 kun +60, 30 kun +150",
                          "🎮 So‘z o‘yinlari: har to‘g‘ri — 1, xatosiz +5, tezkor +3, ketma-ket 5 ta +2 (kuniga ko‘pi bilan 60)",
                          "📕 Tuzatilgan xato — 2 · ⚡ mini dars — 10 · 🔁 takrorlash — 1 (kuniga 20 gacha) · 💬 suhbat — 10",
                          "🧠 Kitob testlari: har to‘g‘ri javob — 1, 18+ — +5, xatosiz — +10, natijani yaxshilasangiz — yangi to‘g‘ri javoblar uchun (kuniga 80 gacha)",
                          "📖 Bugungi mutolaa: 15+ daqiqa — 5, 30+ daqiqa — +5, kunlik me’yor — 10, kitobni tugatish — 20",
                          "🧑‍🏫 Ustoz mini mashqi: har to‘g‘ri band — 2, hammasi to‘g‘ri +3 (kuniga 30 gacha)"]}
    got = []
    bal = await coin_balance(uid, key)
    ex = await coin_extra_post(request, uid, body, bal)
    if ex is not None:
        return {**ex, "balance": await coin_balance(uid, key)}
    if body.get("buy") in SHOP:
        if not enrolled:
            raise FamError("Bu xaridlar kurs uchun — avval «Kurs» bo‘limida kursga yoziling.")
        it = SHOP[body["buy"]]
        if bal < it["price"]:
            raise FamError(f"Tanga yetmaydi: kerak {it['price']}, sizda {bal}.")
        if body["buy"] == "freeze":
            y = today() - timedelta(days=1)
            dates = await kurs_dates(uid, key)
            if d_iso(y) in dates or d_iso(y - timedelta(days=1)) not in dates:
                raise FamError("Muzlatgich faqat kecha o‘tkazib yuborilgan va undan oldin ketma-ketlik bo‘lgan kunda ishlaydi.")
            await db.execute("INSERT INTO kurs_log(user_id, course, d, kind, n, ok) VALUES(?, ?, ?, 'freeze', 1, 0) ON CONFLICT(user_id, course, d, kind) DO NOTHING", uid, key, d_iso(y))
        else:
            await klog(uid, key, "askplus", 5, 0)
        await db.execute("INSERT INTO kurs_coins(user_id, course, at, d, kind, ref, amount, note) VALUES(?, ?, ?, ?, 'shop', NULL, ?, ?)",
                         uid, key, now().isoformat(timespec="seconds"), d_iso(today()), -it["price"], it["title"])
        return {"ok": True, "balance": await coin_balance(uid, key)}
    mgr = can_manage(uid)
    if body.get("reward_add") or "reward_del" in body or body.get("reward_price"):   # 🎁 a'zo sovg'a taklif qiladi, narxini faqat Menejer qo'yadi
        tgt = int(body["for"]) if mgr and body.get("for") is not None else uid      # 0 — 👪 umumiy sovg'alar (kim birinchi olsa)
        if tgt and tgt not in ALL_IDS:
            raise FamError("Bunday a’zo yo‘q.")
        rw = _rjson(await kv_get(_rw_key(tgt)), None) or []
    if body.get("reward_add"):
        x = body["reward_add"]
        t_ = str(x.get("title") or "").strip()[:60]
        if not t_:
            raise FamError("Sovg‘a nomini yozing.")
        if not mgr:                                             # a'zo: narxsiz taklif — Menejer narx qo'ygach «Olish» ochiladi
            if sum(1 for r in rw if r.get("pend")) >= 5:
                raise FamError("Narx kutayotgan 5 ta taklif bor — Menejer narx qo‘yishini kuting.")
            rw = (rw + [{"title": t_, "price": 0, "pend": True}])[-20:]
            await kv_set(_rw_key(tgt), json.dumps(rw, ensure_ascii=False))
            bot = request.app.get("fam_bot")
            if bot and (await notify_cfg()).get("rwreq"):
                for m in (MANAGER_IDS or FAMILY_IDS):
                    if m != uid:
                        await _notify(bot, m, f"💡 <b>{esc(member_name(uid))}</b> yangi sovg‘a taklif qildi: «{esc(t_)}».\nNarxini qo‘ying: 🪙 Tangalar → ⚙️ Menejer.", app_kb())
            return {"ok": True, "rewards": rw}
        try:
            p_ = max(10, min(100000, int(x.get("price") or 0)))
        except (TypeError, ValueError):
            p_ = 0
        if not p_:
            raise FamError("Sovg‘a nomi va narxini yozing.")
        rw = (rw + [{"title": t_, "price": p_}])[-20:]
        await kv_set(_rw_key(tgt), json.dumps(rw, ensure_ascii=False))
        await _rw_announce(request, uid, tgt, t_, p_)
        return {"ok": True, "rewards": rw}
    if body.get("reward_price"):                                # ⚙️ Menejer taklifga narx qo'yadi
        if not mgr:
            raise FamError("Sovg‘a narxini faqat Menejer belgilaydi.", 403)
        x = body["reward_price"]
        i = int(x.get("i", -1))
        if not 0 <= i < len(rw):
            raise FamError("Sovg‘a topilmadi.")
        try:
            p_ = max(10, min(100000, int(x.get("price") or 0)))
        except (TypeError, ValueError):
            p_ = 0
        if not int(x.get("price") or 0):
            raise FamError("Narxni yozing (kamida 10 🪙).")
        was_pend = rw[i].get("pend")
        to = int(x["to"]) if x.get("to") is not None else tgt         # Menejer sovg'a kimga atalganini tanlaydi: a'zo yoki 0 — umumiy
        if to and to not in ALL_IDS:
            raise FamError("Bunday a’zo yo‘q.")
        it = {"title": rw[i]["title"], "price": p_}
        if to == tgt:
            rw[i] = it
        else:
            rw.pop(i)
            dst = _rjson(await kv_get(_rw_key(to)), None) or []
            await kv_set(_rw_key(to), json.dumps((dst + [it])[-20:], ensure_ascii=False))
        await kv_set(_rw_key(tgt), json.dumps(rw, ensure_ascii=False))
        bot = request.app.get("fam_bot")
        if bot and was_pend and tgt and tgt != uid and (await notify_cfg()).get("rwreq"):
            whom = "" if to == tgt else (" va uni 👪 umumiy sovg‘alarga qo‘ydi — kim birinchi olsa, o‘shaniki" if not to else f" va uni <b>{esc(member_name(to))}</b>ga atadi")
            await _notify(bot, tgt, f"🎁 Menejer «{esc(it['title'])}» taklifingizga narx qo‘ydi: <b>{p_} 🪙</b>{whom}.", app_kb())
        if to != tgt:
            await _rw_announce(request, uid, to, it["title"], p_, skip=tgt if was_pend else None)
        return {"ok": True, "rewards": rw}
    if "reward_del" in body:
        i = int(body["reward_del"])
        if 0 <= i < len(rw):
            if not mgr and not rw[i].get("pend"):
                raise FamError("Narxi qo‘yilgan sovg‘ani faqat Menejer o‘chiradi.", 403)
            rw.pop(i)
            await kv_set(_rw_key(tgt), json.dumps(rw, ensure_ascii=False))
        return {"ok": True, "rewards": rw}
    if "redeem_all" in body:                                    # 👪 umumiy sovg'a — kim birinchi olsa, o'shaniki
        async with _RW_LOCK:
            ra = _rjson(await kv_get("kursr:all"), None) or []
            i = int(body["redeem_all"])
            t0 = str(body.get("title") or "")
            if not 0 <= i < len(ra) or (t0 and ra[i]["title"] != t0):
                raise FamError("Kechikdingiz — bu sovg‘ani boshqa a’zo olib bo‘ldi.")
            it = ra[i]
            if bal < it["price"]:
                raise FamError(f"Tanga yetmaydi: kerak {it['price']}, sizda {bal}.")
            ra.pop(i)
            await kv_set("kursr:all", json.dumps(ra, ensure_ascii=False))
        await db.execute("INSERT INTO kurs_coins(user_id, course, at, d, kind, ref, amount, note) VALUES(?, ?, ?, ?, 'reward', NULL, ?, ?)",
                         uid, key, now().isoformat(timespec="seconds"), d_iso(today()), -it["price"], f"👪 {it['title']} (Menejer tasdig‘ini kutmoqda)")
        reqs = _rjson(await kv_get("rwreq"), None) or []
        rq = {"id": f"{uid}-{int(time.time() * 1000)}", "uid": uid, "name": member_name(uid), "title": it["title"], "price": it["price"],
              "at": now().isoformat(timespec="minutes"), "st": "wait", "common": True}
        await kv_set("rwreq", json.dumps((reqs + [rq])[-100:], ensure_ascii=False))
        bot = request.app.get("fam_bot")
        if bot and (await notify_cfg()).get("rwreq"):
            for m in (MANAGER_IDS or FAMILY_IDS):
                if m != uid:
                    await _notify(bot, m, f"👪 <b>{esc(member_name(uid))}</b> umumiy «{esc(it['title'])}» sovg‘asini birinchi bo‘lib oldi ({it['price']} 🪙).\nIlovada: 🪙 Tangalar → «Berildi» yoki «Rad etish».", app_kb())
        return {"ok": True, "req": rq, "balance": await coin_balance(uid, key)}
    if "redeem" in body:
        i = int(body["redeem"])
        if not 0 <= i < len(rw):
            raise FamError("Sovg‘a topilmadi.")
        if rw[i].get("pend") or not rw[i].get("price"):
            raise FamError("Bu sovg‘aga hali Menejer narx qo‘ymagan.")
        if bal < rw[i]["price"]:
            raise FamError(f"Tanga yetmaydi: kerak {rw[i]['price']}, sizda {bal}.")
        await db.execute("INSERT INTO kurs_coins(user_id, course, at, d, kind, ref, amount, note) VALUES(?, ?, ?, ?, 'reward', NULL, ?, ?)",
                         uid, key, now().isoformat(timespec="seconds"), d_iso(today()), -rw[i]["price"], f"🎁 {rw[i]['title']} (Menejer tasdig‘ini kutmoqda)")
        reqs = _rjson(await kv_get("rwreq"), None) or []      # ✅ sovg'ani Menejer «Berildi» deb tasdiqlaydi; rad etsa — tanga qaytadi
        rq = {"id": f"{uid}-{int(time.time() * 1000)}", "uid": uid, "name": member_name(uid), "title": rw[i]["title"], "price": rw[i]["price"],
              "at": now().isoformat(timespec="minutes"), "st": "wait"}
        await kv_set("rwreq", json.dumps((reqs + [rq])[-100:], ensure_ascii=False))
        bot = request.app.get("fam_bot")
        if bot and (await notify_cfg()).get("rwreq"):
            for m in (MANAGER_IDS or FAMILY_IDS):
                if m != uid:
                    await _notify(bot, m, f"🎁 <b>{esc(member_name(uid))}</b> «{esc(rw[i]['title'])}» sovg‘asini so‘radi ({rw[i]['price']} 🪙).\nIlovada: 🪙 Tangalar → «Berildi» yoki «Rad etish».", app_kb())
        return {"ok": True, "req": rq, "balance": await coin_balance(uid, key)}
    raise FamError("Noma’lum amal.")


_RW_LOCK = asyncio.Lock()


def _rw_key(tgt):
    return f"kursr:{tgt}" if tgt else "kursr:all"


async def _rw_announce(request, uid, to, title, price, skip=None):
    """Menejer sovg'a qo'shganda / atab qo'yganda — egasiga (umumiy bo'lsa hammaga) xabar."""
    bot = request.app.get("fam_bot")
    if not bot or not (await notify_cfg()).get("rwreq"):
        return
    if to:
        if to != uid and to != skip:
            await _notify(bot, to, f"🎁 Sizga yangi sovg‘a atandi: «{esc(title)}» — <b>{price} 🪙</b>.\nTanga yig‘ilsa — 🪙 Tangalar → «Olish».", app_kb())
        return
    for m in FAMILY_IDS:
        if m != uid and m != skip:
            await _notify(bot, m, f"👪 Yangi umumiy sovg‘a: «{esc(title)}» — <b>{price} 🪙</b>.\nKim birinchi olsa, o‘shaniki! 🪙 Tangalar → «Olish».", app_kb())


# ---------------------------- 🪙 Tangalar 2: xazina, sovg'a qilish, sovg'a so'rovi, kunlik sandiq, statistika, sozlash ----------------------------
COIN_GROUPS = {"kurs": ("quiz", "day", "streak", "mock", "srs", "mist", "write", "mini", "dict", "talk", "record", "tutor", "shadow", "video", "wcard"),
               "game": ("game", "duelwin"), "kitob": ("bquiz", "read"), "lugat": ("lugat",),
               "vazifa": ("task", "dayfull"), "ruhiyat": ("prayer", "norm", "habit")}
COIN_GROUP_T = {"kurs": "🎓 Kurs darslari", "game": "🎮 O‘yin va duel", "kitob": "📚 Kitob va testlar", "lugat": "📖 Qo‘shimcha darsliklar",
                "vazifa": "✅ Kundalik vazifalar", "ruhiyat": "🕌 Namoz, Qur’on, odatlar"}
COIN_MULTS = (0, 0.5, 1, 1.5, 2, 3)
EARN_KINDS = tuple(k for g in COIN_GROUPS.values() for k in g)
GIFT_DAY_CAP = 200                                  # kuniga ko'pi bilan shuncha tanga sovg'a qilish mumkin
CHEST_NEED = 30                                     # sandiq ochilishi uchun bugun topilgan tanga
_cmult = {"v": None, "t": 0}


# ---------------------------- 🪙 Hamma vazifalar uchun tanga: kundalik vazifa, namoz, me'yorlar, odatlar ----------------------------
DAY_COIN = {"task": 2, "task_cap": 30, "prayer": 1, "prayer_all": 5, "norm": 5, "habit_day": 3, "habit_week": 5, "full": 10}
DAY_COIN_PATHS = ("/fapi/done", "/fapi/prayer", "/fapi/spirit/log", "/fapi/fixed/log", "/fapi/qazo/done", "/fapi/qazo/mark", "/fapi/fast", "/fapi/hifz")


async def award_daily(uid, d, got: list):
    """Shu kun holatiga qarab tanga beradi (har band — bir marta; ref takrorlanmaydi). Faqat bugun va kecha uchun."""
    if uid not in FAMILY_IDS or d > today() or d < today() - timedelta(days=1):
        return
    ds = d_iso(d)
    # ✅ kundalik vazifalar (o'ziniki va umumiy; kuniga chegara bilan)
    dm = await done_map(d, d)
    mine = [x for x in tasks_on(d, all_=True, viewer=uid) if (x["owner_id"] in (None, uid)) and not task_excused(x, d)]
    all_done = True
    for x in mine:
        out = task_out(x, dm, d)
        if not out.get("done"):
            all_done = False
            continue
        if await coins_today(uid, "", ("task",)) < DAY_COIN["task_cap"]:
            await coin(uid, "", "task", f"task:{x['id']}:{ds}", DAY_COIN["task"], f"✅ {x['title'][:40]}", got)
    # 🕌 o'zgarmas vazifalar: namoz, Qur'on/kitob/qazo me'yori, odatlar (uzrli kunda talab yo'q — tanga ham yo'q)
    for it in await fixed_state(uid, d):
        if it.get("excused") or not it.get("need"):
            continue
        if it["key"] == "prayers":
            for s in it.get("slots") or []:
                if s.get("ok"):
                    await coin(uid, "", "prayer", f"pr:{s['key']}:{ds}", DAY_COIN["prayer"], f"🕌 {s['name']} namozi", got)
            if it.get("done"):
                await coin(uid, "", "prayer", f"prall:{ds}", DAY_COIN["prayer_all"], "🕌 5 mahal namoz va Vitr — to‘liq", got)
            else:
                all_done = False
        elif it["key"].startswith("h:"):
            if it.get("done"):
                wk = it.get("period") == "week"
                await coin(uid, "", "habit", f"{it['key']}:{ds if not wk else week_key(d)}", DAY_COIN["habit_week" if wk else "habit_day"], f"{it['icon']} {it['title']}", got)
            elif it.get("period") == "day":
                all_done = False
        else:
            if it.get("done"):
                await coin(uid, "", "norm", f"norm:{it['key']}:{ds}", DAY_COIN["norm"], f"{it['icon']} {it['title']} — me’yor bajarildi", got)
            else:
                all_done = False
    if all_done and (mine or True):
        await coin(uid, "", "dayfull", f"dayfull:{ds}", DAY_COIN["full"], "🎉 Kunning hamma vazifasi bajarildi", got)


def coin_group(kind):
    return next((g for g, ks in COIN_GROUPS.items() if kind in ks), None)


async def coin_mults() -> dict:
    if _cmult["v"] is None or time.monotonic() - _cmult["t"] > 30:
        _cmult["v"] = {g: 1 for g in COIN_GROUPS} | {k: float(v) for k, v in (_rjson(await kv_get("coinmult"), None) or {}).items() if k in COIN_GROUPS}
        _cmult["t"] = time.monotonic()
    return _cmult["v"]


async def coin_add(uid, kind, ref, amount, note, key="coin"):
    await db.execute("INSERT INTO kurs_coins(user_id, course, at, d, kind, ref, amount, note) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                     uid, key, now().isoformat(timespec="seconds"), d_iso(today()), kind, ref, int(amount), note)


async def coin_earned_on(uid, d) -> int:
    marks = ",".join("?" * len(EARN_KINDS))
    r = await db.fetchrow(f"SELECT SUM(amount) AS s FROM kurs_coins WHERE user_id=? AND d=? AND amount>0 AND kind IN ({marks})", uid, d_iso(d), *EARN_KINDS)
    return int((r or {}).get("s") or 0)


async def treas_get() -> dict:
    return _rjson(await kv_get("ftreas"), None) or {"goal": None, "contrib": {}, "done": []}


async def chest_state(uid) -> dict:
    t = today()
    opened = _rjson(await kv_get(f"chest:{uid}:{d_iso(t)}"), None)
    st = 0
    d = t - timedelta(days=1)
    while st < 60 and await kv_get(f"chest:{uid}:{d_iso(d)}"):
        st += 1
        d -= timedelta(days=1)
    earned = await coin_earned_on(uid, t)
    return {"need": CHEST_NEED, "earned": earned, "opened": opened, "streak": st + (1 if opened else 0), "gold_next": (st + 1) % 7 == 0}


async def coin_stats(uid) -> dict:
    """8 hafta × a'zolar (faqat topilgan tangalar) va shu hafta manbalar bo'yicha."""
    a, _ = week_bounds(today())
    start = a - timedelta(weeks=7)
    who = [m for m in ALL_IDS if m in FAMILY_IDS] or [uid]
    if uid not in who:
        who.append(uid)
    marks = ",".join("?" * len(EARN_KINDS))
    weeks = [d_iso(start + timedelta(weeks=i)) for i in range(8)]
    series = []
    for m in who:
        vals = [0] * 8
        for r in await db.fetch(f"SELECT d, amount FROM kurs_coins WHERE user_id=? AND d>=? AND amount>0 AND kind IN ({marks})", m, d_iso(start), *EARN_KINDS):
            i = (d_parse(r["d"]) - start).days // 7
            if 0 <= i < 8:
                vals[i] += r["amount"]
        series.append({"id": m, "name": member_name(m), "me": m == uid, "vals": vals})
    src = {g: 0 for g in COIN_GROUPS}
    for r in await db.fetch(f"SELECT kind, amount FROM kurs_coins WHERE user_id=? AND d>=? AND amount>0", uid, d_iso(a)):
        g = coin_group(r["kind"]) or ("other" if r["kind"] not in ("gift_in",) else "gift")
        src[g] = src.get(g, 0) + r["amount"]
    return {"weeks": weeks, "series": series, "src": [{"g": g, "t": COIN_GROUP_T.get(g, {"other": "🧰 Sandiq va bonuslar", "gift": "🎁 Sovg‘a olingan"}.get(g, g)), "v": v} for g, v in src.items() if v]}


async def coin_extra_get(uid) -> dict:
    t = await treas_get()
    reqs = _rjson(await kv_get("rwreq"), None) or []
    mine = [x for x in reqs if x["uid"] == uid][-10:]
    sent = sum(-r["amount"] for r in await db.fetch("SELECT amount FROM kurs_coins WHERE user_id=? AND d=? AND kind='gift_out'", uid, d_iso(today())))
    return {"treas": {"goal": t.get("goal"), "total": sum(t.get("contrib", {}).values()),
                      "contrib": [{"id": int(k), "name": member_name(int(k)), "v": v} for k, v in sorted(t.get("contrib", {}).items(), key=lambda kv: -kv[1])],
                      "done": (t.get("done") or [])[-5:]},
            "reqs": mine, "reqs_all": [x for x in reqs if x["st"] == "wait"] if can_manage(uid) else [],
            "gift_to": [{"id": m, "name": member_name(m)} for m in ALL_IDS if m != uid and m in FAMILY_IDS],
            "gift_left": max(0, GIFT_DAY_CAP - sent), "chest": await chest_state(uid), "stats": await coin_stats(uid),
            "mult": await coin_mults() if can_manage(uid) else None, "groups": COIN_GROUP_T, "mult_opts": COIN_MULTS}


async def coin_extra_post(request, uid, body, bal):
    """Yangi amallar. Bajarilsa — javob dict, aks holda None."""
    bot = request.app.get("fam_bot")
    if body.get("gift"):
        x = body["gift"]
        to = int(x.get("to") or 0)
        amt = _pint(x.get("amount"), "Tanga", 1, 100000)
        note = str(x.get("note") or "").strip()[:80]
        if to == uid or to not in FAMILY_IDS:
            raise FamError("Tangani faqat oila a’zosiga sovg‘a qilish mumkin.")
        left = (await coin_extra_get(uid))["gift_left"]
        if amt > left:
            raise FamError(f"Bugun yana {left} 🪙 gacha sovg‘a qilish mumkin.")
        if amt > bal:
            raise FamError(f"Tanga yetmaydi: sizda {bal}.")
        ref = f"gift:{uid}:{to}:{now().isoformat(timespec='microseconds')}"
        await coin_add(uid, "gift_out", ref + ":o", -amt, f"🎁 {member_name(to)}ga sovg‘a" + (f": {note}" if note else ""))
        await coin_add(to, "gift_in", ref + ":i", amt, f"🎁 {member_name(uid)}dan sovg‘a" + (f": {note}" if note else ""))
        if bot and (await notify_cfg()).get("cgift"):
            await _notify(bot, to, f"🪙 <b>{esc(member_name(uid))}</b> sizga <b>{amt} tanga</b> sovg‘a qildi" + (f": «{esc(note)}»" if note else "!"), app_kb())
        return {"ok": True}
    if body.get("treas_add"):
        amt = _pint(body["treas_add"], "Tanga", 1, 100000)
        t = await treas_get()
        if not t.get("goal"):
            raise FamError("Hozir umumiy maqsad yo‘q — Menejer belgilaydi.")
        if amt > bal:
            raise FamError(f"Tanga yetmaydi: sizda {bal}.")
        await coin_add(uid, "treasury", None, -amt, f"🏦 Oila xazinasi: {t['goal']['title']}")
        t["contrib"][str(uid)] = t["contrib"].get(str(uid), 0) + amt
        await kv_set("ftreas", json.dumps(t, ensure_ascii=False))
        return {"ok": True}
    if body.get("treas_set") or body.get("treas_done") or body.get("treas_cancel"):
        if not can_manage(uid):
            raise FamError("Umumiy maqsadni faqat Menejer belgilaydi.", 403)
        t = await treas_get()
        if body.get("treas_set"):
            x = body["treas_set"]
            title = str(x.get("title") or "").strip()[:60]
            price = _pint(x.get("price"), "Narx", 50, 1000000)
            if not title:
                raise FamError("Maqsad nomini yozing.")
            if t.get("goal") and t.get("contrib"):
                t["goal"] = {"title": title, "price": price, "at": t["goal"].get("at")}          # yig'ilgan tangalar saqlanadi
            else:
                t = {"goal": {"title": title, "price": price, "at": d_iso(today())}, "contrib": {}, "done": t.get("done", [])}
        elif body.get("treas_done"):
            if not t.get("goal"):
                raise FamError("Maqsad yo‘q.")
            tot = sum(t["contrib"].values())
            if tot < t["goal"]["price"]:
                raise FamError(f"Hali {t['goal']['price'] - tot} 🪙 yetmaydi.")
            t["done"] = (t.get("done", []) + [{"title": t["goal"]["title"], "price": t["goal"]["price"], "at": d_iso(today()),
                                               "who": {member_name(int(k)): v for k, v in t["contrib"].items()}}])[-20:]
            t["goal"], t["contrib"] = None, {}
        else:
            for k, v in (t.get("contrib") or {}).items():               # bekor qilinsa — har kimning hissasi qaytadi
                await coin_add(int(k), "treasury", None, v, "🏦 Xazina bekor qilindi — hissa qaytdi")
            t["goal"], t["contrib"] = None, {}
        await kv_set("ftreas", json.dumps(t, ensure_ascii=False))
        return {"ok": True}
    if body.get("req_give") or body.get("req_reject"):
        if not can_manage(uid):
            raise FamError("Sovg‘a so‘rovini faqat Menejer tasdiqlaydi.", 403)
        rid = str(body.get("req_give") or body.get("req_reject"))
        reqs = _rjson(await kv_get("rwreq"), None) or []
        r = next((x for x in reqs if x["id"] == rid and x["st"] == "wait"), None)
        if not r:
            raise FamError("So‘rov topilmadi yoki allaqachon ko‘rib chiqilgan.")
        if body.get("req_give"):
            r["st"], r["by"], r["at2"] = "given", uid, d_iso(today())
        else:
            r["st"], r["by"], r["at2"] = "rejected", uid, d_iso(today())
            await coin_add(r["uid"], "reward", None, r["price"], f"↩️ Qaytarildi: {r['title']}")
            if r.get("common"):                                     # rad etilgan umumiy sovg'a yana hammaga ochiladi
                ra = _rjson(await kv_get("kursr:all"), None) or []
                await kv_set("kursr:all", json.dumps((ra + [{"title": r["title"], "price": r["price"]}])[-20:], ensure_ascii=False))
        await kv_set("rwreq", json.dumps(reqs[-100:], ensure_ascii=False))
        return {"ok": True}
    if body.get("chest_open"):
        c = await chest_state(uid)
        if c["opened"]:
            raise FamError("Bugungi sandiq ochilgan — ertaga yana!")
        if c["earned"] < CHEST_NEED:
            raise FamError(f"Sandiq bugun {CHEST_NEED} 🪙 topganda ochiladi — hozir {c['earned']}.")
        import random
        gold = c["gold_next"]
        amt = random.randint(50, 100) if gold else random.choice([5, 5, 8, 8, 10, 10, 12, 15, 15, 20, 25])
        await kv_set(f"chest:{uid}:{d_iso(today())}", json.dumps({"amt": amt, "gold": gold}))
        got = []
        await coin(uid, "coin", "chest", f"chest:{d_iso(today())}", amt, "🏆 Oltin sandiq!" if gold else "🧰 Kunlik sandiq", got)
        return {"ok": True, "amt": amt, "gold": gold}
    if body.get("mult_set") is not None:
        if not can_manage(uid):
            raise FamError("Sozlamani faqat Menejer o‘zgartiradi.", 403)
        x = body["mult_set"]
        cur = await coin_mults()
        for g, v in (x or {}).items():
            if g in COIN_GROUPS and float(v) in COIN_MULTS:
                cur[g] = float(v)
        await kv_set("coinmult", json.dumps(cur))
        _cmult["v"] = None
        return {"ok": True, "mult": await coin_mults()}
    return None


# ---------------------------- 🧠 Kitob testlari (o'qilgan kitoblar bo'yicha savol-javob) + 🪙 ----------------------------
# Savollar — maktab boti bilan bir xil quiz_seed.json (39 kitob × 20 savol, konspektlar asosida). Fayl family.py yonida turadi.
BQ_FILE = Path(__file__).with_name("quiz_seed.json")
BQ_CAP = 80            # kuniga kitob testlaridan ko'pi bilan tanga
_bq: list = []


_bqc: list = []          # oila o'zi qo'shgan (e'lon qilingan) testlar — tayyor testlardan keyin


def bq_load() -> list:
    if not _bq and BQ_FILE.exists():
        try:
            _bq.extend(json.loads(BQ_FILE.read_text(encoding="utf-8")))
        except Exception as e:
            log.warning("quiz_seed.json o'qilmadi: %s", e)
    return _bq + _bqc


async def bq_refresh():
    _bqc.clear()
    for r in await db.fetch("SELECT * FROM book_quiz_custom WHERE status='published' ORDER BY id"):
        try:
            qs = json.loads(r["questions"])
        except ValueError:
            continue
        _bqc.append({"book_title": r["book_title"], "book_author": r["author"] or "", "title": f"«{r['book_title']}» bo‘yicha test", "age_from": None,
                     "questions": qs, "cid": r["id"], "by": r["created_by"]})


def bq_rkey(qz: dict) -> str:
    """Natija kaliti: tayyor test — kitob nomi; o'zimiz qo'shgan — nomi + #id (tayyor test bilan aralashmasin)."""
    return f"{qz['book_title']} · #{qz['cid']}" if qz.get("cid") else qz["book_title"]


BQ_ERR_UZ = {"prompt length 3-500": "savol matnini yozing", "2-6 non-empty options": "2–6 ta variantni to‘ldiring", "correct must be list of option indexes": "to‘g‘ri variantni belgilang",
             "single needs exactly 1 correct": "bitta to‘g‘ri javobni belgilang", "multi needs >=2 correct": "kamida 2 ta to‘g‘ri javobni belgilang", "option >200 chars": "variant 200 belgidan oshmasin",
             "tf correct must be true/false": "To‘g‘ri yoki Noto‘g‘rini tanlang", "answers list required": "to‘g‘ri javobni yozing", "text/blank answers must be 1-4 words": "javob 1–4 so‘z bo‘lsin",
             "blank prompt must contain ___": "savolda bo‘sh joy (___) bo‘lsin", "number answer must be numeric": "javob son bo‘lsin", "order 3-6 items in CORRECT order": "3–6 band yozing",
             "match 3-6 [left,right] pairs": "3–6 juftlik yozing (chap — o‘ng)", "not an object": "savol noto‘g‘ri"}


def bq_err_uz(e: str) -> str:
    m = re.match(r"q(\d+): (.+)", e)
    if m:
        k = m.group(2)
        return f"{m.group(1)}-savol: " + next((v for kk, v in BQ_ERR_UZ.items() if k.startswith(kk)), k)
    return "Savollar soni 1–60 bo‘lsin" if "1–60" in e else e


BQ_KINDS = {"single", "multi", "tf", "text", "blank", "number", "order", "match"}


def bq_check_quiz(Q: list, strict: bool) -> list:
    """validate.py bilan bir xil qoidalar. strict — SI tuzgan test (aniq 20 ta, kamida 5 tur)."""
    errs = []
    if strict and len(Q) != 20:
        errs.append(f"need exactly 20 questions, got {len(Q)}")
    if not strict and not 1 <= len(Q) <= 60:
        errs.append("Savollar soni 1–60 bo‘lsin")
    if strict and len({q.get("kind") for q in Q if isinstance(q, dict)}) < 5:
        errs.append("use at least 5 different kinds")
    for i, q in enumerate(Q, 1):
        if not isinstance(q, dict):
            errs.append(f"q{i}: not an object"); continue
        k, pr = q.get("kind"), str(q.get("prompt") or "")
        if k not in BQ_KINDS:
            errs.append(f"q{i}: bad kind {k}"); continue
        if len(pr.strip()) < 3 or len(pr) > 500:
            errs.append(f"q{i}: prompt length 3-500")
        if k in ("single", "multi"):
            o, c = q.get("options") or [], q.get("correct") or []
            if not 2 <= len(o) <= 6 or any(not str(x).strip() for x in o):
                errs.append(f"q{i}: 2-6 non-empty options")
            if not isinstance(c, list) or not c or any(not isinstance(x, int) or not 0 <= x < len(o) for x in c):
                errs.append(f"q{i}: correct must be list of option indexes")
            elif k == "single" and len(c) != 1:
                errs.append(f"q{i}: single needs exactly 1 correct")
            elif k == "multi" and len(c) < 2:
                errs.append(f"q{i}: multi needs >=2 correct")
            if any(len(str(x)) > 200 for x in o):
                errs.append(f"q{i}: option >200 chars")
        elif k == "tf":
            if not isinstance(q.get("correct"), bool):
                errs.append(f"q{i}: tf correct must be true/false")
        elif k in ("text", "blank"):
            a = q.get("answers") or []
            if not isinstance(a, list) or not a or any(not str(x).strip() for x in a):
                errs.append(f"q{i}: answers list required")
            elif any(len(str(x).split()) > 4 for x in a):
                errs.append(f"q{i}: text/blank answers must be 1-4 words")
            if k == "blank" and "___" not in pr:
                errs.append(f"q{i}: blank prompt must contain ___")
        elif k == "number":
            if not isinstance(q.get("answer"), (int, float)) or isinstance(q.get("answer"), bool):
                errs.append(f"q{i}: number answer must be numeric")
        elif k == "order":
            if not 3 <= len(q.get("items") or []) <= 6:
                errs.append(f"q{i}: order 3-6 items in CORRECT order")
        elif k == "match":
            pp = q.get("pairs") or []
            if not 3 <= len(pp) <= 6 or any(not isinstance(x, list) or len(x) != 2 for x in pp):
                errs.append(f"q{i}: match 3-6 [left,right] pairs")
    return errs


def bq_key(t) -> str:
    t = str(t or "").lower().replace("’", "").replace("‘", "").replace("'", "").replace("ʻ", "")
    t = re.sub(r"[«»\"“”().,!?:;–—-]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def bq_get(i) -> dict:
    Q = bq_load()
    try:
        return Q[int(i)]
    except (ValueError, IndexError, TypeError):
        raise FamError("Test topilmadi.", 404)


def bq_public(qz: dict, seed: int) -> list:
    """Javoblarsiz savollar. order/match variantlari aralashtiriladi (har urinishda bir xil — seed bo'yicha)."""
    import random
    rnd = random.Random(seed)
    out = []
    for i, q in enumerate(qz["questions"]):
        x = {"i": i, "kind": q["kind"], "prompt": q["prompt"]}
        if q["kind"] in ("single", "multi"):
            x["options"] = q["options"]
        elif q["kind"] == "order":
            ids = list(range(len(q["items"])))
            while len(ids) > 1 and ids == sorted(ids):
                rnd.shuffle(ids)
            x["items"] = [{"id": j, "t": q["items"][j]} for j in ids]
        elif q["kind"] == "match":
            r = list(range(len(q["pairs"])))
            while len(r) > 1 and r == sorted(r):
                rnd.shuffle(r)
            x["left"] = [p[0] for p in q["pairs"]]
            x["right"] = [{"id": j, "t": q["pairs"][j][1]} for j in r]
        out.append(x)
    return out


def bq_norm(s) -> str:
    s = str(s or "").lower().replace("’", "'").replace("‘", "'").replace("ʻ", "'").replace("`", "'")
    s = re.sub(r"[^\w' ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def bq_check(q: dict, a) -> bool:
    k = q["kind"]
    try:
        if k == "single":
            return int(a) == q["correct"][0]
        if k == "multi":
            return sorted(int(x) for x in (a or [])) == sorted(q["correct"])
        if k == "tf":
            return bool(a) == bool(q["correct"]) and a is not None
        if k in ("blank", "text"):
            return bool(str(a or "").strip()) and bq_norm(a) in {bq_norm(x) for x in q["answers"]}
        if k == "number":
            return float(str(a).replace(",", ".").replace(" ", "")) == float(q["answer"])
        if k == "order":
            return [int(x) for x in a] == list(range(len(q["items"])))
        if k == "match":
            return [int(x) for x in a] == list(range(len(q["pairs"])))
    except (TypeError, ValueError):
        return False
    return False


def bq_answer(q: dict):
    """To'g'ri javobni ko'rsatish uchun matn."""
    k = q["kind"]
    if k == "single":
        return q["options"][q["correct"][0]]
    if k == "multi":
        return ", ".join(q["options"][i] for i in q["correct"])
    if k == "tf":
        return "To‘g‘ri" if q["correct"] else "Noto‘g‘ri"
    if k in ("blank", "text"):
        return q["answers"][0]
    if k == "number":
        return str(q["answer"])
    if k == "order":
        return " → ".join(q["items"])
    if k == "match":
        return "; ".join(f"{a} — {b}" for a, b in q["pairs"])
    return ""


async def coin_any_key(uid) -> str:
    """Tangalar umumiy — kitob testlari yozuvi foydalanuvchining kursi bilan (bo'lmasa — umumiy) saqlanadi."""
    r = await db.fetchrow("SELECT course FROM kurs_enroll WHERE user_id=? ORDER BY created_at LIMIT 1", uid)
    return r["course"] if r else ""


async def bq_tries(person, rk) -> list:
    rows = await db.fetch("SELECT score, total, secs, at FROM book_quiz_try WHERE user_id=? AND book=? ORDER BY id", person, rk)
    return [{"pct": round(100 * r["score"] / (r["total"] or 1)), "score": r["score"], "total": r["total"], "secs": r["secs"], "at": r["at"]} for r in rows]


def bq_who(uid, v) -> int:
    """Kimning natijasi: o'zi, turmush o'rtog'i yoki (Menejer) er-xotindan biri."""
    if v in (None, "", "me"):
        return uid
    p = _person(uid, v)
    if p != uid and p != spouse_of(uid) and uid not in MANAGER_IDS:
        raise FamError("Bu natijani ko‘ra olmaysiz.", 403)
    return p


@api
async def f_bquiz(request, body):
    uid = request["uid"]
    Q = bq_load()
    if request.method == "GET":
        person = bq_who(uid, request.query.get("user"))
        if request.query.get("b") is not None:
            qz = bq_get(request.query["b"])
            tr = await bq_tries(person, bq_rkey(qz))
            if request.query.get("hist"):
                return {"b": int(request.query["b"]), "title": qz["book_title"], "user": person, "name": member_name(person), "tries": tr}
            mine = await db.fetchrow("SELECT COUNT(*) AS n FROM book_quiz_try WHERE user_id=? AND book=?", uid, bq_rkey(qz))
            seed = uid * 1009 + int((mine or {}).get("n") or 0) * 7919 + int(request.query["b"]) * 31 + int(time.time()) // 60   # har urinishda boshqa tartib
            return {"b": int(request.query["b"]), "title": qz["book_title"], "author": qz.get("book_author"), "n": len(qz["questions"]),
                    "cid": qz.get("cid"), "questions": bq_public(qz, seed)}
        mine = {}
        for r in await db.fetch("SELECT title, status FROM books WHERE user_id=?", person):
            mine[bq_key(r["title"])] = r["status"]
        res = {r["book"]: r for r in await db.fetch("SELECT book, best, total, tries, last_at FROM book_quiz WHERE user_id=?", person)}
        trs = {}
        for r in await db.fetch("SELECT book, score, total FROM book_quiz_try WHERE user_id=? ORDER BY id", person):
            trs.setdefault(r["book"], []).append(round(100 * r["score"] / (r["total"] or 1)))
        items = []
        for i, qz in enumerate(Q):
            k = bq_key(qz["book_title"])
            st = next((v for kk, v in mine.items() if kk == k or (len(k) > 5 and (k in kk or kk in k))), None)
            r = res.get(bq_rkey(qz))
            items.append({"b": i, "title": qz["book_title"], "author": qz.get("book_author") or "", "n": len(qz["questions"]), "status": st,
                          "best": r["best"] if r else None, "tries": r["tries"] if r else 0, "hist": trs.get(bq_rkey(qz), []), "cid": qz.get("cid")})
        items.sort(key=lambda x: (0 if x["status"] == "done" else 1 if x["status"] else 2, x["title"]))
        done = [x for x in items if x["best"] is not None]
        drafts = [{"id": r["id"], "title": r["book_title"], "n": len(_rjson(r["questions"], [])), "by": member_name(r["created_by"]) if r["created_by"] else ""}
                  for r in await db.fetch("SELECT id, book_title, questions, created_by FROM book_quiz_custom WHERE status='draft' ORDER BY id DESC LIMIT 20")]
        sp = spouse_of(uid)
        people = [x for x in ([uid, sp] if uid in FAMILY_IDS else list(FAMILY_IDS)) if x]
        return {"items": items, "done": len(done), "coins": await coin_balance(uid, ""), "perfect": sum(1 for x in done if x["best"] == x["n"]),
                "avg": round(100 * sum(x["best"] / x["n"] for x in done) / len(done)) if done else None, "user": person, "me": person == uid,
                "people": [{"id": x, "name": member_name(x)} for x in people], "drafts": drafts, "ai": bool(ANTHROPIC_KEY), "gen_left": await bq_gen_left(),
                "rules": "Birinchi urinish: har to‘g‘ri javob — 1 🪙, 18+ to‘g‘ri — +5, hammasi to‘g‘ri — +10. Qayta yechib natijani yaxshilasangiz — har yangi to‘g‘ri javob uchun 1 🪙 (kuniga 80 gacha)."}
    qz = bq_get(body.get("b"))
    ans = body.get("answers") or []
    if not isinstance(ans, list):
        ans = []
    oks = [bq_check(q, ans[i] if i < len(ans) else None) for i, q in enumerate(qz["questions"])]
    sc, n = sum(oks), len(oks)
    title, rk = qz["book_title"], bq_rkey(qz)
    old = await db.fetchrow("SELECT best, tries FROM book_quiz WHERE user_id=? AND book=?", uid, rk)
    at = now().isoformat(timespec="seconds")
    await db.execute("INSERT INTO book_quiz(user_id, book, best, total, tries, last_at) VALUES(?, ?, ?, ?, 1, ?) "
                     "ON CONFLICT(user_id, book) DO UPDATE SET best=CASE WHEN excluded.best > book_quiz.best THEN excluded.best ELSE book_quiz.best END, "
                     "total=excluded.total, tries=book_quiz.tries+1, last_at=excluded.last_at", uid, rk, sc, n, at)
    secs = _pint(body.get("secs"), "Vaqt", 0, 86400, 0) if body.get("secs") not in (None, "") else None
    await db.execute("INSERT INTO book_quiz_try(user_id, book, score, total, secs, at) VALUES(?, ?, ?, ?, ?, ?)", uid, rk, sc, n, secs, at)
    key = await coin_any_key(uid)
    got = []
    room = BQ_CAP - await coins_today(uid, key, ("bquiz",))
    awards = []
    if not old:
        awards.append((sc, f"🧠 «{title}»: {sc}/{n} to‘g‘ri"))
        if sc == n:
            awards.append((10, "💯 Kitob testi xatosiz"))
        elif sc >= round(n * 0.9):
            awards.append((5, "🎯 Kitob testi 90%+"))
    elif sc > old["best"]:
        awards.append((sc - old["best"], f"📈 «{title}»: natija yaxshilandi ({old['best']} → {sc})"))
        if sc == n:
            awards.append((5, "💯 Endi xatosiz!"))
    for amt, note in awards:
        amt = min(amt, room)
        if amt > 0:
            room -= await coin(uid, key, "bquiz", None, amt, note, got)
    if awards and room <= 0 and not got:
        got.append({"amount": 0, "note": f"Bugungi kitob testi tangalari limiti ({BQ_CAP}) to‘ldi"})
    return {"ok": True, "score": sc, "total": n, "best": max(sc, old["best"] if old else 0), "first": not old, "tries": await bq_tries(uid, rk),
            "res": [{"ok": o, "answer": bq_answer(q)} for o, q in zip(oks, qz["questions"])], "coins": await coins_out(uid, key, got)}


# ---------------------------- 🧠 Test qo'shish: SI tuzadi (qoralama) yoki qo'lda ----------------------------
BQ_GEN_DAY = 10          # oilaga kuniga ko'pi bilan SI test


async def bq_gen_left() -> int:
    return max(0, BQ_GEN_DAY - int(await kv_get(f"bqgen:{d_iso(today())}") or 0))


BQ_GEN_SYS = """You write book quizzes for an Uzbek family reading app. Output ONLY a JSON object, no prose, no code fences:
{"book_title": "...", "book_author": "...", "questions": [ ... exactly 20 ... ]}
Use ONLY facts stated in the provided text (konspekt or excerpt). Never invent facts. If unsure about a fact, ask about another one.
Exactly 20 questions with this mix: single 8, multi 3, tf 3 (at least 1 false statement), blank 2, text 1, number 1 (only if the text gives an exact number; otherwise one more single), order 1, match 1.
Formats:
{"kind":"single","prompt":"…?","options":["A","B","C","D"],"correct":[1]}
{"kind":"multi","prompt":"…","options":["…","…","…","…"],"correct":[0,2]}   (2–3 correct of 4–5)
{"kind":"tf","prompt":"Statement.","correct":true}
{"kind":"blank","prompt":"… ___ …","answers":["1–3 words","alternative spelling"]}
{"kind":"text","prompt":"…?","answers":["1–3 words"]}
{"kind":"number","prompt":"…?","answer":2}
{"kind":"order","prompt":"Voqealarni to‘g‘ri tartibda joylang","items":["first","second","third","fourth"]}   (items in the CORRECT order)
{"kind":"match","prompt":"Juftlang","pairs":[["left","right"],["…","…"],["…","…"]]}   (3–5 pairs)
correct = option indexes from 0. Option ≤ 200 chars, pair part ≤ 120, prompt ≤ 500.
Language: Uzbek Latin with correct spelling — use ‘ (U+2018) for o‘ g‘ and ’ (U+2019) for the tutuq belgisi (ma’no). Short clear questions; plausible but clearly wrong distractors;
cover the beginning, middle and end of the text and include some meaning/lesson questions whose answer is still unambiguous."""


def bq_json(txt: str):
    t = txt.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j < i:
        raise ValueError("JSON topilmadi")
    return json.loads(t[i:j + 1])


@api
async def f_bquiz_gen(request, body):
    """SI kitob matnidan 20 savollik test tuzadi → qoralama (ko'rib chiqib e'lon qilinadi)."""
    uid = request["uid"]
    title = str(body.get("title") or "").strip()[:160]
    author = str(body.get("author") or "").strip()[:120]
    text = str(body.get("text") or "").strip()
    if not title:
        raise FamError("Kitob nomini yozing.")
    if len(text) < 600:
        raise FamError("Matn juda qisqa — kamida 1 sahifa (600+ belgi) konspekt yoki parcha qo‘ying.")
    text = text[:60000]
    if not ANTHROPIC_KEY:
        raise FamError("SI ulanmagan: Render → Environment’ga ANTHROPIC_API_KEY qo‘shilmagan.", 503)
    if await bq_gen_left() <= 0:
        raise FamError(f"Bugungi SI test limiti ({BQ_GEN_DAY} ta) tugadi — ertaga yana urinib ko‘ring.")
    kk = f"bqgen:{d_iso(today())}"
    await kv_set(kk, str(int(await kv_get(kk) or 0) + 1))
    msgs = [{"role": "user", "content": f"BOOK: {title}" + (f" — {author}" if author else "") + f"\n\nTEXT:\n{text}"}]
    out, errs = None, ["no output"]
    for attempt in range(2):
        txt, _ = await claude_call(BQ_GEN_SYS, msgs, 8000)
        try:
            d = bq_json(txt)
            qs = d.get("questions") if isinstance(d, dict) else None
            errs = bq_check_quiz(qs or [], True) if isinstance(qs, list) else ["questions list missing"]
        except (ValueError, TypeError) as e:
            d, qs, errs = None, None, [f"invalid JSON: {e}"]
        if not errs:
            out = qs
            break
        msgs += [{"role": "assistant", "content": txt[:12000]},
                 {"role": "user", "content": "Fix these problems and output the full corrected JSON object only:\n- " + "\n- ".join(errs[:30])}]
    if out is None:
        if qs and isinstance(qs, list) and not bq_check_quiz(qs, False):
            out = qs                                  # 20 ta bo'lmasa ham — ishlaydigan savollar qoralamaga
        else:
            raise FamError("SI testni to‘g‘ri tuza olmadi — matnni qisqartirib yoki boshqa parcha bilan qayta urinib ko‘ring.", 502)
    at = now().isoformat(timespec="seconds")
    cid = await db.insert("INSERT INTO book_quiz_custom(book_title, author, created_by, questions, status, created_at, updated_at) VALUES(?, ?, ?, ?, 'draft', ?, ?) RETURNING id",
                          title, author, uid, json.dumps(out, ensure_ascii=False), at, at)
    return {"ok": True, "id": cid, "title": title, "author": author, "questions": out, "status": "draft", "warn": errs if errs else [], "gen_left": await bq_gen_left()}


@api
async def f_bquiz_custom(request, body):
    """Qo'lda test: ko'rish/tahrirlash/e'lon qilish/o'chirish; tayyor testdan nusxa olish."""
    uid = request["uid"]
    if request.method == "GET":
        r = await db.fetchrow("SELECT * FROM book_quiz_custom WHERE id=?", int(request.query.get("id") or 0))
        if not r:
            raise FamError("Test topilmadi.", 404)
        return {"id": r["id"], "title": r["book_title"], "author": r["author"] or "", "status": r["status"], "questions": _rjson(r["questions"], []),
                "by": member_name(r["created_by"]) if r["created_by"] else ""}
    at = now().isoformat(timespec="seconds")
    if body.get("copy_b") is not None:
        qz = bq_get(body["copy_b"])
        cid = await db.insert("INSERT INTO book_quiz_custom(book_title, author, created_by, questions, status, created_at, updated_at) VALUES(?, ?, ?, ?, 'draft', ?, ?) RETURNING id",
                              qz["book_title"], qz.get("book_author") or "", uid, json.dumps(qz["questions"], ensure_ascii=False), at, at)
        return {"ok": True, "id": cid}
    cid = int(body.get("id") or 0)
    if cid and not await db.fetchrow("SELECT id FROM book_quiz_custom WHERE id=?", cid):
        raise FamError("Test topilmadi.", 404)
    if body.get("delete"):
        await db.execute("DELETE FROM book_quiz_custom WHERE id=?", cid)
        await bq_refresh()
        return {"ok": True}
    title = str(body.get("title") or "").strip()[:160]
    if not title:
        raise FamError("Kitob nomini yozing.")
    qs = body.get("questions")
    if not isinstance(qs, list):
        raise FamError("Savollar topilmadi.")
    errs = bq_check_quiz(qs, False)
    if errs:
        raise FamError("Tuzating: " + "; ".join(bq_err_uz(e) for e in errs[:4]))
    st = "published" if body.get("publish") else "draft"
    if cid:
        await db.execute("UPDATE book_quiz_custom SET book_title=?, author=?, questions=?, status=?, updated_at=? WHERE id=?",
                         title, str(body.get("author") or "")[:120], json.dumps(qs, ensure_ascii=False), st, at, cid)
    else:
        cid = await db.insert("INSERT INTO book_quiz_custom(book_title, author, created_by, questions, status, created_at, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?) RETURNING id",
                              title, str(body.get("author") or "")[:120], uid, json.dumps(qs, ensure_ascii=False), st, at, at)
    await bq_refresh()
    idx = next((i for i, q in enumerate(bq_load()) if q.get("cid") == cid), None)
    return {"ok": True, "id": cid, "status": st, "b": idx}


# ---------------------------- 📚 Kitobxonlik: bosh panel, kitob sahifasi, bugungi mutolaa ----------------------------
async def book_daily_one(bid) -> dict:
    """Bitta kitob: {kun: o'sha kuni o'qilgan betlar}."""
    b = await db.fetchrow("SELECT start_page FROM books WHERE id=?", bid)
    prev, out = (b or {}).get("start_page") or 0, {}
    for r in await db.fetch("SELECT day, page FROM book_log WHERE book_id=? ORDER BY day", bid):
        inc = max(0, r["page"] - prev)
        prev = max(prev, r["page"])
        if inc:
            out[r["day"]] = inc
    return out


def day_streak(days: set) -> tuple:
    """(hozirgi, eng uzun) ketma-ket kunlar."""
    d, cur = today(), 0
    if d_iso(d) not in days:
        d -= timedelta(days=1)
    while d_iso(d) in days:
        cur += 1
        d -= timedelta(days=1)
    best, run, last = 0, 0, None
    for k in sorted(days):
        dd = d_parse(k)
        run = run + 1 if last and (dd - last).days == 1 else 1
        best, last = max(best, run), dd
    return cur, best


async def mutolaa_minutes(person, a: str, b: str = None) -> int:
    r = await db.fetchrow("SELECT SUM(minutes) AS s FROM book_session WHERE user_id=? AND day>=? AND day<=?", person, a, b or a)
    return int((r or {}).get("s") or 0)


@api
async def f_bookstats(request, body):
    uid = request["uid"]
    person = int(request.query.get("user") or body.get("user") or uid)
    if request.method == "POST":
        if person != uid:
            raise FamError("Faqat o‘z maqsadingizni o‘zgartirasiz.", 403)
        g = _pint(body.get("goal"), "Yillik maqsad", 1, 365)
        await kv_set(f"bkgoal:{uid}", str(g))
        return {"ok": True, "goal": g}
    t = today()
    daily = await book_daily(person)
    ses = {r["day"] for r in await db.fetch("SELECT DISTINCT day FROM book_session WHERE user_id=? AND minutes>0", person)}
    cur, best = day_streak(set(daily) | ses)
    y = str(t.year)
    done_year = await db.fetchrow("SELECT COUNT(*) AS n FROM books WHERE user_id=? AND status='done' AND finished LIKE ?", person, y + "%")
    n = await norms_of(person)
    wk0 = t - timedelta(days=6)
    q = await db.fetch("SELECT best, total FROM book_quiz WHERE user_id=?", person)
    return {"goal": int(await kv_get(f"bkgoal:{person}") or 24), "done_year": int((done_year or {}).get("n") or 0), "year": t.year,
            "streak": cur, "best_streak": best, "today": daily.get(d_iso(t), 0), "norm": n.get("book_pages") or 0,
            "week": sum(v for k, v in daily.items() if k >= d_iso(wk0)),
            "week_days": [{"d": d_iso(wk0 + timedelta(days=i)), "p": daily.get(d_iso(wk0 + timedelta(days=i)), 0)} for i in range(7)],
            "min_today": await mutolaa_minutes(person, d_iso(t)), "year_pages": sum(v for k, v in daily.items() if k.startswith(y)),
            "quiz_done": len(q), "quiz_total": len(bq_load()), "quiz_avg": round(100 * sum(r["best"] / (r["total"] or 20) for r in q) / len(q)) if q else None}


def bq_index(title) -> int:
    k = bq_key(title)
    for i, qz in enumerate(bq_load()):
        kk = bq_key(qz["book_title"])
        if kk == k or (len(k) > 5 and (k in kk or kk in k)):
            return i
    return None


@api
async def f_bookpage(request, body):
    uid = request["uid"]
    b = await db.fetchrow("SELECT * FROM books WHERE id=?", int(request.query.get("id") or 0))
    if not b:
        raise FamError("Kitob topilmadi.", 404)
    if b["private"] and b["user_id"] != uid:
        raise FamError("Bu shaxsiy kitob.", 403)
    daily = await book_daily_one(b["id"])
    t = today()
    base = 0
    for r in await db.fetch("SELECT page FROM book_log WHERE book_id=? AND day < ? ORDER BY day", b["id"], d_iso(t)):
        base = r["page"]
    x = {k: b[k] for k in ("id", "title", "author", "pages", "current", "status", "started", "due", "finished", "rating")}
    x["fmt"] = b["fmt"] or ""
    x["link"] = dict(b).get("link") or ""
    x.update({"author": b["author"] or "", "summary": b["summary"] or "", "user": b["user_id"], "can_edit": can_edit_person(uid, b["user_id"])})
    if b["status"] == "reading":
        x.update(_book_calc(b, base or (b["start_page"] or 0)))
    else:
        x["pct"] = 100 if b["status"] == "done" else (round(100 * (b["current"] or 0) / b["pages"]) if b["pages"] else 0)
    days = [{"d": d_iso(t - timedelta(days=13 - i)), "p": daily.get(d_iso(t - timedelta(days=13 - i)), 0)} for i in range(14)]
    read_days = len(daily)
    qn = await db.fetchrow("SELECT COUNT(*) AS n FROM book_quotes WHERE book_id=?", b["id"])
    mins = await db.fetchrow("SELECT SUM(minutes) AS s, COUNT(*) AS n FROM book_session WHERE book_id=?", b["id"])
    qi = bq_index(b["title"])
    quiz = None
    if qi is not None:
        r = await db.fetchrow("SELECT best, total, tries FROM book_quiz WHERE user_id=? AND book=?", b["user_id"], bq_rkey(bq_load()[qi]))
        quiz = {"b": qi, "n": len(bq_load()[qi]["questions"]), "best": r["best"] if r else None, "tries": r["tries"] if r else 0}
    x.update({"days": days, "read_days": read_days, "per_day": round(sum(daily.values()) / read_days, 1) if read_days else None,
              "quotes": int((qn or {}).get("n") or 0), "minutes": int((mins or {}).get("s") or 0), "sessions": int((mins or {}).get("n") or 0),
              "quiz": quiz})
    return x


@api
async def f_booksession(request, body):
    """⏱ Bugungi mutolaa yakuni: {book_id, minutes, page?} — betni yozadi, vaqtni saqlaydi, tanga beradi."""
    uid = request["uid"]
    b = await _book_row(uid, body.get("book_id") or 0)
    if b["user_id"] != uid:
        raise FamError("Faqat o‘z kitobingizni o‘qiysiz 🙂", 403)
    minutes = _pint(body.get("minutes"), "Daqiqa", 0, 600, 0)
    t = d_iso(today())
    before = (await book_daily(uid)).get(t, 0)
    pages_read = 0
    if body.get("page") not in (None, ""):
        page = _pint(body.get("page"), "Bet", 0, 20000, 0)
        if b["pages"] and page > b["pages"]:
            page = b["pages"]
        if page < (b["current"] or 0):
            raise FamError(f"Siz {b['current']}-betgacha o‘qigansiz — kamroq bet yozib bo‘lmaydi.")
        if page != (b["current"] or 0):
            if (b["current"] or 0) > (b["start_page"] or 0) and not await db.fetchrow("SELECT 1 AS x FROM book_log WHERE book_id=? AND day < ?", b["id"], t):
                # kitob qo'shilganda oldin o'qilgan betlar «bugun o'qildi» bo'lib ketmasin — kechagi holat sifatida yoziladi
                await db.execute("INSERT INTO book_log(book_id, day, page) VALUES(?, ?, ?) ON CONFLICT(book_id, day) DO NOTHING",
                                 b["id"], d_iso(today() - timedelta(days=1)), b["current"])
            done = bool(b["pages"]) and page >= b["pages"]
            await db.execute("UPDATE books SET current=?, status=?, finished=? WHERE id=?", page, "done" if done else b["status"], t if done else b["finished"], b["id"])
            await _log_page(b["id"], page)
            pages_read = page - (b["current"] or 0)
    if minutes or pages_read:
        await db.execute("INSERT INTO book_session(user_id, book_id, day, minutes, pages, at) VALUES(?, ?, ?, ?, ?, ?)",
                         uid, b["id"], t, minutes, pages_read, now().isoformat(timespec="seconds"))
    after = (await book_daily(uid)).get(t, 0)
    norm = (await norms_of(uid)).get("book_pages") or 0
    key = await coin_any_key(uid)
    got = []
    tot_min = await mutolaa_minutes(uid, t)
    if tot_min >= 15:
        await coin(uid, key, "read", f"mut:{t}", 5, "📖 Mutolaa: 15+ daqiqa", got)
    if tot_min >= 30:
        await coin(uid, key, "read", f"mut30:{t}", 5, "⏱ Mutolaa: 30+ daqiqa", got)
    if norm and after >= norm > before:
        await coin(uid, key, "read", f"norm:{t}", 10, f"🎯 Kunlik me’yor: {after}/{norm} bet", got)
    if pages_read and (b["pages"] and (b["current"] or 0) + pages_read >= b["pages"]):
        await coin(uid, key, "read", f"fin:{b['id']}", 20, f"📗 «{b['title']}» tugatildi", got)
    return {"ok": True, "pages": pages_read, "today": after, "norm": norm, "minutes_today": tot_min, "coins": await coins_out(uid, key, got)}


async def f_batch(request):
    """⚡ Bir nechta GET so'rov — bitta tarmoq aylanishida. Ilova ochilganda 10–12 ta so'rov o'rniga bitta.
    Har biri odatdagi handler orqali (avtorizatsiya, kesh, xatolar) bajariladi; javoblar tartib bilan qaytadi."""
    try:                                         # yo'llar URL'da (?p=[...]) — so'rov tanasi o'qilmaydi, shunda request.clone() ishlaydi
        paths = [str(x) for x in json.loads(request.query.get("p") or "[]")][:20]
    except Exception:
        raise web.HTTPBadRequest()

    async def one(path):
        if not path.startswith("/fapi/") or path.startswith("/fapi/batch"):
            return {"s": 400, "b": "{\"error\": \"bad path\"}"}
        try:
            sub = request.clone(method="GET", rel_url=path)
            m = await request.app.router.resolve(sub)
            if m.http_exception is not None:
                return {"s": m.http_exception.status, "b": "{}"}
            sub._match_info = m
            r = await m.handler(sub)
            return {"s": r.status, "b": r.text if isinstance(r, web.Response) and r.text is not None else "{}"}
        except web.HTTPException as e:
            return {"s": e.status, "b": "{}"}
        except Exception:
            log.exception("batch: %s", path)
            return {"s": 500, "b": "{\"error\": \"Server xatosi\"}"}
    out = await asyncio.gather(*(one(x) for x in paths))
    return web.json_response({"r": out}, headers={"Cache-Control": "no-store"})

# ---------------------------- Maktab boti servisiga ulash ----------------------------
def add_routes(app: web.Application, bot):
    if kurs_sync:
        kurs_sync.setup(sys.modules[__name__])
    app["fam_bot"] = bot
    try:
        app.middlewares.append(fam_gzip_mw)
    except Exception:                       # ilova allaqachon ishga tushgan bo'lsa — siqishsiz ishlaydi
        log.warning("gzip middleware qo'shilmadi", exc_info=True)
    app.on_cleanup.append(lambda _a: app_time_flush(True))
    _AUD["bot"] = bot

    async def _aud_start(_a):
        asyncio.get_running_loop().create_task(aud_restore(bot))
    try:
        app.on_startup.append(_aud_start)
    except Exception:                       # ilova allaqachon ishlayotgan bo'lsa — darhol fonda boshlanadi
        try:
            asyncio.get_running_loop().create_task(aud_restore(bot))
        except RuntimeError:
            pass
    import robot_ai
    robot_ai.ulash(app)
    app.router.add_post("/fapi/robot", f_robot)
    app.router.add_get("/oila", page)
    app.router.add_get("/oila-sw.js", sw_js)
    app.router.add_get("/oila/tinglash", page_tinglash)
    app.router.add_get("/oila/en.json", page_en)
    app.router.add_get("/oila/audio/{course}/{name}", page_audio)
    app.router.add_get("/oila/ru/{b}/{name}", page_ru_img)
    app.router.add_get("/oila/vid/{name}", page_vid)
    app.router.add_post("/fapi/kurs/ask_stream", f_kurs_ask_stream)
    for path, fn in (("me", f_me), ("exptpl", f_exptpl), ("day", f_day), ("goals", f_goals), ("shop", f_shop), ("stats", f_stats), ("spirit", f_spirit),
                     ("fixed", f_fixed), ("habits", f_habits), ("excused", f_excused), ("expenses", f_expenses), ("library", f_library), ("bookbuy", f_bookbuy),
                     ("reminders", f_reminders), ("qazo/days", f_qazo_days), ("fasts", f_fasts), ("hifz", f_hifz), ("dates", f_dates),
                     ("budget", f_budget), ("index", f_index), ("heatmap", f_heatmap), ("book/notes", f_book_notes), ("notify", f_notify),
                     ("prayers", f_prayers), ("qazo/summary", f_qazo_summary), ("work", f_work), ("report", f_report), ("book/check", f_book_check), ("mutolaa", f_mutolaa), ("library/check", f_library_check), ("suggest", f_suggest), ("audit", f_audit), ("streaks", f_streaks), ("motiv", f_motiv), ("forecast", f_forecast), ("recipes", f_recipes), ("hikmat", f_hikmat), ("contacts", f_contacts), ("contact", f_contact),
                     ("kurs", f_kurs), ("kurs/day", f_kurs_day), ("kurs/srs", f_kurs_srs), ("kurs/ask", f_kurs_ask), ("kurs/report", f_kurs_report),
                     ("kurs/mist", f_kurs_mist), ("kurs/words", f_kurs_words), ("kurs/mock", f_kurs_mock), ("kurs/notify", f_kurs_notify),
                     ("kurs/coins", f_kurs_coins), ("bquiz", f_bquiz), ("bookstats", f_bookstats), ("bookpage", f_bookpage), ("story", f_story), ("kurs/duel", f_kurs_duel), ("bduel", f_bduel), ("hduel", f_hduel), ("duel/inbox", f_duel_inbox), ("bquiz/custom", f_bquiz_custom), ("presence", f_presence), ("kurs/wcards", f_kurs_wcards), ("apptime", f_apptime), ("kurs/video", f_kurs_video), ("lugat", f_lugat), ("lugat/srs", f_lugat_srs), ("lduel", f_lduel)):
        app.router.add_get(f"/fapi/{path}", fn)
    app.router.add_post("/fapi/presence", f_presence)
    app.router.add_post("/fapi/clientlog", f_clientlog)
    app.router.add_post("/fapi/batch", f_batch)
    app.router.add_get("/fapi/roster", f_roster)
    app.router.add_post("/fapi/roster", f_roster)
    for path, fn in (("task", f_task), ("done", f_done), ("goal", f_goal), ("shop", f_shop_save), ("settings", f_settings),
                     ("spirit/log", f_spirit_log), ("norms", f_norms), ("book", f_book), ("fixed/log", f_fixed_log), ("habit", f_habit_save),
                     ("excused", f_excused_save), ("qazo/calc", f_qazo_calc), ("expense", f_expense_save), ("exptpl", f_exptpl), ("nudge", f_nudge), ("library", f_library_save), ("bookbuy", f_bookbuy_save),
                     ("reminders", f_reminders_save), ("qazo/mark", f_qazo_mark), ("fast", f_fast_save), ("fast/calc", f_fast_calc), ("hifz", f_hifz_save),
                     ("date", f_date_save), ("budget", f_budget_save), ("book/notes", f_book_notes_save), ("backup", f_backup),
                     ("notify", f_notify), ("prayer", f_prayer_save), ("qazo/done", f_qazo_done), ("work/task", f_work_save),
                     ("work/focus", f_work_focus), ("work/note", f_work_note), ("work/review", f_work_review), ("audit", f_audit), ("recipe", f_recipe_save), ("hikmat", f_hikmat), ("report", f_report), ("contact", f_contact_save),
                     ("kurs", f_kurs_save), ("kurs/answer", f_kurs_answer), ("kurs/srs", f_kurs_srs), ("kurs/ask", f_kurs_ask),
                     ("kurs/mist", f_kurs_mist), ("kurs/log", f_kurs_log), ("kurs/mock", f_kurs_mock), ("kurs/notify", f_kurs_notify),
                     ("kurs/coins", f_kurs_coins), ("bquiz", f_bquiz), ("bookstats", f_bookstats), ("booksession", f_booksession), ("kurs/duel", f_kurs_duel), ("bduel", f_bduel), ("hduel", f_hduel), ("duel/inbox", f_duel_inbox), ("bquiz/gen", f_bquiz_gen), ("bquiz/custom", f_bquiz_custom), ("kurs/wcards", f_kurs_wcards), ("kurs/speak", f_kurs_speak), ("kurs/video", f_kurs_video), ("lugat/done", f_lugat_done), ("lugat/srs", f_lugat_srs), ("lduel", f_lduel)):
        app.router.add_post(f"/fapi/{path}", fn)


# ---------------------------- ⚔️ So'z dueli: jonli (ball / kim birinchi) va chaqiruv (navbatma-navbat) ----------------------------
DUEL_N, DUEL_QT, DUEL_GAP, DUEL_START, DUEL_INV, DUEL_ASYNC_T = 10, 10.0, 2.5, 10.0, 600, 60.0      # DUEL_START — 10 s: shu orada telefon audioni tayyorlaydi
DUEL_MODES = {"ball": "Jonli duel", "first": "Kim birinchi", "async": "Chaqiruv"}
_duel_locks: dict = {}


def duel_clock() -> float:
    """Jonli duel soati (testda almashtiriladi)."""
    return time.time()


def _dqt(d) -> float:
    """Bitta savol vaqti (jonli) — duelning o'z sozlamasidan (qiyinlik), bo'lmasa standart."""
    return float(((d or {}).get("cfg") or {}).get("qt") or DUEL_QT)


def duel_qtime(q, lv="mid") -> float:
    """⏱ Bitta savol vaqti. Qiyin rejimda: so'z ma'nosi — 10 s, eshitib top — 12 s, grammatika / gapni to'ldirish / hikoya va kitob
    savollari — uzunligiga qarab 12–30 s (savol + variantlarning yarmi ~30 belgigacha 12 s, har ~10 belgiga +1 s).
    O'rta — +25%, oson — +50%. Ikkala o'yinchi uchun bir xil."""
    k, w, o = q.get("kind"), str(q.get("w") or ""), sum(len(str(x)) for x in q.get("opts") or [])
    if k == "listen":
        t = 12.0
    elif k in ("gram", "fill", "book") or len(w) > 40:          # gap / savol matni — uzunligiga qarab
        t = min(30.0, 12 + max(0.0, len(w) + o * 0.5 - 30) * 0.106)
    else:                                                       # so'z ma'nosi (va boshqa qisqa so'z savollari)
        t = 10.0
    t *= {"hard": 1.0, "mid": 1.25, "easy": 1.5}.get(lv, 1.25)
    return round(t * 2) / 2


def _qtq(d, q) -> float:
    """Shu savolning vaqti (savolda saqlangan; eski duellarda — umumiy)."""
    return float((q or {}).get("t") or _dqt(d))


def _dat(d) -> float:
    """Chaqiruvning umumiy vaqti — savollar soni va qiyinlikka qarab."""
    return float(((d or {}).get("cfg") or {}).get("at") or DUEL_ASYNC_T)


async def duel_pool(c, key, a, b) -> list:
    """Ikkalasi ham yetib kelgan kunlarning lug'ati (kamida 1-kun)."""
    mx = 1
    try:
        ca = kurs_summary(c, await kurs_prog(a, key), await kurs_enr(a, key))["cur"]
        cb = kurs_summary(c, await kurs_prog(b, key), await kurs_enr(b, key))["cur"]
        mx = max(1, min(ca, cb))
    except Exception:
        log.exception("duel pool")
    seen, out = set(), []
    for n in sorted(c["days"]):
        if n > mx and len(out) >= 12:
            break
        for bl in c["days"][n].get("blocks", []):
            ws = bl.get("words")
            if not isinstance(ws, list):
                continue
            for w in ws:
                if isinstance(w, dict) and w.get("w") and w.get("uz") and w["w"].lower() not in seen:
                    seen.add(w["w"].lower())
                    out.append({"w": w["w"], "uz": w["uz"], "pos": w.get("pos") or ""})
    return out


def duel_make_qs(pool: list, seed: int) -> list:
    import random
    rnd = random.Random(seed)
    words = rnd.sample(pool, min(DUEL_N, len(pool)))
    qs = []
    for w in words:
        others = [x["uz"] for x in pool if x["uz"] != w["uz"]]
        opts = rnd.sample(sorted(set(others)), min(3, len(set(others)))) + [w["uz"]]
        rnd.shuffle(opts)
        qs.append({"w": w["w"], "pos": w["pos"], "opts": opts, "a": opts.index(w["uz"])})
    return qs


def _dj(m) -> dict:
    try:
        return json.loads(m["data"] or "{}")
    except ValueError:
        return {}


def duel_tick(m: dict, d: dict, t: float) -> bool:
    """Vaqt o'tishi bilan holatni oldinga suradi (savol tugadi → keyingisi). O'zgarsa True."""
    ch = False
    if m["state"] == "invite" and t - d.get("created_t", t) > DUEL_INV:
        m["state"] = "expired"
        return True
    if m["state"] == "async":
        for u, s0 in list(d.get("st", {}).items()):
            if u not in d.get("fin", {}) and t - s0 > _dat(d) + 3:
                duel_async_fin(d, u, s0 + _dat(d))
                ch = True
        if len(d.get("fin", {})) == 2:
            m["state"] = "done"
            ch = True
        return ch
    if m["state"] != "live":
        return False
    qs = json.loads(m["qs"])
    A, B = str(m["a"]), str(m["b"])
    while m["state"] == "live":
        qi = d["qi"]
        q0 = d["qs_t"][qi]
        if t < q0:
            break
        aa, ab = d["ans"][A][qi], d["ans"][B][qi]
        if m["mode"] == "first":
            res = d["win"][qi] is not None or (aa is not None and ab is not None)
            r_at = max([x["at"] for x in (aa, ab) if x] or [q0]) if res else None
            if d["win"][qi] is not None:
                r_at = next(x["at"] for x in (aa, ab) if x and x["ok"])
        else:
            res = aa is not None and ab is not None
            r_at = max(aa["at"], ab["at"]) if res else None
        if not res and t >= q0 + _qtq(d, qs[qi]):
            res, r_at = True, q0 + _qtq(d, qs[qi])
        if not res:
            break
        d["qi"] = qi + 1
        ch = True
        if d["qi"] >= len(qs):
            m["state"] = "done"
            d["end_t"] = r_at
        else:
            d["qs_t"].append(r_at + DUEL_GAP)
    return ch


def duel_async_fin(d, u, last_t):
    a = [x for x in d["ans"].get(u, []) if x]
    d.setdefault("fin", {})[u] = {"ok": sum(1 for x in a if x["ok"]), "ms": int(max(0, min(_dat(d), last_t - d["st"][u])) * 1000)}


def duel_scores(m, d) -> dict:
    A, B = str(m["a"]), str(m["b"])
    if m["mode"] == "async":
        f = d.get("fin", {})
        return {A: f.get(A, {}).get("ok", 0), B: f.get(B, {}).get("ok", 0)}
    if m["mode"] == "first":
        return {u: sum(1 for w in d["win"] if w == int(u)) for u in (A, B)}
    qs = json.loads(m["qs"])            # tezlik bonusi — har savolning o'z vaqtiga nisbatan
    return {u: sum((100 + round(50 * max(0.0, (_qtq(d, qs[i]) - x["t"]) / _qtq(d, qs[i])))) for i, x in enumerate(d["ans"][u]) if x and x["ok"]) for u in (A, B)}


def duel_winner(m, d):
    """uid, 0 (durang) yoki None (hali)."""
    if m["state"] != "done":
        return None
    A, B = str(m["a"]), str(m["b"])
    sc = duel_scores(m, d)
    if m["mode"] == "async":
        f = d.get("fin", {})
        ka, kb = (f.get(A, {}).get("ok", 0), -f.get(A, {}).get("ms", 0)), (f.get(B, {}).get("ok", 0), -f.get(B, {}).get("ms", 0))
    else:
        ka, kb = sc[A], sc[B]
    return m["a"] if ka > kb else m["b"] if kb > ka else 0


async def duel_finish(m, d):
    """Tugagan duel: natija va tangalar (bir marta)."""
    if d.get("paid"):
        return
    d["paid"] = True
    w = duel_winner(m, d)
    d["winner"] = w
    key = m["course"]
    strong = None
    try:
        R, N = await elo_table(upto=m["id"])
        before = {u: round(R.get(u, ELO0)) for u in (m["a"], m["b"])}
        elo_step(R, N, m["a"], m["b"], w)
        d["elo"] = {str(u): [before[u], round(R[u])] for u in (m["a"], m["b"])}
        if w in (m["a"], m["b"]):
            lo = m["b"] if w == m["a"] else m["a"]
            if before[lo] - before[w] >= 100:
                strong = w
    except Exception:
        log.exception("duel elo")
    try:
        await duel_ref_save(m, d, w)
    except Exception:
        log.exception("duel ref")
    for u in (m["a"], m["b"]):
        got = []
        if strong == u:
            await coin(u, key, "duelwin", f"duels:{m['id']}:{u}", 5, "💪 Kuchliroq raqibni yutdingiz", got)
        ok_ = sum(1 for x in d["ans"].get(str(u), []) if x and x["ok"])
        room = GAME_CAP - await coins_today(u, key, ("game",))
        if ok_ and room > 0:
            await coin(u, key, "game", f"duelq:{m['id']}:{u}", min(ok_, room), f"⚔️ Duel: {ok_} ta to‘g‘ri", got)
        if w == u:
            await coin(u, key, "duelwin", f"duelw:{m['id']}:{u}", 15, "🏆 Duelda g‘alaba", got)
        elif w == 0:
            await coin(u, key, "duelwin", f"duelw:{m['id']}:{u}", 5, "🤝 Duel — durang", got)
        await klog(u, key, "duel", len([x for x in d["ans"].get(str(u), []) if x]), ok_)
        d.setdefault("coins", {})[str(u)] = sum(x["amount"] for x in got)


async def duel_save(m, d):
    await db.execute("UPDATE kurs_duel_match SET state=?, data=? WHERE id=?", m["state"], json.dumps(d), m["id"])


async def duel_load(mid) -> tuple:
    m = await db.fetchrow("SELECT * FROM kurs_duel_match WHERE id=?", int(mid or 0))
    if not m:
        raise FamError("Duel topilmadi.", 404)
    m = dict(m)
    d = _dj(m)
    if duel_tick(m, d, duel_clock()):
        if m["state"] == "done":
            try:                      # 🛡 tangalar / reyting / statistika xatosi duelni oxirgi savolda qotirib qo'ymasin
                await duel_finish(m, d)
            except Exception:
                log.exception("duel_finish %s", m["id"])
                d["paid"] = True
                d.setdefault("winner", duel_winner(m, d))
        await duel_save(m, d)
    return m, d


def duel_pub(m, d, uid, t) -> dict:
    """Mijozga: to'g'ri javob faqat savol yopilgach (yoki o'zi javob bergach — chaqiruvda) ko'rinadi."""
    qs = json.loads(m["qs"])
    me, op = str(uid), str(m["b"] if uid == m["a"] else m["a"])
    opid = int(op)
    x = {"id": m["id"], "mode": m["mode"], "mode_t": DUEL_MODES[m["mode"]], "state": m["state"], "now": t, "n": len(qs),
         "from": m["a"], "from_name": member_name(m["a"]), "op": opid, "op_name": member_name(opid), "mine": uid == m["a"],
         "expires": d.get("created_t", t) + DUEL_INV if m["state"] == "invite" else None, "book": duel_book(m)}
    if m["state"] in ("invite", "live", "async"):        # 🎧 eshitish savollari — telefon oldindan yuklab qo'yishi uchun
        x["says"] = [[q.get("pk") or "", q["say"]] for q in qs if q.get("say")]
    cf = d.get("cfg") or {}
    if cf.get("req"):
        x["cfg"] = {"req": cf["req"], "label": cf.get("label") or "", "lv": cf.get("lv"), "warn": cf.get("warn") if uid != m["a"] else None}
    if x["book"]:
        x["bi"] = next((i for i, q in enumerate(bq_load()) if q["book_title"] == x["book"] and not q.get("cid")), None)
    sc = duel_scores(m, d) if m["state"] in ("live", "done") or m["mode"] == "async" else {me: 0, op: 0}
    x["score"], x["op_score"] = sc.get(me, 0), sc.get(op, 0)
    if m["mode"] == "async":
        st, fin = d.get("st", {}), d.get("fin", {})
        x["my_fin"], x["op_fin"] = fin.get(me), fin.get(op)
        x["started"] = st.get(me)
        mine = d.get("ans", {}).get(me, [])
        x["qs"] = [{"w": q["w"], "pos": q["pos"], "opts": q["opts"], "tag": q.get("tag"), "say": q.get("say"), "kind": q.get("kind"), "pk": q.get("pk"), "alt": q.get("alt")} for q in qs] if me in st else None
        x["my"] = [{"c": a["c"], "ok": a["ok"], "a": qs[i]["a"]} if a else None for i, a in enumerate(mine)]
        x["deadline"] = st[me] + _dat(d) if me in st else None
        x["dur"] = _dat(d)
    if m["state"] == "live":
        qi = d["qi"]
        q0 = d["qs_t"][qi]
        x.update({"qi": qi, "q_start": q0, "q_end": q0 + _qtq(d, qs[qi])})
        if t >= q0:
            q = qs[qi]
            x["q"] = {"w": q["w"], "pos": q["pos"], "opts": q["opts"], "tag": q.get("tag"), "say": q.get("say"), "kind": q.get("kind"), "pk": q.get("pk"), "alt": q.get("alt")}
        my = d["ans"][me][qi]
        x["my_ans"] = {"c": my["c"], "ok": my["ok"]} if my else None
        oa = d["ans"][op][qi]
        x["op_answered"] = bool(oa)
        x["op_locked"] = bool(oa and not oa["ok"]) if m["mode"] == "first" else None
        if m["mode"] == "first" and my and my["ok"] is False:
            pass
        if qi > 0:
            pq = qs[qi - 1]
            pm, po = d["ans"][me][qi - 1], d["ans"][op][qi - 1]
            x["prev"] = {"qi": qi - 1, "w": pq["w"], "right": pq["opts"][pq["a"]], "my": pm and {"c": pm["c"], "ok": pm["ok"], "t": pm["t"]},
                         "op": po and {"ok": po["ok"], "t": po["t"]}, "win": d["win"][qi - 1] if m["mode"] == "first" else None}
    if m["mode"] != "async" and m["state"] in ("live", "done"):
        x["op_ok"] = sum(1 for a in d["ans"][op] if a and a["ok"])
        x["my_ok"] = sum(1 for a in d["ans"][me] if a and a["ok"])
        x["op_at"] = sum(1 for a in d["ans"][op] if a)
    if m["state"] == "done":
        x["winner"] = d.get("winner", duel_winner(m, d))
        x["coin_n"] = d.get("coins", {}).get(me, 0)
        rows = []
        for i, q in enumerate(qs):
            a1 = d["ans"].get(me, [None] * len(qs))[i] if d["ans"].get(me) else None
            a2 = d["ans"].get(op, [None] * len(qs))[i] if d["ans"].get(op) else None
            rows.append({"w": q["w"], "right": q["opts"][q["a"]], "tag": q.get("src") or "", "my": a1 and {"ok": a1["ok"], "t": a1["t"], "v": q["opts"][a1["c"]]},
                         "op": a2 and {"ok": a2["ok"], "t": a2["t"], "v": q["opts"][a2["c"]]}, "win": d["win"][i] if m["mode"] == "first" and d.get("win") else None})
        x["rows"] = rows
        if d.get("elo"):
            x["elo"] = d["elo"].get(me)
    return x


def duel_bot_text(name, mode, extra="", title="") -> str:
    if title:
        return f"⚔️ <b>{esc(name)}</b> sizni «{esc(title)}» kitobi bo‘yicha duelga chaqirdi! ({DUEL_MODES[mode]}){extra}"
    return f"⚔️ <b>{esc(name)}</b> sizni so‘z dueliga chaqirdi! ({DUEL_MODES[mode]}){extra}"


async def duel_week(uid, key) -> dict:
    a, b = week_bounds(today())
    rows = await db.fetch("SELECT * FROM kurs_duel_match WHERE course LIKE ? AND state='done' AND (a=? OR b=?) AND created>=? AND created<=?",
                          key, uid, uid, d_iso(a), d_iso(b) + "T99")
    w = l_ = dr = 0
    for r in rows:
        win = _dj(r).get("winner")
        if win == uid:
            w += 1
        elif win == 0:
            dr += 1
        elif win:
            l_ += 1
    return {"w": w, "l": l_, "d": dr}


def _like(v, pat) -> bool:
    return v.startswith(pat[:-1]) if pat.endswith("%") else v == pat


def duel_book(m) -> str:
    c = m["course"] if not isinstance(m, str) else m
    return c[3:] if c.startswith("bk:") else None


# ---------------------------- 📚 Lug‘at: 4000 Essential English Words (6 kitob × 30 unit × 20 so'z) ----------------------------
# Ma'lumot: lugat/eew/b1.json … b6.json. So'z, transkripsiya va o'zbekcha tarjima — kitobdan; ta'rif, misol, hikoya, savollar — o'zimizniki.
LG_DIR = Path(__file__).parent / "lugat" / "eew"
LG_KEY = "lugat"                                    # tangalar shu kalit bilan (kursdan chiqilsa ham saqlanadi)
LG_LEVEL = {1: "A1–A2", 2: "A2", 3: "A2–B1", 4: "B1", 5: "B1–B2", 6: "B2–C1"}
# 2-seriya: English Vocabulary in Use (lugat/evu/b7.json … b10.json) — mavzular bo'yicha unitlar, har unitdan 20 ta asosiy so'z/ibora
LG_SERIES = {"eew": "4000 Essential English Words", "evu": "English Vocabulary in Use", "ru": "Round-Up Grammar", "gw": "Grammarway", "dst": "Destination", "col": "Collocations in Use", "ivo": "IELTS Vocabulary", "mf": "Mindset for IELTS",
             "gsb": "Global Storybooks"}
# 📖 Global Storybooks (lugat/gsb/b37 … b41 — 1–5-daraja): har unit — rasmli hikoya (sahifalar + tarjima) + so'zlar (13 lug'at o'yini) + hikoya o'yinlari.
# Hikoyalar: globalstorybooks.net, CC BY 4.0 — muallif va rassom ilovada ko'rsatiladi. Rasmlar: lugat/gsb/img/b<B>/p<bet>_<unit>.jpg
LG_GS_EX = ["read", "gs_pic", "gs_order", "gs_build", "gs_listen", "gs_qa", "gs_tf"]
LG_GRAM = ("ru", "gw", "dst", "mf")                            # grammatika seriyalari (Round-Up: b11–16, Grammarway: b17–20)
# 3-seriya: Round-Up (lugat/ru/b11.json … b16.json) — GRAMMATIKA: har bo'lim — qoidalar (uz/en) + kitobdagi mashqlar (rasmlari lugat/ru/img/b<B>/).
# So'z yo'q (words=[]); mashq kaliti — "e1", "e2"…; bo'lim natijasi («test») — ≥80% bajarilgan mashqlar ulushi; hamma bo'lim ochiq.
LG_RU_IMG = re.compile(r"^p\d{3}_\d+\.jpg$")


def lg_pack(b, u) -> str:
    """Audio paket nomi: 4000 EW — l1a/l1b (1–15 / 16–30-unit); Vocabulary in Use — l7k1, l7k2 … (har 15 unit)."""
    return f"l{b}{'a' if u <= 15 else 'b'}" if b <= 6 else f"l{b}k{(u - 1) // 15 + 1}"


def lg_dirs():
    return [LG_DIR, LG_DIR.parent / "evu", LG_DIR.parent / "ru", LG_DIR.parent / "gw", LG_DIR.parent / "dst", LG_DIR.parent / "col", LG_DIR.parent / "ivo", LG_DIR.parent / "mf",
            LG_DIR.parent / "gsb"]


def lg_name(b) -> str:
    x = _lg.get(int(b)) or {}
    return f"{b}-kitob" if x.get("series", "eew") == "eew" else f"«{x.get('title') or b}»"
LG_EX = {"learn": "📖 So‘zlar bilan tanishuv", "pic": "🖼 Rasmga qarab", "uz_en": "🇺🇿 So‘zni top", "en_uz": "🇬🇧 Ma’nosini top",
         "def": "📖 Ta’rifdan top", "cloze": "✍️ Gapni to‘ldir", "listen": "🎧 Eshitib top", "scramble": "🔤 Harflardan yig‘",
         "spell": "⌨️ Yozib ber", "syn": "🔁 Sinonim / antonim", "col": "🧩 Birikmalar", "tf": "✅❌ To‘g‘rimi, xatomi?",
         "fam": "🌳 So‘z oilasi", "match": "⚡ Juftlash", "story": "📚 Hikoya", "test": "🎯 Unit testi", "exam": "🏆 Bosqich imtihoni",
         "read": "📖 Hikoyani o‘qish", "gs_pic": "🖼 Rasm va gap", "gs_order": "🔢 Voqealar tartibi", "gs_build": "🧩 Gap yig‘ish",
         "gs_listen": "🎧 Eshitib top", "gs_qa": "❓ Tushunish", "gs_tf": "✅ To‘g‘rimi?"}
LG_COIN = {"story": 5, "test": 10, "exam": 20}     # qolgan mashqlar ≥80% → 3
LG_BOX_DAYS = [1, 2, 4, 8, 16, 30]
LG_SRS_DAY = 10                                     # kuniga shuncha so'z takrorlansa → +2
_lg = {}


def lg_load():
    """Hamma kitoblarni o'qiydi; tayyor bo'lgach bir zumda almashtiriladi (fonda — oqimda — chaqirilsa ham xavfsiz)."""
    new = {}
    for dd in lg_dirs():
        if not dd.is_dir():
            continue
        for f in sorted(dd.glob("b*.json")):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                b = int(d["book"])
                units = {int(u["u"]): u for u in d["units"]}
                new[b] = {"b": b, "level": d.get("level") or LG_LEVEL.get(b, ""), "units": units,
                          "series": d.get("series") or dd.name, "title": d.get("title") or f"{b}-kitob"}
            except Exception as e:
                log.warning("Lug‘at o‘qilmadi (%s): %s", f.name, e)
    _lg.clear()
    _lg.update(new)


# ---------------------------- 🩺 Server qotishini kuzatish ----------------------------
_HB = {"t": time.monotonic(), "stall": None, "sent": {}, "day": "", "n": 0, "gc": 0.0, "gc0": 0.0}


def _hb_gc(phase, info):
    """Xotira tozalash (GC) qancha vaqt olayotganini o'lchaydi — qotish sababini aniqlash uchun."""
    if phase == "start":
        _HB["gc0"] = time.perf_counter()
    elif _HB["gc0"]:
        _HB["gc"] += time.perf_counter() - _HB["gc0"]
        _HB["gc0"] = 0.0


def _hb_watch(main_ident):
    """Alohida oqim: asosiy tsikl 4 s dan ko'p javob bermasa — o'sha paytdagi kod joyini eslab qoladi."""
    import sys
    import threading
    import traceback
    while True:
        time.sleep(1)
        lag = time.monotonic() - _HB["t"]
        if lag > 4 and _HB["stall"] is None:
            fr = sys._current_frames().get(main_ident)
            st = traceback.extract_stack(fr) if fr else []
            own = [x for x in st if "site-packages" not in x.filename and "lib" + os.sep + "python" not in x.filename.lower()] or st
            lib = st[-1] if st and st[-1] not in own else None
            # boshqa oqimlar (to_thread) — ular ham protsessorni band qilishi mumkin
            oth = []
            for tid, f2 in sys._current_frames().items():
                if tid in (main_ident, threading.get_ident()):
                    continue
                s2 = traceback.extract_stack(f2)
                o2 = [x for x in s2 if "site-packages" not in x.filename and "lib" + os.sep + "python" not in x.filename.lower()]
                if o2:
                    oth.append(f"{os.path.basename(o2[-1].filename)}:{o2[-1].lineno} {o2[-1].name}")
            _HB["stall"] = {"lag": lag, "where": [f"{os.path.basename(x.filename)}:{x.lineno} {x.name}" for x in own[-6:]],
                            "lib": f"{os.path.basename(lib.filename)}:{lib.lineno} {lib.name}" if lib else "", "oth": oth[:3]}


async def _hb_loop(bot):
    import threading
    import gc
    threading.Thread(target=_hb_watch, args=(threading.main_thread().ident,), daemon=True).start()
    if _hb_gc not in gc.callbacks:
        gc.callbacks.append(_hb_gc)
    start = time.monotonic()
    while True:
        t0, c0, g0 = time.monotonic(), time.process_time(), _HB["gc"]
        await asyncio.sleep(1)
        lag = time.monotonic() - t0 - 1
        cpu, gct = time.process_time() - c0, _HB["gc"] - g0
        _HB["t"] = time.monotonic()
        s, _HB["stall"] = _HB["stall"], None
        if lag < 4:
            continue
        where = (s or {}).get("where") or ["?"]
        log.warning("🩺 Server %.1f s qotdi: %s", lag, " ← ".join(reversed(where)))
        if time.monotonic() - start < 180:          # ishga tushish paytidagi sekinlik — xabar shart emas
            continue
        sig, day = where[-1], d_iso(today())
        if _HB["day"] != day:
            _HB.update(day=day, n=0)
        if _HB["n"] >= 10 or time.time() - _HB["sent"].get(sig, 0) < 6 * 3600:
            continue
        _HB["sent"][sig] = time.time()
        _HB["n"] += 1
        txt = f"🩺 Server {lag:.0f} s qotib qoldi (ikkala bot ham).\nQaysi joyda:\n" + "\n".join(html.escape(w) for w in reversed(where))
        if (s or {}).get("lib"):
            txt += f"\n↳ kutubxona: {html.escape(s['lib'])}"
        txt += f"\n⚙️ CPU: {cpu:.1f} s · GC: {gct:.1f} s"
        if cpu < 0.35 * (lag + 1):
            txt += " → kod hisoblamagan: server protsessori to‘xtatilgan (Render cheklovi) yoki sinxron kutish"
        if (s or {}).get("oth"):
            txt += "\nBoshqa oqimlar: " + html.escape(", ".join(s["oth"]))
        for m in (MANAGER_IDS or FAMILY_IDS):
            await _notify(bot, m, txt)


async def _prewarm():
    """Og'ir fayllarni (kitoblar, ilova sahifasi) ishga tushishda fonda tayyorlab qo'yish — birinchi foydalanuvchi kutib qolmasin."""
    try:
        await asyncio.to_thread(lg_load)
        log.info("📚 Kitoblar xotiraga yuklandi: %d ta", len(_lg))
    except Exception:
        log.exception("Kitoblarni oldindan yuklab bo'lmadi")
    try:
        import gzip
        st = WEBAPP.stat()
        key = (st.st_mtime_ns, st.st_size)
        if _PAGE_CACHE.get("key") != key:
            raw = await asyncio.to_thread(WEBAPP.read_bytes)
            gz = await asyncio.to_thread(gzip.compress, raw, 9)
            _PAGE_CACHE.update(key=key, raw=raw, gz=gz, etag=f'"{st.st_mtime_ns:x}-{st.st_size:x}"')
    except Exception:
        log.exception("Sahifani oldindan tayyorlab bo'lmadi")


def lg_book(b):
    if not _lg:
        lg_load()
    x = _lg.get(int(b or 0))
    if not x:
        raise FamError("Bu kitob hali qo‘shilmagan.", 404)
    return x


def lg_unit(b, u):
    x = lg_book(b)["units"].get(int(u or 0))
    if not x:
        raise FamError("Bunday unit yo‘q.", 404)
    return x


async def lg_prog(uid) -> dict:
    """{b: {u: {ex: pct}}}"""
    out = {}
    for r in await db.fetch("SELECT b, u, ex, best, total FROM lugat_prog WHERE user_id=?", uid):
        out.setdefault(r["b"], {}).setdefault(r["u"], {})[r["ex"]] = round(100 * (r["best"] or 0) / max(1, r["total"] or 1))
    return out


def lg_is_ru(b) -> bool:
    return (_lg.get(int(b)) or {}).get("series") in LG_GRAM


def lg_ru_pct(x, bp) -> int:
    """Grammatika bo'limi natijasi: ≥80% bajarilgan mashqlar ulushi (%)."""
    ids = [k["id"] for k in x.get("blocks", []) if k.get("k") == "ex"]
    return round(100 * sum(1 for i in ids if bp.get(i, 0) >= 80) / len(ids)) if ids else 0


LG_VOC_EX = [k for k in LG_EX if k not in ("learn", "story", "test", "exam") and k not in LG_GS_EX] + ["test"]     # lug'at unitidagi mashqlar (13 o'yin + test; hikoya — bo'lsa)


def lg_book_work(bk, pb) -> tuple:
    """Kitobdagi jami mashqlar soni va bajarilganlarining natijalari (%): grammatika — bo'lim mashqlari; lug'at — o'yinlar, test, hikoya."""
    tot, got = 0, []
    for u, x in bk["units"].items():
        bp = pb.get(u, {})
        ids = [k["id"] for k in x.get("blocks", []) or [] if k.get("k") == "ex"] if bk["series"] in LG_GRAM             else LG_VOC_EX + (["story"] if x.get("story") else []) + (LG_GS_EX if x.get("gs") else [])
        tot += len(ids)
        got += [bp[i] for i in ids if i in bp]
    return tot, got


def lg_open(P, b, u) -> bool:
    """Unit ochiqmi: 1-unit, oldingi unit testi ≥60%, yoki bu unitda allaqachon ish qilingan."""
    if lg_is_ru(b) or (_lg.get(int(b)) or {}).get("series") == "gsb":      # hikoyalar — hammasi ochiq
        return True
    pb = P.get(b, {})
    return u == 1 or pb.get(u - 1, {}).get("test", 0) >= 60 or bool(pb.get(u))


async def lg_srs_add(uid, b, u, words, due_days=1):
    due = d_iso(today() + timedelta(days=due_days))
    for w in words:
        await db.execute("INSERT INTO lugat_srs(user_id, b, u, w, box, due) VALUES(?, ?, ?, ?, 0, ?) ON CONFLICT(user_id, b, w) DO NOTHING", uid, b, u, w, due)


@api
async def f_lugat(request, body):
    """GET — kitoblar va progress; ?b&u — unit (so'zlar + hikoya); ?b&g — bosqich imtihoni (5 unit so'zlari)."""
    uid = request["uid"]
    q = request.query
    P = await lg_prog(uid)
    if q.get("b") and q.get("g"):
        bk, g = lg_book(q["b"]), _pint(q.get("g"), "Bosqich", 5, 120)
        if g % 5:
            raise FamError("Bosqich 5, 10, … 30 bo‘ladi.")
        words = [dict(w, u=u) for u in range(g - 4, g + 1) for w in (bk["units"].get(u) or {}).get("words", [])]
        return {"b": bk["b"], "g": g, "words": words, "best": P.get(bk["b"], {}).get(g, {}).get("exam", 0),
                "ready": all(P.get(bk["b"], {}).get(u, {}).get("test", 0) >= 60 for u in range(g - 4, g + 1))}
    if q.get("b") and q.get("u"):
        b, u = int(q["b"]), int(q["u"])
        x = lg_unit(b, u)
        boxes = {r["w"]: r["box"] for r in await db.fetch("SELECT w, box FROM lugat_srs WHERE user_id=? AND b=? AND u=?", uid, b, u)}
        return {"b": b, "u": u, "title": x.get("title") or f"Unit {u}", "level": lg_book(b)["level"], "book_title": lg_book(b)["title"], "series": lg_book(b)["series"], "words": x.get("words", []), "story": x.get("story"),
                "best": P.get(b, {}).get(u, {}), "open": lg_open(P, b, u), "boxes": boxes, "n_units": len(lg_book(b)["units"]),
                "blocks": x.get("blocks"), "kind": x.get("kind"), "titles": {k: v.get("title") for k, v in lg_book(b)["units"].items()} if x.get("blocks") else None,
                "gs": x.get("gs")}
    if not _lg:
        lg_load()
    books = []
    for b, bk in sorted(_lg.items()):
        pb, units = P.get(b, {}), []
        for u in sorted(bk["units"]):
            x, bp = bk["units"][u], pb.get(u, {})
            units.append({"u": u, "title": x.get("title") or f"Unit {u}", "pic": x.get("pic") or (x["words"][0].get("pic") if x.get("words") else "") or "📘",
                          "cover": (x.get("gs") or {}).get("cover"),
                          "kind": x.get("kind"), "nex": sum(1 for k in x.get("blocks", []) if k.get("k") == "ex"),
                          "test": lg_ru_pct(x, bp) if bk["series"] in LG_GRAM else bp.get("test", 0), "n": len([k for k in bp if k not in ("test", "exam")]), "open": lg_open(P, b, u),
                          "exam": bp.get("exam") if u % 5 == 0 else None})
        passed = sum(1 for x in units if x["test"] >= 80)
        ex_tot, ex_got = lg_book_work(bk, pb)
        books.append({"b": b, "level": bk["level"], "units": units, "passed": passed, "total": len(units), "series": bk["series"], "title": bk["title"],
                      "words": sum(len(x.get("words", [])) for x in bk["units"].values()),
                      # 📊 kitob bo'yicha: necha foizi ishlangan (bajarilgan mashqlar) va qanchalik to'g'ri (eng yaxshi natijalar o'rtachasi)
                      "ex_total": ex_tot, "ex_done": len(ex_got),
                      "done_pct": (max(1, round(100 * len(ex_got) / ex_tot)) if ex_got else 0) if ex_tot else 0,
                      "acc_pct": round(sum(ex_got) / len(ex_got)) if ex_got else None})
    r = await db.fetchrow("SELECT COUNT(*) AS n, SUM(CASE WHEN box>=3 THEN 1 ELSE 0 END) AS m FROM lugat_srs WHERE user_id=?", uid)
    due = await db.fetchrow("SELECT COUNT(*) AS n FROM lugat_srs WHERE user_id=? AND due<=?", uid, d_iso(today()))
    cur = None
    for bk in books:
        nx = next((x for x in bk["units"] if x["open"] and x["test"] < 80), None)
        if nx and (cur is None or P.get(bk["b"])):
            cur = {"b": bk["b"], "u": nx["u"], "title": nx["title"]}
            if P.get(bk["b"]):
                break
    return {"books": books, "series": LG_SERIES, "srs": {"total": int((r or {}).get("n") or 0), "learned": int((r or {}).get("m") or 0), "due": int((due or {}).get("n") or 0)},
            "cur": cur, "coins": await coin_balance(uid, LG_KEY), "ex": LG_EX,
            "today": await coins_today(uid, LG_KEY, ["lugat"])}


@api
async def f_lugat_done(request, body):
    """POST {b, u, ex, score, total, wrong:[so'zlar]} — eng yaxshi natija, tangalar, xato so'zlar takrorlashga."""
    uid = request["uid"]
    b = _pint(body.get("b"), "Kitob", 1, 60)
    u = _pint(body.get("u"), "Unit", 1, 120)
    ex = str(body.get("ex") or "")
    x = lg_unit(b, u)
    ru = lg_is_ru(b)
    if ru:
        blk = next((k for k in x.get("blocks", []) if k.get("k") == "ex" and k.get("id") == ex), None)
        if not blk:
            raise FamError("Noma’lum mashq.")
    elif ex not in LG_EX:
        raise FamError("Noma’lum mashq.")
    tot = _pint(body.get("total"), "Jami", 1, 200)
    sc = _pint(body.get("score"), "Ball", 0, tot)
    pct = round(100 * sc / tot)
    old = await db.fetchrow("SELECT best, total, tries FROM lugat_prog WHERE user_id=? AND b=? AND u=? AND ex=?", uid, b, u, ex)
    old_pct = round(100 * (old["best"] or 0) / max(1, old["total"] or 1)) if old else -1
    if old:
        if pct >= old_pct:
            await db.execute("UPDATE lugat_prog SET best=?, total=?, tries=?, at=? WHERE user_id=? AND b=? AND u=? AND ex=?",
                             sc, tot, (old["tries"] or 0) + 1, now().isoformat(timespec="seconds"), uid, b, u, ex)
        else:
            await db.execute("UPDATE lugat_prog SET tries=? WHERE user_id=? AND b=? AND u=? AND ex=?", (old["tries"] or 0) + 1, uid, b, u, ex)
    else:
        await db.execute("INSERT INTO lugat_prog(user_id, b, u, ex, best, total, tries, at) VALUES(?, ?, ?, ?, ?, ?, 1, ?)",
                         uid, b, u, ex, sc, tot, now().isoformat(timespec="seconds"))
    if ru:                                           # grammatika: mashq ≥80% → +3; bo'limning hamma mashqi ≥80% → +10
        got = []
        lbl = f"{lg_name(b)}, {x.get('title') or u}"
        if pct >= 80:
            await coin(uid, LG_KEY, "lugat", f"lg:{b}:{u}:{ex}", 3, f"✍️ {blk.get('n')}-mashq: {lbl}", got)
            bp = (await lg_prog(uid)).get(b, {}).get(u, {})
            if lg_ru_pct(x, bp) >= 100:
                await coin(uid, LG_KEY, "lugat", f"lg:{b}:{u}:all", 10, f"🎯 Bo‘lim to‘liq bajarildi: {lbl}", got)
        return {"ok": True, "pct": pct, "best": max(pct, old_pct), "new_best": pct > old_pct, "coins": await coins_out(uid, LG_KEY, got)}
    names = {w["w"] for w in x["words"]} if ex != "exam" else set()
    if ex == "learn":
        await lg_srs_add(uid, b, u, [w["w"] for w in x["words"]])
    wrong = [str(w) for w in (body.get("wrong") or [])][:100]
    for w in wrong:                                  # xato so'z → ertaga takrorlashda (qutichasi 0 ga tushadi)
        uu = u
        if ex == "exam":
            uu = next((k for k in range(max(1, u - 4), u + 1) if any(y["w"] == w for y in lg_unit(b, k)["words"])), None)
        elif w not in names:
            continue
        if uu:
            await db.execute("INSERT INTO lugat_srs(user_id, b, u, w, box, due) VALUES(?, ?, ?, ?, 0, ?) ON CONFLICT(user_id, b, w) DO UPDATE SET box=0, due=excluded.due",
                             uid, b, uu, w, d_iso(today() + timedelta(days=1)))
    got = []
    lbl = f"{lg_name(b)}, {u}-unit"
    if ex == "learn":
        await coin(uid, LG_KEY, "lugat", f"lg:{b}:{u}:learn", 2, f"📖 Yangi so‘zlar: {lbl}", got)
    elif ex == "read":
        await coin(uid, LG_KEY, "lugat", f"lg:{b}:{u}:read", 2, f"📖 Hikoya o‘qildi: {lbl}", got)
    elif ex == "exam":
        if pct >= 80:
            await coin(uid, LG_KEY, "lugat", f"lg:{b}:exam:{u}", LG_COIN["exam"], f"🏆 Bosqich imtihoni: {lg_name(b)}, {u - 4}–{u}-unitlar", got)
    elif ex == "story":
        if pct >= 60:
            await coin(uid, LG_KEY, "lugat", f"lg:{b}:{u}:story", LG_COIN["story"], f"📚 Hikoya: {lbl}", got)
    elif pct >= 80:
        await coin(uid, LG_KEY, "lugat", f"lg:{b}:{u}:{ex}", LG_COIN.get(ex, 3), f"{LG_EX[ex]}: {lbl}", got)
    if ex == "test" and pct >= 80:
        P = await lg_prog(uid)
        n = len(lg_book(b)["units"])
        if n >= 20 and all(P.get(b, {}).get(k, {}).get("test", 0) >= 80 for k in range(1, n + 1)):
            await coin(uid, LG_KEY, "lugat", f"lg:{b}:book", 50, f"🎓 {lg_name(b)} to‘liq tugadi!", got)
    return {"ok": True, "pct": pct, "best": max(pct, old_pct), "new_best": pct > old_pct, "coins": await coins_out(uid, LG_KEY, got)}


@api
async def f_lugat_srs(request, body):
    """GET — bugungi takrorlash (≤20 so'z, to'liq ma'lumot bilan); POST {b, w, ok}."""
    uid = request["uid"]
    if request.method == "GET":
        rows = await db.fetch("SELECT b, u, w, box FROM lugat_srs WHERE user_id=? AND due<=? ORDER BY due, box, w", uid, d_iso(today()))
        items = []
        for r in rows[:20]:
            try:
                wd = next((w for w in lg_unit(r["b"], r["u"])["words"] if w["w"] == r["w"]), None)
            except FamError:
                wd = None
            if wd:
                items.append(dict(wd, b=r["b"], u=r["u"], box=r["box"]))
        done = int(await kv_get(f"lgsrs:{uid}:{d_iso(today())}") or 0)
        return {"items": items, "due": len(rows), "done_today": done, "goal": LG_SRS_DAY}
    b = _pint(body.get("b"), "Kitob", 1, 60)
    w = str(body.get("w") or "")
    r = await db.fetchrow("SELECT box FROM lugat_srs WHERE user_id=? AND b=? AND w=?", uid, b, w)
    if not r:
        raise FamError("So‘z takrorlash ro‘yxatida yo‘q.", 404)
    ok = bool(body.get("ok"))
    box = min(len(LG_BOX_DAYS) - 1, (r["box"] or 0) + 1) if ok else 0
    await db.execute("UPDATE lugat_srs SET box=?, due=? WHERE user_id=? AND b=? AND w=?",
                     box, d_iso(today() + timedelta(days=LG_BOX_DAYS[box] if ok else 1)), uid, b, w)
    k = f"lgsrs:{uid}:{d_iso(today())}"
    n = int(await kv_get(k) or 0) + 1
    await kv_set(k, str(n))
    got = []
    if n >= LG_SRS_DAY:
        await coin(uid, LG_KEY, "lugat", f"lgsrs:{d_iso(today())}", 2, "🔁 Lug‘at takrorlash", got)
    return {"ok": True, "box": box, "done_today": n, "coins": await coins_out(uid, LG_KEY, got)}


async def lduel_pool(a, b_) -> list:
    """Ikkalasi ham o'rgangan unitlar so'zlari (kamida 1-kitob 1–2-unit)."""
    if not _lg:
        lg_load()
    pa, pb = await lg_prog(a), await lg_prog(b_)
    units = [(b, u) for b in pa for u in pa[b] if pb.get(b, {}).get(u)] or [(b, u) for b in pa for u in pa[b]] or [(b, u) for b in pb for u in pb[b]]
    if not units and _lg:
        b0 = min(_lg)
        units = [(b0, 1), (b0, 2)]
    out, seen = [], set()
    for b, u in units:
        try:
            ws = lg_unit(b, u)["words"]
        except FamError:
            continue
        for w in ws:
            if w["w"].lower() not in seen:
                seen.add(w["w"].lower())
                out.append({**w, "pk": lg_pack(b, u)})
    return out


def lduel_qs(pool, seed) -> list:
    """Lug'at dueli: 3 xil savol aralash — so'z → o'zbekcha, ta'rif → so'z, o'zbekcha → so'z."""
    import random
    rnd = random.Random(seed)
    words = rnd.sample(pool, min(DUEL_N, len(pool)))
    qs = []
    for i, w in enumerate(words):
        kind = ("en_uz", "def", "uz_en")[i % 3]
        if kind == "en_uz":
            others = sorted({x["uz"] for x in pool if x["uz"] != w["uz"]})
            right, prompt = w["uz"], w["w"]
        else:
            others = sorted({x["w"] for x in pool if x["w"] != w["w"]})
            right, prompt = w["w"], (w.get("def") if kind == "def" and w.get("def") else w["uz"])
        opts = rnd.sample(others, min(3, len(others))) + [right]
        rnd.shuffle(opts)
        qs.append({"w": prompt, "pos": w.get("pos") or "", "opts": opts, "a": opts.index(right)})
    return qs


def _gnorm(s) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[.,!?;:\"“”()…]", "", re.sub(r"[’‘`ʼ]", "'", str(s or "").lower()))).strip()


_HDC: dict = {}


def lg_gcands(b, u) -> list:
    """Bitta grammatika bo'limidan bir bosishda javob beriladigan savollar (keshlangan).
    Variantli; yoki bitta bo'sh joyli (variantlar — shu mashqning boshqa javoblari)."""
    x = lg_unit(b, u)
    ck = (b, u, id(x))
    if ck in _HDC:
        return _HDC[ck]
    out, seen = [], set()
    for k in x.get("blocks", []) or []:
        if k.get("k") != "ex":
            continue
        # rasmli savol ham olinadi — agar matnining o'zi yetarli bo'lsa («___ onion», «One tree • two ___»)
        txt_ok = lambda i: len(re.sub(r"[^A-Za-z]", "", re.sub(r"^\s*\d+[.)]?\s+", "", i.get("q") or ""))) >= 3
        its = [i for i in k.get("items", []) if not i.get("ex") and not i.get("free") and (not i.get("pic") or txt_ok(i)) and len(i.get("a") or []) == 1 and i["a"][0]]
        answers = sorted({i["a"][0][0] for i in its if len(i["a"][0][0]) <= 28})
        for i in its:
            acc = {_gnorm(v) for v in i["a"][0]}
            opts = i.get("opts") or k.get("opts") or (k.get("right") if k.get("type") == "match" else None)
            q = re.sub(r"^\s*\d+[.)]?\s+", "", i.get("q") or "")
            if opts and 2 <= len(opts) <= 4 and sum(1 for o in opts if _gnorm(o) in acc) == 1:
                cand = {"w": q, "opts": [str(o) for o in opts], "right": next(str(o) for o in opts if _gnorm(o) in acc)}
            elif not opts and k.get("type") == "fill" and len(re.findall(r"_{2,}", q)) == 1 and len(i["a"][0][0]) <= 28:
                oth = [v for v in answers if _gnorm(v) not in acc]
                if not oth:                       # a / an kabi 2 xil javobli mashqlar ham — 2 variantli savol
                    continue
                cand = {"w": q, "others": oth, "right": i["a"][0][0]}
            else:
                continue
            if len(q) > 160 or q.lower() in seen:
                continue
            seen.add(q.lower())
            out.append(cand)
    _HDC[ck] = out
    return out


async def gduel_pool(a, b_) -> list:
    """⚔️ Grammatika dueli savollari: ikkalasi ham ishlagan grammatika bo'limlari (bo'lmasa — birinchi kitobning 1–3-bo'limi)."""
    if not _lg:
        lg_load()
    gb = sorted(b for b, x in _lg.items() if x["series"] in LG_GRAM)
    pa, pb = await lg_prog(a), await lg_prog(b_)
    units = [(b, u) for b in gb for u in pa.get(b, {}) if pb.get(b, {}).get(u)] or [(b, u) for b in gb for u in pa.get(b, {})] \
        or [(b, u) for b in gb for u in pb.get(b, {})] or [(gb[0], u) for u in (1, 2, 3)] if gb else []
    out, seen = [], set()
    for b, u in units:
        try:
            cs = lg_gcands(b, u)
        except FamError:
            continue
        for c in cs:
            if c["w"].lower() not in seen:
                seen.add(c["w"].lower())
                out.append(c)
    return out


def gduel_qs(pool, seed, n=DUEL_N) -> list:
    import random
    rnd = random.Random(seed)
    qs = []
    for c in rnd.sample(pool, min(n, len(pool))):
        opts = list(c["opts"]) if c.get("opts") else rnd.sample(c["others"], min(3, len(c["others"]))) + [c["right"]]
        rnd.shuffle(opts)
        qs.append({"w": re.sub(r"_{2,}", "_____", c["w"]), "pos": "", "opts": opts, "a": opts.index(c["right"]),
                   **{k: c[k] for k in ("ref", "src") if c.get(k)}})
    return qs


@api
async def f_lduel(request, body):
    """⚔️ Lug‘at dueli — so'z duelining o'zi, savollar ikkalangiz o'rgangan unitlardan. ?g=1 / {g:1} — grammatika dueli (Round-Up, Grammarway)."""
    uid = request["uid"]
    sp = duel_opp(uid, request.query.get("vs") or body.get("vs"))
    if not sp:
        raise FamError("Duel uchun yana bir a’zo ilovada bo‘lishi kerak.")
    gram = bool(request.query.get("g") or body.get("g"))

    async def mk(seed, mode):
        if gram:
            pool = await gduel_pool(uid, sp)
            if len(pool) < 5:
                raise FamError("Duel uchun grammatika mashqlari hali yetarli emas.")
            return gduel_qs(pool, seed)
        pool = await lduel_pool(uid, sp)
        if len(pool) < 5:
            raise FamError("Duel uchun so‘zlar hali yetarli emas.")
        return lduel_qs(pool, seed)
    return await duel_api(request, body, uid, sp, "gr:all" if gram else "lg:eew", "gr:%" if gram else "lg:%", mk)


@api
async def f_kurs_duel(request, body):
    uid = request["uid"]
    key = request.query.get("c") or str(body.get("c") or "")
    c = kurs_get(key)
    if not await kurs_enr(uid, key):
        raise FamError("Avval kursga yoziling.", 403)
    sp = duel_opp(uid, request.query.get("vs") or body.get("vs"))
    if not sp or not await kurs_enr(sp, key):
        raise FamError(f"Duel uchun {member_name(sp) if sp else 'raqibingiz'} ham kursga yozilishi kerak.")

    async def mk(seed, mode):
        pool = await duel_pool(c, key, uid, sp)
        if len(pool) < 5:
            raise FamError("Duel uchun so‘zlar hali yetarli emas.")
        return duel_make_qs(pool, seed)
    return await duel_api(request, body, uid, sp, key, key, mk)


def bduel_qs(qz: dict, seed: int, n=DUEL_N) -> list:
    """Kitob testidan duel savollari: faqat bitta variantli va To‘g‘ri/Noto‘g‘ri (bir bosishda javob)."""
    import random
    rnd = random.Random(seed)
    pool = []
    for q in qz["questions"]:
        if q["kind"] == "single" and q.get("options"):
            opts = list(q["options"])
            right = opts[q["correct"][0]]
            rnd.shuffle(opts)
            pool.append({"w": q["prompt"], "pos": "", "opts": opts, "a": opts.index(right)})
        elif q["kind"] == "tf":
            pool.append({"w": q["prompt"], "pos": "", "opts": ["✅ To‘g‘ri", "❌ Noto‘g‘ri"], "a": 0 if q["correct"] else 1})
    rnd.shuffle(pool)
    return pool[:n]


@api
async def f_bduel(request, body):
    """⚔️ Kitob testi bo'yicha duel — so'z duelining o'zi (jonli / kim birinchi / chaqiruv)."""
    uid = request["uid"]
    sp = duel_opp(uid, request.query.get("vs") or body.get("vs"))
    if not sp:
        raise FamError("Duel uchun yana bir a’zo ilovada bo‘lishi kerak.")
    title = ""
    key = "bk:%"
    bi = request.query.get("b") if request.method == "GET" else body.get("b")
    if request.method == "POST" and str(body.get("action") or "") == "invite":
        qz = bq_get(bi)
        title = qz["book_title"]
        key = "bk:" + title
        if len(bduel_qs(qz, 1)) < 5:
            raise FamError("Bu kitob testida duel uchun savol yetarli emas.")

    async def mk(seed, mode):
        return bduel_qs(bq_get(bi), seed)
    if request.method == "GET" and not request.query.get("m") and not request.query.get("lite"):
        x = await duel_api(request, body, uid, sp, key, "bk:%", mk)
        both = {}
        for u in (uid, sp):
            for r in await db.fetch("SELECT title, status FROM books WHERE user_id=?", u):
                both.setdefault(bq_key(r["title"]), set()).add((u, r["status"]))
        items = []
        for i, qz in enumerate(bq_load()):
            k = bq_key(qz["book_title"])
            who = {u for kk, v in both.items() if kk == k or (len(k) > 5 and (k in kk or kk in k)) for (u, st) in v if st == "done"}
            n = len(bduel_qs(qz, 1))
            if n >= 5:
                items.append({"b": i, "title": qz["book_title"], "author": qz.get("book_author") or "", "n": n, "both": len(who) == 2, "me": uid in who, "sp": sp in who})
        items.sort(key=lambda x: (not x["both"], not (x["me"] or x["sp"]), x["title"]))
        x["books"] = items
        return x
    return await duel_api(request, body, uid, sp, key, "bk:%", mk, title)


# ---------------------------- ⚔️ Duel markazi: kim bilan · nimadan (manba → darslik → unit / mavzu) · qaysi o'yin · qanday ----------------------------
# Qoida: tanlash mumkin bo'lgan qism — RAQIB ≥50% ishlagan unit / kun. 🟢 ikkalasi ham o'tgan · 🟡 faqat raqib o'tgan · 🔒 raqib hali yetmagan.
HD_SRC = {"kurs": "🎓 IELTS kurs", "lugat": "📖 Darsliklar", "gram": "🧩 Grammatika", "book": "📚 Kitob testi", "mix": "🎲 Umumiy"}
HD_GAME = {"meaning": "🔤 Ma’nosini top", "uz_en": "📝 So‘zni top", "listen": "🎧 Eshitib top", "pic": "🖼 Rasmga qarab", "def": "📖 Ta’rifdan top",
           "fill": "✍️ Gapni to‘ldir", "col": "🧩 Birikmalar", "syn": "🔁 Sinonim · antonim", "fam": "🌳 So‘z oilasi", "tf": "✅ To‘g‘rimi, xatomi?",
           "spell": "🔤 To‘g‘ri yozilishi", "gram": "🧩 Grammatika", "mix": "🎮 Aralash o‘yinlar"}
HD_WORD_GAMES = ["meaning", "uz_en", "listen", "pic", "def", "fill", "col", "syn", "fam", "tf", "spell"]      # 🎮 «Aralash»da navbatma-navbat
HD_POS_UZ = {"n": "ot", "v": "fe’l", "adj": "sifat", "adv": "ravish", "prep": "predlog", "phr": "ibora"}
HD_LV = {"easy": ("🙂 Oson", 13.0, 8.0), "mid": ("⚖️ O‘rta", 10.0, 6.0), "hard": ("🔥 Qiyin", 6.0, 4.0)}   # (nomi, jonli: 1 savol s, chaqiruv: 1 savolga s)
HD_NS = (5, 10, 15, 20)
HD_PASS = 50                                         # unit / kun «o'tilgan» — shu foizdan
HD_SER = {"eew": "4000 EEW", "evu": "Vocabulary in Use", "ru": "Round-Up", "gw": "Grammarway", "dst": "Destination", "col": "Collocations",
          "ivo": "IELTS Vocabulary", "mf": "Mindset", "gsb": "Storybooks"}
LG_SKIP = re.compile(r"^\s*(review|revision|test\b|pre-test|progress test|practice test|english in use)", re.I)
# Mavzular: bir nechta kitobdagi bir xil mavzuli unitlar birlashadi. kind: g — grammatika savollari, w — so'zlar
HD_TOPICS = [
    ("be", "To be · There is · Have got", "g", r"\bto be\b|verb .to be|there is|have got"),
    ("pres_s", "Present Simple", "g", r"present simple|simple present|present forms|present time"),
    ("pres_c", "Present Continuous", "g", r"present continuous|present forms|present time"),
    ("past_s", "Past Simple · Used to", "g", r"past simple|simple past|past tense|past forms|past time|used to"),
    ("past_c", "Past Continuous", "g", r"past continuous|past forms|past time"),
    ("perf", "Present Perfect", "g", r"present perfect"),
    ("pastp", "Past Perfect", "g", r"past perfect"),
    ("fut", "Kelasi zamon: will · going to", "g", r"future|\bwill\b|going to"),
    ("tense", "Zamonlar — takror", "g", r"tense"),
    ("modal", "Modal fe’llar", "g", r"modal|\bcan\b|\bmust"),
    ("pass", "Passive · Causative", "g", r"passive|causative|have something done"),
    ("cond", "Shart gaplar · Wishes", "g", r"conditional|wish|unreal"),
    ("rep", "Ko‘chirma gap (Reported speech)", "g", r"reported|reporting"),
    ("rel", "Relative clauses · Clauses", "g", r"relative|clauses"),
    ("art", "Artikllar: a · an · the", "g", r"article|\ba - an\b"),
    ("noun", "Otlar: ko‘plik, sanaladigan", "g", r"plural|countable|\bnouns?\b"),
    ("quant", "Miqdor: some/any · much/many", "g", r"\bsome\b|\bany\b|\bmuch\b|\bmany\b|quantity|a lot of|\blittle\b"),
    ("pron", "Olmoshlar va egalik", "g", r"pronoun|possess|demonstrative|this - th|whose|determiner"),
    ("adj", "Sifat · ravish · qiyoslash", "g", r"adjective|adverb|comparison|comparative|superlative"),
    ("prep", "Predloglar", "g", r"preposition"),
    ("quest", "So‘roq gaplar · Question tags", "g", r"question"),
    ("inf", "Infinitive · -ing shakli", "g", r"infinitive|-ing\b|gerund|participle"),
    ("imp", "Buyruq mayli (Imperative)", "g", r"imperative"),
    ("link", "Bog‘lovchilar: so/such · too/enough · both/neither", "g", r"linking|connective|\bboth\b|neither|so and such|too and enough|too ?[-/] ?enou"),
    ("inv", "Inversiya va urg‘u", "g", r"inversion|emphatic|emphasis"),
    ("v_fam", "Oila va munosabatlar", "w", r"famil|relationship|friend|marriage|ages and stages|birth"),
    ("v_ppl", "Odamlar: ko‘rinish va xarakter", "w", r"appearance|character|personality|describing people|^people"),
    ("v_hea", "Sog‘liq va tana", "w", r"health|illness|medic|\bbody\b|fitness|injur|disease"),
    ("v_food", "Ovqat va oshxona", "w", r"\bfood|eating|cooking|kitchen|dining|restaurant|\bdrinks?\b|recipe|\btaste"),
    ("v_home", "Uy-joy", "w", r"\bhomes?\b|\bhouses?\b|\brooms?\b|\bflats?\b|building"),
    ("v_trav", "Sayohat va transport", "w", r"travel|transport|holiday|touris|hotel|\broad\b|commut|coming and going|traffic"),
    ("v_work", "Ish va biznes", "w", r"\bwork|\bjobs?\b|career|business|employ|\boffice|industr|earning|profession"),
    ("v_edu", "Ta’lim", "w", r"school|universit|educat|\bstudy|learning|\bexams?\b|student"),
    ("v_mon", "Pul, xarid, iqtisod", "w", r"money|shopping|\bshops\b|buying|financ|econom|consum|\bsales\b|advertis|marketing"),
    ("v_nat", "Tabiat, ob-havo, ekologiya", "w", r"weather|climate|natur|environment|countryside|animal|pollution|universe|ecolog|\bthe land\b"),
    ("v_leis", "Sport, hobbi, dam olish", "w", r"sport|hobb|leisure|free time|\bgames\b|pastime|entertain"),
    ("v_med", "OAV va texnologiya", "w", r"media|\bnews|internet|computer|technolog|television|\bpress\b|communicat|\bphone|science|invention"),
    ("v_law", "Jinoyat va qonun", "w", r"crime|\blaws?\b|police|justice|punish|criminal"),
    ("v_clo", "Kiyim va moda", "w", r"cloth|fashion|cosmetic"),
    ("v_feel", "Hissiyotlar", "w", r"feeling|emotion|laughing|reaction"),
    ("v_town", "Shahar va qishloq", "w", r"\btowns?\b|\bcit(y|ies)\b|urban|rural|\bplaces\b|country life"),
    ("v_cult", "San’at va madaniyat", "w", r"\barts?\b|music|\bfilms?\b|cinema|\bbooks\b|culture|festival|tradition|\bcustoms\b|theatre|literature|histor"),
    ("v_glob", "Siyosat va global muammolar", "w", r"politic|war and peace|global problem|social issue|\bpower\b"),
]
HD_TOP = {t[0]: t for t in HD_TOPICS}
ELO0 = 1000
_HDX: dict = {}


def lg_bname(b) -> str:
    """Darslikning qisqa nomi: «Round-Up 1», «Vocabulary in Use · Elementary», «4000 EEW 2»."""
    bk = _lg.get(int(b)) or {}
    se, t = bk.get("series") or "", bk.get("title") or f"{b}-kitob"
    if se == "eew":
        return f"4000 EEW {b}"
    s_ = HD_SER.get(se, "")
    return t if not s_ or s_.split()[0].lower() in t.lower() else f"{s_} · {t}"


def lg_upct(b, u, P) -> int:
    """Unit natijasi — darslik sahifasidagi raqam bilan bir xil: grammatika — ≥80% bajarilgan mashqlar ulushi, lug'at — unit testi."""
    bk = _lg.get(b) or {}
    x = (bk.get("units") or {}).get(u)
    if not x:
        return 0
    bp = P.get(b, {}).get(u, {})
    return lg_ru_pct(x, bp) if bk.get("series") in LG_GRAM else int(bp.get("test", 0) or 0)


def hd_index() -> dict:
    """Barcha unitlar: {(b,u): (nomi, so'z bormi, grammatika bormi)} va mavzu → unitlar. Fayllar o'zgarmaguncha keshlanadi (og'ir — oqimda chaqiriladi)."""
    if not _lg:
        lg_load()
    key = tuple((b, id(bk["units"])) for b, bk in sorted(_lg.items()))
    if _HDX.get("key") == key:
        return _HDX
    units, tops = {}, {}
    for b, bk in sorted(_lg.items()):
        gram = bk["series"] in LG_GRAM
        for u, x in sorted(bk["units"].items()):
            hw = sum(1 for w in x.get("words", []) or [] if w.get("w") and w.get("uz")) >= 4
            try:
                hg = gram and len(lg_gcands(b, u)) >= 2
            except Exception:
                hg = False
            if not (hw or hg):
                continue
            t = re.sub(r"\s+", " ", x.get("title") or f"Unit {u}").strip()
            units[(b, u)] = (t, hw, hg)
            if LG_SKIP.match(t) or bk["series"] in ("eew", "gsb"):      # 4000 EEW / Storybooks unitlari — hikoya nomlari, mavzu emas
                continue
            tl = t.lower()
            for k, _lab, kind, rx in HD_TOPICS:
                if (hw if kind == "w" else hg) and re.search(rx, tl):
                    tops.setdefault(k, []).append((b, u))
    _HDX.clear()
    _HDX.update(key=key, units=units, topics=tops)
    return _HDX


def _rng_lab(xs) -> str:
    """[1,2,3,5] → «1–3, 5»."""
    xs, out, i = sorted(set(xs)), [], 0
    while i < len(xs):
        j = i
        while j + 1 < len(xs) and xs[j + 1] == xs[j] + 1:
            j += 1
        out.append(str(xs[i]) if i == j else f"{xs[i]}–{xs[j]}")
        i = j + 1
    return ", ".join(out)


async def hd_kurs(uid, sp):
    """IELTS kurs (raqib yoki o'zi yozilgan) — (kalit, kurs)."""
    if not _kurs:
        kurs_load()
    for key in list(_kurs):
        if await kurs_enr(sp, key) or await kurs_enr(uid, key):
            return key, _kurs[key]
    return None, None


async def kurs_dpct(uid, key, c) -> dict:
    """{kun: bajarilgan bloklar %}"""
    prog = await kurs_prog(uid, key)
    out = {}
    for n in c["days"]:
        bl = _day_blocks(c, n)
        if bl:
            out[n] = round(100 * sum(1 for b in bl if b in prog.get(n, {})) / len(bl))
    return out


def kurs_day_words(c, n) -> list:
    t = (c["days"].get(n) or {}).get("title") or ""
    out = []
    for bl in (c["days"].get(n) or {}).get("blocks", []):
        for w in bl.get("words") if isinstance(bl.get("words"), list) else []:
            if isinstance(w, dict) and w.get("w") and w.get("uz"):
                out.append({"w": w["w"], "uz": w["uz"], "pos": w.get("pos") or "", "def": w.get("def") or "", "ex": w.get("ex") or "",
                            "exf": w.get("exf") or "", "src": f"🎓 {n}-kun" + (f": {t[:40]}" if t else ""), "ref": f"k:{n}", "pk": f"w{(n - 1) // 7 + 1:02d}"})
    return out


def hd_ref_label(rk) -> str:
    try:
        if rk.startswith("k:"):
            n = int(rk[2:])
            c = next(iter(_kurs.values()), None)
            t = ((c or {}).get("days", {}).get(n) or {}).get("title") or ""
            return f"🎓 IELTS · {n}-kun" + (f": {t}" if t else "")
        b, u = (int(v) for v in rk.split(":"))
        x = ((_lg.get(b) or {}).get("units") or {}).get(u) or {}
        return f"{lg_bname(b)} · {x.get('title') or f'{u}-unit'}"
    except (ValueError, TypeError):
        return rk


def hd_words(units) -> list:
    """Tanlangan unitlarning so'zlari: [{w, uz, def, ex, exf, src, ref}]."""
    out, seen = [], set()
    for b, u in units:
        try:
            x = lg_unit(b, u)
        except FamError:
            continue
        src = f"{lg_bname(b)} · {(x.get('title') or f'{u}-unit')[:40]}"
        for w in x.get("words", []) or []:
            if w.get("w") and w.get("uz") and w["w"].lower() not in seen:
                seen.add(w["w"].lower())
                out.append({"w": w["w"], "uz": w["uz"], "pos": w.get("pos") or "", "def": w.get("def") or "", "ex": w.get("ex") or "",
                            "exf": w.get("exf") or "", "src": src, "ref": f"{b}:{u}", "pk": lg_pack(b, u),
                            **{k: w[k] for k in ("pic", "syn", "ant", "col", "colf", "fam", "bad") if w.get(k)}})
    return out


def hd_gram(units) -> list:
    out, seen = [], set()
    for b, u in units:
        try:
            cs = lg_gcands(b, u)
            x = lg_unit(b, u)
        except FamError:
            continue
        src = f"{lg_bname(b)} · {(x.get('title') or f'{u}-unit')[:40]}"
        for c in cs:
            if c["w"].lower() not in seen:
                seen.add(c["w"].lower())
                out.append({**c, "src": src, "ref": f"{b}:{u}"})
    return out


async def hd_words_old(src, uid, sp) -> list:
    """🎲 Umumiy duel uchun so'zlar: kurs va darsliklar (ikkalasi o'rgangan qismlar)."""
    out = []
    if src in ("kurs", "mix"):
        for key in list(_kurs):
            if await kurs_enr(uid, key) and await kurs_enr(sp, key):
                try:
                    out += [{**w, "src": "🎓 IELTS kurs"} for w in await duel_pool(kurs_get(key), key, uid, sp)]
                except Exception:
                    log.exception("hduel kurs")
                break
    if src in ("lugat", "mix"):
        try:
            out += [{"w": w["w"], "uz": w["uz"], "def": w.get("def") or "", "ex": w.get("ex") or "", "exf": w.get("exf") or "", "src": "📖 Darslik", "pk": w.get("pk") or "",
                     **{k: w[k] for k in ("pic", "syn", "ant", "col", "colf", "fam", "bad") if w.get(k)}}
                    for w in await lduel_pool(uid, sp) if w.get("w") and w.get("uz")]
        except Exception:
            log.exception("hduel lugat")
    return out


def hd_story_qs(units, rnd) -> list:
    """📖 Storybooks unitlari: hikoyani tushunish savollari (4 variantli) — duelga qo'shimcha."""
    out = []
    for b, u in units:
        try:
            x = lg_unit(b, u)
        except FamError:
            continue
        for q in (x.get("gs") or {}).get("qa") or []:
            o = list(q.get("o") or [])
            if len(o) != 4 or not isinstance(q.get("a"), int) or not 0 <= q["a"] < 4:
                continue
            right = o[q["a"]]
            rnd.shuffle(o)
            out.append({"w": q["q"], "pos": "", "opts": o, "a": o.index(right), "kind": "book", "tag": f"📖 {x.get('title') or ''}"[:60],
                        "ref": f"{b}:{u}", "src": f"{lg_bname(b)} · {x.get('title') or ''}"[:60]})
    return out


def _hd_missp(word, rnd) -> list:
    """🔤 «To'g'ri yozilishi» uchun 3 ta ishonarli xato yozilish (harflar o'rni, qo'sh harf, tushib qolgan harf, unli almashishi)."""
    w0, vow, outs = word.lower(), "aeiou", set()
    for _ in range(60):
        if len(outs) >= 3:
            break
        s, k, opn = list(w0), rnd.randrange(len(w0)), rnd.randrange(4)
        if opn == 0 and k < len(s) - 1 and s[k] != s[k + 1]:
            s[k], s[k + 1] = s[k + 1], s[k]
        elif opn == 1 and s[k].isalpha():
            s.insert(k, s[k])
        elif opn == 2 and len(s) > 4:
            del s[k]
        elif opn == 3 and s[k] in vow:
            s[k] = rnd.choice([c for c in vow if c != s[k]])
        else:
            continue
        m = "".join(s)
        if m != w0:
            outs.add(m)
    return list(outs)


def _hd_fam(w) -> list:
    """«decision (n) · decisive (adj)» → [(shakl, so'z turkumi)]"""
    out = []
    for part in str(w.get("fam") or "").split("·"):
        m = re.match(r"^\s*(.+?)\s*\((\w+)\.?\)\s*$", part)
        if m and m.group(1).lower() != str(w.get("w") or "").lower():
            out.append((m.group(1).strip(), m.group(2)))
    return out


def hd_word_q(rnd, w, pool, game):
    """Bitta so'z savoli (unitdagi mashq turlari): meaning · uz_en · listen · pic · def · fill · col · syn · fam · tf · spell.
    Kerakli ma'lumot bo'lmasa — None (chaqiruvchi «ma'nosini top»ga o'tadi)."""
    ex = {k: w[k] for k in ("ref", "src", "pk") if w.get(k)}
    words_ = lambda: sorted({x["w"] for x in pool if x["w"].lower() != w["w"].lower()})

    def ch(prompt, right, others, kind, tag, **more):
        others = [o for o in dict.fromkeys(others) if o and o.lower() != str(right).lower()]
        if len(others) < 3:
            return None
        opts = rnd.sample(others, 3) + [right]
        rnd.shuffle(opts)
        return {"w": prompt, "pos": "", "opts": opts, "a": opts.index(right), "kind": kind, "tag": f"{tag} · {w['src']}", **more, **ex}
    if game == "uz_en":
        q = ch(w["uz"], w["w"], words_(), "uz_en", "📝 Inglizchasi qaysi?")
        if q:
            return q
    if game == "pic" and w.get("pic"):
        q = ch(w["pic"], w["w"], words_(), "pic", "🖼 Rasmga mos so‘z")
        if q:
            return q
    if game == "def" and w.get("def"):
        q = ch(w["def"], w["w"], words_(), "def", "📖 Ta’rifga mos so‘z")
        if q:
            return q
    if game == "syn" and (w.get("syn") or w.get("ant")):
        use_ant = bool(w.get("ant")) and (not w.get("syn") or rnd.random() < 0.4)
        right = rnd.choice(w["ant"] if use_ant else w["syn"])
        bad = {x.lower() for x in (w.get("syn") or []) + (w.get("ant") or [])}
        q = ch(w["w"], right, [o for o in words_() if o.lower() not in bad], "syn", "🔁 Antonimi (zid ma’nolisi) qaysi?" if use_ant else "🔁 Sinonimi (ma’nodoshi) qaysi?")
        if q:
            return q
    if game == "col" and w.get("col"):
        f = w.get("colf") or w["w"]
        if f.lower() in w["col"].lower():
            i = w["col"].lower().index(f.lower())
            q = ch(w["col"][:i] + "_____" + w["col"][i + len(f):], w["col"][i:i + len(f)], words_(), "col", "🧩 Birikmaga mos so‘z")
            if q:
                return q
    if game == "fam":
        fs = _hd_fam(w)
        if fs:
            f, p = rnd.choice(fs)
            pool_f = [x for o in pool if o is not w for x, _ in _hd_fam(o)] + words_()
            q = ch(f"{w['w']} → {HD_POS_UZ.get(p, p)}", f, [x for x, _ in fs if x != f] + pool_f, "fam", f"🌳 {HD_POS_UZ.get(p, p).capitalize()} shakli qaysi?")
            if q:
                return q
    if game == "tf" and w.get("ex"):
        bad = bool(w.get("bad")) and rnd.random() < 0.5
        opts = ["✅ To‘g‘ri", "❌ Noto‘g‘ri"]
        return {"w": w["bad"] if bad else w["ex"], "pos": "", "opts": opts, "a": 1 if bad else 0, "kind": "tf",
                "tag": f"✅ «{w['w']}» to‘g‘ri ishlatilganmi? · {w['src']}", **ex}
    if game == "spell" and re.fullmatch(r"[A-Za-z]{4,14}", w["w"]):
        ms = _hd_missp(w["w"], rnd)
        if len(ms) >= 3:
            opts = ms[:3] + [w["w"].lower()]
            rnd.shuffle(opts)
            return {"w": w["uz"], "pos": "", "opts": opts, "a": opts.index(w["w"].lower()), "kind": "spell", "tag": f"🔤 To‘g‘ri yozilishi qaysi? · {w['src']}", **ex}
    if game == "fill" and w.get("ex") and w.get("exf") and w["exf"] in w["ex"]:
        others = sorted({x["exf"] for x in pool if x.get("exf") and x["exf"] != w["exf"]}) or sorted({x["w"] for x in pool if x["w"] != w["w"]})
        if len(others) >= 3:
            opts = rnd.sample(others, 3) + [w["exf"]]
            rnd.shuffle(opts)
            return {"w": w["ex"].replace(w["exf"], "_____", 1), "pos": "", "opts": opts, "a": opts.index(w["exf"]), "kind": "fill",
                    "tag": f"✍️ Gapni to‘ldir · {w['src']}", **ex}
    if game == "listen":
        others = sorted({x["w"] for x in pool if x["w"] != w["w"]})
        if len(others) >= 3:
            opts = rnd.sample(others, 3) + [w["w"]]
            rnd.shuffle(opts)
            return {"w": "🎧 Tinglang va toping", "pos": "", "opts": opts, "a": opts.index(w["w"]), "kind": "listen", "say": w["w"],
                    "alt": w.get("uz") or "", "tag": f"🎧 Eshitib top · {w['src']}", **ex}
    others = sorted({x["uz"] for x in pool if x["uz"] != w["uz"]})
    if len(others) < 3:
        return None
    opts = rnd.sample(others, 3) + [w["uz"]]
    rnd.shuffle(opts)
    return {"w": w["w"], "pos": w.get("pos") or "", "opts": opts, "a": opts.index(w["uz"]), "kind": "meaning", "tag": f"🔤 Ma’nosini top · {w['src']}", **ex}


def hd_level(qs, lv, rnd) -> list:
    """🙂 Oson — 3 ta variant (bitta noto'g'ri olib tashlanadi); o'rta va qiyin — hammasi (qiyinda vaqt qisqa)."""
    if lv != "easy":
        return qs
    for q in qs:
        if len(q["opts"]) > 3:
            drop = rnd.choice([i for i in range(len(q["opts"])) if i != q["a"]])
            q["opts"] = [o for i, o in enumerate(q["opts"]) if i != drop]
            q["a"] -= 1 if drop < q["a"] else 0
    return qs


async def hd_make(src, game, uid, sp, seed, book=None, scope=None, n=DUEL_N, lv="mid") -> list:
    import random
    rnd = random.Random(seed)
    if src == "book":
        qs = [{**q, "kind": "book", "tag": "📚 Kitob testi"} for q in bduel_qs(bq_get(book), seed, n)]
        return hd_level(qs, lv, rnd)
    if scope:                                       # 🎯 tanlangan unitlar / kunlar / mavzu
        if scope["kind"] == "g":
            qs = [{**q, "kind": "gram", "tag": f"🧩 {q.get('src') or 'Grammatika'}"} for q in gduel_qs(hd_gram(scope["units"]), seed, n)]
            return hd_level(qs, lv, rnd)
        words = hd_words(scope["units"]) if scope["kind"] == "w" else [w for d_ in scope["days"] for w in kurs_day_words(scope["c"], d_)]
        extra = hd_story_qs(scope["units"], rnd) if scope["kind"] == "w" else []
    elif src == "gram" or (game == "gram" and src != "mix"):
        return hd_level([{**q, "kind": "gram", "tag": "🧩 Grammatika"} for q in gduel_qs(await gduel_pool(uid, sp), seed, n)], lv, rnd)
    else:
        words = await hd_words_old(src, uid, sp)
        extra = []                      # umumiy duel: grammatika va kitob savollari ham aralashadi
        if src == "mix":
            try:
                extra += [{**q, "kind": "gram", "tag": "🧩 Grammatika"} for q in gduel_qs(await gduel_pool(uid, sp), seed, n)]
            except Exception:
                pass
            try:
                books = [qz for qz in bq_load() if len(bduel_qs(qz, 1)) >= 5]
                if books:
                    qz = rnd.choice(books)
                    extra += [{**q, "kind": "book", "tag": f"📚 {qz['book_title']}"} for q in bduel_qs(qz, seed, n)]
            except Exception:
                pass
    games = HD_WORD_GAMES if game in ("mix", "gram") else [game]
    qs = []
    # so'zlar unitlar bo'yicha teng taqsimlanadi (bitta katta unit boshqalarini «yutib» yubormasin)
    by: dict = {}
    for w in words:
        by.setdefault(w.get("ref") or "", []).append(w)
    for v in by.values():
        rnd.shuffle(v)
    keys = sorted(by)
    rnd.shuffle(keys)
    pool = []
    while any(by[k] for k in keys):
        for k in keys:
            if by[k]:
                pool.append(by[k].pop())
    for i, w in enumerate(pool):
        if len(qs) >= n:
            break
        q = hd_word_q(rnd, w, words, games[i % len(games)]) or hd_word_q(rnd, w, words, "meaning")
        if q:
            qs.append(q)
    if extra:
        k = min(len(extra), n // (3 if scope else 2) if qs else n)       # hikoya savollari — duelning uchdan biri
        qs = rnd.sample(qs, min(len(qs), n - k)) + rnd.sample(extra, k)
    rnd.shuffle(qs)
    return hd_level(qs[:n], lv, rnd)


def _ints(v, lim=60) -> list:
    return [int(x) for x in re.findall(r"\d+", str(v or ""))][:lim]


def _bus(v, lim=60) -> list:
    """«11:5,11:6» → [(11,5),(11,6)]"""
    return [(int(a), int(b)) for a, b in re.findall(r"(\d+):(\d+)", str(v or ""))][:lim]


async def hd_warn(sp, scope) -> dict:
    """Raqib (taklif qabul qiluvchi) 50% dan kam ishlagan qismlar: {"n", "all", "names"} yoki None."""
    if not scope:
        return None
    low = []
    if scope["kind"] == "kurs":
        key = next((k for k, c in _kurs.items() if c is scope["c"]), None)
        op_ = await kurs_dpct(sp, key, scope["c"]) if key else {}
        low = [(f"{n}-kun", op_.get(n, 0)) for n in scope["days"] if op_.get(n, 0) < HD_PASS]
        tot = len(scope["days"])
    else:
        Po = await lg_prog(sp)
        X = await asyncio.to_thread(hd_index)
        low = [(f"{lg_bname(b)} · {X['units'].get((b, u), (f'{u}-unit',))[0]}", lg_upct(b, u, Po)) for b, u in scope["units"] if lg_upct(b, u, Po) < HD_PASS]
        tot = len(scope["units"])
    if not low:
        return None
    return {"n": len(low), "all": tot, "names": [f"{t} ({p}%)" for t, p in low[:3]], "pass": HD_PASS}


async def hd_scope(src, uid, sp, us, tp, ds):
    """Tanlangan qism → (scope, nomi). Istalgan kitob / unit / kun / mavzu tanlanadi (kim o'tgani faqat rang bilan ko'rsatiladi);
    hech narsa tanlanmasa — kamida bittangiz o'tgan qismlar."""
    if src == "kurs":
        key, c = await hd_kurs(uid, sp)
        if not c:
            raise FamError("IELTS kursiga hali hech kim yozilmagan.")
        days = [n for n in _ints(ds) if n in c["days"]]
        if not days:
            om, op_ = await kurs_dpct(uid, key, c), await kurs_dpct(sp, key, c)
            days = [n for n in sorted(c["days"]) if max(om.get(n, 0), op_.get(n, 0)) >= HD_PASS and len(kurs_day_words(c, n)) >= 4]
            if not days:
                raise FamError("Hali birorta kun o‘tilmagan — kunni pastdan tanlang.")
        if not ds:
            lab = "o‘tilgan hamma kunlar"
        elif len(days) == 1:
            lab = f"{days[0]}-kun: {(c['days'][days[0]].get('title') or '')[:50]}"
        else:
            lab = f"{_rng_lab(days)}-kun"
        return {"kind": "kurs", "c": c, "days": days}, f"🎓 IELTS · {lab}"
    if src not in ("lugat", "gram"):
        return None, ""
    kind = "g" if src == "gram" else "w"
    X = await asyncio.to_thread(hd_index)
    ok_ = lambda b, u: (b, u) in X["units"] and X["units"][(b, u)][2 if kind == "g" else 1]
    Pm, Po = await lg_prog(uid), await lg_prog(sp)
    seen = lambda b, u: max(lg_upct(b, u, Pm), lg_upct(b, u, Po)) >= HD_PASS
    if tp:
        t = HD_TOP.get(tp)
        if not t or t[2] != kind or not X["topics"].get(tp):
            raise FamError("Mavzu topilmadi.")
        allu = X["topics"][tp]
        units = [k for k in allu if seen(*k)] or allu           # avval o'tilganlari; hech biri o'tilmagan bo'lsa — hammasi
        return {"kind": kind, "units": units}, f"🏷 {t[1]}"
    units = [k for k in _bus(us) if ok_(*k)]
    if _bus(us) and not units:
        raise FamError("Bu unitda duel uchun savol yo‘q — boshqa unitni tanlang.")
    if units:
        bs = sorted({b for b, _ in units})
        if len(units) == 1:
            lab = f"{lg_bname(bs[0])} · {X['units'][units[0]][0]}"
        elif len(bs) == 1:
            lab = f"{lg_bname(bs[0])} · {_rng_lab([u for _, u in units])}-unit"
        else:
            lab = f"{len(units)} ta unit · {len(bs)} ta darslik"
        return {"kind": kind, "units": units}, ("📖 " if kind == "w" else "🧩 ") + lab
    units = [k for k in X["units"] if ok_(*k) and seen(*k)]
    if not units:
        raise FamError("Hali birorta unit o‘tilmagan — darslik va unitni pastdan tanlang.")
    return {"kind": kind, "units": units}, ("📖 " if kind == "w" else "🧩 ") + "o‘tilgan hamma unitlar"


# ---------- 🏅 Reyting (ELO) · 🏆 haftalik turnir ----------
def elo_step(R, N, a, b, w):
    """Bitta duel natijasi bo'yicha reyting: kutilganidan yaxshi o'ynasa — ko'proq ball (kuchliroqni yutish qimmatroq)."""
    if w is None:
        return
    ra, rb = R.get(a, ELO0), R.get(b, ELO0)
    ea = 1 / (1 + 10 ** ((rb - ra) / 400))
    sa = 1.0 if w == a else 0.0 if w == b else 0.5
    ka, kb = (40 if N.get(x, 0) < 10 else 24 for x in (a, b))
    R[a], R[b] = ra + ka * (sa - ea), rb + kb * ((1 - sa) - (1 - ea))
    N[a], N[b] = N.get(a, 0) + 1, N.get(b, 0) + 1


async def elo_table(upto=None):
    """Barcha tugagan duellar bo'yicha reyting (oilaviy hajm — har safar qayta hisoblanadi)."""
    R, N = {}, {}
    for r in await db.fetch("SELECT id, a, b, data FROM kurs_duel_match WHERE state='done' ORDER BY id"):
        if upto is not None and r["id"] >= upto:
            break
        elo_step(R, N, r["a"], r["b"], _dj(r).get("winner"))
    return R, N


def elo_lvl(r) -> str:
    return "🌱 Yangi" if r < 950 else "⚔️ Jangchi" if r < 1050 else "🛡 Usta" if r < 1150 else "🏅 Chempion" if r < 1250 else "👑 Afsona"


async def duel_ref_save(m, d, w):
    """📊 Unit / kun bo'yicha statistika: har bir o'yinchi — savollar, to'g'ri javoblar, duellar, g'alabalar."""
    qs = json.loads(m["qs"])
    if not any(q.get("ref") for q in qs):
        return
    for u in (m["a"], m["b"]):
        ans = d.get("ans", {}).get(str(u)) or []
        if not any(ans):
            continue
        agg: dict = {}
        for i, q in enumerate(qs):
            if q.get("ref"):
                a = ans[i] if i < len(ans) else None
                x = agg.setdefault(q["ref"], [0, 0])
                x[0] += 1
                x[1] += 1 if a and a.get("ok") else 0
        for rk, (n_, ok_) in agg.items():
            await db.execute("INSERT INTO duel_ref(user_id, rk, n, ok, duels, wins) VALUES(?, ?, ?, ?, 1, ?) ON CONFLICT(user_id, rk) DO UPDATE SET "
                             "n=duel_ref.n+excluded.n, ok=duel_ref.ok+excluded.ok, duels=duel_ref.duels+1, wins=duel_ref.wins+excluded.wins",
                             u, rk, n_, ok_, 1 if w == u else 0)


async def hd_tour() -> dict:
    """🏆 Haftalik turnir (3+ a'zo): har juftlikning shu haftadagi BIRINCHI duel natijasi hisoblanadi — g'alaba 3, durang 1."""
    ids = list(FAMILY_IDS)
    if len(ids) < 3:
        return None

    async def calc(a, b):
        res: dict = {}
        for r in await db.fetch("SELECT a, b, data FROM kurs_duel_match WHERE state='done' AND created>=? AND created<=? ORDER BY id",
                                d_iso(a), d_iso(b) + "T99"):
            pr = tuple(sorted((r["a"], r["b"])))
            if pr in res or r["a"] not in ids or r["b"] not in ids:
                continue
            res[pr] = _dj(r).get("winner")
        tb = {m: {"id": m, "name": member_name(m), "p": 0, "w": 0, "d": 0, "l": 0} for m in ids}
        for (x, y), w in res.items():
            if w in (x, y):
                lo = y if w == x else x
                tb[w]["p"] += 3
                tb[w]["w"] += 1
                tb[lo]["l"] += 1
            elif w == 0:
                for z in (x, y):
                    tb[z]["p"] += 1
                    tb[z]["d"] += 1
        return res, sorted(tb.values(), key=lambda z: (-z["p"], -z["w"], z["name"]))
    wa, wb = week_bounds(today())
    res, table = await calc(wa, wb)
    _, last = await calc(wa - timedelta(days=7), wb - timedelta(days=7))
    pairs = []
    for i, x in enumerate(ids):
        for y in ids[i + 1:]:
            pr = tuple(sorted((x, y)))
            pairs.append({"a": x, "b": y, "an": member_name(x), "bn": member_name(y), "played": pr in res, "w": res.get(pr)})
    champ = last[0] if last and last[0]["p"] > 0 and (len(last) < 2 or last[0]["p"] > last[1]["p"]) else None
    return {"table": table, "pairs": pairs, "left": sum(1 for p in pairs if not p["played"]), "total": len(pairs),
            "from": d_iso(wa), "to": d_iso(wb), "champ": champ and {"id": champ["id"], "name": champ["name"]}}


async def hd_info(uid, sp) -> dict:
    """Tanlov ekrani uchun: darsliklar va unitlar (sizning va raqib %), mavzular, IELTS kunlari, zaif joylar, statistika."""
    X = await asyncio.to_thread(hd_index)
    Pm, Po = await lg_prog(uid), await lg_prog(sp)
    books = []
    for b, bk in sorted(_lg.items()):
        us = [(u, X["units"][(b, u)]) for u in sorted(bk["units"]) if (b, u) in X["units"]]
        if not us:
            continue
        it = {"b": b, "t": lg_bname(b), "s": bk["series"], "w": any(v[1] for _, v in us), "g": any(v[2] for _, v in us), "nu": len(us)}
        # hamma kitobning unitlari — istalganini tanlash mumkin (foizlar: siz · raqib)
        it["u"] = [[u, v[0][:52], lg_upct(b, u, Pm), lg_upct(b, u, Po), (1 if v[1] else 0) + (2 if v[2] else 0)] for u, v in us]
        books.append(it)
    tops = []
    for k, lab, kind, _rx in HD_TOPICS:
        us = X["topics"].get(k) or []
        if not us:
            continue
        op_ = [x for x in us if lg_upct(x[0], x[1], Po) >= HD_PASS]
        both = [x for x in op_ if lg_upct(x[0], x[1], Pm) >= HD_PASS]
        tops.append({"k": k, "t": lab, "kind": kind, "n": len(us), "open": len(op_), "both": len(both),
                     "me": sum(1 for x in us if lg_upct(x[0], x[1], Pm) >= HD_PASS),
                     "from": sorted({lg_bname(b) for b, _ in op_})[:3]})
    kd = None
    key, c = await hd_kurs(uid, sp)
    if c:
        pm, po = await kurs_dpct(uid, key, c), await kurs_dpct(sp, key, c)
        kd = {"days": [[n, ((c["days"][n].get("title") or "")[:60]), pm.get(n, 0), po.get(n, 0)] for n in sorted(c["days"]) if len(kurs_day_words(c, n)) >= 4]}
    rows = [dict(r) for r in await db.fetch("SELECT rk, n, ok, duels, wins FROM duel_ref WHERE user_id=?", uid)]
    weak = sorted((r for r in rows if r["n"] >= 3 and r["ok"] / r["n"] < 0.75), key=lambda r: (r["ok"] / r["n"], -r["n"]))
    stats = sorted(rows, key=lambda r: (-r["duels"], -r["n"]))[:8]
    return {"lg": books, "topics": tops, "kurs": kd, "pass": HD_PASS,
            "weak": [{"rk": r["rk"], "acc": round(100 * r["ok"] / r["n"])} for r in weak[:12]],
            "stats": [{**r, "label": hd_ref_label(r["rk"]), "acc": round(100 * r["ok"] / max(1, r["n"]))} for r in stats]}


@api
async def f_hduel(request, body):
    """⚔️ Duel markazi: ?vs&src&game&b&us&tp&ds&n&lv — manba, qism (unit / kun / mavzu), o'yin, savollar soni, qiyinlik.
    O'yin o'zi — umumiy duel tizimida (jonli / kim birinchi / chaqiruv)."""
    uid = request["uid"]
    sp = duel_opp(uid, request.query.get("vs") or body.get("vs"))
    if not sp:
        raise FamError("Duel uchun yana bir a’zo kerak.")
    g = lambda k: str((request.query.get(k) if request.method == "GET" else body.get(k)) or "")
    src = g("src") if g("src") in HD_SRC else "mix"
    game = g("game") if g("game") in HD_GAME else "mix"
    if src == "gram":
        game = "gram"
    elif src in ("lugat", "kurs") and game == "gram":
        game = "mix"
    book = g("b") or None
    n = int(g("n")) if g("n").isdigit() and int(g("n")) in HD_NS else DUEL_N
    lv = g("lv") if g("lv") in HD_LV else "mid"
    us, tp, ds = g("us"), g("tp"), g("ds")
    key = f"hub:{src}:{game}" + (f":{book}" if src == "book" and book else "")
    title = f"{HD_SRC[src]} · {HD_GAME[game]}"
    scope, cfg, note = None, None, ""
    if request.method == "POST" and str(body.get("action") or "") == "invite":
        label = ""
        if src == "book":
            if book in (None, ""):
                raise FamError("Kitobni tanlang.")
            title = f"📚 {bq_get(book)['book_title']}"
            label = title
        elif src == "mix":
            label = "🎲 Umumiy · hamma manbadan"
        else:
            scope, label = await hd_scope(src, uid, sp, us, tp, ds)
        if len(await hd_make(src, game, uid, sp, 1, book, scope, n, lv)) < 5:
            raise FamError("Bu tanlov bo‘yicha savollar yetarli emas — boshqa qism, manba yoki o‘yinni tanlang.")
        cfg = {"req": {"src": src, "game": game, "b": book or "", "us": us, "tp": tp, "ds": ds, "n": n, "lv": lv},
               "label": label, "lv": lv, "n": n, "qt": HD_LV[lv][1], "at": round(n * HD_LV[lv][2])}
        note = f"{label} · {n} savol · {HD_LV[lv][0]}"
        warn = await hd_warn(sp, scope)
        if warn:                       # ⚠️ qabul qiluvchi bu qismlarni hali 50% ishlamagan — taklifda va bot xabarida aytiladi
            cfg["warn"] = warn
            note += (f"\n⚠️ Siz bu unitdan hali {HD_PASS}% ishlamagansiz — shunda ham qabul qilasizmi?" if warn["all"] == 1
                     else f"\n⚠️ Siz bu qismlarning {warn['n']} tasini hali {HD_PASS}% ishlamagansiz — shunda ham qabul qilasizmi?")

    async def mk(seed, mode):
        qs_ = await hd_make(src, game, uid, sp, seed, book, scope, n, lv)
        try:
            await aud_warm({q["pk"] for q in qs_ if q.get("say") and q.get("pk")}, request.app.get("fam_bot"))
        except Exception:
            log.exception("duel audio tayyorlash")
        return qs_
    x = await duel_api(request, body, uid, sp, key, "hub:%", mk, title, cfg=cfg, note=note)
    if request.method == "GET" and not request.query.get("m") and not request.query.get("lite"):
        books = []
        for i, qz in enumerate(bq_load()):
            if len(bduel_qs(qz, 1)) >= 5:
                books.append({"b": i, "title": qz["book_title"]})
        # 🏅 umumiy reyting — barcha duellar (kurs, lug'at, kitob, markaz): ELO + g'alabalar
        wins: dict = {}
        for r in await db.fetch("SELECT a, b, data FROM kurs_duel_match WHERE state='done'"):
            w_ = _dj(r).get("winner")
            if w_:
                wins[w_] = wins.get(w_, 0) + 1
        R, N = await elo_table()
        board = [{"id": m, "name": member_name(m), "wins": wins.get(m, 0), "r": round(R.get(m, ELO0)), "n": N.get(m, 0), "lvl": elo_lvl(R.get(m, ELO0))}
                 for m in FAMILY_IDS]
        x.update({"src_list": HD_SRC, "game_list": HD_GAME, "books": books, "lv_list": {k: v[0] for k, v in HD_LV.items()}, "n_list": HD_NS,
                  "board": sorted(board, key=lambda y: (-y["r"], -y["wins"])), "tour": await hd_tour(),
                  **await hd_info(uid, sp)})
    return x


async def aud_warm(names, bot=None):
    """🎧 Duel audiosini oldindan tayyorlash: ro'yxatdagi paketlar (.json + .m4a) diskda eskirgan / yo'q bo'lsa — kanaldan fonda yuklanadi."""
    if not names:
        return
    for (course, name), info in (await aud_registered()).items():
        if name.rsplit(".", 1)[0] in names and not aud_is_current(course, name, info):
            aud_schedule(course, name, info, bot or _AUD.get("bot"))


def duel_view(course) -> str:
    """Duel qaysi sahifaga tegishli: hub (Duel markazi) · kurs · lg (lug'at/grammatika) · book (kitob testi)."""
    return "hub" if course.startswith("hub:") else "book" if course.startswith("bk:") else "lg" if course.startswith(("lg:", "gr:")) else "kurs"


@api
async def f_duel_inbox(request, body):
    """📬 Duel qutisi — ilova ochiq turganda har ~3 s: menga kelgan takliflar / chaqiruvlar va boshlangan jonli duellar (hamma turdagi).
    POST {action: accept|decline, match} — qaysi sahifada bo'lishidan qat'i nazar qabul qilish."""
    uid = request["uid"]
    t = duel_clock()
    if request.method == "POST":
        m = await db.fetchrow("SELECT a, b, course FROM kurs_duel_match WHERE id=?", int(body.get("match") or 0))
        if not m or uid not in (m["a"], m["b"]):
            raise FamError("Duel topilmadi.", 404)
        x = await duel_api(request, body, uid, m["a"] if uid == m["b"] else m["b"], m["course"], m["course"], None)
        return {**x, "view": duel_view(m["course"]), "course": m["course"]}
    rows = await db.fetch("SELECT id FROM kurs_duel_match WHERE (b=? AND state IN ('invite', 'async')) OR ((a=? OR b=?) AND state='live') ORDER BY id DESC LIMIT 8",
                          uid, uid, uid)
    items = []
    for r in rows:
        m, d = await duel_load(r["id"])
        if m["state"] == "async" and (str(uid) in d.get("st", {}) or str(uid) in d.get("fin", {})):
            continue
        if m["state"] not in ("invite", "async", "live") or (m["state"] != "live" and m["b"] != uid):
            continue
        x = duel_pub(m, d, uid, t)
        cf = x.get("cfg") or {}
        items.append({"id": m["id"], "state": m["state"], "mode": m["mode"], "mode_t": x["mode_t"], "from_name": x["from_name"], "op_name": x["op_name"],
                      "mine": x["mine"], "label": cf.get("label") or (f"📚 {x['book']}" if x.get("book") else ""), "warn": cf.get("warn"),
                      "expires": x.get("expires"), "view": duel_view(m["course"]), "course": m["course"], "says": x.get("says")})
    return {"now": t, "items": items}


def duel_opp(uid, v=None):
    """⚔️ Duel raqibi: tanlangan a'zo (vs) — istalgan a'zo; bo'lmasa turmush o'rtog'i yoki birinchi boshqa a'zo."""
    others = [x for x in FAMILY_IDS if x != uid]
    try:
        v = int(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        v = None
    if v in others:
        return v
    sp = spouse_of(uid)
    return sp if sp in others else (others[0] if others else None)


async def duel_api(request, body, uid, sp, key, like, make_qs, title="", cfg=None, note=""):
    """Umumiy duel API: kurs so'zlari (key=kurs) yoki kitob testi (key='bk:<nom>'). like — ro'yxat uchun course LIKE."""
    t = duel_clock()
    if request.method == "GET":
        if request.query.get("m"):
            m, d = await duel_load(request.query["m"])
            if uid not in (m["a"], m["b"]) or not _like(m["course"], like):
                raise FamError("Bu duel sizniki emas.", 403)
            return duel_pub(m, d, uid, t)
        rows = await db.fetch("SELECT id FROM kurs_duel_match WHERE course LIKE ? AND (a=? OR b=?) AND state IN ('invite', 'live', 'async') ORDER BY id DESC LIMIT 6",
                              like, uid, uid)
        open_ = []
        for r in rows:
            m, d = await duel_load(r["id"])
            if m["state"] in ("invite", "live", "async"):
                open_.append(duel_pub(m, d, uid, t))
        if request.query.get("lite"):          # kutish paytidagi tez-tez so'rov: faqat ochiq duellar (tarix, hafta, kitoblar ro'yxatisiz)
            return {"now": t, "open": open_}
        hist = []
        for r in await db.fetch("SELECT * FROM kurs_duel_match WHERE course LIKE ? AND (a=? OR b=?) AND state='done' ORDER BY id DESC LIMIT 5", like, uid, uid):
            r = dict(r)
            d = _dj(r)
            sc = duel_scores(r, d)
            oth = r["b"] if r["a"] == uid else r["a"]
            cf = d.get("cfg") or {}
            hist.append({"id": r["id"], "mode": r["mode"], "mode_t": DUEL_MODES[r["mode"]], "winner": d.get("winner"), "me": sc.get(str(uid), 0),
                         "op": sc.get(str(oth), 0), "op_id": oth, "op_name": member_name(oth), "at": r["created"][:10], "book": duel_book(r),
                         "label": cf.get("label") or "", "req": cf.get("req")})
        return {"now": t, "open": open_, "hist": hist, "week": await duel_week(uid, like), "op_name": member_name(sp), "vs": sp,
                "people": [{"id": x, "name": member_name(x)} for x in FAMILY_IDS if x != uid]}
    act = str(body.get("action") or "")
    if act == "invite":
        mode = str(body.get("mode") or "ball")
        if mode not in DUEL_MODES:
            raise FamError("Noma’lum duel turi.")
        # avvalgi ochiq taklif (ikkalasi orasida) bekor qilinadi
        for r in await db.fetch("SELECT id FROM kurs_duel_match WHERE course LIKE ? AND a=? AND state='invite'", like, uid):
            await db.execute("UPDATE kurs_duel_match SET state='cancel' WHERE id=?", r["id"])
        import random
        seed = random.randint(1, 10 ** 9)
        qs = await make_qs(seed, mode)
        lv_ = (cfg or {}).get("lv") or "mid"
        for q in qs:                      # ⏱ har savolga o'z vaqti — ikkala o'yinchi uchun bir xil
            q["t"] = duel_qtime(q, lv_)
        d = {"created_t": t, "ans": {str(uid): [None] * len(qs), str(sp): [None] * len(qs)}}
        if cfg:
            cfg["at"] = max(20, round(sum(q["t"] for q in qs) * 0.65))      # 📨 chaqiruvning umumiy vaqti — savollarga qarab
            d["cfg"] = cfg
        st = "async" if mode == "async" else "invite"
        if mode == "async":
            d["st"] = {}
        mid = await db.insert("INSERT INTO kurs_duel_match(course, a, b, mode, seed, qs, state, created, data) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
                              key, uid, sp, mode, seed, json.dumps(qs, ensure_ascii=False), st, now().isoformat(timespec="seconds"), json.dumps(d))
        if (await notify_cfg()).get("duel"):
            bot = request.app.get("fam_bot")
            if bot:
                kb = None
                if BASE_URL:
                    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⚔️ Qabul qilish", web_app=WebAppInfo(url=f"{BASE_URL}/oila"))]])
                txt = (f"⚔️ <b>{esc(member_name(uid))}</b> sizni duelga chaqirdi: {esc(note)} ({DUEL_MODES[mode]})" if note
                       else duel_bot_text(member_name(uid), mode, title=title))
                await _notify(bot, sp, txt, kb)
        m, d = await duel_load(mid)
        return duel_pub(m, d, uid, t)
    m, d = await duel_load(body.get("match"))
    if uid not in (m["a"], m["b"]) or not _like(m["course"], like):
        raise FamError("Bu duel sizniki emas.", 403)
    lock = _duel_locks.setdefault(m["id"], asyncio.Lock())
    async with lock:
        m, d = await duel_load(m["id"])
        t = duel_clock()
        me = str(uid)
        if act == "accept":
            if m["state"] != "invite" or uid != m["b"]:
                raise FamError("Taklif endi amal qilmaydi." if m["state"] in ("expired", "cancel") else "Bu taklifni qabul qila olmaysiz.")
            m["state"] = "live"
            d.update({"qi": 0, "qs_t": [t + DUEL_START], "win": [None] * len(json.loads(m["qs"]))})
        elif act in ("decline", "cancel"):
            if m["state"] not in ("invite", "async"):
                raise FamError("Duel allaqachon boshlangan.")
            m["state"] = "declined" if act == "decline" else "cancel"
        elif act == "to_async":
            if m["state"] != "invite" or uid != m["a"]:
                raise FamError("Bu taklifni chaqiruvga aylantirib bo‘lmaydi.")
            m["state"], m["mode"] = "async", "async"
            d["st"] = {}
            await db.execute("UPDATE kurs_duel_match SET mode='async' WHERE id=?", m["id"])
        elif act == "start":
            if m["state"] != "async":
                raise FamError("Chaqiruv tugagan.")
            d.setdefault("st", {}).setdefault(me, t)
        elif act == "answer":
            qi, ch = int(body.get("qi", -1)), int(body.get("choice", -1))
            qs = json.loads(m["qs"])
            if not 0 <= qi < len(qs) or not 0 <= ch < len(qs[qi]["opts"]):
                raise FamError("Noto‘g‘ri javob.")
            ok = ch == qs[qi]["a"]
            if m["state"] == "async":
                s0 = d.get("st", {}).get(me)
                if s0 is None or me in d.get("fin", {}):
                    raise FamError("Chaqiruv tugagan.")
                if t - s0 > _dat(d) + 1:
                    duel_async_fin(d, me, s0 + _dat(d))
                elif d["ans"][me][qi] is None:
                    d["ans"][me][qi] = {"c": ch, "ok": ok, "t": round(t - s0, 2), "at": t}
                    if all(d["ans"][me]):
                        duel_async_fin(d, me, t)
            elif m["state"] == "live":
                if qi != d["qi"] or t < d["qs_t"][qi]:
                    raise FamError("Bu savol yopilgan.", 409)
                q0 = d["qs_t"][qi]
                if d["ans"][me][qi] is None and t < q0 + _qtq(d, qs[qi]) and not (m["mode"] == "first" and d["win"][qi] is not None):
                    d["ans"][me][qi] = {"c": ch, "ok": ok, "t": round(t - q0, 2), "at": t}
                    if m["mode"] == "first" and ok and d["win"][qi] is None:
                        d["win"][qi] = uid
            else:
                raise FamError("Duel tugagan.")
        elif act == "finish":
            if m["state"] == "async" and me in d.get("st", {}) and me not in d.get("fin", {}):
                last = max([x["at"] for x in d["ans"][me] if x] or [d["st"][me]])
                duel_async_fin(d, me, last)
        else:
            raise FamError("Noma’lum amal.")
        duel_tick(m, d, t)
        if m["state"] == "done":
            await duel_finish(m, d)
        await duel_save(m, d)
        x = duel_pub(m, d, uid, t)
        if m["state"] == "done" and d.get("coins", {}).get(me):
            x["coins"] = {"got": d["coins"][me], "items": [{"amount": d["coins"][me], "note": "⚔️ Duel"}], "balance": await coin_balance(uid, m["course"])}
        return x


# ---------------------------- 📖 Haftalik hikoya (hafta yakuni — ilovada story, xohlasa botda) ----------------------------
async def week_story(person, offset: int = 0) -> dict:
    t = today()
    a, b = week_bounds(t - timedelta(days=7 * max(0, offset)))
    last = min(b, t)
    pa, pb = a - timedelta(days=7), a - timedelta(days=1)
    dm = await done_map(a, last) if a <= last else {}
    own = own_done = 0
    d = a
    while d <= last:
        for x in tasks_on(d, person):
            if x["owner_id"] in (person, None):
                own += 1
                own_done += (x["id"], d_iso(d)) in dm
        d += timedelta(days=1)
    daily = await book_daily(person)
    days = [{"d": d_iso(a + timedelta(days=i)), "wd": WD_SHORT[i], "p": daily.get(d_iso(a + timedelta(days=i)), 0)} for i in range(7)]
    pages = sum(x["p"] for x in days)
    prev = sum(v for k, v in daily.items() if d_iso(pa) <= k <= d_iso(pb))
    best = max(days, key=lambda x: x["p"]) if pages else None
    lg = await _slog(person, d_iso(a), d_iso(last))
    pr = [r for r in await _plog(person, d_iso(a), d_iso(last)) if r["status"] == "ok"]
    nd = (last - a).days + 1 if a <= last else 0
    bk = await db.fetchrow("SELECT title, current, pages FROM books WHERE user_id=? AND status='reading' ORDER BY id DESC LIMIT 1", person)
    ex = await expense_summary(a, b, person)
    exp_prev = (await expense_summary(pa, pb, person))["total"]
    cr = await db.fetchrow("SELECT SUM(amount) AS s FROM kurs_coins WHERE user_id=? AND d>=? AND d<=? AND amount>0", person, d_iso(a), d_iso(b))
    return {"user": person, "name": member_name(person), "from": d_iso(a), "to": d_iso(b), "label": f"{a.day}-{MONTHS[a.month]} – {b.day}-{MONTHS[b.month]}" if a.month != b.month else f"{a.day}–{b.day}-{MONTHS[b.month]}",
            "tasks": {"done": own_done, "total": own, "rate": round(100 * own_done / own) if own else None},
            "pages": pages, "pages_prev": prev, "days": days, "best": best,
            "book": {"title": bk["title"], "pct": round(100 * (bk["current"] or 0) / bk["pages"]) if bk["pages"] else None} if bk else None,
            "quran": sum(x["quran"] for x in lg), "qazo_rak": sum(x["qazo_rak"] for x in lg), "prayers": len(pr), "prayers_need": nd * 6,
            "expense": ex["total"], "expense_prev": exp_prev, "coins": int((cr or {}).get("s") or 0), "partial": b > t}


def week_story_text(st: dict) -> str:
    L = [f"📖 <b>Haftangiz</b> · {st['label']}", ""]
    if st["tasks"]["total"]:
        L.append(f"✅ Vazifalar: {st['tasks']['done']} / {st['tasks']['total']}" + (f" ({st['tasks']['rate']}%)" if st["tasks"]["rate"] is not None else ""))
    if st["prayers_need"]:
        L.append(f"🕌 Namoz: {st['prayers']} / {st['prayers_need']}")
    if st["quran"]:
        L.append(f"📖 Qur’on: {st['quran']} bet")
    if st["pages"]:
        dif = st["pages"] - st["pages_prev"]
        L.append(f"📚 Kitob: {st['pages']} bet" + (f" (o‘tgan haftadan {'+' if dif >= 0 else ''}{dif})" if st["pages_prev"] else "")
                 + (f" · eng ko‘p — {st['best']['wd']}, {st['best']['p']} bet" if st["best"] else ""))
    if st["book"] and st["book"]["pct"] is not None:
        L.append(f"📗 «{esc(st['book']['title'])}» — {st['book']['pct']}% o‘qildi")
    if st["expense"]:
        L.append(f"💰 Xarajat: {st['expense']:,} so‘m".replace(",", " "))
    if st["coins"]:
        L.append(f"🪙 Kurs tangalari: +{st['coins']}")
    L += ["", "Ilovada «Natija → 📖 Hafta» — to‘liq hikoya."]
    return "\n".join(L)


@api
async def f_story(request, body):
    uid = request["uid"]
    person = _person(uid, request.query.get("user"))
    return await week_story(person, int(request.query.get("offset") or 0))


async def tick_story(bot, n):
    """Yakshanba 20:00 — haftalik hikoya (faqat Sozlamalarda «📖 Haftalik hikoya» yoqilgan bo'lsa; standart — o'chiq)."""
    if n.weekday() != 6 or not (await notify_cfg()).get("story"):
        return
    hm = n.strftime("%H:%M")
    if not ("20:00" <= hm < "23:00"):
        return
    for uid in FAMILY_IDS:
        k = f"story:{uid}:{d_iso(n.date())}"
        if k in _sent:
            continue
        await _mark(k)
        await _notify(bot, uid, week_story_text(await week_story(uid)), app_kb())


async def bot_main_watch(bot):
    """BotFather'da Main Mini App yoqilsa — qayta ishga tushirmasdan bilib olamiz (15 daqiqada bir, yoqilguncha)."""
    global BOT_USERNAME, BOT_MAIN
    while not BOT_MAIN:
        await asyncio.sleep(900)
        try:
            me = await bot.get_me()
            BOT_USERNAME, BOT_MAIN = me.username or BOT_USERNAME, bool(me.has_main_web_app)
        except Exception as e:
            log.warning("Main Mini App tekshirilmadi: %s", e)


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
        global BOT_USERNAME, BOT_MAIN
        try:
            try:
                me = await bot.get_me()
                BOT_USERNAME, BOT_MAIN = me.username or "", bool(me.has_main_web_app)
            except Exception:
                log.exception("Oila boti username olinmadi")
            await db.connect()
            await fam_autorestore(bot)                # 🗄 bo'sh baza — kanaldagi zaxiradan (kesh yuklanishidan oldin)
            await load_cache()
            kurs_load()
            await aik_load()
            asyncio.create_task(loop(bot))
            _bg_rem.append(asyncio.create_task(remind_loop(bot)))
            asyncio.create_task(_prewarm())
            asyncio.create_task(_hb_loop(bot))
            _bg_rem.append(asyncio.create_task(bot_main_watch(bot)))
            asyncio.create_task(menu_announce(bot))
            asyncio.create_task(prog_restore_1129())
            asyncio.create_task(xl_restore_1101())
            asyncio.create_task(ch_resync_auto(bot))
            asyncio.create_task(work_notify_on())
            asyncio.create_task(prayer_notify_on())
            if kurs_sync:
                asyncio.create_task(kurs_sync.loop())          # 🔗 natijalar English kurs botiga ko‘chadi
            if BASE_URL:
                await bot.set_webhook(f"{BASE_URL}/oila/webhook", secret_token=SECRET,
                                      allowed_updates=["message", "callback_query", "channel_post", "edited_channel_post"])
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
