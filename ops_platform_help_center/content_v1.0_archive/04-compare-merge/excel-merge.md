---
title: Excel Merge
---

# Excel Merge

**Category:** Compare & Merge · **URL:** `/excel-merge`

Merges two ServiceNow Excel exports (Old/New) on a unique key column into one deduplicated master
workbook, tracking new rows, updated cells, and removed duplicates. Also the one module with a
pre-built Windows desktop `.exe` — see [Standalone Modules](../00-overview/standalone-packaging.html).

![Excel Merge page](../../assets/screenshots/excel_merge/excel-merge.png)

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

## Icon rail panels

**Merge Settings** — Key Column, Prefer New/Old File, Date Column.
![Merge Settings rail panel](../../assets/screenshots/excel_merge/rail-merge-settings.png)

**Filters** — narrow the preview table before download.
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
