"""Capture populated, task-oriented Help Center examples from the debug Edge session."""
import os
import time

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

from capture_screenshots import BASE_URL, _ensure_dir, build_driver, login, wait_ready


SAMPLE = r"C:\Users\a447927\Desktop\vce_ops_platform_prod\data\sample data"


def shot(driver, folder, name):
    driver.execute_script("window.scrollTo(0, 0)")
    time.sleep(0.8)
    driver.save_screenshot(os.path.join(_ensure_dir(folder), name))
    print(f"saved {folder}/{name}")


def page(driver, path, timeout=40):
    driver.get(BASE_URL + path)
    wait_ready(driver, timeout=timeout, settle=1.0)


def wait_text(driver, text, timeout=120):
    WebDriverWait(driver, timeout).until(lambda d: text in d.find_element(By.TAG_NAME, "body").text)
    time.sleep(1.2)


def file_input(driver, element_id, path):
    driver.find_element(By.ID, element_id).send_keys(path)
    time.sleep(0.8)


def main():
    driver = build_driver()
    try:
        login(driver, "abc_capture_admin", "TmpHelp#2026")
        driver.set_window_size(1680, 1050)

        page(driver, "/report")
        driver.find_element(By.ID, "incident_number").send_keys("INC109720389")
        driver.execute_script("loadPreview()")
        wait_text(driver, "Preview loaded")
        driver.execute_script("expandAllZones()")
        shot(driver, "report", "incident-INC109720389-results.png")
        driver.execute_script("document.getElementById('previewContainer').scrollIntoView({block:'start'})")
        time.sleep(0.8)
        driver.save_screenshot(os.path.join(_ensure_dir("report"), "incident-INC109720389-preview.png"))

        page(driver, "/rca-diagram")
        driver.find_element(By.ID, "incident_number").send_keys("INC109720389")
        driver.execute_script("RcaDiagram.load()")
        WebDriverWait(driver, 120).until(lambda d: d.find_element(By.ID, "rdStatusCard").is_displayed())
        time.sleep(1.5)
        shot(driver, "rca_diagram", "INC109720389-five-why.png")
        driver.execute_script("RcaDiagram.setView('fishbone')")
        time.sleep(1.2)
        shot(driver, "rca_diagram", "INC109720389-fishbone.png")

        page(driver, "/bulk")
        driver.find_element(By.ID, "bulk_incidents").send_keys(
            "INC109720389, INC109682818, INC109624105, INC109066796"
        )
        driver.execute_script("generateBulkReports()")
        wait_text(driver, "INC109066796", 30)
        shot(driver, "bulk", "four-incident-results.png")
        driver.execute_script("filterResults('successful')")
        shot(driver, "bulk", "four-incident-success-filter.png")
        driver.execute_script("filterResults('failed')")
        shot(driver, "bulk", "four-incident-failed-filter.png")

        pairs = [
            ("/excel-compare", "excel_compare", "oldFile", os.path.join(SAMPLE, "excel compare", "114445WC_ChangeReport_QA_Old.xlsx"), "newFile", os.path.join(SAMPLE, "excel compare", "114445WC_ChangeReport_QA_New.xlsx"), "compareBtn", "comparison-results.png"),
            ("/word-compare", "word_compare", "oldFile", os.path.join(SAMPLE, "word compare", "54523319_V3.3.docx"), "newFile", os.path.join(SAMPLE, "word compare", "54523319_V4.2.docx"), "compareBtn", "comparison-results.png"),
            ("/excel-merge", "excel_merge", "file1", os.path.join(SAMPLE, "excel merge", "Snow_Old.xlsx"), "file2", os.path.join(SAMPLE, "excel merge", "incident_12Oct2026_1241IST.xlsx"), "mergeBtn", "merge-results.png"),
        ]
        for path, folder, id1, p1, id2, p2, button, name in pairs:
            page(driver, path)
            file_input(driver, id1, p1)
            file_input(driver, id2, p2)
            driver.find_element(By.ID, button).click()
            WebDriverWait(driver, 180).until(lambda d: "processing" not in d.find_element(By.TAG_NAME, "body").text.lower())
            time.sleep(3)
            shot(driver, folder, name)

        page(driver, "/log-analyzer")
        logs = [
            os.path.join(SAMPLE, "log and GZ files", "BackgroundMethodServer-2603061706-537241-log4j.log.2026-03-13_1"),
            os.path.join(SAMPLE, "log and GZ files", "MethodServer-2603061706-537244-log4j.log.2026-03-13_1"),
            os.path.join(SAMPLE, "log and GZ files", "MethodServer-2603061708-540491-log4j.log.2026-03-13_1"),
        ]
        driver.find_element(By.ID, "fileInput").send_keys("\n".join(logs))
        WebDriverWait(driver, 180).until(lambda d: d.find_element(By.ID, "rowCountBadge").is_displayed())
        time.sleep(2)
        shot(driver, "log_analyzer", "multi-file-results.png")

        page(driver, "/gz-reader")
        file_input(driver, "fileInput", os.path.join(SAMPLE, "log and GZ files", "JMXData.gz"))
        WebDriverWait(driver, 180).until(lambda d: d.find_element(By.ID, "rowCountBadge").is_displayed())
        time.sleep(2)
        shot(driver, "gz_reader", "jmx-table-results.png")
        driver.execute_script("setView('raw')")
        shot(driver, "gz_reader", "jmx-raw-results.png")

        page(driver, "/dcn-analytics", 120)
        WebDriverWait(driver, 120).until(lambda d: "Fetching dashboard data" not in d.find_element(By.TAG_NAME, "body").text)
        time.sleep(2)
        shot(driver, "dcn_analytics", "dashboard-loaded.png")
        for button_id, name in [("viewBar", "chart-bar.png"), ("viewLine", "chart-line.png"), ("viewPie", "chart-pie.png")]:
            if driver.find_elements(By.ID, button_id):
                driver.find_element(By.ID, button_id).click(); shot(driver, "dcn_analytics", name)

        # Capture each Admin Preferences page after its table/form has rendered.
        admin_pages = [
            ("/admin/preferences", "preferences-overview.png"), ("/admin/users", "users.png"),
            ("/admin/role-defaults", "role-defaults.png"), ("/admin/processes", "processes.png"),
            ("/admin/logs", "logs.png"), ("/admin/site-status", "site-status.png"),
            ("/admin/host-id", "host-id-detail.png"), ("/admin/automations", "automations.png"),
            ("/admin/tracker-timings", "tracker-timings.png"), ("/admin/credentials", "credentials.png"),
            ("/admin/environment-variables", "environment-variables.png"), ("/admin/directories", "directories.png"),
            ("/admin/brand-studio", "brand-studio.png"),
        ]
        for path, name in admin_pages:
            page(driver, path, 60)
            shot(driver, "admin_preferences", name)
    finally:
        try:
            driver.service.stop()
        except Exception:
            pass


if __name__ == "__main__":
    main()
