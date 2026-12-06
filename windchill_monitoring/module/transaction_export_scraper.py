"""
transaction_export_scraper.py
==============================
Ad-hoc "Target System" transaction report — same Transaction Tree Builder
automation as transaction_filter_scraper.py, but:
  - target system, an explicit from/to date range, and an optional status
    are supplied by the caller (typed in by the user before each run)
    instead of coming from saved automation preferences — Status defaults
    to "All" if left blank, unlike transaction_filter_scraper which always
    narrows it to "Failed",
  - every parent row in the filtered grid is expanded and harvested — in
    small paced batches and small scroll increments, not a single
    scroll-to-bottom pass with every icon clicked at once — see
    _click_one_batch and _expand_and_harvest_all below,
  - each run's matched rows are upserted (by tx_id) into a dedicated
    export-history workbook (EXPORT_HISTORY_XLSX) using the same merge
    semantics as transaction_filter_scraper._append_csv, and the run's own
    rows are also returned straight to the caller as an in-memory .xlsx
    for immediate download.

The Filter Transaction popup does have its own "Target System" text field
(alongside From Date / To Date / Status) — transaction_filter_scraper.py
never uses it since the Failures tracker doesn't care which target system
a failure came from, so its _fill_popup() only ever touches dates and the
Status dropdown. This module's own popup fill also sets Target System, so
Windchill narrows the grid server-side instead of us paging through every
object in the date range. Rows are additionally re-checked for a
case-insensitive substring match against "target" after harvesting, as a
safety net in case Windchill's own match is looser than expected.

Reuses the browser-plumbing helpers from transaction_filter_scraper.py
(tab/popup handling, row merging) rather than duplicating that ~700-line
dance — only the popup fill (no status lock, plus Target System), the
scroll-to-capture-everything harvest loop, and the target/date filtering
are specific to this report.
"""

import io
import os
import re
import threading
import time
from datetime import datetime
from common.utils.timezones import berlin_timestamp

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from selenium.common.exceptions import InvalidSessionIdException, WebDriverException
from common.tracker_timing_preferences import tracker_timing

from windchill_monitoring.module.transaction_filter_scraper import (
    _get_driver, _bring_to_front, _dismiss_alert, _session_alive,
    _close_stale_popups, _wait_new_window, _find_or_open_tx_tab,
    _find_filter_btn, _safe_click, _is_displayed_safe, _get_attribute_safe,
    _set_date_field, _find_table_ctx, _switch_ctx, _read_live_rows,
    _merge_rows, _has_real_data, _parse_time, _is_tx_id,
)

REPORT_FIELDNAMES = [
    "tx_id", "time", "target", "action", "status", "object", "state", "attempts", "notes",
]
HISTORY_FIELDNAMES = REPORT_FIELDNAMES + ["captured_at"]

# Same derivation as transaction_filter_scraper.HISTORY_CSV — three
# dirname()s up from this file (module -> windchill_monitoring -> project
# root) + data/history/. Each environment (dev/test/prod) is a full
# separate copy of this codebase, so this naturally lands in that
# environment's own data store — e.g. .../vce_ops_platform_prod/data/
# history/transaction_export_history.xlsx when this file is deployed there.
EXPORT_HISTORY_XLSX = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "data", "history", "transaction_export_history.xlsx"
)
_EXPORT_LOCK = threading.Lock()


def _set_text_field(driver, inp, value):
    """Plain-text equivalent of _set_date_field's fallback chain (no ExtJS
    datefield setValue step needed here — Target System is an ordinary
    input) — send_keys first, then a JS native-setter fallback for fields
    ExtJS binds so tightly that send_keys doesn't stick."""
    try:
        inp.click(); time.sleep(0.1)
        inp.clear()
        inp.send_keys(value)
        time.sleep(0.2)
        driver.execute_script(
            "arguments[0].dispatchEvent(new Event('input',{bubbles:true}));"
            "arguments[0].dispatchEvent(new Event('change',{bubbles:true}));"
            "arguments[0].dispatchEvent(new Event('blur',{bubbles:true}));", inp)
        val = _get_attribute_safe(driver, inp, "value") or ""
        if val: return val
    except Exception as e:
        print(f"[Export] send_keys error: {e}")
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
        return driver.execute_script(js_set, inp, value) or ""
    except Exception as e:
        print(f"[Export] JS setter error: {e}")
    return ""


def _fill_popup_criteria(driver, popup_handle, from_date, to_date, target_system, status):
    """Fills From Date / To Date / Target System, and — only if `status` is
    non-blank — picks whichever Status option's visible text contains it
    (case-insensitive). Leaving `status` blank keeps Windchill's own
    default ("All"), unlike transaction_filter_scraper's _fill_popup which
    always hard-locks Status to "Failed"."""
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import Select, WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.common.keys import Keys

    driver.switch_to.window(popup_handle); time.sleep(2); _dismiss_alert(driver)
    try: WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.CSS_SELECTOR, "input")))
    except Exception: print("[Export] Timeout waiting for popup inputs.")
    _dismiss_alert(driver)

    all_inputs = driver.find_elements(By.CSS_SELECTOR, "input[type='text'],input[type=''],input:not([type])")
    vis = [i for i in all_inputs if _is_displayed_safe(driver, i)]
    print(f"[Export] {len(vis)} visible inputs in popup.")

    from_inp = to_inp = target_inp = None
    for inp in vis:
        attrs = ((_get_attribute_safe(driver, inp, "id") or "")
                 + (_get_attribute_safe(driver, inp, "name") or "")
                 + (_get_attribute_safe(driver, inp, "placeholder") or "")).lower()
        if "target" in attrs or "system" in attrs: target_inp = inp
        elif "from" in attrs or "start" in attrs: from_inp = inp
        elif "to" in attrs or "end" in attrs: to_inp = inp
    # Positional fallback — Windchill lays the popup out top-to-bottom as
    # From Date, To Date, Target System (Status is a <select>, not a text
    # input, so it never lands in `vis`). Assign whichever slots the
    # id/name/placeholder sniffing above left unfilled, in that order.
    remaining = [i for i in vis if i not in (from_inp, to_inp, target_inp)]
    if from_inp is None and remaining: from_inp = remaining.pop(0)
    if to_inp is None and remaining: to_inp = remaining.pop(0)
    if target_inp is None and remaining: target_inp = remaining.pop(0)

    if from_inp:
        v = _set_date_field(driver, from_inp, from_date)
        print(f"[Export] From Date -> '{v}' (target: {from_date})")
        _dismiss_alert(driver)
    if to_inp:
        v = _set_date_field(driver, to_inp, to_date)
        print(f"[Export] To Date   -> '{v}' (target: {to_date})")
        _dismiss_alert(driver)
    if target_inp:
        v = _set_text_field(driver, target_inp, target_system)
        print(f"[Export] Target System -> '{v}' (target: {target_system})")
        _dismiss_alert(driver)
    else:
        print("[Export] WARNING: could not find a Target System field in the popup — "
              "relying on post-harvest filtering only.")

    status_needle = (status or "").strip().lower()
    if status_needle:
        status_set = False
        for sel_el in [s for s in driver.find_elements(By.TAG_NAME, "select") if _is_displayed_safe(driver, s)]:
            try:
                sel = Select(sel_el)
                for opt in sel.options:
                    if status_needle in opt.text.strip().lower():
                        sel.select_by_visible_text(opt.text)
                        print(f"[Export] Status -> '{opt.text}' (target: {status})")
                        status_set = True; break
            except Exception: pass
            if status_set: break
        if not status_set:
            print(f"[Export] WARNING: no Status option matched '{status}' — leaving Status at default (All).")

    time.sleep(0.4); _dismiss_alert(driver)
    ok_clicked = False
    for xp in ["//button[normalize-space(text())='OK']", "//input[@value='OK']",
               "//button[contains(text(),'OK')]", "//button[@type='submit']", "//input[@type='submit']"]:
        try:
            for c in driver.find_elements(By.XPATH, xp):
                if _is_displayed_safe(driver, c):
                    print(f"[Export] Clicking OK: '{c.text}'")
                    _safe_click(driver, c); ok_clicked = True; break
        except Exception: pass
        if ok_clicked: break
    if not ok_clicked:
        vis_btns = [b for b in driver.find_elements(By.TAG_NAME, "button") if _is_displayed_safe(driver, b)]
        print(f"[Export] Visible buttons: {[b.text for b in vis_btns]}")
        for b in vis_btns:
            if b.text.strip().upper() in ("OK", "APPLY", "SUBMIT", "SEARCH"):
                _safe_click(driver, b); ok_clicked = True; break
    if not ok_clicked:
        driver.find_element(By.TAG_NAME, "body").send_keys(Keys.RETURN); ok_clicked = True
    time.sleep(0.5); _dismiss_alert(driver)
    return ok_clicked


_SCROLL_CONTAINER_JS = r"""
var sels=['.x-grid-body','.x-treegrid-body','.x-panel-body','[class*="grid-body"]','[class*="tree-body"]','[class*="panel-body"]'];
var best=null, bestOverflow=20;
for (var s=0;s<sels.length;s++){
    var els=document.querySelectorAll(sels[s]);
    for (var i=0;i<els.length;i++){
        var el=els[i];
        var overflow=el.scrollHeight-el.clientHeight;
        if (overflow>bestOverflow){ best=el; bestOverflow=overflow; }
    }
}
return best;
"""

# Same expand-icon selectors as transaction_filter_scraper.EXPAND_JS, but
# this just finds+returns them (paired with their row's own Transaction Id
# text) instead of clicking every single one in one synchronous burst.
#
# Earlier versions of this also tried to skip icons that "look already
# expanded" via a CSS class-name check (expander-open/-expanded) plus an
# icon-width heuristic. Neither assumption reliably matched this Windchill
# instance's actual markup — most rows' icons were being misclassified as
# already-expanded and skipped from the very first pass, which is why a
# 483-object GLOPPS match kept coming back with only the same handful of
# rows expanded no matter how long it ran (n_remaining hit 0 almost
# immediately, long before the icons were genuinely gone). This script
# doesn't try to guess expand state from the DOM at all anymore — every
# icon in a parent row's first cell is a candidate, and Python decides
# whether to click it based on whether real data has actually been
# harvested for that row yet (see _click_one_batch below).
_FIND_ROW_ICONS_JS = r"""
var out=[];
var rows=document.querySelectorAll('tbody tr');
var selectors=['.x-treegrid-expander','.x-tree-ec-icon','.x-tree-elbow-plus','.x-tree-elbow-minus','.x-tree-expander','[class*="tree-ec"]','[class*="treegrid-expander"]','[class*="elbow"]'];
for (var r=0;r<rows.length;r++){
    var cells=rows[r].querySelectorAll('td');
    if(!cells.length) continue;
    var idText=(cells[0].innerText||'').trim();
    if(!idText) continue;
    var fc=cells[0];
    var icon=null;
    for (var s=0;s<selectors.length && !icon;s++){
        var found=fc.querySelectorAll(selectors[s]);
        if(found.length) icon=found[0];
    }
    if(!icon) continue;
    out.push(idText);
    out.push(icon);
}
return out;
"""


def _find_row_icons(driver):
    """Returns [(tx_id_text, icon_element), ...] for every currently-
    rendered parent row that has an expand icon in its first cell —
    regardless of whether that icon looks already-clicked (see
    _FIND_ROW_ICONS_JS's docstring for why we stopped trying to tell)."""
    try:
        flat = driver.execute_script(_FIND_ROW_ICONS_JS) or []
    except Exception:
        flat = []
    pairs = []
    for i in range(0, len(flat) - 1, 2):
        tid, icon = flat[i], flat[i + 1]
        if _is_tx_id(tid):
            pairs.append((tid, icon))
    return pairs


def _click_one_batch(driver, merged, click_attempts, batch_size, pause_between, max_attempts=3):
    """Clicks up to `batch_size` row-expander icons, skipping any row we
    already have real data for (or have already tried — and failed to get
    real data from — `max_attempts` times, so a row that genuinely has
    nothing beyond its parent summary doesn't get re-clicked forever,
    risking toggling it back closed). Returns (n_clicked, n_remaining)."""
    pairs = _find_row_icons(driver)
    pending = [(tid, icon) for tid, icon in pairs
               if not _has_real_data(merged.get(tid, {}))
               and click_attempts.get(tid, 0) < max_attempts]
    n_clicked = 0
    for tid, icon in pending[:batch_size]:
        try:
            driver.execute_script(
                "arguments[0].scrollIntoView({block:'center'});arguments[0].click();", icon)
            n_clicked += 1
        except Exception:
            pass
        click_attempts[tid] = click_attempts.get(tid, 0) + 1
        if pause_between:
            time.sleep(pause_between)
    return n_clicked, max(len(pending) - n_clicked, 0)


def _expand_and_harvest_all(driver, tx_handle, frame_idx, max_seconds=1800,
                             batch_size=10, pause_between=0.15, wait_after_batch=1.2):
    """
    A target-system report can run to hundreds of objects, far more than
    the Failures tracker's typical result set. Several things go wrong with
    transaction_filter_scraper's single scroll-to-bottom pass
    (_expand_and_harvest) at that scale:
      1. Windchill's grid may virtualize rows — only whatever is near the
         current scroll position actually exists in the DOM — so jumping
         straight to the bottom skips expanding everything in between.
      2. Clicking every expand icon in one synchronous burst overwhelms
         Windchill — only a handful actually resolve.
      3. Guessing which icons are "already expanded" from CSS class names
         doesn't reliably match this Windchill instance's markup — most
         rows' icons were being misclassified as already-done and skipped
         from the very first pass (see _FIND_ROW_ICONS_JS's docstring).

    This walks the grid top-to-bottom in one flat cadence: expand one
    small batch of icons, harvest whatever that revealed, scroll down a
    bit, repeat — rather than fully exhausting every icon at a given
    scroll position before moving on. That keeps each round's own cost
    bounded (a handful of paced clicks, not dozens), so progress is
    visible every few seconds instead of the whole run stalling on one
    huge batch. Results accumulate across rounds keyed by tx_id, keeping
    whichever version of a row actually has real data, since a row can
    scroll back out of the DOM before the loop ends — and which rows still
    need clicking is decided by that same accumulated data (see
    _click_one_batch), not by reading the icon's own DOM state.
    """
    _switch_ctx(driver, tx_handle, frame_idx)

    merged = {}
    click_attempts = {}

    def _absorb(records):
        for r in records:
            tid = r.get("tx_id")
            if not tid: continue
            prev = merged.get(tid)
            if prev is None or (not _has_real_data(prev) and _has_real_data(r)):
                merged[tid] = r

    def _harvest_here():
        raw = _read_live_rows(driver)
        _absorb(_merge_rows(raw))

    # Force the grid back to the top before starting — a prior interaction
    # (or Windchill auto-scrolling to a previously-selected row) can leave
    # it scrolled somewhere else, which would make the very first pass
    # skip everything above that point.
    try:
        top_container = driver.execute_script(_SCROLL_CONTAINER_JS)
        if top_container is not None:
            driver.execute_script("arguments[0].scrollTop = 0;", top_container)
            time.sleep(0.4)
    except Exception:
        pass

    deadline = time.time() + max_seconds
    stable_rounds = 0
    last_count = -1
    last_top = -1
    round_no = 0

    while time.time() < deadline:
        round_no += 1
        # A scrollable container is a bonus, not a requirement: clicking an
        # icon via JS .click() fires regardless of whether it's scrolled
        # into view, and _FIND_ROW_ICONS_JS already scans the whole
        # tbody, not just the viewport. If this grid isn't virtualized (no
        # inner scrollable div — Windchill can render every row into a
        # plain page-level scroll instead), there's nothing to scroll and
        # nothing to wait on; batch-clicking alone still reaches every row.
        # Bailing out here when no container is found (as an earlier
        # version of this function did) meant a grid with no matching inner
        # scrollable div never got a single expand/harvest call at all —
        # that's what turned "no container" into "0 rows captured".
        try:
            container = driver.execute_script(_SCROLL_CONTAINER_JS)
        except Exception:
            container = None
        top = height = client = 0
        at_bottom = True
        if container is not None:
            try:
                info = driver.execute_script(
                    "var el=arguments[0];return {top: el.scrollTop, height: el.scrollHeight, client: el.clientHeight};",
                    container)
                top, height, client = info["top"], info["height"], info["client"]
                at_bottom = (top + client) >= (height - 5)
            except Exception:
                container = None

        n_clicked, n_remaining = _click_one_batch(driver, merged, click_attempts, batch_size, pause_between)
        if n_clicked:
            time.sleep(wait_after_batch)
            _close_stale_popups(driver, tx_handle)
            _switch_ctx(driver, tx_handle, frame_idx)
        _harvest_here()

        with_data = sum(1 for r in merged.values() if _has_real_data(r))
        print(f"[Export] Round {round_no}: top={top:.0f}/{height:.0f}, "
              f"expanded {n_clicked} (≈{n_remaining} left here), "
              f"{len(merged)} tx captured so far ({with_data} with real data).")

        # Two ways to conclude the walk is done:
        #  - at_bottom AND nothing new for a couple of rounds (expected path).
        #  - top genuinely stopped moving AND nothing new for a few more
        #    rounds, regardless of at_bottom — a fallback for when
        #    scrollHeight doesn't line up exactly with the true max scroll
        #    position (row heights can shift as things expand), which would
        #    otherwise make at_bottom never fire and burn the whole time
        #    budget even after everything's already been captured.
        if n_remaining == 0 and len(merged) == last_count and top == last_top:
            stable_rounds += 1
            needed = 2 if at_bottom else 4
            if stable_rounds >= needed:
                print(f"[Export] Stopping — {'reached bottom' if at_bottom else 'scroll position stopped advancing'} "
                      f"and no new rows for {stable_rounds} rounds.")
                break
        else:
            stable_rounds = 0
        last_count, last_top = len(merged), top

        # Only scroll once this position has nothing left to expand — no
        # point advancing past rows we haven't finished clicking yet. Half
        # a viewport (not most of one) keeps overlap between consecutive
        # positions tight enough that a virtualized grid's narrow render
        # buffer doesn't let rows slip through unexpanded. Skipped entirely
        # when there's no scrollable container — nothing to scroll.
        if container is not None and n_remaining == 0:
            next_top = min(top + max(client * 0.5, 150), max(height - client, 0))
            try:
                driver.execute_script("arguments[0].scrollTop = arguments[1];", container, next_top)
            except Exception:
                pass
            time.sleep(0.6)
    else:
        print(f"[Export] Hit the {max_seconds}s scroll-loop time budget — using what was captured.")

    driver.switch_to.window(tx_handle); driver.switch_to.default_content()
    return list(merged.values())


def run_transaction_export_automation(target_system, from_date, to_date, status=""):
    """
    target_system: free-text, entered into the popup's own Target System
                   field so Windchill filters the grid server-side, then
                   re-checked case-insensitively as a substring against each
                   harvested row's "target" column as a safety net.
    from_date, to_date: "YYYY-MM-DD" strings.
    status: optional free-text (e.g. "Success", "Failed"). Blank/omitted
            leaves Windchill's Status filter at its default (All); otherwise
            whichever Status option's visible text contains it
            (case-insensitively) is selected.
    Returns {success, message, transactions, grid_count}. This run's rows
    are also upserted into EXPORT_HISTORY_XLSX (by tx_id) before returning
    — the caller additionally gets them back to build its own one-off
    per-run download.
    """
    from windchill_monitoring.module.edge_manager import AUTOMATION_LOCK
    if not AUTOMATION_LOCK.acquire(timeout=tracker_timing("transactions", "automation_lock_timeout")):
        return {"success": False, "message": "Another Windchill browser automation is currently running. Try again shortly.",
                "transactions": [], "grid_count": 0}
    try:
        return _run_transaction_export_automation_locked(target_system, from_date, to_date, status)
    finally:
        AUTOMATION_LOCK.release()


def _run_transaction_export_automation_locked(target_system, from_date, to_date, status=""):
    if _EXPORT_LOCK.locked():
        return {"success": False, "message": "Already running.", "transactions": [], "grid_count": 0}
    with _EXPORT_LOCK:
        result = {"success": False, "message": "", "transactions": [], "grid_count": 0}
        try:
            print(f"[Export] Range: {from_date} -> {to_date} | Target system: '{target_system}' | Status: '{status or 'All'}'")

            try:
                driver = _get_driver()
            except (InvalidSessionIdException, WebDriverException) as e:
                result["message"] = ("Edge debug session is not available. "
                                      "Launch Edge with --remote-debugging-port=9222 and try again. "
                                      f"({e})")
                print(f"[Export] Cannot connect to Edge: {e}")
                return result

            if not _session_alive(driver):
                result["message"] = ("Edge debug session has closed. "
                                      "Re-launch Edge in debug mode (▶ Launch Edge Debug) and try again.")
                print("[Export] Edge session is not alive — aborting.")
                return result

            initial_handles = set(driver.window_handles)
            print(f"[Export] Connected ({len(initial_handles)} tabs).")

            tx_handle = _find_or_open_tx_tab(driver)
            driver.switch_to.window(tx_handle); driver.switch_to.default_content()
            time.sleep(3)
            _close_stale_popups(driver, tx_handle, safe_handles=initial_handles)
            time.sleep(0.5)

            handles_before = set(driver.window_handles)
            btn = _find_filter_btn(driver)
            if btn is None:
                result["message"] = "Could not find 'Filter Transaction' button."; return result
            driver.switch_to.window(tx_handle); _safe_click(driver, btn); time.sleep(1)
            popup = _wait_new_window(driver, handles_before, timeout=tracker_timing("transactions", "popup_timeout"))
            if popup is None:
                result["message"] = "Filter popup did not appear."; return result
            print("[Export] Popup opened.")
            ok = _fill_popup_criteria(driver, popup, from_date, to_date, target_system, status)
            if not ok:
                result["message"] = "Could not click OK."; return result

            dl = time.time() + 12
            while time.time() < dl:
                if popup not in driver.window_handles:
                    print("[Export] Popup closed."); break
                time.sleep(0.5)
            else:
                try: driver.switch_to.window(popup); driver.close(); print("[Export] Force-closed popup.")
                except Exception: pass

            driver.switch_to.window(tx_handle); driver.switch_to.default_content()

            filtered_grid_wait = tracker_timing("transactions", "filtered_grid_wait")
            print(f"[Export] Waiting for filtered grid (up to {filtered_grid_wait:g}s)...")
            grid_count = 0
            filter_confirmed = False
            prev_count = -1
            stable_polls = 0
            from common.utils.wait_timer_banner import show_wait_timer, clear_wait_timer
            show_wait_timer(driver, filtered_grid_wait, "Filtered grid")
            # Unlike transaction_filter_scraper (always Failed-status, so the
            # settled count is reliably small), a target-system match can
            # legitimately be large — GLOPPS alone can be 250+ objects. So
            # "settled" here just means two consecutive equal reads, with no
            # upper bound assumption on what that count is allowed to be.
            filter_deadline = time.time() + filtered_grid_wait
            while time.time() < filter_deadline:
                try:
                    src = driver.page_source
                    m = re.search(r'\(\s*(\d+)\s*(?:of more than \d+\s*)?objects?\s*\)', src)
                    if m:
                        n_obj = int(m.group(1))
                        print(f"[Export] Grid count: {n_obj} objects")
                        if n_obj == prev_count:
                            stable_polls += 1
                            if stable_polls >= 2:
                                grid_count = n_obj; filter_confirmed = True
                                print(f"[Export] Filter confirmed: {n_obj} objects (stable)")
                                break
                        else:
                            stable_polls = 0
                        prev_count = n_obj
                except Exception: pass
                time.sleep(2.5)
            clear_wait_timer(driver)

            if not filter_confirmed:
                try:
                    src = driver.page_source
                    m = re.search(r'\(\s*(\d+)\s*(?:of more than \d+\s*)?objects?\s*\)', src)
                    if m: grid_count = int(m.group(1))
                except Exception: pass
                print(f"[Export] WARNING: Filter may not have settled. Last count: {grid_count}")

            result["grid_count"] = grid_count
            time.sleep(2)

            frame_idx = _find_table_ctx(driver)
            rows = _expand_and_harvest_all(driver, tx_handle, frame_idx)

            if not rows:
                result["success"] = True
                result["message"] = f"Filter applied but 0 rows captured. Grid count={grid_count}"
                return result

            needle = (target_system or "").strip().lower()
            matched = [r for r in rows if needle in (r.get("target", "") or "").strip().lower()] if needle else rows

            matched.sort(key=lambda r: _parse_time(r.get("time", "")), reverse=True)
            seen = {}
            for r in matched:
                if r["tx_id"] not in seen: seen[r["tx_id"]] = r
            unique_list = list(seen.values())

            new_count, updated_count = _save_export_history(unique_list)

            result.update({
                "success": True,
                "transactions": unique_list,
                "grid_count": grid_count,
                "message": (f"Filter applied ({from_date} -> {to_date}, status={status or 'All'}). "
                            f"Grid shows {grid_count} objects. "
                            f"{len(unique_list)} transaction(s) matched target system '{target_system}' "
                            f"({new_count} new, {updated_count} updated in export history)."),
            })
        except (InvalidSessionIdException, WebDriverException) as e:
            print(f"[Export] Edge session lost: {e}")
            result["message"] = ("Edge debug session closed during automation. "
                                  "Re-launch Edge in debug mode and try again.")
        except Exception as e:
            import traceback; print(f"[Export] Error:\n{traceback.format_exc()}")
            result["message"] = f"Automation error: {str(e)}"
        return result


# ── Excel export ──────────────────────────────────────────────────────────────

_HEADER_FILL = PatternFill("solid", fgColor="222222")
_HEADER_FONT = Font(color="FFFFFF", bold=True)
_TITLE_FONT = Font(bold=True)
_STATUS_FILLS = {
    "fail": PatternFill("solid", fgColor="FDE8E8"),
    "success": PatternFill("solid", fgColor="DFF6DD"),
}

_COLUMN_LABELS = ["Transaction ID", "Timestamp", "Target", "Action", "Status",
                  "Object", "State", "Attempts", "Notes"]
_COLUMN_WIDTHS = (26, 20, 14, 18, 10, 30, 12, 8, 34)
_HISTORY_COLUMN_WIDTHS = _COLUMN_WIDTHS + (20,)


# ── Export history workbook (EXPORT_HISTORY_XLSX) ────────────────────────────
# Rolling, deduplicated-by-tx_id store across every run of this report,
# regardless of which target system or date range each run used — mirrors
# transaction_filter_scraper._append_csv's merge semantics, just against an
# .xlsx sink instead of a .csv one.

def _load_export_history():
    if not (os.path.exists(EXPORT_HISTORY_XLSX) and os.path.getsize(EXPORT_HISTORY_XLSX) > 0):
        return {}
    try:
        wb = load_workbook(EXPORT_HISTORY_XLSX, read_only=True)
        ws = wb.active
        existing = {}
        for row in ws.iter_rows(min_row=2, values_only=True):
            if not row or not row[0]:
                continue
            rec = {HISTORY_FIELDNAMES[i]: (row[i] if i < len(row) and row[i] is not None else "N/A")
                   for i in range(len(HISTORY_FIELDNAMES))}
            existing[str(rec["tx_id"])] = rec
        return existing
    except Exception as e:
        print(f"[Export] Could not read existing history workbook: {e}")
        return {}


def _save_export_history(rows):
    """Upserts freshly-scraped `rows` into EXPORT_HISTORY_XLSX by tx_id.
    A field is only overwritten once the new row actually has real data for
    it (mirrors transaction_filter_scraper._append_csv). Returns
    (new_count, updated_count)."""
    if not rows:
        return 0, 0
    os.makedirs(os.path.dirname(EXPORT_HISTORY_XLSX), exist_ok=True)
    existing = _load_export_history()
    ts = berlin_timestamp()
    new_count = updated_count = 0

    for r in rows:
        tid = (r.get("tx_id", "") or "").strip()
        if not tid:
            continue
        if tid not in existing:
            existing[tid] = {**{k: r.get(k, "N/A") for k in REPORT_FIELDNAMES}, "captured_at": ts}
            new_count += 1
        else:
            old = existing[tid]
            changed = False
            for field in ["object", "state", "attempts", "notes", "status", "action"]:
                val = (r.get(field, "") or "").strip()
                if not val or val in ("N/A", "—", "null"):
                    continue
                if val != (old.get(field, "") or "").strip():
                    old[field] = val; changed = True
            if changed:
                old["captured_at"] = ts; updated_count += 1

    if new_count == 0 and updated_count == 0:
        print("[Export] History workbook unchanged.")
        return 0, 0

    wb = Workbook()
    ws = wb.active
    ws.title = "Transactions"
    ws.append([h.replace("_", " ").title() for h in HISTORY_FIELDNAMES])
    for col_idx in range(1, len(HISTORY_FIELDNAMES) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
    for rec in sorted(existing.values(), key=lambda r: r.get("time", "") or "", reverse=True):
        ws.append([rec.get(k, "N/A") for k in HISTORY_FIELDNAMES])
    ws.freeze_panes = "A2"
    last_col = get_column_letter(len(HISTORY_FIELDNAMES))
    ws.auto_filter.ref = f"A1:{last_col}1"
    for i, width in enumerate(_HISTORY_COLUMN_WIDTHS, start=1):
        ws.column_dimensions[get_column_letter(i)].width = width

    try:
        wb.save(EXPORT_HISTORY_XLSX)
    except PermissionError:
        print("[Export] History workbook locked (open in Excel?) — skipping save.")
        return new_count, updated_count
    except Exception as e:
        print(f"[Export] History save error: {e}")
        return new_count, updated_count

    print(f"[Export] History saved: {len(existing)} total row(s) "
          f"({new_count} new, {updated_count} updated this run).")
    return new_count, updated_count


def build_transaction_export_workbook(rows, target_system, from_date, to_date):
    """rows: list of dicts shaped like REPORT_FIELDNAMES (see
    run_transaction_export_automation). Returns a BytesIO positioned at 0,
    ready for send_file."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Transactions"

    ws.append([f"Target system: {target_system}", f"Date range: {from_date} to {to_date}",
               f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"])
    for cell in ws[1]:
        cell.font = _TITLE_FONT
    ws.append([f"Rows: {len(rows)}"])
    ws.append([])

    ws.append(_COLUMN_LABELS)
    header_row_idx = ws.max_row
    for col_idx in range(1, len(_COLUMN_LABELS) + 1):
        cell = ws.cell(row=header_row_idx, column=col_idx)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL

    for row in rows:
        ws.append([
            row.get("tx_id", "N/A"), row.get("time", "N/A"), row.get("target", "N/A"),
            row.get("action", "N/A"), row.get("status", "N/A"), row.get("object", "N/A"),
            row.get("state", "N/A"), row.get("attempts", "N/A"), row.get("notes", "N/A"),
        ])
        status = (row.get("status", "") or "").lower()
        fill = _STATUS_FILLS["fail"] if re.search(r"fail|err", status) else (
            _STATUS_FILLS["success"] if "success" in status else None)
        if fill:
            for col_idx in range(1, len(_COLUMN_LABELS) + 1):
                ws.cell(row=ws.max_row, column=col_idx).fill = fill

    ws.freeze_panes = f"A{header_row_idx + 1}"
    last_col = get_column_letter(len(_COLUMN_LABELS))
    ws.auto_filter.ref = f"A{header_row_idx}:{last_col}{header_row_idx}"
    for i, width in enumerate(_COLUMN_WIDTHS, start=1):
        ws.column_dimensions[get_column_letter(i)].width = width

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
