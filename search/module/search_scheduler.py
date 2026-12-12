"""Backend scheduling and event triggers for the materialized Search index."""

import threading
import time
from datetime import datetime, timedelta, timezone

from common.logger import setup_logger
from common.utils.preferences import load_preferences, save_preferences
from common.utils.site_status import automations_allowed
from search.module.data_loader import schedule_unified_index_refresh


log = setup_logger("search")

SEARCH_AUTOMATION_DEFAULTS = {
    "automation": {
        "master_enabled": True,
        "order": ["unified_index"],
        "trackers": {
            "unified_index": {
                "enabled": True,
                "interval_minutes": 60,
                "start_time_ist": "00:00",
                "paused_until": None,
            }
        },
    }
}

_started = False
_start_lock = threading.Lock()


def _enabled():
    prefs = load_preferences("search", SEARCH_AUTOMATION_DEFAULTS)
    automation = prefs.get("automation", {})
    tracker = automation.get("trackers", {}).get("unified_index", {})
    return automation.get("master_enabled", True) and tracker.get("enabled", True)


def request_unified_index_refresh(trigger="backend"):
    """Queue a deduplicated rebuild after a scraper or scheduler event."""
    if not automations_allowed() or not _enabled():
        return False
    schedule_unified_index_refresh()
    save_preferences("search_scheduler", {
        "last_run": datetime.now(timezone.utc).isoformat(),
        "last_trigger": trigger,
    })
    log.info("Unified Search refresh queued (%s)", trigger)
    return True


def _fallback_due(now=None):
    prefs = load_preferences("search", SEARCH_AUTOMATION_DEFAULTS)
    tracker = prefs.get("automation", {}).get("trackers", {}).get("unified_index", {})
    interval = max(1, int(tracker.get("interval_minutes") or 60))
    current = (now or datetime.now(timezone.utc)).astimezone(
        timezone(timedelta(hours=5, minutes=30))
    )
    try:
        start_hour, start_minute = map(int, tracker.get("start_time_ist", "00:00").split(":"))
        anchor = start_hour * 60 + start_minute
    except (AttributeError, TypeError, ValueError):
        anchor = 0
    current_minute = current.hour * 60 + current.minute
    if (current_minute - anchor) % interval:
        return False

    last_run = load_preferences("search_scheduler", {}).get("last_run")
    if not last_run:
        return True
    try:
        previous = datetime.fromisoformat(last_run.replace("Z", "+00:00")).astimezone(current.tzinfo)
        return (previous.year, previous.month, previous.day, previous.hour, previous.minute) != (
            current.year, current.month, current.day, current.hour, current.minute
        )
    except (TypeError, ValueError):
        return True


def _loop():
    # Check once at startup so a server restart does not wait a full interval.
    while True:
        try:
            if _enabled() and _fallback_due():
                request_unified_index_refresh("scheduled-fallback")
        except Exception:
            log.exception("Unified Search fallback scheduler failed")
        time.sleep(60)


def start_search_scheduler():
    """Start the idempotent Search fallback scheduler."""
    global _started
    with _start_lock:
        if _started:
            return
        _started = True
        threading.Thread(target=_loop, name="search-scheduler", daemon=True).start()
        log.info("Unified Search backend scheduler started")
