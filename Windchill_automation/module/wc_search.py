"""
wc_search.py — Search TEST Windchill for parts/documents by type + lifecycle state.

Strategy:
  1. Load the home page; scan links for PDMLinkProduct OIDs to discover products.
     (advSearch?type=wt.pdmlink.PDMLinkProduct causes a 500 on this instance.)
  2. Click the product link; capture its container OID from the href.
  3. Use advSearch with type + containerRef (product OID) to find parts/documents.
  4. Fall back to clicking the Parts/Documents folder in the left-nav tree.
  5. Parse the results table and filter by lifecycle state / keyword.
"""
import re
import time
from urllib.parse import quote, unquote

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, StaleElementReferenceException

from Windchill_automation.module import wc_driver as _wcd  # read TEST_WC_BASE dynamically

TIMEOUT = 20

PART_TYPE_LABELS = {
    "wt.part.WTPart":           "Part (WTPart)",
    "wt.doc.WTDocument":        "Document (WTDocument)",
    "wt.change2.WTChangeNotice":"Change Notice",
    "wt.change2.WTChangeOrder2":"Change Order",
    "wt.change2.WTChangeRequest2":"Change Request",
}

LIFECYCLE_STATES = ["INWORK", "RELEASED", "UNDERREVIEW", "REWORK", "OBSOLETE"]


# ── Helpers ────────────────────────────────────────────────────────────────────

def _wait_click(driver, locator, timeout=TIMEOUT):
    return WebDriverWait(driver, timeout).until(
        EC.element_to_be_clickable(locator)
    )


def _js_click(driver, el):
    try:
        el.click()
    except Exception:
        driver.execute_script("arguments[0].click();", el)


def _find_text(driver, text, tags=("a", "button", "span"), timeout=8, exact=True):
    """Find first clickable element matching text."""
    for tag in tags:
        xpath = (
            f"//{tag}[normalize-space(text())='{text}']" if exact
            else f"//{tag}[contains(normalize-space(text()), '{text}')]"
        )
        try:
            return WebDriverWait(driver, max(2, timeout // len(tags))).until(
                EC.element_to_be_clickable((By.XPATH, xpath))
            )
        except TimeoutException:
            continue
    return None


_VALID_CONTAINER_TYPES = (
    "wt.pdmlink.PDMLinkProduct",
    "wt.pdmlink.PDMLinkLibrary",
    "wt.inf.container.OrgContainer",
    "wt.projmgmt.admin.Project2",
)

def _extract_oid(url):
    """
    Pull the PRODUCT/LIBRARY container OID from a Windchill URL.

    Only returns OIDs whose type is a valid Windchill container
    (PDMLinkProduct, PDMLinkLibrary, etc.).  Rejects Change Order,
    WTPart, WTDocument and other non-container OIDs that would cause
    Windchill to return a 500 "unable to determine context type" error.

    Home-page product links use containerRef=OR:wt.pdmlink.PDMLinkProduct:...
    Info-page links use oid=OR:...  — scan both by matching any OR:type:id
    pattern regardless of parameter name.
    """
    decoded = unquote(url)
    for m in re.finditer(r'(OR[:\.][\w\.]+[:\.][\d]+)', decoded):
        candidate = m.group(1)
        if any(t in candidate for t in _VALID_CONTAINER_TYPES):
            return candidate
    return None


# ── Public API ─────────────────────────────────────────────────────────────────

def get_products(driver, steps=None):
    """
    Return list of product names by scanning the home page for PDMLinkProduct links.

    The home page shows Workspaces, Tasks, DCNs, and Products all mixed together.
    We filter by checking each link's href for a valid PDMLinkProduct OID — only
    links that point to a real product container pass through.
    """
    if steps is None:
        steps = []
    steps.append("Loading home page to discover products (filtering by PDMLinkProduct OID)...")
    driver.get(f"{_wcd.TEST_WC_BASE}/app/")
    time.sleep(5)

    products = []
    seen_oids = set()

    try:
        all_links = driver.find_elements(By.TAG_NAME, "a")
        for link in all_links:
            try:
                href = link.get_attribute("href") or ""
                oid = _extract_oid(href)
                if oid and oid not in seen_oids:
                    name = link.text.strip()
                    if name:
                        seen_oids.add(oid)
                        products.append(name)
            except StaleElementReferenceException:
                continue
    except Exception as exc:
        steps.append(f"Warning scanning links: {exc}")

    steps.append(f"Found {len(products)} product(s).")
    return products


def navigate_to_product(driver, product_name, steps):
    """
    Find the product on the home page and return its PDMLinkProduct OID.

    Uses the home page (not advSearch) because advSearch?type=wt.pdmlink.PDMLinkProduct
    causes a Windchill 500 error on this instance. Products appear on the home page
    alongside Workspaces/DCNs — we identify them by checking the link href for a
    valid PDMLinkProduct container OID.
    """
    steps.append(f"Finding product '{product_name}' on home page...")
    driver.get(f"{_wcd.TEST_WC_BASE}/app/")
    time.sleep(5)

    product_el, oid = _find_product_link(driver, product_name)

    if not product_el:
        raise RuntimeError(
            f"Product '{product_name}' not found on the home page. "
            "Use the ↻ button to reload the product list and pick the exact name."
        )

    _js_click(driver, product_el)
    time.sleep(4)

    if not oid:
        oid = _extract_oid(driver.current_url)

    steps.append(f"Product '{product_name}' | OID: {oid or 'not found — search will run without container filter'}")
    return oid


def _find_product_link(driver, product_name):
    """
    Scan all page links for one whose text matches product_name.

    Prefers links that also carry a valid PDMLinkProduct OID in the href,
    since that confirms it is an actual product and gives us the containerRef
    we need for subsequent part searches.

    Returns (element, oid_or_None).
    """
    name_lower = product_name.strip().lower()
    best_el, best_oid = None, None

    try:
        all_links = driver.find_elements(By.TAG_NAME, "a")
        for link in all_links:
            try:
                text = link.text.strip()
                if not text:
                    continue
                if text.lower() == name_lower or name_lower in text.lower():
                    href = link.get_attribute("href") or ""
                    oid = _extract_oid(href)
                    if oid:
                        return link, oid
                    # Keep as fallback even without a recognised OID
                    if best_el is None:
                        best_el = link
            except StaleElementReferenceException:
                continue
    except Exception:
        pass

    return best_el, best_oid


def search_parts(driver, product_name, part_types, lifecycle_states, keyword, steps):
    """
    Search for parts/documents in a product.

    Returns:
        {
            "success": bool,
            "parts":   [{"number", "name", "state", "type", "version", "oid"}, ...],
            "steps":   [str, ...]
        }
    """
    try:
        product_oid = navigate_to_product(driver, product_name, steps)
        all_results = []

        for ptype in (part_types or ["wt.part.WTPart"]):
            steps.append(f"Searching type: {ptype}")

            rows = _search_url(driver, product_oid, ptype, steps)

            if not rows:
                steps.append("URL search returned 0 — trying folder browse...")
                rows = _browse_folder(driver, ptype, steps)

            # Lifecycle-state filter
            if lifecycle_states:
                before = len(rows)
                rows = [
                    r for r in rows
                    if r.get("state", "").replace(" ", "").upper()
                    in [s.replace(" ", "").upper() for s in lifecycle_states]
                ]
                steps.append(
                    f"State filter ({lifecycle_states}): {before} → {len(rows)} rows"
                )

            # Keyword filter
            if keyword:
                rows = [
                    r for r in rows
                    if keyword.lower() in r.get("number", "").lower()
                    or keyword.lower() in r.get("name", "").lower()
                ]

            for r in rows:
                r.setdefault("type", ptype)
            all_results.extend(rows)

        steps.append(f"Search complete — {len(all_results)} item(s) found")
        return {"success": True, "parts": all_results, "steps": steps}

    except Exception as exc:
        steps.append(f"Search failed: {exc}")
        return {"success": False, "message": str(exc), "parts": [], "steps": steps}


# ── Internal search strategies ──────────────────────────────────────────────────

def _search_url(driver, product_oid, ptype, steps):
    """Navigate to Windchill advanced-search URL for a specific type."""
    url = f"{_wcd.TEST_WC_BASE}/app/#ptc1/tcomp/advSearch?type={quote(ptype)}"

    # Only add containerRef when it's a valid Product/Library OID.
    # Passing a Change Order or Part OID causes Windchill 500 error.
    if product_oid and any(t in product_oid for t in _VALID_CONTAINER_TYPES):
        url += f"&containerRef={quote(product_oid)}"
        steps.append(f"Searching with container filter: {product_oid.split(':')[1] if ':' in product_oid else product_oid}")
    else:
        steps.append("No valid container OID — searching globally (results may include all products)")

    driver.get(url)
    time.sleep(5)
    return _parse_table(driver, steps, timeout=15)


def _browse_folder(driver, ptype, steps):
    """Click into a Parts or Documents folder in the left-nav tree."""
    folder_map = {
        "wt.part.WTPart":    ["Parts", "Part Library", "Parts Library"],
        "wt.doc.WTDocument": ["Documents", "Document Library", "Docs"],
    }
    folders = folder_map.get(ptype, ["Parts", "Documents"])

    for folder in folders:
        el = _find_text(driver, folder, tags=("a", "span"), timeout=5)
        if el:
            steps.append(f"Clicking folder '{folder}'")
            _js_click(driver, el)
            time.sleep(3)
            rows = _parse_table(driver, steps, timeout=10)
            if rows:
                return rows

    return []


# ── Table parsing ──────────────────────────────────────────────────────────────

def _parse_table(driver, steps, timeout=15):
    """Parse the visible Windchill results table into a list of dicts."""
    results = []
    try:
        WebDriverWait(driver, timeout).until(
            EC.presence_of_element_located(
                (By.XPATH,
                 "//table//tr[td] | //div[@role='grid']//div[@role='row']")
            )
        )
        time.sleep(2)

        rows = driver.find_elements(By.XPATH, "//table//tr[td]")
        if not rows:
            rows = driver.find_elements(
                By.XPATH, "//div[@role='row'][.//div[@role='gridcell']]"
            )

        steps.append(f"Parsing {len(rows)} table row(s)...")

        for row in rows:
            try:
                data = _parse_row(row)
                if data:
                    results.append(data)
            except StaleElementReferenceException:
                continue

    except TimeoutException:
        steps.append("No results table found within timeout")

    return results


def _parse_row(row):
    """Extract {number, name, state, version, oid} from one table row."""
    cells = row.find_elements(By.XPATH, ".//td | .//div[@role='gridcell']")
    if len(cells) < 2:
        return None

    texts = [c.text.strip() for c in cells if c.text.strip()]

    # Skip header rows
    header_words = {"number", "name", "state", "version", "type", "title"}
    if any(t.lower() in header_words for t in texts[:3]):
        return None

    STATE_SET = {
        "INWORK", "IN WORK", "RELEASED", "UNDERREVIEW", "UNDER REVIEW",
        "REWORK", "OBSOLETE", "INREVIEW", "IN REVIEW",
    }

    data = {"number": "", "name": "", "state": "", "version": "", "oid": ""}

    # Extract OID from any link
    links = row.find_elements(By.TAG_NAME, "a")
    for link in links:
        href = link.get_attribute("href") or ""
        if "oid=" in href or "infoPage" in href:
            data["oid"] = href
            t = link.text.strip()
            if t and not data["number"]:
                data["number"] = t
            break

    for text in texts:
        upper = text.replace(" ", "").upper()
        if upper in {s.replace(" ", "") for s in STATE_SET}:
            data["state"] = text
        elif re.match(r'^\d+(\.\d+)*[A-Z]?$', text) and len(text) <= 8:
            data["version"] = text
        elif re.match(r'^[A-Za-z0-9][\w\-\.]+$', text) and len(text) >= 3 and not data["number"]:
            data["number"] = text
        elif data["number"] and not data["name"] and len(text) > 2:
            data["name"] = text

    if not (data["number"] or data["name"]):
        return None

    return data
