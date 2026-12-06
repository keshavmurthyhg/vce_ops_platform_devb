# =============================================================================
#  COMMAND CENTER — WINDCHILL MONITORING KPI SNAPSHOT
#  command_center/module/wm_kpi_service.py
#
#  Read-only rollup of the 7 tracker tiles shown on the Windchill Monitoring
#  dashboard. Always reads the shared history CSVs that scrape_windchill_
#  data() and load_cadadmin_checkout_from_history() already fall back to —
#  never triggers live Selenium automation against Windchill.
# =============================================================================

from datetime import datetime, timedelta, timezone
import re
import pandas as pd

from windchill_monitoring.module.windchill_scraper import scrape_windchill_data
from windchill_monitoring.module.cadadmin_checkout_scraper import (
    load_cadadmin_checkout_from_history
)
from common.utils.wm_streak_tracker import get_stuck_wvs_jobs, get_cadadmin_streak
from common.utils.parsers import parse_mixed_date
from common.utils.business_time import weekday_hours_between
from common.utils.preferences import load_preferences
from common.utils.custom_filters import apply_custom_filters
from windchill_monitoring.module.failed_esi_phase1_scraper import load_failed_change_notices_from_history
from windchill_monitoring.module.pending_esi_phase1_scraper import load_pending_esi_transactions_from_history
from windchill_monitoring.module.onr_doc_history_scraper import load_onr_doc_history_from_history
from windchill_monitoring.module.wvs_jobs_scraper import load_wvs_job_summary
from windchill_monitoring.module.authoring_app_statistics_scraper import (
    load_latest_authoring_application_statistics,
)

try:
    from common.logger import setup_logger
    log = setup_logger("command_center")
except Exception:
    import logging
    log = logging.getLogger("command_center")


def _distinct_count(rows, *keys):
    values = {
        next((str(row.get(key) or "").strip() for key in keys if row.get(key)), "")
        for row in rows
    }
    return len(values - {""})


def _cache_age(rows):
    values = [str(row.get("last_modified") or "").strip() for row in rows]
    values = [value for value in values if value]
    if not values:
        return "—"
    try:
        zones = {"CEST": 2, "CET": 1, "IST": 5.5, "UTC": 0, "Z": 0}
        parsed = []
        for value in values:
            match = re.search(r"\s+(CEST|CET|IST|UTC|Z)$", value, re.IGNORECASE)
            zone = timezone.utc
            if match:
                offset = zones[match.group(1).upper()]
                zone = timezone(timedelta(hours=offset))
                value = value[:match.start()].strip()
            stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
            parsed.append(stamp if stamp.tzinfo else stamp.replace(tzinfo=zone))
        latest = max(parsed)
        hours = weekday_hours_between(latest, datetime.now(timezone.utc))
        return f"{round(hours)}h" if hours < 24 else f"{int(hours // 24)}d"
    except (TypeError, ValueError):
        return "—"


def _wm_row(kpi, type_, row_id, title, owner="", status="", details="", created=""):
    """Normalize unlike WM tracker schemas for Command Center's shared grid."""
    return {
        "source": "WM",
        "wm_kpi": kpi,
        "type": type_,
        "id": str(row_id or ""),
        "url": None,
        "title": str(title or ""),
        "owner": str(owner or ""),
        "status": str(status or ""),
        "priority": "",
        "created_by": str(details or ""),
        "created": str(created or ""),
    }


def _onr_ages_from_previous_update(rows):
    """Return elapsed days/hours from each ONR update's preceding update."""
    timeline = []
    for index, row in enumerate(rows or []):
        raw = row.get("last_modified") or row.get("captured_at")
        normalized = re.sub(
            r"\s+(?:CEST|CET|IST|UTC|GMT|Z)$", "", str(raw or "").strip(),
            flags=re.IGNORECASE,
        )
        parsed = parse_mixed_date(normalized)
        if parsed is not None and not pd.isna(parsed):
            timeline.append((index, parsed.to_pydatetime().replace(tzinfo=None)))
    timeline.sort(key=lambda item: item[1])
    ages = {index: "—" for index in range(len(rows or []))}
    for position in range(1, len(timeline)):
        index, current = timeline[position]
        previous = timeline[position - 1][1]
        # Normally cache age follows the Ops working-week convention. When a
        # cache was actually updated on a weekend, however, that real update
        # becomes the timer origin and the full interval to the next update
        # must be retained.
        if previous.weekday() >= 5:
            elapsed_hours = (current - previous).total_seconds() / 3600
        else:
            elapsed_hours = weekday_hours_between(previous, current)
        total_hours = max(0, int(elapsed_hours))
        days, hours = divmod(total_hours, 24)
        ages[index] = f"{days}d {hours}h" if days else f"{hours}h"
    return [ages[index] for index in range(len(rows or []))]


def _worker_identity(name):
    """Return the WM-facing short worker number and configured queue type."""
    value = str(name or "").strip()
    if not value:
        return "", ""
    normalized = value.casefold()
    if re.search(r"wvm1(480|481)", normalized):
        queue = "CATIATWXQUEUE"
    elif re.search(r"wvm1(486|487|488|605)", normalized):
        queue = "CATIAHUGEASM"
    elif re.search(r"wvm1(482|483|484|485|602|603|604)", normalized):
        queue = "CATIAQUEUE"
    elif "wvm" in normalized:
        queue = "CATIAQUEUE"
    elif "13403" in normalized or "13404" in normalized:
        queue = "CREOQUEUE"
    elif "18415" in normalized or "19368" in normalized:
        queue = "CATIAATB"
    elif "thumbnail" in normalized:
        queue = "THUMBNAIL"
    elif "15669" in normalized or "15666" in normalized or "illustrat" in normalized:
        queue = "CREOILLUSTRATE"
    elif "15670" in normalized or "office" in normalized:
        queue = "OFFICEQUEUE"
    else:
        queue = "OTHER"

    short_name = re.sub(r"\.(?:got\.volvo\.net|vcn\.ds\.volvo\.net).*$", "", value, flags=re.I)
    short_name = re.sub(r"-(?:PROE|CATIAV5|THUMBNAIL|ILLUSTRATE|OFFICE):\d+$", "", short_name, flags=re.I)
    short_name = re.sub(r"^segotwvm", "vm", short_name, flags=re.I)
    short_name = re.sub(r"^segotn", "", short_name, flags=re.I)
    short_name = re.sub(r"^segotw", "w", short_name, flags=re.I)
    return short_name.strip() or value.split(".", 1)[0], queue


def _worker_priority(success, failed):
    """Map a non-zero worker failure rate to 25-point priority bands."""
    try:
        success_count = max(0, int(float(success or 0)))
        failed_count = max(0, int(float(failed or 0)))
    except (TypeError, ValueError):
        return "", 0.0
    total = success_count + failed_count
    failure_rate = (failed_count / total * 100) if total else 0.0
    if failure_rate > 75:
        return "P1", failure_rate
    if failure_rate > 50:
        return "P2", failure_rate
    if failure_rate > 25:
        return "P3", failure_rate
    if failed_count:
        return "P4", failure_rate
    return "", failure_rate


def _worker_captured_display(value):
    raw = str(value or "").strip()
    if not raw:
        return ""
    zone_match = re.search(r"\b(CEST|CET|IST|UTC|GMT|Z)\b", raw, re.IGNORECASE)
    parsed = parse_mixed_date(re.sub(r"\s+(?:CEST|CET|IST|UTC|GMT|Z)$", "", raw, flags=re.IGNORECASE))
    if parsed is None or pd.isna(parsed):
        return raw
    zone = zone_match.group(1).upper() if zone_match else "IST"
    return f"{parsed.strftime('%d-%b-%Y %H:%M')} {zone}"


def _unique_rows(rows, *keys):
    result, seen = [], set()
    for row in rows:
        identity = next((str(row.get(key) or "").strip() for key in keys if row.get(key)), "")
        if identity and identity not in seen:
            seen.add(identity)
            result.append(row)
    return result


def _normalized(value):
    return " ".join(str(value or "").casefold().split())


def _daily_date_key(value):
    parsed = parse_mixed_date(value)
    if parsed is not None and not pd.isna(parsed):
        return parsed.strftime("%Y-%m-%d")
    return _normalized(value)


def _within_last_days(value, days=7):
    normalized = re.sub(
        r"\s+(?:CEST|CET|IST|UTC|Z)$", "", str(value or "").strip(),
        flags=re.IGNORECASE,
    )
    parsed = parse_mixed_date(normalized)
    if parsed is None or pd.isna(parsed):
        # Live native rows can omit their collection timestamp; keep those
        # rather than silently dropping a currently displayed failure.
        return True
    cutoff = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days)
    return parsed.to_pydatetime().replace(tzinfo=None) >= cutoff


ESI_DATE_RANGES = {"last_1_day", "today", "yesterday"}


def _filter_esi_rows(rows, date_range="last_1_day", now=None):
    """Filter ESI rows by transaction date, never by history capture time."""
    date_range = date_range if date_range in ESI_DATE_RANGES else "last_1_day"
    today = (now or datetime.now()).date()
    yesterday = today - timedelta(days=1)
    allowed = {
        "today": {today},
        "yesterday": {yesterday},
        "last_1_day": {yesterday, today},
    }[date_range]
    result = []
    for row in rows:
        parsed = parse_mixed_date(row.get("start_date"))
        if parsed is not None and not pd.isna(parsed) and parsed.date() in allowed:
            result.append(row)
    return result


def _deduplicate_wm_failures_daily(rows):
    """Collapse repeated WM snapshots of the same failure on the same day.

    A transaction id may change between scrapes, so the logical identity is
    based on the failure's object, target, state and metadata instead.
    """
    result, seen = [], set()
    for row in rows:
        if row.get("wm_kpi") != "wm_integration_failures":
            result.append(row)
            continue
        identity = (
            _daily_date_key(row.get("created")),
            _normalized(row.get("title")),
            _normalized(row.get("owner")),
            _normalized(row.get("status")),
            _normalized(row.get("created_by")),
        )
        if not any(identity):
            identity = ("record", _normalized(row.get("id")))
        if identity in seen:
            continue
        seen.add(identity)
        result.append(row)
    return result


def _transaction_rows(transactions):
    return _deduplicate_wm_failures_daily([
        _wm_row(
            "wm_integration_failures", "Integration Failure", row.get("tx_id"),
            row.get("object"), row.get("target"), row.get("status"),
            " · ".join(filter(None, [row.get("action"), row.get("notes")])),
            row.get("time") or row.get("collected_at"),
        )
        for row in transactions
    ])


def get_wm_table_rows(esi_date_range="last_1_day") -> list:
    """Return all seven WM trackers in one Command Center table schema."""
    try:
        wm_data = scrape_windchill_data()
    except Exception:
        wm_data = {"transactions": [], "wvs_queue": [], "worker_stats": []}
    try:
        cadadmin, _ = load_cadadmin_checkout_from_history()
    except Exception:
        cadadmin = []
    try:
        failed_esi, _ = load_failed_change_notices_from_history(all_history=True)
    except Exception:
        failed_esi = []
    try:
        pending_esi, _ = load_pending_esi_transactions_from_history(all_history=True)
    except Exception:
        pending_esi = []
    try:
        onr_rows, _ = load_onr_doc_history_from_history()
    except Exception:
        onr_rows = []

    rows = []
    for row in wm_data.get("transactions", []):
        rows.append(_wm_row("wm_integration_failures", "Integration Failure", row.get("tx_id"),
                            row.get("object"), row.get("target"), row.get("status"),
                            " · ".join(filter(None, [row.get("action"), row.get("notes")])),
                            row.get("time") or row.get("collected_at")))
    for row in wm_data.get("wvs_queue", []):
        if str(row.get("status", "")).upper() not in {"READY", "EXECUTING"}:
            continue
        rows.append(_wm_row("wm_active_wvs_jobs", "WVS Job", row.get("job"), row.get("name"),
                            row.get("queue"), row.get("status"), row.get("user"),
                            row.get("capture_timestamp")))
    for row in wm_data.get("worker_stats", []):
        worker_number, worker_designation = _worker_identity(row.get("name"))
        success = row.get("success", "")
        failed = row.get("failed", "")
        total = row.get("total", "")
        priority, failure_rate = _worker_priority(success, failed)
        worker_row = _wm_row(
            "wm_worker_nodes", "Worker Node", worker_number,
            f"{success} successful / {failed} failed", worker_designation,
            "Active", total, row.get("captured_at"),
        )
        worker_row.update({
            "priority": priority,
            "worker_success": success,
            "worker_failed": failed,
            "worker_total": total,
            "worker_failure_rate": round(failure_rate, 2),
            "worker_captured_display": _worker_captured_display(row.get("captured_at")),
        })
        rows.append(worker_row)
    for row in cadadmin:
        rows.append(_wm_row("wm_cadadmin_checked_out", "Cadadmin Checkout", row.get("number"),
                            row.get("name"), row.get("location"), row.get("state"),
                            " · ".join(filter(None, [row.get("type"), row.get("version"), row.get("checked_out_by")])),
                            row.get("checkout_date") or row.get("capture_timestamp")))
    failed_esi = _filter_esi_rows(failed_esi, esi_date_range)
    pending_esi = _filter_esi_rows(pending_esi, esi_date_range)
    for row in _unique_rows(failed_esi, "dcn_number"):
        rows.append(_wm_row("wm_failed_esi_transactions", "Failed ESI Transaction", row.get("dcn_number"),
                            row.get("name") or row.get("description"), row.get("distribution_target"),
                            row.get("status") or row.get("state"), row.get("reason"),
                            row.get("start_date") or row.get("captured_at")))
    for row in _unique_rows(pending_esi, "dcn_number", "part_number"):
        rows.append(_wm_row("wm_pending_esi_transactions", "Pending ESI Transaction",
                            row.get("dcn_number") or row.get("part_number"),
                            row.get("name") or row.get("description"), row.get("distribution_target"),
                            row.get("status") or row.get("state"), row.get("reason"),
                            row.get("start_date") or row.get("captured_at")))
    onr_ages = _onr_ages_from_previous_update(onr_rows)
    for row, age in zip(onr_rows, onr_ages):
        normalized = _wm_row("wm_onr_cache_age", "ONR Doc Cache Update", row.get("version"),
                             row.get("file_name"), row.get("modified_by"), row.get("state"),
                             " · ".join(filter(None, [row.get("size"), row.get("comments")])),
                             row.get("last_modified") or row.get("captured_at"))
        normalized["age"] = age
        normalized["onr_last_modified_display"] = _worker_captured_display(
            row.get("last_modified") or row.get("captured_at")
        )
        rows.append(normalized)
    return _deduplicate_wm_failures_daily(rows)


def get_wm_kpis(esi_date_range="last_1_day") -> dict:

    try:
        wm_data = scrape_windchill_data()
    except Exception as ex:
        print(f"WM data load failed : {ex}")
        wm_data = {"worker_stats": [], "wvs_queue": []}

    transactions = [
        row for row in wm_data.get("transactions", [])
        if _within_last_days(row.get("time") or row.get("collected_at"), 7)
    ]
    wvs_queue = wm_data.get("wvs_queue", [])
    worker_stats = wm_data.get("worker_stats", [])
    try:
        authoring_app_stats = load_latest_authoring_application_statistics()
    except Exception as ex:
        print(f"Authoring application statistics load failed : {ex}")
        authoring_app_stats = []

    try:
        cadadmin_rows, _ = load_cadadmin_checkout_from_history()
    except Exception as ex:
        print(f"Cadadmin load failed : {ex}")
        cadadmin_rows = []

    wm_filters = load_preferences("wm", {}).get("custom_filters", [])
    if wm_filters:
        transactions = apply_custom_filters(transactions, wm_filters, tracker="transactions")
        wvs_queue = apply_custom_filters(wvs_queue, wm_filters, tracker="wvs")
        worker_stats = apply_custom_filters(worker_stats, wm_filters, tracker="worker")
        cadadmin_rows = apply_custom_filters(cadadmin_rows, wm_filters, tracker="cadadmin")

    # Prefer the exact per-queue filtered summary; fall back to legacy totals
    # until the new collector has produced its first snapshot.
    wvs_summary_payload = load_wvs_job_summary()
    wvs_queue_summary = []
    for row in wvs_summary_payload.get("queue_summary", []):
        try:
            wvs_queue_summary.append({
                "queue_name": str(row.get("queue_name") or ""),
                "ready_jobs": int(row.get("ready_jobs", 0) or 0),
                "executing_jobs": int(row.get("executing_jobs", 0) or 0),
            })
        except (TypeError, ValueError):
            continue
    # A WVS KPI is valid only when its per-queue summary exists.  Do not fall
    # back to the separately scraped grid header: that would make the tile
    # disagree with the queue rows (especially at Windchill's 5,000 cap).
    if wvs_queue_summary:
        ready = sum(row["ready_jobs"] for row in wvs_queue_summary)
        executing = sum(row["executing_jobs"] for row in wvs_queue_summary)
    else:
        ready = None
        executing = None
    grid_total_available = (
        isinstance(ready, int) and ready >= 0
        and isinstance(executing, int) and executing >= 0
    )
    active_wvs_jobs = ready + executing if grid_total_available else "—"

    try:
        failed_esi, _ = load_failed_change_notices_from_history(all_history=True)
    except Exception as ex:
        print(f"Failed ESI load failed : {ex}")
        failed_esi = []
    try:
        pending_esi, _ = load_pending_esi_transactions_from_history(all_history=True)
    except Exception as ex:
        print(f"Pending ESI load failed : {ex}")
        pending_esi = []
    try:
        onr_rows, _ = load_onr_doc_history_from_history()
    except Exception as ex:
        print(f"ONR history load failed : {ex}")
        onr_rows = []

    failed_esi = _filter_esi_rows(failed_esi, esi_date_range)
    pending_esi = _filter_esi_rows(pending_esi, esi_date_range)

    kpis = {
        # Not computed on the Windchill Monitoring dashboard itself either
        # (its own tile shows the same "—" placeholder) — kept as a dash
        # here rather than inventing a number WM's own page doesn't show.
        "integration_failures": len(_transaction_rows(transactions)) or "—",
        "active_wvs_jobs": active_wvs_jobs,
        "worker_nodes": len(worker_stats) or "—",
        "cadadmin_checked_out": len(cadadmin_rows) or "—",
        "failed_esi_transactions": _distinct_count(failed_esi, "dcn_number"),
        "pending_esi_transactions": _distinct_count(pending_esi, "dcn_number", "part_number"),
        "onr_cache_age": _cache_age(onr_rows),
        # Exposed on top of the 4 dashboard tiles above, for
        # teams_notifier.py's WM alert (ready-jobs and high-failure-worker
        # thresholds need the split/raw data, not just the combined count).
        "ready_jobs": ready if isinstance(ready, int) else 0,
        "executing_jobs": executing if isinstance(executing, int) else 0,
        "wvs_summary_available": grid_total_available,
        "wvs_queue_summary": wvs_queue_summary,
        "wvs_summary_captured_at": wvs_summary_payload.get("captured_at", ""),
        "worker_stats": worker_stats,
        "authoring_app_stats": authoring_app_stats,
        # Read-only view of state that wm_scheduler.py's automation ticks
        # (not this function) actually advance — see
        # common/utils/wm_streak_tracker.py. Never re-derived from wm_data
        # here, since "3 consecutive automation triggers" has to mean actual
        # scheduler runs, not dashboard polls of this function.
        "stuck_wvs_jobs": get_stuck_wvs_jobs(),
        "cadadmin_streak": get_cadadmin_streak(),
        # Raw, already-collected rows consumed only by the isolated central
        # alert engine. No scraper behavior is changed or repeated here.
        "wvs_jobs": wvs_queue,
        "cadadmin_rows": cadadmin_rows,
        "failed_esi_rows": [{**row, "type": "failed"} for row in failed_esi],
        "pending_esi_rows": [{**row, "type": "pending"} for row in pending_esi],
        "onr_rows": onr_rows,
    }

    log.info("WM KPI snapshot ready: ready=%s workers=%s cadadmin=%s", ready, len(worker_stats), len(cadadmin_rows))

    return kpis
