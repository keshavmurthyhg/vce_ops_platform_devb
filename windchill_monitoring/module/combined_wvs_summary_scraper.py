"""Single-session Ready and Executing WVS summary collector.

The detailed legacy collector remains responsible for failed jobs, job rows,
and CSV history.  This module replaces the two separate summary browser
lifecycles and can also service either standalone automation trigger.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from common.tracker_timing_preferences import tracker_timing
from common.utils.wait_timer_banner import clear_wait_timer, show_wait_timer
from windchill_monitoring.module.edge_manager import build_driver, fresh_edge_for_tracker
from windchill_monitoring.module.executing_jobs_scraper import (
    INDIVIDUAL_SEARCH_READY_THRESHOLD,
    _adjust_executing_application_count,
    _executing_counts_from_grid,
    _verify_zero_thumbnail_count,
)
from windchill_monitoring.module.ready_jobs_scraper import (
    WVS_JOB_SUMMARY_URL,
    _collect_ready_application_counts,
    _enter_table_search,
    _grid_count,
    _grid_count_progress,
    _loading,
    _ready_count,
    _select_queue_filter_with_confirmation,
    _switch_to_grid,
    _wait_after_queue_search,
    thumbnail_first_applications,
)


def _current_queue_filter(driver) -> str:
    """Return the visible Ready/Executing dropdown label, when available."""
    value = driver.execute_script(r"""
        const clean = (value) => String(value || '').replace(/\s+/g, ' ').trim();
        for (const select of document.querySelectorAll('select')) {
            const option = select.options && select.options[select.selectedIndex];
            const text = clean(option && option.text);
            if (/^(Ready|Executing) Jobs$/i.test(text)) return text;
        }
        if (typeof Ext !== 'undefined' && Ext.ComponentQuery) {
            for (const combo of Ext.ComponentQuery.query('combo')) {
                const text = clean(
                    (combo.getRawValue && combo.getRawValue())
                    || (combo.getDisplayValue && combo.getDisplayValue())
                );
                if (/^(Ready|Executing) Jobs$/i.test(text)) return text;
            }
        }
        for (const input of document.querySelectorAll('input')) {
            const text = clean(input.value);
            if (/^(Ready|Executing) Jobs$/i.test(text)) return text;
        }
        return '';
    """)
    return str(value or "").strip()


def _visible_table_count(driver) -> int:
    value = driver.execute_script(r"""
        const visible = (el) => {
            const s = getComputedStyle(el), r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0 && s.display !== 'none'
                && s.visibility !== 'hidden';
        };
        const grid = Array.from(document.querySelectorAll('.x-grid3')).find(visible);
        return grid ? Array.from(grid.querySelectorAll('.x-grid3-row')).filter(visible).length : 0;
    """)
    return max(0, int(value or 0))


def _wait_for_grid_stable(driver, tracker: str, label: str) -> int:
    """Stop the timer once spinner, header count, and rendered rows stabilize."""
    timeout = tracker_timing(tracker, "ready_total_settle_wait")
    poll = max(0.2, tracker_timing(tracker, "poll_interval"))
    deadline = time.time() + timeout
    previous = None
    stable = 0
    latest = None
    show_wait_timer(driver, timeout, label)
    try:
        while time.time() < deadline:
            count = _grid_count(driver)
            rows = _visible_table_count(driver)
            progress = _grid_count_progress(driver)
            progress_complete = progress is None or progress[0] >= progress[1]
            state = (count, rows, progress)
            explicit_result = count is not None and (count > 0 or rows == 0)
            if (not _loading(driver) and progress_complete and explicit_result
                    and state == previous):
                stable += 1
                if stable >= 2:
                    return int(count)
            else:
                stable = 0
            previous = state if not _loading(driver) else None
            latest = count
            time.sleep(poll)
    finally:
        clear_wait_timer(driver)
    if latest is None:
        raise TimeoutError(f"The {label} count did not stabilize.")
    return int(latest)


def _wait_for_grid_shell(driver, tracker: str) -> None:
    deadline = time.time() + tracker_timing(tracker, "full_load_timeout")
    while time.time() < deadline:
        try:
            _switch_to_grid(driver)
            return
        except RuntimeError:
            time.sleep(max(0.2, tracker_timing(tracker, "poll_interval")))
    raise TimeoutError("The WVS Job Summary page did not load.")


def _ensure_filter(driver, label: str, tracker: str) -> None:
    if _current_queue_filter(driver).casefold() == label.casefold():
        return
    _select_queue_filter_with_confirmation(driver, label, tracker)


def _collect_executing_individually(driver, tracker: str) -> dict[str, object]:
    counts = []
    thumbnail_count = 0
    for application in thumbnail_first_applications():
        _enter_table_search(driver, application, tracker)
        count = _wait_after_queue_search(driver, application, tracker)
        if application == "THUMBNAIL" and count == 0:
            count = _verify_zero_thumbnail_count(driver, count, tracker)
        if application == "THUMBNAIL":
            thumbnail_count = count
        else:
            count = _adjust_executing_application_count(
                driver, application, count, thumbnail_count
            )
        counts.append({"application": application, "executing_jobs": count})
    return {
        "actual": sum(int(row["executing_jobs"] or 0) for row in counts),
        "details": counts,
    }


@fresh_edge_for_tracker(WVS_JOB_SUMMARY_URL)
def scrape_wvs_summaries(
    *, include_ready: bool = True, include_executing: bool = True
) -> dict[str, object]:
    """Collect requested summaries in one Edge window and one page load."""
    if not include_ready and not include_executing:
        return {}
    driver = build_driver()
    driver.get(WVS_JOB_SUMMARY_URL)
    tracker = "wvs_ready_jobs" if include_ready else "wvs_executing_jobs"
    _wait_for_grid_shell(driver, tracker)

    result: dict[str, object] = {}
    captured_at = datetime.now(timezone.utc).isoformat()
    ready_total = None
    if include_ready:
        _ensure_filter(driver, "Ready Jobs", "wvs_ready_jobs")
        ready_grid_count = _wait_for_grid_stable(
            driver, "wvs_ready_jobs", "Ready Jobs total count"
        )
        ready_total = _ready_count(driver, ready_grid_count)
        ready_counts = _collect_ready_application_counts(
            driver, allow_early_zero=True
        )
        ready_actual = sum(int(row["ready_jobs"] or 0) for row in ready_counts)
        if ready_actual != ready_total:
            ready_counts = _collect_ready_application_counts(
                driver, allow_early_zero=False
            )
            ready_actual = sum(int(row["ready_jobs"] or 0) for row in ready_counts)
        result["ready"] = {
            "actual": ready_actual, "details": ready_counts,
            "captured_at": captured_at,
        }

    if include_executing:
        # In Executing-only mode this happens immediately after the grid shell
        # appears; no Ready-table stabilization is performed first.
        _ensure_filter(driver, "Executing Jobs", "wvs_executing_jobs")
        executing_total = _wait_for_grid_stable(
            driver, "wvs_executing_jobs", "Executing Jobs total count"
        )
        if ready_total is None or ready_total <= INDIVIDUAL_SEARCH_READY_THRESHOLD:
            executing_counts = _executing_counts_from_grid(driver)
            executing_actual = sum(
                int(row["executing_jobs"] or 0) for row in executing_counts
            )
            if executing_actual == executing_total:
                result["executing"] = {
                    "actual": executing_actual,
                    "details": executing_counts,
                    "captured_at": captured_at,
                }
            else:
                result["executing"] = _collect_executing_individually(
                    driver, "wvs_executing_jobs"
                )
        else:
            result["executing"] = _collect_executing_individually(
                driver, "wvs_executing_jobs"
            )
        result["executing"].setdefault("captured_at", captured_at)
    return result


def scrape_ready_jobs_summary() -> dict[str, object]:
    return scrape_wvs_summaries(include_ready=True, include_executing=False)["ready"]


def scrape_executing_jobs_summary() -> dict[str, object]:
    return scrape_wvs_summaries(include_ready=False, include_executing=True)["executing"]

