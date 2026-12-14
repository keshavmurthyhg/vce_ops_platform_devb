"""Recheck suspicious DCN sequence gaps produced by daily automation.

When a recent daily summary reports more than ten skipped DCNs, this module
finds the newest such row and uses the preceding chronological checkpoint and
the current date as an exact, inclusive recovery window. This is important
when a newer, smaller gap exists: inspecting only the first dashboard row
would otherwise leave the older oversized gap permanently unrecovered.
"""
from __future__ import annotations

from datetime import date
import time

from dcn_analytics.module.logic.dcn_saved_search_scraper import run_dcn_saved_search
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.common.exceptions import StaleElementReferenceException

LARGE_SEQUENCE_GAP_THRESHOLD = 10


def _js_click(driver, element):
    """Click a Windchill control, falling back to DOM click when needed."""
    try:
        element.click()
    except Exception:
        driver.execute_script("arguments[0].click();", element)


def _wait_for_element(driver, script, *, timeout=30, label="Windchill control"):
    """Wait for a DOM lookup without depending on the removed automation module."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        element = driver.execute_script(script)
        if element is not None:
            return element
        time.sleep(0.25)
    raise RuntimeError(f"{label} did not load")


def _open_advanced_search(driver):
    """Open Windchill's Advanced Search form in the existing debug session."""
    drawer_is_open = bool(driver.execute_script(r"""
const tab=document.getElementById('object_search_navigation__advancedNavigation');
if(!tab) return false;
const rect=tab.getBoundingClientRect(), style=getComputedStyle(tab);
return rect.width>0 && rect.height>0 && style.display!=='none' && style.visibility!=='hidden';
"""))
    if not drawer_is_open:
        drawer = _wait_for_element(
            driver,
            "return document.getElementById('object_search_navigation_nav');",
            label="Windchill Search drawer",
        )
        _js_click(driver, drawer)

    _wait_for_element(driver, r"""
const element=document.getElementById('object_search_navigation__advancedNavigation');
if(!element) return null;
const rect=element.getBoundingClientRect(), style=getComputedStyle(element);
return rect.width>0 && rect.height>0 && style.display!=='none' && style.visibility!=='hidden'
  ? element : null;
""", label="Windchill Advanced Search tab")

    activated = driver.execute_script(r"""
const panel=window.Ext && Ext.getCmp('object_search_navigation');
const tab=window.Ext && Ext.getCmp('advancedNavigation');
if(!panel || !tab) return false;
panel.setActiveTab(tab);
return Boolean(panel.activeTab && panel.activeTab.id === 'advancedNavigation');
""")
    if not activated:
        raise RuntimeError("Windchill could not activate the Advanced Search tab")

    has_keyword = driver.execute_script(
        "return !!document.getElementById('keywordkeywordField_SearchTextBox')"
    )
    if not has_keyword:
        restart = driver.execute_script(
            "const box=document.getElementById('startNewSearchLink') || "
            "document.getElementById('editSearchCriteriaLink');"
            "return box && (box.querySelector('a') || box)"
        )
        if restart is not None:
            _js_click(driver, restart)

    return _wait_for_element(driver, r"""
const root=document.getElementById('advancedNavigation-contentDiv');
const keyword=document.getElementById('keywordkeywordField_SearchTextBox');
if(!root || !keyword) return null;
const rect=keyword.getBoundingClientRect(), style=getComputedStyle(keyword);
return rect.width>0 && rect.height>0 && style.display!=='none' && style.visibility!=='hidden'
  ? root : null;
""", timeout=60, label="Windchill Advanced Search form")


def _add_created_on_criterion(driver, date_from, date_to, timeout=30):
    """Select Created On through Windchill's editable attribute dropdown."""
    def input_value(field):
        # Selenium 4.39's bundled getAttribute helper is incompatible with
        # newer Edge builds (BOOLEAN_PROPERTIES.has). Reading the live DOM
        # property directly also reflects text entered into this editable
        # autocomplete, unlike the static HTML value attribute.
        return str(driver.execute_script("return arguments[0].value || '';", field) or "")

    deadline = time.time() + timeout
    combo = None
    while time.time() < deadline and combo is None:
        fields = driver.find_elements(By.CSS_SELECTOR, "input[id^='combo-qBAttributeTD-']")
        combo = next(
            (field for field in fields if input_value(field) == "Name"),
            fields[0] if fields else None,
        )
        if combo is None:
            time.sleep(0.5)
    if combo is None:
        raise RuntimeError("Advanced Search attribute dropdown was not available")

    typed = False
    for _ in range(4):
        try:
            combo.click()
            # Selecting Change Notice can asynchronously rebuild the default
            # criteria rows. Reacquire the live Name field after focus.
            fields = driver.find_elements(By.CSS_SELECTOR, "input[id^='combo-qBAttributeTD-']")
            combo = next(
                (field for field in fields if input_value(field) == "Name"),
                fields[0] if fields else combo,
            )
            combo.send_keys(Keys.CONTROL, "a")
            combo.send_keys("Created On")
            typed = True
            break
        except StaleElementReferenceException:
            time.sleep(0.5)
            fields = driver.find_elements(By.CSS_SELECTOR, "input[id^='combo-qBAttributeTD-']")
            combo = next(
                (field for field in fields if input_value(field) == "Name"),
                fields[0] if fields else None,
            )
            if combo is None:
                continue
    if not typed:
        raise RuntimeError("Advanced Search Created On field kept refreshing during entry")
    # Prefer the ExtJS component API. Setting/typing the visible input alone
    # does not commit the attribute; onSelect does and triggers Windchill to
    # replace the value field with the Choose Date Range controls.
    committed = False
    component_deadline = time.time() + 8
    while time.time() < component_deadline and not committed:
        committed = bool(driver.execute_script("""
const input=[...document.querySelectorAll('input[id^="combo-qBAttributeTD-"]')]
  .find(node => (node.value || '').trim() === 'Created On');
if(!input || !window.Ext || !Ext.getCmp) return false;
const combo=Ext.getCmp(input.id);
if(!combo || !combo.store) return false;
let chosen=null, chosenIndex=-1;
combo.store.each(function(record, index) {
  if(chosen) return;
  const values=Object.values(record.data || {}).map(value => String(value || ''));
  if(values.some(value => value.trim() === 'Created On')) {
    chosen=record;
    chosenIndex=index;
  }
});
if(!chosen) return false;
combo.onSelect(chosen, chosenIndex);
combo.collapse();
return true;
"""))
        if not committed:
            time.sleep(0.25)
    # Windchill's ExtJS autocomplete changes the visible input text before it
    # commits the underlying attribute. Select the real dropdown option as
    # soon as it appears; only then wait for the date widget to render.
    suggestion = None
    suggestion_deadline = time.time() + 8
    while not committed and time.time() < suggestion_deadline and suggestion is None:
        suggestion = driver.execute_script("""
return [...document.querySelectorAll('.x-combo-list-item')].find(item =>
  (item.textContent || '').trim().startsWith('Created On') &&
  getComputedStyle(item).display !== 'none' &&
  getComputedStyle(item).visibility !== 'hidden'
) || null;
""")
        if suggestion is None:
            time.sleep(0.2)
    if committed:
        pass
    elif suggestion is not None:
        driver.execute_script("""
const item=arguments[0];
for(const type of ['mousedown','mouseup','click']) {
  item.dispatchEvent(new MouseEvent(type, {bubbles:true, cancelable:true, view:window}));
}
""", suggestion)
    else:
        # Keyboard commit remains a fallback for Windchill themes that do not
        # expose the ExtJS suggestion item as a normal DOM node.
        fields = driver.find_elements(By.CSS_SELECTOR, "input[id^='combo-qBAttributeTD-']")
        current = next(
            (field for field in fields if input_value(field).strip() == "Created On"),
            None,
        )
        if current is None:
            raise RuntimeError("Created On autocomplete selection disappeared")
        current.send_keys(Keys.ARROW_DOWN)
        current.send_keys(Keys.ENTER)

    # Selection rebuilds the query row asynchronously. Give Choose Date Range
    # a full five seconds to render before its first readiness check.
    time.sleep(5)

    selected = False
    render_deadline = time.time() + timeout
    while time.time() < render_deadline:
        # Enter replaces the entire Angular query row, so the element used for
        # typing is intentionally stale. Reacquire the rebuilt field before
        # checking that the autocomplete choice was committed.
        fields = driver.find_elements(By.CSS_SELECTOR, "input[id^='combo-qBAttributeTD-']")
        selected = any(input_value(field).strip() == "Created On" for field in fields)
        controls_ready = driver.execute_script(
            "return Boolean(document.querySelector("
            "'select[id^=\"thePersistInfo__DOT__createStamp\"]' + "
            "'[id$=\"_SearchDateSinceCombo\"]'));"
        )
        if selected and controls_ready:
            return
        time.sleep(0.5)
    raise RuntimeError("Advanced Search Created On criterion could not be selected")


def submit_failed_dates_advanced_search(driver, date_from, date_to):
    """Build and submit a fresh Change Notice search, never a saved search."""
    from dcn_analytics.module.logic.dcn_saved_search_scraper import (
        _submit_created_on_date_window,
    )

    root = _open_advanced_search(driver)
    all_types = driver.find_elements(By.ID, "wt.fc.Persistable")
    if all_types and all_types[0].is_selected():
        _js_click(driver, all_types[0])

    selected = driver.execute_script("""
const picker=document.getElementById('typePickerItems');
return picker ? [...picker.querySelectorAll('input[type=checkbox]:checked')] : [];
""") or []
    for checkbox in selected:
        _js_click(driver, checkbox)

    change_notice = None
    type_deadline = time.time() + 20
    while time.time() < type_deadline and change_notice is None:
        for element_id in ("wt.change2.WTChangeOrder2", "WCTYPE|wt.change2.WTChangeOrder2"):
            matches = driver.find_elements(By.ID, element_id)
            if matches:
                change_notice = matches[0]
                break
        if change_notice is not None:
            break
        change_notice = driver.execute_script("""
const root=arguments[0];
for(const label of [...root.querySelectorAll('label,span,div,td')]) {
  if((label.textContent||'').trim() !== 'Change Notice') continue;
  if(label.htmlFor && document.getElementById(label.htmlFor)) return document.getElementById(label.htmlFor);
  let node=label;
  for(let i=0;node && node!==root && i<5;i++,node=node.parentElement) {
    const boxes=node.querySelectorAll('input[type=checkbox]');
    if(boxes.length===1) return boxes[0];
  }
}
return null;
""", root)
        if change_notice is None:
            time.sleep(0.5)
    if change_notice is None:
        raise RuntimeError("Advanced Search Type 'Change Notice' was not found")
    if not change_notice.is_selected():
        _js_click(driver, change_notice)
    if not change_notice.is_selected():
        raise RuntimeError("Advanced Search Type 'Change Notice' could not be selected")

    _add_created_on_criterion(driver, date_from, date_to)

    all_contexts = None
    deadline = time.time() + 15
    while time.time() < deadline and all_contexts is None:
        all_contexts = driver.execute_script("""
return document.getElementById('all_contexts') ||
  [...document.querySelectorAll('label,span,div,td')].reduce((found, label) => {
    if(found || (label.textContent||'').trim() !== 'All Contexts') return found;
    if(label.htmlFor) return document.getElementById(label.htmlFor);
    return label.parentElement?.querySelector('input[type=checkbox]') || null;
  }, null);
""")
        if all_contexts is None:
            time.sleep(0.5)
    if all_contexts is None:
        raise RuntimeError("Advanced Search All Contexts checkbox was not found")
    if not all_contexts.is_selected():
        _js_click(driver, all_contexts)
    if not all_contexts.is_selected():
        raise RuntimeError("Advanced Search All Contexts could not be selected")
    # The fresh form exposes the same Created On query-builder controls.  This
    # helper enters the exact dates and submits the bottom Search control.
    _submit_created_on_date_window(driver, date_from, date_to, timeout=30)


def large_gap_recovery_window(
    daily_summary,
    threshold=LARGE_SEQUENCE_GAP_THRESHOLD,
    current_date=None,
):
    """Return the checkpoint before the newest oversized gap through today.

    Dashboard rows are newest-first.  The oversized gap is not necessarily in
    row zero: a later normal-sized gap can appear above an unresolved large
    one.  For the selected row, the following row is its older chronological
    checkpoint.  If no older row exists, start on the gap row's own date.
    """
    if not daily_summary:
        return None
    try:
        from datetime import datetime

        def parse(value):
            text = str(value)
            try:
                return date.fromisoformat(text)
            except ValueError:
                return datetime.strptime(text, "%d-%b-%Y").date()

        gap_index = next(
            index
            for index, row in enumerate(daily_summary)
            if int(row.get("Sequence Skipped", 0)) > threshold
        )
        checkpoint_index = min(gap_index + 1, len(daily_summary) - 1)
        start = parse(daily_summary[checkpoint_index]["Date"])
        end = parse(current_date) if current_date is not None else date.today()
    except (KeyError, StopIteration, TypeError, ValueError):
        return None
    if start > end:
        return None
    return start.isoformat(), end.isoformat()


def collect_failed_dates_data(last_successful_date, current_date=None, *, save_history=True):
    """Collect and merge DCNs in an inclusive failed-run recovery window."""
    start = date.fromisoformat(str(last_successful_date))
    end = date.fromisoformat(str(current_date or date.today().isoformat()))
    if start > end:
        return {
            "success": False,
            "job": "catchup",
            "count": 0,
            "new_count": 0,
            "message": f"Invalid DCN recovery window: {start} is after {end}.",
        }

    return run_dcn_saved_search(
        "catchup",
        save_history=save_history,
        date_from=start.isoformat(),
        date_to=end.isoformat(),
        saved_search_job_key="full_range",
        direct_advanced_search=True,
    )


def recheck_large_daily_gap(*, threshold=LARGE_SEQUENCE_GAP_THRESHOLD):
    """Inspect the dashboard and recover the newest oversized daily gap."""
    from dcn_analytics.module.services.dashboard_service import load_dashboard_data

    dashboard = load_dashboard_data()
    if not dashboard.get("success"):
        return {
            "success": False, "job": "catchup", "count": 0, "new_count": 0,
            "message": f"Could not inspect DCN sequence gaps: {dashboard.get('message', 'unknown error')}",
        }
    window = large_gap_recovery_window(dashboard.get("daily_summary", []), threshold)
    if window is None:
        return {
            "success": True, "skipped": True, "job": "catchup", "count": 0,
            "new_count": 0, "message": "No daily sequence gap above 10 DCNs.",
        }
    return collect_failed_dates_data(window[0], window[1])


# Clear alias for callers that treat this module like the other scrapers.
run_dcn_failed_dates_scraper = collect_failed_dates_data
