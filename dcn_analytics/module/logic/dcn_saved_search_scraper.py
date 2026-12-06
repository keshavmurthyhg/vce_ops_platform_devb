"""
dcn_saved_search_scraper.py

Runs a Windchill saved search for DCN (Design Change Notice) records and
exports the results to XLSX — the same click-path as the WM cadadmin
checkout scraper:

  1. Navigate to Windchill homepage  (#ptc1/homepage)
  2. Expand the Navigator left sidebar (Search | Browse panel)
  3. Click the named saved search under Saved Searches > Created by Me
  4. Wait for the search results table to load
  5. Click Actions -> Export List to File -> Export List to XLSX
  6. Wait for the XLSX file to appear in the Downloads folder, parse it
  7. Merge the parsed rows into the shared history workbook (deduped)
  8. Delete the downloaded XLSX from the Downloads folder

Reuses the shared Edge automation profile (port 9222) and Navigator/export
click helpers from windchill_monitoring's cadadmin scraper — same
Windchill instance, same saved-search UI mechanics.
"""
import os
import time
from datetime import date, datetime
from common.utils.timezones import berlin_iso
from urllib.parse import urlsplit, urlunsplit

from windchill_monitoring.module.edge_manager import (
    build_driver, ensure_edge_debug_ready, restart_edge_debug, serialized_automation_sequence,
    WINDCHILL_BASE,
)
from windchill_monitoring.module.cadadmin_checkout_scraper import (
    _ensure_valid_window, _js_click, _find_by_text,
    _expand_navigator_search, _get_search_results_container,
    _wait_for_result_count, _save_debug_snapshot,
    _click_results_xlsx,
)

from dcn_analytics.module.logic.dcn_history_store import merge_and_save

from selenium.common.exceptions import (
    InvalidSessionIdException, WebDriverException, NoSuchWindowException
)

from common.logger import setup_logger
from common.tracker_timing_preferences import tracker_timing
from common.utils.preferences import load_preferences
from common.utils.automation_download_organizer import archive_completed_export
from common.utils.wait_timer_banner import (
    clear_wait_timer,
    show_wait_timer,
)

log = setup_logger("dcn_analytics")

WINDCHILL_HOME_URL = f"{WINDCHILL_BASE}/app/#ptc1/homepage"

# Edge's default download location
DOWNLOADS_DIR = os.path.join(os.path.expanduser("~"), "Downloads")


def _downloads_dir():
    from common.utils.browser_downloads import module_download_directory
    return str(module_download_directory("dcn"))


def _same_page(left, right):
    """Compare browser URLs while ignoring fragments and trailing slashes."""
    def normalized(value):
        parts = urlsplit(value or "")
        path = parts.path.rstrip("/") or "/"
        return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, parts.query, ""))

    return normalized(left) == normalized(right)

SEARCH_INITIAL_WAIT_SECONDS = 60
SEARCH_RESULT_TIMEOUT_SECONDS = 60
# Windchill full-range exports commonly spend about ten minutes generating
# server-side before Edge creates the completed local workbook.
DOWNLOAD_TIMEOUT_SECONDS = 15 * 60
DOWNLOAD_POLL_INTERVAL_SECONDS = 1.5
CREATED_ON_FROM_ID = "thePersistInfo__DOT__createStamp1_SearchDateFromDate"
CREATED_ON_TO_ID = "thePersistInfo__DOT__createStamp1_SearchDateToDate"

# job_key -> fallback Windchill saved search name, also the source of truth
# for which job keys exist. The name actually used at run time comes from
# preferences (jobs.<key>.saved_search_name, editable from Settings &
# Preferences -> Automation) so a rename/rotation of the Windchill saved
# search (e.g. the yearly "DCN_25Aug2023-30Sep20XX" full-range search) can be
# corrected without a code change. These are only the defaults a fresh
# preferences file is seeded with.
SAVED_SEARCHES = {
    "yesterday":  "DCN_Yesterday",
    "today":      "DCN_Today",
    "full_range": "DCN_25Aug2023-30Sep2027",
}


def _resolve_saved_search_name(job_key):
    """Preferences override the SAVED_SEARCHES default, per job."""
    from dcn_analytics.module.logic.dcn_scheduler import DCN_DEFAULTS
    prefs = load_preferences("dcn", DCN_DEFAULTS)
    job_prefs = prefs.get("automation", {}).get("jobs", {}).get(job_key, {})
    return job_prefs.get("saved_search_name") or SAVED_SEARCHES.get(job_key)


# ── XLSX download helpers ──────────────────────────────────────────────────────

def _snapshot_downloads():
    snap = {}
    try:
        for f in os.listdir(_downloads_dir()):
            if f.lower().endswith(".xlsx"):
                path = os.path.join(_downloads_dir(), f)
                snap[path] = os.path.getmtime(path)
    except Exception as e:
        log.warning(f"Downloads snapshot error: {e}")
    return snap


def _wait_for_new_xlsx(before_snap, timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            for f in os.listdir(_downloads_dir()):
                if not f.lower().endswith(".xlsx") or f.endswith(".crdownload"):
                    continue
                path = os.path.join(_downloads_dir(), f)
                mtime = os.path.getmtime(path)
                if path not in before_snap or mtime > before_snap[path] + 2:
                    time.sleep(DOWNLOAD_POLL_INTERVAL_SECONDS)   # let the file finish writing
                    return path
        except Exception:
            pass
        time.sleep(DOWNLOAD_POLL_INTERVAL_SECONDS)
    return None


def _delete_downloaded_file(path):
    """Remove the exported XLSX from Downloads once it's parsed — the data
    now lives in the merged history workbook, no need to keep the raw export."""
    try:
        os.remove(path)
        log.info(f"Removed downloaded file: {os.path.basename(path)}")
    except Exception as e:
        log.warning(f"Could not remove downloaded file {path}: {e}")


# ── XLSX parsing (generic — keeps every Windchill export column as-is) ────────

def _parse_xlsx_file(path):
    """Parse a Windchill DCN export into normalized row dicts. Returns (rows, count)."""
    try:
        import openpyxl
    except ImportError:
        log.error("openpyxl not installed — run: pip install openpyxl")
        return [], 0


    rows = []
    ts = berlin_iso()
    try:
        wb = openpyxl.load_workbook(path, data_only=True)
        ws = wb.active
        headers = []
        for row in ws.iter_rows(values_only=True):
            if all(c is None or str(c).strip() == "" for c in row):
                continue
            if not headers:
                headers = [str(c or "").strip() for c in row]
                continue
            obj = {
                name: "" if value is None else str(value).strip()
                for name, value in zip(headers, row) if name
            }
            if obj.get("Number"):
                obj["capture_timestamp"] = ts
                rows.append(obj)
        return rows, len(rows)
    except Exception as exc:
        log.error("XLSX parse error: %s", exc, exc_info=True)
        return [], 0


def _filter_rows_for_date_window(rows, date_from, date_to):
    """Keep only DCNs created inside an inclusive recovery window."""
    if not rows or not date_from or not date_to:
        return rows
    import pandas as pd
    from dcn_analytics.module.utils.dcn_parsers import parse_created_date

    start = pd.Timestamp(date.fromisoformat(str(date_from)))
    # Compare against the next midnight so every time on date_to is included.
    end_exclusive = pd.Timestamp(date.fromisoformat(str(date_to))) + pd.Timedelta(days=1)
    created = parse_created_date(pd.Series([row.get("Created On", "") for row in rows]))
    filtered = [
        row for row, timestamp in zip(rows, created)
        if pd.notna(timestamp) and start <= timestamp < end_exclusive
    ]
    log.info(
        "Catch-up date filter %s through %s retained %s of %s exported row(s).",
        date_from, date_to, len(filtered), len(rows),
    )
    return filtered


def _scrape_dcn_results_grid(driver, results_panel, expected_count=None):
    """Collect populated DCN rows from Windchill when XLSX export is unavailable."""
    if results_panel is None:
        return [], 0
    captured = {}
    capture_timestamp = berlin_iso()
    driver.execute_script("""
const sc = arguments[0].querySelector('.x-grid3-scroller, .x-grid-view');
if (sc) { sc.scrollTop = 0; sc.dispatchEvent(new Event('scroll', {bubbles:true})); }
""", results_panel)
    for _ in range(250):
        page_rows = driver.execute_script(r"""
const root = arguments[0];
const clean = value => (value || '').replace(/\s+/g, ' ').trim();
const headers = [...root.querySelectorAll('.x-grid3-hd-inner, .x-grid-hd-inner')]
  .map(header => clean(header.textContent));
return [...root.querySelectorAll('.x-grid3-row, .x-grid-row')].map(row => {
  const cells = [...row.querySelectorAll('.x-grid3-cell-inner, .x-grid-cell-inner')];
  const record = {};
  cells.forEach((cell, index) => {
    const header = headers[index];
    if (header) record[header] = clean(cell.textContent);
  });
  return record;
});
""", results_panel) or []
        for row in page_rows:
            number = str(row.get("Number", "")).strip()
            if number:
                row["capture_timestamp"] = capture_timestamp
                captured[number] = row
        if expected_count is not None and len(captured) >= expected_count:
            break
        movement = driver.execute_script("""
const sc = arguments[0].querySelector('.x-grid3-scroller, .x-grid-view');
if (!sc) return 'none';
const before = sc.scrollTop;
sc.scrollTop = Math.min(sc.scrollTop + Math.max(200, sc.clientHeight - 40), sc.scrollHeight);
sc.dispatchEvent(new Event('scroll', {bubbles:true}));
return sc.scrollTop > before ? 'moved' : 'bottom';
""", results_panel)
        if movement != "moved":
            break
        time.sleep(0.35)
    rows = list(captured.values())
    log.info("DCN populated-results fallback collected %s row(s).", len(rows))
    return rows, len(rows)


def _finish_dcn_grid_fallback(driver, *, job_key, saved_search_name, count,
                              date_from, date_to, save_history, reason):
    """Persist populated UI results when the preferred XLSX path fails."""
    log.warning("[%s] XLSX collection failed (%s); using populated results grid.",
                job_key, reason)
    results_panel = _get_search_results_container(driver)
    rows, _ = _scrape_dcn_results_grid(driver, results_panel, expected_count=count)
    # Direct recovery results already come from the exact Created On criteria.
    # The visible grid may not include a Created On column, so applying the
    # XLSX-only local date filter here would incorrectly discard valid rows.
    row_count = len(rows)
    if count is None or row_count != count:
        return {
            "success": False, "job": job_key, "count": count or 0, "new_count": 0,
            "message": (
                f"XLSX failed and populated-results fallback collected "
                f"{row_count} of {count if count is not None else 'unknown'} DCNs; "
                "history was not changed."
            ),
            "data_source": "populated_results_grid",
        }
    new_count = 0
    if save_history and rows:
        new_count = merge_and_save(rows, authoritative_range=False)
    if new_count is None:
        return {
            "success": False, "job": job_key, "count": row_count, "new_count": 0,
            "message": "Grid fallback collected all DCNs, but the history workbook is locked.",
            "data_source": "populated_results_grid",
        }
    return {
        "success": True,
        "job": job_key,
        "saved_search": saved_search_name,
        "count": row_count,
        "new_count": new_count,
        "message": (
            f"'{saved_search_name}': {row_count} row(s) collected from populated "
            f"results after XLSX failure, {new_count} new."
        ),
        "data_source": "populated_results_grid",
    }


def _submit_created_on_date_window(driver, date_from, date_to, timeout=30):
    """Set exact Created On dates on an open Advanced Search and submit it."""
    deadline = time.time() + timeout
    controls = None
    while time.time() < deadline:
        controls = driver.execute_script("""
const mode = document.querySelector(
  'select[id^="thePersistInfo__DOT__createStamp"][id$="_SearchDateSinceCombo"]'
);
if (!mode) return null;
const stem = mode.id.slice(0, -'_SearchDateSinceCombo'.length);
const from = document.getElementById(stem + '_SearchDateFromDate');
const to = document.getElementById(stem + '_SearchDateToDate');
return from && to ? {modeId:mode.id, fromId:from.id, toId:to.id} : null;
""")
        if controls:
            break
        time.sleep(0.5)
    if not controls:
        raise RuntimeError("Created On recovery date controls did not load")

    mode_set = driver.execute_script("""
const mode=document.getElementById(arguments[0]);
if(!mode) return false;
mode.value='2';
mode.dispatchEvent(new Event('change', {bubbles:true}));
if(window.PTC?.search?.updateAngularModel) window.PTC.search.updateAngularModel(mode,'sinceCombo');
return mode.value === '2';
""", controls["modeId"])
    if not mode_set:
        raise RuntimeError("Created On 'Choose Date Range' could not be selected")

    updated = driver.execute_script("""
const setDate = (id, value, modelField) => {
  const input = document.getElementById(id);
  if (!input) return false;
  input.value = value;
  input.setAttribute('value', value);
  input.dispatchEvent(new Event('input', {bubbles: true}));
  input.dispatchEvent(new Event('keyup', {bubbles: true}));
  input.dispatchEvent(new Event('change', {bubbles: true}));
  if (window.PTC?.search?.updateAngularModel) {
    window.PTC.search.updateAngularModel(input, modelField);
  }
  return true;
};
return setDate(arguments[0], arguments[2], 'fromDate') &&
       setDate(arguments[1], arguments[3], 'toDate');
""", controls["fromId"], controls["toId"], date_from, date_to)
    if not updated:
        raise RuntimeError("Could not set the Created On recovery date controls")

    search_control = driver.execute_script("""
const controls = [...document.querySelectorAll('button.x-btn-text,button,input[type=button],input[type=submit]')];
const search = controls.find(element => {
  const label = (element.value || element.innerText || '').trim();
  return element.tagName === 'BUTTON' && label === 'Search' &&
    !element.closest('[id*=globalSearch], [class*=globalSearch]');
});
return search || null;
""")
    if search_control is None:
        raise RuntimeError("Could not submit the exact-date DCN recovery search")
    search_control.click()
    submit_deadline = time.time() + 20
    submitted = False
    while time.time() < submit_deadline:
        submitted = driver.execute_script("""
const text = document.body?.innerText || '';
return text.includes('Search Results') ||
  Boolean(document.querySelector('[id*="searchResults"], [class*="searchResults"]'));
""")
        if submitted:
            break
        time.sleep(0.5)
    if not submitted:
        raise RuntimeError("Windchill did not open Search Results after clicking Search")
    log.info("Recovery search submitted with Created On %s through %s.", date_from, date_to)


def _wait_for_search_spinner(driver, timeout):
    """Continue as soon as visible Windchill result-loading indicators vanish."""
    deadline = time.time() + timeout
    show_wait_timer(driver, timeout, "DCN search results")
    try:
        while time.time() < deadline:
            state = driver.execute_script(r"""
const visible = element => {
  const style = getComputedStyle(element);
  const rect = element.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0 &&
    style.display !== 'none' && style.visibility !== 'hidden';
};
const results = Boolean(document.querySelector('#searchResultTableDiv')) ||
  [...document.querySelectorAll('div,span,td')].some(element =>
    (element.textContent || '').trim().startsWith('Search Results') && visible(element)
  );
const loading = [...document.querySelectorAll('div,span,td')].some(element =>
  (element.textContent || '').trim() === 'Loading...' && visible(element)
);
const finalCount = [...document.querySelectorAll('div,span,td')].some(element =>
  /^\(\s*\d+\s+objects?\s*\)$/.test((element.textContent || '').trim()) && visible(element)
);
return {results, loading, finalCount};
""") or {}
            if state.get("finalCount") or (state.get("results") and not state.get("loading")):
                return
            time.sleep(0.5)
    finally:
        clear_wait_timer(driver)
    raise TimeoutError("Windchill Search Results loading spinner did not disappear")


# ── Main scrape orchestration ──────────────────────────────────────────────────

@serialized_automation_sequence
def run_dcn_saved_search(job_key, save_history=True, *, date_from=None, date_to=None,
                         saved_search_job_key=None, direct_advanced_search=False):
    """
    Run one of the DCN saved searches (see SAVED_SEARCHES) and return dict:
    {success, job, saved_search, count, new_count, message}
    """
    global SEARCH_INITIAL_WAIT_SECONDS, SEARCH_RESULT_TIMEOUT_SECONDS
    global DOWNLOAD_TIMEOUT_SECONDS, DOWNLOAD_POLL_INTERVAL_SECONDS
    search_job_key = saved_search_job_key or job_key
    timing_key = (
        "dcn_catchup" if job_key == "catchup"
        else f"dcn_{search_job_key}" if search_job_key in {"today", "full_range"}
        else "dcn_yesterday"
    )
    SEARCH_INITIAL_WAIT_SECONDS = tracker_timing(timing_key, "initial_search_wait")
    SEARCH_RESULT_TIMEOUT_SECONDS = tracker_timing(timing_key, "search_result_timeout")
    DOWNLOAD_TIMEOUT_SECONDS = tracker_timing(timing_key, "download_timeout")
    DOWNLOAD_POLL_INTERVAL_SECONDS = tracker_timing(timing_key, "download_poll_interval")
    if search_job_key not in SAVED_SEARCHES:
        return {
            "success": False, "job": job_key, "count": 0, "new_count": 0,
            "message": f"Unknown DCN automation job '{job_key}'."
        }
    saved_search_name = _resolve_saved_search_name(search_job_key)

    if direct_advanced_search:
        log.info(
            "[%s] Starting fresh DCN Advanced Search (Change Notice, All Contexts, %s to %s)",
            job_key, date_from, date_to,
        )
    else:
        log.info(f"[{job_key}] Starting DCN saved-search run: '{saved_search_name}'")

    try:
        edge_ready = ensure_edge_debug_ready(
            start_url=WINDCHILL_HOME_URL,
            wait_secs=25,
        )
        if not edge_ready:
            log.warning(
                f"[{job_key}] Edge readiness handshake returned false; "
                "restarting the dedicated automation profile."
            )
            if not restart_edge_debug(start_url=WINDCHILL_HOME_URL, wait_secs=25):
                return {
                    "success": False, "job": job_key, "count": 0, "new_count": 0,
                    "message": "Edge automation profile could not be restarted.",
                }
        driver = build_driver()
    except Exception as e:
        log.error(f"[{job_key}] Could not connect to Edge debug session: {e}")
        return {
            "success": False, "job": job_key, "count": 0, "new_count": 0,
            "message": f"Could not connect to Edge debug session: {e}"
        }

    try:
        if not _ensure_valid_window(driver):
            log.error(f"[{job_key}] No valid Edge window available.")
            return {"success": False, "job": job_key, "count": 0, "new_count": 0,
                    "message": "No valid Edge window available."}

        log.info(f"[{job_key}] Navigating to Windchill homepage…")
        # The readiness handshake already navigated to this exact page while
        # its host-scoped credential interceptor was active. Re-navigating
        # after that interceptor is removed recreates Chromium's native HTTP
        # credential prompt, so retain the authenticated target when present.
        if direct_advanced_search or not _same_page(driver.current_url, WINDCHILL_HOME_URL):
            driver.get(WINDCHILL_HOME_URL)
        time.sleep(tracker_timing(timing_key, "page_load_wait"))

        if direct_advanced_search:
            from dcn_analytics.module.logic.dcn_failed_dates_scraper import (
                submit_failed_dates_advanced_search,
            )
            submit_failed_dates_advanced_search(driver, date_from, date_to)
        else:
            log.info(f"[{job_key}] Expanding Navigator search panel…")
            _expand_navigator_search(driver)
            time.sleep(tracker_timing(timing_key, "navigator_settle_wait"))

            log.info(f"[{job_key}] Looking for saved search '{saved_search_name}'…")
            el = _find_by_text(driver, saved_search_name)
            if not el:
                log.warning(f"[{job_key}] Saved search '{saved_search_name}' not found in Navigator.")
                return {
                    "success": False, "job": job_key, "count": 0, "new_count": 0,
                    "message": (
                        f"Saved search '{saved_search_name}' not found in Navigator. "
                        f"URL: {driver.current_url[:80]}"
                    )
                }
            log.info(f"[{job_key}] Found — clicking via JS…")
            _js_click(driver, el)

        log.info(f"[{job_key}] Waiting for the Search Results spinner to disappear…")
        _wait_for_search_spinner(driver, SEARCH_INITIAL_WAIT_SECONDS)
        log.info(f"[{job_key}] Polling for result count…")
        count = _wait_for_result_count(
            driver,
            timeout=SEARCH_RESULT_TIMEOUT_SECONDS,
        )
        log.info(f"[{job_key}] Result count: {count}")

        _save_debug_snapshot(driver, f"dcn_{job_key}_search_result")

        results_panel = _get_search_results_container(driver)
        if results_panel is None:
            log.warning(f"[{job_key}] Could not find #searchResultTableDiv.")

        if count == 0:
            return {
                "success": True, "job": job_key, "saved_search": saved_search_name,
                "count": 0, "new_count": 0,
                "message": f"'{saved_search_name}' returned 0 objects."
            }

        log.info(f"[{job_key}] {count} objects — exporting to XLSX…")
        # Keep Edge's actual destination aligned with the directory monitored
        # by _wait_for_new_xlsx, regardless of the debug profile preference.
        from common.utils.browser_downloads import configure_download_directory
        configure_download_directory(driver, _downloads_dir())
        before_snap = _snapshot_downloads()
        rows, row_count = [], 0
        search_handle = driver.current_window_handle
        handles_before_export = set(driver.window_handles)

        # Invoke the ExtJS menu action directly. Windchill's Actions menu is
        # taller than a small Edge viewport, so "Export List to File" may sit
        # below the visible menu and Selenium cannot click it. This shared
        # helper resolves the results-panel Actions component and its XLSX
        # child action without depending on viewport size or menu scrolling.
        try:
            format_clicked = _click_results_xlsx(driver)
        except Exception as exc:
            log.warning(f"[{job_key}] XLSX menu action failed: {exc}")
            format_clicked = False
        if not format_clicked:
            log.warning(f"[{job_key}] Could not find the XLSX export-format menu item.")
            return _finish_dcn_grid_fallback(
                driver,
                job_key=job_key,
                saved_search_name=saved_search_name,
                count=count,
                date_from=date_from,
                date_to=date_to,
                save_history=save_history,
                reason="XLSX export menu was unavailable",
            )

        # Windchill opens the export request in a new foreground tab. Selenium
        # remains attached to the results tab, so a timer injected there is
        # invisible to the person watching the "Export List to File" screen.
        # Select the new tab before rendering the long download countdown.
        export_handles = [
            handle for handle in driver.window_handles
            if handle not in handles_before_export
        ]
        if export_handles:
            driver.switch_to.window(export_handles[-1])

        # The Windchill export tab may close itself as soon as the server has
        # handed the workbook to Edge.  The filesystem download can still be
        # completing at that point, so browser UI failures must not abort the
        # independent download-directory poll.
        try:
            show_wait_timer(
                driver,
                DOWNLOAD_TIMEOUT_SECONDS,
                "DCN XLSX download",
            )
        except (InvalidSessionIdException, WebDriverException, NoSuchWindowException) as exc:
            log.warning(
                f"[{job_key}] Export tab unavailable while download starts; "
                f"continuing to monitor the download directory: {exc}"
            )
        try:
            xlsx_path = _wait_for_new_xlsx(
                before_snap,
                timeout=DOWNLOAD_TIMEOUT_SECONDS,
            )
        finally:
            try:
                clear_wait_timer(driver)
            except (InvalidSessionIdException, WebDriverException, NoSuchWindowException):
                pass
            try:
                driver.switch_to.window(search_handle)
            except (InvalidSessionIdException, WebDriverException, NoSuchWindowException):
                pass
        if not xlsx_path:
            log.warning(
                f"[{job_key}] Timed out after {DOWNLOAD_TIMEOUT_SECONDS:g}s "
                "waiting for the exported XLSX to download."
            )
            return _finish_dcn_grid_fallback(
                driver,
                job_key=job_key,
                saved_search_name=saved_search_name,
                count=count,
                date_from=date_from,
                date_to=date_to,
                save_history=save_history,
                reason=f"XLSX download timed out after {DOWNLOAD_TIMEOUT_SECONDS / 60:g} minutes",
            )

        log.info(f"[{job_key}] Downloaded: {os.path.basename(xlsx_path)}")
        rows, exported_row_count = _parse_xlsx_file(xlsx_path)
        if count and not rows:
            _delete_downloaded_file(xlsx_path)
            return _finish_dcn_grid_fallback(
                driver,
                job_key=job_key,
                saved_search_name=saved_search_name,
                count=count,
                date_from=date_from,
                date_to=date_to,
                save_history=save_history,
                reason="downloaded XLSX contained no readable DCN rows",
            )
        rows = _filter_rows_for_date_window(rows, date_from, date_to)
        row_count = len(rows) if date_from and date_to else exported_row_count

        new_count = 0
        if save_history and rows:
            new_count = merge_and_save(
                rows,
                authoritative_range=(job_key == "full_range" and not date_from),
            )

        if job_key == "full_range":
            try:
                archived = archive_completed_export(
                    xlsx_path, "dcn", tracker_name=saved_search_name
                )
                log.info(f"[{job_key}] Raw export archived: {archived}")
            except Exception as exc:
                log.warning(f"[{job_key}] Raw export archive failed: {exc}")
        else:
            _delete_downloaded_file(xlsx_path)

        if new_count is None:
            log.warning(f"[{job_key}] {row_count} row(s) exported but NOT saved — history file was locked.")
            return {
                "success": False, "job": job_key, "saved_search": saved_search_name,
                "count": row_count, "new_count": 0,
                "message": (
                    f"'{saved_search_name}': {row_count} row(s) exported, but NOT saved — "
                    f"data/history/dcn_analytics_history.xlsx is locked (close it if it's open "
                    f"in Excel) and re-run."
                ),
            }

        log.info(f"[{job_key}] Complete: {row_count} row(s) exported, {new_count} new.")
        return {
            "success": True,
            "job": job_key,
            "saved_search": saved_search_name,
            "count": row_count,
            "new_count": new_count,
            "message": f"'{saved_search_name}': {row_count} row(s) exported, {new_count} new.",
        }

    except (InvalidSessionIdException, WebDriverException, NoSuchWindowException) as exc:
        log.error(f"[{job_key}] Edge session closed during DCN scrape: {exc}", exc_info=True)
        return {
            "success": False, "job": job_key, "count": 0, "new_count": 0,
            "message": "Edge session closed during DCN scrape. Re-launch Edge in debug mode and try again."
        }
    except Exception as e:
        log.error(f"[{job_key}] Unexpected error: {e}", exc_info=True)
        return {"success": False, "job": job_key, "count": 0, "new_count": 0, "message": str(e)}
