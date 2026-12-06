---
title: Word Compare
---

# Word Compare

**Category:** Compare & Merge · **URL:** `/word-compare`

Section-aware diff of two `.docx` Word documents, grouped by heading structure, with
paragraph/word-level highlighting and an exportable tracked-changes-style Word output.

![Word Compare page — shown here in its initial empty state, before any files are selected](../../assets/screenshots/word_compare/word-compare.png)

## Workflow

```workflow
1. Upload an Old file and a New file (.docx only — legacy .doc must be resaved first)
2. Server splits both documents into sections by heading style, and attaches table rows to the section they follow
3. Review section-by-section diffs, including embedded images, in the browser
4. Download a highlighted .docx with revision-style markup plus a plain-text summary
```

## Diff algorithm

`word_compare/module/logic.py` walks `doc.paragraphs`, treating any paragraph whose style name starts
with "heading" as a section break; text before the first heading goes under `__preamble__`, and
duplicate heading text gets a `(n)` suffix to stay unique. A second pass walks the document body in
document order to attach table rows (`[TABLE n]`, cells joined with " │ ") to the section they
physically follow. Embedded images are extracted, de-duplicated by hash, and shown inline for visual
reference — **images, text boxes, shapes, and OLE objects are not diffed themselves**, only
body-paragraph and table-cell text is. Actual diffing uses Python's `difflib` at the paragraph and
word level; highlights are written back as real Word revision markup (yellow/green/red via
`WD_COLOR_INDEX` and raw shading XML).

## Icon rail panels

**Legend & KPI** — the added/removed/modified color legend plus a totals summary.
![Legend & KPI rail panel](../../assets/screenshots/word_compare/rail-legend-kpi.png)

The rail's **Download ZIP** button is a direct download trigger, not a viewing panel, so it isn't
screenshotted separately.

## Clear Workspace

Clears the Old/New file inputs and the whole comparison state (sections, section data, totals,
extracted images), and resets the section tabs and diff panes — a full reset back to the empty state.
See [UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for the generic behavior
every module starts from.

## Key files

`word_compare/word_compare_routes.py` · `word_compare/module/logic.py` ·
`word_compare/help/word_compare_help.py`
