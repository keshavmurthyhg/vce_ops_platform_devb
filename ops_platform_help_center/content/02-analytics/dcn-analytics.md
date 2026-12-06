---
title: DCN Analytics Dashboard
---

# DCN Analytics Dashboard

**Category:** Analytics · **URL:** `/dcn-analytics`

Interactive dashboard tracking DCN (Design Change Notice) sequence gaps/skipped numbers, backed by a
server-side scheduled Windchill saved-search collector.

![DCN Analytics dashboard after history loading](../../assets/screenshots/dcn_analytics/dashboard-loaded.png)

## How to read the dashboard

**Total** counts missing DCN numbers in the selected period; **Current** narrows that count to the
current period/filter. **Latest Missing DCNs** lists the newest gaps so investigation can start with
the freshest number.

The trend chart groups missing counts by month. A peak means more sequence numbers were absent in
that month; it does not prove failed creation or data loss. Bar compares periods, Line shows direction
over time, and Pie shows proportional share. They are three renderings of the same filtered data.

The **Monthly Pivot Summary** is the chart's numeric source: rows are months, columns are years and
each cell is the skipped count for that intersection. The **Daily Skipped Summary** is the audit
trail: collection date, skipped count and exact DCN numbers. To investigate a chart point, locate its
month/year pivot cell, filter the daily rows to that period, then inspect the listed DCNs.

**DCN Missing** means the sorted numeric sequence has a gap greater than one after the historical
cutoff. It does not mean this dashboard deleted a DCN or prove the object never existed. Confirm the
number in Windchill and check access, lifecycle and saved-search scope before escalation.

## Workflow

```workflow
1. Loads data/history/dcn_analytics_history.xlsx if present (automation-maintained), else the manual upload file
2. Filter by Date Range, Year (2023-2026), or Quick Select (7/30/90 days)
3. Toggle chart view: Bar / Line / Pie (client-side, no server round-trip)
4. Upload a replacement .xlsx/.xls to overwrite the data file manually
5. Download Monthly Pivot, Daily Skipped Summary, or a full styled dashboard workbook
```

## Automation — the scheduler

`dcn_analytics/module/logic/dcn_scheduler.py` runs a thread-based scheduler, started once at
blueprint import, ticking every 60 seconds (IST, UTC+5:30). Three saved searches:

| Job | Schedule | Notes |
|---|---|---|
| DCN_Yesterday | Weekdays, default 4 PM IST | |
| DCN_25Aug2023-30Aug2027 | Monthly, default day 1 / 4 PM | 7-day catch-up window from trigger day |
| DCN_Today | On-demand only | Never auto-scheduled — manual "run now" |

Uses Selenium on the **same Edge debug port 9222** as Windchill Monitoring (auto-launches if not
already running). Rows merge into `data/history/dcn_analytics_history.xlsx` keyed by DCN Number; the
downloaded XLSX is deleted from Downloads once parsed. Each job's target saved-search name is now
editable per job from Settings → Automation (falls back to a built-in default) — so a Windchill saved
search rename/rotation (e.g. the yearly full-range search) doesn't need a code change. If the history
workbook is locked (open in Excel) when a run tries to save, that run now reports as a failure with an
explicit message instead of silently logging "0 new rows" as if it had succeeded.

## Sequence-gap detection

Any gap greater than 1 between consecutive DCN numbers is now flagged as missing (previously gaps
larger than 5 were silently excluded, undercounting the real skip total). Rows created before
**2023-08-25 12:42 CEST** are excluded from gap detection entirely — Windchill's own numbering had a
known issue before that fix time (numbers jumping by ~20 through that morning), and without this cutoff
those pre-fix jumps would show up as false "missing" runs, including one false gap right at the fix
boundary. The dashboard's "data refreshed at" timestamp was also corrected — it was displaying the
scraper's IST capture time mislabeled as CET; it's now properly converted to CET/CEST with the zone
name shown.

## Settings

Preferences key `"dcn"`: `automation.master_enabled`, per-job `{enabled, trigger_hour, trigger_day,
last_run_date/month}`, and `custom_filters`.

## Icon rail panels

**KPI Summary** — total/current skipped-DCN counts and the latest gap.
![KPI Summary rail panel](../../assets/screenshots/dcn_analytics/rail-kpi-summary.png)

**Filters** — Date Range / Year / Quick Select controls.
![Filters rail panel](../../assets/screenshots/dcn_analytics/rail-filters.png)

**Download Reports** — Monthly Pivot, Daily Skipped Summary, or the full styled workbook.
![Download Reports rail panel](../../assets/screenshots/dcn_analytics/rail-download-reports.png)

**Module Settings** — TOC into the Automation tab (scheduler on/off, per-job trigger time) — admin only.
![Module Settings rail panel](../../assets/screenshots/dcn_analytics/rail-module-settings.png)

## Clear Workspace

Resets the date-filter type/start/end, re-checks every year checkbox, unchecks the quick-date radios,
hides the progress bar, and forces a fresh `loadDashboard()` reload — the closest thing to a full
reset among these modules, though still scoped to this page's own filters/view, not server data. See
[UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for the generic behavior every
module starts from.

## Key files

`dcn_analytics/dcn_analytics_routes.py` · `dcn_analytics/module/logic/dcn_scheduler.py` ·
`module/logic/dcn_saved_search_scraper.py` · `module/logic/analytics_engine.py` ·
`module/logic/dcn_history_store.py` · `module/utils/dcn_parsers.py` ·
`dcn_analytics/help/dcn_analytics_help.py`
