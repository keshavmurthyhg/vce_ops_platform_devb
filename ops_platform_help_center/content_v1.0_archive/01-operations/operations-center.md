---
title: Operations Center
---

# Operations Center

**Category:** Operations · **URL:** `/operations-center` · **Recommended starting point for most users.**

Aggregates live operational data from five sources — Support Emails, PROD (integration) Failures,
SNOW Incidents, Azure Bugs, and PTC Cases — into a single unified monitoring dashboard.

![Operations Center dashboard showing Support Emails, PROD Failures, SNOW Incidents, Azure Bugs, and PTC Cases](../../assets/screenshots/operations_center/operations-center.png)

## Workflow

```workflow
1. Support Emails / PROD Failures collect from Outlook via win32com COM, appended to permanent history CSVs
2. SNOW / Azure / PTC load from live API or fall back to local Excel/CSV, refreshable via Power Query or manual upload
3. Filters dock (date, environment, Windchill server) and Server Mapping classify PROD Failures
4. Export as CSV/Excel, a digest email, or a Daily/Weekly/Summary/Date-Range report (HTML/Excel/PDF)
```

## Data sources & flow

| Source | Live path | Fallback / permanent record |
|---|---|---|
| Support Emails | — (Outlook only) | `data/history/support_emails_history.csv`, appended, independent of live mailbox state |
| PROD Failures | — (Outlook only) | `data/history/integration_failures_history.csv` |
| SNOW Incidents | REST API (`common/config.py`, off by default) | `data/Snow.xlsx`, manual upload, or Excel Power Query against `data/operations_tracker.xlsx` |
| Azure Bugs | REST API (on by default) | `data/Azure.csv` |
| PTC Cases | REST API (off by default) | `data/Ptc.csv` |

Server Mapping (Settings) classifies PROD Failures by matching both the FQDN and short hostname
against `operations_center/module/ops_server_mapping.py` — a list of
`{environment, actual_server, parsed_server}` entries, case-insensitive on both forms.

## Settings

Preferences key `"ops"`:

- **Automation** — master switch, `records_limit` (default 500), per-tracker enable/interval/pause,
  per-tracker date-range preset. Refresh intervals default to 60 minutes and are preference-driven,
  not a server cron.
- **Filtering** — custom field/operator/value rules
- **Reports & Alerts**
- **Dashboard** — KPI tile visibility
- **Server Mapping** — the environment/server list above

## Permissions

All live-automation endpoints (Outlook/Excel COM triggers) require **Full Control**. A Read-only
Viewer can only save personal `dashboard_widgets` preferences.

## Icon rail panels

Six rail buttons (see [UI Nomenclature](../00-overview/ui-nomenclature.html) for what "rail" and "fly
panel" mean) — five module-specific, plus the shared Module Settings TOC:

**Dashboard** — jumps back to the KPI/summary view (the default landing tab).
![Dashboard rail panel](../../assets/screenshots/operations_center/rail-dashboard.png)

**Data Sources** — shows where each tracker's data currently comes from (live API vs. local file) and its last-refresh time.
![Data Sources rail panel](../../assets/screenshots/operations_center/rail-data-sources.png)

**Reports** — Daily/Weekly/Summary/Date-Range report generation (HTML/Excel/PDF).
![Reports rail panel](../../assets/screenshots/operations_center/rail-reports.png)

**Prepare Digest** — builds the HTML email digest described in the workflow above.
![Prepare Digest rail panel](../../assets/screenshots/operations_center/rail-prepare-digest.png)

**Filters** — the date/environment/Windchill-server filter dock; section-specific filters appear once you pick a tab (Support Emails, PROD Failures, etc.).
![Filters rail panel](../../assets/screenshots/operations_center/rail-filters.png)

**Module Settings** — table of contents into this module's Settings-modal sections (Automation, Filtering, Reports & Alerts, Dashboard, Server Mapping) — admin only.
![Module Settings rail panel](../../assets/screenshots/operations_center/rail-module-settings.png)

## Clear Workspace

Resets every `.sidebar-filter` dropdown back to "All", clears the `.sidebar-date` range inputs, and
resets the date-filter-type selector to "none" — i.e. it clears the Filters panel above, not the
loaded dashboard data itself. See [UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace)
for what this button does generically.

## Key files

`operations_center/operations_center_routes.py` · `operations_center/module/ops_server_mapping.py` ·
`operations_center/module/ops_center_service.py` · `operations_center/help/ops_help.py`
