"""Open the supplied JMXData.gz and capture either its loaded view or exact error."""
import os
import time
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from capture_screenshots import BASE_URL, _ensure_dir, build_driver, login, wait_ready

driver = build_driver()
try:
    login(driver, "abc_capture_admin", "TmpHelp#2026")
    driver.set_window_size(1680, 1050)
    driver.get(BASE_URL + "/gz-reader")
    wait_ready(driver, timeout=30)
    path = r"C:\Users\a447927\Desktop\vce_ops_platform_prod\data\sample data\log and GZ files\JMXData.gz"
    driver.find_element(By.ID, "fileInput").send_keys(path)
    WebDriverWait(driver, 180).until(lambda d: (
        d.find_element(By.ID, "rowCountBadge").is_displayed()
        or not d.find_element(By.ID, "errorBanner").get_attribute("class").endswith("hidden")
    ))
    time.sleep(2)
    loaded = driver.find_element(By.ID, "rowCountBadge").is_displayed()
    name = "jmx-table-results.png" if loaded else "jmx-load-error.png"
    driver.save_screenshot(os.path.join(_ensure_dir("gz_reader"), name))
    print("LOADED=" + str(loaded))
    print("ERROR=" + driver.find_element(By.ID, "errorBanner").text)
    if loaded:
        driver.execute_script("setView('raw')")
        time.sleep(1)
        driver.save_screenshot(os.path.join(_ensure_dir("gz_reader"), "jmx-raw-results.png"))
finally:
    try:
        driver.service.stop()
    except Exception:
        pass
