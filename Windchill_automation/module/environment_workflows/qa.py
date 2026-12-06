"""QA Windchill workflow policy (WC QA / Edge debug port 9226)."""

ENVIRONMENT = "QA"
from Windchill_automation.module.environment_workflows.common import (
    DCN_HISTORY_PATH, DROPDOWN_CONFIG_PATH, field_options, load_products,
    record_created_dcn,
)


PRODUCT_SOURCE = "workbook"
POST_SUBMIT_COLLECTION = "product_folder_change_objects"
EXCLUDE_DO_NOT_USE_PRODUCTS = False
# QA's ExtJS wizard rerenders controls more aggressively after Set Attributes.
DCT_NAVIGATION_RETRIES = 5
DCT_NAVIGATION_STRATEGY = "reacquire"
