"""Download Incident Report_L2 and merge it into data/Snow.xlsx by Number."""

from __future__ import annotations

import os
import time
from datetime import datetime
from pathlib import Path

from common.utils.links import SNOW_AUTOMATION_URL
from common.tracker_timing_preferences import tracker_timing
from common.utils.automation_download_organizer import archive_tracker_export
from common.logger import setup_logger
from windchill_monitoring.module.edge_manager import (
    AUTOMATION_LOCK,
    DEBUG_PORT,
    ensure_edge_debug_ready,
    fresh_edge_for_tracker,
)

SERVICENOW_HOME = SNOW_AUTOMATION_URL
DEBUG_ADDRESS = f"127.0.0.1:{DEBUG_PORT}"
USER_DOWNLOADS = Path.home() / "Downloads"
_PROJECT = Path(__file__).resolve().parents[2]
SNOW_EXCEL_DEST = _PROJECT / "data" / "Snow.xlsx"
REPORT_NAME = "Incident Report_L2"
PAGE_TIMEOUT = 45
REPORT_TIMEOUT = 180
DOWNLOAD_TIMEOUT = 180
_activity_logger = setup_logger("operations_center")


def _activate_live_window(driver) -> str:
    """Select a live tab after attaching to an existing Chromium session.

    A newly attached driver can inherit Chromium's just-closed target as its
    current handle while another launch tab is already available.  Any first
    command then fails with ``no such window: web view not found`` unless the
    driver explicitly selects one of the handles reported by the browser.
    """
    handles = list(driver.window_handles)
    for handle in reversed(handles):
        try:
            driver.switch_to.window(handle)
            # Force a cheap round-trip so a closing target is rejected here.
            driver.execute_script("return document.readyState")
            return handle
        except Exception:
            continue
    raise RuntimeError("Edge automation session has no live browser window")


def _visible_text_element(driver, wanted: str, exact: bool = True):
    """Find the smallest visible text match, including inside open shadow roots."""
    return driver.execute_script(
        """
        const wanted = arguments[0].trim().toLowerCase(), exact = arguments[1];
        const roots = [document], visited = new Set();
        while (roots.length) {
          const root = roots.shift();
          if (!root || visited.has(root)) continue;
          visited.add(root);
          for (const el of root.querySelectorAll('*')) {
            if (el.shadowRoot) roots.push(el.shadowRoot);
            const norm = (el.innerText || el.textContent || '').trim().toLowerCase();
            const matches = exact ? norm === wanted : norm.includes(wanted);
            if (!matches || !el.getClientRects().length) continue;
            let childMatches = false;
            for (const child of el.children) {
              const ct = (child.innerText || child.textContent || '').trim().toLowerCase();
              if ((exact ? ct === wanted : ct.includes(wanted)) && child.getClientRects().length) {
                childMatches = true; break;
              }
            }
            if (!childMatches) return el;
          }
        }
        return null;
        """,
        wanted,
        exact,
    )


def _find_in_frames(driver, text: str, exact: bool = True):
    """Find text in regular or shadow-root-nested frames.

    ServiceNow's Next Experience shell puts the classic report iframe below
    one or more open shadow roots, so ``find_elements('iframe')`` on the main
    document cannot see it.
    """

    def shadow_frames():
        return driver.execute_script(
            """
            const roots = [document], visited = new Set(), frames = [];
            while (roots.length) {
              const root = roots.shift();
              if (!root || visited.has(root)) continue;
              visited.add(root);
              for (const el of root.querySelectorAll('*')) {
                const tag = (el.tagName || '').toLowerCase();
                if (tag === 'iframe' || tag === 'frame') frames.push(el);
                if (el.shadowRoot) roots.push(el.shadowRoot);
              }
            }
            return frames;
            """
        )

    def search(depth=0):
        element = _visible_text_element(driver, text, exact)
        if element:
            return element
        if depth >= 8:
            return None
        for frame in shadow_frames():
            try:
                driver.switch_to.frame(frame)
                found = search(depth + 1)
                if found:
                    return found  # Preserve the matching frame context.
                driver.switch_to.parent_frame()
            except Exception:
                try:
                    driver.switch_to.parent_frame()
                except Exception:
                    driver.switch_to.default_content()
        return None

    driver.switch_to.default_content()
    found = search()
    if not found:
        driver.switch_to.default_content()
    return found


def _wait_for_text(driver, text: str, timeout: int, exact: bool = True):
    deadline = time.time() + timeout
    while time.time() < deadline:
        element = _find_in_frames(driver, text, exact)
        if element:
            return element
        time.sleep(tracker_timing("ops_snow", "interaction_wait"))
    raise TimeoutError(f"Timed out waiting for visible text: {text}")


def _wait_for_clickable_text(driver, text: str, timeout: int):
    """Wait for a visible control whose disabled state has cleared."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        element = _find_in_frames(driver, text)
        if element:
            try:
                clickable = driver.execute_script(
                    """
                    const el = arguments[0];
                    const control = el.closest('button,a,input,[role="button"]') || el;
                    const ariaDisabled = (control.getAttribute('aria-disabled') || '').toLowerCase();
                    const classes = (control.className || '').toString().toLowerCase();
                    return !control.disabled && ariaDisabled !== 'true'
                        && !classes.includes('disabled')
                        && getComputedStyle(control).pointerEvents !== 'none';
                    """,
                    element,
                )
                if clickable and element.is_enabled():
                    return element
            except Exception:
                pass
        time.sleep(tracker_timing("ops_snow", "interaction_wait"))
    raise TimeoutError(f"Timed out waiting for enabled control: {text}")


def _click(element, driver):
    try:
        element.click()
    except Exception:
        driver.execute_script("arguments[0].click()", element)


def _xlsx_snapshot(folder: Path):
    result = {}
    if folder.exists():
        for path in folder.glob("*.xlsx"):
            try:
                result[path.resolve()] = (path.stat().st_mtime_ns, path.stat().st_size)
            except OSError:
                pass
    return result


def _wait_for_new_xlsx(folder: Path, before: dict, timeout: int = DOWNLOAD_TIMEOUT) -> Path:
    deadline, stable = time.time() + timeout, {}
    while time.time() < deadline:
        for path, state in _xlsx_snapshot(folder).items():
            if path in before and state == before[path]:
                continue
            if any(folder.glob(f"{path.name}*.crdownload")) or state[1] <= 0:
                continue
            stable[path] = stable.get(path, 0) + 1
            if stable[path] >= 2:
                return path
        time.sleep(tracker_timing("ops_snow", "interaction_wait"))
    raise TimeoutError(f"No completed .xlsx download appeared in {folder} after {timeout}s")


def _close_completed_report_tab(driver) -> bool:
    """Close the ServiceNow report target as soon as its file is complete.

    Workbook merging and archival do not need the browser.  Keeping the report
    target open until that disk work finishes made a successful export look
    stuck and could leave it visible for several minutes on slower PROD disks.
    """
    try:
        driver.close()
        remaining = list(driver.window_handles)
        if remaining:
            driver.switch_to.window(remaining[-1])
        return True
    except Exception:
        return False


def _merge_incident_workbooks(existing_path: Path, latest_path: Path) -> dict:
    """Merge latest into existing by Number, with latest rows taking priority.

    This follows the Excel Merge module's replace-and-append behavior. Columns
    found only in one workbook are retained; for a matching Number, every
    column supplied by the latest export (including blank values) wins.
    """
    import pandas as pd

    existing_path = Path(existing_path).resolve()
    latest_path = Path(latest_path).resolve()
    if not existing_path.exists():
        raise FileNotFoundError(f"Existing ServiceNow workbook not found: {existing_path}")

    def normalize(frame):
        frame = frame.copy()
        frame.columns = [str(column).strip().lower() for column in frame.columns]
        if frame.columns.duplicated().any():
            duplicates = sorted(set(frame.columns[frame.columns.duplicated()].tolist()))
            raise ValueError(f"Duplicate columns after normalization: {', '.join(duplicates)}")
        return frame.fillna("")

    old_df = normalize(pd.read_excel(existing_path, engine="openpyxl"))
    new_df = normalize(pd.read_excel(latest_path, engine="openpyxl"))
    if old_df.empty:
        raise ValueError("Existing ServiceNow workbook is empty")
    if new_df.empty:
        raise ValueError("Downloaded ServiceNow workbook is empty")
    if "number" not in old_df.columns or "number" not in new_df.columns:
        raise ValueError("Both ServiceNow workbooks must contain a Number column")

    for frame in (old_df, new_df):
        frame["number"] = frame["number"].astype(str).str.strip()
    if (new_df["number"] == "").any():
        raise ValueError("Downloaded ServiceNow workbook contains a blank Number")

    old_df = old_df.drop_duplicates(subset=["number"], keep="last")
    new_df = new_df.drop_duplicates(subset=["number"], keep="last")
    old_keys = set(old_df["number"])
    new_keys = set(new_df["number"])

    # Keep the established Snow.xlsx column order, then append any columns
    # introduced by the new ServiceNow export.
    columns = list(old_df.columns) + [column for column in new_df.columns if column not in old_df.columns]
    old_aligned = old_df.reindex(columns=columns, fill_value="")
    new_aligned = new_df.reindex(columns=columns, fill_value="")

    # For columns absent from the latest export, retain existing information
    # on matching incidents. Columns present in latest always win, even blank.
    latest_columns = set(new_df.columns)
    old_by_key = old_aligned.set_index("number", drop=False)
    for row_index, row in new_aligned.iterrows():
        key = row["number"]
        if key not in old_keys:
            continue
        for column in columns:
            if column not in latest_columns:
                new_aligned.at[row_index, column] = old_by_key.at[key, column]

    # The report is the authoritative L2 membership snapshot. An active
    # incident missing from the latest export has normally moved to another
    # assignment group; retaining it made every downstream view count it
    # forever. Keep absent terminal records only as historical data.
    absent = old_aligned[~old_aligned["number"].isin(new_keys)]
    state_column = next(
        (column for column in ("incident state", "state", "status") if column in absent.columns),
        None,
    )
    terminal_states = {"resolved", "closed", "cancelled", "canceled"}
    if state_column:
        terminal_mask = absent[state_column].astype(str).str.strip().str.casefold().isin(terminal_states)
        retained = absent[terminal_mask]
    else:
        retained = absent.iloc[0:0]
    removed_active = len(absent) - len(retained)
    merged = pd.concat([retained, new_aligned], ignore_index=True)
    merged = merged.drop_duplicates(subset=["number"], keep="last")

    existing_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = existing_path.with_name(f".{existing_path.stem}.{os.getpid()}.tmp.xlsx")
    try:
        merged.to_excel(temporary, index=False, engine="openpyxl")
        verification = pd.read_excel(temporary, engine="openpyxl")
        if len(verification) != len(merged) or "number" not in [str(c).strip().lower() for c in verification.columns]:
            raise RuntimeError("Merged workbook verification failed")
        os.replace(temporary, existing_path)
    finally:
        if temporary.exists():
            temporary.unlink()

    return {
        "total_rows": len(merged),
        "updated_rows": len(old_keys & new_keys),
        "new_rows": len(new_keys - old_keys),
        "retained_rows": len(old_keys - new_keys),
        "retained_historical_rows": len(retained),
        "removed_active_rows": removed_active,
    }


@fresh_edge_for_tracker(SERVICENOW_HOME)
def download_incident_report(downloads_dir: Path | None = None) -> dict:
    global PAGE_TIMEOUT, REPORT_TIMEOUT, DOWNLOAD_TIMEOUT
    PAGE_TIMEOUT = tracker_timing("ops_snow", "page_timeout")
    REPORT_TIMEOUT = tracker_timing("ops_snow", "report_timeout")
    DOWNLOAD_TIMEOUT = tracker_timing("ops_snow", "download_timeout")
    """Export Incident Report_L2 to Excel and retain its downloaded filename."""
    if downloads_dir is None:
        from common.utils.browser_downloads import module_download_directory
        downloads_dir = module_download_directory("snow")
    downloads = Path(downloads_dir).expanduser().resolve()
    downloads.mkdir(parents=True, exist_ok=True)
    messages = []

    def log(message, *, level="info"):
        line = f"[{datetime.now():%H:%M:%S}] {message}"
        messages.append(line)
        print(line)
        getattr(_activity_logger, level, _activity_logger.info)(message)

    lock_acquired = False
    driver = None
    try:
        from selenium import webdriver
        from selenium.webdriver.common.action_chains import ActionChains
        from selenium.webdriver.edge.options import Options
        from selenium.webdriver.edge.service import Service

        log(f"Ensuring Edge debug session is available at {DEBUG_ADDRESS}")
        if not ensure_edge_debug_ready(start_url=SERVICENOW_HOME, wait_secs=30):
            raise RuntimeError(
                f"Microsoft Edge debug session could not be started at {DEBUG_ADDRESS}"
            )

        lock_acquired = AUTOMATION_LOCK.acquire(timeout=DOWNLOAD_TIMEOUT + REPORT_TIMEOUT)
        if not lock_acquired:
            raise TimeoutError("Another browser automation is still using the Edge debug session")

        options = Options()
        options.add_experimental_option("debuggerAddress", DEBUG_ADDRESS)
        # Let Selenium Manager resolve the driver for the installed Edge build.
        # The repository copy can lag behind corporate Edge updates and caused
        # SessionNotCreatedException (driver 151 versus browser 153).
        driver = webdriver.Edge(
            service=Service(popen_kw={"close_fds": True}), options=options
        )
        from common.utils.browser_downloads import configure_download_directory
        downloads = configure_download_directory(driver, downloads)
        active_handle = _activate_live_window(driver)
        log(f"Attached to live Edge tab {active_handle}")
        log(f"Opening {SERVICENOW_HOME}")
        driver.get(SERVICENOW_HOME)
        handles_before = set(driver.window_handles)
        _click(_wait_for_text(driver, REPORT_NAME, PAGE_TIMEOUT), driver)
        # Favorites normally navigate in-place, but some ServiceNow setups
        # open saved reports in another tab.
        for _ in range(10):
            new_handles = [h for h in driver.window_handles if h not in handles_before]
            if new_handles:
                driver.switch_to.window(new_handles[-1])
                break
            time.sleep(tracker_timing("ops_snow", "tab_poll_interval"))
        log(f"Opened {REPORT_NAME}; waiting for the result table")

        from common.utils.wait_timer_banner import show_wait_timer, clear_wait_timer
        show_wait_timer(driver, REPORT_TIMEOUT, "Report results")
        try:
            header = _wait_for_text(driver, "Number", REPORT_TIMEOUT)
        finally:
            clear_wait_timer(driver)
        before = _xlsx_snapshot(downloads)
        driver.execute_script("arguments[0].scrollIntoView({block:'center'})", header)
        ActionChains(driver).context_click(header).perform()
        export_item = _wait_for_text(driver, "Export", 20)
        ActionChains(driver).move_to_element(export_item).perform()
        time.sleep(tracker_timing("ops_snow", "interaction_wait"))
        excel_item = _find_in_frames(driver, "Excel (.xlsx)")
        if not excel_item:
            _click(export_item, driver)
            excel_item = _wait_for_text(driver, "Excel (.xlsx)", 15)
        _click(excel_item, driver)
        log("Requested Excel (.xlsx) export; waiting for ServiceNow to build it")

        # Selecting the format does not download immediately. ServiceNow first
        # builds the workbook asynchronously, then displays an "Export
        # Complete" dialog with a separate Download button.
        show_wait_timer(driver, REPORT_TIMEOUT, "Building export")
        try:
            download_button = _wait_for_clickable_text(driver, "Download", REPORT_TIMEOUT)
        finally:
            clear_wait_timer(driver)
        _click(download_button, driver)
        log("Export complete; clicked Download")

        show_wait_timer(driver, DOWNLOAD_TIMEOUT, "XLSX download")
        try:
            downloaded = _wait_for_new_xlsx(downloads, before)
        finally:
            clear_wait_timer(driver)
        log(f"Download complete and retained: {downloaded}")
        if _close_completed_report_tab(driver):
            log("Closed ServiceNow report tab immediately after download completion")
        else:
            log("Could not close ServiceNow report tab immediately; final cleanup will retry", level="warning")
        merge = _merge_incident_workbooks(SNOW_EXCEL_DEST, downloaded)
        log(
            "Merged into data/Snow.xlsx by Number: "
            f"{merge['updated_rows']} updated, {merge['new_rows']} new, "
            f"{merge['retained_historical_rows']} historical retained, "
            f"{merge['removed_active_rows']} active no longer in L2 removed "
            f"({merge['total_rows']} total)"
        )
        try:
            downloaded = archive_tracker_export(downloaded, "snow")
            log(f"Raw ServiceNow export archived: {downloaded}")
        except Exception as exc:
            log(f"Raw ServiceNow export archive failed; source retained: {exc}")
        return {
            "success": True,
            "file": str(downloaded),
            "merged_file": str(SNOW_EXCEL_DEST),
            "merge": merge,
            "message": "\n".join(messages),
        }
    except Exception as exc:
        log(f"ServiceNow download failed: {exc}", level="error")
        return {"success": False, "file": None, "message": "\n".join(messages)}
    finally:
        if driver is not None:
            try:
                driver.quit()
            except Exception:
                pass
        if lock_acquired:
            AUTOMATION_LOCK.release()


if __name__ == "__main__":
    result = download_incident_report()
    print(result["message"])
    raise SystemExit(0 if result["success"] else 1)
