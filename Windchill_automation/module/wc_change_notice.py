"""
wc_change_notice.py — Create a Change Notice in TEST Windchill and add resulting objects.

Workflow:
  1. Navigate to product context.
  2. Open Change Management section in left nav.
  3. Click New → Change Notice.
  4. Fill Name + Description, save.
  5. Add selected parts to the "Resulting Objects" table.
"""
import re
import time

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException

from Windchill_automation.module.wc_search import navigate_to_product, _js_click, _find_text


# ── Public ─────────────────────────────────────────────────────────────────────

def create_change_notice(driver, product_name, cn_name, cn_description, parts, steps):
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
        _open_change_management(driver, steps)
        cn_number, cn_url = _create_cn_form(driver, cn_name, cn_description, steps)

        added = 0
        if parts:
            steps.append(f"Adding {len(parts)} resulting object(s)...")
            added = _add_resulting_objects(driver, parts, steps)

        return {
            "success":   True,
            "cn_number": cn_number,
            "cn_url":    cn_url,
            "added":     added,
            "steps":     steps,
        }

    except Exception as exc:
        steps.append(f"Error: {exc}")
        return {"success": False, "message": str(exc), "steps": steps}


# ── Navigation ─────────────────────────────────────────────────────────────────

def _open_change_management(driver, steps):
    """Click the Change Management node in the product left-nav tree."""
    labels = ["Change Management", "Change", "Changes", "Engineering Changes",
              "Change Administration"]
    for label in labels:
        el = _find_text(driver, label, tags=("a", "span"), timeout=5)
        if el:
            _js_click(driver, el)
            time.sleep(3)
            steps.append(f"Opened '{label}' section")
            return

    steps.append("Warning: Change Management section not found; staying on current page")


# ── CN Creation ────────────────────────────────────────────────────────────────

def _create_cn_form(driver, cn_name, cn_description, steps):
    """Click New → Change Notice and fill the wizard form."""
    _click_new_button(driver, steps)
    _select_cn_type(driver, steps)
    _fill_form_fields(driver, cn_name, cn_description, steps)
    return _submit_form(driver, steps)


def _click_new_button(driver, steps):
    """Click the toolbar New button."""
    selectors = [
        (By.XPATH, "//button[normalize-space(text())='New']"),
        (By.XPATH, "//a[normalize-space(text())='New']"),
        (By.XPATH, "//button[contains(@title,'New') or contains(@id,'new')]"),
        (By.XPATH, "//*[contains(@class,'new-btn') or contains(@class,'toolbar-new')]"),
    ]
    for sel in selectors:
        try:
            btn = WebDriverWait(driver, 6).until(EC.element_to_be_clickable(sel))
            _js_click(driver, btn)
            time.sleep(2)
            steps.append("Clicked 'New' button")
            return
        except TimeoutException:
            continue

    steps.append("Warning: 'New' button not found; the form may not open automatically")


def _select_cn_type(driver, steps):
    """Select 'Change Notice' from the New type dropdown."""
    for label in ("Change Notice", "ECN", "Engineering Change Notice"):
        el = _find_text(driver, label, tags=("a", "li", "span", "div"), timeout=5)
        if el:
            _js_click(driver, el)
            time.sleep(3)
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
    for sel in selectors:
        try:
            fld = WebDriverWait(driver, 4).until(EC.element_to_be_clickable(sel))
            fld.clear()
            fld.send_keys(value)
            steps.append(f"Filled {label}: {value[:60]}")
            return
        except TimeoutException:
            continue
    steps.append(f"Warning: {label} field not found on form")


def _submit_form(driver, steps):
    """Click OK/Save/Finish, wait for redirect, return (cn_number, cn_url)."""
    save_selectors = [
        (By.XPATH, "//button[normalize-space(text())='OK']"),
        (By.XPATH, "//button[normalize-space(text())='Save']"),
        (By.XPATH, "//button[normalize-space(text())='Finish']"),
        (By.XPATH, "//button[normalize-space(text())='Next']"),
        (By.XPATH, "//input[@type='submit']"),
        (By.XPATH, "//button[contains(@class,'primary') or contains(@class,'submit')]"),
    ]
    for sel in save_selectors:
        try:
            btn = WebDriverWait(driver, 5).until(EC.element_to_be_clickable(sel))
            _js_click(driver, btn)
            time.sleep(4)
            steps.append("Form submitted")
            break
        except TimeoutException:
            continue

    cn_number = _extract_cn_number(driver)
    cn_url    = driver.current_url
    steps.append(f"CN created: {cn_number}  |  URL: {cn_url[:80]}")
    return cn_number, cn_url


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
        time.sleep(2)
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
            time.sleep(2)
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
    time.sleep(1)

    # Submit the search
    for label in ("Search", "Find", "Go", "OK"):
        btn = _find_text(driver, label, tags=("button", "a"), timeout=3)
        if btn:
            _js_click(driver, btn)
            time.sleep(2)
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
        time.sleep(1)

    # Confirm
    for label in ("OK", "Add", "Select", "Finish"):
        btn = _find_text(driver, label, tags=("button",), timeout=3)
        if btn:
            _js_click(driver, btn)
            time.sleep(2)
            steps.append(f"  Added: {number}")
            return True

    return False
