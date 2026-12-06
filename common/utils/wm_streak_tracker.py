# =============================================================================
#  WM AUTOMATION-TRIGGER STREAK TRACKER
#  common/utils/wm_streak_tracker.py
#
#  Persists a "how many consecutive automation runs in a row has this
#  condition held" counter for two Windchill Monitoring alert rules that are
#  explicitly NOT supposed to fire on the first breach:
#    - a WVS job stuck in EXECUTING status across 3+ consecutive scheduler
#      ticks (a genuinely stuck job, not a normal in-flight one)
#    - cadadmin checked-out count staying above threshold across 3+
#      consecutive ticks (a sustained backlog, not a momentary spike)
#
#  "Consecutive automation trigger" means an actual run of
#  windchill_monitoring/module/wm_scheduler.py's hourly tick (_check_and_run)
#  or its manual "Run Now" twin (run_now) — record_wvs_tick()/
#  record_cadadmin_tick() must ONLY ever be called from there. Anything that
#  just reads this state (wm_kpi_service.py, on every dashboard poll) must
#  not advance it, or the streak would race ahead of what "automation
#  trigger" actually means.
# =============================================================================

import json
import logging
from pathlib import Path

log = logging.getLogger("wm_streak_tracker")

_STATE_FILE = Path("data/preferences/command_center_wm_streaks.json")

CADADMIN_STREAK_THRESHOLD = 50


def _load_state():
    try:
        return json.loads(_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(state):
    try:
        _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        _STATE_FILE.write_text(json.dumps(state), encoding="utf-8")
    except Exception as exc:
        log.warning(f"Could not persist WM streak state: {exc}")


def _row_key(r):
    return f"{r.get('queue', '')}|{r.get('job', '')}".strip("|")


def record_wvs_tick(rows: list) -> list:
    """Call once per wm_scheduler automation run, right after
    scrape_wvs_queue_live(). Returns the jobs whose EXECUTING streak has now
    reached 3+ triggers (each with job/queue/name/version/streak)."""
    state = _load_state()
    wvs_streaks = state.get("wvs_jobs", {})

    executing_now = {}
    for r in rows or []:
        if str(r.get("status", "")).strip().upper() != "EXECUTING":
            continue
        key = _row_key(r)
        if not key:
            continue
        executing_now[key] = r

    new_streaks = {}
    stuck = []
    for key, row in executing_now.items():
        prev = wvs_streaks.get(key) or {}
        prev_streak = prev.get("streak", 0) if isinstance(prev, dict) else prev
        streak = prev_streak + 1
        entry = {
            "streak": streak,
            "queue": row.get("queue", ""),
            "job": row.get("job", ""),
            "name": row.get("name", ""),
            "version": row.get("version", ""),
        }
        new_streaks[key] = entry
        if streak >= 3:
            stuck.append(entry)

    state["wvs_jobs"] = new_streaks
    _save_state(state)

    log.info(f"WVS executing streaks: {len(new_streaks)} job(s) tracked, {len(stuck)} at/above 3 triggers")
    return stuck


def record_cadadmin_tick(count: int) -> int:
    """Call once per wm_scheduler automation run, right after
    scrape_cadadmin_checkouts(). Returns the new consecutive-breach streak
    (0 if count is at/under threshold this tick)."""
    state = _load_state()

    if (count or 0) > CADADMIN_STREAK_THRESHOLD:
        streak = state.get("cadadmin_streak", 0) + 1
    else:
        streak = 0

    state["cadadmin_streak"] = streak
    _save_state(state)

    log.info(f"Cadadmin checked-out streak: count={count}, streak={streak}")
    return streak


def get_stuck_wvs_jobs() -> list:
    """Read-only: current jobs at/above the 3-trigger streak, for
    wm_kpi_service.py — does NOT advance anything."""
    state = _load_state()
    stuck = []
    for key, entry in state.get("wvs_jobs", {}).items():
        streak = entry.get("streak", 0) if isinstance(entry, dict) else entry
        if streak >= 3:
            if isinstance(entry, dict):
                stuck.append(entry)
            else:
                queue, _, job = key.partition("|")
                stuck.append({"queue": queue, "job": job, "streak": streak, "name": "", "version": ""})
    return stuck


def get_cadadmin_streak() -> int:
    """Read-only: current cadadmin sustained-breach streak, for
    wm_kpi_service.py — does NOT advance anything."""
    return _load_state().get("cadadmin_streak", 0)
