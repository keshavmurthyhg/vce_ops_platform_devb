"""Download and retain WVS statistics by authoring application.

This module deliberately builds on the proven worker-statistics helpers.  The
legacy/manual and automatic scraper modules remain untouched and available for
rollback; only the route selects this enhanced collector.
"""

from __future__ import annotations

import csv
import re
import shutil
import tempfile
import time
import zipfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo
from selenium.webdriver.common.by import By

from common.tracker_timing_preferences import tracker_timing
from windchill_monitoring.module import wvs_stats_scraper_auto as worker_auto
from windchill_monitoring.module.wvs_stats_scraper import (
    _build_driver,
    parse_stats_from_frame,
    save_worker_history,
)


DOWNLOAD_DIR = Path(
    r"C:\Users\a447927\OneDrive - Volvo Group\Keshava\Downloads\ops_downloads\authoring-app"
)
NATIVE_DOWNLOAD_DIR = Path.home() / "Downloads"
HISTORY_XLSX = Path("data") / "history" / "authoring_app_statistics_history.xlsx"
SHEET_NAME = "Authoring App Statistics"
TABLE_NAME = "AuthoringAppStatistics"
HEADERS = [
    "Captured At",
    "Report Date",
    "Authoring Application",
    "Worker Type",
    "Total Jobs",
    "Failed Jobs",
    "Successful Jobs",
    "% Failed Jobs",
    "% Successful Jobs",
    "Source File",
]
CSV_HEADERS = [
    "authoring application",
    "worker type",
    "total jobs",
    "failed jobs",
    "successful jobs",
    "% failed jobs",
    "% successful jobs",
]


def _configure_downloads(driver, download_dir: Path = DOWNLOAD_DIR) -> None:
    download_dir.mkdir(parents=True, exist_ok=True)
    params = {"behavior": "allow", "downloadPath": str(download_dir.resolve())}
    try:
        driver.execute_cdp_cmd("Browser.setDownloadBehavior", params)
    except Exception:
        driver.execute_cdp_cmd("Page.setDownloadBehavior", params)


def _click_save_statistics(driver, stats_handle) -> bool:
    """Use the result page's native Save statistics control."""
    driver.switch_to.window(stats_handle)
    driver.switch_to.default_content()
    try:
        driver.switch_to.frame(driver.find_element(By.NAME, "pubstatisticslist"))
    except Exception:
        try:
            driver.switch_to.frame(1)
        except Exception:
            driver.switch_to.default_content()
            return False

    selectors = (
        "[onclick*='saveascsv']",
        "[title*='Save job statistics']",
        "[title='Save statistics']",
    )
    try:
        # The full worker-grid reader scrolls this document and its ExtJS
        # scrollers.  Keep this action deterministic even after a prior manual
        # scroll by restoring the Save statistics toolbar before clicking it.
        driver.execute_script("""
            window.scrollTo(0, 0);
            document.querySelectorAll('.x-grid3-scroller').forEach(
                scroller => { scroller.scrollTop = 0; }
            );
        """)
        # The JSP renders a duplicate empty anchor before the visible toolbar
        # anchor.  Its visible IMG is the actual pointer target used by a user;
        # click that child natively and let the event bubble to saveascsv().
        save_icons = driver.find_elements(
            By.CSS_SELECTOR,
            "img[alt*='Save job statistics'],img[title*='Save job statistics']",
        )
        for icon in save_icons:
            try:
                icon_data = driver.execute_script("""
                    const icon = arguments[0];
                    const control = icon.closest('a,button,[role="button"]') || icon;
                    const rect = icon.getBoundingClientRect();
                    let x = rect.left + rect.width / 2;
                    let y = rect.top + rect.height / 2;
                    let current = window;
                    while (current.frameElement) {
                      const frameRect = current.frameElement.getBoundingClientRect();
                      x += frameRect.left;
                      y += frameRect.top;
                      current = current.parent;
                    }
                    return {
                      visible: rect.width > 0 && rect.height > 0,
                      x, y,
                      metadata: {
                        clickTarget: icon.tagName,
                        tag: control.tagName,
                        id: control.id || '',
                        className: control.className || '',
                        onclick: control.getAttribute('onclick') || '',
                        iconTitle: icon.title || '',
                        outer: control.outerHTML.slice(0, 1000)
                      }
                    };
                """, icon)
                if not icon_data.get("visible"):
                    continue
                metadata = icon_data["metadata"]
                print(f"[AuthoringAppStats] Save statistics control: {metadata}")
                # Selenium's Edge 157 visibility atom fails on this legacy JSP
                # (computedStyleCache.set error).  Dispatch a real CDP pointer
                # click at the visible IMG, which bubbles to the anchor's
                # saveascsv() handler just like a manual mouse click.
                driver.switch_to.default_content()
                x, y = icon_data["x"], icon_data["y"]
                driver.execute_cdp_cmd("Input.dispatchMouseEvent", {
                    "type": "mouseMoved", "x": x, "y": y,
                })
                driver.execute_cdp_cmd("Input.dispatchMouseEvent", {
                    "type": "mousePressed", "x": x, "y": y,
                    "button": "left", "clickCount": 1,
                })
                driver.execute_cdp_cmd("Input.dispatchMouseEvent", {
                    "type": "mouseReleased", "x": x, "y": y,
                    "button": "left", "clickCount": 1,
                })
                return True
            except Exception as exc:
                print(f"[AuthoringAppStats] Native Save statistics icon click failed: {exc}")

        # Live Windchill inspection identifies this as an HTML anchor:
        # <a id="saveVisPubStats:IconLink" onclick="saveascsv()">.  Prefer a
        # genuine Selenium click on that exact control so the legacy form
        # submit has the same trusted pointer path as a manual click.
        exact_controls = driver.find_elements(By.ID, "saveVisPubStats:IconLink")
        for element in exact_controls:
            try:
                metadata = driver.execute_script("""
                    const element = arguments[0];
                    return {
                      tag: element.tagName,
                      type: element.type || '',
                      id: element.id || '',
                      className: element.className || '',
                      title: element.title || '',
                      onclick: element.getAttribute('onclick') || '',
                      outer: element.outerHTML.slice(0, 1000)
                    };
                """, element)
                print(f"[AuthoringAppStats] Save statistics control: {metadata}")
                driver.execute_script(
                    "arguments[0].scrollIntoView({block:'center', inline:'nearest'});",
                    element,
                )
                element.click()
                return True
            except Exception as exc:
                print(f"[AuthoringAppStats] Native Save statistics click failed: {exc}")

        for selector in selectors:
            for element in driver.find_elements(By.CSS_SELECTOR, selector):
                try:
                    if element.is_displayed():
                        metadata = driver.execute_script("""
                            const element = arguments[0];
                            return {
                              tag: element.tagName,
                              type: element.type || '',
                              id: element.id || '',
                              title: element.title || '',
                              onclick: element.getAttribute('onclick') || ''
                            };
                        """, element)
                        print(f"[AuthoringAppStats] Save statistics control: {metadata}")
                        driver.execute_script(
                            "arguments[0].scrollIntoView({block:'center', inline:'nearest'});",
                            element,
                        )
                        element.click()
                        return True
                except Exception:
                    continue
        # Some Windchill themes put the click handler on an image/link whose
        # accessible text is only available through an ancestor.
        for element in driver.find_elements(
            By.XPATH,
            "//*[normalize-space(text())='Save statistics' or "
            "normalize-space(@value)='Save statistics' or "
            "contains(normalize-space(@title),'Save job statistics')]",
        ):
            try:
                metadata = driver.execute_script("""
                    const leaf = arguments[0];
                    const element = leaf.closest(
                        'button,a,input,[role="button"],.x-btn,.x-toolbar-cell'
                    ) || leaf;
                    return {
                      tag: element.tagName,
                      type: element.type || '',
                      id: element.id || '',
                      className: element.className || '',
                      title: element.title || '',
                      onclick: element.getAttribute('onclick') || '',
                      outer: element.outerHTML.slice(0, 1000)
                    };
                """, element)
                print(f"[AuthoringAppStats] Save statistics control: {metadata}")
                driver.execute_script(
                    """
                    const leaf = arguments[0];
                    const target = leaf.closest(
                        'button,a,input,[role="button"],.x-btn,.x-toolbar-cell'
                    ) || leaf;
                    target.scrollIntoView({block:'center', inline:'nearest'});
                    target.click();
                    """,
                    element,
                )
                return True
            except Exception:
                continue
        return False
    finally:
        driver.switch_to.default_content()


def _summary_table_loaded(driver, stats_handle) -> bool:
    """Detect application rows without traversing or scrolling either grid."""
    driver.switch_to.window(stats_handle)
    driver.switch_to.default_content()
    try:
        driver.switch_to.frame(driver.find_element(By.NAME, "pubstatisticslist"))
    except Exception:
        try:
            driver.switch_to.frame(1)
        except Exception:
            driver.switch_to.default_content()
            return False
    try:
        return bool(driver.execute_script("""
            const grid = document.querySelector('div.x-grid3');
            if (!grid) return false;
            return Array.from(grid.querySelectorAll('div.x-grid3-row')).some(row => {
                const cells = Array.from(row.querySelectorAll('.x-grid3-cell-inner'))
                    .map(cell => (cell.innerText || cell.textContent || '').trim());
                return cells.length >= 5 && cells.slice(2, 5).some(
                    value => /^\\s*[\\d,]+\\s*$/.test(value)
                );
            });
        """))
    except Exception:
        return False
    finally:
        driver.switch_to.default_content()


def _wait_for_summary_table(driver, stats_handle, timeout: float) -> bool:
    """Stop the configured wait as soon as the application table is ready."""
    from common.utils.wait_timer_banner import show_wait_timer, clear_wait_timer

    driver.switch_to.window(stats_handle)
    driver.switch_to.default_content()
    show_wait_timer(driver, timeout, "Statistics")
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            if _summary_table_loaded(driver, stats_handle):
                return True
            time.sleep(0.5)
        return _summary_table_loaded(driver, stats_handle)
    finally:
        driver.switch_to.window(stats_handle)
        driver.switch_to.default_content()
        clear_wait_timer(driver)


def _wait_for_download(
    download_dir: Path,
    existing,
    timeout: float = 60,
) -> Path:
    deadline = time.monotonic() + timeout
    last = None
    stable_size = None
    while time.monotonic() < deadline:
        candidates = []
        for path in download_dir.iterdir():
            if not path.is_file() or path.suffix.casefold() not in {".zip", ".csv"}:
                continue
            previous_mtime = existing.get(path) if isinstance(existing, dict) else None
            if path not in existing or (
                previous_mtime is not None and path.stat().st_mtime_ns > previous_mtime
            ):
                candidates.append(path)
        partials = list(download_dir.glob("*.crdownload"))
        if candidates and not partials:
            candidate = max(candidates, key=lambda path: path.stat().st_mtime_ns)
            size = candidate.stat().st_size
            if candidate == last and size == stable_size and size > 0:
                return candidate
            last, stable_size = candidate, size
        time.sleep(0.25)
    raise TimeoutError(f"Save statistics did not produce a ZIP/CSV in {download_dir}")


def _wait_for_csv(download_dir: Path, existing: set[Path], timeout: float = 60) -> Path:
    """Backward-compatible name; Windchill may return either ZIP or CSV."""
    return _wait_for_download(download_dir, existing, timeout)


def _archive_download(source: Path, destination_dir: Path = DOWNLOAD_DIR) -> Path:
    """Move the native browser download under an OPS-standard unique name."""
    destination_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%d%b%Y_%H%MIST")
    destination = destination_dir / f"authoring_app_statistics_{stamp}{source.suffix.lower()}"
    counter = 2
    while destination.exists():
        destination = destination_dir / (
            f"authoring_app_statistics_{stamp}_{counter}{source.suffix.lower()}"
        )
        counter += 1
    return Path(shutil.move(str(source), str(destination)))


def _statistics_csv(downloaded: Path, temporary_dir: Path) -> Path:
    if downloaded.suffix.casefold() == ".csv":
        return downloaded
    if downloaded.suffix.casefold() != ".zip":
        raise ValueError(f"Unsupported statistics download: {downloaded.name}")
    with zipfile.ZipFile(downloaded) as archive:
        members = [name for name in archive.namelist() if name.casefold().endswith(".csv")]
        if not members:
            raise ValueError(f"No CSV was found inside {downloaded.name}")
        member = members[0]
        archive.extract(member, temporary_dir)
        return temporary_dir / member


def _read_csv_rows(csv_path: Path) -> list[list[str]]:
    raw = csv_path.read_bytes()
    text = None
    for encoding in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ValueError(f"Could not decode statistics export: {csv_path}")
    # ``csv.Sniffer`` is easily distracted by worker busy times (``1:00:00``)
    # in this mixed-section export.  The summary header is authoritative, so
    # prefer the separator that occurs most often on that line.
    header_line = next(
        (line for line in text.splitlines() if "authoring application" in line.lower()),
        "",
    )
    delimiters = (";", "\t", ",", "|")
    delimiter = max(delimiters, key=header_line.count) if header_line else None
    if delimiter and header_line.count(delimiter):
        return list(csv.reader(text.splitlines(), delimiter=delimiter))
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        return list(csv.reader(text.splitlines(), dialect))
    except csv.Error:
        return list(csv.reader(text.splitlines()))


def read_authoring_application_statistics(csv_path: str | Path) -> list[dict]:
    """Read only the application summary section from a saved WVS CSV."""
    rows = _read_csv_rows(Path(csv_path))
    header_index = None
    for index, row in enumerate(rows):
        normalized = [re.sub(r"\s+", " ", value).strip().lower() for value in row]
        if normalized[: len(CSV_HEADERS)] == CSV_HEADERS:
            header_index = index
            break
    if header_index is None:
        raise ValueError("Authoring Application table was not found in statistics CSV")

    result = []
    for row in rows[header_index + 1 :]:
        values = [value.strip() for value in row]
        normalized = [re.sub(r"\s+", " ", value).strip().lower() for value in values]
        if normalized and normalized[0] == "worker name":
            break
        values += [""] * (len(CSV_HEADERS) - len(values))
        values = values[: len(CSV_HEADERS)]
        if not any(values):
            if result:
                break
            continue
        if not any(values[2:5]):
            continue
        result.append(dict(zip(CSV_HEADERS, values)))
    return result


def _integer(value):
    cleaned = str(value or "").replace(",", "").strip()
    try:
        return int(cleaned)
    except ValueError:
        return cleaned


def _percentage(value):
    cleaned = str(value or "").strip().replace("%", "")
    try:
        return float(cleaned) / 100
    except ValueError:
        return value


def save_authoring_application_history(
    rows: list[dict],
    *,
    csv_path: str | Path,
    xlsx_path: str | Path = HISTORY_XLSX,
    captured_at: datetime | None = None,
) -> Path:
    """Append one downloaded application snapshot to the formatted history."""
    target = Path(xlsx_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        workbook = load_workbook(target)
        sheet = workbook[SHEET_NAME]
    else:
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = SHEET_NAME
        sheet.append(HEADERS)

    captured = captured_at or datetime.now(ZoneInfo("Europe/Berlin"))
    report_date = captured.date()
    for row in rows:
        sheet.append([
            captured.replace(tzinfo=None),
            report_date,
            row.get("authoring application", ""),
            row.get("worker type", ""),
            _integer(row.get("total jobs")),
            _integer(row.get("failed jobs")),
            _integer(row.get("successful jobs")),
            _percentage(row.get("% failed jobs")),
            _percentage(row.get("% successful jobs")),
            Path(csv_path).name,
        ])

    navy = "17365D"
    for cell in sheet[1]:
        cell.fill = PatternFill("solid", fgColor=navy)
        cell.font = Font(color="FFFFFF", bold=True)
        cell.alignment = Alignment(horizontal="center", vertical="center")
    sheet.freeze_panes = "A2"
    sheet.sheet_view.showGridLines = False
    sheet.auto_filter.ref = None
    widths = [21, 13, 25, 18, 12, 12, 16, 15, 18, 34]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[chr(64 + index)].width = width
    for cell in sheet["A"][1:]:
        cell.number_format = "yyyy-mm-dd hh:mm:ss"
    for cell in sheet["B"][1:]:
        cell.number_format = "yyyy-mm-dd"
    for column in ("H", "I"):
        for cell in sheet[column][1:]:
            cell.number_format = "0.00%"

    if TABLE_NAME in sheet.tables:
        table = sheet.tables[TABLE_NAME]
        table.ref = f"A1:J{sheet.max_row}"
    else:
        table = Table(displayName=TABLE_NAME, ref=f"A1:J{sheet.max_row}")
        table.tableStyleInfo = TableStyleInfo(
            name="TableStyleMedium2",
            showFirstColumn=False,
            showLastColumn=False,
            showRowStripes=True,
            showColumnStripes=False,
        )
        sheet.add_table(table)
    workbook.save(target)
    return target


def load_latest_authoring_application_statistics(
    xlsx_path: str | Path = HISTORY_XLSX,
) -> list[dict]:
    """Return the newest complete application snapshot in alert-friendly form."""
    path = Path(xlsx_path)
    if not path.is_file():
        return []
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook[SHEET_NAME]
        rows = list(sheet.iter_rows(min_row=2, values_only=True))
    finally:
        workbook.close()
    captured = max((row[0] for row in rows if row and row[0]), default=None)
    result = []
    for row in rows:
        if not row or row[0] != captured:
            continue
        failed_pct = row[7]
        success_pct = row[8]
        result.append({
            "authoring_application": row[2] or "",
            "worker_type": row[3] or "",
            "total": row[4] or 0,
            "failed": row[5] or 0,
            "success": row[6] or 0,
            "failed_pct": (float(failed_pct or 0) * 100),
            "success_pct": (float(success_pct or 0) * 100),
            "captured_at": captured,
            "source_file": row[9] or "",
        })
    return result


def _application_rows_from_screen(summary: list[dict]) -> list[dict]:
    """Convert the existing screen parser's headings to history field names."""
    key_map = {
        "Authoring Application": "authoring application",
        "Worker Type": "worker type",
        "Total Jobs": "total jobs",
        "Failed Jobs": "failed jobs",
        "Successful Jobs": "successful jobs",
        "% Failed Jobs": "% failed jobs",
        "% Successful Jobs": "% successful jobs",
    }
    return [
        {target: row.get(source, "") for source, target in key_map.items()}
        for row in summary
    ]


def scrape_worker_stats_advanced(driver=None, result_wait=None, download_timeout=None):
    """Collect application and worker statistics directly from the result grids."""
    driver = driver or _build_driver()
    if result_wait is None:
        result_wait = tracker_timing("worker", "result_wait")
    from windchill_monitoring.module.edge_manager import wait_for_windchill_credentials

    wait_for_windchill_credentials(driver)
    worker_auto._close_existing_stats_popups(driver)
    monitor_handle = worker_auto._open_fresh_job_summary_tab(driver)
    stats_handle = None
    try:
        stats_handle = worker_auto._open_stats_popup_auto(driver, monitor_handle)
        if not stats_handle:
            raise RuntimeError("Could not open Actions -> Job Statistics")
        from common.utils.wait_timer_banner import wait_with_timer

        stats_page_wait = tracker_timing("worker", "stats_page_settle_wait")
        wait_with_timer(driver, stats_page_wait, "Initializing")
        if not worker_auto._set_report_date_window(driver, stats_handle):
            raise RuntimeError("Could not set Job Statistics date window")
        deadline = time.time() + tracker_timing("worker", "popup_timeout")
        while time.time() < deadline:
            if worker_auto._click_display_summary(driver):
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("Display Summary Statistics button was not found")

        # Begin collection as soon as the first/application grid appears.
        # The exported WVS ZIP is job history, not this application summary,
        # and is handled separately by the daily/on-demand downloader.
        if not _wait_for_summary_table(driver, stats_handle, result_wait):
            worker_auto._save_empty_result_debug(driver, stats_handle)
            return [], []

        summary, workers = parse_stats_from_frame(driver, stats_handle)
        if workers:
            save_worker_history(workers)
        application_rows = _application_rows_from_screen(summary)
        if application_rows:
            stamp = datetime.now(ZoneInfo("Europe/Berlin")).strftime("%Y%m%d_%H%M%S")
            save_authoring_application_history(
                application_rows,
                csv_path=f"screen_capture_{stamp}.csv",
            )
        return summary, workers
    finally:
        worker_auto._close_collection_windows(driver, stats_handle, monitor_handle)


def download_wvs_job_history(driver=None, result_wait=None, download_timeout=None):
    """Download the native WVS job-history ZIP without traversing worker rows."""
    driver = driver or _build_driver()
    result_wait = result_wait or tracker_timing("worker", "result_wait")
    download_timeout = download_timeout or tracker_timing("worker", "download_timeout")
    from windchill_monitoring.module.edge_manager import wait_for_windchill_credentials

    wait_for_windchill_credentials(driver)
    worker_auto._close_existing_stats_popups(driver)
    monitor_handle = worker_auto._open_fresh_job_summary_tab(driver)
    stats_handle = None
    try:
        stats_handle = worker_auto._open_stats_popup_auto(driver, monitor_handle)
        if not stats_handle:
            raise RuntimeError("Could not open Actions -> Job Statistics")
        if not worker_auto._set_report_date_window(driver, stats_handle):
            raise RuntimeError("Could not set Job Statistics date window")
        deadline = time.monotonic() + tracker_timing("worker", "popup_timeout")
        while time.monotonic() < deadline:
            if worker_auto._click_display_summary(driver):
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("Display Summary Statistics button was not found")
        if not _wait_for_summary_table(driver, stats_handle, result_wait):
            raise TimeoutError("Job Statistics results did not load")
        NATIVE_DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
        existing = {path: path.stat().st_mtime_ns for path in NATIVE_DOWNLOAD_DIR.iterdir() if path.is_file()}
        if not _click_save_statistics(driver, stats_handle):
            raise RuntimeError("Save statistics button was not found")
        downloaded = _wait_for_download(NATIVE_DOWNLOAD_DIR, existing, download_timeout)
        archived = _archive_download(downloaded)
        return {"success": True, "path": str(archived), "message": f"Saved {archived.name}"}
    finally:
        worker_auto._close_collection_windows(driver, stats_handle, monitor_handle)


__all__ = [
    "read_authoring_application_statistics",
    "save_authoring_application_history",
    "load_latest_authoring_application_statistics",
    "scrape_worker_stats_advanced",
    "download_wvs_job_history",
]
