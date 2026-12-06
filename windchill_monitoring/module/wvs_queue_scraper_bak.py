"""BACKUP of the original standalone WVS queue scraper.

Preserved before the combined WM WVS automation was introduced. Runtime
imports continue through ``wvs_queue_scraper.py`` so rollback is a one-file
change.

"""
"""
wvs_queue_scraper.py  Live WVS Job Queue scraper
v2 fixes:
  - Failed Jobs: scroll from TOP (newest jobs are at top position 1,2,3...)
    Old code scrolled DOWN which got the oldest. Failed Jobs filter shows
    5000+ but we only want the most recent 30-40.
  - Returns grid_count per filter (Ready=134, Executing=13, Failed=approx 30)
  - Saves grid counts to result for dashboard KPI accuracy
"""
import csv, os, re, time
from datetime import datetime
from bs4 import BeautifulSoup
from selenium.webdriver.common.by import By
from selenium.common.exceptions import (
    InvalidSessionIdException,
    UnexpectedAlertPresentException,
    WebDriverException,
)
from common.utils.links import WINDCHILL_AUTOMATION_URL
from common.tracker_timing_preferences import tracker_timing
from common.utils.preferences import load_preferences

WVS_HISTORY_CSV = os.path.join("data", "history", "wvs_queue_history.csv")
WVS_FIELDNAMES  = ["position","queue","job","status","number","name","version","context","user","captured_at"]
WVS_MONITOR_URL = (f"{WINDCHILL_AUTOMATION_URL}/ptc1/wvs/queueMonitorMain"
                   "?containerOid=OR:wt.inf.container.OrgContainer:4678&u8=1")
DEBUG_PORT     = 9222
# (label, scroll_needed, max_rows, scroll_direction)
# Failed: scroll=True, take top 35 rows (newest = highest position numbers shown first)
FILTERS = [
    ("Ready Jobs",     False, 200, "down"),
    ("Executing Jobs", False, 100, "down"),
    ("Failed Jobs",    True,  35,  "top"),   # top = read without scrolling (newest at top)
]
WVS_CATEGORY_DEFAULTS = {"ready": True, "executing": True, "failed": True}
_FILTER_CATEGORY = {
    "Ready Jobs": "ready",
    "Executing Jobs": "executing",
    "Failed Jobs": "failed",
}
STABLE_POLLS   = 3


def enabled_wvs_filters():
    """Return the configured WVS queue passes, preserving scraper order.

    Missing settings remain enabled so existing preference files retain the
    historical behaviour of collecting all three categories.
    """
    prefs = load_preferences("wm", {})
    tracker = prefs.get("automation", {}).get("trackers", {}).get("wvs", {})
    categories = tracker.get("categories", {})
    return [
        spec for spec in FILTERS
        if categories.get(_FILTER_CATEGORY[spec[0]], True) is not False
    ]

STATUS_WORDS = {"READY","EXECUTING","JOB SUCCESSFUL","JOB FAILED","WAITING","SUSPENDED","PENDING","QUEUED","DELETED","FAILED"}

def _build_driver():
    from windchill_monitoring.module.edge_manager import build_driver, ensure_edge_debug_ready
    ensure_edge_debug_ready()
    return build_driver()

def _bring_to_front(driver):
    """
    switch_to.window() makes a tab the active one for Selenium commands but
    doesn't reliably make it the visually frontmost tab. Chromium can still
    throttle rendering for a tab that isn't really on top even with the
    anti-background-throttling launch flags in edge_manager.py — plausibly
    why filter selection intermittently reads 0 objects. Page.bringToFront
    is the CDP command that actually raises the tab. Confirmed that even
    this isn't always enough in a multi-step "Run Now" run — an earlier
    step can leave a different OS-level window on top, which CDP's
    tab-level activation can't override. edge_manager.bring_edge_to_foreground()
    handles that layer via a real OS window activation call.
    """
    try:
        driver.execute_cdp_cmd("Page.bringToFront", {})
    except Exception as e:
        print(f"[WVSQueue] bringToFront failed (non-fatal): {e}")
    from windchill_monitoring.module.edge_manager import bring_edge_to_foreground
    bring_edge_to_foreground()

def _get_wvs_handle(driver):
    for h in driver.window_handles:
        try:
            driver.switch_to.window(h)
            if "queueMonitorMain" in driver.current_url: return h
        except Exception: continue
    return None


def _switch_to_live_window(driver, preferred=None):
    """Select a live tab after attaching to an existing debug browser.

    Chromium can leave a newly attached WebDriver pointing at a target that
    another scraper just closed.  ``window_handles`` still contains the live
    targets in that state, while ``current_window_handle`` raises
    NoSuchWindowException until one of them is selected explicitly.
    """
    handles = list(driver.window_handles)
    candidates = ([preferred] if preferred in handles else []) + [
        handle for handle in handles if handle != preferred
    ]
    for handle in candidates:
        try:
            driver.switch_to.window(handle)
            # Force a round-trip so a disappearing target is rejected here.
            driver.execute_script("return document.readyState")
            return handle
        except WebDriverException:
            continue
    raise WebDriverException("Edge debug browser has no live window targets.")


def _open_wvs_monitor(max_attempts=3):
    """Attach to Edge and open WVS in a fresh, stable tab.

    Windchill popups can close themselves after the DevTools target list has
    been read.  Navigating such a target produces Edge's ``web view not
    found`` / ``target window already closed`` error.  A new tab avoids
    reusing that transient target; rebuilding the Selenium attachment on each
    attempt also refreshes EdgeDriver's target list if the close races us.
    """
    last_error = None
    for attempt in range(1, max_attempts + 1):
        try:
            driver = _build_driver()
            preferred = _get_wvs_handle(driver)
            monitor_handle = _switch_to_live_window(driver, preferred)
            if "queueMonitorMain" not in (driver.current_url or ""):
                driver.get(WVS_MONITOR_URL)
            return driver, monitor_handle
        except WebDriverException as exc:
            last_error = exc
            print(
                f"[WVSQueue] WVS tab open attempt {attempt}/{max_attempts} "
                f"lost its Edge target: {exc}"
            )
            if attempt < max_attempts:
                time.sleep(0.5)
    raise WebDriverException(
        f"Could not open a stable WVS monitor tab after {max_attempts} attempts: "
        f"{last_error}"
    ) from last_error

def _find_wvs_frame(driver):
    """
    The Job Queue grid + filter dropdowns can render inside a child iframe
    rather than the top-level document. Nothing else in this file ever
    switches into a frame, so if that's the case every DOM query here
    (grid row count, filter combos, page_source row parsing) silently
    operates on the wrong document and always sees 0 rows / no filters —
    100% reproducibly, not intermittently. Mirrors the frame-search pattern
    already used in transaction_filter_scraper.py. Returns the frame index
    to switch into, or None if the grid is in the top-level document.
    Leaves the driver switched into whichever context it finds.
    """
    def _has_grid(d):
        try:
            return bool(d.find_elements(By.CSS_SELECTOR,
                "div.x-grid3-row, .x-form-trigger, .x-combo-trigger"))
        except Exception:
            return False
    driver.switch_to.default_content()
    if _has_grid(driver):
        print("[WVSQueue] Grid in top-level document.")
        return None
    for i, fr in enumerate(driver.find_elements(By.CSS_SELECTOR, "iframe, frame")):
        try:
            driver.switch_to.default_content()
            driver.switch_to.frame(fr)
            if _has_grid(driver):
                print(f"[WVSQueue] Grid found in frame #{i}.")
                return i
        except Exception:
            continue
    driver.switch_to.default_content()
    print("[WVSQueue] Grid not found in top-level doc or any frame — proceeding on top-level.")
    return None

def _get_dom_count(driver):
    try: return driver.execute_script("return document.querySelectorAll('div.x-grid3-row').length;")
    except Exception: return 0


def _current_filter_label(driver):
    """Return the active WVS queue filter without changing the table view."""
    try:
        value = driver.execute_script(r"""
            const clean = (value) => String(value || '').replace(/\s+/g, ' ').trim();
            for (const select of document.querySelectorAll('select')) {
                const option = select.options && select.options[select.selectedIndex];
                const text = clean(option && option.text);
                if (/^(Ready|Executing|Failed) Jobs$/i.test(text)) return text;
            }
            if (typeof Ext !== 'undefined' && Ext.ComponentQuery) {
                for (const combo of Ext.ComponentQuery.query('combo')) {
                    const text = clean(combo.getRawValue && combo.getRawValue());
                    if (/^(Ready|Executing|Failed) Jobs$/i.test(text)) return text;
                }
            }
            for (const input of document.querySelectorAll('input')) {
                const text = clean(input.value);
                if (/^(Ready|Executing|Failed) Jobs$/i.test(text)) return text;
            }
            return '';
        """)
        return str(value or "").strip()
    except Exception:
        return ""


def _prioritize_current_filter(filters, current_label):
    """Process the already-loaded enabled view first and only once."""
    current = str(current_label or "").casefold()
    return sorted(filters, key=lambda spec: 0 if spec[0].casefold() == current else 1)


def _wait_for_filter_stable_count(driver, timeout):
    """Wait for spinner, header total, progress, and rendered rows to settle."""
    deadline = time.time() + timeout
    poll_interval = tracker_timing("wvs", "poll_interval")
    previous = None
    stable = 0
    latest = 0
    while time.time() < deadline:
        loading = _ready_grid_is_loading(driver)
        total = _get_grid_total_count(driver)
        rows = _get_dom_count(driver)
        progress = _get_grid_count_progress(driver)
        progress_complete = progress is None or progress[0] >= progress[1]
        has_result = (
            (total > 0 and rows > 0)
            or (total == 0 and rows == 0 and _grid_total_is_explicitly_zero(driver))
        )
        state = (total, rows, progress)
        if (not loading and progress_complete and has_result and state == previous):
            stable += 1
            if stable >= 2:
                return total
        else:
            stable = 0
        previous = state if not loading else None
        latest = total
        time.sleep(poll_interval)
    return latest or _get_grid_total_count(driver)

def _wait_stable(driver, timeout, min_rows=5):
    deadline = time.time() + timeout
    prev, stable = -1, 0
    while time.time() < deadline:
        live = _get_dom_count(driver)
        if live >= min_rows and live == prev:
            stable += 1
            if stable >= STABLE_POLLS: return live
        else: stable = 0
        prev = live
        time.sleep(tracker_timing("wvs", "poll_interval"))
    return _get_dom_count(driver)

def _get_grid_total_count(driver):
    """Read the (N objects) count from the grid header."""
    try:
        progress = _get_grid_count_progress(driver)
        if progress is not None and not progress[2]:
            return progress[1]
        src = driver.page_source
        m = re.search(r'\(\s*(\d+)\s*(?:of more than (\d+)\s*)?objects?\s*\)', src)
        if m:
            if m.group(2):  # "5000 of more than 5000"
                return int(m.group(2))
            return int(m.group(1))
    except Exception: pass
    return 0


def _get_grid_count_progress(driver):
    """Return ``(shown, total, is_lower_bound)`` from the top-right counter.

    Windchill renders large asynchronous results as ``N of M objects`` while
    the grid is still filling.  That state must not be mistaken for a stable
    final total merely because two consecutive Selenium polls match.
    """
    try:
        matches = re.findall(
            r'\(\s*([\d,]+)\s+of\s+(more\s+than\s+)?([\d,]+)\s+objects?\s*\)',
            driver.page_source,
            flags=re.IGNORECASE,
        )
        if not matches:
            return None
        shown, lower_bound, total = matches[-1]
        return (
            int(shown.replace(",", "")),
            int(total.replace(",", "")),
            bool(lower_bound),
        )
    except Exception:
        return None


def _grid_total_is_capped(driver):
    """Whether the active page exposes Windchill's 5,000-row count ceiling."""
    try:
        return bool(re.search(
            r'\(\s*5000\s+of\s+more\s+than\s+5000\s+objects?\s*\)',
            driver.page_source,
            flags=re.IGNORECASE,
        ))
    except Exception:
        return False


def _grid_total_is_explicitly_zero(driver):
    """Whether Windchill has rendered a genuine empty-grid total."""
    try:
        return bool(re.search(
            r'\(\s*0\s+objects?\s*\)',
            driver.page_source,
            flags=re.IGNORECASE,
        ))
    except Exception:
        return False


def _get_ready_position_total(driver):
    """Return the Ready queue depth encoded by its highest visible Position.

    Windchill caps the grid header at ``5000 of more than 5000 objects`` for
    large queues.  Ready rows are ordered newest/highest first, and their
    Position column still carries the real queue depth (for example 23,572),
    so it is a better total than the capped header.  Restricting this to parsed
    READY rows also prevents unrelated ``(N objects)`` text elsewhere in the
    page from becoming the KPI.
    """
    try:
        positions = []
        for row in _parse_html(driver.page_source):
            if row.get("status", "").strip().upper() != "READY":
                continue
            value = row.get("position", "").replace(",", "").strip()
            if value.isdigit():
                positions.append(int(value))
        return max(positions, default=0)
    except Exception:
        return 0


def _ready_grid_is_loading(driver):
    """Return whether Windchill is visibly loading the current queue grid."""
    try:
        return bool(driver.execute_script(r"""
            const visible = (el) => {
                if (!el) return false;
                const style = window.getComputedStyle(el);
                const rect = el.getBoundingClientRect();
                return style.display !== 'none' && style.visibility !== 'hidden'
                    && rect.width > 0 && rect.height > 0;
            };
            const candidates = document.querySelectorAll(
                '.x-mask-loading, .x-loading-mask, .x-grid3-load-mask, '
                + '[id$="Mask"], [id$="mask"], [class*="loading"]'
            );
            return Array.from(candidates).some((el) =>
                visible(el) && /\bloading\s*\.{0,3}\s*$/i.test((el.textContent || '').trim())
            );
        """))
    except Exception:
        return False


def _wait_before_ready_total(driver, label):
    """Wait until the Ready grid loader disappears and its total stabilizes.

    Large Ready queues can initially expose only the rendered row count (for
    example, 30) in the header before the server-side total is available.
    Five minutes is a maximum timeout, not a fixed delay.  Return the stable
    header total as soon as the loader is gone and two polls agree.
    """
    if label != "Ready Jobs":
        return None

    from common.utils.wait_timer_banner import show_wait_timer, clear_wait_timer

    timeout = tracker_timing("wvs", "ready_total_settle_wait")
    poll_interval = tracker_timing("wvs", "poll_interval")
    deadline = time.time() + timeout
    previous = None
    stable_polls = 0
    latest_total = 0
    waited_seconds = 0.0
    show_wait_timer(driver, timeout, "Ready Jobs total count")
    try:
        while time.time() < deadline:
            loading = _ready_grid_is_loading(driver)
            header_total = _get_grid_total_count(driver)
            # Position is the authoritative fallback only after Windchill has
            # declared its header count capped.  For ordinary queues, retain
            # the exact top-right object count.
            position_total = (
                _get_ready_position_total(driver)
                if _grid_total_is_capped(driver)
                else 0
            )
            latest_total = position_total or header_total
            row_count = _get_dom_count(driver)
            progress = _get_grid_count_progress(driver)
            state = (latest_total, row_count, progress)

            # ``500 of 5000`` is still loading even if the visible mask has
            # briefly disappeared. ``5000 of 5000`` (or the capped
            # ``5000 of more than 5000`` form) is complete.
            progress_complete = (
                progress is None
                or progress[0] >= progress[1]
            )

            has_result = (
                (latest_total > 0 and row_count > 0)
                or (latest_total == 0 and row_count == 0
                    and _grid_total_is_explicitly_zero(driver))
            )
            minimum_wait_met = (
                latest_total < 5000
                or waited_seconds >= tracker_timing("wvs", "ready_queue_load_wait")
            )
            if (minimum_wait_met and not loading and progress_complete
                    and has_result and state == previous):
                stable_polls += 1
                if stable_polls >= 2:
                    print(
                        f"[WVSQueue] Ready Jobs loader cleared; "
                        f"stable at {latest_total} objects."
                    )
                    return latest_total
            else:
                stable_polls = 0

            previous = state if not loading else None
            time.sleep(poll_interval)
            waited_seconds += poll_interval

        print(
            f"[WVSQueue] Ready Jobs load wait reached {timeout}s; "
            f"using latest total {latest_total}."
        )
        return latest_total or _get_grid_total_count(driver)
    finally:
        clear_wait_timer(driver)

def _is_displayed_safe(driver, el):
    """
    Some msedgedriver builds ship an is_displayed() atom that throws
    'computedStyleCache.set is not a function' instead of returning a bool.
    That exception was landing inside a broad `except Exception: pass`
    around the trigger search below, so real, fully visible dropdown
    triggers silently produced zero matches every run. Falling back to a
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

def _select_filter_once(driver, label):
    try:
        from selenium.webdriver.support.ui import Select
        for sel_el in driver.find_elements(By.TAG_NAME, "select"):
            try:
                sel = Select(sel_el)
                if label in [o.text.strip() for o in sel.options]:
                    sel.select_by_visible_text(label); return True
            except Exception: continue
    except Exception: pass

    # ExtJS commonly renders label text with non-breaking spaces instead of
    # regular spaces. An exact '===' match against a literal "Ready Jobs"
    # (normal space) then silently never matches even though the combo
    # option is right there - normalize both sides the same way JS's \s
    # already treats non-breaking space as whitespace, closing that gap.
    r = driver.execute_script(f"""
        try{{
            if(typeof Ext==='undefined'||!Ext.ComponentQuery) return 'no-extjs';
            var want='{label}'.replace(/\\s+/g,' ').trim();
            var combos=Ext.ComponentQuery.query('combo');
            var seen=[];
            for(var i=0;i<combos.length;i++){{
                var c=combos[i],store=c.getStore?c.getStore():null;
                if(!store) continue;
                var recs=store.getRange();
                for(var j=0;j<recs.length;j++){{
                    var raw=recs[j].get(c.displayField||'text')||'';
                    var txt=raw.replace(/\\s+/g,' ').trim();
                    seen.push(txt);
                    if(txt===want){{
                        c.setValue(recs[j].get(c.valueField||'field1'));
                        c.fireEvent('select',c,recs[j]);
                        return 'ok';
                    }}
                }}
            }} return 'no:'+JSON.stringify(seen);
        }}catch(e){{return 'err:'+e.message;}}
    """)
    if r == "ok": return True
    print(f"[WVSQueue] ExtJS combo query for '{label}': {r}")

    try:
        triggers = [t for t in driver.find_elements(By.CSS_SELECTOR,".x-form-trigger,.x-combo-trigger") if _is_displayed_safe(driver, t)]
        print(f"[WVSQueue] {len(triggers)} visible combo/form trigger(s) found for '{label}'.")
        for trigger in triggers:
            driver.execute_script("arguments[0].click();", trigger)
            time.sleep(0.8)
            items = driver.find_elements(By.CSS_SELECTOR,".x-combo-list-item,.x-boundlist-item")
            item_texts = [it.text.strip() for it in items]
            if item_texts:
                print(f"[WVSQueue] Dropdown items after trigger click: {item_texts}")
            for item, item_text in zip(items, item_texts):
                if item_text == label or item_text.replace(" "," ") == label:
                    driver.execute_script("arguments[0].click();", item); return True
            try: driver.find_element(By.TAG_NAME,"body").click()
            except Exception: pass
    except Exception as e:
        print(f"[WVSQueue] Trigger-click fallback error for '{label}': {e}")
    return False


def _accept_table_view_confirmation(driver, timeout=2.0):
    """Accept only Windchill's criteria-removal confirmation dialog."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            alert = driver.switch_to.alert
            text = str(alert.text or "")
            if "changing the table view" not in text.lower():
                raise RuntimeError(f"Unexpected WVS alert: {text}")
            alert.accept()
            return True
        except RuntimeError:
            raise
        except Exception:
            time.sleep(0.1)
    return False


def _select_filter(driver, label):
    """Select a queue filter and handle retained TEST-profile criteria."""
    # Clear a dialog left by a prior selection before touching the grid.
    if _accept_table_view_confirmation(driver, timeout=0.2):
        _find_wvs_frame(driver)
    try:
        selected = _select_filter_once(driver, label)
    except UnexpectedAlertPresentException:
        # The filter selection succeeded, but Windchill blocked its response
        # until the remembered Search-in-table criteria are removed.
        if not _accept_table_view_confirmation(driver):
            raise
        return True
    if selected:
        _accept_table_view_confirmation(driver)
    return selected

def _wait_filter(driver, timeout):
    deadline = time.time() + timeout
    poll_interval = tracker_timing("wvs", "poll_interval")
    prev, stable_s = -999, 0
    while time.time() < deadline:
        live = _get_dom_count(driver)
        if live == prev: stable_s += poll_interval;
        if stable_s >= 3: return live
        else: stable_s = 0
        prev = live
        time.sleep(tracker_timing("wvs", "poll_interval"))
    return _get_dom_count(driver)

def _parse_html(html):
    soup = BeautifulSoup(html, "lxml")
    records = []
    for row in soup.select("div.x-grid3-row"):
        cells = row.select("div.x-grid3-cell-inner")
        raw   = [c.get_text(strip=True) for c in cells]
        if not any(raw): continue
        status_idx = next((i for i,v in enumerate(raw) if v.strip().upper() in STATUS_WORDS), None)
        if status_idx is None: continue
        def g(i): return raw[i].strip() if 0<=i<len(raw) else ""
        rec = {"position":g(status_idx-4),"queue":g(status_idx-3),"job":g(status_idx-2),
               "status":g(status_idx),"number":g(status_idx+1),"name":g(status_idx+2),
               "version":g(status_idx+3),"context":g(status_idx+4),"user":g(status_idx+5)}
        if rec["queue"] and rec["job"]: records.append(rec)
    return records

def _row_key(r): return f"{r.get('queue','')}|{r.get('job','')}".strip("|")
def _job_id_int(r):
    try: return int(r.get("job","0").replace(",",""))
    except ValueError: return 0

_SCROLL_JS_DOWN = """
var el=document.querySelector('.x-grid3-scroller');
if(!el) return 'no-scroller';
var before=el.scrollTop;
el.scrollTop+=arguments[0];
el.dispatchEvent(new Event('scroll',{bubbles:true}));
return el.scrollTop>before?'moved':'bottom';
"""
_SCROLL_JS_TOP = """
var el=document.querySelector('.x-grid3-scroller');
if(!el) return 'no-scroller';
el.scrollTop=0;
el.dispatchEvent(new Event('scroll',{bubbles:true}));
return 'top';
"""

def _harvest_failed_top(driver, max_rows):
    """
    For Failed Jobs: scroll to TOP first (newest jobs are position 1,2,3...
    shown at top). Read the first max_rows without scrolling down.
    """
    # Scroll to top first
    driver.execute_script(_SCROLL_JS_TOP)
    time.sleep(tracker_timing("wvs", "scroll_pause"))
    seen = {}
    # Read what's visible at the top
    for r in _parse_html(driver.page_source):
        k = _row_key(r)
        if k and k not in seen:
            seen[k] = r
        if len(seen) >= max_rows:
            break
    # Scroll down a bit to get more if needed
    idle, step = 0, 0
    step_px = 200
    while len(seen) < max_rows and idle < 5:
        result = driver.execute_script(_SCROLL_JS_DOWN, step_px)
        time.sleep(tracker_timing("wvs", "scroll_pause"))
        before = len(seen)
        for r in _parse_html(driver.page_source):
            k = _row_key(r)
            if k and k not in seen:
                seen[k] = r
            if len(seen) >= max_rows:
                break
        idle = 0 if len(seen) > before else idle + 1
        if result in ("bottom","no-scroller"):
            break
        step += 1
    return list(seen.values())

def _harvest_all(driver, max_rows):
    """For Ready/Executing: scroll down to get all rows."""
    seen = {}
    info = driver.execute_script("""
        var el=document.querySelector('.x-grid3-scroller');
        if(!el) return null;
        return {sh:el.scrollHeight,ch:el.clientHeight};
    """)
    step_px = (info["ch"] if info else 200) or 200
    idle, step = 0, 0
    while True:
        for r in _parse_html(driver.page_source):
            k = _row_key(r)
            if k and k not in seen: seen[k] = r
        if len(seen) >= max_rows or idle >= 8: break
        result = driver.execute_script(_SCROLL_JS_DOWN, step_px)
        time.sleep(tracker_timing("wvs", "scroll_pause"))
        step += 1
        before = len(seen)
        for r in _parse_html(driver.page_source):
            k = _row_key(r)
            if k and k not in seen: seen[k] = r
        idle = 0 if len(seen) > before else idle + 1
        if result in ("bottom","no-scroller"): break
    return list(seen.values())

def _save_history(queue_list, grid_counts, captured_at=None):
    try:
        os.makedirs(os.path.dirname(WVS_HISTORY_CSV), exist_ok=True)
        write_header = not os.path.exists(WVS_HISTORY_CSV) or os.path.getsize(WVS_HISTORY_CSV) == 0
        with open(WVS_HISTORY_CSV, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=WVS_FIELDNAMES)
            if write_header: writer.writeheader()
            for row in queue_list:
                writer.writerow({k: row.get(k, "") for k in WVS_FIELDNAMES})
        print(f"[WVSQueue] Saved {len(queue_list)} rows")
        from windchill_monitoring.module.wvs_snapshot_counts import save_counts
        # The sidecar is also the durable marker for a successful empty
        # snapshot. CSV cannot represent a capture containing zero rows.
        save_counts(WVS_HISTORY_CSV, captured_at or queue_list[0]['captured_at'], grid_counts)
    except PermissionError: print("[WVSQueue] File locked.")
    except Exception as e: print(f"[WVSQueue] Save error: {e}")

from windchill_monitoring.module.edge_manager import fresh_edge_for_tracker


@fresh_edge_for_tracker(WVS_MONITOR_URL)
def scrape_wvs_queue_live(save_history=True):
    from windchill_monitoring.module.edge_manager import AUTOMATION_LOCK
    if not AUTOMATION_LOCK.acquire(timeout=tracker_timing("wvs", "automation_lock_timeout")):
        raise TimeoutError("Another Windchill browser automation is currently running.")
    try:
        return _scrape_wvs_queue_live_locked(save_history)
    finally:
        AUTOMATION_LOCK.release()


def _scrape_wvs_queue_live_locked(save_history=True):
    all_rows = {}
    grid_counts = {}  # Missing filters are unknown, not zero.
    selected_filters = enabled_wvs_filters()
    if not selected_filters:
        print("[WVSQueue] All queue categories are disabled; nothing to collect.")
        return []
    try:
        driver, monitor_handle = _open_wvs_monitor()
        # A tab left open across scheduler ticks (up to an hour apart) can
        # have a long-stale, possibly session-expired DOM — reusing it as-is
        # let a dead session masquerade as a successful run (0 rows harvested,
        # no error surfaced). Always reloading the URL, whether reusing an
        # existing tab or opening a fresh one, forces a real round-trip: a
        # live session re-renders normally, a dead one redirects to
        # Windchill's login page, which then makes _select_filter() fail
        # loudly downstream instead of a silent empty scrape.
        time.sleep(3)
        # Keep the handle returned when the fresh target was created. Reading
        # current_window_handle here can fail if Edge inherited a closing
        # popup target during debugger attachment.

        # Establish whether the grid/filters live in a child iframe and, if
        # so, stay switched into it — nothing below here re-enters
        # default_content(), so finding it once up front is enough.
        _find_wvs_frame(driver)

        from common.utils.wait_timer_banner import show_wait_timer, clear_wait_timer
        current_filter = _current_filter_label(driver)
        selected_filters = _prioritize_current_filter(
            selected_filters, current_filter
        )

        for label, needs_scroll, max_rows, scroll_dir in selected_filters:
            already_active = current_filter.casefold() == label.casefold()
            if not already_active:
                ok = _select_filter(driver, label)
                if not ok:
                    print(f"[WVSQueue] Could not select '{label}'"); continue
                time.sleep(1)
            filter_wait = tracker_timing("wvs", "filter_timeout")
            show_wait_timer(driver, filter_wait, label)
            try:
                stable_total = _wait_for_filter_stable_count(
                    driver, timeout=filter_wait
                )
            finally:
                clear_wait_timer(driver)
            current_filter = label

            # Windchill calculates large Ready queue totals asynchronously.
            # Wait up to five minutes for the loader to clear and the grid to
            # stabilize, then use the top-right "(N objects)" value.
            settled_total = (
                stable_total
                if label == "Ready Jobs" and stable_total < 5000
                    and not _grid_total_is_capped(driver)
                else _wait_before_ready_total(driver, label)
            )

            # Ready returns the total captured at its stable state. Other
            # filters can be read immediately after their standard wait.
            grid_total = (settled_total if settled_total is not None
                          else _get_grid_total_count(driver))
            print(f"[WVSQueue] '{label}': grid shows {grid_total} objects")

            # Store for KPI
            if "Ready" in label:
                grid_counts["ready"] = grid_total
            elif "Executing" in label:
                grid_counts["executing"] = grid_total
            elif "Failed" in label:
                grid_counts["failed_approx"] = min(max_rows, grid_total)

            # Harvest rows
            if needs_scroll and scroll_dir == "top":
                records = _harvest_failed_top(driver, max_rows=max_rows)
            elif needs_scroll:
                records = _harvest_all(driver, max_rows=max_rows)
            else:
                records = _parse_html(driver.page_source)

            added = 0
            for r in records:
                k = _row_key(r)
                if k and k not in all_rows: all_rows[k] = r; added += 1
            print(f"[WVSQueue] '{label}': {added} rows captured")

    except (InvalidSessionIdException, WebDriverException) as e:
        raise RuntimeError(f"WVS Edge session lost: {e}") from e
    except Exception as e:
        raise RuntimeError(f"WVS queue scrape failed: {e}") from e

    if not grid_counts:
        raise RuntimeError("WVS queue scrape failed: no queue filters could be read.")

    STATUS_ORDER = {"READY":0,"EXECUTING":1,"JOB FAILED":2,"FAILED":2}
    result = sorted(all_rows.values(),
                    key=lambda r:(STATUS_ORDER.get(r.get("status","").upper(),9),-_job_id_int(r)))
    print(f"[WVSQueue] Total: {len(result)} active jobs")
    scraped_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for r in result: r["captured_at"] = scraped_ts
    if save_history:
        _save_history(result, grid_counts, scraped_ts)
    # Attach grid counts to each row so routes can extract them
    if result:
        result[0]["_grid_counts"] = grid_counts
    return result
