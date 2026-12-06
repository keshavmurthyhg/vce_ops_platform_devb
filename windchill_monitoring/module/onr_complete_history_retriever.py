"""One-shot retriever for the complete ONR document Version History.

This is intentionally separate from ``onr_doc_history_scraper``.  The regular
dashboard scraper only needs a recent date window; this retriever walks the
entire virtual Windchill grid and writes one CSV row per document version.

Run from the project root with::

    python -m windchill_monitoring.module.onr_complete_history_retriever
"""

import csv
import os
import re
import shutil
import tempfile
import time
from datetime import date, datetime, timedelta

from selenium.common.exceptions import (
    InvalidSessionIdException,
    NoSuchWindowException,
    WebDriverException,
)

from common.tracker_timing_preferences import tracker_timing
from windchill_monitoring.module import onr_doc_history_scraper as recent_scraper


log = recent_scraper.log
EXPECTED_MINIMUM_ROWS = 1859
MAX_SCROLL_PASSES = 500
MAX_STALLED_PASSES = 12
DATA_SOURCE_TIMEOUT_SECONDS = 15 * 60
OUTPUT_CSV = recent_scraper.ONR_DOC_COMPLETE_HISTORY_CSV
FIELDNAMES = [*recent_scraper.FIELDNAMES, "missed_workdays"]


def annotate_missed_workdays(rows):
    """Add one missed-weekday value to the first row of each calendar date.

    Endpoints are valid update dates and are not counted. For example, the
    dates strictly between Monday 2022-01-03 and Monday 2022-01-10 are Tue-Fri,
    so the newer date receives ``4``. Extra versions on either date receive a
    blank value because one update per calendar date is sufficient.
    """
    result = [dict(row or {}) for row in (rows or [])]
    valid_dates = set()
    for row in result:
        raw = str(row.get("last_modified") or "")[:10]
        try:
            valid_dates.add(date.fromisoformat(raw))
        except ValueError:
            pass

    missed_by_newer_date = {}
    ordered_dates = sorted(valid_dates)
    for older, newer in zip(ordered_dates, ordered_dates[1:]):
        missed = 0
        current = older + timedelta(days=1)
        while current < newer:
            if current.weekday() < 5:
                missed += 1
            current += timedelta(days=1)
        missed_by_newer_date[newer.isoformat()] = missed

    valid_date_strings = {value.isoformat() for value in valid_dates}
    emitted_dates = set()
    for row in result:
        raw = str(row.get("last_modified") or "")[:10]
        if raw and raw in valid_date_strings and raw not in emitted_dates:
            row["missed_workdays"] = missed_by_newer_date.get(raw, 0)
            emitted_dates.add(raw)
        else:
            row["missed_workdays"] = ""
    return result


def _reported_total(text):
    """Extract the total from labels such as ``1 - 25 of 1859 objects``."""
    text = text or ""
    matches = re.findall(r"\bof\s+(?:more\s+than\s+)?(\d+)\s+objects?\b", text, re.I)
    if matches:
        return max(int(value) for value in matches)
    matches = re.findall(r"\(\s*(\d+)\s+objects?\s*\)", text, re.I)
    return max((int(value) for value in matches), default=0)


def _grid_total(scope):
    try:
        return _reported_total(scope.get_attribute("innerText") or scope.text or "")
    except Exception:
        return 0


def _wait_for_data_source(driver, scope, timeout=DATA_SOURCE_TIMEOUT_SECONDS):
    """Wait for Windchill's progressive table loader to finish.

    The grid initially renders 25 rows while its title bar still says
    ``Loading...``. At that point it has no vertical scroll range, so trying to
    scroll merely rereads those same rows. The datasource must finish building
    the complete result set first.
    """
    deadline = time.time() + timeout
    next_log = 0
    while time.time() < deadline:
        loading = False
        try:
            mask = driver.find_element(
                recent_scraper.By.ID,
                "header_version.history.document_titleBarMask",
            )
            loading = recent_scraper._is_displayed_safe(driver, mask)
        except Exception:
            loading = False

        rows_loaded = len(recent_scraper._read_version_rows(driver, scope))
        if not loading:
            return rows_loaded
        if time.time() >= next_log:
            log.info(
                "[OnrCompleteHistory] Windchill datasource still loading; %s rows available",
                rows_loaded,
            )
            next_log = time.time() + 10
        time.sleep(2)
    raise TimeoutError(
        f"Version History datasource was still loading after {timeout // 60} minutes."
    )


def _scroll_one_window(driver, scroller):
    """Move by less than one viewport so no virtual-grid rows are skipped."""
    return driver.execute_script(
        """
        var el = arguments[0];
        var before = el.scrollTop;
        var maximum = Math.max(0, el.scrollHeight - el.clientHeight);
        var step = Math.max(80, Math.floor(el.clientHeight * 0.70));
        el.scrollTop = Math.min(maximum, before + step);
        el.dispatchEvent(new Event('scroll', {bubbles: true}));
        return {before: before, after: el.scrollTop, maximum: maximum};
        """,
        scroller,
    )


def _collect_all_rows(driver, scope, target_rows, max_passes=MAX_SCROLL_PASSES):
    """Traverse the complete buffered grid and return unique version rows."""
    collected = {}
    stalled = 0

    def merge_visible():
        added = 0
        for row in recent_scraper._read_version_rows(driver, scope):
            version = (row.get("version") or "").strip()
            if version and version not in collected:
                collected[version] = row
                added += 1
        return added

    merge_visible()
    scroller = recent_scraper._get_grid_scroller(driver, scope)
    if scroller is None:
        raise RuntimeError("Could not find the Version History grid scroller.")

    for pass_number in range(1, max_passes + 1):
        if len(collected) >= target_rows:
            break

        position = _scroll_one_window(driver, scroller)
        moved = position and position.get("after", 0) > position.get("before", 0)
        time.sleep(0.75)
        added = merge_visible()

        log.info(
            "[OnrCompleteHistory] pass %s/%s: +%s rows; %s/%s collected",
            pass_number, max_passes, added, len(collected), target_rows,
        )
        if added:
            stalled = 0
        else:
            stalled += 1

        at_bottom = bool(position and position.get("after") >= position.get("maximum"))
        if (not moved or at_bottom) and stalled >= MAX_STALLED_PASSES:
            break

    return recent_scraper._sort_rows_by_version_desc(list(collected.values()))


def _write_complete_csv(rows, total_versions, output_path=OUTPUT_CSV):
    """Atomically replace the dedicated full-history CSV."""
    output_path = os.path.abspath(output_path)
    output_dir = os.path.dirname(output_path)
    os.makedirs(output_dir, exist_ok=True)
    captured_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    temp_path = None
    try:
        fd, temp_path = tempfile.mkstemp(
            prefix="onr_complete_", suffix=".csv", dir=output_dir
        )
        with os.fdopen(fd, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDNAMES, extrasaction="ignore")
            writer.writeheader()
            for source in annotate_missed_workdays(rows):
                row = dict(source)
                row["total_versions"] = total_versions
                row["captured_at"] = captured_at
                writer.writerow(row)
        try:
            os.replace(temp_path, output_path)
        except PermissionError:
            # Some Windows deployments allow the CSV contents to be updated
            # while denying rename/delete sharing on the existing file. The
            # fully-written temp file still protects us from generating data
            # incrementally; copy it over only after it has closed cleanly.
            shutil.copyfile(temp_path, output_path)
            os.unlink(temp_path)
        temp_path = None
    finally:
        if temp_path and os.path.exists(temp_path):
            try:
                os.unlink(temp_path)
            except OSError:
                pass
    return output_path


def _retrieve_locked(output_path, expected_minimum):
    driver = recent_scraper._build_driver()
    if not recent_scraper._ensure_valid_window(driver):
        return {"success": False, "rows": 0, "message": "No valid Edge window available."}

    recent_scraper._find_or_open_onr_tab(driver)
    recent_scraper._click_text_if_present(driver, "History", timeout=10)
    time.sleep(2)
    recent_scraper._click_text_if_present(driver, "Version History", timeout=5)
    time.sleep(1.5)

    timeout = tracker_timing("onr_doc", "version_rows_timeout")
    scope, initial_rows, _ = recent_scraper._wait_for_version_rows(
        driver,
        timeout=timeout,
        poll_interval=tracker_timing("onr_doc", "version_rows_poll_interval"),
    )
    if scope is None or not initial_rows:
        recent_scraper._save_debug_snapshot(driver, "onr_complete_history_no_rows")
        return {"success": False, "rows": 0, "message": "Version History grid did not load."}

    loaded_rows = _wait_for_data_source(driver, scope)
    reported_total = _grid_total(scope)
    target_rows = max(int(expected_minimum), reported_total)
    log.info(
        "[OnrCompleteHistory] datasource ready; loaded=%s, reported=%s, required=%s",
        loaded_rows, reported_total, target_rows,
    )
    rows = _collect_all_rows(driver, scope, target_rows)

    # Never replace a good full-history artifact with an incomplete traversal.
    if len(rows) < target_rows:
        recent_scraper._save_debug_snapshot(driver, "onr_complete_history_incomplete")
        return {
            "success": False,
            "rows": len(rows),
            "total_versions": reported_total,
            "message": f"Retrieved {len(rows)} of {target_rows} required rows; CSV was not written.",
        }

    csv_path = _write_complete_csv(rows, reported_total or len(rows), output_path)
    return {
        "success": True,
        "rows": len(rows),
        "total_versions": reported_total or len(rows),
        "csv_path": csv_path,
        "message": f"Complete ONR history saved: {len(rows)} rows.",
    }


def retrieve_complete_onr_history(output_path=OUTPUT_CSV,
                                  expected_minimum=EXPECTED_MINIMUM_ROWS):
    """Retrieve all ONR versions and save them to a dedicated CSV."""
    from windchill_monitoring.module.edge_manager import AUTOMATION_LOCK

    timeout = tracker_timing("onr_doc", "automation_lock_timeout")
    if not AUTOMATION_LOCK.acquire(timeout=timeout):
        return {
            "success": False,
            "rows": 0,
            "message": "Another Windchill browser automation is currently running.",
        }
    try:
        return _retrieve_locked(output_path, max(1, int(expected_minimum)))
    except (InvalidSessionIdException, WebDriverException, NoSuchWindowException) as exc:
        log.warning("[OnrCompleteHistory] Edge session error: %s", exc)
        return {"success": False, "rows": 0, "message": f"Edge session error: {exc}"}
    except Exception as exc:
        log.error("[OnrCompleteHistory] retrieval failed: %s", exc, exc_info=True)
        return {"success": False, "rows": 0, "message": str(exc)}
    finally:
        AUTOMATION_LOCK.release()


if __name__ == "__main__":
    result = retrieve_complete_onr_history()
    print(result["message"])
    if not result.get("success"):
        raise SystemExit(1)
