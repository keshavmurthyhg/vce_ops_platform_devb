---
title: Excel Compare
---

# Excel Compare

**Category:** Compare & Merge · **URL:** `/excel-compare`

Row/cell-level diff between two Excel workbooks (`.xlsx`/`.xls`), sheet by sheet, with color-coded
highlighting and a downloadable report bundle.

![Excel Compare page](../../assets/screenshots/excel_compare/excel-compare.png)

## Sample comparison

The completed example compares `114445WC_ChangeReport_QA_Old.xlsx` with
`114445WC_ChangeReport_QA_New.xlsx` from the supplied sample folder.

![Excel comparison results](../../assets/screenshots/excel_compare/comparison-results.png)

Start with the KPI totals, select a sheet tab, then reconcile highlighted cells with the Change Log.
Green exists only in the revision, red only in the base, and yellow exists in both positions with a
different normalized value. Because matching is positional, first check whether a row insertion
shifted later data before interpreting a large yellow block as hundreds of independent edits.

In the downloaded ZIP, open the executive-summary Word file first for counts, then the two styled
workbooks. Use identical sheet/cell coordinates across OLD and NEW; the highlight colors match the UI.

## Workflow

```workflow
1. Upload an Old file and a New file
2. Server loads every sheet from both (raw layout, no header assumptions) and diffs cell by cell
3. Review results per sheet in the browser — added/removed/modified highlighted
4. Toggle Side-by-Side / Change Log view; download the bundle when done
```

## Views

**Side-by-Side** (default) — both sheets shown together with cell-level highlighting.
**Change Log** — a flat table instead: Sheet / Cell Ref / Old Content / New Content / Type, one row
per detected change, for scanning or copy-pasting a change list without the grid layout.

## Diff algorithm

`excel_compare/module/logic.py` loads all sheets with `header=None` (so raw layout is preserved),
pads both frames to matching row/column counts, and compares each cell's normalized string value.
Rows only in the new file are marked `added`, rows only in the old file `removed`, and differing
overlapping cells `modified`. **This is a position-based (row-index) comparison per sheet**, not a
key-matched row alignment — two otherwise-identical sheets with one row inserted near the top will
show every following row as "modified," not just the inserted one. Plan your comparison accordingly
if either file has had rows inserted/deleted rather than just edited in place.

Highlight colors: added = green (`#C6EFCE`), modified = yellow (`#FFEB9C`), removed = red
(`#FFC7CE`, struck-through).

## Download bundle

A `.zip` containing **two** styled `.xlsx` files (`OLD_*.xlsx`, `NEW_*.xlsx`, each with the same
highlighting shown on screen) plus a `.docx` executive-summary document — there is no `.csv` in the
bundle.

## Icon rail panels

**Legend & KPI** — the added/removed/modified color legend plus a totals summary; also has Clear
Workspace and Download ZIP shortcuts inside the panel itself.
![Legend & KPI rail panel](../../assets/screenshots/excel_compare/rail-legend-kpi.png)

The rail's **Download ZIP** button is a direct download trigger, not a viewing panel, so it isn't
screenshotted separately — it produces the same bundle described above.

## Clear Workspace

Clears the Old/New file inputs, the KPI strip, the sheet tabs, and both the side-by-side and changelog
tables, and resets the view toggle back to side-by-side — a full reset back to the empty state shown
above. See [UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for the generic
behavior every module starts from.

## Key files

`excel_compare/excel_compare_routes.py` · `excel_compare/module/logic.py` ·
`excel_compare/module/services.py` · `excel_compare/help/excel_compare_help.py`
