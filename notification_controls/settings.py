"""Shared member subscriptions for the Admin Console and email jobs."""
import json
from datetime import datetime
from pathlib import Path
import re
import threading
import uuid

SETTINGS_PATH = Path(__file__).resolve().parents[1] / "data" / "notification_settings.json"
USER_PREFERENCES_PATH = Path(__file__).resolve().parents[1] / "data" / "notification_user_preferences.json"
DEFAULT_RECIPIENT = "keshavamurthy.hg@consultant.volvo.com"
NOTIFICATIONS = {
    "prod_access": "PROD access / IP changes", "command_summary": "Command Center monthly report card",
    "command_daily_digest": "Enhanced Command Center daily digest",
    "command_alert": "Command Center alerts", "windchill_alert": "Windchill alerts",
    "support_alert": "Support email alerts", "failure_alert": "PROD failure alerts",
}
# These keys remain accepted on read/write so installations and open browser
# tabs using the old matrix migrate cleanly, but they are no longer exposed or
# scheduled.  Their replacements are command_daily_digest and command_summary.
LEGACY_NOTIFICATIONS = {"daily_digest", "monthly_digest"}
MANDATORY_NOTIFICATIONS = {"prod_access"}
ALERT_RULE_LABELS = {
    "case_status_changes": "PTC / Azure status changes",
    "incident_sla_breach": "Incident SLA breach",
    "critical_incidents": "Priority 1 / 2 incidents",
    "aging_support_emails": "Aging support emails",
    "ready_jobs": "Ready WVS jobs",
    "executing_jobs": "Executing / stuck WVS jobs",
    "worker_failures": "Worker failure percentage",
    "cadadmin_checkouts": "Cadadmin checkouts",
    "esi_transactions": "Failed / pending ESI objects",
    "onr_gap": "ONR update gap",
    "prod_integration_failures": "PROD integration failures",
}
DIGEST_SECTIONS = {
    "incident_register": "Unified Incident Action Register",
    "support_emails": "Support Emails - Action Review",
    "azure_stories": "Azure User Stories Requiring Follow-Up",
    "integration_failures": "PROD Integration Failures",
    "wvs_jobs": "WVS Jobs",
    "worker_statistics": "Worker Statistics",
    "cadadmin": "Cadadmin Checked-Out Objects",
    "esi": "ESI Transactions",
    "onr": "ONR Master Document Cache",
}
DIGEST_SECTION_PERIODS = {"none", "morning", "evening", "both"}
DIGEST_MEMBER_PERIODS = ("morning", "evening")
MONTHLY_CHARTS = {
    "incidents": "Incidents",
    "ptc_cases": "PTC cases",
    "azure_bugs": "Azure bugs",
    "azure_stories": "Azure user stories",
    "integration_failures": "Int. failures (OPS + WM)",
}
MONTHLY_CHART_TYPES = {
    "bar": "Bar", "stacked_bar": "Stacked bar", "pie": "Pie",
    "3d_pie": "3-D pie", "doughnut": "Doughnut", "3d_doughnut": "3-D doughnut",
}

ALERT_DEFINITIONS = {
    "command_alert": {
        "module": "Command Center", "title": "Command Center critical limits",
        "description": "Alerts when operational tracker totals reach a configured limit.",
        "mode": "automatic", "enabled": True, "cooldown_minutes": 60,
        "criteria": {
            "critical_incidents": {"label": "Critical incidents", "operator": ">=", "value": 3, "unit": "items"},
            "open_incidents": {"label": "Open incidents", "operator": ">=", "value": 15, "unit": "items"},
            "azure_bugs": {"label": "Azure bugs", "operator": ">=", "value": 5, "unit": "items"},
            "ptc_cases": {"label": "PTC cases", "operator": ">=", "value": 3, "unit": "items"},
        },
    },
    "windchill_alert": {
        "module": "Windchill Monitoring", "title": "Windchill critical limits",
        "description": "Checks queue, checkout, stuck-job, and worker health after tracker refreshes.",
        "mode": "automatic", "enabled": True, "cooldown_minutes": 60,
        "criteria": {
            "cadadmin_checked_out": {"label": "Cadadmin checked out", "operator": ">", "value": 50, "unit": "items"},
            "ready_jobs": {"label": "Ready WVS jobs", "operator": ">", "value": 300, "unit": "items"},
            "worker_fail_pct": {"label": "Worker failure rate", "operator": ">=", "value": 50, "unit": "%"},
            "streak_runs": {"label": "Sustained / stuck", "operator": ">=", "value": 3, "unit": "runs"},
        },
    },
    "support_alert": {
        "module": "Command Center / Support Mail", "title": "Aging support emails",
        "description": "Lists Action Required or Waiting For messages older than the configured age.",
        "mode": "scheduled", "enabled": True, "schedule": {"frequency": "daily", "time": "08:00"},
        "criteria": {"min_age_days": {"label": "Minimum age", "operator": ">", "value": 1, "unit": "days"}},
    },
    "failure_alert": {
        "module": "Operations Center / Integration Failures", "title": "PROD integration failures",
        "description": "Alerts once per object per day for failures in the selected environment.",
        "mode": "scheduled", "enabled": True, "schedule": {"frequency": "daily", "time": "08:00"},
        "criteria": {"environment": {"label": "Environment", "operator": "=", "value": "PROD", "unit": ""}},
    },
    "command_summary": {
        "module": "Command Center", "title": "Monthly Report Card",
        "description": "Monthly incident, PTC case, Azure bug and Azure user-story tables, with count-based pivot charts for the remaining operational data.",
        "mode": "scheduled", "enabled": True,
        "schedule": {"frequency": "monthly", "day": 1, "time": "08:30"},
        "date_range": {"preset": "previous_month", "start": "", "end": ""},
        "criteria": {}, "sections": {key: True for key in MONTHLY_CHARTS},
        "chart_types": {key: "3d_doughnut" for key in MONTHLY_CHARTS},
        "chart_type_options": MONTHLY_CHART_TYPES,
        "section_labels": MONTHLY_CHARTS,
        "manual_action_label": "Run Monthly Report Now",
        "preview_action_label": "Preview HTML",
    },
    "command_daily_digest": {
        "module": "Command Center", "title": "Enhanced Daily Digest",
        "description": "Refreshes live OPS and Windchill trackers, applies the freshness gate, and sends the enhanced digest with one consolidated Excel workbook.",
        "mode": "scheduled", "enabled": True,
        "schedule": {
            "frequency": "twice_daily", "freshness_minutes": 60,
            "morning": {"enabled": True, "time": "08:00"},
            "evening": {"enabled": False, "time": "14:50"},
        }, "criteria": {}, "show_outlook_switch_animation": True,
        "sections": {key: "both" for key in DIGEST_SECTIONS},
        "section_labels": DIGEST_SECTIONS,
        "manual_action_label": "Run Daily Digest Now",
        "preview_action_label": "Preview HTML",
    },
}
_lock = threading.Lock()


def _copy_defaults():
    return json.loads(json.dumps(ALERT_DEFINITIONS))


def validate_alerts(alerts):
    if not isinstance(alerts, dict):
        raise ValueError("Alerts must contain only registered alert types.")
    alerts = {key: value for key, value in alerts.items() if key not in LEGACY_NOTIFICATIONS}
    if set(alerts) - set(ALERT_DEFINITIONS):
        raise ValueError("Alerts must contain only registered alert types.")
    result = _copy_defaults()
    for key, supplied in alerts.items():
        if not isinstance(supplied, dict) or type(supplied.get("enabled")) is not bool:
            raise ValueError(f"{key}: enabled must be true or false.")
        target, definition = result[key], ALERT_DEFINITIONS[key]
        target["enabled"] = supplied["enabled"]
        if definition["mode"] == "automatic":
            try:
                cooldown = int(supplied.get("cooldown_minutes", definition["cooldown_minutes"]))
            except (TypeError, ValueError):
                raise ValueError(f"{key}: cooldown must be a whole number.")
            if not 1 <= cooldown <= 10080:
                raise ValueError(f"{key}: cooldown must be between 1 and 10080 minutes.")
            target["cooldown_minutes"] = cooldown
        if definition["mode"] == "scheduled":
            # A notification may have changed from manual to scheduled (the
            # Command Center summary became the monthly report card).  Migrate
            # older saved records by adopting the new default schedule.
            schedule = supplied.get("schedule") or definition["schedule"]
            if definition["schedule"]["frequency"] == "twice_daily":
                try:
                    freshness = int(schedule.get("freshness_minutes", definition["schedule"]["freshness_minutes"]))
                except (TypeError, ValueError):
                    raise ValueError(f"{key}: freshness gap must be a whole number.")
                if not 1 <= freshness <= 1440:
                    raise ValueError(f"{key}: freshness gap must be between 1 and 1440 minutes.")
                target["schedule"]["freshness_minutes"] = freshness
                for slot in ("morning", "evening"):
                    supplied_slot = schedule.get(slot)
                    # Migrate the previous single daily time into the morning
                    # slot so an existing saved time remains visible and active.
                    if supplied_slot is None and slot == "morning" and schedule.get("time"):
                        supplied_slot = {"enabled": True, "time": schedule["time"]}
                    supplied_slot = supplied_slot or definition["schedule"][slot]
                    if type(supplied_slot.get("enabled")) is not bool:
                        raise ValueError(f"{key}: {slot} enabled must be true or false.")
                    time_value = str(supplied_slot.get("time", ""))
                    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", time_value):
                        raise ValueError(f"{key}: enter a valid {slot} schedule time.")
                    target["schedule"][slot] = {"enabled": supplied_slot["enabled"], "time": time_value}
            else:
                time_value = str(schedule.get("time", ""))
                if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", time_value):
                    raise ValueError(f"{key}: enter a valid 24-hour schedule time.")
                target["schedule"]["time"] = time_value
            if definition["schedule"]["frequency"] == "monthly":
                try:
                    day = int(schedule.get("day", 1))
                except (TypeError, ValueError):
                    raise ValueError(f"{key}: monthly day must be a whole number.")
                if not 1 <= day <= 28:
                    raise ValueError(f"{key}: monthly day must be between 1 and 28.")
                target["schedule"]["day"] = day
        criteria = supplied.get("criteria") or {}
        if set(criteria) - set(definition["criteria"]):
            raise ValueError(f"{key}: unknown criterion.")
        for criterion, supplied_rule in criteria.items():
            rule = target["criteria"][criterion]
            value = supplied_rule.get("value") if isinstance(supplied_rule, dict) else supplied_rule
            if isinstance(rule["value"], str):
                value = str(value).strip().upper()
                if not value or len(value) > 30:
                    raise ValueError(f"{key}.{criterion}: enter a valid value.")
            else:
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    raise ValueError(f"{key}.{criterion}: limit must be numeric.")
                if value < 0 or value > 100000:
                    raise ValueError(f"{key}.{criterion}: limit is outside the allowed range.")
                if float(value).is_integer():
                    value = int(value)
            rule["value"] = value
        if key in ("command_daily_digest", "command_summary"):
            if key == "command_daily_digest":
                show_switch = supplied.get(
                    "show_outlook_switch_animation",
                    definition["show_outlook_switch_animation"],
                )
                if type(show_switch) is not bool:
                    raise ValueError(
                        "command_daily_digest: Outlook switch animation must be true or false."
                    )
                target["show_outlook_switch_animation"] = show_switch
            available_sections = DIGEST_SECTIONS if key == "command_daily_digest" else MONTHLY_CHARTS
            supplied_sections = dict(supplied.get("sections") or definition["sections"])
            if key == "command_daily_digest":
                legacy_wvs = supplied_sections.pop("wvs_workers", None)
                if legacy_wvs is not None:
                    supplied_sections.setdefault("wvs_jobs", legacy_wvs)
                    supplied_sections.setdefault("worker_statistics", legacy_wvs)
            if not isinstance(supplied_sections, dict) or set(supplied_sections) - set(available_sections):
                raise ValueError(f"{key}: unknown report section.")
            for section_key in available_sections:
                enabled = supplied_sections.get(section_key, True)
                if key == "command_daily_digest":
                    # Boolean values are the former checkbox format. Preserve
                    # checked as both digests and unchecked as neither.
                    if type(enabled) is bool:
                        enabled = "both" if enabled else "none"
                    if enabled not in DIGEST_SECTION_PERIODS:
                        raise ValueError(
                            f"{key}: {section_key} must be none, morning, evening, or both."
                        )
                elif type(enabled) is not bool:
                    raise ValueError(f"{key}: {section_key} must be true or false.")
                target["sections"][section_key] = enabled
        if key == "command_summary":
            supplied_chart_types = supplied.get("chart_types") or definition["chart_types"]
            if not isinstance(supplied_chart_types, dict) or set(supplied_chart_types) - set(MONTHLY_CHARTS):
                raise ValueError("command_summary: unknown chart type tracker.")
            for chart_key in MONTHLY_CHARTS:
                chart_type = str(supplied_chart_types.get(chart_key) or "3d_doughnut")
                if chart_type not in MONTHLY_CHART_TYPES:
                    raise ValueError(f"command_summary: invalid chart type for {chart_key}.")
                target["chart_types"][chart_key] = chart_type
            supplied_range = supplied.get("date_range") or definition["date_range"]
            if not isinstance(supplied_range, dict):
                raise ValueError("command_summary: date range must be an object.")
            preset = str(supplied_range.get("preset") or "")
            allowed_presets = {"last_7_days", "last_30_days", "last_90_days", "this_month", "previous_month", "custom"}
            if preset not in allowed_presets:
                raise ValueError("command_summary: unknown date-range preset.")
            start = str(supplied_range.get("start") or "")
            end = str(supplied_range.get("end") or "")
            if preset == "custom":
                try:
                    start_date = datetime.strptime(start, "%Y-%m-%d").date()
                    end_date = datetime.strptime(end, "%Y-%m-%d").date()
                except ValueError:
                    raise ValueError("command_summary: choose valid custom start and end dates.")
                if start_date > end_date:
                    raise ValueError("command_summary: custom start date must not be after the end date.")
                if (end_date - start_date).days > 365:
                    raise ValueError("command_summary: custom range cannot exceed 366 days.")
            target["date_range"] = {"preset": preset, "start": start, "end": end}
    return result


def validate_members(members):
    if not isinstance(members, list) or len(members) > 250:
        raise ValueError("Provide a list of up to 250 members.")
    result, seen = [], set()
    for member in members:
        if not isinstance(member, dict):
            raise ValueError("Invalid member.")
        email = member.get("email", "")
        if not isinstance(email, str) or not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,}", email.strip()) or len(email) > 254:
            raise ValueError("Enter a valid individual email address for every member.")
        email = email.strip().lower()
        if email in seen:
            raise ValueError(f"Duplicate email address: {email}")
        seen.add(email)
        choices = member.get("notifications")
        if not isinstance(choices, dict):
            raise ValueError("Notification selections must be true or false.")
        legacy_choices = dict(choices)
        choices = {key: value for key, value in choices.items() if key not in LEGACY_NOTIFICATIONS}
        if set(choices) - set(NOTIFICATIONS) or any(type(value) is not bool for value in choices.values()):
            raise ValueError("Notification selections must be true or false.")
        normalized = {}
        for key in NOTIFICATIONS:
            if key == "command_daily_digest" and key not in choices:
                normalized[key] = legacy_choices.get("daily_digest", False)
            elif key == "command_summary" and key not in choices:
                normalized[key] = legacy_choices.get("monthly_digest", False)
            else:
                normalized[key] = choices.get(key, False)
        alert_rules = member.get("alert_rules", {})
        if not isinstance(alert_rules, dict) or set(alert_rules) - set(ALERT_RULE_LABELS):
            raise ValueError("Individual alert selections are invalid.")
        if any(type(value) is not bool for value in alert_rules.values()):
            raise ValueError("Individual alert selections must be true or false.")
        supplied_digest_periods = member.get("digest_periods")
        if supplied_digest_periods is None:
            # Existing recipients selected the digest as one notification.
            # Preserve that intent by subscribing them to both daily slots.
            supplied_digest_periods = {
                period: normalized["command_daily_digest"]
                for period in DIGEST_MEMBER_PERIODS
            }
        if (not isinstance(supplied_digest_periods, dict)
                or set(supplied_digest_periods) - set(DIGEST_MEMBER_PERIODS)
                or any(type(value) is not bool for value in supplied_digest_periods.values())):
            raise ValueError("Daily digest selections must be true or false for morning and evening.")
        digest_periods = {
            period: supplied_digest_periods.get(period, False)
            for period in DIGEST_MEMBER_PERIODS
        }
        # The matrix checkbox is the broad daily-digest subscription. Keep it
        # in sync with the more precise choices edited in the member dialog.
        normalized["command_daily_digest"] = any(digest_periods.values())
        result.append({
            "email": email,
            "notifications": normalized,
            "alert_rules": {key: alert_rules.get(key, True) for key in ALERT_RULE_LABELS},
            "digest_periods": digest_periods,
        })
    return result


def load_settings():
    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        return {"members": validate_members(data["members"]),
                "alerts": validate_alerts(data.get("alerts", _copy_defaults()))}
    except FileNotFoundError:
        return {"members": [{"email": DEFAULT_RECIPIENT, "notifications": {key: True for key in NOTIFICATIONS},
                              "alert_rules": {key: True for key in ALERT_RULE_LABELS},
                              "digest_periods": {period: True for period in DIGEST_MEMBER_PERIODS}}],
                "alerts": _copy_defaults()}


def save_settings(members, alerts=None):
    current = load_settings()
    data = {"members": validate_members(members),
            "alerts": validate_alerts(current["alerts"] if alerts is None else alerts)}
    with _lock:
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        temporary = SETTINGS_PATH.with_suffix(f".{uuid.uuid4().hex}.tmp")
        try:
            temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
            temporary.replace(SETTINGS_PATH)
        finally:
            temporary.unlink(missing_ok=True)
    return data


def recipients_for(notification, rule=None, digest_period=None):
    settings = load_settings()
    return [member["email"] for member in settings["members"]
            if member["notifications"].get(notification, False)
            and (not rule or member["alert_rules"].get(rule, True))
            and (notification != "command_daily_digest" or not digest_period
                 or member["digest_periods"].get(digest_period, False))]


def alert_settings(notification):
    return load_settings()["alerts"].get(notification)


def load_user_preferences():
    try:
        data = json.loads(USER_PREFERENCES_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def user_subscription(username):
    preference = load_user_preferences().get(username) or {}
    email = str(preference.get("email") or "").strip().lower()
    registered = {member["email"] for member in load_settings()["members"]}
    member = next((member for member in load_settings()["members"] if member["email"] == email), None)
    return {
        "email": email,
        "registered": member is not None,
        "notifications": dict(member["notifications"]) if member else {
            key: key in MANDATORY_NOTIFICATIONS for key in NOTIFICATIONS
        },
        "notification_labels": NOTIFICATIONS,
        "mandatory_notifications": sorted(MANDATORY_NOTIFICATIONS),
        "updated_at": preference.get("updated_at"),
    }


def save_user_subscription(username, email, notifications):
    email = str(email or "").strip().lower()
    settings = load_settings()
    member = next((member for member in settings["members"] if member["email"] == email), None)
    if member is None:
        raise ValueError("This email ID is not registered for notifications. Ask an admin to add it first.")
    if not isinstance(notifications, dict) or set(notifications) != set(NOTIFICATIONS):
        raise ValueError("Submit a preference for every notification.")
    if any(type(value) is not bool for value in notifications.values()):
        raise ValueError("Notification preferences must be true or false.")
    preferences = load_user_preferences()
    # One registered address may only be controlled by one signed-in account.
    owner = next((name for name, value in preferences.items()
                  if name != username and value.get("email") == email), None)
    if owner:
        raise ValueError("This email ID is already linked to another account.")
    preferences[username] = {
        "email": email,
        "updated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    with _lock:
        USER_PREFERENCES_PATH.parent.mkdir(parents=True, exist_ok=True)
        temporary = USER_PREFERENCES_PATH.with_suffix(f".{uuid.uuid4().hex}.tmp")
        try:
            temporary.write_text(json.dumps(preferences, indent=2), encoding="utf-8")
            temporary.replace(USER_PREFERENCES_PATH)
        finally:
            temporary.unlink(missing_ok=True)
    # PROD access remains protected from accidental self-service changes, but
    # an administrator may deliberately enable or disable it in the matrix.
    member["notifications"] = {
        key: member["notifications"][key] if key in MANDATORY_NOTIFICATIONS else notifications[key]
        for key in NOTIFICATIONS
    }
    member["digest_periods"] = {
        period: member["notifications"]["command_daily_digest"]
        for period in DIGEST_MEMBER_PERIODS
    }
    save_settings(settings["members"], settings["alerts"])
    return user_subscription(username)
