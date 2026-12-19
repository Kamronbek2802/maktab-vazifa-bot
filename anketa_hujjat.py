"""📋 O'quvchi anketasi: Word (bitta bola) va Excel (butun sinf — to'ldirib qayta yuklanadi). Bazaga tegmaydi.

ank — [(kalit, nomi, [(kalit, yorliq, turi, ota-ona ko'radimi)])]. Kiritilgan matnlar o'zgartirilmaydi.
"""
import re
from datetime import date, datetime
from io import BytesIO

from huquqiy import W, kun


def _dmy(iso) -> str:
    try:
        return datetime.strptime(iso, "%Y-%m-%d").strftime("%d.%m.%Y")
    except (TypeError, ValueError):
        return iso or ""


def word(name: str, group: str, ank: list, data: dict, req: dict, blank: bytes = None) -> bytes:
    w = W(blank)
    w.page(req, True)
    w.title("ÖQUVÇI ANKETASI")
    w.kv([("Öquvçi", name), ("Sinf", group)])
    for key, title, fields in ank:
        w.h(title.split(" ", 1)[-1])
        rows = [(lab, _dmy(data.get(k)) if typ == "date" else data.get(k)) for k, lab, typ, _ in fields]
        if key == "boshqa":
            rows += [(a, v) for a, v in data.get("extra") or []]
        w.kv(rows)
    w.p(f"Sana: {kun(date.today())}", "l", before=6)
    w.sign([("Sinf koordinatori", ""), ("Ota-onasi", "")])
    return w.out()


def excel(ank: list, rows: list) -> bytes:
    """rows — [(ID, ism, anketa)]."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = Workbook()
    ws = wb.active
    ws.title = "Anketa"
    cols = [(k, lab, typ) for _, _, fs in ank for k, lab, typ, _ in fs]
    for j, (lab, w) in enumerate([("ID", 8), ("Öquvçi", 28)] + [(c[1], 30 if c[2] == "long" else 22) for c in cols], 1):
        c = ws.cell(1, j, lab)
        c.font, c.fill = Font(name="Arial", bold=True, color="FFFFFF", size=10), PatternFill("solid", fgColor="C25F00")
        c.alignment = Alignment(wrap_text=True, vertical="center")
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.row_dimensions[1].height = 42
    for i, (cid, nm, d) in enumerate(rows, 2):
        for j, v in enumerate([cid, nm] + [_dmy(d.get(k)) if typ == "date" else d.get(k) or "" for k, _, typ in cols], 1):
            c = ws.cell(i, j)
            if j > 1:
                c.number_format = "@"                          # telefon va sana matn bo'lib qoladi
            if v != "":
                c.value = v
                if j > 1:
                    c.data_type = "s"                          # «=» bilan boshlangan matn formula bo'lmasin
            c.font, c.alignment = Font(name="Arial", size=10), Alignment(wrap_text=True, vertical="top")
    j = next((i for i, c in enumerate(cols, 3) if c[2] == "sel"), None)
    if j and rows:
        dv = DataValidation(type="list", formula1='"Öğil bola,Qiz bola"', allow_blank=True)
        ws.add_data_validation(dv)
        dv.add(f"{get_column_letter(j)}2:{get_column_letter(j)}{len(rows) + 1}")
    ws.freeze_panes = "C2"
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def read(data: bytes, ank: list) -> list:
    """[(ID | None, ism, {kalit: qiymat})]. Ustunlar sarlavhasi bo'yicha topiladi — tartibi o'zgarsa ham bo'ladi."""
    from openpyxl import load_workbook

    def norm(s):
        return re.sub(r"\s+", " ", str(s or "")).strip().lower()

    def s(v):
        if isinstance(v, (datetime, date)):
            return v.strftime("%d.%m.%Y")
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        return str(v if v is not None else "").strip()
    labs = {norm(lab): k for _, _, fs in ank for k, lab, _, _ in fs}
    ws = load_workbook(BytesIO(data), read_only=True, data_only=True).worksheets[0]
    it = ws.iter_rows(values_only=True, max_row=400, max_col=80)
    head = [norm(h) for h in next(it)]
    ci, cn = head.index("id") if "id" in head else None, head.index("öquvçi")
    pos = {j: labs[h] for j, h in enumerate(head) if h in labs}
    if not pos:
        raise ValueError("ustunlar topilmadi")
    out = []
    for r in it:
        vals = {k: s(r[j]) for j, k in pos.items() if j < len(r) and s(r[j])}
        nm, rid = s(r[cn]), s(r[ci]) if ci is not None else ""
        if (nm or rid) and vals:
            out.append((int(rid) if rid.isdigit() else None, nm, vals))
    return out
