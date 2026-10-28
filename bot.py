"""
Kunlik vazifalar boti + Telegram Mini App (maktab guruhi uchun)

  • Ota-ona: guruhdagi tugma orqali botga kiradi, "Ochish" tugmasi bilan ilovani ochadi,
    vazifalarni belgilaydi, kitob betini yozadi, "Guruhga yuborish" ni bosadi.
  • O'qituvchi (guruh admini): ilovadagi "Sinf" bo'limida bugungi va oylik natijalarni ko'radi.
  • Ota-ona faqat bugungi kunni, soat DEADLINE_HOUR (20:00) gacha belgilaydi.
  • Admin ilovada istalgan bolaning o'tgan kunlarini tuzata oladi.
  • Har kuni 10:00 da guruhga eslatma (topshirmaganlar teg qilinadi), 18:00 da ularga shaxsiy eslatma, 20:00 da guruhga kunlik natijalar.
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
    CallbackQuery,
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
TASK_ACTIVE = [True] * len(TASKS)   # Direktor ilovada vazifani o'chirsa — False (tarix joyida qoladi)
MAX_TASKS = 15
WAKE_TASK_INDEX = 0          # Uyg'onish vaqti yoziladigan vazifa (0 = 1-vazifa). Kerak bo'lmasa: None
BOOK_TASK_INDEX = 4          # Kitob betlari yoziladigan vazifa (4 = 5-vazifa). Kerak bo'lmasa: None
MONTHLY_SEND_HOUR = 9        # Oylik hisobot oyning oxirgi kuni DEADLINE_HOUR da yuboriladi; o'tkazib yuborilsa — 1-kuni shu soatda
REMIND_HOUR = 10             # Shu soatda guruhga eslatma: hali topshirmagan ota-onalar belgilanadi (teg)
PRIVATE_REMIND_HOUR = 18     # Shu soatda hali topshirmaganlarga shaxsiy eslatma
# Eslatma matnlari (sinf rahbari tasdiqlagan). Har bir guruh va har bir ota-ona o'z navbati bilan oladi:
# 15 ta variantning hammasi chiqmaguncha bir xil matn takrorlanmaydi.
GROUP_REMIND_TEXTS = [
    "Hurmatli ota-onalar, bolalarimizning vazifalarini belgilab jo‘natmadingiz, kichik harakatlar katta yutuqlarga sabab bo‘lishini hisobga olib, iltimos, belgilab yuboring.",
    "Hurmatli ota-onalar, har bir belgilangan vazifa farzandimiz kelajagi uchun qo‘yilgan yana bir g‘isht. Iltimos, bugungi vazifalarni belgilab yuborishni unutmang.",
    "Aziz ota-onalar, farzandlarimizning bugungi harakatlari hali belgilanmadi. Ularning mehnatini e’tiborsiz qoldirmaylik, iltimos, vazifalarni belgilab yuboring.",
    "Hurmatli ota-onalar, katta daraxt ham kichik urug‘dan o‘sadi. Bolalarimizning bugungi kichik yutuqlarini belgilab yuborishni unutmang.",
    "Qadrli ota-onalar, sizning e’tiboringiz farzandingiz uchun eng katta rag‘batdir. Iltimos, bugungi vazifalarni belgilab, guruhga yuboring.",
    "Hurmatli ota-onalar, tarbiya bir kunda emas, har kuni oz-ozdan beriladi. Bolalarimizning bugungi vazifalari sizning belgingizni kutmoqda.",
    "Aziz ota-onalar, yaxshi odat bir kunda shakllanmaydi, lekin unga har kuni bir qadam tashlanadi. Iltimos, farzandlarimizning bugungi vazifalarini belgilab yuboring.",
    "Hurmatli ota-onalar, farzandlarimiz bugun ham harakat qilishdi, endi navbat bizga. Iltimos, ularning vazifalarini belgilab yuboring.",
    "Aziz ota-onalar, ilm va odob har kuni oz-ozdan to‘planadi. Bolalarimizning bugungi vazifalarini belgilab yuborishni unutmang.",
    "Hurmatli ota-onalar, bola o‘z mehnati qadrlanganini ko‘rsa, yanada ko‘proq intiladi. Iltimos, bugungi vazifalarni belgilab yuboring.",
    "Qadrli ota-onalar, tomchi-tomchi ko‘l bo‘lur. Farzandlarimizning bugungi kichik harakatlarini belgilab, guruhga yuboring.",
    "Hurmatli ota-onalar, oila va maktab hamkorligi farzand kamolotining kalitidir. Bugungi vazifalarni belgilab yuborishingizni so‘raymiz.",
    "Aziz ota-onalar, bugungi kun ham farzandlarimiz hayotida qaytarilmas sahifa. Iltimos, uni belgilab qo‘yishni unutmang.",
    "Hurmatli ota-onalar, bir daqiqalik e’tiboringiz farzandingizda bir umrlik yaxshi odatni shakllantiradi. Iltimos, vazifalarni belgilab yuboring.",
    "Qadrli ota-onalar, farzandlarimizning yutuqlari sizning qo‘llab-quvvatlashingizdan boshlanadi. Bugungi vazifalarni belgilab jo‘nating.",
]
PRIVATE_REMIND_TEXTS = [
    "Assalomu alaykum, bolasining kelajagiga befarq bo‘lmagan qadrdonim. Bolangizning vazifalarini belgilab jo‘natishingizga 2 soat vaqt qoldi. Kelajakni quruvchilarga yordamingizni ayamang.",
    "Assalomu alaykum, aziz ota-ona! Farzandingizning bugungi vazifalarini belgilashga 2 soat qoldi. Uning har bir kichik yutug‘i sizning e’tiboringizga loyiq.",
    "Assalomu alaykum, hurmatli ota-ona! Kun yakuniga oz qoldi, vazifalarni belgilab yuborish uchun 2 soat vaqtingiz bor. Farzandingiz mehnatini birgalikda qadrlaylik.",
    "Assalomu alaykum, qadrdonim! Ertangi kun bugungi harakatlardan boshlanadi. Bolangizning vazifalarini belgilab jo‘natishingizga 2 soat qoldi.",
    "Assalomu alaykum, farzandi kelajagini o‘ylaydigan ota-ona! Bugungi vazifalarni belgilashga 2 soat vaqt qoldi. Sizning bir daqiqangiz farzandingiz uchun katta rag‘batdir.",
    "Assalomu alaykum, hurmatli ota-ona! Soat 20:00 gacha 2 soat qoldi. Farzandingiz bugun qilgan yaxshi ishlarni belgilab, unga bo‘lgan ishonchingizni ko‘rsating.",
    "Assalomu alaykum, aziz qadrdonim! Har kuni belgilangan vazifa farzandingizning kelajak sari tashlagan qadamidir. Belgilab jo‘natishingizga 2 soat qoldi.",
    "Assalomu alaykum, mehribon ota-ona! Farzandingiz bugun ham o‘z ustida ishladi. Uning mehnatini belgilab qo‘yishingizga 2 soat vaqt qoldi.",
    "Assalomu alaykum, aziz qadrdonim! Kun yakunlanmoqda, bolangizning vazifalarini belgilab jo‘natishingizga 2 soat qoldi. Sizning e’tiboringiz uning eng katta rag‘batidir.",
    "Assalomu alaykum, hurmatli ota-ona! Tomchi-tomchi ko‘l bo‘lur. Farzandingizning bugungi kichik qadamlarini belgilashingizga 2 soat qoldi.",
    "Assalomu alaykum, farzandi tarbiyasiga e’tiborli ota-ona! Vazifalarni belgilab yuborishingizga 2 soat qoldi. Bir daqiqangizni ayamang.",
    "Assalomu alaykum, qadrdonim! Yaxshi odatlar har kuni sug‘orilgan nihol kabi o‘sadi. Bolangizning vazifalarini belgilashingizga 2 soat vaqt qoldi.",
    "Assalomu alaykum, aziz ota-ona! Farzandingizning bugungi harakatlari sizning belgingizni kutmoqda. Soat 20:00 gacha 2 soat qoldi.",
    "Assalomu alaykum, hurmatli ota-ona! Maktab va oila birga bo‘lsa, farzand kamol topadi. Vazifalarni belgilab jo‘natishingizga 2 soat qoldi.",
    "Assalomu alaykum, kelajak quruvchilarining tayanchi bo‘lgan qadrdonim! Bolangizning bugungi vazifalarini belgilashingizga 2 soat vaqt qoldi. Yordamingizni ayamang.",
]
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
# Direktor(lar): butun maktab bo'yicha huquq. Render → Environment: DIRECTOR_IDS=123456789,987654321
# (Telegram ID ni bilish uchun botga /myid yozing)
DIRECTOR_IDS = {int(x) for x in re.findall(r"\d+", os.getenv("DIRECTOR_IDS") or "")}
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


def task_counts(stored) -> tuple:
    """(bajarilgan, mumkin) — faqat FAOL vazifalar va o'sha kuni mavjud bo'lgan vazifalar bo'yicha.
    Yangi vazifa qo'shilsa o'tgan kunlar o'zgarmaydi; vazifa o'chirilsa — hisobdan chiqadi."""
    tasks = [bool(x) for x in stored][: len(TASKS)]
    idx = [i for i in range(len(tasks)) if TASK_ACTIVE[i]]
    return sum(tasks[i] for i in idx), len(idx)


def n_active() -> int:
    return sum(TASK_ACTIVE)


def apply_task_settings(items: list):
    """[{title, active}] -> TASKS / TASK_ACTIVE (ro'yxat obyektlari joyida yangilanadi)."""
    TASKS[:] = [str(x["title"]) for x in items]
    TASK_ACTIVE[:] = [bool(x.get("active", True)) for x in items]


async def load_settings():
    row = await db.fetchrow("SELECT value FROM settings WHERE key='tasks'")
    if row:
        try:
            apply_task_settings(json.loads(row["value"]))
        except Exception:
            logging.exception("Vazifalar sozlamasini o'qib bo'lmadi — standart ro'yxat ishlatiladi")


def day_full(stored) -> bool:
    """Kun to'liq bajarilganmi — o'sha kuni amalda bo'lgan faol vazifalar bo'yicha."""
    done, possible = task_counts(stored)
    return possible > 0 and done == possible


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
CREATE TABLE IF NOT EXISTS live_status (group_id BIGINT PRIMARY KEY, day TEXT NOT NULL, message_id BIGINT, state TEXT);
CREATE TABLE IF NOT EXISTS msg_rotation (kind TEXT NOT NULL, scope BIGINT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY (kind, scope));
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS books (id INTEGER PRIMARY KEY AUTOINCREMENT, child_id INTEGER NOT NULL, title TEXT NOT NULL, author TEXT, started TEXT NOT NULL, finished TEXT);
CREATE TABLE IF NOT EXISTS homework (group_id INTEGER NOT NULL, day TEXT NOT NULL, slot INTEGER NOT NULL, text TEXT NOT NULL, author TEXT, updated_at TEXT, PRIMARY KEY (group_id, day, slot));
CREATE TABLE IF NOT EXISTS announcements (id INTEGER PRIMARY KEY AUTOINCREMENT, group_id INTEGER NOT NULL, text TEXT NOT NULL, author TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ann_reads (ann_id INTEGER NOT NULL, user_id INTEGER NOT NULL, read_at TEXT NOT NULL, PRIMARY KEY (ann_id, user_id));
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
CREATE TABLE IF NOT EXISTS live_status (group_id BIGINT PRIMARY KEY, day TEXT NOT NULL, message_id BIGINT, state TEXT);
CREATE TABLE IF NOT EXISTS msg_rotation (kind TEXT NOT NULL, scope BIGINT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY (kind, scope));
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS books (id SERIAL PRIMARY KEY, child_id INTEGER NOT NULL, title TEXT NOT NULL, author TEXT, started TEXT NOT NULL, finished TEXT);
CREATE TABLE IF NOT EXISTS homework (group_id BIGINT NOT NULL, day TEXT NOT NULL, slot INTEGER NOT NULL, text TEXT NOT NULL, author TEXT, updated_at TEXT, PRIMARY KEY (group_id, day, slot));
CREATE TABLE IF NOT EXISTS announcements (id SERIAL PRIMARY KEY, group_id BIGINT NOT NULL, text TEXT NOT NULL, author TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ann_reads (ann_id INTEGER NOT NULL, user_id BIGINT NOT NULL, read_at TEXT NOT NULL, PRIMARY KEY (ann_id, user_id));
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
            await self.execute("DELETE FROM books WHERE child_id=?", child_id)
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
        stored = json.loads(r["tasks"])
        d_, p_ = task_counts(stored)
        st["submitted"] += 1
        st["full"] += day_full(stored)
        st["done"] += d_
        st["possible"] += p_ or n_active()
        st["pages"] += r["pages"] or 0
    for st in out.values():
        st["possible"] += (days - st["submitted"]) * n_active()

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
    num = 0
    for i, task in enumerate(TASKS):
        if not TASK_ACTIVE[i]:
            continue
        num += 1
        mark = "✅" if rep["tasks"][i] else "❌"
        prefix = "☀️" if i == WAKE_TASK_INDEX else ("📖" if i == BOOK_TASK_INDEX else "")
        extra = ""
        if i == WAKE_TASK_INDEX and rep["wake_time"]:
            extra = f" {esc(rep['wake_time'])}"
        if i == BOOK_TASK_INDEX and rep["pages"]:
            extra = f" ({rep['pages']} bet)"
        lines += [f"{prefix}{num}. {esc(task)}{extra} {mark}", ""]
    done, total = task_counts(rep["tasks"])
    lines.append(f"📊 Natija: {done}/{total} ({percent(done, total)}%)")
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
    done, total = task_counts(rep["tasks"])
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
            d_, p_ = task_counts(rep["tasks"])
            done.append((d_, rep["pages"] or 0, c["name"], p_))
        else:
            missing.append(c["name"])
    done.sort(key=lambda x: (-x[0], -x[1], x[2]))
    full = sum(1 for d in done if d[3] and d[0] == d[3])
    title = "Kunlik natijalar" if final else "Hisobot"
    lines = [f"📋 <b>{title} — {pretty_date(day)}</b>", ""]
    lines.append(f"<b>✅ Topshirganlar ({len(done)}/{len(children)}):</b>")
    for i, (n, pg, name, of) in enumerate(done, 1):
        line = f"{i}. {esc(name)} — {n}/{of} ({percent(n, of)}%)"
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


def is_director(user_id: int) -> bool:
    return user_id in DIRECTOR_IDS


async def teacher_groups(bot: Bot, user_id: int) -> list:
    """Foydalanuvchi admin bo'lgan guruhlar (5 daqiqa keshlanadi). Direktor — barcha guruhlar."""
    if is_director(user_id):
        return [{"id": g["chat_id"], "title": g["title"]} for g in await db.all_groups()]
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


async def next_variant(kind: str, scope: int, variants: list) -> str:
    """Har bir guruh/ota-ona uchun o'z navbati: barcha variantlar chiqmaguncha takrorlanmaydi.
    Tartib har kim uchun alohida aralashtirilgan — bir kunda turli odamlarga turli matn boradi."""
    import random
    row = await db.fetchrow("SELECT n FROM msg_rotation WHERE kind=? AND scope=?", kind, scope)
    n = row["n"] if row else 0
    order = random.Random(f"{kind}:{scope}").sample(range(len(variants)), len(variants))
    await db.execute(
        "INSERT INTO msg_rotation(kind, scope, n) VALUES(?, ?, ?) "
        "ON CONFLICT(kind, scope) DO UPDATE SET n=excluded.n", kind, scope, n + 1)
    return variants[order[n % len(variants)]]


async def _pending_by_group(day: str) -> dict:
    """{guruh: {ota-ona: [bugun hali topshirmagan farzandlar]}}"""
    done = {r["child_id"] for r in await db.fetch(
        "SELECT child_id FROM reports WHERE day=? AND submitted_at IS NOT NULL", day)}
    out: dict = {}
    for c in await db.parents_with_children():
        if c["id"] not in done:
            out.setdefault(c["group_id"], {}).setdefault(c["parent_id"], []).append(c)
    return out


async def send_group_reminders(bot: Bot, day: str):
    """10:00 — har bir guruhga bitta xabar: hali topshirmagan ota-onalar teg qilinadi (farzand ismi bilan)."""
    already = await db.jobs_done_set("remind_g", day)
    pending = await _pending_by_group(day)
    for g in await db.all_groups():
        gid = g["chat_id"]
        if gid in already:
            continue
        parents = pending.get(gid) or {}
        if parents:
            tags = []
            for pid, kids in sorted(parents.items(), key=lambda kv: kv[1][0]["name"]):
                names = ", ".join(esc(k["name"]) for k in sorted(kids, key=lambda k: k["name"]))
                tags.append(f'• <a href="tg://user?id={pid}">{names}</a>')
            text = f"🔔 {await next_variant('group', gid, GROUP_REMIND_TEXTS)}\n\n" + "\n".join(tags)
            kb = None
            try:
                link = await create_start_link(bot, f"g{gid}")
                kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✍️ Belgilash", url=link)]])
            except Exception:
                pass
            try:
                for chunk in split_message(text):
                    await bot.send_message(gid, chunk, reply_markup=kb)
                    kb = None
            except Exception:
                logging.exception("Guruh eslatmasini %s ga yuborib bo'lmadi", gid)
                continue
        await db.mark_job("remind_g", gid, day)


async def send_reminders(bot: Bot, day: str):
    """18:00 — hali topshirmagan ota-onalarga shaxsiy eslatma (bir marta)."""
    already = await db.jobs_done_set("remind", day)
    parents: dict = {}
    for by_parent in (await _pending_by_group(day)).values():
        for pid, kids in by_parent.items():
            parents.setdefault(pid, []).extend(kids)
    for parent_id in parents:
        if parent_id in already:
            continue
        try:
            kb = InlineKeyboardMarkup(inline_keyboard=[[app_button("✍️ Belgilash")]]) if BASE_URL else None
            await bot.send_message(parent_id, f"⏰ {await next_variant('private', parent_id, PRIVATE_REMIND_TEXTS)}",
                                   reply_markup=kb)
        except Exception as e:  # ota-ona botni bloklagan bo'lishi mumkin
            logging.info("Eslatma %s ga yetmadi: %s", parent_id, e)
        await db.mark_job("remind", parent_id, day)
        await asyncio.sleep(0.05)  # Telegram cheklovi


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
    if REMIND_HOUR <= now.hour < DEADLINE_HOUR and ("remind_g", day) not in _done_mem:
        await send_group_reminders(bot, day)
        _done_mem.add(("remind_g", day))
    if PRIVATE_REMIND_HOUR <= now.hour < DEADLINE_HOUR and ("remind", day) not in _done_mem:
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
    # haftalik zaxira nusxa: yakshanba 21:00 dan keyin direktor(lar)ga
    if now.weekday() == 6 and now.hour >= 21 and DIRECTOR_IDS and ("backup", day) not in _done_mem:
        if not await db.jobs_done_set("backup", day):
            await send_backup(bot, DIRECTOR_IDS)
            await db.mark_job("backup", 0, day)
        _done_mem.add(("backup", day))
    # zaxira: server oy oxirida ishlamay qolgan bo'lsa — keyingi oyning boshida yuboriladi
    py, pm = prev_month(now.year, now.month)
    if now.day <= 7 and now.hour >= MONTHLY_SEND_HOUR and ("monthly", py, pm) not in _done_mem:
        await send_monthly(bot, py, pm)
        _done_mem.add(("monthly", py, pm))


# ---------------------------- Jonli dars holati ----------------------------
# Har bir guruhga kuniga BITTA xabar: birinchi dars boshlanganda yuboriladi va pin qilinadi,
# keyin har dars / tanaffus / tushlik boshlanganda shu xabar tahrirlanadi (bildirishnomasiz).
# Bazaga har daqiqa murojaat qilinmaydi: jadvallar xotirada, holat faqat o'zgarganda yoziladi.
WEEKDAYS_GEN = ["dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba"]
_tt_cache: dict = {}      # group_id -> jadval
_live: dict = {}          # group_id -> {"day", "message_id", "state"}


def _mins(t) -> int:
    h, m = str(t).split(":")
    return int(h) * 60 + int(m)


def _span(a, b) -> str:
    return f"{a}–{b}" if a and b else (a or "")


def live_state(data: dict, title: str, now: datetime):
    """(holat kaliti, xabar matni). Darsdan oldin yoki dars bo'lmasa — (None, None)."""
    if not data or data.get("live") is False:
        return None, None
    week = 6 if data.get("week") == 6 else 5
    wd = now.weekday()
    if wd >= week:
        return None, None
    day = (data.get("days") or [])[wd] if wd < len(data.get("days") or []) else []
    bells = data.get("bells") or []
    items = []            # (boshlanish, tugash, tur, indeks, dars)
    for i, l in enumerate(day):
        b = bells[i] if i < len(bells) else {}
        if not b or not b.get("start"):
            continue
        st = _mins(b["start"])
        en = _mins(b["end"]) if b.get("end") else st + 45
        items.append((st, en, "lesson" if l else "free", i, l))
    lunch = data.get("lunch")
    if lunch and lunch.get("enabled") and lunch.get("start"):
        st = _mins(lunch["start"])
        en = _mins(lunch["end"]) if lunch.get("end") else st + 30
        # tushlik shu kuni darslar orasida bo'lsagina
        if items and items[0][0] <= st <= items[-1][0]:
            items.append((st, en, "lunch", None, None))
    if not items:
        return None, None
    items.sort(key=lambda x: x[0])
    cur = now.hour * 60 + now.minute
    if cur < items[0][0]:
        return None, None

    def fmt_time(x):
        return f"{x // 60}:{x % 60:02d}"

    def label(it):
        st, en, kind, i, l = it
        t = _span(fmt_time(st), fmt_time(en))
        if kind == "lunch":
            return f"🍽 Tushlik  {t}"
        if kind == "free":
            return f"{i + 1}. Bo‘sh  {t}"
        return f"{i + 1}. {esc(l['subject'])}  {t}"

    active = next((it for it in items if it[0] <= cur < it[1]), None)
    upcoming = next((it for it in items if it[0] > cur), None)
    head = f"📍 <b>{esc(title)} — hozir</b> ({_uz_day(now.date())}, {WEEKDAYS_GEN[wd]})"
    if active:
        st, en, kind, i, l = active
        key = f"{kind}:{i}" if kind != "lunch" else "lunch"
        if kind == "lunch":
            main = f"🍽 <b>Tushlik</b>\n   {_span(fmt_time(st), fmt_time(en))}"
        elif kind == "free":
            main = f"⏸ <b>{i + 1}-dars: bo‘sh</b>\n   {_span(fmt_time(st), fmt_time(en))}"
        else:
            extra = []
            if l.get("teachers"):
                extra.append("   " + " · ".join(esc(t) for t in l["teachers"]))
            extra.append("   " + _span(fmt_time(st), fmt_time(en)) + (f", {esc(l['room'])}-xona" if l.get("room") else ""))
            main = f"▶️ <b>{i + 1}-dars: {esc(l['subject'])}</b>\n" + "\n".join(extra)
    elif upcoming:
        key = f"break:{upcoming[3] if upcoming[2] != 'lunch' else 'lunch'}"
        main = f"☕ <b>Tanaffus</b>"
    else:
        key = "done"
        main = "✅ <b>Bugungi darslar tugadi</b>"
    lines = [head, "", main]
    if upcoming and key != "done":
        lines += ["", f"Keyingisi: {label(upcoming)}"]
    lines.append("")
    for it in items:
        mark = "✅" if it[1] <= cur else ("▶️" if it is active else "▫️")
        lines.append(f"{mark} {label(it)}")
    return key, "\n".join(lines)


async def load_live_cache():
    for r in await db.fetch("SELECT group_id, data FROM timetable"):
        try:
            _tt_cache[r["group_id"]] = json.loads(r["data"])
        except Exception:
            pass
    for r in await db.fetch("SELECT group_id, day, message_id, state FROM live_status"):
        _live[r["group_id"]] = {"day": r["day"], "message_id": r["message_id"], "state": r["state"]}


async def _save_live(gid: int):
    v = _live[gid]
    await db.execute(
        "INSERT INTO live_status(group_id, day, message_id, state) VALUES(?, ?, ?, ?) "
        "ON CONFLICT(group_id) DO UPDATE SET day=excluded.day, message_id=excluded.message_id, state=excluded.state",
        gid, v["day"], v["message_id"], v["state"])


_group_titles: dict = {}


async def live_tick(bot: Bot, now: datetime):
    day = now.date().isoformat()
    for gid, data in list(_tt_cache.items()):
        try:
            title = _group_titles.get(gid)
            if title is None:
                g = await db.get_group(gid)
                title = _group_titles[gid] = g["title"] if g else "Sinf"
            key, text = live_state(data, title, now)
            if key is None:
                continue
            cur = _live.get(gid)
            if key == "done" and not (cur and cur["day"] == day and cur["state"] == key):
                text += await homework_block(gid, data, now.date())
            if cur and cur["day"] == day and cur["state"] == key:
                continue                                    # o'zgarish yo'q
            if not cur or cur["day"] != day or not cur.get("message_id"):
                if key == "done":                           # kech ishga tushgan bo'lsa — yangi xabar shart emas
                    _live[gid] = {"day": day, "message_id": None, "state": key}
                    await _save_live(gid)
                    continue
                msg = await bot.send_message(gid, text, disable_notification=True)
                _live[gid] = {"day": day, "message_id": msg.message_id, "state": key}
                try:
                    await bot.pin_chat_message(gid, msg.message_id, disable_notification=True)
                except Exception as e:                      # botda pin huquqi bo'lmasa ham ishlayveradi
                    logging.info("Pin qilib bo'lmadi (%s): %s", gid, e)
            else:
                try:
                    await bot.edit_message_text(text, chat_id=gid, message_id=cur["message_id"])
                except TelegramBadRequest as e:
                    if "not modified" not in str(e):
                        logging.info("Jonli xabarni tahrirlab bo'lmadi (%s): %s", gid, e)
                cur["state"] = key
                if key == "done":
                    try:
                        await bot.unpin_chat_message(gid, message_id=cur["message_id"])
                    except Exception:
                        pass
            await _save_live(gid)
        except TelegramRetryAfter as e:
            logging.info("Jonli holat: Telegram kuting dedi (%s s)", e.retry_after)
            return
        except Exception:
            logging.exception("Jonli holat xatosi (%s)", gid)


@router.message(Command("hozir"), F.chat.type.in_(GROUP_TYPES))
async def group_now(message: Message):
    gid = message.chat.id
    data = _tt_cache.get(gid)
    if not data:
        row = await db.fetchrow("SELECT data FROM timetable WHERE group_id=?", gid)
        data = json.loads(row["data"]) if row else None
    if not data:
        await message.reply("Bu sinf uchun dars jadvali hali kiritilmagan. Admin ilovadagi «Jadval» bo‘limidan kiritadi.")
        return
    key, text = live_state({**data, "live": True}, message.chat.title or "Sinf", now_local())
    if key == "done":
        text += await homework_block(gid, data, now_local().date())
    if key is None:
        await message.reply("Hozir darslar boshlanmagan yoki bugun dars yo‘q.")
    else:
        await message.reply(text)


async def scheduler_loop(bot: Bot):
    while True:
        try:
            await scheduler_tick(bot)
        except Exception:
            logging.exception("Jadval xatosi")
        try:
            await live_tick(bot, now_local())
        except Exception:
            logging.exception("Jonli holat xatosi")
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


@router.message(Command("myid"), F.chat.type == ChatType.PRIVATE)
async def my_id(message: Message):
    await message.answer(f"Sizning Telegram ID raqamingiz: <code>{message.from_user.id}</code>\n\n"
                         "Direktor qilib belgilash uchun shu raqamni Render → Environment bo‘limidagi "
                         "<code>DIRECTOR_IDS</code> ga yozing.")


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
        "tasks": TASKS, "active": TASK_ACTIVE, "wake_idx": WAKE_TASK_INDEX, "book_idx": BOOK_TASK_INDEX,
        "director": is_director(user.id),
        "announcements": await unread_announcements(user.id),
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
                              "calendar": cal, "weeks": weeks, **(await child_extras(child, year, month))})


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
        stored = json.loads(r["tasks"])
        d_, p_ = task_counts(stored)
        st = stat.setdefault(r["child_id"], {"full": 0, "submitted": 0, "pages": 0, "done": 0, "of": n_active()})
        st["submitted"] += 1
        st["full"] += day_full(stored)
        st["done"] += d_
        st["of"] = p_ or n_active()
        st["pages"] += r["pages"] or 0
    items = []
    for c in kids:
        st = stat.get(c["id"], {"full": 0, "submitted": 0, "pages": 0, "done": 0, "of": n_active()})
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
        raw = json.loads(r["tasks"])
        stored = [bool(x) for x in raw][:n]
        d_, p_ = task_counts(raw)
        s_["submitted"] += 1
        s_["full"] += day_full(raw)
        s_["done"] += d_
        s_["of"] = p_ or n_active()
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
        if not TASK_ACTIVE[i]:
            continue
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
    # davrda tugatilgan kitoblar
    fin: dict = {}
    for b in await db.fetch("SELECT child_id FROM books WHERE finished BETWEEN ? AND ?", start.isoformat(), end.isoformat()):
        fin[b["child_id"]] = fin.get(b["child_id"], 0) + 1
    readers = [dict(p, _b=fin.get(p["id"], 0)) for p in pupils if fin.get(p["id"])]
    top_b, more_b = _leaders(readers, key=lambda x: x["_b"])
    book_leaders = {"leaders": [pub(p, f"{p['_b']} ta kitob") for p in top_b], "more": more_b,
                    "total": sum(fin.get(p["id"], 0) for p in pupils)}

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
        "books": book_leaders,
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
    live = data.get("live") is not False          # guruhga jonli dars holati (sukut bo'yicha yoqiq)
    return {"week": week, "bells": bells, "days": days, "lunch": lunch, "live": live}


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
    data["live"] = data.get("live") is not False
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
    _tt_cache[gid] = data          # jonli holat uchun xotiradagi nusxa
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
                      "done": task_counts(rep["tasks"])[0], "total": task_counts(rep["tasks"])[1] or n_active(),
                      "pages": rep["pages"] or 0})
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


# --- Maktab sozlamalari: vazifalar ro'yxati (faqat direktor) ---
def _require_director(request):
    if not is_director(request["user"].id):
        raise ApiError("Bu bo‘lim faqat direktor uchun. Direktor Render sozlamalarida DIRECTOR_IDS orqali belgilanadi.", 403)


async def api_tasks_get(request: web.Request):
    _require_director(request)
    return web.json_response({"tasks": [{"title": t, "active": a, "special": "wake" if i == WAKE_TASK_INDEX else
                                         ("book" if i == BOOK_TASK_INDEX else None)}
                                        for i, (t, a) in enumerate(zip(TASKS, TASK_ACTIVE))], "max": MAX_TASKS})


async def api_tasks_save(request: web.Request):
    """Nomini o'zgartirish, yoqish/o'chirish va oxiriga qo'shish mumkin. O'rinlarni almashtirish yoki
    butunlay o'chirish mumkin emas — o'tgan kunlardagi belgilar joyida qolishi uchun."""
    _require_director(request)
    body = await request.json()
    items = body.get("tasks")
    if not isinstance(items, list) or not (len(TASKS) <= len(items) <= MAX_TASKS):
        raise ApiError(f"Vazifalar soni {len(TASKS)} dan {MAX_TASKS} gacha bo‘lishi kerak (eskilarini o‘chirib bo‘lmaydi, faqat nofaol qilinadi).")
    clean = []
    for i, x in enumerate(items):
        title = " ".join(str((x or {}).get("title", "")).split())[:120]
        if len(title) < 2:
            raise ApiError(f"{i + 1}-vazifa nomi bo‘sh.")
        clean.append({"title": title, "active": bool((x or {}).get("active", True))})
    if not any(x["active"] for x in clean):
        raise ApiError("Kamida bitta vazifa faol bo‘lishi kerak.")
    await db.execute("INSERT INTO settings(key, value) VALUES('tasks', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                     json.dumps(clean, ensure_ascii=False))
    apply_task_settings(clean)
    return web.json_response({"ok": True, "tasks": clean})


# ---------------------------- Kitoblar javoni ----------------------------
async def _book_owned(request, book_id) -> dict:
    row = await db.fetchrow(
        "SELECT b.* FROM books b JOIN children c ON c.id = b.child_id WHERE b.id=? AND c.parent_id=?",
        _int(book_id), request["user"].id)
    if not row:
        raise ApiError("Kitob topilmadi.", 404)
    return row


async def api_books_get(request: web.Request):
    child = await _own_child(request, request.query.get("child_id"))
    rows = await db.fetch("SELECT id, title, author, started, finished FROM books WHERE child_id=? ORDER BY id DESC",
                          child["id"])
    sy = school_year_start(now_local().date()).isoformat()
    return web.json_response({
        "reading": [r for r in rows if not r["finished"]],
        "finished": [r for r in rows if r["finished"]],
        "finished_year": sum(1 for r in rows if r["finished"] and r["finished"] >= sy),
    })


async def api_books_add(request: web.Request):
    body = await request.json()
    child = await _own_child(request, body.get("child_id"))
    title = " ".join(str(body.get("title", "")).split())[:120]
    author = " ".join(str(body.get("author", "")).split())[:80]
    if len(title) < 2:
        raise ApiError("Kitob nomini yozing.")
    n = await db.fetchrow("SELECT COUNT(*) AS n FROM books WHERE child_id=? AND finished IS NULL", child["id"])
    if n and n["n"] >= 5:
        raise ApiError("Bir vaqtda ko‘pi bilan 5 ta kitob o‘qilyapti deb belgilash mumkin. Avval birini tugating.")
    row = await db.insert_returning(
        "INSERT INTO books(child_id, title, author, started) VALUES(?, ?, ?, ?) RETURNING id, title, author, started, finished",
        child["id"], title, author or None, today())
    return web.json_response(row)


async def api_books_finish(request: web.Request):
    book = await _book_owned(request, request.match_info["book_id"])
    finished = None if book["finished"] else today()      # qayta bosilsa — "o'qilmoqda" ga qaytadi
    await db.execute("UPDATE books SET finished=? WHERE id=?", finished, book["id"])
    return web.json_response({"id": book["id"], "finished": finished})


async def api_books_delete(request: web.Request):
    book = await _book_owned(request, request.match_info["book_id"])
    await db.execute("DELETE FROM books WHERE id=?", book["id"])
    return web.json_response({"ok": True})


# ---------------------------- Ketma-ketlik, nishonlar, zaif tomonlar ----------------------------
def school_year_start(d) -> "date":
    return datetime(d.year if d.month >= 9 else d.year - 1, 9, 1).date()


async def child_extras(child: dict, year: int, month: int) -> dict:
    rows = await db.fetch("SELECT day, tasks, pages, wake_time FROM reports WHERE child_id=? AND submitted_at IS NOT NULL "
                          "ORDER BY day", child["id"])
    days = {r["day"] for r in rows}
    t = now_local().date()
    # joriy ketma-ketlik: bugun hali yuborilmagan bo'lsa — kechadan sanaladi
    d = t if t.isoformat() in days else t - timedelta(days=1)
    streak = 0
    while d.isoformat() in days:
        streak += 1
        d -= timedelta(days=1)
    best, run, prev = 0, 0, None
    for r in rows:
        cur = datetime.strptime(r["day"], "%Y-%m-%d").date()
        run = run + 1 if prev and (cur - prev).days == 1 else 1
        best, prev = max(best, run), cur
    pages = sum(r["pages"] or 0 for r in rows)
    full = sum(1 for r in rows if day_full(json.loads(r["tasks"])))
    early = sum(1 for r in rows if r["wake_time"] and _mins(r["wake_time"]) <= 6 * 60)
    books = (await db.fetchrow("SELECT COUNT(*) AS n FROM books WHERE child_id=? AND finished IS NOT NULL",
                               child["id"]))["n"]
    # o'tgan oyning a'lochisi (sinfda 1-o'rin)
    py, pm = prev_month(t.year, t.month)
    top_last = False
    cm = await class_month(child["group_id"], py, pm)
    if cm["ranking"] and cm["ranking"][0]["pct"] > 0:
        best_pct = cm["ranking"][0]["pct"]
        top_last = any(r["id"] == child["id"] and r["pct"] == best_pct for r in cm["ranking"])

    def badge(key, icon, title, have, need):
        return {"key": key, "icon": icon, "title": title, "got": have >= need,
                "progress": min(100, round(100 * have / need)) if need else 100, "have": have, "need": need}
    badges = [
        badge("streak7", "🔥", "7 kun ketma-ket", best, 7),
        badge("streak30", "🔥", "30 kun ketma-ket", best, 30),
        badge("early", "☀️", "Erta turuvchi: 7 marta 6:00 gacha", early, 7),
        badge("full10", "⭐", "10 ta to‘liq kun", full, 10),
        badge("pages100", "📖", "100 bet o‘qidi", pages, 100),
        badge("pages500", "📚", "500 bet o‘qidi", pages, 500),
        badge("pages1000", "🏆", "1000 bet o‘qidi", pages, 1000),
        badge("book1", "📗", "Birinchi kitobini tugatdi", books, 1),
        badge("book5", "📚", "5 ta kitob tugatdi", books, 5),
        {"key": "top", "icon": "🏅", "title": f"{MONTHS[pm]} oyining a’lochisi (sinfda 1-o‘rin)", "got": top_last,
         "progress": 100 if top_last else 0, "have": int(top_last), "need": 1},
    ]
    # zaif tomonlar: tanlangan oy bo'yicha har bir faol vazifa
    m_days = month_days(year, month)
    m_rows = [r for r in rows if r["day"].startswith(f"{year:04d}-{month:02d}-")]
    task_stats = []
    for i, title in enumerate(TASKS):
        if not TASK_ACTIVE[i]:
            continue
        done = 0
        for r in m_rows:
            st = json.loads(r["tasks"])
            done += bool(i < len(st) and st[i])
        task_stats.append({"i": i, "title": title, "done": done, "pct": percent(done, m_days)})
    if task_stats and m_rows:
        lo = min(x["pct"] for x in task_stats)
        hi = max(x["pct"] for x in task_stats)
        for x in task_stats:
            x["weak"] = x["pct"] == lo and lo < hi
            x["strong"] = x["pct"] == hi and lo < hi
    return {"streak": streak, "best_streak": best, "badges": badges, "task_stats": task_stats,
            "totals": {"pages": pages, "full": full, "books": books, "days": len(days)}}


# ---------------------------- Uy vazifasi ----------------------------
async def api_homework_get(request: web.Request):
    gid, can_edit = await _timetable_access(request, request.query.get("group_id"))
    try:
        d1 = datetime.strptime(request.query.get("from", ""), "%Y-%m-%d").date()
        d2 = datetime.strptime(request.query.get("to", ""), "%Y-%m-%d").date()
    except ValueError:
        raise ApiError("Sana noto‘g‘ri.")
    if (d2 - d1).days > 14:
        raise ApiError("Ko‘pi bilan 2 haftalik oraliq.")
    items: dict = {}
    for r in await db.fetch("SELECT day, slot, text, author FROM homework WHERE group_id=? AND day BETWEEN ? AND ?",
                            gid, d1.isoformat(), d2.isoformat()):
        items.setdefault(r["day"], {})[str(r["slot"])] = {"text": r["text"], "author": r["author"]}
    return web.json_response({"items": items, "can_edit": can_edit})


async def api_homework_save(request: web.Request):
    body = await request.json()
    gid, can_edit = await _timetable_access(request, body.get("group_id"))
    if not can_edit:
        raise ApiError("Uy vazifasini faqat ustoz (guruh admini) yozadi.", 403)
    try:
        d = datetime.strptime(str(body.get("day", "")), "%Y-%m-%d").date()
    except ValueError:
        raise ApiError("Sana noto‘g‘ri.")
    slot = _int(body.get("slot"), "dars")
    if not 0 <= slot < TT_MAX_LESSONS:
        raise ApiError("Dars raqami noto‘g‘ri.")
    text = str(body.get("text", "")).strip()[:500]
    if not text:
        await db.execute("DELETE FROM homework WHERE group_id=? AND day=? AND slot=?", gid, d.isoformat(), slot)
        return web.json_response({"ok": True, "deleted": True})
    user = request["user"]
    who = " ".join(x for x in (user.first_name, user.last_name) if x)
    await db.execute(
        "INSERT INTO homework(group_id, day, slot, text, author, updated_at) VALUES(?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(group_id, day, slot) DO UPDATE SET text=excluded.text, author=excluded.author, updated_at=excluded.updated_at",
        gid, d.isoformat(), slot, text, who, now_local().strftime("%d.%m.%Y %H:%M"))
    return web.json_response({"ok": True})


async def homework_block(gid: int, data: dict, d) -> str:
    """Darslar tugaganda jonli xabar oxiriga qo'shiladigan uy vazifalari."""
    rows = await db.fetch("SELECT slot, text FROM homework WHERE group_id=? AND day=? ORDER BY slot", gid, d.isoformat())
    if not rows:
        return ""
    day = (data.get("days") or [])[d.weekday()] if d.weekday() < len(data.get("days") or []) else []
    lines = ["", "📝 <b>Bugungi uy vazifalari</b>"]
    for r in rows:
        l = day[r["slot"]] if r["slot"] < len(day) else None
        subj = esc(l["subject"]) if l else f"{r['slot'] + 1}-dars"
        lines.append(f"• <b>{subj}:</b> {esc(r['text'])}")
    return "\n".join(lines)


# ---------------------------- E'lonlar ----------------------------
async def group_parents(gid: int) -> list:
    rows = await db.fetch("SELECT user_id AS u FROM parent_groups WHERE group_id=? "
                          "UNION SELECT parent_id AS u FROM children WHERE group_id=?", gid, gid)
    return sorted({r["u"] for r in rows})


def ann_keyboard(ann_id: int, read: bool = False) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text="✅ O‘qildi" if read else "✅ O‘qidim", callback_data=f"ann:{ann_id}")]])


async def api_announce_create(request: web.Request):
    body = await request.json()
    gid = await _teacher_group(request, body.get("group_id"))
    text = str(body.get("text", "")).strip()[:2000]
    if len(text) < 3:
        raise ApiError("E’lon matnini yozing.")
    user = request["user"]
    who = " ".join(x for x in (user.first_name, user.last_name) if x)
    row = await db.insert_returning(
        "INSERT INTO announcements(group_id, text, author, created_at) VALUES(?, ?, ?, ?) RETURNING id",
        gid, text, who, now_local().strftime("%Y-%m-%d %H:%M"))
    group = await db.get_group(gid)
    msg = f"📢 <b>E’lon — {esc(group['title'] if group else 'sinf')}</b>\n\n{esc(text)}\n\n<i>{esc(who)}</i>"
    sent = failed = 0
    for pid in await group_parents(gid):
        try:
            await request.app["bot"].send_message(pid, msg, reply_markup=ann_keyboard(row["id"]))
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)
    return web.json_response({"id": row["id"], "sent": sent, "failed": failed})


async def api_announce_list(request: web.Request):
    gid = await _teacher_group(request, request.query.get("group_id"))
    parents = await group_parents(gid)
    names: dict = {}
    for c in await db.fetch("SELECT name, parent_id FROM children WHERE group_id=? ORDER BY name", gid):
        names.setdefault(c["parent_id"], []).append(c["name"])
    out = []
    for a in await db.fetch("SELECT * FROM announcements WHERE group_id=? ORDER BY id DESC LIMIT 20", gid):
        read = {r["user_id"] for r in await db.fetch("SELECT user_id FROM ann_reads WHERE ann_id=?", a["id"])}
        unread = [", ".join(names.get(p, [])) or "ota-ona" for p in parents if p not in read]
        out.append({"id": a["id"], "text": a["text"], "author": a["author"], "created_at": a["created_at"],
                    "total": len(parents), "read": sum(1 for p in parents if p in read), "unread": sorted(unread)})
    return web.json_response({"items": out})


async def mark_read(ann_id: int, user_id: int):
    await db.execute("INSERT INTO ann_reads(ann_id, user_id, read_at) VALUES(?, ?, ?) ON CONFLICT DO NOTHING",
                     ann_id, user_id, now_local().strftime("%Y-%m-%d %H:%M"))


async def api_announce_read(request: web.Request):
    ann_id = _int(request.match_info["ann_id"])
    a = await db.fetchrow("SELECT group_id FROM announcements WHERE id=?", ann_id)
    if not a or request["user"].id not in await group_parents(a["group_id"]):
        raise ApiError("E’lon topilmadi.", 404)
    await mark_read(ann_id, request["user"].id)
    return web.json_response({"ok": True})


async def unread_announcements(user_id: int) -> list:
    since = (now_local() - timedelta(days=30)).strftime("%Y-%m-%d")
    rows = await db.fetch(
        "SELECT a.id, a.text, a.author, a.created_at, g.title FROM announcements a JOIN groups g ON g.chat_id = a.group_id "
        "WHERE a.created_at >= ? AND a.group_id IN (SELECT group_id FROM parent_groups WHERE user_id=? "
        "UNION SELECT group_id FROM children WHERE parent_id=?) "
        "AND a.id NOT IN (SELECT ann_id FROM ann_reads WHERE user_id=?) ORDER BY a.id DESC LIMIT 5",
        since, user_id, user_id, user_id)
    return rows


@router.callback_query(F.data.startswith("ann:"))
async def cb_ann_read(call: CallbackQuery):
    try:
        ann_id = int(call.data.split(":")[1])
        await mark_read(ann_id, call.from_user.id)
        await call.answer("Rahmat! O‘qilgan deb belgilandi.")
        await call.message.edit_reply_markup(reply_markup=ann_keyboard(ann_id, read=True))
    except TelegramBadRequest:
        pass
    except Exception:
        logging.exception("E'lonni belgilab bo'lmadi")


# ---------------------------- Excel hisobot ----------------------------
async def build_excel(group_ids: list, school_title: str) -> bytes:
    """Kitob betlari (kun/hafta/oy/o'quv yili), tugatilgan kitoblar va natijalar."""
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    t = now_local().date()
    sy = school_year_start(t)
    wk = week_start(t)
    m1 = t.replace(day=1)
    groups = {g["chat_id"]: g["title"] for g in await db.all_groups() if g["chat_id"] in group_ids}
    gids = sorted(groups, key=lambda g: groups[g])
    kids = [c for c in await db.fetch("SELECT id, name, group_id FROM children ORDER BY name") if c["group_id"] in groups]
    kid_g = {c["id"]: c["group_id"] for c in kids}
    reps = [r for r in await db.fetch("SELECT child_id, day, pages FROM reports WHERE day BETWEEN ? AND ? "
                                      "AND submitted_at IS NOT NULL", sy.isoformat(), t.isoformat())
            if r["child_id"] in kid_g]
    books = [b for b in await db.fetch("SELECT child_id, finished FROM books WHERE finished BETWEEN ? AND ?",
                                       sy.isoformat(), t.isoformat()) if b["child_id"] in kid_g]
    sc_m = await period_scores(kids, m1, t)

    def pages_of(pred, by="group"):
        out: dict = {}
        for r in reps:
            if pred(r["day"]):
                k = kid_g[r["child_id"]] if by == "group" else r["child_id"]
                out[k] = out.get(k, 0) + (r["pages"] or 0)
        return out

    is_today = lambda d: d == t.isoformat()
    is_week = lambda d: d >= wk.isoformat()
    is_month = lambda d: d >= m1.isoformat()
    is_year = lambda d: True

    head = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="1F2A44")
    soft = PatternFill("solid", fgColor="FDF0DC")
    thin = Side(style="thin", color="D5DAE3")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    wb = Workbook()

    def table(ws, row, headers, rows_, total=False, widths=None):
        for j, h in enumerate(headers, 1):
            c = ws.cell(row=row, column=j, value=h)
            c.font, c.fill, c.border = head, fill, border
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        r0 = row + 1
        for i, vals in enumerate(rows_):
            for j, v in enumerate(vals, 1):
                c = ws.cell(row=r0 + i, column=j, value=v)
                c.border = border
        if total and rows_:
            tr = r0 + len(rows_)
            ws.cell(row=tr, column=1, value="Jami").font = Font(bold=True)
            for j in range(2, len(headers) + 1):
                col = get_column_letter(j)
                c = ws.cell(row=tr, column=j, value=f"=SUM({col}{r0}:{col}{tr - 1})")
                c.font, c.fill, c.border = Font(bold=True), soft, border
        for j, w in enumerate(widths or [], 1):
            ws.column_dimensions[get_column_letter(j)].width = w
        ws.freeze_panes = ws.cell(row=row + 1, column=2)
        return r0 + len(rows_) + (1 if total else 0)

    # 1) Umumiy
    ws = wb.active
    ws.title = "Umumiy"
    ws["A1"] = f"{school_title}: kitobxonlik va natijalar hisoboti"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = f"Tuzilgan sana: {t.strftime('%d.%m.%Y')}. O‘quv yili {sy.year}–{sy.year + 1} (1-sentabrdan)."
    bt, bw, bm, by_ = (pages_of(f) for f in (is_today, is_week, is_month, is_year))
    bk_y: dict = {}
    bk_m: dict = {}
    for b in books:
        g = kid_g[b["child_id"]]
        bk_y[g] = bk_y.get(g, 0) + 1
        if b["finished"] >= m1.isoformat():
            bk_m[g] = bk_m.get(g, 0) + 1
    rows_ = []
    for g in gids:
        ps = [c for c in kids if c["group_id"] == g]
        avg = round(sum(sc_m[c["id"]]["pct"] for c in ps) / len(ps)) if ps else 0
        rows_.append([groups[g], len(ps), bt.get(g, 0), bw.get(g, 0), bm.get(g, 0), by_.get(g, 0),
                      bk_m.get(g, 0), bk_y.get(g, 0), avg])
    month_name = MONTHS[t.month]
    end = table(ws, 4, ["Sinf", "O‘quvchilar", "Bugun (bet)", "Shu hafta (bet)", f"{month_name} (bet)",
                        "O‘quv yili (bet)", f"{month_name}: tugatilgan kitob", "O‘quv yili: tugatilgan kitob",
                        f"{month_name}: o‘rtacha natija, %"], rows_, total=True,
                widths=[18, 12, 12, 14, 14, 16, 16, 18, 18])
    if rows_:   # o'rtacha natija ustuni uchun SUM emas, AVERAGE
        col = get_column_letter(9)
        ws.cell(row=end - 1, column=9, value=f"=ROUND(AVERAGE({col}5:{col}{end - 2}),0)")

    # 2) Kunlik betlar
    ws = wb.create_sheet("Kunlik betlar")
    per_day: dict = {}
    for r in reps:
        k = (r["day"], kid_g[r["child_id"]])
        per_day[k] = per_day.get(k, 0) + (r["pages"] or 0)
    rows_ = []
    d = sy
    wdn = ["Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya"]
    while d <= t:
        rows_.append([d.strftime("%d.%m.%Y"), wdn[d.weekday()]] + [per_day.get((d.isoformat(), g), 0) for g in gids])
        d += timedelta(days=1)
    hdr = ["Sana", "Kun"] + [groups[g] for g in gids] + ["Jami"]
    for rr in rows_:
        rr.append(None)
    last = table(ws, 1, hdr, rows_, widths=[12, 6] + [12] * len(gids) + [10])
    tot_col = len(hdr)
    for i in range(len(rows_)):
        rr = 2 + i
        if gids:
            ws.cell(row=rr, column=tot_col, value=f"=SUM({get_column_letter(3)}{rr}:{get_column_letter(tot_col - 1)}{rr})").font = Font(bold=True)
    tr = last
    ws.cell(row=tr, column=1, value="Jami").font = Font(bold=True)
    for j in range(3, tot_col + 1):
        col = get_column_letter(j)
        c = ws.cell(row=tr, column=j, value=f"=SUM({col}2:{col}{tr - 1})")
        c.font, c.fill = Font(bold=True), soft

    # 3) Haftalik va 4) Oylik betlar
    def grouped(sheet, keyf, labelf):
        ws_ = wb.create_sheet(sheet)
        agg: dict = {}
        order = []
        for r in reps:
            key = keyf(datetime.strptime(r["day"], "%Y-%m-%d").date())
            if key not in agg:
                agg[key] = {}
            g = kid_g[r["child_id"]]
            agg[key][g] = agg[key].get(g, 0) + (r["pages"] or 0)
        d_ = sy
        while d_ <= t:
            k = keyf(d_)
            if k not in order:
                order.append(k)
            d_ += timedelta(days=1)
        rows2 = [[labelf(k)] + [agg.get(k, {}).get(g, 0) for g in gids] + [None] for k in order]
        hdr2 = [sheet.split()[0]] + [groups[g] for g in gids] + ["Jami"]
        last2 = table(ws_, 1, hdr2, rows2, widths=[26] + [12] * len(gids) + [10])
        tc = len(hdr2)
        for i in range(len(rows2)):
            rr = 2 + i
            if gids:
                ws_.cell(row=rr, column=tc, value=f"=SUM(B{rr}:{get_column_letter(tc - 1)}{rr})").font = Font(bold=True)
        ws_.cell(row=last2, column=1, value="Jami").font = Font(bold=True)
        for j in range(2, tc + 1):
            col = get_column_letter(j)
            c = ws_.cell(row=last2, column=j, value=f"=SUM({col}2:{col}{last2 - 1})")
            c.font, c.fill = Font(bold=True), soft
    grouped("Haftalik betlar", lambda d_: week_start(d_),
            lambda k: f"{_uz_day(k)} – {_uz_day(k + timedelta(days=6))}")
    grouped("Oylik betlar", lambda d_: (d_.year, d_.month), lambda k: f"{MONTHS[k[1]]} {k[0]}")

    # 5) O'quvchilar
    ws = wb.create_sheet("O‘quvchilar")
    pt, pw, pm_, py_ = (pages_of(f, by="child") for f in (is_today, is_week, is_month, is_year))
    bkc: dict = {}
    for b in books:
        bkc[b["child_id"]] = bkc.get(b["child_id"], 0) + 1
    rows_ = []
    for c in sorted(kids, key=lambda c: (groups[c["group_id"]], c["name"])):
        s_ = sc_m[c["id"]]
        rows_.append([c["name"], groups[c["group_id"]], pt.get(c["id"], 0), pw.get(c["id"], 0), pm_.get(c["id"], 0),
                      py_.get(c["id"], 0), bkc.get(c["id"], 0), s_["pct"], s_["full"], s_["submitted"],
                      s_.get("insho"), s_.get("xulq")])
    table(ws, 1, ["O‘quvchi", "Sinf", "Bugun (bet)", "Shu hafta (bet)", f"{month_name} (bet)", "O‘quv yili (bet)",
                  "Tugatilgan kitoblar (yil)", f"{month_name}: natija, %", f"{month_name}: to‘liq kunlar",
                  f"{month_name}: yuborilgan kunlar", "Insho (o‘rt.)", "Xulq (o‘rt.)"], rows_,
          widths=[28, 14, 11, 13, 13, 14, 14, 14, 14, 14, 11, 11])
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


async def send_excel(bot: Bot, user_id: int, group_ids: list, title: str):
    from aiogram.types import BufferedInputFile
    data = await build_excel(group_ids, title)
    slug = re.sub(r"[^0-9A-Za-z\u0400-\u04FF]+", "_", title).strip("_") or "hisobot"
    fname = f"{slug}_{now_local().strftime('%Y-%m-%d')}.xlsx"
    await bot.send_document(user_id, BufferedInputFile(data, filename=fname),
                            caption=f"📊 {esc(title)}: kitobxonlik va natijalar hisoboti ({now_local().strftime('%d.%m.%Y')})")


async def api_export(request: web.Request):
    body = await request.json()
    user = request["user"]
    if body.get("scope") == "school":
        _require_director(request)
        gids = [g["chat_id"] for g in await db.all_groups()]
        title = "Maktab"
    else:
        gid = await _teacher_group(request, body.get("group_id"))
        gids = [gid]
        g = await db.get_group(gid)
        title = g["title"] if g else "Sinf"
    try:
        await send_excel(request.app["bot"], user.id, gids, title)
    except Exception:
        logging.exception("Excel yuborib bo'lmadi")
        raise ApiError("Faylni yuborib bo‘lmadi. Botga shaxsiy chatda /start yozib, qayta urinib ko‘ring.", 502)
    return web.json_response({"ok": True})


@router.message(Command("excel"), F.chat.type == ChatType.PRIVATE)
async def cmd_excel(message: Message, bot: Bot):
    if not is_director(message.from_user.id):
        await message.answer("Butun maktab hisoboti faqat direktor uchun. Sinf hisobotini ilovadagi «Sinf» bo‘limidan olasiz.")
        return
    await message.answer("⏳ Hisobot tayyorlanmoqda…")
    await send_excel(bot, message.from_user.id, [g["chat_id"] for g in await db.all_groups()], "Maktab")


# ---------------------------- Zaxira nusxa ----------------------------
BACKUP_TABLES = ["groups", "parents", "parent_groups", "children", "reports", "monthly_sent", "jobs_done", "timetable",
                 "weekly_grades", "live_status", "msg_rotation", "settings", "books", "homework", "announcements",
                 "ann_reads"]


async def build_backup() -> bytes:
    import gzip
    data = {"created": now_local().isoformat(timespec="seconds"), "tables": {}}
    for tname in BACKUP_TABLES:
        data["tables"][tname] = await db.fetch(f"SELECT * FROM {tname}")
    return gzip.compress(json.dumps(data, ensure_ascii=False, default=str).encode())


async def send_backup(bot: Bot, user_ids) -> int:
    from aiogram.types import BufferedInputFile
    blob = await build_backup()
    sent = 0
    for uid in user_ids:
        try:
            await bot.send_document(uid, BufferedInputFile(blob, filename=f"zaxira_{now_local().strftime('%Y-%m-%d')}.json.gz"),
                                    caption="💾 Bot ma’lumotlarining zaxira nusxasi. Bu faylni saqlab qo‘ying — "
                                            "kerak bo‘lsa hamma ma’lumot shundan tiklanadi.")
            sent += 1
        except Exception:
            logging.exception("Zaxira nusxani %s ga yuborib bo'lmadi", uid)
    return sent


@router.message(Command("zaxira"), F.chat.type == ChatType.PRIVATE)
async def cmd_backup(message: Message, bot: Bot):
    if not is_director(message.from_user.id):
        await message.answer("Zaxira nusxa faqat direktorga yuboriladi.")
        return
    await send_backup(bot, [message.from_user.id])


async def restore_backup(path: str):
    """python bot.py restore zaxira.json.gz — barcha jadvallarni fayldagi holatga qaytaradi."""
    import gzip
    with gzip.open(path, "rt", encoding="utf-8") as f:
        data = json.load(f)
    await db.connect()
    for tname in reversed(BACKUP_TABLES):
        await db.execute(f"DELETE FROM {tname}")
    for tname in BACKUP_TABLES:
        for row in data["tables"].get(tname, []):
            cols = list(row)
            await db.execute(f"INSERT INTO {tname}({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
                             *[row[c] for c in cols])
    if db.pg:
        for tname in ("children", "books", "announcements"):
            await db.execute(f"SELECT setval(pg_get_serial_sequence('{tname}', 'id'), "
                             f"COALESCE((SELECT MAX(id) FROM {tname}), 1))")
    await db.close()
    print("Tiklandi:", {k: len(v) for k, v in data["tables"].items()})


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
    app.router.add_get("/api/books", api_books_get)
    app.router.add_post("/api/books", api_books_add)
    app.router.add_post("/api/books/{book_id}/finish", api_books_finish)
    app.router.add_delete("/api/books/{book_id}", api_books_delete)
    app.router.add_get("/api/homework", api_homework_get)
    app.router.add_post("/api/homework", api_homework_save)
    app.router.add_post("/api/announce", api_announce_create)
    app.router.add_get("/api/announce", api_announce_list)
    app.router.add_post("/api/announce/{ann_id}/read", api_announce_read)
    app.router.add_post("/api/export", api_export)
    app.router.add_get("/api/settings/tasks", api_tasks_get)
    app.router.add_post("/api/settings/tasks", api_tasks_save)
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
    await load_settings()
    await load_live_cache()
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
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "restore":
        asyncio.run(restore_backup(sys.argv[2]))
    else:
        main()
