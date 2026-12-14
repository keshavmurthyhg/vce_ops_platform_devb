"""Advanced Windchill Transaction List collector.

This collector intentionally lives beside, rather than replacing, the legacy
``transaction_filter_scraper`` implementation.  It reuses only its proven UI
navigation primitives.  Expanded rows are first-class failure events: their
own timestamp, object, attempts and notes are retained instead of being folded
into the transaction parent.
"""

from __future__ import annotations

import csv
import os
import re
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from common.tracker_timing_preferences import tracker_timing
from common.utils.date_presets import resolve_date_range
from windchill_monitoring.module import transaction_filter_scraper as legacy
from windchill_monitoring.module.edge_manager import fresh_edge_for_tracker
from windchill_monitoring.module.transaction_failure_history import (
    deduplicate_daily_objects,
)


TRANSACTION_URL = legacy.TRANSACTION_URL
HISTORY_CSV = legacy.HISTORY_CSV
CSV_FIELDNAMES = legacy.CSV_FIELDNAMES
_ADVANCED_LOCK = threading.Lock()
_EMPTY = {"", "N/A", "null", "—", "â€”"}
CET_CEST = ZoneInfo("Europe/Berlin")
RESTORE_SETTLE_SECONDS = 5
COLLECTOR_REVISION = "expanded-tree-v5-partial-save"
ZERO_GRID_CONFIRM_SECONDS = 0.5
SMALL_GRID_VIEWPORT_LIMIT = 10


def _cell(row, index, default=""):
    return row[index].strip() if len(row) > index and row[index] is not None else default


def _wait_for_filter_button(driver, tx_handle):
    """Wait for Windchill's asynchronously rendered transaction filter control.

    Scheduled runs start with no user interaction, so the ExtJS toolbar can
    render later than the old fixed three-second delay.  Raise the automation
    window once, then keep re-entering the transaction tab/frame search until
    the configured deadline instead of treating the first empty DOM scan as a
    permanent failure.
    """
    timeout = tracker_timing("transactions", "filter_button_timeout")
    poll = tracker_timing("transactions", "filter_button_poll_interval")
    deadline = time.monotonic() + timeout

    driver.switch_to.window(tx_handle)
    driver.switch_to.default_content()
    legacy._bring_to_front(driver)

    while time.monotonic() < deadline:
        try:
            driver.switch_to.window(tx_handle)
            driver.switch_to.default_content()
            button = legacy._find_filter_btn(driver)
            if button is not None:
                return button
        except Exception as exc:
            print(f"[AdvancedTransaction] Filter button search retry: {exc}")
        time.sleep(poll)
    return None


def _wait_for_filtered_grid_count(driver, timeout):
    """Return the stable filtered object count.

    An empty filtered grid has no rows to render or expand.  Confirm zero with
    one short follow-up read so the tracker does not spend the normal polling
    interval (and then enter the tree harvester) just to rediscover that fact.
    Non-empty grids retain the deliberately conservative settling cadence.
    """
    deadline = time.time() + timeout
    previous = None
    stable = 0
    while time.time() < deadline:
        match = re.search(
            r"\(\s*(\d+)\s*(?:of more than \d+\s*)?objects?\s*\)",
            driver.page_source,
        )
        if match:
            current = int(match.group(1))
            if current == 0:
                time.sleep(ZERO_GRID_CONFIRM_SECONDS)
                confirmation = re.search(
                    r"\(\s*(\d+)\s*(?:of more than \d+\s*)?objects?\s*\)",
                    driver.page_source,
                )
                if confirmation and int(confirmation.group(1)) == 0:
                    return 0
            stable = stable + 1 if current == previous else 0
            previous = current
            if stable >= 2:
                return current
        time.sleep(2.5)
    return int(previous) if previous is not None else None


def _child_event(parent, child):
    """Map a visible expanded row using its values, falling back to its parent."""
    child_time = _cell(child, 1)
    offset = 1
    if legacy._is_date(_cell(child, 0)):
        child_time = _cell(child, 0)
        offset = 0
    return {
        "tx_id": parent["tx_id"],
        "time": child_time or parent["time"],
        "object": legacy._clean_object_number(_cell(child, offset + 1)) or parent["object"],
        "state": _cell(child, offset + 2) or parent["state"],
        "target": _cell(child, offset + 3) or parent["target"],
        "action": _cell(child, offset + 4) or parent["action"],
        "status": _cell(child, offset + 5) or parent["status"],
        "attempts": _cell(child, offset + 6) or parent["attempts"],
        "notes": _cell(child, offset + 7) or parent["notes"],
    }


def parse_expanded_rows(raw_rows):
    """Return one event per expanded row, preserving each row's actual date."""
    events = []
    index = 0
    while index < len(raw_rows):
        cols = raw_rows[index]
        if not cols or not legacy._is_tx_id(_cell(cols, 0)):
            index += 1
            continue
        parent = {
            "tx_id": _cell(cols, 0),
            "time": _cell(cols, 1, "N/A") or "N/A",
            "object": legacy._clean_object_number(_cell(cols, 2)) or "N/A",
            "state": _cell(cols, 3) or "N/A",
            "target": _cell(cols, 4) or "N/A",
            "action": _cell(cols, 5) or "N/A",
            "status": _cell(cols, 6) or "N/A",
            "attempts": _cell(cols, 7) or "N/A",
            "notes": _cell(cols, 8) or "N/A",
        }
        index += 1
        children = []
        while index < len(raw_rows) and not legacy._is_tx_id(_cell(raw_rows[index], 0)):
            row = raw_rows[index]
            if row and (legacy._is_date(_cell(row, 0)) or legacy._is_date(_cell(row, 1))):
                children.append(row)
            index += 1
        if children:
            events.extend(_child_event(parent, child) for child in children)
        else:
            events.append(parent)

    # Virtualized captures can repeat the same expanded row.  Daily object
    # identity deliberately keeps the newest attempt/notes for that day.
    return deduplicate_daily_objects(events)


def parse_parent_rows(raw_rows):
    """Capture visible transaction parents before tree expansion."""
    parents = []
    for cols in raw_rows:
        if not cols or not legacy._is_tx_id(_cell(cols, 0)):
            continue
        parents.append({
            "tx_id": _cell(cols, 0),
            "time": _cell(cols, 1, "N/A") or "N/A",
            "object": legacy._clean_object_number(_cell(cols, 2)) or "N/A",
            "state": _cell(cols, 3) or "N/A",
            "target": _cell(cols, 4) or "N/A",
            "action": _cell(cols, 5) or "N/A",
            "status": _cell(cols, 6) or "N/A",
            "attempts": _cell(cols, 7) or "N/A",
            "notes": _cell(cols, 8) or "N/A",
        })
    return parents


def restore_missing_parents(events, parents):
    """Restore parents that ExtJS virtualization dropped after expansion."""
    captured_ids = {(row.get("tx_id") or "").strip() for row in events}
    return list(events) + [
        row for row in parents
        if (row.get("tx_id") or "").strip() not in captured_ids
    ]


def merge_captured_events(existing, incoming):
    """Merge repeated harvests while preferring the latest detailed row."""
    merged = {_event_identity(row): row for row in existing}
    for row in incoming:
        merged[_event_identity(row)] = row
    return list(merged.values())


def parents_missing_child_details(events, parents):
    """Return compact parents for which expansion yielded no real detail."""
    detailed_ids = {
        (row.get("tx_id") or "").strip()
        for row in events
        if legacy._has_real_data(row)
    }
    return [
        row for row in parents
        if not legacy._has_real_data(row)
        and (row.get("tx_id") or "").strip() not in detailed_ids
    ]


FIND_TRANSACTION_SCROLLER_JS = r"""
var rows=document.querySelectorAll('tr');
for(var i=0;i<rows.length;i++){
  var cell=rows[i].querySelector('td:first-child');
  var text=cell?(cell.innerText||'').trim():'';
  if(!/^\d[\d-]{9,}$/.test(text)) continue;
  var node=rows[i].parentElement;
  while(node && node!==document.body){
    var cls=' '+(node.className||'')+' ';
    if(cls.indexOf(' x-grid3-scroller ')>=0 ||
       cls.indexOf(' x-grid-scroller ')>=0 ||
       (node.scrollHeight>node.clientHeight+2 &&
        (cls.indexOf(' grid')>=0 || cls.indexOf(' tree')>=0))){return node;}
    node=node.parentElement;
  }
}
return null;
"""


EXTEND_TRANSACTION_GRID_JS = r"""
var scroller=arguments[0];
if(!scroller) return false;
var node=scroller;
while(node && node!==document.body){
  var cls=' '+(node.className||'')+' ';
  if(cls.indexOf(' x-grid3 ')>=0 || cls.indexOf(' x-grid-panel ')>=0){
    var rect=node.getBoundingClientRect();
    var wanted=Math.max(node.offsetHeight, window.innerHeight-rect.top-8);
    if(wanted>node.offsetHeight+2){
      var component=null;
      try {
        component=(window.Ext && node.id) ? Ext.getCmp(node.id) : null;
      } catch(ignore) {}
      if(component && typeof component.setHeight==='function'){
        component.setHeight(wanted);
        if(typeof component.doLayout==='function') component.doLayout();
      } else {
        node.style.height=wanted+'px';
      }
      window.dispatchEvent(new Event('resize'));
      return true;
    }
    return false;
  }
  node=node.parentElement;
}
return false;
"""


def _prepare_large_capture(driver, grid_count):
    """Enlarge capture before expanding a multi-row transaction tree."""
    original_rect = dict(driver.get_window_rect())
    # Small result sets are already present in the current viewport.  Avoid
    # resizing Edge just to expand and read a handful of parents; the harvest
    # still detects and traverses a real scrollbar if expanded children create
    # one later.
    if grid_count < SMALL_GRID_VIEWPORT_LIMIT:
        return original_rect, False

    # A larger count does not necessarily mean a virtualized/scrolling grid
    # (for example, a tall current viewport can already expose every parent).
    # Preserve the user's geometry when the compact list has no scroll range.
    scroller = driver.execute_script(FIND_TRANSACTION_SCROLLER_JS)
    if scroller is None:
        return original_rect, False
    scroll_range = int(driver.execute_script(
        "return Math.max(0,arguments[0].scrollHeight-arguments[0].clientHeight);",
        scroller,
    ) or 0)
    if scroll_range <= 0:
        return original_rect, False

    driver.maximize_window()
    time.sleep(0.5)
    scroller = driver.execute_script(FIND_TRANSACTION_SCROLLER_JS)
    if scroller is not None:
        driver.execute_script(EXTEND_TRANSACTION_GRID_JS, scroller)
    time.sleep(0.5)
    return original_rect, True


def _restore_capture_window(driver, original_rect, changed):
    """Restore the exact original monitor rectangle and allow it to settle."""
    if not changed or not original_rect:
        return
    driver.set_window_rect(
        x=original_rect["x"],
        y=original_rect["y"],
        width=original_rect["width"],
        height=original_rect["height"],
    )
    time.sleep(RESTORE_SETTLE_SECONDS)


def _read_all_compact_parent_rows(driver):
    """Scroll the unexpanded grid and capture every transaction parent."""
    scroller = driver.execute_script(FIND_TRANSACTION_SCROLLER_JS)
    if scroller is None:
        return parse_parent_rows(legacy._read_live_rows(driver))
    original_top = int(driver.execute_script("return arguments[0].scrollTop;", scroller) or 0)
    height = int(driver.execute_script("return arguments[0].clientHeight;", scroller) or 1)
    step = max(40, int(height * 0.5))
    parents = {}
    position = 0
    try:
        for _ in range(1000):
            driver.execute_script("arguments[0].scrollTop=arguments[1];", scroller, position)
            time.sleep(0.2)
            for row in parse_parent_rows(legacy._read_live_rows(driver)):
                parents[(row.get("tx_id") or "").strip()] = row
            end = int(driver.execute_script(
                "return Math.max(0,arguments[0].scrollHeight-arguments[0].clientHeight);",
                scroller,
            ) or 0)
            if position >= end:
                break
            position = min(position + step, end)
    finally:
        driver.execute_script("arguments[0].scrollTop=arguments[1];", scroller, original_top)
    return list(parents.values())


def _read_complete_transaction_rows(driver):
    """Expand every viewport, then capture the completed tree top-to-bottom."""
    original_reader = getattr(_read_complete_transaction_rows, "_original_reader", legacy._read_live_rows)
    try:
        scroller = driver.execute_script(FIND_TRANSACTION_SCROLLER_JS)
        if scroller is None:
            return original_reader(driver)
        scroll_range = int(driver.execute_script(
            "return Math.max(0,arguments[0].scrollHeight-arguments[0].clientHeight);", scroller
        ) or 0)
        if scroll_range <= 0:
            return original_reader(driver)
        original_top = int(driver.execute_script("return arguments[0].scrollTop;", scroller) or 0)
        height = int(driver.execute_script("return arguments[0].clientHeight;", scroller) or 1)
        step = max(40, int(height * 0.5))
        def end_position():
            return int(driver.execute_script(
                "return Math.max(0,arguments[0].scrollHeight-arguments[0].clientHeight);",
                scroller,
            ) or 0)

        def viewport_positions():
            position = 0
            for _ in range(1000):
                yield position
                end = end_position()
                if position >= end:
                    break
                position = min(position + step, end)

        def settled_rows(timeout=2.5):
            deadline = time.monotonic() + timeout
            previous = None
            stable = 0
            while time.monotonic() < deadline:
                current = tuple(tuple(row) for row in original_reader(driver))
                stable = stable + 1 if current == previous else 0
                if stable >= 2:
                    return current
                previous = current
                time.sleep(0.2)
            return previous or ()

        try:
            # Capture each viewport immediately after expanding any collapsed
            # parents found there.  Previously this performed one expansion
            # pass followed by two more top-to-bottom capture passes, causing
            # visible and unnecessary oscillation even when the user had
            # already expanded the entire tree.
            collected = []
            seen = set()
            for position in viewport_positions():
                driver.execute_script("arguments[0].scrollTop=arguments[1];", scroller, position)
                time.sleep(0.2)
                clicked = int(driver.execute_script(legacy.EXPAND_JS) or 0)
                if clicked:
                    time.sleep(1.5)
                for row in settled_rows():
                    signature = tuple(row)
                    if signature not in seen:
                        seen.add(signature)
                        collected.append(list(row))
        finally:
            driver.execute_script("arguments[0].scrollTop=arguments[1];", scroller, original_top)
        return collected
    except Exception as exc:
        print(f"[AdvancedTx] Complete-row read fallback: {exc}")
        return original_reader(driver)


def _event_identity(row):
    return (
        (row.get("tx_id") or "").strip(),
        (row.get("time") or "").strip(),
        (row.get("target") or "").strip().upper(),
        (row.get("object") or "").strip().upper(),
    )


def save_events(rows):
    """Merge reportable history without allowing an older duplicate to win."""
    os.makedirs(os.path.dirname(HISTORY_CSV), exist_ok=True)
    existing = []
    if os.path.exists(HISTORY_CSV) and os.path.getsize(HISTORY_CSV):
        with open(HISTORY_CSV, newline="", encoding="utf-8") as handle:
            existing = [dict(row) for row in csv.DictReader(handle)]

    collected_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    merged = {}
    new_count = 0
    for source, is_new in ((existing, False), (rows, True)):
        for raw in source:
            if not legacy._has_real_data(raw):
                # Parent grid rows contain transaction metadata but no part or
                # failure reason.  They are capture scaffolding, not failures
                # that may be persisted or reported.
                continue
            row = {field: raw.get(field, "N/A") for field in CSV_FIELDNAMES}
            if is_new:
                row["collected_at"] = collected_at
            key = _event_identity(row)
            previous = merged.get(key)
            if previous is None:
                merged[key] = row
                new_count += int(is_new)
            else:
                # Input order is not trusted. Compare event and collection
                # times so a stale scrape/history row cannot replace latest.
                rank = (legacy._parse_time(row["time"]), legacy._parse_time(row["collected_at"]))
                old_rank = (legacy._parse_time(previous["time"]), legacy._parse_time(previous["collected_at"]))
                if rank >= old_rank:
                    merged[key] = row

    saved = deduplicate_daily_objects(list(merged.values()))
    saved.sort(key=lambda row: legacy._parse_time(row.get("time", "")), reverse=True)
    with open(HISTORY_CSV, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDNAMES)
        writer.writeheader()
        writer.writerows({field: row.get(field, "N/A") for field in CSV_FIELDNAMES} for row in saved)
    return new_count


def _harvest(driver, tx_handle, frame_idx, safe_handles):
    """Expand and read the transaction tree in one top-to-bottom pass."""
    original_reader = legacy._read_live_rows
    _read_complete_transaction_rows._original_reader = original_reader
    try:
        legacy._switch_ctx(driver, tx_handle, frame_idx)
        # One bulk click for the initially visible viewport. The reader then
        # performs the same bulk click once per subsequent viewport.
        initial_clicks = int(driver.execute_script(legacy.EXPAND_JS) or 0)
        if initial_clicks:
            time.sleep(0.6)
        # Preserve the rows already rendered in the live DOM before moving the
        # ExtJS scroller.  This Windchill grid keeps expanded children in its
        # backing DOM, but a programmatic top-to-bottom scroll can transiently
        # expose an empty viewport and make the complete reader return no rows.
        # Merging both snapshots prevents a valid expanded tree from being
        # discarded by that final empty viewport.
        visible_rows = parse_expanded_rows(original_reader(driver))
        complete_rows = parse_expanded_rows(_read_complete_transaction_rows(driver))
        rows = merge_captured_events(visible_rows, complete_rows)
        if not rows:
            rows = parse_expanded_rows(original_reader(driver))
        if not rows and frame_idx is not None:
            driver.switch_to.window(tx_handle)
            driver.switch_to.default_content()
            rows = parse_expanded_rows(_read_complete_transaction_rows(driver))
        driver.switch_to.window(tx_handle)
        driver.switch_to.default_content()
        return rows
    finally:
        try:
            del _read_complete_transaction_rows._original_reader
        except AttributeError:
            pass


@fresh_edge_for_tracker(TRANSACTION_URL)
def run_advanced_transaction_automation(
    date_range_days=7,
    date_range_preset="custom",
    current_day_only=False,
):
    """Filter, fully expand and persist Transaction List failure events."""
    from windchill_monitoring.module.edge_manager import AUTOMATION_LOCK

    if not AUTOMATION_LOCK.acquire(timeout=tracker_timing("transactions", "automation_lock_timeout")):
        return {"success": False, "message": "Another Windchill automation is running.", "transactions": [], "new_count": 0, "grid_count": 0}
    try:
        with _ADVANCED_LOCK:
            return _run_locked(date_range_days, date_range_preset, current_day_only)
    finally:
        AUTOMATION_LOCK.release()


def _run_locked(date_range_days, date_range_preset, current_day_only=False):
    result = {"success": False, "message": "", "transactions": [], "new_count": 0, "grid_count": 0}
    try:
        if current_day_only:
            start = end = datetime.now(CET_CEST).date()
        else:
            start, end = resolve_date_range(date_range_preset, custom_days=date_range_days)
        driver = legacy._get_driver()
        initial_handles = set(driver.window_handles)
        tx_handle = legacy._find_or_open_tx_tab(driver)
        driver.switch_to.window(tx_handle)
        driver.switch_to.default_content()
        time.sleep(3)
        legacy._close_stale_popups(driver, tx_handle, safe_handles=initial_handles)
        known = set(driver.window_handles)
        button = _wait_for_filter_button(driver, tx_handle)
        if button is None:
            result["message"] = "Could not find 'Filter Transaction' button."
            return result
        legacy._safe_click(driver, button)
        popup = legacy._wait_new_window(driver, known, timeout=tracker_timing("transactions", "popup_timeout"))
        if popup is None or not legacy._fill_popup(driver, popup, start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")):
            result["message"] = "Could not apply the transaction filter."
            return result
        driver.switch_to.window(tx_handle)
        grid_count = _wait_for_filtered_grid_count(
            driver,
            tracker_timing("transactions", "filtered_grid_wait"),
        )
        if grid_count is None:
            result["message"] = "Could not confirm the filtered Integration Failure count."
            return result
        if grid_count == 0:
            result.update(
                success=True,
                message="Integration Failure filter completed: 0 failures found.",
            )
            return result
        frame_idx = legacy._find_table_ctx(driver)
        legacy._switch_ctx(driver, tx_handle, frame_idx)
        original_rect = None
        capture_window_changed = False
        try:
            legacy._switch_ctx(driver, tx_handle, frame_idx)
            original_rect, capture_window_changed = _prepare_large_capture(driver, grid_count)
            expanded_events = _harvest(driver, tx_handle, frame_idx, initial_handles)
            # The harvest assigns the parent transaction id to every child.
            # Build the completeness set from that same traversal instead of
            # doing a separate compact-grid top-to-bottom scan first.
            parent_rows_by_id = {}
            for event in expanded_events:
                tx_id = (event.get("tx_id") or "").strip()
                if tx_id and tx_id not in parent_rows_by_id:
                    parent_rows_by_id[tx_id] = event
            parent_rows = list(parent_rows_by_id.values())
            missing_details = parents_missing_child_details(expanded_events, parent_rows)
            missing_parent_count = max(0, grid_count - len(parent_rows))
            print(
                f"[AdvancedTx:{COLLECTOR_REVISION}] grid={grid_count} "
                f"parents={len(parent_rows)} events={len(expanded_events)} "
                f"incomplete={len(missing_details)} missing={missing_parent_count}"
            )
            events = restore_missing_parents(expanded_events, parent_rows)
        finally:
            # Restore the exact virtual-desktop rectangle, including negative
            # coordinates used by monitors positioned left of the laptop.
            driver.switch_to.window(tx_handle)
            driver.switch_to.default_content()
            _restore_capture_window(driver, original_rect, capture_window_changed)
        failures = [row for row in events if re.search(r"FAIL|ERR", (row.get("status") or "").upper())]
        failures.sort(key=lambda row: legacy._parse_time(row.get("time", "")), reverse=True)
        if grid_count > 0 and not failures:
            result["message"] = (
                f"Windchill reported {grid_count} failed transactions, but no rows were "
                "captured. History was left unchanged; retry the collection."
            )
            return result
        reportable_failures = [row for row in failures if legacy._has_real_data(row)]
        new_count = save_events(reportable_failures)
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for row in reportable_failures:
            row["collected_at"] = stamp
        reportable_count = len({(row.get("tx_id") or "").strip() for row in reportable_failures})
        result.update(success=True, transactions=reportable_failures, new_count=new_count,
                      grid_count=reportable_count,
                      message=(f"Advanced filter [{COLLECTOR_REVISION}] captured "
                               f"{len(reportable_failures)} expanded failure events ({new_count} new)."))
        if missing_details or missing_parent_count:
            incomplete_count = len(missing_details) + missing_parent_count
            result["message"] += (
                f" Saved the valid details; {incomplete_count} of "
                f"{grid_count or len(parent_rows)} transaction(s) remain incomplete."
            )
    except Exception as exc:
        result["message"] = f"Advanced transaction automation error: {exc}"
    return result


# Drop-in name for route/scheduler wiring.
run_transaction_filter_automation = run_advanced_transaction_automation
