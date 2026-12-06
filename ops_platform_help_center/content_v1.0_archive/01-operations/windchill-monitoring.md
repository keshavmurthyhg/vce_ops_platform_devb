---
title: Windchill Monitoring
---

# Windchill Monitoring

**Category:** Operations · **URL:** `/windchill-monitoring`

Real-time visibility into four Windchill subsystems — Integration Failures, WVS Job Queue, CAD Worker
Stats, and Cadadmin Checkout — via Selenium-driven scraping of the live Windchill UI. A fifth,
ad-hoc **Target Export** report (below) lets anyone with Full Control pull every transaction for a
specific target system and date range straight to Excel, without waiting for the Failures tracker's
own schedule.

![Windchill Monitoring landing page](../../assets/screenshots/windchill_monitoring/windchill-monitoring.png)

## Workflow

```workflow
1. Launch Edge in remote-debug mode (sidebar button, or auto-launched)
2. Click Run Now — scrapes Transactions, WVS Queue, Worker Stats, Cadadmin Checkout in sequence
3. Worker Stats needs one manual step inside Windchill's own WVS Monitor UI first, then Collect Stats
4. Each tracker auto-refreshes on its own interval; export any tracker as CSV from the Reports dock
```

Cadadmin Checkout specifically runs the `cadadmin checked out` saved search, exports to XLSX (falling
back to the on-screen grid if export isn't available), parses it, deletes the downloaded file, and
folds the result into `data/history/`.

## Automation & background

Selenium session on Edge remote-debug **port 9222** (`module/edge_manager.py`, guarded by a
threading lock so only one automation run happens at a time). Default refresh intervals: Transactions
and WVS 60 minutes, Worker Stats and Cadadmin 120 minutes. Debug screenshots/HTML on failure are saved
to `data/debug/cadadmin_search_result_<timestamp>.png/.html` for troubleshooting a broken scrape.

## Alert thresholds

- Worker failure rate above 40%
- WVS Ready queue above 750 and still growing across 3 consecutive refreshes
- A job stuck in Executing for 3+ refreshes

## Settings

Preferences key `"wm"`: master automation switch, `transaction_date_range_days`/preset, per-tracker
enable/interval/pause (worker, cadadmin, transactions, WVS), KPI-click behavior, custom Filtering
rules, Dashboard tile toggles.

## Permissions

Every live-scrape endpoint (Run Now, filter transactions, WVS queue, cadadmin checkout, worker stats,
collect stats) requires **Full Control**. Viewers see only the last admin-written history data; the
UI disables the action buttons for them.

## Icon rail panels

**Dashboard** — the main KPI/tracker view (default landing tab).
![Dashboard rail panel](../../assets/screenshots/windchill_monitoring/rail-dashboard.png)

**Automation** — per-tracker enable/interval/pause controls and the Run Now trigger.
![Automation rail panel](../../assets/screenshots/windchill_monitoring/rail-automation.png)

**Export Reports** — CSV export per tracker.
![Export Reports rail panel](../../assets/screenshots/windchill_monitoring/rail-export-reports.png)

**Module Settings** — TOC into this module's Settings-modal sections — admin only.
![Module Settings rail panel](../../assets/screenshots/windchill_monitoring/rail-module-settings.png)

## Target System Export

A one-off report, separate from the Failures tracker's own scheduled scrape — filter the
Transaction List by target system, date range, and status, then export every matching transaction
to Excel.

![Target Export tab](../../assets/screenshots/windchill_monitoring/tab-target-export.png)

```workflow
1. Switch to the Target Export tab
2. Enter a Target System (e.g. GLOPPS, SPIS, RAPID) — matched against the popup's own Target System field
3. Pick a From/To date range and, optionally, a Status (defaults to All)
4. Click Run & Export to Excel
```

Drives the same Filter Transaction popup as the Failures tracker, but fills in Target System (and
Status, if set) instead of hard-locking Status to Failed. Windchill's grid can return hundreds of
matching objects for a common target system — clicking every expand icon in one burst makes
Windchill silently drop most of them, so this walks the grid in small paced batches (expand a
handful, capture, scroll, repeat) instead. That makes it noticeably slower than the Failures
tracker on a wide match — a few minutes isn't unusual, and progress is logged per batch in
`windchill_monitoring.log` under the `[Export]` prefix.

Matched rows download as an `.xlsx` file and are also upserted (by Transaction ID) into
`data/history/transaction_export_history.xlsx` — a separate rolling history from
`transactions_history.csv`, which only the Failures tracker writes to. Requires **Full Control**,
same as every other live-scrape action on this module.

## Clear Workspace

This module doesn't override the broom icon — it gets the platform's generic behavior (blanks text/
file inputs, resets dropdowns to their first option). See
[UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for details.

## Key files

`windchill_monitoring/windchill_routes.py` · `windchill_monitoring/module/cadadmin_checkout_scraper.py` ·
`windchill_monitoring/module/transaction_filter_scraper.py` ·
`windchill_monitoring/module/transaction_export_scraper.py` ·
`windchill_monitoring/module/wvs_stats_scraper.py` · `windchill_monitoring/module/edge_manager.py` ·
`windchill_monitoring/help/wm_help.py`
