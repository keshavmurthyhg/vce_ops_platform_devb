---
title: RCA Report Generator
---

# RCA Report Generator

**Category:** Reports & Documents · **URL:** `/report`

Builds a single Windchill incident's Root Cause Analysis report — pulls live incident data, lets you
enrich it with rich text/images/references, then exports Word/PDF/PPT.

![RCA Report Generator page](../../assets/screenshots/report/report.png)

## Workflow

```workflow
1. Enter an incident number (+ optional priority/vendor filter) to pull preview data
2. Edit Problem / Root Cause / Resolution text, attach per-section images
3. Adjust references (environment badges) if needed
4. Download Word, PDF, ZIP (both), or a matching PPT
```

Edited content is held in the session (`session["edited_data"]`) between the preview and download
steps, so you can iterate before committing to a download.

## Settings

Template selection, section visibility toggles, Data Source filter (env PROD/UAT, date range,
failure type), Language (English/German), Heading style (Numbered vs. Lettered).

## Output

`.docx` (Windchill RCA Word template) via LibreOffice for the `.pdf` conversion, `.pptx`, and a `.zip`
bundling docx+pdf. Files land in `outputs/report/`; the PPT export additionally supports a dedicated
download route for the generated file.

Draft content autosaves periodically to `outputs/report/drafts/` so in-progress edits survive an
accidental navigation away.

## Icon rail panels

**RCA Editor** — the Problem/Root Cause/Resolution text editor (default landing panel).
![RCA Editor rail panel](../../assets/screenshots/report/rail-rca-editor.png)

**Downloads** — Word/PDF/ZIP/PPT download buttons.
![Downloads rail panel](../../assets/screenshots/report/rail-downloads.png)

**Options** — Template, section visibility, Data Source filter, Language, Heading style.
![Options rail panel](../../assets/screenshots/report/rail-options.png)

**KPI** — quick incident metadata (priority, environment, dates).
![KPI rail panel](../../assets/screenshots/report/rail-kpi.png)

## Clear Workspace

Clears the Problem/Root Cause/Resolution editor zones, any uploaded section images, the current
incident state, and the preview pane — effectively starts the RCA editor over from a blank incident.
See [UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for the generic behavior
every module starts from.

## Key files

`report/report_routes.py` · `report/module/doc_generator.py` · `report/module/services/preview_service.py` ·
`report/module/ppt_creator.py` · `report/help/report_help.py`

`report`'s document generator (`generate_word_doc_wrapper`) is reused directly by
[Bulk](bulk.html), [Converter](converter.html), and [Incident Closure](../01-operations/incident-closure.html) —
it's the platform's one shared RCA-to-document engine.
