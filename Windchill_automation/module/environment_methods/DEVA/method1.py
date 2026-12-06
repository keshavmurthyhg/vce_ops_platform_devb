"""Method 1 entry point for DEVA Windchill."""

from Windchill_automation.module.wc_change_notice import create_change_notice


ENVIRONMENT = "DEVA"

__all__ = ["ENVIRONMENT", "create_change_notice"]
