"""Capture DCN only after its async dashboard status leaves Loading."""
import os, time
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from capture_screenshots import BASE_URL, _ensure_dir, build_driver, login, wait_ready

d=build_driver()
try:
    login(d,"abc_capture_admin","TmpHelp#2026"); d.set_window_size(1680,1050)
    d.get(BASE_URL+"/dcn-analytics"); wait_ready(d,30)
    WebDriverWait(d,180).until(lambda x: "Fetching dashboard data" not in x.find_element(By.TAG_NAME,"body").text)
    time.sleep(2)
    d.save_screenshot(os.path.join(_ensure_dir("dcn_analytics"),"dashboard-loaded.png"))
    print(d.find_element(By.TAG_NAME,"body").text[-500:])
finally:
    try:d.service.stop()
    except Exception:pass
