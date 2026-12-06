"""Method 2 entry point for TEST Windchill."""

from Windchill_automation.module.method2.search_result_dcn import (
    create_change_notice_from_search_results,
)


ENVIRONMENT = "TEST"

__all__ = ["ENVIRONMENT", "create_change_notice_from_search_results"]
