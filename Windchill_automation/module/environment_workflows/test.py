"""TEST Windchill workflow policy (Edge debug port 9223)."""

from Windchill_automation.module.environment_workflows.common import (
    DCN_HISTORY_PATH, DROPDOWN_CONFIG_PATH, field_options, load_products,
    record_created_dcn,
)


ENVIRONMENT = "TEST"
PRODUCT_SOURCE = "workbook"
POST_SUBMIT_COLLECTION = "product_folder_change_objects"
EXCLUDE_DO_NOT_USE_PRODUCTS = False
# TEST now uses the same fresh-control strategy as QA/DEVA. Windchill 13 can
# replace the wizard tab/footer between discovery and click in every tier.
DCT_NAVIGATION_STRATEGY = "reacquire"
DCT_NAVIGATION_RETRIES = 5
