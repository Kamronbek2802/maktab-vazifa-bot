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
import hmac
import html
import json
import math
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
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.filters import JOIN_TRANSITION, LEAVE_TRANSITION, ChatMemberUpdatedFilter, Command, CommandObject, CommandStart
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
# Bot turi (Render → Environment → BOT_PROFILE). Bo'sh — asosiy maktab; "0" — 0-sinflar uchun alohida bot:
# badantarbiya, ehson va insho yo'q. Har bir bot o'z tokeni va o'z bazasi bilan mustaqil ishlaydi.
BOT_PROFILE = (os.getenv("BOT_PROFILE") or "").strip().lower()
ZERO = BOT_PROFILE in ("0", "0sinf", "0-sinf", "zero")
if ZERO:
    TASKS = [t for t in TASKS if not t.startswith(("Badantarbiya", "Ehson"))]
TASK_ACTIVE = [True] * len(TASKS)   # Direktor ilovada vazifani o'chirsa — False (tarix joyida qoladi)
MAX_TASKS = 15
WAKE_TASK_INDEX = 0          # Uyg'onish vaqti yoziladigan vazifa (0 = 1-vazifa). Kerak bo'lmasa: None
BOOK_MIN_PAGES = 10          # «Kitob o'qish» vazifasi kamida shuncha bet yozilgandagina bajarilgan hisoblanadi
BOOK_TASK_INDEX = next((i for i, t in enumerate(TASKS) if t.startswith("Kitob")), None)  # kitob betlari yoziladigan vazifa
MONTHLY_SEND_HOUR = 9        # Oylik hisobot oyning oxirgi kuni DEADLINE_HOUR da yuboriladi; o'tkazib yuborilsa — 1-kuni shu soatda
REMIND_HOUR = 10             # Shu soatda guruhga eslatma: hali topshirmagan ota-onalar belgilanadi (teg)
PRIVATE_REMIND_HOUR = 18     # Shu soatda hali topshirmaganlarga shaxsiy eslatma
BIRTHDAY_HOUR = 8            # Shu soatda: bolalar tug'ilgan kuni — koordinatorga, koordinatorlarniki — bosh koordinatorga
SIGNAL_HOUR = 9              # Dushanba shu soatda: pasayayotgan sinflar — bosh koordinatorga
SIGNAL_DROP = 5              # Natija 2 hafta ketma-ket jami kamida shuncha foizga tushsa — signal
ATTENDANCE_DROP = 5          # Davomat o'tgan haftaga nisbatan shuncha foizga tushsa — signal
ATTENTION_HOUR = 9           # Shu soatda koordinatorga: ketma-ket bir necha kun yubormagan bolalar ro'yxati
ATTENTION_DAYS = 3           # Necha ish kuni ketma-ket yubormasa "e'tibor kerak" ro'yxatiga tushadi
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
if ZERO:
    WEEKLY_ITEMS.pop("insho")   # 0-sinflarda insho yo'q
APP_SUBTITLE = "0-sinflar" if ZERO else ""
# Ikkinchi bot (masalan 0-sinflar boti) — ilova tepasida unga o'tish tugmasi. Render → Environment:
# OTHER_BOT = ikkinchi botning username'i (@ belgisisiz), OTHER_BOT_LABEL — tugma yozuvi (ixtiyoriy).
OTHER_BOT = re.sub(r"[^A-Za-z0-9_]", "", (os.getenv("OTHER_BOT") or "").replace("https://t.me/", ""))
OTHER_BOT_LABEL = (os.getenv("OTHER_BOT_LABEL") or ("1–11 sinflar" if ZERO else "0-sinflar")).strip()[:24]
OTHER_BOT_URL = f"https://t.me/{OTHER_BOT}?startapp" if OTHER_BOT else ""
BOT_USERNAME = ""           # ishga tushganda get_me() dan; oila ilovasidagi «🏫 Maktab» tugmasi uchun
WEEKLY_PHRASE = " va ".join(t.split("-")[0].lower() for t in WEEKLY_ITEMS.values())   # "insho va xulq" / "xulq"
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
# Maktab nomi: ilovada, guruh xabarlari imzosida, sertifikat va Excel'da. Render'da SCHOOL_NAME bilan o'zgartiriladi.
SCHOOL_NAME = (os.getenv("SCHOOL_NAME") or "Yuksalish maktabi").strip()
PORT = int(os.getenv("PORT", "8080"))
WEBAPP_DIR = Path(__file__).parent / "webapp"
WEBHOOK_SECRET = hashlib.sha256(BOT_TOKEN.encode()).hexdigest()[:32]

logging.basicConfig(level=logging.INFO)


# ---------------------------- 🛠 Xatolar jurnali ----------------------------
# Har bir ERROR (logging.exception) xotiraga yoziladi; har daqiqa bazaga (settings: errlog) qo'shiladi — server qayta ishga tushsa ham saqlanadi.
# Bosh koordinator ilovada ko'radi (Maktab → Sozlamalar); ERR_REPORT_ON bo'lsa — har kuni 08:00 da kechagi xatolar qisqa xabar bo'lib keladi.
_err_new: list = []
ERR_REPORT_ON = True        # botga kunlik xabar (08:00, faqat xato bo‘lgan kunlari) — matni tasdiqlangan (2026-11-05)


class _ErrCollector(logging.Handler):
    def emit(self, rec):
        try:
            if rec.levelno < logging.ERROR or len(_err_new) > 500:
                return
            exc = rec.exc_info[1] if rec.exc_info else None
            where = ""
            if rec.exc_info and rec.exc_info[2]:
                tb = rec.exc_info[2]
                while tb.tb_next:
                    tb = tb.tb_next
                where = f"{tb.tb_frame.f_code.co_name}:{tb.tb_lineno}"
            msg = rec.getMessage().splitlines()[0][:160]
            _err_new.append({"at": datetime.now(TIMEZONE).strftime("%Y-%m-%d %H:%M"),
                             "src": "oila" if rec.name.startswith("oila") else "maktab", "msg": msg,
                             "exc": f"{type(exc).__name__}: {str(exc)[:160]}" if exc else "", "where": where})
        except Exception:
            pass


logging.getLogger().addHandler(_ErrCollector())
router = Router()
GROUP_TYPES = {ChatType.GROUP, ChatType.SUPERGROUP}
ANON_ADMIN_ID = 1087968824  # Telegram'ning "Group Anonymous Bot" id'si


# Guruhga yuborilayotgan xabar turi (mavzuni tanlash uchun) — pastdagi "Mavzular" bo'limiga qarang
import contextvars
import functools
_send_kind = contextvars.ContextVar("send_kind", default="main")


def as_kind(kind: str):
    """Funksiya ichida guruhga yuborilgan xabarlar shu turdagi mavzuga ketadi (aiogram handlerlariga qo'llanmaydi)."""
    def deco(fn):
        @functools.wraps(fn)
        async def wrapper(*a, **k):
            tok = _send_kind.set(kind)
            try:
                return await fn(*a, **k)
            finally:
                _send_kind.reset(tok)
        return wrapper
    return deco


class send_kind:
    def __init__(self, kind): self.kind = kind
    def __enter__(self): self.tok = _send_kind.set(self.kind)
    def __exit__(self, *exc): _send_kind.reset(self.tok)


def signed(text: str) -> str:
    """Bot xabarlari oxiridagi maktab imzosi."""
    return f"{text}\n\n<i>🧡 {esc(SCHOOL_NAME)}</i>" if SCHOOL_NAME else text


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


# Guruh turi: "main" — 1–11 sinflar, "zero" — 0-sinflar. Direktor guruhni tasdiqlashda tanlaydi.
# 0-sinflarda TASK_ZERO[i]=False bo'lgan vazifalar (sukut bo'yicha Badantarbiya, Ehson) ko'rinmaydi, insho ham yo'q.
GROUP_KINDS = {"main": "1–11 sinf", "zero": "0-sinf"}
_group_kind: dict = {}      # guruh -> tur (xotirada; bazadan yuklanadi)


def _zero_default(title: str) -> bool:
    return not str(title).startswith(("Badantarbiya", "Ehson"))


TASK_ZERO = [_zero_default(t) for t in TASKS]


def gkind(gid) -> str:
    return _group_kind.get(gid, "main")


def task_mask(kind: str = "main") -> list:
    return [TASK_ACTIVE[i] and (kind != "zero" or TASK_ZERO[i]) for i in range(len(TASKS))]


# ---------------------------- ☀️ Quyosh chiqishi va uyg'onish bali ----------------------------
# Ota-ona uyg'onish vaqtini yozadi. Quyoshdan oldin — to'liq ball; quyoshdan keyin har 30 daqiqa — chorak ball kamayadi:
# 0–30 daqiqa kech — 0.75, 30–60 — 0.5, 60–90 — 0.25, 90 daqiqadan kech — 0. Quyosh chiqishi maktab joylashgan shahar bo'yicha hisoblanadi.
UZ_GEO = {"toshkent": ("Toshkent", 41.2995, 69.2401), "samarqand": ("Samarqand", 39.6542, 66.9597), "buxoro": ("Buxoro", 39.7747, 64.4286),
          "andijon": ("Andijon", 40.7821, 72.3442), "fargona": ("Farg‘ona", 40.3842, 71.7843), "namangan": ("Namangan", 40.9983, 71.6726),
          "qarshi": ("Qarshi", 38.8605, 65.7891), "termiz": ("Termiz", 37.2242, 67.2783), "nukus": ("Nukus", 42.4531, 59.6103),
          "urganch": ("Urganch", 41.5500, 60.6333), "xiva": ("Xiva", 41.3783, 60.3639), "jizzax": ("Jizzax", 40.1158, 67.8422),
          "guliston": ("Guliston", 40.4897, 68.7842), "navoiy": ("Navoiy", 40.0844, 65.3792), "nurafshon": ("Nurafshon", 41.0400, 69.3600),
          "chirchiq": ("Chirchiq", 41.4689, 69.5822), "angren": ("Angren", 41.0167, 70.1433), "olmaliq": ("Olmaliq", 40.8444, 69.5983),
          "qoqon": ("Qo‘qon", 40.5283, 70.9428), "margilon": ("Marg‘ilon", 40.4711, 71.7246), "shahrisabz": ("Shahrisabz", 39.0578, 66.8342)}
WAKE_STEP_MIN = 30           # quyoshdan keyin har shuncha daqiqa — chorak ball kamayadi
_geo = {"key": "toshkent"}


def sunrise_minutes(day, lat: float, lon: float, tz_hours: float = 5.0):
    """Quyosh chiqishi (mahalliy vaqt, daqiqalarda) — NOAA (Meeus) formulasi, aniqligi ±2 daqiqa. day: date yoki 'YYYY-MM-DD'."""
    if isinstance(day, str):
        day = datetime.strptime(day[:10], "%Y-%m-%d").date()
    jd = day.toordinal() + 1721424.5 + 0.5 - tz_hours / 24          # yarim tun (mahalliy) uchun Julian kun
    t = (jd - 2451545.0) / 36525.0
    L0 = (280.46646 + t * (36000.76983 + t * 0.0003032)) % 360
    M = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    Mr = math.radians(M)
    C = math.sin(Mr) * (1.914602 - t * (0.004817 + 0.000014 * t)) + math.sin(2 * Mr) * (0.019993 - 0.000101 * t) + math.sin(3 * Mr) * 0.000289
    true_long = L0 + C
    omega = 125.04 - 1934.136 * t
    lam = true_long - 0.00569 - 0.00478 * math.sin(math.radians(omega))
    eps0 = 23 + (26 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60) / 60
    eps = eps0 + 0.00256 * math.cos(math.radians(omega))
    decl = math.degrees(math.asin(math.sin(math.radians(eps)) * math.sin(math.radians(lam))))
    y = math.tan(math.radians(eps / 2)) ** 2
    L0r, Mr2, er = math.radians(L0), math.radians(M), e
    eq_t = 4 * math.degrees(y * math.sin(2 * L0r) - 2 * er * math.sin(Mr2) + 4 * er * y * math.sin(Mr2) * math.cos(2 * L0r)
                            - 0.5 * y * y * math.sin(4 * L0r) - 1.25 * er * er * math.sin(2 * Mr2))
    try:
        ha = math.degrees(math.acos(math.cos(math.radians(90.833)) / (math.cos(math.radians(lat)) * math.cos(math.radians(decl)))
                                    - math.tan(math.radians(lat)) * math.tan(math.radians(decl))))
    except ValueError:
        return None
    return round(720 - 4 * (lon + ha) - eq_t + tz_hours * 60)


def sunrise_str(day=None) -> str:
    """Bugungi (yoki berilgan kundagi) quyosh chiqishi 'H:MM' — sozlangan shahar bo'yicha."""
    g = UZ_GEO.get(_geo.get("key") or "toshkent") or UZ_GEO["toshkent"]
    m = sunrise_minutes(day or now_local().date(), g[1], g[2])
    return f"{m // 60}:{m % 60:02d}" if m is not None else ""


def wake_credit(wake_time, day) -> float:
    """Uyg'onish vaqtiga ko'ra vazifa bali: quyoshdan oldin 1.0; keyin har 30 daqiqa — 0.25 kam; 90+ daqiqa — 0."""
    if not wake_time:
        return 1.0
    try:
        h, m = str(wake_time).split(":")
        w = int(h) * 60 + int(m)
    except ValueError:
        return 1.0
    g = UZ_GEO.get(_geo.get("key") or "toshkent") or UZ_GEO["toshkent"]
    sr = sunrise_minutes(day, g[1], g[2])
    if sr is None or w <= sr:
        return 1.0
    late = w - sr
    return max(0.0, 1.0 - 0.25 * (1 + (late - 1) // WAKE_STEP_MIN))


def wake_note(wake_time, day) -> str:
    """Ota-onaga izoh: «quyoshdan 25 daqiqa oldin — to‘liq ball» / «quyoshdan 40 daqiqa keyin — yarim ball»."""
    if not wake_time:
        return ""
    g = UZ_GEO.get(_geo.get("key") or "toshkent") or UZ_GEO["toshkent"]
    sr = sunrise_minutes(day, g[1], g[2])
    h, m = str(wake_time).split(":")
    w = int(h) * 60 + int(m)
    if sr is None:
        return ""
    cr = wake_credit(wake_time, day)
    if w <= sr:
        return f"quyoshdan {sr - w} daqiqa oldin — to‘liq ball ✓" if sr - w else "quyosh chiqishi bilan — to‘liq ball ✓"
    name = {0.75: "¾ ball", 0.5: "yarim ball", 0.25: "¼ ball", 0.0: "ball yo‘q"}[cr]
    return f"quyoshdan {w - sr} daqiqa keyin — {name}"


def tasks_scored(r) -> list:
    """Hisob uchun vazifalar ro'yxati: uyg'onish vazifasi bool emas, balki uyg'onish vaqtiga ko'ra 0…1 ball.
    r: {tasks (json yoki ro'yxat), wake_time, day}. Saqlanadigan yozuv o'zgarmaydi."""
    t = r["tasks"]
    t = list(json.loads(t) if isinstance(t, str) else t)
    w = r.get("wake_time") if isinstance(r, dict) else r["wake_time"]
    d = r.get("day") if isinstance(r, dict) else r["day"]
    if WAKE_TASK_INDEX is not None and WAKE_TASK_INDEX < len(t) and t[WAKE_TASK_INDEX] and w and d:
        t[WAKE_TASK_INDEX] = wake_credit(w, d)
    return t


def _num(x):
    """6.0 -> 6, 6.75 -> 6.75"""
    return int(x) if float(x).is_integer() else round(float(x), 2)


def task_counts(stored, kind: str = "main") -> tuple:
    """(bajarilgan, mumkin) — faqat FAOL vazifalar va o'sha kuni mavjud bo'lgan vazifalar bo'yicha.
    Yangi vazifa qo'shilsa o'tgan kunlar o'zgarmaydi; vazifa o'chirilsa — hisobdan chiqadi.
    0-sinf guruhlarida 0-sinfga tegishli bo'lmagan vazifalar hisobga kirmaydi.
    Uyg'onish vazifasi (tasks_scored orqali) 0…1 oralig'ida bo'lishi mumkin — natija kasr bo'lishi mumkin."""
    tasks = [min(1.0, max(0.0, float(x))) if isinstance(x, (int, float)) and not isinstance(x, bool) else float(bool(x)) for x in stored][: len(TASKS)]
    m = task_mask(kind)
    idx = [i for i in range(len(tasks)) if m[i]]
    return _num(sum(tasks[i] for i in idx)), len(idx)


def n_active(kind: str = "main") -> int:
    return sum(task_mask(kind))


def weekly_items(kind: str = "main") -> dict:
    return {k: v for k, v in WEEKLY_ITEMS.items() if not (kind == "zero" and k == "insho")}


def apply_task_settings(items: list):
    """[{title, active, zero}] -> TASKS / TASK_ACTIVE / TASK_ZERO (ro'yxat obyektlari joyida yangilanadi)."""
    TASKS[:] = [str(x["title"]) for x in items]
    TASK_ACTIVE[:] = [bool(x.get("active", True)) for x in items]
    TASK_ZERO[:] = [bool(x["zero"]) if "zero" in x else _zero_default(x["title"]) for x in items]


async def load_settings():
    row = await db.fetchrow("SELECT value FROM settings WHERE key='tasks'")
    if row:
        try:
            apply_task_settings(json.loads(row["value"]))
        except Exception:
            logging.exception("Vazifalar sozlamasini o'qib bo'lmadi — standart ro'yxat ishlatiladi")


def day_full(stored, kind: str = "main") -> bool:
    """Kun to'liq bajarilganmi — o'sha kuni amalda bo'lgan faol vazifalar bo'yicha."""
    done, possible = task_counts(stored, kind)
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
CREATE TABLE IF NOT EXISTS coordinators (group_id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, name TEXT, assigned_at TEXT, assigned_by INTEGER);
CREATE TABLE IF NOT EXISTS staff_birthdays (user_id INTEGER PRIMARY KEY, birthday TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS coord_tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, note TEXT, due_at TEXT NOT NULL, scope TEXT, created_by INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS coord_task_users (task_id INTEGER NOT NULL, user_id INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'open', done_at TEXT, report TEXT, r30 INTEGER NOT NULL DEFAULT 0, warned_at TEXT, PRIMARY KEY (task_id, user_id));
CREATE TABLE IF NOT EXISTS meetings (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, at TEXT NOT NULL, place TEXT, agenda TEXT, scope TEXT, created_by INTEGER, created_at TEXT, cancelled INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS meeting_users (meeting_id INTEGER NOT NULL, user_id INTEGER NOT NULL, answer TEXT, reason TEXT, attended TEXT, r30 INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (meeting_id, user_id));
CREATE TABLE IF NOT EXISTS rec_ratings (rec_id INTEGER NOT NULL, user_id INTEGER NOT NULL, stars INTEGER NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY (rec_id, user_id));
CREATE TABLE IF NOT EXISTS ehson_in (group_id INTEGER NOT NULL, child_id INTEGER NOT NULL, month TEXT NOT NULL, amount INTEGER NOT NULL, updated_at TEXT, updated_by INTEGER, PRIMARY KEY (group_id, child_id, month));
CREATE TABLE IF NOT EXISTS ehson_out (id INTEGER PRIMARY KEY AUTOINCREMENT, group_id INTEGER NOT NULL, day TEXT NOT NULL, kind TEXT NOT NULL, people INTEGER, amount INTEGER NOT NULL DEFAULT 0, note TEXT, created_by INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS weekly_reports (week TEXT PRIMARY KEY, data TEXT NOT NULL, updated_at TEXT, updated_by INTEGER, exported_at TEXT);
CREATE TABLE IF NOT EXISTS class_incidents (id INTEGER PRIMARY KEY AUTOINCREMENT, group_id INTEGER NOT NULL, day TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'fight', note TEXT, created_by INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS class_bonus (id INTEGER PRIMARY KEY AUTOINCREMENT, group_id INTEGER NOT NULL, day TEXT NOT NULL, points REAL NOT NULL, reason TEXT, created_by INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS olympiads (id INTEGER PRIMARY KEY AUTOINCREMENT, group_id INTEGER NOT NULL, title TEXT NOT NULL, day TEXT NOT NULL, level TEXT, result TEXT, child_ids TEXT, note TEXT, status TEXT NOT NULL DEFAULT 'pending', created_by INTEGER, created_at TEXT, decided_by INTEGER, decided_at TEXT, review TEXT);
CREATE TABLE IF NOT EXISTS attention_acks (child_id INTEGER PRIMARY KEY, day TEXT NOT NULL, note TEXT, by_user INTEGER, by_name TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS susp_acks (child_id INTEGER PRIMARY KEY, kinds TEXT NOT NULL, note TEXT, by_user INTEGER, by_name TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS coord_chat (id INTEGER PRIMARY KEY AUTOINCREMENT, thread_id INTEGER, msg_id INTEGER, user_id INTEGER, name TEXT, text TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS late_marks (group_id INTEGER NOT NULL, day TEXT NOT NULL, late INTEGER NOT NULL, note TEXT, marked_by INTEGER, at TEXT, PRIMARY KEY (group_id, day));
CREATE TABLE IF NOT EXISTS broadcasts (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, author TEXT, author_id INTEGER, created_at TEXT NOT NULL, send_at TEXT, status TEXT NOT NULL DEFAULT 'scheduled', to_groups INTEGER NOT NULL DEFAULT 1, to_parents INTEGER NOT NULL DEFAULT 1, to_coords INTEGER NOT NULL DEFAULT 0, scope TEXT, pin INTEGER NOT NULL DEFAULT 0, started_at TEXT, finished_at TEXT, reminded_at TEXT, recalled_at TEXT);
CREATE TABLE IF NOT EXISTS bc_msgs (bc_id INTEGER NOT NULL, chat_id INTEGER NOT NULL, kind TEXT NOT NULL, message_id INTEGER, ok INTEGER NOT NULL DEFAULT 0, pinned INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (bc_id, chat_id));
CREATE TABLE IF NOT EXISTS bc_reads (bc_id INTEGER NOT NULL, user_id INTEGER NOT NULL, read_at TEXT, PRIMARY KEY (bc_id, user_id));
CREATE TABLE IF NOT EXISTS kb_books (id INTEGER PRIMARY KEY AUTOINCREMENT, group_id INTEGER NOT NULL, month TEXT NOT NULL, title TEXT NOT NULL, author TEXT, price INTEGER NOT NULL DEFAULT 0, created_by INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS kb_sales (book_id INTEGER NOT NULL, child_id INTEGER NOT NULL, created_at TEXT, PRIMARY KEY (book_id, child_id));
CREATE TABLE IF NOT EXISTS kb_pay (group_id INTEGER NOT NULL, child_id INTEGER NOT NULL, month TEXT NOT NULL, amount INTEGER NOT NULL, updated_at TEXT, updated_by INTEGER, PRIMARY KEY (group_id, child_id, month));
CREATE TABLE IF NOT EXISTS week_books (id INTEGER PRIMARY KEY AUTOINCREMENT, group_id INTEGER NOT NULL, title TEXT NOT NULL, author TEXT, pages INTEGER, week TEXT NOT NULL, weeks INTEGER NOT NULL DEFAULT 1, note TEXT, created_by INTEGER, created_at TEXT, month TEXT);
CREATE TABLE IF NOT EXISTS todo_focus (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, day TEXT NOT NULL, minutes INTEGER NOT NULL, todo_id INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS todo_notes (user_id INTEGER NOT NULL, day TEXT NOT NULL, done TEXT, learned TEXT, plan TEXT, PRIMARY KEY (user_id, day));
CREATE TABLE IF NOT EXISTS todo_review (user_id INTEGER NOT NULL, week TEXT NOT NULL, wins TEXT, issues TEXT, nxt TEXT, PRIMARY KEY (user_id, week));
CREATE TABLE IF NOT EXISTS book_alias (kind TEXT NOT NULL, key TEXT NOT NULL, title TEXT, author TEXT, created_by INTEGER, created_at TEXT, PRIMARY KEY (kind, key));
CREATE TABLE IF NOT EXISTS key_dates (id INTEGER PRIMARY KEY AUTOINCREMENT, group_id INTEGER, day TEXT NOT NULL, title TEXT NOT NULL, created_by INTEGER, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS essay_topics (id INTEGER PRIMARY KEY AUTOINCREMENT, group_id INTEGER, week TEXT NOT NULL, title TEXT NOT NULL, note TEXT, author TEXT, created_by INTEGER, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS book_log (child_id INTEGER NOT NULL, day TEXT NOT NULL, book_id INTEGER NOT NULL, pages INTEGER NOT NULL, at TEXT, PRIMARY KEY (child_id, day, book_id));
CREATE TABLE IF NOT EXISTS user_profile (user_id BIGINT PRIMARY KEY, name TEXT NOT NULL, updated_at TEXT);
CREATE TABLE IF NOT EXISTS rec_comments (id INTEGER PRIMARY KEY, rec_id INTEGER NOT NULL, user_id BIGINT NOT NULL, name TEXT, text TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS book_summary (book_id INTEGER PRIMARY KEY, text TEXT NOT NULL, updated_at TEXT);
CREATE TABLE IF NOT EXISTS quizzes (id INTEGER PRIMARY KEY, book_title TEXT NOT NULL, book_author TEXT, title TEXT, age_from INTEGER, created_by BIGINT, author_name TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS quiz_questions (id INTEGER PRIMARY KEY, quiz_id INTEGER NOT NULL, pos INTEGER NOT NULL, kind TEXT NOT NULL, prompt TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS quiz_attempts (id INTEGER PRIMARY KEY, quiz_id INTEGER NOT NULL, user_id BIGINT NOT NULL, child_id INTEGER, name TEXT, score INTEGER NOT NULL, total INTEGER NOT NULL, perfect INTEGER NOT NULL DEFAULT 0, answers TEXT, created_at TEXT NOT NULL, cert_sent INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS contests (id INTEGER PRIMARY KEY, title TEXT NOT NULL, start_day TEXT NOT NULL, end_day TEXT NOT NULL, target INTEGER NOT NULL, note TEXT, created_by BIGINT, created_at TEXT, stopped_at TEXT);
CREATE TABLE IF NOT EXISTS contest_help (id INTEGER PRIMARY KEY, contest_id INTEGER NOT NULL, from_child INTEGER NOT NULL, to_child INTEGER NOT NULL, pages INTEGER NOT NULL, credit INTEGER NOT NULL, by_user BIGINT, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS spot_checks (group_id BIGINT NOT NULL, week TEXT NOT NULL, child_id INTEGER NOT NULL, result TEXT, note TEXT, at TEXT, by_user BIGINT, PRIMARY KEY (group_id, week, child_id));
CREATE TABLE IF NOT EXISTS report_changes (id INTEGER PRIMARY KEY, child_id INTEGER NOT NULL, day TEXT NOT NULL, at TEXT NOT NULL, user_id BIGINT, before TEXT, after TEXT);
CREATE TABLE IF NOT EXISTS book_quotes (id INTEGER PRIMARY KEY, book_id INTEGER NOT NULL, text TEXT NOT NULL, page INTEGER, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rec_votes (rec_id INTEGER NOT NULL, user_id INTEGER NOT NULL, name TEXT NOT NULL, note TEXT, created_at TEXT NOT NULL, PRIMARY KEY (rec_id, user_id));
CREATE TABLE IF NOT EXISTS rec_books (id INTEGER PRIMARY KEY AUTOINCREMENT, list TEXT NOT NULL, title TEXT NOT NULL, author TEXT, age_from INTEGER, age_to INTEGER, note TEXT, pos INTEGER NOT NULL DEFAULT 0, created_by INTEGER, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, user_id INTEGER, user_name TEXT, action TEXT NOT NULL, entity TEXT NOT NULL, entity_id TEXT, title TEXT, group_id INTEGER, data TEXT, restored_at TEXT, restored_by INTEGER);
CREATE TABLE IF NOT EXISTS todos (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, text TEXT NOT NULL, due_at TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, r1d INTEGER NOT NULL DEFAULT 0, r1h INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS child_parents (child_id INTEGER NOT NULL, user_id INTEGER NOT NULL, linked_at TEXT, approved_by INTEGER, PRIMARY KEY (child_id, user_id));
CREATE TABLE IF NOT EXISTS link_requests (id INTEGER PRIMARY KEY AUTOINCREMENT, group_id INTEGER NOT NULL, user_id INTEGER NOT NULL, parent_name TEXT, child_id INTEGER, child_name TEXT, status TEXT NOT NULL DEFAULT 'pending', created_at TEXT, decided_by INTEGER, decided_at TEXT);
CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, name TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS attendance (child_id INTEGER NOT NULL, day TEXT NOT NULL, group_id INTEGER NOT NULL, status TEXT NOT NULL, note TEXT, marked_by INTEGER, updated_at TEXT, PRIMARY KEY (child_id, day));
CREATE TABLE IF NOT EXISTS attendance_msgs (group_id INTEGER NOT NULL, day TEXT NOT NULL, message_id INTEGER, PRIMARY KEY (group_id, day));
CREATE TABLE IF NOT EXISTS group_topics (group_id INTEGER NOT NULL, kind TEXT NOT NULL, thread_id INTEGER NOT NULL, PRIMARY KEY (group_id, kind));
CREATE TABLE IF NOT EXISTS topics_seen (group_id INTEGER NOT NULL, thread_id INTEGER NOT NULL, name TEXT, PRIMARY KEY (group_id, thread_id));
CREATE TABLE IF NOT EXISTS holidays (day TEXT PRIMARY KEY, title TEXT);
CREATE TABLE IF NOT EXISTS polls (id INTEGER PRIMARY KEY AUTOINCREMENT, group_id INTEGER NOT NULL, question TEXT NOT NULL, options TEXT NOT NULL, author TEXT, created_at TEXT NOT NULL, closed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS poll_votes (poll_id INTEGER NOT NULL, user_id INTEGER NOT NULL, option INTEGER NOT NULL, voted_at TEXT NOT NULL, PRIMARY KEY (poll_id, user_id));
CREATE TABLE IF NOT EXISTS feedback (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, from_role TEXT NOT NULL, user_id INTEGER NOT NULL, user_name TEXT, group_id INTEGER, to_role TEXT NOT NULL, text TEXT NOT NULL, anonymous INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, answer TEXT, answered_by TEXT, answered_at TEXT);
"""

# Tez-tez ishlatiladigan qidiruvlar uchun indekslar. CREATE INDEX IF NOT EXISTS — SQLite va Postgres ikkalasida ishlaydi.
DB_INDEXES = [
    "CREATE INDEX IF NOT EXISTS ix_children_group ON children(group_id)",
    "CREATE INDEX IF NOT EXISTS ix_child_parents_user ON child_parents(user_id)",
    "CREATE INDEX IF NOT EXISTS ix_reports_day ON reports(day)",
    "CREATE INDEX IF NOT EXISTS ix_attendance_group_day ON attendance(group_id, day)",
    "CREATE INDEX IF NOT EXISTS ix_attendance_day ON attendance(day)",
    "CREATE INDEX IF NOT EXISTS ix_books_child ON books(child_id)",
    "CREATE INDEX IF NOT EXISTS ix_books_finished ON books(finished)",
    "CREATE INDEX IF NOT EXISTS ix_book_log_day ON book_log(day)",
    "CREATE INDEX IF NOT EXISTS ix_weekly_grades_week ON weekly_grades(week)",
    "CREATE INDEX IF NOT EXISTS ix_feedback_role_answer ON feedback(to_role, group_id, answered_at)",
    "CREATE INDEX IF NOT EXISTS ix_feedback_user ON feedback(user_id)",
    "CREATE INDEX IF NOT EXISTS ix_audit_at ON audit(at)",
    "CREATE INDEX IF NOT EXISTS ix_audit_group ON audit(group_id)",
    "CREATE INDEX IF NOT EXISTS ix_report_changes_child ON report_changes(child_id, day)",
    "CREATE INDEX IF NOT EXISTS ix_link_requests_group ON link_requests(group_id, status)",
    "CREATE INDEX IF NOT EXISTS ix_coord_task_users_user ON coord_task_users(user_id, status)",
    "CREATE INDEX IF NOT EXISTS ix_olympiads_status ON olympiads(status)",
    "CREATE INDEX IF NOT EXISTS ix_week_books_group ON week_books(group_id)",
    "CREATE INDEX IF NOT EXISTS ix_kb_books_group_month ON kb_books(group_id, month)",
    "CREATE INDEX IF NOT EXISTS ix_quiz_attempts_child ON quiz_attempts(child_id)",
    "CREATE INDEX IF NOT EXISTS ix_todos_user ON todos(user_id, done)",
]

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
CREATE TABLE IF NOT EXISTS coordinators (group_id BIGINT PRIMARY KEY, user_id BIGINT NOT NULL, name TEXT, assigned_at TEXT, assigned_by BIGINT);
CREATE TABLE IF NOT EXISTS staff_birthdays (user_id BIGINT PRIMARY KEY, birthday TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS coord_tasks (id SERIAL PRIMARY KEY, title TEXT NOT NULL, note TEXT, due_at TEXT NOT NULL, scope TEXT, created_by BIGINT, created_at TEXT);
CREATE TABLE IF NOT EXISTS coord_task_users (task_id INTEGER NOT NULL, user_id BIGINT NOT NULL, status TEXT NOT NULL DEFAULT 'open', done_at TEXT, report TEXT, r30 INTEGER NOT NULL DEFAULT 0, warned_at TEXT, PRIMARY KEY (task_id, user_id));
CREATE TABLE IF NOT EXISTS meetings (id SERIAL PRIMARY KEY, title TEXT NOT NULL, at TEXT NOT NULL, place TEXT, agenda TEXT, scope TEXT, created_by BIGINT, created_at TEXT, cancelled INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS meeting_users (meeting_id INTEGER NOT NULL, user_id BIGINT NOT NULL, answer TEXT, reason TEXT, attended TEXT, r30 INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (meeting_id, user_id));
CREATE TABLE IF NOT EXISTS rec_ratings (rec_id INTEGER NOT NULL, user_id BIGINT NOT NULL, stars INTEGER NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY (rec_id, user_id));
CREATE TABLE IF NOT EXISTS ehson_in (group_id BIGINT NOT NULL, child_id INTEGER NOT NULL, month TEXT NOT NULL, amount BIGINT NOT NULL, updated_at TEXT, updated_by BIGINT, PRIMARY KEY (group_id, child_id, month));
CREATE TABLE IF NOT EXISTS ehson_out (id SERIAL PRIMARY KEY, group_id BIGINT NOT NULL, day TEXT NOT NULL, kind TEXT NOT NULL, people INTEGER, amount BIGINT NOT NULL DEFAULT 0, note TEXT, created_by BIGINT, created_at TEXT);
CREATE TABLE IF NOT EXISTS weekly_reports (week TEXT PRIMARY KEY, data TEXT NOT NULL, updated_at TEXT, updated_by BIGINT, exported_at TEXT);
CREATE TABLE IF NOT EXISTS class_incidents (id SERIAL PRIMARY KEY, group_id BIGINT NOT NULL, day TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'fight', note TEXT, created_by BIGINT, created_at TEXT);
CREATE TABLE IF NOT EXISTS class_bonus (id SERIAL PRIMARY KEY, group_id BIGINT NOT NULL, day TEXT NOT NULL, points REAL NOT NULL, reason TEXT, created_by BIGINT, created_at TEXT);
CREATE TABLE IF NOT EXISTS olympiads (id SERIAL PRIMARY KEY, group_id BIGINT NOT NULL, title TEXT NOT NULL, day TEXT NOT NULL, level TEXT, result TEXT, child_ids TEXT, note TEXT, status TEXT NOT NULL DEFAULT 'pending', created_by BIGINT, created_at TEXT, decided_by BIGINT, decided_at TEXT, review TEXT);
CREATE TABLE IF NOT EXISTS attention_acks (child_id BIGINT PRIMARY KEY, day TEXT NOT NULL, note TEXT, by_user BIGINT, by_name TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS susp_acks (child_id BIGINT PRIMARY KEY, kinds TEXT NOT NULL, note TEXT, by_user BIGINT, by_name TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS coord_chat (id SERIAL PRIMARY KEY, thread_id BIGINT, msg_id BIGINT, user_id BIGINT, name TEXT, text TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS late_marks (group_id BIGINT NOT NULL, day TEXT NOT NULL, late INTEGER NOT NULL, note TEXT, marked_by BIGINT, at TEXT, PRIMARY KEY (group_id, day));
CREATE TABLE IF NOT EXISTS broadcasts (id SERIAL PRIMARY KEY, text TEXT NOT NULL, author TEXT, author_id BIGINT, created_at TEXT NOT NULL, send_at TEXT, status TEXT NOT NULL DEFAULT 'scheduled', to_groups INTEGER NOT NULL DEFAULT 1, to_parents INTEGER NOT NULL DEFAULT 1, to_coords INTEGER NOT NULL DEFAULT 0, scope TEXT, pin INTEGER NOT NULL DEFAULT 0, started_at TEXT, finished_at TEXT, reminded_at TEXT, recalled_at TEXT);
CREATE TABLE IF NOT EXISTS bc_msgs (bc_id INTEGER NOT NULL, chat_id BIGINT NOT NULL, kind TEXT NOT NULL, message_id BIGINT, ok INTEGER NOT NULL DEFAULT 0, pinned INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (bc_id, chat_id));
CREATE TABLE IF NOT EXISTS bc_reads (bc_id INTEGER NOT NULL, user_id BIGINT NOT NULL, read_at TEXT, PRIMARY KEY (bc_id, user_id));
CREATE TABLE IF NOT EXISTS kb_books (id SERIAL PRIMARY KEY, group_id BIGINT NOT NULL, month TEXT NOT NULL, title TEXT NOT NULL, author TEXT, price BIGINT NOT NULL DEFAULT 0, created_by BIGINT, created_at TEXT);
CREATE TABLE IF NOT EXISTS kb_sales (book_id INTEGER NOT NULL, child_id INTEGER NOT NULL, created_at TEXT, PRIMARY KEY (book_id, child_id));
CREATE TABLE IF NOT EXISTS kb_pay (group_id BIGINT NOT NULL, child_id INTEGER NOT NULL, month TEXT NOT NULL, amount BIGINT NOT NULL, updated_at TEXT, updated_by BIGINT, PRIMARY KEY (group_id, child_id, month));
CREATE TABLE IF NOT EXISTS week_books (id SERIAL PRIMARY KEY, group_id BIGINT NOT NULL, title TEXT NOT NULL, author TEXT, pages INTEGER, week TEXT NOT NULL, weeks INTEGER NOT NULL DEFAULT 1, note TEXT, created_by BIGINT, created_at TEXT, month TEXT);
CREATE TABLE IF NOT EXISTS todo_focus (id SERIAL PRIMARY KEY, user_id BIGINT NOT NULL, day TEXT NOT NULL, minutes INTEGER NOT NULL, todo_id INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS todo_notes (user_id BIGINT NOT NULL, day TEXT NOT NULL, done TEXT, learned TEXT, plan TEXT, PRIMARY KEY (user_id, day));
CREATE TABLE IF NOT EXISTS todo_review (user_id BIGINT NOT NULL, week TEXT NOT NULL, wins TEXT, issues TEXT, nxt TEXT, PRIMARY KEY (user_id, week));
CREATE TABLE IF NOT EXISTS book_alias (kind TEXT NOT NULL, key TEXT NOT NULL, title TEXT, author TEXT, created_by BIGINT, created_at TEXT, PRIMARY KEY (kind, key));
CREATE TABLE IF NOT EXISTS key_dates (id SERIAL PRIMARY KEY, group_id BIGINT, day TEXT NOT NULL, title TEXT NOT NULL, created_by BIGINT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS essay_topics (id SERIAL PRIMARY KEY, group_id BIGINT, week TEXT NOT NULL, title TEXT NOT NULL, note TEXT, author TEXT, created_by BIGINT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS book_log (child_id INTEGER NOT NULL, day TEXT NOT NULL, book_id INTEGER NOT NULL, pages INTEGER NOT NULL, at TEXT, PRIMARY KEY (child_id, day, book_id));
CREATE TABLE IF NOT EXISTS user_profile (user_id BIGINT PRIMARY KEY, name TEXT NOT NULL, updated_at TEXT);
CREATE TABLE IF NOT EXISTS rec_comments (id SERIAL PRIMARY KEY, rec_id INTEGER NOT NULL, user_id BIGINT NOT NULL, name TEXT, text TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS book_summary (book_id INTEGER PRIMARY KEY, text TEXT NOT NULL, updated_at TEXT);
CREATE TABLE IF NOT EXISTS quizzes (id SERIAL PRIMARY KEY, book_title TEXT NOT NULL, book_author TEXT, title TEXT, age_from INTEGER, created_by BIGINT, author_name TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS quiz_questions (id SERIAL PRIMARY KEY, quiz_id INTEGER NOT NULL, pos INTEGER NOT NULL, kind TEXT NOT NULL, prompt TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS quiz_attempts (id SERIAL PRIMARY KEY, quiz_id INTEGER NOT NULL, user_id BIGINT NOT NULL, child_id INTEGER, name TEXT, score INTEGER NOT NULL, total INTEGER NOT NULL, perfect INTEGER NOT NULL DEFAULT 0, answers TEXT, created_at TEXT NOT NULL, cert_sent INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS contests (id SERIAL PRIMARY KEY, title TEXT NOT NULL, start_day TEXT NOT NULL, end_day TEXT NOT NULL, target INTEGER NOT NULL, note TEXT, created_by BIGINT, created_at TEXT, stopped_at TEXT);
CREATE TABLE IF NOT EXISTS contest_help (id SERIAL PRIMARY KEY, contest_id INTEGER NOT NULL, from_child INTEGER NOT NULL, to_child INTEGER NOT NULL, pages INTEGER NOT NULL, credit INTEGER NOT NULL, by_user BIGINT, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS spot_checks (group_id BIGINT NOT NULL, week TEXT NOT NULL, child_id INTEGER NOT NULL, result TEXT, note TEXT, at TEXT, by_user BIGINT, PRIMARY KEY (group_id, week, child_id));
CREATE TABLE IF NOT EXISTS report_changes (id SERIAL PRIMARY KEY, child_id INTEGER NOT NULL, day TEXT NOT NULL, at TEXT NOT NULL, user_id BIGINT, before TEXT, after TEXT);
CREATE TABLE IF NOT EXISTS book_quotes (id SERIAL PRIMARY KEY, book_id INTEGER NOT NULL, text TEXT NOT NULL, page INTEGER, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rec_votes (rec_id INTEGER NOT NULL, user_id BIGINT NOT NULL, name TEXT NOT NULL, note TEXT, created_at TEXT NOT NULL, PRIMARY KEY (rec_id, user_id));
CREATE TABLE IF NOT EXISTS rec_books (id SERIAL PRIMARY KEY, list TEXT NOT NULL, title TEXT NOT NULL, author TEXT, age_from INTEGER, age_to INTEGER, note TEXT, pos INTEGER NOT NULL DEFAULT 0, created_by BIGINT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit (id SERIAL PRIMARY KEY, at TEXT NOT NULL, user_id BIGINT, user_name TEXT, action TEXT NOT NULL, entity TEXT NOT NULL, entity_id TEXT, title TEXT, group_id BIGINT, data TEXT, restored_at TEXT, restored_by BIGINT);
CREATE TABLE IF NOT EXISTS todos (id SERIAL PRIMARY KEY, user_id BIGINT NOT NULL, text TEXT NOT NULL, due_at TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, r1d INTEGER NOT NULL DEFAULT 0, r1h INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS child_parents (child_id INTEGER NOT NULL, user_id BIGINT NOT NULL, linked_at TEXT, approved_by BIGINT, PRIMARY KEY (child_id, user_id));
CREATE TABLE IF NOT EXISTS link_requests (id SERIAL PRIMARY KEY, group_id BIGINT NOT NULL, user_id BIGINT NOT NULL, parent_name TEXT, child_id INTEGER, child_name TEXT, status TEXT NOT NULL DEFAULT 'pending', created_at TEXT, decided_by BIGINT, decided_at TEXT);
CREATE TABLE IF NOT EXISTS users (user_id BIGINT PRIMARY KEY, name TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS attendance (child_id INTEGER NOT NULL, day TEXT NOT NULL, group_id BIGINT NOT NULL, status TEXT NOT NULL, note TEXT, marked_by BIGINT, updated_at TEXT, PRIMARY KEY (child_id, day));
CREATE TABLE IF NOT EXISTS attendance_msgs (group_id BIGINT NOT NULL, day TEXT NOT NULL, message_id BIGINT, PRIMARY KEY (group_id, day));
CREATE TABLE IF NOT EXISTS group_topics (group_id BIGINT NOT NULL, kind TEXT NOT NULL, thread_id BIGINT NOT NULL, PRIMARY KEY (group_id, kind));
CREATE TABLE IF NOT EXISTS topics_seen (group_id BIGINT NOT NULL, thread_id BIGINT NOT NULL, name TEXT, PRIMARY KEY (group_id, thread_id));
CREATE TABLE IF NOT EXISTS holidays (day TEXT PRIMARY KEY, title TEXT);
CREATE TABLE IF NOT EXISTS polls (id SERIAL PRIMARY KEY, group_id BIGINT NOT NULL, question TEXT NOT NULL, options TEXT NOT NULL, author TEXT, created_at TEXT NOT NULL, closed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS poll_votes (poll_id INTEGER NOT NULL, user_id BIGINT NOT NULL, option INTEGER NOT NULL, voted_at TEXT NOT NULL, PRIMARY KEY (poll_id, user_id));
CREATE TABLE IF NOT EXISTS feedback (id SERIAL PRIMARY KEY, kind TEXT NOT NULL, from_role TEXT NOT NULL, user_id BIGINT NOT NULL, user_name TEXT, group_id BIGINT, to_role TEXT NOT NULL, text TEXT NOT NULL, anonymous INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, answer TEXT, answered_by TEXT, answered_at TEXT);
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
                for col, typ in [('status', 'TEXT'), ('pages', 'INTEGER'), ('current', 'INTEGER'), ('due', 'TEXT'), ('rating', 'INTEGER'), ('note', 'TEXT'), ('verified_at', 'TEXT'), ('verified_by', 'BIGINT')]:   # kitob javoni: holat, betlar, muddat, baho
                    await con.execute(f"ALTER TABLE books ADD COLUMN IF NOT EXISTS {col} {typ}")
                await con.execute("ALTER TABLE reports ADD COLUMN IF NOT EXISTS parent_name TEXT")
                await con.execute("ALTER TABLE book_log ADD COLUMN IF NOT EXISTS at TEXT")
                for col, typ in (("repeat", "TEXT"), ("spawned", "INTEGER")):
                    await con.execute(f"ALTER TABLE coord_tasks ADD COLUMN IF NOT EXISTS {col} {typ}")
                for col, typ in (("approved_at", "TEXT"), ("approved_by", "BIGINT"), ("review", "TEXT"), ("rejected_at", "TEXT")):
                    await con.execute(f"ALTER TABLE coord_task_users ADD COLUMN IF NOT EXISTS {col} {typ}")
                await con.execute("ALTER TABLE coord_tasks ADD COLUMN IF NOT EXISTS topic_id BIGINT")
                await con.execute("ALTER TABLE coord_tasks ADD COLUMN IF NOT EXISTS live_msg BIGINT")
                await con.execute("ALTER TABLE week_books ADD COLUMN IF NOT EXISTS month TEXT")
                await con.execute("UPDATE week_books SET month = substr(week, 1, 7) WHERE month IS NULL")
                for col in ("insho_at", "xulq_at"):
                    await con.execute(f"ALTER TABLE weekly_grades ADD COLUMN IF NOT EXISTS {col} TEXT")
                for col, typ in (("norms", "TEXT"), ("target", "INTEGER"), ("note", "TEXT"), ("stopped_at", "TEXT"), ("kind", "TEXT"), ("tasks", "TEXT")):
                    await con.execute(f"ALTER TABLE contests ADD COLUMN IF NOT EXISTS {col} {typ}")
                for col, typ in (("note", "TEXT"), ("project", "TEXT"), ("quad", "INTEGER"), ("status", "TEXT"), ("checklist", "TEXT"), ("est", "INTEGER"), ("repeat", "TEXT"), ("waiting", "TEXT"), ("top", "TEXT"), ("done_at", "TEXT")):
                    await con.execute(f"ALTER TABLE todos ADD COLUMN IF NOT EXISTS {col} {typ}")
                await con.execute("ALTER TABLE groups ADD COLUMN IF NOT EXISTS topic_id BIGINT")
                await con.execute("ALTER TABLE groups ADD COLUMN IF NOT EXISTS status TEXT")
                await con.execute("ALTER TABLE groups ADD COLUMN IF NOT EXISTS requested_by BIGINT")
                await con.execute("ALTER TABLE groups ADD COLUMN IF NOT EXISTS requested_at TEXT")
                await con.execute("ALTER TABLE groups ADD COLUMN IF NOT EXISTS kind TEXT")
                await con.execute("ALTER TABLE children ADD COLUMN IF NOT EXISTS birthday TEXT")
                for col in ("category", "status", "resolved_at", "resolved_by"):
                    await con.execute(f"ALTER TABLE feedback ADD COLUMN IF NOT EXISTS {col} TEXT")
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
            if "at" not in {r["name"] for r in await (await self.lite.execute("PRAGMA table_info(book_log)")).fetchall()}:
                await self.lite.execute("ALTER TABLE book_log ADD COLUMN at TEXT")
            wb_cols = {r["name"] for r in await (await self.lite.execute("PRAGMA table_info(week_books)")).fetchall()}
            if "month" not in wb_cols:
                await self.lite.execute("ALTER TABLE week_books ADD COLUMN month TEXT")
            await self.lite.execute("UPDATE week_books SET month = substr(week, 1, 7) WHERE month IS NULL")
            ck_cols = {r["name"] for r in await (await self.lite.execute("PRAGMA table_info(coord_tasks)")).fetchall()}
            for col, typ in (("repeat", "TEXT"), ("spawned", "INTEGER"), ("topic_id", "INTEGER"), ("live_msg", "INTEGER")):
                if col not in ck_cols:
                    await self.lite.execute(f"ALTER TABLE coord_tasks ADD COLUMN {col} {typ}")
            cu_cols = {r["name"] for r in await (await self.lite.execute("PRAGMA table_info(coord_task_users)")).fetchall()}
            for col, typ in (("approved_at", "TEXT"), ("approved_by", "INTEGER"), ("review", "TEXT"), ("rejected_at", "TEXT")):
                if col not in cu_cols:
                    await self.lite.execute(f"ALTER TABLE coord_task_users ADD COLUMN {col} {typ}")
            wg_cols = {r["name"] for r in await (await self.lite.execute("PRAGMA table_info(weekly_grades)")).fetchall()}
            for col in ("insho_at", "xulq_at"):
                if col not in wg_cols:
                    await self.lite.execute(f"ALTER TABLE weekly_grades ADD COLUMN {col} TEXT")
            ct_cols = {r["name"] for r in await (await self.lite.execute("PRAGMA table_info(contests)")).fetchall()}
            for col, typ in (("norms", "TEXT"), ("target", "INTEGER"), ("note", "TEXT"), ("stopped_at", "TEXT"), ("kind", "TEXT"), ("tasks", "TEXT")):
                if col not in ct_cols:
                    await self.lite.execute(f"ALTER TABLE contests ADD COLUMN {col} {typ}")
            td_cols = {r["name"] for r in await (await self.lite.execute("PRAGMA table_info(todos)")).fetchall()}
            for col, typ in (("note", "TEXT"), ("project", "TEXT"), ("quad", "INTEGER"), ("status", "TEXT"), ("checklist", "TEXT"), ("est", "INTEGER"), ("repeat", "TEXT"), ("waiting", "TEXT"), ("top", "TEXT"), ("done_at", "TEXT")):
                if col not in td_cols:
                    await self.lite.execute(f"ALTER TABLE todos ADD COLUMN {col} {typ}")
            b_cols = {r["name"] for r in await (await self.lite.execute("PRAGMA table_info(books)")).fetchall()}
            for col, typ in [('status', 'TEXT'), ('pages', 'INTEGER'), ('current', 'INTEGER'), ('due', 'TEXT'), ('rating', 'INTEGER'), ('note', 'TEXT'), ('verified_at', 'TEXT'), ('verified_by', 'INTEGER')]:
                if col not in b_cols:
                    await self.lite.execute(f"ALTER TABLE books ADD COLUMN {col} {typ}")
            g_cols = {r["name"] for r in await (await self.lite.execute("PRAGMA table_info(groups)")).fetchall()}
            for col, typ in (("topic_id", "INTEGER"), ("status", "TEXT"), ("requested_by", "INTEGER"), ("requested_at", "TEXT"),
                             ("kind", "TEXT")):
                if col not in g_cols:
                    await self.lite.execute(f"ALTER TABLE groups ADD COLUMN {col} {typ}")
            c_cols = {r["name"] for r in await (await self.lite.execute("PRAGMA table_info(children)")).fetchall()}
            if "birthday" not in c_cols:
                await self.lite.execute("ALTER TABLE children ADD COLUMN birthday TEXT")
            f_cols = {r["name"] for r in await (await self.lite.execute("PRAGMA table_info(feedback)")).fetchall()}
            for col in ("category", "status", "resolved_at", "resolved_by"):
                if col not in f_cols:
                    await self.lite.execute(f"ALTER TABLE feedback ADD COLUMN {col} TEXT")
            await self.lite.commit()
            logging.info("SQLite bazasi: %s", SQLITE_PATH)
        # Indekslar (ikkala bazada ham; ustunlar ALTER bilan qo'shilgandan keyin) — sinf, kun va odam bo'yicha qidiruvlar tezlashadi
        for ix in DB_INDEXES:
            try:
                await self.execute(ix)
            except Exception:
                logging.exception("Indeks yaratib bo'lmadi: %s", ix)
        # Eski versiyadan: har bir ota-onaning ulangan guruhini va farzandlari guruhlarini ko'chirish
        await self.execute(
            "INSERT INTO parent_groups(user_id, group_id) SELECT user_id, group_id FROM parents "
            "WHERE group_id IS NOT NULL ON CONFLICT DO NOTHING")
        await self.execute(
            "INSERT INTO parent_groups(user_id, group_id) SELECT DISTINCT parent_id, group_id FROM children "
            "WHERE parent_id > 0 ON CONFLICT DO NOTHING")
        # Ota-onalar endi child_parents orqali bog'lanadi (bir bolaga bir nechta ota-ona). children.parent_id — "asosiy"
        # ota-ona (0 — koordinator kiritgan, hali bog'lanmagan). Eski bog'lanishlar ko'chiriladi.
        await self.execute(
            "INSERT INTO child_parents(child_id, user_id, linked_at) SELECT id, parent_id, 'eski' FROM children "
            "WHERE parent_id > 0 ON CONFLICT DO NOTHING")
        # Guruhlarni direktor tasdiqlaydi; shu yangilanishgacha ishlab kelgan guruhlar — tasdiqlangan
        await self.execute("UPDATE groups SET status='approved' WHERE status IS NULL")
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
    async def save_group(self, chat_id: int, title: str, status: str = "approved", by=None, kind=None):
        """Yangi guruh shu holat bilan yoziladi; mavjud guruhning faqat nomi yangilanadi."""
        await self.execute(
            "INSERT INTO groups(chat_id, title, status, requested_by, requested_at, kind) VALUES(?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title", chat_id, title, status, by,
            now_local().strftime("%Y-%m-%d %H:%M"), kind)
        if kind:
            _group_kind[chat_id] = kind

    async def set_group_kind(self, chat_id: int, kind: str):
        await self.execute("UPDATE groups SET kind=? WHERE chat_id=?", kind, chat_id)
        _group_kind[chat_id] = kind

    async def touch_group(self, chat_id: int, title: str):
        await self.execute("UPDATE groups SET title=? WHERE chat_id=?", title, chat_id)

    async def get_group(self, chat_id: int):
        """Faqat direktor tasdiqlagan guruh (tasdiqlanmagan guruh bot uchun "yo'q")."""
        return await self.fetchrow("SELECT * FROM groups WHERE chat_id=? AND status='approved'", chat_id)

    async def get_group_any(self, chat_id: int):
        return await self.fetchrow("SELECT * FROM groups WHERE chat_id=?", chat_id)

    async def all_groups(self):
        return await self.fetch("SELECT * FROM groups WHERE status='approved'")

    # --- ota-onalar ---
    async def link_parent_group(self, user_id: int, group_id: int):
        """Ota-onani guruhga ulaydi. Bir ota-ona bir nechta guruhga ulanishi mumkin."""
        await self.execute(
            "INSERT INTO parent_groups(user_id, group_id) VALUES(?, ?) ON CONFLICT DO NOTHING", user_id, group_id)

    async def parent_groups(self, user_id: int) -> list:
        rows = await self.fetch(
            "SELECT g.chat_id AS id, g.title AS title FROM parent_groups p JOIN groups g ON g.chat_id = p.group_id "
            "AND g.status = 'approved' "
            "WHERE p.user_id=? ORDER BY g.title", user_id)
        return rows

    # --- farzandlar ---
    async def add_child(self, parent_id: int, group_id: int, name: str) -> dict:
        """parent_id=0 — koordinator ro'yxatga kiritgan, hali hech kim bog'lanmagan bola."""
        row = await self.insert_returning(
            "INSERT INTO children(parent_id, group_id, name) VALUES(?, ?, ?) RETURNING id, name, group_id",
            parent_id, group_id, name)
        if parent_id:
            await self.link_parent(row["id"], parent_id)
        return row

    async def link_parent(self, child_id: int, user_id: int, approved_by=None):
        await self.execute("INSERT INTO child_parents(child_id, user_id, linked_at, approved_by) VALUES(?, ?, ?, ?) "
                           "ON CONFLICT DO NOTHING", child_id, user_id, now_local().isoformat(timespec="seconds"), approved_by)
        await self.execute("UPDATE children SET parent_id=? WHERE id=? AND parent_id=0", user_id, child_id)

    async def unlink_parent(self, child_id: int, user_id: int):
        await self.execute("DELETE FROM child_parents WHERE child_id=? AND user_id=?", child_id, user_id)
        other = await self.fetchrow("SELECT user_id FROM child_parents WHERE child_id=? ORDER BY linked_at LIMIT 1", child_id)
        await self.execute("UPDATE children SET parent_id=? WHERE id=? AND parent_id=?",
                           other["user_id"] if other else 0, child_id, user_id)

    async def child_parent_ids(self, child_id: int) -> list:
        return [r["user_id"] for r in await self.fetch("SELECT user_id FROM child_parents WHERE child_id=?", child_id)]

    async def children_of(self, parent_id: int):
        """Ota-onaga bog'langan barcha farzandlar (har biri o'z guruhi bilan)."""
        return await self.fetch(
            "SELECT c.id, c.name, c.group_id, COALESCE(g.title, 'Guruh') AS group_title FROM child_parents cp "
            "JOIN children c ON c.id = cp.child_id LEFT JOIN groups g ON g.chat_id = c.group_id "
            "WHERE cp.user_id=? AND c.group_id != 0 ORDER BY c.name", parent_id)      # group_id=0 — koordinatorning o'z kitob javoni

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
        return await self.fetchrow("SELECT c.* FROM children c JOIN child_parents cp ON cp.child_id = c.id "
                                   "WHERE c.id=? AND cp.user_id=?", child_id, parent_id)

    async def get_child_any(self, child_id: int):
        return await self.fetchrow(
            "SELECT c.*, COALESCE(g.title, 'Guruh') AS group_title FROM children c "
            "LEFT JOIN groups g ON g.chat_id = c.group_id WHERE c.id=?", child_id)

    async def delete_child_full(self, child_id: int):
        for t in ("reports", "weekly_grades", "books", "book_log", "child_parents", "attendance"):
            await self.execute(f"DELETE FROM {t} WHERE child_id=?", child_id)
        await self.execute("DELETE FROM link_requests WHERE child_id=?", child_id)
        await self.execute("DELETE FROM children WHERE id=?", child_id)

    async def delete_child(self, child_id: int, parent_id: int):
        child = await self.get_child(child_id, parent_id)
        if child:
            await self.execute("DELETE FROM child_parents WHERE child_id=?", child_id)
            await self.execute("DELETE FROM reports WHERE child_id=?", child_id)
            await self.execute("DELETE FROM weekly_grades WHERE child_id=?", child_id)
            await self.execute("DELETE FROM books WHERE child_id=?", child_id)
            await self.execute("DELETE FROM book_log WHERE child_id=?", child_id)
            await self.execute("DELETE FROM attention_acks WHERE child_id=?", child_id)
            await self.execute("DELETE FROM susp_acks WHERE child_id=?", child_id)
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
            "SELECT day, tasks, pages, wake_time FROM reports WHERE child_id=? AND day BETWEEN ? AND ? "
            "AND submitted_at IS NOT NULL",
            child_id, f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-31")

    async def child_month(self, child_id: int, year: int, month: int) -> dict:
        rows = await self.month_rows(child_id, year, month)
        full = sum(1 for r in rows if day_full(tasks_scored(r)))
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
        return await self.fetch("SELECT c.id, c.name, cp.user_id AS parent_id, c.group_id FROM children c "
                                "JOIN child_parents cp ON cp.child_id = c.id WHERE c.group_id != 0 ORDER BY cp.user_id, c.name")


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


# Dam olish kunlari (bayram, ta'til): bosh koordinator ilovada belgilaydi. Bu kunlarda eslatma va kunlik natija
# yuborilmaydi, jonli dars xabari chiqmaydi; yubormagan bola foizi tushmaydi (yuborgan bo'lsa — odatdagidek hisoblanadi).
_holidays: dict = {}        # "YYYY-MM-DD" -> nom


def _iso(d) -> str:
    return d if isinstance(d, str) else d.isoformat()


def holiday(d):
    """Shu kun dam olish kuni bo'lsa — nomi, aks holda None."""
    return _holidays.get(_iso(d))


def holidays_between(start, end) -> set:
    a, b = _iso(start), _iso(end)
    return {d for d in _holidays if a <= d <= b}


def work_days(start, end) -> int:
    """Davrdagi kunlar soni, dam olish kunlarisiz."""
    return max(0, (end - start).days + 1 - len(holidays_between(start, end)))


async def load_holidays():
    _holidays.clear()
    for r in await db.fetch("SELECT day, title FROM holidays"):
        _holidays[r["day"]] = r["title"] or "Dam olish kuni"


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
    off = holidays_between(start, end)
    work = days - len(off)
    work_sub: dict = {}         # dam olish bo'lmagan kunlardagi topshirishlar soni
    ids = [c["id"] for c in children]
    out = {i: {"done": 0.0, "possible": 0.0, "submitted": 0, "full": 0, "pages": 0,
               **{k: [] for k in WEEKLY_ITEMS}} for i in ids}
    if not ids or not days:
        for v in out.values():
            v["pct"] = 0
        return out
    kind_of = {c["id"]: gkind(c.get("group_id")) for c in children}
    rows = await db.fetch(
        "SELECT child_id, day, tasks, pages, wake_time FROM reports WHERE day BETWEEN ? AND ? AND submitted_at IS NOT NULL",
        start.isoformat(), end.isoformat())
    for r in rows:
        st = out.get(r["child_id"])
        if st is None:
            continue
        if r["day"] not in off:
            work_sub[r["child_id"]] = work_sub.get(r["child_id"], 0) + 1
        stored = tasks_scored(r)
        k_ = kind_of[r["child_id"]]
        d_, p_ = task_counts(stored, k_)
        st["submitted"] += 1
        st["full"] += day_full(stored, k_)
        st["done"] += d_
        st["possible"] += p_ or n_active(k_)
        st["pages"] += r["pages"] or 0
    for cid, st in out.items():
        st["possible"] += max(0, work - work_sub.get(cid, 0)) * n_active(kind_of[cid])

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
    if days:
        days = work_days(*month_range(year, month))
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
        lines += ["", f"<i>Foiz — har bir vazifa ulushi bo‘yicha; {WEEKLY_PHRASE} (haftalik, 100 ballik) "
                  f"{'har biri ' if len(WEEKLY_ITEMS) > 1 else ''}7 kunlik bitta vazifa og‘irligida. "
                  "To‘liq kun — barcha vazifalar ✅ bajarilgan kun.</i>"]
    return signed("\n".join(lines))


def format_report(child_name: str, parent_name: str, day: str, rep: dict, kind: str = "main") -> str:
    lines = [f"<b>{esc(child_name)}</b>", "<b>KUNLIK VAZIFALAR</b>", "📌📌📌📌📌", f"📅 {pretty_date(day)}", ""]
    num = 0
    mask = task_mask(kind)
    for i, task in enumerate(TASKS):
        if not mask[i]:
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
    done, total = task_counts(tasks_scored(rep), kind)
    lines.append(f"📊 Natija: {done}/{total} ({percent(done, total)}%)")
    lines.append(f"👤 Ota-ona: {esc(parent_name)}")
    return signed("\n".join(lines))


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


@as_kind("report")
async def publish_report(bot: Bot, child: dict, day: str, rep: dict, allow_new: bool = True) -> dict:
    """Guruhga yuboradi yoki shu kungi eski xabarni yangilaydi.
    allow_new=False (admin tuzatishi): faqat mavjud xabarni yangilaydi, yangisini yubormaydi."""
    text = format_report(child["name"], rep.get("parent_name") or "—", day, rep, gkind(child["group_id"]))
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


def thanks_text(child_name: str, group_title: str, rep: dict, kind: str = "main") -> str:
    done, total = task_counts(tasks_scored(rep), kind)
    g = f"«{esc(group_title)}» guruhiga" if group_title else "guruhga"
    if done == total:
        head = f"🌟 <b>Barakalla!</b> {esc(child_name)} bugun barcha vazifalarni bajardi — {done}/{total} (100%)."
    else:
        head = (f"✅ <b>Rahmat!</b> {esc(child_name)}ning bugungi natijasi — "
                f"{done}/{total} ({percent(done, total)}%).")
    extra = f"\n📖 Bugun {rep['pages']} bet kitob o‘qildi." if rep.get("pages") else ""
    return signed(f"{head}{extra}\n\nNatija {g} yuborildi. Farzandingiz tarbiyasiga e’tibor berib, har kuni "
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
            d_, p_ = task_counts(tasks_scored(rep), gkind(group_id))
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
    return signed("\n".join(lines))


# ---------------------------- O'qituvchini aniqlash ----------------------------
_teacher_cache: dict = {}


# Kuzatuvchilar: direktor ko'radigan hamma narsani ko'radi, lekin hech narsani o'zgartira olmaydi.
# Ro'yxatni direktor ilovada boshqaradi (Maktab → Koordinatorlar → Kuzatuvchilar); settings jadvalida saqlanadi.
VIEWERS: dict = {}          # user_id -> {"name": ism, "role": bosh koordinator yozgan ixtiyoriy nom (masalan "Metodist")}
VIEW_POSTS = {"/api/export", "/api/qr", "/api/report/export"}   # POST bo'lsa ham faqat ko'rish (fayl olish)


def is_viewer(user_id: int) -> bool:
    return user_id in VIEWERS and not is_director(user_id)


def _is_read(request) -> bool:
    return request.method == "GET" or request.path in VIEW_POSTS


async def load_viewers():
    VIEWERS.clear()
    row = await db.fetchrow("SELECT value FROM settings WHERE key='viewers'")
    if row:
        try:
            for v in json.loads(row["value"]):
                VIEWERS[int(v["id"])] = {"name": str(v.get("name") or ""), "role": str(v.get("role") or "")}
        except Exception:
            logging.exception("Kuzatuvchilar ro'yxatini o'qib bo'lmadi")


async def save_viewers():
    await db.execute("INSERT INTO settings(key, value) VALUES('viewers', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                     json.dumps([{"id": k, **v} for k, v in VIEWERS.items()], ensure_ascii=False))


def is_director(user_id: int) -> bool:
    return user_id in DIRECTOR_IDS


async def teacher_groups(bot: Bot, user_id: int) -> list:
    """Tahrirlash huquqi bor guruhlar: direktor — barchasi; koordinator — o'zi tayinlangan guruh(lar).
    DIRECTOR_IDS hali kiritilmagan bo'lsa — eski tartib: Telegram guruh adminlari (5 daqiqa keshlanadi)."""
    if is_director(user_id):
        return [{"id": g["chat_id"], "title": g["title"]} for g in await db.all_groups()]
    if DIRECTOR_IDS:
        return [{"id": r["id"], "title": r["title"]} for r in await db.fetch(
            "SELECT c.group_id AS id, g.title AS title FROM coordinators c JOIN groups g ON g.chat_id = c.group_id "
            "AND g.status = 'approved' "
            "WHERE c.user_id=? ORDER BY g.title", user_id)]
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


@as_kind("remind")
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
            text = signed(f"🔔 {await next_variant('group', gid, GROUP_REMIND_TEXTS)}\n\n" + "\n".join(tags))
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
            await bot.send_message(parent_id, signed(f"⏰ {await next_variant('private', parent_id, PRIVATE_REMIND_TEXTS)}"),
                                   reply_markup=kb)
        except Exception as e:  # ota-ona botni bloklagan bo'lishi mumkin
            logging.info("Eslatma %s ga yetmadi: %s", parent_id, e)
        await db.mark_job("remind", parent_id, day)
        await asyncio.sleep(0.05)  # Telegram cheklovi


@as_kind("daily")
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


@as_kind("month")
async def send_monthly(bot: Bot, py: int, pm: int):
    ym = f"{py:04d}-{pm:02d}"
    cert_done = await db.jobs_done_set("cert", ym)
    for g in await db.all_groups():
        gid = g["chat_id"]
        report_done = await db.monthly_sent(gid, ym)
        if report_done and gid in cert_done:
            continue
        has_data = False
        for c in await db.group_children(gid):
            if (await db.child_month(c["id"], py, pm))["submitted"]:
                has_data = True
                break
        if not report_done:
            if has_data:
                try:
                    await send_long(bot, gid, await format_month_report(gid, py, pm))
                except Exception:
                    logging.exception("Oylik hisobotni %s guruhga yuborib bo'lmadi", gid)
                    continue
            await db.mark_monthly_sent(gid, ym)
        if has_data and gid not in cert_done:
            try:
                await send_certificates(bot, gid, py, pm)
            except Exception:
                logging.exception("Sertifikatlarni %s guruhga yuborib bo'lmadi", gid)
            await db.mark_job("cert", gid, ym)


async def scheduler_tick(bot: Bot):
    now = now_local()
    day = now.date().isoformat()
    off = holiday(day)
    if off:     # dam olish kuni: eslatmalar va kunlik natija yuborilmaydi
        _done_mem.update({("remind_g", day), ("remind", day), ("summary", day)})
    # dushanba ertalab: 2 hafta ketma-ket pasayayotgan sinflar haqida bosh koordinatorga ogohlantirish
    if now.weekday() == 0 and SIGNAL_HOUR <= now.hour < DEADLINE_HOUR and ("signal", day) not in _done_mem:
        await send_decline_signals(bot, now.date())
        _done_mem.add(("signal", day))
    if BIRTHDAY_HOUR <= now.hour < DEADLINE_HOUR and ("bday", day) not in _done_mem:
        await send_birthdays(bot, now.date())
        _done_mem.add(("bday", day))
    if ATTENTION_HOUR <= now.hour < DEADLINE_HOUR and not att_off(day) and ("attention", day) not in _done_mem:
        await send_attention(bot, now.date())
        _done_mem.add(("attention", day))
    if REMIND_HOUR <= now.hour < DEADLINE_HOUR and ("remind_g", day) not in _done_mem:
        await send_group_reminders(bot, day)
        _done_mem.add(("remind_g", day))
    if PRIVATE_REMIND_HOUR <= now.hour < DEADLINE_HOUR and ("remind", day) not in _done_mem:
        await send_reminders(bot, day)
        _done_mem.add(("remind", day))
    if now.hour >= DEADLINE_HOUR and ("summary", day) not in _done_mem:
        await send_daily_summaries(bot, day)
        _done_mem.add(("summary", day))
    # yakshanba: kunlik natijalardan so'ng ota-onalarga haftalik shaxsiy hisobot
    if now.weekday() == WEEKLY_REPORT_WEEKDAY and now.hour >= WEEKLY_REPORT_HOUR and ("weekly", day) not in _done_mem:
        await send_weekly_reports(bot, now.date())
        _done_mem.add(("weekly", day))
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
    for r in await db.fetch("SELECT t.group_id, t.data FROM timetable t JOIN groups g ON g.chat_id = t.group_id "
                            "AND g.status = 'approved'"):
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


@as_kind("live")
async def live_tick(bot: Bot, now: datetime):
    day = now.date().isoformat()
    if holiday(day):
        return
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
        try:
            await todo_tick(bot, now_local())
            await fam_todo_tick(bot, now_local())
        except Exception:
            logging.exception("Reja eslatmasi xatosi")
        try:
            await pending_tick(bot, now_local())
            await errors_tick(bot, now_local())
            await wb_remind_tick(bot, now_local())
            await quarter_end_tick(bot, now_local())
        except Exception:
            logging.exception("«Sizni kutmoqda» eslatmasi xatosi")
        try:
            await coord_tick(bot, now_local())
            await ct_live_tick(bot, now_local())
            await ct_board_tick(bot, now_local())
        except Exception:
            logging.exception("Topshiriq/majlis eslatmasi xatosi")
        try:
            await bc_tick(bot, now_local())
        except Exception:
            logging.exception("Maktab e'loni xatosi")
        await asyncio.sleep(60)


# ---------------------------- Telegram: guruh ----------------------------
def app_button(text: str = "📱 Ilovani ochish"):
    return InlineKeyboardButton(text=text, web_app=WebAppInfo(url=f"{BASE_URL}/app"))


GROUP_PENDING_TEXT = ("Assalomu alaykum! 👋\n\nBot bu guruhda ishlashi uchun maktab ma’muriyati tasdiqlashi kerak. "
                      "So‘rov yuborildi — tasdiqlangach, shu yerga xabar beraman.")


def group_keyboard(gid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ 1–11 sinf", callback_data=f"grp:ok:{gid}:main"),
         InlineKeyboardButton(text="🧸 0-sinf", callback_data=f"grp:ok:{gid}:zero")],
        [InlineKeyboardButton(text="👔 Koordinatorlar guruhi", callback_data=f"grp:ok:{gid}:coord")],
        [InlineKeyboardButton(text="❌ Rad etish", callback_data=f"grp:no:{gid}")]])


def coord_group_keyboard(gid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👔 Ha, koordinatorlar guruhi", callback_data=f"grp:ok:{gid}:coord")],
        [InlineKeyboardButton(text="🎒 Yo‘q, bu sinf guruhi", callback_data=f"grp:cls:{gid}")],
        [InlineKeyboardButton(text="❌ Rad etish", callback_data=f"grp:no:{gid}")]])


# Nomidan koordinatorlar (xodimlar) guruhiga o'xshaydimi — shunda direktorga boshqacha so'rov boradi
COORD_GROUP_WORDS = ("koordinator", "координатор", "ustozlar", "o‘qituvchilar", "o'qituvchilar", "oqituvchilar", "учител",
                     "pedagog", "педагог", "xodimlar", "ходим", "ma’muriyat", "ma'muriyat", "rahbariyat", "metodist", "методист")


def looks_coord_group(title) -> bool:
    t = str(title or "").lower().replace("ʻ", "‘").replace("’", "‘")
    return any(w.replace("’", "‘") in t for w in COORD_GROUP_WORDS)


async def set_coord_group(bot, gid: int, title: str) -> str:
    """Guruhni koordinatorlar guruhi qilib ulash: sinflar ro'yxatiga kirmaydi; topshiriq, majlis va e'lonlar shu yerga boradi."""
    old = await coord_group_id()
    await db.execute("INSERT INTO settings(key, value) VALUES('coord_group', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                     json.dumps({"id": gid, "title": title or "Koordinatorlar"}, ensure_ascii=False))
    g = await db.get_group_any(gid)
    if g and not await db.fetchrow("SELECT 1 AS x FROM children WHERE group_id=?", gid):
        await db.execute("DELETE FROM groups WHERE chat_id=?", gid)
    elif g:
        await db.execute("UPDATE groups SET status='removed' WHERE chat_id=?", gid)
    try:
        await bot.send_message(gid, "✅ Bu guruh koordinatorlar guruhi sifatida ulandi. Topshiriqlar, majlislar va ogohlantirishlar shu yerga yuboriladi.")
    except Exception as e:
        logging.info("Koordinatorlar guruhiga xabar yetmadi: %s", e)
    return f"«{title}» koordinatorlar guruhi sifatida ulandi" + (" (oldingisining o‘rniga)" if old and old != gid else "")


async def request_group(bot: Bot, chat, user) -> str:
    """Guruhni ro'yxatga oladi. Direktor bor bo'lsa — yangi guruh tasdiqlashni kutadi va direktorga so'rov ketadi.
    Natija: 'approved' yoki 'pending' ('coord' — koordinatorlar guruhi, sinf emas)."""
    if chat.id == await coord_group_id():
        return "coord"
    row = await db.get_group_any(chat.id)
    if row:
        await db.touch_group(chat.id, chat.title or row["title"] or "Guruh")
        status = row["status"] or "approved"
        if status == "removed":                 # avval o'chirilgan guruhga bot qayta qo'shildi — yana so'raladi
            status = "pending" if DIRECTOR_IDS else "approved"
            await db.execute("UPDATE groups SET status=?, requested_by=?, requested_at=? WHERE chat_id=?", status,
                             user.id if user else None, now_local().strftime("%Y-%m-%d %H:%M"), chat.id)
            if status == "approved":
                await _restore_group_cache(chat.id)
            else:
                await notify_group_request(bot, chat.id, user)
            return status
        if status == "pending":
            await notify_group_request(bot, chat.id, user, again=True)
        return status
    status = "pending" if DIRECTOR_IDS else "approved"
    await db.save_group(chat.id, chat.title or "Guruh", status, user.id if user else None)
    if status == "pending":
        await notify_group_request(bot, chat.id, user)
    return status


async def notify_group_request(bot: Bot, gid: int, user, again: bool = False):
    g = await db.get_group_any(gid)
    try:
        members = await bot.get_chat_member_count(gid)
    except Exception:
        members = None
    who = (f'<a href="tg://user?id={user.id}">{esc(uname(user) or user.id)}</a>'
           if user else "noma’lum")
    title = g["title"] if g else "Guruh"
    coord = looks_coord_group(title)
    if coord:
        old = await coord_group_id()
        oldt = ""
        if old and old != gid:
            r_ = await db.fetchrow("SELECT value FROM settings WHERE key='coord_group'")
            oldt = (json.loads(r_["value"]).get("title") or "") if r_ else ""
        text = (f"👔 <b>{'Yana so‘ralmoqda' if again else 'Yangi guruh'}: {esc(title)}</b>\n\n"
                f"Botni qo‘shgan: {who}\n" + (f"A’zolar: {members} kishi\n" if members else "") +
                "\nBu guruh koordinatorlar guruhiga o‘xshaydi. Koordinatorlar guruhi sifatida ulansinmi? "
                "Unga topshiriqlar, majlislar va ogohlantirishlar yuboriladi; sinflar ro‘yxatiga kirmaydi."
                + (f"\n\nHozirgi koordinatorlar guruhi: «{esc(oldt)}» — yangisi uning o‘rniga ulanadi." if oldt else ""))
    else:
        text = (f"🆕 <b>{'Yana so‘ralmoqda' if again else 'Yangi guruh'}: {esc(title)}</b>\n\n"
                f"Botni qo‘shgan: {who}\n" + (f"A’zolar: {members} kishi\n" if members else "") +
                "\nBot shu guruhda ishlasinmi? Rad etsangiz, bot guruhdan chiqib ketadi.")
    for d in sorted(DIRECTOR_IDS):
        try:
            await bot.send_message(d, text, reply_markup=coord_group_keyboard(gid) if coord else group_keyboard(gid))
        except Exception as e:
            logging.info("Guruh so'rovi direktorga yetmadi: %s", e)


async def decide_group(bot: Bot, gid: int, ok: bool, kind: str = "main") -> str:
    g = await db.get_group_any(gid)
    if not g:
        raise ApiError("Guruh topilmadi (ehtimol allaqachon rad etilgan).", 404)
    if ok and kind == "coord":
        if g["status"] == "approved" and await db.fetchrow("SELECT 1 AS x FROM children WHERE group_id=?", gid):
            raise ApiError("Bu guruh allaqachon sinf sifatida ishlayapti (o‘quvchilari bor).")
        return await set_coord_group(bot, gid, g["title"])
    if ok:
        kind = kind if kind in GROUP_KINDS else "main"
        if g["status"] == "approved":
            return f"«{g['title']}» allaqachon tasdiqlangan"
        await db.execute("UPDATE groups SET status='approved' WHERE chat_id=?", gid)
        await db.set_group_kind(gid, kind)
        await _restore_group_cache(gid)
        try:
            await post_group_button(bot, gid, g["title"])
        except Exception as e:
            logging.info("Tasdiqlangan guruhga xabar yetmadi: %s", e)
        return f"«{g['title']}» tasdiqlandi ({GROUP_KINDS[kind]})"
    try:
        await bot.send_message(gid, "Bot bu guruhda ishlamaydi — maktab ma’muriyati tasdiqlamadi. Xayr! 👋")
    except Exception:
        pass
    try:
        await bot.leave_chat(gid)
    except Exception as e:
        logging.info("Guruhdan chiqib bo'lmadi: %s", e)
    await db.execute("DELETE FROM groups WHERE chat_id=?", gid)
    return f"«{g['title']}» rad etildi, bot guruhdan chiqdi"


async def _restore_group_cache(gid: int):
    row = await db.fetchrow("SELECT data FROM timetable WHERE group_id=?", gid)
    if row:
        try:
            _tt_cache[gid] = json.loads(row["data"])
        except Exception:
            pass


async def remove_group(bot, gid: int, leave: bool = True) -> str:
    """Guruhni ro'yxatdan olib tashlash: bot chiqib ketadi, guruh hech qayerda ko'rinmaydi.
    Bolalar va natijalar o'chirilmaydi — bot qayta qo'shilib tasdiqlansa, hammasi qaytadi."""
    g = await db.get_group_any(gid)
    if not g:
        raise ApiError("Guruh topilmadi.", 404)
    await db.execute("UPDATE groups SET status='removed' WHERE chat_id=?", gid)
    for cache in (_tt_cache, _live, _topics):
        cache.pop(gid, None)
    if leave and bot:
        try:
            await bot.leave_chat(gid)
        except Exception as e:
            logging.info("Guruhdan chiqib bo'lmadi (%s): %s", gid, e)
    return f"«{g['title']}» o‘chirildi"


@router.my_chat_member(ChatMemberUpdatedFilter(LEAVE_TRANSITION), F.chat.type.in_(GROUP_TYPES))
async def bot_removed(event: ChatMemberUpdated):
    """Botni guruhdan chiqarib yuborishsa — guruh ro'yxatdan o'zi olib tashlanadi."""
    g = await db.get_group_any(event.chat.id)
    if g and g["status"] != "removed":
        if g["status"] == "pending":
            await db.execute("DELETE FROM groups WHERE chat_id=?", event.chat.id)
        else:
            await remove_group(None, event.chat.id, leave=False)
        logging.info("Bot %s guruhidan chiqarildi — ro'yxatdan olindi", event.chat.id)


async def api_groups_remove(request: web.Request):
    _require_director(request)
    gid = _int(request.match_info["gid"])
    return web.json_response({"ok": True, "result": await remove_group(request.app["bot"], gid)})


async def post_group_button(bot: Bot, chat_id: int, title: str):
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
    st = await request_group(bot, event.chat, event.from_user)
    if st == "approved":
        await post_group_button(bot, event.chat.id, event.chat.title or "Guruh")
    elif st != "coord":
        await bot.send_message(event.chat.id, GROUP_PENDING_TEXT)


@router.message(Command("ulash", "start"), F.chat.type.in_(GROUP_TYPES))
async def group_link(message: Message, bot: Bot):
    st = await request_group(bot, message.chat, message.from_user)
    if st == "approved":
        await post_group_button(bot, message.chat.id, message.chat.title or "Guruh")
    elif st != "coord":
        await message.reply(GROUP_PENDING_TEXT)


@router.callback_query(F.data.startswith("grp:"))
async def cb_group(call: CallbackQuery, bot: Bot):
    if not is_director(call.from_user.id):
        await call.answer("Guruhlarni faqat bosh koordinator tasdiqlaydi.", show_alert=True)
        return
    try:
        parts = call.data.split(":")
        act, gid = parts[1], parts[2]
        kind = parts[3] if len(parts) > 3 else "main"
        if act == "cls":                       # «Yo'q, bu sinf guruhi» — oddiy sinf so'roviga o'tadi
            g = await db.get_group_any(int(gid))
            if not g:
                raise ApiError("Guruh topilmadi (ehtimol allaqachon hal qilingan).", 404)
            await call.answer()
            await call.message.edit_text(call.message.html_text.split("\n\nBu guruh koordinatorlar")[0].replace("👔", "🆕", 1)
                                         + "\n\nBot shu guruhda ishlasinmi? Rad etsangiz, bot guruhdan chiqib ketadi.",
                                         reply_markup=group_keyboard(int(gid)))
            return
        res = await decide_group(bot, int(gid), act == "ok", kind)
    except ApiError as e:
        await call.answer(str(e), show_alert=True)
        return
    except ValueError:
        await call.answer()
        return
    await call.answer("Bajarildi")
    try:
        await call.message.edit_text(f"{call.message.html_text}\n\n<b>{'✅' if act == 'ok' else '❌'} {esc(res)}</b>")
    except Exception:
        pass


async def is_admin(message: Message, bot: Bot) -> bool:
    """Guruh buyruqlari: direktor va shu guruh koordinatori (direktor kiritilmagan bo'lsa — guruh adminlari)."""
    uid = message.from_user.id if message.from_user else 0
    if is_director(uid):
        return True
    if DIRECTOR_IDS:
        return bool(await db.fetchrow("SELECT 1 AS x FROM coordinators WHERE group_id=? AND user_id=?",
                                      message.chat.id, uid))
    if message.sender_chat and message.sender_chat.id == message.chat.id:
        return True
    if message.from_user.id == ANON_ADMIN_ID:
        return True
    member = await bot.get_chat_member(message.chat.id, message.from_user.id)
    return member.status in ("creator", "administrator")


@router.message(Command("hisobot"), F.chat.type.in_(GROUP_TYPES))
async def group_report(message: Message, bot: Bot):
    if not await is_admin(message, bot):
        await message.reply("Bu buyruq faqat sinf koordinatori va bosh koordinator uchun.")
        return
    await db.touch_group(message.chat.id, message.chat.title or "Guruh")
    text = await daily_summary_text(message.chat.id, today())
    if not text:
        await message.reply("Hali hech kim farzandini ro‘yxatdan o‘tkazmagan.")
        return
    with send_kind("daily"):
        await send_long(bot, message.chat.id, text)


@router.message(Command("oylik"), F.chat.type.in_(GROUP_TYPES))
async def group_monthly(message: Message, command: CommandObject, bot: Bot):
    if not await is_admin(message, bot):
        await message.reply("Bu buyruq faqat sinf koordinatori va bosh koordinator uchun.")
        return
    ym = parse_month(command.args)
    if not ym:
        await message.reply("Oyni to‘g‘ri yozing. Masalan: <code>/oylik</code>, <code>/oylik 9</code> "
                            "yoki <code>/oylik 2026-09</code>")
        return
    if month_days(*ym) == 0:
        await message.reply("Bu oy hali boshlanmagan.")
        return
    with send_kind("month"):
        await send_long(bot, message.chat.id, await format_month_report(message.chat.id, *ym))


# ---------------------------- Telegram: shaxsiy chat ----------------------------
@router.message(CommandStart(), F.chat.type == ChatType.PRIVATE)
async def start_private(message: Message, command: CommandObject):
    args = command.args or ""
    try:
        await remember_user(message.from_user)
    except Exception:
        pass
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
    rows = [[app_button()]]
    if OTHER_BOT:
        rows.append([InlineKeyboardButton(text=f"↗ {OTHER_BOT_LABEL} boti", url=OTHER_BOT_URL)])
    await message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.message(Command("myid"), F.chat.type == ChatType.PRIVATE)
async def my_id(message: Message):
    await message.answer(f"Sizning Telegram ID raqamingiz: <code>{message.from_user.id}</code>\n\n"
                         "Bosh koordinator qilib belgilash uchun shu raqamni Render → Environment bo‘limidagi "
                         "<code>DIRECTOR_IDS</code> ga yozing. Faqat ko‘rish huquqini olish uchun esa raqamni bosh koordinatorga yuboring — "
                         "u ilovada qo‘shadi.")


# Guruh "supergroup"ga aylanganda Telegram uning ID raqamini o'zgartiradi — barcha ma'lumotlar yangi ID ga ko'chiriladi
GROUP_ID_TABLES = (("parent_groups", "group_id"), ("children", "group_id"), ("coordinators", "group_id"),
                   ("timetable", "group_id"), ("homework", "group_id"), ("announcements", "group_id"),
                   ("attendance", "group_id"), ("attendance_msgs", "group_id"), ("live_status", "group_id"),
                   ("link_requests", "group_id"), ("monthly_sent", "group_id"), ("reports", "message_chat"),
                   ("group_topics", "group_id"), ("topics_seen", "group_id"), ("polls", "group_id"), ("feedback", "group_id"), ("essay_topics", "group_id"), ("key_dates", "group_id"))


async def migrate_group_id(old: int, new: int):
    g = await db.get_group_any(old)
    if not g or await db.get_group_any(new):
        return False
    await db.execute("UPDATE groups SET chat_id=? WHERE chat_id=?", new, old)
    for table, col in GROUP_ID_TABLES:
        try:
            await db.execute(f"UPDATE {table} SET {col}=? WHERE {col}=?", new, old)
        except Exception as e:      # ikki tomonda ham yozuv bo'lsa (kamdan-kam) — eskisi qoladi
            logging.warning("%s jadvalini ko'chirib bo'lmadi: %s", table, e)
    for cache in (_tt_cache, _live, _topics, _group_kind, _topic_names):
        if old in cache:
            cache[new] = cache.pop(old)
    logging.info("Guruh %s -> %s ga ko'chdi (supergroup)", old, new)
    return True


@router.message(F.migrate_to_chat_id)
async def group_migrated(message: Message):
    await migrate_group_id(message.chat.id, message.migrate_to_chat_id)


async def any_private(message: Message):
    if BASE_URL:
        await message.answer("Ilovani ochish uchun pastdagi tugmani bosing.",
                             reply_markup=InlineKeyboardMarkup(inline_keyboard=[[app_button()]]))


# ---------------------------- Mini App API ----------------------------
class ApiError(Exception):
    def __init__(self, msg: str, status: int = 400, data: dict = None):
        super().__init__(msg)
        self.status = status
        self.data = data or {}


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
        resp = await handler(request)
        # katta JSON javoblar siqib yuboriladi (sekin internetda tezroq)
        if isinstance(resp, web.Response) and not isinstance(resp, web.FileResponse) and resp.body is not None \
                and isinstance(resp.body, (bytes, bytearray)) and len(resp.body) > 1400 \
                and "gzip" in request.headers.get("Accept-Encoding", "").lower():
            resp.enable_compression(web.ContentCoding.gzip)
        return resp
    except ApiError as e:
        return web.json_response({**e.data, "error": str(e)}, status=e.status)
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


NAMES: dict = {}          # Profilda o'zi yozgan ism (Telegram ismi o'rniga); havola baribir tg://user?id=…


def uname(user) -> str:
    """Ilovada ko'rinadigan ism: Profilda tahrirlangan bo'lsa — o'sha, aks holda Telegram ismi."""
    return NAMES.get(user.id) or " ".join(x for x in (user.first_name, user.last_name) if x) or str(user.id)


async def load_names():
    NAMES.clear()
    for r in await db.fetch("SELECT user_id, name FROM user_profile"):
        NAMES[r["user_id"]] = r["name"]


async def api_my_name(request: web.Request):
    """Profil: o'z ismini tahrirlash {name} (bo'sh — Telegram ismiga qaytish). Hamma lavozimlar uchun."""
    user = request["user"]
    body = await request.json()
    name = " ".join(str(body.get("name") or "").split())[:60]
    if name:
        if len(re.sub(r"[^\w]", "", name)) < 2 or re.search(r"[<>@/\\]|https?:|t\.me", name, re.I):
            raise ApiError("Ism kamida 2 harfdan iborat bo‘lsin, havola va maxsus belgilarsiz.")
        await db.execute("INSERT INTO user_profile(user_id, name, updated_at) VALUES(?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET "
                         "name=excluded.name, updated_at=excluded.updated_at", user.id, name, now_local().strftime("%Y-%m-%d %H:%M"))
        NAMES[user.id] = name
    else:
        await db.execute("DELETE FROM user_profile WHERE user_id=?", user.id)
        NAMES.pop(user.id, None)
    full = uname(user)
    await db.execute("UPDATE coordinators SET name=? WHERE user_id=?", full, user.id)
    await remember_user(user)
    return web.json_response({"name": full, "custom": user.id in NAMES,
                              "tg_name": " ".join(x for x in (user.first_name, user.last_name) if x) or str(user.id)})


async def remember_user(user):
    """Ota-onaning Telegram ismi — koordinatorga tanish ko'rinishda chiqarish uchun."""
    await db.execute("INSERT INTO users(user_id, name, updated_at) VALUES(?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET "
                     "name=excluded.name, updated_at=excluded.updated_at", user.id,
                     uname(user)[:80] or str(user.id), today())


async def api_me(request: web.Request):
    user = request["user"]
    await remember_user(user)
    groups = await db.parent_groups(user.id)
    children = [{**c, "kind": gkind(c["group_id"])} for c in await db.children_of(user.id)]
    return web.json_response({
        "user": {"id": user.id, "name": NAMES.get(user.id) or user.first_name},
        "today": today(),
        "deadline": f"{DEADLINE_HOUR}:00", "locked": deadline_passed(), "seconds_left": seconds_to_deadline(),
        "admin_edit_days": 3650 if is_director(user.id) else ADMIN_EDIT_DAYS,
        "tasks": TASKS, "active": TASK_ACTIVE, "task_zero": TASK_ZERO, "wake_idx": WAKE_TASK_INDEX, "book_idx": BOOK_TASK_INDEX,
        "director": is_director(user.id), "nudge": NUDGE_ON, "can_broadcast": can_broadcast(user.id),
        "pending_groups": (await db.fetchrow("SELECT COUNT(*) AS n FROM groups WHERE status='pending'"))["n"]
                          if is_director(user.id) else 0,
        "weekly_items": WEEKLY_ITEMS, "subtitle": APP_SUBTITLE,
        "other_bot": {"url": OTHER_BOT_URL, "label": OTHER_BOT_LABEL} if OTHER_BOT else None,
        "family_bot": (lambda m: f"https://t.me/{m.BOT_USERNAME}?startapp" if m and m.BOT_USERNAME else None)(fam_work(user.id)),
        "announcements": [dict(a) for a in await unread_announcements(user.id)] + await bc_unread(user.id),
        "parent": {"groups": groups} if (groups or children) else None,
        "children": children,
        "requests": await db.fetch("SELECT r.id, r.group_id, COALESCE(c.name, r.child_name) AS child_name, g.title AS group_title "
                                   "FROM link_requests r LEFT JOIN children c ON c.id = r.child_id JOIN groups g ON g.chat_id = r.group_id "
                                   "WHERE r.user_id=? AND r.status='pending' ORDER BY r.id", user.id),
        "teacher_groups": [{**g, "kind": gkind(g["id"]), } for g in await view_groups(request.app["bot"], user.id)],
        "viewer": is_viewer(user.id),
        "viewer_role": VIEWERS[user.id]["role"] if is_viewer(user.id) else "",
        "fb_admin": await feedback_unanswered("admin") if (is_director(user.id) or is_viewer(user.id)) else 0,
        "pending": (await director_pending(counts_only=True)) if is_director(user.id) else None,
        "quarters": [{k: q[k] for k in ("n", "start", "end", "state", "label", "range", "open")} for q in quarters()],
        "quarter": quarter_key("q"),
        "sunrise": sunrise_str(), "sunrise_city": UZ_GEO[_geo["key"]][0], "wake_step": WAKE_STEP_MIN,
        # o'zi koordinator bo'lgan sinflar (direktor/kuzatuvchi bir vaqtda koordinator ham bo'lsa — rollarni ajratish uchun)
        "reader": is_director(user.id) or is_viewer(user.id) or bool(await db.fetchrow("SELECT 1 AS x FROM coordinators WHERE user_id=?", user.id)),
        "coord_groups": [r["group_id"] for r in await db.fetch(
            "SELECT c.group_id FROM coordinators c JOIN groups g ON g.chat_id = c.group_id AND g.status = 'approved' "
            "WHERE c.user_id=?", user.id)],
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
    if WAKE_TASK_INDEX is not None and WAKE_TASK_INDEX < len(rep["tasks"]):      # vaqt yozilmaguncha bajarilmagan (bali quyoshga qarab)
        rep["tasks"][WAKE_TASK_INDEX] = bool(rep["wake_time"])

    pages = body.get("pages")
    if pages not in (None, ""):
        pages = _int(pages, "bet soni")
        if not 0 <= pages <= 2000:
            raise ApiError("Bet soni 0 dan 2000 gacha bo‘lishi kerak.")
    rep["pages"] = pages or None
    if BOOK_TASK_INDEX is not None and BOOK_TASK_INDEX < len(rep["tasks"]):      # bet yozilmaguncha bajarilmagan
        rep["tasks"][BOOK_TASK_INDEX] = bool(rep["pages"] and rep["pages"] >= BOOK_MIN_PAGES)
    return rep


def _parent_day(day: str) -> str:
    if day != today():
        raise ApiError("Faqat bugungi kun uchun belgilash mumkin. O‘tgan kunlarni sinf rahbari tuzatadi.", 403)
    return day


async def api_get_report(request: web.Request):
    child = await _own_child(request, request.query.get("child_id"))
    day = _parent_day(request.query.get("day", ""))
    out = _public(await db.get_report(child["id"], day))
    out["streak"] = (await group_streaks([child["id"]])).get(child["id"], 0)
    out["reading"] = await _book_state(child["id"], day)
    out["book_pages"] = {str(x["id"]): x["read"] for x in out["reading"] if x["read"]}
    out["lock_min"] = BOOK_LOCK_MIN
    return web.json_response(out)


BOOK_LOCK_MIN = 10           # yetib kelgan bet kiritilgach, ota-ona shuncha daqiqa ichida o'zgartira oladi; keyin — faqat koordinator


async def _book_state(cid: int, day: str) -> list:
    """Shu kun uchun kitoblar: o'qilayotgan yoki shu kuni yozilgan. base — kun boshidagi bet (oldingi kunlar bo'yicha),
    reached — shu kuni yetib kelgan bet, locked — ota-ona endi o'zgartira olmaydi."""
    logs = {r["book_id"]: r for r in await db.fetch("SELECT book_id, pages, at FROM book_log WHERE child_id=? AND day=?", cid, day)}
    rows = await db.fetch(f"SELECT * FROM books WHERE child_id=? AND ((finished IS NULL AND {BK_READING}) OR id IN "
                          f"(SELECT book_id FROM book_log WHERE child_id=? AND day=?)) ORDER BY id", cid, cid, day)
    now = now_local()
    out = []
    for b in rows:
        later = (await db.fetchrow("SELECT COALESCE(SUM(pages), 0) AS s FROM book_log WHERE book_id=? AND day >= ?", b["id"], day))["s"] or 0
        base = max(0, (b["current"] or 0) - later)
        lg = logs.get(b["id"])
        locked = False
        if lg and lg["at"]:
            try:
                locked = (now - datetime.strptime(lg["at"], "%Y-%m-%d %H:%M").replace(tzinfo=now.tzinfo)).total_seconds() > BOOK_LOCK_MIN * 60
            except ValueError:
                locked = False
        elif lg and day < now.date().isoformat():
            locked = True
        out.append({**book_out(b), "base": base, "read": lg["pages"] if lg else 0,
                    "reached": base + lg["pages"] if lg else None, "locked": locked})
    return out


async def _book_day(child: dict, day: str, rep: dict, body: dict, submit: bool, admin: bool = False) -> list:
    """«Kitob o'qish» vazifasi. Ota-ona har kitob uchun BUGUN QAYSI BETGA YETGANINI yozadi (book_reached):
    o'qilgan bet = yetgan bet − kun boshidagi bet, shuning uchun bir xil betlarni qayta sanab bo'lmaydi.
    Kiritilgach BOOK_LOCK_MIN daqiqadan keyin ota-ona o'zgartira olmaydi — faqat koordinator (admin=True).
    Vazifa kamida BOOK_MIN_PAGES bet o'qilganda bajarilgan; bet yozilsa — kitob (nomi, muallifi, necha betligi) majburiy."""
    bi = BOOK_TASK_INDEX
    if bi is None:
        return []
    cid = child["id"]
    logged = {r["book_id"]: r["pages"] for r in await db.fetch("SELECT book_id, pages FROM book_log WHERE child_id=? AND day=?", cid, day)}
    reading = await db.fetch(f"SELECT * FROM books WHERE child_id=? AND finished IS NULL AND {BK_READING} ORDER BY id", cid)
    allowed = {b["id"] for b in reading} | set(logged)
    for k, v in (body.get("book_totals") or {}).items() if isinstance(body.get("book_totals"), dict) else []:
        bid = _int(k, "kitob")
        if bid in allowed and v not in (None, ""):
            await db.execute("UPDATE books SET pages=? WHERE id=? AND child_id=?", _bk_pages(v, "Kitob necha betligi"), bid, cid)
    state = {x["id"]: x for x in await _book_state(cid, day)} if (body.get("book_reached") is not None or body.get("book_pages") is not None) else {}
    want = None
    br, bp = body.get("book_reached"), body.get("book_pages")
    if br is not None:
        if not isinstance(br, dict):
            raise ApiError("Kitob betlari noto‘g‘ri. Ilovani qayta oching.")
        want = {}
        for k, v in br.items():
            bid = _int(k, "kitob")
            if bid not in allowed or bid not in state:
                raise ApiError("Kitob javonda topilmadi. Ilovani qayta oching.")
            if v in (None, "", 0, "0"):
                continue
            n = _int(v, "bet")
            st = state[bid]
            total = (await db.fetchrow("SELECT pages FROM books WHERE id=?", bid))["pages"]
            if n <= st["base"]:
                raise ApiError(f"«{st['title']}»: oldin {st['base']}-betga yetgan. Bugun yetib kelgan betini yozing — "
                               f"{st['base'] + 1}-betdan katta bo‘lsin.", 400, {"book_id": bid, "min": st["base"] + 1})
            if total and n > total:
                raise ApiError(f"«{st['title']}» {total} betlik — {total}-betdan oshmasin.", 400, {"book_id": bid})
            if n - st["base"] > 2000:
                raise ApiError("Bir kunda 2000 betdan ko‘p bo‘lmaydi.")
            want[bid] = n - st["base"]
    elif bp is not None:                              # eski ilova: o'qilgan bet soni
        if not isinstance(bp, dict):
            raise ApiError("Kitob betlari noto‘g‘ri. Ilovani qayta oching.")
        want = {}
        for k, v in bp.items():
            bid = _int(k, "kitob")
            if bid not in allowed:
                raise ApiError("Kitob javonda topilmadi. Ilovani qayta oching.")
            n = _int(v, "bet soni") if v not in (None, "") else 0
            if not 0 <= n <= 2000:
                raise ApiError("Bet soni 0 dan 2000 gacha bo‘lishi kerak.")
            if n:
                want[bid] = n
    if want is not None:
        if not admin:                                 # 10 daqiqadan keyin — faqat koordinator
            for bid, x in state.items():
                if x["locked"] and want.get(bid, 0) != logged.get(bid, 0):
                    raise ApiError(f"«{x['title']}» uchun bugun {x['reached']}-betga yetgani yozilgan. "
                                   f"{BOOK_LOCK_MIN} daqiqadan keyin o‘zgartirib bo‘lmaydi — sinf koordinatoriga murojaat qiling.",
                                   403, {"locked": bid})
        rep["pages"] = sum(want.values()) or None
    pages = rep["pages"] or 0
    if submit and pages and not admin:
        if not allowed:
            raise ApiError("Kitob o‘qigan bo‘lsa, qaysi kitobni o‘qiyotganini yozing: kitob nomi, muallifi va necha betligi.", 400, {"need_book": True})
        if len(allowed) >= 2 and want is None:
            raise ApiError("Har bir kitob bo‘yicha qaysi betga yetganini yozing.", 400, {"need_pages": True})
        if want is None:                              # eski ilova: bitta kitob — hammasi shunga
            want = {next(iter(allowed)): pages}
        for bid in want:
            b = await db.fetchrow("SELECT title, pages FROM books WHERE id=?", bid)
            if b and not b["pages"]:
                raise ApiError(f"«{b['title']}» kitobi necha betligini yozing.", 400, {"need_total": bid})
    if bi < len(rep["tasks"]):
        rep["tasks"][bi] = pages >= BOOK_MIN_PAGES
    if want is None:
        return []
    finished = []
    for bid in set(want) | set(logged):
        new, old = want.get(bid, 0), logged.get(bid, 0)
        if new == old:
            continue
        b = await db.fetchrow("SELECT * FROM books WHERE id=? AND child_id=?", bid, cid)
        if b:
            cur = max(0, (b["current"] or 0) + new - old)
            st, fin = b["status"], b["finished"]
            if b["pages"] and cur >= b["pages"]:
                cur = b["pages"]
                if await has_summary(bid):             # xulosasiz «O'qigan» bo'lmaydi
                    st = "done"
                    if not fin:
                        fin = day
                        finished.append(b["title"])
            elif fin == day and st == "done":         # shu kuni tugagan deb belgilangan edi — qaytadi
                st, fin = "reading", None
            await db.execute("UPDATE books SET current=?, status=?, finished=? WHERE id=?", cur, st, fin, bid)
        if not new:
            await db.execute("DELETE FROM book_log WHERE child_id=? AND day=? AND book_id=?", cid, day, bid)
        elif old:
            await db.execute("UPDATE book_log SET pages=? WHERE child_id=? AND day=? AND book_id=?", new, cid, day, bid)   # vaqti — birinchi kiritilgan payt
        else:
            await db.execute("INSERT INTO book_log(child_id, day, book_id, pages, at) VALUES(?, ?, ?, ?, ?)", cid, day, bid, new,
                             now_local().strftime("%Y-%m-%d %H:%M"))
    return finished


async def api_post_report(request: web.Request):
    body = await request.json()
    child = await _own_child(request, body.get("child_id"))
    day = _parent_day(str(body.get("day", "")))
    if deadline_passed():
        raise ApiError(f"Bugungi muddat soat {DEADLINE_HOUR}:00 da tugadi. O‘zgartirish kerak bo‘lsa, "
                       "sinf rahbariga murojaat qiling.", 403)
    prev = await db.get_report(child["id"], day)
    snap = lambda r_: {"tasks": list(r_["tasks"]), "pages": r_["pages"], "wake": r_["wake_time"]}
    before = snap(prev) if prev["submitted_at"] else None
    rep = _apply_body(dict(prev, tasks=list(prev["tasks"])), body)
    finished_books = await _book_day(child, day, rep, body, bool(body.get("submit")))
    user = request["user"]
    rep["parent_name"] = uname(user)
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
            await request.app["bot"].send_message(user.id, thanks_text(child["name"], group["title"] if group else "", rep, gkind(child["group_id"])))
        except Exception as e:
            logging.info("Minnatdorchilik xabari yetmadi: %s", e)
    if before and snap(rep) != before:                  # yuborilgandan keyin o'zgartirildi — koordinator ko'radi
        last = await db.fetchrow("SELECT id, at, before FROM report_changes WHERE child_id=? AND day=? ORDER BY id DESC LIMIT 1", child["id"], day)
        now_s = now_local().strftime("%Y-%m-%d %H:%M")
        if last and last["at"] == now_s:              # bir daqiqa ichidagi ketma-ket saqlashlar — bitta yozuv
            await db.execute("UPDATE report_changes SET after=? WHERE id=?", json.dumps(snap(rep)), last["id"])
        else:
            await db.execute("INSERT INTO report_changes(child_id, day, at, user_id, before, after) VALUES(?, ?, ?, ?, ?, ?)",
                             child["id"], day, now_s, user.id, json.dumps(before), json.dumps(snap(rep)))
    need = [b["title"] for b in await db.fetch(f"SELECT title FROM books WHERE child_id=? AND finished IS NULL AND {BK_READING} "
                                                "AND pages IS NOT NULL AND current >= pages", child["id"])]
    return web.json_response({**_public(rep), "finished_books": finished_books, "need_summary": need})


# --- Admin (sinf rahbari): istalgan kunni tuzatish ---
async def _admin_child(request, child_id) -> dict:
    child = await db.get_child_any(_int(child_id))
    if not child:
        raise ApiError("Farzand topilmadi.", 404)
    await _teacher_group(request, child["group_id"])
    return child


def _admin_day(day: str, unlimited: bool = False) -> str:
    """Koordinator — oxirgi ADMIN_EDIT_DAYS kun; bosh koordinator (unlimited) — istalgan o'tgan kun."""
    try:
        d = datetime.strptime(day, "%Y-%m-%d").date()
    except ValueError:
        raise ApiError("Sana noto‘g‘ri.")
    t = now_local().date()
    if d > t:
        raise ApiError("Kelajak kunni tuzatib bo‘lmaydi.")
    if unlimited:
        if d.year < 2020:
            raise ApiError("Sana noto‘g‘ri.")
        return day
    if (t - d).days > ADMIN_EDIT_DAYS:
        raise ApiError(f"Faqat oxirgi {ADMIN_EDIT_DAYS} kun ichidagi kunlarni tuzatish mumkin.")
    return day


async def api_admin_get_report(request: web.Request):
    child = await _admin_child(request, request.query.get("child_id"))
    day = _admin_day(request.query.get("day", ""), is_director(request["user"].id))
    rep = await db.get_report(child["id"], day)
    return web.json_response({**_public(rep), "kind": gkind(child["group_id"]), "child": {"id": child["id"], "name": child["name"],
                                                        "group_title": child["group_title"]},
                              "parent_name": rep.get("parent_name"), "reading": await _book_state(child["id"], day),
                              "changes": [{"at": r["at"], "before": json.loads(r["before"] or "{}"), "after": json.loads(r["after"] or "{}")}
                                          for r in await db.fetch("SELECT * FROM report_changes WHERE child_id=? AND day=? ORDER BY id", child["id"], day)]})


async def api_admin_post_report(request: web.Request):
    body = await request.json()
    child = await _admin_child(request, body.get("child_id"))
    day = _admin_day(str(body.get("day", "")), is_director(request["user"].id))
    before = await db.fetchrow("SELECT * FROM reports WHERE child_id=? AND day=?", child["id"], day)
    await audit(request, "report_edit", "report", f"{child['id']}:{day}", f"{child['name']} — {pretty_date(day)}", child["group_id"],
                {"child_id": child["id"], "day": day, "before": dict(before) if before else None})
    rep = _apply_body(await db.get_report(child["id"], day), body)
    await _book_day(child, day, rep, body, False, admin=True)       # koordinator — kitob betlarini istalgan vaqtda tuzatadi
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
            ok = day_full(tasks_scored(r), gkind(child["group_id"]))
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
                              "calendar": cal, "weeks": weeks, "kind": gkind(child["group_id"]),
                              "weekly_items": weekly_items(gkind(child["group_id"])), **(await child_extras(child, year, month))})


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
    elif quarter_key(period) is not None:
        start, end, label = quarter_bounds(quarter_key(period))
    elif is_range(period):
        start, end = parse_range(period)
        label = range_label(start, end)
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
    return start, end, work_days(start, end), label


_RANGE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.\.(\d{4}-\d{2}-\d{2})$")
RANGE_MAX_DAYS = 400


def parse_range(period):
    """«2026-09-01..2026-10-15» — istalgan davr oralig'i (Hisobot). Noto'g'ri bo'lsa ApiError; oraliq bo'lmasa None."""
    m = _RANGE_RE.match(str(period or ""))
    if not m:
        return None
    try:
        a, b = (datetime.strptime(x, "%Y-%m-%d").date() for x in m.groups())
    except ValueError:
        raise ApiError("Sana noto‘g‘ri.")
    t = now_local().date()
    if a > b:
        a, b = b, a
    if a > t:
        raise ApiError("Davr boshi kelajakda bo‘lmasin.")
    b = min(b, t)
    if (b - a).days + 1 > RANGE_MAX_DAYS:
        raise ApiError(f"Oraliq {RANGE_MAX_DAYS} kundan oshmasin.")
    return a, b


def range_label(a, b) -> str:
    t = now_local().date()
    f = lambda d: _uz_day(d) + (f" {d.year}" if d.year != t.year or a.year != b.year else "")
    return f(a) if a == b else f"{f(a)} – {f(b)}"


def is_range(period) -> bool:
    return bool(_RANGE_RE.match(str(period or "")))


async def rep_range(period: str, default: str = "week"):
    """Hisobot davri: day | week | month | year | «YYYY-MM-DD..YYYY-MM-DD» -> (start, end, label)."""
    r = parse_range(period)
    if r:
        return r[0], r[1], range_label(*r)
    t = now_local().date()
    if period == "year":
        return school_year_start(t), t, f"O‘quv yili, {_uz_day(school_year_start(t))}dan"
    start, end, _w, label = await period_range(period if period in ("day", "week", "month") or quarter_key(period) is not None else default)
    return start, end, label


def period_title(period) -> str:
    r = parse_range(period) if is_range(period) else None
    return range_label(*r) if r else PERIOD_TITLES.get(period, str(period))


async def class_ranking(group_id: int, period: str, ym=None, highlight=None) -> dict:
    """period: day | week | month | all. Foiz: kunlik — bugungi vazifalar ulushi;
    qolganlari — period_scores (har vazifa ulushi + haftalik insho va xulq)."""
    start, end, days, label = await period_range(period, ym, group_id)
    kids = await db.group_children(group_id)
    sc = await period_scores(kids, start, end) if period != "day" else {}
    rows = await db.fetch(
        "SELECT r.child_id, r.tasks, r.pages, r.wake_time, r.day FROM reports r JOIN children c ON c.id = r.child_id "
        "WHERE c.group_id=? AND r.day BETWEEN ? AND ? AND r.submitted_at IS NOT NULL",
        group_id, start.isoformat(), end.isoformat())
    stat: dict = {}
    gk = gkind(group_id)
    for r in rows:
        stored = tasks_scored(r)
        d_, p_ = task_counts(stored, gk)
        st = stat.setdefault(r["child_id"], {"full": 0, "submitted": 0, "pages": 0, "done": 0, "of": n_active(gk)})
        st["submitted"] += 1
        st["full"] += day_full(stored, gk)
        st["done"] += d_
        st["of"] = p_ or n_active(gk)
        st["pages"] += r["pages"] or 0
    items = []
    for c in kids:
        st = stat.get(c["id"], {"full": 0, "submitted": 0, "pages": 0, "done": 0, "of": n_active(gk)})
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
                    "insho": x.get("insho"), "xulq": x.get("xulq"), "me": x["id"] == highlight})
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


SCORE_BANDS = [("a’lo", 90, 100), ("yaxshi", 70, 89), ("o‘rta", 50, 69), ("past", 1, 49), ("0%", 0, 0)]


def _median(xs):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return None
    return round(xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2)


def _bands(vals):
    return [sum(1 for v in vals if lo <= v <= hi) for _, lo, hi in SCORE_BANDS]


async def school_stats(period: str, ym=None, my_groups=(), my_children=(), _full=False) -> dict:
    start, end, days, label = await period_range(period, ym)
    groups = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    kids = [c for c in await db.fetch("SELECT id, name, group_id FROM children") if c["group_id"] in groups]
    rows = await db.fetch(
        "SELECT child_id, tasks, pages, wake_time, day FROM reports WHERE day BETWEEN ? AND ? AND submitted_at IS NOT NULL",
        start.isoformat(), end.isoformat())
    n = len(TASKS)
    kind_of = {c["id"]: gkind(c["group_id"]) for c in kids}
    st = {c["id"]: {"full": 0, "submitted": 0, "done": 0, "of": n, "pages": 0, "wakes": [],
                    "tdone": [0] * n, "tdays": [0] * n} for c in kids}
    for r in rows:
        s_ = st.get(r["child_id"])
        if s_ is None:
            continue
        raw = tasks_scored(r)
        stored = [bool(x) for x in raw][:n]
        k_ = kind_of.get(r["child_id"], "main")
        mk = task_mask(k_)
        d_, p_ = task_counts(raw, k_)
        s_["submitted"] += 1
        s_["full"] += day_full(raw, k_)
        s_["done"] += d_
        s_["of"] = p_ or n_active(k_)
        s_["pages"] += r["pages"] or 0
        for i, v in enumerate(stored):
            if not mk[i]:
                continue          # 0-sinfga tegishli bo'lmagan vazifa — bu bola uchun hisobga kirmaydi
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
        return {"id": p["id"], "name": p["name"], "cls": p["cls"], "value": value, "me": p["me"]}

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
    ver: dict = {}
    for b in await db.fetch("SELECT child_id, verified_at FROM books WHERE finished BETWEEN ? AND ?", start.isoformat(), end.isoformat()):
        fin[b["child_id"]] = fin.get(b["child_id"], 0) + 1
        if b["verified_at"]:
            ver[b["child_id"]] = ver.get(b["child_id"], 0) + 1
    readers = [dict(p, _b=fin.get(p["id"], 0)) for p in pupils if fin.get(p["id"])]
    top_b, more_b = _leaders(readers, key=lambda x: x["_b"])
    book_leaders = {"leaders": [pub(p, f"{p['_b']} ta kitob" + (f" · {ver[p['id']]} ✓" if ver.get(p["id"]) else "")) for p in top_b], "more": more_b,
                    "total": sum(fin.get(p["id"], 0) for p in pupils)}

    # --- Professional statistika: o'tgan davr bilan solishtirish, taqsimot, mediana ---
    prev_pct, prev_label = {}, None
    qn = quarter_key(period)
    if (period in ("week", "month") or (qn and qn > 1)) and kids:
        span = (end - start).days
        if qn:                                   # chorak — oldingi chorak bilan
            ps_, pe_, _l = quarter_bounds(qn - 1)
        else:
            ps_ = start - timedelta(days=7) if period == "week" else (start - timedelta(days=1)).replace(day=1)
            pe_ = min(ps_ + timedelta(days=span), start - timedelta(days=1))
        psc = await period_scores(kids, ps_, pe_)
        # o'tgan davrda bot bilan ishlamagan bolalar solishtirilmaydi (soxta «o'sish» chiqmasin)
        prev_pct = {cid: v["pct"] for cid, v in psc.items() if v["submitted"]}
        prev_label = f"{qn - 1}-chorak" if qn else ("o‘tgan hafta" if period == "week" else "o‘tgan oy")
    for p in pupils:
        p["delta"] = (p["pct"] - prev_pct[p["id"]]) if (p["id"] in prev_pct and p["submitted"]) else None
    _cr = await db.fetch("SELECT group_id, user_id, name FROM coordinators")
    coords = {r["group_id"]: r["name"] for r in _cr}
    cids = {r["group_id"]: r["user_id"] for r in _cr}          # ism ustiga bosilsa — Telegram lichkasi
    active_idx = [i for i in range(n) if TASK_ACTIVE[i]]
    for c in classes:
        ps = [p for p in pupils if p["group_id"] == c["id"]]
        vals = [p["pct"] for p in ps]
        best_p = sorted(ps, key=lambda x: (-x["pct"], -x["pages"], x["name"]))[0]
        prev_vals = [prev_pct[p["id"]] for p in ps if p["id"] in prev_pct]
        cur_cmp = [p["pct"] for p in ps if p["id"] in prev_pct]
        rated = [(c["trate"][i], i) for i in active_idx if c["trate"][i] is not None]
        sub = sum(p["submitted"] for p in ps)
        c.update({
            "median": _median(vals), "min": min(vals), "max": max(vals),
            "active_pct": percent(c["active"], c["pupils"]), "dist": _bands(vals),
            "excellent": sum(1 for v in vals if v >= 90), "low": sum(1 for v in vals if v < 50),
            "full_pct": percent(sum(p["full"] for p in ps), sub) if sub else None,
            "coordinator": coords.get(c["id"]), "coordinator_id": cids.get(c["id"]),
            "best": {"name": best_p["name"], "pct": best_p["pct"]} if best_p["submitted"] else None,
            "delta": round(sum(cur_cmp) / len(cur_cmp) - sum(prev_vals) / len(prev_vals)) if prev_vals else None,
            "strong": TASKS[max(rated)[1]] if len(rated) > 1 else None,
            "weak": TASKS[min(rated)[1]] if len(rated) > 1 and min(rated)[0] < max(rated)[0] else None,
        })
    for item in tasks_out:
        i = item["i"]
        td = sum(p["tdays"][i] for p in pupils)
        item["rate"] = percent(sum(p["tdone"][i] for p in pupils), td) if td else None
        item["classes"] = sorted(({"title": c["title"], "pct": c["trate"][i], "me": c["me"]} for c in classes if c["trate"][i] is not None),
                                 key=lambda x: (-x["pct"], title_key(x["title"])))
    ranked = sorted((p for p in pupils if p["submitted"]), key=lambda x: (-x["pct"], -x["pages"], x["name"]))
    top_out, place, prev = [], 0, None
    for j, p in enumerate(ranked, 1):
        if (p["pct"], p["pages"]) != prev:
            place, prev = j, (p["pct"], p["pages"])
        top_out.append({"id": p["id"], "place": place, "name": p["name"], "cls": p["cls"], "pct": p["pct"], "pages": p["pages"],
                        "full": p["full"], "submitted": p["submitted"], "delta": p["delta"], "me": p["me"]})
    improved = sorted((p for p in pupils if p["delta"] and p["delta"] > 0), key=lambda x: (-x["delta"], -x["pct"], x["name"]))[:10]
    class_best = []
    for c in sorted(classes, key=lambda c: title_key(c["title"])):
        ps = sorted((p for p in pupils if p["group_id"] == c["id"] and p["submitted"]), key=lambda x: (-x["pct"], -x["pages"], x["name"]))
        if ps:
            class_best.append({"title": c["title"], "name": ps[0]["name"], "pct": ps[0]["pct"], "me": ps[0]["me"],
                               "ties": sum(1 for q in ps if q["pct"] == ps[0]["pct"]) - 1})
    all_vals = [p["pct"] for p in pupils]
    cmp_now = [p["pct"] for p in pupils if p["id"] in prev_pct]
    sub_all = sum(p["submitted"] for p in pupils)
    pro = {
        "median": _median(all_vals), "dist": _bands(all_vals), "bands": [b[0] for b in SCORE_BANDS],
        "excellent": sum(1 for v in all_vals if v >= 90), "low": sum(1 for v in all_vals if v < 50),
        "perfect": sum(1 for v in all_vals if v >= 100),
        "full_pct": percent(sum(p["full"] for p in pupils), sub_all) if sub_all else None,
        "active_pct": percent(sum(1 for p in pupils if p["submitted"]), len(pupils)),
        "prev_label": prev_label,
        "prev_avg": round(sum(prev_pct.values()) / len(prev_pct)) if prev_pct else None,
        "delta": round(sum(cmp_now) / len(cmp_now) - sum(prev_pct.values()) / len(prev_pct)) if prev_pct and cmp_now else None,
        "up": sum(1 for p in pupils if p["delta"] is not None and p["delta"] > 0),
        "down": sum(1 for p in pupils if p["delta"] is not None and p["delta"] < 0),
        "class_avg_spread": [min((c["avg"] for c in classes), default=0), max((c["avg"] for c in classes), default=0)],
    }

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
        "classes": [{k: c[k] for k in ("place", "title", "pupils", "active", "avg", "pages", "me", "median", "min", "max",
                                        "active_pct", "dist", "excellent", "low", "full_pct", "coordinator", "best", "delta",
                                        "strong", "weak")} for c in classes],
        "top": top_out, "ranked_total": len(top_out),
        "pro": pro,
        "improved": [{"name": p["name"], "cls": p["cls"], "pct": p["pct"], "delta": p["delta"], "me": p["me"]} for p in improved],
        "class_best": class_best,
        "tasks": [{k: v for k, v in t.items()} for t in tasks_out],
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
    if is_viewer(user.id) and await db.get_group(gid):
        return gid, False
    linked = any(g["id"] == gid for g in await db.parent_groups(user.id)) or \
        any(k["group_id"] == gid for k in await db.children_of(user.id))
    if not linked:
        raise ApiError("Bu sinf jadvalini ko‘rish uchun shu guruhga ulaning.", 403)
    return gid, False


async def api_timetable_groups(request: web.Request):
    """Foydalanuvchi ko'ra oladigan sinflar ro'yxati (jadval bo'limi uchun)."""
    user = request["user"]
    teach = await view_groups(request.app["bot"], user.id)
    seen, out = set(), []
    for g in teach:
        out.append({"id": g["id"], "title": g["title"], "can_edit": not g["ro"]}); seen.add(g["id"])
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
    who = uname(user)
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
    if not (pg or kids or tg_ or is_viewer(user.id)):
        raise ApiError("Maktab bo‘limini ko‘rish uchun avval guruhdagi «Vazifalarni belgilash» tugmasini bosing.", 403)
    period = request.query.get("period", "week")
    ym = parse_month(request.query.get("ym", "")) if request.query.get("ym") else None
    my_groups = set(pg) | set(tg_) | {k["group_id"] for k in kids}
    return web.json_response(await school_stats(period, ym, my_groups, {k["id"] for k in kids}))


async def task_detail(i: int, period: str, ym=None, my_groups=(), my_children=()) -> dict:
    """Bitta vazifaning to'liq statistikasi: bajarilish %, o'tgan davr bilan farq, kunlar dinamikasi, hafta kunlari,
    sinflar kesimi, o'quvchilar ro'yxati (bajargan kun / topshirgan kun), hech bajarmaganlar."""
    if not (0 <= i < len(TASKS)):
        raise ApiError("Vazifa topilmadi.", 404)
    start, end, days, label = await period_range(period, ym)
    groups = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    kids = {c["id"]: c for c in await db.fetch("SELECT id, name, group_id FROM children") if c["group_id"] in groups}
    kids = {k: c for k, c in kids.items() if task_mask(gkind(c["group_id"]))[i]}

    async def collect(a, b):
        rows = await db.fetch("SELECT child_id, day, tasks, pages, wake_time FROM reports WHERE day BETWEEN ? AND ? AND submitted_at IS NOT NULL",
                              a.isoformat(), b.isoformat())
        out = []
        for r in rows:
            if r["child_id"] not in kids:
                continue
            raw = tasks_scored(r)
            v = raw[i] if i < len(raw) else False
            out.append((r, _num(min(1.0, max(0.0, float(v)))) if isinstance(v, (int, float)) and not isinstance(v, bool) else bool(v)))
        return out
    cur = await collect(start, end)
    span = (end - start).days + 1
    prev = await collect(start - timedelta(days=span), start - timedelta(days=1)) if period != "all" else []
    rate = lambda L: percent(sum(v for _, v in L), len(L)) if L else None
    per = {k: {"done": 0, "of": 0, "pages": 0, "wakes": []} for k in kids}
    by_day: dict = {}
    by_wd = [[0, 0] for _ in range(7)]
    for r, v in cur:
        p_ = per[r["child_id"]]
        p_["of"] += 1; p_["done"] += v
        if v and i == BOOK_TASK_INDEX:
            p_["pages"] += r["pages"] or 0
        if v and i == WAKE_TASK_INDEX and r["wake_time"]:
            h, m = r["wake_time"].split(":"); p_["wakes"].append(int(h) * 60 + int(m))
        d_ = by_day.setdefault(r["day"], [0, 0]); d_[0] += v; d_[1] += 1
        wd = datetime.strptime(r["day"], "%Y-%m-%d").weekday(); by_wd[wd][0] += v; by_wd[wd][1] += 1
    pupils = []
    for k, p_ in per.items():
        c = kids[k]
        x = {"id": k, "name": c["name"], "cls": groups[c["group_id"]], "group_id": c["group_id"], "done": _num(p_["done"]), "of": p_["of"],
             "pct": percent(p_["done"], p_["of"]) if p_["of"] else None, "me": k in my_children}
        if i == BOOK_TASK_INDEX:
            x["pages"] = p_["pages"]
        if i == WAKE_TASK_INDEX and p_["wakes"]:
            x["wake"] = _hm(sum(p_["wakes"]) / len(p_["wakes"]))
        pupils.append(x)
    pupils.sort(key=lambda x: (x["pct"] is None, -(x["pct"] or 0), -x["done"], x["name"]))
    classes = []
    for gid, title in groups.items():
        ps = [p for p in pupils if p["group_id"] == gid]
        if not ps:
            continue
        of = sum(p["of"] for p in ps)
        classes.append({"id": gid, "title": title, "pupils": len(ps), "did": sum(1 for p in ps if p["done"]),
                        "pct": percent(sum(p["done"] for p in ps), of) if of else None, "me": gid in my_groups})
    classes.sort(key=lambda c: (c["pct"] is None, -(c["pct"] or 0), c["title"]))
    day_list = []
    d = start
    while d <= end:
        x = by_day.get(d.isoformat())
        day_list.append({"day": d.isoformat(), "label": f"{d.day}.{d.month:02d}", "wd": WD_SHORT[d.weekday()],
                         "pct": percent(*x) if x and x[1] else None, "n": x[1] if x else 0})
        d += timedelta(days=1)
    r_now, r_prev = rate(cur), rate(prev)
    out = {"i": i, "title": TASKS[i], "label": label, "days_n": days, "rate": r_now, "prev": r_prev,
           "delta": (r_now - r_prev) if r_now is not None and r_prev is not None else None,
           "done": sum(v for _, v in cur), "submitted": len(cur),
           "did": sum(1 for p in pupils if p["done"]), "never": sum(1 for p in pupils if p["of"] and not p["done"]),
           "silent": sum(1 for p in pupils if not p["of"]), "pupils_n": len(pupils),
           "full": sum(1 for p in pupils if p["of"] and p["done"] == p["of"]),
           "days": day_list[-62:], "weekdays": [{"wd": WD_SHORT[k], "pct": percent(*x) if x[1] else None} for k, x in enumerate(by_wd[:6])],
           "classes": classes, "pupils": [p for p in pupils if p["of"]][:300], "kind": "book" if i == BOOK_TASK_INDEX else "wake" if i == WAKE_TASK_INDEX else "count"}
    if i == BOOK_TASK_INDEX:
        out["pages"] = sum(p.get("pages", 0) for p in pupils)
    return out


async def api_school_task(request: web.Request):
    user = request["user"]
    pg = [g["id"] for g in await db.parent_groups(user.id)]
    kids = await db.children_of(user.id)
    tg_ = [g["id"] for g in await teacher_groups(request.app["bot"], user.id)]
    if not (pg or kids or tg_ or is_viewer(user.id)):
        raise ApiError("Maktab bo‘limini ko‘rish uchun avval guruhdagi «Vazifalarni belgilash» tugmasini bosing.", 403)
    my_groups = set(pg) | set(tg_) | {k["group_id"] for k in kids}
    period = request.query.get("period", "week")
    out = await task_detail(_int(request.query.get("i"), "vazifa"), period if period in ("day", "week", "month", "all") or quarter_key(period) is not None else "week", None,
                            my_groups, {k["id"] for k in kids})
    if not (tg_ or is_director(user.id) or is_viewer(user.id)):       # ota-ona: faqat yetakchilar va o'z farzandi
        out["pupils"] = [p for k, p in enumerate(out["pupils"]) if k < 10 or p["me"]]
    return web.json_response(out)


async def api_rank(request: web.Request):
    """Ota-ona: child_id bilan (o'z farzandi belgilanadi). Admin: group_id bilan."""
    period = request.query.get("period", "month")
    ym = parse_month(request.query.get("ym", "")) if request.query.get("ym") else None
    if request.query.get("child_id"):
        child = await _own_child(request, request.query.get("child_id"))
        return web.json_response(await class_ranking(child["group_id"], period, ym, highlight=child["id"]))
    gid = await _teacher_group(request, request.query.get("group_id"))
    return web.json_response(await class_ranking(gid, period, ym))


MAX_PARENTS = 3       # bitta bolaga nechta ota-ona (ona, ota, buvi...) bog'lanishi mumkin


async def api_add_child(request: web.Request):
    """Eski usul (ism yozib qo'shish) endi so'rov bo'lib ketadi — koordinator tasdiqlaydi."""
    body = await request.json()
    return await _create_link_request(request, body.get("group_id"), None, body.get("name"))


async def api_roster_for_parent(request: web.Request):
    """Ota-ona: sinf ro'yxati (faqat ismlar) — o'z farzandini tanlash uchun."""
    gid = await _parent_group(request, request.query.get("group_id"))
    uid = request["user"].id
    linked = {r["child_id"]: r["n"] for r in await db.fetch(
        "SELECT cp.child_id, COUNT(*) AS n FROM child_parents cp JOIN children c ON c.id = cp.child_id "
        "WHERE c.group_id=? GROUP BY cp.child_id", gid)}
    mine = {c["id"] for c in await db.children_of(uid)}
    pend = {r["child_id"] for r in await db.fetch(
        "SELECT child_id FROM link_requests WHERE user_id=? AND status='pending' AND child_id IS NOT NULL", uid)}
    items = [{"id": c["id"], "name": c["name"], "mine": c["id"] in mine, "pending": c["id"] in pend,
              "full": linked.get(c["id"], 0) >= MAX_PARENTS} for c in await db.group_children(gid)]
    return web.json_response({"group_id": gid, "items": items})


async def api_link_request(request: web.Request):
    body = await request.json()
    return await _create_link_request(request, body.get("group_id"), body.get("child_id"), body.get("child_name"))


async def _create_link_request(request, group_id, child_id, child_name):
    gid = await _parent_group(request, group_id)
    user = request["user"]
    uid = user.id
    if child_id not in (None, ""):
        child_id = _int(child_id, "farzand")
        child = await db.fetchrow("SELECT * FROM children WHERE id=? AND group_id=?", child_id, gid)
        if not child:
            raise ApiError("Bu o‘quvchi sinf ro‘yxatida topilmadi.", 404)
        if await db.get_child(child_id, uid):
            raise ApiError("Siz bu farzandga allaqachon bog‘langansiz.")
        if len(await db.child_parent_ids(child_id)) >= MAX_PARENTS:
            raise ApiError("Bu o‘quvchiga ota-onalar bog‘lanib bo‘lgan. Koordinatorga murojaat qiling.")
        child_name = None
        dup = await db.fetchrow("SELECT id FROM link_requests WHERE user_id=? AND child_id=? AND status='pending'", uid, child_id)
    else:
        child_id = None
        child_name = " ".join(str(child_name or "").split())
        if not 2 <= len(child_name) <= 60:
            raise ApiError("Farzandingizning familiyasi va ismini yozing (2–60 belgi).")
        dup = await db.fetchrow("SELECT id FROM link_requests WHERE user_id=? AND group_id=? AND child_id IS NULL "
                                "AND LOWER(child_name)=LOWER(?) AND status='pending'", uid, gid, child_name)
    if dup:
        raise ApiError("So‘rov allaqachon yuborilgan — koordinator tasdiqlashini kuting.")
    pname = uname(user)[:80]
    await remember_user(user)
    row = await db.insert_returning(
        "INSERT INTO link_requests(group_id, user_id, parent_name, child_id, child_name, created_at) "
        "VALUES(?, ?, ?, ?, ?, ?) RETURNING id", gid, uid, pname, child_id, child_name,
        now_local().strftime("%Y-%m-%d %H:%M"))
    await notify_link_request(request.app["bot"], row["id"])
    return web.json_response({"ok": True, "id": row["id"], "pending": True})


async def api_link_cancel(request: web.Request):
    rid = _int(request.match_info["req_id"])
    await db.execute("DELETE FROM link_requests WHERE id=? AND user_id=? AND status='pending'", rid, request["user"].id)
    return web.json_response({"ok": True})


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
    raise ApiError("Farzandning sinfini koordinator o‘zgartiradi.", 403)


async def api_delete_child(request: web.Request):
    """Ota-ona faqat o'z bog'lanishini bekor qiladi; bola va uning natijalari ro'yxatda qoladi."""
    child = await _own_child(request, request.match_info["child_id"])
    await db.unlink_parent(child["id"], request["user"].id)
    return web.json_response({"ok": True})


async def _teacher_group(request, group_id) -> int:
    gid = _int(group_id, "guruh")
    uid = request["user"].id
    groups = await teacher_groups(request.app["bot"], uid)
    if any(g["id"] == gid for g in groups):
        return gid
    if is_viewer(uid):
        if not _is_read(request):
            raise ApiError("Sizda faqat ko‘rish huquqi bor — o‘zgartira olmaysiz.", 403)
        if await db.get_group(gid):
            return gid
    raise ApiError("Bu bo‘lim faqat sinf koordinatori uchun.", 403)


def title_key(title) -> list:
    """Sinf nomlarini tabiiy tartibda saralash: "2-sinf" < "10-sinf" (raqamlar son sifatida)."""
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.split(r"(\d+)", str(title or "").strip().lower()) if p]


async def view_groups(bot, user_id: int) -> list:
    """Koordinator/direktor tahrirlaydigan guruhlar + kuzatuvchi faqat ko'radigan guruhlar (ro=True). Nomi bo'yicha saralangan."""
    own = [{**g, "ro": False} for g in await teacher_groups(bot, user_id)]
    if is_viewer(user_id):
        seen = {g["id"] for g in own}
        own += [{"id": g["chat_id"], "title": g["title"], "ro": True} for g in await db.all_groups() if g["chat_id"] not in seen]
    return sorted(own, key=lambda g: title_key(g["title"]))


# ---------------------------- E'tibor kerak bo'lgan bolalar ----------------------------
# Kechagi kundan orqaga qarab: dam olish kunlarini o'tkazib, necha ish kuni ketma-ket yubormagani sanaladi.
# Ota-onasi ulanmagan bola hisobga kirmaydi; ota-ona ulangan kundan oldingi kunlar sanalmaydi.
async def attention_list(group_ids: list, today_d=None, acked: bool = True) -> dict:
    """{guruh: [{"id", "name", "days", "last", "parents": [{"id", "name"}], "ack"}]} — kamida ATTENTION_DAYS kun.
    "ack" — koordinator "e'tibor berdim" degan bo'lsa: {"day", "note", "by", "at"}. Belgidan keyin yana ATTENTION_DAYS
    ish kuni yubormasa — belgi eskiradi va bola yana ro'yxatga tushadi; yuborsa — o'zi chiqib ketadi. acked=False — belgilanganlarsiz."""
    today_d = today_d or now_local().date()
    if not group_ids:
        return {}
    marks = ",".join("?" * len(group_ids))
    kids = await db.fetch(
        f"SELECT c.id, c.name, c.group_id, MIN(cp.linked_at) AS since FROM children c "
        f"JOIN child_parents cp ON cp.child_id = c.id WHERE c.group_id IN ({marks}) GROUP BY c.id, c.name, c.group_id",
        *group_ids)
    if not kids:
        return {}
    window = today_d - timedelta(days=60)
    ids = [k["id"] for k in kids]
    km = ",".join("?" * len(ids))
    subs: dict = {}
    for r in await db.fetch(f"SELECT child_id, day FROM reports WHERE child_id IN ({km}) AND day >= ? AND day < ? "
                            f"AND submitted_at IS NOT NULL", *ids, window.isoformat(), today_d.isoformat()):
        subs.setdefault(r["child_id"], set()).add(r["day"])
    last_any = {r["child_id"]: r["d"] for r in await db.fetch(
        f"SELECT child_id, MAX(day) AS d FROM reports WHERE child_id IN ({km}) AND day < ? AND submitted_at IS NOT NULL "
        f"GROUP BY child_id", *ids, today_d.isoformat())}
    parents: dict = {}
    for r in await db.fetch(f"SELECT cp.child_id, cp.user_id, u.name FROM child_parents cp LEFT JOIN users u "
                            f"ON u.user_id = cp.user_id WHERE cp.child_id IN ({km})", *ids):
        parents.setdefault(r["child_id"], []).append({"id": r["user_id"], "name": r["name"] or "Ota-ona"})
    acks = {r["child_id"]: r for r in await db.fetch(f"SELECT * FROM attention_acks WHERE child_id IN ({km})", *ids)}
    out: dict = {}
    for k in kids:
        since = window
        try:
            since = max(window, datetime.strptime(str(k["since"] or "")[:10], "%Y-%m-%d").date())
        except ValueError:
            pass
        got = subs.get(k["id"], set())
        n, d, miss = 0, today_d - timedelta(days=1), []
        while d >= since:
            iso = d.isoformat()
            if iso in got:
                break
            if not holiday(iso):
                n += 1
                miss.append(iso)
            d -= timedelta(days=1)
        if n >= ATTENTION_DAYS:
            ack, a = None, acks.get(k["id"])
            if a and miss and miss[-1] <= a["day"] and sum(1 for x in miss if x > a["day"]) < ATTENTION_DAYS:
                ack = {"day": a["day"], "note": a["note"] or "", "by": a["by_name"] or "", "at": a["at"] or ""}
            if ack and not acked:
                continue
            out.setdefault(k["group_id"], []).append({"id": k["id"], "name": k["name"], "days": n, "ack": ack,
                                                      "last": last_any.get(k["id"]), "parents": parents.get(k["id"], [])})
    for v in out.values():
        v.sort(key=lambda x: (bool(x["ack"]), -x["days"], x["name"]))
    return out


def attention_text(title: str, items: list) -> str:
    lines = [f"⚠️ <b>E’tibor kerak — {esc(title)}</b>", "",
             f"Bu bolalar {ATTENTION_DAYS} kun va undan ko‘p ketma-ket vazifalarni yubormadi:"]
    for x in items:
        last = (f"oxirgi marta {_uz_day(datetime.strptime(x['last'], '%Y-%m-%d').date())}" if x["last"]
                else "hali birorta ham yubormagan")
        who = ", ".join(f'<a href="tg://user?id={p["id"]}">{esc(p["name"])}</a>' for p in x["parents"])
        lines.append(f"• <b>{esc(x['name'])}</b> — {x['days']} kun ({last})" + (f"\n   ota-ona: {who}" if who else ""))
    lines += ["", "Ota-onasi bilan gaplashib ko‘rish tavsiya etiladi. Ro‘yxat dam olish kunlarini hisobga olmaydi."]
    return signed("\n".join(lines))


async def send_attention(bot: Bot, today_d):
    """Har ish kuni ertalab: har bir sinf koordinatoriga shaxsan (ro'yxat bo'sh bo'lsa — hech narsa yuborilmaydi)."""
    day = today_d.isoformat()
    already = await db.jobs_done_set("attention", day)
    groups = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    coords = {r["group_id"]: r["user_id"] for r in await db.fetch("SELECT group_id, user_id FROM coordinators")}
    todo = [gid for gid in groups if gid in coords and gid not in already]
    lists = await attention_list(todo, today_d, acked=False)
    for gid in todo:
        items = lists.get(gid)
        if items and DIGEST_ON and fam_mod(coords[gid]):        # umumiy ertalabki xulosada (oila botidan) boradi
            items = None
        if items:
            try:
                kb = InlineKeyboardMarkup(inline_keyboard=[[app_button()]]) if BASE_URL else None
                await bot.send_message(coords[gid], attention_text(groups[gid], items), reply_markup=kb)
            except Exception as e:
                logging.info("E'tibor ro'yxati %s ga yetmadi: %s", coords[gid], e)
            await asyncio.sleep(0.05)
        await db.mark_job("attention", gid, day)


async def api_attention_get(request: web.Request):
    """Bosh koordinator (va faqat ko'radiganlar): butun maktab bo'yicha e'tibor kerak bo'lgan bolalar."""
    _require_director(request)
    groups = await db.all_groups()
    lists = await attention_list([g["chat_id"] for g in groups])
    out = [{"id": g["chat_id"], "title": g["title"], "items": lists[g["chat_id"]]}
           for g in sorted(groups, key=lambda g: title_key(g["title"])) if lists.get(g["chat_id"])]
    return web.json_response({"groups": out, "days": ATTENTION_DAYS, "total": sum(1 for g in out for x in g["items"] if not x["ack"]),
                              "acked": sum(1 for g in out for x in g["items"] if x["ack"]), "holiday": holiday(today())})


async def api_attention_ack(request: web.Request):
    """Koordinator (yoki bosh koordinator): "✅ E'tibor berdim" — nima qilinganini yozib qo'yadi. {"child_id", "note"} | {"child_id", "undo": true}"""
    body = await request.json()
    cid = _int(body.get("child_id"), "o‘quvchi")
    ch = await db.fetchrow("SELECT id, name, group_id FROM children WHERE id=?", cid)
    if not ch or not ch["group_id"]:
        raise ApiError("O‘quvchi topilmadi.", 404)
    gid = await _teacher_group(request, ch["group_id"])
    uid = request["user"].id
    if body.get("undo"):
        await db.execute("DELETE FROM attention_acks WHERE child_id=?", cid)
        await audit(request, "attn_unack", "child", cid, ch["name"], gid)
        return web.json_response({"ok": True})
    note = str(body.get("note") or "").strip()[:300]
    if not note:
        raise ApiError("Nima qilinganini qisqacha yozing (masalan: ota-onasi bilan gaplashdim).")
    if not any(x["id"] == cid for x in (await attention_list([gid])).get(gid, [])):
        raise ApiError("Bu o‘quvchi hozir «E’tibor kerak» ro‘yxatida emas.")
    yday = (now_local().date() - timedelta(days=1)).isoformat()
    cn = await db.fetchrow("SELECT name FROM coordinators WHERE user_id=? AND group_id=?", uid, gid)
    who = NAMES.get(uid) or (cn["name"] if cn and cn["name"] else None) or ("Bosh koordinator" if is_director(uid) else "Koordinator")
    await db.execute("INSERT INTO attention_acks(child_id, day, note, by_user, by_name, at) VALUES(?, ?, ?, ?, ?, ?) "
                     "ON CONFLICT(child_id) DO UPDATE SET day=excluded.day, note=excluded.note, by_user=excluded.by_user, "
                     "by_name=excluded.by_name, at=excluded.at", cid, yday, note, uid, who, now_local().strftime("%Y-%m-%d %H:%M"))
    await audit(request, "attn_ack", "child", cid, ch["name"], gid, {"note": note})
    return web.json_response({"ok": True})


# ---------------------------- Dam olish kunlari (API) ----------------------------
def _holiday_ranges(year_from=None) -> list:
    """Ketma-ket, bir xil nomli kunlar bitta oraliq: [{"from", "to", "title", "days"}]."""
    out = []
    for d in sorted(_holidays):
        if year_from and d < year_from:
            continue
        t = _holidays[d]
        prev = out[-1] if out else None
        nd = datetime.strptime(d, "%Y-%m-%d").date()
        if prev and prev["title"] == t and datetime.strptime(prev["to"], "%Y-%m-%d").date() + timedelta(days=1) == nd:
            prev["to"] = d; prev["days"] += 1
        else:
            out.append({"from": d, "to": d, "title": t, "days": 1})
    return out


async def api_holidays_get(request: web.Request):
    _require_director(request)
    since = school_year_start(now_local().date()).isoformat()
    return web.json_response({"items": _holiday_ranges(since), "today": today()})


async def api_holidays_set(request: web.Request):
    """Bosh koordinator: oraliq qo'shish ({from, to, title}) yoki o'chirish ({from, to, remove: true})."""
    _require_director(request)
    body = await request.json()
    try:
        a = datetime.strptime(str(body.get("from") or ""), "%Y-%m-%d").date()
        b = datetime.strptime(str(body.get("to") or body.get("from") or ""), "%Y-%m-%d").date()
    except ValueError:
        raise ApiError("Sanani to‘g‘ri tanlang.")
    if b < a:
        a, b = b, a
    if (b - a).days > 120:
        raise ApiError("Oraliq juda uzun (ko‘pi bilan 120 kun).")
    days = [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]
    if body.get("remove"):
        for d in days:
            await db.execute("DELETE FROM holidays WHERE day=?", d)
            _holidays.pop(d, None)
    else:
        title = " ".join(str(body.get("title") or "").split())[:40] or "Dam olish kuni"
        for d in days:
            await db.execute("INSERT INTO holidays(day, title) VALUES(?, ?) ON CONFLICT(day) DO UPDATE SET title=excluded.title",
                             d, title)
            _holidays[d] = title
    return web.json_response({"ok": True, "items": _holiday_ranges(school_year_start(now_local().date()).isoformat())})


async def api_class(request: web.Request):
    gid = await _teacher_group(request, request.query.get("group_id"))
    ym = parse_month(request.query.get("ym", "")) or (now_local().year, now_local().month)
    day = today()
    items = []
    for c in await db.group_children(gid):
        rep = await db.get_report(c["id"], day)
        items.append({"id": c["id"], "name": c["name"], "submitted": bool(rep["submitted_at"]),
                      "done": task_counts(tasks_scored(rep), gkind(gid))[0],
                      "total": task_counts(rep["tasks"], gkind(gid))[1] or n_active(gkind(gid)),
                      "pages": rep["pages"] or 0})
    items.sort(key=lambda x: (not x["submitted"], x["name"]))
    st_ = await group_streaks([x["id"] for x in items])
    nudged = await db.jobs_done_set("nudge", today()) if NUDGE_ON else set()
    for x in items:
        x["streak"] = st_.get(x["id"], 0)
        x["nudged"] = x["id"] in nudged
    pending = (await db.fetchrow("SELECT COUNT(*) AS n FROM link_requests WHERE group_id=? AND status='pending'", gid))["n"]
    unlinked = (await db.fetchrow("SELECT COUNT(*) AS n FROM children c WHERE c.group_id=? AND NOT EXISTS "
                                  "(SELECT 1 FROM child_parents cp WHERE cp.child_id = c.id)", gid))["n"]
    return web.json_response({
        "today": {"total": len(items), "submitted": sum(x["submitted"] for x in items), "list": items,
                  "holiday": holiday(day)},
        "month": await class_month(gid, *ym),
        "roster": {"pending": pending, "unlinked": unlinked},
        "attention": (await attention_list([gid])).get(gid, []),
        "birthdays": [{"id": k["id"], "name": k["name"], "age": k["age"], "when": k["when"]}
                      for k in await birthdays_in([gid], now_local().date(), 7)],
        "attention_days": ATTENTION_DAYS,
        "fb_unanswered": await feedback_unanswered("coord", [gid]),
        "spot": await spot_checks(gid), "suspicious": await suspicious(gid),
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
    locked = not is_director(request["user"].id) and w < cur - timedelta(days=7)
    return web.json_response({
        "week": w.isoformat(), "label": f"{_uz_day(w)} – {_uz_day(w + timedelta(days=6))}", "locked": locked,
        "is_current": w == cur, "prev": (w - timedelta(days=7)).isoformat(),
        "next": (w + timedelta(days=7)).isoformat() if w < cur else None,
        "items": weekly_items(gkind(gid)), "xulq_note": XULQ_NOTE, "children": kids})


async def api_grades_save(request: web.Request):
    body = await request.json()
    gid = await _teacher_group(request, body.get("group_id"))
    w = _parse_week(body.get("week"))
    if not is_director(request["user"].id) and w < week_start(now_local().date()) - timedelta(days=7):
        raise ApiError("Insho va xulq baholarini faqat shu va o‘tgan hafta uchun qo‘yish mumkin. Oldingi haftalarni bosh koordinator o‘zgartiradi.", 403)
    own = {c["id"] for c in await db.group_children(gid)}
    user = request["user"]
    who = uname(user)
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
        for item, title in weekly_items(gkind(gid)).items():
            v = g.get(item)
            if v in (None, ""):
                vals[item] = None
                continue
            v = _int(v, f"{title.lower()} bali")
            if not 0 <= v <= 100:
                raise ApiError(f"{title} bali 0 dan 100 gacha bo‘lishi kerak.")
            vals[item] = v
        prev = await db.fetchrow("SELECT * FROM weekly_grades WHERE child_id=? AND week=?", cid, w.isoformat())
        if (prev and all(prev[k] == vals.get(k) for k in vals)) or (not prev and all(v is None for v in vals.values())):
            continue                                    # o'zgarmagan — tarixga yozilmaydi
        if prev:
            nm = (await db.fetchrow("SELECT name FROM children WHERE id=?", cid) or {}).get("name", "")
            await audit(request, "grade_edit", "grade", f"{cid}:{w.isoformat()}", f"{nm} — {pretty_date(w.isoformat())} haftasi", gid,
                        {"child_id": cid, "week": w.isoformat(), "before": dict(prev)})
        if all(v is None for v in vals.values()):
            await db.execute("DELETE FROM weekly_grades WHERE child_id=? AND week=?", cid, w.isoformat())
            continue
        stamp = now_local().strftime("%Y-%m-%d %H:%M")
        first = {}                                       # birinchi marta qo'yilgan vaqt (reyting: «vaqtida» uchun)
        for it in ("insho", "xulq"):
            if vals.get(it) is None:
                first[it] = None
            elif prev and prev[it] is not None:
                first[it] = prev[f"{it}_at"] if f"{it}_at" in prev.keys() and prev[f"{it}_at"] else stamp
            else:
                first[it] = stamp
        await db.execute(
            "INSERT INTO weekly_grades(child_id, week, insho, xulq, updated_at, updated_by, insho_at, xulq_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(child_id, week) DO UPDATE SET insho=excluded.insho, xulq=excluded.xulq, "
            "updated_at=excluded.updated_at, updated_by=excluded.updated_by, insho_at=excluded.insho_at, xulq_at=excluded.xulq_at",
            cid, w.isoformat(), vals.get("insho"), vals.get("xulq"), when, who, first["insho"], first["xulq"])
        saved += 1
    return web.json_response({"ok": True, "saved": saved, "week": w.isoformat()})


# ---------------------------- Kun hikmati (hammaga ko'rinadi, faqat bosh koordinator o'zgartiradi) ----------------------------
HIKMAT_CAL = [   # (sana, mavzu, hikmat, muallif) — «Kun hikmati» taqvimi 2026–2027 (Yuksalish maktablari), 171 o'quv kuni
    ('2026-09-02', 'Ilm', 'Yagona yaxshilik — ilm, yagona yomonlik esa jaholatdir.', 'Suqrot'),
    ('2026-09-03', 'Maqsad', 'Kimning maqsadi bo‘lmasa, maqsadi borlarga xizmat qiladi.', '«Savdogarlar ustozi» kitobidan'),
    ('2026-09-04', 'Tarbiya', 'Insonni inson qilib yetishtiruvchi narsa tarbiyadir.', 'Demokrit'),
    ('2026-09-07', 'So‘z', 'To‘rt narsa kishining yaxshi ekaniga dalolat qiladi: tilining rostgo‘yligi; do‘stlarining xato-kamchiliklarini kechirishi; hurmatli kishilarga saxovat ko‘rsatishi; tanish va qo‘shnilarga ozor berishdan tiyilishi.', 'Hasan Basriy'),
    ('2026-09-08', 'Odob', 'Kim nimaga erishsa, faqat odob bilan erishadi. Kim nima bilan qulasa, faqat beodoblik bilan qulaydi.', ''),
    ('2026-09-09', 'Yaxshilik', 'Yaxshilik gar qilmasa, bori yomonlig‘ qilmasa,\nKim yomonlig‘ qilmasa, qilgancha bordir yaxshilik.', 'Alisher Navoiy'),
    ('2026-09-10', 'Ilm', 'Dunyoda eng buyuk boylik — ilm, eng katta meros — odob, eng yomon kambag‘allik — jaholatdir.', 'Abu Rayhon Beruniy'),
    ('2026-09-11', 'Kitob', 'Agar yolg‘iz esang, hamdam kitobdir. Bilim subhidagi nur ham kitobdur.', 'Abdurahmon Jomiy'),
    ('2026-09-14', 'Ilm', 'Inson o‘z ilmiga yarasha buyukdir.', 'Alisher Navoiy'),
    ('2026-09-15', 'Maqsad', 'Omad — omadsizlar qilishni istamagan ishni qilishingda.', '«Savdogarlar ustozi» kitobidan'),
    ('2026-09-16', 'Tarbiya', 'Inson faqat tarbiya orqali inson bo‘la oladi.', 'Immanuel Kant'),
    ('2026-09-17', 'So‘z', 'Vijdoningga teskari yurma va haqiqatga zid narsani gapirma. Shu maslahatga rioya qilsang, hayotingda o‘z oldingga qo‘ygan vazifalarni to‘la ado etasan.', 'Mark Avreliy'),
    ('2026-09-18', 'Odob', 'Go‘zal xulq bilan dunyo izzati ham nasib etadi, oxirat saodati ham.', 'Bahouddin Naqshband'),
    ('2026-09-21', 'Do‘stlik', 'Hayotimiz qisqadir — uni umidsizlik bilan battar qisqartirmagin!\nDo‘stlarimiz ozginadir — malomat qilish bilan ularni kamaytirmagin!\nDushmanlarimiz ko‘pdir — yomon xulq bilan ularni ko‘paytirmagin!', ''),
    ('2026-09-22', 'Tafakkur', 'Inson dunyoni qanchalik bilsa, o‘zligini ham shunchalik anglaydi.', 'Gyote'),
    ('2026-09-23', 'Ilm', 'Bilmaganin so‘rab o‘rgangan olim, orlanib so‘ramagan o‘ziga zolim.', 'Alisher Navoiy'),
    ('2026-09-24', 'Yaxshilik', 'Yaxshilikni bilmasang, bor-u, yaxshilarga qo‘shul.', 'Alisher Navoiy'),
    ('2026-09-25', 'Vaqt', 'Umr — insonga berilgan eng qimmat omonat. Uni nimalarga sarflayotganimiz esa eng katta savollarimizdan biridir.', ''),
    ('2026-09-28', 'Maqsad', 'Juda ko‘p insonlar maqsadsiz yashaydilar. Ular xuddi daryo sathidagi xas-cho‘pdek yashaydilar — rivojlanmaydilar, oqim ularni qayerga olib ketsa, ketaveradilar.', 'Seneka'),
    ('2026-09-29', 'Ilm', 'Oz-oz o‘rganib dono bo‘lur, qatra-qatra yig‘ilib daryo bo‘lur.', 'Alisher Navoiy'),
    ('2026-09-30', 'Tarbiya', 'Tarbiya — biz uchun yo hayot, yo mamot, yo najot, yo halokat masalasidir.', 'Abdulla Avloniy'),
    ('2026-10-02', 'So‘z', 'Haqiqat havoga o‘xshaydi: rangini ko‘rmaysiz, ovozini eshitmaysiz, hidini bilmaysiz... Ammo bir lahza havosiz qolsangiz, bo‘g‘ilib ketasiz.', 'Jaloliddin Rumiy'),
    ('2026-10-05', 'Vatan', 'Kuch — adolatdadir.', 'Amir Temur'),
    ('2026-10-06', 'Odob', 'Go‘zal xulqning haqiqati — yaxshilik qilish, ozor bermaslik hamda ochiq yuzlilikdir.', 'Hasan Basriy'),
    ('2026-10-07', 'Kitob', 'Kitob o‘qishni odat qilmagan oila — ma’naviy qashshoq oiladir.', 'P. A. Pavlenko'),
    ('2026-10-08', 'Ilm', 'Yigitlikda yig‘ ilmning maxzani, qarilik chog‘i xarj qil ani.', 'Alisher Navoiy'),
    ('2026-10-09', 'Maqsad', 'Kun kechirish kerak emas, yashash — buyuk maqsad yo‘lida yurish — kerak!', 'Mahmud Sa’diy'),
    ('2026-10-12', 'Yaxshilik', 'Odami ersang, demagil odami,\nOnikim yo‘q xalq g‘amidin g‘ami.', 'Alisher Navoiy'),
    ('2026-10-13', 'Ilm', 'Ilm o‘rganmoq, hunar topmoq uchun yoshlikni g‘animat bil.', 'Alisher Navoiy'),
    ('2026-10-14', 'Tarbiya', 'Tarbiya uch qismdan iborat: badan tarbiyasi, aqliy tarbiya va axloq tarbiyasi.', 'Abdurauf Fitrat'),
    ('2026-10-15', 'So‘z', 'Chin so‘z mo‘tabar, yaxshi so‘z muxtasar.', 'Alisher Navoiy'),
    ('2026-10-16', 'Odob', 'Insonning ziynati — yaxshi xulqdir.', 'Abdurahmon Jomiy'),
    ('2026-10-19', 'Ilm', 'Ilmni kim vositayi joh etar,\nO‘ziniyu xalqni gumroh etar.', 'Alisher Navoiy'),
    ('2026-10-20', 'Maqsad', 'G‘oya va maqsad sari intilgan inson uchun hech bir qiyinchilik yengilmas emas.', 'Mirzo Ulug‘bek'),
    ('2026-10-21', 'Tarbiya', 'Ta’lim so‘z va o‘rgatish orqali, tarbiya esa amaliy ish va tajriba orqali amalga oshadi.', 'Abu Nasr Forobiy'),
    ('2026-10-22', 'So‘z', 'So‘z — qilichdan ham o‘tkir: u ko‘ngilni ham obod qilishi, ham vayron qilishi mumkin.', 'Alisher Navoiy'),
    ('2026-10-23', 'Ilm', 'O‘qimay turib yetuk inson bo‘lishni istagan kishiga ajablanaman.', 'Abdulloh ibn Muborak'),
    ('2026-10-26', 'Yaxshilik', 'Navosiz ulusning navobaxshi bo‘l,\nNavoiy yomon bo‘lsa, sen yaxshi bo‘l.', 'Alisher Navoiy'),
    ('2026-10-27', 'Kitob', 'Kitobni e’zozlash kerak, tafakkurning bu qasriga ehtirom bilan kirmoq lozim.', 'A. Gertsen'),
    ('2026-10-28', 'Odob', 'Insonning qadri uning odobi va xulqida namoyon bo‘ladi.', 'Yusuf Xos Hojib'),
    ('2026-10-29', 'Maqsad', 'Qanchalik buyuk ishlarni qilmoqchi bo‘lsangiz, buyukligingiz shunchalik bo‘ladi.', 'Mahmud As’ad Jo‘shon'),
    ('2026-10-30', 'Ilm', 'Ilmsiz bir zum yashamoq — o‘likdek yashamoqdir.', 'Imom G‘azzoliy'),
    ('2026-11-02', 'Do‘stlik', 'Agar biz do‘stlarning kamchilik va ayblarini ko‘rganimizda, do‘stsiz qolar edik.', 'Bahouddin Naqshband'),
    ('2026-11-03', 'Tafakkur', 'Kamchilikni anglash mukammallikka yaqinlashtiradi.', 'Gyote'),
    ('2026-11-09', 'Tarbiya', 'Har bir kishi kasb-korni mukammal bilmog‘i, yaxshi tarbiya olmog‘i va yaxshi xulq-odobga ega bo‘lmog‘i kerak.', 'Abu Nasr Forobiy'),
    ('2026-11-10', 'So‘z', 'Ko‘pincha til bilan yetkazilgan jarohat qilich bilan yetkazilgan jarohatdan og‘irroqdir.', 'Abulqosim Zamaxshariy'),
    ('2026-11-11', 'Ilm', 'Ilmning avvali — sukut, so‘ng eshitish, so‘ng yod olish, so‘ng amal qilish, so‘ng uni tarqatish.', 'Imom G‘azzoliy'),
    ('2026-11-12', 'Yaxshilik', 'Dehqon kabi har kim ekkanini o‘radigan bu ekinzorda yaxshilik urug‘idan boshqa narsani ekmagan kishi baxtlidir.', 'Alisher Navoiy'),
    ('2026-11-13', 'Maqsad', 'Katta orzular kichik, lekin qat’iy qadamlardan boshlanadi.', ''),
    ('2026-11-16', 'Odob', 'Odamning qadri uning ilm-u odobi bilan belgilanadi, oltin va kumush bilan emas.', 'Kaykovus, «Qobusnoma»'),
    ('2026-11-17', 'Ilm', 'Ilmga barcha narsangni bermaguningcha, u senga hech narsasini bermaydi.', 'Imom G‘azzoliy'),
    ('2026-11-18', 'Vaqt', 'Eng fazilatli ish — vaqtni maqsadga muvofiq sarflashdir.', 'Abdulloh Ansoriy'),
    ('2026-11-19', 'Tarbiya', 'Inson yuksak kamolotga erishuv yo‘lida harakat qilganidek, aqliy bilimni oshirishga ham harakat qilsa, hech shubhasiz o‘zi orzu qilgan baxt-saodatga erishadi.', 'Abu Nasr Forobiy'),
    ('2026-11-20', 'So‘z', 'Til insonni yuksaltirishi ham, obro‘sini tushirishi ham mumkin.', 'Yusuf Xos Hojib, «Qutadg‘u bilig»'),
    ('2026-11-23', 'Kitob', 'Kitob — o‘tmish bilan kelajak o‘rtasidagi ko‘prik, tafakkur xazinasidir.', 'A. Gertsen'),
    ('2026-11-24', 'Ilm', 'Aytganiga amal qilmagan olim ignaga o‘xshaydi: igna hammani kiyintirib, o‘zi yalang‘och qoladi.', 'Imom G‘azzoliy'),
    ('2026-11-25', 'Maqsad', 'Hayotda muvaffaqiyatga erishish uchun uch narsa kerak: diqqat, intizom va harakat.', 'Jaloliddin Rumiy'),
    ('2026-11-26', 'Odob', 'Odob — aqlning tarjimonidir. Inson odobi qadar aqlli, aqli qadar sharafli, sharafi qadar qiymatlidir.', 'Shamsi Tabriziy'),
    ('2026-11-27', 'Yaxshilik', 'Har g‘aniyki, tirikligida ehsonidin ko‘ngullarni shod qilmag‘ay, o‘lganidin so‘ng ani kimsa duo bilan yod qilmag‘ay.', 'Alisher Navoiy'),
    ('2026-11-30', 'Ilm', 'Ilm hayo bilan kibr orasida yo‘q bo‘lib ketadi.', 'Imom G‘azzoliy'),
    ('2026-12-01', 'Tarbiya', 'Ta’lim — dunyoni o‘zgartirish uchun foydalanish mumkin bo‘lgan eng qudratli quroldir.', 'Nelson Mandela'),
    ('2026-12-02', 'So‘z', 'Nodonlardek yuzlab so‘zni qilmagil qator, dono ersang bir so‘z degil, lekin ma’nodor.', 'Sa’diy Sheroziy'),
    ('2026-12-03', 'Maqsad', 'Harakat — bu barcha muvaffaqiyatlar uchun asosiy kalitdir.', 'Pablo Pikasso'),
    ('2026-12-04', 'Ilm', 'Ilm hilmsiz kishiga yuqmas.', 'Oltin qoida'),
    ('2026-12-07', 'Vatan', 'Har mamlakatda adolat eshigini ochdim, zulm-u sitam yo‘lini to‘sdim.', 'Amir Temur'),
    ('2026-12-09', 'Odob', 'Insonning odob-axloqi bo‘lsa, u 1 ga teng. Boyligi bo‘lsa, 0 qo‘shiladi (10). Husni bo‘lsa, yana 0 (100). Nasabi bo‘lsa, yana 0 (1000). Ammo 1 yo‘qolsa — qolgan nollar hech narsaga arzimaydi.', 'Al-Xorazmiy'),
    ('2026-12-10', 'Ilm', 'Ilmning dastlabki manfaati — bir-biriga o‘rgatishdir.', 'Abdulloh ibn Muborak'),
    ('2026-12-11', 'Tarbiya', 'Yoshlarga berilgan ta’lim — kelajakka tikilgan eng ishonchli sarmoyadir.', 'Mahmudxo‘ja Behbudiy'),
    ('2026-12-14', 'So‘z', 'Odamning go‘zalligi uning nutqida, aqlining ko‘rki esa bilimidadir.', 'Sa’diy Sheroziy'),
    ('2026-12-15', 'Yaxshilik', 'Bu dunyoda abadiy qolmoq mumkin emas, biroq yaxshi nom qoldirmoq katta saodatdir.', 'Alisher Navoiy'),
    ('2026-12-16', 'Kitob', 'Kitob odamni bilag‘on, suhbat topqir qiladi, yozib olish odati esa uni aniqlikka o‘rgatadi.', 'Frensis Bekon'),
    ('2026-12-17', 'Maqsad', 'Intizom — kayfiyatingiz bo‘lmagan kunda ham maqsadingizga sodiq qolishdir. Orzu sizni yo‘lga boshlaydi, intizom esa manzilingizga yetkazadi.', 'AbduRofe Xayrulloyev'),
    ('2026-12-18', 'Do‘stlik', 'Chin do‘st uldirki, do‘stidan hech qachon ranjimaydi, agar ranjisa ham, uzrini qabul qiladi.', 'Amir Temur'),
    ('2026-12-21', 'Tafakkur', 'Kecha men aqlli edim va dunyoni o‘zgartirmoqchi edim; bugun esa dono bo‘lib, o‘zimni o‘zgartiryapman.', ''),
    ('2026-12-22', 'Ilm', 'Ilm unga amal qilgan kishiga chiroy bo‘ladi, amal qilmaganga naqadar zarar!', 'Bishr ibn Horis'),
    ('2026-12-23', 'Odob', 'Yo‘qligingda seni himoya qiladigan eng yaxshi himoyaching — axloqingdir.', 'Jaloliddin Rumiy'),
    ('2026-12-24', 'Ilm', 'Ilmsiz kishi — mevasi yo‘q daraxt kabidir.', 'Abu Lays Samarqandiy'),
    ('2026-12-25', 'Tarbiya', 'Bir bolaga ilm o‘rgatish — butun millatni yuksaltirish demakdir.', 'Ubaydulla ibn Mas’ud'),
    ('2027-01-04', 'So‘z', 'Oz so‘zla, ko‘p tingla, foydali ish qil.', 'Bahouddin Naqshband'),
    ('2027-01-05', 'Maqsad', 'Bugun ekkan odatingiz ertaga taqdiringizning bir qismiga aylanadi. Kitob o‘qish, va’daga vafo qilish va vaqtni qadrlash — kelajakka ekilgan urug‘lardir.', 'AbduRofe Xayrulloyev'),
    ('2027-01-06', 'Yaxshilik', 'Gar birovlarning mashaqqatiga beparvo erursen,\nSen hech qachon odamiy deb aytila olmaysan.', 'Sa’diy Sheroziy'),
    ('2027-01-07', 'Ilm', 'Ilmdan yaxshiroq xazina yo‘qdir, qo‘lingdan kelgancha terib ol uni.', 'Rudakiy'),
    ('2027-01-08', 'Ilm', 'Ilm — doimiy boylikdir, mol-dunyo esa yo‘qolishi mumkin.', 'Sa’diy Sheroziy'),
    ('2027-01-11', 'Kitob', 'Kitob — aqlni charxlovchi eng yaxshi qayroq toshdir.', 'Frensis Bekon'),
    ('2027-01-12', 'Tarbiya', 'Agar biz butun dunyoda tinchlik o‘rnatishni istasak, ishni bolalar tarbiyasidan boshlashimiz zarur. Dunyoni o‘zgartirish istagidagi inson avvalo o‘zini o‘zgartirmog‘i lozim.', 'Mahatma Gandi'),
    ('2027-01-13', 'Odob', 'Eng avvalo ezgu axloqqa ega bo‘lishga harakat qiling, zero, axloq qonunning asosidir.', 'Pifagor'),
    ('2027-01-14', 'So‘z', 'So‘zlaguvchi gar nodon erur, tinglaguvchi dono o‘lsin.', 'Amir Temur'),
    ('2027-01-15', 'Maqsad', 'Inson o‘z odatlarini o‘zgartirsa, hayotini ham o‘zgartira oladi.', 'Uilyam Jeyms'),
    ('2027-01-18', 'Vaqt', 'Hamma narsaga vaqt yetmaydi, lekin eng muhimlari uchun doim vaqt yetarli.', '«Samaradorlikning 21 yo‘li» kitobidan'),
    ('2027-01-19', 'Ilm', 'Dunyoda ilmdan boshqa najot yo‘q va bo‘lmagay.', 'Imom Buxoriy'),
    ('2027-01-20', 'Yaxshilik', 'Odamlarga yaxshilik qilish — insoniylikning eng go‘zal ko‘rinishidir.', 'Sa’diy Sheroziy'),
    ('2027-01-21', 'Maqsad', 'Qaysi narsaga ko‘p mehnat singsa, o‘sha narsa sevimli, hamma narsadan aziz bo‘ladi.', 'Yusuf Xos Hojib'),
    ('2027-01-22', 'Tarbiya', 'Oilada ota-onalar o‘z farzandlarini haqiqiy inson bo‘lib kamol topishiga alohida e’tibor berishlari lozim.', 'Mirzo Ulug‘bek'),
    ('2027-01-25', 'So‘z', 'Tortishuvda birinchi to‘xtaganni ko‘rsang, bilki, o‘sha ilmliroq.', 'Jaloliddin Rumiy'),
    ('2027-01-26', 'Ilm', 'Bilim olish yosh tanlamaydi, ilm — umrboqiy xazina.', 'Imom Buxoriy'),
    ('2027-01-27', 'Odob', 'Kamtarlik — inson ziynati, kibru havo esa uning aybidir.', 'Alisher Navoiy'),
    ('2027-01-28', 'Ilm', 'Beshikdan to qabrgacha ilm izlang.', 'Hadisi sharif'),
    ('2027-01-29', 'Do‘stlik', 'Aqlli dushman johil-u nodon do‘stdan yaxshiroq.', 'Amir Temur'),
    ('2027-02-01', 'Tafakkur', 'Xato qilish ayb emas, xatosini tan olishdan qochish — katta to‘siq. Aqlli inson xatosini yashirmaydi, undan saboq oladi.', 'AbduRofe Xayrulloyev'),
    ('2027-02-02', 'Maqsad', 'G‘oyalar arzon mahsulotlardir. G‘oyalardan ko‘ra ularni ro‘yobga chiqarish qimmatliroqdir.', 'Maykl Dell'),
    ('2027-02-03', 'Kitob', 'Kitoblar insoniyat fikri durdonalarini avlodlarga yetkazadi.', 'Oybek'),
    ('2027-02-04', 'Yaxshilik', 'Har kimki vafo qilsa, vafo topqusidur; har kimki jafo qilsa, jafo topqusidur.', 'Zahiriddin Muhammad Bobur'),
    ('2027-02-05', 'Tarbiya', 'Agar bir mamlakat aholisi axloqsizlik va johillik bilan oilaviy munosabatlarni zaiflashtirib yuborsa va intizomsizlikka yo‘l qo‘ysa, bu millatning saodati va hayoti shubha ostida qoladi.', 'Abdurauf Fitrat'),
    ('2027-02-08', 'So‘z', 'Yaxshi gap — yaxshilikka chaqirish, yomonlikdan qaytarish, afv-kechirim va shirin so‘zlardan iboratdir.', 'Hasan Basriy'),
    ('2027-02-09', 'Ilm', 'Zamonaning ilmini egallang, chunki siz o‘zgacha zamon uchun yaratilgansiz.', 'Hazrati Ali'),
    ('2027-02-10', 'Odob', 'Haqiqiy ilm — egasini kamtar qiladigan ilmdir.', 'Abu Bakr Siddiq'),
    ('2027-02-11', 'Vatan', 'Rahbar xalqning dardi va manfaatini o‘z manfaatidan ustun qo‘yishi lozim.', 'Amir Temur'),
    ('2027-02-12', 'Ilm', 'Bilim qaytarish va takrorlash mevasidir.', 'Abu Rayhon Beruniy'),
    ('2027-02-15', 'Maqsad', 'Ish meni charchatgan vaqtni eslolmayman. Lekin bekorchilik meni charchatadi.', 'Artur Konan Doyl'),
    ('2027-02-16', 'Tarbiya', 'Yaxshi o‘qituvchi o‘quvchiga yo‘l ko‘rsatadi, buyuk o‘qituvchi esa unga o‘z yo‘lini topishga ilhom beradi.', 'Konfutsiy'),
    ('2027-02-17', 'So‘z', 'Kim senga gap yetkazsa, bilginki, u sening gapingni ham boshqaga yetkazadi.', 'Hasan Basriy'),
    ('2027-02-18', 'Ilm', 'Bilimning qadri uni amalda qo‘llash bilan namoyon bo‘ladi.', 'Abu Rayhon Beruniy'),
    ('2027-02-19', 'Yaxshilik', 'Insonlarning dard-u tashvishlarini o‘ylab yashash odamiylikning eng oliy mezonidir.', 'Shavkat Mirziyoyev'),
    ('2027-02-22', 'Odob', 'Ming yil o‘qisam-u, mendan «Nimani bilding?» deb so‘rasalar, «Haddimni bildim», deyman.', 'Jaloliddin Rumiy'),
    ('2027-02-23', 'Maqsad', 'Yetti marta yiqilsang, sakkiz marta tur!', 'Mark Tven'),
    ('2027-02-24', 'Ilm', 'Harakat zaif bo‘lgan joyda kuchli bilim foydasizdir. Harakatsiz bilim — ipsiz kamon o‘qidir.', 'Abulqosim Zamaxshariy'),
    ('2027-02-25', 'Kitob', 'Kitobning mohiyati mangudir — bu mohiyat tafakkurni abadiylashtiradi.', 'Lev Tolstoy'),
    ('2027-02-26', 'Tarbiya', 'Haq yo‘linda kim sanga bir harf o‘qitmish ranj ila,\nAylamak bo‘lmas ado oning haqqin yuz ganj ila.', 'Alisher Navoiy'),
    ('2027-03-01', 'So‘z', 'Bir so‘z sening fikringni o‘zgartirishi mumkin, bir tuyg‘u hayotingni o‘zgartirishi mumkin, bir inson seni o‘zgartirishi mumkin.', 'Konfutsiy'),
    ('2027-03-02', 'Vaqt', 'Har bir insonga ikkita sovg‘a beriladi: miya va vaqt. Ularni qanday maqsadda ishlatish esa o‘z qo‘lingizda.', 'Robert Kiyosaki'),
    ('2027-03-03', 'Ilm', 'Hamma ezguliklar bilim tufaylidir. Bilim tufayli go‘yo ko‘kka yo‘l topiladi.', 'Yusuf Xos Hojib'),
    ('2027-03-04', 'Odob', 'Avval inson bo‘ling, keyin buyuk inson bo‘ling. Kasbingiz sizni tanitishi mumkin, ammo xulqingiz sizni qadrlatadi.', 'AbduRofe Xayrulloyev'),
    ('2027-03-05', 'Maqsad', 'Muvaffaqiyatsizlikka uchrash og‘ir, biroq undan ham og‘iri — muvaffaqiyatga erishish uchun sira harakat qilmaslikdir.', 'Teodor Ruzvelt'),
    ('2027-03-10', 'Yaxshilik', 'Hayotning yagona mazmuni insoniyatga xizmat qilishdir.', 'Lev Tolstoy'),
    ('2027-03-11', 'Ilm', 'Odamzod naslining ulug‘ligi bilimdan. U aql-idrok tufayli ne-ne tugunlarni yechishga qodir. Uquv-idrok va bilim egasi bo‘lgan har qanday odam sharaflidir.', 'Yusuf Xos Hojib'),
    ('2027-03-12', 'Tarbiya', 'Muallimning birinchi vazifasi — ilmni sevdirishdir. O‘rgatish esa undan keyingi ishdir.', 'Hasanxon Yahyo Abdulmajid'),
    ('2027-03-15', 'So‘z', 'Tilga ixtiyorsiz — elga e’tiborsiz.', 'Alisher Navoiy'),
    ('2027-03-16', 'Do‘stlik', 'Ulamolar suhbatida bo‘l, pok va sof niyatli kishilarga talpin.', 'Amir Temur'),
    ('2027-03-17', 'Tafakkur', 'Agar temir ishlatilmasa, zanglaydi. Agar suv harakatlanib turmasa, ayniydi. Agar kishi fikrlamasa, aqlda ham shunday holat yuz beradi.', 'Leonardo da Vinchi'),
    ('2027-03-18', 'Ilm', 'O‘quv qayda bo‘lsa, ulug‘lik bo‘lar; bilim qayda bo‘lsa, buyuklik bo‘lar.', 'Yusuf Xos Hojib'),
    ('2027-03-19', 'Maqsad', 'Shaxmatda piyoda yo‘lga chiqib, oxirida vazir bo‘ladi.', 'Jaloliddin Rumiy'),
    ('2027-03-29', 'Odob', 'Hayotdagi eng katta g‘alaba — ko‘p narsaga erishib, insoniyligingizni yo‘qotmaslikdir.', 'AbduRofe Xayrulloyev'),
    ('2027-03-30', 'Kitob', 'Kitob o‘qimagan odamning fikri tor, dunyoqarashi cheklangan bo‘ladi.', 'Abdulla Oripov'),
    ('2027-03-31', 'Yaxshilik', 'Haqiqiy kamolot insonning o‘zi bilan birga jamiyatga ham yaxshilik keltirishidadir.', ''),
    ('2027-04-01', 'Ilm', 'Bilim — insonni yuksaltiruvchi, jaholatdan qutqaruvchi kuchdir.', 'Yusuf Xos Hojib'),
    ('2027-04-02', 'Tarbiya', 'Ustozlarning duosi har qanday ochilmay turgan eshiklarni ochib yuboradi. Hazrat Navoiy «Xamsa» yozishdan oldin xotifdan shunday ovoz eshitadilar va ustozlari Abdurahmon Jomiyning duolarini olgani boradilar.', ''),
    ('2027-04-05', 'So‘z', 'Tilga e’tibor — elga e’tibor.', 'O‘zbek xalq maqoli'),
    ('2027-04-06', 'Maqsad', 'Muammolar aqlli insonlarni chora ko‘rishga, nodonlarni esa tushkunlikka tushishga undaydi.', 'Yuliy Sezar'),
    ('2027-04-07', 'Ilm', 'Ilm — o‘chmas chiroq, u insonni zulmatdan nurga olib chiqadi.', 'Sharq maqoli'),
    ('2027-04-08', 'Odob', 'Kuchli inson boshqalarni sindirib emas, ularni ko‘tarib yuksaladi. Birovni kamsitish sizni buyuk qilmaydi, birovga yordam berish sizni ulug‘laytiradi.', 'AbduRofe Xayrulloyev'),
    ('2027-04-09', 'Ilm', 'Ilm olmoq — igna bilan quduq qazishdek matonat talab qiladigan sharafli ishdir.', 'O‘zbek xalq maqoli'),
    ('2027-04-12', 'Tarbiya', 'Varrak (shogird) qanchalik baland parvoz qilmasin, kalavaning uchi uchirguvchining (ustozning) qo‘lida bo‘ladi.', ''),
    ('2027-04-13', 'So‘z', 'Til — millatning ko‘zgusi, ma’naviyatining jonidir.', 'Abdulla Qodiriy'),
    ('2027-04-14', 'Yaxshilik', 'Yaxshilik istovchi ko‘p, lek ado etguvchi kam,\nIshga kirishganlar bisyor, poyoniga yetguvchi kam.', ''),
    ('2027-04-15', 'Maqsad', 'Ishning ko‘zini bilgan kishi har qanday mushkulotni yenga oladi.', 'Amir Temur'),
    ('2027-04-16', 'Ilm', 'Bilagi zo‘r birni yiqar, bilimi zo‘r — mingni.', 'Amir Temur'),
    ('2027-04-19', 'Kitob', 'Har bir o‘qigan kitobingiz — ruhingizga qo‘shilgan yana bir qanotdir.', 'Muhammad Yusuf'),
    ('2027-04-20', 'Odob', 'Inson uchun eng katta jasorat — bu o‘zini yenga olishidir.', 'Erazm Rotterdamlik'),
    ('2027-04-21', 'Vatan', 'Vatan tuprog‘ini sevmoq, uni e’zozlamoq — eng buyuk burchdir.', 'Erkin Vohidov'),
    ('2027-04-22', 'Tarbiya', 'Ey yigit, qariganda asl haqiqat gavharini topishni istasang, yoshlikda ulug‘lar — ota-ona, ustozlar — izi tuprog‘ini ko‘zingga to‘tiyo qil.', 'Alisher Navoiy'),
    ('2027-04-23', 'So‘z', 'Ona tilini sevgan kishi o‘z xalqining yuragini sevgan bo‘ladi.', 'G‘afur G‘ulom'),
    ('2027-04-26', 'Ilm', 'Yozning harorati halaqit bersa,\nKuzning xazoni-yu, qishda qahraton.\nBahor go‘zalligi rom etaversa,\nAytgin-chi, ilmni o‘qiysan qachon?!', 'Ahmad ibn Foris'),
    ('2027-04-27', 'Maqsad', 'Har bir ishni maslahat va tadbir bilan amalga oshirish lozim.', 'Amir Temur'),
    ('2027-04-28', 'Vaqt', 'Agar keraksiz narsani sotib olsangiz, tez orada kerakli narsani sotasiz.', 'Uorren Baffet'),
    ('2027-04-29', 'Yaxshilik', 'Tafakkur — yaxshilik va yomonlikni ko‘rsatuvchi oynadir.', 'Hasan Basriy'),
    ('2027-04-30', 'Ilm', 'Tafakkursiz o‘rganish — behuda mehnat; o‘rganmasdan tafakkur qilish xatarlidir.', 'Konfutsiy'),
    ('2027-05-03', 'Do‘stlik', 'Donoga yondoshgil, qoch nodondan san, hatto u xavflidir dono dushmandan.', 'Jaloliddin Rumiy'),
    ('2027-05-04', 'Tafakkur', 'Qancha no‘noq munajjim toparman deb osmondagi yulduzni,\nG‘aflat bosib, ko‘rmay qolur oyoq ostidagi quduqni.', 'Ziyo Posho'),
    ('2027-05-05', 'Odob', 'Dono odam hamma narsani o‘zidan talab qiladi, nodon esa boshqalardan.', 'Lev Tolstoy'),
    ('2027-05-06', 'Tarbiya', 'Uch toifa insonni aslo unutma: seni tarbiyalagan ota-onangni, senga ta’lim bergan ustozingni va boshingga og‘ir ish tushgan vaqtda senga yaxshilik qilgan insonni.', 'Muhammad Xayr Ramazon Yusuf'),
    ('2027-05-07', 'So‘z', 'Tilimizning sofligini saqlash — milliy o‘zligimizni saqlash demakdir.', 'Cho‘lpon'),
    ('2027-05-11', 'Maqsad', 'Masalani tushunish — uni yechish sari qo‘yilgan birinchi qadamdir.', 'Muhammad al-Xorazmiy'),
    ('2027-05-12', 'Ilm', 'O‘rganish hech qachon aqlni charchatmaydi.', 'Leonardo da Vinchi'),
    ('2027-05-13', 'Kitob', 'Kitobsiz uy — ruhsiz tanaga o‘xshaydi.', 'Tsitseron'),
    ('2027-05-14', 'Ilm', 'Inson o‘zining butun umri davomida o‘qib-o‘rganishi va kamolotga intilishi shart.', 'Abdulla Qahhor'),
    ('2027-05-18', 'Yaxshilik', 'Dunyo har qanday insonning ehtiyojlarini qondirish uchun yetarlicha katta, lekin insonning ochko‘zligini qondirish uchun juda kichik.', 'Mahatma Gandi'),
    ('2027-05-19', 'Odob', 'Kishilardan qanday muomala kutsang, ularga xuddi shunday muomala qilgin.', 'Imom G‘azzoliy'),
    ('2027-05-20', 'Tarbiya', 'Ota-onangizning ko‘nglini ko‘tarish uchun katta boylik emas, go‘zal xulq kerak. Ularning siz bilan faxrlanishiga sabab bo‘ling — bu eng qimmat yutuqlardan biridir.', 'AbduRofe Xayrulloyev'),
    ('2027-05-21', 'So‘z', 'O‘z tilini bilmagan odam o‘z otasining ismini unutgan yetim bolaga o‘xshaydi.', 'Abdurauf Fitrat'),
    ('2027-05-24', 'Maqsad', 'O‘zingiz yoqtirgan narsaga ega bo‘lish uchun, avvalo, yoqtirmagan narsangizga sabr qilishingiz kerak.', 'Imom G‘azzoliy'),
    ('2027-05-25', 'Ilm', 'Ilm — aqlni, tarbiya — qalbni, mehnat — kelajakni yuksaltiradi.', ''),
]
_hik_over: dict = {}        # "YYYY-MM-DD" -> {"text","author","topic"} yoki {"deleted": True}; settings 'hikmat'
_hik_loaded = [False]


async def _hik_load():
    if _hik_loaded[0]:
        return
    row = await db.fetchrow("SELECT value FROM settings WHERE key='hikmat'")
    _hik_over.clear()
    if row:
        try:
            _hik_over.update(json.loads(row["value"]))
        except Exception:
            logging.exception("Kun hikmati tahrirlarini o'qib bo'lmadi")
    _hik_loaded[0] = True


async def _hik_save():
    await db.execute("INSERT INTO settings(key, value) VALUES('hikmat', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                     json.dumps(_hik_over, ensure_ascii=False))


def _hik_all() -> dict:
    """Taqvim + bosh koordinator tahrirlari: sana -> yozuv."""
    out = {d: {"topic": t, "text": x, "author": a, "edited": False} for d, t, x, a in HIKMAT_CAL}
    for d, o in _hik_over.items():
        if o.get("deleted"):
            out.pop(d, None)
        else:
            out[d] = {"topic": o.get("topic") or "", "text": o.get("text") or "", "author": o.get("author") or "", "edited": True}
    return out


def hikmat_for(day: str, allow_future=False) -> dict:
    """Shu kunning hikmati; dars bo'lmagan kunda (dam olish, ta'til) — oxirgi dars kuniniki."""
    if not allow_future and day > today():
        day = today()
    allm = _hik_all()
    if not allm:
        return None
    days = sorted(allm)
    pick = day if day in allm else (max((d for d in days if d <= day), default=None) or days[0])
    i = days.index(pick)
    lim = None if allow_future else today()
    nxt = next((d for d in days[i + 1:] if lim is None or d <= lim), None)
    return {"date": pick, "asked": day, **allm[pick], "n": i + 1, "total": len(days), "exact": pick == day,
            "prev": days[i - 1] if i else None, "next": nxt, "base": next(({"topic": t, "text": x, "author": a} for d, t, x, a in HIKMAT_CAL if d == pick), None)}


async def api_hikmat_get(request: web.Request):
    await _hik_load()
    uid = request["user"].id
    d = request.query.get("d") or today()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
        raise ApiError("Sana noto‘g‘ri.")
    h = hikmat_for(d, allow_future=is_director(uid))
    if h is None:
        return web.json_response({"none": True, "can_edit": is_director(uid)})
    if not is_director(uid):
        h.pop("base", None)
    return web.json_response({**h, "can_edit": is_director(uid)})


async def api_hikmat_save(request: web.Request):
    """{day, text, author, topic} — saqlash; {day, reset:true} — taqvimdagi asl holiga; {day, delete:true} — shu kunga hikmat yo'q."""
    _require_director(request)
    await _hik_load()
    body = await request.json()
    day = str(body.get("day") or "")
    try:
        datetime.strptime(day, "%Y-%m-%d")
    except ValueError:
        raise ApiError("Sanani tanlang.")
    await audit(request, "hikmat_edit", "hikmat", day, f"{pretty_date(day)} hikmati", None, {"day": day, "before": _hik_over.get(day)})
    if body.get("reset"):
        _hik_over.pop(day, None)
    elif body.get("delete"):
        _hik_over[day] = {"deleted": True}
    else:
        text = "\n".join(" ".join(ln.split()) for ln in str(body.get("text") or "").strip().splitlines() if ln.strip())[:600]
        if len(text) < 5:
            raise ApiError("Hikmat matnini yozing.")
        _hik_over[day] = {"text": text, "author": " ".join(str(body.get("author") or "").split())[:80],
                          "topic": " ".join(str(body.get("topic") or "").split())[:30]}
    await _hik_save()
    return web.json_response({"ok": True, **(hikmat_for(day, allow_future=True) or {})})


# --- Maktab sozlamalari: vazifalar ro'yxati (faqat direktor) ---
def _require_director(request):
    uid = request["user"].id
    if is_director(uid):
        return
    if is_viewer(uid):
        if _is_read(request):
            return
        raise ApiError("Sizda faqat ko‘rish huquqi bor — o‘zgartira olmaysiz.", 403)
    raise ApiError("Bu bo‘lim faqat bosh koordinator uchun. Bosh koordinator Render sozlamalarida DIRECTOR_IDS orqali belgilanadi.", 403)


async def api_tasks_get(request: web.Request):
    _require_director(request)
    return web.json_response({"tasks": [{"title": t, "active": a, "zero": z, "special": "wake" if i == WAKE_TASK_INDEX else
                                         ("book" if i == BOOK_TASK_INDEX else None)}
                                        for i, (t, a, z) in enumerate(zip(TASKS, TASK_ACTIVE, TASK_ZERO))], "max": MAX_TASKS})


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
        clean.append({"title": title, "active": bool((x or {}).get("active", True)),
                      "zero": bool((x or {}).get("zero", _zero_default(title)))})
    if not any(x["active"] for x in clean):
        raise ApiError("Kamida bitta vazifa faol bo‘lishi kerak.")
    await db.execute("INSERT INTO settings(key, value) VALUES('tasks', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                     json.dumps(clean, ensure_ascii=False))
    apply_task_settings(clean)
    return web.json_response({"ok": True, "tasks": clean})


# ---------------------------- Kitoblar javoni ----------------------------
# ---------------------------- Kitob javoni (2-botdagidek): o'qimoqchi / o'qiyapti / o'qigan ----------------------------
BOOK_ST = {"want": "o‘qimoqchi", "reading": "o‘qiyapti", "done": "o‘qigan"}
BK_READING = "(status IS NULL OR status != 'want')"      # eski yozuvlarda status yo'q — o'qiyapti/o'qigan


def _bk_pages(v, what="Kitob betlari"):
    if v in (None, ""):
        return None
    try:
        n = int(str(v).strip())
    except ValueError:
        raise ApiError(f"{what}: raqam yozing.")
    if not 1 <= n <= 5000:
        raise ApiError(f"{what}: 1 dan 5000 gacha.")
    return n


def _bk_due(v):
    if v in (None, ""):
        return None
    try:
        d = datetime.strptime(str(v)[:10], "%Y-%m-%d").date()
    except ValueError:
        raise ApiError("Tugatish sanasi noto‘g‘ri.")
    t = now_local().date()
    if d < t:
        raise ApiError("Tugatish sanasi o‘tib ketgan kun bo‘lmasin.")
    if (d - t).days > 730:
        raise ApiError("Tugatish sanasi 2 yildan uzoq bo‘lmasin.")
    return d.isoformat()


def bk_status(b) -> str:
    return "done" if b.get("finished") else ("want" if b.get("status") == "want" else "reading")


async def child_pace(child_id: int) -> float:
    """So'nggi 14 kunda kuniga o'rtacha o'qilgan bet (kunlik natijadagi «bet» bo'yicha)."""
    t = now_local().date()
    r = await db.fetchrow("SELECT COALESCE(SUM(pages), 0) AS s FROM reports WHERE child_id=? AND day > ? AND day <= ? AND submitted_at IS NOT NULL",
                          child_id, (t - timedelta(days=14)).isoformat(), t.isoformat())
    return round((r["s"] or 0) / 14, 1)


def _all_forecast(reading: list, pace: float):
    """O'qilayotgan barcha kitoblar bo'yicha umumiy bashorat: jami qolgan bet, shu sur'atda hammasi qachon tugaydi."""
    L = [x for x in reading if x.get("pages")]
    if not L:
        return None
    left = sum(x.get("left") or 0 for x in L)
    t = now_local().date()
    dues = [x["due"] for x in L if x.get("due")]
    out = {"books": len(L), "left": left, "pace": pace, "last_due": max(dues) if dues else None, "no_pages": len(reading) - len(L)}
    if pace and left:
        out["eta"] = (t + timedelta(days=math.ceil(left / pace))).isoformat()
        out["days"] = math.ceil(left / pace)
        if dues:
            out["on_track"] = out["eta"] <= max(dues)
    if dues and left:
        dl = (datetime.strptime(max(dues), "%Y-%m-%d").date() - t).days + 1
        if dl > 0:
            out["need_per_day"] = math.ceil(left / dl)
    late = [x["title"] for x in L if x.get("on_track") is False]
    out["late"] = late
    return out


def book_out(b: dict, pace: float = 0) -> dict:
    """Javondagi kitob: progress, muddat, kuniga kerakli bet, shu sur'atda tugash sanasi."""
    t = now_local().date()
    st = bk_status(b)
    pages, cur = b.get("pages"), b.get("current") or 0
    x = {"id": b["id"], "title": b["title"], "author": b.get("author") or "", "status": st, "status_name": BOOK_ST[st],
         "started": b.get("started"), "finished": b.get("finished"), "pages": pages, "current": cur if st != "done" else (pages or cur),
         "due": b.get("due"), "rating": b.get("rating"), "note": b.get("note") or "", "verified": bool(b.get("verified_at")),
         "need_summary": st == "reading" and bool(pages) and cur >= (pages or 0)}
    if pages:
        x["pct"] = 100 if st == "done" else min(100, round(cur * 100 / pages))
        x["left"] = max(0, pages - cur) if st != "done" else 0
    if st == "reading":
        if b.get("due"):
            due = datetime.strptime(b["due"], "%Y-%m-%d").date()
            x["days_left"] = (due - t).days
            x["overdue"] = due < t
            if pages and x["days_left"] >= 0:
                x["need_per_day"] = math.ceil(x["left"] / max(1, x["days_left"] + 1)) if x["left"] else 0
        if pages and pace and x.get("left"):
            x["eta"] = (t + timedelta(days=math.ceil(x["left"] / pace))).isoformat()
            if b.get("due"):
                x["on_track"] = x["eta"] <= b["due"]
    return x


async def _book_owned(request, book_id) -> dict:
    row = await db.fetchrow(
        "SELECT b.* FROM books b JOIN child_parents cp ON cp.child_id = b.child_id WHERE b.id=? AND cp.user_id=?",
        _int(book_id), request["user"].id)
    if not row:
        raise ApiError("Kitob topilmadi.", 404)
    return row


async def api_books_get(request: web.Request):
    child = await _own_child(request, request.query.get("child_id"))
    rows = await db.fetch("SELECT * FROM books WHERE child_id=? ORDER BY id DESC", child["id"])
    sy = school_year_start(now_local().date()).isoformat()
    pace = await child_pace(child["id"])
    out = [book_out(r, pace) for r in rows]
    summ, qs = await _book_notes([r["id"] for r in rows])
    tst = {x["id"]: x for x in await _book_state(child["id"], today())}
    for x in out:
        x["summary"], x["quotes"] = summ.get(x["id"], ""), qs.get(x["id"], [])
        if x["id"] in tst:                                   # bugungi holat: kun boshidagi bet, bugun yetgan bet, qulf
            t_ = tst[x["id"]]
            x["base"], x["reached"], x["read"], x["locked"] = t_["base"], t_["reached"], t_["read"], t_["locked"]
    done = sorted([x for x in out if x["status"] == "done"], key=lambda x: x["finished"] or "", reverse=True)
    return web.json_response({
        "reading": [x for x in out if x["status"] == "reading"],
        "want": [x for x in out if x["status"] == "want"],
        "finished": done,
        "finished_year": sum(1 for x in done if (x["finished"] or "") >= sy),
        "pages_year": sum(x["pages"] or 0 for x in done if (x["finished"] or "") >= sy),
        "pace": pace, "statuses": BOOK_ST, "forecast_all": _all_forecast([x for x in out if x["status"] == "reading"], pace),
    })


async def api_books_add(request: web.Request):
    body = await request.json()
    child = await _own_child(request, body.get("child_id"))
    title = " ".join(str(body.get("title", "")).split())[:120]
    author = " ".join(str(body.get("author", "")).split())[:80]
    if len(title) < 2:
        raise ApiError("Kitob nomini yozing.")
    title, author = await canon_book(title, author)
    for b in await db.fetch("SELECT title, status FROM books WHERE child_id=? AND finished IS NULL", child["id"]):
        if _bk_key(b["title"]) == _bk_key(title):
            raise ApiError(f"«{b['title']}» allaqachon {'o‘qimoqchi' if b['status'] == 'want' else 'o‘qilmoqda'} ro‘yxatida bor.", 409)
    if not body.get("force"):
        d_ = await _child_dupes(child["id"], title, author)
        if d_:
            x = d_[0]
            raise ApiError(f"Shunga o‘xshash kitob bor: «{x['title']}» — {({'finished': 'o‘qigan', 'want': 'o‘qimoqchi'}).get(x['status'], 'o‘qilmoqda')}.", 409, {"dupes": d_})
    st = body.get("status") if body.get("status") in BOOK_ST else "reading"
    pages, cur, due = _bk_pages(body.get("pages")), _bk_pages(body.get("current"), "Joriy bet"), _bk_due(body.get("due"))
    if pages and cur and cur > pages:
        raise ApiError("Joriy bet kitob betlaridan oshmasin.")
    if st == "reading":
        n = await db.fetchrow(f"SELECT COUNT(*) AS n FROM books WHERE child_id=? AND finished IS NULL AND {BK_READING}", child["id"])
        if n and n["n"] >= 5:
            raise ApiError("Bir vaqtda ko‘pi bilan 5 ta kitob o‘qilyapti deb belgilash mumkin. Avval birini tugating yoki «O‘qimoqchi»ga qo‘shing.")
    elif st == "want":
        n = await db.fetchrow("SELECT COUNT(*) AS n FROM books WHERE child_id=? AND status='want'", child["id"])
        if n and n["n"] >= 50:
            raise ApiError("«O‘qimoqchi» ro‘yxatida ko‘pi bilan 50 ta kitob.")
    summary = str(body.get("summary") or "").strip()[:1500]
    if st == "done" and not summary_ok(summary):          # avval o'qigan kitob ham — xulosa bilan
        raise ApiError(NEED_SUMMARY, 400, {"need_summary": True})
    fin = today() if st == "done" else None
    row = await db.insert_returning(
        "INSERT INTO books(child_id, title, author, started, finished, status, pages, current, due) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "RETURNING id, title, author, started, finished",
        child["id"], title, author or None, today(), fin, st, pages, pages if st == "done" else cur, due if st != "done" else None)
    if summary and summary_ok(summary):
        await db.execute("INSERT INTO book_summary(book_id, text, updated_at) VALUES(?, ?, ?)", row["id"], summary, now_local().strftime("%Y-%m-%d %H:%M"))
    return web.json_response(row)


# ---------------------------- Kitob nomi/muallifi yozilayotganda tavsiya ----------------------------
# Manba: Ustoz va maktab tavsiyasi ro'yxatlari + maktabda o'qilayotgan kitoblar. Kirill/lotin, qo'shtirnoq,
# tutuq belgisi va katta-kichik harf farqi hisobga olinmaydi; 4+ harfda kichik imlo xatosiga ham chidamli.
_BK_CYR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяўқғҳ",
                   ["a", "b", "v", "g", "d", "e", "yo", "j", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t", "u", "f", "x", "ts", "ch", "sh",
                    "sh", "", "i", "", "e", "yu", "ya", "o", "q", "g", "h"]))
_BK_CYR.update({"ö": "o", "ğ": "g", "ş": "sh", "ç": "ch"})        # yangi alifbo (2027): Ö, Ğ, Ş, Ç — hozirgi O‘, G‘, Sh, Ch bilan bir xil tanilsin


def _bk_key(t) -> str:
    t = "".join(_BK_CYR.get(ch, ch) for ch in str(t or "").lower())
    t = re.sub(r"[‘’ʻʼ`´'\"«»“”]", "", t)
    t = re.sub(r"[^\w\s]", " ", t)
    return " ".join(t.split())


def _bk_match(q: str, k: str) -> int:
    """0 — mos emas; 3 — boshidan; 2 — so'z boshidan; 1 — ichida yoki kichik imlo xatosi bilan."""
    if not q or not k:
        return 0
    if k.startswith(q):
        return 3
    if f" {q}" in f" {k}":
        return 2
    if len(q) >= 3 and q in k:
        return 1
    if len(q) >= 4:
        from difflib import SequenceMatcher
        if any(SequenceMatcher(None, q, w[:len(q) + 1]).ratio() >= 0.8 for w in [k] + k.split()):
            return 1
    return 0


# --- Bir xil kitobmi (2-botdagi algoritm): imlo xatosiga chidamli; jild/qism raqami farq qilsa — boshqa kitob;
#     mualliflar aniq boshqa bo'lsa — boshqa kitob. Natija xotirada saqlanadi.
@functools.lru_cache(maxsize=50000)
def _bk_key_c(t: str) -> str:
    return _bk_key(t)


_BK_DISTINCT: set = set()      # bosh koordinator «Bular har xil kitoblar» degan nom juftliklari: {frozenset({kalit1, kalit2})}


async def load_bk_distinct():
    r = await db.fetchrow("SELECT value FROM settings WHERE key='book_distinct'")
    try:
        groups = json.loads(r["value"]) if r else []
    except ValueError:
        groups = []
    _BK_DISTINCT.clear()
    for g in groups:
        ks = sorted({_bk_key(t) for t in g.get("titles", []) if _bk_key(t)})
        for i in range(len(ks)):
            for j in range(i + 1, len(ks)):
                _BK_DISTINCT.add(frozenset((ks[i], ks[j])))
    _bk_sim.cache_clear()
    _CAT_CACHE.clear()
    return groups


@functools.lru_cache(maxsize=100000)
def _bk_sim(a: str, b: str, aa: str = "", ab: str = "") -> float:
    from difflib import SequenceMatcher
    ka, kb = _bk_key_c(a or ""), _bk_key_c(b or "")
    if not ka or not kb or set(re.findall(r"\d+", ka)) != set(re.findall(r"\d+", kb)):
        return 0.0
    if ka != kb and frozenset((ka, kb)) in _BK_DISTINCT:
        return 0.0
    if ka == kb:
        r = 1.0
    else:
        sub = min(len(ka), len(kb)) >= 6 and (ka in kb or kb in ka)
        if 2 * min(len(ka), len(kb)) < 0.86 * (len(ka) + len(kb)) and not sub:
            return 0.0
        r = SequenceMatcher(None, ka, kb).ratio()
        if sub:
            r = max(r, 0.9)
    if aa and ab:
        xa, xb = _bk_key_c(aa), _bk_key_c(ab)
        if xa and xb and SequenceMatcher(None, xa, xb).ratio() < 0.5 and not (xa in xb or xb in xa):
            r = min(r, 0.6)
    return r


BK_SAME = 0.86


async def _child_dupes(child_id, title, author="") -> list:
    out = []
    for b in await db.fetch("SELECT title, author, finished, status FROM books WHERE child_id=?", child_id):
        sc = _bk_sim(title, b["title"], author or "", b["author"] or "")
        if sc >= BK_SAME:
            out.append({"title": b["title"], "author": b["author"] or "", "status": "finished" if b["finished"] else ("want" if b["status"] == "want" else "reading"), "score": round(sc, 2)})
    return sorted(out, key=lambda x: -x["score"])


async def _rec_dupes(title, author="", lst=None, exclude=None) -> list:
    out = []
    for r in await db.fetch("SELECT id, list, title, author FROM rec_books"):
        if exclude and r["id"] == exclude or lst and r["list"] != lst:
            continue
        sc = _bk_sim(title, r["title"], author or "", r["author"] or "")
        if sc >= BK_SAME:
            out.append({"id": r["id"], "list": r["list"], "list_name": REC_LISTS.get(r["list"], ""), "title": r["title"], "author": r["author"] or "", "score": round(sc, 2)})
    return sorted(out, key=lambda x: -x["score"])


# ---------------------------- Kitob nomlari katalogi: imlo xatolarini birlashtirish ----------------------------
# Ota-onalar bir kitobni turlicha yozadi («Otkan kunlar», «O‘tkan kunlar», «Утган кунлар»), muallifni ham
# («A.Qodiriy», «Abdulla Qodiri»). Yechim uch qatlamli:
#  1) ko'rsatishda — o'xshash yozuvlar bitta kitobga yig'iladi (_bk_sim), nom va muallif to'g'ri shaklda chiqadi
#     (tavsiya ro'yxatidagi shakl ustun, bo'lmasa eng ko'p yozilgani);
#  2) bosh koordinator «Kitob nomlarini tartiblash» sahifasida bir bosishda bazadagi yozuvlarni to'g'rilaydi;
#  3) to'g'rilangan shakl eslab qolinadi (book_alias): keyin shu xato bilan yozilsa — o'zi to'g'rilanadi.
_ALIAS: dict = None          # ("t", key) -> (title, author) ; ("a", key) -> author


async def _alias_map() -> dict:
    global _ALIAS
    if _ALIAS is None:
        m = {}
        for r in await db.fetch("SELECT kind, key, title, author FROM book_alias"):
            m[(r["kind"], r["key"])] = (r["title"], r["author"]) if r["kind"] == "t" else r["author"]
        _ALIAS = m
    return _ALIAS


_CUR_ALPHA = (("Ö", "O‘"), ("ö", "o‘"), ("Ğ", "G‘"), ("ğ", "g‘"), ("Ş", "Sh"), ("ş", "sh"), ("Ç", "Ch"), ("ç", "ch"))


def cur_alpha(t):
    """Yangi alifboda (Ö, Ğ, Ş, Ç) yozilgan kitob nomi/muallif — bazada hozirgi alifboda saqlanadi (ilovada istalgan alifboda ko'rinadi)."""
    t = str(t or "")
    for a, b in _CUR_ALPHA:
        t = t.replace(a, b)
    return t


async def canon_book(title: str, author: str):
    """Saqlashdan oldin: eslab qolingan xato shakl bo'lsa — to'g'risiga almashtiriladi."""
    title, author = cur_alpha(title), cur_alpha(author) if author else author
    m = await _alias_map()
    t_ = m.get(("t", _bk_key(title)))
    if t_:
        title = t_[0] or title
        if t_[1] and (not author or _au_same(author, t_[1])):
            author = t_[1]
    if author:
        author = m.get(("a", _bk_key(author))) or author
    return title, author


def _au_initials_ok(a: list, b: list) -> bool:
    """Ism qismlari: «A.» va «Abdulla» mos keladi."""
    for x, y in zip(a, b):
        if x == y or (len(x) == 1 and y.startswith(x)) or (len(y) == 1 and x.startswith(y)):
            continue
        from difflib import SequenceMatcher
        if len(x) > 2 and len(y) > 2 and SequenceMatcher(None, x, y).ratio() >= 0.8:
            continue
        return False
    return True


@functools.lru_cache(maxsize=50000)
def _au_same(a: str, b: str) -> bool:
    """Bir muallifmi: imlo xatosi, kirill/lotin, bosh harf bilan qisqartirish («A. Qodiriy»)."""
    from difflib import SequenceMatcher
    ka, kb = _bk_key_c(a or ""), _bk_key_c(b or "")
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    ta, tb = ka.split(), kb.split()
    sa, sb = ta[-1], tb[-1]                      # familiya — oxirgi so'z
    if len(ta) > 1 and len(tb) > 1 and SequenceMatcher(None, ta[0], tb[0]).ratio() >= 0.85 and sa != sb and SequenceMatcher(None, sa, sb).ratio() < 0.75:
        sa, sb = ta[0], tb[0]                    # «Qodiriy Abdulla» tartibi
    if SequenceMatcher(None, sa, sb).ratio() < 0.8:
        return SequenceMatcher(None, ka, kb).ratio() >= 0.9
    return _au_initials_ok(ta[:-1], tb[:-1]) or _au_initials_ok(ta[1:], tb[1:]) or len(ta) == 1 or len(tb) == 1


def _pretty_title(t: str) -> str:
    t = " ".join(str(t or "").split())
    return t[:1].upper() + t[1:] if t and t == t.lower() else t


def _has_initials(a: str) -> bool:
    return any(len(w) == 1 for w in _bk_key(a).split())


_CAT_CACHE: dict = {}


async def book_catalog(fresh: bool = False) -> dict:
    """Kitoblar katalogi: {"authors": [klaster], "books": [klaster], "of": {(title, author): (c_title, c_author)}}.
    Klaster: {"title", "author", "rec", "n", "variants": [{"title", "author", "n"}], "fix": bool}."""
    rows = await db.fetch("SELECT title, author, COUNT(*) AS n FROM books GROUP BY title, author")
    sig = (len(rows), sum(int(r["n"]) for r in rows), len(_ALIAS or {}))
    hit = _CAT_CACHE.get("c")
    if not fresh and hit and hit[0] == sig and time.time() - hit[1] < 300:
        return hit[2]
    rec_all = await db.fetch("SELECT list, title, author FROM rec_books")
    rec = [r for r in rec_all if r["list"] != "jamoa"]            # ustoz/maktab ro'yxati — to'g'ri shakl
    pairs: dict = {}
    for r in rows:
        k = (" ".join(str(r["title"]).split()), " ".join(str(r["author"] or "").split()))
        pairs[k] = pairs.get(k, 0) + int(r["n"])
    jam: set = set()                                             # ota-onalar tavsiyasi (jamoa) — tuzatiladigan yozuv
    for r in rec_all:
        if r["list"] == "jamoa":
            k = (" ".join(str(r["title"]).split()), " ".join(str(r["author"] or "").split()))
            jam.add(k)
            pairs.setdefault(k, 0)
    # 1) mualliflar
    au_cnt: dict = {}
    for (t_, a_), n in pairs.items():
        if a_:
            au_cnt[a_] = au_cnt.get(a_, 0) + (n or ((t_, a_) in jam))
    rec_au = {" ".join(str(r["author"] or "").split()) for r in rec if r["author"]}
    A: list = []
    for a_ in sorted(set(au_cnt) | rec_au, key=lambda x: (x not in rec_au, _has_initials(x), -au_cnt.get(x, 0), x)):
        for c in A:
            if _au_same(a_, c["author"]):
                c["variants"].append({"author": a_, "n": au_cnt.get(a_, 0)}); break
        else:
            A.append({"author": a_, "rec": a_ in rec_au, "variants": [{"author": a_, "n": au_cnt.get(a_, 0)}]})
    au_of = {}
    for c in A:
        best = c["author"] if c["rec"] else max(c["variants"], key=lambda v: (not _has_initials(v["author"]), v["n"], len(v["author"])))["author"]
        c["author"] = best
        c["n"] = sum(v["n"] for v in c["variants"])
        c["variants"] = [v for v in c["variants"] if v["n"]]
        c["fix"] = any(v["author"] != best for v in c["variants"])
        for v in c["variants"]:
            au_of[v["author"]] = best
    # 2) kitoblar (muallif to'g'rilangan holda solishtiriladi; tavsiya ro'yxati — ustun shakl)
    Bk: list = []
    seeds = [(" ".join(str(r["title"]).split()), au_of.get(" ".join(str(r["author"] or "").split()), " ".join(str(r["author"] or "").split())), 0, True) for r in rec]
    mapped: dict = {}
    for (t_, a_), n in pairs.items():
        k = (t_, au_of.get(a_, a_))
        mapped[k] = mapped.get(k, 0) + n
    items = seeds + sorted(((t_, a_, n, False) for (t_, a_), n in mapped.items()), key=lambda x: -x[2])
    of = {}
    for t_, a_, n, is_rec in items:
        for c in Bk:
            if _bk_sim(t_, c["title"], a_, c["author"]) >= BK_SAME and not (_BK_DISTINCT and any(
                    frozenset((_bk_key(t_), _bk_key(v["title"]))) in _BK_DISTINCT for v in c["variants"])):
                break
        else:
            c = {"title": t_, "author": a_, "rec": is_rec, "variants": []}
            Bk.append(c)
        if is_rec:
            continue
        if a_ and not c["author"]:
            c["author"] = a_
        c["variants"].append({"title": t_, "author": a_, "n": n})
    raw_of = {}
    for (t_, a_), n in pairs.items():
        raw_of.setdefault((t_, au_of.get(a_, a_)), []).append((t_, a_))
    out = []
    for c in Bk:
        if not c["variants"]:
            continue
        if not c["rec"]:
            c["title"] = _pretty_title(max(c["variants"], key=lambda v: (v["n"], v["title"] != v["title"].lower(), len(v["title"])))["title"])
            au = {}
            for v in c["variants"]:
                if v["author"]:
                    au[v["author"]] = au.get(v["author"], 0) + v["n"]
            c["author"] = max(au, key=au.get) if au else c["author"]
        orig = []                                    # bazadagi asl yozuvlar (muallif to'g'rilanmagan holda)
        for v in c["variants"]:
            for t_, a_ in raw_of.get((v["title"], v["author"]), []):
                orig.append({"title": t_, "author": a_, "n": pairs[(t_, a_)], "rec": (t_, a_) in jam})
        c["variants"] = sorted(orig, key=lambda v: -v["n"])
        c["n"] = sum(v["n"] for v in c["variants"])
        c["fix"] = any(v["title"] != c["title"] or (c["author"] and v["author"] != c["author"]) for v in c["variants"])
        for v in c["variants"]:
            of[(v["title"], v["author"])] = (c["title"], c["author"])
        out.append(c)
    res = {"authors": sorted(A, key=lambda c: -c["n"]), "books": sorted(out, key=lambda c: -c["n"]), "of": of}
    _CAT_CACHE["c"] = (sig, time.time(), res)
    return res


def canon_of(cat: dict, title, author):
    k = (" ".join(str(title).split()), " ".join(str(author or "").split()))
    return cat["of"].get(k, (k[0], k[1]))


async def api_books_catalog(request: web.Request):
    """Bosh koordinator (va ko'ruvchi): turlicha yozilgan kitob nomlari va mualliflar."""
    uid = request["user"].id
    if not (is_director(uid) or is_viewer(uid)):
        raise ApiError("Bu bo‘lim bosh koordinator uchun.", 403)
    cat = await book_catalog(fresh=True)
    books = [{k: c[k] for k in ("title", "author", "rec", "n", "variants")} for c in cat["books"] if c["fix"]]
    authors = [{k: c[k] for k in ("author", "rec", "n", "variants")} for c in cat["authors"] if c["fix"]]
    return web.json_response({"books": books, "authors": authors, "can_edit": is_director(uid), "distinct": await load_bk_distinct(),
                              "total": len(cat["books"]), "aliases": len(await _alias_map())})


async def _rec_dedupe():
    """Jamoa tavsiyasida bir xil nomli kitoblar — eng eskisiga birlashtiriladi (ovozlar, fikrlar, baholar ko'chadi)."""
    seen: dict = {}
    for r in await db.fetch("SELECT id, title FROM rec_books WHERE list='jamoa' ORDER BY id"):
        k = _rec_norm(r["title"])
        if k not in seen:
            seen[k] = r["id"]
            continue
        keep, drop = seen[k], r["id"]
        for v in await db.fetch("SELECT * FROM rec_votes WHERE rec_id=?", drop):
            if not await db.fetchrow("SELECT 1 AS x FROM rec_votes WHERE rec_id=? AND user_id=?", keep, v["user_id"]):
                await db.execute("INSERT INTO rec_votes(rec_id, user_id, name, note, created_at) VALUES(?, ?, ?, ?, ?)",
                                 keep, v["user_id"], v["name"], v["note"], v["created_at"])
        for v in await db.fetch("SELECT * FROM rec_ratings WHERE rec_id=?", drop):
            if not await db.fetchrow("SELECT 1 AS x FROM rec_ratings WHERE rec_id=? AND user_id=?", keep, v["user_id"]):
                await db.execute("INSERT INTO rec_ratings(rec_id, user_id, stars, created_at) VALUES(?, ?, ?, ?)", keep, v["user_id"], v["stars"], v["created_at"])
        await db.execute("UPDATE rec_comments SET rec_id=? WHERE rec_id=?", keep, drop)
        await db.execute("DELETE FROM rec_votes WHERE rec_id=?", drop)
        await db.execute("DELETE FROM rec_ratings WHERE rec_id=?", drop)
        await db.execute("DELETE FROM rec_books WHERE id=?", drop)


async def api_books_merge(request: web.Request):
    """Bosh koordinator: {title, author, variants: [{title, author}]} — kitob yozuvlarini bitta to'g'ri shaklga;
    {author, authors: [..]} — muallif nomini barcha kitoblarda to'g'rilash. To'g'ri shakl eslab qolinadi."""
    global _ALIAS
    _require_director(request)
    body = await request.json()
    uid, now_s = request["user"].id, now_local().strftime("%Y-%m-%d %H:%M")
    changed = 0
    if isinstance(body.get("rename"), dict):        # bitta nomni tahrirlash (boshqa nomlar bilan birlashtirmasdan): {rename: {from, to}}
        fr = " ".join(str(body["rename"].get("from") or "").split())
        to = cur_alpha(" ".join(str(body["rename"].get("to") or "").split()))[:150]
        if len(to) < 2:
            raise ApiError("Kitobning to‘g‘ri nomini yozing.")
        if not fr:
            raise ApiError("Qaysi nomni o‘zgartirish kerakligi ko‘rsatilmagan.")
        if fr == to:
            return web.json_response({"ok": True, "changed": 0})
        rows = [dict(r) for r in await db.fetch("SELECT id, title, author FROM books WHERE title=?", fr)]
        if rows:
            await db.execute("UPDATE books SET title=? WHERE title=?", to, fr)
        rj = await db.fetch("SELECT id FROM rec_books WHERE list='jamoa' AND title=?", fr)
        if rj:
            await db.execute("UPDATE rec_books SET title=? WHERE list='jamoa' AND title=?", to, fr)
        await db.execute("UPDATE quizzes SET book_title=? WHERE book_title=?", to, fr)
        if _bk_key(fr) != _bk_key(to):
            await db.execute("DELETE FROM book_alias WHERE kind='t' AND key=?", _bk_key(fr))
            await db.execute("INSERT INTO book_alias(kind, key, title, author, created_by, created_at) VALUES('t', ?, ?, NULL, ?, ?)", _bk_key(fr), to, uid, now_s)
        groups = await load_bk_distinct()                 # «har xil» belgisi yangi nom bilan saqlanadi
        if any(fr in g["titles"] for g in groups):
            for g in groups:
                g["titles"] = sorted({to if t == fr else t for t in g["titles"]})
            await db.execute("INSERT INTO settings(key, value) VALUES('book_distinct', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                             json.dumps(groups, ensure_ascii=False))
            await load_bk_distinct()
        await audit(request, "books_rename", "book", None, f"{fr} → {to}"[:200], None, {"before": rows[:500]})
        global _ALIAS
        _ALIAS = None
        _CAT_CACHE.clear()
        return web.json_response({"ok": True, "changed": len(rows) + len(rj)})
    if body.get("distinct") is not None or body.get("undistinct") is not None:      # «Bular har xil kitoblar» — birlashtirilmaydi
        groups = await load_bk_distinct()
        if body.get("undistinct") is not None:
            i = _int(body.get("undistinct"), "yozuv")
            if not 0 <= i < len(groups):
                raise ApiError("Topilmadi.", 404)
            g = groups.pop(i)
            await audit(request, "books_distinct_undo", "book", None, " / ".join(g["titles"])[:200], None, {"group": g})
        else:
            ts = sorted({" ".join(str(x or "").split())[:150] for x in body.get("distinct") or [] if str(x or "").strip()})
            if len({_bk_key(t) for t in ts}) < 2:
                raise ApiError("Kamida ikkita har xil nomni belgilang.")
            groups.append({"titles": ts, "by": uid, "at": now_s})
            await audit(request, "books_distinct", "book", None, " / ".join(ts)[:200], None, {"titles": ts})
        await db.execute("INSERT INTO settings(key, value) VALUES('book_distinct', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                         json.dumps(groups, ensure_ascii=False))
        await load_bk_distinct()
        return web.json_response({"ok": True, "groups": len(groups)})

    async def alias(kind, key, title, author):
        if not key:
            return
        await db.execute("DELETE FROM book_alias WHERE kind=? AND key=?", kind, key)
        await db.execute("INSERT INTO book_alias(kind, key, title, author, created_by, created_at) VALUES(?, ?, ?, ?, ?, ?)",
                         kind, key, title, author, uid, now_s)
    if body.get("authors") is not None:
        au = cur_alpha(" ".join(str(body.get("author") or "").split()))[:80]
        if len(au) < 2:
            raise ApiError("Muallifning to‘g‘ri ismini yozing.")
        for a_ in body.get("authors") or []:
            a_ = " ".join(str(a_ or "").split())
            if not a_:
                continue
            before = await db.fetch("SELECT id, author FROM books WHERE author=?", a_)
            if a_ != au and before:
                await db.execute("UPDATE books SET author=? WHERE author=?", au, a_)
                changed += len(before)
            if a_ != au:
                n_ = await db.fetch("SELECT id FROM rec_books WHERE list='jamoa' AND author=?", a_)
                if n_:
                    await db.execute("UPDATE rec_books SET author=? WHERE list='jamoa' AND author=?", au, a_)
                    changed += len(n_)
            if _bk_key(a_) != _bk_key(au) or a_ != au:
                await alias("a", _bk_key(a_), None, au)
        await audit(request, "books_merge", "author", None, au, None, {"authors": body.get("authors"), "changed": changed})
    else:
        title = cur_alpha(" ".join(str(body.get("title") or "").split()))[:120]
        au = cur_alpha(" ".join(str(body.get("author") or "").split()))[:80]
        if len(title) < 2:
            raise ApiError("Kitobning to‘g‘ri nomini yozing.")
        V = [v for v in (body.get("variants") or []) if isinstance(v, dict)]
        if not V:
            raise ApiError("Birlashtiriladigan yozuvlarni tanlang.")
        before = []
        for v in V:
            vt, va = " ".join(str(v.get("title") or "").split()), " ".join(str(v.get("author") or "").split())
            rows = [r for r in await db.fetch("SELECT id, title, author FROM books WHERE title=?", vt)
                    if " ".join(str(r["author"] or "").split()) == va]
            for r in rows:
                if r["title"] != title or (r["author"] or "") != au:
                    await db.execute("UPDATE books SET title=?, author=? WHERE id=?", title, au or None, r["id"])
                    before.append(dict(r)); changed += 1
            if vt != title:
                await alias("t", _bk_key(vt), title, au or None)
            if va and au and va != au:
                await alias("a", _bk_key(va), None, au)
        # ota-onalar tavsiyasi (jamoa) ham to'g'ri nomga; bir xil bo'lib qolganlari bitta tavsiyaga birlashadi (ovoz, fikr, baho bilan)
        for v in V:
            vt, va = " ".join(str(v.get("title") or "").split()), " ".join(str(v.get("author") or "").split())
            for rr in await db.fetch("SELECT id, title, author FROM rec_books WHERE list='jamoa' AND title=?", vt):
                if " ".join(str(rr["author"] or "").split()) == va and (rr["title"] != title or (rr["author"] or "") != au):
                    await db.execute("UPDATE rec_books SET title=?, author=? WHERE id=?", title, au or rr["author"], rr["id"])
                    changed += 1
        # tavsiya ro'yxatidagi (Ustoz, maktab, jamoa) shakl o'zgartirilgan bo'lsa — u yerda ham yangi nom
        rf = body.get("rec_from") if isinstance(body.get("rec_from"), dict) else None
        if rf:
            ft, fa = " ".join(str(rf.get("title") or "").split()), " ".join(str(rf.get("author") or "").split())
            if ft and (ft != title or (au and fa != au)):
                for rr in await db.fetch("SELECT id, title, author FROM rec_books WHERE title=?", ft):
                    if " ".join(str(rr["author"] or "").split()) == fa:
                        await db.execute("UPDATE rec_books SET title=?, author=? WHERE id=?", title, au or rr["author"], rr["id"])
                        changed += 1
                if ft != title:
                    await alias("t", _bk_key(ft), title, au or None)
        await _rec_dedupe()
        # quizzes: shu kitob testlari ham to'g'ri nom bilan
        for q in await db.fetch("SELECT id, book_title, book_author FROM quizzes"):
            if any(" ".join(str(q["book_title"]).split()) == " ".join(str(v.get("title") or "").split()) for v in V) and q["book_title"] != title:
                await db.execute("UPDATE quizzes SET book_title=?, book_author=? WHERE id=?", title, au or q["book_author"], q["id"])
        await audit(request, "books_merge", "book", None, title, None, {"before": before[:500], "changed": changed})
    _ALIAS = None
    _CAT_CACHE.clear()
    return web.json_response({"ok": True, "changed": changed})


async def api_books_check(request: web.Request):
    """Yozilayotgan kitob: ?title&author&child_id= — farzandda o'xshashi bormi; ?list= — tavsiya ro'yxatida bormi."""
    await _rec_reader(request)
    title = " ".join(str(request.query.get("title") or "").split())
    author = " ".join(str(request.query.get("author") or "").split())
    if len(_bk_key(title)) < 3:
        return web.json_response({"dupes": [], "rec": []})
    dupes = []
    if request.query.get("child_id"):
        try:
            child = await _own_child(request, request.query.get("child_id"))
            dupes = await _child_dupes(child["id"], title, author)
        except ApiError:
            pass
    ex = request.query.get("exclude")
    rec = await _rec_dupes(title, author, request.query.get("list") or None, int(ex) if ex and ex.isdigit() else None)
    return web.json_response({"dupes": dupes, "rec": rec[:3]})


async def api_books_suggest(request: web.Request):
    """?kind=title|author&q=…&child_id= — nom yoki muallif tavsiyasi."""
    await _rec_reader(request)
    kind = request.query.get("kind") or "title"
    q = _bk_key(request.query.get("q"))
    if len(q) < 2:
        return web.json_response({"items": []})
    rec = await db.fetch("SELECT list, title, author FROM rec_books ORDER BY pos, id")
    cat = await book_catalog()            # turlicha yozilganlar — bitta to'g'ri shaklda
    books = [{"child_id": b["child_id"], "title": c_[0], "author": c_[1]} for b in await db.fetch(f"SELECT child_id, title, author FROM books WHERE {BK_READING}")
             for c_ in [canon_of(cat, b["title"], b["author"])]]
    if kind == "author":
        cnt: dict = {}
        for r in list(rec) + list(books):
            a = " ".join(str(r["author"] or "").split())
            if not a:
                continue
            k = _bk_key(a)
            x = cnt.setdefault(k, {"author": a, "n": 0, "m": _bk_match(q, k)})
            x["n"] += 1
        L = sorted((x for x in cnt.values() if x["m"]), key=lambda x: (-x["m"], -x["n"], x["author"].lower()))
        return web.json_response({"items": [{"author": x["author"], "n": x["n"]} for x in L[:6]]})
    shelf: dict = {}
    if request.query.get("child_id"):
        try:
            child = await _own_child(request, request.query.get("child_id"))
            for b in await db.fetch("SELECT title, finished, status FROM books WHERE child_id=?", child["id"]):
                shelf[_bk_key(b["title"])] = "finished" if b["finished"] else ("want" if b["status"] == "want" else "reading")
        except ApiError:
            pass
    by: dict = {}
    for r in rec:
        k = _bk_key(r["title"])
        x = by.setdefault(k, {"title": r["title"], "author": r["author"] or "", "rec": r["list"], "readers": set()})
        if not x["author"] and r["author"]:
            x["author"] = r["author"]
    for b in books:
        k = _bk_key(b["title"])
        x = by.setdefault(k, {"title": " ".join(str(b["title"]).split()), "author": b["author"] or "", "rec": None, "readers": set()})
        x["readers"].add(b["child_id"])
        if not x["author"] and b["author"]:
            x["author"] = b["author"]
    out = []
    for k, x in by.items():
        m = _bk_match(q, k)
        if m:
            out.append((m, x, k))
    out.sort(key=lambda t: (-t[0], 0 if t[1]["rec"] == "ustoz" else 1 if t[1]["rec"] else 2, -len(t[1]["readers"]), t[1]["title"].lower()))
    return web.json_response({"items": [{"title": x["title"], "author": x["author"], "rec": x["rec"], "rec_name": REC_LISTS.get(x["rec"]) if x["rec"] else None,
                                         "readers": len(x["readers"]), "shelf": shelf.get(k)} for m, x, k in out[:6]]})


async def api_books_finish(request: web.Request):
    book = await _book_owned(request, request.match_info["book_id"])
    finished = None if book["finished"] else today()      # qayta bosilsa — "o'qilmoqda" ga qaytadi
    if finished and not await has_summary(book["id"]):
        raise ApiError(NEED_SUMMARY, 400, {"need_summary": book["id"]})
    await db.execute("UPDATE books SET finished=?, status=?, current=COALESCE(?, current) WHERE id=?", finished, "done" if finished else "reading",
                     book["pages"] if finished else None, book["id"])
    return web.json_response({"id": book["id"], "finished": finished})


async def api_books_edit(request: web.Request):
    """{title, author, pages, current, due, rating, note, status} — kitobni tahrirlash va holatini o'zgartirish
    (o'qimoqchi → o'qiyapti → o'qigan). Joriy bet = kitob betlari bo'lsa — o'qigan bo'ladi."""
    book = await _book_owned(request, request.match_info["book_id"])
    body = await request.json()
    title = " ".join(str(body.get("title", book["title"])).split())[:120]
    if len(title) < 2:
        raise ApiError("Kitob nomini yozing.")
    author = " ".join(str(body.get("author", book["author"] or "")).split())[:80]
    if title != book["title"] or author != (book["author"] or ""):
        title, author = await canon_book(title, author)
    pages = _bk_pages(body["pages"]) if "pages" in body else book["pages"]
    cur = _bk_pages(body["current"], "Joriy bet") if body.get("current") not in (None, "") else book["current"]
    if (cur or 0) != (book["current"] or 0) and bk_status(book) != "want" and not (bk_status(book) == "done" and body.get("status") == "reading"):
        raise ApiError("Joriy betni «Qaysi betga yetdi?» orqali yozing: u oldingi betdan katta bo‘lishi kerak, "
                       "10 daqiqadan keyin esa faqat sinf koordinatori o‘zgartiradi.")
    if pages and cur and cur > pages:
        raise ApiError("Joriy bet kitob betlaridan oshmasin.")
    due = book["due"]
    if "due" in body:
        due = _bk_due(body["due"]) if body["due"] not in (None, "") and body["due"] != book["due"] else (body["due"] or None)
    rating = book["rating"]
    if "rating" in body:
        rating = None if body["rating"] in (None, "", 0) else _int(body["rating"], "baho")
        if rating is not None and not 1 <= rating <= 5:
            raise ApiError("Baho 1 dan 5 gacha.")
    note = str(body.get("note", book["note"] or "")).strip()[:500]
    old = bk_status(book)
    st = body.get("status") if body.get("status") in BOOK_ST else old
    if "current" in body and st == "reading" and pages and cur and cur >= pages and await has_summary(book["id"]):
        st = "done"                                  # oxirgi betga yetdi — o'qigan (xulosa bor)
    if st == "done" and old != "done" and not await has_summary(book["id"]):
        raise ApiError(NEED_SUMMARY, 400, {"need_summary": book["id"]})
    if st == "reading" and old == "done" and pages and cur and cur >= pages:
        cur = 0                                      # qaytadan o'qiyapti
    started, finished = book["started"], book["finished"]
    if st != old:
        if st == "reading":
            n = await db.fetchrow(f"SELECT COUNT(*) AS n FROM books WHERE child_id=? AND finished IS NULL AND {BK_READING} AND id != ?", book["child_id"], book["id"])
            if n and n["n"] >= 5:
                raise ApiError("Bir vaqtda ko‘pi bilan 5 ta kitob o‘qilyapti. Avval birini tugating.")
            if old == "want":
                started = today()
            finished = None
        elif st == "done":
            finished = today()
            if pages:
                cur = pages
        elif st == "want":
            finished = None
    await db.execute("UPDATE books SET title=?, author=?, pages=?, current=?, due=?, rating=?, note=?, status=?, started=?, finished=? WHERE id=?",
                     title, author or None, pages, cur, due if st != "done" else None, rating, note or None, st, started, finished, book["id"])
    r = await db.fetchrow("SELECT * FROM books WHERE id=?", book["id"])
    return web.json_response({"ok": True, "book": book_out(r, await child_pace(book["child_id"])), "finished_now": st == "done" and old != "done"})


async def api_books_delete(request: web.Request):
    book = await _book_owned(request, request.match_info["book_id"])
    await db.execute("DELETE FROM books WHERE id=?", book["id"])
    await db.execute("DELETE FROM book_log WHERE book_id=?", book["id"])
    await db.execute("DELETE FROM book_summary WHERE book_id=?", book["id"])
    await db.execute("DELETE FROM book_quotes WHERE book_id=?", book["id"])
    return web.json_response({"ok": True})


# ---------------------------- Ketma-ketlik, nishonlar, zaif tomonlar ----------------------------
def school_year_start(d) -> "date":
    return datetime(d.year if d.month >= 9 else d.year - 1, 9, 1).date()


async def child_extras(child: dict, year: int, month: int) -> dict:
    rows = await db.fetch("SELECT day, tasks, pages, wake_time FROM reports WHERE child_id=? AND submitted_at IS NOT NULL "
                          "ORDER BY day", child["id"])
    days = {r["day"] for r in rows}
    t = now_local().date()
    streak, best = _streaks(days, t)        # dam olish kunlari seriyani uzmaydi
    pages = sum(r["pages"] or 0 for r in rows)
    ck = gkind(child["group_id"])
    full = sum(1 for r in rows if day_full(json.loads(r["tasks"]), ck))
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
    cmask = task_mask(ck)
    for i, title in enumerate(TASKS):
        if not cmask[i]:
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
    who = uname(user)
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
                          "UNION SELECT cp.user_id AS u FROM child_parents cp JOIN children c ON c.id = cp.child_id "
                          "WHERE c.group_id=?", gid, gid)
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
    who = uname(user)
    row = await db.insert_returning(
        "INSERT INTO announcements(group_id, text, author, created_at) VALUES(?, ?, ?, ?) RETURNING id",
        gid, text, who, now_local().strftime("%Y-%m-%d %H:%M"))
    group = await db.get_group(gid)
    msg = f"📢 <b>E’lon — {esc(group['title'] if group else 'sinf')}</b>\n\n{esc(text)}\n\n<i>{esc(who)} · {esc(SCHOOL_NAME)}</i>"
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
    labels = await parent_labels(gid, parents)
    out = []
    for a in await db.fetch("SELECT * FROM announcements WHERE group_id=? ORDER BY id DESC LIMIT 20", gid):
        read = {r["user_id"]: r["read_at"] for r in await db.fetch("SELECT user_id, read_at FROM ann_reads WHERE ann_id=?", a["id"])}
        unread = [labels[p] for p in parents if p not in read]
        readers = sorted(({"name": labels[p], "at": read[p][11:16] if len(read[p]) >= 16 else read[p]}
                          for p in parents if p in read), key=lambda x: x["name"])
        out.append({"id": a["id"], "text": a["text"], "author": a["author"], "created_at": a["created_at"],
                    "total": len(parents), "read": len(readers), "unread": sorted(unread), "readers": readers})
    return web.json_response({"items": out})


async def parent_labels(gid: int, parents) -> dict:
    """Ota-onani tanish ko'rinishda: "Farzand ismi (ota-onaning Telegram ismi)"."""
    kids: dict = {}
    for r in await db.fetch("SELECT c.name, cp.user_id FROM child_parents cp JOIN children c ON c.id = cp.child_id "
                            "WHERE c.group_id=? ORDER BY c.name", gid):
        kids.setdefault(r["user_id"], []).append(r["name"])
    names = {r["user_id"]: r["name"] for r in await db.fetch("SELECT user_id, name FROM users")} if parents else {}
    out = {}
    for p in parents:
        k, n = ", ".join(kids.get(p, [])), names.get(p)
        out[p] = f"{k} ({n})" if k and n else (f"{k} (ota-ona)" if k else (n or "Ota-ona"))
    return out


async def mark_read(ann_id: int, user_id: int):
    await db.execute("INSERT INTO ann_reads(ann_id, user_id, read_at) VALUES(?, ?, ?) ON CONFLICT DO NOTHING",
                     ann_id, user_id, now_local().strftime("%Y-%m-%d %H:%M"))


async def api_announce_read(request: web.Request):
    ann_id = _int(request.match_info["ann_id"])
    if ann_id < 0:                                     # butun maktab e'loni
        if not await bc_mark_read(-ann_id, request["user"].id):
            raise ApiError("E’lon topilmadi.", 404)
        return web.json_response({"ok": True})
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
        "UNION SELECT c.group_id FROM children c JOIN child_parents cp ON cp.child_id = c.id WHERE cp.user_id=?) "
        "AND a.id NOT IN (SELECT ann_id FROM ann_reads WHERE user_id=?) ORDER BY a.id DESC LIMIT 5",
        since, user_id, user_id, user_id)
    return rows


# ---------------------------- 📢 Butun maktabga e'lon (bosh koordinator) ----------------------------
# Bitta e'lon bir yo'la: sinf guruhlariga (Telegram guruh chatlari), ota-onalarga shaxsan (✅ O'qidim bilan)
# va xohlasa koordinatorlarga. Hammasi yoki tanlangan sinflar; hozir yoki belgilangan vaqtda; guruhda qadash.
# Yuborish fon rejimida (Telegram cheklovlariga mos), kim o'qigani sinflar bo'yicha; o'qimaganlarga qayta
# yuborish va kerak bo'lsa hammadan o'chirib olish.
BC_TITLE = "Butun maktab"
_bc_running: set = set()


def bc_text(text: str, author: str) -> str:
    return f"📢 <b>E’lon — {esc(SCHOOL_NAME or BC_TITLE)}</b>\n\n{esc(text)}\n\n<i>{esc(author)} · {esc(SCHOOL_NAME)}</i>"


def bc_keyboard(bc_id: int, read: bool = False) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text="✅ O‘qildi" if read else "✅ O‘qidim", callback_data=f"bc:{bc_id}")]])


def _bc_scope(v) -> list:
    if not v or v == "all":
        return []
    try:
        return [int(x) for x in (json.loads(v) if isinstance(v, str) else v)]
    except Exception:
        return []


async def bc_targets(scope, to_groups, to_parents, to_coords) -> dict:
    """{"groups": [chat_id], "parents": [uid], "coords": [uid], "classes": n} — takrorlarsiz."""
    sc = set(_bc_scope(scope))
    groups = [g for g in await db.all_groups() if not sc or g["chat_id"] in sc]
    gids = [g["chat_id"] for g in groups]
    parents: list = []
    if to_parents:
        seen = set()
        for gid in gids:
            for u in await group_parents(gid):
                if u not in seen:
                    seen.add(u); parents.append(u)
    coords: list = []
    if to_coords:
        coords = sorted({r["user_id"] for r in await db.fetch("SELECT group_id, user_id FROM coordinators") if r["group_id"] in set(gids)})
    return {"groups": gids if to_groups else [], "parents": parents, "coords": coords, "classes": len(gids)}


async def _bc_send_one(bot, chat_id: int, text: str, kb=None, tries: int = 4):
    for _ in range(tries):
        try:
            return await bot.send_message(chat_id, text, reply_markup=kb, disable_web_page_preview=True)
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
        except Exception:
            return None
    return None


async def bc_run(bot, bc_id: int):
    """Fon rejimida yuborish; qayta ishga tushsa — yuborilmaganlaridan davom etadi."""
    if bc_id in _bc_running:
        return
    _bc_running.add(bc_id)
    try:
        b = await db.fetchrow("SELECT * FROM broadcasts WHERE id=?", bc_id)
        if not b or b["status"] not in ("scheduled", "sending"):
            return
        now_s = now_local().strftime("%Y-%m-%d %H:%M")
        await db.execute("UPDATE broadcasts SET status='sending', started_at=COALESCE(started_at, ?) WHERE id=?", now_s, bc_id)
        t = await bc_targets(b["scope"], b["to_groups"], b["to_parents"], b["to_coords"])
        done = {r["chat_id"] for r in await db.fetch("SELECT chat_id FROM bc_msgs WHERE bc_id=?", bc_id)}
        msg = bc_text(b["text"], b["author"] or "")
        todo = [(c, "g") for c in t["groups"]] + [(c, "p") for c in t["parents"]] + [(c, "c") for c in t["coords"] if c not in set(t["parents"])]
        for chat_id, kind in todo:
            if chat_id in done:
                continue
            cur = await db.fetchrow("SELECT status FROM broadcasts WHERE id=?", bc_id)
            if not cur or cur["status"] != "sending":
                return                                   # bekor qilindi yoki o'chirildi
            m = await _bc_send_one(bot, chat_id, msg, None if kind == "g" else bc_keyboard(bc_id))
            pinned = 0
            if m and kind == "g" and b["pin"]:
                try:
                    await bot.pin_chat_message(chat_id, m.message_id, disable_notification=True)
                    pinned = 1
                except Exception:
                    pass
            await db.execute("INSERT INTO bc_msgs(bc_id, chat_id, kind, message_id, ok, pinned) VALUES(?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                             bc_id, chat_id, kind, m.message_id if m else None, 1 if m else 0, pinned)
            done.add(chat_id)
            await asyncio.sleep(0.04)
        await db.execute("UPDATE broadcasts SET status='done', finished_at=? WHERE id=? AND status='sending'", now_local().strftime("%Y-%m-%d %H:%M"), bc_id)
    except Exception:
        logging.exception("Maktab e'lonini yuborishda xato (%s)", bc_id)
    finally:
        _bc_running.discard(bc_id)


def bc_start(bot, bc_id: int):
    t = asyncio.create_task(bc_run(bot, bc_id))
    _bg_tasks.add(t)
    t.add_done_callback(_bg_tasks.discard)


async def bc_tick(bot, now: datetime):
    """Vaqti kelgan rejalashtirilgan e'lonlar va uzilib qolgan yuborishlar."""
    n_s = now.strftime("%Y-%m-%d %H:%M")
    for b in await db.fetch("SELECT id FROM broadcasts WHERE (status='scheduled' AND send_at <= ?) OR status='sending'", n_s):
        if b["id"] not in _bc_running:
            bc_start(bot, b["id"])


BC_PERM: set = set()            # bosh koordinator ruxsat bergan koordinatorlar (settings: bc_perm)


async def load_bc_perm():
    r = await db.fetchrow("SELECT value FROM settings WHERE key='bc_perm'")
    BC_PERM.clear()
    if r:
        try:
            BC_PERM.update(int(x) for x in json.loads(r["value"]))
        except Exception:
            pass


def can_broadcast(uid: int) -> bool:
    return is_director(uid) or uid in BC_PERM


def _bc_need_dir(request):
    if not can_broadcast(request["user"].id):
        raise ApiError("Butun maktabga e’lonni bosh koordinator va u ruxsat bergan koordinatorlar yuboradi.", 403)


async def api_bc_perms(request: web.Request):
    """Bosh koordinator: qaysi koordinatorlar butun maktabga e'lon bera oladi."""
    _require_director(request)
    people = await coord_people()
    if request.method == "POST":
        body = await request.json()
        ids = body.get("ids")
        if not isinstance(ids, list):
            raise ApiError("Ro‘yxat noto‘g‘ri.")
        known = {p_["id"] for p_ in people}
        new = sorted({_int(x, "koordinator") for x in ids} & known)
        before = sorted(BC_PERM)
        await db.execute("INSERT INTO settings(key, value) VALUES('bc_perm', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", json.dumps(new))
        await load_bc_perm()
        names = {p_["id"]: p_["name"] for p_ in people}
        added, removed = [names.get(x, "") for x in new if x not in before], [names.get(x, "") for x in before if x not in new]
        if added or removed:
            await audit(request, "bc_perm", "bc", None, ("+ " + ", ".join(added) if added else "") + (" − " + ", ".join(removed) if removed else ""), None)
        return web.json_response({"ok": True, "ids": new})
    return web.json_response({"items": [{"id": p_["id"], "name": p_["name"], "classes": p_["classes"], "on": p_["id"] in BC_PERM} for p_ in people]})


async def api_bc_preview(request: web.Request):
    _bc_need_dir(request)
    q = request.query
    scope = [int(x) for x in q.get("scope", "").split(",") if x.strip().lstrip("-").isdigit()]
    t = await bc_targets(scope, q.get("groups") != "0", q.get("parents") != "0", q.get("coords") == "1")
    return web.json_response({"groups": len(t["groups"]), "parents": len(t["parents"]), "coords": len(t["coords"]), "classes": t["classes"]})


async def api_bc_create(request: web.Request):
    _bc_need_dir(request)
    body = await request.json()
    text = str(body.get("text", "")).strip()[:3000]
    if len(text) < 3:
        raise ApiError("E’lon matnini yozing.")
    tg, tp, tc = bool(body.get("to_groups", True)), bool(body.get("to_parents", True)), bool(body.get("to_coords"))
    if not (tg or tp or tc):
        raise ApiError("Kimga yuborilishini tanlang.")
    raw = body.get("scope") or "all"
    all_g = {g["chat_id"] for g in await db.all_groups()}
    if raw == "all":
        scope = "all"
    else:
        sc = sorted({_int(x, "sinf") for x in raw} & all_g) if isinstance(raw, list) else []
        if not sc:
            raise ApiError("Sinflarni tanlang.")
        scope = json.dumps(sc)
    t = await bc_targets(scope, tg, tp, tc)
    if not (t["groups"] or t["parents"] or t["coords"]):
        raise ApiError("Tanlangan sinflarda yuboriladigan hech kim yo‘q.")
    now = now_local()
    send_at = None
    if body.get("send_at"):
        try:
            sa = datetime.strptime(str(body["send_at"]), "%Y-%m-%d %H:%M")
        except ValueError:
            raise ApiError("Yuborish vaqtini to‘g‘ri tanlang.")
        if sa <= now.replace(tzinfo=None):
            raise ApiError("Yuborish vaqti hozirdan keyin bo‘lsin.")
        if sa > now.replace(tzinfo=None) + timedelta(days=60):
            raise ApiError("Ko‘pi bilan 60 kun oldin rejalashtirish mumkin.")
        send_at = sa.strftime("%Y-%m-%d %H:%M")
    u = request["user"]
    who = uname(u)
    bid = (await db.insert_returning(
        "INSERT INTO broadcasts(text, author, author_id, created_at, send_at, status, to_groups, to_parents, to_coords, scope, pin) "
        "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
        text, who, u.id, now.strftime("%Y-%m-%d %H:%M"), send_at or now.strftime("%Y-%m-%d %H:%M"), "scheduled",
        int(tg), int(tp), int(tc), scope, int(bool(body.get("pin")))))["id"]
    await audit(request, "bc_add", "bc", bid, text[:80], None)
    if not send_at:
        bc_start(request.app["bot"], bid)
    return web.json_response({"ok": True, "id": bid, "scheduled": bool(send_at), "groups": len(t["groups"]), "parents": len(t["parents"]), "coords": len(t["coords"])})


async def _bc_stats(b) -> dict:
    rows = await db.fetch("SELECT chat_id, kind, ok, pinned FROM bc_msgs WHERE bc_id=?", b["id"])
    reads = {r["user_id"]: r["read_at"] for r in await db.fetch("SELECT user_id, read_at FROM bc_reads WHERE bc_id=?", b["id"])}
    t = await bc_targets(b["scope"], b["to_groups"], b["to_parents"], b["to_coords"]) if b["status"] in ("scheduled", "sending") else None
    total = (len(t["groups"]) + len(t["parents"]) + len([c for c in t["coords"] if c not in set(t["parents"])])) if t else len(rows)
    ok = lambda k: sum(1 for r in rows if r["kind"] == k and r["ok"])
    par = [r["chat_id"] for r in rows if r["kind"] == "p" and r["ok"]]
    return {"total": total, "done": len(rows), "groups": ok("g"), "parents": len(par), "coords": ok("c"),
            "failed": sum(1 for r in rows if not r["ok"]), "pinned": sum(1 for r in rows if r["pinned"]),
            "read": sum(1 for p_ in par if p_ in reads), "read_coords": sum(1 for r in rows if r["kind"] == "c" and r["ok"] and r["chat_id"] in reads)}


def _bc_out(b, st) -> dict:
    sc = _bc_scope(b["scope"])
    return {"id": b["id"], "text": b["text"], "author": b["author"], "created_at": b["created_at"], "send_at": b["send_at"], "status": b["status"],
            "to_groups": bool(b["to_groups"]), "to_parents": bool(b["to_parents"]), "to_coords": bool(b["to_coords"]), "pin": bool(b["pin"]),
            "scope": sc, "finished_at": b["finished_at"], "reminded_at": b["reminded_at"], "recalled_at": b["recalled_at"], **st}


async def api_bc_list(request: web.Request):
    _bc_need_dir(request)
    out = [_bc_out(b, await _bc_stats(b)) for b in await db.fetch("SELECT * FROM broadcasts ORDER BY id DESC LIMIT 30")]
    gs = sorted(({"id": g["chat_id"], "title": g["title"]} for g in await db.all_groups()), key=lambda g: title_key(g["title"]))
    uid = request["user"].id
    for x, b in zip(out, await db.fetch("SELECT id, author_id FROM broadcasts ORDER BY id DESC LIMIT 30")):
        x["mine"] = b["author_id"] == uid
        x["can_manage"] = is_director(uid) or b["author_id"] == uid
    return web.json_response({"items": out, "groups": gs, "school": SCHOOL_NAME or BC_TITLE, "director": is_director(uid)})


async def api_bc_detail(request: web.Request):
    """Sinflar bo'yicha kim o'qidi / o'qimadi."""
    _bc_need_dir(request)
    b = await db.fetchrow("SELECT * FROM broadcasts WHERE id=?", _int(request.match_info["bc_id"]))
    if not b:
        raise ApiError("E’lon topilmadi.", 404)
    sent = {r["chat_id"] for r in await db.fetch("SELECT chat_id FROM bc_msgs WHERE bc_id=? AND kind='p' AND ok=1", b["id"])}
    gfail = {r["chat_id"] for r in await db.fetch("SELECT chat_id FROM bc_msgs WHERE bc_id=? AND kind='g' AND ok=0", b["id"])}
    reads = {r["user_id"]: r["read_at"] for r in await db.fetch("SELECT user_id, read_at FROM bc_reads WHERE bc_id=?", b["id"])}
    sc = set(_bc_scope(b["scope"]))
    classes = []
    for g in sorted(await db.all_groups(), key=lambda g: title_key(g["title"])):
        if sc and g["chat_id"] not in sc:
            continue
        ps = [p_ for p_ in await group_parents(g["chat_id"]) if p_ in sent]
        labels = await parent_labels(g["chat_id"], ps) if ps else {}
        classes.append({"id": g["chat_id"], "title": g["title"], "total": len(ps), "read": sum(1 for p_ in ps if p_ in reads),
                        "unread": sorted(labels[p_] for p_ in ps if p_ not in reads), "group_failed": g["chat_id"] in gfail})
    return web.json_response({"id": b["id"], "classes": classes})


async def api_bc_action(request: web.Request):
    _bc_need_dir(request)
    body = await request.json()
    b = await db.fetchrow("SELECT * FROM broadcasts WHERE id=?", _int(body.get("id")))
    if not b:
        raise ApiError("E’lon topilmadi.", 404)
    bot = request.app["bot"]
    act = body.get("action")
    if not is_director(request["user"].id) and b["author_id"] != request["user"].id:
        raise ApiError("Boshqa kishining e’lonini faqat bosh koordinator boshqaradi.", 403)
    now_s = now_local().strftime("%Y-%m-%d %H:%M")
    if act == "cancel":
        if b["status"] not in ("scheduled", "sending"):
            raise ApiError("Bu e’lon allaqachon yuborilgan.")
        await db.execute("UPDATE broadcasts SET status='cancelled', finished_at=? WHERE id=?", now_s, b["id"])
        await audit(request, "bc_cancel", "bc", b["id"], b["text"][:80], None)
        return web.json_response({"ok": True})
    if act == "remind":
        if b["status"] != "done":
            raise ApiError("Avval e’lon to‘liq yuborilsin.")
        reads = {r["user_id"] for r in await db.fetch("SELECT user_id FROM bc_reads WHERE bc_id=?", b["id"])}
        rows = [r for r in await db.fetch("SELECT chat_id, message_id FROM bc_msgs WHERE bc_id=? AND kind IN ('p', 'c') AND ok=1", b["id"]) if r["chat_id"] not in reads]
        if not rows:
            raise ApiError("Hamma o‘qigan — qayta yuboradigan odam yo‘q.")
        if b["reminded_at"] and b["reminded_at"] > (now_local() - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M"):
            raise ApiError("Qayta yuborish 3 soatda bir marta mumkin.")
        await db.execute("UPDATE broadcasts SET reminded_at=? WHERE id=?", now_s, b["id"])
        msg = bc_text(b["text"], b["author"] or "")

        async def go():
            for r in rows:
                m = await _bc_send_one(bot, r["chat_id"], msg, bc_keyboard(b["id"]))
                if m:
                    await db.execute("UPDATE bc_msgs SET message_id=? WHERE bc_id=? AND chat_id=?", m.message_id, b["id"], r["chat_id"])
                await asyncio.sleep(0.04)
        t = asyncio.create_task(go()); _bg_tasks.add(t); t.add_done_callback(_bg_tasks.discard)
        await audit(request, "bc_remind", "bc", b["id"], f"{b['text'][:60]} — {len(rows)} kishiga", None)
        return web.json_response({"ok": True, "count": len(rows)})
    if act == "recall":
        if b["status"] == "recalled":
            raise ApiError("Allaqachon o‘chirilgan.")
        await db.execute("UPDATE broadcasts SET status='recalled', recalled_at=? WHERE id=?", now_s, b["id"])
        rows = await db.fetch("SELECT chat_id, message_id, pinned FROM bc_msgs WHERE bc_id=? AND ok=1 AND message_id IS NOT NULL", b["id"])
        ok = fail = 0
        for r in rows:
            try:
                await bot.delete_message(r["chat_id"], r["message_id"])
                ok += 1
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after + 1)
                try:
                    await bot.delete_message(r["chat_id"], r["message_id"]); ok += 1
                except Exception:
                    fail += 1
            except Exception:
                fail += 1
            await asyncio.sleep(0.03)
        await audit(request, "bc_recall", "bc", b["id"], f"{b['text'][:60]} — {ok} ta o‘chirildi", None)
        return web.json_response({"ok": True, "deleted": ok, "failed": fail})
    raise ApiError("Noma’lum amal.")


async def bc_unread(user_id: int) -> list:
    since = (now_local() - timedelta(days=30)).strftime("%Y-%m-%d")
    rows = await db.fetch("SELECT b.id, b.text, b.author, b.created_at, b.send_at FROM broadcasts b JOIN bc_msgs m ON m.bc_id = b.id "
                          "WHERE m.chat_id=? AND m.kind IN ('p', 'c') AND m.ok=1 AND b.status='done' AND b.created_at >= ? "
                          "AND b.id NOT IN (SELECT bc_id FROM bc_reads WHERE user_id=?) ORDER BY b.id DESC LIMIT 3", user_id, since, user_id)
    return [{"id": -r["id"], "text": r["text"], "author": r["author"], "created_at": r["send_at"] or r["created_at"], "title": BC_TITLE} for r in rows]


async def bc_mark_read(bc_id: int, user_id: int) -> bool:
    if not await db.fetchrow("SELECT 1 AS x FROM bc_msgs WHERE bc_id=? AND chat_id=? AND kind IN ('p', 'c')", bc_id, user_id):
        return False
    await db.execute("INSERT INTO bc_reads(bc_id, user_id, read_at) VALUES(?, ?, ?) ON CONFLICT DO NOTHING", bc_id, user_id, now_local().strftime("%Y-%m-%d %H:%M"))
    return True


@router.callback_query(F.data.startswith("bc:"))
async def cb_bc_read(call: CallbackQuery):
    try:
        bc_id = int(call.data.split(":")[1])
        await bc_mark_read(bc_id, call.from_user.id)
        await call.answer("Rahmat! O‘qilgan deb belgilandi.")
        try:
            await call.message.edit_reply_markup(reply_markup=bc_keyboard(bc_id, True))
        except Exception:
            pass
    except Exception:
        logging.exception("E'lonni o'qildi deb belgilab bo'lmadi")
        await call.answer()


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


# ---------------------------- So'rovnomalar ----------------------------
# Koordinator ilovada savol va 2–6 javob variantini yozadi; ota-onalarga shaxsan tugmalar bilan boradi.
# Ota-ona bitta variantni tanlaydi (so'rovnoma yopilguncha fikrini o'zgartira oladi). Natija ilovada: foiz va kim nima tanlagani.
POLL_MAX_OPTIONS = 6


def poll_keyboard(poll_id: int, options: list, chosen=None, closed: bool = False) -> InlineKeyboardMarkup:
    if closed:
        return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔒 So‘rovnoma yakunlangan", callback_data="pv:x")]])
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text=("✅ " if chosen == i else "") + o[:60], callback_data=f"pv:{poll_id}:{i}")] for i, o in enumerate(options)])


async def poll_results(p: dict, parents: list, labels: dict) -> dict:
    options = json.loads(p["options"])
    votes = {r["user_id"]: r["option"] for r in await db.fetch("SELECT user_id, option FROM poll_votes WHERE poll_id=?", p["id"])}
    voted = [u for u in parents if u in votes]
    counts = [0] * len(options)
    who = [[] for _ in options]
    for u in voted:
        o = votes[u]
        if 0 <= o < len(options):
            counts[o] += 1
            who[o].append(labels.get(u, "Ota-ona"))
    n = len(voted)
    return {"id": p["id"], "question": p["question"], "author": p["author"], "created_at": p["created_at"],
            "closed": bool(p["closed"]), "total": len(parents), "voted": n,
            "options": [{"text": t, "count": counts[i], "pct": round(counts[i] * 100 / n) if n else 0, "who": sorted(who[i])}
                        for i, t in enumerate(options)],
            "not_voted": sorted(labels.get(u, "Ota-ona") for u in parents if u not in votes)}


async def api_polls_list(request: web.Request):
    gid = await _teacher_group(request, request.query.get("group_id"))
    parents = await group_parents(gid)
    labels = await parent_labels(gid, parents)
    return web.json_response({"items": [await poll_results(p, parents, labels) for p in
                                        await db.fetch("SELECT * FROM polls WHERE group_id=? ORDER BY id DESC LIMIT 20", gid)]})


async def api_polls_create(request: web.Request):
    body = await request.json()
    gid = await _teacher_group(request, body.get("group_id"))
    q = " ".join(str(body.get("question") or "").split())[:300]
    opts = [" ".join(str(o or "").split())[:60] for o in (body.get("options") or [])]
    opts = [o for o in opts if o]
    if len(q) < 3:
        raise ApiError("Savolni yozing.")
    if not 2 <= len(opts) <= POLL_MAX_OPTIONS:
        raise ApiError(f"Javob variantlari 2 tadan {POLL_MAX_OPTIONS} tagacha bo‘lsin.")
    if len({o.lower() for o in opts}) != len(opts):
        raise ApiError("Javob variantlari takrorlanmasin.")
    user = request["user"]
    who = uname(user)
    row = await db.insert_returning(
        "INSERT INTO polls(group_id, question, options, author, created_at) VALUES(?, ?, ?, ?, ?) RETURNING id",
        gid, q, json.dumps(opts, ensure_ascii=False), who, now_local().strftime("%Y-%m-%d %H:%M"))
    group = await db.get_group(gid)
    msg = (f"🗳 <b>So‘rovnoma — {esc(group['title'] if group else 'sinf')}</b>\n\n{esc(q)}\n\n"
           f"<i>Bitta javobni tanlang. {esc(who)} · {esc(SCHOOL_NAME)}</i>")
    sent = failed = 0
    for pid in await group_parents(gid):
        try:
            await request.app["bot"].send_message(pid, msg, reply_markup=poll_keyboard(row["id"], opts))
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)
    return web.json_response({"id": row["id"], "sent": sent, "failed": failed})


async def api_polls_close(request: web.Request):
    pid = _int(request.match_info["poll_id"])
    p = await db.fetchrow("SELECT group_id FROM polls WHERE id=?", pid)
    if not p:
        raise ApiError("So‘rovnoma topilmadi.", 404)
    await _teacher_group(request, p["group_id"])
    await db.execute("UPDATE polls SET closed=1 WHERE id=?", pid)
    return web.json_response({"ok": True})


@router.callback_query(F.data.startswith("pv:"))
async def cb_poll_vote(call: CallbackQuery):
    parts = call.data.split(":")
    if len(parts) != 3:
        await call.answer("So‘rovnoma yakunlangan.")
        return
    try:
        pid, opt = int(parts[1]), int(parts[2])
        p = await db.fetchrow("SELECT * FROM polls WHERE id=?", pid)
        if not p:
            await call.answer("So‘rovnoma topilmadi.", show_alert=True)
            return
        options = json.loads(p["options"])
        if p["closed"]:
            await call.answer("So‘rovnoma yakunlangan — ovoz qabul qilinmaydi.", show_alert=True)
            try:
                await call.message.edit_reply_markup(reply_markup=poll_keyboard(pid, options, closed=True))
            except TelegramBadRequest:
                pass
            return
        if call.from_user.id not in await group_parents(p["group_id"]) or not 0 <= opt < len(options):
            await call.answer("Bu so‘rovnoma sizning sinfingiz uchun emas.", show_alert=True)
            return
        await db.execute("INSERT INTO poll_votes(poll_id, user_id, option, voted_at) VALUES(?, ?, ?, ?) "
                         "ON CONFLICT(poll_id, user_id) DO UPDATE SET option=excluded.option, voted_at=excluded.voted_at",
                         pid, call.from_user.id, opt, now_local().strftime("%Y-%m-%d %H:%M"))
        await call.answer(f"Rahmat! Javobingiz: {options[opt][:150]}")
        try:
            await call.message.edit_reply_markup(reply_markup=poll_keyboard(pid, options, chosen=opt))
        except TelegramBadRequest:
            pass
    except Exception:
        logging.exception("Ovozni saqlab bo'lmadi")


# ---------------------------- Taklif va shikoyatlar ----------------------------
# Ota-ona: sinf koordinatoriga yoki maktab ma'muriyatiga (bosh koordinator); koordinator: ma'muriyatga.
# Turi: taklif / shikoyat / savol. Ma'muriyatga yozilganda ism yashirilishi mumkin (javob baribir bot orqali boradi).
# Qabul qiluvchiga bot xabar beradi; javob ilovada yoziladi va yuboruvchiga bot orqali boradi.
FB_KINDS = {"taklif": "💡 Taklif", "shikoyat": "⚠️ Shikoyat", "savol": "❓ Savol"}
FB_LATE_HOURS = 24
# Murojaat mavzusi (qanday muammo bilan kelgani) va holati (qanday hal qilingani)
FB_CATS = {"talim": "📚 Ta’lim, darslar", "tarbiya": "🤝 Tarbiya, intizom", "ovqat": "🍽 Ovqatlanish",
           "transport": "🚌 Transport", "tolov": "💳 To‘lov, moliya", "sogliq": "🩺 Sog‘liq, xavfsizlik",
           "bino": "🏫 Bino, jihozlar", "bot": "📱 Bot va ilova", "boshqa": "📝 Boshqa"}
FB_STATUS = {"open": "🆕 Yangi", "progress": "⏳ Jarayonda", "resolved": "✅ Hal qilindi", "unresolved": "❌ Hal qilinmadi"}


def _fb_status(r) -> str:
    st = (r.get("status") if hasattr(r, "get") else r["status"]) or ""
    if st in FB_STATUS:
        return st
    return "progress" if r["answer"] else "open"


def _fb_out(r: dict, viewer_can_see_name: bool = True) -> dict:
    hide = bool(r["anonymous"]) and not viewer_can_see_name
    return {"id": r["id"], "kind": r["kind"], "kind_title": FB_KINDS.get(r["kind"], r["kind"]), "from_role": r["from_role"],
            "to_role": r["to_role"], "group_id": r["group_id"], "group_title": r.get("group_title"),
            "user_name": "Ism yashirilgan" if hide else (r["user_name"] or "Ota-ona"), "anonymous": bool(r["anonymous"]),
            "text": r["text"], "created_at": r["created_at"], "answer": r["answer"], "answered_by": r["answered_by"],
            "answered_at": r["answered_at"], "late": _fb_late(r),
            "category": r.get("category"), "category_title": FB_CATS.get(r.get("category") or "", "—"),
            "status": _fb_status(r), "status_title": FB_STATUS[_fb_status(r)], "resolved_at": r.get("resolved_at")}


def _fb_late(r: dict) -> bool:
    try:
        created = datetime.strptime(r["created_at"], "%Y-%m-%d %H:%M")
        done = datetime.strptime(r["answered_at"], "%Y-%m-%d %H:%M") if r["answered_at"] else now_local().replace(tzinfo=None)
    except (TypeError, ValueError):
        return False
    return (done - created) > timedelta(hours=FB_LATE_HOURS)


async def api_feedback_send(request: web.Request):
    """{kind, to: "coord"|"admin", group_id?, text, anonymous?, as_role?: "parent"|"coord"}"""
    body = await request.json()
    user = request["user"]
    kind = str(body.get("kind") or "")
    if kind not in FB_KINDS:
        raise ApiError("Turini tanlang: taklif, shikoyat yoki savol.")
    text = str(body.get("text") or "").strip()[:2000]
    if len(text) < 5:
        raise ApiError("Matnni batafsilroq yozing.")
    to = "admin" if body.get("to") == "admin" else "coord"
    role = "coord" if body.get("as_role") == "coord" else "parent"
    gid = None
    if role == "coord":
        mine = [g["id"] for g in await teacher_groups(request.app["bot"], user.id)]
        if not mine:
            raise ApiError("Bu bo‘lim sinf koordinatorlari uchun.", 403)
        to = "admin"
        gid = _int(body["group_id"], "guruh") if body.get("group_id") else mine[0]
        if gid not in mine:
            gid = mine[0]
    else:
        linked = {g["id"] for g in await db.parent_groups(user.id)} | {k["group_id"] for k in await db.children_of(user.id)}
        if not linked:
            raise ApiError("Avval guruhdagi «Vazifalarni belgilash» tugmasi orqali sinfga ulaning.", 403)
        gid = _int(body.get("group_id"), "sinf") if body.get("group_id") else sorted(linked)[0]
        if gid not in linked:
            raise ApiError("Bu sinfga ulanmagansiz.", 403)
    anonymous = 1 if (body.get("anonymous") and to == "admin") else 0
    category = body.get("category") if body.get("category") in FB_CATS else None
    name = uname(user)[:80]
    await remember_user(user)
    row = await db.insert_returning(
        "INSERT INTO feedback(kind, from_role, user_id, user_name, group_id, to_role, text, anonymous, created_at, category, status) "
        "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open') RETURNING id",
        kind, role, user.id, name, gid, to, text, anonymous, now_local().strftime("%Y-%m-%d %H:%M"), category)
    g = await db.get_group(gid) if gid else None
    coord = await get_coordinator(gid) if (to == "coord" and gid) else None
    recipients = [coord["user_id"]] if coord else sorted(DIRECTOR_IDS)
    who = "Ism yashirilgan" if anonymous else esc(name or "Ota-ona")
    sender = "koordinator" if role == "coord" else "ota-ona"
    msg = (f"{FB_KINDS[kind]} — <b>{esc(g['title']) if g else 'maktab'}</b> ({sender}: {who})\n\n{esc(text)}\n\n"
           "Javob berish uchun ilovani oching.")
    kb = InlineKeyboardMarkup(inline_keyboard=[[app_button("💬 Javob berish")]]) if BASE_URL else None
    for uid in recipients:
        if uid == user.id:
            continue
        try:
            await request.app["bot"].send_message(uid, msg, reply_markup=kb)
        except Exception as e:
            logging.info("Murojaat xabari %s ga yetmadi: %s", uid, e)
    return web.json_response({"ok": True, "id": row["id"]})


async def api_feedback_mine(request: web.Request):
    rows = await db.fetch("SELECT f.*, g.title AS group_title FROM feedback f LEFT JOIN groups g ON g.chat_id = f.group_id "
                          "WHERE f.user_id=? ORDER BY f.id DESC LIMIT 30", request["user"].id)
    return web.json_response({"items": [_fb_out(r) for r in rows]})


async def api_feedback_inbox(request: web.Request):
    """scope=coord&group_id= — sinf koordinatoriga kelganlar; scope=admin — ma'muriyatga kelganlar
    (+ koordinatorlarga kelib, 24 soatdan ko'p javobsiz qolganlar)."""
    if request.query.get("scope") == "all":            # bosh koordinator: hamma sinflar kesimidan tashqari — umumiy ro'yxat
        _require_director(request)
        q, args = "SELECT f.*, g.title AS group_title FROM feedback f LEFT JOIN groups g ON g.chat_id = f.group_id WHERE 1=1", []
        if request.query.get("group_id"):
            q += " AND f.group_id=?"; args.append(_int(request.query.get("group_id"), "sinf"))
        if request.query.get("kind") in FB_KINDS:
            q += " AND f.kind=?"; args.append(request.query.get("kind"))
        if request.query.get("from") == "parent":
            q += " AND f.from_role='parent'"
        rows = await db.fetch(q + " ORDER BY f.id DESC LIMIT 400", *args)
        groups = sorted(({"id": g["chat_id"], "title": g["title"]} for g in await db.all_groups()), key=lambda g: title_key(g["title"]))
        return web.json_response({"items": [_fb_out(r, False) for r in rows], "late_coord": [], "can_answer": is_director(request["user"].id),
                                  "groups": groups, "kinds": FB_KINDS})
    if request.query.get("scope") == "admin":
        _require_director(request)
        rows = await db.fetch("SELECT f.*, g.title AS group_title FROM feedback f LEFT JOIN groups g ON g.chat_id = f.group_id "
                              "WHERE f.to_role='admin' ORDER BY (f.answer IS NULL) DESC, f.id DESC LIMIT 100")
        late = [r for r in await db.fetch(
            "SELECT f.*, g.title AS group_title FROM feedback f LEFT JOIN groups g ON g.chat_id = f.group_id "
            "WHERE f.to_role='coord' AND f.answer IS NULL ORDER BY f.id") if _fb_late(r)]
        return web.json_response({"items": [_fb_out(r, False) for r in rows], "late_coord": [_fb_out(r, False) for r in late],
                                  "can_answer": is_director(request["user"].id)})
    gid = await _teacher_group(request, request.query.get("group_id"))
    rows = await db.fetch("SELECT f.*, g.title AS group_title FROM feedback f LEFT JOIN groups g ON g.chat_id = f.group_id "
                          "WHERE f.to_role='coord' AND f.group_id=? ORDER BY (f.answer IS NULL) DESC, f.id DESC LIMIT 100", gid)
    can = any(g["id"] == gid for g in await teacher_groups(request.app["bot"], request["user"].id))
    return web.json_response({"items": [_fb_out(r, False) for r in rows], "can_answer": can})


async def api_feedback_answer(request: web.Request):
    fid = _int(request.match_info["fb_id"])
    r = await db.fetchrow("SELECT f.*, g.title AS group_title FROM feedback f LEFT JOIN groups g ON g.chat_id = f.group_id WHERE f.id=?", fid)
    if not r:
        raise ApiError("Murojaat topilmadi.", 404)
    uid = request["user"].id
    if r["to_role"] == "admin":
        if not is_director(uid):
            raise ApiError("Ma’muriyatga kelgan murojaatga faqat bosh koordinator javob beradi.", 403)
    else:
        if not any(g["id"] == r["group_id"] for g in await teacher_groups(request.app["bot"], uid)):
            raise ApiError("Bu murojaatga sinf koordinatori javob beradi.", 403)
    body = await request.json()
    text = str(body.get("text") or "").strip()[:2000]
    status = body.get("status") if body.get("status") in ("progress", "resolved", "unresolved") else None
    category = body.get("category") if body.get("category") in FB_CATS else None
    if len(text) < 2 and not (r["answer"] and (status or category)):
        raise ApiError("Javobni yozing — qanday hal qilinganini qisqacha tushuntiring.")
    user = request["user"]
    who = uname(user)[:80] or "Koordinator"
    stamp = now_local().strftime("%Y-%m-%d %H:%M")
    old_status = _fb_status(r)
    new_status = status or (old_status if old_status != "open" else "progress")
    if len(text) >= 2:
        await db.execute("UPDATE feedback SET answer=?, answered_by=?, answered_at=? WHERE id=?",
                         text, who, stamp if r["answer"] is None else r["answered_at"], fid)
    done = new_status in ("resolved", "unresolved")
    await db.execute("UPDATE feedback SET status=?, category=COALESCE(?, category), resolved_at=?, resolved_by=? WHERE id=?",
                     new_status, category, (r["resolved_at"] or stamp) if done and old_status == new_status else (stamp if done else None),
                     who if done else None, fid)
    status_line = {"resolved": "✅ Murojaatingiz hal qilindi.", "unresolved": "Afsuski, murojaatingizni hozircha hal qilib bo‘lmadi.",
                   "progress": "⏳ Murojaatingiz ko‘rib chiqilmoqda."}[new_status]
    if len(text) >= 2:
        msg = (f"💬 <b>Murojaatingizga javob</b>{' — ' + esc(r['group_title']) if r['group_title'] else ''}\n\n"
               f"<i>Siz: {esc(r['text'][:300])}</i>\n\n{esc(text)}\n\n{status_line}\n— {esc(who)}")
    elif new_status != old_status:
        msg = f"💬 <i>{esc(r['text'][:200])}</i>\n\n{status_line}\n— {esc(who)}"
    else:
        msg = None
    if msg:
        try:
            await request.app["bot"].send_message(r["user_id"], msg)
        except Exception as e:
            logging.info("Javob %s ga yetmadi: %s", r["user_id"], e)
    return web.json_response({"ok": True, "status": new_status})


async def feedback_report(period: str) -> dict:
    """Hisobot → Murojaatlar: holati (hal qilingan / jarayonda / hal qilinmagan / javobsiz), mavzular,
    turlar, sinf va koordinatorlar kesimi, o'rtacha javob vaqti va to'liq ro'yxat (muammo → qanday hal qilindi)."""
    start, f_end, label = await rep_range(period, "month")
    groups = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    _cr = await db.fetch("SELECT group_id, user_id, name FROM coordinators")
    coords = {r["group_id"]: r["name"] for r in _cr}
    cids = {r["group_id"]: r["user_id"] for r in _cr}          # ism ustiga bosilsa — Telegram lichkasi
    rows = [dict(r) for r in await db.fetch(
        "SELECT f.*, g.title AS group_title FROM feedback f LEFT JOIN groups g ON g.chat_id = f.group_id "
        "WHERE f.created_at >= ? AND f.created_at < ? ORDER BY f.id DESC", start.isoformat(), (f_end + timedelta(days=1)).isoformat())]
    st = {k: 0 for k in FB_STATUS}
    kinds = {k: 0 for k in FB_KINDS}
    cats = {k: {"total": 0, "resolved": 0} for k in FB_CATS}
    hours = []
    by_g: dict = {}
    for r in rows:
        s_ = _fb_status(r)
        st[s_] += 1
        if r["kind"] in kinds:
            kinds[r["kind"]] += 1
        c = r["category"] if r["category"] in FB_CATS else "boshqa"
        cats[c]["total"] += 1
        cats[c]["resolved"] += s_ == "resolved"
        if r["answered_at"]:
            try:
                hours.append((datetime.strptime(r["answered_at"], "%Y-%m-%d %H:%M") -
                              datetime.strptime(r["created_at"], "%Y-%m-%d %H:%M")).total_seconds() / 3600)
            except (TypeError, ValueError):
                pass
        if r["from_role"] == "parent" and r["group_id"] in groups:
            g = by_g.setdefault(r["group_id"], {"group_id": r["group_id"], "title": groups[r["group_id"]],
                                                "coordinator": coords.get(r["group_id"]), "coordinator_id": cids.get(r["group_id"]), "total": 0, **{k: 0 for k in FB_KINDS},
                                                **{k: 0 for k in FB_STATUS}, "late": 0})
            g["total"] += 1
            if r["kind"] in FB_KINDS:
                g[r["kind"]] += 1
            g[s_] += 1
            g["late"] += _fb_late(r)
    n = len(rows)
    pct = lambda a: round(100 * a / n) if n else None
    hours.sort()
    med = hours[len(hours) // 2] if hours else None
    people: dict = {}
    for g in by_g.values():
        p_ = people.setdefault(g["coordinator"] or "—", {"name": g["coordinator"] or "Koordinator yo‘q", "classes": [], "total": 0,
                                                         **{k: 0 for k in FB_KINDS}, **{k: 0 for k in FB_STATUS}, "late": 0})
        p_["classes"].append(g["title"])
        for k in ("total", "late", *FB_KINDS, *FB_STATUS):
            p_[k] += g[k]
    for p_ in people.values():
        p_["resolved_pct"] = round(100 * p_["resolved"] / p_["total"]) if p_["total"] else None
    return {"period": period, "label": label,
            "kpi": {"total": n, **st, "resolved_pct": pct(st["resolved"]), "answered": sum(1 for r in rows if r["answer"]),
                    "median_hours": round(med, 1) if med is not None else None, "late": sum(1 for r in rows if _fb_late(r)),
                    **{k: kinds[k] for k in FB_KINDS}},
            "status_titles": FB_STATUS, "kind_titles": FB_KINDS,
            "categories": sorted(({"key": k, "title": FB_CATS[k], **v} for k, v in cats.items() if v["total"]), key=lambda x: -x["total"]),
            "classes": sorted(by_g.values(), key=lambda x: (-x["total"], -x["shikoyat"], title_key(x["title"]))),
            "coordinators": sorted(people.values(), key=lambda x: (-x["total"], x["name"])),
            "items": [_fb_out(r, False) for r in rows[:200]]}


async def api_feedback_report(request: web.Request):
    _require_director(request)
    return web.json_response(await feedback_report(request.query.get("period", "month")))


async def feedback_by_group(since: str) -> list:
    """Sinflar (koordinatorlar) bo'yicha ota-onalardan tushgan murojaatlar: taklif / shikoyat / savol soni,
    javobsiz va kechikkanlari. Ko'pi tepada. Koordinatorlarning o'z murojaatlari bu yerga kirmaydi."""
    groups = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    _cr = await db.fetch("SELECT group_id, user_id, name FROM coordinators")
    coords = {r["group_id"]: r["name"] for r in _cr}
    cids = {r["group_id"]: r["user_id"] for r in _cr}          # ism ustiga bosilsa — Telegram lichkasi
    out: dict = {}
    for r in await db.fetch("SELECT group_id, kind, to_role, answer, answered_at, created_at FROM feedback "
                            "WHERE from_role='parent' AND created_at >= ?", since):
        if r["group_id"] not in groups:
            continue
        x = out.setdefault(r["group_id"], {"group_id": r["group_id"], "title": groups[r["group_id"]],
                                           "coordinator": coords.get(r["group_id"]), "coordinator_id": cids.get(r["group_id"]), "taklif": 0, "shikoyat": 0, "savol": 0,
                                           "total": 0, "to_admin": 0, "unanswered": 0, "late": 0})
        if r["kind"] in FB_KINDS:
            x[r["kind"]] += 1
        x["total"] += 1
        x["to_admin"] += r["to_role"] == "admin"
        x["unanswered"] += r["answer"] is None
        x["late"] += _fb_late(r)
    return sorted(out.values(), key=lambda x: (-x["total"], -x["shikoyat"], title_key(x["title"])))


async def api_feedback_stats(request: web.Request):
    """Bosh koordinator: qaysi sinf (koordinator) guruhidan qancha taklif, shikoyat, savol tushyapti."""
    _require_director(request)
    period = request.query.get("period", "month")
    t = now_local().date()
    since = (t.replace(day=1) if period == "month" else school_year_start(t)).isoformat()
    items = await feedback_by_group(since)
    return web.json_response({"period": period, "since": since, "items": items,
                              "totals": {k: sum(x[k] for x in items) for k in ("taklif", "shikoyat", "savol", "total", "unanswered")}})


async def feedback_unanswered(scope: str, group_ids=()) -> int:
    if scope == "admin":
        row = await db.fetchrow("SELECT COUNT(*) AS n FROM feedback WHERE to_role='admin' AND answer IS NULL")
        return row["n"]
    if not group_ids:
        return 0
    marks = ",".join("?" * len(group_ids))
    row = await db.fetchrow(f"SELECT COUNT(*) AS n FROM feedback WHERE to_role='coord' AND answer IS NULL AND group_id IN ({marks})",
                            *group_ids)
    return row["n"]


# ---------------------------- Seriya (ketma-ket kunlar) ----------------------------
# Dam olish kunlari seriyani uzmaydi (lekin sanalmaydi ham). Bugun hali yuborilmagan bo'lsa — seriya uzilmagan.
async def group_streaks(child_ids: list) -> dict:
    """{bola: joriy seriya} — shu o'quv yili ichida."""
    if not child_ids:
        return {}
    t = now_local().date()
    marks = ",".join("?" * len(child_ids))
    days: dict = {}
    for r in await db.fetch(f"SELECT child_id, day FROM reports WHERE child_id IN ({marks}) AND day >= ? "
                            f"AND submitted_at IS NOT NULL", *child_ids, school_year_start(t).isoformat()):
        days.setdefault(r["child_id"], set()).add(r["day"])
    return {cid: _streaks(days.get(cid, set()), t)[0] for cid in child_ids}


def _streaks(days: set, today_d) -> tuple:
    """(joriy seriya, eng uzun seriya)."""
    if not days:
        return 0, 0
    first = datetime.strptime(min(days), "%Y-%m-%d").date()
    best = run = 0
    d = first
    while d <= today_d:
        iso = d.isoformat()
        if iso in days:
            run += 1; best = max(best, run)
        elif holiday(iso):
            pass
        elif d < today_d:
            run = 0
        d += timedelta(days=1)
    return run, best


# ---------------------------- Koordinatorlar reytingi ----------------------------
# Ball (0–100) to'rt qismdan:
#   o'quvchilar faolligi 30% — sinf o'quvchilarining o'rtacha natijasi;
#   ota-onalar faolligi 25% — ulangan oilalar ulushi (40%) va ish kunlari topshirish ulushi (60%);
#   vazifalarni vaqtida bajarish 30% — davomat soat 9:30 gacha belgilangani, ro'yxat so'rovlari 48 soatda,
#       murojaatlarga 24 soatda javob;
#   sinf o'rni 15% — maktab reytingidagi joyi (1-o'rin — 100).
COORD_W = {"tasks": 30, "reading": 5, "students": 20, "parents": 15, "duties": 20, "place": 10}   # topshiriqlar 30%, o'zi kitob o'qishi 5%
ATT_DEADLINE = "09:30"       # koordinator davomatni shu vaqtgacha belgilashi kerak (reyting uchun)


ATT_WEEKDAYS = 5             # davomat dushanbadan jumagacha olinadi; shanba va yakshanba — olinmaydi


def att_off(d):
    """Shu kuni davomat olinmasa — sababi (shanba/yakshanba yoki dam olish kuni nomi), aks holda None."""
    d = datetime.strptime(d, "%Y-%m-%d").date() if isinstance(d, str) else d
    if d.weekday() >= ATT_WEEKDAYS:
        return WEEKDAYS_GEN[d.weekday()].capitalize()
    return holiday(d.isoformat())


def _school_days(gid: int, start, end) -> list:
    t = now_local().date()
    out, d = [], start
    while d <= min(end, t):
        if not att_off(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _gr_time(v):
    """weekly_grades.updated_at: "dd.mm.YYYY HH:MM" → datetime (yoki None)."""
    for f in ("%d.%m.%Y %H:%M", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(str(v or ""), f)
        except ValueError:
            continue
    return None


async def _ct_scores(start, end) -> dict:
    """Koordinator topshiriqlari bo'yicha ball (0–100): muddati shu davrga tushgan topshiriqlar — vaqtida bajarilgan 1,
    kech bajarilgan 0.5, muddati o'tib bajarilmagan 0; muddati hali kelmagan va bajarilmagani hisobga kirmaydi."""
    now_s = now_local().strftime("%Y-%m-%d %H:%M")
    a, b = start.isoformat(), (end + timedelta(days=1)).isoformat()
    decay_h = max(1, (await rate_cfg())["rules"].get("t_decay_h", 72))
    out: dict = {}
    for r in await db.fetch("SELECT t.due_at, u.user_id, u.status, u.done_at, u.approved_at FROM coord_tasks t JOIN coord_task_users u ON u.task_id = t.id "
                            "WHERE t.due_at >= ? AND t.due_at < ?", a, b):
        x = out.setdefault(r["user_id"], {"total": 0, "done": 0, "late": 0, "missed": 0, "open": 0, "credit": 0.0, "review": 0, "tcredit": 0.0, "late_h": 0.0})
        if r["status"] == "done" and not r["approved_at"]:
            x["review"] += 1
            if now_s > r["due_at"]:
                x["total"] += 1                           # tasdiq kutilmoqda — hali ball yo'q
            else:
                x["open"] += 1
        elif r["status"] == "done":
            x["total"] += 1
            if (r["done_at"] or "") <= r["due_at"]:
                x["done"] += 1; x["credit"] += 1; x["tcredit"] += 1
            else:
                x["late"] += 1; x["credit"] += 0.5
                try:
                    h = (datetime.strptime(r["done_at"], "%Y-%m-%d %H:%M") - datetime.strptime(r["due_at"], "%Y-%m-%d %H:%M")).total_seconds() / 3600
                except (TypeError, ValueError):
                    h = decay_h
                x["late_h"] += h
                x["tcredit"] += max(0.0, 1 - h / decay_h)          # qancha kech — shuncha kam
        elif now_s > r["due_at"]:
            x["total"] += 1; x["missed"] += 1
        else:
            x["open"] += 1
    for x in out.values():
        x["score"] = round(100 * x["credit"] / x["total"]) if x["total"] else 100
    return out


async def _duty_extra(gid: int, ids: list, start, end) -> tuple:
    """Vaqtida bajarish — qo'shimcha qismlar (0..1): «Bu hafta so'rang» tekshiruvi, insho mavzusi, insho va xulq baholari
    (vaqtida — dushanba 12:00 gacha — to'liq, kech — yarim). Natija: (parts, detail)."""
    kind = gkind(gid)
    today_d = now_local().date()
    parts, det = [], {}
    weeks = []
    w = week_start(start)
    while w <= end:
        if start <= w + timedelta(days=6) <= end and w + timedelta(days=6) < today_d:
            weeks.append(w)
        w += timedelta(days=7)
    # 1) «Bu hafta so'rang»: o'tgan hafta kitob o'qiganlardan 3 tasi — so'ralgan (bildi/bilmadi) bo'lsa hisob
    need = got = 0
    for w in weeks:
        wp = w - timedelta(days=7)                  # tekshiruv shu hafta davomida o'tgan haftani so'raydi
        mk = ",".join("?" * len(ids))
        readers = await db.fetchrow(f"SELECT COUNT(DISTINCT child_id) AS n FROM book_log WHERE child_id IN ({mk}) AND day BETWEEN ? AND ? AND pages > 0",
                                    *ids, wp.isoformat(), (wp + timedelta(days=6)).isoformat())
        n = min(3, (readers or {}).get("n") or 0)
        if not n:
            continue
        need += n
        r = await db.fetchrow("SELECT COUNT(*) AS n FROM spot_checks WHERE group_id=? AND week=? AND result IN ('ok', 'bad')", gid, wp.isoformat())
        got += min(n, (r or {}).get("n") or 0)
    if need:
        parts.append(got / need)
    det.update({"spot_done": got, "spot_need": need})
    W_ = weekly_items(kind)
    # 2) insho mavzusi har hafta joylanganmi (sinfga yoki butun maktabga)
    if "insho" in W_ and weeks:
        have = {r["week"] for r in await db.fetch("SELECT week FROM essay_topics WHERE (group_id=? OR group_id IS NULL) AND week >= ? AND week <= ?",
                                                    gid, weeks[0].isoformat(), weeks[-1].isoformat())}
        e_ok = sum(1 for w in weeks if w.isoformat() in have)
        parts.append(e_ok / len(weeks))
        det.update({"essay_weeks": e_ok, "weeks": len(weeks)})
    # 3) insho va xulq baholari: har bola uchun, vaqtida (keyingi dushanba 12:00 gacha)
    for item in W_:
        need_i, credit, late = 0, 0.0, 0
        for w in weeks:
            rows = {r["child_id"]: r for r in await db.fetch(
                f"SELECT child_id, {item} AS v, updated_at FROM weekly_grades WHERE week=? AND child_id IN ({','.join('?' * len(ids))})",
                w.isoformat(), *ids)}
            dl = datetime.combine(w + timedelta(days=7), datetime.min.time()).replace(hour=12)
            for cid in ids:
                need_i += 1
                r = rows.get(cid)
                if not r or r["v"] is None:
                    continue
                t_ = _gr_time(r["updated_at"])
                if t_ and t_ <= dl:
                    credit += 1
                else:
                    credit += 0.5; late += 1
        if need_i:
            parts.append(credit / need_i)
            det.update({f"{item}_ok": round(credit, 1), f"{item}_need": need_i, f"{item}_late": late})
    return parts, det


# ---------------------------- 📖 Koordinatorning o'z kitobxonligi: kuniga 20 bet (o'quvchilardagidek) ----------------------------
# Har koordinatorga alohida "kitobxon" yozuvi: children (group_id=0) + child_parents — shuning uchun o'quvchilar uchun
# qilingan hamma narsa (javon, «Qaysi betga yetdi», 10 daqiqa qulf, xulosa, iqtibos, test, sertifikat) unga ham ishlaydi.
# group_id=0 sinf emas: maktab va sinf hisob-kitoblariga kirmaydi, ota-ona sifatida ko'rinmaydi.
READER_GID = 0
COORD_READ_NORM = 20


# ---------------------------- Oila boti bilan umumiy kitob javoni ----------------------------
# Ikkala botda ham bor odam (oila botining FAMILY_IDS ro'yxatida) uchun kitob javoni bitta —
# oila botidagisi. Maktabdagi «Mening kitoblarim», «Ustozlar nima o'qiyapti» va kitobxonlik bali shu javondan hisoblanadi.
# Oila boti ulanmagan bo'lsa (token yo'q) — hammasi avvalgidek maktab bazasida.
def fam_mod(uid=None):
    import sys
    m = sys.modules.get("family")
    try:
        if not m or not getattr(m, "TOKEN", "") or not (m.db.pg or m.db.lite):
            return None
        if uid is not None and int(uid) not in m.FAMILY_IDS:      # o'z javoni/ish ro'yxati bor — er-xotin (Menejer emas)
            return None
    except Exception:
        return None
    return m


class _FamReq(dict):
    """Oila boti API funksiyalarini maktab ilovasidan chaqirish uchun soddalashtirilgan so'rov."""
    def __init__(self, app, uid, query=None, method="POST"):
        super().__init__(uid=uid)
        self.app, self.query, self.method, self.path, self.path_qs = app, query or {}, method, "", ""


async def fam_call(request, fn_name: str, body=None, query=None):
    m = fam_mod(request["user"].id)
    if not m:
        raise ApiError("Oila boti ulanmagan.", 404)
    fn = getattr(getattr(m, fn_name), "inner")
    try:
        return await fn(_FamReq(request.app, request["user"].id, query, "POST" if body is not None else "GET"), body or {})
    except m.FamError as e:
        raise ApiError(str(e), e.status, e.data)


async def fam_daily(m, uid, a=None, b=None) -> dict:
    """{kun: o'qilgan betlar} — oila botidagi javondan."""
    d = await m.book_daily(uid)
    return {k: v for k, v in d.items() if (a is None or k >= a.isoformat()) and (b is None or k <= b.isoformat())}


async def fam_merge(m, uid):
    """Bir marta: maktabdagi «Mening kitoblarim» javonini oila botidagi javonga ko'chiradi (bor kitoblar takrorlanmaydi).
    Maktabdagi yozuvlar o'chirilmaydi — zaxira sifatida qoladi."""
    key = f"fam_merged:{uid}"
    if await db.fetchrow("SELECT 1 AS x FROM settings WHERE key=?", key):
        return 0
    ch = await reader_child(uid, create=False)
    n = 0
    if ch:
        now_s = now_local().strftime("%Y-%m-%d %H:%M")
        for b in await db.fetch("SELECT * FROM books WHERE child_id=? ORDER BY id", ch["id"]):
            if await m.book_dupes(uid, b["title"], b["author"] or None):
                continue
            logs = await db.fetch("SELECT day, SUM(pages) AS p FROM book_log WHERE child_id=? AND book_id=? GROUP BY day ORDER BY day", ch["id"], b["id"])
            cur = int(b["current"] or 0)
            pages = int(b["pages"] or 0) or None
            st = "done" if b["finished"] else ("want" if b["status"] == "want" else "reading")
            if st == "done" and pages:
                cur = max(cur, pages)
            start = max(0, cur - sum(int(r["p"] or 0) for r in logs))
            if st == "reading" and not pages:
                pages = max(cur, 1) if cur else None
                if not pages:
                    st = "want"
            bid = await m.db.insert("INSERT INTO books(user_id, title, author, pages, current, start_page, status, started, due, finished, created_at, rating, summary) "
                                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id", uid, b["title"], b["author"], pages, cur if st != "want" else 0,
                                    start if st != "want" else 0, st, (b["started"] or "")[:10] or None if st != "want" else None, b["due"] if st == "reading" else None,
                                    (b["finished"] or "")[:10] or None, now_s, b["rating"],
                                    ((await db.fetchrow("SELECT text FROM book_summary WHERE book_id=?", b["id"])) or {}).get("text"))
            pg = start
            for r in logs:
                pg += int(r["p"] or 0)
                await m.db.execute("INSERT INTO book_log(book_id, day, page) VALUES(?, ?, ?) ON CONFLICT(book_id, day) DO UPDATE SET page=excluded.page",
                                   bid, r["day"], pg)
            for q in await db.fetch("SELECT text, page, created_at FROM book_quotes WHERE book_id=? ORDER BY id", b["id"]):
                await m.db.execute("INSERT INTO book_quotes(book_id, text, page, created_at) VALUES(?, ?, ?, ?)", bid, q["text"], q["page"], q["created_at"])
            n += 1
    await db.execute("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO NOTHING", key, json.dumps({"at": now_local().isoformat(timespec="seconds"), "books": n}))
    if n:
        logging.info("Umumiy javon: %s ning %s ta kitobi oila botiga ko'chirildi", uid, n)
    return n


async def api_my_fbook(request: web.Request):
    """Umumiy javon amallari (oila botidagi kitob funksiyalari): POST {..} — kitob; POST {notes: {...}} — xulosa/iqtibos; GET ?notes=id."""
    if request.method == "GET":
        return web.json_response(await fam_call(request, "f_book_notes", None, {"id": request.query.get("notes") or "0"}))
    body = await request.json()
    if isinstance(body.get("notes"), dict):
        return web.json_response(await fam_call(request, "f_book_notes_save", body["notes"]))
    body.pop("user", None)
    res = await fam_call(request, "f_book", body)
    _rating_cache.clear()
    return web.json_response(res)


async def reader_child(uid: int, create: bool = True):
    r = await db.fetchrow("SELECT c.* FROM children c JOIN child_parents cp ON cp.child_id = c.id WHERE cp.user_id=? AND c.group_id=0", uid)
    if r or not create:
        return r
    c = await db.fetchrow("SELECT name FROM coordinators WHERE user_id=? ORDER BY group_id LIMIT 1", uid)
    vw = VIEWERS.get(uid) if is_viewer(uid) else None
    row = await db.add_child(uid, READER_GID, NAMES.get(uid) or (c["name"] if c else None) or (vw["name"] if vw and vw["name"] else None)
                             or ("Bosh koordinator" if is_director(uid) else (vw["role"] or "Rahbariyat") if vw else "Koordinator"))
    return await db.fetchrow("SELECT * FROM children WHERE id=?", row["id"])


async def _read_since() -> "date":
    """Koordinator kitobxonligi hisobi shu kundan (birinchi ishga tushgan kun) — oldingi kunlar ball tushirmaydi."""
    r = await db.fetchrow("SELECT value FROM settings WHERE key='coord_read_since'")
    if r:
        return datetime.strptime(json.loads(r["value"]), "%Y-%m-%d").date()
    t = now_local().date()
    await db.execute("INSERT INTO settings(key, value) VALUES('coord_read_since', ?) ON CONFLICT(key) DO NOTHING", json.dumps(t.isoformat()))
    return t


async def coord_reading(start, end, extra=()) -> dict:
    """{uid: {"score", "avg", "days", "full_days", "pages"}} — har kun min(1, bet/20) o'rtachasi (dam olish kunlarisiz)."""
    since = await _read_since()
    a, b = max(start, since), min(end, now_local().date())
    out: dict = {}
    for c in await db.fetch("SELECT DISTINCT user_id FROM coordinators"):
        out[c["user_id"]] = {"score": 100, "avg": 0, "days": 0, "full_days": 0, "pages": 0}
    for u in extra:                     # direktor/kuzatuvchi — o'z sahifasi uchun (reytingga kirmaydi)
        out.setdefault(u, {"score": 100, "avg": 0, "days": 0, "full_days": 0, "pages": 0})
    if a > b:
        return out
    days_all = [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]
    days_all = [d for d in days_all if not holiday(d)]
    days = days_all
    rows = await db.fetch("SELECT cp.user_id, l.day, SUM(l.pages) AS p FROM book_log l JOIN children c ON c.id = l.child_id "
                          "JOIN child_parents cp ON cp.child_id = c.id WHERE c.group_id=0 AND l.day BETWEEN ? AND ? GROUP BY cp.user_id, l.day",
                          a.isoformat(), b.isoformat())
    per: dict = {}
    for r in rows:
        per.setdefault(r["user_id"], {})[r["day"]] = int(r["p"] or 0)
    for uid in out:
        fm = fam_mod(uid)
        if fm:
            per[uid] = await fam_daily(fm, uid, a, b)
    t_iso = now_local().date().isoformat()
    for uid, x in out.items():
        pm = per.get(uid, {})
        days = [d for d in days_all if d != t_iso or pm.get(d, 0) >= COORD_READ_NORM]      # bugun — kun tugamaguncha hisobga kirmaydi (me'yor bajarilsa — kiradi)
        n = len(days)
        x["days"] = n
        x["pages"] = sum(pm.get(d, 0) for d in days)
        x["full_days"] = sum(1 for d in days if pm.get(d, 0) >= COORD_READ_NORM)
        x["avg"] = round(x["pages"] / n, 1) if n else 0
        x["score"] = round(100 * sum(min(1, pm.get(d, 0) / COORD_READ_NORM) for d in days) / n) if n else 100
    return out


async def api_my_reading(request: web.Request):
    """Koordinator: o'z kitob javoni uchun child_id (birinchi marta — yaratiladi) va kunlik 20 bet holati."""
    uid = request["user"].id
    if not (is_director(uid) or is_viewer(uid) or await db.fetchrow("SELECT 1 AS x FROM coordinators WHERE user_id=?", uid)):
        raise ApiError("Bu bo‘lim koordinatorlar uchun.", 403)
    t = now_local().date()
    since = await _read_since()
    fm = fam_mod(uid)
    if fm:                                  # umumiy javon — oila botidagi
        await fam_merge(fm, uid)
        ch = {"id": None, "name": NAMES.get(uid) or fm.member_name(uid)}
        log = await fam_daily(fm, uid, t - timedelta(days=29))
        log = {k: v for k, v in log.items() if k <= t.isoformat()}
    else:
        ch = await reader_child(uid)
        log = {r["day"]: int(r["p"] or 0) for r in await db.fetch("SELECT day, SUM(pages) AS p FROM book_log WHERE child_id=? AND day >= ? GROUP BY day",
                                                                   ch["id"], (t - timedelta(days=29)).isoformat())}
    days = [{"day": (t - timedelta(days=i)).isoformat(), "pages": log.get((t - timedelta(days=i)).isoformat(), 0),
             "holiday": bool(holiday((t - timedelta(days=i)).isoformat())), "before": (t - timedelta(days=i)) < since} for i in range(13, -1, -1)]
    streak, d = 0, t if log.get(t.isoformat(), 0) >= COORD_READ_NORM else t - timedelta(days=1)
    while log.get(d.isoformat(), 0) >= COORD_READ_NORM or (holiday(d.isoformat()) and d >= since):
        if holiday(d.isoformat()) and log.get(d.isoformat(), 0) < COORD_READ_NORM:
            d -= timedelta(days=1); continue
        streak += 1
        d -= timedelta(days=1)
    m = (await coord_reading(t.replace(day=1), t, extra=(uid,))).get(uid, {})
    rated = bool(await db.fetchrow("SELECT 1 AS x FROM coordinators WHERE user_id=?", uid))
    extra = {"family": True, "shelf": await fm.books_of(uid)} if fm else {}
    return web.json_response({**extra, "rated": rated, "child_id": ch["id"], "name": ch["name"], "norm": COORD_READ_NORM, "today": log.get(t.isoformat(), 0),
                              "days": days, "streak": streak, "month": m, "weight": (await rate_cfg())["points"]["self_read"]})


async def _staff_shelf(cid, t, m0, ys):
    """Maktabdagi «kitobxon» javoni: (o'qilayotganlar, shu o'quv yilida tugatilganlar, bugungi bet, oylik bet/kun)."""
    reading = [{"title": b["title"], "author": b["author"] or "", "pages": b["pages"], "current": b["current"] or 0,
                "pct": round(100 * (b["current"] or 0) / b["pages"]) if b["pages"] else None}
               for b in await db.fetch(f"SELECT title, author, pages, current FROM books WHERE child_id=? AND finished IS NULL AND {BK_READING} ORDER BY id", cid)]
    fin = await db.fetch("SELECT title, author, finished FROM books WHERE child_id=? AND finished >= ? ORDER BY finished DESC", cid, ys)
    pt = await db.fetchrow("SELECT COALESCE(SUM(pages), 0) AS s FROM book_log WHERE child_id=? AND day=?", cid, t.isoformat())
    pm = await db.fetchrow("SELECT COALESCE(SUM(pages), 0) AS s, COUNT(DISTINCT day) AS d FROM book_log WHERE child_id=? AND day >= ?", cid, m0)
    return reading, fin, pt, pm


async def api_staff_reading(request: web.Request):
    """Ustozlar nima o'qiyapti: bosh koordinator va koordinatorlar javoni — hamma (ota-onalar ham) ko'radi."""
    uid = request["user"].id
    if not (await db.children_of(uid) or await teacher_groups(request.app["bot"], uid) or is_viewer(uid)):
        raise ApiError("Bu bo‘lim maktab ota-onalari va xodimlari uchun.", 403)
    groups = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    cls: dict = {}
    for r in await db.fetch("SELECT group_id, user_id FROM coordinators"):
        if r["group_id"] in groups:
            cls.setdefault(r["user_id"], []).append(groups[r["group_id"]])
    t = now_local().date()
    m0, ys = t.replace(day=1).isoformat(), school_year_start(t).isoformat()
    out = []
    readers = [dict(r) for r in await db.fetch("SELECT c.id, c.name, cp.user_id FROM children c JOIN child_parents cp ON cp.child_id = c.id WHERE c.group_id=0")]
    seen = {r["user_id"] for r in readers}
    for u in [*DIRECTOR_IDS, *cls, *VIEWERS]:                 # umumiy javondagilar maktabda «kitobxon» yozuvi ochmagan bo'lishi mumkin
        if u not in seen and fam_mod(u):
            readers.append({"id": None, "name": NAMES.get(u) or fam_mod(u).member_name(u), "user_id": u}); seen.add(u)
    for ch in readers:
        u = ch["user_id"]
        if not (is_director(u) or u in cls or is_viewer(u)):
            continue
        fm = fam_mod(u)
        if fm:                                                  # umumiy javon (oila botida); 🔒 shaxsiy kitob nomi ko'rinmaydi
            sh = await fm.books_of(u)
            hide = lambda b: {"title": "🔒 Shaxsiy kitob", "author": ""} if b.get("private") else {"title": b["title"], "author": b["author"] or ""}
            reading = [{**hide(b), "pages": b["pages"], "current": b["current"] or 0, "pct": round(100 * (b["current"] or 0) / b["pages"]) if b["pages"] else None}
                       for b in sh["reading"]]
            fin = [{**hide(b), "finished": b["finished"]} for b in sh["done"] if (b["finished"] or "") >= ys]
            dl = await fam_daily(fm, u, t.replace(day=1), t)
            pt, pm = {"s": dl.get(t.isoformat(), 0)}, {"s": sum(dl.values()), "d": sum(1 for v in dl.values() if v)}
        else:
            reading, fin, pt, pm = await _staff_shelf(ch["id"], t, m0, ys)
        if not reading and not fin and not int(pm["s"] or 0):
            continue
        role = "Bosh koordinator" if is_director(u) else "Koordinator" if u in cls else (VIEWERS[u]["role"] or "Rahbariyat")
        out.append({"name": NAMES.get(u) or ch["name"], "role": role, "classes": sorted(cls.get(u, []), key=title_key), "reading": reading,
                    "today": int(pt["s"] or 0), "month_pages": int(pm["s"] or 0), "month_days": int(pm["d"] or 0),
                    "finished": len(fin), "last": [{"title": f["title"], "author": f["author"] or ""} for f in fin[:3]], "director": is_director(u),
                    "lead": is_viewer(u) and u not in cls})
    out.sort(key=lambda x: (not x["director"], not x["lead"], -x["month_pages"], x["name"]))
    return web.json_response({"items": out, "norm": COORD_READ_NORM, "month": UZ_MONTHS_GEN[t.month]})


async def contest_bonus(start, end) -> dict:
    """Musobaqalarda o'quvchilari yutganlar: shu davrda yakunlangan har musobaqa — sinf 1-o'rin +5, 2-o'rin +3, 3-o'rin +2;
    o'quvchisi maktab bo'yicha eng faol 3 talikda bo'lsa — har biri uchun +1. {uid: {"points", "items": [...]}}"""
    coords: dict = {}
    for c in await db.fetch("SELECT group_id, user_id FROM coordinators"):
        coords.setdefault(c["group_id"], c["user_id"])
    t = today()
    out: dict = {}
    for c in await db.fetch("SELECT * FROM contests WHERE end_day >= ? AND end_day <= ?", start.isoformat(), end.isoformat()):
        if _contest_state(dict(c)) != "done" and c["end_day"] >= t:
            continue
        o = await contest_out(dict(c), 0)
        best: dict = {}
        for r in o["classes"]:
            u = coords.get(r["group_id"])
            if u and r["place"] <= 3 and r["pct"]:
                best[u] = min(best.get(u, 9), r["place"])
        for u, pl in best.items():
            x = out.setdefault(u, {"points": 0, "items": []})
            pts = {1: 5, 2: 3, 3: 2}[pl]
            x["points"] += pts
            x["items"].append({"contest": c["title"], "what": f"sinf {pl}-o‘rin", "points": pts})
        kid_g = {k["id"]: k["group_id"] for k in await db.fetch("SELECT id, group_id FROM children WHERE group_id != 0")}
        for i, p_ in enumerate(o["top"][:3]):
            u = coords.get(kid_g.get(p_["id"]))
            if u:
                x = out.setdefault(u, {"points": 0, "items": []})
                x["points"] += 1
                x["items"].append({"contest": c["title"], "what": f"{p_['name']} — {i + 1}-o‘rin", "points": 1})
    return out


# ---------------------------- 👔 Koordinatorlar reytingi: 16 mezon (ballarni bosh koordinator o'zgartiradi) ----------------------------
# Har mezon 0..1 ulush beradi; ball = mezon balli × ulush. Mezon shu davrda qo'llanmasa (masalan, musobaqa bo'lmagan,
# 0-sinfda insho yo'q) — hisobga kirmaydi va umumiy ball 100 ga keltiriladi. Bir necha sinfi bor koordinator uchun
# sinf mezonlari sinflari bo'yicha o'rtacha (har sinf teng).
RATE_CRIT = [   # (kalit, nomi, sukut bo'yicha ball, qayerdan)
    ("t_done", "Bosh koordinator topshiriqlarini bajarish", 5, "self"),
    ("t_time", "Topshiriqlarni vaqtida bajarish", 5, "self"),
    ("submit", "O‘quvchilar kunlik vazifani topshirishi", 15, "class"),
    ("kread", "O‘quvchilar kitob o‘qishi", 10, "class"),
    ("kother", "Qolgan kunlik vazifalar to‘liq bajarilishi", 5, "class"),
    ("insho", "Insho baholarini qo‘yish", 5, "class"),
    ("insho_t", "Insho baholarini vaqtida qo‘yish", 5, "class"),
    ("xulq", "Xulq baholarini qo‘yish", 5, "class"),
    ("xulq_t", "Xulq baholarini vaqtida qo‘yish", 5, "class"),
    ("att", "Davomatni to‘liq kiritish", 5, "class"),
    ("att_t", "Davomatni vaqtida kiritish", 5, "class"),
    ("place", "Sinf maktab o‘rtachasidan yuqori", 5, "class"),
    ("self_read", "O‘zi kunlik kitob o‘qishi", 10, "self"),
    ("nolate", "Kechikkan o‘quvchi yo‘qligi", 5, "class"),
    ("c_avg", "Musobaqada maktab o‘rtachasidan yuqori", 5, "class"),
    ("c_place", "Musobaqadagi o‘rni", 5, "class"),
]
RATE_RULES = {"att_deadline": "09:30", "grade_days": 2, "read_norm": 10, "c_pts": [5, 4, 3, 1],
              "t_decay_h": 72, "g_decay_d": 7, "att_decay_m": 120}      # kechikish shu vaqtga yetsa — 0 ball (oraliqda — kamayib boradi)
COORD_PARTS = {k: t for k, t, _p, _s in RATE_CRIT}
_rate_cfg: dict = {}


async def rate_cfg(fresh: bool = False) -> dict:
    """{"points": {kalit: ball}, "rules": {...}} — bosh koordinator o'zgartirgan bo'lsa, settings'dan."""
    if _rate_cfg and not fresh:
        return _rate_cfg
    r = await db.fetchrow("SELECT value FROM settings WHERE key='rate_cfg'")
    raw = json.loads(r["value"]) if r else {}
    pts = {k: p for k, _t, p, _s in RATE_CRIT}
    for k, v in (raw.get("points") or {}).items():
        if k in pts:
            try:
                pts[k] = max(0, min(50, float(v)))
            except (TypeError, ValueError):
                pass
    rules = dict(RATE_RULES)
    for k, v in (raw.get("rules") or {}).items():
        if k in rules:
            rules[k] = v
    cp = rules.get("c_pts") or RATE_RULES["c_pts"]
    try:
        cp = [max(0, float(x)) for x in cp][:4]
        cp += RATE_RULES["c_pts"][len(cp):]
    except (TypeError, ValueError):
        cp = list(RATE_RULES["c_pts"])
    rules["c_pts"] = cp
    pts["c_place"] = cp[0]
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(rules["att_deadline"])):
        rules["att_deadline"] = RATE_RULES["att_deadline"]
    try:
        rules["grade_days"] = max(0, min(14, int(rules["grade_days"])))
        rules["read_norm"] = max(1, min(200, int(rules["read_norm"])))
    except (TypeError, ValueError):
        rules["grade_days"], rules["read_norm"] = RATE_RULES["grade_days"], RATE_RULES["read_norm"]
    for k, lo, hi in (("t_decay_h", 1, 720), ("g_decay_d", 1, 60), ("att_decay_m", 5, 600)):
        try:
            rules[k] = max(lo, min(hi, int(rules.get(k, RATE_RULES[k]))))
        except (TypeError, ValueError):
            rules[k] = RATE_RULES[k]
    _rate_cfg.clear()
    _rate_cfg.update({"points": pts, "rules": rules})
    return _rate_cfg


def _frac(a, b):
    return (a / b) if b else None


async def _contest_rows(start, end) -> list:
    """Shu davrda yakunlangan musobaqalar: [(nomi, {group_id: {"pct", "place"}}, maktab o'rtachasi)]."""
    t = today()
    out = []
    for c in await db.fetch("SELECT * FROM contests WHERE end_day >= ? AND end_day <= ?", start.isoformat(), end.isoformat()):
        if _contest_state(dict(c)) != "done" and c["end_day"] >= t:
            continue
        o = await contest_out(dict(c), 0)
        rows = {r["group_id"]: {"pct": r["pct"], "place": r["place"]} for r in o["classes"]}
        if not rows:
            continue
        avg = sum(r["pct"] for r in rows.values()) / len(rows)
        out.append((c["title"], rows, avg))
    return out


async def coord_rating(period: str = "month", rng=None) -> dict:
    start, end, work, label = rng or await period_range(period if period in ("week", "month") else "month")
    cfg = await rate_cfg()
    PTS, RU = cfg["points"], cfg["rules"]
    now = now_local()
    today_d = now.date()
    groups = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    coords = {r["group_id"]: r for r in await db.fetch("SELECT * FROM coordinators") if r["group_id"] in groups}
    kids = [dict(c) for c in await db.fetch("SELECT id, group_id FROM children") if c["group_id"] in groups]
    linked = {r["child_id"] for r in await db.fetch("SELECT DISTINCT child_id FROM child_parents")}
    by_g: dict = {}
    for k in kids:
        by_g.setdefault(k["group_id"], []).append(k["id"])
    first = {r["group_id"]: r["d"] for r in await db.fetch(
        "SELECT c.group_id, MIN(r.day) AS d FROM reports r JOIN children c ON c.id = r.child_id "
        "WHERE r.submitted_at IS NOT NULL GROUP BY c.group_id")}
    gstart = {gid: max(start, datetime.strptime(first[gid], "%Y-%m-%d").date()) if first.get(gid) else start for gid in by_g}
    scores = {}
    for st_ in sorted(set(gstart.values())):
        same = [k for k in kids if gstart[k["group_id"]] == st_]
        scores.update(await period_scores(same, st_, end) if st_ <= end else {k["id"]: {"pct": 0, "submitted": 0} for k in same})
    # kunlik hisobotlar (bugun — topshirish muddati tugagach)
    rep_last = today_d if now.hour >= DEADLINE_HOUR else today_d - timedelta(days=1)
    reps: dict = {}
    for r in await db.fetch("SELECT child_id, day, tasks, pages FROM reports WHERE day BETWEEN ? AND ? AND submitted_at IS NOT NULL",
                            start.isoformat(), end.isoformat()):
        reps[(r["child_id"], r["day"])] = r
    # davomat (bo'lim ishga tushgan kundan)
    row0 = await db.fetchrow("SELECT MIN(day) AS d FROM attendance")
    att_since = max(start, datetime.strptime(row0["d"], "%Y-%m-%d").date()) if row0 and row0["d"] else None
    att_last = today_d if now.strftime("%H:%M") > RU["att_deadline"] else today_d - timedelta(days=1)
    lates = {(r["group_id"], r["day"]) for r in await db.fetch("SELECT group_id, day FROM late_marks WHERE late=1 AND day BETWEEN ? AND ?",
                                                                  start.isoformat(), end.isoformat())}
    # insho / xulq — hafta tugaganidan keyin grade_days kun ichida
    gr = {}
    for r in await db.fetch("SELECT * FROM weekly_grades WHERE week BETWEEN ? AND ?", (week_start(start) - timedelta(days=7)).isoformat(), end.isoformat()):
        gr[(r["child_id"], r["week"])] = dict(r)
    contests = await _contest_rows(start, end)
    book_i = BOOK_TASK_INDEX

    def day_list(a, b):
        out, d = [], a
        while d <= b:
            if not att_off(d):
                out.append(d.isoformat())
            d += timedelta(days=1)
        return out

    items = []
    for gid, title in groups.items():
        ids = by_g.get(gid, [])
        if not ids:
            continue
        kind = gkind(gid)
        F, info = {}, {}
        n = len(ids)
        # 3–5: kunlik vazifalar
        rd = day_list(gstart[gid], min(end, rep_last))
        if rd:
            sub = pages_f = 0.0
            o_done = o_pos = 0
            mask = task_mask(kind)
            oth = [i for i in range(len(TASKS)) if mask[i] and i != book_i]
            for cid in ids:
                for d in rd:
                    r = reps.get((cid, d))
                    o_pos += len(oth)
                    if not r:
                        continue
                    sub += 1
                    pages_f += min(1, (r["pages"] or 0) / RU["read_norm"])
                    try:
                        t_ = [bool(x) for x in json.loads(r["tasks"])]
                    except Exception:
                        t_ = []
                    o_done += sum(1 for i in oth if i < len(t_) and t_[i])
            F["submit"] = sub / (n * len(rd))
            F["kread"] = pages_f / (n * len(rd)) if book_i is not None and mask[book_i] else None
            F["kother"] = _frac(o_done, o_pos)
            info["submit"] = f"{int(sub)}/{n * len(rd)} kunlik hisobot ({len(rd)} kun)"
            if F["kread"] is not None:
                tot_p = sum((reps.get((c, d)) or {"pages": 0})["pages"] or 0 for c in ids for d in rd)
                info["kread"] = f"o‘rtacha {round(tot_p / (n * len(rd)), 1)} bet/kun (me’yor {RU['read_norm']})"
            info["kother"] = f"{o_done}/{o_pos} vazifa bajarildi" if o_pos else ""
        else:
            F["submit"] = F["kread"] = F["kother"] = None
        # 6–9: insho va xulq
        weeks, w = [], week_start(start)
        while w <= end:
            if start <= w + timedelta(days=6) <= min(end, today_d):
                weeks.append(w)
            w += timedelta(days=7)
        for it in ("insho", "xulq"):
            if it == "insho" and kind == "zero" or not weeks:
                F[it] = F[it + "_t"] = None
                continue
            need = put = ontime = 0
            tcred = 0.0
            for w in weeks:
                dl = datetime.combine(w + timedelta(days=6 + RU["grade_days"]), datetime.max.time()).replace(microsecond=0)
                passed = now.replace(tzinfo=None) > dl
                for cid in ids:
                    g_ = gr.get((cid, w.isoformat()))
                    has = bool(g_ and g_.get(it) is not None)
                    if not has and not passed:
                        continue                         # muddat hali tugamagan — kutamiz
                    need += 1
                    if has:
                        put += 1
                        at = g_.get(f"{it}_at")
                        t_ = datetime.strptime(at, "%Y-%m-%d %H:%M") if at else _gr_time(g_.get("updated_at"))
                        if t_ and t_ <= dl:
                            ontime += 1; tcred += 1
                        elif t_:
                            tcred += max(0.0, 1 - (t_ - dl).total_seconds() / 86400 / RU["g_decay_d"])
            F[it], F[it + "_t"] = _frac(put, need), _frac(tcred, need)
            info[it] = f"{put}/{need} baho" if need else ""
            info[it + "_t"] = f"{ontime}/{need} vaqtida (hafta tugagach {RU['grade_days']} kun ichida), kechikkani kamaytirilgan ball bilan" if need else ""
        # 10–11, 14: davomat va kechikish
        ad = day_list(att_since, min(end, att_last)) if att_since else []
        if ad:
            marks = {r["day"]: (int(r["n"]), r["t"]) for r in await db.fetch(
                "SELECT day, COUNT(*) AS n, MIN(updated_at) AS t FROM attendance WHERE group_id=? AND day BETWEEN ? AND ? GROUP BY day",
                gid, ad[0], ad[-1])}
            full = sum(1 for d in ad if d in marks and marks[d][0] >= n)
            ont, acred = 0, 0.0
            dh, dm = map(int, RU["att_deadline"].split(":"))
            for d in ad:
                t_ = str((marks.get(d) or (0, ""))[1] or "").replace("T", " ")
                if not t_:
                    continue
                try:
                    tm = datetime.strptime(t_[:16], "%Y-%m-%d %H:%M")
                except ValueError:
                    continue
                late_m = (tm - datetime.strptime(d, "%Y-%m-%d").replace(hour=dh, minute=dm)).total_seconds() / 60
                if late_m <= 0:
                    ont += 1; acred += 1
                else:
                    acred += max(0.0, 1 - late_m / RU["att_decay_m"])
            F["att"], F["att_t"] = full / len(ad), acred / len(ad)
            info["att"] = f"{full}/{len(ad)} kun to‘liq"
            info["att_t"] = f"{ont}/{len(ad)} kun {RU['att_deadline']} gacha (kechikkani — kamaytirilgan ball)"
            lt = sum(1 for d in ad if (gid, d) in lates)
            F["nolate"] = 1 - lt / len(ad)
            info["nolate"] = f"{lt} kun kechikkan bor" if lt else "kechikish qayd etilmagan"
        else:
            F["att"] = F["att_t"] = F["nolate"] = None
        # 15–16: musobaqalar
        cs = [(t_, rows[gid], avg) for t_, rows, avg in contests if gid in rows]
        if cs:
            F["c_avg"] = sum((1.0 if r["pct"] >= avg else (r["pct"] / avg if avg else 0)) for _t, r, avg in cs) / len(cs)
            cp = RU["c_pts"]
            pts = [(cp[r["place"] - 1] if r["place"] <= 3 else cp[3]) if r["pct"] > 0 else 0 for _t, r, _a in cs]
            F["c_place"] = (sum(pts) / len(pts)) / cp[0] if cp[0] else None
            info["c_avg"] = ", ".join(f"«{t_}»: {r['pct']}% (o‘rtacha {round(avg)}%)" for t_, r, avg in cs)
            info["c_place"] = ", ".join(f"«{t_}»: {r['place']}-o‘rin" if r["pct"] > 0 else f"«{t_}»: qatnashmadi" for t_, r, _a in cs)
        else:
            F["c_avg"] = F["c_place"] = None
        students = round(sum(scores[i]["pct"] for i in ids) / n)
        c = coords.get(gid)
        items.append({"group_id": gid, "title": title, "coordinator": ({"id": c["user_id"], "name": c["name"]} if c else None),
                      "children": n, "linked": sum(1 for i in ids if i in linked), "students": students, "F": F, "info": info})
    # 12: sinf natijasi maktab o'rtachasidan yuqori
    ranked = sorted(items, key=lambda x: -x["students"])
    avg_s = sum(x["students"] for x in items) / len(items) if items else 0
    for i, x in enumerate(ranked):
        x["class_place"] = i + 1
        x["F"]["place"] = (1.0 if x["students"] >= avg_s else (x["students"] / avg_s if avg_s else 0)) if len(items) > 1 else None
        x["info"]["place"] = f"sinf natijasi {x['students']}% · maktab o‘rtachasi {round(avg_s)}% · {i + 1}/{len(items)}-o‘rin"
    # shaxsiy mezonlar
    cts = await _ct_scores(start, end)
    crd = await coord_reading(start, end)
    class_keys = [k for k, _t, _p, src in RATE_CRIT if src == "class"]

    def total(F):
        earned = possible = 0.0
        for k, _t, _p, _s in RATE_CRIT:
            if F.get(k) is None:
                continue
            earned += PTS[k] * F[k]
            possible += PTS[k]
        return (round(100 * earned / possible) if possible else 0), round(earned, 1), possible
    for x in items:
        x["score"] = total(x["F"])[0]
    items.sort(key=lambda x: title_key(x["title"]))
    people: dict = {}
    for x in items:
        if x["coordinator"]:
            people.setdefault(x["coordinator"]["id"], {"coordinator": x["coordinator"], "classes": []})["classes"].append(x)
    out = []
    for uid, p_ in people.items():
        cl = p_["classes"]
        F, info = {}, {}
        for k in class_keys:
            vals = [x["F"][k] for x in cl if x["F"].get(k) is not None]
            F[k] = sum(vals) / len(vals) if vals else None
            info[k] = " | ".join(f"{x['title']}: {x['info'][k]}" if len(cl) > 1 else x["info"][k] for x in cl if x["info"].get(k))
        tk = cts.get(uid) or {"total": 0, "done": 0, "late": 0, "missed": 0, "open": 0, "review": 0}
        F["t_done"] = _frac(tk["done"] + tk["late"], tk["total"])
        F["t_time"] = _frac(tk.get("tcredit", tk["done"]), tk["total"])
        info["t_done"] = f"{tk['done'] + tk['late']}/{tk['total']} tasdiqlangan" + (f", {tk['review']} tasdiq kutmoqda" if tk.get("review") else "") if tk["total"] else "muddati kelgan topshiriq yo‘q"
        info["t_time"] = (f"{tk['done']}/{tk['total']} vaqtida" + (f", {tk['late']} tasi kech (o‘rtacha {round(tk['late_h'] / tk['late'])} soat)" if tk["late"] else "")) if tk["total"] else ""
        rdx = crd.get(uid) or {"score": 100, "avg": 0, "days": 0, "full_days": 0}
        F["self_read"] = rdx["score"] / 100 if rdx["days"] else None
        info["self_read"] = f"o‘rtacha {rdx['avg']} bet/kun · {rdx['full_days']}/{rdx['days']} kun {COORD_READ_NORM}+" if rdx["days"] else ""
        score, earned, possible = total(F)
        crit = {k: {"f": (round(F[k], 3) if F.get(k) is not None else None), "max": PTS[k],
                    "pts": (round(PTS[k] * F[k], 1) if F.get(k) is not None else None), "info": info.get(k, "")} for k, _t, _p, _s in RATE_CRIT}
        row = {"coordinator": p_["coordinator"], "children": sum(x["children"] for x in cl), "linked": sum(x["linked"] for x in cl),
               "classes": [{"group_id": x["group_id"], "title": x["title"], "children": x["children"], "score": x["score"],
                            "students": x["students"], "class_place": x["class_place"]} for x in cl],
               "best_place": min(x["class_place"] for x in cl), "score": score, "earned": earned, "possible": possible, "crit": crit,
               "detail": {"t_total": tk["total"], "t_done": tk["done"], "t_late": tk["late"], "t_missed": tk["missed"], "t_review": tk.get("review", 0)}}
        for k in COORD_PARTS:
            row[k] = round(100 * F[k]) if F.get(k) is not None else None
        out.append(row)
    out.sort(key=lambda x: (-x["score"], x["coordinator"]["name"] or ""))
    for i, x in enumerate(out):
        x["rank"] = i + 1
    for x in items:
        x["crit"] = {k: (round(v, 3) if v is not None else None) for k, v in x.pop("F").items()}
        x.pop("info", None)
    return {"label": label, "period": period, "weights": PTS, "rules": RU, "classes": len(items), "items": out, "groups": items,
            "crit": [{"key": k, "title": t, "points": PTS[k], "src": s_} for k, t, _p, s_ in RATE_CRIT],
            "unassigned": [{"group_id": x["group_id"], "title": x["title"]} for x in items if not x["coordinator"]]}


COORD_BANDS = [("A’lo", 85, 100), ("Yaxshi", 70, 84), ("O‘rta", 50, 69), ("Past", 0, 49)]
_rating_cache: dict = {}


async def coord_rating_pro(period: str = "month", fresh: bool = True) -> dict:
    """Koordinatorlar reytingi + professional statistika: o'tgan davr bilan solishtirish (ball va o'rin o'zgarishi),
    o'rtacha/mediana, taqsimot, ko'rsatkichlar bo'yicha maktab o'rtachasi va yetakchilar, har kimning kuchli/zaif tomoni.
    Koordinatorlar uchun natija 2 daqiqa keshlanadi (bazaga ortiqcha yuk tushmasin); bosh koordinator har doim yangisini oladi."""
    qn = quarter_key(period)
    if qn:
        period = f"q{qn}"
    rr = parse_range(period) if is_range(period) else None
    period = period if rr or qn or period in ("week", "month") else "month"
    hit = _rating_cache.get(period)
    if not fresh and hit and time.time() - hit[0] < 120:
        return hit[1]
    if qn:                       # chorak: oldingi chorak bilan solishtiriladi (1-chorak — o'tgan shunday uzunlikdagi davr)
        start, end, lbl = quarter_bounds(qn)
        cur = await coord_rating(period, rng=(start, end, work_days(start, end), lbl))
        if qn > 1:
            ps, pe, _l = quarter_bounds(qn - 1)
            prev_label = f"{qn - 1}-chorak"
        else:
            pe = start - timedelta(days=1); ps = pe - timedelta(days=(end - start).days); prev_label = "oldingi shunday davr"
    elif rr:                     # istalgan oraliq: o'tgan shunday uzunlikdagi davr bilan solishtiriladi
        start, end = rr
        cur = await coord_rating(period, rng=(start, end, work_days(start, end), range_label(start, end)))
        span = (end - start).days
        pe = start - timedelta(days=1)
        ps = pe - timedelta(days=span)
        prev_label = "oldingi shunday davr"
    else:
        cur = await coord_rating(period)
        start, end, _w, _l = await period_range(period)
        span = (end - start).days
        ps = start - timedelta(days=7) if period == "week" else (start - timedelta(days=1)).replace(day=1)
        pe = min(ps + timedelta(days=span), start - timedelta(days=1))
        prev_label = "o‘tgan hafta" if period == "week" else "o‘tgan oy"
    prev = await coord_rating(period, rng=(ps, pe, work_days(ps, pe), prev_label))
    pmap = {x["coordinator"]["id"]: x for x in prev["items"]}
    items = cur["items"]
    n = len(items)
    def _avg(k):
        vs = [x[k] for x in items if x.get(k) is not None]
        return round(sum(vs) / len(vs)) if vs else None
    avg = {k: _avg(k) for k in list(COORD_PARTS) + ["score"]}
    lead = {}
    for k in COORD_PARTS:
        vs = [x[k] for x in items if x.get(k) is not None]
        if vs:
            top = max(vs)
            lead[k] = {"value": top, "names": [x["coordinator"]["name"] for x in items if x.get(k) == top][:3]}
    for i, x in enumerate(items):
        p_ = pmap.get(x["coordinator"]["id"])
        x["prev_score"] = p_["score"] if p_ else None
        x["delta"] = x["score"] - p_["score"] if p_ else None
        x["prev_rank"] = p_["rank"] if p_ else None
        x["rank_change"] = p_["rank"] - x["rank"] if p_ else None
        x["parts_delta"] = {k: (x[k] - p_[k]) if x.get(k) is not None and p_.get(k) is not None else None for k in COORD_PARTS} if p_ else None
        x["gap_up"] = (items[i - 1]["score"] - x["score"]) if i else None
        x["percentile"] = round(100 * (n - x["rank"]) / (n - 1)) if n > 1 else 100
        diff = {k: x[k] - avg[k] for k in COORD_PARTS if x.get(k) is not None and avg.get(k) is not None}
        # kuchli/zaif tomon — ball og'irligi bilan (yo'qotilgan ball eng ko'p bo'lgan mezon — o'sish nuqtasi)
        loss = {k: (100 - x[k]) * x["crit"][k]["max"] for k in COORD_PARTS if x.get(k) is not None}
        best_k = max(diff, key=lambda k: diff[k]) if diff else None
        worst_k = max(loss, key=lambda k: loss[k]) if loss and max(loss.values()) > 0 else None
        x["strong"] = {"key": best_k, "title": COORD_PARTS[best_k], "diff": diff[best_k]} if best_k and diff[best_k] > 0 else None
        x["weak"] = {"key": worst_k, "title": COORD_PARTS[worst_k], "diff": diff.get(worst_k, 0), "lost": round(loss[worst_k] / 100, 1)} if worst_k else None
        x["unlinked"] = x["children"] - x["linked"]
    scores = [x["score"] for x in items]
    deltas = [x["delta"] for x in items if x["delta"] is not None]
    prev_avg = round(sum(x["score"] for x in prev["items"]) / len(prev["items"])) if prev["items"] else None
    cur["pro"] = {
        "avg": avg, "median": _median(scores), "min": min(scores) if scores else None, "max": max(scores) if scores else None,
        "bands": [{"title": t, "from": lo, "to": hi, "n": sum(1 for v in scores if lo <= v <= hi)} for t, lo, hi in COORD_BANDS],
        "leaders": lead, "parts": COORD_PARTS, "prev_label": prev_label, "prev_avg": prev_avg,
        "delta": (avg["score"] - prev_avg) if (prev_avg is not None and avg["score"] is not None and deltas) else None,
        "up": sum(1 for v in deltas if v > 0), "down": sum(1 for v in deltas if v < 0),
        "classes_total": cur["classes"], "children": sum(x["children"] for x in items),
        "linked_pct": percent(sum(x["linked"] for x in items), sum(x["children"] for x in items)) if items else None,
    }
    _rating_cache[period] = (time.time(), cur)
    return cur


def _rating_for(d: dict, uid: int, full: bool) -> dict:
    """Bosh koordinator — hammasi. Koordinator — reyting ro'yxati va umumiy statistika, lekin boshqalarning
    batafsil ko'rsatkichlari (murojaatlar, kechikishlar) faqat o'ziniki ko'rinadi."""
    import copy
    out = copy.deepcopy(d)
    for x in out["items"]:
        x["me"] = x["coordinator"]["id"] == uid
        if not full and not x["me"]:
            x.pop("detail", None)
            x["coordinator"] = {"name": x["coordinator"]["name"]}
            for c_ in (x.get("crit") or {}).values():
                c_["info"] = ""
    if not full:
        out.pop("groups", None)
    out["mine"] = next((x for x in out["items"] if x["me"]), None)
    return out


# ---------------------------- Davomat statistikasi (bosh koordinator, Hisobot) ----------------------------
WD_SHORT = ["Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya"]


async def attendance_stats(period: str) -> dict:
    """Butun maktab: davomat foizi, sababli/sababsiz, belgilash intizomi, kunlik dinamika, hafta kunlari,
    sinflar jadvali, ko'p qoldirganlar va koordinatorlar intizomi."""
    start, end, label = await rep_range(period, "week")
    groups = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    coords = {r["group_id"]: r for r in await db.fetch("SELECT group_id, user_id, name FROM coordinators") if r["group_id"] in groups}
    kids = {}
    for c in await db.fetch("SELECT id, name, group_id FROM children"):
        if c["group_id"] in groups:
            kids[c["id"]] = c
    size: dict = {}
    for c in kids.values():
        size[c["group_id"]] = size.get(c["group_id"], 0) + 1
    rows = [r for r in await db.fetch("SELECT child_id, day, group_id, status, updated_at FROM attendance WHERE day BETWEEN ? AND ?",
                                      start.isoformat(), end.isoformat()) if r["group_id"] in groups and not att_off(r["day"])]
    today_iso = now_local().date().isoformat()
    now_hm = now_local().strftime("%H:%M")
    tot = {"present": 0, "excused": 0, "unexcused": 0}
    by_g: dict = {}
    by_day: dict = {}
    by_wd = [{"present": 0, "absent": 0} for _ in range(7)]
    by_kid: dict = {}
    first_mark: dict = {}
    for r in rows:
        st = r["status"] if r["status"] in tot else "present"
        tot[st] += 1
        g = by_g.setdefault(r["group_id"], {"present": 0, "excused": 0, "unexcused": 0})
        g[st] += 1
        d = by_day.setdefault(r["day"], {"present": 0, "excused": 0, "unexcused": 0})
        d[st] += 1
        wd = datetime.strptime(r["day"], "%Y-%m-%d").weekday()
        by_wd[wd]["present" if st == "present" else "absent"] += 1
        if st != "present":
            k = by_kid.setdefault(r["child_id"], {"excused": 0, "unexcused": 0})
            k[st] += 1
        key = (r["group_id"], r["day"])
        u = str(r["updated_at"] or "")
        if key not in first_mark or (u and u < first_mark[key]):
            first_mark[key] = u
    pct = lambda a, b: round(100 * a / b) if b else None
    # davomat bo'limi ishga tushgan kundan oldingi kunlar "belgilanmagan" deb sanalmaydi
    row = await db.fetchrow("SELECT MIN(day) AS d FROM attendance")
    since = max(start, datetime.strptime(row["d"], "%Y-%m-%d").date()) if row and row["d"] else None
    classes = []
    due_total = marked_total = ontime_total = 0
    for gid, title in groups.items():
        if not size.get(gid):
            continue
        sdays = _school_days(gid, since, end) if since else []
        # bugungi kun muddat (9:30) o'tmagan bo'lsa — hali "kerak" hisoblanmaydi
        due = [d for d in sdays if d < today_iso or (d == today_iso and now_hm > ATT_DEADLINE)]
        marked = [d for d in sdays if (gid, d) in first_mark]
        ontime = [d for d in marked if first_mark[(gid, d)][:10] == d and first_mark[(gid, d)][11:16] <= ATT_DEADLINE
                  and len(first_mark[(gid, d)]) >= 16]
        g = by_g.get(gid, {"present": 0, "excused": 0, "unexcused": 0})
        n = g["present"] + g["excused"] + g["unexcused"]
        due_total += len(due); marked_total += len([d for d in marked if d in due]); ontime_total += len([d for d in ontime if d in due])
        c = coords.get(gid)
        classes.append({"group_id": gid, "title": title, "children": size[gid], "coordinator": c["name"] if c else None, "coordinator_id": c["user_id"] if c else None,
                        "rate": pct(g["present"], n), "excused": g["excused"], "unexcused": g["unexcused"],
                        "days_due": len(due), "days_marked": len([d for d in marked if d in due]),
                        "coverage": pct(len([d for d in marked if d in due]), len(due)),
                        "ontime": pct(len([d for d in ontime if d in due]), len(due)),
                        "today_marked": (gid, today_iso) in first_mark})
    classes.sort(key=lambda x: (x["rate"] is None, -(x["rate"] or 0), title_key(x["title"])))
    n_all = sum(tot.values())
    days = []
    d = start
    while d <= end:
        iso = d.isoformat()
        x = by_day.get(iso)
        if x and not att_off(iso):
            m = sum(x.values())
            days.append({"day": iso, "label": f"{d.day}.{d.month:02d}", "wd": WD_SHORT[d.weekday()], "rate": pct(x["present"], m),
                         "excused": x["excused"], "unexcused": x["unexcused"], "marked": m})
        d += timedelta(days=1)
    weekdays = [{"wd": WD_SHORT[i], "rate": pct(v["present"], v["present"] + v["absent"]), "n": v["present"] + v["absent"]}
                for i, v in enumerate(by_wd) if v["present"] + v["absent"]]
    top = sorted(({"id": cid, "name": kids[cid]["name"], "group": groups[kids[cid]["group_id"]], **v,
                   "total": v["excused"] + v["unexcused"]} for cid, v in by_kid.items() if cid in kids),
                 key=lambda x: (-x["unexcused"], -x["total"], x["name"]))[:15]
    # koordinatorlar intizomi (odam bo'yicha, barcha sinflari)
    disc: dict = {}
    for x in classes:
        c = coords.get(x["group_id"])
        if not c:
            continue
        p_ = disc.setdefault(c["user_id"], {"name": c["name"], "classes": [], "due": 0, "marked": 0, "ontime": 0})
        p_["classes"].append(x["title"])
        p_["due"] += x["days_due"]; p_["marked"] += x["days_marked"]
        p_["ontime"] += round((x["ontime"] or 0) * x["days_due"] / 100)
    discipline = sorted(({"name": v["name"], "classes": sorted(v["classes"], key=title_key), "coverage": pct(v["marked"], v["due"]),
                          "ontime": pct(v["ontime"], v["due"]), "missed": v["due"] - v["marked"]} for v in disc.values()),
                        key=lambda x: (-(x["ontime"] or 0), -(x["coverage"] or 0), x["name"] or ""))
    return {"period": period, "label": label, "deadline": ATT_DEADLINE,
            "kpi": {"rate": pct(tot["present"], n_all), "present": tot["present"], "excused": tot["excused"],
                    "unexcused": tot["unexcused"], "records": n_all,
                    "unexcused_share": pct(tot["unexcused"], tot["excused"] + tot["unexcused"]),
                    "coverage": pct(marked_total, due_total), "ontime": pct(ontime_total, due_total),
                    "classes": len(classes), "children": sum(size.values()),
                    "today_unmarked": [x["title"] for x in sorted(classes, key=lambda x: title_key(x["title"])) if not x["today_marked"]]
                    if start <= now_local().date() <= end and not att_off(now_local().date()) else [],
                    "today_off": att_off(now_local().date())},
            "days": days, "weekdays": weekdays, "classes": classes, "top": top, "discipline": discipline}



# ---------------------------- Kitobxonlik statistikasi (bosh koordinator, Hisobot) ----------------------------
async def reading_stats(period: str, _raw: dict = None) -> dict:
    """Butun maktab: o'qilgan betlar, o'quvchi boshiga o'rtacha, kitobxonlar ulushi, tugatilgan kitoblar,
    kunlik dinamika, sinflar jadvali, eng faol kitobxonlar va eng ko'p o'qilayotgan kitoblar."""
    t = now_local().date()
    start, end, label = await rep_range(period, "week")
    groups = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    _cr = await db.fetch("SELECT group_id, user_id, name FROM coordinators")
    coords = {r["group_id"]: r["name"] for r in _cr}
    cids = {r["group_id"]: r["user_id"] for r in _cr}          # ism ustiga bosilsa — Telegram lichkasi
    kids = {c["id"]: c for c in await db.fetch("SELECT id, name, group_id FROM children") if c["group_id"] in groups}
    size: dict = {}
    for c in kids.values():
        size[c["group_id"]] = size.get(c["group_id"], 0) + 1
    reps = [r for r in await db.fetch("SELECT child_id, day, pages FROM reports WHERE day BETWEEN ? AND ? AND submitted_at IS NOT NULL",
                                      start.isoformat(), end.isoformat()) if r["child_id"] in kids]
    # o'tgan shunday davr (solishtirish uchun)
    span = (end - start).days + 1
    p_end, p_start = start - timedelta(days=1), start - timedelta(days=span)
    prev_pages = sum((r["pages"] or 0) for r in await db.fetch(
        "SELECT child_id, pages FROM reports WHERE day BETWEEN ? AND ? AND submitted_at IS NOT NULL",
        p_start.isoformat(), p_end.isoformat()) if r["child_id"] in kids) if period != "year" else None
    pages_kid: dict = {}
    days_kid: dict = {}
    by_day: dict = {}
    for r in reps:
        pg_ = r["pages"] or 0
        if pg_ <= 0:
            continue
        pages_kid[r["child_id"]] = pages_kid.get(r["child_id"], 0) + pg_
        days_kid[r["child_id"]] = days_kid.get(r["child_id"], 0) + 1
        by_day[r["day"]] = by_day.get(r["day"], 0) + pg_
    finished = [b for b in await db.fetch("SELECT child_id, title, author, started, finished FROM books WHERE finished BETWEEN ? AND ?",
                                          start.isoformat(), end.isoformat()) if b["child_id"] in kids]
    reading_now = [b for b in await db.fetch(f"SELECT child_id, title, author FROM books WHERE finished IS NULL AND {BK_READING}") if b["child_id"] in kids]
    fin_kid: dict = {}
    for b in finished:
        fin_kid[b["child_id"]] = fin_kid.get(b["child_id"], 0) + 1
    total = sum(pages_kid.values())
    readers = len(pages_kid)
    n_days = max(1, len({r["day"] for r in reps}))
    pct = lambda a, b: round(100 * a / b) if b else None
    classes = []
    for gid, title in groups.items():
        if not size.get(gid):
            continue
        ids = [k for k, c in kids.items() if c["group_id"] == gid]
        pg_ = sum(pages_kid.get(i, 0) for i in ids)
        rd = sum(1 for i in ids if i in pages_kid)
        classes.append({"group_id": gid, "title": title, "coordinator": coords.get(gid), "coordinator_id": cids.get(gid), "children": len(ids),
                        "pages": pg_, "per_child": round(pg_ / len(ids)), "readers": rd, "readers_pct": pct(rd, len(ids)),
                        "finished": sum(fin_kid.get(i, 0) for i in ids)})
    classes.sort(key=lambda x: (-x["per_child"], -x["pages"], title_key(x["title"])))
    for i, x in enumerate(classes, 1):
        x["place"] = i
    days = []
    d = start
    while d <= end:
        iso = d.isoformat()
        days.append({"day": iso, "label": f"{d.day}.{d.month:02d}", "wd": WD_SHORT[d.weekday()], "pages": by_day.get(iso, 0),
                     "holiday": bool(holiday(iso))})
        d += timedelta(days=1)
    if len(days) > 45:          # o'quv yili — haftalarga yig'iladi
        wk: dict = {}
        for x in days:
            ws = week_start(datetime.strptime(x["day"], "%Y-%m-%d").date())
            w = wk.setdefault(ws, {"day": ws.isoformat(), "label": f"{ws.day}.{ws.month:02d}", "wd": "hafta", "pages": 0, "holiday": False})
            w["pages"] += x["pages"]
        days = list(wk.values())
    top = sorted(({"id": cid, "name": kids[cid]["name"], "group": groups[kids[cid]["group_id"]], "pages": pg_,
                   "days": days_kid.get(cid, 0), "finished": fin_kid.get(cid, 0)} for cid, pg_ in pages_kid.items()),
                 key=lambda x: (-x["pages"], -x["finished"], x["name"]))[:15]
    pop: dict = {}
    cat = await book_catalog()                   # imlo xatolari bilan yozilganlar bitta kitobga yig'iladi
    for b in finished + reading_now:
        ct, ca = canon_of(cat, b["title"], b["author"])
        x = pop.setdefault(_bk_key(ct), {"title": ct, "author": ca or "", "readers": 0, "finished": 0})
        x["readers"] += 1
    for b in finished:
        pop[_bk_key(canon_of(cat, b["title"], b["author"])[0])]["finished"] += 1
    popular = sorted(pop.values(), key=lambda x: (-x["readers"], -x["finished"], x["title"]))[:10]
    recent = [{"title": b["title"], "author": b["author"] or "", "name": kids[b["child_id"]]["name"],
               "group": groups[kids[b["child_id"]]["group_id"]], "finished": b["finished"]}
              for b in sorted(finished, key=lambda b: b["finished"], reverse=True)[:10]]
    n_kids = sum(size.values())
    if _raw is not None:               # ota-ona hisoboti uchun: har bir bolaning betlari
        _raw.update({"pages": pages_kid, "days": days_kid, "finished": fin_kid, "kids": kids})
    return {"period": period, "label": label,
            "kpi": {"pages": total, "prev_pages": prev_pages,
                    "delta": (pct(total - prev_pages, prev_pages) if prev_pages else None),
                    "per_child": round(total / n_kids) if n_kids else 0,
                    "per_reader_day": round(total / sum(days_kid.values())) if days_kid else 0,
                    "readers": readers, "children": n_kids, "readers_pct": pct(readers, n_kids),
                    "finished": len(finished), "reading_now": len(reading_now), "days": n_days, "classes": len(classes)},
            "days": days, "classes": classes, "top": top, "popular": popular, "recent": recent}


async def api_reading_child(request: web.Request):
    """Ota-ona: maktab kitobxonlik hisoboti + o'z farzandining o'rni (sinfda va maktabda)."""
    child = await _own_child(request, request.query.get("child_id"))
    period = request.query.get("period", "week")
    raw: dict = {}
    d = await reading_stats(period if period in ("day", "week", "month", "year") or quarter_key(period) is not None else "week", raw)
    cid, gid = child["id"], child["group_id"]
    pages = raw["pages"]
    rank = lambda ids: (1 + sum(1 for i in ids if pages.get(i, 0) > pages.get(cid, 0))) if pages.get(cid) else None
    school_ids = list(raw["kids"])
    class_ids = [i for i, k in raw["kids"].items() if k["group_id"] == gid]
    cls = next((x for x in d["classes"] if x["group_id"] == gid), None)
    me = {"name": child["name"], "group_id": gid, "pages": pages.get(cid, 0), "days": raw["days"].get(cid, 0),
          "finished": raw["finished"].get(cid, 0), "class_place": rank(class_ids), "class_size": len(class_ids),
          "school_place": rank(school_ids), "school_size": len(school_ids),
          "class_avg": cls["per_child"] if cls else 0, "school_avg": d["kpi"]["per_child"],
          "class_title": cls["title"] if cls else ""}
    for x in d["top"]:
        x["me"] = x["id"] == cid
    for x in d["classes"]:
        x["mine"] = x["group_id"] == gid
        x.pop("coordinator", None)
    class_top = sorted(({"id": i, "name": raw["kids"][i]["name"], "pages": pages[i], "finished": raw["finished"].get(i, 0), "me": i == cid}
                        for i in class_ids if pages.get(i)), key=lambda x: (-x["pages"], x["name"]))[:10]
    d.pop("recent", None)
    return web.json_response({**d, "me": me, "class_top": class_top})


async def _require_staff(request):
    """Bosh koordinator, ko'ruvchi yoki koordinator (o'z sinfi bor o'qituvchi) — faqat ko'rish uchun."""
    uid = request["user"].id
    if is_director(uid) or is_viewer(uid):
        return
    if await teacher_groups(request.app["bot"], uid):
        return
    raise ApiError("Bu statistika koordinatorlar va bosh koordinator uchun.", 403)


# ---------------------------- Tavsiya etilgan kitoblar ----------------------------
REC_LISTS = {"ustoz": "Ustoz Muhammadali Eshonqulov tavsiyasi", "maktab": "Maktab tavsiyasi", "jamoa": "Jamoa tavsiyasi"}
# «Jamoa tavsiyasi» — istalgan odam (ota-ona, koordinator, xodim) tavsiya qiladi: nomi, muallifi va yosh chegarasi majburiy.
REC_MAX = 500                     # bitta ro'yxatda ko'pi bilan
_REC_AGE = re.compile(r"[\s,;|(\[]*(?<!\d)(\d{1,2})\s*(?:(?:[-–—]|dan)\s*(\d{1,2})|(\+))?\s*(yosh\w*)?(?:\s*(?:dan|gacha))?(?:\s*(?:katta(?:lar)?|va\s+undan\s+katta(?:lar)?|uchun))?\s*[)\]]?\s*$", re.I)
_REC_NUM = re.compile(r"^\s*(?:\d{1,3}\s*[.)]\s+|\d{1,3}\s*[.)](?=\D)|[-•*·▪️✅📚📖]+\s*)")


def _rec_norm(t: str) -> str:
    return " ".join(re.sub(r"[«»\"'‘’`“”]", "", str(t or "")).lower().split())


def _rec_parse_line(line: str):
    """«Kitob nomi — Muallif (7–10 yosh)» -> (nom, muallif, yosh_dan, yosh_gacha). Yosh yozilmasa — None."""
    line = _REC_NUM.sub("", line.replace(" ", " ")).strip()
    if not line:
        return None
    a_from = a_to = None
    cells = [c.strip() for c in line.split("\t")]
    if len(cells) > 1:                         # Excel'dan nusxa: nom | muallif | yosh
        line = cells[0] + (" — " + cells[1] if len(cells) > 1 and cells[1] else "")
        if len(cells) > 2 and cells[2]:
            line += " " + cells[2]
    m = _REC_AGE.search(line)
    if m and (m.group(2) or m.group(3) or m.group(4)):
        a_from = int(m.group(1))
        a_to = int(m.group(2)) if m.group(2) else None
        line = line[:m.start()].strip(" ,;|-–—")
    parts = re.split(r"\s+[—–-]\s+|\s*\|\s*", line, maxsplit=1)
    title = " ".join(parts[0].split()).strip(" .,;")
    author = " ".join(parts[1].split()).strip(" .,;") if len(parts) > 1 else ""
    if len(title) < 2:
        return None
    if a_from is not None and a_to is not None and a_to < a_from:
        a_from, a_to = a_to, a_from
    return title[:150], author[:100], a_from, a_to


def _rec_age(v, what):
    if v in (None, ""):
        return None
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise ApiError(f"{what}: yoshni raqam bilan yozing.")
    if not 3 <= n <= 18:
        raise ApiError(f"{what}: yosh 3 dan 18 gacha bo‘lsin.")
    return n


def _child_age(child: dict, gtitle: str):
    """(yosh, manba). Tug'ilgan kun bo'lmasa — sinf raqamidan taxminiy (1-sinf ≈ 7 yosh)."""
    if child.get("birthday"):
        try:
            return _age(child["birthday"], now_local().date()), "birthday"
        except ValueError:
            pass
    if gkind(child["group_id"]) == "zero":
        return 6, "class"
    m = re.match(r"\s*(\d{1,2})", gtitle or "")
    if m and 1 <= int(m.group(1)) <= 11:
        return int(m.group(1)) + 6, "class"
    return None, None


async def _rec_reader(request) -> int:
    uid = request["user"].id
    if is_director(uid) or is_viewer(uid):
        return uid
    if await teacher_groups(request.app["bot"], uid) or await db.children_of(uid) or await db.parent_groups(uid):
        return uid
    raise ApiError("Ro‘yxatni ko‘rish uchun avval guruhdagi «Vazifalarni belgilash» tugmasini bosing.", 403)


# ---------------------------- 🤲 Ehson hisobi (sinf jamg'armasi) ----------------------------
# Har oy o'quvchilardan yig'ilgan pul va qilingan ehsonlar (oilalarga, ehson oshi). Faqat koordinator (o'z sinfi)
# va bosh koordinator (hamma sinflar) ko'radi va kiritadi; ota-onalar va kuzatuvchilar ko'rmaydi.
EH_KINDS = {"family": "Oilalarga ehson", "osh": "Ehson oshi", "other": "Boshqa ehson"}
EH_MAX = 1_000_000_000
EH_OTHER = 0          # child_id=0 — o'quvchiga bog'lanmagan tushum (homiy, boshqa)


async def _eh_group(request, gid) -> dict:
    gid = _int(gid, "sinf")
    uid = request["user"].id
    gs = await teacher_groups(request.app["bot"], uid)
    g = next((x for x in gs if x["id"] == gid), None)
    if not g:
        raise ApiError("Ehson hisobini sinf koordinatori va bosh koordinator ko‘radi.", 403)
    return g


def _eh_year(q) -> int:
    t = now_local().date()
    y = school_year_start(t).year
    try:
        v = int(q.get("year") or y)
    except ValueError:
        v = y
    return v if 2020 <= v <= y else y


def _eh_months(y: int) -> list:
    """O'quv yili oylari: sentabr – iyun; joriy yil bo'lsa — joriy oygacha (kelajak oylari yo'q)."""
    t = now_local().date()
    out = []
    for i in range(10):
        m = 9 + i
        yy, mm = (y, m) if m <= 12 else (y + 1, m - 12)
        if (yy, mm) > (t.year, t.month):
            break
        out.append(f"{yy}-{mm:02d}")
    return out


def _mshift(m: str, k: int) -> str:
    y, mo = int(m[:4]), int(m[5:]) - 1 + k
    return f"{y + mo // 12}-{mo % 12 + 1:02d}"


# ---------------------------- 🏁 Choraklar ----------------------------
# Chorak chegaralari ta'tillardan hisoblanadi: o'quv yili ichida 5 kundan uzun dam olish davri — chorak oralig'i.
# 1-chorak: 1-sentabrdan birinchi ta'tilgacha; 2-chorak: ta'tildan keyingi ta'tilgacha; … 4-chorak: oxirgi ta'tildan yil oxirigacha.
# Bosh koordinator xohlasa chegarani qo'lda ham o'zgartiradi (settings: quarters), ta'tilga tegmasdan.
QUARTER_MIN_VAC = 5          # shuncha kundan uzun dam olish — ta'til (chorak chegarasi)
QUARTER_NAG_DAYS = 49        # chorak 7 haftadan oshsa-yu tugash sanasi (ta'til) kiritilmagan bo'lsa — «Sizni kutmoqda»da eslatiladi
_q_manual: dict = {}


async def load_geo():
    r = await db.fetchrow("SELECT value FROM settings WHERE key='geo'")
    try:
        k = (json.loads(r["value"]) if r else {}).get("key")
    except ValueError:
        k = None
    _geo["key"] = k if k in UZ_GEO else "toshkent"


async def api_sunrise(request: web.Request):
    """GET — bugungi quyosh chiqishi, shahar, qoida; POST (bosh koordinator) {key} — shaharni o'zgartirish."""
    if request.method == "POST":
        _require_director(request)
        body = await request.json()
        k = str(body.get("key") or "")
        if k not in UZ_GEO:
            raise ApiError("Shaharni ro‘yxatdan tanlang.")
        _geo["key"] = k
        await db.execute("INSERT INTO settings(key, value) VALUES('geo', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", json.dumps({"key": k}))
        await audit(request, "geo_edit", "settings", k, f"Shahar: {UZ_GEO[k][0]}", None, {"key": k})
    t = now_local().date()
    return web.json_response({"key": _geo["key"], "city": UZ_GEO[_geo["key"]][0], "today": t.isoformat(), "sunrise": sunrise_str(t),
                              "tomorrow": sunrise_str(t + timedelta(days=1)), "step": WAKE_STEP_MIN,
                              "cities": [{"key": k, "name": v[0]} for k, v in UZ_GEO.items()], "can_edit": is_director(request["user"].id)})


async def load_quarters():
    _q_manual.clear()
    r = await db.fetchrow("SELECT value FROM settings WHERE key='quarters'")
    try:
        _q_manual.update({str(k): v for k, v in (json.loads(r["value"]) if r else {}).items()})
    except ValueError:
        pass


def quarters(today_d=None) -> list:
    """[{n, start, end, label, state: done|now|soon, open: bool, source}] — o'quv yilining choraklari (end — ma'lum bo'lsa, aks holda None)."""
    t = today_d or now_local().date()
    ys = school_year_start(t)
    ye = datetime(ys.year + 1, 6, 30).date()
    vac = [v for v in _holiday_ranges(ys.isoformat()) if v["days"] >= QUARTER_MIN_VAC and v["from"] <= ye.isoformat()]
    out, start = [], ys
    for v in vac[:3]:
        a = datetime.strptime(v["from"], "%Y-%m-%d").date()
        if a <= start:
            start = datetime.strptime(v["to"], "%Y-%m-%d").date() + timedelta(days=1)
            continue
        out.append({"start": start, "end": a - timedelta(days=1), "source": "holiday", "vac": v["title"]})
        start = datetime.strptime(v["to"], "%Y-%m-%d").date() + timedelta(days=1)
    if len(out) < 4:
        out.append({"start": start, "end": ye if len(out) == 3 else None, "source": "holiday" if len(out) == 3 else "open", "vac": None})
    while len(out) < 4:
        out.append({"start": None, "end": None, "source": "open", "vac": None})
    res = []
    for i, q in enumerate(out, 1):
        m = _q_manual.get(str(i)) or {}
        st = q["start"]; en = q["end"]; src = q["source"]
        try:
            if m.get("start"):
                st = datetime.strptime(m["start"], "%Y-%m-%d").date(); src = "manual"
            if m.get("end"):
                en = datetime.strptime(m["end"], "%Y-%m-%d").date(); src = "manual"
        except ValueError:
            pass
        if st is None:
            state = "soon"
        elif en is not None and en < t:
            state = "done"
        elif st > t:
            state = "soon"
        else:
            state = "now"
        res.append({"n": i, "start": st.isoformat() if st else None, "end": en.isoformat() if en else None, "open": st is not None and en is None,
                    "state": state, "source": src, "vac": q["vac"], "label": f"{i}-chorak",
                    "range": (f"{_uz_day(st)} – {_uz_day(en)}" if st and en else f"{_uz_day(st)}dan" if st else "sanasi hali yo‘q")})
    return res


def quarter_key(period) -> "int | None":
    """'q' — joriy chorak; 'q1'..'q4' — raqami. Boshqa — None."""
    m = re.fullmatch(r"q([1-4])?", str(period or ""))
    if not m:
        return None
    if m.group(1):
        return int(m.group(1))
    qs = quarters()
    cur = next((q for q in qs if q["state"] == "now"), None) or next((q for q in reversed(qs) if q["state"] == "done"), None) or qs[0]
    return cur["n"]


def quarter_bounds(n: int):
    """(start, end, label) — chorak hali boshlanmagan bo'lsa ApiError; tugamagan bo'lsa end=bugun."""
    q = quarters()[n - 1]
    t = now_local().date()
    if not q["start"] or q["state"] == "soon":
        raise ApiError(f"{n}-chorak hali boshlanmagan.")
    a = datetime.strptime(q["start"], "%Y-%m-%d").date()
    b = min(datetime.strptime(q["end"], "%Y-%m-%d").date(), t) if q["end"] else t
    return a, b, f"{n}-chorak, {_uz_day(a)} – {_uz_day(b)}"


def norm_period(period):
    """Chorak kaliti ('q', 'q2') — sana oralig'iga ('YYYY-MM-DD..YYYY-MM-DD'); boshqa davrlar o'zgarmaydi."""
    n = quarter_key(period)
    if n is None:
        return period
    a, b, _l = quarter_bounds(n)
    return f"{a.isoformat()}..{b.isoformat()}"


def quarter_nag(today_d=None):
    """Joriy chorak 7 haftadan oshgan, lekin tugash sanasi (keyingi ta'til) kiritilmagan — eslatma matni yoki None."""
    t = today_d or now_local().date()
    for q in quarters(t):
        if q["state"] == "now" and q["open"] and (t - datetime.strptime(q["start"], "%Y-%m-%d").date()).days >= QUARTER_NAG_DAYS:
            return f"{q['n']}-chorak tugash sanasi kiritilmagan — Sozlamalar → Dam olish kunlariga ta’tilni yozing"
    return None


async def api_quarters(request: web.Request):
    """GET — choraklar (hamma uchun); POST (bosh koordinator) {n, start, end} — qo'lda chegara; {n, reset: true} — ta'tildan hisoblash."""
    uid = request["user"].id
    if request.method == "POST":
        _require_director(request)
        body = await request.json()
        n = _int(body.get("n"), "chorak")
        if not 1 <= n <= 4:
            raise ApiError("Chorak 1–4 bo‘ladi.")
        if body.get("reset"):
            _q_manual.pop(str(n), None)
        else:
            m = {}
            for k in ("start", "end"):
                v = str(body.get(k) or "")
                if v:
                    try:
                        datetime.strptime(v, "%Y-%m-%d")
                    except ValueError:
                        raise ApiError("Sanani to‘g‘ri tanlang.")
                    m[k] = v
            if m.get("start") and m.get("end") and m["start"] > m["end"]:
                raise ApiError("Boshlanish sanasi tugashdan keyin bo‘lmasin.")
            if not m:
                raise ApiError("Sanani kiriting yoki «ta’tildan hisoblash»ni tanlang.")
            _q_manual[str(n)] = m
        await db.execute("INSERT INTO settings(key, value) VALUES('quarters', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", json.dumps(_q_manual))
        await audit(request, "quarters_edit", "settings", str(n), f"{n}-chorak chegarasi", None, {"manual": _q_manual.get(str(n))})
    qs = quarters()
    return web.json_response({"items": qs, "current": quarter_key("q"), "can_edit": is_director(uid), "nag": quarter_nag(),
                              "vacations": [v for v in _holiday_ranges(school_year_start(now_local().date()).isoformat()) if v["days"] >= QUARTER_MIN_VAC]})


MEDALS = ["🥇", "🥈", "🥉"]
QEND_MSG_ON = False          # chorak yakunida bot xabarlari (bosh koordinatorga va sinf guruhlariga) — matnlar tasdiqlanishi kutilmoqda
QEND_HOUR = 10               # chorak tugagan kundan keyingi kun soat 10:00 dan keyin


async def quarter_end_texts(n: int) -> "tuple[str, dict]":
    """(bosh koordinatorga xabar, {chat_id: sinf guruhiga xabar}) — n-chorak yakuni."""
    a, b, label = quarter_bounds(n)
    rng = f"{a.isoformat()}..{b.isoformat()}"
    cls = (await class_rating(rng, rng=(a, b, label)))["items"]
    top = (await school_stats(f"q{n}", None, set(), set())).get("top") or []
    cr = (await coord_rating(rng, rng=(a, b, work_days(a, b), label))).get("items") or []
    f1 = lambda x: f"{round(x or 0, 1):g}"
    head = f"🏁 <b>{n}-chorak yakunlandi</b> — {html.escape(_uz_day(a))} – {html.escape(_uz_day(b))}.\n"
    rows = [head]
    if cls:
        rows.append("\n🏆 <b>Eng yaxshi sinflar:</b>")
        for x in cls[:3]:
            rows.append(f"{MEDALS[x['rank'] - 1] if x['rank'] <= 3 else x['rank']} {html.escape(x['title'])} — {f1(x['total'])} ball" + (f" · {html.escape(x['coordinator'])}" if x.get("coordinator") else ""))
    if cr and cr[0].get("coordinator"):
        rows.append(f"\n👔 <b>Eng yaxshi koordinator:</b> {html.escape(cr[0]['coordinator']['name'] or '')} — {f1(cr[0]['score'])} ball")
    if top:
        rows.append(f"🥇 <b>Maktabning eng yaxshisi:</b> {html.escape(top[0]['name'])} ({html.escape(top[0]['cls'])}) — {top[0]['pct']}%")
        rd = max(top, key=lambda p_: p_.get("pages") or 0)
        if rd.get("pages"):
            rows.append(f"📚 <b>Eng ko‘p o‘qigan:</b> {html.escape(rd['name'])} — {rd['pages']} bet")
    rows.append("\nTo‘liq yakun: ilova → Maktab → 🏁 Chorak yakuni.")
    director = "\n".join(rows)
    by_cls: dict = {}
    for p_ in top:
        by_cls.setdefault(p_["cls"], []).append(p_)
    groups = {}
    for x in cls:
        best = by_cls.get(x["title"], [])[:3]
        t = [f"🏁 <b>{n}-chorak yakunlandi!</b>\n",
             f"<b>{html.escape(x['title'])}</b> — maktab bo‘yicha <b>{x['rank']}-o‘rin</b> ({f1(x['total'])} ball)." + (" 🥇 Tabriklaymiz!" if x["rank"] == 1 else "")]
        if best:
            t.append("\nSinfning eng yaxshilari:")
            t += [f"{MEDALS[i]} {html.escape(p_['name'])} — {p_['pct']}%" + (f" · {p_['pages']} bet" if p_.get("pages") else "") for i, p_ in enumerate(best)]
        t.append("\nHamma o‘quvchilarga rahmat! Yangi chorakda yanada yuqori natijalar tilaymiz. 📚")
        groups[x["group_id"]] = "\n".join(t)
    return director, groups


async def quarter_end_tick(bot: Bot, n: datetime):
    """Chorak tugagan kundan keyingi kun (10:00 dan keyin) — bir marta: bosh koordinatorga yakun, sinf guruhlariga tabrik."""
    if not QEND_MSG_ON or n.hour < QEND_HOUR:
        return
    t = n.date()
    for q in quarters(t):
        if q["state"] != "done" or not q["end"]:
            continue
        end = datetime.strptime(q["end"], "%Y-%m-%d").date()
        if not (0 < (t - end).days <= 7):
            continue
        if q["n"] in await db.jobs_done_set("qend", q["end"]):
            continue
        await db.mark_job("qend", q["n"], q["end"])
        try:
            director, groups = await quarter_end_texts(q["n"])
        except Exception:
            logging.exception("Chorak yakuni matni tuzilmadi")
            continue
        for u in DIRECTOR_IDS:
            try:
                await bot.send_message(u, director)
            except Exception as e:
                logging.info("Chorak yakuni %s ga yetmadi: %s", u, e)
        for gid, text in groups.items():
            try:
                await bot.send_message(gid, text)
            except Exception as e:
                logging.info("Chorak yakuni guruhga (%s) yetmadi: %s", gid, e)
            await asyncio.sleep(0.1)


async def api_quarter_summary(request: web.Request):
    """🏁 Chorak yakuni: eng yaxshi sinflar, har sinfning eng yaxshi 3 o'quvchisi, maktab bo'yicha eng yaxshi 10, koordinatorlar, kitobxonlar."""
    uid = request["user"].id
    staff = bool(await teacher_groups(request.app["bot"], uid)) or is_viewer(uid)
    if not staff and not await db.children_of(uid):
        raise ApiError("Chorak yakuni maktab ota-onalari va xodimlari uchun.", 403)
    n = _int(request.query.get("n") or quarter_key("q"), "chorak")
    if not 1 <= n <= 4:
        raise ApiError("Chorak 1–4 bo‘ladi.")
    a, b, label = quarter_bounds(n)
    rng = f"{a.isoformat()}..{b.isoformat()}"
    q = quarters()[n - 1]
    cls = await class_rating(rng, rng=(a, b, label))
    classes = [{"group_id": x["group_id"], "title": x["title"], "coordinator": x.get("coordinator") or "", "total": x["total"], "rank": x["rank"]} for x in cls["items"][:5]]
    sch = await school_stats(f"q{n}", None, set(), set())
    top = sch.get("top") or []
    by_cls: dict = {}
    for p_ in top:
        L = by_cls.setdefault(p_["cls"], [])
        if len(L) < 3:
            L.append({"name": p_["name"], "pct": p_["pct"], "pages": p_["pages"]})
    mine = {c["group_id"] for c in await db.children_of(uid)} if not staff else set()
    titles = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    coords = []
    if staff:
        cr = await coord_rating(rng, rng=(a, b, work_days(a, b), label))
        coords = [{"name": (x.get("coordinator") or {}).get("name") or "", "classes": [c["title"] for c in (x.get("classes") or [])],
                   "total": x.get("score"), "rank": x.get("rank")} for x in (cr.get("items") or [])[:3]]
    readers = sorted(top, key=lambda p_: -(p_.get("pages") or 0))[:5]
    return web.json_response({"n": n, "label": label, "quarter": q, "range": rng, "classes": classes,
                             "pupils": [{"place": p_["place"], "name": p_["name"], "cls": p_["cls"], "pct": p_["pct"], "pages": p_["pages"],
                                         "me": p_["cls"] in {titles.get(g) for g in mine}} for p_ in top[:10]],
                             "by_class": [{"title": k, "top": v} for k, v in sorted(by_cls.items(), key=lambda kv: title_key(kv[0]))],
                             "readers": [{"name": p_["name"], "cls": p_["cls"], "pages": p_["pages"]} for p_ in readers if p_.get("pages")],
                             "coordinators": coords, "staff": staff, "quarters": quarters()})


def _period(q, ahead: int = 0) -> dict:
    """Hisobot davri (oylar bo'yicha): from/to = «YYYY-MM» yoki o'quv yili (year).
    {"m0", "m1", "months" (joriy oy + ahead gacha), "label", "y", "full"}."""
    t = now_local().date()
    cur = t.strftime("%Y-%m")
    f, to = str(q.get("from") or ""), str(q.get("to") or "")
    rx = r"20\d\d-(0[1-9]|1[0-2])"
    if f or to:
        if not re.fullmatch(rx, f) or not re.fullmatch(rx, to or f):
            raise ApiError("Davrni tanlang.")
        to = to or f
        if f > to:
            f, to = to, f
        if (int(to[:4]) - int(f[:4])) * 12 + int(to[5:]) - int(f[5:]) > 35:
            raise ApiError("Davr 3 yildan oshmasin.")
        y = int(f[:4]) if int(f[5:]) >= 9 else int(f[:4]) - 1
        label = _eh_mtitle(f) if f == to else f"{_eh_mtitle(f)} – {_eh_mtitle(to)}"
        full = False
    else:
        y = _eh_year(q)
        f, to = f"{y}-09", f"{y + 1}-06"
        label, full = f"{y}–{y + 1} o‘quv yili", True
    last = min(to, _mshift(cur, ahead))
    months, m = [], f
    while m <= last:
        months.append(m)
        m = _mshift(m, 1)
    return {"m0": f, "m1": to, "months": months, "label": label, "y": y, "full": full}


def _eh_amount(v) -> int:
    s_ = re.sub(r"[\s '’,.]", "", str(v if v is not None else "")).replace("so‘m", "").replace("som", "")
    if s_ == "":
        return 0
    if not s_.isdigit():
        raise ApiError("Summani raqam bilan yozing (masalan 50 000).")
    n = int(s_)
    if n > EH_MAX:
        raise ApiError("Summa juda katta.")
    return n


async def _eh_class(gid: int, per) -> dict:
    if isinstance(per, int):
        per = _period({"year": per})
    months = per["months"]
    m0, m1 = per["m0"], per["m1"]
    kids = [dict(k) for k in await db.fetch("SELECT id, name FROM children WHERE group_id=? ORDER BY name", gid)]
    ins = await db.fetch("SELECT child_id, month, amount FROM ehson_in WHERE group_id=? AND month BETWEEN ? AND ?", gid, m0, m1)
    outs = [dict(r) for r in await db.fetch("SELECT * FROM ehson_out WHERE group_id=? AND day BETWEEN ? AND ? ORDER BY day DESC, id DESC",
                                            gid, f"{m0}-01", f"{m1}-31")]
    # o'tgan o'quv yillaridan qolgan pul
    pin = await db.fetchrow("SELECT COALESCE(SUM(amount), 0) AS s FROM ehson_in WHERE group_id=? AND month < ?", gid, m0)
    pout = await db.fetchrow("SELECT COALESCE(SUM(amount), 0) AS s FROM ehson_out WHERE group_id=? AND day < ?", gid, f"{m0}-01")
    carry = int(pin["s"] or 0) - int(pout["s"] or 0)
    names = {k["id"]: k["name"] for k in kids}
    per: dict = {}
    for r in ins:
        per.setdefault(r["child_id"], {})[r["month"]] = int(r["amount"])
    # sinfdan chiqib ketgan, lekin pul bergan bolalar ham ko'rinsin
    gone = [c for c in per if c != EH_OTHER and c not in names]
    if gone:
        mk = ",".join("?" * len(gone))
        for r in await db.fetch(f"SELECT id, name FROM children WHERE id IN ({mk})", *gone):
            names[r["id"]] = r["name"]
    pupils = [{"id": k["id"], "name": k["name"], "m": per.get(k["id"], {}), "total": sum(per.get(k["id"], {}).values())} for k in kids]
    pupils += [{"id": c, "name": names.get(c, "O‘quvchi"), "m": per[c], "total": sum(per[c].values()), "left": True} for c in gone]
    other = {"m": per.get(EH_OTHER, {}), "total": sum(per.get(EH_OTHER, {}).values())}
    rows, bal = [], carry
    for m in months + [x for x in sorted({r["day"][:7] for r in outs} | {r["month"] for r in ins}) if x not in months]:
        inn = sum(v.get(m, 0) for v in per.values())
        oo = [o for o in outs if o["day"][:7] == m]
        out_ = sum(int(o["amount"] or 0) for o in oo)
        bal += inn - out_
        rows.append({"month": m, "in": inn, "out": out_, "balance": bal,
                     "families": sum(int(o["people"] or 0) for o in oo if o["kind"] == "family"),
                     "osh": sum(int(o["people"] or 0) for o in oo if o["kind"] == "osh"), "count": len(oo),
                     "donors": sum(1 for c, v in per.items() if c != EH_OTHER and v.get(m, 0) > 0)})
    rows.sort(key=lambda r: r["month"])
    bal = carry
    for r in rows:
        bal += r["in"] - r["out"]
        r["balance"] = bal
    tin = sum(r["in"] for r in rows)
    tout = sum(r["out"] for r in rows)
    totals = {"in": tin, "out": tout, "carry": carry, "balance": carry + tin - tout, "families": sum(r["families"] for r in rows), "osh": sum(r["osh"] for r in rows),
              "count": len(outs), "donors": sum(1 for p in pupils if p["total"] > 0), "pupils": len(kids)}
    for o in outs:
        o["kind_title"] = EH_KINDS.get(o["kind"], o["kind"])
        o.pop("created_by", None)
    return {"months": months, "pupils": pupils, "other": other, "outs": outs, "rows": rows, "totals": totals}


async def api_ehson_get(request: web.Request):
    uid = request["user"].id
    per = _period(request.query)
    y = per["y"]
    gs = await teacher_groups(request.app["bot"], uid)
    if not gs:
        raise ApiError("Ehson hisobini sinf koordinatori va bosh koordinator ko‘radi.", 403)
    base = {"year": y, "year_label": per["label"], "period": {k: per[k] for k in ("m0", "m1", "label", "full")}, "this_year": school_year_start(now_local().date()).year,
            "kinds": EH_KINDS, "this_month": now_local().strftime("%Y-%m"), "director": is_director(uid),
            "groups": [{"id": g["id"], "title": g["title"]} for g in sorted(gs, key=lambda g: title_key(g["title"]))]}
    gid = request.query.get("group_id")
    if is_director(uid) and gid in (None, "", "0"):
        classes, mon = [], {}
        for g in base["groups"]:
            c = await _eh_class(g["id"], per)
            t = c["totals"]
            last = max([o["day"] for o in c["outs"]] or [""])
            classes.append({"id": g["id"], "title": g["title"], **t, "last_out": last})
            for r in c["rows"]:
                x = mon.setdefault(r["month"], {"month": r["month"], "in": 0, "out": 0, "families": 0, "osh": 0, "count": 0, "donors": 0})
                for k in ("in", "out", "families", "osh", "count", "donors"):
                    x[k] += r[k]
        tot = {k: sum(c[k] for c in classes) for k in ("in", "out", "carry", "balance", "families", "osh", "count", "donors", "pupils")}
        rows, bal = sorted(mon.values(), key=lambda r: r["month"]), tot["carry"]
        for r in rows:
            bal += r["in"] - r["out"]
            r["balance"] = bal
        return web.json_response({**base, "mode": "school", "classes": classes, "rows": rows, "totals": tot})
    g = await _eh_group(request, gid if gid not in (None, "") else base["groups"][0]["id"])
    return web.json_response({**base, "mode": "class", "group_id": g["id"], "group_title": g["title"], **await _eh_class(g["id"], per)})


async def api_ehson_stats(request: web.Request):
    """Ota-onalar uchun umumiy ehson statistikasi (butun maktab): yig'ilgan, sarflangan, nechta oila, necha kishi osh.
    Sinflar, o'quvchilar, kim qancha bergani va izohlar ko'rsatilmaydi."""
    uid = request["user"].id
    if not (await db.children_of(uid) or await teacher_groups(request.app["bot"], uid) or is_viewer(uid)):
        raise ApiError("Statistika maktab ota-onalari uchun.", 403)
    y = _eh_year(request.query)
    m0, m1 = f"{y}-09", f"{y + 1}-06"
    gids = {g["chat_id"] for g in await db.all_groups()}
    ins = [r for r in await db.fetch("SELECT group_id, child_id, month, amount FROM ehson_in WHERE month BETWEEN ? AND ?", m0, m1) if r["group_id"] in gids]
    outs = [r for r in await db.fetch("SELECT group_id, day, kind, people, amount FROM ehson_out WHERE day BETWEEN ? AND ? ORDER BY day DESC, id DESC",
                                      f"{m0}-01", f"{m1}-31") if r["group_id"] in gids]
    rows = []
    for m in _eh_months(y):
        oo = [o for o in outs if o["day"][:7] == m]
        rows.append({"month": m, "in": sum(int(r["amount"]) for r in ins if r["month"] == m), "out": sum(int(o["amount"] or 0) for o in oo),
                     "families": sum(int(o["people"] or 0) for o in oo if o["kind"] == "family"),
                     "osh": sum(int(o["people"] or 0) for o in oo if o["kind"] == "osh"), "count": len(oo)})
    tot = {"in": sum(int(r["amount"]) for r in ins), "out": sum(int(o["amount"] or 0) for o in outs),
           "families": sum(int(o["people"] or 0) for o in outs if o["kind"] == "family"),
           "osh": sum(int(o["people"] or 0) for o in outs if o["kind"] == "osh"),
           "count": len(outs), "fam_count": sum(1 for o in outs if o["kind"] == "family"), "osh_count": sum(1 for o in outs if o["kind"] == "osh"),
           "donors": len({r["child_id"] for r in ins if r["child_id"] != EH_OTHER and int(r["amount"]) > 0}),
           "classes": len({r["group_id"] for r in ins} | {o["group_id"] for o in outs})}
    recent = [{"day": o["day"], "kind": o["kind"], "kind_title": EH_KINDS.get(o["kind"], ""), "people": o["people"]} for o in outs[:8]]
    return web.json_response({"year": y, "year_label": f"{y}–{y + 1} o‘quv yili", "this_year": school_year_start(now_local().date()).year,
                              "totals": tot, "rows": rows, "recent": recent})


async def api_ehson_in(request: web.Request):
    body = await request.json()
    g = await _eh_group(request, body.get("group_id"))
    m = str(body.get("month") or "")
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", m) or m > now_local().strftime("%Y-%m"):
        raise ApiError("Oyni tanlang.")
    am = body.get("amounts") or {}
    if not isinstance(am, dict) or not am:
        raise ApiError("O‘zgarish yo‘q.")
    kids = {r["id"] for r in await db.fetch("SELECT id FROM children WHERE group_id=?", g["id"])}
    had = {r["child_id"]: int(r["amount"]) for r in await db.fetch("SELECT child_id, amount FROM ehson_in WHERE group_id=? AND month=?", g["id"], m)}
    new = {}
    for k, v in am.items():
        cid = _int(k, "o‘quvchi") if str(k) != "0" else EH_OTHER
        if cid != EH_OTHER and cid not in kids and cid not in had:
            raise ApiError("O‘quvchi bu sinfda emas.", 404)
        new[cid] = _eh_amount(v)
    now_s = now_local().strftime("%Y-%m-%d %H:%M")
    before, changed = {}, 0
    for cid, v in new.items():
        if had.get(cid, 0) == v:
            continue
        before[str(cid)] = had.get(cid, 0)
        await db.execute("DELETE FROM ehson_in WHERE group_id=? AND child_id=? AND month=?", g["id"], cid, m)
        if v:
            await db.execute("INSERT INTO ehson_in(group_id, child_id, month, amount, updated_at, updated_by) VALUES(?, ?, ?, ?, ?, ?)",
                             g["id"], cid, m, v, now_s, request["user"].id)
        changed += 1
    if changed:
        await audit(request, "ehson_in_edit", "ehson", None, f"{_eh_mtitle(m)} — {changed} ta o‘quvchi", g["id"],
                    {"group_id": g["id"], "month": m, "before": before})
    return web.json_response({"ok": True, "changed": changed})


async def api_ehson_out(request: web.Request):
    body = await request.json()
    if body.get("id"):
        r = await db.fetchrow("SELECT * FROM ehson_out WHERE id=?", _int(body["id"]))
        if not r:
            raise ApiError("Topilmadi.", 404)
        g = await _eh_group(request, r["group_id"])
        if body.get("delete"):
            await db.execute("DELETE FROM ehson_out WHERE id=?", r["id"])
            await audit(request, "ehson_out_delete", "ehson", r["id"], f"{EH_KINDS.get(r['kind'], '')} · {r['day']}", g["id"], {"before": dict(r)})
            return web.json_response({"ok": True})
    else:
        r = None
        g = await _eh_group(request, body.get("group_id"))
    kind = body.get("kind")
    if kind not in EH_KINDS:
        raise ApiError("Ehson turini tanlang.")
    day = str(body.get("day") or "")
    try:
        dd = datetime.strptime(day, "%Y-%m-%d").date()
    except ValueError:
        raise ApiError("Sanani tanlang.")
    if dd > now_local().date() + timedelta(days=60) or dd.year < 2020:
        raise ApiError("Sana noto‘g‘ri.")
    try:
        people = int(str(body.get("people") or "0").strip() or 0)
    except ValueError:
        raise ApiError("Sonini raqam bilan yozing.")
    if people < 0 or people > 100000:
        raise ApiError("Soni noto‘g‘ri.")
    if kind in ("family", "osh") and not people:
        raise ApiError("Nechta oilaga ehson qilinganini yozing." if kind == "family" else "Necha kishi osh yeganini yozing.")
    amount = _eh_amount(body.get("amount"))
    note = str(body.get("note") or "").strip()[:300]
    if not amount and not note:
        raise ApiError("Sarflangan summani yozing.")
    if r:
        await db.execute("UPDATE ehson_out SET day=?, kind=?, people=?, amount=?, note=? WHERE id=?", day, kind, people or None, amount, note, r["id"])
        await audit(request, "ehson_out_edit", "ehson", r["id"], f"{EH_KINDS[kind]} · {day}", g["id"], {"before": dict(r)})
        return web.json_response({"ok": True, "id": r["id"]})
    rid = (await db.insert_returning("INSERT INTO ehson_out(group_id, day, kind, people, amount, note, created_by, created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
                                     g["id"], day, kind, people or None, amount, note, request["user"].id, now_local().strftime("%Y-%m-%d %H:%M")))["id"]
    await audit(request, "ehson_out_add", "ehson", rid, f"{EH_KINDS[kind]} · {day}", g["id"])
    return web.json_response({"ok": True, "id": rid})


def _eh_mtitle(m: str) -> str:
    return f"{UZ_MONTHS_GEN[int(m[5:])].capitalize()} {m[:4]}"


async def build_ehson_excel(groups: list, per) -> bytes:
    """Har sinf: «Tushum» (o'quvchi × oy), «Ehsonlar» ro'yxati, «Yillik jami». Bir nechta sinf bo'lsa — avval «Maktab» varag'i."""
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    wb = Workbook(); wb.remove(wb.active)
    F = "Arial"
    hf, hfill = Font(name=F, bold=True, color="FFFFFF"), PatternFill("solid", fgColor="2E7D32")
    tf, nf, bf = Font(name=F, bold=True, size=14), Font(name=F, italic=True, color="666666", size=9), Font(name=F, bold=True)
    thin = Side(style="thin", color="D5E3D5"); box = Border(left=thin, right=thin, top=thin, bottom=thin)
    tot_fill, neg = PatternFill("solid", fgColor="E8F5E9"), Font(name=F, bold=True, color="C62828")
    money = '#,##0" so‘m"'
    stamp = now_local().strftime("%d.%m.%Y %H:%M")

    def head(ws, row, cols, widths):
        for i, (c, w) in enumerate(zip(cols, widths), 1):
            x = ws.cell(row=row, column=i, value=c); x.font, x.fill, x.border = hf, hfill, box
            x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.row_dimensions[row].height = 44

    def safe(t):
        return re.sub(r"[\[\]:*?/\\]", "", t)[:28] or "Sinf"

    if isinstance(per, int):
        per = _period({"year": per})
    plabel = per["label"]
    data = [(g, await _eh_class(g["id"], per)) for g in groups]
    if len(groups) > 1:
        ws = wb.create_sheet("Maktab")
        ws["A1"] = f"EHSON HISOBI — {plabel}"; ws["A1"].font = tf
        ws["A2"] = f"Tayyorlandi: {stamp}"; ws["A2"].font = nf
        head(ws, 4, ["Sinf", "Yig‘ilgan", "Sarflangan", "Qoldiq", "Oilalar", "Osh yeganlar", "Ehsonlar soni", "Pul bergan bolalar"], [16, 16, 16, 16, 10, 12, 11, 14])
        r = 5
        for g, c in data:
            t = c["totals"]
            for i, v in enumerate([g["title"], t["in"], t["out"], t["balance"], t["families"], t["osh"], t["count"], f"{t['donors']}/{t['pupils']}"], 1):
                x = ws.cell(row=r, column=i, value=v); x.border = box
                if i in (2, 3, 4): x.number_format = money
                if i == 4 and v < 0: x.font = neg
            r += 1
        ws.cell(row=r, column=1, value="JAMI").font = bf
        for i in range(2, 8):
            col = get_column_letter(i)
            x = ws.cell(row=r, column=i, value=f"=SUM({col}5:{col}{r - 1})"); x.font, x.fill, x.border = bf, tot_fill, box
            if i in (2, 3, 4): x.number_format = money
        ws.freeze_panes = "B5"
    for g, c in data:
        ms = c["months"] or [r_["month"] for r_ in c["rows"]]
        ws = wb.create_sheet(safe(f"{g['title']} tushum") if len(groups) > 1 else "Tushum")
        ws["A1"] = f"{g['title']} — tushum ({plabel})"; ws["A1"].font = tf
        ws["A2"] = f"Tayyorlandi: {stamp}"; ws["A2"].font = nf
        head(ws, 4, ["№", "O‘quvchi"] + [_eh_mtitle(m) for m in ms] + ["Yil bo‘yicha jami" if per["full"] else "Davr bo‘yicha jami"], [5, 28] + [15] * len(ms) + [17])
        r = 5
        rows_ = [p_ for p_ in c["pupils"]] + ([{"name": "Boshqa tushum (homiy va b.)", **c["other"]}] if c["other"]["total"] else [])
        for i, p_ in enumerate(rows_, 1):
            ws.cell(row=r, column=1, value=i).border = box
            ws.cell(row=r, column=2, value=p_["name"] + (" (sinfdan chiqqan)" if p_.get("left") else "")).border = box
            for j, m in enumerate(ms):
                x = ws.cell(row=r, column=3 + j, value=p_["m"].get(m) or None); x.number_format = money; x.border = box
            lc = get_column_letter(2 + len(ms))
            x = ws.cell(row=r, column=3 + len(ms), value=f"=SUM(C{r}:{lc}{r})"); x.number_format = money; x.font = bf; x.border = box
            r += 1
        ws.cell(row=r, column=2, value="Jami yig‘ilgan").font = bf
        ws.cell(row=r + 1, column=2, value="Pul bergan bolalar").font = bf
        for j in range(len(ms) + 1):
            col = get_column_letter(3 + j)
            x = ws.cell(row=r, column=3 + j, value=f"=SUM({col}5:{col}{r - 1})"); x.number_format = money; x.font, x.fill, x.border = bf, tot_fill, box
            x = ws.cell(row=r + 1, column=3 + j, value=f'=COUNTIF({col}5:{col}{max(5, r - 1 - (1 if c["other"]["total"] else 0))},">0")'); x.font, x.border = bf, box
        ws.freeze_panes = "C5"
        ws = wb.create_sheet(safe(f"{g['title']} ehsonlar") if len(groups) > 1 else "Ehsonlar")
        ws["A1"] = f"{g['title']} — ehsonlar ro‘yxati"; ws["A1"].font = tf
        head(ws, 3, ["№", "Sana", "Turi", "Oila / kishilar soni", "Sarflangan summa", "Izoh"], [5, 12, 18, 14, 18, 44])
        r = 4
        for i, o in enumerate(sorted(c["outs"], key=lambda o: (o["day"], o["id"])), 1):
            for k, v in enumerate([i, datetime.strptime(o["day"], "%Y-%m-%d"), o["kind_title"], o["people"], o["amount"], o["note"]], 1):
                x = ws.cell(row=r, column=k, value=v); x.border = box
                if k == 2: x.number_format = "DD.MM.YYYY"
                if k == 5: x.number_format = money
                if k == 6: x.alignment = Alignment(wrap_text=True, vertical="top")
            r += 1
        ws.cell(row=r, column=3, value="JAMI").font = bf
        x = ws.cell(row=r, column=5, value=f"=SUM(E4:E{max(4, r - 1)})"); x.number_format = money; x.font, x.fill = bf, tot_fill
        ws.freeze_panes = "A4"
        ws = wb.create_sheet(safe(f"{g['title']} yillik") if len(groups) > 1 else ("Yillik jami" if per["full"] else "Davr jami"))
        ws["A1"] = f"{g['title']} — {'yillik jami' if per['full'] else 'jami: ' + plabel}"; ws["A1"].font = tf
        if c["totals"]["carry"]:
            ws["A2"] = f"{'O‘tgan yillardan' if per['full'] else 'Davr boshidagi'} qoldiq: {c['totals']['carry']:,} so‘m".replace(",", " "); ws["A2"].font = nf
        head(ws, 4, ["Oy", "Yig‘ilgan pul", "Sarflangan pul", "Qoldiq", "Ehson qilingan oilalar", "Osh yegan kishilar", "Ehsonlar soni", "Pul bergan bolalar"], [16, 16, 16, 16, 14, 14, 11, 12])
        r = 5
        for rw in c["rows"]:
            for k, v in enumerate([_eh_mtitle(rw["month"]), rw["in"], rw["out"], rw["balance"], rw["families"], rw["osh"], rw["count"], rw["donors"]], 1):
                x = ws.cell(row=r, column=k, value=v); x.border = box
                if k in (2, 3, 4): x.number_format = money
                if k == 4 and v < 0: x.font = neg
            r += 1
        t = c["totals"]
        for k, v in enumerate(["JAMI", t["in"], t["out"], t["balance"], t["families"], t["osh"], t["count"], f"{t['donors']}/{t['pupils']}"], 1):
            x = ws.cell(row=r, column=k, value=v); x.font, x.fill, x.border = (neg if k == 4 and isinstance(v, int) and v < 0 else bf), tot_fill, box
            if k in (2, 3, 4): x.number_format = money
        ws.cell(row=r + 2, column=1, value="Qoldiq = shu oygacha yig‘ilgan pul minus sarflangan pul (o‘tgan yillar qoldig‘i bilan). Qizil — yig‘ilganidan ko‘p sarflangan.").font = nf
    for ws in wb.worksheets:              # chop etishda bitta sahifa kengligida
        ws.page_setup.orientation = "landscape"
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    bio = BytesIO(); wb.save(bio)
    return bio.getvalue()


async def api_ehson_export(request: web.Request):
    from aiogram.types import BufferedInputFile
    body = await request.json()
    uid = request["user"].id
    per = _period(body)
    gid = body.get("group_id")
    if is_director(uid) and gid in (None, "", 0, "0"):
        groups = sorted(await teacher_groups(request.app["bot"], uid), key=lambda g: title_key(g["title"]))
        title = SCHOOL_NAME or "Maktab"
    else:
        groups = [await _eh_group(request, gid)]
        title = groups[0]["title"]
    if not groups:
        raise ApiError("Sinflar yo‘q.")
    data = await build_ehson_excel(groups, per)
    slug = re.sub(r"[^0-9A-Za-zЀ-ӿ]+", "_", title).strip("_") or "sinf"
    ptag = f"{per['y']}-{per['y'] + 1}" if per["full"] else (per["m0"] if per["m0"] == per["m1"] else f"{per['m0']}_{per['m1']}")
    try:
        await request.app["bot"].send_document(uid, BufferedInputFile(data, filename=f"Ehson_{slug}_{ptag}.xlsx"))
    except Exception:
        logging.exception("Ehson Excel yuborib bo'lmadi")
        raise ApiError("Faylni yuborib bo‘lmadi. Botga shaxsiy chatda /start yozib, qayta urinib ko‘ring.", 502)
    return web.json_response({"ok": True})


# ---------------------------- 📚 Kitob sotib olish (sinf hisobi) ----------------------------
# Har oy sinf uchun sotiladigan kitoblar (nomi, narxi); har o'quvchi qaysi kitobni oldi (+) va qancha to'ladi.
# Jami to'lov = olgan kitoblar narxi, qarz = jami − to'langan. Faqat koordinator (o'z sinfi) va bosh koordinator.
KB_MAX_BOOKS = 12


async def _kb_group(request, gid) -> dict:
    gid = _int(gid, "sinf")
    g = next((x for x in await teacher_groups(request.app["bot"], request["user"].id) if x["id"] == gid), None)
    if not g:
        raise ApiError("Kitob sotib olish hisobini sinf koordinatori va bosh koordinator ko‘radi.", 403)
    return g


async def _kb_class(gid: int, per: dict, plan: bool = False) -> dict:
    m0, m1 = per["m0"], per["m1"]
    months = per["months"]
    kids = [dict(k) for k in await db.fetch("SELECT id, name FROM children WHERE group_id=? ORDER BY name", gid)]
    books = [dict(b) for b in await db.fetch("SELECT id, month, title, author, price FROM kb_books WHERE group_id=? AND month BETWEEN ? AND ? ORDER BY month, id", gid, m0, m1)]
    bids = [b["id"] for b in books]
    sales = []
    if bids:
        mk = ",".join("?" * len(bids))
        sales = await db.fetch(f"SELECT book_id, child_id FROM kb_sales WHERE book_id IN ({mk})", *bids)
    pays = await db.fetch("SELECT child_id, month, amount FROM kb_pay WHERE group_id=? AND month BETWEEN ? AND ?", gid, m0, m1)
    # davr boshigacha qolgan qarz
    pb = await db.fetchrow("SELECT COALESCE(SUM(b.price), 0) AS s FROM kb_sales s JOIN kb_books b ON b.id = s.book_id WHERE b.group_id=? AND b.month < ?", gid, m0)
    pp = await db.fetchrow("SELECT COALESCE(SUM(amount), 0) AS s FROM kb_pay WHERE group_id=? AND month < ?", gid, m0)
    prev_debt = int(pb["s"] or 0) - int(pp["s"] or 0)
    bk = {b["id"]: b for b in books}
    took: dict = {}
    for r in sales:
        took.setdefault(r["child_id"], set()).add(r["book_id"])
    paid: dict = {}
    for r in pays:
        paid.setdefault(r["child_id"], {})[r["month"]] = int(r["amount"])
    names = {k["id"]: k["name"] for k in kids}
    gone = [c for c in set(took) | set(paid) if c not in names]
    if gone:
        mk = ",".join("?" * len(gone))
        for r in await db.fetch(f"SELECT id, name FROM children WHERE id IN ({mk})", *gone):
            names[r["id"]] = r["name"]
    for b in books:
        b["sold"] = sum(1 for c in took.values() if b["id"] in c)
        b["sum"] = b["sold"] * int(b["price"])
    all_m = sorted(set(months) | {b["month"] for b in books} | {r["month"] for r in pays})

    def prow(cid, left=False):
        t = took.get(cid, set())
        due = {}
        for bid in t:
            due[bk[bid]["month"]] = due.get(bk[bid]["month"], 0) + int(bk[bid]["price"])
        pd = paid.get(cid, {})
        td, tp = sum(due.values()), sum(pd.values())
        x = {"id": cid, "name": names.get(cid, "O‘quvchi"), "took": sorted(t), "due": due, "paid": pd, "total_due": td, "total_paid": tp, "debt": td - tp}
        if left:
            x["left"] = True
        return x
    pupils = [prow(k["id"]) for k in kids] + [prow(c, True) for c in gone]
    rows = []
    for m in all_m:
        mb = [b for b in books if b["month"] == m]
        s_ = sum(b["sum"] for b in mb)
        pd = sum(p_["paid"].get(m, 0) for p_ in pupils)
        rows.append({"month": m, "books": len(mb), "sold": sum(b["sold"] for b in mb), "sum": s_, "paid": pd, "debt": s_ - pd,
                     "buyers": sum(1 for p_ in pupils if p_["due"].get(m))})
    by: dict = {}
    for b in books:
        k = _bk_key(b["title"])
        x = by.setdefault(k, {"title": b["title"], "author": b["author"] or "", "sold": 0, "sum": 0, "months": []})
        x["sold"] += b["sold"]; x["sum"] += b["sum"]; x["months"].append(b["month"])
    tot = {"books": len(books), "sold": sum(b["sold"] for b in books), "sum": sum(b["sum"] for b in books),
           "paid": sum(p_["total_paid"] for p_ in pupils), "prev_debt": prev_debt,
           "buyers": sum(1 for p_ in pupils if p_["total_due"]), "pupils": len(kids),
           "debtors": sum(1 for p_ in pupils if p_["debt"] > 0)}
    tot["debt"] = tot["sum"] - tot["paid"]
    out = {"months": months, "books": books, "pupils": pupils, "rows": rows, "by_book": sorted(by.values(), key=lambda x: (-x["sold"], x["title"])), "totals": tot}
    if plan:
        wp: dict = {}
        for x in await _wb_plan(gid):
            if x.get("replaced"):
                continue
            lst = wp.setdefault(x["month"], [])
            if not any(_bk_key(y_["title"]) == _bk_key(x["title"]) for y_ in lst):
                lst.append({"title": x["title"], "author": x["author"], "pages": x["pages"]})
        out["plan"] = wp
    return out


def _kb_base(per, uid, gs) -> dict:
    return {"wb_on": True, "wb_max": WB_MAX_WEEKS, "wb_month_max": WB_MONTH_MAX,
            "period": {k: per[k] for k in ("m0", "m1", "label", "full")}, "year": per["y"], "this_year": school_year_start(now_local().date()).year,
            "this_month": now_local().strftime("%Y-%m"), "director": is_director(uid),
            "groups": [{"id": g["id"], "title": g["title"]} for g in sorted(gs, key=lambda g: title_key(g["title"]))]}


async def _kb_school(groups, per) -> dict:
    classes, mon, by = [], {}, {}
    coords = {r["group_id"]: r["name"] for r in await db.fetch("SELECT group_id, name FROM coordinators")}
    for g in groups:
        c = await _kb_class(g["id"], per)
        classes.append({"id": g["id"], "title": g["title"], "coordinator": coords.get(g["id"]) or "", "kinds": len(c["by_book"]),
                        "books_by": {_bk_key(b["title"]): b["sold"] for b in c["by_book"]}, **c["totals"]})
        for r in c["rows"]:
            x = mon.setdefault(r["month"], {"month": r["month"], "books": 0, "sold": 0, "sum": 0, "paid": 0, "debt": 0, "buyers": 0})
            for k in ("books", "sold", "sum", "paid", "debt", "buyers"):
                x[k] += r[k]
        for b in c["by_book"]:
            x = by.setdefault(_bk_key(b["title"]), {"key": _bk_key(b["title"]), "title": b["title"], "author": b["author"], "sold": 0, "sum": 0, "classes": 0})
            x["sold"] += b["sold"]; x["sum"] += b["sum"]; x["classes"] += 1
    tot = {k: sum(c[k] for c in classes) for k in ("books", "sold", "sum", "paid", "debt", "prev_debt", "buyers", "pupils", "debtors")}
    return {"classes": classes, "rows": sorted(mon.values(), key=lambda r: r["month"]),
            "by_book": sorted(by.values(), key=lambda x: (-x["sold"], x["title"])), "totals": tot}


async def api_kb_get(request: web.Request):
    uid = request["user"].id
    per = _period(request.query, ahead=1)
    gs = await teacher_groups(request.app["bot"], uid)
    if not gs:
        raise ApiError("Kitob sotib olish hisobini sinf koordinatori va bosh koordinator ko‘radi.", 403)
    base = _kb_base(per, uid, gs)
    gid = request.query.get("group_id")
    if is_director(uid) and gid in (None, "", "0"):
        return web.json_response({**base, "mode": "school", **await _kb_school(base["groups"], per)})
    g = await _kb_group(request, gid if gid not in (None, "") else base["groups"][0]["id"])
    return web.json_response({**base, "mode": "class", "group_id": g["id"], "group_title": g["title"], **await _kb_class(g["id"], per, plan=True)})


def _kb_month(m) -> str:
    m = str(m or "")
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", m) or m > _mshift(now_local().strftime("%Y-%m"), 2):
        raise ApiError("Oyni tanlang.")
    return m


async def api_kb_books(request: web.Request):
    body = await request.json()
    uid = request["user"].id
    if body.get("id"):
        r = await db.fetchrow("SELECT * FROM kb_books WHERE id=?", _int(body["id"]))
        if not r:
            raise ApiError("Topilmadi.", 404)
        g = await _kb_group(request, r["group_id"])
        if body.get("delete"):
            sl = await _rows("SELECT * FROM kb_sales WHERE book_id=?", r["id"])
            await db.execute("DELETE FROM kb_sales WHERE book_id=?", r["id"])
            await db.execute("DELETE FROM kb_books WHERE id=?", r["id"])
            await audit(request, "kb_book_delete", "kb", r["id"], f"{r['title']} · {_eh_mtitle(r['month'])}", g["id"], {"before": dict(r), "sales": sl})
            return web.json_response({"ok": True})
        gids, month = [r["group_id"]], r["month"]
    else:
        month = _kb_month(body.get("month"))
        raw = body.get("group_ids")
        own = {g["id"] for g in await teacher_groups(request.app["bot"], uid)}
        if raw == "all":
            if not is_director(uid):
                raise ApiError("Hamma sinflarga birdan faqat bosh koordinator qo‘shadi.", 403)
            gids = sorted(own)
        else:
            gids = sorted({_int(x, "sinf") for x in (raw if isinstance(raw, list) else [raw or body.get("group_id")])})
        if not gids:
            raise ApiError("Sinfni tanlang.")
        if any(x not in own for x in gids):
            raise ApiError("Bu sinf sizga biriktirilmagan.", 403)
    title = " ".join(str(body.get("title", "")).split())[:150]
    author = " ".join(str(body.get("author", "")).split())[:80]
    if len(title) < 2:
        raise ApiError("Kitob nomini yozing.")
    title, author = await canon_book(title, author)
    price = _eh_amount(body.get("price"))
    if price <= 0:
        raise ApiError("Kitob narxini yozing.")
    wb = None
    if body.get("to_wb") and not body.get("id"):              # 📅 «Haftalik kitoblar»ga ham (avtomatik) — o'sha oyning ro'yxatiga
        try:
            wb_n = int(body.get("wb_weeks") or 1)
            wb_pages = int(str(body.get("pages") or "0").strip() or 0)
        except (TypeError, ValueError):
            raise ApiError("Betlar sonini raqam bilan yozing.")
        if not 1 <= wb_n <= WB_MAX_WEEKS or not 0 <= wb_pages <= 5000:
            raise ApiError(f"Taxminan necha hafta o‘qilishini 1 dan {WB_MAX_WEEKS} gacha tanlang.")
        wb = {"month": month, "weeks": wb_n, "pages": wb_pages}
    for gid in gids:
        rows = await db.fetch("SELECT id, title FROM kb_books WHERE group_id=? AND month=?", gid, month)
        if any(_bk_key(x["title"]) == _bk_key(title) and x["id"] != body.get("id") for x in rows):
            gt = (await db.get_group_any(gid) or {"title": "sinf"})["title"]
            raise ApiError(f"«{title}» {gt}da {_eh_mtitle(month)} uchun allaqachon bor.", 409)
        if not body.get("id") and len(rows) >= KB_MAX_BOOKS:
            raise ApiError(f"Bir oyda ko‘pi bilan {KB_MAX_BOOKS} ta kitob.")
    if body.get("id"):
        await db.execute("UPDATE kb_books SET title=?, author=?, price=? WHERE id=?", title, author, price, r["id"])
        await audit(request, "kb_book_edit", "kb", r["id"], f"{title} · {_eh_mtitle(month)}", r["group_id"], {"before": dict(r)})
        return web.json_response({"ok": True, "id": r["id"]})
    now_s = now_local().strftime("%Y-%m-%d %H:%M")
    ids = []
    for gid in gids:
        ids.append((await db.insert_returning("INSERT INTO kb_books(group_id, month, title, author, price, created_by, created_at) VALUES(?, ?, ?, ?, ?, ?, ?) RETURNING id",
                                              gid, month, title, author, price, uid, now_s))["id"])
    await audit(request, "kb_book_add", "kb", ids[0], f"{title} · {_eh_mtitle(month)}" + (f" ({len(ids)} ta sinf)" if len(ids) > 1 else ""), gids[0] if len(gids) == 1 else None)
    wbr = await _kb_to_wb(request, gids, title, author, wb) if wb else None      # har sinf rejasiga (butun maktab rejasi endi yo'q)
    return web.json_response({"ok": True, "ids": ids, "title": title, "author": author, "wb": wbr})


async def _kb_to_wb(request, gids, title, author, wb) -> dict:
    """«Kitob sotib olish» → «Haftalik kitoblar»: har sinfning o'sha oydagi ro'yxatiga.
    Ro'yxatda bu kitob bor yoki oyda 4 ta kitob to'lgan sinf o'tkazib yuboriladi."""
    uid = request["user"].id
    now_s = now_local().strftime("%Y-%m-%d %H:%M")
    added, busy = [], []
    for gid in gids:
        try:
            await _wb_check_month(gid, wb["month"], title)
        except ApiError as e:
            busy.append(str(e)); continue
        added.append((await db.insert_returning("INSERT INTO week_books(group_id, title, author, pages, week, weeks, note, created_by, created_at, month) "
                                                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id", gid, title, author, wb["pages"] or None, f"{wb['month']}-01",
                                                wb["weeks"], "", uid, now_s, wb["month"]))["id"])
        await audit(request, "weekbook_add", "weekbook", added[-1], title, gid or None)
    return {"added": len(added), "skipped": len(busy), "busy": busy[:3], "label": _ym_title(wb["month"])}


async def api_kb_marks(request: web.Request):
    """Bir oy uchun: kim qaysi kitobni oldi (sales: {book_id: {child_id: bool}}) va kim qancha to'ladi (pays: {child_id: summa})."""
    body = await request.json()
    g = await _kb_group(request, body.get("group_id"))
    month = _kb_month(body.get("month"))
    books = {r["id"] for r in await db.fetch("SELECT id FROM kb_books WHERE group_id=? AND month=?", g["id"], month)}
    kids = {r["id"] for r in await db.fetch("SELECT id FROM children WHERE group_id=?", g["id"])}
    sales, pays = body.get("sales") or {}, body.get("pays") or {}
    if not isinstance(sales, dict) or not isinstance(pays, dict):
        raise ApiError("Ma’lumot noto‘g‘ri.")
    had_s = {(r["book_id"], r["child_id"]) for r in await db.fetch("SELECT s.book_id, s.child_id FROM kb_sales s JOIN kb_books b ON b.id = s.book_id WHERE b.group_id=? AND b.month=?", g["id"], month)}
    had_p = {r["child_id"]: int(r["amount"]) for r in await db.fetch("SELECT child_id, amount FROM kb_pay WHERE group_id=? AND month=?", g["id"], month)}
    known = kids | {c for _, c in had_s} | set(had_p)
    now_s = now_local().strftime("%Y-%m-%d %H:%M")
    s_before, p_before, n = [], {}, 0
    for bid_, per_kid in sales.items():
        bid = _int(bid_, "kitob")
        if bid not in books:
            raise ApiError("Kitob bu oy ro‘yxatida yo‘q.", 404)
        if not isinstance(per_kid, dict):
            raise ApiError("Ma’lumot noto‘g‘ri.")
        for cid_, on in per_kid.items():
            cid = _int(cid_, "o‘quvchi")
            if cid not in known:
                raise ApiError("O‘quvchi bu sinfda emas.", 404)
            was = (bid, cid) in had_s
            if bool(on) == was:
                continue
            s_before.append([bid, cid, was])
            if on:
                await db.execute("INSERT INTO kb_sales(book_id, child_id, created_at) VALUES(?, ?, ?)", bid, cid, now_s)
            else:
                await db.execute("DELETE FROM kb_sales WHERE book_id=? AND child_id=?", bid, cid)
            n += 1
    for cid_, v in pays.items():
        cid = _int(cid_, "o‘quvchi")
        if cid not in known:
            raise ApiError("O‘quvchi bu sinfda emas.", 404)
        a = _eh_amount(v)
        if had_p.get(cid, 0) == a:
            continue
        p_before[str(cid)] = had_p.get(cid, 0)
        await db.execute("DELETE FROM kb_pay WHERE group_id=? AND child_id=? AND month=?", g["id"], cid, month)
        if a:
            await db.execute("INSERT INTO kb_pay(group_id, child_id, month, amount, updated_at, updated_by) VALUES(?, ?, ?, ?, ?, ?)",
                             g["id"], cid, month, a, now_s, request["user"].id)
        n += 1
    if n:
        await audit(request, "kb_edit", "kb", None, f"{_eh_mtitle(month)} — {n} ta o‘zgarish", g["id"],
                    {"group_id": g["id"], "month": month, "sales": s_before, "pays": p_before})
    return web.json_response({"ok": True, "changed": n})


async def build_kb_excel(groups: list, per: dict) -> bytes:
    """Sinf: «Jami» (oylar), har oy varag'i (o'quvchi × kitob «+»/«-», narxlar, jami to'lov, to'langan, qarz), «Kitoblar», «Qarzdorlar».
    Maktab: «Maktab» (sinflar), «Oylar», «Kitoblar», «Qarzdorlar»."""
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = Workbook(); wb.remove(wb.active)
    F = "Arial"
    hf, hfill = Font(name=F, bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1565C0")
    tf, nf, bf = Font(name=F, bold=True, size=14), Font(name=F, italic=True, color="666666", size=9), Font(name=F, bold=True)
    thin = Side(style="thin", color="D0DAE8"); box = Border(left=thin, right=thin, top=thin, bottom=thin)
    tot_fill, price_fill, neg = PatternFill("solid", fgColor="E3F2FD"), PatternFill("solid", fgColor="FFF8D6"), Font(name=F, bold=True, color="C62828")
    green, red = PatternFill("solid", fgColor="C8E6C9"), PatternFill("solid", fgColor="FFCDD2")
    money = '#,##0" so‘m"'
    stamp = now_local().strftime("%d.%m.%Y %H:%M")
    plabel = per["label"]

    def head(ws, row, cols, widths):
        for i, (c, w) in enumerate(zip(cols, widths), 1):
            x = ws.cell(row=row, column=i, value=c); x.font, x.fill, x.border = hf, hfill, box
            x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            if w:
                ws.column_dimensions[get_column_letter(i)].width = w
        ws.row_dimensions[row].height = 44

    def put(ws, r, vals, money_cols=(), bold=False, fill=None):
        for i, v in enumerate(vals, 1):
            x = ws.cell(row=r, column=i, value=v); x.border = box
            if i in money_cols: x.number_format = money
            if bold: x.font = bf
            if fill: x.fill = fill

    def safe(t):
        return re.sub(r"[\[\]:*?/\\]", "", t)[:30] or "Varaq"

    def debtors(ws, items, with_class):
        head(ws, 3, ["№"] + (["Sinf"] if with_class else []) + ["O‘quvchi", "Jami to‘lov", "To‘langan", "Qarz"], [5] + ([14] if with_class else []) + [30, 16, 16, 16])
        r = 4
        for i, (gt, p_) in enumerate(items, 1):
            put(ws, r, [i] + ([gt] if with_class else []) + [p_["name"], p_["total_due"], p_["total_paid"], p_["debt"]], money_cols=(4, 5, 6) if with_class else (3, 4, 5))
            ws.cell(row=r, column=6 if with_class else 5).font = neg
            r += 1
        if not items:
            ws.cell(row=4, column=2, value="Qarzdor yo‘q ✅").font = bf

    data = [(g, await _kb_class(g["id"], per)) for g in groups]
    if len(groups) > 1:
        sc = await _kb_school(groups, per)
        ws = wb.create_sheet("Maktab")
        ws["A1"] = f"KITOB SOTUVI — {plabel}"; ws["A1"].font = tf
        ws["A2"] = f"Tayyorlandi: {stamp}"; ws["A2"].font = nf
        head(ws, 4, ["Sinf", "Kitoblar", "Sotilgan kitoblar soni", "Jami summa", "To‘langan summa", "Qarz summa", "Olgan bolalar", "Qarzdorlar"], [16, 10, 14, 16, 16, 16, 12, 11])
        r = 5
        for c in sc["classes"]:
            put(ws, r, [c["title"], c["books"], c["sold"], c["sum"], c["paid"], f"=D{r}-E{r}", f"{c['buyers']}/{c['pupils']}", c["debtors"]], money_cols=(4, 5, 6))
            r += 1
        put(ws, r, ["JAMI"] + [f"=SUM({get_column_letter(i)}5:{get_column_letter(i)}{r - 1})" for i in range(2, 7)] + ["", f"=SUM(H5:H{r - 1})"], money_cols=(4, 5, 6), bold=True, fill=tot_fill)
        ws.freeze_panes = "B5"
        ws = wb.create_sheet("Oylar")
        ws["A1"] = f"Oylar bo‘yicha — {plabel}"; ws["A1"].font = tf
        head(ws, 3, ["Oy", "Sotilgan kitoblar soni", "Jami summa", "To‘langan summa", "Qarz summa"], [16, 14, 16, 16, 16])
        r = 4
        for rw in sc["rows"]:
            put(ws, r, [_eh_mtitle(rw["month"]), rw["sold"], rw["sum"], rw["paid"], f"=C{r}-D{r}"], money_cols=(3, 4, 5)); r += 1
        put(ws, r, ["JAMI", f"=SUM(B4:B{r - 1})", f"=SUM(C4:C{r - 1})", f"=SUM(D4:D{r - 1})", f"=SUM(E4:E{r - 1})"], money_cols=(3, 4, 5), bold=True, fill=tot_fill)
        ws = wb.create_sheet("Kitoblar")
        ws["A1"] = f"Kitoblar — {plabel}"; ws["A1"].font = tf
        head(ws, 3, ["№", "Kitob", "Muallif", "Nechta sotildi", "Jami summa", "Sinflar"], [5, 30, 24, 12, 16, 9])
        for i, b in enumerate(sc["by_book"], 1):
            put(ws, 3 + i, [i, b["title"], b["author"], b["sold"], b["sum"], b["classes"]], money_cols=(5,))
        ws = wb.create_sheet("Qarzdorlar")
        ws["A1"] = f"Qarzdorlar — {plabel}"; ws["A1"].font = tf
        debtors(ws, [(g["title"], p_) for g, c in data for p_ in sorted(c["pupils"], key=lambda x: -x["debt"]) if p_["debt"] > 0], True)
    else:
        g, c = data[0]
        ws = wb.create_sheet("Jami")
        ws["A1"] = f"{g['title']} — KITOB SOTUVI ({plabel})"; ws["A1"].font = tf
        ws["A2"] = f"Tayyorlandi: {stamp}" + (f" · davr boshidagi qarz: {c['totals']['prev_debt']:,} so‘m".replace(",", " ") if c["totals"]["prev_debt"] else ""); ws["A2"].font = nf
        head(ws, 4, ["Oy", "Kitoblar", "Sotilgan kitoblar soni", "Jami summa", "To‘langan summa", "Qarz summa", "Olgan bolalar"], [16, 10, 14, 16, 16, 16, 12])
        r = 5
        for rw in c["rows"]:
            put(ws, r, [_eh_mtitle(rw["month"]), rw["books"], rw["sold"], rw["sum"], rw["paid"], f"=D{r}-E{r}", rw["buyers"]], money_cols=(4, 5, 6)); r += 1
        put(ws, r, ["JAMI"] + [f"=SUM({get_column_letter(i)}5:{get_column_letter(i)}{max(5, r - 1)})" for i in range(2, 7)] + [f"{c['totals']['buyers']}/{c['totals']['pupils']}"], money_cols=(4, 5, 6), bold=True, fill=tot_fill)
        ws.cell(row=r + 2, column=1, value="Qarz = jami summa − to‘langan summa. Oylar varaqlarida «+» — kitobni oldi, «-» yoki bo‘sh — olmadi.").font = nf
        for m in sorted({b["month"] for b in c["books"]}):
            mb = [b for b in c["books"] if b["month"] == m]
            ws = wb.create_sheet(safe(_eh_mtitle(m)))
            ws["A1"], ws["B1"] = "Sinf:", g["title"]; ws["A2"], ws["B2"] = "Oy:", _eh_mtitle(m)
            ws["A1"].font = ws["A2"].font = ws["B1"].font = ws["B2"].font = bf
            nb = len(mb); c0 = 3; cT, cP, cD = c0 + nb, c0 + nb + 1, c0 + nb + 2
            ws.cell(row=3, column=2, value="Kitob narxi (so‘m):").font = bf
            for j, b in enumerate(mb):
                x = ws.cell(row=3, column=c0 + j, value=int(b["price"])); x.number_format = money; x.fill = price_fill; x.border = box
            head(ws, 4, ["№", "O‘quvchi ismi"] + [b["title"] for b in mb] + ["Jami to‘lov", "To‘langan", "Qarz"], [5, 28] + [14] * nb + [15, 15, 15])
            L0, L1 = get_column_letter(c0), get_column_letter(c0 + nb - 1)
            r = 5
            rows_ = [p_ for p_ in c["pupils"] if not p_.get("left") or p_["due"].get(m) or p_["paid"].get(m)]
            for i, p_ in enumerate(rows_, 1):
                put(ws, r, [i, p_["name"] + (" (sinfdan chiqqan)" if p_.get("left") else "")])
                for j, b in enumerate(mb):
                    x = ws.cell(row=r, column=c0 + j, value="+" if b["id"] in p_["took"] else "-"); x.border = box; x.alignment = Alignment(horizontal="center")
                x = ws.cell(row=r, column=cT, value=f"=SUMPRODUCT(({L0}{r}:{L1}{r}=\"+\")*${L0}$3:${L1}$3)"); x.number_format = money; x.font = bf; x.border = box
                x = ws.cell(row=r, column=cP, value=p_["paid"].get(m) or 0); x.number_format = money; x.border = box
                x = ws.cell(row=r, column=cD, value=f"={get_column_letter(cT)}{r}-{get_column_letter(cP)}{r}"); x.number_format = money; x.border = box
                r += 1
            last = max(5, r - 1)
            ws.conditional_formatting.add(f"{L0}5:{L1}{last}", CellIsRule(operator="equal", formula=['"+"'], fill=green))
            ws.conditional_formatting.add(f"{L0}5:{L1}{last}", CellIsRule(operator="equal", formula=['"-"'], fill=red))
            ws.conditional_formatting.add(f"{get_column_letter(cD)}5:{get_column_letter(cD)}{last}", CellIsRule(operator="greaterThan", formula=["0"], font=neg))
            dv = DataValidation(type="list", formula1='"+,-"', allow_blank=True); ws.add_data_validation(dv); dv.add(f"{L0}5:{L1}{last}")
            ws.cell(row=r, column=2, value="Sotilgan / jami").font = bf
            for j in range(nb):
                col = get_column_letter(c0 + j)
                x = ws.cell(row=r, column=c0 + j, value=f'=COUNTIF({col}5:{col}{last},"+")'); x.font, x.fill, x.border = bf, tot_fill, box
            for cc in (cT, cP, cD):
                col = get_column_letter(cc)
                x = ws.cell(row=r, column=cc, value=f"=SUM({col}5:{col}{last})"); x.number_format = money; x.font, x.fill, x.border = bf, tot_fill, box
            ws.cell(row=2, column=cT - 1, value="Hammasi bo‘lib:").font = bf
            x = ws.cell(row=2, column=cT, value=f"={get_column_letter(cT)}{r}"); x.number_format = money; x.font = bf
            ws.freeze_panes = "C5"
        ws = wb.create_sheet("Kitoblar")
        ws["A1"] = f"{g['title']} — kitoblar ({plabel})"; ws["A1"].font = tf
        head(ws, 3, ["№", "Kitob", "Muallif", "Nechta sotildi", "Jami summa", "Oy(lar)"], [5, 30, 24, 12, 16, 22])
        for i, b in enumerate(c["by_book"], 1):
            put(ws, 3 + i, [i, b["title"], b["author"], b["sold"], b["sum"], ", ".join(_eh_mtitle(m) for m in b["months"])], money_cols=(5,))
        ws = wb.create_sheet("Qarzdorlar")
        ws["A1"] = f"{g['title']} — qarzdorlar ({plabel})"; ws["A1"].font = tf
        debtors(ws, [(g["title"], p_) for p_ in sorted(c["pupils"], key=lambda x: -x["debt"]) if p_["debt"] > 0], False)
    for ws in wb.worksheets:
        ws.page_setup.orientation = "landscape"
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    bio = BytesIO(); wb.save(bio)
    return bio.getvalue()


async def api_kb_export(request: web.Request):
    from aiogram.types import BufferedInputFile
    body = await request.json()
    uid = request["user"].id
    per = _period(body, ahead=1)
    gid = body.get("group_id")
    if is_director(uid) and gid in (None, "", 0, "0"):
        groups = sorted(await teacher_groups(request.app["bot"], uid), key=lambda g: title_key(g["title"]))
        title = SCHOOL_NAME or "Maktab"
    else:
        groups = [await _kb_group(request, gid)]
        title = groups[0]["title"]
    if not groups:
        raise ApiError("Sinflar yo‘q.")
    data = await build_kb_excel(groups, per)
    slug = re.sub(r"[^0-9A-Za-zЀ-ӿ]+", "_", title).strip("_") or "sinf"
    ptag = f"{per['y']}-{per['y'] + 1}" if per["full"] else (per["m0"] if per["m0"] == per["m1"] else f"{per['m0']}_{per['m1']}")
    try:
        await request.app["bot"].send_document(uid, BufferedInputFile(data, filename=f"Kitoblar_{slug}_{ptag}.xlsx"))
    except Exception:
        logging.exception("Kitob Excel yuborib bo'lmadi")
        raise ApiError("Faylni yuborib bo‘lmadi. Botga shaxsiy chatda /start yozib, qayta urinib ko‘ring.", 502)
    return web.json_response({"ok": True})


# ---------------------------- 📝 Haftalik hisobot (Word) — bosh koordinator ----------------------------
# «MMIBDO‘ning haftalik hisoboti» namunasidagi bo'limlar: ilovada to'ldiriladi, saqlanadi va xuddi namuna
# shaklidagi Word (.docx) fayl bo'lib botga yuboriladi. Namuna fayl shu yerda (base64) — alohida fayl kerak emas.
WR_TEMPLATE = """
UEsDBBQACAgIAPJSYl0AAAAAAAAAAAAAAAALAAAAX3JlbHMvLnJlbHOt0sFKxDAQBuD7PkWY+zbdFUSk6V5E2JtIfYCQTNuwSSZMsmt8e0EULSxFwfvPPx8/
0x1q8OKCnB1FBbumBYHRkHVxUvAyPG7v4NBvumf0ujiKeXYpixp8zArmUtK9lNnMGHRuKGGswY/EQZfcEE8yaXPSE8p9295K/tkB/aJTHK0CPtodiOEt4W+6
aRydQUvmHDCWKydkwKKtLloaYtwmpoRcHGYQg+YJiwJL5okp5Y9EU4MHed21/6vrYcWFtWC0aNdJOqU10c1/ipaJb8wrsZVfE39qNp1cfEP/DlBLBwiYrcUK
3QAAAEQCAABQSwMEFAAICAgA8lJiXQAAAAAAAAAAAAAAABEAAABkb2NQcm9wcy9jb3JlLnhtbIVSzWrcMBC+9ymM7rYkb7O0wqtAEnJpA4VsaOlNkSaOstYP
kjb2XnvuO/QVSiH0UMgzOG9U7N11u2mgt5n5fuaHqY4702T3EKJ2doFoQVAGVjqlbb1AV8vz/A3KYhJWicZZWKANRHTMX1XSM+kCfAjOQ0gaYtaZxkYm/QLd
puQZxlHeghGxcB5sZ5obF4xIsXChxl7IlagBl4TMsYEklEgCD4a5nxzRzlLJydKvQzMaKImhAQM2RUwLiv9wEwQTXxSMyF9Mo9PGw4vUPTixu6gnYtu2RTsb
qSUhFH+6eH85rpprO5xKAuLVbhAmA4gEKuuiZtt2e+Tj7PRseY54Scp5TklO3y7pazYjjJDPFX6mHwy3sQu8/9Y/9r+evvY/+8f+R//96Uv/MOSDaiINAgVR
Bu2TdpaP4EFBeraCTeuCirzCB5mSrBG2XosaONj86nJUT6VB2oiYLpzSNxrUyYa/EyY4ew2r0ekZOF3D7Gr/PQfNSbmkR4weHZ5jbzCOEOBeD3/L52PTKR3G
j+vrO5Bpu/aUKMmSTg1sy/vwn1/mvwFQSwcI1tGEGqIBAAAXAwAAUEsDBBQACAgIAPJSYl0AAAAAAAAAAAAAAAAQAAAAZG9jUHJvcHMvYXBwLnhtbJ2QQWsC
MRSE7/0VS/BqEhe7imQjLaUnaXvYSm9Lmn2rKUleSLKy/vuiUvXc4wzzvjeMWI/OFgeIyaCvyYxyUoDX2Bm/q8ln8zpdkiJl5Ttl0UNNjpDIWj6Ij4gBYjaQ
itFZn2qyzzmsGEt6D04ligH86GyP0amcKMYdw743Gl5QDw58ZiXnFYMxg++gm4YrkFyIq0P+L7RDfeqXts0xQCJSNOCCVRnk2+nSCnY1RINZ2cY4kLOFYDcl
nkKwRqts0MuN+Y7wfv7Eyjkt6YKWk43xw9h+Lau2mhd3iTZE/AGd2bzkk+fB2G5aCnaPO7G3l83l7JFyzvk58OcJdptX/gJQSwcI1aJaHwABAACjAQAAUEsD
BBQACAgIAPJSYl0AAAAAAAAAAAAAAAAcAAAAd29yZC9fcmVscy9kb2N1bWVudC54bWwucmVsc62SzWrDMBCE73kKsfdadvpDKZZzCYFci/sAir2WRaWVkTbF
eftCExIHgunBx5nDzMfOlpvRO/GDMdlACoosB4HUhNaSUfBV757eYVOtyk90mm2g1NshidE7Sgp65uFDytT06HXKwoA0eteF6DWnLEQjB918a4NynedvMk4z
oLrLFPtWQdy3BYj6NOB/skPX2Qa3oTl6JH5QIROfHCYQtY4GWcFZZ6N3IB/Xr5esp6M/YLRkbgRXaw7ieUmILhDX+uDwBnG15iBeFh0CmS2Z6RQXZw7hdUkE
7tFPbvAnz2ZxYViV8u7Lq19QSwcIKQsEYOgAAAAcAwAAUEsDBBQACAgIAPJSYl0AAAAAAAAAAAAAAAARAAAAd29yZC9kb2N1bWVudC54bWztnVtz4jgWgN/3
V6hcNVW7DwmXXJttMuWkpzueAOkN0FOZt2NbYAVZIpIMOE/9M2b+Xv+SKfnCJaGydEK4RXkIIEtH8vF3dKRjWf746yikaICFJJxVrdJ+0UKYedwnrFu12q3P
e6cWkgqYD5QzXLViLK1fz/71cVjxuReFmCk0CimTFV61IsEq0gtwCHIvJJ7gknfUnsfDCu90iIezDysrIapWoFS/UihkhfZ5H7NRSDtchKDkPhfdQlrkU1ZX
oVwsHhcEpqAIZzIgfZlLGzxX/yCkeb7hIrUOufD7gntYSsK6IU3rDYGwsZhScYET1nLGJfqL1OwLGE5VOduQT+nBiUT5ROS4GfseDzPtJVIK5WKp+EheM4A+
nkjrvk7aF8Gjfi4t9BY52xBEL+prjfVBEZdQouLkxCeNKh2+rlWPdfYyeVP8lI5+TkB5LCD0Kk6XcQEuxVVrWDpE+vTQsHRknX0cVlzux/qzn/z7KpKPpoop
RsPKAGjVamjVUaugj7AoTLMQOqB5huL4mOPPpBWmCsg+eIR10bBCCcM3kW4MRIpbWUrVKh8W9Q8Xd7jAWgIaVqCjsKha5WJWx52XV+BhprBIU3mktIjakyaJ
tG7xmTMltTjpEVK1WiTEEjXwEN3wEJiuKLCZnH8Eg1S2JDD3oCefJic1u+n/C5l89rBgedPKaQb5kCccnuYpF/JxGoVEZUla9LBXA8X22n/ONktEezftTN3J
CRfGF1LMU8JPn9BLFLd2JQwr6uy2fdW0a07zEtXtq5Z9XrNvHJ1BpdlSTW0k/OXTGfxPfxL/0hT+G07FBIGD46cI5GkvRqBed84/Xf/4/lfDaXxBl/bnll1z
rtCl07w+v269hoZlXdP19VET1ZcPn6o+T9ulLugNz1hz9JlQArQyA9XaNfC256zHJ4kp4KrVF1hiMcDWGWp7gcJ9QLdRTwIlMkAh9BS4xBicMbjlGdy4dzc2
d4bqJAYpQfABuoJQcObi3qaY2/vG9JJI7nKFfBgIYlA9Q8gHhlAXvAC2ejz+dORdXhD6aTxK+6hdb9edW3Sl+7Kbpt26ci4ua/bNXOUol2YfmQCX/oGGOsR0
clJKmqniPq5a/ggezxqkAqHSROVSh/lpub3DecWUS2sQ80iND3XICPvjgxeY0jqkTeD9VFLpaI6gpNZnjrtcKR4+kwHnDZ1ztDDblsKsYr4I4uuvXUH8C05T
KUfFcnb9ZpLLxx+KE4l5SZWKyi+ayq+al/7Pf/0xJXqOKr1zLnws5ERZ6fUgrEuxLiAfqtZh8iU1lkSKxykXVauY/M3q8oXFx6p+Yfn0SryocOGRGgY2Jd1x
QGAyny1M1PpGjmralJ+dWG9K+MiMG5fskK/4j+9/CQmqR7xgTidbmBj4XDNPugpj5sbMjZlvspk3QJG7eSPMzL4LE/dunPzuW78J/GzvRPLsdwgJ0m77Php4
AaEgkORsXjzROO8NNF8G/RbXc6r8aAeoxLvr2Y3Fv/YcjbPeXmtflrN+T8gngWLoKNBhYh4SHxJ3J5SOkj7yfEkOUAT9+5f/GA+4HTZhPKDxgMYDvhdrN9PV
92u6czx5DKxL0D24EUX3hBLWBTbr040bfzeGbTz1zpl7AzpzTXjpSxkOrWWuqzdA7iqQjgwLHQgJJTH814BpwNxEMPfNrTkzJDImve0mXU+W9uslnT2szMTm
/Vqxcdc7Z9tmYmOA3Cgg/9/40YBpwFwLmHvkp2Y2hfGDHLvxsMtmrZ89mXOBT3YB4pWdscb3YB+17Jtz59ZG3+xsDwVUb186r3pwfmGSj96i5zV97Pb2sfOf
JnSYIg88RANACoRLYkCunoHGRC+cCaOAhCjgFBQFUUHbB+548xuD7vaie3atYI8zoCDSQAklLlKRDHS8JIwEv4MMUKSgsmxISwZSA+kCkCr48f1vSsIuIE78
ClJLfzzbkGhIXIzExJMbEA2I6wWRD+5BGQwNhhs48xnpac4dUNLrjQE1ExxD6JpWvFKEFaHzJjRbyKTZLW6HmAzhEZU6WCTBBZdUUAt3iQwoQXc8piC6gGKs
evBAqE9WcofJROxNxH5JEfujffQ/+7xd0/H665a9d92wa/YNOndqdgM5zcua3bxcBdJlE7rfNk7fuCu+TZ6AmX2MdSpM/3xAdPuQNWPaXYA2XdmIXEKBIQWM
yCAadBNau8C2mE4zut0ZOrN1t3qP7REMOgSFMLiL/NmutoIQ0yv5zJ0lw+ral+0t/XmkFUBoOswdg3AlM3vjtQ2EC0Xyr6edNSNIwj0FF93z5N0ZMe9lmwcw
gmIYSZ1NBtPzJwiB6rtUMiAijcESGaxmtZMJX5nw1ZLCV8f76Suakpc1/db4kiw2raOG3XJ+14EsJ1mH2rbr9etXvsvLvExmq+F7sy1bmIbiQN9HBckliRFL
9hCWZOkzp3ld6bEJm24boivaAmzDUTOTdAPb6mAzzvcdwmZGbNsAzYpHbOnyDiIDgh5ARNktxWT+mwziwgjCkK9k7HZixm7bBus6Ij31lMg8MjOsuKLwTPaL
gAtYTRxnuQCbEaFBeNsRNkMGg/CqETbRdBNNX1I0/WQfXf126zS+OFNR9Xaz1f52fYO+2X86n+1XRtEXpvrADI63DdV1dMvf4IF0YOFu+SpShELMk00H00D9
ajrp5eJshsoG6N0C2gycDdBvArQJAm8DmCsNAp9zGSDeIVIvhE6DwDEXPoT5sinBHy17Xrt+1mG4xuqM1S3R6j4RgXuKi2S9TAy9iJEYjSLK5ZO1MmtXzLs2
t/eN6SWR3OUKKbj3STjen0ACAwPpGZpPqcSeysrF/TGhDI/UV+hmb6zsd5sP6Wb9pdKH4nFydlWrdHx6cJpnqIPQwOKOqlonxQ86iyDdQFWt06OE126ksnCO
Lo3BH/9QvF+1DsuJ2A7nk1zpzvu60oPDvJ5GFLbSdnZCVbV87JGxKXW4CL8KPt7rf+qdmwqPlO7FPEX4eAN9KlpuetjnXvayzuwtBLgDEVW5DX4lyguq1sFx
uk1/AKKZb9ufaj5XYkE32o+TLz73ohAzdfYPUEsHCPEdDB3vCAAAAZ0AAFBLAwQUAAgICADyUmJdAAAAAAAAAAAAAAAADwAAAHdvcmQvc3R5bGVzLnhtbN2a
3W7bNhTH7/cUgq62C8eSrPoLVYrMQ9CsgTfUKXpNy7TNRSI1kqrjXm3DsA3oA/Suz5B2GLZ2SJ6BfqOBsmTLktg6tpJGu3Gsc6Kjc87/R0oW+fDRhe9pLyBl
iGBHNw8MXYPYJSOEJ47+7Oy41tY1xgEeAY9g6OhzyPRHh188nHUZn3uQaRe+h1l35uhTzoNuvc7cKfQBOyABxBe+NybUB5wdEDqpzwgdBZS4kDGEJ75Xtwyj
WfcBwnoSxrRzgXzkUsLImB+4xK+T8Ri5MApVtwzTiL75XhLAd7dJxAf0PAxqLvEDwNEQeYjPo2R0zXe7JxNMKBh60NFnpq0fPpx1R8T9Bo5B6HEmD+n3ND6M
j6I/xwRzps26gLkIOfopGkIKOCJYG0CKxro2606PMFO4IGD8iCHg6H3CydKu9b59og160u0yRz+mEA4AZnpdXo+91GbdF8BzdMtOLD2WtXkATxIbxLVng81r
vZzWen1pGqIRcvQpqp305Yn1uKx6ttggexRdOAwCChk7Cjl5PA+mEK/y4DSEccAgDpgOUc/1NsJKm3X5PICOHgAKJhQEU5lj5DoZyQ5RH3iRMhj4MLlWbI7q
/vE40rueynKGRmTWI5hT4kV2WXNyrhG3MAAuijrmIQyfhhICEHKixxZHt1rNqF9wTCiU50nFxxxSR7cMI12qkowe8NCQohQQKctam5RRqn+GfMi0PpxpT4kP
8DJfl3iEJjVEiWbZsArYsPJs0LD29NkaBEBrg6MiVDbZiBTZVrXHEMhpxczpFjs0c5nWEDA4+g4XqYrhBU/sX5PR/AxecKXeOPSXX5D3wsvojEP/ZJTYzLiq
1QlbUGAbaQqs9gYH7fgqJOTy308zl/8kIFmp16AUeNYKFTiV4AyXnz0W/T2HdNVvK4uQ3c4jtLTtSYKlJMG6AxLMz0uCeT9JWMveaOZlX9r2lL2hlL1xB7Jb
n1d2677LbrUKbhit7WR3p4ACl0O6Ifvz5+1+6FsvjZzua09OQkVjBnN/SLxUP9YGWWl8lC3JKCP9/H1r7dk2/R4JKYJUapG++29aZSFp061Uk597155tq3mO
8ESOW5aqZcMmK1kbbqEOWwmVXQWobCVUdgWhspVQ2ZWCqqmEqlkFqJpKqJoVhKqphKpZKahaSqhaN4Dq1p8L9i1ShV7rDtDbN3cVaK1bBW3frPNP02tP6XPV
fsm2lWOgXYWJta2ku13BibWt5L1dqYm1o4SqUwWoOkqoOhWEqqOEqlMpqExDSVXkuvdYmYaSq8j1P3ngMA0lcJGrQsQ11MQ1KkFcQ01co4JTmdlQo9WoCFoD
+cXMyyLeLH4WV+JavIs+32uLPxY/iX8Wvy5+0cSleCv+FpeL38Sloshd0ylI5LW4FH+Ka/FvlMy1+KCZmngtrsSl+HB/Jqk7Wy4p7luew4K+WRXoWzmLC8VN
yv8OKmhSo1JNKv9V/IBTgie5TsVmVUvS+e259qNa+il34eccwqCfOiHZhJBe2Fmt3NjplRvT2m6FNr2DQ+7IKN7bEXuyWzsAZtvu7CiYS6y9ll5XvcsKIR3a
uqsfkSLZ9LHPVgnTLurzrkWdIpYvKDIW1bKJT2pXSpHeWXV2TbEHAslELsvE/qmmF1Ce7Lo5RRj2Q38IKVMwLqm+AeN5ItHyMz9DKXce7dqnEzyCF7kuLa2l
9ej25V4+eRXcuN+It4tXi9/F1eKVeK99Kd6Jv8Tbr3YqrZQ16vuwFH2bPJ3JjXxy0xfEnOXkiLzayr2DCulNZckpY+Cx5H6zDX971aa6sS5L+9jtdbM1N51l
fnCTOC7E8jmjCKabPTngKLxMt+DnmOq3WDbx3cIrl8PLCa96SZ97Rb9beFu17lpO+AeK8A/KCd9ULfCVE76lWiApJ3xb9Ra9nPAd1fvUcsKb6tecJV1AOXBL
GrkFN9mVo5wLqAavWdLoNVXD1/zI+E2+scP/AFBLBwjig2XtvgUAAMMvAABQSwMEFAAICAgA8lJiXQAAAAAAAAAAAAAAABIAAAB3b3JkL251bWJlcmluZy54
bWztm91u0zAYhs+5iigSh2t+m5Zo2YRAE+MAIRji2E3d1sI/le00G4fcDJfAZXELKF7aNdtq0joddPVROn/+bL/vIuXJK+X0/JpgZwG5QIxmbtDzXQfSnI0R
nWbul6uLk6HrCAnoGGBGYebeQOGen704LVNakBHkiE6da4KpSMvMnUk5Tz1P5DNIgOixOaTXBE8YJ0CKHuNTr2R8POcsh0IgOiXYC30/8QhA1K2XYZlbcJrW
a5wQlHMm2ESe5IykbDJBOawvyw7eZuPblrcsLwik8nZbDjGQiFExQ3OxXG2h239B8HIeydtsSwD/Vsyr3jmQaIQwkjdq8+UyZRA/WGe1Zy9npD65cs4L/cBX
v6pzkDy9nFLGwQjDzC2D2D07LVMwEpKDXH4oiNP463KcuYGaghfYKVOEFzhzfTUiJODSKdMFwNUkrxqbf5Y3GC4H30FQ3RN1jRbkgqwaKKPwdlwUk8ndqJwh
Or0t4AW+gterjtXg+3w5pI5Q7/yRVxcJRqK+rtYsiOuU6ZyJ6uTe2al3Nw3RsVMrqYpOmc4Anar7eDlVLeypje/7EGznQ/hcfQi38yF6rj5EG314flrjI9La
PyKtyRFpHRyR1uGz1uo1qOWvSBNugTRNe0YFxlA+6sPvH7+6sGIQas2oyut2REnDkDLl9eWCUSkq6SJHKHM/35ARw6r1NRWNgVw0yojKzB3DCShwfXDxfXnQ
1dn4LlTU2krWhZFBHGudVPVdrHzDCo4gdz7Acs3Pe6OVqfcnmjq7mbO2uEl/duFtGCRab1V9F2+/IjqtGFGsOdsYq3xtTjJ1tS21PYGrw6He1ap+IK625cP9
uxolvtZVVT8QV9uS6P5djSP9c0rVD8TVtsy7f1f7vv6ZpeoH4mpbun4CVwf6p5WqH4irbTl+/64msf5pper/ratbvjFEO78xjGGOCMCP/ideBr1//8pgRvFa
eWEn8kxB3gymtQKjTgSa0rQZ12oFxt0INARbM8TUCux3ItCUMc1oTysw6USgKe6ZgZdW4KATgabkZcZAWoHDbgQaQpAZjmgFvupEoCmP7EgG8QYyaI1jJ12I
30tmeIUIFFV65XxiBNA1HHukUkHZYw330cwQxPo2un3S6Nbf0sr9380757ZPcjvbxNYmtjaxtYmtTWxtYmsTW5vY2sT2HyW2iU1sbWJrE1ub2NrE1ia2NrG1
ie2KDAaWDCwZWDKwZGDJwJKBJYPjIgOqiICuf9rawIOGck/NfNAWbm4LNW3R5rZI0/bgE927tljT1t/c1te0JZvbEk3bYHPbYL3NW/sG/OwPUEsHCO7QzobT
AwAAST4AAFBLAwQUAAgICADyUmJdAAAAAAAAAAAAAAAAEgAAAHdvcmQvZm9udFRhYmxlLnhtbNWUQU/jMBCF7/wKy/c2aSVQtyJFCMQJcaAgzlNn0oxke6IZ
t2n//appewAiVLG57M3y2G8+v3ny7d0ueLNFUeJY2Mk4twaj45LiurDvb0+jmTWaIJbgOWJh96j2bnF1284rjknNLvio87awdUrNPMvU1RhAx9xg3AVfsQRI
OmZZZy1L2Qg7VKW4Dj6b5vlNFoCiPcnIJTJcVeTwkd0mYExHEUEPiThqTY3axYnOtPMIAQv7RgHVvGBrXjlA7A64GkTxcGYLvrB5bs1xE1xCWWIqbEux5FZH
k+n11GadKgTy+/Md6cS6QkPJ1ef9LQjByuOhlB1RviEt92HFvpdk8F73QtDf6heP1pZUfwnyTCuUblBmiUJVxwQ+vUDAs87XWWUXcpPyaDa7/jOaDG3fA3ha
CfUZ6NyPBvai/IuBD7wRQjnYM9Q8A5cofdaUWMHGp59wPiiuDz+FXp5j2CQeID0QtS88x6QPE5n/ZU4V7bD8BHNa6OIvUEsHCEb+XQx2AQAA3gUAAFBLAwQU
AAgICADyUmJdAAAAAAAAAAAAAAAAEQAAAHdvcmQvc2V0dGluZ3MueG1sZZAxbsMwDEX3nkLgXsvu0AZClGxFl05JD6DKtCNAIgWJjpKevkiNIEM3gu8Dj5/b
/SVFdcZSA5OFoetBIXkeA80Wvo7vzxtQVRyNLjKhhStW2O+ets1UFAk0V3VJkappFk4i2Whd/QmTqx1npEuKE5fkpHZcZt24jLmwx1oDzSnql75/1ckFgt22
mR/mpJrJWDySWBj6HvQNjDi5JcrRfR+Es2rm7KKFt36zYrcIf1zzCclJYLpzKQuuAc8pO3lMh/V21Qy5hBbWbfgOMcj1k0cE1cxSwr9OKfjClSfpPCfN0xQ8
/rWCu3QYbkr9cOrHq3a/UEsHCLTAy9DzAAAAbwEAAFBLAwQUAAgICADyUmJdAAAAAAAAAAAAAAAAFQAAAHdvcmQvdGhlbWUvdGhlbWUxLnhtbN2Vy27bMBBF
9/0KYvYNJSs2HCN0UCQ1ugjQRdrux9RIYsKHQDIP/31hyrFlS0WKokCRciMOee7lkBxJl1cvRrMn8kE5KyA/y4CRla5Uthbw/dvq4xxYiGhL1M6SgA0FuFp+
uMRFbMgQezHahgUKaGJsF5wH2ZDBcOZasi9GV84bjOHM+ZqXHp+VrY3mkyybcYPKwk7vf0fvqkpJunHy0ZCNnYknjVE5GxrVBmAWDQn4mkBYvib5WdNWEbYD
Uvs7mTLv2Fu19tQTlA/59hF8vb7Wnj2hFpClBnx5yfeAjkOuSm3H7YDyYfKW36TzG3InfglAKcmOrJ3PsciKHduDuu5IDsXsAo/5nn8x4LEo6MS/OPDnA35O
WXHif37gpwNeXlzI/Zn0oK47G+EneU5HfIIarezD6InTK71HKqe/jOLTaY7z9Q4/ULxXPp3exqNi6tWRwXvnV87GdLkYlWVx01KFkgR88go1sFZF2azQKL0R
kAGTDfpAUUC+XRoXhD3NDd3jj0d2hza8rZThz5T8JHGj7DvdxSFx3r+odG2mHyit7+JG021ImwxOq3KltE5BwvZl0TbX2kNy3M900ZHonzvw4ba0PY7Ys4BZ
Md0eHbYCKo0RmDRtKSDYGhjq2gqQ0adibn2INxiaLoW0UndDRkXyu++TfZ/O/PRwqKpIxl+MHMLbEDuT0dm/D/OxzNb16v+s39ON8aPXlg9+7K8jy59QSwcI
9rDxgiACAADRCAAAUEsDBBQACAgIAPJSYl0AAAAAAAAAAAAAAAATAAAAW0NvbnRlbnRfVHlwZXNdLnhtbL2VP0/DMBDFdz5F5BUlbhkQQkk78GeEDmVGrnNJ
DPbZsq8l/fbIaVShqjSFFhYPPr/3e3e25HzaGp2swAdlsWDjbMQSQGlLhXXBXuaP6Q2bTi7y+dpBSFqjMRSsIXK3nAfZgBEhsw6wNbqy3ggKmfU1d0K+ixr4
1Wh0zaVFAqSUogeb5PdQiaWm5KElwA23NZold5tzEVUw4ZxWUpCyyGOV79V50OGAcIXlTrq0T5Z50N2Z0CgXLr8nOKx3AMrEzuL+fsWbg/2SrsAn+fMKvFcl
JDPh6UkYKBh/jZ3w7Mz97COVVs68dYFL6yE7PPgDvKhOnbcOPCk4jiic+znQVpWSUFq5NICUQRx0CeWR7A/ry364W4vW6P8YdIf+Cj2p7+jmvJUQgsLa6Gxb
MULhYI5Aaw3h/Ck2voN4XJoFeIX1+RNsrQdDVBZpLhb6F69+KMTWevgigEhh/RdX0TsPRqAGDGzW8ckxOpseeZHz7p+YfAJQSwcIPHoSkHIBAABWBgAAUEsB
AhQAFAAICAgA8lJiXZitxQrdAAAARAIAAAsAAAAAAAAAAAAAAAAAAAAAAF9yZWxzLy5yZWxzUEsBAhQAFAAICAgA8lJiXdbRhBqiAQAAFwMAABEAAAAAAAAA
AAAAAAAAFgEAAGRvY1Byb3BzL2NvcmUueG1sUEsBAhQAFAAICAgA8lJiXdWiWh8AAQAAowEAABAAAAAAAAAAAAAAAAAA9wIAAGRvY1Byb3BzL2FwcC54bWxQ
SwECFAAUAAgICADyUmJdKQsEYOgAAAAcAwAAHAAAAAAAAAAAAAAAAAA1BAAAd29yZC9fcmVscy9kb2N1bWVudC54bWwucmVsc1BLAQIUABQACAgIAPJSYl3x
HQwd7wgAAAGdAAARAAAAAAAAAAAAAAAAAGcFAAB3b3JkL2RvY3VtZW50LnhtbFBLAQIUABQACAgIAPJSYl3ig2XtvgUAAMMvAAAPAAAAAAAAAAAAAAAAAJUO
AAB3b3JkL3N0eWxlcy54bWxQSwECFAAUAAgICADyUmJd7tDOhtMDAABJPgAAEgAAAAAAAAAAAAAAAACQFAAAd29yZC9udW1iZXJpbmcueG1sUEsBAhQAFAAI
CAgA8lJiXUb+XQx2AQAA3gUAABIAAAAAAAAAAAAAAAAAoxgAAHdvcmQvZm9udFRhYmxlLnhtbFBLAQIUABQACAgIAPJSYl20wMvQ8wAAAG8BAAARAAAAAAAA
AAAAAAAAAFkaAAB3b3JkL3NldHRpbmdzLnhtbFBLAQIUABQACAgIAPJSYl32sPGCIAIAANEIAAAVAAAAAAAAAAAAAAAAAIsbAAB3b3JkL3RoZW1lL3RoZW1l
MS54bWxQSwECFAAUAAgICADyUmJdPHoSkHIBAABWBgAAEwAAAAAAAAAAAAAAAADuHQAAW0NvbnRlbnRfVHlwZXNdLnhtbFBLBQYAAAAACwALAL8CAAChHwAA
AAA=
"""
WR_TEXT = 1500
WR_LIST = ("results", "problems", "tasks")
# Bo'lim sarlavhalari (namunadagidek) — tahrirlash mumkin: {kalit: (namunadagi boshlanishi, sukut bo'yicha matn)}
WR_HEADS = {"h1": ("1. UMUMIY", "1. UMUMIY KO‘RSATKICHLAR"), "h3": ("3. TARBIYA", "3. TARBIYA VA MAKTAB MUHITI"),
            "h5": ("5. QABUL", "5. QABUL VA OTA-ONALAR BILAN ISHLASH"), "h6": ("6. HAFTANING", "6. HAFTANING ENG MUHIM NATIJALARI VA MUAMMOLARI"),
            "h6a": ("Haftaning 3 ta", "Haftaning 3 ta asosiy natijasi:"), "h6b": ("Hal etilishi zarur", "Hal etilishi zarur bo‘lgan 3 ta muammo:"),
            "h7": ("7. KEYINGI", "7. KEYINGI HAFTANING USTUVOR VAZIFALARI")}


def _wr_dates(week: str):
    ws = datetime.strptime(week, "%Y-%m-%d").date()
    return ws, ws + timedelta(days=5)


def _wr_dfmt(iso: str) -> str:
    try:
        return datetime.strptime(iso, "%Y-%m-%d").strftime("%d.%m.%Y")
    except (TypeError, ValueError):
        return ""


def _wr_default_name(f, t) -> str:
    return f"Haftalik hisobot {_wr_dfmt(f)}–{_wr_dfmt(t)}"


async def _wr_defaults(week: str) -> dict:
    ws, we = _wr_dates(week)
    last = await db.fetchrow("SELECT data FROM weekly_reports WHERE week < ? ORDER BY week DESC LIMIT 1", week) \
        or await db.fetchrow("SELECT data FROM weekly_reports ORDER BY week DESC LIMIT 1")
    prev = json.loads(last["data"]) if last else {}
    return {"doc_name": _wr_default_name(ws.isoformat(), we.isoformat()), "org": prev.get("org") or "YUKSALISH MAKTABLARI",
            "title": prev.get("title") or "MMIBDO‘NING HAFTALIK HISOBOTI", "filial": prev.get("filial") or (SCHOOL_NAME or ""),
            "mmibdo": prev.get("mmibdo") or "", "from": ws.isoformat(), "to": we.isoformat(),
            "students": "", "attendance": "", "new_n": "", "new_names": [], "left_n": "", "left_names": [],
            "discipline": "", "appeals": "", "a_talim": "", "a_tarbiya": "", "a_ovqat": "", "a_xojalik": "", "resolved": "", "unresolved": "",
            "adm_requests": "", "visits": "", "risk_n": "", "risk_names": [], "retention": "",
            "results": ["", "", ""], "problems": [{"p": "", "c": ""} for _ in range(3)], "tasks": [{"t": "", "r": ""} for _ in range(3)],
            "office_help": "", "conclusion": "", "submitted": now_local().date().isoformat(),
            **{k: (prev.get(k) or v[1]) for k, v in WR_HEADS.items()}}


def _wr_clean(d: dict, base: dict) -> dict:
    """Kelgan ma'lumotni tozalash: faqat ma'lum maydonlar, uzunlik cheklovi."""
    out = dict(base)
    txt = lambda v, n=WR_TEXT: str(v if v is not None else "").replace("\r", "").strip()[:n]
    for k, v in base.items():
        if k not in d:
            continue
        x = d[k]
        if k.endswith("_names"):
            out[k] = [txt(n, 80) for n in (x if isinstance(x, list) else str(x or "").split("\n")) if txt(n, 80)][:40]
        elif k == "results":
            out[k] = [txt(y, 500) for y in (x if isinstance(x, list) else [])][:3] + [""] * max(0, 3 - len(x if isinstance(x, list) else []))
        elif k == "problems":
            xs = x if isinstance(x, list) else []
            out[k] = [{"p": txt((y or {}).get("p"), 500), "c": txt((y or {}).get("c"), 500)} for y in xs][:3]
            out[k] += [{"p": "", "c": ""}] * (3 - len(out[k]))
        elif k == "tasks":
            xs = x if isinstance(x, list) else []
            out[k] = [{"t": txt((y or {}).get("t"), 500), "r": txt((y or {}).get("r"), 500)} for y in xs][:3]
            out[k] += [{"t": "", "r": ""}] * (3 - len(out[k]))
        elif k in ("from", "to", "submitted"):
            v_ = txt(x, 10)
            out[k] = v_ if re.fullmatch(r"\d{4}-\d\d-\d\d", v_) else ""
        elif k in WR_HEADS:
            out[k] = txt(x, 150) or WR_HEADS[k][1]
        elif k == "doc_name":
            out[k] = re.sub(r"[\\/:*?\"<>|\n]+", " ", txt(x, 120)).strip()
        else:
            out[k] = txt(x)
    return out


async def _wr_auto(f: str, t: str) -> dict:
    """Botdagi ma'lumotlardan taklif: o'quvchilar soni, davomat %, ota-onalar murojaatlari."""
    groups = {g["chat_id"] for g in await db.all_groups()}
    kids = [c for c in await db.fetch("SELECT id, group_id FROM children") if c["group_id"] in groups]
    rows = [r for r in await db.fetch("SELECT status, group_id, day FROM attendance WHERE day BETWEEN ? AND ?", f, t)
            if r["group_id"] in groups and not att_off(r["day"])]
    pres = sum(1 for r in rows if r["status"] == "present")
    fb = [r for r in await db.fetch("SELECT from_role, answered_at, created_at FROM feedback WHERE created_at >= ? AND created_at <= ?",
                                    f, t + " 23:59") if r["from_role"] == "parent"]
    return {"students": len(kids), "attendance": round(pres * 100 / len(rows), 1) if rows else None, "att_marks": len(rows),
            "appeals": len(fb), "resolved": sum(1 for r in fb if r["answered_at"])}


async def _wr_suggest(f: str, t: str) -> dict:
    """Bot ma'lumotlaridan haftaning asosiy natijalari va hal etilishi zarur muammolar bo'yicha takliflar."""
    try:
        fd, td = datetime.strptime(f, "%Y-%m-%d").date(), datetime.strptime(t, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return {"results": [], "problems": []}
    td = min(td, now_local().date())
    if td < fd:
        return {"results": [], "problems": []}
    groups = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    kids = [dict(c) for c in await db.fetch("SELECT id, name, group_id FROM children") if c["group_id"] in groups]
    res, prob = [], []
    nf = lambda n: f"{n:,}".replace(",", " ")
    # kunlik vazifalar
    if kids:
        sc = await period_scores(kids, fd, td)
        pf, pt = fd - timedelta(days=7), td - timedelta(days=7)
        sp = await period_scores(kids, pf, pt)
        avg = round(sum(x["pct"] for x in sc.values()) / len(sc)) if sc else 0
        pavg = round(sum(x["pct"] for x in sp.values()) / len(sp)) if sp else 0
        byg: dict = {}
        for k in kids:
            byg.setdefault(k["group_id"], []).append(sc.get(k["id"], {}).get("pct", 0))
        gavg = sorted(((round(sum(v) / len(v)), groups[g]) for g, v in byg.items() if v), reverse=True)
        if avg:
            d_ = avg - pavg
            res.append((avg + (10 if d_ > 0 else 0), f"Kunlik vazifalar bajarilishi o‘rtacha {avg}% bo‘ldi" + (f" (o‘tgan haftadan {d_:+d}%)" if pavg and d_ else "") + "."))
        if gavg and gavg[0][0] >= 70:
            res.append((gavg[0][0] - 5, f"Eng faol sinf — {gavg[0][1]} ({gavg[0][0]}%)" + (f", undan keyin {gavg[1][1]} ({gavg[1][0]}%)" if len(gavg) > 1 else "") + "."))
        if avg and pavg and avg < pavg - 3:
            prob.append((pavg - avg + 40, f"Kunlik vazifalar bajarilishi o‘tgan haftaga nisbatan {pavg - avg}% pasaydi ({avg}%).",
                         "Sinf koordinatorlari pasaygan o‘quvchilar ota-onalari bilan bog‘lansin; haftalik natijalar sinf guruhlarida e’lon qilinsin."))
        if gavg and gavg[-1][0] < 60 and len(gavg) > 1:
            prob.append((60 - gavg[-1][0] + 30, f"{gavg[-1][1]}da vazifalar bajarilishi past — {gavg[-1][0]}%.",
                         f"{gavg[-1][1]} koordinatori bilan alohida suhbat; ota-onalar majlisida natijalar muhokamasi."))
    # davomat
    rows = [r for r in await db.fetch("SELECT child_id, status, group_id, day FROM attendance WHERE day BETWEEN ? AND ?", fd.isoformat(), td.isoformat())
            if r["group_id"] in groups and not att_off(r["day"])]
    if rows:
        pres = sum(1 for r in rows if r["status"] == "present")
        rate = round(pres * 100 / len(rows), 1)
        unex = [r for r in rows if r["status"] == "unexcused"]
        if rate >= 90:
            res.append((rate - 5, f"Haftalik o‘rtacha davomat {rate}% ni tashkil etdi."))
        else:
            prob.append((95 - rate + 30, f"Haftalik davomat past — {rate}%.", "Sababsiz qoldirganlar ota-onalari bilan suhbat; har kuni ertalab davomat nazorati."))
        if unex:
            cnt: dict = {}
            for r in unex:
                cnt[r["group_id"]] = cnt.get(r["group_id"], 0) + 1
            worst = max(cnt.items(), key=lambda x: x[1])
            kids_n = len({r["child_id"] for r in unex})
            prob.append((len(unex) * 3 + 20, f"Sababsiz dars qoldirish: {len(unex)} holat ({kids_n} nafar o‘quvchi), eng ko‘p — {groups[worst[0]]} ({worst[1]}).",
                         "Sababsiz qoldirgan o‘quvchilar ota-onalari maktabga taklif qilinsin; takrorlansa — tarbiyaviy suhbat."))
    # kitobxonlik
    pg = await db.fetchrow("SELECT COALESCE(SUM(pages), 0) AS s FROM book_log WHERE day BETWEEN ? AND ?", fd.isoformat(), td.isoformat())
    fin = await db.fetchrow("SELECT COUNT(*) AS n FROM books b JOIN children c ON c.id = b.child_id WHERE c.group_id != 0 AND b.finished BETWEEN ? AND ?", fd.isoformat(), td.isoformat())
    pages, fin_n = int(pg["s"] or 0), int(fin["n"] or 0)
    if pages:
        res.append((min(95, 55 + pages // 500), f"O‘quvchilar hafta davomida {nf(pages)} bet kitob o‘qidi" + (f", {fin_n} ta kitob tugatildi" if fin_n else "") + "."))
    # musobaqa
    for cn in await db.fetch("SELECT title FROM contests WHERE end_day BETWEEN ? AND ?", fd.isoformat(), td.isoformat()):
        res.append((70, f"«{cn['title']}» musobaqasi yakunlandi, g‘oliblar aniqlandi."))
    # murojaatlar
    fb = await db.fetch("SELECT answered_at, created_at FROM feedback WHERE created_at >= ? AND created_at <= ?", fd.isoformat(), td.isoformat() + " 23:59")
    if fb:
        ans = sum(1 for r in fb if r["answered_at"])
        if ans == len(fb):
            res.append((60, f"Kelib tushgan {len(fb)} ta murojaatning barchasiga javob berildi."))
        else:
            prob.append(((len(fb) - ans) * 5 + 25, f"{len(fb) - ans} ta murojaatga hali javob berilmagan.", "Murojaatlarga 48 soat ichida javob berish tartibi joriy etilsin; mas’ul belgilansin."))
    # e'tibor kerak bolalar va bog'lanmaganlar
    try:
        att = await attention_list(list(groups), acked=False)
        n_att = sum(len(v) for v in att.values())
    except Exception:
        n_att = 0
    if n_att:
        prob.append((n_att * 2 + 20, f"{n_att} nafar o‘quvchi bir necha kundan beri kunlik vazifalarni yubormayapti.",
                     "Koordinatorlar shu o‘quvchilar ota-onalari bilan shaxsan bog‘lansin, sababi aniqlansin."))
    linked = {r["child_id"] for r in await db.fetch("SELECT DISTINCT child_id FROM child_parents")}
    unl = sum(1 for k in kids if k["id"] not in linked)
    if kids and unl * 100 / len(kids) >= 10:
        prob.append((unl + 15, f"{unl} nafar o‘quvchining ota-onasi botga ulanmagan ({round(unl * 100 / len(kids))}%).",
                     "QR plakatlar orqali ulanish; ota-onalar majlisida yo‘riqnoma berish."))
    res.sort(key=lambda x: -x[0]); prob.sort(key=lambda x: -x[0])
    return {"results": [x[1] for x in res[:6]], "problems": [{"p": x[1], "c": x[2]} for x in prob[:6]]}


def _wr_week(q) -> str:
    w = str(q.get("week") or "")
    try:
        d = datetime.strptime(w, "%Y-%m-%d").date() if w else now_local().date()
    except ValueError:
        raise ApiError("Haftani tanlang.")
    return week_start(d).isoformat()


def _wr_need(request, write=False):
    uid = request["user"].id
    if is_director(uid):
        return
    if not write and is_viewer(uid):
        return
    raise ApiError("Haftalik hisobotni bosh koordinator to‘ldiradi.", 403)


async def api_wreport_get(request: web.Request):
    _wr_need(request)
    week = _wr_week(request.query)
    base = await _wr_defaults(week)
    r = await db.fetchrow("SELECT * FROM weekly_reports WHERE week=?", week)
    data = _wr_clean(json.loads(r["data"]), base) if r else base
    if not r:                                          # yangi hisobot: o'quvchilar soni va davomat — botdan (tahrirlash mumkin)
        a0 = await _wr_auto(data["from"], data["to"])
        data["students"] = str(a0["students"] or "")
        data["attendance"] = str(a0["attendance"]) if a0["attendance"] is not None else ""
    saved = [{"week": x["week"], "name": (json.loads(x["data"]).get("doc_name") or ""), "updated_at": x["updated_at"], "exported_at": x["exported_at"]}
             for x in await db.fetch("SELECT week, data, updated_at, exported_at FROM weekly_reports ORDER BY week DESC LIMIT 60")]
    cur = week_start(now_local().date())
    weeks = [(cur - timedelta(days=7 * i)).isoformat() for i in range(-1, 20)]
    return web.json_response({"week": week, "data": data, "saved": bool(r), "updated_at": r["updated_at"] if r else None,
                              "exported_at": r["exported_at"] if r else None, "list": saved, "weeks": weeks, "this_week": cur.isoformat(),
                              "auto": await _wr_auto(data["from"] or week, data["to"] or week), "suggest": await _wr_suggest(data["from"] or week, data["to"] or week),
                              "heads": {k: v[1] for k, v in WR_HEADS.items()}, "can_edit": is_director(request["user"].id)})


async def api_wreport_save(request: web.Request):
    _wr_need(request, write=True)
    body = await request.json()
    week = _wr_week(body)
    data = _wr_clean(body.get("data") or {}, await _wr_defaults(week))
    if not data["doc_name"]:
        raise ApiError("Hujjat nomini yozing.")
    if body.get("delete"):
        await db.execute("DELETE FROM weekly_reports WHERE week=?", week)
        return web.json_response({"ok": True})
    now_s = now_local().strftime("%Y-%m-%d %H:%M")
    await db.execute("INSERT INTO weekly_reports(week, data, updated_at, updated_by) VALUES(?, ?, ?, ?) "
                     "ON CONFLICT(week) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at, updated_by=excluded.updated_by",
                     week, json.dumps(data, ensure_ascii=False), now_s, request["user"].id)
    return web.json_response({"ok": True, "updated_at": now_s, "data": data})


def build_wreport_docx(d: dict) -> bytes:
    """Namuna Word faylni kiritilgan ma'lumotlar bilan to'ldiradi (shakl, shrift va tartib o'zgarmaydi)."""
    import base64, copy
    from io import BytesIO
    from docx import Document
    doc = Document(BytesIO(base64.b64decode("".join(WR_TEMPLATE.split()))))
    P = doc.paragraphs
    find = lambda pre: next(p for p in P if p.text.strip().startswith(pre))
    num = lambda v: str(v).strip() if str(v or "").strip() else ""

    def put(run, text):
        """Matn (qator o'tishlari bilan) — run ichidagi eski matn va <w:br> o'rniga."""
        r = run._r
        for el in list(r):
            if el.tag.endswith("}t") or el.tag.endswith("}br"):
                r.remove(el)
        lines = str(text).split("\n")
        for i, ln in enumerate(lines):
            if i:
                run.add_break()
            run.add_text(ln)

    def labeled(pre, value):            # «Yorliq:» (qalin) + qiymat
        p = find(pre)
        rs = p.runs
        put(rs[1], " " + value if value else " ")
        for x in rs[2:]:
            x._r.getparent().remove(x._r)

    def whole(pre, text):               # bitta run — butun matn
        p = find(pre)
        rs = p.runs
        put(rs[0], text)
        for x in rs[1:]:
            x._r.getparent().remove(x._r)
        return p

    def pairs(pre, items):              # «Muammo: …\nChora: …» — 3 ta ketma-ket band
        ps = [p for p in P if p.text.strip().startswith(pre)]
        for p, (a, b) in zip(ps, items):
            rs = p.runs
            put(rs[0], f"{a}")
            for x in rs[1:]:
                x._r.getparent().remove(x._r)
            rs[0].add_break()
            rs[0].add_text(b)

    def names_into(anchor_p, tmpl_ps, names):
        """tmpl_ps — namunadagi «Ism/familiya» qatorlari; ularning birinchisidan nusxa olib, ismlar yoziladi."""
        tmpl = tmpl_ps[0]._p
        prev = anchor_p._p
        for i, n in enumerate(names):
            el = copy.deepcopy(tmpl)
            prev.addnext(el)
            prev = el
            from docx.text.paragraph import Paragraph
            np_ = Paragraph(el, anchor_p._parent)
            rs = np_.runs
            put(rs[0], n + (";" if i < len(names) - 1 else "."))
            for x in rs[1:]:
                x._r.getparent().remove(x._r)
        for tp in tmpl_ps:
            tp._p.getparent().remove(tp._p)

    for k, (pre, dflt) in WR_HEADS.items():         # bo'lim sarlavhalari
        p = find(pre)
        put(p.runs[0], d.get(k) or dflt)
        for x in p.runs[1:]:
            x._r.getparent().remove(x._r)
    P = doc.paragraphs
    whole("YUKSALISH", d["org"] or " ")
    whole("MMIBDO‘NING", d["title"] or " ")
    labeled("Filial:", d["filial"])
    labeled("MMIBDO‘:", d["mmibdo"])
    labeled("Hisobot davri:", f"{_wr_dfmt(d['from'])} dan {_wr_dfmt(d['to'])} gacha" if d["from"] or d["to"] else "")
    # 1. Umumiy ko'rsatkichlar (jadval)
    t = doc.tables[0]
    c = t.rows[1].cells[1].paragraphs[0]
    (c.runs[0] if c.runs else c.add_run()).text = num(d["students"])
    c = t.rows[2].cells[1].paragraphs[0]
    att = num(d["attendance"])
    (c.runs[0] if c.runs else c.add_run()).text = (att + ("%" if att and not att.endswith("%") else "")) if att else ""
    for row, nk, lk in ((3, "new_n", "new_names"), (4, "left_n", "left_names")):
        cps = t.rows[row].cells[1].paragraphs
        put(cps[0].runs[0], f"{num(d[nk]) or (len(d[lk]) if d[lk] else 0)} nafar")
        names_into(cps[0], cps[1:], d[lk])
    # 3. Tarbiya va maktab muhiti
    whole("Intizom va tarbiya", f"Intizom va tarbiya bo‘yicha muhim holatlar: {d['discipline']}")
    whole("Ota-onalardan kelib", f"Ota-onalardan kelib tushgan murojaatlar: {num(d['appeals']) or 0} ta:")
    whole("ta’limga oid", f"ta’limga oid: {num(d['a_talim']) or 0} ta")
    whole("tarbiyaga oid", f"tarbiyaga oid: {num(d['a_tarbiya']) or 0} ta")
    whole("ovqatga oid", f"ovqatga oid: {num(d['a_ovqat']) or 0} ta")
    whole("xo‘jalikka oid", f"xo‘jalikka oid: {num(d['a_xojalik']) or 0} ta")
    whole("Hal etilgan murojaatlar", f"Hal etilgan murojaatlar: {num(d['resolved']) or 0} ta")
    whole("Hal etilmagan murojaatlar", f"Hal etilmagan murojaatlar va sababi: {d['unresolved']}")
    # 5. Qabul va ota-onalar bilan ishlash
    whole("Yangi o‘quvchilar bo‘yicha", f"Yangi o‘quvchilar bo‘yicha kelib tushgan murojaatlar: {num(d['adm_requests']) or 0} ta")
    whole("Maktab bilan tanishuvga", f"Maktab bilan tanishuvga kelganlar: {num(d['visits']) or 0} ta")
    rp = whole("Maktabdan ketish xavfi", f"Maktabdan ketish xavfi mavjud o‘quvchilar: {num(d['risk_n']) or (len(d['risk_names']) if d['risk_names'] else 0)} nafar" + (":" if d["risk_names"] else "."))
    names_into(rp, [p for p in P if p.text.strip().startswith("Ism/familiya")], d["risk_names"])
    whole("O‘quvchilarni saqlab qolish", f"O‘quvchilarni saqlab qolish yoki qabulni yaxshilash bo‘yicha amalga oshirilgan ish: {d['retention']}")
    # 6. Natijalar va muammolar
    h = find(d.get("h6a") or WR_HEADS["h6a"][1])
    i0 = next(i for i, p in enumerate(P) if p._p is h._p)
    for k, txt in enumerate(d["results"][:3]):
        p = P[i0 + 1 + k]
        r_ = p.runs[0] if p.runs else p.add_run()
        put(r_, txt or "")
    pairs("Muammo:", [(f"Muammo: {x['p']}", f"Chora: {x['c']}") for x in d["problems"]])
    pairs("Vazifa:", [(f"Vazifa: {x['t']}", f"Kutilayotgan natija: {x['r']}") for x in d["tasks"]])
    labeled("Bosh ofisdan", d["office_help"])
    labeled("Direktorning yakuniy", d["conclusion"])
    labeled("Hisobot taqdim", _wr_dfmt(d["submitted"]))
    bio = BytesIO(); doc.save(bio)
    return bio.getvalue()


async def api_wreport_export(request: web.Request):
    from aiogram.types import BufferedInputFile
    _wr_need(request)
    body = await request.json()
    week = _wr_week(body)
    r = await db.fetchrow("SELECT * FROM weekly_reports WHERE week=?", week)
    if not r:
        raise ApiError("Avval hisobotni saqlang.")
    d = _wr_clean(json.loads(r["data"]), await _wr_defaults(week))
    try:
        data = build_wreport_docx(d)
    except Exception:
        logging.exception("Haftalik hisobot Word faylini tuzib bo'lmadi")
        raise ApiError("Word faylni tayyorlab bo‘lmadi.", 500)
    fname = (d["doc_name"] or "Haftalik hisobot").strip()[:120] + ".docx"
    try:
        await request.app["bot"].send_document(request["user"].id, BufferedInputFile(data, filename=fname))
    except Exception:
        logging.exception("Haftalik hisobotni yuborib bo'lmadi")
        raise ApiError("Faylni yuborib bo‘lmadi. Botga shaxsiy chatda /start yozib, qayta urinib ko‘ring.", 502)
    await db.execute("UPDATE weekly_reports SET exported_at=? WHERE week=?", now_local().strftime("%Y-%m-%d %H:%M"), week)
    return web.json_response({"ok": True, "file": fname})


# ---------------------------- 📅 Haftalik kitoblar — oylik ro'yxat ----------------------------
# Har sinf koordinatori oyda bir marta shu oyda o'qiladigan kitoblarni kiritadi: 4 ta yoki undan kam.
# Haftalar ketma-ketligi yo'q — «1-hafta aynan shu kitob» degan joy yo'q; kitob 1–4 hafta o'qilishi mumkin (taxminiy, ixtiyoriy).
# group_id=0 — eski «butun maktab» yozuvlari (yangisi kiritilmaydi): sinfning shu oyida o'z kitobi bo'lsa, maktabnikini almashtiradi.
WB_MAX_WEEKS = 4            # bitta kitob taxminan necha hafta o'qiladi (1–4)
WB_MONTH_MAX = 4            # bir oyda ko'pi bilan shuncha kitob


def _wb_ym(r) -> str:
    return (r.get("month") if isinstance(r, dict) else r["month"]) or str(r["week"])[:7]


def _ym_title(ym: str) -> str:
    return f"{MONTHS[int(ym[5:7])]} {ym[:4]}"


def _ym_end(ym: str):
    y, m = int(ym[:4]), int(ym[5:7])
    return datetime(y, m, calendar.monthrange(y, m)[1]).date()


def _wb_months() -> list:
    """Kiritish mumkin bo'lgan oylar: o'quv yili ichida, o'tgan oydan boshlab (sentabr–iyun)."""
    t = now_local().date()
    ys = school_year_start(t)
    out, y, m = [], ys.year, 9
    cur = f"{t.year}-{t.month:02d}"
    while (y, m) <= (ys.year + 1, 6):
        ym = f"{y}-{m:02d}"
        if ym >= _ym_prev(cur):
            out.append({"ym": ym, "title": _ym_title(ym), "cur": ym == cur})
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _ym_prev(ym: str) -> str:
    y, m = int(ym[:4]), int(ym[5:7])
    return f"{y - (m == 1)}-{(m - 2) % 12 + 1:02d}"


def _wb_out(r, cur_ym, scope_title="") -> dict:
    ym = _wb_ym(r)
    n = int(r["weeks"] or 1)
    state = "done" if ym < cur_ym else ("now" if ym == cur_ym else ("next" if ym == _ym_next(cur_ym) else "soon"))
    pages = r["pages"]
    end = _ym_end(ym)
    return {"id": r["id"], "group_id": r["group_id"], "scope": "school" if r["group_id"] == 0 else "class", "scope_title": scope_title,
            "title": r["title"], "author": r["author"] or "", "pages": pages, "week": r["week"], "weeks": n, "end": end.isoformat(),
            "label": _ym_title(ym), "month": ym, "state": state,
            "daily": -(-pages // (7 * n)) if pages else None, "weekly": -(-pages // n) if pages else None, "note": r["note"] or ""}


async def _wb_plan(gid: int, cur_ym=None) -> list:
    """Sinfning amaldagi ro'yxati: sinf kitoblari + eski maktab yozuvlari (sinfning shu oyida o'z kitobi bo'lsa — almashtiriladi)."""
    cur_ym = cur_ym if isinstance(cur_ym, str) else now_local().strftime("%Y-%m")
    rows = [dict(r) for r in await db.fetch("SELECT * FROM week_books WHERE group_id IN (0, ?) ORDER BY week, id", gid)]
    cls_m = {_wb_ym(r) for r in rows if r["group_id"] != 0}
    out = []
    for r in rows:
        x = _wb_out(r, cur_ym)
        if r["group_id"] == 0 and _wb_ym(r) in cls_m:
            x["replaced"] = True
        out.append(x)
    return out


async def _wb_stats(gid: int, items: list) -> None:
    """Sinfdagi o'quvchilar: shu kitob javonida bormi, o'qiyaptimi, tugatdimi."""
    kids = [r["id"] for r in await db.fetch("SELECT id FROM children WHERE group_id=?", gid)]
    if not kids or not items:
        return
    cat = await book_catalog()
    mk = ",".join("?" * len(kids))
    books = await db.fetch(f"SELECT child_id, title, author, status, finished FROM books WHERE child_id IN ({mk})", *kids)
    keyed = [(_bk_key(canon_of(cat, b["title"], b["author"])[0]), b) for b in books]
    for x in items:
        if x["state"] == "soon" or x.get("replaced"):
            continue
        k = _bk_key(canon_of(cat, x["title"], x["author"])[0])
        rd, fin = set(), set()
        for kk, b in keyed:
            if kk == k:
                (fin if b["finished"] else rd).add(b["child_id"])
        rd -= fin
        x["stats"] = {"total": len(kids), "reading": len(rd), "finished": len(fin), "none": len(kids) - len(rd | fin)}


# ---------------------------- 🗓 Oylik kitob rejasi (har sinf koordinatori) ----------------------------
# Koordinator oyda bir marta shu oyning kitoblarini (4 tagacha) kiritadi: 20-sanadan keyingi oy ro'yxati so'raladi; kiritilmasa — qayta eslatiladi.
WB_PLAN_DAY = 20            # shu sanadan keyingi oy ro'yxati kutiladi
WB_REMIND_ON = False        # koordinatorga bot eslatmasi — oylik ro'yxat uchun yangi matn tasdiqlanishi kutilmoqda (2026-11-05)
WB_REMIND_DAYS = (20, 25)   # keyingi oy uchun eslatma kunlari; oy boshlangach kiritilmasa — har 2 kunda (1, 3, 5 … 15)


def month_weeks(ym: str) -> list:
    y, m = int(ym[:4]), int(ym[5:7])
    d = datetime(y, m, 1).date()
    d += timedelta(days=(7 - d.weekday()) % 7)
    out = []
    while d.month == m:
        out.append(d)
        d += timedelta(days=7)
    return out


def _ym_next(ym: str) -> str:
    y, m = int(ym[:4]), int(ym[5:7])
    return f"{y + (m == 12)}-{m % 12 + 1:02d}"


async def wb_month(gid: int, ym: str, rows=None) -> dict:
    """Sinfning shu oydagi kitoblari (sinfniki bo'lmasa — eski maktab yozuvlari). need — 1, agar oyga hali kitob kiritilmagan bo'lsa."""
    rows = rows if rows is not None else [dict(r) for r in await db.fetch("SELECT id, group_id, title, author, pages, week, weeks, month FROM week_books WHERE group_id IN (0, ?)", gid)]
    mine = [r for r in rows if _wb_ym(r) == ym and r["group_id"] != 0]
    use = mine or [r for r in rows if _wb_ym(r) == ym and r["group_id"] == 0]
    books = [{"id": r["id"], "title": r["title"], "author": r.get("author") or "", "pages": r.get("pages"), "weeks": int(r.get("weeks") or 1),
              "school": r["group_id"] == 0} for r in sorted(use, key=lambda r: r["id"])]
    past = ym < now_local().strftime("%Y-%m")
    return {"ym": ym, "title": _ym_title(ym), "books": books, "count": len(books), "max": WB_MONTH_MAX,
            "need": 0 if books or past else 1, "covered": len(books), "total": WB_MONTH_MAX, "past": past}


def wb_target_months(t=None) -> list:
    """Hozir kutilayotgan ro'yxatlar: shu oy va 20-sanadan keyin — keyingi oy ham."""
    t = t or now_local().date()
    ym = f"{t.year}-{t.month:02d}"
    return [ym, _ym_next(ym)] if t.day >= WB_PLAN_DAY else [ym]


async def wb_need(gid: int) -> list:
    """[{ym, title, need, covered, total}] — hali kitob kiritilmagan oylar (maktab dam olishida ham so'raladi)."""
    rows = [dict(r) for r in await db.fetch("SELECT id, group_id, title, author, pages, week, weeks, month FROM week_books WHERE group_id IN (0, ?)", gid)]
    out = []
    for ym in wb_target_months():
        m = await wb_month(gid, ym, rows)
        if m["need"]:
            out.append({k: m[k] for k in ("ym", "title", "need", "covered", "total")})
    return out


def wb_remind_text(title: str, needs: list) -> str:
    lines = [f"📅 <b>Oylik kitoblar — {esc(title)}</b>", ""]
    for n in needs:
        lines.append(f"🗓 {n['title']} uchun kitoblar hali kiritilmagan.")
    lines += ["", f"Shu oyda o‘qiladigan kitoblarni kiriting — {WB_MONTH_MAX} ta yoki undan kam.", "Ilova → Kitob → Haftalik kitoblar."]
    return "\n".join(lines)


async def wb_remind_tick(bot: Bot, n: datetime):
    """Har kuni 10:00 dan: eslatma kunlarida ro'yxat kiritilmagan sinf koordinatoriga (WB_REMIND_ON bo'lsa)."""
    if not WB_REMIND_ON or n.hour < 10:
        return
    d = n.date()
    if not (d.day in WB_REMIND_DAYS or (d.day <= 15 and d.day % 2 == 1)):
        return
    day = d.isoformat()
    done = await db.jobs_done_set("wbrem", day)
    groups = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    for r in await db.fetch("SELECT group_id, user_id FROM coordinators"):
        gid = r["group_id"]
        if gid in done or gid not in groups:
            continue
        await db.mark_job("wbrem", gid, day)
        needs = await wb_need(gid)
        ym0 = f"{d.year}-{d.month:02d}"
        needs = [x for x in needs if (x["ym"] == ym0) == (d.day < WB_PLAN_DAY)]     # 20-sanadan — keyingi oy; oy boshida — shu oy
        if needs:
            try:
                kb = InlineKeyboardMarkup(inline_keyboard=[[app_button()]]) if BASE_URL else None
                await bot.send_message(r["user_id"], wb_remind_text(groups[gid], needs), reply_markup=kb)
            except Exception as e:
                logging.info("Haftalik kitob eslatmasi %s ga yetmadi: %s", r["user_id"], e)
            await asyncio.sleep(0.05)


async def _wb_check_month(gid: int, ym: str, title: str, skip_id=None):
    """Oyda 4 tadan oshmasin va bir kitob ikki marta kiritilmasin."""
    rows = [r for r in await db.fetch("SELECT id, title, week, month FROM week_books WHERE group_id=?", gid) if _wb_ym(r) == ym and r["id"] != skip_id]
    gt = (await db.get_group_any(gid) or {"title": "sinf"})["title"]
    if any(_bk_key(r["title"]) == _bk_key(title) for r in rows):
        raise ApiError(f"«{title}» {gt}ning {_ym_title(ym)} ro‘yxatida allaqachon bor.", 409)
    if len(rows) >= WB_MONTH_MAX:
        raise ApiError(f"{gt}: {_ym_title(ym)} uchun {WB_MONTH_MAX} ta kitob kiritilgan — ko‘pi bilan {WB_MONTH_MAX} ta. Birortasini o‘zgartiring yoki o‘chiring.", 409)


async def api_weekbooks_get(request: web.Request):
    uid = request["user"].id
    cur_ym = now_local().strftime("%Y-%m")
    q = request.query
    base = {"months": _wb_months(), "this_month": cur_ym, "max_weeks": WB_MAX_WEEKS, "month_max": WB_MONTH_MAX, "plan_day": WB_PLAN_DAY}
    if q.get("child_id"):
        child = await _own_child(request, q.get("child_id"))
        items = [x for x in await _wb_plan(child["group_id"], cur_ym) if not x.get("replaced")]
        cat = await book_catalog()
        mine = {}
        for b in await db.fetch("SELECT id, title, author, status, finished, current, pages FROM books WHERE child_id=?", child["id"]):
            mine.setdefault(_bk_key(canon_of(cat, b["title"], b["author"])[0]), b)
        for x in items:
            b = mine.get(_bk_key(canon_of(cat, x["title"], x["author"])[0]))
            x["shelf"] = None if not b else ("finished" if b["finished"] else ("want" if b["status"] == "want" else "reading"))
            if b and not b["finished"] and b["status"] != "want":
                x["current"] = b["current"] or 0
        g = await db.get_group_any(child["group_id"])
        return web.json_response({**base, "mode": "parent", "child": {"id": child["id"], "name": child["name"], "group_title": g["title"] if g else ""},
                                  "items": items, "can_edit": False})
    groups = await view_groups(request.app["bot"], uid)
    if not groups:
        raise ApiError("Bu bo‘lim koordinatorlar uchun.", 403)
    director = is_director(uid)
    gid = q.get("group_id")
    if director and gid in (None, "", "0"):
        rows = await db.fetch("SELECT * FROM week_books ORDER BY week, id")
        titles = {g["id"]: g["title"] for g in groups}
        items = [_wb_out(dict(r), cur_ym, "Butun maktab" if r["group_id"] == 0 else titles.get(r["group_id"], "Sinf")) for r in rows]
        for x in items:
            x["can_edit"] = True
        status = []
        for g in groups:
            nd = await wb_need(g["id"])
            status.append({"id": g["id"], "title": g["title"], "need": nd})
        return web.json_response({**base, "mode": "school", "group_id": 0, "groups": [{"id": g["id"], "title": g["title"], "ro": g["ro"]} for g in groups],
                                  "items": items, "can_edit": True, "can_school": False, "status": status})
    g_id = _int(gid, "sinf") if gid not in (None, "") else groups[0]["id"]
    g = next((x for x in groups if x["id"] == g_id), None)
    if not g:
        raise ApiError("Bu sinf sizga biriktirilmagan.", 403)
    items = await _wb_plan(g_id, cur_ym)
    for x in items:
        x["scope_title"] = "Butun maktab" if x["scope"] == "school" else g["title"]
        x["can_edit"] = (not g["ro"]) and (x["scope"] == "class" or director)
    await _wb_stats(g_id, items)
    plan = [await wb_month(g_id, cur_ym), await wb_month(g_id, _ym_next(cur_ym))]
    return web.json_response({**base, "mode": "class", "group_id": g_id, "group_title": g["title"],
                              "groups": [{"id": x["id"], "title": x["title"], "ro": x["ro"]} for x in groups],
                              "items": items, "can_edit": not g["ro"], "can_school": False, "plan": plan})


async def api_weekbooks_post(request: web.Request):
    uid = request["user"].id
    body = await request.json()
    director = is_director(uid)
    own = {g["id"] for g in await teacher_groups(request.app["bot"], uid)}
    if not own and not director:
        raise ApiError("Haftalik kitoblarni koordinator va bosh koordinator kiritadi.", 403)

    def may(gid) -> bool:
        return director if gid == 0 else (gid in own)

    if body.get("id"):
        r = await db.fetchrow("SELECT * FROM week_books WHERE id=?", _int(body["id"]))
        if not r:
            raise ApiError("Topilmadi.", 404)
        if not may(r["group_id"]):
            raise ApiError("Buni o‘zgartirish huquqi yo‘q.", 403)
        if body.get("delete"):
            await db.execute("DELETE FROM week_books WHERE id=?", r["id"])
            await audit(request, "weekbook_delete", "weekbook", r["id"], r["title"], r["group_id"] or None, {"before": dict(r)})
            return web.json_response({"ok": True})
        gids = [r["group_id"]]
    else:
        raw = body.get("group_ids")
        gids = sorted({_int(x, "sinf") for x in (raw if isinstance(raw, list) else [raw])}) if raw not in (None, []) else []
        if not gids:
            raise ApiError("Qaysi sinf(lar) uchun ekanini tanlang.")
        if 0 in gids:
            raise ApiError("Haftalik kitoblarni har sinf koordinatori o‘z sinfi uchun kiritadi.")
        bad = [x for x in gids if not may(x)]
        if bad:
            raise ApiError("Butun maktab rejasini faqat bosh koordinator kiritadi." if 0 in bad else "Bu sinf sizga biriktirilmagan.", 403)
    title = " ".join(str(body.get("title", "")).split())[:150]
    author = " ".join(str(body.get("author", "")).split())[:80]
    if len(title) < 2:
        raise ApiError("Kitob nomini yozing.")
    title, author = await canon_book(title, author)
    try:
        pages = int(str(body.get("pages") or "0").strip() or 0)
    except ValueError:
        raise ApiError("Betlar sonini raqam bilan yozing.")
    if pages < 0 or pages > 5000:
        raise ApiError("Betlar soni 1–5000 oralig‘ida bo‘lsin.")
    try:
        n = int(body.get("weeks") or 1)
    except (TypeError, ValueError):
        n = 0
    if not 1 <= n <= WB_MAX_WEEKS:
        raise ApiError(f"Taxminan necha hafta o‘qilishini 1 dan {WB_MAX_WEEKS} gacha tanlang.")
    ym = str(body.get("month") or "")
    if not ym and body.get("week"):                          # eski ilova: hafta yuborsa — o'sha oy
        ym = str(body["week"])[:7]
    if body.get("id") and not ym:
        ym = _wb_ym(dict(r))
    if ym not in {m["ym"] for m in _wb_months()} and not (body.get("id") and ym == _wb_ym(dict(r))):
        raise ApiError("Oyni tanlang.")
    wk = f"{ym}-01"
    note = str(body.get("note") or "").strip()[:300]
    kb_price = 0
    if body.get("to_kb") and not body.get("id"):              # 🛒 «Kitob sotib olish»ga ham (avtomatik)
        kb_price = _eh_amount(body.get("kb_price"))
        if kb_price <= 0:
            raise ApiError("«Kitob sotib olish» uchun kitob narxini yozing.")
    for gid in gids:
        await _wb_check_month(gid, ym, title, body.get("id"))
    now_s = now_local().strftime("%Y-%m-%d %H:%M")
    if body.get("id"):
        await db.execute("UPDATE week_books SET title=?, author=?, pages=?, week=?, weeks=?, note=?, month=? WHERE id=?",
                         title, author, pages or None, wk, n, note, ym, r["id"])
        await audit(request, "weekbook_edit", "weekbook", r["id"], title, r["group_id"] or None, {"before": dict(r)})
        return web.json_response({"ok": True, "id": r["id"]})
    ids = []
    for gid in gids:
        ids.append((await db.insert_returning("INSERT INTO week_books(group_id, title, author, pages, week, weeks, note, created_by, created_at, month) "
                                              "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id", gid, title, author, pages or None, wk, n, note, uid, now_s, ym))["id"])
        await audit(request, "weekbook_add", "weekbook", ids[-1], title, gid or None)
    kb = await _wb_to_kb(request, gids, title, author, ym, kb_price) if kb_price else None
    return web.json_response({"ok": True, "ids": ids, "title": title, "author": author, "kb": kb})


async def _wb_to_kb(request, gids, title, author, month, price) -> dict:
    """Haftalik kitob → «Kitob sotib olish»: o'sha oy uchun, har sinfga (butun maktab — barcha sinflarga).
    O'sha oyda shu kitob bor yoki oylik chegara to'lgan sinf o'tkazib yuboriladi."""
    uid = request["user"].id
    own = {g["id"] for g in await teacher_groups(request.app["bot"], uid)}
    targets = sorted(own) if 0 in gids else [g for g in gids if g in own]
    month = month[:7]
    now_s = now_local().strftime("%Y-%m-%d %H:%M")
    added, skipped = [], []
    for gid in targets:
        rows = await db.fetch("SELECT id, title FROM kb_books WHERE group_id=? AND month=?", gid, month)
        if any(_bk_key(x["title"]) == _bk_key(title) for x in rows) or len(rows) >= KB_MAX_BOOKS:
            skipped.append(gid); continue
        added.append((await db.insert_returning("INSERT INTO kb_books(group_id, month, title, author, price, created_by, created_at) VALUES(?, ?, ?, ?, ?, ?, ?) RETURNING id",
                                                gid, month, title, author, price, uid, now_s))["id"])
    if added:
        await audit(request, "kb_book_add", "kb", added[0], f"{title} · {_eh_mtitle(month)}" + (f" ({len(added)} ta sinf)" if len(added) > 1 else ""),
                    targets[0] if len(targets) == 1 else None)
    return {"added": len(added), "skipped": len(skipped), "month": month, "month_title": _eh_mtitle(month)}


async def api_recbooks_get(request: web.Request):
    """Hamma ko'radi: ikkala ro'yxat, har bir kitobni maktabda nechta o'quvchi o'qiyotgani/tugatgani.
    child_id bilan (ota-ona): farzandining yoshi va javonida bor-yo'qligi."""
    uid = await _rec_reader(request)
    rows = await db.fetch("SELECT * FROM rec_books ORDER BY list, pos, id")
    stat = await _rec_shelf_stat(rows)
    child = age = src = None
    shelf: dict = {}
    if request.query.get("child_id"):
        child = await _own_child(request, request.query.get("child_id"))
        g = await db.get_group(child["group_id"])
        age, src = _child_age(dict(child), g["title"] if g else "")
        for b in await db.fetch("SELECT title, finished, status FROM books WHERE child_id=?", child["id"]):
            shelf[_rec_norm(b["title"])] = "finished" if b["finished"] else ("want" if b["status"] == "want" else "reading")
    items = []
    await _rec_votes_migrate()
    votes = await _rec_voters()
    ccount = await _rec_comment_counts()
    rates = await _rec_rates(uid)
    for r in rows:
        k = _rec_norm(r["title"])
        st = stat.get(r["id"])
        V = votes.get(r["id"], [])
        voted = any(v["user_id"] == uid for v in V)
        items.append({"id": r["id"], "list": r["list"], "title": r["title"], "author": r["author"] or "",
                      "by": V[0]["name"] if V and r["list"] == "jamoa" else "", "created": (r["created_at"] or "")[:10],
                      "comments": ccount.get(r["id"], 0), "votes": len(V), "voters": [v["name"] for v in V[:8]], "voter_ids": [v["user_id"] for v in V[:8]], "voted": voted,
                      "vote_notes": [{"name": v["name"], "note": v["note"]} for v in V if v["note"]][:5],
                      "mine": voted, "can_del": is_director(uid) or voted,
                      "age_from": r["age_from"], "age_to": None, "note": r["note"] or "",
                      "readers": len(st["readers"] | st["finished"]) if st else 0, "finished": len(st["finished"]) if st else 0,
                      "reading": len(st["readers"]) if st else 0, "want": len(st["want"]) if st else 0,
                      "rating": rates.get(r["id"], {}).get("avg"), "rated": rates.get(r["id"], {}).get("n", 0), "my_stars": rates.get(r["id"], {}).get("mine"),
                      "fits": (age is not None and (r["age_from"] is None or r["age_from"] <= age)) if child else None,
                      "shelf": shelf.get(k) if child else None})
    lists = [{"key": k, "title": t, "count": sum(1 for x in items if x["list"] == k),
              "read_by": len({c for x in rows if x["list"] == k for c in ((stat.get(x["id"]) or {}).get("readers", set()) | (stat.get(x["id"]) or {}).get("finished", set()))})}
             for k, t in REC_LISTS.items()]
    top = sorted([x for x in items if x["votes"]], key=lambda x: (-x["votes"], x["title"]))[:10]
    my = await db.fetchrow("SELECT name FROM rec_votes WHERE user_id=? ORDER BY created_at DESC LIMIT 1", uid)
    return web.json_response({"lists": lists, "items": items, "can_edit": is_director(uid), "can_recommend": True,
                              "top": [x["id"] for x in top], "my_name": my["name"] if my else "",
                              "child": ({"id": child["id"], "name": child["name"], "age": age, "age_src": src} if child else None)})


async def _rec_shelf_stat(rows) -> dict:
    """Har bir tavsiya kitobi: maktabda kim o'qiyapti / o'qimoqchi / tugatgan. Imlo xatosi bilan yozilganlar ham
    (kitob nomlari katalogi orqali) shu kitobga qo'shiladi. {rec_id: {"readers": set, "want": set, "finished": set, "ids": {..}}}"""
    cat = await book_catalog()
    by_key: dict = {}
    for r in rows:
        ct = canon_of(cat, r["title"], r["author"])[0]
        by_key.setdefault(_bk_key(ct), []).append(r["id"])
        by_key.setdefault(_bk_key(r["title"]), []).append(r["id"])
    out: dict = {}
    for b in await db.fetch("SELECT id, child_id, title, author, finished, status FROM books"):
        ct = canon_of(cat, b["title"], b["author"])[0]
        ids = set(by_key.get(_bk_key(ct), [])) | set(by_key.get(_bk_key(b["title"]), []))
        for rid in ids:
            x = out.setdefault(rid, {"readers": set(), "want": set(), "finished": set()})
            if b["finished"]:
                x["finished"].add(b["child_id"])
            elif b["status"] == "want":
                x["want"].add(b["child_id"])
            else:
                x["readers"].add(b["child_id"])
    for x in out.values():
        x["readers"] -= x["finished"]
        x["want"] -= x["finished"] | x["readers"]
    return out


async def _rec_rates(uid) -> dict:
    out: dict = {}
    for r in await db.fetch("SELECT rec_id, user_id, stars FROM rec_ratings"):
        x = out.setdefault(r["rec_id"], {"sum": 0, "n": 0, "mine": None})
        x["sum"] += r["stars"]; x["n"] += 1
        if r["user_id"] == uid:
            x["mine"] = r["stars"]
    for x in out.values():
        x["avg"] = round(x["sum"] / x["n"], 1)
    return out


async def api_rec_people(request: web.Request):
    """Tavsiya kitobini kim o'qiyapti, kim o'qimoqchi, kim tugatgan — maktabdagi hamma ko'radi."""
    await _rec_reader(request)
    rid = _int(request.match_info["rec_id"], "kitob")
    r = await db.fetchrow("SELECT * FROM rec_books WHERE id=?", rid)
    if not r:
        raise ApiError("Kitob topilmadi.", 404)
    st = (await _rec_shelf_stat([r])).get(rid) or {"readers": set(), "want": set(), "finished": set()}
    ids = st["readers"] | st["want"] | st["finished"]
    titles = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    kids = {}
    if ids:
        marks = ",".join("?" * len(ids))
        kids = {k["id"]: k for k in await db.fetch(f"SELECT id, name, group_id FROM children WHERE id IN ({marks})", *ids)}
    one = lambda S_: sorted(({"id": i, "name": kids[i]["name"], "cls": titles.get(kids[i]["group_id"], "")} for i in S_ if i in kids),
                            key=lambda x: (title_key(x["cls"]), x["name"]))
    return web.json_response({"title": r["title"], "author": r["author"] or "", "reading": one(st["readers"]), "want": one(st["want"]),
                              "finished": one(st["finished"])})


async def api_rec_rate(request: web.Request):
    """{stars: 1..5} — tavsiya kitobiga baho (bir kishi — bitta baho, o'zgartirsa bo'ladi); {stars: 0} — bahoni olib tashlash."""
    uid = await _rec_reader(request)
    rid = _int(request.match_info["rec_id"], "kitob")
    if not await db.fetchrow("SELECT id FROM rec_books WHERE id=?", rid):
        raise ApiError("Kitob topilmadi.", 404)
    body = await request.json()
    try:
        n = int(body.get("stars") or 0)
    except (TypeError, ValueError):
        n = -1
    if not 0 <= n <= 5:
        raise ApiError("Baho 1 dan 5 gacha.")
    await db.execute("DELETE FROM rec_ratings WHERE rec_id=? AND user_id=?", rid, uid)
    if n:
        await db.execute("INSERT INTO rec_ratings(rec_id, user_id, stars, created_at) VALUES(?, ?, ?, ?)", rid, uid, n, now_local().strftime("%Y-%m-%d %H:%M"))
    x = (await _rec_rates(uid)).get(rid, {})
    return web.json_response({"ok": True, "rating": x.get("avg"), "rated": x.get("n", 0), "my_stars": x.get("mine")})


_REC_VOTES_OK = False


async def _rec_votes_migrate():
    """Bir martalik: ovozlar jadvalidan oldingi jamoa tavsiyalariga — kiritgan kishining ovozi."""
    global _REC_VOTES_OK
    if _REC_VOTES_OK:
        return
    for r in await db.fetch("SELECT b.id, b.created_by, b.created_at, b.note, u.name FROM rec_books b LEFT JOIN users u ON u.user_id = b.created_by "
                            "WHERE b.list='jamoa' AND b.created_by IS NOT NULL AND NOT EXISTS (SELECT 1 FROM rec_votes v WHERE v.rec_id = b.id)"):
        await db.execute("INSERT INTO rec_votes(rec_id, user_id, name, note, created_at) VALUES(?, ?, ?, ?, ?)",
                         r["id"], r["created_by"], r["name"] or "—", r["note"], r["created_at"] or now_local().strftime("%Y-%m-%d %H:%M"))
    _REC_VOTES_OK = True


async def _rec_voters(rec_id=None) -> dict:
    rows = await (db.fetch("SELECT * FROM rec_votes WHERE rec_id=? ORDER BY created_at, user_id", rec_id) if rec_id is not None
                  else db.fetch("SELECT * FROM rec_votes ORDER BY created_at, user_id"))
    out: dict = {}
    for v in rows:
        out.setdefault(v["rec_id"], []).append(v)
    return out


def _rec_person(v) -> str:
    """Tavsiya qilgan kishining ism-familiyasi — majburiy, kamida ikki so'z."""
    name = " ".join(str(v or "").split())[:60]
    words = [w for w in name.split(" ") if len(re.sub(r"[^\w]", "", w)) >= 2]
    if len(words) < 2 or re.search(r"\d", name):
        raise ApiError("Ismingiz va familiyangizni to‘liq yozing (masalan: Karimova Nilufar).")
    return name


async def _rec_vote(r: dict, uid: int, person: str, note) -> web.Response:
    if await db.fetchrow("SELECT 1 AS x FROM rec_votes WHERE rec_id=? AND user_id=?", r["id"], uid):
        raise ApiError(f"Siz «{r['title']}» kitobini allaqachon tavsiya qilgansiz.", 409, {"voted": True})
    await db.execute("INSERT INTO rec_votes(rec_id, user_id, name, note, created_at) VALUES(?, ?, ?, ?, ?)",
                     r["id"], uid, person, note, now_local().strftime("%Y-%m-%d %H:%M"))
    n = (await db.fetchrow("SELECT COUNT(*) AS n FROM rec_votes WHERE rec_id=?", r["id"]))["n"]
    return web.json_response({"ok": True, "joined": True, "title": r["title"], "list_name": REC_LISTS.get(r["list"], ""), "votes": n})


async def api_recbooks_recommend(request: web.Request):
    """Istalgan maktab a'zosi: {name, title, author, age_from, age_to, note?, force?} yoki {name, vote_id, note?}.
    Ism-familiya, kitob nomi, muallifi va yosh chegarasi majburiy. Kitob ro'yxatlarda bo'lsa — yangisi qo'shilmaydi,
    tavsiya qilganlar soniga qo'shiladi (eng ko'p tavsiya qilinganlar shundan). O'xshashi bo'lsa — 409 + dupes."""
    uid = await _rec_reader(request)          # ota-ona, koordinator, bosh koordinator, kuzatuvchi
    await _rec_votes_migrate()
    body = await request.json()
    person = _rec_person(body.get("name"))
    note = str(body.get("note") or "").strip()[:300] or None
    mine = (await db.fetchrow("SELECT COUNT(*) AS n FROM rec_votes WHERE user_id=?", uid))["n"]
    if mine >= 30 and not is_director(uid):
        raise ApiError("Bir kishi ko‘pi bilan 30 ta kitob tavsiya qila oladi.")
    await remember_user(request["user"])
    if body.get("vote_id"):
        r = await db.fetchrow("SELECT * FROM rec_books WHERE id=?", _int(body.get("vote_id"), "kitob"))
        if not r:
            raise ApiError("Kitob topilmadi.", 404)
        return await _rec_vote(dict(r), uid, person, note)
    title = " ".join(str(body.get("title") or "").split())[:150]
    author = " ".join(str(body.get("author") or "").split())[:100]
    if len(title) < 2:
        raise ApiError("Kitob nomini yozing.")
    if len(author) < 2:
        raise ApiError("Muallifini yozing.")
    a_from, a_to = _rec_age(body.get("age_from"), "Yoshdan"), None     # faqat «necha yoshdan»
    if a_from is None:
        raise ApiError("Necha yoshdan o‘qish mumkinligini yozing.")
    for r in await db.fetch("SELECT * FROM rec_books WHERE list='jamoa'"):
        if _rec_norm(r["title"]) == _rec_norm(title):
            return await _rec_vote(dict(r), uid, person, note)          # jamoada bor — tavsiyachilar qatoriga
    # Ustoz/Maktab ro'yxatida bo'lsa ham — jamoa tavsiyasiga alohida kiritiladi
    if not body.get("force"):
        d_ = await _rec_dupes(title, author, "jamoa")
        if d_:
            raise ApiError(f"Shunga o‘xshash kitob tavsiya qilingan: «{d_[0]['title']}» ({d_[0]['list_name']}).", 409, {"dupes": d_})
    if (await db.fetchrow("SELECT COUNT(*) AS n FROM rec_books WHERE list='jamoa'"))["n"] >= REC_MAX:
        raise ApiError("Jamoa tavsiyasi ro‘yxati to‘lgan.")
    pos = ((await db.fetchrow("SELECT COALESCE(MAX(pos), 0) AS m FROM rec_books WHERE list='jamoa'"))["m"] or 0) + 1
    at = now_local().strftime("%Y-%m-%d %H:%M")
    row = await db.insert_returning("INSERT INTO rec_books(list, title, author, age_from, age_to, note, pos, created_by, created_at) "
                                    "VALUES('jamoa', ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id", title, author, a_from, a_to, note, pos, uid, at)
    await db.execute("INSERT INTO rec_votes(rec_id, user_id, name, note, created_at) VALUES(?, ?, ?, ?, ?)", row["id"], uid, person, note, at)
    return web.json_response({"ok": True, "new": True, "votes": 1})


async def _rec_comment_counts() -> dict:
    return {r["rec_id"]: r["n"] for r in await db.fetch("SELECT rec_id, COUNT(*) AS n FROM rec_comments GROUP BY rec_id")}


async def api_rec_comments(request: web.Request):
    """Tavsiya kitobiga fikrlar — maktabdagi hamma o'qiydi va yozadi. GET — ro'yxat; POST {text} yoki {delete: id}."""
    uid = await _rec_reader(request)
    rid = _int(request.match_info["rec_id"], "kitob")
    r = await db.fetchrow("SELECT id, title FROM rec_books WHERE id=?", rid)
    if not r:
        raise ApiError("Kitob topilmadi.", 404)
    if request.method == "POST":
        body = await request.json()
        if body.get("delete"):
            c = await db.fetchrow("SELECT * FROM rec_comments WHERE id=? AND rec_id=?", _int(body["delete"], "fikr"), rid)
            if not c:
                raise ApiError("Fikr topilmadi.", 404)
            if c["user_id"] != uid and not is_director(uid):
                raise ApiError("Faqat o‘z fikringizni o‘chira olasiz.", 403)
            await db.execute("DELETE FROM rec_comments WHERE id=?", c["id"])
        else:
            text = str(body.get("text") or "").strip()[:600]
            if len(re.sub(r"\s", "", text)) < 3:
                raise ApiError("Fikringizni yozing.")
            t0 = now_local().strftime("%Y-%m-%d")
            if (await db.fetchrow("SELECT COUNT(*) AS n FROM rec_comments WHERE user_id=? AND created_at >= ?", uid, t0))["n"] >= 30:
                raise ApiError("Bugun juda ko‘p fikr yozildi. Ertaga davom ettiring.")
            await remember_user(request["user"])
            await db.execute("INSERT INTO rec_comments(rec_id, user_id, name, text, created_at) VALUES(?, ?, ?, ?, ?)",
                             rid, uid, uname(request["user"])[:60], text, now_local().strftime("%Y-%m-%d %H:%M"))
    rows = await db.fetch("SELECT * FROM rec_comments WHERE rec_id=? ORDER BY id DESC", rid)
    return web.json_response({"title": r["title"], "items": [{"id": c["id"], "user_id": c["user_id"], "name": NAMES.get(c["user_id"]) or c["name"] or "—",
                                                              "text": c["text"], "created": c["created_at"], "mine": c["user_id"] == uid,
                                                              "can_del": c["user_id"] == uid or is_director(uid)} for c in rows]})


SUMMARY_MIN_SENT = 3          # «O'qigan» bo'lishi uchun xulosa kamida shuncha gap


def summary_ok(text: str) -> bool:
    parts = [p for p in re.split(r"[.!?…]+", text or "") if len(p.split()) >= 3]
    return len(parts) >= SUMMARY_MIN_SENT


async def has_summary(book_id: int) -> bool:
    r = await db.fetchrow("SELECT text FROM book_summary WHERE book_id=?", book_id)
    return bool(r and summary_ok(r["text"]))


NEED_SUMMARY = (f"Kitob «O‘qigan» bo‘lishi uchun avval qisqa xulosa yozing — kitob nima haqida, nimani o‘rgatdi "
                f"(kamida {SUMMARY_MIN_SENT} gap).")


async def _book_notes(ids: list) -> tuple:
    if not ids:
        return {}, {}
    mk = ",".join("?" * len(ids))
    summ = {r["book_id"]: r["text"] for r in await db.fetch(f"SELECT book_id, text FROM book_summary WHERE book_id IN ({mk})", *ids)}
    qs: dict = {}
    for q in await db.fetch(f"SELECT * FROM book_quotes WHERE book_id IN ({mk}) ORDER BY id", *ids):
        qs.setdefault(q["book_id"], []).append({"id": q["id"], "text": q["text"], "page": q["page"]})
    return summ, qs


async def api_book_notes(request: web.Request):
    """Kitob xulosasi va iqtiboslari (ota-ona): {summary} | {quote: {text, page}} | {delete_quote: id}. Hammaga ko'rinadi."""
    b = await _book_owned(request, request.match_info["book_id"])
    body = await request.json()
    at = now_local().strftime("%Y-%m-%d %H:%M")
    if "summary" in body:
        txt = str(body.get("summary") or "").strip()[:1500]
        if txt and not summary_ok(txt):
            raise ApiError(f"Xulosa kamida {SUMMARY_MIN_SENT} gapdan iborat bo‘lsin (har gapda 3 so‘zdan ko‘p).")
        if not txt and bk_status(b) == "done" and b["finished"]:
            raise ApiError("O‘qilgan kitob xulosasini o‘chirib bo‘lmaydi — tahrirlang.")
        await db.execute("DELETE FROM book_summary WHERE book_id=?", b["id"])
        if txt:
            await db.execute("INSERT INTO book_summary(book_id, text, updated_at) VALUES(?, ?, ?)", b["id"], txt, at)
    if body.get("quote"):
        q = body["quote"] if isinstance(body["quote"], dict) else {}
        txt = str(q.get("text") or "").strip()[:600]
        if len(txt) < 3:
            raise ApiError("Iqtibos matnini yozing.")
        page = _int(q.get("page"), "bet") if q.get("page") not in (None, "") else None
        if page is not None and not 1 <= page <= 5000:
            raise ApiError("Bet raqami noto‘g‘ri.")
        if (await db.fetchrow("SELECT COUNT(*) AS n FROM book_quotes WHERE book_id=?", b["id"]))["n"] >= 30:
            raise ApiError("Bitta kitobga ko‘pi bilan 30 ta iqtibos.")
        await db.execute("INSERT INTO book_quotes(book_id, text, page, created_at) VALUES(?, ?, ?, ?)", b["id"], txt, page, at)
    if body.get("delete_quote"):
        await db.execute("DELETE FROM book_quotes WHERE id=? AND book_id=?", _int(body["delete_quote"], "iqtibos"), b["id"])
    finished_now = False
    nb = await db.fetchrow("SELECT * FROM books WHERE id=?", b["id"])
    if bk_status(nb) == "reading" and await has_summary(b["id"]) and (body.get("finish") or (nb["pages"] and (nb["current"] or 0) >= nb["pages"])):
        await db.execute("UPDATE books SET status='done', finished=?, current=COALESCE(pages, current), due=NULL WHERE id=?", today(), b["id"])
        finished_now = True                         # xulosa yozildi — endi «O'qigan»
    summ, qs = await _book_notes([b["id"]])
    return web.json_response({"summary": summ.get(b["id"], ""), "quotes": qs.get(b["id"], []), "finished_now": finished_now})


async def api_book_reached(request: web.Request):
    """Kitob javonidagi «Qaysi betga yetdi?» — «Bugun» bilan bir xil qoida: bugungi yozuvga tushadi,
    oldingi betdan katta bo'lishi shart, 10 daqiqadan keyin — faqat koordinator. {page, pages?}"""
    b = await _book_owned(request, request.match_info["book_id"])
    body = await request.json()
    child = await db.get_child_any(b["child_id"])
    day = today()                                   # soat 20:00 dan keyin ham kiritish mumkin
    if bk_status(b) != "reading":
        raise ApiError("Bu kitob hozir o‘qilmayapti.")
    st = {x["id"]: x for x in await _book_state(b["child_id"], day)}
    br = {str(k): (x["reached"] or 0) for k, x in st.items()}
    br[str(b["id"])] = body.get("page")
    rep = await db.get_report(child["id"], day)
    finished = await _book_day(child, day, rep, {"book_reached": br, "book_totals": {str(b["id"]): body.get("pages")} if body.get("pages") else None}, False)
    if rep.get("submitted_at"):
        try:
            rep = await publish_report(request.app["bot"], child, day, rep, allow_new=False)    # guruhdagi xabar ham yangilanadi
        except Exception:
            logging.exception("Javondan bet: guruh xabarini yangilab bo'lmadi")
    await db.save_report(child["id"], day, rep)
    nb = await db.fetchrow("SELECT * FROM books WHERE id=?", b["id"])
    return web.json_response({"book": book_out(nb), "pages_today": rep["pages"], "task_done": bool(BOOK_TASK_INDEX is not None and rep["tasks"][BOOK_TASK_INDEX]),
                              "finished_now": bool(finished)})


async def api_book_verify(request: web.Request):
    """Koordinator (yoki bosh koordinator): o'quvchi bilan gaplashib, o'qilgan kitobni tasdiqlaydi {ok: true|false}."""
    bid = _int(request.match_info["book_id"], "kitob")
    b = await db.fetchrow("SELECT b.*, c.group_id FROM books b JOIN children c ON c.id = b.child_id WHERE b.id=?", bid)
    if not b:
        raise ApiError("Kitob topilmadi.", 404)
    await _teacher_group(request, b["group_id"])
    if is_viewer(request["user"].id) and not is_director(request["user"].id) and not await db.fetchrow("SELECT 1 AS x FROM coordinators WHERE user_id=? AND group_id=?", request["user"].id, b["group_id"]):
        raise ApiError("Faqat koordinator tasdiqlaydi.", 403)
    body = await request.json()
    if body.get("ok", True):
        if bk_status(b) != "done":
            raise ApiError("Faqat o‘qib tugatilgan kitobni tasdiqlash mumkin.")
        await db.execute("UPDATE books SET verified_at=?, verified_by=? WHERE id=?", now_local().strftime("%Y-%m-%d %H:%M"), request["user"].id, bid)
    else:
        await db.execute("UPDATE books SET verified_at=NULL, verified_by=NULL WHERE id=?", bid)
    return web.json_response({"ok": True, "verified": bool(body.get("ok", True))})


def _prev_week(t=None):
    t = t or now_local().date()
    ws = week_start(t) - timedelta(days=7)
    return ws, ws + timedelta(days=6)


async def spot_checks(gid: int) -> dict:
    """🎯 Haftalik tekshiruv: o'tgan hafta kitob o'qigan o'quvchilardan 3 tasi (sinf va hafta bo'yicha barqaror tasodif)
    — qaysi kitobning qaysi betlarini o'qigani; koordinator mazmunini so'raydi."""
    ws, we = _prev_week()
    kids = {k["id"]: k for k in await db.group_children(gid)}
    if not kids:
        return {"week": ws.isoformat(), "items": []}
    mk = ",".join("?" * len(kids))
    logs = await db.fetch(f"SELECT child_id, book_id, SUM(pages) AS s FROM book_log WHERE child_id IN ({mk}) AND day BETWEEN ? AND ? "
                          f"GROUP BY child_id, book_id", *kids, ws.isoformat(), we.isoformat())
    by: dict = {}
    for r in logs:
        if r["s"]:
            by.setdefault(r["child_id"], []).append(r)
    import random as _r
    rnd = _r.Random(f"{gid}:{ws.isoformat()}")
    pick = sorted(by)
    rnd.shuffle(pick)
    done = {r["child_id"]: r for r in await db.fetch("SELECT * FROM spot_checks WHERE group_id=? AND week=?", gid, ws.isoformat())}
    items = []
    for cid in pick[:3]:
        books = []
        for r in by[cid]:
            b = await db.fetchrow("SELECT title, author, current FROM books WHERE id=?", r["book_id"])
            if not b:
                continue
            after = (await db.fetchrow("SELECT COALESCE(SUM(pages), 0) AS s FROM book_log WHERE book_id=? AND day > ?", r["book_id"], we.isoformat()))["s"] or 0
            end = max(0, (b["current"] or 0) - after)
            books.append({"title": b["title"], "author": b["author"] or "", "from": max(1, end - r["s"] + 1), "to": end, "pages": r["s"]})
        d_ = done.get(cid)
        items.append({"child_id": cid, "name": kids[cid]["name"], "books": books,
                      "result": d_["result"] if d_ else None, "note": (d_["note"] or "") if d_ else ""})
    return {"week": ws.isoformat(), "week_label": f"{ws.day}-{UZ_MONTHS_GEN[ws.month]} – {we.day}-{UZ_MONTHS_GEN[we.month]}", "items": items}


async def api_spot_check(request: web.Request):
    """Koordinator: {group_id, child_id, result: ok|bad|skip, note?} — haftalik tekshiruv natijasi."""
    body = await request.json()
    gid = await _teacher_group(request, body.get("group_id"))
    if body.get("result") not in ("ok", "bad", "skip"):
        raise ApiError("Natijani tanlang.")
    ws, _ = _prev_week()
    cid = _int(body.get("child_id"), "o‘quvchi")
    await db.execute("DELETE FROM spot_checks WHERE group_id=? AND week=? AND child_id=?", gid, ws.isoformat(), cid)
    await db.execute("INSERT INTO spot_checks(group_id, week, child_id, result, note, at, by_user) VALUES(?, ?, ?, ?, ?, ?, ?)",
                     gid, ws.isoformat(), cid, body["result"], str(body.get("note") or "").strip()[:300] or None,
                     now_local().strftime("%Y-%m-%d %H:%M"), request["user"].id)
    return web.json_response(await spot_checks(gid))


async def suspicious(gid: int) -> list:
    """🔍 E'tibor bering: so'nggi 14 kundagi shubhali naqshlar (koordinator ota-ona bilan gaplashib ko'radi)."""
    t = now_local().date()
    d0 = (t - timedelta(days=13)).isoformat()
    kind = gkind(gid)
    kids = await db.group_children(gid)
    if not kids:
        return []
    mk = ",".join("?" * len(kids))
    reps: dict = {}
    for r in await db.fetch(f"SELECT child_id, day, tasks, pages, wake_time FROM reports WHERE child_id IN ({mk}) AND day >= ? AND submitted_at IS NOT NULL",
                            *[k["id"] for k in kids], d0):
        dn, tot = task_counts(tasks_scored(r), kind)
        reps.setdefault(r["child_id"], []).append({"day": r["day"], "full": dn >= (tot or 1), "pct": round(100 * dn / tot) if tot else 0, "pages": r["pages"] or 0})
    absent = {}
    for r in await db.fetch(f"SELECT child_id, day FROM attendance WHERE child_id IN ({mk}) AND day >= ? AND status IN ('excused', 'unexcused')",
                            *[k["id"] for k in kids], d0):
        absent.setdefault(r["child_id"], set()).add(r["day"])
    changes = {r["child_id"]: r["n"] for r in await db.fetch(
        f"SELECT child_id, COUNT(*) AS n FROM report_changes WHERE child_id IN ({mk}) AND day >= ? GROUP BY child_id", *[k["id"] for k in kids], d0)}
    acks = {r["child_id"]: r for r in await db.fetch(f"SELECT * FROM susp_acks WHERE child_id IN ({mk})", *[k["id"] for k in kids])}
    avgs = sorted(sum(x["pages"] for x in v) / len(v) for v in reps.values() if v)
    med = avgs[len(avgs) // 2] if avgs else 0
    mid = (t - timedelta(days=6)).isoformat()
    out = []
    for k in kids:
        R = sorted(reps.get(k["id"], []), key=lambda x: x["day"])
        why = []
        if len(R) >= 8 and all(x["full"] for x in R):
            why.append(("full", f"14 kunda {len(R)} kun yuborilgan — hammasi 100%"))
        pg = [x["pages"] for x in R if x["pages"]]
        if len(pg) >= 5:
            top = max(set(pg), key=pg.count)
            if pg.count(top) >= 5 and pg.count(top) >= len(pg) * 0.8:
                why.append(("same", f"Har kuni bir xil bet: {top} bet ({pg.count(top)} kun)"))
        if R:
            a = sum(x["pages"] for x in R) / len(R)
            if a >= 40 and med and a >= 2.5 * med:
                why.append(("pages", f"Kuniga o‘rtacha {round(a)} bet — sinfda odatda {round(med)} bet"))
        ab = sorted(x["day"] for x in R if x["full"] and x["day"] in absent.get(k["id"], set()))
        if ab:
            why.append(("absent", "Maktabga kelmagan kuni 100%: " + ", ".join(f"{int(d[8:])}-{UZ_MONTHS_GEN[int(d[5:7])]}" for d in ab[:3])))
        old_, new_ = [x["pct"] for x in R if x["day"] < mid], [x["pct"] for x in R if x["day"] >= mid]
        if len(old_) >= 3 and len(new_) >= 3:
            a1, a2 = sum(old_) / len(old_), sum(new_) / len(new_)
            if a2 - a1 >= 40:
                why.append(("jump", f"Natija birdan oshdi: {round(a1)}% → {round(a2)}%"))
        if changes.get(k["id"], 0) >= 3:
            why.append(("edits", f"Yuborilgandan keyin {changes[k['id']]} marta o‘zgartirilgan"))
        if why:
            kinds = sorted({w[0] for w in why})
            a_ = acks.get(k["id"])
            ok = None
            if a_ and set(kinds) <= set(json.loads(a_["kinds"] or "[]")) and (a_["at"] or "") >= (t - timedelta(days=SUSP_ACK_DAYS)).isoformat():
                ok = {"note": a_["note"] or "", "by": a_["by_name"] or "", "at": a_["at"] or ""}
            out.append({"child_id": k["id"], "name": k["name"], "reasons": [w[1] for w in why], "kinds": kinds, "ack": ok})
    out.sort(key=lambda x: (x["ack"] is not None, x["name"]))
    return out


SUSP_ACK_DAYS = 14          # «E'tibor berdim» shuncha kun amal qiladi; yangi turdagi shubha chiqsa — bola yana ochiq ro'yxatga tushadi


async def api_susp_ack(request: web.Request):
    """🔍 E'tibor bering: koordinator «✅ E'tibor berdim» — nima qilinganini yozadi. {"child_id", "note"} | {"child_id", "undo": true}"""
    body = await request.json()
    cid = _int(body.get("child_id"), "o‘quvchi")
    ch = await db.fetchrow("SELECT id, name, group_id FROM children WHERE id=?", cid)
    if not ch or not ch["group_id"]:
        raise ApiError("O‘quvchi topilmadi.", 404)
    gid = await _teacher_group(request, ch["group_id"])
    uid = request["user"].id
    if body.get("undo"):
        await db.execute("DELETE FROM susp_acks WHERE child_id=?", cid)
        await audit(request, "susp_unack", "child", cid, ch["name"], gid)
        return web.json_response({"ok": True})
    note = str(body.get("note") or "").strip()[:300]
    if not note:
        raise ApiError("Nima qilinganini qisqacha yozing (masalan: ota-onasi bilan gaplashdim).")
    x = next((x for x in await suspicious(gid) if x["child_id"] == cid), None)
    if not x:
        raise ApiError("Bu o‘quvchi hozir «E’tibor bering» ro‘yxatida emas.")
    cn = await db.fetchrow("SELECT name FROM coordinators WHERE user_id=? AND group_id=?", uid, gid)
    who = NAMES.get(uid) or (cn["name"] if cn and cn["name"] else None) or ("Bosh koordinator" if is_director(uid) else "Koordinator")
    await db.execute("INSERT INTO susp_acks(child_id, kinds, note, by_user, by_name, at) VALUES(?, ?, ?, ?, ?, ?) "
                     "ON CONFLICT(child_id) DO UPDATE SET kinds=excluded.kinds, note=excluded.note, by_user=excluded.by_user, "
                     "by_name=excluded.by_name, at=excluded.at", cid, json.dumps(x["kinds"]), note, uid, who, now_local().strftime("%Y-%m-%d %H:%M"))
    await audit(request, "susp_ack", "child", cid, ch["name"], gid, {"note": note, "kinds": x["kinds"]})
    return web.json_response({"ok": True})


# ---------------------------- 🏆 Kitobxonlik musobaqasi (startni faqat bosh koordinator beradi) ----------------------------
# ---------------------------- 🏁 Kitobxonlik musobaqasi (startni faqat bosh koordinator beradi) ----------------------------
def _contest_state(c: dict) -> str:
    t = today()
    if c["start_day"] > t:
        return "soon"
    return "done" if (c["stopped_at"] or c["end_day"] < t) else "live"


HELP_RATE = 10           # yordam: 10 o'qilgan bet = ortda qolgan bolaga 1 bet


def _norms(c: dict) -> dict:
    try:
        return {int(k): int(v) for k, v in json.loads(c.get("norms") or "{}").items()}
    except (ValueError, TypeError):
        return {}


def _ct_kind(c) -> str:
    return "tasks" if (c.get("kind") or "pages") == "tasks" else "pages"


def _ct_tasks(c) -> list:
    try:
        return [int(i) for i in json.loads(c.get("tasks") or "[]") if 0 <= int(i) < len(TASKS)]
    except (ValueError, TypeError):
        return []


async def _contest_calc_tasks(c: dict) -> dict:
    """Vazifalar musobaqasi: har bola — tanlangan vazifalarni necha foiz bajargani
    (bajarilgan / (ish kunlari × shu bolaga tegishli tanlangan vazifalar)); yubormagan kun — 0. Maqsad — foiz."""
    st = _contest_state(c)
    sel = _ct_tasks(c)
    d0 = datetime.strptime(c["start_day"], "%Y-%m-%d").date()
    end = min(c["end_day"], today()) if st != "soon" else None
    wd = work_days(d0, datetime.strptime(end, "%Y-%m-%d").date()) if end and end >= c["start_day"] else 0
    done_n: dict = {}
    if end:
        for r in await db.fetch("SELECT child_id, day, tasks FROM reports WHERE day BETWEEN ? AND ? AND submitted_at IS NOT NULL",
                                c["start_day"], end):
            if holiday(r["day"]):
                continue
            raw = json.loads(r["tasks"])
            done_n[r["child_id"]] = done_n.get(r["child_id"], 0) + sum(1 for i in sel if i < len(raw) and raw[i])
    kids = {}
    for g in await db.all_groups():
        kind = gkind(g["chat_id"])
        if kind == "zero":
            continue
        m = task_mask(kind)
        mine = [i for i in sel if m[i]]
        if not mine:
            continue
        for k in await db.group_children(g["chat_id"]):
            poss = wd * len(mine)
            dn = min(done_n.get(k["id"], 0), poss) if poss else 0
            pct = round(100 * dn / poss) if poss else 0
            kids[k["id"]] = {"id": k["id"], "name": k["name"], "gid": g["chat_id"], "cls": g["title"], "norm": c["target"], "own": dn,
                             "possible": poss, "pct": pct, "got": 0, "gave": 0, "eff": pct, "surplus": 0, "done": poss > 0 and pct >= c["target"]}
    return {"kids": kids, "helps": [], "norms": {}, "state": st, "work_days": wd}


async def _contest_calc(c: dict) -> dict:
    """Har bola: o'z me'yori (sinf me'yori yoki umumiy), o'qigan bet, yordamdan olgan bet, bergan bet."""
    if _ct_kind(c) == "tasks":
        return await _contest_calc_tasks(c)
    st = _contest_state(c)
    end = min(c["end_day"], today()) if st != "soon" else c["start_day"]
    norms = _norms(c)
    pages = {}
    if st != "soon":
        for r in await db.fetch("SELECT child_id, COALESCE(SUM(pages), 0) AS s FROM reports WHERE day BETWEEN ? AND ? AND submitted_at IS NOT NULL "
                                "GROUP BY child_id", c["start_day"], end):
            pages[r["child_id"]] = r["s"] or 0
    got, gave = {}, {}
    helps = await db.fetch("SELECT * FROM contest_help WHERE contest_id=? ORDER BY id DESC", c["id"])
    for h in helps:
        got[h["to_child"]] = got.get(h["to_child"], 0) + h["credit"]
        gave[h["from_child"]] = gave.get(h["from_child"], 0) + h["pages"]
    kids = {}
    for g in await db.all_groups():
        if gkind(g["chat_id"]) == "zero":
            continue
        n = norms.get(g["chat_id"], c["target"])
        for k in await db.group_children(g["chat_id"]):
            own = pages.get(k["id"], 0)
            eff = own + got.get(k["id"], 0)
            kids[k["id"]] = {"id": k["id"], "name": k["name"], "gid": g["chat_id"], "cls": g["title"], "norm": n, "own": own,
                             "got": got.get(k["id"], 0), "gave": gave.get(k["id"], 0), "eff": eff,
                             "surplus": max(0, own - n - gave.get(k["id"], 0)), "done": eff >= n}
    return {"kids": kids, "helps": helps, "norms": norms, "state": st}


async def contest_out(c: dict, uid: int, child_id=None) -> dict:
    """Sinflar bo'yicha: har bola o'z me'yorining necha foizini bajargani (100% dan oshmaydi) — sinf foizi shularning o'rtachasi,
    shuning uchun sinfdagi o'quvchilar soni farq qilsa ham adolatli; har bola o'qishi muhim. Eng faol kitobxonlar, yordamlar."""
    C = await _contest_calc(c)
    st, K = C["state"], C["kids"]
    tk = _ct_kind(c) == "tasks"
    groups = {g["chat_id"]: g for g in await db.all_groups() if gkind(g["chat_id"]) != "zero"}
    mine = set(r["group_id"] for r in await db.fetch("SELECT group_id FROM coordinators WHERE user_id=?", uid))
    child_gid = K[child_id]["gid"] if child_id in K else None
    rows = []
    for gid, g in groups.items():
        ks = [k for k in K.values() if k["gid"] == gid]
        if not ks:
            continue
        prog = [k["pct"] / 100 for k in ks] if tk else [min(1, k["eff"] / k["norm"]) if k["norm"] else 0 for k in ks]
        tot = sum(k["own"] for k in ks)
        n = C["norms"].get(gid, c["target"])
        rows.append({"group_id": gid, "title": g["title"], "children": len(ks), "pages": tot, "avg": round(tot / len(ks)),
                     "pct": round(100 * sum(prog) / len(ks)), "reached": sum(1 for k in ks if k["done"]), "norm": n, "class_norm": n * len(ks),
                     "helped": sum(k["got"] for k in ks), "mine": gid in mine or gid == child_gid})
    rows.sort(key=lambda x: (-x["pct"], -x["avg"], title_key(x["title"])))
    for i, r in enumerate(rows):
        r["place"] = i + 1
    pupils = sorted([k for k in K.values() if k["own"]], key=lambda x: (-x["pct"], -x["own"]) if tk else -x["own"])
    me = None
    if child_id in K:
        k = K[child_id]
        lag = sorted([{"id": x["id"], "name": x["name"], "left": x["norm"] - x["eff"]} for x in K.values()
                      if x["gid"] == k["gid"] and x["id"] != child_id and not x["done"]], key=lambda x: -x["left"])
        me = {"id": child_id, "name": k["name"], "pages": k["own"], "got": k["got"], "gave": k["gave"], "eff": k["eff"], "norm": k["norm"],
              "pct": k["pct"] if tk else (min(100, round(k["eff"] * 100 / k["norm"])) if k["norm"] else 0), "left": max(0, k["norm"] - k["eff"]),
              "surplus": k["surplus"], "can_help": not tk and st == "live" and k["surplus"] >= HELP_RATE and bool(lag), "lagging": lag[:30],
              "possible": k.get("possible"),
              "place": next((i + 1 for i, p in enumerate(pupils) if p["id"] == child_id), None)}
    hl = [{"from": K[h["from_child"]]["name"] if h["from_child"] in K else "—", "to": K[h["to_child"]]["name"] if h["to_child"] in K else "—",
           "pages": h["pages"], "credit": h["credit"], "at": h["at"]} for h in C["helps"][:12]]
    d0 = datetime.strptime(c["start_day"], "%Y-%m-%d").date()
    d1 = datetime.strptime(c["end_day"], "%Y-%m-%d").date()
    tday = now_local().date()
    return {"id": c["id"], "title": c["title"], "start": c["start_day"], "end": c["end_day"], "target": c["target"], "note": c["note"] or "",
            "kind": _ct_kind(c), "tasks": [{"i": i, "title": TASKS[i]} for i in _ct_tasks(c)], "work_days": C.get("work_days"),
            "norms": {str(k): v for k, v in C["norms"].items()}, "help_rate": HELP_RATE,
            "state": st, "days_total": (d1 - d0).days + 1, "days_left": max(0, (d1 - tday).days + 1) if st == "live" else (0 if st == "done" else None),
            "starts_in": (d0 - tday).days if st == "soon" else None, "classes": rows,
            "top": [{"id": p["id"], "name": p["name"], "cls": p["cls"], "pages": p["own"], "pct": p.get("pct")} for p in pupils[:10]], "me": me, "helps": hl,
            "winner": rows[0] if st == "done" and rows and rows[0]["pct"] else None,
            "reached_total": sum(r["reached"] for r in rows), "pupils_total": sum(r["children"] for r in rows)}


async def api_contest_help(request: web.Request):
    """Ota-ona: farzandi o'z me'yoridan ortiq o'qigan betlarining bir qismini ortda qolgan sinfdoshiga beradi
    {from_child_id, to_child_id, pages} — har 10 bet = 1 bet."""
    body = await request.json()
    me = await _own_child(request, body.get("from_child_id"))
    c = next((x for x in await db.fetch("SELECT * FROM contests ORDER BY id DESC LIMIT 5") if _contest_state(x) == "live"), None)
    if not c:
        raise ApiError("Hozir musobaqa davom etmayapti.")
    if _ct_kind(c) == "tasks":
        raise ApiError("Vazifalar musobaqasida yordam berilmaydi — har kim o‘z vazifasini bajaradi.")
    C = await _contest_calc(c)
    K = C["kids"]
    a, to = K.get(me["id"]), K.get(_int(body.get("to_child_id"), "o‘quvchi"))
    if not a or not to or to["id"] == a["id"]:
        raise ApiError("O‘quvchi topilmadi.", 404)
    if to["gid"] != a["gid"]:
        raise ApiError("Faqat sinfdoshingizga yordam bera olasiz.")
    if to["done"]:
        raise ApiError(f"{to['name']} me’yorini bajargan — yordam kerak emas.")
    pg = _int(body.get("pages"), "bet")
    if pg < HELP_RATE or pg % HELP_RATE:
        raise ApiError(f"Yordam {HELP_RATE} betdan, {HELP_RATE} ga karrali bo‘lsin.")
    if pg > a["surplus"]:
        raise ApiError(f"Me’yordan ortiq {a['surplus']} bet bor — shundan ko‘p berib bo‘lmaydi.")
    credit = pg // HELP_RATE
    need = to["norm"] - to["eff"]
    if credit > need:                                  # keragidan ortig'i berilmaydi
        credit, pg = need, need * HELP_RATE
    await db.execute("INSERT INTO contest_help(contest_id, from_child, to_child, pages, credit, by_user, at) VALUES(?, ?, ?, ?, ?, ?, ?)",
                     c["id"], a["id"], to["id"], pg, credit, request["user"].id, now_local().strftime("%Y-%m-%d %H:%M"))
    return web.json_response({"ok": True, "pages": pg, "credit": credit, "to": to["name"]})


async def api_contest_get(request: web.Request):
    uid = await _rec_reader(request)
    cid = None
    if request.query.get("child_id"):
        cid = (await _own_child(request, request.query.get("child_id")))["id"]
    rows = await db.fetch("SELECT * FROM contests ORDER BY start_day DESC, id DESC LIMIT 8")
    cur = next((c for c in rows if _contest_state(c) != "done"), None) or (rows[0] if rows else None)
    past = [c for c in rows if _contest_state(c) == "done" and (not cur or c["id"] != cur["id"])][:5]
    pout = []
    for c in past:
        o = await contest_out(c, uid)
        pout.append({"id": c["id"], "title": c["title"], "start": c["start_day"], "end": c["end_day"],
                     "winner": o["winner"]["title"] if o["winner"] else None, "reached": o["reached_total"]})
    return web.json_response({"current": await contest_out(cur, uid, cid) if cur else None, "past": pout, "can_manage": is_director(uid)})


def _clean_norms(n) -> dict:
    """{sinf_id: bola boshiga me'yor} — kichik sinflarga kamroq, kattalarga ko'proq."""
    out = {}
    for k, v in (n or {}).items() if isinstance(n, dict) else []:
        if v in (None, ""):
            continue
        x = _int(v, "me’yor")
        if not 10 <= x <= 10000:
            raise ApiError("Me’yor 10 dan 10 000 betgacha.")
        out[str(_int(k, "sinf"))] = x
    return out


async def api_contest_save(request: web.Request):
    """Bosh koordinator: yangi musobaqa {title, start, end, target, note} | {id, stop: true} | {id, delete: true}."""
    _require_director(request)
    body = await request.json()
    if body.get("id"):
        c = await db.fetchrow("SELECT * FROM contests WHERE id=?", _int(body["id"], "musobaqa"))
        if not c:
            raise ApiError("Musobaqa topilmadi.", 404)
        if body.get("delete"):
            await audit(request, "contest_delete", "contest", c["id"], c["title"], None, {"before": dict(c)})
            await db.execute("DELETE FROM contests WHERE id=?", c["id"])
        elif "norms" in body:
            await db.execute("UPDATE contests SET norms=? WHERE id=?", json.dumps(_clean_norms(body.get("norms"))), c["id"])
        elif body.get("stop"):
            t = today()
            await db.execute("UPDATE contests SET stopped_at=?, end_day=? WHERE id=?", now_local().strftime("%Y-%m-%d %H:%M"),
                             min(c["end_day"], t) if c["start_day"] <= t else c["start_day"], c["id"])
        return await api_contest_get(request)
    if any(_contest_state(c) != "done" for c in await db.fetch("SELECT * FROM contests")):
        raise ApiError("Hozir bitta musobaqa davom etyapti yoki boshlanishi kutilmoqda. Avval uni yakunlang.")
    title = " ".join(str(body.get("title") or "").split())[:80]
    if len(title) < 3:
        raise ApiError("Musobaqa nomini yozing.")
    try:
        d0 = datetime.strptime(str(body.get("start") or ""), "%Y-%m-%d").date()
        d1 = datetime.strptime(str(body.get("end") or ""), "%Y-%m-%d").date()
    except ValueError:
        raise ApiError("Boshlanish va tugash sanasini tanlang.")
    if d1 < d0 or (d1 - d0).days > 92:
        raise ApiError("Muddat 1 kundan 3 oygacha bo‘lsin.")
    if d1 < now_local().date():
        raise ApiError("Tugash sanasi o‘tib ketgan.")
    kind = "tasks" if body.get("kind") == "tasks" else "pages"
    target = _int(body.get("target"), "maqsad")
    sel = []
    if kind == "tasks":
        sel = sorted({int(i) for i in (body.get("tasks") or []) if str(i).isdigit() and int(i) < len(TASKS) and TASK_ACTIVE[int(i)]})
        if not sel:
            raise ApiError("Musobaqa qaysi vazifalar bo‘yicha — kamida bittasini tanlang.")
        if not 30 <= target <= 100:
            raise ApiError("Maqsad 30% dan 100% gacha.")
    elif not 10 <= target <= 10000:
        raise ApiError("Maqsad 10 dan 10 000 betgacha.")
    await db.execute("INSERT INTO contests(title, start_day, end_day, target, note, created_by, created_at, norms, kind, tasks) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     title, d0.isoformat(), d1.isoformat(), target, str(body.get("note") or "").strip()[:300] or None,
                     request["user"].id, now_local().strftime("%Y-%m-%d %H:%M"), json.dumps(_clean_norms(body.get("norms")) if kind == "pages" else {}),
                     kind, json.dumps(sel))
    return await api_contest_get(request)


# ---------------------------- 🧩 Kitoblardan testlar: koordinator/bosh koordinator kiritadi, hamma ishlaydi ----------------------------
QUIZ_KINDS = {"single": "Bitta to‘g‘ri javob", "multi": "Bir nechta to‘g‘ri javob", "tf": "To‘g‘ri yoki noto‘g‘ri",
              "text": "Qisqa yozma javob", "blank": "Bo‘sh joyni to‘ldirish", "number": "Raqamli javob",
              "order": "Tartib bilan joylashtirish", "match": "Juftlash"}
QUIZ_CERT_SEND = True         # botdan sertifikat yuborish (matn tasdiqlangan)
QUIZ_MAX_Q = 60


def _qnorm(t) -> str:
    t = str(t or "").lower().replace("ʻ", "‘").replace("'", "‘").replace("`", "‘").replace("’", "‘").replace("ʼ", "‘")
    t = re.sub(r"[«»\"“”.,!?;:()\-–—]", " ", t)
    return " ".join(t.split())


async def _can_quiz(uid: int) -> bool:
    return is_director(uid) or bool(await db.fetchrow("SELECT 1 AS x FROM coordinators WHERE user_id=?", uid))


def _quiz_q_clean(q: dict) -> dict:
    """Muharrir yuborgan savolni tekshiradi: {kind, prompt, ...}."""
    kind = q.get("kind")
    if kind not in QUIZ_KINDS:
        raise ApiError("Savol turi noto‘g‘ri.")
    prompt = " ".join(str(q.get("prompt") or "").split())[:500]
    if len(prompt) < 3:
        raise ApiError("Savol matnini yozing.")
    lst = lambda k, n=2: [" ".join(str(x).split())[:200] for x in (q.get(k) or []) if str(x).strip()][:10]
    d: dict = {}
    if kind in ("single", "multi"):
        opts = lst("options")
        if len(opts) < 2:
            raise ApiError(f"«{prompt[:40]}»: kamida 2 ta variant yozing.")
        cor = sorted({int(i) for i in (q.get("correct") or []) if str(i).lstrip("-").isdigit() and 0 <= int(i) < len(opts)})
        if not cor:
            raise ApiError(f"«{prompt[:40]}»: to‘g‘ri javobni belgilang.")
        if kind == "single" and len(cor) != 1:
            raise ApiError(f"«{prompt[:40]}»: bitta to‘g‘ri javob tanlang.")
        d = {"options": opts, "correct": cor}
    elif kind == "tf":
        d = {"correct": bool(q.get("correct"))}
    elif kind in ("text", "blank"):
        ans = lst("answers")
        if not ans:
            raise ApiError(f"«{prompt[:40]}»: to‘g‘ri javobni yozing (bir nechta bo‘lishi mumkin).")
        if kind == "blank" and "___" not in prompt:
            raise ApiError(f"«{prompt[:40]}»: gapda bo‘sh joyni ___ (uchta pastki chiziq) bilan belgilang.")
        d = {"answers": ans}
    elif kind == "number":
        try:
            d = {"answer": float(str(q.get("answer")).replace(",", "."))}
        except ValueError:
            raise ApiError(f"«{prompt[:40]}»: to‘g‘ri javob — raqam.")
    elif kind == "order":
        items = lst("items")
        if len(items) < 3:
            raise ApiError(f"«{prompt[:40]}»: kamida 3 ta bandni to‘g‘ri tartibda yozing.")
        d = {"items": items}
    elif kind == "match":
        pairs = [[" ".join(str(a).split())[:120], " ".join(str(b).split())[:120]] for a, b in (q.get("pairs") or []) if str(a).strip() and str(b).strip()][:8]
        if len(pairs) < 2:
            raise ApiError(f"«{prompt[:40]}»: kamida 2 ta juftlik yozing.")
        d = {"pairs": pairs}
    return {"kind": kind, "prompt": prompt, "data": d}


def _quiz_check(q: dict, ans) -> bool:
    d, k = q["data"], q["kind"]
    try:
        if k == "single":
            return int(ans) in d["correct"]
        if k == "multi":
            return sorted({int(x) for x in (ans or [])}) == d["correct"]
        if k == "tf":
            return ans is not None and bool(ans) == d["correct"]
        if k in ("text", "blank"):
            return _qnorm(ans) in {_qnorm(a) for a in d["answers"]} and bool(_qnorm(ans))
        if k == "number":
            return abs(float(str(ans).replace(",", ".")) - d["answer"]) < 1e-6
        if k == "order":
            return [int(i) for i in ans] == list(range(len(d["items"])))
        if k == "match":
            return [int(i) for i in ans] == list(range(len(d["pairs"])))
    except (TypeError, ValueError):
        return False
    return False


def _quiz_public(q: dict, rnd) -> dict:
    """Ishlovchiga: javoblarsiz; variantlar aralashtirilgan (id — asl tartib raqami)."""
    d, k = q["data"], q["kind"]
    out = {"id": q["id"], "kind": k, "kind_name": QUIZ_KINDS[k], "prompt": q["prompt"]}
    if k in ("single", "multi"):
        o = list(enumerate(d["options"])); rnd.shuffle(o)
        out["options"] = [{"id": i, "text": t} for i, t in o]
    elif k == "order":
        o = list(enumerate(d["items"])); rnd.shuffle(o)
        if [i for i, _ in o] == list(range(len(o))):
            o = o[1:] + o[:1]
        out["items"] = [{"id": i, "text": t} for i, t in o]
    elif k == "match":
        out["left"] = [a for a, _ in d["pairs"]]
        r = list(enumerate(b for _, b in d["pairs"])); rnd.shuffle(r)
        out["right"] = [{"id": i, "text": t} for i, t in r]
    return out


async def _quiz_rows(qid: int) -> list:
    return [{"id": r["id"], "kind": r["kind"], "prompt": r["prompt"], "data": json.loads(r["data"])}
            for r in await db.fetch("SELECT * FROM quiz_questions WHERE quiz_id=? ORDER BY pos, id", qid)]


def _cert_token(aid: int) -> str:
    return hmac.new(BOT_TOKEN.encode(), f"quizcert:{aid}".encode(), hashlib.sha256).hexdigest()[:20]


async def api_quizzes(request: web.Request):
    """Testlar ro'yxati: ?child_id — farzand natijalari bilan."""
    uid = await _rec_reader(request)
    cid = (await _own_child(request, request.query.get("child_id")))["id"] if request.query.get("child_id") else None
    can = await _can_quiz(uid)
    cnt = {r["quiz_id"]: r["n"] for r in await db.fetch("SELECT quiz_id, COUNT(*) AS n FROM quiz_questions GROUP BY quiz_id")}
    st = {r["quiz_id"]: r for r in await db.fetch("SELECT quiz_id, COUNT(*) AS n, SUM(perfect) AS p FROM quiz_attempts GROUP BY quiz_id")}
    mine: dict = {}
    for a in await db.fetch("SELECT quiz_id, score, total, perfect, id FROM quiz_attempts WHERE " + ("child_id=?" if cid else "user_id=? AND child_id IS NULL")
                            + " ORDER BY score DESC, id DESC", cid or uid):
        mine.setdefault(a["quiz_id"], a)
    items = []
    for q in await db.fetch("SELECT * FROM quizzes ORDER BY id DESC"):
        m = mine.get(q["id"])
        items.append({"id": q["id"], "book_title": q["book_title"], "book_author": q["book_author"] or "", "title": q["title"] or "",
                      "age_from": q["age_from"], "questions": cnt.get(q["id"], 0), "author": q["author_name"] or "",
                      "attempts": (st.get(q["id"]) or {}).get("n") or 0, "perfect": (st.get(q["id"]) or {}).get("p") or 0,
                      "best": {"score": m["score"], "total": m["total"], "perfect": bool(m["perfect"]), "attempt": m["id"]} if m else None,
                      "can_edit": is_director(uid) or (can and q["created_by"] == uid)})
    return web.json_response({"items": items, "can_create": can, "kinds": QUIZ_KINDS})


async def api_quiz_get(request: web.Request):
    """Ishlash uchun (javoblarsiz) yoki ?edit=1 — muharrir uchun to'liq."""
    uid = await _rec_reader(request)
    q = await db.fetchrow("SELECT * FROM quizzes WHERE id=?", _int(request.match_info["quiz_id"], "test"))
    if not q:
        raise ApiError("Test topilmadi.", 404)
    rows = await _quiz_rows(q["id"])
    head = {"id": q["id"], "book_title": q["book_title"], "book_author": q["book_author"] or "", "title": q["title"] or "", "age_from": q["age_from"]}
    if request.query.get("edit"):
        if not (is_director(uid) or (await _can_quiz(uid) and q["created_by"] == uid)):
            raise ApiError("Testni faqat uni kiritgan koordinator yoki bosh koordinator tahrirlaydi.", 403)
        res = await db.fetch("SELECT name, score, total, perfect, created_at FROM quiz_attempts WHERE quiz_id=? ORDER BY id DESC LIMIT 100", q["id"])
        return web.json_response({**head, "questions": [{"kind": r["kind"], "prompt": r["prompt"], **r["data"]} for r in rows],
                                  "results": [dict(r) for r in res]})
    import random as _r
    rnd = _r.Random()
    qs = [_quiz_public(r, rnd) for r in rows]
    return web.json_response({**head, "questions": qs})


async def api_quiz_save(request: web.Request):
    """Koordinator / bosh koordinator: {id?, book_title, book_author, title, age_from, questions:[...]} | {id, delete:true}."""
    user = request["user"]
    if not await _can_quiz(user.id):
        raise ApiError("Testni faqat koordinatorlar va bosh koordinator kiritadi.", 403)
    body = await request.json()
    old = None
    if body.get("id"):
        old = await db.fetchrow("SELECT * FROM quizzes WHERE id=?", _int(body["id"], "test"))
        if not old:
            raise ApiError("Test topilmadi.", 404)
        if not (is_director(user.id) or old["created_by"] == user.id):
            raise ApiError("Bu testni boshqa koordinator kiritgan.", 403)
        if body.get("delete"):
            await audit(request, "quiz_delete", "quiz", old["id"], old["book_title"], None, {"before": dict(old)})
            await db.execute("DELETE FROM quiz_questions WHERE quiz_id=?", old["id"])
            await db.execute("DELETE FROM quizzes WHERE id=?", old["id"])
            return web.json_response({"ok": True})
    bt = " ".join(str(body.get("book_title") or "").split())[:150]
    if len(bt) < 2:
        raise ApiError("Kitob nomini yozing.")
    qs = body.get("questions") or []
    if not isinstance(qs, list) or not qs:
        raise ApiError("Kamida bitta savol qo‘shing.")
    if len(qs) > QUIZ_MAX_Q:
        raise ApiError(f"Bitta testda ko‘pi bilan {QUIZ_MAX_Q} ta savol.")
    clean = [_quiz_q_clean(q if isinstance(q, dict) else {}) for q in qs]
    age = _rec_age(body.get("age_from"), "Yoshdan")
    now_s = now_local().strftime("%Y-%m-%d %H:%M")
    ba, tt = " ".join(str(body.get("book_author") or "").split())[:100] or None, " ".join(str(body.get("title") or "").split())[:120] or None
    await remember_user(user)
    if old:
        qid = old["id"]
        await db.execute("UPDATE quizzes SET book_title=?, book_author=?, title=?, age_from=?, updated_at=? WHERE id=?", bt, ba, tt, age, now_s, qid)
        await db.execute("DELETE FROM quiz_questions WHERE quiz_id=?", qid)
    else:
        qid = (await db.insert_returning("INSERT INTO quizzes(book_title, book_author, title, age_from, created_by, author_name, created_at, updated_at) "
                                         "VALUES(?, ?, ?, ?, ?, ?, ?, ?) RETURNING id", bt, ba, tt, age, user.id, uname(user)[:60], now_s, now_s))["id"]
    for i, q in enumerate(clean):
        await db.execute("INSERT INTO quiz_questions(quiz_id, pos, kind, prompt, data) VALUES(?, ?, ?, ?, ?)", qid, i, q["kind"], q["prompt"], json.dumps(q["data"], ensure_ascii=False))
    return web.json_response({"ok": True, "id": qid})


QUIZ_SEED_FILE = Path(__file__).with_name("quiz_seed.json")


async def seed_quizzes() -> int:
    """Tayyor kitob testlari (quiz_seed.json, konspektlar asosida, har biri 20 savol) — bir marta qo'shiladi.
    Shu kitobga test allaqachon bo'lsa yoki bosh koordinator tayyor testni o'chirgan bo'lsa — qayta qo'shilmaydi."""
    if not QUIZ_SEED_FILE.exists():
        return 0
    try:
        items = json.loads(QUIZ_SEED_FILE.read_text(encoding="utf-8"))
    except Exception:
        logging.exception("quiz_seed.json o'qilmadi")
        return 0
    row = await db.fetchrow("SELECT value FROM settings WHERE key='quiz_seed'")
    done = set(json.loads(row["value"])) if row else set()
    have = {_bk_key(r["book_title"]) for r in await db.fetch("SELECT book_title FROM quizzes")}
    now_s, added = now_local().strftime("%Y-%m-%d %H:%M"), 0
    for it in items:
        k = _bk_key(it.get("book_title"))
        if not k or k in done:
            continue
        done.add(k)
        if k in have:
            continue
        try:
            clean = [_quiz_q_clean(q) for q in it["questions"]][:QUIZ_MAX_Q]
        except ApiError as e:
            logging.warning("Tayyor test o'tkazib yuborildi (%s): %s", it.get("book_title"), e)
            continue
        qid = (await db.insert_returning(
            "INSERT INTO quizzes(book_title, book_author, title, age_from, created_by, author_name, created_at, updated_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?) RETURNING id", it["book_title"], it.get("book_author"), it.get("title"),
            it.get("age_from"), 0, "Tayyor test (konspekt asosida)", now_s, now_s))["id"]
        for i, q in enumerate(clean):
            await db.execute("INSERT INTO quiz_questions(quiz_id, pos, kind, prompt, data) VALUES(?, ?, ?, ?, ?)",
                             qid, i, q["kind"], q["prompt"], json.dumps(q["data"], ensure_ascii=False))
        added += 1
    await db.execute("INSERT INTO settings(key, value) VALUES('quiz_seed', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                     json.dumps(sorted(done), ensure_ascii=False))
    if added:
        logging.info("Tayyor kitob testlari qo'shildi: %d", added)
    return added


async def api_quiz_submit(request: web.Request):
    """{child_id?, answers: {savol_id: javob}} — natija; hammasi to'g'ri bo'lsa — sertifikat."""
    uid = await _rec_reader(request)
    user = request["user"]
    q = await db.fetchrow("SELECT * FROM quizzes WHERE id=?", _int(request.match_info["quiz_id"], "test"))
    if not q:
        raise ApiError("Test topilmadi.", 404)
    body = await request.json()
    child = await _own_child(request, body.get("child_id")) if body.get("child_id") else None
    ans = body.get("answers") if isinstance(body.get("answers"), dict) else {}
    rows = await _quiz_rows(q["id"])
    if not rows:
        raise ApiError("Testda savol yo‘q.")
    ok = {r["id"]: _quiz_check(r, ans.get(str(r["id"]))) for r in rows}
    score = sum(ok.values())
    perfect = score == len(rows)
    name = child["name"] if child else uname(user)
    row = await db.insert_returning("INSERT INTO quiz_attempts(quiz_id, user_id, child_id, name, score, total, perfect, answers, created_at) "
                                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id", q["id"], uid, child["id"] if child else None, name[:80],
                                    score, len(rows), 1 if perfect else 0, json.dumps(ans, ensure_ascii=False)[:20000], now_local().strftime("%Y-%m-%d %H:%M"))
    aid = row["id"]
    return web.json_response({"score": score, "total": len(rows), "perfect": perfect, "wrong": [i for i, v in ok.items() if not v],
                              "attempt": aid, "cert": f"/quiz-cert/{aid}/{_cert_token(aid)}.png" if perfect else None,
                              "can_send": QUIZ_CERT_SEND and perfect})


async def _quiz_cert_png(aid: int) -> tuple:
    a = await db.fetchrow("SELECT * FROM quiz_attempts WHERE id=? AND perfect=1", aid)
    if not a:
        raise ApiError("Sertifikat topilmadi.", 404)
    q = await db.fetchrow("SELECT * FROM quizzes WHERE id=?", a["quiz_id"])
    await ensure_fonts()
    title = f"«{q['book_title'] if q else 'Kitob'}» — test sertifikati"
    detail = f"{(q['book_author'] + '  ·  ') if q and q['book_author'] else ''}{a['total']} ta savolning barchasiga to‘g‘ri javob"
    d = datetime.strptime(a["created_at"][:10], "%Y-%m-%d")
    png = await asyncio.to_thread(render_certificate, a["name"] or "", title, detail,
                                  "Kitobni chuqur o‘qib, barcha savollarga to‘g‘ri javob bergani uchun", d.strftime("%d.%m.%Y"))
    return a, q, png


async def page_quiz_cert(request: web.Request):
    """Sertifikat rasmi (imzolangan havola — Telegram ichida yuklab olish uchun)."""
    aid = _int(request.match_info["aid"], "sertifikat")
    if not hmac.compare_digest(request.match_info["tok"], _cert_token(aid)):
        raise web.HTTPNotFound()
    try:
        _, _, png = await _quiz_cert_png(aid)
    except ApiError:
        raise web.HTTPNotFound()
    return web.Response(body=png, content_type="image/png", headers={"Content-Disposition": f'inline; filename="sertifikat_{aid}.png"',
                                                                     "Cache-Control": "private, max-age=86400"})


async def api_quiz_cert_send(request: web.Request):
    """Bot sertifikatni shaxsiy chatga yuboradi (matn tasdiqlangach yoqiladi)."""
    if not QUIZ_CERT_SEND:
        raise ApiError("Hozircha sertifikatni ilovadan yuklab oling.", 403)
    from aiogram.types import BufferedInputFile
    uid = await _rec_reader(request)
    a, q, png = await _quiz_cert_png(_int(request.match_info["aid"], "sertifikat"))
    if a["user_id"] != uid:
        raise ApiError("Bu sertifikat sizniki emas.", 403)
    await request.app["bot"].send_photo(uid, BufferedInputFile(png, filename=f"sertifikat_{a['id']}.png"),
                                        caption=signed(f"🏆 <b>{esc(a['name'])}</b> — «{esc(q['book_title'])}» kitobi bo‘yicha test sertifikati!\nTabriklaymiz! 👏"))
    await db.execute("UPDATE quiz_attempts SET cert_sent=1 WHERE id=?", a["id"])
    return web.json_response({"ok": True})


async def api_reader(request: web.Request):
    """Kitobxon javoni — maktabdagi hamma ko'radi: nimani o'qiyapti, o'qimoqchi, o'qigan (nomi, muallif, progress)."""
    await _rec_reader(request)
    cid = _int(request.query.get("child_id"), "o‘quvchi")
    child = await db.get_child_any(cid)
    if not child:
        raise ApiError("O‘quvchi topilmadi.", 404)
    rows = await db.fetch("SELECT * FROM books WHERE child_id=? ORDER BY id DESC", cid)
    out = [book_out(r) for r in rows]
    summ, qs = await _book_notes([r["id"] for r in rows])
    for x in out:
        x.pop("note", None)                 # izohi — shaxsiy
        x["summary"], x["quotes"] = summ.get(x["id"], ""), qs.get(x["id"], [])     # xulosa va iqtiboslar — hammaga
    sy = school_year_start(now_local().date()).isoformat()
    done = sorted([x for x in out if x["status"] == "done"], key=lambda x: x["finished"] or "", reverse=True)
    return web.json_response({"name": child["name"], "group": child["group_title"], "reading": [x for x in out if x["status"] == "reading"],
                              "want": [x for x in out if x["status"] == "want"], "finished": done,
                              "finished_year": sum(1 for x in done if (x["finished"] or "") >= sy)})


async def api_recbooks_bulk(request: web.Request):
    """Bosh koordinator: {list, text — har qatorda bitta kitob, age_from?, age_to? (yosh yozilmagan qatorlarga)}."""
    _require_director(request)
    body = await request.json()
    lst = body.get("list")
    if lst not in REC_LISTS:
        raise ApiError("Ro‘yxatni tanlang.")
    d_from, d_to = _rec_age(body.get("age_from"), "Yoshdan"), None
    have = {_rec_norm(r["title"]) for r in await db.fetch("SELECT title FROM rec_books WHERE list=?", lst)}
    pos0 = (await db.fetchrow("SELECT COALESCE(MAX(pos), 0) AS m FROM rec_books WHERE list=?", lst))["m"] or 0
    if len(have) >= REC_MAX:
        raise ApiError(f"Bitta ro‘yxatda ko‘pi bilan {REC_MAX} ta kitob bo‘ladi.")
    added, skipped, bad, similar = 0, [], [], []
    now_s = now_local().strftime("%Y-%m-%d %H:%M")
    for raw in str(body.get("text") or "").splitlines()[:REC_MAX]:
        if not raw.strip():
            continue
        p_ = _rec_parse_line(raw)
        if not p_:
            bad.append(raw.strip()[:60])
            continue
        title, author, a_from, a_to = p_
        if a_from is not None and not 3 <= a_from <= 18 or a_to is not None and not 3 <= a_to <= 18:
            a_from = a_to = None
        a_to = None                                     # «necha yoshgacha» saqlanmaydi
        if a_from is None:
            a_from = d_from
        k = _rec_norm(title)
        if k in have:
            skipped.append(title)
            continue
        if len(have) >= REC_MAX:
            break
        sim_ = await _rec_dupes(title, author, lst)
        if sim_:
            similar.append({"title": title, "like": sim_[0]["title"]})
        have.add(k)
        pos0 += 1
        await db.execute("INSERT INTO rec_books(list, title, author, age_from, age_to, pos, created_by, created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                         lst, title, author or None, a_from, a_to, pos0, request["user"].id, now_s)
        added += 1
    if not added and not skipped:
        raise ApiError("Kitoblarni yozing: har qatorda bitta kitob.")
    return web.json_response({"added": added, "skipped": skipped, "bad": bad, "similar": similar})


async def _rec_add_one(request, body):
    """Bosh koordinator: bitta kitob {list, title, author, age_from, age_to, note, force?}; o'xshashi bo'lsa — 409."""
    lst = body.get("list")
    if lst not in REC_LISTS:
        raise ApiError("Ro‘yxatni tanlang.")
    title = " ".join(str(body.get("title") or "").split())[:150]
    if len(title) < 2:
        raise ApiError("Kitob nomini yozing.")
    author = " ".join(str(body.get("author") or "").split())[:100]
    a_from, a_to = _rec_age(body.get("age_from"), "Yoshdan"), None
    if any(_rec_norm(r["title"]) == _rec_norm(title) for r in await db.fetch("SELECT title FROM rec_books WHERE list=?", lst)):
        raise ApiError("Bu kitob shu ro‘yxatda allaqachon bor.", 409)
    if not body.get("force"):
        d_ = await _rec_dupes(title, author, lst)
        if d_:
            raise ApiError(f"Ro‘yxatda shunga o‘xshash kitob bor: «{d_[0]['title']}».", 409, {"dupes": d_})
    n = (await db.fetchrow("SELECT COUNT(*) AS n FROM rec_books WHERE list=?", lst))["n"]
    if n >= REC_MAX:
        raise ApiError(f"Bitta ro‘yxatda ko‘pi bilan {REC_MAX} ta kitob bo‘ladi.")
    pos = ((await db.fetchrow("SELECT COALESCE(MAX(pos), 0) AS m FROM rec_books WHERE list=?", lst))["m"] or 0) + 1
    await db.execute("INSERT INTO rec_books(list, title, author, age_from, age_to, note, pos, created_by, created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     lst, title, author or None, a_from, a_to, str(body.get("note") or "").strip()[:300] or None, pos, request["user"].id,
                     now_local().strftime("%Y-%m-%d %H:%M"))
    return web.json_response({"ok": True, "added": 1})


async def api_recbooks_save(request: web.Request):
    """Bosh koordinator: bitta kitobni tahrirlash {id, title, author, age_from, age_to, note} yoki {id, delete: true}
    yoki butun ro'yxatni tozalash {clear: list}. Jamoa tavsiyasini uni kiritgan odam ham o'chira oladi."""
    body = await request.json()
    if body.get("id") and body.get("delete") and not is_director(request["user"].id):
        uid = await _rec_reader(request)
        await _rec_votes_migrate()
        r0 = await db.fetchrow("SELECT * FROM rec_books WHERE id=?", _int(body.get("id"), "kitob"))
        if r0 and await db.fetchrow("SELECT 1 AS x FROM rec_votes WHERE rec_id=? AND user_id=?", r0["id"], uid):
            await db.execute("DELETE FROM rec_votes WHERE rec_id=? AND user_id=?", r0["id"], uid)      # o'z tavsiyasini qaytarib oladi
            left = await db.fetch("SELECT user_id FROM rec_votes WHERE rec_id=? ORDER BY created_at, user_id", r0["id"])
            if r0["list"] == "jamoa" and not left:
                await audit(request, "recbook_delete", "recbook", r0["id"], r0["title"], None, {"before": dict(r0)})
                await db.execute("DELETE FROM rec_books WHERE id=?", r0["id"])
            elif r0["list"] == "jamoa" and r0["created_by"] == uid:
                await db.execute("UPDATE rec_books SET created_by=? WHERE id=?", left[0]["user_id"], r0["id"])
            return web.json_response({"ok": True})
    _require_director(request)
    if body.get("clear"):
        if body["clear"] not in REC_LISTS:
            raise ApiError("Ro‘yxatni tanlang.")
        rows_ = await _rows("SELECT * FROM rec_books WHERE list=?", body["clear"])
        if rows_:
            vs = await _rows("SELECT v.* FROM rec_votes v JOIN rec_books b ON b.id = v.rec_id WHERE b.list=?", body["clear"])
            await audit(request, "recbook_clear", "recbook", body["clear"], f"{REC_LISTS[body['clear']]} — {len(rows_)} ta kitob", None, {"rows": rows_, "votes": vs})
        await db.execute("DELETE FROM rec_votes WHERE rec_id IN (SELECT id FROM rec_books WHERE list=?)", body["clear"])
        await db.execute("DELETE FROM rec_books WHERE list=?", body["clear"])
        return web.json_response({"ok": True})
    if not body.get("id"):
        return await _rec_add_one(request, body)
    rid = _int(body.get("id"), "kitob")
    r = await db.fetchrow("SELECT * FROM rec_books WHERE id=?", rid)
    if not r:
        raise ApiError("Kitob topilmadi.", 404)
    if body.get("delete"):
        await audit(request, "recbook_delete", "recbook", rid, r["title"], None, {"before": dict(r), "votes": await _rows("SELECT * FROM rec_votes WHERE rec_id=?", rid)})
        await db.execute("DELETE FROM rec_votes WHERE rec_id=?", rid)
        await db.execute("DELETE FROM rec_ratings WHERE rec_id=?", rid)
        await db.execute("DELETE FROM rec_books WHERE id=?", rid)          # fikrlar qoladi — tiklansa qaytadi
        return web.json_response({"ok": True})
    title = " ".join(str(body.get("title") or "").split())[:150]
    if len(title) < 2:
        raise ApiError("Kitob nomini yozing.")
    author = " ".join(str(body.get("author") or "").split())[:100]
    a_from, a_to = _rec_age(body.get("age_from"), "Yoshdan"), None
    note = str(body.get("note") or "").strip()[:300]
    lst = body.get("list") if body.get("list") in REC_LISTS else r["list"]
    await audit(request, "recbook_edit", "recbook", rid, r["title"], None, {"before": dict(r)})
    await db.execute("UPDATE rec_books SET title=?, author=?, age_from=?, age_to=?, note=?, list=? WHERE id=?",
                     title, author or None, a_from, a_to, note or None, lst, rid)
    return web.json_response({"ok": True})


async def api_reading_stats(request: web.Request):
    await _require_staff(request)
    return web.json_response(await reading_stats(request.query.get("period", "week")))


async def api_attendance_stats(request: web.Request):
    _require_director(request)
    return web.json_response(await attendance_stats(request.query.get("period", "week")))


async def api_coord_rating(request: web.Request):
    """Bosh koordinator va ko'ruvchi — to'liq. Koordinatorlar ham ko'radi: o'z o'rni va batafsil ko'rsatkichlari,
    boshqalarning esa faqat ballari."""
    uid = request["user"].id
    full = is_director(uid) or is_viewer(uid)
    if not full:
        await _require_staff(request)
    d = await coord_rating_pro(request.query.get("period", "month"), fresh=full)
    return web.json_response(_rating_for(d, uid, full))


# ---------------------------- 🏆 Eng yaxshi sinf reytingi: 14 mezon (ballarni bosh koordinator o'zgartiradi) ----------------------------
# Hamma ko'rsatkich o'quvchi soniga nisbatan (foiz, bola boshiga) olinadi — kichik va katta sinflar teng solishtiriladi.
# O'rin ballari: teng natijali sinflar bir xil o'rinni oladi.
CLS_DEF = {"daily": 20, "daily_pl": [5, 4, 3, 1], "read_avg": 5, "read_pl": [10, 8, 6], "c_pl": [10, 8, 6, 3], "c_avg": 3,
           "insho_pl": [3, 2, 1, 1], "xulq_pl": [3, 2, 1, 1], "nolate": 5, "att_pl": [3, 2], "compl_pl": [5, 4, 3, 1],
           "nofight": 10, "olymp": 10, "resolve": 5, "resolve_h": [24, 96], "progress": 10}
CLS_CRIT = [  # (kalit, nomi)
    ("daily", "Kundalik vazifalar bajarilishi"), ("read", "Kitobxonlik"), ("c_pl", "Musobaqadagi o‘rni"), ("c_avg", "Musobaqada maktab o‘rtachasidan yuqori"),
    ("insho", "Insho baholari"), ("xulq", "Xulq baholari"), ("nolate", "Kechikkan o‘quvchi yo‘qligi"), ("att", "Davomat"),
    ("compl", "Ota-onalar shikoyati kamligi"), ("nofight", "Urush (janjal) bo‘lmagani"), ("olymp", "Olimpiadalarda qatnashish"),
    ("resolve", "Koordinator masalalarni tez hal qilishi"), ("extra", "Qo‘shimcha ball"), ("progress", "O‘sish (progress)")]
OLY_LEVELS = {"school": "Maktab", "district": "Tuman", "region": "Viloyat", "republic": "Respublika", "intl": "Xalqaro"}
OLY_RESULTS = {"took": "Qatnashdi", "prize": "Sovrindor", "winner": "G‘olib"}
_cls_cfg: dict = {}


async def cls_cfg(fresh: bool = False) -> dict:
    if _cls_cfg and not fresh:
        return _cls_cfg
    r = await db.fetchrow("SELECT value FROM settings WHERE key='class_rate_cfg'")
    raw = json.loads(r["value"]) if r else {}
    out = json.loads(json.dumps(CLS_DEF))
    for k, v in raw.items():
        if k not in out:
            continue
        try:
            if isinstance(out[k], list):
                vv = [max(0.0, min(100.0, float(x))) for x in v][:len(out[k])]
                out[k] = vv + out[k][len(vv):]
            else:
                out[k] = max(0.0, min(100.0, float(v)))
        except (TypeError, ValueError):
            pass
    _cls_cfg.clear(); _cls_cfg.update(out)
    return _cls_cfg


def cls_max(c: dict) -> float:
    return round(c["daily"] + c["daily_pl"][0] + max(c["read_pl"][0], c["read_avg"]) + c["c_pl"][0] + c["c_avg"] + c["insho_pl"][0] + c["insho_pl"][3]
                 + c["xulq_pl"][0] + c["xulq_pl"][3] + c["nolate"] + c["att_pl"][0] + c["compl_pl"][0] + c["nofight"] + c["olymp"] + c["resolve"] + c["progress"], 1)


def _dense_places(vals: dict, high_good: bool = True) -> dict:
    """{gid: qiymat} → {gid: o'rin}; teng qiymat — bir xil o'rin (1, 1, 2 ...)."""
    uniq = sorted({round(v, 4) for v in vals.values()}, reverse=high_good)
    return {g: uniq.index(round(v, 4)) + 1 for g, v in vals.items()}


async def _cls_period(period: str):
    t = now_local().date()
    if period == "year":
        a = school_year_start(t)
        return a, t, f"{a.year}–{a.year + 1} o‘quv yili"
    s_, e_, _w, label = await period_range(period if period in ("week", "month") else "month")
    return s_, e_, label


async def class_rating(period: str = "month", rng=None) -> dict:
    C = await cls_cfg()
    start, end, label = rng or await _cls_period(period)
    now = now_local(); today_d = now.date()
    groups = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    coords = {r["group_id"]: r["name"] for r in await db.fetch("SELECT group_id, name FROM coordinators")}
    kids = [dict(c) for c in await db.fetch("SELECT id, group_id FROM children") if c["group_id"] in groups]
    by_g: dict = {}
    for k in kids:
        by_g.setdefault(k["group_id"], []).append(k["id"])
    G = [g for g in groups if by_g.get(g)]
    res = {g: {"crit": {}, "info": {}} for g in G}

    def put(g, k, pts, info=""):
        res[g]["crit"][k] = round(pts, 2)
        if info:
            res[g]["info"][k] = info

    def _avg_share(v, avg, high_good=True):
        """Maktab o'rtachasiga nisbatan ulush (0..1): o'rtacha va undan yaxshi — 1; past bo'lsa — natijasiga qarab (v / o'rtacha)."""
        if high_good:
            return 1.0 if v >= avg or avg <= 0 else max(0.0, v / avg)
        return 1.0 if v <= avg else (avg / v if v else 1.0)

    def places(vals, pl, avg_pts=None, high_good=True, key=None, unit="", fmt=lambda v: v):
        """O'rin ballari: pl[0..] — 1-, 2-, 3-o'rin; avg_pts — o'rtachadan yaxshi bo'lgan qolganlarga."""
        if not vals:
            return
        avg = sum(vals.values()) / len(vals)
        P = _dense_places(vals, high_good)
        for g, v in vals.items():
            p = P[g]
            pts = pl[p - 1] if p <= len(pl) else 0
            if p > len(pl) and avg_pts is not None:                    # o'rtachaga nisbatan ulush: o'rtacha va undan yaxshi — to'liq
                pts = avg_pts * _avg_share(v, avg, high_good)
            put(g, key, pts, f"{fmt(v)}{unit} · {p}-o‘rin · maktab o‘rtachasi {fmt(round(avg, 1))}{unit}")
    # 1. kundalik vazifalar (+ o'rin) va 14. o'sish
    first = {r["group_id"]: r["d"] for r in await db.fetch(
        "SELECT c.group_id, MIN(r.day) AS d FROM reports r JOIN children c ON c.id = r.child_id WHERE r.submitted_at IS NOT NULL GROUP BY c.group_id")}

    async def avg_pct(a, b):
        out = {}
        for g in G:
            st = max(a, datetime.strptime(first[g], "%Y-%m-%d").date()) if first.get(g) else a
            if st > b:
                continue
            sc = await period_scores([{"id": i, "group_id": g} for i in by_g[g]], st, b)
            out[g] = sum(x["pct"] for x in sc.values()) / len(sc) if sc else 0
        return out
    cur = await avg_pct(start, end)
    for g, v in cur.items():
        put(g, "daily", C["daily"] * v / 100, f"o‘rtacha {round(v)}%")
    if cur:
        avg = sum(cur.values()) / len(cur)
        P = _dense_places(cur)
        for g, v in cur.items():
            p = P[g]
            b = C["daily_pl"][p - 1] if p <= 3 else round(C["daily_pl"][3] * _avg_share(v, avg), 2)
            res[g]["crit"]["daily"] = round(res[g]["crit"]["daily"] + b, 2)
            res[g]["info"]["daily"] += f" · {p}-o‘rin (+{b:g}) · maktab o‘rtachasi {round(avg)}%"
    ln = (end - start).days + 1
    pe, ps = start - timedelta(days=1), start - timedelta(days=ln)
    prev = await avg_pct(ps, pe)
    gain = {}
    for g in G:
        if g in cur and g in prev:
            c_, p_ = cur[g], prev[g]
            gain[g] = (c_ - p_) / max(1.0, 100 - p_) if c_ >= p_ else (c_ - p_) / max(1.0, p_)
    gmax = max([v for v in gain.values() if v > 0] or [0])
    for g in G:
        if g in gain:
            put(g, "progress", C["progress"] * gain[g] / gmax if gmax and gain[g] > 0 else 0,
                f"{round(prev[g])}% → {round(cur[g])}% ({'+' if cur[g] >= prev[g] else ''}{round(cur[g] - prev[g])}%)")
        else:
            put(g, "progress", 0, "o‘tgan davr ma’lumoti yo‘q")
    # 2. kitobxonlik — bola boshiga kunlik bet
    rep_last = today_d if now.hour >= DEADLINE_HOUR else today_d - timedelta(days=1)
    days = [d for d in ((start + timedelta(days=i)) for i in range((min(end, rep_last) - start).days + 1)) if not holiday(d.isoformat())]
    if days:
        rows = await db.fetch("SELECT c.group_id, SUM(r.pages) AS p FROM reports r JOIN children c ON c.id = r.child_id "
                              "WHERE r.day BETWEEN ? AND ? AND r.submitted_at IS NOT NULL GROUP BY c.group_id", days[0].isoformat(), days[-1].isoformat())
        pg = {r["group_id"]: int(r["p"] or 0) for r in rows}
        rd = {g: pg.get(g, 0) / (len(by_g[g]) * len(days)) for g in G}
        avg = sum(rd.values()) / len(rd)
        P = _dense_places(rd)
        for g, v in rd.items():
            p = P[g]
            pts = C["read_pl"][p - 1] if p <= 3 and v > 0 else (C["read_avg"] if v >= avg else (C["read_avg"] * v / avg if avg else 0))
            put(g, "read", pts, f"bola boshiga {round(v, 1)} bet/kun · {p}-o‘rin · maktab o‘rtachasi {round(avg, 1)}")
    # 3–4. musobaqalar
    contests = await _contest_rows(start, end)
    for g in G:
        cs = [(t_, rows[g], avg) for t_, rows, avg in contests if g in rows]
        if not cs:
            continue
        pl = [(C["c_pl"][r["place"] - 1] if r["place"] <= 3 else C["c_pl"][3]) if r["pct"] > 0 else 0 for _t, r, _a in cs]
        put(g, "c_pl", sum(pl) / len(pl), ", ".join(f"«{t_}»: {r['place']}-o‘rin" if r["pct"] > 0 else f"«{t_}»: qatnashmadi" for t_, r, _a in cs))
        put(g, "c_avg", C["c_avg"] * sum(_avg_share(r["pct"], avg) for _t, r, avg in cs) / len(cs),
            ", ".join(f"«{t_}»: {r['pct']}% (o‘rtacha {round(avg)}%)" for t_, r, avg in cs))
    # 5–6. insho va xulq — sinf o'rtacha bahosi
    gr = await db.fetch("SELECT g.child_id, g.insho, g.xulq, c.group_id FROM weekly_grades g JOIN children c ON c.id = g.child_id WHERE g.week BETWEEN ? AND ?",
                        (week_start(start)).isoformat(), end.isoformat())
    for it in ("insho", "xulq"):
        vals: dict = {}
        for r in gr:
            if r[it] is not None and r["group_id"] in res:
                vals.setdefault(r["group_id"], []).append(r[it])
        av = {g: sum(v) / len(v) for g, v in vals.items()}
        if av:
            a_ = sum(av.values()) / len(av)
            P = _dense_places(av)
            pl = C[f"{it}_pl"]
            for g, v in av.items():
                p = P[g]
                pts = (pl[p - 1] if p <= 3 else 0) + pl[3] * _avg_share(v, a_)
                put(g, it, pts, f"o‘rtacha {round(v, 1)} ball · {p}-o‘rin · maktab o‘rtachasi {round(a_, 1)}")
    # 7–8. kechikish va davomat
    att_last = today_d if now.strftime("%H:%M") > (await rate_cfg())["rules"]["att_deadline"] else today_d - timedelta(days=1)
    adays = [d.isoformat() for d in ((start + timedelta(days=i)) for i in range((min(end, att_last) - start).days + 1)) if not att_off(d)]
    lates: dict = {}
    for r in await db.fetch("SELECT group_id, day FROM late_marks WHERE late=1 AND day BETWEEN ? AND ?", start.isoformat(), end.isoformat()):
        lates[r["group_id"]] = lates.get(r["group_id"], 0) + 1
    for g in G:
        if adays:
            put(g, "nolate", C["nolate"] * max(0.0, 1 - lates.get(g, 0) / len(adays)), f"{lates.get(g, 0)} kun kechikkan bor" if lates.get(g) else "kechikish qayd etilmagan")
    att: dict = {}
    for r in await db.fetch("SELECT group_id, status, day FROM attendance WHERE day BETWEEN ? AND ?", start.isoformat(), end.isoformat()):
        if r["group_id"] in res and not att_off(r["day"]):
            a = att.setdefault(r["group_id"], [0, 0]); a[1] += 1
            if r["status"] == "present":
                a[0] += 1
    ar = {g: 100 * a[0] / a[1] for g, a in att.items() if a[1]}
    if ar:
        avg = sum(ar.values()) / len(ar)
        top = max(ar.values())
        for g, v in ar.items():
            pts = C["att_pl"][0] if round(v, 4) == round(top, 4) else C["att_pl"][1] * _avg_share(v, avg)
            put(g, "att", pts, f"{round(v, 1)}% · maktab o‘rtachasi {round(avg, 1)}%")
    # 9. shikoyatlar — 10 o'quvchiga nechta (kam — yaxshi)
    cm: dict = {}
    for r in await db.fetch("SELECT group_id FROM feedback WHERE kind='shikoyat' AND from_role='parent' AND created_at >= ? AND created_at <= ?",
                            start.isoformat(), end.isoformat() + " 23:59"):
        if r["group_id"] in res:
            cm[r["group_id"]] = cm.get(r["group_id"], 0) + 1
    rate = {g: 10 * cm.get(g, 0) / len(by_g[g]) for g in G}
    places(rate, C["compl_pl"][:3], C["compl_pl"][3], high_good=False, key="compl", unit=" ta / 10 o‘quvchi", fmt=lambda v: round(v, 2))
    for g in G:
        if g in res and "compl" in res[g]["info"]:
            res[g]["info"]["compl"] = f"{cm.get(g, 0)} ta shikoyat · " + res[g]["info"]["compl"]
    # 10. urush (janjal) holatlari
    inc: dict = {}
    for r in await db.fetch("SELECT group_id FROM class_incidents WHERE kind='fight' AND day BETWEEN ? AND ?", start.isoformat(), end.isoformat()):
        inc[r["group_id"]] = inc.get(r["group_id"], 0) + 1
    for g in G:
        put(g, "nofight", 0 if inc.get(g) else C["nofight"], f"{inc[g]} ta holat qayd etilgan" if inc.get(g) else "urush (janjal) qayd etilmagan")
    # 11. olimpiadalar — tasdiqlangan qatnashishlar, bola boshiga
    ol: dict = {}
    for r in await db.fetch("SELECT group_id, child_ids FROM olympiads WHERE status='approved' AND day BETWEEN ? AND ?", start.isoformat(), end.isoformat()):
        try:
            n_ = len(json.loads(r["child_ids"] or "[]")) or 1
        except Exception:
            n_ = 1
        ol[r["group_id"]] = ol.get(r["group_id"], 0) + n_
    orate = {g: ol.get(g, 0) / len(by_g[g]) for g in G}
    omax = max(orate.values() or [0])
    for g in G:
        put(g, "olymp", C["olymp"] * orate[g] / omax if omax else 0, f"{ol.get(g, 0)} ta qatnashish" + (f" · bola boshiga {round(orate[g], 2)}" if ol.get(g) else ""))
    # 12. koordinator masalalarni tez hal qilishi — murojaatlar va ro'yxat so'rovlari, o'rtacha soat
    h0, h1 = C["resolve_h"]
    sp: dict = {}
    nowx = now.replace(tzinfo=None)

    def hrs(a, b):
        try:
            a_ = datetime.strptime(str(a)[:16].replace("T", " "), "%Y-%m-%d %H:%M")
            b_ = datetime.strptime(str(b)[:16].replace("T", " "), "%Y-%m-%d %H:%M") if b else nowx
            return max(0.0, (b_ - a_).total_seconds() / 3600)
        except (TypeError, ValueError):
            return None
    for r in await db.fetch("SELECT group_id, created_at, answered_at FROM feedback WHERE to_role='coord' AND created_at >= ? AND created_at <= ?",
                            start.isoformat(), end.isoformat() + " 23:59"):
        h = hrs(r["created_at"], r["answered_at"])
        if h is not None and r["group_id"] in res:
            sp.setdefault(r["group_id"], []).append(h)
    for r in await db.fetch("SELECT group_id, created_at, decided_at FROM link_requests WHERE created_at >= ? AND created_at <= ?",
                            start.isoformat(), end.isoformat() + " 23:59"):
        h = hrs(r["created_at"], r["decided_at"])
        if h is not None and r["group_id"] in res:
            sp.setdefault(r["group_id"], []).append(h)
    for g in G:
        hs = sp.get(g)
        if not hs:
            put(g, "resolve", C["resolve"], "bu davrda masala bo‘lmagan")
            continue
        avg_h = sum(hs) / len(hs)
        f = 1.0 if avg_h <= h0 else max(0.0, 1 - (avg_h - h0) / max(1, h1 - h0))
        put(g, "resolve", C["resolve"] * f, f"{len(hs)} ta masala · o‘rtacha {round(avg_h, 1)} soatda hal qilingan")
    # 13. qo'shimcha ball
    bon: dict = {}
    for r in await db.fetch("SELECT group_id, points, reason FROM class_bonus WHERE day BETWEEN ? AND ?", start.isoformat(), end.isoformat()):
        b = bon.setdefault(r["group_id"], [0.0, []]); b[0] += float(r["points"]); b[1].append(f"{float(r['points']):+g} {r['reason'] or ''}".strip())
    for g in G:
        if g in bon:
            put(g, "extra", bon[g][0], "; ".join(bon[g][1]))
    items = []
    for g in G:
        cr = res[g]["crit"]
        total = round(sum(cr.values()), 1)
        items.append({"group_id": g, "title": groups[g], "coordinator": coords.get(g) or "", "children": len(by_g[g]), "total": total,
                      "crit": {k: {"pts": cr.get(k), "info": res[g]["info"].get(k, "")} for k, _t in CLS_CRIT}})
    items.sort(key=lambda x: (-x["total"], title_key(x["title"])))
    P = _dense_places({x["group_id"]: x["total"] for x in items})
    for x in items:
        x["rank"] = P[x["group_id"]]
    mx = {"daily": C["daily"] + C["daily_pl"][0], "read": max(C["read_pl"][0], C["read_avg"]), "c_pl": C["c_pl"][0], "c_avg": C["c_avg"],
          "insho": C["insho_pl"][0] + C["insho_pl"][3], "xulq": C["xulq_pl"][0] + C["xulq_pl"][3], "nolate": C["nolate"], "att": C["att_pl"][0],
          "compl": C["compl_pl"][0], "nofight": C["nofight"], "olymp": C["olymp"], "resolve": C["resolve"], "extra": None, "progress": C["progress"]}
    return {"label": label, "period": period, "start": start.isoformat(), "end": end.isoformat(), "items": items, "max_total": cls_max(C),
            "crit": [{"key": k, "title": t, "max": mx[k]} for k, t in CLS_CRIT]}


async def api_class_rating(request: web.Request):
    uid = request["user"].id
    staff = bool(await teacher_groups(request.app["bot"], uid)) or is_viewer(uid)
    if not staff and not await db.children_of(uid):
        raise ApiError("Reyting maktab ota-onalari va xodimlari uchun.", 403)
    p = request.query.get("period") or "month"
    if quarter_key(p) is not None:
        a_, b_, l_ = quarter_bounds(quarter_key(p))
        d = await class_rating(p, rng=(a_, b_, l_))
    else:
        d = await class_rating(p if p in ("week", "month", "year") else "month")
    mine = {c["group_id"] for c in await db.children_of(uid)} | {g["id"] for g in await teacher_groups(request.app["bot"], uid)} if not is_director(uid) else set()
    for x in d["items"]:
        x["me"] = x["group_id"] in mine
        if not staff:
            x.pop("crit", None)                       # ota-onaga — faqat o'rin va ball
    d.update({"staff": staff, "can_edit": is_director(uid)})
    return web.json_response(d)


CLS_CFG_LABELS = {"daily": "1. Kundalik vazifalar bajarilishi (to‘liq bo‘lsa)", "daily_pl": "1. Kundalik vazifalar o‘rni: 1, 2, 3-o‘rin, o‘rtachadan yuqori",
                  "read_avg": "2. Kitobxonlik — maktab o‘rtachasidan yuqori", "read_pl": "2. Kitobxonlik o‘rni: 1, 2, 3-o‘rin",
                  "c_pl": "3. Musobaqa: 1, 2, 3-o‘rin, qatnashgan", "c_avg": "4. Musobaqada maktab o‘rtachasidan yuqori",
                  "insho_pl": "5. Insho: 1, 2, 3-o‘rin, o‘rtachadan yuqori", "xulq_pl": "6. Xulq: 1, 2, 3-o‘rin, o‘rtachadan yuqori",
                  "nolate": "7. Kechikkan o‘quvchi yo‘qligi", "att_pl": "8. Davomat: eng yaxshi, o‘rtachadan yuqori",
                  "compl_pl": "9. Shikoyat eng kam: 1, 2, 3-o‘rin, o‘rtachadan kam", "nofight": "10. Urush (janjal) bo‘lmagani",
                  "olymp": "11. Olimpiadalarda eng ko‘p qatnashgan", "resolve": "12. Masalalarni tez hal qilish",
                  "resolve_h": "12. To‘liq ball — necha soatgacha, 0 ball — necha soatda", "progress": "14. Eng ko‘p o‘sgan sinf"}


async def api_class_rate_cfg(request: web.Request):
    uid = request["user"].id
    if request.method == "POST":
        _require_director(request)
        body = await request.json()
        if body.get("reset"):
            await db.execute("DELETE FROM settings WHERE key='class_rate_cfg'")
        else:
            cur = dict(await cls_cfg(fresh=True))
            for k, v in (body.get("cfg") or {}).items():
                if k not in CLS_DEF:
                    continue
                try:
                    if isinstance(CLS_DEF[k], list):
                        vv = [round(float(x), 1) for x in v]
                        if len(vv) != len(CLS_DEF[k]) or any(x < 0 or x > 100 for x in vv):
                            raise ValueError
                        cur[k] = vv
                    else:
                        x = round(float(v), 1)
                        if not 0 <= x <= 100:
                            raise ValueError
                        cur[k] = x
                except (TypeError, ValueError):
                    raise ApiError(f"«{CLS_CFG_LABELS.get(k, k)}» — raqamlarni to‘g‘ri yozing (0–100).")
            if cur["resolve_h"][1] <= cur["resolve_h"][0]:
                raise ApiError("12-mezon: 0 ball soati to‘liq ball soatidan katta bo‘lsin.")
            await db.execute("INSERT INTO settings(key, value) VALUES('class_rate_cfg', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", json.dumps(cur))
        await cls_cfg(fresh=True)
        await audit(request, "cls_cfg", "rating", None, "Sinflar reytingi ball tizimi o‘zgardi", None)
    elif not (await teacher_groups(request.app["bot"], uid) or is_viewer(uid)):
        raise ApiError("Ball tizimini xodimlar ko‘radi.", 403)
    c = await cls_cfg()
    return web.json_response({"cfg": c, "default": CLS_DEF, "labels": CLS_CFG_LABELS, "max_total": cls_max(c), "can_edit": is_director(uid)})


async def api_incidents(request: web.Request):
    """Urush (janjal) holatlari — faqat bosh koordinator yozadi (sinflar reytingi, 10-mezon)."""
    uid = request["user"].id
    if not (is_director(uid) or is_viewer(uid)):
        raise ApiError("Urush holatlarini bosh koordinator yuritadi.", 403)
    if request.method == "POST":
        _require_director(request)
        body = await request.json()
        if body.get("delete"):
            r = await db.fetchrow("SELECT * FROM class_incidents WHERE id=?", _int(body["delete"]))
            if r:
                await db.execute("DELETE FROM class_incidents WHERE id=?", r["id"])
                await audit(request, "incident_delete", "rating", r["id"], f"{r['day']} — {r['note'] or ''}", r["group_id"], {"before": dict(r)})
            return web.json_response({"ok": True})
        gid = _int(body.get("group_id"), "sinf")
        if not await db.get_group(gid):
            raise ApiError("Sinf topilmadi.", 404)
        day = str(body.get("day") or "")
        try:
            d = datetime.strptime(day, "%Y-%m-%d").date()
        except ValueError:
            raise ApiError("Sanani tanlang.")
        if d > now_local().date():
            raise ApiError("Kelajak sana bo‘lmaydi.")
        note = str(body.get("note") or "").strip()[:300]
        iid = (await db.insert_returning("INSERT INTO class_incidents(group_id, day, kind, note, created_by, created_at) VALUES(?, ?, 'fight', ?, ?, ?) RETURNING id",
                                         gid, day, note, uid, now_local().strftime("%Y-%m-%d %H:%M")))["id"]
        await audit(request, "incident_add", "rating", iid, f"{day} — {note}", gid)
        return web.json_response({"ok": True, "id": iid})
    titles = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    rows = await db.fetch("SELECT * FROM class_incidents ORDER BY day DESC, id DESC LIMIT 200")
    return web.json_response({"items": [{"id": r["id"], "group_id": r["group_id"], "title": titles.get(r["group_id"], "Sinf"), "day": r["day"], "note": r["note"] or ""} for r in rows],
                              "groups": [{"id": g, "title": t} for g, t in sorted(titles.items(), key=lambda x: title_key(x[1]))], "can_edit": is_director(uid)})


async def api_class_bonus(request: web.Request):
    """Sinflarga qo'shimcha ball (13-mezon) — bosh koordinator."""
    uid = request["user"].id
    if not (is_director(uid) or is_viewer(uid)):
        raise ApiError("Qo‘shimcha ballni bosh koordinator beradi.", 403)
    if request.method == "POST":
        _require_director(request)
        body = await request.json()
        if body.get("delete"):
            r = await db.fetchrow("SELECT * FROM class_bonus WHERE id=?", _int(body["delete"]))
            if r:
                await db.execute("DELETE FROM class_bonus WHERE id=?", r["id"])
                await audit(request, "cbonus_delete", "rating", r["id"], f"{float(r['points']):+g} — {r['reason'] or ''}", r["group_id"], {"before": dict(r)})
            return web.json_response({"ok": True})
        gid = _int(body.get("group_id"), "sinf")
        if not await db.get_group(gid):
            raise ApiError("Sinf topilmadi.", 404)
        try:
            pts = round(float(str(body.get("points")).replace(",", ".")), 1)
        except (TypeError, ValueError):
            raise ApiError("Ballni raqam bilan yozing (masalan 3 yoki -2).")
        if not pts or abs(pts) > 50:
            raise ApiError("Ball −50 dan 50 gacha bo‘lsin (0 emas).")
        reason = str(body.get("reason") or "").strip()[:200]
        if len(reason) < 3:
            raise ApiError("Sababini yozing.")
        day = str(body.get("day") or now_local().date().isoformat())
        try:
            datetime.strptime(day, "%Y-%m-%d")
        except ValueError:
            raise ApiError("Sanani tanlang.")
        bid = (await db.insert_returning("INSERT INTO class_bonus(group_id, day, points, reason, created_by, created_at) VALUES(?, ?, ?, ?, ?, ?) RETURNING id",
                                         gid, day, pts, reason, uid, now_local().strftime("%Y-%m-%d %H:%M")))["id"]
        await audit(request, "cbonus_add", "rating", bid, f"{pts:+g} — {reason}", gid)
        return web.json_response({"ok": True, "id": bid})
    titles = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    rows = await db.fetch("SELECT * FROM class_bonus ORDER BY day DESC, id DESC LIMIT 200")
    return web.json_response({"items": [{"id": r["id"], "group_id": r["group_id"], "title": titles.get(r["group_id"], "Sinf"), "day": r["day"],
                                         "points": float(r["points"]), "reason": r["reason"] or ""} for r in rows],
                              "groups": [{"id": g, "title": t} for g, t in sorted(titles.items(), key=lambda x: title_key(x[1]))], "can_edit": is_director(uid)})


# ---------------------------- 📥 Bosh koordinatorni kutib turgan ishlar ----------------------------
# Tasdiq kutayotgan topshiriqlar, olimpiadalar, bugungi kechikishlar cheklisti, javobsiz murojaatlar, yangi sinf so'rovlari.
# Ilovada: bo'lim ustida raqam + Maktab sahifasida «📥 Sizni kutmoqda» kartasi; bot: kuniga bir marta (tanlangan soatda) eslatma.
PENDING_DEF = {"on": True, "time": "16:00"}
PEND_EXTRA_MSG = True       # 16:00 eslatmasidagi qo‘shimcha qatorlar — matnlar tasdiqlangan (2026-11-05)


async def pending_cfg() -> dict:
    r = await db.fetchrow("SELECT value FROM settings WHERE key='pending_remind'")
    try:
        v = json.loads(r["value"]) if r else {}
    except ValueError:
        v = {}
    return {**PENDING_DEF, **{k: v[k] for k in ("on", "time") if k in v}}


def _hours_since(ts) -> int:
    try:
        return max(0, int((now_local().replace(tzinfo=None) - datetime.strptime(str(ts)[:16].replace("T", " "), "%Y-%m-%d %H:%M")).total_seconds() // 3600))
    except (TypeError, ValueError):
        return 0


async def director_pending(counts_only: bool = False) -> dict:
    t = now_local().date()
    tasks = await db.fetch("SELECT t.id, t.title, u.user_id, u.done_at, u.report FROM coord_task_users u JOIN coord_tasks t ON t.id = u.task_id "
                           "WHERE u.status='done' AND u.approved_at IS NULL ORDER BY u.done_at")
    oly = await db.fetch("SELECT * FROM olympiads WHERE status='pending' ORDER BY created_at, id")
    groups = await db.all_groups()
    off = att_off(t)
    marked = {r["group_id"] for r in await db.fetch("SELECT group_id FROM late_marks WHERE day=?", t.isoformat())}
    late_left = 0 if off else sum(1 for g in groups if g["chat_id"] not in marked)
    fb = await feedback_unanswered("admin")
    pg = (await db.fetchrow("SELECT COUNT(*) AS n FROM groups WHERE status='pending'"))["n"]
    old = [_hours_since(r["done_at"]) for r in tasks] + [_hours_since(r["created_at"]) for r in oly]
    out = {"tasks": len(tasks), "oly": len(oly), "late": late_left, "late_total": 0 if off else len(groups), "fb": fb, "groups": pg,
           "oldest_h": max(old) if old else 0}
    # e'tibor kerak — koordinator 2+ ish kunidan beri «E'tibor berdim» demagan bolalar
    att = await attention_list([g["chat_id"] for g in groups], acked=False)
    out["attn"] = sum(1 for v in att.values() for x in v if x["days"] >= ATTENTION_DAYS + 2)
    # juma–yakshanba: shu haftalik Word hisobot hali yuklab olinmagan
    ws = week_start(t)
    wr = await db.fetchrow("SELECT exported_at FROM weekly_reports WHERE week=?", ws.isoformat())
    out["wreport"] = 1 if t.weekday() >= 4 and not (wr and wr["exported_at"]) else 0
    # oylik kitob rejasi to'liq kiritilmagan sinflar (shu oy qolgan haftalari; 20-sanadan — keyingi oy ham)
    nw = 0
    for g in groups:
        nw += bool(await wb_need(g["chat_id"]))
    out["wbk"] = nw
    out["qnag"] = quarter_nag()
    out["wbk_months"] = [f"{MONTHS[int(ym[5:7])]}" for ym in wb_target_months(t)]
    out["late"] = 0          # belgilanmagan kun — «kechikkan yo'q» deb hisoblanadi, kutib turgan ish emas
    # Ma'lumot qatorlari (ishni koordinatorlar qiladi): har biri raqamda 1 ta; «Ko'rish» bosilsa — shu kun raqamdan chiqadi, ertaga qaytadi
    seen = await pend_seen()
    out["seen"] = [k for k in PEND_INFO if out.get(k) and seen.get(k) == t.isoformat()]
    out["total"] = out["tasks"] + out["oly"] + fb + pg + out["wreport"] + sum(1 for k in PEND_INFO if out.get(k) and k not in out["seen"])
    if counts_only:
        return out
    people = {x["id"]: x for x in await coord_people()}
    titles = {g["chat_id"]: g["title"] for g in groups}
    names = {c["id"]: c["name"] for c in await db.fetch("SELECT id, name FROM children")}
    out["task_items"] = [{"task_id": r["id"], "title": r["title"], "user": r["user_id"], "name": (people.get(r["user_id"]) or {}).get("name") or "Koordinator",
                          "done_at": r["done_at"], "report": r["report"] or "", "hours": _hours_since(r["done_at"])} for r in tasks]
    out["oly_items"] = [{"id": r["id"], "title": r["title"], "group": titles.get(r["group_id"], "Sinf"), "day": r["day"], "level": OLY_LEVELS.get(r["level"], ""),
                         "result": OLY_RESULTS.get(r["result"], ""), "kids": [names.get(i, "O‘quvchi") for i in json.loads(r["child_ids"] or "[]")],
                         "note": r["note"] or "", "hours": _hours_since(r["created_at"])} for r in oly]
    out["cfg"] = await pending_cfg()
    return out


PEND_INFO = ("wbk", "attn", "qnag")


async def pend_seen() -> dict:
    r = await db.fetchrow("SELECT value FROM settings WHERE key='pend_seen'")
    try:
        return json.loads(r["value"]) if r else {}
    except ValueError:
        return {}


async def api_pending(request: web.Request):
    """GET — bosh koordinatorni kutib turgan ishlar ro'yxati; POST {on, time} — kunlik eslatma sozlamasi."""
    uid = request["user"].id
    if not (is_director(uid) or is_viewer(uid)):
        raise ApiError("Bu bo‘lim bosh koordinator uchun.", 403)
    if request.method == "POST":
        _require_director(request)
        body = await request.json()
        if body.get("seen") in PEND_INFO:                 # «Ko'rish» — shu kun raqamdan chiqadi
            sv = await pend_seen()
            sv[body["seen"]] = now_local().date().isoformat()
            await db.execute("INSERT INTO settings(key, value) VALUES('pend_seen', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", json.dumps(sv))
            return web.json_response(await director_pending(counts_only=True))
        cfg = await pending_cfg()
        if "on" in body:
            cfg["on"] = bool(body["on"])
        if "time" in body:
            tm = str(body.get("time") or "")
            if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", tm):
                raise ApiError("Soatni tanlang.")
            cfg["time"] = tm
        await db.execute("INSERT INTO settings(key, value) VALUES('pending_remind', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", json.dumps(cfg))
        return web.json_response({"ok": True, "cfg": cfg})
    return web.json_response(await director_pending())


async def coord_pending(uid: int, gids: list) -> dict:
    """Koordinatorni kutib turgan ishlar (o'z sinflari bo'yicha): davomat, haftalik baholar, murojaatlar, topshiriqlar, qo'shilish so'rovlari, e'tibor kerak."""
    t = now_local().date()
    titles = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    gids = [g for g in gids if g in titles]
    out = {"groups": [], "tasks": 0, "tasks_overdue": 0, "fb": await feedback_unanswered("coord", gids) if gids else 0}
    now_s = now_local().strftime("%Y-%m-%d %H:%M")
    for r in await db.fetch("SELECT t.due_at FROM coord_task_users u JOIN coord_tasks t ON t.id = u.task_id WHERE u.user_id=? AND u.status='open'", uid):
        out["tasks"] += 1
        out["tasks_overdue"] += (r["due_at"] or "") < now_s
    pws = week_start(t) - timedelta(days=7)
    for gid in sorted(gids, key=lambda g: title_key(titles[g])):
        kids = [c["id"] for c in await db.group_children(gid)]
        x = {"id": gid, "title": titles[gid]}
        if kids and not att_off(t) and not await db.fetchrow("SELECT 1 AS x FROM attendance WHERE group_id=? AND day=? LIMIT 1", gid, t.isoformat()):
            x["att"] = True
        items = weekly_items(gkind(gid))
        if kids and items:
            gr = {r["child_id"]: r for r in await db.fetch("SELECT child_id, insho, xulq FROM weekly_grades WHERE week=?", pws.isoformat())}
            miss = sum(1 for k in kids if any((gr.get(k) or {}).get(it) is None for it in items))
            if miss:
                x["grades"] = miss
                x["grades_week"] = pws.isoformat()
        rq = (await db.fetchrow("SELECT COUNT(*) AS n FROM link_requests WHERE group_id=? AND status='pending'", gid))["n"]
        if rq:
            x["requests"] = rq
        att = (await attention_list([gid], acked=False)).get(gid, [])
        if att:
            x["attn"] = len(att)
        wn = await wb_need(gid)
        if wn:
            x["wbk"] = wn
        if len(x) > 2:
            out["groups"].append(x)
    out["total"] = out["tasks"] + (1 if out["fb"] else 0) + sum(sum(1 for k in ("att", "grades", "requests", "attn", "wbk") if k in g) for g in out["groups"])
    return out


async def api_pending_coord(request: web.Request):
    uid = request["user"].id
    gids = [r["group_id"] for r in await db.fetch("SELECT group_id FROM coordinators WHERE user_id=?", uid)]
    if not gids:
        raise ApiError("Bu bo‘lim koordinatorlar uchun.", 403)
    return web.json_response(await coord_pending(uid, gids))


# ---------------------------- Ikki botdan bitta ertalabki xulosa ----------------------------
# Ikkala botda ham bor odamga oila botining ertalabki xabari ichida «🏫 Maktab» qismi qo'shiladi; maktab botining alohida ertalabki
# «E'tibor kerak» xabari unga yuborilmaydi. DIGEST_ON — xabar matni tasdiqlangach True qilinadi.
DIGEST_ON = True


async def school_morning_lines(uid, d) -> list:
    if not DIGEST_ON or not fam_mod(uid):
        return []
    rows = []
    if is_director(uid):
        p = await director_pending(counts_only=True)
        t = pending_text(p)
        if t:
            rows += t.split("\n\n", 1)[1].split("\n")
    gids = [r["group_id"] for r in await db.fetch("SELECT group_id FROM coordinators WHERE user_id=?", uid)]
    if gids:
        c = await coord_pending(uid, gids)
        if c["tasks"]:
            rows.append(f"📌 {c['tasks']} ta topshiriq bajarilmagan" + (f" ({c['tasks_overdue']} tasining muddati o‘tgan)" if c["tasks_overdue"] else ""))
        if c["fb"]:
            rows.append(f"💬 {c['fb']} ta ota-ona murojaatiga javob berilmagan")
        for g in c["groups"]:
            bits = [x for x in (("davomat kiritilmagan" if g.get("att") else ""), (f"{g['grades']} o‘quvchiga haftalik baho qo‘yilmagan" if g.get("grades") else ""),
                                (f"{g['requests']} ta qo‘shilish so‘rovi" if g.get("requests") else ""), (f"«E’tibor kerak»: {g['attn']} bola" if g.get("attn") else ""),
                                ("; ".join(f"{w['title']} kitoblari: {w['covered']}/{w['total']} hafta" for w in g["wbk"]) if g.get("wbk") else "")) if x]
            if bits:
                rows.append(f"🏫 {esc(g['title'])}: " + ", ".join(bits))
    return (["🏫 <b>Maktab</b>"] + rows) if rows else []


async def errlog_flush():
    """Yangi xatolarni bazaga qo'shadi (oxirgi 300 tasi, 14 kungacha saqlanadi)."""
    if not _err_new:
        return
    new = _err_new[:]
    del _err_new[:len(new)]
    r = await db.fetchrow("SELECT value FROM settings WHERE key='errlog'")
    try:
        old = json.loads(r["value"]) if r else []
    except ValueError:
        old = []
    lim = (now_local() - timedelta(days=14)).strftime("%Y-%m-%d")
    items = [x for x in old + new if x.get("at", "") >= lim][-300:]
    await db.execute("INSERT INTO settings(key, value) VALUES('errlog', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", json.dumps(items, ensure_ascii=False))


async def errlog_items() -> list:
    r = await db.fetchrow("SELECT value FROM settings WHERE key='errlog'")
    try:
        return (json.loads(r["value"]) if r else []) + _err_new
    except ValueError:
        return list(_err_new)


def _err_groups(items: list) -> list:
    """Bir xil xatolar birlashtiriladi: [{"msg", "exc", "where", "src", "n", "last"}], ko'pi oldinda."""
    g: dict = {}
    for x in items:
        k = (x.get("msg"), x.get("exc", "").split(":")[0], x.get("where"))
        y = g.setdefault(k, {**x, "n": 0, "last": x.get("at", "")})
        y["n"] += 1
        y["last"] = max(y["last"], x.get("at", ""))
    return sorted(g.values(), key=lambda y: (-y["n"], y["last"]))


async def api_errors(request: web.Request):
    uid = request["user"].id
    if not (is_director(uid) or is_viewer(uid)):
        raise ApiError("Bu bo‘lim bosh koordinator uchun.", 403)
    await errlog_flush()
    items = await errlog_items()
    days: dict = {}
    for x in items:
        days.setdefault(x["at"][:10], []).append(x)
    return web.json_response({"days": [{"day": d, "count": len(v), "groups": _err_groups(v)[:20]} for d, v in sorted(days.items(), reverse=True)][:7],
                              "report_on": ERR_REPORT_ON})


def errors_text(day: str, items: list) -> str:
    gr = _err_groups(items)
    lines = [f"🛠 <b>Kecha ({pretty_date(day)}) botda {len(items)} ta xatolik qayd etildi</b>", ""]
    for y in gr[:5]:
        lines.append(f"• {y['n']}× {esc(y['msg'])}" + (f" — {esc(y['exc'].split(':')[0])}" if y.get("exc") else "") + f" ({y['last'][11:16]})")
    if len(gr) > 5:
        lines.append(f"• … yana {len(gr) - 5} xil")
    lines += ["", "Batafsil: ilova → Maktab → Sozlamalar → 🛠 Xatolar jurnali."]
    return "\n".join(lines)


async def errors_tick(bot: Bot, n: datetime):
    await errlog_flush()
    if not ERR_REPORT_ON or not DIRECTOR_IDS or n.hour < 8:
        return
    day = n.date().isoformat()
    done = await db.jobs_done_set("errrep", day)
    todo = [u for u in DIRECTOR_IDS if u not in done]
    if not todo:
        return
    y = (n.date() - timedelta(days=1)).isoformat()
    items = [x for x in await errlog_items() if x.get("at", "")[:10] == y]
    for u in todo:
        await db.mark_job("errrep", u, day)
        if items:
            try:
                await bot.send_message(u, errors_text(y, items))
            except Exception as e:
                logging.info("Xatolar hisoboti %s ga yetmadi: %s", u, e)


def pending_text(p: dict) -> str:
    rows = []
    if p["tasks"]:
        rows.append(f"⏳ {p['tasks']} ta topshiriq tasdiq kutyapti" + (f" (eng eskisi {p['oldest_h'] // 24} kun)" if p["oldest_h"] >= 24 else ""))
    if p["oly"]:
        rows.append(f"🏅 {p['oly']} ta olimpiada tasdiqlanmagan")
    if p["fb"]:
        rows.append(f"💬 {p['fb']} ta murojaatga javob berilmagan")
    if p["groups"]:
        rows.append(f"🏫 {p['groups']} ta yangi sinf tasdiq kutyapti")
    if PEND_EXTRA_MSG:                                   # yangi qatorlar — matnlari tasdiqlangach yoqiladi
        if p.get("attn") and "attn" not in p.get("seen", []):
            rows.append(f"⚠️ {p['attn']} nafar «E’tibor kerak» bolaga koordinator 2 kundan beri e’tibor bermagan")
        if p.get("wreport"):
            rows.append("📝 Shu haftalik Word hisobot hali tayyorlanmagan")
        if p.get("wbk") and "wbk" not in p.get("seen", []):
            rows.append(f"📅 {p['wbk']} ta sinf oylik kitob rejasini to‘liq kiritmagan")
    if not rows:
        return ""
    return "📥 <b>Sizni kutmoqda</b>\n\n" + "\n".join(rows)


async def pending_tick(bot: Bot, n: datetime):
    """Har daqiqa: tanlangan soatda (kuniga bir marta) bosh koordinatorga — faqat kutib turgan narsa bo'lsa."""
    if not DIRECTOR_IDS:
        return
    cfg = await pending_cfg()
    if not cfg["on"] or n.strftime("%H:%M") < cfg["time"]:
        return
    day = n.date().isoformat()
    done = await db.jobs_done_set("pending", day)
    todo = [u for u in DIRECTOR_IDS if u not in done]
    if not todo:
        return
    p = await director_pending(counts_only=True)
    for u in todo:
        await db.mark_job("pending", u, day)
        txt = pending_text(p) if p["total"] else ""
        if txt:
            try:
                kb = InlineKeyboardMarkup(inline_keyboard=[[app_button()]]) if BASE_URL else None
                await bot.send_message(u, txt, reply_markup=kb)
            except Exception as e:
                logging.info("«Sizni kutmoqda» %s ga yetmadi: %s", u, e)


async def api_olympiads(request: web.Request):
    """Olimpiadalarda qatnashish: koordinator o'z sinfi uchun kiritadi, bosh koordinator tasdiqlaydi (11-mezon)."""
    uid = request["user"].id
    own = {g["id"]: g["title"] for g in await teacher_groups(request.app["bot"], uid)}
    director = is_director(uid) and not _as_coord(request)
    if not own and not is_viewer(uid):
        raise ApiError("Olimpiadalarni koordinator kiritadi.", 403)
    titles = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    if request.method == "POST":
        body = await request.json()
        now_s = now_local().strftime("%Y-%m-%d %H:%M")
        if body.get("id"):
            r = await db.fetchrow("SELECT * FROM olympiads WHERE id=?", _int(body["id"]))
            if not r:
                raise ApiError("Topilmadi.", 404)
            if body.get("decide"):
                if not is_director(uid):
                    raise ApiError("Olimpiadani bosh koordinator tasdiqlaydi.", 403)
                act = body["decide"]
                if act not in ("approve", "reject", "reopen"):
                    raise ApiError("Noma’lum amal.")
                note = str(body.get("note") or "").strip()[:300]
                if act == "reject" and len(note) < 3:
                    raise ApiError("Rad etish sababini yozing.")
                st = {"approve": "approved", "reject": "rejected", "reopen": "pending"}[act]
                await db.execute("UPDATE olympiads SET status=?, decided_by=?, decided_at=?, review=? WHERE id=?", st, uid, now_s, note or None, r["id"])
                await audit(request, f"oly_{act}", "rating", r["id"], r["title"], r["group_id"])
                return web.json_response({"ok": True})
            if body.get("delete"):
                if not (is_director(uid) or (r["group_id"] in own and r["status"] != "approved")):
                    raise ApiError("Tasdiqlangan yozuvni faqat bosh koordinator o‘chiradi.", 403)
                await db.execute("DELETE FROM olympiads WHERE id=?", r["id"])
                await audit(request, "oly_delete", "rating", r["id"], r["title"], r["group_id"], {"before": dict(r)})
                return web.json_response({"ok": True})
            raise ApiError("Noma’lum amal.")
        gid = _int(body.get("group_id"), "sinf")
        if gid not in own:
            raise ApiError("Bu sinf sizga biriktirilmagan.", 403)
        title = " ".join(str(body.get("title") or "").split())[:150]
        if len(title) < 3:
            raise ApiError("Olimpiada nomini yozing (fan, bosqich).")
        day = str(body.get("day") or "")
        try:
            d = datetime.strptime(day, "%Y-%m-%d").date()
        except ValueError:
            raise ApiError("Sanani tanlang.")
        if d > now_local().date() + timedelta(days=1):
            raise ApiError("Olimpiada bo‘lib o‘tgach kiriting.")
        lvl = body.get("level") if body.get("level") in OLY_LEVELS else "school"
        rs = body.get("result") if body.get("result") in OLY_RESULTS else "took"
        kids = {c["id"]: c["name"] for c in await db.group_children(gid)}
        ids = sorted({_int(x, "o‘quvchi") for x in (body.get("child_ids") or [])})
        if not ids:
            raise ApiError("Qatnashgan o‘quvchilarni tanlang.")
        if any(i not in kids for i in ids):
            raise ApiError("O‘quvchi bu sinfda emas.", 403)
        oid = (await db.insert_returning("INSERT INTO olympiads(group_id, title, day, level, result, child_ids, note, status, created_by, created_at) "
                                         "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id", gid, title, day, lvl, rs, json.dumps(ids),
                                         str(body.get("note") or "").strip()[:300], "approved" if is_director(uid) and not _as_coord(request) else "pending", uid, now_s))["id"]
        await audit(request, "oly_add", "rating", oid, f"{title} — {len(ids)} o‘quvchi", gid)
        return web.json_response({"ok": True, "id": oid})
    q = "SELECT * FROM olympiads"
    rows = await db.fetch(q + " ORDER BY (status='pending') DESC, day DESC, id DESC LIMIT 300")
    names = {c["id"]: c["name"] for c in await db.fetch("SELECT id, name FROM children")}
    vis = (lambda r: True) if (director or is_viewer(uid)) else (lambda r: r["group_id"] in own)
    gq = request.query.get("group_id")
    items = []
    for r in rows:
        if not vis(r) or (gq and str(r["group_id"]) != gq):
            continue
        ids = json.loads(r["child_ids"] or "[]")
        items.append({"id": r["id"], "group_id": r["group_id"], "title_g": titles.get(r["group_id"], "Sinf"), "title": r["title"], "day": r["day"],
                      "level": r["level"], "level_title": OLY_LEVELS.get(r["level"], ""), "result": r["result"], "result_title": OLY_RESULTS.get(r["result"], ""),
                      "kids": [names.get(i, "O‘quvchi") for i in ids], "count": len(ids), "note": r["note"] or "", "status": r["status"], "review": r["review"] or "",
                      "can_delete": is_director(uid) or (r["group_id"] in own and r["status"] != "approved")})
    groups = [{"id": g, "title": t, "kids": [{"id": c["id"], "name": c["name"]} for c in await db.group_children(g)]} for g, t in sorted(own.items(), key=lambda x: title_key(x[1]))] \
        if not director else []
    return web.json_response({"items": items, "groups": groups, "levels": OLY_LEVELS, "results": OLY_RESULTS, "director": director,
                              "pending": sum(1 for x in items if x["status"] == "pending")})


async def api_rate_cfg(request: web.Request):
    """Reyting ball tizimi: GET — hamma xodimlar ko'radi; POST — faqat bosh koordinator ({points, rules} yoki {reset: true})."""
    uid = request["user"].id
    if request.method == "POST":
        _require_director(request)
        body = await request.json()
        if body.get("reset"):
            await db.execute("DELETE FROM settings WHERE key='rate_cfg'")
        else:
            cur = await rate_cfg(fresh=True)
            pts = {k: v for k, v in cur["points"].items() if k != "c_place"}
            for k, v in (body.get("points") or {}).items():
                if k in pts:
                    try:
                        pts[k] = max(0, min(50, round(float(v), 1)))
                    except (TypeError, ValueError):
                        raise ApiError("Ballarni raqam bilan yozing.")
            rules = dict(cur["rules"])
            rb = body.get("rules") or {}
            if "att_deadline" in rb:
                if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(rb["att_deadline"])):
                    raise ApiError("Davomat muddatini ss:dd shaklida yozing (masalan 09:30).")
                rules["att_deadline"] = rb["att_deadline"]
            for k, lo, hi, nm in (("grade_days", 0, 14, "Baholash muddati"), ("read_norm", 1, 200, "Kitob me’yori"),
                                  ("t_decay_h", 1, 720, "Topshiriq kechikishi"), ("g_decay_d", 1, 60, "Baho kechikishi"), ("att_decay_m", 5, 600, "Davomat kechikishi")):
                if k in rb:
                    try:
                        v = int(rb[k])
                    except (TypeError, ValueError):
                        raise ApiError(f"{nm}ni raqam bilan yozing.")
                    if not lo <= v <= hi:
                        raise ApiError(f"{nm} {lo}–{hi} oralig‘ida bo‘lsin.")
                    rules[k] = v
            if "c_pts" in rb:
                try:
                    cp = [max(0, min(50, round(float(x), 1))) for x in rb["c_pts"]][:4]
                except (TypeError, ValueError):
                    raise ApiError("Musobaqa ballarini raqam bilan yozing.")
                if len(cp) != 4:
                    raise ApiError("Musobaqa ballari: 1-, 2-, 3-o‘rin va qatnashgan.")
                rules["c_pts"] = cp
            await db.execute("INSERT INTO settings(key, value) VALUES('rate_cfg', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                             json.dumps({"points": pts, "rules": rules}))
        await rate_cfg(fresh=True)
        _rating_cache.clear()
        await audit(request, "rate_cfg", "rating", None, "Koordinatorlar reytingi ball tizimi o‘zgardi", None)
    elif not (is_director(uid) or is_viewer(uid)):
        await _require_staff(request)
    c = await rate_cfg()
    return web.json_response({"crit": [{"key": k, "title": t, "points": c["points"][k], "default": p_, "src": s_} for k, t, p_, s_ in RATE_CRIT],
                              "rules": c["rules"], "default_rules": RATE_RULES, "total": round(sum(c["points"].values()), 1),
                              "can_edit": is_director(uid)})


async def api_late(request: web.Request):
    """Kechikishlar cheklisti: bosh koordinator har kuni sinflar bo'yicha «kechikkan o'quvchi bor/yo'q» belgilaydi."""
    uid = request["user"].id
    if not (is_director(uid) or is_viewer(uid)):
        raise ApiError("Kechikishlar cheklistini bosh koordinator yuritadi.", 403)
    if request.method == "POST":
        _require_director(request)
        body = await request.json()
        day = str(body.get("day") or "")
        try:
            d = datetime.strptime(day, "%Y-%m-%d").date()
        except ValueError:
            raise ApiError("Sanani tanlang.")
        if d > now_local().date():
            raise ApiError("Kelajak kun uchun belgilab bo‘lmaydi.")
        gid = _int(body.get("group_id"), "sinf")
        if not await db.get_group(gid):
            raise ApiError("Sinf topilmadi.", 404)
        v = body.get("late")
        if v is None:
            await db.execute("DELETE FROM late_marks WHERE group_id=? AND day=?", gid, day)
        else:
            await db.execute("INSERT INTO late_marks(group_id, day, late, note, marked_by, at) VALUES(?, ?, ?, ?, ?, ?) "
                             "ON CONFLICT(group_id, day) DO UPDATE SET late=excluded.late, note=excluded.note, marked_by=excluded.marked_by, at=excluded.at",
                             gid, day, 1 if v else 0, str(body.get("note") or "").strip()[:200] or None, uid, now_local().strftime("%Y-%m-%d %H:%M"))
        _rating_cache.clear()
        return web.json_response({"ok": True})
    day = request.query.get("day") or now_local().date().isoformat()
    try:
        d = datetime.strptime(day, "%Y-%m-%d").date()
    except ValueError:
        raise ApiError("Sanani tanlang.")
    marks = {r["group_id"]: r for r in await db.fetch("SELECT * FROM late_marks WHERE day=?", day)}
    coords = {r["group_id"]: r["name"] for r in await db.fetch("SELECT group_id, name FROM coordinators")}
    ws = week_start(d)
    wk = await db.fetch("SELECT group_id, day FROM late_marks WHERE late=1 AND day BETWEEN ? AND ?", ws.isoformat(), (ws + timedelta(days=6)).isoformat())
    items = [{"group_id": g["chat_id"], "title": g["title"], "coordinator": coords.get(g["chat_id"]) or "",
              "late": (bool(marks[g["chat_id"]]["late"]) if g["chat_id"] in marks else None), "note": marks[g["chat_id"]]["note"] if g["chat_id"] in marks else None,
              "week_late": sum(1 for r in wk if r["group_id"] == g["chat_id"])}
             for g in sorted(await db.all_groups(), key=lambda g: title_key(g["title"]))]
    return web.json_response({"day": day, "off": att_off(d) or None, "items": items, "can_edit": is_director(uid)})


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
                      *[s_.get(k) for k in WEEKLY_ITEMS]])
    table(ws, 1, ["O‘quvchi", "Sinf", "Bugun (bet)", "Shu hafta (bet)", f"{month_name} (bet)", "O‘quv yili (bet)",
                  "Tugatilgan kitoblar (yil)", f"{month_name}: natija, %", f"{month_name}: to‘liq kunlar",
                  f"{month_name}: yuborilgan kunlar", *[f"{t.split('-')[0]} (o‘rt.)" for t in WEEKLY_ITEMS.values()]], rows_,
          widths=[28, 14, 11, 13, 13, 14, 14, 14, 14, 14] + [11] * len(WEEKLY_ITEMS))

    # 6) Davomat (shu oy va o'quv yili) — faqat butun maktab hisobotida
    if len(gids) == len(await db.all_groups()):
        ws = wb.create_sheet("Davomat")
        r_ = 1
        for per in ("month", "year"):
            st = await attendance_stats(per)
            k_ = st["kpi"]
            ws.cell(row=r_, column=1, value=st["label"]).font = Font(bold=True, size=13)
            ws.cell(row=r_ + 1, column=1, value=f"Davomat: {k_['rate'] if k_['rate'] is not None else '—'}% · sababli {k_['excused']} · "
                                                f"sababsiz {k_['unexcused']} · kunlar belgilangan {k_['coverage'] if k_['coverage'] is not None else '—'}% · "
                                                f"{st['deadline']} gacha {k_['ontime'] if k_['ontime'] is not None else '—'}%")
            rows_ = [[x["title"], x["coordinator"] or "—", x["children"], x["rate"], x["excused"], x["unexcused"],
                      f"{x['days_marked']}/{x['days_due']}", x["ontime"]] for x in st["classes"]]
            table(ws, r_ + 3, ["Sinf", "Koordinator", "O‘quvchilar", "Davomat, %", "Sababli", "Sababsiz",
                               "Belgilangan kunlar", f"{st['deadline']} gacha, %"], rows_, widths=[18, 22, 12, 12, 10, 10, 14, 14])
            r_ += len(rows_) + 6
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
        title = SCHOOL_NAME or "Maktab"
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


# ---------------------------- Hisobot Excel (koordinatorlar, davomat, kitobxonlik, murojaatlar) ----------------------------
REPORT_PARTS = {"school": "Maktab reytinglari", "coord": "Koordinatorlar", "att": "Davomat", "reading": "Kitobxonlik", "fb": "Murojaatlar"}
PERIOD_TITLES = {"day": "Bugun", "week": "Shu hafta", "month": "Shu oy", "year": "O‘quv yili", "q": "Chorak", "q1": "1-chorak", "q2": "2-chorak", "q3": "3-chorak", "q4": "4-chorak"}


async def build_report_excel(parts: list, period: str) -> bytes:
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    wb.remove(wb.active)
    F = "Arial"
    head_f, head_fill = Font(name=F, bold=True, color="FFFFFF"), PatternFill("solid", fgColor="C25F00")
    title_f, note_f, body_f, bold_f = Font(name=F, bold=True, size=14), Font(name=F, italic=True, color="666666", size=9), Font(name=F), Font(name=F, bold=True)
    zebra = PatternFill("solid", fgColor="FFF6EC")
    good, mid, bad = PatternFill("solid", fgColor="E8F5E9"), PatternFill("solid", fgColor="FFF1DC"), PatternFill("solid", fgColor="FDECEA")
    thin = Side(style="thin", color="E3D5C5")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    stamp = now_local().strftime("%d.%m.%Y %H:%M")

    def sheet(name: str, title: str, sub: str, headers: list, rows: list, widths: list, pct_cols=(), rate_col=None, wrap_cols=()):
        ws = wb.create_sheet(name[:31])
        ws["A1"] = title; ws["A1"].font = title_f
        ws["A2"] = f"{sub} · {SCHOOL_NAME or 'Maktab'} · tayyorlandi: {stamp}"; ws["A2"].font = note_f
        for j, h in enumerate(headers, 1):
            c = ws.cell(row=4, column=j, value=h)
            c.font, c.fill, c.border = head_f, head_fill, box
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.row_dimensions[4].height = 32
        for i, row in enumerate(rows):
            for j, v in enumerate(row, 1):
                c = ws.cell(row=5 + i, column=j, value=v)
                c.font, c.border = body_f, box
                if i % 2:
                    c.fill = zebra
                if j - 1 in pct_cols and isinstance(v, (int, float)):
                    c.value = v / 100
                    c.number_format = "0%"
                c.alignment = Alignment(vertical="top", wrap_text=(j - 1) in wrap_cols,
                                        horizontal="left" if isinstance(v, str) else "center")
            if rate_col is not None and isinstance(row[rate_col], (int, float)):
                v = row[rate_col]
                ws.cell(row=5 + i, column=rate_col + 1).fill = good if v >= 90 else (mid if v >= 75 else bad)
        for j, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(j)].width = w
        ws.freeze_panes = "B5"
        if rows:
            ws.auto_filter.ref = f"A4:{get_column_letter(len(headers))}{4 + len(rows)}"
        return ws

    summary = []
    if "school" in parts:
        sp = period if (quarter_key(period) is not None or is_range(period)) else {"day": "day", "week": "week", "month": "month"}.get(period, "all")
        d = await school_stats(sp, _full=True)
        P = d["pro"]
        summary.append(("Maktab reytinglari", f"{d['label']}: o‘rtacha {d['totals']['avg']}%, mediana {P['median'] if P['median'] is not None else '—'}%, "
                        f"faol {P['active_pct']}% · a’lochilar (90%+) {P['excellent']} · 50% dan past {P['low']}"
                        + (f" · {P['prev_label']}ga nisbatan {P['delta']:+d}%" if P["delta"] is not None else "")))
        sheet("Sinflar reytingi", "Sinflar reytingi", d["label"] + " · sinf foizi — o‘quvchilar foizining o‘rtachasi",
              ["O‘rin", "Sinf", "Koordinator", "O‘quvchi", "Topshirgan", "Faollik", "O‘rtacha", "Mediana", "Eng past", "Eng yuqori",
               "A’lochi (90%+)", "50% dan past", "To‘liq kunlar", "O‘zgarish", "Kuchli vazifa", "Zaif vazifa", "Eng yaxshi o‘quvchi", "Bet"],
              [[c["place"], c["title"], c["coordinator"] or "—", c["pupils"], c["active"], c["active_pct"], c["avg"], c["median"], c["min"], c["max"],
                c["excellent"], c["low"], c["full_pct"], c["delta"], c["strong"] or "—", c["weak"] or "—",
                f"{c['best']['name']} ({c['best']['pct']}%)" if c["best"] else "—", c["pages"]] for c in d["classes"]],
              [7, 18, 22, 10, 11, 10, 10, 10, 9, 10, 11, 11, 11, 10, 22, 22, 28, 8], pct_cols=(5, 6, 7, 8, 9, 12), rate_col=6, wrap_cols=(14, 15, 16))
        sheet("O‘quvchilar reytingi", "O‘quvchilar reytingi", d["label"] + " · faqat shu davrda topshirganlar",
              ["O‘rin", "O‘quvchi", "Sinf", "Foiz", "Topshirgan kun", "To‘liq kun", "Bet", "O‘zgarish"],
              [[p["place"], p["name"], p["cls"], p["pct"], p["submitted"], p["full"], p["pages"], p["delta"]] for p in d["top"]],
              [7, 28, 18, 9, 12, 10, 8, 10], pct_cols=(3,), rate_col=3)
        sheet("Vazifalar", "Vazifalar bo‘yicha", d["label"],
              ["№", "Vazifa", "Maktab bo‘yicha", "Bajarganlar", "Eng yaxshi sinf(lar)", "Eng past sinf", "Yetakchilar"],
              [[t["i"] + 1, t["title"], t["rate"], t["did"],
                (", ".join(t["best_class"]["titles"]) + f" — {t['best_class']['pct']}%") if t["best_class"] else "—",
                (f"{t['classes'][-1]['title']} — {t['classes'][-1]['pct']}%") if len(t["classes"]) > 1 else "—",
                ", ".join(f"{x['name']} ({x['cls']}, {x['value']})" for x in t["leaders"]) or "—"] for t in d["tasks"]],
              [5, 30, 12, 11, 30, 22, 60], pct_cols=(2,), rate_col=2, wrap_cols=(4, 6))
    if "coord" in parts:
        r = await coord_rating_pro(period if period in ("week", "month") or is_range(period) or quarter_key(period) is not None else "month")
        P_ = r["pro"]
        summary.append(("Koordinatorlar reytingi", f"{r['label']}: o‘rtacha ball {P_['avg']['score'] if P_['avg']['score'] is not None else '—'}, "
                        f"mediana {P_['median'] if P_['median'] is not None else '—'}, eng yuqori {P_['max'] if P_['max'] is not None else '—'}, "
                        f"eng past {P_['min'] if P_['min'] is not None else '—'}"
                        + (f" · {P_['prev_label']}ga nisbatan {P_['delta']:+d}" if P_["delta"] is not None else "")))
        CR = r["crit"]
        sheet("Koordinatorlar", "Koordinatorlar reytingi", r["label"] + " · 16 mezon, ball 100 ga keltirilgan (qo‘llanmagan mezon hisobga kirmaydi)",
              ["O‘rin", "Koordinator", "Sinflari", "O‘quvchi", "Umumiy ball", "To‘plagan / mumkin"] + [f"{c['title']} ({c['points']:g})" for c in CR]
              + [f"Ball ({r['pro']['prev_label']})", "Ball o‘zgarishi", "O‘rin o‘zgarishi", "Kuchli tomon", "O‘sish nuqtasi"],
              [[x["rank"], x["coordinator"]["name"], ", ".join(c["title"] for c in x["classes"]), x["children"], x["score"], f"{x['earned']:g} / {x['possible']:g}"]
               + [(x["crit"][c["key"]]["pts"] if x["crit"][c["key"]]["pts"] is not None else "—") for c in CR]
               + [x["prev_score"], x["delta"], x["rank_change"], x["strong"]["title"] if x["strong"] else "—", x["weak"]["title"] if x["weak"] else "—"] for x in r["items"]],
              [7, 24, 30, 9, 9, 12] + [13] * len(CR) + [12, 10, 10, 22, 22], rate_col=4, wrap_cols=(2,))
        sheet("Koord. sinflar", "Sinflar kesimida (mezon bajarilishi, %)", r["label"],
              ["Sinf", "Koordinator", "O‘quvchi", "Ball", "Sinf natijasi", "Maktabdagi o‘rni"] + [c["title"] for c in CR if c["src"] == "class"],
              [[g["title"], (g["coordinator"] or {}).get("name") or "—", g["children"], g.get("score"), g["students"], g["class_place"]]
               + [(round(g["crit"][c["key"]] * 100) if g["crit"].get(c["key"]) is not None else "—") for c in CR if c["src"] == "class"] for g in r["groups"]],
              [26, 24, 10, 8, 11, 11] + [12] * len([c for c in CR if c["src"] == "class"]), pct_cols=(4,), rate_col=3)
    if "att" in parts:
        a = await attendance_stats(period)
        k = a["kpi"]
        summary.append(("Davomat", f"{a['label']}: {k['rate'] if k['rate'] is not None else '—'}% · sababsiz {k['unexcused']} · "
                                   f"{a['deadline']} gacha belgilangan {k['ontime'] if k['ontime'] is not None else '—'}%"))
        sheet("Davomat — sinflar", "Davomat: sinflar", a["label"] + f" · belgilash muddati {a['deadline']}",
              ["Sinf", "Koordinator", "O‘quvchi", "Davomat", "Sababli", "Sababsiz", "Belgilangan kun", "Kerak kun", "Belgilangan", "Vaqtida"],
              [[x["title"], x["coordinator"] or "—", x["children"], x["rate"], x["excused"], x["unexcused"], x["days_marked"],
                x["days_due"], x["coverage"], x["ontime"]] for x in a["classes"]],
              [26, 24, 10, 10, 9, 10, 12, 10, 12, 10], pct_cols=(3, 8, 9), rate_col=3)
        sheet("Davomat — kunlar", "Davomat: kunlar", a["label"],
              ["Sana", "Hafta kuni", "Davomat", "Sababli", "Sababsiz", "Belgilangan (bola)"],
              [[x["day"], x["wd"], x["rate"], x["excused"], x["unexcused"], x["marked"]] for x in a["days"]],
              [13, 11, 10, 10, 10, 16], pct_cols=(2,), rate_col=2)
        sheet("Ko‘p qoldirganlar", "Ko‘p dars qoldirgan o‘quvchilar", a["label"],
              ["O‘quvchi", "Sinf", "Sababsiz", "Sababli", "Jami"],
              [[x["name"], x["group"], x["unexcused"], x["excused"], x["total"]] for x in a["top"]], [28, 24, 10, 10, 8])
        sheet("Davomat intizomi", "Koordinatorlar: davomatni belgilash intizomi", a["label"] + f" · muddat {a['deadline']}",
              ["Koordinator", "Sinflari", "Belgilangan", "Vaqtida", "Belgilanmagan kun"],
              [[x["name"], ", ".join(x["classes"]), x["coverage"], x["ontime"], x["missed"]] for x in a["discipline"]],
              [24, 34, 12, 10, 14], pct_cols=(2, 3), rate_col=3, wrap_cols=(1,))
    if "reading" in parts:
        rd = await reading_stats(period)
        k = rd["kpi"]
        summary.append(("Kitobxonlik", f"{rd['label']}: {k['pages']} bet · o‘quvchi boshiga {k['per_child']} · "
                                       f"kitobxonlar {k['readers_pct'] if k['readers_pct'] is not None else '—'}% · tugatilgan {k['finished']} kitob"))
        sheet("Kitobxonlik — sinflar", "Kitobxonlik: sinflar", rd["label"],
              ["O‘rin", "Sinf", "Koordinator", "O‘quvchi", "Jami bet", "O‘quvchi boshiga", "Kitobxonlar", "Kitobxonlar ulushi", "Tugatilgan kitob"],
              [[x["place"], x["title"], x["coordinator"] or "—", x["children"], x["pages"], x["per_child"], x["readers"],
                x["readers_pct"], x["finished"]] for x in rd["classes"]],
              [7, 26, 24, 10, 10, 13, 12, 13, 12], pct_cols=(7,), rate_col=7)
        sheet("Kitobxonlar", "Eng faol kitobxonlar", rd["label"], ["O‘quvchi", "Sinf", "Bet", "O‘qigan kun", "Tugatgan kitob"],
              [[x["name"], x["group"], x["pages"], x["days"], x["finished"]] for x in rd["top"]], [28, 24, 9, 12, 13])
        sheet("Kitoblar", "Eng ko‘p o‘qilayotgan kitoblar", rd["label"], ["Kitob", "Muallif", "O‘quvchilar", "Tugatgan"],
              [[x["title"], x["author"], x["readers"], x["finished"]] for x in rd["popular"]], [34, 26, 12, 10])
        sheet("Kitobxonlik — kunlar", "Kunlar bo‘yicha o‘qilgan betlar", rd["label"], ["Sana", "Hafta kuni", "Bet", "Dam olish"],
              [[x["day"], x["wd"], x["pages"], "ha" if x["holiday"] else ""] for x in rd["days"]], [13, 11, 9, 11])
    if "fb" in parts:
        f_ = await feedback_report(period)
        k = f_["kpi"]
        summary.append(("Murojaatlar", f"{f_['label']}: jami {k['total']} · hal qilingan {k['resolved']} "
                                       f"({k['resolved_pct'] if k['resolved_pct'] is not None else '—'}%) · jarayonda {k['progress']} · "
                                       f"hal qilinmagan {k['unresolved']} · javobsiz {k['open']}"))
        sheet("Murojaatlar", "Murojaatlar: to‘liq ro‘yxat", f_["label"],
              ["Sana", "Sinf", "Kimdan", "Kimga", "Turi", "Mavzu (muammo)", "Murojaat matni", "Holati", "Qanday hal qilindi (javob)",
               "Javob bergan", "Javob vaqti", "Kechikkan"],
              [[x["created_at"], x["group_title"] or "—", f'{x["user_name"]} ({"koordinator" if x["from_role"] == "coord" else "ota-ona"})',
                "Ma’muriyat" if x["to_role"] == "admin" else "Koordinator", x["kind_title"], x["category_title"], x["text"],
                x["status_title"], x["answer"] or "", x["answered_by"] or "", x["answered_at"] or "", "ha" if x["late"] else ""]
               for x in f_["items"]],
              [16, 20, 26, 13, 12, 20, 48, 15, 48, 18, 16, 10], wrap_cols=(6, 8))
        sheet("Murojaat — koordinatorlar", "Koordinatorlar kesimida", f_["label"] + " · faqat ota-onalardan",
              ["Koordinator", "Sinflari", "Jami", "Taklif", "Shikoyat", "Savol", "Hal qilindi", "Jarayonda", "Hal qilinmadi",
               "Javobsiz", "Kechikkan", "Hal qilingan ulushi"],
              [[x["name"], ", ".join(x["classes"]), x["total"], x["taklif"], x["shikoyat"], x["savol"], x["resolved"], x["progress"],
                x["unresolved"], x["open"], x["late"], x["resolved_pct"]] for x in f_["coordinators"]],
              [24, 30, 8, 8, 9, 8, 11, 11, 12, 10, 10, 13], pct_cols=(11,), rate_col=11, wrap_cols=(1,))
        sheet("Murojaat — mavzular", "Qanday muammolar bilan kelishmoqda", f_["label"], ["Mavzu", "Jami", "Hal qilingan"],
              [[x["title"], x["total"], x["resolved"]] for x in f_["categories"]], [28, 9, 13])
    ws = wb.create_sheet("Xulosa", 0)
    ws["A1"] = f"{SCHOOL_NAME or 'Maktab'} — hisobot"; ws["A1"].font = Font(name=F, bold=True, size=16, color="C25F00")
    ws["A2"] = f"Davr: {period_title(period)} · tayyorlandi: {stamp}"; ws["A2"].font = note_f
    for i, (a_, b_) in enumerate(summary, 4):
        ws.cell(row=i, column=1, value=a_).font = bold_f
        ws.cell(row=i, column=2, value=b_).font = body_f
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 100
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


async def api_report_export(request: web.Request):
    """Bosh koordinator (va faqat ko'radiganlar): {parts: ["coord","att","reading","fb"] yoki ["all"], period} — Excel bot chatiga."""
    _require_director(request)
    from aiogram.types import BufferedInputFile
    body = await request.json()
    parts = [p_ for p_ in (body.get("parts") or ["all"]) if p_ in REPORT_PARTS or p_ == "all"]
    if not parts or "all" in parts:
        parts = list(REPORT_PARTS)
    period = body.get("period") if body.get("period") in PERIOD_TITLES or parse_range(body.get("period")) else "month"
    data = await build_report_excel(parts, period)
    name = "Toliq_hisobot" if len(parts) > 1 else re.sub(r"[^0-9A-Za-z]+", "_", REPORT_PARTS[parts[0]].replace("‘", ""))
    fname = f"{name}_{period.replace('..', '_')}_{now_local().strftime('%Y-%m-%d')}.xlsx"
    try:
        await request.app["bot"].send_document(
            request["user"].id, BufferedInputFile(data, filename=fname),
            caption=f"📊 {', '.join(REPORT_PARTS[p_] for p_ in parts)} — {period_title(period) if is_range(period) else PERIOD_TITLES[period].lower()} ({now_local().strftime('%d.%m.%Y')})")
    except Exception:
        logging.exception("Hisobot Excelini yuborib bo'lmadi")
        raise ApiError("Faylni yuborib bo‘lmadi. Botga shaxsiy chatda /start yozib, qayta urinib ko‘ring.", 502)
    return web.json_response({"ok": True})


@router.message(Command("excel"), F.chat.type == ChatType.PRIVATE)
async def cmd_excel(message: Message, bot: Bot):
    if not (is_director(message.from_user.id) or is_viewer(message.from_user.id)):
        await message.answer("Butun maktab hisoboti faqat bosh koordinator uchun. Sinf hisobotini ilovadagi «Sinf» bo‘limidan olasiz.")
        return
    await message.answer("⏳ Hisobot tayyorlanmoqda…")
    await send_excel(bot, message.from_user.id, [g["chat_id"] for g in await db.all_groups()], SCHOOL_NAME or "Maktab")


# ---------------------------- Zaxira nusxa ----------------------------
# Jadvallar ro'yxati sxemaning o'zidan olinadi — yangi jadval qo'shilsa, zaxiraga avtomatik tushadi
BACKUP_TABLES = list(dict.fromkeys(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", PG_SCHEMA)))
SERIAL_TABLES = list(dict.fromkeys(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+) \(\s*id SERIAL", PG_SCHEMA)))
# Excel nusxada varaq nomlari (o'qish uchun); qolganlari jadval nomi bilan chiqadi
BACKUP_SHEETS = {
    "groups": "Sinflar", "children": "O‘quvchilar", "parents": "Ota-onalar", "child_parents": "Bola–ota-ona",
    "reports": "Kunlik natijalar", "attendance": "Davomat", "books": "Kitoblar", "book_log": "Kitob betlari",
    "book_summary": "Kitob xulosalari", "book_quotes": "Iqtiboslar", "coordinators": "Koordinatorlar",
    "users": "Foydalanuvchilar", "user_profile": "Ismlar", "timetable": "Dars jadvali", "homework": "Uy vazifalari",
    "announcements": "E’lonlar", "essay_topics": "Insho mavzulari", "rec_books": "Tavsiya kitoblar",
    "rec_votes": "Tavsiya ovozlari", "rec_comments": "Tavsiya fikrlari", "contests": "Musobaqalar",
    "contest_help": "Musobaqa yordami", "quizzes": "Testlar", "quiz_questions": "Test savollari",
    "quiz_attempts": "Test natijalari", "feedback": "Murojaatlar", "polls": "So‘rovnomalar", "poll_votes": "So‘rovnoma ovozlari",
    "spot_checks": "Tekshiruvlar", "report_changes": "O‘zgartirishlar", "holidays": "Bayramlar", "staff_birthdays": "Tug‘ilgan kunlar", "key_dates": "Muhim sanalar", "book_alias": "Kitob nomlari (to‘g‘ri yozilishi)",
    "rec_ratings": "Tavsiya baholari", "coord_tasks": "Topshiriqlar", "coord_task_users": "Topshiriq bajarilishi", "meetings": "Majlislar", "meeting_users": "Majlis qatnashchilari", "todos": "Rejalarim", "todo_focus": "Fokus vaqti", "todo_notes": "Ish kundaligi", "todo_review": "Haftalik sharh", "week_books": "Haftalik kitoblar", "weekly_reports": "Haftalik hisobotlar (Word)", "late_marks": "Kechikishlar cheklisti", "attention_acks": "E’tibor berildi belgilari", "coord_chat": "Koordinatorlar guruhi muhokamasi", "class_incidents": "Urush holatlari", "class_bonus": "Sinflarga qo‘shimcha ball", "olympiads": "Olimpiadalar", "broadcasts": "Maktab e’lonlari", "bc_msgs": "E’lon yuborilganlar", "bc_reads": "E’lonni o‘qiganlar", "kb_books": "Sotiladigan kitoblar", "kb_sales": "Kitob olganlar", "kb_pay": "Kitob to‘lovlari", "ehson_in": "Ehson — tushum", "ehson_out": "Ehson — sarflangan", "audit": "Amallar tarixi", "weekly_grades": "Haftalik baholar",
}


async def _backup_data() -> dict:
    data = {"created": now_local().isoformat(timespec="seconds"), "tables": {}}
    for tname in BACKUP_TABLES:
        try:
            data["tables"][tname] = await db.fetch(f"SELECT * FROM {tname}")
        except Exception:
            logging.exception("Zaxira: %s jadvalini o'qib bo'lmadi", tname)
    return data


def build_backup_excel(data: dict) -> bytes:
    """Zaxiraning o'qiladigan nusxasi: «Mundarija» + har jadval alohida varaqda."""
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    toc = wb.active
    toc.title = "Mundarija"
    F = "Arial"
    head_f, head_fill = Font(name=F, bold=True, color="FFFFFF"), PatternFill("solid", fgColor="C25F00")
    toc["A1"] = f"Zaxira nusxa — {SCHOOL_NAME or 'Maktab'}"; toc["A1"].font = Font(name=F, bold=True, size=14)
    toc["A2"] = f"Tayyorlangan: {data['created'].replace('T', ' ')}. Tiklash uchun .json.gz fayl ishlatiladi; bu fayl — ko‘rish uchun."
    toc["A2"].font = Font(name=F, italic=True, color="666666", size=9)
    for c_, h in enumerate(("Varaq", "Jadval", "Qatorlar"), 1):
        cell = toc.cell(4, c_, h); cell.font, cell.fill = head_f, head_fill
    used, r_ = set(), 5
    for tname, rows in data["tables"].items():
        name = (BACKUP_SHEETS.get(tname) or tname)[:31]
        for bad in "[]:*?/\\":
            name = name.replace(bad, " ")
        while name in used:
            name = (name[:28] + "_2") if not name.endswith("_2") else name[:-2] + "_3"
        used.add(name)
        toc.cell(r_, 1, name).font = Font(name=F); toc.cell(r_, 2, tname).font = Font(name=F, color="666666")
        toc.cell(r_, 3, len(rows)).font = Font(name=F)
        r_ += 1
        ws = wb.create_sheet(name)
        cols = list(rows[0].keys()) if rows else []
        for c_, h in enumerate(cols, 1):
            cell = ws.cell(1, c_, h); cell.font, cell.fill = head_f, head_fill
            ws.column_dimensions[get_column_letter(c_)].width = 14
        for i, row in enumerate(rows, 2):
            for c_, h in enumerate(cols, 1):
                v = row[h]
                if v is not None and not isinstance(v, (int, float, str)):
                    v = str(v)
                if isinstance(v, str):
                    v = v[:32000]
                    if v[:1] in "=+-@":
                        v = "'" + v      # formula sifatida o'qilmasin
                ws.cell(i, c_, v)
        if cols:
            ws.freeze_panes = "A2"
    for col, w in (("A", 26), ("B", 20), ("C", 10)):
        toc.column_dimensions[col].width = w
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


async def build_backup(data: dict = None) -> bytes:
    import gzip
    data = data or await _backup_data()
    return gzip.compress(json.dumps(data, ensure_ascii=False, default=str).encode())


async def send_backup(bot: Bot, user_ids) -> int:
    from aiogram.types import BufferedInputFile
    data = await _backup_data()
    blob = await build_backup(data)
    try:
        xls = await asyncio.to_thread(build_backup_excel, data)
    except Exception:
        logging.exception("Zaxira Excelini tayyorlab bo'lmadi")
        xls = None
    stamp = now_local().strftime('%Y-%m-%d')
    sent = 0
    for uid in user_ids:
        try:
            await bot.send_document(uid, BufferedInputFile(blob, filename=f"zaxira_{stamp}.json.gz"),
                                    caption="💾 Bot ma’lumotlarining zaxira nusxasi. Bu faylni saqlab qo‘ying — "
                                            "kerak bo‘lsa hamma ma’lumot shundan tiklanadi.")
            sent += 1
        except Exception:
            logging.exception("Zaxira nusxani %s ga yuborib bo'lmadi", uid)
            continue
        if xls:
            try:
                await bot.send_document(uid, BufferedInputFile(xls, filename=f"zaxira_{stamp}.xlsx"),
                                        caption="📗 Xuddi shu ma’lumotlar Excel ko‘rinishida — ochib ko‘rish uchun.")
            except Exception:
                logging.exception("Zaxira Excelini %s ga yuborib bo'lmadi", uid)
    return sent


async def api_backup(request: web.Request):
    """Bosh koordinator: zaxira nusxani (json.gz + Excel) hozir bot chatiga olish. Ko'ruvchilarga berilmaydi."""
    if not is_director(request["user"].id):
        raise ApiError("Zaxira nusxa faqat bosh koordinatorga yuboriladi.", 403)
    if not await send_backup(request.app["bot"], [request["user"].id]):
        raise ApiError("Faylni yuborib bo‘lmadi. Botga shaxsiy chatda /start yozib, qayta urinib ko‘ring.", 502)
    return web.json_response({"ok": True})


@router.message(Command("zaxira"), F.chat.type == ChatType.PRIVATE)
async def cmd_backup(message: Message, bot: Bot):
    if not is_director(message.from_user.id):
        await message.answer("Zaxira nusxa faqat bosh koordinatorga yuboriladi.")
        return
    await send_backup(bot, [message.from_user.id])


async def restore_backup(path: str):
    """python bot.py restore zaxira.json.gz — barcha jadvallarni fayldagi holatga qaytaradi."""
    import gzip
    with gzip.open(path, "rt", encoding="utf-8") as f:
        data = json.load(f)
    await db.connect()
    present = [t_ for t_ in BACKUP_TABLES if t_ in data["tables"]]   # eski zaxirada yo'q jadvallarga tegilmaydi
    for tname in reversed(present):
        await db.execute(f"DELETE FROM {tname}")
    for tname in present:
        for row in data["tables"][tname]:
            cols = list(row)
            await db.execute(f"INSERT INTO {tname}({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
                             *[row[c] for c in cols])
    if db.pg:
        for tname in SERIAL_TABLES:
            await db.execute(f"SELECT setval(pg_get_serial_sequence('{tname}', 'id'), "
                             f"COALESCE((SELECT MAX(id) FROM {tname}), 1))")
    await db.close()
    print("Tiklandi:", {k: len(v) for k, v in data["tables"].items()})


# ---------------------------- Haftalik shaxsiy hisobot (ota-onaga) ----------------------------
WEEKLY_REPORT_WEEKDAY = 6    # yakshanba
WEEKLY_REPORT_HOUR = 20      # kunlik natijalar e'lon qilingandan so'ng
SHORT_WD = ["Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya"]


def _short_date(d) -> str:
    return f"{d.day}-{UZ_MONTHS_GEN[d.month]}"


async def _class_week(gid: int, ws, we) -> dict:
    kids = await db.group_children(gid)
    sc = await period_scores(kids, ws, we) if kids else {}
    avg = round(sum(s["pct"] for s in sc.values()) / len(sc)) if sc else 0
    return {"scores": sc, "avg": avg, "n": len(kids)}


async def _streak(child_id: int, upto) -> int:
    rows = await db.fetch("SELECT day FROM reports WHERE child_id=? AND day BETWEEN ? AND ? AND submitted_at IS NOT NULL",
                          child_id, (upto - timedelta(days=400)).isoformat(), upto.isoformat())
    days = {r["day"] for r in rows}
    d = upto if upto.isoformat() in days else upto - timedelta(days=1)
    n = 0
    while d.isoformat() in days:
        n += 1
        d -= timedelta(days=1)
    return n


async def weekly_report_text(child: dict, ws, we, cw: dict, pw: dict) -> str:
    """child: {id, name, group_id, group_title}; cw/pw — sinfning shu va o'tgan haftasi (_class_week)."""
    rows = await db.fetch("SELECT day, tasks, pages, wake_time FROM reports WHERE child_id=? AND day BETWEEN ? AND ? "
                          "AND submitted_at IS NOT NULL", child["id"], ws.isoformat(), we.isoformat())
    by_day = {r["day"]: (tasks_scored(r), r["pages"] or 0) for r in rows}
    s = cw["scores"].get(child["id"]) or {"pct": 0, "submitted": 0, "full": 0, "pages": 0}
    days = (we - ws).days + 1
    lines = [f"📬 <b>Haftalik hisobot: {esc(child['name'])}</b>",
             f"{esc(child['group_title'])} · {_short_date(ws)} – {_short_date(we)}", "",
             f"📈 Natija: <b>{s['pct']}%</b> (sinf o‘rtachasi: {cw['avg']}%)"]
    prev = (pw["scores"].get(child["id"]) or {}).get("pct")
    if prev is not None and pw["n"]:
        diff = s["pct"] - prev
        lines.append(f"{'↗️' if diff > 0 else '↘️' if diff < 0 else '➡️'} O‘tgan haftaga nisbatan: "
                     f"{'+' if diff > 0 else ''}{diff}%")
    if cw["n"] > 1:
        place = 1 + sum(1 for v in cw["scores"].values() if v["pct"] > s["pct"])
        lines.append(f"🏅 Sinfda: {place}-o‘rin ({cw['n']} o‘quvchi)")
    lines += [f"📝 Topshirgan: {s['submitted']}/{days} kun · ✅ To‘liq: {s['full']} kun", ""]
    for i in range(days):
        d = ws + timedelta(days=i)
        got = by_day.get(d.isoformat())
        if not got:
            lines.append(f"{SHORT_WD[d.weekday()]}  ▫️ yuborilmagan")
            continue
        done, possible = task_counts(got[0], gkind(child["group_id"]))
        filled = round(7 * done / possible) if possible else 0
        lines.append(f"{SHORT_WD[d.weekday()]}  {'🟩' * filled}{'⬜' * (7 - filled)}  {done}/{possible}")
    lines.append("")
    if BOOK_TASK_INDEX is not None:
        lines.append(f"📖 O‘qilgan: <b>{s['pages']} bet</b>")
    grades = [f"✍️ Insho: {s['insho']}" if s.get("insho") is not None else "",
              f"🤝 Xulq: {s['xulq']}" if s.get("xulq") is not None else ""]
    if any(grades):
        lines.append(" · ".join(g for g in grades if g))
    if by_day:
        stats = []
        wmask = task_mask(gkind(child["group_id"]))
        for i, title in enumerate(TASKS):
            if wmask[i]:
                stats.append((sum(1 for t, _ in by_day.values() if i < len(t) and t[i]), title))
        if stats:
            hi, lo = max(x[0] for x in stats), min(x[0] for x in stats)
            if hi > lo:
                best = next(t for n, t in stats if n == hi)
                weak = next(t for n, t in stats if n == lo)
                lines.append(f"💪 Eng yaxshi: {esc(best)} ({hi}/{days})")
                lines.append(f"🎯 E’tibor bering: {esc(weak)} ({lo}/{days})")
    streak = await _streak(child["id"], we)
    if streak >= 2:
        lines.append(f"🔥 {streak} kun ketma-ket yuborilmoqda")
    lines += ["", "<i>Kichik qadamlar — katta natijalar. Yangi haftada ham birga harakat qilamiz!</i>"]
    return signed("\n".join(lines))


async def _children_with_groups(where: str = "", *args) -> list:
    return await db.fetch("SELECT c.id, c.name, cp.user_id AS parent_id, c.group_id, g.title AS group_title FROM children c "
                          "JOIN child_parents cp ON cp.child_id = c.id "
                          "JOIN groups g ON g.chat_id = c.group_id " + where + " ORDER BY cp.user_id, c.name", *args)


async def send_weekly_reports(bot: Bot, we):
    """Yakshanba kechqurun: har bir faol bolaning ota-onasiga shu hafta (dushanba–yakshanba) hisoboti."""
    ws = we - timedelta(days=6)
    key = we.isoformat()
    already = await db.jobs_done_set("weekly", key)
    active = {r["child_id"] for r in await db.fetch(
        "SELECT DISTINCT child_id FROM reports WHERE day BETWEEN ? AND ? AND submitted_at IS NOT NULL",
        (we - timedelta(days=27)).isoformat(), key)}      # oxirgi 4 haftada umuman yubormaganlarga yuborilmaydi
    cache: dict = {}
    rows = await _children_with_groups()
    last_of = {}
    for i, c in enumerate(rows):
        last_of[c["id"]] = i          # bola bo'yicha belgi — barcha ota-onalariga yuborilgandan keyin qo'yiladi
    for i, c in enumerate(rows):
        if c["id"] in already or c["id"] not in active:
            continue
        gid = c["group_id"]
        if gid not in cache:
            cache[gid] = (await _class_week(gid, ws, we),
                          await _class_week(gid, ws - timedelta(days=7), ws - timedelta(days=1)))
        try:
            text = await weekly_report_text(c, ws, we, *cache[gid])
            kb = InlineKeyboardMarkup(inline_keyboard=[[app_button("📊 Batafsil")]]) if BASE_URL else None
            await bot.send_message(c["parent_id"], text, reply_markup=kb)
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
            continue          # keyingi daqiqada qayta urinadi (belgi qo'yilmadi)
        except Exception as e:
            logging.info("Haftalik hisobot %s ga yetmadi: %s", c["parent_id"], e)
        if last_of[c["id"]] == i:
            await db.mark_job("weekly", c["id"], key)
        await asyncio.sleep(0.05)


@router.message(Command("haftalik"), F.chat.type == ChatType.PRIVATE)
async def cmd_weekly(message: Message):
    kids = await _children_with_groups("WHERE cp.user_id=?", message.from_user.id)
    if not kids:
        await message.answer("Avval ilovada farzandingizni qo‘shing.",
                             reply_markup=InlineKeyboardMarkup(inline_keyboard=[[app_button()]]) if BASE_URL else None)
        return
    t = now_local().date()
    ws = week_start(t)
    for c in kids:
        cw = await _class_week(c["group_id"], ws, t)
        pw = await _class_week(c["group_id"], ws - timedelta(days=7), ws - timedelta(days=1))
        await message.answer(await weekly_report_text(c, ws, t, cw, pw))


# ---------------------------- Oy g'oliblariga sertifikat ----------------------------
CERT_MIN_PCT = 50        # "Oyning a'lochisi" uchun eng kam natija
CERT_MIN_PAGES = 50      # "Oyning kitobxoni" uchun eng kam bet
CERT_MAX_TIES = 3        # teng natijada ko'pi bilan nechta bolaga
_FONT_SRC = {
    "serif": ("Lora.ttf", "https://raw.githubusercontent.com/google/fonts/main/ofl/lora/Lora%5Bwght%5D.ttf"),
    "sans": ("Montserrat.ttf", "https://raw.githubusercontent.com/google/fonts/main/ofl/montserrat/Montserrat%5Bwght%5D.ttf"),
}
FONT_DIR = Path(os.getenv("FONT_DIR") or (Path(__file__).resolve().parent / "fonts"))
_font_paths: dict = {}


async def ensure_fonts():
    """Sertifikat shriftlari (Google Fonts, bepul litsenziya) bir marta yuklab olinadi; bo'lmasa zaxira shrift."""
    import aiohttp
    for key, (name, url) in _FONT_SRC.items():
        if key in _font_paths:
            continue
        p = FONT_DIR / name
        if p.exists() and p.stat().st_size > 20000:
            _font_paths[key] = p
            continue
        try:
            async with aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=30)) as s:
                async with s.get(url) as r:
                    data = await r.read() if r.status == 200 else b""
            if len(data) > 20000 and data[:4] in (b"\x00\x01\x00\x00", b"true", b"OTTO"):
                FONT_DIR.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
                _font_paths[key] = p
        except Exception as e:
            logging.warning("Shriftni yuklab bo'lmadi (%s): %s", name, e)


def _font(kind: str, size: int, weight: int = 400):
    from PIL import ImageFont
    p = _font_paths.get(kind)
    if p:
        try:
            f = ImageFont.truetype(str(p), size)
            try:
                f.set_variation_by_axes([weight])
            except Exception:
                pass
            return f
        except Exception:
            pass
    for c in (("DejaVuSerif-Bold.ttf" if weight >= 600 else "DejaVuSerif.ttf") if kind == "serif"
              else ("DejaVuSans-Bold.ttf" if weight >= 600 else "DejaVuSans.ttf"),):
        try:
            return ImageFont.truetype(f"/usr/share/fonts/truetype/dejavu/{c}", size)
        except Exception:
            pass
    return ImageFont.load_default(size)


def _fit(draw, text: str, kind: str, size: int, weight: int, max_w: int):
    while size > 24:
        f = _font(kind, size, weight)
        if draw.textlength(text, font=f) <= max_w:
            return f
        size -= 4
    return _font(kind, size, weight)


# Yuksalish maktabi logotipi (shaffof PNG, base64) — sertifikat uchun
SCHOOL_LOGO_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAjAAAAFyCAMAAADcVxCnAAAAkFBMVEX8qQz+nwzz4QzadgvidgwM8fbxhgzmeAz2bQym7QwM66Pd"
    "ggwM8F2rsQwU7R4MrO1i+gyfYQy5YwwanxwMqW78JxJhaQwMr6//DFYMbKsMTvRvnAy0Ugz/ywyRDAyrOwwAAAD+gwUDAwP0fAgM"
    "DAwMDAwMDAwMDAwMDAwMDAz8yAzleQz46Qz8hwzUdQz+1gw1Bth8AAAAMHRSTlMhThnZnw6VZxQODdkNDg4ODhGfDg8VDQ8TDAwM"
    "W0IMdwD+/fXPbCtMsI8T0RBrtBB1Wv3DAAAe0klEQVR42u2diYKjuK5AwZCkUqm1u+fu911SgFkT/v/vnmyWsBgwJGaL1DM9PV1Z"
    "sDnIkizJmoWCMkA0nAIUBAYFgUFBYFAQGBQERpUkCc4+AiMvcRwTnH4EBgWBQUFZGjAacluXMEnieIF23kLuFBLTsPESkBg1DAou"
    "SePknZScpNfXV7wVNdllgsBU5J/WZ3Na4P8/nyhOE4Za65K8s3avCEzNfAEJQ0K0XMKESxg+hYpPh5yPnc8CKSYDjd6KJGxOdP2i"
    "Xy77TC5cdD2dr2fhBeRSyG0e0mlAYApHQDsczOvVMKLItqObGIax35uHw4FNGCGputkYKISwUHf6vMBITdOI6mIYVxNm4UVDYPK1"
    "W/tlnO3zmf9bF9tmEJ3gYdN1/qS1fshNby9GicdJ17ZHDLQQGBSMzYwMO5WzeA4Mc2HL0rzAXM+9YoO+Ma/mRQddA3C8FI/ozWQs"
    "7Wcu1FJ+L/PNtcoehmW0cFIZPgIzEJjsUTudTkzXaAm/4Pckfl/BusPjbp+fn8UyBMYsKBYzYmuwLYELAjMSmGzyoqt50JkXBY5o"
    "yQevO6KLNG6Z78xWIdArsATL8oLADF+SahMbgQfRbtLkIZ1wfkvxWF+G9iaoFvs8TBCYgcDYhRR/BTYNOA9g3iar2PIgzBkCP4gt"
    "Q6VxiR4GBOZBGqbODPOfmJ6BqXy13lN1AyvVArbqMojjYt/jSBINFqJIcgVCYO4HpmVpsm3T1OHpBRc1yVzqZGHmLlMuRLuYhnEe"
    "LQjMHUZvpm5Kega8bbLQRM/PHTAM7nN0Ej8A8sCECMx9wJSIAWT2gEy8wE0EiFCDcjHtxgAQmAmBOTe9UTuC8AxJ8nQAa/achDzo"
    "nLnQ5/uIQWDuA0ZIkMFWptj6sxheICANuJxO5cu8/Y7AqAZGoFYq/5+uTBrs37zulrH/rB+u9SGMN3oRmMEaptcnhZ8zLZPMb8rE"
    "kNGim9fMMbIRmNmWpLb93JKWgW2DePbkOaLvr5F9LycIjFh5X+1BxkpbjKZwmUDLzDq9LBFqb6QZG/b9tCAwdwAjpYFO4GRrtYSC"
    "6eSvF+1gGueHCgJT/m79gcBk6t8w9VD7nmM0LxrDJTojMCsBJt/P4+tS4S4ljb3jx0uSB16uD1YvCIxSYIpInikwftVZw+/vkMwe"
    "xvrlapzOCMz6gIFJvl70SkJMos7P09I9anClDUPJWBAY9cBAHrB50KDSKbN841ChV8S/AJKjlOCCwKgHJrNkDEiXYVpmN0U4Sd9H"
    "di0qZCMwKwDGLrlMsMEEyb/Wm/JRQMbLNdtkLDhBYFYCTPkRN65ss+CoWsckuXo5VxMvEJiVAcOUDMuVOb6q2cP+e1YMoJuRPTwv"
    "CoFZhg1j1+J4sIdNLEVJD/CpYQw5UpGtChYEZiovqYAHonhaoiyHE+pd95FKWhCYKYFJ1yW2LCXvKsYZJkQ37Vyp4ZK0AWD4XTRY"
    "alWsZmP6GvFdadQwWwEm21wCQ+bxdoyW7kyrHgACMzUwnBhC/jy8F9LeiErLES5Jm9EwrGEILEu/dwTieJk3PFYyFz2BNMw9Y8RW"
    "fv0IzPTAnLnpG0Ol0Pu9SQ4ZMBrRr+dpBIGZfkk6pzqGPCKvivDIMVy4gcBsFZh06YBMvLx71XG8nmFBnbf3cDpeEJhZlqSMmPAl"
    "a6hARmdhJuSDQPglOiMw29UwRY6Mrt0BDOtVzoBh9u50V43AzLMkpcsSEKNVGyoO2Tp6Tdi7ocI+uqMZAwKzkiWJO8BATHJvsrd2"
    "MSYBBYGZe0nKGj3cla4JLV/06IzAPAcwWaHbHe0SgZeDaSMwTwQMj/la/4KvHrwdSfgFm5OqRARm3iWJSWRq2v+NGTa4VjPwgsDM"
    "51Zn/zX2rDP0iBhveOMF3eon0TDcVTIuGknGNFTVVdUeITDLBYYRA5ZvMibKu5+BFwRmVrc6+7ZT3hPEGlKtdjDSZAkE5klsmJL9"
    "cdW1v7jj81b4y1pHo0PW5JAoT/dGYJYJTNZERvsHXMDHrS4y7AZG00/nMwLzjF5SdSOyv+8LO85Am8OhRmAWEYdJVQ0E8Ej10FpB"
    "knhxzuQx1kwDgXlOYLLeinaUHlKQR3xFVQVFE9eYXObiBYGZH5jsDyzLl6XQxX3nuBEoWCuuEyO9z7cknQtiNK5iSG87j9SAsVHD"
    "PDcwpwsb+wscy9Vd5RbeMuxsBOaJgTlfL0naLpG13Hxpu8hvSLGb8SoRmKUAY98S8N5eW4HZHcODOSfVCMxyNMzZ3pO07ORLcHGf"
    "uQVjznuNCMxSgIGvjrjdS9qqCEL2s32EwCAwxd3gi1IYtiZNEd04nxGYJ9+tzm0Ylk3FTj95eWmJwxDeMkhpdwYEZukJVJV9azvP"
    "dBB51jsLWpJlL7ZRwyzhgK1ZMu4qLVHB7m0F5hM6fJ/mi8AUwMQITAmYeY0YRgxPjXmrNYDmXeeZgjnbs9sweND5ooBJEx1+N9t6"
    "WO+w53i25wcmPiIw9SXJnu++GCbLtvu3JerxDVnf9oxePy5JNYlzYOwZgbGjCxEe+aeRvTFvmIj3jcUl6XYmOEsbsJewKCViH86Y"
    "24JJgUENkwMTp8DctMw8t8e4kFjUVnU/N8rphpdGEBgmH9Yx4cDIHmY+nYp5TRVMNLuLVLJhErRhWBz1Ov+KlFbPNlpl8iOS7cUA"
    "k8QIDItzXM+LENiE/FeZlx1vHGQ/6nT7u9o5gtH7R+khp9uI9E5zl/IviSoqZscrkUzbntvjzzQMeVN8jPJKgPmEtPyZA3fFrpLJ"
    "M8Kz/QHOS9HJbiZg7FuYCI3emyMCJ8nPGoMp1qQL7FrvbsCQW2eP2UxxfgyhYRwwDlM06IEOYIeDaV5Z21s7a60wm6NEihSHnRWX"
    "FMw8ms+2o8g09/u9ftAsBCYHhhUts7plHWbGNKNoFmbsbNc6ZsCQMDWuzJngTVGJGCkghPyXLIyXGYHhVkwIx5HHmkY4NwcTzvO1"
    "p79FZ94CREuPWSv3Vp0el8i4mnDiNqT6acyd/iLEQmCqzfs/Xm+1zJp+2TNFMwMw5xSYhNW1hUXvIHu6hjBMtZhMrzBafv/5w721"
    "3YeFwHRIQmKI5sECdTIm3ye+psS8p7tIE9vd7CiEX1yzJEliLVqWtkSyxGvOjJE9+vZEpmekk6K7xz5SnFBcOVqUWS1gs7BejaG1"
    "eFkMMLcnK7OEL8ygKaxgu95/QUGETMu7NqgoRWoPUUbmIdUtYYjADLiQ6mzBuSHlQ8TtptHx8B2l7OiK93jC2lhmt8BSFPJnZAW4"
    "LHBJKoX1oM/G/jrZzTMOhBGzI8ScylUzDDiIHZ4UzVqPLPBa/2lV/Kapmj/ZV65iIEtnIt8ezsqAlsHE2lkWAnOnfH19ZOtUwizg"
    "aJI7GF04MBMVU0Mgl0XmrL+vi5cFAsPcpPRYxu+iXnWKAmeb1SjBdPB9anVfZxcnCkK4MrRWJ4sBJqsMIs3SeDg2DwJ66hcm6HsX"
    "a1ZyiJSUxja6eGrWKmVJl308khYHiiRw0mIZGSWOtX1hWxSqVqTbx572q8VlyV5So0roUvJe1IRiriROFJbvZrtW1wtzABGYCVKA"
    "M+tX2Z62oZNQXRCGB5BOrGGElu/WIzCWinqU7A9xDP0sDUNZ8w2bdf/gxSWKPp5FdWE1So6jj7ZFYAbJ38JYZ9FfhUVA/2XFJYos"
    "JLb9wD33t9/WemVlxleo0MXmPcz0SJ0Gg0yXUPvO4Edg1MvnJ0vPVkUMz33ZmzwGo+ILDDB287jL9/EdgZnK9o1ByRjGZEfTP2h3"
    "2v510MjNmSa4JE1nAjN36WosnJc6PdfDe0wSa/2yxgAST/+1V8JKGtnd6ySOQw2BmXqXKbUAXgAZM7LtdSgXti2ts1T3LfCyLg1z"
    "S3h9YSEZeyW8gLVLwtjahqwLmNJDqukz9+iWrjOCIrlQ2wova7Rh0pJWSGu8mCvQMfZeJ9aGZJ3rKqtletfWQAzjBYFZgvxOlyV7"
    "uXEYlocFvYo2Y72sGpgk/v2Whn2NxcZjbOYebcM1WiMwcS0V79+Zt8SdpQXqGe5OXzRiITDLACbryaRxYhYJDNMv5O8IzFKAYaYB"
    "341caEDGhl5AYWghMEtzlxZKDOMlTiwEZlFah92RbyAmWh4wxkUnG+RlrcCkeZtQZBpy79o0FsdLJZsBgVmUhKUaFHsRaTAQfyFJ"
    "bFkIzELTHVjXS3tR/pEeWhYCs9hBJLc+qbMnVtm8sHGT9st2gGE7kVd7GcDwPhBkqwpmG8BAwDfUDkvJqGJ9xbUYgVm4QMOqhRAD"
    "GwLWdmU7Y4PWdMvIqIINx08EZvHyBo3ozSX41nu2HH0iMGsYi27ac9chsYSpPxtWMJsCRk2D3WHAsHa/rxYCsw4J9fmIsbOjugj5"
    "+EBgVkTMrMBAd2hr92YhMOtwrNNzSGbyrXnen3lJXncWArOmfcgZfWuWkhlbFgKzrrJrc76IHZwAG4YIzMoGdDBmSvG1WS9VTQsR"
    "mBXJ7vNvZG+LDo5V1BSzxKYBWwJ/WVAnsNshMCvKxKuG7/KzTxQBkzX0tFMP6YVNKAKzOjOmUqWvEJiSf5T2bLUQmFW61/p+EmCq"
    "XwBFsTxnKrSsHdowqxF+Jiwpd/Oe4lSLLGmKlFSLhsCsZD2C32Jtb0/aAya1eMPSWpRgxt1aelQxwzeeNCecG77Q4TtrXJNFEBGY"
    "lcg3A0abtA2IzRXMC3zx6+9yIS8CswIDxuI2ZwxWjD3RYsStpCtfC1/fjrg1sC5gdnmC7yTVs4UHlqfxfhEEZkW8hMXRJ3GcRe/U"
    "6pniROS9ljeGRWBWpmF2rKwNdgBJqmLs8xTAGEWd42br1zYdL2AbgHCy2kndoej1wrVNlt0/EzCsx6Z5Sk8oUe8jGRcSIjBrHo7G"
    "Swj2pyma38E3mE+kYLaW05tmo3BgCGuwOY2Cge/7QGBWLnCs0nWaijZQMN/WGwJjrb7Yepr9AVYpYG27FulJgCGXSRRMpMMcbr1W"
    "4BmAgSKlKQoI7KcyeTcNjDZJyQkkTr0gMBtRMVN0jLnqCMx21iT1e9bPtiJtGhjYULLVt5va/vbR8wCj6co1TPRkCmbbwCR6pPzA"
    "Ne0dgdlQKEZ1Nvi2GyA+HTCQqmmo9pFCBGZTNW1X1T5SaG28cu2pgFHtJ0WH0EJgNrUmXVT5SXaxj4TAWJspUfodq3WsozTKi8Bs"
    "YmB/oOrD0kxlFdaQMLxHYDY0sNfdUTEw0f7ZnOpNL0k7iwGzt9UBY+gIzLZ8JLY7EKlL/36+KMzmvSRLZVfNLAqDwGxrgKbKKMzR"
    "2nRvj+cCJi101g62uqOGrby6BYHZBDAkBcZWUgEJBUna1rsHPSUwYPXaZyXAlJ1qrBpYvxyPvA+qKjcpBeYLjd6NyYu2V3dY3zNM"
    "4BMBw6sRX4giYGxjz5e8BIGxNhPqBflL2xv51s9DxYDW35CemRAEZhtLUd6+DM7cArEfz8svPeZF/8+xtG9/8zHMgHk5/LoCMdcH"
    "i3H9pSfcF3uuSMx2NUyYu7qarkg4K6mG0RCYDUkSMyEP/QXyZNbuEwGDgsCgIDAoCAwKAoOCwKCgIDAoCAwKAoOCwKAgMCgoCAwK"
    "AoOCwKAgMCgIDAoCg4KCwKAgMCgIDAoCg4LAoCAwKCgIDAoCg4LAoCAwKAgMCgoCg4LAoCAwKAgMCgKDgsCgoDwZMJR6gR8Evut5"
    "2xubN/XYKsC48L0gVOJ9XiriMbT8RPQJfS+gnZPFxe26Xur6PyXxR86rJzmoxlvouK9ypWgJnBFjk7yutpdVgKHpBTj9owzSawwE"
    "P3LlPoOmn9D+guxz2keUz1bH5HoVWrJrHn4Ps2vpuBiBpJc3HFDZ9wnG5rj9Y8vusS93GW7PktTBQfVif9qpkATGuxMYCV5EuLCP"
    "HI5M/kHe4BvvjgSm73109NgcOfadFhI0EX69E9P1Mm8QMLTnBU73g9LJi/PTIkMXJq9441KAaR+bI3fvHqRhCtUhpaGDLs1wNzCd"
    "GkaCF/enQ4YRExTvo8sAxnU6xuZOCYzUopTfLTobMPkD5kjxAm6Ex1yloKTGgwG3kDqyN2MiYCpjc9nYXPmxPRgYmUXJ75y8CYDJ"
    "l4iOL6E3Q7DiM4259aX749AFAFMAXDVyb2rHnRAYiUXJ7V7P1QNT6BfabxO6rdrcG3gLx71LBTB+myaRGtujgckXJbeH79a7pRwY"
    "V+Jpd9stQOoMVBbZlfoDzV5lwHjtY5N4lB4PTN+i1AeUamACGXegawz5AINBPrXvDTR7lQHTZRHkxPgTAlMsObTzebNmAiaQsSa8"
    "TiRkgwcVa8jLblQwNzC08wbkY3MnBKbbqHUkb7QiYKR46bsGb0hUpbiOvtDzRMAE3bTTvrEpACa3UrwRC5JiYOR4sXwZLeh4w24g"
    "HYaAKmD6uHV74g0KgOnwgyQCeyqBkeSld/WgnVPadp3BILNXFTB9DwM4iJ1jUwFM7pR6bauVNw8wsrxIeBouHWbySl3yJMDcOzYV"
    "wOQLYePGuBL+hTJgqCsdPRt7szpMXhnFtQxgJt1L6iaDPsDgHA9MzotPrbFbrdbIxAZHznyYEBhnYcCIvTNfxh1VBUwwYBfIv3NS"
    "6/MQVB4YdwFe0tKAEVq3rtQdUwNMsX8SDNj98R6kYIqrHHKz1HpJ48emCBiB/0wdKaNPCTDDeBkWaLF6Exv82ud6cwLj/dy33qoC"
    "phmhC+QUsgpgBvJSuHnBI03egWavsq0BZ3yq6cMz7rqeUk/yOt3HZ9xRf2gWi3dn0nfbWAL5fUvVm49jx6ZMw9RyqSQXJBXADOfl"
    "lgLw49I7gGk8ZgPMXvXpDeOUjDpgqogEslP1cGCGrkf1JOnAe5DJKxNnnSTj7pag49MFAVMprpA3Ix8NjET6bvdzCFc9Us0I6JA3"
    "exUCQ+8YGx1kwwwDprwx6ksv3g82ekfpl2YhBtQG3m/yDooJqkwCr47NGcRMbjO73fIzBpjbouTKP+SPBeZnLC/NugF/6NoUtO+X"
    "O3TmuqT62Fw6JuG0VwYCU4TqvAEr5oOBGbceCWtJh+oZoTKRTnJQC8z4sSkFJjcEhqSoKQFmbAiuVlrNnVE63uQdYvYqBkY4Nhk9"
    "oxYYWv74wLLWpWHEj6KsN9pChqzZqxyYkWNTC0ylZopOCoxXtWHce3pi1OdVBplWMCTN3imA4dkv9aWJzgpM6fM9awZgHO8BxLAe"
    "McFQx8Jtu0D3Pr/08e/zqmPreW/mVrsqvKRKIXpgzQKMRe/wk2rz6gxQMrRVkdAhDQumAKahZzqVjMo4TDkY41gTA+PeFeltawAi"
    "HSTtyCKQy7aZFJja89CV364w0jvQj1S2Wz1mL6ndtXDkiOlwhuTM3qmBqYytY/qVA2PNDswjdUzZjg/6L88dnwE6PTDl6upgPcB4"
    "KvJh/EcSI9NQqjOg68ps3M8CjMTYlgqM9diMu4cSQwPJCuSgs/+Tu0RgenPHnmFJejwxfs+3ezINCZwlAtM7toVqmB/JLprSVQOP"
    "tWPofXpbxuydC5hu82uBwFC5vqGDy0weq2O67VZPrkeOv0hgehKPFweM5Ot70wSaAdVHEhN0fpLkxf3QeVqWbQsYKrfX0rvp2wRm"
    "wKrk9WVId04q7f2a/lcoTAJ3vG1pGLn9/94ZF2zZyK5KrKNzcIeGcWUbQzrTA+MFvWNbGzBSUYp+s1G0xydFTOo0O3dMqsSc9l+/"
    "GmAC6e446wGGyuQ8+b1UCTeFZYjxZPZsuz5F5gOoLxfJeTAwVL4T73qAkanZl6j3FGcRSBAj1cKu6yXBgG7odGINIz+37nqA6W9T"
    "RSU6sbeknUgQ4/VXBgYd3y/1FPe/Sg0wXn/HlbUF7m6XHPQFI31rODAyvpL/I9MHru0Fku0R/J7jWBQZvb27Gn0VZEsExuu5pf6A"
    "xkTWCGL6+ht7P/170f69LUUUAVP0pfa6x+6tCZjO5su3rA3XGgVMaVWifcePuF2Z0/54m7k083Se/jDi0ReT61urAuZWbNAY1a02"
    "IrBGAiNhxwStybu0OHar5Rn1B55K500duJMZW8eCukhgyuUpUGBFs4h2JX0/oKOBKfITJIjJKryyS3CDvqNsqHQtrFy7cadNfHfs"
    "dFfHRrPNgsrkuhMd4fe4R6VS/ZvP0aBKj+7kfLeHGBr89FyAO0pvyOui3nIOZ/R0jx3bgjVMfVTNozrvTcTqI6b71LK+QId/fye9"
    "/vqf8YeEej+jxjZN1cD4NPb2KZPp2u7JucYdznsHsj69J0wspd3vA8YddUaoTDnEYjVMJYv9Z3h7ClfyoK+uCJ7vtBwSSsdvWUiG"
    "/9QCk25CCsfmztgf5jaHjuONrIWvz5sj25mCKyjH706Rd1gtrStbvJad1NtVjg/XC/ZAIKtD2RWIO/tTn9sVHdj4HchKqWDR2Pqf"
    "66B3XkuXMQoYStN/rbEFh77j/OSewYCj4uljXsQ8o9wu7KeVsk8cP9ihl393lVVQcrsCycmVf5XglZqFsm6h07CJwKAgMCgIDAoC"
    "g4LAoCAwKCgIDAoCg4LAoCAwKAgMCgKDgoLAoCAwKAgMCgKDgsCgIDA4BSgIDAoCg4LAoCAwKAgMCgoCg4LAoCAwKAgMCgKDgsCg"
    "oCAwKAgMCgKDgsCgIDAoCAwKCgKDgsCgIDAoCAwKAjOT0MBvPfnEa/+Z57ed+Qgf6DU7lud/Bz8VStD8NFf0l/l1lUXYztr1A4rA"
    "KBCvvcs675vfcZgIbTve029+Tt6s3ZM+f6XjwlzB8QaCC/QQGAXith9A4bcfFON2HKFVv8/sDI3iCBB+Tgg/JIAfQeTcTtQY+u0/"
    "1ZMGAgRmQmCEc+t2nCzkdBznVgWGum1oeRLnqftt1+xV18fmsTQIjDpgfOHyQn+4EvDa3uS3/KwKDNcoXhtZQef5MOxgECoDDJyv"
    "16ASgVEHDDtY1BcZMEEgnnVGgee1HTFa/jD27Ldax13AMFyZcnKlgOF/VT3sD4FRCAx/nK3G6Va+6M7kd4cbGV4PMBXzZRAwAbss"
    "gFZ45KPosupXg8CoA8bjBoMneGLFwND05rSomBIwQfcBrF3nA6aoBOL3iy7LrWlJBEalhuE3n9YWJM9qASYnRXxPCmAYV11Hn3UB"
    "ky1GVHyqLALTLt8PuYyPPmDYsxxUp9u12oDJLRuxismB8frOM+8Ahubmri9UMaLLqiujaYBJ0v/sdsvRMN/W3yyLkDhOhvxKkjCJ"
    "SXoJmnX8+OgDpmrGBNlNFwJDc06o0/Jjv3c56gGmwFfMpOCyGotqHzC1GRsqtRv7uRRg3gCX7zjUtISEQ35lQlI5dgwoB6Z894sF"
    "SgjM7al3hbecAcPOKHb6DmDtPPae1r+sExivYbZ3A6PVZ2yohNoLVy2LWZKKN2rafw76ZbDoevoPk8N3rw1TuD757LuVxafh8BZ3"
    "pbnoMA1T3gwYAUxws0eEKqbkbtPiQGZnSODu5XC5T/TLgSGz2+0WAgysKNkn6L8Mw7ZtY5icTicjf9+v//31j35g2MMcVP/QZiwE"
    "pTcHLQG//q2/VmAqS50vNnAd2HRk//LfHMH54z3AGHfKydjrQAwAs3t9XQYwYTY07ZcZnexooHBg+J8M89d/pIChTmH/5rMvNhZu"
    "zzIVxIhpus0jcYBxGzBBJfQnCCq6gs1Ld9BekmZGdwk8kBwYIOb17W1ZbnX4omn6CNG0Fy37g3aUWJJyw9ErQSBYkqruVNC86TTb"
    "Px6vYar32heGdX+csvwM3Ut6GTWl1ekNc+tZ0xYXhzkeyTCjV8vnRYtjcvzqeAjK4XcWy/DKM93UMLS6vyNQMdyGkdExbcDUdIrb"
    "VDHNvaRmSLnHS3onWuVXONCpeI+/cxtTS+3fRQHz9TUiRBAnt7d/SQGTphSUbmMTmPr2TtDMfuFekj/eS6rdaoHzLlgp2RdWiHm2"
    "wN3rvcBoEIch+eN0PMoBw1OmSiqj+SjXFwivoUrSOAzlcRg6ApjGJzZVjMgWr1/ZpMA8zox5kIYpbv2gdezr6+NNcmugJf7liraY"
    "goo07E16C/p1GzItwPiir/B6ganvVysHhodj0of7oyMwuiJgLBjH224YMLDEBB13hjqi7EpHvJfUtzcgBsaTSOBsC0D/TAlMwiOi"
    "qYL5+NrE5qMU+HWjxO26M644H9cV71Z3JE+1A+MLv6GxSHld4WHcrbZU71Z35T7U9iRpTdyaiinnw/hdG0pCYJgF49W/ou68C4Hx"
    "EJjFAeMKk2xr1mYl485tT/0XAyPMgKlnObTaMJjesCxgnNb0GNqW08sDJPI5vVRcvVLbghR6SU71NVMBE8cEgWm5M7RFW/hdr2rf"
    "hxRVDQRiz6mmYkQ7FvXt6rYEctQw0wHjS9WL1LHinpUrp2Fo222ugsQuC0wbK7Vw4D8sjb2Z3oDAzAuM1+olV5whKoqzifQGFWae"
    "B21VSg7tdtZcOfQQmEckgUv9MGhFq3KfBSuNJyweaL6wrUqgrt2awDiNoLKPRq8i8TzJH1KPtr+MtvxPx98JPtBr/QpauUwPhHr5"
    "78ILY2sVAoNiYbsPFBQEBgWBQUFgUBAYFAQGBYFBQUFgUBAYFAQGZdHy/3bTH35erkGpAAAAAElFTkSuQmCC"
)


def _school_logo():
    """Logotip faqat Yuksalish maktabi uchun; boshqa nom yozilsa — matn chiqadi."""
    if "yuksalish" not in SCHOOL_NAME.lower():
        return None
    import base64
    import io
    from PIL import Image
    return Image.open(io.BytesIO(base64.b64decode(SCHOOL_LOGO_B64))).convert("RGBA")


def render_certificate(name: str, title: str, detail: str, motto: str, date_text: str) -> bytes:
    import io
    from PIL import Image, ImageDraw
    W, H = 2000, 1414
    paper, dark, orange, orange_d, grey = "#FBF8F2", "#1E1E22", "#FB8204", "#C25F00", "#5F5F66"
    img = Image.new("RGB", (W, H), paper)
    d = ImageDraw.Draw(img)
    d.rectangle([36, 36, W - 37, H - 37], outline=dark, width=8)
    d.rectangle([62, 62, W - 63, H - 63], outline=orange, width=3)
    for x, y in ((62, 62), (W - 63, 62), (62, H - 63), (W - 63, H - 63)):
        d.polygon([(x, y - 22), (x + 22, y), (x, y + 22), (x - 22, y)], fill=orange)
    cx = W // 2
    logo = _school_logo()
    if logo:
        lw = 440
        logo = logo.resize((lw, round(logo.height * lw / logo.width)), Image.LANCZOS)
        img.paste(logo, (cx - lw // 2, 110), logo)
        y = 110 + logo.height + 120
    else:
        if SCHOOL_NAME:
            f = _fit(d, SCHOOL_NAME.upper(), "sans", 40, 600, W - 400)
            d.text((cx, 170), SCHOOL_NAME.upper(), font=f, fill=grey, anchor="mm")
        y = 330
    # SERTIFIKAT (harflar orasi kengaytirilgan)
    word, f = "SERTIFIKAT", _font("serif", 112, 700)
    gap = 22
    widths = [d.textlength(ch, font=f) for ch in word]
    x = cx - (sum(widths) + gap * (len(word) - 1)) / 2
    for ch, w in zip(word, widths):
        d.text((x, y), ch, font=f, fill=dark, anchor="lm")
        x += w + gap
    f = _fit(d, title, "sans", 50, 600, W - 360)
    d.text((cx, y + 108), title, font=f, fill=orange_d, anchor="mm")
    f = _fit(d, name, "serif", 104, 600, W - 360)
    d.text((cx, y + 250), name, font=f, fill=dark, anchor="mm")
    d.line([(cx - 470, y + 330), (cx + 470, y + 330)], fill=orange, width=3)
    f = _fit(d, detail, "sans", 40, 500, W - 360)
    d.text((cx, y + 388), detail, font=f, fill=grey, anchor="mm")
    f = _fit(d, motto, "serif", 40, 400, W - 360)
    d.text((cx, y + 452), motto, font=f, fill=dark, anchor="mm")
    by = H - 160
    fs = _font("sans", 30, 500)
    for x0, label, val in ((360, "Sana", date_text), (cx, "Direktor", ""), (W - 360, "Sinf rahbari", "")):
        d.line([(x0 - 190, by), (x0 + 190, by)], fill=dark, width=2)
        if val:
            d.text((x0, by - 30), val, font=_font("sans", 36, 500), fill=dark, anchor="mm")
        d.text((x0, by + 34), label, font=fs, fill=grey, anchor="mm")
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


async def month_winners(gid: int, year: int, month: int) -> list:
    """[(tur, bola)] — tur: 'top' (oyning a'lochisi) yoki 'book' (oyning kitobxoni)."""
    cm = await class_month(gid, year, month)
    r = cm["ranking"]
    out = []
    if not r:
        return out
    top = max(x["pct"] for x in r)
    if top >= CERT_MIN_PCT:
        out += [("top", x) for x in r if x["pct"] == top][:CERT_MAX_TIES]
    if BOOK_TASK_INDEX is not None:
        most = max(x["pages"] for x in r)
        if most >= CERT_MIN_PAGES:
            out += [("book", x) for x in sorted(r, key=lambda x: x["name"]) if x["pages"] == most][:CERT_MAX_TIES]
    return out


async def certificate_for(kind: str, kid: dict, group_title: str, year: int, month: int) -> tuple:
    """(png, izoh)"""
    await ensure_fonts()
    start, end = month_range(year, month)
    if kind == "top":
        title = f"{MONTHS[month]} oyining a’lochisi"
        detail = f"{group_title}  ·  natija {kid['pct']}%  ·  {kid['full']} ta to‘liq kun"
        motto = "Kunlik vazifalarni namunali bajargani uchun"
    else:
        books = (await db.fetchrow("SELECT COUNT(*) AS n FROM books WHERE child_id=? AND finished BETWEEN ? AND ?",
                                   kid["id"], start.isoformat(), end.isoformat()))["n"]
        title = f"{MONTHS[month]} oyining kitobxoni"
        detail = f"{group_title}  ·  {kid['pages']} bet o‘qidi" + (f"  ·  {books} ta kitob tugatdi" if books else "")
        motto = "Kitobga bo‘lgan muhabbati va izchilligi uchun"
    png = await asyncio.to_thread(render_certificate, kid["name"], title, detail, motto, end.strftime("%d.%m.%Y"))
    caption = signed(f"🏆 <b>{esc(kid['name'])}</b> — {title}!\nTabriklaymiz! 👏")
    return png, caption


@as_kind("cert")
async def send_certificates(bot: Bot, gid: int, year: int, month: int, only_to=None) -> int:
    """Guruhga (va har bir g'olibning ota-onasiga) sertifikat. only_to — faqat shu odamga (sinab ko'rish)."""
    from aiogram.types import BufferedInputFile
    g = await db.get_group(gid)
    title = g["title"] if g else "Sinf"
    sent = 0
    for kind, kid in await month_winners(gid, year, month):
        png, caption = await certificate_for(kind, kid, title, year, month)
        fname = f"sertifikat_{kind}_{kid['id']}.png"
        targets = [only_to] if only_to else [gid]
        if not only_to:
            targets += await db.child_parent_ids(kid["id"])
        for chat in targets:
            try:
                await bot.send_photo(chat, BufferedInputFile(png, filename=fname), caption=caption)
                sent += 1
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after + 1)
                await bot.send_photo(chat, BufferedInputFile(png, filename=fname), caption=caption)
                sent += 1
            except Exception as e:
                logging.info("Sertifikat %s ga yetmadi: %s", chat, e)
            await asyncio.sleep(0.3)
    return sent


@router.message(Command("sertifikat"), F.chat.type == ChatType.PRIVATE)
async def cmd_certificates(message: Message, command: CommandObject, bot: Bot):
    """Direktor uchun: oy g'oliblari sertifikatlarini o'ziga ko'rib chiqish uchun oladi (guruhga yuborilmaydi)."""
    if not is_director(message.from_user.id):
        await message.answer("Bu buyruq faqat bosh koordinator uchun. Sertifikatlar oy tugashi bilan guruhga o‘zi yuboriladi.")
        return
    now = now_local()
    ym = parse_month(command.args or "") if command.args else prev_month(now.year, now.month)
    if not ym:
        await message.answer("Oyni shunday yozing: <code>/sertifikat 10</code> yoki <code>/sertifikat 2026-10</code>")
        return
    await message.answer(f"⏳ {MONTHS[ym[1]]} {ym[0]} g‘oliblari sertifikatlari tayyorlanmoqda (faqat sizga)…")
    total = 0
    for g in await db.all_groups():
        total += await send_certificates(bot, g["chat_id"], *ym, only_to=message.from_user.id)
    if not total:
        await message.answer(f"{MONTHS[ym[1]]} oyida sertifikat shartiga yetgan o‘quvchi yo‘q "
                             f"(natija kamida {CERT_MIN_PCT}% yoki kamida {CERT_MIN_PAGES} bet).")


# ---------------------------- Mavzular (superguruh "Topics") ----------------------------
# Har bir xabar turi o'z mavzusiga: koordinator ilovada (Sinf → Mavzular) yoki mavzu ichida buyruq bilan tanlaydi.
# Tanlanmagan tur o'zining "sukut" joyiga ketadi: natija/eslatma/kunlik/oylik/davomat → «Qolgan xabarlar» mavzusiga
# (u ham tanlanmagan bo'lsa — General); sertifikat va jonli dars holati → General. thread_id=0 — aniq General.
TOPIC_KINDS = {   # key: (nom, tavsif, sukut bo'yicha qayerga: "main" yoki None=General)
    "report": ("📝 Har bir bolaning natijasi", "Ota-ona belgilagan zahoti chiqadigan xabar", "main"),
    "remind": ("⏰ 10:00 dagi eslatma", "«Belgilash» tugmasi bilan ertalabki eslatma", "main"),
    "daily": ("📊 20:00 dagi kunlik natijalar", "Kim yubordi, kim yubormadi — kun yakuni (va /hisobot)", "main"),
    "month": ("📅 Oylik hisobot", "Oy yakunidagi umumiy natijalar (va /oylik)", "main"),
    "cert": ("🏅 Sertifikatlar", "Oy g‘oliblarining rasmli sertifikatlari", None),
    "att": ("📋 Davomat", "Kelmagan bolalar ro‘yxati", "main"),
    "live": ("🟢 Dars jarayoni", "Hozir qaysi dars ketyapti, tanaffus, uy vazifasi (jonli xabar)", None),
    "main": ("🔔 Qolgan xabarlar", "Koordinator tayinlanishi va boshqa bot xabarlari", None),
}
TASK_SUBKINDS = ("report", "remind", "daily", "month")
TOPIC_COMMANDS = {"vazifalar": TASK_SUBKINDS, "natijalar": ("report",), "eslatma": ("remind",), "kunlik": ("daily",),
                  "oylik_hisobot": ("month",), "sertifikatlar": ("cert",), "davomat": ("att",), "dars": ("live",),
                  "muhim": ("main",)}
# Ko'p uchraydigan boshqacha yozilishlar ham qabul qilinadi (/vazifa, /natija ...)
TOPIC_ALIASES = {"vazifa": "vazifalar", "natija": "natijalar", "eslatmalar": "eslatma", "kunlik_natija": "kunlik",
                 "oylikhisobot": "oylik_hisobot", "sertifikat": "sertifikatlar", "jonli": "dars", "darslar": "dars",
                 "muhimlar": "muhim", "boshqa": "muhim"}
# Buyruqdan keyin bo'sh joy qo'yilmagan bo'lsa ham (masalan: "/vazifalar(natija, eslatma...)") ishlaydi
TOPIC_CMD_RE = re.compile(r"^/([A-Za-z_]+)(?:@\w+)?(?=$|[^A-Za-z0-9_@])(.*)$", re.S)


def _topic_cmd(text: str):
    m = TOPIC_CMD_RE.match((text or "").strip())
    if not m:
        return None
    name = m.group(1).lower()
    name = TOPIC_ALIASES.get(name, name)
    return (name, m.group(2).strip()) if name in TOPIC_COMMANDS else None


_topics: dict = {}          # group_id -> {kind: thread_id}
_topic_names: dict = {}     # group_id -> {thread_id: nom}
def topic_thread(gid: int, kind: str):
    """(thread_id yoki None, qaysi tur sozlamasidan olingani)."""
    m = _topics.get(gid) or {}
    if kind in m:
        return (m[kind] or None), kind
    if kind in TASK_SUBKINDS and "tasks" in m:          # eski versiyadagi umumiy "Vazifa natijalari"
        return (m["tasks"] or None), "tasks"
    fb = TOPIC_KINDS.get(kind, ("", "", "main"))[2]
    if fb and fb in m:
        return (m[fb] or None), fb
    return None, None


async def load_group_kinds():
    _group_kind.clear()
    for r in await db.fetch("SELECT chat_id, kind FROM groups WHERE kind IS NOT NULL"):
        _group_kind[r["chat_id"]] = r["kind"]


async def load_topics():
    # eski versiyadagi yagona "Muhim xabarlar" mavzusi — "main" turiga
    await db.execute("INSERT INTO group_topics(group_id, kind, thread_id) SELECT chat_id, 'main', topic_id FROM groups "
                     "WHERE topic_id IS NOT NULL ON CONFLICT DO NOTHING")
    # oldingi versiyadagi "tasks" (vazifa natijalari) — 4 ta mayda turga bo'linadi; sertifikat endi sukut bo'yicha General
    for sub in TASK_SUBKINDS:
        await db.execute("INSERT INTO group_topics(group_id, kind, thread_id) SELECT group_id, ?, thread_id FROM group_topics "
                         "WHERE kind='tasks' ON CONFLICT DO NOTHING", sub)
    await db.execute("DELETE FROM group_topics WHERE kind='tasks'")
    _topics.clear()
    for r in await db.fetch("SELECT group_id, kind, thread_id FROM group_topics"):
        _topics.setdefault(r["group_id"], {})[r["kind"]] = r["thread_id"]
    _topic_names.clear()
    for r in await db.fetch("SELECT group_id, thread_id, name FROM topics_seen"):
        _topic_names.setdefault(r["group_id"], {})[r["thread_id"]] = r["name"]


async def set_topic(gid: int, thread_id, kind: str = "main"):
    """thread_id: None — sukut bo'yicha (sozlama o'chiriladi), 0 — General, >0 — mavzu."""
    if thread_id is None:
        await db.execute("DELETE FROM group_topics WHERE group_id=? AND kind=?", gid, kind)
        (_topics.get(gid) or {}).pop(kind, None)
    else:
        await db.execute("INSERT INTO group_topics(group_id, kind, thread_id) VALUES(?, ?, ?) "
                         "ON CONFLICT(group_id, kind) DO UPDATE SET thread_id=excluded.thread_id", gid, kind, thread_id)
        _topics.setdefault(gid, {})[kind] = thread_id
    if kind == "main":
        await db.execute("UPDATE groups SET topic_id=NULL WHERE chat_id=?", gid)


async def remember_topic(gid: int, thread_id: int, name=None):
    known = _topic_names.setdefault(gid, {})
    if thread_id in known and (not name or known[thread_id] == name):
        return
    name = (name or known.get(thread_id) or f"Mavzu #{thread_id}")[:64]
    await db.execute("INSERT INTO topics_seen(group_id, thread_id, name) VALUES(?, ?, ?) "
                     "ON CONFLICT(group_id, thread_id) DO UPDATE SET name=excluded.name", gid, thread_id, name)
    known[thread_id] = name


try:
    from aiogram.client.session.middlewares.base import BaseRequestMiddleware
except Exception:          # juda eski aiogram
    BaseRequestMiddleware = object


class TopicMiddleware(BaseRequestMiddleware):
    """Guruhga yuborilayotgan xabarga (mavzu ko'rsatilmagan va javob bo'lmasa) shu xabar turining mavzusini qo'shadi.
    Mavzu o'chirib yuborilgan bo'lsa — xabar yo'qolmaydi: umumiy chatga ketadi va sozlama tozalanadi."""
    async def __call__(self, make_request, bot, method):
        chat = getattr(method, "chat_id", None)
        used = None
        if (isinstance(chat, int) and chat < 0 and chat in _topics
                and "message_thread_id" in type(method).model_fields and getattr(method, "message_thread_id", None) is None
                and getattr(method, "reply_parameters", None) is None and getattr(method, "reply_to_message_id", None) is None):
            thread, used = topic_thread(chat, _send_kind.get())
            if thread:
                method.message_thread_id = thread
            else:
                used = None
        try:
            return await make_request(bot, method)
        except TelegramBadRequest as e:
            if used and "thread" in str(e).lower():
                logging.warning("%s guruhidagi mavzu topilmadi — umumiy chatga yuborildi", chat)
                method.message_thread_id = None
                try:
                    await set_topic(chat, None, used)
                except Exception:
                    (_topics.get(chat) or {}).pop(used, None)
                return await make_request(bot, method)
            raise


@router.message(F.chat.type.in_(GROUP_TYPES), F.text.func(lambda t: _topic_cmd(t) is not None))
async def cmd_topic(message: Message, bot: Bot):
    """Mavzu ichida: /vazifalar — vazifa natijalari, /davomat — davomat, /muhim — qolgan xabarlar shu mavzuga."""
    cmd_name, cmd_args = _topic_cmd(message.text)
    if not await db.get_group(message.chat.id):
        await message.reply("Bu guruh hali tasdiqlanmagan. Avval guruhda /ulash yozing — bosh koordinator tasdiqlaydi.")
        return
    await db.touch_group(message.chat.id, message.chat.title or "Guruh")
    if not await is_admin(message, bot):
        await message.reply("Bu buyruq faqat sinf koordinatori va bosh koordinator uchun.")
        return
    kinds = TOPIC_COMMANDS[cmd_name]
    title = ", ".join(TOPIC_KINDS[k][0] for k in kinds)
    arg = cmd_args.lower()
    if arg in ("o‘chirish", "o'chirish", "ochirish", "umumiy", "off"):
        for kind in kinds:
            await set_topic(message.chat.id, None, kind)
        await message.reply(f"{title}: endi sukut bo‘yicha yuboriladi.")
        return
    if not message.is_topic_message or not message.message_thread_id:
        await message.reply(f"Kerakli mavzuni oching va o‘sha yerda <code>/{cmd_name}</code> deb yozing — "
                            f"{title} shu mavzuga yuboriladi.\n"
                            "Barcha mavzularni ilovada ham tanlash mumkin: Sinf → 🧵 Mavzular.")
        return
    created = message.reply_to_message.forum_topic_created if message.reply_to_message else None
    await remember_topic(message.chat.id, message.message_thread_id, created.name if created else None)
    for kind in kinds:
        await set_topic(message.chat.id, message.message_thread_id, kind)
    await message.reply(f"✅ {title} endi shu mavzuga yuboriladi.")


# ---------------------------- Sinf ro'yxati va ota-onani bog'lash ----------------------------
# Koordinator o'quvchilar ro'yxatini kiritadi; ota-ona ro'yxatdan farzandini tanlaydi; koordinator tasdiqlaydi.
def link_keyboard(rid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"lr:ok:{rid}"),
        InlineKeyboardButton(text="❌ Rad etish", callback_data=f"lr:no:{rid}")]])


async def _link_request_row(rid: int):
    return await db.fetchrow(
        "SELECT r.*, c.name AS roster_name, g.title AS group_title FROM link_requests r "
        "LEFT JOIN children c ON c.id = r.child_id JOIN groups g ON g.chat_id = r.group_id WHERE r.id=?", rid)


async def notify_link_request(bot: Bot, rid: int):
    r = await _link_request_row(rid)
    if not r:
        return
    coord = await get_coordinator(r["group_id"])
    to = [coord["user_id"]] if coord else sorted(DIRECTOR_IDS)
    who = f'<a href="tg://user?id={r["user_id"]}">{esc(r["parent_name"] or "Ota-ona")}</a>'
    if r["child_id"]:
        text = f"👪 <b>Yangi so‘rov — {esc(r['group_title'])}</b>\n\n{who} o‘zini <b>{esc(r['roster_name'])}</b>ning ota-onasi deb belgiladi."
    else:
        text = (f"👪 <b>Yangi so‘rov — {esc(r['group_title'])}</b>\n\n{who} farzandini ro‘yxatda topmadi va shunday yozdi: "
                f"<b>{esc(r['child_name'])}</b>.\nTasdiqlasangiz, shu ism bilan ro‘yxatga qo‘shiladi. Ismni tuzatish uchun ilovadagi "
                "Sinf → O‘quvchilar ro‘yxati bo‘limidan foydalaning.")
    for uid in to:
        try:
            await bot.send_message(uid, text, reply_markup=link_keyboard(rid))
        except Exception as e:
            logging.info("Bog'lash so'rovi %s ga yetmadi: %s", uid, e)


async def decide_link(bot: Bot, rid: int, ok: bool, by: int, name: str = None, child_id=None) -> str:
    """So'rovni tasdiqlash/rad etish. Natija — qisqa izoh."""
    r = await _link_request_row(rid)
    if not r or r["status"] != "pending":
        raise ApiError("So‘rov topilmadi yoki allaqachon ko‘rib chiqilgan.", 404)
    stamp = now_local().strftime("%Y-%m-%d %H:%M")
    if not ok:
        await db.execute("UPDATE link_requests SET status='rejected', decided_by=?, decided_at=? WHERE id=?", by, stamp, rid)
        try:
            await bot.send_message(r["user_id"], f"❌ «{esc(r['group_title'])}» sinfi bo‘yicha so‘rovingiz rad etildi. "
                                   "Savol bo‘lsa, sinf koordinatoriga murojaat qiling.")
        except Exception:
            pass
        return "rad etildi"
    cid = child_id or r["child_id"]
    if cid:
        child = await db.fetchrow("SELECT * FROM children WHERE id=? AND group_id=?", cid, r["group_id"])
        if not child:
            raise ApiError("O‘quvchi ro‘yxatda topilmadi.", 404)
    else:
        nm = " ".join(str(name or r["child_name"] or "").split())
        if not 2 <= len(nm) <= 60:
            raise ApiError("O‘quvchining familiyasi va ismini yozing.")
        child = await db.add_child(0, r["group_id"], nm)
        cid = child["id"]
    if len(await db.child_parent_ids(cid)) >= MAX_PARENTS:
        raise ApiError(f"Bu o‘quvchiga {MAX_PARENTS} ta ota-ona bog‘langan. Avval birini olib tashlang.")
    await db.link_parent(cid, r["user_id"], by)
    await db.link_parent_group(r["user_id"], r["group_id"])
    await db.execute("UPDATE link_requests SET status='approved', decided_by=?, decided_at=?, child_id=? WHERE id=?",
                     by, stamp, cid, rid)
    try:
        kb = InlineKeyboardMarkup(inline_keyboard=[[app_button("✍️ Belgilash")]]) if BASE_URL else None
        await bot.send_message(r["user_id"], f"✅ Siz <b>{esc(child['name'])}</b> ({esc(r['group_title'])}) bilan bog‘landingiz. "
                               "Endi har kuni vazifalarni belgilashingiz mumkin.", reply_markup=kb)
    except Exception:
        pass
    return f"tasdiqlandi: {child['name']}"


@router.callback_query(F.data.startswith("lr:"))
async def cb_link(call: CallbackQuery, bot: Bot):
    try:
        _, act, rid = call.data.split(":")
        rid = int(rid)
    except ValueError:
        await call.answer()
        return
    r = await _link_request_row(rid)
    if not r:
        await call.answer("So‘rov topilmadi.", show_alert=True)
        return
    if not any(g["id"] == r["group_id"] for g in await teacher_groups(bot, call.from_user.id)):
        await call.answer("Buni faqat shu sinf koordinatori qila oladi.", show_alert=True)
        return
    try:
        res = await decide_link(bot, rid, act == "ok", call.from_user.id)
    except ApiError as e:
        await call.answer(str(e), show_alert=True)
        return
    await call.answer("Bajarildi")
    try:
        await call.message.edit_text(f"{call.message.html_text}\n\n<b>{'✅' if act == 'ok' else '❌'} {esc(res)}</b>")
    except Exception:
        pass


async def api_roster_get(request: web.Request):
    gid = await _teacher_group(request, request.query.get("group_id"))
    links: dict = {}
    for r in await db.fetch("SELECT cp.child_id, cp.user_id, u.name FROM child_parents cp JOIN children c ON c.id = cp.child_id "
                            "LEFT JOIN users u ON u.user_id = cp.user_id WHERE c.group_id=? ORDER BY cp.linked_at", gid):
        links.setdefault(r["child_id"], []).append({"id": r["user_id"], "name": r["name"] or "Ota-ona"})
    bdays = {r["id"]: r["birthday"] for r in await db.fetch("SELECT id, birthday FROM children WHERE group_id=?", gid)}
    kids = [{"id": c["id"], "name": c["name"], "parents": links.get(c["id"], []), "birthday": bdays.get(c["id"])}
            for c in await db.group_children(gid)]
    reqs = await db.fetch("SELECT r.id, r.user_id, r.parent_name, r.child_id, COALESCE(c.name, r.child_name) AS child_name, "
                          "r.child_id IS NULL AS is_new, r.created_at FROM link_requests r LEFT JOIN children c ON c.id = r.child_id "
                          "WHERE r.group_id=? AND r.status='pending' ORDER BY r.id", gid)
    for x in reqs:
        x["is_new"] = bool(x["is_new"])
    return web.json_response({"children": kids, "requests": reqs, "max_parents": MAX_PARENTS})


def _norm_name(s: str) -> str:
    t = " ".join(str(s or "").replace("ʻ", "‘").replace("'", "‘").replace("`", "‘").replace("’", "‘").split()).lower()
    return t.replace("ö", "o‘").replace("ğ", "g‘").replace("ş", "sh").replace("ç", "ch")      # yangi alifbo — hozirgisi bilan bir xil


async def api_roster_add(request: web.Request):
    body = await request.json()
    gid = await _teacher_group(request, body.get("group_id"))
    raw = body.get("names")
    lines = raw if isinstance(raw, list) else str(raw or "").splitlines()
    have = {_norm_name(c["name"]) for c in await db.group_children(gid)}
    added, skipped = [], []
    for ln in lines[:200]:
        nm = re.sub(r"^\s*\d+[.)]\s*", "", " ".join(str(ln).split()))   # "1. Aliyev Sardor" -> "Aliyev Sardor"
        if not nm:
            continue
        if not 2 <= len(nm) <= 60 or _norm_name(nm) in have:
            skipped.append(nm)
            continue
        await db.add_child(0, gid, nm)
        have.add(_norm_name(nm))
        added.append(nm)
    return web.json_response({"added": len(added), "skipped": skipped})


async def _roster_child(request, child_id) -> dict:
    child = await db.fetchrow("SELECT * FROM children WHERE id=?", _int(child_id))
    if not child:
        raise ApiError("O‘quvchi topilmadi.", 404)
    await _teacher_group(request, child["group_id"])
    return child


async def api_roster_update(request: web.Request):
    child = await _roster_child(request, request.match_info["child_id"])
    body = await request.json()
    if "name" in body:
        nm = " ".join(str(body["name"]).split())
        if not 2 <= len(nm) <= 60:
            raise ApiError("Familiya va ismni yozing (2–60 belgi).")
        await db.execute("UPDATE children SET name=? WHERE id=?", nm, child["id"])
    if "birthday" in body:
        await db.execute("UPDATE children SET birthday=? WHERE id=?", _parse_bday(body["birthday"]), child["id"])
    if body.get("group_id") not in (None, "") and int(body["group_id"]) != child["group_id"]:
        gid = await _teacher_group(request, body["group_id"])
        await db.execute("UPDATE reports SET message_chat=? WHERE child_id=? AND message_id IS NOT NULL AND message_chat IS NULL",
                         child["group_id"], child["id"])
        await db.execute("UPDATE children SET group_id=? WHERE id=?", gid, child["id"])
        for pid in await db.child_parent_ids(child["id"]):
            await db.link_parent_group(pid, gid)
    return web.json_response({"ok": True})


async def api_roster_delete(request: web.Request):
    child = await _roster_child(request, request.match_info["child_id"])
    await audit(request, "child_delete", "child", child["id"], child["name"], child["group_id"], await child_snapshot(child["id"]))
    await db.delete_child_full(child["id"])
    return web.json_response({"ok": True})


async def api_roster_unlink(request: web.Request):
    child = await _roster_child(request, request.match_info["child_id"])
    await db.unlink_parent(child["id"], _int(request.match_info["user_id"]))
    return web.json_response({"ok": True})


async def api_link_decide(request: web.Request):
    rid = _int(request.match_info["req_id"])
    r = await _link_request_row(rid)
    if not r:
        raise ApiError("So‘rov topilmadi.", 404)
    await _teacher_group(request, r["group_id"])
    body = await request.json()
    cid = body.get("child_id")
    res = await decide_link(request.app["bot"], rid, bool(body.get("ok")), request["user"].id,
                            name=body.get("name"), child_id=_int(cid) if cid not in (None, "") else None)
    return web.json_response({"ok": True, "result": res})


# ---------------------------- Davomat (faqat koordinator / direktor) ----------------------------
ATT_STATUS = {"present": "keldi", "excused": "sababli", "unexcused": "sababsiz"}


def _uz_long_date(iso: str) -> str:
    d = datetime.strptime(iso, "%Y-%m-%d").date()
    return f"{d.day}-{UZ_MONTHS_GEN[d.month]}, {WEEKDAYS_GEN[d.weekday()]}"


async def attendance_text(gid: int, day: str) -> str:
    g = await db.get_group(gid)
    kids = await db.group_children(gid)
    rows = {r["child_id"]: r for r in await db.fetch("SELECT * FROM attendance WHERE group_id=? AND day=?", gid, day)}
    absent = [(c["name"], rows[c["id"]]) for c in kids if c["id"] in rows and rows[c["id"]]["status"] != "present"]
    present = sum(1 for c in kids if c["id"] in rows and rows[c["id"]]["status"] == "present")
    exc = sum(1 for _, r in absent if r["status"] == "excused")
    lines = [f"📋 <b>Davomat — {esc(g['title'] if g else 'Sinf')}</b>", f"📅 {_uz_long_date(day)}", "",
             f"✅ Keldi: <b>{present}</b> / {len(kids)}"]
    if absent:
        lines += [f"❌ Kelmadi: <b>{len(absent)}</b> (sababli {exc}, sababsiz {len(absent) - exc})", "",
                  "<b>Kelmaganlar:</b>"]
        for i, (name, r) in enumerate(absent, 1):
            note = f" — {esc(r['note'])}" if r["note"] else ""
            lines.append(f"{i}. {esc(name)} — <i>{ATT_STATUS[r['status']]}</i>{note}")
    else:
        lines += ["", "🎉 Barcha o‘quvchilar darsda!"]
    return signed("\n".join(lines))


@as_kind("att")
async def publish_attendance(bot: Bot, gid: int, day: str) -> bool:
    """Guruhga davomat xabari: shu kun uchun avval yuborilgan bo'lsa — o'sha xabar yangilanadi."""
    text = await attendance_text(gid, day)
    prev = await db.fetchrow("SELECT message_id FROM attendance_msgs WHERE group_id=? AND day=?", gid, day)
    async with group_lock(gid):
        if prev and prev["message_id"]:
            try:
                await bot.edit_message_text(text, chat_id=gid, message_id=prev["message_id"])
                return True
            except TelegramBadRequest as e:
                if "not modified" in str(e).lower():
                    return True
            except Exception:
                pass
        msg = await bot.send_message(gid, text)
    await db.execute("INSERT INTO attendance_msgs(group_id, day, message_id) VALUES(?, ?, ?) "
                     "ON CONFLICT(group_id, day) DO UPDATE SET message_id=excluded.message_id", gid, day, msg.message_id)
    return True


async def api_attendance_get(request: web.Request):
    gid = await _teacher_group(request, request.query.get("group_id"))
    day = _admin_day(request.query.get("day") or today())
    rows = {r["child_id"]: r for r in await db.fetch("SELECT * FROM attendance WHERE group_id=? AND day=?", gid, day)}
    kids = [{"id": c["id"], "name": c["name"], "status": (rows.get(c["id"]) or {}).get("status"),
             "note": (rows.get(c["id"]) or {}).get("note") or ""} for c in await db.group_children(gid)]
    sent = bool(await db.fetchrow("SELECT 1 AS x FROM attendance_msgs WHERE group_id=? AND day=?", gid, day))
    d = datetime.strptime(day, "%Y-%m-%d").date()
    start, end = d.replace(day=1).isoformat(), f"{d.year:04d}-{d.month:02d}-31"
    month: dict = {}
    for r in await db.fetch("SELECT a.child_id, a.status, c.name FROM attendance a JOIN children c ON c.id = a.child_id "
                            "WHERE a.group_id=? AND a.day BETWEEN ? AND ?", gid, start, end):
        m = month.setdefault(r["child_id"], {"name": r["name"], "excused": 0, "unexcused": 0, "present": 0})
        m[r["status"]] += 1
    marked_days = (await db.fetchrow("SELECT COUNT(DISTINCT day) AS n FROM attendance WHERE group_id=? AND day BETWEEN ? AND ?",
                                     gid, start, end))["n"]
    summary = sorted((v for v in month.values() if v["excused"] or v["unexcused"]),
                     key=lambda v: (-(v["excused"] + v["unexcused"]), v["name"]))
    off = att_off(day)
    return web.json_response({"day": day, "today": today(), "children": kids, "marked": bool(rows), "sent": sent,
                              "off": (f"{off} — dam olish kuni" if off and datetime.strptime(day, "%Y-%m-%d").weekday() >= ATT_WEEKDAYS else off),
                              "last_school_day": _last_school_day(day),
                              "month": {"label": f"{MONTHS[d.month]} {d.year}", "days": marked_days, "absent": summary},
                              "min_day": (now_local().date() - timedelta(days=ADMIN_EDIT_DAYS)).isoformat()})


def _last_school_day(day: str) -> str:
    """Shu kundan oldingi (yoki o'zi) oxirgi davomat olinadigan kun."""
    d = datetime.strptime(day, "%Y-%m-%d").date()
    for _ in range(30):
        if not att_off(d):
            return d.isoformat()
        d -= timedelta(days=1)
    return day


async def api_attendance_save(request: web.Request):
    body = await request.json()
    gid = await _teacher_group(request, body.get("group_id"))
    day = _admin_day(str(body.get("day") or today()))
    if att_off(day):
        raise ApiError(f"{_uz_day(datetime.strptime(day, '%Y-%m-%d').date())} — dam olish kuni, davomat olinmaydi.")
    kids = {c["id"]: c for c in await db.group_children(gid)}
    items = body.get("items") or []
    if not isinstance(items, list) or not items:
        raise ApiError("Ro‘yxat bo‘sh.")
    clean = []
    for it in items:
        cid = _int(it.get("child_id"), "o‘quvchi")
        if cid not in kids:
            raise ApiError("O‘quvchi bu sinfda topilmadi.", 404)
        st = it.get("status")
        if st not in ATT_STATUS:
            raise ApiError(f"{kids[cid]['name']}: kelmagan bo‘lsa — «sababli» yoki «sababsiz»ni tanlang.")
        note = " ".join(str(it.get("note") or "").split())[:200] if st != "present" else ""
        clean.append((cid, st, note))
    stamp = now_local().isoformat(timespec="seconds")
    uid = request["user"].id
    for cid, st, note in clean:
        await db.execute(
            "INSERT INTO attendance(child_id, day, group_id, status, note, marked_by, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(child_id, day) DO UPDATE SET group_id=excluded.group_id, status=excluded.status, note=excluded.note, "
            "marked_by=excluded.marked_by, updated_at=excluded.updated_at", cid, day, gid, st, note or None, uid, stamp)
    sent = False
    if body.get("send", True):
        try:
            sent = await publish_attendance(request.app["bot"], gid, day)
        except Exception:
            logging.exception("Davomatni %s guruhga yuborib bo'lmadi", gid)
            raise ApiError("Saqlandi, lekin guruhga yuborib bo‘lmadi. Bot guruhda admin ekanini tekshiring.", 502)
    absent = sum(1 for _, st, _ in clean if st != "present")
    return web.json_response({"ok": True, "sent": sent, "present": len(clean) - absent, "absent": absent})


# ---------------------------- Sinf koordinatorlari ----------------------------
# Har bir guruhda ma'lumotlarni faqat BITTA koordinator tahrirlaydi; uni direktor tayinlaydi. Direktor hammasini tahrirlaydi.
async def get_coordinator(gid: int):
    return await db.fetchrow("SELECT * FROM coordinators WHERE group_id=?", gid)


async def set_coordinator(bot: Bot, gid: int, user_id, name: str, by: int):
    """user_id=None — koordinatorni olib tashlash."""
    _rating_cache.clear()
    if user_id is None:
        await db.execute("DELETE FROM coordinators WHERE group_id=?", gid)
        return
    name = (name or "").strip()[:80] or "Koordinator"
    await db.execute(
        "INSERT INTO coordinators(group_id, user_id, name, assigned_at, assigned_by) VALUES(?, ?, ?, ?, ?) "
        "ON CONFLICT(group_id) DO UPDATE SET user_id=excluded.user_id, name=excluded.name, "
        "assigned_at=excluded.assigned_at, assigned_by=excluded.assigned_by",
        gid, user_id, name, now_local().isoformat(timespec="seconds"), by)
    g = await db.get_group(gid)
    title = g["title"] if g else "Sinf"
    try:
        await bot.send_message(gid, signed(f'👤 <b>{esc(title)}</b> koordinatori: <a href="tg://user?id={user_id}">{esc(name)}</a>\n'
                                           "Bot ma’lumotlarini shu guruhda u tahrirlaydi."), disable_notification=True)
    except Exception as e:
        logging.info("Koordinator e'loni %s ga yetmadi: %s", gid, e)
    try:
        kb = InlineKeyboardMarkup(inline_keyboard=[[app_button()]]) if BASE_URL else None
        await bot.send_message(user_id, f"🎉 Siz <b>{esc(title)}</b> guruhining koordinatori etib tayinlandingiz.\n\n"
                               f"Ilovada «Sinf» bo‘limi ochildi: natijalarni tuzatish, {WEEKLY_PHRASE} baholari, dars jadvali, "
                               "uy vazifasi va e’lonlar endi sizda.", reply_markup=kb)
    except Exception as e:      # odam botga hali /start yozmagan bo'lishi mumkin
        logging.info("Koordinatorga shaxsiy xabar yetmadi: %s", e)


async def api_groups_pending(request: web.Request):
    _require_director(request)
    rows = await db.fetch("SELECT g.chat_id, g.title, g.requested_at, g.requested_by, u.name FROM groups g "
                          "LEFT JOIN users u ON u.user_id = g.requested_by WHERE g.status='pending' ORDER BY g.requested_at", )
    return web.json_response({"items": [{"group_id": r["chat_id"], "title": r["title"], "requested_at": r["requested_at"],
                                         "by": r["name"], "coord_like": looks_coord_group(r["title"])} for r in rows]})


async def api_coordgroup(request: web.Request):
    """Bosh koordinator: koordinatorlar guruhi holati (qaysi koordinatorlar guruhda yo'q) va uzish."""
    _require_director(request)
    bot = request.app["bot"]
    if request.method == "POST":
        body = await request.json()
        if body.get("unlink"):
            await db.execute("DELETE FROM settings WHERE key='coord_group'")
            await audit(request, "cgroup_unlink", "cgroup", None, "Koordinatorlar guruhi uzildi", None)
            return web.json_response({"ok": True})
        raise ApiError("Noma’lum amal.")
    gid = await coord_group_id()
    if not gid:
        return web.json_response({"group": None})
    r_ = await db.fetchrow("SELECT value FROM settings WHERE key='coord_group'")
    title = (json.loads(r_["value"]).get("title") or "") if r_ else ""
    members = None
    try:
        members = await bot.get_chat_member_count(gid)
    except Exception:
        pass
    missing, alive = [], True
    for p_ in await coord_people():
        try:
            m = await bot.get_chat_member(gid, p_["id"])
            if getattr(m, "status", "member") in ("left", "kicked"):
                missing.append(p_["name"])
        except Exception as e:
            if "chat not found" in str(e).lower() or "kicked" in str(e).lower():
                alive = False
                break
            missing.append(p_["name"])
    return web.json_response({"group": {"id": gid, "title": title, "members": members, "missing": sorted(missing, key=str.lower), "alive": alive}})


async def api_groups_decide(request: web.Request):
    _require_director(request)
    body = await request.json()
    res = await decide_group(request.app["bot"], _int(request.match_info["gid"]), bool(body.get("ok")),
                             str(body.get("kind") or "main"))
    return web.json_response({"ok": True, "result": res})


async def api_groups_kind(request: web.Request):
    """Direktor: tasdiqlangan guruh turini keyin o'zgartirish (xato tanlangan bo'lsa)."""
    _require_director(request)
    gid = _int(request.match_info["gid"])
    if not await db.get_group(gid):
        raise ApiError("Guruh topilmadi.", 404)
    kind = str((await request.json()).get("kind"))
    if kind not in GROUP_KINDS:
        raise ApiError("Tur noto‘g‘ri.")
    await db.set_group_kind(gid, kind)
    return web.json_response({"ok": True, "kind": kind})


async def api_class_overview(request: web.Request):
    """Koordinatorning sinflari: bugun nechta o'quvchi topshirgani (sinf tanlagich ro'yxati uchun)."""
    groups = await view_groups(request.app["bot"], request["user"].id)
    ids = [g["id"] for g in groups]
    total, done = {}, {}
    if ids:
        marks = ",".join("?" * len(ids))
        for r in await db.fetch(f"SELECT group_id, COUNT(*) AS n FROM children WHERE group_id IN ({marks}) GROUP BY group_id", *ids):
            total[r["group_id"]] = r["n"]
        for r in await db.fetch(f"SELECT c.group_id, COUNT(*) AS n FROM reports r JOIN children c ON c.id = r.child_id "
                                f"WHERE c.group_id IN ({marks}) AND r.day=? AND r.submitted_at IS NOT NULL GROUP BY c.group_id",
                                *ids, today()):
            done[r["group_id"]] = r["n"]
    return web.json_response({"items": [{"id": g["id"], "title": g["title"], "kind": gkind(g["id"]),
                                         "total": total.get(g["id"], 0), "submitted": done.get(g["id"], 0)} for g in groups]})


async def bot_status_in(bot: Bot, gid: int) -> dict:
    """Bot shu guruhda nimalarni qila oladi: barcha xabarlarni ko'radimi (admin yoki privacy o'chiq),
    mavzularni yarata oladimi, guruhda mavzular yoqilganmi."""
    out = {"forum": None, "admin": None, "manage_topics": None, "sees_all": None}
    try:
        me = await bot.me()
        out["sees_all"] = bool(getattr(me, "can_read_all_group_messages", False))
        m = await bot.get_chat_member(gid, me.id)
        out["admin"] = m.status in ("administrator", "creator")
        out["manage_topics"] = bool(m.status == "creator" or getattr(m, "can_manage_topics", False))
        out["sees_all"] = out["sees_all"] or out["admin"]
        chat = await bot.get_chat(gid)
        out["forum"] = bool(getattr(chat, "is_forum", False))
    except Exception as e:
        logging.info("Bot holatini %s da tekshirib bo'lmadi: %s", gid, e)
    return out


async def api_topics_get(request: web.Request):
    gid = await _teacher_group(request, request.query.get("group_id"))
    cur = _topics.get(gid) or {}
    names = _topic_names.get(gid) or {}
    return web.json_response({
        "kinds": [{"key": k, "title": t, "desc": d, "thread": cur.get(k), "def": fb} for k, (t, d, fb) in TOPIC_KINDS.items()],
        "topics": [{"id": tid, "name": n} for tid, n in sorted(names.items(), key=lambda x: x[1].lower())],
        "bot": await bot_status_in(request.app["bot"], gid), "auto": [n for n, _k in AUTO_TOPICS]})


# Bot o'zi yaratadigan mavzular: nomi va unga yuboriladigan xabar turlari ("Qolgan xabarlar" General'da qoladi)
AUTO_TOPICS = (("📊 Vazifalar", TASK_SUBKINDS), ("📋 Davomat", ("att",)), ("🏅 Sertifikatlar", ("cert",)), ("🟢 Dars jarayoni", ("live",)))


def _tname(n: str) -> str:
    return re.sub(r"[^\w]+", " ", (n or "").lower()).strip()


async def create_topics(bot: Bot, gid: int) -> dict:
    """Kerakli mavzularni yaratadi va bog'laydi. Shu nomli mavzu bor bo'lsa — o'shani ishlatadi;
    xabar turi allaqachon boshqa mavzuga bog'langan bo'lsa — tegmaydi."""
    st = await bot_status_in(bot, gid)
    if st["forum"] is False:
        return {"ok": False, "error": "Guruhda «Mavzular» (Topics) yoqilmagan."}
    if not st["manage_topics"]:
        return {"ok": False, "error": "Botda «Mavzularni boshqarish» huquqi yo‘q."}
    cur = _topics.get(gid) or {}
    known = {_tname(n): tid for tid, n in (_topic_names.get(gid) or {}).items()}
    made, reused, kept = [], [], []
    for name, kinds in AUTO_TOPICS:
        if all(cur.get(k) for k in kinds):           # hammasi allaqachon biror mavzuga bog'langan
            kept.append(name)
            continue
        tid = known.get(_tname(name))
        if tid:
            reused.append(name)
        else:
            try:
                t = await bot.create_forum_topic(gid, name)
            except TelegramBadRequest as e:
                return {"ok": False, "error": f"Mavzu yaratib bo‘lmadi: {e.message}", "made": made}
            tid = t.message_thread_id
            await remember_topic(gid, tid, name)
            made.append(name)
        for k in kinds:
            if not cur.get(k):
                await set_topic(gid, tid, k)
    return {"ok": True, "made": made, "reused": reused, "kept": kept}


async def api_topics_create(request: web.Request):
    """{group_id} — bitta sinf (koordinator ham); {all: true} — barcha guruhlar (faqat bosh koordinator)."""
    body = await request.json()
    bot = request.app["bot"]
    if body.get("all"):
        if not is_director(request["user"].id):
            raise ApiError("Barcha guruhlarda faqat bosh koordinator yarata oladi.", 403)
        out = []
        for g in sorted(await db.all_groups(), key=lambda g: title_key(g["title"])):
            r = await create_topics(bot, g["chat_id"])
            out.append({"title": g["title"], **r})
            await asyncio.sleep(0.3)
        return web.json_response({"items": out})
    gid = await _teacher_group(request, body.get("group_id"))
    r = await create_topics(bot, gid)
    if not r["ok"]:
        raise ApiError(r["error"] + " Guruh sozlamalari → Administratorlar → botni tanlang va «Mavzularni boshqarish»ni yoqing.", 400)
    return web.json_response(r)


async def api_topics_set(request: web.Request):
    body = await request.json()
    gid = await _teacher_group(request, body.get("group_id"))
    kind = str(body.get("kind"))
    if kind not in TOPIC_KINDS:
        raise ApiError("Xabar turi noto‘g‘ri.")
    thread = body.get("thread")
    if thread not in (None, ""):
        thread = _int(thread, "mavzu")
        if thread and thread not in (_topic_names.get(gid) or {}):
            raise ApiError("Bu mavzu topilmadi. Mavzu ichida biror xabar yozing va qayta urinib ko‘ring.", 404)
    else:
        thread = None
    title = TOPIC_KINDS[kind][0]
    if thread:             # mavzu haqiqatan borligini tekshiramiz va guruhga qisqa xabar beramiz
        try:
            await request.app["bot"].send_message(gid, f"✅ {title} endi shu mavzuga yuboriladi.",
                                                  message_thread_id=thread, disable_notification=True)
        except TelegramBadRequest as e:
            if "thread" in str(e).lower():
                await db.execute("DELETE FROM topics_seen WHERE group_id=? AND thread_id=?", gid, thread)
                (_topic_names.get(gid) or {}).pop(thread, None)
                raise ApiError("Bu mavzu guruhda yo‘q (o‘chirilgan bo‘lishi mumkin).", 404)
            raise ApiError("Mavzuga yozib bo‘lmadi. Bot guruhda admin ekanini tekshiring.", 502)
    await set_topic(gid, thread, kind)
    return web.json_response({"ok": True, "kind": kind, "thread": thread})


async def api_viewers_get(request: web.Request):
    _require_director(request)
    names = {r["user_id"]: r["name"] for r in await db.fetch("SELECT user_id, name FROM users")} if VIEWERS else {}
    return web.json_response({"items": [{"id": k, "name": v["name"] or names.get(k) or f"ID {k}", "role": v["role"]}
                                         for k, v in VIEWERS.items()]})


async def api_viewers_set(request: web.Request):
    """Faqat bosh koordinator: faqat ko'radigan odam qo'shish / o'zgartirish / olib tashlash (Telegram ID bilan, /myid).
    role — ixtiyoriy nom (masalan "Metodist", "Direktor"): ilovadagi rol tugmasida shu nom chiqadi."""
    if not is_director(request["user"].id):
        raise ApiError("Bu ro‘yxatni faqat bosh koordinator o‘zgartira oladi.", 403)
    body = await request.json()
    uid = _int(body.get("id"), "Telegram ID")
    if body.get("remove"):
        VIEWERS.pop(uid, None)
    else:
        if is_director(uid):
            raise ApiError("Bu odam allaqachon bosh koordinator.")
        name = " ".join(str(body.get("name") or "").split())[:60]
        role = " ".join(str(body.get("role") or "").split())[:24]
        if not name:
            row = await db.fetchrow("SELECT name FROM users WHERE user_id=?", uid)
            name = row["name"] if row else ""
        is_new = uid not in VIEWERS
        VIEWERS[uid] = {"name": name, "role": role}
        if is_new:
            try:
                kb = InlineKeyboardMarkup(inline_keyboard=[[app_button()]]) if BASE_URL else None
                who = f"<b>{esc(role)}</b> sifatida" if role else "faqat ko‘rish huquqi bilan"
                await request.app["bot"].send_message(uid, f"👁 Siz maktab botiga {who} qo‘shildingiz: barcha sinflar, natijalar, "
                                                      "davomat va hisobotlarni ko‘ra olasiz (o‘zgartirish huquqisiz).", reply_markup=kb)
            except Exception as e:
                logging.info("Faqat ko'radigan odamga xabar yetmadi: %s", e)
    await save_viewers()
    return web.json_response({"ok": True})


# ---------------------------- Tug'ilgan kunlar ----------------------------
# Bolaning tug'ilgan kunini koordinator ro'yxatda kiritadi; koordinatorlarnikini — bosh koordinator (Lavozim).
# Har kuni BIRTHDAY_HOUR da: bugun (va ertaga) tug'ilgan kuni bor bolalar — shu sinf koordinatoriga shaxsan;
# koordinatorlarniki — bosh koordinator(lar)ga shaxsan. Guruhga hech narsa yuborilmaydi.
def _parse_bday(v):
    v = str(v or "").strip()
    if not v:
        return None
    try:
        d = datetime.strptime(v[:10], "%Y-%m-%d").date()
    except ValueError:
        raise ApiError("Tug‘ilgan sanani to‘g‘ri tanlang.")
    t = now_local().date()
    if d > t or d.year < t.year - 80:
        raise ApiError("Tug‘ilgan sana noto‘g‘ri.")
    return d.isoformat()


def _bday_on(iso: str, d) -> bool:
    """29-fevral — kabisa bo'lmagan yilda 28-fevralda nishonlanadi."""
    try:
        b = datetime.strptime(str(iso)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return False
    if (b.month, b.day) == (2, 29) and not calendar.isleap(d.year):
        return (d.month, d.day) == (2, 28)
    return (b.month, b.day) == (d.month, d.day)


def _age(iso: str, d) -> int:
    b = datetime.strptime(str(iso)[:10], "%Y-%m-%d").date()
    return d.year - b.year - ((d.month, d.day) < (b.month, b.day))


def _bday_label(iso: str) -> str:
    b = datetime.strptime(str(iso)[:10], "%Y-%m-%d").date()
    return f"{b.day}-{UZ_MONTHS_GEN[b.month]}"


async def birthdays_in(group_ids: list, start, days: int = 1) -> list:
    """Shu sinflardagi bolalar, tug'ilgan kuni [start, start+days) oralig'ida: [{"id", "name", "group_id", "age", "when"}]."""
    if not group_ids:
        return []
    marks = ",".join("?" * len(group_ids))
    rows = await db.fetch(f"SELECT id, name, group_id, birthday FROM children WHERE birthday IS NOT NULL AND group_id IN ({marks})",
                          *group_ids)
    out = []
    for i in range(days):
        d = start + timedelta(days=i)
        for r in rows:
            if _bday_on(r["birthday"], d):
                out.append({"id": r["id"], "name": r["name"], "group_id": r["group_id"], "age": _age(r["birthday"], d),
                            "when": i, "date": d.isoformat()})
    return sorted(out, key=lambda x: (x["when"], x["name"]))


def _bday_lines(items: list) -> list:
    return [f"• <b>{esc(x['name'])}</b> — {x['age']} yosh" for x in items]


async def send_birthdays(bot: Bot, today_d):
    day = today_d.isoformat()
    tomorrow = today_d + timedelta(days=1)
    already = await db.jobs_done_set("bday", day)
    groups = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    coords = {r["group_id"]: r for r in await db.fetch("SELECT group_id, user_id, name FROM coordinators") if r["group_id"] in groups}
    kb = InlineKeyboardMarkup(inline_keyboard=[[app_button()]]) if BASE_URL else None
    # 1) bolalar — koordinatorga
    items = await birthdays_in(list(coords), today_d, 2)
    for gid, c in coords.items():
        if gid in already:
            continue
        today_ = [x for x in items if x["group_id"] == gid and x["when"] == 0]
        tom_ = [x for x in items if x["group_id"] == gid and x["when"] == 1]
        if today_ or tom_:
            lines = [f"🎂 <b>Tug‘ilgan kunlar — {esc(groups[gid])}</b>", ""]
            if today_:
                lines += ["<b>Bugun:</b>", *_bday_lines(today_)]
            if tom_:
                lines += ([""] if today_ else []) + [f"<b>Ertaga ({_uz_day(tomorrow)}):</b>", *_bday_lines(tom_)]
            lines += ["", "Tabriklashni unutmang! 🎉"]
            try:
                await bot.send_message(c["user_id"], "\n".join(lines), reply_markup=kb)
            except Exception as e:
                logging.info("Tug'ilgan kun xabari %s ga yetmadi: %s", c["user_id"], e)
            await asyncio.sleep(0.05)
        await db.mark_job("bday", gid, day)
    # 2) koordinatorlar — bosh koordinator(lar)ga
    if DIRECTOR_IDS and 0 not in already:
        bd = {r["user_id"]: r["birthday"] for r in await db.fetch("SELECT user_id, birthday FROM staff_birthdays")}
        people: dict = {}
        for gid, c in coords.items():
            if c["user_id"] in bd:
                p = people.setdefault(c["user_id"], {"name": c["name"] or "Koordinator", "groups": [], "bd": bd[c["user_id"]]})
                p["groups"].append(groups[gid])
        lines_t, lines_m = [], []
        for uid, p in sorted(people.items(), key=lambda x: x[1]["name"]):
            ln = f'• <a href="tg://user?id={uid}">{esc(p["name"])}</a> — {", ".join(esc(t) for t in sorted(p["groups"], key=title_key))}'
            if _bday_on(p["bd"], today_d):
                lines_t.append(ln)
            elif _bday_on(p["bd"], tomorrow):
                lines_m.append(ln)
        if lines_t or lines_m:
            lines = ["🎂 <b>Koordinatorlarning tug‘ilgan kuni</b>", ""]
            if lines_t:
                lines += ["<b>Bugun:</b>", *lines_t]
            if lines_m:
                lines += ([""] if lines_t else []) + [f"<b>Ertaga ({_uz_day(tomorrow)}):</b>", *lines_m]
            for did in sorted(DIRECTOR_IDS):
                try:
                    await bot.send_message(did, "\n".join(lines))
                except Exception as e:
                    logging.info("Koordinator tug'ilgan kuni xabari %s ga yetmadi: %s", did, e)
        await db.mark_job("bday", 0, day)


# ---------------------------- Tug'ilgan kunlar va muhim sanalar ----------------------------
# Har yili takrorlanadigan umumiy sanalar (oy, kun, nomi). Maktab o'z sanalarini qo'shadi (key_dates).
NATIONAL_DATES = [
    (1, 14, "Vatan himoyachilari kuni"), (2, 9, "Alisher Navoiy tavallud kuni"), (2, 14, "Zahiriddin Muhammad Bobur tavallud kuni"),
    (3, 8, "Xalqaro xotin-qizlar kuni"), (3, 21, "Navro‘z bayrami"), (4, 9, "Amir Temur tavallud kuni"),
    (5, 9, "Xotira va qadrlash kuni"), (6, 1, "Xalqaro bolalarni himoya qilish kuni"), (8, 31, "Qatag‘on qurbonlarini yod etish kuni"),
    (9, 1, "Mustaqillik kuni · Bilimlar kuni"), (10, 1, "O‘qituvchi va murabbiylar kuni"), (10, 21, "O‘zbek tili bayrami kuni"),
    (11, 18, "Davlat bayrog‘i qabul qilingan kun"), (12, 8, "Konstitutsiya kuni")]


def _next_on(month: int, day: int, t) -> "date":
    """Shu oy-kunning bugundan boshlab eng yaqin sanasi (29-fevral kabisa bo'lmagan yilda 28-fevral)."""
    for y in (t.year, t.year + 1):
        dd = 28 if (month, day) == (2, 29) and not calendar.isleap(y) else day
        d = datetime(y, month, dd).date()
        if d >= t:
            return d
    return d


def _parse_keyday(v) -> str:
    """'YYYY-MM-DD' — bir martalik, 'MM-DD' — har yili."""
    v = str(v or "").strip()
    for fmt, out in (("%Y-%m-%d", "%Y-%m-%d"), ("%m-%d", "%m-%d")):
        try:
            d = datetime.strptime(v if fmt != "%m-%d" else "2000-" + v, "%Y-%m-%d" if fmt == "%m-%d" else fmt)
            return d.strftime(out)
        except ValueError:
            continue
    raise ApiError("Sanani tanlang.")


async def _dates_scope(request):
    """(gids | None — butun maktab, can_add_school, editable_gids)"""
    uid = request["user"].id
    editable = {g["id"] for g in await teacher_groups(request.app["bot"], uid)}
    q = request.query.get("group_id")
    if q not in (None, "", "all"):
        gid = _int(q, "sinf")
        if gid not in editable | {g["id"] for g in await view_groups(request.app["bot"], uid)}:
            raise ApiError("Bu sinf sanalarini ko‘rish uchun huquq yo‘q.", 403)
        return [gid], editable
    if not (is_director(uid) or is_viewer(uid)):
        raise ApiError("Sinfni tanlang.", 400)
    return None, editable


async def api_dates_get(request: web.Request):
    uid = request["user"].id
    gids, editable = await _dates_scope(request)
    t = now_local().date()
    titles = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    all_g = list(titles) if gids is None else gids
    items, missing = [], []
    if all_g:
        marks = ",".join("?" * len(all_g))
        for r in await db.fetch(f"SELECT id, name, group_id, birthday FROM children WHERE group_id IN ({marks}) ORDER BY name", *all_g):
            if not r["birthday"]:
                missing.append({"id": r["id"], "name": r["name"], "group": titles.get(r["group_id"], "")})
                continue
            try:
                b = datetime.strptime(str(r["birthday"])[:10], "%Y-%m-%d").date()
            except ValueError:
                continue
            d = _next_on(b.month, b.day, t)
            items.append({"kind": "child", "id": r["id"], "title": r["name"], "date": d.isoformat(), "when": (d - t).days,
                          "age": d.year - b.year, "group": titles.get(r["group_id"], ""), "group_id": r["group_id"]})
        # koordinatorlarning tug'ilgan kuni — faqat bosh koordinatorga (sovg'a kutilmagan bo'lishi uchun)
        # koordinatorlarning tug'ilgan kuni — faqat bosh koordinatorga (o'z rejimida; «Koordinator» rejimida ko'rinmaydi)
        coords = await db.fetch(f"SELECT group_id, user_id, name FROM coordinators WHERE group_id IN ({marks})", *all_g) if is_director(uid) and not _as_coord(request) else []
        staff_bd = {r["user_id"]: r["birthday"] for r in await db.fetch("SELECT user_id, birthday FROM staff_birthdays")}
        seen = set()
        for c in coords:
            bd = staff_bd.get(c["user_id"])
            if not bd or c["user_id"] in seen:
                continue
            seen.add(c["user_id"])
            b = datetime.strptime(str(bd)[:10], "%Y-%m-%d").date()
            d = _next_on(b.month, b.day, t)
            items.append({"kind": "staff", "id": c["user_id"], "title": NAMES.get(c["user_id"]) or c["name"] or "Koordinator",
                          "date": d.isoformat(), "when": (d - t).days, "group": titles.get(c["group_id"], "")})
    for m, dd, title in NATIONAL_DATES:
        d = _next_on(m, dd, t)
        items.append({"kind": "national", "title": title, "date": d.isoformat(), "when": (d - t).days})
    rows = await db.fetch("SELECT * FROM key_dates" + ("" if gids is None else
                          f" WHERE group_id IS NULL OR group_id IN ({','.join('?' * len(gids))})"), *([] if gids is None else gids))
    for r in rows:
        if len(r["day"]) == 5:
            mm, dd = map(int, r["day"].split("-")); d = _next_on(mm, dd, t); yearly = True
        else:
            d = datetime.strptime(r["day"], "%Y-%m-%d").date(); yearly = False
            if d < t:
                continue
        items.append({"kind": "date", "id": r["id"], "title": r["title"], "date": d.isoformat(), "when": (d - t).days, "yearly": yearly,
                      "group": titles.get(r["group_id"], "") if r["group_id"] is not None else "Butun maktab",
                      "can_edit": is_director(uid) or (r["group_id"] is not None and r["group_id"] in editable)})
    for h in _holiday_ranges(t.isoformat()):
        d = datetime.strptime(h["from"], "%Y-%m-%d").date()
        if d >= t:
            items.append({"kind": "holiday", "title": h["title"], "date": h["from"], "to": h["to"], "days": h["days"], "when": (d - t).days})
    order = {"child": 0, "staff": 1, "date": 2, "holiday": 3, "national": 4}
    items.sort(key=lambda x: (x["when"], order[x["kind"]], x["title"]))
    can_add = is_director(uid) or bool(gids and gids[0] in editable)
    return web.json_response({"items": items, "missing": missing, "today": t.isoformat(), "can_add": can_add,
                              "can_school": is_director(uid), "can_bday": bool(gids and gids[0] in editable) or is_director(uid)})


async def api_dates_save(request: web.Request):
    """{title, day: 'YYYY-MM-DD' | 'MM-DD' (har yili), group_id | null} yoki {id, delete: true}"""
    uid = request["user"].id
    body = await request.json()
    editable = {g["id"] for g in await teacher_groups(request.app["bot"], uid)}
    if body.get("id"):
        r = await db.fetchrow("SELECT * FROM key_dates WHERE id=?", _int(body["id"]))
        if not r:
            raise ApiError("Sana topilmadi.", 404)
        if not (is_director(uid) or (r["group_id"] is not None and r["group_id"] in editable)):
            raise ApiError("Bu sanani o‘zgartira olmaysiz.", 403)
        if body.get("delete"):
            await db.execute("DELETE FROM key_dates WHERE id=?", r["id"])
            return web.json_response({"ok": True})
    gid = body.get("group_id")
    gid = None if gid in (None, "", "all") else _int(gid, "sinf")
    if gid is None and not is_director(uid):
        raise ApiError("Butun maktab uchun sanani faqat bosh koordinator kiritadi.", 403)
    if gid is not None and not (is_director(uid) or gid in editable):
        raise ApiError("Faqat o‘z sinfingiz uchun sana kiritasiz.", 403)
    title = " ".join(str(body.get("title") or "").split())[:120]
    if len(title) < 3:
        raise ApiError("Sana nomini yozing.")
    day = _parse_keyday(body.get("day"))
    if body.get("id"):
        await db.execute("UPDATE key_dates SET group_id=?, day=?, title=? WHERE id=?", gid, day, title, _int(body["id"]))
        return web.json_response({"ok": True, "id": _int(body["id"])})
    row = await db.insert_returning("INSERT INTO key_dates(group_id, day, title, created_by, created_at) VALUES(?, ?, ?, ?, ?) RETURNING id",
                                    gid, day, title, uid, now_local().strftime("%Y-%m-%d %H:%M"))
    return web.json_response({"ok": True, "id": row["id"]})


async def api_staff_birthday(request: web.Request):
    """Bosh koordinator: koordinatorning tug'ilgan sanasi ({user_id, birthday: "YYYY-MM-DD" yoki ""})."""
    if not is_director(request["user"].id):
        raise ApiError("Koordinatorlar sanasini faqat bosh koordinator kiritadi.", 403)
    body = await request.json()
    uid = _int(body.get("user_id"), "koordinator")
    bd = _parse_bday(body.get("birthday"))
    if bd:
        await db.execute("INSERT INTO staff_birthdays(user_id, birthday) VALUES(?, ?) "
                         "ON CONFLICT(user_id) DO UPDATE SET birthday=excluded.birthday", uid, bd)
    else:
        await db.execute("DELETE FROM staff_birthdays WHERE user_id=?", uid)
    return web.json_response({"ok": True, "birthday": bd})


# ---------------------------- Insho mavzulari (hamma ko'radi) ----------------------------
# Bosh koordinator butun maktab uchun (group_id NULL) yoki istalgan sinf uchun, koordinator — o'z sinflari uchun kiritadi.
# Ota-ona farzandining sinfi uchun (va maktab bo'yicha umumiy) mavzularni ko'radi. 0-sinflarda insho yo'q.
def _essay_out(r: dict, titles: dict, uid: int, editable: set) -> dict:
    w = datetime.strptime(r["week"], "%Y-%m-%d").date()
    cur = week_start(now_local().date())
    return {"id": r["id"], "group_id": r["group_id"],
            "group_title": titles.get(r["group_id"], "Sinf") if r["group_id"] else "Butun maktab",
            "week": r["week"], "week_label": f"{_uz_day(w)} – {_uz_day(w + timedelta(days=6))}",
            "when": "current" if w == cur else ("next" if w > cur else "past"),
            "title": r["title"], "note": r["note"] or "", "author": r["author"] or "",
            "can_edit": is_director(uid) or (r["group_id"] is not None and r["group_id"] in editable)}


async def api_essays_get(request: web.Request):
    uid = request["user"].id
    titles = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    editable = {g["id"] for g in await teacher_groups(request.app["bot"], uid)}
    if request.query.get("child_id"):
        child = await _own_child(request, request.query.get("child_id"))
        gids = [child["group_id"]]
        if gkind(child["group_id"]) == "zero":
            return web.json_response({"items": [], "zero": True, "can_add": False, "can_all": False})
    elif request.query.get("group_id"):
        gid = _int(request.query.get("group_id"), "sinf")
        viewable = editable | {g["id"] for g in await view_groups(request.app["bot"], uid)}
        if gid not in viewable:
            raise ApiError("Bu sinf mavzularini ko‘rish uchun huquq yo‘q.", 403)
        gids = [gid]
    else:
        if not (is_director(uid) or is_viewer(uid)):
            raise ApiError("Sinfni tanlang.", 400)
        gids = None
    if gids is None:
        rows = await db.fetch("SELECT * FROM essay_topics ORDER BY week DESC, id DESC LIMIT 200")
    else:
        marks = ",".join("?" * len(gids))
        rows = await db.fetch(f"SELECT * FROM essay_topics WHERE group_id IS NULL OR group_id IN ({marks}) "
                              f"ORDER BY week DESC, id DESC LIMIT 100", *gids)
    can_add = is_director(uid) or bool(gids and any(g in editable for g in gids))
    grades = None
    if request.query.get("child_id"):           # ota-ona: farzandining insho baholari (haftalik)
        grades = [{"week": g["week"], "insho": g["insho"]} for g in await db.fetch(
            "SELECT week, insho FROM weekly_grades WHERE child_id=? AND insho IS NOT NULL ORDER BY week DESC LIMIT 40", child["id"])]
    return web.json_response({"items": [_essay_out(r, titles, uid, editable) for r in rows], "can_add": can_add,
                              "can_all": is_director(uid), "this_week": week_start(now_local().date()).isoformat(),
                              "year_week": week_start(school_year_start(now_local().date())).isoformat(),
                              "grades": grades, "grade_avg": round(sum(g["insho"] for g in grades) / len(grades)) if grades else None})


async def _essays_bulk(request, body, gid, editable):
    """Ro'yxat bilan: har qatorda bitta mavzu; 1-mavzu tanlangan haftaga, qolganlari keyingi bo'sh haftalarga."""
    uid = request["user"].id
    if gid is None and not is_director(uid):
        raise ApiError("Butun maktab uchun mavzuni faqat bosh koordinator kiritadi.", 403)
    if gid is not None and not (is_director(uid) or gid in editable):
        raise ApiError("Faqat o‘z sinfingiz uchun mavzu kiritasiz.", 403)
    if gid is not None and gkind(gid) == "zero":
        raise ApiError("0-sinflarda insho yo‘q.")
    lines = [" ".join(re.sub(r"^\s*\d+\s*[.)\-–]\s*", "", ln).split())[:200] for ln in str(body.get("bulk") or "").splitlines()]
    lines = [ln.strip("«»\"") for ln in lines if len(ln) >= 3]
    if not lines:
        raise ApiError("Mavzularni yozing — har qatorda bittadan.")
    if len(lines) > 40:
        raise ApiError("Bir yo‘la ko‘pi bilan 40 ta mavzu.")
    cur_w = week_start(now_local().date())
    try:
        w = week_start(datetime.strptime(str(body.get("week") or ""), "%Y-%m-%d").date()) if body.get("week") else cur_w
    except ValueError:
        raise ApiError("Haftani tanlang.")
    if w < week_start(school_year_start(cur_w + timedelta(days=6))):
        raise ApiError("Hafta o‘quv yili boshidan (1-sentabr) oldin bo‘lmasin.")
    busy = {r["week"] for r in await db.fetch("SELECT week FROM essay_topics WHERE " + ("group_id IS NULL" if gid is None else "group_id=?"),
                                               *([] if gid is None else [gid]))}
    who = uname(request["user"])[:80]
    now_s = now_local().strftime("%Y-%m-%d %H:%M")
    out = []
    for t in lines:
        while w.isoformat() in busy:                   # band hafta — keyingisiga
            w += timedelta(days=7)
        await db.execute("INSERT INTO essay_topics(group_id, week, title, note, author, created_by, created_at) VALUES(?, ?, ?, ?, ?, ?, ?)",
                         gid, w.isoformat(), t, "", who, uid, now_s)
        out.append({"week": w.isoformat(), "title": t})
        busy.add(w.isoformat())
        w += timedelta(days=7)
    return web.json_response({"ok": True, "added": len(out), "items": out})


async def api_essays_save(request: web.Request):
    """{id?, group_id (null — butun maktab), week, title, note, post: bool} yoki {id, delete: true}"""
    uid = request["user"].id
    body = await request.json()
    editable = {g["id"] for g in await teacher_groups(request.app["bot"], uid)}
    if body.get("id"):
        r = await db.fetchrow("SELECT * FROM essay_topics WHERE id=?", _int(body["id"]))
        if not r:
            raise ApiError("Mavzu topilmadi.", 404)
        if not (is_director(uid) or (r["group_id"] is not None and r["group_id"] in editable)):
            raise ApiError("Bu mavzuni o‘zgartira olmaysiz.", 403)
        if body.get("delete"):
            await db.execute("DELETE FROM essay_topics WHERE id=?", r["id"])
            return web.json_response({"ok": True})
    gid = body.get("group_id")
    gid = None if gid in (None, "", "all") else _int(gid, "sinf")
    if body.get("bulk") is not None and not body.get("id"):
        return await _essays_bulk(request, body, gid, editable)
    if gid is None and not is_director(uid):
        raise ApiError("Butun maktab uchun mavzuni faqat bosh koordinator kiritadi.", 403)
    if gid is not None and not (is_director(uid) or gid in editable):
        raise ApiError("Faqat o‘z sinfingiz uchun mavzu kiritasiz.", 403)
    if gid is not None and gkind(gid) == "zero":
        raise ApiError("0-sinflarda insho yo‘q.")
    title = " ".join(str(body.get("title") or "").split())[:200]
    note = str(body.get("note") or "").strip()[:1000]
    if len(title) < 3:
        raise ApiError("Mavzuni yozing.")
    cur_w = week_start(now_local().date())
    try:
        w = week_start(datetime.strptime(str(body.get("week") or ""), "%Y-%m-%d").date()) if body.get("week") else cur_w
    except ValueError:
        raise ApiError("Haftani tanlang.")
    if w < week_start(school_year_start(cur_w + timedelta(days=6))):
        raise ApiError("Hafta o‘quv yili boshidan (1-sentabr) oldin bo‘lmasin.")
    if w > cur_w + timedelta(days=7 * 8):
        raise ApiError("Hafta 8 haftadan uzoq bo‘lmasin.")
    user = request["user"]
    who = uname(user)[:80]
    if body.get("id"):
        eid = _int(body["id"])
        await db.execute("UPDATE essay_topics SET group_id=?, week=?, title=?, note=? WHERE id=?", gid, w.isoformat(), title, note, eid)
    else:
        row = await db.insert_returning(
            "INSERT INTO essay_topics(group_id, week, title, note, author, created_by, created_at) VALUES(?, ?, ?, ?, ?, ?, ?) RETURNING id",
            gid, w.isoformat(), title, note, who, uid, now_local().strftime("%Y-%m-%d %H:%M"))
        eid = row["id"]
    posted = 0
    if body.get("post"):
        text = (f"✍️ <b>Insho mavzusi</b> — {_uz_day(w)} – {_uz_day(w + timedelta(days=6))}\n\n<b>«{esc(title)}»</b>"
                + (f"\n\n{esc(note)}" if note else "") + (f"\n\n<i>{esc(who)}</i>" if who else ""))
        targets = [g for g in await db.all_groups() if gkind(g["chat_id"]) != "zero" and (gid is None or g["chat_id"] == gid)]
        with send_kind("main"):
            for g in targets:
                try:
                    await request.app["bot"].send_message(g["chat_id"], signed(text))
                    posted += 1
                except Exception as e:
                    logging.info("Insho mavzusi %s ga yetmadi: %s", g["chat_id"], e)
                await asyncio.sleep(0.05)
    return web.json_response({"ok": True, "id": eid, "posted": posted})


# ---------------------------- O'quvchi yutuqlari (seriya va nishonlar) ----------------------------
# Shu o'quv yili bo'yicha hisoblanadi; nishon bir marta olinsa — saqlanib qoladi (eng uzun seriya, jami sonlar).
ACH_DEF = [   # (guruh, belgi, nom, o'lchov, bosqichlar)
    ("seriya", "🔥", "Ketma-ket topshirish", "kun ketma-ket", (3, 7, 14, 30, 60, 100)),
    ("toliq", "⭐", "Hammasi bajarilgan kunlar", "to‘liq kun", (1, 10, 30, 60, 100)),
    ("uygonish", "🌅", "Erta uyg‘onish", "kun", (10, 30, 60, 100)),
    ("kitob", "📚", "O‘qib tugatilgan kitoblar", "kitob", (1, 3, 5, 10, 20)),
    ("bet", "📖", "O‘qilgan betlar", "bet", (500, 1000, 2500, 5000)),
    ("faollik", "📅", "Topshirilgan kunlar", "kun", (30, 60, 100, 150)),
]
ACH_GROUPS = {"seriya": "Seriya", "toliq": "To‘liq bajarish", "uygonish": "Erta uyg‘onish", "kitob": "Kitoblar", "bet": "Betlar", "faollik": "Faollik"}


async def child_achievements(cid: int, kind: str) -> dict:
    t = now_local().date()
    sy = school_year_start(t).isoformat()
    rows = await db.fetch("SELECT day, tasks, pages, wake_time FROM reports WHERE child_id=? AND day >= ? AND submitted_at IS NOT NULL", cid, sy)
    days = {r["day"] for r in rows}
    cur, best = _streaks(days, t)
    full = wake = pages = 0
    for r in rows:
        st = tasks_scored(r)
        full += day_full(st, kind)
        if WAKE_TASK_INDEX is not None and WAKE_TASK_INDEX < len(st) and st[WAKE_TASK_INDEX] == 1:      # quyoshdan oldin turgan kunlar
            wake += 1
        pages += r["pages"] or 0
    books = (await db.fetchrow("SELECT COUNT(*) AS n FROM books WHERE child_id=? AND finished IS NOT NULL AND finished >= ?", cid, sy))["n"]
    val = {"seriya": best, "toliq": full, "uygonish": wake, "kitob": books, "bet": pages, "faollik": len(days)}
    items = []
    for grp, icon, name, unit, levels in ACH_DEF:
        if grp == "uygonish" and (WAKE_TASK_INDEX is None or kind == "zero"):
            continue
        v = val[grp]
        for lv in levels:
            items.append({"key": f"{grp}_{lv}", "group": grp, "icon": icon, "name": f"{lv} {unit}", "title": name,
                          "got": v >= lv, "value": v, "target": lv, "pct": min(100, round(v * 100 / lv))})
    nxt = sorted((x for x in items if not x["got"]), key=lambda x: -x["pct"])[:3]
    return {"items": items, "earned": sum(1 for x in items if x["got"]), "total": len(items), "next": nxt,
            "streak": {"current": cur, "best": best}, "values": val, "groups": ACH_GROUPS}


# ---------------------------- Prognoz: chorak oxiridagi foiz va o'qish ----------------------------
# 2026–2027 o'quv yili choraklari («Kun hikmati» taqvimidan); boshqa yillar uchun taxminiy sanalar.
QUARTERS = {2026: [("I chorak", "2026-09-02", "2026-11-03"), ("II chorak", "2026-11-09", "2026-12-25"),
                   ("III chorak", "2027-01-04", "2027-03-19"), ("IV chorak", "2027-03-29", "2027-05-25")]}


def quarter_of(d):
    """(nom, boshlanish, tugash) — d kirgan yoki eng yaqin keyingi chorak."""
    y = d.year if d.month >= 8 else d.year - 1
    Q = QUARTERS.get(y) or [("I chorak", f"{y}-09-02", f"{y}-11-03"), ("II chorak", f"{y}-11-09", f"{y}-12-25"),
                            ("III chorak", f"{y + 1}-01-08", f"{y + 1}-03-19"), ("IV chorak", f"{y + 1}-03-29", f"{y + 1}-05-25")]
    iso = d.isoformat()
    for n, a, b in Q:
        if iso <= b:
            return n, datetime.strptime(a, "%Y-%m-%d").date(), datetime.strptime(b, "%Y-%m-%d").date()
    return None


async def child_forecast(cid: int, gid) -> dict:
    t = now_local().date()
    q = quarter_of(t)
    out = {}
    me = [{"id": cid, "group_id": gid}]
    if q and q[1] <= t:
        name, qs, qe = q
        cur = (await period_scores(me, qs, t)).get(cid, {}).get("pct", 0)
        rec = (await period_scores(me, max(qs, t - timedelta(days=13)), t)).get(cid, {}).get("pct", 0)
        E = work_days(qs, t)
        R = work_days(t + timedelta(days=1), qe) if qe > t else 0
        proj = round((cur * E + rec * R) / (E + R)) if E + R else cur
        need = {}
        for goal in (90, 80):
            if R:
                n = math.ceil((goal * (E + R) - cur * E) / R)
                need[str(goal)] = n if n <= 100 else None          # None — endi yetib bo'lmaydi
            else:
                need[str(goal)] = 0 if cur >= goal else None
        out["quarter"] = {"name": name, "start": qs.isoformat(), "end": qe.isoformat(), "pct": cur, "recent": rec,
                          "projected": max(0, min(100, proj)), "days_left": R, "need": need}
    a30 = t - timedelta(days=29)
    pg = (await db.fetchrow("SELECT COALESCE(SUM(pages), 0) AS s FROM reports WHERE child_id=? AND day BETWEEN ? AND ? AND submitted_at IS NOT NULL",
                            cid, a30.isoformat(), t.isoformat()))["s"] or 0
    per_day = round(pg / 30, 1)
    y = t.year if t.month >= 9 else t.year - 1
    ye = datetime(y + 1, 5, 25).date()
    left = max(0, (ye - t).days)
    out["reading"] = {"per_day": per_day, "month": round(per_day * 30), "to_year_end": round(per_day * left), "year_end": ye.isoformat(),
                      "books_est": round(per_day * left / 200, 1) if per_day else 0}
    return out


# ---------------------------- 👋 Shaxsiy turtki: koordinator → yubormagan bolaning ota-onasiga ----------------------------
NUDGE_ON = True             # turtki xabari (matn tasdiqlangan)
NUDGE_COORD_DAY = 40        # bir koordinator kuniga ko'pi bilan
_nudge_cnt: dict = {}       # (uid, kun) -> soni


def nudge_text(child_name: str, coord_name: str) -> str:
    return (f"👋 Assalomu alaykum! <b>{esc(child_name)}</b> bugun hali vazifalarini yubormadi. "
            f"Iltimos, soat {DEADLINE_HOUR}:00 gacha belgilab yuboring 🙂"
            + (f"\n\n<i>Sinf koordinatori: {esc(coord_name)}</i>" if coord_name else ""))


async def api_nudge(request: web.Request):
    """{child_id} — bugun yubormagan bolaning ota-onalariga eslatma (bolaga kuniga bir marta)."""
    if not NUDGE_ON:
        raise ApiError("Bu imkoniyat hali yoqilmagan.", 403)
    uid = request["user"].id
    body = await request.json()
    cid = _int(body.get("child_id"), "o‘quvchi")
    child = await db.get_child_any(cid)
    if not child:
        raise ApiError("O‘quvchi topilmadi.", 404)
    await _teacher_group(request, child["group_id"])
    day = today()
    if deadline_passed():
        raise ApiError("Bugungi muddat tugagan — eslatma endi foyda bermaydi.")
    r = await db.fetchrow("SELECT submitted_at FROM reports WHERE child_id=? AND day=?", cid, day)
    if r and r["submitted_at"]:
        raise ApiError("Bu o‘quvchi bugun yuborgan 👍")
    if cid in await db.jobs_done_set("nudge", day):
        raise ApiError("Bugun bu o‘quvchining ota-onasiga eslatilgan.", 429)
    k = (uid, day)
    if _nudge_cnt.get(k, 0) >= NUDGE_COORD_DAY:
        raise ApiError(f"Bugun {NUDGE_COORD_DAY} ta eslatma yubordingiz — yetarli.", 429)
    pids = await db.child_parent_ids(cid)
    if not pids:
        raise ApiError("Bu o‘quvchiga ota-ona bog‘lanmagan.")
    cname = uname(request["user"])
    row = await db.fetchrow("SELECT name FROM coordinators WHERE group_id=? AND user_id=?", child["group_id"], uid)
    if row and row["name"]:
        cname = row["name"]
    kb = InlineKeyboardMarkup(inline_keyboard=[[app_button("✍️ Belgilash")]]) if BASE_URL else None
    sent = 0
    for pid in pids:
        try:
            await request.app["bot"].send_message(pid, signed(nudge_text(child["name"], cname)), reply_markup=kb)
            sent += 1
        except Exception as e:
            logging.info("Turtki %s ga yetmadi: %s", pid, e)
    await db.mark_job("nudge", cid, day)
    _nudge_cnt[k] = _nudge_cnt.get(k, 0) + 1
    if not sent:
        raise ApiError("Ota-onaga yetmadi — u botni ishga tushirmagan yoki bloklagan bo‘lishi mumkin.")
    return web.json_response({"ok": True, "sent": sent})


# ---------------------------- 🕓 O'zgarishlar tarixi va tiklash ----------------------------
# Kim, qachon, nimani o'zgartirdi. O'chirilgan yoki o'zgartirilgan ma'lumot nusxasi saqlanadi va 30 kun ichida
# qaytarish mumkin. Tarix 120 kun saqlanadi. Ko'radi: bosh koordinator va kuzatuvchi — hammasini, koordinator — o'z sinfini.
AUDIT_RESTORE_DAYS = 30
AUDIT_KEEP_DAYS = 120
AUDIT_LABEL = {"child_delete": "O‘quvchi o‘chirildi", "report_edit": "Kunlik natija tuzatildi", "grade_edit": "Haftalik baho o‘zgardi",
               "contest_delete": "Musobaqa o‘chirildi", "quiz_delete": "Kitob testi o‘chirildi", "recbook_delete": "Tavsiya kitobi o‘chirildi", "recbook_edit": "Tavsiya kitobi tahrirlandi", "recbook_clear": "Tavsiya ro‘yxati tozalandi",
               "rate_cfg": "Reyting ball tizimi o‘zgardi", "cls_cfg": "Sinflar reytingi ball tizimi o‘zgardi", "incident_add": "Urush holati yozildi", "incident_delete": "Urush holati o‘chirildi",
               "cbonus_add": "Sinfga qo‘shimcha ball", "cbonus_delete": "Qo‘shimcha ball o‘chirildi", "oly_add": "Olimpiada kiritildi", "oly_approve": "Olimpiada tasdiqlandi",
               "oly_reject": "Olimpiada rad etildi", "oly_reopen": "Olimpiada qayta ko‘rib chiqishga", "oly_delete": "Olimpiada o‘chirildi", "ctask_approve": "Topshiriq tasdiqlandi", "ctask_reject": "Topshiriq qaytarildi", "ctask_mark": "Topshiriq bajarildi deb belgilandi", "ctask_unmark": "Topshiriq bajarilmagan deb qaytarildi", "ctask_edit": "Topshiriq tahrirlandi", "ctask_gremind": "Topshiriq guruhda eslatildi", "cgroup_topics": "Koordinatorlar guruhida mavzular yaratildi", "quarters_edit": "Chorak chegarasi o‘zgartirildi", "geo_edit": "Shahar (quyosh chiqishi) o‘zgartirildi",
               "bc_add": "Maktabga e’lon", "bc_perm": "E’lon berish huquqi o‘zgardi", "cgroup_unlink": "Koordinatorlar guruhi uzildi", "bc_cancel": "Maktab e’loni bekor qilindi", "bc_remind": "E’lon o‘qimaganlarga qayta yuborildi", "bc_recall": "Maktab e’loni hammadan o‘chirildi",
               "kb_book_add": "Sotiladigan kitob qo‘shildi", "kb_book_edit": "Sotiladigan kitob o‘zgardi", "kb_book_delete": "Sotiladigan kitob o‘chirildi", "kb_edit": "Kitob olganlar / to‘lovlar o‘zgardi",
               "ehson_in_edit": "Ehson tushumi o‘zgardi", "ehson_out_add": "Ehson yozildi", "ehson_out_edit": "Ehson o‘zgardi", "ehson_out_delete": "Ehson o‘chirildi",
               "weekbook_add": "Haftalik kitob qo‘shildi", "weekbook_edit": "Haftalik kitob o‘zgardi", "weekbook_delete": "Haftalik kitob o‘chirildi",
               "hikmat_edit": "Kun hikmati o‘zgardi", "books_distinct": "Kitoblar «har xil» deb belgilandi", "books_rename": "Kitob nomi tahrirlandi", "books_distinct_undo": "«Har xil kitoblar» belgisi olib tashlandi", "susp_ack": "«E’tibor bering» — e’tibor berildi", "susp_unack": "«E’tibor bering» belgisi olib tashlandi", "attn_ack": "E’tibor berildi deb belgilandi", "attn_unack": "E’tibor belgisi olib tashlandi", "restore": "Tiklandi"}
AUDIT_RESTORABLE = {"child_delete", "report_edit", "grade_edit", "recbook_delete", "recbook_edit", "recbook_clear", "hikmat_edit", "weekbook_delete", "weekbook_edit", "ehson_in_edit", "ehson_out_delete", "ehson_out_edit", "kb_book_delete", "kb_book_edit", "kb_edit"}


async def audit(request, action, entity, entity_id, title, group_id=None, data=None):
    try:
        u = request["user"]
        await db.execute("INSERT INTO audit(at, user_id, user_name, action, entity, entity_id, title, group_id, data) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         now_local().strftime("%Y-%m-%d %H:%M"), u.id, uname(u)[:60],
                         action, entity, str(entity_id) if entity_id is not None else None, (title or "")[:200], group_id,
                         json.dumps(data, ensure_ascii=False, default=str) if data is not None else None)
    except Exception:
        logging.exception("Tarixga yozib bo'lmadi: %s", action)


async def _rows(sql, *a) -> list:
    return [dict(r) for r in await db.fetch(sql, *a)]


async def child_snapshot(cid: int) -> dict:
    snap = {"children": await _rows("SELECT * FROM children WHERE id=?", cid)}
    for t in ("reports", "weekly_grades", "books", "book_log", "child_parents", "attendance"):
        snap[t] = await _rows(f"SELECT * FROM {t} WHERE child_id=?", cid)
    return snap


async def _put_rows(table: str, rows: list, conflict: str = None):
    for r in rows:
        cols = list(r.keys())
        sql = f"INSERT INTO {table}({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})" + (f" ON CONFLICT{conflict} DO NOTHING" if conflict is not None else "")
        await db.execute(sql, *[r[c] for c in cols])


async def _audit_scope(request) -> tuple:
    """(hammasi?, ko'rish mumkin bo'lgan sinflar)"""
    uid = request["user"].id
    if is_director(uid) or is_viewer(uid):
        return True, set()
    return False, {g["id"] for g in await teacher_groups(request.app["bot"], uid)}


async def api_audit_get(request: web.Request):
    all_, groups = await _audit_scope(request)
    if not all_ and not groups:
        raise ApiError("Tarix koordinator va bosh koordinator uchun.", 403)
    cutoff = (now_local() - timedelta(days=AUDIT_KEEP_DAYS)).strftime("%Y-%m-%d")
    await db.execute("DELETE FROM audit WHERE at < ?", cutoff)
    rows = await db.fetch("SELECT id, at, user_id, user_name, action, entity, entity_id, title, group_id, restored_at FROM audit ORDER BY id DESC LIMIT 600")
    gtitle = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    lim = (now_local() - timedelta(days=AUDIT_RESTORE_DAYS)).strftime("%Y-%m-%d %H:%M")
    uid = request["user"].id
    can_w = is_director(uid) or not is_viewer(uid)
    out = []
    for r in rows:
        if not all_ and r["group_id"] not in groups:
            continue
        if r["entity"] in ("recbook", "hikmat") and not all_:
            continue
        if r["entity"] in ("ehson", "kb") and not is_director(uid) and r["group_id"] not in groups:
            continue                                   # ehson hisobi — faqat koordinator va bosh koordinatorga
        restorable = (r["action"] in AUDIT_RESTORABLE and not r["restored_at"] and r["at"] >= lim and can_w
                      and (r["entity"] not in ("recbook", "hikmat") or is_director(uid)))
        out.append({"id": r["id"], "at": r["at"], "who": r["user_name"] or "", "mine": r["user_id"] == uid, "action": r["action"],
                    "label": AUDIT_LABEL.get(r["action"], r["action"]), "title": r["title"] or "", "group": gtitle.get(r["group_id"], ""),
                    "group_id": r["group_id"], "restored": r["restored_at"], "can_restore": restorable})
    return web.json_response({"items": out[:300], "restore_days": AUDIT_RESTORE_DAYS, "keep_days": AUDIT_KEEP_DAYS})


async def api_audit_restore(request: web.Request):
    body = await request.json()
    aid = _int(body.get("id"), "yozuv")
    r = await db.fetchrow("SELECT * FROM audit WHERE id=?", aid)
    if not r:
        raise ApiError("Yozuv topilmadi.", 404)
    uid = request["user"].id
    if is_viewer(uid):
        raise ApiError("Sizda faqat ko‘rish huquqi bor — o‘zgartira olmaysiz.", 403)
    if r["entity"] in ("recbook", "hikmat"):
        if not is_director(uid):
            raise ApiError("Buni faqat bosh koordinator tiklaydi.", 403)
    elif not is_director(uid):
        if r["group_id"] not in {g["id"] for g in await teacher_groups(request.app["bot"], uid)}:
            raise ApiError("Bu sinf sizniki emas.", 403)
    if r["restored_at"]:
        raise ApiError("Bu allaqachon tiklangan.")
    if r["action"] not in AUDIT_RESTORABLE or not r["data"]:
        raise ApiError("Bu amalni tiklab bo‘lmaydi.")
    if r["at"] < (now_local() - timedelta(days=AUDIT_RESTORE_DAYS)).strftime("%Y-%m-%d %H:%M"):
        raise ApiError(f"{AUDIT_RESTORE_DAYS} kundan oshgan — tiklab bo‘lmaydi.")
    d = json.loads(r["data"])
    a = r["action"]
    if a == "child_delete":
        ch = d["children"][0]
        if await db.fetchrow("SELECT id FROM children WHERE id=?", ch["id"]):
            raise ApiError("Bu o‘quvchi allaqachon ro‘yxatda.")
        if not await db.get_group(ch["group_id"]):
            raise ApiError("O‘quvchining sinfi endi yo‘q.")
        await _put_rows("children", d["children"])
        for t in ("reports", "weekly_grades", "books", "book_log", "child_parents", "attendance"):
            await _put_rows(t, d.get(t) or [], "")
        for p_ in d.get("child_parents") or []:
            await db.link_parent_group(p_["user_id"], ch["group_id"])
    elif a == "report_edit":
        b = d.get("before")
        await db.execute("DELETE FROM reports WHERE child_id=? AND day=?", d["child_id"], d["day"])
        if b:
            await _put_rows("reports", [b])
    elif a == "grade_edit":
        await db.execute("DELETE FROM weekly_grades WHERE child_id=? AND week=?", d["child_id"], d["week"])
        if d.get("before"):
            await _put_rows("weekly_grades", [d["before"]])
    elif a in ("recbook_delete", "recbook_edit"):
        b = d["before"]
        await db.execute("DELETE FROM rec_books WHERE id=?", b["id"])
        await _put_rows("rec_books", [b])
        if d.get("votes"):
            await db.execute("DELETE FROM rec_votes WHERE rec_id=?", b["id"])
            await _put_rows("rec_votes", d["votes"])
    elif a == "recbook_clear":
        for b in d["rows"]:
            await db.execute("DELETE FROM rec_books WHERE id=?", b["id"])
        await _put_rows("rec_books", d["rows"])
        for v in d.get("votes") or []:
            await db.execute("DELETE FROM rec_votes WHERE rec_id=? AND user_id=?", v["rec_id"], v["user_id"])
        await _put_rows("rec_votes", d.get("votes") or [])
    elif a in ("kb_book_delete", "kb_book_edit"):
        b = d["before"]
        await db.execute("DELETE FROM kb_books WHERE id=?", b["id"])
        await _put_rows("kb_books", [b])
        for s_ in d.get("sales") or []:
            await db.execute("DELETE FROM kb_sales WHERE book_id=? AND child_id=?", s_["book_id"], s_["child_id"])
        await _put_rows("kb_sales", d.get("sales") or [])
    elif a == "kb_edit":
        for bid, cid, was in d.get("sales") or []:
            await db.execute("DELETE FROM kb_sales WHERE book_id=? AND child_id=?", bid, cid)
            if was and await db.fetchrow("SELECT 1 AS x FROM kb_books WHERE id=?", bid):
                await db.execute("INSERT INTO kb_sales(book_id, child_id, created_at) VALUES(?, ?, ?)", bid, cid, now_local().strftime("%Y-%m-%d %H:%M"))
        for k, v in (d.get("pays") or {}).items():
            await db.execute("DELETE FROM kb_pay WHERE group_id=? AND child_id=? AND month=?", d["group_id"], int(k), d["month"])
            if v:
                await db.execute("INSERT INTO kb_pay(group_id, child_id, month, amount, updated_at, updated_by) VALUES(?, ?, ?, ?, ?, ?)",
                                 d["group_id"], int(k), d["month"], int(v), now_local().strftime("%Y-%m-%d %H:%M"), uid)
    elif a == "ehson_in_edit":
        for k, v in d["before"].items():
            await db.execute("DELETE FROM ehson_in WHERE group_id=? AND child_id=? AND month=?", d["group_id"], int(k), d["month"])
            if v:
                await db.execute("INSERT INTO ehson_in(group_id, child_id, month, amount, updated_at, updated_by) VALUES(?, ?, ?, ?, ?, ?)",
                                 d["group_id"], int(k), d["month"], int(v), now_local().strftime("%Y-%m-%d %H:%M"), uid)
    elif a in ("ehson_out_delete", "ehson_out_edit"):
        b = d["before"]
        await db.execute("DELETE FROM ehson_out WHERE id=?", b["id"])
        await _put_rows("ehson_out", [b])
    elif a in ("weekbook_delete", "weekbook_edit"):
        b = d["before"]
        if b["group_id"]:
            await _wb_check_month(b["group_id"], _wb_ym(b), b["title"], b["id"])
        await db.execute("DELETE FROM week_books WHERE id=?", b["id"])
        await _put_rows("week_books", [b])
    elif a == "hikmat_edit":
        await _hik_load()
        if d.get("before") is None:
            _hik_over.pop(d["day"], None)
        else:
            _hik_over[d["day"]] = d["before"]
        await _hik_save()
    await db.execute("UPDATE audit SET restored_at=?, restored_by=? WHERE id=?", now_local().strftime("%Y-%m-%d %H:%M"), uid, aid)
    await audit(request, "restore", r["entity"], r["entity_id"], f"{AUDIT_LABEL.get(a, a)}: {r['title']}", r["group_id"])
    return web.json_response({"ok": True})


# ---------------------------- O'quvchi profili ----------------------------
def _avg_hm(times: list):
    mins = []
    for x in times:
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(x or "")[:5])
        if m:
            mins.append(int(m.group(1)) * 60 + int(m.group(2)))
    if not mins:
        return None
    a = round(sum(mins) / len(mins))
    return f"{a // 60}:{a % 60:02d}"


async def api_my_stats(request: web.Request):
    """«Profil» bo'limi: ?as=parent — farzandlari va ota-onaning shaxsiy faolligi;
    ?as=coord — koordinatorning sinflari va shaxsiy faolligi."""
    user = request["user"]
    uid = user.id
    await remember_user(user)
    t = now_local().date()
    sy, m1 = school_year_start(t), t.replace(day=1)
    sy_s, m1_s = sy.isoformat(), m1.isoformat()
    cnt = lambda r: (r or {}).get("n") or 0
    common = {
        "recommended": cnt(await db.fetchrow("SELECT COUNT(*) AS n FROM rec_votes WHERE user_id=?", uid)),
        "polls": cnt(await db.fetchrow("SELECT COUNT(*) AS n FROM poll_votes WHERE user_id=?", uid)),
        "feedback": cnt(await db.fetchrow("SELECT COUNT(*) AS n FROM feedback WHERE user_id=?", uid)),
    }
    name = uname(user)
    me_n = {"custom": uid in NAMES, "tg_name": " ".join(x for x in (user.first_name, user.last_name) if x) or str(uid)}
    if request.query.get("as") == "dir":
        if not (is_director(uid) or is_viewer(uid)):
            raise ApiError("Ruxsat yo‘q.", 403)
        return web.json_response({"role": "dir", "name": name, **me_n, "title": "Bosh koordinator" if is_director(uid) else (VIEWERS[uid]["role"] or "Maktab"),
                                  "stats": {**common, "edits": cnt(await db.fetchrow("SELECT COUNT(*) AS n FROM audit WHERE user_id=? AND at >= ?", uid, sy_s))}})
    if request.query.get("as") == "coord":
        rows = await db.fetch("SELECT c.group_id AS id, g.title, c.assigned_at FROM coordinators c JOIN groups g ON g.chat_id = c.group_id "
                              "WHERE c.user_id=? AND g.status='approved'", uid)
        G = [dict(r) for r in rows] or [{"id": g["id"], "title": g["title"], "assigned_at": None}
                                         for g in await view_groups(request.app["bot"], uid) if not g.get("ro")]
        if not G:
            raise ApiError("Siz hali hech qaysi sinfga koordinator emassiz.", 403)
        groups, gids = [], [g["id"] for g in G]
        for g in sorted(G, key=lambda g: title_key(g["title"])):
            kids = await db.group_children(g["id"])
            ids = [k["id"] for k in kids]
            linked = set()
            if ids:
                mk = ",".join("?" * len(ids))
                linked = {r["child_id"] for r in await db.fetch(f"SELECT DISTINCT child_id FROM child_parents WHERE child_id IN ({mk})", *ids)}
                sub = cnt(await db.fetchrow(f"SELECT COUNT(*) AS n FROM reports WHERE day=? AND submitted_at IS NOT NULL AND child_id IN ({mk})", t.isoformat(), *ids))
            else:
                sub = 0
            sc = await period_scores([{"id": i, "group_id": g["id"]} for i in ids], m1, t) if ids else {}
            pcts = [v["pct"] for v in sc.values()]
            groups.append({"id": g["id"], "title": g["title"], "kind": gkind(g["id"]), "children": len(ids), "linked": len(linked),
                           "today_sent": sub, "school_day": not att_off(t), "month_pct": round(sum(pcts) / len(pcts)) if pcts else None,
                           "since": (g.get("assigned_at") or "")[:10] or None})
        mk = ",".join("?" * len(gids))
        st = {
            **common,
            "essays": cnt(await db.fetchrow("SELECT COUNT(*) AS n FROM essay_topics WHERE created_by=? AND week >= ?", uid, sy_s)),
            "att_days": cnt(await db.fetchrow("SELECT COUNT(*) AS n FROM (SELECT DISTINCT group_id, day FROM attendance WHERE marked_by=? AND day >= ?) x", uid, sy_s)),
            "approved": cnt(await db.fetchrow("SELECT COUNT(*) AS n FROM link_requests WHERE decided_by=? AND status='approved'", uid)),
            "edits": cnt(await db.fetchrow("SELECT COUNT(*) AS n FROM audit WHERE user_id=? AND at >= ?", uid, sy_s)),
            "announcements": cnt(await db.fetchrow(f"SELECT COUNT(*) AS n FROM announcements WHERE group_id IN ({mk}) AND created_at >= ?", *gids, sy_s)),
            "polls_made": cnt(await db.fetchrow(f"SELECT COUNT(*) AS n FROM polls WHERE group_id IN ({mk}) AND created_at >= ?", *gids, sy_s)),
            "homework_days": cnt(await db.fetchrow(f"SELECT COUNT(*) AS n FROM (SELECT DISTINCT group_id, day FROM homework WHERE group_id IN ({mk}) AND day >= ?) x", *gids, sy_s)),
            "grade_weeks": cnt(await db.fetchrow(f"SELECT COUNT(*) AS n FROM (SELECT DISTINCT c.group_id, w.week FROM weekly_grades w JOIN children c ON c.id = w.child_id "
                                                 f"WHERE c.group_id IN ({mk}) AND w.week >= ?) x", *gids, sy_s)),
        }
        return web.json_response({"role": "coord", "name": name, **me_n, "groups": groups, "stats": st,
                                  "totals": {"children": sum(g["children"] for g in groups), "linked": sum(g["linked"] for g in groups)}})
    kids = [dict(k) for k in await db.children_of(uid)]
    if not kids:
        raise ApiError("Farzandingiz hali bog‘lanmagan.", 403)
    ids = [k["id"] for k in kids]
    mk = ",".join("?" * len(ids))
    since = await db.fetchrow("SELECT MIN(linked_at) AS m FROM child_parents WHERE user_id=?", uid)
    reps = await db.fetch(f"SELECT child_id, day, submitted_at, pages FROM reports WHERE child_id IN ({mk}) AND day >= ? AND submitted_at IS NOT NULL", *ids, sy_s)
    mon = [r for r in reps if r["day"] >= m1_s]
    sdays = len(_school_days(kids[0]["group_id"], m1, t))
    streaks = await group_streaks(ids)
    out_k = []
    for k in kids:
        sc = (await period_scores([{"id": k["id"], "group_id": k["group_id"]}], m1, t)).get(k["id"], {})
        out_k.append({"id": k["id"], "name": k["name"], "group_title": k["group_title"], "month_pct": sc.get("pct"),
                      "streak": streaks.get(k["id"], 0),
                      "month_sent": sum(1 for r in mon if r["child_id"] == k["id"]), "school_days": sdays})
    bk = await db.fetch(f"SELECT finished, status FROM books WHERE child_id IN ({mk})", *ids)
    st = {
        **common,
        "sent_year": len(reps), "sent_month": len(mon), "school_days_month": sdays,
        "avg_time_month": _avg_hm([r["submitted_at"] for r in mon]),
        "pages_year": sum(r["pages"] or 0 for r in reps),
        "books_done_year": sum(1 for b in bk if (b["finished"] or "") >= sy_s),
        "books_reading": sum(1 for b in bk if not b["finished"] and b["status"] != "want"),
        "ann_read": cnt(await db.fetchrow("SELECT COUNT(*) AS n FROM ann_reads WHERE user_id=?", uid)),
    }
    return web.json_response({"role": "parent", "name": name, **me_n, "since": ((since or {}).get("m") or "")[:10] or None, "kids": out_k, "stats": st})


async def api_child_profile(request: web.Request):
    """O'quvchi kartasi: koordinator / bosh koordinator / faqat ko'radigan va bolaning o'z ota-onasi uchun."""
    cid = _int(request.query.get("child_id"), "o‘quvchi")
    child = await db.get_child_any(cid)
    if not child:
        raise ApiError("O‘quvchi topilmadi.", 404)
    # ota-ona — faqat o'z farzandini; koordinator / bosh koordinator / faqat ko'radigan — sinf huquqi bo'yicha;
    # boshqa sinf koordinatori — faqat ko'radi (ro): tahrirlash, kitob tasdiqlash va ota-ona murojaatlari yo'q
    ro = False
    if await db.get_child(cid, request["user"].id):
        gid = child["group_id"]
    else:
        try:
            gid = await _teacher_group(request, child["group_id"])
        except ApiError:
            if not await db.fetchrow("SELECT 1 AS x FROM coordinators WHERE user_id=?", request["user"].id):
                raise
            gid, ro = child["group_id"], True
    t = now_local().date()
    sy, m1 = school_year_start(t), t.replace(day=1)
    kind = gkind(gid)
    me = [{"id": cid, "group_id": gid}]
    sc_m = (await period_scores(me, m1, t)).get(cid, {})
    sc_y = (await period_scores(me, sy, t)).get(cid, {})
    pm_end = m1 - timedelta(days=1)
    sc_p = (await period_scores(me, pm_end.replace(day=1), pm_end)).get(cid, {}) if pm_end >= sy else {}
    mates = [{"id": c["id"], "group_id": gid} for c in await db.group_children(gid)]
    cls = await period_scores(mates, m1, t)
    order = sorted(cls, key=lambda i: -cls[i]["pct"])
    place = order.index(cid) + 1 if cid in order else None
    streak = (await group_streaks([cid])).get(cid, 0)
    reps = {r["day"]: r for r in await db.fetch("SELECT day, tasks, pages, submitted_at, wake_time FROM reports WHERE child_id=? AND day >= ?",
                                                cid, (t - timedelta(days=13)).isoformat())}
    days = []
    for i in range(13, -1, -1):
        d = t - timedelta(days=i)
        r = reps.get(d.isoformat())
        ok = bool(r and r["submitted_at"])
        dn, tot = task_counts(tasks_scored(r), kind) if ok else (0, n_active(kind))
        days.append({"day": d.isoformat(), "label": str(d.day), "wd": WD_SHORT[d.weekday()],
                     "state": "off" if holiday(d.isoformat()) and not ok else ("none" if not ok else ("full" if dn >= (tot or 1) else "part")),
                     "done": dn, "total": tot, "pages": (r["pages"] or 0) if r else 0})
    att = {"month": {"present": 0, "excused": 0, "unexcused": 0}, "year": {"present": 0, "excused": 0, "unexcused": 0}}
    absences = []
    for r in await db.fetch("SELECT day, status, note FROM attendance WHERE child_id=? AND day >= ? ORDER BY day DESC", cid, sy.isoformat()):
        st = r["status"] if r["status"] in ("present", "excused", "unexcused") else "present"
        att["year"][st] += 1
        if r["day"] >= m1.isoformat():
            att["month"][st] += 1
        if st != "present" and len(absences) < 10:
            absences.append({"day": r["day"], "status": st, "note": r["note"] or ""})
    _bk = await db.fetch("SELECT id, title, author, started, finished, status, pages, current, verified_at FROM books WHERE child_id=? "
                         "ORDER BY COALESCE(finished, '9999-12-31') DESC, started DESC", cid)
    _sm, _qs = await _book_notes([b["id"] for b in _bk])
    books = [{"id": b["id"], "title": b["title"], "author": b["author"] or "", "started": b["started"], "finished": b["finished"], "status": bk_status(b),
              "pages": b["pages"], "current": b["current"], "verified": bool(b["verified_at"]), "summary": _sm.get(b["id"], ""),
              "quotes": _qs.get(b["id"], [])[:3]} for b in _bk]
    changes = [{"day": r["day"], "at": r["at"], "before": json.loads(r["before"] or "{}"), "after": json.loads(r["after"] or "{}")}
               for r in await db.fetch("SELECT * FROM report_changes WHERE child_id=? AND day >= ? ORDER BY id DESC LIMIT 20",
                                       cid, (t - timedelta(days=13)).isoformat())]
    chd = {}
    for c_ in changes:
        chd[c_["day"]] = chd.get(c_["day"], 0) + 1
    for d_ in days:
        d_["changed"] = chd.get(d_["day"], 0)
    grades = [{"week": g["week"], "insho": g["insho"], "xulq": g["xulq"]}
              for g in await db.fetch("SELECT week, insho, xulq FROM weekly_grades WHERE child_id=? ORDER BY week DESC LIMIT 8", cid)]
    parents = [{"id": r["user_id"], "name": r["name"] or "Ota-ona", "since": r["linked_at"]} for r in await db.fetch(
        "SELECT cp.user_id, cp.linked_at, u.name FROM child_parents cp LEFT JOIN users u ON u.user_id = cp.user_id WHERE cp.child_id=?", cid)]
    pids = [p_["id"] for p_ in parents]
    fbs = []
    if pids:
        marks = ",".join("?" * len(pids))
        fbs = [_fb_out(dict(r), False) for r in await db.fetch(
            f"SELECT f.*, g.title AS group_title FROM feedback f LEFT JOIN groups g ON g.chat_id = f.group_id "
            f"WHERE f.from_role='parent' AND f.user_id IN ({marks}) ORDER BY f.id DESC LIMIT 10", *pids)]
    flag = next((x for x in (await attention_list([gid])).get(gid, []) if x["id"] == cid), None)
    pct = lambda a, b: round(100 * a / b) if b else None
    bd = child["birthday"] if "birthday" in child else None
    return web.json_response({
        "child": {"id": cid, "name": child["name"], "group_id": gid, "group_title": child["group_title"],
                  "birthday": bd, "age": _age(bd, t) if bd else None, "kind": kind},
        "month": {"pct": sc_m.get("pct", 0), "prev_pct": sc_p.get("pct") if sc_p else None, "submitted": sc_m.get("submitted", 0),
                  "full": sc_m.get("full", 0), "pages": sc_m.get("pages", 0), "insho": sc_m.get("insho"), "xulq": sc_m.get("xulq"),
                  "days": work_days(m1, t), "place": place, "class_size": len(mates), "label": f"{MONTHS[t.month]} {t.year}"},
        "year": {"pct": sc_y.get("pct", 0), "pages": sc_y.get("pages", 0), "submitted": sc_y.get("submitted", 0)},
        "streak": streak, "days": days,
        "attendance": {**att, "month_rate": pct(att["month"]["present"], sum(att["month"].values())),
                       "year_rate": pct(att["year"]["present"], sum(att["year"].values())), "absences": absences},
        "books": books, "grades": grades, "parents": parents, "feedback": [] if ro else fbs, "changes": [] if ro else changes, "ro": ro,
        "can_verify": not ro and not await db.get_child(cid, request["user"].id),
        "attention": {"days": flag["days"]} if flag else None,
        "achievements": await child_achievements(cid, kind), "forecast": await child_forecast(cid, gid)})


# ---------------------------- Pasayish signali (bosh koordinator) ----------------------------
async def decline_signals(today_d=None) -> list:
    """So'nggi 3 to'liq hafta: natija 2 hafta ketma-ket tushgan (jami ≥ SIGNAL_DROP) yoki
    davomat o'tgan haftaga nisbatan ≥ ATTENDANCE_DROP tushgan sinflar."""
    today_d = today_d or now_local().date()
    this_w = week_start(today_d)
    weeks = [this_w - timedelta(days=7 * k) for k in (3, 2, 1)]           # eskisidan yangisiga
    groups = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    _cr = await db.fetch("SELECT group_id, user_id, name FROM coordinators")
    coords = {r["group_id"]: r["name"] for r in _cr}
    cids = {r["group_id"]: r["user_id"] for r in _cr}          # ism ustiga bosilsa — Telegram lichkasi
    kids = [dict(c) for c in await db.fetch("SELECT id, group_id FROM children") if c["group_id"] in groups]
    by_g: dict = {}
    for k in kids:
        by_g.setdefault(k["group_id"], []).append(k)
    first = {r["group_id"]: r["d"] for r in await db.fetch(
        "SELECT c.group_id, MIN(r.day) AS d FROM reports r JOIN children c ON c.id = r.child_id "
        "WHERE r.submitted_at IS NOT NULL GROUP BY c.group_id")}
    pcts: dict = {}
    for w in weeks:
        if work_days(w, w + timedelta(days=6)) < 3:
            continue                              # ta'til haftasi solishtirilmaydi
        sc = await period_scores(kids, w, w + timedelta(days=6)) if kids else {}
        for gid, ks in by_g.items():
            if not first.get(gid) or first[gid] > w.isoformat():
                continue                          # sinf hali botni ishlatmagan hafta
            pcts.setdefault(gid, {})[w] = round(sum(sc[k["id"]]["pct"] for k in ks) / len(ks))
    att: dict = {}
    for r in await db.fetch("SELECT group_id, day, status FROM attendance WHERE day BETWEEN ? AND ?",
                            weeks[1].isoformat(), (weeks[2] + timedelta(days=6)).isoformat()):
        if r["group_id"] not in groups or holiday(r["day"]):
            continue
        w = week_start(datetime.strptime(r["day"], "%Y-%m-%d").date())
        a = att.setdefault(r["group_id"], {}).setdefault(w, [0, 0])
        a[0] += r["status"] == "present"
        a[1] += 1
    out = []
    for gid, title in groups.items():
        reasons = []
        p_ = pcts.get(gid, {})
        if all(w in p_ for w in weeks):
            a, b, c = (p_[w] for w in weeks)
            if a > b > c and a - c >= SIGNAL_DROP:
                reasons.append({"type": "result", "text": f"natija 2 hafta ketma-ket tushmoqda: {a}% → {b}% → {c}%", "values": [a, b, c]})
        at = att.get(gid, {})
        if weeks[1] in at and weeks[2] in at and at[weeks[1]][1] and at[weeks[2]][1]:
            r1 = round(100 * at[weeks[1]][0] / at[weeks[1]][1])
            r2 = round(100 * at[weeks[2]][0] / at[weeks[2]][1])
            if r1 - r2 >= ATTENDANCE_DROP:
                reasons.append({"type": "attendance", "text": f"davomat tushdi: {r1}% → {r2}%", "values": [r1, r2]})
        if reasons:
            out.append({"group_id": gid, "title": title, "coordinator": coords.get(gid), "coordinator_id": cids.get(gid), "reasons": reasons})
    return sorted(out, key=lambda x: title_key(x["title"]))


async def send_decline_signals(bot: Bot, today_d):
    if not DIRECTOR_IDS:
        return
    day = today_d.isoformat()
    if 0 in await db.jobs_done_set("signal", day):
        return
    items = await decline_signals(today_d)
    if items:
        lines = ["📉 <b>Pasayish signali</b>", "", "Quyidagi sinflarda ko‘rsatkich tushmoqda:"]
        for x in items:
            lines.append(f"\n<b>{esc(x['title'])}</b>" + (f" — {esc(x['coordinator'])}" if x["coordinator"] else ""))
            lines += [f"• {r['text']}" for r in x["reasons"]]
        lines += ["", "Koordinator bilan gaplashib, sababini aniqlash tavsiya etiladi."]
        kb = InlineKeyboardMarkup(inline_keyboard=[[app_button()]]) if BASE_URL else None
        for did in sorted(DIRECTOR_IDS):
            try:
                await bot.send_message(did, signed("\n".join(lines)), reply_markup=kb)
            except Exception as e:
                logging.info("Signal %s ga yetmadi: %s", did, e)
    await db.mark_job("signal", 0, day)


async def api_signals(request: web.Request):
    _require_director(request)
    return web.json_response({"items": await decline_signals(), "drop": SIGNAL_DROP, "att_drop": ATTENDANCE_DROP})


# ---------------------------- 💼 Koordinatorlar ishi: topshiriqlar va majlislar (bosh koordinator boshqaradi) ----------------------------
# Topshiriq — bosh koordinator koordinator(lar) zimmasiga yuklaydi (alohida yoki hammaga). Faqat o'sha koordinator ko'radi va
# «Bajardim» deydi. Koordinatorlar reytingida 30% — shu topshiriqlar (vaqtida — to'liq, kech — yarim, bajarilmasa — 0).
# Xabarlar: koordinatorga shaxsan va koordinatorlar guruhiga (bot guruhga qo'shilib, bosh koordinator /koordinatorlar yozadi).
COORD_MSG_ON = True          # koordinatorlarga topshiriq/majlis/tasdiqlash xabarlari — matnlar tasdiqlangan (2026-11-05)
CT_FMT = "%Y-%m-%d %H:%M"


async def coord_group_id():
    r = await db.fetchrow("SELECT value FROM settings WHERE key='coord_group'")
    try:
        return int(json.loads(r["value"])["id"]) if r else None
    except (ValueError, TypeError, KeyError):
        return None


async def coord_people() -> list:
    """Hozirgi koordinatorlar (odam bo'yicha): [{"id", "name", "classes": [...]}]."""
    groups = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    out: dict = {}
    for c in await db.fetch("SELECT group_id, user_id, name FROM coordinators"):
        if c["group_id"] not in groups:
            continue
        p_ = out.setdefault(c["user_id"], {"id": c["user_id"], "name": NAMES.get(c["user_id"]) or c["name"] or "Koordinator", "classes": []})
        p_["classes"].append(groups[c["group_id"]])
    for p_ in out.values():
        p_["classes"].sort(key=title_key)
    return sorted(out.values(), key=lambda x: x["name"])


def _ct_due(v_date, v_time) -> str:
    try:
        d = datetime.strptime(str(v_date or "").strip()[:10], "%Y-%m-%d")
    except ValueError:
        raise ApiError("Muddat sanasini tanlang.")
    tm = str(v_time or "").strip()[:5] or "18:00"
    if not re.match(r"^\d{2}:\d{2}$", tm):
        raise ApiError("Muddat soatini to‘g‘ri tanlang.")
    return f"{d.date().isoformat()} {tm}"


def _ct_when(due_at: str) -> str:
    try:
        d = datetime.strptime(due_at, CT_FMT)
    except (TypeError, ValueError):
        return str(due_at or "")
    return f"{_uz_day(d.date())}, soat {d.strftime('%H:%M')}"


def ct_keyboard(tid: int, done: bool = False) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text="✅ Bajarildi" if done else "✅ Bajardim", callback_data=f"ctd:{tid}")]]
    if BASE_URL:
        rows.append([app_button()])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _coord_send(bot, uid, text, kb=None):
    if not COORD_MSG_ON or not bot:
        return False
    try:
        await bot.send_message(uid, signed(text), reply_markup=kb)
        return True
    except Exception as e:
        logging.info("Koordinatorga xabar yetmadi %s: %s", uid, e)
        return False


async def _coord_group_send(bot, text, thread=None):
    return bool(await _coord_group_send_id(bot, text, thread))


async def _coord_group_send_id(bot, text, thread=None):
    """Koordinatorlar guruhiga xabar; yuborilgan xabarning message_id (keyin tahrirlash uchun) yoki None."""
    gid = await coord_group_id()
    if not COORD_MSG_ON or not bot or not gid:
        return None
    try:
        m = await bot.send_message(gid, signed(text), message_thread_id=thread or None)
        return getattr(m, "message_id", None) or True
    except Exception as e:
        if thread:                                  # mavzu o'chirilgan/yopilgan bo'lsa — umumiy qismga
            logging.info("Mavzuga yetmadi (%s), umumiyga: %s", thread, e)
            try:
                m = await bot.send_message(gid, signed(text))
                return getattr(m, "message_id", None) or True
            except Exception as e2:
                e = e2
        logging.info("Koordinatorlar guruhiga yetmadi: %s", e)
        return None


# ---------------------------- Koordinatorlar guruhi — mavzular (forum) ----------------------------
# Guruhda «Mavzular» yoqilgan va bot admin (mavzu boshqarish huquqi bilan) bo'lsa: har topshiriq — alohida mavzu, doimiy mavzular —
# 🗓 Majlislar, 📣 E'lonlar, 💬 Umumiy, 📚 Kitoblar. Ilovada «💬 Muhokama» tugmasi aynan shu mavzuni ochadi; guruhdagi xabarlar ilovada ham ko'rinadi.
COORD_TOPICS = (("meet", "🗓 Majlislar"), ("ann", "📣 E’lonlar"), ("chat", "💬 Umumiy"), ("books", "📚 Kitoblar"))


async def coord_group_info(bot, refresh=False) -> dict:
    """{id, title, forum, link, topics: {key: thread_id}, can_topics}; forum holati 10 daqiqa keshlanadi."""
    r = await db.fetchrow("SELECT value FROM settings WHERE key='coord_group'")
    if not r:
        return {"id": None}
    try:
        g = json.loads(r["value"])
    except ValueError:
        return {"id": None}
    gid = int(g["id"])
    chk = g.get("checked") or ""
    if bot and (refresh or not chk or chk < (now_local() - timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M")):
        try:
            ch = await bot.get_chat(gid)
            g["forum"] = bool(getattr(ch, "is_forum", False))
            try:
                me = await bot.get_chat_member(gid, (await bot.get_me()).id)
                g["can_topics"] = bool(getattr(me, "can_manage_topics", False) or getattr(me, "status", "") == "creator")
            except Exception:
                g["can_topics"] = g.get("can_topics", False)
            g["checked"] = now_local().strftime("%Y-%m-%d %H:%M")
            await db.execute("UPDATE settings SET value=? WHERE key='coord_group'", json.dumps(g, ensure_ascii=False))
        except Exception as e:
            logging.info("Koordinatorlar guruhi holati olinmadi: %s", e)
    sid = str(gid)
    base = f"https://t.me/c/{sid[4:]}" if sid.startswith("-100") else None
    return {"id": gid, "title": g.get("title") or "Koordinatorlar", "forum": bool(g.get("forum")), "can_topics": bool(g.get("can_topics")),
            "link": base, "topics": g.get("topics") or {}, "_raw": g}


def coord_topic_link(info: dict, thread) -> str:
    if not info.get("link"):
        return ""
    return f"{info['link']}/{thread}" if thread else info["link"]


async def coord_topic(bot, key: str, name: str):
    """Doimiy mavzu (key) yoki topshiriq mavzusi (key=None) — thread_id; mavzu yarata olmasa — None."""
    info = await coord_group_info(bot)
    if not info.get("id") or not info.get("forum") or not bot:
        return None
    if key and info["topics"].get(key):
        return info["topics"][key]
    try:
        t = await bot.create_forum_topic(info["id"], name[:128])
        th = t.message_thread_id
    except Exception as e:
        logging.info("Mavzu yaratib bo'lmadi «%s»: %s", name, e)
        return None
    if key:
        g = info["_raw"]; g.setdefault("topics", {})[key] = th
        await db.execute("UPDATE settings SET value=? WHERE key='coord_group'", json.dumps(g, ensure_ascii=False))
    return th


async def ct_topic(bot, task) -> "int | None":
    """Topshiriq mavzusi: bor bo'lsa — o'sha; yo'q bo'lsa (va guruh forum bo'lsa) — «📌 nomi» mavzusi yaratiladi."""
    if task.get("topic_id"):
        return task["topic_id"]
    th = await coord_topic(bot, None, f"📌 {task['title']}")
    if th:
        await db.execute("UPDATE coord_tasks SET topic_id=? WHERE id=?", th, task["id"])
    return th


async def coord_chat_of(threads: list) -> dict:
    """{thread_id: {"count", "last": [{name, text, at}]}} — guruhdagi muhokama (oxirgi 3 xabar)."""
    out: dict = {}
    ths = [t for t in threads if t]
    if not ths:
        return out
    marks = ",".join("?" * len(ths))
    for r in await db.fetch(f"SELECT thread_id, COUNT(*) AS n FROM coord_chat WHERE thread_id IN ({marks}) GROUP BY thread_id", *ths):
        out[r["thread_id"]] = {"count": r["n"], "last": []}
    for r in await db.fetch(f"SELECT thread_id, name, text, at FROM coord_chat WHERE thread_id IN ({marks}) ORDER BY id DESC LIMIT 200", *ths):
        x = out.setdefault(r["thread_id"], {"count": 0, "last": []})
        if len(x["last"]) < 3:
            x["last"].append({"name": r["name"], "text": r["text"], "at": r["at"]})
    for x in out.values():
        x["last"].reverse()
    return out


@router.message(F.chat.type.in_(GROUP_TYPES), F.func(lambda m: not m.from_user or not m.from_user.is_bot))
async def coord_chat_log(message: Message):
    """Koordinatorlar guruhidagi odamlar xabarlari — ilovada «Muhokama» sifatida ko'rinishi uchun (oxirgi 2000 tasi saqlanadi)."""
    if message.chat.id != await coord_group_id():
        return
    txt = message.text or message.caption or ("🖼 rasm" if message.photo else "🎤 ovozli xabar" if message.voice else "📎 fayl" if message.document else
                                               "🎬 video" if message.video else "")
    if not txt or message.forum_topic_created:
        return
    u = message.from_user
    nm = NAMES.get(u.id) if u else None
    if not nm and u:
        nm = next((p_["name"] for p_ in await coord_people() if p_["id"] == u.id), None) or " ".join(x for x in (u.first_name, u.last_name) if x)
    await db.execute("INSERT INTO coord_chat(thread_id, msg_id, user_id, name, text, at) VALUES(?, ?, ?, ?, ?, ?)",
                     message.message_thread_id if message.is_topic_message else None, message.message_id, u.id if u else None, (nm or "Koordinator")[:60],
                     txt[:500], now_local().strftime("%Y-%m-%d %H:%M"))
    n = (await db.fetchrow("SELECT COUNT(*) AS n FROM coord_chat"))["n"]
    if n > 2200:
        await db.execute("DELETE FROM coord_chat WHERE id IN (SELECT id FROM coord_chat ORDER BY id LIMIT 200)")


def _mention(uid, name) -> str:
    return f'<a href="tg://user?id={uid}">{esc(name)}</a>'


CT_REPEAT = {"d": "Har kuni", "wd": "Ish kunlari (Du–Sh)", "w": "Har hafta", "w2": "Har 2 haftada", "m": "Har oy"}


def _ct_rep(v):
    """Takrorlanish: d | wd | w | w2 | m | n:X (har X kunda, 2–90) yoki None."""
    v = str(v or "").strip()
    if not v:
        return None
    if v in CT_REPEAT:
        return v
    m = re.match(r"^n:(\d{1,3})$", v)
    if m and 2 <= int(m.group(1)) <= 90:
        return v
    raise ApiError("Takrorlanishni to‘g‘ri tanlang.")


CT_LIVE_ON = False           # guruhdagi topshiriq e'loni «pleyer» kabi yangilanib turadi (jarayon chizig'i, qolgan vaqt, kim bajardi) — matn tasdiqlanishi kutilmoqda
_ct_live_keys: dict = {}     # task_id -> oxirgi tahrir kaliti (bir xil holatda qayta tahrirlanmaydi)


def ct_bar(pct: float, n: int = 10) -> str:
    k = max(0, min(n, int(pct * n / 100)))          # pastga yaxlitlanadi — muddat tugamaguncha chiziq to‘lmaydi
    return "▰" * k + "▱" * (n - k)


def _ct_left_text(mins: int) -> str:
    if mins <= 0:
        return "muddat tugadi"
    if mins < 60:
        return f"{mins} daqiqa qoldi"
    h = mins // 60
    if h < 24:
        return f"{h} soat {mins % 60} daqiqa qoldi" if mins % 60 else f"{h} soat qoldi"
    d, h = h // 24, h % 24
    return f"{d} kun {h} soat qoldi" if h else f"{d} kun qoldi"


def ct_live_text(t: dict, whom: str, users: list, now: datetime) -> str:
    """Koordinatorlar guruhidagi topshiriq e'loni. CT_LIVE_ON bo'lsa — jarayon chizig'i (yaratilgandan muddatgacha), qolgan vaqt, bajarganlar.
    users: [{"name", "done": bool}]."""
    rl = ct_rep_label(t.get("repeat")) if t.get("repeat") else ""
    head = f"📌 <b>Koordinatorlarga yangi topshiriq</b>" + (f" <i>({rl.lower()})</i>" if rl else "")
    body = f"\n\n<b>{esc(t['title'])}</b>" + (f"\n{esc(t['note'])}" if t.get("note") else "") + f"\n⏰ Muddat: {_ct_when(t['due_at'])}" + (f"\n👥 {whom}" if whom else "")
    if not CT_LIVE_ON:
        return head + body
    try:
        a = datetime.strptime(t.get("created_at") or "", CT_FMT)
        b = datetime.strptime(t["due_at"], CT_FMT)
    except (TypeError, ValueError):
        return head + body
    n = now.replace(tzinfo=None)
    total = max(1, int((b - a).total_seconds() // 60))
    left = int((b - n).total_seconds() // 60)
    pct = max(0, min(100, 100 * (total - max(0, left)) / total))
    done = [u["name"] for u in users if u["done"]]
    wait = [u["name"] for u in users if not u["done"]]
    rows = [""]
    if users and not wait:
        rows.append(f"🎉 <b>Hammasi bajardi</b> — {len(done)}/{len(users)}")
    elif left <= 0:
        rows.append(f"⏰ <b>Muddat tugadi</b> · ✅ {len(done)}/{len(users)} bajardi")
        if wait:
            rows.append(f"❌ Bajarmagan: {esc(', '.join(wait))}")
    else:
        rows.append(f"{ct_bar(pct)} {round(pct)}% · {_ct_left_text(left)}")
        if users:
            rows.append(f"✅ Bajardi {len(done)}/{len(users)}" + (f": {esc(', '.join(done))}" if done else ""))
            rows.append(f"⏳ Kutilmoqda: {esc(', '.join(wait))}")
    return head + body + "\n" + "\n".join(rows)


def _ct_live_key(t: dict, users: list, now: datetime) -> str:
    try:
        b = datetime.strptime(t["due_at"], CT_FMT)
    except (TypeError, ValueError):
        return "x"
    left = int((b - now.replace(tzinfo=None)).total_seconds() // 60)
    done = sum(1 for u in users if u["done"])
    if users and done == len(users):
        return f"all|{done}"
    if left <= 0:
        return f"end|{done}"
    bucket = f"m{left // 5}" if left < 60 else f"h{left // 60}" if left < 48 * 60 else f"d{left // 1440}"
    return f"{bucket}|{done}"


async def ct_live_tick(bot, now: datetime):
    """Har daqiqa: guruhdagi topshiriq e'lonlarini (live_msg) yangilash — holat o'zgargandagina tahrirlanadi."""
    if not CT_LIVE_ON or not COORD_MSG_ON or not bot:
        return
    gid = await coord_group_id()
    if not gid:
        return
    n = now.replace(tzinfo=None)
    lo = (n - timedelta(days=1)).strftime(CT_FMT)
    tasks = await db.fetch("SELECT * FROM coord_tasks WHERE live_msg IS NOT NULL AND due_at >= ?", lo)
    if not tasks:
        return
    people = {p_["id"]: p_["name"] for p_ in await coord_people()}
    for t in tasks:
        if _ct_live_keys.get(t["id"]) in ("all|done", "end|done"):
            continue
        rows = await db.fetch("SELECT user_id, status FROM coord_task_users WHERE task_id=?", t["id"])
        users = [{"name": people.get(r["user_id"]) or NAMES.get(r["user_id"]) or "Koordinator", "done": r["status"] == "done"} for r in rows]
        users.sort(key=lambda u: u["name"])
        key = _ct_live_key(t, users, n)
        if _ct_live_keys.get(t["id"]) == key:
            continue
        whom = "barcha koordinatorlar" if t["scope"] == "all" else f"{len(users)} koordinator"
        try:
            await bot.edit_message_text(signed(ct_live_text(dict(t), whom, users, n)), chat_id=gid, message_id=t["live_msg"])
        except TelegramBadRequest as e:
            if "not modified" not in str(e):
                logging.info("Topshiriq e'lonini tahrirlab bo'lmadi (%s): %s", t["id"], e)
                if "message to edit not found" in str(e) or "message can't be edited" in str(e):
                    await db.execute("UPDATE coord_tasks SET live_msg=NULL WHERE id=?", t["id"])
                    continue
        except TelegramRetryAfter as e:
            logging.info("Topshiriq e'loni: Telegram kuting dedi (%s s)", e.retry_after)
            return
        except Exception as e:
            logging.info("Topshiriq e'lonini tahrirlab bo'lmadi (%s): %s", t["id"], e)
        _ct_live_keys[t["id"]] = key
        if key.startswith(("all|", "end|")):
            _ct_live_keys[t["id"]] = key.split("|")[0] + "|done"


# ---------------------------- 📌 Topshiriqlar — guruhda «dars jadvali» kabi jonli ro'yxat ----------------------------
# Koordinatorlar guruhida BITTA mahkamlangan xabar: eng yaqin topshiriq vaqt chizig'i bilan, ostida hamma joriy topshiriqlar
# (✅ hammasi bajardi · ▶️ eng yaqini · ▫️ navbatda · ⏰ muddati o'tdi). Holat o'zgarganda o'sha xabar tahrirlanadi;
# yangi topshiriq qo'shilsa — ro'yxat qaytadan pastga yuboriladi va mahkamlanadi (eskisi o'chiriladi).
CT_BOARD_ON = False          # matn tasdiqlanishi kutilmoqda
CT_BOARD_DAYS = 2            # muddati o'tganlar ro'yxatda shuncha kun turadi
CT_BOARD_MAX = 10


def _short(name: str) -> str:
    """«Tursunov Azizbek» -> «Tursunov A.»"""
    p_ = (name or "").split()
    return f"{p_[0]} {p_[1][0]}." if len(p_) >= 2 and p_[1] else (name or "")


def ct_board_text(tasks: list, now: datetime) -> "tuple[str, str]":
    """(matn, holat kaliti). tasks: [{id, title, due_at, created_at, users: [{name, done}]}]."""
    n = now.replace(tzinfo=None)
    head = f"📌 <b>Koordinatorlar topshiriqlari — hozir</b> ({_uz_day(n.date())}, {WEEKDAYS_GEN[n.weekday()]})"
    rows = []
    for t in tasks:
        try:
            due = datetime.strptime(t["due_at"], CT_FMT)
        except (TypeError, ValueError):
            continue
        tot = len(t["users"]); dn = sum(1 for u in t["users"] if u["done"])
        st = "done" if tot and dn == tot else ("over" if due <= n else "open")
        rows.append({**t, "due": due, "tot": tot, "dn": dn, "st": st})
    rows.sort(key=lambda r: (r["due"], r["id"]))               # dars jadvalidagidek — vaqt tartibida
    if len(rows) > CT_BOARD_MAX:                               # ko'p bo'lsa — eng eski yakunlanganlar tushib qoladi
        drop = [r for r in rows if r["st"] == "done"][:len(rows) - CT_BOARD_MAX]
        rows = [r for r in rows if r not in drop][-CT_BOARD_MAX:]
    if not rows:
        return f"{head}\n\n✅ Hozircha ochiq topshiriq yo‘q.", "empty"
    cur = next((r for r in rows if r["st"] == "open"), None)
    lines = [head, ""]
    key = []
    if cur:
        try:
            a = datetime.strptime(cur.get("created_at") or "", CT_FMT)
        except (TypeError, ValueError):
            a = cur["due"] - timedelta(days=1)
        total = max(1, int((cur["due"] - a).total_seconds() // 60)); left = int((cur["due"] - n).total_seconds() // 60)
        pct = max(0, min(100, 100 * (total - left) / total))
        wait = [_short(u["name"]) for u in cur["users"] if not u["done"]]
        lines += [f"⏳ <b>{esc(cur['title'])}</b>",
                  f"   Muddat: {_ct_when(cur['due_at'])}",
                  f"   {ct_bar(pct)} {round(pct)}% · {_ct_left_text(left)}",
                  f"   ✅ {cur['dn']}/{cur['tot']} bajardi" + (f" · kutilmoqda: {esc(', '.join(wait[:3]))}{f' +{len(wait) - 3}' if len(wait) > 3 else ''}" if wait else "")]
        nxt = next((r for r in rows if r["st"] == "open" and r is not cur), None)
        if nxt:
            lines += ["", f"Keyingisi: {esc(nxt['title'])} — {_ct_when(nxt['due_at'])}"]
        key.append(_ct_live_key(cur, cur["users"], n))
    else:
        lines.append("Ochiq topshiriq qolmadi.")
    lines.append("")
    for i, r in enumerate(rows, 1):
        mark = {"done": "✅", "over": "⏰"}.get(r["st"], "▶️" if r is cur else "▫️")
        tail = "hammasi bajardi" if r["st"] == "done" else ("muddati o‘tdi" if r["st"] == "over" else _ct_when(r["due_at"]).replace(", soat ", " "))
        lines.append(f"{mark} {i}. {esc(r['title'])} — {tail} · {r['dn']}/{r['tot']}")
        key.append(f"{r['id']}:{r['st']}:{r['dn']}/{r['tot']}")
    lines += ["", "<i>Ilova → Ish → Topshiriqlar</i>"]
    return "\n".join(lines), "|".join(key)


async def ct_board_data(now=None) -> list:
    n = (now or now_local()).replace(tzinfo=None)
    lo = (n - timedelta(days=CT_BOARD_DAYS)).strftime(CT_FMT)
    tasks = await db.fetch("SELECT id, title, due_at, created_at FROM coord_tasks WHERE due_at >= ? ORDER BY due_at", lo)
    if not tasks:
        return []
    people = {p_["id"]: p_["name"] for p_ in await coord_people()}
    out = []
    for t in tasks:
        us = await db.fetch("SELECT user_id, status FROM coord_task_users WHERE task_id=?", t["id"])
        if not us:
            continue
        out.append({**dict(t), "users": sorted(({"name": people.get(u["user_id"]) or NAMES.get(u["user_id"]) or "Koordinator", "done": u["status"] == "done"} for u in us),
                                                 key=lambda u: u["name"])})
    return out


async def _board_state() -> dict:
    r = await db.fetchrow("SELECT value FROM settings WHERE key='ct_board'")
    try:
        return json.loads(r["value"]) if r else {}
    except ValueError:
        return {}


async def _board_save(st: dict):
    await db.execute("INSERT INTO settings(key, value) VALUES('ct_board', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", json.dumps(st))


async def ct_board_bump():
    """Yangi topshiriq qo'shildi — keyingi daqiqada ro'yxat qaytadan pastga yuboriladi."""
    st = await _board_state()
    st["resend"] = True
    await _board_save(st)


async def ct_board_tick(bot, now: datetime):
    """Har daqiqa: guruhdagi mahkamlangan ro'yxatni holatga moslash (o'zgarmagan bo'lsa — tegilmaydi)."""
    if not CT_BOARD_ON or not COORD_MSG_ON or not bot:
        return
    gid = await coord_group_id()
    if not gid:
        return
    st = await _board_state()
    text, key = ct_board_text(await ct_board_data(now), now)
    mid = st.get("msg_id")
    if key == "empty" and not mid:
        return
    if mid and st.get("key") == key and not st.get("resend"):
        return
    body = signed(text)
    if mid and not st.get("resend"):
        try:
            await bot.edit_message_text(body, chat_id=gid, message_id=mid)
            st["key"] = key
            if key == "empty":                         # hammasi yopildi — mahkamlashdan olinadi
                try:
                    await bot.unpin_chat_message(gid, message_id=mid)
                except Exception:
                    pass
                st["msg_id"] = None
            await _board_save(st)
            return
        except TelegramBadRequest as e:
            if "not modified" in str(e):
                st["key"] = key; await _board_save(st); return
            logging.info("Topshiriqlar ro'yxatini tahrirlab bo'lmadi: %s — yangisi yuboriladi", e)
        except TelegramRetryAfter as e:
            logging.info("Topshiriqlar ro'yxati: Telegram kuting dedi (%s s)", e.retry_after)
            return
    if key == "empty":
        st.update({"msg_id": None, "key": key, "resend": False}); await _board_save(st); return
    try:
        m = await bot.send_message(gid, body, disable_notification=True)
    except Exception as e:
        logging.info("Topshiriqlar ro'yxatini yuborib bo'lmadi: %s", e)
        return
    try:
        await bot.pin_chat_message(gid, m.message_id, disable_notification=True)
    except Exception as e:
        logging.info("Topshiriqlar ro'yxatini mahkamlab bo'lmadi: %s", e)
    if mid:                                            # eski ro'yxat — o'chiriladi (huquq bo'lmasa — mahkamlashdan olinadi)
        try:
            await bot.delete_message(gid, mid)
        except Exception:
            try:
                await bot.unpin_chat_message(gid, message_id=mid)
            except Exception:
                pass
    st.update({"msg_id": m.message_id, "key": key, "resend": False})
    await _board_save(st)


def ct_rep_label(v) -> str:
    if not v:
        return ""
    return CT_REPEAT.get(v) or (f"Har {v[2:]} kunda" if v.startswith("n:") else "")


def _ct_next(due: datetime, rep: str) -> datetime:
    if rep == "d":
        return due + timedelta(days=1)
    if rep == "wd":
        n = due + timedelta(days=1)
        while n.weekday() == 6 or holiday(n.date().isoformat()):
            n += timedelta(days=1)
        return n
    if rep == "w":
        return due + timedelta(days=7)
    if rep == "w2":
        return due + timedelta(days=14)
    if rep.startswith("n:"):
        return due + timedelta(days=int(rep[2:]))
    y, mo = (due.year + due.month // 12, due.month % 12 + 1)
    return due.replace(year=y, month=mo, day=min(due.day, calendar.monthrange(y, mo)[1]))


async def ct_spawn(bot, now: datetime) -> int:
    """Takrorlanadigan topshiriq: muddati o'tishi bilan keyingi nusxasi yaratiladi (har biri alohida baholanadi).
    «Hammaga» bo'lsa — o'sha paytdagi barcha koordinatorlarga."""
    n_s = now.replace(tzinfo=None).strftime(CT_FMT)
    made = 0
    people = None
    for t in await db.fetch("SELECT * FROM coord_tasks WHERE repeat IS NOT NULL AND repeat != '' AND (spawned IS NULL OR spawned = 0) AND due_at <= ?", n_s):
        due = datetime.strptime(t["due_at"], CT_FMT)
        nd = _ct_next(due, t["repeat"])
        while nd.strftime(CT_FMT) <= n_s:
            nd = _ct_next(nd, t["repeat"])
        if people is None:
            people = {p["id"]: p for p in await coord_people()}
        users = list(people) if t["scope"] == "all" else [r["user_id"] for r in await db.fetch("SELECT user_id FROM coord_task_users WHERE task_id=?", t["id"]) if r["user_id"] in people]
        await db.execute("UPDATE coord_tasks SET spawned=1 WHERE id=?", t["id"])
        if not users:
            continue
        due_s = nd.strftime(CT_FMT)
        tid = (await db.insert_returning("INSERT INTO coord_tasks(title, note, due_at, scope, created_by, created_at, repeat, spawned) VALUES(?, ?, ?, ?, ?, ?, ?, 0) RETURNING id",
                                         t["title"], t["note"], due_s, t["scope"], t["created_by"], n_s, t["repeat"]))["id"]
        left = nd - now.replace(tzinfo=None)
        for u in users:
            await db.execute("INSERT INTO coord_task_users(task_id, user_id, status, r30) VALUES(?, ?, 'open', ?)", tid, u, int(left <= timedelta(minutes=30)))
            await _coord_send(bot, u, f"📌 <b>Yangi topshiriq</b> <i>({ct_rep_label(t['repeat']).lower()})</i>\n\n<b>{esc(t['title'])}</b>"
                                      + (f"\n{esc(t['note'])}" if t["note"] else "") + f"\n\n⏰ Muddat: {_ct_when(due_s)}", ct_keyboard(tid))
        th = await ct_topic(bot, {"id": tid, "title": t["title"], "topic_id": None})
        mid = await _coord_group_send_id(bot, ct_live_text({"title": t["title"], "note": t["note"], "due_at": due_s, "created_at": n_s, "scope": t["scope"], "repeat": t["repeat"]},
                                                           "barcha koordinatorlar" if t["scope"] == "all" else f"{len(users)} koordinator", [], now_local()), th)
        if isinstance(mid, int):
            await db.execute("UPDATE coord_tasks SET live_msg=? WHERE id=?", mid, tid)
        await ct_board_bump()
        made += 1
    return made


async def _ct_rows(tid=None, uid=None):
    q = ("SELECT t.*, u.user_id, u.status, u.done_at, u.report, u.warned_at, u.approved_at, u.approved_by, u.review, u.rejected_at "
         "FROM coord_tasks t JOIN coord_task_users u ON u.task_id = t.id")
    cond, args = [], []
    if tid is not None:
        cond.append("t.id=?"); args.append(tid)
    if uid is not None:
        cond.append("u.user_id=?"); args.append(uid)
    return await db.fetch(q + (" WHERE " + " AND ".join(cond) if cond else "") + " ORDER BY t.due_at, t.id", *args)


def _ct_state(due_at, status, done_at, now_s, approved_at=True) -> str:
    """open / overdue / review (bajardim — bosh koordinator tasdig'ini kutmoqda) / done / late."""
    if status == "done":
        if not approved_at:
            return "review"
        return "late" if (done_at or "") > (due_at or "") else "done"
    return "overdue" if now_s > (due_at or "") else "open"


def _as_coord(request) -> bool:
    """Bosh koordinator ham koordinator bo'lsa, ilovada «Koordinator» rejimida — koordinator ko'rinishi."""
    return request.query.get("as") == "coord"


async def api_ctasks_get(request: web.Request):
    uid = request["user"].id
    now_s = now_local().strftime(CT_FMT)
    people = {p["id"]: p for p in await coord_people()}
    is_c = bool(await db.fetchrow("SELECT 1 AS x FROM coordinators WHERE user_id=?", uid))
    if (is_director(uid) or is_viewer(uid)) and not (_as_coord(request) and is_c):
        tasks = await db.fetch("SELECT * FROM coord_tasks ORDER BY CASE WHEN due_at >= ? THEN 0 ELSE 1 END, due_at, id", now_s)
        rows = await _ct_rows()
        by: dict = {}
        for r in rows:
            by.setdefault(r["id"], []).append(r)
        items = []
        for t in tasks:
            U = by.get(t["id"], [])
            us = [{"id": r["user_id"], "name": (people.get(r["user_id"]) or {}).get("name") or NAMES.get(r["user_id"]) or "Koordinator",
                   "state": _ct_state(t["due_at"], r["status"], r["done_at"], now_s, r["approved_at"]), "done_at": r["done_at"], "report": r["report"] or "",
                   "warned_at": r["warned_at"], "approved_at": r["approved_at"], "review": r["review"] or "", "rejected_at": r["rejected_at"]} for r in U]
            items.append({"id": t["id"], "title": t["title"], "note": t["note"] or "", "due_at": t["due_at"], "scope": t["scope"],
                          "repeat": t["repeat"], "repeat_label": ct_rep_label(t["repeat"]) if not t["spawned"] else "",
                          "created": (t["created_at"] or "")[:10], "created_at": t["created_at"] or "", "live": bool(t["live_msg"]) and CT_LIVE_ON, "users": sorted(us, key=lambda x: ({"review": 0}.get(x["state"], 1), x["state"] in ("done", "late"), x["name"])),
                          "done": sum(1 for x in us if x["state"] in ("done", "late")), "total": len(us), "review": sum(1 for x in us if x["state"] == "review"),
                          "overdue": sum(1 for x in us if x["state"] == "overdue"), "past": now_s > t["due_at"]})
        g = await coord_group_id()
        info = await coord_group_info(request.app.get("bot"))
        chat = await coord_chat_of([t["topic_id"] for t in tasks if t["topic_id"]])
        for it, t in zip(items, tasks):
            it["chat"] = {"link": coord_topic_link(info, t["topic_id"]) if t["topic_id"] else "", **chat.get(t["topic_id"], {"count": 0, "last": []})} if info.get("id") else None
        return web.json_response({"role": "dir", "items": items, "coordinators": list(people.values()), "can_edit": is_director(uid), "repeats": CT_REPEAT,
                                  "has_group": bool(await coord_group_id()),
                                  "forum": {"on": info.get("forum", False), "can_topics": info.get("can_topics", False), "link": info.get("link") or ""} if info.get("id") else None,
                                  "to_review": sum(x["review"] for x in items),
                                  "group": {"id": g, "title": (json.loads((await db.fetchrow("SELECT value FROM settings WHERE key='coord_group'"))["value"]).get("title") if g else None)},
                                  "msg_on": COORD_MSG_ON, "now": now_s})
    if not is_c:
        raise ApiError("Topshiriqlar bo‘limi koordinatorlar uchun.", 403)
    items = []
    rows_c = await _ct_rows(uid=uid)
    info = await coord_group_info(request.app.get("bot"))
    chat = await coord_chat_of([r["topic_id"] for r in rows_c if r["topic_id"]]) if info.get("id") else {}
    for r in rows_c:
        st = _ct_state(r["due_at"], r["status"], r["done_at"], now_s, r["approved_at"])
        items.append({"id": r["id"], "title": r["title"], "note": r["note"] or "", "due_at": r["due_at"], "created_at": r["created_at"] or "", "state": st, "repeat_label": ct_rep_label(r["repeat"]),
                      "done_at": r["done_at"], "report": r["report"] or "", "scope": r["scope"], "review": r["review"] or "", "rejected_at": r["rejected_at"],
                      "approved_at": r["approved_at"],
                      "chat": {"link": coord_topic_link(info, r["topic_id"]) if r["topic_id"] else "", **chat.get(r["topic_id"], {"count": 0, "last": []})} if info.get("id") else None})
    order = {"overdue": 0, "open": 1, "review": 2, "late": 3, "done": 4}
    items.sort(key=lambda x: (order[x["state"]], x["due_at"] if x["state"] in ("open", "overdue") else "~" + (x["done_at"] or "")))
    return web.json_response({"role": "coord", "items": items, "now": now_s,
                              "stats": {"open": sum(1 for x in items if x["state"] == "open"), "overdue": sum(1 for x in items if x["state"] == "overdue"),
                                        "review": sum(1 for x in items if x["state"] == "review"),
                                        "done": sum(1 for x in items if x["state"] == "done"), "late": sum(1 for x in items if x["state"] == "late")}})


async def api_ctasks_save(request: web.Request):
    """Bosh koordinator: {title, note, due, time, users: [id..] | "all"} | {id, title, note, due, time} | {id, delete} | {id, warn: true}."""
    _require_director(request)
    body = await request.json()
    bot = request.app.get("bot")
    uid = request["user"].id
    now_s = now_local().strftime(CT_FMT)
    people = {p["id"]: p for p in await coord_people()}
    if body.get("setup_topics"):                               # guruhda «Mavzular» yoqilganini tekshirish va doimiy mavzularni yaratish
        info = await coord_group_info(bot, refresh=True)
        if not info.get("id"):
            raise ApiError("Koordinatorlar guruhi ulanmagan.")
        if not info.get("forum"):
            raise ApiError("Guruhda «Mavzular» (Topics) hali yoqilmagan. Guruh sozlamalari → Mavzular → yoqing, keyin qayta urinib ko‘ring.")
        made = []
        for key, name in COORD_TOPICS:
            if await coord_topic(bot, key, name):
                made.append(name)
        if len(made) < len(COORD_TOPICS):
            raise ApiError("Mavzu yaratib bo‘lmadi — botga guruhda «Mavzularni boshqarish» huquqi bering (admin).")
        await audit(request, "cgroup_topics", "cgroup", None, "Koordinatorlar guruhida mavzular yaratildi", None, {"topics": made})
        return web.json_response({"ok": True, "topics": made})
    if body.get("id"):
        t = await db.fetchrow("SELECT * FROM coord_tasks WHERE id=?", _int(body["id"], "topshiriq"))
        if not t:
            raise ApiError("Topshiriq topilmadi.", 404)
        if body.get("delete"):
            await audit(request, "ctask_delete", "ctask", t["id"], t["title"], None, {"before": dict(t)})
            await db.execute("DELETE FROM coord_task_users WHERE task_id=?", t["id"])
            await db.execute("DELETE FROM coord_tasks WHERE id=?", t["id"])
            return web.json_response({"ok": True})
        if body.get("warn"):
            late = [r for r in await _ct_rows(tid=t["id"]) if r["status"] != "done"]
            if not late:
                raise ApiError("Hamma koordinator bajargan.")
            sent = 0
            for r in late:
                text = (f"⚠️ <b>Topshiriq bajarilmagan</b>\n\n📌 {esc(t['title'])}\n⏰ Muddat: {_ct_when(t['due_at'])}"
                        f"{' — o‘tib ketdi' if now_s > t['due_at'] else ''}.\n\nIltimos, tezroq bajaring va «✅ Bajardim» tugmasini bosing.")
                sent += await _coord_send(bot, r["user_id"], text, ct_keyboard(t["id"]))
                await db.execute("UPDATE coord_task_users SET warned_at=? WHERE task_id=? AND user_id=?", now_s, t["id"], r["user_id"])
            names = ", ".join(_mention(r["user_id"], (people.get(r["user_id"]) or {}).get("name") or "Koordinator") for r in late)
            grp = await _coord_group_send(bot, f"⚠️ <b>Bajarilmagan topshiriq</b>\n\n📌 {esc(t['title'])}\n⏰ Muddat: {_ct_when(t['due_at'])}\n\n"
                                               f"Bajarmaganlar: {names}", await ct_topic(bot, dict(t)))
            return web.json_response({"ok": True, "warned": len(late), "sent": sent, "group": grp, "msg_on": COORD_MSG_ON})
        if body.get("group_remind"):                             # 📣 koordinatorlar guruhida eslatish (shaxsiy xabarsiz)
            if not await coord_group_id():
                raise ApiError("Koordinatorlar guruhi ulanmagan.")
            late = [r for r in await _ct_rows(tid=t["id"]) if r["status"] != "done"]
            if not late:
                raise ApiError("Hamma koordinator bajargan.")
            names = ", ".join(_mention(r["user_id"], (people.get(r["user_id"]) or {}).get("name") or "Koordinator") for r in late)
            grp = await _coord_group_send(bot, f"🔔 <b>Eslatma: topshiriq</b>\n\n📌 {esc(t['title'])}\n⏰ Muddat: {_ct_when(t['due_at'])}"
                                               f"{' — o‘tib ketdi' if now_s > t['due_at'] else ''}\n\nHali bajarmaganlar: {names}", await ct_topic(bot, dict(t)))
            await audit(request, "ctask_gremind", "ctask", t["id"], t["title"], None)
            return web.json_response({"ok": True, "group": grp, "count": len(late), "msg_on": COORD_MSG_ON})
        if body.get("review"):                                   # {id, review: {user, action: approve|reject|mark|unmark, note}}
            rv = body["review"] if isinstance(body["review"], dict) else {}
            cu = _int(rv.get("user"), "koordinator")
            r = await db.fetchrow("SELECT * FROM coord_task_users WHERE task_id=? AND user_id=?", t["id"], cu)
            if not r:
                raise ApiError("Bu koordinatorga topshiriq yuklanmagan.", 404)
            act, note = rv.get("action"), str(rv.get("note") or "").strip()[:500]
            nm = (people.get(cu) or {}).get("name") or "Koordinator"
            if act == "approve":
                if r["status"] != "done":
                    raise ApiError("Koordinator hali «Bajardim» demagan.")
                await db.execute("UPDATE coord_task_users SET approved_at=?, approved_by=?, review=? WHERE task_id=? AND user_id=?", now_s, uid, note or None, t["id"], cu)
                await _coord_send(bot, cu, f"✅ <b>Topshiriq tasdiqlandi</b>\n\n📌 {esc(t['title'])}" + (f"\n💬 {esc(note)}" if note else ""))
            elif act == "reject":
                if r["status"] != "done":
                    raise ApiError("Koordinator hali «Bajardim» demagan.")
                if len(note) < 3:
                    raise ApiError("Qaytarish sababini yozing.")
                await db.execute("UPDATE coord_task_users SET status='open', done_at=NULL, approved_at=NULL, approved_by=NULL, review=?, rejected_at=? "
                                 "WHERE task_id=? AND user_id=?", note, now_s, t["id"], cu)
                await _coord_send(bot, cu, f"↩️ <b>Topshiriq qaytarildi</b>\n\n📌 {esc(t['title'])}\n💬 {esc(note)}\n\nKamchilikni tuzatib, qayta «✅ Bajardim» deng.", ct_keyboard(t["id"]))
            elif act == "mark":                                   # bosh koordinator o'zi belgilaydi: bajardi (sanasi bilan)
                at = _ct_due(rv.get("day"), rv.get("time")) if rv.get("day") else now_s
                await db.execute("UPDATE coord_task_users SET status='done', done_at=?, approved_at=?, approved_by=?, review=? WHERE task_id=? AND user_id=?",
                                 at, now_s, uid, note or r["review"], t["id"], cu)
            elif act == "unmark":
                await db.execute("UPDATE coord_task_users SET status='open', done_at=NULL, approved_at=NULL, approved_by=NULL WHERE task_id=? AND user_id=?", t["id"], cu)
            else:
                raise ApiError("Noma’lum amal.")
            await audit(request, f"ctask_{act}", "ctask", t["id"], f"{t['title']} — {nm}", None, {"before": dict(r)})
            return web.json_response({"ok": True})
        title = " ".join(str(body.get("title") or t["title"]).split())[:200]
        if len(title) < 3:
            raise ApiError("Topshiriqni yozing.")
        due = _ct_due(body.get("due"), body.get("time")) if body.get("due") else t["due_at"]
        rp = _ct_rep(body.get("repeat")) if "repeat" in body else t["repeat"]
        await db.execute("UPDATE coord_tasks SET title=?, note=?, due_at=?, repeat=? WHERE id=?", title,
                         (str(body.get("note") or "").strip()[:1500] or None) if "note" in body else t["note"], due, rp, t["id"])
        if due != t["due_at"]:
            await db.execute("UPDATE coord_task_users SET r30=0 WHERE task_id=?", t["id"])
        added = 0
        if "users" in body:                                       # kimga — o'zgartirish
            if body["users"] == "all":
                want, scope = set(people), "all"
            else:
                want = {_int(x, "koordinator") for x in (body.get("users") or [])}
                if not want:
                    raise ApiError("Kamida bitta koordinatorni tanlang.")
                if any(u not in people for u in want):
                    raise ApiError("Tanlanganlardan biri koordinator emas.")
                scope = "some"
            have = {r["user_id"]: r for r in await db.fetch("SELECT * FROM coord_task_users WHERE task_id=?", t["id"])}
            for u in set(have) - want:
                await db.execute("DELETE FROM coord_task_users WHERE task_id=? AND user_id=?", t["id"], u)
            for u in want - set(have):
                await db.execute("INSERT INTO coord_task_users(task_id, user_id, status, r30) VALUES(?, ?, 'open', 0)", t["id"], u)
                added += 1
                await _coord_send(bot, u, f"📌 <b>Yangi topshiriq</b>\n\n<b>{esc(title)}</b>\n\n⏰ Muddat: {_ct_when(due)}", ct_keyboard(t["id"]))
            await db.execute("UPDATE coord_tasks SET scope=? WHERE id=?", scope, t["id"])
        await audit(request, "ctask_edit", "ctask", t["id"], title, None, {"before": dict(t)})
        return web.json_response({"ok": True, "added": added})
    title = " ".join(str(body.get("title") or "").split())[:200]
    if len(title) < 3:
        raise ApiError("Topshiriqni yozing.")
    due = _ct_due(body.get("due"), body.get("time"))
    if due <= now_s:
        raise ApiError("Muddat o‘tib ketgan — keyingi vaqtni tanlang.")
    if body.get("users") == "all":
        users, scope = list(people), "all"
    else:
        users = sorted({_int(x, "koordinator") for x in (body.get("users") or [])})
        if not users:
            raise ApiError("Kimga — koordinator(lar)ni tanlang yoki «Hammaga».")
        bad = [u for u in users if u not in people]
        if bad:
            raise ApiError("Tanlanganlardan biri koordinator emas.")
        scope = "some"
    if not users:
        raise ApiError("Hali koordinator tayinlanmagan.")
    note = str(body.get("note") or "").strip()[:1500] or None
    rp = _ct_rep(body.get("repeat"))
    tid = (await db.insert_returning("INSERT INTO coord_tasks(title, note, due_at, scope, created_by, created_at, repeat, spawned) VALUES(?, ?, ?, ?, ?, ?, ?, 0) RETURNING id",
                                     title, note, due, scope, uid, now_s, rp))["id"]
    left = datetime.strptime(due, CT_FMT) - now_local().replace(tzinfo=None)
    for u in users:
        await db.execute("INSERT INTO coord_task_users(task_id, user_id, status, r30) VALUES(?, ?, 'open', ?)", tid, u, int(left <= timedelta(minutes=30)))
    who = uname(request["user"])
    sent = 0
    for u in users:
        text = (f"📌 <b>Yangi topshiriq</b>{f' <i>({ct_rep_label(rp).lower()})</i>' if rp else ''}\n\n<b>{esc(title)}</b>" + (f"\n{esc(note)}" if note else "") +
                f"\n\n⏰ Muddat: {_ct_when(due)}\n👤 Bosh koordinator: {esc(who)}")
        sent += await _coord_send(bot, u, text, ct_keyboard(tid))
    whom = "barcha koordinatorlar" if scope == "all" else ", ".join(_mention(u, people[u]["name"]) for u in users)
    th = await ct_topic(bot, {"id": tid, "title": title, "topic_id": None}) if body.get("to_group", True) else None
    grp = await _coord_group_send_id(bot, ct_live_text({"title": title, "note": note, "due_at": due, "created_at": now_s, "scope": scope, "repeat": rp}, whom, [], now_local()), th) if body.get("to_group", True) else None
    if isinstance(grp, int):
        await db.execute("UPDATE coord_tasks SET live_msg=? WHERE id=?", grp, tid)
    await ct_board_bump()
    return web.json_response({"ok": True, "id": tid, "users": len(users), "sent": sent, "group": bool(grp), "msg_on": COORD_MSG_ON})


async def _ct_mark(tid: int, uid: int, done: bool, report=None):
    r = await db.fetchrow("SELECT * FROM coord_task_users WHERE task_id=? AND user_id=?", tid, uid)
    if not r:
        raise ApiError("Bu topshiriq sizga yuklanmagan.", 404)
    now_s = now_local().strftime(CT_FMT)
    if done:
        if r["approved_at"]:
            raise ApiError("Topshiriq allaqachon tasdiqlangan.")
        await db.execute("UPDATE coord_task_users SET status='done', done_at=?, report=? WHERE task_id=? AND user_id=?",
                         r["done_at"] if r["status"] == "done" and r["done_at"] else now_s,
                         (str(report).strip()[:3000] or None) if report is not None else r["report"], tid, uid)
    else:
        if r["approved_at"]:
            raise ApiError("Tasdiqlangan topshiriqni faqat bosh koordinator qaytaradi.")
        await db.execute("UPDATE coord_task_users SET status='open', done_at=NULL WHERE task_id=? AND user_id=?", tid, uid)
    return now_s


async def _ct_notify_dir(bot, tid: int, uid: int):
    """Koordinator «Bajardim» dedi — bosh koordinatorga tasdiqlash uchun (xabarlar yoqilgan bo'lsa)."""
    if not COORD_MSG_ON or not bot:
        return
    t = await db.fetchrow("SELECT title FROM coord_tasks WHERE id=?", tid)
    r = await db.fetchrow("SELECT report FROM coord_task_users WHERE task_id=? AND user_id=?", tid, uid)
    nm = next((p_["name"] for p_ in await coord_people() if p_["id"] == uid), "Koordinator")
    text = f"📨 <b>Tasdiqlash kutilmoqda</b>\n\n📌 {esc(t['title'] if t else '')}\n👤 {esc(nm)}" + (f"\n💬 {esc(r['report'])}" if r and r["report"] else "")
    for d in sorted(DIRECTOR_IDS):
        try:
            await bot.send_message(d, signed(text), reply_markup=InlineKeyboardMarkup(inline_keyboard=[[app_button()]]) if BASE_URL else None)
        except Exception as e:
            logging.info("Bosh koordinatorga yetmadi: %s", e)


async def api_ctask_done(request: web.Request):
    """Koordinator: {done: bool, report?} — o'ziga yuklangan topshiriqni bajardim deb belgilaydi."""
    uid = request["user"].id
    tid = _int(request.match_info["task_id"], "topshiriq")
    body = await request.json()
    t = await db.fetchrow("SELECT * FROM coord_tasks WHERE id=?", tid)
    if not t:
        raise ApiError("Topshiriq topilmadi.", 404)
    await _ct_mark(tid, uid, bool(body.get("done", True)), body.get("report"))
    if body.get("done", True):
        await _ct_notify_dir(request.app.get("bot"), tid, uid)
    return web.json_response({"ok": True})


@router.callback_query(F.data.startswith("ctd:"))
async def cb_ctask_done(call: CallbackQuery):
    try:
        tid = int(call.data.split(":")[1])
        await _ct_mark(tid, call.from_user.id, True)
        await _ct_notify_dir(getattr(call, "bot", None), tid, call.from_user.id)
    except (ApiError, ValueError) as e:
        await call.answer(str(e) if isinstance(e, ApiError) else "Xatolik", show_alert=True)
        return
    await call.answer("Yuborildi — bosh koordinator tasdiqlaydi. 👍")
    try:
        await call.message.edit_reply_markup(reply_markup=ct_keyboard(tid, done=True))
    except TelegramBadRequest:
        pass


# --- Majlislar ---
async def api_meetings_get(request: web.Request):
    uid = request["user"].id
    now_s = now_local().strftime(CT_FMT)
    people = {p["id"]: p for p in await coord_people()}
    is_dir = (is_director(uid) or is_viewer(uid)) and not (_as_coord(request) and await db.fetchrow("SELECT 1 AS x FROM coordinators WHERE user_id=?", uid))
    if not is_dir and not await db.fetchrow("SELECT 1 AS x FROM coordinators WHERE user_id=?", uid):
        raise ApiError("Majlislar bo‘limi koordinatorlar uchun.", 403)
    ms = await db.fetch("SELECT * FROM meetings ORDER BY at DESC LIMIT 60")
    us = await db.fetch("SELECT * FROM meeting_users")
    by: dict = {}
    for r in us:
        by.setdefault(r["meeting_id"], []).append(r)
    items = []
    for m in ms:
        U = by.get(m["id"], [])
        mine = next((r for r in U if r["user_id"] == uid), None)
        if not is_dir and not mine:
            continue
        x = {"id": m["id"], "title": m["title"], "at": m["at"], "place": m["place"] or "", "agenda": m["agenda"] or "", "scope": m["scope"],
             "cancelled": bool(m["cancelled"]), "past": now_s > m["at"], "my_answer": mine["answer"] if mine else None,
             "my_reason": (mine["reason"] or "") if mine else "", "my_att": mine["attended"] if mine else None,
             "yes": sum(1 for r in U if r["answer"] == "yes"), "no": sum(1 for r in U if r["answer"] == "no"), "total": len(U)}
        if is_dir:
            x["users"] = sorted([{"id": r["user_id"], "name": (people.get(r["user_id"]) or {}).get("name") or NAMES.get(r["user_id"]) or "Koordinator",
                                  "answer": r["answer"], "reason": r["reason"] or "", "attended": r["attended"]} for r in U], key=lambda y: y["name"])
        items.append(x)
    up = sorted([x for x in items if not x["past"] and not x["cancelled"]], key=lambda x: x["at"])
    old = [x for x in items if x["past"] or x["cancelled"]]
    info = await coord_group_info(request.app.get("bot"))
    return web.json_response({"items": up + old, "coordinators": list(people.values()) if is_dir else [], "can_edit": is_director(uid),
                              "chat_link": coord_topic_link(info, info["topics"].get("meet")) if info.get("id") else "",
                              "role": "dir" if is_dir else "coord", "msg_on": COORD_MSG_ON, "now": now_s})


async def api_meetings_save(request: web.Request):
    """Bosh koordinator: {title, day, time, place, agenda, users: [..] | "all"} | {id, cancel} | {id, delete} | {id, attendance: {uid: present|absent|late}}."""
    _require_director(request)
    body = await request.json()
    bot = request.app.get("bot")
    now_s = now_local().strftime(CT_FMT)
    people = {p["id"]: p for p in await coord_people()}
    if body.get("id"):
        m = await db.fetchrow("SELECT * FROM meetings WHERE id=?", _int(body["id"], "majlis"))
        if not m:
            raise ApiError("Majlis topilmadi.", 404)
        if body.get("delete"):
            await db.execute("DELETE FROM meeting_users WHERE meeting_id=?", m["id"])
            await db.execute("DELETE FROM meetings WHERE id=?", m["id"])
            return web.json_response({"ok": True})
        if body.get("cancel"):
            await db.execute("UPDATE meetings SET cancelled=1 WHERE id=?", m["id"])
            text = f"❌ <b>Majlis bekor qilindi</b>\n\n{esc(m['title'])}\n📅 {_ct_when(m['at'])}"
            for r in await db.fetch("SELECT user_id FROM meeting_users WHERE meeting_id=?", m["id"]):
                await _coord_send(bot, r["user_id"], text)
            await _coord_group_send(bot, text, await coord_topic(bot, "meet", "🗓 Majlislar"))
            return web.json_response({"ok": True})
        if isinstance(body.get("attendance"), dict):
            for k, v in body["attendance"].items():
                if v in ("present", "absent", "late", None, ""):
                    await db.execute("UPDATE meeting_users SET attended=? WHERE meeting_id=? AND user_id=?", v or None, m["id"], _int(k))
            return web.json_response({"ok": True})
        raise ApiError("Noto‘g‘ri so‘rov.")
    title = " ".join(str(body.get("title") or "").split())[:200]
    if len(title) < 3:
        raise ApiError("Majlis mavzusini yozing.")
    at = _ct_due(body.get("day"), body.get("time"))
    if at <= now_s:
        raise ApiError("Majlis vaqti o‘tib ketgan — keyingi vaqtni tanlang.")
    if body.get("users") == "all" or not body.get("users"):
        users, scope = list(people), "all"
    else:
        users, scope = sorted({_int(x) for x in body["users"] if _int(x) in people}), "some"
    if not users:
        raise ApiError("Hali koordinator tayinlanmagan.")
    place = " ".join(str(body.get("place") or "").split())[:120] or None
    agenda = str(body.get("agenda") or "").strip()[:2000] or None
    mid = (await db.insert_returning("INSERT INTO meetings(title, at, place, agenda, scope, created_by, created_at) VALUES(?, ?, ?, ?, ?, ?, ?) RETURNING id",
                                     title, at, place, agenda, scope, request["user"].id, now_s))["id"]
    left = datetime.strptime(at, CT_FMT) - now_local().replace(tzinfo=None)
    for u in users:
        await db.execute("INSERT INTO meeting_users(meeting_id, user_id, r30) VALUES(?, ?, ?)", mid, u, int(left <= timedelta(minutes=30)))
    text = (f"🗓 <b>Majlis</b>\n\n<b>{esc(title)}</b>\n📅 {_ct_when(at)}" + (f"\n📍 {esc(place)}" if place else "") +
            (f"\n\n{esc(agenda)}" if agenda else ""))
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✅ Boraman", callback_data=f"mt:{mid}:yes"),
                                                InlineKeyboardButton(text="❌ Bora olmayman", callback_data=f"mt:{mid}:no")]])
    sent = 0
    for u in users:
        sent += await _coord_send(bot, u, text + "\n\nIltimos, qatnashishingizni belgilang.", kb)
    whom = "barcha koordinatorlar" if scope == "all" else ", ".join(_mention(u, people[u]["name"]) for u in users)
    grp = await _coord_group_send(bot, text + f"\n\n👥 {whom}", await coord_topic(bot, "meet", "🗓 Majlislar"))
    return web.json_response({"ok": True, "id": mid, "users": len(users), "sent": sent, "group": grp, "msg_on": COORD_MSG_ON})


async def _mt_answer(mid, uid, ans, reason=None):
    r = await db.fetchrow("SELECT * FROM meeting_users WHERE meeting_id=? AND user_id=?", mid, uid)
    if not r:
        raise ApiError("Bu majlisga taklif qilinmagansiz.", 404)
    if ans not in ("yes", "no"):
        raise ApiError("Javobni tanlang.")
    await db.execute("UPDATE meeting_users SET answer=?, reason=? WHERE meeting_id=? AND user_id=?", ans,
                     (str(reason or "").strip()[:300] or None) if ans == "no" else None, mid, uid)


async def api_meeting_answer(request: web.Request):
    body = await request.json()
    mid = _int(request.match_info["meeting_id"], "majlis")
    m = await db.fetchrow("SELECT * FROM meetings WHERE id=?", mid)
    if not m or m["cancelled"]:
        raise ApiError("Majlis topilmadi yoki bekor qilingan.", 404)
    if body.get("answer") == "no" and len(str(body.get("reason") or "").strip()) < 3:
        raise ApiError("Bora olmasangiz, sababini yozing.")
    await _mt_answer(mid, request["user"].id, body.get("answer"), body.get("reason"))
    return web.json_response({"ok": True})


@router.callback_query(F.data.startswith("mt:"))
async def cb_meeting(call: CallbackQuery):
    try:
        _, mid, ans = call.data.split(":")
        await _mt_answer(int(mid), call.from_user.id, ans, "Telegram orqali" if ans == "no" else None)
    except (ApiError, ValueError) as e:
        await call.answer(str(e) if isinstance(e, ApiError) else "Xatolik", show_alert=True)
        return
    await call.answer("✅ Qayd etildi" if ans == "yes" else "Qayd etildi. Sababini ilovada yozib qo‘ying.")


CT_GROUP_BEFORE_ON = False   # muddatga 1 soat qolganda guruhda bajarmaganlarni belgilash — matn tasdiqlanishi kutilmoqda
CT_GROUP_BEFORE_MIN = 60     # necha daqiqa qolganda


def ct_group_before_text(t: dict, late: list, total: int) -> str:
    """late: [(user_id, ism)]. Ota-onalar guruhidagi kabi — bajarmaganlar ismi havola bilan belgilanadi (ularga bildirishnoma boradi)."""
    left = CT_GROUP_BEFORE_MIN
    head = f"{left // 60} soat qoldi" if left % 60 == 0 else f"{left} daqiqa qoldi"
    return (f"⏰ <b>{head} — topshiriq</b>\n\n📌 {esc(t['title'])}\n⏰ Muddat: {_ct_when(t['due_at'])}\n✅ Bajardi: {total - len(late)}/{total}\n\n"
            f"Hali bajarmaganlar: {', '.join(_mention(u, nm) for u, nm in late)}\n\nBajargan bo‘lsangiz, ilovada yoki bot xabaridagi «✅ Bajardim» tugmasini bosing.")


async def ct_group_before_tick(bot, now: datetime):
    """Har daqiqa: muddatga CT_GROUP_BEFORE_MIN qolgan topshiriq — koordinatorlar guruhida (topshiriq mavzusida) bir marta, bajarmaganlar belgilanadi."""
    if not CT_GROUP_BEFORE_ON or not COORD_MSG_ON or not await coord_group_id():
        return
    n = now.replace(tzinfo=None)
    lo, hi = n.strftime(CT_FMT), (n + timedelta(minutes=CT_GROUP_BEFORE_MIN)).strftime(CT_FMT)
    tasks = await db.fetch("SELECT * FROM coord_tasks WHERE due_at > ? AND due_at <= ?", lo, hi)
    if not tasks:
        return
    people = {p_["id"]: p_["name"] for p_ in await coord_people()}
    for t in tasks:
        if t["id"] in await db.jobs_done_set("ct_gbefore", t["due_at"]):
            continue
        await db.mark_job("ct_gbefore", t["id"], t["due_at"])
        try:                                           # muddatga 1 soatdan kam qolib yaratilgan — e'lonning o'zi yetarli
            if datetime.strptime(t["created_at"] or "", CT_FMT) > datetime.strptime(t["due_at"], CT_FMT) - timedelta(minutes=CT_GROUP_BEFORE_MIN + 10):
                continue
        except ValueError:
            pass
        us = await db.fetch("SELECT user_id, status FROM coord_task_users WHERE task_id=?", t["id"])
        late = sorted(((u["user_id"], people.get(u["user_id"]) or NAMES.get(u["user_id"]) or "Koordinator") for u in us if u["status"] != "done"), key=lambda x: x[1])
        if not late:
            continue
        await _coord_group_send(bot, ct_group_before_text(dict(t), late, len(us)), await ct_topic(bot, dict(t)))


async def coord_tick(bot, now: datetime):
    """Har daqiqa: takrorlanadigan topshiriqlarning keyingisi; muddatga va majlisga 30 daqiqa qolganda eslatma."""
    await ct_spawn(bot, now)
    if not COORD_MSG_ON:
        return
    await ct_group_before_tick(bot, now)
    n = now.replace(tzinfo=None)
    lo, hi = n.strftime(CT_FMT), (n + timedelta(minutes=30)).strftime(CT_FMT)
    for r in await db.fetch("SELECT t.id, t.title, t.due_at, u.user_id FROM coord_tasks t JOIN coord_task_users u ON u.task_id = t.id "
                            "WHERE u.status != 'done' AND u.r30 = 0 AND t.due_at > ? AND t.due_at <= ?", lo, hi):
        await db.execute("UPDATE coord_task_users SET r30=1 WHERE task_id=? AND user_id=?", r["id"], r["user_id"])
        await _coord_send(bot, r["user_id"], f"⏰ <b>30 daqiqa qoldi</b>\n\n📌 {esc(r['title'])}\nMuddat: soat {r['due_at'][11:16]}.\n\n"
                                             f"Bajargan bo‘lsangiz, «✅ Bajardim» tugmasini bosing.", ct_keyboard(r["id"]))
    for m in await db.fetch("SELECT * FROM meetings WHERE cancelled=0 AND at > ? AND at <= ?", lo, hi):
        us = await db.fetch("SELECT user_id FROM meeting_users WHERE meeting_id=? AND r30=0", m["id"])
        if not us:
            continue
        await db.execute("UPDATE meeting_users SET r30=1 WHERE meeting_id=?", m["id"])
        text = f"⏰ <b>30 daqiqadan keyin majlis</b>\n\n{esc(m['title'])}\n🕒 Soat {m['at'][11:16]}" + (f"\n📍 {esc(m['place'])}" if m["place"] else "")
        for r in us:
            await _coord_send(bot, r["user_id"], text)
        await _coord_group_send(bot, text, await coord_topic(bot, "meet", "🗓 Majlislar"))


@router.message(Command("koordinatorlar"), F.chat.type.in_(GROUP_TYPES))
async def cmd_coord_group(message: Message, bot: Bot):
    """Bosh koordinator guruhda /koordinatorlar yozadi — shu guruh koordinatorlar guruhi bo'ladi (sinf guruhi sifatida ro'yxatga olinmaydi)."""
    if not is_director(message.from_user.id):
        return
    chat = message.chat
    g = await db.get_group_any(chat.id)
    if g and g["status"] == "approved" and await db.fetchrow("SELECT 1 AS x FROM children WHERE group_id=?", chat.id):
        return                                    # sinf guruhini adashib koordinatorlar guruhiga aylantirmaymiz
    await set_coord_group(bot, chat.id, chat.title or "Koordinatorlar")


# ---------------------------- Rejalarim (koordinator va bosh koordinator) ----------------------------
# Kelajakdagi ish: matn + sana va soat. Bot 1 kun qolganda va 1 soat qolganda shaxsan eslatadi.
# Xotirada saqlanadi (har daqiqa bazaga murojaat qilinmaydi); yuborilgani bazada belgilanadi.
_todos: dict = {}          # id -> {"id", "user_id", "text", "due_at", "r1d", "r1h"} (faqat bajarilmaganlar)
TODO_FMT = "%Y-%m-%d %H:%M"


def _todo_flags(due: datetime, now: datetime) -> tuple:
    """Yaratish/o'zgartirish paytida: muddatgacha 1 kundan kam qolgan bo'lsa — 1 kunlik eslatma kerak emas, va h.k."""
    left = due - now
    return int(left <= timedelta(days=1)), int(left <= timedelta(hours=1))


async def load_todos():
    _todos.clear()
    for r in await db.fetch("SELECT id, user_id, text, due_at, r1d, r1h FROM todos WHERE done=0 AND due_at != ''"):
        _todos[r["id"]] = dict(r)


async def _todo_access(request):
    uid = request["user"].id
    if is_director(uid) or await teacher_groups(request.app["bot"], uid):
        return uid
    raise ApiError("Rejalar bo‘limi koordinatorlar va bosh koordinator uchun.", 403)


TODO_QUADS = {1: ["Muhim va shoshilinch", "#E5533D", "hozir qiling"], 2: ["Muhim, shoshilinch emas", "#2E9E5B", "rejalashtiring"],
              3: ["Shoshilinch, muhim emas", "#F2B544", "topshiring"], 4: ["Keyinroq", "#9AA0A6", "kamaytiring"]}
TODO_STATUS = {"todo": ["Rejada", "○"], "doing": ["Jarayonda", "◐"], "wait": ["Kutilmoqda", "⏸"], "done": ["Bajarildi", "●"]}
TODO_REPEAT = {"daily": "Har kuni", "weekdays": "Ish kunlari", "weekly": "Har hafta", "monthly": "Har oy"}
TODO_TOP_MAX = 3


def _parse_due(v) -> datetime:
    try:
        d = datetime.strptime(str(v or "").strip()[:16].replace("T", " "), TODO_FMT)
    except ValueError:
        raise ApiError("Sana va soatni tanlang.")
    if d <= now_local().replace(tzinfo=None):
        raise ApiError("Vaqt o‘tib ketgan — keyingi sanani tanlang.")
    if d > now_local().replace(tzinfo=None) + timedelta(days=400):
        raise ApiError("Juda uzoq sana.")
    return d


def _due_dt(due_at):
    """'' — muddatsiz; 'YYYY-MM-DD' — faqat sana (eslatma uchun 09:00); 'YYYY-MM-DD HH:MM'."""
    s_ = str(due_at or "")
    try:
        return datetime.strptime(s_, TODO_FMT) if len(s_) > 10 else (datetime.strptime(s_, "%Y-%m-%d").replace(hour=9) if s_ else None)
    except ValueError:
        return None


def _cl(v) -> list:
    try:
        x = json.loads(v or "[]")
        return [{"t": str(i.get("t") or "")[:200], "d": bool(i.get("d"))} for i in x if isinstance(i, dict) and i.get("t")][:30]
    except (ValueError, TypeError, AttributeError):
        return []


def _todo_next(due: date, rp: str) -> date:
    if rp == "daily":
        return due + timedelta(days=1)
    if rp == "weekdays":
        n = due + timedelta(days=1)
        while n.weekday() >= 6:          # yakshanba — dam olish (maktabda shanba ish kuni)
            n += timedelta(days=1)
        return n
    if rp == "weekly":
        return due + timedelta(days=7)
    y, m = (due.year + (due.month // 12), due.month % 12 + 1)
    return due.replace(year=y, month=m, day=min(due.day, calendar.monthrange(y, m)[1]))


def _todo_out(r: dict, spent=None) -> dict:
    cl = _cl(r.get("checklist"))
    st = r.get("status") if r.get("status") in TODO_STATUS else ("done" if r["done"] else "todo")
    due_at = r["due_at"] or ""
    t = today()
    return {"id": r["id"], "text": r["text"], "title": r["text"], "due_at": due_at, "done": st == "done",
            "due": due_at[:10] or None, "time": due_at[11:16] or None, "note": r.get("note") or "", "project": r.get("project") or "",
            "quad": r.get("quad") or 2, "status": st, "done_at": r.get("done_at"), "created": (r.get("created_at") or "")[:10],
            "overdue": st != "done" and bool(due_at) and due_at[:10] < t, "checklist": cl, "cl_done": sum(1 for c in cl if c["d"]),
            "est": r.get("est"), "spent": (spent or {}).get(r["id"], 0), "repeat": r.get("repeat") if r.get("repeat") in TODO_REPEAT else None,
            "top": r.get("top") == t and st != "done", "waiting": r.get("waiting") or ""}


def _todo_mem(r: dict):
    """Eslatma xotirasi: faqat bajarilmagan va muddati (sana) borlar."""
    if r["done"] or not (r["due_at"] or ""):
        _todos.pop(r["id"], None)
    else:
        _todos[r["id"]] = {"id": r["id"], "user_id": r["user_id"], "text": r["text"], "due_at": r["due_at"], "r1d": r["r1d"], "r1h": r["r1h"]}


async def api_todos_get(request: web.Request):
    """Rejalarim (2-botdagi «Ish» kabi): ishlar, muhimlik matritsasi, holatlar, loyihalar, fokus, kundalik va haftalik sharh."""
    uid = await _todo_access(request)
    if fam_work(uid):
        return await fw_get(request)
    t = now_local().date()
    t_s = t.isoformat()
    spent = {r["todo_id"]: r["m"] for r in await db.fetch("SELECT todo_id, SUM(minutes) AS m FROM todo_focus WHERE user_id=? AND todo_id IS NOT NULL GROUP BY todo_id", uid)}
    open_ = [_todo_out(dict(r), spent) for r in await db.fetch("SELECT * FROM todos WHERE user_id=? AND done=0 ORDER BY CASE WHEN due_at='' THEN 1 ELSE 0 END, due_at, id", uid)]
    done = [_todo_out(dict(r), spent) for r in await db.fetch("SELECT * FROM todos WHERE user_id=? AND done=1 ORDER BY COALESCE(done_at, due_at) DESC LIMIT 60", uid)]
    allx = open_ + done
    week0 = (t - timedelta(days=6)).isoformat()
    fm = {r["day"]: r["m"] for r in await db.fetch("SELECT day, SUM(minutes) AS m FROM todo_focus WHERE user_id=? AND day >= ? GROUP BY day",
                                                  uid, (t - timedelta(days=29)).isoformat())}
    days7 = []
    for k in range(7):
        d_ = t - timedelta(days=6 - k)
        days7.append({"day": d_.isoformat(), "wd": WD_SHORT[d_.weekday()], "min": fm.get(d_.isoformat(), 0),
                      "done": sum(1 for x in done if (x["done_at"] or "")[:10] == d_.isoformat())})
    streak, d_ = 0, t
    if not fm.get(d_.isoformat()):
        d_ -= timedelta(days=1)
    while fm.get(d_.isoformat()):
        streak += 1
        d_ -= timedelta(days=1)
    projects: dict = {}
    for x in allx:
        if x["project"]:
            p_ = projects.setdefault(x["project"], {"name": x["project"], "total": 0, "done": 0, "overdue": 0})
            p_["total"] += 1; p_["done"] += x["status"] == "done"; p_["overdue"] += x["overdue"]
    note = await db.fetchrow("SELECT * FROM todo_notes WHERE user_id=? AND day=?", uid, t_s)
    notes = [{"day": r["day"], "done": r["done"] or "", "learned": r["learned"] or "", "plan": r["plan"] or ""}
             for r in await db.fetch("SELECT * FROM todo_notes WHERE user_id=? ORDER BY day DESC LIMIT 14", uid)]
    ws = t - timedelta(days=t.weekday())
    wk = f"{ws.isocalendar()[0]}-W{ws.isocalendar()[1]:02d}"
    wf = await db.fetch("SELECT minutes, todo_id FROM todo_focus WHERE user_id=? AND day >= ?", uid, ws.isoformat())
    pmin: dict = {}
    for r in wf:
        p_ = next((x["project"] for x in allx if x["id"] == r["todo_id"]), "") or "Loyihasiz"
        pmin[p_] = pmin.get(p_, 0) + r["minutes"]
    rv = await db.fetchrow("SELECT * FROM todo_review WHERE user_id=? AND week=?", uid, wk)
    review = {"week": wk, "from": ws.isoformat(), "to": (ws + timedelta(days=6)).isoformat(),
              "done": [x["title"] for x in done if (x["done_at"] or "")[:10] >= ws.isoformat()][:15],
              "focus": sum(r["minutes"] for r in wf), "projects": sorted(([k, v] for k, v in pmin.items()), key=lambda x: -x[1]),
              "overdue": [x["title"] for x in open_ if x["overdue"]][:10],
              "wins": (rv or {}).get("wins") or "", "issues": (rv or {}).get("issues") or "", "next": (rv or {}).get("nxt") or ""}
    return web.json_response({
        "items": open_, "done": done, "now": now_local().strftime(TODO_FMT), "today": t_s,
        "quads": TODO_QUADS, "statuses": TODO_STATUS, "repeats": TODO_REPEAT, "top_max": TODO_TOP_MAX, "review": review,
        "stats": {"open": len(open_), "overdue": sum(1 for x in open_ if x["overdue"]), "today": sum(1 for x in open_ if x["due"] == t_s),
                  "doing": sum(1 for x in open_ if x["status"] == "doing"), "wait": sum(1 for x in open_ if x["status"] == "wait"),
                  "done_week": sum(1 for x in done if (x["done_at"] or "")[:10] >= week0), "top": sum(1 for x in open_ if x["top"]),
                  "focus_today": fm.get(t_s, 0), "focus_week": sum(v for k, v in fm.items() if k >= week0), "focus_streak": streak,
                  "focus_month": sum(fm.values())},
        "days": days7, "projects": sorted(projects.values(), key=lambda p_: -p_["total"]),
        "note": {"done": note["done"] or "", "learned": note["learned"] or "", "plan": note["plan"] or ""} if note else None, "notes": notes})


def _todo_fields(body: dict, r=None) -> dict:
    """Formadan: title|text, note, project, quad, due (sana) + time | due ('YYYY-MM-DD HH:MM'), status, checklist, est, repeat, waiting."""
    text = " ".join(str(body.get("title") if body.get("title") is not None else body.get("text") if body.get("text") is not None else (r["text"] if r else "")).split())[:500]
    if len(text) < 2:
        raise ApiError("Nima qilmoqchi ekaningizni yozing.")
    f = {"text": text}
    if "due" in body or "time" in body or r is None:
        raw, tm = str(body.get("due") or "").strip().replace("T", " "), str(body.get("time") or "").strip()[:5]
        if len(raw) > 10:                                   # eski shakl: "YYYY-MM-DD HH:MM"
            f["due_at"] = _parse_due(raw).strftime(TODO_FMT)
        elif raw:
            try:
                dd = datetime.strptime(raw, "%Y-%m-%d").date()
            except ValueError:
                raise ApiError("Sanani to‘g‘ri tanlang.")
            if tm:
                if not re.match(r"^\d{2}:\d{2}$", tm):
                    raise ApiError("Soatni to‘g‘ri tanlang.")
                f["due_at"] = f"{dd.isoformat()} {tm}"
            else:
                f["due_at"] = dd.isoformat()
            if dd > now_local().date() + timedelta(days=400):
                raise ApiError("Juda uzoq sana.")
        else:
            f["due_at"] = ""
    for k, n_ in (("note", 1000), ("project", 60), ("waiting", 80)):
        if k in body:
            v = str(body.get(k) or "").strip() if k == "note" else " ".join(str(body.get(k) or "").split())
            f[k] = v[:n_] or None
    if "quad" in body:
        f["quad"] = int(body["quad"]) if str(body.get("quad")) in ("1", "2", "3", "4") else 2
    if "status" in body:
        f["status"] = body["status"] if body.get("status") in TODO_STATUS else "todo"
    if "est" in body:
        try:
            f["est"] = max(0, min(6000, int(body.get("est") or 0))) or None
        except (TypeError, ValueError):
            f["est"] = None
    if "repeat" in body:
        f["repeat"] = body["repeat"] if body.get("repeat") in TODO_REPEAT else None
        if f["repeat"] and not (f.get("due_at", r["due_at"] if r else "")):
            raise ApiError("Takrorlanadigan ish uchun muddat (sana) qo‘ying.")
    if "checklist" in body:
        old = {c["t"]: c["d"] for c in _cl(r["checklist"])} if r else {}
        raw = body.get("checklist")
        if isinstance(raw, str):
            raw = [{"t": ln.strip(" -•\t"), "d": old.get(ln.strip(" -•\t"), False)} for ln in raw.splitlines() if ln.strip(" -•\t")]
        cl = _cl(json.dumps(raw if isinstance(raw, list) else []))
        f["checklist"] = json.dumps(cl, ensure_ascii=False) if cl else None
    return f


async def api_todos_create(request: web.Request):
    uid = await _todo_access(request)
    body = await request.json()
    if fam_work(uid):
        return await fw_create(request, body)
    f = _todo_fields(body)
    now = now_local().replace(tzinfo=None)
    dt = _due_dt(f["due_at"])
    if dt and len(f["due_at"]) > 10 and dt <= now:
        raise ApiError("Vaqt o‘tib ketgan — keyingi sanani tanlang.")
    r1d, r1h = _todo_flags(dt, now) if dt else (1, 1)
    if len(f["due_at"]) == 10:
        r1h = 1                                              # faqat sana — soatlik eslatma yo'q
    n = await db.fetchrow("SELECT COUNT(*) AS n FROM todos WHERE user_id=? AND done=0", uid)
    if n and n["n"] >= 300:
        raise ApiError("Bajarilmagan rejalar juda ko‘p (300 ta). Avval eskilarini belgilang.")
    st = f.get("status", "todo")
    if body.get("top"):
        k_ = await db.fetchrow("SELECT COUNT(*) AS n FROM todos WHERE user_id=? AND top=? AND done=0", uid, today())
        if k_ and k_["n"] >= TODO_TOP_MAX:
            raise ApiError(f"Kuniga eng ko‘pi {TODO_TOP_MAX} ta asosiy ish — avval bittasini olib tashlang.")
    row = await db.insert_returning(
        "INSERT INTO todos(user_id, text, due_at, created_at, r1d, r1h, done, note, project, quad, status, checklist, est, repeat, waiting, top, done_at) "
        "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
        uid, f["text"], f["due_at"], now.strftime(TODO_FMT), r1d, r1h, int(st == "done"), f.get("note"), f.get("project"), f.get("quad", 2), st,
        f.get("checklist"), f.get("est"), f.get("repeat"), f.get("waiting") if st == "wait" else None, today() if body.get("top") else None,
        now.strftime(TODO_FMT) if st == "done" else None)
    _todo_mem(dict(await db.fetchrow("SELECT * FROM todos WHERE id=?", row["id"])))
    return web.json_response({"ok": True, "id": row["id"]})


async def _todo_repeat(uid, r: dict):
    """Takrorlanadigan ish bajarilganda — keyingisi o'zi yaratiladi (qadamlar belgisiz)."""
    if r.get("repeat") not in TODO_REPEAT or not (r["due_at"] or ""):
        return None
    d0 = datetime.strptime(r["due_at"][:10], "%Y-%m-%d").date()
    nd = _todo_next(d0, r["repeat"])
    while nd < now_local().date():
        nd = _todo_next(nd, r["repeat"])
    due_at = nd.isoformat() + (r["due_at"][10:] if len(r["due_at"]) > 10 else "")
    cl = [{"t": c["t"], "d": False} for c in _cl(r.get("checklist"))]
    now = now_local().replace(tzinfo=None)
    dt = _due_dt(due_at)
    r1d, r1h = _todo_flags(dt, now) if dt else (1, 1)
    if len(due_at) == 10:
        r1h = 1
    row = await db.insert_returning(
        "INSERT INTO todos(user_id, text, due_at, created_at, r1d, r1h, done, note, project, quad, status, checklist, est, repeat) "
        "VALUES(?, ?, ?, ?, ?, ?, 0, ?, ?, ?, 'todo', ?, ?, ?) RETURNING id", uid, r["text"], due_at, now.strftime(TODO_FMT), r1d, r1h,
        r.get("note"), r.get("project"), r.get("quad") or 2, json.dumps(cl, ensure_ascii=False) if cl else None, r.get("est"), r["repeat"])
    await db.execute("UPDATE todos SET repeat=NULL WHERE id=?", r["id"])
    _todo_mem(dict(await db.fetchrow("SELECT * FROM todos WHERE id=?", row["id"])))
    return nd.isoformat()


async def _todo_set_status(uid, r: dict, st: str):
    now_s = now_local().strftime(TODO_FMT)
    await db.execute("UPDATE todos SET status=?, done=?, done_at=? WHERE id=?", st, int(st == "done"), now_s if st == "done" else None, r["id"])
    _todo_mem(dict(await db.fetchrow("SELECT * FROM todos WHERE id=?", r["id"])))
    if st == "done" and not r["done"]:
        return await _todo_repeat(uid, r)
    return None


async def api_todos_update(request: web.Request):
    """{done: bool} | {status} | {top} | {check: i} | {delete: true} | to'liq tahrir {title|text, due, time, ...}"""
    uid = await _todo_access(request)
    tid = _int(request.match_info["todo_id"])
    if fam_work(uid):
        return await fw_update(request, tid, await request.json())
    r = await db.fetchrow("SELECT * FROM todos WHERE id=? AND user_id=?", tid, uid)
    if not r:
        raise ApiError("Reja topilmadi.", 404)
    r = dict(r)
    body = await request.json()
    if body.get("delete"):
        await db.execute("DELETE FROM todos WHERE id=?", tid)
        _todos.pop(tid, None)
        return web.json_response({"ok": True})
    nxt = None
    if "done" in body and set(body) <= {"done"}:
        nxt = await _todo_set_status(uid, r, "done" if body.get("done") else "todo")
        return web.json_response({"ok": True, "next": nxt})
    if set(body) <= {"status"}:
        st = body.get("status") if body.get("status") in TODO_STATUS else "todo"
        nxt = await _todo_set_status(uid, r, st)
        return web.json_response({"ok": True, "next": nxt})
    if set(body) <= {"top"}:
        if body.get("top"):
            n = await db.fetchrow("SELECT COUNT(*) AS n FROM todos WHERE user_id=? AND top=? AND done=0 AND id != ?", uid, today(), tid)
            if n and n["n"] >= TODO_TOP_MAX:
                raise ApiError(f"Kuniga eng ko‘pi {TODO_TOP_MAX} ta asosiy ish — avval bittasini olib tashlang.")
        await db.execute("UPDATE todos SET top=? WHERE id=?", today() if body.get("top") else None, tid)
        return web.json_response({"ok": True})
    if set(body) <= {"check"}:
        cl = _cl(r.get("checklist"))
        try:
            i = int(body.get("check"))
        except (TypeError, ValueError):
            i = -1
        if not 0 <= i < len(cl):
            raise ApiError("Qadam topilmadi.", 404)
        cl[i]["d"] = not cl[i]["d"]
        await db.execute("UPDATE todos SET checklist=? WHERE id=?", json.dumps(cl, ensure_ascii=False), tid)
        return web.json_response({"ok": True, "checklist": cl})
    f = _todo_fields(body, r)
    if "due_at" in f and f["due_at"] != r["due_at"]:
        dt = _due_dt(f["due_at"])
        f["r1d"], f["r1h"] = _todo_flags(dt, now_local().replace(tzinfo=None)) if dt else (1, 1)
        if len(f["due_at"]) == 10:
            f["r1h"] = 1
    st = f.get("status", r.get("status") or ("done" if r["done"] else "todo"))
    if "status" in f:
        f["done"] = int(st == "done")
        f["done_at"] = (r.get("done_at") or now_local().strftime(TODO_FMT)) if st == "done" else None
    if st != "wait" and "status" in f:
        f["waiting"] = None
    cols = list(f)
    await db.execute(f"UPDATE todos SET {', '.join(c + '=?' for c in cols)} WHERE id=?", *[f[c] for c in cols], tid)
    new = dict(await db.fetchrow("SELECT * FROM todos WHERE id=?", tid))
    _todo_mem(new)
    if st == "done" and not r["done"]:
        nxt = await _todo_repeat(uid, new)
    return web.json_response({"ok": True, "next": nxt})


async def api_todos_focus(request: web.Request):
    uid = await _todo_access(request)
    body = await request.json()
    if fam_work(uid):
        await fam_merge_todos(fam_work(uid), uid)
        return web.json_response(await fam_call(request, "f_work_focus", {"minutes": body.get("minutes"), "task_id": body.get("todo_id") or body.get("task_id")}))
    try:
        m = int(body.get("minutes") or 0)
    except (TypeError, ValueError):
        m = 0
    if not 1 <= m <= 600:
        raise ApiError("Necha daqiqa ishlaganingizni yozing (1–600).")
    tid = body.get("todo_id") or body.get("task_id")
    if tid and not await db.fetchrow("SELECT id FROM todos WHERE id=? AND user_id=?", _int(tid), uid):
        tid = None
    await db.execute("INSERT INTO todo_focus(user_id, day, minutes, todo_id, created_at) VALUES(?, ?, ?, ?, ?)", uid, today(), m,
                     _int(tid) if tid else None, now_local().strftime(TODO_FMT))
    return web.json_response({"ok": True})


async def api_todos_note(request: web.Request):
    uid = await _todo_access(request)
    body = await request.json()
    if fam_work(uid):
        await fam_merge_todos(fam_work(uid), uid)
        return web.json_response(await fam_call(request, "f_work_note", {"day": today(), **{k: body.get(k) for k in ("done", "learned", "plan")}}))
    f = {k: str(body.get(k) or "").strip()[:2000] or None for k in ("done", "learned", "plan")}
    await db.execute("INSERT INTO todo_notes(user_id, day, done, learned, plan) VALUES(?, ?, ?, ?, ?) ON CONFLICT(user_id, day) DO UPDATE SET "
                     "done=excluded.done, learned=excluded.learned, plan=excluded.plan", uid, today(), f["done"], f["learned"], f["plan"])
    return web.json_response({"ok": True})


async def api_todos_review(request: web.Request):
    uid = await _todo_access(request)
    body = await request.json()
    if fam_work(uid):
        await fam_merge_todos(fam_work(uid), uid)
        return web.json_response(await fam_call(request, "f_work_review", {k: body.get(k) for k in ("wins", "issues", "next")}))
    t = now_local().date()
    ws = t - timedelta(days=t.weekday())
    wk = f"{ws.isocalendar()[0]}-W{ws.isocalendar()[1]:02d}"
    f = {k: str(body.get(k) or "").strip()[:2000] or None for k in ("wins", "issues", "next")}
    await db.execute("INSERT INTO todo_review(user_id, week, wins, issues, nxt) VALUES(?, ?, ?, ?, ?) ON CONFLICT(user_id, week) DO UPDATE SET "
                     "wins=excluded.wins, issues=excluded.issues, nxt=excluded.nxt", uid, wk, f["wins"], f["issues"], f["next"])
    return web.json_response({"ok": True})


# ---------------------------- Oila boti bilan umumiy ish ro'yxati ----------------------------
# Ikkala botda ham bor odam (oila botida er-xotin ro'yxatida — FAMILY_IDS) uchun «Rejalarim» va oila botidagi «Ish» — bitta ro'yxat
# (oila bazasidagi work_tasks). Har ishning belgisi: 🏫 maktab (scope='school') yoki 🏠 oila. Maktab ilovasidan qo'shilgani — 🏫.
# Maktabdagi eski rejalar birinchi ochilganda bir marta ko'chiriladi (maktab bazasida zaxira bo'lib qoladi).
async def school_staff(uid) -> bool:
    """Oila boti uchun: bu odam maktab botida xodimmi (bosh koordinator, kuzatuvchi yoki koordinator)."""
    return is_director(uid) or is_viewer(uid) or bool(await db.fetchrow("SELECT 1 AS x FROM coordinators WHERE user_id=?", uid))


def fam_work(uid):
    m = fam_mod(uid)
    try:
        return m if m and int(uid) in m.FAMILY_IDS else None
    except Exception:
        return None


def _fw_due(body: dict):
    """Maktab shakli: due ('YYYY-MM-DD' yoki eski 'YYYY-MM-DD HH:MM') + time → (sana, soat)."""
    raw, tm = str(body.get("due") or "").strip().replace("T", " "), str(body.get("time") or "").strip()[:5]
    if len(raw) > 10:
        raw, tm = raw[:10], raw[11:16]
    return raw or None, tm or None


def _fw_out(x: dict) -> dict:
    due_at = (x.get("due") or "") + (f" {x['time']}" if x.get("due") and x.get("time") else "")
    return {**x, "text": x["title"], "due_at": due_at, "done": x["status"] == "done", "scope": x.get("scope") or "home"}


async def fam_merge_todos(m, uid):
    """Bir marta: maktabdagi «Rejalarim» (ishlar, fokus, kundalik, haftalik sharh) oila botidagi umumiy ro'yxatga 🏫 belgisi bilan ko'chadi."""
    key = f"fam_todos:{uid}"
    if await db.fetchrow("SELECT 1 AS x FROM settings WHERE key=?", key):
        return 0
    ids: dict = {}
    for r in await db.fetch("SELECT * FROM todos WHERE user_id=? ORDER BY id", uid):
        r = dict(r)
        due, tm = (r["due_at"] or "")[:10] or None, (r["due_at"] or "")[11:16] or None
        st = r.get("status") if r.get("status") in TODO_STATUS else ("done" if r["done"] else "todo")
        ids[r["id"]] = await m.db.insert(
            "INSERT INTO work_tasks(user_id, title, note, project, quad, due, due_time, status, created_at, done_at, checklist, est, repeat, waiting, top, scope) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'school') RETURNING id", uid, r["text"], r.get("note"), r.get("project"), r.get("quad") or 2,
            due, tm, st, r["created_at"], r.get("done_at") or (r["created_at"] if st == "done" else None), r.get("checklist"), r.get("est"),
            r.get("repeat") if st != "done" else None, r.get("waiting"), r.get("top"))
    for f in await db.fetch("SELECT * FROM todo_focus WHERE user_id=? ORDER BY id", uid):
        await m.db.execute("INSERT INTO work_focus(user_id, day, minutes, task_id, created_at) VALUES(?, ?, ?, ?, ?)", uid, f["day"], f["minutes"],
                           ids.get(f["todo_id"]), f["created_at"])
    for n in await db.fetch("SELECT * FROM todo_notes WHERE user_id=?", uid):
        old = await m.db.fetchrow("SELECT * FROM work_notes WHERE user_id=? AND day=?", uid, n["day"])
        j = lambda k: "\n".join(x for x in ((old or {}).get(k), n[k]) if x) or None
        await m.db.execute("INSERT INTO work_notes(user_id, day, done, learned, plan) VALUES(?, ?, ?, ?, ?) ON CONFLICT(user_id, day) DO UPDATE SET "
                           "done=excluded.done, learned=excluded.learned, plan=excluded.plan", uid, n["day"], j("done"), j("learned"), j("plan"))
    for rv in await db.fetch("SELECT * FROM todo_review WHERE user_id=?", uid):
        k_ = f"wreview:{uid}:{rv['week']}"
        if not await m.kv_get(k_):
            await m.kv_set(k_, json.dumps({"wins": rv["wins"] or "", "issues": rv["issues"] or "", "next": rv["nxt"] or ""}, ensure_ascii=False))
    await db.execute("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO NOTHING", key,
                     json.dumps({"at": now_local().isoformat(timespec="seconds"), "todos": len(ids)}))
    if ids:
        logging.info("Umumiy ish ro'yxati: %s ning %s ta rejasi oila botiga ko'chirildi", uid, len(ids))
    return len(ids)


async def fw_get(request):
    uid = request["user"].id
    await fam_merge_todos(fam_work(uid), uid)
    r = await fam_call(request, "f_work", None)
    items = [_fw_out(x) for x in r["items"]]
    open_ = sorted([x for x in items if not x["done"]], key=lambda x: (not x["due_at"], x["due_at"], x["id"]))
    done = sorted([x for x in items if x["done"]], key=lambda x: x.get("done_at") or x["due_at"], reverse=True)[:60]
    return web.json_response({"items": open_, "done": done, "now": now_local().strftime(TODO_FMT), "today": today(), "shared": True,
                              "quads": TODO_QUADS, "statuses": TODO_STATUS, "repeats": TODO_REPEAT, "top_max": TODO_TOP_MAX,
                              **{k: r[k] for k in ("review", "stats", "days", "projects", "note", "notes")}})


_FW_KEYS = ("note", "project", "quad", "status", "checklist", "est", "repeat", "waiting")


async def fw_create(request, body):
    uid = request["user"].id
    await fam_merge_todos(fam_work(uid), uid)
    due, tm = _fw_due(body)
    fb = {"title": body.get("title") if body.get("title") is not None else body.get("text"), "due": due, "time": tm,
          "scope": body.get("scope") if body.get("scope") in ("school", "home") else "school",
          **{k: body[k] for k in _FW_KEYS if k in body}}
    if body.get("top"):
        fb["top"] = True
    return web.json_response(await fam_call(request, "f_work_save", fb))


async def fw_update(request, tid, body):
    uid = request["user"].id
    m = fam_work(uid)
    await fam_merge_todos(m, uid)
    if body.get("delete"):
        return web.json_response(await fam_call(request, "f_work_save", {"id": tid, "delete": True}))
    if "done" in body and set(body) <= {"done"}:
        return web.json_response(await fam_call(request, "f_work_save", {"id": tid, "status": "done" if body.get("done") else "todo"}))
    for one in ("status", "top", "check"):
        if one in body and set(body) <= {one}:
            return web.json_response(await fam_call(request, "f_work_save", {"id": tid, one: body[one]}))
    r = await m.db.fetchrow("SELECT * FROM work_tasks WHERE id=? AND user_id=?", tid, uid)
    if not r:
        raise ApiError("Reja topilmadi.", 404)
    fb = {"id": tid, "title": r["title"], "note": r["note"], "project": r["project"], "quad": r["quad"] or 2, "due": r["due"], "time": r["due_time"],
          "status": r["status"], "checklist": m._wjson(r["checklist"]), "est": r["est"], "repeat": r["repeat"], "waiting": r["waiting"]}
    if "title" in body or "text" in body:
        fb["title"] = body.get("title") if body.get("title") is not None else body.get("text")
    if "due" in body or "time" in body:
        fb["due"], fb["time"] = _fw_due(body)
    fb.update({k: body[k] for k in _FW_KEYS if k in body})
    if body.get("scope") in ("school", "home"):
        fb["scope"] = body["scope"]
    return web.json_response(await fam_call(request, "f_work_save", fb))


async def fam_todo_tick(bot: Bot, now: datetime):
    """🏫 belgili umumiy ishlar uchun maktab botidagidek eslatma: 1 kun va 1 soat qolganda (oila botidagi «sent» jadvalida belgilanadi)."""
    m = fam_mod()
    if not m:
        return
    users = [u for u in m.FAMILY_IDS if fam_work(u)]
    if not users:
        return
    now = now.replace(tzinfo=None)
    d0 = now.date()
    marks = ",".join("?" * len(users))
    rows = await m.db.fetch(f"SELECT id, user_id, title, due, due_time FROM work_tasks WHERE scope='school' AND status != 'done' AND due IS NOT NULL "
                            f"AND due BETWEEN ? AND ? AND user_id IN ({marks})", d0.isoformat(), (d0 + timedelta(days=2)).isoformat(), *users)
    for r in rows:
        due_at = r["due"] + (f" {r['due_time']}" if r["due_time"] else "")
        due = _due_dt(due_at)
        if not due:
            continue
        left = due - now
        kind = "r1h" if timedelta(0) < left <= timedelta(hours=1) else "r1d" if timedelta(hours=1) < left <= timedelta(days=1) else None
        if not kind:
            continue
        k1, kd = f"sch_r1h:{r['id']}:{due_at}", f"sch_r1d:{r['id']}:{due_at}"
        if await m.db.fetchrow("SELECT key FROM sent WHERE key=?", k1) or (kind == "r1d" and await m.db.fetchrow("SELECT key FROM sent WHERE key=?", kd)):
            continue
        for k_ in ((k1, kd) if kind == "r1h" else (kd,)):
            await m.db.execute("INSERT INTO sent(key, day) VALUES(?, ?) ON CONFLICT DO NOTHING", k_, d0.isoformat())
        if kind == "r1h":
            text = f"⏰ <b>1 soat qoldi</b> — soat {due.strftime('%H:%M')}\n\n📝 {esc(r['title'])}"
        else:
            text = f"📅 <b>Eslatma: 1 kun qoldi</b>\n\n📝 {esc(r['title'])}\n\n🗓 {_todo_when(due, bool(r['due_time']))}"
        if kind == "r1d" and not r["due_time"] and left <= timedelta(0):
            continue
        try:
            await bot.send_message(r["user_id"], text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
                text="☑️ Bajarildi deb belgilash", callback_data=f"ftd:{r['id']}")]]))
        except Exception as e:
            logging.info("Umumiy ish eslatmasi %s ga yetmadi: %s", r["user_id"], e)
        await asyncio.sleep(0.05)


@router.callback_query(F.data.startswith("ftd:"))
async def cb_fam_todo_done(call: CallbackQuery):
    try:
        m = fam_work(call.from_user.id)
        tid = int(call.data.split(":")[1])
        if not m or not await m.db.fetchrow("SELECT id FROM work_tasks WHERE id=? AND user_id=?", tid, call.from_user.id):
            await call.answer("Reja topilmadi.", show_alert=True)
            return
        await m.f_work_save.inner(_FamReq(None, call.from_user.id), {"id": tid, "status": "done"})
        await call.answer("Bajarildi! 👍")
        try:
            await call.message.edit_reply_markup(reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
                text="✅ Bajarildi", callback_data=f"ftd:{tid}")]]))
        except TelegramBadRequest:
            pass
    except Exception:
        logging.exception("Umumiy rejani belgilab bo'lmadi")


def todo_keyboard(tid: int, done: bool = False) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text="✅ Bajarildi" if done else "☑️ Bajarildi deb belgilash", callback_data=f"td:{tid}")]])


def _todo_when(due: datetime, with_time: bool = True) -> str:
    return f"{_uz_day(due.date())}, soat {due.strftime('%H:%M')}" if with_time else _uz_day(due.date())


async def todo_tick(bot: Bot, now: datetime):
    """Har daqiqa: 1 kun / 1 soat qolgan rejalar uchun eslatma (server o'chib qolgan bo'lsa, o'tib ketganlari yuborilmaydi)."""
    if not _todos:
        return
    now = now.replace(tzinfo=None)
    for t in list(_todos.values()):
        due = _due_dt(t["due_at"])
        if not due or fam_work(t["user_id"]):           # umumiy ish ro'yxatiga o'tgan — eslatma u yerdan (fam_todo_tick)
            continue
        left = due - now
        kind = None
        if not t["r1h"] and timedelta(0) < left <= timedelta(hours=1):
            kind = "r1h"
        elif not t["r1d"] and timedelta(hours=1) < left <= timedelta(days=1):
            kind = "r1d"
        if not kind:
            continue
        if kind == "r1h":
            text = f"⏰ <b>1 soat qoldi</b> — soat {due.strftime('%H:%M')}\n\n📝 {esc(t['text'])}"
            t["r1d"] = 1
        else:
            text = f"📅 <b>Eslatma: 1 kun qoldi</b>\n\n📝 {esc(t['text'])}\n\n🗓 {_todo_when(due, len(t['due_at']) > 10)}"
        t[kind] = 1
        await db.execute(f"UPDATE todos SET {kind}=1{', r1d=1' if kind == 'r1h' else ''} WHERE id=?", t["id"])
        try:
            await bot.send_message(t["user_id"], text, reply_markup=todo_keyboard(t["id"]))
        except Exception as e:
            logging.info("Reja eslatmasi %s ga yetmadi: %s", t["user_id"], e)
        await asyncio.sleep(0.05)


@router.callback_query(F.data.startswith("td:"))
async def cb_todo_done(call: CallbackQuery):
    try:
        tid = int(call.data.split(":")[1])
        r = await db.fetchrow("SELECT id FROM todos WHERE id=? AND user_id=?", tid, call.from_user.id)
        if not r:
            await call.answer("Reja topilmadi.", show_alert=True)
            return
        full = dict(await db.fetchrow("SELECT * FROM todos WHERE id=?", tid))
        await _todo_set_status(call.from_user.id, full, "done")
        _todos.pop(tid, None)
        await call.answer("Bajarildi! 👍")
        try:
            await call.message.edit_reply_markup(reply_markup=todo_keyboard(tid, done=True))
        except TelegramBadRequest:
            pass
    except Exception:
        logging.exception("Rejani belgilab bo'lmadi")


# ---------------------------- QR plakat (ota-onalar ulanishi uchun) ----------------------------
def render_qr_poster(title: str, link: str) -> bytes:
    """A4 nisbatidagi plakat: logo, sinf nomi, QR kod va qisqa yo'riqnoma."""
    import io
    from PIL import Image, ImageDraw
    import qrcode
    W, H = 1240, 1754
    orange, orange_d, dark, grey, paper = "#FB8204", "#C25F00", "#1E1E22", "#5F5F66", "#FFFFFF"
    img = Image.new("RGB", (W, H), paper)
    d = ImageDraw.Draw(img)
    HDR = 360
    d.rectangle([0, 0, W, HDR], fill=orange)
    cx = W // 2
    logo = _school_logo()
    if logo:
        white = Image.new("RGBA", logo.size, (255, 255, 255, 255))
        white.putalpha(logo.split()[3])
        sc = min(520 / white.width, (HDR - 80) / white.height)
        white = white.resize((round(white.width * sc), round(white.height * sc)), Image.LANCZOS)
        img.paste(white, (cx - white.width // 2, (HDR - white.height) // 2), white)
    else:
        f = _fit(d, (SCHOOL_NAME or "Maktab").upper(), "sans", 64, 600, W - 160)
        d.text((cx, 165), (SCHOOL_NAME or "Maktab").upper(), font=f, fill="#FFFFFF", anchor="mm")
    f = _fit(d, title, "sans", 92, 700, W - 140)
    d.text((cx, 455), title, font=f, fill=dark, anchor="mm")
    d.text((cx, 535), "Ota-onalar uchun: farzandingizning kunlik vazifalari", font=_font("sans", 36, 500), fill=grey, anchor="mm")
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=2)
    qr.add_data(link)
    qr.make(fit=True)
    q = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    qs = 700
    q = q.resize((qs, qs), Image.NEAREST)
    top = 620
    d.rounded_rectangle([cx - qs // 2 - 30, top - 30, cx + qs // 2 + 30, top + qs + 30], radius=36, outline=orange, width=8)
    img.paste(q, (cx - qs // 2, top))
    y = top + qs + 105
    steps = ["1. Telefon kamerasini QR kodga qarating", "2. Telegram ochiladi — «Start» ni bosing",
             "3. Ilovada farzandingizni ro‘yxatdan tanlang"]
    fs = _font("sans", 42, 500)
    for st in steps:
        d.text((cx, y), st, font=fs, fill=dark, anchor="mm")
        y += 70
    d.text((cx, H - 60), link.replace("https://", ""), font=_font("sans", 30, 400), fill=grey, anchor="mm")
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


async def api_qr(request: web.Request):
    """{group_id} — bitta sinf plakati; {all: true} — bosh koordinator uchun barcha sinflar. Bot shaxsiy chatga yuboradi."""
    from aiogram.types import BufferedInputFile
    body = await request.json()
    bot = request.app["bot"]
    if body.get("all"):
        _require_director(request)
        groups = sorted(await db.all_groups(), key=lambda g: title_key(g["title"]))
    else:
        gid = await _teacher_group(request, body.get("group_id"))
        groups = [await db.get_group(gid)]
    await ensure_fonts()
    sent = 0
    for g in groups:
        link = await create_start_link(bot, f"g{g['chat_id']}")
        try:
            png = await asyncio.to_thread(render_qr_poster, g["title"], link)
        except ImportError:
            raise ApiError("Serverda «qrcode» kutubxonasi o‘rnatilmagan: requirements.txt faylini yangilang.", 500)
        fname = re.sub(r"[^0-9A-Za-zЀ-ӿ]+", "_", g["title"]).strip("_") or "sinf"
        try:
            await bot.send_document(request["user"].id, BufferedInputFile(png, filename=f"QR_{fname}.png"),
                                    caption=f"▣ <b>{esc(g['title'])}</b> — ota-onalar ulanishi uchun QR plakat.\n"
                                            f"Chop eting yoki guruhga yuboring. Havola: {link}")
            sent += 1
        except Exception as e:
            logging.info("QR plakatni yuborib bo'lmadi: %s", e)
            raise ApiError("Faylni yuborib bo‘lmadi. Botga shaxsiy chatda /start yozib, qayta urinib ko‘ring.", 502)
        await asyncio.sleep(0.05)
    return web.json_response({"ok": True, "sent": sent})


async def api_coord_list(request: web.Request):
    _require_director(request)
    rows = {r["group_id"]: r for r in await db.fetch("SELECT * FROM coordinators")}
    staff_bd = {r["user_id"]: r["birthday"] for r in await db.fetch("SELECT user_id, birthday FROM staff_birthdays")}
    out = []
    for g in sorted(await db.all_groups(), key=lambda g: g["title"]):
        c = rows.get(g["chat_id"])
        out.append({"group_id": g["chat_id"], "title": g["title"], "kind": gkind(g["chat_id"]),
                    "coordinator": {"id": c["user_id"], "name": c["name"], "birthday": staff_bd.get(c["user_id"])} if c else None})
    names = {r["user_id"]: r["name"] for r in await db.fetch("SELECT user_id, name FROM users")} if DIRECTOR_IDS else {}
    heads = [{"id": i, "name": names.get(i) or f"ID {i}"} for i in sorted(DIRECTOR_IDS)]
    return web.json_response({"items": out, "directors": len(DIRECTOR_IDS), "heads": heads})


async def api_coord_candidates(request: web.Request):
    _require_director(request)
    gid = _int(request.query.get("group_id"), "group_id")
    if not await db.get_group(gid):
        raise ApiError("Guruh topilmadi.", 404)
    people: dict = {}
    warning = None
    try:
        for m in await request.app["bot"].get_chat_administrators(gid):
            u = m.user
            if not u.is_bot:
                people[u.id] = {"id": u.id, "name": uname(u) or str(u.id),
                                "role": "Guruh admini"}
    except Exception as e:
        logging.warning("Adminlar ro'yxatini olib bo'lmadi (%s): %s", gid, e)
        warning = ("Telegram guruh adminlari ro‘yxatini bermadi. Bot guruhda borligini va admin ekanini tekshiring "
                   "(guruh «supergroup»ga aylangan bo‘lsa, guruhda /ulash ni qayta yozing).")
    kids: dict = {}
    for c in await db.fetch("SELECT c.name, cp.user_id FROM child_parents cp JOIN children c ON c.id = cp.child_id "
                            "WHERE c.group_id=?", gid):
        kids.setdefault(c["user_id"], []).append(c["name"])
    for pid, names in kids.items():
        r = await db.fetchrow("SELECT name AS parent_name FROM users WHERE user_id=?", pid) or \
            await db.fetchrow("SELECT r.parent_name FROM reports r JOIN child_parents cp ON cp.child_id = r.child_id "
                              "WHERE cp.user_id=? AND r.parent_name IS NOT NULL ORDER BY r.day DESC LIMIT 1", pid)
        role = "Ota-ona: " + ", ".join(sorted(names))
        if pid in people:
            people[pid]["role"] += " · " + role
        else:
            people[pid] = {"id": pid, "name": (r["parent_name"] if r and r["parent_name"] else "Ota-ona"), "role": role}
    # guruhdagi tugmani bosib ro'yxatdan o'tganlar (farzandi hali tasdiqlanmagan bo'lsa ham) va so'rov yuborganlar
    for r in await db.fetch("SELECT p.user_id, u.name FROM parent_groups p LEFT JOIN users u ON u.user_id = p.user_id "
                            "WHERE p.group_id=? UNION SELECT l.user_id, COALESCE(u.name, l.parent_name) AS name "
                            "FROM link_requests l LEFT JOIN users u ON u.user_id = l.user_id "
                            "WHERE l.group_id=? AND l.status='pending'", gid, gid):
        if r["user_id"] not in people:
            people[r["user_id"]] = {"id": r["user_id"], "name": r["name"] or f"Foydalanuvchi {r['user_id']}",
                                    "role": "Guruh orqali ro‘yxatdan o‘tgan"}
    cur = await get_coordinator(gid)
    items = sorted(people.values(), key=lambda p: (0 if p["role"].startswith("Guruh admini") else
                                                   (1 if p["role"].startswith("Ota-ona") else 2), p["name"]))
    return web.json_response({"items": items, "current": cur["user_id"] if cur else None, "warning": warning})


async def api_coord_set(request: web.Request):
    _require_director(request)
    body = await request.json()
    gid = _int(body.get("group_id"), "group_id")
    if not await db.get_group(gid):
        raise ApiError("Guruh topilmadi.", 404)
    uid = body.get("user_id")
    if uid is not None:
        uid = _int(uid, "user_id")
    await set_coordinator(request.app["bot"], gid, uid, str(body.get("name") or ""), request["user"].id)
    return web.json_response({"ok": True})


@router.message(Command("koordinator"), F.chat.type.in_(GROUP_TYPES))
async def cmd_coordinator(message: Message, bot: Bot):
    """Direktor guruhda biror xabarga javob qilib /koordinator yozadi — o'sha odam koordinator bo'ladi."""
    if not await db.get_group(message.chat.id):
        await message.reply("Bu guruh hali tasdiqlanmagan. Avval guruhda /ulash yozing — bosh koordinator tasdiqlaydi.")
        return
    await db.touch_group(message.chat.id, message.chat.title or "Guruh")
    target = message.reply_to_message.from_user if message.reply_to_message else None
    if not is_director(message.from_user.id if message.from_user else 0):
        cur = await get_coordinator(message.chat.id)
        await message.reply(f"Bu guruh koordinatori: <b>{esc(cur['name'])}</b>." if cur else
                            "Bu guruhga hali koordinator tayinlanmagan. Uni bosh koordinator tayinlaydi.")
        return
    if not target or target.is_bot:
        cur = await get_coordinator(message.chat.id)
        await message.reply((f"Hozirgi koordinator: <b>{esc(cur['name'])}</b>.\n\n" if cur else "") +
                            "Koordinator tayinlash uchun o‘sha odamning istalgan xabariga <b>javob</b> qilib "
                            "<code>/koordinator</code> deb yozing. Yoki ilovada: Maktab → Koordinatorlar.")
        return
    name = uname(target) or str(target.id)
    await set_coordinator(bot, message.chat.id, target.id, name, message.from_user.id)


# ---------------------------- Direktor: maktab dinamikasi ----------------------------
async def school_dynamics(weeks: int = 8) -> dict:
    t = now_local().date()
    groups = {g["chat_id"]: g["title"] for g in await db.all_groups()}
    kids = [k for k in await db.fetch("SELECT id, group_id FROM children") if k["group_id"] in groups]
    n = len(kids)
    sy = school_year_start(t)
    cw = week_start(t)
    series, cur, prev = [], None, None
    for k in range(weeks - 1, -1, -1):
        ws = cw - timedelta(days=7 * k)
        we = min(ws + timedelta(days=6), t)
        if we < sy:
            continue
        s0 = max(ws, sy)
        sc = await period_scores(kids, s0, we)
        days = work_days(s0, we)
        sub = sum(v["submitted"] for v in sc.values())
        series.append({"week": ws.isoformat(), "label": _short_date(ws), "days": days,
                       "avg": round(sum(v["pct"] for v in sc.values()) / n) if n else 0,
                       "pages": sum(v["pages"] for v in sc.values()),
                       "rate": min(100, round(100 * sub / (n * days))) if n and days else 0,
                       "active": sum(1 for v in sc.values() if v["submitted"]),
                       "partial": we < ws + timedelta(days=6)})
        if k == 0:
            cur = sc
        elif k == 1:
            prev = sc
    today_sub = (await db.fetchrow("SELECT COUNT(*) AS n FROM reports WHERE day=? AND submitted_at IS NOT NULL",
                                   t.isoformat()))["n"]
    classes = []
    for gid, title in groups.items():
        ids = [k["id"] for k in kids if k["group_id"] == gid]
        if not ids:
            continue
        def avg(sc):
            return round(sum(sc[i]["pct"] for i in ids) / len(ids)) if sc else None
        c_avg, p_avg = avg(cur), avg(prev)
        days = series[-1]["days"] if series else 1
        classes.append({"title": title, "children": len(ids), "pct": c_avg or 0,
                        "delta": (c_avg - p_avg) if (c_avg is not None and p_avg is not None) else None,
                        "rate": min(100, round(100 * sum(cur[i]["submitted"] for i in ids) / (len(ids) * days))) if cur and days else 0,
                        "pages": sum(cur[i]["pages"] for i in ids) if cur else 0})
    classes.sort(key=lambda c: (-c["pct"], c["title"]))
    last = series[-1] if series else None
    before = series[-2] if len(series) > 1 else None
    kpi = {"children": n, "active": last["active"] if last else 0, "today": today_sub,
           "avg": last["avg"] if last else 0, "avg_prev": before["avg"] if before else None,
           "pages_day": round(last["pages"] / last["days"]) if last else 0,
           "pages_day_prev": round(before["pages"] / before["days"]) if before else None,
           "rate": last["rate"] if last else 0}
    return {"kpi": kpi, "weeks": series, "classes": classes, "today": t.isoformat()}


async def api_dynamics(request: web.Request):
    _require_director(request)
    return web.json_response(await school_dynamics())


@as_kind("month")
async def api_send_month(request: web.Request):
    body = await request.json()
    gid = await _teacher_group(request, body.get("group_id"))
    ym = parse_month(str(body.get("ym", "")))
    if not ym or month_days(*ym) == 0:
        raise ApiError("Oy noto‘g‘ri.")
    await send_long(request.app["bot"], gid, await format_month_report(gid, *ym))
    return web.json_response({"ok": True})


APP_SW_JS = """const C = "ym-app-v1";
self.addEventListener("install", e => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== C).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", e => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== "GET") return;
  const page = u.origin === location.origin && u.pathname === "/app", tgjs = u.hostname === "telegram.org" && u.pathname.endsWith("telegram-web-app.js");
  if (!page && !tgjs) return;
  const key = page ? "/app" : r.url;
  e.respondWith(fetch(r).then(res => { if (res.ok || res.type === "opaque") { const c = res.clone(); caches.open(C).then(x => x.put(key, c)); } return res; })
    .catch(() => caches.match(key).then(m => m || Response.error())));
});
"""


async def page_sw(request: web.Request):
    """Oflayn rejim: ilova sahifasi internet yo'qda ham ochilsin (tarmoq birinchi, bo'lmasa — keshdan)."""
    return web.Response(text=APP_SW_JS, content_type="application/javascript", headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/app"})


_HTML_CACHE: dict = {}


def html_response(request: web.Request, path) -> web.Response:
    """HTML sahifani siqib (gzip) yuboradi: ~450 KB → ~100 KB. Fayl o'zgarsa kesh yangilanadi; ETag bilan 304."""
    import gzip
    st = path.stat()
    key = (str(path), st.st_mtime_ns, st.st_size)
    ent = _HTML_CACHE.get(str(path))
    if not ent or ent[0] != key:
        raw = path.read_bytes()
        ent = (key, raw, gzip.compress(raw, 9), f'"{st.st_mtime_ns:x}-{st.st_size:x}"')
        _HTML_CACHE[str(path)] = ent
    _, raw, gz, etag = ent
    headers = {"Cache-Control": "no-cache", "ETag": etag, "Vary": "Accept-Encoding"}
    if etag in request.headers.get("If-None-Match", ""):
        return web.Response(status=304, headers=headers)
    if "gzip" in request.headers.get("Accept-Encoding", "").lower():
        headers["Content-Encoding"] = "gzip"
        return web.Response(body=gz, content_type="text/html", charset="utf-8", headers=headers)
    return web.Response(body=raw, content_type="text/html", charset="utf-8", headers=headers)


async def page_app(request: web.Request):
    return html_response(request, WEBAPP_DIR / "index.html")


async def page_health(request: web.Request):
    return web.Response(text="ok")


TOPIC_NAME_HINTS = ((TASK_SUBKINDS, ("vazifa", "natija")), (("cert",), ("sertifikat",)), (("att",), ("davomat",)),
                    (("live",), ("dars",)), (("main",), ("muhim",)))


async def topic_autodetect(message: Message):
    """Guruhdagi mavzularni eslab qoladi (ilovada tanlash uchun). Nomida "vazifa", "davomat", "muhim" bo'lgan mavzu —
    shu tur hali tanlanmagan bo'lsa — o'zi tanlanadi."""
    gid = message.chat.id
    thread = message.message_thread_id
    if not thread or not message.is_topic_message:
        return
    if not await db.get_group(gid):
        return
    created = (message.forum_topic_created or message.forum_topic_edited or
               (message.reply_to_message.forum_topic_created if message.reply_to_message else None))
    name = getattr(created, "name", None)
    await remember_topic(gid, thread, name)
    if name:
        cur = _topics.get(gid) or {}
        for kinds, words in TOPIC_NAME_HINTS:
            if any(w in name.lower() for w in words):
                for kind in kinds:
                    if kind not in cur:
                        await set_topic(gid, thread, kind)
                        logging.info("%s: «%s» mavzusi avtomatik tanlandi (%s)", gid, name, kind)
                break


router.message(F.chat.type.in_(GROUP_TYPES), F.message_thread_id)(topic_autodetect)


# Boshqa barcha shaxsiy xabarlar — eng oxirida ro'yxatdan o'tadi, aks holda /excel, /zaxira kabi buyruqlarni "yutib" yuboradi
router.message(F.chat.type == ChatType.PRIVATE)(any_private)


def build_web_app(bot: Bot) -> web.Application:
    app = web.Application(middlewares=[api_middleware], client_max_size=64 * 1024)
    app["bot"] = bot
    async def root(request):
        raise web.HTTPFound("/app")
    app.router.add_get("/", root)
    app.router.add_get("/app", page_app)
    app.router.add_get("/app-sw.js", page_sw)
    app.router.add_get("/health", page_health)
    app.router.add_get("/api/me", api_me)
    app.router.add_get("/api/hikmat", api_hikmat_get)
    app.router.add_post("/api/hikmat", api_hikmat_save)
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
    app.router.add_get("/api/books/suggest", api_books_suggest)
    app.router.add_post("/api/books/{book_id}/finish", api_books_finish)
    app.router.add_post("/api/books/{book_id}/edit", api_books_edit)
    app.router.add_delete("/api/books/{book_id}", api_books_delete)
    app.router.add_get("/api/homework", api_homework_get)
    app.router.add_post("/api/homework", api_homework_save)
    app.router.add_post("/api/announce", api_announce_create)
    app.router.add_get("/api/broadcast", api_bc_list)
    app.router.add_get("/api/wreport", api_wreport_get)
    app.router.add_get("/api/staff/reading", api_staff_reading)
    app.router.add_post("/api/wreport", api_wreport_save)
    app.router.add_post("/api/wreport/export", api_wreport_export)
    app.router.add_get("/api/coordgroup", api_coordgroup)
    app.router.add_post("/api/coordgroup", api_coordgroup)
    app.router.add_get("/api/broadcast/perms", api_bc_perms)
    app.router.add_post("/api/broadcast/perms", api_bc_perms)
    app.router.add_get("/api/broadcast/preview", api_bc_preview)
    app.router.add_get("/api/broadcast/{bc_id}", api_bc_detail)
    app.router.add_post("/api/broadcast", api_bc_create)
    app.router.add_post("/api/broadcast/action", api_bc_action)
    app.router.add_get("/api/announce", api_announce_list)
    app.router.add_get("/api/polls", api_polls_list)
    app.router.add_post("/api/feedback", api_feedback_send)
    app.router.add_get("/api/feedback/mine", api_feedback_mine)
    app.router.add_get("/api/feedback/inbox", api_feedback_inbox)
    app.router.add_get("/api/feedback/stats", api_feedback_stats)
    app.router.add_get("/api/feedback/report", api_feedback_report)
    app.router.add_post("/api/report/export", api_report_export)
    app.router.add_post("/api/feedback/{fb_id}/answer", api_feedback_answer)
    app.router.add_get("/api/coordinators/rating", api_coord_rating)
    app.router.add_get("/api/rating/config", api_rate_cfg)
    app.router.add_get("/api/classrate", api_class_rating)
    app.router.add_get("/api/classrate/config", api_class_rate_cfg)
    app.router.add_post("/api/classrate/config", api_class_rate_cfg)
    app.router.add_get("/api/incidents", api_incidents)
    app.router.add_post("/api/incidents", api_incidents)
    app.router.add_get("/api/classbonus", api_class_bonus)
    app.router.add_post("/api/classbonus", api_class_bonus)
    app.router.add_get("/api/olympiads", api_olympiads)
    app.router.add_post("/api/olympiads", api_olympiads)
    app.router.add_post("/api/rating/config", api_rate_cfg)
    app.router.add_get("/api/late", api_late)
    app.router.add_post("/api/late", api_late)
    app.router.add_post("/api/polls", api_polls_create)
    app.router.add_post("/api/polls/{poll_id}/close", api_polls_close)
    app.router.add_post("/api/announce/{ann_id}/read", api_announce_read)
    app.router.add_post("/api/export", api_export)
    app.router.add_get("/api/settings/tasks", api_tasks_get)
    app.router.add_post("/api/settings/tasks", api_tasks_save)
    app.router.add_get("/api/grades", api_grades_get)
    app.router.add_post("/api/grades", api_grades_save)
    app.router.add_get("/api/school", api_school)
    app.router.add_get("/api/school/task", api_school_task)
    app.router.add_get("/api/dynamics", api_dynamics)
    app.router.add_get("/api/attendance", api_attendance_get)
    app.router.add_get("/api/attendance/stats", api_attendance_stats)
    app.router.add_get("/api/reading/stats", api_reading_stats)
    app.router.add_get("/api/reading/child", api_reading_child)
    app.router.add_post("/api/attendance", api_attendance_save)
    app.router.add_get("/api/roster", api_roster_for_parent)
    app.router.add_post("/api/link", api_link_request)
    app.router.add_delete("/api/link/{req_id}", api_link_cancel)
    app.router.add_post("/api/link/{req_id}/decide", api_link_decide)
    app.router.add_get("/api/class/roster", api_roster_get)
    app.router.add_post("/api/class/roster", api_roster_add)
    app.router.add_patch("/api/class/roster/{child_id}", api_roster_update)
    app.router.add_delete("/api/class/roster/{child_id}", api_roster_delete)
    app.router.add_delete("/api/class/roster/{child_id}/parents/{user_id}", api_roster_unlink)
    app.router.add_get("/api/groups/pending", api_groups_pending)
    app.router.add_post("/api/groups/{gid}/decide", api_groups_decide)
    app.router.add_post("/api/groups/{gid}/kind", api_groups_kind)
    app.router.add_post("/api/groups/{gid}/remove", api_groups_remove)
    app.router.add_get("/api/topics", api_topics_get)
    app.router.add_get("/api/class/overview", api_class_overview)
    app.router.add_post("/api/topics", api_topics_set)
    app.router.add_post("/api/topics/create", api_topics_create)
    app.router.add_get("/api/holidays", api_holidays_get)
    app.router.add_get("/api/attention", api_attention_get)
    app.router.add_get("/api/pending", api_pending)
    app.router.add_get("/api/pending/coord", api_pending_coord)
    app.router.add_get("/api/quarters", api_quarters)
    app.router.add_post("/api/quarters", api_quarters)
    app.router.add_get("/api/quarter", api_quarter_summary)
    app.router.add_get("/api/sunrise", api_sunrise)
    app.router.add_post("/api/sunrise", api_sunrise)
    app.router.add_get("/api/errors", api_errors)
    app.router.add_post("/api/pending", api_pending)
    app.router.add_post("/api/attention/ack", api_attention_ack)
    app.router.add_post("/api/suspicious/ack", api_susp_ack)
    app.router.add_post("/api/holidays", api_holidays_set)
    app.router.add_get("/api/viewers", api_viewers_get)
    app.router.add_post("/api/viewers", api_viewers_set)
    app.router.add_get("/api/coordinators", api_coord_list)
    app.router.add_post("/api/staff/birthday", api_staff_birthday)
    app.router.add_get("/api/dates", api_dates_get)
    app.router.add_get("/api/books/catalog", api_books_catalog)
    app.router.add_post("/api/books/merge", api_books_merge)
    app.router.add_post("/api/dates", api_dates_save)
    app.router.add_post("/api/qr", api_qr)
    app.router.add_get("/api/todos", api_todos_get)
    app.router.add_get("/api/essays", api_essays_get)
    app.router.add_get("/api/recbooks", api_recbooks_get)
    app.router.add_get("/api/weekbooks", api_weekbooks_get)
    app.router.add_get("/api/ehson", api_ehson_get)
    app.router.add_get("/api/kb", api_kb_get)
    app.router.add_post("/api/kb/books", api_kb_books)
    app.router.add_post("/api/kb/marks", api_kb_marks)
    app.router.add_post("/api/kb/export", api_kb_export)
    app.router.add_get("/api/ehson/stats", api_ehson_stats)
    app.router.add_post("/api/ehson/in", api_ehson_in)
    app.router.add_post("/api/ehson/out", api_ehson_out)
    app.router.add_post("/api/ehson/export", api_ehson_export)
    app.router.add_post("/api/weekbooks", api_weekbooks_post)
    app.router.add_post("/api/recbooks/bulk", api_recbooks_bulk)
    app.router.add_post("/api/recbooks/save", api_recbooks_save)
    app.router.add_post("/api/recbooks/recommend", api_recbooks_recommend)
    app.router.add_get("/api/reader", api_reader)
    app.router.add_get("/api/recbooks/{rec_id}/comments", api_rec_comments)
    app.router.add_get("/api/recbooks/{rec_id}/people", api_rec_people)
    app.router.add_post("/api/recbooks/{rec_id}/rate", api_rec_rate)
    app.router.add_post("/api/recbooks/{rec_id}/comments", api_rec_comments)
    app.router.add_post("/api/books/{book_id}/notes", api_book_notes)
    app.router.add_post("/api/books/{book_id}/reached", api_book_reached)
    app.router.add_post("/api/books/{book_id}/verify", api_book_verify)
    app.router.add_post("/api/spotcheck", api_spot_check)
    app.router.add_get("/api/contest", api_contest_get)
    app.router.add_get("/api/quizzes", api_quizzes)
    app.router.add_get("/api/quiz/{quiz_id}", api_quiz_get)
    app.router.add_post("/api/quiz", api_quiz_save)
    app.router.add_post("/api/quiz/{quiz_id}/submit", api_quiz_submit)
    app.router.add_post("/api/quiz/cert/{aid}/send", api_quiz_cert_send)
    app.router.add_get("/quiz-cert/{aid}/{tok}.png", page_quiz_cert)
    app.router.add_post("/api/contest", api_contest_save)
    app.router.add_post("/api/contest/help", api_contest_help)
    app.router.add_post("/api/backup", api_backup)
    app.router.add_get("/api/books/check", api_books_check)
    app.router.add_post("/api/nudge", api_nudge)
    app.router.add_get("/api/audit", api_audit_get)
    app.router.add_post("/api/audit/restore", api_audit_restore)
    app.router.add_post("/api/essays", api_essays_save)
    app.router.add_get("/api/child/profile", api_child_profile)
    app.router.add_get("/api/my/stats", api_my_stats)
    app.router.add_post("/api/my/name", api_my_name)
    app.router.add_get("/api/signals", api_signals)
    app.router.add_post("/api/todos", api_todos_create)
    app.router.add_get("/api/my/reading", api_my_reading)
    app.router.add_get("/api/my/fbook", api_my_fbook)
    app.router.add_post("/api/my/fbook", api_my_fbook)
    app.router.add_get("/api/ctasks", api_ctasks_get)
    app.router.add_post("/api/ctasks", api_ctasks_save)
    app.router.add_post("/api/ctasks/{task_id}/done", api_ctask_done)
    app.router.add_get("/api/meetings", api_meetings_get)
    app.router.add_post("/api/meetings", api_meetings_save)
    app.router.add_post("/api/meetings/{meeting_id}/answer", api_meeting_answer)
    app.router.add_post("/api/todos/focus", api_todos_focus)
    app.router.add_post("/api/todos/note", api_todos_note)
    app.router.add_post("/api/todos/review", api_todos_review)
    app.router.add_post("/api/todos/{todo_id}", api_todos_update)
    app.router.add_get("/api/coordinators/candidates", api_coord_candidates)
    app.router.add_post("/api/coordinators", api_coord_set)
    app.router.add_get("/api/timetable/groups", api_timetable_groups)
    app.router.add_get("/api/timetable", api_timetable_get)
    app.router.add_post("/api/timetable", api_timetable_save)
    app.router.add_get("/api/admin/report", api_admin_get_report)
    app.router.add_post("/api/admin/report", api_admin_post_report)
    return app


# ---------------------------- Ishga tushirish ----------------------------
async def on_startup(bot: Bot, dispatcher: Dispatcher):
    global BOT_USERNAME
    try:
        BOT_USERNAME = (await bot.get_me()).username or ""
    except Exception:
        logging.exception("Bot username olinmadi")
    await db.connect()
    await load_settings()
    await load_live_cache()
    await load_topics()
    await load_names()
    await load_group_kinds()
    await load_viewers()
    await load_bk_distinct()
    await load_quarters()
    await load_geo()
    await load_bc_perm()
    if not await db.fetchrow("SELECT 1 AS x FROM settings WHERE key='ct_appr_mig'"):      # eski «bajarildi»lar — tasdiqlangan deb
        await db.execute("UPDATE coord_task_users SET approved_at=done_at WHERE status='done' AND approved_at IS NULL")
        await db.execute("INSERT INTO settings(key, value) VALUES('ct_appr_mig', '1') ON CONFLICT(key) DO NOTHING")
    await load_todos()
    await load_holidays()
    try:
        await seed_quizzes()
    except Exception:
        logging.exception("Tayyor testlarni qo'shib bo'lmadi")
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
    bot.session.middleware(TopicMiddleware())     # guruh xabarlari — "Muhim xabarlar" bo'limiga
    dp = Dispatcher()
    dp.include_router(router)
    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)
    app = build_web_app(bot)
    # Oilaviy reja boti (ixtiyoriy): FAMILY_BOT_TOKEN bo'lsa, shu servisning o'zida, alohida token va bazada ishlaydi
    try:
        import family
        family.attach(app)
        family.SCHOOL_LINK = school_staff
        family.SCHOOL_MORNING = school_morning_lines
        family.SCHOOL_BOT_URL = lambda: f"https://t.me/{BOT_USERNAME}?startapp" if BOT_USERNAME else None
    except Exception:
        logging.exception("Oilaviy botni ulab bo'lmadi — maktab boti ishlashda davom etadi")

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
