# Operations Center and Windchill Monitoring Trackers

This is the consolidated implementation record and operating guide for tracker work completed in Operations Center and Windchill Monitoring (WM) through 30 September 2026. It describes current behavior; Git history remains the source for commit-level detail.

## Shared tracker behavior

- Tracker configuration is preference-driven. Administrators can enable or disable trackers, set interval and start-time anchors, pause and resume trackers, and use a module-wide automation switch.
- Recurring collection is owned by server-side schedulers. Dashboard tabs display and control state but do not own the recurring schedule.
- Live Windchill work is serialized through a shared browser lock so concurrent Selenium workflows cannot corrupt one another.
- Successful runs persist per-tracker completion timestamps. Dashboards poll this lightweight state so scheduler runs and runs from other tabs appear without a reload. Failed or skipped attempts do not overwrite the last successful completion.
- Tracker data is retained under `data/history/` and reloaded on startup. Latest valid snapshots feed dashboards while history remains available for trends, filtering, reporting, and fallback behavior.
- KPI chips are counters and table filters. Counts use the complete loaded tracker dataset; selecting a category shows that category, and selecting Total (or the active chip again) restores all rows.
- Automation controls and editable tracker timings are available in the administration area as well as the detailed module settings.

## Operations Center

### Trackers

| Tracker | Source and persistence | Current behavior |
| --- | --- | --- |
| Support Emails | Outlook to `data/history/support_emails_history.csv` | Collects support mail, identifies action-required items, and supports date-range collection, custom filters, reports, and scheduled/manual runs. |
| PROD Failures | Outlook alerts to `data/history/integration_failures_history.csv` | Parses server/environment details, applies editable mappings, reclassifies historical rows after mapping changes, and reads full history before deduplication and display limiting. |
| SNOW Incidents | ServiceNow API or `data/Snow.xlsx` fallback | Loads incidents with status, priority, assignment, group, and date filters. |
| Azure Bugs / Stories | Azure DevOps collection or CSV fallback | Loads shared Azure data with type, status, creator, and group filters while observing the upstream collection limit. |
| PTC Cases | PTC export in `data/Ptc.csv` | Loads case status and ownership data with grouped status KPIs and filterable tables. |

### Work completed

- Built the unified dashboard with tracker tiles, recent-item cards, detail tables, inline search, sortable views, and per-user tile visibility.
- Added exact KPI filtering over full tracker data. Section defaults no longer hide a category explicitly selected from a KPI, while Total clears tracker, group, and date defaults.
- Corrected KPI counts for support actions, failure environments, and PTC statuses, including DEVA/DEVC grouping and Cancelled/Canceled variants.
- Added per-tracker output filters, date presets, environment/server filters, editable server mappings, report/alert preferences, and configurable record limits.
- Added manual and scheduled Outlook collection, optional Excel Power Query refresh, file upload/fallback paths, daily/weekly/summary/date-range reports, digests, and CSV/Excel export.
- Added shared successful-completion timestamps and synchronization between server schedules and open tabs.
- Added rotating logs for collection counts, preference and mapping changes, uploads, reports, and exceptions.

## Windchill Monitoring

### Trackers and views

| Tracker or view | Source and persistence | Current behavior |
| --- | --- | --- |
| Integration Failures / Transaction List | Windchill scrape to `transactions_history.csv` | Captures failed transactions, groups targets in KPI chips, supports click-to-open lookup, and preserves fallback/report history. |
| WVS Queue | Live WVS queue to `wvs_queue_history.csv` plus snapshot counts | Tracks Ready, Executing, Failed, and successful states and detects growing queues and stuck executing jobs. |
| Worker Nodes | WVS Job Statistics to `worker_stats_history.csv` | Captures the current worker snapshot and performance/failure metrics without accumulating stale workers. |
| Cadadmin Checkout | Saved search/XLSX to `cadadmin_checkout_history.csv` | Validates complete snapshots, retains the previous good snapshot on failure, records valid zero-result snapshots, deletes temporary downloads, and preserves source timezone labels. |
| Failed ESI Change Report | ESI administration scrape to `change_report_history.csv` | Shows failed change notices and linked DCN/part identifiers. |
| Pending Distribution Targets | ESI administration scrape to `distribution_target_history.csv` | Shows pending ESI transactions with state/status styling and linked identifiers. |
| Target System Export | Ad-hoc scrape to `transaction_export_history.xlsx` | Filters by target, date, and status, walks large grids in batches, exports XLSX, and keeps separate rolling history. |

### Work completed

- Added server-side scheduling, manual full runs, independent tracker enable/pause/interval controls, editable scrape timings, and permission-aware automation controls.
- Added shared automation locking, Edge debug-session management, reachability checks, and maximization for automation-opened windows.
- Added per-tracker successful-completion state, in-flight polling, cross-tab synchronization, and accurate tracker-specific footers.
- Added current-snapshot history semantics for workers and cadadmin, including empty snapshots and fallback to the last valid data.
- Added clickable KPI filters for target systems, worker queues, WVS states, and totals. Counts use full data rather than only visible DOM rows.
- Added Windchill lookup links for transaction, DCN, and part identifiers, including ESI page-two cards and tables.
- Added target-system export, ESI change-report and distribution-target views, CSV exports, cards, status styling, alert thresholds, and debug artifacts for complex scrapes.
- Added per-tracker output filters and per-account tile visibility while restricting live automation settings to authorized users.

## Operations and troubleshooting

- Operations Center log: `operations_center/logs/operations_center.log`.
- WM log: `windchill_monitoring/logs/windchill_monitoring.log`.
- A stale footer can mean the tracker is disabled, paused, not due, or its latest attempt failed. Footers intentionally represent successful completion, not attempt time.
- Operations Center Outlook collectors require Outlook installed and signed in on the host. WM live collectors require a reachable Edge remote-debug session authenticated to Windchill.
- A wider Operations Center date range may also require a larger records limit so older history reaches the browser.
- WM live-scrape failures retain saved history. Use module logs and `data/debug/` artifacts to investigate browser, frame, and download issues.

## Primary implementation locations

- Operations Center: `operations_center/operations_center_routes.py`, `operations_center/module/ops_scheduler.py`, `operations_center/templates/operations_center.html`, `operations_center/statics/operations_center.js`, and `operations_center/help/ops_help.py`.
- WM: `windchill_monitoring/windchill_routes.py`, `windchill_monitoring/module/wm_scheduler.py`, `windchill_monitoring/module/wm_run_state.py`, the WM templates/statics, and `windchill_monitoring/help/wm_help.py`.
- Shared timing preferences: `common/tracker_timing_preferences.py`.
