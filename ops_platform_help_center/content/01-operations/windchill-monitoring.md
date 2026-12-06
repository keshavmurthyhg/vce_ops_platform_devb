---
title: Windchill Monitoring
---

# Windchill Monitoring

**Category:** Operations · **URL:** `/windchill-monitoring`

Real-time visibility into Windchill subsystems via Selenium-driven scraping of the live Windchill UI:
Integration Failures (Transaction List), WVS Job Queue, CAD Worker Stats, Cadadmin Checkout, Change
Report, Distribution Targets, and ONR Document History — seven trackers run in that fixed order by
the server-side scheduler. An eighth, ad-hoc **Target Export** report (below) lets anyone with Full
Control pull every transaction for a specific target system and date range straight to Excel, without
waiting for the Failures tracker's own schedule.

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
to `data/debug/cadadmin_search_result_<timestamp>.png/.html` (and equivalent `esi_*`/`onr_doc_*`
snapshots per tracker) for troubleshooting a broken scrape.

The server-side scheduler (`wm_scheduler.py`) runs all seven trackers hourly, in a fixed sequence —
Transaction List → WVS Jobs Queue → Worker (Job) Statistics → Cadadmin Checked-Out → Change Report →
Distribution Targets → ONR Document History — each gated behind its own per-tracker `enabled`/
`paused_until` state (Settings, or the Admin Console's [Automations](../06-admin/admin-console.html)
page), not just the module's master switch. **Opening or reloading the dashboard never triggers
Selenium** — it only reads the last-saved history CSVs; a client-side scheduler that used to
auto-fire trackers a few minutes after page load is not used (it ran uncoordinated
alongside the server scheduler, which is what made "the page seems to trigger automation" look true).
The explicit **Run Now** button still bypasses every enabled/pause flag deliberately, so a paused
environment can still be run on demand.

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

## Dashboard Page 2

Use the right carousel arrow or the second dashboard dot to move from the core health dashboard to
Page 2. Page 2 consolidates **Change Report**, **Distribution Targets / Pending ESI**, and **ONR
Document History** into three KPI tiles and their corresponding recent-history cards. Selecting a
tile opens that tracker's full table without running automation.

![Windchill Monitoring dashboard Page 2](../../assets/screenshots/windchill_monitoring/dashboard-page-2.png)

### KPI chips and detail tables

The KPI chips summarize the most recent persisted history; selecting one opens its table and does
not launch Edge. Page 1 covers Transactions, WVS Queue, Worker Statistics and Cadadmin Checkout.
Page 2 covers Change Report failures, Pending ESI/Distribution Targets and ONR history.

| KPI | Meaning | How to read the detail table |
|---|---|---|
| Failed Transactions | Failed integration transactions in the active period | Start with transaction/object ID, then target, failure time and message; repeated object IDs may represent retries |
| WVS Queue | Current queue counts/state | Compare Ready, Executing and Failed with prior samples; one high snapshot is less significant than a growing trend |
| Worker Statistics | Success/failure/busy measures from worker history | Use capture time to compare like-for-like samples; failure percentage is failed divided by total, not failed jobs across all time |
| Cadadmin Checkout | Objects returned by the saved search | Use number/name, owner and checkout timestamp to decide whether checkout is expected or stale |
| Change Report | Failed change-report items captured by the tracker | Read identifier, state/status and captured/created time; selecting the chip opens rows, it does not rerun the search |
| Pending ESI / Distribution Targets | Transactions awaiting or failing target distribution | Follow DCN/transaction ID to target and status; apply Page 2 target/date filters to isolate one destination |
| ONR History | Latest document-version/cache-update observations | Read version and modified time chronologically; use the gap report for missed business-day cadence |

If a chip is populated but its table is empty, clear Page 2/date/target filters and confirm the
configured row limit. If both are empty, check the tracker timestamp and history file before using
Run Now. The explicit run is a live Windchill action and requires Full Control.

The **Page 2 Filters** rail panel filters the already-collected Failed and Pending ESI history by
created-date preset or custom From/To dates and by distribution target. **Apply** refreshes the
visible Page 2 cards and tables from local history; **Clear** returns to all Page 2 records. These
filters do not start Edge or invoke Windchill automation.

![Windchill Monitoring Page 2 filters](../../assets/screenshots/windchill_monitoring/rail-page-2-filters.png)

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

## ONR Document History

Tracks a single recurring cache-update job's version history, reached via **"View All"** from its
dashboard card. The scraper targets the grid's stable container ID and reads each cell's own
`x-grid3-td-<field>` class directly. Because the
underlying grid only ever renders ~25 rows at a time (an ExtJS buffered grid), the scraper scrolls and
merges newly-revealed rows until it has 30 days of history, the grid is exhausted, or a safety ceiling
is hit — logged per scroll in `windchill_monitoring.log`.

**Cache Update Gaps report** on the detail page: a max-gap headline stat plus a table of every
gap of 2+ **business days** (weekends excluded) over the last 30 days, so a routine Friday→Monday gap
isn't flagged. The dashboard card's own staleness alert is no longer a fixed hours threshold — it's
computed from this doc's own recent update-to-update gaps (weekday business hours only) and fires once
the current silence exceeds 3× the median gap, since this job's real cadence is 1–4 days, not hours.
(The previous "ONR Doc Version" KPI card was removed — only whether the job is still alive is
operationally useful, not the version number itself.)

Change Report and Distribution Targets scrape as part of the same seven-tracker sequence but have a
known, not-yet-fixed timing issue (results sometimes don't finish capturing before the browser process
closes) — flagged for a future pass.

## Clear Workspace

This module doesn't override the broom icon — it gets the platform's generic behavior (blanks text/
file inputs, resets dropdowns to their first option). See
[UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for details.

## Key files

`windchill_monitoring/windchill_routes.py` · `windchill_monitoring/module/cadadmin_checkout_scraper.py` ·
`windchill_monitoring/module/transaction_filter_scraper.py` ·
`windchill_monitoring/module/transaction_export_scraper.py` ·
`windchill_monitoring/module/wvs_stats_scraper.py` · `windchill_monitoring/module/edge_manager.py` ·
`windchill_monitoring/module/onr_doc_history_scraper.py` ·
`windchill_monitoring/module/esi_transaction_admin_scraper.py` ·
`windchill_monitoring/module/wm_scheduler.py` · `windchill_monitoring/help/wm_help.py`
