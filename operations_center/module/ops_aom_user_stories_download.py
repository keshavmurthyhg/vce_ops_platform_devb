"""Download the Azure DevOps ``AOM All Stories`` query and merge its CSV.

The browser flow mirrors the numbered user procedure:

1. Open the VolvoGroup-DVP Azure DevOps organization.
2. Open the VPA project.
3. Open Boards.
4. Open Queries.
5. Open the ``AOM All Stories`` query.
6. Open the query's More actions (ellipsis) menu.
7. Export to CSV.

The downloaded rows replace matching work items in ``data/AOM_user_stories.csv``
by ID. Existing work items absent from the export are retained, and newly
exported work items are added. The destination is replaced atomically only
after the downloaded and merged CSVs have both been validated.
"""
from __future__ import annotations

import csv
import os
import sys
import tempfile
import time
import traceback
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Iterable

# When this file is executed by path, Python adds only
# ``operations_center/module`` to sys.path. Add the repository root so shared
# packages such as ``windchill_monitoring`` resolve in standalone mode too.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from selenium.common.exceptions import ElementClickInterceptedException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

from windchill_monitoring.module.edge_manager import (
    AUTOMATION_LOCK,
    DEBUG_PORT,
    SELENIUM_COMMAND_TIMEOUT,
    ensure_edge_debug_ready,
    fresh_edge_for_tracker,
)
from common.tracker_timing_preferences import tracker_timing
from common.utils.automation_download_organizer import archive_tracker_export


AZURE_ORGANIZATION_URL = "https://dev.azure.com/VolvoGroup-DVP"
PROJECT_NAME = "VPA"
QUERY_NAME = "AOM All Stories"
AOM_CSV_DEST = PROJECT_ROOT / "data" / "AOM_user_stories.csv"

PAGE_TIMEOUT = 60
CONTROL_TIMEOUT = 30
DOWNLOAD_TIMEOUT = 120
QUERY_LOAD_WAIT = 10
REQUIRED_COLUMNS = ("ID", "Work Item Type")


def _log_result(messages: list[str], message: str) -> None:
    line = f"[{datetime.now():%H:%M:%S}] {message}"
    messages.append(line)
    print(line)


def _build_nonblocking_driver():
    """Attach without waiting for an already-open Azure page to finish loading.

    A normal Selenium attachment can spend its entire 120-second NEW_SESSION
    timeout waiting for the current Azure DevOps tab's background requests.
    ``page_load_strategy='none'`` makes attachment immediate; explicit waits in
    this module still govern every subsequent navigation and interaction.
    """
    from selenium import webdriver
    from selenium.webdriver.edge.options import Options
    from selenium.webdriver.edge.service import Service

    options = Options()
    options.use_chromium = True
    options.page_load_strategy = "none"
    options.add_experimental_option("debuggerAddress", f"127.0.0.1:{DEBUG_PORT}")
    service = Service(popen_kw={"close_fds": True})
    driver = webdriver.Edge(options=options, service=service)

    executor = driver.command_executor
    client_config = getattr(executor, "_client_config", None)
    if client_config is not None:
        client_config.timeout = SELENIUM_COMMAND_TIMEOUT
    else:
        executor.set_timeout(SELENIUM_COMMAND_TIMEOUT)
    driver.set_page_load_timeout(PAGE_TIMEOUT)
    return driver


def _visible(element) -> bool:
    try:
        return element.is_displayed()
    except Exception:
        return False


def _xpath_literal(value: str) -> str:
    """Return a safe XPath string literal, including values with both quotes."""
    if "'" not in value:
        return f"'{value}'"
    if '"' not in value:
        return f'"{value}"'
    pieces = value.split("'")
    return "concat(" + ", \"'\", ".join(f"'{piece}'" for piece in pieces) + ")"


def _text_control(driver, text: str):
    literal = _xpath_literal(text)
    xpath = (
        "//*[self::a or self::button or self::span or self::div or self::td "
        f"or @role='button' or @role='menuitem'][normalize-space(.)={literal}]"
    )
    matches = [element for element in driver.find_elements(By.XPATH, xpath) if _visible(element)]
    if not matches:
        return False
    # Prefer the leaf node so a large container is never clicked accidentally.
    return min(matches, key=lambda element: len(element.find_elements(By.XPATH, ".//*")))


def _click(driver, element) -> None:
    driver.execute_script("arguments[0].scrollIntoView({block:'center'});", element)
    try:
        element.click()
    except ElementClickInterceptedException:
        driver.execute_script("arguments[0].click();", element)


def _click_text(driver, text: str, timeout: int = CONTROL_TIMEOUT) -> None:
    element = WebDriverWait(driver, timeout).until(lambda d: _text_control(d, text))
    _click(driver, element)


def _configure_download(driver, folder: Path) -> None:
    from common.utils.browser_downloads import configure_download_directory
    configure_download_directory(driver, folder)


def _wait_for_csv(folder: Path, started: float) -> Path:
    deadline = time.time() + DOWNLOAD_TIMEOUT
    previous_sizes: dict[Path, int] = {}
    while time.time() < deadline:
        partials = list(folder.glob("*.crdownload")) + list(folder.glob("*.tmp"))
        candidates = sorted(
            folder.glob("*.csv"), key=lambda path: path.stat().st_mtime, reverse=True
        )
        for path in candidates:
            if path.stat().st_mtime < started:
                continue
            size = path.stat().st_size
            if size > 0 and previous_sizes.get(path) == size and not partials:
                return path
            previous_sizes[path] = size
        time.sleep(tracker_timing("ops_aom", "download_poll_interval"))
    raise TimeoutError(f"Azure CSV download did not complete within {DOWNLOAD_TIMEOUT}s")


def _normalise_header(value: str) -> str:
    return " ".join((value or "").lstrip("\ufeff").strip().lower().split())


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"CSV has no header: {path}")
        headers = [str(header).lstrip("\ufeff").strip() for header in reader.fieldnames]
        if any(not header for header in headers):
            raise ValueError(f"CSV contains a blank column name: {path}")
        if len({_normalise_header(header) for header in headers}) != len(headers):
            raise ValueError(f"CSV contains duplicate column names: {headers!r}")

        rows: list[dict[str, str]] = []
        for number, source in enumerate(reader, start=2):
            if None in source:
                raise ValueError(f"CSV row {number} has more values than its header")
            row = {header: (source.get(original) or "") for header, original in zip(headers, reader.fieldnames)}
            if any(value.strip() for value in row.values()):
                rows.append(row)
    return headers, rows


def _column_name(headers: Iterable[str], expected: str) -> str:
    wanted = _normalise_header(expected)
    for header in headers:
        if _normalise_header(header) == wanted:
            return header
    raise ValueError(f"Required column {expected!r} is missing")


def _validate_export(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    headers, rows = _read_csv(path)
    for column in REQUIRED_COLUMNS:
        _column_name(headers, column)
    if not rows:
        raise ValueError("Downloaded Azure CSV contains no work items")
    id_column = _column_name(headers, "ID")
    if any(not row[id_column].strip() for row in rows):
        raise ValueError("Downloaded Azure CSV contains a work item with no ID")
    return headers, rows


def _merge_csv(existing_path: Path, downloaded_path: Path) -> dict[str, int]:
    """Merge downloaded rows by ID and atomically replace ``existing_path``."""
    new_headers, new_rows = _validate_export(downloaded_path)
    if existing_path.exists():
        old_headers, old_rows = _read_csv(existing_path)
        old_id = _column_name(old_headers, "ID")
    else:
        old_headers, old_rows, old_id = [], [], "ID"

    # Preserve the established file's column order, then append genuinely new
    # export fields. Matching is case/whitespace insensitive.
    headers = list(old_headers or new_headers)
    known = {_normalise_header(header) for header in headers}
    headers.extend(header for header in new_headers if _normalise_header(header) not in known)
    new_id = _column_name(new_headers, "ID")

    def aligned(row: dict[str, str]) -> dict[str, str]:
        values = {_normalise_header(key): value for key, value in row.items()}
        return {header: values.get(_normalise_header(header), "") for header in headers}

    downloaded_by_id: dict[str, dict[str, str]] = {}
    downloaded_order: list[str] = []
    for row in new_rows:
        work_id = row[new_id].strip()
        if work_id not in downloaded_by_id:
            downloaded_order.append(work_id)
        downloaded_by_id[work_id] = aligned(row)

    existing_by_id = {row[old_id].strip(): row for row in old_rows if row[old_id].strip()}
    merged = [downloaded_by_id[work_id] for work_id in downloaded_order]
    merged.extend(
        aligned(row) for work_id, row in existing_by_id.items() if work_id not in downloaded_by_id
    )

    existing_path.parent.mkdir(parents=True, exist_ok=True)
    fd, staging_name = tempfile.mkstemp(
        prefix=f".{existing_path.stem}-", suffix=".csv", dir=existing_path.parent
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=headers, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(merged)
            handle.flush()
            os.fsync(handle.fileno())
        verified_headers, verified_rows = _read_csv(Path(staging_name))
        if verified_headers != headers or len(verified_rows) != len(merged):
            raise ValueError("Merged CSV verification failed")
        os.replace(staging_name, existing_path)
    except Exception:
        try:
            os.unlink(staging_name)
        except OSError:
            pass
        raise

    overlap = len(set(existing_by_id) & set(downloaded_by_id))
    return {
        "downloaded_rows": len(downloaded_by_id),
        "updated_rows": overlap,
        "new_rows": len(downloaded_by_id) - overlap,
        "retained_rows": len(existing_by_id) - overlap,
        "total_rows": len(merged),
    }


def _open_or_reuse_azure_tab(driver) -> None:
    for handle in driver.window_handles:
        driver.switch_to.window(handle)
        if "dev.azure.com" in (driver.current_url or "").lower():
            return
    driver.switch_to.new_window("tab")


def _more_actions_control(driver):
    """Find only the ellipsis on the same toolbar row as ``Run query``."""
    run_query = _text_control(driver, "Run query")
    if not run_query:
        return False
    run_rect = run_query.rect
    run_mid_y = run_rect.get("y", 0) + run_rect.get("height", 0) / 2

    candidates = []
    for button in driver.find_elements(By.CSS_SELECTOR, "button"):
        if not _visible(button):
            continue
        rect = button.rect
        button_mid_y = rect.get("y", 0) + rect.get("height", 0) / 2
        if abs(button_mid_y - run_mid_y) > 30:
            continue
        if rect.get("x", 0) <= run_rect.get("x", 0):
            continue
        label = " ".join(filter(None, (
            button.get_attribute("aria-label"),
            button.get_attribute("title"),
            button.text,
        ))).strip().lower()
        icon = (button.get_attribute("innerHTML") or "").lower()
        is_more = (
            "more action" in label
            or "more option" in label
            or "morevertical" in icon
            or "more-vertical" in icon
            or (not button.text.strip() and rect.get("width", 100) <= 50)
        )
        if is_more:
            candidates.append(button)

    # The query action ellipsis is the rightmost narrow button on the same
    # horizontal toolbar as Run query. Row menus are lower in the results grid.
    return max(candidates, key=lambda element: element.rect.get("x", 0)) if candidates else False


def _run_browser_flow(driver, folder: Path, log: Callable[[str], None]) -> Path:
    _open_or_reuse_azure_tab(driver)
    log(f"STEP 1/7 - Opening {AZURE_ORGANIZATION_URL}")
    driver.get(AZURE_ORGANIZATION_URL)
    WebDriverWait(driver, PAGE_TIMEOUT).until(
        lambda d: "dev.azure.com" in d.current_url.lower() and _text_control(d, PROJECT_NAME)
    )

    log(f"STEP 2/7 - Opening the {PROJECT_NAME} project")
    _click_text(driver, PROJECT_NAME)
    WebDriverWait(driver, PAGE_TIMEOUT).until(lambda d: f"/{PROJECT_NAME.lower()}" in d.current_url.lower())

    log("STEP 3/7 - Opening Boards")
    _click_text(driver, "Boards")
    WebDriverWait(driver, PAGE_TIMEOUT).until(lambda d: _text_control(d, "Queries"))

    log("STEP 4/7 - Opening Queries")
    _click_text(driver, "Queries")
    WebDriverWait(driver, PAGE_TIMEOUT).until(lambda d: _text_control(d, QUERY_NAME))

    log(f"STEP 5/7 - Opening query: {QUERY_NAME}")
    _click_text(driver, QUERY_NAME)
    log(f"Waiting {QUERY_LOAD_WAIT} seconds for the query to finish loading")
    from common.utils.wait_timer_banner import wait_with_timer
    wait_with_timer(driver, QUERY_LOAD_WAIT, "Query results")
    WebDriverWait(driver, PAGE_TIMEOUT).until(
        lambda d: _text_control(d, "Run query") or _more_actions_control(d)
    )

    log("STEP 6/7 - Opening the More actions menu")
    more_actions = WebDriverWait(driver, CONTROL_TIMEOUT).until(_more_actions_control)
    _click(driver, more_actions)
    export = WebDriverWait(driver, CONTROL_TIMEOUT).until(
        lambda d: _text_control(d, "Export to CSV")
    )

    log("STEP 7/7 - Selecting Export to CSV")
    started = time.time() - 1
    _click(driver, export)
    downloaded = _wait_for_csv(folder, started)
    headers, rows = _validate_export(downloaded)
    log(f"Downloaded CSV validated: {len(rows)} rows, {len(headers)} columns")
    return downloaded


@fresh_edge_for_tracker(AZURE_ORGANIZATION_URL)
def download_and_merge_aom_user_stories() -> dict:
    global PAGE_TIMEOUT, CONTROL_TIMEOUT, DOWNLOAD_TIMEOUT, QUERY_LOAD_WAIT
    PAGE_TIMEOUT = tracker_timing("ops_aom", "page_timeout")
    CONTROL_TIMEOUT = tracker_timing("ops_aom", "control_timeout")
    DOWNLOAD_TIMEOUT = tracker_timing("ops_aom", "download_timeout")
    QUERY_LOAD_WAIT = tracker_timing("ops_aom", "query_load_wait")
    """Run the numbered Azure flow and merge its result into the AOM CSV."""
    messages: list[str] = []
    log = lambda message: _log_result(messages, message)
    driver = None
    try:
        if not ensure_edge_debug_ready(AZURE_ORGANIZATION_URL):
            raise RuntimeError("Dedicated Edge automation session could not be started")
        with AUTOMATION_LOCK:
            driver = _build_nonblocking_driver()
            from common.utils.browser_downloads import module_download_directory
            download_root = module_download_directory("azure")
            download_root.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".aom-user-stories-", dir=download_root) as name:
                folder = Path(name)
                try:
                    _configure_download(driver, folder)
                    downloaded = _run_browser_flow(driver, folder, log)
                    merge = _merge_csv(AOM_CSV_DEST, downloaded)
                    try:
                        archived = archive_tracker_export(downloaded, "azure")
                        log(f"Raw Azure export archived: {archived}")
                    except Exception as exc:
                        log(f"Raw Azure export archive failed; source retained: {exc}")
                finally:
                    from common.utils.browser_downloads import restore_durable_download_directory
                    restore_durable_download_directory(driver, "azure")
        log(
            "AOM user-story merge completed: "
            f"{merge['updated_rows']} updated, {merge['new_rows']} new, "
            f"{merge['retained_rows']} retained ({merge['total_rows']} total)"
        )
        return {
            "success": True,
            "message": "\n".join(messages),
            "file": str(AOM_CSV_DEST),
            "merge": merge,
        }
    except TimeoutException as exc:
        log(f"Azure AOM automation timed out: {exc}")
    except Exception as exc:
        log(f"Azure AOM automation failed: {type(exc).__name__}: {exc}")
        log(traceback.format_exc())
    finally:
        if driver is not None:
            try:
                driver.quit()
            except Exception:
                pass
    return {"success": False, "message": "\n".join(messages), "file": None}


def refresh_aom_csv_if_due(today: date | None = None) -> dict:
    """Refresh AOM_user_stories.csv at most once per local calendar day."""
    today = today or date.today()
    if AOM_CSV_DEST.exists():
        modified = datetime.fromtimestamp(AOM_CSV_DEST.stat().st_mtime).date()
        if modified >= today:
            return {
                "success": True,
                "skipped": True,
                "message": f"AOM_user_stories.csv already refreshed on {modified.isoformat()}",
                "file": str(AOM_CSV_DEST),
            }
    return download_and_merge_aom_user_stories()


if __name__ == "__main__":
    result = download_and_merge_aom_user_stories()
    raise SystemExit(0 if result["success"] else 1)
