---
title: Bulk Generator
---

# Bulk Generator

**Category:** Reports & Documents · **URL:** `/bulk`

Generates RCA Word/PDF documents for many ServiceNow incidents at once — the batch version of
[RCA Report Generator](report.html), packaged as a ZIP.

![Bulk Generator page](../../assets/screenshots/bulk/bulk.png)

## Worked batch

This example uses `INC109720389`, `INC109682818`, `INC109624105`, and `INC109066796` with **Both
(ZIP)** selected.

![Four-incident bulk result](../../assets/screenshots/bulk/four-incident-results.png)

**Total** is the number submitted, **Successful** is the number shown as ready in the simulated
results view, and **Failed** is the number requiring review. These tiles do not prove files were
written: the server generates documents when **Download ZIP** or **Resend Failed Jobs** is used.

| View | Example | How to use it |
|---|---|---|
| Successful | ![Successful rows](../../assets/screenshots/bulk/four-incident-success-filter.png) | Confirm incident number and output type before downloading. |
| Failed | ![Failed rows](../../assets/screenshots/bulk/four-incident-failed-filter.png) | Correct missing/invalid incident data, then resend only these rows. |

## Workflow

```workflow
1. Filter incidents by priority, year, and/or date range against data/Snow.xlsx
2. Paste/type comma-separated incident numbers into the Bulk Input box
3. Choose output type — Word, PDF, or Both
4. Click Generate Reports — a client-side simulated run (see below), then download
```

The pre-filter step (`filter-incidents`) is a convenience for finding candidate incident numbers —
you can also just paste numbers you already know. Filtering reads `data/Snow.xlsx` (case-insensitive
filename fallback), requires `priority`, `created`, and `number` columns.

**"Generate Reports" is a client-side simulation, not a real generation run** — there is no
`/bulk/generate` route; `bulk.js` fakes a pass/fail result per incident (every 3rd one marked
"Failed") to populate the results table and KPI tiles. The **real** document generation happens only
when you actually download — **Download ZIP** and **Resend Failed Jobs** (below) are what call the
server. Treat the Generate step as a preview of what the results table/KPIs will look like, not a
gate that has to succeed before downloading.

Results table has **All / Successful / Failed** filter tabs above it, and a **Resend Failed Jobs**
button that re-attempts generation for just the rows marked Failed.

## Settings

Output Type dock (PDF/Word/Both), Filters dock (Priority P1–P4, Date Range presets, Year).

## Icon rail panels

**Output Type** — PDF/Word/Both toggle.
![Output Type rail panel](../../assets/screenshots/bulk/rail-output-type.png)

**Filters** — Priority/Date Range/Year pre-filter, feeding the Bulk Input box.
![Filters rail panel](../../assets/screenshots/bulk/rail-filters.png)

**Downloads** — the ZIP and failed-incidents CSV download buttons.
![Downloads rail panel](../../assets/screenshots/bulk/rail-downloads.png)

**KPI Summary** — Total/Success/Failed counts from the most recent Generate Reports run (see above),
not a count of incidents matching the current filter.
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
