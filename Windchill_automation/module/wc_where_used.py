"""
wc_where_used.py — Find where parts/documents are used in TEST Windchill.

Strategies (in order):
  1. Navigate to the part info page via OID URL, look for "Where Used" tab.
  2. If no tab, try Actions menu → Where Used.
  3. Parse the resulting table.
"""
import time

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException

from Windchill_automation.module import wc_driver as _wcd  # read TEST_WC_BASE dynamically
from Windchill_automation.module.wc_search import _parse_table, _js_click, _find_text


def find_where_used(driver, parts, steps):
    """
    For each part in the list find where it is used.

    Args:
        parts: list of {"number": ..., "oid": ..., ...}
    Returns:
        {
            "success": bool,
            "where_used": {part_number: [row_dicts]},
            "steps": [str]
        }
    """
    where_used = {}

    for part in parts:
        number = part.get("number", "unknown")
        oid    = part.get("oid", "")
        steps.append(f"Where Used: {number}")

        try:
            rows = _where_used_for_part(driver, number, oid, steps)
            where_used[number] = rows
            steps.append(f"  → {len(rows)} parent(s) found")
        except Exception as exc:
            steps.append(f"  → Error: {exc}")
            where_used[number] = []

    return {"success": True, "where_used": where_used, "steps": steps}


# ── Internal ───────────────────────────────────────────────────────────────────

def _where_used_for_part(driver, number, oid, steps):
    """Navigate to a part and trigger Where Used lookup."""
    _navigate_to_part(driver, number, oid, steps)

    # Strategy 1: dedicated "Where Used" tab
    wu_tab = _find_text(
        driver, "Where Used",
        tags=("a", "button", "span", "li"), timeout=10
    )
    if wu_tab:
        steps.append("  Clicking 'Where Used' tab")
        _js_click(driver, wu_tab)
        time.sleep(3)
        return _parse_table(driver, steps, timeout=10)

    # Strategy 2: Actions > Where Used
    steps.append("  No tab — trying Actions menu")
    return _where_used_via_actions(driver, steps)


def _navigate_to_part(driver, number, oid, steps):
    """Open the part info page."""
    from urllib.parse import quote

    if oid:
        if oid.startswith("http"):
            driver.get(oid)
        elif oid.startswith("OR:") or oid.startswith("OR%3A"):
            driver.get(
                f"{_wcd.TEST_WC_BASE}/app/#ptc1/tcomp/infoPage?oid={quote(oid)}"
            )
        else:
            driver.get(oid)
        time.sleep(4)
        return

    # No OID — try to find and click the part link on the current page
    link = _find_text(driver, number, tags=("a",), timeout=5)
    if link:
        _js_click(driver, link)
        time.sleep(4)
        return

    raise RuntimeError(
        f"Cannot navigate to part '{number}': no OID or link found. "
        "Run Search first so parts have valid OIDs."
    )


def _where_used_via_actions(driver, steps):
    """Open the Actions dropdown and click 'Where Used'."""
    for label in ("Actions", "Action"):
        btn = _find_text(driver, label, tags=("button", "a", "span"), timeout=5)
        if btn:
            _js_click(driver, btn)
            time.sleep(1)

            wu = _find_text(
                driver, "Where Used",
                tags=("a", "li", "span", "div"), timeout=5
            )
            if wu:
                _js_click(driver, wu)
                time.sleep(3)
                return _parse_table(driver, steps, timeout=10)

    steps.append("  'Where Used' not found in Actions menu")
    return []
