"""
wc_search.py — Search TEST Windchill for parts/documents by type + lifecycle state.

Strategy:
  1. Load the home page; scan links for PDMLinkProduct OIDs to discover products.
     (advSearch?type=wt.pdmlink.PDMLinkProduct causes a 500 on this instance.)
  2. Click the product link; capture its container OID from the href.
  3. Search through Windchill's supported global-search control and Part facet.
  4. Fall back to clicking the Parts/Documents folder in the left-nav tree.
  5. Parse the results table and filter by lifecycle state / keyword.
"""
import re
import time
from urllib.parse import unquote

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
    # Use the page's native click first. Selenium's click/visibility atoms are
    # incompatible with the current Edge 155 build on the automation host.
    try:
        driver.execute_script("arguments[0].click();", el)
    except Exception:
        el.click()


def _find_text(driver, text, tags=("a", "button", "span"), timeout=8, exact=True):
    """Find a text element without Selenium's Edge-incompatible visibility atom."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        for tag in tags:
            xpath = (
                f"//{tag}[normalize-space(text())='{text}']" if exact
                else f"//{tag}[contains(normalize-space(text()), '{text}')]"
            )
            elements = driver.find_elements(By.XPATH, xpath)
            if elements:
                return elements[0]
        time.sleep(0.25)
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

def get_products(driver, steps=None, exclude_do_not_use=True):
    """
    Return list of product names by scanning the home page for PDMLinkProduct links.

    The home page shows Workspaces, Tasks, DCNs, and Products all mixed together.
    We filter by checking each link's href for a valid PDMLinkProduct OID — only
    links that point to a real product container pass through.
    """
    if steps is None:
        steps = []
    steps.append("Opening Browse > Recent Products > View All...")
    driver.get(f"{_wcd.TEST_WC_BASE}/app/#ptc1/comp/netmarkets.product.list")
    time.sleep(5)

    products = []
    seen_oids = set()

    try:
        # A reused Edge session preserves the table's previous scroll offset.
        # Always rewind the product grid or the dropdown contains only the
        # alphabetic tail that happened to be visible in the last session.
        driver.execute_script("""
            const grids = Array.from(document.querySelectorAll('.x-grid3-scroller'))
              .filter(e => e.scrollHeight > e.clientHeight);
            grids.forEach(grid => {
              grid.scrollTop = 0;
              grid.dispatchEvent(new Event('scroll', {bubbles:true}));
            });
        """)
        time.sleep(1)

        # The product grid virtualizes its rows. Walk its internal scrollbar so
        # all products (not only the first visible page) enter the DOM.
        stagnant_rounds = 0
        for _ in range(200):
            all_links = driver.find_elements(By.TAG_NAME, "a")
            for link in all_links:
                try:
                    if driver.execute_script("return !!arguments[0].closest('#navigatorPanel')", link):
                        continue
                    href = link.get_dom_attribute("href") or ""
                    oid = _extract_oid(href)
                    if oid and oid not in seen_oids:
                        name = link.text.strip()
                        if name:
                            seen_oids.add(oid)
                            products.append(name)
                except StaleElementReferenceException:
                    continue

            scroll = driver.execute_script("""
                const grids = Array.from(document.querySelectorAll('.x-grid3-scroller'))
                  .filter(e => e.scrollHeight > e.clientHeight);
                if (!grids.length) return {moved:false};
                const grid = grids.reduce((a,b) => b.scrollHeight > a.scrollHeight ? b : a);
                const before = grid.scrollTop;
                grid.scrollTop = Math.min(grid.scrollTop + Math.max(300, grid.clientHeight * .8),
                                          grid.scrollHeight - grid.clientHeight);
                grid.dispatchEvent(new Event('scroll', {bubbles:true}));
                return {moved:grid.scrollTop > before, top:grid.scrollTop};
            """)
            if not scroll or not scroll.get("moved"):
                stagnant_rounds += 1
                if stagnant_rounds >= 3:
                    break
            else:
                stagnant_rounds = 0
            time.sleep(0.35)
    except Exception as exc:
        steps.append(f"Warning scanning links: {exc}")

    if exclude_do_not_use:
        products = [name for name in products if not _is_do_not_use_product(name)]
    products.sort(key=str.casefold)
    steps.append(f"Found {len(products)} product(s) in the full product list.")
    driver.get(f"{_wcd.TEST_WC_BASE}/app/#ptc1/homepage")
    steps.append("Returned Windchill to the home page after loading products.")
    return products


def _is_do_not_use_product(name):
    """Identify the X-DO NOT USE naming family regardless of separators."""
    compact = re.sub(r"[^a-z0-9]+", "", str(name or "").casefold())
    return compact.startswith("xdonotuse")


def navigate_to_product(driver, product_name, steps):
    """
    Find the product on the home page and return its PDMLinkProduct OID.

    Uses the home page (not advSearch) because advSearch?type=wt.pdmlink.PDMLinkProduct
    causes a Windchill 500 error on this instance. Products appear on the home page
    alongside Workspaces/DCNs — we identify them by checking the link href for a
    valid PDMLinkProduct container OID.
    """
    if _is_do_not_use_product(product_name):
        raise ValueError(f"Product '{product_name}' is marked X_DO_NOT_USE")

    # Creation wizards close themselves after Submit Later.  Always recover
    # the surviving parent/search tab before issuing the next navigation.
    _wcd.recover_surviving_window(driver, steps)
    steps.append(f"Finding product '{product_name}' in Browse > View All...")
    driver.get(f"{_wcd.TEST_WC_BASE}/app/#ptc1/comp/netmarkets.product.list")
    time.sleep(5)

    product_el, oid = _find_product_link(driver, product_name)

    if not product_el:
        try:
            field = driver.find_element(By.ID, "netmarkets.product.list.searchInListTextBox")
            driver.execute_script("""
                const e=arguments[0], value=arguments[1];
                e.focus(); e.value=value;
                e.dispatchEvent(new Event('input',{bubbles:true}));
                e.dispatchEvent(new Event('change',{bubbles:true}));
                ['keydown','keypress','keyup'].forEach(type => e.dispatchEvent(
                    new KeyboardEvent(type,{key:'Enter',code:'Enter',keyCode:13,which:13,bubbles:true})));
            """, field, product_name)
            time.sleep(4)
            product_el, oid = _find_product_link(driver, product_name)
            if product_el:
                steps.append("Filtered the full product table to the requested product")
        except Exception as exc:
            steps.append(f"Product-table filter unavailable: {exc}")

    # The full list virtualizes rows, so scroll until the requested hyperlink
    # is materialized, then click that real table link into Product > Folders.
    for _ in range(30):
        if product_el:
            break
        scroll = driver.execute_script("""
            const grids = Array.from(document.querySelectorAll('.x-grid3-scroller'))
              .filter(e => e.scrollHeight > e.clientHeight);
            if (!grids.length) return false;
            const grid = grids.reduce((a,b) => b.scrollHeight > a.scrollHeight ? b : a);
            const before = grid.scrollTop;
            grid.scrollTop = Math.min(grid.scrollTop + Math.max(300, grid.clientHeight * .8),
                                      grid.scrollHeight - grid.clientHeight);
            grid.dispatchEvent(new Event('scroll', {bubbles:true}));
            return grid.scrollTop > before;
        """)
        if not scroll:
            break
        time.sleep(0.5)
        product_el, oid = _find_product_link(driver, product_name)

    # Fallback for older Windchill layouts where the full product table route
    # is unavailable but Browse > Recent Products is populated.
    if not product_el:
        try:
            browse = driver.find_element(By.ID, "object_main_navigation_nav")
            _js_click(driver, browse)
            time.sleep(3)
            product_el, oid = _find_product_link(driver, product_name)
            if product_el:
                steps.append("Opened Navigator > Browse to resolve the product context")
        except Exception as exc:
            steps.append(f"Navigator Browse fallback unavailable: {exc}")

    if not product_el:
        raise RuntimeError(
            f"Product '{product_name}' not found in the full product list. "
            "Reload the product dropdown and pick the exact name."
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
        # Prefer the full Products grid. The Navigator may contain a same-name
        # recent-product tree link whose click only expands the tree.
        all_links = driver.find_elements(By.TAG_NAME, "a")
        for link in all_links:
            try:
                if driver.execute_script("return !!arguments[0].closest('#navigatorPanel')", link):
                    continue
                text = link.text.strip()
                if not text:
                    continue
                if text.lower() == name_lower and not _is_do_not_use_product(text):
                    # get_attribute() in some Selenium/Edge combinations can
                    # fail while loading Selenium's boolean-property helper.
                    # The raw DOM attribute is all this lookup requires.
                    href = link.get_dom_attribute("href") or ""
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

            rows = _search_url(driver, product_oid, ptype, steps, keyword)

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

def _search_url(driver, product_oid, ptype, steps, keyword=""):
    """Use Windchill's supported search control; direct advSearch URLs fail in TEST."""
    if not keyword:
        steps.append("No exact keyword supplied; using the product folder table.")
        return []

    steps.append(f"Searching {PART_TYPE_LABELS.get(ptype, ptype)} through global search")
    try:
        field = driver.find_element(By.ID, "gloabalSearchField")
    except Exception:
        candidates = driver.find_elements(
            By.CSS_SELECTOR,
            "input[id*='lobalSearch'], input[placeholder*='Search'], input[title*='Search']",
        )
        field = candidates[0] if candidates else None
    if field is None:
        raise RuntimeError("Windchill global search field was not found after opening the product.")

    if ptype == "wt.part.WTPart":
        selected_type = driver.execute_script(r"""
            const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);
              return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'};
            const selects=[...document.querySelectorAll('select')].filter(visible);
            for(const select of selects){
              const option=[...select.options].find(o =>
                /wt\.part\.WTPart/i.test(o.value||'') || /^Part$/i.test((o.textContent||'').trim()));
              if(option){select.value=option.value;option.selected=true;
                select.dispatchEvent(new Event('change',{bubbles:true}));return true;}
            }
            return false;
        """)
        steps.append(
            "Global search type set to Part (WTPart)" if selected_type
            else "WTPart selector was not exposed; the Part results facet will be enforced"
        )

    driver.execute_script("""
        const field=arguments[0], value=arguments[1];
        field.focus(); field.value=value;
        field.dispatchEvent(new Event('input',{bubbles:true}));
        field.dispatchEvent(new Event('change',{bubbles:true}));
    """, field, keyword)
    triggers = driver.find_elements(
        By.CSS_SELECTOR,
        "#globalSearch img.global-search-trigger, #globalSearch button, [id*='globalSearch'] img",
    )
    if triggers:
        _js_click(driver, triggers[0])
    else:
        driver.execute_script("""
            const field=arguments[0];
            ['keydown','keypress','keyup'].forEach(type => field.dispatchEvent(
              new KeyboardEvent(type,{key:'Enter',code:'Enter',keyCode:13,which:13,bubbles:true})));
        """, field)

    time.sleep(5)
    page_text = driver.find_element(By.TAG_NAME, "body").text
    if "TypeBasedRedirectionInterceptor" in page_text or "Windchill Error" in page_text:
        raise RuntimeError("Windchill returned an error while opening search results.")
    if "infopage" in driver.current_url.casefold():
        result = _part_from_info_page(driver, keyword, page_text)
        if result:
            steps.append("Exact global search opened the matching Part information page")
            return [result]
    if ptype == "wt.part.WTPart":
        _select_part_refiner(driver, steps)
    return _parse_table(driver, steps, timeout=15, expected_number=keyword)


def _part_from_info_page(driver, keyword, page_text):
    """Read the minimum routing fields when an exact search auto-opens one result."""
    url = driver.current_url
    if "wt.part.WTPart" not in unquote(url):
        return None
    compact = re.sub(r"\s+", " ", page_text or "")
    state = ""
    for candidate in ("UNDER REVIEW", "IN WORK", "RELEASED", "REWORK", "OBSOLETE"):
        if re.search(rf"\b{re.escape(candidate)}\b", compact, re.I):
            state = candidate
            break
    title = re.sub(r"\s*[-|].*$", "", driver.title or "").strip()
    version_match = re.search(
        r"\bVersion\s*[:\-]?\s*(\d+(?:\.\d+)+)", compact, re.I
    )
    version = version_match.group(1) if version_match else ""
    return {
        "number": keyword,
        "name": title if title.casefold() != keyword.casefold() else "",
        "state": state,
        "version": version,
        "revision": _revision_from_version(version),
        "oid": url,
    }


def _select_part_refiner(driver, steps):
    """Select the Part facet when global search returns several object types."""
    try:
        toggle = driver.execute_script("""
            const fieldset=document.getElementById('_Type_');
            return fieldset && fieldset.classList.contains('x-panel-collapsed')
              ? fieldset.querySelector('legend,.x-tool-toggle') : null;
        """)
        if toggle is not None:
            _js_click(driver, toggle)
            time.sleep(1)
        control = driver.execute_script(r"""
            const norm=s=>(s||'').replace(/\s+/g,' ').trim();
            const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);
              return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'};
            const facet=document.getElementById('typeAndContextFacet');
            const items=[...document.querySelectorAll('a,button,input,label,[role="option"],[role="checkbox"]')]
              .filter(visible);
            const inFacet=e=>facet ? facet.contains(e) : /refine results/i.test(
              (e.closest('fieldset,section,div')||{}).innerText||'');
            const item=items.find(e=>inFacet(e)&&/^part(?:s)?(?:\s*\(\d+\))?$/i.test(norm(
              e.innerText||e.value||e.getAttribute('aria-label')||e.title)));
            if(!item) return null;
            if(item.tagName==='LABEL'&&item.htmlFor) return document.getElementById(item.htmlFor)||item;
            return item.tagName==='LABEL' ? (item.querySelector('input')||item) : item;
        """)
        if control is not None:
            selected = driver.execute_script(
                "return arguments[0].checked===true || arguments[0].getAttribute('aria-checked')==='true';",
                control,
            )
            if not selected:
                _js_click(driver, control)
                time.sleep(3)
            steps.append("Applied the Part object-type refiner")
            return True
        else:
            steps.append("Part refiner was not shown; exact-number filtering will validate results")
            return False
    except Exception as exc:
        steps.append(f"Part refiner unavailable; using exact-number validation: {exc}")
        return False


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

def _parse_table(driver, steps, timeout=15, expected_number=None):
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
                    if expected_number and expected_number.casefold() in row.text.casefold():
                        data["number"] = expected_number
                    results.append(data)
            except StaleElementReferenceException:
                continue

    except TimeoutException:
        steps.append("No results table found within timeout")

    return results


def _parse_row(row):
    """Extract number, lifecycle, revision/version and OID from a result row."""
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

    data = {
        "number": "", "name": "", "state": "", "version": "",
        "revision": "", "oid": "",
    }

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
        elif re.match(r'^\d+(?:\.\d+)+(?:\s*\([^)]*\))?$', text) and len(text) <= 30:
            data["version"] = re.match(r'^(\d+(?:\.\d+)+)', text).group(1)
            data["revision"] = _revision_from_version(data["version"])
        elif re.match(r'^[A-Za-z0-9][\w\-\.]+$', text) and len(text) >= 3 and not data["number"]:
            data["number"] = text
        elif data["number"] and not data["name"] and len(text) > 2:
            data["name"] = text

    if not (data["number"] or data["name"]):
        return None

    return data


def _revision_from_version(version):
    """Map Windchill version 05.4 to revision 05 without losing zero padding."""
    value = str(version or "").strip()
    return value.split(".", 1)[0] if value else ""
