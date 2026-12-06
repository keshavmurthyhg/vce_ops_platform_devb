"""Selective freshness coordinator for the weekday morning digest.

This module deliberately reuses the persisted results produced by the normal
06:00 IST automations.  It does not modify any collector, including the WM
Cadadmin scraper; a collector is invoked only when its own completion record
is older than the current morning cutoff.
"""

from __future__ import annotations

import time
from datetime import datetime, time as clock_time, timedelta, timezone

from common.utils.preferences import load_preferences, save_preferences
from windchill_monitoring.module.wm_run_state import (
    record_tracker_completion,
    scheduled_run_state,
    tracker_last_runs,
)

IST = timezone(timedelta(hours=5, minutes=30))
OPS_TRACKERS = ("support", "failure", "incident", "azure", "ptc")
WM_TRACKERS = (
    "transactions", "wvs", "worker", "cadadmin",
    "change_report", "distribution_targets", "onr_doc",
)


def _parsed(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed
    except (TypeError, ValueError):
        return None


def freshness_cutoff(now=None):
    current = (now or datetime.now(IST)).astimezone(IST)
    return datetime.combine(current.date(), clock_time(6, 0), IST)


def stale_trackers(now=None):
    return _stale_trackers_since(freshness_cutoff(now))


def _stale_trackers_since(cutoff):
    ops_times = load_preferences("ops_completion_times", {})
    wm_times = tracker_last_runs()
    is_stale = lambda value: not _parsed(value) or _parsed(value).astimezone(IST) < cutoff
    return {
        "ops": [key for key in OPS_TRACKERS if is_stale(ops_times.get(key))],
        "wm": [key for key in WM_TRACKERS if is_stale(wm_times.get(key))],
        "cutoff": cutoff.isoformat(),
    }


def recent_stale_trackers(now=None, max_age_minutes=60):
    """Return trackers without a successful completion in the reuse window."""
    current = (now or datetime.now(IST)).astimezone(IST)
    return _stale_trackers_since(current - timedelta(minutes=max_age_minutes))


def schedule_eligible_trackers(trackers, now=None):
    """Filter recovery work through the authoritative Admin Automation schedule.

    Freshness checks are unattended work, not a manual Run Now action.  They
    must therefore honor module master switches, tracker switches/pauses, and
    the configured interval + start-time boundary.
    """
    current = (now or datetime.now(IST)).astimezone(IST)
    from operations_center.module import ops_scheduler
    from windchill_monitoring.module import wm_scheduler
    from windchill_monitoring.module.wm_defaults import WM_DEFAULTS

    ops_automation = load_preferences("ops", {}).get("automation", {})
    wm_automation = load_preferences("wm", WM_DEFAULTS).get("automation", {})
    eligible = {"ops": [], "wm": []}
    skipped = {"ops": [], "wm": []}

    ops_master = ops_scheduler._automation_enabled()
    wm_master = wm_scheduler._automation_enabled()
    for key in trackers.get("ops", ()):
        allowed = ops_master and ops_scheduler._tracker_active(
            ops_automation.get("trackers", {}), key, current,
        )
        (eligible if allowed else skipped)["ops"].append(key)
    for key in trackers.get("wm", ()):
        checker = wm_scheduler._page2_tracker_active if key in {
            "change_report", "distribution_targets", "onr_doc",
        } else wm_scheduler._tracker_active
        allowed = wm_master and checker(wm_automation.get("trackers", {}), key, current)
        (eligible if allowed else skipped)["wm"].append(key)
    return eligible, skipped


def _run_ops_tracker(key):
    if key == "support":
        from operations_center.module.ops_support_email_collector import get_support_emails
        rows = get_support_emails(limit=500, date_range_preset="none")
        result = {"success": True, "count": len(rows)}
    elif key == "failure":
        from operations_center.module.ops_integration_failure_collector import get_integration_failures
        rows = get_integration_failures(limit=500, date_range_preset="none")
        result = {"success": True, "count": len(rows)}
    elif key == "incident":
        from operations_center.module.ops_servicenow_incident_download import download_incident_report
        result = download_incident_report()
    elif key == "azure":
        from operations_center.module.ops_azure_bugs_features_download import download_and_merge_azure_bugs_features
        result = download_and_merge_azure_bugs_features()
        if result.get("success"):
            from operations_center.module.ops_user_stories_collector import load_user_stories_tracker
            stories = load_user_stories_tracker(require_fresh=True)
            result["user_story_count"] = len(stories)
    elif key == "ptc":
        from operations_center.module.ops_ptc_auto_download import download_latest_ptc_csv
        result = download_latest_ptc_csv()
    else:
        raise ValueError(f"Unknown OPS tracker: {key}")
    if result.get("success"):
        save_preferences("ops_completion_times", {key: datetime.now(timezone.utc).isoformat()})
    return result


def _run_wm_tracker(key):
    from windchill_monitoring.module import wm_scheduler

    if key == "transactions":
        from windchill_monitoring.module.transaction_filter_scraper import run_transaction_filter_automation
        result = run_transaction_filter_automation(**wm_scheduler._transaction_filter_args())
    elif key == "wvs":
        from windchill_monitoring.module.wvs_jobs_scraper import scrape_wvs_jobs_sequence
        scrape_wvs_jobs_sequence(save_history=True)
        result = {"success": True}
    elif key == "worker":
        from windchill_monitoring.windchill_routes import _collect_worker_stats
        rows, error = _collect_worker_stats()
        result = {"success": error is None, "count": len(rows), "message": error}
    elif key == "cadadmin":
        from windchill_monitoring.module.cadadmin_checkout_scraper import scrape_cadadmin_checkouts
        result = scrape_cadadmin_checkouts(save_history=True)
    elif key == "change_report":
        result = wm_scheduler._run_failed_esi_tracker(
            wm_scheduler._page2_filter_days("esi_failed_date_range_days", 1)
        )
    elif key == "distribution_targets":
        result = wm_scheduler._run_pending_esi_tracker(
            wm_scheduler._page2_filter_days("esi_pending_date_range_days", 1)
        )
    elif key == "onr_doc":
        from windchill_monitoring.module.onr_doc_history_scraper import scrape_onr_doc_history
        result = scrape_onr_doc_history(
            save_history=True,
            days_back=wm_scheduler._page2_filter_days("onr_date_range_days", 30),
        )
    else:
        raise ValueError(f"Unknown WM tracker: {key}")
    if result.get("success"):
        record_tracker_completion(key)
    return result


def prepare_morning_data(now=None, poll_seconds=5, clock=None):
    """Wait for the normal cycle, selectively repair stale data, and verify it."""
    get_now = clock or (lambda: datetime.now(IST))
    current = (now or get_now()).astimezone(IST)
    deadline = datetime.combine(current.date(), clock_time(6, 30), IST)
    if current < datetime.combine(current.date(), clock_time(6, 0), IST):
        return {"ok": False, "error": "Morning digest window has not opened."}

    # The normal WM run is serialized.  Let it publish all tracker timestamps
    # before deciding which individual collectors, if any, need recovery.
    from operations_center.module.ops_scheduler import scheduled_run_active

    def normal_automation_active():
        return scheduled_run_state().get("active") or scheduled_run_active()

    while normal_automation_active() and get_now() < deadline:
        time.sleep(poll_seconds)
    if normal_automation_active():
        return {"ok": False, "error": "Scheduled OPS/WM automation did not finish by 06:30 IST."}

    stale = stale_trackers(current)
    eligible, skipped = schedule_eligible_trackers(stale, current)
    results = {"ops": {}, "wm": {}}
    for group, runner in (("ops", _run_ops_tracker), ("wm", _run_wm_tracker)):
        for key in eligible[group]:
            if get_now() >= deadline:
                return {"ok": False, "error": "Selective refresh exceeded the 06:30 IST send window.", "results": results}
            try:
                results[group][key] = runner(key)
            except Exception as exc:
                results[group][key] = {"success": False, "message": str(exc)}

    failures = [
        f"{group.upper()} {key}"
        for group, tracker_results in results.items()
        for key, result in tracker_results.items()
        if not result.get("success")
    ]
    remaining = stale_trackers(get_now())
    remaining_keys = [
        f"{group.upper()} {key}" for group in ("ops", "wm")
        for key in remaining[group] if key in eligible[group]
    ]
    failures.extend(key for key in remaining_keys if key not in failures)
    return {
        "ok": not failures,
        "reused": {
            "ops": [key for key in OPS_TRACKERS if key not in stale["ops"]],
            "wm": [key for key in WM_TRACKERS if key not in stale["wm"]],
        },
        "refreshed": eligible,
        "skipped_by_schedule": skipped,
        "results": results,
        "failures": failures,
        "error": ("Fresh data unavailable: " + ", ".join(failures)) if failures else None,
    }


def prepare_recent_data(now=None, max_age_minutes=60, selected=None, respect_schedule=True):
    """Reuse recent tracker results and refresh only stale or missing sources.

    Alert freshness checks honor each source's automation schedule.  Digest
    generation sets ``respect_schedule`` to false because a disabled or
    not-yet-due source must not be mistaken for fresh data in an email.
    """
    current = (now or datetime.now(IST)).astimezone(IST)
    stale = recent_stale_trackers(current, max_age_minutes=max_age_minutes)
    selected = selected or {"ops": OPS_TRACKERS, "wm": WM_TRACKERS}
    requested = {
        "ops": set(selected.get("ops", ())),
        "wm": set(selected.get("wm", ())),
    }
    unknown = (requested["ops"] - set(OPS_TRACKERS)) | (requested["wm"] - set(WM_TRACKERS))
    if unknown:
        raise ValueError(f"Unknown tracker selection: {', '.join(sorted(unknown))}")
    stale = {
        "ops": [key for key in stale["ops"] if key in requested["ops"]],
        "wm": [key for key in stale["wm"] if key in requested["wm"]],
    }
    if respect_schedule:
        eligible, skipped = schedule_eligible_trackers(stale, current)
    else:
        eligible = {group: list(stale[group]) for group in ("ops", "wm")}
        skipped = {"ops": [], "wm": []}
    results = {"ops": {}, "wm": {}}
    for group, runner in (("ops", _run_ops_tracker), ("wm", _run_wm_tracker)):
        for key in eligible[group]:
            try:
                results[group][key] = runner(key)
            except Exception as exc:
                results[group][key] = {"success": False, "message": str(exc)}

    failures = [
        f"{group.upper()} {key}"
        for group, tracker_results in results.items()
        for key, result in tracker_results.items()
        if not result.get("success")
    ]
    remaining = recent_stale_trackers(datetime.now(IST), max_age_minutes=max_age_minutes)
    remaining = {
        "ops": [key for key in remaining["ops"] if key in requested["ops"] and key in eligible["ops"]],
        "wm": [key for key in remaining["wm"] if key in requested["wm"] and key in eligible["wm"]],
    }
    remaining_keys = [f"{group.upper()} {key}" for group in ("ops", "wm") for key in remaining[group]]
    failures.extend(key for key in remaining_keys if key not in failures)
    return {
        "ok": not failures,
        "reuse_window_minutes": max_age_minutes,
        "reused": {
            "ops": [key for key in requested["ops"] if key not in eligible["ops"]],
            "wm": [key for key in requested["wm"] if key not in eligible["wm"]],
        },
        "refreshed": eligible,
        "skipped_by_schedule": skipped,
        "results": results,
        "failures": failures,
        "error": ("Fresh data unavailable: " + ", ".join(failures)) if failures else None,
    }
