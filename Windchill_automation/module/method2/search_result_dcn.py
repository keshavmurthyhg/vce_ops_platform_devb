"""Create a Change Notice from validated WTParts selected in search results.

This module is deliberately isolated from the established product-navigation
workflow.  The caller supplies lifecycle data gathered by the normal lookup:
released objects are searched and selected in bulk when present. If the full
lookup contains only In-Work objects, those rows are selected instead and the
DCT moves them from Affected Objects to Resulting Objects without revision.
"""
from __future__ import annotations

from contextlib import contextmanager
import re
import time

from selenium.webdriver.common.action_chains import ActionChains
from selenium.common.exceptions import WebDriverException

from Windchill_automation.module.method2.generate_advanced_search import (
    submit_generate_advanced_search,
)
from Windchill_automation.module.wc_change_notice import (
    _apply_dcn_fields,
    _fill_form_fields,
    _finish_dct_and_return,
    _switch_to_dct_editor_frame,
    _submit_form,
    _wait_for_dct_edit_controls,
    _wait_for_enabled_wizard_button,
    _wait_for_implementation_plan,
    _wizard_wait,
    validate_dcn_fields,
    wait_for_created_dcn,
)
from Windchill_automation.module.wc_search import _js_click
from common.tracker_timing_preferences import tracker_timing
from common.utils.wait_timer_banner import clear_wait_timer, show_wait_timer


class InheritedContextMismatch(RuntimeError):
    """Windchill skipped Set Context and inherited a non-approved product."""


@contextmanager
def _method2_wait(driver, setting, label):
    seconds = tracker_timing("windchill_method2", setting)
    show_wait_timer(driver, seconds, label)
    try:
        yield seconds
    finally:
        clear_wait_timer(driver)


def _route(state):
    value = "".join(ch for ch in str(state or "").casefold() if ch.isalpha())
    if "released" in value:
        return "affected"
    if "inwork" in value:
        return "resulting"
    return "unsupported"


def split_parts(parts):
    """Return released and In-Work records without losing lookup metadata."""
    released, in_work, unsupported = [], [], []
    for part in parts or []:
        bucket = _route(part.get("state") if isinstance(part, dict) else "")
        {"affected": released, "resulting": in_work}.get(bucket, unsupported).append(part)
    return released, in_work, unsupported


def _normalise_context(value):
    text = str(value or "").strip().replace("\\", "/").casefold()
    text = re.sub(r"\s*/\s*", "/", text)
    text = re.sub(r"/(?:parts|folders?|migratedparts)\s*/?$", "", text)
    return text.strip(" / ")


def _parts_match_target_context(parts, product_name):
    target = _normalise_context(product_name)
    contexts = {
        _normalise_context(part.get("context"))
        for part in parts if isinstance(part, dict) and part.get("context")
    }
    return bool(target and contexts and contexts == {target})


def _visible_text(driver, text, root=None):
    return driver.execute_script(r"""
        const root=arguments[0] || document, wanted=String(arguments[1]||'').trim().toLowerCase();
        const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);
          return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'};
        const nodes=[...root.querySelectorAll('a,button,span,div,td')].filter(e=>
          visible(e) && String(e.textContent||'').replace(/\s+/g,' ').trim().toLowerCase()===wanted);
        for(const node of nodes){
          const clickable=node.closest('a,button,[onclick],[class*="menu-item"]');
          if(clickable && visible(clickable)) return clickable;
        }
        return nodes[0] || null;
    """, root, text)


def _visible_menu_item(driver, text):
    return driver.execute_script(r"""
        const wanted=String(arguments[0]||'').trim().toLowerCase();
        const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);
          return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'};
        return [...document.querySelectorAll('.x-menu-item')].find(e=>
          visible(e) && String(e.textContent||'').replace(/\s+/g,' ').trim().toLowerCase()===wanted
        ) || null;
    """, text)


def _expand_menu_item(driver, item):
    expanded = driver.execute_script(r"""
        let node=arguments[0];
        while(node){
          if(node.id && window.Ext){
            const cmp=Ext.getCmp(node.id);
            if(cmp && cmp.menu){
              if(cmp.activate) cmp.activate();
              if(cmp.expandMenu) cmp.expandMenu();
              else if(cmp.showMenu) cmp.showMenu();
              else cmp.menu.show(node);
              return true;
            }
          }
          node=node.parentElement;
        }
        return false;
    """, item)
    if not expanded:
        ActionChains(driver).move_to_element(item).pause(0.75).perform()


def _search_results_section(driver):
    """Return the loaded left-side Advanced Search result panel."""
    return driver.execute_script(r"""
        const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);
          return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'};
        const workspace=document.getElementById('advancedNavigation-contentDiv');
        if(!workspace) return null;
        const candidates=[...workspace.querySelectorAll('.x-grid3-hd-checker')]
          .filter(control=>visible(control))
          .map(control=>{
            const root=control.closest('.x-panel') || control.closest('.x-grid3');
            const rows=root ? root.querySelectorAll('.x-grid3-row,.x-grid-row').length : 0;
            const counts=root ? [...root.querySelectorAll('.tableCount')]
              .map(e=>String(e.textContent||'').replace(/\s+/g,' ').trim()) : [];
            return {root,rows,hasSelectionFooter:counts.some(t=>/objects?\s+selected/i.test(t))};
          })
          .filter(item=>item.root && item.rows>0 && item.hasSelectionFooter)
          .sort((a,b)=>b.rows-a.rows);
        return candidates[0] ? candidates[0].root : null;
    """)


def _select_search_result_parts(driver, parts):
    """Select only the exact exported rows shown in the approval window.

    A keyword search can return older revisions as extra rows.  Selecting the
    header checkbox therefore sends more objects to the DCN than the operator
    approved. Match number, exported version and lifecycle state before
    selecting one row per part. This prevents a stale or manually supplied
    approval state from revising an object that Windchill currently shows as
    In Work.
    """
    section = _search_results_section(driver)
    if not section:
        raise RuntimeError("Advanced Search result header checkbox was not found")
    targets = [{
        "number": str(part.get("number") or "").strip(),
        "version": str(part.get("version") or "").strip(),
        "state": str(part.get("state") or "").strip(),
    } for part in parts]
    chosen, missing = [], []
    for target in targets:
        result = driver.execute_script(r"""
        const root=arguments[0], target=arguments[1];
        const norm=value=>String(value||'').replace(/\s+/g,' ').trim().toLowerCase();
        const rows=[...root.querySelectorAll('.x-grid3-row,.x-grid-row')];
        const lifecycle=value=>norm(value).replace(/[^a-z]/g,'');
        const number=norm(target.number), version=norm(target.version), state=lifecycle(target.state);
        const row=rows.find(candidate=>{
          const cells=[...candidate.querySelectorAll('.x-grid3-cell-inner,.x-grid-cell-inner,td')]
            .map(cell=>norm(cell.textContent));
          return cells.some(cell=>cell===number) &&
            (!version || cells.some(cell=>cell===version || cell.startsWith(version+' '))) &&
            (!state || cells.some(cell=>lifecycle(cell)===state));
        });
        if(!row) return {found:false,checker:null,selected:false};
        return {
          found:true,
          checker:row.querySelector('.x-grid3-row-checker,.x-grid-row-checker'),
          selected:/x-grid3-row-selected|x-grid-row-selected/.test(row.className)
        };
        """, section, target)
        checker = result.get("checker") if result else None
        if not result or not result.get("found") or checker is None:
            label = target["number"] + (f" {target['version']}" if target["version"] else "")
            if target["state"]:
                label += f" [{target['state']}]"
            missing.append(label)
            continue
        if not result.get("selected"):
            # WebElement.click() sends the browser click sequence that ExtJS's
            # CheckboxSelectionModel listens for. HTMLElement.click() changes
            # the DOM but leaves Windchill's selected-object model at zero.
            driver.execute_script(r"""
                const checker=arguments[0], row=checker.closest('.x-grid3-row,.x-grid-row');
                const scroller=checker.closest('.x-grid3-scroller,.x-grid-view,.x-grid-body');
                if(scroller && row){
                  scroller.scrollTop=Math.max(0,row.offsetTop-(scroller.clientHeight-row.offsetHeight)/2);
                }
            """, checker)
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
            try:
                checker.click()
            except WebDriverException:
                # A legacy ExtJS scroller can briefly cover a newly revealed
                # checker. A native pointer action recalculates its live hit
                # point after the scroll instead of reusing stale coordinates.
                ActionChains(driver).move_to_element(checker).click().perform()
        chosen.append(target["number"])

    if missing:
        raise RuntimeError(
            "Approved Advanced Search row(s) were not found: " + ", ".join(missing)
        )

    selected_pattern = re.compile(r"\(\s*(\d+)\s+objects?\s+selected\s*\)", re.I)
    selected_count = 0
    with _method2_wait(
        driver, "approved_row_selection_timeout", "Method 2: selecting approved rows"
    ) as timeout:
        deadline = time.time() + timeout
        while time.time() < deadline:
            text = driver.execute_script(r"""
                const section=arguments[0], panel=section.closest('.x-panel') || section;
                return String(panel.innerText||panel.textContent||'');
            """, section)
            matches = selected_pattern.findall(text or "")
            selected_count = max((int(value) for value in matches), default=0)
            if selected_count == len(chosen):
                return selected_count
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    raise RuntimeError(
        f"Search Results selection did not register: expected {len(chosen)}, "
        f"Windchill reported {selected_count} selected"
    )


def _copy_selected_search_results(driver, steps):
    """Copy the selected rows to Windchill's object clipboard."""
    copy_button = _visible_text(driver, "Copy")
    if copy_button is None:
        raise RuntimeError("Copy action was not found above the selected Search Results")
    _js_click(driver, copy_button)
    time.sleep(tracker_timing("windchill_automation", "wizard_transition_wait"))
    steps.append("Copied approved Search Results to the Windchill clipboard")


def _clear_search_result_selection(driver):
    """Clear rows so Actions opens a context-selectable empty CN."""
    driver.execute_script(r"""
        const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);
          return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'};
        for(const input of [...document.querySelectorAll('input[type=checkbox]:checked')].filter(visible))
          input.click();
        for(const row of [...document.querySelectorAll('.x-grid3-row-selected,.x-grid-row-selected')].filter(visible)){
          const checker=row.querySelector('.x-grid3-row-checker,.x-grid-row-checker');
          if(checker) checker.click();
        }
    """)
    time.sleep(tracker_timing("windchill_automation", "wizard_transition_wait"))


def _close_wrong_context_wizard(driver, search_handle):
    """Close only the unsaved wrong-context CN and restore Search Results."""
    current = driver.current_window_handle
    if current != search_handle and current in driver.window_handles:
        driver.close()
    if search_handle not in driver.window_handles:
        raise RuntimeError("Search Results window was not available for context recovery")
    driver.switch_to.window(search_handle)


def _search_results_actions(driver, section):
    """Return the Actions button in the toolbar immediately above this grid."""
    return driver.execute_script(r"""
        const section=arguments[0], workspace=document.getElementById('advancedNavigation-contentDiv') || document;
        if(!section) return null;
        const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);
          return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'};
        const checkers=[...section.querySelectorAll('.x-grid3-hd-checker')].filter(visible);
        if(!checkers.length) return null;
        const checker=checkers.sort((a,b)=>{
          const ar=(a.closest('.x-grid3')||a.parentElement).querySelectorAll('.x-grid3-row').length;
          const br=(b.closest('.x-grid3')||b.parentElement).querySelectorAll('.x-grid3-row').length;
          return br-ar;
        })[0];
        const grid=checker.closest('.x-grid3') || checker.parentElement;
        const gr=grid.getBoundingClientRect();
        const candidates=[...workspace.querySelectorAll('button,a')].filter(e=>
          visible(e) && String(e.textContent||'').replace(/\s+/g,' ').trim()==='Actions');
        const scored=candidates.map(e=>{const r=e.getBoundingClientRect(); return {e,score:
          Math.abs((r.left+r.width/2)-(gr.left+gr.width/2)) +
          Math.abs(r.bottom-gr.top)*5 + (r.bottom>gr.top+25 ? 100000 : 0)};});
        scored.sort((a,b)=>a.score-b.score);
        return scored[0] ? scored[0].e : null;
    """, section)


def _search_results_overflow(driver, section):
    """Return the toolbar overflow control nearest the Search Results grid."""
    return driver.execute_script(r"""
        const section=arguments[0];
        if(!section) return null;
        const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);
          return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'};
        const grid=section.querySelector('.x-grid3,.x-grid');
        const gr=(grid||section).getBoundingClientRect();
        const controls=[...section.querySelectorAll('button,a,[role=button]')].filter(visible);
        const matches=controls.filter(e=>{
          const text=String(e.innerText||e.textContent||'').replace(/\s+/g,' ').trim();
          const metadata=[e.title,e.getAttribute('aria-label'),e.className,e.id,
            e.parentElement&&e.parentElement.className,
            e.parentElement&&e.parentElement.parentElement&&e.parentElement.parentElement.className]
            .filter(Boolean).join(' ').toLowerCase();
          return text==='»' || text==='>>' || /toolbar.*more|more.*button|overflow/.test(metadata);
        });
        if(!matches.length){
          // Windchill 13 renders the chevron as a background image on an
          // otherwise unlabeled ExtJS button. It is the rightmost compact
          // control on the shortcut toolbar immediately above the grid.
          const blank=controls.filter(e=>{
            const r=e.getBoundingClientRect();
            const text=String(e.innerText||e.textContent||'').trim();
            return !text && r.width<=40 && r.bottom<=gr.top+8 && r.bottom>=gr.top-80;
          });
          blank.sort((a,b)=>b.getBoundingClientRect().right-a.getBoundingClientRect().right);
          if(blank[0]) matches.push(blank[0]);
        }
        matches.sort((a,b)=>{
          const ar=a.getBoundingClientRect(),br=b.getBoundingClientRect();
          return Math.abs(ar.bottom-gr.top)-Math.abs(br.bottom-gr.top);
        });
        return matches[0] || null;
    """, section)


def _open_search_results_actions_menu(driver, section):
    """Open Actions, including when ExtJS moves it under toolbar overflow."""
    actions = _search_results_actions(driver, section)
    if actions is not None:
        _js_click(driver, actions)
        return

    overflow = _search_results_overflow(driver, section)
    if overflow is None:
        raise RuntimeError("Search Results Actions menu and toolbar overflow were not found")
    _js_click(driver, overflow)
    with _method2_wait(
        driver, "actions_toolbar_timeout", "Method 2: opening Actions toolbar"
    ) as timeout:
        deadline = time.time() + timeout
        while time.time() < deadline:
            # In Windchill 13 this expands an additional toolbar row; older
            # versions expose the same control as an overflow menu item.
            actions = _search_results_actions(driver, section)
            if actions is None:
                actions = _visible_menu_item(driver, "Actions")
            if actions is not None:
                _js_click(driver, actions)
                return
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    raise RuntimeError("Actions was not found in the Search Results toolbar overflow")


def _folder_contents_section(driver):
    """Return the visible Folder Contents grid holding Method 3 selections."""
    return driver.execute_script(r"""
      const visible=e=>!!(e&&(e.offsetWidth||e.offsetHeight||e.getClientRects().length));
      const sections=[...document.querySelectorAll('.x-panel,.x-grid3,.x-grid')].filter(section=>{
        if(!visible(section)) return false;
        const text=String(section.innerText||'').replace(/\s+/g,' ');
        return /Folder Contents/i.test(text) && /objects? selected/i.test(text) && section.querySelector('.x-grid3-row,.x-grid-row');
      });
      sections.sort((a,b)=>a.getBoundingClientRect().width*b.getBoundingClientRect().height-b.getBoundingClientRect().width*a.getBoundingClientRect().height);
      return sections[0]||null;
    """)


def _open_new_change_notice(driver, steps=None, section=None, source_label="Search Results"):
    section = section or _search_results_section(driver)
    if section is None:
        raise RuntimeError(f"Loaded {source_label} grid was not found")
    _open_search_results_actions_menu(driver, section)
    new_item = None
    with _method2_wait(
        driver, "new_change_notice_menu_timeout", "Method 2: opening New menu"
    ) as timeout:
        deadline = time.time() + timeout
        while time.time() < deadline and new_item is None:
            new_item = _visible_menu_item(driver, "New")
            if new_item is None:
                time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    if new_item is None:
        raise RuntimeError("Actions -> New menu was not found")
    _expand_menu_item(driver, new_item)
    notice = None
    with _method2_wait(
        driver, "new_change_notice_menu_timeout", "Method 2: locating New Change Notice"
    ) as timeout:
        deadline = time.time() + timeout
        while time.time() < deadline and notice is None:
            notice = _visible_menu_item(driver, "New Change Notice")
            if notice is None:
                time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    if notice is None:
        raise RuntimeError("Actions -> New -> New Change Notice was not found")
    if steps is not None:
        steps.append(f"Opened Actions -> New -> New Change Notice from selected {source_label}")
    old_handles = set(driver.window_handles)
    search_handle = driver.current_window_handle
    _js_click(driver, notice)
    with _method2_wait(
        driver, "new_change_notice_window_timeout", "Method 2: loading New Change Notice"
    ) as timeout:
        deadline = time.time() + timeout
        while time.time() < deadline:
            # Windchill may create a new popup, reuse an existing named popup,
            # or render the wizard in the current tab.  Do not rely only on a
            # newly allocated handle.  Probe every live handle and accept the
            # one that actually contains the CN wizard.
            try:
                handles = list(driver.window_handles)
            except WebDriverException:
                handles = []
            ordered = (
                [handle for handle in handles if handle not in old_handles]
                + [handle for handle in handles if handle in old_handles]
            )
            for handle in reversed(ordered):
                try:
                    driver.switch_to.window(handle)
                    driver.switch_to.default_content()
                    title = driver.title or ""
                    url = driver.current_url or ""
                    if (
                        title == "New Change Notice"
                        or "/changeNotice/create" in url
                        or _visible_text(driver, "Set Context") is not None
                        or _on_set_attributes_page(driver)
                    ):
                        if steps is not None and handle in old_handles:
                            steps.append("Reused an existing Windchill window for New Change Notice")
                        return
                except WebDriverException:
                    continue
            if search_handle in handles:
                try:
                    driver.switch_to.window(search_handle)
                except WebDriverException:
                    pass
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    raise RuntimeError("New Change Notice window did not open from Search Results")


def _on_set_attributes_page(driver):
    """Detect an inherited-context wizard that starts on Set Attributes.

    The inactive wizard header also contains the text ``Set Attributes`` while
    Set Context is active, so text alone is ambiguous.  The inherited-context
    page is identified by its visible Product, Type and Template fields.
    """
    return bool(driver.execute_script(r"""
        const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);
          return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'};
        const texts=[...document.querySelectorAll('label,td,th,span,div')]
          .filter(visible)
          .map(e=>String(e.innerText||e.textContent||'').replace(/\s+/g,' ').trim())
          .filter(Boolean);
        const has=value=>texts.some(text=>value.test(text));
        return has(/^product\s*:/i) && has(/^\*?\s*type\s*:?$/i) &&
          has(/^template\s*:?$/i);
    """))


def _displayed_product(driver):
    return str(driver.execute_script(r"""
        const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);
          return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'};
        const elements=[...document.querySelectorAll('label,td,th,span,div')].filter(visible);
        const label=elements.find(e=>/^product\s*:\s*$/i.test(
          String(e.innerText||e.textContent||'').replace(/\s+/g,' ').trim()));
        if(label){
          const row=label.closest('tr');
          if(row){
            const cells=[...row.querySelectorAll('td,th')];
            const index=cells.findIndex(cell=>cell===label || cell.contains(label));
            for(const cell of cells.slice(index+1)){
              const control=cell.querySelector('input,select,textarea');
              const value=String(control ? control.value : (cell.innerText||cell.textContent||''))
                .replace(/\s+/g,' ').trim();
              if(value && !/^\*?type\s*:/i.test(value)) return value;
            }
          }
          const sibling=label.nextElementSibling;
          const siblingValue=String(sibling && (sibling.value||sibling.innerText||sibling.textContent)||'')
            .replace(/\s+/g,' ').trim();
          if(siblingValue) return siblingValue;
        }
        const candidates=elements
          .map(e=>String(e.innerText||e.textContent||'').replace(/\s+/g,' ').trim())
          .filter(text=>/^product\s*:\s*\S/i.test(text))
          .map(text=>text.replace(/^product\s*:\s*/i,'').trim())
          .filter(value=>value.length<100 &&
            !/\*?type\s*:|template\s*:|change notice/i.test(value));
        return candidates.sort((a,b)=>a.length-b.length)[0]||'';
    """ ) or "").strip()


def _choose_context_from_search_popup(driver, context_select, product_name, steps):
    """Select a context through Windchill's Find Context popup.

    TEST, QA and DEVA do not necessarily list the required product in the
    compact Context dropdown.  The lookup icon beside that dropdown opens a
    separate window where the full context catalogue can be searched.
    """
    search_icon = driver.execute_script(r"""
        const select=arguments[0];
        const visible=e=>{if(!e) return false; const r=e.getBoundingClientRect(),s=getComputedStyle(e);
          return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'};
        const label=[...document.querySelectorAll('label,td,span,div')].find(e=>
          visible(e) && /^\*?\s*context\s*$/i.test(String(e.textContent||'').trim()));
        const roots=[select.parentElement, select.closest('td'), label&&label.parentElement].filter(Boolean);
        for(const root of roots){
          const candidates=[...root.querySelectorAll('a,button,img,input,[onclick]')].filter(visible);
          const match=candidates.find(e=>{
            const text=[e.title,e.alt,e.getAttribute('aria-label'),e.className,e.src]
              .filter(Boolean).join(' ').toLowerCase();
            return /search|find|lookup|picker/.test(text);
          });
          if(match) return match.closest('a,button,[onclick]') || match;
        }
        return null;
    """, context_select)
    if search_icon is None:
        raise RuntimeError("Search icon beside the Change Notice Context dropdown was not found")

    opener_handle = driver.current_window_handle
    old_handles = set(driver.window_handles)
    _js_click(driver, search_icon)
    popup_handle = None
    with _method2_wait(
        driver, "context_popup_open_timeout", "DCN context: opening Find Context"
    ) as timeout:
        deadline = time.time() + timeout
        while time.time() < deadline:
            new_handles = [handle for handle in driver.window_handles if handle not in old_handles]
            if new_handles:
                popup_handle = new_handles[-1]
                driver.switch_to.window(popup_handle)
                break
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    if popup_handle is None:
        raise RuntimeError("Find Context popup did not open")

    context_input = driver.execute_script(r"""
        const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);
          return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'};
        const inputs=[...document.querySelectorAll('input:not([type=hidden]):not([type=button]):not([type=submit])')]
          .filter(visible);
        return inputs.find(e=>/context.*name/i.test([
          e.name,e.id,e.title,e.getAttribute('aria-label')].filter(Boolean).join(' '))) || inputs[0] || null;
    """)
    if context_input is None:
        raise RuntimeError("Context Name field was not found in Find Context")
    context_input.clear()
    context_input.send_keys(product_name)

    search_button = _visible_text(driver, "Search")
    if search_button is None:
        raise RuntimeError("Search button was not found in Find Context")
    _js_click(driver, search_button)

    selected = False
    with _method2_wait(
        driver, "context_search_results_timeout", f"DCN context: searching {product_name}"
    ) as timeout:
        deadline = time.time() + timeout
        while time.time() < deadline and not selected:
            selected = bool(driver.execute_script(r"""
            const normalize=value=>String(value||'').toLowerCase().replace(/[^a-z0-9]+/g,'');
            const wanted=normalize(arguments[0]);
            const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);
              return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'};
            const rows=[...document.querySelectorAll('tr,.x-grid3-row,.x-grid-row')].filter(visible);
            const row=rows.find(e=>{
              const values=[...e.querySelectorAll('td,.x-grid3-cell-inner,.x-grid-cell-inner,a,span')]
                .map(cell=>normalize(cell.textContent));
              return values.includes(wanted) && !values.some(value=>value.startsWith('xdonotuse'));
            });
            if(!row) return false;
            const control=row.querySelector('input[type=radio],input[type=checkbox],.x-grid3-row-checker,.x-grid-row-checker');
            (control || row).click();
            return true;
            """, product_name))
            if not selected:
                time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    if not selected:
        raise RuntimeError(f"Context '{product_name}' was not found in Find Context")

    # The legacy picker renders the footer control differently between
    # Windchill/Edge builds (input, button, anchor, or an ExtJS wrapper). A
    # generic text search can return the containing TD/SPAN; clicking that
    # node does nothing and prevents the Set Context page's Next action from
    # ever being reached. Resolve only a real enabled control here.
    ok_button = driver.execute_script(r"""
        const visible=e=>{if(!e) return false; const r=e.getBoundingClientRect(),s=getComputedStyle(e);
          return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'};
        const text=e=>String(e.value||e.innerText||e.textContent||e.title||e.getAttribute('aria-label')||'')
          .replace(/\s+/g,' ').trim().toLowerCase();
        const controls=[...document.querySelectorAll(
          'input[type=button],input[type=submit],button,a,[role=button],[onclick]'
        )].filter(e=>visible(e) && !e.disabled && e.getAttribute('aria-disabled')!=='true');
        const exact=controls.find(e=>text(e)==='ok');
        if(exact) return exact;
        const label=[...document.querySelectorAll('span,div,td')]
          .find(e=>visible(e) && text(e)==='ok');
        return label && label.closest('button,a,[role=button],[onclick]');
    """)
    if ok_button is None:
        raise RuntimeError("OK button was not found in Find Context")
    _js_click(driver, ok_button)
    popup_closed = False
    with _method2_wait(
        driver, "context_popup_close_timeout", "DCN context: applying selected context"
    ) as timeout:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if popup_handle not in driver.window_handles:
                driver.switch_to.window(opener_handle)
                popup_closed = True
                break
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    if not popup_closed:
        driver.switch_to.window(opener_handle)
        raise RuntimeError("Find Context popup did not close after selecting a context")
    steps.append(f"Selected Change Notice context '{product_name}' through Find Context search")


def _choose_context_and_next(driver, product_name, steps):
    # QA can inherit the product from selected Advanced Search rows and skip
    # the Set Context page.  The visible SELECTs on Set Attributes are the
    # Type/Template fields and must not be mistaken for a context selector.
    if _on_set_attributes_page(driver):
        displayed_product = _displayed_product(driver)
        # ExtJS renders the Product label before its value. A blank value is
        # a loading state, not proof that Windchill inherited the wrong
        # context; continue into the timed poll below.
        if displayed_product:
            if _normalise_context(displayed_product) != _normalise_context(product_name):
                raise InheritedContextMismatch(
                    f"Change Notice inherited context '{displayed_product}' instead of "
                    f"the approved context '{product_name}'"
                )
            steps.append(
                f"Change Notice inherited context '{product_name}' from Search Results"
            )
            return

    selects = []
    attributes_seen = False
    with _method2_wait(
        driver, "context_page_timeout", "DCN context: loading Set Context"
    ) as timeout:
        deadline = time.time() + timeout
        while time.time() < deadline and not selects:
            if _on_set_attributes_page(driver):
                attributes_seen = True
                displayed_product = _displayed_product(driver)
                if not displayed_product:
                    time.sleep(tracker_timing("windchill_automation", "poll_interval"))
                    continue
                if _normalise_context(displayed_product) != _normalise_context(product_name):
                    raise InheritedContextMismatch(
                        f"Change Notice inherited context '{displayed_product}' instead of "
                        f"the approved context '{product_name}'"
                    )
                steps.append(
                    f"Change Notice inherited context '{product_name}' from Search Results"
                )
                return
        # Do not call WebElement.is_displayed() here.  Selenium 4.49's
        # visibility atom constructs ``new Map()`` in the page realm, while
        # legacy Windchill/ExtJS replaces the global Map constructor with an
        # incompatible object.  On current Edge that crashes with
        # ``computedStyleCache.set is not a function`` before DCN creation.
            selects = driver.execute_script(r"""
                return [...document.querySelectorAll('select')].filter(element => {
                  const rect=element.getBoundingClientRect();
                  const style=window.getComputedStyle(element);
                  return rect.width>0 && rect.height>0 &&
                    style.display!=='none' && style.visibility!=='hidden';
                });
            """) or []
            if not selects:
                time.sleep(tracker_timing("windchill_automation", "poll_interval"))
    if not selects:
        if attributes_seen:
            raise RuntimeError(
                "Change Notice Product value did not finish loading on Set Attributes"
            )
        raise RuntimeError("Change Notice Context selector was not found")
    context = selects[0]
    context_state = driver.execute_script(r"""
        const select=arguments[0], wanted=String(arguments[1]||'').trim().toLowerCase();
        const option=[...select.options].find(o =>
          String(o.textContent||'').trim().toLowerCase()===wanted ||
          String(o.value||'').trim().toLowerCase()===wanted);
        if(!option){
          const pageText=String(document.body && document.body.innerText || '')
            .replace(/\s+/g,' ').trim().toLowerCase();
          const normalizeContext=value=>String(value||'').trim().toLowerCase()
            .replace(/\\/g,'/').replace(/\/(?:parts|folders?)\/?$/,'');
          const productText=[...document.querySelectorAll('td,div,span')]
            .map(element=>String(element.innerText||'').replace(/\s+/g,' ').trim())
            .filter(text=>/^product\s*:/i.test(text))
            .sort((a,b)=>a.length-b.length)[0]||'';
          const displayedProduct=productText.replace(/^product\s*:\s*/i,'').trim();
          const inherited=pageText.includes('set attributes') &&
            ((displayedProduct && normalizeContext(displayedProduct)===normalizeContext(wanted)) ||
             pageText.includes('product: '+wanted) || pageText.includes('product : '+wanted));
          return inherited ? 'inherited' : 'missing';
        }
        select.value=option.value;
        select.dispatchEvent(new Event('change',{bubbles:true}));
        return 'selected';
    """, context, product_name)
    if context_state == "inherited":
        steps.append(
            f"Change Notice inherited context '{product_name}' from Search Results"
        )
        return
    if context_state != "selected":
        _choose_context_from_search_popup(driver, context, product_name, steps)
    next_button = _visible_text(driver, "Next")
    if next_button is None:
        raise RuntimeError("Next button was not found on Set Context")
    _js_click(driver, next_button)
    time.sleep(tracker_timing("windchill_automation", "wizard_transition_wait"))
    steps.append(f"Selected Change Notice context '{product_name}' from Search Results")


def _prepare_search_result_task(
    driver, released, in_work, cad_numbers, steps, *, paste_affected=False,
    np_stage=False, release_target="",
):
    """Edit the generated DCT without re-adding pre-populated Affected rows."""
    from Windchill_automation.module import wc_change_task as task

    next_button = _wait_for_enabled_wizard_button(driver, "Next", timeout=15)
    if next_button is None:
        raise RuntimeError("Could not advance to Define Implementation Plan")
    _js_click(driver, next_button)
    _wizard_wait(driver, "Implementation Plan")
    _wait_for_implementation_plan(driver)
    edit_controls = _wait_for_dct_edit_controls(driver)
    if not edit_controls:
        raise RuntimeError("The generated DCT pencil/edit icon was not found")
    outer_handle = driver.current_window_handle
    old_handles = set(driver.window_handles)
    _js_click(driver, edit_controls[-1])
    _wizard_wait(driver, "Change Task editor")
    new_handles = [handle for handle in driver.window_handles if handle not in old_handles]
    if new_handles:
        driver.switch_to.window(new_handles[-1])
    else:
        _switch_to_dct_editor_frame(driver)

    task._require_task_wizard(driver)
    task._open_step(driver, "Participant List")
    participants = task.select_one_user_per_role(driver, steps)
    task._open_step(driver, "Select Affected/Resulting Objects")
    released_numbers = [str(part.get("number") or "").strip() for part in released]
    in_work_numbers = [str(part.get("number") or "").strip() for part in in_work]
    prepopulated_numbers = released_numbers + in_work_numbers
    if paste_affected:
        task.paste_affected_from_clipboard(driver, prepopulated_numbers, steps)
        missing = []
    else:
        affected = task._section_containing(driver, "Affected Objects")
        missing = [number for number in prepopulated_numbers if task._row_for_number(affected, number, required=False) is None]
    if missing and not paste_affected:
        # Some Windchill contexts display Set Context even for selected Search
        # Results, then create an empty DCT. The clipboard captured before CN
        # creation is the authoritative bulk fallback; never add by number.
        task.paste_affected_from_clipboard(driver, prepopulated_numbers, steps)
        missing = []
    if missing:
        raise RuntimeError("Search object(s) missing from Affected Objects: " + ", ".join(missing))
    if np_stage:
        moved = task.route_method2_in_work_objects(
            driver, released_numbers, steps, all_objects_in_work=True,
        )
        revised = []
        steps.append(
            "Stage NP routed released objects directly to Resulting Objects; "
            "no part revision was performed"
        )
    else:
        moved = task.route_method2_in_work_objects(
            driver, in_work_numbers, steps, all_objects_in_work=not released_numbers,
        )
        revised = task.route_method2_released_objects(
            driver, released_numbers, steps,
        )
    if release_target:
        task.set_release_targets_for_numbers(
            driver, released_numbers + in_work_numbers, release_target, steps,
        )
    if cad_numbers:
        steps.append(f"Deferred {len(cad_numbers)} CAD document(s); Resulting Objects unchanged")
    steps.append("Resulting Objects ready; proceeding with Release Target validation")
    _finish_dct_and_return(driver, outer_handle, steps, method_label="Method 2 DCT")
    return {
        "participants": participants,
        "objects": [
            {"number": number, "state": part.get("state", ""), "action": (
                "moved from affected to resulting" if np_stage or part in in_work
                else "revised to resulting" if part in released
                else "unsupported"
            )}
            for part in released + in_work
            for number in [str(part.get("number") or "").strip()]
        ],
        "cad_resulting": [],
        "revised": revised,
        "moved_to_resulting": moved,
        "prepopulated_affected": prepopulated_numbers,
        "steps": steps,
    }


def create_change_notice_from_search_results(
    driver, product_name, cn_name, cn_description, parts, steps, *, cad_numbers=None,
    dcn_fields=None, hold_before_submit=False, np_stage=False,
    selection_source="advanced_search",
):
    """Create a DCN using all supported search rows as pre-populated Affected Objects."""
    released, in_work, unsupported = split_parts(parts)
    if np_stage:
        # The QA NP workflow is deliberately released-only. In-Work objects
        # are ignored upstream and are never copied into this DCT.
        in_work = []
    if unsupported:
        labels = ", ".join(str(part.get("number") or "?") for part in unsupported)
        return {"success": False, "message": f"Unsupported lifecycle objects: {labels}", "steps": steps}
    try:
        all_in_work = not released
        selected_parts = released + in_work
        numbers = [str(part.get("number") or "").strip() for part in selected_parts]
        folder_section = None
        if selection_source == "context_folder":
            folder_section = _folder_contents_section(driver)
            if folder_section is None:
                raise RuntimeError("Selected Method 3 Folder Contents grid was not found")
            steps.append("Reused the selected Method 3 Folder Contents rows; Advanced Search was skipped")
        else:
            submit_generate_advanced_search(driver, numbers, steps, released_only=False)
            if all_in_work:
                steps.append("No released parts found; searched the In-Work list for Method 2")
            else:
                steps.append("Searched all lifecycle states so every Method 2 part starts in Affected Objects")
            selected_count = _select_search_result_parts(driver, selected_parts)
            steps.append(
                f"Selected {selected_count} approved Advanced Search row(s); "
                "older duplicate revisions were left unselected"
            )
            _copy_selected_search_results(driver, steps)
        search_handle = driver.current_window_handle
        _open_new_change_notice(
            driver, steps, section=folder_section,
            source_label="Folder Contents" if folder_section is not None else "Search Results",
        )
        paste_affected = False
        try:
            _choose_context_and_next(driver, product_name, steps)
        except InheritedContextMismatch as mismatch:
            if selection_source == "context_folder":
                raise RuntimeError(f"{mismatch}; Method 3 preserved selection cannot be reopened safely")
            steps.append(f"{mismatch}; reopening with the approved context")
            _close_wrong_context_wizard(driver, search_handle)
            _clear_search_result_selection(driver)
            _open_new_change_notice(driver, steps)
            _choose_context_and_next(driver, product_name, steps)
            paste_affected = True
        fields = validate_dcn_fields(dcn_fields)
        _apply_dcn_fields(driver, fields, steps)
        _fill_form_fields(driver, cn_name, cn_description, steps)
        task_result = _prepare_search_result_task(
            driver, released, in_work, cad_numbers or [], steps,
            paste_affected=paste_affected, np_stage=np_stage,
            release_target=fields.get("release_target", ""),
        )
        if hold_before_submit:
            steps.append(
                "Validation hold reached: DCT prepared and verified; outer Change Notice was not submitted"
            )
            return {
                "success": True,
                "held_before_submit": True,
                "message": "DCT prepared and verified; Change Notice not submitted",
                "cn_number": "",
                "cn_url": driver.current_url,
                "latest_dcns": [],
                "added": len(numbers),
                "change_task": task_result,
                "steps": steps,
            }
        cn_number, cn_url, completed_at = _submit_form(driver, steps)
        preferred, latest = wait_for_created_dcn(
            driver, product_name, completed_at=completed_at,
            expected_name=cn_name, steps=steps,
        )
        return {
            "success": True,
            "cn_number": preferred["number"],
            "cn_url": preferred.get("url") or cn_url,
            "latest_dcns": latest,
            "added": len(numbers),
            "change_task": task_result,
            "steps": steps,
        }
    except Exception as exc:
        message = str(exc).split("Stacktrace:", 1)[0].strip()
        steps.append(f"Error: {message}")
        return {"success": False, "message": message, "steps": steps}
