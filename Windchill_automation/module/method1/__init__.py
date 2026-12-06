"""Method 1 adapter for the established product-navigation DCN workflow.

The implementation remains in its proven module; this package gives the UI
methods symmetrical, explicit entry points without moving or rewriting it.
"""

from Windchill_automation.module.wc_change_notice import create_change_notice

__all__ = ["create_change_notice"]
