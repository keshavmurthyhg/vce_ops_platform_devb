"""Phase 2: expand Phase-1 Pending ESI results and read Pending links."""

from datetime import datetime
import time

from selenium.webdriver.common.by import By

from windchill_monitoring.module.edge_manager import AUTOMATION_LOCK
from windchill_monitoring.module.esi_transaction_admin_scraper import (
    _build_driver,
    _click_status_popup_and_read,
    _ensure_valid_window,
)
from windchill_monitoring.module.failed_esi_phase2_scraper import (
    _esi_groups,
    _expand_results,
    _is_dcn_row,
    _scan_expanded_rows,
    _show_completed_capture_before_close,
    _switch_to_existing_esi_results,
)
from windchill_monitoring.module.failed_esi_phase1_scraper import _visible_result_count
from windchill_monitoring.module.pending_esi_phase1_scraper import (
    _pending_esi_cards,
    _save_pending_history,
)
from common.tracker_timing_preferences import tracker_timing


def _build_pending_rows(rows):
    """Preserve every expanded row belonging to a Pending Released Object."""
    output = []
    for group in _esi_groups(rows):
        parent = group[0]
        if (parent.get("status") or "").strip().lower() != "pending":
            continue
        dcn_row = next((row for row in group if _is_dcn_row(row)), None)
        dcn_number = (dcn_row or parent).get("number", "")
        transaction = next((row for row in group if (row.get("description") or "").strip().lower() == "transaction"), {})
        current_target = (transaction.get("distribution_target") or "").strip()
        for row in group:
            description = (row.get("description") or "").strip()
            is_transaction = row is transaction
            is_part = row is not parent and row is not dcn_row and not is_transaction
            output.append({
                "dcn_number": dcn_number,
                "transaction_number": row.get("number", "") if is_transaction else "",
                "part_number": row.get("number", "") if is_part else "",
                "name": row.get("name", ""),
                "dcn_state": (dcn_row or parent).get("state", ""),
                "state": row.get("state", ""),
                "description": description,
                "action_taken": row.get("action_taken", ""),
                "distribution_target": row.get("distribution_target") or current_target,
                "status": row.get("status", ""),
                "start_date": row.get("start_date") or parent.get("start_date", ""),
                "reason": "",
            })
    return output


def _collect_pending_reasons(driver, rows):
    by_dcn, by_number = {}, {}
    for row in rows:
        dcn = (row.get("dcn_number") or "").strip()
        number = (row.get("part_number") or dcn).strip()
        by_dcn.setdefault(dcn, []).append(row)
        if number:
            by_number.setdefault(number, []).append(row)
    main = driver.current_window_handle
    root = driver.find_element(By.ID, "esiTxnSearchResultsTree")
    scroller = root.find_element(By.CSS_SELECTOR, ".x-grid3-scroller")
    clicked, position, current_dcn = set(), 0, ""
    while True:
        driver.execute_script("arguments[0].scrollTop=arguments[1];arguments[0].dispatchEvent(new Event('scroll',{bubbles:true}));", scroller, position)
        time.sleep(.4)
        for element in root.find_elements(By.CSS_SELECTOR, ".x-grid3-body > .x-grid3-row"):
            try:
                data = driver.execute_script(
                    """
                    var row=arguments[0];
                    function text(field) {
                        var cell=row.querySelector('.x-grid3-col-'+field);
                        return cell ? (cell.innerText || cell.textContent || '').trim() : '';
                    }
                    return {description:text('releaseClass'), number:text('number'),
                            status:text('status'), target:text('targetName'),
                            link:row.querySelector('.x-grid3-col-status a')};
                    """, element) or {}
            except Exception:
                continue
            description = data.get("description", "")
            number = data.get("number", "")
            if description.lower() == "released object" and number:
                current_dcn = number
            if data.get("status", "").lower() != "pending":
                continue
            link = data.get("link")
            if link is None:
                continue
            # ExtJS recycles/recreates row elements during virtual scrolling,
            # so element IDs are not stable and caused the same popup to be
            # reopened hundreds of times. The popup URL identifies the actual
            # ReleaseActivity and remains stable across recycled rows.
            marker = driver.execute_script(
                r"""
                var href = arguments[0].href || arguments[0].getAttribute('href') || '';
                // unique_page_number changes every time ExtJS recreates the
                // row. The ReleaseActivity OID is the durable popup identity.
                var match = href.match(/[?&]oid=([^&]+)/i);
                return match ? decodeURIComponent(match[1]) : href;
                """,
                link,
            ) or repr((current_dcn, number, description, data.get("target", "")))
            if marker in clicked:
                continue
            try:
                reason = _click_status_popup_and_read(driver, link, main)
            except Exception:
                continue
            clicked.add(marker)
            matches = by_number.get(number, []) if number else []
            if not matches and current_dcn:
                matches = by_dcn.get(current_dcn, [])
            # A DCN-level Pending popup explains the whole expanded group.
            if current_dcn and number == current_dcn:
                matches = by_dcn.get(current_dcn, matches)
            for match in matches:
                match["reason"] = reason
        maximum = max(0, int(driver.execute_script("return arguments[0].scrollHeight", scroller) or 0) - int(driver.execute_script("return arguments[0].clientHeight", scroller) or 1))
        if position >= maximum:
            break
        position = min(maximum, position + max(22, int(scroller.size["height"]) - 44))
    driver.execute_script("arguments[0].scrollTop=0", scroller)
    return len(clicked)


def scrape_pending_esi_details(save_history=True):
    if not AUTOMATION_LOCK.acquire(timeout=tracker_timing("distribution_targets", "automation_lock_timeout")):
        return {"success": False, "pending_transactions": [], "message": "Another Windchill automation is running."}
    try:
        driver = _build_driver()
        if not _ensure_valid_window(driver) or not _switch_to_existing_esi_results(driver):
            return {"success": False, "pending_transactions": [], "message": "Could not find the loaded ESI Search Results tab."}
        if not _expand_results(driver):
            return {"success": False, "pending_transactions": [], "message": "Search Results did not expand after selecting the Number header checkbox."}
        rows = _build_pending_rows(_scan_expanded_rows(driver))
        try:
            _save_pending_history(rows)
        except PermissionError as exc:
            print(f"[PendingEsiPhase2] Initial history snapshot deferred because the CSV is locked: {exc}")
        popup_count = _collect_pending_reasons(driver, rows)
        _save_pending_history(rows)
        reason_count = sum(bool(row.get("reason")) for row in rows)
        # Phase 1 maximizes populated results. Restore the window and leave it
        # visible for the standard five-second completion countdown before the
        # tracker lifecycle closes Edge.
        _show_completed_capture_before_close(driver)
        return {
            "success": True,
            "pending_transactions": rows,
            "pending_count": len({row.get("dcn_number") for row in rows}),
            "grid_count": _visible_result_count(driver),
            "completed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "message": f"Collected {len(rows)} pending row(s) and captured {reason_count} reason(s) from {popup_count} available Pending link(s).",
        }
    finally:
        try:
            from windchill_monitoring.module.edge_manager import close_edge_debug
            close_edge_debug()
        except Exception as exc:
            print(f"[PendingEsiPhase2] Could not close Edge debug session: {exc}")
        AUTOMATION_LOCK.release()
