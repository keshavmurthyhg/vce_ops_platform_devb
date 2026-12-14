"""
cadadmin_checkout_scraper.py

Correct flow (mirrors the manual steps from user screenshots):
  1. Navigate to Windchill homepage  (#ptc1/homepage)
  2. Expand the Navigator left sidebar  (the "Search | Browse" collapsed panel, image 3)
  3. Click the "Search" tab inside the Navigator to show the Search panel (image 4)
  4. Click "cadadmin checked out" under Saved Searches > Created by Me
  5. Wait up to 90 seconds for the search results table to load
  6. For fewer than 10 results, read the on-screen result table directly
  7. For 10 or more results, export XLSX and parse it with openpyxl
  Fallback: if the XLSX export fails, scrape the result table directly
"""
import csv
import os
import re
import time
from datetime import datetime

from selenium.webdriver.common.by import By
from selenium.webdriver.common.action_chains import ActionChains
from selenium.common.exceptions import (
    InvalidSessionIdException, WebDriverException, NoSuchWindowException
)
from common.utils.links import WINDCHILL_AUTOMATION_URL
from common.tracker_timing_preferences import tracker_timing

_HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.abspath(os.path.join(_HERE, "..", "..", "data", "history"))
DEBUG_DIR = os.path.abspath(os.path.join(_HERE, "..", "..", "data", "debug"))

# App-owned download location, applied to Edge through CDP before each export.
# The server may run as Windows Local System while the attached Edge belongs
# to the signed-in operator. In that case expanduser("~") resolves to
# systemprofile and its Downloads folder does not exist. Use an app-owned
# writable folder and explicitly direct Chromium to it instead.
DOWNLOADS_DIR = os.path.abspath(os.environ.get(
    "CADADMIN_DOWNLOAD_DIR",
    os.path.join(_HERE, "..", "..", "data", "downloads", "cadadmin"),
))
_INITIAL_DOWNLOADS_DIR = DOWNLOADS_DIR


def _downloads_dir():
    """Resolve the admin preference at run time; env remains an override."""
    if os.environ.get("CADADMIN_DOWNLOAD_DIR"):
        return os.path.abspath(os.environ["CADADMIN_DOWNLOAD_DIR"])
    # Preserve the public constant as a supported test/deployment override.
    if DOWNLOADS_DIR != _INITIAL_DOWNLOADS_DIR:
        return os.path.abspath(DOWNLOADS_DIR)
    from common.utils.browser_downloads import module_download_directory
    return str(module_download_directory("cadadmin"))

CADADMIN_CHECKOUT_CSV = os.path.join(DATA_DIR, "cadadmin_checkout_history.csv")

WINDCHILL_BASE_URL = WINDCHILL_AUTOMATION_URL
WINDCHILL_HOME_URL = f"{WINDCHILL_BASE_URL}/app/#ptc1/homepage"
SAVED_SEARCH_NAME  = "cadadmin checked out"
XLSX_EXPORT_MIN_RESULTS = 10

FIELDNAMES = [
    "number", "name", "type", "state",
    "checked_out_by", "checkout_date", "location", "version", "capture_timestamp"
]

# Windchill XLSX export headers -> normalized field names
_COL_MAP = {
    "number":                 "number",
    "part number":            "number",
    "name":                   "name",
    "type":                   "type",
    "object type":            "type",
    "object type indicator":  "type",
    "state":                  "state",
    "lifecycle state":        "state",
    "checked out by":         "checked_out_by",
    "locker":                 "checked_out_by",
    "date checked out":       "checkout_date",
    "checkout date":          "checkout_date",
    "last modified":          "checkout_date",
    "context":                "location",
    "cabinet":                "location",
    "folder":                 "location",
    "location":               "location",
    "version":                "version",
    "revision":               "version",
}


# ── Driver ─────────────────────────────────────────────────────────────────────

def _build_driver():
    """Attach to the browser already started by ``fresh_edge_for_tracker``.

    Calling ``ensure_edge_debug_ready()`` here re-runs Windchill's HTTP-auth
    synchronization and navigates the same page again.  The public collector
    is lifecycle-decorated, so readiness and authentication have already
    completed before this helper runs.
    """
    from windchill_monitoring.module.edge_manager import build_driver
    return build_driver()


# ── Window helpers ─────────────────────────────────────────────────────────────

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


def _open_fresh_automation_tab(driver):
    """Retain one authenticated tab and remove duplicate launch targets.

    Windchill authentication can hand navigation from the initial CDP target
    to a second target.  Both targets may become non-blank Windchill pages, so
    the shared blank-tab cleanup cannot identify either one as disposable.
    This tracker owns a freshly launched, dedicated Edge instance; retain the
    target Selenium is currently attached to and close every sibling before
    navigating.  That prevents one stale page from showing the old docked
    Navigator while the controlled page shows the correct rail layout.

    Return False only when Edge has no usable window at all.
    """
    if not _ensure_valid_window(driver):
        return False

    handles = list(driver.window_handles)
    try:
        retained_handle = driver.current_window_handle
    except Exception:
        retained_handle = handles[-1]
    if retained_handle not in handles:
        retained_handle = handles[-1]

    closed = 0
    for handle in handles:
        if handle == retained_handle:
            continue
        try:
            driver.switch_to.window(handle)
            driver.close()
            closed += 1
        except Exception as exc:
            print(f"[CadadminCheckout] Could not close duplicate launch tab {handle}: {exc}")

    driver.switch_to.window(retained_handle)
    print(
        "[CadadminCheckout] Reusing the authenticated Windchill automation tab"
        f"; closed {closed} duplicate launch tab(s)."
    )
    return _ensure_valid_window(driver)


def _navigate_to_windchill_home_if_needed(driver):
    """Avoid reloading the home URL established by tracker authentication."""
    current = (driver.current_url or "").rstrip("/")
    expected = WINDCHILL_HOME_URL.rstrip("/")
    if current == expected:
        print("[CadadminCheckout] Authenticated Windchill home is already loaded.")
        return False
    print(f"[CadadminCheckout] Navigating to Windchill homepage from {current[:100]}…")
    driver.get(WINDCHILL_HOME_URL)
    return True


def _bring_to_front(driver):
    """
    driver.switch_to.window() makes a tab the *active* one for subsequent
    Selenium commands, but doesn't reliably make it the visually frontmost
    tab in the actual browser window. Chromium still throttles/refuses
    certain operations (screenshot capture, download completion) for a tab
    that isn't really on top — even with the anti-background-throttling
    launch flags in edge_manager.py — which is exactly what showed up as
    "Timed out receiving message from renderer" and a silently-incomplete
    XLSX download. Page.bringToFront is the CDP command that actually
    raises the tab, not just Selenium's notion of "current" tab. Confirmed
    that even this isn't always enough in a multi-step "Run Now" run — an
    earlier step can leave a different OS-level window on top, which CDP's
    tab-level activation can't override. edge_manager.bring_edge_to_foreground()
    handles that layer via a real OS window activation call.
    """
    try:
        driver.execute_cdp_cmd("Page.bringToFront", {})
    except Exception as e:
        print(f"[CadadminCheckout] bringToFront failed (non-fatal): {e}")
    from windchill_monitoring.module.edge_manager import bring_edge_to_foreground
    bring_edge_to_foreground()


# ── Click helpers ──────────────────────────────────────────────────────────────

def _js_click(driver, el):
    driver.execute_script(
        "arguments[0].scrollIntoView({block:'center', inline:'nearest'});", el
    )
    time.sleep(0.3)
    driver.execute_script("arguments[0].click();", el)


def _find_by_text(driver, text):
    """Find element by exact visible text — XPath first, full JS DOM walk fallback."""
    for xp in [
        f"//*[normalize-space(text())='{text}']",
        f"//*[normalize-space(.)='{text}' and not(*)]",
        f"//*[contains(text(), '{text}')]",
    ]:
        try:
            els = driver.find_elements(By.XPATH, xp)
            if els:
                return els[0]
        except Exception:
            pass
    try:
        return driver.execute_script(
            """
            var target = arguments[0].toLowerCase().trim();
            var all = document.body ? document.body.querySelectorAll('*') : [];
            for (var i = 0; i < all.length; i++) {
                var n = all[i];
                if (n.childElementCount === 0) {
                    var t = (n.textContent || n.innerText || '').trim().toLowerCase();
                    if (t === target) return n;
                }
            }
            return null;
            """,
            text
        )
    except Exception:
        return None


def _wait_and_click(driver, text, timeout=15, visible_only=False, root=None, root_finder=None):
    """
    Poll until element with given text appears, then click it.
    visible_only=True: only click elements that are actually displayed (prevents
    clicking hidden ExtJS menu items that are in the DOM but not visible).
    root: optional WebElement to scope the search to (see _find_visible_by_text).
    root_finder: optional zero-arg callable that re-resolves the scope element
    fresh on every poll — use this instead of `root` when the target's DOM
    subtree can be re-rendered by ExtJS mid-wait (e.g. after a long search
    wait). A stale `root` WebElement makes every poll silently fail with
    StaleElementReferenceException (caught by the broad except in
    _find_visible_by_text), burning the entire timeout even though the real
    element is visibly on screen the whole time. If both are given,
    root_finder takes precedence once it returns a value.

    ExtJS flyout submenus (e.g. "Export List to File" -> XLSX/CSV/...) expand on
    a genuine 'mouseenter', not on click alone. A raw WebElement.click() moves the
    pointer and fires the click in one shot, which is not reliably long enough for
    ExtJS's showDelay timer to register the hover — this was intermittently leaving
    the XLSX submenu item hidden/off-screen (visibility:hidden), especially on
    slower-rendering pages (e.g. very large search result sets). Hovering first with
    a short pause before clicking fixes that without affecting plain buttons/links.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        scope = root
        if root_finder is not None:
            try:
                found = root_finder()
                if found is not None:
                    scope = found
            except Exception:
                pass
        if visible_only:
            el = _find_visible_by_text(driver, text, root=scope)
        else:
            el = _find_by_text(driver, text)
        if el:
            try:
                ActionChains(driver).move_to_element(el).pause(0.4).click(el).perform()
            except Exception:
                try:
                    el.click()   # prefer real click so ExtJS menus open correctly
                except Exception:
                    _js_click(driver, el)
            return True
        time.sleep(1)
    print(f"[CadadminCheckout] Timed out waiting for: '{text}'")
    return False


def _is_displayed_safe(driver, el):
    """
    Some msedgedriver builds ship an is_displayed() atom that throws
    'computedStyleCache.set is not a function' instead of returning a bool.
    That exception was landing inside a broad `except Exception: pass`
    around every element search below, so a real, fully visible element
    (confirmed via debug screenshot) silently produced zero matches on
    every single run — not intermittently, every time. Falling back to a
    plain getComputedStyle/getBoundingClientRect check via execute_script
    bypasses the broken atom entirely.
    """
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


def _click_results_xlsx(driver):
    """Run Windchill's XLSX action and open its export URL as a real popup.

    The handler is invoked directly so its normal ExtJS click lifecycle does
    not run.  Track and hide both menus explicitly; otherwise the XLSX flyout
    remains painted over the search results after the download starts.
    """
    if _get_search_results_container(driver) is None:
        return False
    script = """
        const root = arguments[0];
        if (!root || !window.Ext || !Ext.ComponentMgr) return false;
        let clicked = false;
        let exportUrl = null;
        let actionsMenu = null;
        let exportMenu = null;
        const openWindow = PTC.util.openWindow;
        PTC.util.openWindow = function(url) {
            if (String(url).includes('/ptc1/object/exportTable?')) {
                exportUrl = url;
                return null;
            }
            return openWindow.apply(this, arguments);
        };
        try {
        Ext.ComponentMgr.all.each(function(button) {
            if (clicked || button.text !== 'Actions' || !button.menu ||
                !button.el || !root.contains(button.el.dom)) return;
            actionsMenu = button.menu;
            button.showMenu();
            button.menu.items.each(function(parent) {
                if (parent.text !== 'Export List to File' || !parent.menu || parent.disabled) return;
                exportMenu = parent.menu;
                parent.menu.show(parent.el, 'tl-tr?');
                parent.menu.items.each(function(item) {
                    if (clicked || item.text !== 'Export List to XLSX' || item.disabled || !item.el) return;
                    if (typeof item.handler === 'function') {
                        item.handler.call(item.scope || item, item, new Ext.EventObjectImpl());
                        clicked = true;
                    }
                });
            });
        });
        } finally {
            // Direct handler invocation bypasses ExtJS MenuItem's automatic
            // hide-on-click behavior, so close the child before its parent.
            try { if (exportMenu) exportMenu.hide(); } catch (e) {}
            try { if (actionsMenu) actionsMenu.hide(); } catch (e) {}
            PTC.util.openWindow = openWindow;
        }
        if (!exportUrl) return false;
        // Keep this inside the same Runtime.evaluate call as the menu handler.
        // CDP's userGesture flag only applies to this JavaScript invocation;
        // navigating in a later CDP command loses that gesture and Windchill
        // renders its otherwise blank export page without starting the file.
        // This also leaves the search results tab intact for parsing/fallback.
        return !!window.open(exportUrl, '_blank');
    """
    # Windchill's export opens a popup. Preserve a user gesture so Edge can
    # open it even though the menu action is dispatched programmatically.
    result = driver.execute_cdp_cmd("Runtime.evaluate", {
        "expression": "(function(){" + script + "})(document.getElementById('searchResultTableDiv'))",
        "userGesture": True,
        "returnByValue": True,
    })
    if result.get("exceptionDetails"):
        raise RuntimeError("Windchill XLSX menu action raised a browser error")
    return result.get("result", {}).get("value") is True


def _find_visible_by_text(driver, text, root=None):
    """
    Find an element that is actually visible on screen (not hidden ExtJS components).
    If `root` is given, restrict the search to that element's subtree so we don't
    match an identically-labeled control elsewhere on the page — e.g. the homepage's
    "My Tasks" Actions button instead of the search-results Actions button.
    """
    scope = root if root is not None else driver
    for xp in [
        # Prefer actual submit/button controls first — tab-strip labels and
        # links can share the same visible text (e.g. a "Search" tab vs. the
        # "Search" form-submit button) but only a real control here should
        # trigger the intended action.
        f".//input[@type='submit' and @value='{text}']",
        f".//button[@type='submit' and normalize-space(.)='{text}']",
        f".//button[normalize-space(.)='{text}']",
        f".//input[@type='button' and @value='{text}']",
        f".//a[normalize-space(.)='{text}']",
        f".//span[normalize-space(text())='{text}']",
    ]:
        try:
            for el in scope.find_elements(By.XPATH, xp):
                if _is_displayed_safe(driver, el):
                    return el
        except Exception:
            pass
    return None


# ── Navigator sidebar expansion ────────────────────────────────────────────────

def _open_saved_search_navigator(driver):
    """
    Open the saved-search Navigator using only Windchill's exact control IDs.

    There is intentionally no generic text/CSS/XPath fallback here. In PROD,
    a broad ``Search`` match can activate the keyword-search form instead of
    the saved-search Navigator. Some Windchill deployments render the exact
    navigation links before registering all matching ExtJS components. In
    that intermediate state, use the same exact DOM IDs directly; the caller
    still verifies that the Saved Searches table appears before proceeding.
    """
    exact_result = driver.execute_script("""
        try {
            var navigatorPanel = window.Ext && Ext.getCmp
                ? Ext.getCmp('navigatorPanel') : null;
            var navigatorTabs = window.Ext && Ext.getCmp
                ? Ext.getCmp('navigatorTabPanel') : null;
            var searchTab = document.getElementById('object_search_navigation_nav');
            var savedTab = document.getElementById(
                'object_search_navigation__historySavedNavigation'
            );
            var searchPanel = window.Ext && Ext.getCmp
                ? Ext.getCmp('object_search_navigation') : null;
            var savedPanel = window.Ext && Ext.getCmp
                ? Ext.getCmp('historySavedNavigation') : null;
            if (navigatorPanel && navigatorTabs && searchTab && savedTab &&
                    searchPanel && savedPanel) {
                // A normal Search-rail click opens Navigator as a fly-out and
                // leaves its vertical rail in the page layout.  expand(false)
                // docks the full panel instead, which removes that rail and
                // makes the automation window look different from normal
                // Edge.  Undo a stale docked state, then use the canonical
                // rail control to reproduce the user's interaction.
                if (!navigatorPanel.collapsed) navigatorPanel.collapse(false);
                searchTab.click();
                navigatorTabs.setActiveTab(searchPanel);
                // Search has separate History/Saved and Advanced (keyword)
                // sub-tabs. Always select the former explicitly; merely
                // activating the top-level Search tab can preserve Advanced.
                searchPanel.setActiveTab(savedPanel);
                var active = searchPanel.getActiveTab();
                return active && active.id === 'historySavedNavigation'
                    ? 'navigator-saved-search-activated'
                    : 'navigator-saved-search-not-active';
            }
            // KPI/digest-triggered DEVA runs can reach this state: Search is
            // and its exact navigation links are rendered, but one or more
            // ExtJS panel components are not registered. Activating the two
            // canonical links loads Saved Searches without risking a broad
            // match against the unrelated global/advanced Search controls.
            if (navigatorPanel && !navigatorPanel.collapsed) {
                navigatorPanel.collapse(false);
            }
            if (searchTab) {
                searchTab.click();
                savedTab = document.getElementById(
                    'object_search_navigation__historySavedNavigation'
                );
                if (savedTab) return 'navigator-saved-search-dom-ready';
            }
            return 'navigator-components-not-ready';
        } catch(e) { return 'navigator-id-error:' + e.message; }
    """)
    print(f"[CadadminCheckout] Navigator exact activation: {exact_result}")
    if exact_result in {
        "navigator-saved-search-activated",
        "navigator-saved-search-dom-ready",
    }:
        # setActiveTab()/HTMLElement.click() can change the selected styling
        # without running Windchill's lazy Saved Searches loader. The proven
        # manual recovery is Advanced Search followed by Saved Searches, so
        # reproduce that exact sequence with genuine Selenium pointer clicks.
        try:
            advanced_tab = driver.find_element(
                By.ID, "object_search_navigation__advancedNavigation"
            )
            saved_tab = driver.find_element(
                By.ID, "object_search_navigation__historySavedNavigation"
            )
            ActionChains(driver).move_to_element(advanced_tab).pause(0.2).click(advanced_tab).perform()
            time.sleep(0.8)
            ActionChains(driver).move_to_element(saved_tab).pause(0.2).click(saved_tab).perform()
            time.sleep(2)
            return True
        except Exception as exc:
            print(f"[CadadminCheckout] Advanced/Saved real-click sequence not ready: {exc}")
    return False


def _expand_navigator_search(driver):
    """Backward-compatible saved-search navigator entry point.

    DCN scrapers import this helper.  It deliberately delegates to the exact
    Saved Searches tab activation above and never opens or uses keyword search.
    """
    return _open_saved_search_navigator(driver)


def _wait_for_saved_search(driver, timeout=60):
    """Wait for the saved search while periodically reopening Navigator."""
    deadline = time.time() + timeout
    attempt = 0
    while time.time() < deadline:
        root = None
        try:
            root = driver.find_element(By.ID, "SavedSearchTD")
        except Exception:
            pass
        # Scope strictly to the Saved Searches table. The Advanced Search
        # keyword form is a sibling panel and must never be considered.
        element = _find_visible_by_text(driver, SAVED_SEARCH_NAME, root=root)
        if element:
            return element
        attempt += 1
        if attempt % 2 == 1:
            _open_saved_search_navigator(driver)
        time.sleep(1)
    return None


# ── Wait for search results ────────────────────────────────────────────────────

def _get_search_results_container(driver):
    """
    Locate the stable, ID-based container that wraps ONLY the real search
    results — <div id="searchResultTableDiv"> — regardless of object type
    or search criteria. This element is part of Windchill's search JSP
    template and only exists within the "Advanced Search" sub-tab content,
    never on the homepage.

    Root cause this fixes: the homepage's own "My Workspaces" portlet
    renders an identical ExtJS toolbar/grid with its own "(N objects)" count
    (e.g. "(6 objects)" — your own recent workspaces list), and it sits
    EARLIER in the page HTML than the real search results (which can show
    e.g. "(10 objects)" further down). A naive page-wide text/DOM search
    for "(N objects)" or a grid row always finds "My Workspaces" first.
    Anchoring on this fixed ID sidesteps that entirely — no more guessing.
    """
    for elem_id in ("searchResultTableDiv", "advancedNavigation-contentDiv"):
        try:
            el = driver.find_element(By.ID, elem_id)
            if el:
                return el
        except Exception:
            continue
    return None


def _wait_for_result_count(driver, timeout=90):
    """
    Poll the real search-results container (see _get_search_results_container)
    for '(N objects)' text. Scoped to that container so it can never match
    the homepage's own "My Workspaces" / "Checked-Out Work" / "My Tasks"
    portlet counts.
    """
    deadline = time.time() + timeout
    ticks = 0
    last_count = None
    stable_polls = 0
    while time.time() < deadline:
        container = _get_search_results_container(driver)
        if container is not None:
            try:
                result_text = driver.execute_script("""
                    const root = arguments[0];
                    const grid = window.Ext && Ext.getCmp('wt.epm.EPMDocument.defaultSearchView');
                    if (grid && grid.el && root.contains(grid.el.dom) &&
                        window.PTC && PTC.exportTable && PTC.exportTable.isLoading(grid)) return '';
                    return root.textContent;
                """, container)
                m = re.search(
                    r'\(\s*(\d+)\s*(?:of more than \d+\s*)?objects?\s*\)',
                    result_text or "", re.IGNORECASE
                )
                if m:
                    count = int(m.group(1))
                    stable_polls = stable_polls + 1 if count == last_count else 1
                    last_count = count
                    if stable_polls >= 3:
                        return count
                else:
                    last_count, stable_polls = None, 0
            except Exception:
                pass
        ticks += 1
        if ticks % 10 == 0:
            print(f"[CadadminCheckout]   ... waiting for result count ({ticks * 2}s elapsed)")
        time.sleep(2)
    return None


def _save_debug_snapshot(driver, label):
    """
    Save a screenshot + full page HTML to data/debug/ for manual inspection.
    Pure debugging aid — lets us see the real DOM structure around the search
    results instead of guessing selectors from text clues alone.
    """
    try:
        os.makedirs(DEBUG_DIR, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        png_path = os.path.join(DEBUG_DIR, f"{label}_{ts}.png")
        html_path = os.path.join(DEBUG_DIR, f"{label}_{ts}.html")
        driver.save_screenshot(png_path)
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(driver.page_source)
        print(f"[CadadminCheckout] Debug snapshot saved: {png_path}")
        print(f"[CadadminCheckout] Debug HTML saved: {html_path}")
        return png_path, html_path
    except Exception as e:
        print(f"[CadadminCheckout] Debug snapshot failed: {e}")
        return None, None


# Broadened selectors: kept in case a future search view renders a
# different-generation ExtJS grid, though the real search results (Windchill
# 13.0.2) use classic ExtJS3 x-grid3-* markup like everything else.
_GRID_ROW_SELECTOR = (
    ".x-grid3-row, .x-grid-row, tr.x-grid-row, "
    "[class*='grid3-row'], [class*='grid-row'], [class*='grid-item']"
)
_GRID_HEADER_SELECTOR = (
    "div.x-grid3-hd-inner, div.x-column-header-text, .x-grid-header-title-text, "
    "[class*='grid3-hd-inner'], [class*='column-header-text']"
)
_GRID_CELL_SELECTOR = (
    "div.x-grid3-cell-inner, .x-grid-cell-inner, td.x-grid-cell, "
    "[class*='grid3-cell-inner'], [class*='grid-cell-inner']"
)


# ── XLSX download helpers ──────────────────────────────────────────────────────

def _configure_download_directory(driver):
    """Create the watched folder before telling Chromium to download there."""
    from common.utils.browser_downloads import configure_download_directory
    download_path = str(configure_download_directory(driver, _downloads_dir()))
    print(f"[CadadminCheckout] XLSX download folder: {download_path}")
    return download_path


def _snapshot_downloads():
    """Record current XLSX files in the Downloads folder (path -> mtime)."""
    snap = {}
    try:
        for f in os.listdir(_downloads_dir()):
            if f.lower().endswith(".xlsx"):
                path = os.path.join(_downloads_dir(), f)
                snap[path] = os.path.getmtime(path)
    except Exception as e:
        print(f"[CadadminCheckout] Downloads snapshot error: {e}")
    return snap


def _wait_for_new_xlsx(before_snap, timeout=90):
    """
    Wait until a new XLSX file appears in DOWNLOADS_DIR (or an existing one
    is overwritten), compared to the state captured in before_snap.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            for f in os.listdir(_downloads_dir()):
                if not f.lower().endswith(".xlsx"):
                    continue
                if f.endswith(".crdownload"):
                    continue
                path = os.path.join(_downloads_dir(), f)
                mtime = os.path.getmtime(path)
                if path not in before_snap or mtime > before_snap[path]:
                    # A filename alone is insufficient: wait for a readable
                    # XLSX archive, including its workbook metadata.
                    from zipfile import ZipFile, BadZipFile
                    try:
                        with ZipFile(path) as archive:
                            if "xl/workbook.xml" in archive.namelist() and archive.testzip() is None:
                                return path
                    except (OSError, BadZipFile):
                        pass
        except Exception:
            pass
        time.sleep(1.5)
    return None


def _delete_downloaded_xlsx(path):
    """
    Remove the exported XLSX from Downloads once its rows have been folded
    into history CSV — it's a transient scrape artifact, not something
    worth keeping around to accumulate in the Downloads folder.
    """
    try:
        os.remove(path)
        print(f"[CadadminCheckout] Removed downloaded file: {os.path.basename(path)}")
    except FileNotFoundError:
        pass
    except Exception as e:
        print(f"[CadadminCheckout] Could not remove downloaded file {os.path.basename(path)}: {e}")


# ── XLSX parsing ───────────────────────────────────────────────────────────────

def _parse_xlsx_file(path):
    """Parse Windchill's exported XLSX into normalized rows. Returns (rows, count)."""
    try:
        import openpyxl
    except ImportError:
        print("[CadadminCheckout] openpyxl not installed — run: pip install openpyxl")
        return [], 0

    rows = []
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        wb = openpyxl.load_workbook(path, data_only=True)
        ws = wb.active
        headers = []

        for row in ws.iter_rows(values_only=True):
            if all(c is None or str(c).strip() == "" for c in row):
                continue
            if not headers:
                candidate = [" ".join(str(c or "").split()) for c in row]
                if "number" not in [h.lower() for h in candidate]:
                    continue
                headers = candidate
                print(f"[CadadminCheckout] XLSX columns: {headers}")
                continue

            obj = {k: "" for k in FIELDNAMES}
            obj["capture_timestamp"] = ts
            obj["checked_out_by"] = "cadadmin"

            if len(rows) == 0:
                # State/Checkout Date have been showing up blank on the
                # dashboard despite 'State' and 'Last Modified' appearing in
                # the XLSX column list and being mapped in _COL_MAP — log the
                # raw (header, value) pairs for the first row so we can see
                # directly whether the cells are genuinely empty in the
                # export or a header/row length mismatch is dropping them.
                print(f"[CadadminCheckout] Headers ({len(headers)}): {headers}")
                print(f"[CadadminCheckout] First row  ({len(row)}): {row}")
                print(f"[CadadminCheckout] Zipped pairs: {list(zip(headers, row))}")

            for col_name, val in zip(headers, row):
                key = _COL_MAP.get((col_name or "").lower().strip())
                if key and val is not None:
                    obj[key] = str(val).strip()

            # Reject "number" values that look like usernames (e.g. "cadadmin, cadadmin")
            # rather than CAD file identifiers (e.g. "55742268_TIM.PRT").
            if obj["number"] and not _is_cad_number(obj["number"]):
                obj["number"] = ""

            if obj["number"]:
                rows.append(obj)

        wb.close()
        print(f"[CadadminCheckout] Parsed {len(rows)} rows from XLSX.")
        return rows, len(rows)
    except Exception as e:
        print(f"[CadadminCheckout] XLSX parse error: {e}")
        return [], 0


# ── Grid-scrape fallback ───────────────────────────────────────────────────────

# CAD file extensions found in Windchill part numbers
_CAD_EXTENSIONS = ('.prt', '.asm', '.catpart', '.catdrawing', '.model',
                   '.cgr', '.cgm', '.sldprt', '.sldasm', '.tim.prt', '.tim.asm')

# Windchill grid header text (lower-cased) → normalized field name
_GRID_HEADER_MAP = {
    "number":           "number",
    "part number":      "number",
    "organization id":  "number",   # some Windchill views expose file-number here
    "name":             "name",
    "type":             "type",
    "object type":      "type",
    "state":            "state",
    "lifecycle state":  "state",
    "checked out by":   "checked_out_by",
    "locker":           "checked_out_by",
    "checkout date":    "checkout_date",
    "date checked out": "checkout_date",
    "last modified":    "checkout_date",
    "location":         "location",
    "context":          "location",
    "cabinet":          "location",
    "folder":           "location",
    "version":          "version",
    "revision":         "version",
    "ver":              "version",
}

# Menu-label alternatives for the XLSX export action (tried in order)
_XLSX_EXPORT_LABELS  = ["Export List to File", "Export to File", "Export List", "Export"]
_XLSX_FORMAT_LABELS  = ["Export List to XLSX", "Export to XLSX",
                        "Microsoft Excel (.xlsx)", "Excel Spreadsheet (.xlsx)"]


_GRID_FIELD_IDS = {
    "number": "number", "name": "name", "type": "type_icon",
    "state": "state", "checked_out_by": "locker",
    "checkout_date": "thePersistInfo_modifyStamp",
    "location": "containerName", "version": "version",
}


def _grid_named_fields(grid_row):
    """Read stable column IDs, including text clipped by horizontal scrolling."""
    values = {}
    for field, column in _GRID_FIELD_IDS.items():
        cells = grid_row.find_elements(By.CSS_SELECTOR, f".x-grid3-col-{column}")
        if not cells:
            continue
        cell = cells[0]
        value = (cell.get_attribute("textContent") or cell.text or "").strip()
        if not value:
            for icon in cell.find_elements(By.CSS_SELECTOR, "img"):
                value = (icon.get_attribute("alt") or icon.get_attribute("title")
                         or icon.get_attribute("ext:qtip") or icon.get_attribute("qtip") or "").strip()
                if value:
                    break
        if value:
            values[field] = value
    return values


def _is_cad_number(number_str):
    """
    Return True if the string looks like a Windchill CAD document number.
    Workspace names and task names never contain CAD file extensions.
    Real part numbers look like: 55742268_TIM.PRT, 212439331.ASM, etc.
    """
    n = (number_str or "").lower().strip()
    return bool(n) and any(ext in n for ext in _CAD_EXTENSIONS)


def _get_grid_column_map(driver, root=None):
    """
    Read the ExtJS grid3 column headers and return a dict mapping
    field_name -> column index (0-based) for use in _parse_grid_page.
    Returns an empty dict if headers cannot be read.
    root: optional WebElement to scope the search to.
    """
    col_map = {}
    scope = root if root is not None else driver
    try:
        header_els = scope.find_elements(By.CSS_SELECTOR, _GRID_HEADER_SELECTOR)
        headers = [h.text.strip() for h in header_els]
        print(f"[CadadminCheckout] Grid column headers: {headers}")
        for i, h in enumerate(headers):
            field = _GRID_HEADER_MAP.get(h.lower().strip())
            if field and field not in col_map:
                col_map[field] = i
    except Exception as e:
        print(f"[CadadminCheckout] Could not read grid headers: {e}")
    return col_map


def _parse_grid_page(driver, seen, ts, col_map=None, root=None):
    """Read result cells by stable column ID, preserving separate versions."""
    # Read textContent and icon tooltips together. WebElement.text invokes
    # layout/visibility checks for every cell, including off-screen columns.
    records = driver.execute_script("""
        const root = arguments[0];
        if (!root) return [];
        return Array.from(root.querySelectorAll('.x-grid3-row, .x-grid-row')).map(row => {
            const values = {};
            for (const [field, column] of Object.entries(arguments[1])) {
                const cell = row.querySelector('.x-grid3-col-' + column);
                if (!cell) continue;
                let value = (cell.textContent || '').trim();
                if (!value) {
                    const icon = cell.querySelector('img');
                    if (icon) value = icon.getAttribute('alt') || icon.getAttribute('title') ||
                        icon.getAttribute('ext:qtip') || icon.getAttribute('qtip') || '';
                }
                values[field] = value.trim();
            }
            return values;
        });
    """, root, _GRID_FIELD_IDS)
    added = 0
    for values in records:
        number = values.get("number", "")
        if not number:
            continue
        key = (number, values.get("version", ""))
        row = {field: "" for field in FIELDNAMES}
        row.update(values)
        row["capture_timestamp"] = ts
        row["checked_out_by"] = row["checked_out_by"] or "cadadmin"
        if key not in seen:
            added += 1
        seen[key] = row
    return added


def _scrape_grid_with_scroll(driver, root=None):
    """Read the scoped result grid from the top, including virtual rows."""
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    seen = {}   # number -> row dict (deduplicates automatically)

    if root is None:
        raise ValueError("Search results panel is missing; refusing to scrape homepage grids.")
    col_map = {}
    driver.execute_script("""
        const sc = arguments[0].querySelector('.x-grid3-scroller, .x-grid-view');
        if (sc) { sc.scrollTop = 0; sc.dispatchEvent(new Event('scroll', {bubbles:true})); }
    """, root)
    time.sleep(0.4)
    _parse_grid_page(driver, seen, ts, col_map, root=root)

    # Scroll through the grid scroller (handles virtual rendering)
    scroll_js = """
        var base = arguments[1] || document;
        var sc = base.querySelector(
            '.x-grid3-scroller, .x-grid-view, [class*="grid3-scroller"], [class*="grid-scroller"]'
        );
        if (!sc) return 'no-scroller';
        var before = sc.scrollTop;
        sc.scrollTop += arguments[0];
        sc.dispatchEvent(new Event('scroll', {bubbles:true}));
        return sc.scrollTop > before ? 'moved' : 'bottom';
    """
    step_px, max_steps = 200, 200
    for _ in range(max_steps):
        result = driver.execute_script(scroll_js, step_px, root)
        time.sleep(0.4)
        _parse_grid_page(driver, seen, ts, col_map, root=root)
        if result in ("bottom", "no-scroller"):
            break

    rows = list(seen.values())
    print(f"[CadadminCheckout] Grid scrape: {len(rows)} CAD document rows.")
    return rows, len(rows)


# Keep old name as alias so any other callers still work
_scrape_grid_fallback = _scrape_grid_with_scroll


# ── Main scrape orchestration ──────────────────────────────────────────────────

from windchill_monitoring.module.edge_manager import fresh_edge_for_tracker


@fresh_edge_for_tracker(WINDCHILL_HOME_URL)
def scrape_cadadmin_checkouts(save_history=True):
    """
    Run the 'cadadmin checked out' saved search and return results.

    Returns dict with keys: success, checkouts, count, message
    """
    from windchill_monitoring.module.edge_manager import AUTOMATION_LOCK
    if not AUTOMATION_LOCK.acquire(timeout=tracker_timing("cadadmin", "automation_lock_timeout")):
        return {"success": False, "checkouts": [], "count": 0,
                "message": "Another Windchill browser automation is currently running. Try again shortly."}
    try:
        return _scrape_cadadmin_checkouts_locked(save_history)
    finally:
        AUTOMATION_LOCK.release()


def _scrape_cadadmin_checkouts_locked(save_history=True):
    try:
        driver = _build_driver()
    except Exception as e:
        return {
            "success": False, "checkouts": [], "count": 0,
            "message": f"Could not connect to Edge debug session: {e}"
        }

    try:
        # ── Step 1: Navigate to Windchill homepage ────────────────────────────
        if not _open_fresh_automation_tab(driver):
            return {"success": False, "checkouts": [], "count": 0,
                    "message": "No valid Edge window available."}

        navigated = _navigate_to_windchill_home_if_needed(driver)
        if navigated:
            time.sleep(tracker_timing("cadadmin", "page_load_wait"))

        # ── Step 2: Expand Navigator sidebar (Search | Browse panel) ─────────
        print("[CadadminCheckout] Expanding Navigator search panel…")
        _open_saved_search_navigator(driver)
        time.sleep(tracker_timing("cadadmin", "navigator_settle_wait"))

        # ── Step 3: Click the saved search ───────────────────────────────────
        print(f"[CadadminCheckout] Looking for saved search '{SAVED_SEARCH_NAME}'…")
        el = _wait_for_saved_search(driver)
        if not el:
            return {
                "success": False, "checkouts": [], "count": 0,
                "message": (
                    f"Saved search '{SAVED_SEARCH_NAME}' not found in Navigator. "
                    f"URL: {driver.current_url[:80]}"
                )
            }
        print(f"[CadadminCheckout] Found — clicking via JS…")
        _js_click(driver, el)

        # ── Step 4: Wait for search to run (~60s per user guidance) ──────────
        # Search results appear inside the Navigator panel — the main content
        # area (My Workspaces / My Tasks) stays unchanged in the DOM.
        # We do a fixed 60s sleep then poll for the (N objects) count.
        search_wait = tracker_timing("cadadmin", "search_wait")
        print(f"[CadadminCheckout] Waiting {search_wait:g}s for search to run…")
        from common.utils.edge_banner import show_wait_timer, clear_wait_timer
        show_wait_timer(driver, search_wait, "Search results")
        try:
            time.sleep(search_wait)
        finally:
            clear_wait_timer(driver)
        print("[CadadminCheckout] Polling for result count…")
        count = _wait_for_result_count(driver, timeout=tracker_timing("cadadmin", "result_timeout"))
        print(f"[CadadminCheckout] Result count: {count}")
        if count is None:
            return {"success": False, "checkouts": [], "count": 0,
                    "message": "Search did not finish loading; previous history retained. Try collecting again once Windchill finishes."}

        # Re-assert focus right before the screenshot/export steps — this is
        # exactly where "Timed out receiving message from renderer" and a
        # silently-incomplete XLSX download showed up when the tab wasn't
        # frontmost, even though it was brought to front earlier in the run.

        # Debug ground truth: save a screenshot + full HTML right after the
        # search runs, before any Actions click or grid-scrape guesswork.
        # Open the .png to see exactly what rendered, and grep the .html for
        # the real grid/row class names so selectors can be fixed for real
        # instead of guessed from text clues.
        # Screenshots are optional: a renderer timeout must not precede export.
        if os.environ.get("CADADMIN_DEBUG_SNAPSHOT") == "1":
            _save_debug_snapshot(driver, "cadadmin_search_result")

        # ── Step 5: Collect results ───────────────────────────────────────────
        # Small result sets are already fully available in the on-screen table,
        # so avoid creating a transient workbook for fewer than 10 objects.
        # Larger result sets use XLSX first, with the table as a fallback.

        # Isolate the real search-results container (#searchResultTableDiv)
        # so the "Actions" click and any grid-scrape fallback stay scoped to
        # it, instead of matching the homepage's own "My Workspaces" portlet
        # (which renders an identical toolbar/grid with its own "(N objects)"
        # count and sits earlier in the page than the real results) — that
        # mismatch is what was causing every prior run to silently scrape
        # workspace names instead of the actual CAD document checkouts.
        results_panel = _get_search_results_container(driver)
        if results_panel is None:
            raise ValueError("Search results panel not found; previous history retained.")

        data_source = None
        xlsx_path = None
        if count == 0:
            rows = []
            data_source = "empty_search"
        elif count < XLSX_EXPORT_MIN_RESULTS:
            print(f"[CadadminCheckout] {count} objects — reading the result table directly.")
            rows, row_count = _scrape_grid_with_scroll(driver, root=results_panel)
            data_source = "grid_scrape"
        else:
            # Export larger sets so virtualized/paged rows are captured reliably.
            print(f"[CadadminCheckout] {count} objects — attempting XLSX export…")
            # Match the browser destination to the directory being watched.
            _configure_download_directory(driver)
            before_snap = _snapshot_downloads()
            exported = False
            try:
                format_clicked = _click_results_xlsx(driver)
            except Exception as exc:
                print(f"[CadadminCheckout] XLSX menu action failed: {exc}")
                format_clicked = False
            if format_clicked:
                xlsx_path = _wait_for_new_xlsx(
                    before_snap, timeout=tracker_timing("cadadmin", "download_timeout")
                )
                if xlsx_path:
                    rows, row_count = _parse_xlsx_file(xlsx_path)
                    exported = bool(rows)
                    data_source = "xlsx_download"
                    print(f"[CadadminCheckout] DATA SOURCE: downloaded Excel file ({row_count} rows).")
            if not exported:
                print("[CadadminCheckout] XLSX export failed — falling back to grid scrape "
                      "(DATA SOURCE: on-screen UI grid, not the downloaded Excel).")
                # The export menu can re-render #searchResultTableDiv. Never
                # reuse the WebElement captured before opening that menu.
                results_panel = _get_search_results_container(driver)
                if results_panel is None:
                    raise ValueError("Search results panel disappeared after XLSX export attempt.")
                rows, row_count = _scrape_grid_with_scroll(driver, root=results_panel)
                data_source = "grid_scrape"

        # ── Step 8: Save history ──────────────────────────────────────────────
        # Save even when rows is empty (0 checked out) — otherwise a genuinely
        # empty result leaves no snapshot for this run, and the next page load
        # falls back to the last snapshot that *did* have checkouts, showing
        # stale locked objects after everything's actually been released.
        # Fill export gaps from the same live object/version, never old history.
        if data_source == "xlsx_download" and any(
            not row.get(field) for row in rows
            for field in ("state", "checkout_date", "type")
        ):
            # Download navigation/menu handling may replace the ExtJS grid.
            # Re-resolve it before filling fields from the live rows.
            results_panel = _get_search_results_container(driver)
            if results_panel is None:
                raise ValueError("Search results panel disappeared after XLSX download.")
            grid_rows, _ = _scrape_grid_with_scroll(driver, root=results_panel)
            grid_by_number = {(r["number"], r.get("version", "")): r for r in grid_rows if r.get("number")}
            for row in rows:
                match = grid_by_number.get((row.get("number"), row.get("version", "")))
                if not match or row.get("version") != match.get("version"):
                    continue
                for field in FIELDNAMES:
                    if field != "capture_timestamp" and not row.get(field) and match.get(field):
                        row[field] = match[field]

        if count is None or len(rows) != count:
            return {"success": False, "checkouts": rows, "count": count,
                    "message": f"Incomplete collection: read {len(rows)} of {count if count is not None else 'unknown'} objects. Previous history retained.",
                    "data_source": data_source}

        if save_history and not _save_to_history_csv(rows):
            return {"success": False, "checkouts": rows, "count": count,
                    "message": "Collected results but could not save checkout history.",
                    "data_source": data_source}

        # Once the export's data has been folded into history, preserve the
        # XLSX file in Downloads has served its purpose — remove it so it
        # raw workbook in outputs/cadadmin for audit and troubleshooting.
        if xlsx_path:
            try:
                from common.utils.automation_download_organizer import archive_completed_export
                archived = archive_completed_export(
                    xlsx_path, "cadadmin", tracker_name="cadadmin_checked_out"
                )
                print(f"[CadadminCheckout] Raw export archived: {archived}")
            except Exception as exc:
                print(f"[CadadminCheckout] Raw export archive failed; source retained: {exc}")


        return {
            "success": True,
            "checkouts": rows,
            "count": count,
            "message": (f"Found {count} checked-out object(s) by cadadmin."
                        + (" Excel export unavailable; collected from search results."
                           if data_source == "grid_scrape" else "")),
            "data_source": data_source,
        }

    except (InvalidSessionIdException, NoSuchWindowException):
        return {
            "success": False, "checkouts": [], "count": 0,
            "message": (
                "Edge session closed during cadadmin scrape. "
                "Re-launch Edge in debug mode and try again."
            )
        }
    except WebDriverException as e:
        detail = str(e).split("Stacktrace:")[0].strip()
        return {"success": False, "checkouts": [], "count": 0,
                "message": f"Windchill browser operation failed; previous history retained. {detail}"}
    except Exception as e:
        import traceback
        print(f"[CadadminCheckout] Unexpected error:\n{traceback.format_exc()}")
        return {"success": False, "checkouts": [], "count": 0, "message": str(e)}


# ── History CSV ────────────────────────────────────────────────────────────────

def _save_to_history_csv(rows):
    """Append a timestamped snapshot to cadadmin_checkout_history.csv.
    When rows is empty (nothing checked out), write a single sentinel row
    carrying just the capture_timestamp so the empty state is recorded as its
    own snapshot — load_cadadmin_checkout_from_history() relies on this to
    tell "genuinely 0 checked out right now" apart from "no snapshot yet"."""
    os.makedirs(DATA_DIR, exist_ok=True)
    file_exists = (os.path.exists(CADADMIN_CHECKOUT_CSV)
                   and os.path.getsize(CADADMIN_CHECKOUT_CSV) > 0)
    if not rows:
        rows = [{"capture_timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}]
    try:
        with open(CADADMIN_CHECKOUT_CSV, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDNAMES, extrasaction="ignore")
            if not file_exists:
                writer.writeheader()
            writer.writerows(rows)
        print(f"[CadadminCheckout] Saved {len(rows)} rows to history CSV.")
        return True
    except PermissionError:
        print("[CadadminCheckout] History CSV locked (Excel open?) — skipping save.")
    except Exception as e:
        print(f"[CadadminCheckout] History CSV save error: {e}")

    return False


def load_cadadmin_checkout_from_history():
    """
    Load the most recent snapshot from cadadmin_checkout_history.csv that
    contains valid CAD document numbers.  If the latest snapshot has bad data
    (e.g. the XLSX export returned user-name strings instead of part numbers),
    walk back through snapshots until one with real CAD numbers is found.
    """
    if (not os.path.exists(CADADMIN_CHECKOUT_CSV)
            or os.path.getsize(CADADMIN_CHECKOUT_CSV) == 0):
        return [], 0
    try:
        # Build an ordered dict of snapshot_timestamp -> rows, sorted newest first.
        snapshots = {}   # ts_str -> {"ts_dt": datetime, "rows": [dict, ...]}
        with open(CADADMIN_CHECKOUT_CSV, "r", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                ts_raw = (r.get("capture_timestamp", "") or "").strip()
                if not ts_raw:
                    continue
                ts_dt = None
                for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
                    try:
                        ts_dt = datetime.strptime(ts_raw, fmt)
                        break
                    except ValueError:
                        pass
                if ts_dt is None:
                    continue
                if ts_raw not in snapshots:
                    snapshots[ts_raw] = {"ts_dt": ts_dt, "rows": []}
                snapshots[ts_raw]["rows"].append(
                    {k: (r.get(k, "") or "") for k in FIELDNAMES}
                )

        if not snapshots:
            return [], 0

        # Walk snapshots newest-first. Stop at the first one that's either
        # authoritative (valid CAD rows) or genuinely empty (the sentinel row
        # _save_to_history_csv writes when a run finds 0 checkouts — every
        # "number" field blank). Only keep walking past a snapshot whose rows
        # are non-empty garbage (e.g. workspace names instead of part numbers
        # from a bad XLSX export) — that's the corrupted-data case this
        # walk-back exists for, and it must not be confused with a real 0.
        for ts_str, snap in sorted(
            snapshots.items(), key=lambda x: x[1]["ts_dt"], reverse=True
        ):
            has_any_number = any((r.get("number") or "").strip() for r in snap["rows"])
            cad_rows = [r for r in snap["rows"] if _is_cad_number(r.get("number", ""))]
            if cad_rows or not has_any_number:
                print(f"[CadadminCheckout] Loaded {len(cad_rows)} rows (snapshot: {ts_str})")
                return cad_rows, len(cad_rows)

        print("[CadadminCheckout] No snapshot with valid CAD numbers found in history.")
        return [], 0
    except Exception as e:
        print(f"[CadadminCheckout] History load error: {e}")
        return [], 0
