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

## Davomat → «🏛 Tashqi hisobot» (faqat bosh koordinator)
Boshqa tizimga (masalan «Yuksalish Boshqaruv» botiga) davomatni qo‘lda kiritishni tezlashtirish uchun. Davomat bo‘limining tepasida «Sinf bo‘yicha | 🏛 Tashqi hisobot» almashtirgichi turadi. U faqat bosh koordinatorga ko‘rinadi. Koordinatorlar davomatida faqat bitta o‘zgarish bor: kelmagan bola uchun «Kasal | Sababli | Sababsiz» tanlovi paydo bo‘ldi.
- Sana tanlanadi. Tepada butun maktab bo‘yicha jami, keldi va kelmadi soni chiqadi.
- **Belgilamagan sinflar** ogohlantirishda koordinatori bilan ko‘rsatiladi.
- Har sinf kartasida Jami, Keldi va Kelmadi bor. Keldi soni 📋 bilan nusxalanadi. Kelmaganlarning ismi ham 📋 bilan nusxalanadi.
- Sabab uch toifada beriladi: 🤒 Kasal / 📄 Uzrli / ❌ Uzrsiz.
  - Koordinator davomatda **«Kasal»**ni tanlagan bo‘lsa, bu yerda avtomatik «Kasal» chiqadi. Statistika, hisobotlar va guruhdagi xabarda u «sababli» bo‘lib hisoblanadi, ya’ni avvalgidek.
  - Koordinator «Sababli» tanlagan bo‘lsa, toifa uning izohidan avtomatik aniqlanadi: «sababsiz» → Uzrsiz; izohda «kasal», «isitma», «shamollagan», «tish» va shunga o‘xshash so‘z bo‘lsa → Kasal; qolgani → Uzrli.
  - Bosib o‘zgartirsa bo‘ladi. Bu faqat shu hisobot uchun saqlanadi, sinf davomatiga tegmaydi.
- «↕ Tartib» bilan sinflar tartibini istalgan payt o‘zgartirasiz:
  - ↑↓ tugmalari bilan;
  - sinf yonidagi raqamni yozib, uni darhol o‘sha o‘ringa o‘tkazib;
  - «🔤 Alifbo» bilan tabiiy tartibga qaytarib.

  «✓ Tartib tayyor»ni bosganda tartib saqlanadi.
- Kiritib bo‘lgan sinfga «kiritildi» belgisi qo‘yiladi. Bu belgi shu telefonda saqlanadi.
- Hech qanday xabar yuborilmaydi.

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

### Oilaviy bot — qazo me’yori rakatda, o‘tgan kunlarni tuzatish (2026-11-06)
- **Qazo namoz me’yori endi rakatda:** masalan, kuniga 15 rakat. Har bir o‘qilgan qazo o‘z rakati bilan hisoblanadi: Bomdod 2, Peshin 4, Asr 4, Shom 3, Xufton 4, Vitr 3.
  - Bugun, Ruhiyat, Natija, kalendar, ketma-ket kunlar, ertalabki va kechki xabarlar — hammasida «… / 15 rakat».
  - Qolgan qarz avvalgidek **namoz soni** bilan ko‘rsatiladi. Taxminiy tugash sanasi qolgan rakatlar va kunlik rakat me’yori bo‘yicha hisoblanadi.
  - Eski me’yorlar bir marta avtomatik rakatga aylantirildi: «5 ta» → 17 rakat (o‘rtacha 20/6). Ruhiyat → ⚙️ Me’yorlarda o‘zingizga keragini qo‘ying, masalan 15.
  - Me’yor o‘zgarganda boradigan xabarda «kuniga N rakat» deb yoziladi.
- **O‘tgan kunlarni tuzatish:**
  - Bugun sahifasida oldingi kunga o‘tib o‘zgarmas vazifa, Qur’on yoki qazo belgilansa, endi **o‘sha kunga** yoziladi. Avval bugungi kunga yozilib ketardi.
  - Kitob betlari avvalgidek bugungi kunga yoziladi.
