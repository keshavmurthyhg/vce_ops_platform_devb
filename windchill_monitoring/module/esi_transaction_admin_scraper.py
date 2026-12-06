"""
esi_transaction_admin_scraper.py

Drives Windchill's "Enterprise Systems Transaction Log" admin search page
(esiTransaction/esiTransactionAdmin — a different page from the classic
Transaction Tree Builder that transaction_filter_scraper.py automates) to
pull Failed transactions for two Object Types:

  - "Change Notice"        -> scrape_change_report()       (dashboard Card 1)
  - "Distribution Target"  -> scrape_distribution_targets() (dashboard Card 2)

Both share the same search form / results grid shape (Object Type dropdown,
a Search Criteria panel with Transaction Created On / Completed On / Created
By / Transaction Status rows, and a hierarchical Search Results grid with
columns Number/Name/State/Description/Action Taken/Distribution Target
Name/Status/Start Date), so one internal driver routine (_run_esi_search)
is parameterized by object_type and reused by both public entry points —
mirroring how cadadmin_checkout_scraper.py and transaction_filter_scraper.py
each expose one scrape function built on shared low-level helpers.

NOTE: written from screenshots of the live page, not a captured DOM — the
Object Type / date-range / status controls are assumed to be native <select>
elements based on how their dropdown overlays render (full-width hover
highlight bars, exactly like a browser's native <select> popup). Each
selection step tries the native Select() API first and falls back to a
click-open + click-option strategy for a custom-widget lookalike. A
mismatch anywhere saves a debug screenshot+HTML snapshot to data/debug/
(same as cadadmin_checkout_scraper.py) so a real run's failure can be
diagnosed and the selectors fixed without guessing blind a second time.
"""
import csv
import os
import re
import time
from datetime import datetime, timedelta
from common.tracker_timing_preferences import tracker_timing

from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import Select
from selenium.common.exceptions import (
    InvalidSessionIdException, WebDriverException, NoSuchWindowException, NoSuchElementException
)
from common.utils.links import WINDCHILL_AUTOMATION_URL

# print() never reaches windchill_monitoring.log (no stdout redirection in
# this app), so every step here was invisible in the Event Viewer — the
# tool actually used to diagnose a failed run. Routing key steps through
# the same logger the routes use makes a future "0 objects" or garbled-row
# run diagnosable from the Event Viewer alone.
try:
    from common.logger import setup_logger
    log = setup_logger("windchill_monitoring")
except Exception:
    import logging
    log = logging.getLogger("windchill_monitoring")

_HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.abspath(os.path.join(_HERE, "..", "..", "data", "history"))
DEBUG_DIR = os.path.abspath(os.path.join(_HERE, "..", "..", "data", "debug"))

ESI_ADMIN_URL = (
    f"{WINDCHILL_AUTOMATION_URL}/ptc1/esiTransaction/"
    "esiTransactionAdmin?containerOid=OR:wt.inf.container.OrgContainer:4678&u8=1"
)

CHANGE_REPORT_CSV       = os.path.join(DATA_DIR, "change_report_history.csv")
DISTRIBUTION_TARGET_CSV = os.path.join(DATA_DIR, "distribution_target_history.csv")

FIELDNAMES = [
    "number", "name", "state", "description", "action_taken",
    "distribution_target", "status", "start_date", "object_type", "captured_at",
    # Change Report only (grouped DCN/part rows) — blank for Distribution
    # Target's flat rows, which keep using the fields above instead.
    "dcn_number", "part_number", "reason",
]

# Header text (lower-cased) -> normalized field name. Used to build a
# column-index map from whatever <th>/header-row text is actually present,
# instead of assuming a fixed cell position (see _get_grid_column_map in
# cadadmin_checkout_scraper.py for the same technique).
_HEADER_MAP = {
    "number":                    "number",
    "name":                      "name",
    "state":                     "state",
    "description":               "description",
    "action taken":              "action_taken",
    "distribution target name":  "distribution_target",
    "status":                    "status",
    "start date":                "start_date",
}

_GRID_ROW_SELECTOR = (
    ".x-grid3-row, .x-grid-row, tr.x-grid-row, tr, "
    "[class*='grid3-row'], [class*='grid-row'], [class*='grid-item']"
)
_GRID_CELL_SELECTOR = (
    "div.x-grid3-cell-inner, .x-grid-cell-inner, td.x-grid-cell, td, "
    "[class*='grid3-cell-inner'], [class*='grid-cell-inner']"
)


# ── Driver / window helpers (same shape as the other WM scrapers) ───────────

def _build_driver():
    from windchill_monitoring.module.edge_manager import build_driver, ensure_edge_debug_ready
    ensure_edge_debug_ready()
    return build_driver()


def _ensure_valid_window(driver):
    try:
        handles = driver.window_handles
        if not handles:
            return False
        try:
            _ = driver.current_window_handle
        except Exception:
            driver.switch_to.window(handles[0])
        return True
    except Exception:
        return False


def _bring_to_front(driver):
    try:
        driver.execute_cdp_cmd("Page.bringToFront", {})
    except Exception as e:
        print(f"[EsiAdmin] bringToFront failed (non-fatal): {e}")
    from windchill_monitoring.module.edge_manager import bring_edge_to_foreground
    bring_edge_to_foreground()


def _is_displayed_safe(driver, el):
    """See transaction_filter_scraper.py's copy of this same workaround —
    some msedgedriver builds throw from is_displayed() instead of returning
    a bool."""
    try:
        return el.is_displayed()
    except Exception:
        try:
            return bool(driver.execute_script(
                "var e=arguments[0];if(!e)return false;"
                "var r=e.getBoundingClientRect();"
                "var cs=window.getComputedStyle(e);"
                "return r.width>0 && r.height>0 && cs.visibility!=='hidden' && cs.display!=='none';",
                el))
        except Exception:
            return False


def _js_click(driver, el):
    driver.execute_script("arguments[0].scrollIntoView({block:'center', inline:'nearest'});", el)
    time.sleep(0.2)
    driver.execute_script("arguments[0].click();", el)


def _find_by_text(driver, text):
    for xp in [
        f"//*[normalize-space(text())='{text}']",
        f"//*[normalize-space(.)='{text}' and not(*)]",
    ]:
        try:
            els = driver.find_elements(By.XPATH, xp)
            for el in els:
                if _is_displayed_safe(driver, el):
                    return el
        except Exception:
            pass
    return None


def _click_button_by_text(driver, text, timeout=15):
    """Find and click a real button/submit control (not just any text node)
    with the given visible label — e.g. 'Search', 'Clear'."""
    deadline = time.time() + timeout
    xps = [
        f"//button[normalize-space(.)='{text}']",
        f"//input[@type='submit' and @value='{text}']",
        f"//input[@type='button' and @value='{text}']",
        f"//a[normalize-space(.)='{text}']",
        f"//span[normalize-space(text())='{text}']",
    ]
    while time.time() < deadline:
        for xp in xps:
            try:
                for el in driver.find_elements(By.XPATH, xp):
                    if _is_displayed_safe(driver, el):
                        _js_click(driver, el)
                        return True
            except Exception:
                pass
        time.sleep(0.5)
    return False


def _find_or_open_esi_tab(driver, tab_marker):
    """
    Change Report and Distribution Target both search the same ESI
    Transaction Admin page — reusing whatever tab happened to be 'current'
    let one search's driver.get() reload/replace the Object Type + criteria
    of a tab the OTHER search's automation (or the user, watching along
    manually) was still reading, so one card's data effectively clobbered
    the other's mid-flight. Each object type now gets its own dedicated,
    named tab (window.name-tagged) that's found-and-reused on every run —
    same pattern as _find_or_open_tx_tab in transaction_filter_scraper.py —
    so the two searches never share a tab and can't race each other.
    """
    target_name = f"esiAdmin_{tab_marker}"
    for h in driver.window_handles:
        try:
            driver.switch_to.window(h)
            if driver.execute_script("return window.name;") == target_name:
                log.info(f"[EsiAdmin] Reusing '{target_name}' tab — reloading for a clean search.")
                driver.get(ESI_ADMIN_URL)
                ready = _wait_for_page_ready(driver, timeout=25)
                log.info(f"[EsiAdmin] Page ready after reload: {ready} (url={driver.current_url[:100]})")
                return h
        except Exception:
            continue
    log.info(f"[EsiAdmin] Opening new tab '{target_name}' (cold boot — may take longer)…")
    h = driver.window_handles[0]
    driver.switch_to.window(h)
    driver.execute_script("window.name = arguments[0];", target_name)
    driver.get(ESI_ADMIN_URL)
    ready = _wait_for_page_ready(driver, timeout=25)
    log.info(f"[EsiAdmin] Page ready after new tab open: {ready} (url={driver.current_url[:100]})")
    return h


def _wait_for_page_ready(driver, timeout=25):
    """Poll for recognizable page text instead of a blind fixed sleep — a
    freshly-opened tab has to boot the page cold, which can take longer
    than reusing an already-warm tab (same reasoning as the identical
    helper in onr_doc_history_scraper.py)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            body_text = driver.execute_script("return document.body ? document.body.innerText : '';") or ""
            if "Object Type" in body_text or "Search Results" in body_text:
                return True
        except (InvalidSessionIdException, NoSuchWindowException, WebDriverException):
            # Authentication can replace the browser target. Let callers
            # reattach immediately instead of polling a dead driver.
            return False
        except Exception:
            pass
        time.sleep(1)
    return False


def _get_results_scope(driver):
    """
    #esiTxnSearchResultsTree is the actual Search Results grid panel's
    stable ID (confirmed directly from a saved debug snapshot's HTML —
    referenced by its own toolbar/component config regardless of which
    Object Type is selected). Targeting it directly avoids the bug in the
    previous 'climb up from the heading text until some ancestor contains a
    <table>' approach: this page's ExtJS toolbars are themselves laid out
    with <table> elements, so that climb frequently stopped at a toolbar's
    own layout table (a few levels up from the 'Search Results' text) long
    before reaching the real grid — silently scoping every count/row read
    to the wrong, mostly-empty container. Falls back to the old
    heading-climb only if the page structure ever changes and this ID
    disappears.
    """
    try:
        el = driver.find_element(By.ID, "esiTxnSearchResultsTree")
        if el:
            return el
    except Exception:
        pass

    heading = _find_by_text(driver, "Search Results")
    if not heading:
        return None
    try:
        scope = driver.execute_script(
            """
            var node = arguments[0];
            for (var i = 0; i < 8 && node; i++) {
                node = node.parentElement;
                if (node && node.querySelector('table')) return node;
            }
            return null;
            """,
            heading
        )
        return scope
    except Exception:
        return None


def _save_debug_snapshot(driver, label):
    try:
        os.makedirs(DEBUG_DIR, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        png_path = os.path.join(DEBUG_DIR, f"{label}_{ts}.png")
        html_path = os.path.join(DEBUG_DIR, f"{label}_{ts}.html")
        driver.save_screenshot(png_path)
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(driver.page_source)
        log.info(f"[EsiAdmin] Debug snapshot saved: {html_path}")
        return True
    except Exception as e:
        log.warning(f"[EsiAdmin] Debug snapshot failed: {e}")
        return False


# ── Direct element targeting ──────────────────────────────────────────────
# This whole page is a classic Windchill (Ext 3.x) form with STABLE element
# IDs — confirmed by reading an actual saved debug snapshot's HTML directly
# (data/debug/esi_criteria_BEFORE_expand_*.html) rather than guessing from
# screenshots. Targeting these IDs directly is far more reliable than the
# earlier fuzzy label/text-proximity matching, which repeatedly produced
# false positives (e.g. matching a CSS-hidden descendant's text, or a
# same-substring toolbar button like "Set Sub-Transaction Status"):
#   Object Type select            -> #txnSearchTypePicker
#   Search Criteria fieldset       -> #criteriaSearch
#     (fieldset has class "x-panel-collapsed" while collapsed; its <legend>
#      contains a ".x-tool-toggle" div — that's the actual clickable icon)
#   Transaction Completed On mode  -> #txnCompletedOnDate1_SearchDateSinceCombo
#     (already defaults to "Choose Date Range" — explicitly set anyway in
#      case a prior session left a different value selected)
#   Transaction Completed On From  -> #txnCompletedOnDate1_SearchDateFromDate
#   Transaction Completed On To    -> #txnCompletedOnDate1_SearchDateToDate
#   Transaction Status select      -> #txnStatus
#   Search button                  -> #txnSearch
#   Search Results panel           -> #esiTxnSearchResultsTree


def _select_by_id(driver, element_id, option_text):
    """Select an option by visible text on a <select> found by exact ID."""
    try:
        el = driver.find_element(By.ID, element_id)
    except Exception as e:
        log.warning(f"[EsiAdmin] #{element_id} not found: {e}")
        return False
    try:
        sel = Select(el)
        for opt in sel.options:
            if opt.text.strip().lower() == option_text.strip().lower():
                sel.select_by_visible_text(opt.text)
                log.info(f"[EsiAdmin] #{element_id} -> '{opt.text}'")
                return True
        for opt in sel.options:
            if option_text.strip().lower() in opt.text.strip().lower():
                sel.select_by_visible_text(opt.text)
                log.info(f"[EsiAdmin] #{element_id} -> '{opt.text}' (fuzzy match)")
                return True
        log.warning(f"[EsiAdmin] #{element_id}: option '{option_text}' not found among "
                    f"{[o.text.strip() for o in sel.options]}")
    except Exception as e:
        log.warning(f"[EsiAdmin] #{element_id} select failed: {e}")
    return False


def _set_input_by_id(driver, element_id, value):
    """Set a plain text input's value by exact ID. ESCAPE afterward dismisses
    any calendar-picker overlay the date fields open on focus/input."""
    try:
        el = driver.find_element(By.ID, element_id)
        el.clear()
        el.send_keys(value)
        el.send_keys(Keys.ESCAPE)
        log.info(f"[EsiAdmin] #{element_id} = '{value}'")
        return True
    except Exception as e:
        log.warning(f"[EsiAdmin] Setting #{element_id} failed: {e}")
        return False


def _is_criteria_expanded(driver):
    try:
        fieldset = driver.find_element(By.ID, "criteriaSearch")
        return "x-panel-collapsed" not in (fieldset.get_attribute("class") or "")
    except Exception:
        return False


def _ensure_search_criteria_expanded(driver, timeout=15):
    """
    #criteriaSearch is a real Ext.form.FieldSet — collapsed state is marked
    by the 'x-panel-collapsed' class on the <fieldset> itself, and toggled
    by clicking the '.x-tool-toggle' icon inside its <legend> (confirmed
    from an actual saved debug snapshot's HTML, not guessed). This is a
    genuine TOGGLE, so it's clicked EXACTLY ONCE per attempt and the state
    re-checked before clicking again — clicking it multiple times per
    attempt (an earlier version tried 4 click strategies in a row) just
    flips it back and forth.
    """
    if _is_criteria_expanded(driver):
        log.info("[EsiAdmin] Search Criteria panel already expanded.")
        return True

    _save_debug_snapshot(driver, "esi_criteria_BEFORE_expand")

    deadline = time.time() + timeout
    attempt = 0
    while time.time() < deadline:
        attempt += 1
        toggle = None
        for css in ("#criteriaSearch .x-tool-toggle", "#criteriaSearch .x-fieldset-header-text",
                    "#criteriaSearch legend"):
            try:
                toggle = driver.find_element(By.CSS_SELECTOR, css)
                if toggle:
                    break
            except Exception:
                toggle = None
        if toggle is None:
            log.warning(f"[EsiAdmin] Expand attempt {attempt}: could not locate #criteriaSearch toggle/legend.")
        else:
            _js_click(driver, toggle)
            log.info(f"[EsiAdmin] Expand attempt {attempt}: clicked Search Criteria toggle.")
        time.sleep(1.2)  # Ext FieldSet toggle is buffered (~200ms) + collapse animation
        if _is_criteria_expanded(driver):
            log.info(f"[EsiAdmin] Search Criteria panel expanded after attempt {attempt}.")
            return True

    log.warning(f"[EsiAdmin] Search Criteria panel still collapsed after {attempt} attempt(s).")
    _save_debug_snapshot(driver, "esi_criteria_AFTER_expand_failed")
    return False


def _resolve_completed_on_range(days_back):
    """
    'Transaction Completed On' -> actual calendar dates (today - days_back
    to today) — a transaction can't complete in the future, and this field
    (not 'Transaction Created On') is the one the user's own testing
    confirmed actually narrows the search.
    """
    to_date = datetime.now()
    from_date = to_date - timedelta(days=days_back)
    return from_date.strftime("%Y-%m-%d"), to_date.strftime("%Y-%m-%d")


def _set_completed_on_range(driver, days_back):
    """'Transaction Completed On' row: switch its mode-dropdown to 'Choose
    Date Range' (id=txnCompletedOnDate1_SearchDateSinceCombo — already
    defaults to this, set explicitly anyway in case a prior session left a
    different value selected) then fill the From/To date fields
    (txnCompletedOnDate1_SearchDateFromDate/ToDate) with actual calendar
    dates."""
    from_str, to_str = _resolve_completed_on_range(days_back)
    _select_by_id(driver, "txnCompletedOnDate1_SearchDateSinceCombo", "Choose Date Range")
    time.sleep(1)
    _set_input_by_id(driver, "txnCompletedOnDate1_SearchDateFromDate", from_str)
    _set_input_by_id(driver, "txnCompletedOnDate1_SearchDateToDate", to_str)


# ── Results grid ─────────────────────────────────────────────────────────────

def _read_grid_header_map(driver, scope=None):
    """Map normalized field name -> column index, read from whatever header
    row is present in the Search Results grid (th or first-row td text).
    scope: optional WebElement (see _get_results_scope) to restrict the
    search to the real results grid instead of the whole page."""
    col_map = {}
    root = scope if scope is not None else driver
    try:
        header_cells = root.find_elements(By.CSS_SELECTOR, "th")
        headers = [h.text.strip() for h in header_cells if h.text.strip()]
        if not headers:
            # Some Windchill grids render column headers as div.x-grid3-hd-inner
            header_cells = root.find_elements(
                By.CSS_SELECTOR, "div.x-grid3-hd-inner, div.x-column-header-text, [class*='grid3-hd-inner']"
            )
            headers = [h.text.strip() for h in header_cells if h.text.strip()]
        print(f"[EsiAdmin] Grid headers found: {headers}")
        for i, h in enumerate(headers):
            field = _HEADER_MAP.get(h.lower().strip())
            if field and field not in col_map:
                col_map[field] = i
    except Exception as e:
        print(f"[EsiAdmin] Header read error: {e}")
    return col_map


_EXPAND_JS = r"""
var n=0;
try{
    var rows=document.querySelectorAll('tbody tr, tr');
    for(var r=0;r<rows.length;r++){
        try{
            var row=rows[r];
            var fc=row.querySelector('td:first-child');
            if(!fc) continue;
            var selectors=['.x-treegrid-expander','.x-tree-ec-icon','.x-tree-elbow-plus',
                            '.x-tree-expander','[class*="tree-ec"]','[class*="treegrid-expander"]',
                            '[class*="elbow-plus"]','[class*="expand"]'];
            for(var s=0;s<selectors.length;s++){
                var icons=fc.querySelectorAll(selectors[s]);
                for(var i=0;i<icons.length;i++){
                    var icon=icons[i];
                    var cls=(icon.className||'')+' '+((icon.parentElement||{}).className||'');
                    if(cls.indexOf('expander-open')!==-1||cls.indexOf('-expanded')!==-1) continue;
                    var w=icon.offsetWidth||icon.getBoundingClientRect().width;
                    if(w>30) continue;
                    icon.click();n++;break;
                }
            }
        }catch(re){}
    }
}catch(e){}
return n;
"""


def _expand_all(driver, max_passes=6):
    """Repeatedly click every collapsed expander icon — a Change Notice's
    tree can be several levels deep (Change Notice -> Transaction -> Part
    Usage rows, per the screenshots), so one pass isn't enough. Stops once
    a pass clicks nothing new, or after max_passes as a safety cap."""
    total = 0
    for _ in range(max_passes):
        try:
            n = driver.execute_script(_EXPAND_JS)
        except Exception as e:
            print(f"[EsiAdmin] Expand JS error: {e}")
            break
        total += (n or 0)
        if not n:
            break
        time.sleep(1.5)
    print(f"[EsiAdmin] Expanded {total} row(s) total.")
    return total


def _read_grid_rows(driver, col_map, scope=None):
    rows_out = []
    root = scope if scope is not None else driver
    try:
        for tr in root.find_elements(By.CSS_SELECTOR, "tr"):
            try:
                cells = tr.find_elements(By.CSS_SELECTOR, "td")
                if not cells:
                    continue
                texts = [c.text.strip() for c in cells]
                if not any(texts):
                    continue
                row = {k: "" for k in ("number", "name", "state", "description",
                                       "action_taken", "distribution_target", "status", "start_date")}
                if col_map:
                    for field, idx in col_map.items():
                        if idx < len(texts):
                            row[field] = texts[idx]
                else:
                    # No header map — best-effort positional guess matching the
                    # screenshot's column order (Number, Name, State,
                    # Description, Action Taken, Distribution Target Name,
                    # Status, Start Date), skipping a leading checkbox cell if
                    # the first cell is blank/very short (checkbox artifact).
                    vals = texts[1:] if (texts and len(texts[0]) <= 1) else texts
                    keys = ["number", "name", "state", "description",
                            "action_taken", "distribution_target", "status", "start_date"]
                    for k, v in zip(keys, vals):
                        row[k] = v
                if row["number"] or row["name"] or row["status"]:
                    rows_out.append(row)
            except Exception:
                continue
    except Exception as e:
        print(f"[EsiAdmin] Row read error: {e}")
    return rows_out


def _get_result_count(driver, scope=None):
    """
    Read the '(N objects)' count for the actual Search Results grid.
    When scope (see _get_results_scope) is available, read its own
    innerText only — this is what actually fixes matching the wrong count
    (the Search Criteria panel shows its own static '(4 objects)' for its
    4 criteria rows, and other page widgets can carry a stray '(N objects)'
    too). Without a scope, falls back to the last match anywhere on the
    page — same ordering assumption as before (Search Criteria's count
    always precedes Search Results' in the DOM).
    """
    try:
        if scope is not None:
            text = scope.get_attribute("innerText") or scope.text or ""
            matches = re.findall(r'\(\s*(\d+)\s*(?:of more than \d+\s*)?objects?\s*\)', text)
            if matches:
                return int(matches[-1])
            return 0
        matches = re.findall(r'\(\s*(\d+)\s*(?:of more than \d+\s*)?objects?\s*\)', driver.page_source)
        if matches:
            return int(matches[-1])
    except Exception:
        pass
    return 0


# ── Main search routine (shared by both public entry points) ───────────────

def _prepare_esi_search(object_type, days_back, status="Failed"):
    """
    Everything through 'Search clicked, results grid expanded' — shared by
    the flat reader (_run_esi_search, used by Distribution Target) and the
    grouped DCN/part reader (_run_change_report_search, used by Change
    Report). Returns a dict with driver/scope/grid_count on success, or
    success=False + message on failure — callers do their own row-reading
    from driver/scope afterward.
    """
    timing_tracker = "change_report" if object_type == "Change Notice" else "distribution_targets"
    driver = _build_driver()
    if not _ensure_valid_window(driver):
        return {"success": False, "driver": None, "scope": None, "grid_count": 0,
                "message": "No valid Edge window available."}

    tab_marker = re.sub(r'[^A-Za-z0-9]', '', object_type)
    log.info(f"[EsiAdmin] Opening/reusing dedicated tab for Object Type={object_type}…")
    _find_or_open_esi_tab(driver, tab_marker)

    criteria_expanded = _ensure_search_criteria_expanded(driver)
    log.info(f"[EsiAdmin] Search Criteria panel expanded: {criteria_expanded}")

    object_type_set = _select_by_id(driver, "txnSearchTypePicker", object_type)
    log.info(f"[EsiAdmin] Object Type set to '{object_type}': {object_type_set}")
    if not object_type_set:
        _save_debug_snapshot(driver, f"esi_{object_type.replace(' ', '_')}_objecttype_fail")
        return {"success": False, "driver": driver, "scope": None, "grid_count": 0,
                "message": f"Could not set Object Type to '{object_type}'."}
    time.sleep(2)  # form re-renders its criteria rows for the new object type
    # Object Type change can re-collapse/re-render the criteria panel —
    # re-check rather than assume it's still expanded.
    _ensure_search_criteria_expanded(driver)

    _set_completed_on_range(driver, days_back)

    status_set = _select_by_id(driver, "txnStatus", status)
    log.info(f"[EsiAdmin] Transaction Status set to '{status}': {status_set}")
    if not status_set:
        log.warning(f"[EsiAdmin] Could not set Transaction Status to '{status}' — continuing anyway "
                    f"(results will include all statuses).")

    search_clicked = False
    try:
        _js_click(driver, driver.find_element(By.ID, "txnSearch"))
        search_clicked = True
    except Exception as e:
        log.warning(f"[EsiAdmin] #txnSearch click failed ({e}) — falling back to text search.")
        search_clicked = _click_button_by_text(driver, "Search", timeout=10)
    log.info(f"[EsiAdmin] Search button clicked: {search_clicked}")
    if not search_clicked:
        _save_debug_snapshot(driver, f"esi_{object_type.replace(' ', '_')}_search_btn_fail")
        return {"success": False, "driver": driver, "scope": None, "grid_count": 0,
                "message": "Could not find/click the Search button."}

    # Scope every subsequent read to the real Search Results container (not
    # the Search Criteria panel, which shows its own static '(4 objects)')
    # — see _get_results_scope. Recomputed after Search is clicked since the
    # page may re-render the results region.
    time.sleep(2)
    scope = _get_results_scope(driver)
    log.info(f"[EsiAdmin] Results scope found: {scope is not None}")

    search_timeout = tracker_timing(timing_tracker, "search_results_timeout")
    search_poll = tracker_timing(timing_tracker, "search_poll_interval")
    log.info(f"[EsiAdmin] Waiting for Search Results grid (up to {search_timeout:g}s)…")
    grid_count = 0
    prev_count, stable_polls = -1, 0
    deadline = time.time() + search_timeout
    from common.utils.wait_timer_banner import show_wait_timer, clear_wait_timer
    show_wait_timer(driver, search_timeout, "Search results")
    try:
        while time.time() < deadline:
            n = _get_result_count(driver, scope)
            if n == prev_count:
                stable_polls += 1
                if stable_polls >= 2:
                    grid_count = n
                    break
            else:
                stable_polls = 0
            prev_count = n
            time.sleep(search_poll)
        else:
            grid_count = prev_count if prev_count > 0 else 0
    finally:
        clear_wait_timer(driver)
    log.info(f"[EsiAdmin] Search Results count (pre-expand): {grid_count}")

    _expand_all(driver)
    scope = _get_results_scope(driver) or scope  # re-resolve in case expansion re-rendered the container
    final_count = _get_result_count(driver, scope)
    if final_count:
        grid_count = final_count
    log.info(f"[EsiAdmin] Search Results count (post-expand): {grid_count}")

    return {"success": True, "driver": driver, "scope": scope, "grid_count": grid_count,
            "message": f"{grid_count} object(s) found for {object_type} ({status})."}


def _run_esi_search(object_type, days_back, days_ahead, status="Failed"):
    """Flat reader — used by Distribution Target (unchanged row shape)."""
    prep = _prepare_esi_search(object_type, days_back, status)
    if not prep["success"]:
        return {"success": False, "rows": [], "grid_count": 0, "message": prep["message"]}
    driver, scope, grid_count = prep["driver"], prep["scope"], prep["grid_count"]

    col_map = _read_grid_header_map(driver, scope)
    log.info(f"[EsiAdmin] Header column map: {col_map}")
    rows = _read_grid_rows(driver, col_map, scope)
    log.info(f"[EsiAdmin] Parsed {len(rows)} row(s) for Object Type='{object_type}' (grid reported {grid_count}).")

    if not rows and grid_count > 0:
        # Grid says there ARE objects but nothing was parsed — a real
        # parsing mismatch, not a genuine "0 failures" result. Worth its
        # own debug snapshot + explicit warning distinct from the
        # legitimate 0-objects case below.
        snapshot_saved = _save_debug_snapshot(driver, f"esi_{object_type.replace(' ', '_')}_rows_mismatch")
        log.warning(f"[EsiAdmin] Grid reports {grid_count} object(s) but 0 rows were parsed "
                    f"(scope found={scope is not None}, debug snapshot saved={snapshot_saved}).")
    elif not rows:
        log.info(f"[EsiAdmin] 0 object(s) found for {object_type} ({status}) — nothing to parse.")

    return {"success": True, "rows": rows, "grid_count": grid_count,
            "message": f"{grid_count} object(s) found for {object_type} ({status})."}


def _run_esi_search_safe(object_type, days_back, days_ahead, status="Failed"):
    from windchill_monitoring.module.edge_manager import AUTOMATION_LOCK
    if not AUTOMATION_LOCK.acquire(
        timeout=tracker_timing("distribution_targets", "automation_lock_timeout")
    ):
        return {"success": False, "rows": [], "grid_count": 0,
                "message": "Another Windchill browser automation is currently running. Try again shortly."}
    try:
        return _run_esi_search(object_type, days_back, days_ahead, status)
    except (InvalidSessionIdException, WebDriverException, NoSuchWindowException) as e:
        return {"success": False, "rows": [], "grid_count": 0,
                "message": f"Edge session error during ESI Transaction Admin scrape: {e}"}
    except Exception as e:
        import traceback
        print(f"[EsiAdmin] Unexpected error:\n{traceback.format_exc()}")
        return {"success": False, "rows": [], "grid_count": 0, "message": str(e)}
    finally:
        AUTOMATION_LOCK.release()


# ── Change Report: DCN/part hierarchy + failure-reason popup ────────────────
# Distinct from the flat reader above — a Change Notice search's rows form
# a DCN header ("Released Object" row) followed by one or more part-level
# failure rows, each with a hyperlinked Failed status that opens a popup
# with the actual SAP error text. The dashboard card needs: DCN number ->
# Status -> Start Date as row 1, then one row per part underneath it
# (part number -> truncated reason, full reason on hover).

MAX_REASON_POPUPS = 200  # safety cap so a huge result set can't run forever


def _extract_reason(raw_text):
    """
    The failure-reason popup is a single line of inconsistent
    pipe-delimited segments — confirmed from two real examples with
    different layouts/column counts:
      '||||||0PL48444||E||MG||899||FM has more high part version. It
       can't update||000000||TELOPL48444||TELOPL48444 06 05||0||failed
       to change a part in SAP||'
      '||||for more information regarding this error please refer to the
       SAP Application Log (transaction SLG1)|||||||failed to change a
       BOM in SAP||53171138'
    There's no fixed position for 'the reason' — codes/IDs/numbers and the
    actual sentence(s) can land in different slots. Segments that contain a
    space read like real sentences; bare codes/numbers don't. Keeping only
    the space-containing segments (de-duplicated, joined) reliably isolates
    the human-readable part across both shapes above.
    """
    if not raw_text:
        return ""
    segments = []
    for raw_segment in re.split(r'\|+', raw_text):
        # document.body.innerText also contains Windchill popup chrome before
        # and after the pipe-delimited payload ("Content area.", a replacement
        # glyph, and "Close").  Treat each line separately so a trailing part
        # number cannot make that chrome look like a human-readable reason.
        for line in raw_segment.splitlines():
            value = line.strip().strip("\ufffd").strip()
            if not value or value.lower() in {"content area.", "close"}:
                continue
            segments.append(value)
    readable = [s for s in segments if " " in s and not s.isdigit()]
    if readable:
        return " — ".join(dict.fromkeys(readable))
    return segments[-1] if segments else raw_text.strip()


def _click_status_popup_and_read(driver, link_el, main_handle):
    """Click a hyperlinked 'Failed' status cell — opens a popup window with
    the raw failure-reason text. Reads it, closes the popup, and returns to
    main_handle. Returns '' (not None) on any failure so callers don't need
    a None-check."""
    before = set(driver.window_handles)
    try:
        _js_click(driver, link_el)
    except Exception as e:
        log.warning(f"[EsiAdmin] Could not click Failed status link: {e}")
        return ""

    popup_handle = None
    deadline = time.time() + 8
    while time.time() < deadline:
        new = set(driver.window_handles) - before
        if new:
            popup_handle = new.pop()
            break
        time.sleep(0.3)

    if not popup_handle:
        log.warning("[EsiAdmin] Failed status link click did not open a popup window.")
        return ""

    reason = ""
    try:
        driver.switch_to.window(popup_handle)
        # The popup shell appears before its failure payload. A fixed one
        # second sleep intermittently read an empty body and callers then
        # treated that link as completed. Poll until meaningful content is
        # rendered or the admin-configured timeout expires.
        deadline = time.time() + tracker_timing("change_report", "failure_popup_timeout")
        while time.time() < deadline:
            raw_text = driver.execute_script(
                "return document.body ? document.body.innerText : '';"
            ) or ""
            candidate = _extract_reason(raw_text)
            if candidate and candidate.strip().lower() not in {
                "loading", "loading...", "please wait", "please wait..."
            }:
                reason = candidate
                break
            time.sleep(.5)
        driver.close()
    except Exception as e:
        log.warning(f"[EsiAdmin] Reading/closing reason popup failed: {e}")
    finally:
        try:
            driver.switch_to.window(main_handle)
        except Exception:
            pass
    return reason


def _extract_change_report_groups(driver, scope, main_handle):
    """
    Walk the (already fully expanded) Search Results rows in document
    order, grouping them into DCN objects: a row whose Description column
    reads exactly 'Released Object' starts a new DCN group (Number/Status/
    Start Date come from that row); every subsequent row up to the next
    'Released Object' row belongs to that DCN. Within a group, any row
    whose Status cell contains a real hyperlink (only genuinely-actionable
    part-level failures get one, per the screenshots — the DCN summary
    row's own Status is plain text) is a part failure: its Number is the
    part number, and clicking the hyperlink reads the failure reason from
    the popup it opens.
    """
    col_map = _read_grid_header_map(driver, scope)
    log.info(f"[EsiAdmin] Header column map (change report): {col_map}")
    number_idx      = col_map.get("number", 0)
    description_idx = col_map.get("description")
    status_idx      = col_map.get("status")
    start_date_idx  = col_map.get("start_date")

    root = scope if scope is not None else driver
    groups = []
    current = None
    popups_clicked = 0

    try:
        trs = root.find_elements(By.CSS_SELECTOR, "tr")
    except Exception as e:
        log.warning(f"[EsiAdmin] Could not read result rows: {e}")
        return []

    for tr in trs:
        try:
            cells = tr.find_elements(By.CSS_SELECTOR, "td")
            if not cells:
                continue
            texts = [c.text.strip() for c in cells]
            if not any(texts):
                continue

            number      = texts[number_idx] if number_idx < len(texts) else ""
            description = (texts[description_idx].strip().lower()
                           if description_idx is not None and description_idx < len(texts) else "")
            status_text = texts[status_idx] if status_idx is not None and status_idx < len(texts) else ""
            start_date  = texts[start_date_idx] if start_date_idx is not None and start_date_idx < len(texts) else ""

            if description == "released object":
                if current is not None:
                    groups.append(current)
                current = {"dcn_number": number, "status": status_text, "start_date": start_date, "parts": []}
                continue

            if current is None or not number:
                continue

            status_cell = cells[status_idx] if status_idx is not None and status_idx < len(cells) else None
            link_el = None
            if status_cell is not None:
                try:
                    links = status_cell.find_elements(By.TAG_NAME, "a")
                    link_el = links[0] if links else None
                except Exception:
                    link_el = None

            if link_el is not None and popups_clicked < MAX_REASON_POPUPS:
                reason = _click_status_popup_and_read(driver, link_el, main_handle)
                popups_clicked += 1
                current["parts"].append({"part_number": number, "reason": reason})
        except Exception:
            continue

    if current is not None:
        groups.append(current)

    if popups_clicked >= MAX_REASON_POPUPS:
        log.warning(f"[EsiAdmin] Hit the {MAX_REASON_POPUPS}-popup safety cap — some failure "
                    f"reasons may be missing from this run.")

    log.info(f"[EsiAdmin] Built {len(groups)} DCN group(s), {popups_clicked} reason popup(s) read.")
    return groups


def _flatten_change_report_groups(groups):
    """One CSV/JSON row per part; a DCN with no hyperlinked part failures
    still emits a single header-only row so it isn't silently dropped."""
    rows = []
    for g in groups:
        if g["parts"]:
            for p in g["parts"]:
                rows.append({
                    "dcn_number": g["dcn_number"], "status": g["status"], "start_date": g["start_date"],
                    "part_number": p["part_number"], "reason": p["reason"],
                })
        else:
            rows.append({
                "dcn_number": g["dcn_number"], "status": g["status"], "start_date": g["start_date"],
                "part_number": "", "reason": "",
            })
    return rows


def _run_change_report_search(days_back, status="Failed"):
    prep = _prepare_esi_search("Change Notice", days_back, status)
    if not prep["success"]:
        return {"success": False, "rows": [], "grid_count": 0, "message": prep["message"]}
    driver, scope, grid_count = prep["driver"], prep["scope"], prep["grid_count"]

    try:
        main_handle = driver.current_window_handle
    except Exception:
        main_handle = driver.window_handles[0]

    groups = _extract_change_report_groups(driver, scope, main_handle)
    rows = _flatten_change_report_groups(groups)
    log.info(f"[EsiAdmin] Change Report: {len(groups)} DCN group(s) -> {len(rows)} row(s) "
             f"(grid reported {grid_count}).")

    if not rows and grid_count > 0:
        snapshot_saved = _save_debug_snapshot(driver, "esi_ChangeNotice_rows_mismatch")
        log.warning(f"[EsiAdmin] Grid reports {grid_count} object(s) but 0 DCN groups were parsed "
                    f"(debug snapshot saved={snapshot_saved}).")
    elif not rows:
        log.info(f"[EsiAdmin] 0 object(s) found for Change Notice ({status}) — nothing to parse.")

    return {"success": True, "rows": rows, "grid_count": grid_count,
            "message": f"{grid_count} object(s) found for Change Notice ({status})."}


def _run_change_report_search_safe(days_back, status="Failed"):
    from windchill_monitoring.module.edge_manager import AUTOMATION_LOCK
    if not AUTOMATION_LOCK.acquire(
        timeout=tracker_timing("change_report", "automation_lock_timeout")
    ):
        return {"success": False, "rows": [], "grid_count": 0,
                "message": "Another Windchill browser automation is currently running. Try again shortly."}
    try:
        return _run_change_report_search(days_back, status)
    except (InvalidSessionIdException, WebDriverException, NoSuchWindowException) as e:
        return {"success": False, "rows": [], "grid_count": 0,
                "message": f"Edge session error during Change Report scrape: {e}"}
    except Exception as e:
        log.error(f"[EsiAdmin] Unexpected error during Change Report scrape: {e}", exc_info=True)
        return {"success": False, "rows": [], "grid_count": 0, "message": str(e)}
    finally:
        AUTOMATION_LOCK.release()


# ── History CSV ──────────────────────────────────────────────────────────────

def _save_history(csv_path, rows, object_type):
    if not rows:
        return
    os.makedirs(DATA_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    file_exists = os.path.exists(csv_path) and os.path.getsize(csv_path) > 0
    try:
        with open(csv_path, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDNAMES, extrasaction="ignore")
            if not file_exists:
                writer.writeheader()
            for r in rows:
                row = dict(r)
                row["object_type"] = object_type
                row["captured_at"] = ts
                writer.writerow(row)
        print(f"[EsiAdmin] Saved {len(rows)} row(s) to {os.path.basename(csv_path)}.")
    except PermissionError:
        print(f"[EsiAdmin] {os.path.basename(csv_path)} locked (open in Excel?) — skipping save.")
    except Exception as e:
        print(f"[EsiAdmin] History CSV save error: {e}")


def _load_latest_snapshot(csv_path):
    """Return (rows, count) from the most recent capture_timestamp snapshot
    in csv_path — same 'walk snapshots newest-first' idea as
    load_cadadmin_checkout_from_history()."""
    if not os.path.exists(csv_path) or os.path.getsize(csv_path) == 0:
        return [], 0
    try:
        snapshots = {}
        with open(csv_path, "r", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                ts_raw = (r.get("captured_at", "") or "").strip()
                if not ts_raw:
                    continue
                snapshots.setdefault(ts_raw, []).append({k: (r.get(k, "") or "") for k in FIELDNAMES})
        if not snapshots:
            return [], 0
        latest_ts = max(snapshots.keys())
        rows = snapshots[latest_ts]
        return rows, len(rows)
    except Exception as e:
        print(f"[EsiAdmin] History load error ({csv_path}): {e}")
        return [], 0


# ── Public entry points ──────────────────────────────────────────────────────

def scrape_change_report(days_back=30, days_ahead=7, save_history=True):
    # days_ahead is unused here — Transaction Completed On is always
    # (today - days_back) -> today; a transaction can't complete in the
    # future. Kept in the signature so existing callers (routes, scheduler)
    # don't need to change how they invoke this.
    result = _run_change_report_search_safe(days_back, status="Failed")
    if save_history and result.get("rows"):
        _save_history(CHANGE_REPORT_CSV, result["rows"], "Change Notice")
    return result


def scrape_distribution_targets(days_back=30, days_ahead=7, save_history=True):
    result = _run_esi_search_safe("Distribution Target", days_back, days_ahead, status="Failed")
    if save_history and result.get("rows"):
        _save_history(DISTRIBUTION_TARGET_CSV, result["rows"], "Distribution Target")
    return result


def load_change_report_from_history():
    return _load_latest_snapshot(CHANGE_REPORT_CSV)


def load_distribution_targets_from_history():
    return _load_latest_snapshot(DISTRIBUTION_TARGET_CSV)
