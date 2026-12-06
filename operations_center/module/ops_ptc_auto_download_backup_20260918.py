"""BACKUP (2026-09-18): prior PTC Case Tracker automation.

The automation attaches to the platform's dedicated Edge profile. The existing
CSV is replaced only after the new download is complete and passes validation.
"""
from __future__ import annotations

import csv
import os
import tempfile
import time
import traceback
from datetime import date, datetime
from pathlib import Path
from typing import Callable

from selenium.common.exceptions import ElementClickInterceptedException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import Select
from selenium.webdriver.support.ui import WebDriverWait

from windchill_monitoring.module.edge_manager import (
    AUTOMATION_LOCK,
    build_driver,
    ensure_edge_debug_ready,
)

PTC_URL = "https://www.ptc.com/en/support/cstracker/casetracker#"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
# Keep the established project spelling; Windows treats data/ptc.csv identically.
PTC_CSV_DEST = PROJECT_ROOT / "data" / "Ptc.csv"
FILTER_SETTLE_SECONDS = 7
RESULTS_TIMEOUT_SECONDS = 180
RESULTS_MIN_WAIT_SECONDS = 60
DOWNLOAD_TIMEOUT_SECONDS = 90
POLL_SECONDS = 1


def _visible(element) -> bool:
    try:
        return element.is_displayed()
    except Exception:
        return False


def _click(driver, element) -> None:
    driver.execute_script("arguments[0].scrollIntoView({block:'center'});", element)
    try:
        element.click()
    except ElementClickInterceptedException:
        driver.execute_script("arguments[0].click();", element)


def _elements_with_exact_text(driver, text: str):
    literal = text.replace("'", "\\'")
    xpath = (
        "//*[self::button or self::a or self::label or self::span or self::div "
        f"or @role='button'][normalize-space(.)='{literal}']"
    )
    return [element for element in driver.find_elements(By.XPATH, xpath) if _visible(element)]


def _click_exact_text(driver, text: str) -> None:
    candidates = _elements_with_exact_text(driver, text)
    if not candidates:
        raise RuntimeError(f"Visible control {text!r} was not found")
    # Choose the leaf-like match, not a large ancestor containing the same text.
    element = min(candidates, key=lambda e: len(e.find_elements(By.XPATH, ".//*")))
    _click(driver, element)


def _is_selected(driver, element) -> bool:
    """Recognize PTC's green selected tiles plus accessible/native states."""
    return bool(driver.execute_script(
        """
        let node = arguments[0];
        for (let depth = 0; node && depth < 3; depth++, node = node.parentElement) {
          if (node.checked === true || node.getAttribute('aria-checked') === 'true' ||
              node.getAttribute('aria-pressed') === 'true' ||
              /(^|\\s)(active|selected|checked)(\\s|$)/i.test(node.className || '')) {
            return true;
          }
          const color = getComputedStyle(node).backgroundColor;
          const match = color && color.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)/);
          if (match) {
            const red = +match[1], green = +match[2], blue = +match[3];
            // Selected PTC tiles use a strongly green background; unselected
            // tiles are white/light grey.
            if (green > red * 1.25 && green > blue * 1.25 && green > 90) return true;
          }
        }
        const id = arguments[0].getAttribute('for');
        const input = id && document.getElementById(id);
        return !!(input && input.checked);
        """,
        element,
    ))


def _ensure_text_selected(driver, text: str, log: Callable[[str], None]) -> bool:
    candidates = _elements_with_exact_text(driver, text)
    if not candidates:
        raise RuntimeError(f"Visible control {text!r} was not found")
    element = min(candidates, key=lambda e: len(e.find_elements(By.XPATH, ".//*")))
    if _is_selected(driver, element):
        log(f"{text} is already selected; leaving it unchanged")
        return False
    _click(driver, element)
    WebDriverWait(driver, 10).until(lambda _d: _is_selected(driver, element))
    log(f"Selected {text}")
    return True


def _click_date_created_control(driver) -> None:
    """Open Date Created regardless of which range is currently selected."""
    headings = _elements_with_exact_text(driver, "Date Created")
    if not headings:
        raise RuntimeError("Date Created filter was not found")
    control = driver.execute_script(
        """
        const heading = arguments[0], h = heading.getBoundingClientRect();
        const visible = e => e.offsetParent !== null;
        // The current range text is unique on the closed menu. Match it
        // directly instead of guessing which ancestor is the dropdown.
        const ranges = [...document.querySelectorAll('select,button,[role="button"],div,span')]
          .filter(e => {
            if (!visible(e)) return false;
            const t = (e.innerText || e.value || '').trim();
            if (!(/^Last (3|6) months$/i.test(t) || /^Last 1 Year$/i.test(t) ||
                  /^[A-Z][a-z]{2} .*\\sTo\\s/i.test(t))) return false;
            const r = e.getBoundingClientRect();
            return r.left >= h.left - 80 && r.top >= h.bottom - 10 && r.top < h.bottom + 180;
          });
        ranges.sort((a, b) => a.querySelectorAll('*').length - b.querySelectorAll('*').length);
        if (ranges.length) return ranges[0];

        // Native/select-like fallback scoped to the heading's container.
        let node = heading;
        for (let depth = 0; node && depth < 5; depth++, node = node.parentElement) {
          const items = [...node.querySelectorAll('select,[aria-haspopup],button')]
            .filter(e => visible(e) && e !== heading);
          if (items.length) return items[items.length - 1];
        }
        return null;
        """,
        headings[0],
    )
    if control is None:
        raise RuntimeError("Date Created dropdown control was not found")
    _click(driver, control)


def _select_custom_date_range(driver) -> None:
    """Select Custom Date Range from PTC's native Date Created select."""
    for element in driver.find_elements(By.TAG_NAME, "select"):
        if not _visible(element):
            continue
        select = Select(element)
        option_texts = [option.text.strip() for option in select.options]
        if "Custom Date Range" not in option_texts:
            continue
        if select.first_selected_option.text.strip() != "Custom Date Range":
            select.select_by_visible_text("Custom Date Range")
        # Some versions listen to both change and blur before rendering the
        # From/To popup.
        driver.execute_script(
            "arguments[0].dispatchEvent(new Event('change',{bubbles:true}));"
            "arguments[0].blur();",
            element,
        )
        return
    raise RuntimeError("Date Created select has no 'Custom Date Range' option")


def _date_inputs(driver):
    elements = driver.find_elements(By.CSS_SELECTOR, "input")
    visible = [element for element in elements if _visible(element)]
    date_like = []
    for element in visible:
        value = element.get_attribute("value") or ""
        placeholder = element.get_attribute("placeholder") or ""
        input_type = (element.get_attribute("type") or "").lower()
        if (input_type == "date" or "yyyy" in placeholder.lower() or
                ("-" in value and any(month in value.lower() for month in (
                    "jan", "feb", "mar", "apr", "may", "jun",
                    "jul", "aug", "sep", "oct", "nov", "dec",
                )))):
            date_like.append(element)
    return date_like


def _fill_input(element, value: str) -> None:
    element.click()
    element.send_keys(Keys.CONTROL, "a")
    element.send_keys(Keys.DELETE)
    element.send_keys(value)
    element.send_keys(Keys.TAB)


def _results_ready(driver) -> bool:
    body = driver.find_element(By.TAG_NAME, "body").text.lower()
    return "applying filters" not in body and bool(
        _elements_with_exact_text(driver, "Export results")
    )


def _wait_for_download(download_dir: Path, started_at: float, timeout: int) -> Path:
    """Return a stable, newly downloaded CSV, never a partial Chromium file."""
    deadline = time.time() + timeout
    previous_sizes: dict[Path, int] = {}
    while time.time() < deadline:
        partials = list(download_dir.glob("*.crdownload")) + list(download_dir.glob("*.tmp"))
        candidates = []
        for path in download_dir.glob("*.csv"):
            try:
                if path.stat().st_mtime >= started_at:
                    candidates.append(path)
            except OSError:
                continue
        for path in sorted(candidates, key=lambda p: p.stat().st_mtime, reverse=True):
            size = path.stat().st_size
            if size > 0 and previous_sizes.get(path) == size and not partials:
                return path
            previous_sizes[path] = size
        time.sleep(POLL_SECONDS)
    raise TimeoutError(f"No complete CSV download appeared within {timeout} seconds")


def _validate_csv(path: Path) -> int:
    """Ensure the portal response is a non-empty, parseable case CSV."""
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if not header or len(header) < 2:
            raise ValueError("Downloaded file does not contain a valid CSV header")
        normalized = {column.strip().lower() for column in header}
        if not ({"case number", "case #", "case"} & normalized):
            raise ValueError(f"Downloaded CSV is not a PTC case export: {header!r}")
        return sum(1 for row in reader if any(cell.strip() for cell in row))


def _atomic_replace(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, staging_name = tempfile.mkstemp(
        prefix=f".{destination.stem}-", suffix=".csv", dir=destination.parent
    )
    try:
        with os.fdopen(fd, "wb") as staging, source.open("rb") as downloaded:
            while chunk := downloaded.read(1024 * 1024):
                staging.write(chunk)
            staging.flush()
            os.fsync(staging.fileno())
        os.replace(staging_name, destination)
    except Exception:
        try:
            os.unlink(staging_name)
        except OSError:
            pass
        raise


def _configure_download_directory(driver, download_dir: Path) -> None:
    download_dir.mkdir(parents=True, exist_ok=True)
    params = {"behavior": "allow", "downloadPath": str(download_dir)}
    try:
        driver.execute_cdp_cmd("Browser.setDownloadBehavior", params)
    except Exception:
        driver.execute_cdp_cmd("Page.setDownloadBehavior", params)


def _run(driver, download_dir: Path, log: Callable[[str], None]) -> Path:
    log(f"Opening {PTC_URL}")
    driver.get(PTC_URL)
    WebDriverWait(driver, 45).until(lambda d: bool(_elements_with_exact_text(d, "Closed")))

    log("Checking Status: Closed")
    if _ensure_text_selected(driver, "Closed", log):
        time.sleep(FILTER_SETTLE_SECONDS)

    log("Checking Opened By: My Company")
    if _ensure_text_selected(driver, "My Company", log):
        time.sleep(FILTER_SETTLE_SECONDS)

    log("Selecting Date Created: Custom Date Range")
    _select_custom_date_range(driver)

    def find_two_inputs(d):
        inputs = _date_inputs(d)
        return inputs if len(inputs) >= 2 else False

    inputs = WebDriverWait(driver, 15).until(find_two_inputs)
    from_date = "01-Jan-2020"
    to_date = date.today().strftime("%d-%b-%Y")
    _fill_input(inputs[0], from_date)
    _fill_input(inputs[1], to_date)
    log(f"Applying date range {from_date} through {to_date}")
    try:
        _click_exact_text(driver, "Apply")
    except RuntimeError:
        _click_exact_text(driver, "Apply Filters")

    # The export link can remain in the DOM from the previous result set while
    # PTC builds the full filtered export. Honor the portal's long processing
    # window before treating that link as ready.
    log(f"Waiting {RESULTS_MIN_WAIT_SECONDS}s for PTC to build the full export")
    time.sleep(RESULTS_MIN_WAIT_SECONDS)
    log(f"Waiting up to {RESULTS_TIMEOUT_SECONDS}s for filtered results")
    WebDriverWait(driver, RESULTS_TIMEOUT_SECONDS, poll_frequency=2).until(_results_ready)
    _click_exact_text(driver, "Export results")

    log("Waiting for CSV export dialog")
    WebDriverWait(driver, 20).until(lambda d: bool(_elements_with_exact_text(d, "Download")))
    csv_tabs = _elements_with_exact_text(driver, "CSV")
    if csv_tabs:
        _click(driver, csv_tabs[0])

    started_at = time.time() - 1
    _click_exact_text(driver, "Download")
    log(f"Waiting up to {DOWNLOAD_TIMEOUT_SECONDS}s for download completion")
    return _wait_for_download(download_dir, started_at, DOWNLOAD_TIMEOUT_SECONDS)


def download_latest_ptc_csv() -> dict:
    """Run the PTC export and atomically replace ``data/Ptc.csv``."""
    messages: list[str] = []

    def log(message: str) -> None:
        line = f"[{datetime.now():%H:%M:%S}] {message}"
        messages.append(line)
        print(line)

    def result(success: bool, file: str | None = None) -> dict:
        return {"success": success, "message": "\n".join(messages), "file": file}

    driver = None
    try:
        if not ensure_edge_debug_ready(PTC_URL):
            raise RuntimeError("The dedicated Edge automation session could not be started")
        with AUTOMATION_LOCK:
            driver = build_driver()
            PTC_CSV_DEST.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="ptc-download-", dir=PTC_CSV_DEST.parent) as folder:
                download_dir = Path(folder)
                _configure_download_directory(driver, download_dir)
                downloaded = _run(driver, download_dir, log)
                row_count = _validate_csv(downloaded)
                _atomic_replace(downloaded, PTC_CSV_DEST)
        log(f"Saved {row_count} cases to {PTC_CSV_DEST}")
        return result(True, str(PTC_CSV_DEST))
    except TimeoutException as exc:
        log(f"Timed out while waiting for the PTC page: {exc}")
    except Exception as exc:
        log(f"PTC download failed: {type(exc).__name__}: {exc}")
        log(traceback.format_exc())
    finally:
        if driver is not None:
            try:
                driver.quit()
            except Exception:
                pass
    return result(False)


if __name__ == "__main__":
    outcome = download_latest_ptc_csv()
    print(outcome["message"])
    raise SystemExit(0 if outcome["success"] else 1)
