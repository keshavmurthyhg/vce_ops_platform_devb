"""Durable Excel history for DCNs created by Windchill automation."""
import json
import os
import tempfile
import threading
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo


DCN_HISTORY_PATH = Path(__file__).resolve().parents[2] / "data" / "history" / "windchill_created_dcns.xlsx"
SHEET_NAME = "Created DCNs"
HEADERS = [
    "Created At", "DCN Number", "Name", "Environment", "Product", "DCN URL",
    "Change Summary", "Source Workbook", "Requested Parts", "Found Count",
    "Not Found Parts", "Part Contexts", "Change Task Details", "Status", "Job ID",
]
_history_lock = threading.Lock()


def _joined(values):
    return ", ".join(str(value) for value in (values or []) if str(value or "").strip())


def _new_workbook():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = SHEET_NAME
    sheet.append(HEADERS)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:O1"
    sheet.sheet_view.showGridLines = False
    header_fill = PatternFill("solid", fgColor="1F4E78")
    for cell in sheet[1]:
        cell.font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
    widths = [20, 16, 42, 13, 25, 48, 48, 34, 48, 12, 32, 32, 48, 13, 13]
    for index, width in enumerate(widths, 1):
        sheet.column_dimensions[chr(64 + index)].width = width
    return workbook


def record_created_dcn(result, *, job_id="", source_name="", part_numbers=None, path=None):
    """Append or update one successfully created DCN and return the workbook path."""
    if not result or not result.get("success"):
        return None
    number = str(result.get("cn_number") or "").strip()
    if not number or number.casefold() == "auto-generated":
        return None
    target = Path(path or DCN_HISTORY_PATH)
    target.parent.mkdir(parents=True, exist_ok=True)
    with _history_lock:
        workbook = load_workbook(target) if target.exists() else _new_workbook()
        sheet = workbook[SHEET_NAME]
        key = (str(result.get("environment") or "").casefold(), number.casefold())
        row_index = None
        for row in range(2, sheet.max_row + 1):
            if (str(sheet.cell(row, 4).value or "").casefold(), str(sheet.cell(row, 2).value or "").casefold()) == key:
                row_index = row
                break
        created_at = result.get("created_at")
        if not isinstance(created_at, datetime):
            try:
                created_at = datetime.fromisoformat(str(created_at))
            except (TypeError, ValueError):
                created_at = datetime.now().astimezone().replace(tzinfo=None)
        if created_at.tzinfo is not None:
            created_at = created_at.astimezone().replace(tzinfo=None)
        values = [
            created_at, number,
            str(result.get("cn_name") or ""), str(result.get("environment") or ""),
            str(result.get("product") or ""), str(result.get("cn_url") or result.get("environment_url") or ""),
            str(result.get("change_summary") or ""), str(source_name or result.get("source_name") or ""),
            _joined(part_numbers or result.get("requested_parts")), result.get("found_count", ""),
            _joined(result.get("not_found")), _joined(result.get("part_contexts")),
            json.dumps(result.get("change_task") or {}, ensure_ascii=False, default=str),
            "Created", str(job_id or ""),
        ]
        if row_index:
            for column, value in enumerate(values, 1):
                sheet.cell(row_index, column, value)
        else:
            sheet.append(values)
            row_index = sheet.max_row
        sheet.cell(row_index, 1).number_format = "yyyy-mm-dd hh:mm:ss"
        sheet.cell(row_index, 2).number_format = "@"
        url_cell = sheet.cell(row_index, 6)
        if url_cell.value:
            url_cell.hyperlink = str(url_cell.value)
            url_cell.style = "Hyperlink"
        for cell in sheet[row_index]:
            cell.font = Font(name="Arial", size=10, color=cell.font.color)
            cell.alignment = Alignment(vertical="top", wrap_text=cell.column in {3, 6, 7, 8, 9, 11, 12, 13})
        if "DcnHistoryTable" not in sheet.tables:
            table = Table(displayName="DcnHistoryTable", ref=f"A1:O{sheet.max_row}")
            table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
            sheet.add_table(table)
        else:
            sheet.tables["DcnHistoryTable"].ref = f"A1:O{sheet.max_row}"
        handle = tempfile.NamedTemporaryFile(prefix="dcn_history_", suffix=".xlsx", dir=target.parent, delete=False)
        temp_path = Path(handle.name)
        handle.close()
        try:
            workbook.save(temp_path)
            os.replace(temp_path, target)
        finally:
            if temp_path.exists():
                temp_path.unlink()
    return str(target)


def ensure_dcn_history(path=None):
    """Create the formatted history workbook if it does not exist."""
    target = Path(path or DCN_HISTORY_PATH)
    if target.exists():
        return str(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    workbook = _new_workbook()
    workbook.save(target)
    return str(target)


def remove_created_dcn(number, environment, path=None):
    """Remove one exact environment/number history row and return whether it existed."""
    target = Path(path or DCN_HISTORY_PATH)
    if not target.exists():
        return False
    key = (str(environment or "").casefold(), str(number or "").casefold())
    with _history_lock:
        workbook = load_workbook(target)
        sheet = workbook[SHEET_NAME]
        row_index = next((
            row for row in range(2, sheet.max_row + 1)
            if (
                str(sheet.cell(row, 4).value or "").casefold(),
                str(sheet.cell(row, 2).value or "").casefold(),
            ) == key
        ), None)
        if row_index is None:
            workbook.close()
            return False
        sheet.delete_rows(row_index, 1)
        if "DcnHistoryTable" in sheet.tables:
            sheet.tables["DcnHistoryTable"].ref = f"A1:O{max(1, sheet.max_row)}"
        handle = tempfile.NamedTemporaryFile(
            prefix="dcn_history_", suffix=".xlsx", dir=target.parent, delete=False
        )
        temp_path = Path(handle.name)
        handle.close()
        try:
            workbook.save(temp_path)
            os.replace(temp_path, target)
        finally:
            workbook.close()
            if temp_path.exists():
                temp_path.unlink()
    return True


def load_dcn_history(path=None, limit=100):
    """Return newest recorded DCNs as JSON-safe dictionaries."""
    target = Path(path or DCN_HISTORY_PATH)
    if not target.exists():
        return []
    with _history_lock:
        workbook = load_workbook(target, data_only=True, read_only=True)
        sheet = workbook[SHEET_NAME]
        rows = []
        for values in sheet.iter_rows(min_row=2, values_only=True):
            if not values[1]:
                continue
            created = values[0]
            rows.append({
                "created_at": created.isoformat(sep=" ", timespec="seconds") if isinstance(created, datetime) else str(created or ""),
                "number": str(values[1] or ""), "name": str(values[2] or ""),
                "environment": str(values[3] or ""), "product": str(values[4] or ""),
                "url": str(values[5] or ""), "change_summary": str(values[6] or ""),
                "source_name": str(values[7] or ""), "requested_parts": str(values[8] or ""),
                "found_count": values[9] if values[9] is not None else "",
                "not_found": str(values[10] or ""), "part_contexts": str(values[11] or ""),
                "status": str(values[13] or ""), "job_id": str(values[14] or ""),
            })
        workbook.close()
    rows.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return rows[:max(0, int(limit))]
