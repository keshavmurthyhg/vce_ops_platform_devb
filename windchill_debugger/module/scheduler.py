"""
windchill_debugger/module/scheduler.py

Background scheduler for periodic PTC Windchill Help Center corpus
refreshes. Mirrors dcn_analytics/module/logic/dcn_scheduler.py's shape:
idempotent start_scheduler(), a daemon thread, a 60s tick loop, and trigger
config read fresh from preferences on every tick (so edits take effect
without a server restart).

Auto-refresh is opt-in — automation.master_enabled defaults to False in
version_registry.DEFAULTS, since this hits an external, third-party site
unattended. The manual "Refresh corpus" action in
windchill_debugger_routes.py always works regardless of this setting.
"""

import threading
import time
from datetime import datetime, timezone

from common.utils.preferences import load_preferences, save_preferences
from common.logger import setup_logger
from windchill_debugger.module.version_registry import MODULE_KEY, DEFAULTS
from common.utils.site_status import automations_allowed

log = setup_logger("windchill_debugger")

_scheduler_started = False
_scheduler_lock = threading.Lock()


def _run_refresh_safe():
    from windchill_debugger.module.scraper import scrape_all, is_refresh_running
    if is_refresh_running():
        log.info("[scheduler] Skipping scheduled refresh — a refresh is already running.")
        return
    log.info("[scheduler] Triggering scheduled corpus refresh")
    try:
        results = scrape_all()
        log.info(f"[scheduler] Scheduled refresh finished: {results}")
    except Exception as e:
        log.error(f"[scheduler] Scheduled refresh raised an exception: {e}", exc_info=True)


def _check_and_run():
    if not automations_allowed():
        log.info("[scheduler] maintenance window active - automation paused.")
        return
    prefs = load_preferences(MODULE_KEY, DEFAULTS)
    automation = prefs.get("automation", {})
    if not automation.get("master_enabled", False):
        return

    now = datetime.now(timezone.utc)
    month_str = now.strftime("%Y-%m")
    trigger_day = int(automation.get("trigger_day") or 1)
    trigger_hour = int(automation.get("trigger_hour") or 3)

    if (now.day == trigger_day and now.hour == trigger_hour
            and automation.get("last_run_month") != month_str):
        log.info(f"[scheduler] Monthly refresh trigger matched (day={trigger_day}, hour={trigger_hour} UTC) — running now.")
        _run_refresh_safe()
        save_preferences(MODULE_KEY, {"automation": {"last_run_month": month_str}})


def _tick_loop():
    while True:
        try:
            _check_and_run()
        except Exception as e:
            log.error(f"Tick error: {e}", exc_info=True)
        time.sleep(60)


def start_scheduler():
    """Idempotent — safe to call from every entrypoint that registers the
    windchill_debugger blueprint (root app.py, standalone
    windchill_debugger/app.py)."""
    global _scheduler_started
    with _scheduler_lock:
        if _scheduler_started:
            return
        _scheduler_started = True
        thread = threading.Thread(target=_tick_loop, name="windchill-debugger-scheduler", daemon=True)
        thread.start()
        log.info("Background scheduler started (checks every 60s; monthly corpus refresh, "
                 "opt-in via automation.master_enabled in preferences — off by default).")
