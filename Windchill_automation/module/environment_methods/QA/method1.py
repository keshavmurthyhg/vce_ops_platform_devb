"""Method 1 entry point for QA Windchill."""

from Windchill_automation.module.wc_change_notice import create_change_notice


ENVIRONMENT = "QA"

__all__ = ["ENVIRONMENT", "create_change_notice"]
