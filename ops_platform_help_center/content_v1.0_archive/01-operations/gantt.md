---
title: Gantt Chart
---

# Gantt Chart

**Category:** Operations · **URL:** `/gantt`

Day-by-day timeline tracker unifying incidents, Azure bugs, PTC vendor tickets, integration failures,
and support emails, with per-item daily progress notes and an incident-resolution workflow.

![Gantt Chart board](../../assets/screenshots/gantt/gantt.png)

> **Known issue found while writing this page:** in this DEV environment, `POST /api/gantt/sync`
> (fired automatically on page load) currently never returns — the page is left showing "Loading…"
> in the toolbar subtitle indefinitely, confirmed by calling the endpoint directly from the browser
> console with a 45-second timeout and no server-side error logged either. The screenshot above is
> the real, current landing state. Worth a look at `gantt/module/gantt_service.py`'s
> `build_gantt_items_from_ops()` next time someone's in this module's code — flagging here rather than
> silently working around it with a longer wait.

## Workflow

```workflow
1. Sync pulls fresh candidates from SNOW/Ops Center/Windchill Monitoring/Search, keyed by (category, ref)
2. Add / edit / delete items — locked once status is resolved, unless you're an admin
3. Add a Daily Progress note — editable only on the same day for non-admins
4. Marking a SNOW incident Resolved opens the Incident Closure flow instead of saving directly
5. Export working items (3-sheet workbook) or closed items (with a Work Notes Log)
```

Data lives in `data/history/gantt_data.json`. Sync reconciles: updates statuses of existing
auto-synced items, drops or resolves stale ones no longer present upstream, and adds new candidates.

## Categories & status colors

| Category | Color |
|---|---|
| Incidents / SNOW | `#c0392b` |
| Vendor Tickets | `#0d7377` |
| Azure Bugs / Stories | `#1565c0` |
| Integration Failures | `#d68910` |
| Support Emails | `#1e8449` |

Status: **open** (red), **in_progress** (blue), **resolved** (green), **blocked** — shown as
"On Hold" (amber).

## Data mapping

`gantt/module/gantt_service.py` maps priority/status/references from each source's own vocabulary —
`_map_priority`, `_map_status`, `_extract_wc_number`, `_extract_email_ref` (regex-matches
incident/vendor/Azure numbers out of email subjects), plus a multi-case PTC priority lookup.

## Related: Incident Checklist and Closing an Incident

Resolving a SNOW incident item opens the [Incident Checklist](checklist.html) and, on save, the
[Incident Closure](incident-closure.html) flow — both are reached only from here, not navigated to
independently.

## Icon rail panels

**Views & Filters** — switch between working/closed views and apply category/status/owner filters.
![Views & Filters rail panel](../../assets/screenshots/gantt/rail-views-filters.png)

**Filter by Owner** — narrow the board to specific users.
![Filter by Owner rail panel](../../assets/screenshots/gantt/rail-filter-by-owner.png)

**Sync Preview** — review what a Sync would add/update/resolve before it actually runs.
![Sync Preview rail panel](../../assets/screenshots/gantt/rail-sync-preview.png)

Two more rail buttons — **Add New Item** and **Export Gantt to Excel** — are direct action triggers
(a modal and an immediate download respectively) rather than viewing panels, so they aren't
screenshotted here the way the passive panels above are.

## Clear Workspace

Clears the Views & Filters panel's own filter controls only — it doesn't touch loaded items or
daily-progress notes. See [UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for
the generic behavior every module starts from.

## Key files

`gantt/gantt_routes.py` · `gantt/module/gantt_service.py` · `data/history/gantt_data.json` ·
`gantt/help/gantt_help.py`
