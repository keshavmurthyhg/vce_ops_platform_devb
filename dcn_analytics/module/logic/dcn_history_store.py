"""
dcn_history_store.py

Maintains the merged, deduplicated DCN history workbook that the DCN
Analytics automation writes into (data/history/dcn_analytics_history.xlsx).

Unlike WM's append-only snapshot history (which keeps every timestamped
capture), this store keeps exactly one row per DCN "Number" — every
automation run merges its freshly exported rows on top of what's already on
disk and rewrites the whole file, so it stays a single clean, duplicate-free
dataset no matter how many times DCN_Yesterday/DCN_Today/DCN_25Aug2023-
30Aug2027 overlap.
"""
import os
import re
import time

from common.logger import setup_logger

log = setup_logger("dcn_analytics")

HISTORY_DIR = os.path.join("data", "history")
HISTORY_FILE = os.path.join(HISTORY_DIR, "dcn_analytics_history.xlsx")


def get_history_file_path():
    """Return the history workbook path if it exists and has data, else None."""
    if os.path.exists(HISTORY_FILE) and os.path.getsize(HISTORY_FILE) > 0:
        return HISTORY_FILE
    return None


def _load_existing():
    import pandas as pd
    if not get_history_file_path():
        return pd.DataFrame()
    try:
        return pd.read_excel(HISTORY_FILE)
    except Exception as e:
        log.error(f"Could not read existing history file: {e}", exc_info=True)
        return pd.DataFrame()


def _numeric_dcn(value):
    """Return the numeric portion of a valid WC DCN, otherwise None."""
    match = re.fullmatch(r"(\d+)WC", str(value).strip().upper())
    return int(match.group(1)) if match else None


def _save_when_available(dataframe, wait_seconds=300, poll_seconds=2):
    """Pause on an Excel lock and resume automatically after it is closed."""
    deadline = time.monotonic() + max(0, wait_seconds)
    message_logged = False
    while True:
        try:
            dataframe.to_excel(HISTORY_FILE, index=False)
            if message_logged:
                log.info("History workbook is available again; automation is continuing.")
            return
        except PermissionError:
            if not message_logged:
                log.warning(
                    "Close the open Excel workbook dcn_analytics_history.xlsx "
                    "to continue. The automation is paused and will resume automatically."
                )
                message_logged = True
            if time.monotonic() >= deadline:
                raise
            time.sleep(max(0.1, poll_seconds))


def merge_and_save(
    rows,
    authoritative_range=False,
    lock_wait_seconds=300,
    lock_poll_seconds=2,
):
    """
    Merge freshly-scraped `rows` (list of dict, must include "Number") into
    the history workbook. New data wins on duplicate Numbers (a DCN's State/
    Name can change between runs). Rewrites the file clean — no duplicates.

    Returns the count of genuinely new DCN numbers added by this merge, or
    None if the write itself failed (e.g. the workbook is open in Excel) —
    callers must treat None as "nothing was actually saved", not as zero
    new rows, so a locked file doesn't get silently reported as success.
    """
    import pandas as pd

    if not rows:
        return 0

    new_df = pd.DataFrame(rows)
    if "Number" not in new_df.columns or new_df.empty:
        return 0
    new_df = new_df[new_df["Number"].astype(str).str.strip() != ""]
    if new_df.empty:
        return 0

    existing_df = _load_existing()
    existing_numbers = set(existing_df["Number"].astype(str)) if not existing_df.empty else set()
    new_numbers = set(new_df["Number"].astype(str))
    added_count = len(new_numbers - existing_numbers)

    removed_count = 0
    if existing_df.empty:
        combined = new_df
    elif authoritative_range:
        exported_numbers = new_df["Number"].map(_numeric_dcn).dropna()
        if exported_numbers.empty:
            log.error(
                "Authoritative history reconciliation rejected: "
                "export has no valid WC DCNs."
            )
            return None

        range_min = int(exported_numbers.min())
        range_max = int(exported_numbers.max())
        existing_numeric = existing_df["Number"].map(_numeric_dcn)
        in_export_range = existing_numeric.between(range_min, range_max)
        removed_count = int(in_export_range.sum())
        combined = pd.concat(
            [existing_df.loc[~in_export_range], new_df],
            ignore_index=True,
        )
    else:
        combined = pd.concat([existing_df, new_df], ignore_index=True)

    # Keep the most-recently-scraped row for any repeated Number.
    combined = combined.drop_duplicates(subset=["Number"], keep="last")
    combined = combined.sort_values(by="Number", kind="stable").reset_index(drop=True)

    os.makedirs(HISTORY_DIR, exist_ok=True)
    try:
        _save_when_available(combined, lock_wait_seconds, lock_poll_seconds)
        reconciliation = (
            f", reconciled {removed_count} prior row(s) in authoritative range"
            if authoritative_range else ""
        )
        log.info(
            f"History saved: {len(combined)} total row(s), {added_count} new this run"
            f"{reconciliation}."
        )
    except PermissionError:
        log.warning("History file locked (Excel open?) — skipping save.")
        return None
    except Exception as e:
        log.error(f"History save error: {e}", exc_info=True)
        return None

    return added_count
