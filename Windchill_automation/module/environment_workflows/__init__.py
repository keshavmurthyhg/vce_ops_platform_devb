"""Resolve environment-specific Windchill workflow behavior."""
from importlib import import_module


_SUPPORTED = {"TEST": "test", "QA": "qa", "DEVA": "deva"}


def workflow_for(environment=None):
    if not environment:
        from Windchill_automation.module.wc_driver import get_active_environment
        environment = get_active_environment().get("environment", "TEST")
    key = str(environment or "TEST").strip().upper()
    module_name = _SUPPORTED.get(key, "test")
    return import_module(
        f"Windchill_automation.module.environment_workflows.{module_name}"
    )
