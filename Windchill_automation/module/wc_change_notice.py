"""
wc_change_notice.py — Create a Change Notice in TEST Windchill and add resulting objects.

Workflow:
  1. Navigate to product context.
  2. Open Change Management section in left nav.
  3. Click New → Change Notice.
  4. Fill Name + Description, save.
  5. Add selected parts to the "Resulting Objects" table.
"""
import json
import re
import time
from contextlib import contextmanager
from datetime import datetime

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    StaleElementReferenceException, TimeoutException, WebDriverException,
)

from Windchill_automation.module.wc_search import navigate_to_product, _js_click, _find_text
from common.tracker_timing_preferences import tracker_timing
from common.utils.wait_timer_banner import clear_wait_timer, show_wait_timer, wait_with_timer
from Windchill_automation.module.dropdown_config import field_options, template_stage, template_rule


DCN_FIELD_OPTIONS = field_options("Stage P DCN")


def default_dcn_fields(parts):
    """Return lifecycle-aware defaults shown to the operator before creation."""
    has_revised = any(
        "released" in str(part.get("state") or "").casefold() for part in parts or []
    )
    template = "Stage P DCN"
    stage = template_stage(template)
    reason = "Cost Reduction" if has_revised else "Initial Release"
    return {
        "type": "Design Change Notice",
        "template": template,
        "reason_code": f"{stage} - {reason}",
        "degree_of_urgency": "2B - As soon as possible using normal procurement procedures",
        "affects_machine_spec": "No",
        "affects_regulatory_compliance": "No",
        "design_location": "Changwon",
        "release_target": "Change",
    }


def validate_dcn_fields(values):
    """Reject approval values that were not captured from the Windchill form."""
    supplied = values if isinstance(values, dict) else {}
    template = str(supplied.get("template") or "").strip()
    notice_type = str(supplied.get("type") or "").strip()
    options = field_options(template, notice_type)
    validated = {"type": notice_type, "template": template}
    if notice_type not in options.get("type", []):
        raise ValueError(f"Invalid DCN type: {notice_type or 'blank'}")
    if template not in options.get("template", []):
        raise ValueError(f"Invalid DCN template: {template or 'blank'}")
    keys = list(options.get("fields_by_type", {}).get(notice_type, []))
    for key in keys:
        choices = options.get(key, [])
        value = str(supplied.get(key) or "").strip()
        if key == "release_target" and not value:
            value = "Non Production" if template_stage(template) == "NP" else "Change"
        if value not in choices:
            raise ValueError(f"Invalid DCN {key.replace('_', ' ')}: {value or 'blank'}")
        validated[key] = value
    validated.setdefault("release_target", "Non Production" if template_stage(template) == "NP" else "Change")
    planned_date = str(supplied.get("mcn_planned_date") or "").strip()
    if notice_type == "Manufacturing Change Notice":
        try:
            datetime.strptime(planned_date, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError("MCN planned date is required in yyyy-mm-dd format") from exc
        validated["mcn_planned_date"] = planned_date
    return validated


def _wizard_wait(driver, label):
    wait_with_timer(
        driver,
        tracker_timing("windchill_automation", "wizard_transition_wait"),
        label,
    )


def _workflow_pause(driver, setting, label):
    """Pause for a configurable workflow phase and expose it in Edge."""
    wait_with_timer(
        driver,
        tracker_timing("windchill_automation", setting),
        label,
    )


@contextmanager
def _workflow_poll(driver, timeout, label):
    """Keep a visible countdown active while a workflow condition is polled."""
    show_wait_timer(driver, timeout, label)
    try:
        yield
    finally:
        clear_wait_timer(driver)


# ── Public ─────────────────────────────────────────────────────────────────────

def create_change_notice(
    driver, product_name, cn_name, cn_description, parts, steps, cad_numbers=None,
    dcn_fields=None, hold_before_submit=False,
):
    """
    Create a CN in the given product and add parts as resulting objects.

    Returns:
        {
            "success":    bool,
            "cn_number":  str,
            "cn_url":     str,
            "added":      int,   # parts successfully added
            "steps":      [str]
        }
    """
    try:
        navigate_to_product(driver, product_name, steps)
        cn_number, cn_url, completed_at, task_result = _create_cn_form(
            driver, product_name, cn_name, cn_description, parts, cad_numbers or [], steps,
            validate_dcn_fields(dcn_fields or default_dcn_fields(parts)),
            hold_before_submit=hold_before_submit,
        )

        if hold_before_submit:
            steps.append(
                "Testing completed successfully: all validation and DCT processing passed; "
                "the Change Notice was not submitted"
            )
            return {
                "success": True,
                "held_before_submit": True,
                "message": "Testing completed successfully; no Change Notice was submitted",
                "cn_number": "",
                "cn_url": cn_url,
                "latest_dcns": [],
                "added": len(task_result.get("objects", [])) + len(task_result.get("cad_resulting", [])),
                "change_task": task_result,
                "steps": steps,
            }

        preferred, latest_dcns = wait_for_created_dcn(
            driver, product_name, completed_at=completed_at,
            expected_name=cn_name, steps=steps,
        )
        cn_number = preferred["number"]
        cn_url = preferred.get("url") or cn_url
        return {
            "success":   True,
            "cn_number": cn_number,
            "cn_url":    cn_url,
            "latest_dcns": latest_dcns,
            "added":     len(task_result.get("objects", [])) + len(task_result.get("cad_resulting", [])),
            "change_task": task_result,
            "steps":     steps,
        }

    except Exception as exc:
        message = str(exc).split("Stacktrace:", 1)[0].strip()
        if "Timed out receiving message from renderer" in message:
            message = "Edge timed out while Windchill was refreshing the DCN form"
        steps.append(f"Error: {message}")
        return {"success": False, "message": message, "steps": steps}


# ── Navigation ─────────────────────────────────────────────────────────────────

def _open_change_management(driver, steps):
    """Click the Change Management node in the product left-nav tree."""
    labels = ["Change Management", "Change", "Changes", "Engineering Changes",
              "Change Administration"]
    for label in labels:
        el = _find_text(driver, label, tags=("a", "span"), timeout=5)
        if el:
            _js_click(driver, el)
            _workflow_pause(driver, "navigation_settle_wait", f"Opening {label}")
            steps.append(f"Opened '{label}' section")
            return

    steps.append("Warning: Change Management section not found; staying on current page")


# ── CN Creation ────────────────────────────────────────────────────────────────

def _create_cn_form(
    driver, product_name, cn_name, cn_description, parts, cad_numbers, steps,
    dcn_fields, hold_before_submit=False,
):
    """Click New → Change Notice and fill the wizard form."""
    direct = _click_new_button(driver, steps)
    if not direct:
        _select_cn_type(driver, steps)
    _apply_dcn_fields(driver, dcn_fields, steps)
    _fill_form_fields(driver, cn_name, cn_description, steps)
    if dcn_fields.get("type") == "Manufacturing Change Notice":
        _set_field(
            driver,
            [(By.ID, "VCE_MCN_PLANNED_DATE"),
             (By.XPATH, "//input[contains(@id,'VCE_MCN_PLANNED_DATE')]")],
            dcn_fields.get("mcn_planned_date", ""), "MCN Planned Date", steps,
        )
    driver.execute_script("window.scrollTo(0, document.body.scrollHeight)")
    steps.append("Scrolled to the mandatory Change Notice fields")
    task_result = _prepare_implementation_task(driver, parts, cad_numbers, steps, dcn_fields)
    if hold_before_submit:
        driver.switch_to.default_content()
        steps.append(
            "Test-only hold reached: DCT prepared and verified; outer Change Notice left unsubmitted"
        )
        return "", driver.current_url, None, task_result
    cn_number, cn_url, completed_at = _submit_form(driver, steps)
    return cn_number, cn_url, completed_at, task_result


def _prepare_implementation_task(driver, parts, cad_numbers, steps, dcn_fields):
    """Open the generated DCT with its pencil icon and populate it before CN Finish."""
    from Windchill_automation.module.wc_change_task import prepare_change_task

    next_button = _wait_for_enabled_wizard_button(driver, "Next", timeout=15)
    if next_button is None:
        missing = _required_field_diagnostics(driver)
        detail = f" Missing/invalid mandatory fields: {', '.join(missing)}." if missing else ""
        raise RuntimeError(f"Could not advance to Define Implementation Plan.{detail}")
    driver.execute_script("arguments[0].scrollIntoView({block:'center'});", next_button)
    _js_click(driver, next_button)
    _wizard_wait(driver, "Implementation Plan")
    _wait_for_implementation_plan(driver)
    steps.append("Opened Define Implementation Plan")

    visible = _wait_for_dct_edit_controls(driver)
    if not visible:
        raise RuntimeError("The generated DCT pencil/edit icon was not found")

    outer_handle = driver.current_window_handle
    old_handles = set(driver.window_handles)
    _js_click(driver, visible[-1])
    _wizard_wait(driver, "Change Task editor")
    new_handles = [handle for handle in driver.window_handles if handle not in old_handles]
    if new_handles:
        driver.switch_to.window(new_handles[-1])
    else:
        _switch_to_dct_editor_frame(driver)
    steps.append("Opened generated DCT using the pencil icon")

    task_result = prepare_change_task(
        driver, parts, steps, cad_numbers=cad_numbers,
        dcn_template=(dcn_fields or {}).get("template", ""),
        release_target=(dcn_fields or {}).get("release_target", ""),
        notice_type=(dcn_fields or {}).get("type", "Design Change Notice"),
    )
    _finish_dct_and_return(driver, outer_handle, steps)
    return task_result


def _finish_dct_and_return(driver, outer_handle, steps, method_label="DCT"):
    """Finish one task child, verify it closes, and restore its parent window."""
    task_handle = driver.current_window_handle
    separate_window = task_handle != outer_handle
    for attempt in range(3):
        finish = _wait_for_enabled_wizard_button(driver, "Finish", timeout=5)
        if finish is None:
            raise RuntimeError(f"{method_label} Finish button was not found after object validation")
        try:
            finish.click()
            break
        except StaleElementReferenceException:
            # A final ExtJS refresh can replace both the iframe and its footer.
            if separate_window:
                if task_handle not in driver.window_handles:
                    break
                driver.switch_to.window(task_handle)
            else:
                driver.switch_to.default_content()
                if not _visible_dct_editor_frames(driver):
                    break
                _switch_to_dct_editor_frame(driver)
            if attempt == 2:
                raise RuntimeError(f"{method_label} Finish remained stale after reacquiring the editor")

    close_timeout = tracker_timing("windchill_automation", "wizard_step_ready_timeout")
    close_deadline = time.time() + close_timeout
    while time.time() < close_deadline:
        if separate_window:
            if task_handle not in driver.window_handles:
                break
        else:
            driver.switch_to.default_content()
            if not _visible_dct_editor_frames(driver):
                break
        time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    else:
        raise RuntimeError(f"{method_label} window did not close after clicking Finish")

    if outer_handle not in driver.window_handles:
        raise RuntimeError("The parent Change Notice window closed while finishing the DCT")
    driver.switch_to.window(outer_handle)
    driver.switch_to.default_content()
    steps.append(f"Finished and closed {method_label}; returned to the Change Notice")


def _switch_to_dct_editor_frame(driver, timeout=20):
    """Enter the visible iframe used by Windchill's modal DCT editor."""
    deadline = time.time() + timeout
    driver.switch_to.default_content()
    with _workflow_poll(driver, timeout, "Opening Change Task editor"):
        while time.time() < deadline:
            frames = _visible_dct_editor_frames(driver)
            for frame in reversed(frames):
                try:
                    driver.switch_to.frame(frame)
                    text = driver.execute_script(
                        "return document.body ? document.body.innerText : ''"
                    )
                    if "New Change Task" in text:
                        return
                except (StaleElementReferenceException, WebDriverException):
                    pass
                driver.switch_to.default_content()
            time.sleep(0.2)
    raise RuntimeError("The generated DCT editor iframe did not finish opening")


def _visible_dct_editor_frames(driver):
    """Return a fresh snapshot of visible DCT modal frames."""
    visible = []
    for frame in driver.find_elements(
        By.CSS_SELECTOR,
        "iframe[id^='popCreateWizard_'], iframe[name^='popCreateWizard_']",
    ):
        try:
            if driver.execute_script(
                "return !!(arguments[0].offsetWidth || arguments[0].offsetHeight || arguments[0].getClientRects().length)",
                frame,
            ):
                visible.append(frame)
        except (StaleElementReferenceException, WebDriverException):
            continue
    return visible


def _wait_for_implementation_plan(driver, timeout=20):
    """Ensure Next actually left Set Attributes before looking for the DCT."""
    deadline = time.time() + timeout
    with _workflow_poll(driver, timeout, "Loading Implementation Plan"):
        while time.time() < deadline:
            try:
                active = driver.execute_script(
                """
                const text = document.body ? document.body.innerText : '';
                const active = [...document.querySelectorAll('a,span,div')].some(el =>
                    (el.textContent || '').trim() === 'Define Implementation Plan' &&
                    ((el.className || '') + '').toLowerCase().includes('active'));
                return active || (text.includes('Define Implementation Plan') &&
                    text.includes('Change Task'));
                """
                )
                if active:
                    return
            except (TimeoutException, WebDriverException):
                pass
            time.sleep(0.25)
    missing = _required_field_diagnostics(driver)
    detail = f" Missing/invalid mandatory fields: {', '.join(missing)}." if missing else ""
    raise RuntimeError(f"Windchill did not open Define Implementation Plan.{detail}")


def _wait_for_dct_edit_controls(driver, timeout=20):
    explicit_xpath = (
        ".//*[self::img or self::a or self::button]"
        "[contains(translate(@title,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'edit') "
        "or contains(translate(@alt,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'edit') "
        "or contains(translate(@src,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'pencil') "
        "or contains(translate(@src,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'edit') "
        "or contains(translate(@class,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'edit')]"
    )
    deadline = time.time() + timeout
    show_wait_timer(driver, timeout, "Waiting for Change Task editor")
    while time.time() < deadline:
        # The generated DCT pencil in some Windchill builds has no edit/pencil
        # title, class, alt text, or filename. Locate its task row first, then
        # choose the row action icon instead of searching the whole page.
        task_rows = driver.find_elements(
            By.XPATH,
            "//tr[contains(normalize-space(.),'(Generated)') and "
            "(contains(normalize-space(.),'Revise/Chg') or contains(normalize-space(.),'Change Task'))]",
        )
        for row in task_rows:
            explicit = _visible_elements(driver, row.find_elements(By.XPATH, explicit_xpath))
            if explicit:
                clear_wait_timer(driver)
                return explicit
            controls = _visible_elements(
                driver,
                row.find_elements(
                    By.XPATH,
                    ".//*[self::a or self::button or self::img or @onclick or @role='button']",
                ),
            )
            if not controls:
                continue
            scored = []
            for index, control in enumerate(controls):
                score = driver.execute_script(
                    """
                    const el = arguments[0];
                    const metadata = [el.title, el.alt, el.src, el.className,
                        el.getAttribute('aria-label'), el.getAttribute('onclick')]
                        .filter(Boolean).join(' ').toLowerCase();
                    let score = 0;
                    if (/edit|pencil|update|modify/.test(metadata)) score += 100;
                    if (el.tagName === 'IMG') score += 10;
                    if (/folder|cabinet|checkbox|expand|collapse/.test(metadata)) score -= 100;
                    return score;
                    """,
                    control,
                )
                scored.append((score, index, control))
            scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
            if scored and scored[0][0] >= 0:
                clear_wait_timer(driver)
                return [scored[0][2]]
        time.sleep(0.25)
    clear_wait_timer(driver)
    return []


def _visible_elements(driver, elements):
    visible = []
    for element in elements:
        try:
            if driver.execute_script(
                "return arguments[0].isConnected && !!(arguments[0].offsetWidth || arguments[0].offsetHeight || arguments[0].getClientRects().length)",
                element,
            ):
                visible.append(element)
        except (StaleElementReferenceException, WebDriverException):
            continue
    return visible


def _set_select_value(driver, field_id, wanted):
    """Select a native Windchill option by exact text, prefix, or stored value."""
    field_json = json.dumps(str(field_id))
    wanted_json = json.dumps(str(wanted))
    return bool(driver.execute_script(
        f"""
        const fieldId = {field_json};
        const originalWanted = {wanted_json};
        const key = fieldId.toLowerCase();
        const wanted = originalWanted.trim().toLowerCase();
        const selects = [...document.querySelectorAll('select')];
        const exact = document.getElementById(fieldId);
        const select = (exact && exact.tagName === 'SELECT') ? exact : selects.find(el =>
          (el.id || '').toLowerCase().includes(key) ||
          (el.name || '').toLowerCase().includes(key));
        if (!select) return false;
        let option = [...select.options].find(o => {{
          const text = (o.textContent || '').trim().toLowerCase();
          const value = (o.value || '').trim().toLowerCase();
          return text === wanted || (text && text.startsWith(wanted)) ||
                 (text && wanted.startsWith(text)) || value === wanted;
        }});
        if (!option) return false;
        select.value = option.value;
        option.selected = true;
        select.dispatchEvent(new Event('input', {{bubbles:true}}));
        select.dispatchEvent(new Event('change', {{bubbles:true}}));
        select.dispatchEvent(new Event('blur', {{bubbles:true}}));
        return true;
        """
    ))


def _set_named_value(driver, field_id, value):
    return bool(driver.execute_script(
        """
        const key = arguments[0].toLowerCase();
        const value = arguments[1];
        const controls = [...document.querySelectorAll('input,textarea')];
        const control = controls.find(el =>
          (el.id || '').toLowerCase().includes(key) ||
          (el.name || '').toLowerCase().includes(key));
        if (!control) return false;
        control.focus();
        control.value = value;
        control.dispatchEvent(new Event('input', {bubbles:true}));
        control.dispatchEvent(new Event('change', {bubbles:true}));
        control.dispatchEvent(new Event('blur', {bubbles:true}));
        return true;
        """, field_id, value
    ))


def _apply_dcn_fields(driver, fields, steps):
    """Apply and verify the operator-approved values before leaving Set Attributes."""
    sequence = (
        ("type", ("ChangeObjectTypePicker", "objecttype"), "Type"),
        ("template", ("ChangeObjectTemplatePicker", "template"), "Template"),
        ("reason_code", ("VCE_CN_REASON_CODE",), "Reason Code"),
        ("degree_of_urgency", ("VCE_CN_DEGREE_OF_URGENCY",), "Degree of Urgency"),
        ("affects_machine_spec", ("VCE_CN_AFFECTS_MACHINE_SPEC",), "Affects Machine Spec"),
        ("affects_regulatory_compliance", ("VCE_NEW_CN_AFFECTS_REGULATORY_COMPLIANCE",), "Affects Regulatory Compliance"),
        ("design_location", ("VCE_DESIGN_LOCATION",), "Design Location"),
    )
    for key, identifiers, label in sequence:
        if key not in fields:
            continue
        wanted = fields[key]
        # Type and template changes rebuild dependent controls in Windchill.
        selected = _select_and_verify_field(
            driver, identifiers, label, wanted,
            settle_seconds=2 if key in {"type", "template"} else 0.5,
        )
        steps.append(f"DCN field — {label}: {selected}")


def _select_and_verify_field(driver, identifiers, label, wanted, settle_seconds):
    """Retry a selection across Windchill re-renders and verify the final value."""
    last_seen = ""
    normalized_wanted = _normalized_select_text(wanted)
    for attempt in range(3):
        try:
            selected = _set_select_field(driver, identifiers, label, wanted)
        except (TimeoutException, WebDriverException):
            selected = ""
        if not selected:
            time.sleep(0.5)
            continue
        # Do not inject the visual wait banner here: the Windchill renderer is
        # rebuilding this form and another execute_script call can block for
        # the driver's full 30-second timeout.
        time.sleep(settle_seconds)
        for _ in range(12):
            try:
                last_seen = _read_select_field(driver, identifiers, label, wanted)
            except (TimeoutException, WebDriverException):
                last_seen = ""
            if _normalized_select_text(last_seen) == normalized_wanted:
                return last_seen
            time.sleep(0.25)
        if attempt < 2:
            time.sleep(0.5)
    available = _select_field_options(driver, identifiers, label)
    detail = f"; Windchill shows '{last_seen}'" if last_seen else ""
    if available:
        detail += f"; available values: {', '.join(available)}"
    raise RuntimeError(f"DCN {label} '{wanted}' could not be selected{detail}")


def _normalized_select_text(value):
    """Normalize whitespace and invisible characters used by Windchill options."""
    text = str(value or "").replace("\u200b", "").replace("\ufeff", "")
    return " ".join(text.split()).casefold()


def _set_select_field(driver, identifiers, label, wanted):
    """Select by stable ID/name first, then by the visible Windchill row label."""
    return driver.execute_script(
        """
        const identifiers = arguments[0].map(value => value.toLowerCase());
        const labelWanted = arguments[1].toLowerCase();
        const normalize = value => (value || '').replace(/\\s+/g, ' ').trim().toLowerCase();
        const wanted = normalize(arguments[2]);
        const selects = [...document.querySelectorAll('select')];
        const matchesId = el => identifiers.some(key =>
            (el.id || '').toLowerCase().includes(key) ||
            (el.name || '').toLowerCase().includes(key));
        const matchesLabel = el => {
            const row = el.closest('tr') || el.parentElement;
            return normalize((row && row.innerText) || '').includes(labelWanted);
        };
        const optionFor = el => [...el.options].find(item =>
            normalize(item.textContent) === wanted || normalize(item.value) === wanted);
        const visible = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
        const candidates = selects.filter(el => matchesId(el) || matchesLabel(el));
        // Windchill retains hidden select generations after a dependent field
        // refresh. Only use a control that contains the requested option,
        // preferring the currently visible generation.
        const select = candidates.find(el => visible(el) && optionFor(el)) ||
                       candidates.find(el => optionFor(el));
        if (!select) return '';
        const option = optionFor(select);
        if (!option) return '';
        if (select.value !== option.value) {
            select.value = option.value;
            option.selected = true;
            // Windchill's change handlers synchronously rebuild most of the
            // wizard. Queue them so WebDriver receives this command's result
            // before the expensive render starts.
            window.setTimeout(() => {
                select.dispatchEvent(new Event('input', {bubbles:true}));
                select.dispatchEvent(new Event('change', {bubbles:true}));
                select.dispatchEvent(new Event('blur', {bubbles:true}));
            }, 0);
        }
        return (select.options[select.selectedIndex]?.textContent || '').trim();
        """,
        list(identifiers), label, wanted,
    ) or ""


def _read_select_field(driver, identifiers, label, wanted):
    return driver.execute_script(
        """
        const identifiers = arguments[0].map(value => value.toLowerCase());
        const labelWanted = arguments[1].toLowerCase();
        const normalize = value => (value || '').replace(/\\s+/g, ' ').trim().toLowerCase();
        const wanted = normalize(arguments[2]);
        const selects = [...document.querySelectorAll('select')];
        const matchesId = el => identifiers.some(key =>
            (el.id || '').toLowerCase().includes(key) ||
            (el.name || '').toLowerCase().includes(key));
        const matchesLabel = el => {
            const row = el.closest('tr') || el.parentElement;
            return normalize((row && row.innerText) || '').includes(labelWanted);
        };
        const containsWanted = el => [...el.options].some(item =>
            normalize(item.textContent) === wanted || normalize(item.value) === wanted);
        const visible = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
        const candidates = selects.filter(el => (matchesId(el) || matchesLabel(el)) && containsWanted(el));
        const select = candidates.find(visible) || candidates[0];
        return select ? (select.options[select.selectedIndex]?.textContent || '').trim() : '';
        """,
        list(identifiers), label, wanted,
    ) or ""


def _select_field_options(driver, identifiers, label):
    """Return visible captured options to make a failed selection diagnosable."""
    try:
        return driver.execute_script(
            """
            const identifiers = arguments[0].map(value => value.toLowerCase());
            const labelWanted = arguments[1].toLowerCase();
            const normalize = value => (value || '').replace(/\\s+/g, ' ').trim();
            const matches = el => identifiers.some(key =>
                (el.id || '').toLowerCase().includes(key) ||
                (el.name || '').toLowerCase().includes(key)) ||
                normalize(((el.closest('tr') || el.parentElement)?.innerText || '')).toLowerCase().includes(labelWanted);
            const controls = [...document.querySelectorAll('select')].filter(matches);
            const visible = controls.filter(el => el.offsetWidth || el.offsetHeight || el.getClientRects().length);
            const selected = visible.length ? visible : controls;
            return [...new Set(selected.flatMap(el => [...el.options].map(option => normalize(option.textContent))).filter(Boolean))];
            """,
            list(identifiers), label,
        ) or []
    except (TimeoutException, WebDriverException):
        return []


def _wait_for_enabled_wizard_button(driver, label, timeout=15):
    """Find a visible, enabled Windchill wizard button across ExtJS variants."""
    literal = json.dumps(str(label).strip().lower())
    deadline = time.time() + timeout
    while time.time() < deadline:
        candidates = driver.find_elements(
            By.XPATH,
            "//button | //input[@type='button' or @type='submit'] | "
            "//a[@role='button'] | //*[@id='PJL_wizard_next']//button",
        )
        for element in candidates:
            try:
                usable = driver.execute_script(
                    f"""
                    const el = arguments[0];
                    const wanted = {literal};
                    const text = ((el.innerText || el.value || el.title || '') + '').trim().toLowerCase();
                    const wrapper = el.closest('.x-item-disabled,[aria-disabled="true"]');
                    const visible = !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
                    return visible && !el.disabled && !wrapper && (text === wanted || text.startsWith(wanted));
                    """,
                    element,
                )
            except (StaleElementReferenceException, WebDriverException):
                continue
            if usable:
                return element
        time.sleep(0.25)
    return None


def _required_field_diagnostics(driver):
    """Return labels for visible required controls that Windchill still considers empty."""
    return driver.execute_script(
        """
        const empty = [];
        for (const label of document.querySelectorAll('label,td,span')) {
          const text = (label.innerText || '').trim();
          if (!text.startsWith('*')) continue;
          const row = label.closest('tr') || label.parentElement;
          const control = row && row.querySelector('input:not([type=hidden]),select,textarea');
          if (control && !String(control.value || '').trim()) empty.push(text.replace(/^\\*\\s*/, ''));
        }
        return [...new Set(empty)].slice(0, 10);
        """
    ) or []


def _click_new_button(driver, steps):
    """Click the toolbar New button."""
    selectors = [
        (By.XPATH, "//*[self::a or self::button or self::span][normalize-space(text())='New Change Notice']"),
        (By.XPATH, "//button[normalize-space(text())='New']"),
        (By.XPATH, "//a[normalize-space(text())='New']"),
        (By.XPATH, "//button[contains(@title,'New') or contains(@id,'new')]"),
        (By.XPATH, "//*[contains(@class,'new-btn') or contains(@class,'toolbar-new')]"),
    ]
    deadline = time.time() + 12
    while time.time() < deadline:
        for index, sel in enumerate(selectors):
            buttons = driver.find_elements(*sel)
            if not buttons:
                continue
            old_handles = set(driver.window_handles)
            _js_click(driver, buttons[0])
            _workflow_pause(driver, "form_refresh_wait", "Opening New Change Notice")
            new_handles = [h for h in driver.window_handles if h not in old_handles]
            if new_handles:
                driver.switch_to.window(new_handles[-1])
            else:
                # Windchill may reuse a named wizard popup left open by a
                # previous attempt instead of creating a new browser handle.
                for handle in reversed(driver.window_handles):
                    driver.switch_to.window(handle)
                    if driver.title == "New Change Notice" or "/changeNotice/create" in driver.current_url:
                        break
            direct = index == 0
            steps.append("Clicked 'New Change Notice'" if direct else "Clicked 'New' button")
            return direct
        time.sleep(0.25)
    raise RuntimeError("'New Change Notice' was not found above Folder Contents")


def _select_cn_type(driver, steps):
    """Select 'Change Notice' from the New type dropdown."""
    for label in ("Change Notice", "ECN", "Engineering Change Notice"):
        el = _find_text(driver, label, tags=("a", "li", "span", "div"), timeout=5)
        if el:
            _js_click(driver, el)
            _workflow_pause(driver, "form_refresh_wait", f"Selecting {label}")
            steps.append(f"Selected type: {label}")
            return

    steps.append("Warning: Change Notice type not found in menu")


def _fill_form_fields(driver, cn_name, cn_description, steps):
    """Populate Name and Description fields in the CN creation wizard."""
    # Name / Title field
    name_selectors = [
        (By.XPATH, "//input[@name='name']"),
        (By.XPATH, "//input[@name='title']"),
        (By.XPATH, "//input[contains(@id,'name') or contains(@id,'title')]"),
        (By.XPATH, "//label[contains(text(),'Name')]/..//input"),
        (By.XPATH, "//label[contains(text(),'Title')]/..//input"),
        (By.XPATH, "(//input[@type='text'])[1]"),
    ]
    _set_field(driver, name_selectors, cn_name, "Name", steps)

    # Description field
    desc_selectors = [
        (By.XPATH, "//textarea[@name='description']"),
        (By.XPATH, "//textarea[contains(@id,'desc')]"),
        (By.XPATH, "//label[contains(text(),'Description')]/..//textarea"),
        (By.XPATH, "(//textarea)[1]"),
    ]
    _set_field(driver, desc_selectors, cn_description, "Description", steps)


def _set_field(driver, selectors, value, label, steps):
    deadline = time.time() + 12
    expected = str(value)
    while time.time() < deadline:
        for sel in selectors:
            fields = driver.find_elements(*sel)
            visible = []
            for field in fields:
                try:
                    usable = driver.execute_script(
                        """
                        const el = arguments[0];
                        return el.isConnected && !el.disabled && !el.readOnly &&
                            !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
                        """,
                        field,
                    )
                    if usable:
                        visible.append(field)
                except (StaleElementReferenceException, WebDriverException):
                    continue
            if not visible:
                continue
            # Windchill can retain hidden controls from earlier template
            # generations. The last visible match is the current form field.
            fld = visible[-1]
            try:
                driver.execute_script(
                    """
                    const el = arguments[0];
                    const value = arguments[1];
                    el.scrollIntoView({block: 'center', inline: 'nearest'});
                    el.focus();
                    const prototype = el.tagName === 'TEXTAREA'
                        ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
                    const setter = Object.getOwnPropertyDescriptor(prototype, 'value')?.set;
                    if (setter) setter.call(el, value); else el.value = value;
                    el.dispatchEvent(new Event('input', {bubbles:true}));
                    el.dispatchEvent(new Event('change', {bubbles:true}));
                    """,
                    fld, expected,
                )
                actual = driver.execute_script(
                    """
                    const el = arguments[0];
                    el.dispatchEvent(new Event('blur', {bubbles:true}));
                    return el.value || '';
                    """,
                    fld,
                )
                if str(actual) == expected:
                    # ExtJS may replace a control shortly after a template
                    # refresh. Confirm this generation retained the value.
                    time.sleep(0.15)
                    stable = driver.execute_script(
                        "return arguments[0].isConnected ? (arguments[0].value || '') : null;",
                        fld,
                    )
                    if str(stable) != expected:
                        continue
                    steps.append(f"Filled {label}: {expected[:60]}")
                    return
            except (StaleElementReferenceException, TimeoutException, WebDriverException):
                pass
        time.sleep(0.25)
    raise RuntimeError(f"{label} could not be filled and verified on the Change Notice form")


def _submit_form(driver, steps):
    """Click OK/Save/Finish, wait for redirect, return (cn_number, cn_url)."""
    # DCT editing occurs inside a modal iframe. Always reset to the outer CN
    # document before locating its navigation controls.
    driver.switch_to.default_content()
    if driver.title != "New Change Notice" and "/changeNotice/create" not in driver.current_url:
        for handle in reversed(driver.window_handles):
            driver.switch_to.window(handle)
            driver.switch_to.default_content()
            if driver.title == "New Change Notice" or "/changeNotice/create" in driver.current_url:
                break
    _advance_to_finish(driver, steps)
    return _finish_form(driver, steps)


def _advance_to_finish(driver, steps):
    """Advance the wizard without submitting, leaving Finish ready to click."""
    for _ in range(5):
        finish_wrappers = driver.find_elements(By.ID, "PJL_wizard_ok")
        if finish_wrappers and "x-item-disabled" not in (finish_wrappers[0].get_dom_attribute("class") or ""):
            steps.append("Change Notice wizard is ready for final submission")
            return
        next_buttons = driver.find_elements(By.XPATH, "//button[normalize-space(text())='Next']")
        if not next_buttons:
            raise RuntimeError("Change Notice wizard has neither an enabled Finish nor Next button")
        _js_click(driver, next_buttons[0])
        _wizard_wait(driver, "Change Notice wizard")
        steps.append("Advanced to next Change Notice wizard step")
    else:
        raise RuntimeError("Change Notice wizard did not enable Finish")


def _finish_form(driver, steps):
    """Perform the final submit action after the caller has confirmed it."""
    _click_reacquired_cn_button(driver, "Finish", next_label="Submit Later")
    steps.append("Clicked Change Notice Finish")

    _click_reacquired_cn_button(driver, "Submit Later")
    completed_at = datetime.now().astimezone().replace(tzinfo=None)
    _workflow_pause(driver, "change_notice_creation_wait", "Creating Change Notice")
    steps.append("Selected Submit Later and finished Change Notice wizard")
    steps.append(
        "Submit Later completed; the DCN number will now be collected from "
        "the product folder's Change Objects view."
    )

    # The wizard may close itself after Submit Later. Recover a surviving tab
    # before extracting the generated number and URL.
    try:
        _ = driver.current_url
    except WebDriverException:
        handles = driver.window_handles
        if handles:
            driver.switch_to.window(handles[-1])

    cn_number = _extract_cn_number(driver)
    cn_url    = driver.current_url
    steps.append(f"CN created: {cn_number}  |  URL: {cn_url[:80]}")
    return cn_number, cn_url, completed_at


def _click_reacquired_cn_button(driver, label, next_label=None):
    """Click a CN transition button without retaining an ExtJS generation."""
    for attempt in range(3):
        driver.switch_to.default_content()
        button = _wait_for_enabled_wizard_button(driver, label, timeout=5)
        if button is None:
            raise RuntimeError(f"Change Notice wizard {label} button was not found")
        try:
            button.click()
            return
        except StaleElementReferenceException:
            driver.switch_to.default_content()
            if next_label and _wait_for_enabled_wizard_button(driver, next_label, timeout=2):
                return  # The click landed and Windchill rendered the next dialog.
            if attempt == 2:
                raise RuntimeError(
                    f"Change Notice wizard {label} remained stale after reacquiring it"
                )


def _extract_cn_number(driver):
    """Guess the CN number from page content."""
    patterns = [
        r'\b(CN|CR|EC|ECN|PCN|DCN)[\-\s]\w+',
        r'\b\d{6,10}\b',
    ]
    try:
        text = driver.find_element(By.TAG_NAME, "body").text
        for p in patterns:
            m = re.search(p, text)
            if m:
                return m.group(0)
    except Exception:
        pass
    try:
        for p in patterns:
            m = re.search(p, driver.title)
            if m:
                return m.group(0)
    except Exception:
        pass
    return "auto-generated"


def _dcn_number(value):
    """Return a Windchill DCN identifier from rendered table text."""
    match = re.search(r"\b\d{5,12}[A-Z]{1,4}\b", str(value or ""), re.I)
    return match.group(0).upper() if match else ""


def _normalized_dcn_name(value):
    return " ".join(str(value or "").split()).casefold()


def wait_for_created_dcn(
    driver, product_name, completed_at, expected_name="", steps=None,
    timeout=None, poll_seconds=None,
):
    """Poll until one DCN matches both the name and completion timestamp."""
    steps = steps if steps is not None else []
    if timeout is None:
        timeout = tracker_timing(
            "windchill_automation", "created_dcn_confirmation_timeout"
        )
    if poll_seconds is None:
        poll_seconds = tracker_timing(
            "windchill_automation", "created_dcn_poll_interval"
        )
    deadline = time.monotonic() + timeout
    attempt = 0
    latest = []
    steps.append(
        f"Waiting up to {timeout} seconds for Windchill to publish the created DCN number."
    )
    while time.monotonic() < deadline:
        attempt += 1
        steps.append(
            f"Change Objects check {attempt}: opening product folder "
            f"'{product_name}' and refreshing the Change Objects view."
        )
        latest = discover_latest_dcns(
            driver, product_name, expected_name=expected_name,
            completed_at=completed_at, steps=steps, limit=1,
            navigate=attempt == 1,
        )
        preferred = latest[0] if latest else None
        if preferred:
            steps.append(
                f"Verified created DCN {preferred['number']} in Change Objects "
                f"after {attempt} check(s)."
            )
            return preferred, [preferred]
        remaining = max(0, deadline - time.monotonic())
        if remaining <= 0:
            break
        wait_with_timer(
            driver, min(poll_seconds, remaining), "Waiting for created DCN number"
        )
    raise RuntimeError(
        f"Windchill did not publish a DCN named '{expected_name}' at or after the workflow "
        f"completion time {completed_at:%Y-%m-%d %H:%M:%S} within {timeout} seconds"
    )


def _change_object_timestamp(values):
    """Parse the common local timestamp formats rendered by Windchill grids."""
    formats = (
        "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M",
        "%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M",
    )
    for value in values or []:
        text = " ".join(str(value or "").replace("\u00a0", " ").split())
        for fmt in formats:
            try:
                return datetime.strptime(text, fmt)
            except ValueError:
                continue
    return None


def discover_latest_dcns(
    driver, product_name, expected_name="", completed_at=None, steps=None, limit=10,
    navigate=True,
):
    """Collect newest DCNs from the product's Folder Contents / Change Objects view."""
    steps = steps if steps is not None else []
    try:
        if navigate:
            navigate_to_product(driver, product_name, steps)
            _workflow_pause(driver, "navigation_settle_wait", "Opening product context")
        else:
            # Windchill's Folder Contents grid is not live.  Without a real
            # refresh every poll reads the same DOM captured by the first
            # check, so a DCN published shortly afterwards can never appear.
            driver.refresh()
            _workflow_pause(driver, "form_refresh_wait", "Refreshing Change Objects")
            steps.append("Refreshed the product folder before checking Change Objects again")
        selected = driver.execute_script("""
            const visible = el => !!(el && (el.offsetWidth || el.offsetHeight || el.getClientRects().length));
            const select = [...document.querySelectorAll('select')].filter(visible).find(el =>
                [...el.options].some(o => (o.textContent || '').trim().toLowerCase() === 'change objects'));
            if (!select) return false;
            const option = [...select.options].find(o => (o.textContent || '').trim().toLowerCase() === 'change objects');
            const alreadySelected = select.value === option.value;
            if (!alreadySelected) {
                select.value = option.value;
                select.dispatchEvent(new Event('change', {bubbles:true}));
            }
            return alreadySelected ? 'already' : 'changed';
        """)
        if selected == "changed":
            _workflow_pause(driver, "form_refresh_wait", "Filtering Change Objects")
            steps.append("Filtered the open product folder to Change Objects")
        elif selected == "already":
            _workflow_pause(driver, "form_refresh_wait", "Loading Change Objects")
        rows = driver.execute_script("""
            const visible = el => !!(el && (el.offsetWidth || el.offsetHeight || el.getClientRects().length));
            const values = el => [
                (el.innerText || '').trim(), el.getAttribute('title') || '',
                el.getAttribute('data-qtip') || '', el.getAttribute('aria-label') || ''
            ].filter(Boolean);
            return [...document.querySelectorAll('tr')].filter(visible).map(row => ({
                cells:[...row.querySelectorAll('td')].map(td => (td.innerText || '').trim()),
                timestamps:[...row.querySelectorAll('td,time')].flatMap(el =>
                    [(el.innerText || '').trim(), el.getAttribute('title') || '',
                     el.getAttribute('data-qtip') || '', el.getAttribute('datetime') || '']
                ).filter(Boolean),
                values:[...row.querySelectorAll('td,a[href]')].flatMap(values),
                links:[...row.querySelectorAll('a[href]')].map(a => ({text:(a.innerText || '').trim(), url:a.href}))
            })).filter(row => row.cells.length);
        """) or []
        found, seen = [], set()
        for row in rows:
            number = _dcn_number(" | ".join(row.get("cells") or []))
            if not number or number in seen:
                continue
            links = row.get("links") or []
            link = next((item for item in links if number in item.get("text", "").upper()), None)
            row_values = list(row.get("values") or row.get("cells") or []) + [
                item.get("text", "") for item in links
            ]
            expected_value = next(
                (
                    value for value in row_values
                    if expected_name and (
                        _normalized_dcn_name(value) == _normalized_dcn_name(expected_name)
                        or _normalized_dcn_name(expected_name) in _normalized_dcn_name(value)
                    )
                ),
                "",
            )
            # Attribute values can include surrounding grid text.  Once the
            # unique expected name is present, retain the canonical name for
            # the exact-match filter below.
            name = (expected_name if expected_value else "") or next((item.get("text", "") for item in links if item.get("text") and item is not link), "")
            if not name:
                name = next((cell for cell in row.get("cells", []) if cell and number not in cell.upper()), "")
            found.append({"number": number, "name": name, "url": (link or {}).get("url", "")})
            created_at = _change_object_timestamp(row.get("timestamps") or row.get("cells"))
            found[-1]["created_at"] = created_at
            seen.add(number)
        if completed_at:
            cutoff = completed_at.replace(second=0, microsecond=0)
            expected = _normalized_dcn_name(expected_name)
            found = [
                item for item in found
                if (not expected or _normalized_dcn_name(item.get("name")) == expected)
                and (
                    not item.get("created_at")
                    or item["created_at"] >= cutoff
                )
            ]
            # Some Windchill environments (notably QA) do not render a created
            # timestamp in the Change Objects folder grid.  The generated DCN
            # name is unique for the uploaded workbook, so an exact-name row is
            # still authoritative there.  Prefer timestamped matches when the
            # grid does provide them and enforce the completion cutoff above.
            found.sort(key=lambda item: (
                item.get("created_at") is None,
                abs((item["created_at"] - completed_at).total_seconds())
                if item.get("created_at") else 0,
            ))
        else:
            found.sort(key=lambda item: item.get("number", ""), reverse=True)
        if expected_name and not completed_at:
            found.sort(key=lambda item: item.get("name") != expected_name)
        found = found[:limit]
        for item in found:
            if isinstance(item.get("created_at"), datetime):
                item["created_at"] = item["created_at"].isoformat(sep=" ", timespec="seconds")
        steps.append("Collected latest DCN number(s) from Change Objects: " + (", ".join(item["number"] for item in found) or "none found"))
        return found
    except Exception as exc:
        steps.append(f"Could not verify DCNs in Change Objects: {exc}")
        return []


# ── Add Resulting Objects ──────────────────────────────────────────────────────

def _add_resulting_objects(driver, parts, steps):
    """Navigate to Resulting Objects section and add each part."""
    # Try to open the Resulting Objects tab
    ro = _find_text(
        driver, "Resulting Objects",
        tags=("a", "span", "li", "button"), timeout=10
    )
    if ro:
        _js_click(driver, ro)
        _workflow_pause(driver, "form_refresh_wait", "Opening Resulting Objects")
        steps.append("Opened 'Resulting Objects' section")
    else:
        steps.append("Warning: 'Resulting Objects' tab not found; will try Add from current view")

    added = 0
    for part in parts:
        try:
            if _add_one_part(driver, part, steps):
                added += 1
        except Exception as exc:
            steps.append(f"  Failed to add {part.get('number', '?')}: {exc}")

    return added


def _add_one_part(driver, part, steps):
    """Add a single part to the Resulting Objects table."""
    number = part.get("number", "")

    # Click the Add / Find button
    for label in ("Add", "Find...", "Add Existing...", "Add Part", "Add Object"):
        btn = _find_text(driver, label, tags=("button", "a"), timeout=4)
        if btn:
            _js_click(driver, btn)
            _workflow_pause(driver, "form_refresh_wait", "Opening object search")
            break
    else:
        steps.append(f"  No 'Add' button found for {number}")
        return False

    # Enter the part number in the search dialog
    input_selectors = [
        (By.XPATH, "//input[@name='number' or @name='name' or @name='search']"),
        (By.XPATH, "//input[contains(@placeholder,'Number') or contains(@placeholder,'Search')]"),
        (By.XPATH, "(//input[@type='text'])[last()]"),
    ]
    fld = None
    for sel in input_selectors:
        try:
            fld = WebDriverWait(driver, 5).until(EC.element_to_be_clickable(sel))
            break
        except TimeoutException:
            continue

    if not fld:
        steps.append(f"  Search dialog not found for {number}")
        return False

    fld.clear()
    fld.send_keys(number)
    _workflow_pause(driver, "wizard_transition_wait", "Preparing object search")

    # Submit the search
    for label in ("Search", "Find", "Go", "OK"):
        btn = _find_text(driver, label, tags=("button", "a"), timeout=3)
        if btn:
            _js_click(driver, btn)
            _workflow_pause(driver, "form_refresh_wait", "Searching for object")
            break

    # Select the first checkbox result
    cb_selectors = [
        (By.XPATH, f"//tr[contains(., '{number}')]//input[@type='checkbox']"),
        (By.XPATH, "(//input[@type='checkbox'])[1]"),
    ]
    cb = None
    for sel in cb_selectors:
        try:
            cb = WebDriverWait(driver, 5).until(EC.element_to_be_clickable(sel))
            break
        except TimeoutException:
            continue

    if cb:
        _js_click(driver, cb)
        _workflow_pause(driver, "wizard_transition_wait", "Selecting search result")

    # Confirm
    for label in ("OK", "Add", "Select", "Finish"):
        btn = _find_text(driver, label, tags=("button",), timeout=3)
        if btn:
            _js_click(driver, btn)
            _workflow_pause(driver, "form_refresh_wait", "Adding search result")
            steps.append(f"  Added: {number}")
            return True

    return False
