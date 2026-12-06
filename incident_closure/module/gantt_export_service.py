"""
gantt_export_service.py
========================
Builds a Gantt-report .xlsx scoped to one incident and its linked items
(vendor tickets / Azure bugs & stories / support emails) — the closure
zip's "gantt" artifact, as opposed to the full-board reports in
gantt/gantt_routes.py (export_excel / export_closed_excel).
"""

from datetime import date
from io import BytesIO

_CAT_LABELS = {
    "incident":      "Incident",
    "vendor_ticket": "Vendor Ticket",
    "azure":         "Azure Bug/Story",
    "support":       "Support Email",
}
_CAT_HEX = {
    "incident": "FFCDD2", "vendor_ticket": "CCF2F4",
    "azure": "BBDEFB", "support": "C8E6C9",
}
_STATUS_LABELS = {
    "open": "Open", "in_progress": "In Progress",
    "resolved": "Resolved", "blocked": "On Hold",
}


def _row_for(item: dict) -> list:
    cat = item.get("category", "")
    return [
        _CAT_LABELS.get(cat, cat.title()),
        item.get("title", ""),
        item.get("integration_name") or item.get("ref", ""),
        item.get("ref_url", ""),
        _STATUS_LABELS.get(item.get("status", ""), item.get("status", "")),
        item.get("priority", ""),
        item.get("owner", ""),
        item.get("start_date", ""),
        item.get("end_date") or date.today().isoformat(),
    ]


def build_incident_gantt_xlsx_bytes(incident_item: dict, linked: dict) -> bytes:
    """`linked` is the dict returned by linkage_service.find_linked_items():
    {'vendor_tickets': [...], 'azure_items': [...], 'support_emails': [...]}"""
    from openpyxl import Workbook
    from openpyxl.styles import PatternFill, Font, Alignment, Border, Side

    wb = Workbook()
    ws = wb.active
    ws.title = "Incident Report"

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

    incident_ref = incident_item.get("ref", "")
    ws.row_dimensions[1].height = 26
    title_cell = ws.cell(row=1, column=1,
                          value=f"Incident Closure Report — {incident_ref}")
    title_cell.font = Font(bold=True, size=13, color="FFFFFF", name="Segoe UI")
    title_cell.fill = fill("1E2A3A")
    title_cell.alignment = left()
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=9)

    headers = ["Category", "Item / Title", "Ref #", "Ref URL", "Status",
               "Priority", "Owner", "Start Date", "End Date"]
    ws.row_dimensions[2].height = 20
    for ci, h in enumerate(headers, start=1):
        c = ws.cell(row=2, column=ci, value=h)
        c.font = font(bold=True, color="FFFFFF")
        c.fill = fill("2C3E50")
        c.alignment = center()
        c.border = border

    col_widths = [16, 45, 16, 32, 12, 10, 20, 12, 12]
    from openpyxl.utils import get_column_letter
    for idx, w in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w

    rows = (
        [incident_item]
        + linked.get("vendor_tickets", [])
        + linked.get("azure_items", [])
        + linked.get("support_emails", [])
    )

    row_idx = 3
    for item in rows:
        cat = item.get("category", "")
        row_fill = fill(_CAT_HEX.get(cat, "F5F5F5"))
        vals = _row_for(item)
        for ci, v in enumerate(vals, start=1):
            c = ws.cell(row=row_idx, column=ci, value=v)
            c.fill = row_fill
            c.alignment = left() if ci == 2 else center()
            c.font = font(size=9)
            c.border = border

        ref_url = item.get("ref_url", "")
        if ref_url:
            url_cell = ws.cell(row=row_idx, column=4)
            url_cell.hyperlink = ref_url
            url_cell.font = Font(size=9, color="1565C0", underline="single", name="Segoe UI")

        row_idx += 1

    # ── Sheet 2: daily progress notes for the incident + linked items ────────
    ws2 = wb.create_sheet("Progress Notes")
    h2 = ["Date", "Category", "Item / Title", "Ref #", "Note Status", "Progress Note"]
    ws2.row_dimensions[1].height = 20
    for ci, h in enumerate(h2, start=1):
        c = ws2.cell(row=1, column=ci, value=h)
        c.font = font(bold=True, color="FFFFFF")
        c.fill = fill("2C3E50")
    for col, w in zip("ABCDEF", [12, 18, 40, 16, 14, 60]):
        ws2.column_dimensions[col].width = w

    notes_rows = []
    for item in rows:
        cat_label = _CAT_LABELS.get(item.get("category", ""), item.get("category", ""))
        for d_str, prog in (item.get("daily_progress") or {}).items():
            notes_rows.append((
                d_str, cat_label, item.get("title", ""),
                item.get("integration_name") or item.get("ref", ""),
                _STATUS_LABELS.get(prog.get("status", ""), prog.get("status", "")),
                prog.get("comment", ""),
            ))
    for r in sorted(notes_rows, reverse=True):
        ws2.append(r)

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()
