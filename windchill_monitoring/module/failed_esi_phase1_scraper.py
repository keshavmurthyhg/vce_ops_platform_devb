"""Phase-one scraper for the ESI Enterprise Systems Transaction Log.

This module deliberately stops before expanding a failed transaction.  It
attaches Selenium to the shared Edge debugging session, applies the
``Transaction Created On`` date range shown in the operations procedure,
waits for the results grid, and returns mini-card data for failed released
objects (DCNs).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import tempfile
import time
from datetime import datetime, timedelta

from selenium.common.exceptions import InvalidSessionIdException, NoSuchWindowException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select

from common.tracker_timing_preferences import tracker_timing
from windchill_monitoring.module.edge_manager import AUTOMATION_LOCK, close_edge_debug
from windchill_monitoring.module.esi_transaction_admin_scraper import (
    ESI_ADMIN_URL,
    _build_driver,
    _ensure_valid_window,
    _get_result_count,
    _get_results_scope,
    _save_debug_snapshot,
    _set_input_by_id,
    _wait_for_page_ready,
)


DEFAULT_WAIT_SECONDS = 60.0
_HERE = os.path.dirname(os.path.abspath(__file__))
HISTORY_DIR = os.path.abspath(os.path.join(_HERE, "..", "..", "data", "history"))
FAILED_DCN_HISTORY_CSV = os.path.join(HISTORY_DIR, "failed_change_notices_history.csv")
HISTORY_FIELDS = [
    "dcn_number", "transaction_number", "part_number", "name", "dcn_state", "state", "description",
    "distribution_target", "status", "start_date", "reason", "captured_at"
]


def _history_timestamp(value: str) -> datetime:
    for fmt in ("%Y-%m-%d %H:%M:%S", "%d-%m-%y %H:%M", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime((value or "").strip(), fmt)
        except ValueError:
            continue
    return datetime.min


def normalize_failed_esi_rows(rows: list[dict]) -> list[dict]:
    """Return one DCN summary followed by its unique failed related parts.

    Historical captures contain preliminary and enriched copies of the same
    logical row. A reason-bearing copy wins; when neither copy has a reason,
    the copy with a distribution target wins. Capture time is the final
    tie-breaker. This keeps the operational hierarchy visible without blank
    duplicate DCN rows.
    """
    groups: dict[str, list[dict]] = {}
    for source in rows or []:
        row = dict(source)
        dcn = (row.get("dcn_number") or "").strip()
        if dcn:
            groups.setdefault(dcn, []).append(row)

    def preference(row: dict):
        return (
            bool((row.get("reason") or "").strip()),
            bool((row.get("distribution_target") or "").strip()),
            _history_timestamp(row.get("captured_at") or ""),
        )

    normalized = []
    for group in groups.values():
        summaries = [row for row in group if not (row.get("part_number") or "").strip()]
        if summaries:
            normalized.append(max(summaries, key=preference))

        parts: dict[str, dict] = {}
        for row in group:
            part = (row.get("part_number") or "").strip()
            if not part:
                continue
            current = parts.get(part)
            if current is None or preference(row) > preference(current):
                parts[part] = row
        normalized.extend(parts.values())
    return normalized


def _date_range(days_back: int, now: datetime | None = None) -> tuple[str, str]:
    end = now or datetime.now()
    start = end - timedelta(days=max(0, days_back))
    return start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")


def _select_exact(driver, element_id: str, text: str) -> None:
    element = driver.find_element(By.ID, element_id)
    Select(element).select_by_visible_text(text)


def _expand_criteria(driver, timeout: float = 20.0) -> bool:
    """Expand the ExtJS fieldset through its component API.

    Windchill binds the real toggle behaviour to the Ext component; a DOM
    ``click()`` on the generated icon can be accepted without changing the
    component state.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        expanded = driver.execute_script(
            """
            var fieldset = document.getElementById('criteriaSearch');
            if (!fieldset) return false;
            if (!fieldset.classList.contains('x-panel-collapsed')) return true;
            try {
                var component = window.Ext && Ext.getCmp && Ext.getCmp('criteriaSearch');
                if (component && component.expand) component.expand(false);
            } catch (e) {}
            return !fieldset.classList.contains('x-panel-collapsed');
            """
        )
        if expanded:
            return True
        time.sleep(0.5)
    return False


def _set_created_on_range(driver, from_date: str, to_date: str) -> None:
    _select_exact(driver, "txnCreatedOnDate0_SearchDateSinceCombo", "Choose Date Range")
    _set_input_by_id(driver, "txnCreatedOnDate0_SearchDateFromDate", from_date)
    _set_input_by_id(driver, "txnCreatedOnDate0_SearchDateToDate", to_date)


def _set_failed_status(driver) -> None:
    """Narrow the server-side result set to failed transactions."""
    Select(driver.find_element(By.ID, "txnStatus")).select_by_visible_text("Failed")


def _open_esi_admin_page(driver):
    """Navigate to ESI Admin, reattaching once after HTTP-auth reload.

    Windchill's native authentication transition can invalidate the Selenium
    session that initiated navigation while leaving the debug Edge browser
    healthy. Reusing that dead driver only turns the whole readiness timeout
    into repeated InvalidSessionId errors.
    """
    for attempt in range(2):
        try:
            driver.get(ESI_ADMIN_URL)
            if _wait_for_page_ready(driver, timeout=45):
                return driver
        except (InvalidSessionIdException, NoSuchWindowException, WebDriverException):
            pass
        if attempt == 0:
            time.sleep(0.5)
            driver = _build_driver()
            if not _ensure_valid_window(driver):
                break
    return None


def _failed_dcn_cards(rows: list[dict]) -> list[dict]:
    """Return unique failed Released Object rows in mini-card shape."""
    cards: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        if (row.get("status") or "").strip().lower() != "failed":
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


def _save_history(
    rows: list[dict],
    path: str = FAILED_DCN_HISTORY_CSV,
    captured_at: str | None = None,
) -> None:
    """Append one timestamped snapshot of the failed DCN mini cards."""
    if not rows:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    captured_at = captured_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    write_header = not os.path.exists(path) or os.path.getsize(path) == 0
    if not write_header:
        # Phase two added columns after the original seven-column file was
        # already in use. Upgrade that legacy header before appending;
        # otherwise DictReader exposes the extra values under a None key.
        with open(path, "r", newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            existing_fields = reader.fieldnames or []
            existing_rows = list(reader)
        if existing_fields != HISTORY_FIELDS:
            fd, temp_path = tempfile.mkstemp(
                prefix="failed_change_notices_", suffix=".csv", dir=os.path.dirname(path)
            )
            try:
                with os.fdopen(fd, "w", newline="", encoding="utf-8") as handle:
                    writer = csv.DictWriter(handle, fieldnames=HISTORY_FIELDS, extrasaction="ignore")
                    writer.writeheader()
                    for item in existing_rows:
                        writer.writerow({key: item.get(key, "") for key in HISTORY_FIELDS})
                os.replace(temp_path, path)
            except Exception:
                try:
                    os.unlink(temp_path)
                except OSError:
                    pass
                raise
    with open(path, "a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=HISTORY_FIELDS, extrasaction="ignore")
        if write_header:
            writer.writeheader()
        for item in rows:
            saved = {**item, "captured_at": captured_at}
            saved["dcn_state"] = saved.get("dcn_state") or saved.get("state", "")
            writer.writerow(saved)


def load_failed_change_notices_from_history(
    path: str = FAILED_DCN_HISTORY_CSV,
    *,
    all_history: bool = False,
    expected_status: str | None = "failed",
) -> tuple[list[dict], int]:
    """Load failed-DCN history.

    The current-status callers keep the historical newest-snapshot behaviour.
    History tables can request ``all_history``; repeated rows from later
    captures replace earlier copies while transactions that disappeared from
    the live result grid remain available.
    """
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return [], 0
    snapshots: dict[str, list[dict]] = {}
    with open(path, "r", newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            captured_at = (row.get("captured_at") or "").strip()
            if captured_at:
                snapshots.setdefault(captured_at, []).append(row)
    if not snapshots:
        return [], 0
    # History contains both the legacy DD-MM-YY format and the current ISO
    # format. Lexical max incorrectly treats "23-..." as newer than
    # "2026-...", hiding the enriched Phase 2 snapshot and its popup reason.
    snapshot_keys = sorted(snapshots, key=_history_timestamp, reverse=True)
    selected_snapshots = snapshot_keys if all_history else snapshot_keys[:1]
    rows = []
    seen = set()
    rows_by_identity = {}
    for captured_at in selected_snapshots:
        for row in snapshots[captured_at]:
            row = dict(row)
            identity = tuple((row.get(field) or "").strip() for field in (
                "dcn_number", "transaction_number", "part_number", "name",
                "description", "distribution_target", "start_date",
            ))
            if all_history and identity in seen:
                # A preliminary Phase-2 snapshot is intentionally written
                # before popup collection. If a refresh lands between that
                # write and the enriched write, the newest duplicate can have
                # a blank reason. Preserve newest row identity/metadata, but
                # backfill its reason from any older enriched copy instead of
                # permanently displaying "Failure reason unavailable".
                existing = rows_by_identity[identity]
                if not (existing.get("reason") or "").strip() and (row.get("reason") or "").strip():
                    existing["reason"] = row["reason"]
                continue
            seen.add(identity)
            rows.append(row)
            rows_by_identity[identity] = row
    # Older captures put every child row's Number into part_number.  A
    # Transaction child is an ESI transaction id, not a Windchill part.
    groups, group = [], []
    for row in rows:
        description = (row.get("description") or "").strip().lower()
        if description == "released object" and group:
            groups.append(group)
            group = []
        group.append(row)
        if description == "transaction":
            row["transaction_number"] = (
                row.get("transaction_number") or row.get("part_number") or ""
            )
            row["part_number"] = ""
        elif "design change" in description or "change notice" in description:
            row["dcn_number"] = row.get("dcn_number") or row.get("part_number") or ""
            row["part_number"] = ""
    if group:
        groups.append(group)
    # A blank Released Object parent is common in the expanded Pending grid;
    # propagate the DCN discovered on its Design Change child to the group.
    for group in groups:
        if (group[0].get("description") or "").strip().lower() != "released object":
            continue
        dcn_number = next((item.get("dcn_number", "") for item in group if item.get("dcn_number")), "")
        if dcn_number:
            for item in group:
                item["dcn_number"] = item.get("dcn_number") or dcn_number
    # Virtual scrolling can begin between expanded tree groups and persist an
    # orphan child row. Such a row has no owning Change Notice and must never
    # become a standalone failed-report entry. Blank status is retained for
    # legacy snapshots written before that column was populated.
    accepted_statuses = {"", expected_status.lower()} if expected_status else None
    rows = [
        row for row in rows
        if (row.get("dcn_number") or "").strip()
        and (
            accepted_statuses is None
            or (row.get("status") or "").strip().lower() in accepted_statuses
        )
    ]
    rows = normalize_failed_esi_rows(rows)
    return rows, len(rows)


def _wait_for_results(driver, scope, wait_seconds: float) -> int:
    """Wait the requested interval while also allowing the grid to settle."""
    from common.utils.wait_timer_banner import clear_wait_timer, show_wait_timer

    deadline = time.time() + wait_seconds
    last_count = -1
    stable_polls = 0
    show_wait_timer(driver, wait_seconds, "Phase 1 table load - Phase 2 starts in")
    try:
        while time.time() < deadline:
            count = _get_result_count(driver, scope)
            rendered_count = _rendered_result_count(driver)
            if count == last_count and count >= 0:
                stable_polls += 1
            else:
                stable_polls = 0
                last_count = count
            # A rendered zero is a completed, empty search rather than a grid
            # that still needs the full Phase 1 settling interval. Require two
            # matching polls so a transient re-render cannot stop the run.
            if rendered_count == 0 and count == 0 and stable_polls >= 1:
                break
            # The procedure requires a full 60-second wait.  For tests/custom
            # callers using a shorter wait, two stable polls are sufficient.
            if wait_seconds < DEFAULT_WAIT_SECONDS and stable_polls >= 2:
                break
            time.sleep(min(2.0, max(0.1, deadline - time.time())))
    finally:
        # Phase 2 owns the tab after this boundary; do not leave a zeroed
        # Phase 1 countdown visible while it expands and captures errors.
        clear_wait_timer(driver)
    return _visible_result_count(driver)


def _rendered_result_count(driver) -> int | None:
    """Return the displayed result count, or None before it is rendered."""
    value = driver.execute_script(
        r"""
        var root = document.getElementById('esiTxnSearchResultsTree');
        var count = root && root.querySelector('.tableCount');
        var match = count && (count.innerText || count.textContent || '').match(/(\d+)\s+objects?/i);
        return match ? Number(match[1]) : null;
        """
    )
    return None if value is None else int(value)


def _visible_result_count(driver) -> int:
    return _rendered_result_count(driver) or 0


def _final_result_count(driver, waited_count: int) -> int:
    """Prefer the final rendered count over any value seen while settling."""
    rendered_count = _rendered_result_count(driver)
    if rendered_count is not None:
        return rendered_count
    return max(0, waited_count, _visible_result_count(driver))


def _close_edge_for_empty_results() -> bool:
    """Stop the dedicated automation browser after a completed empty search."""
    return close_edge_debug()


def _show_empty_results_before_close(driver) -> None:
    """Keep the current small window visible before Edge is closed."""
    from common.utils.wait_timer_banner import wait_with_timer
    wait_with_timer(
        driver,
        max(5, tracker_timing("change_report", "post_capture_close_wait")),
        "No ESI entries found - closing in",
    )


def _read_all_result_rows(driver) -> list[dict]:
    """Read loaded rows without scrolling or mutating the ExtJS result set."""
    script = """
        var root = document.getElementById('esiTxnSearchResultsTree');
        if (!root) return [];
        function text(row, field) {
            var cell = row.querySelector('.x-grid3-col-' + field);
            return cell ? (cell.innerText || cell.textContent || '').trim() : '';
        }
        return Array.from(root.querySelectorAll('.x-grid3-body > .x-grid3-row')).map(function(row) {
            return {
                number: text(row, 'number'),
                name: text(row, 'name'),
                state: text(row, 'state'),
                description: text(row, 'releaseClass'),
                action_taken: text(row, 'action'),
                distribution_target: text(row, 'targetName'),
                status: text(row, 'status'),
                start_date: text(row, 'txnStartDt'),
                has_status_link: !!row.querySelector(
                    '.x-grid3-col-status a, .x-grid3-col-status [onclick], '
                    + '.x-grid3-col-status [role="link"], .x-grid3-col-status .linkfont'
                )
            };
        }).filter(function(row) { return row.number || row.description || row.status; });
    """
    return driver.execute_script(script) or []


def scrape_failed_dcn_cards(
    days_back: int = 1,
    wait_seconds: float | None = None,
    save_history: bool = True,
) -> dict:
    """Apply the phase-one criteria and return failed DCN mini cards."""
    lock_timeout = tracker_timing("change_report", "automation_lock_timeout")
    if not AUTOMATION_LOCK.acquire(timeout=lock_timeout):
        return {"success": False, "failed_dcns": [], "message": "Another Windchill automation is running."}

    try:
        driver = _build_driver()
        if not _ensure_valid_window(driver):
            return {"success": False, "failed_dcns": [], "message": "No valid Edge debugging window is available."}
        driver = _open_esi_admin_page(driver)
        if driver is None:
            _save_debug_snapshot(driver, "esi_phase1_page_not_ready")
            return {
                "success": False,
                "failed_dcns": [],
                "message": (
                    "Windchill ESI Transaction Admin did not become ready. "
                    "Check the automation browser sign-in and VPN connection."
                ),
            }
        if not _expand_criteria(driver, timeout=20):
            _save_debug_snapshot(driver, "esi_phase1_criteria_expand_failed")
            return {"success": False, "failed_dcns": [], "message": "Could not expand Select Search Criteria."}

        # The page defaults to this object type, but setting it explicitly
        # makes repeated runs deterministic.
        _select_exact(driver, "txnSearchTypePicker", "Enterprise Systems Transaction")
        time.sleep(2)
        if not _expand_criteria(driver, timeout=20):
            return {"success": False, "failed_dcns": [], "message": "Search Criteria collapsed after setting Object Type."}

        from_date, to_date = _date_range(days_back)
        _set_created_on_range(driver, from_date, to_date)
        _set_failed_status(driver)
        driver.find_element(By.ID, "txnSearch").click()

        time.sleep(2)
        scope = _get_results_scope(driver)
        effective_wait = (
            tracker_timing("change_report", "stage1_table_load_wait")
            if wait_seconds is None else wait_seconds
        )
        grid_count = _wait_for_results(driver, scope, effective_wait)
        scope = _get_results_scope(driver) or scope
        # ExtJS can briefly retain the previous search count while replacing
        # its rows. The final displayed value is authoritative; preserving a
        # stale positive value here would incorrectly trigger maximize.
        grid_count = _final_result_count(driver, grid_count)
        if grid_count == 0:
            _show_empty_results_before_close(driver)
            edge_closed = _close_edge_for_empty_results()
            return {
                "success": True,
                "criteria": {"created_from": from_date, "created_to": to_date, "status": "Failed"},
                "grid_count": 0,
                "failed_count": 0,
                "failed_dcns": [],
                "edge_closed": edge_closed,
                "message": "Search returned 0 objects; scraper stopped and Edge was closed.",
            }
        rows = _read_all_result_rows(driver)
        cards = _failed_dcn_cards(rows)

        if grid_count and not rows:
            _save_debug_snapshot(driver, "esi_phase1_rows_mismatch")
            return {
                "success": False,
                "failed_dcns": [],
                "grid_count": grid_count,
                "message": f"The grid reported {grid_count} objects, but no rows could be parsed.",
            }

        # Raw search objects can all be successful/nonmatching children. Only
        # maximize when Phase 2 has an actionable Failed DCN to expand.
        if not cards:
            if save_history:
                _save_history([])
            _show_empty_results_before_close(driver)
            edge_closed = _close_edge_for_empty_results()
            return {
                "success": True,
                "criteria": {"created_from": from_date, "created_to": to_date, "status": "Failed"},
                "grid_count": grid_count,
                "failed_count": 0,
                "failed_dcns": [],
                "edge_closed": edge_closed,
                "message": f"Search returned {grid_count} object(s), but none require Failed ESI processing.",
            }

        try:
            from windchill_monitoring.module.window_geometry import remember_window_rect
            remember_window_rect(driver, "esi_transaction")
            driver.maximize_window()
        except Exception:
            pass

        if save_history:
            _save_history(cards)
        return {
            "success": True,
            "criteria": {"created_from": from_date, "created_to": to_date, "status": "Failed"},
            "grid_count": grid_count,
            "failed_count": len(cards),
            "failed_dcns": cards,
            "message": f"Found {len(cards)} failed DCN(s) among {grid_count} result objects.",
        }
    except (InvalidSessionIdException, NoSuchWindowException, WebDriverException) as exc:
        return {"success": False, "failed_dcns": [], "message": f"Edge session error: {exc}"}
    except Exception as exc:
        return {"success": False, "failed_dcns": [], "message": str(exc)}
    finally:
        AUTOMATION_LOCK.release()


def main() -> int:
    parser = argparse.ArgumentParser(description="List failed DCNs from the ESI Transaction Log.")
    parser.add_argument("--days-back", type=int, default=1)
    parser.add_argument("--wait-seconds", type=float, default=DEFAULT_WAIT_SECONDS)
    args = parser.parse_args()
    result = scrape_failed_dcn_cards(args.days_back, args.wait_seconds)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result.get("success") else 1


if __name__ == "__main__":
    raise SystemExit(main())
