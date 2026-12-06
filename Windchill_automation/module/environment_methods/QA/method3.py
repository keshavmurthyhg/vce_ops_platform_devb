"""QA Method 3: randomly sample released WTParts from a product folder."""
from __future__ import annotations

import random
import re
import time
import os

from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import Select

from Windchill_automation.module.wc_search import navigate_to_product
from windchill_monitoring.module.cadadmin_checkout_scraper import (
    _configure_download_directory, _snapshot_downloads, _wait_for_new_xlsx,
)
from common.tracker_timing_preferences import tracker_timing
from Windchill_automation.module.dropdown_config import (
    method3_category_rule, method3_lifecycle_states,
)

ENVIRONMENT = "QA"
ALLOWED_STATES = set(method3_lifecycle_states())
MAX_OBJECTS = 200


def collect_random_released_parts(driver, product, state, count, steps=None, rng=None,
                                  category="All part categories"):
    """Collect a random sample from QA Folder Contents after native filtering."""
    steps = steps if steps is not None else []
    product, state, count = str(product or "").strip(), str(state or "").strip(), int(count)
    if not product:
        raise ValueError("Product is required")
    if state not in ALLOWED_STATES:
        raise ValueError("State must be a configured Method 3 lifecycle state")
    rule = method3_category_rule(category)
    if not rule:
        raise ValueError("Part category must be configured in windchill_dropdowns.xlsx")
    if count < 1 or count > MAX_OBJECTS:
        raise ValueError(f"Number of objects must be between 1 and {MAX_OBJECTS}")
    navigate_to_product(driver, product, steps)
    _select_folder_contents_type(driver, "Parts")
    steps.append("Folder Contents type filtered to Parts")
    _search_folder_table(driver, state)
    steps.append(f"Folder Contents table filtered by state: {state}")
    export_path = _export_folder_contents_xlsx(driver, steps)
    candidates = _collect_filtered_rows(driver, state, steps)
    candidates = [row for row in candidates if _matches_category(row, rule)]
    steps.append(f"Icon/category refinement retained {len(candidates)} {category} Part(s)")
    if len(candidates) < count:
        raise RuntimeError(
            f"Only {len(candidates)} unique {state} part(s) were available in {product}; {count} were requested"
        )
    selected = (rng or random.SystemRandom()).sample(candidates, count)
    _select_folder_rows(driver, selected)
    steps.append(f"Randomly selected {len(selected)} of {len(candidates)} eligible part(s) from {product}")
    steps.append(f"Kept {len(selected)} Folder Contents row(s) selected while awaiting approval")
    return {
        "selected": selected, "available_count": len(candidates),
        "export_path": export_path, "export_name": os.path.basename(export_path),
    }


def _export_folder_contents_xlsx(driver, steps, timeout=None):
    """Export the active Folder Contents table without navigating away."""
    timeout = timeout or tracker_timing("windchill_method3", "folder_export_timeout")
    _configure_download_directory(driver)
    before = _snapshot_downloads()
    expression = r"""(function(){
      if(!window.Ext||!Ext.ComponentMgr||!window.PTC||!PTC.util) return false;
      let exportUrl=null, actionsMenu=null, exportMenu=null;
      const original=PTC.util.openWindow;
      PTC.util.openWindow=function(url){
        if(String(url).includes('/ptc1/object/exportTable?')){exportUrl=url;return null;}
        return original.apply(this,arguments);
      };
      try{
        Ext.ComponentMgr.all.each(function(button){
          if(exportUrl||button.text!=='Actions'||!button.menu||!button.el) return;
          let panel=button.el.dom.closest('.x-panel');
          while(panel&&!/Folder Contents/i.test(String(panel.innerText||''))) panel=panel.parentElement&&panel.parentElement.closest('.x-panel');
          if(!panel) return;
          actionsMenu=button.menu; button.showMenu();
          button.menu.items.each(function(parent){
            if(parent.text!=='Export List to File'||!parent.menu||parent.disabled) return;
            exportMenu=parent.menu; parent.menu.show(parent.el,'tl-tr?');
            parent.menu.items.each(function(item){
              if(exportUrl||item.text!=='Export List to XLSX'||item.disabled) return;
              if(typeof item.handler==='function') item.handler.call(item.scope||item,item,new Ext.EventObjectImpl());
            });
          });
        });
      }finally{
        try{if(exportMenu)exportMenu.hide();}catch(e){}
        try{if(actionsMenu)actionsMenu.hide();}catch(e){}
        PTC.util.openWindow=original;
      }
      return exportUrl?!!window.open(exportUrl,'_blank'):false;
    })()"""
    result = driver.execute_cdp_cmd("Runtime.evaluate", {
        "expression": expression, "userGesture": True, "returnByValue": True,
    })
    if not bool(((result or {}).get("result") or {}).get("value")):
        raise RuntimeError("Folder Contents Actions > Export List to XLSX was not available")
    path = _wait_for_new_xlsx(before, timeout=timeout)
    if not path:
        raise RuntimeError(f"Folder Contents XLSX export did not finish within {timeout} seconds")
    steps.append(f"Folder Contents exported before random selection: {os.path.basename(path)}")
    return path


def _select_folder_rows(driver, parts):
    """Select the sampled rows through ExtJS checkboxes and preserve that state."""
    targets = {str(part.get("number") or "").strip().casefold() for part in parts}
    selected = set()
    driver.execute_script(r"""
      const grids=[...document.querySelectorAll('.x-grid3-scroller,[role=grid]')]
        .filter(e=>e.scrollHeight>e.clientHeight);
      if(grids.length) grids.reduce((a,b)=>b.scrollHeight>a.scrollHeight?b:a).scrollTop=0;
    """)
    for _ in range(600):
        matches = driver.execute_script(r"""
          const wanted=new Set(arguments[0]), norm=v=>String(v||'').replace(/\s+/g,' ').trim().toLowerCase();
          const visible=e=>!!(e&&(e.offsetWidth||e.offsetHeight||e.getClientRects().length));
          const output=[];
          for(const row of document.querySelectorAll('.x-grid3-row,.x-grid-row,tr')){
            if(!visible(row)) continue;
            const cells=[...row.querySelectorAll('.x-grid3-cell-inner,.x-grid-cell-inner,td')].map(c=>norm(c.innerText));
            const number=cells.find(value=>wanted.has(value));
            if(!number) continue;
            output.push({number,checker:row.querySelector('.x-grid3-row-checker,.x-grid-row-checker,input[type=checkbox]'),already:/x-grid3-row-selected|x-grid-row-selected/.test(row.className)});
          }
          return output;
        """, list(targets)) or []
        for match in matches:
            number = str(match.get("number") or "").casefold()
            checker = match.get("checker")
            if number in selected or checker is None:
                continue
            if not match.get("already"):
                checker.click()
            selected.add(number)
        if selected == targets:
            return
        moved = driver.execute_script(r"""
          const grids=[...document.querySelectorAll('.x-grid3-scroller,[role=grid]')]
            .filter(e=>e.scrollHeight>e.clientHeight);
          if(!grids.length) return false;
          const grid=grids.reduce((a,b)=>b.scrollHeight>a.scrollHeight?b:a), before=grid.scrollTop;
          grid.scrollTop=Math.min(before+Math.max(200,grid.clientHeight*.7),grid.scrollHeight-grid.clientHeight);
          grid.dispatchEvent(new Event('scroll',{bubbles:true})); return grid.scrollTop>before;
        """)
        if not moved:
            break
        time.sleep(tracker_timing("windchill_method3", "poll_interval"))
    missing = sorted(targets - selected)
    raise RuntimeError(f"Could not keep all sampled Folder Contents rows selected: {', '.join(missing[:10])}")


def _select_folder_contents_type(driver, label):
    deadline = time.time() + tracker_timing("windchill_method3", "folder_control_timeout")
    while time.time() < deadline:
        for element in driver.find_elements(By.TAG_NAME, "select"):
            options = [str(option.text or "").strip() for option in element.find_elements(By.TAG_NAME, "option")]
            if label in options:
                Select(element).select_by_visible_text(label)
                time.sleep(tracker_timing("windchill_method3", "poll_interval"))
                return
        time.sleep(tracker_timing("windchill_method3", "poll_interval"))
    raise RuntimeError("Folder Contents type dropdown with Parts was not found")


def _search_folder_table(driver, state):
    deadline = time.time() + tracker_timing("windchill_method3", "folder_control_timeout")
    while time.time() < deadline:
        field = driver.execute_script(r"""
          const visible=e=>!!(e&&(e.offsetWidth||e.offsetHeight||e.getClientRects().length));
          return [...document.querySelectorAll('input')].find(input=>{
            const hint=String(input.placeholder||input.title||input.getAttribute('aria-label')||'').toLowerCase();
            return visible(input)&&hint.includes('search in table');
          })||null;
        """)
        if field is not None:
            field.clear(); field.send_keys(state); field.send_keys(Keys.ENTER)
            time.sleep(tracker_timing("windchill_method3", "folder_filter_settle_wait"))
            return
        time.sleep(tracker_timing("windchill_method3", "poll_interval"))
    raise RuntimeError("Folder Contents Search in table field was not found")


def _collect_filtered_rows(driver, state, steps):
    collected, stagnant = {}, 0
    for _ in range(300):
        rows = driver.execute_script(r"""
          const wanted=String(arguments[0]||'').replace(/\s+/g,' ').trim().toLowerCase();
          const norm=v=>String(v||'').replace(/\s+/g,' ').trim();
          const visible=e=>!!(e&&(e.offsetWidth||e.offsetHeight||e.getClientRects().length));
          const output=[];
          for(const row of document.querySelectorAll('.x-grid3-row,tr')){
            if(!visible(row)) continue;
            const cells=[...row.querySelectorAll('.x-grid3-cell-inner,td')].map(cell=>norm(cell.innerText));
            if(!cells.some(value=>value.toLowerCase()===wanted)) continue;
            const link=[...row.querySelectorAll('a[href]')].find(a=>/\d/.test(norm(a.innerText)));
            const number=link?norm(link.innerText):cells.find(value=>/^(?=.*\d)[A-Za-z0-9][A-Za-z0-9-]*$/.test(value));
            if(!number) continue;
            const version=cells.find(value=>/^\d+[A-Za-z]?(?:\.\d+)?(?:\s*\([^)]*\))?$/.test(value))||'';
            const icons=[...row.querySelectorAll('img,[class*=icon],[class*=Icon]')].map(icon=>
              norm([icon.title,icon.alt,icon.getAttribute('aria-label'),icon.className,icon.src].filter(Boolean).join(' '))
            ).join(' ');
            output.push({number,version,state:cells.find(v=>v.toLowerCase()===wanted)||arguments[0],url:link?link.href:'',icon_text:icons});
          }
          return output;
        """, state) or []
        before = len(collected)
        for row in rows:
            number = str(row.get("number") or "").strip()
            if number:
                collected.setdefault(number.casefold(), {**row, "number": number})
        moved = driver.execute_script(r"""
          const visible=e=>!!(e&&(e.offsetWidth||e.offsetHeight||e.getClientRects().length));
          const grids=[...document.querySelectorAll('.x-grid3-scroller,[role=grid]')].filter(e=>visible(e)&&e.scrollHeight>e.clientHeight);
          if(!grids.length) return false;
          const grid=grids.reduce((a,b)=>b.scrollHeight>a.scrollHeight?b:a), before=grid.scrollTop;
          grid.scrollTop=Math.min(grid.scrollTop+Math.max(250,grid.clientHeight*.8),grid.scrollHeight-grid.clientHeight);
          grid.dispatchEvent(new Event('scroll',{bubbles:true})); return grid.scrollTop>before;
        """)
        stagnant = stagnant + 1 if len(collected) == before and not moved else 0
        if stagnant >= 3:
            break
        time.sleep(tracker_timing("windchill_method3", "poll_interval"))
    result = [row for row in collected.values() if _normalise_state(row.get("state")) == _normalise_state(state)]
    steps.append(f"Collected {len(result)} unique filtered Parts rows from Folder Contents")
    return result


def _normalise_state(value):
    return re.sub(r"[^a-z]", "", str(value or "").casefold())


def _matches_category(row, rule):
    """Match the Windchill icon/tooltip plus a visible Design or Service view."""
    if str(rule.get("category") or "").casefold() == "all part categories":
        return True
    evidence = " ".join(str(row.get(key) or "") for key in ("category", "icon_text"))
    evidence = re.sub(r"[^a-z0-9]+", " ", evidence.casefold()).strip()
    tokens = [token.strip() for token in str(rule.get("icon_tokens") or "").casefold().split("|") if token.strip()]
    icon_match = any(re.sub(r"[^a-z0-9]+", " ", token).strip() in evidence for token in tokens)
    version = str(row.get("version") or "")
    expected_view = str(rule.get("version_view") or "").strip()
    view_match = not expected_view or "(" not in version or f"({expected_view.casefold()})" in version.casefold()
    return icon_match and view_match


__all__ = ["ALLOWED_STATES", "ENVIRONMENT", "MAX_OBJECTS", "collect_random_released_parts"]
