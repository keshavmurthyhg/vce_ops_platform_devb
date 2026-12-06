"""
common/utils/site_status.py
=============================
App-wide availability switch — lets an admin take the whole platform out of
service for ordinary users (Admin -> Manage Users -> Process Monitor -> Site
Status) without stopping the server process itself. While status is
"offline" or "maintenance", common/access_control.py shows every non-admin
visitor a friendly down/maintenance page instead of the app; admins keep
full access (including this control) so they can flip it back to "online".
Backed by a single JSON file, same load/save pattern as auth_settings.py.
"""

import json
import os
import threading
from datetime import datetime, timezone

SITE_STATUS_PATH = "data/site_status.json"
SITE_STATUS_HISTORY_PATH = "data/site_status_history.json"

# "online"      — normal operation.
# "offline"     — application down message, e.g. unplanned outage.
# "maintenance" — scheduled maintenance message.
VALID_STATUSES = ("online", "offline", "maintenance")

DEFAULT_MESSAGES = {
    "offline": "The application is temporarily unavailable. Please check back shortly.",
    "maintenance": "This application is undergoing scheduled maintenance. Please check back shortly.",
}

_status_lock = threading.RLock()


def _defaults():
    return {
        "status": "online", "message": "", "updated_at": None,
        "updated_by": None, "maintenance_end_at": None,
        "maintenance_timezone": None,
    }


def _parse_timestamp(value):
    if not value:
        return None
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Maintenance end time must include a timezone.")
    return parsed.astimezone(timezone.utc)


def _write_json(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary_path = f"{path}.tmp"
    with open(temporary_path, "w", encoding="utf-8") as f:
        json.dump(value, f, indent=2)
    os.replace(temporary_path, path)


def load_site_status_history(limit=None):
    with _status_lock:
        try:
            with open(SITE_STATUS_HISTORY_PATH, "r", encoding="utf-8") as f:
                history = json.load(f)
            if not isinstance(history, list):
                return []
        except (OSError, ValueError):
            return []
        ordered = list(reversed(history))
        return ordered[:limit] if limit else ordered


def _update_maintenance_history(entry, previous_status):
    try:
        with open(SITE_STATUS_HISTORY_PATH, "r", encoding="utf-8") as f:
            history = json.load(f)
        if not isinstance(history, list):
            history = []
    except (OSError, ValueError):
        history = []

    now = entry["updated_at"]
    if previous_status == "maintenance":
        for window in reversed(history):
            if not window.get("ended_at"):
                window["ended_at"] = now
                window["ended_by"] = entry.get("updated_by")
                window["outcome"] = (
                    "completed" if entry.get("updated_by") == "maintenance scheduler"
                    else "ended manually"
                )
                break
    if entry["status"] == "maintenance":
        history.append({
            "started_at": now,
            "planned_end_at": entry.get("maintenance_end_at"),
            "timezone": entry.get("maintenance_timezone"),
            "message": entry.get("message", ""),
            "created_by": entry.get("updated_by"),
            "ended_at": None,
            "ended_by": None,
            "outcome": "active",
        })
    _write_json(SITE_STATUS_HISTORY_PATH, history)


def load_site_status():
    """Returns {status, message, updated_at, updated_by}. Defaults to online
    if the file doesn't exist yet or is unreadable."""
    defaults = _defaults()
    with _status_lock:
        if not os.path.exists(SITE_STATUS_PATH):
            return defaults
        try:
            with open(SITE_STATUS_PATH, "r", encoding="utf-8") as f:
                saved = json.load(f)
            merged = {**defaults, **saved}
            if merged.get("status") not in VALID_STATUSES:
                merged["status"] = "online"
            end_at = _parse_timestamp(merged.get("maintenance_end_at"))
            if (merged["status"] == "maintenance" and end_at
                    and end_at <= datetime.now(timezone.utc)):
                return save_site_status("online", updated_by="maintenance scheduler")
            return merged
        except Exception:
            return defaults


def save_site_status(status, message="", updated_by=None, maintenance_end_at=None,
                     maintenance_timezone=None):
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid status '{status}'. Must be one of {VALID_STATUSES}.")

    if status == "maintenance":
        end_at = _parse_timestamp(maintenance_end_at)
        if end_at is None:
            raise ValueError("A maintenance end date and time is required.")
        if end_at <= datetime.now(timezone.utc):
            raise ValueError("Maintenance end date and time must be in the future.")
        maintenance_end_at = end_at.isoformat(timespec="seconds")
    else:
        maintenance_end_at = None
        maintenance_timezone = None

    with _status_lock:
        try:
            with open(SITE_STATUS_PATH, "r", encoding="utf-8") as f:
                previous_status = json.load(f).get("status")
        except (OSError, ValueError, AttributeError):
            previous_status = "online"

    entry = {
        "status": status,
        "message": (message or "").strip(),
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "updated_by": updated_by,
        "maintenance_end_at": maintenance_end_at,
        "maintenance_timezone": maintenance_timezone,
    }
    with _status_lock:
        _write_json(SITE_STATUS_PATH, entry)
        if previous_status == "maintenance" or status == "maintenance":
            _update_maintenance_history(entry, previous_status)
    return entry


def is_site_up():
    return load_site_status()["status"] == "online"


def automations_allowed():
    """Scheduled automation pauses during maintenance without altering its settings."""
    return load_site_status()["status"] != "maintenance"
