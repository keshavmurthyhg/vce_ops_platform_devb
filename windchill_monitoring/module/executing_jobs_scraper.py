"""Executing Jobs application-count scraper for Windchill Monitoring.

This alert-only collector is deliberately separate from both the dashboard's
WVS queue scraper and the Ready Jobs application scraper.
"""
from __future__ import annotations

import re
import time

from common.tracker_timing_preferences import tracker_timing
from common.utils.wait_timer_banner import wait_with_timer
from windchill_monitoring.module.edge_manager import build_driver, fresh_edge_for_tracker
from windchill_monitoring.module.ready_jobs_scraper import (
    configured_applications,
    thumbnail_first_applications,
    WVS_JOB_SUMMARY_URL,
    _enter_table_search,
    _select_queue_filter_with_confirmation,
    _switch_to_grid,
    _wait_after_queue_search,
    _wait_for_ready_queue_complete,
    _wait_for_stable_count,
    _ready_count,
)


INDIVIDUAL_SEARCH_READY_THRESHOLD = 5000


def _logical_application_for_queue(
    queue_name: str, applications: tuple[str, ...]
) -> str | None:
    """Map a Windchill worker queue (for example LCREOQUEUE2) to its app."""
    queue = str(queue_name or "").strip()
    # Windchill's executing grid exposes worker-specific physical queue names:
    # an optional leading L/M/H tier, the configured logical queue, then a
    # worker index.
    # Match the whole shape so similarly named queues cannot absorb each other.
    for application in sorted(applications, key=len, reverse=True):
        if application == "THUMBNAIL":
            continue
        if re.fullmatch(
            rf"[LMH]?{re.escape(application)}\d*", queue, flags=re.IGNORECASE
        ):
            return application
    return None


def _executing_counts_from_grid(driver) -> list[dict[str, int | str]]:
    """Scroll the small Executing grid once and group rows by exact queue."""
    scan_script = r"""
        const visible = (el) => {
            const s = getComputedStyle(el), r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0 && s.display !== 'none'
                && s.visibility !== 'hidden';
        };
        const grids = Array.from(document.querySelectorAll('.x-grid3')).filter(visible);
        const grid = grids.find((candidate) =>
            candidate.querySelector('.x-grid3-row, .x-grid3-body'));
        if (!grid) return {rows: [], done: true, scrollTop: 0};
        const headers = Array.from(grid.querySelectorAll(
            '.x-grid3-header .x-grid3-hd-inner'
        )).map((header) => (header.textContent || '').replace(/\s+/g, ' ').trim());
        const queueIndex = headers.findIndex((text) => /^queue$/i.test(text));
        const scroller = grid.querySelector('.x-grid3-scroller') || grid;
        if (arguments[0]) scroller.scrollTop = 0;
        const rows = [];
        for (const row of Array.from(grid.querySelectorAll('.x-grid3-row')).filter(visible)) {
                const cells = Array.from(row.querySelectorAll('td.x-grid3-cell'));
                let queue = queueIndex >= 0 && cells[queueIndex]
                    ? (cells[queueIndex].textContent || '').trim() : '';
                if (!queue) {
                    const queueCell = cells.find((cell) =>
                        /(?:^|-)queue(?:\s|$)/i.test(cell.className || ''));
                    queue = queueCell ? (queueCell.textContent || '').trim() : '';
                }
                if (!queue) continue;
                const thumbnail = Array.from(row.querySelectorAll('img')).some((img) =>
                    /thumb/i.test([
                        img.getAttribute('src') || '', img.getAttribute('alt') || '',
                        img.getAttribute('title') || '', img.getAttribute('ext:qtip') || '',
                        img.getAttribute('qtip') || ''
                    ].join(' ')));
                // ExtJS can recycle or regenerate DOM row ids while a virtual
                // grid scrolls. Cell contents identify the actual job and
                // remain stable across overlapping viewport batches.
                const identity = cells.map((cell) =>
                    (cell.textContent || '').replace(/\s+/g, ' ').trim()
                ).join('|');
                rows.push({identity, queue, thumbnail});
        }
        const before = scroller.scrollTop;
        const maximum = Math.max(0, scroller.scrollHeight - scroller.clientHeight);
        const done = before >= maximum;
        if (!done) scroller.scrollTop = Math.min(maximum,
            before + Math.max(1, scroller.clientHeight * 0.7));
        return {rows, done, scrollTop: scroller.scrollTop};
    """
    found = {}
    previous_scroll_top = None
    reset_to_top = True
    while True:
        result = driver.execute_script(scan_script, reset_to_top) or {}
        reset_to_top = False
        for row in result.get("rows", []):
            found[str(row.get("identity") or len(found))] = row
        scroll_top = result.get("scrollTop")
        if result.get("done") or scroll_top == previous_scroll_top:
            break
        previous_scroll_top = scroll_top
        time.sleep(0.1)
    rows = list(found.values())

    applications = thumbnail_first_applications()
    exact_counts = {application: 0 for application in applications}
    thumbnail_count = 0
    for row in rows:
        queue = str(row.get("queue") or "").strip()
        is_thumbnail = bool(row.get("thumbnail"))
        if is_thumbnail:
            thumbnail_count += 1
        else:
            application = _logical_application_for_queue(queue, applications)
            if application is not None:
                exact_counts[application] += 1
    if "THUMBNAIL" in exact_counts:
        exact_counts["THUMBNAIL"] = thumbnail_count
    return [
        {"application": application, "executing_jobs": exact_counts[application]}
        for application in applications
    ]


def _thumbnail_icon_count(driver) -> int:
    """Count thumbnail jobs by their Windchill job-type icon.

    Thumbnail work is submitted through the normal application queues, so its
    queue cell does not contain ``THUMBNAIL``.  Windchill's icon column is the
    only reliable discriminator (the image URL/tooltip contains ``thumb``).
    """
    value = driver.execute_script(r"""
        const visible = (el) => {
            const s = getComputedStyle(el), r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0 && s.display !== 'none'
                && s.visibility !== 'hidden';
        };
        const grids = Array.from(document.querySelectorAll('.x-grid3'))
            .filter(visible);
        for (const grid of grids) {
            const rows = Array.from(grid.querySelectorAll('.x-grid3-row'));
            if (!rows.length) continue;
            return rows.filter((row) => Array.from(row.querySelectorAll('img'))
                .some((img) => /thumb/i.test([
                    img.getAttribute('src') || '',
                    img.getAttribute('alt') || '',
                    img.getAttribute('title') || '',
                    img.getAttribute('ext:qtip') || '',
                    img.getAttribute('qtip') || ''
                ].join(' ')))).length;
        }
        return 0;
    """)
    return max(0, int(value or 0))


def _verify_zero_thumbnail_count(driver, count: int, timing_tracker: str) -> int:
    """Use exact configured CATIA queue searches when detection found nothing."""
    if count != 0:
        return count
    # Thumbnail work can retain a normal CATIA queue name.  Use the exact
    # queue keys supplied by Monitoring Names; a broad "CATIA" search also
    # matches unrelated configured queues such as CATIAATB/CATIATWXQUEUE.
    source_queues = [
        name for name in configured_applications()
        if name in {"CATIAQUEUE", "CATIAHUGEASM"}
    ]
    thumbnail_count = 0
    for queue_name in source_queues:
        _enter_table_search(driver, queue_name, timing_tracker)
        _wait_after_queue_search(driver, queue_name, timing_tracker)
        thumbnail_count += _thumbnail_icon_count(driver)
    return thumbnail_count


def _adjust_executing_application_count(
    driver, application: str, count: int, thumbnail_count: int
) -> int:
    """Remove thumbnail-icon work from the two CATIA queue buckets."""
    if thumbnail_count <= 0:
        return count
    if application not in {"CATIAQUEUE", "CATIAHUGEASM"}:
        return count
    return max(0, count - _thumbnail_icon_count(driver))


@fresh_edge_for_tracker(WVS_JOB_SUMMARY_URL)
def scrape_executing_jobs_summary() -> dict[str, object]:
    """Return the live top-right Executing total and application counts."""
    driver = build_driver()
    driver.get(WVS_JOB_SUMMARY_URL)
    timing_tracker = "wvs_executing_jobs"
    deadline = time.time() + tracker_timing(timing_tracker, "full_load_timeout")
    while time.time() < deadline:
        try:
            _switch_to_grid(driver)
            break
        except RuntimeError:
            time.sleep(tracker_timing(timing_tracker, "poll_interval"))
    else:
        raise TimeoutError("The WVS Job Summary page did not load.")

    # The grid shell can appear before ExtJS has populated its filter stores.
    # Windchill opens on Ready Jobs. Let that default query fully finish before
    # changing the dropdown; switching while its loading mask is active can
    # close the automation or leave the Executing result incomplete.
    _wait_for_stable_count(
        driver, tracker_timing(timing_tracker, "full_load_timeout"), timing_tracker
    )
    wait_with_timer(
        driver,
        tracker_timing(timing_tracker, "ready_queue_load_wait"),
        "Initial Ready Jobs loading",
    )
    ready_grid_count = _wait_for_ready_queue_complete(
        driver, tracker_timing(timing_tracker, "ready_total_settle_wait"), timing_tracker
    )
    # A missing initial counter is not safe evidence for the viewport path;
    # retain the established per-queue searches in that exceptional case.
    ready_count = (
        _ready_count(driver, ready_grid_count)
        if ready_grid_count is not None
        else INDIVIDUAL_SEARCH_READY_THRESHOLD + 1
    )
    _select_queue_filter_with_confirmation(driver, "Executing Jobs", timing_tracker)
    # Stabilize Executing before searching, but do not use this independent
    # header count for the KPI.  The queue rows below are the source of truth.
    executing_total = _wait_for_stable_count(
        driver, tracker_timing(timing_tracker, "ready_total_settle_wait"), timing_tracker
    )

    if ready_count <= INDIVIDUAL_SEARCH_READY_THRESHOLD:
        counts = _executing_counts_from_grid(driver)
        actual = sum(int(row["executing_jobs"] or 0) for row in counts)
        # A virtualized ExtJS grid may repaint too slowly for one scan. Never
        # publish a partial or duplicated fast-path result: the independent
        # Windchill header count is the integrity check. A mismatch continues
        # into the established per-queue search below.
        if actual == executing_total:
            return {"actual": actual, "details": counts}

    counts = []
    thumbnail_count = 0
    for application in thumbnail_first_applications():
        # ExtJS can rebuild its toolbar after a filter, invalidating the old
        # input element. Reacquire it for every application search.
        _enter_table_search(driver, application, timing_tracker)
        count = _wait_after_queue_search(driver, application, timing_tracker)
        if application == "THUMBNAIL" and count == 0:
            # Use the icon only as a fallback.  Some thumbnail jobs retain an
            # ordinary CATIA queue name, but a nonzero THUMBNAIL
            # queue-name result remains the primary source of truth.
            count = _verify_zero_thumbnail_count(driver, count, timing_tracker)
        if application == "THUMBNAIL":
            thumbnail_count = count
        else:
            count = _adjust_executing_application_count(
                driver, application, count, thumbnail_count
            )
        counts.append({"application": application, "executing_jobs": count})
    actual = sum(int(row["executing_jobs"] or 0) for row in counts)
    return {"actual": actual, "details": counts}


def scrape_executing_job_application_counts() -> list[dict[str, int | str]]:
    """Compatibility API returning only the Executing application rows."""
    return scrape_executing_jobs_summary()["details"]


