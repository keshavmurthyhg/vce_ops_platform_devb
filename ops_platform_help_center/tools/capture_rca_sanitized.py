"""Capture the requested RCA incident with personal names neutralized in the rendered DOM."""
import os,time
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from capture_screenshots import BASE_URL,_ensure_dir,build_driver,login,wait_ready

d=build_driver()
try:
    login(d,"abc_capture_admin","TmpHelp#2026"); d.set_window_size(1680,1050)
    d.get(BASE_URL+"/report"); wait_ready(d,30)
    d.find_element(By.ID,"incident_number").send_keys("INC109720389"); d.execute_script("loadPreview()")
    WebDriverWait(d,120).until(lambda x:"Preview loaded" in x.find_element(By.TAG_NAME,"body").text)
    d.execute_script("""
      const replacements=[[/Jordan Bingaman/gi,'abc'],[/Keshavamurthy Hg/gi,'xyz'],[/Test User/gi,'abc'],[/TechAuthor\w*/gi,'xyz']];
      const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
      let n; while(n=w.nextNode()){ for(const [p,r] of replacements) n.nodeValue=n.nodeValue.replace(p,r); }
      expandAllZones(); window.scrollTo(0,0);
    """); time.sleep(1)
    d.save_screenshot(os.path.join(_ensure_dir("report"),"incident-INC109720389-results.png"))
    d.execute_script("document.getElementById('previewContainer').scrollIntoView({block:'start'})"); time.sleep(1)
    d.save_screenshot(os.path.join(_ensure_dir("report"),"incident-INC109720389-preview.png"))
    for zone,name in [("problem","incident-INC109720389-problem-detail.png"),("root","incident-INC109720389-root-cause-detail.png"),("resolution","incident-INC109720389-resolution-detail.png"),("references","incident-INC109720389-references-detail.png")]:
        d.execute_script(f"document.getElementById('zone-{zone}').scrollIntoView({{block:'start'}})")
        time.sleep(.8)
        d.save_screenshot(os.path.join(_ensure_dir("report"),name))
finally:
    try:d.service.stop()
    except Exception:pass
