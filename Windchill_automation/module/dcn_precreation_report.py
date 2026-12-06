"""Create the auditable workbook that precedes automated DCN creation."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo


REPORT_DIR = Path(__file__).resolve().parents[2] / "outputs" / "windchill_automation" / "dcn_precreation"


def generate_precreation_report(*, report_id, job_id, environment, product, cn_name, fields,
                                included, excluded=None, not_found=None, source_name=""):
    """Write and return an XLSX snapshot of exactly what the DCN will use."""
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", cn_name or "DCN").strip("_")[:60]
    path = REPORT_DIR / f"{report_id}_{safe_name or 'DCN'}.xlsx"

    workbook = Workbook()
    summary = workbook.active
    summary.title = "DCN Summary"
    rows = [
        ("Report number", report_id),
        ("Report generated", datetime.now().astimezone().isoformat(timespec="seconds")),
        ("Job ID", job_id), ("Environment", environment), ("Product", product),
        ("DCN name", cn_name), ("Source workbook", source_name or ""),
        ("Included objects", len(included or [])),
        ("Excluded objects", len(excluded or [])),
        ("Not found", len(not_found or [])),
    ]
    rows.extend((key.replace("_", " ").title(), value) for key, value in (fields or {}).items())
    summary.append(["Field", "Value"])
    for row in rows:
        summary.append(list(row))
    _style_sheet(summary, widths=(28, 90), table_name="DcnSummary")

    objects = workbook.create_sheet("Object Routing")
    is_np = "stage np dcn" in str((fields or {}).get("template") or "").casefold()
    objects.append(["Part Number", "Revision", "Version", "Lifecycle State", "Context", "DCN Action", "Expected Outcome", "Disposition"])
    for part in included or []:
        objects.append([
            part.get("number", ""), part.get("revision", ""), part.get("version", ""),
            part.get("state", ""), part.get("context", ""),
            "Add to Resulting Objects" if part.get("action") == "resulting" else "Revise to Resulting Objects",
            "P - Non Production" if is_np else "",
            "Included",
        ])
    for part in excluded or []:
        objects.append([
            part.get("number", ""), part.get("revision", ""), part.get("version", ""),
            part.get("state", ""), part.get("context", ""), "Do not use in current DCN", "No change",
            part.get("exclusion_reason", "Excluded"),
        ])
    for number in not_found or []:
        objects.append([number, "", "", "Not found", "", "Do not use", "No change", "Not found in Windchill"])
    _style_sheet(objects, widths=(22, 12, 16, 28, 28, 30, 24, 42), table_name="DcnObjectRouting")

    workbook.save(path)
    return str(path)


def _style_sheet(sheet, *, widths, table_name):
    header_fill = PatternFill("solid", fgColor="1F4E78")
    for cell in sheet[1]:
        cell.font = Font(color="FFFFFF", bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(vertical="center")
    sheet.freeze_panes = "A2"
    for index, width in enumerate(widths, 1):
        sheet.column_dimensions[chr(64 + index)].width = width
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    if sheet.max_row >= 2:
        # A table already owns an AutoFilter for its range.  Adding a second,
        # worksheet-level AutoFilter over the same cells makes desktop Excel
        # report that the workbook contains content it must repair.
        table = Table(displayName=table_name, ref=sheet.dimensions)
        table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
        sheet.add_table(table)
