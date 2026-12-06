"""Read-only diagnostic for open Windchill windows and DCT iframe state."""

import json
import sys

from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.by import By

from Windchill_automation.module.wc_driver import build_driver, set_environment


environment = (sys.argv[1] if len(sys.argv) > 1 else "QA").upper()
set_environment(environment)
driver = build_driver()
snapshot = []
for handle in list(driver.window_handles):
    try:
        driver.switch_to.window(handle)
        driver.switch_to.default_content()
        item = {
            "handle": handle,
            "title": driver.title,
            "url": driver.current_url,
            "body": (driver.execute_script(
                "return document.body ? document.body.innerText : ''"
            ) or "")[:1200],
            "frames": [],
        }
        for index, frame in enumerate(driver.find_elements(By.TAG_NAME, "iframe")):
            metadata = driver.execute_script(
                """
                const frame=arguments[0], rect=frame.getBoundingClientRect();
                const style=getComputedStyle(frame);
                return {id:frame.id||'', name:frame.name||'',
                  displayed:rect.width>0 && rect.height>0 && style.display!=='none' &&
                    style.visibility!=='hidden'};
                """,
                frame,
            )
            frame_item = {
                "index": index,
                **metadata,
            }
            try:
                driver.switch_to.frame(frame)
                frame_item["body"] = (driver.execute_script(
                    "return document.body ? document.body.innerText : ''"
                ) or "")[:2000]
            except WebDriverException as exc:
                frame_item["error"] = str(exc).splitlines()[0]
            finally:
                driver.switch_to.default_content()
            item["frames"].append(frame_item)
        snapshot.append(item)
    except WebDriverException as exc:
        snapshot.append({"handle": handle, "error": str(exc).splitlines()[0]})

print(json.dumps({"environment": environment, "windows": snapshot}, indent=2))
