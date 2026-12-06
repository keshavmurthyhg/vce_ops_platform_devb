"""Phase 1 scraper for Pending ESI transactions.

This intentionally mirrors the Failed ESI Transaction phase-one workflow, but
uses Transaction Status = Pending and writes to its own history file.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import time
from datetime import datetime

from selenium.common.exceptions import InvalidSessionIdException, NoSuchWindowException, WebDriverException
from selenium.webdriver.common.by import By

from common.tracker_timing_preferences import tracker_timing
from windchill_monitoring.module.edge_manager import AUTOMATION_LOCK
from windchill_monitoring.module.esi_transaction_admin_scraper import (
    ESI_ADMIN_URL,
    _build_driver,
    _ensure_valid_window,
    _get_results_scope,
    _save_debug_snapshot,
    _wait_for_page_ready,
)
from windchill_monitoring.module.failed_esi_phase1_scraper import (
    DEFAULT_WAIT_SECONDS,
    HISTORY_DIR,
    HISTORY_FIELDS,
    _date_range,
    _close_edge_for_empty_results,
    _expand_criteria,
    _final_result_count,
    _open_esi_admin_page,
    _read_all_result_rows,
    _save_history,
    _select_exact,
    _set_created_on_range,
    _show_empty_results_before_close,
    _visible_result_count,
    _wait_for_results,
)


PENDING_ESI_HISTORY_CSV = os.path.join(HISTORY_DIR, "pending_esi_transactions_history.csv")
PENDING_HISTORY_FIELDS = [
    "dcn_number", "transaction_number", "part_number", "name", "dcn_state", "state", "description",
    "action_taken", "distribution_target", "status", "start_date",
    "reason", "captured_at",
]

def _set_pending_status(driver) -> None:
    _select_exact(driver, "txnStatus", "Pending")


def _pending_esi_cards(rows: list[dict]) -> list[dict]:
    """Return unique Pending Released Object rows in the shared card shape."""
    cards, seen = [], set()
    for row in rows:
        if (row.get("status") or "").strip().lower() != "pending":
            continue
        if (row.get("description") or "").strip().lower() != "released object":
            continue
        number = (row.get("number") or "").strip()
        start_date = (row.get("start_date") or "").strip()
        if not number or (number, start_date) in seen:
            continue
        seen.add((number, start_date))
        cards.append({
            "dcn_number": number,
            "name": (row.get("name") or "").strip(),
            "state": (row.get("state") or "").strip(),
            "description": (row.get("description") or "").strip(),
            "status": (row.get("status") or "").strip(),
            "start_date": start_date,
        })
    return cards


def _save_pending_history(rows: list[dict], captured_at: str | None = None) -> None:
    # A valid capture can contain zero Pending rows. Persist a timestamped blank
    # marker so the loader can distinguish that newer empty snapshot from an
    # older non-empty capture. The shared loader drops the marker because it has
    # no DCN number, while still selecting its timestamp as the latest snapshot.
    captured_at = captured_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    os.makedirs(os.path.dirname(PENDING_ESI_HISTORY_CSV), exist_ok=True)
    write_header = not os.path.exists(PENDING_ESI_HISTORY_CSV) or os.path.getsize(PENDING_ESI_HISTORY_CSV) == 0
    if not write_header:
        with open(PENDING_ESI_HISTORY_CSV, "r", newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            old_fields, old_rows = reader.fieldnames or [], list(reader)
        if old_fields != PENDING_HISTORY_FIELDS:
            with open(PENDING_ESI_HISTORY_CSV, "w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=PENDING_HISTORY_FIELDS, extrasaction="ignore")
                writer.writeheader()
                writer.writerows({key: row.get(key, "") for key in PENDING_HISTORY_FIELDS} for row in old_rows)
    with open(PENDING_ESI_HISTORY_CSV, "a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=PENDING_HISTORY_FIELDS, extrasaction="ignore")
        if write_header:
            writer.writeheader()
        for row in rows or [{}]:
            saved = {**row, "captured_at": captured_at}
            saved["dcn_state"] = saved.get("dcn_state") or saved.get("state", "")
            writer.writerow(saved)


def load_pending_esi_transactions_from_history(
    path: str = PENDING_ESI_HISTORY_CSV,
    *,
    all_history: bool = False,
) -> tuple[list[dict], int]:
    # Reuse the timestamp-aware snapshot loader while keeping the data in a
    # dedicated CSV rather than failed_change_notices_history.csv.
    from windchill_monitoring.module.failed_esi_phase1_scraper import load_failed_change_notices_from_history
    # Expanded Pending trees may also contain completed child transactions.
    # Parse with the shared history normalizer, then apply this dataset's own
    # status contract before any table or KPI consumes the rows.
    rows, _ = load_failed_change_notices_from_history(
        path, all_history=all_history, expected_status=None
    )
    rows = [
        row for row in rows
        if (row.get("status") or "").strip().lower() in {"", "pending"}
    ]
    return rows, len(rows)


def scrape_pending_esi_cards(days_back: int = 1, wait_seconds: float = DEFAULT_WAIT_SECONDS,
                             save_history: bool = True, close_on_empty: bool = True) -> dict:
    if not AUTOMATION_LOCK.acquire(timeout=tracker_timing("distribution_targets", "automation_lock_timeout")):
        return {"success": False, "pending_transactions": [], "message": "Another Windchill automation is running."}
    try:
        driver = _build_driver()
        if not _ensure_valid_window(driver):
            return {"success": False, "pending_transactions": [], "message": "No valid Edge debugging window is available."}
        driver = _open_esi_admin_page(driver)
        if driver is None:
            _save_debug_snapshot(driver, "pending_esi_phase1_page_not_ready")
            return {
                "success": False,
                "pending_transactions": [],
                "message": (
                    "Windchill ESI Transaction Admin did not become ready. "
                    "Check the automation browser sign-in and VPN connection."
                ),
            }
        if not _expand_criteria(driver, timeout=20):
            _save_debug_snapshot(driver, "pending_esi_phase1_criteria_expand_failed")
            return {"success": False, "pending_transactions": [], "message": "Could not expand Select Search Criteria."}
        _select_exact(driver, "txnSearchTypePicker", "Enterprise Systems Transaction")
        time.sleep(2)
        if not _expand_criteria(driver, timeout=20):
            return {"success": False, "pending_transactions": [], "message": "Search Criteria collapsed after setting Object Type."}
        from_date, to_date = _date_range(days_back)
        _set_created_on_range(driver, from_date, to_date)
        _set_pending_status(driver)
        driver.find_element(By.ID, "txnSearch").click()
        scope = _get_results_scope(driver)
        grid_count = _wait_for_results(driver, scope, wait_seconds)
        grid_count = _final_result_count(driver, grid_count)
        if grid_count == 0:
            if save_history:
                _save_pending_history([])
            _show_empty_results_before_close(driver)
            # Scheduler callers own the complete browser lifecycle through
            # fresh_edge_for_tracker.  Let that outer scope close Edge so a
            # successful empty search cannot be converted into a session
            # error by closing the same browser twice.
            edge_closed = _close_edge_for_empty_results() if close_on_empty else False
            return {
                "success": True,
                "criteria": {
                    "created_from": from_date,
                    "created_to": to_date,
                    "status": "Pending",
                    "days_back": days_back,
                },
                "grid_count": 0,
                "pending_count": 0,
                "pending_transactions": [],
                "edge_closed": edge_closed,
                "message": "Search returned 0 objects; scraper stopped and Edge was closed.",
            }
        rows = _read_all_result_rows(driver)
        cards = _pending_esi_cards(rows)
        if grid_count and not rows:
            _save_debug_snapshot(driver, "pending_esi_phase1_rows_mismatch")
            return {"success": False, "pending_transactions": [], "grid_count": grid_count,
                    "message": f"The grid reported {grid_count} objects, but no rows could be parsed."}
        # Successful/nonmatching raw objects do not require Phase 2. Keep the
        # window small for the completion countdown instead of maximizing it.
        if not cards:
            if save_history:
                _save_pending_history([])
            _show_empty_results_before_close(driver)
            edge_closed = _close_edge_for_empty_results() if close_on_empty else False
            return {
                "success": True,
                "criteria": {
                    "created_from": from_date,
                    "created_to": to_date,
                    "status": "Pending",
                    "days_back": days_back,
                },
                "grid_count": grid_count,
                "pending_count": 0,
                "pending_transactions": [],
                "edge_closed": edge_closed,
                "message": f"Search returned {grid_count} object(s), but none require Pending ESI processing.",
            }
        try:
            from windchill_monitoring.module.window_geometry import remember_window_rect
            remember_window_rect(driver, "esi_transaction")
            driver.maximize_window()
        except Exception:
            pass
        if save_history:
            _save_pending_history(cards)
        return {
            "success": True,
            "criteria": {
                "created_from": from_date,
                "created_to": to_date,
                "status": "Pending",
                "days_back": days_back,
            },
            "grid_count": grid_count,
            "pending_count": len(cards),
            "pending_transactions": cards,
            "message": (
                f"Found {len(cards)} pending ESI transaction(s) among {grid_count} result objects "
                f"using the {days_back}-day previous/current date range."
            ),
        }
    except (InvalidSessionIdException, NoSuchWindowException, WebDriverException) as exc:
        return {"success": False, "pending_transactions": [], "message": f"Edge session error: {exc}"}
    except Exception as exc:
        return {"success": False, "pending_transactions": [], "message": str(exc)}
    finally:
        AUTOMATION_LOCK.release()


def main() -> int:
    parser = argparse.ArgumentParser(description="List Pending ESI transactions.")
    parser.add_argument("--days-back", type=int, default=1)
    parser.add_argument("--wait-seconds", type=float, default=DEFAULT_WAIT_SECONDS)
    args = parser.parse_args()
    result = scrape_pending_esi_cards(args.days_back, args.wait_seconds)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result.get("success") else 1


if __name__ == "__main__":
    raise SystemExit(main())
