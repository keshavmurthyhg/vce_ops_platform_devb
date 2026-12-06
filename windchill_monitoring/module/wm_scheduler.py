"""
wm_scheduler.py

Server-side background scheduler for Windchill Monitoring's Transaction
List, WVS Jobs Queue, Worker (Job) Statistics, and cadadmin Checked-Out
Objects automations — the same four steps as the manual "Run Now" button
in run_automation_api(). Runs
inside the long-lived Flask process (not client-side JS, unlike the
existing per-tracker setTimeout loop in windchill_monitoring.js) so
scheduled collection fires even if nobody has the dashboard open.

These are Selenium-driven scrapers that attach to an already-authenticated
Edge session on the Windchill debug port (see edge_manager.py) — this
scheduler doesn't create that session, it just means collection now
happens automatically for as long as one such session (with this app open
under that session) stays up, instead of only while someone has the
dashboard tab open.

At each exact local wall-clock minute, eligible steps run according to their
configured HH:MM anchor and interval. The scheduler's saved last_run is display
state only and never suppresses a boundary. Each step still honors its saved
enabled/paused_until settings in the "wm" preferences.

VPN gate: the app auto-starts (Windows Scheduled Task, AtStartup) long
before a user logs in and GlobalProtect connects — if this scheduler tried
to run immediately, every attempt would fail for a reason that has nothing
to do with Windchill or Edge (no route to the corporate network yet). Each
tick first checks that a known Windchill host is actually reachable and
skips the run (without marking last_run, so it's retried on the very next
60s tick, not the next hour) until it is.

The four collectors already serialize themselves against each other via
edge_manager.AUTOMATION_LOCK (they share one Edge/debug-port session), so
this scheduler doesn't need its own locking between them.

Note on worker stats specifically: _collect_worker_stats() (imported from
windchill_routes.py) only captures genuinely fresh data if a human has
already manually opened the Job Statistics popup in Edge — there's no
reliable automated way to trigger it. Absent that, this step is a no-op
re-read of the last-saved history CSV. It's included here anyway so this
scheduler matches the manual "Run Now" button exactly and picks up fresh
data on the occasions that popup happens to be open.
"""
import socket
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from common.utils.preferences import load_preferences, save_preferences
from common.logger import setup_logger
from windchill_monitoring.module.wm_run_state import (
    begin_scheduled_run, finish_scheduled_run, finish_scheduled_tracker,
    record_tracker_completion, start_scheduled_tracker,
)
from windchill_monitoring.module.edge_manager import serialized_automation_sequence
from windchill_monitoring.module.edge_manager import fresh_edge_for_tracker
from windchill_monitoring.module.esi_transaction_admin_scraper import ESI_ADMIN_URL
from windchill_monitoring.module.wm_defaults import WM_DEFAULTS

log = setup_logger("windchill_monitoring")

RUN_INTERVAL_MINUTES = 60
PAGE2_TIMEZONE = ZoneInfo("Europe/Berlin")
TRANSACTION_FULL_SCAN_DAYS = 7

# Any Windchill host works for this — they're all on the same internal
# domain, only reachable once GlobalProtect is connected. Port 443 (HTTPS)
# with a short timeout so a dead/unreachable host doesn't stall the tick.
VPN_CHECK_HOST = "vcewindchill.got.volvo.net"
VPN_CHECK_PORT = 443
VPN_CHECK_TIMEOUT = 3

SCHED_DEFAULTS = {"last_run": None}

_scheduler_started = False
_scheduler_lock = threading.Lock()


def _vpn_connected():
    try:
        with socket.create_connection((VPN_CHECK_HOST, VPN_CHECK_PORT), timeout=VPN_CHECK_TIMEOUT):
            return True
    except OSError:
        return False


def _transaction_filter_args():
    """Same source the manual routes read (windchill_routes.py's
    run_automation_api / windchill_filter_transactions_api) — this used to
    be hardcoded here (7 days/"custom"), which silently diverged from
    whatever the user actually configured in Settings -> Automation the
    moment they changed it away from the default."""
    wm_automation = load_preferences("wm", WM_DEFAULTS).get("automation", {})
    return {
        "date_range_days": wm_automation.get("transaction_date_range_days", 7),
        "date_range_preset": wm_automation.get("transaction_date_range_preset", "custom"),
    }


def _scheduled_transaction_args(now=None):
    """Use a CET/CEST current-day scan hourly and a full scan every 7 days."""
    current = (now or datetime.now(timezone.utc)).astimezone(PAGE2_TIMEZONE)
    last_raw = load_preferences("wm_scheduler", {}).get("transaction_full_scan_last_run")
    full_due = True
    if last_raw:
        try:
            last = datetime.fromisoformat(str(last_raw).replace("Z", "+00:00"))
            if last.tzinfo is None:
                last = last.replace(tzinfo=PAGE2_TIMEZONE)
            full_due = current - last.astimezone(PAGE2_TIMEZONE) >= timedelta(days=TRANSACTION_FULL_SCAN_DAYS)
        except (ValueError, TypeError, AttributeError):
            full_due = True
    args = _transaction_filter_args()
    args["current_day_only"] = not full_due
    return args, full_due


def _page2_filter_days(key, default):
    value = load_preferences("wm", WM_DEFAULTS).get("automation", {}).get(key, default)
    try:
        return max(1, min(90, int(value)))
    except (TypeError, ValueError):
        return default


def _automation_enabled():
    """The same automation.master_enabled flag the Settings tab's toggle
    writes to "wm" preferences, and that the client-side per-tracker JS
    loop already checks (wmTrackerIsActive in windchill_monitoring.js) —
    this scheduler previously ignored it entirely, so turning automation
    off in Settings never actually stopped the hourly background run."""
    from common.utils.site_status import automations_allowed
    return (automations_allowed()
            and load_preferences("wm", WM_DEFAULTS).get("automation", {}).get("master_enabled", True))


def _tracker_active(trackers, key, now=None):
    """Honor switches, pauses, and clock-anchored tracker intervals."""
    tracker = (trackers or {}).get(key) or {}
    if not tracker.get("enabled", True):
        return False
    paused_until = tracker.get("paused_until")
    if paused_until:
        try:
            pause_end = datetime.fromisoformat(paused_until.replace("Z", "+00:00"))
            if pause_end.tzinfo is None:
                pause_end = pause_end.replace(tzinfo=timezone.utc)
            if pause_end > datetime.now(timezone.utc):
                return False
        except (ValueError, AttributeError, TypeError):
            pass
    current = now or datetime.now().astimezone()
    interval = max(1, int(tracker.get("interval_minutes") or RUN_INTERVAL_MINUTES))
    if "start_time_ist" not in tracker:
        return (current.hour * 60 + current.minute) % interval == 0
    try:
        start_hour, start_minute = map(int, tracker.get("start_time_ist", "00:00").split(":"))
        ist_now = current.astimezone(timezone(timedelta(hours=5, minutes=30)))
        minutes_since_midnight = ist_now.hour * 60 + ist_now.minute
        anchor = start_hour * 60 + start_minute
    except (ValueError, TypeError, AttributeError):
        minutes_since_midnight = current.hour * 60 + current.minute
        anchor = 0
    return (minutes_since_midnight - anchor) % interval == 0


def _page2_tracker_active(trackers, key, now=None):
    """Evaluate Page 2 intervals against the CET/CEST wall clock."""
    current = now or datetime.now().astimezone()
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return _tracker_active(trackers, key, current.astimezone(PAGE2_TIMEZONE))


def _next_page2_boundary(now):
    """Return the next 6-hour Europe/Berlin boundary as an absolute time."""
    current_utc = now.astimezone(timezone.utc)
    berlin_now = current_utc.astimezone(PAGE2_TIMEZONE)
    for day_offset in (0, 1):
        day = berlin_now.date() + timedelta(days=day_offset)
        for hour in (0, 6, 12, 18):
            candidate = datetime(day.year, day.month, day.day, hour, tzinfo=PAGE2_TIMEZONE)
            if candidate.astimezone(timezone.utc) > current_utc:
                return candidate.astimezone(now.tzinfo)
    raise RuntimeError("Unable to calculate the next Page 2 boundary")


def _wvs_history_download_due(trackers, now):
    """Use the admin-configured Europe/Berlin daily time (CET/CEST aware)."""
    berlin_now = now.astimezone(PAGE2_TIMEZONE)
    tracker = (trackers or {}).get("wvs_history_download") or {}
    try:
        scheduled_hour, scheduled_minute = map(
            int, str(tracker.get("start_time_eu") or "23:50").split(":")
        )
    except (TypeError, ValueError):
        scheduled_hour, scheduled_minute = 23, 50
    active_check = {"wvs_history_download": {**tracker, "interval_minutes": 1}}
    return (
        berlin_now.hour == scheduled_hour and berlin_now.minute == scheduled_minute
        and _tracker_active(active_check, "wvs_history_download", now)
    )


@fresh_edge_for_tracker(ESI_ADMIN_URL)
def _run_failed_esi_tracker(days_back):
    """Run both ESI phases in the same tracker-scoped Edge session."""
    from windchill_monitoring.module.failed_esi_phase1_scraper import scrape_failed_dcn_cards
    from windchill_monitoring.module.failed_esi_phase2_scraper import scrape_failed_dcn_details

    phase1 = scrape_failed_dcn_cards(days_back=days_back, save_history=True)
    if phase1.get("success") and phase1.get("failed_dcns"):
        return scrape_failed_dcn_details(save_history=True)
    return phase1


@fresh_edge_for_tracker(ESI_ADMIN_URL)
def _run_pending_esi_tracker(days_back):
    """Run both Pending ESI phases in the same tracker-scoped Edge session."""
    from windchill_monitoring.module.pending_esi_phase1_scraper import scrape_pending_esi_cards
    from windchill_monitoring.module.pending_esi_phase2_scraper import scrape_pending_esi_details

    phase1 = scrape_pending_esi_cards(
        days_back=days_back,
        save_history=True,
        close_on_empty=False,
    )
    if phase1.get("success") and phase1.get("pending_transactions"):
        return scrape_pending_esi_details(save_history=True)
    return phase1


@serialized_automation_sequence
def _check_and_run():
    if not _automation_enabled():
        log.info("[scheduler] automation disabled or maintenance window active.")
        return

    from windchill_monitoring.module.advanced_transaction_scraper import run_transaction_filter_automation
    from windchill_monitoring.module.wvs_jobs_scraper import scrape_wvs_jobs_sequence
    from windchill_monitoring.module.cadadmin_checkout_scraper import scrape_cadadmin_checkouts
    from windchill_monitoring.module.onr_doc_history_scraper import scrape_onr_doc_history
    # Deferred: windchill_routes.py imports this module at load time to
    # start the scheduler, so importing it back at module level here would
    # be circular. By the time a tick actually fires, routes has long since
    # finished importing.
    from windchill_monitoring.windchill_routes import _collect_worker_stats, _download_wvs_history

    if not _vpn_connected():
        log.info(f"[scheduler] {VPN_CHECK_HOST} unreachable — VPN not connected; "
                 "skipping this wall-clock boundary.")
        return

    boundary_now = datetime.now().astimezone()
    log.info(f"[scheduler] wall-clock boundary {boundary_now:%H:%M} reached - checking enabled trackers.")
    automation = load_preferences("wm", WM_DEFAULTS).get("automation", {})
    trackers = automation.get("trackers", {})
    default_order = [
        "transactions", "wvs", "worker", "wvs_history_download",
        "cadadmin", "change_report", "distribution_targets", "onr_doc",
    ]
    configured_order = [key for key in automation.get("order", []) if key in default_order]
    configured_order.extend(key for key in default_order if key not in configured_order)

    if _wvs_history_download_due(trackers, boundary_now):
        try:
            configured_time = (trackers.get("wvs_history_download") or {}).get("start_time_eu", "23:50")
            log.info(f"[scheduler] running daily WVS job-history download ({configured_time} CET/CEST)")
            result = _download_wvs_history()
            if result.get("success"):
                record_tracker_completion("wvs_history_download")
            log.info(f"[scheduler] WVS job-history download finished: {result.get('message')}")
        except Exception as exc:
            log.error(f"[scheduler] WVS job-history download failed: {exc}", exc_info=True)

    # Publish the exact Page 1 cycle instead of making the browser infer the
    # running step from successful completion timestamps. A failed WVS step
    # must still advance the UI to Worker Nodes.
    page1_order = [
        key for key in configured_order
        if key in {"transactions", "wvs", "worker", "cadadmin"}
    ]
    page1_due = {
        "transactions": _tracker_active(trackers, "transactions", boundary_now),
        "wvs": _tracker_active(trackers, "wvs", boundary_now),
        "worker": _tracker_active(trackers, "worker", boundary_now),
        "cadadmin": _tracker_active(trackers, "cadadmin", boundary_now),
    }
    due_page1 = [key for key in page1_order if page1_due[key]]

    if _page2_tracker_active(trackers, "change_report", boundary_now):
        try:
            log.info("[scheduler] running 'change_report' previous-day collection")
            phase2 = _run_failed_esi_tracker(
                _page2_filter_days("esi_failed_date_range_days", 1)
            )
            if phase2.get("success"):
                record_tracker_completion("change_report")
            log.info(f"[scheduler] 'change_report' finished: {phase2.get('message')}")
        except Exception as e:
            log.error(f"[scheduler] 'change_report' raised an exception: {e}", exc_info=True)
    else:
        log.info("[scheduler] 'change_report' not run - not due, disabled, or paused.")

    if _page2_tracker_active(trackers, "distribution_targets", boundary_now):
        try:
            log.info("[scheduler] running 'distribution_targets' as Pending ESI transaction collection")
            result = _run_pending_esi_tracker(
                _page2_filter_days("esi_pending_date_range_days", 1)
            )
            if result.get("success"):
                record_tracker_completion("distribution_targets")
            log.info(f"[scheduler] 'distribution_targets' finished: {result.get('message')}")
        except Exception as e:
            log.error(f"[scheduler] 'distribution_targets' raised an exception: {e}", exc_info=True)
    else:
        log.info("[scheduler] 'distribution_targets' not run - not due, disabled, or paused.")

    if _page2_tracker_active(trackers, "onr_doc", boundary_now):
        try:
            log.info("[scheduler] running 'onr_doc' collection")
            result = scrape_onr_doc_history(
                save_history=True,
                days_back=_page2_filter_days("onr_date_range_days", 30),
            )
            if result.get("success"):
                record_tracker_completion("onr_doc")
            log.info(f"[scheduler] 'onr_doc' finished: {result.get('message')}")
        except Exception as e:
            log.error(f"[scheduler] 'onr_doc' raised an exception: {e}", exc_info=True)
    else:
        log.info("[scheduler] 'onr_doc' not run - not due, disabled, or paused.")

    if due_page1:
        begin_scheduled_run(due_page1)

    def run_transactions():
        start_scheduled_tracker("transactions")
        try:
            transaction_args, full_scan = _scheduled_transaction_args(boundary_now)
            mode = "weekly full-range" if full_scan else "hourly current CET/CEST day"
            log.info(f"[scheduler] running 'transactions' collection ({mode})")
            result = run_transaction_filter_automation(**transaction_args)
            if result.get("success"):
                record_tracker_completion("transactions")
                if full_scan:
                    save_preferences("wm_scheduler", {
                        "transaction_full_scan_last_run": datetime.now(timezone.utc).isoformat()
                    })
            log.info(f"[scheduler] 'transactions' collection finished: {result.get('message')}")
        except Exception as e:
            finish_scheduled_tracker("transactions", e)
            log.error(f"[scheduler] 'transactions' collection raised an exception: {e}", exc_info=True)
        else:
            finish_scheduled_tracker(
                "transactions",
                None if result.get("success") else result.get("message", "Collection failed"),
            )

    def run_wvs():
        start_scheduled_tracker("wvs")
        try:
            log.info("[scheduler] running 'wvs' collection")
            scrape_wvs_jobs_sequence(save_history=True)
            record_tracker_completion("wvs")
            log.info("[scheduler] 'wvs' collection finished")
        except Exception as e:
            finish_scheduled_tracker("wvs", e)
            log.error(f"[scheduler] 'wvs' collection raised an exception: {e}", exc_info=True)
        else:
            finish_scheduled_tracker("wvs")

    def run_worker():
        start_scheduled_tracker("worker")
        try:
            log.info("[scheduler] running 'worker_stats' collection")
            worker_stats, worker_error = _collect_worker_stats()
            if worker_error:
                finish_scheduled_tracker("worker", worker_error)
                log.warning(f"[scheduler] 'worker_stats' collection: {worker_error}")
            else:
                record_tracker_completion("worker")
                # Publish the fresh rows before cadadmin starts. Dashboard
                # polling can now render Worker Nodes as soon as this
                # tracker's tabs close instead of waiting for the full cycle.
                finish_scheduled_tracker("worker", data=worker_stats)
                log.info(f"[scheduler] 'worker_stats' collection finished: {len(worker_stats)} rows")
        except Exception as e:
            finish_scheduled_tracker("worker", e)
            log.error(f"[scheduler] 'worker_stats' collection raised an exception: {e}", exc_info=True)

    def run_cadadmin():
        start_scheduled_tracker("cadadmin")
        try:
            log.info("[scheduler] running 'cadadmin' collection")
            result = scrape_cadadmin_checkouts(save_history=True)
            if result.get("success"):
                record_tracker_completion("cadadmin")
            log.info(f"[scheduler] 'cadadmin' collection finished: {result.get('message')}")
        except Exception as e:
            finish_scheduled_tracker("cadadmin", e)
            log.error(f"[scheduler] 'cadadmin' collection raised an exception: {e}", exc_info=True)
        else:
            finish_scheduled_tracker("cadadmin", None if result.get("success") else result.get("message"))

    page1_runners = {
        "transactions": run_transactions,
        "wvs": run_wvs,
        "worker": run_worker,
        "cadadmin": run_cadadmin,
    }
    for key in page1_order:
        if key in due_page1:
            page1_runners[key]()
        else:
            log.info("[scheduler] '%s' not run - not due, disabled, or paused.", key)

    if due_page1:
        finish_scheduled_run()

@serialized_automation_sequence
def run_now():
    """Force an immediate run regardless of the hourly due-check (still
    subject to the VPN gate) — used by the Restart Manager's manual
    trigger button, and by the /api/windchill-monitoring/run-automation-now
    route. Deliberately does NOT check automation.master_enabled like
    _check_and_run() does — this is an explicit manual override (like
    running a paused cron job by hand once), not the unattended schedule,
    so a paused environment should still honor an explicit "run it now"."""
    from windchill_monitoring.module.advanced_transaction_scraper import run_transaction_filter_automation
    from windchill_monitoring.module.wvs_jobs_scraper import scrape_wvs_jobs_sequence
    from windchill_monitoring.module.cadadmin_checkout_scraper import scrape_cadadmin_checkouts
    from windchill_monitoring.module.onr_doc_history_scraper import scrape_onr_doc_history
    from windchill_monitoring.windchill_routes import _collect_worker_stats, _download_wvs_history

    if not _vpn_connected():
        msg = f"{VPN_CHECK_HOST} unreachable — VPN not connected."
        log.info(f"[scheduler] manual trigger blocked: {msg}")
        return {"ok": False, "error": msg}

    log.info("[scheduler] manual trigger — running full automation now.")
    automation = load_preferences("wm", WM_DEFAULTS).get("automation", {})
    default_order = [
        "transactions", "wvs", "worker", "wvs_history_download",
        "cadadmin", "change_report", "distribution_targets", "onr_doc",
    ]
    order = [key for key in automation.get("order", []) if key in default_order]
    order.extend(key for key in default_order if key not in order)

    def collect_worker():
        rows, error = _collect_worker_stats()
        return {"success": error is None, "count": len(rows), "message": error, "rows": rows}

    runners = {
        "transactions": lambda: run_transaction_filter_automation(**_transaction_filter_args()),
        "wvs": lambda: dict(scrape_wvs_jobs_sequence(save_history=True), success=True),
        "worker": collect_worker,
        "wvs_history_download": _download_wvs_history,
        "cadadmin": lambda: scrape_cadadmin_checkouts(save_history=True),
        "change_report": lambda: _run_failed_esi_tracker(
            _page2_filter_days("esi_failed_date_range_days", 1)
        ),
        "distribution_targets": lambda: _run_pending_esi_tracker(
            _page2_filter_days("esi_pending_date_range_days", 1)
        ),
        "onr_doc": lambda: scrape_onr_doc_history(
            save_history=True,
            days_back=_page2_filter_days("onr_date_range_days", 30),
        ),
    }
    results = {}
    for key in order:
        try:
            log.info("[scheduler] manual sequence running '%s'", key)
            result = runners[key]() or {}
            results[key] = result
            if result.get("success"):
                record_tracker_completion(key)
        except Exception as exc:
            log.error("[scheduler] '%s' collection raised an exception: %s", key, exc, exc_info=True)
            results[key] = {"success": False, "message": str(exc)}

    save_preferences("wm_scheduler", {"last_run": datetime.now(timezone.utc).isoformat()})
    return {"ok": True, "order": order, "results": results}


def _seconds_until_next_minute(now):
    """Keep the scheduler aligned with configurable HH:MM start times."""
    next_minute = now.replace(second=0, microsecond=0) + timedelta(minutes=1)
    return max(0.1, (next_minute - now).total_seconds())


def _tick_loop():
    while True:
        # Trackers can be anchored to any HH:MM value from the Admin UI.
        now = datetime.now().astimezone()
        time.sleep(_seconds_until_next_minute(now))
        try:
            _check_and_run()
        except Exception as e:
            log.error(f"[scheduler] tick error: {e}", exc_info=True)


def start_scheduler():
    """Idempotent — safe to call from every entrypoint that registers the
    windchill_monitoring blueprint (root app.py, standalone
    windchill_monitoring/app.py)."""
    global _scheduler_started
    with _scheduler_lock:
        if _scheduler_started:
            return
        _scheduler_started = True
        thread = threading.Thread(target=_tick_loop, name="wm-scheduler", daemon=True)
        thread.start()
        log.info("Background scheduler started (runs Edge-dependent WM automation "
                 f"at local-hour and CET/CEST boundaries once {VPN_CHECK_HOST} is reachable).")
