"""Validated admin preferences for ServiceNow attachment collection and delivery."""
from copy import deepcopy

from common.utils.preferences import load_preferences, save_preferences

PREFERENCE_KEY = "servicenow_attachments"

DEFAULTS = {
    "enabled": True,
    "collection": {
        "manual_runs_enabled": True,
        "skip_previously_processed": True,
        "record_no_attachments": True,
        "max_incidents_per_run": 2500,
    },
    "timers": {
        "inter_incident_delay_seconds": 0.5,
        "incident_render_timeout_seconds": 15,
        "control_timeout_seconds": 5,
        "download_timeout_seconds": 180,
        "automation_lock_timeout_seconds": 30,
    },
    "downloads": {
        "raw_archive_enabled": True,
        "evidence_package_enabled": True,
        "rca_package_enabled": True,
        "bulk_package_enabled": True,
        "converter_package_enabled": True,
    },
}

LIMITS = {
    "max_incidents_per_run": (1, 10000, int),
    "inter_incident_delay_seconds": (0, 60, float),
    "incident_render_timeout_seconds": (5, 180, int),
    "control_timeout_seconds": (1, 120, int),
    "download_timeout_seconds": (30, 1800, int),
    "automation_lock_timeout_seconds": (5, 600, int),
}


def get_attachment_preferences():
    return load_preferences(PREFERENCE_KEY, deepcopy(DEFAULTS))


def update_attachment_preferences(data):
    source = data if isinstance(data, dict) else {}
    cleaned = deepcopy(DEFAULTS)
    cleaned["enabled"] = bool(source.get("enabled", DEFAULTS["enabled"]))
    for group in ("collection", "downloads"):
        supplied = source.get(group, {}) if isinstance(source.get(group), dict) else {}
        for key, default in DEFAULTS[group].items():
            if key in LIMITS:
                minimum, maximum, converter = LIMITS[key]
                try:
                    value = converter(supplied.get(key, default))
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"{key} must be a number") from exc
                if not minimum <= value <= maximum:
                    raise ValueError(f"{key} must be between {minimum} and {maximum}")
                cleaned[group][key] = value
            else:
                cleaned[group][key] = bool(supplied.get(key, default))
    supplied_timers = source.get("timers", {}) if isinstance(source.get("timers"), dict) else {}
    for key, default in DEFAULTS["timers"].items():
        minimum, maximum, converter = LIMITS[key]
        try:
            value = converter(supplied_timers.get(key, default))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{key} must be a number") from exc
        if not minimum <= value <= maximum:
            raise ValueError(f"{key} must be between {minimum} and {maximum}")
        cleaned["timers"][key] = value
    return save_preferences(PREFERENCE_KEY, cleaned)


def attachment_feature_enabled(preferences=None):
    return bool((preferences or get_attachment_preferences()).get("enabled", True))


def attachment_download_enabled(kind, preferences=None):
    preferences = preferences or get_attachment_preferences()
    return attachment_feature_enabled(preferences) and bool(
        preferences.get("downloads", {}).get(kind, True)
    )
