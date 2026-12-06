"""DEVA-only Change Task wizard navigation.

Keep this implementation conservative: it preserves the navigation sequence
that was live-validated on DEVA and is not changed for QA/TEST differences.
"""

import time

from selenium.common.exceptions import StaleElementReferenceException, WebDriverException
from selenium.webdriver.common.action_chains import ActionChains

from common.tracker_timing_preferences import tracker_timing


ENVIRONMENT = "DEVA"


def require_task_wizard(driver):
    text = driver.execute_script("return document.body ? document.body.innerText : ''")
    if "New Change Task" not in text:
        raise RuntimeError("The New Change Task wizard is not open")


def open_step(driver, label):
    from Windchill_automation.module import wc_change_task as shared
    timeout = tracker_timing("windchill_automation", "wizard_step_ready_timeout")
    deadline = time.time() + timeout
    element = None
    while time.time() < deadline:
        element = shared._wizard_step_control(driver, label)
        if element is None:
            element = shared._enabled_wizard_button(driver, "Next")
        if element is not None:
            break
        time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    if element is None:
        raise RuntimeError(f"Change Task wizard Next button was not found for '{label}'")
    click_step_navigation(driver, label, element)
    shared._wait_for_step_ready(driver, label, timeout, retry_next=True)


def click_step_navigation(driver, label, initial=None):
    from Windchill_automation.module import wc_change_task as shared
    candidate = initial
    for _ in range(3):
        if candidate is None:
            candidate = shared._wizard_step_control(driver, label)
            if candidate is None:
                candidate = shared._enabled_wizard_button(driver, "Next")
        if candidate is None:
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
            continue
        try:
            driver.execute_script(
                "arguments[0].scrollIntoView({block:'nearest',inline:'nearest'})", candidate
            )
            candidate.click()
            return
        except (StaleElementReferenceException, WebDriverException):
            candidate = None
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    raise RuntimeError(f"Change Task wizard control became stale while opening '{label}'")

