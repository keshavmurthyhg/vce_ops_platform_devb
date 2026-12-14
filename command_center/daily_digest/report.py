"""Build the twice-daily Command Center operations email.

The module is deliberately read-only. Live collection is orchestrated by
``run_digest.py`` before these loaders are called, keeping report generation
repeatable and easy to test.
"""

from __future__ import annotations

import csv
import colorsys
import hashlib
import html
import json
import re
from copy import copy
from datetime import date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import pandas as pd
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from command_center.module.command_center_service import get_command_center_summary
from command_center.module.wm_kpi_service import get_wm_kpis
from common.config import AZURE_CSV_PATH, PTC_CSV_PATH, SNOW_EXCEL_PATH
from common.utils.alert_subjects import format_alert_subject
from common.utils.links import (
    AZURE_AUTOMATION_URL,
    AZURE_BUG_URL,
    AZURE_VPA_URL,
    JIRA_ARCHIVE_URL,
    PTC_AUTOMATION_URL,
    PTC_CASE_URL,
    SNOW_AUTOMATION_URL,
    SNOW_INCIDENT_URL,
    WINDCHILL_AUTOMATION_URL,
    get_url,
)
from common.utils.parsers import parse_mixed_date
from common.utils.business_time import weekday_hours_between
from operations_center.module.ops_center_data_loader import (
    load_integration_failures,
    load_support_mails,
    parse_failure_time,
)
from operations_center.module.ops_center_incident_loader import load_incident_tracker
from operations_center.module.ops_center_azure_loader import load_azure_tracker
from operations_center.module.ops_center_ptc_loader import load_all_ptc_case_statuses, load_ptc_tracker
from operations_center.module.ops_user_stories_collector import load_user_stories_tracker
from common.config import ENV
from search.module.data_loader import (
    _extract_azure_bugs,
    _extract_azure_vpa,
    _extract_ptc_articles,
)
from windchill_monitoring.module.cadadmin_checkout_scraper import (
    WINDCHILL_HOME_URL,
    load_cadadmin_checkout_from_history,
)
from windchill_monitoring.module.esi_transaction_admin_scraper import ESI_ADMIN_URL
from windchill_monitoring.module.failed_esi_phase1_scraper import (
    load_failed_change_notices_from_history,
    normalize_failed_esi_rows,
)
from windchill_monitoring.module.onr_doc_history_scraper import (
    ONR_DOC_URL,
    load_onr_doc_history_from_history,
)
from windchill_monitoring.module.pending_esi_phase1_scraper import (
    load_pending_esi_transactions_from_history,
)
from windchill_monitoring.module.transaction_filter_scraper import TRANSACTION_URL
from windchill_monitoring.module.windchill_scraper import scrape_windchill_data
from windchill_monitoring.module.wvs_queue_scraper import WVS_MONITOR_URL


IST = ZoneInfo("Asia/Kolkata")
BERLIN = ZoneInfo("Europe/Berlin")
PROJECT_ROOT = Path(__file__).resolve().parents[2]
AZURE_BUGS_URL = AZURE_BUG_URL.rsplit("/edit/", 1)[0]
AZURE_STORIES_URL = AZURE_VPA_URL.rsplit("/edit/", 1)[0]
OUTLOOK_SEARCH_URL = "https://outlook.office.com/mail/search?q={}"
ACTIVE_STORY_STATES = {"active", "approved", "verification"}
RESOLVED_STATES = {"resolved", "closed", "cancelled", "canceled", "done", "rejected"}
P1_P2_ACTIVE_STATES = {"new", "in progress", "on hold", "open"}
CALLER_WORDS = ("caller", "customer", "user", "requester", "client")
VENDOR_WORDS = ("vendor", "ptc", "supplier", "third party", "3rd party")
PTC_RE = re.compile(r"\bC?(\d{8})\b", re.IGNORECASE)
PTC_CASE_MENTION_RE = re.compile(
    r"\b(?:PTC\s+(?:support\s+)?case|case\s+(?:number|no\.?))\s*"
    r"(?:#|:|-)?\s*C?(\d{8})\b",
    re.IGNORECASE,
)
JIRA_RE = re.compile(r"\b(VCEPLM-\d+)\b", re.IGNORECASE)


def _jira_archive_rows():
    """Return legacy JIRA keys indexed to their archived Azure work items."""
    path = PROJECT_ROOT / "data" / "jira_archieve_08Dec2026.csv"
    try:
        frame = pd.read_csv(path, dtype=str).fillna("")
    except Exception:
        return {}
    rows = {}
    for row in frame.to_dict(orient="records"):
        match = JIRA_RE.search(_text(row.get("Title"), ""))
        if match:
            rows[match.group(1).upper()] = row
    return rows
_THREAD_PREFIX_RE = re.compile(r"^(?:(?:RE|FW|FWD|SV|AW)\s*:\s*)+", re.IGNORECASE)
_SUBJECT_STOP_WORDS = {"the", "a", "an", "in", "on", "for", "to", "of", "and", "or", "with", "new"}


def _normalized_incident_value(row, *keys):
    for key in keys:
        for candidate, value in row.items():
            if str(candidate).casefold() == key.casefold() and str(value or "").strip():
                return re.sub(r"[^a-z0-9]+", " ", str(value).casefold()).strip()
    return ""


def _active_priority_incidents(rows):
    """Return P1/P2 incidents that the latest SNOW data says are active."""
    active = []
    for row in rows or []:
        priority = _normalized_incident_value(row, "priority").replace("priority ", "", 1)
        status = _normalized_incident_value(row, "status", "state", "incident state")
        if priority in {"1", "2"} and status in P1_P2_ACTIVE_STATES:
            active.append(row)
    return active


def _priority_incident_rows(rows):
    """Render the current P1/P2 snapshot as a dedicated digest table."""
    rendered = []
    for index, row in enumerate(_active_priority_incidents(rows), 1):
        number = _text(row.get("Number") or row.get("number") or row.get("id"), "")
        rendered.append([
            str(index),
            _link(number, SNOW_AUTOMATION_URL),
            _esc(row.get("Description") or row.get("description") or row.get("title")),
            _badge(row.get("Priority") or row.get("priority"), "priority"),
            _badge(row.get("Status") or row.get("status") or row.get("State") or row.get("state"), "status"),
            _esc(row.get("Assigned To") or row.get("assigned_to") or row.get("owner")),
            _esc(row.get("Created Date") or row.get("created_date") or row.get("created")),
            _action_badge("Immediate attention"),
        ])
    return rendered


def _digest_central_alerts(feed_rows, incident_rows):
    """Gate the daily alert section on the latest full SNOW incident result.

    The shared feed is retained for other alert rows, but its P1/P2 entry is
    replaced with the current automation result. With no current active
    P1/P2 incident, the entire digest section is suppressed.
    """
    critical = _active_priority_incidents(incident_rows)
    if not critical:
        return []
    rows = [row for row in (feed_rows or []) if row.get("rule") != "critical_incidents"]
    rows.insert(0, {
        "tracker": "command_center",
        "rule": "critical_incidents",
        "title": f"{len(critical)} Priority 1/2 incident(s)",
        "actual": len(critical),
        "threshold": "Event",
        "details": critical,
    })
    return rows

# Shared report-wide semantic colors.  These are deliberately inline because
# classic Outlook strips or rewrites many class-based styles.
_BADGE_COLORS = {
    "red": ("#b42318", "#fee4e2", "#fda29b"),
    "amber": ("#92400e", "#fef3c7", "#fbbf24"),
    "green": ("#166534", "#dcfce7", "#86efac"),
    "blue": ("#1d4ed8", "#dbeafe", "#93c5fd"),
    "purple": ("#6b21a8", "#f3e8ff", "#d8b4fe"),
    "teal": ("#0f766e", "#ccfbf1", "#5eead4"),
    "slate": ("#475569", "#f1f5f9", "#cbd5e1"),
    "gold": ("#7a4b00", "#fff1b8", "#d6a700"),
    "yellow": ("#713f12", "#fef9c3", "#eab308"),
    "orange": ("#9a3412", "#ffedd5", "#fb923c"),
    "indigo": ("#3730a3", "#e0e7ff", "#a5b4fc"),
    "cyan": ("#155e75", "#cffafe", "#67e8f9"),
    "pink": ("#9d174d", "#fce7f3", "#f9a8d4"),
    "burgundy": ("#7f1d1d", "#fee2e2", "#dc2626"),
}
_CATEGORY_PALETTE = ("purple", "blue", "teal", "amber", "green", "red")


def _badge_color(value, kind="status"):
    """Return a stable semantic color name for a report label."""
    normalized = _text(value, "").casefold()
    if kind == "direction":
        return "purple" if "sent" in normalized else "teal" if "receiv" in normalized else "slate"
    if kind == "ready":
        return "green"
    if kind == "executing":
        return "cyan"
    if kind == "category":
        if "action required" in normalized:
            return "pink"
        if "awaiting vendor" in normalized or "waiting vendor" in normalized:
            return "orange"
        if "awaiting l3" in normalized or "waiting l3" in normalized:
            return "indigo"
        if "information" in normalized:
            return "cyan"
        return "slate"
    if kind == "environment":
        return {
            "prod": "burgundy", "production": "burgundy",
            "test": "cyan", "qa": "orange", "uat": "purple",
            "dev": "teal", "deva": "teal", "devb": "indigo",
        }.get(normalized, "slate")
    if normalized in {"on hold", "hold"}:
        return "red"
    if normalized in {"closed", "resolved", "completed", "complete"}:
        return "green"
    if normalized == "active":
        return "teal"
    if normalized == "approved":
        return "gold"
    if normalized == "verification":
        return "blue"
    if normalized in {"in work", "working"}:
        return "yellow"
    if normalized in {"information received", "information"}:
        return "purple"
    if normalized in {"spr filed", "filed"}:
        return "indigo"
    if normalized in {"pending", "awaiting"}:
        return "orange"
    if normalized == "ready":
        return "green"
    if normalized in {"executing", "running", "in progress"}:
        return "cyan"
    if any(word in normalized for word in ("fail", "error", "blocked", "rejected", "cancel")):
        return "burgundy"
    return "slate"


def _badge_style(value, kind="status"):
    text = _text(value, "")
    if kind == "category" and _badge_color(text, kind) == "slate" and text:
        # User/person-defined Outlook categories receive a deterministic custom
        # color instead of sharing a small palette with operational statuses.
        digest = hashlib.sha1(text.casefold().encode("utf-8")).digest()
        hue = int.from_bytes(digest[:2], "big") % 360
        def hsl_hex(lightness, saturation):
            red, green, blue = colorsys.hls_to_rgb(hue / 360, lightness, saturation)
            return f"#{round(red * 255):02x}{round(green * 255):02x}{round(blue * 255):02x}"
        return hsl_hex(.28, .65), hsl_hex(.92, .75), hsl_hex(.65, .65)
    if kind == "gap":
        match = re.search(r"(\d+)d", text.casefold())
        hours_match = re.search(r"(\d+)h", text.casefold())
        hours = (int(match.group(1)) * 24 if match else 0) + (int(hours_match.group(1)) if hours_match else 0)
        return _BADGE_COLORS["red" if hours >= 48 else "amber" if hours >= 24 else "green"]
    return _BADGE_COLORS[_badge_color(text, kind)]


def _badge(value, kind="status", align="center"):
    text = _text(value, "")
    if not text:
        return "-"
    foreground, background, border = _badge_style(text, kind)
    # Word-based Outlook expands VML text boxes to their fixed shape size and
    # does not align them consistently with surrounding text.  A one-cell
    # presentation table is content-sized, honours cell padding, and remains
    # vertically centred in Classic Outlook.
    outlook_align = ' align="center"' if align == "center" else ""
    outlook_badge = (
        f'<!--[if mso]><table role="presentation"{outlook_align} cellpadding="0" cellspacing="0" border="0" '
        f'style="display:inline-table;border-collapse:separate;mso-table-lspace:0pt;mso-table-rspace:0pt;">'
        f'<tr><td nowrap="nowrap" align="center" valign="middle" bgcolor="{background}" '
        f'style="padding:2px 7px;border:1px solid {border};border-radius:999px;color:{foreground};font-family:Segoe UI,Arial,sans-serif;'
        f'font-size:10px;font-weight:700;line-height:12px;mso-line-height-rule:exactly;">{_esc(text)}</td></tr>'
        f'</table><![endif]-->'
    )
    modern_badge = (
        f'<span style="display:inline-block;padding:2px 6px;border:1px solid {border};'
        f'border-radius:999px;background:{background};color:{foreground};font-weight:700;'
        f'line-height:1.25;white-space:nowrap;">{_esc(text)}</span>'
    )
    return outlook_badge + f'<!--[if !mso]><!-->{modern_badge}<!--<![endif]-->'


def _label_badge(label, value, kind="status", align="center"):
    label_text = _text(label, "")
    value_text = _text(value, "")
    title = html.escape(f"{label_text}: {value_text}", quote=True)
    return f'<span title="{title}"><strong>{_esc(label_text)}:</strong> {_badge(value_text, kind, align)}</span>'


def _badge_pair(left_value, left_kind, right_value, right_kind):
    """Keep two badges on one row in browser and Word-based Outlook."""
    return (
        '<table role="presentation" align="center" cellpadding="0" cellspacing="0" border="0" '
        'style="margin:0 auto;border-collapse:separate;"><tr>'
        f'<td valign="middle" style="padding:0 2px;white-space:nowrap;">{_badge(left_value, left_kind)}</td>'
        f'<td valign="middle" style="padding:0 2px;white-space:nowrap;">{_badge(right_value, right_kind)}</td>'
        '</tr></table>'
    )


def _text(value, default="-"):
    # Numeric zero is a real KPI value, not a missing-value placeholder.
    value = "" if value is None else str(value).strip()
    return default if not value or value.casefold() in {"nan", "none", "nat"} else value


def _failure_percent(value):
    try:
        return float(str(value or 0).strip().rstrip("%"))
    except (TypeError, ValueError):
        return 0.0


def _worker_failure_cap():
    """Use the Admin Alerts worker threshold as the only configured cap."""
    try:
        from notification_controls.alert_runner import load_rules
        return float(load_rules()["worker_failures"]["failed_percent"])
    except Exception:
        return 40.0


def _ready_job_levels():
    """Use the configured critical-alert levels for digest queue emphasis."""
    try:
        from notification_controls.alert_runner import load_rules
        levels = sorted({int(value) for value in load_rules()["ready_jobs"].get("levels", []) if int(value) > 0})
        return levels or [50, 100, 500, 1000]
    except Exception:
        return [50, 100, 500, 1000]


def _severity_badge(value, color):
    """Render a digest badge with an explicitly selected severity."""
    text = _text(value, "")
    if not text:
        return "-"
    foreground, background, border = _BADGE_COLORS[color]
    return (
        f'<span style="display:inline-block;padding:2px 6px;border:1px solid {border};'
        f'border-radius:999px;background:{background};color:{foreground};font-weight:700;'
        f'line-height:1.25;white-space:nowrap;">{_esc(text)}</span>'
    )


def _failure_severity(row):
    """Return severity for meaningful worker/application failure rates."""
    percent = _failure_percent(row.get("failed_pct") or row.get("failed_percent"))
    try:
        total = int(float(row.get("total", 0) or 0))
    except (TypeError, ValueError):
        total = 0
    if percent >= 100:
        return "burgundy"
    if total <= 25:
        return None
    if percent > 40:
        return "burgundy"
    if percent > 30:
        return "red"
    if percent > 20:
        return "orange"
    if percent > 10:
        return "amber"
    return None


def _ready_job_severity(value, levels):
    count = int(value or 0)
    crossed = sum(count >= level for level in levels)
    if crossed >= 4:
        return "burgundy"
    if crossed == 3:
        return "red"
    if crossed == 2:
        return "orange"
    if crossed == 1:
        return "amber"
    return "green"


def _esc(value):
    return html.escape(_text(value))


def _display_name(value):
    """Remove employment-type suffixes from names shown in the report."""
    return re.sub(r"\s*\(consultant\)\s*", " ", _text(value, ""), flags=re.I).strip()


def _truncate(value, limit=70):
    text = _text(value, "")
    if len(text) <= limit:
        return text
    return text[:limit - 1].rstrip() + "…"


def _as_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    normalized = re.sub(r"\s+(?:CEST|CET|IST|UTC|Z)$", "", str(value or "").strip(), flags=re.I)
    parsed = parse_mixed_date(normalized)
    if parsed is None or pd.isna(parsed):
        return None
    return parsed.date()


def _format_ops_datetime(value, default_timezone="CET", target_timezone=None):
    """Render timestamps in the date/time convention used by OPS Platform."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    raw = _text(value, "").strip()
    if not raw:
        return ""
    zone_match = re.search(r"\s+(CEST|CET|IST|UTC|GMT|Z)$", raw, flags=re.I)
    zone = zone_match.group(1).upper() if zone_match else ""
    if zone == "Z":
        zone = "UTC"
    parse_value = re.sub(r"\s+(?:CEST|CET|IST|UTC|GMT|Z)$", "", raw, flags=re.I)
    parsed = parse_mixed_date(parse_value)
    # Collector/database timestamps can include fractional seconds (for
    # example ``2026-12-04 19:26:05.200000``), which the shared mixed-date
    # parser intentionally does not cover.  Keep the OPS display convention
    # for those values instead of leaking the raw storage representation.
    if parsed is None or pd.isna(parsed):
        parsed = pd.to_datetime(parse_value, errors="coerce")
    if parsed is None or pd.isna(parsed):
        return raw
    if target_timezone:
        target_name = str(target_timezone).upper()
        target_zone = IST if target_name == "IST" else ZoneInfo(str(target_timezone))
        source_zones = {
            "UTC": ZoneInfo("UTC"), "GMT": ZoneInfo("UTC"),
            "IST": IST, "CET": BERLIN, "CEST": BERLIN,
        }
        if getattr(parsed, "tzinfo", None) is None and zone in source_zones:
            parsed = parsed.replace(tzinfo=source_zones[zone])
        if getattr(parsed, "tzinfo", None) is not None:
            parsed = parsed.astimezone(target_zone)
        return f"{parsed.strftime('%d-%b-%Y %H:%M')} {target_name}"
    if not zone and getattr(parsed, "tzinfo", None):
        zone = parsed.tzname() or ""
    return f"{parsed.strftime('%d-%b-%Y %H:%M')} {zone or default_timezone}"


def _format_attachment_datetime(value, default_timezone="CET"):
    """Format workbook timestamps using the OPS Platform date convention."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    raw = str(value).strip()
    if not raw:
        return ""
    zone_match = re.search(r"\s+(CEST|CET|IST|UTC|GMT|Z)$", raw, flags=re.I)
    zone = zone_match.group(1).upper() if zone_match else ""
    if zone == "Z":
        zone = "UTC"
    normalized = raw[:zone_match.start()].strip() if zone_match else raw
    parsed = parse_mixed_date(normalized)
    if parsed is None or pd.isna(parsed):
        return raw
    stamp = parsed.to_pydatetime() if hasattr(parsed, "to_pydatetime") else parsed
    # Do not invent midnight/timezone information for source date-only fields.
    if not re.search(r"\d{1,2}:\d{2}", normalized):
        return stamp.strftime("%d-%b-%Y")
    return f"{stamp.strftime('%d-%b-%Y %H:%M:%S')} {zone or default_timezone}"


def _link(label, url):
    if not url:
        return _esc(label)
    return f'<a href="{html.escape(str(url), quote=True)}" style="color:#0672ce;text-decoration:none;font-weight:600;">{_esc(label)}</a>'


_CHANGE_SPECS = {
    "correlated_actions": (("incident",), ("incident_status", "ptc_status", "story_status", "story_environment", "communication_direction", "communication_category")),
    "unlinked_stories": (("Number",), ("Status", "Assigned To")),
    "authoring_app_stats": (("authoring_application", "worker_type"), ("total", "failed", "success", "failed_pct", "failed_percent")),
    "worker_stats": (("name",), ("total", "failed", "success", "failed_pct", "failed_percent")),
    "failed_esi": (("transaction_number", "dcn_number", "part_number"), ("status", "reason", "description")),
    "pending_esi": (("transaction_number", "dcn_number", "part_number"), ("status", "reason", "description")),
}


def _change_key(row, fields):
    values = [_text(row.get(field), "").casefold() for field in fields]
    return "|".join(value for value in values if value)


def _tracked_value(row, field):
    if field == "story_status":
        return _text((row.get("story") or {}).get("Status"), "")
    if field == "story_environment":
        return _story_environment(row.get("story"))
    return _text(row.get(field), "")


def build_digest_change_snapshot(data):
    """Create the small, JSON-safe baseline used by the next digest."""
    records = {}
    for section, (key_fields, tracked_fields) in _CHANGE_SPECS.items():
        section_records = {}
        rows = data.get(section, [])
        if section == "unlinked_stories" and not rows:
            rows = data.get("stories", [])
        for row in rows:
            key = _change_key(row, key_fields)
            if not key:
                continue
            section_records[key] = {field: _tracked_value(row, field) for field in tracked_fields}
        records[section] = section_records
    latest = data.get("onr_latest") or {}
    records["onr_latest"] = {_text(latest.get("file_name"), ""): {
        "last_modified": _text(latest.get("last_modified"), "")
    }} if latest.get("file_name") else {}
    return {"version": 1, "generated_at": str(data.get("generated_at", "")), "records": records}


def apply_digest_changes(data, previous_snapshot):
    """Annotate current rows with changes from the last successfully sent digest."""
    if not previous_snapshot or not previous_snapshot.get("records"):
        data["_digest_change_summary"] = {"new": 0, "changed": 0, "removed": 0, "has_baseline": False}
        return data
    previous = previous_snapshot["records"]
    summary = {"new": 0, "changed": 0, "removed": 0, "has_baseline": True,
               "baseline_at": previous_snapshot.get("generated_at", "")}
    current_snapshot = build_digest_change_snapshot(data)["records"]
    for section, (key_fields, tracked_fields) in _CHANGE_SPECS.items():
        rows = data.get(section, [])
        if section == "unlinked_stories" and not rows:
            rows = data.get("stories", [])
        old_records = previous.get(section, {})
        for row in rows:
            key = _change_key(row, key_fields)
            if not key:
                continue
            old = old_records.get(key)
            if old is None:
                row["_digest_change"] = {"kind": "new", "details": "New inclusion since previous digest"}
                summary["new"] += 1
                continue
            changes = []
            for field in tracked_fields:
                before = _text(old.get(field), "")
                after = _tracked_value(row, field)
                if before != after:
                    label = field.replace("_", " ").title()
                    changes.append(f"{label}: {before or 'blank'} → {after or 'blank'}")
            if changes:
                row["_digest_change"] = {"kind": "changed", "details": "; ".join(changes)}
                summary["changed"] += 1
        summary["removed"] += len(set(old_records) - set(current_snapshot.get(section, {})))
    data["_digest_change_summary"] = summary
    return data


def _change_indicator(row):
    change = row.get("_digest_change") or {}
    if not change:
        return ""
    is_new = change.get("kind") == "new"
    foreground, background, border = _BADGE_COLORS["blue" if is_new else "amber"]
    label = "NEW" if is_new else "CHANGED"
    details = html.escape(_text(change.get("details"), label), quote=True)
    return (
        f'<div style="margin-top:4px;"><img src="cid:digest-change-pointer" width="46" height="25" '
        f'alt="Points to {label.lower()} item" style="display:inline-block;width:46px;height:25px;vertical-align:middle;border:0;">'
        f'<span title="{details}" style="display:inline-block;padding:2px 6px;vertical-align:middle;'
        f'border:1px solid {border};border-radius:9px;background:{background};color:{foreground};'
        f'font-size:8px;font-weight:800;white-space:nowrap;">{label}</span>'
        f'<span style="margin-left:4px;color:#536b80;font-size:8px;">{_esc(change.get("details"))}</span></div>'
    )


def _stale_indicator(details):
    """Render the change pointer for an operationally stale snapshot."""
    foreground, background, border = _BADGE_COLORS["amber"]
    return (
        '<div style="margin-top:4px;"><img src="cid:digest-change-pointer" width="46" height="25" '
        'alt="Points to stale item" style="display:inline-block;width:46px;height:25px;vertical-align:middle;border:0;">'
        f'<span title="{html.escape(str(details), quote=True)}" style="display:inline-block;padding:2px 6px;vertical-align:middle;'
        f'border:1px solid {border};border-radius:9px;background:{background};color:{foreground};'
        'font-size:8px;font-weight:800;white-space:nowrap;">STALE</span>'
        f'<span style="margin-left:4px;color:#536b80;font-size:8px;">{_esc(details)}</span></div>'
    )


def _outlook_search(subject):
    return OUTLOOK_SEARCH_URL.format(quote(f'"{_text(subject, "")}"'))


def _ptc_identity(value):
    match = PTC_RE.search(_text(value, ""))
    return match.group(1) if match else ""


def _ptc_article_ids(value):
    """Extract PTC article IDs from URLs and explicit CS-number references."""
    found = list(_extract_ptc_articles(_text(value, "")))
    found.extend(re.findall(r"\bCS\d{5,}\b", _text(value, ""), re.IGNORECASE))
    return list(dict.fromkeys(article.upper() for article in found))


def _ptc_evidence_rows():
    """Return normalized PTC rows used for parent/subcase and article tracing."""
    try:
        frame = pd.read_csv(PTC_CSV_PATH, dtype=str, encoding="utf-8-sig", low_memory=False).fillna("")
    except Exception:
        return {}
    frame.columns = frame.columns.astype(str).str.strip().str.lower()
    return {
        number: row for row in frame.to_dict(orient="records")
        if (number := _ptc_identity(row.get("case number")))
    }


def _subject_matches_description(subject, description):
    """Match a reply subject to an incident title even when no INC ID is present."""
    clean_subject = _THREAD_PREFIX_RE.sub("", _text(subject, "").strip())

    def tokens(value):
        return {
            token for token in re.findall(r"[a-z0-9]+", _text(value, "").casefold())
            if len(token) > 1 and token not in _SUBJECT_STOP_WORDS
        }

    subject_tokens = tokens(clean_subject)
    description_tokens = tokens(description)
    if not subject_tokens or not description_tokens:
        return False
    overlap = subject_tokens & description_tokens
    similarity = len(overlap) / len(subject_tokens | description_tokens)
    return len(overlap) >= 3 and similarity >= 0.5


def _age_days(value, today):
    parsed = _as_date(value)
    return max(0, (today - parsed).days) if parsed else None


def _latest_by_timestamp(rows, field):
    if not rows:
        return []
    stamped = [(parse_mixed_date(r.get(field)), r) for r in rows]
    valid = [(stamp, row) for stamp, row in stamped if stamp is not None and not pd.isna(stamp)]
    if not valid:
        return list(rows)
    latest = max(stamp for stamp, _ in valid)
    return [row for stamp, row in valid if stamp == latest]


def _raw_incident_details():
    """Read fields intentionally omitted by the standard normalized loader."""
    path = Path(SNOW_EXCEL_PATH)
    if not path.exists():
        return {}
    try:
        frame = pd.read_excel(path, engine="openpyxl").fillna("")
    except Exception:
        return {}
    frame.columns = [str(column).strip().casefold() for column in frame.columns]
    result = {}
    for row in frame.to_dict(orient="records"):
        number = _text(row.get("number"), "")
        if not number:
            continue
        result[number.upper()] = {
            "on_hold_reason": _text(row.get("on hold reason"), ""),
            "vendor_ticket": _text(row.get("vendor ticket"), ""),
            "work_notes": _text(row.get("work notes"), ""),
            "resolution_notes": _text(row.get("resolution notes"), ""),
            "comments": _text(row.get("additional comments"), ""),
        }
    return result


def _incident_reference_index(incidents, raw_incidents):
    """Build forward and reverse SNOW reference links using Search's parsers."""
    index = {}
    for incident in incidents:
        number = _text(incident.get("Number"), "").upper()
        if not number:
            continue
        detail = raw_incidents.get(number, {})
        combined = "\n".join(
            _text(detail.get(field), "")
            for field in ("work_notes", "comments", "resolution_notes")
        )
        story_ids = {
            value.split("|", 1)[0].strip()
            for value in _extract_azure_vpa(combined)
            if value.split("|", 1)[0].strip()
        }
        vendor = _text(detail.get("vendor_ticket") or incident.get("Vendor Ticket"), "")
        index[number] = {
            "azure_user_stories": story_ids,
            "azure_bugs": set(_extract_azure_bugs(_text(detail.get("resolution_notes"), ""))),
            "ptc_articles": set(_ptc_article_ids(combined)),
            # The dedicated field remains authoritative, but agents also put
            # explicit references such as "PTC Case 15871433" in work notes.
            # Do not run the broad eight-digit parser over all note text: part
            # numbers such as 54730615 would otherwise become false PTC cases.
            "ptc_cases": (
                set(PTC_RE.findall(vendor))
                | set(PTC_CASE_MENTION_RE.findall(combined))
            ),
            "jira_keys": {value.upper() for value in JIRA_RE.findall(combined)},
        }
    return index


def _associate_stories_with_incidents(stories, incidents, raw_incidents):
    """Tag each story by walking backward from Search-extracted SNOW links."""
    return _associate_azure_with_incidents(
        stories, incidents, raw_incidents, "azure_user_stories"
    )


def _associate_azure_with_incidents(rows, incidents, raw_incidents, reference_key):
    """Add reverse incident links/statuses to Azure bugs or user stories."""
    references = _incident_reference_index(incidents, raw_incidents)
    incident_by_number = {
        _text(row.get("Number"), "").upper(): row for row in incidents
    }
    for row in rows:
        record_number = _text(row.get("Number"), "")
        associations = []
        if record_number:
            for incident_number, linked in references.items():
                if record_number not in linked.get(reference_key, set()):
                    continue
                incident = incident_by_number.get(incident_number, {})
                associations.append({
                    "number": incident_number,
                    "status": _text(incident.get("Status"), "-"),
                })
        row["associated_incidents"] = associations
    return references


def _associate_ptc_with_incidents(rows, incidents, raw_incidents):
    """Add reverse incident links/statuses to the complete active PTC case list."""
    references = _incident_reference_index(incidents, raw_incidents)
    incident_by_number = {_text(row.get("Number"), "").upper(): row for row in incidents}
    for row in rows:
        case_number = _ptc_identity(row.get("Number"))
        row["associated_incidents"] = [
            {
                "number": incident_number,
                "status": _text(incident_by_number.get(incident_number, {}).get("Status"), "-"),
            }
            for incident_number, linked in references.items()
            if case_number and case_number in linked.get("ptc_cases", set())
        ]
    return references


def get_tracker_linked_records(source, record_number):
    """Return bidirectional Incident Register links for one tracker record."""
    source = _text(source, "").upper()
    record_number = _text(record_number, "").strip()
    support_context = source == "SUPPORT"
    if support_context:
        source = (
            "SNOW" if record_number.upper().startswith("INC") else
            "PTC" if record_number.upper().startswith("C") else
            "AZURE_SUPPORT"
        )
    if source == "SNOW":
        record_number = record_number.upper()
    elif source == "PTC":
        record_number = _ptc_identity(record_number)

    raw_incidents = _raw_incident_details()
    incident_rows = [
        {"Number": number, "Vendor Ticket": detail.get("vendor_ticket", "")}
        for number, detail in raw_incidents.items()
    ]
    reference_index = _incident_reference_index(incident_rows, raw_incidents)
    ptc_evidence = _ptc_evidence_rows() if source == "PTC" else {}
    ptc_search_numbers = {record_number} if source == "PTC" and record_number else set()
    pending_ptc = list(ptc_search_numbers)
    while pending_ptc:
        current = pending_ptc.pop()
        evidence = ptc_evidence.get(current, {})
        related = set(PTC_RE.findall(" ".join((
            _text(evidence.get("subject"), ""),
            _text(evidence.get("resolution"), ""),
        ))))
        related.discard(current)
        for number in related - ptc_search_numbers:
            ptc_search_numbers.add(number)
            pending_ptc.append(number)

    def matches(linked):
        if source == "SNOW":
            return False
        if source == "PTC":
            return bool(ptc_search_numbers & linked.get("ptc_cases", set()))
        if source == "AZURE":
            return record_number in linked.get("azure_bugs", set())
        if source == "AOM":
            return record_number in linked.get("azure_user_stories", set())
        if source == "JIRA":
            return record_number.upper() in linked.get("jira_keys", set())
        if source == "AZURE_SUPPORT":
            return (
                record_number in linked.get("azure_bugs", set())
                or record_number in linked.get("azure_user_stories", set())
            )
        return False

    if source == "SNOW":
        related_incidents = [record_number] if record_number in reference_index else []
    else:
        related_incidents = [number for number, linked in reference_index.items() if matches(linked)]
    ptc_numbers, bug_numbers, story_numbers, article_numbers, jira_keys = set(), set(), set(), set(), set()
    if not related_incidents:
        if support_context and source == "PTC" and record_number:
            # A support thread may reference a standalone PTC case with no INC.
            # Still load that case so the email preview can show its authoritative
            # description, owner, and status instead of repeating the mail subject.
            ptc_numbers.add(record_number)
        else:
            return []

    story_environments = {}
    story_context = {}
    for incident_number in related_incidents:
        references = reference_index.get(incident_number, {})
        ptc_numbers.update(references.get("ptc_cases", set()))
        bug_numbers.update(references.get("azure_bugs", set()))
        story_numbers.update(references.get("azure_user_stories", set()))
        article_numbers.update(references.get("ptc_articles", set()))
        jira_keys.update(references.get("jira_keys", set()))
        detail = raw_incidents.get(incident_number, {})
        combined_notes = "\n".join(
            _text(detail.get(field), "")
            for field in ("work_notes", "comments", "resolution_notes")
        )
        for story_number in references.get("azure_user_stories", set()):
            positions = [match.start() for match in re.finditer(re.escape(story_number), combined_notes)]
            story_context[story_number] = " ".join(
                combined_notes[max(0, position - 240):position + 520]
                for position in positions
            )
        story_environments.update({
            value.split("|", 1)[0].strip(): value.split("|", 1)[1].strip()
            for value in _extract_azure_vpa(combined_notes)
            if "|" in value and value.split("|", 1)[0].strip()
        })
    if source == "PTC":
        ptc_numbers.update(ptc_search_numbers)

    if source == "PTC" and not support_context:
        ptc_numbers.discard(record_number)
    elif source == "AZURE" and not support_context:
        bug_numbers.discard(record_number)
    elif source == "AOM" and not support_context:
        story_numbers.discard(record_number)
    elif source == "JIRA" and not support_context:
        jira_keys.discard(record_number.upper())

    try:
        incidents = load_incident_tracker() if source != "SNOW" or support_context else []
    except Exception:
        incidents = []
    incidents_by_number = {
        _text(row.get("Number"), "").upper(): row for row in incidents
    }
    try:
        ptc_rows = (load_all_ptc_case_statuses() or load_ptc_tracker()) if ptc_numbers else []
    except Exception:
        ptc_rows = []
    ptc_by_number = {
        _ptc_identity(row.get("Number")): row for row in ptc_rows
        if _ptc_identity(row.get("Number"))
    }
    if ptc_numbers:
        evidence_rows = ptc_evidence or _ptc_evidence_rows()
        for number in ptc_numbers:
            row = evidence_rows.get(number, {})
            if not row:
                continue
            ptc_by_number[number] = {
                **ptc_by_number.get(number, {}),
                "Assigned To": _text(row.get("case assignee"), ""),
                "Description": _text(row.get("subject"), ""),
                "Resolution": _text(row.get("resolution"), ""),
            }
            article_numbers.update(_ptc_article_ids(" ".join((
                _text(row.get("subject"), ""), _text(row.get("resolution"), "")
            ))))
    jira_lookup_keys = set(jira_keys)
    if source == "JIRA" and record_number:
        jira_lookup_keys.add(record_number.upper())
    jira_by_key = _jira_archive_rows() if jira_lookup_keys else {}
    source_jira_row = jira_by_key.get(record_number.upper(), {}) if source == "JIRA" else {}
    source_archive_id = _text(source_jira_row.get("ID"), "")

    try:
        if bug_numbers or source_archive_id:
            bug_frame = pd.read_csv(AZURE_CSV_PATH, dtype=str).fillna("")
            bug_rows = bug_frame.to_dict(orient="records")
        else:
            bug_rows = []
    except Exception:
        bug_rows = load_azure_tracker() if bug_numbers or source_archive_id else []
    bugs_by_number = {_text(row.get("Number"), ""): row for row in bug_rows}
    if bug_rows and "ID" in bug_rows[0]:
        bugs_by_number = {_text(row.get("ID"), ""): row for row in bug_rows}
    try:
        if story_numbers:
            story_frame = pd.read_csv(PROJECT_ROOT / "data" / "AOM_user_stories.csv", dtype=str).fillna("")
            story_rows = story_frame.to_dict(orient="records")
        else:
            story_rows = []
    except Exception:
        story_rows = load_user_stories_tracker() if story_numbers else []
    stories_by_number = {
        _text(row.get("Number") or row.get("ID"), ""): row for row in story_rows
    }
    # PTC articles can be documented on the linked Azure work item instead of
    # in the incident itself.  Inherit those references for the cross-link
    # preview, including an archived Azure item backing a legacy JIRA record.
    azure_reference_rows = [
        row for number, row in bugs_by_number.items()
        if number in bug_numbers or (source_archive_id and number == source_archive_id)
    ]
    if source_jira_row:
        azure_reference_rows.append(source_jira_row)
    for row in azure_reference_rows:
        article_numbers.update(_ptc_article_ids(" ".join(
            _text(value, "") for value in row.values()
        )))

    linked = []
    if source != "SNOW" or support_context:
        for number in sorted(related_incidents):
            row = incidents_by_number.get(number, {})
            linked.append({
                "type": "SNOW incident", "number": number, "environment": "",
                "status": _text(row.get("Status"), "Not available"),
                "owner": _display_name(row.get("Assigned To") or row.get("Owner")),
                "subject": _text(row.get("Description") or row.get("Short Description"), ""),
                "url": SNOW_INCIDENT_URL.format(value=number),
            })
    for number in sorted(ptc_numbers):
        row = ptc_by_number.get(number, {})
        linked.append({
            "type": "PTC case", "number": f"C{number}", "environment": "",
            "status": _text(row.get("Status") or row.get("State"), "Not available"),
            "owner": _display_name(row.get("Assigned To") or row.get("Case Assignee") or row.get("Owner")),
            "subject": _text(row.get("Description") or row.get("Subject"), ""),
            "url": PTC_CASE_URL.format(value=number),
        })
    for number in sorted(bug_numbers, key=lambda value: int(value)):
        row = bugs_by_number.get(number, {})
        linked.append({
            "type": "Azure bug", "number": number, "environment": "",
            "status": _text(row.get("Status") or row.get("State"), "Not available"),
            "owner": _display_name(row.get("Assigned To") or row.get("Owner")),
            "subject": _text(row.get("Description") or row.get("Title"), ""),
            "url": AZURE_BUG_URL.format(value=number),
        })
    for number in sorted(story_numbers, key=lambda value: int(value)):
        row = stories_by_number.get(number, {})
        status = _text(row.get("Status") or row.get("State"), "")
        if not status:
            context = story_context.get(number, "").casefold()
            status = "Approved" if re.search(r"(?:approval\s*(?:has been|was)?\s*received|has been approved|approved)", context) else "Referenced"
        linked.append({
            "type": "Azure user story", "number": number,
            "environment": _linked_story_environment(row, story_environments.get(number)),
            "status": status,
            "owner": _display_name(row.get("Assigned To") or row.get("Owner")),
            "subject": _text(row.get("Description") or row.get("Title"), ""),
            "url": AZURE_VPA_URL.format(value=number),
        })
    for article in sorted(article_numbers):
        linked.append({
            "type": "PTC article", "number": article, "environment": "",
            "status": "Reference", "owner": "",
            "subject": "PTC support article",
            "url": f"https://www.ptc.com/en/support/article/{article}",
        })
    for key in sorted(jira_keys):
        row = jira_by_key.get(key, {})
        archive_id = _text(row.get("ID"), "")
        linked.append({
            "type": "JIRA", "number": key, "environment": "",
            "status": _text(row.get("State"), "Archived"),
            "owner": _display_name(row.get("Assigned To")),
            "subject": _text(row.get("Title"), "Legacy JIRA record"),
            "url": JIRA_ARCHIVE_URL.format(value=archive_id) if archive_id else "",
        })
    return linked


def get_incident_linked_records(incident_number):
    """Backward-compatible Incident Register preview helper."""
    return get_tracker_linked_records("SNOW", incident_number)


def get_support_communication_history(record_numbers):
    """Return the CC support-mail conversation for tracker references."""
    if isinstance(record_numbers, str):
        record_numbers = [record_numbers]
    references = {
        _text(record_number, "").casefold()
        for record_number in (record_numbers or [])
        if _text(record_number, "")
    }
    if not references:
        return []

    def subject_has_reference(subject):
        for reference in references:
            if reference.isdigit():
                if re.search(rf"(?<!\d)C?{re.escape(reference)}(?!\d)", subject, re.IGNORECASE):
                    return True
            elif re.search(rf"(?<![A-Z0-9]){re.escape(reference)}(?![A-Z0-9])", subject, re.IGNORECASE):
                return True
        return False
    matches = []
    seen = set()
    for row in load_support_mails(limit=0):
        subject = _text(row.get("Subject") or row.get("subject"), "")
        if not subject_has_reference(subject):
            continue
        identity = _text(row.get("entry_id"), "") or (
            subject.casefold(), _text(row.get("Date Received") or row.get("date_received"), "")
        )
        if identity in seen:
            continue
        seen.add(identity)
        sender = _text(row.get("Name") or row.get("name"), "Unknown")
        sender_email = _text(row.get("email"), "")
        l2_name = any(token in sender.casefold() for token in (
            "pradnya", "surendra", "keshava", "ramesh",
        ))
        sent = (
            sender.casefold().startswith("support vce.windchill.2nd")
            or sender_email.casefold() == "support.vce.windchill.2nd@volvo.com"
            or l2_name
        )
        received = _text(row.get("Date Received") or row.get("date_received"), "")
        category = _text(row.get("Categories") or row.get("category"), "")
        communication_state = (
            "sent" if sent
            else "received-action" if "action required" in category.casefold()
            else "received-information" if "information" in category.casefold()
            else "received-action"
        )
        matches.append({
            "timestamp": received,
            "author": sender,
            "subject": subject,
            "category": category,
            "direction": "Sent" if sent else "Received",
            "communication_state": communication_state,
            "action_required": communication_state == "received-action",
        })
    matches.sort(
        key=lambda row: parse_mixed_date(row.get("timestamp")) or pd.Timestamp.min,
        reverse=True,
    )
    for row in matches:
        parsed = parse_mixed_date(row.get("timestamp"))
        if parsed is not None and not pd.isna(parsed):
            row["timestamp"] = parsed.strftime("%d-%b-%Y %H:%M")
    return matches


def _categorize_incident(row, detail, today):
    reason = _text(detail.get("on_hold_reason"), "")
    vendor_ticket = _text(detail.get("vendor_ticket") or row.get("Vendor Ticket"), "")
    normalized_reason = reason.casefold()
    age = _age_days(row.get("Created Date"), today)
    # The explicit SNOW hold reason is authoritative. A resolved PTC case can
    # remain linked while the incident is correctly waiting for caller
    # acceptance, so ticket presence must never override Awaiting Caller.
    if any(word in normalized_reason for word in CALLER_WORDS):
        bucket = "Awaiting Caller"
        action = "Need action - follow up with caller"
    elif any(word in normalized_reason for word in VENDOR_WORDS):
        bucket = "Awaiting Vendor"
        action = "Send vendor reminder" if age is not None and age > 2 else "Monitor vendor response"
    else:
        bucket = "On Hold - Other"
        action = "Review hold reason and assign next action"
    return bucket, action, vendor_ticket, age


def _support_rows(rows, target_day):
    selected = []
    seen = set()
    for row in rows:
        categories = _text(row.get("Categories") or row.get("category"), "").casefold()
        received = row.get("Date Received") or row.get("date_received")
        if "action required" not in categories or _as_date(received) != target_day:
            continue
        subject = _text(row.get("Subject") or row.get("subject"), "")
        identity = (subject.casefold(), _as_date(received))
        if identity in seen:
            continue
        seen.add(identity)
        selected.append({
            "received": received,
            "from": row.get("Name") or row.get("name"),
            "subject": subject,
            "category": row.get("Categories") or row.get("category"),
            "url": _outlook_search(subject),
        })
    return selected


def _weekly_ptc_support_rows(rows, today):
    """Return only genuinely unclassified PTC chains received this week."""
    week_start = today - timedelta(days=today.weekday())
    selected, seen = [], set()
    for row in rows:
        received = row.get("Date Received") or row.get("date_received")
        received_day = _as_date(received)
        subject = _text(row.get("Subject") or row.get("subject"), "")
        category = _text(row.get("Categories") or row.get("category"), "")
        classified = any(token in category.casefold() for token in (
            "action required", "awaiting", "waiting", "l1", "l3", "aom",
            "completed", "ptc meeting", "information",
        ))
        if not (received_day and week_start <= received_day <= today and not classified and PTC_RE.search(subject)):
            continue
        identity = subject.casefold()
        if identity in seen:
            continue
        seen.add(identity)
        selected.append({
            "received": received, "from": row.get("Name") or row.get("name"),
            "subject": subject, "category": category, "url": _outlook_search(subject),
        })
    return selected


def _story_action(status):
    normalized = _text(status, "").casefold()
    if normalized == "approved":
        return "Follow up with AOM"
    if normalized == "verification":
        return "Action required by L2"
    if normalized == "active":
        return "AOM is working on it"
    return "Review story status"


def _story_environment(story):
    description = _text((story or {}).get("Description"), "")
    # The story title/description is authoritative when it explicitly names
    # DEVB; older tracker rows sometimes retain the broader DEV value.
    if re.search(r"\bDEVB\b", description, flags=re.I):
        return "DEVB"
    explicit = _text((story or {}).get("Environment"), "")
    if explicit:
        environment = explicit.upper()
        return "DEVA" if environment == "DEV" else environment
    match = re.search(r"\b(PROD|TEST|DEV|QA|UAT)\b", description, flags=re.I)
    if not match:
        return "Not specified"
    environment = match.group(1).upper()
    return "DEVA" if environment == "DEV" else environment


def _linked_story_environment(story, contextual=""):
    detected = _story_environment(story)
    # DEVB is a distinct environment and an explicit mention in the story
    # must not be reduced to DEV by context inferred from related records.
    if detected == "DEVB":
        return detected
    environment = _text(contextual, "") or detected
    return "DEVA" if environment.upper() == "DEV" else environment


def _action_badge(value):
    text = _text(value, "Review and assign")
    normalized = text.casefold()
    if "reply required" in normalized:
        icon, color = "&#9993;", "pink"
    elif "action required" in normalized:
        icon, color = "!", "red"
    elif "caller" in normalized:
        icon, color = "&#9742;", "blue"
    elif "ptc" in normalized or "vendor" in normalized:
        icon, color = "&#8594;", "purple"
    elif "aom" in normalized:
        icon, color = "&#8594;", "teal"
    elif "l3" in normalized:
        icon, color = "&#8594;", "indigo"
    elif "working" in normalized or "monitor" in normalized:
        icon, color = "&#9679;", "green"
    else:
        icon, color = "&#9670;", "orange"
    foreground, background, border = _BADGE_COLORS[color]
    # Incoming PTC messages retain their reply-required classification so the
    # envelope icon/color still communicate it, but the Required Action column
    # should show only the concrete action.
    display_text = re.sub(r"^reply required\s*-\s*", "", text, flags=re.I)
    label = f"{icon} {_esc(display_text)}"
    outlook_badge = (
        f'<!--[if mso]><table role="presentation" align="center" cellpadding="0" cellspacing="0" border="0" '
        f'style="display:inline-table;border-collapse:separate;mso-table-lspace:0pt;mso-table-rspace:0pt;">'
        f'<tr><td align="center" valign="middle" bgcolor="{background}" '
        f'style="padding:3px 8px;border:1px solid {border};border-radius:999px;color:{foreground};font-family:Segoe UI,Arial,sans-serif;'
        f'font-size:10px;font-weight:800;line-height:13px;mso-line-height-rule:exactly;">{label}</td></tr>'
        f'</table><![endif]-->'
    )
    modern_badge = (
        f'<span style="display:inline-block;padding:4px 7px;border:1px solid {border};border-radius:999px;'
        f'background:{background};color:{foreground};font-weight:800;line-height:1.25;">'
        f'<span style="margin-right:4px;">{icon}</span>{_esc(display_text)}</span>'
    )
    return outlook_badge + f'<!--[if !mso]><!-->{modern_badge}<!--<![endif]-->'


def _communication_action(category, incident=None, story=None):
    normalized = _text(category, "").casefold()
    if "caller" in normalized or "customer" in normalized or "user" in normalized:
        return "Follow up with caller"
    if "aom" in normalized:
        return "Follow up with AOM"
    if "ptc" in normalized or "vendor" in normalized:
        return "Follow up with PTC"
    if "l3" in normalized:
        return "Follow up with L3"
    if "action required" in normalized:
        return "Action required by L2"
    if story:
        return _story_action(story.get("Status"))
    reason = _text((incident or {}).get("on_hold_reason"), "").casefold()
    if any(word in reason for word in CALLER_WORDS):
        return "Follow up with caller"
    if any(word in reason for word in VENDOR_WORDS):
        return "Follow up with PTC"
    return "Review and assign"


def _thread_action(subject, category, incident=None, story=None):
    """Resolve ownership using the thread identifier and Outlook category."""
    subject_text = _text(subject, "")
    category_text = _text(category, "")
    # An INC subject is a tracked request thread. Its category is the
    # authoritative indication of whether AOM or L3 currently owes action.
    if re.search(r"\bINC\d{6,}\b", subject_text, flags=re.I):
        normalized = category_text.casefold()
        if "aom" in normalized:
            return "Follow up with AOM"
        if "l3" in normalized:
            return "Follow up with L3"
    return _communication_action(category_text, incident, story)


def _response_action(subject, category, sender, is_sent, latest_reply_approved=False, incident=None, story=None):
    """Make a received approval or GLB AOM response actionable for L2."""
    subject_text = _text(subject, "")
    category_text = _text(category, "")
    sender_text = _text(sender, "")
    if not is_sent:
        approval_text = f"{subject_text} {category_text}".casefold()
        approval_signal = str(latest_reply_approved).strip().casefold() in {"1", "true", "yes", "y"}
        normalized_sender = re.sub(r"[^a-z0-9]+", " ", sender_text.casefold()).strip()
        is_aom_response = "glb aom vce plm wc" in normalized_sender
        if approval_signal or "approved" in approval_text or is_aom_response:
            return "Action required by L2"
    return _thread_action(subject_text, category_text, incident, story)


def _correlate_incident_communications(incidents, raw_incidents, stories, support, today, ptc_cases=None):
    """Join tracker records using exact IDs already shared by the search data."""
    correlated = []
    ptc_by_number = {
        _ptc_identity(case.get("Number")): case for case in (ptc_cases or [])
        if _ptc_identity(case.get("Number"))
    }
    for incident in incidents:
        number = _text(incident.get("Number"), "").upper()
        detail = raw_incidents.get(number, {})
        vendor = _text(detail.get("vendor_ticket") or incident.get("Vendor Ticket"), "")
        note_story_ids = {
            value.split("|", 1)[0].strip()
            for value in _extract_azure_vpa("\n".join((
                _text(detail.get("work_notes"), ""),
                _text(detail.get("comments"), ""),
            )))
            if value.split("|", 1)[0].strip()
        }
        vendor_case_numbers = list(dict.fromkeys(PTC_RE.findall(vendor)))
        ptc_case_details = [
            {"number": case_number, "status": _text(ptc_by_number.get(case_number, {}).get("Status"), "")}
            for case_number in vendor_case_numbers
        ]
        incident_blob = " ".join(_text(value, "") for value in (
            number, vendor, incident.get("Description"), detail.get("work_notes"),
            detail.get("resolution_notes"), detail.get("comments")
        )).casefold()
        linked_story = next((story for story in stories if (
            (_text(story.get("Number"), "") in note_story_ids)
            or (_text(story.get("Number"), "") and _text(story.get("Number"), "").casefold() in incident_blob)
            or number.casefold() in _text(story.get("Description"), "").casefold()
            or (vendor and vendor.casefold() in _text(story.get("Description"), "").casefold())
            or _subject_matches_description(story.get("Description"), incident.get("Description"))
            or _subject_matches_description(story.get("Description"), detail.get("work_notes"))
            or _subject_matches_description(story.get("Description"), detail.get("resolution_notes"))
        )), None)
        if linked_story is None and note_story_ids:
            story_number = sorted(note_story_ids, key=lambda value: int(value))[0]
            linked_story = {
                "Number": story_number,
                "Description": "Referenced in ServiceNow work notes or additional comments",
                "Environment": "Not specified",
                "Status": "Referenced",
            }
        story_number = _text((linked_story or {}).get("Number"), "")
        references = [value.casefold() for value in (number, vendor, story_number) if value]
        matching_mail = []
        for mail in support:
            subject = _text(mail.get("Subject") or mail.get("subject"), "")
            if (any(reference in subject.casefold() for reference in references)
                    or _subject_matches_description(subject, incident.get("Description"))):
                matching_mail.append(mail)
        matching_mail.sort(
            key=lambda mail: parse_mixed_date(mail.get("Date Received") or mail.get("date_received")) or pd.Timestamp.min,
            reverse=True,
        )
        latest = matching_mail[0] if matching_mail else {}
        received = latest.get("Date Received") or latest.get("date_received")
        sender = _text(latest.get("Name") or latest.get("name"), "")
        sender_email = _text(latest.get("email"), "")
        is_sent = (
            sender.casefold().startswith("support vce.windchill.2nd")
            or sender_email.casefold() == "support.vce.windchill.2nd@volvo.com"
        )
        category = latest.get("Categories") or latest.get("category")
        latest_subject = _text(latest.get("Subject") or latest.get("subject"), "")
        action = _response_action(
            latest_subject, category, sender, is_sent, latest.get("latest_reply_approved"),
            {**incident, **detail}, linked_story
        )
        ptc_status = "; ".join(
            f"{case['number']}: {case['status']}" for case in ptc_case_details if case["status"]
        )
        if not latest and any(
            case["status"].casefold() in {"approved", "information received"}
            for case in ptc_case_details
        ):
            action = "Action required by L2"
        is_ptc_thread = bool(PTC_RE.search(latest_subject))
        if latest and not is_sent and sender and is_ptc_thread:
            action = f"Reply required - {action}"
        correlated.append({
            "incident": number,
            "incident_status": incident.get("Status"),
            "description": incident.get("Description"),
            "vendor_ticket": vendor,
            "ptc_status": ptc_status,
            "ptc_cases": ptc_case_details,
            "story": linked_story,
            "last_subject": latest.get("Subject") or latest.get("subject"),
            "last_sender": sender,
            "communication_direction": "Sent" if latest and is_sent else ("Received" if latest else ""),
            "communication_category": category,
            "latest_reply_approved": latest.get("latest_reply_approved"),
            "last_received": received,
            "communication_age": _age_days(received, today),
            "matched_subjects": [
                _text(mail.get("Subject") or mail.get("subject"), "").casefold()
                for mail in matching_mail
            ],
            "action": action,
        })
    return correlated


def _ops_failures(rows, start_day, end_day):
    result = []
    for row in rows:
        parsed = parse_failure_time(row.get("Failure Time", ""))
        if (parsed and start_day <= parsed.date() <= end_day
                and _text(row.get("Environment"), "").upper() == "PROD"):
            result.append(dict(row, _source="OPS", _parsed=parsed))
    return result


def _esi_window_rows(rows, start_day, end_day):
    """Select the reporting window and remove repeated history snapshots."""
    selected = []
    seen = set()
    for row in rows:
        if _as_date(row.get("start_date")) not in {start_day, end_day}:
            continue
        identity = tuple(_text(row.get(key), "").casefold() for key in (
            "transaction_number", "dcn_number", "part_number", "start_date", "distribution_target"
        ))
        if identity in seen:
            continue
        seen.add(identity)
        selected.append(row)
    return selected


def _wm_failures(rows, start_day, end_day):
    result = []
    for row in rows:
        raw_time = _text(row.get("time") or row.get("collected_at"), "")
        # WM history uses display timestamps such as ``18-Nov-2026 18:45 CET``.
        # The shared parser expects the timezone label to be removed first.
        normalized_time = re.sub(
            r"\s+(?:CEST|CET|IST|UTC|GMT|Z)$", "", raw_time, flags=re.I
        )
        parsed = parse_mixed_date(normalized_time)
        environment = _text(row.get("environment") or row.get("Environment") or "PROD", "PROD").upper()
        if (parsed is not None and not pd.isna(parsed)
                and start_day <= parsed.date() <= end_day and environment == "PROD"):
            result.append(dict(row, _source="WM", _parsed=parsed.to_pydatetime()))
    return result


def _week_window(today):
    """Tuesday-Friday: current week; Monday: previous complete week."""
    current_monday = today - timedelta(days=today.weekday())
    if today.weekday() == 0:
        return current_monday - timedelta(days=7), current_monday - timedelta(days=1)
    return current_monday, today


def _duration_days_hours(hours):
    total = max(0, int(round(float(hours or 0))))
    days, remaining = divmod(total, 24)
    if days:
        return f"{days}d {remaining}h"
    return f"{remaining}h"


def _hours_since(value, now):
    raw = _text(value, "")
    if not raw:
        return None
    zones = {"CEST": 2, "CET": 1, "IST": 5.5, "UTC": 0, "Z": 0}
    match = re.search(r"\s+(CEST|CET|IST|UTC|Z)$", raw, re.I)
    offset = zones.get(match.group(1).upper(), 0) if match else 0
    normalized = raw[:match.start()].strip() if match else raw
    try:
        stamp = datetime.fromisoformat(normalized.replace("Z", "+00:00"))
    except ValueError:
        parsed = parse_mixed_date(normalized)
        if parsed is None or pd.isna(parsed):
            return None
        stamp = parsed.to_pydatetime()
    if stamp.tzinfo is None:
        from datetime import timezone
        stamp = stamp.replace(tzinfo=timezone(timedelta(hours=offset)))
    return weekday_hours_between(stamp, now)


def _onr_gaps(rows, today):
    stamps = []
    for row in rows:
        parsed = parse_mixed_date(re.sub(r"\s+(?:CEST|CET|IST|UTC|Z)$", "", _text(row.get("last_modified"), ""), flags=re.I))
        if parsed is not None and not pd.isna(parsed):
            stamps.append((parsed.to_pydatetime(), row))
    stamps.sort(key=lambda item: item[0], reverse=True)
    window_start, window_end = _week_window(today)
    gaps = []
    for (newer, newer_row), (older, older_row) in zip(stamps, stamps[1:]):
        hours = weekday_hours_between(older, newer)
        if hours > 24 and window_start <= newer.date() <= window_end:
            gaps.append({
                "from": older,
                "to": newer,
                "hours": round(hours, 1),
                "previous_file": older_row.get("file_name"),
                "next_file": newer_row.get("file_name"),
            })
        if len(gaps) >= 10:
            break
    return gaps


def _recent_onr_updates(rows, limit=3):
    """Return the latest cache updates with working hours since the prior update."""
    parsed_rows = []
    for row in rows or []:
        raw = re.sub(
            r"\s+(?:CEST|CET|IST|UTC|GMT|Z)$", "",
            _text(row.get("last_modified"), ""), flags=re.I,
        )
        parsed = parse_mixed_date(raw)
        if parsed is not None and not pd.isna(parsed):
            parsed_rows.append((parsed.to_pydatetime(), row))
    parsed_rows.sort(key=lambda item: item[0], reverse=True)
    recent = []
    for index, (stamp, row) in enumerate(parsed_rows[:limit]):
        previous = parsed_rows[index + 1][0] if index + 1 < len(parsed_rows) else None
        recent.append({
            **row,
            "hours_since_previous_update": (
                round(weekday_hours_between(previous, stamp), 1)
                if previous is not None else ""
            ),
        })
    return recent


def collect_digest_data(period="morning", now=None):
    now = now or datetime.now(IST)
    if now.tzinfo is None:
        now = now.replace(tzinfo=IST)
    today_ist = now.astimezone(IST).date()
    today_berlin = now.astimezone(BERLIN).date()
    yesterday_berlin = today_berlin - timedelta(days=1)
    action_day = yesterday_berlin if period == "morning" else today_berlin

    support = load_support_mails(limit=0)
    incidents = load_incident_tracker()
    raw_incidents = _raw_incident_details()
    active_incidents = []
    incident_groups = {"Awaiting Caller": [], "Awaiting Vendor": [], "On Hold - Other": []}
    for row in incidents:
        if _text(row.get("Status"), "").casefold() in RESOLVED_STATES:
            continue
        number = _text(row.get("Number"), "").upper()
        detail = raw_incidents.get(number, {})
        enriched = {**row, **detail}
        active_incidents.append(enriched)
        if "on hold" not in _text(row.get("Status"), "").casefold():
            continue
        bucket, action, vendor_ticket, age = _categorize_incident(row, detail, today_ist)
        incident_groups[bucket].append({
            **row,
            **detail,
            "action": action,
            "vendor_ticket": vendor_ticket,
            "age_days": age,
        })

    stories = [
        row for row in load_user_stories_tracker()
        if _text(row.get("Status"), "").casefold() in ACTIVE_STORY_STATES
    ]
    try:
        active_ptc_cases = [
            row for row in load_ptc_tracker()
            if _text(row.get("Status"), "").casefold() not in RESOLVED_STATES
        ]
        ptc_case_statuses = load_all_ptc_case_statuses() or active_ptc_cases
    except Exception:
        active_ptc_cases, ptc_case_statuses = [], []
    try:
        azure_bugs = [
            row for row in load_azure_tracker()
            if _text(row.get("Status") or row.get("State"), "").casefold() not in RESOLVED_STATES
        ]
    except Exception:
        azure_bugs = []
    correlated_actions = _correlate_incident_communications(
        active_incidents, raw_incidents, stories, support, today_berlin, ptc_case_statuses
    )
    linked_ptc_cases = {
        _ptc_identity(row.get("vendor_ticket"))
        for row in correlated_actions if _ptc_identity(row.get("vendor_ticket"))
    }
    correlated_subjects = {
        subject
        for row in correlated_actions
        for subject in row.get("matched_subjects", [])
        if subject
    }
    support_actions = [
        row for row in _support_rows(support, action_day)
        if _text(row.get("subject"), "").casefold() not in correlated_subjects
    ]
    weekly_ptc_support = _weekly_ptc_support_rows(support, today_berlin)
    unlinked_ptc_support = []
    for row in weekly_ptc_support:
        match = PTC_RE.search(_text(row.get("subject"), ""))
        if (not match or match.group(1) not in linked_ptc_cases) and _text(row.get("subject"), "").casefold() not in correlated_subjects:
            unlinked_ptc_support.append(row)

    # Keep every active story in the follow-up view. An incident association is
    # displayed as context and must not eliminate valid PROD work from the report.
    unlinked_stories = list(stories)
    incident_references = _associate_stories_with_incidents(
        unlinked_stories, incidents, raw_incidents
    )
    _associate_azure_with_incidents(
        azure_bugs, incidents, raw_incidents, "azure_bugs"
    )
    _associate_ptc_with_incidents(active_ptc_cases, incidents, raw_incidents)
    for incident in active_incidents:
        incident["references"] = incident_references.get(
            _text(incident.get("Number"), "").upper(), {}
        )

    ops_failure_rows = load_integration_failures(limit=0)
    try:
        wm = scrape_windchill_data()
    except Exception:
        wm = {"transactions": [], "wvs_queue": [], "worker_stats": []}
    integration_failures = (
        _ops_failures(ops_failure_rows, yesterday_berlin, today_berlin)
        + _wm_failures(wm.get("transactions", []), yesterday_berlin, today_berlin)
    )
    integration_failures.sort(key=lambda row: row.get("_parsed") or datetime.min, reverse=True)

    try:
        cadadmin_rows, cadadmin_count = load_cadadmin_checkout_from_history()
    except Exception:
        cadadmin_rows, cadadmin_count = [], None

    try:
        failed_esi, _ = load_failed_change_notices_from_history(all_history=True)
    except Exception:
        failed_esi = []
    try:
        pending_esi, _ = load_pending_esi_transactions_from_history(all_history=True)
    except Exception:
        pending_esi = []
    failed_esi = _esi_window_rows(failed_esi, yesterday_berlin, today_berlin)
    pending_esi = _esi_window_rows(pending_esi, yesterday_berlin, today_berlin)

    try:
        onr_rows, _ = load_onr_doc_history_from_history()
    except Exception:
        onr_rows = []
    latest_onr = max(onr_rows, key=lambda row: parse_mixed_date(re.sub(r"\s+(?:CEST|CET|IST|UTC|Z)$", "", _text(row.get("last_modified"), ""), flags=re.I)) or pd.Timestamp.min, default={})
    try:
        from notification_controls.alert_runner import active_alerts
        central_alerts = _digest_central_alerts(
            active_alerts(max_age_hours=24), active_incidents
        )
    except Exception:
        central_alerts = []
    try:
        from windchill_monitoring.module.authoring_app_statistics_scraper import (
            load_latest_authoring_application_statistics,
        )
        authoring_app_stats = load_latest_authoring_application_statistics()
    except Exception:
        authoring_app_stats = []

    return {
        "period": period,
        "generated_at": now,
        "action_day": action_day,
        "window_start": yesterday_berlin,
        "window_end": today_berlin,
        "command_summary": get_command_center_summary(),
        "wm_kpis": get_wm_kpis(esi_date_range="last_1_day"),
        "support_kpi": sum("action required" in _text(row.get("Categories") or row.get("category"), "").casefold() for row in support),
        "support_actions": support_actions,
        "support_ptc_week": unlinked_ptc_support,
        "active_incidents": active_incidents,
        "incident_groups": incident_groups,
        "stories": stories,
        "azure_bugs": azure_bugs,
        "ptc_cases": active_ptc_cases,
        "unlinked_stories": unlinked_stories,
        "correlated_actions": correlated_actions,
        "integration_failures": integration_failures,
        "wvs_queue": wm.get("wvs_queue", []),
        "worker_stats": wm.get("worker_stats", []),
        "authoring_app_stats": authoring_app_stats,
        "worker_failure_cap": _worker_failure_cap(),
        "cadadmin_rows": cadadmin_rows,
        "cadadmin_count": cadadmin_count,
        "failed_esi": failed_esi,
        "pending_esi": pending_esi,
        "onr_latest": latest_onr,
        "onr_recent_updates": _recent_onr_updates(onr_rows),
        "onr_gaps": _onr_gaps(onr_rows, today_berlin),
        "onr_week_window": _week_window(today_berlin),
        "central_alerts": central_alerts,
    }


def _kpi_card(value, label, sublabel, color="#0672ce", url=None, icon="&#9679;"):
    content = f'<div style="text-align:center;white-space:nowrap;line-height:22px;"><span style="font-size:12px;color:{color};vertical-align:middle;margin-right:5px;">{icon}</span><span style="font-size:21px;font-weight:800;color:{color};vertical-align:middle;">{_esc(value)}</span></div><div class="kpi-label" style="font-size:10px;line-height:13px;font-weight:700;color:#17324d;mso-style-textfill-type:solid;mso-style-textfill-fill-color:#17324d;margin-top:2px;">{_esc(label)}</div><div class="muted" style="font-size:8px;line-height:11px;color:#536b80;mso-style-textfill-type:solid;mso-style-textfill-fill-color:#536b80;margin-top:1px;">{_esc(sublabel)}</div>'
    if url:
        content = f'<a href="{html.escape(url, quote=True)}" style="text-decoration:none;display:block;">{content}</a>'
    return f'''<td class="kpi-info" width="__KPI_WIDTH__%" valign="middle" align="center" bgcolor="#ffffff" style="width:__KPI_WIDTH__%;height:68px;padding:5px 7px;text-align:center;vertical-align:middle;background:#ffffff;color:#17324d;overflow:hidden;__KPI_DIVIDER__">{content}</td>'''


def _kpi_rows(cards, per_row=6):
    rows = []
    for index in range(0, len(cards), per_row):
        chunk = cards[index:index + per_row]
        width = 100 / len(chunk)
        rendered = []
        for cell_index, card in enumerate(chunk):
            divider = "border-right:1px solid #b8cad9;" if cell_index < len(chunk) - 1 else ""
            rendered.append(card.replace("__KPI_WIDTH__", f"{width:.4f}").replace("__KPI_DIVIDER__", divider))
        # Each row needs its own table. A shared table inherits the column grid
        # from row one and can collapse or stretch later rows in Outlook.
        rows.append(
            '<table class="kpi-row" role="presentation" width="100%" '
            'cellpadding="0" cellspacing="0" border="0" '
            'style="width:100%;table-layout:fixed;border-collapse:collapse;__ROW_DIVIDER__">'
            '<tr>' + "".join(rendered) + '</tr></table>'
        )
    return "".join(
        row.replace("__ROW_DIVIDER__", "border-bottom:1px solid #b8cad9;" if index < len(rows) - 1 else "")
        for index, row in enumerate(rows)
    )


def _digest_subject(period: str) -> str:
    """Return the compact, stable subject used by scheduled digest emails."""
    label = "Morning" if period == "morning" else "Evening"
    # Match critical alerts: description first and compact [ENV/SOURCE] last.
    return format_alert_subject(
        f"Daily Digest ({label})", environment=ENV, source="CC",
    )


def _zero_kpi(value):
    """Return True only for explicit zero KPI values, not missing/unknown values."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value == 0
    normalized = _text(value, "").casefold().replace(" ", "")
    return normalized in {"0", "0.0", "0h", "0d", "0d0h", "0%"}


def _section_kpi_nonzero(data, section_key, onr_age=None):
    """Whether the KPI controlling a detail section is non-zero."""
    values = {
        "incident_register": len(data.get("active_incidents", [])),
        "support_emails": data.get("support_kpi", len(data.get("support_actions", [])) + len(data.get("support_ptc_week", []))),
        "azure_stories": len(data.get("stories", data.get("unlinked_stories", []))),
        "azure_bugs": len(data.get("azure_bugs", [])),
        "ptc_cases": len(data.get("ptc_cases", [])),
        "integration_failures": len(data.get("integration_failures", [])),
        "wvs_jobs": data.get("wm_kpis", {}).get("active_wvs_jobs", "-"),
        "worker_statistics": data.get("wm_kpis", {}).get("worker_nodes", "-"),
        "cadadmin": data.get("cadadmin_count", len(data.get("cadadmin_rows", []))),
        "esi": len(data.get("failed_esi", [])) + len(data.get("pending_esi", [])),
        "onr": onr_age if onr_age is not None else (1 if data.get("onr_latest") or data.get("onr_gaps") else 0),
    }
    value = values.get(section_key, 1)
    if isinstance(value, tuple):
        return not all(_zero_kpi(item) for item in value)
    return not _zero_kpi(value)


def _mso_rounded_frame(content, *, top_left, top_right, bottom_left, bottom_right,
                       border="#aebfd0", top_fill="#ffffff", bottom_fill="#ffffff",
                       modern_open="", modern_close=""):
    """Wrap one shared content body for both Outlook engines without duplication."""
    mso_open = f'''<!--[if mso]><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;">
<tr><td width="12" height="12"><img src="cid:{top_left}" width="12" height="12" style="display:block;border:0;"></td><td height="12" bgcolor="{top_fill}" style="border-top:2px solid {border};font-size:1px;line-height:1px;">&nbsp;</td><td width="12" height="12"><img src="cid:{top_right}" width="12" height="12" style="display:block;border:0;"></td></tr>
<tr><td width="12" style="border-left:2px solid {border};font-size:1px;">&nbsp;</td><td valign="top"><![endif]-->'''
    mso_close = f'''<!--[if mso]></td><td width="12" style="border-right:2px solid {border};font-size:1px;">&nbsp;</td></tr>
<tr><td width="12" height="12"><img src="cid:{bottom_left}" width="12" height="12" style="display:block;border:0;"></td><td height="12" bgcolor="{bottom_fill}" style="border-bottom:2px solid {border};font-size:1px;line-height:1px;">&nbsp;</td><td width="12" height="12"><img src="cid:{bottom_right}" width="12" height="12" style="display:block;border:0;"></td></tr>
</table><![endif]-->'''
    return (
        mso_open
        + f'<!--[if !mso]><!-->{modern_open}<!--<![endif]-->'
        + content
        + f'<!--[if !mso]><!-->{modern_close}<!--<![endif]-->'
        + mso_close
    )


def _section(title, subtitle, body, url=None):
    tracker = f'<a href="{html.escape(str(url), quote=True)}" style="color:#ffffff;text-decoration:underline;font-size:10px;font-weight:700;">OPEN TRACKER</a>' if url else ""
    banner = f'''<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="#1f4e78" style="background:#1f4e78;border:2px solid #163a63;border-collapse:collapse;"><tr><td style="padding:10px 13px;color:#ffffff;font-size:15px;font-weight:700;">{_esc(title)}</td><td align="right" style="padding:10px 13px;">{tracker}</td></tr><tr><td colspan="2" style="padding:7px 13px;color:#e7f1fa;font-size:10px;border-top:1px solid #7997b5;">{_esc(subtitle)}</td></tr></table>'''
    spacer = '<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td height="22" style="height:22px;line-height:22px;font-size:1px;">&nbsp;</td></tr></table>'
    content = f'{banner}<div class="detail-body" style="padding:14px;background:#ffffff;">{body}</div>'
    return spacer + f'<div class="digest-section" style="background:#ffffff;border:0;border-radius:0;overflow:hidden;">{content}</div>'


def _classic_outlook_gap(height=24):
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td height="{height}" style="height:{height}px;line-height:{height}px;font-size:1px;">&nbsp;</td></tr></table>'


def _table(headers, rows, empty="No records.", *, column_widths=None, center_columns=(), pinned_header=False):
    if not rows:
        return f'<div class="empty-state" style="padding:12px;color:#5b6f82;font-size:12px;background:#f1f5f8;border-radius:4px;">{_esc(empty)}</div>'
    widths = column_widths or {"description": "18%", "azure user story": "17%", "communication date": "14%"}
    centered = {str(value).casefold() for value in center_columns}
    explicit_widths = [widths.get(str(value).casefold(), "") for value in headers]
    colgroup = "<colgroup>" + "".join(
        f'<col style="width:{width};">' if width else "<col>"
        for width in explicit_widths
    ) + "</colgroup>"
    head = "".join(
        f'<th align="center" valign="middle" bgcolor="#c9dff2" style="position:sticky;top:0;z-index:20;background:#c9dff2 !important;background-clip:padding-box;color:#17324d;text-align:center;vertical-align:middle;padding:9px 8px;border:1px solid #8da9c1;box-shadow:0 2px 0 #8da9c1;font-family:Segoe UI Semibold,Segoe UI,Arial,sans-serif;font-size:10px;line-height:1.3;letter-spacing:.35px;{("width:" + widths[str(value).casefold()] + ";") if str(value).casefold() in widths else ""}">{_esc(str(value).upper())}</th>'
        for value in headers
    )
    body_rows = []
    for row in rows:
        cells = []
        for index, value in enumerate(row):
            label = str(headers[index]).casefold() if index < len(headers) else ""
            nowrap = "white-space:nowrap;" if any(token in label for token in ("date", "received", "time", "captured", "age")) else ""
            left_aligned = any(token in label for token in ("name", "subject", "description", "title", "support email", "email chain"))
            alignment = "left" if left_aligned and label not in centered else "center"
            emphasis = "font-weight:700;" if label in {"status", "environment", "env", "category", "received", "verification"} else ""
            cells.append(f'<td align="{alignment}" valign="middle" bgcolor="#ffffff" style="padding:8px;border:1px solid #b8cad9;font-family:Segoe UI,Arial,sans-serif;font-size:10px;line-height:14px;mso-line-height-rule:exactly;color:#243b53;background:#ffffff;text-align:{alignment};vertical-align:middle;{nowrap}{emphasis}">{value}</td>')
        body_rows.append('<tr>' + "".join(cells) + '</tr>')
    body = "".join(body_rows)
    layout = "fixed" if pinned_header else "auto"
    table = f'<table width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;min-width:100%;height:auto;border-collapse:collapse;border-spacing:0;mso-table-lspace:0pt;mso-table-rspace:0pt;table-layout:{layout};background:#ffffff;">{colgroup}<thead style="background:#c9dff2;"><tr>{head}</tr></thead><tbody>{body}</tbody></table>'
    if pinned_header:
        # Outlook does not reliably preserve CSS sticky positioning. Keep the
        # header outside the scrolling body and give both tables the same
        # colgroup so the register remains aligned and full width.
        header_table = (
            '<table class="pinned-table-header" role="presentation" width="100%" '
            'cellpadding="0" cellspacing="0" border="0" '
            'style="width:100%;min-width:100%;table-layout:fixed;border-collapse:collapse;">'
            f'{colgroup}<thead style="background:#c9dff2;"><tr>{head}</tr></thead></table>'
        )
        body_table = (
            '<table class="pinned-table-body" width="100%" cellpadding="0" cellspacing="0" border="0" '
            'style="width:100%;min-width:100%;table-layout:fixed;border-collapse:collapse;'
            f'border-spacing:0;mso-table-lspace:0pt;mso-table-rspace:0pt;background:#ffffff;">{colgroup}<tbody>{body}</tbody></table>'
        )
        return (
            '<div class="pinned-table" style="display:block;width:100%;max-width:none;box-sizing:border-box;margin-top:8px;">'
            + header_table
            + '<div class="table-scroll" style="display:block;width:100%;max-width:none;height:auto;max-height:360px;'
              'overflow-y:auto;overflow-x:auto;box-sizing:border-box;border:0;margin:0;background:#ffffff;">'
            + body_table + '</div></div>'
        )
    # Overflow belongs to the table viewport only. Keeping the section outside
    # this element preserves its width, while sticky TH cells keep the header
    # fixed as the body rows scroll.
    return f'<div class="table-scroll" style="display:block;width:100%;max-width:100%;height:auto;max-height:360px;overflow-y:auto;overflow-x:auto;box-sizing:border-box;border:0;border-radius:0;margin-top:8px;background:#ffffff;isolation:isolate;">{table}</div>'


def _incident_table(rows, today):
    rendered = []
    for index, row in enumerate(rows, 1):
        incident = _text(row.get("Number"))
        ticket = _text(row.get("vendor_ticket"), "")
        ptc_match = PTC_RE.search(ticket)
        ptc_link = _link(ticket, PTC_CASE_URL.format(value=ptc_match.group(1))) if ptc_match else _esc(ticket)
        rendered.append([
            str(index), _link(incident, SNOW_INCIDENT_URL.format(value=incident)), _esc(row.get("Description")),
            _esc(row.get("Assigned To")), _esc(row.get("on_hold_reason")), ptc_link,
            _link("Recent email", _outlook_search(incident)), _esc(f"{row.get('age_days')}d" if row.get("age_days") is not None else "-"),
            _action_badge(row.get("action")),
        ])
    return _table(["#", "Incident", "Description", "Owner", "Hold reason", "PTC/Vendor case", "Email chain", "Age", "Required action"], rendered)


def build_digest(data, included_sections=None, show_outlook_switch=True):
    data = dict(data)
    data["failed_esi"] = normalize_failed_esi_rows(data.get("failed_esi", []))
    if included_sections is None:
        included_sections = data.get("_included_sections")
    generated = data["generated_at"].astimezone(IST)
    period_label = "Morning" if data["period"] == "morning" else "Evening"
    summary = data["command_summary"]
    wm = data["wm_kpis"]
    wvs_queue_summary = wm.get("wvs_queue_summary", []) or []
    ready_wvs = int(wm.get("ready_jobs", 0) or 0)
    executing_wvs = int(wm.get("executing_jobs", 0) or 0)
    latest_onr = data["onr_latest"]
    onr_hours = _hours_since(latest_onr.get("last_modified"), generated)
    onr_age = _duration_days_hours(onr_hours) if onr_hours is not None else "-"

    card_specs = [
        (len(data["active_incidents"]), "Open Incidents", "Current active", "#f59e0b", SNOW_AUTOMATION_URL, "&#128203;"),
        (summary.get("azure_bugs", 0), "Azure Bugs", "Current active", "#e85d04", AZURE_BUGS_URL, "&#128027;"),
        (len(data["stories"]), "Azure User Stories", "Follow up with AOM", "#0ea5e9", AZURE_STORIES_URL, "&#9729;"),
        (data["support_kpi"], "Support Emails", "Action required - current", "#6d5dfc", PTC_AUTOMATION_URL, "&#9993;"),
        (len(data["integration_failures"]), "PROD Integration Failures", "OPS + WM - yesterday/today", "#dc2626", TRANSACTION_URL, "&#9888;"),
        (summary.get("ptc_cases", 0), "PTC Cases", "Current active", "#7c3aed", PTC_AUTOMATION_URL, "&#128295;"),
        (wm.get("active_wvs_jobs", "-"), "Active WVS Jobs", f"{ready_wvs} ready / {executing_wvs} executing", "#f59e0b", WVS_MONITOR_URL, "&#9881;"),
        (wm.get("worker_nodes", "-"), "Worker Nodes", "Current snapshot", "#0284c7", WVS_MONITOR_URL, "&#128421;"),
        (data["cadadmin_count"] if data["cadadmin_count"] is not None else "-", "Cadadmin Checked Out", "Included in consolidated workbook", "#d97706", WINDCHILL_HOME_URL, "&#128274;"),
        (len(data["failed_esi"]), "Failed ESI Transactions", "Yesterday + today", "#dc2626", ESI_ADMIN_URL, "&#128228;"),
        (len(data["pending_esi"]), "Pending ESI Transactions", "Yesterday + today", "#7c3aed", ESI_ADMIN_URL, "&#128230;"),
        (onr_age, "ONR Cache Update", "Age since latest update", "#0891b2", ONR_DOC_URL, "&#9201;"),
    ]
    cards = [_kpi_card(*spec) for spec in card_specs]

    def support_destination(row):
        match = PTC_RE.search(_text(row.get("subject"), ""))
        return PTC_CASE_URL.format(value=match.group(1)) if match else PTC_AUTOMATION_URL

    action_rows = [[str(i), _link(row["subject"], support_destination(row)), _esc(_display_name(row["from"])), _esc(_format_ops_datetime(row["received"])), _badge(row["category"], "category"), _action_badge("Action required by L2")] for i, row in enumerate(data["support_actions"], 1)]
    ptc_support_rows = [[str(i), _link(row["subject"], support_destination(row)), _esc(_display_name(row["from"])), _esc(_format_ops_datetime(row["received"])), _badge(row["category"], "category"), _action_badge("Review unlinked chain")] for i, row in enumerate(data.get("support_ptc_week", []), 1)]
    support_html = _table(["#", "Subject / email chain", "From", "Received", "Category", "Action"], action_rows, f"No uncorrelated Action Required support emails for {data['action_day']:%d-%b-%Y}.")
    if ptc_support_rows:
        support_html += _classic_outlook_gap() + '<h4 style="margin:0 0 9px;color:#253746;">PTC email chains requiring action review</h4>' + _table(["#", "Subject / email chain", "From", "Received", "Category", "Action"], ptc_support_rows)

    story_rows = []
    for i, row in enumerate(data.get("unlinked_stories", data["stories"]), 1):
        incidents = row.get("associated_incidents") or []
        incident_html = "<br>".join(
            _link(item.get("number"), SNOW_INCIDENT_URL.format(value=item.get("number")))
            + f'<div style="margin-top:3px;font-size:9px;">{_badge(item.get("status"))}</div>'
            for item in incidents
        ) or "-"
        story_rows.append([str(i), _link(row.get("Number"), row.get("number_url") or AZURE_VPA_URL.format(value=row.get("Number"))) + _change_indicator(row), _esc(row.get("Description")), _badge(_story_environment(row), "environment"), incident_html, _esc(_display_name(row.get("Assigned To"))), _badge(row.get("Status")), _action_badge(_story_action(row.get("Status")))])

    correlated_rows = []
    for index, row in enumerate(data.get("correlated_actions", []), 1):
        story = row.get("story") or {}
        vendor = _text(row.get("vendor_ticket"), "")
        case_details = row.get("ptc_cases") or []
        if case_details:
            vendor_link = "<br>".join(
                _link(case.get("number"), PTC_CASE_URL.format(value=case.get("number")))
                + f'<div style="margin-top:3px;font-size:9px;">{_badge(case.get("status"))}</div>'
                for case in case_details
            )
        else:
            ptc_match = PTC_RE.search(vendor)
            vendor_link = _link(vendor, PTC_CASE_URL.format(value=ptc_match.group(1))) if ptc_match else _esc(vendor or "-")
        story_number = _text(story.get("Number"), "")
        story_link = _link(story_number, story.get("number_url") or AZURE_VPA_URL.format(value=story_number)) if story_number else "-"
        if story_number:
            environment = _story_environment(story)
            story_link += (
                f'<div style="margin-top:4px;font-size:9px;white-space:nowrap;">'
                f'{_badge_pair(story.get("Status"), "status", environment, "environment")}</div>'
                f'<div style="margin-top:5px;font-size:9px;">{_action_badge(_story_action(story.get("Status")))}</div>'
            )
            story_link = f'<div style="font-weight:700;">{story_link}</div>'
        subject = _text(row.get("last_subject"), "")
        last_communication = _esc(_truncate(subject)) if subject else "No matching Inbox communication"
        sender = _text(row.get("last_sender"), "")
        direction = _text(row.get("communication_direction"), "")
        if sender:
            direction_text = "Sent by" if direction == "Sent" else "Received from"
            last_communication += f'<div style="margin-top:3px;color:#536b80;font-size:9px;text-align:left;">{_badge(direction, "direction", "left")} — {direction_text} {_esc(sender)}</div>'
        category = _text(row.get("communication_category"), "")
        if category:
            last_communication += f'<div style="margin-top:3px;color:#536b80;font-size:9px;text-align:left;">{_label_badge("Category", category, "category", "left")}</div>'
        if str(row.get("latest_reply_approved")).strip().casefold() in {"1", "true", "yes", "y"}:
            last_communication += f'<div style="margin-top:3px;color:#536b80;font-size:9px;text-align:left;">{_label_badge("Latest reply", "Approved", "status", "left")}</div>'
        age = row.get("communication_age")
        incident_link = _link(row.get("incident"), SNOW_INCIDENT_URL.format(value=row.get("incident")))
        incident_status = _text(row.get("incident_status"), "")
        if incident_status:
            incident_link += f'<div style="margin-top:3px;font-size:9px;">{_badge(incident_status)}</div>'
        incident_link += _change_indicator(row)
        correlated_rows.append([
            str(index), incident_link,
            _esc(row.get("description")), vendor_link, story_link, last_communication,
            _esc(_format_ops_datetime(row.get("last_received"))), _esc(f"{age}d" if age is not None else "-"),
            _action_badge(row.get("action")),
        ])

    failure_rows = []
    for index, row in enumerate(data["integration_failures"], 1):
        if row.get("_source") == "OPS":
            object_id = row.get("Object Number") or row.get("Object")
            failure_rows.append([str(index), "OPS", _esc(_format_ops_datetime(row.get("Failure Time"))), _badge(row.get("Environment"), "environment"), _esc(row.get("Integration")), _esc(object_id), _esc(row.get("Error Message") or row.get("Notes")), _action_badge("Action required by L2")])
        else:
            failure_rows.append([str(index), "WM", _esc(_format_ops_datetime(row.get("time") or row.get("collected_at"))), _badge("PROD", "environment"), _esc(row.get("target")), _esc(row.get("object")), _esc(row.get("notes") or row.get("action")), _action_badge("Action required by L2")])

    failure_cap = float(data.get("worker_failure_cap", _worker_failure_cap()))
    breached_workers = [row for row in data["worker_stats"] if _failure_severity(row)]
    breached_apps = [row for row in data.get("authoring_app_stats", []) if _failure_severity(row)]
    email_workers = [row for row in data["worker_stats"] if _failure_percent(row.get("failed_pct") or row.get("failed_percent")) > 0]
    worker_rows = [[str(i), _link(row.get("name"), WVS_MONITOR_URL) + _change_indicator(row), _esc(row.get("total")), _esc(row.get("failed")), _esc(row.get("success")), _severity_badge(row.get("failed_pct"), _failure_severity(row)) if _failure_severity(row) else _esc(row.get("failed_pct")), _esc(_format_ops_datetime(row.get("captured_at"), "IST", target_timezone="IST"))] for i, row in enumerate(email_workers, 1)]
    app_rows = [[str(i), _esc(row.get("authoring_application")) + _change_indicator(row), _esc(row.get("worker_type")), _esc(row.get("total")), _esc(row.get("failed")), _esc(row.get("success")), _severity_badge(f'{_failure_percent(row.get("failed_pct")):.2f}%', _failure_severity(row)) if _failure_severity(row) else _esc(f'{_failure_percent(row.get("failed_pct")):.2f}%'), _esc(_format_ops_datetime(row.get("captured_at"), "IST", target_timezone="IST"))] for i, row in enumerate(data.get("authoring_app_stats", []), 1)]
    warning_html = ""
    if breached_apps or breached_workers:
        app_names = ", ".join(filter(None, (str(row.get("authoring_application") or row.get("worker_type") or "").strip() for row in breached_apps))) or "None"
        worker_names = ", ".join(filter(None, (str(row.get("name") or "").strip() for row in breached_workers))) or "None"
        worker_names_lower = " ".join(str(row.get("name") or "").casefold() for row in data["worker_stats"])
        missing_workers = [
            str(row.get("worker_type") or row.get("authoring_application") or "").strip()
            for row in breached_apps
            if _failure_percent(row.get("failed_pct") or row.get("failed_percent")) >= 100
            and str(row.get("worker_type") or "").strip().casefold() not in worker_names_lower
        ]
        missing_note = f' Missing worker node: {_esc(", ".join(missing_workers))}.' if missing_workers else ""
        warning_html = (
            '<div style="padding:9px 11px;margin-bottom:10px;background:#fff4ce;color:#5c4300;'
            'border-left:4px solid #dc2626;font-size:10px;font-weight:600;">'
            f'Failure thresholds: &gt;10%, &gt;20%, &gt;30%, &gt;40% when total jobs exceed 25; '
            f'100% failure is always critical. Authoring applications: {_esc(app_names)}. '
            f'Worker nodes: {_esc(worker_names)}.{missing_note} Review failed jobs and worker availability.</div>'
        )
    worker_statistics_html = warning_html + '<h4 style="margin:0 0 7px;">Authoring applications</h4>' + _table(["#", "Application", "Worker Type", "Total", "Failed", "Success", "Fail %", "Captured"], app_rows) + _classic_outlook_gap() + '<h4 style="margin:0 0 7px;">Worker nodes</h4>' + _table(["#", "Worker", "Total", "Failed", "Success", "Fail %", "Captured"], worker_rows)
    email_wvs_queues = [row for row in wvs_queue_summary if int(row.get("ready_jobs", 0) or 0) > 0 or int(row.get("executing_jobs", 0) or 0) > 0]
    ready_levels = _ready_job_levels()
    wvs_captured = _format_ops_datetime(
        wm.get("wvs_summary_captured_at"), "IST", target_timezone="IST",
    )
    wvs_rows = [[
        str(i), _esc(row.get("queue_name")), _severity_badge(row.get("ready_jobs", 0), _ready_job_severity(row.get("ready_jobs", 0), ready_levels)),
        _badge(row.get("executing_jobs", 0), "executing"), _esc(wvs_captured),
    ] for i, row in enumerate(email_wvs_queues, 1)]
    ready_total_severity = _ready_job_severity(ready_wvs, ready_levels)
    ready_alert_html = ""
    if ready_total_severity != "green":
        ready_alert_html = (
            '<div style="padding:9px 11px;margin-bottom:10px;background:#fff4ce;color:#5c4300;'
            'border-left:4px solid #dc2626;font-size:10px;font-weight:600;">'
            f'Action required: total Ready jobs {_severity_badge(ready_wvs, ready_total_severity)}. '
            f'Configured alert levels: {_esc(", ".join(str(level) for level in ready_levels))}.</div>'
        )
    wvs_jobs_html = ready_alert_html + _table(
        ["#", "Queue Name", "Ready Jobs", "Executing Jobs", "Captured"],
        wvs_rows, center_columns={"queue name"},
    )
    cadadmin_count = int(data.get("cadadmin_count") or len(data["cadadmin_rows"]))
    cadadmin_rows = [[str(i), _link(row.get("number"), WINDCHILL_HOME_URL), _esc(row.get("name")), _esc(row.get("type")), _badge(row.get("state")), _esc(row.get("checked_out_by")), _esc(_format_ops_datetime(row.get("checkout_date"))), _esc(row.get("location")), _esc(row.get("version"))] for i, row in enumerate(data["cadadmin_rows"], 1)] if cadadmin_count < 10 else []
    cadadmin_html = (_table(["#", "Number", "Name", "Type", "State", "Checked out by", "Checkout date", "Location", "Version"], cadadmin_rows, "No checked-out objects in the latest captured list.") if cadadmin_count < 10 else f'<div style="padding:10px 12px;background:#fff4ce;border-left:4px solid #d97706;font-size:10px;font-weight:600;">{cadadmin_count} objects are checked out by cadadmin. See the attached workbook for the full list.</div>')

    def esi_rows(rows, state):
        rendered = []
        for i, row in enumerate(rows, 1):
            dcn = _text(row.get("dcn_number"), "")
            part = _text(row.get("part_number"), "")
            rendered.append([str(i), _link(dcn, ESI_ADMIN_URL) + _change_indicator(row), _link(part, ESI_ADMIN_URL), _esc(_format_ops_datetime(row.get("start_date"))), _esc(row.get("distribution_target")), _esc(row.get("reason") or row.get("description")), _action_badge(state)])
        return rendered

    onr_pointer = _stale_indicator("Cache not updated for more than 3 working days") if onr_hours is not None and onr_hours > 72 else ""
    gap_rows = [["1", _link(_format_ops_datetime(latest_onr.get("last_modified")), ONR_DOC_URL) + onr_pointer, "", _badge(onr_age, "gap"), _link(latest_onr.get("file_name"), ONR_DOC_URL)]] if latest_onr else []
    gap_rows += [[str(i + 1), _link(_format_ops_datetime(gap["from"]), ONR_DOC_URL), _link(_format_ops_datetime(gap["to"]), ONR_DOC_URL), _badge(_duration_days_hours(gap["hours"]), "gap"), _link(f'{gap["previous_file"]} -> {gap["next_file"]}', ONR_DOC_URL)] for i, gap in enumerate(data["onr_gaps"][:1], 1)]
    onr_start, onr_end = data.get("onr_week_window", _week_window(generated.date()))
    failed_esi_note = (
        "Rows are grouped by DCN: the DCN-level failure appears first, "
        "followed by failed related parts and their individual reasons."
    )

    section_specs = [
        ("incident_register", _section("Unified Incident Action Register", "Active incidents consolidated with linked PTC status, Azure environment/status, and only the latest support communication", _table(["#", "Incident", "Description", "PTC case", "Azure user story", "Support email correlation", "Communication date", "Age", "Required action"], correlated_rows, "No active correlated records found.", column_widths={"#": "3%", "incident": "9%", "description": "17%", "ptc case": "10%", "azure user story": "15%", "support email correlation": "17%", "communication date": "12%", "age": "4%", "required action": "13%"}, pinned_header=True), SNOW_AUTOMATION_URL)),
        ("support_emails", _section("Support Emails - Unlinked Action Required", f"Only email chains not represented in the Unified Incident Action Register; details are for {data['action_day']:%d-%b-%Y}", support_html, PTC_AUTOMATION_URL)),
        ("azure_stories", _section("Azure User Stories Requiring Follow-Up", "All active Azure stories, including PROD stories and incident associations found in SNOW work notes", _table(["#", "Story", "Title", "Environment", "Incident", "Owner", "Status", "Action"], story_rows, "No active Azure stories require follow-up."), AZURE_STORIES_URL)),
        ("integration_failures", _section("PROD Integration Failures - OPS and WM", f"PROD-only failure details from {data['window_start']:%d-%b-%Y} through {data['window_end']:%d-%b-%Y}", _table(["#", "Source", "Time", "Env", "Integration", "Object", "Error", "Action"], failure_rows), TRANSACTION_URL)),
        ("worker_statistics", _section("Authoring Application and Worker Statistics", "Current Windchill snapshot; graduated failure severity with 100% always critical", worker_statistics_html, WVS_MONITOR_URL)),
        ("wvs_jobs", _section("Active WVS Jobs", f"{ready_wvs} Ready / {executing_wvs} Executing; current per-queue summary", wvs_jobs_html, WVS_MONITOR_URL)),
        ("cadadmin", _section("Cadadmin Checked-Out Objects", "Latest Windchill checkout list; details are included in the consolidated report workbook", cadadmin_html, WINDCHILL_HOME_URL)),
        ("esi", _section("ESI Transactions", "Failed and pending transaction details for yesterday and today", f'<div class="warning" style="padding:9px 11px;margin-bottom:10px;background:#fff4ce;color:#5c4300;border-left:4px solid #f0b429;font-size:10px;font-weight:600;">{_esc(failed_esi_note)}</div><h4 style="margin:0 0 7px;">Failed transactions</h4>' + _table(["#", "DCN", "Part", "Start time", "Target", "Error", "Action"], esi_rows(data["failed_esi"], "Action required")) + _classic_outlook_gap() + '<h4 style="margin:0 0 9px;">Pending transactions</h4>' + _table(["#", "DCN", "Part", "Start time", "Target", "Reason", "Action"], esi_rows(data["pending_esi"], "Action required")), ESI_ADMIN_URL)),
        ("onr", _section("ONR Master Document Cache", f"Latest file and update gaps for {onr_start:%d-%b-%Y} to {onr_end:%d-%b-%Y}; Monday reports show the previous week", _table(["#", "Current / previous update", "Next update", "Age / gap", "Current / next file"], gap_rows, "No ONR cache update information is available."), ONR_DOC_URL)),
    ]
    priority_incident_rows = _priority_incident_rows(data.get("active_incidents", []))
    included_sections = set(key for key, _ in section_specs) if included_sections is None else set(included_sections)
    effective_sections = {key for key in included_sections if _section_kpi_nonzero(data, key, onr_age)}
    data["_effective_sections"] = effective_sections
    sections = [rendered for key, rendered in section_specs if key in effective_sections]
    if priority_incident_rows:
        sections.insert(0, _section(
            "Priority 1/2 Incidents - Immediate Attention",
            "All current New, Open, In Progress, and On Hold P1/P2 incidents from the latest SNOW snapshot.",
            _table(["#", "Incident", "Description", "Priority", "Status", "Assigned To", "Created", "Required action"], priority_incident_rows),
            SNOW_AUTOMATION_URL,
        ))

    change_summary = data.get("_digest_change_summary") or {}
    if change_summary.get("has_baseline"):
        baseline = _text(change_summary.get("baseline_at"), "previous successful digest")
        change_summary_html = (
            '<div style="margin:0 0 12px;padding:10px 13px;background:#ffffff;border:1px solid #aebfd0;'
            'border-left:6px solid #0ea5e9;border-radius:7px;color:#17324d;font-size:10px;">'
            '<strong>Changes since previous digest:</strong> '
            f'{_badge(str(change_summary.get("new", 0)), "status")} new &nbsp; '
            f'{_badge(str(change_summary.get("changed", 0)), "status")} changed &nbsp; '
            f'{_badge(str(change_summary.get("removed", 0)), "status")} no longer included'
            f'<div style="margin-top:4px;color:#536b80;font-size:9px;">Compared with {_esc(baseline)}. '
            'Pointing figures identify NEW or CHANGED rows; changed rows show old → new values.</div></div>'
        )
    else:
        change_summary_html = (
            '<div style="margin:0 0 12px;padding:9px 13px;background:#f8fafc;border:1px solid #cbd5e1;'
            'border-radius:7px;color:#536b80;font-size:9px;">Change tracking will start after the first '
            'successfully sent digest establishes a baseline.</div>'
        )

    subject = _digest_subject(data["period"])
    outlook_switch_html = '''<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="#eef6ff" style="margin:0 0 12px;background:#eef6ff;border:1px solid #91b9dd;border-left:6px solid #0f6cbd;border-collapse:collapse;"><tr><td valign="top" style="padding:12px 14px;color:#17324d;font-size:11px;line-height:16px;"><strong style="font-size:12px;">For the best viewing experience, use new Outlook.</strong><br><span style="color:#536b80;">In classic Outlook, turn on <strong>Try the new Outlook</strong> in the upper-right corner.</span></td><td width="330" align="right" valign="middle" style="padding:8px 10px;"><img src="cid:digest-switch-new-outlook" width="320" height="110" alt="How to switch on new Outlook" style="display:block;width:320px;height:110px;max-width:100%;border:0;"></td></tr></table>''' if show_outlook_switch else ""
    html_body = f'''<!doctype html><html xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office"><head><meta charset="utf-8"><meta name="color-scheme" content="light"><meta name="supported-color-schemes" content="light"><!--[if gte mso 9]><xml><o:OfficeDocumentSettings><o:AllowPNG/><o:PixelsPerInch>96</o:PixelsPerInch></o:OfficeDocumentSettings></xml><![endif]--><style>
:root {{ color-scheme:light only; supported-color-schemes:light; }}
body,.mail-bg {{ background:#e7eff6 !important;color:#1f3347 !important; }}
.kpi-strip {{ background:#e7eff6 !important; }}
.kpi-info,.detail-body,.digest-section {{ background:#ffffff !important;background-image:linear-gradient(#ffffff,#ffffff) !important;color:#1f3347 !important; }}
.kpi-info .kpi-label {{ color:#17324d !important; }}
.kpi-info .muted {{ color:#536b80 !important; }}
.table-scroll {{ scrollbar-color:#8395a7 #e8eff6; }}
a {{ color:#006fc9; }}
[data-ogsc] .kpi-info,[data-ogsc] .detail-body,[data-ogsc] .digest-section {{ background:#ffffff !important;background-image:linear-gradient(#ffffff,#ffffff) !important;color:#1f3347 !important; }}
[data-ogsc] .kpi-info .kpi-label {{ color:#17324d !important; }}
[data-ogsc] .kpi-info .muted {{ color:#536b80 !important; }}
</style></head><body class="mail-bg" bgcolor="#e7eff6" style="margin:0;background:#e7eff6;font-family:Segoe UI,Arial,sans-serif;color:#1f3347;"><div style="max-width:1180px;margin:0 auto;padding:18px;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="#1f4e78" style="background:#1f4e78;border:2px solid #163a63;border-collapse:collapse;"><tr><td align="center" style="padding:18px 20px 9px;color:#ffffff;font-size:21px;font-weight:800;">VCE Windchill Support Operations - {period_label} Digest</td></tr><tr><td align="center" style="padding:8px 20px 13px;color:#e7f1fa;font-size:11px;border-top:1px solid #7997b5;">Generated {generated:%d-%b-%Y %H:%M IST} | Support action date: {data['action_day']:%d-%b-%Y} | Integration window: {data['window_start']:%d-%b-%Y} to {data['window_end']:%d-%b-%Y}</td></tr></table>{_classic_outlook_gap(12)}{outlook_switch_html}<div class="kpi-strip" style="background:#e7eff6;padding:0;border:1px solid #aebfd0;margin-bottom:8px;">{_kpi_rows(cards)}</div>{change_summary_html}{''.join(sections)}<div class="muted" style="padding:15px;text-align:center;color:#536b80;font-size:9px;">Generated from Command Center, Operations Center and Windchill Monitoring. Tables are constrained where supported; use each tracker link for live status.</div></div></body></html>'''
    return {"subject": subject, "html": html_body}


def write_cadadmin_attachment(rows, output_path):
    """Create an email-ready XLSX copy of the newest Windchill checkout list."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    columns = ["number", "name", "type", "state", "checked_out_by", "checkout_date", "location", "version", "capture_timestamp"]
    frame = pd.DataFrame(rows)
    for column in columns:
        if column not in frame.columns:
            frame[column] = ""
    frame[columns].to_excel(output_path, index=False, engine="openpyxl")
    return output_path


def write_daily_attachment(data, output_path, included_sections=None):
    """Write the daily digest's detailed datasets to one formatted workbook."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    default_sections = {
        "dashboard", "incident_register", "support_emails", "azure_stories", "integration_failures",
        "azure_bugs", "ptc_cases", "wvs_jobs", "worker_statistics", "cadadmin", "esi", "onr",
    }
    if included_sections is not None:
        included = set(included_sections)
    elif "_effective_sections" in data:
        included = set(data["_effective_sections"])
    else:
        included = default_sections
    included.add("dashboard")
    def attachment_rows(rows, *, drop=(), environment=False, columns=None):
        """Project report rows to the concise, user-facing workbook schema."""
        excluded = {str(key).casefold() for key in drop}
        projected = []
        for source in rows or []:
            row = {
                key: value for key, value in dict(source).items()
                if str(key).casefold() not in excluded
            }
            if environment and not any(str(key).casefold() == "environment" for key in row):
                row["Environment"] = _story_environment(source)
            if columns:
                row = {
                    label: (
                        [item.get("number", "") for item in row.get("associated_incidents", [])]
                        if source_key == "associated_incident_numbers" else
                        "; ".join(item.get("status", "") for item in row.get("associated_incidents", []) if item.get("status"))
                        if source_key == "associated_incident_statuses" else
                        row.get(source_key, "")
                    )
                    for label, source_key in columns
                }
            projected.append(row)
        return projected

    incident_columns = [
        ("Incident", "incident"), ("Status", "incident_status"),
        ("Description", "description"), ("Vendor Ticket", "vendor_ticket"),
        ("PTC Status", "ptc_status"), ("Azure Story", "story"),
        ("Latest Subject", "last_subject"), ("Sender", "last_sender"),
        ("Direction", "communication_direction"), ("Category", "communication_category"),
        ("Latest Reply Approved", "latest_reply_approved"),
        ("Last Received", "last_received"), ("Communication Age (Days)", "communication_age"),
        ("Action", "action"),
    ]
    azure_columns = [
        ("Number", "Number"), ("Description", "Description"),
        ("Environment", "Environment"), ("Assigned To", "Assigned To"),
        ("Status", "Status"), ("Priority", "Priority"),
        ("Created By", "Created By"), ("Created Date", "Created Date"),
        ("Incidents", "associated_incident_numbers"),
        ("Incident Status", "associated_incident_statuses"),
    ]
    ptc_columns = [
        ("Number", "Number"), ("Description", "Description"),
        ("Assigned To", "Assigned To"), ("Status", "Status"),
        ("Priority", "Priority"), ("Created By", "Created By"),
        ("Created Date", "Created Date"),
        ("Incidents", "associated_incident_numbers"),
        ("Incident Status", "associated_incident_statuses"),
    ]
    integration_columns = [
        ("Source", "_source"), ("Failure Time", "time"), ("Target", "target"),
        ("Action", "action"), ("Status", "status"), ("Object", "object"),
        ("State", "state"), ("Attempts", "attempts"), ("Notes", "notes"),
        ("Collected At", "collected_at"),
    ]
    esi_columns = [
        ("DCN", "dcn_number"), ("Transaction", "transaction_number"),
        ("Part", "part_number"), ("Name", "name"), ("DCN State", "dcn_state"),
        ("State", "state"), ("Description", "description"),
        ("Distribution Target", "distribution_target"), ("Status", "status"),
        ("Start Date", "start_date"), ("Reason", "reason"), ("Captured At", "captured_at"),
    ]
    onr_columns = [
        ("Version", "version"), ("State", "state"), ("File Name", "file_name"),
        ("Size", "size"), ("Comments", "comments"), ("Modified By", "modified_by"),
        ("Last Modified", "last_modified"),
        ("Hours Since Previous Update", "hours_since_previous_update"),
        ("Captured At", "captured_at"),
    ]

    section_sheets = [
        ("dashboard", "Dashboard", [{"Status": "Dashboard"}]),
        ("incident_register", "Incident Register", attachment_rows(
            data.get("correlated_actions", []), drop=("ptc_cases", "matched_subjects"), columns=incident_columns
        )),
        ("support_emails", "Support Actions", attachment_rows(
            data.get("support_actions", []), drop=("url",)
        )),
        ("support_emails", "PTC Action Review", data.get("support_ptc_week", [])),
        ("azure_stories", "Azure Story Follow-Up", attachment_rows(
            data.get("unlinked_stories", data.get("stories", [])), environment=True, columns=azure_columns
        )),
        ("azure_bugs", "Azure Bugs", attachment_rows(
            data.get("azure_bugs", []), columns=azure_columns
        )),
        ("ptc_cases", "PTC Cases", attachment_rows(
            data.get("ptc_cases", []), columns=ptc_columns
        )),
        ("integration_failures", "Integration Failures", attachment_rows(
            data.get("integration_failures", []), columns=integration_columns
        )),
        ("worker_statistics", "Worker Statistics", data.get("worker_stats", [])),
        ("worker_statistics", "Authoring Applications", data.get("authoring_app_stats", [])),
        ("wvs_jobs", "WVS Jobs", data.get("wm_kpis", {}).get("wvs_queue_summary", [])),
        ("cadadmin", "Cadadmin Checkouts", data.get("cadadmin_rows", [])),
        ("esi", "Failed ESI", attachment_rows(data.get("failed_esi", []), columns=esi_columns)),
        ("esi", "Pending ESI", attachment_rows(data.get("pending_esi", []), columns=esi_columns)),
        ("onr", "ONR Cache", attachment_rows(
            data.get("onr_recent_updates", []), columns=onr_columns
        )),
    ]
    sheets = [
        (name, rows) for key, name, rows in section_sheets
        if key in included and _section_kpi_nonzero(data, key)
        and (name != "Authoring Applications" or rows)
    ]
    if not sheets:
        sheets = [("Report", [{"Status": "All report sections were skipped"}])]
    link_font = Font(name="Calibri", size=10, color="0563C1", underline="single")
    body_font = Font(name="Calibri", size=10, color="111827")
    thin = Side(style="thin", color="D9E2F3")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    def clean_header(value):
        return str(value or "").strip().casefold().replace(" ", "_")

    def literal_value(value):
        """Return readable cell text instead of Python/JSON container syntax."""
        if value is None or (isinstance(value, float) and pd.isna(value)):
            return ""
        if isinstance(value, dict):
            number = value.get("Number") or value.get("number") or value.get("ID") or value.get("id")
            if number:
                environment = value.get("Environment") or value.get("environment")
                return f"{number} ({environment})" if environment else str(number)
            return "; ".join(
                f"{key}: {literal_value(item)}" for key, item in value.items()
                if literal_value(item) != ""
            )
        if isinstance(value, (list, tuple, set)):
            return "; ".join(filter(None, (literal_value(item) for item in value)))
        return value

    def split_link_items(value):
        if value is None:
            return []
        if isinstance(value, dict):
            return [value]
        if isinstance(value, (list, tuple, set)):
            result = []
            for item in value:
                result.extend(split_link_items(item))
            return result
        text = str(value).strip()
        if not text or text.casefold() in {"nan", "none", "nat", "-", "[]", "{}"}:
            return []
        if text[:1] in "[{":
            try:
                return split_link_items(json.loads(text.replace("'", '"')))
            except (ValueError, TypeError):
                pass
        return [part.strip() for part in re.split(r"[,;\n]+", text) if part.strip()]

    def link_kind(sheet_name, header):
        key = clean_header(header)
        if key in {"ptc_cases", "vendor_ticket", "ptc_case", "case_number"}:
            return "ptc"
        if "azure_bug" in key or key == "bug":
            return "bug"
        if key in {"story", "user_story", "azure_story", "azure_user_story"}:
            return "story"
        if key in {"incident", "incidents", "incident_number", "associated_incidents"}:
            return "incident"
        if key == "number":
            if sheet_name == "Azure Story Follow-Up":
                return "story"
            if sheet_name == "Azure Bugs":
                return "bug"
            if sheet_name in {"PTC Action Review", "PTC Cases"}:
                return "ptc"
        return None

    def link_details(item, kind):
        if isinstance(item, dict):
            raw = item.get("Number") or item.get("number") or item.get("ID") or item.get("id") or ""
            environment = item.get("Environment") or item.get("environment") or ""
            supplied_url = item.get("number_url") or item.get("url") or ""
        else:
            raw, environment, supplied_url = item, "", ""
        raw_text = str(raw or "").strip()
        if "|" in raw_text:
            raw_text, _, parsed_environment = raw_text.partition("|")
            environment = environment or parsed_environment
        match = re.search(r"\d{5,}", raw_text)
        identifier = raw_text.upper() if kind == "incident" else (match.group(0) if match else raw_text)
        if not identifier:
            return "", ""
        display = f"{identifier} ({environment})" if environment else identifier
        if supplied_url:
            return display, str(supplied_url)
        templates = {
            "incident": SNOW_INCIDENT_URL,
            "ptc": PTC_CASE_URL,
            "bug": AZURE_BUG_URL,
            "story": AZURE_VPA_URL,
        }
        return display, templates[kind].format(value=identifier)

    def attachment_date_value(header, value):
        key = clean_header(header)
        temporal = any(token in key for token in (
            "date", "time", "received", "captured", "checkout", "modified", "collected"
        )) and "age" not in key
        if not temporal:
            return value
        default_zone = "IST" if any(token in key for token in (
            "captured", "collected", "capture_timestamp"
        )) else "CET"
        return _format_attachment_datetime(value, default_zone)

    def action_badge_style(value):
        """Return the same semantic palette used by email action badges."""
        normalized = _text(value, "Review and assign").casefold()
        if "reply required" in normalized:
            color = "pink"
        elif "action required" in normalized:
            color = "red"
        elif "caller" in normalized:
            color = "blue"
        elif "ptc" in normalized or "vendor" in normalized:
            color = "purple"
        elif "aom" in normalized:
            color = "teal"
        elif "l3" in normalized:
            color = "indigo"
        elif "working" in normalized or "monitor" in normalized:
            color = "green"
        else:
            color = "orange"
        return _BADGE_COLORS[color]

    def workbook_badge_style(sheet_name, header, value):
        """Map workbook fields to the exact foreground/background/border email palette."""
        key = clean_header(header)
        if value in (None, ""):
            return None
        if "environment" in key or key == "env":
            return _badge_style(value, "environment")
        if "category" in key:
            return _badge_style(value, "category")
        if "direction" in key:
            return _badge_style(value, "direction")
        if "action" in key or "required_action" in key:
            return action_badge_style(value)
        if key in {"status", "state", "incident_status", "ptc_status", "dcn_state"}:
            return _badge_style(value, "status")
        if sheet_name == "ONR Cache" and ("hours" in key or "age" in key or "gap" in key):
            try:
                hours = float(value)
                display = f"{hours:g}h"
            except (TypeError, ValueError):
                display = value
            return _badge_style(display, "gap")
        if sheet_name == "WVS Jobs" and key in {"ready_jobs", "executing_jobs"}:
            return _badge_style(value, "ready" if key == "ready_jobs" else "executing")
        if sheet_name in {"Worker Statistics", "Authoring Applications"} and key in {"failed_pct", "failed_percent"}:
            color = "burgundy" if _failure_percent(value) > 0 else "green"
            return _BADGE_COLORS[color]
        return None

    def apply_workbook_badge(cell, palette):
        if not palette:
            return
        foreground, background, outline = (color.lstrip("#").upper() for color in palette)
        cell.fill = PatternFill("solid", fgColor=background)
        font = copy(cell.font)
        font.color = foreground
        font.bold = True
        cell.font = font
        badge_side = Side(style="thin", color=outline)
        cell.border = Border(left=badge_side, right=badge_side, top=badge_side, bottom=badge_side)

    def prepare_sheet(sheet_name, rows):
        records = [dict(row) for row in rows] if rows else [{"Status": "No records available"}]
        headers = []
        for record in records:
            for header in record:
                if header not in headers and clean_header(header) != "number_url":
                    headers.append(header)
        widths = {}
        for header in headers:
            kind = link_kind(sheet_name, header)
            widths[header] = max(
                [len(split_link_items(record.get(header))) for record in records] or [1]
            ) if kind else 1
            widths[header] = max(1, widths[header])
        output_headers = []
        for header in headers:
            output_headers.extend(
                [str(header)] + [f"{header} {index}" for index in range(2, widths[header] + 1)]
            )
        output_rows = []
        for record in records:
            cells = []
            for header in headers:
                kind = link_kind(sheet_name, header)
                if kind:
                    items = split_link_items(record.get(header))
                    cells.extend([
                        (*link_details(item, kind), kind) for item in items
                    ] + [("", "", kind)] * (widths[header] - len(items)))
                else:
                    cells.append((literal_value(attachment_date_value(header, record.get(header))), "", ""))
            output_rows.append(cells)
        return output_headers, output_rows

    available_sheet_names = {name for name, _rows in sheets}

    def populate_dashboard(sheet):
        summary = data.get("command_summary", {})
        wm = data.get("wm_kpis", {})
        ready = int(wm.get("ready_jobs", 0) or 0)
        executing = int(wm.get("executing_jobs", 0) or 0)
        kpis = [
            ("Open Incidents", len(data.get("active_incidents", [])), "Current active"),
            ("Azure Bugs", summary.get("azure_bugs", 0), "Current active"),
            ("Azure User Stories", len(data.get("stories", [])), "Follow up with AOM"),
            ("Support Emails", data.get("support_kpi", 0), "Action required"),
            ("PROD Integration Failures", len(data.get("integration_failures", [])), "OPS + WM"),
            ("PTC Cases", summary.get("ptc_cases", 0), "Current active"),
            ("Active WVS Jobs", ready + executing, f"{ready} Ready / {executing} Executing"),
            ("Worker Nodes", wm.get("worker_nodes", 0), "Current snapshot"),
            ("Cadadmin Checked Out", data.get("cadadmin_count", 0), "Current snapshot"),
            ("Failed ESI Transactions", len(data.get("failed_esi", [])), "Yesterday + today"),
            ("Pending ESI Transactions", len(data.get("pending_esi", [])), "Yesterday + today"),
            ("ONR Cache Update", wm.get("onr_cache_age", "-"), "Age since latest update"),
        ]
        kpi_targets = {
            "Open Incidents": "Incident Register", "Azure User Stories": "Azure Story Follow-Up",
            "Azure Bugs": "Azure Bugs",
            "Support Emails": "Support Actions", "PROD Integration Failures": "Integration Failures",
            "PTC Cases": "PTC Cases", "Active WVS Jobs": "WVS Jobs",
            "Worker Nodes": "Worker Statistics", "Cadadmin Checked Out": "Cadadmin Checkouts",
            "Failed ESI Transactions": "Failed ESI", "Pending ESI Transactions": "Pending ESI",
            "ONR Cache Update": "ONR Cache",
        }
        sheet.sheet_view.showGridLines = False
        sheet.merge_cells("A1:L1")
        title = sheet["A1"]
        title.value = "Command Center Daily Digest Dashboard"
        title.font = Font(name="Calibri", size=16, bold=True, color="FFFFFF")
        title.fill = PatternFill("solid", fgColor="1F4E78")
        title.alignment = Alignment(horizontal="left", vertical="center")
        sheet.row_dimensions[1].height = 28
        fills = ["F59E0B", "E85D04", "0EA5E9", "6D5DFC", "DC2626", "7C3AED", "F59E0B", "0284C7", "D97706", "DC2626", "7C3AED", "0891B2"]
        for index, (label, value, context) in enumerate(kpis):
            block_row = 3 + (index // 4) * 4
            start_col = 1 + (index % 4) * 3
            end_col = start_col + 1
            sheet.merge_cells(start_row=block_row, start_column=start_col, end_row=block_row, end_column=end_col)
            sheet.merge_cells(start_row=block_row + 1, start_column=start_col, end_row=block_row + 1, end_column=end_col)
            sheet.merge_cells(start_row=block_row + 2, start_column=start_col, end_row=block_row + 2, end_column=end_col)
            cells = [sheet.cell(block_row + offset, start_col) for offset in range(3)]
            cells[0].value, cells[1].value, cells[2].value = label, value, context
            for cell in cells:
                cell.fill = PatternFill("solid", fgColor="F8FAFC")
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cells[0].font = Font(name="Calibri", size=10, bold=True, color="17324D")
            cells[1].font = Font(name="Calibri", size=18, bold=True, color=fills[index])
            cells[2].font = Font(name="Calibri", size=9, color="536B80")
            target = kpi_targets.get(label)
            if target in available_sheet_names:
                for cell in cells:
                    cell.hyperlink = f"#'{target}'!A1"
                    linked_font = copy(cell.font)
                    linked_font.color = "0563C1"
                    linked_font.underline = "single"
                    cell.font = linked_font
                    cell.fill = PatternFill("solid", fgColor="F8FAFC")
            for row_number in range(block_row, block_row + 3):
                for column_number in range(start_col, end_col + 1):
                    sheet.cell(row_number, column_number).border = border
        queue_start = 16
        sheet.cell(queue_start, 1, "Queue Name")
        sheet.cell(queue_start, 2, "Ready Jobs")
        sheet.cell(queue_start, 3, "Executing Jobs")
        for cell in sheet[queue_start][:3]:
            cell.fill = PatternFill("solid", fgColor="1F4E78")
            cell.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = border
        for row_index, row in enumerate(wm.get("wvs_queue_summary", []) or [], queue_start + 1):
            values = [row.get("queue_name", ""), row.get("ready_jobs", 0), row.get("executing_jobs", 0)]
            for column_index, value in enumerate(values, 1):
                cell = sheet.cell(row_index, column_index, value)
                cell.font = Font(name="Calibri", size=10, color="111827")
                cell.alignment = Alignment(horizontal="left" if column_index == 1 else "center", vertical="center")
                cell.border = border
        sheet.freeze_panes = "A2"
        for column in range(1, 13):
            sheet.column_dimensions[get_column_letter(column)].width = 14
        sheet.column_dimensions["A"].width = 24

    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        for sheet_name, rows in sheets:
            # Create the sheet through pandas so the existing writer lifecycle is preserved,
            # then populate it directly to prevent strings beginning with '=' becoming formulas.
            pd.DataFrame().to_excel(writer, sheet_name=sheet_name, index=False, header=False)
            sheet = writer.book[sheet_name]
            if sheet_name == "Dashboard":
                populate_dashboard(sheet)
                continue
            headers, prepared_rows = prepare_sheet(sheet_name, rows)
            for column_index, header in enumerate(headers, 1):
                cell = sheet.cell(1, column_index, header)
                cell.fill = PatternFill("solid", fgColor="1F4E78")
                cell.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                cell.border = border
            for row_index, prepared_row in enumerate(prepared_rows, 2):
                alternate_fill = PatternFill("solid", fgColor="F8FAFC" if row_index % 2 == 0 else "FFFFFF")
                for column_index, (value, url, _kind) in enumerate(prepared_row, 1):
                    cell = sheet.cell(row_index, column_index)
                    cell.value = literal_value(value)
                    if isinstance(cell.value, str) and cell.value.startswith("="):
                        cell.data_type = "s"
                    header = clean_header(headers[column_index - 1])
                    is_description = "description" in header or "subject" in header
                    cell.alignment = Alignment(
                        horizontal="left" if is_description else "center",
                        vertical="center",
                        wrap_text=is_description,
                    )
                    cell.font = link_font if url else body_font
                    cell.fill = alternate_fill
                    cell.border = border
                    if url:
                        cell.hyperlink = url
                    apply_workbook_badge(
                        cell,
                        workbook_badge_style(sheet_name, headers[column_index - 1], cell.value),
                    )
            sheet.freeze_panes = "B2" if sheet_name in {
                "Incident Register", "Azure Story Follow-Up", "Integration Failures",
                "Failed ESI", "Pending ESI", "ONR Cache",
            } else "A2"
            sheet.auto_filter.ref = sheet.dimensions
            sheet.sheet_view.showGridLines = False
            for column_index, cells in enumerate(sheet.iter_cols(), 1):
                header_text = clean_header(next(iter(cells)).value if cells else "")
                max_width = 48 if any(token in header_text for token in (
                    "description", "subject", "reason", "notes", "action"
                )) else 28
                width = min(max_width, max(12, max(len(str(cell.value or "")) for cell in cells) + 2))
                sheet.column_dimensions[get_column_letter(column_index)].width = width
            if sheet_name in {"Worker Statistics", "Authoring Applications"}:
                headers = {str(cell.value or "").casefold(): cell.column for cell in sheet[1]}
                percent_column = headers.get("failed_pct") or headers.get("failed_percent")
                if percent_column:
                    cap = float(data.get("worker_failure_cap", _worker_failure_cap()))
                    for row_index in range(2, sheet.max_row + 1):
                        if _failure_percent(sheet.cell(row_index, percent_column).value) >= cap:
                            for cell in sheet[row_index]:
                                cell.fill = PatternFill("solid", fgColor="FFC7CE")
                                cell.font = Font(name="Calibri", size=10, bold=True, color="9C0006")

            last_row = sheet.max_row
            header_columns = {clean_header(cell.value): cell.column for cell in sheet[1]}
            red_fill = PatternFill("solid", fgColor=_BADGE_COLORS["burgundy"][1].lstrip("#"))
            amber_fill = PatternFill("solid", fgColor=_BADGE_COLORS["amber"][1].lstrip("#"))
            if last_row >= 2 and sheet_name in {"Integration Failures", "Failed ESI"}:
                sheet.conditional_formatting.add(f"A2:{get_column_letter(sheet.max_column)}{last_row}", FormulaRule(formula=["ROW()>1"], fill=red_fill))
            if last_row >= 2 and sheet_name in {"Cadadmin Checkouts", "Pending ESI", "ONR Cache"}:
                sheet.conditional_formatting.add(f"A2:{get_column_letter(sheet.max_column)}{last_row}", FormulaRule(formula=["ROW()>1"], fill=amber_fill))
            if last_row >= 2 and sheet_name == "WVS Jobs":
                for key, color in (("ready_jobs", "green"), ("executing_jobs", "cyan")):
                    column = header_columns.get(key)
                    if column:
                        ref = f"{get_column_letter(column)}2:{get_column_letter(column)}{last_row}"
                        issue_fill = PatternFill("solid", fgColor=_BADGE_COLORS[color][1].lstrip("#"))
                        sheet.conditional_formatting.add(ref, CellIsRule(operator="greaterThan", formula=["0"], fill=issue_fill))
            if last_row >= 2 and sheet_name in {"Worker Statistics", "Authoring Applications"}:
                column = header_columns.get("failed_pct") or header_columns.get("failed_percent")
                if column:
                    letter = get_column_letter(column)
                    ref = f"A2:{get_column_letter(sheet.max_column)}{last_row}"
                    sheet.conditional_formatting.add(ref, FormulaRule(formula=[f'VALUE(SUBSTITUTE(${letter}2,"%",""))>0'], fill=red_fill))

        # Enforce the requested workbook-wide font without changing existing
        # size, emphasis, color or hyperlink styling.
        for workbook_sheet in writer.book.worksheets:
            for row in workbook_sheet.iter_rows():
                for cell in row:
                    if cell.value is not None:
                        font = copy(cell.font)
                        font.name = "Calibri"
                        cell.font = font
    return output_path
