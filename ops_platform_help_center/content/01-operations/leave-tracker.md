---
title: Leave Tracker
---

# Leave Tracker

**Category:** Operations · **URL:** `/leave-tracker` · **New module — added after this help center's
first pass; not yet covered by an in-app "?" flyout beyond its own topics list.**

A year-on-year replacement for the team's Excel leave sheets — tracks each team member's working
hours history, their planned/sick/comp-off/away leave, and the org's Restricted Holiday (RH) /
Company Holiday (CH) calendar, all in one place. No live Microsoft Teams/presence integration —
"Away &gt; 2hr" is a self-reported leave type you log manually, not auto-detected from Teams status.

![Leave Tracker — Team Tracker tab](../../assets/screenshots/leave_tracker/leave-tracker.png)

## The 3 tabs

**Team Tracker** (default) — one row per active team member, one column per month, day numbers
tagged by leave type. Half-day entries show `(0.5)`. Click any day chip to edit or delete that entry.
Switch the Year dropdown (top right) to view a different year.

| Type | Key | Color |
|---|---|---|
| Planned Leave | `planned` | blue |
| Sick Leave | `sick` | red |
| Comp Off | `comp_off` | purple |
| Restricted Holiday (RH) | `rh` | orange |
| Company Holiday (CH) | `ch` | green |
| Away &gt; 2hr (working hours) | `away` | gold |

**My Leave Ledger** — pick a team member to see their personal planned/sick/comp-off/away history
for the selected year, with a running total (mirrors the old "Earned Leave Tracker" sheet).
Restricted and Company Holidays are deliberately excluded here — those come from the org calendar,
not an individual's own leave quota.

![Leave Tracker — My Leave Ledger tab](../../assets/screenshots/leave_tracker/ledger-tab.png)

**Holiday Calendar** — the org-wide RH/CH reference dates per location (Bang/Pune) and year,
independent of any one person. Edit form at the bottom updates the comma-separated date list for the
selected year/location. Only 2026 was fully transcribed when this module was seeded; 2022–2025 carry
the correct yearly totals but exact dates were illegible in the source screenshots and are left blank
to fill in.

![Leave Tracker — Holiday Calendar tab](../../assets/screenshots/leave_tracker/holiday-calendar-tab.png)

## Workflow

```workflow
1. Manage Team: add a member (name, support group, starting working hours) or edit an existing one
2. + Add Leave: pick member, leave type, and a date or date range (every weekday in a range gets its own entry)
3. Hours defaults to 1 (full day); use 0.5 for half day, or actual hours for an Away entry (must be over 2 hours)
4. Click a day chip on the Team Tracker grid any time to edit or delete that entry
```

A working-hours change is **added** as a new entry with its own effective start date rather than
overwriting the old one — past weeks keep whatever hours were actually in effect at the time.
Deactivating a member hides them from the Team Tracker grid without deleting their leave history.

## Data mapping

Flat JSON persistence (`leave_tracker/module/leave_tracker_service.py`, mirroring
`checklist/module/checklist_service.py`'s convention) — no `data/history/` file path was read during
this audit pass; check that module's own `_load()`/`_save()` for the exact location if you need it.
`LEDGER_TYPES = {planned, sick, comp_off, away}` is the exact set counted in the personal ledger total
— `rh`/`ch` are excluded by that same set, not a display-only filter.

## Permissions

New modules aren't auto-granted to existing accounts — an admin needs to grant "Leave Tracker" access
via [Manage Users](../06-admin/manage-users.html) (or that role's Role Defaults) before anyone else
can see it.

## Clear Workspace

This module doesn't override the broom icon — it gets the platform's generic behavior. See
[UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for details.

## Key files

`leave_tracker/leave_tracker_routes.py` · `leave_tracker/module/leave_tracker_service.py` ·
`leave_tracker/help/leave_tracker_help.py`
