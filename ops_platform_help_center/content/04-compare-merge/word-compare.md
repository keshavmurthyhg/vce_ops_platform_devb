---
title: Word Compare
---

# Word Compare

**Category:** Compare & Merge · **URL:** `/word-compare`

Section-aware diff of two `.docx` Word documents, grouped by heading structure, with
paragraph/word-level highlighting and an exportable tracked-changes-style Word output.

![Word Compare page — shown here in its initial empty state, before any files are selected](../../assets/screenshots/word_compare/word-compare.png)

## Sample comparison

The completed example compares `54523319_V3.3.docx` with `54523319_V4.2.docx`.

![Word comparison results](../../assets/screenshots/word_compare/comparison-results.png)

Use section badges to find changed headings, Diff View to read wording changes in context, Images to
visually check extracted figures, and Change Log to audit every detected text/table change. Images
shown in the Images view are not pixel-compared. In the ZIP, the two Word files preserve the old/new
perspective; the Excel change log is the sortable index by section, change type and content.

## Workflow

```workflow
1. Upload an Old file and a New file (.docx only — legacy .doc must be resaved first)
2. Server splits both documents into sections by heading style, and attaches table rows to the section they follow
3. Review section-by-section diffs — Diff View, Images, or Change Log — paginated by section
4. Download the bundle: two highlighted .docx files plus a .xlsx change log
```

## Views

Three toggle buttons above the section tabs:

- **Diff View** (default) — paragraph/word-level highlighted text, section by section
- **Images** — embedded images extracted from both documents, shown for visual reference (images
  themselves aren't diffed — see below)
- **Change Log** — a flat table of every detected change instead of the section layout

Section tabs carry a **change-count badge** so you can see which sections actually differ before
opening them. Below the tabs, a page-size selector (5/10/15/20/All sections per page) plus
First/Prev/Next/Last controls paginate documents with many sections.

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

## Download bundle

Two highlighted `.docx` files (old + new, revision-style markup) plus a `.xlsx` change log — not a
single marked-up document with a plain-text summary.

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
