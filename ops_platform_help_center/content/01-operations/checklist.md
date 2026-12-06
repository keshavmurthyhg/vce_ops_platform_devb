---
title: Incident Checklists
---

# Incident Checklists

**Category:** Operations · **URL:** `/checklist`

Auto-generated pass/fail resolution checklist per incident — Intake & Triage → Diagnosis →
Resolution → Verification → Closure, plus a domain-specific add-on section. Reachable standalone or
from Gantt's Edit/Daily-Progress dialogs at resolve time.

![Incident Checklists page](../../assets/screenshots/checklist/checklist.png)

## Workflow

```workflow
1. /checklist lists active (non-resolved) incidents, pulled from Gantt's data
2. First open auto-generates the checklist, guessing a domain type from the incident's category/title
3. Change the domain type any time — core sections and custom items keep their state
4. Set each item pass / fail / n-a, with an optional comment; click the same state again to reset to pending
5. Add custom items freely; delete unlocked ones
```

## Locking rules

An item becomes **committed** once it has a non-pending state or a comment — it stays editable
through that calendar day, then locks. If the parent incident is marked Resolved, the whole checklist
locks except for admins — admins additionally get a per-item **↺ Reset** button to clear a committed
item back to pending, not available to non-admins.

## Progress summary

The modal's header toolbar shows a running progress bar plus a pass/fail/n-a/pending percentage
breakdown, updated live as you set item states — so you can see completion at a glance without
scrolling the whole checklist. If any item is marked fail, a footer banner ("⚠ One or more checks
failed") stays visible as a standing reminder.

## Jumping back to Gantt

A **"View in Gantt ↗"** button deep-links back to the originating Gantt row — useful since this
module is normally opened *from* Gantt in the first place.

## Domain taxonomy

`checklist/module/checklist_service.py` defines `INCIDENT_TYPES` — general, access, data, workflow,
integration, infra, vendor, release — each with its own `DOMAIN_ADDONS` on top of the fixed 5-section
`CORE_CHECKLIST` (~5 items per section). Storage: `data/history/checklists.json`.

## Clear Workspace

This module doesn't override the broom icon — it gets the platform's generic behavior. See
[UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for details.

## Key files

`checklist/checklist_routes.py` · `checklist/module/checklist_service.py` ·
`checklist/help/checklist_help.py`
