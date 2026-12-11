"""📚 Umumiy hujjatlar: tayyor hujjatlar to'plami (Referat botidan ko'chirilgan). AI'siz — shablonlar toplam/*.txt da.

Matnlar eski alifboda saqlanadi, fayl yangi alifboda chiqadi (shablon o'giriladi, maktab nomi va F.I.Sh. — o'zgarmaydi).
Format: «=== kalit | bo'lim | nom», «@ tavsif»; qatorlar: !tasdiq, !buyruq, # sarlavha, ## kichik sarlavha, ^ markazda,
^^ katta sarlavha, !bosh N, !sahifa, | jadval |, - ro'yxat, ~ imzo, > o'ngga, boshqa — oddiy xatboshi; MAKRO — qisqartmalar.
"""
import datetime
import re
from io import BytesIO
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

DIR = Path(__file__).with_name("toplam")
FONT = "Times New Roman"
BOSH = "________________"
# kalit -> (nomi, izoh, guruh)
BOLIMLAR = {
    "mmibdo": ("MMIBDO' hujjatlari", "Ma'naviy-ma'rifiy ishlar: reja, hisobot, buyruq, bayonnoma", "Maktab"),
    "buyruq": ("Buyruq namunalari", "O'quv yili davomida chiqariladigan buyruqlar", "Maktab"),
    "kengash": ("Pedagogik kengash", "Yillik reja-grafik va kun tartiblari", "Maktab"),
    "reja": ("Rejalar va grafiklar", "Ichki nazorat, ochiq darslar, ota-onalar bilan ishlash", "Maktab"),
    "blanka": ("Nazorat blankalari", "Dalolatnoma, bayonnoma va kuzatuv varaqalari", "Maktab"),
    "excel": ("Excel jadvallar", "Formulalari bilan: o'zi hisoblaydi", "Maktab"),
    "lavozim": ("Lavozim yo'riqnomalari", "O'IBDO', sinf rahbari, o'qituvchi va boshqalar", "Maktab"),
    "oibdo": ("O'IBDO' hujjatlari", "O'quv ishlari bo'yicha direktor o'rinbosari", "Maktab"),
    "xibdo": ("XIBDO' hujjatlari", "Xo'jalik ishlari bo'yicha direktor o'rinbosari", "Maktab"),
    "maktab": ("Maktab ma'muriyati", "Direktor, kotib va kadrlar: umummaktab hujjatlari", "Maktab"),
    "oqituvchi": ("O'qituvchilar uchun", "Dars ishlanmasi, sinf rahbari, ijodiy reja, jurnal", "Ta'lim"),
    "talim": ("Ta'lim hujjatlari", "Ariza, tavsifnoma, bayonnoma, hisobot", "Ta'lim"),
    "oquvchi": ("O'quvchilar uchun", "Titul varaqlari, arizalar, tayyorgarlik rejalari", "Ta'lim"),
    "talaba": ("Talabalar uchun", "Titul varaqlari, arizalar, amaliyot blankalari", "Ta'lim"),
    "bitiruv": ("Bitiruvchilar uchun", "BMI va dissertatsiya: titul, topshiriq, taqriz", "Ta'lim"),
    "mehnat": ("Mehnat va kadrlar", "Ariza, buyruq, rezyume", "Ish"),
    "ish_yuritish": ("Ish yuritish", "Tashkilot ichki hujjatlari", "Ish"),
    "shartnoma": ("Shartnomalar", "Oldi-sotdi, ijara, qarz, xizmat", "Ish"),
    "biznes": ("Biznes va tadbirkorlik", "Biznes-reja, taklif, ustav", "Ish"),
    "davlat": ("Davlat organlari va mahalla", "Murojaat, ariza, shikoyat", "Shaxsiy"),
    "sud": ("Sud va huquq", "Da'vo, shikoyat, tilxat", "Shaxsiy"),
    "oila": ("Oila va shaxsiy", "Ishonchnoma, vasiyatnoma, taklifnoma", "Shaxsiy"),
    "uy": ("Uy-joy va kommunal", "Kommunal, qo'shni, yer, ro'yxatdan o'tish", "Shaxsiy"),
    "moliya": ("Moliya, bank va soliq", "Kredit, bank, soliq, sug'urta", "Shaxsiy"),
    "sogliq": ("Sog'liq va ijtimoiy himoya", "Pensiya, nafaqa, tibbiyot", "Shaxsiy"),
    "transport": ("Transport", "Avtomobil, ishonchnoma, YTH", "Shaxsiy"),
    "xorij": ("Xorij, viza va grantlar", "CV, cover letter, homiylik xati", "Shaxsiy"),
}


# ---------------- Yangi alifbo (o' → ö, g' → ğ, sh → ş, ch → ç) ----------------
AP = "'ʻ‘’ʼ`"
_WORD = re.compile(r"[A-Za-z](?:[A-Za-z]|[" + AP + r"](?=[A-Za-z]))*")
_SKIP = re.compile(r"(?:https?://|www\.)\S+|\S+@\S+\.\w+|@\w+|#\w+")
_FOREIGN = re.compile(r"w|c(?!h)|th|ph|ck|ee|oo|ou|gh|ea|ie", re.I)
_OG = re.compile(r"([oOgG])[" + AP + r"](?=[A-Za-z])")
_OG_MAP = {"o": "ö", "O": "Ö", "g": "ğ", "G": "Ğ"}


def _word(w: str) -> str:
    w = _OG.sub(lambda m: _OG_MAP[m.group(1)], w)
    if re.search(r"sh|ch", w, re.I) and not _FOREIGN.search(w):
        w = w.replace("SH", "Ş").replace("Sh", "Ş").replace("sH", "ş").replace("sh", "ş")
        w = w.replace("CH", "Ç").replace("Ch", "Ç").replace("cH", "ç").replace("ch", "ç")
    return w


_UZ = re.compile(r"[og][" + AP + r"][a-z]|\b(va|bilan|uchun|hamda|bu|ham|yoki|uning|esa|deb|kabi)\b|"
                 r"[a-z](lar|lari|ning|dagi|dan|lik|ga|da)\b", re.I)
_SENT = re.compile(r"[^.;!?\n]+[.;!?\n]*")


def _sentence(s: str) -> str:
    words = _WORD.findall(s)
    # Butunlay chet tilidagi gap (masalan, inglizcha adabiyot nomi): tegilmaydi.
    if words and not _UZ.search(s) and any(_FOREIGN.search(w) and not w.isupper() for w in words):
        return s
    return _WORD.sub(lambda m: _word(m.group(0)), s)


_LETTER = re.compile(r"^(\s*)([oOgG])[" + AP + r"](\s*)$")


# Qisqartmalar: so'z oxiridagi O' ham almashadi (umumiy qoida faqat harf oldidagini almashtiradi)
_QISQA = re.compile(r"(?<![A-Za-z])(O[" + AP + r"]|MM|X)IBDO[" + AP + r"]?(?![A-Za-z])")
_QISQA_MAP = {"MM": "MMIBDÖ", "X": "XIBDÖ"}


def _plain(t: str) -> str:
    m = _LETTER.match(t)  # krossvord katagidagi yakka harf: O' / G'
    if m:
        return m.group(1) + _OG_MAP[m.group(2)] + m.group(3)
    t = _QISQA.sub(lambda m: _QISQA_MAP.get(m.group(1), "ÖIBDÖ"), t)
    return _SENT.sub(lambda m: _sentence(m.group(0)), t)


def yangi(text: str) -> str:
    """Matnni yangi alifboga o'tkazadi (kirill va boshqa yozuvlarga tegmaydi)."""
    if not text:
        return text
    out, last = [], 0
    for m in _SKIP.finditer(text):
        out.append(_plain(text[last:m.start()]))
        out.append(m.group(0))
        last = m.end()
    out.append(_plain(text[last:]))
    return "".join(out)




def _oquv_yili() -> str:
    t = datetime.date.today()
    y = t.year if t.month >= 8 else t.year - 1
    return f"{y}–{y + 1}"


# Matn fayllaridagi qisqartmalar: «!nom a | b» -> bir necha qator ($0 — butun argument, $1, $2 — bo'laklari)
MAKRO = {
    "!kimga": ["> $0"],
    "!fuqaro": ["> F.I.Sh.: ________________________________ dan", "> Manzil: ________________________________",
                "> Pasport (ID): ______________  Tel.: ________________"],
    "!xodim": ["> ________________________________ (tashkilot)", "> rahbari ________________________ ga",
               "> ________________________ (bo'lim, lavozim)", "> ________________________________ dan"],
    "!imzo": ["~ «___» __________ {yil}-yil                              Imzo: ____________  /________________/"],
    "!orgbuyruq": ["^ ________________________________________ (tashkilot nomi)", "^^ BUYRUQ",
                   "~ «___» __________ {yil}-yil                                        № ______"],
    "!orgimzo": ["~ Rahbar: ________________  /________________________/        M.O'.",
                 "Buyruq bilan tanishdim: ________________________  «___» __________ {yil}-yil"],
    "!blank": ["^ ________________________________________ (tashkilot nomi, manzili, telefoni)",
               "~ «___» __________ {yil}-yil    № ______"],
    "!shartnoma": ["# $0 № ____", "~ ________________ shahri (tumani)                              «___» __________ {yil}-yil"],
    "!ikkishaxs": ["Bir tomondan ________________________________________ (bundan buyon — «$1»), pasport (ID) ______________, "
                   "ikkinchi tomondan ________________________________________ (bundan buyon — «$2»), pasport (ID) "
                   "______________, mazkur shartnomani quyidagilar haqida tuzdilar:"],
    "!ikkiorg": ["Bir tomondan ________________________________ (bundan buyon — «$1») nomidan ______________ asosida ish "
                 "yurituvchi ________________________, ikkinchi tomondan ________________________________ (bundan buyon — «$2») "
                 "nomidan ______________ asosida ish yurituvchi ________________________ mazkur shartnomani quyidagilar haqida "
                 "tuzdilar:"],
    "!javob": ["## $0. Tomonlarning javobgarligi",
               "$0.1. Majburiyatlar bajarilmagan yoki lozim darajada bajarilmagan taqdirda aybdor taraf O'zbekiston Respublikasi "
               "qonunchiligiga muvofiq javob beradi va yetkazilgan zararni qoplaydi.",
               "$0.2. To'lov yoki majburiyatni bajarish kechiktirilsa, aybdor taraf har bir kechiktirilgan kun uchun bajarilmagan "
               "majburiyat summasining ____ % miqdorida, biroq uning ____ % idan oshmagan miqdorda penya to'laydi."],
    "!fors": ["## $0. Yengib bo'lmas kuch (fors-major)",
              "$0.1. Tabiiy ofat, urush, davlat organlarining taqiqlovchi hujjatlari kabi oldindan ko'rib bo'lmaydigan va bartaraf "
              "etib bo'lmaydigan holatlar sababli majburiyat bajarilmasa, taraflar javobgarlikdan ozod qilinadi.",
              "$0.2. Bunday holat yuz bergan taraf ikkinchi tarafni ____ kun ichida yozma ravishda xabardor qiladi."],
    "!nizo": ["## $0. Nizolarni hal qilish va yakuniy qoidalar",
              "$0.1. Nizolar muzokara yo'li bilan, kelishilmagan taqdirda qonunchilikda belgilangan tartibda sudda hal qilinadi.",
              "$0.2. Shartnomaga o'zgartirish va qo'shimchalar yozma shaklda, ikkala taraf imzosi bilan kiritiladi.",
              "$0.3. Shartnoma imzolangan kundan kuchga kiradi va ____.____.______ gacha (majburiyatlar to'liq bajarilgunga qadar) amal qiladi.",
              "$0.4. Shartnoma bir xil yuridik kuchga ega ____ nusxada tuzildi, har bir tarafga bir nusxadan beriladi."],
    "!shaxslar": ["# TARAFLARNING MA'LUMOTLARI VA IMZOLARI", "| $1 | $2 |", "| F.I.Sh.: | F.I.Sh.: |", "| Pasport (ID), JSHSHIR: | Pasport (ID), JSHSHIR: |",
                  "| Manzil: | Manzil: |", "| Telefon: | Telefon: |", "| Imzo: | Imzo: |"],
    "!orglar": ["# TARAFLARNING REKVIZITLARI", "| $1 | $2 |", "| Nomi: | Nomi: |", "| Manzil: | Manzil: |", "| STIR, XXTUT: | STIR, XXTUT: |",
                "| H/r: | H/r: |", "| Bank, MFO: | Bank, MFO: |", "| Telefon: | Telefon: |", "| Rahbar: | Rahbar: |", "| Imzo, M.O': | Imzo, M.O': |"],
    "!sud": ["> Fuqarolik ishlari bo'yicha ________________________", "> tumanlararo (tuman, shahar) sudiga", "> Da'vogar: ________________________________",
             "> manzil: ________________________, tel.: ________________", "> Javobgar: ________________________________",
             "> manzil: ________________________, tel.: ________________", "> Da'vo bahosi: ______________ so'm"],
}


def _makro(line: str) -> list[str]:
    nom, _, arg = line.strip().partition(" ")
    if nom == "!qator":  # «!qator 5 4» — jadvalga 5 ta bo'sh raqamlangan qator, 4 ustun
        n, w = map(int, arg.split())
        return [f"| {i} |" + "  |" * (w - 1) for i in range(1, n + 1)]
    if nom not in MAKRO:
        return [line]
    b = [x.strip() for x in arg.split("|")] + ["", ""]
    return [x.replace("$0", arg).replace("$1", b[0]).replace("$2", b[1]) for x in MAKRO[nom]]


def _yuklash() -> dict:
    out = {}
    for f in sorted(DIR.glob("*.txt")):
        cur = None
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.startswith("=== "):
                key, bolim, nom = (x.strip() for x in line[4:].split("|", 2))
                cur = out[key] = {"key": key, "bolim": bolim, "nom": nom, "tavsif": "", "ext": "docx", "lines": []}
            elif cur is not None and line.startswith("@ "):
                cur["tavsif"] = line[2:].strip()
            elif cur is not None and line.startswith("!nusxa "):  # matn boshqa tayyor hujjatdan olinadi
                cur["nusxa"] = line.split()[1]
            elif cur is not None:
                cur["lines"] += _makro(line.rstrip())
    for d in out.values():
        if d.get("nusxa"):
            d["lines"] = out[d["nusxa"]]["lines"]
    return out


KATALOG = _yuklash()


# ---------------- Excel ----------------

def _xl_bsb(ws, pr, Font, Fill, Al, Border, Side, get_column_letter):
    """BSB/ChSB natijalari: o'quvchilar baholari -> o'rtacha ball, o'zlashtirish va sifat foizi (formulalar)."""
    n_fan, n_oq = 6, 35
    ws.append([f"{pr['maktab'] or BOSH} — BSB/ChSB natijalari tahlili"])
    ws.append(["Sinf:", "", "Chorak:", "", "O'quv yili:", pr["oquv_yili"]])
    ws.append([])
    head = ["№", "O'quvchining F.I.Sh."] + [f"{i + 1}-fan nomi" for i in range(n_fan)] + ["O'rtacha ball"]
    ws.append(head)
    r0 = 5
    for i in range(n_oq):
        r = r0 + i
        last = get_column_letter(2 + n_fan)
        ws.append([i + 1, ""] + [None] * n_fan + [f'=IF(COUNT(C{r}:{last}{r})=0,"",ROUND(AVERAGE(C{r}:{last}{r}),2))'])
    r1 = r0 + n_oq - 1
    rows = [("Baho qo'yilganlar soni", "COUNT({c})"), ("«5» lar soni", 'COUNTIF({c},5)'), ("«4» lar soni", 'COUNTIF({c},4)'),
            ("«3» lar soni", 'COUNTIF({c},3)'), ("«2» lar soni", 'COUNTIF({c},2)'), ("O'rtacha ball", 'IF(COUNT({c})=0,"",ROUND(AVERAGE({c}),2))'),
            ("O'zlashtirish, %", 'IF(COUNT({c})=0,"",ROUND((COUNTIF({c},">=3"))/COUNT({c})*100,1))'),
            ("Sifat, %", 'IF(COUNT({c})=0,"",ROUND((COUNTIF({c},">=4"))/COUNT({c})*100,1))')]
    ws.append([])
    for nom, f in rows:
        line = ["", nom]
        for j in range(n_fan + 1):
            col = get_column_letter(3 + j)
            line.append("=" + f.format(c=f"{col}{r0}:{col}{r1}"))
        ws.append(line)
    ws.column_dimensions["A"].width = 5
    ws.column_dimensions["B"].width = 34
    for j in range(n_fan + 1):
        ws.column_dimensions[get_column_letter(3 + j)].width = 13
    return 4, len(head), [(r1 + 2, r1 + 1 + len(rows))]


def _xl_davomat(ws, pr, Font, Fill, Al, Border, Side, get_column_letter):
    """Oylik davomat: har kun «s» (sababli) yoki «q» (sababsiz) — jami formulalar bilan."""
    n_oq, kun = 35, 31
    ws.append([f"{pr['maktab'] or BOSH} — o'quvchilar davomati jurnali"])
    ws.append(["Sinf:", "", "Oy:", "", "Sinf rahbari:", ""])
    ws.append(["Belgilar: s — sababli qoldirdi, q — sababsiz qoldirdi (dars soni emas, kun hisobida)"])
    head = ["№", "O'quvchining F.I.Sh."] + [str(d) for d in range(1, kun + 1)] + ["Sababli", "Sababsiz", "Jami"]
    ws.append(head)
    a, b = get_column_letter(3), get_column_letter(2 + kun)
    for i in range(n_oq):
        r = 5 + i
        ws.append([i + 1, ""] + [None] * kun + [f'=COUNTIF({a}{r}:{b}{r},"s")', f'=COUNTIF({a}{r}:{b}{r},"q")',
                                                  f"={get_column_letter(3 + kun)}{r}+{get_column_letter(4 + kun)}{r}"])
    r1 = 4 + n_oq
    ws.append(["", "Jami"] + [f'=COUNTIF({get_column_letter(3 + d)}5:{get_column_letter(3 + d)}{r1},"s")+COUNTIF({get_column_letter(3 + d)}5:{get_column_letter(3 + d)}{r1},"q")' for d in range(kun)]
              + [f"=SUM({get_column_letter(3 + kun + k)}5:{get_column_letter(3 + kun + k)}{r1})" for k in range(3)])
    ws.column_dimensions["A"].width = 5
    ws.column_dimensions["B"].width = 30
    for j in range(kun):
        ws.column_dimensions[get_column_letter(3 + j)].width = 4
    for k in range(3):
        ws.column_dimensions[get_column_letter(3 + kun + k)].width = 10
    return 4, len(head), [(r1 + 1, r1 + 1)]


def _xl_yuklama(ws, pr, Font, Fill, Al, Border, Side, get_column_letter):
    """O'qituvchilar yuklamasi (tarifikatsiya): sinflardagi haftalik soatlar -> jami, stavka (formulalar)."""
    n, sinf = 40, ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11"]
    ws.append([f"{pr['maktab'] or BOSH} — o'qituvchilarning {pr['oquv_yili']} o'quv yili uchun dars yuklamasi"])
    ws.append(["Bir stavka (haftalik soat):", 18, "", "Sinflar ustuniga shu sinfdagi haftalik soatni yozing"])
    ws.append([])
    head = ["№", "O'qituvchining F.I.Sh.", "Fan", "Ma'lumoti", "Toifa"] + [f"{s}-sinf" for s in sinf] + ["Jami soat", "Stavka"]
    ws.append(head)
    a, b = get_column_letter(6), get_column_letter(5 + len(sinf))
    jc = get_column_letter(6 + len(sinf))
    for i in range(n):
        r = 5 + i
        ws.append([i + 1, "", "", "", ""] + [None] * len(sinf) + [f"=SUM({a}{r}:{b}{r})", f'=IF({jc}{r}=0,"",ROUND({jc}{r}/$B$2,2))'])
    r1 = 4 + n
    ws.append(["", "Jami", "", "", ""] + [f"=SUM({get_column_letter(6 + k)}5:{get_column_letter(6 + k)}{r1})" for k in range(len(sinf) + 1)]
              + [f"=SUM({get_column_letter(7 + len(sinf))}5:{get_column_letter(7 + len(sinf))}{r1})"])
    for col, w in (("A", 5), ("B", 30), ("C", 18), ("D", 12), ("E", 10)):
        ws.column_dimensions[col].width = w
    for k in range(len(sinf) + 2):
        ws.column_dimensions[get_column_letter(6 + k)].width = 8
    return 4, len(head), [(r1 + 1, r1 + 1)]


def _xl_grafik(ws, pr, Font, Fill, Al, Border, Side, get_column_letter):
    """Nazorat ishlari grafigi: fan, sinf, chorak bo'yicha sanalar."""
    ws.append([f"{pr['maktab'] or BOSH} — {pr['oquv_yili']} o'quv yili nazorat ishlari (BSB/ChSB) grafigi"])
    ws.append(["Sanani KK.OO.YYYY ko'rinishida yozing; «Jami» ustuni o'zi sanaydi"])
    ws.append([])
    head = ["№", "Fan", "Sinf", "O'qituvchi", "1-chorak", "2-chorak", "3-chorak", "4-chorak", "Jami", "Izoh"]
    ws.append(head)
    for i in range(60):
        r = 5 + i
        ws.append([i + 1, "", "", "", None, None, None, None, f'=IF(COUNTA(E{r}:H{r})=0,"",COUNTA(E{r}:H{r}))', ""])
    for col, w in (("A", 5), ("B", 20), ("C", 8), ("D", 26), ("E", 12), ("F", 12), ("G", 12), ("H", 12), ("I", 8), ("J", 24)):
        ws.column_dimensions[col].width = w
    return 4, len(head), []


def _xl_chorak(ws, pr, Font, Fill, Al, Border, Side, get_column_letter):
    """Chorak yakuni: sinflar kesimida o'quvchilar soni va baholar -> o'zlashtirish, sifat (formulalar)."""
    n = 40
    ws.append([f"{pr['maktab'] or BOSH} — chorak yakuni bo'yicha o'zlashtirish hisoboti"])
    ws.append(["Chorak:", "", "O'quv yili:", pr["oquv_yili"], "", "Har sinf uchun sonlarni kiriting: foizlar o'zi hisoblanadi"])
    ws.append([])
    head = ["№", "Sinf", "Sinf rahbari", "O'quvchilar soni", "Attestatsiya qilingan", "A'lochilar («5»)",
            "«4» va «5»", "«3» bilan", "«2» bilan (o'zlashtirmagan)", "O'zlashtirish, %", "Sifat, %", "Tekshiruv"]
    ws.append(head)
    for i in range(n):
        r = 5 + i
        ws.append([i + 1, "", "", None, None, None, None, None, None,
                   f'=IF(N(E{r})=0,"",ROUND((E{r}-I{r})/E{r}*100,1))',
                   f'=IF(N(E{r})=0,"",ROUND((F{r}+G{r})/E{r}*100,1))',
                   f'=IF(N(E{r})=0,"",IF(F{r}+G{r}+H{r}+I{r}=E{r},"töğri","yiğindi mos emas"))'])
    r1 = 4 + n
    ws.append(["", "Maktab bo'yicha", ""] + [f"=SUM({c}5:{c}{r1})" for c in "DEFGHI"]
              + [f'=IF(E{r1 + 1}=0,"",ROUND((E{r1 + 1}-I{r1 + 1})/E{r1 + 1}*100,1))',
                 f'=IF(E{r1 + 1}=0,"",ROUND((F{r1 + 1}+G{r1 + 1})/E{r1 + 1}*100,1))', ""])
    for col, w in (("A", 5), ("B", 8), ("C", 26), ("D", 11), ("E", 13), ("F", 11), ("G", 11), ("H", 11), ("I", 14),
                   ("J", 13), ("K", 11), ("L", 18)):
        ws.column_dimensions[col].width = w
    return 4, len(head), [(r1 + 1, r1 + 1)]


def _xl_olimpiada(ws, pr, Font, Fill, Al, Border, Side, get_column_letter):
    """Olimpiada (maktab bosqichi) natijalari: topshiriq ballari -> jami, o'rin (RANK) va g'olib belgisi."""
    n, t = 50, 5
    ws.append([f"{pr['maktab'] or BOSH} — fan olimpiadasi maktab bosqichi natijalari"])
    ws.append(["Fan:", "", "Sana:", "", "G'olib uchun minimal ball:", 30])
    ws.append([])
    head = ["№", "O'quvchining F.I.Sh.", "Sinf"] + [f"{i + 1}-topshiriq" for i in range(t)] + ["Jami ball", "O'rin", "Natija"]
    ws.append(head)
    a, b = get_column_letter(4), get_column_letter(3 + t)
    jc, oc = get_column_letter(4 + t), get_column_letter(5 + t)
    r1 = 4 + n
    for i in range(n):
        r = 5 + i
        ws.append([i + 1, "", ""] + [None] * t + [
            f'=IF(COUNT({a}{r}:{b}{r})=0,"",SUM({a}{r}:{b}{r}))',
            f'=IF({jc}{r}="","",RANK({jc}{r},${jc}$5:${jc}${r1}))',
            f'=IF({jc}{r}="","",IF(AND({oc}{r}<=3,{jc}{r}>=$F$2),"Ğolib ("&{oc}{r}&"-örin)","Iştirokçi"))'])
    ws.column_dimensions["A"].width = 5
    ws.column_dimensions["B"].width = 30
    ws.column_dimensions["C"].width = 7
    for k in range(t + 2):
        ws.column_dimensions[get_column_letter(4 + k)].width = 11
    ws.column_dimensions[get_column_letter(6 + t)].width = 18
    return 4, len(head), []


def _xl_jurnal(ws, pr, Font, Fill, Al, Border, Side, get_column_letter):
    """O'qituvchining baholar jurnali: o'quvchilar × 20 dars -> baholar soni, o'rtacha ball, chorak bahosi (formulalar)."""
    n, k = 35, 20
    ws.append([f"{pr['maktab'] or BOSH} — baholar jurnali"])
    ws.append(["Fan:", "", "Sinf:", "", "Chorak:", "", "O'qituvchi:", ""])
    ws.append([])
    head = ["№", "O'quvchining F.I.Sh."] + [f"{i + 1}-dars" for i in range(k)] + ["Baholar soni", "O'rtacha ball", "Chorak bahosi"]
    ws.append(head)
    a, b = get_column_letter(3), get_column_letter(2 + k)
    sc, oc = get_column_letter(3 + k), get_column_letter(4 + k)
    for i in range(n):
        r = 5 + i
        ws.append([i + 1, ""] + [None] * k + [f'=COUNT({a}{r}:{b}{r})', f'=IF({sc}{r}=0,"",ROUND(AVERAGE({a}{r}:{b}{r}),2))',
                                              f'=IF({sc}{r}=0,"",ROUND({oc}{r},0))'])
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 5, 28
    for j in range(k):
        ws.column_dimensions[get_column_letter(3 + j)].width = 6.5
    for col in (sc, oc, get_column_letter(5 + k)):
        ws.column_dimensions[col].width = 12
    return 4, len(head), []


EXCEL = {
    "xl_jurnal": ("Baholar jurnali — o'qituvchi uchun (Excel)", _xl_jurnal,
                  "35 o'quvchi, 20 dars: baholar soni, o'rtacha ball va chorak bahosi o'zi hisoblanadi"),
    "xl_chorak": ("Chorak yakuni o'zlashtirish hisoboti (Excel)", _xl_chorak,
                  "Sinflar kesimida a'lochi, «4-5», «3», «2» soni: o'zlashtirish va sifat foizi o'zi hisoblanadi"),
    "xl_olimpiada": ("Olimpiada natijalari — maktab bosqichi (Excel)", _xl_olimpiada,
                     "Topshiriq ballari kiritiladi: jami ball, o'rin va g'oliblar o'zi aniqlanadi"),
    "xl_bsb": ("BSB/ChSB natijalari tahlili (Excel)", _xl_bsb,
               "Baholarni kiritsangiz o'rtacha ball, o'zlashtirish va sifat foizi o'zi hisoblanadi: 35 o'quvchi, 6 fan"),
    "xl_davomat": ("Oylik davomat jurnali (Excel)", _xl_davomat,
                   "Har kunga s yoki q yozasiz: sababli, sababsiz va jami qoldirilgan kunlar o'zi sanaladi"),
    "xl_yuklama": ("O'qituvchilar dars yuklamasi — tarifikatsiya (Excel)", _xl_yuklama,
                   "Sinflar bo'yicha haftalik soatlar: jami soat va stavka o'zi hisoblanadi"),
    "xl_grafik": ("Nazorat ishlari grafigi (Excel)", _xl_grafik,
                  "Fan, sinf va choraklar bo'yicha BSB/ChSB sanalari jadvali"),
}
EXCEL_BOLIM = {"xl_jurnal": "oqituvchi"}  # qolganlari — «excel» (maktab rahbari)
for _k, (_n, _f, _t) in EXCEL.items():
    KATALOG[_k] = {"key": _k, "bolim": EXCEL_BOLIM.get(_k, "excel"), "nom": _n, "tavsif": _t, "ext": "xlsx", "lines": []}


def build_xlsx(key: str, pr: dict) -> bytes:
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = re.sub(r"[\[\]:*?/\\]", "-", yangi(EXCEL[key][0].split(" (")[0]))[:30]
    head_row, width, jami = EXCEL[key][1](ws, {**pr, "maktab": "⟦M⟧"}, Font, PatternFill, Alignment, Border, Side, get_column_letter)
    thin = Side(style="thin", color="9AA5B1")
    ws["A1"].font = Font(bold=True, size=13, color="1F3A8A")
    for row in ws.iter_rows():
        for c in row:
            if isinstance(c.value, str) and not c.value.startswith("="):
                c.value = yangi(c.value).replace("⟦M⟧", pr.get("maktab") or BOSH)
    for c in ws[head_row][:width]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3A8A")
        c.alignment = Alignment(wrap_text=True, horizontal="center", vertical="center")
    ws.row_dimensions[head_row].height = 34
    for row in ws.iter_rows(min_row=head_row, max_row=ws.max_row, max_col=width):
        for c in row:
            c.border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for a, b in jami:
        for row in ws.iter_rows(min_row=a, max_row=b, max_col=width):
            for c in row:
                c.font = Font(bold=True)
                c.fill = PatternFill("solid", fgColor="E8EEF7")
    ws.freeze_panes = ws.cell(row=head_row + 1, column=3)
    ws.page_setup.orientation = "landscape"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = f"{head_row}:{head_row}"
    out = BytesIO()
    wb.save(out)
    return out.getvalue()



# ---------------- Word ----------------
def _new_doc():
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name, st.font.size = FONT, Pt(13)
    st.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), FONT)
    sec = doc.sections[0]
    sec.page_height, sec.page_width = Cm(29.7), Cm(21)
    sec.left_margin, sec.right_margin, sec.top_margin, sec.bottom_margin = Cm(2.5), Cm(1.5), Cm(1.8), Cm(1.8)
    return doc


def _shade(cell, color="E8EEF7"):
    sh = OxmlElement("w:shd")
    sh.set(qn("w:val"), "clear")
    sh.set(qn("w:fill"), color)
    cell._tc.get_or_add_tcPr().append(sh)


def _qoy(text: str, pr: dict) -> str:
    def f(m):
        k = m.group(1)
        v = pr.get(k.lower()) or (pr.get("oquv_yili") if k.lower() == "oquv_yili" else "")
        if k.lower() == "yil":
            v = str(datetime.date.today().year)
        v = v or BOSH
        return v.upper() if k.isupper() and v != BOSH else v
    return re.sub(r"\{(\w+)\}", f, text)


def _par(doc, text="", size=13, bold=False, align=WD_ALIGN_PARAGRAPH.JUSTIFY, before=0, after=4, indent=True,
         italic=False, left=0.0):
    par = doc.add_paragraph()
    par.alignment = align
    pf = par.paragraph_format
    pf.space_before, pf.space_after, pf.line_spacing = Pt(before), Pt(after), 1.15
    if indent:
        pf.first_line_indent = Cm(1.0)
    if left:
        pf.left_indent = Cm(left)
    if text:
        r = par.add_run(text)
        r.font.size, r.font.bold, r.font.italic, r.font.name = Pt(size), bold, italic, FONT
    return par


def _table(doc, rows: list[list[str]]):
    w = max(len(r) for r in rows)
    t = doc.add_table(rows=0, cols=w)
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    # Ustun kengligi matn uzunligiga qarab (17 sm), «№» ustuni tor
    tor = [j for j in range(w) if rows[0][j:j + 1] == ["№"]]
    vazn = [min(max(len(r[j]) if j < len(r) else 0 for r in rows), 40) or 4 for j in range(w)]
    vazn = [max(v, 6) for v in vazn]
    qoldi = 17.0 - 1.0 * len(tor)
    eni = [1.0 if j in tor else qoldi * vazn[j] / sum(v for k, v in enumerate(vazn) if k not in tor) for j in range(w)]
    for i, r in enumerate(rows):
        cells = t.add_row().cells
        for j in range(w):
            cells[j].width = Cm(eni[j])
            cells[j].text = r[j] if j < len(r) else ""
            for par in cells[j].paragraphs:
                for run in par.runs:
                    run.font.size = Pt(11)
                    run.font.bold = i == 0
            if i == 0:
                _shade(cells[j])
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def build_docx(key: str, pr: dict) -> bytes:
    d = KATALOG[key]
    doc = _new_doc()
    L, C, RT = WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.RIGHT
    table: list[list[str]] = []
    for raw in d["lines"] + [""]:
        line = _qoy(raw if "@" in key else yangi(raw), pr)         # chet tilidagi hujjat (kalit@en) o'girilmaydi
        if line.startswith("|"):
            table.append([c.strip() for c in line.strip().strip("|").split("|")])
            continue
        if table:
            _table(doc, table)
            table = []
        if not line.strip():
            continue
        if line == "!tasdiq":
            for i, t in enumerate(("TASDIQLAYMAN", f"{pr.get('maktab') or BOSH} direktori",
                                   f"__________ {pr.get('direktor') or ''}".rstrip(), f"«___» __________ {datetime.date.today().year}-yil")):
                _par(doc, t, 12, i == 0, L, after=0, indent=False, left=9.5)
            _par(doc, "", after=6, indent=False)
        elif line == "!buyruq":
            _par(doc, (pr.get("maktab") or BOSH).upper(), 13, True, C, after=2, indent=False)
            _par(doc, "BUYRUQ", 15, True, C, before=6, after=6, indent=False)
            _par(doc, f"«___» __________ {datetime.date.today().year}-yil                                        № ______", 12, False, L,
                 after=10, indent=False)
        elif line.startswith("!bosh"):
            for _ in range(int(line[5:].strip() or 4)):
                _par(doc, "", after=0, indent=False)
        elif line == "!sahifa":
            doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        elif line.startswith("^^ "):
            _par(doc, line[3:], 18, True, C, before=4, after=6, indent=False)
        elif line.startswith("^ "):
            _par(doc, line[2:], 14, False, C, after=2, indent=False)
        elif line.startswith("## "):
            _par(doc, line[3:], 13, True, L, before=8, after=3, indent=False)
        elif line.startswith("# "):
            _par(doc, line[2:], 14, True, C, before=4, after=8, indent=False)
        elif line.startswith("- "):
            p = _par(doc, "– " + line[2:], 13, align=L, after=2, indent=False, left=0.6)
            p.paragraph_format.first_line_indent = Cm(-0.4)
        elif line.startswith("~ "):
            _par(doc, line[2:], 13, True, L, before=10, after=2, indent=False)
        elif line.startswith("> "):
            _par(doc, line[2:], 12, False, RT, after=2, indent=False)
        else:
            # chiziqli qator kengaytirilmaydi: uzun «____» so'zlar orasini ochib yuboradi
            _par(doc, line, 13, align=L if "____" in line else WD_ALIGN_PARAGRAPH.JUSTIFY)
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


# ---------------- Bot uchun ----------------
def profil(req: dict) -> dict:
    """Hujjatlar rekvizitlari (doc_req) -> shablon maydonlari."""
    return {"maktab": req.get("maktab") or "", "manzil": req.get("maktab_manzil") or "", "telefon": req.get("maktab_tel") or "",
            "direktor": req.get("direktor") or "", "oibdo": req.get("oibdo") or "", "oquv_yili": _oquv_yili()}


def build(key: str, req: dict) -> bytes:
    pr = profil(req)
    return build_xlsx(key, pr) if KATALOG[key]["ext"] == "xlsx" else build_docx(key, pr)


def nomi(key: str) -> str:
    d = KATALOG[key]
    return d["nom"] if "@" in key else yangi(d["nom"])


def korinish(key: str, req: dict) -> list:
    """Yuklamasdan oldin ilovada ko'rsatiladigan qatorlar: [[tur, matn], ...] (tur: h, s, t, p)."""
    d, pr, out = KATALOG[key], profil(req), []
    if d["ext"] == "xlsx":
        return [["p", yangi(d["tavsif"])]]
    for raw in d["lines"]:
        x = _qoy(raw if "@" in key else yangi(raw), pr).strip()
        if not x or x.startswith(("!bosh", "!sahifa")):
            continue
        if x == "!tasdiq":
            out.append(["s", "TASDIQLAYMAN — " + (pr["direktor"] or "direktor")])
        elif x == "!buyruq":
            out += [["h", pr["maktab"] or BOSH], ["h", "BUYRUQ"]]
        elif x.startswith(("# ", "^ ", "^^ ")):
            out.append(["h", x.lstrip("#^ ")])
        elif x.startswith("## "):
            out.append(["s", x[3:]])
        elif x.startswith("|"):
            out.append(["t", " · ".join(c.strip() for c in x.strip("|").split("|") if c.strip()) or "—"])
        else:
            out.append(["p", ("– " + x[2:]) if x.startswith("- ") else x[2:] if x[:2] in ("~ ", "> ") else x])
    return out


_api: list = []


def katalog() -> list:
    """[{key, name, desc, grp, items: [{key, name, desc, ext}]}] — bir marta hisoblanadi."""
    if not _api:
        for k, (n, t, g) in BOLIMLAR.items():
            items = [{"key": d["key"], "name": nomi(d["key"]), "desc": yangi(d["tavsif"]), "ext": d["ext"]}
                     for d in KATALOG.values() if d["bolim"] == k and not d.get("nusxa")]
            if items:
                _api.append({"key": k, "name": yangi(n), "desc": yangi(t), "grp": yangi(g), "items": items})
    return _api
