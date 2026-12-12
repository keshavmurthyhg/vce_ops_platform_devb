"""
transaction_filter_scraper.py — v9
===================================
Fix: grid count reader was reading "58 objects" from the UNFILTERED view
     and treating filter as confirmed, then reading rows before filter
     settled. Extended the wait + now reads the actual count from the
     (N objects) label reliably.

Fix: WVS KPI — transaction count must come from the grid object count
     shown in Windchill, not from the CSV row count. We now return
     grid_count in the result so the dashboard can display the real number.
"""

import os, re, time, threading, csv
from datetime import datetime, timedelta
from selenium.common.exceptions import InvalidSessionIdException, WebDriverException
from common.utils.date_presets import resolve_date_range
from common.utils.links import WINDCHILL_AUTOMATION_URL
from common.tracker_timing_preferences import tracker_timing
from windchill_monitoring.module.transaction_failure_history import deduplicate_daily_objects

TRANSACTION_URL = (
    f"{WINDCHILL_AUTOMATION_URL}/app/#ptc1/comp/"
    "ext.vce.integration.core.transaction.ui.TransactionTreeBuilder"
    "?oid=OR%3Awt.org.WTUser%3A9643933264&u8=1"
)
HISTORY_CSV = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "data", "history", "transactions_history.csv"
)
CSV_FIELDNAMES = [
    "tx_id", "time", "target", "action", "status",
    "object", "state", "attempts", "notes", "collected_at"
]
_FILTER_LOCK = threading.Lock()
FILTER_POPUP_WIDTH = 520
FILTER_POPUP_HEIGHT = 560

# ── Copy all helper functions from v8 unchanged ───────────────────────────────
# (Only the main entry point and grid-count logic changes)

def _get_driver():
    from windchill_monitoring.module.edge_manager import build_driver, ensure_edge_debug_ready
    ensure_edge_debug_ready()
    return build_driver()

def _bring_to_front(driver):
    """
    switch_to.window() makes a tab the active one for Selenium commands but
    doesn't reliably make it the visually frontmost tab. Chromium can still
    throttle rendering for a tab that isn't really on top even with the
    anti-background-throttling launch flags in edge_manager.py — plausibly
    a contributing factor to "Could not find 'Filter Transaction' button".
    Page.bringToFront is the CDP command that actually raises the tab.
    Confirmed that even this isn't always enough in a multi-step "Run Now"
    run — an earlier step can leave a different OS-level window on top,
    which CDP's tab-level activation can't override.
    edge_manager.bring_edge_to_foreground() handles that layer via a real
    OS window activation call.
    """
    try:
        driver.execute_cdp_cmd("Page.bringToFront", {})
    except Exception as e:
        print(f"[Filter] bringToFront failed (non-fatal): {e}")
    from windchill_monitoring.module.edge_manager import bring_edge_to_foreground
    bring_edge_to_foreground()

def _safe_click(driver, el):
    driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
    driver.execute_script("arguments[0].click();", el)

def _normalize_filter_popup_window(driver, popup_handle):
    """Keep Windchill's Filter Criteria child window compact.

    Edge does not consistently honor the size requested by Windchill when the
    popup is opened by a background/scheduled JavaScript click.  Resize the
    specific child handle after it exists so the transaction-list window and
    every unrelated browser window keep their current geometry.
    """
    driver.switch_to.window(popup_handle)
    try:
        driver.set_window_size(FILTER_POPUP_WIDTH, FILTER_POPUP_HEIGHT)
        print(
            f"[Filter] Popup resized to "
            f"{FILTER_POPUP_WIDTH}x{FILTER_POPUP_HEIGHT}."
        )
        return True
    except Exception as exc:
        # Geometry is presentation-only.  A window-manager restriction must
        # not prevent the collector from filling and submitting the filter.
        print(f"[Filter] Could not resize popup (non-fatal): {exc}")
        return False

def _dismiss_alert(driver):
    try:
        a = driver.switch_to.alert; t = a.text; a.accept()
        time.sleep(0.3); print(f"[Filter] Alert: '{t}'"); return True
    except Exception: return False

def _is_tx_id(txt):
    txt = (txt or "").strip()
    return bool(txt and txt[0].isdigit() and
                re.search(r'\d{10,}', txt.replace("-","").replace(",","")))

def _is_date(txt):
    return bool(re.match(r'^\d{4}-\d{2}-\d{2}', (txt or "").strip()))

def _clean_object_number(raw):
    """
    Windchill's grid 'object' cell bundles Number, Description, Context,
    and Version into one comma-separated blob, e.g.
    "53886653.CATDrawing, VOE, 03.2" or "56726158, NIPPLE;with orifice;1
    mm, VOE, 01.4 (Design)". Only the leading number (with its file
    extension, e.g. .CATDrawing) is the actual identifier — keep just
    that for CSV/dashboard/table display instead of the full blob.
    """
    if not raw or raw in ("N/A", "null", "—"):
        return raw
    return raw.split(",")[0].strip() or raw

def _parse_time(t):
    clean = (t or "").strip()
    for tz in [" CEST"," CET"," UTC"," EST"," PST"," BST"]:
        clean = clean.replace(tz, "")
    for fmt in ["%Y-%m-%d %H:%M:%S","%Y-%m-%d %H:%M","%Y-%m-%d",
                "%d/%m/%Y %H:%M","%m/%d/%Y %H:%M"]:
        try: return datetime.strptime(clean.strip(), fmt)
        except ValueError: pass
    return datetime.min

def _session_alive(driver):
    """Return True if the Edge debug session is still connected."""
    try:
        _ = driver.window_handles
        return True
    except (InvalidSessionIdException, WebDriverException):
        return False

# All fragments must be lowercase — compared against url.lower()
_KEEP_URL_FRAGMENTS = (
    "transactiontreebuilder",
    "queuemonitormain",
    "searchpage",
    "searchbuilder",
    "about:blank",
    "vcewindchill.got.volvo.net",  # keep any main Windchill page as belt-and-suspenders
)

def _is_keepable_url(url: str) -> bool:
    low = url.lower()
    return any(frag in low for frag in _KEEP_URL_FRAGMENTS)

def _close_stale_popups(driver, tx_handle, safe_handles=None):
    """
    Close stale Windchill filter popup dialogs.
    safe_handles: additional handles that must never be closed (e.g. WVS monitor tab).
                  Any handle present at the START of automation should be passed here.
    """
    all_safe = ({tx_handle} | set(safe_handles)) if safe_handles else {tx_handle}
    closed = 0
    for _attempt in range(3):
        try:
            before = len(driver.window_handles)
        except (InvalidSessionIdException, WebDriverException):
            print("[Filter] Edge session lost during popup cleanup — aborting.")
            return
        for h in list(driver.window_handles):
            if h in all_safe:
                continue
            try:
                driver.switch_to.window(h)
                url = driver.current_url
                if not _is_keepable_url(url):
                    driver.close()
                    closed += 1
                    print(f"[Filter] Closed stale popup: {url[:60]}")
            except Exception:
                pass
        try:
            if len(driver.window_handles) == before:
                break
        except (InvalidSessionIdException, WebDriverException):
            print("[Filter] Edge session lost after closing popups — aborting.")
            return
        time.sleep(0.3)
    if closed:
        print(f"[Filter] {closed} stale popup(s) closed.")
    try:
        driver.switch_to.window(tx_handle)
        driver.switch_to.default_content()
    except Exception:
        pass

def _wait_new_window(driver, known, timeout=15):
    dl = time.time() + timeout
    while time.time() < dl:
        new = set(driver.window_handles) - known
        if new: return new.pop()
        time.sleep(0.4)
    return None

def _find_or_open_tx_tab(driver):
    """
    A tab left open across scheduler ticks (up to an hour apart) can have a
    long-stale, possibly session-expired DOM — reusing it as-is let a dead
    session masquerade as a successful run (grid still showing whatever it
    last rendered, never re-verified against the server). Reloading the URL
    on reuse forces a real round-trip: a live session re-renders normally,
    a dead one redirects to Windchill's login page, which then makes
    _find_filter_btn() fail loudly downstream instead of silently reading
    stale content.
    """
    for h in driver.window_handles:
        try:
            driver.switch_to.window(h)
            if "transactiontreebuilder" in driver.current_url.lower():
                print("[Filter] Reusing transaction tab — reloading to verify session is live.")
                driver.get(TRANSACTION_URL)
                time.sleep(5)
                return h
        except Exception: continue
    print("[Filter] Opening a dedicated transaction tab...")
    known = set(driver.window_handles)
    driver.execute_script(f"window.open('{TRANSACTION_URL}', '_blank');")
    h = _wait_new_window(driver, known)
    if not h:
        raise RuntimeError("Windchill transaction tab did not open")
    driver.switch_to.window(h)
    time.sleep(5)
    # window.open() via execute_script carries no real user gesture, so
    # Chromium treats it as a popup and opens it at a small default size
    # instead of inheriting the --start-maximized launch window — force it.
    return h

def _is_displayed_safe(driver, el):
    """
    Some msedgedriver builds ship an is_displayed() atom that throws
    'computedStyleCache.set is not a function' instead of returning a bool.
    That exception was landing inside a broad `except Exception: pass`
    around every element search here, so a real, fully visible button
    silently produced zero matches on every single run — not
    intermittently, every time. Falling back to a plain
    getComputedStyle/getBoundingClientRect check via execute_script
    bypasses the broken atom entirely.
    """
    try:
        return el.is_displayed()
    except Exception:
        try:
            return bool(driver.execute_script(
                "var e=arguments[0];if(!e)return false;"
                "var r=e.getBoundingClientRect();"
                "var cs=window.getComputedStyle(e);"
                "return r.width>0 && r.height>0 && cs.visibility!=='hidden' && cs.display!=='none';",
                el))
        except Exception:
            return False

def _find_filter_btn(driver):
    from selenium.webdriver.common.by import By
    def _search(d):
        for xp in [
            "//*[contains(translate(@title,'FILTERANSCO','filteransco'),'filter') and (self::button or self::span or self::div or self::a or self::img)]",
            "//*[contains(translate(text(),'FILTERANSCO','filteransco'),'filter') and (self::button or self::span or self::div or self::a)]",
            "//button[contains(@class,'filter') or contains(@id,'filter')]",
            "//*[contains(@class,'FilterTransaction') or contains(@id,'FilterTransaction')]",
        ]:
            try:
                for el in d.find_elements(By.XPATH, xp):
                    if _is_displayed_safe(d, el): return el
            except Exception: pass
        return None
    driver.switch_to.default_content()
    btn = _search(driver)
    if btn: return btn
    for i, fr in enumerate(driver.find_elements("css selector","iframe, frame")):
        try:
            driver.switch_to.default_content()
            driver.switch_to.frame(fr)
            btn = _search(driver)
            if btn: print(f"[Filter] Filter btn in frame #{i}"); return btn
        except Exception: continue
    driver.switch_to.default_content()
    return None

def _get_attribute_safe(driver, el, name):
    """
    Same msedgedriver-build bug family as is_displayed(): get_attribute()
    throws 'BOOLEAN_PROPERTIES.has is not a function' from Selenium's
    internal atom instead of returning a string. Unguarded, that crash
    propagated all the way out of _fill_popup and killed the whole
    automation ("Edge session lost") even though the popup was fully open
    and rendered. Falling back to a direct DOM read via execute_script
    bypasses the broken atom. 'value' is special-cased to read the live
    .value property (what get_attribute('value') actually returns per
    WebDriver spec), not the static HTML attribute default.
    """
    try:
        return el.get_attribute(name)
    except Exception:
        try:
            if name == "value":
                return driver.execute_script("return arguments[0].value;", el)
            return driver.execute_script(
                "return arguments[0].getAttribute(arguments[1]);", el, name)
        except Exception:
            return None

def _set_date_field(driver, inp, date_str):
    from selenium.webdriver.common.keys import Keys
    import subprocess
    extjs_script = """
    var el=arguments[0],date=arguments[1];
    try{var id=el.id;if(id&&Ext&&Ext.getCmp){var cmp=Ext.getCmp(id);if(cmp&&cmp.setValue){cmp.setValue(date);cmp.validate&&cmp.validate();return 'extjs_setValue';}}}catch(e1){}
    try{if(Ext&&Ext.ComponentQuery){var all=Ext.ComponentQuery.query('datefield');for(var i=0;i<all.length;i++){if(all[i].inputEl&&all[i].inputEl.dom===el){all[i].setValue(date);return 'extjs_query_setValue';}}}}catch(e2){}
    return 'extjs_not_found';
    """
    try:
        result = driver.execute_script(extjs_script, inp, date_str)
        print(f"[Filter] ExtJS setValue result: {result}")
        if 'setValue' in (result or ''):
            time.sleep(0.3)
            val = _get_attribute_safe(driver, inp, "value") or ""
            if val: print(f"[Filter] Field value after ExtJS: '{val}'"); return val
    except Exception as e: print(f"[Filter] ExtJS error: {e}")
    js_set = """
    var el=arguments[0],val=arguments[1];
    var niv=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;
    niv.call(el,val);
    el.dispatchEvent(new Event('input',{bubbles:true}));
    el.dispatchEvent(new Event('change',{bubbles:true}));
    el.dispatchEvent(new Event('blur',{bubbles:true}));
    return el.value;
    """
    try:
        val = driver.execute_script(js_set, inp, date_str)
        print(f"[Filter] JS native setter: '{val}'")
        _dismiss_alert(driver); time.sleep(0.2)
        actual = _get_attribute_safe(driver, inp, "value") or ""
        if actual: return actual
    except Exception as e: print(f"[Filter] JS setter error: {e}")
    try:
        subprocess.run(["powershell","-command",f"Set-Clipboard -Value '{date_str}'"],capture_output=True,timeout=3)
        inp.click(); time.sleep(0.1)
        inp.send_keys(Keys.CONTROL+"a"); time.sleep(0.05)
        inp.send_keys(Keys.CONTROL+"v"); time.sleep(0.3)
        _dismiss_alert(driver); inp.send_keys(Keys.TAB); time.sleep(0.2)
        _dismiss_alert(driver)
        val = _get_attribute_safe(driver, inp, "value") or ""
        print(f"[Filter] Clipboard result: '{val}'"); return val
    except Exception as e: print(f"[Filter] Clipboard error: {e}")
    return ""

def _fill_popup(driver, popup_handle, from_date, to_date):
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import Select, WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.common.keys import Keys
    _normalize_filter_popup_window(driver, popup_handle)
    time.sleep(2); _dismiss_alert(driver)
    try: WebDriverWait(driver,15).until(EC.presence_of_element_located((By.CSS_SELECTOR,"input")))
    except Exception: print("[Filter] Timeout waiting for popup inputs.")
    _dismiss_alert(driver)
    all_inputs = driver.find_elements(By.CSS_SELECTOR,"input[type='text'],input[type=''],input:not([type])")
    vis = [i for i in all_inputs if _is_displayed_safe(driver, i)]
    print(f"[Filter] {len(vis)} visible inputs in popup.")
    from_inp = to_inp = None
    for inp in vis:
        attrs = ((_get_attribute_safe(driver, inp, "id") or "")+(_get_attribute_safe(driver, inp, "name") or "")+(_get_attribute_safe(driver, inp, "placeholder") or "")).lower()
        if "from" in attrs or "start" in attrs: from_inp = inp
        elif "to" in attrs or "end" in attrs: to_inp = inp
    if from_inp is None and len(vis)>=1: from_inp=vis[0]
    if to_inp is None and len(vis)>=2: to_inp=vis[1]
    if from_inp:
        v = _set_date_field(driver, from_inp, from_date)
        print(f"[Filter] From Date -> '{v}' (target: {from_date})")
        _dismiss_alert(driver)
    if to_inp:
        v = _set_date_field(driver, to_inp, to_date)
        print(f"[Filter] To Date   -> '{v}' (target: {to_date})")
        _dismiss_alert(driver)
    status_set = False
    for sel_el in [s for s in driver.find_elements(By.TAG_NAME,"select") if _is_displayed_safe(driver, s)]:
        try:
            sel = Select(sel_el)
            for opt in sel.options:
                if "fail" in opt.text.lower():
                    sel.select_by_visible_text(opt.text)
                    print(f"[Filter] Status -> '{opt.text}'")
                    status_set=True; break
        except Exception: pass
        if status_set: break
    time.sleep(0.4); _dismiss_alert(driver)
    ok_clicked = False
    for xp in ["//button[normalize-space(text())='OK']","//input[@value='OK']","//button[contains(text(),'OK')]","//button[@type='submit']","//input[@type='submit']"]:
        try:
            for c in driver.find_elements(By.XPATH,xp):
                if _is_displayed_safe(driver, c):
                    print(f"[Filter] Clicking OK: '{c.text}'")
                    _safe_click(driver,c); ok_clicked=True; break
        except Exception: pass
        if ok_clicked: break
    if not ok_clicked:
        vis_btns = [b for b in driver.find_elements(By.TAG_NAME,"button") if _is_displayed_safe(driver, b)]
        print(f"[Filter] Visible buttons: {[b.text for b in vis_btns]}")
        for b in vis_btns:
            if b.text.strip().upper() in ("OK","APPLY","SUBMIT","SEARCH"):
                _safe_click(driver,b); ok_clicked=True; break
    if not ok_clicked:
        driver.find_element(By.TAG_NAME,"body").send_keys(Keys.RETURN); ok_clicked=True
    time.sleep(0.5); _dismiss_alert(driver)
    return ok_clicked

EXPAND_JS = r"""
var n=0;
try{
    var rows=document.querySelectorAll('tbody tr');
    for(var r=0;r<rows.length;r++){
        try{
            var row=rows[r];
            if(!row.querySelector('td')) continue;
            var fc=row.querySelector('td:first-child');
            if(!fc) continue;
            var selectors=['.x-treegrid-expander','.x-tree-ec-icon','.x-tree-elbow-plus','.x-tree-expander','[class*="tree-ec"]','[class*="treegrid-expander"]','[class*="elbow-plus"]'];
            for(var s=0;s<selectors.length;s++){
                var icons=fc.querySelectorAll(selectors[s]);
                for(var i=0;i<icons.length;i++){
                    var icon=icons[i];
                    var cls=(icon.className||'')+' '+((icon.parentElement||{}).className||'');
                    if(cls.indexOf('expander-open')!==-1||cls.indexOf('-expanded')!==-1) continue;
                    var w=icon.offsetWidth||icon.getBoundingClientRect().width;
                    if(w>30) continue;
                    icon.click();n++;break;
                }
            }
        }catch(re){}
    }
}catch(e){}
return n;
"""

# Windchill applies tree expansion asynchronously.  A bulk EXPAND_JS pass can
# therefore report that it clicked every parent even though the final click was
# dropped while ExtJS was still laying out the rows above it.  This targeted
# pass is given only transaction IDs whose harvested parent still has no child
# details, and returns their controls from the *current* DOM.  Python scrolls,
# pauses, and clicks them one at a time so ExtJS can finish moving/rendering the
# bottom row before it receives the click.
FIND_MISSING_EXPANDERS_JS = r"""
var wanted={};
for(var i=0;i<arguments[0].length;i++) wanted[arguments[0][i]]=true;
var selectors=['.x-treegrid-expander','.x-tree-ec-icon','.x-tree-elbow-plus','.x-tree-expander','[class*="tree-ec"]','[class*="treegrid-expander"]','[class*="elbow-plus"]'];
var rows=document.querySelectorAll('tbody tr'), found=[];
for(var r=0;r<rows.length;r++){
    var cells=rows[r].querySelectorAll('td');
    if(!cells.length) continue;
    var tid=(cells[0].innerText||'').trim();
    if(!wanted[tid]) continue;
    var icon=null;
    for(var s=0;s<selectors.length && !icon;s++){
        var found=cells[0].querySelectorAll(selectors[s]);
        if(found.length) icon=found[0];
    }
    if(!icon) continue;
    // Do not infer state from CSS classes.  This Windchill version can leave
    // an expanded-looking class on the visibly collapsed final-row control.
    // The absence of harvested child data is the authoritative signal here.
    found.push(tid);
    found.push(icon);
}
return found;
"""

def _read_live_rows(driver):
    from selenium.webdriver.common.by import By
    raw = []
    try:
        for row in driver.find_elements(By.CSS_SELECTOR,"tr"):
            try:
                cells = row.find_elements(By.TAG_NAME,"td")
                if not cells: continue
                texts = []
                for c in cells:
                    try: texts.append(c.text.strip())
                    except: texts.append("")
                if any(texts): raw.append(texts)
            except Exception: continue
    except Exception as e: print(f"[DOM] Error: {e}")
    return raw

def _missing_detail_ids(rows):
    """Return parent IDs that were captured without any child-row detail."""
    return [r.get("tx_id") for r in rows if r.get("tx_id") and not _has_real_data(r)]

def _retry_missing_expansions(driver, attempts=3, wait_seconds=1.5):
    """Re-click parents whose children did not appear after the bulk pass.

    Reading and merging after every click round is important: it verifies the
    visible result instead of trusting ``element.click()``.  Re-querying the
    DOM on each round also covers the bottom row after expanding rows above it
    changes the grid height.
    """
    rows = _merge_rows(_read_live_rows(driver))
    for attempt in range(1, attempts + 1):
        missing = _missing_detail_ids(rows)
        if not missing:
            break
        try:
            flat = driver.execute_script(FIND_MISSING_EXPANDERS_JS, missing) or []
            expanders = [(flat[i], flat[i + 1]) for i in range(0, len(flat) - 1, 2)]
        except Exception as exc:
            print(f"[Expand] Verification pass {attempt} error: {exc}")
            break
        if not expanders:
            print(f"[Expand] Verification pass {attempt}: no controls found for {len(missing)} incomplete parent(s).")
            break
        clicked = 0
        for tid, expander in expanders:
            try:
                driver.execute_script(
                    "arguments[0].scrollIntoView({block:'center',inline:'nearest'});", expander)
                time.sleep(0.3)
                driver.execute_script(
                    "var e=arguments[0];"
                    "e.dispatchEvent(new MouseEvent('mousedown',{bubbles:true,cancelable:true,view:window}));"
                    "e.dispatchEvent(new MouseEvent('mouseup',{bubbles:true,cancelable:true,view:window}));"
                    "e.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window}));",
                    expander)
                clicked += 1
                print(f"[Expand] Verification pass {attempt}: clicked incomplete parent {tid}.")
                time.sleep(wait_seconds)
            except Exception as exc:
                print(f"[Expand] Verification click failed for {tid}: {exc}")
        if not clicked:
            break
        rows = _merge_rows(_read_live_rows(driver))
    return rows

def _merge_rows(raw_rows):
    import hashlib as _hl
    print(f"[Merge] {len(raw_rows)} raw rows. Sample:")
    for i,r in enumerate(raw_rows[:12]):
        print(f"[Merge]   [{i}] cols={len(r)} | c0='{(r[0] or '')[:20]}' | c1='{(r[1] if len(r)>1 else '')[:20]}' | c2='{(r[2] if len(r)>2 else '')[:20]}' | c6='{(r[6] if len(r)>6 else '')}'")
    results = []
    i = 0
    while i < len(raw_rows):
        cols = raw_rows[i]
        if not cols or len(cols)<4: i+=1; continue
        if _is_tx_id(cols[0]):
            parent = {"tx_id":cols[0],"time":cols[1] if len(cols)>1 else "N/A","object":_clean_object_number(cols[2]) if (len(cols)>2 and cols[2]) else "N/A","state":cols[3] if (len(cols)>3 and cols[3]) else "N/A","target":cols[4] if len(cols)>4 else "N/A","action":cols[5] if len(cols)>5 else "N/A","status":cols[6] if len(cols)>6 else "N/A","attempts":cols[7] if (len(cols)>7 and cols[7]) else "N/A","notes":cols[8] if (len(cols)>8 and cols[8]) else "N/A"}
            j=i+1; children=[]
            while j<len(raw_rows):
                cc=raw_rows[j]
                if not cc: j+=1; continue
                if _is_tx_id(cc[0]): break
                if len(cc)>=4: children.append(cc)
                j+=1
            if children:
                # Collect every distinct object/part across all children
                # instead of just the first one — a single transaction can
                # affect multiple parts (different part numbers under the
                # same tx_id), and only keeping children[0]'s object
                # silently dropped every other part from the CSV, mini
                # card, and table.
                objs=[]
                for cc in children:
                    ov=_clean_object_number(cc[2]) if len(cc)>2 else ""
                    if ov and ov not in ("N/A","null","—") and ov not in objs: objs.append(ov)
                if objs: parent["object"]="; ".join(objs)
                fc=children[0]
                if parent["state"]=="N/A" and len(fc)>3 and fc[3]: parent["state"]=fc[3]
                lc=children[-1]
                if len(lc)>7 and lc[7]: parent["attempts"]=lc[7] or parent["attempts"]
                if len(lc)>8 and lc[8] not in ("","N/A","null"): parent["notes"]=lc[8]
            results.append(parent); i=j
        else: i+=1
    if results:
        print(f"[Merge] Standard mode: {len(results)} records.")
        return results
    print("[Merge] No parent rows -> child-only grouping mode.")
    child_rows=[]
    for r in raw_rows:
        if len(r)<5: continue
        if _is_date(r[0]) or (r[0]=='' and len(r)>1 and _is_date(r[1])): child_rows.append(r)
    print(f"[Merge] {len(child_rows)} valid child rows.")
    if not child_rows: return []
    def _row_c0(r): return 0 if _is_date(r[0]) else 1
    def _row_sig(r):
        c=_row_c0(r)
        return f"{r[c+1] if len(r)>c+1 else ''}||{r[c+3] if len(r)>c+3 else ''}||{r[c+4] if len(r)>c+4 else ''}"
    groups=[]; cur_sig=None; cur_grp=[]
    for r in child_rows:
        sig=_row_sig(r)
        if sig!=cur_sig:
            if cur_grp: groups.append(cur_grp)
            cur_grp=[r]; cur_sig=sig
        else: cur_grp.append(r)
    if cur_grp: groups.append(cur_grp)
    print(f"[Merge] Grouped into {len(groups)} transaction groups.")
    for g_idx,grp in enumerate(groups):
        fc=grp[0]; lc=grp[-1]; c0=_row_c0(fc); c0l=_row_c0(lc)
        time_val=fc[c0] if len(fc)>c0 else "N/A"
        obj_val=_clean_object_number(fc[c0+1]) if len(fc)>c0+1 else "N/A"
        state_val=fc[c0+2] if len(fc)>c0+2 else "N/A"
        target_val=fc[c0+3] if len(fc)>c0+3 else "N/A"
        action_val=fc[c0+4] if len(fc)>c0+4 else "N/A"
        status_val=fc[c0+5] if len(fc)>c0+5 else "N/A"
        att_val=lc[c0l+6] if len(lc)>c0l+6 else str(len(grp))
        notes_val="N/A"
        for row in reversed(grp):
            c=_row_c0(row); n=row[c+7] if len(row)>c+7 else ""
            if n and n not in ("","null","N/A","—"): notes_val=n; break
        _key=f"{time_val[:16].replace(' ','').replace(':','')}{obj_val[:10]}{target_val[:6]}{g_idx}"
        _pseudo_id="AUTO-"+_hl.md5(_key.encode()).hexdigest()[:12].upper()
        results.append({"tx_id":_pseudo_id,"time":time_val,"object":obj_val,"state":state_val,"target":target_val,"action":action_val,"status":status_val,"attempts":att_val,"notes":notes_val})
    print(f"[Merge] Child-only: {len(results)} records built.")
    return results

def _find_table_ctx(driver):
    from selenium.webdriver.common.by import By
    def _has(d):
        try:
            for row in d.find_elements(By.CSS_SELECTOR,"tr")[:40]:
                cells=row.find_elements(By.TAG_NAME,"td")
                if len(cells)>=4:
                    c0,c1=cells[0].text.strip(),cells[1].text.strip() if len(cells)>1 else ""
                    if _is_tx_id(c0) or _is_date(c0) or _is_date(c1): return True
        except Exception: pass
        return False
    driver.switch_to.default_content()
    if _has(driver): print("[Frame] Table in main document."); return None
    for i,fr in enumerate(driver.find_elements("css selector","iframe, frame")):
        try:
            driver.switch_to.default_content(); driver.switch_to.frame(fr)
            if _has(driver): print(f"[Frame] Table in frame #{i}."); driver.switch_to.default_content(); return i
        except Exception: continue
    driver.switch_to.default_content(); print("[Frame] Not found - using main doc."); return None

def _switch_ctx(driver, tx_handle, frame_idx):
    driver.switch_to.window(tx_handle); driver.switch_to.default_content()
    if frame_idx is not None:
        try:
            frs=driver.find_elements("css selector","iframe, frame")
            if frame_idx<len(frs): driver.switch_to.frame(frs[frame_idx])
        except Exception as e: print(f"[Frame] Switch error: {e}")

def _expand_and_harvest(driver, tx_handle, frame_idx, safe_handles=None):
    from selenium.webdriver.common.by import By
    _switch_ctx(driver, tx_handle, frame_idx)
    try:
        n=driver.execute_script(EXPAND_JS)
        print(f"[Expand] Phase 1: JS clicked {n} expander(s).")
    except Exception as e: print(f"[Expand] Phase 1 JS error: {e}"); n=0
    time.sleep(4)
    driver.switch_to.window(tx_handle); driver.switch_to.default_content()
    _close_stale_popups(driver, tx_handle, safe_handles=safe_handles)
    _switch_ctx(driver, tx_handle, frame_idx)
    try:
        scrollable=driver.find_elements(By.CSS_SELECTOR,".x-grid-body,.x-treegrid-body,.x-panel-body,[class*='grid-body'],[class*='tree-body'],[class*='panel-body']")
        for sc in scrollable:
            try: driver.execute_script("arguments[0].scrollTop=arguments[0].scrollHeight;",sc)
            except Exception: pass
        driver.execute_script("window.scrollTo(0,document.body.scrollHeight);")
        time.sleep(1.5)
        print(f"[Expand] Phase 2: Scrolled {len(scrollable)} grid container(s) to bottom.")
    except Exception as se: print(f"[Expand] Phase 2 scroll error: {se}")
    try:
        tbody_rows=driver.find_elements(By.CSS_SELECTOR,"tbody tr")
        phase2_clicks=0
        for row in tbody_rows:
            try:
                first_cell=row.find_elements(By.CSS_SELECTOR,"td:first-child")
                if not first_cell: continue
                expanders=first_cell[0].find_elements(By.CSS_SELECTOR,".x-treegrid-expander,.x-tree-ec-icon,.x-tree-elbow-plus,.x-tree-expander,[class*='tree-ec'],[class*='treegrid-expander'],[class*='elbow-plus']")
                for exp in expanders:
                    cls=_get_attribute_safe(driver, exp, "class") or ""
                    if "expander-open" in cls or "-expanded" in cls: continue
                    w=exp.size.get("width",0)
                    if w>30: continue
                    driver.execute_script("arguments[0].scrollIntoView({block:'center'});",exp)
                    time.sleep(0.1)
                    driver.execute_script("arguments[0].click();",exp)
                    phase2_clicks+=1; break
            except Exception: continue
        if phase2_clicks:
            print(f"[Expand] Phase 2: Selenium clicked {phase2_clicks} more expander(s).")
            time.sleep(4); _close_stale_popups(driver, tx_handle, safe_handles=safe_handles); _switch_ctx(driver, tx_handle, frame_idx)
    except Exception as se2: print(f"[Expand] Phase 2 Selenium error: {se2}")
    try:
        n3=driver.execute_script(EXPAND_JS)
        if n3:
            print(f"[Expand] Phase 3: {n3} more expander(s) clicked.")
            time.sleep(3); _close_stale_popups(driver, tx_handle, safe_handles=safe_handles); _switch_ctx(driver, tx_handle, frame_idx)
    except Exception as e3: print(f"[Expand] Phase 3 error: {e3}")
    raw=_read_live_rows(driver)
    print(f"[Expand] {len(raw)} raw rows read after all phases.")
    rows=_merge_rows(raw)
    if _missing_detail_ids(rows):
        rows=_retry_missing_expansions(driver)
    if not rows and frame_idx is not None:
        driver.switch_to.window(tx_handle); driver.switch_to.default_content()
        raw2=_read_live_rows(driver); rows=_merge_rows(raw2)
    driver.switch_to.window(tx_handle); driver.switch_to.default_content()
    return rows

def _has_real_data(r):
    obj=(r.get("object","") or "").strip(); notes=(r.get("notes","") or "").strip()
    return (obj not in ("","N/A","—","null") or notes not in ("","N/A","—","null"))

def _append_csv(rows):
    os.makedirs(os.path.dirname(HISTORY_CSV), exist_ok=True)
    ts=datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    existing_rows={}
    removed_incomplete=False
    if os.path.exists(HISTORY_CSV) and os.path.getsize(HISTORY_CSV)>0:
        try:
            with open(HISTORY_CSV,"r",encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    if not _has_real_data(row):
                        removed_incomplete=True
                        continue
                    tid=row.get("tx_id","").strip()
                    if tid: existing_rows[tid]=dict(row)
        except Exception as e: print(f"[CSV] Read error: {e}")
    new_count=updated_count=0
    for r in rows:
        if not _has_real_data(r):
            continue
        tid=(r.get("tx_id","") or "").strip()
        if not tid: continue
        merged={k:r.get(k,"N/A") for k in CSV_FIELDNAMES}
        merged["collected_at"]=ts
        if tid not in existing_rows:
            existing_rows[tid]=merged; new_count+=1
        else:
            old=existing_rows[tid]
            # Only updated a row the FIRST time it transitioned from empty
            # to having real data — every re-capture after that was
            # silently discarded even if attempts/notes genuinely changed
            # (e.g. a persistently-failing transaction retrying again).
            # That froze collected_at at first-capture time forever, so a
            # transaction the automation kept re-verifying as still
            # failing looked stale on the dashboard. Now any real field
            # change updates it, not just the no-data-to-data transition.
            # Windchill can surface the same transaction ID again after a
            # later delivery attempt. Core metadata must update even when the
            # row has no object/notes; otherwise PROD keeps the first-seen
            # timestamp and its rolling date filter hides the active failure.
            changed=False
            fields = ["time", "target", "action", "status"]
            if _has_real_data(r):
                fields += ["object", "state", "attempts", "notes"]
            for field in fields:
                    val=(r.get(field,"") or "").strip()
                    if not val or val in ("N/A","—","null"):
                        continue
                    old_val=(old.get(field,"") or "").strip()
                    if field=="object":
                        # Windchill's grid can show a multi-part transaction's
                        # children across different runs (paging/expansion
                        # state varies scrape to scrape), so one run may only
                        # see part A and a later run only part B. Blindly
                        # overwriting on any diff dropped whichever part
                        # wasn't in the latest scrape — union the parts
                        # instead so nothing already captured is lost.
                        # Split on the exact "; " join separator, not bare ";"
                        # — a raw, not-yet-cleaned blob's own description text
                        # can contain bare semicolons (e.g. "NIPPLE;with
                        # orifice;1 mm"), which bare-";" splitting would
                        # shred into bogus fragments.
                        old_parts=[p.strip() for p in old_val.split("; ") if p.strip()] if old_val and old_val not in ("N/A","—","null") else []
                        new_parts=[p.strip() for p in val.split("; ") if p.strip()]
                        merged_val="; ".join(dict.fromkeys(old_parts+new_parts))
                        if merged_val!=old_val:
                            existing_rows[tid][field]=merged_val; changed=True
                    elif val!=old_val:
                        existing_rows[tid][field]=val; changed=True
            if changed:
                existing_rows[tid]["collected_at"]=ts; updated_count+=1
    if new_count==0 and updated_count==0 and not removed_incomplete:
        print("[CSV] No new or updated rows."); return 0
    all_rows=deduplicate_daily_objects(list(existing_rows.values()))
    with open(HISTORY_CSV,"w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=CSV_FIELDNAMES); w.writeheader()
        for row in all_rows: w.writerow({k:row.get(k,"N/A") for k in CSV_FIELDNAMES})
    print(f"[CSV] New: {new_count} | Updated: {updated_count} | Total: {len(all_rows)} rows.")
    return new_count


# ── PUBLIC ENTRY POINT ────────────────────────────────────────────────────────

from windchill_monitoring.module.edge_manager import fresh_edge_for_tracker


@fresh_edge_for_tracker(TRANSACTION_URL)
def run_transaction_filter_automation(date_range_days=7, date_range_preset="custom"):
    # Cadadmin checkout, WVS queue/stats, and this filter scraper all drive
    # the SAME shared Edge debug session (edge_manager.DEBUG_PORT). Running
    # them concurrently races over which tab is "current" — one automation's
    # driver.get()/switch_to.window() can steal or navigate away a tab another
    # automation is mid-use on. AUTOMATION_LOCK serializes all of them.
    from windchill_monitoring.module.edge_manager import AUTOMATION_LOCK
    if not AUTOMATION_LOCK.acquire(timeout=tracker_timing("transactions", "automation_lock_timeout")):
        return {"success":False,"message":"Another Windchill browser automation is currently running. Try again shortly.","transactions":[],"new_count":0,"grid_count":0}
    try:
        return _run_transaction_filter_automation_locked(date_range_days, date_range_preset)
    finally:
        AUTOMATION_LOCK.release()


def _run_transaction_filter_automation_locked(date_range_days=7, date_range_preset="custom"):
    if _FILTER_LOCK.locked():
        return {"success":False,"message":"Already running.","transactions":[],"new_count":0,"grid_count":0}
    with _FILTER_LOCK:
        result={"success":False,"message":"","transactions":[],"new_count":0,"grid_count":0}
        try:
            from_date_d, to_date_d = resolve_date_range(date_range_preset, custom_days=date_range_days)
            from_date=from_date_d.strftime("%Y-%m-%d")
            to_date=to_date_d.strftime("%Y-%m-%d")
            print(f"[Filter] Range: {from_date} -> {to_date} (preset={date_range_preset})")

            try:
                driver=_get_driver()
            except (InvalidSessionIdException, WebDriverException) as e:
                result["message"]=(
                    "Edge debug session is not available. "
                    "Launch Edge with --remote-debugging-port=9222 and try again. "
                    f"({e})"
                )
                print(f"[Filter] Cannot connect to Edge: {e}")
                return result

            if not _session_alive(driver):
                result["message"]=(
                    "Edge debug session has closed. "
                    "Re-launch Edge in debug mode (▶ Launch Edge Debug) and try again."
                )
                print("[Filter] Edge session is not alive — aborting.")
                return result

            # Snapshot ALL existing tabs before opening transaction tab.
            # These are pre-existing automation tabs (WVS monitor, etc.) that
            # must never be closed by _close_stale_popups.
            initial_handles = set(driver.window_handles)
            print(f"[Filter] Connected ({len(initial_handles)} tabs).")

            tx_handle=_find_or_open_tx_tab(driver)
            driver.switch_to.window(tx_handle); driver.switch_to.default_content()
            time.sleep(3)
            # Pass initial_handles so pre-existing tabs are never touched
            _close_stale_popups(driver, tx_handle, safe_handles=initial_handles)
            time.sleep(0.5)

            handles_before=set(driver.window_handles)
            btn=_find_filter_btn(driver)
            if btn is None:
                result["message"]="Could not find 'Filter Transaction' button."; return result
            driver.switch_to.window(tx_handle); _safe_click(driver,btn); time.sleep(1)
            popup=_wait_new_window(driver,handles_before,timeout=tracker_timing("transactions", "popup_timeout"))
            if popup is None:
                result["message"]="Filter popup did not appear."; return result
            print("[Filter] Popup opened.")
            ok=_fill_popup(driver,popup,from_date,to_date)
            if not ok:
                result["message"]="Could not click OK."; return result

            dl=time.time()+12
            while time.time()<dl:
                if popup not in driver.window_handles:
                    print("[Filter] Popup closed."); break
                time.sleep(0.5)
            else:
                try: driver.switch_to.window(popup); driver.close(); print("[Filter] Force-closed popup.")
                except Exception: pass

            driver.switch_to.window(tx_handle); driver.switch_to.default_content()

            # ── KEY FIX: Wait for grid to show FILTERED count (< 50) ──────────
            # The grid initially shows all objects (hundreds). After filter applies
            # it drops to the actual filtered count. Poll until stable + small.
            filtered_grid_wait = tracker_timing("transactions", "filtered_grid_wait")
            print(f"[Filter] Waiting for filtered grid (up to {filtered_grid_wait:g}s)...")
            grid_count = 0
            filter_confirmed = False
            prev_count = -1
            stable_polls = 0
            from common.utils.wait_timer_banner import show_wait_timer, clear_wait_timer
            show_wait_timer(driver, filtered_grid_wait, "Filtered grid")

            filter_deadline = time.time() + filtered_grid_wait
            while time.time() < filter_deadline:
                try:
                    src = driver.page_source
                    # Read the (N objects) count from grid header
                    m = re.search(r'\(\s*(\d+)\s*(?:of more than \d+\s*)?objects?\s*\)', src)
                    if m:
                        n_obj = int(m.group(1))
                        print(f"[Filter] Grid count: {n_obj} objects")
                        # Filter applied when count drops to manageable level
                        if n_obj <= 200:
                            if n_obj == prev_count:
                                stable_polls += 1
                                if stable_polls >= 2:
                                    grid_count = n_obj
                                    filter_confirmed = True
                                    print(f"[Filter] Filter confirmed: {n_obj} objects (stable)")
                                    break
                            else:
                                stable_polls = 0
                            prev_count = n_obj
                        else:
                            prev_count = n_obj
                            stable_polls = 0
                except Exception: pass
                time.sleep(2.5)
            clear_wait_timer(driver)

            if not filter_confirmed:
                # Try one more read
                try:
                    src = driver.page_source
                    m = re.search(r'\(\s*(\d+)\s*(?:of more than \d+\s*)?objects?\s*\)', src)
                    if m: grid_count = int(m.group(1))
                except Exception: pass
                print(f"[Filter] WARNING: Filter may not have settled. Last count: {grid_count}")

            result["grid_count"] = grid_count
            time.sleep(2)

            frame_idx=_find_table_ctx(driver)
            rows=_expand_and_harvest(driver,tx_handle,frame_idx,safe_handles=initial_handles)

            failed_rows=[r for r in rows if re.search(r"FAIL|ERR",(r.get("status","")).upper())]
            if rows and not failed_rows:
                print(f"[Filter] All {len(rows)} rows non-Failed - retrying wait...")
                from common.utils.wait_timer_banner import wait_with_timer
                wait_with_timer(driver, tracker_timing("transactions", "failed_rows_retry_wait"), "Failed rows"); frame_idx=_find_table_ctx(driver)
                rows=_expand_and_harvest(driver,tx_handle,frame_idx,safe_handles=initial_handles)
                failed_rows=[r for r in rows if re.search(r"FAIL|ERR",(r.get("status","")).upper())]
            if failed_rows and len(failed_rows)<len(rows):
                print(f"[Filter] Kept {len(failed_rows)} Failed (removed {len(rows)-len(failed_rows)} non-Failed).")
            rows=failed_rows if failed_rows else rows

            if not rows:
                result["success"]=True
                result["message"]=f"Filter applied but 0 rows captured. Grid count={grid_count}"
                return result

            rows.sort(key=lambda r: _parse_time(r.get("time","")),reverse=True)
            seen,unique=[],{}
            for r in rows:
                if r["tx_id"] not in unique: unique[r["tx_id"]]=r
            unique_list=list(unique.values())

            nc=_append_csv(unique_list)
            scraped_ts=datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            for r in unique_list: r["collected_at"]=scraped_ts
            result.update({
                "success":True,"transactions":unique_list,"new_count":nc,"grid_count":grid_count,
                "message":(f"Filter applied ({from_date}->{to_date}, Failed). "
                           f"Grid shows {grid_count} objects. Captured {len(unique_list)} rows ({nc} new).")
            })
        except (InvalidSessionIdException, WebDriverException) as e:
            msg = ("Edge debug session closed during automation. "
                   "Re-launch Edge in debug mode and try again.")
            print(f"[Filter] Edge session lost: {e}")
            result["message"] = msg
        except Exception as e:
            import traceback; print(f"[Filter] Error:\n{traceback.format_exc()}")
            result["message"]=f"Automation error: {str(e)}"
        return result
