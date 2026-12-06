"""
dcn_scheduler.py

Server-side background scheduler for the DCN Analytics saved-search
automation. Runs inside the long-lived Flask process (not client-side JS,
unlike WM's per-tracker setTimeout loop) so scheduled triggers fire even if
nobody has the dashboard open.

Jobs:
  - "yesterday"   (DCN_Yesterday saved search)   — every weekday, at the
                                                     job's configured
                                                     trigger_hour IST
                                                     (default 16:00 / 4 PM)
  - "full_range"  (DCN_25Aug2023-30Aug2027)       — once a month on the job's
                                                     configured trigger_day
                                                     (default 1), at its
                                                     trigger_hour IST (default
                                                     16:00 / 4 PM)
  - "today"       (DCN_Today saved search)        — on demand only, never
                                                     scheduled (see routes)

Both trigger_hour (0-23) and, for full_range, trigger_day (1-28) are
user-editable from Settings & Preferences → Automation — see
`renderDcnPreferencesUI()` in dcn_analytics.js. They're stored per job in
preferences (module key "dcn") and read fresh on every scheduler tick, so
edits take effect on the next 60s tick without a server restart.
"""
import threading
import time
from datetime import datetime, timedelta, timezone

from common.utils.preferences import load_preferences, save_preferences
from common.logger import setup_logger

log = setup_logger("dcn_analytics")

IST = timezone(timedelta(hours=5, minutes=30))
DEFAULT_TRIGGER_HOUR_IST = 16  # 4 PM — fallback when a job has no trigger_hour saved yet
DEFAULT_TRIGGER_DAY = 1        # fallback when full_range has no trigger_day saved yet

DCN_DEFAULTS = {
    "automation": {
        "master_enabled": True,
        "jobs": {
            "yesterday": {
                "enabled": True,
                "trigger_hour": DEFAULT_TRIGGER_HOUR_IST,
                "trigger_minute": 0,
                "last_run_date": None,
                "last_attempt_date": None,
                "saved_search_name": "DCN_Yesterday",
            },
            "full_range": {
                "enabled": True,
                "trigger_hour": DEFAULT_TRIGGER_HOUR_IST,
                "trigger_minute": 0,
                "trigger_day": DEFAULT_TRIGGER_DAY,
                "last_run_month": None,
                "last_attempt_month": None,
                "saved_search_name": "DCN_25Aug2023-30Sep2027",
            },
            "today": {
                "saved_search_name": "DCN_Today",
            },
        },
    },
    "custom_filters": []
}

_scheduler_started = False
_scheduler_lock = threading.Lock()


def _run_job_safe(job_key, *, date_from=None, date_to=None):
    from dcn_analytics.module.logic.dcn_failed_dates_scraper import (
        collect_failed_dates_data, recheck_large_daily_gap,
    )
    from dcn_analytics.module.logic.dcn_saved_search_scraper import run_dcn_saved_search
    from common.automation_health import finish_run, start_run
    health_run = start_run(f"DCN Analytics - {job_key}", trigger="scheduled", details={"job": job_key})
    try:
        log.info(f"Triggering scheduled job: {job_key}")
        result = (
            collect_failed_dates_data(date_from, date_to)
            if job_key == "catchup"
            else run_dcn_saved_search(job_key)
        )
        if job_key == "yesterday" and isinstance(result, dict) and result.get("success"):
            recovery = recheck_large_daily_gap()
            if not recovery.get("success"):
                result = recovery
            elif not recovery.get("skipped"):
                result = {
                    **recovery,
                    "message": f"Daily collection succeeded; large-gap recheck: {recovery.get('message')}",
                }
        if not isinstance(result, dict) or not result.get("success", False):
            message = result.get("message") if isinstance(result, dict) else result
            log.error(f"Job '{job_key}' failed: {message}")
            finish_run(
                health_run, success=False, message=message, email_expected=False,
                alert_immediately=True,
            )
            return False
        log.info(f"Job '{job_key}' finished: {result.get('message')}")
        finish_run(health_run, success=True, message=result.get("message"), email_expected=False)
        return True
    except Exception as e:
        log.error(f"Job '{job_key}' raised an exception: {e}", exc_info=True)
        finish_run(
            health_run, success=False, message=e, email_expected=False,
            alert_immediately=True,
        )
        return False


def _most_recent_weekday_run(now_ist, hour, minute):
    """Return the latest weekday schedule occurrence at or before now."""
    candidate = now_ist.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate > now_ist:
        candidate -= timedelta(days=1)
    while candidate.weekday() >= 5:
        candidate -= timedelta(days=1)
    return candidate


def _most_recent_monthly_run(now_ist, day, hour, minute):
    """Return the latest monthly schedule occurrence at or before now."""
    candidate = now_ist.replace(
        day=day, hour=hour, minute=minute, second=0, microsecond=0
    )
    if candidate > now_ist:
        previous_month_end = candidate.replace(day=1) - timedelta(days=1)
        candidate = previous_month_end.replace(
            day=day, hour=hour, minute=minute, second=0, microsecond=0
        )
    return candidate


def _check_and_run(now_ist=None):
    prefs = load_preferences("dcn", DCN_DEFAULTS)
    automation = prefs.get("automation", {})
    if not automation.get("master_enabled", True):
        from common.automation_health import record_not_started
        now_ist = now_ist or datetime.now(IST)
        record_not_started(
            "DCN Analytics", "Master automation is disabled (master_enabled = false).",
            key=f"dcn-master-{now_ist:%Y-%m-%d}",
            next_action="Enable DCN master automation, review each job switch, and run missed occurrences.",
        )
        return

    jobs = automation.get("jobs", {})
    now_ist = now_ist or datetime.now(IST)

    yesterday_job = jobs.get("yesterday", {})
    y_hour = int(yesterday_job.get("trigger_hour", DEFAULT_TRIGGER_HOUR_IST))
    y_minute = int(yesterday_job.get("trigger_minute", 0))
    latest_yesterday_run = _most_recent_weekday_run(now_ist, y_hour, y_minute)
    latest_yesterday_date = latest_yesterday_run.strftime("%Y-%m-%d")
    if not yesterday_job.get("enabled", True):
        from common.automation_health import record_not_started
        record_not_started(
            "DCN Analytics - yesterday", "Automation is disabled (enabled = false).",
            schedule=latest_yesterday_run.isoformat(), key=f"dcn-yesterday-{latest_yesterday_date}",
            next_action="Enable DCN Yesterday and run the missed occurrence.",
        )
    if (yesterday_job.get("enabled", True)
            and yesterday_job.get("last_run_date") != latest_yesterday_date
            and yesterday_job.get("last_attempt_date") != latest_yesterday_date):
        log.info(
            f"[scheduler] 'yesterday' occurrence due at "
            f"{latest_yesterday_run.isoformat()} (possibly missed while offline) — running now."
        )
        # Persist the attempt before opening Edge. A failed occurrence remains
        # visible as incomplete, but is not relaunched on every 60-second tick.
        save_preferences("dcn", {"automation": {"jobs": {"yesterday": {
            "last_attempt_date": latest_yesterday_date
        }}}})
        succeeded = _run_job_safe("yesterday")
        if succeeded:
            save_preferences("dcn", {"automation": {"jobs": {"yesterday": {
                "last_run_date": latest_yesterday_date
            }}}})

    full_range_job = jobs.get("full_range", {})
    fr_hour = int(full_range_job.get("trigger_hour", DEFAULT_TRIGGER_HOUR_IST))
    fr_minute = int(full_range_job.get("trigger_minute", 0))
    fr_day = int(full_range_job.get("trigger_day") or DEFAULT_TRIGGER_DAY)
    fr_day = max(1, min(fr_day, 28))
    latest_full_range_run = _most_recent_monthly_run(now_ist, fr_day, fr_hour, fr_minute)
    latest_full_range_month = latest_full_range_run.strftime("%Y-%m")
    if not full_range_job.get("enabled", True):
        from common.automation_health import record_not_started
        record_not_started(
            "DCN Analytics - full range", "Automation is disabled (enabled = false).",
            schedule=latest_full_range_run.isoformat(), key=f"dcn-full-range-{latest_full_range_month}",
            next_action="Enable DCN Full Range and run the missed monthly occurrence.",
        )
    if (full_range_job.get("enabled", True)
            and full_range_job.get("last_run_month") != latest_full_range_month
            and full_range_job.get("last_attempt_month") != latest_full_range_month):
        log.info(
            f"[scheduler] 'full_range' occurrence due at "
            f"{latest_full_range_run.isoformat()} (possibly missed while offline) — running now."
        )
        save_preferences("dcn", {"automation": {"jobs": {"full_range": {
            "last_attempt_month": latest_full_range_month
        }}}})
        if _run_job_safe("full_range"):
            save_preferences("dcn", {"automation": {"jobs": {"full_range": {
                "last_run_month": latest_full_range_month
            }}}})


def _tick_loop():
    while True:
        try:
            _check_and_run()
        except Exception as e:
            log.error(f"Tick error: {e}", exc_info=True)
        time.sleep(60)


def start_scheduler():
    """Idempotent — safe to call from every entrypoint that registers the
    dcn_analytics blueprint (root app.py, standalone dcn_analytics/app.py)."""
    global _scheduler_started
    with _scheduler_lock:
        if _scheduler_started:
            return
        _scheduler_started = True
        thread = threading.Thread(target=_tick_loop, name="dcn-scheduler", daemon=True)
        thread.start()
        log.info("Background scheduler started (checks every 60s, IST clock; "
                 "per-job trigger_hour/trigger_day read fresh from preferences each tick).")
