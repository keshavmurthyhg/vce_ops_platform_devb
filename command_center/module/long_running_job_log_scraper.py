"""Download WVS logs for jobs that remained EXECUTING across hourly runs.

This alert-only scraper is intentionally independent of the regular WVS queue
collector and the Ready/Executing summary collectors.  It is invoked only
after the critical-alert engine identifies a long-running job.
"""
from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

from selenium.webdriver.common.by import By

from common.tracker_timing_preferences import tracker_timing
from windchill_monitoring.module.edge_manager import build_driver, fresh_edge_for_tracker
from command_center.module.ready_jobs_scraper import (
    WVS_JOB_SUMMARY_URL,
    _enter_search,
    _search_input,
    _switch_to_grid,
    _wait_for_stable_count,
    _wait_select_queue_filter,
)

ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT / "outputs" / "command_center" / "wvs_job-logs"
from common.utils.directory_preferences import directory_path

NATIVE_DOWNLOAD_DIR = directory_path("command_center_download")


def _job_lookup(row: dict) -> str:
    """Use the WVS Number shown in Search in table, then fall back to Job."""
    for key in ("number", "Number", "job", "Job"):
        value = str(row.get(key) or "").strip()
        if value:
            return value.split(".", 1)[0] if key.casefold() == "number" else value
    return ""


def _safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("._") or "wvs-job"


def _visible_rows(driver):
    # Selenium's bundled isDisplayed JavaScript is incompatible with some
    # Edge 157 builds (``computedStyleCache.set is not a function``).  Keep
    # the check in the page, as the other WVS collectors do.
    return driver.execute_script(r"""
        return Array.from(document.querySelectorAll('.x-grid3-row,.x-grid-row'))
            .filter((el) => {
                const s = getComputedStyle(el), r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0 && s.display !== 'none'
                    && s.visibility !== 'hidden';
            });
    """)


def _click_matching_row(driver, lookup: str) -> None:
    rows = _visible_rows(driver)
    exact = [row for row in rows if lookup in re.sub(r"\s+", " ", row.text or "")]
    if len(exact) != 1:
        raise RuntimeError(
            f"Expected one WVS row for {lookup}, found {len(exact)}."
        )
    driver.execute_script("arguments[0].scrollIntoView({block:'center'});", exact[0])
    # Use WebDriver's native pointer event on a data cell.  ExtJS3 listens for
    # delegated row-mousedown events whose target must be inside a grid cell;
    # ``HTMLElement.click()`` on the outer row does not select the record.
    cells = exact[0].find_elements(By.CSS_SELECTOR, ".x-grid3-cell-inner, .x-grid-cell-inner, td")
    target = next(
        (cell for cell in cells if lookup in re.sub(r"\s+", " ", cell.text or "")),
        cells[1] if len(cells) > 1 else (cells[0] if cells else exact[0]),
    )
    target.click()


def _save_button(driver):
    return driver.execute_script(r"""
        const visible = (el) => {
            const s = getComputedStyle(el), r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0 && s.display !== 'none'
                && s.visibility !== 'hidden';
        };
        const candidates = Array.from(document.querySelectorAll(
            'button,input[type="button"],input[type="submit"],a,[role="button"],.x-btn'
        ));
        return candidates.find((el) => visible(el) && /save\s+job\s+log/i.test(
            el.innerText || el.value || el.textContent || el.title || ''
        )) || null;
    """)


def _wait_for_save_button(driver, timeout: float):
    deadline = time.time() + timeout
    while time.time() < deadline:
        button = _save_button(driver)
        if button:
            return button
        time.sleep(max(0.2, tracker_timing("wvs", "poll_interval")))
    raise TimeoutError("Save Job Log did not appear after selecting the WVS row.")


def _snapshot(folder: Path) -> dict[Path, tuple[int, int]]:
    return {
        path: (path.stat().st_mtime_ns, path.stat().st_size)
        for path in folder.iterdir() if path.is_file() and not path.name.endswith(".crdownload")
    }


def _wait_for_download(folder: Path, before: dict, timeout: float) -> Path:
    deadline = time.time() + timeout
    candidate = None
    stable_size = None
    stable_reads = 0
    while time.time() < deadline:
        partials = list(folder.glob("*.crdownload"))
        changed = []
        for path in folder.iterdir():
            if not path.is_file() or path.name.endswith(".crdownload"):
                continue
            stat = path.stat()
            if path not in before or (stat.st_mtime_ns, stat.st_size) != before[path]:
                changed.append(path)
        if not partials and changed:
            newest = max(changed, key=lambda item: item.stat().st_mtime_ns)
            size = newest.stat().st_size
            if newest == candidate and size == stable_size and size > 0:
                stable_reads += 1
                if stable_reads >= 2:
                    return newest
            else:
                candidate, stable_size, stable_reads = newest, size, 0
        time.sleep(0.5)
    raise TimeoutError("WVS job-log download did not complete.")


@fresh_edge_for_tracker(WVS_JOB_SUMMARY_URL)
def scrape_wvs_job_logs(
    jobs: list[dict], output_dir: str | Path = OUTPUT_DIR,
    *, queue_filter: str = "Executing Jobs",
) -> list[Path]:
    """Download the supplied jobs from one WVS Job Summary filter."""
    targets = [(row, _job_lookup(row)) for row in jobs]
    targets = [(row, lookup) for row, lookup in targets if lookup]
    if not targets:
        return []

    native_folder = NATIVE_DOWNLOAD_DIR
    native_folder.mkdir(parents=True, exist_ok=True)
    folder = Path(output_dir)
    folder.mkdir(parents=True, exist_ok=True)
    driver = build_driver()
    driver.get(WVS_JOB_SUMMARY_URL)
    deadline = time.time() + tracker_timing("wvs", "full_load_timeout")
    while time.time() < deadline:
        try:
            _switch_to_grid(driver)
            break
        except RuntimeError:
            time.sleep(tracker_timing("wvs", "poll_interval"))
    else:
        raise TimeoutError("The WVS Job Summary page did not load.")

    _wait_for_stable_count(driver, tracker_timing("wvs", "full_load_timeout"))
    _wait_select_queue_filter(driver, queue_filter)
    _wait_for_stable_count(driver, tracker_timing("wvs", "filter_timeout"))

    downloaded = []
    for _row, lookup in targets:
        _enter_search(_search_input(driver), lookup)
        count = _wait_for_stable_count(driver, tracker_timing("wvs", "filter_timeout"))
        if count != 1:
            raise RuntimeError(f"Search in table returned {count} rows for WVS job {lookup}.")
        _click_matching_row(driver, lookup)
        button = _wait_for_save_button(driver, tracker_timing("wvs", "filter_timeout"))
        before = _snapshot(native_folder)
        # Use the native WebDriver click so Windchill receives the complete
        # pointer sequence on the actual ExtJS button, not a synthetic click
        # on a nested text span.
        button.click()
        path = _wait_for_download(
            native_folder, before, tracker_timing("wvs", "full_load_timeout")
        )
        suffix = path.suffix or ".log"
        filter_name = _safe_name(queue_filter.casefold().replace(" jobs", ""))
        destination = folder / f"wvs_{filter_name}_job_{_safe_name(lookup)}{suffix}"
        if destination.exists():
            destination.unlink()
        shutil.move(str(path), str(destination))
        downloaded.append(destination)
    return downloaded


def scrape_long_running_job_logs(
    jobs: list[dict], output_dir: str | Path = OUTPUT_DIR,
) -> list[Path]:
    """Download exact logs for jobs that remain in the Executing filter."""
    return scrape_wvs_job_logs(jobs, output_dir, queue_filter="Executing Jobs")


def scrape_failed_job_logs(
    jobs: list[dict], output_dir: str | Path = OUTPUT_DIR,
) -> list[Path]:
    """Download exact logs for the selected recent jobs in the Failed filter."""
    return scrape_wvs_job_logs(jobs, output_dir, queue_filter="Failed Jobs")
