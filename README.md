# Kunlik vazifalar boti + ilova (Mini App)

Ota-onalar Telegram ichidagi ilovada farzandining kunlik vazifalarini belgilaydi, kitob betini yozadi va guruhga yuboradi.
O'qituvchi (guruh admini) ilovaning **Sinf** bo'limida bugungi va oylik natijalarni ko'radi.

Bot uchta bepul xizmatda ishlaydi:

| Xizmat | Vazifasi |
|---|---|
| **GitHub** | Fayllar saqlanadigan joy |
| **Render** | Bot va ilova shu yerda 24/7 ishlaydi (HTTPS manzil beradi) |
| **Neon** | Ma'lumotlar bazasi (farzandlar, belgilar, hisobotlar) |
| **cron-job.org** | Har 10 daqiqada botni "uyg'otib" turadi |

> ⚠️ Bot bir vaqtda faqat **bitta joyda** ishlashi mumkin. Serverga qo'yishdan oldin kompyuteringizdagi botni to'xtating (terminalda **Ctrl+C**) va boshqa ishga tushirmang.

---

## 1-qadam. Fayllarni GitHub'ga yuklash

1. https://github.com saytida ro'yxatdan o'ting (bepul).
2. O'ng yuqoridagi **+** → **New repository**.
   - Repository name: `maktab-vazifa-bot`
   - **Private** ni tanlang (boshqalar ko'rmasin)
   - **Create repository** ni bosing.
3. Ochilgan sahifada **uploading an existing file** havolasini bosing.
4. Arxivdan chiqarilgan **barcha fayl va papkalarni** (`bot.py`, `requirements.txt`, `.python-version`, `.gitignore`, `README.md` va **`webapp` papkasini**) brauzer oynasiga sudrab tashlang.
   - ❗ `.env` faylini **yuklamang** — unda maxfiy token bor.
5. Pastdagi **Commit changes** ni bosing.

## 2-qadam. Bazani yaratish (Neon)

1. https://neon.com saytida **Sign up** → GitHub orqali kiring.
2. Yangi loyiha yarating:
   - Project name: `vazifa`
   - Region: **AWS Europe Central (Frankfurt)** — O'zbekistonga eng yaqini
3. Loyiha ochilgach **Connect** tugmasini bosing va **Connection string** ni nusxalang.
   U shunday ko'rinishda bo'ladi:
   ```
   postgresql://neondb_owner:xxxxxx@ep-xxxx.eu-central-1.aws.neon.tech/neondb?sslmode=require
   ```
   Uni hozircha Bloknotga saqlab qo'ying.

## 3-qadam. Botni serverga qo'yish (Render)

1. https://render.com saytida **Get Started** → GitHub orqali kiring.
2. **New +** → **Web Service** → `maktab-vazifa-bot` repozitoriyasini tanlang (ko'rinmasa, **Configure GitHub** orqali ruxsat bering).
3. Sozlamalar:
   | Maydon | Qiymat |
   |---|---|
   | Name | `maktab-vazifa` (manzil shu nomdan bo'ladi) |
   | Region | **Frankfurt (EU Central)** |
   | Language / Runtime | **Python 3** |
   | Build Command | `pip install -r requirements.txt` |
   | Start Command | `python bot.py` |
   | Instance Type | **Free** |
4. **Environment Variables** bo'limida ikkita qator qo'shing:
   | Key | Value |
   |---|---|
   | `BOT_TOKEN` | BotFather bergan token |
   | `DATABASE_URL` | Neon'dan nusxalangan manzil |
5. **Deploy Web Service** ni bosing. 2–4 daqiqa kuting.
   Loglarda `Webhook o'rnatildi` va `Bot ishga tushdi` yozuvlari chiqsa — tayyor.
6. Sahifa tepasidagi manzilni nusxalang, masalan: `https://maktab-vazifa.onrender.com`

## 4-qadam. Botni uxlatmaslik (cron-job.org)

Render'ning bepul serveri 15 daqiqa so'rov bo'lmasa uxlab qoladi. Shunday bo'lmasligi uchun:

1. https://cron-job.org saytida ro'yxatdan o'ting.
2. **Create cronjob**:
   - Title: `vazifa bot`
   - URL: `https://maktab-vazifa.onrender.com/health` (o'z manzilingiz + `/health`)
   - Schedule: **Every 10 minutes**
3. **Create** ni bosing.

## 5-qadam. Tekshirish

1. Botingizga shaxsiy chatda `/start` yozing → **📱 Ilovani ochish** tugmasi chiqadi. Pastki chap burchakda **Ochish** menyu tugmasi ham paydo bo'ladi.
2. Guruhda `/ulash` yozing (bot avval guruhda bo'lsa ham, bir marta yozing) → chiqqan xabarni **pin** qiling.
3. Tugmani bosing → **Start** → **Ochish** → **Farzandlar** bo'limida farzandni qo'shing → **Bugun** bo'limida belgilang → **Guruhga yuborish**.
4. Guruh admini ilovani ochsa, pastda **Sinf** bo'limi ham ko'rinadi.

---

## Guruh buyruqlari (faqat adminlar)

| Buyruq | Nima qiladi |
|---|---|
| `/ulash` | "Vazifalarni belgilash" tugmasini qayta chiqaradi |
| `/hisobot` | Bugun kim yuborgan / yubormaganini ko'rsatadi |
| `/oylik` | Joriy oy hisoboti |
| `/oylik 9` yoki `/oylik 2026-09` | Tanlangan oy hisoboti |

Har oyning **1-kuni soat 09:00** dan keyin o'tgan oy hisoboti guruhga avtomatik yuboriladi.
**To'liq kun** — barcha vazifalar ✅ bo'lib, guruhga yuborilgan kun. **Foiz** = to'liq kunlar ÷ oydagi kunlar.

## Ilovada nimalar bor

- **Bugun** — vazifalarni belgilash, uyg'onish vaqti, o'qilgan bet. Bugun va kecha uchun belgilash mumkin.
- **Natija** — oylik foiz, kunlar taqvimi (yashil — hammasi bajarilgan, sariq — qisman), kitob o'qish grafigi.
- **Sinf** (faqat adminlar) — bugun kim yubordi, oylik reyting, hisobotni guruhga yuborish.
- **Farzandlar** — qo'shish va o'chirish.

## O'zgartirishlar kiritish

Vazifalar ro'yxati `bot.py` boshidagi `TASKS` da. GitHub'da faylni ochib, qalam (✏️) belgisi bilan tahrirlang va **Commit changes** ni bosing — Render o'zi qayta ishga tushiradi.

## Bepul xizmatlar cheklovlari

- Render bepul serveri oyiga 750 soat beradi — bitta bot uchun butun oyga yetadi. Boshqa bepul xizmat qo'shmang, aks holda soatlar yetmay qoladi.
- Yangi kod yuklanganda bot 1–2 daqiqa javob bermasligi mumkin.
- cron-job.org to'xtab qolsa, bot uxlaydi va birinchi xabarga ~1 daqiqada javob beradi.
- Neon bazasida 1 GB joy bor — bir necha sinf uchun yillar davomida yetadi.

## Kompyuterda sinash (ixtiyoriy)

`.env` faylida faqat `BOT_TOKEN` bo'lsa, bot kompyuterda polling rejimida ishlaydi, ilova esa http://localhost:8080/app manzilida **namuna rejimida** ochiladi. Telegram ichidagi haqiqiy ilova faqat serverda ishlaydi.
