---
title: RCA Diagram Builder
---

# RCA Diagram Builder

**Category:** Reports & Documents · **URL:** `/rca-diagram` · **New module — added after this help
center's first pass; no in-app "?" help topic yet (no `help/` folder exists for it).**

Build interactive 5-Why and Fishbone/Ishikawa diagrams for an incident, auto-seeded from that
incident's existing RCA text, then fully editable — and exportable alongside the rest of the RCA
paperwork.

![INC109720389 5-Why diagram](../../assets/screenshots/rca_diagram/INC109720389-five-why.png)

## Workflow

```workflow
1. Enter an Incident Number, click Load
2. 5-Why seeds automatically from that incident's Problem Statement + Root Cause (via the same rca_service.py the RCA Report Generator uses)
3. Switch to the Fishbone view — 6 fixed categories: Methods, Machines, Materials, People, Measurement, Environment
4. Edit either diagram freely; Reseed from RCA re-pulls the seed text if you want to start over
5. Save persists both diagrams; Download exports Word, PDF, PPT, or a ZIP of Word+PDF
```

![INC109720389 Fishbone diagram](../../assets/screenshots/rca_diagram/INC109720389-fishbone.png)

## How to read the methods

**5-Why** is a causal chain. Read from Why 1 downward: each next card should answer why the previous
condition occurred. Stop at an actionable system or process cause. If independent causes branch,
use Fishbone rather than forcing both into one linear chain.

**Fishbone** is a breadth check. The incident/effect is at the head; candidate causes are grouped
under Methods, Machines, Materials, People, Measurement and Environment. Categories are prompts, not
conclusions. Add facts or testable hypotheses, remove irrelevant branches, and promote only verified
causes into the RCA narrative. Switching views does not convert one method into the other.

For `INC109720389`, confirm the incident title, review the seeded 5-Why, then use Fishbone to check
for missed factors. **Reseed from RCA** overwrites the active diagram, so use it before manual edits
or only when intentionally discarding them.

## How seeding works

`rca_diagram/module/services/diagram_service.py` calls `report/module/report_service.py`'s
`load_incident_data()` and `rca_service.py`'s `build_rca()` — the **exact same RCA text pipeline**
[RCA Report Generator](report.html) uses, not a separate re-implementation. If that lookup fails
(incident not found, tracker unreachable), the diagram still loads empty and editable rather than
failing outright — the error surfaces as `seed_error` in the response instead of blocking the page.

The 5-Why seed pre-fills two steps: the root cause text as the first "Why", and an empty second step
for you to continue. Once you've actually edited a diagram, it's marked `edited: true` internally so
future reseeds don't silently clobber real work without you asking for one.

## Downloads

Four formats, all built from the same prepared incident data
[RCA Report Generator](report.html)'s own Word/PDF generator uses, plus both diagrams rasterized to
PNG client-side and embedded:

| Format | Route |
|---|---|
| Word | `POST /api/rca-diagram/download/word` |
| PDF | `POST /api/rca-diagram/download/pdf` |
| PPT | `POST /api/rca-diagram/download/ppt` |
| ZIP (Word+PDF) | `POST /api/rca-diagram/download/zip` |

Filenames follow the same `..._RCA_Diagram.<ext>` pattern regardless of format. Uploaded diagram PNGs
are temp files cleaned up immediately after each export, success or failure.

## Permissions

New modules aren't auto-granted to existing accounts — an admin needs to grant "RCA Diagram Builder"
access via [Manage Users](../06-admin/manage-users.html) before anyone else can see it.

## Clear Workspace

This module doesn't override the broom icon — it gets the platform's generic behavior. See
[UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for details.

## Key files

`rca_diagram/rca_diagram_routes.py` · `rca_diagram/module/services/diagram_service.py` ·
`rca_diagram/module/renderers/word_renderer.py` · `rca_diagram/module/renderers/pdf_renderer.py` ·
`rca_diagram/module/renderers/ppt_creator.py` · `data/history/rca_diagrams.json`

Reuses [RCA Report Generator](report.html)'s incident-loading and document-preparation pipeline
rather than duplicating it — the platform's second module to do so (see also
[Converter](converter.html) and [Incident Closure](../01-operations/incident-closure.html)).
