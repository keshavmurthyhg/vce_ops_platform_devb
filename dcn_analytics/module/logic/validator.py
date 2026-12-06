import os

from dcn_analytics.module.logic.dcn_history_store import get_history_file_path


# =========================================================
# MASTER DATA FILE (legacy manual-upload fallback)
# =========================================================
DATA_FILE = os.path.join(
    "data",
    "DCN-analytics.xlsx"
)


# =========================================================
# VALIDATE MASTER FILE
# =========================================================
def validate_master_dataset():
    """
    Prefer the automation-maintained history workbook
    (data/history/dcn_analytics_history.xlsx); fall back to the manually
    uploaded data/DCN-analytics.xlsx if the history file doesn't exist yet.
    """

    history_file = get_history_file_path()
    if history_file:
        return history_file

    if not os.path.exists(DATA_FILE):

        raise FileNotFoundError(

            "Master dataset not found:\n"
            "data/DCN-analytics.xlsx"

        )

    return DATA_FILE