"""Submit one comma-space-separated, WTPart-only Windchill Advanced Search."""
import time
from selenium.webdriver.common.by import By
from selenium.common.exceptions import NoAlertPresentException, UnexpectedAlertPresentException
from Windchill_automation.module import wc_driver as _wcd
from Windchill_automation.module.wc_search import _js_click
from common.tracker_timing_preferences import tracker_timing
from common.utils.wait_timer_banner import clear_wait_timer, show_wait_timer, wait_with_timer


def _format_batch_query(part_numbers):
    """Format Windchill's multi-value keyword expression."""
    return ", ".join(str(number).strip() for number in part_numbers if str(number).strip())


def _switch_to_primary_windchill_window(driver):
    """Avoid running a new search inside a stale CN/DCT popup window."""
    current = driver.current_window_handle
    candidates = []
    for handle in driver.window_handles:
        try:
            driver.switch_to.window(handle)
            title = str(driver.title or "").casefold()
            url = str(driver.current_url or "").casefold()
            score = 0
            if "search results" in title:
                score += 4
            if "/app/" in url or "#ptc1/homepage" in url:
                score += 3
            if "new change notice" in title or "changenotice/create" in url:
                score -= 10
            candidates.append((score, handle))
        except Exception:
            continue
    usable = [item for item in candidates if item[0] >= 0]
    driver.switch_to.window(max(usable, default=(0, current))[1])


def _wait_for_element(driver, script, *args, timeout=None, label="Windchill control"):
    timeout = timeout or tracker_timing("windchill_automation", "navigator_timeout")
    deadline = time.time() + timeout
    show_wait_timer(driver, timeout, label)
    try:
        while time.time() < deadline:
            element = driver.execute_script(script, *args)
            if element is not None:
                return element
            time.sleep(tracker_timing("windchill_automation", "poll_interval"))
        return None
    finally:
        clear_wait_timer(driver)


def _open_advanced_search(driver):
    """Open Search -> Advanced Search from Windchill's left drawer."""
    drawer_is_open = driver.execute_script(r"""
        const tab=document.getElementById('object_search_navigation__advancedNavigation');
        if(!tab) return false;
        const r=tab.getBoundingClientRect(),s=getComputedStyle(tab);
        return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden';
    """)
    if not drawer_is_open:
        drawer = _wait_for_element(
            driver, "return document.getElementById('object_search_navigation_nav');"
        )
        if drawer is None:
            raise RuntimeError("Windchill vertical Search drawer control was not found")

        # The Edge 155 Selenium visibility atom is unreliable on Windchill's
        # rotated vertical link, but a native element click works correctly.
        try:
            drawer.click()
        except Exception:
            _js_click(driver, drawer)

    advanced = _wait_for_element(
        driver,
        r"""
        const e=document.getElementById('object_search_navigation__advancedNavigation');
        if(!e) return null;
        const r=e.getBoundingClientRect(),s=getComputedStyle(e);
        return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden' ? e : null;
        """,
    )
    if advanced is None:
        raise RuntimeError("Advanced Search was not found in the left Search drawer")

    # Activating the tab through its owning ExtJS TabPanel is the supported
    # Windchill path. JS click() removes the lazy tab before rendering it,
    # while Selenium's Edge atom reports its inner anchor as non-interactable.
    activated = driver.execute_script(r"""
        const panel=window.Ext && Ext.getCmp('object_search_navigation');
        const tab=window.Ext && Ext.getCmp('advancedNavigation');
        if(!panel || !tab) return false;
        panel.setActiveTab(tab);
        return panel.activeTab && panel.activeTab.id === 'advancedNavigation';
    """)
    if not activated:
        raise RuntimeError("Windchill could not activate the Advanced Search tab")

    # An attached debug session may already be showing results from an earlier
    # run. Re-enter the Advanced Search form instead of waiting for a keyword
    # field that is not present on the results view.
    has_keyword = driver.execute_script(
        "return !!document.getElementById('keywordkeywordField_SearchTextBox')"
    )
    if not has_keyword:
        restart = driver.execute_script(
            "const box=document.getElementById('startNewSearchLink') || "
            "document.getElementById('editSearchCriteriaLink');"
            "return box && (box.querySelector('a') || box)"
        )
        if restart is not None:
            try:
                restart.click()
            except Exception:
                _js_click(driver, restart)

    root = _wait_for_element(driver, r"""
        const byId=document.getElementById('advancedNavigation-contentDiv');
        const keyword=document.getElementById('keywordkeywordField_SearchTextBox');
        if(!byId || !keyword) return null;
        const r=keyword.getBoundingClientRect(),s=getComputedStyle(keyword);
        return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden' ? byId : null;
    """, timeout=tracker_timing("windchill_automation", "advanced_form_timeout"),
        label="Advanced Search form")
    if root is None:
        raise RuntimeError("Windchill Advanced Search form did not load")
    return root


def _advanced_keyword_field(driver, root):
    fields = driver.find_elements(By.ID, "keywordkeywordField_SearchTextBox")
    if fields:
        return fields[0]
    return driver.execute_script(r"""
        const root=arguments[0];
        const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);
          return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'};
        const explicit=root.querySelector(
          'input[id*="keyword" i],input[name*="keyword" i],textarea[id*="keyword" i],textarea[name*="keyword" i]');
        if(explicit && visible(explicit)) return explicit;
        const labels=[...root.querySelectorAll('label,span,div,td')].filter(e =>
          /^Keyword:?$/i.test(String(e.textContent||'').trim()));
        for(const label of labels){
          const row=label.closest('tr,.x-form-item,.x-form-element,div') || label.parentElement;
          const field=row && row.querySelector('input[type="text"],textarea');
          if(field && visible(field)) return field;
          const next=label.nextElementSibling && label.nextElementSibling.querySelector
            ? label.nextElementSibling.querySelector('input[type="text"],textarea') : null;
          if(next && visible(next)) return next;
        }
        return null;
    """, root)


def _type_checkbox(driver, root, type_name):
    verified_ids = {
        "Part": "wt.part.WTPart",
        "VolvoPart": "WCTYPE|wt.part.WTPart|com.irco.www.VolvoPart",
    }
    fields = driver.find_elements(By.ID, verified_ids[type_name])
    if fields:
        return fields[0]
    return driver.execute_script(r"""
        const root=arguments[0], wanted=arguments[1];
        const exact=e=>String(e.textContent||'').trim()===wanted;
        for(const text of [...root.querySelectorAll('label,span,div,td')].filter(exact)){
          if(text.tagName==='LABEL'){
            const own=text.querySelector('input[type="checkbox"]');
            if(own) return own;
            if(text.htmlFor){const linked=document.getElementById(text.htmlFor);if(linked)return linked;}
          }
          let node=text;
          for(let depth=0;node&&node!==root&&depth<4;depth++,node=node.parentElement){
            const boxes=[...node.querySelectorAll('input[type="checkbox"]')];
            if(boxes.length===1) return boxes[0];
          }
          const preceding=text.parentElement && text.parentElement.querySelector('input[type="checkbox"]');
          if(preceding) return preceding;
        }
        return null;
    """, root, type_name)


def _all_types_checkbox(driver, root):
    """Return Windchill's root type checkbox when the tree defaults to All Types."""
    try:
        return driver.execute_script(r"""
            const root=arguments[0];
            const exact=e=>/^All Types$/i.test(String(e.textContent||'').replace(/\s+/g,' ').trim());
            for(const text of [...root.querySelectorAll('label,span,div,td')].filter(exact)){
              if(text.tagName==='LABEL'){
                const own=text.querySelector('input[type="checkbox"]');
                if(own) return own;
                if(text.htmlFor){const linked=document.getElementById(text.htmlFor);if(linked)return linked;}
              }
              let node=text;
              for(let depth=0;node&&node!==root&&depth<5;depth++,node=node.parentElement){
                const boxes=[...node.querySelectorAll('input[type="checkbox"]')];
                if(boxes.length===1) return boxes[0];
              }
            }
            return null;
        """, root)
    except Exception:
        # Keeps the selector compatible with minimal/non-DOM test drivers;
        # real Windchill sessions use the explicit All Types control above.
        return None


def _select_advanced_search_types(driver, root):
    wanted = {
        type_name: _type_checkbox(driver, root, type_name)
        for type_name in ("VolvoPart", "Part")
    }
    for type_name, checkbox in wanted.items():
        if checkbox is None:
            raise RuntimeError(f"Advanced Search Type '{type_name}' was not found")

    # Windchill opens Advanced Search with the tree root selected. Merely
    # clicking Part/VolvoPart while that root remains checked still submits
    # Type=All Types. Clear the root first, then select exactly the two types.
    try:
        all_types = driver.execute_script(
            "return document.getElementById('wt.fc.Persistable');"
        )
    except Exception:
        all_types = None
    all_types = all_types or _all_types_checkbox(driver, root)
    if all_types is not None and all_types.is_selected():
        _js_click(driver, all_types)
    if all_types is not None and all_types.is_selected():
        raise RuntimeError("Advanced Search Type 'All Types' could not be cleared")
    # Clear every other favorite type. This is scoped to Windchill's type
    # picker so Context and unrelated form checkboxes are never disturbed.
    try:
        selected = driver.execute_script(r"""
            const picker=document.getElementById('typePickerItems');
            return picker ? [...picker.querySelectorAll('input[type="checkbox"]:checked')] : [];
        """) or []
    except Exception:
        selected = []
    for checkbox in selected:
        if checkbox not in wanted.values():
            _js_click(driver, checkbox)

    for type_name, checkbox in wanted.items():
        if not checkbox.is_selected():
            _js_click(driver, checkbox)
        if not checkbox.is_selected():
            raise RuntimeError(f"Advanced Search Type '{type_name}' could not be selected")

    if all_types is not None and all_types.is_selected():
        raise RuntimeError("Advanced Search reverted to All Types after selecting Part and VolvoPart")

    try:
        extra_selected = driver.execute_script(r"""
            const picker=document.getElementById('typePickerItems');
            const wanted=new Set(['wt.part.WTPart','WCTYPE|wt.part.WTPart|com.irco.www.VolvoPart']);
            return picker ? [...picker.querySelectorAll('input[type="checkbox"]:checked')]
              .filter(e=>!wanted.has(e.id)).map(e=>e.id) : [];
        """) or []
    except Exception:
        extra_selected = []
    if extra_selected:
        raise RuntimeError("Advanced Search retained unexpected Types: " + ", ".join(extra_selected))


def _select_all_contexts(driver):
    """Match the required Advanced Search Context=All Contexts setting."""
    context = driver.find_elements(By.ID, "all_contexts")
    if not context:
        raise RuntimeError("Advanced Search All Contexts checkbox was not found")
    if not context[0].is_selected():
        _js_click(driver, context[0])
    if not context[0].is_selected():
        raise RuntimeError("Advanced Search All Contexts could not be selected")
    driver.execute_script(r"""
        const favorite=document.getElementById('myFavContext');
        if(favorite && favorite.checked) favorite.click();
        const select=document.getElementById('containerTypeList$label$');
        if(select){select.value='';select.dispatchEvent(new Event('change',{bubbles:true}));}
    """)


def _set_state_criterion(driver, state=None):
    """Set the query-builder State row, or remove it for the lookup search."""
    # The Advanced Search form becomes visible before its Angular query builder
    # is bootstrapped.  QA is noticeably slower here than DEVA: the keyword,
    # type, and context controls are already usable while ``window.angular`` or
    # the criteria scope is still absent.  Waiting on the actual scope avoids a
    # false "query builder not found" failure without adding a fixed sleep.
    host = _wait_for_element(
        driver,
        r"""
        if(!window.angular) return null;
        const candidates=[...document.querySelectorAll(
          '[ng-model="group.operator"],criteria-builder [ng-model],query-builder [ng-model]')];
        for(const candidate of candidates){
          const scope=angular.element(candidate).scope();
          if(scope && scope.group && Array.isArray(scope.group.content) &&
             Array.isArray(scope.attributes)) return candidate;
        }
        return null;
        """,
        timeout=tracker_timing("windchill_automation", "advanced_form_timeout"),
        label="Advanced Search criteria",
    )
    if host is None:
        raise RuntimeError(
            "Advanced Search criteria setup failed: query builder did not initialize"
        )

    result = driver.execute_script(r"""
        const wanted=arguments[0];
        const host=arguments[1];
        if(!window.angular || !host) return {ok:false, reason:'query builder not found'};
        const scope=angular.element(host).scope();
        if(!scope || !scope.group) return {ok:false, reason:'query builder scope not found'};
        scope.$apply(()=>{
          scope.group.content=(scope.group.content||[]).filter(item=>item.name!=='state.state');
          if(wanted){
            const source=(scope.attributes||[]).find(item=>item.name==='state.state'||item.id==='state.state');
            if(!source) throw new Error('State attribute not found');
            const criterion=angular.copy(source);
            criterion.cls='com.ptc.windchill.enterprise.search.mvc.model.querybuilder.Criteria';
            criterion.name='state.state';
            criterion.displayName='State';
            criterion.operator='=';
            criterion.value=wanted;
            criterion.required='false';
            criterion.obsolete='false';
            criterion.attcount=String(scope.group.content.length);
            criterion.id=String(Date.now());
            scope.group.content.unshift(criterion);
          }
        });
        const row=(scope.group.content||[]).find(item=>item.name==='state.state');
        return {ok: wanted ? !!row && row.value===wanted : !row,
          state:row&&row.value, types:(row&&row.objectType)||''};
    """, state, host)
    if not result or not result.get("ok"):
        reason = (result or {}).get("reason") or "State criterion did not match"
        raise RuntimeError(f"Advanced Search criteria setup failed: {reason}")


def _advanced_search_button(driver, root):
    return driver.execute_script(r"""
        const root=arguments[0];
        const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);
          return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'};
        const buttons=[...root.querySelectorAll('button,input[type="button"],input[type="submit"],a')]
          .filter(e=>visible(e) && /^Search$/i.test(String(e.value||e.textContent||'').trim()));
        buttons.sort((a,b)=>b.getBoundingClientRect().bottom-a.getBoundingClientRect().bottom ||
          b.getBoundingClientRect().right-a.getBoundingClientRect().right);
        return buttons[0] || null;
    """, root)


def _dismiss_search_alert(driver, exception):
    """Accept a Windchill search alert and return its user-facing text."""
    text = str(getattr(exception, "alert_text", "") or "").strip()
    try:
        alert = driver.switch_to.alert
        text = str(alert.text or text).strip()
        alert.accept()
    except NoAlertPresentException:
        pass
    return text or "Windchill reported an unexpected search error"


def submit_wtpart_batch_search(driver, part_numbers, steps, state=None):
    query = _format_batch_query(part_numbers)
    last_alert = ""
    for attempt in range(2):
        try:
            if state is None:
                return _submit_wtpart_batch_search_once(
                    driver, part_numbers, query, steps
                )
            return _submit_wtpart_batch_search_once(
                driver, part_numbers, query, steps, state=state
            )
        except UnexpectedAlertPresentException as exc:
            last_alert = _dismiss_search_alert(driver, exc)
            if attempt == 0:
                steps.append(f"Windchill search alert accepted; retrying once: {last_alert}")
                wait_with_timer(driver, 2, "Search retry")
                continue
            raise RuntimeError(f"Windchill search failed after one retry: {last_alert}") from exc
        except RuntimeError as exc:
            # A newly launched Windchill shell can report its page as loaded
            # before the lazy ExtJS Navigator/Advanced Search components exist.
            # Refreshing once is the same recovery that previously had to be
            # performed manually by the operator.
            if attempt == 0 and "Advanced Search" in str(exc):
                steps.append(
                    f"Windchill navigation was not ready; refreshing and retrying once: {exc}"
                )
                driver.refresh()
                wait_with_timer(
                    driver,
                    tracker_timing("windchill_automation", "navigation_retry_wait"),
                    "Windchill navigation retry",
                )
                continue
            raise


def _submit_wtpart_batch_search_once(driver, part_numbers, query, steps, state=None):
    _switch_to_primary_windchill_window(driver)
    driver.get(f"{_wcd.TEST_WC_BASE}/app/#ptc1/homepage")
    wait_with_timer(
        driver,
        tracker_timing("windchill_automation", "page_ready_wait"),
        "Windchill page readiness",
    )
    root = _open_advanced_search(driver)
    steps.append("Opened left Search drawer -> Advanced Search")

    # Windchill accepts multiple keyword values when commas are followed by spaces.
    # Unspaced commas are interpreted differently, while semicolons delimit criteria.
    field = _advanced_keyword_field(driver, root)
    if field is None:
        raise RuntimeError("Advanced Search Keyword field was not found")
    driver.execute_script("arguments[0].focus();arguments[0].value='';", field)
    field.send_keys(query)
    _select_advanced_search_types(driver, root)
    _select_all_contexts(driver)
    _set_state_criterion(driver, state)
    criteria = "Keyword + Part, VolvoPart + All Contexts"
    if state:
        criteria += " + State=P-Manufacturing Released"
    steps.append(f"Advanced Search criteria: {criteria}")

    search_button = _advanced_search_button(driver, root)
    if search_button is None:
        raise RuntimeError("Advanced Search bottom-right Search button was not found")
    _js_click(driver, search_button)
    steps.append(
        f"Advanced Search submitted {len(part_numbers)} part numbers using comma-space separators"
    )
    has_results = _wait_for_results(driver)
    if not has_results:
        steps.append("Advanced Search completed with 0 objects")
    return has_results


def _wait_for_results(driver, timeout=None):
    timeout = timeout or tracker_timing("windchill_automation", "search_results_timeout")
    deadline = time.time() + timeout
    show_wait_timer(driver, timeout, "Advanced Search results")
    try:
        while time.time() < deadline:
            containers = driver.find_elements(By.ID, "searchResultTableDiv")
            if containers:
                result_state = driver.execute_script(r"""
                    const root=arguments[0];
                    if(root.querySelector('.x-grid3-row,.x-grid-row,tr[role=row]')) return 'results';
                    const counts=[...root.querySelectorAll('.tableCount')]
                      .map(e=>String(e.textContent||'').replace(/\s+/g,' ').trim());
                    return counts.some(text=>/^\(\s*0\s+objects?\s*\)$/i.test(text))
                      ? 'empty' : 'loading';
                """, containers[0])
                if result_state == "results":
                    return True
                if result_state == "empty":
                    return False
            if "Windchill Error" in driver.find_element(By.TAG_NAME, "body").text:
                raise RuntimeError("Windchill returned an error for the batch Advanced Search")
            time.sleep(1)
        raise RuntimeError(f"Windchill batch search results did not load within {timeout} seconds")
    finally:
        clear_wait_timer(driver)


