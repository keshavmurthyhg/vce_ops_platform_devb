"""Method 2 entry point for DEVA Windchill."""

from Windchill_automation.module.method2.search_result_dcn import (
    create_change_notice_from_search_results,
)


ENVIRONMENT = "DEVA"

__all__ = ["ENVIRONMENT", "create_change_notice_from_search_results"]
