"""Attachment builders for isolated alert events (no scraper dependencies)."""
from io import BytesIO
from typing import Iterable, Mapping

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill


def rows_to_excel(rows: Iterable[Mapping], sheet_name: str = "Alert details") -> BytesIO:
    rows = list(rows)
    columns = list(dict.fromkeys(key for row in rows for key in row))
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = sheet_name[:31]
    sheet.append(columns or ["Details"])
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1E5AA8")
    for row in rows:
        sheet.append([row.get(column, "") for column in columns])
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for column in sheet.columns:
        letter = column[0].column_letter
        sheet.column_dimensions[letter].width = min(60, max(12, max(len(str(cell.value or "")) for cell in column) + 2))
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output
