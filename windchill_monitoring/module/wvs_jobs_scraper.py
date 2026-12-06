"""Sequential WM automation for all WVS job collectors.

Runs the detailed WVS queue collector first, followed by the Ready and
Executing queue-name summaries.  The existing KPI continues to use the
detailed collector's Windchill grid totals; the summaries are presentation
data for the Active WVS Jobs dashboard card.
"""
from __future__ import annotations

import json
import os
import shutil
import time
from datetime import datetime, timezone

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from windchill_monitoring.module.combined_wvs_summary_scraper import scrape_wvs_summaries
from windchill_monitoring.module.ready_jobs_scraper import configured_applications
from windchill_monitoring.module.wvs_queue_scraper import WVS_HISTORY_CSV, scrape_wvs_queue_live
from windchill_monitoring.module.edge_manager import build_driver, fresh_edge_for_tracker
from common.utils.timezones import berlin_timestamp


WVS_SUMMARY_JSON = os.path.join(os.path.dirname(WVS_HISTORY_CSV), "wvs_job_summary.json")
WVS_SUMMARY_OLD_JSON = os.path.join(os.path.dirname(WVS_HISTORY_CSV), "wvs_job_summary_old.json")
WVS_SUMMARY_HISTORY_XLSX = os.path.join(os.path.dirname(WVS_HISTORY_CSV), "wvs_job_summary_history.xlsx")
WVS_MONITOR_URL = (
    "https://vcewindchill.got.volvo.net/Windchill/ptc1/wvs/queueMonitorMain"
    "?containerOid=OR:wt.inf.container.OrgContainer:4678&u8=1"
)
WVS_HISTORY_CUTOVER_DATE = "2026-11-12"
WVS_HISTORY_FIXED_COLUMNS = ("Captured At (Europe/Berlin)", "Data Status")


@fresh_edge_for_tracker(WVS_MONITOR_URL)
def _wait_for_locked_workbook_to_close(timeout=600):
    """Pause in Edge until the operator acknowledges the locked workbook."""
    driver = build_driver()
    message = (
        "WVS history Excel is open and cannot be updated.\n\n"
        "Close wvs_job_summary_history.xlsx, then click OK to continue."
    )
    driver.execute_script("window.alert(arguments[0]);", message)
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            driver.switch_to.alert.text
        except Exception:
            return
        time.sleep(0.5)
    raise TimeoutError("Timed out waiting for the WVS history workbook to be closed")


def _grid_counts(rows):
    counts = {}
    clean_rows = []
    for index, row in enumerate(rows or []):
        item = dict(row)
        if index == 0:
            counts = item.pop("_grid_counts", {}) or {}
        clean_rows.append(item)
    if not counts:
        from windchill_monitoring.module.wvs_snapshot_counts import load_snapshot
        counts = load_snapshot(WVS_HISTORY_CSV).get("counts", {})
    return clean_rows, counts


def _merge_queue_summary(ready, executing):
    ready_by_name = {
        str(row.get("application", "")): int(row.get("ready_jobs", 0) or 0)
        for row in ready.get("details", [])
    }
    executing_by_name = {
        str(row.get("application", "")): int(row.get("executing_jobs", 0) or 0)
        for row in executing.get("details", [])
    }
    names = list(configured_applications())
    names.extend(sorted((set(ready_by_name) | set(executing_by_name)) - set(names)))
    return [
        {
            "queue_name": name,
            "ready_jobs": ready_by_name.get(name, 0),
            "executing_jobs": executing_by_name.get(name, 0),
        }
        for name in names
    ]


def _archive_legacy_summary():
    """Preserve the pre-XLSX latest snapshot once, without breaking readers."""
    if os.path.exists(WVS_SUMMARY_JSON) and not os.path.exists(WVS_SUMMARY_OLD_JSON):
        try:
            with open(WVS_SUMMARY_JSON, encoding="utf-8") as handle:
                legacy = json.load(handle)
            legacy = {**legacy, "schema_version": 1, "data_status": "old"}
            with open(WVS_SUMMARY_OLD_JSON, "w", encoding="utf-8") as handle:
                json.dump(legacy, handle, indent=2)
        except (json.JSONDecodeError, OSError, TypeError):
            shutil.copy2(WVS_SUMMARY_JSON, WVS_SUMMARY_OLD_JSON)


def _style_wvs_history_sheet(sheet):
    sheet.freeze_panes = "C2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(sheet.max_column)}{sheet.max_row}"
    sheet.sheet_view.showGridLines = False
    for cell in sheet[1]:
        cell.fill = PatternFill("solid", fgColor="366487")
        cell.font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    sheet.column_dimensions["A"].width = 29
    sheet.column_dimensions["B"].width = 14
    for column in range(3, sheet.max_column + 1):
        sheet.column_dimensions[get_column_letter(column)].width = 18
    for row in sheet.iter_rows(min_row=2, min_col=3):
        for cell in row:
            cell.number_format = "#,##0"


def _convert_legacy_wvs_history(sheet):
    """Transpose the old queue-per-row layout without losing its history."""
    headers = [cell.value for cell in sheet[1]]
    if headers[:6] != [
        "Captured At (UTC)", "Data Status", "Queue Name",
        "Ready Jobs", "Executing Jobs", "Total Active Jobs",
    ]:
        # The current wide layout previously retained UTC values.  Convert it
        # in place once so old and new rows share the same EU-local contract.
        if headers and headers[0] == "Captured At (UTC)":
            sheet.cell(1, 1, WVS_HISTORY_FIXED_COLUMNS[0])
            for row in range(2, sheet.max_row + 1):
                value = sheet.cell(row, 1).value
                if value:
                    sheet.cell(row, 1, berlin_timestamp(value))
        return
    snapshots = {}
    queue_names = []
    for captured_at, status, queue_name, _ready, _executing, active in sheet.iter_rows(
        min_row=2, max_col=6, values_only=True
    ):
        if not captured_at or not queue_name:
            continue
        snapshot = snapshots.setdefault(str(captured_at), {"status": status or "Current", "values": {}})
        name = str(queue_name)
        if name == "TOTAL":
            snapshot["totals"] = (int(_ready or 0), int(_executing or 0), int(active or 0))
        else:
            if name not in queue_names:
                queue_names.append(name)
            snapshot["values"][name] = (int(_ready or 0), int(_executing or 0))
    sheet.delete_rows(1, sheet.max_row)
    queue_columns = [label for name in queue_names for label in (f"{name} Ready", f"{name} Executing")]
    sheet.append((*WVS_HISTORY_FIXED_COLUMNS, *queue_columns, "Ready Total", "Executing Total", "Total Active Jobs"))
    for captured_at, snapshot in snapshots.items():
        values = [value for name in queue_names for value in snapshot["values"].get(name, (0, 0))]
        ready_total = sum(values[::2])
        executing_total = sum(values[1::2])
        totals = snapshot.get("totals", (ready_total, executing_total, ready_total + executing_total))
        sheet.append((berlin_timestamp(captured_at), snapshot["status"], *values, *totals))


def _append_wvs_history_xlsx(summary):
    """Append one collection as a timestamp row with queues in columns."""
    captured_at = str(summary.get("captured_at") or "")
    if not captured_at or captured_at[:10] < WVS_HISTORY_CUTOVER_DATE:
        return
    path = WVS_SUMMARY_HISTORY_XLSX
    if os.path.exists(path):
        workbook = load_workbook(path)
        sheet = workbook["WVS Job History"]
        _convert_legacy_wvs_history(sheet)
    else:
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "WVS Job History"
        queue_names = [str(row.get("queue_name", "")) for row in summary.get("queue_summary") or []]
        queue_columns = [label for name in queue_names for label in (f"{name} Ready", f"{name} Executing")]
        sheet.append((*WVS_HISTORY_FIXED_COLUMNS, *queue_columns, "Ready Total", "Executing Total", "Total Active Jobs"))
    captured_at_berlin = berlin_timestamp(captured_at)
    if any(sheet.cell(row, 1).value == captured_at_berlin for row in range(2, sheet.max_row + 1)):
        _style_wvs_history_sheet(sheet)
        workbook.save(path)
        workbook.close()
        return
    rows = list(summary.get("queue_summary") or [])
    headers = [cell.value for cell in sheet[1]]
    queue_names = []
    for row in rows:
        name = str(row.get("queue_name", ""))
        if name:
            queue_names.append(name)
            ready_header = f"{name} Ready"
            if ready_header not in headers:
                sheet.insert_cols(sheet.max_column - 2, amount=2)
                sheet.cell(1, sheet.max_column - 4, ready_header)
                sheet.cell(1, sheet.max_column - 3, f"{name} Executing")
                headers[-3:-3] = [ready_header, f"{name} Executing"]
    counts_by_queue = {
        str(row.get("queue_name", "")): (
            int(row.get("ready_jobs", 0) or 0),
            int(row.get("executing_jobs", 0) or 0),
        )
        for row in rows
    }
    header_queue_names = [str(header)[:-6] for header in headers[2:-3:2]]
    values = [value for name in header_queue_names for value in counts_by_queue.get(name, (0, 0))]
    ready_total = sum(values[::2])
    executing_total = sum(values[1::2])
    sheet.append((captured_at_berlin, "Current", *values, ready_total, executing_total, ready_total + executing_total))
    _style_wvs_history_sheet(sheet)
    workbook.save(path)
    workbook.close()


def save_wvs_job_summary(summary):
    os.makedirs(os.path.dirname(WVS_SUMMARY_JSON), exist_ok=True)
    _archive_legacy_summary()
    summary = {**summary, "schema_version": 2, "data_status": "current"}
    with open(WVS_SUMMARY_JSON, "w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2)
    while True:
        try:
            _append_wvs_history_xlsx(summary)
            break
        except PermissionError:
            # The alert is shown inside a tracker-scoped Edge lifecycle. Its
            # cleanup cannot close Edge until the user dismisses the alert.
            _wait_for_locked_workbook_to_close()


def build_and_save_wvs_job_summary(ready, executing, captured_at=None):
    """Persist a Ready/Executing scrape in the scheduler's history format.

    Alert evaluation can collect these summaries independently of the normal
    WVS sequence.  Keeping construction and persistence here ensures those
    fresh alert-triggered results are recorded exactly like a scheduled run.
    """
    captured_at = captured_at or datetime.now(timezone.utc).isoformat()
    queue_summary = _merge_queue_summary(ready, executing)
    # KPI totals have one source of truth: the queue rows shown on the card.
    # Do not use the independent top-right grid count because Windchill caps it
    # at 5,000 and it can disagree with the filtered queue results.
    ready_total = sum(int(row.get("ready_jobs", 0) or 0) for row in queue_summary)
    executing_total = sum(
        int(row.get("executing_jobs", 0) or 0) for row in queue_summary
    )
    summary = {
        "captured_at": captured_at,
        "queue_summary": queue_summary,
        "ready_actual": ready_total,
        "executing_actual": executing_total,
    }
    save_wvs_job_summary(summary)
    return summary


def load_wvs_job_summary():
    try:
        with open(WVS_SUMMARY_JSON, encoding="utf-8") as handle:
            payload = json.load(handle)
        return payload if isinstance(payload, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def scrape_wvs_jobs_sequence(save_history=True):
    """Run the legacy detail scrape, then both summaries in one Edge session."""
    queue_rows, detailed_grid_counts = _grid_counts(
        scrape_wvs_queue_live(save_history=save_history)
    )
    has_explicit_zero_active_jobs = (
        "ready" in detailed_grid_counts
        and "executing" in detailed_grid_counts
        and int(detailed_grid_counts["ready"] or 0) == 0
        and int(detailed_grid_counts["executing"] or 0) == 0
    )
    if has_explicit_zero_active_jobs:
        # The detailed collector has already verified that both active-job
        # filters are empty. Avoid opening the Job Summary page and searching
        # every configured queue when there can be no Ready/Executing details.
        ready = {"actual": 0, "details": []}
        executing = {"actual": 0, "details": []}
    else:
        summaries = scrape_wvs_summaries(
            include_ready=True, include_executing=True
        )
        ready = summaries["ready"]
        executing = summaries["executing"]
    summary = build_and_save_wvs_job_summary(ready, executing)
    # Intentionally stop using the detailed collector's standalone grid totals
    # for the KPI.  Ready + Executing must strictly equal the visible queue sum.
    counts = {
        "ready": int(summary["ready_actual"]),
        "executing": int(summary["executing_actual"]),
    }
    captured_at = summary["captured_at"]
    return {
        "wvs_queue": queue_rows,
        "wvs_grid_counts": counts,
        "wvs_queue_summary": summary["queue_summary"],
        "wvs_summary_captured_at": captured_at,
    }
