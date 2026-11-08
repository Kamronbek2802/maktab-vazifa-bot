# 🏡 Oilaviy reja boti — o‘rnatish yo‘riqnomasi

Er-xotin uchun: kundalik vazifalar, ruhiyat (Qur’on, qazo, ro‘za, hifz), kitoblar, xarajatlar, maqsadlar, xarid ro‘yxati, eslatmalar.
Bot o‘zingizniki bo‘ladi: o‘z tokeningiz, o‘z bazangiz, o‘z serveringiz. Hech kim ma’lumotlaringizni ko‘rmaydi.

**Kerak:** Telegram, GitHub, Render.com va Neon.tech akkauntlari (hammasi bepul). Taxminan 20–30 daqiqa.

## 1. Telegram bot (BotFather)
1. Telegram’da **@BotFather** → `/newbot` → nom va username (oxiri `bot` bilan tugasin).
2. BotFather bergan **token**ni saqlab qo‘ying. ⚠️ Hech kimga bermang, skrinshot qilmang.

## 2. Telegram ID raqamlaringiz
Er va xotin har biri **@userinfobot** ga yozadi → `Id: 123456789` raqamini oladi.

## 3. Baza (Neon)
1. neon.tech → yangi loyiha (Region: Frankfurt yoki yaqinrog‘i).
2. **Connection string**ni nusxalang (`postgresql://...` bilan boshlanadi). ⚠️ Buni ham hech kimga bermang.

## 4. Kod (GitHub)
1. GitHub’da yangi **Private** repo oching.
2. Shu papkadagi hamma faylni yuklang: `oila_main.py`, `family.py`, `requirements.txt`, `webapp/oila.html`.

## 5. Server (Render)
1. render.com → **New → Web Service** → GitHub repoingizni tanlang.
2. **Build Command:** `pip install -r requirements.txt`
3. **Start Command:** `python oila_main.py`
4. **Environment** bo‘limiga qo‘shing:

| Nomi | Qiymati |
|---|---|
| `FAMILY_BOT_TOKEN` | 1-qadamdagi token |
| `FAMILY_DATABASE_URL` | 3-qadamdagi Neon manzili |
| `FAMILY_IDS` | er va xotin ID raqamlari, vergul bilan: `111111111,222222222` |
| `FAMILY_MANAGER_IDS` | (ixtiyoriy) Menejer ID raqami — hammasini tahrirlay oladi |

5. **Deploy**. 1–3 daqiqadan keyin botga `/start` yozing — pastda «Reja» tugmasi chiqadi, ilova ochiladi.

## Muhim
- `.env` faylini GitHub’ga **yuklamang**. Token va baza manzili faqat Render → Environment’da tursin.
- Bepul Render server 15 daqiqa ishlatilmasa uxlaydi; birinchi ochilishda 30–50 soniya kutish mumkin.
- `FAMILY_DATABASE_URL` kiritilmasa, bot ishlaydi, lekin ma’lumotlar server qayta ishga tushganda o‘chib ketadi (bot sizga ogohlantirish yuboradi).
- Maktab botiga bog‘liq tugmalar («🏫 Maktab», umumiy javon) bu nusxada o‘zi yashirin turadi.

## 🎓 Kurs bo‘limi (2026-11-07)
Pastki menyuda yangi **«Kurs»** bo‘limi bor: katta maqsad → bosqichlar (oylar) → haftalar → kunlik 2 soatlik dars. Birinchi kurs — **IELTS 7.0** (9-noyabr – 30-may, 29 hafta).
- **Fayllar:** repoga `kurs/ielts7/` papkasini yuklang: `plan.json` (to‘liq reja) va `w01.json` … `w04.json` (1-oyning 28 kunlik darsi). Keyingi oylar darslari yangi `w05.json`, `w06.json` … fayllari bo‘lib keladi — shu papkaga qo‘shasiz, kod o‘zgarmaydi.
- **Har kunlik dars:** Lug‘at, Grammatika, Reading, Listening, Writing, Speaking; har yakshanba — haftalik test va taxminiy ball. Test javoblari avtomatik tekshiriladi.
- **Listening** ovozi telefonning o‘z ovozi bilan o‘qiladi. Telegram ichida ovoz bo‘lmasa, oddiy brauzerda ochiladi.
- **SI tekshiruvi va «Ustozga savol»:** Render → Environment’ga `ANTHROPIC_API_KEY` qo‘shing (console.anthropic.com → API Keys). Kalitni hech kimga bermang va skrinshot qilmang. Kalit bo‘lmasa ham kurs ishlaydi — Writing/Speaking’da namunaviy javob va tekshiruv ro‘yxati ko‘rinadi. Cheklov: kuniga 8 ta tekshiruv va 20 ta savol (har a’zoga). Model: `KURS_MODEL` (ixtiyoriy, standart `claude-sonnet-5-5`).
- **So‘z takrorlash:** darsdagi so‘zlar 1–2–4–7–15–30 kun oralig‘ida qayta chiqadi.
- **Er-xotin** har biri alohida yoziladi va bir-birining qaysi kunda ekanini ko‘radi.
- **«Natijani ustozga yuborish»** — matnni Claude chatiga tashlang, keyingi oy darslari zaif joylaringizga moslab tuziladi.

### Kurs — 2-yangilanish (2026-11-07)
- **📋 Har yakshanba to‘liq mock imtihon** — `kurs/ielts7/m01.json` … `m04.json`. Listening 40 savol (4 bo‘lim, ovoz bir marta), Reading 40 savol (3 matn, 60 daqiqa), Writing 2 task (60 daqiqa), Speaking 3 qism. Vaqt tugasa avtomatik topshiriladi. Listening/Reading rasmiy 40 ballik jadval bilan baholanadi, Writing’da Task 2 ikki baravar og‘ir. Mock shanbadan ochiladi; yakshanba darsi «takrorlash + mock» bo‘ladi.
- **📕 Xatolar daftari** — darsdagi va mockdagi har xato javob avtomatik yig‘iladi. To‘g‘ri yechilsa o‘chadi. Reading/Listening xatolarida matn ham ko‘rinadi.
- **🎮 12 xil so‘z o‘yini** — rasmga qarab, eshitib tanlash, eshitib yozish, ma’nosini topish (ikki tomonlama), imlo, harflarni tartiblash, gap tuzish, gapdagi bo‘shliq, juftini topish, 60 soniya blits, aralash. Zaif so‘zlar ko‘proq chiqadi.
- **⚡ Mini dars (20 daqiqa)** — so‘z takrorlash → xatolar → so‘z o‘yini. Ketma-ketlikni saqlaydi.
- **✍️ Diktant va 🗣 Shadowing** — har Listening suhbatida (javob berilgandan keyin).
- **✍️ Writing xaritasi** — SI topgan xatolar turlari bo‘yicha (artikl, zamon, predlog…) va ballar tarixi.
- **🏁 Er-xotin haftalik musobaqasi** va **💬 suhbat kuni** (chorshanba va shanba, `topics.json` dagi 32 mavzu).
- **🔔 Eslatmalar** — har bo‘limga alohida vaqt (masalan Listening 21:00), ketma-ketlik, yakshanba mock va suhbat kuni. Har kim o‘zi yoqadi; boshida o‘chiq. Bot faqat o‘sha bo‘lim hali bajarilmagan bo‘lsa yozadi.

### 3-yangilanish (2026-11-07)
- **🖍 Reading’da qalam** — darsdagi va mockdagi matnlarda muhim so‘zlarni sariq rang bilan belgilash. «🖍 Qalam» yoqilsa barmoq bilan surib belgilanadi; qalamsiz — matnni odatdagidek tanlab «🖍 Belgilash» bosiladi. Belgilar shu telefonda saqlanadi.
- **🌐 English rejimi** — Sozlamalar → Til → English. Ilova yozuvlari inglizchaga o‘tadi (lug‘at: `webapp/oila_en.json` — shu faylni ham yuklang). Kiritilgan ma’lumotlar, kurs izohlari va bot xabarlari o‘zbekcha qoladi.
- **📲 Bosh ekran** — «Bugun» sahifasida «Ekranga qo‘shish» kartasi va 2-kuni bir martalik taklif. Belgi bosilsa ilova to‘g‘ridan-to‘g‘ri ochiladi (Telegram 8.0+).
- **🪙 Tangalar** — aniqlik, tezlik va natija uchun: test (har to‘g‘ri — 2, xatosiz +5, 80%+ +3, tez va aniq +3), Writing/Speaking (topshirish +5, SI ballining 2 baravari, rekord +10), mock (ballning 3 baravari, to‘liq mock +30), kun yakuni +15, ketma-ketlik (3/7/14/30 kun), so‘z o‘yinlari (kuniga 60 gacha), xatolar, mini dars, diktant, suhbat. Do‘kon: 🧊 ketma-ketlik muzlatgichi (150), 🤖 +5 savol (60), o‘zingiz belgilagan sovg‘alar. Er-xotin musobaqasi endi haftalik tangalar bo‘yicha.

### 🧠 Kitob testlari (2026-11-07)
Kitob bo‘limida yangi «🧠 Kitob testlari» qismi: 39 kitob × 20 savol (maktab botidagi `quiz_seed.json` — family.py yonida turishi kerak). 8 xil savol: variant, bir nechta to‘g‘ri, to‘g‘ri/noto‘g‘ri, bo‘sh joy, matn, son, tartiblash, juftlash. O‘qigan kitoblaringiz yuqorida. Tangalar: birinchi urinishda har to‘g‘ri — 1, 18+ — +5, xatosiz — +10; qayta yechib natijani yaxshilasangiz — yangi to‘g‘ri javoblar uchun (kuniga 80 gacha). Tangalar endi bitta umumiy hisobda (kurs + kitob testlari).

### 🎙 Speaking: ovoz bilan tekshirish va talaffuz bahosi (ixtiyoriy)
Speaking’da «🎙 Ovoz yozish» tugmasi chiqishi uchun Render → Environment’ga `GEMINI_API_KEY` qo‘shing (Google AI Studio → aistudio.google.com → «Get API key»). Ovozni Gemini tinglab matnga aylantiradi va talaffuz haqida izoh beradi, keyin Claude 4 mezon (FC, LR, GRA, P) bo‘yicha baholaydi — shuning uchun `ANTHROPIC_API_KEY` ham kerak. Model: `GEMINI_MODEL` (ixtiyoriy, standart `gemini-2.5-flash`). Cheklov: kuniga 20 ta ovozli tekshiruv (har a’zoga), bitta yozuv 3 daqiqagacha.
- Kalitni hech kimga bermang va skrinshot qilmang.
- Tekin (free tier) rejimda Google yuborilgan yozuvlardan o‘z modellarini yaxshilash uchun foydalanishi mumkin.
- Kalit bo‘lmasa yoki telefon ilovada mikrofonga ruxsat bermasa — oldingidek klaviatura mikrofoni (diktovka) usuli ishlaydi.

## 📚 Lug‘at — 4000 Essential English Words

Kurs → «📚 Lug‘at». 1-seriya: `lugat/eew/b1.json … b6.json` (4000 Essential Words, 6 kitob × 30 unit × 20 so‘z). 2-seriya: `lugat/evu/b7.json … b10.json` (English Vocabulary in Use: Elementary 60, Pre-Intermediate 100, Upper-Intermediate 100, Advanced 101 unit × 20 so‘z/ibora). So‘z, transkripsiya va o‘zbekcha tarjima kitobdan; ta’rif, misol gap, birikma, sinonim/antonim, xato gap, hikoya va savollar — ilova uchun alohida yozilgan.

Har unit: 20 so‘z bilan tanishuv, 13 xil mashq, hikoya (bo‘sh joylar + savollar), unit testi. Har 5 unitda imtihon, Leitner takrorlash, ⚔️ Lug‘at dueli (turmush o‘rtog‘i bilan). Tangalar `lugat` kaliti bilan yoziladi — kursdan chiqilsa ham saqlanadi.

Audio: `l1a … l6b` va `l7k1 … l10k7` (.m4a + .json, har biri ≤ 11 MB) — kursning boshqa audiolari kabi ochiq kanalga **fayl** qilib tashlanadi, bot o‘zi yuklab oladi. Audio bo‘lmasa telefon ovozi ishlatiladi.
