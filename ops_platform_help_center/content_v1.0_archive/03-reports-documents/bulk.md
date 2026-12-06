---
title: Bulk Generator
---

# Bulk Generator

**Category:** Reports & Documents · **URL:** `/bulk`

Generates RCA Word/PDF documents for many ServiceNow incidents at once — the batch version of
[RCA Report Generator](report.html), packaged as a ZIP.

![Bulk Generator page](../../assets/screenshots/bulk/bulk.png)

## Workflow

```workflow
1. Filter incidents by priority, year, and/or date range against data/Snow.xlsx
2. Paste/type comma-separated incident numbers into the Bulk Input box
3. Choose output type — Word, PDF, or Both
4. Download the ZIP (one file per incident, per format), or a CSV of any incidents that failed to generate
```

The pre-filter step (`filter-incidents`) is a convenience for finding candidate incident numbers —
you can also just paste numbers you already know. Filtering reads `data/Snow.xlsx` (case-insensitive
filename fallback), requires `priority`, `created`, and `number` columns.

## Settings

Output Type dock (PDF/Word/Both), Filters dock (Priority P1–P5, Date Range presets, Year).

## Icon rail panels

**Output Type** — PDF/Word/Both toggle.
![Output Type rail panel](../../assets/screenshots/bulk/rail-output-type.png)

**Filters** — Priority/Date Range/Year pre-filter, feeding the Bulk Input box.
![Filters rail panel](../../assets/screenshots/bulk/rail-filters.png)

**Downloads** — the ZIP and failed-incidents CSV download buttons.
![Downloads rail panel](../../assets/screenshots/bulk/rail-downloads.png)

**KPI Summary** — count of incidents matched by the current filter.
![KPI Summary rail panel](../../assets/screenshots/bulk/rail-kpi-summary.png)

## Clear Workspace

Clears the incident-number textarea, the results table, the Filters dock, and the KPI summary — a
clean start for a new batch. See
[UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for the generic behavior every
module starts from.

## Key files

`bulk/bulk_routes.py` · `bulk/module/bulk_service.py` · `bulk/module/bulk_generator.py` ·
`bulk/help/bulk_help.py`

Shares its RCA-classification and document-generation engine with
[RCA Report Generator](report.html).
