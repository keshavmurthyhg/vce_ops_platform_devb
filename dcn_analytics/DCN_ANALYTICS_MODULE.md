# DCN Analytics Module

Last updated: 30 September 2026

This document is the design, implementation, operations, and change-tracking
reference for the complete DCN Analytics module. Keep it current whenever the
module's UI, API, data rules, automation, storage, configuration, or external
dependencies change.

## 1. Purpose and scope

DCN Analytics detects gaps in Windchill Design Change Notice (DCN) numbering and
presents those gaps as daily detail, monthly trends, a month-by-year pivot, and
summary KPIs. It supports both manually uploaded Excel data and automated
Windchill saved-search collection.

The module owns:

- DCN source-data validation and normalization.
- Missing-number detection and daily/monthly aggregation.
- Dashboard rendering, filtering, downloads, and contextual help.
- Windchill saved-search automation through the shared Edge debug session.
- A deduplicated history workbook with one current row per DCN number.
- DCN-specific schedules, saved-search names, filters, and timing preferences.

## 2. Runtime entry points

The module can run in two configurations:

| Mode | Entry point | URL/port |
| --- | --- | --- |
| Integrated platform | Root `app.py` registers `dcn_analytics_bp` and `dcn_help_bp` | `/dcn-analytics` on the platform port |
| Standalone | `python dcn_analytics/app.py` | Redirects `/` to `/dcn-analytics`; port `5009` |

Importing `dcn_analytics_routes.py` starts the scheduler through the idempotent
`start_scheduler()` call. The scheduler therefore starts in either deployment
mode and runs in a daemon thread inside the Flask process.

## 3. Architecture

```text
Browser / DCN Analytics page
  |
  +-- dashboard, filters, uploads, downloads, preferences, manual runs
  v
dcn_analytics_routes.py (Flask blueprint)
  |
  +-- dashboard_service.py
  |     +-- validator.py chooses the active workbook
  |     +-- analytics_engine.py builds summaries, pivot, chart, and KPIs
  |           +-- dcn_parsers.py normalizes dates and DCN numbers
  |
  +-- dcn_scheduler.py (60-second IST schedule loop)
  |     +-- dcn_saved_search_scraper.py
  |           +-- shared Windchill Edge/cadadmin helpers
  |           +-- dcn_history_store.py
  |
  +-- common preferences, custom filters, logger, timing preferences
  |
  +-- dcn_analytics_help.py (help-content API)
```

### Responsibility map

| File | Responsibility |
| --- | --- |
| `app.py` | Standalone Flask application and blueprint registration |
| `dcn_analytics_routes.py` | Page and JSON routes, uploads, filters, exports, automation controls |
| `templates/dcn_analytics.html` | Module page, rail panels, settings extensions, toolbar, tables, chart canvas |
| `statics/dcn_analytics.js` | Dashboard client, chart/table rendering, filters, upload/download actions, help loader, preference UI |
| `statics/dcn_analytics.css` | Dashboard layout, component styling, theme overrides, help states |
| `module/services/dashboard_service.py` | End-to-end dashboard response assembly |
| `module/logic/validator.py` | Active source-workbook selection |
| `module/logic/analytics_engine.py` | Summary, chart, pivot, KPI, and refresh-time calculations |
| `module/utils/dcn_parsers.py` | Created-date and DCN-number normalization; sequence-validity boundary |
| `module/logic/dcn_history_store.py` | History merge, deduplication, reconciliation, and persistence |
| `module/logic/dcn_saved_search_scraper.py` | Windchill saved-search navigation, XLSX export, parsing, cleanup, and merge |
| `module/logic/dcn_scheduler.py` | IST-based recurring jobs and default automation preferences |
| `help/dcn_analytics_help.py` | Eight help topics and `/api/help/dcn-analytics` |

## 4. Data sources and persistence

### Active dashboard source

`validate_master_dataset()` selects the source in this order:

1. `data/history/dcn_analytics_history.xlsx`, when it exists and is non-empty.
2. `data/DCN-analytics.xlsx`, the legacy/manual-upload fallback.
3. A `FileNotFoundError` if neither source exists.

Once the history workbook exists, a manual upload still overwrites the fallback
file but does not supersede the history workbook. This precedence is important
when diagnosing an upload that appears not to alter the dashboard.

### Expected source fields

The analytics path requires at least:

| Field | Use |
| --- | --- |
| `Number` | DCN identifier; valid analytics values match `digits + WC` |
| `Created On` | Source timestamp used to assign a detected gap to a date |
| `capture_timestamp` | Optional automation timestamp used for “Data refreshed” |

Automated XLSX parsing preserves all exported Windchill columns, adds
`capture_timestamp`, and retains only rows with a non-empty `Number`.

### History-store rules

- Storage: `data/history/dcn_analytics_history.xlsx`.
- Identity: exact `Number` value.
- Ordinary `today` and `yesterday` runs merge new rows over existing rows;
  the newest exported row wins for duplicates.
- A `full_range` run is authoritative within the minimum-to-maximum valid WC
  number range in that export. Existing rows in that numeric range are replaced
  by the new export, allowing records removed from the authoritative result to
  disappear from history.
- Rows outside the authoritative numeric range remain untouched.
- The final workbook is deduplicated and sorted by `Number`.
- A locked/unwritable workbook makes `merge_and_save()` return `None`; callers
  report the run as failed rather than falsely reporting zero new rows.
- The temporary XLSX in the user's Downloads directory is deleted after parsing.

## 5. Analytics rules

### Normalization

1. Remove literal `CET` and `CEST` text from `Created On`, then parse invalid
   values as null.
2. Normalize `Number` to uppercase and accept only `^\d+WC$`.
3. Extract the numeric component into integer `DCN_NUM`.
4. Drop rows missing a valid created date or DCN number.
5. Exclude records before `25-Aug-2023 12:42:00`. This boundary removes known
   pre-fix Windchill numbering jumps that would otherwise appear as false gaps.
6. Sort by numeric DCN number.

### Gap detection

The active dashboard engine compares every adjacent numeric DCN pair. A
difference of one or less is ignored; larger differences generate every missing
number between the pair. The gap is assigned to the earlier DCN's created date.

`dcn_parsers.detect_missing_dcns()` also exposes a separate helper with a default
`max_gap=5`, but the dashboard's `build_daily_summary()` currently does not apply
that maximum-gap limit. This distinction must be preserved or deliberately
resolved when refactoring.

### Aggregations

- Daily rows group all gaps assigned to the same day and show newest days first.
- Monthly chart data contains January through December and one dataset per year
  present in the filtered summary.
- Monthly pivot data uses the same monthly/year aggregation as the chart.
- Bar and line charts show monthly values per year.
- Pie mode sums each year's monthly values into annual totals.

### KPI meanings as currently implemented

| KPI | Meaning |
| --- | --- |
| `total_missing` | Sum of `Sequence Skipped` over the active summary |
| `current_month` | `Sequence Skipped` from the newest daily row; despite the name, it is not a complete current-month total |
| `latest_dcn` | Missing DCN list from the newest daily row |
| `last_updated` | Date of the newest detected gap |
| `data_refreshed_at` | Latest `capture_timestamp`, converted from host IST to DST-aware Europe/Berlin time |

Manual-upload workbooks without `capture_timestamp` display `-` for the data
refresh time.

## 6. User interface

### Main workspace

- KPI rail panel: total, current/latest-row count, latest missing DCNs, latest gap date.
- Filter rail panel: no filter, inclusive date range, selected years, or a quick
  lookback of 7, 30, 90, or 365 days.
- Download rail panel: full dashboard, monthly pivot, and daily detail workbooks.
- Toolbar: refresh, upload Excel, run `DCN_Today`, and display data-refresh time.
- Main chart: bar, line, or yearly pie view using Chart.js.
- Daily Skipped Summary: date, skipped count, and missing DCN numbers.
- Monthly Pivot Summary: fixed visible columns for 2023 through 2026 plus totals.

Quick lookbacks are anchored to the newest gap date in the active summary, not
the current system date. Date-range end values are inclusive.

### Settings

The module contributes three settings sections:

- Automation: master schedule enable, scheduled-job toggles/times/names,
  on-demand job name/run button, and Edge debug launcher.
- Tracker Timings: configurable Selenium/search/download waits from the shared
  tracker-timing preference service.
- Filtering: user-defined `contains`, `does not contain`, `equals`, and `does not
  equal` rules.

Settings navigation is presented to administrators. The automation and filtering
section markup exists outside the admin conditional, so authorization must remain
enforced consistently by the shared settings shell and server-side access model.

Custom filters are applied only to `daily_summary` after the built-in date/year
filter calculation. They do not currently recalculate chart, pivot, or KPI data.
The baseline dashboard endpoint also does not apply these custom filters.

### Help modal

The shared platform help shell loads DCN content from
`GET /api/help/dcn-analytics`. The module JavaScript owns one global,
authoritative `loadModuleHelpData()` implementation and handles loading, empty,
success, malformed-topic-array, and HTTP-error states. Topic bodies are trusted
server-owned HTML; module and topic titles use `textContent`.

## 7. HTTP API

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/dcn-analytics` | Render the module page |
| `GET` | `/api/dcn-analytics/dashboard` | Return baseline KPI, daily, pivot, and chart data |
| `POST` | `/api/dcn-analytics/upload` | Overwrite `data/DCN-analytics.xlsx` with `.xlsx` or `.xls` upload |
| `GET` | `/api/dcn-analytics/download/monthly` | Generate monthly-pivot XLSX |
| `GET` | `/api/dcn-analytics/download/daily` | Generate daily-summary XLSX |
| `GET` | `/api/dcn-analytics/download/full-dashboard` | Generate styled two-sheet dashboard XLSX with an embedded bar chart |
| `POST` | `/api/dcn-analytics/apply-filters` | Apply built-in filters and daily custom filters |
| `GET` | `/api/dcn-analytics/automation/preferences` | Load merged DCN preferences |
| `POST` | `/api/dcn-analytics/automation/preferences` | Merge and save DCN preferences |
| `POST` | `/api/dcn-analytics/automation/run/<job_key>` | Run `today`, `yesterday`, or `full_range` immediately |
| `POST` | `/api/dcn-analytics/launch-edge` | Ensure the shared Edge debug session is available on port 9222 |
| `GET` | `/api/help/dcn-analytics` | Return help-modal title and topics |

Dashboard service failures are represented by `success: false` response bodies.
Automation and filter routes additionally use HTTP 4xx/5xx status codes for
invalid jobs and runtime failures.

## 8. Automation design

### Jobs

| Key | Default saved search | Schedule behavior |
| --- | --- | --- |
| `yesterday` | `DCN_Yesterday` | Weekdays at configured IST hour/minute; once per date |
| `full_range` | `DCN_25Aug2023-30Sep2027` | Monthly on configured day 1-28; missed occurrences run when the app returns; once per month |
| `today` | `DCN_Today` | On demand only |

Saved-search names are preferences, so Windchill search renames can be handled
without code changes. Code defaults are used only when a preference is absent.

### Scheduler

- Clock: fixed IST (`UTC+05:30`).
- Tick interval: 60 seconds.
- Master and per-job enable flags are read fresh on every tick.
- `last_run_date` prevents duplicate weekday runs.
- `last_run_month` prevents duplicate monthly runs.
- A missed weekday or monthly occurrence runs on the first scheduler tick after
  the Flask process becomes available again.

### Scrape flow

1. Load per-tracker timing values.
2. Ensure and attach to the shared Edge automation profile on port 9222.
3. Navigate to the Windchill home page.
4. Expand Navigator search and locate the configured saved search.
5. Wait for results and save a debug snapshot.
6. Invoke the shared results-table XLSX export action.
7. Monitor the user's Downloads directory for a new workbook for up to the
   configured timeout (default code timeout is 15 minutes).
8. Parse rows and add a capture timestamp.
9. Delete the downloaded workbook.
10. Merge into history; use authoritative reconciliation for `full_range`.

The scraper depends on Windchill Monitoring's Edge manager and cadadmin checkout
helpers. Changes to those shared private helpers can therefore affect DCN
automation.

## 9. Preferences and timing configuration

Primary preferences are stored at `data/preferences/dcn_preferences.json` and
merged through `common.utils.preferences` against `DCN_DEFAULTS`. The structure
contains:

```json
{
  "automation": {
    "master_enabled": false,
    "jobs": {
      "yesterday": {
        "enabled": true,
        "trigger_hour": 14,
        "trigger_minute": 45,
        "last_run_date": "YYYY-MM-DD",
        "saved_search_name": "DCN_Yesterday"
      },
      "full_range": {
        "enabled": true,
        "trigger_day": 1,
        "trigger_hour": 3,
        "trigger_minute": 40,
        "last_run_month": "YYYY-MM",
        "saved_search_name": "DCN_25Aug2023-30Sep2027"
      },
      "today": {
        "saved_search_name": "DCN_Today"
      }
    }
  },
  "custom_filters": []
}
```

The values above reflect the tracked configuration on the document date; UI
hour controls currently expose hours only, while minute values may remain in the
stored preference data. Timing groups `dcn_yesterday`, `dcn_today`, and
`dcn_full_range` are defined in `common/tracker_timing_preferences.py`.

## 10. Downloads

- Monthly export: a plain `Monthly Pivot Summary` worksheet.
- Daily export: a plain `Daily Skipped Summary` worksheet; internal `Total DCNs`
  is dropped when present.
- Full dashboard: styled `Dashboard` and `Daily Skipped Details` worksheets,
  frozen headers, hidden unused space, monthly totals, and an openpyxl bar chart.
- Download filenames contain `DDMonYYYY_HHMM` local-server timestamps.
- Current full-dashboard and UI pivot columns are explicitly designed for
  2023-2026; future years require a coordinated UI/export update.
- Downloads use baseline data, not the browser's currently selected filters.

## 11. Logging, diagnostics, and failure handling

- Logger name: `dcn_analytics` via `common.logger.setup_logger`.
- Operational log: `dcn_analytics/logs/dcn_analytics.log` under the common logger
  convention; rotation is handled centrally.
- Automation captures Windchill result-page debug snapshots through the shared
  cadadmin helper.
- Expected failure cases include missing source workbooks, missing columns,
  invalid uploads, unavailable Edge debug session, missing saved search, zero
  results, export timeout, closed Selenium session, and a locked history file.
- A zero-result saved search is a successful automation result with zero rows.

## 12. Dependencies

Key Python/runtime dependencies:

- Flask for page/API routing.
- pandas for workbook ingestion and aggregation.
- openpyxl for parsing and generated Excel reports.
- Selenium plus Microsoft Edge remote debugging for Windchill automation.
- Chart.js from jsDelivr for browser chart rendering.
- Shared platform modules for authentication/layout, logging, preferences,
  custom filters, timing controls, status UI, Edge management, and Windchill
  navigation/export helpers.

The Chart.js CDN is a runtime network dependency unless the asset is later
vendored into the platform.

## 13. Testing and verification

The current dedicated automated test is:

- `tests/test_dcn_full_range_export.py`: confirms the full-range tracker has all
  shared export-menu timing keys.

Minimum verification after a module change:

1. Run Python compile checks for modified Python files.
2. Run `node --check dcn_analytics/statics/dcn_analytics.js`.
3. Exercise the dashboard and help endpoints with a Flask test client.
4. Test missing, empty, malformed, and representative history workbooks.
5. Compare daily totals, monthly pivot, chart series, and KPIs from the same data.
6. Verify each filter type and reset behavior.
7. Open all generated workbooks in Excel and confirm values, formulas, chart,
   frozen panes, and filenames.
8. Run each automation job against a valid signed-in Edge session, including a
   zero-result run and a locked-history-file failure.
9. Verify help and settings in light/dark themes and at narrow viewport widths.

## 14. Known constraints and maintenance risks

- `current_month` is a misleading field/label because it represents only the
  newest daily row.
- The active daily-summary engine has no maximum-gap guard, although a separate
  parser helper defaults to five.
- UI and full Excel pivot years are hard-coded through 2026.
- Manual upload accepts `.xls`, but pandas engine availability determines whether
  the legacy format can actually be read.
- Upload validation checks the extension but does not validate required columns
  before overwriting the fallback file.
- History precedence can make a successful manual upload appear ineffective.
- Custom output filters affect only filtered daily rows, not KPI/chart/pivot.
- Report downloads ignore the active browser filter state.
- API preference and automation mutations rely on the platform's surrounding
  access controls; route-level authorization is not declared in this module.
- Scheduler state is stored in preferences after a run attempt; operational
  review should confirm retry expectations for failures.
- The scheduler is in-process: every independently running Flask process can
  start its own daemon scheduler, so multi-process deployment needs coordination.
- The standalone app contains a fixed development secret and runs Flask debug
  mode; it is intended for local use, not production exposure.
- Several Windchill interactions rely on shared underscore-prefixed helper
  functions, creating coupling to another module's internal implementation.

## 15. Maintenance checklist

When changing DCN Analytics:

- Update this document and its change log in the same change set.
- Keep saved-search defaults synchronized across scheduler, scraper, UI fallbacks,
  help content, and preferences.
- Keep API response keys synchronized with the JavaScript renderers.
- Preserve history precedence and authoritative-reconciliation semantics unless a
  migration plan is included.
- Review the 2023 validity boundary and hard-coded year columns before changing
  sequence or reporting rules.
- Verify that source timestamps and refresh timestamps retain their documented
  time-zone meanings.
- Confirm shared Windchill helper compatibility after Windchill Monitoring changes.
- Never add a second inline help loader; the JavaScript bundle is authoritative.
- Add focused tests for changed analytics, storage, schedule, route, or export logic.

## 16. Change log

### 30 September 2026

- Established this module-wide design and tracking document.
- Updated the help modal to use one authoritative loader with explicit loading,
  empty, success, and error handling.
- Corrected help content for actual KPIs, downloads, pivot behavior, and the
  `DCN_25Aug2023-30Sep2027` full-range search.
- Documented current history reconciliation, scheduler, filter, export, and UI
  behavior plus known technical constraints.

### Existing functionality captured by this baseline

- Dashboard KPIs, daily missing-number summary, monthly chart, and pivot.
- Manual Excel upload and three Excel download options.
- Date-range, year, and quick-lookback filtering.
- Bar, line, and yearly pie chart views.
- Windchill `today`, `yesterday`, and `full_range` saved-search automation.
- Deduplicated history with authoritative full-range reconciliation.
- Admin automation, timing, and custom-filter settings.
- Shared Edge debug-session integration, processing status, themes, and help modal.
