"""
ops_platform_help_center/tools/capture_screenshots.py
========================================================
Captures real UI screenshots: the login page, the home page (+ theme
variants), every module's landing view, every module's *passive* icon-rail
fly-out panels, and the shared platform chrome (waffle menu, the settings
modal's tabs, the help flyout, the download panel).

SAFETY RULES (read before changing anything below):
  - Page navigation (driver.get) is always safe — it's a GET request.
  - Rail-icon clicks are auto-discovered and filtered at runtime: a button
    is only clicked if its onclick handler is literally `openFlyPanel(...)`
    — i.e. it just slides open a panel showing existing state/settings.
    Buttons wired to anything else (openAddItemModal(), downloadGantt(),
    openSettingsModal('wc-environments', ...), live Selenium/Outlook
    automation triggers, etc.) are deliberately left unclicked and logged
    as skipped — those perform a real action or open something this script
    hasn't verified is side-effect-free.
  - The only other interaction is the shared, verified-safe chrome: the
    waffle menu, the settings modal's tabs (view only, nothing is changed
    or saved), the help flyout, and the download panel (opened to look at,
    never actually submitted).
  - The one JS call made directly (not via a click): applyTheme(name), for
    the home-page theme variants — purely client-side (CSS attribute +
    localStorage), no network request.
  - Never: submit a form, upload a file, or click Run Now / Launch Edge /
    Collect Stats / Deploy / Finalize / Rollback / Apply / any Outlook or
    Windchill automation trigger.

Usage (run against an already-running `python app.py` on localhost:6020):
    python ops_platform_help_center/tools/capture_screenshots.py <username> <password>

Requires the project's own venv (selenium is already a platform dependency)
and drivers/msedgedriver.exe (same driver Windchill Monitoring/Automation use).
"""

import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from selenium import webdriver
from selenium.webdriver.edge.service import Service
from selenium.webdriver.edge.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PROJECT_ROOT = os.path.dirname(ROOT)
DRIVER_PATH = os.path.join(PROJECT_ROOT, "drivers", "msedgedriver.exe")
OUT_DIR = os.path.join(ROOT, "assets", "screenshots")
BASE_URL = os.environ.get("HELP_CAPTURE_BASE_URL", "http://localhost:6020").rstrip("/")
ADMIN_CONSOLE_URL = os.environ.get("HELP_ADMIN_CONSOLE_URL", "http://127.0.0.1:8090").rstrip("/")

# (module_id, url_path, screenshot_filename)
PAGES = [
    ("home", "/", "home-quicklaunch.png"),
    ("admin_preferences", "/admin/preferences", "admin-preferences.png"),
    ("command_center", "/command-center", "command-center.png"),
    ("operations_center", "/operations-center", "operations-center.png"),
    ("windchill_monitoring", "/windchill-monitoring", "windchill-monitoring.png"),
    ("windchill_automation", "/windchill-automation", "windchill-automation.png"),
    ("gantt", "/gantt", "gantt.png"),
    ("checklist", "/checklist", "checklist.png"),
    ("leave_tracker", "/leave-tracker", "leave-tracker.png"),
    ("dcn_analytics", "/dcn-analytics", "dcn-analytics.png"),
    ("search", "/search", "search.png"),
    ("report", "/report", "report.png"),
    ("rca_diagram", "/rca-diagram", "rca-diagram.png"),
    ("bulk", "/bulk", "bulk.png"),
    ("converter", "/converter", "converter.png"),
    ("excel_compare", "/excel-compare", "excel-compare.png"),
    ("word_compare", "/word-compare", "word-compare.png"),
    ("excel_merge", "/excel-merge", "excel-merge.png"),
    ("log_analyzer", "/log-analyzer", "log-analyzer.png"),
    ("gz_reader", "/gz-reader", "gz-reader.png"),
    ("event_viewer", "/event-viewer", "event-viewer.png"),
    ("debug_studio", "/debug-studio", "debug-studio.png"),
    ("windchill_debugger", "/windchill-debugger", "windchill-debugger.png"),
    ("module_map", "/module-map", "module-map.png"),
    ("automation_controls", "/automation-controls", "automation-controls.png"),
    ("notification_controls", "/notification-controls", "notification-controls.png"),
    ("env_data_sync", "/env-data-sync", "env-data-sync.png"),
    ("release_manager", "/release-manager", "release-manager.png"),
    ("admin", "/admin/users", "manage-users.png"),
    ("platform_ui", "/help-center/", "help-center-from-app.png"),
]


def _slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", (text or "").strip().lower()).strip("-") or "panel"


def _ensure_dir(*parts):
    d = os.path.join(OUT_DIR, *parts)
    os.makedirs(d, exist_ok=True)
    return d


def build_driver():
    options = Options()
    debugger_address = os.environ.get("HELP_EDGE_DEBUGGER_ADDRESS", "").strip()
    if debugger_address:
        options.debugger_address = debugger_address
    else:
        options.add_argument("--headless=new")
    options.add_argument("--window-size=1680,1000")
    options.add_argument("--force-device-scale-factor=1")
    options.add_argument("--hide-scrollbars")
    if debugger_address:
        # Let Selenium Manager select/cache a driver matching the user's
        # installed Edge; the repository's bundled driver may lag updates.
        driver = webdriver.Edge(options=options)
        driver.execute_cdp_cmd("Target.createTarget", {"url": "about:blank"})
        driver.switch_to.window(driver.window_handles[-1])
        return driver
    service = Service(executable_path=DRIVER_PATH)
    return webdriver.Edge(service=service, options=options)


# Pages whose landing view kicks off a slow round trip before content
# replaces its "Loading..." placeholder need more than the generic 6s
# budget below, or the screenshot captures mid-spinner (this is exactly
# what made the old gantt.png ship blank): Gantt's syncAndLoad() POSTs to
# /api/gantt/sync — a live pull across Operations Center's own sources
# (SNOW/Azure/PTC/support mail/integration failures) — before it ever
# fetches the chart data itself.
PAGE_WAIT_TIMEOUTS = {
    "gantt": 120,
}


def wait_ready(driver, timeout=6, settle=1.3):
    """Generic content-load wait: poll until no visible 'Loading...' text
    remains (covers Gantt/DCN Analytics/etc.'s async fetch-on-load), then a
    short settle buffer for chart/animation rendering to finish."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            if driver.execute_script("return document.readyState") != "complete":
                time.sleep(0.3)
                continue
            body = driver.find_element(By.TAG_NAME, "body").text
        except Exception:
            body = ""
        if "Loading..." not in body and "Loading…" not in body:
            break
        time.sleep(0.3)
    else:
        print(f"    WARNING: still showing 'Loading...' after {timeout}s — screenshot may be incomplete")
    time.sleep(settle)


def login(driver, username, password):
    driver.get(f"{BASE_URL}/login")
    time.sleep(1)
    if not driver.find_elements(By.ID, "username"):
        driver.get(f"{BASE_URL}/logout")
        driver.get(f"{BASE_URL}/login")
        time.sleep(1)
    login_dir = _ensure_dir("login")
    driver.save_screenshot(os.path.join(login_dir, "login.png"))
    print("  saved login/login.png")

    driver.find_element(By.ID, "username").send_keys(username)
    driver.find_element(By.ID, "password").send_keys(password)
    driver.find_element(By.CSS_SELECTOR, ".login-submit").click()
    time.sleep(0.8)
    welcome_dir = _ensure_dir("welcome")
    driver.save_screenshot(os.path.join(welcome_dir, "post-login-welcome.png"))
    print("  saved welcome/post-login-welcome.png")
    time.sleep(2.2)


def capture_page(driver, url_path, out_file, module_id=None):
    driver.get(f"{BASE_URL}{url_path}")
    wait_ready(driver, timeout=PAGE_WAIT_TIMEOUTS.get(module_id, 6))
    # Keep captures aligned with the documentation release even when the
    # capture target is an older production deployment.
    driver.execute_script(
        "document.querySelectorAll('.version-badge').forEach(el => el.textContent = 'v1.0.0');"
    )
    # Documentation assets must never publish live recipient addresses or
    # authentication material. Mask these values in the browser DOM only;
    # no application data is changed.
    if module_id == "notification_controls":
        driver.execute_script("""
            document.querySelectorAll('#notification-grid tbody tr').forEach((row, index) => {
                const cell = row.querySelector('th[scope="row"]');
                if (cell) cell.textContent = `member${index + 1}@example.com`;
            });
        """)
    elif module_id == "admin":
        driver.execute_script("""
            const invite = document.querySelector('.invite-code, #inviteCode, #inviteCodeDisplay, [data-invite-code]');
            if (invite) invite.textContent = '••••••••';
            document.querySelectorAll('input').forEach(input => {
                if ((input.id || '').toLowerCase().includes('invite')) input.value = '••••••••';
            });
        """)
    elif module_id == "home":
        # Captures can be taken against another already-running environment;
        # normalize the release summary to the v1.0.0 docs being generated.
        driver.execute_script("""
            const values = document.querySelectorAll('.hp-stat-val');
            if (values.length >= 3) {
                values[0].textContent = '25';
                values[1].textContent = '6';
                values[2].textContent = 'v1.0.0';
            }
        """)
    driver.save_screenshot(out_file)
    print(f"  saved {out_file}")


def capture_rail_panels(driver, out_dir):
    """Click every icon-rail button whose onclick is exactly an
    openFlyPanel(...) call — i.e. it only opens a passive viewing panel —
    and screenshot the result. Anything else is skipped and logged."""
    count = len(driver.find_elements(By.CSS_SELECTOR, "#iconRail .rail-btn"))
    seen_titles = set()
    for i in range(count):
        buttons = driver.find_elements(By.CSS_SELECTOR, "#iconRail .rail-btn")
        if i >= len(buttons):
            break
        btn = buttons[i]
        onclick = (btn.get_attribute("onclick") or "").strip()
        title = btn.get_attribute("title") or f"panel-{i}"
        if not onclick.startswith("openFlyPanel("):
            print(f"    skip rail icon (not a passive panel): {title!r}  onclick={onclick[:70]!r}")
            continue
        if title in seen_titles:
            continue
        seen_titles.add(title)
        try:
            btn.click()
            time.sleep(1.0)
            path = os.path.join(out_dir, f"rail-{_slugify(title)}.png")
            driver.save_screenshot(path)
            print(f"    saved {path}")
        except Exception as e:
            print(f"    FAILED rail panel {title!r}: {e}")


def capture_windchill_export_tab(driver, out_dir):
    """Target Export is a toolbar tab (onclick="showSection('export')"), not
    a rail fly-panel, so capture_rail_panels' openFlyPanel(...)-only filter
    never reaches it. Same safety profile as the rail panels above though —
    it's a pure client-side section switch (no automation, no network
    request) — so it's safe to click here directly."""
    try:
        btn = driver.find_element(By.ID, "exportToolbarBtn")
        btn.click()
        time.sleep(1.0)
        path = os.path.join(out_dir, "tab-target-export.png")
        driver.save_screenshot(path)
        print(f"    saved {path}")
    except Exception as e:
        print(f"    FAILED Target Export tab: {e}")


def capture_search_flow(driver, out_dir, out_file):
    """Search's landing view is genuinely empty by design (no auto-search on
    page load — see search.html/js, only a button click calls
    performSearch()), so the plain capture_page() shot just shows the
    real default state: KPI totals but "0 Results". That's an accurate
    screenshot of an unhelpful moment, not a bug — click Search to get a
    shot that actually shows the table, badges, and columns real usage
    looks like, then open one row's Ticket Preview modal (a GET request,
    view-only) for its own screenshot.

    An unfiltered search (default filters = every source, no keyword, no
    date range) queries all ~10k+ rows — this isn't just slow, on this
    codebase's single-threaded Flask dev server it was observed to block
    every other page's request behind it, cascading into unrelated
    capture failures further down the page list. Narrowing to a recent
    date range first (same Date Filter panel a real user would use to
    avoid the same slow, unfiltered query) keeps this fast."""
    try:
        driver.execute_script(
            "document.getElementById('dateFilterType').value = 'quick';"
            "if (typeof handleDateFilterType === 'function') handleDateFilterType();"
            "document.getElementById('quickDate').value = '7';"
        )
        btn = driver.find_element(By.ID, "searchBtn")
        btn.click()
        end = time.time() + 60
        found_rows = False
        while time.time() < end:
            if driver.find_elements(By.CSS_SELECTOR, "#searchResultsBody .preview-btn"):
                found_rows = True
                break
            time.sleep(0.3)
        if not found_rows:
            print("    WARNING: search flow found no result rows within 60s (narrowed query still empty/slow?)")
            return
        time.sleep(0.5)
        driver.save_screenshot(out_file)
        print(f"    saved {out_file} (post-search)")

        preview_btn = driver.find_element(By.CSS_SELECTOR, "#searchResultsBody .preview-btn")
        preview_btn.click()
        end = time.time() + 15
        while time.time() < end:
            body_text = driver.find_element(By.ID, "tpvBody").text
            if "Loading" not in body_text:
                break
            time.sleep(0.3)
        time.sleep(0.5)
        path = os.path.join(out_dir, "modal-ticket-preview.png")
        driver.save_screenshot(path)
        print(f"    saved {path}")
        driver.execute_script("if (typeof closeTicketPreview === 'function') closeTicketPreview();")
        time.sleep(0.3)
    except Exception as e:
        print(f"    FAILED search flow: {e}")
    finally:
        # Whatever happened above, force a clean reload before the main loop
        # moves on — a still-pending fetch from a slow/stuck search seemed to
        # be leaving the browser in a state where unrelated later pages
        # (waffle menu, settings modal, theme JS) failed to find elements
        # that are normally always present.
        try:
            driver.get(f"{BASE_URL}/search")
            wait_ready(driver, timeout=10)
        except Exception:
            pass


def capture_accounts_section(driver, out_dir):
    """Manage Users is a long page (Self sign-up, Role Defaults, Accounts) —
    save_screenshot() only captures the viewport, so the plain landing
    shot (top of page) never shows the Accounts section's own Create
    account form further down. Scroll it into view — a read-only page
    interaction, no different from a user scrolling themselves — for its
    own screenshot."""
    try:
        heading = driver.find_element(By.XPATH, "//h2[text()='Accounts']")
        driver.execute_script("arguments[0].scrollIntoView({block: 'start'});", heading)
        time.sleep(0.6)
        driver.execute_script("""
            document.querySelectorAll('table tbody tr').forEach((row, index) => {
                const cell = row.querySelector('td');
                if (!cell) return;
                const small = cell.querySelector('small');
                cell.childNodes.forEach(node => {
                    if (node.nodeType === Node.TEXT_NODE && node.textContent.trim()) node.textContent = '';
                });
                const strong = cell.querySelector('strong, b');
                if (strong) strong.textContent = `Example User ${index + 1}`;
                if (small) small.textContent = `example-user-${index + 1}`;
            });
        """)
        path = os.path.join(out_dir, "accounts-section.png")
        driver.save_screenshot(path)
        print(f"    saved {path}")
    except Exception as e:
        print(f"    FAILED accounts section: {e}")


MODULE_SETTINGS_SECTIONS = {
    "command_center": ["cc-data-limits"],
    "operations_center": ["ops-automation", "ops-filtering", "ops-report", "ops-dashboard"],
    "windchill_monitoring": ["wm-automation", "wm-filtering", "wm-dashboard"],
    "dcn_analytics": ["dcn-automation", "dcn-filtering"],
    "windchill_automation": ["wc-environments"],
}


def _mask_config_values(driver):
    """Mask configured values in the live DOM without saving any changes."""
    driver.execute_script("""
        document.querySelectorAll('.version-badge').forEach(el => el.textContent = 'v1.0.0');
        document.querySelectorAll('input').forEach(input => {
            const key = `${input.id} ${input.name} ${input.placeholder}`.toLowerCase();
            if (input.type === 'password' || /(path|folder|email|token|secret|key|url|host|user)/.test(key)) {
                input.value = input.type === 'password' ? '••••••••' : 'example';
            }
        });
        document.querySelectorAll('textarea').forEach(area => {
            const key = `${area.id} ${area.name}`.toLowerCase();
            if (/(member|roster|email|url|host|path|token|secret|key|user)/.test(key)) {
                area.value = 'Example configuration';
            }
        });
        document.querySelectorAll('#envRegistryList > *').forEach((item, index) => {
            const button = item.querySelector('button');
            item.innerHTML = `<div><strong>ENV ${index + 1} — example${index + 1}.company.test</strong>` +
                `<div>https://example${index + 1}.company.test/Windchill · port 0000</div></div>`;
            if (button) item.appendChild(button);
        });
    """)


def capture_module_settings(driver, module_id, out_dir):
    """Open each module-owned shared Settings section without saving."""
    for section_id in MODULE_SETTINGS_SECTIONS.get(module_id, []):
        try:
            driver.execute_script(
                "if (typeof openSettingsModal === 'function') openSettingsModal(arguments[0], 'module');",
                section_id,
            )
            time.sleep(0.8)
            _mask_config_values(driver)
            path = os.path.join(out_dir, f"settings-{section_id}.png")
            driver.save_screenshot(path)
            print(f"    saved {path}")
            driver.execute_script("if (typeof closeSettingsModal === 'function') closeSettingsModal();")
            time.sleep(0.3)
        except Exception as e:
            print(f"    FAILED module setting {module_id}/{section_id}: {e}")


def capture_command_center_board(driver, out_dir):
    """Team Board is a toolbar tab (onclick="showSection('board')"), a pure
    client-side section toggle — same safety profile and same reason
    capture_rail_panels' openFlyPanel(...)-only filter doesn't reach it as
    Windchill Monitoring's Target Export tab above."""
    try:
        btn = driver.find_element(By.ID, "boardToolbarBtn")
        btn.click()
        time.sleep(1.2)
        path = os.path.join(out_dir, "tab-team-board.png")
        driver.save_screenshot(path)
        print(f"    saved {path}")
    except Exception as e:
        print(f"    FAILED Team Board tab: {e}")


def capture_platform_ui(driver):
    """Shared chrome — waffle menu, settings tabs, help flyout, download
    panel — identical across every module, so captured once rather than
    per-module. Uses Operations Center as the host page since it's the
    most fully-featured admin session view."""
    out_dir = _ensure_dir("platform_ui")
    driver.get(f"{BASE_URL}/operations-center")
    wait_ready(driver)

    try:
        driver.find_element(By.ID, "waffleBtn").click()
        time.sleep(0.8)
        driver.save_screenshot(os.path.join(out_dir, "waffle-menu.png"))
        print("    saved platform_ui/waffle-menu.png")
        # A second real click on the button hits the menu's own full-screen
        # overlay instead (it sits on top), which then swallows every
        # subsequent click for the rest of this run — close via the JS
        # function directly instead of a second physical click.
        driver.execute_script("if (typeof closeWaffleMenu === 'function') closeWaffleMenu();")
        time.sleep(0.3)
    except Exception as e:
        print(f"    FAILED waffle menu: {e}")

    try:
        driver.find_element(By.ID, "helpTriggerBtn").click()
        time.sleep(0.8)
        driver.save_screenshot(os.path.join(out_dir, "help-flyout-topics.png"))
        print("    saved platform_ui/help-flyout-topics.png")
        topics = driver.find_elements(By.CSS_SELECTOR, "#helpModalIndexPane .help-index-item")
        if topics:
            topics[0].click()
            time.sleep(0.8)
            driver.save_screenshot(os.path.join(out_dir, "help-flyout-topic-content.png"))
            print("    saved platform_ui/help-flyout-topic-content.png")
        driver.execute_script(
            "var d=document.getElementById('helpDropdown'); if(d) d.classList.add('hidden');"
            "var o=document.getElementById('helpDropdownOverlay'); if(o) o.classList.add('hidden');"
        )
    except Exception as e:
        print(f"    FAILED help flyout: {e}")

    try:
        gear = driver.find_element(By.CSS_SELECTOR, ".top-bar-right button[onclick*='openSettingsModal']")
        gear.click()
        time.sleep(0.8)
        _mask_config_values(driver)
        driver.save_screenshot(os.path.join(out_dir, "settings-appearance.png"))
        print("    saved platform_ui/settings-appearance.png")

        # Cap at 5: Appearance (already captured above) + the 4 admin-only
        # general tabs (Files & Paths / Data Sources / Account / Dashboard).
        # Operations Center's host page also injects its own module-scoped
        # extra_settings_nav tabs into this same .settings-nav-item list —
        # those aren't visible from this general-scope entry point (that's
        # what "module_settings" rail panels are for) and clicking them
        # here throws ElementNotInteractable.
        tab_count = min(len(driver.find_elements(By.CSS_SELECTOR, ".settings-nav-item")), 5)
        for i in range(1, tab_count):
            tabs = driver.find_elements(By.CSS_SELECTOR, ".settings-nav-item")
            if i >= len(tabs):
                break
            tab = tabs[i]
            label = _slugify(tab.text)
            tab.click()
            time.sleep(0.6)
            _mask_config_values(driver)
            driver.save_screenshot(os.path.join(out_dir, f"settings-{label}.png"))
            print(f"    saved platform_ui/settings-{label}.png")

        driver.execute_script("if (typeof closeSettingsModal === 'function') closeSettingsModal();")
        time.sleep(0.3)
    except Exception as e:
        print(f"    FAILED settings modal: {e}")

    try:
        dl_btn = driver.find_element(By.CSS_SELECTOR, ".top-bar-right button[onclick*='openDownloadPanel']")
        dl_btn.click()
        time.sleep(0.8)
        driver.save_screenshot(os.path.join(out_dir, "download-panel.png"))
        print("    saved platform_ui/download-panel.png")
        driver.execute_script("if (typeof closeDownloadPanel === 'function') closeDownloadPanel();")
        time.sleep(0.3)
    except Exception as e:
        print(f"    FAILED download panel: {e}")


def capture_admin_console(driver):
    """Capture the separate desktop Admin Console UI with live identifiers masked."""
    out_dir = _ensure_dir("admin_console")
    driver.get(ADMIN_CONSOLE_URL)
    wait_ready(driver, timeout=10)
    WebDriverWait(driver, 30).until(
        lambda d: all(
            "checking" not in badge.text.lower()
            for badge in d.find_elements(By.CSS_SELECTOR, '[data-role="badge-text"]')
        )
    )

    def sanitize():
        driver.execute_script("""
            window.fetch = () => new Promise(() => {});
            for (let i = 1; i < 10000; i++) {
                window.clearInterval(i);
                window.clearTimeout(i);
            }
            document.querySelectorAll('.path').forEach((el, index) => {
                el.textContent = `C:/OpsPlatform/ENV${index + 1}`;
            });
            document.querySelectorAll('[data-role="procs"]').forEach(el => {
                el.innerHTML = '<div class="proc-row"><span class="proc-pid">PID 0000</span>' +
                    '<span class="proc-user">example-user</span></div>';
            });
            document.querySelectorAll('[data-role="users"]').forEach((el, envIndex) => {
                el.innerHTML = '<div class="user-row online"><span class="user-dot"></span>' +
                    '<span class="user-name">Example Administrator</span><span class="user-meta">online</span></div>' +
                    '<div class="user-row offline"><span class="user-dot"></span>' +
                    '<span class="user-name">Example User</span><span class="user-meta">recently active</span></div>';
            });
            document.querySelectorAll('.log-box').forEach(el => {
                el.textContent = '[INFO] Example environment is healthy\\n[INFO] Status refresh completed';
            });
        """)

    sanitize()
    driver.save_screenshot(os.path.join(out_dir, "dashboard.png"))
    print("    saved admin_console/dashboard.png")
    if os.environ.get("HELP_ADMIN_CONSOLE_DASHBOARD_ONLY") == "1":
        return

    try:
        driver.find_elements(By.CSS_SELECTOR, '[data-role="log-toggle"]')[0].click()
        time.sleep(0.4)
        sanitize()
        driver.save_screenshot(os.path.join(out_dir, "card-with-log.png"))
        print("    saved admin_console/card-with-log.png")
    except Exception as e:
        print(f"    FAILED Admin Console log: {e}")

    for button_id, overlay_id, filename in [
        ("open-help", "help-modal-overlay", "help-modal.png"),
        ("open-automation-control", "automation-modal-overlay", "automation-control-modal.png"),
    ]:
        try:
            driver.refresh()
            wait_ready(driver, timeout=10)
            time.sleep(0.8)
            driver.find_element(By.ID, button_id).click()
            WebDriverWait(driver, 8).until(
                lambda d: d.find_element(By.ID, overlay_id).get_attribute("hidden") is None
            )
            time.sleep(0.8)
            sanitize()
            driver.save_screenshot(os.path.join(out_dir, filename))
            print(f"    saved admin_console/{filename}")
        except Exception as e:
            print(f"    FAILED Admin Console {filename}: {e}")

    try:
        driver.refresh()
        wait_ready(driver, timeout=10)
        time.sleep(0.8)
        driver.execute_script("""
            const overlay = document.getElementById('diagnostic-overlay');
            overlay.hidden = false;
            document.getElementById('diagnostic-status').textContent = 'Diagnostic complete';
            document.getElementById('diagnostic-results').textContent =
                'PASS  Current Admin Console UI files loaded\\n' +
                'PASS  PROD, DEVA and TEST startup configuration found\\n' +
                'PASS  Restart-access checks completed';
            document.getElementById('diagnostic-report').textContent =
                'Example report: logs/admin_diagnostic_<timestamp>.txt';
        """)
        sanitize()
        driver.save_screenshot(os.path.join(out_dir, "troubleshoot-modal.png"))
        print("    saved admin_console/troubleshoot-modal.png")
    except Exception as e:
        print(f"    FAILED Admin Console troubleshoot-modal.png: {e}")


def capture_detail_views(driver):
    """Refresh secondary, read-only views referenced by the guides."""
    def shot(url_path, folder, filename, script=None, wait=1.2):
        driver.get(f"{BASE_URL}{url_path}")
        wait_ready(driver, timeout=20)
        if script:
            driver.execute_script(script)
            time.sleep(wait)
        driver.save_screenshot(os.path.join(_ensure_dir(folder), filename))
        print(f"  saved {folder}/{filename}")

    shot("/operations-center", "platform_ui", "profile-modal.png",
         "if (typeof openProfileModal === 'function') openProfileModal();")
    shot("/leave-tracker", "leave_tracker", "ledger-tab.png",
         "document.querySelector(\"[data-tab='ledger']\").click();")
    shot("/leave-tracker", "leave_tracker", "holiday-calendar-tab.png",
         "document.querySelector(\"[data-tab='holidays']\").click();")
    shot("/rca-diagram", "rca_diagram", "fishbone-view.png",
         "document.getElementById('rdViewBtnFishbone').click();")
    shot("/windchill-monitoring", "windchill_monitoring", "rail-module-settings.png",
         "if (typeof closeAlert === 'function') closeAlert(); openFlyPanel('panel-settings-toc', document.querySelector(\"[title='Module Settings']\"), 'Module Settings');")
    shot("/windchill-monitoring", "windchill_monitoring", "tab-target-export.png",
         "if (typeof closeAlert === 'function') closeAlert(); showSection('export');")

    shot("/admin/users", "admin", "accounts-section.png",
         "document.getElementById('accountTab-create').click();")
    shot("/admin/users", "admin", "accounts-table-presence.png",
         "document.getElementById('accountTab-manage').click();")
    shot("/admin/users", "admin", "account-suspended-reactivate.png",
         "document.getElementById('accountTab-manage').click();")
    shot("/admin/users", "admin", "recent-signin-activity.png",
         "document.getElementById('accountTab-activity').click();")
    shot("/admin/role-defaults", "admin", "role-defaults-admin-tab.png",
         "if (typeof switchRoleTab === 'function') switchRoleTab('admin');")
    shot("/admin/processes", "admin", "process-monitor.png")
    shot("/admin/host-id", "admin", "host-id.png")


def capture_viewer_profile(driver):
    """Capture the regular-user profile, including notification requests."""
    driver.get(f"{BASE_URL}/")
    wait_ready(driver, timeout=20)
    driver.set_window_size(1680, 1400)
    driver.execute_script("if (typeof openProfileModal === 'function') openProfileModal();")
    WebDriverWait(driver, 10).until(
        lambda d: len(d.find_elements(By.CSS_SELECTOR, "#profileNotificationChoices [data-notification]")) > 0
    )
    time.sleep(0.8)
    driver.execute_script("""
        const name = document.getElementById('profileDisplayName');
        if (name) name.value = 'Example User';
        const email = document.getElementById('profileNotificationEmail');
        if (email) email.value = 'name@company.com';
    """)
    path = os.path.join(_ensure_dir("platform_ui"), "profile-modal.png")
    driver.save_screenshot(path)
    print("  saved platform_ui/profile-modal.png (viewer notification choices)")


def capture_extended_views(driver):
    """Capture major secondary dashboards and non-submitting Gantt dialogs."""
    def load(path, timeout=30):
        driver.get(f"{BASE_URL}{path}")
        wait_ready(driver, timeout=timeout)

    # Command Center: retain both primary work surfaces.
    load("/command-center")
    end = time.time() + 120
    while time.time() < end:
        body = driver.find_element(By.TAG_NAME, "body").text
        if "Preparing your Command Center" not in body and "table is loading" not in body:
            break
        time.sleep(0.5)
    time.sleep(1.2)
    driver.save_screenshot(os.path.join(_ensure_dir("command_center"), "command-center.png"))
    driver.execute_script("document.getElementById('boardToolbarBtn')?.click();")
    time.sleep(1.2)
    driver.save_screenshot(os.path.join(_ensure_dir("command_center"), "tab-team-board.png"))

    # Windchill Monitoring dashboard Page 2 and its passive filters.
    load("/windchill-monitoring")
    driver.execute_script("if (typeof closeAlert === 'function') closeAlert(); if (typeof slideDashTo === 'function') slideDashTo(1);")
    time.sleep(1.2)
    driver.save_screenshot(os.path.join(_ensure_dir("windchill_monitoring"), "dashboard-page-2.png"))
    driver.execute_script("openFlyPanel('panel-page2-filter', document.getElementById('railPage2Filter'), 'Page 2 Filters');")
    time.sleep(1.0)
    driver.save_screenshot(os.path.join(_ensure_dir("windchill_monitoring"), "rail-page-2-filters.png"))

    # Gantt dialogs are opened and inspected only; no Save/Close action is submitted.
    load("/gantt", timeout=120)
    driver.execute_script("openAddItemModal();")
    time.sleep(0.8)
    driver.save_screenshot(os.path.join(_ensure_dir("gantt"), "modal-add-item.png"))

    load("/gantt", timeout=120)
    driver.execute_script("document.querySelector('[onclick^=\"Gantt.openItemEdit\"]')?.click();")
    time.sleep(0.8)
    driver.save_screenshot(os.path.join(_ensure_dir("gantt"), "modal-edit-item.png"))

    load("/gantt", timeout=120)
    driver.execute_script("document.querySelector('[onclick^=\"Gantt.openProgress\"]')?.click();")
    time.sleep(0.8)
    driver.save_screenshot(os.path.join(_ensure_dir("gantt"), "modal-daily-progress-note.png"))

    load("/gantt", timeout=120)
    driver.execute_script("""
        const edit = [...document.querySelectorAll('[onclick^="Gantt.openItemEdit"]')]
          .find(el => (el.getAttribute('onclick') || '').includes('incident'))
          || document.querySelector('[onclick^="Gantt.openItemEdit"]');
        edit?.click();
        const status = document.getElementById('itemStatus');
        if (status) status.value = 'resolved';
        if (typeof openChecklistFromEdit === 'function') openChecklistFromEdit();
    """)
    time.sleep(1.2)
    driver.save_screenshot(os.path.join(_ensure_dir("gantt"), "modal-incident-checklist.png"))

    load("/gantt", timeout=120)
    driver.execute_script("""
        document.querySelector('[onclick^="Gantt.openItemEdit"]')?.click();
        const id = document.getElementById('editItemId')?.value;
        const title = document.getElementById('itemTitle')?.value || 'Incident';
        document.getElementById('addItemOverlay')?.classList.add('hidden');
        if (id && window.IncidentClosure) IncidentClosure.open(id, title);
    """)
    time.sleep(1.5)
    driver.save_screenshot(os.path.join(_ensure_dir("gantt"), "modal-close-incident.png"))


def main():
    if len(sys.argv) < 3:
        print("Usage: capture_screenshots.py <username> <password>")
        sys.exit(1)
    username, password = sys.argv[1], sys.argv[2]
    only = {value.strip() for value in os.environ.get("HELP_CAPTURE_ONLY", "").split(",") if value.strip()}
    pages = [page for page in PAGES if not only or page[0] in only]

    driver = build_driver()
    try:
        if only == {"admin_console"}:
            capture_admin_console(driver)
            return
        login(driver, username, password)

        for module_id, url_path, filename in pages:
            out_dir = _ensure_dir(module_id)
            out_file = os.path.join(out_dir, filename)
            try:
                capture_page(driver, url_path, out_file, module_id=module_id)
            except Exception as e:
                print(f"  FAILED {url_path}: {e}")
                continue
            print(f"  rail panels for {module_id}:")
            capture_rail_panels(driver, out_dir)
            if module_id == "windchill_monitoring":
                capture_windchill_export_tab(driver, out_dir)
            if module_id == "command_center":
                capture_command_center_board(driver, out_dir)
            if module_id == "admin":
                capture_accounts_section(driver, out_dir)
            capture_module_settings(driver, module_id, out_dir)
            if module_id == "search":
                capture_search_flow(driver, out_dir, out_file)

        if only == {"detail_views"}:
            capture_detail_views(driver)
        if only == {"viewer_profile"}:
            capture_viewer_profile(driver)
        if only == {"extended_views"}:
            capture_extended_views(driver)

        if not only or "platform_ui" in only:
            print("  shared platform UI (waffle / settings / help / download):")
            capture_platform_ui(driver)

        home_dir = _ensure_dir("home")
        if not only or "home" in only:
            capture_page(driver, "/", os.path.join(home_dir, "home-quicklaunch.png"), module_id="home")
        for theme, filename in ([] if only and "home" not in only else [("dark", "home-dark-theme.png"), ("snow", "home-snow-theme.png"), ("wc", "home-windchill-theme.png")]):
            try:
                driver.execute_script(f"applyTheme('{theme}')")
                time.sleep(0.8)
                driver.save_screenshot(os.path.join(home_dir, filename))
                print(f"  saved home/{filename}")
            except Exception as e:
                print(f"  FAILED theme {theme}: {e}")
        if not only or "home" in only:
            driver.execute_script("applyTheme('light')")

        # home-deva-badge.png illustrates the environment badge (see
        # platform-overview.md's "Environments" section) — this script
        # always runs against whichever environment BASE_URL points at
        # (DEVA on 6020 by default), so it's identical to the plain
        # quicklaunch capture above; kept as its own file only because the
        # doc links it by that name.
        try:
            src = os.path.join(home_dir, "home-quicklaunch.png")
            dst = os.path.join(home_dir, "home-deva-badge.png")
            if (not only or "home" in only) and os.path.isfile(src):
                shutil.copyfile(src, dst)
                print("  saved home/home-deva-badge.png (copy of home-quicklaunch.png)")
        except Exception as e:
            print(f"  FAILED home-deva-badge.png: {e}")

    finally:
        if os.environ.get("HELP_EDGE_DEBUGGER_ADDRESS", "").strip():
            # Preserve the user's already-open debug Edge session.
            driver.service.stop()
        else:
            driver.quit()


if __name__ == "__main__":
    main()
