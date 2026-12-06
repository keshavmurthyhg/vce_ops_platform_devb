"""End-to-end PTC Case Tracker CSV automation.

Flow:
1. Open the Case Tracker in the dedicated authenticated Edge profile.
2. Ensure both Status choices and both Opened By choices are selected.
3. Open PTC's custom Date Created widget and choose Custom Date Range.
4. Set From=01-Jan-2020 and To=today, verify both values, then Apply.
5. Wait for PTC to finish building the filtered result set.
6. Export CSV, wait for a complete download, validate it, and atomically
   merge it into data/Ptc.csv by Case number. Older cases remain available,
   while the latest export replaces matching case content.
"""
from __future__ import annotations

import csv
import os
import tempfile
import time
import traceback
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable

from selenium.common.exceptions import ElementClickInterceptedException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

from windchill_monitoring.module.edge_manager import (
    AUTOMATION_LOCK,
    build_driver,
    ensure_edge_debug_ready,
    fresh_edge_for_tracker,
)

from common.utils.links import PTC_AUTOMATION_URL
from common.tracker_timing_preferences import tracker_timing
from common.utils.automation_download_organizer import (
    ORIGINAL_DOWNLOADS,
    archive_completed_export,
)

PTC_URL = PTC_AUTOMATION_URL
PROJECT_ROOT = Path(__file__).resolve().parents[2]
PTC_CSV_DEST = PROJECT_ROOT / "data" / "Ptc.csv"

START_DATE = date(2020, 1, 1)
LOGIN_TIMEOUT = 300
CONTROL_TIMEOUT = 20
MIN_RESULTS_WAIT = 60
RESULTS_TIMEOUT = 180
DOWNLOAD_TIMEOUT = 90


def _log_result(messages: list[str], message: str) -> None:
    line = f"[{datetime.now():%H:%M:%S}] {message}"
    messages.append(line)
    print(line)


def _visible(element) -> bool:
    try:
        return element.is_displayed()
    except Exception:
        return False


def _leaf_text_element(driver, text: str):
    literal = text.replace("'", "\\'")
    xpath = (
        "//*[self::button or self::a or self::label or self::span or self::div "
        f"or @role='button'][normalize-space(.)='{literal}']"
    )
    matches = [item for item in driver.find_elements(By.XPATH, xpath) if _visible(item)]
    if not matches:
        raise RuntimeError(f"Visible control {text!r} was not found")
    return min(matches, key=lambda item: len(item.find_elements(By.XPATH, ".//*")))


def _click(driver, element) -> None:
    driver.execute_script("arguments[0].scrollIntoView({block:'center'});", element)
    try:
        element.click()
    except ElementClickInterceptedException:
        driver.execute_script("arguments[0].click();", element)


def _is_green_selected(driver, element) -> bool:
    return bool(driver.execute_script(
        """
        let node = arguments[0];
        for (let depth=0; node && depth<3; depth++, node=node.parentElement) {
          if (node.checked || node.getAttribute('aria-checked') === 'true' ||
              node.getAttribute('aria-pressed') === 'true' ||
              /(^|\\s)(active|selected|checked)(\\s|$)/i.test(node.className || '')) return true;
          const m = getComputedStyle(node).backgroundColor
            .match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)/);
          if (m) {
            const r=+m[1], g=+m[2], b=+m[3];
            if (g > 90 && g > r*1.25 && g > b*1.25) return true;
          }
        }
        const id=arguments[0].getAttribute('for'), input=id && document.getElementById(id);
        return Boolean(input && input.checked);
        """,
        element,
    ))


def _ensure_filter_selected(driver, label: str, log: Callable[[str], None]) -> None:
    element = _leaf_text_element(driver, label)
    if _is_green_selected(driver, element):
        log(f"Filter already selected: {label}")
        return
    _click(driver, element)
    WebDriverWait(driver, CONTROL_TIMEOUT).until(lambda _driver: _is_green_selected(driver, element))
    log(f"Filter selected: {label}")
    time.sleep(tracker_timing("ops_ptc", "filter_settle_wait"))


def _select_custom_date_range(driver, log: Callable[[str], None]) -> None:
    """Open PTC's widget and explicitly check its Custom Date Range radio."""
    toggle = WebDriverWait(driver, CONTROL_TIMEOUT).until(
        lambda d: d.find_element(By.ID, "dropdownToggle")
    )
    menu = driver.find_element(By.ID, "dropdownMenu")
    if not _visible(menu):
        _click(driver, toggle)
    WebDriverWait(driver, CONTROL_TIMEOUT).until(lambda _driver: _visible(menu))

    radio = WebDriverWait(driver, CONTROL_TIMEOUT).until(
        lambda d: d.find_element(By.CSS_SELECTOR, "input.CustomDatecls[value='-1']")
    )
    driver.execute_script(
        """
        arguments[0].click();
        arguments[0].dispatchEvent(new Event('input', {bubbles:true}));
        arguments[0].dispatchEvent(new Event('change', {bubbles:true}));
        """,
        radio,
    )
    WebDriverWait(driver, CONTROL_TIMEOUT).until(lambda _driver: radio.is_selected())
    WebDriverWait(driver, CONTROL_TIMEOUT).until(_visible_date_inputs)
    log("Date Created selected and verified: Custom Date Range radio is checked")


def _visible_date_inputs(driver):
    """Return the two visible inputs in the Custom Date Range popup."""
    start = driver.find_elements(By.CSS_SELECTOR, "input.startDateId[name='startDate']")
    end = driver.find_elements(By.CSS_SELECTOR, "input.endDateId[name='endDate']")
    if start and end and _visible(start[0]) and _visible(end[0]):
        return [start[0], end[0]]
    return False


def _set_date(driver, element, value: date) -> None:
    input_type = (element.get_attribute("type") or "").lower()
    rendered_value = value.isoformat() if input_type == "date" else value.strftime("%d-%b-%Y")
    driver.execute_script(
        """
        const element=arguments[0], value=arguments[1];
        const setter=Object.getOwnPropertyDescriptor(
          window.HTMLInputElement.prototype, 'value').set;
        setter.call(element, value);
        element.dispatchEvent(new Event('input', {bubbles:true}));
        element.dispatchEvent(new Event('change', {bubbles:true}));
        element.dispatchEvent(new Event('blur', {bubbles:true}));
        """,
        element,
        rendered_value,
    )
    actual = element.get_attribute("value") or ""
    parsed = None
    for pattern in ("%Y-%m-%d", "%d-%b-%Y", "%d-%B-%Y", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            parsed = datetime.strptime(actual.strip(), pattern).date()
            break
        except ValueError:
            pass
    if parsed != value:
        raise RuntimeError(
            f"Date input rejected {rendered_value}; displayed value is {actual!r}"
        )


def _set_and_apply_dates(driver, log: Callable[[str], None]) -> None:
    inputs = WebDriverWait(driver, CONTROL_TIMEOUT).until(_visible_date_inputs)
    end_date = date.today()
    _set_date(driver, inputs[0], START_DATE)
    _set_date(driver, inputs[1], end_date)
    from_value = inputs[0].get_attribute("value")
    to_value = inputs[1].get_attribute("value")
    log(f"Date values entered and verified: From={from_value}, To={to_value}")

    apply = driver.find_element(By.ID, "ApplyCreatedDateID")
    _click(driver, apply)
    WebDriverWait(driver, CONTROL_TIMEOUT).until(lambda _driver: not _visible(apply))
    log("Custom date range applied")


def _wait_for_results(driver, log: Callable[[str], None]) -> None:
    log(f"Waiting {MIN_RESULTS_WAIT}s for PTC to build the full filtered dataset")
    from common.utils.wait_timer_banner import show_wait_timer, clear_wait_timer
    show_wait_timer(driver, MIN_RESULTS_WAIT + RESULTS_TIMEOUT, "PTC results")
    time.sleep(MIN_RESULTS_WAIT)

    def ready(_driver):
        body = _driver.find_element(By.TAG_NAME, "body").text.lower()
        if "applying filters" in body:
            return False
        try:
            return _visible(_leaf_text_element(_driver, "Export results"))
        except RuntimeError:
            return False

    try:
        WebDriverWait(driver, RESULTS_TIMEOUT, poll_frequency=2).until(ready)
    finally:
        clear_wait_timer(driver)
    body = driver.find_element(By.TAG_NAME, "body").text.lower()
    if "no data" in body:
        raise RuntimeError("PTC returned NO DATA after applying the custom date range")
    log("Filtered PTC results are ready")


def _configure_download(driver, folder: Path) -> None:
    from common.utils.browser_downloads import configure_download_directory
    configure_download_directory(driver, folder)


def _wait_for_csv(folder: Path, started: float) -> Path:
    deadline = time.time() + DOWNLOAD_TIMEOUT
    sizes: dict[Path, int] = {}
    while time.time() < deadline:
        partial = list(folder.glob("*.crdownload")) + list(folder.glob("*.tmp"))
        for path in sorted(folder.glob("*.csv"), key=lambda item: item.stat().st_mtime, reverse=True):
            if path.stat().st_mtime < started:
                continue
            size = path.stat().st_size
            if size > 0 and sizes.get(path) == size and not partial:
                return path
            sizes[path] = size
        time.sleep(tracker_timing("ops_ptc", "download_poll_interval"))
    raise TimeoutError(f"CSV download did not complete within {DOWNLOAD_TIMEOUT}s")


def _export_csv(driver, folder: Path, log: Callable[[str], None]) -> Path:
    _click(driver, _leaf_text_element(driver, "Export results"))
    def find_download(_driver):
        try:
            return _leaf_text_element(_driver, "Download")
        except RuntimeError:
            return False

    download = WebDriverWait(driver, CONTROL_TIMEOUT).until(find_download)
    try:
        _click(driver, _leaf_text_element(driver, "CSV"))
    except RuntimeError:
        pass  # CSV is the portal default.
    started = time.time() - 1
    _click(driver, download)
    log("CSV export requested; waiting for download completion")
    from common.utils.wait_timer_banner import show_wait_timer, clear_wait_timer
    show_wait_timer(driver, DOWNLOAD_TIMEOUT, "CSV download")
    try:
        return _wait_for_csv(folder, started)
    finally:
        clear_wait_timer(driver)


def _validate_csv(path: Path) -> int:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if not header or len(header) < 2:
            raise ValueError("Downloaded file has no valid CSV header")
        columns = {column.strip().lower() for column in header}
        if "case number" not in columns:
            raise ValueError(f"Downloaded file is not a PTC case export: {header!r}")
        rows = sum(1 for row in reader if any(cell.strip() for cell in row))
    if rows == 0:
        raise ValueError("Downloaded PTC CSV contains no case rows")
    return rows


def _normalise_header(value: str) -> str:
    return str(value).strip().casefold()


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"CSV has no header: {path}")
        headers = [str(header).strip() for header in reader.fieldnames]
        normalised = [_normalise_header(header) for header in headers]
        duplicates = sorted({name for name in normalised if normalised.count(name) > 1})
        if duplicates:
            raise ValueError(
                "Duplicate columns after normalization: " + ", ".join(duplicates)
            )
        rows = []
        for row in reader:
            if None in row:
                # PTC currently terminates data records with one additional
                # empty field while omitting that empty column from the
                # header.  It is safe to discard only blank surplus fields;
                # non-blank data still indicates a genuinely corrupt export.
                surplus = row.pop(None) or []
                if any(str(value).strip() for value in surplus):
                    raise ValueError(
                        f"CSV row has non-empty values beyond its header: {path}"
                    )
            cleaned = {
                str(header).strip(): (value or "") for header, value in row.items()
            }
            if any(value.strip() for value in cleaned.values()):
                rows.append(cleaned)
    return headers, rows


def _column_name(headers: list[str], expected: str) -> str:
    wanted = _normalise_header(expected)
    for header in headers:
        if _normalise_header(header) == wanted:
            return header
    raise ValueError(f"Required column {expected!r} is missing")


def _merge_ptc_csv(existing_path: Path, downloaded_path: Path) -> dict[str, int]:
    """Merge the latest PTC export by Case number and write it atomically.

    This mirrors the Snow workbook merge: matching cases use every column
    supplied by the latest export (including blanks), columns absent from the
    latest export retain their old values, and cases absent from the export
    remain in the destination.
    """
    new_headers, new_rows = _read_csv(downloaded_path)
    new_case_column = _column_name(new_headers, "Case number")
    if not new_rows:
        raise ValueError("Downloaded PTC CSV contains no case rows")
    if any(not row.get(new_case_column, "").strip() for row in new_rows):
        raise ValueError("Downloaded PTC CSV contains a blank Case number")

    if existing_path.exists():
        old_headers, old_rows = _read_csv(existing_path)
        old_case_column = _column_name(old_headers, "Case number")
    else:
        old_headers, old_rows, old_case_column = [], [], "Case number"

    headers = list(old_headers or new_headers)
    known = {_normalise_header(header) for header in headers}
    headers.extend(
        header for header in new_headers if _normalise_header(header) not in known
    )
    latest_columns = {_normalise_header(header) for header in new_headers}

    def values_by_name(row: dict[str, str]) -> dict[str, str]:
        return {_normalise_header(key): value for key, value in row.items()}

    def aligned(row: dict[str, str]) -> dict[str, str]:
        values = values_by_name(row)
        return {header: values.get(_normalise_header(header), "") for header in headers}

    existing_by_case: dict[str, dict[str, str]] = {}
    existing_order: list[str] = []
    for row in old_rows:
        case_number = row.get(old_case_column, "").strip()
        if not case_number:
            continue
        if case_number not in existing_by_case:
            existing_order.append(case_number)
        existing_by_case[case_number] = aligned(row)

    downloaded_by_case: dict[str, dict[str, str]] = {}
    downloaded_order: list[str] = []
    for row in new_rows:
        case_number = row[new_case_column].strip()
        if case_number not in downloaded_by_case:
            downloaded_order.append(case_number)
        latest = aligned(row)
        old = existing_by_case.get(case_number)
        if old:
            for header in headers:
                if _normalise_header(header) not in latest_columns:
                    latest[header] = old[header]
        downloaded_by_case[case_number] = latest

    merged = [downloaded_by_case[number] for number in downloaded_order]
    merged.extend(
        existing_by_case[number]
        for number in existing_order
        if number not in downloaded_by_case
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
            raise ValueError("Merged PTC CSV verification failed")
        os.replace(staging_name, existing_path)
        # Make the destination metadata represent this automation run even on
        # Windows/OneDrive-backed workspaces where replacing a file can retain
        # or later restore the old last-write timestamp.
        os.utime(existing_path, None)
    except Exception:
        try:
            os.unlink(staging_name)
        except OSError:
            pass
        raise

    overlap = len(set(existing_by_case) & set(downloaded_by_case))
    return {
        "downloaded_rows": len(downloaded_by_case),
        "updated_rows": overlap,
        "new_rows": len(downloaded_by_case) - overlap,
        "retained_rows": len(existing_by_case) - overlap,
        "total_rows": len(merged),
    }


def _tracker_ready(driver) -> bool:
    """Return whether the authenticated Case Tracker controls are visible."""
    try:
        return bool(driver.execute_script(
            "return [...document.querySelectorAll('*')].some(e => "
            "e.offsetParent !== null && (e.innerText || '').trim() === 'Date Created')"
        ))
    except Exception:
        return False


def _wait_for_tracker_login(driver, log: Callable[[str], None]) -> None:
    """Follow PTC's login/SSO tabs until the Case Tracker is authenticated."""
    if _tracker_ready(driver):
        return

    from windchill_monitoring.module.windchill_credentials import sign_in_if_needed

    attempted_pages: set[tuple[str, str, bool]] = set()

    def tracker_ready_or_sign_in(_driver):
        # PTC opens its SSO password step in a second tab. Selenium otherwise
        # remains on the eSupport return tab and waits forever after applying
        # the username. Inspect every live tab and follow each login stage.
        for handle in list(_driver.window_handles):
            try:
                _driver.switch_to.window(handle)
                if _tracker_ready(_driver):
                    return True
                url = (_driver.current_url or "").lower()
                fields = _driver.find_elements(
                    By.CSS_SELECTOR,
                    "input[type='password'], input[autocomplete='username'], "
                    "input[type='email'], input[name*='user' i], input[id*='user' i]",
                )
                visible_fields = [field for field in fields if field.is_displayed()]
                if not visible_fields:
                    continue
                has_password = any(
                    (field.get_attribute("type") or "").lower() == "password"
                    for field in visible_fields
                )
                page = (handle, url, has_password)
                if page in attempted_pages:
                    continue
                attempted_pages.add(page)
                if sign_in_if_needed(_driver):
                    stage = "password" if has_password else "username"
                    log(f"Submitted saved PTC {stage} credential")
                    return False
            except Exception:
                continue
        return False

    log(
        "Waiting for PTC sign-in. The saved credential will be submitted when "
        "the login form appears; manual sign-in remains available for MFA. "
        f"Timeout: {LOGIN_TIMEOUT // 60} minutes"
    )
    try:
        WebDriverWait(driver, LOGIN_TIMEOUT, poll_frequency=2).until(
            tracker_ready_or_sign_in
        )
    except TimeoutException as exc:
        raise RuntimeError(
            "Timed out waiting for PTC sign-in. The Case Tracker tab has been "
            "left open; complete the credentials and run the refresh again."
        ) from exc
    log("PTC credentials accepted; Case Tracker is ready")


def _run(driver, folder: Path, log: Callable[[str], None]) -> tuple[Path, int]:
    log(f"STEP 1/7 - Opening PTC Case Tracker: {PTC_URL}")
    # fresh_edge_for_tracker already opened the launch tab. Reuse it even when
    # it has redirected to /support/login; opening another tab splits the
    # eSupport return page from the SSO password page.
    launch_handle = driver.window_handles[0]
    driver.switch_to.window(launch_handle)
    if "ptc.com" not in (driver.current_url or "").lower():
        driver.get(PTC_URL)
    log("Reusing the PTC launch tab")
    _wait_for_tracker_login(driver, log)

    log("STEP 2/7 - Ensuring Status=Closed")
    _ensure_filter_selected(driver, "Closed", log)
    log("STEP 3/7 - Ensuring Opened By=Me and My Company")
    # PTC normally opens with Me selected, but a fresh authenticated profile
    # can start with both Opened By buttons white.  Preserve Me when it is
    # already green and select it only when missing, then add My Company so
    # the export covers both scopes just like the established PROD session.
    _ensure_filter_selected(driver, "Me", log)
    _ensure_filter_selected(driver, "My Company", log)
    log("STEP 4/7 - Selecting and applying Custom Date Range")
    _select_custom_date_range(driver, log)
    _set_and_apply_dates(driver, log)
    log("STEP 5/7 - Waiting for filtered results")
    _wait_for_results(driver, log)
    log("STEP 6/7 - Exporting filtered results as CSV")
    downloaded = _export_csv(driver, folder, log)
    rows = _validate_csv(downloaded)
    log(f"Downloaded CSV validated: {rows} case rows")
    return downloaded, rows


@fresh_edge_for_tracker(PTC_URL)
def download_latest_ptc_csv() -> dict:
    global LOGIN_TIMEOUT, CONTROL_TIMEOUT, MIN_RESULTS_WAIT, RESULTS_TIMEOUT, DOWNLOAD_TIMEOUT
    LOGIN_TIMEOUT = tracker_timing("ops_ptc", "login_timeout")
    CONTROL_TIMEOUT = tracker_timing("ops_ptc", "control_timeout")
    MIN_RESULTS_WAIT = tracker_timing("ops_ptc", "minimum_results_wait")
    RESULTS_TIMEOUT = tracker_timing("ops_ptc", "results_timeout")
    DOWNLOAD_TIMEOUT = tracker_timing("ops_ptc", "download_timeout")
    """Public entry point used by Operations Center and standalone execution."""
    messages: list[str] = []
    log = lambda message: _log_result(messages, message)
    driver = None
    try:
        PTC_CSV_DEST.parent.mkdir(parents=True, exist_ok=True)
        if not ensure_edge_debug_ready(PTC_URL):
            raise RuntimeError("Dedicated Edge automation session could not be started")
        with AUTOMATION_LOCK:
            # PTC has a two-stage username/password SSO flow which may create
            # a second tab. Let _wait_for_tracker_login own both stages so the
            # generic driver attach does not submit a form and return early.
            driver = build_driver(apply_saved_credentials=False)
            # Edge may run as the interactive desktop user while this process
            # runs as LocalSystem. Stage the export below that user's profile
            # so Chromium can write it in TEST/PROD.
            from common.utils.browser_downloads import module_download_directory
            download_root = module_download_directory("ptc")
            download_root.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".ops-ptc-", dir=download_root) as name:
                folder = Path(name)
                try:
                    _configure_download(driver, folder)
                    downloaded, rows = _run(driver, folder, log)
                    log("STEP 7/7 - Merging into data/Ptc.csv by Case number")
                    merge = _merge_ptc_csv(PTC_CSV_DEST, downloaded)
                    try:
                        archived = archive_completed_export(
                            downloaded, "ptc", tracker_name="PTC_Cases_Report"
                        )
                        log(f"Raw PTC export archived: {archived}")
                    except Exception as exc:
                        log(f"Raw PTC export archive failed; source retained: {exc}")
                finally:
                    from common.utils.browser_downloads import restore_durable_download_directory
                    restore_durable_download_directory(driver, "ptc")
        completed_at = datetime.now(timezone.utc).isoformat()
        # Archive work is deliberately non-fatal and may take place on a
        # network/OneDrive folder. Stamp the canonical CSV again at the true
        # successful end of the run so its mtime and the dashboard agree.
        os.utime(PTC_CSV_DEST, None)
        log(
            "PTC merge completed: "
            f"{merge['updated_rows']} updated, {merge['new_rows']} new, "
            f"{merge['retained_rows']} retained ({merge['total_rows']} total)"
        )
        return {
            "success": True,
            "message": "\n".join(messages),
            "file": str(PTC_CSV_DEST),
            "merge": merge,
            "completed_at": completed_at,
        }
    except TimeoutException as exc:
        log(f"PTC automation timed out: {exc}")
    except Exception as exc:
        log(f"PTC automation failed: {type(exc).__name__}: {exc}")
        log(traceback.format_exc())
    finally:
        if driver is not None:
            # This driver is attached to a persistent debug-profile browser.
            # Leave the PTC tab available for interactive authentication and
            # for confirming a completed export. Other collectors may perform
            # their normal tab housekeeping on their own runs.
            try:
                driver.quit()
            except Exception:
                pass
    return {"success": False, "message": "\n".join(messages), "file": None}


if __name__ == "__main__":
    result = download_latest_ptc_csv()
    raise SystemExit(0 if result["success"] else 1)
