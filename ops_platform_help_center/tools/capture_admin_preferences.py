"""Capture every Admin Preferences destination from the attached Edge session."""
import os, time
from capture_screenshots import BASE_URL, _ensure_dir, build_driver, login, wait_ready

PAGES = [
    ("/admin/preferences", "preferences-overview.png"), ("/admin/users", "users.png"),
    ("/admin/role-defaults", "role-defaults.png"), ("/admin/processes", "processes.png"),
    ("/admin/logs", "logs.png"), ("/admin/site-status", "site-status.png"),
    ("/admin/host-id", "host-id-detail.png"), ("/admin/automations", "automations.png"),
    ("/admin/tracker-timings", "tracker-timings.png"), ("/admin/credentials", "credentials.png"),
    ("/admin/environment-variables", "environment-variables.png"),
    ("/admin/directories", "directories.png"), ("/admin/brand-studio", "brand-studio.png"),
]

driver = build_driver()
try:
    login(driver, "abc_capture_admin", "TmpHelp#2026")
    driver.set_window_size(1680, 1050)
    for path, name in PAGES:
        driver.get(BASE_URL + path)
        wait_ready(driver, timeout=60, settle=1.5)
        driver.execute_script("""
          document.querySelectorAll('input[type=password]').forEach(e => e.value='');
          document.querySelectorAll('td,span,div').forEach(e => {
            if (e.children.length===0 && /abc_capture_admin/i.test(e.textContent||'')) e.textContent='abc';
          });
          window.scrollTo(0,0);
        """)
        driver.save_screenshot(os.path.join(_ensure_dir("admin_preferences"), name))
        print("saved " + name)
finally:
    try: driver.service.stop()
    except Exception: pass
