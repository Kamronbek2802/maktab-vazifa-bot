# Kunlik vazifalar boti + ilova (Mini App)

Ota-onalar Telegram ichidagi ilovada farzandining kunlik vazifalarini belgilaydi, kitob betini yozadi va guruhga yuboradi.
O'qituvchi (guruh admini) ilovaning **Sinf** bo'limida bugungi va oylik natijalarni ko'radi.

Bot uchta bepul xizmatda ishlaydi:

| Xizmat | Vazifasi |
|---|---|
| **GitHub** | Fayllar saqlanadigan joy |
| **Render** | Bot va ilova shu yerda 24/7 ishlaydi (HTTPS manzil beradi) |
| **Neon** | Ma'lumotlar bazasi (farzandlar, belgilar, hisobotlar) |
| **UptimeRobot** | Har 5 daqiqada botni "uyg'otib" turadi |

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
   | `SCHOOL_NAME` | (ixtiyoriy) maktab nomi. Yozilmasa — **Yuksalish maktabi** (ilova, xabarlar imzosi, sertifikat, Excel) |
   | `DIRECTOR_IDS` | (ixtiyoriy) bosh koordinator/zavuchlarning Telegram ID raqami, bir nechta bo'lsa vergul bilan: `12345678,87654321`. ID ni botga `/myid` yozib bilasiz |
5. **Deploy Web Service** ni bosing. 2–4 daqiqa kuting.
   Loglarda `Webhook o'rnatildi` va `Bot ishga tushdi` yozuvlari chiqsa — tayyor.
6. Sahifa tepasidagi manzilni nusxalang, masalan: `https://maktab-vazifa.onrender.com`

## 4-qadam. Botni uxlatmaslik (UptimeRobot)

Render'ning bepul serveri 15 daqiqa so'rov bo'lmasa uxlab qoladi. Shunday bo'lmasligi uchun https://uptimerobot.com da **HTTP(s)** monitor qo'shing:
- URL: `https://maktab-vazifa-bot.onrender.com/health` (o'z manzilingiz + `/health`)
- Interval: **5 minutes**

## 5-qadam. Tekshirish

1. Botingizga shaxsiy chatda `/start` yozing → **📱 Ilovani ochish** tugmasi chiqadi. Pastki chap burchakda **Ochish** menyu tugmasi ham paydo bo'ladi.
2. Guruhda `/ulash` yozing (bot avval guruhda bo'lsa ham, bir marta yozing) → chiqqan xabarni **pin** qiling.
3. Tugmani bosing → **Start** → **Ochish** → **Farzandlar** bo'limida farzandni qo'shing → **Bugun** bo'limida belgilang → **Guruhga yuborish**.
4. Guruh admini ilovani ochsa, pastda **Sinf** bo'limi ham ko'rinadi.

---

## Guruh buyruqlari (koordinator va bosh koordinator)

| Buyruq | Nima qiladi |
|---|---|
| `/ulash` | "Vazifalarni belgilash" tugmasini qayta chiqaradi |
| `/hisobot` | Bugun kim yuborgan / yubormaganini ko'rsatadi |
| `/oylik` | Joriy oy hisoboti |
| `/oylik 9` yoki `/oylik 2026-09` | Tanlangan oy hisoboti |
| `/muhim` | «Muhim xabarlar» bo'limi ichida yozilsa — botning barcha guruh xabarlari shu bo'limga ketadi. `/muhim o'chirish` — umumiy qismga qaytaradi |
| `/koordinator` | Bosh koordinator: xabarga javob qilib yozsa — o'sha odam sinf koordinatori bo'ladi. Boshqalar uchun — kim koordinator ekanini ko'rsatadi |

## Kunlik tartib

| Vaqt | Nima bo'ladi |
|---|---|
| **10:00** | Har bir guruhga bitta xabar: hali topshirmagan ota-onalar teg qilinadi (farzand ismi bilan) |
| **18:00** | Hali ham topshirmaganlarga shaxsiy eslatma (bir marta) |
| **20:00 gacha** | Ota-ona faqat **bugungi** kunni belgilaydi va guruhga yuboradi |
| **20:00** | Belgilash yopiladi; har bir guruhga barcha bolalarning kunlik natijalari e'lon qilinadi |
| **Yakshanba 20:00** | Har bir ota-onaga farzandining haftalik shaxsiy hisoboti (foiz, sinfdagi o'rni, kunlar, bet, kuchli va zaif vazifa) |
| **Yakshanba 21:00** | Bosh koordinatorga butun bazaning zaxira nusxasi (`.json.gz`) shaxsiy chatga yuboriladi |
| Istalgan payt | Admin (sinf rahbari) ilovaning **Sinf** bo'limida bolaning ismini bosib, oxirgi 45 kun ichidagi istalgan kunni tuzatadi |

Vaqtlar `bot.py` boshidagi `REMIND_HOUR`, `DEADLINE_HOUR`, `ADMIN_EDIT_DAYS` da o'zgartiriladi.

Har oyning **1-kuni soat 09:00** dan keyin o'tgan oy hisoboti guruhga avtomatik yuboriladi.
**To'liq kun** — barcha vazifalar ✅ bo'lib, guruhga yuborilgan kun. **Foiz** = to'liq kunlar ÷ oydagi kunlar.

## Ilovada nimalar bor

- **Bugun** — vazifalarni belgilash, uyg'onish vaqti, o'qilgan bet. Faqat bugungi kun, soat 20:00 gacha.
- **Natija** — oylik foiz, kunlar taqvimi (yashil — hammasi bajarilgan, sariq — qisman), kitob o'qish grafigi.
- **Sinf** (faqat adminlar) — bugun kim yubordi, oylik reyting, hisobotni guruhga yuborish; ismni bosib istalgan kunni tuzatish.
- **Jadval** — har bir sinfning dars jadvali (Du–Sh), qo'ng'iroq vaqtlari, har bir fanga 3 tagacha ustoz, xona. Bir o'quv yili uchun; faqat guruh admini tahrirlaydi.
- **Maktab** — hamma uchun: sinflar reytingi, har bir vazifa bo'yicha eng yaxshilar (eng erta uyg'onganlar, eng ko'p o'qiganlar, eng ko'p kun bajarganlar, eng yaxshi sinf), maktab a'lochilari. Kunlik / haftalik / oylik / umumiy.
- **Farzandlar** — qo'shish va o'chirish.
- **E'lonlar** — sinf rahbari **Sinf → 📢 E'lonlar** orqali yozadi; har bir ota-onaga shaxsan boradi, "✅ O'qidim" tugmasi bilan. Kim o'qigan / o'qimagani ko'rinadi. O'qilmagan e'lon ota-onaning **Bugun** bo'limida ham turadi.
- **Uy vazifasi** — sinf rahbari **Jadval** bo'limida har bir darsga uy vazifasi yozadi; ota-onalar ko'radi, darslar tugaganda guruhdagi jonli xabarga ham qo'shiladi.
- **Ketma-ketlik va nishonlar** — **Natija** bo'limida: necha kun uzluksiz yuborilgani 🔥, 10 ta nishon (7 va 30 kun ketma-ket, erta turuvchi, 100/500/1000 bet, birinchi va beshinchi kitob, sinfda birinchi va h.k.).
- **Zaif tomonlar** — har bir vazifa oy davomida necha foiz bajarilgani; eng past va eng yaxshisi belgilanadi.
- **Haftalik hisobot** — yakshanba kechqurun bot o'zi yuboradi; istalgan payt botga `/haftalik` yozib shu haftani ko'rish mumkin. Oxirgi 4 haftada umuman yubormaganlarga yuborilmaydi.
- **Sertifikatlar** — oy tugashi bilan har bir sinfda "Oyning a'lochisi" (eng yuqori natija, kamida 50%) va "Oyning kitobxoni" (eng ko'p bet, kamida 50 bet) sertifikati rasm ko'rinishida guruhga va ota-onaga yuboriladi. Sertifikatda Yuksalish maktabi logotipi, sana, bosh koordinator va sinf rahbari imzosi uchun joy bor.
- **Kitoblar javoni** — bola o'qiyotgan va o'qib tugatgan kitoblar ro'yxati. Maktab bo'limida eng ko'p kitob o'qiganlar.

## O'quvchilar ro'yxati va ota-onani bog'lash

1. Koordinator **Sinf → 👥 O'quvchilar ro'yxati** da sinfdagi bolalar ismini kiritadi (har qatorda bittasi; jurnal yoki Excel'dan nusxalab joylash mumkin).
2. Ota-ona ilovada **Farzandlar** bo'limida ro'yxatdan o'z farzandini tanlaydi (ism o'zgartirilmaydi). Ro'yxatda bo'lmasa — «Farzandim ro'yxatda yo'q» orqali ismini yozadi.
3. Koordinatorga shaxsiy xabar keladi — **✅ Tasdiqlash** yoki **❌ Rad etish**. Ilovadagi ro'yxatda ham so'rovlar ko'rinadi; yangi bola ismini tuzatib tasdiqlash mumkin.
4. Tasdiqlangach ota-ona har kuni belgilay boshlaydi.

- Bitta bolaga 3 tagacha ota-ona (ona, ota, buvi) bog'lanishi mumkin; hammasi belgilay oladi va hammasiga haftalik hisobot boradi.
- Ota-ona «Ajratish» bossa, faqat o'zi ajraladi — bola va natijalari ro'yxatda qoladi.
- Koordinator ismni tuzatadi, bolani o'zi boshqaradigan boshqa sinfga ko'chiradi, ota-onani ajratadi yoki bolani o'chiradi.
- Avval ota-onalar o'zlari qo'shgan bolalar bog'langan holda qoladi; koordinator ularning ismini tuzatishi mumkin.
- **E'lonlar**: koordinator har bir e'lon ostida kim «O'qidim» bosganini (farzand ismi, ota-ona ismi, vaqti) va kim o'qimaganini ko'radi.

## Davomat

Ilovadagi alohida **Davomat** bo'limi faqat koordinator va bosh koordinatorga ko'rinadi.
- Kun ochilganda hamma "keldi" (✓) deb turadi — kelmagan bolaning belgisini olib tashlaysiz.
- Belgisi olingan bola tagida **Sababli / Sababsiz** chiqadi (tanlash majburiy) va **izoh** joyi (masalan: kasal).
- **Saqlash va guruhga yuborish** — guruhga (Muhim xabarlar bo'limiga) kelmaganlar ro'yxati ketadi: nechta keldi, nechta kelmadi, har biri sababli/sababsiz va izohi bilan. Hamma kelgan bo'lsa — "Barcha o'quvchilar darsda!".
- Shu kunni qayta o'zgartirsangiz, guruhdagi o'sha xabar yangilanadi (yangi xabar chiqmaydi).
- Oxirgi 45 kun ichidagi istalgan kunni kiritish/tuzatish mumkin. Pastda oy bo'yicha kim necha kun kelmagani ko'rinadi.

## Sinf koordinatorlari

Har bir sinf guruhida bot ma'lumotlarini **faqat bitta koordinator** tahrirlaydi: natijalarni tuzatish, insho va xulq baholari, dars jadvali, uy vazifasi, e'lonlar, sinf Excel'i, `/hisobot` va `/oylik`. Koordinatorni **bosh koordinator** tayinlaydi:
- ilovada **Maktab → 👤 Koordinatorlar** → sinf → **Tayinlash** (ro'yxatda guruh adminlari, shu sinf ota-onalari va guruhdagi «Vazifalarni belgilash» tugmasini bosgan har kim chiqadi); yoki
- sinf guruhida o'sha odamning istalgan xabariga **javob** qilib `/koordinator` yozadi.

Yangi koordinator tayinlansa, eskisining huquqi o'zi olinadi. Bosh koordinator barcha sinflarni tahrirlaydi. `DIRECTOR_IDS` hali kiritilmagan bo'lsa, eski tartib ishlaydi (Telegram guruh adminlari).

## Bosh koordinator huquqlari

`DIRECTOR_IDS` ga yozilgan kishi barcha sinflarni admin sifatida ko'radi va qo'shimcha:
- **Maktab → 📊 Excel** — butun maktab bo'yicha Excel fayl bot chatiga keladi (yoki botga `/excel` yozing). Varaqlar: *Umumiy* (bugun / shu hafta / oktyabr / o'quv yili bo'yicha jami betlar va kitoblar, sinflar kesimida), *Kunlik betlar*, *Haftalik betlar*, *Oylik betlar*, *O'quvchilar*. Sinf rahbari esa **Sinf → Excel** orqali faqat o'z sinfining faylini oladi.
- **Maktab → 📈 Maktab dinamikasi** — faol oilalar, o'rtacha natija va kitobxonlik haftalar bo'yicha grafikda; har bir sinf o'tgan haftaga nisbatan o'sdimi yoki tushdimi.
- `/sertifikat` yoki `/sertifikat 10` — oy g'oliblarining sertifikatlarini oldindan faqat o'zingizga ko'rib chiqish.
- **Maktab → Vazifalarni tahrirlash** — vazifa nomini o'zgartirish, vaqtincha o'chirish (foizga ta'sir qilmaydi, eski belgilar saqlanadi) va yangi vazifa qo'shish (15 tagacha).
- `/zaxira` — bazaning zaxira nusxasini darhol olish.
- Zaxiradan tiklash (faqat favqulodda): `python bot.py restore fayl.json.gz` (`DATABASE_URL` o'rnatilgan holda).

## Bosh koordinator bo'limlari

Bosh koordinator rolida pastki menyu: **Maktab · Hisobot · Lavozim · Sinf · Davomat · Jadval**.
- **📊 Hisobot** — 📈 Dinamika, 📥 Excel hisobot (bot chatiga keladi), ⚠️ E'tibor kerak bolalar (butun maktab bo'yicha).
- **💼 Lavozim** — har sinfga koordinator tayinlash, almashtirish, ozod qilish; faqat ko'radiganlarni qo'shish (rol nomi bilan).
- **Maktab** — reyting, hamda ikki bo'lim: **🏫 Sinflar** (yangi guruhlarni tasdiqlash, sinf turi, o'chirish) va **⚙️ Sozlamalar** (kunlik vazifalar, dam olish kunlari).

## Dam olish kunlari

**Maktab → ⚙️ Sozlamalar → 🌴 Dam olish kunlari**: nomi va sana oralig'i (masalan «Kuzgi ta'til», 9–15-noyabr). Bu kunlarda:
- 10:00 eslatma, shaxsiy eslatmalar va 20:00 kunlik natija yuborilmaydi, jonli dars xabari chiqmaydi;
- yubormagan bolaning foizi tushmaydi (yuborgan bo'lsa — odatdagidek hisoblanadi);
- «E'tibor kerak» ro'yxati bu kunlarni sanamaydi.

## E'tibor kerak bolalar

Ketma-ket 3 va undan ko'p kun (dam olish kunlarisiz) vazifa yubormagan bolalar:
- har ish kuni soat 9:00 da sinf koordinatoriga shaxsan, ota-onasining Telegram havolasi bilan (ro'yxat bo'sh bo'lsa xabar yo'q);
- ilovada **Sinf** sahifasining tepasida;
- bosh koordinatorga butun maktab bo'yicha **Hisobot** bo'limida.

## So'rovnomalar

**Sinf → 🗳 So'rovnomalar**: koordinator savol va 2–6 ta javob variantini yozadi. Ota-onalarga shaxsan tugmalar bilan boradi; har kim bitta javob tanlaydi va yakunlanguncha fikrini o'zgartira oladi. Natijalar ilovada: foiz, kim nima tanlagani, kim javob bermagani. **Yakunlash** tugmasidan keyin ovoz qabul qilinmaydi.

## Koordinatorlar reytingi (Lavozim → 🏆 Reyting)

Reyting **odam bo'yicha**: koordinatorda 1, 2 yoki 3 sinf bo'lsa ham bitta qatorda turadi, ko'rsatkichlar sinflarning o'quvchilar soniga qarab tortilgan o'rtacha, sinflari kartochka ichida alohida ko'rinadi. Sinf botdan foydalanishni boshlagan kundan oldingi kunlar foizni tushirmaydi. Har bir koordinatorga shu hafta yoki shu oy uchun 0–100 ball:
- **O'quvchilar faolligi — 30%:** sinf o'quvchilarining o'rtacha natijasi;
- **Ota-onalar faolligi — 25%:** ulangan oilalar ulushi va ish kunlari topshirish ulushi;
- **Vazifalarni vaqtida bajarish — 30%:** davomat soat 9:30 gacha belgilangani (kechroq — yarim ball), ro'yxat so'rovlari 48 soatda, murojaatlarga 24 soatda javob;
- **Sinfning maktabdagi o'rni — 15%:** 1-o'rin — 100 ball.

Kartochkada har bir qism alohida va shu sinfdan tushgan taklif / shikoyat / savollar soni ko'rinadi. Dam olish kunlari hisobga olinmaydi.

## Hisobot bo'limi (bosh koordinator)

Hisobot → **📊 Umumiy · 📋 Davomat · 📚 Kitob · 💬 Murojaat**:
- **Davomat:** davomat foizi, sababli/sababsiz, kunlar bo'yicha grafik, hafta kunlari, sinflar jadvali (davomat, sababsiz, belgilangan kunlar, 9:30 gacha belgilangani), ko'p qoldirganlar, koordinatorlar intizomi, bugun belgilanmagan sinflar.
- **Kitobxonlik:** jami betlar (o'tgan davrga nisbatan ▲/▼), o'quvchi boshiga, o'qiganlar ulushi, tugatilgan va o'qilayotgan kitoblar, kunlik grafik, sinflar reytingi, eng faol kitobxonlar, eng ko'p o'qilayotgan kitoblar.
- **Murojaatlar:** jami, hal qilingan %, javob vaqti (mediana), jarayonda / hal qilinmagan / javobsiz; qanday muammolar bilan kelishayotgani (mavzular); koordinatorlar kesimi; to'liq ro'yxat — muammo va qanday hal qilingani, holat bo'yicha saralash.
- **📥 Excel:** har bir bo'limda alohida tugma; «Umumiy» da — **to'liq hisobot** (hafta / oy / o'quv yili): Xulosa, Koordinatorlar, Davomat (sinflar, kunlar, ko'p qoldirganlar, intizom), Kitobxonlik (sinflar, kitobxonlar, kitoblar, kunlar), Murojaatlar (ro'yxat, koordinatorlar, mavzular). Fayl bot chatiga keladi. Lavozim → Reyting da ham Excel tugmasi bor.

## Ota-onalar uchun kitobxonlik hisoboti

Natija → **📚 Kitobxonlik hisoboti** (hafta / oy / o'quv yili): farzandining o'qigan betlari, necha kun o'qigani, tugatgan kitoblari, sinf o'rtachasiga nisbatan; sinfda va maktabda nechanchi o'rinda; sinfning kitobxonlari; maktab bo'yicha sinflar reytingi, eng faol kitobxonlar va eng ko'p o'qilayotgan kitoblar. Ota-ona faqat o'z farzandining hisobotini ochadi; koordinatorlar ismi ko'rsatilmaydi.

## Taklif, shikoyat, savol (murojaatlar)

- **Ota-ona:** Farzandlar → Taklif va shikoyat. Turi (taklif, shikoyat, savol) va kimga: sinf koordinatoriga yoki maktab ma'muriyatiga (ma'muriyatga ismsiz ham yuborish mumkin).
- **Koordinator:** Sinf → 💬 Murojaatlar — o'z sinfi ota-onalarining murojaatlari va javob berish; shu yerdan ma'muriyatga o'z taklif yoki shikoyatini yozadi.
- **Bosh koordinator:** Maktab → 💬 Murojaatlar — ma'muriyatga kelganlar, koordinatorlar 24 soatda javob bermaganlari va **sinflar bo'yicha** statistika: qaysi sinf (koordinator) guruhidan qancha taklif, shikoyat, savol tushgani (shu oy yoki o'quv yili).
- Ota-ona yuborishda **mavzu** tanlaydi (ta'lim, ovqatlanish, transport, to'lov, sog'liq, bino, bot, boshqa). Javob berayotgan **holat** belgilaydi: ✅ hal qilindi / ⏳ jarayonda / ❌ hal qilinmadi; javob matni — «qanday hal qilindi». Jarayondagi murojaatni keyin bir tugma bilan yopish mumkin.
- Javob va holat yuboruvchiga bot orqali shaxsan boradi.

## Seriya va nishonlar

Ota-ona ilovasida: 🔥 necha kun ketma-ket yuborilgani (dam olish kunlari zanjirni uzmaydi), eng uzun seriya va nishonlar: 7 / 30 kun ketma-ket, erta turish, to'liq kunlar, 100 / 500 / 1000 bet, kitoblar, oyning a'lochisi. Koordinator sinf ro'yxatida har bolaning seriyasini ko'radi.

## Tug'ilgan kunlar

- **Bolalar:** koordinator Sinf → O'quvchilar ro'yxati → ✎ orqali tug'ilgan sanani kiritadi. Har kuni ertalab (soat 8:00 da) bot **faqat koordinatorga** shaxsan yozadi: bugun va ertaga kimning tug'ilgan kuni, necha yoshga to'ladi. Guruhga hech narsa yuborilmaydi. Sinf sahifasida yaqin 7 kundagi tug'ilgan kunlar ko'rinadi.
- **Koordinatorlar:** bosh koordinator Lavozim → Tayinlash da har bir koordinator yonidagi «+ tug'ilgan kun» orqali kiritadi. Bot **bosh koordinatorga** bugun va ertaga tug'ilgan kuni bo'lgan koordinatorlarni yozadi.

## QR plakat

Sinf → ▣ QR plakat — bot sizga shaxsiy chatda chop etishga tayyor plakat (PNG, A4) yuboradi: maktab logosi, sinf nomi, QR kod va 3 qadamli yo'riqnoma. Ota-ona skanerlaydi → Telegram ochiladi → «Start» → farzandini tanlaydi. Bosh koordinator Maktab → Sinflar → «Barcha sinflar uchun QR plakatlar» bilan hammasini birdaniga oladi. **Diqqat:** buning uchun `requirements.txt` ham yangilangan (`qrcode` kutubxonasi).

## Rejalarim

Koordinator (Sinf → 📝 Rejalarim) va bosh koordinator (Maktab → 📝 Rejalarim) kelgusi ishini yozadi: matn, sana va soat. Bot shaxsan eslatadi:
- **1 kun qolganda** — alohida xabar;
- **1 soat qolganda** — alohida xabar.

Xabardagi «Bajarildi» tugmasi yoki ilovadagi belgi bilan yopiladi. Rejalarni faqat egasi ko'radi. Muddat o'zgartirilsa, eslatmalar qaytadan yuboriladi.

## Insho mavzulari

Haftalik insho mavzulari — **hamma ko'radi**:
- **Bosh koordinator** (Maktab → ✍️ Insho mavzulari): butun maktab uchun yoki istalgan sinf uchun; shu hafta yoki 1–3 hafta oldindan.
- **Koordinator** (Sinf → ✍️ Insho mavzulari): o'z sinfi uchun.
- «Guruhga ham e'lon qilish» belgilansa, mavzu sinf guruh(lar)iga ham chiqadi.
- **Ota-ona**: «Bugun» sahifasida shu haftaning mavzusi kartochkada; bosganda — barcha mavzular (shu hafta, kelgusi, o'tgan).
- 0-sinflarda insho yo'q — ularga ko'rinmaydi va yuborilmaydi.

## O'quvchi profili

Sinf sahifasida bolaning ismini bossangiz — profil: shu oy natijasi (o'tgan oyga nisbatan ▲/▼), sinfdagi o'rni, yuborilgan kunlar, betlar, insho va xulq; so'nggi 14 kun (kunni bossangiz — tuzatish ochiladi); davomat va qoldirgan kunlar; kitoblar; haftalik baholar; ota-onalari (Telegram havolasi bilan) va ularning murojaatlari; «E'tibor kerak» belgisi.

## Pasayish signali

Har dushanba 9:00 da bosh koordinatorga: natijasi 2 hafta ketma-ket tushgan (jami 5% dan ko'p) yoki davomati o'tgan haftaga nisbatan 5% dan ko'p tushgan sinflar, koordinatori bilan. Shu ro'yxat Hisobot → Umumiy da ham turadi. Ta'til haftalari va sinf botni ishlatmagan haftalar solishtirilmaydi.

## Koordinator bo'limlari

Koordinator rolida pastki menyu: **Sinf · Ota-onalar · Davomat · Vositalar · Jadval**.
- **Sinf** — bugungi holat, e'tibor kerak bolalar, tug'ilgan kunlar, o'quvchilar ro'yxati, haftalik baholar, reyting.
- **Ota-onalar** — 📢 E'lonlar, 🗳 So'rovnomalar va **💬 Taklif va shikoyatlar** (holat bo'yicha: javobsiz / jarayonda / hal qilindi / hal qilinmadi / hammasi), ma'muriyatga yozish.
- **Vositalar** — ✍️ Insho mavzulari, 📝 Rejalarim, 🧵 Mavzular, ▣ QR plakat, 📥 Excel hisobot.

## O'quvchi kartasi

Koordinator: Sinf ro'yxatida yoki O'quvchilar ro'yxatida ismni bosadi. Ota-ona: Natija → 🪪 O'quvchi kartasi yoki Farzandlar → «🪪 Karta» — faqat o'z farzandini, tuzatish tugmalarisiz. Ota-ona «Taklif va shikoyat» sahifasida o'z murojaatlarini holat bo'yicha (javob kutilmoqda / jarayonda / hal qilindi / hal qilinmadi) ko'radi.

Ota-ona rolida Jadvaldagi uy vazifasini o'zgartirib bo'lmaydi (koordinator bo'lsa ham — buning uchun «Koordinator» roliga o'tadi).

## Faqat ko'radiganlar (rol nomini o'zingiz yozasiz)

Bosh koordinator ko'radigan hamma narsani ko'radigan, lekin hech narsani o'zgartira olmaydigan odamlar: barcha sinflar, natijalar, davomat, ro'yxatlar, e'lonni kim o'qigani, reyting, dinamika, Excel hisobot. Ilovada tahrirlash tugmalari chiqmaydi, server ham har qanday o'zgartirishni rad etadi.

Qo'shish:
1. U odam botga `/myid` yozadi va raqamni sizga yuboradi.
2. **Maktab → 👤 Koordinatorlar** → pastda **👁 Faqat ko'radiganlar**: Telegram ID, ism va **rol nomi** (masalan: Direktor, Metodist, Zamdirektor).
3. Rol nomi uning ilovasida tepadagi tugmada chiqadi. Keyin **Tahrirlash** orqali nomni o'zgartirish mumkin.

Bunday odam biror sinfga koordinator qilib tayinlansa, o'sha sinfni tahrirlaydi, qolganlarini faqat ko'radi. `/zaxira` va yangi guruhlarni tasdiqlash faqat bosh koordinatorda.

## Rollar bo'yicha almashtirgich

Bir kishi bir vaqtda ota-ona, koordinator va bosh koordinator bo'lsa, ilova qalpog'ida rol tugmalari chiqadi. Har rolning o'z bo'limlari bor:
- **Ota-ona:** Bugun, Natija, Jadval, Farzandlar;
- **Koordinator:** Sinf, Davomat, Jadval (faqat o'zi koordinator bo'lgan sinflar);
- **Bosh koordinator** (yoki faqat ko'radiganning rol nomi): Maktab, Sinf, Davomat, Jadval (barcha sinflar).

Ilova oxirgi tanlangan rolda ochiladi. Bitta roli bor odam tugmalarni ko'rmaydi.

## O'zgartirishlar kiritish

Vazifalarni ilovaning o'zida bosh koordinator o'zgartiradi (yuqoriga qarang). Boshqa sozlamalar `bot.py` boshida. GitHub'da faylni ochib, qalam (✏️) belgisi bilan tahrirlang va **Commit changes** ni bosing — Render o'zi qayta ishga tushiradi.

## Bepul xizmatlar cheklovlari

- Render bepul serveri oyiga 750 soat beradi — bitta bot uchun butun oyga yetadi. Boshqa bepul xizmat qo'shmang, aks holda soatlar yetmay qoladi.
- Yangi kod yuklanganda bot 1–2 daqiqa javob bermasligi mumkin.
- UptimeRobot to'xtab qolsa, bot uxlaydi va birinchi xabarga ~1 daqiqada javob beradi.
- Neon bazasida 1 GB joy bor — bir necha sinf uchun yillar davomida yetadi.

## Kompyuterda sinash (ixtiyoriy)

`.env` faylida faqat `BOT_TOKEN` bo'lsa, bot kompyuterda polling rejimida ishlaydi, ilova esa http://localhost:8080/app manzilida **namuna rejimida** ochiladi. Telegram ichidagi haqiqiy ilova faqat serverda ishlaydi.

## Haftalik baholar (insho va xulq)

Sinf rahbari (guruh admini) ilovada **Sinf → ✍️ Haftalik baholar** orqali har bir o'quvchiga haftasiga bir marta ikkita baho qo'yadi (0–100):
- **Insho**
- **Xulq-atvor** — eslatma: *Ustozga hurmat, o'quvchilarga hurmat, maktab qoidalariga rioya qilish*.

Hisob: **100 ball = 7 kunlik bitta vazifa og'irligi** (50 ball — yarmi). Haftalik, oylik va umumiy foiz endi har bir vazifa ulushi bo'yicha hisoblanadi (6/7 bajarilgan kun ham hisobga kiradi); insho va xulq har biri bitta vazifa sifatida qo'shiladi. Kunlik reytingda ular ko'rinmaydi. Sinf rahbari shu haftani umuman baholamagan bo'lsa, hafta foizga ta'sir qilmaydi. Baholarni istalgan vaqtda o'zgartirish mumkin.

**Oylik hisobot** oyning oxirgi kuni soat 20:00 da (kunlik natijalardan keyin) guruhga yuboriladi; server o'sha paytda ishlamagan bo'lsa — keyingi oyning 1-kuni.

## Jonli dars holati

Jadval kiritilgan har bir sinf guruhiga bot har kuni **bitta xabar** yuboradi (ovozsiz) va pin qiladi: birinchi dars boshlanganda chiqadi, keyin har dars, tanaffus va tushlik boshlanganda **shu xabar o'zi yangilanadi** — hozir qaysi dars, ustozi, xonasi va keyingisi nima. Darslar tugagach "Bugungi darslar tugadi" deb yoziladi va pindan olinadi.
- Guruhda `/hozir` — hozirgi darsni darhol ko'rsatadi.
- O'chirish: Jadval → Tahrirlash → "Guruhga hozirgi darsni avtomatik yozish".
- Pin qilish uchun bot guruhda admin bo'lishi va "Xabarlarni pin qilish" huquqiga ega bo'lishi kerak (bo'lmasa xabar baribir yangilanadi, faqat pin qilinmaydi).

## Yuksalish maktabi brendi

- Ilova ranglari logotipdan olingan (zarg'aldoq `#FB8204` va qora). Tepada logotip va nom, ochilishda maktab ekrani.
- Guruh va shaxsiy xabarlar oxirida bitta qator imzo: *🧡 Yuksalish maktabi*.
- Sertifikatda logotip; Excel fayl nomi va sarlavhasida maktab nomi.

## Mavzular (superguruh «Topics»)

Guruhda mavzular yoqilgan bo'lsa, koordinator **Sinf → 🧵 Mavzular** bo'limida 8 turdagi xabarning har biri qaysi mavzuga borishini alohida tanlaydi:

| Tur | Nima | Tanlanmasa |
|---|---|---|
| 📝 Har bir bolaning natijasi | ota-ona belgilagan zahoti | «Qolgan xabarlar» bilan |
| ⏰ 10:00 dagi eslatma | «Belgilash» tugmasi bilan | «Qolgan xabarlar» bilan |
| 📊 20:00 dagi kunlik natijalar | kun yakuni, `/hisobot` | «Qolgan xabarlar» bilan |
| 📅 Oylik hisobot | oy yakuni, `/oylik` | «Qolgan xabarlar» bilan |
| 🏅 Sertifikatlar | oy g'oliblari | General |
| 📋 Davomat | kelmaganlar ro'yxati | «Qolgan xabarlar» bilan |
| 🟢 Dars jarayoni | jonli dars holati, uy vazifasi | General |
| 🔔 Qolgan xabarlar | koordinator xabari va boshqalar | General |

- Bot mavzuni unda xabar ko'rganda taniydi: ro'yxatda bo'lmasa, o'sha mavzuga bitta xabar yozing.
- Mavzu ichida buyruq bilan ham bo'ladi (faqat buyruqning o'zi): `/vazifalar` — natija, eslatma, kunlik va oylik hammasi; `/natijalar`, `/eslatma`, `/kunlik`, `/oylik_hisobot`, `/sertifikatlar`, `/davomat`, `/dars`, `/muhim`. `/vazifa` kabi yozilishlar va buyruqdan keyin qo'shib yozilgan matn ham qabul qilinadi. Qaytarish: masalan `/davomat o'chirish`.
- Nomida «vazifa», «sertifikat», «davomat», «dars», «muhim» bo'lgan mavzu o'zi tanlanadi. Mavzu o'chirib yuborilsa, xabar yo'qolmaydi — umumiy qismga ketadi.
- Oldingi versiyada «Vazifa natijalari» uchun tanlangan mavzu natija, eslatma, kunlik va oylik turlariga o'tadi; sertifikatlar endi General'ga boradi.

## Ikkinchi bot: 0-sinflar uchun (mustaqil)

Kod bitta, botlar ikkita. 0-sinf boti o'z Telegram boti, o'z bazasi va o'z serveri bilan alohida ishlaydi — ma'lumotlari, bosh koordinatori, koordinatorlari, vazifalari asosiy botdan butunlay ajralgan. `BOT_PROFILE=0` bo'lsa: Badantarbiya va Ehson vazifalari yo'q, haftalik baholarda faqat Xulq (insho yo'q), ilova tepasida "0-sinflar" yoziladi.

1. **Telegram:** @BotFather → `/newbot` → yangi bot (masalan `yuksalish_0sinf_bot`). Tokenni hech kimga yubormang.
2. **Neon:** **New Project** (masalan `maktab-0sinf`, Frankfurt) → ulanish manzilini nusxalang. Har bir loyiha o'z bepul chegarasiga ega.
3. **Render:** chap yuqoridagi workspace nomini bosib **+ New Workspace** (Hobby, bepul) yarating — har bir workspace'ga oyiga 750 soat beriladi, ikkala bot bir workspace'da bo'lsa soatlar oy o'rtasida tugaydi. Yangi workspace'da **New → Web Service** → shu `maktab-vazifa-bot` repozitoriyasi (GitHub ruxsatini shu workspace uchun ham bering). Sozlamalar asosiy bot bilan bir xil, Name: `maktab-0sinf`.
4. **Environment:** `BOT_TOKEN` (yangi bot tokeni), `DATABASE_URL` (yangi Neon manzili), `BOT_PROFILE` = `0`, `DIRECTOR_IDS` (bosh koordinator ID raqami).
5. **UptimeRobot:** yangi monitor — `https://maktab-0sinf.onrender.com/health`, har 5 daqiqa.
6. Yangi botni 0-sinf guruhlariga admin qilib qo'shing, guruhda `/ulash` yozing; bosh koordinator koordinatorlarni tayinlaydi.

Kod GitHub'da yangilansa, ikkala bot ham avtomatik yangilanadi.

## Ikki bot orasida almashish

Ilova tepasida ikkinchi botga o'tish tugmasi chiqadi (asosiy botda «0-sinflar ›», 0-sinf botida «1–11 sinflar ›»), Farzandlar bo'limida va `/start` xabarida ham. Botlar baribir mustaqil — faqat bir-biriga havola beradi.

1. Render → har bir botning **Environment** bo'limiga: `OTHER_BOT` = ikkinchi botning username'i (`@` belgisisiz). Asosiy botga — 0-sinf botining nomi, 0-sinf botiga — asosiy botning nomi (`maktab_vazifa_bot`). Tugma yozuvini o'zgartirish: `OTHER_BOT_LABEL`.
2. Tugma ilovani to'g'ridan-to'g'ri ochishi uchun **har ikkala bot** uchun @BotFather → `/mybots` → bot → **Bot Settings → Configure Mini App → Enable Mini App** → ilova manzili (`https://…onrender.com/app`). Buni qilmasangiz, tugma bot chatini ochadi va u yerda «Ochish» tugmasini bosish kerak bo'ladi.

## Yangi guruhlarni bosh koordinator tasdiqlaydi

Botni kimdir yangi guruhga qo'shsa, bot u yerda ishlamaydi: guruhga "tasdiqlash kutilmoqda" deb yozadi va bosh koordinatorga shaxsiy xabar yuboradi (guruh nomi, kim qo'shgani, a'zolar soni) — **✅ Tasdiqlash / ❌ Rad etish**. Xuddi shu so'rovlar ilovada **Maktab → 👤 Koordinatorlar** ekranining tepasida ham turadi.
- Tasdiqlansa — guruhga "Vazifalarni belgilash" tugmasi chiqadi, bot odatdagidek ishlaydi.
- Rad etilsa — bot guruhdan chiqib ketadi. Qayta qo'shilsa, yana so'raydi.
- Tasdiqlanmagan guruhda bot eslatma, natija, davomat yubormaydi; ota-onalar ulana olmaydi; ilovada ko'rinmaydi.
- Shu yangilanishgacha ishlab kelgan guruhlar tasdiqlangan hisoblanadi. `DIRECTOR_IDS` kiritilmagan bo'lsa, tasdiq so'ralmaydi.

## 0-sinflar — shu botning ichida

Alohida bot shart emas. Har bir guruhning turi bor: **1–11 sinf** yoki **🧸 0-sinf**.
- Yangi guruh so'rovi kelganda bosh koordinator uchta tugmadan birini bosadi: **✅ 1–11 sinf**, **🧸 0-sinf** yoki **❌ Rad etish**. Guruh nomida "0" bo'lishi shart emas.
- 0-sinf ota-onalari Badantarbiya va Ehsonni ko'rmaydi; foiz qolgan vazifalar bo'yicha hisoblanadi (5/5 = 100%). Haftalik baholarda insho yo'q, faqat xulq.
- Xato tanlangan bo'lsa: ilovada **Maktab → 👤 Koordinatorlar** → guruh tagidagi "1–11 sinf / 🧸 0-sinf" almashtirgichi.
- Qaysi vazifa 0-sinflarda ham borligini bosh koordinator **Maktab → ⚙️ Vazifalar** da har bir vazifa ostidagi "🧸 0-sinflarda ham bor" belgisi bilan tanlaydi.
- Mavjud guruhlar 1–11 sinf hisoblanadi.

## Keraksiz guruhni o'chirish

- Ilovada: **Maktab → 👤 Koordinatorlar** → guruh kartochkasi pastidagi **🗑 Guruhni o'chirish**. Bot guruhdan chiqib ketadi, guruh ilovada, statistikada, Excel'da ko'rinmaydi, unga hech qanday xabar yuborilmaydi.
- Yoki Telegram'da botni guruhdan chiqarib yuboring — bot buni sezadi va guruhni o'zi ro'yxatdan oladi.
- O'quvchilar va natijalar o'chmaydi: botni o'sha guruhga qayta qo'shib tasdiqlasangiz, hammasi qaytadi.
- Hali tasdiqlanmagan guruh — so'rovdagi **❌ Rad etish** bilan.

## Maktab: reyting va statistika bo‘limlari
Maktab sahifasida «Reyting va statistika» kartochkalari bor: 🏆 Sinflar reytingi, 🥇 O‘quvchilar reytingi, ⭐ Vazifalar bo‘yicha, 📚 Kitobxonlik.
Ularni bosh koordinator ham, koordinatorlar ham ko‘radi (koordinator menyusida «Maktab» bo‘limi bor). «Boshqaruv» kartochkalari (Sinflar, Sozlamalar, Murojaatlar…) faqat bosh koordinatorda chiqadi.
- **Sinflar reytingi**: o‘rtacha, mediana, faollik, eng past va eng yuqori natija, a’lochilar (90%+), 50% dan pastlar, o‘tgan hafta yoki oyga nisbatan o‘zgarish (▲▼), natijalar taqsimoti, kuchli va zaif vazifa, sinfning eng yaxshi o‘quvchisi. Saralash: o‘rtacha, faollik, o‘sish, mediana, kitob.
- **O‘quvchilar reytingi**: to‘liq reyting (sinf bo‘yicha filtr va ism bo‘yicha qidiruv), eng ko‘p o‘sganlar, har sinfning eng yaxshisi.
- **Vazifalar bo‘yicha**: har bir vazifaning maktab bo‘yicha bajarilish foizi, sinflar kesimi, yetakchilar.
- **Excel**: «Maktab reytinglari» (3 varaq). Bu fayl faqat bosh koordinator uchun.

## Koordinatorlar reytingi — koordinatorlarga ham
Maktab → 👔 «Koordinatorlar reytingi» (koordinator ham, bosh koordinator ham ko‘radi; Lavozim → Reyting ham o‘sha ma’lumot).
- **Sizning o‘rningiz** (koordinatorga): o‘rin, ball, o‘tgan hafta/oyga nisbatan ball va o‘rin o‘zgarishi, keyingi o‘ringacha necha ball, maktab o‘rtachasidan farq, kuchli tomon, o‘sish nuqtasi va maslahat.
- Umumiy: o‘rtacha ball, mediana, eng yuqori/eng past, bali o‘sgan/tushganlar, oilalar ulangan ulushi, ballar taqsimoti, 4 ko‘rsatkich bo‘yicha maktab o‘rtachasi va yetakchilari.
- Koordinator boshqalarning faqat ballarini ko‘radi; murojaatlar va kechikishlar tafsiloti faqat o‘ziniki va bosh koordinatorga ko‘rinadi.
- Excel (Koordinatorlar varag‘i): o‘tgan davr bali, ball o‘zgarishi, o‘rin o‘zgarishi, kuchli va zaif tomon.
- Shanba, yakshanba va dam olish kunlari davomat so‘ralmaydi; e’tibor ro‘yxati ham yuborilmaydi.

## Tavsiya etilgan kitoblar
Kitobxonlik bo‘limlarida (Maktab → Kitobxonlik, Hisobot → Kitob, ota-onada Natija → Kitoblar javoni va Kitobxonlik hisoboti) «📚 Tavsiya etilgan kitoblar» kartochkasi bor. Ikki ro‘yxat: **Ustoz Muhammadali Eshonqulov tavsiyasi** va **Maktab tavsiyasi**. Hamma ko‘radi; kiritish va tahrirlash — bosh koordinatorda.
- **Ro‘yxat bilan kiritish**: har qatorda bitta kitob, bir yo‘la 500 tagacha (Word, Excel, Telegramdan nusxa). Masalan: `1. O‘tkan kunlar — Abdulla Qodiriy (14–18 yosh)`, `Sariq devni minib - X. To‘xtaboyev 10+`, Excel ustunlari: nom | muallif | yosh. Raqamlar va belgilarni bot o‘zi olib tashlaydi, ro‘yxatda bor kitob qayta qo‘shilmaydi.
- **Yosh chegarasi**: har kitobga «...dan – ...gacha» (yoki «12+»). Yoshi yozilmagan qatorlar uchun umumiy yosh oralig‘ini kiritish mumkin. Ro‘yxatni yosh bo‘yicha saralash bor.
- Ota-onaga: farzandining yoshi (tug‘ilgan kunidan, bo‘lmasa sinfidan taxminan) va «🎯 yoshiga mos» kitoblar; «＋ Javonga» — kitob farzandning Kitoblar javoniga qo‘shiladi.
- Har kitob yonida maktabda nechta o‘quvchi o‘qiyotgani va tugatgani.

## Mavzularni bot o‘zi yaratadi
Sinf → 🧵 Mavzular: «✨ Mavzularni bot o‘zi yaratsin» — bir bosishda guruhda «📊 Vazifalar», «📋 Davomat», «🏅 Sertifikatlar», «🟢 Dars jarayoni» mavzulari ochiladi va xabarlar o‘sha joyga yo‘naltiriladi (shu nomli mavzu bor bo‘lsa — o‘sha ishlatiladi; allaqachon bog‘langan tur o‘zgarmaydi). Bosh koordinatorda «Barcha sinflarda» tugmasi ham bor.
Buning uchun bot guruhda **admin** bo‘lishi va **«Mavzularni boshqarish»** huquqi yoqilgan bo‘lishi kerak. Bot admin bo‘lmasa, guruhdagi oddiy xabarlarni ko‘rmaydi (Telegram cheklovi) — mavzuga yozilgan xabardan keyin ham u ro‘yxatda chiqmaydi; ilova buni ogohlantiradi.

## Oilaviy reja boti (ixtiyoriy, shu servisning o‘zida)
`family.py` + `webapp/oila.html`. Maktab boti bilan bitta Render servisida ishlaydi (Render soati ko‘paymaydi), lekin token, baza, manzillar va kirish — alohida. `FAMILY_BOT_TOKEN` kiritilmasa, umuman ishga tushmaydi.
- **Bo‘limlar:** Bugun (vazifalar: men / turmush o‘rtog‘im / ikkalamiz; vaqt; bir marta, har kuni, ish kunlari yoki tanlangan kunlar), Maqsadlar (hafta/oy, +/−), Xarid ro‘yxati, Natija (bajarilish %, ketma-ket kunlar, kunlar grafigi, ko‘p qolganlar).
- **Eslatmalar:** ertalab bugungi reja, vazifa vaqtida (yoki 5–60 daqiqa oldin, «✅ Bajarildi» tugmasi bilan), kechqurun kun yakuni. Har kim vaqtini Sozlamalarda o‘zi tanlaydi.
- **Render → Environment:** `FAMILY_BOT_TOKEN` (BotFather), `FAMILY_DATABASE_URL` (alohida Neon loyihasi), `FAMILY_IDS=111111111,222222222` (ikkalangizning Telegram ID; botga /start yoki /myid yozib bilasiz).
- Manzillar: ilova `/oila`, webhook `/oila/webhook`, API `/fapi/...`.
- **Rollar (3 kishi):** `FAMILY_IDS` — er-xotin (teng huquqli: vazifa, maqsad, xarid — hammasi umumiy; ruhiyatni har kim o‘ziniki belgilaydi, ikkinchisiniki ko‘rinadi). `FAMILY_MANAGER_IDS` — **Menejer** (alohida odam yoki er-xotindan biri — o‘sha holda o‘z vazifalari ham, Menejer huquqlari ham bo‘ladi): ikkalasining hamma narsasini ko‘radi va tahrirlaydi, ruhiyat me’yorlarini belgilaydi, kechqurun «Oila kuni yakuni» keladi.
- **🕌 Ruhiyat:** o‘zgarmas kunlik me’yorlar (masalan Qur’on 10 bet, kitob 20 bet — Menejer bir bosishda ikkalasiga qo‘yadi; «Bugun» sahifasida ham ko‘rinadi); Qur’on — kunlik majburiy bet, mushafdagi joriy bet va xatmlar soni; qazo namozlar — kunlik majburiy son, jami qarz, qolgani va taxminiy tugash sanasi; kitobxonlik — hozir o‘qilayotgan (necha bet, qaysi betda, qachongacha, kuniga necha bet kerak, bugun necha bet o‘qildi, o‘rtacha sur’at, jadvaldan oldinda/ortda), o‘qimoqchi va o‘qilgan kitoblar. Ertalabki reja, kechki yakun va Natija bo‘limida ham ko‘rinadi.

### Oilaviy bot — 3-versiya
- **Bo‘limlar:** 📅 Bugun · 🕌 Ruhiyat · 📚 Kitob · 💰 Xarajat (ichida 🛒 Xaridlar) · 🎯 Maqsad · 📊 Natija.
- **🔁 O‘zgarmas vazifalar** (birinchi ishga tushishda o‘zi qo‘shiladi, Menejer o‘zgartiradi): har kuni Qur’on 10 bet, kitob 20 bet, qazo 5 ta, Tahajjud, zikr 1000 ta; har hafta birga sayr va kino. Me’yordan ortig‘i **ziyoda** bo‘lib yoziladi. Haftalik vazifalar dushanba/juma/yakshanba ertalab va shanba/yakshanba 14:00 da (bajarilmagan bo‘lsa) eslatiladi.
- **🌸 Uzrli kunlar:** Menejer sanalarni kiritadi; shu kunlarda namoz, Qur’on va «uzrli kunda talab qilinmaydi» belgili vazifalar so‘ralmaydi, eslatilmaydi va statistikani buzmaydi. Faqat Menejer va egasi ko‘radi.
- **🧮 Qazo hisoblagich:** tug‘ilgan sana, balog‘at yoshi, namozni muntazam boshlagan sana, o‘qilgan ulush, vitr, ayollar uchun hayz/nifos — jami va har namoz bo‘yicha; Menejer qarz sifatida saqlaydi.
- **💰 Xarajatlar:** Zarur / Ehtiyoj / Xohish, naqd / karta, kim to‘ladi, sana; oy bo‘yicha jami, turlar, to‘lov usuli, kunlar, kim sarfladi, o‘tgan oyga nisbatan. Xarid «olindi» deb belgilanganda narxi yozilsa — xarajatga o‘tadi.
- **📚 Kitob:** o‘qilmoqda, o‘qimoqchi, o‘qilgan, **Ustoz Muhammadali Eshonqulov tavsiyasi** va **uy kutubxonasi** (ro‘yxat bilan kiritish; «＋ O‘qimoqchi», «📗 O‘qigan»).
- **Rol tanlash:** er-xotindan biri Menejer ham bo‘lsa, tepadagi 👤/⭐ tugmasi bilan «A’zo» yoki «Menejer» sifatida kiradi.
- **📊 Natija:** Vazifalar · O‘zgarmaslar (kerak / bajarildi / ziyoda / necha kun me’yor bajarildi) · Kitob · Xarajat.

### Oilaviy bot — 4-versiya
- **📊 Natija davrlari:** Kun · Hafta · Oy · Yil · Umumiy (‹ › bilan oldingi kun/hafta/oy/yilga o‘tiladi). Yil va umumiyda ustunlar hafta yoki oy bo‘yicha jamlanadi.
- **🌸 Matn:** «Bugun uzrli kun» o‘rniga «Bugun namoz va Qur’on bilan bog‘liq amallarni qilmasligingiz kerak» (turmush o‘rtog‘i/Menejer ko‘rganda — «qilmasligi kerak»).
- **📖 Qur’on — betlar majburiy:** faqat «qaysi betdan — qaysi betgacha» yoziladi (604-betdan o‘tib boshidan davom etsa ham bo‘ladi, masalan 600 → 5 — xatm hisoblanadi). Keyingi o‘qish qaysi betdan ekani ko‘rinadi; xato yozuvni o‘chirish mumkin. Faqat son yuborilsa — rad etiladi.
- **⏰ Eslatma vaqtlari — faqat Menejer:** Sozlamalar → «⏰ Eslatma vaqtlari»: har a’zoning ertalab/kechqurun/vazifadan oldin vaqti, Menejerning oila yakuni vaqti va haftalik vazifalar eslatmasi vaqti (standart 14:00). A’zolar o‘z vaqtini faqat ko‘radi.

### Oilaviy bot — 5-versiya
- **📅 Qazo daftari** (Ruhiyat → Qazo → «Qaysi namozni o‘qidim»): qazo davri (balog‘atdan namozni boshlagan kungacha — Qazo hisoblagichdagi sanalar) kunma-kun; har kunning Bomdod, Peshin, Asr, Shom, Xufton, Vitr namozini alohida belgilash (masalan 2019-yil 31-mart Bomdod ✓). Har belgi qolgan qazoni 1 taga kamaytiradi va bugungi qazo me’yoriga qo‘shiladi; bekor qilinsa — qaytadi. «Navbatdagi kun», oy/yil tanlash, kunning hammasini bir bosishda belgilash, jami / to‘liq kunlar statistikasi.
- **👁 Bir-birinikini ko‘rish:** er-xotin bir-birining vazifalari va o‘zgarmas vazifalarini ko‘radi, lekin o‘zgartira/belgilay olmaydi (Menejer — hammasini). Turmush o‘rtog‘iga vazifani Menejer qo‘shadi. Uzrli kunlar turmush o‘rtog‘iga ko‘rinmaydi.
- **🤝 Birga bajariladigan vazifalar** («Ikkalamiz» vazifalari va Birga sayr/kino): biri belgilasa — ikkalasida belgilangan bo‘ladi.
- **🏠 Oila kutubxonasi:** ikkalasi ham kitob qo‘shadi (bittalab forma: nomi, muallif, bet, qayerda turibdi; yoki ro‘yxat bilan). Kim kiritgani ko‘rinadi; o‘chirish — kiritgan yoki Menejer.
- **Ism:** ilovada «Men» o‘rniga ism yoziladi.
- **💰 Xarajat sohalari** (20 ta): Oziq-ovqat, Uy-joy va kommunal, Transport, Avtomobil, Sayohat, Kiyim-kechak, Sog‘liq va dori, Ta’lim, Bolalar, Kitoblar, Aloqa va internet, Uy jihozlari/texnika, Kafe va restoran, Dam olish, Sovg‘a va marosimlar, Sadaqa va ehson, Go‘zallik, Sport, Qarz va kredit, Boshqa. Nomidan avtomatik taxmin qilinadi (taksi → Transport). Statistika: har soha summasi, ulushi, soni, o‘rtacha chek, eng katta xarajat, o‘tgan oyga nisbatan ▲▼, Zarur/Ehtiyoj/Xohish va naqd/karta bo‘yicha, kim sarfladi, 6 oylik dinamika; Natija → Xarajatda har qanday davr uchun. Eski xarajatlar «Boshqa»da turadi.

### Oilaviy bot — 6-versiya
- **Dizayn:** ixchamroq (zich oraliqlar, bir xil kartalar, yengil soya), bo‘lim ichidagi yorliqlar (Ruhiyat: Qur’on·Qazo / Ro‘za / Hifz; Xarajat: Xarajatlar / Byudjet / Xaridlar; Oila: Maqsadlar / Muhim sanalar). «Maqsad» tabi «Oila» deb nomlandi.
- **🏅 Oila indeksi (0–100):** vazifalar 30%, ruhiyat me’yorlari 35%, kitob 15%, byudjet intizomi 20%; oila va har kim bo‘yicha, oyma-oy grafik, o‘tgan oyga nisbatan. O‘tgan oylar keshlanadi.
- **🗓 Yil kalendari:** 12 oylik issiqlik xaritasi — Umumiy / Qur’on / Vazifalar / Qazo / Kitob; faol kunlar, me’yor bajarilgan kunlar, hozirgi va eng uzun zanjir.
- **🌙 Ro‘za:** Ramazon 30 kunlik jadvali (tutildi / qoldirildi → qazo ro‘zaga), qazo ro‘za hisobi (oldingi yillar + qoldirilgan − tutilgan), nafl ro‘za takliflari (Dushanba, Payshanba, Ayyomi biyz, Arafa, Ashuro, Shavvol 6 kuni), fidya hisoblagichi, hayit kunlari taqiqi.
- **🌙 Hijriy sana:** Bugun sahifasida; islomiy kunlar ro‘yxati (Ramazon, Qadr kechasi, hayitlar, Arafa, Ashuro, hijriy yangi yil). Hisob-kitob usulida — Menejer ±1–2 kun tuzatadi.
- **🧠 Hifz:** 114 sura (oyatlar soni bilan), yodlanmoqda (nechta oyat), yodlangan, takrorlash jadvali (1, 2, 4, 7, 14, 30, 60, 90 kun; «qiyin» — boshidan), 30-pora progressi, zanjir.
- **📅 Muhim sanalar:** tug‘ilgan kun, yillik (yoshi / necha yil), silai rahm — har N kunda ziyorat («✓ Bordim»), ogohlantirish 0/1/3/7 kun oldin.
- **📚 Kitob xulosasi:** o‘qilgan kitobga baho (★), xulosa va iqtiboslar (bet bilan); Ustoz ro‘yxati bo‘yicha har kimning progressi.
- **📊 Byudjet:** Ehtiyoj va Xohishga haftalik va oylik limit, jami oylik byudjet (Zarurga limit yo‘q); qolgan summa va kunlik ruxsat, 80% / 100% ogohlantirish, 8 haftalik va 6 oylik tarix; xarajat kiritishda «bu haftada qoldi» ko‘rinadi. Limitni Menejer qo‘yadi.
- **🗄 Zaxira nusxa:** Sozlamalar → «Zaxira nusxa (Excel) olish» — bot fayl yuboradi (14 varaq). Haftalik avtomatik — Menejer yoqsa.
- **🔒 Shaxsiy yozuvlar:** vazifa va xarajatni «faqat o‘zim ko‘raman» qilish — boshqa hech kim (Menejer ham) ko‘rmaydi, zaxira nusxaga ham faqat egasiniki tushadi.
- **🔔 Bildirishnomalar** (Sozlamalar → Eslatmalar, Menejer yoqadi; standart — o‘chiq): islomiy sanalar, muhim sanalar, byudjet ogohlantirishi, haftalik zaxira.

### Oilaviy bot — 7-versiya
- **🕌 5 mahal namoz va Vitr** — o‘zgarmas vazifa: Bugun va Ruhiyat sahifasida vaqtlari bilan (Toshkent yoki tanlangan viloyat; hisob-kitob, Hanafiy asr). Belgilanmagan namoz ertasi bomdod kirganda **qazoga qo‘shiladi** (uzrli kunlar bundan mustasno); kechagisini 7 kun ichida tuzatish mumkin.
- **🕋 Qazo — namoz va rakat bo‘yicha:** Bomdod 2, Peshin 4, Asr 4, Shom 3, Xufton 4, Vitr 3 rakat; har namoz uchun qarz, qoldirilganlar (+), qolgani va rakatlari; «+ / −» bilan qaysi qazo o‘qilgani yoziladi. Jami: «qoldi N ta · M rakat».
- **📿 Kitoblardan eslatmalar** (foydalanuvchi yuklagan kitoblardan so‘zma-so‘z, manba va bet bilan): namoz vaqti tugashidan 30 daqiqa oldin, kechikkan vazifa (1 soatdan keyin), kun yakunida, qazoga o‘tgan namozlar haqida ertalab. Menejer yoqadi (standart — o‘chiq).
- **👁 Huquqlar:** a’zo turmush o‘rtog‘ining vazifa va **maqsadlarini** faqat ko‘radi; o‘zgartirish — faqat Menejer.
- **🎯 Maqsadlar umumiy:** «Bir martalik ish» (bozorga chiqish, bog‘ga borish…) yoki «Son bilan».
- **☎️ Ota-onam bilan suhbat** — har kungi o‘zgarmas vazifa.
- **💼 Ish bo‘limi** (yangi tab) — faqat egasi ko‘radi, Menejer ham emas: Eyzenxauer matritsasi, loyihalar, muddat, holat (Rejada → Jarayonda → Bajarildi), fokus taymeri (15/25/50/90 daq), ish kundaligi, statistika.

### Oilaviy reja — 8-versiya
- **Qazo ro‘za hisoblagich** (Ruhiyat → Ro‘za → 🧮 Hisoblagich): tug‘ilgan sana, balog‘at yoshi, ro‘zani muntazam tuta boshlagan sana, o‘sha yillarda tutilgan ulush; ayollar uchun har Ramazondagi hayz kunlari. Natija Ramazonlar bo‘yicha (hijriy yil, kunlar). «Qarz sifatida saqlash» — faqat Menejer.
- **Qazo uzish**: «＋ Qazo ro‘za tutdim» — progress (% uzildi, bu hafta nechta), Ramazonlar bo‘yicha uzilganlar (eng eski Ramazondan boshlab).
- **Reja**: haftada 1–7 kun — tugash sanasi avtomatik hisoblanadi.

### Oilaviy reja — 9-versiya
- **Yillik hisobot (PDF)** — Natija → Indeks → «📕 Yillik hisobot»: yilni tanlab «Hisobotni yuborish», PDF Telegram chatiga keladi. Botda: `/hisobot` yoki `/hisobot 2026`.
  Sahifalar: muqova va asosiy xulosalar, oilaviy indeks; faollik kalendari (365 kun), vazifalar; ibodat va odatlar; kitoblar (baho, iqtibos); xarajatlar (oyma-oy, sohalar, limit); ish va fokus (faqat egasiga).
  Menejer turmush o‘rtog‘ining hisobotini ham oladi (ish bo‘limisiz). 1-yanvar ertalab avtomatik yuborish — Sozlamalar → Bildirishnomalar → «📕 Yillik hisobot» (standart o‘chiq).
  Shriftlar (Noto, bepul litsenziya) birinchi hisobotda GitHub’dan avtomatik yuklanadi. `requirements.txt` ga `reportlab` qo‘shildi.
- **Oflayn ishlash**: internet uzilsa — oxirgi ko‘rilgan ma’lumot ko‘rsatiladi, belgilashlar (vazifa, namoz, Qur’on, qazo, ro‘za, xarajat, xarid, ish...) navbatga yoziladi va aloqa tiklanganda o‘zi yuboriladi (takror bajarilmaydi; kechagi amal kechagi kun nomidan yoziladi). Ilova yopilsa ham navbat saqlanadi.

### Oilaviy reja — 10-versiya
- **Maxfiy muhim sanalar** — sana formasida «🔒 Maxfiy — faqat o‘zim ko‘raman». Turmush o‘rtog‘iga ham, Menejerga ham ko‘rinmaydi; ertalabki eslatma faqat kiritganga keladi.
- **Kontaktlar** (Oila → 📇 Kontaktlar): 12 guruh, 99 soha (uy ta’miri, avtomobil, 19 xil shifokor, ta’lim, marosim, huquq-moliya, davlat va kommunal…).
  Ism, 2 ta raqam, Telegram, mutaxassislik, narx, manzil, baho, izoh; qidiruv (ism/soha/raqam), ⭐ sevimlilar (har kimniki alohida), 🔒 maxfiy kontakt,
  bitta tugma bilan qo‘ng‘iroq, murojaatlar tarixi — summa bilan va xohlansa xarajatlarga avtomatik yoziladi (soha bo‘yicha). Zaxira Excel’ga ham qo‘shildi.
- **Ruhiyat natijalari** (namoz, Qur’on, qazo, ro‘za, hifz, kitob, odatlar) — faqat egasi belgilaydi: turmush o‘rtog‘i ham, Menejer ham o‘zgartira olmaydi, faqat ko‘radi.
  Menejerda me’yor, qazo qarzi va uzrli kunlarni belgilash qoladi.

### Oilaviy reja — 11-versiya
- **Kitob tahrirlash** — barcha holatlarda: o‘qilmoqda (✏️), o‘qimoqchi (✏️), o‘qilgan (kitobni ochib → «ma’lumotlarini tahrirlash», tugatilgan sanasi ham).
- **Takror kitobdan himoya**: nom yozilayotganda ro‘yxatda bor-yo‘qligi darhol ko‘rsatiladi (kirill/lotin, tutuq belgisi, «1.» raqam, katta-kichik harf farqi yo‘q; jildlar alohida kitob);
  saqlashda takror topilsa — ogohlantiradi, «baribir saqlash» mumkin. Oila kutubxonasi / Ustoz tavsiyasi / turmush o‘rtog‘idagi kitobdan muallif va bet o‘zi to‘ldiriladi.
- **Bugungi mutolaa**: «Kitob» bosilganda o‘qilayotgan kitoblar ro‘yxati chiqadi — har biriga necha bet o‘qilgani alohida yoziladi (bir kunda 2–3 kitob bo‘lsa ham).
- **Muhim sanalar**: tepada grigoriy sana (hafta kuni bilan) va hijriy sana; ogohlantirishda standart — «o‘sha kuni (tavsiya)», eslatma qaysi kuni kelishi aniq ko‘rsatiladi.
- **Ish bo‘limi**: ⭐ kunning 1–3 asosiy ishi; ☑ qadamlar (checklist) va progress; ⏱ taxminiy vaqt va haqiqiy fokus vaqti (rejalashtirish aniqligi %); ▥ Kanban doska;
  ⏸ «Kutilmoqda» holati (kimdan nimani kutayotganingiz); 🔁 takrorlanadigan ishlar (bajarilganda keyingisi o‘zi qo‘shiladi); 🔎 qidiruv; 🗓 haftalik sharh (avtomatik xulosa + yutuqlar, to‘siqlar, kelasi hafta maqsadlari);
  Fokus bo‘limida ish tanlanganda vaqt o‘sha ishga yoziladi. Bildirishnomalar → «💼 Ish vaqti eslatmasi» (standart o‘chiq): ish vaqtida faqat egasiga.

### Oilaviy reja — 12-versiya
- **🔥 Ketma-ket kunlar** (Ruhiyat tepasida): namoz 6/6, Qur’on, qazo, kitob me’yori, vazifalar to‘liq, fokus kuni, to‘liq kun — joriy va eng uzun seriya.
  Uzrli kun seriyani uzmaydi; bugun hali belgilanmagan bo‘lsa ham uzilmaydi (kechagacha hisoblanadi). Seriya uzilsa — kitobdan motivatsiya.
- **🏅 Yutuqlar** (Ruhiyat → «Yutuqlar», Natija → Indeks): 27 ta yig‘ma yutuq (pora, xatm, kitoblar, qazo 100/500/1000, qazodan ozod, ro‘za, hifz, Amma porasi, vazifalar, fokus, iqtiboslar, a’lo oy)
  + har seriya uchun 7/30/100/365 kun nishonlari. Birinchi marta olinganda «🎉 Yangi yutuq» ko‘rsatiladi, sanasi saqlanadi.
- **💬 Motivatsiya** (vazifa qoldirilganda): Bugun sahifasida vaqti o‘tgan yoki kecha qoldirilgan vazifa bo‘lsa — kitobdan iqtibos (Klir «Atom odatlar», Treysi «Samaradorlikning 21 yo‘li»,
  Allen «Insonning fikrlashi», Kovi «7 ko‘nikma» + G‘azzoliy); so‘zma-so‘z, bet bilan. Xabarlarda (ertalab «kecha qoldi», kechqurun qolganlar, 1 soat kechikkan vazifa) — «📿 Kitoblardan iqtibos va motivatsiya» yoqilganda.
- **🕓 O‘zgarishlar tarixi va tiklash** (Sozlamalar): kim, qachon, nimani o‘chirgan/o‘zgartirgan (maydonlar farqi bilan). O‘chirilgan vazifa (bajarilganlari bilan), xarajat, kitob (betlar, iqtiboslar),
  maqsad, sana, kontakt (murojaatlar bilan), ish, kutubxona, ro‘za — 30 kun ichida «↩︎ Tiklash». Maxfiy yozuvlar faqat egasiga; Menejer qolganini ko‘radi va tiklaydi. Tarix 90 kun saqlanadi.

### Oilaviy reja — 13-versiya
- **Kun yakuni — 23:55** (standart; 21:00 da qolganlar avtomatik 23:55 ga o‘tadi, Menejer yakuni 23:56). Server kechiksa yoki qayta yonsa, yakun tun yarmidan keyin (03:00 gacha) ham kechagi kun nomidan yetib boradi, takrorlanmaydi.
- **Kutubxona ↔ Ustoz tavsiyasi**: Ustoz ro‘yxatida uyda bor kitoblarga «🏠 uyda bor · javon», uy ro‘yxatida «Ustoz tavsiyasi» belgisi; taqqoslash imlo farqiga chidamli (kirill/lotin, tutuq, muallif qisqartmasi).
  Ustoz ro‘yxatida «🏠 Kutubxonamizda bor» filtri. Kitob holati (o‘qiyapti/o‘qigan) ikkala ro‘yxatda ham bir xil ko‘rinadi.
- **Tahrirlash** (✏️): kutubxona va Ustoz tavsiyasi kitoblarini ikkalangiz ham tahrirlaysiz (nom, muallif, bet, javon, izoh); o‘zgarishlar tarixiga yoziladi. Ustoz ro‘yxatiga bitta kitobni forma bilan qo‘shish.
- **Yozayotganda tavsiya**: kutubxonaga kitob nomini yozayotganda Ustoz tavsiyasidagi (va boshqa ro‘yxatlardagi) mos kitoblar chiqadi — bitta bosishda nom, muallif, bet to‘ladi; shu ro‘yxatda bor bo‘lsa — ogohlantiradi.

### Oilaviy reja — 14-versiya
- **Seriyalar ko‘paydi**: avvalgi 7 tasiga qo‘shimcha — 🌅 Bomdod o‘z vaqtida, 💰 Xarajat yozilgan kun, 🛡 Xohishsiz kun, 🔁 Hifz takrori, 📓 Ish kundaligi (faqat egasiga), 🕊 Qur’on (me’yorsiz),
  va **har bir kunlik odat alohida** (Tahajjud, Zikr, Ota-onam bilan suhbat…). Darajalar: 3, 7, 14, 30, 60, 100, 200, 365 kun. Ruhiyatda dastlabki 9 tasi, qolgani «Yana N ta seriya» ostida.
- **Rag‘batlar 78 ta** (avval 27) + har seriya uchun 8 daraja (jami 150+): 5 va 10 xatm, 30/60/114 sura (Hofiz), 100 hifz takrori, 30/100/365 to‘liq namoz kuni, 1 000/5 000 namoz,
  qazo 2 500/5 000, to‘liq Ramazon, 30 nafl, 100 ro‘za, 100/1 000 odat, ota-ona 30/100, 50/100 kitob, 10/25 ming bet, 50 iqtibos, 10 xulosa, Ustoz ro‘yxatidan 10 / hammasi,
  2 500/5 000 vazifa, 10/50 maqsad, 30/100 to‘liq kun, 250/500 soat fokus, 500 ish, 4/12 haftalik sharh, 100/1 000 xarajat, byudjet 3/6/12 oy, 3/6 a’lo oy, mukammal oy (95),
  10/50 kontakt, kutubxona 50, 10 sana. Yutuqlar oynasi guruhlangan: Ibodat, Qur’on va hifz, Kitob, Intizom, Ish, Moliya, Oila, Ketma-ket kunlar.

### Oilaviy reja — 15-versiya
- **🔮 Tugash sanalari** (Natija → Indeks): Qur’on xatmi, qazo namozlar, qazo ro‘zalar, har bir o‘qilayotgan kitob, yillik kitoblar soni, hifz (Amma porasi), ochiq ishlar (egasiga), joriy maqsadlar —
  har biri uchun ikki sana: me’yor bo‘yicha va oxirgi 30 kundagi haqiqiy sur’at bo‘yicha; maqsadlarda «ulguradi / sur’at yetmaydi».
- **🍲 Oshxona** (Oila → Oshxona): 30 ta milliy va oilaviy retsept bilan boshlanadi (palov, mastava, sho‘rva, lag‘mon, manti, somsa, chuchvara, dimlama, norin, qozon kabob, beshbarmoq, dolma…
  — masalliqlar miqdori va bosqichlari bilan; o‘zingizga moslab tahrirlash mumkin).
  - «🎲 Nima pishiramiz?» — vaqt (≤30 daq / 1 soat / 2 soat), toifa, teglar (tez, arzon, mehmon, bayram, yengil, qish/yoz, go‘shtsiz, bir qozonda, tovuqli), «faqat uyda bor masalliqlar bilan»;
    taklif uzoq pishirilmagan, masalliqlari bor, sevimli va baholi taomlarni oldinga chiqaradi; «Boshqasini».
  - Retsept: porsiya ± — miqdorlar o‘zi qayta hisoblanadi (g/ml 5 ga, dona 0,5 ga yaxlitlanadi); uyda bor masalliqlar ✓; «Pishirdim» (sana, baho, izoh), ⭐ sevimli (har kimniki), «Xaridga», «Menyuga», ✏️.
  - «🗓 Hafta menyusi»: 7 kun × nonushta/tushlik/kechki; «Xaridga» — haftadagi barcha masalliqlardan uyda yo‘qlari xarid ro‘yxatiga (takrorlar jamlanadi, tuz/un/yog‘ kabi asosiylar qo‘shilmaydi);
    bugungi menyu ertalabki xabarda.
  - «🧺 Uyda bor» — masalliqlar ro‘yxati. Qo‘shish/tahrir — ikkalangiz; o‘chirilgan retsept 30 kun tiklanadi; retseptlar Excel zaxirasida.

### Oilaviy reja — 16-versiya
- **Yozayotganda tavsiya** (oldin kiritilganlardan, ikkalangizniki): muallif (kitob va kutubxona formalarida), retsept manbasi («Onam»…), kontakt mutaxassisligi/tashkiloti, kutubxona javoni.
  Maydon ostida chiplar chiqadi — bosilsa to‘ladi; eng ko‘p ishlatilgani oldinda; kirill/lotin farqsiz; bo‘sh maydonga fokus — eng ko‘p ishlatilganlar.

### Oilaviy reja — 17-versiya
- **Kitoblarni tartiblash** — har ro‘yxatda «Tartib:» chiplari, tanlov telefonda eslab qolinadi:
  O‘qilmoqda — jarayon, yangi, A–Ya, muallif, bet; O‘qimoqchi — yangi, eski, A–Ya, muallif, bet; O‘qilgan — tugatilgan sana, baho, A–Ya, muallif, bet;
  Ustoz tavsiyasi — ro‘yxat tartibi (Ustoz bergan raqam), A–Ya, muallif, bet, yangi; Oila kutubxonasi — yangi, A–Ya, muallif, bet, javon. Kutubxonada kiritilgan sana ko‘rinadi.

## 18-versiya — 🌿 Kunning hikmati

- **Bugun sahifasida** har kuni bitta hikmat chiqadi: kitoblaringizdan so‘zma-so‘z iqtibos, manbasi va beti bilan (92 ta havza: Qobusnoma, Temur tuzuklari, Atom odatlar, 7 ko‘nikma, Vavilonlik eng boy odam, Samaradorlikning 21 yo‘li va boshqalar).
- Hikmat sana bo‘yicha deterministik — ikkalangizga bir xil chiqadi, 30 kun ichida takrorlanmaydi. ‹ › bilan oldingi kunlarning hikmatini ko‘rish mumkin.
- **📋 Nusxa**, **📤 Ulashish** (Telegram orqali), **✍️ O‘zimizniki** — oila a’zolari o‘z hikmatini (hadis, iqtibos) qo‘shadi; u ham havzaga qo‘shilib, kunning hikmati bo‘lib chiqadi. O‘chirish — qo‘shgan odam yoki Menejer.
- **Ertalabki xabarga qo‘shish** — Sozlamalar → Bildirishnomalar → «🌿 Kunning hikmati» (standart o‘chiq).
- API: `GET /fapi/hikmat?d=` · `GET /fapi/hikmat?list=1` · `POST /fapi/hikmat {text, source}` / `{delete: idx}`.

## 19-versiya — Kunning hikmati faqat diniy manbalardan

- Havza qayta tuzildi: **84 ta** hikmat — Imom G‘azzoliy («Mukoshafat-ul qulub», «Ihyou ulumid-din», «Qiyomat va Oxirat», «Ey, farzand»), Jaloliddin Rumiy («Masnaviyi ma’naviy», 1- va 3-kitob), Oiz al-Qarniy («Mahzun bo‘lma»), Attor («Tazkirat ul-avliyo»), Shayx Muhammad Sodiq («Baxtiyor oila»). Hammasi so‘zma-so‘z, bet bilan.
- Dunyoviy kitoblar (Qobusnoma, Temur tuzuklari, Atom odatlar, Vavilonlik va h.k.) kunning hikmatidan chiqarildi; ular faqat vazifa qoldirilganda chiqadigan motivatsiyada qoladi.

## 20-versiya — Tezlik

- **Server keshi.** Bir xil GET so‘rovga (kim, qaysi sahifa, qaysi kun) bazaga biror yozuv bo‘lmaguncha va 5 daqiqagacha javob xotiradan qaytadi (`X-Cache: hit`). Har qanday yozuv (`db.execute/insert`) `db.ver`ni oshiradi — kesh o‘z-o‘zidan eskiradi. `/fapi/motiv` vaqtga bog‘liq, keshlanmaydi.
- **Ilovada xotira keshi (stale-while-revalidate).** Bo‘limga qayta kirganda oldingi javob darhol chiziladi, orqada yangisi so‘raladi, farq bo‘lsa sahifa yangilanadi. Yozuvdan keyin kesh tozalanadi. Faol bo‘limni qayta bossangiz — majburan yangilanadi.
- **Parallel so‘rovlar.** Bugun (4 ta), Ruhiyat (3 ta) va Natija (4 ta) sahifalari so‘rovlarni ketma-ket emas, bir vaqtda yuboradi — kutish 3–4 barobar qisqaradi.
- **DB keep-alive.** Har daqiqalik tick `SELECT 1` bilan ulanishni iliq tutadi (Neon uxlab qolmaydi, pool ulanishi uzilmaydi).
- Tekshirish: `test_family_v20.py`.

## 21-versiya — Qotishni bartaraf etish

- **Sabab:** Natija bo‘limi bir ochilishda bazaga ~450 ta so‘rov yuborardi (indeks 255, seriyalar 195): har oy, har odat, har sozlama uchun alohida. Neon’gacha har biri tarmoq orqali borib-keladi — 10+ soniya qotish.
- **SELECT keshi jadval bo‘yicha** (`FamDB.fetch`): bir xil so‘rov o‘sha jadvalga yozuv bo‘lmaguncha (2 daqiqagacha) bazaga qayta bormaydi. Yozuv faqat o‘z jadvalining keshini eskirtiradi.
- **Jurnallar bitta so‘rovda:** `_slog/_hlog/_plog/_pok` — ruhiyat, odat va namoz jurnali foydalanuvchi bo‘yicha bir marta olinadi, sana oralig‘i Python’da filtrlanadi. `kv_get` butun kv jadvalini bir so‘rovda oladi. Xarajatlar ham shunday.
- Natija: indeks 255 → 31, seriyalar 195 → 60, Bugun 4, Ruhiyat 10 so‘rov; takroriy ochilishda — 0.
- **Ulanish:** pool 5 ta, bo‘sh ulanish 2 daqiqa saqlanadi; «iliq tutish» faqat ilova oxirgi 10 daqiqada ishlatilgan bo‘lsa (Neon bepul limitini yemaslik uchun).

## 22-versiya — Ochilish animatsiyasi «Uy chiziladi»

- Ilova ochilganda uyning chizig‘i bir harakatda chiziladi, derazalarda iliq chiroq yonadi, so‘ng «Oilaviy reja» yozuvi chiqadi.
- Animatsiya HTML bilan birga darhol chiziladi (JS va ma’lumot kutilmaydi) va birinchi sahifa tayyor bo‘lgach yopiladi — qo‘shimcha kuttirmaydi.
- Kunning birinchi ochilishida to‘liq (≈1,6 s), keyingilarida tayyor uy 0,25 s. «Harakatni kamaytirish» yoqilgan telefonda animatsiyasiz. Tarmoq osilsa ham 9 soniyadan keyin o‘zi yopiladi.
- Faqat `webapp/oila.html` o‘zgardi.

## 23-versiya — Kitob bo‘limi tezlashdi

- **Sabab:** kutubxona sahifasi har ochilishda har bir kitobni (Ustoz tavsiyasi, oila kutubxonasi, o‘qilganlar) har biri bilan imlo-chidamli solishtirardi — ~120 ming juftlik, serverda 1,8 s protsessor vaqti; shu vaqt ichida server boshqa so‘rovlarga ham javob bermasdi.
- `book_sim` natijasi xotirada (`lru_cache`), kalitlar bir marta hisoblanadi; uzunligi juda farq qiladigan nomlar og‘ir hisobsiz o‘tkaziladi (natija o‘zgarmaydi — chegara 0,86). Birinchi ochilish 1,8 s → 0,3 s, keyingilari ~0.
- Ilovada katta ro‘yxatlar avval 60 tadan ko‘rsatiladi, «Yana N ta kitobni ko‘rsatish» tugmasi bilan hammasi; ro‘yxat elementlariga `content-visibility:auto`.


## 24-versiya — Kutubxona ro‘yxatlari 10 tadan, raqamli sahifalash

- «Oila kutubxonasi» va «Ustoz tavsiyasi» (shu jumladan «Kutubxonamizda bor» filtri) ro‘yxatlari 10 tadan ko‘rsatiladi. Ostida Google’dagidek sahifalash: ‹ 1 2 3 4 5 … 33 › — joriy sahifa ajratilgan, yonida 5 ta ketma-ket raqam, birinchi va oxirgi sahifa doim bor. Ostida «41–50 / 323 ta kitob».
- Sahifa almashganda ro‘yxat boshiga qaytadi; tartib yoki filtr o‘zgarsa — 1-sahifaga. Raqamlash sahifalar bo‘ylab davom etadi (41, 42 …).
- Oldingi «Yana N ta kitobni ko‘rsatish» tugmasi olib tashlandi. Faqat `webapp/oila.html` o‘zgardi.

## 25-versiya — ⚡ Tez xarajat (doimiy xarajatlar bir bosishda)

- Xarajatlar bo‘limi tepasida «⚡ Tez xarajat» kartasi: o‘zingiz yaratgan tugmalar (masalan «🚕 Transport 2 500», «🥖 Non 4 000»). Bosilsa — bugungi kunga xarajat yoziladi (soha, tur, to‘lov usuli tugmadan olinadi). Ikki marta borib-kelsangiz — ikki marta bosasiz.
- Har bosishdan keyin 5 soniya «✓ Transport — 2 500 so‘m yozildi · Bekor qilish» chiqadi. Byudjet chegarasiga yaqinlashsa ogohlantirish ham shu yerda.
- Ko‘p ishlatilgan tugmalar avtomatik oldinga chiqadi. «Sozlash»da: tahrir, o‘chirish (yozilgan xarajatlar qoladi), necha marta ishlatilgani. Ko‘pi bilan 24 ta.
- Yangi xarajat formasida «⚡ Tez xarajat tugmasi ham bo‘lsin» belgisi — oddiy xarajatni yozib, shu zahoti tugmaga aylantirish.
- Har kimning tugmalari o‘ziniki; 🔒 shaxsiy tugma bilan yozilgan xarajat ham shaxsiy. Internet bo‘lmasa navbatga tushadi, aloqa tiklanganda o‘sha kun sanasi bilan yoziladi.
- API: `GET /fapi/exptpl`; `POST /fapi/exptpl` {title, amount, category, method, area, private} | {id, …} | {id, delete} | {id, use}. Tekshirish: `test_family_v25.py`.

## 26-versiya — Pastki menyuni sozlash; 👋 sherikka turtki (tayyor, tasdiqni kutmoqda)

- **Sozlamalar → 🧭 Pastki menyuni sozlash**: bo‘limlarni ↑ ↓ bilan tartiblash, keraksizini yashirish (Bugun doim qoladi), nomini (14 belgigacha) va belgisini o‘zgartirish, «Standart holat». Tepada jonli ko‘rinish. Har kimning menyusi o‘ziniki, serverda saqlanadi (`kv nav:<uid>`), boshqa telefonda ham bir xil.
- **👋 Turtki** (`NUDGE_ON = False` — xabar matni tasdiqlangach yoqiladi): Bugun sahifasida sherikning (yoki «ikkalamiz»ning) bugungi bajarilmagan vazifasi yonida 👋, Xaridlar ro‘yxati ostida «👋 …ga ro‘yxatni eslatish». Bitta narsaga 2 soatda bir marta, kuniga ko‘pi bilan 5 marta; o‘z vazifangizga, bajarilganga va ko‘rinmaydigan shaxsiy vazifaga yo‘q.
- API: `POST /fapi/settings {nav}`; `POST /fapi/nudge {kind:"task", id} | {kind:"shop"}`. Tekshirish: `test_family_v26.py`.

## 27-versiya — To‘liq ekran va telefon ekraniga belgi (Telegram Mini Apps 2.0)

- **⛶ To‘liq ekran:** telefonda (iOS/Android) ilova ochilganda Telegram paneli yashirinadi, ilova butun ekranni egallaydi. Kontent telefon soati va Telegram tugmalari ostidan boshlanadi (`--tg-safe-area-inset-*`). Sozlamalarda o‘chirib qo‘yish mumkin (tanlov telefonda saqlanadi). Kompyuterda o‘zgarmaydi.
- **📲 Telefon ekraniga belgi:** Sozlamalarda «Qo‘shish» — ilova bosh ekranda alohida ikonka bo‘ladi (`addToHomeScreen`). Qo‘shilgan bo‘lsa «✓ Bor»; imkoni yo‘q telefonda qator ko‘rinmaydi.
- Pastga surganda ilova tasodifan yopilib qolmaydi (`disableVerticalSwipes`); Telegram sarlavhasi ilova foni rangida.
- Telegram 8.0 dan eski ilovada hammasi avvalgidek ishlaydi. Bepul, ruxsat yoki BotFather sozlamasi kerak emas. Faqat `webapp/oila.html` o‘zgardi.

## Maktab boti: 💡 Kun hikmati va to‘liq ekran

- **Kun hikmati** — «Kun hikmati» taqvimi 2026–2027 (Yuksalish maktablari, 171 o‘quv kuni, 2-sentabr — 25-may) `bot.py` ichidagi `HIKMAT_CAL` da sanasi bilan. Har kuni o‘sha kunning hikmati chiqadi; dars bo‘lmagan kunda (shanba-yakshanba, ta’til, bayram) — oxirgi dars kuniniki.
- **Hammaga ko‘rinadi:** ota-onada «Bugun» (natija doirasi ostida), koordinatorda «Sinf», bosh koordinator va kuzatuvchida «Maktab» sahifasida. ‹ › bilan oldingi kunlar hikmati.
- **Faqat bosh koordinator** (`DIRECTOR_IDS`) o‘zgartiradi: «✏️ Tahrirlash» — istalgan sana, matn, muallif, mavzu; «↺ Asl holiga» — taqvimdagi matnga qaytarish. Bosh koordinator kelgusi kunlarni ham ko‘radi (oldindan tayyorlash uchun). Tahrirlar `settings` jadvalida (`key='hikmat'`). Kuzatuvchi faqat ko‘radi.
- **To‘liq ekran (Telegram 8.0+):** telefonda ilova butun ekranni egallaydi, to‘q sariq sarlavha telefon soati ostigacha cho‘ziladi. Sahifa ostida «⤡ Oddiy ekran / ⛶ To‘liq ekran» va «📲 Telefon ekraniga qo‘shish» tugmalari. Pastga surganda ilova yopilib ketmaydi. Bepul, BotFather sozlamasi kerak emas.
- API: `GET /api/hikmat?d=YYYY-MM-DD`; `POST /api/hikmat {day, text, author, topic} | {day, reset:true} | {day, delete:true}` (faqat bosh koordinator). Tekshirish: `test_hikmat_school.py`.
- O‘zgargan fayllar: `bot.py`, `webapp/index.html`.

## Maktab boti: kitob kiritishda jonli tekshiruv (2-botdagidek)

- **O‘xshashlik algoritmi** (`_bk_sim`, 2-botdan): imlo xatosi, kirill/lotin, qo‘shtirnoq va tutuq belgisiga chidamli; jild/qism raqami farq qilsa — boshqa kitob; mualliflar aniq boshqa bo‘lsa — boshqa kitob. Chegara 0,86, natija xotirada.
- **Yozish paytida:** nom ostida tavsiyalar (avvalgidek) + jonli ogohlantirish: «⚠️ Shunga o‘xshash kitob bor: «…» · avval o‘qigan / hozir o‘qilmoqda», «⭐ Ustoz tavsiyasida bor». Tavsiyani bossangiz muallif ham to‘ladi.
- **Ota-ona kitob qo‘shganda** o‘xshashi topilsa — «Baribir qo‘shilsinmi?» (qayta o‘qish mumkin). Faqat o‘z farzandining javoni tekshiriladi.
- **Tavsiya etilgan kitoblar:** bosh koordinator uchun «➕ Bitta kitob qo‘shish» formasi (tavsiya + o‘xshashlik tekshiruvi); tahrirlashda ham o‘xshashi ko‘rsatiladi (o‘zidan tashqari); «Ro‘yxat bilan kiritish»dan keyin o‘xshash qatorlar ro‘yxati chiqadi.
- Tuzatildi: ota-ona formasida tavsiya qilingan kitob nomi oq rangda ko‘rinmay qolardi.
- Kun hikmatidagi «✏️ Tahrirlash» faqat bosh koordinator **«Bosh koordinator» rolida** turganda ko‘rinadi (ota-ona yoki koordinator rolida — yo‘q); server ham faqat `DIRECTOR_IDS` ga ruxsat beradi.
- API: `GET /api/books/check?title&author&child_id|list&exclude`; `POST /api/books {…, force}`; `POST /api/recbooks/save {list, title, author, age_from, age_to, force}` (yangi kitob). Tekshirish: `test_bookcheck_school.py`.

## Maktab boti: yutuqlar, prognoz, turtki, tarix, oflayn rejim, sahifalash

- **📚 Tavsiya etilgan kitoblar — 10 tadan sahifa** (‹ 1 2 3 4 5 … N ›, «21–30 / 87 ta kitob»), tartib: Ro‘yxat tartibi / A–Ya / Muallif / Ko‘p o‘qilgan / Yosh (tanlov telefonda eslab qolinadi). Xuddi shu sahifalash: o‘quvchilar reytingi (O‘rin / A–Ya / Sinf / O‘sish / Kitob beti) va farzandning o‘qigan kitoblari.
- **🏅 Yutuqlar** (o‘quvchi kartasida): seriya (3–100 kun ketma-ket), hammasi bajarilgan kunlar, erta uyg‘onish, o‘qilgan kitoblar, betlar, faollik — 29 nishon; hozirgi va eng uzun seriya, keyingi 3 nishonga progress, «Barcha nishonlar» oynasi. Shu o‘quv yili bo‘yicha.
- **📈 Prognoz** (o‘quvchi kartasida): chorak oxiridagi taxminiy foiz (2026–27 choraklari), 90% / 80% ga yetish uchun qolgan kunlarda kerakli o‘rtacha, kunlik o‘qish sur’ati va o‘quv yili oxirigacha taxminiy betlar.
- **👋 Shaxsiy turtki** (`NUDGE_ON = False` — xabar matni tasdiqlangach yoqiladi): Sinf ro‘yxatida yubormagan bola yonida tugma → ota-onasiga shaxsiy eslatma. Bolaga kuniga 1 marta, koordinatorga kuniga 40 ta; muddat o‘tgach, yuborgan bolaga, ota-onasi bog‘lanmaganga — yo‘q. Koordinator o‘z sinfiga, bosh koordinator hammaga; kuzatuvchi — yo‘q.
- **🕓 O‘zgarishlar tarixi va tiklash** (koordinator: Vositalar; bosh koordinator: Maktab → Boshqaruv): o‘quvchini o‘chirish (barcha natija, baho, kitob, davomat, ota-ona bog‘lanishi bilan), kunlik natijani tuzatish, haftalik baho, tavsiya kitobini o‘chirish/tahrirlash/ro‘yxatni tozalash, kun hikmati. 30 kun ichida «↺ Tiklash», tarix 120 kun. Koordinator o‘z sinfini, bosh koordinator va kuzatuvchi hammasini ko‘radi; kuzatuvchi tiklay olmaydi; tavsiya kitoblar va hikmatni faqat bosh koordinator tiklaydi. Jadval: `audit`.
- **📴 Oflayn rejim**: internet yo‘qda ota-onaning belgilari va «Guruhga yuborish» telefonda navbatga tushadi («📴 … navbatda»), aloqa tiklanganda o‘zi yuboriladi; ilova va oxirgi ma’lumot internetsiz ham ochiladi (`/app-sw.js` service worker + mahalliy kesh).
- API: `GET /api/audit`, `POST /api/audit/restore {id}`, `POST /api/nudge {child_id}`; `/api/child/profile` javobida `achievements`, `forecast`; `/api/class` ro‘yxatida `nudged`. Tekshirish: `test_ach_school.py`, `test_nudge_school.py`, `test_audit_school.py`.

## Maktab boti: 📚 «Kitob» bo‘limi (Kitobxonlik), jamoa tavsiyasi, insho baholari

- **Yangi «Kitob» bo‘limi** pastki menyuda — ota-ona, koordinator va bosh koordinator uchun. Kitobga oid hamma narsa shu yerda: Tavsiya etilgan kitoblar, «✍️ Kitob tavsiya qilish», kitobxonlik statistikasi, xodimlarda «Eng ko‘p kitob tugatganlar». Ota-onada pastroqda farzandning javoni. Xodimlarning javoni yo‘q: ular faqat ko‘radi va tavsiya qiladi.
- **Farzand javoni (2-botdagidek):**
  - Uch holat: 📖 O‘qiyapti · 📝 O‘qimoqchi · 📗 O‘qigan, har biri 10 tadan sahifalanadi.
  - Kitob qo‘shishda nom ostida tavsiyalar chiqadi va o‘xshash kitob borligi tekshiriladi. Betlar soni va «Qachon tugatish» sanasi ham kiritiladi.
  - Kartada progress chizig‘i, «3-noyabrgacha — kuniga N bet · N kun qoldi», «shu sur’atda X-sanada tugaydi (muddatdan kech)» ko‘rinadi.
  - Tugmalar: «Qaysi betga yetdi?», «✓ Tugatdi», «▶ O‘qishni boshlash».
  - ✏️ bilan nom, muallif, betlar, joriy bet, muddat, holat, ⭐ baho (1–5) va izoh tahrirlanadi.
  - Bir vaqtda ko‘pi bilan 5 ta kitob o‘qiladi. Oxirgi betga yetsa, kitob o‘zi «o‘qigan»ga o‘tadi.
- **Kitobxon ismini bossangiz** («Eng ko‘p kitob tugatganlar», «Eng faol kitobxonlar», sinf kitobxonlari) — maktabdagi hamma uning javonini ko‘radi: hozir o‘qiyotgani (progress bilan), o‘qimoqchi va o‘qigan kitoblari. Shaxsiy izohlar ko‘rinmaydi.
- **🤝 Jamoa tavsiyasi** — maktabdagi istalgan inson (ota-ona yoki xodim) kitob tavsiya qila oladi:
  - Kitob nomi, muallif va yosh chegarasi (dan–gacha) majburiy.
  - Takror yoki o‘xshash kitob qo‘shilmaydi. Har bir kishi ko‘pi bilan 30 ta tavsiya qiladi.
  - Kitob ostida «🤝 Tavsiya qildi: …» yoziladi. O‘z tavsiyasini muallifning o‘zi, istalganini bosh koordinator o‘chiradi; o‘chirilgani tarixga yoziladi.
  - Tavsiyalar sahifasida «＋ O‘qimoqchi» tugmasi bor.
- **Insholar ota-onaga:** «Natija» sahifasidagi «📝 Insho mavzulari» kartasi (va «Bugun»dagi tugma) ochadi:
  - insho mavzulari ro‘yxati;
  - «📝 Insho baholari» kartasi (haftalar bo‘yicha va o‘rtacha);
  - har mavzu kartasida o‘sha haftaning bahosi.
- **Ma’lumotlar bazasi:** `books` jadvaliga `status, pages, current, due, rating, note` ustunlari qo‘shiladi. Migratsiya o‘zi bajariladi; eski kitoblar avvalgidek ko‘rinadi.
- **API:**
  - `GET /api/books` (reading/want/finished, pace);
  - `POST /api/books {…, status, pages, current, due}`;
  - `POST /api/books/{id}/edit`;
  - `GET /api/reader?child_id`;
  - `POST /api/recbooks/recommend {title, author, age_from, age_to, note, force}`;
  - `/api/essays?child_id` javobida `grades`, `grade_avg`.
- **Tekshirish:** `test_shelf_school.py`.

## Maktab boti: 👤 «Profil» bo‘limi, tavsiyada ism-familiya va «Eng ko‘p tavsiya qilinganlar»

- **👤 Profil** (pastki menyuda, ota-ona va koordinator uchun):
  - **Ota-onada:** ism va farzandlar soni, «📊 Shaxsiy statistikam» va «🎓 O‘quvchi kartasi» (farzand tanlanadi).
    - Shaxsiy statistikada: shu oy yuborilgan kunlar, o‘rtacha yuborish vaqti, o‘quv yilida yuborilgan kunlar, o‘qilgan betlar, tugatilgan va o‘qilayotgan kitoblar, tavsiyalar, so‘rovnomalar va o‘qilgan e’lonlar.
    - O‘quvchi kartasi ilgari «Natija» va «Farzandlar»dan ochilardi; endi ikkalasidagi tugma ham Profilga olib boradi.
  - **Koordinatorda:** «🏫 Guruhlarim» va «📊 Shaxsiy statistikam» (o‘quv yili).
    - Guruhlarim: har sinf — o‘quvchilar soni, ota-onasi bog‘langanlar, bugun nechtasi yubordi, shu oy o‘rtacha natija, qachondan koordinator. Bossangiz, «Sinf» ochiladi.
    - Shaxsiy statistika: davomat belgilangan kunlar, berilgan insho mavzulari, tasdiqlangan ota-onalar, guruhlardagi e’lon va so‘rovnomalar, uy vazifasi yozilgan kunlar, baho qo‘yilgan haftalar, tuzatishlar soni va tavsiyalar.
  - Koordinator menyusida 8 ta bo‘lim bo‘lgani uchun «Ota-onalar» yorlig‘i «Ota-ona» deb qisqartirildi.
- **Ustoz va Maktab ro‘yxatlari:** ularga faqat bosh koordinator kitob qo‘shadi (server ham shuni tekshiradi). «✍️ Kitob tavsiya qilish» tugmasi endi faqat «🤝 Jamoa» varag‘ida chiqadi.
- **Ism-familiya majburiy:** kitob tavsiya qilganda «Ismingiz va familiyangiz» kamida ikki so‘z bo‘lishi kerak. Ism telefonda eslab qolinadi va kitob ostida «🤝 Tavsiya qildi: …» bo‘lib chiqadi.
- **🏆 Eng ko‘p tavsiya qilinganlar** — «Kitob → Kitob tavsiya qilish» (Jamoa varag‘i) tepasida, 10 tagacha kitob.
  - Bitta kitobni bir necha kishi tavsiya qila oladi: «🤝 Men ham» tugmasi orqali yoki shu kitobni qayta yozish orqali. Yangi nusxa ochilmaydi, faqat tavsiya qilganlar soni oshadi.
  - Kitob nomi o‘xshash bo‘lsa, ikki tanlov chiqadi: «Men ham shuni» yoki «bu boshqa kitob».
  - Har bir kitob ostida kimlar tavsiya qilgani va ularning izohlari («💬 … — ism») ko‘rinadi.
  - ✕ tugmasi o‘z tavsiyangizni qaytarib oladi. Hech kim qolmasa, jamoa kitobi o‘chadi.
- **Ma’lumotlar bazasi:** yangi jadval `rec_votes(rec_id, user_id, name, note, created_at)`. Avvalgi jamoa tavsiyalari o‘zi ko‘chiriladi. Bosh koordinator kitobni o‘chirsa, tavsiyalar ham saqlanadi va «↺ Tiklash» bilan qaytadi.
- **API:**
  - `GET /api/my/stats?as=parent|coord`;
  - `POST /api/recbooks/recommend {name, title, author, age_from, age_to, note, force} | {name, vote_id, note}`;
  - `/api/recbooks` javobida `votes`, `voters`, `voted`, `vote_notes`, `top`, `my_name`.
- **Tekshirish:** `test_profil_school.py`.

## Maktab boti: Natija soddalashtirildi, Insholar «Jadval»da, tavsiyada faqat «necha yoshdan»

- **Natija (ota-ona):** «📚 Kitobxonlik», «Kitoblar javoni va tavsiyalar» va «Insholar» tugmalari olib tashlandi, chunki ular «Kitob» bo‘limida bor. «🪪 O‘quvchi kartasi» tugmasi qoldi va «Profil»ga olib boradi.
- **Insholar** endi «Jadval» bo‘limida, dars jadvali ostida. Ichida mavzular va farzandning baholari bor; «‹ Jadval» bilan orqaga qaytiladi.
- **Yosh — faqat «necha yoshdan»:** tavsiya formalarida «gacha» maydoni yo‘q («10 yoshdan katta o‘quvchilar uchun»). Ro‘yxatda «10+ yosh» deb ko‘rinadi. Saralash tugmalari: 8 yoshgacha, 9–11 yoshdan, 12–14 yoshdan, 15 yoshdan. «Mos» — kitob yoshi bola yoshidan katta bo‘lmasa. Bazadagi eski «gacha» qiymatlari endi hisobga olinmaydi.
- **Jamoa tavsiyasi:** kitob Ustoz yoki Maktab ro‘yxatida bo‘lsa ham, jamoa ro‘yxatiga alohida kiritiladi. Faqat jamoa ro‘yxatining o‘zida bor bo‘lsa, siz tavsiyachilar qatoriga qo‘shilasiz. O‘xshash nom ham faqat jamoa ro‘yxatida tekshiriladi.

## Maktab boti: «Farzandlar» Profilga ko‘chdi, «Kitob o‘qish» diagrammasi Kitob bo‘limida

- **Ota-ona menyusi:** Bugun · Natija · Kitob · Jadval · Profil. Alohida «Farzandlar» bo‘limi yo‘q.
- **Profil (ota-ona):**
  - «👨‍👩‍👧 Farzandlarim» bo‘limida har farzandning shu oydagi natijasi va seriyasi ko‘rinadi.
  - Shu bo‘limdagi «Qo‘shish / ajratish» tugmasi oldingi Farzandlar ekranini ochadi (bog‘lash, ajratish, so‘rovlar). U yerdan «‹ Profil» bilan qaytiladi.
  - «💬 Taklif va shikoyat» ham shu bo‘limda.
  - Profil «🎓 O‘quvchi kartasi» bilan tugaydi.
  - Farzand hali bog‘lanmagan bo‘lsa, Profil darhol bog‘lash ekranini ochadi.
- **Natija:** «O‘quvchi kartasi» tugmasi va «Kitob o‘qish» diagrammasi olib tashlandi.
- **Kitob bo‘limi (ota-ona):** javon ostida «📈 Kitob o‘qish» diagrammasi — oy bo‘yicha har kuni o‘qilgan betlar, ‹ › bilan oylar almashtiriladi.
- Faqat `webapp/index.html` o‘zgardi.

## Maktab boti: «Kitob o‘qish» vazifasi — kitob va bet soni majburiy, har kitobdan alohida

- **Bet soni majburiy:** «Kitob o‘qish» belgilangan bo‘lsa, bet soni yozilmaguncha natija guruhga yuborilmaydi («Necha bet o‘qiganini yozing»).
- **Kitob kiritilmagan bo‘lsa:** vazifa ostida «📖 Qaysi kitobni o‘qiyapti? *» chiqadi.
  - Kitob nomi va muallif majburiy, kitob necha betligi ixtiyoriy, bugun o‘qilgan bet majburiy.
  - Yuborishda kitob o‘zi javonga («O‘qiyapti») qo‘shiladi. Keyingi kunlari faqat bet soni yoziladi.
- **Bir nechta kitob o‘qiyotgan bo‘lsa:** har kitob uchun alohida «− N +» maydoni, ostida «Jami: N bet». Har bir kitobning javondagi joriy beti chiqib turadi (masalan 58/96).
- **Javon o‘zi yangilanadi:** yozilgan betlar kitobning joriy betiga qo‘shiladi.
  - Oxirgi betga yetsa, kitob «O‘qigan»ga o‘tadi va «🎉 «…» kitobi o‘qib tugatildi!» xabari chiqadi.
  - Kun ichida qayta o‘zgartirilsa, faqat farq hisoblanadi. Vazifa belgisi olib tashlansa, betlar qaytariladi.
- **Koordinatorning kunni tuzatish ekrani:** avvalgidek bitta «O‘qilgan bet» maydoni.
- **Ma’lumotlar bazasi:** yangi jadval `book_log(child_id, day, book_id, pages)` — qaysi kuni qaysi kitobdan necha bet o‘qilgani.
- **API:**
  - `GET /api/report` javobida `reading` (o‘qilayotgan kitoblar) va `book_pages`;
  - `POST /api/report {…, book_pages: {kitob_id: bet}}` javobida `finished_books`.
  - Xatolar: `need_book`, `need_pages`.
- **Tekshirish:** `test_booklog_school.py`.

## Maktab boti: Profilda ismni tahrirlash, ism — Telegram lichkasiga havola

- **✏️ Ism** (Profil sarlavhasida, barcha lavozimlar uchun):
  - Ota-ona, koordinator, bosh koordinator va kuzatuvchi o‘z ismini yozadi (masalan «Akobir aka (Shohinurning otasi)»). Ilovada hamma shu ismni ko‘radi.
  - «Telegram ismiga qaytarish» tugmasi ham bor. Telegramdagi asl ism Profilda kichik qilib ko‘rsatiladi.
  - Havola, «@», «<>» kabi belgilar qabul qilinmaydi.
- **Bosh koordinator va kuzatuvchiga ham «Profil» bo‘limi** qo‘shildi (menyuda 8 ta bo‘lim): ism va shaxsiy statistika.
- **Ism ustiga bosilsa, o‘sha odamning Telegram lichkasi ochiladi** (`tg://user?id=…`, ism o‘zgartirilgan bo‘lsa ham). Havola shu joylarda bor:
  - koordinator ismlari: Hisobot, sinflar ro‘yxatlari, Lavozim (reyting va tayinlash), signallar, davomat;
  - ota-onalar: o‘quvchi kartasi, «ketma-ket yubormaganlar», bog‘lanish so‘rovlari;
  - kitob tavsiya qilganlar.
- **Ism hamma joyda yangilanadi:** guruhga boradigan natija xabari, koordinatorlar jadvali, tarix, e’lon va so‘rovnoma muallifi, murojaatlar. Bu yangi yozuvlarga tegishli; eski yozuvlar o‘zgarmaydi.
- **Ma’lumotlar bazasi:** yangi jadval `user_profile(user_id, name, updated_at)`.
- **API:** `POST /api/my/name {name}` (bo‘sh — Telegram ismiga qaytish); `GET /api/my/stats?as=dir`. Javoblarda `coordinator_id`, `voter_ids`.
- **Tekshirish:** `test_names_school.py`.

## Maktab boti: tezkor bo‘limlar, «Bekor qilish», xulosa va iqtiboslar, tavsiyaga fikrlar, «Kitob o‘qish» — kamida 10 bet

- **⚡ Bo‘limlar bir zumda ochiladi** (2-botdagidek). Oxirgi javob xotirada saqlanadi va bo‘limga qaytganda darhol ko‘rinadi, orqada yangilanadi. Yangi ma’lumot kelsa, sahifa o‘zi yangilanadi (yozayotgan bo‘lsangiz yoki oyna ochiq bo‘lsa — yo‘q). Har qanday saqlashdan keyin xotira tozalanadi. «Bugun» belgilari, ro‘yxat va bog‘lanish doim serverdan o‘qiladi.
- **↩️ «Bekor qilish»:** kitobni javondan o‘chirish, tavsiyani qaytarib olish, farzandni ajratish, iqtibos va fikrni o‘chirish 5 soniyadan keyin bajariladi. Shu orada pastdagi «Bekor qilish» tugmasi bilan qaytariladi. Tasdiqlash oynalari olib tashlandi.
- **📝 Kitob xulosasi va iqtiboslar:** javondagi kitob ostida «📝 Xulosa va iqtibos» tugmasi bor.
  - Qisqa xulosa (1500 belgigacha) va so‘zma-so‘z iqtiboslar (bet raqami bilan, kitobga 30 tagacha) yoziladi.
  - Ular kitob kartasida ham, kitobxon javonida ham (ismni bosganda) hammaga ko‘rinadi. Shaxsiy «taassurot» izohi esa avvalgidek faqat ota-onaga ko‘rinadi.
- **💬 Tavsiya kitoblariga fikrlar:** Ustoz, Maktab va Jamoa ro‘yxatlaridagi har kitob ostida «💬 Fikrlar (N)» tugmasi bor.
  - Maktabdagi har kim o‘qiydi va yozadi (600 belgigacha). Fikr muallifining ismi Profildagi ism bo‘ladi va Telegram lichkasiga havola.
  - O‘z fikrini muallif, istalganini bosh koordinator o‘chiradi. Bir kishi kuniga ko‘pi bilan 30 ta fikr yoza oladi.
- **📖 «Kitob o‘qish» vazifasi:**
  - Vazifa ustiga bosish uni belgilamaydi, kursor bet maydoniga o‘tadi. Vazifa faqat **kamida 10 bet** yozilganda bajarilgan hisoblanadi; bu tekshiruv serverda ham bor (koordinator tuzatishida ham).
  - 10 betdan kam yozilsa, natija yuborilaveradi, lekin vazifa bajarilmagan hisoblanadi.
  - Bet yozilsa, **kitob necha betligi majburiy**: yangi kitob formasida ham, javondagi betsiz kitob uchun ham («… necha bet? *»).
- **Ma’lumotlar bazasi:** yangi jadvallar `rec_comments`, `book_summary`, `book_quotes`.
- **API:**
  - `GET/POST /api/recbooks/{id}/comments {text} | {delete}`;
  - `POST /api/books/{id}/notes {summary} | {quote:{text,page}} | {delete_quote}`;
  - `POST /api/report {…, book_totals}`, xato `need_total`.
  - `/api/books` va `/api/reader` javobida `summary`, `quotes`; `/api/recbooks` javobida `comments`.
- **Tekshirish:** `test_booklog_school.py`.

## Maktab boti: «Kitob o‘qish» — yetib kelgan bet, 1 soatdan keyin qulf

- **Endi «nechta bet o‘qidi» emas, «bugun qaysi betga yetdi» yoziladi** (har kitob uchun alohida).
  - O‘qilgan bet ilovaning o‘zida hisoblanadi: yetgan bet − oldingi bet (masalan oldin 56-bet, bugun 66 → +10 bet).
  - Kiritilayotgan bet oldingi betdan katta bo‘lishi shart: kecha 56-betga yetgan bo‘lsa, bugun kamida 57-bet. Shu sababli 36–66 betni qayta sanab bo‘lmaydi.
  - Kitob betlar sonidan oshib bo‘lmaydi.
  - Har kitob ostida «+N bet o‘qildi» yoki xato sababi chiqadi. Bu tekshiruv serverda ham bor.
- **🔒 1 soatdan keyin qulf:** yetib kelgan bet birinchi marta kiritilgandan 1 soat o‘tgach, ota-ona uni o‘zgartira yoki o‘chira olmaydi. Maydon qulflanadi: «🔒 66-betga yetgan (+10 bet). 1 soatdan keyin faqat koordinator o‘zgartiradi».
- **Koordinator** «Sinf → kunni tuzatish» ekranida har kitobning yetgan betini istalgan vaqtda o‘zgartira oladi (45 kun ichida). Kitob javonidagi joriy bet ham shunga qarab o‘zgaradi.
- **Kitob javonida** (Kitob bo‘limi) ota-ona joriy betni kamaytira olmaydi («Qaysi betga yetdi?» va ✏️). Faqat oshirish mumkin. Xato bo‘lsa — koordinatorga.
- **Ma’lumotlar bazasi:** `book_log` jadvaliga `at` ustuni (birinchi kiritilgan vaqt) qo‘shildi. Migratsiya o‘zi bajariladi.
- **API:**
  - `POST /api/report {…, book_reached: {kitob_id: bet}}` va `POST /api/admin/report {…, book_reached}`;
  - `GET /api/report`, `GET /api/admin/report` javobida `reading[]`: `base` (oldingi bet), `reached`, `read`, `locked`.
  - Xatolar: qulf — 403 `locked`; kichik bet — 400 `min`.
- **Tekshirish:** `test_booklog_school.py`.

## Maktab boti: Jadval va Ota-onalar Vositalarga ko‘chdi, jadvalda «hozir» jonlanadi

- **Koordinator menyusi:** Sinf · Davomat · Vositalar · Kitob · Maktab · Profil (8 tadan 6 taga tushdi).
  - «Ota-onalar» bo‘limi to‘liq «Vositalar» ichiga ko‘chdi: e’lonlar, so‘rovnomalar, taklif-shikoyatlar va ma’muriyatga yozish. Orqaga tugmalari — «‹ Vositalar» va «‹ Ota-onalar».
  - «Dars jadvali» ham «Vositalar» ichida. Ochilganda pastki menyuda «Vositalar» yonib turadi.
- **Bosh koordinator menyusi:** Maktab · Hisobot · Lavozim · Sinf · Davomat · Kitob · Profil. «Jadval» bo‘limi «Sinf» sahifasiga alohida «🗓 Dars jadvali — 5-A sinf» tugmasi bo‘lib ko‘chdi (tanlangan sinfniki), orqaga «‹ Sinf».
- **Ota-ona menyusi o‘zgarmadi** (Jadval o‘z joyida).
- **⏱ Jadvalda «hozir» (bugungi kun ochilganda, hamma uchun):**
  - **Dars paytida:** hozirgi dars qatori to‘lqinlanib yonadi, raqami «nafas oladi», pastida dars qancha o‘tganini ko‘rsatuvchi chiziq bor. Tepada «🟠 Hozir 2-dars: Matematika — tugashiga 30 daqiqa qoldi · keyin: Ingliz tili» yozuvi turadi.
  - **Tushlik paytida** — «🍽 Hozir tushlik».
  - **Tanaffusda** keyingi dars ko‘k rangda belgilanadi: «☕ Tanaffus — Ingliz tili 3 daqiqadan keyin».
  - **Darsdan oldin** — «☀️ Darslar hali boshlanmadi», **darslar tugagach** — «✅ Bugungi darslar tugadi».
  - O‘tgan darslar xiraroq ko‘rinadi. Holat har 20 soniyada yangilanadi, vaqt qo‘ng‘iroq jadvalidan olinadi. Telefonda «harakatni kamaytirish» yoqilgan bo‘lsa, animatsiya o‘chadi.
- Faqat `webapp/index.html` o‘zgardi.

## Maktab boti: Kitob javonidagi «Qaysi betga yetdi?» ham qulflandi

- **Tuzatildi:** «Kitob» bo‘limidagi «Qaysi betga yetdi?» va ✏️ orqali joriy betni istalgancha o‘zgartirish mumkin edi. Namuna rejimi (brauzer) esa umuman tekshirmas edi.
- **Endi «Qaysi betga yetdi?»** «Bugun» sahifasidagi qoidalar bilan ishlaydi va bugungi yozuvga tushadi (`POST /api/books/{id}/reached {page}`):
  - bet oldingi betdan katta bo‘lishi shart («Oldin 58-betga yetgan… 59-betdan katta bo‘lishi kerak»);
  - kiritilgach 1 soat ichida tuzatish mumkin;
  - 1 soatdan keyin yoki soat 20:00 dan keyin oynada «🔒 … faqat sinf koordinatori o‘zgartira oladi» chiqadi;
  - bugungi «Kitob o‘qish» vazifasi va guruhdagi xabar ham yangilanadi.
- **Kitob kartasida** «✓ Bugun 70-betga yetdi (+12 bet)» yoki «🔒 … — o‘zgartirish faqat koordinatorda» yozuvi chiqadi.
- **✏️ Tahrirlashda** «Joriy bet» maydoni faqat ko‘rish uchun. Istisnolar: «O‘qimoqchi» kitobni boshlashda («Qaysi betdan boshlaydi») va tugagan kitobni qayta o‘qishda. Server ham boshqa yo‘l bilan joriy betni o‘zgartirishga yo‘l qo‘ymaydi.
- **Namuna rejimi** ham shu qoidalarni ko‘rsatadi.

## Maktab boti: halollik — xulosa majburiy, koordinator tasdig‘i, haftalik tekshiruv, shubhali holatlar, o‘zgartirish izi

- **📝 Xulosasiz «O‘qigan» bo‘lmaydi (2):**
  - Kitob oxirgi betga yetsa, «✓ Tugatdi» bosilsa yoki ✏️ da «O‘qigan» tanlansa, avval qisqa xulosa so‘raladi: kamida 3 gap, har gapda 3 so‘zdan ko‘p, gaplar soni yozish paytida sanab turiladi.
  - Xulosa yozilmaguncha kitob «O‘qiyapti»da qoladi va kartasida «📝 Kitob oxiriga yetdi! … xulosa yozing» chiqadi. Tugatilgan kitoblar soni, reyting va yutuqlar faqat shundan keyin oshadi.
  - «O‘qigan» qilib yangi kitob qo‘shishda ham xulosa majburiy.
  - Oldin tugatilgan kitoblarga tegilmaydi.
- **✓ Koordinator tasdig‘i (3):**
  - O‘quvchi kartasining «Kitoblar» qismida har tugatilgan kitob xulosasi bilan ko‘rinadi va «✓ Gaplashdim — tasdiqlash» tugmasi bor (bekor qilish ham mumkin).
  - «Eng ko‘p kitob tugatganlar»da «3 ta kitob · 2 ✓» deb chiqadi. Ota-ona javonida va kitobxon oynasida «✓ Koordinator tasdiqlagan» yozuvi bor.
- **🎯 Bu hafta so‘rang (5):** «Sinf» sahifasida o‘tgan hafta kitob o‘qiganlardan 3 ta o‘quvchi chiqadi. Tanlov tasodifiy, lekin hafta davomida o‘zgarmaydi.
  - Har biri uchun qaysi kitobning qaysi betlarini o‘qigani ko‘rsatiladi (masalan «Shum bola» — 40–96-betlar).
  - Koordinator «✓ Bildi / ✕ Bilmadi / — So‘ralmadi» deb belgilaydi.
  - Telegramga xabar yuborilmaydi.
- **🔍 E’tibor bering (7, 8):** «Sinf» sahifasidagi yig‘ma ro‘yxat, so‘nggi 14 kun bo‘yicha. Unga quyidagi holatlar tushadi:
  - 8+ kun yuborilgan va hammasi 100%;
  - har kuni bir xil bet soni (5+ kun);
  - kuniga o‘rtacha bet sinfdagidan 2,5 baravar ko‘p (40+);
  - maktabga kelmagan kuni 100% (davomat bilan solishtiriladi);
  - natija bir haftada 40+ foizga sakragan;
  - yuborilgandan keyin 3+ marta o‘zgartirilgan.
  
  Ismni bossangiz, o‘quvchi kartasi ochiladi.
- **✎ O‘zgartirish izi (9):** ota-ona natijani guruhga yuborgandan keyin o‘zgartirsa, nima o‘zgargani saqlanadi (vazifa 4 → 7 · bet 12 → 30 · uyg‘onish 6:40 → 6:00).
  - Bir daqiqa ichidagi ketma-ket saqlashlar bitta yozuv bo‘ladi.
  - Koordinator buni o‘quvchi kartasida («✎ Yuborilgandan keyingi o‘zgartirishlar», 14 kunlik katakda ✎ belgisi) va kunni tuzatish ekranida ko‘radi. Ota-onaga ko‘rinmaydi.
- **Ma’lumotlar bazasi:** `books` ga `verified_at`, `verified_by`; yangi jadvallar `spot_checks`, `report_changes`.
- **API:**
  - `POST /api/books/{id}/verify {ok}`, `POST /api/spotcheck {group_id, child_id, result}`;
  - `/api/class` javobida `spot`, `suspicious`; `/api/child/profile` javobida `changes`, `can_verify`; `/api/report` javobida `need_summary`;
  - `POST /api/books/{id}/notes {summary, finish}`.
- **Tekshirish:** `test_honesty_school.py`.

## Maktab boti: 🏁 Kitobxonlik musobaqasi, matn ustma-ust chiqishi tuzatildi

- **Startni faqat bosh koordinator beradi:** «Lavozim → 🏁 Musobaqa».
  - Kiritiladi: nomi (masalan «Noyabr kitobxonlik musobaqasi»), boshlanish va tugash sanasi (3 oygacha), maqsad (har o‘quvchi necha bet o‘qisin), izoh yoki sovrin.
  - Bir vaqtda bitta musobaqa bo‘ladi. «⏹ Yakunlash» va «🗑 O‘chirish» tugmalari bor.
- **Natija qanday hisoblanadi:** sinflar o‘quvchi boshiga o‘rtacha bet bo‘yicha bellashadi. Betlar kundalik «Kitob o‘qish» natijasidan olinadi, 0-sinflar qatnashmaydi.
  - Har sinf uchun progress chizig‘i (yashil chiziq — maqsad), o‘quvchilar soni, jami bet va maqsadga yetganlar ko‘rinadi.
  - 🥇🥈🥉 o‘rinlar, «Eng faol kitobxonlar» (ismni bossangiz, javoni ochiladi), yakunlangach «🏆 G‘olib» va oldingi musobaqalar ro‘yxati bor.
- **Kimda qayerda ko‘rinadi:**
  - koordinator — «Vositalar → 🏁 Musobaqa» (o‘z sinfi ajralib turadi);
  - ota-ona — «Maktab» sahifasining tepasida banner: farzandning progressi, «… kun qoldi». Bosilsa to‘liq sahifa ochiladi va farzandning o‘z kartasi ko‘rinadi («320 / 300 bet · ✅ Maqsadga yetdi!», maktabdagi o‘rni).
  - Ota-ona menyusiga «Maktab» bo‘limi qo‘shildi (yolg‘iz ota-onalarda u oldin ham bor edi). Ota-ona rolida u yerda xodimlarga mo‘ljallangan plitkalar ko‘rinmaydi.
- **Tuzatildi — matn ustma-ust chiqishi (320–390 px ekranlar):**
  - Bu qismlar ilovaning 50 dan ortiq ekranini avtomatik tekshirish orqali topildi.
  - Farzandlarim ro‘yxati: uzun ism «🪪 Karta» tugmasi ustiga chiqardi — endi tugmalar kerak bo‘lsa pastki qatorga tushadi.
  - Bajarilish darajasi: vazifa nomi foiz ustiga chiqardi — endi «…» bilan qisqaradi.
  - Ikki ustunli qatorlardagi raqamlar (masalan «94%») siqilib qolardi — endi siqilmaydi, uzun matn esa o‘raladi.
  - Sinf sahifasidagi raqamli blokda «yubormadi» chiqib ketardi — tor ekranda shrift kichrayadi.
  - Rol tanlash qatorida «Bosh koordinator» kesilib qolardi — tor ekranda shrift moslashadi.
- **Ma’lumotlar bazasi:** yangi jadval `contests`.
- **API:** `GET /api/contest?child_id=`; `POST /api/contest {title, start, end, target, note} | {id, stop} | {id, delete}` (faqat bosh koordinator).
- **Tekshirish:** `test_contest_school.py`.

## Maktab boti: umumiy bashorat, 🧩 kitob testlari va sertifikat, bet qulfi 10 daqiqa

- **📅 Umumiy bashorat** («Kitob → Kitoblar javoni → O‘qiyapti» tepasida):
  - Jami qolgan betlar va so‘nggi 2 hafta sur’atida barcha kitoblar qachon tugashi: «Shu ketishda (kuniga 18 bet) 17-noyabrda ikkala kitob ham tugaydi — 13 kundan keyin».
  - Belgilangan muddatlarning eng kechisi, ulgurish uchun kuniga kerakli bet, «✓ ulguradi» yoki «kechikadi».
  - Qaysi kitob muddatidan kech qolishi va betlar soni yozilmagan kitoblar ham ko‘rsatiladi.
- **🧩 Kitob testlari** («Kitob → Kitob testlari»):
  - Testni faqat koordinatorlar va bosh koordinator kiritadi. Tahrirlash yoki o‘chirishni testni kiritgan koordinator yoki bosh koordinator qiladi.
  - Ishlash hamma uchun ochiq: ota-ona farzandi nomidan (farzand tanlanadi), xodimlar o‘z nomidan.
  - **8 xil savol:**
    - 🔘 bitta to‘g‘ri javob;
    - ☑️ bir nechta to‘g‘ri javob;
    - ⚖️ to‘g‘ri yoki noto‘g‘ri;
    - ✏️ qisqa yozma javob (bir nechta to‘g‘ri variant, katta-kichik harf va tutuq belgisi farqlanmaydi);
    - ▁ bo‘sh joyni to‘ldirish;
    - 🔢 raqamli javob;
    - ↕️ tartib bilan joylashtirish (↑↓);
    - 🔗 juftlash (qahramon ↔ ta’rif).
  - Variantlar har safar aralashtiriladi. To‘g‘ri javoblar ilovaga yuborilmaydi, tekshirish serverda.
  - Natijada xato savollar qizil bilan belgilanadi (to‘g‘ri javob ko‘rsatilmaydi) va qayta ishlash mumkin.
  - **Hammasi to‘g‘ri bo‘lsa — 🏆 sertifikat** (oylik sertifikatlar uslubida, maktab logotipi bilan PNG): ilovada ko‘rinadi va «⬇️ Yuklab olish» (Telegram ichida yuklanadi).
  - «📩 Botdan olish» (bot shaxsiy chatga yuboradi) xabar matni tasdiqlangach yoqiladi (`QUIZ_CERT_SEND`).
  - Muharrir oynasida savollarni qo‘shish, turini o‘zgartirish, tartibini surish, o‘chirish mumkin; testni kim ishlagani va natijasi ham ko‘rinadi.
- **Bet qulfi 10 daqiqa:**
  - «Qaysi betga yetdi?» kiritilgach 10 daqiqa ichida tuzatish mumkin (oldin 1 soat edi), keyin faqat koordinator o‘zgartiradi.
  - Kitob javonida soat 20:00 dan keyin ham bet kiritish mumkin; bugungi natija va guruhdagi xabar yangilanadi.
- **Ma’lumotlar bazasi:** yangi jadvallar `quizzes`, `quiz_questions`, `quiz_attempts`.
- **API:**
  - `GET /api/quizzes?child_id`, `GET /api/quiz/{id}` (`?edit=1`), `POST /api/quiz`, `POST /api/quiz/{id}/submit`, `GET /quiz-cert/{id}/{imzo}.png`, `POST /api/quiz/cert/{id}/send`;
  - `/api/books` javobida `forecast_all`.
- **Tekshirish:** `test_quiz_school.py`.

## Maktab boti: musobaqada har bolaga me’yor va sinfdoshga yordam, insho mavzulari ro‘yxat bilan, «Kitob o‘qish»da matn ustma-ust chiqishi tuzatildi

- **Musobaqa — adolatli hisob:**
  - Har bir o‘quvchining o‘z me’yori bor (umumiy me’yor, kerak bo‘lsa sinfga alohida — masalan 1-sinflarga 150, kattalarga 300).
  - Sinf natijasi — har bola me’yorini bajarish foizining o‘rtachasi; me’yordan ortig‘i hisobga kirmaydi. Shuning uchun o‘quvchilar soni har xil sinflar teng bellashadi, bitta ko‘p o‘qigan bola butun sinfni tortib ketolmaydi va har bir bola muhim bo‘ladi.
  - Sinf qatorida «28 o‘quvchi × 300 = 8 400 bet me’yor · 9/28 bajardi» ko‘rinadi.
  - Bosh koordinator sinf me’yorlarini startda yoki musobaqa davomida o‘zgartiradi.
- **🤝 Sinfdoshga yordam:**
  - Me’yorini bajarib, ortig‘ini o‘qigan bola (ota-onasi ilovada) ortda qolayotgan sinfdoshini tanlab, ortiqcha betlaridan yordam beradi: har 10 bet = unga 1 bet.
  - Faqat o‘z sinfi ichida, faqat me’yordan ortig‘idan, keragidan ko‘p berilmaydi.
  - Yordam olgan bolaning kartasida «sinfdoshlari yordami: +4 bet» chiqadi, musobaqa sahifasida «🤝 Yordamlar» ro‘yxati bor.
  - Bergan bolaning o‘zi o‘qigan betlari reytingda kamaymaydi.
- **📋 Insho mavzulari ro‘yxat bilan:**
  - «Bittadan / Ro‘yxat bilan» tanlovi. Har qatorda bitta mavzu (raqamlar o‘zi olib tashlanadi), 1-mavzu uchun hafta tanlanadi.
  - Qolganlari keyingi haftalarga ketma-ket taqsimlanadi; mavzusi bor hafta tashlab o‘tiladi. Yozish paytida qaysi mavzu qaysi haftaga tushishi ko‘rinib turadi. Bir yo‘la 40 tagacha.
- **Tuzatildi:** «Bugun → Kitob o‘qish»da betlar soni yozilmagan kitob uchun «… necha bet?» qatorida raqam maydoni yozuv ustiga chiqardi (uzun nomli kitoblarda ayniqsa). Endi maydon qat’iy kenglikda, yozuv o‘raladi.
- **Ma’lumotlar bazasi:** `contests` ga `norms` ustuni, yangi jadval `contest_help`.
- **API:** `POST /api/contest/help {from_child_id, to_child_id, pages}`, `POST /api/contest {id, norms}`, `POST /api/essays {group_id, week, bulk}`.
- **Tekshirish:** `test_contest_school.py`, `test_essaybulk_school.py`.

## Yangilanish: birinchi kirish yo‘riqnomasi va insho haftalari

- **👋 3 qadamli yo‘riqnoma.** Ilova birinchi marta ochilganda har rol uchun alohida qisqa tanishuv chiqadi: ota-ona (belgilang → yuboring → o‘sishni kuzating), koordinator (Sinf → Davomat → Vositalar), bosh koordinator (Maktab → Lavozim → Hisobot). Bir marta ko‘rilgach qayta chiqmaydi (Telegram bulutida eslab qolinadi). «Profil» → «📖 Ilovadan foydalanish yo‘riqnomasi» orqali xohlagan payt qayta ochiladi.
- **✍️ Insho mavzulari — sentabrdan beri barcha haftalar.** Hafta tanlagichida o‘quv yilining 1-haftasidan (1-sentabr) keyingi 8 haftagacha hamma haftalar chiqadi, har biri raqamlangan («5-hafta · 4 hafta oldin — 28-sentabrdan»). O‘tgan o‘quv yili haftalariga kiritib bo‘lmaydi.
- **💾 Haftalik zaxira** (yakshanba 21:00, bosh koordinatorga .json.gz + Excel) va **⚡ ilovani gzip bilan siqish** avvaldan ishlaydi; yangi jadvallar (kitob betlari, testlar, musobaqa) ham zaxiraga avtomatik kiradi.

## Yangilanish: sanalar, istalgan davr hisoboti, kitob nomlari katalogi

- **🎂 Sanalar** — koordinatorda «Vositalar» → «Sanalar», bosh koordinatorda «Maktab» → «Sanalar» (butun maktab). Bir joyda: o‘quvchilar va koordinatorlarning tug‘ilgan kunlari, umumxalq sanalari (Navro‘z, Mustaqillik, O‘qituvchilar kuni va b.), dam olish kunlari va maktabning o‘z sanalari. «Eng yaqin — 7 kun ichida» tepada, qolganlari oylar bo‘yicha. Muhim sana qo‘shish: koordinator — o‘z sinfiga, bosh koordinator — butun maktabga yoki sinfga (har yili yoki bir martalik). Tug‘ilgan sanasi kiritilmagan o‘quvchilar ro‘yxati — shu yerning o‘zida sanasini kiritish mumkin. Jadval: `key_dates`.
- **📅 Istalgan davr** — «Hisobot»ning to‘rt joyida (To‘liq Excel, Davomat, Kitob, Murojaat): «Bugun / Hafta / Oy / O‘quv yili» ostida «📅 Istalgan davr…» tugmasi. Tayyor tanlovlar: o‘tgan hafta, o‘tgan oy, oxirgi 30/90 kun yoki «dan — gacha» (ko‘pi bilan 400 kun). Excel ham shu davr bo‘yicha.
- **✏️ Kitob nomlarini tartiblash** — «Hisobot» → «Kitob» → «Kitob nomlarini tartiblash». Uch qatlamli yechim:
  1) bot turlicha yozilgan nomlarni (imlo xatosi, kirill/lotin, katta-kichik harf, «A. Qodiriy» ~ «Abdulla Qodiriy») o‘zi bitta kitobga yig‘adi — «Eng ko‘p o‘qilayotgan kitoblar», Excel va kitob tavsiyalarida to‘g‘ri shakl chiqadi (tavsiya ro‘yxatidagi shakl ustun, bo‘lmasa eng ko‘p yozilgani);
  2) bosh koordinator bir bosishda bazadagi yozuvlarni to‘g‘ri shaklga keltiradi (kitoblar va mualliflar alohida; boshqa kitob bo‘lsa belgini olib tashlaydi). Shu kitob testlari nomi ham to‘g‘rilanadi;
  3) to‘g‘rilangan shakl eslab qolinadi (`book_alias`) — keyin ota-ona shu xato bilan yozsa, bot o‘zi to‘g‘rilab saqlaydi.
- **Yoqildi (matnlar tasdiqlangan):** «👋 turtki» xabari (1-bot va 2-bot, `NUDGE_ON = True`) va test sertifikatini botdan yuborish (`QUIZ_CERT_SEND = True`).

## Yangilanish: musobaqa vazifalar bo‘yicha, Rejalarim, tayyor testlar, tavsiya baholari

**Yangi fayl:** `quiz_seed.json` — `bot.py` yonida turishi kerak (GitHub’ga shu nom bilan yuklang).

- **🏁 Musobaqa — ikki tur** (startni faqat bosh koordinator beradi): «📚 Kitobxonlik (bet)» — avvalgidek; «✅ Vazifalar» — bosh koordinator kiritilgan kunlik vazifalardan istalganlarini tanlaydi. Har bola: bajargan ÷ (ish kunlari × tanlangan vazifalar), yubormagan kun — 0, dam olish kunlari hisobga kirmaydi. Maqsad — foiz (30–100%). Sinf natijasi — o‘quvchilar foizining o‘rtachasi (sinf kattaligi farq qilmaydi), maqsadga yetganlar alohida.
- **📝 Rejalarim** (koordinator va bosh koordinator) — 2-botdagi «Ish» kabi: Eyzenxauer matritsasi (4 chorak), holatlar (Rejada → Jarayonda → Kutilmoqda → Bajarildi), loyihalar, qadamlar (checklist), takrorlanish, «bugungi 3 ta asosiy ish», doska, qidiruv, ⏱ fokus taymeri, 📓 ish kundaligi va haftalik sharh, 📊 tahlil (rejalashtirish aniqligi). Eslatmalar avvalgidek: soat qo‘yilsa — 1 kun va 1 soat oldin, faqat sana — 1 kun oldin. Eski rejalar saqlanadi.
- **🧩 39 ta tayyor kitob testi** (har biri 20 savol, 8 xil savol turi) — loyihadagi konspektlar asosida tuzilgan va qayta tekshirilgan. Bot ishga tushganda bir marta qo‘shiladi; shu kitobga test bo‘lsa yoki bosh koordinator tayyor testni o‘chirsa — qayta qo‘shilmaydi. Yosh chegarasi konspektdagi tavsiyaga ko‘ra (10+ dan 16+ gacha).
- **⭐ Vazifalar bo‘yicha** — har vazifa alohida bo‘lim: bosilsa — bajarilish %, o‘tgan davr bilan farq, kunlar va hafta kunlari dinamikasi, sinflar kesimi, yetakchilar, o‘quvchilar ro‘yxati (har kuni bajarganlar / bajarmaganlar filtri). Ota-onaga — yetakchilar va o‘z farzandi.
- **📚 Tavsiya kitoblar** — har kitobda: kim o‘qiyapti / o‘qimoqchi / tugatgan (bosilsa — ismlar ro‘yxati, hamma ko‘radi), fikrlar soni, ⭐ 5 yulduzli baho (bir kishi — bitta baho, o‘zgartirsa bo‘ladi), «⭐ Baho» bo‘yicha saralash. Xato yozilgan nomlar ham shu kitobga sanaladi.
- **✏️ Kitob nomlarini tartiblash** endi ota-onalar tavsiyasidagi (jamoa) nomlarni ham tuzatadi; bir xil bo‘lib qolgan tavsiyalar ovozlari, fikrlari va baholari bilan birlashadi. Kitob bo‘limida ham kartochka (faqat bosh koordinator).
- Sinf bo‘limi: «Bu haftaning inshosi» Kun hikmati ostida; «Bugun» va «Reytinglar» — alohida kartochkalar. Maktab bo‘limi: «Sizning holatingiz», «Sinflar o‘rni», «Sinflar reytingi», «Maktab a’lochilari», «Asosiy ko‘rsatkichlar» — alohida bo‘limlar. «Eng ko‘p kitob tugatganlar»da sanalar chetga chiqmaydi.
- Jadvallar: `rec_ratings`, `todo_focus`, `todo_notes`, `todo_review`; `todos` va `contests`ga yangi ustunlar (avtomatik).

## 2-bot: 🛒 Sotib olmoqchi bo‘lgan kitoblar

«Kitob» bo‘limida yangi «🛒 Sotib olish» ro‘yxati — oilaning umumiy ro‘yxati (ikkalangiz ham qo‘shasiz, Menejer ko‘radi):
- har kitob: nomi, muallif, taxminiy narx, muhimligi (🔴 albatta / 🟡 kerak / ⚪ keyinroq), kim uchun (oila yoki a’zo), qayerdan olish mumkin, izoh; ro‘yxat bilan bir yo‘la kiritish («Nomi — Muallif — 45 000 so‘m»);
- yuqorida: nechta kitob, jami taxminiy summa, «albatta kerak»lar summasi, shu oy olinganlar va to‘langan pul; «📋 Ro‘yxatni nusxalash» — do‘konga borishda yoki Telegramga joylash uchun;
- oila kutubxonasida bor kitob qo‘shilsa — ogohlantiradi (ro‘yxatdagisi ham belgilanadi); Ustoz tavsiyasidagi kitob belgisi, kim o‘qigani ko‘rinadi;
- «Ustoz tavsiyasidan — uyda yo‘q» takliflari va Ustoz tavsiyasi ro‘yxatida uyda yo‘q kitoblar yonida 🛒 tugmasi;
- «✅ Sotib oldim» — bir bosishda: oila kutubxonasiga (javoni bilan), xarajatlarga («📚 Kitoblar», Zarur/Ehtiyoj/Xohish, naqd/karta — byudjet ogohlantirishlari bilan) va «O‘qimoqchi» ro‘yxatingizga; «↩» bilan bekor qilinsa — kutubxona va xarajat yozuvi ham qaytadi;
- o‘chirilgani «O‘zgarishlar tarixi»dan tiklanadi; zaxira Excelda alohida varaq. Jadval: `book_buy` (avtomatik yaratiladi).

## Yangilanish: 💼 Ish bo‘limi, topshiriqlar, majlislar, reyting

- **💼 Ish** — koordinatorning pastki menyusida yangi bo‘lim: 📌 Topshiriqlar, 🗓 Majlislar, 📝 Rejalarim (Vositalar’dan ko‘chirildi). Bosh sahifada bajarilishi kerak topshiriqlar («✅ Bajardim») va keyingi majlis.
- **📌 Topshiriqlar** — bosh koordinator («Maktab» → «Topshiriqlar») koordinator(lar) zimmasiga yuklaydi: alohida tanlab yoki hammaga. Faqat o‘sha koordinator ko‘radi va «✅ Bajardim» (qisqa hisobot bilan) deydi. Bosh koordinator har topshiriq bo‘yicha kim bajardi / kech / bajarmaganini ko‘radi, «⚠️ Bajarmaganlarni ogohlantirish» tugmasi bor.
- **🗓 Majlislar** — bosh koordinator sana, soat, joy va kun tartibi bilan belgilaydi; koordinatorlar «✅ Boraman / ❌ Bora olmayman (sabab)» deb javob beradi; majlisdan keyin davomat (keldi / kechikdi / kelmadi); bekor qilish.
- **👥 Koordinatorlar guruhi** — botni koordinatorlar guruhiga qo‘shing va bosh koordinator guruhda `/koordinatorlar` deb yozsin. Shu guruh sinf sifatida ro‘yxatga olinmaydi; topshiriq, majlis va ogohlantirishlar guruhga ham yuboriladi.
- **Bot xabarlari** (yangi topshiriq, 30 daqiqa qolganda eslatma, ogohlantirish, majlis, majlisga 30 daqiqa qolganda, bekor qilindi) — matnlar tasdiqlangach `COORD_MSG_ON = True` qilinadi. Hozircha hammasi ilovada ishlaydi.
- **Koordinatorlar reytingi:** topshiriqlar — **30%** (vaqtida — to‘liq, kech — yarim, muddati o‘tib bajarilmagan — 0; topshiriq bo‘lmasa — 100); o‘quvchilar faolligi 20%, ota-onalar 15%, vaqtida bajarish 25%, sinflar o‘rni 10%. «Vaqtida bajarish»ga qo‘shildi: «Bu hafta so‘rang» (tasodifiy bolalardan kitobni so‘rash), haftalik insho mavzusini joylash, insho va xulq baholarini qo‘yish (keyingi dushanba 12:00 gacha — to‘liq, kech — yarim, qo‘yilmasa — 0). Excel hisobotida yangi ustunlar.
- **🎂 Koordinatorlarning tug‘ilgan kuni** faqat bosh koordinatorga ko‘rinadi («Sanalar»da «🤫 faqat sizga ko‘rinadi»), koordinatorlarning o‘zlariga ko‘rinmaydi.
- Jadvallar: `coord_tasks`, `coord_task_users`, `meetings`, `meeting_users` (avtomatik).

## Yangilanish: koordinator kitobxonligi, takrorlanadigan topshiriqlar, musobaqa bonusi

**1-bot**
- **📖 Mening kitoblarim** — har bir koordinatorning o‘z kitob javoni («Kitob» va «Ish» bo‘limlarida). Kitob bilan bog‘liq hamma narsa o‘quvchilardagidek ishlaydi: javon, «Qaysi betga yetdingiz?» (10 daqiqadan keyin qulflanadi), xulosa va iqtibos, test, sertifikat. Javon alohida turadi: o‘quvchilar ro‘yxati, sinf hisobotlari va eslatmalariga qo‘shilmaydi, koordinator «ota-ona» bo‘lib ham ko‘rinmaydi.
- **Kuniga 20 bet majburiy.** Har kun shunday baholanadi: 20 bet va undan ko‘p — to‘liq, kamroq — o‘qilgan bet ulushicha. Dam olish kunlari hisobga kirmaydi. Hisob shu yangilanish ishga tushgan kundan boshlanadi.
- **Koordinatorlar reytingidagi ulushlar:**

  | Qism | Ulush |
  |---|---|
  | Topshiriqlar | 30% |
  | Kitobxonligi (o‘zi) | **5%** |
  | O‘quvchilar faolligi | 20% |
  | Ota-onalar faolligi | 15% |
  | Vaqtida bajarish | 20% (25% edi) |
  | Sinflar o‘rni | 10% |

- **🏁 Musobaqa bonusi.** Har bir yakunlangan musobaqada:
  - sinf 1-, 2- yoki 3-o‘rin olsa — koordinatorga +5, +3 yoki +2 ball;
  - o‘quvchisi maktab bo‘yicha eng faol uchlikda bo‘lsa — har bir shunday o‘quvchi uchun +1 ball.

  Bonus umumiy ballga qo‘shiladi va reytingda alohida ko‘rinadi. Excel hisobotida yangi ustunlar bor: «Kitobxonligi (o‘zi)» va «Musobaqa bonusi».
- **🔁 Takrorlanadigan topshiriqlar.** Topshiriq yuklashda «Takrorlanadi» maydoni bor: har kuni, ish kunlari (Du–Sh), har hafta, har 2 haftada, har oy yoki har N kunda (2–90). Muddat o‘tishi bilan keyingi nusxa avtomatik yaratiladi, har biri alohida baholanadi. «Hammaga» berilgan topshiriq yangi qo‘shilgan koordinatorlarga ham boradi.
- Ma’lumotlar bazasi o‘zi yangilanadi: `coord_tasks` jadvaliga `repeat` va `spawned` ustunlari qo‘shiladi.

**2-bot**
- **Qazo daftari.** Bir kunning hamma qazo namozlari ado qilinsa, o‘sha kun ro‘yxatdan yo‘qoladi. Kun to‘liq yakunlanishidan oldin tasdiqlash so‘raladi (adashib bosilmasligi uchun). Yakunlangan kunlarni «Yakunlanganlarni ko‘rsatish» tugmasi bilan ko‘rish mumkin.
- **Kunlik hisobot.** «Oila kuni yakuni» endi turmush o‘rtog‘ingizga ham yuboriladi.
- **Kitob bo‘limi tezlashdi.** Kitob nomlarini solishtirish indeks orqali ishlaydi (eng og‘ir holatda 1,5 s dan 0,4 s gacha). Ilova ochilganda kitob ma’lumotlari oldindan yuklab qo‘yiladi.

## Yangilanish: 📅 Haftalik kitoblar ro‘yxati (1-bot)

«Kitob» bo‘limida yangi qism — o‘quv yili bo‘yicha kitob o‘qish rejasi. Har hafta bitta kitob o‘qiladi. Katta kitob 2, 3 yoki 4 haftaga beriladi.

**Kim kiritadi**
- **Bosh koordinator:** butun maktab uchun yoki tanlangan sinflar uchun.
- **Koordinator:** o‘z sinfi yoki sinflari uchun.
- Sinf uchun kiritilgan kitob o‘sha haftalarda maktab rejasidagi kitob o‘rnini bosadi. Maktab kitobi xira ko‘rinadi va yonida «sinf o‘z kitobini o‘qiydi» yozuvi chiqadi.

**Kitob qo‘shish**
- Kiritiladi: kitob nomi, muallif, betlar soni, izoh.
- **Boshlanadigan hafta** tanlanadi: o‘quv yilining haftalari ro‘yxatidan, masalan «13-hafta · 23–29-noyabr». Band haftalar belgilanadi.
- **Necha hafta o‘qilishi** tanlanadi: 1, 2, 3 yoki 4 hafta.
- Ilova o‘zi hisoblaydi: tugash sanasi, haftasiga va kuniga necha bet o‘qish kerakligi.
- Bir sinf rejasida ikki kitob bir haftaga tushsa, ilova ogohlantiradi.

**Ko‘rinish va boshqarish**
- Reja oylar bo‘yicha ko‘rsatiladi. Har bir kitobda holat bor: «Shu hafta (2/3)», «Keyingi hafta», «Rejada». O‘tgan kitoblar «O‘qilganlar» ichiga yig‘iladi.
- Koordinator joriy va o‘tgan kitoblar bo‘yicha sinfini ko‘radi: kim tugatdi, kim o‘qiyapti, kimning javonida yo‘q.
- Kitobni o‘zgartirish va o‘chirish mumkin. O‘chirilgani «O‘zgarishlar tarixi»dan tiklanadi.

**Ota-ona**
- «Kitob» sahifasining tepasida «Shu haftaning kitobi» kartochkasi turadi.
- Ro‘yxatda farzandining javonida kitob bor-yo‘qligi ko‘rinadi.
- Shu haftaning kitobini bir bosishda javonga qo‘shish mumkin: «O‘qiyapti» holatida, muddati bilan. Keyingi haftalarning kitoblari «O‘qimoqchi» ro‘yxatiga qo‘shiladi.

**Texnik**
- Yangi jadval: `week_books`. U avtomatik yaratiladi va zaxira nusxaga ham tushadi.

## Yangilanish: 🤲 Ehson hisobi (1-bot)

Excel’dagi «Ehson sinf hisobi» endi ilovaning ichida ishlaydi.

**Koordinator va bosh koordinator uchun: «Vositalar» → «🤲 Ehson hisobi»**
Bosh koordinator bu bo‘limni «Maktab» bo‘limida ham ko‘radi. Ota-onalar va kuzatuvchilar bu bo‘limni ko‘rmaydi.

- **💰 Tushum**
  - O‘quv yili oylari (sentabr – iyun) bo‘yicha har bir o‘quvchi bergan pul yoziladi.
  - «Bo‘shlarga qo‘yish» tugmasi bir xil summani bo‘sh qolgan hamma bolalarga qo‘yadi.
  - «Boshqa tushum» qatori — homiy, ota-onalar qo‘mitasi va boshqalar uchun.
  - Sinfdan chiqib ketgan bolaning bergan puli hisobda qoladi.
- **🤲 Ehsonlar**
  - Har bir ehson alohida yoziladi: sana, turi, soni, sarflangan summa, izoh.
  - Turlari: «Oilalarga ehson» (nechta oila), «Ehson oshi» (necha kishi), «Boshqa ehson».
  - Oilalarning ismi yozilmaydi.
- **📊 Oylar:** har oy uchun yig‘ilgan, sarflangan va oy oxiridagi qoldiq ko‘rinadi. O‘tgan o‘quv yilidan qolgan pul keyingi yilga o‘tadi. Ko‘p sarflansa, qoldiq qizil bo‘lib ko‘rinadi.
- **Bosh koordinator** butun maktab jamini ko‘radi va har bir sinfga kira oladi.
- **Excel** fayl Telegram’ga yuboriladi. Unda uchta varaq bor: «Tushum», «Ehsonlar», «Yillik jami». Butun maktab uchun avval «Maktab» varag‘i keladi.
- O‘zgartirilgan yoki o‘chirilgan yozuvni «O‘zgarishlar tarixi»dan qaytarish mumkin.

**Ota-onalar uchun: «Maktab» → «🤲 Ehson statistikasi»**
- Faqat butun maktab bo‘yicha umumiy raqamlar ko‘rinadi:
  - jami yig‘ilgan pul;
  - nechta oilaga ehson qilingan;
  - necha kishiga ehson oshi berilgan;
  - ehsonga sarflangan pul;
  - oylar bo‘yicha dinamika;
  - so‘nggi ehsonlar (sana, turi, soni).
- Sinflar, kim qancha bergani, izohlar va oilalar ko‘rsatilmaydi.

**Texnik:** yangi jadvallar `ehson_in` va `ehson_out` avtomatik yaratiladi va zaxira nusxaga tushadi.

## Yangilanish: 📚 Kitob sotib olish va hisobot davri (1-bot)

Excel’dagi «Kitoblar hisobi» endi ilovaning ichida ishlaydi.

**Kim ko‘radi va qayerda**
- Koordinator: «Vositalar» → «📚 Kitob sotib olish».
- Bosh koordinator: «Maktab» bo‘limida ham bor.
- Faqat koordinator (o‘z sinfi) va bosh koordinator ko‘radi. Ota-onalar va kuzatuvchilar ko‘rmaydi.

**📚 Oyma-oy belgilash**
- **Kitob qo‘shish.** Har oyga sotiladigan kitoblar kiritiladi: nomi, muallif, narxi. Bir oyga 12 tagacha kitob.
  - Haftalik kitoblar rejasidagi shu oy kitoblari tayyor taklif sifatida chiqadi.
  - Bosh koordinator kitobni hamma sinflarga birdan qo‘sha oladi.
- **Kim oldi.** Har bir o‘quvchi uchun kitob nomi bosib belgilanadi (✓ — oldi). Bu Excel’dagi «+» o‘rnida. «✓ hammaga» tugmasi kitobni butun sinfga birdan belgilaydi.
- **To‘lov.** Har o‘quvchi to‘lagan summa yoziladi. «to‘liq» tugmasi olgan kitoblarining jami narxini qo‘yadi.
- Har bir o‘quvchining yonida jami to‘lovi va holati ko‘rinadi: qarz, to‘langan yoki ortiqcha to‘lagan.
- O‘zgarishlar oxirida bitta «Saqlash» tugmasi bilan saqlanadi.

**📊 Hisobot**
- Ko‘rsatkichlar: sotilgan kitoblar soni, jami summa, to‘langan, qarz va qarzdorlar soni.
- Oylar jadvali (Excel’dagi «Yillik jami» kabi), kitoblar bo‘yicha (qaysi kitob nechta sotildi), qarzdorlar ro‘yxati.
- Bosh koordinator butun maktab jamini ko‘radi va istalgan sinfga kiradi.

**Excel** fayli Telegram’ga yuboriladi.
- Sinf uchun: «Jami» varag‘i, har oy uchun alohida varaq («+/-» belgilari, narxlar, jami to‘lov, to‘langan, qarz — formulalar bilan), «Kitoblar», «Qarzdorlar».
- Maktab uchun: «Maktab», «Oylar», «Kitoblar», «Qarzdorlar».

O‘zgartirilgan yoki o‘chirilgan yozuvni «O‘zgarishlar tarixi»dan qaytarish mumkin.

**🗓 Hisobot davri — «Kitob sotib olish» va «Ehson hisobi»da**
- Tanlash mumkin: «Shu oy», «O‘tgan oy», «Chorak» (1–4-chorak), «O‘quv yili» yoki «Boshqa» (istalgan oydan istalgan oygacha).
- Ilovadagi raqamlar ham, Excel fayl ham tanlangan davr bo‘yicha chiqadi.
- Davrdan oldingi qarz (kitob) va qoldiq (ehson) alohida ko‘rsatiladi.

**Texnik:** yangi jadvallar `kb_books`, `kb_sales`, `kb_pay` avtomatik yaratiladi va zaxira nusxaga tushadi.

## Yangilanish: 📢 Butun maktabga e’lon (1-bot, bosh koordinator)

Bosh koordinator bitta xabarni butun maktabga bir yo‘la yuboradi.

**Qayerda:** «Maktab» bo‘limida «📢 Maktabga e’lon». «E’lonlar» sahifasining tepasida ham shu bo‘limga havola bor.

**Kimga yuboriladi**
- 💬 Sinf guruhlariga — Telegram guruh chatiga.
- 👤 Har bir ota-onaga shaxsan, «✅ O‘qidim» tugmasi bilan.
- 🧑‍🏫 Koordinatorlarga ham shaxsan (ixtiyoriy).
- Hamma sinflarga yoki tanlangan sinflarga.
- Bir nechta sinfda farzandi bor ota-ona xabarni faqat bir marta oladi.

**Yuborishdan oldin**
- Necha guruh, nechta ota-ona va nechta koordinatorga borishi oldindan hisoblab ko‘rsatiladi.
- Xabarning Telegram’da qanday ko‘rinishini ko‘rish mumkin.
- Yuborishdan oldin tasdiqlash so‘raladi.

**Qo‘shimcha imkoniyatlar**
- 📌 Guruhlarda qadab qo‘yish (bot guruhda admin bo‘lsa).
- ⏰ Keyinroq yuborish: sana va soat tanlanadi, 60 kungacha oldin. Rejalashtirilgan e’lonni bekor qilish mumkin.
- Yuborish fon rejimida, Telegram cheklovlariga mos ishlaydi. Jarayon foizda ko‘rinadi. Server qayta ishga tushsa, yuborish to‘xtagan joyidan davom etadi va hech kimga ikki marta bormaydi.

**Natija va boshqarish**
- Nechta guruh va ota-onaga yetgani, nechtasiga yetmagani, nechta guruhda qadalgani ko‘rinadi.
- Kim o‘qigani foizda ko‘rinadi. «Sinflar bo‘yicha kim o‘qimadi» ro‘yxatida ismlar bor.
- 🔁 O‘qimaganlarga qayta yuborish — 3 soatda bir marta.
- 🗑 Hammadan o‘chirish: xabar barcha guruh va chatlardan o‘chiriladi. Telegram 48 soatdan eski xabarlarni o‘chirishga ruxsat bermasligi mumkin.
- 📋 Nusxa: eski e’lon matnini qayta ishlatish.

**Ota-ona uchun:** ilovada o‘qilmagan e’lon «E’lon, Butun maktab» bo‘lib ko‘rinadi. «✅ O‘qidim» Telegram’da ham, ilovada ham ishlaydi.

**Xabar matni** sinf e’lonlaridagi bilan bir xil shaklda: «📢 E’lon — {maktab nomi}», keyin e’lon matni, keyin muallif va maktab nomi. Guruhlarga tugmasiz yuboriladi.

**Texnik:** yangi jadvallar `broadcasts`, `bc_msgs`, `bc_reads` avtomatik yaratiladi.

## Yangilanish: 👔 Koordinatorlar guruhi, e’lon berish huquqi (1-bot)

**Koordinatorlar guruhi endi alohida so‘rov bilan kutib olinadi**
- Botni nomida «koordinator», «o‘qituvchilar», «ustozlar», «pedagog», «xodimlar», «ma’muriyat», «metodist» kabi so‘z bor guruhga qo‘shsangiz, bosh koordinatorga boshqacha so‘rov boradi: «Koordinatorlar guruhi sifatida ulansinmi?».
- So‘rovdagi tugmalar: «👔 Ha, koordinatorlar guruhi», «🎒 Yo‘q, bu sinf guruhi» (oddiy sinf so‘roviga o‘tadi), «❌ Rad etish».
- Oddiy sinf so‘rovida ham, ilovadagi «Sinflar» bo‘limida ham «👔 Koordinatorlar guruhi» tugmasi bor. Nomi bo‘yicha aniqlanmagan guruhni shu tugma bilan ulash mumkin.
- Koordinatorlar guruhi sinflar ro‘yxatiga kirmaydi. Unga topshiriqlar, majlislar va ogohlantirishlar boradi.
- Yangi koordinatorlar guruhi ulansa, oldingisining o‘rnini egallaydi.
- O‘quvchilari bor sinf guruhini adashib koordinatorlar guruhiga aylantirib bo‘lmaydi.
- Bosh koordinator «Maktab» → «Topshiriqlar» sahifasida ko‘radi:
  - guruh a’zolari soni;
  - qaysi koordinatorlar guruhda yo‘q;
  - bot guruhdan chiqarilgan bo‘lsa, ogohlantirish.
  
  Shu yerda guruhni uzish ham mumkin.
- Bosh koordinator tasdiqlagan yangi matnlar: so‘rov xabari, uning tugmalari va natija xabari.

**Vositalar:** koordinatorning «Vositalar» bo‘limidan «Ish» kartochkasi olib tashlandi. Pastki menyudagi «Ish» bo‘limi joyida turibdi.

**📢 E’lon berish huquqi**
- Bosh koordinator «📢 Maktabga e’lon» sahifasidagi «🔑 Kimlar e’lon bera oladi» bo‘limida koordinatorlarni belgilaydi.
- Ruxsat olgan koordinatorda «Vositalar» va «E’lonlar» sahifalarida «📢 Maktabga e’lon» chiqadi. U bosh koordinator kabi butun maktabga yoki tanlangan sinflarga e’lon yubora oladi.
- Koordinator faqat o‘z e’lonlarini boshqaradi: bekor qilish, qayta yuborish, o‘chirish. Bosh koordinator hammasini boshqaradi.
- Ruxsat berish va olib qo‘yish «O‘zgarishlar tarixi»ga yoziladi.

## Yangilanish: 📝 Haftalik hisobot (Word) — bosh koordinator (1-bot)

**Qayerda:** «Hisobot» bo‘limi → «📝 Haftalik».

**Bo‘limlar** «MMIBDO‘ning haftalik hisoboti» namunasidagidek:
- **Sarlavha qismi:** filial, MMIBDO‘, hisobot davri.
- **1. Umumiy ko‘rsatkichlar:** jami o‘quvchilar, o‘rtacha davomat, yangi qabul qilinganlar va ketganlar (soni va ismlari).
- **3. Tarbiya va maktab muhiti:** intizom; murojaatlar (jami, ta’lim, tarbiya, ovqat va xo‘jalikka oid); hal etilganlari; hal etilmaganlari va sababi.
- **5. Qabul va ota-onalar bilan ishlash.**
- **6. Haftaning 3 ta asosiy natijasi** va **hal etilishi zarur 3 ta muammo** (muammo + chora).
- **7. Keyingi haftaning ustuvor vazifalari** (vazifa + kutilayotgan natija).
- Bosh ofisdan zarur yordam, direktorning xulosasi, taqdim etilgan sana.

**🤖 Botdan avtomatik**
- Jami o‘quvchilar soni va haftalik davomat foizi maktab ma’lumotlaridan olinadi. Ikkalasini ham tahrirlash mumkin; «🤖» tugmasi bot qiymatini qayta qo‘yadi.
- Ota-onalar murojaatlari soni va hal etilganlari ham taklif qilinadi.
- **Haftaning asosiy natijalari** bo‘yicha bot takliflari tayyorlanadi: davomat, vazifalar bajarilishi va o‘tgan haftaga nisbatan o‘zgarishi, eng faol sinflar, o‘qilgan betlar va tugatilgan kitoblar, yakunlangan musobaqalar, javob berilgan murojaatlar.
- **Hal etilishi zarur muammolar** bo‘yicha takliflar choralari bilan birga keladi: sababsiz dars qoldirish, pasaygan yoki past natijalar, vazifa yubormayotgan o‘quvchilar, javobsiz murojaatlar, botga ulanmagan ota-onalar.
- Taklifni bossangiz, bo‘sh qatorga qo‘yiladi. Keyin uni o‘zgartirish mumkin.

**Tahrirlash**
- Hamma qismlarni tahrirlash mumkin. Sarlavha qatorlari va bo‘lim nomlari ham «Sarlavha va bo‘lim nomlari» ichida o‘zgartiriladi.
- Filial, MMIBDO‘ va sarlavhalar keyingi haftaga o‘zi o‘tadi.
- Murojaat turlarining yig‘indisi jami bilan mos kelmasa, ogohlantirish chiqadi.

**💾 Saqlash va 📄 Word**
- «💾 Saqlash» tugmasi hisobotni saqlaydi. Har hafta alohida saqlanadi; eski hisobotlarni «🗂 Saqlangan hisobotlar»dan ochish mumkin.
- «📄 Word» tugmasi avval saqlaydi, keyin namuna shaklidagi Word (.docx) faylni bot chatiga yuboradi. Shriftlar, jadval va ro‘yxatlar namunadagidek qoladi; faylda faqat siz kiritgan ma’lumotlar bo‘ladi.
- **Hujjat nomi** tahrirlanadi — Word fayl shu nom bilan keladi.
- Kuzatuvchi hisobotni ko‘radi va Word yuklab oladi, lekin o‘zgartira olmaydi.

**Texnik**
- `requirements.txt`ga `python-docx` qo‘shildi. Render uni avtomatik o‘rnatadi.
- Yangi jadval: `weekly_reports`.

## Yangilanish: koordinatorlar reytingi — 16 mezon, topshiriqlarni tasdiqlash, ikki rol (1-bot)

### 👔 Koordinatorlar reytingi — 16 mezon, jami 100 ball

| № | Mezon | Ball |
|---|---|---|
| 1 | Bosh koordinator topshiriqlarini bajarish | 5 |
| 2 | Topshiriqlarni vaqtida bajarish | 5 |
| 3 | O‘quvchilar kunlik vazifani topshirishi | 15 |
| 4 | O‘quvchilar kitob o‘qishi (kuniga 10 bet) | 10 |
| 5 | Qolgan kunlik vazifalar to‘liq bajarilishi | 5 |
| 6 | Insho baholarini qo‘yish | 5 |
| 7 | Insho baholarini vaqtida qo‘yish (hafta tugagach 2 kun ichida) | 5 |
| 8 | Xulq baholarini qo‘yish | 5 |
| 9 | Xulq baholarini vaqtida qo‘yish (hafta tugagach 2 kun ichida) | 5 |
| 10 | Davomatni to‘liq kiritish | 5 |
| 11 | Davomatni vaqtida kiritish (09:30 gacha) | 5 |
| 12 | Sinf maktab o‘rtachasidan yuqori | 5 |
| 13 | O‘zi kunlik kitob o‘qishi | 10 |
| 14 | Kechikkan o‘quvchi yo‘qligi | 5 |
| 15 | Musobaqada maktab o‘rtachasidan yuqori | 5 |
| 16 | Musobaqadagi o‘rni (1-o‘rin 5, 2-o‘rin 4, 3-o‘rin 3, qatnashgan 1) | 5 |

**Ball qanday hisoblanadi**
- To‘liq bajarilsa — to‘liq ball. Kam bajarilsa — ulushiga qarab kamroq.
- Kechikish bo‘lsa, ball kechikish miqdoriga qarab kamayadi:
  - topshiriq: 72 soatda 0 ga tushadi;
  - insho va xulq bahosi: muddatdan keyin 7 kunda 0 ga tushadi;
  - davomat: 09:30 dan keyin 120 daqiqada 0 ga tushadi.
- Topshiriq faqat bosh koordinator tasdiqlagach ball oladi. «Vaqtida» koordinator javob yuborgan vaqtdan hisoblanadi.
- Bir necha sinfi bor koordinatorda sinf mezonlari sinflar bo‘yicha o‘rtacha olinadi (har sinf teng). Musobaqa ballari ham o‘rtacha olinadi, shuning uchun ko‘p sinfli koordinator ustun bo‘lib qolmaydi.
- Davrda qo‘llanmagan mezon hisobga kirmaydi va umumiy ball 100 ga keltiriladi. Masalan: musobaqa bo‘lmagan, 0-sinfda insho yo‘q.
- Bugungi kun tugamaguncha hisobga kirmaydi (davomat 09:30 dan, kunlik vazifalar topshirish muddatidan keyin kiradi).

**⚙️ Ball tizimi** — faqat bosh koordinator o‘zgartiradi.
- Har mezon bali va musobaqa o‘rinlari ballarini o‘zgartirish mumkin.
- Qoidalar ham sozlanadi: davomat muddati, baho muddati, kechikish chegaralari, o‘quvchilar kitob me’yori.
- «Sukut bo‘yicha» tugmasi boshlang‘ich qiymatlarga qaytaradi.
- O‘zgarish «O‘zgarishlar tarixi»ga yoziladi. Koordinatorlar ball tizimini faqat ko‘radi.

**🕒 Kechikishlar cheklisti** — 14-mezon uchun, faqat bosh koordinator to‘ldiradi.
- Har kuni har sinf uchun «✅ Yo‘q / ⏰ Bor» belgilanadi.
- «Qolganlarida — yo‘q» tugmasi qolgan sinflarni bir bosishda belgilaydi.
- Belgilanmagan kun reytingga ta’sir qilmaydi.

**Ko‘rinishi:** har koordinator kartochkasida 16 mezon bo‘yicha ball, ulush va izoh bor. Koordinator o‘z kartochkasida eng ko‘p ball yo‘qotgan mezonini va maslahatni ko‘radi. Excel hisobotida har mezon alohida ustunda.

### 📌 Topshiriqlar: javob va tasdiq
- Koordinator topshiriqqa javob yozib yuboradi («✅ Bajardim / javob berish»). Ba’zi topshiriqlar shunchaki javob yozish bilan bajariladi.
- Bosh koordinator javobni:
  - ✅ tasdiqlaydi;
  - ↩️ sababini yozib qaytaradi — koordinator tuzatib, qayta yuboradi;
  - kerak bo‘lsa, «bajardi» deb o‘zi belgilaydi (sanasi bilan) yoki bajarilmagan deb qaytaradi.
- Bosh koordinator topshiriqni keyin ham tahrirlaydi: matn, muddat, kimlarga berilgani. Har topshiriqda kim bajargani, javobi va holati ko‘rinadi.

### 👤 Bir vaqtda bosh koordinator va koordinator bo‘lganda
- «Koordinator» rejimida koordinator ko‘rinishi chiqadi. Topshiriqlar va majlislarda bosh koordinator vakolatlari yo‘q, o‘zingizga berilgan topshiriqni bajarib javob yuborasiz.
- Ehson, kitob sotib olish va haftalik kitoblar shu rejimda faqat o‘z sinfingiz bo‘yicha ochiladi.
- Koordinatorlarning tug‘ilgan kunlari faqat «Bosh koordinator» rejimida ko‘rinadi.

### Boshqa o‘zgarishlar
- **👩‍🏫 Ustozlar nima o‘qiyapti** («Kitob» bo‘limi):
  - ota-ona va o‘quvchilar bosh koordinator va koordinatorlarning qaysi kitobni qanchadan o‘qiyotganini ko‘radi — joriy kitoblar, bet va foiz, bugun va shu oy necha bet o‘qilgani, tugatilgan kitoblar;
  - bosh koordinatorda ham «Mening kitoblarim» bor.
- **💬 Murojaatlar:** bosh koordinatorda «🌐 Umumiy — hamma sinflar» rejimi qo‘shildi. Sinf kesimidan tashqari barcha taklif, shikoyat va savollar ko‘rinadi, sinf, tur va holat bo‘yicha saralanadi.
- **Kunlik vazifalar:** bosh koordinator o‘quvchining istalgan o‘tgan kunini o‘zgartira oladi. Koordinator — oxirgi 45 kunni.
- **Insho va xulq baholari:**
  - koordinator shu va o‘tgan hafta uchun qo‘yadi, oldingi haftalar 🔒 yopiq;
  - bosh koordinator istalgan haftani qo‘yadi va o‘zgartiradi;
  - har bahoning birinchi qo‘yilgan vaqti saqlanadi («vaqtida» mezoni uchun).
- **📚 Kitob sotib olish:**
  - «Hamma sinflarga ham qo‘shilsin» faqat bosh koordinatorda (o‘z rejimida);
  - har sinfda bolalarga berilgan kitoblar soni ko‘rinadi;
  - bosh koordinatorda yangi «📦 Sinflar bo‘yicha berilgan kitoblar» bo‘limi bor: har sinf (koordinatori bilan) — berilgan kitoblar soni, turlari, olgan bolalar, summa va qarz; «Kitoblar × sinflar» jadvali.
- **Bot xabarlari:**
  - topshiriq tasdiqlandi/qaytarildi (koordinatorga) va «tasdiqlash kutilmoqda» (bosh koordinatorga) — `COORD_MSG_ON` yoqilgach ishlaydi (matnlar tasdiqlanishi kerak);
  - ungacha hammasi ilovada ko‘rinadi.

**Texnik:**
- Yangi jadval: `late_marks`.
- `coord_task_users` jadvaliga yangi ustunlar: `approved_at`, `approved_by`, `review`, `rejected_at`.
- `weekly_grades` jadvaliga yangi ustunlar: `insho_at`, `xulq_at`.
- Avval «bajarildi» deb belgilangan topshiriqlar avtomatik tasdiqlangan hisoblanadi.

## Yangilanish: 🏆 Eng yaxshi sinf — 14 mezonli ball reytingi (1-bot)

**Qayerda:** «Maktab» → «Sinflar reytingi». Endi sukut bo‘yicha «🏅 Ball reytingi» ochiladi. Eski «📊 Foiz natijalari» ko‘rinishi ham saqlangan. Davrni tanlash mumkin: shu hafta, shu oy yoki o‘quv yili.

**Teng solishtirish:** hamma ko‘rsatkich o‘quvchilar soniga nisbatan olinadi — foiz, bola boshiga bet, 10 o‘quvchiga shikoyat, bola boshiga olimpiada. Shuning uchun kichik va katta sinflar teng solishtiriladi. Teng natijali sinflar bir xil o‘rinni oladi.

| № | Mezon | Ball |
|---|---|---|
| 1 | Kundalik vazifalar bajarilishi | 20 × foiz; + o‘rni uchun 5/4/3, o‘rtachadan yuqori qolganlarga 1 |
| 2 | Kitobxonlik (bola boshiga kunlik bet) | 1-, 2-, 3-o‘rin: 10/8/6; o‘rtachadan yuqori: 5; past bo‘lsa — nisbatan kamroq |
| 3 | Musobaqadagi o‘rni | 10/8/6, qatnashgan 3 |
| 4 | Musobaqada maktab o‘rtachasidan yuqori | 3 |
| 5 | Insho baholari | 1-, 2-, 3-o‘rin: 3/2/1; o‘rtachadan yuqori: +1 |
| 6 | Xulq baholari | 1-, 2-, 3-o‘rin: 3/2/1; o‘rtachadan yuqori: +1 |
| 7 | Kechikkan o‘quvchi yo‘qligi | 5 (kechikish bo‘lgan kunlar ulushiga qarab kamayadi) |
| 8 | Davomat | eng yaxshisi: 3; o‘rtachadan yuqori: 2 |
| 9 | Ota-onalar shikoyati kamligi (10 o‘quvchiga) | 5/4/3; o‘rtachadan kam bo‘lsa: 1 |
| 10 | Urush (janjal) bo‘lmagani | 10 |
| 11 | Olimpiadalarda qatnashish | eng ko‘p qatnashgan sinf: 10; qolganlari nisbatan |
| 12 | Koordinator masalalarni tez hal qilishi | 5 (24 soatgacha — to‘liq, 96 soatda — 0) |
| 13 | Qo‘shimcha ball | bosh koordinator beradi (minus ham bo‘lishi mumkin) |
| 14 | O‘sish (progress) — o‘tgan teng davrga nisbatan | eng ko‘p o‘sgan sinf: 10; qolganlari nisbatan |

12-mezonda murojaatlarga javob va ro‘yxat so‘rovlarini hal qilish vaqti hisoblanadi.

**Eng yuqori ball:** 104 + qo‘shimcha ball (sukut bo‘yicha qiymatlar bilan).

**Bosh koordinator vositalari** (reyting sahifasida)
- **⚙️ Ball tizimi:** har mezon ballari va o‘rin ballari, 12-mezon uchun soatlar o‘zgartiriladi. «Sukut bo‘yicha» tugmasi boshlang‘ich qiymatlarga qaytaradi.
- **🕒 Kechikishlar:** koordinatorlar reytingidagi o‘sha cheklistning o‘zi. Bir marta belgilanadi, ikkala reytingga ham ta’sir qiladi.
- **🥊 Urush holatlari:** sinf, sana va izoh yoziladi. Holat yozilgan sinf shu davrda 10-mezondan ball olmaydi.
- **➕ Qo‘shimcha ball:** sinf, ball va sababi yoziladi. Ball reytingda ko‘rinadi.
- **🏅 Olimpiadalar:** koordinatorlar yuborgan yozuvlarni tasdiqlash yoki sababi bilan rad etish.

**🏅 Olimpiadalar — koordinator uchun** («Vositalar» bo‘limida)
- Kiritiladi: olimpiada nomi, sana, bosqich (maktab, tuman, viloyat, respublika, xalqaro), natija va qatnashgan o‘quvchilar.
- Yozuv bosh koordinator tasdig‘iga boradi va faqat tasdiqlangani reytingga kiradi.
- Koordinator tasdiqlanmagan yozuvini o‘chira oladi.

**Ko‘rinish:** xodimlar har sinfda 14 mezon bo‘yicha ball va izohni ko‘radi. Ota-onalar faqat o‘rin va umumiy ballni ko‘radi; o‘z sinfi belgilanadi.

**Texnik:** yangi jadvallar `class_incidents`, `class_bonus`, `olympiads` avtomatik yaratiladi.

## «✅ E’tibor berdim» va rahbariyat kitoblari (2026-11-04)

**⚠️ E’tibor kerak — «✅ E’tibor berdim»**
- Koordinator sahifasidagi (Sinf) «E’tibor kerak» ro‘yxatida har bola yonida **✅ E’tibor berdim** tugmasi bor. Bosilganda nima qilingani qisqacha yoziladi (tayyor variantlar: «Ota-onasi bilan gaplashdim», «Bola kasal», «Safarda» va boshqalar).
- Belgilangan bola ro‘yxatda xira ko‘rinadi, izoh, kim belgilagani va vaqti yoziladi. **↩ bekor** bilan belgini olib tashlash mumkin.
- Belgilangan bola ertalabki eslatmaga va hisobotdagi «muammolar» soniga kirmaydi.
- Belgidan keyin bola yana 3 ish kuni yubormasa, belgi eskiradi va bola qaytadan ro‘yxatga tushadi. Yuborsa, ro‘yxatdan o‘zi chiqib ketadi.
- Bosh koordinator ham Hisobot → «E’tibor kerak bolalar» bo‘limida belgilay oladi; har sinfda nechtasiga e’tibor berilgani ko‘rinadi. Kuzatuvchilar faqat ko‘radi.
- Har belgilash va bekor qilish «Amallar tarixi»ga yoziladi.

**👩‍🏫 Ustozlar nima o‘qiyapti — rahbariyat ham**
- Kuzatuvchilar (masalan, direktor va direktor o‘rinbosari) uchun ham Kitob bo‘limida **📖 Mening kitoblarim** ochildi: javonga kitob qo‘shadi, betini yozadi.
- «Ustozlar nima o‘qiyapti» sahifasida ular kuzatuvchilar ro‘yxatida yozilgan lavozimi bilan ko‘rinadi (masalan, «Direktor», «Direktor o‘rinbosari»), bosh koordinatordan keyin.
- Rahbariyat kitobxonligi koordinatorlar reytingiga ta’sir qilmaydi.

**Texnik:** yangi jadval `attention_acks` avtomatik yaratiladi; yangi API `POST /api/attention/ack`.

## Ikki bot — bitta kitob javoni va bitta ish ro‘yxati (2026-11-04)

Ikkala botda ham bor odam uchun (oila botida `FAMILY_IDS` ro‘yxatida turgan va maktab botida bosh koordinator, kuzatuvchi yoki koordinator bo‘lgan) ma’lumot bir joyda — oila botining bazasida — saqlanadi. Ikkala bot ham shu bitta manbani ko‘rsatadi va yozadi. Oila boti ulanmagan bo‘lsa (`FAMILY_BOT_TOKEN` yo‘q) hammasi avvalgidek ishlaydi.

**📝 Ish rejalari**
- Maktabdagi «Rejalarim» va oila botidagi «Ish» endi bitta ro‘yxat.
- Har ishda belgi bor: 🏫 maktab yoki 🏠 oila. Maktab ilovasidan qo‘shilgani sukut bo‘yicha 🏫, oila ilovasidan qo‘shilgani 🏠. Belgini ish formasida o‘zgartirish mumkin.
- Ikkala ilovada ham tepada «Hammasi · 🏫 Maktab · 🏠 Oila» filtri bor.
- Fokus vaqti, kundalik va haftalik sharh ham umumiy.
- 🏫 ishlar uchun maktab boti avvalgidek 1 kun va 1 soat qolganda eslatadi, «☑️ Bajarildi deb belgilash» tugmasi bilan.
- Maktabdagi eski rejalar (fokus, kundalik va sharhlari bilan) birinchi ochilganda bir marta 🏫 belgisi bilan ko‘chiriladi. Maktab bazasidagi asli zaxira bo‘lib qoladi.

**📖 Kitob javoni**
- Maktabdagi «Mening kitoblarim» oila botidagi javonning o‘zini ko‘rsatadi. «Qaysi betga yetdim», boshlash, tugatish, xulosa, baho va iqtiboslar ikkala botda bir xil.
- Kuniga 20 bet, «Ustozlar nima o‘qiyapti» va kitobxonlik bali shu javondan hisoblanadi.
- **🔒 Shaxsiy** belgisi: kitob nomi «Ustozlar nima o‘qiyapti»da «🔒 Shaxsiy kitob» bo‘lib ko‘rinadi, betlari esa me’yor va reytingga kiradi. Belgi ikkala ilovadagi kitob formasida bor.
- Maktabdagi eski javon birinchi ochilganda bir marta ko‘chiriladi; oila javonida bor kitoblar takrorlanmaydi.

**Texnik**
- Oila bazasiga yangi ustunlar avtomatik qo‘shiladi: `work_tasks.scope`, `books.private`.
- Maktab API: `/api/todos*` (bog‘langan odam uchun oila bazasiga yo‘naltiriladi), `GET|POST /api/my/fbook`.
- Ko‘chirish belgilari maktab `settings` jadvalida turadi: `fam_todos:<id>`, `fam_merged:<id>`.

## Haftalik kitoblar ↔ Kitob sotib olish, hammasi «Kitob» bo‘limida (2026-11-04)

**Avtomatik hosil bo‘lishi**
- «📅 Haftalik kitoblar» formasida **«🛒 Kitob sotib olish»da ham avtomatik hosil bo‘lsin** belgisi bor. Belgilansa, kitob narxi so‘raladi. Kitob boshlanadigan haftaning oyi uchun shu sinf(lar)ning sotuv ro‘yxatiga qo‘shiladi; «Butun maktab» tanlansa — hamma sinflarga. O‘sha oyda bu kitob bor sinf o‘tkazib yuboriladi.
- «🛒 Kitob sotib olish» formasida **«📅 Haftalik kitoblar»da ham avtomatik hosil bo‘lsin** belgisi bor. Belgilansa, boshlanadigan hafta, necha hafta va betlar soni so‘raladi. Hamma sinfga qo‘shilgan kitob butun maktab rejasiga tushadi. O‘sha haftalarda rejada boshqa kitob bo‘lsa, ustiga yozilmaydi va bu haqda xabar chiqadi.
- Belgi bir marta qo‘yilsa, keyingi safar ham qo‘yilgan holda ochiladi.

**Hammasi «Kitob» bo‘limida**
- «🛒 Kitob sotib olish» Maktab va Vositalar bo‘limlaridan «Kitob» bo‘limiga ko‘chdi (koordinator va bosh koordinatorga ko‘rinadi, ota-onalarga ko‘rinmaydi).
- «📖 Mening kitoblarim» endi faqat «Kitob» bo‘limida (Ish bo‘limidan olindi).
- «📚 Kitobxonlik» statistikasi Maktab bo‘limidan olindi — «Kitob» bo‘limidagi «Kitobxonlik statistikasi»da.
- «Kitob» bo‘limida: Haftalik kitoblar, Tavsiya etilgan kitoblar, Ustozlar nima o‘qiyapti, Kitob tavsiya qilish, Kitob testlari, Kitobxonlik statistikasi, Eng ko‘p kitob tugatganlar, Mening kitoblarim, Kitob sotib olish, Kitob nomlarini tartiblash.

**Texnik:** API `POST /api/weekbooks` {…, to_kb, kb_price}; `POST /api/kb/books` {…, to_wb, wb_week, wb_weeks, pages}.

## 📥 Bosh koordinatorni kutib turgan ishlar (2026-11-04)

**Nimalar sanaladi:** koordinator «Bajardim» degan, lekin hali tasdiqlanmagan topshiriqlar; tasdiqlanmagan olimpiadalar; bugungi kechikishlar cheklistida belgilanmagan sinflar (dam olish kunlari hisobga olinmaydi); javobsiz murojaatlar; yangi sinf so‘rovlari.

**1. Raqamlar.**
- Pastki menyudagi «Maktab» tugmasida hammasining yig‘indisi qizil raqam bilan ko‘rinadi.
- Bo‘limlar ustida ham raqam bor: «Topshiriqlar», «Sinflar reytingi» va «Olimpiadalar» (olimpiada uchun), «Murojaatlar», «Sinflar».
- Faqat bosh koordinatorning o‘z rejimida ko‘rinadi.

**2. «📥 Sizni kutmoqda» kartasi** (Maktab sahifasining tepasida).
- Har bir topshiriq va olimpiada yonida **✅ Tasdiqlash** va **↩️ Rad etish** tugmalari bor.
  - Tasdiqlashda izoh yozish ixtiyoriy.
  - Rad etishda sabab majburiy; koordinator uni topshiriqda ko‘radi.
- 2 kundan ko‘p kutgan narsa qizil bilan yoziladi.
- Kechikishlar uchun «Belgilash» tugmasi cheklistni ochadi; murojaatlar va sinflar uchun «Ochish» tugmasi bor.
- Hammasi bajarilsa, «✅ Sizni kutib turgan ish yo‘q» yoziladi.

**3. Bot eslatmasi.**
- Kuniga bir marta, tanlangan soatda (sukut bo‘yicha 16:00) keladi.
- Faqat kutib turgan narsa bo‘lsa yuboriladi.
- Kartadagi «o‘zgartirish» orqali yoqiladi yoki o‘chiriladi va soati o‘zgartiriladi.

Xabar ko‘rinishi:

> 📥 **Sizni kutmoqda**
>
> ⏳ 3 ta topshiriq tasdiq kutyapti (eng eskisi 2 kun)
> 🏅 2 ta olimpiada tasdiqlanmagan
> 🕒 Bugungi kechikishlar belgilanmagan
> 💬 1 ta murojaatga javob berilmagan
> 🏫 1 ta yangi sinf tasdiq kutyapti

**Texnik:** `GET /api/pending`, `POST /api/pending` {on, time}; `/api/me` → `pending` (sonlar). Sozlama `settings` jadvalida (`pending_remind`).

## Haftalik baholar — «Vositalar» bo‘limida (2026-11-04)
- Koordinatorning «Haftalik baholar» (insho va xulq) tugmasi Sinf sahifasidan «🧰 Vositalar» bo‘limiga plitka sifatida ko‘chdi. Orqaga tugmasi Vositalarga qaytaradi.
- Vositalar bo‘limi bo‘lmagan (pastki menyuda yo‘q) holatda tugma avvalgidek Sinf sahifasida qoladi.
- Haftalik baholar sahifasida tepadagi sarlavha, izoh va hafta tanlagich endi qotib turmaydi — ro‘yxat bilan birga suriladi.
- Istalgan joyda matn yoki raqam kiritilayotganda (klaviatura ochiq) pastki menyu vaqtincha yashiriladi — kiritish joyi kattaroq bo‘ladi.

## 🔤 Ikki alifbo: hozirgi va yangi (2026-11-04)
- Profil bo‘limida «🔤 Alifbo» tanlovi bor: **Hozirgi · O‘ G‘ Sh Ch** yoki **Yangi · Ö Ğ Ş Ç** (2027-yil 22-apreldan kuchga kiradigan O‘RQ-1184-son qonun bo‘yicha).
- «Yangi» tanlansa, ilovadagi hamma yozuv — tugmalar, izohlar, ismlar, kitob nomlari, xabarnomalar — ekranda yangi alifboda ko‘rsatiladi: o‘→ö, g‘→ğ, sh→ş, ch→ç (bosh harflar ham).
- Bazadagi ma’lumot o‘zgarmaydi; kiritilayotgan matn qanday yozilsa, shunday saqlanadi. Bot xabarlari va Excel/Word fayllar avvalgidek.
- Tanlov shu telefonda saqlanadi; almashtirilganda ilova qayta yuklanadi. Logotip (YUKSΛLISH) o‘zgarmaydi.

## Reyting: «o‘rtachadan yuqori» ballari ulushli (2026-11-04)
- Sinflar reytingida maktab o‘rtachasiga bog‘liq ballar (kundalik vazifalar — 4-o‘rindan keyingilar, musobaqada o‘rtachadan yuqori, insho, xulq, davomat, shikoyat kamligi — 4-o‘rindan keyingilar) endi:
  - o‘rtacha va undan yuqori — **to‘liq ball** (avvalgidek);
  - o‘rtachadan past — **natijasiga qarab ulush**: ball × (sinf natijasi / maktab o‘rtachasi). Masalan, o‘rtacha 80%, sinf 60% — ballning 3/4 qismi;
  - shikoyatlarda (kam — yaxshi): ball × (o‘rtacha / sinfdagi soni);
  - hech qachon va’da qilingan to‘liq balldan oshmaydi.
- Koordinatorlar reytingidagi shunday mezonlar («Sinf maktab o‘rtachasidan yuqori», «Musobaqada maktab o‘rtachasidan yuqori») avvaldan shu tartibda edi.

## Yangi alifbo — ma’lumot tomoni (2026-11-04)
- Kitob nomlarini solishtirishda (takrorni tekshirish, «Kitob nomlarini tartiblash», haftalik kitoblar, kitob sotuvi, statistika) Ö=O‘, Ğ=G‘, Ş=Sh, Ç=Ch bir xil tanilad. «Ötkan kunlar» va «O‘tkan kunlar» — bitta kitob. Ikkala botda ham.
- O‘quvchilar ro‘yxatida takror ismni tekshirishda ham shunday.
- Ilovadagi qidiruv maydonlari (o‘quvchilar, kitoblar, rejalar, oila botidagi kontaktlar, retseptlar) ham ikkala yozuvni bir xil topadi.
- Oila boti ilovasida ham alifbo tanlovi: ⚙️ Sozlamalar → 🔤 Alifbo.

## 📥 «Sizni kutmoqda» — kengaytirildi (2026-11-04)
- **Bosh koordinator kartasiga 3 band qo‘shildi:** ⚠️ koordinator 2+ ish kunidan beri «E’tibor berdim» demagan bolalar; 📝 juma–yakshanba kunlari shu haftalik Word hisobot hali yuklab olinmagan bo‘lsa; 📅 payshanbadan keyingi haftaga butun maktab bo‘yicha haftalik kitob belgilanmagan bo‘lsa.
- **Koordinator kartasi (Sinf sahifasi tepasida):** bajarilmagan topshiriqlar (muddati o‘tganlari qizil), javobsiz murojaatlar, har sinf bo‘yicha: bugungi davomat kiritilmagan, o‘tgan haftaning baholari qo‘yilmagan, qo‘shilish so‘rovlari, «E’tibor kerak» belgilanmagan. Har birida to‘g‘ri o‘sha joyga olib boradigan tugma.
- Bot eslatmasidagi yangi 3 qator (`PEND_EXTRA_MSG`) va ikki botdan bitta ertalabki xulosa (`DIGEST_ON`) — matnlar tasdiqlangach yoqiladi.

## 🆕 «Nima yangi?» va 🛠 Xatolar jurnali (2026-11-04)
**🆕 Nima yangi?**
- Yangilanishdan keyin ilova birinchi ochilganda qisqa oyna chiqadi: shu rolga tegishli yangiliklar (koordinator, bosh koordinator, ota-ona — har biriga o‘zinikilar). Bir marta ko‘rsatiladi.
- Profil → «🆕 Nima yangi?» orqali istalgan payt qayta ko‘rish mumkin.
- Yangi foydalanuvchiga (birinchi kirish yo‘riqnomasi ko‘rsatilayotganda) chiqmaydi.
- Yangi yangilik qo‘shish: index.html dagi `NEWS` ro‘yxatining boshiga yangi sana bilan yozuv qo‘shiladi.

**🛠 Xatolar jurnali**
- Botdagi har bir texnik xato (maktab va oila boti) yozib boriladi va bazada 14 kun saqlanadi (server qayta ishga tushsa ham yo‘qolmaydi).
- Maktab → Sozlamalar → «🛠 Xatolar jurnali»: oxirgi 7 kun, kunlar bo‘yicha, bir xil xatolar birlashtirilgan (necha marta, oxirgi vaqti, qaysi botda).
- Har kuni 08:00 da kechagi xatolar haqida botga qisqa xabar — matni tasdiqlangach yoqiladi (`ERR_REPORT_ON`). Xato bo‘lmagan kunlari xabar kelmaydi.

**Ilovani siqish (minify) — qilinmadi:** server ilovani allaqachon gzip bilan siqib yuboradi; qo‘shimcha siqish telefonga yuklanadigan hajmni atigi ~6% (242 KB → 227 KB) kamaytiradi, ilova esa keyingi safarlardan telefon xotirasidan ochiladi. Foydasi kichik, xato chiqarish xavfi bor — shuning uchun qoldirildi.

## ✏️ Kitob nomlarini tartiblash — tuzatishlar (2026-11-04)
- Sahifaning tepa qismi endi qotib turmaydi — ro‘yxat bilan birga suriladi (telefonda tahrirlash qulay).
- **Tavsiya ro‘yxatidagi kitob nomini ham o‘zgartirish mumkin:** «⭐ tavsiya ro‘yxatidagi shakl» belgili kartada to‘g‘ri nomni o‘zgartirib «Birlashtirish» bosilsa — o‘quvchilar javonidagi yozuvlar bilan birga tavsiya ro‘yxatidagi (Ustoz, maktab, jamoa) nom ham yangilanadi, eski shakl eslab qolinadi.
- Ilova yangi alifboda ochilgan bo‘lsa ham, bu sahifada yozuvlar bazadagidek ko‘rsatiladi — qaysi yozuv nimasi bilan farq qilishi aniq ko‘rinadi. Nostandart tutuq belgilari (' ʻ ` ´) qizil bilan ajratiladi.
- Kitob nomi yoki muallif yangi alifboda (Ö, Ğ, Ş, Ç) yozilsa — bazada hozirgi alifboda (O‘, G‘, Sh, Ch) saqlanadi; ilovada har kim o‘zi tanlagan alifboda ko‘radi. Ikkala botda ham.
- **«✖ Har xil kitoblar»:** bot o‘xshash deb taklif qilgan nomlar aslida boshqa-boshqa kitob bo‘lsa (masalan, bir turkumning «… FOROBIY», «… TOMARIS» jildlari), bosh koordinator kartadagi belgilangan nomlarni «har xil» deb belgilaydi. Shundan keyin bot ularni hech qayerda (katalog, statistika, takror tekshiruvi) bitta kitob deb hisoblamaydi va bu sahifada taklif qilmaydi. Sahifa pastida «Har xil deb belgilanganlar» ro‘yxati va «↩ Qaytarish» tugmasi bor.

## Pastdan chiqadigan oynalar — suriladi (2026-11-04)
- Barcha pastdan chiqadigan oynalarda (kitob tavsiya qilish, «Men ham tavsiya qilaman» va boshqalar) matn ko‘p bo‘lsa yoki klaviatura ochilsa, maydonlar endi bir-birining ustiga chiqmaydi — oyna suriladi.
- Yozish uchun maydon bosilganda, u avtomatik ko‘rinadigan joyga suriladi (klaviatura ostida qolmaydi).
- **✏️ Nomni alohida tahrirlash (2026-11-05):** «Kitob nomlarini tartiblash» sahifasida har bir yozuv yonida va «Har xil deb belgilanganlar» ro‘yxatida ✏️ tugmasi bor. Bosilsa — faqat shu nom o‘zgaradi, boshqa kitoblar bilan birlashtirilmaydi: bazadagi shu nomli barcha yozuvlar (o‘quvchilar javoni, ota-onalar tavsiyasi, kitob testlari) yangilanadi, eski shakl eslab qolinadi (keyin kim shunday yozsa — bot o‘zi to‘g‘rilaydi), «har xil» belgisi yangi nom bilan saqlanadi.

## 👁 Boshqa sinf o‘quvchisi kartasi — faqat ko‘rish (2026-11-05)
- Koordinator endi boshqa sinf o‘quvchisining kartasini ham ochadi: Maktab → «O‘quvchilar reytingi» (ro‘yxatdagi ismni bosish) va «Vazifalar bo‘yicha» → o‘quvchilar.
- Kartada: natijalar, so‘nggi 14 kun, davomat, kitoblar, yutuqlar, baholar. Tepasida «👁 Boshqa sinf o‘quvchisi — faqat ko‘rish» yozuvi.
- Tahrirlab bo‘lmaydi: «Bugungi kunni tuzatish» tugmasi yo‘q, kunlarni bosib tuzatish ochilmaydi, kitobni tasdiqlash yo‘q (server ham ruxsat bermaydi).
- Ota-onaning shu sinf koordinatoriga yozgan murojaatlari va tuzatishlar tarixi boshqa sinf koordinatoriga ko‘rsatilmaydi.

## 🗓 Haftalik kitoblar — oylik reja, har sinf koordinatori (2026-11-05)
- Haftalik kitoblarni endi **bosh koordinator belgilamaydi** — har sinf koordinatori o‘z sinfi uchun kiritadi. «Butun maktab» rejasi yangi kiritilmaydi (avval kiritilganlari ko‘rinishda qoladi).
- **Oy haftalari:** dushanbasi shu oyga tushadigan haftalar (oyda 4 yoki 5 hafta). Har haftaga bitta kitob. Bitta kitob **1 yoki 2 hafta** o‘qiladi — shuning uchun oyda 4 ta, 3 ta yoki 2 ta kitob bo‘lishi mumkin.
- **Koordinator sahifasi** (Kitob → Haftalik kitoblar): tepada shu oy va keyingi oyning «🗓 Oylik reja» kartalari — har hafta qaysi kitob, bo‘sh haftada «＋ Kitob» tugmasi (hafta o‘zi tanlanadi). To‘liq bo‘lsa — «✅ N ta kitob · N hafta», bo‘lmasa — «3/4 hafta» (qizil).
- **Bosh koordinator sahifasi:** «🗓 Oylik rejalar» — rejani to‘liq kiritmagan sinflar ro‘yxati (bosilsa — o‘sha sinf rejasi ochiladi).
- **Eslatish:**
  - Ilovada: koordinatorning «📥 Sizni kutmoqda» kartasida «📅 Haftalik kitoblar: Dekabr 0/4 hafta kiritilgan»; bosh koordinatorda — «📅 N ta sinf oylik kitob rejasini to‘liq kiritmagan». Oyning 20-sanasidan keyingi oy rejasi ham so‘raladi.
  - Bot xabari (koordinatorga): 20 va 25-sanalarda — keyingi oy rejasi to‘liq bo‘lmasa; oy boshlangach ham kiritilmagan bo‘lsa — 1, 3, 5 … 15-sanalarda qayta. Soat 10:00 dan. Matni tasdiqlangach yoqiladi (`WB_REMIND_ON`).

## Kechikishlar va topshiriqlar guruhda (2026-11-05)
- **Kechikishlar:** belgilanmagan sinf — «kechikkan o‘quvchi yo‘q» deb hisoblanadi (reytinglarda avvaldan shunday edi). Endi «📥 Sizni kutmoqda»da va bot eslatmasida «Bugungi kechikishlar belgilanmagan» chiqmaydi. Cheklistda faqat kechikkan bo‘lgan sinfni «Bor» deb belgilash kifoya.
- **Topshiriq yuklashda:** «📣 Koordinatorlar guruhida ham e’lon qilinsin» belgisi (sukut bo‘yicha belgilangan). Olib tashlansa — faqat koordinatorlarga shaxsan boradi.
- **Mavjud topshiriqda:** «📣 Guruhda eslatish» tugmasi — koordinatorlar guruhida hali bajarmaganlarni belgilab (ism-havola bilan) eslatma: «🔔 Eslatma: topshiriq … Hali bajarmaganlar: …». Shaxsiy xabar yubormaydi («⚠️ Ogohlantirish» — shaxsan va guruhga).
- Guruh xabarlari ham boshqa koordinator xabarlari kabi matnlar tasdiqlangach yuboriladi (`COORD_MSG_ON`).

## Infratuzilma: indekslar va zaxira sinovi (2026-11-05)
- Bazaga 21 ta indeks qo‘shildi (sinf, kun, ota-ona, kitob, davomat, baho, murojaat, audit va boshqalar bo‘yicha). Bot ishga tushganda o‘zi yaratadi (`DB_INDEXES`), ikkala bazada ham; ma’lumotga tegmaydi.
- Zaxiradan tiklash sinovdan o‘tkazildi (`test_restore_school`): to‘liq baza zaxiraga olinib, hamma jadval o‘chirilib, `python bot.py restore zaxira.json.gz` bilan tiklandi — barcha 71 jadvalda yozuvlar soni teng, tiklangandan keyin yangi yozuvlar (id ketma-ketligi) ishlaydi. SQLite va Postgres ikkalasida.

## Bot xabarlari yoqildi (2026-11-05)
Bosh koordinator 15 ta xabar matnini tasdiqladi — endi hammasi yuboriladi:
- **Koordinatorga shaxsan:** yangi topshiriq (+ takrorlanadigani), muddatga 30 daqiqa qolganda, ogohlantirish, tasdiqlandi, qaytarildi (sababi bilan), majlis (+ 30 daqiqa oldin, bekor qilinsa), oylik kitob rejasi eslatmasi (20, 25-sanalar; kiritilmasa 1, 3, 5…15).
- **Koordinatorlar guruhiga:** yangi topshiriq e’loni, «Guruhda eslatish», ogohlantirish, majlis e’loni.
- **Bosh koordinatorga:** «Tasdiqlash kutilmoqda» (koordinator «Bajardim» deganda), 16:00 «Sizni kutmoqda» (e’tibor, Word hisobot, kitob rejalari qatorlari bilan), ertalabki umumiy xulosa (oila botida, «🏫 Maktab» qismi), 08:00 xatolar hisoboti.
- Kodda: `COORD_MSG_ON`, `PEND_EXTRA_MSG`, `DIGEST_ON`, `ERR_REPORT_ON`, `WB_REMIND_ON` = True. Birortasini vaqtincha o‘chirish kerak bo‘lsa — False.

## 🏠 ↔ 🏫 Ikki ilova orasida tez o‘tish (2026-11-05)
- Ikkala botda ham bor odamga (oila botida `FAMILY_IDS`da, maktab botida xodim): maktab ilovasining tepasida «🏠 Oila ›» tugmasi (Profilda ham), oila ilovasining tepasida «🏫» tugmasi. Bosilganda ikkinchi ilova ochiladi; Telegramning «orqaga» tugmasi avvalgisiga qaytaradi.
- Ikkala ilovada «📲 Telefon ekraniga belgi» bor (maktab: Sinf/Maktab sahifasi pastida; oila: ⚙️ Sozlamalar) — ikkita alohida ikonka qilib qo‘yish mumkin.
- Bot username’lari ishga tushganda o‘zi aniqlanadi (`get_me`), sozlama kerak emas.

## 💬 Koordinatorlar guruhi — mavzular (2026-11-05)
**Sozlash (bir marta, bosh koordinator):** koordinatorlar guruhi sozlamalarida «Mavzular» (Topics) ni yoqing; botga admin huquqlarida «Mavzularni boshqarish» bering. Keyin ilovada Maktab → Topshiriqlar → «Doimiy mavzularni yaratish» (yoki «Tekshirish»). Bot 4 ta doimiy mavzu ochadi: 🗓 Majlislar, 📣 E’lonlar, 💬 Umumiy, 📚 Kitoblar.

**Keyin o‘zi ishlaydi:**
- Har yangi topshiriq uchun bot guruhda **«📌 {topshiriq nomi}»** mavzusini yaratadi va e’lonni o‘sha yerga yozadi. Ogohlantirish va «Guruhda eslatish» ham o‘sha mavzuga boradi. Takrorlanadigan topshiriqning har keyingisi — yangi mavzu.
- Majlis e’loni, 30 daqiqa oldin eslatma va bekor qilish — «🗓 Majlislar» mavzusiga.
- Ilovada har topshiriq kartasida **«💬 Muhokama (N) ›»** tugmasi — bosilsa Telegramda aynan shu mavzu ochiladi (bosh koordinator va koordinatorda ham). Majlislar sahifasida — «Majlislar muhokamasi».
- Guruhdagi odamlar yozgan xabarlar (matn; rasm/ovoz/fayl — belgisi bilan) ilovada topshiriq kartasida ko‘rinadi: oxirgi 3 xabar va jami soni. Oxirgi 2000 xabar saqlanadi (`coord_chat`).
- Mavzular yoqilmagan yoki botda huquq bo‘lmasa — hammasi avvalgidek guruhning umumiy qismiga boradi; ilovada «Guruhda mavzular yoqilmagan» ko‘rsatmasi chiqadi.
- Havola t.me/c/… ko‘rinishida — faqat superguruh (Telegram’da mavzular yoqilgan guruh baribir superguruh bo‘ladi).

## 🏁 Choraklar (2026-11-05)
**Chegaralar o‘zi hisoblanadi — sana oldindan kiritish shart emas.** O‘quv yili (1-sentabr – 30-iyun) ichidagi **5 kun va undan uzun** dam olish davri (Sozlamalar → Dam olish kunlari) — chorak oralig‘i:
1-chorak — 1-sentabrdan birinchi ta’tilgacha; 2-chorak — ta’tildan keyingi ta’tilgacha; … 4-chorak — oxirgi ta’tildan 30-iyungacha. 1 kunlik bayramlar chorakni bo‘lmaydi.
- Ta’til kiritilmagan bo‘lsa — joriy chorak «ochiq» (tugash sanasi yo‘q), reytinglar bugungacha hisoblanadi. Chorak 7 haftadan oshsa — «📥 Sizni kutmoqda»da «🏁 Chorak: tugash sanasi kiritilmagan — Sozlamalar → Dam olish kunlariga ta’tilni yozing» qatori (16:00 eslatmasiga ham kiradi).
- **Sozlamalar → 🏁 Choraklar:** 4 chorak, har birining oralig‘i, holati (davom etmoqda / yakunlandi / hali boshlanmagan), qaysi ta’tildan hisoblangani. Bosh koordinator «O‘zgartirish» bilan sanani qo‘lda belgilaydi (bo‘sh qoldirilgan sana ta’tildan olinadi), «Ta’tildan hisoblash» — qo‘lda kiritilganini bekor qiladi. Audit: `quarters_edit`.
- **Davr sifatida hamma joyda:** Maktab (Kunlik · Haftalik · Oylik · Umumiy) ostida, Sinflar reytingi, Koordinatorlar reytingi, Hisobot (Umumiy Excel, Davomat, Kitobxonlik, Murojaatlar), ota-onaning Kitobxonlik hisobotida — boshlangan choraklar chip bo‘lib chiqadi: «⏳ 1-chorak» (davom etmoqda) / «🏁 1-chorak» (yakunlangan). «📅 Istalgan davr…» oynasida ham chorak tezkor tanlovi bor. API: `period=q1..q4` yoki `q` (joriy).
- Koordinatorlar reytingida chorak uchun o‘sish — oldingi chorakka nisbatan.
- **Maktab → 🏁 Chorak yakuni** (xodimlar va ota-onalar): chorak tanlovi; 🏆 eng yaxshi 5 sinf (ball), 🥇 maktabning eng yaxshi o‘ntaligi (o‘z farzandi ajratilgan), 📚 eng ko‘p o‘qigan 5 nafar, 👔 eng yaxshi 3 koordinator (faqat xodimlarga), 🏅 har sinfning eng yaxshi uchtasi. Bosh koordinatorda «📥 Excel» — maktab reytinglari + koordinatorlar + kitobxonlik, chorak davri uchun, bot chatiga.
- Excel «Maktab reytinglari» varag‘i endi istalgan davr oralig‘i va chorak uchun ham tuziladi.
- **Chorak yakuni bot xabarlari** (`QEND_MSG_ON = False` — matnlar tasdiqlangach yoqiladi): chorak tugagan kundan keyingi kun 10:00 dan keyin bir marta — bosh koordinatorga yakun (eng yaxshi sinflar, koordinator, o‘quvchi, kitobxon), har sinf guruhiga tabrik (sinf o‘rni, bali, eng yaxshi 3 o‘quvchi).
- Ilova dizayni: `--line` rangi aniqlanmagan ekan (11 joyda chegaralar ko‘rinmas edi) — tuzatildi.

## ⏱ Topshiriq «pleyeri» va ☀️ uyg‘onish bali (2026-11-05)
**Topshiriq pleyeri (ilovada):** Topshiriqlar bo‘limida har ochiq topshiriq kartasida jadvaldagi dars chizig‘i kabi vaqt chizig‘i — yaratilgandan muddatgacha o‘tgan vaqt («vaqtning 71% o‘tdi · 1 kun 6 soat qoldi»), har 30 soniyada yangilanadi. Rangi: yashil → 60% dan sariq → 85% dan qizil; muddat o‘tsa — «⏰ Muddat o‘tdi». Koordinatorda ham, bosh koordinatorda ham (bosh koordinatorda ostida «✅ 1/3 bajardi» bajarilish chizig‘i).
**Guruhda (koordinatorlar guruhi):** topshiriq e’loni xabari endi saqlanadi (`coord_tasks.live_msg`) va `CT_LIVE_ON = True` bo‘lsa bot o‘sha xabarni tahrirlab turadi: `▰▰▰▰▱▱▱▱▱▱ 40% · 2 kun 3 soat qoldi`, `✅ Bajardi 3/7: …`, `⏳ Kutilmoqda: …`; muddat tugasa — «⏰ Muddat tugadi · ✅ 5/7 bajardi, ❌ Bajarmagan: …»; hamma bajarsa — «🎉 Hammasi bajardi». Tahrir faqat holat o‘zgarganda: 2 kundan ko‘p qolganda kuniga bir, 48 soatdan kam qolganda soatiga bir, oxirgi soatda har 5 daqiqada, kimdir «Bajardim» deganda darhol. Hozircha `CT_LIVE_ON = False` — matn tasdiqlangach yoqiladi (bayroq o‘chiq bo‘lsa guruhga avvalgi tasdiqlangan e’lon matni boradi).
**☀️ Uyg‘onish bali:** ota-ona uyg‘onish vaqtini yozadi — vaqt yozilmaguncha vazifa bajarilmagan (kitob vazifasi kabi). Quyosh chiqishi maktab shahri bo‘yicha har kuni o‘zi hisoblanadi (NOAA formulasi, ±2 daqiqa; Sozlamalar → «☀️ Quyosh chiqishi» — 21 shahar, sukut bo‘yicha Toshkent). Quyoshdan oldin — to‘liq ball; keyin har 30 daqiqa — chorak ball kam: 0–30 daqiqa — ¾, 30–60 — ½, 60–90 — ¼, undan kech — 0. Ilovada vaqt yozilganda izoh chiqadi: «☀️ Bugun quyosh 6:59 da chiqadi (Toshkent) · quyoshdan 31 daqiqa keyin — yarim ball».
- Bal hamma hisobda ishlaydi: kunlik natija xabari («Natija: 7.5/8»), sinf va maktab reytinglari, o‘quvchi kartasi, oylik kalendar («to‘liq kun» — uyg‘onish ham to‘liq bo‘lsa), vazifa statistikasi. Eski yozuvlar (vaqtsiz belgilangan) avvalgidek to‘liq ball.
- Kodda: `UZ_GEO`, `sunrise_minutes`, `wake_credit`, `tasks_scored` (hisob uchun ro‘yxat; bazadagi yozuv o‘zgarmaydi), `WAKE_STEP_MIN = 30`; API `/api/sunrise` (GET hamma, POST bosh koordinator), `/api/me` → `sunrise`, `sunrise_city`, `wake_step`. Audit: `geo_edit`.

## 🌸 Oila boti: uzrli kunlarni har kim o‘ziga kiritadi (2026-11-05)
- Ruhiyat → «🌸 Uzrli kunlar» tugmasi endi har bir a’zoda bor (o‘z sahifasida). Oddiy a’zo faqat **o‘ziga** kiritadi va o‘zinikini o‘chiradi; Menejer avvalgidek hammaga kiritadi va hammasini ko‘radi.
- Boshqaga kiritish yoki boshqaning yozuvini o‘chirish — rad etiladi (403). Ko‘rinish o‘zgarmadi: uzrli kunlarni faqat egasi va Menejer ko‘radi.

## 📦 requirements.txt: reportlab qo‘shildi (2026-11-05)
- Oila botidagi «📕 Yil yakuni» PDF hisoboti `reportlab` kutubxonasini ishlatadi, lekin u `requirements.txt` da yo‘q edi — Render’da bu hisobot xato berardi. Qo‘shildi: `reportlab>=4.0`.
- `oila_main.py` — oila botini maktab botisiz, alohida servisda ishga tushirish uchun (boshqa oilaga nusxa berishda). Sizning servisingiz uchun kerak emas: u `bot.py` orqali ishlaydi.

## 📥 «Sizni kutmoqda» raqami va amaldan keyin joyda qolish (2026-11-05)
- **Raqam:** ma’lumot qatorlari — «📅 Oylik kitob rejalari», «⚠️ E’tibor kerak bolalar», «🏁 Chorak» — endi raqamda **1 tadan** sanaladi (avval 23 ta sinf = 23 edi). Bu ishlarni koordinatorlar qiladi, bosh koordinator faqat kuzatadi.
- **«Ko‘rish» / «Ochish» bosilsa** — o‘sha qator shu kun raqamdan chiqadi (kartada xira bo‘lib, «👁 Ko‘rildi» yozuvi bilan qoladi) va 16:00 eslatmasiga ham kirmaydi. Ertaga hali bajarilmagan bo‘lsa — yana sanaladi. API: `POST /api/pending {seen: "wbk"|"attn"|"qnag"}`, javobda `seen`.
- Tasdiqlash kutayotgan topshiriq, olimpiada, murojaat va yangi sinflar avvalgidek har biri alohida sanaladi — ular bosh koordinatorning o‘z ishi.
- **Joyda qolish:** biror amal (tasdiqlash, belgilash, «bajarildi», saqlash, o‘chirish) dan keyin sahifa yangilansa, ekran tepaga sakramaydi va ochiq bo‘limlar yopilmaydi — o‘sha joyda qolasiz. Boshqa bo‘limga o‘tilsa yoki o‘zingiz aylantirsangiz — darhol odatdagidek. Hamma bo‘limlarga birdaniga ishlaydi (`holdView`/`keepView` — `api()` ichida).

## 📅 Haftalik kitoblar → oylik ro‘yxat (2026-11-05)
- Endi **hafta tartibi yo‘q**: koordinator har oy uchun shu oyda o‘qiladigan kitoblarni kiritadi — **4 ta yoki undan kam**. «1-hafta aynan shu kitob» degan joy olib tashlandi.
- Har kitobga «taxminan necha hafta o‘qiladi» (1–4, ixtiyoriy) — faqat «kuniga ~N bet» hisoblash uchun. 3–4 haftalik katta kitoblar ham bemalol.
- Bir oyda 4 tadan ortiq yoki bir kitobni ikki marta kiritib bo‘lmaydi (aniq xabar chiqadi). Tahrirlashda oyni o‘zgartirsa — yangi oyning chegarasi tekshiriladi.
- Oy kartasida: «🗓 Noyabr 2026 ✅ 3 ta kitob» — ro‘yxat, «yana 1 tagacha ＋ Kitob». Kiritilmagan oy — «kitob kiritilmagan» (qizil).
- Reja «to‘liq» hisoblanishi: oyga **kamida bitta kitob** kiritilgan bo‘lsa. «Sizni kutmoqda», bosh koordinator sahifasidagi «Kitoblarni kiritmagan sinflar» shunga moslandi.
- Ota-ona «Kitob» sahifasida: «📅 Noyabr 2026 kitoblari · 3 ta · ✅ 1 tasi o‘qilgan» va ro‘yxat (javonida borlari belgilangan).
- «Kitob sotib olish» ↔ «Haftalik kitoblar» avtomatik bog‘lanishi: endi hafta so‘ralmaydi — o‘sha oyning ro‘yxatiga qo‘shiladi; ro‘yxatda bor yoki 4 ta to‘lgan bo‘lsa — qo‘shilmaydi (sababi aytiladi).
- Bazada: `week_books.month` ustuni qo‘shildi (eski yozuvlar o‘zi to‘ldiriladi: `week` sanasining oyi). Eski ilova «week» yuborsa ham ishlaydi — o‘sha oyga tushadi.
- Koordinatorga oylik eslatma (`WB_REMIND_ON`) yangi matn tasdiqlanguncha o‘chirib turilgan.

## 🔍 «E’tibor bering»da «✅ E’tibor berdim» (2026-11-05)
- Sinf sahifasidagi «🔍 E’tibor bering» (shubhali holatlar) ro‘yxatida har bola yonida «✅ E’tibor berdim» tugmasi — nima qilinganini yozadi (tayyor tugmalar: «Ota-onasi bilan gaplashdim» va h.k.).
- Belgilangan bola «E’tibor berilganlar» qismiga tushadi (izoh, kim, qachon; «↩ bekor»). Sarlavhadagi son faqat ochiqlarni sanaydi; hammasi belgilansa — «✅ hammasiga e’tibor berildi».
- Belgi **14 kun** amal qiladi; shu orada **yangi turdagi** shubha chiqsa (masalan, avval «bir xil bet», endi «kelmagan kuni 100%») — bola yana ochiq ro‘yxatga tushadi.
- Jadval `susp_acks`, API `POST /api/suspicious/ack {child_id, note}` / `{child_id, undo:true}`, audit: `susp_ack`, `susp_unack`. Koordinator — o‘z sinfi, bosh koordinator — hammasi.

## ✂️ Oylik ro‘yxat soddalashtirildi va xabarcha ko‘rinadigan bo‘ldi (2026-11-05)
- «Taxminan necha hafta o‘qiladi» tanlovi olib tashlandi (Haftalik kitoblar va «Kitob sotib olish» formalarida). Kitob uchun faqat: nomi, muallifi, betlari, **qaysi oy**. Ro‘yxatda «~N hafta», «kuniga ~N bet» ham ko‘rsatilmaydi.
- Tepada chiqadigan qora xabarcha («So‘rov yuborildi», «Bajarildi», «Saqlandi»…) endi ilova sarlavhasi ostida chiqadi va hamma narsaning ustida turadi — Telegram tepasi yoki to‘q sariq sarlavha ostida yashirinib qolmaydi. Uzun xabar ikki qatorga o‘raladi va matn uzunligiga qarab ko‘proq turadi (2–6 soniya).

## 🔍 Dizayn tekshiruvi: ikkala ilova (2026-11-05)
Avtomatik tekshiruv — Telegram to‘liq ekran rejimi («✕ Yopish» paneli) va klaviatura taqlidi bilan, 390px va 320px (tor telefon) ekranlarda; maktab ilovasida 3 rol × 64 sahifa, oila ilovasida 17 sahifa va «＋» tugmalari ochadigan oynalar.
**Topilgan va tuzatilgan:**
1. **Maktab — qora xabarcha (toast)** Telegram to‘liq ekranida ilova sarlavhasi ostida qolardi (eski `html.fs .toast` qoidasi oldingi tuzatishni bekor qilib qo‘ygan edi), oyna ochiq bo‘lsa — oyna orqasida. Endi: `html #toast` — sarlavha ostida, eng ustki qatlamda, uzun matn o‘raladi, matn uzunligiga qarab 2–6 soniya turadi, `aria-live`.
2. **Oila — xabarcha** pastda chiqib, klaviatura ostida qolardi («Yangi xarajat» → «sohasini tanlang»). Endi: tepada (Telegram paneli ostida), eng ustki qatlamda, bir vaqtda ko‘pi bilan 2 ta, «Bekor qilish» tugmali xabarchalar ham shu joyda.
3. **Oila — maydon xatosi:** «Yangi xarajat»da soha tanlanmasa — «soha» bloki qizil chiziq bilan belgilanadi, ekranga olib kelinadi, telefon titraydi (`fieldErr`).
4. **Tor ekran (320px):** maktabda bo‘lim kartochkalari, davr tanlash («Boshqa»), sana maydonlari; oilada bo‘limlar qatori («🍲 Oshxona»), «🧮 Hisoblagich» — ekrandan chiqib, butun sahifa yonga chayqalardi. Endi hammasi sig‘adi: kartochkalar `minmax(0,1fr)`, tugmalar kerak bo‘lsa 2 qatorga o‘tadi, bo‘limlar qatori o‘z joyida suriladi, maydonlar `min-width:0`, sahifa `overflow-x:clip` bilan himoyalangan.
Tuzatishdan keyin xuddi shu tekshiruv: **topilma yo‘q**. Tekshiruv skripti: `audit_ui.py` (test papkasida).

## 📌 Topshiriqlar guruhda — dars jadvali uslubida (2026-11-05)
- Koordinatorlar guruhida **bitta mahkamlangan xabar** — «📍 5-A sinf — hozir» dars xabari kabi: tepada eng yaqin topshiriq (⏳ nomi, muddati, vaqt chizig‘i `▰▰▰▱▱`, qolgan vaqt, «✅ 3/7 bajardi · kutilmoqda: …»), «Keyingisi: …», ostida hamma joriy topshiriqlar vaqt tartibida: ✅ hammasi bajardi · ⏰ muddati o‘tdi · ▶️ joriy · ▫️ navbatda.
- Holat o‘zgarganda o‘sha xabar tahrirlanadi (yangi xabar yuborilmaydi, telefon jiringlamaydi). Yangi topshiriq qo‘shilsa — ro‘yxat pastga qayta yuboriladi, mahkamlanadi, eskisi o‘chiriladi. Hammasi yopilib, muddatlari 2 kundan o‘tsa — «✅ Hozircha ochiq topshiriq yo‘q» va mahkamlashdan olinadi.
- Kodda: `ct_board_text`, `ct_board_tick` (har daqiqa), `settings.ct_board`. Bayroq `CT_BOARD_ON = False` — matn tasdiqlangach yoqiladi. (Har topshiriq e’lonini alohida tahrirlash — `CT_LIVE_ON` — endi kerak emas, o‘chiq qoladi.)
- Botga guruhda «Xabarlarni mahkamlash» (Pin) huquqi kerak; bo‘lmasa ro‘yxat baribir yuboriladi va tahrirlanadi, faqat mahkamlanmaydi.

## 🔍 Ikkinchi tekshiruv: oynalar, tungi mavzu, bosish maydoni, ikki marta bosish (2026-11-05)
1. **Maktab ilovasidagi oynalar:** har sahifadagi har turdagi tugma bosilib, 50 ta oyna ochildi — Telegram paneli ostida qolish, yopilgan tugma, ichida toshish — **topilmadi**.
2. **Oila — tungi mavzu va kontrast:** qattiq yozilgan och fonlar (ikonka kvadratlari, holat yorliqlari, yashil kataklar) tungi rejimda yorqin dog‘ bo‘lib qolardi — mavzuga mos o‘zgaruvchilarga o‘tkazildi. Yorug‘ mavzuda ikkinchi darajali kulrang matn kontrasti 2.7 edi → 4.5+ (WCAG); yorliqlar, «Ehtiyoj», yulduzlar, yashil kataklardagi oq yozuv — kuchaytirildi. Natija: ikkala mavzuda 17 sahifada past kontrast **yo‘q**.
3. **Bosish maydoni:** ko‘rinish o‘zgarmagan holda ko‘rinmas kengaytma (`::after`) bilan ~40 px. Kichik elementlar: maktab 494 → 154, oila 78 → 12 (qolganlari — zich yulduzlar va kalendar kunlari, bo‘yiga kattalashtirilgan).
4. **Ikki marta bosish:** oila ilovasida sekin internetda «Saqlash/Qo‘shish» ikki marta bosilsa yozuv ikki marta tushardi (xarajat ham). Endi ikkala ilovada umumiy himoya: tugma so‘rov yuborgan bo‘lsa, javob kelguncha qayta bosilmaydi (250 ms dan cho‘zilsa xiralashadi). Sanagichlar (+1/−1) mustasno.
5. **Qo‘shimcha topilgan xato:** bo‘limlar tez almashtirilsa, oldingi sahifaning kechikkan yuklanishi yangisining ustiga «Yuklab bo‘lmadi» deb yozardi — ikkala ilovada tuzatildi (`render` navbat raqami).

## ⏰ Muddatga 1 soat qolganda — bajarmaganlar guruhda belgilanadi (2026-11-05)
- Ota-onalar guruhidagi kabi: topshiriq muddatiga **1 soat** qolganda koordinatorlar guruhiga (topshiriq mavzusiga) bir marta xabar: nomi, muddati, «✅ Bajardi: 4/7» va **«Hali bajarmaganlar: …» — ismlar havola bilan** (Telegram ularga bildirishnoma yuboradi).
- Hamma bajargan bo‘lsa — yuborilmaydi. Topshiriq muddatga 1 soatdan kam qolib yaratilgan bo‘lsa — yuborilmaydi (e’lonning o‘zi yetarli). Shaxsiy «30 daqiqa qoldi» eslatmasi avvalgidek qoladi.
- Kodda: `CT_GROUP_BEFORE_ON = False` (matn tasdiqlangach yoqiladi), `CT_GROUP_BEFORE_MIN = 60` — necha daqiqa oldin (masalan, 120 qilinsa — 2 soat).

## 2026-11-05 — 🧭 Topshiriqlar qaysi mavzuga borishi

**Topshiriqlar** sahifasida (bosh koordinator) yangi bo‘lim: **«🧭 Mavzular: qaysi topshiriq qayerga»**. Har bir tur uchun alohida tanlanadi:

| Tur | Boshlang‘ich qoida |
|---|---|
| 📌 Bir martalik topshiriqlar | Har biriga alohida mavzu |
| 🔁 Har kuni / Ish kunlari / Har hafta / Har 2 haftada / Har oy / Har N kunda | Takrorlanganda bitta mavzu |
| 🗓 Majlislar | Doimiy «🗓 Majlislar» mavzusi |
| 📋 Mahkamlangan topshiriqlar ro‘yxati | Umumiy qism |

Tanlovlar: *Har biriga alohida mavzu*, *Takrorlanganda bitta mavzu*, *Umumiy qism (mavzusiz)*, *Shu tur uchun doimiy mavzu*, guruhdagi mavjud mavzulardan biri yoki **🔗 havola orqali** istalgan mavzu (Telegram’da mavzu nomini bosib turib «Havolani nusxalash»).

- Yangi topshiriq formasida **«Qaysi mavzuga»** — bitta topshiriq uchun qoidadan boshqacha joy tanlash mumkin.
- 1 soat oldingi eslatma va topshiriq xabarlari ham shu qoidaga bo‘ysunadi.
- **Tuzatildi:** takrorlanuvchi topshiriq har safar (masalan, har kuni) yangi mavzu ochib yuborardi — endi hamma nusxasi bitta mavzuda.
- Guruhda mavzular yoqilmagan bo‘lsa, hammasi umumiy qismga boradi (sahifada ogohlantirish chiqadi).
- Bazaga `coord_tasks.route` ustuni o‘zi qo‘shiladi.

O‘zgargan fayllar: `bot.py`, `webapp/index.html`.

## 2026-11-06 — 🏁 Musobaqa guruhlarga e’lon qilinadi

- **Boshlanish e’loni:** start kuni ertalab har bir sinf guruhiga — nomi, muddati, maqsad (sinf me’yori), sovrin va «🏁 Musobaqani kuzatish» tugmasi (ilovaning Musobaqa sahifasini ochadi).
- **Oraliq holat:** muddatning **1/3** va **2/3** qismi o‘tganda — sinf o‘rni, maqsadga necha foiz, maqsadga yetganlar, 1-o‘rindagi sinf, sinfning eng faol 3 o‘quvchisi.
- **Eslatma:** muddatning **90%** o‘tganda — o‘rin, oldingi o‘ringa necha foiz yetmayotgani, maqsadga yetmaganlar soni.
- **Yakun:** g‘oliblar (🥇🥈🥉), sinf natijasi, eng faollar — sinf guruhlarida **mahkamlanadi**.
- **Koordinatorlar guruhi:** «🏁 Musobaqa» mavzusida mahkamlangan, o‘zi yangilanadigan sinflar reytingi + yakuniy xabar.
- Xabarlar faqat 08:00–21:00 da. Qisqa musobaqada: 1/3 va 2/3 — kamida 3 kunlikda, 90% — kamida 2 kunlikda. Muddatidan kechikib qolgan bosqich yuborilmaydi; erta yakunlansa — darhol g‘oliblar.
- **Qaysi mavzuga:** Lavozim → Musobaqa → «🧵 Sinf guruhlarida qaysi mavzuga» — har sinf uchun tanlash yoki bir tugma bilan hamma guruhda «🏁 Musobaqa» mavzusini ochish. Sinf koordinatori Sinf → Mavzular’da yoki guruhda `/musobaqa` buyrug‘i bilan ham tanlaydi.
- Musobaqa sahifasida (bosh koordinator) «📣 Guruhlarga xabarlar»: yoqish/o‘chirish va bosqichlar rejasi (qachon, yuborildimi). Yangi musobaqa formasida «Sinf guruhlariga e’lon qilinsin» katagi.
- Koordinatorlar guruhi yo‘nalishlarida yangi tur: «🏁 Musobaqa».
- Xabar matnlari tasdiqlangach yoqiladi (`CONTEST_MSG_ON`).
- Bazaga `contests.announce`, `contests.stages` ustunlari o‘zi qo‘shiladi.

O‘zgargan fayllar: `bot.py`, `webapp/index.html`.

## 2026-11-06 — 📊 Hisobotlar markazi va muallif xatosi tuzatildi

**Hisobotlar markazi** (Vositalar → 📊 Hisobotlar; bosh koordinator: Hisobot → «📊 Hisobotlar markazi»):
- Davr: bugun / hafta / oy / chorak / o‘quv yili / istalgan oraliq.
- Kim bo‘yicha: koordinator — o‘z sinfi; bosh koordinator va faqat ko‘radiganlar — butun maktab yoki tanlangan sinflar (bir faylda, «Sinf» ustuni bilan).
- Bo‘limlar (17 + maktab uchun 2): kunlik vazifalar (har bola, kunlar, vazifalar kesimi, o‘rtacha turish vaqti), kitobxonlik (betlar, kitoblar, oy kitoblari), davomat (har bola, kunlar, kelmaganlar, kechikishlar), haftalik baholar, olimpiadalar, kitob testlari, musobaqalar, insho mavzulari, murojaatlar, so‘rovnomalar, e’lonlar, uy vazifalari, ehson, kitob sotuvi, sinf hayoti (tekshiruvlar, e’tibor belgilari, holatlar, ballar), o‘quvchilar va ota-onalar, o‘zgarishlar tarixi; maktab uchun — maktab reytinglari va koordinatorlar.
- Fayl: «Xulosa» varag‘i (har bo‘lim qisqacha + varaqlarga havolalar), keyin har bo‘lim alohida varaqlarda; filtrlar, rangli foizlar. Fayl bot chatiga keladi.
- **Har bir bo‘lim sahifasi** sarlavhasida «📥 Excel» tugmasi — faqat o‘sha bo‘lim, davr tanlanadi.

**Tuzatildi — mualliflar:** mualliflarni solishtirish faqat familiyaga qarardi («Tohir Malik» = «Erkin Malik», «Abdulla Oripov» = «Abdulla Qodiriy»). Endi ism ham, familiya ham mos kelishi kerak (bosh harf «A. Qodiriy», kirill, imlo xatosi, teskari tartib baribir taniladi). Shu xato sabab saqlab qolingan noto‘g‘ri moslashuvlar bot ishga tushganda o‘zi o‘chiriladi.

O‘zgargan fayllar: `bot.py`, `webapp/index.html`.

**✏️ Kitob nomlari sahifasi qayta qurildi:**
- **Qoralama:** birlashtirish, «har xil kitoblar», tahrirlash — darhol saqlanmaydi, sahifa qayta yuklanmaydi, ekran joyida qoladi. Karta «✓ Birlashtiriladi…» bo‘lib turadi (↩ qaytarish mumkin). Pastda: «N ta o‘zgarish · Bekor qilish · 💾 Saqlash» — hammasi bir yo‘la saqlanadi. Saqlamay chiqilsa — so‘raydi (Saqlash / Saqlamasdan chiqish / Qolish). Ilova yopilib qolsa ham qoralama telefonda saqlanadi.
- **Bo‘limlar:** ⚠️ Tekshirish · 📚 Nomlar · ✍️ Mualliflar · 🔎 Barcha kitoblar · ✖ Har xil.
- **🔎 Barcha kitoblar:** bazadagi har bir kitob (o‘xshashi topilmaganlari ham) — qidirish va ✏️ bilan nomini va muallifini tahrirlash.
- **⚠️ Tekshirish:** avval faqat familiya bo‘yicha noto‘g‘ri birlashtirilgan mualliflar (masalan «Tohir Malik» → «Erkin Malik»): qaysi kitoblar aslida kimniki ekanini belgilab, bir bosishda qaytarish (avval qaysi muallif bilan yozilgani ma’lum bo‘lsa — o‘zi belgilab qo‘yiladi) yoki «Hammasi to‘g‘ri».

## 2026-11-06 (ertalab) — «Internet yo‘q» xatosi va sekinlashish

- **Sabab:** ilova serverdan 15 soniyada javob kutardi; kelmasa — «Internet yo‘q» deb oflayn rejimga o‘tardi. Butun maktab bo‘yicha katta Excel 15 soniyadan uzoq tayyorlanardi, shu paytda server boshqa so‘rovlarga ham sekin javob berardi.
- **Hisobotlar endi orqa fonda tayyorlanadi:** «Excel'ni olish» bosilganda so‘rov darhol qaytadi («⏳ Tayyorlanmoqda… 12 s»), fayl tayyor bo‘lgach bot chatiga keladi va ilovada «📊 Tayyor» chiqadi. Sahifadan chiqib ketsa ham bo‘ladi. Bir vaqtda bitta hisobot.
- Excel faylni yozish alohida oqimda — shu paytda bot boshqalarga odatdagidek javob beradi. Eski «To‘liq hisobot» ham shunday.
- **«Internet yo‘q» faqat haqiqatan internet bo‘lmasa chiqadi.** Server kech javob bersa: «Server javobi kechikdi — birozdan keyin qayta urinib ko‘ring»; ochilgan sahifalar oxirgi saqlangan ma’lumot bilan ko‘rinadi, kunlik belgilar yo‘qolmaydi (navbatga tushib, keyin o‘zi yuboriladi). Kutish vaqti 20 soniya, Excel yuklashlarda 90 soniya.

## 2026-11-06 — 📚 Kitob sotib olish: 4 ta holat va buyurtma

**Sinf koordinatori** (Vositalar → Kitob sotib olish → oy):
- Har bola × kitob uchun holat: **📝 Buyurtma berdi · ✅ Oldi · ⏳ Yetmadi · 🏠 O‘zida bor**. Kitob nomini bossangiz — 4 ta katta tugma.
- Oy kitoblari **jadvalda**: har kitob uchun 📝 ✅ ⏳ 🏠 soni va jami — o‘zi hisoblanadi.
- Kitobni bosing (⚙) — hammasiga birdan: **«📦 Keldi — N tasi ✅ oldi»** (buyurtma berganlar va yetmaganlar), «Belgilanmaganlar → 📝 Buyurtma / ✅ Oldi», «📝 → ⏳ Yetmadi»; pastda har bola qatorida 4 ta tugma.
- **«⏳ Yetmadi / 📝 Kutilmoqda»** kartasi — kimlarga yetmagani, «📋 Nusxa olish».
- **Qarz faqat «✅ Oldi»** bo‘lganda yoziladi (🏠, ⏳, 📝 — 0 so‘m). Avvalgi «oldi» belgilari o‘zgarmaydi.

**Bosh koordinator** (Kitob sotib olish → 🏫 Butun maktab → **🛒 Buyurtma**):
- Har kitob bo‘yicha sinflardan yig‘ilgan son: **🛒 buyurtma qilish kerak · 🚚 kutilmoqda · ✅ oldi · 🏠 o‘zida bor**; qatorni bossangiz — sinflar bo‘yicha (masalan «Bolalik — 7: 5-A 3, 5-B 4»).
- **«📋 Buyurtmachiga nusxa»** — tayyor ro‘yxat matni.
- **«📦 Buyurtma berildi»** — shu belgilar «🚚 kutilmoqda» bo‘ladi; bundan keyin kiritilgan buyurtmalar va «⏳ yetmadi»lar keyingi (qo‘shimcha) buyurtmaga yig‘iladi. «🧾 Berilgan buyurtmalar» — tarix. Xato bosilsa — «O‘zgarishlar tarixi»dan bekor qilinadi.
- Excel va Hisobotlar markazida ham holatlar ustunlari bor.
- Bazaga `kb_sales.status/round/updated_at` ustunlari va `kb_orders` jadvali o‘zi qo‘shiladi.

## 2026-11-06 — Xatolar jurnalidagi xatolar tuzatildi

- **`/api/books/…/notes — UniqueViolationError`** (kitob xulosasi/iqtibosi saqlanmasdi):
  - Bazadagi yozuvlar raqamlagichi (id) orqada qolib ketgan bo‘lsa (zaxiradan tiklash yoki qo‘lda ko‘chirishdan keyin) — bot buni o‘zi aniqlaydi, raqamlagichni to‘g‘rilaydi va yozuvni qayta saqlaydi. Bu barcha jadvallar uchun ishlaydi.
  - Xulosa bir vaqtda ikki marta yuborilsa (tugmani ikki marta bosish) — endi to‘qnashmaydi. Bir xil iqtibos ikki marta qo‘shilmaydi.
- **«Guruhga yuborib bo‘lmadi — TelegramForbiddenError»** (bot guruhdan chiqarilgan yoki yozish huquqi yo‘q):
  - Ota-onaning belgisi endi **yo‘qolmaydi** — saqlanadi va reytingga kiradi; ota-onaga: «Natija saqlandi. Lekin bot sinf guruhiga yoza olmadi…».
  - Sinf koordinatori (Sinf sahifasi) va bosh koordinatorga (Maktab sahifasi) qizil ogohlantirish: qaysi guruh, sababi va nima qilish kerak. Bot guruhga qayta yoza olgach — o‘zi yo‘qoladi.
  - Xatolar jurnaliga har urinishda emas, faqat birinchi marta yoziladi.
