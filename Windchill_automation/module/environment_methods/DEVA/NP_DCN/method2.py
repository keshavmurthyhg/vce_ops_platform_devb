"""DEVA Stage NP adaptation of the Method 2 search-results workflow."""

from Windchill_automation.module.method2.search_result_dcn import (
    create_change_notice_from_search_results as _create_method2,
)


ENVIRONMENT = "DEVA"
RELEASE_TARGET = "Non Production"


def create_change_notice_from_search_results(*args, **kwargs):
    """Create a DEVA NP DCN without revising any WTPart."""
    kwargs["np_stage"] = True
    return _create_method2(*args, **kwargs)


__all__ = [
    "ENVIRONMENT", "RELEASE_TARGET", "create_change_notice_from_search_results",
]
