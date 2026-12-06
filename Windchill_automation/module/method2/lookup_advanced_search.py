"""Method 2 lookup-stage Advanced Search.

Required criteria:
* Keyword = uploaded WTPart numbers
* Type = Part and VolvoPart only
* Context = All Contexts
* no lifecycle State criterion
"""
from __future__ import annotations

from Windchill_automation.module.wc_advanced_search import submit_wtpart_batch_search
from Windchill_automation.module.wc_batch_search import batch_search_wtparts


def submit_lookup_advanced_search(driver, part_numbers, steps):
    """Submit the lookup search with no State restriction."""
    return submit_wtpart_batch_search(driver, part_numbers, steps, state=None)


def run_lookup_advanced_search(
    driver, part_numbers, steps, *, product_name="", progress=None,
):
    """Run lookup, export its XLSX, and compare requested WTParts."""
    return batch_search_wtparts(
        driver,
        part_numbers,
        steps,
        product_name=product_name,
        progress=progress,
        search_submitter=submit_lookup_advanced_search,
    )
