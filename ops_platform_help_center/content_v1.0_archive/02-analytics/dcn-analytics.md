---
title: DCN Analytics Dashboard
---

# DCN Analytics Dashboard

**Category:** Analytics · **URL:** `/dcn-analytics`

Interactive dashboard tracking DCN (Design Change Notice) sequence gaps/skipped numbers, backed by a
server-side scheduled Windchill saved-search collector.

![DCN Analytics Dashboard — shown here with no automation data collected yet in this environment (KPIs at 0)](../../assets/screenshots/dcn_analytics/dcn-analytics.png)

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
downloaded XLSX is deleted from Downloads once parsed.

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
`dcn_analytics/help/dcn_analytics_help.py`
