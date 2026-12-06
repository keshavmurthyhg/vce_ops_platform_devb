---
title: Search Module
---

# Search Module

**Category:** Analytics · **URL:** `/search`

Unified cross-tracker search across ServiceNow, Azure DevOps, PTC Windchill, and AOM/VPA Azure user
stories — loaded fresh from local files on each request (no live API calls per search).

![Search Module page](../../assets/screenshots/search/search.png)

## Workflow

```workflow
1. Filters populate from distinct Status/Priority values and saved user groups
2. Apply source, status, priority, group, date-range, and keyword filters together
3. Review results with deep links back to the originating system per row
4. Optionally save a custom user group, or re-collect users from the source files
5. Download a styled 2-sheet workbook: results + a dashboard sheet with KPIs and a chart
```

## Data mapping

`search/module/data_loader.py` column-normalizes each source to lowercase and maps aliases per
source — e.g. SNOW's `number`/`short description`/`incident state`/`opened by` map to
Number/Description/Status/Created By; Azure's `id`/`title`/`release_windchill`/`state` map the same
way; PTC's `case number`/`subject`/`severity` likewise. A 4th source, AOM user stories, is searchable
from `data/AOM_user_stories.csv|xlsx`.

Regex extractors scrape SNOW work-notes/comments/resolution text to auto-populate cross-reference
columns: Vendor Ticket, Azure Bug, Azure User Story, PTC Articles, DCN Numbers, Part Numbers.
Environment tagging (PROD/QA/TEST/UAT/DEV/WC13) for VPA story IDs resolves via an AOM lookup table.

## User groups

"Collect Users" re-scans all three trackers' Created By/Assigned To columns and runs a name-cleaning
heuristic (strips emails, `DOMAIN\user` prefixes, system-account patterns, and known group/team/queue
keywords) to extract genuine human names, merging with `data/user_group_mapping.csv` while preserving
any prior group assignments.

## Data sources

`data/Snow.xlsx` · `data/Azure.csv` · `data/Ptc.csv` · optional `data/AOM_user_stories.csv|xlsx` ·
`data/user_group_mapping.csv`

## Icon rail panels

**Source** — toggle which trackers (SNOW/Azure/PTC/AOM) are included in results.
![Source rail panel](../../assets/screenshots/search/rail-source.png)

**User Group** — pick or save a named group of users to filter by.
![User Group rail panel](../../assets/screenshots/search/rail-user-group.png)

**Status Filter** — filter by the normalized status values.
![Status Filter rail panel](../../assets/screenshots/search/rail-status-filter.png)

**Date Filter** — Created Date / Resolved Date range.
![Date Filter rail panel](../../assets/screenshots/search/rail-date-filter.png)

**Settings** — this module's own settings section.
![Settings rail panel](../../assets/screenshots/search/rail-settings.png)

## Clear Workspace

Resets the "Search in" checkboxes to their defaults and clears the status/priority/group filter
selects and the date field/type/start/end — the filter state, not the currently loaded results. See
[UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for the generic behavior every
module starts from.

## Key files

`search/search_routes.py` · `search/module/data_loader.py` · `search/module/search.py` ·
`search/module/wc_badge_extractor.py` · `search/help/search_help.py`
