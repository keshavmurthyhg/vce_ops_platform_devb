"""DEVA Windchill workflow policy (dedicated DEVA Edge session)."""

from Windchill_automation.module.environment_workflows.common import (
    DCN_HISTORY_PATH, DROPDOWN_CONFIG_PATH, field_options, load_products,
    record_created_dcn,
)


ENVIRONMENT = "DEVA"
PRODUCT_SOURCE = "workbook"
POST_SUBMIT_COLLECTION = "product_folder_change_objects"
EXCLUDE_DO_NOT_USE_PRODUCTS = False
DCT_NAVIGATION_RETRIES = 3
DCT_NAVIGATION_STRATEGY = "reacquire"
