"""Windchill Design Change Task automation used by the DCN creation wizard.

The module deliberately stops short of clicking the outer Change Notice
``Finish`` button.  Callers can therefore prepare and validate a task, obtain
the user's final confirmation, and submit the DCN separately.
"""
from __future__ import annotations

import re
import time
from contextlib import contextmanager
from dataclasses import dataclass

from selenium.webdriver.common.by import By
from selenium.common.exceptions import StaleElementReferenceException, WebDriverException
from common.tracker_timing_preferences import tracker_timing
from common.utils.wait_timer_banner import clear_wait_timer, show_wait_timer, wait_with_timer


@dataclass
class TaskObject:
    number: str
    state: str
    action: str


@contextmanager
def _workflow_wait(driver, seconds, label):
    """Display one countdown while an ExtJS workflow condition is polled."""
    show_wait_timer(driver, seconds, label)
    try:
        yield
    finally:
        clear_wait_timer(driver)


def prepare_change_task(
    driver, parts, steps=None, cad_numbers=None, dcn_template="", release_target="",
    notice_type="Design Change Notice",
):
    """Route WTParts by lookup lifecycle and populate the open task."""
    steps = steps if steps is not None else []
    records = _unique_part_records(parts)
    is_np = bool(re.search(r"\bStage\s+NP\s+DCN\b", str(dcn_template or ""), re.I))
    is_temporary = str(notice_type or "").strip() == "Temporary Design Change Notice"
    if str(dcn_template or "").strip() == "Documents only" and records:
        raise RuntimeError("Documents only template cannot select WTParts")
    released = [p["number"] for p in records if _route_for_state(p.get("state")) == "revise"]
    resulting = list(released) if is_np else [p["number"] for p in records if _route_for_state(p.get("state")) == "resulting"]
    if is_np:
        released = []
    elif is_temporary:
        released = [p["number"] for p in records]
        resulting = []
    unsupported = [p for p in records if _route_for_state(p.get("state")) is None]
    if unsupported:
        labels = ", ".join(f"{p['number']} ({p.get('state') or 'Unknown'})" for p in unsupported)
        raise RuntimeError(f"Unsupported lifecycle state(s) in DCT routing: {labels}")
    _require_task_wizard(driver)
    _open_step(driver, "Participant List")
    selected = select_one_user_per_role(driver, steps)
    _open_step(driver, "Select Affected/Resulting Objects")
    steps.append(
        f"Lifecycle routing ({'Stage NP' if is_np else 'Temporary DCN' if is_temporary else 'standard'}): "
        f"{len(released)} object(s) to Affected Objects; {len(resulting)} object(s) directly to Resulting Objects"
    )
    add_affected_by_number(driver, released, steps)
    add_resulting_by_number(driver, resulting, steps)
    objects = [
        TaskObject(number=p["number"], state=p.get("state", ""),
                   action="added to affected for revision" if p["number"] in released else "added directly to resulting")
        for p in records
    ]
    added_cad = []
    if cad_numbers:
        steps.append(f"Deferred {len(cad_numbers)} CAD document(s); Resulting Objects unchanged")
    revisable = [] if is_temporary else released
    revised = revise_affected_objects(driver, revisable, steps) if revisable else []
    if released:
        steps.append("Released Affected Objects revised and confirmed in Resulting Objects")
    if release_target:
        set_release_targets_for_numbers(driver, resulting + released, release_target, steps)
    return {
        "participants": selected,
        "objects": [item.__dict__ for item in objects],
        "cad_resulting": added_cad,
        "revised": revised,
        "steps": steps,
    }


def _route_for_state(state):
    normalized = re.sub(r"[^a-z]", "", str(state or "").casefold())
    if "inwork" in normalized:
        return "resulting"
    if "manufacturingreleased" in normalized or normalized == "released":
        return "revise"
    return None


def _unique_part_records(parts):
    """Preserve lookup lifecycle data while normalising duplicate numbers."""
    seen, records = set(), []
    for part in parts or []:
        record = part if isinstance(part, dict) else {"number": part, "state": ""}
        number = str(record.get("number") or "").strip()
        key = number.casefold()
        if number and key not in seen:
            seen.add(key)
            records.append({**record, "number": number})
    if not records:
        raise ValueError("At least one part number is required")
    return records


def revise_affected_objects(driver, part_numbers, steps):
    """Open Revise, confirm it, then verify every resulting object."""
    numbers = _unique_numbers(part_numbers)
    original_handle = driver.current_window_handle
    section = _section_containing(driver, "Affected Objects")
    affected_count = _section_object_count(driver, "Affected Objects")
    if affected_count != len(numbers):
        raise RuntimeError(
            "Released-object Revise requires Affected Objects to contain only "
            f"the {len(numbers)} approved released object(s); found {affected_count}"
        )
    previous_resulting_count = _section_object_count(driver, "Resulting Objects") or 0
    _select_all_affected_rows(driver, section, len(numbers))

    old_handles = set(driver.window_handles)
    section = _section_containing(driver, "Affected Objects")
    _click_text(section, "Revise")
    timeout = tracker_timing("windchill_automation", "change_task_revision_timeout")
    deadline = time.time() + timeout
    revise_handle = None
    with _workflow_wait(driver, timeout, "DCT: opening Revise"):
        while time.time() < deadline:
            new_handles = [handle for handle in driver.window_handles if handle not in old_handles]
            if new_handles:
                revise_handle = new_handles[-1]
                driver.switch_to.window(revise_handle)
            ok = _enabled_wizard_button(driver, "OK")
            if ok is not None:
                steps.append(
                    f"Revise opened with OK visible for {len(numbers)} affected object(s)"
                )
                ok.click()
                break
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
        else:
            raise RuntimeError("Revise dialog opened but its OK button was not visible")

    # Across TEST, QA, and DEVA, OK may either close the Revise window or reuse
    # that window for the New Change Task editor.  Support both outcomes for
    # every DCN method so a completed task is never left at its Finish button.
    close_deadline = time.time() + timeout
    reused_revise_handle = False
    with _workflow_wait(driver, timeout, "DCT: applying revision"):
        while revise_handle is not None and time.time() < close_deadline:
            if revise_handle not in driver.window_handles:
                break
            try:
                driver.switch_to.window(revise_handle)
                text = driver.execute_script(
                    "return document.body ? document.body.innerText : ''"
                )
                if "New Change Task" in text and _enabled_wizard_button(driver, "Finish"):
                    reused_revise_handle = True
                    break
            except WebDriverException:
                pass
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    if (
        revise_handle is not None
        and revise_handle in driver.window_handles
        and not reused_revise_handle
    ):
        raise RuntimeError("Revise dialog did not close after confirming OK")
    if reused_revise_handle:
        driver.switch_to.window(revise_handle)
        steps.append("Revise returned to the New Change Task wizard")
    else:
        if original_handle not in driver.window_handles:
            raise RuntimeError("The DCT window was not available after confirming Revise")
        driver.switch_to.window(original_handle)
        from Windchill_automation.module.wc_change_notice import _switch_to_dct_editor_frame
        _switch_to_dct_editor_frame(driver, timeout=timeout)

    table_timeout = tracker_timing("windchill_automation", "table_update_timeout")
    result_deadline = time.time() + table_timeout
    remaining = set(numbers)
    with _workflow_wait(driver, table_timeout, "DCT: refreshing Resulting Objects"):
        while time.time() < result_deadline and remaining:
            try:
                current_count = _section_object_count(driver, "Resulting Objects")
                if current_count is not None and current_count >= previous_resulting_count + len(numbers):
                    remaining.clear()
                    break
                resulting = _section_containing(driver, "Resulting Objects")
                remaining = {
                    number for number in remaining
                    if _row_for_number(resulting, number, required=False) is None
                }
            except (StaleElementReferenceException, WebDriverException):
                time.sleep(tracker_timing("windchill_automation", "poll_interval"))
                continue
            if remaining:
                time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    if remaining:
        raise RuntimeError(
            "Revised object(s) did not appear in Resulting Objects: "
            + ", ".join(sorted(remaining))
        )
    steps.append(
        f"Revised {len(numbers)} P-Manufacturing Released object(s) from "
        "Affected Objects into Resulting Objects"
    )
    return numbers


def _select_all_affected_rows(driver, section, expected_count):
    """Use the ExtJS ``Select all rows`` control for every affected row."""
    return select_all_grid_rows(
        driver, section, expected_count=expected_count, label="Affected Objects"
    )


def select_all_grid_rows(driver, section, expected_count=None, label="Grid"):
    """Use an ExtJS header checker and verify its selected-object footer.

    DCT supplies an exact expected count. Search Results intentionally omits it
    because Windchill may return multiple released iterations per keyword.
    """
    selectors = section.find_elements(
        By.CSS_SELECTOR,
        "[ext\\:qtip='Select all rows'], .x-grid3-hd-inner.x-grid3-hd-checker",
    )
    selectors = [
        element for element in selectors
        if driver.execute_script(
            "return !!(arguments[0].offsetWidth || arguments[0].offsetHeight || arguments[0].getClientRects().length)",
            element,
        )
    ]
    if not selectors:
        raise RuntimeError(f"{label} select-all column checkbox was not found")
    selectors[-1].click()

    timeout = tracker_timing("windchill_automation", "table_update_timeout")
    deadline = time.time() + timeout
    selected_pattern = re.compile(r"\(\s*(\d+)\s+objects?\s+selected\s*\)", re.I)
    with _workflow_wait(driver, timeout, f"Selecting all {label} rows"):
        while time.time() < deadline:
            text = section.parent.execute_script(
                "return arguments[0].innerText || ''", section
            )
            match = selected_pattern.search(text)
            selected_count = int(match.group(1)) if match else 0
            if selected_count and (
                expected_count is None or selected_count == expected_count
            ):
                return selected_count
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    raise RuntimeError(
        f"{label} select-all did not select "
        + (f"all {expected_count} object(s)" if expected_count is not None else "any objects")
    )


def add_cad_resulting_objects(driver, cad_numbers, steps):
    """Add CAD documents directly to Resulting Objects without lifecycle lookup."""
    numbers = _unique_numbers(cad_numbers) if cad_numbers else []
    resulting = _section_containing(driver, "Resulting Objects")
    added = []
    for number in numbers:
        if _row_for_number(resulting, number, required=False) is not None:
            steps.append(f"CAD already present in Resulting Objects: {number}")
            added.append(number)
            continue
        field = _find_add_by_number(resulting, "resulting")
        driver.execute_script("arguments[0].focus()", field)
        field.clear()
        field.send_keys(number)
        _choose_number_suggestion(driver, number, object_label="CAD document")
        _wait_for_number(resulting, number)
        added.append(number)
        steps.append(f"CAD added directly to Resulting Objects: {number}")
    return added


def select_one_user_per_role(driver, steps):
    """Expand participant groups and select one leaf user in every role column."""
    _table_containing(driver, "Participant")
    role_columns = {
        "DRW_CHECKER": "Drawing Checker",
        "REVIEWER": "Engineering Reviewer",
        "MANAGER_REVIEWER": "Manager Reviewer",
        "ASSIGNEE": "Task Owner",
    }

    selected = {}
    for column_key, role_name in role_columns.items():
        row_text = None
        for attempt in range(5):
            try:
                row_text = _user_checkbox_in_group(driver, role_name, column_key)
                break
            except (StaleElementReferenceException, WebDriverException):
                # Expanding or selecting any participant can replace the full
                # ExtJS tree. Re-enter the role search with fresh elements.
                if attempt == 4:
                    raise RuntimeError(
                        f"Participant grid kept refreshing while selecting '{role_name}'"
                    )
                time.sleep(tracker_timing("windchill_automation", "poll_interval"))
        if not row_text:
            raise RuntimeError(f"No selectable individual was found in participant group '{role_name}'")
        selected[role_name] = row_text
        steps.append(f"Participant — {role_name}: {row_text}")
    return selected


def _user_checkbox_in_group(driver, group_name, column_key):
    """Clear a role default, expand its first group, and return one individual."""
    if group_name == "Task Owner":
        _scroll_participant_role_to_bottom(driver, group_name)
    script = r"""
      const roleName=arguments[0].toLowerCase(), key=arguments[1], phase=arguments[2];
      const rows=[...document.querySelectorAll('tr')];
      const kind=(r,n)=>[...r.querySelectorAll('img')].some(i=>i.closest('tr')===r && (i.src||'').includes(n+'.gif'));
      const disconnected=r=>[...r.querySelectorAll('img')].some(i=>{
        const meta=[i.src,i.alt,i.title,i.className].join(' ').toLowerCase();
        const structural=/(role|group|user)\.gif(?:\?|$)/.test(meta);
        return /(broken|disconnect|inactive|disabled|unavailable|invalid|deleted|offline)/.test(meta) ||
          (!structural && i.complete && i.naturalWidth===0);
      });
      const roleIndex=rows.findIndex(r=>kind(r,'role') && (r.innerText||'').toLowerCase().includes(roleName));
      if(roleIndex<0) return null;
      const role=rows[roleIndex];
      if(phase==='role') return [role.querySelector('td.x-grid3-td-'+key+' input[type=checkbox]'), role.querySelector('[class*=ux-maximgb-tg-elbow][class*=plus]')];
      const groups=[];
      for(let i=roleIndex+1;i<rows.length;i++){ if(kind(rows[i],'role')) break; if(kind(rows[i],'group')) groups.push(rows[i]); }
      if(!groups.length) return null;
      if(phase==='group') return groups.map(r=>r.querySelector('[class*=ux-maximgb-tg-elbow][class*=plus]')).filter(Boolean);
      for(let i=roleIndex+1;i<rows.length;i++){
        if(kind(rows[i],'role')) break;
        if(kind(rows[i],'user') && !disconnected(rows[i])) {
          const box=rows[i].querySelector('td.x-grid3-td-'+key+' input[type=checkbox]');
          if(phase==='select' && box){ if(!box.checked) box.click(); return (rows[i].innerText||'').trim(); }
          return box;
        }
      }
      return null;
    """
    role_controls = driver.execute_script(script, group_name, column_key, "role")
    if not role_controls:
        scrollers = driver.find_elements(By.CSS_SELECTOR, ".x-grid3-scroller")
        for fraction in (0, 0.25, 0.5, 0.75, 1):
            for scroller in scrollers:
                driver.execute_script(
                    "arguments[0].scrollTop=arguments[0].scrollHeight*arguments[1]",
                    scroller, fraction,
                )
            wait_with_timer(
                driver,
                tracker_timing("windchill_automation", "participant_scroll_settle_wait"),
                f"Find {group_name}",
            )
            role_controls = driver.execute_script(script, group_name, column_key, "role")
            if role_controls:
                break
    if not role_controls:
        return _expand_participant_groups_until_user(driver, group_name, column_key)
    role_box, role_expander = role_controls
    if role_box is not None and driver.execute_script("return !!arguments[0].checked", role_box):
        try:
            role_box.click()
        except Exception:
            driver.execute_script("arguments[0].click()", role_box)
        wait_with_timer(
            driver,
            tracker_timing("windchill_automation", "participant_role_clear_wait"),
            f"Clear {group_name} role selection",
        )
        role_controls = driver.execute_script(script, group_name, column_key, "role")
        role_expander = role_controls[1] if role_controls else None
    if role_expander is not None:
        role_expander.click()
        wait_with_timer(
            driver,
            tracker_timing("windchill_automation", "participant_role_expand_wait"),
            f"Expand {group_name}",
        )
    # Every group expansion rerenders the ExtJS grid. The helper deliberately
    # reacquires the next expander or user on each pass instead of retaining a
    # list of WebElements that becomes stale after the first click.
    return _expand_participant_groups_until_user(driver, group_name, column_key)


def _scroll_participant_role_to_bottom(driver, group_name):
    """Expose a bottom role before interacting with its virtualized rows."""
    driver.execute_script(
        """
        const roleName=arguments[0].toLowerCase();
        const directKind=(r,n)=>[...r.querySelectorAll('img')]
          .some(i=>i.closest('tr')===r && (i.src||'').includes(n+'.gif'));
        const rows=[...document.querySelectorAll('tr')];
        const role=rows.find(r=>directKind(r,'role') &&
          (r.innerText||'').trim().toLowerCase()===roleName);
        const scrollers=[...document.querySelectorAll('.x-grid3-scroller')]
          .filter(e=>e.offsetWidth||e.offsetHeight||e.getClientRects().length);
        for(const scroller of scrollers) scroller.scrollTop=scroller.scrollHeight;
        if(role) role.scrollIntoView({block:'end',inline:'nearest'});
        """,
        group_name,
    )
    wait_with_timer(
        driver,
        tracker_timing("windchill_automation", "participant_scroll_settle_wait"),
        f"Scroll to {group_name}",
    )


def _expand_participant_groups_until_user(driver, group_name, column_key):
    """Reacquire ExtJS rows after every expansion until a role user appears."""
    deadline = time.time() + tracker_timing(
        "windchill_automation", "wizard_step_ready_timeout"
    )
    locate = r"""
      const roleName=arguments[0].toLowerCase(), key=arguments[1];
      const rows=[...document.querySelectorAll('tr')];
      const kind=(r,n)=>[...r.querySelectorAll('img')].some(i=>i.closest('tr')===r && (i.src||'').includes(n+'.gif'));
      const disconnected=r=>[...r.querySelectorAll('img')].some(i=>{
        const meta=[i.src,i.alt,i.title,i.className].join(' ').toLowerCase();
        const structural=/(role|group|user)\.gif(?:\?|$)/.test(meta);
        return /(broken|disconnect|inactive|disabled|unavailable|invalid|deleted|offline)/.test(meta) ||
          (!structural && i.complete && i.naturalWidth===0);
      });
      const start=rows.findIndex(r=>kind(r,'role') && (r.innerText||'').toLowerCase().includes(roleName));
      if(start<0) return {state:'missing-role'};
      for(let i=start+1;i<rows.length;i++){
        if(kind(rows[i],'role')) break;
        if(kind(rows[i],'user') && !disconnected(rows[i])){
          const box=rows[i].querySelector('td.x-grid3-td-'+key+' input[type=checkbox]');
          if(box) return {state:'user', box, text:(rows[i].innerText||'').trim()};
        }
      }
      for(let i=start;i<rows.length;i++){
        if(i>start && kind(rows[i],'role')) break;
        const expander=rows[i].querySelector('[class*=ux-maximgb-tg-elbow][class*=plus]');
        if(expander) return {state:'expand', expander};
      }
      return {state:'waiting'};
    """
    while time.time() < deadline:
        found = driver.execute_script(locate, group_name, column_key) or {}
        if found.get("state") == "user":
            box = found["box"]
            if not driver.execute_script("return !!arguments[0].checked", box):
                try:
                    box.click()
                except Exception:
                    driver.execute_script("arguments[0].click()", box)
            return found["text"]
        if found.get("state") == "missing-role":
            return None
        if found.get("state") == "expand":
            expander = found["expander"]
            try:
                expander.click()
            except Exception:
                driver.execute_script("arguments[0].click()", expander)
            wait_with_timer(
                driver,
                tracker_timing("windchill_automation", "participant_role_expand_wait"),
                f"Expand {group_name} participant group",
            )
        else:
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    return None


def add_affected_by_number(driver, part_numbers, steps):
    """Add every requested number to the Affected Objects table."""
    for number in part_numbers:
        _add_number_with_stale_recovery(driver, number, "Affected Objects", "affected")
        steps.append(f"Change object added: {number}")


def add_resulting_by_number(driver, part_numbers, steps):
    """Add In-Work WTParts directly to Resulting Objects.

    If Windchill has already placed one in Affected Objects, use the supported
    Copy/Paste controls to recover it without revising an In-Work object.
    """
    for number in part_numbers:
        affected = _section_containing(driver, "Affected Objects")
        resulting = _section_containing(driver, "Resulting Objects")
        if _row_for_number(resulting, number, required=False) is not None:
            steps.append(f"In-Work object already in Resulting Objects: {number}")
            continue
        misplaced = _row_for_number(affected, number, required=False)
        if misplaced is not None:
            _select_row(misplaced)
            _click_text(affected, "Copy")
            resulting = _section_containing(driver, "Resulting Objects")
            _click_text(resulting, "Paste")
            _wait_for_number(resulting, number)
            steps.append(f"Copied misplaced In-Work object from Affected to Resulting Objects: {number}")
            continue
        _add_number_with_stale_recovery(driver, number, "Resulting Objects", "resulting")
        steps.append(f"In-Work object added directly to Resulting Objects: {number}")


def move_all_affected_to_resulting(driver, part_numbers, steps):
    """Copy every selected Affected row to Resulting, then remove the originals."""
    numbers = _unique_numbers(part_numbers)
    affected = _section_containing(driver, "Affected Objects")
    _select_all_affected_rows(driver, affected, len(numbers))
    affected = _section_containing(driver, "Affected Objects")
    _click_text(affected, "Copy")
    resulting = _section_containing(driver, "Resulting Objects")
    _click_text(resulting, "Paste")

    timeout = tracker_timing("windchill_automation", "table_update_timeout")
    deadline = time.time() + timeout
    remaining = set(numbers)
    while time.time() < deadline and remaining:
        if _section_object_count(driver, "Resulting Objects") >= len(numbers):
            remaining.clear()
            break
        resulting = _section_containing(driver, "Resulting Objects")
        remaining = {
            number for number in remaining
            if _row_for_number(resulting, number, required=False) is None
        }
        if remaining:
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    if remaining:
        raise RuntimeError(
            "Copied object(s) did not appear in Resulting Objects: "
            + ", ".join(sorted(remaining))
        )
    steps.append(
        f"Selected all and copied {len(numbers)} Affected object(s) to Resulting Objects"
    )

    affected = _section_containing(driver, "Affected Objects")
    _select_all_affected_rows(driver, affected, len(numbers))
    # Windchill's Affected Objects toolbar names this action ``Remove``.
    # Keep the lookup scoped to the table component: page-level Delete actions
    # refer to other Windchill objects and are not valid for this grid.
    affected = _section_containing(driver, "Affected Objects")
    _click_text(affected, "Remove")
    remove_deadline = time.time() + timeout
    remaining = set(numbers)
    while time.time() < remove_deadline and remaining:
        if _section_object_count(driver, "Affected Objects") == 0:
            remaining.clear()
            break
        affected = _section_containing(driver, "Affected Objects")
        remaining = {
            number for number in remaining
            if _row_for_number(affected, number, required=False) is not None
        }
        if remaining:
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    if remaining:
        raise RuntimeError(
            "Moved object(s) remained in Affected Objects after Remove: "
            + ", ".join(sorted(remaining))
        )
    steps.append(f"Removed {len(numbers)} copied object(s) from Affected Objects")
    return numbers


def paste_affected_from_clipboard(driver, part_numbers, steps):
    """Paste a Search Results selection into Affected Objects in one action."""
    numbers = _unique_numbers(part_numbers)
    affected = _section_containing(driver, "Affected Objects")
    _click_text(affected, "Paste")
    timeout = tracker_timing("windchill_automation", "table_update_timeout")
    deadline = time.time() + timeout
    remaining = set(numbers)
    with _workflow_wait(driver, timeout, "DCT: pasting Affected Objects"):
        while time.time() < deadline and remaining:
            try:
                if _section_object_count(driver, "Affected Objects") >= len(numbers):
                    remaining.clear()
                    break
                affected = _section_containing(driver, "Affected Objects")
                remaining = {
                    number for number in remaining
                    if _row_for_number(affected, number, required=False) is None
                }
            except (StaleElementReferenceException, WebDriverException):
                pass
            if remaining:
                time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    if remaining:
        raise RuntimeError(
            "Clipboard object(s) did not appear in Affected Objects: "
            + ", ".join(sorted(remaining))
        )
    steps.append(f"Pasted {len(numbers)} approved object(s) into Affected Objects in bulk")
    return numbers


def move_affected_to_resulting(driver, part_numbers, steps):
    """Move only the named Affected rows to Resulting Objects.

    Method 2 deliberately starts with every Advanced Search result in the
    Affected table.  In-Work rows must therefore be copied out and removed
    individually while released rows remain available for Revise.
    """
    # A released-only Method 2 DCN has no In-Work rows to move.  Treat that as
    # a valid no-op and continue to Revise the pre-populated Affected Objects.
    if not part_numbers:
        return []
    numbers = _unique_numbers(part_numbers)
    affected = _section_containing(driver, "Affected Objects")
    for number in numbers:
        _select_row(_row_for_number(affected, number))
    _click_text(affected, "Copy")
    resulting = _section_containing(driver, "Resulting Objects")
    _click_text(resulting, "Paste")

    timeout = tracker_timing("windchill_automation", "table_update_timeout")
    deadline = time.time() + timeout
    remaining = set(numbers)
    while time.time() < deadline and remaining:
        resulting = _section_containing(driver, "Resulting Objects")
        remaining = {
            number for number in remaining
            if _row_for_number(resulting, number, required=False) is None
        }
        if remaining:
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    if remaining:
        raise RuntimeError(
            "Copied object(s) did not appear in Resulting Objects: "
            + ", ".join(sorted(remaining))
        )

    affected = _section_containing(driver, "Affected Objects")
    for number in numbers:
        _select_row(_row_for_number(affected, number))
    _click_text(affected, "Remove")
    remove_deadline = time.time() + timeout
    remaining = set(numbers)
    while time.time() < remove_deadline and remaining:
        affected = _section_containing(driver, "Affected Objects")
        remaining = {
            number for number in remaining
            if _row_for_number(affected, number, required=False) is not None
        }
        if remaining:
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    if remaining:
        raise RuntimeError(
            "Moved object(s) remained in Affected Objects after Remove: "
            + ", ".join(sorted(remaining))
        )
    steps.append(
        f"Moved {len(numbers)} In-Work Advanced Search row(s) from Affected to Resulting Objects"
    )
    return numbers


def route_method2_in_work_objects(driver, part_numbers, steps, *, all_objects_in_work=False):
    """Dedicated Method 2 route for In-Work objects only."""
    if not part_numbers:
        steps.append("No In-Work objects require copy/paste routing")
        return []
    if all_objects_in_work:
        return move_all_affected_to_resulting(driver, part_numbers, steps)
    return move_affected_to_resulting(driver, part_numbers, steps)


def route_method2_released_objects(driver, part_numbers, steps):
    """Dedicated Method 2 route for P-Manufacturing Released objects only.

    Released objects remain in Affected Objects and are revised together.
    Windchill then creates their new iterations in Resulting Objects.
    """
    if not part_numbers:
        steps.append("No P-Manufacturing Released objects require revision")
        return []
    steps.append(
        f"Keeping {len(part_numbers)} P-Manufacturing Released object(s) in "
        "Affected Objects for bulk Revise"
    )
    return revise_affected_objects(driver, part_numbers, steps)


def _add_number_with_stale_recovery(driver, number, section_label, table_kind, attempts=5):
    """Add one object while tolerating ExtJS replacing the grid mid-action."""
    for attempt in range(attempts):
        try:
            if _number_is_in_change_object_sections(driver, number):
                return
            before = _section_object_count(driver, section_label)
            section = _section_containing(driver, section_label)
            field = _find_add_by_number(section, table_kind)
            driver.execute_script("arguments[0].focus()", field)
            field.clear()
            field.send_keys(number)
            _choose_number_suggestion(driver, number)
            _wait_for_added_number_or_count(driver, number, section_label, before)
            return
        except StaleElementReferenceException:
            # The suggestion click may have succeeded just before the refresh.
            # Re-check before typing the same number again.
            if _number_is_in_change_object_sections(driver, number):
                return
            if attempt + 1 < attempts:
                time.sleep(tracker_timing("windchill_automation", "poll_interval"))
                continue
            raise RuntimeError(
                f"Windchill kept refreshing while adding part {number}; "
                f"the grid was reacquired {attempts} times"
            )


def _number_is_in_change_object_sections(driver, number):
    for label in ("Affected Objects", "Resulting Objects"):
        try:
            if _row_for_number(_section_containing(driver, label), number, required=False) is not None:
                return True
        except StaleElementReferenceException:
            return False
    return False


def _section_object_count(driver, label):
    """Read the ExtJS ``( N objects )`` total without retaining the grid."""
    section = _section_containing(driver, label)
    text = section.parent.execute_script("return arguments[0].innerText || ''", section)
    match = re.search(r"\(\s*(\d+)\s+objects?\s*\)", text, re.I)
    return int(match.group(1)) if match else None


def _wait_for_added_number_or_count(driver, number, label, previous_count, timeout=None):
    """Verify an add even when the requested row is outside the virtual viewport."""
    timeout = timeout or tracker_timing("windchill_automation", "table_update_timeout")
    deadline = time.time() + timeout
    show_wait_timer(driver, timeout, f"Adding {number}")
    try:
        while time.time() < deadline:
            try:
                if _number_is_in_change_object_sections(driver, number):
                    return
                current = _section_object_count(driver, label)
                if previous_count is not None and current is not None and current > previous_count:
                    return
            except StaleElementReferenceException:
                pass
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
        raise RuntimeError(f"Part {number} did not appear in {label}")
    finally:
        clear_wait_timer(driver)


def route_affected_objects(driver, part_numbers, steps):
    """Batch-revise Released objects and add In-Work objects as resulting."""
    affected = _section_containing(driver, "Affected Objects")
    resulting = _section_containing(driver, "Resulting Objects")
    routed = []
    released = []
    for number in part_numbers:
        existing_result = _row_for_number(resulting, number, required=False)
        if existing_result is not None:
            state = _state_from_row(existing_result) or "In Work"
            action = "already in resulting"
            routed.append(TaskObject(number=number, state=state, action=action))
            steps.append(f"{number}: {state} - {action}")
            continue
        row = _row_for_number(affected, number)
        state = _state_from_row(row)
        normalized = re.sub(r"[^a-z]", "", state.casefold())
        if "released" in normalized or not normalized:
            released.append((number, row, state or "Released"))
            continue
        elif "inwork" in normalized:
            field = _find_add_by_number(resulting, "resulting")
            driver.execute_script("arguments[0].focus()", field)
            field.clear()
            field.send_keys(number)
            _choose_number_suggestion(driver, number)
            _wait_for_number(resulting, number)
            action = "added to resulting"
        else:
            raise RuntimeError(
                f"Part {number} has unsupported state '{state}'. Expected Released or In Work."
            )
        routed.append(TaskObject(number=number, state=state, action=action))
        steps.append(f"{number}: {state} — {action}")
    if released:
        for _, row, _ in released:
            _select_row(row)
        _click_text(affected, "Revise")
        for number, _, state in released:
            _wait_for_number(resulting, number)
            action = "revised to resulting"
            routed.append(TaskObject(number=number, state=state, action=action))
            steps.append(f"{number}: {state} - {action}")
        steps.append(f"Revised {len(released)} selected Affected Object(s) together")
    return routed


def set_release_targets_for_numbers(driver, numbers, target, steps):
    """Compatibility wrapper for the shared bulk Release Target workflow."""
    if not numbers:
        steps.append("No Resulting Objects require a Release Target")
        return 0
    from Windchill_automation.module.release_target import apply_bulk_release_target
    return apply_bulk_release_target(driver, target, steps)


def _unique_numbers(values):
    seen, result = set(), []
    for value in values or []:
        number = str(value or "").strip()
        key = number.casefold()
        if number and key not in seen:
            seen.add(key)
            result.append(number)
    if not result:
        raise ValueError("At least one part number is required")
    return result


def _require_task_wizard(driver):
    from Windchill_automation.module.environment_methods import change_task_for
    return change_task_for().require_task_wizard(driver)


def _open_step(driver, label):
    from Windchill_automation.module.environment_methods import change_task_for
    return change_task_for().open_step(driver, label)


def _click_step_navigation(driver, label, initial=None):
    from Windchill_automation.module.environment_methods import change_task_for
    return change_task_for().click_step_navigation(driver, label, initial)


def _wizard_step_control(driver, label):
    """Return the interactive ancestor for a visible wizard step label."""
    element = _visible_text_element(driver, label)
    if element is None:
        return None
    return driver.execute_script(
        r"""
        let el=arguments[0];
        while(el && el!==document.body){
          const tag=(el.tagName||'').toLowerCase();
          const role=(el.getAttribute && el.getAttribute('role')||'').toLowerCase();
          const cls=(el.className||'').toString().toLowerCase();
          if(tag==='a' || tag==='button' || role==='tab' ||
             /(^|\\s)(x-tab-strip|wizard[^ ]*step|step-link)/.test(cls)) return el;
          el=el.parentElement;
        }
        return arguments[0];
        """,
        element,
    )


def _enabled_wizard_button(driver, label):
    """Return the visible enabled Windchill footer button with this label."""
    wanted = " ".join(label.split()).casefold()
    return driver.execute_script(
        r"""
        const wanted=arguments[0];
        const normalize=value=>String(value||'').replace(/\s+/g,' ').trim().toLowerCase();
        const buttons=[...document.querySelectorAll(
          'button,input[type="button"],input[type="submit"]'
        )].filter(element=>{
          const text=element.innerText||element.value||'';
          const wrapper=element.closest('.x-item-disabled,[aria-disabled="true"]');
          const visible=!!(element.offsetWidth||element.offsetHeight||element.getClientRects().length);
          return visible && !element.disabled && !wrapper && normalize(text)===wanted;
        });
        return buttons.length ? buttons[buttons.length-1] : null;
        """,
        wanted,
    )


def _wait_for_step_ready(driver, label, timeout, retry_next=False):
    """Wait for the destination grid, not merely for the Next click to return."""
    deadline = time.time() + timeout
    show_wait_timer(driver, timeout, f"Loading {label}")
    next_retry = time.time() + tracker_timing(
        "windchill_automation", "wizard_next_retry_interval"
    )
    try:
        while time.time() < deadline:
            if _step_is_ready(driver, label):
                return
            if retry_next and time.time() >= next_retry:
                button = _enabled_wizard_button(driver, "Next")
                if button is None:
                    button = _wizard_step_control(driver, label)
                if button is not None:
                    _click_step_navigation(driver, label, button)
                next_retry = time.time() + tracker_timing(
                    "windchill_automation", "wizard_next_retry_interval"
                )
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
        raise RuntimeError(f"Change Task did not finish loading step '{label}'")
    finally:
        clear_wait_timer(driver)


def _step_is_ready(driver, label):
    """Return whether a DCT destination is active after a possible rerender."""
    if label == "Participant List":
        ready = driver.find_elements(
            By.XPATH,
            "//tr[.//img[contains(@src,'role.gif')]] | "
            "//table[.//td[contains(@class,'x-grid3-td-DRW_CHECKER')]] | "
            "//input[@type='checkbox' and ancestor::td[contains(@class,'x-grid3-td-')]]",
        )
        if ready:
            return True
        return bool(driver.execute_script(
            """
            const wanted=arguments[0].toLowerCase();
            const visible=e=>!!(e && (e.offsetWidth || e.offsetHeight || e.getClientRects().length));
            const active=[...document.querySelectorAll(
              '[role=tab][aria-selected=true],.x-tab-strip-active,.active,.selected'
            )].some(e=>visible(e) && (e.innerText||'').trim().toLowerCase()===wanted);
            const grid=[...document.querySelectorAll(
              '.x-grid3,.x-grid-panel,table.x-grid3-row-table,[role=grid]'
            )].some(visible);
            return active && grid;
            """,
            label,
        ))
    if label == "Select Affected/Resulting Objects":
        return bool(
            driver.find_elements(By.ID, "table__changeTask_affectedItems_table_TABLE")
            and driver.find_elements(By.ID, "table__changeTask_resultingItems_table_TABLE")
        )
    return _visible_text_element(driver, label) is not None



def _visible_text_element(root, text):
    # ``text()`` only sees direct text nodes. Windchill tabs may contain nested
    # spans and non-breaking spaces, so compare the rendered innerText instead.
    expected = " ".join(str(text).replace("\u00a0", " ").split()).casefold()
    # Filter and rank inside one browser command. Iterating WebElements from an
    # earlier find_elements snapshot races with ExtJS replacing the wizard.
    executor = root if hasattr(root, "execute_script") else root.parent
    scope = None if hasattr(root, "execute_script") else root
    return executor.execute_script(
        r"""
        const expected=arguments[0], scope=arguments[1]||document;
        const normalize=value=>String(value||'').replace(/\u00a0/g,' ')
          .replace(/\s+/g,' ').trim().toLowerCase();
        const matches=[...scope.querySelectorAll(
          'a,button,input,span,div,li,[role="tab"]'
        )].filter(element=>{
          const rendered=element.innerText||element.value||element.textContent||'';
          const visible=!!(element.offsetWidth||element.offsetHeight||element.getClientRects().length);
          return visible && normalize(rendered)===expected;
        });
        matches.sort((a,b)=>(a.outerHTML||'').length-(b.outerHTML||'').length);
        return matches[0]||null;
        """,
        expected, scope,
    )


def _table_containing(driver, header):
    tables = driver.find_elements(By.XPATH, f"//table[.//*[contains(normalize-space(.), {_xpath_literal(header)})]]")
    if not tables:
        raise RuntimeError(f"Table containing '{header}' was not found")
    return tables[-1]


def _section_containing(driver, label):
    table_ids = {
        "Affected Objects": "table__changeTask_affectedItems_table_TABLE",
        "Resulting Objects": "table__changeTask_resultingItems_table_TABLE",
    }
    table_id = table_ids.get(label)
    if table_id:
        matches = driver.find_elements(By.ID, table_id)
        if matches:
            return matches[0]
    xpath = (
        "//*[self::fieldset or self::div][.//*[self::span or self::div or self::h2 or self::h3]"
        f"[normalize-space(text())={_xpath_literal(label)}]]"
    )
    candidates = driver.find_elements(By.XPATH, xpath)
    if not candidates:
        raise RuntimeError(f"'{label}' section was not found")
    return min(
        candidates,
        key=lambda e: len(e.parent.execute_script("return arguments[0].innerHTML || ''", e)),
    )


def _table_headers(table):
    return [cell.text.strip() for cell in table.find_elements(By.XPATH, ".//th | .//tr[1]/td")]


def _user_checkbox(table, column_key, checked=False):
    xpath = (
        ".//tr[.//img[contains(@src,'user.gif')]]"
        f"//td[contains(@class,'x-grid3-td-{column_key}')]"
        "//input[@type='checkbox']"
    )
    boxes = table.find_elements(By.XPATH, xpath)
    if checked:
        boxes = [box for box in boxes if box.parent.execute_script("return arguments[0].checked", box)]
    return boxes[0] if boxes else None


def _expand_role_group(driver, table, column_key):
    rows = table.find_elements(
        By.XPATH,
        ".//tr[.//img[contains(@src,'group.gif')] and "
        f".//td[contains(@class,'x-grid3-td-{column_key}')]//input[@type='checkbox']]",
    )
    for row in rows:
        expanders = row.find_elements(By.XPATH, ".//*[contains(@class,'ux-maximgb-tg-elbow-plus')]")
        if expanders:
            try:
                expanders[0].click()
            except Exception:
                driver.execute_script(
                    "arguments[0].dispatchEvent(new MouseEvent('mousedown',{bubbles:true}));"
                    "arguments[0].dispatchEvent(new MouseEvent('mouseup',{bubbles:true}));"
                    "arguments[0].click()",
                    expanders[0],
                )
            return


def _collapse_expanded_groups(driver):
    rows = driver.find_elements(By.XPATH, ".//tr[.//img[contains(@src,'group.gif')]]")
    for row in rows:
        controls = row.find_elements(By.XPATH, ".//*[contains(@class,'ux-maximgb-tg-elbow-minus')]")
        if controls:
            try:
                controls[0].click()
            except Exception:
                driver.execute_script("arguments[0].click()", controls[0])


def _looks_like_group(row):
    cls = (row.get_dom_attribute("class") or "").casefold()
    return "group" in cls or bool(row.find_elements(By.XPATH, ".//*[@aria-expanded]"))


def _find_add_by_number(section, table_kind):
    fields = section.find_elements(
        By.XPATH,
        ".//input[contains(translate(@placeholder,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'add by number')]",
    )
    if not fields:
        driver = section.parent
        quick_add = section.find_elements(By.CSS_SELECTOR, "input.x-form-field")
        quick_add = [
            field for field in quick_add
            if ".searchInListTextBox" not in (field.get_dom_attribute("id") or "")
            and "filterSelect" not in (field.get_dom_attribute("id") or "")
            and driver.execute_script(
                "return !!(arguments[0].offsetWidth || arguments[0].offsetHeight || arguments[0].getClientRects().length)",
                field,
            )
        ]
        if quick_add:
            fields = [quick_add[0]]
    if not fields:
        raise RuntimeError("Add by Number field was not found")
    return fields[0]


def _wait_for_number(section, number, timeout=None):
    timeout = timeout or tracker_timing("windchill_automation", "table_update_timeout")
    driver = section.parent
    deadline = time.time() + timeout
    show_wait_timer(driver, timeout, f"Waiting for {number}")
    try:
        while time.time() < deadline:
            if _row_for_number(section, number, required=False) is not None:
                return
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
        raise RuntimeError(f"Part {number} did not appear in the table")
    finally:
        clear_wait_timer(driver)


def _wait_for_number_in_sections(driver, number, timeout=None):
    timeout = timeout or tracker_timing("windchill_automation", "table_update_timeout")
    deadline = time.time() + timeout
    show_wait_timer(driver, timeout, f"Adding {number}")
    try:
        while time.time() < deadline:
            sections = (
                _section_containing(driver, "Affected Objects"),
                _section_containing(driver, "Resulting Objects"),
            )
            if any(_row_for_number(section, number, required=False) is not None for section in sections):
                return
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
        raise RuntimeError(f"Part {number} did not appear in Affected or Resulting Objects")
    finally:
        clear_wait_timer(driver)


def _choose_number_suggestion(driver, number, timeout=None, object_label="WTPart"):
    timeout = timeout or tracker_timing("windchill_automation", "suggestion_timeout")
    deadline = time.time() + timeout
    xpath = f"//*[starts-with(normalize-space(.), {_xpath_literal(number + ',')})]"
    show_wait_timer(driver, timeout, f"{object_label} suggestion")
    try:
        while time.time() < deadline:
            candidates = driver.find_elements(By.XPATH, xpath)
            candidates = [
                element for element in candidates
                if element.tag_name.casefold() in {"div", "li", "span", "td"}
                and driver.execute_script(
                    "return !!(arguments[0].offsetWidth || arguments[0].offsetHeight || arguments[0].getClientRects().length)",
                    element,
                )
            ]
            if candidates:
                choice = min(candidates, key=lambda element: len(element.text or ""))
                driver.execute_script("arguments[0].click()", choice)
                return
            time.sleep(tracker_timing("windchill_automation", "suggestion_poll_interval"))
        raise RuntimeError(f"No {object_label} suggestion appeared for {number}")
    finally:
        clear_wait_timer(driver)


def _row_for_number(section, number, required=True):
    for row in section.find_elements(By.XPATH, ".//tr[td]"):
        if number.casefold() in row.text.casefold().split():
            return row
    if required:
        raise RuntimeError(f"Part {number} was not found in the table")
    return None


def _row_number(row):
    text = row.text.strip()
    return bool(re.search(r"\b[A-Za-z0-9][A-Za-z0-9_.-]{2,}\b", text))


def _state_from_row(row):
    text = row.text
    match = re.search(r"\b(Released|In[ -]?Work)\b", text, re.I)
    return match.group(1) if match else ""


def _select_row(row):
    boxes = row.find_elements(By.CSS_SELECTOR, "input[type='checkbox']")
    if not boxes:
        raise RuntimeError(f"No row selector was found for '{row.text[:80]}'")
    if not boxes[0].parent.execute_script("return arguments[0].checked", boxes[0]):
        boxes[0].parent.execute_script("arguments[0].click()", boxes[0])


def _set_row_selected(row, selected):
    boxes = row.find_elements(By.CSS_SELECTOR, "input[type='checkbox']")
    if boxes and bool(boxes[0].parent.execute_script("return arguments[0].checked", boxes[0])) != selected:
        boxes[0].parent.execute_script("arguments[0].click()", boxes[0])


def _click_text(root, text):
    element = _visible_text_element(root, text)
    if element is None:
        raise RuntimeError(f"Action '{text}' was not found")
    element.parent.execute_script("arguments[0].click()", element)
    wait_with_timer(
        element.parent,
        tracker_timing("windchill_automation", "poll_interval"),
        text,
    )


def _xpath_literal(value):
    if "'" not in value:
        return f"'{value}'"
    if '"' not in value:
        return f'"{value}"'
    pieces = value.split("'")
    return "concat(" + ", \"'\", ".join(f"'{piece}'" for piece in pieces) + ")"
