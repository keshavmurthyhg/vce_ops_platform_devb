"""Capture passive release/rehost stages without deploying or copying files."""
import os, time
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from capture_screenshots import BASE_URL, _ensure_dir, build_driver, login, wait_ready

driver=build_driver()
try:
    login(driver,"abc_capture_admin","TmpHelp#2026"); driver.set_window_size(1680,1050)
    driver.get(BASE_URL+"/release-manager"); wait_ready(driver,30)
    for tab,name in [("promote","stage-compare.png"),("wizard","stage-validate-finalize.png"),("history","stage-history.png"),("settings","settings.png")]:
        driver.execute_script(f"RM.showTab('{tab}')"); time.sleep(1.2)
        driver.save_screenshot(os.path.join(_ensure_dir("release_manager"),name)); print("saved "+name)
    driver.get(BASE_URL+"/env-data-sync"); wait_ready(driver,30)
    driver.execute_script("EDS.loadDiff()")
    try:
        WebDriverWait(driver,120).until(lambda d: len(d.find_elements(By.CSS_SELECTOR,"#edsDiffBody tr"))>0)
    except Exception:
        pass
    time.sleep(1.5)
    driver.save_screenshot(os.path.join(_ensure_dir("env_data_sync"),"stage-compare-results.png"))
finally:
    try: driver.service.stop()
    except Exception: pass
