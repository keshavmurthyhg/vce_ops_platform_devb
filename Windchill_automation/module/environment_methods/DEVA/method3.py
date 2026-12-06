"""DEVA Method 3: sample released Parts from a product context folder."""

from Windchill_automation.module.environment_methods.QA.method3 import (
    ALLOWED_STATES,
    MAX_OBJECTS,
    collect_random_released_parts,
)

ENVIRONMENT = "DEVA"

__all__ = ["ALLOWED_STATES", "ENVIRONMENT", "MAX_OBJECTS", "collect_random_released_parts"]
