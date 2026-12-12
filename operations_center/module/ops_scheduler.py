"""
ops_scheduler.py

Server-side background scheduler for Operations Center's Support Email,
Integration Failure, and Azure bug/user-story collectors. Runs inside the
long-lived Flask process
(not client-side JS) so scheduled collection fires even if nobody has the
Operations Center dashboard open.

Both collectors use win32com/Outlook COM automation, which needs a real
interactive Windows session with Outlook running and signed in — this
scheduler doesn't create that, it just means collection now happens
automatically for as long as one such session (with this app open under
that session) stays up, instead of only when someone clicks the Support or
Failure tab.

At each exact local wall-clock minute, eligible collectors run according to
their configured HH:MM anchor and interval. The scheduler's saved last_run is
display state only and never suppresses a boundary. Per-tracker enable and
pause settings are honored independently.
"""
import threading
import time
import os
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from common.utils.preferences import load_preferences, save_preferences
from common.logger import setup_logger
from common.utils.site_status import automations_allowed

log = setup_logger("operations_center")

RUN_INTERVAL_MINUTES = 60
DEFAULT_AUTOMATION_ORDER = ["support", "failure", "incident", "azure", "ptc"]

SCHED_DEFAULTS = {"last_run": None}

_scheduler_started = False
_scheduler_lock = threading.Lock()
_run_state_lock = threading.Lock()
_scheduled_run_active = False
_process_lock_path = Path(__file__).resolve().parents[2] / "data" / ".locks" / "ops_scheduler.lock"


@contextmanager
def _single_process_run():
    """Try to own the OPS automation cycle across every Flask process."""
    _process_lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(_process_lock_path, "a+b")
    acquired = False
    try:
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except (OSError, BlockingIOError):
            pass
        yield acquired
    finally:
        if acquired:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def scheduled_run_active():
    """Return whether the normal OPS scheduler is still collecting data."""
    with _run_state_lock:
        return _scheduled_run_active


def _run_collector_safe(key, fn, **kwargs):
    from common.automation_health import finish_run, start_run
    health_run = start_run(f"Operations Center - {key}", trigger="scheduled")
    try:
        log.info(f"[scheduler] running '{key}' collection")
        rows = fn(**kwargs)
        completed_at = datetime.now(timezone.utc).isoformat()
        save_preferences("ops_completion_times", {key: completed_at})
        log.info(f"[scheduler] '{key}' collection finished: {len(rows)} row(s)")
        result = {"success": True, "count": len(rows), "completed_at": completed_at}
        if key in {"incident", "azure", "ptc"}:
            from search.module.search_scheduler import request_unified_index_refresh
            request_unified_index_refresh(f"ops-{key}-completed")
        finish_run(health_run, success=True, message=f"{len(rows)} row(s) captured", email_expected=False)
        return result
    except Exception as e:
        log.error(f"[scheduler] '{key}' collection raised an exception: {e}", exc_info=True)
        finish_run(health_run, success=False, message=e, email_expected=False)
        return {"success": False, "message": str(e)}


def _collect_azure_work_items():
    """Refresh both Azure sources represented by the single Azure tracker."""
    from operations_center.module.ops_center_azure_loader import load_azure_tracker
    from operations_center.module.ops_user_stories_collector import load_user_stories_tracker

    bugs = load_azure_tracker(refresh=True)
    stories = load_user_stories_tracker(require_fresh=True)
    return list(bugs or []) + list(stories or [])


def _collect_incidents():
    """Download, merge, and reload the current ServiceNow incident report."""
    from operations_center.module.ops_servicenow_incident_download import download_incident_report
    from operations_center.module.ops_center_incident_loader import load_incident_tracker

    result = download_incident_report()
    if not result.get("success"):
        raise RuntimeError(result.get("message") or "ServiceNow incident download failed")
    return list(load_incident_tracker() or [])


def _collect_ptc_cases():
    """Download, merge, and reload the current PTC case report."""
    from operations_center.module.ops_ptc_auto_download import download_latest_ptc_csv
    from operations_center.module.ops_center_ptc_loader import load_ptc_tracker

    result = download_latest_ptc_csv()
    if not result.get("success"):
        raise RuntimeError(result.get("message") or "PTC case download failed")
    return list(load_ptc_tracker() or [])


def _automation_enabled():
    """The same automation.master_enabled flag the Settings tab's toggle
    writes to "ops" preferences — this scheduler previously ignored it
    entirely, so turning automation off in Settings never actually stopped
    the hourly background run."""
    return load_preferences("ops", {}).get("automation", {}).get("master_enabled", True)


def _tracker_active(trackers, key, now=None):
    """Per-tracker enabled/pause and wall-clock interval gate — counterpart to
    _automation_enabled()'s master switch. Previously this scheduler ran
    both collectors unconditionally once master_enabled passed, so turning
    an individual tracker off (in the module's own Settings tab, or now the
    Admin Console's Automations page — common/admin_routes.py) had no
    effect on this server-side schedule."""
    t = (trackers or {}).get(key) or {}
    if not t.get("enabled", True):
        return False
    paused_until = t.get("paused_until")
    if paused_until:
        try:
            if datetime.fromisoformat(paused_until.replace("Z", "+00:00")) > datetime.now(timezone.utc):
                return False
        except (ValueError, AttributeError):
            pass
    current = now or datetime.now().astimezone()
    interval = max(1, int(t.get("interval_minutes") or RUN_INTERVAL_MINUTES))
    if "start_time_ist" not in t:
        return (current.hour * 60 + current.minute) % interval == 0
    try:
        start_hour, start_minute = map(int, t.get("start_time_ist", "00:00").split(":"))
        ist_now = current.astimezone(timezone(timedelta(hours=5, minutes=30)))
        minutes_since_midnight = ist_now.hour * 60 + ist_now.minute
        anchor = start_hour * 60 + start_minute
    except (ValueError, TypeError, AttributeError):
        minutes_since_midnight = current.hour * 60 + current.minute
        anchor = 0
    return (minutes_since_midnight - anchor) % interval == 0


def _check_and_run_collectors():
    if not automations_allowed():
        log.info("[scheduler] maintenance window active - automation paused.")
        return

    from operations_center.module.ops_support_email_collector import get_support_emails
    from operations_center.module.ops_integration_failure_collector import get_integration_failures

    if not _automation_enabled():
        return

    boundary_now = datetime.now().astimezone()
    log.info(f"[scheduler] wall-clock boundary {boundary_now:%H:%M} reached — checking enabled trackers.")
    automation = load_preferences("ops", {}).get("automation", {})
    trackers = automation.get("trackers", {})
    order = [key for key in automation.get("order", []) if key in DEFAULT_AUTOMATION_ORDER]
    order.extend(key for key in DEFAULT_AUTOMATION_ORDER if key not in order)
    collectors = {
        "support": (get_support_emails, {"limit": 500, "date_range_preset": "none"}),
        "failure": (get_integration_failures, {"limit": 500, "date_range_preset": "none"}),
        "incident": (_collect_incidents, {}),
        "azure": (_collect_azure_work_items, {}),
        "ptc": (_collect_ptc_cases, {}),
    }
    for key in order:
        if _tracker_active(trackers, key, boundary_now):
            collector, kwargs = collectors[key]
            _run_collector_safe(key, collector, **kwargs)
        else:
            log.info("[scheduler] '%s' not run - not due, disabled, or paused.", key)
    save_preferences("ops_scheduler", {"last_run": datetime.now(timezone.utc).isoformat()})
    from notification_controls.alert_runner import run_current_ops_alerts_async
    run_current_ops_alerts_async()


def _check_and_run():
    """Expose scheduled activity so dependent jobs do not start duplicate collectors."""
    global _scheduled_run_active
    with _single_process_run() as acquired:
        if not acquired:
            log.info("[scheduler] another OPS process owns this boundary; skipping duplicate run.")
            return None
        with _run_state_lock:
            _scheduled_run_active = True
        try:
            return _check_and_run_collectors()
        finally:
            with _run_state_lock:
                _scheduled_run_active = False


def run_now():
    """Force an immediate run regardless of the hourly due-check — used by
    the Restart Manager's manual trigger button, and by the
    /api/operations-center/run-automation-now route. Deliberately does NOT
    check automation.master_enabled like _check_and_run() does — this is
    an explicit manual override (like running a paused cron job by hand
    once), not the unattended schedule, so a paused environment should
    still honor an explicit "run it now"."""
    from operations_center.module.ops_support_email_collector import get_support_emails
    from operations_center.module.ops_integration_failure_collector import get_integration_failures

    log.info("[scheduler] manual trigger — running full automation now.")
    automation = load_preferences("ops", {}).get("automation", {})
    order = [key for key in automation.get("order", []) if key in DEFAULT_AUTOMATION_ORDER]
    order.extend(key for key in DEFAULT_AUTOMATION_ORDER if key not in order)
    collectors = {
        "support": (get_support_emails, {"limit": 500, "date_range_preset": "none"}),
        "failure": (get_integration_failures, {"limit": 500, "date_range_preset": "none"}),
        "incident": (_collect_incidents, {}),
        "azure": (_collect_azure_work_items, {}),
        "ptc": (_collect_ptc_cases, {}),
    }
    results = {}
    for key in order:
        collector, kwargs = collectors[key]
        results[key] = _run_collector_safe(key, collector, **kwargs)
    save_preferences("ops_scheduler", {"last_run": datetime.now(timezone.utc).isoformat()})
    from notification_controls.alert_runner import run_current_ops_alerts_async
    run_current_ops_alerts_async()
    return {"ok": True, "order": order, "results": results}


def _seconds_until_next_minute(now):
    """Keep the scheduler aligned with configurable HH:MM start times."""
    next_minute = now.replace(second=0, microsecond=0) + timedelta(minutes=1)
    return max(0.1, (next_minute - now).total_seconds())


def _tick_loop():
    while True:
        # The Admin UI permits minute-level anchors, not only :00.
        now = datetime.now().astimezone()
        time.sleep(_seconds_until_next_minute(now))
        try:
            _check_and_run()
        except Exception as e:
            log.error(f"[scheduler] tick error: {e}", exc_info=True)


def start_scheduler():
    """Idempotent — safe to call from every entrypoint that registers the
    operations_center blueprint (root app.py, standalone operations_center/app.py)."""
    global _scheduler_started
    with _scheduler_lock:
        if _scheduler_started:
            return
        _scheduler_started = True
        thread = threading.Thread(target=_tick_loop, name="ops-scheduler", daemon=True)
        thread.start()
        log.info("Background scheduler started (runs Operations Center collectors "
                 "at configured local wall-clock boundaries).")
