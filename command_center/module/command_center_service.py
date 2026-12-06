from datetime import datetime, timedelta

import pandas as pd

from common.utils.parsers import parse_mixed_date
from command_center.module.unified_queue_service import (
    CC_DEFAULTS,
    deduplicate_support_mails_daily,
    get_cc_preferences,
    get_unified_queue,
)


def safe_count(data):
    """Return the size of common loader outputs without raising."""
    if data is None:
        return 0
    try:
        return len(data)
    except Exception:
        return 0


def extract_records(data):
    """Normalize data from the loader output shapes used by older callers."""
    if data is None:
        return []
    if isinstance(data, tuple):
        return data[0] if data else []
    if isinstance(data, dict):
        return list(data.values())
    return data


def get_critical_incident_count(incidents):
    critical = {"1", "critical", "high", "sev1", "p1"}
    return sum(
        str(
            item.get("Priority")
            or item.get("priority")
            or item.get("Impact")
            or ""
        ).strip().casefold() in critical
        for item in incidents
    )


def _is_active_tracker_row(row, resolved_states=None):
    """Use the same default closed-state vocabulary as the queue UI."""
    status = str(row.get("status", "")).strip().casefold()
    if resolved_states is None:
        preferences = get_cc_preferences()
        resolved_states = {
            str(value).strip().casefold()
            for value in preferences.get(
                "resolved_states", CC_DEFAULTS["resolved_states"]
            )
        }
    return status not in resolved_states


def _is_critical(row):
    priority = str(row.get("priority", "")).strip().casefold()
    return priority in {"1", "critical", "high", "sev1", "p1"}


def _is_within_days(row, days):
    created = parse_mixed_date(row.get("created", ""))
    if created is None or pd.isna(created):
        return False
    cutoff = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days)
    return created.to_pydatetime().replace(tzinfo=None) >= cutoff


def get_command_center_summary(rows=None):
    """Build KPI counts from the exact rows rendered by the Work Queue."""
    if rows is None:
        try:
            rows = deduplicate_support_mails_daily(
                get_unified_queue(include_all_history=True)
            )
        except Exception as ex:
            print(f"Command Center queue load failed: {ex}")
            rows = []

    preferences = get_cc_preferences()
    ranges = preferences.get("dashboard_data_ranges", {})
    resolved_states = {
        str(value).strip().casefold()
        for value in preferences.get(
            "resolved_states", CC_DEFAULTS["resolved_states"]
        )
    }
    def in_tracker_range(row, tracker):
        value = ranges.get(tracker, {})
        default_days = 7 if tracker == "failure" else 0
        days = int(value.get("kpi_days", 0) or 0) if value.get("mode") == "manual" else default_days
        return days <= 0 or _is_within_days(row, days)

    active_incidents = [
        row for row in rows
        if row.get("source") == "SNOW"
        and row.get("type") == "Incident"
        and _is_active_tracker_row(row, resolved_states)
        and in_tracker_range(row, "incident")
    ]
    active_bugs = [
        row for row in rows
        if row.get("source") == "ADO"
        and row.get("type") == "Bug"
        and _is_active_tracker_row(row, resolved_states)
        and in_tracker_range(row, "azure_bug")
    ]
    active_stories = [
        row for row in rows
        if row.get("source") == "ADO"
        and row.get("type") == "User Story"
        and _is_active_tracker_row(row, resolved_states)
        and in_tracker_range(row, "user_story")
    ]
    active_ptc = [
        row for row in rows
        if row.get("source") == "PTC"
        and row.get("type") == "Case"
        and _is_active_tracker_row(row, resolved_states)
        and in_tracker_range(row, "ptc")
    ]

    return {
        "open_incidents": len(active_incidents),
        "critical_incidents": sum(_is_critical(row) for row in active_incidents),
        "azure_bugs": len(active_bugs),
        "user_stories": len(active_stories),
        "support_emails": sum(
            row.get("source") == "Outlook"
            and "action required" in str(row.get("status", "")).casefold()
            and in_tracker_range(row, "support")
            for row in rows
        ),
        "integration_failures": sum(
            row.get("source") == "Windchill"
            and row.get("type") == "Integration Failure"
            and in_tracker_range(row, "failure")
            for row in rows
        ),
        "ptc_cases": len(active_ptc),
    }
