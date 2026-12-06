"""Resolve a WC automation method for a specific Windchill environment.

Environment packages are intentionally explicit so TEST, QA, and DEVA can
diverge safely when their Windchill UI behaviour differs.  Each package owns
both supported creation methods while the shared implementations remain the
default behind those adapters.
"""

from importlib import import_module


SUPPORTED_ENVIRONMENTS = ("TEST", "QA", "DEVA")
SUPPORTED_METHODS = ("method1", "method2", "method3")


def method_for(environment, method):
    """Return the environment-specific module for ``method``.

    Unknown environments deliberately use TEST, matching the existing
    environment workflow policy.  Invalid method names are rejected instead
    of silently running a different DCN creation path.
    """
    environment_key = str(environment or "TEST").strip().upper()
    if environment_key not in SUPPORTED_ENVIRONMENTS:
        environment_key = "TEST"

    method_key = str(method or "").strip().lower()
    if method_key not in SUPPORTED_METHODS:
        raise ValueError(
            f"Unknown WC automation method '{method}'. "
            f"Valid options: {', '.join(SUPPORTED_METHODS)}"
        )

    return import_module(
        f"Windchill_automation.module.environment_methods."
        f"{environment_key}.{method_key}"
    )


def change_task_for(environment=None):
    """Return the isolated Change Task UI implementation for one tier."""
    if environment is None:
        from Windchill_automation.module.wc_driver import get_active_environment
        environment = get_active_environment().get("environment", "TEST")
    environment_key = str(environment or "TEST").strip().upper()
    if environment_key not in SUPPORTED_ENVIRONMENTS:
        environment_key = "TEST"
    return import_module(
        f"Windchill_automation.module.environment_methods."
        f"{environment_key}.change_task"
    )


__all__ = [
    "SUPPORTED_ENVIRONMENTS", "SUPPORTED_METHODS", "change_task_for", "method_for",
]
