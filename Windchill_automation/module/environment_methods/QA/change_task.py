"""QA-only Change Task wizard navigation.

QA replaces its modal iframe during step transitions. All controls are
therefore reacquired from the live window/frame, and sequential navigation uses
the footer Next button rather than QA's informational step labels.
"""

import time

from selenium.common.exceptions import StaleElementReferenceException, WebDriverException
from selenium.webdriver.common.by import By

from common.tracker_timing_preferences import tracker_timing


ENVIRONMENT = "QA"


def _is_change_task_body(text):
    """Distinguish the DCT editor from the outer 'New Change Task' button."""
    normalized = " ".join(str(text or "").split()).casefold()
    return (
        "new change task" in normalized
        and "participant list" in normalized
        and "select affected/resulting objects" in normalized
    )


def require_task_wizard(driver):
    from Windchill_automation.module import wc_change_task as shared
    timeout = tracker_timing("windchill_automation", "wizard_step_ready_timeout")
    deadline = time.time() + timeout
    original = driver.current_window_handle
    # The caller normally already entered the modal DCT frame. Check that
    # context first; switching windows would reset Selenium to the outer CN.
    try:
        current_text = driver.execute_script(
            "return document.body ? document.body.innerText : ''"
        )
        if _is_change_task_body(current_text):
            return
    except WebDriverException:
        pass
    with shared._workflow_wait(driver, timeout, "QA: locating New Change Task wizard"):
        while time.time() < deadline:
            handles = list(driver.window_handles)
            ordered = ([original] if original in handles else []) + [
                handle for handle in reversed(handles) if handle != original
            ]
            for handle in ordered:
                try:
                    driver.switch_to.window(handle)
                    driver.switch_to.default_content()
                    if _is_change_task_body(driver.execute_script(
                        "return document.body ? document.body.innerText : ''"
                    )):
                        return
                    for frame in reversed(driver.find_elements(By.TAG_NAME, "iframe")):
                        try:
                            if not driver.execute_script(
                                """
                                const f=arguments[0],r=f.getBoundingClientRect(),s=getComputedStyle(f);
                                return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden';
                                """,
                                frame,
                            ):
                                continue
                            driver.switch_to.frame(frame)
                            if _is_change_task_body(driver.execute_script(
                                "return document.body ? document.body.innerText : ''"
                            )):
                                return
                        except (StaleElementReferenceException, WebDriverException):
                            pass
                        driver.switch_to.default_content()
                except WebDriverException:
                    continue
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    raise RuntimeError("The New Change Task wizard is not open")


def open_step(driver, label):
    from Windchill_automation.module import wc_change_task as shared
    timeout = tracker_timing("windchill_automation", "wizard_step_ready_timeout")
    deadline = time.time() + timeout
    button = None
    while time.time() < deadline:
        button = shared._enabled_wizard_button(driver, "Next")
        if button is not None:
            break
        time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    if button is None:
        raise RuntimeError(f"QA Change Task Next button was not found for '{label}'")
    click_step_navigation(driver, label, button)
    wait_for_step_ready(driver, label, timeout)


def click_step_navigation(driver, label, initial=None):
    from Windchill_automation.module import wc_change_task as shared
    candidate = initial
    last_state = ""
    for _ in range(5):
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
            driver.switch_to.default_content()
            require_task_wizard(driver)
            if step_is_ready(driver, label):
                return
            last_state = diagnostic_state(driver)
            candidate = None
    detail = f"; last QA state: {last_state}" if last_state else ""
    raise RuntimeError(
        f"QA Change Task control became stale while opening '{label}'{detail}"
    )


def diagnostic_state(driver):
    """Return a compact, read-only QA wizard state for actionable failures."""
    try:
        return driver.execute_script(
            r"""
            const norm=v=>String(v||'').replace(/\s+/g,' ').trim();
            const body=norm(document.body&&document.body.innerText).slice(0,500);
            const buttons=[...document.querySelectorAll('button,input[type=button],input[type=submit]')]
              .filter(e=>e.offsetWidth||e.offsetHeight||e.getClientRects().length)
              .map(e=>norm(e.innerText||e.value)).filter(Boolean);
            return `body=${body}; buttons=${buttons.join('|')}`;
            """
        )
    except WebDriverException as exc:
        return f"unreadable: {str(exc).splitlines()[0]}"


def step_is_ready(driver, label):
    """Recognise QA's active step without relying on DEVA grid classes."""
    return bool(driver.execute_script(
        r"""
        const wanted=String(arguments[0]||'').replace(/\s+/g,' ').trim().toLowerCase();
        const norm=v=>String(v||'').replace(/\s+/g,' ').trim().toLowerCase();
        const visible=e=>!!(e&&(e.offsetWidth||e.offsetHeight||e.getClientRects().length));
        const body=norm(document.body && document.body.innerText);
        if(wanted==='participant list' &&
           /(drawing checker|engineering reviewer|manager reviewer|task owner)/.test(body)) return true;
        if(wanted==='select affected\/resulting objects' &&
           body.includes('affected objects') && body.includes('resulting objects')) return true;
        const labels=[...document.querySelectorAll('a,span,div,li,[role=tab]')]
          .filter(e=>visible(e)&&norm(e.innerText||e.textContent)===wanted);
        return labels.some(label=>{
          let node=label;
          for(let i=0;node&&i<6;i++,node=node.parentElement){
            const cls=norm(node.className), selected=norm(node.getAttribute&&node.getAttribute('aria-selected'));
            if(selected==='true'||/(^|[-_\s])(active|current|selected)([-_\s]|$)/.test(cls)) return true;
          }
          return false;
        });
        """,
        label,
    ))


def wait_for_step_ready(driver, label, timeout):
    """Wait on QA's replacement iframe and retry its native Next control."""
    from Windchill_automation.module import wc_change_task as shared
    deadline = time.time() + timeout
    with shared._workflow_wait(driver, timeout, f"QA: loading {label}"):
        while time.time() < deadline:
            try:
                if step_is_ready(driver, label):
                    return
            except WebDriverException:
                driver.switch_to.default_content()
                require_task_wizard(driver)
                if step_is_ready(driver, label):
                    return
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    raise RuntimeError(f"QA Change Task did not finish loading step '{label}'")

