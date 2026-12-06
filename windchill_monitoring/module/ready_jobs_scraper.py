"""Ready Jobs application-count scraper for Windchill Monitoring.

This is intentionally separate from ``wvs_queue_scraper``.  The regular WVS
collector owns the detailed dashboard snapshot; this collector captures the
Ready total and queue-name summary used by WM and critical alerts.
"""
from __future__ import annotations

import re
import time

from selenium.common.exceptions import (
    ElementClickInterceptedException,
    StaleElementReferenceException,
    WebDriverException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

from common.tracker_timing_preferences import tracker_timing
from common.utils.links import WINDCHILL_AUTOMATION_URL
from common.utils.monitoring_entities import load_monitoring_entities
from common.utils.wait_timer_banner import (
    clear_wait_timer,
    show_wait_timer,
    wait_with_timer,
)
from windchill_monitoring.module.edge_manager import build_driver, fresh_edge_for_tracker


WVS_JOB_SUMMARY_URL = (
    f"{WINDCHILL_AUTOMATION_URL}/ptc1/wvs/queueMonitorMain"
    "?containerOid=OR:wt.inf.container.OrgContainer:4678&u8=1"
)
APPLICATIONS = (
    "OFFICEQUEUE",
    "CATIAQUEUE",
    "CREOQUEUE",
    "CATIAATB",
    "CATIAHUGEASM",
    "THUMBNAIL",
)
EXCLUDED_QUEUE_SEARCHES = {"CATIAQUEUE/HUGE"}


def configured_applications() -> tuple[str, ...]:
    """Return every admin-managed WVS queue in stable display order.

    ``APPLICATIONS`` remains the compatibility fallback for an unreadable or
    empty preference document.  Both Ready and Executing collectors call this
    at run time, so an admin addition is picked up without a process restart.
    """
    configured = tuple(
        str(row.get("name") or "").strip()
        for row in load_monitoring_entities().get("queues", [])
        if str(row.get("name") or "").strip()
        and str(row.get("name") or "").strip() not in EXCLUDED_QUEUE_SEARCHES
    )
    names = list(APPLICATIONS)
    names.extend(name for name in configured if name not in names)
    return tuple(names)


def thumbnail_first_applications() -> tuple[str, ...]:
    """Return configured searches with THUMBNAIL evaluated first."""
    names = list(configured_applications())
    if "THUMBNAIL" in names:
        names.remove("THUMBNAIL")
        names.insert(0, "THUMBNAIL")
    return tuple(names)


def _visible(driver, element) -> bool:
    try:
        return bool(driver.execute_script(
            "var e=arguments[0],r=e.getBoundingClientRect(),s=getComputedStyle(e);"
            "return r.width>0&&r.height>0&&s.display!='none'&&s.visibility!='hidden';",
            element,
        ))
    except Exception:
        return False


def _switch_to_grid(driver) -> None:
    """Leave the driver in the document containing the WVS grid."""
    driver.switch_to.default_content()
    selector = "div.x-grid3-row, .x-form-trigger, .x-combo-trigger"
    if driver.find_elements(By.CSS_SELECTOR, selector):
        return
    frames = driver.find_elements(By.CSS_SELECTOR, "iframe, frame")
    for frame in frames:
        try:
            driver.switch_to.default_content()
            driver.switch_to.frame(frame)
            if driver.find_elements(By.CSS_SELECTOR, selector):
                return
        except WebDriverException:
            continue
    driver.switch_to.default_content()
    raise RuntimeError("The WVS Job Summary grid was not found.")


def _grid_count(driver) -> int | None:
    progress = _grid_count_progress(driver)
    if progress is not None:
        return progress[1]
    match = re.search(
        r"\(\s*([\d,]+)\s*(?:of more than [\d,]+\s*)?objects?\s*\)",
        driver.page_source,
        flags=re.IGNORECASE,
    )
    return int(match.group(1).replace(",", "")) if match else None


def _grid_count_progress(driver) -> tuple[int, int, bool] | None:
    """Return the last visible ``shown of total`` grid counter."""
    matches = re.findall(
        r"\(\s*([\d,]+)\s+of\s+(more\s+than\s+)?([\d,]+)\s+objects?\s*\)",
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


def _first_position_count(driver) -> int | None:
    """Return the first visible Position value from the active ExtJS grid."""
    value = driver.execute_script(r"""
        const visible = (el) => {
            const s = getComputedStyle(el), r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0 && s.display !== 'none'
                && s.visibility !== 'hidden';
        };
        const grids = Array.from(document.querySelectorAll('.x-grid3'))
            .filter(visible);
        for (const grid of grids) {
            const headers = Array.from(grid.querySelectorAll(
                '.x-grid3-header .x-grid3-hd-inner'
            ));
            const positionIndex = headers.findIndex((header) =>
                /^position$/i.test((header.textContent || '')
                    .replace(/\s+/g, ' ').trim())
            );
            const row = Array.from(grid.querySelectorAll('.x-grid3-row'))
                .find(visible);
            if (!row) continue;
            const cells = Array.from(row.querySelectorAll(
                'td.x-grid3-cell, .x-grid3-cell-inner'
            ));
            if (positionIndex >= 0) {
                const directCells = Array.from(row.querySelectorAll('td.x-grid3-cell'));
                const cell = directCells[positionIndex];
                if (cell) return (cell.textContent || '').trim();
            }
            // Older Windchill themes do not expose header text consistently.
            // Position is the first non-checkbox cell and is a plain integer.
            for (const cell of cells) {
                const text = (cell.textContent || '').replace(/\s+/g, '').trim();
                if (/^[\d,]+$/.test(text)) return text;
            }
        }
        return null;
    """)
    if value is None:
        return None
    match = re.fullmatch(r"\s*([\d,]+)\s*", str(value))
    return int(match.group(1).replace(",", "")) if match else None


def _ready_count(driver, grid_count: int) -> int:
    """Use Position as the true Ready count when the grid counter is capped."""
    if grid_count < 5000:
        return grid_count
    position_count = _first_position_count(driver)
    return max(grid_count, position_count or 0)


def _catia_ready_non_thumbnail_count(driver, total_count: int) -> int:
    """Return CATIA queue work before the first thumbnail-icon row.

    Windchill sorts these Ready results by descending Position.  CATIA's
    regular-job icon rows appear first and thumbnail-icon rows follow.  The
    first thumbnail row's Position is therefore the thumbnail total, leaving
    ``total_count - position`` regular jobs for CATIAQUEUE/CATIAHUGEASM.
    """
    scan_script = r"""
        const visible = (el) => {
            const s = getComputedStyle(el), r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0 && s.display !== 'none'
                && s.visibility !== 'hidden';
        };
        const isThumbnailIcon = (img) => /thumb/i.test([
            img.getAttribute('src') || '',
            img.getAttribute('alt') || '',
            img.getAttribute('title') || '',
            img.getAttribute('ext:qtip') || '',
            img.getAttribute('qtip') || ''
        ].join(' '));
        const grids = Array.from(document.querySelectorAll('.x-grid3'))
            .filter(visible);
        for (const grid of grids) {
            const scroller = grid.querySelector('.x-grid3-scroller') || grid;
            if (arguments[0]) {
                scroller.scrollTop = 0;
                return {position: null, done: false, scrollTop: 0};
            }
            const rows = Array.from(grid.querySelectorAll('.x-grid3-row'));
            for (const row of rows) {
                if (!Array.from(row.querySelectorAll('img')).some(isThumbnailIcon))
                    continue;
                const cells = Array.from(row.querySelectorAll('td.x-grid3-cell'));
                const positionCell = cells.find((cell) =>
                    /(?:^|-)position(?:\s|$)/i.test(cell.className || '')
                );
                const candidates = positionCell ? [positionCell] : cells;
                for (const cell of candidates) {
                    const match = (cell.textContent || '').trim().match(/^([\d,]+)$/);
                    if (match) return {position: match[1], done: true};
                }
            }
            const before = scroller.scrollTop;
            const maximum = Math.max(0, scroller.scrollHeight - scroller.clientHeight);
            if (before >= maximum) return {position: null, done: true};
            // Keep a 30% overlap so a boundary row is never skipped when the
            // ExtJS virtual grid replaces its rendered row set.
            scroller.scrollTop = Math.min(
                maximum, before + Math.max(1, scroller.clientHeight * 0.7)
            );
            return {position: null, done: false, scrollTop: scroller.scrollTop};
        }
        return {position: null, done: true};
    """
    first_thumbnail_position = None
    previous_scroll_top = None
    reset_to_top = True
    while True:
        result = driver.execute_script(scan_script, reset_to_top) or {}
        reset_to_top = False
        if not isinstance(result, dict):
            # Compatibility with simple test/fake drivers.
            first_thumbnail_position = result
            break
        first_thumbnail_position = result.get("position")
        if first_thumbnail_position is not None or result.get("done"):
            break
        scroll_top = result.get("scrollTop")
        if scroll_top == previous_scroll_top:
            break
        previous_scroll_top = scroll_top
        time.sleep(0.1)
    if first_thumbnail_position is None:
        return total_count
    match = re.fullmatch(r"\s*([\d,]+)\s*", str(first_thumbnail_position))
    if not match:
        return total_count
    thumbnail_count = int(match.group(1).replace(",", ""))
    return max(0, total_count - thumbnail_count)


def _adjust_ready_application_count(
    driver, application: str, count: int, thumbnail_count: int
) -> int:
    """Split CATIA icons only when Ready contains thumbnail work."""
    if thumbnail_count <= 0:
        return count
    if application not in {"CATIAQUEUE", "CATIAHUGEASM"}:
        return count
    return _catia_ready_non_thumbnail_count(driver, count)


def _loading(driver) -> bool:
    return bool(driver.execute_script(r"""
        const visible = (el) => {
            const s = getComputedStyle(el), r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0 && s.display !== 'none'
                && s.visibility !== 'hidden';
        };
        return Array.from(document.querySelectorAll(
            '.x-mask-loading,.x-loading-mask,.x-grid3-load-mask,[class*="loading"]'
        )).some((el) => visible(el) && /loading/i.test(el.textContent || ''));
    """))


def _wait_for_stable_count(driver, timeout: float, timing_tracker="wvs_ready_jobs") -> int:
    deadline = time.time() + timeout
    poll = max(0.2, tracker_timing(timing_tracker, "poll_interval"))
    previous = object()
    stable = 0
    while time.time() < deadline:
        count = _grid_count(driver)
        if not _loading(driver) and count is not None and count == previous:
            stable += 1
            if stable >= 2:
                return count
        else:
            stable = 0
        previous = count
        time.sleep(poll)
    raise TimeoutError("The WVS table count did not stabilize.")


def _wait_for_ready_queue_complete(driver, timeout: float, timing_tracker="wvs_ready_jobs") -> int:
    """Wait for Ready loading to finish and its full counter to stabilize."""
    deadline = time.time() + timeout
    poll = max(0.2, tracker_timing(timing_tracker, "poll_interval"))
    previous = object()
    stable = 0
    while time.time() < deadline:
        progress = _grid_count_progress(driver)
        count = _grid_count(driver)
        progress_complete = progress is None or progress[0] >= progress[1]
        if (not _loading(driver) and progress_complete
                and count is not None and count == previous):
            stable += 1
            if stable >= 2:
                return count
        else:
            stable = 0
        previous = count
        time.sleep(poll)
    raise TimeoutError("The Ready Jobs count did not finish loading.")


def _wait_after_queue_search(
    driver,
    application: str,
    timing_tracker="wvs_ready_jobs",
    allow_early_zero: bool = True,
) -> int:
    """Give Windchill time to apply Search-in-table before reading its count."""
    settle_wait = tracker_timing(timing_tracker, "queue_search_settle_wait")
    if not allow_early_zero:
        wait_with_timer(driver, settle_wait, f"{application} search results")
        return _wait_for_stable_count(
            driver, tracker_timing(timing_tracker, "filter_timeout"), timing_tracker
        )
    poll = max(0.2, tracker_timing(timing_tracker, "poll_interval"))
    deadline = time.time() + settle_wait
    show_wait_timer(driver, settle_wait, f"{application} search results")
    try:
        # Empty queues are common, especially in Executing Jobs.  Do not make
        # every empty application pay the full configured settle timer: once
        # Windchill exposes an unloaded, explicit zero result, move directly
        # to the next queue search.
        zero_observations = 0
        zero_poll = min(poll, 0.25)
        while time.time() < deadline:
            count = _grid_count(driver)
            if count == 0 and not _loading(driver):
                zero_observations += 1
                # The previous application can still show zero for a moment
                # after Enter. Confirm it once before treating the new search
                # as empty; this costs only a fraction of a second.
                if zero_observations >= 2:
                    return 0
            else:
                zero_observations = 0
            time.sleep(min(
                zero_poll if zero_observations else poll,
                max(0.0, deadline - time.time()),
            ))
    finally:
        clear_wait_timer(driver)
    return _wait_for_stable_count(
        driver, tracker_timing(timing_tracker, "filter_timeout"), timing_tracker
    )


def _collect_ready_application_counts(
    driver, *, allow_early_zero: bool
) -> list[dict[str, int | str]]:
    """Collect every configured Ready queue, optionally shortening zeros."""
    counts = []
    thumbnail_count = 0
    for application in thumbnail_first_applications():
        _enter_table_search(driver, application)
        count = _ready_count(
            driver,
            _wait_after_queue_search(
                driver,
                application,
                allow_early_zero=allow_early_zero,
            ),
        )
        if application == "THUMBNAIL":
            thumbnail_count = count
        else:
            count = _adjust_ready_application_count(
                driver, application, count, thumbnail_count
            )
        counts.append({"application": application, "ready_jobs": count})
    return counts


def _select_queue_filter(driver, label: str) -> None:
    result = driver.execute_script(r"""
        if (typeof Ext === 'undefined' || !Ext.ComponentQuery) return 'no-ext';
        const wanted = arguments[0];
        for (const combo of Ext.ComponentQuery.query('combo')) {
            const store = combo.getStore && combo.getStore();
            if (!store) continue;
            for (const record of store.getRange()) {
                const text = String(record.get(combo.displayField || 'text') || '')
                    .replace(/\s+/g, ' ').trim();
                if (text === wanted) {
                    combo.setValue(record.get(combo.valueField || 'field1'));
                    combo.fireEvent('select', combo, record);
                    return 'ok';
                }
            }
        }
        return 'not-found';
    """, label)
    if result == "ok":
        return

    # Native-select fallback for alternate Windchill renderings.
    from selenium.webdriver.support.ui import Select
    for element in driver.find_elements(By.TAG_NAME, "select"):
        try:
            select = Select(element)
            if label in [option.text.strip() for option in select.options]:
                select.select_by_visible_text(label)
                return
        except Exception:
            continue

    # Older Windchill/ExtJS builds expose only a trigger plus a floating list;
    # the combo component itself may not be discoverable through ComponentQuery.
    triggers = driver.find_elements(By.CSS_SELECTOR, ".x-form-trigger, .x-combo-trigger")
    for trigger in triggers:
        if not _visible(driver, trigger):
            continue
        driver.execute_script("arguments[0].click();", trigger)
        time.sleep(0.8)
        items = driver.find_elements(By.CSS_SELECTOR, ".x-combo-list-item, .x-boundlist-item")
        for item in items:
            text = re.sub(r"\s+", " ", item.text or "").strip()
            if text == label:
                driver.execute_script("arguments[0].click();", item)
                return
        try:
            driver.find_element(By.TAG_NAME, "body").click()
        except Exception:
            pass
    raise RuntimeError(f"The {label} filter could not be selected.")


def _wait_select_queue_filter(driver, label: str, timing_tracker="wvs_ready_jobs") -> None:
    deadline = time.time() + tracker_timing(timing_tracker, "filter_timeout")
    last_error = None
    while time.time() < deadline:
        try:
            _select_queue_filter(driver, label)
            return
        except RuntimeError as exc:
            last_error = exc
            time.sleep(1)
    raise RuntimeError(f"The {label} filter could not be selected after waiting.") from last_error


def _accept_table_view_confirmation(driver, timeout: float = 2.0) -> bool:
    """Accept Windchill's warning when a queue change clears table search.

    Windchill remembers the ``Search in table`` term in some Edge sessions.
    Changing from Ready to Executing can therefore open a native JavaScript
    confirmation even after navigating to a fresh queue-monitor URL.  An
    unhandled confirmation makes Selenium raise ``UnexpectedAlertPresent``
    and aborts the combined WVS run before its summary is saved.
    """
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


def _select_queue_filter_with_confirmation(driver, label: str, timing_tracker="wvs_ready_jobs") -> None:
    """Select a queue view and complete any criteria-removal confirmation."""
    # Clear a confirmation left behind by a prior WVS collector first.  The
    # selection is retried because accepting that older dialog may only
    # complete the previous view change.
    if _accept_table_view_confirmation(driver, timeout=0.2):
        _switch_to_grid(driver)
    try:
        if timing_tracker == "wvs_ready_jobs":
            _wait_select_queue_filter(driver, label)
        else:
            _wait_select_queue_filter(driver, label, timing_tracker)
    except Exception:
        if not _accept_table_view_confirmation(driver):
            raise
    _accept_table_view_confirmation(driver)


def _search_input(driver):
    # The toolbar has two adjacent searches. The left field searches job logs;
    # only the right field has the exact visible prompt "Search in table".
    element = driver.execute_script(r"""
        const visible = (el) => {
            const s = getComputedStyle(el), r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0 && s.display !== 'none'
                && s.visibility !== 'hidden';
        };
        return Array.from(document.querySelectorAll('input')).find((input) =>
            visible(input)
            && String(input.getAttribute('placeholder') || input.value || '')
                .replace(/\s+/g, ' ').trim().toLowerCase() === 'search in table'
        ) || null;
    """)
    if element:
        return element

    # ExtJS carries the prompt on the component even when the input itself has
    # no useful HTML attributes.
    element = driver.execute_script(r"""
        if (typeof Ext === 'undefined' || !Ext.ComponentQuery) return null;
        for (const field of Ext.ComponentQuery.query('textfield')) {
            const prompt = String(field.emptyText || '')
                .replace(/\s+/g, ' ').trim().toLowerCase();
            if (prompt === 'search in table') {
                return field.inputEl ? field.inputEl.dom : field.el.dom.querySelector('input');
            }
        }
        return null;
    """)
    if element:
        return element

    # Windchill 13 can render emptyText as a separate overlay instead of an
    # input attribute. In that layout the requested table search is the
    # rightmost wide text field in the grid toolbar (the job-log search is to
    # its left). This also reacquires the field after its prompt is replaced
    # by the previous application term.
    element = driver.execute_script(r"""
        const visible = (el) => {
            const s = getComputedStyle(el), r = el.getBoundingClientRect();
            return r.width >= 80 && r.height > 0 && s.display !== 'none'
                && s.visibility !== 'hidden';
        };
        const fields = Array.from(document.querySelectorAll(
            'input[type="text"], input:not([type])'
        )).filter(visible);
        fields.sort((a, b) => b.getBoundingClientRect().right
            - a.getBoundingClientRect().right);
        return fields[0] || null;
    """)
    if element:
        return element
    raise RuntimeError("The Search in table box was not found.")


def _enter_search(element, value: str) -> None:
    # Real keystrokes preserve the keyup/input sequence used by older ExtJS
    # table-search plugins; assigning ``input.value`` directly does not.
    element.click()
    element.send_keys(Keys.CONTROL, "a")
    element.send_keys(value)
    element.send_keys(Keys.ENTER)


def _enter_search_without_click(driver, element, value: str) -> None:
    """Focus an obscured field and type without a Selenium mouse click.

    ExtJS occasionally leaves a transparent loading/mask element above the
    toolbar after the grid itself has stabilized.  A native click is then
    intercepted even though the text field can accept keyboard input.  Keep
    using real key events so the table-search plugin receives its keyup/input
    notifications.
    """
    driver.execute_script(
        "arguments[0].scrollIntoView({block:'center',inline:'nearest'});"
        "arguments[0].focus();",
        element,
    )
    element.send_keys(Keys.CONTROL, "a")
    element.send_keys(value)
    element.send_keys(Keys.ENTER)


def _enter_table_search(driver, value: str, timing_tracker="wvs_ready_jobs") -> None:
    """Wait for transient ExtJS overlays, then enter one queue-name search."""
    deadline = time.time() + tracker_timing(timing_tracker, "filter_timeout")
    poll = max(0.2, tracker_timing(timing_tracker, "poll_interval"))
    last_error = None
    while time.time() < deadline:
        try:
            _enter_search(_search_input(driver), value)
            return
        except ElementClickInterceptedException as exc:
            last_error = exc
            try:
                _enter_search_without_click(driver, _search_input(driver), value)
                return
            except (StaleElementReferenceException, WebDriverException) as fallback_exc:
                last_error = fallback_exc
            time.sleep(poll)
        except StaleElementReferenceException as exc:
            last_error = exc
            time.sleep(poll)
    raise TimeoutError(
        f"The Search-in-table field stayed blocked for {value}."
    ) from last_error


@fresh_edge_for_tracker(WVS_JOB_SUMMARY_URL)
def scrape_ready_jobs_summary() -> dict[str, object]:
    """Return the live top-right Ready total and per-application counts."""
    driver = build_driver()
    driver.get(WVS_JOB_SUMMARY_URL)
    deadline = time.time() + tracker_timing("wvs_ready_jobs", "full_load_timeout")
    while time.time() < deadline:
        try:
            _switch_to_grid(driver)
            break
        except RuntimeError:
            time.sleep(tracker_timing("wvs_ready_jobs", "poll_interval"))
    else:
        raise TimeoutError("The WVS Job Summary page did not load.")

    # The grid shell can appear before ExtJS has populated its filter stores.
    # Stabilize the initial table before attempting to select Ready Jobs.
    _wait_for_stable_count(driver, tracker_timing("wvs_ready_jobs", "full_load_timeout"))
    _select_queue_filter_with_confirmation(driver, "Ready Jobs")
    wait_with_timer(
        driver,
        tracker_timing("wvs_ready_jobs", "ready_queue_load_wait"),
        "Ready Jobs loading",
    )
    # This wait is still required before queue filtering, but its standalone
    # header total is not used for KPI calculation.  The KPI is the strict sum
    # of the per-queue results collected below.
    ready_grid_count = _wait_for_ready_queue_complete(
        driver, tracker_timing("wvs_ready_jobs", "ready_total_settle_wait")
    )
    ready_total = _ready_count(driver, ready_grid_count)

    counts = _collect_ready_application_counts(driver, allow_early_zero=True)
    actual = sum(int(row["ready_jobs"] or 0) for row in counts)
    if actual != ready_total:
        # A shortened zero can observe the prior filter's empty result.  The
        # header total is independent and authoritative, so retry once with
        # the established full settle wait rather than publish a partial KPI.
        counts = _collect_ready_application_counts(driver, allow_early_zero=False)
        actual = sum(int(row["ready_jobs"] or 0) for row in counts)
    return {"actual": actual, "details": counts}


def scrape_ready_job_application_counts() -> list[dict[str, int | str]]:
    """Compatibility API returning only the Ready application rows."""
    return scrape_ready_jobs_summary()["details"]


