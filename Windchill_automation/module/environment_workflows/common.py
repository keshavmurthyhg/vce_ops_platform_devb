"""Shared Excel-backed resources used by every Windchill environment."""
from Windchill_automation.module.dcn_history import (
    DCN_HISTORY_PATH,
    record_created_dcn as _record_created_dcn,
)
from Windchill_automation.module.dropdown_config import (
    CONFIG_PATH as DROPDOWN_CONFIG_PATH,
    field_options as _field_options,
    products as _products,
)


def load_products(_driver=None, steps=None):
    """Load the maintained product catalog without opening Windchill."""
    if steps is None:
        steps = []
    values = _products()
    steps.append(
        f"Loaded {len(values)} product(s) from shared dropdown workbook: "
        f"{DROPDOWN_CONFIG_PATH.name}."
    )
    return values


def field_options(template=None, notice_type=None):
    """Load common dropdowns and select reason codes for the DCN stage."""
    return _field_options(template, notice_type)


def record_created_dcn(result, **kwargs):
    """Write every environment's created DCN to the common history workbook."""
    return _record_created_dcn(result, **kwargs)
