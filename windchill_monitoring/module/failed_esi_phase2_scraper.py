"""Phase 2: expand Phase-1 ESI results and collect failed part reasons."""

import time
from datetime import datetime

from selenium.webdriver.common.by import By
from selenium.webdriver.common.action_chains import ActionChains

from common.tracker_timing_preferences import tracker_timing
from windchill_monitoring.module.edge_manager import AUTOMATION_LOCK
from windchill_monitoring.module.esi_transaction_admin_scraper import (
    _click_status_popup_and_read,
    _ensure_valid_window,
)
from windchill_monitoring.module.failed_esi_phase1_scraper import (
    _failed_dcn_cards,
    _read_all_result_rows,
    _save_history,
    _visible_result_count,
)
from windchill_monitoring.module.window_geometry import restore_window_rect


def _switch_to_existing_esi_results(driver):
    """Select the already-loaded ESI results tab without navigating/reloading."""
    for handle in driver.window_handles:
        try:
            driver.switch_to.window(handle)
            if "esiTransactionAdmin" not in (driver.current_url or ""):
                continue
            driver.find_element(By.ID, "esiTxnSearchResultsTree")
            if _visible_result_count(driver) > 0:
                return True
        except Exception:
            continue
    return False


def _attach_to_phase1_driver():
    """Attach without navigating away from Phase 1's loaded result table.

    The general ESI ``_build_driver`` helper runs Windchill authentication
    synchronization.  That synchronization navigates the current tab to the
    Windchill base page, destroying the result tree Phase 2 must reuse.
    The route/scheduler already owns a fresh authenticated Edge lifecycle, so
    Phase 2 must only attach to its existing DevTools target.
    """
    from windchill_monitoring.module.edge_manager import build_driver
    return build_driver(apply_saved_credentials=False)


def _show_completed_capture_before_close(driver):
    """Restore the ESI window, show the completed table, then allow cleanup."""
    try:
        restore_window_rect(driver, "esi_transaction")
    except Exception:
        # Window restoration is visual convenience; capture must still finish
        # if a managed desktop rejects resizing.
        pass
    from common.utils.wait_timer_banner import wait_with_timer
    wait_with_timer(
        driver,
        max(5, tracker_timing("change_report", "post_capture_close_wait")),
        "ESI capture complete - closing in",
    )


def _expand_results(driver, timeout=90):
    """Select every result, then invoke Windchill's toolbar Expand action."""
    before = _visible_result_count(driver)
    deadline = time.time() + timeout
    # Expand operates on the current selection. Clicking it with no selection
    # makes Windchill submit an empty result tree, so the header checkbox must
    # be selected and confirmed before the toolbar action is allowed.
    try:
        root = driver.find_element(By.ID, "esiTxnSearchResultsTree")
        driver.execute_script(
            "arguments[0].scrollIntoView({block:'center', inline:'nearest'});", root
        )
        time.sleep(.3)
        checkers = root.find_elements(
            By.CSS_SELECTOR, ".x-grid3-hd-inner.x-grid3-hd-checker"
        )
        buttons = root.find_elements(
            By.XPATH,
            ".//*[@id='esiTxnSearchResultsTree.toolBar']//button[normalize-space()='Expand']",
        )
        if checkers and buttons:
            selected_script = r"""
                var root = document.getElementById('esiTxnSearchResultsTree');
                var match = (root && (root.innerText || root.textContent) || '')
                    .match(/\(\s*(\d+)\s+objects?\s+selected\s*\)/i);
                return match ? Number(match[1]) : 0;
            """
            selected = int(driver.execute_script(selected_script) or 0)
            if selected <= 0:
                # ExtJS ignores element.click()/JavaScript click for this
                # header checker. A real pointer action updates its selection
                # model and the "N objects selected" footer.
                ActionChains(driver).move_to_element(checkers[0]).click().perform()
            selection_deadline = min(deadline, time.time() + 10)
            while time.time() < selection_deadline:
                selected = int(driver.execute_script(selected_script) or 0)
                # tableCount includes already-visible Transaction children,
                # while the header checker selects only top-level Released
                # Object rows.  A 4-object table can therefore correctly say
                # "2 objects selected".  Expand only needs a non-zero root
        # selection; requiring equality made Phase 2 stop here.
                if selected > 0:
                    break
                time.sleep(.25)
            if selected <= 0:
                return False

            driver.execute_script("arguments[0].click();", buttons[0])
            toolbar_deadline = min(deadline, time.time() + 15)
            while time.time() < toolbar_deadline:
        # Phase 1 already shows Transaction children. Their existing
                # tree-level CSS class is not proof that the toolbar Expand
                # action loaded the failed part rows. Usually the object count
                # grows, but Windchill also has a valid two-row result shape
                # where Expand only renders the Transaction row's actionable
                # Failed hyperlink. Treat that link as completion so Phase 2
                # can open it and collect the error instead of stopping here.
                if _visible_result_count(driver) > before:
                    return True
                actionable_failed_link = driver.execute_script(
                    r"""
                    var root = document.getElementById('esiTxnSearchResultsTree');
                    if (!root) return false;
                    return Array.from(root.querySelectorAll(
                        '.x-grid3-body > .x-grid3-row'
                    )).some(function(row) {
                        var status = row.querySelector('.x-grid3-col-status');
                        var value = status
                            ? (status.innerText || status.textContent || '').trim().toLowerCase()
                            : '';
                        return value === 'failed' && !!row.querySelector('.x-grid3-col-status a');
                    });
                    """
                )
                if actionable_failed_link:
                    return True
                time.sleep(.5)
            if _visible_result_count(driver) == 0 and before > 0:
                return False
    except Exception:
        return False
    return False


def _sort_results_failed_first(driver, timeout=20):
    """Sort the expanded tree by Status and confirm Failed rows come first."""
    def visible_statuses(root):
        # ExtJS replaces virtual-row elements while sorting/scrolling. Read
        # all visible status text in one browser-side operation so Selenium
        # never holds stale cell references between find and .text calls.
        return driver.execute_script(
            """
            return Array.from(arguments[0].querySelectorAll(
                '.x-grid3-body > .x-grid3-row .x-grid3-col-status'
            )).map(function(cell) {
                return (cell.innerText || cell.textContent || '').trim().toLowerCase();
            }).filter(Boolean);
            """,
            root,
        ) or []

    root = driver.find_element(By.ID, "esiTxnSearchResultsTree")
    driver.execute_script(
        "arguments[0].scrollIntoView({block:'center', inline:'nearest'});", root
    )
    time.sleep(.3)
    statuses = visible_statuses(root)
    failed_at = next((i for i, value in enumerate(statuses) if value == "failed"), None)
    succeeded_at = next((i for i, value in enumerate(statuses) if value == "succeeded"), None)
    if failed_at is not None and (succeeded_at is None or failed_at < succeeded_at):
        return True

    headers = root.find_elements(By.CSS_SELECTOR, ".x-grid3-hd-status")
    if not headers:
        return False
    ActionChains(driver).move_to_element(headers[0]).click().perform()

    deadline = time.time() + timeout
    while time.time() < deadline:
        root = driver.find_element(By.ID, "esiTxnSearchResultsTree")
        statuses = visible_statuses(root)
        failed_at = next((i for i, value in enumerate(statuses) if value == "failed"), None)
        succeeded_at = next((i for i, value in enumerate(statuses) if value == "succeeded"), None)
        if failed_at is not None and (succeeded_at is None or failed_at < succeeded_at):
            return True
        time.sleep(.5)
    return False


def _is_dcn_row(row):
    """Identify the DCN object even when Windchill leaves its parent blank."""
    description = (row.get("description") or "").strip().lower()
    return "design change" in description or "change notice" in description


def _esi_groups(rows):
    groups, group = [], []
    for row in rows:
        description = (row.get("description") or "").strip().lower()
        starts_released_object = description == "released object"
        # Windchill has two result shapes:
        #   Released Object -> Design Change child -> Transaction/parts
        #   Design Change root -> Transaction/parts
        # The second shape has no Released Object delimiter. Without treating
        # each subsequent DCN row as a boundary, every result is folded into
        # the first group and only its Failed hyperlink is opened.
        group_already_has_dcn = any(_is_dcn_row(item) for item in group)
        starts_next_flat_dcn = _is_dcn_row(row) and group_already_has_dcn
        if group and (starts_released_object or starts_next_flat_dcn):
            groups.append(group)
            group = []
        group.append(row)
    if group:
        groups.append(group)
    return groups


def _build_failure_rows(rows):
    output = []
    for group in _esi_groups(rows):
        parent = group[0]
        dcn_row = next((row for row in group if _is_dcn_row(row)), None)
        dcn_number = (dcn_row or parent).get("number", "")
        if not dcn_number:
            continue
        transaction = next((row for row in group if (row.get("description") or "").strip().lower() == "transaction"), {})
        target = (transaction.get("distribution_target") or "").strip()
        failed_parts = [
            row for row in group
            if (row.get("status") or "").strip().lower() == "failed"
            and row is not parent and row is not dcn_row and row is not transaction
        ]
        # Always retain the DCN-level failure as its own row, followed by
        # each failed related part.  Previously the presence of a failed part
        # replaced the DCN summary entirely, which lost the separate popup
        # reason exposed on the Design Change row.
        rows_to_emit = [parent]
        rows_to_emit.extend(row for row in failed_parts if row is not parent)
        for row in rows_to_emit:
            is_summary = row is parent
            # Some ESI failures expose their only actionable Failed link on
            # the Transaction row rather than on a part child. Preserve that
            # DOM row number as an internal popup-matching key while keeping
            # part_number blank in the persisted report.
            error_link_number = (
                row.get("number", "") if row.get("has_status_link") else ""
            )
            if is_summary:
                # In the common expanded layout the persisted summary comes
                # from Released Object, while the clickable Failed status is
                # on its Design Change child (the blue DCN link seen in the
                # live grid).  Keep that child business key so Phase 2 opens
                # the popup instead of silently considering the summary done.
                if dcn_row and dcn_row.get("has_status_link"):
                    error_link_number = dcn_row.get("number", "")
                elif transaction.get("has_status_link"):
                    error_link_number = transaction.get("number", "")
            output.append({
                "dcn_number": dcn_number,
                "transaction_number": transaction.get("number", ""),
                "part_number": "" if is_summary else row.get("number", ""),
                "name": row.get("name", ""),
                "dcn_state": (dcn_row or parent).get("state", ""),
                "state": row.get("state", ""),
                "description": row.get("description", ""),
                "distribution_target": row.get("distribution_target") or target,
                "status": row.get("status", "") or parent.get("status", ""),
                "start_date": row.get("start_date") or parent.get("start_date", ""),
                "reason": "",
                "_error_link_number": error_link_number,
            })
    return output


def _scan_expanded_rows(driver):
    """Collect expanded virtual-grid rows using small guarded scroll steps."""
    root = driver.find_element(By.ID, "esiTxnSearchResultsTree")
    scroller = root.find_element(By.CSS_SELECTOR, ".x-grid3-scroller")
    collected, position = {}, 0
    while True:
        driver.execute_script("arguments[0].scrollTop=arguments[1];arguments[0].dispatchEvent(new Event('scroll',{bubbles:true}));", scroller, position)
        time.sleep(.4)
        if _visible_result_count(driver) == 0:
            raise RuntimeError("Windchill cleared the results while scanning expanded rows.")
        for row in _read_all_result_rows(driver):
            key = tuple(row.get(k, "") for k in ("number", "state", "description", "distribution_target", "status", "start_date"))
            if any(key):
                # The ExtJS virtual grid can render the same logical row more
                # than once while scrolling.  During that re-render the text
                # is stable, but an actionable Failed status can briefly be
                # emitted as plain text instead of an anchor.  Never let that
                # later transient copy erase the link evidence captured from
                # the first viewport (notably the top-level DCN Failed link).
                previous = collected.get(key)
                if previous and previous.get("has_status_link"):
                    row["has_status_link"] = True
                collected[key] = row
        maximum = max(0, int(driver.execute_script("return arguments[0].scrollHeight", scroller) or 0) - int(driver.execute_script("return arguments[0].clientHeight", scroller) or 1))
        if position >= maximum: break
        position = min(maximum, position + max(22, int(scroller.size["height"]) - 44))
    driver.execute_script("arguments[0].scrollTop=0", scroller)
    return list(collected.values())


def _collect_reasons(driver, rows):
    # Status sorting moves failed parts away from their Released Object parent,
    # so popup matching cannot depend on the current DCN while walking the
    # sorted grid. Match the actionable row directly by part + target instead.
    pending = {}
    for row in rows:
        if (row.get("reason") or "").strip():
            continue
        part = (row.get("part_number") or row.get("_error_link_number") or "").strip()
        target = (row.get("distribution_target") or "").strip()
        if part:
            pending.setdefault((part, target), []).append(row)
    if not pending:
        return 0
    main = driver.current_window_handle
    clicked, attempts, position, passes = set(), {}, 0, 0
    while pending and passes < 1000:
      passes += 1
      # ExtJS replaces both rows and grid internals while virtual-scrolling
      # and after popup focus changes. Reacquire them on every pass.
      root = driver.find_element(By.ID, "esiTxnSearchResultsTree")
      scroller = root.find_element(By.CSS_SELECTOR, ".x-grid3-scroller")
      driver.execute_script(
          "arguments[0].scrollIntoView({block:'center', inline:'nearest'});"
          "arguments[1].scrollTop=arguments[2];"
          "arguments[1].dispatchEvent(new Event('scroll',{bubbles:true}));",
          root, scroller, position,
      )
      time.sleep(.4)
      opened_popup = False
      for element in root.find_elements(By.CSS_SELECTOR, ".x-grid3-body > .x-grid3-row"):
        def cell(field):
            found = element.find_elements(By.CSS_SELECTOR, f".x-grid3-col-{field}")
            return found[0].text.strip() if found else ""
        try:
            part = cell("number")
            target = cell("targetName")
        except Exception:
            break
        key = (part, target)
        links = element.find_elements(By.CSS_SELECTOR, ".x-grid3-col-status a")
        if not links:
            links = element.find_elements(
                By.CSS_SELECTOR,
                ".x-grid3-col-status [onclick], .x-grid3-col-status [role='link'], "
                ".x-grid3-col-status .linkfont",
            )
        if links and cell("status").lower() == "failed":
            match_keys = [key] if key in pending else [
                candidate for candidate in pending if candidate[0] == part
            ]
            if not match_keys:
                continue
            # Selenium 4's get_attribute atom is incompatible with the Edge
            # build used by Windchill (BOOLEAN_PROPERTIES.has error). Read the
            # native DOM properties directly so popup clicking is not skipped.
            native_marker = driver.execute_script(
                "return arguments[0].id || arguments[0].href || arguments[0].className || '';",
                links[0],
            ) or ""
            # Windchill commonly renders every Failed anchor with the same
            # javascript: href. Include the business key so the first popup
            # cannot incorrectly suppress every later failed part.
            marker = (part, target, native_marker)
            if marker not in clicked:
                max_attempts = 3
                if attempts.get(marker, 0) >= max_attempts:
                    continue
                attempts[marker] = attempts.get(marker, 0) + 1
                print(f"[EsiPhase2] Opening Failed popup for part={part!r}, target={target!r}.")
                reason = _click_status_popup_and_read(driver, links[0], main)
                if not reason:
                    print(
                        f"[EsiPhase2] Popup for part={part!r} returned no reason "
                        f"(attempt {attempts[marker]} of {max_attempts}); leaving it queued."
                    )
                    opened_popup = True
                    break
                clicked.add(marker)
                matches = []
                for match_key in match_keys:
                    matches.extend(pending.pop(match_key, []))
                for match in matches:
                    match["reason"] = reason
                print(
                    f"[EsiPhase2] Popup captured for part={part!r}: "
                    f"{len(reason)} character(s), {len(matches)} history row(s) updated."
                )
                if not pending:
                    root = driver.find_element(By.ID, "esiTxnSearchResultsTree")
                    scroller = root.find_element(By.CSS_SELECTOR, ".x-grid3-scroller")
                    driver.execute_script("arguments[0].scrollTop=0", scroller)
                    return len(clicked)
                # Popup focus can rebuild the virtual rows. Re-read this same
                # viewport before advancing so adjacent Failed links are not
                # skipped.
                opened_popup = True
                break
      if opened_popup:
          continue
      metrics = driver.execute_script(
          "return {height:arguments[0].scrollHeight, client:arguments[0].clientHeight};",
          scroller,
      ) or {}
      maximum = max(0, int(metrics.get("height") or 0) - int(metrics.get("client") or 1))
      if position >= maximum:
          break
      # Overlap viewports by two rows so virtualization boundaries cannot
      # hide a Failed link between scroll positions.
      position = min(maximum, position + max(22, int(metrics.get("client") or 1) - 44))
    root = driver.find_element(By.ID, "esiTxnSearchResultsTree")
    scroller = root.find_element(By.CSS_SELECTOR, ".x-grid3-scroller")
    driver.execute_script("arguments[0].scrollTop=0", scroller)
    return len(clicked)


def _capture_pre_expand_reasons(driver):
    """Capture DCN-level links before Expand replaces them with plain text."""
    candidates = []
    for row in _scan_expanded_rows(driver):
        if (
            (row.get("status") or "").strip().lower() == "failed"
            and row.get("has_status_link")
            and (row.get("number") or "").strip()
        ):
            candidates.append({
                "part_number": (row.get("number") or "").strip(),
                "distribution_target": (row.get("distribution_target") or "").strip(),
                "reason": "",
            })
    _collect_reasons(driver, candidates)
    return {
        row["part_number"]: row["reason"]
        for row in candidates
        if (row.get("reason") or "").strip()
    }


def scrape_failed_dcn_details(save_history=True):
    """Expand the current ESI result tree and always persist its report.

    ``save_history`` is retained for call compatibility, but successful Phase
    2 captures are operational evidence and are therefore always written.
    """
    if not AUTOMATION_LOCK.acquire(timeout=tracker_timing("change_report", "automation_lock_timeout")):
        return {"success": False, "failed_dcns": [], "message": "Another Windchill automation is running."}
    try:
        driver = _attach_to_phase1_driver()
        if not _ensure_valid_window(driver):
            return {"success": False, "failed_dcns": [], "message": "No valid Edge debugging window is available."}
        if not _switch_to_existing_esi_results(driver):
            return {"success": False, "failed_dcns": [],
                    "message": "Could not find the loaded ESI Search Results tab."}
        try:
            driver.maximize_window()
        except Exception:
            pass
        # The collapsed Stage-1 grid exposes some failure popups on the blue
        # DCN status link. Windchill's Expand rebuild removes those anchors,
        # so capture them while they still exist and merge them into the
        # expanded report below.
        pre_expand_reasons = _capture_pre_expand_reasons(driver)
        if not _expand_results(driver):
            return {"success": False, "failed_dcns": [],
                    "message": "Search Results did not expand after selecting the Number header checkbox."}
        rows = _build_failure_rows(_scan_expanded_rows(driver))
        for row in rows:
            # A DCN popup describes the overall transaction failure; a part
            # popup describes that specific related object. Never copy the
            # DCN reason onto part rows because _collect_reasons deliberately
            # skips rows that already have a reason.
            part_number = (row.get("part_number") or "").strip()
            if part_number:
                reason = pre_expand_reasons.get(part_number)
            else:
                reason = (
                    pre_expand_reasons.get((row.get("dcn_number") or "").strip())
                    or pre_expand_reasons.get((row.get("transaction_number") or "").strip())
                )
            if reason:
                row["reason"] = reason
        if rows and not any((row.get("_error_link_number") or "").strip() for row in rows):
            return {
                "success": False,
                "failed_dcns": rows,
                "message": (
                    "Expand completed without loading any failed part rows; "
                    "error hyperlinks were not available to capture."
                ),
            }
        # Persist the expanded-tree report before popup enrichment. A slow or
        # malformed status popup must never cause the whole capture to vanish.
        # A user may temporarily have the CSV open in Excel; that must not
        # prevent Failed hyperlinks from being opened and captured. The final
        # enriched write below remains mandatory and will surface the lock.
        # Both writes belong to one logical capture.  Reusing the timestamp
        # prevents the preliminary blank rows from becoming a newer-looking
        # snapshot than the enriched rows while the dashboard refreshes.
        capture_timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            _save_history(rows, captured_at=capture_timestamp)
        except PermissionError as exc:
            print(f"[EsiPhase2] Initial history snapshot deferred because the CSV is locked: {exc}")
        if not _sort_results_failed_first(driver):
            return {"success": False, "failed_dcns": rows,
                    "message": "Expanded report was saved, but results could not be sorted with Failed status first."}
        popup_count = _collect_reasons(driver, rows)
        reason_count = sum(bool(row.get("reason")) for row in rows)
        expected_reason_count = sum(bool(row.get("_error_link_number")) for row in rows)
        # Store an enriched snapshot as the latest history entry.
        _save_history(rows, captured_at=capture_timestamp)
        if reason_count < expected_reason_count:
            return {"success": False, "failed_dcns": rows,
                    "failed_count": len({r.get("dcn_number") for r in rows}),
                    "grid_count": _visible_result_count(driver),
                    "message": (f"Captured {reason_count} of {expected_reason_count} required "
                                f"Failed popup message(s) from {popup_count} opened link(s).")}
        for row in rows:
            row.pop("_error_link_number", None)
        _show_completed_capture_before_close(driver)
        return {"success": True, "failed_dcns": rows,
                "failed_count": len({r.get("dcn_number") for r in rows}),
                "grid_count": _visible_result_count(driver),
                "completed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "message": (f"Collected {len(rows)} failed part row(s) and "
                            f"captured {reason_count} popup message(s) from {popup_count} Failed link(s).")}
    finally:
        # The route/scheduler owns the complete fresh-Edge lifecycle. Keep
        # this same browser alive through final history persistence; the
        # outer tracker wrapper closes it only after this function returns.
        AUTOMATION_LOCK.release()
