"""Method 2 generate-stage Advanced Search.

Required criteria:
* Keyword = the lifecycle-routed WTPart numbers retained from lookup
* Type = Part and VolvoPart only
* Context = All Contexts
* State = P - Manufacturing Released when that lifecycle is present;
  unrestricted for the all-In-Work fallback
"""
from __future__ import annotations

from Windchill_automation.module.wc_advanced_search import submit_wtpart_batch_search


MANUFACTURING_RELEASED = "P-MANUFACTURING_RELEASED"


def submit_generate_advanced_search(driver, part_numbers, steps, *, released_only=True):
    """Submit the released subset, or the lifecycle-neutral In-Work fallback."""
    state = MANUFACTURING_RELEASED if released_only else None
    return submit_wtpart_batch_search(driver, part_numbers, steps, state=state)
