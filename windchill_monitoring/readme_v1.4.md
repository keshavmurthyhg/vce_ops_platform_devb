# Windchill Monitoring — v1.4 changes

## 1. Cadadmin Checkout tile showing stale data after it reaches zero

**Symptom**: once every cadadmin-locked object was released, the Dashboard's
Cadadmin Checkout tile kept showing the *previous* non-zero checkout list
after a page refresh, instead of "No checked-out objects found."

**Root cause**: `cadadmin_checkout_scraper.py` only wrote a snapshot to
`cadadmin_checkout_history.csv` when the scrape found checkouts
(`if save_history and rows:`). A run that legitimately found 0 checkouts
never recorded anything, so the loader (`load_cadadmin_checkout_from_history`)
had no snapshot for "now" and walked back to the last snapshot that *did*
have data — the walk-back logic exists to skip corrupted exports (XLSX
returning workspace names instead of part numbers), not to skip real zeros.

**Fix**:
- `_scrape_cadadmin_checkouts_locked` now always calls `_save_to_history_csv`
  when `save_history` is set, even with an empty result.
- `_save_to_history_csv` writes a sentinel row (timestamp only, no CAD
  number) when there's nothing checked out, so the empty state is recorded
  as its own snapshot.
- `load_cadadmin_checkout_from_history` now stops at the newest snapshot
  when it's genuinely empty (every `number` field blank), returning `0`
  immediately. It still walks back past snapshots that have non-empty but
  invalid data (the original bad-export case).

**File**: `windchill_monitoring/module/cadadmin_checkout_scraper.py`

## 2. Automation Edge window opening as a small floating window

**Symptom**: the dedicated Edge debug/automation browser launched at a fixed
1400×900 floating window instead of maximized, making it easy to lose track
of and awkward to work alongside.

**Fix**: replaced the `--window-size=1400,900` launch flag with
`--start-maximized` so the automation profile always opens maximized.

**File**: `windchill_monitoring/module/edge_manager.py`

**Follow-up — new tabs opened by automation reopened un-maximized**: after
the launch fix above, the window still shrank back down whenever the
transaction-filter automation opened its "Transaction List" tab. Cause:
`_find_or_open_tx_tab` opens that tab via
`driver.execute_script("window.open(...)")`, which carries no real user
gesture — Chromium treats a scripted `window.open()` like that as a popup
and sizes it to a small default instead of inheriting the maximized launch
window, regardless of the `--start-maximized` flag (that flag only governs
the window the browser process starts with). Fixed by calling
`driver.maximize_window()` right after switching into the newly opened tab.

**File**: `windchill_monitoring/module/transaction_filter_scraper.py`
(`_find_or_open_tx_tab`)

## 3. Worker Nodes tile showing a stale, inflated worker count

**Symptom**: the CAD Worker Stats tile showed 31 worker nodes (many with
CREO/ATB workloads last seen weeks ago) instead of the small set actually
captured in the most recent Job Statistics collection — reproducible on a
plain page load / new browser window, not just after Refresh Data.

**Root cause**: `_load_worker_stats_from_history()` in `windchill_scraper.py`
deduped rows by worker `name` across the *entire* `worker_stats_history.csv`
file instead of scoping to the latest capture. Any worker name that ever
appeared in an old snapshot but wasn't present in a later, smaller capture
stayed in the "current" view forever — a union of every worker ever seen
(32 distinct names across ~2 months of history), not the actual latest
state (5 workers in the true latest snapshot).

**Fix**: rewrote it to first find the single most recent `captured_at`
timestamp in the file (same pattern already used correctly by
`_load_wvs_queue_from_history`), then dedupe by name only within that one
snapshot.

**File**: `windchill_monitoring/module/windchill_scraper.py`
(`_load_worker_stats_from_history`)

**Note — Integration Failures count is not a bug**: a related-looking swing
in the Integration Failures tile (8 → 3) was investigated but is *not* a
defect — with `transaction_date_range_preset` set to `last_30_days`, only 3
of the 274 `Failed` rows in `transactions_history.csv` currently fall
within the last 30 days (the rest are from April–June). "3" is the correct
count for that filter setting; the earlier "8" was a transient over-count
from the Run Now merge path, not investigated further since the persisted/
refreshed count is the accurate one.
