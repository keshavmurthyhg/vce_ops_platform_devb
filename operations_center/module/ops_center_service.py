# =============================================================================
#  OPERATIONS CENTER — DASHBOARD SERVICE
#  operations_center/module/ops_center_service.py
#
#  Aggregates data from all loaders, computes summary KPIs, reads data-file
#  modification timestamps, and returns a single dict consumed by the routes
#  layer and injected into the Jinja2 template.
# =============================================================================

import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

# ── Sub-module loaders ────────────────────────────────────────────────────────
from operations_center.module.ops_center_data_loader import (
    load_support_mails,
    load_integration_failures,
    parse_failure_time,
)
from operations_center.module.ops_center_incident_engine import (
    detect_critical_failures,
)
from operations_center.module.ops_center_incident_loader import (
    load_incident_tracker,
)
from operations_center.module.ops_center_azure_loader import (
    load_azure_tracker,
)
from common.config import USE_AZURE_API
from operations_center.module.ops_center_ptc_loader import (
    load_ptc_tracker,
)
from common.utils.preferences import load_preferences
from common.utils.parsers import parse_mixed_date

# ── Platform logger ───────────────────────────────────────────────────────────
try:
    from common.logger import setup_logger
    log = setup_logger("operations_center")
except Exception:
    import logging
    log = logging.getLogger("operations_center")


def _get_records_limit() -> int:
    """Settings -> Automation -> "Records to collect" — how many rows to
    collect from Outlook per run AND how many CSV history rows to load for
    Support Emails / PROD Failures. Raise this if a high-volume period (e.g.
    a weekend outage) is getting truncated out of a date-range filter."""
    try:
        prefs = load_preferences("ops", {"automation": {"records_limit": 500}})
        return int(prefs.get("automation", {}).get("records_limit") or 500)
    except Exception as exc:
        log.warning(f"Could not read records_limit preference, defaulting to 500: {exc}")
        return 500


# ─────────────────────────────────────────────────────────────────────────────
#  HELPER — data file last-modified timestamp
# ─────────────────────────────────────────────────────────────────────────────

CET_CEST = ZoneInfo("Europe/Berlin")
IST = ZoneInfo("Asia/Kolkata")


def _format_cet_timestamp(dt: datetime) -> str:
    """Match the dual-zone timestamp used by Windchill Monitoring cards."""
    eu_dt = dt.astimezone(CET_CEST)
    ist_dt = dt.astimezone(IST)
    previous_day = " −1d" if eu_dt.date() < ist_dt.date() else ""
    return (
        f"{ist_dt.strftime('%d-%b-%Y')} · {eu_dt.strftime('%H:%M')} CET"
        f"{previous_day} | {ist_dt.strftime('%H:%M')} IST"
    )


def _file_last_updated(rel_path: str) -> str:
    """
    Return a human-readable timestamp for when a data file was last modified.
    Example output: '19-Jun-2026 · 14:32 CET | 18:02 IST'
    Returns 'File not found' or 'Unknown' on error.
    """
    try:
        p = Path(rel_path)
        if not p.exists():
            log.warning(f"Data file not found: {rel_path}")
            return "File not found"
        dt = datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc)
        return _format_cet_timestamp(dt)
    except Exception as exc:
        log.error(f"Could not read mtime for {rel_path}: {exc}")
        return "Unknown"


def _now_label() -> str:
    """Same format as _file_last_updated, stamped with the current time.
    Used for sources fetched live on every page load, where a file mtime
    would reflect a stale on-disk fallback instead of the live fetch."""
    return _format_cet_timestamp(datetime.now(timezone.utc))


# ─────────────────────────────────────────────────────────────────────────────
#  DASHBOARD DEFAULT FILTERS
#  Mirrors the sidebar default filter each section opens with, so the
#  Dashboard KPI tiles / mini cards agree with what the section tab shows.
# ─────────────────────────────────────────────────────────────────────────────

def _default_support(rows):
    return [
        r for r in rows
        if "Action Required" in str(r.get("Categories", ""))
    ]

def _default_failure(rows):
    return [
        r for r in rows
        if str(r.get("Environment", "")).upper() == "PROD"
    ]

def _default_incident(rows):
    return [
        r for r in rows
        if str(r.get("Status", "")) == "On Hold"
    ]

def _default_ptc(rows):
    return [
        r for r in rows
        if str(r.get("Status", "")) in ("Working", "On Hold", "Information Received")
    ]

def _default_azure(rows):
    excluded = {"closed", "resolved"}
    return [
        r for r in rows
        if str(r.get("Status", "")).strip().lower() not in excluded
    ]


_DASHBOARD_DATE_FIELDS = (
    "raw_created_date", "Created Date", "created_date", "Date Received",
    "date_received", "Failure Time", "failure_time", "Opened", "opened_at",
    "Created", "created", "Modified Date", "modified_date",
)

# Default dashboard windows are intentionally independent from table filters.
# The PROD Failures table opens on the complete history (with PROD selected),
# while its headline KPI and mini-card focus on the most recent seven days.
_DEFAULT_DASHBOARD_RANGE_DAYS = {
    "failure": {"kpi_days": 7, "mini_card_days": 7},
}


def dashboard_range_days(ranges, tracker, key):
    """Resolve a KPI/mini-card lookback without affecting table history."""
    value = ranges.get(tracker, {})
    if value.get("mode") == "manual":
        return value.get(key, 0)
    return _DEFAULT_DASHBOARD_RANGE_DAYS.get(tracker, {}).get(key, 0)


def filter_dashboard_range(rows, days):
    """Limit KPI/mini-card rows to a configurable rolling lookback."""
    try:
        days = int(days or 0)
    except (TypeError, ValueError):
        days = 0
    if days <= 0:
        return list(rows or [])
    cutoff = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days)
    filtered = []
    for row in rows or []:
        date_item = next(((key, row.get(key)) for key in _DASHBOARD_DATE_FIELDS if row.get(key)), None)
        if date_item is None:
            continue
        field, raw = date_item
        # Failure history already uses a strict canonical format. Avoid the
        # much heavier pandas parser for thousands of rows on every request.
        parsed = parse_failure_time(raw) if field in {"Failure Time", "failure_time"} else parse_mixed_date(raw)
        if parsed is None:
            continue
        try:
            value = parsed.to_pydatetime() if hasattr(parsed, "to_pydatetime") else parsed
            if value.replace(tzinfo=None) >= cutoff:
                filtered.append(row)
        except (TypeError, ValueError):
            continue
    return filtered


# ─────────────────────────────────────────────────────────────────────────────
#  MINI-CARD ID SHORTENING
#  Raw object identifiers (e.g. "wt.doc.WTDocument:20179293484") and known
#  verbose object descriptions are compressed for mini-card display only —
#  the full section tables always show the original value untouched.
# ─────────────────────────────────────────────────────────────────────────────

_MINI_ID_ABBREV = {
    "Scheduler MCN Planned Date Update": "MCN Scheduler",
}
_WT_OID_RE = re.compile(r"wt\.\w+\.WT(\w+):(\d+)")

def _shorten_display_id(value):
    value = str(value or "").strip()
    if not value:
        return value
    if value in _MINI_ID_ABBREV:
        return _MINI_ID_ABBREV[value]
    m = _WT_OID_RE.match(value)
    if m:
        return m.group(1)[0].upper() + m.group(2)
    return value

def _annotate_mini_ids(rows, *source_keys):
    for r in rows:
        raw = next((r.get(k) for k in source_keys if r.get(k)), "")
        r["_mini_id"] = _shorten_display_id(raw)
    return rows


def _format_mini_date(value):
    """Format a failure timestamp for the compact dashboard card."""
    raw = str(value or "").strip()
    if not raw:
        return ""

    # Failure data commonly includes a trailing CET/CEST timezone label,
    # which datetime.fromisoformat does not accept.
    normalized = re.sub(r"\s+(?:CEST|CET)$", "", raw, flags=re.IGNORECASE)
    try:
        parsed = datetime.fromisoformat(normalized.replace("Z", "+00:00"))
    except ValueError:
        for date_format in ("%d-%b-%Y", "%d %b %Y", "%m/%d/%Y"):
            try:
                parsed = datetime.strptime(normalized, date_format)
                break
            except ValueError:
                continue
        else:
            return raw
    return parsed.strftime("%d-%b-%Y")


def _annotate_mini_dates(rows, *source_keys):
    for row in rows:
        raw = next((row.get(key) for key in source_keys if row.get(key)), "")
        row["_mini_date"] = _format_mini_date(raw)
    return rows


# ─────────────────────────────────────────────────────────────────────────────
#  MAIN SERVICE FUNCTION
# ─────────────────────────────────────────────────────────────────────────────

def get_operations_dashboard_data(refresh_azure=False) -> dict:
    """
    Load all data sources, compute KPI summaries, and return a unified dict.

    Keys returned
    ─────────────
    support_data     list[dict]  – Support e-mail records
    failure_data     list[dict]  – Integration failure records
    incident_data    list[dict]  – ServiceNow incident records
    azure_data       list[dict]  – Azure DevOps bug records
    ptc_data         list[dict]  – PTC Case Tracker records
    summary          dict        – Aggregated KPI counts
    data_ages        dict        – Last-modified labels for each source file
    """
    log.info("Loading Operations Center dashboard data…")

    ranges = load_preferences("ops", {}).get("dashboard_data_ranges", {})

    # ── Load each data source ─────────────────────────────────────────────────
    # records_limit controls live collection only. Dashboard/table display
    # always reads complete persisted history; KPI chips and table controls
    # are responsible for narrowing that data in the UI.
    support_data  = load_support_mails(limit=0)
    log.info(f"  Support e-mails  : {len(support_data)} rows (full history)")

    failure_data  = load_integration_failures(limit=0)
    log.info(f"  Failures         : {len(failure_data)} rows (full history)")

    incident_data = load_incident_tracker()
    log.info(f"  Incidents (SNOW) : {len(incident_data)} rows")

    azure_data    = load_azure_tracker(refresh=refresh_azure)
    log.info(f"  Azure bugs       : {len(azure_data)} rows")

    ptc_data      = load_ptc_tracker()
    log.info(f"  PTC cases        : {len(ptc_data)} rows")

    # ── Default-filtered views (same defaults as each section's sidebar) ──────
    support_default  = _default_support(support_data)
    failure_default  = _default_failure(failure_data)
    incident_default = _default_incident(incident_data)
    ptc_default       = _default_ptc(ptc_data)
    support_dashboard = filter_dashboard_range(support_default, dashboard_range_days(ranges, "support", "mini_card_days"))
    failure_dashboard = filter_dashboard_range(failure_default, dashboard_range_days(ranges, "failure", "mini_card_days"))
    incident_dashboard = filter_dashboard_range(incident_default, dashboard_range_days(ranges, "incident", "mini_card_days"))
    ptc_dashboard = filter_dashboard_range(ptc_default, dashboard_range_days(ranges, "ptc", "mini_card_days"))

    _annotate_mini_ids(failure_dashboard, "Object Number", "object_number", "Object")
    _annotate_mini_dates(failure_dashboard, "Failure Time", "failure_time", "Time")
    _annotate_mini_ids(ptc_dashboard, "Number")

    # ── Derived KPIs ──────────────────────────────────────────────────────────
    support_kpi = filter_dashboard_range(support_default, dashboard_range_days(ranges, "support", "kpi_days"))
    failure_kpi = filter_dashboard_range(failure_default, dashboard_range_days(ranges, "failure", "kpi_days"))
    incident_kpi = filter_dashboard_range(incident_default, dashboard_range_days(ranges, "incident", "kpi_days"))
    ptc_kpi = filter_dashboard_range(ptc_default, dashboard_range_days(ranges, "ptc", "kpi_days"))
    pending_actions  = len(support_kpi)
    critical_servers = detect_critical_failures(filter_dashboard_range(failure_data, dashboard_range_days(ranges, "failure", "kpi_days")))

    summary = {
        "support_count"   : len(support_kpi),
        "failure_count"   : len(failure_kpi),
        "pending_actions" : pending_actions,
        "critical_servers": len(critical_servers),
        "active_incidents": len(incident_kpi),
        "azure_count"     : len(filter_dashboard_range(_default_azure(azure_data), dashboard_range_days(ranges, "azure", "kpi_days"))),
        "ptc_count"       : len(ptc_kpi),
    }
    log.info(f"  Summary KPIs     : {summary}")

    # ── Data-file modification timestamps ─────────────────────────────────────
    data_ages = {
        "incident": _file_last_updated("data/Snow.xlsx"),
        "azure"   : _now_label() if USE_AZURE_API else _file_last_updated("data/Azure.csv"),
        "ptc"     : _file_last_updated("data/Ptc.csv"),
        "failure" : _file_last_updated("data/history/integration_failures_history.csv"),
    }
    log.info(f"  Data ages        : {data_ages}")

    log.info("Operations Center dashboard data loaded successfully.")
    return {
        "support_data"      : support_data,
        "failure_data"      : failure_data,
        "failure_dashboard" : failure_dashboard,
        "incident_data"     : incident_data,
        "azure_data"        : azure_data,
        "ptc_data"          : ptc_data,
        "incident_dashboard": incident_dashboard,
        "ptc_dashboard"     : ptc_dashboard,
        "summary"           : summary,
        "data_ages"         : data_ages,
    }
