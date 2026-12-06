"""Print visible Advanced Search row cells from an attached environment."""

import json
import sys

from Windchill_automation.module.method2.search_result_dcn import _search_results_section
from Windchill_automation.module.wc_driver import build_driver, set_environment


environment = (sys.argv[1] if len(sys.argv) > 1 else "DEVA").upper()
set_environment(environment)
driver = build_driver()
section = _search_results_section(driver)
rows = driver.execute_script(
    """
    return [...arguments[0].querySelectorAll('.x-grid3-row,.x-grid-row')]
      .map(row => [...row.querySelectorAll('.x-grid3-cell-inner,.x-grid-cell-inner,td')]
        .map(cell => String(cell.innerText || cell.textContent || '').replace(/\s+/g, ' ').trim())
        .filter(Boolean));
    """,
    section,
) if section else []
print(json.dumps({"environment": environment, "rows": rows}, indent=2))
