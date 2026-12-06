"""HTTP endpoints for the optional Windchill Monitoring dashboard Page 2.

Keeping these routes in their own blueprint makes the in-development Page 2
feature easy to leave out of an environment promotion without editing the
stable Page 1 route module.
"""

import logging
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify

from common.utils.parsers import format_tracker_datetime
from common.utils.preferences import load_preferences
from windchill_monitoring.module.edge_manager import fresh_edge_for_tracker
from windchill_monitoring.module.esi_transaction_admin_scraper import ESI_ADMIN_URL
from windchill_monitoring.module.pending_esi_phase1_scraper import (
    load_pending_esi_transactions_from_history,
    scrape_pending_esi_cards,
)
from windchill_monitoring.module.pending_esi_phase2_scraper import scrape_pending_esi_details
from windchill_monitoring.module.failed_esi_phase1_scraper import (
    load_failed_change_notices_from_history,
    scrape_failed_dcn_cards,
)
from windchill_monitoring.module.failed_esi_phase2_scraper import scrape_failed_dcn_details
from windchill_monitoring.module.onr_doc_history_scraper import (
    CAPTURE_DAYS_BACK,
    build_cache_update_gaps,
    load_onr_doc_history_from_history,
    scrape_onr_doc_history,
)
from windchill_monitoring.module.onr_complete_history_retriever import annotate_missed_workdays
from windchill_monitoring.module.wm_run_state import record_tracker_completion, tracker_last_runs
from windchill_monitoring.module.wm_defaults import WM_DEFAULTS


log = logging.getLogger("windchill_monitoring")

windchill_monitoring_page2_bp = Blueprint("windchill_monitoring_page2", __name__)

PAGE2_DEFAULTS = {
    "automation": {
        "change_report_days_back": 30,
        "change_report_days_ahead": 7,
        "onr_stale_threshold_hours": 6,
    }
}


def _page2_filter_days(key, default):
    value = load_preferences("wm", WM_DEFAULTS).get("automation", {}).get(key, default)
    try:
        return max(1, min(90, int(value)))
    except (TypeError, ValueError):
        return default


def _clean_rows(rows, format_start_date=False):
    """Return JSON-safe rows, discarding unnamed CSV overflow columns."""
    cleaned = [
        {
            str(key): "" if value is None else str(value)
            for key, value in (row or {}).items()
            if key is not None
        }
        for row in (rows or [])
    ]
    if format_start_date:
        for row in cleaned:
            if row.get("start_date"):
                row["start_date"] = format_tracker_datetime(row["start_date"])
    return cleaned


def _latest_row_timestamp(rows, fields):
    values = [
        str(row.get(field) or "").strip()
        for row in (rows or [])
        for field in fields
        if str(row.get(field) or "").strip()
    ]
    return max(values) if values else ""


def _parse_run_timestamp(value):
    value = str(value or "").strip()
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        parsed = None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
            try:
                parsed = datetime.strptime(value, fmt)
                break
            except ValueError:
                continue
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.astimezone()
    return parsed.astimezone(timezone.utc)


def _rows_for_latest_completed_run(rows, completed_at):
    """Hide a stale snapshot after a newer successful zero-row collection.

    Non-empty captures are written just before their completion timestamp, so
    a five-minute tolerance keeps rows from the same run while ensuring that
    yesterday's results do not survive today's valid empty 1-day scrape.
    """
    rows = list(rows or [])
    completed = _parse_run_timestamp(completed_at)
    captures = [
        parsed for parsed in (
            _parse_run_timestamp(row.get("captured_at")) for row in rows
        ) if parsed is not None
    ]
    if completed and captures and completed > max(captures) + timedelta(minutes=5):
        return []
    return rows


def _edge_unavailable_payload(total_key):
    return {
        "success": False,
        "rows": [],
        total_key: 0,
        "message": (
            "Edge automation profile could not start. Check that msedge.exe "
            "is installed and the debug port is free."
        ),
    }


@windchill_monitoring_page2_bp.get("/api/windchill-monitoring/page2/refresh")
def page2_refresh_api():
    """Read only Page 2 history; Page 1 refresh remains feature-neutral."""
    try:
        change_current, _ = load_failed_change_notices_from_history()
        pending_current, _ = load_pending_esi_transactions_from_history()
        change_rows, _ = load_failed_change_notices_from_history(all_history=True)
        pending_rows, _ = load_pending_esi_transactions_from_history(all_history=True)
        onr_rows, total_versions = load_onr_doc_history_from_history()
        onr_rows = annotate_missed_workdays(onr_rows)
        last_runs = tracker_last_runs()
        change_current = _rows_for_latest_completed_run(
            change_current, last_runs.get("change_report")
        )
        pending_current = _rows_for_latest_completed_run(
            pending_current, last_runs.get("distribution_targets")
        )
        failed_days = _page2_filter_days("esi_failed_date_range_days", 1)
        pending_days = _page2_filter_days("esi_pending_date_range_days", 1)
        return jsonify(success=True, data={
            "change_report": _clean_rows(change_rows),
            "change_report_count": len(change_rows),
            "change_report_current": _clean_rows(change_current),
            "change_report_date_range_days": failed_days,
            "change_report_last_run": (
                last_runs.get("change_report", "")
                or _latest_row_timestamp(change_rows, ("captured_at",))
            ),
            "pending_esi_transactions": _clean_rows(pending_rows, format_start_date=True),
            "pending_esi_transactions_count": len(pending_rows),
            "pending_esi_transactions_current": _clean_rows(
                pending_current, format_start_date=True
            ),
            "pending_esi_date_range_days": pending_days,
            "pending_esi_transactions_last_run": (
                last_runs.get("distribution_targets", "")
                or _latest_row_timestamp(pending_rows, ("captured_at",))
            ),
            "onr_doc_history": _clean_rows(onr_rows),
            "onr_doc_total_versions": total_versions,
            "onr_doc_last_run": (
                last_runs.get("onr_doc", "")
                or _latest_row_timestamp(onr_rows, ("captured_at", "last_modified"))
            ),
            "onr_doc_cache_gaps": build_cache_update_gaps(onr_rows),
            "onr_doc_gap_lookback_days": CAPTURE_DAYS_BACK,
        })
    except Exception as exc:
        log.error("Page 2 refresh API error: %s", exc, exc_info=True)
        return jsonify(success=False, message=str(exc)), 500


@windchill_monitoring_page2_bp.post("/api/windchill-monitoring/change-report")
@fresh_edge_for_tracker(ESI_ADMIN_URL)
def change_report_api():
    log.info("Failed ESI Transaction scrape triggered.")
    try:
        date_range_days = _page2_filter_days("esi_failed_date_range_days", 1)
        result = scrape_failed_dcn_cards(
            days_back=date_range_days,
            save_history=True,
        )
        # Like Pending ESI, zero failed rows is a successful completed run;
        # Phase 2 has no result tree to expand in that case.
        if result.get("success") and result.get("failed_dcns"):
            phase2 = scrape_failed_dcn_details(save_history=True)
            if phase2.get("success"):
                result = phase2
            else:
                log.warning("Failed ESI Transaction Phase 2: %s", phase2.get("message"))
                result = phase2
        if result.get("success"):
            result["completed_at"] = record_tracker_completion("change_report")
        result["rows"] = _clean_rows(result.pop("failed_dcns", []))
        result["date_range_days"] = date_range_days
        status = 200 if result.get("success") else 500
        log.info(
            "Failed ESI Transaction: %s object(s), %s DCN(s) captured.",
            result.get("grid_count", 0),
            len(result["rows"]),
        )
        return jsonify(result), status
    except Exception as exc:
        log.error("Failed ESI Transaction API error: %s", exc, exc_info=True)
        return jsonify(success=False, rows=[], grid_count=0, message=str(exc)), 500


@windchill_monitoring_page2_bp.post("/api/windchill-monitoring/pending-esi-transactions")
@fresh_edge_for_tracker(ESI_ADMIN_URL)
def pending_esi_transactions_api():
    log.info("Pending ESI transaction scrape triggered.")
    try:
        date_range_days = _page2_filter_days("esi_pending_date_range_days", 1)
        result = scrape_pending_esi_cards(
            days_back=date_range_days,
            save_history=True,
        )
        # An empty Phase 1 result is a successful, complete collection.  There
        # are no result rows to expand in Phase 2, so attempting it turns the
        # valid zero-row run into an error and leaves the previous timestamp.
        if result.get("success") and result.get("pending_transactions"):
            result = scrape_pending_esi_details(save_history=True)
        if result.get("success"):
            result["completed_at"] = record_tracker_completion("distribution_targets")
        result["rows"] = _clean_rows(
            result.pop("pending_transactions", []),
            format_start_date=True,
        )
        result["date_range_days"] = date_range_days
        status = 200 if result.get("success") else 500
        log.info(
            "Pending ESI transaction: %s object(s), %s row(s) captured.",
            result.get("grid_count", 0),
            len(result["rows"]),
        )
        return jsonify(result), status
    except Exception as exc:
        log.error("Pending ESI transaction API error: %s", exc, exc_info=True)
        return jsonify(success=False, rows=[], grid_count=0, message=str(exc)), 500


@windchill_monitoring_page2_bp.post("/api/windchill-monitoring/onr-doc-history")
def onr_doc_history_api():
    log.info("ONR Document History scrape triggered.")
    try:
        result = scrape_onr_doc_history(
            save_history=True,
            days_back=_page2_filter_days("onr_date_range_days", CAPTURE_DAYS_BACK),
        )
        if result.get("success"):
            history_rows, history_total = load_onr_doc_history_from_history()
            history_rows = annotate_missed_workdays(history_rows)
            result["rows"] = _clean_rows(history_rows)
            result["total_versions"] = max(
                int(result.get("total_versions") or 0), history_total
            )
        else:
            result["rows"] = _clean_rows(result.get("rows"))
        result["cache_gaps"] = build_cache_update_gaps(result["rows"])
        result["gap_lookback_days"] = CAPTURE_DAYS_BACK
        if result.get("success"):
            result["completed_at"] = record_tracker_completion("onr_doc")
        status = 200 if result.get("success") else 500
        log.info(
            "ONR Document History: %s total version(s).",
            result.get("total_versions", 0),
        )
        return jsonify(result), status
    except Exception as exc:
        log.error("ONR Document History API error: %s", exc, exc_info=True)
        return jsonify(success=False, rows=[], total_versions=0, message=str(exc)), 500
