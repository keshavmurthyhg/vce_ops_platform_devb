# =============================================================================
#  COMMAND CENTER — UNIFIED WORK QUEUE DOWNLOADABLE REPORT
#  command_center/module/report_service.py
#
#  Builds a styled .xlsx of whatever rows the browser currently has
#  filtered (so downloading always matches what's on screen — active
#  filters and all), with clickable ID hyperlinks. Styling mirrors
#  gantt/gantt_routes.py's export_closed_excel() so exports across the
#  platform look like one system.
# =============================================================================

from datetime import date
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
from openpyxl.utils import get_column_letter


_THIN = Side(style="thin", color="CCCCCC")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)

_COLUMNS = [
    ("source", "Source", 10),
    ("type", "Type", 12),
    ("id", "ID", 16),
    ("title", "Title", 55),
    ("owner", "Owner", 22),
    ("status", "Status", 20),
    ("created_by", "Created By", 22),
    ("created", "Created Date", 14),
]


def _fill(hex_color):
    return PatternFill(fill_type="solid", fgColor=hex_color)


def _font(bold=False, color="000000", size=10, underline=None):
    return Font(bold=bold, color=color, size=size, name="Segoe UI", underline=underline)


def _left():
    return Alignment(horizontal="left", vertical="center", wrap_text=True)


def _center():
    return Alignment(horizontal="center", vertical="center", wrap_text=True)


def build_queue_report(rows):
    """rows: list of unified-queue-shaped dicts (source/type/id/url/title/
    owner/status/created_by/created), already filtered by the caller —
    this function only formats, it never re-filters."""

    today = date.today()

    wb = Workbook()
    ws = wb.active
    ws.title = "Unified Work Queue"

    title_cell = ws.cell(
        row=1, column=1,
        value=f"Command Center — Unified Work Queue — Generated {today.strftime('%d %b %Y')} — {len(rows)} rows"
    )
    title_cell.font = Font(bold=True, size=13, color="FFFFFF", name="Segoe UI")
    title_cell.fill = _fill("1E2A3A")
    title_cell.alignment = _left()
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(_COLUMNS))
    ws.row_dimensions[1].height = 28

    ws.row_dimensions[2].height = 20
    for ci, (_, label, _width) in enumerate(_COLUMNS, start=1):
        c = ws.cell(row=2, column=ci, value=label)
        c.font = _font(bold=True, color="FFFFFF")
        c.fill = _fill("2C3E50")
        c.alignment = _center()
        c.border = _BORDER

    for ci, (_, _label, width) in enumerate(_COLUMNS, start=1):
        ws.column_dimensions[get_column_letter(ci)].width = width

    title_col_index = next(i for i, (key, _, _) in enumerate(_COLUMNS, start=1) if key == "title")
    id_col_index = next(i for i, (key, _, _) in enumerate(_COLUMNS, start=1) if key == "id")

    row_idx = 3
    for row in rows:
        ws.row_dimensions[row_idx].height = 18
        for ci, (key, _label, _width) in enumerate(_COLUMNS, start=1):
            c = ws.cell(row=row_idx, column=ci, value=row.get(key, ""))
            c.alignment = _left() if ci == title_col_index else _center()
            c.font = _font(size=9)
            c.border = _BORDER

        url = row.get("url")
        if url:
            id_cell = ws.cell(row=row_idx, column=id_col_index)
            id_cell.hyperlink = url
            id_cell.font = _font(size=9, color="1565C0", underline="single")

        row_idx += 1

    ws.freeze_panes = "A3"

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
