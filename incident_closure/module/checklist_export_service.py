"""
checklist_export_service.py
============================
Exports an incident's checklist (checklist/module/checklist_service.py) to
a standalone .xlsx for the closure zip — the checklist module itself has no
export today, only the live popup UI.
"""

from io import BytesIO

STATE_LABELS = {"pending": "Pending", "pass": "Pass", "fail": "Fail", "na": "N/A"}
STATE_HEX    = {"pending": "F5F5F5", "pass": "C8E6C9", "fail": "FFCDD2", "na": "E0E0E0"}


def build_checklist_xlsx_bytes(incident_id: str, incident_title: str = "",
                                incident_type: str = "general") -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import PatternFill, Font, Alignment, Border, Side

    from checklist.module import checklist_service as svc

    record = svc.get_checklist(incident_id)
    if not record:
        record = svc.ensure_checklist(incident_id, incident_title, incident_type)
    summary = svc.summary(record)

    wb = Workbook()
    ws = wb.active
    ws.title = "Checklist"

    thin   = Side(style="thin", color="CCCCCC")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    def fill(hex_color):
        return PatternFill(fill_type="solid", fgColor=hex_color)

    def font(bold=False, color="000000", size=10):
        return Font(bold=bold, color=color, size=size, name="Segoe UI")

    def left():
        return Alignment(horizontal="left", vertical="center", wrap_text=True)

    def center():
        return Alignment(horizontal="center", vertical="center", wrap_text=True)

    ws.row_dimensions[1].height = 26
    title_cell = ws.cell(row=1, column=1, value=f"Incident Checklist — {incident_id}")
    title_cell.font = Font(bold=True, size=13, color="FFFFFF", name="Segoe UI")
    title_cell.fill = fill("1E2A3A")
    title_cell.alignment = left()
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=4)

    subtitle = (f"{incident_title or ''}  ·  {summary['percent_complete']}% complete "
                f"({summary['pass']} pass / {summary['fail']} fail / "
                f"{summary['na']} n-a / {summary['pending']} pending)")
    ws.row_dimensions[2].height = 18
    sub_cell = ws.cell(row=2, column=1, value=subtitle)
    sub_cell.font = font(size=9, color="555555")
    sub_cell.alignment = left()
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=4)

    headers = ["Check Item", "State", "Comment", "Custom"]
    ws.row_dimensions[3].height = 20
    for ci, h in enumerate(headers, start=1):
        c = ws.cell(row=3, column=ci, value=h)
        c.font = font(bold=True, color="FFFFFF")
        c.fill = fill("2C3E50")
        c.alignment = center()
        c.border = border

    ws.column_dimensions["A"].width = 55
    ws.column_dimensions["B"].width = 12
    ws.column_dimensions["C"].width = 45
    ws.column_dimensions["D"].width = 10

    row = 4
    for section in record.get("sections", []):
        ws.row_dimensions[row].height = 18
        label_cell = ws.cell(row=row, column=1, value=section.get("label", ""))
        label_cell.font = font(bold=True, color="FFFFFF")
        label_cell.fill = fill("546E7A")
        label_cell.alignment = left()
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=4)
        row += 1

        for item in section.get("items", []):
            state = item.get("state", "pending")
            vals = [item.get("text", ""), STATE_LABELS.get(state, state),
                    item.get("comment", ""), "Yes" if item.get("custom") else ""]
            for ci, v in enumerate(vals, start=1):
                c = ws.cell(row=row, column=ci, value=v)
                c.alignment = left() if ci in (1, 3) else center()
                c.font = font(size=9)
                c.border = border
            ws.cell(row=row, column=2).fill = fill(STATE_HEX.get(state, "FFFFFF"))
            row += 1

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()
