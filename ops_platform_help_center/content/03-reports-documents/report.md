---
title: RCA Report Generator
---

# RCA Report Generator

**Category:** Reports & Documents · **URL:** `/report`

Builds a single Windchill incident's Root Cause Analysis report — pulls live incident data, lets you
enrich it with rich text/images/references, then exports Word/PDF/PPT.

![RCA Report Generator page](../../assets/screenshots/report/report.png)

## Worked example: INC109720389

Enter `INC109720389` and select **Load/Preview**. Wait until the processing message says **Preview
loaded**; the incident number then appears under Active Incident and the editor sections contain the
source data. The image below is that completed state, not the empty landing screen.

![INC109720389 loaded in the RCA editor](../../assets/screenshots/report/incident-INC109720389-results.png)

Read the screen in this order:

1. **Incident Preview** identifies the incident and source fields. Confirm the number, title,
   priority, state, owner and dates before editing the narrative.
2. **Problem Statement** describes the observed business or technical impact. State what failed,
   where, and who or what was affected; do not speculate about cause.
3. **Root Cause** records the verified causal chain and supporting evidence. If investigation is not
   complete, say so rather than turning a symptom into a cause.
4. **Resolution** records the corrective action, validation, deployment/change reference and any
   prevention work.
5. **References** are extracted identifiers. Check each DCN, part and vendor reference and correct
   its environment badge before download.

![INC109720389 rendered report preview](../../assets/screenshots/report/incident-INC109720389-preview.png)

The preview is the review gate: content is still session data. Select **Update Preview** after editing
and inspect headings, long lines, tables and images before generating a file.

| Scrolled editor detail | What to verify |
|---|---|
| ![Problem detail](../../assets/screenshots/report/incident-INC109720389-problem-detail.png) | Impact, affected object/environment and observable symptom are clear. |
| ![Root-cause detail](../../assets/screenshots/report/incident-INC109720389-root-cause-detail.png) | The causal statement is evidence-based and distinct from the symptom. |
| ![Resolution detail](../../assets/screenshots/report/incident-INC109720389-resolution-detail.png) | Change, validation result and follow-up are recorded. |
| ![References detail](../../assets/screenshots/report/incident-INC109720389-references-detail.png) | Identifiers and environment badges are correct and traceable. |

## Workflow

```workflow
1. Enter an incident number (+ optional priority/vendor filter) to pull preview data
2. Edit Problem / Root Cause / Resolution text, attach per-section images
3. Adjust references (environment badges) if needed
4. Download Word, PDF, ZIP (both), or a matching PPT
```

Edited content is held in the session (`session["edited_data"]`) between the preview and download
steps, so you can iterate before committing to a download.

## References

Text extracted into Problem/Root Cause/Resolution auto-populates a References table — the same
DCN/Part/vendor-ticket cross-reference extraction Search uses (`common/utils/wc_badges.py`), shown as
a rich, editable table: each row has a type-colored icon, a copy-to-clipboard button, and — for
DCN/Part rows — an editable environment badge (`<select>`: PROD/QA/TEST/UAT/DEV/STAGE) if the
extractor guessed wrong or the reference wasn't environment-tagged in the source text.

## Options

Just one control: **Images in Report** — "All uploaded images" or "Text only" (excludes images from
the generated document even if some were attached to a section).

## Output

`.docx` (Windchill RCA Word template) via LibreOffice for the `.pdf` conversion, and `.pptx`. Word/PDF/
ZIP downloads are streamed directly from memory (never written to disk); only the PPT export writes a
file to `outputs/`, with its own dedicated download route for that generated file. There is no
autosave/drafts mechanism — edits live only in the session (`session["edited_data"]`) until you
download, so a lost session loses unsaved edits.

## Icon rail panels

### Reading the downloaded output

The supplied `INC109720389` Word/PDF example follows the same screen order. Start with the incident
summary, then read Problem, Root Cause and Resolution. Embedded images are evidence for the adjacent
paragraph. References provide traceability rather than a second narrative. PDF page breaks are fixed;
Word pagination can change with fonts or printer settings. ZIP contains Word and PDF forms of the
same RCA. PPT is the presentation-oriented summary.

**RCA Editor** — the Problem/Root Cause/Resolution text editor (default landing panel).
![RCA Editor rail panel](../../assets/screenshots/report/rail-rca-editor.png)

**Downloads** — Word/PDF/ZIP/PPT download buttons.
![Downloads rail panel](../../assets/screenshots/report/rail-downloads.png)

**Options** — the single Images in Report toggle described above.
![Options rail panel](../../assets/screenshots/report/rail-options.png)

**KPI** — Today's/Pending counts, Active Incident, and Last Action.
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
