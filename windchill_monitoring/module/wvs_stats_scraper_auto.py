"""Automatic WVS Job Statistics scraper.

Kept separate from ``wvs_stats_scraper.py`` so the manual-click implementation
remains available as an immediate rollback.
"""
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from selenium.webdriver.common.by import By
from common.tracker_timing_preferences import tracker_timing

from windchill_monitoring.module.wvs_stats_scraper import (
    WVS_MONITOR_URL,
    _build_driver,
    parse_stats_from_frame,
    save_worker_history,
)

RESULT_WAIT_SECONDS = 60
POPUP_WAIT_SECONDS = 20
JOB_SUMMARY_SETTLE_SECONDS = 10
STATS_PAGE_SETTLE_SECONDS = 10


def _close_existing_stats_popups(driver):
    """Close every pre-existing Job Statistics popup before this run."""
    original_handle = None
    try:
        original_handle = driver.current_window_handle
    except Exception:
        pass

    closed = []
    for handle in list(driver.window_handles):
        try:
            driver.switch_to.window(handle)
            url = driver.current_url or ""
            title = driver.title or ""
            if "edrpubstat" in url.lower() or "job statistics" in title.lower():
                driver.close()
                closed.append(handle)
        except Exception:
            continue

    remaining = list(driver.window_handles)
    if remaining:
        restore = original_handle if original_handle in remaining else remaining[0]
        driver.switch_to.window(restore)
    return closed


def _open_fresh_job_summary_tab(driver):
    """Open a dedicated WVS Job Summary tab for this collection run.

    Worker-stat collection must not reuse a Job Summary tab. Selenium's
    new-window command gives this run an unambiguous parent handle.
    """
    driver.switch_to.new_window("tab")
    monitor_handle = driver.current_window_handle
    try:
        driver.get(WVS_MONITOR_URL)

        deadline = time.time() + tracker_timing("worker", "popup_timeout")
        while time.time() < deadline:
            try:
                ready = driver.execute_script("return document.readyState")
                if "queueMonitorMain" in (driver.current_url or "") and ready == "complete":
                    return monitor_handle
            except Exception:
                pass
            time.sleep(0.5)
        raise RuntimeError("New WVS Job Summary tab did not finish loading")
    except Exception:
        # new_window() creates an about:blank tab before navigation.  If the
        # navigation or readiness wait fails, the caller never receives its
        # handle and therefore cannot clean it up in its normal finally block.
        try:
            if monitor_handle in driver.window_handles:
                driver.switch_to.window(monitor_handle)
                driver.close()
        except Exception:
            pass
        raise


def _close_collection_windows(driver, stats_handle, monitor_handle):
    """Close this run's popup and Job Summary tab, preserving other tabs.

    Closing the final Edge tab also terminates the WebDriver session.  That is
    a valid cleanup outcome, so do not let the resulting ``invalid session
    id`` turn an already parsed and saved collection into a failed request.
    """
    for handle in (stats_handle, monitor_handle):
        try:
            if handle in driver.window_handles:
                driver.switch_to.window(handle)
                driver.close()
        except Exception as exc:
            print(f"[WVSStatsAuto] Could not close collection window {handle}: {exc}")

    try:
        remaining = list(driver.window_handles)
        if remaining:
            driver.switch_to.window(remaining[0])
    except Exception as exc:
        print(f"[WVSStatsAuto] Collection windows closed with no Edge session remaining: {exc}")


def _save_empty_result_debug(driver, stats_handle):
    """Persist popup/frame HTML and a screenshot when parsing finds no rows."""
    try:
        driver.switch_to.window(stats_handle)
        debug_dir = os.path.join("data", "debug")
        os.makedirs(debug_dir, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        driver.switch_to.default_content()
        driver.save_screenshot(os.path.join(debug_dir, f"worker_stats_empty_{stamp}.png"))
        contexts = list(_document_contexts(driver))
        for context in contexts:
            _switch_to_context(driver, context)
            suffix = "main" if context is None else f"frame_{context}"
            with open(os.path.join(debug_dir, f"worker_stats_empty_{stamp}_{suffix}.html"),
                      "w", encoding="utf-8") as output:
                output.write(driver.page_source)
        driver.switch_to.default_content()
        print(f"[WVSStatsAuto] Empty-result debug saved with stamp {stamp}.")
    except Exception as exc:
        print(f"[WVSStatsAuto] Could not save empty-result debug: {exc}")


def _element_is_visible(element):
    try:
        return element.is_displayed()
    except Exception:
        return True


def _document_contexts(driver):
    """Yield top document followed by each current first-level frame."""
    driver.switch_to.default_content()
    yield None
    try:
        frame_count = len(driver.find_elements(By.CSS_SELECTOR, "iframe, frame"))
    except Exception:
        frame_count = 0
    for index in range(frame_count):
        yield index


def _switch_to_context(driver, frame_index):
    driver.switch_to.default_content()
    if frame_index is not None:
        frames = driver.find_elements(By.CSS_SELECTOR, "iframe, frame")
        driver.switch_to.frame(frames[frame_index])


def _click_label_anywhere(driver, label, preferred_context=None):
    """Click a visible ExtJS/HTML control by label in any document context."""
    contexts = []
    if preferred_context is not None:
        contexts.append(preferred_context)
    contexts.extend(c for c in _document_contexts(driver) if c not in contexts)
    xpath = f"//*[normalize-space(text())={label!r} or normalize-space(@value)={label!r}]"
    for context in contexts:
        try:
            _switch_to_context(driver, context)
            for element in driver.find_elements(By.XPATH, xpath):
                if not _element_is_visible(element):
                    continue
                # Windchill labels are often spans inside ExtJS anchors/menu
                # items. Click the nearest interactive wrapper when present.
                clicked = driver.execute_script("""
                    const leaf = arguments[0];
                    const target = leaf.closest(
                        'a,button,input,[role="button"],.x-btn,.x-menu-item'
                    ) || leaf;
                    target.scrollIntoView({block:'center', inline:'nearest'});
                    target.click();
                    return true;
                """, element)
                if clicked:
                    return context
        except Exception:
            continue
    driver.switch_to.default_content()
    return False


def _open_stats_popup_auto(driver, monitor_handle):
    """Open Actions -> Job Statistics across Windchill document frames."""
    driver.switch_to.window(monitor_handle)

    # Keep this delay immediately adjacent to the Actions click. Putting it in
    # the tab-opening helper made the runtime ordering difficult to guarantee
    # and verify when control moved between helpers.
    print(
        f"[WVSStatsAuto] Fresh Job Summary tab ready; waiting "
        f"{tracker_timing('worker', 'job_summary_settle_wait'):g}s before clicking Actions..."
    )
    from common.utils.wait_timer_banner import show_wait_timer, clear_wait_timer
    job_summary_wait = tracker_timing("worker", "job_summary_settle_wait")
    show_wait_timer(driver, job_summary_wait, "Job Summary")
    try:
        time.sleep(job_summary_wait)
    finally:
        clear_wait_timer(driver)

    before = set(driver.window_handles)
    actions_context = False
    actions_deadline = time.time() + tracker_timing("worker", "popup_timeout")
    while time.time() < actions_deadline and actions_context is False:
        actions_context = _click_label_anywhere(driver, "Actions")
        if actions_context is False:
            time.sleep(0.5)
    if actions_context is False:
        raise RuntimeError("Actions menu was not found on the WVS monitor")

    deadline = time.time() + 10
    job_clicked = False
    while time.time() < deadline and not job_clicked:
        job_clicked = _click_label_anywhere(
            driver, "Job Statistics", preferred_context=actions_context
        ) is not False
        if not job_clicked:
            time.sleep(0.5)
    if not job_clicked:
        raise RuntimeError("Job Statistics was not found after opening Actions")

    deadline = time.time() + tracker_timing("worker", "popup_timeout")
    while time.time() < deadline:
        new_handles = set(driver.window_handles) - before
        if new_handles:
            handle = new_handles.pop()
            driver.switch_to.window(handle)
            # A Chromium window handle exists while the popup is still blank.
            # Do not start the requested five-second delay until the actual
            # Job Statistics JSP has completely loaded.
            ready_deadline = time.time() + tracker_timing("worker", "popup_timeout")
            while time.time() < ready_deadline:
                try:
                    url = driver.current_url or ""
                    ready = driver.execute_script("return document.readyState")
                    if "edrpubstatisticsmain" in url and ready == "complete":
                        return handle
                except Exception:
                    pass
                time.sleep(0.5)
            raise RuntimeError("Job Statistics popup did not finish loading")
        time.sleep(0.5)
    return None


def _click_display_summary(driver):
    """Click Display Summary Statistics in the document or a child frame."""
    # Prefer a genuine click on the exact legacy JSP button after PTC.onReady.
    # Match the working TEST implementation: use the native button click after
    # PTC.onReady has completed, without moving or foregrounding the window.
    try:
        driver.switch_to.default_content()
        driver.switch_to.frame(driver.find_element(By.NAME, "pubstatisticswiz"))
        ready = driver.execute_script("""
            return document.readyState === 'complete' &&
                   typeof window.displaytable === 'function' &&
                   document.getElementById('fromDate') &&
                   document.getElementById('toDate');
        """)
        if ready:
            button = driver.find_element(By.ID, "addVisVetoWiz:SubmitButton")
            button.click()
            driver.switch_to.default_content()
            return True
    except Exception:
        driver.switch_to.default_content()

    xpath = (
        "//input[translate(@value, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', "
        "'abcdefghijklmnopqrstuvwxyz')='display summary statistics'] | "
        "//button[normalize-space(.)='Display Summary Statistics'] | "
        "//a[normalize-space(.)='Display Summary Statistics'] | "
        "//*[@role='button' and normalize-space(.)='Display Summary Statistics']"
    )
    driver.switch_to.default_content()
    contexts = [None]
    try:
        contexts.extend(driver.find_elements(By.CSS_SELECTOR, "iframe, frame"))
    except Exception:
        pass

    for frame in contexts:
        try:
            driver.switch_to.default_content()
            if frame is not None:
                driver.switch_to.frame(frame)
            for element in driver.find_elements(By.XPATH, xpath):
                if not _element_is_visible(element):
                    continue
                try:
                    element.click()
                except Exception:
                    driver.execute_script("arguments[0].click();", element)
                driver.switch_to.default_content()
                return True
        except Exception:
            continue

    driver.switch_to.default_content()
    return False


def _set_report_date_window(driver, stats_handle, now=None):
    """Set both worker report dates to the current CET/CEST calendar date."""
    cet = ZoneInfo("Europe/Berlin")
    current = now or datetime.now(cet)
    if current.tzinfo is not None:
        current = current.astimezone(cet)
    date_value = current.strftime("%Y-%m-%d")
    driver.switch_to.window(stats_handle)
    for context in _document_contexts(driver):
        try:
            _switch_to_context(driver, context)
            from_fields = driver.find_elements(By.ID, "fromDate")
            to_fields = driver.find_elements(By.ID, "toDate")
            if not from_fields or not to_fields:
                continue
            values = driver.execute_script("""
                const fromField = arguments[0];
                const toField = arguments[1];
                const setValue = (field, value) => {
                    const setter = Object.getOwnPropertyDescriptor(
                        window.HTMLInputElement.prototype, 'value'
                    ).set;
                    setter.call(field, value);
                    field.dispatchEvent(new Event('input', {bubbles: true}));
                    field.dispatchEvent(new Event('change', {bubbles: true}));
                    field.dispatchEvent(new Event('blur', {bubbles: true}));
                };
                setValue(fromField, arguments[2]);
                setValue(toField, arguments[3]);
                return [fromField.value, toField.value];
            """, from_fields[0], to_fields[0], date_value, date_value)
            driver.switch_to.default_content()
            if values == [date_value, date_value]:
                print(f"[WVSStatsAuto] Date window set: {date_value} -> {date_value}")
                return True
        except Exception:
            continue
    driver.switch_to.default_content()
    return False


def scrape_worker_stats_auto(driver=None, result_wait=None):
    """Use a new Job Summary tab to collect and save Job Statistics."""
    driver = driver or _build_driver()
    # Do not create any automation tabs while Edge is starting or while the
    # user is entering credentials. Normalize to one persistent Windchill tab
    if result_wait is None:
        result_wait = tracker_timing("worker", "result_wait")
    # and wait for that authenticated session first.
    from windchill_monitoring.module.edge_manager import wait_for_windchill_credentials
    wait_for_windchill_credentials(driver)
    _close_existing_stats_popups(driver)
    monitor_handle = _open_fresh_job_summary_tab(driver)
    stats_handle = None
    try:
        stats_handle = _open_stats_popup_auto(driver, monitor_handle)
        if not stats_handle:
            raise RuntimeError("Could not open Actions -> Job Statistics")

        driver.switch_to.window(stats_handle)
        # The JSP renders its controls before PTC.onReady finishes wiring the
        # popup. Even after document.readyState is complete, allow Windchill's
        # client-side initialization to finish before submitting the form.
        print(
            f"[WVSStatsAuto] Job Statistics loaded; waiting "
            f"{tracker_timing('worker', 'stats_page_settle_wait'):g}s before requesting summary statistics..."
        )
        from common.utils.wait_timer_banner import wait_with_timer
        stats_page_wait = tracker_timing("worker", "stats_page_settle_wait")
        wait_with_timer(driver, stats_page_wait, "Initializing")
        if not _set_report_date_window(driver, stats_handle):
            raise RuntimeError("Could not set Job Statistics date window")
        deadline = time.time() + tracker_timing("worker", "popup_timeout")
        clicked = False
        while time.time() < deadline and not clicked:
            clicked = _click_display_summary(driver)
            if not clicked:
                time.sleep(0.5)
        if not clicked:
            raise RuntimeError("Display Summary Statistics button was not found")

        print(f"[WVSStatsAuto] Display Summary Statistics clicked; waiting {result_wait}s for results...")
        wait_with_timer(driver, result_wait, "Statistics")
        summary, workers = parse_stats_from_frame(driver, stats_handle)
        if workers:
            save_worker_history(workers)
            print(f"[WVSStatsAuto] Captured {len(workers)} worker rows.")
        else:
            print("[WVSStatsAuto] Statistics loaded, but no worker rows were found.")
            _save_empty_result_debug(driver, stats_handle)
        return summary, workers
    finally:
        # Never strand the Job Summary tab or statistics popup after parsing
        # errors; repeated KPI clicks must begin from one clean landing tab.
        _close_collection_windows(driver, stats_handle, monitor_handle)


__all__ = ["scrape_worker_stats_auto"]
