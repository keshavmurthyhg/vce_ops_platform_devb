import os
import csv
from datetime import datetime

HISTORY_DIR = "data/history"
os.makedirs(HISTORY_DIR, exist_ok=True)

def _read_existing_headers(file_path):
    """Return the header row of an existing CSV, or [] if unreadable."""
    try:
        # utf-8-sig consumes a legacy BOM instead of returning it as part of
        # the first field name (``\ufeffdate_received``), which otherwise
        # causes the same logical field to be appended as a duplicate column.
        with open(file_path, "r", newline="", encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            return next(reader, [])
    except Exception:
        return []

def _migrate_csv_header(file_path, new_headers):
    """
    Rewrite the file's header line to new_headers when a collector starts
    sending a column that wasn't there before.

    Without this, the header on disk stays stale while newly-appended rows
    (written with the wider fieldnames list) grow an extra column — pandas'
    strict CSV parser then throws "Expected N fields, saw N+1" and the
    caller falls back to loading the file's whole history from scratch
    (or from an older Excel source), silently dropping every column added
    since. New columns are always appended at the end of new_headers (see
    the merge in append_to_historical_log), so existing rows just need
    padding with "" for the columns they predate — anything already written
    since the mismatch appeared is already the full width and passes through
    unchanged.
    """
    tmp_path = file_path + ".tmp"
    with open(file_path, "r", newline="", encoding="utf-8") as src, \
         open(tmp_path, "w", newline="", encoding="utf-8") as dst:
        reader = csv.reader(src)
        writer = csv.writer(dst)
        next(reader, None)  # drop the stale header line
        writer.writerow(new_headers)
        for row in reader:
            if len(row) < len(new_headers):
                row = row + [""] * (len(new_headers) - len(row))
            writer.writerow(row[:len(new_headers)])
    os.replace(tmp_path, file_path)

def append_to_historical_log(tracker_name, data_list):
    """
    Appends data snapshots to a local historical archive cleanly.
    Handles column mismatches by merging existing headers with new ones.
    Fails gracefully if a file lock is present to prevent breaking live UI panels.
    """
    if not data_list:
        return True

    file_path = os.path.join(HISTORY_DIR, f"{tracker_name}_history.csv")
    file_exists = os.path.exists(file_path) and os.path.getsize(file_path) > 0
    current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    try:
        # Stamp every row with the capture time
        flattened_rows = []
        for item in data_list:
            row_copy = item.copy()
            row_copy["capture_timestamp"] = current_time
            flattened_rows.append(row_copy)

        new_keys = list(flattened_rows[0].keys())

        if file_exists:
            existing_headers = _read_existing_headers(file_path)
            # Merge: keep existing columns first, then append any new ones
            headers = existing_headers + [k for k in new_keys if k not in existing_headers]
            if headers != existing_headers:
                _migrate_csv_header(file_path, headers)
        else:
            headers = new_keys

        with open(file_path, "a", newline="", encoding="utf-8") as csvfile:
            writer = csv.DictWriter(
                csvfile,
                fieldnames=headers,
                extrasaction="ignore",  # drop keys not in fieldnames
            )
            if not file_exists:
                writer.writeheader()
            writer.writerows(flattened_rows)

        return True
    except PermissionError:
        # File is open in Excel; skip appending silently so the dashboard can still load data
        print(f"[Warning] '{tracker_name}_history.csv' is locked by Excel. Skipping historical append.")
        return True
    except Exception as e:
        print(f"[Logger Error] Failed to write history log for {tracker_name}: {e}")
        return False
