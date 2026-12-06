"""Bulk Release Target automation for Windchill Resulting Objects.

Windchill defaults every Resulting Object to ``Change``.  The popup workflow
is therefore needed only when the operator approves a different target.
"""
from __future__ import annotations

import time

from selenium.common.exceptions import StaleElementReferenceException
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select

from common.tracker_timing_preferences import tracker_timing
from common.utils.wait_timer_banner import wait_with_timer


def apply_bulk_release_target(driver, target, steps):
    """Select every Resulting Object and apply ``target`` through the popup."""
    target = str(target or "").strip()
    if not target or target.casefold() == "change":
        steps.append("Release Target is Change; kept the Windchill OOTB default")
        return 0

    # Import lazily to avoid a module cycle: wc_change_task exposes the shared
    # grid primitives and delegates its public compatibility wrapper here.
    from Windchill_automation.module import wc_change_task as task

    section = task._section_containing(driver, "Resulting Objects")
    selected_count = task.select_all_grid_rows(
        driver, section, label="Resulting Objects"
    )
    section = task._section_containing(driver, "Resulting Objects")
    task._click_text(section, "Set Release Target")
    wait_with_timer(
        driver,
        tracker_timing("windchill_automation", "release_target_menu_wait"),
        "Set Release Target popup",
    )

    dialog, dropdown = _release_target_dialog_and_select(driver)
    try:
        Select(dropdown).select_by_visible_text(target)
    except Exception as exc:
        raise RuntimeError(
            f"Release Target option '{target}' was not found in the popup"
        ) from exc

    ok = _visible_dialog_button(dialog, "OK")
    if ok is None:
        raise RuntimeError("Set Release Target popup OK button was not found")
    try:
        ok.click()
    except StaleElementReferenceException:
        raise RuntimeError("Set Release Target popup refreshed before OK could be clicked")

    wait_with_timer(
        driver,
        tracker_timing("windchill_automation", "release_target_update_wait"),
        "Release Target update",
    )
    steps.append(
        f"Release Target set to '{target}' for all {selected_count} Resulting Object(s)"
    )
    return selected_count


def _release_target_dialog_and_select(driver):
    """Return the visible Set Release Target dialog and its dropdown."""
    timeout = tracker_timing("windchill_automation", "table_update_timeout")
    deadline = time.time() + timeout
    while time.time() < deadline:
        result = driver.execute_script(
            r"""
            const visible=e=>!!(e&&(e.offsetWidth||e.offsetHeight||e.getClientRects().length));
            const norm=v=>String(v||'').replace(/\s+/g,' ').trim().toLowerCase();
            const dialogs=[...document.querySelectorAll(
              '[role=dialog],.x-window,.x-window-dlg,.modal,.popup'
            )].filter(visible);
            for(const dialog of dialogs){
              if(!norm(dialog.innerText).includes('set release target')) continue;
              const selects=[...dialog.querySelectorAll('select')].filter(visible);
              if(selects.length) return {dialog, select:selects[0]};
            }
            return null;
            """
        )
        if result:
            return result["dialog"], result["select"]
        time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    raise RuntimeError("Set Release Target popup dropdown was not found")


def _visible_dialog_button(dialog, label):
    expected = str(label).strip().casefold()
    return dialog.parent.execute_script(
        r"""
        const root=arguments[0], expected=arguments[1];
        const visible=e=>!!(e&&(e.offsetWidth||e.offsetHeight||e.getClientRects().length));
        const norm=v=>String(v||'').replace(/\s+/g,' ').trim().toLowerCase();
        return [...root.querySelectorAll('button,input[type=button],input[type=submit],a')]
          .find(e=>visible(e)&&norm(e.innerText||e.value||e.textContent)===expected)||null;
        """,
        dialog,
        expected,
    )


__all__ = ["apply_bulk_release_target"]
