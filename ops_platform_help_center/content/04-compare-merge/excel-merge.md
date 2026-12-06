---
title: Excel Merge
---

# Excel Merge

**Category:** Compare & Merge · **URL:** `/excel-merge`

Merges two ServiceNow Excel exports (Old/New) on a unique key column into one deduplicated master
workbook, tracking new rows, updated cells, and removed duplicates. Also the one module with a
pre-built Windows desktop `.exe` — see [Standalone Modules](../00-overview/standalone-packaging.html).

![Excel Merge page](../../assets/screenshots/excel_merge/excel-merge.png)

## Sample merge and output workbook

The completed example merges `Snow_Old.xlsx` with `incident_12Oct2026_1241IST.xlsx`.

![Excel merge results](../../assets/screenshots/excel_merge/merge-results.png)

Before download, reconcile the four KPI tiles with the preview filters. In the downloaded workbook:

| Sheet | Purpose | How to read it |
|---|---|---|
| `Merged_Data` | Final deduplicated dataset | This is the operational output; one row per unique key after precedence rules. |
| `Updated_Records` | Keys present in both inputs with changed values | Compare old/new or changed columns to understand why the revision won. |
| `New_Records` | Keys found only in the new input | Validate that these are genuinely new incidents before downstream import. |
| `Duplicates_Removed` | Duplicate rows excluded during merge | Use key and source context to audit data loss concerns; these rows are not in `Merged_Data`. |

Sheet counts should reconcile with the KPI tiles. The preview is capped at 50 rows; the workbook is
the complete result.

## Workflow

```workflow
1. Upload Old and New files, set the unique Key Column (e.g. "number") and Prefer New/Old logic
2. Server validates both files contain the key column, then merges: any row whose key exists in both, with any column changed, takes the new row's values
3. Rows only present in the new file are appended as new; duplicates removed
4. Review the first 50 merged rows as a preview
5. Download the 4-sheet workbook: Merged_Data, Updated_Records, New_Records, Duplicates_Removed
```

## Settings

Unique Key Column (required), Prefer New/Old File toggle, optional Date Column for dedup-by-recency.

## KPI strip

Four tiles above the preview table, populated once a merge runs: **Total Rows, Updated Rows, New
Rows, Duplicates Removed** — hidden until a merge completes, so the landing page shows none of them.

## Preview table legend

The 50-row preview colors changed cells to match two legend chips shown above it: **New Row** and
**Updated Cell** — explaining at a glance why a given row/cell is highlighted before you download the
full workbook.

## Icon rail panels

**Merge Settings** — Key Column, Prefer New/Old File, Date Column.
![Merge Settings rail panel](../../assets/screenshots/excel_merge/rail-merge-settings.png)

**Filters** — a single **Show Rows** dropdown (All / Updated only / New only) that narrows the
preview table before download.
![Filters rail panel](../../assets/screenshots/excel_merge/rail-filters.png)

## Clear Workspace

Clears both file inputs, the unique-key/merge-mode/date-column fields, the merge preview table, and
the KPI strip. See [UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for the
generic behavior every module starts from.

## Key files

`excel_merge/excel_merge_routes.py` · `excel_merge/module/services/excel_merge_service.py` ·
`excel_merge/module/logic/merge_engine.py` · `excel_merge/module/logic/validator.py` ·
`excel_merge/module/logic/deduplicator.py` · `excel_merge/help/excel_merge_help.py`

Note: this module's Flask Blueprint is registered as `excel_merge_bp` — the one place in the
codebase where the blueprint's internal name doesn't match its module id
(`common/access_control.py`'s `BLUEPRINT_TO_MODULE_ID` map exists specifically to patch this).
