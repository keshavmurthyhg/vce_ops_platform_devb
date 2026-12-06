"""Persist collector timestamps and expose the live scheduled-run state."""
from copy import deepcopy
from datetime import datetime, timezone
from threading import Lock

from common.utils.preferences import load_preferences, save_preferences


_run_lock = Lock()
_scheduled_run = {"active": False, "trackers": [], "completed": [], "errors": {}}


def begin_scheduled_run(trackers):
    """Start one visible scheduler cycle with an explicit ordered step list."""
    global _scheduled_run
    with _run_lock:
        _scheduled_run = {
            "active": True,
            "started_at": datetime.now(timezone.utc).isoformat(),
            "trackers": list(trackers),
            "current": None,
            "completed": [],
            "errors": {},
        }


def start_scheduled_tracker(tracker):
    with _run_lock:
        if _scheduled_run.get("active"):
            _scheduled_run["current"] = tracker


def finish_scheduled_tracker(tracker, error=None, data=None):
    """Publish a tracker's completion (and optional fresh result) immediately.

    Keeping the small result payload in memory lets dashboard clients render a
    completed tracker while later trackers in the same scheduler cycle are
    still running.  The CSV remains the durable source of truth.
    """
    with _run_lock:
        if not _scheduled_run.get("active"):
            return
        if tracker not in _scheduled_run["completed"]:
            _scheduled_run["completed"].append(tracker)
        if error:
            _scheduled_run["errors"][tracker] = str(error)
        if data is not None:
            _scheduled_run.setdefault("results", {})[tracker] = deepcopy(data)
        _scheduled_run["current"] = None


def finish_scheduled_run():
    with _run_lock:
        if _scheduled_run.get("active"):
            _scheduled_run["active"] = False
            _scheduled_run["finished_at"] = datetime.now(timezone.utc).isoformat()
            _scheduled_run["current"] = None


def scheduled_run_state():
    with _run_lock:
        return deepcopy(_scheduled_run)


def record_tracker_completion(tracker, completed_at=None):
    """Record one collector immediately, before the next collector starts."""
    timestamp = completed_at or datetime.now(timezone.utc).isoformat()
    save_preferences("wm_scheduler", {
        "last_run": timestamp,
        "tracker_last_runs": {tracker: timestamp},
    })
    return timestamp


def tracker_last_runs():
    return load_preferences("wm_scheduler", {}).get("tracker_last_runs", {})
