---
title: Gantt Chart
---

# Gantt Chart

**Category:** Operations · **URL:** `/gantt`

Day-by-day timeline tracker unifying incidents, Azure bugs, PTC vendor tickets, integration failures,
and support emails, with per-item daily progress notes and an incident-resolution workflow.

![Gantt Chart board, showing incident rows with status/priority badges](../../assets/screenshots/gantt/gantt.png)

> **Page-load timing note:** `POST /api/gantt/sync` (fired automatically on page load) is a live pull
> across Operations Center's own sources (SNOW/Azure/PTC/support mail/integration failures) before the
> chart data itself ever loads — on a slow day this can take significantly longer than a typical page
> load. The toolbar subtitle keeps reading "Loading…" the whole time; this is expected, not a hang.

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

## Adding and editing items

Choose **Add Item** from the toolbar or icon rail, then provide Category, Title/Description,
Reference, Status, Priority, Start/End dates, and Owner. End date may remain blank for ongoing work.
**Save Item** creates the row; **Cancel** closes the dialog without changing data.

![Gantt Add New Item dialog](../../assets/screenshots/gantt/modal-add-item.png)

Open a row's context menu and choose **Edit Item** to change the same fields. Items synchronized from
upstream systems retain their reference identity. A resolved item is locked for ordinary users;
administrators may correct it when necessary. Changing a SNOW incident to Resolved does not save
immediately—it enters the checklist and Incident Closure workflow described below.

![Gantt Edit Item dialog](../../assets/screenshots/gantt/modal-edit-item.png)

## Daily work notes and comments

Select an editable day cell or choose **Add Today's Note** from the row context menu. Optionally
change the item's status for that day and enter actions taken, findings, next steps, or blockers.
The dialog shows up to five previous notes for context. For non-admin users, a note is editable only
on the day it was created, and notes on a resolved incident are locked. **Save Note** records the
entry; leaving the status as “Keep item status” records only the comment.

![Gantt daily progress note dialog](../../assets/screenshots/gantt/modal-daily-progress-note.png)

When the item is an incident and its status is being resolved, **Checklist** opens the incident
checklist. Each control records Pass, Fail, or N/A with an optional comment; the category selector
switches between the applicable checklist domain. An incomplete checklist produces a warning but
does not block an authorized closure.

![Incident Checklist opened from Gantt](../../assets/screenshots/gantt/modal-incident-checklist.png)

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

## Row detail

- **Vendor tickets** can carry more than one linked PTC case number — each renders as its own
  individually-clickable reference badge (`item.ref_links`) rather than one combined link.
- **Integration Failure** rows have a distinct two-line layout: a header line (name + a
  Windchill-linking badge + priority + status) with the error text below it, and a clickable Object
  Number badge that both copies the number to the clipboard and opens it in Windchill.
- **Right-click any row** for a context menu — Edit, Add Today's Note, Mark Resolved, Delete —
  the same actions available elsewhere, in one place.
- Support-email rows can be replied to by clicking them directly, but only for **admins**.

## Sorting & filtering

Views & Filters has a **Sort By** dropdown (date / priority / status / owner / type) in addition to
the category/status/owner filter checkboxes — there is no working/closed view toggle; closed items
surface by checking "Resolved" in the Status Filter on the same board.

## Related: Incident Checklist and Closing an Incident

Resolving a SNOW incident item opens the [Incident Checklist](checklist.html) and, on save, the
[Incident Closure](incident-closure.html) flow — both are reached only from here, not navigated to
independently. The Add/Edit and Progress modals also carry their own **Checklist** button near the
resolve action, and saving a resolve with an incomplete checklist shows a non-blocking confirm dialog
("checklist not fully cleared — resolve anyway?") rather than preventing the save.

![Close Incident preview from Gantt](../../assets/screenshots/gantt/modal-close-incident.png)

## Icon rail panels

**Views & Filters** — apply category/status/owner filters and a Sort By dropdown (see above).
![Views & Filters rail panel](../../assets/screenshots/gantt/rail-views-filters.png)

**Filter by Owner** — narrow the board to specific users.
![Filter by Owner rail panel](../../assets/screenshots/gantt/rail-filter-by-owner.png)

**Sync Preview** — review what a Sync would add/update/resolve before it actually runs.
![Sync Preview rail panel](../../assets/screenshots/gantt/rail-sync-preview.png)

Two more rail buttons — **Add New Item** and **Export Gantt to Excel** — are direct action triggers
(a modal and an immediate download respectively). Add New Item is illustrated above; Export starts
the working-report download immediately and therefore has no intermediate dialog.

## Clear Workspace

Clears the Views & Filters panel's own filter controls only — it doesn't touch loaded items or
daily-progress notes. See [UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for
the generic behavior every module starts from.

## Key files

`gantt/gantt_routes.py` · `gantt/module/gantt_service.py` · `data/history/gantt_data.json` ·
`gantt/help/gantt_help.py`
