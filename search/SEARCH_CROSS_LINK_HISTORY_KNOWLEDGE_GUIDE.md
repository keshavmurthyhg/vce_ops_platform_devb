# Search Cross-Link History Knowledge Guide

This guide explains how the Search module builds, stores, loads, and displays cross-linked AZURE, SNOW, PTC, and AOM records. It documents the performance redesign completed on 5 December 2026, including the previous behavior, the new workbook format, the reverse-link logic, Search wiring, validation, and future troubleshooting.

## Purpose

Search results contain relationships between multiple tracking systems. For example, one ServiceNow incident can reference:

- a PTC vendor case;
- an Azure bug;
- an AOM/VPA user story;
- PTC knowledge articles;
- Windchill DCN numbers; and
- Windchill part numbers.

Those relationships must be visible from both directions. A SNOW row must show its linked trackers, while an AZURE, PTC, or AOM row must show the incident that references it.

The current design prepares these relationships once in a history workbook. Normal Search requests read the prepared data and return it in one response. The table no longer performs a separate relationship request for every displayed row.

## Architecture summary

```text
Source files
  data/Azure.csv
  data/Snow.xlsx
  data/Ptc.csv
  data/AOM_user_stories.csv or .xlsx
          |
          v
search/module/data_loader.py
  normalize all four sources
  calculate SNOW forward links
  materialize reverse links on AZURE/PTC/AOM rows
          |
          v
data/history/unified_search_cross_links.xlsx
  AZURE | SNOW | PTC | AOM | Cross Links | Metadata
          |
          v
load_data() -> one combined in-memory DataFrame
          |
          v
POST /search/issues
          |
          v
search/statics/search.js
  render links directly from returned row fields
```

## Files involved

| File | Responsibility |
| --- | --- |
| `search/module/data_loader.py` | Reads source files, normalizes records, creates reverse links, writes the history workbook, detects stale/legacy workbooks, loads the four source sheets, and caches the combined DataFrame. |
| `data/history/unified_search_cross_links.xlsx` | Materialized Search dataset. Contains four source sheets plus normalized cross-link and metadata sheets. |
| `search/search_routes.py` | Filters the combined DataFrame and serializes relationship fields into the `/search/issues` response. |
| `search/statics/search.js` | Renders relationship links and badges immediately from the Search response. Changes the relevant relationship header to `Incident` for single-source AZURE, PTC, or AOM views. |
| `search/templates/search.html` | Defines the Search table and relationship columns. |
| `tests/test_search_cross_link_index.py` | Verifies reverse-link creation, workbook sheets, and removal of table-level per-row requests. |
| `tests/test_search_kpi_breakdown.py` | Verifies source-aware relationship headers and that table rendering uses precomputed data. |

## Workbook structure

The workbook path is:

```text
data/history/unified_search_cross_links.xlsx
```

It contains six sheets.

| Sheet | Contents |
| --- | --- |
| `AZURE` | Azure bug rows with precomputed cross-links, including reverse SNOW incident links. |
| `SNOW` | ServiceNow incidents and their forward links to PTC, Azure, AOM, articles, DCNs, and parts. |
| `PTC` | PTC cases with reverse incident links and related cross-link values. |
| `AOM` | AOM/VPA user stories with reverse incident links and related cross-link values. |
| `Cross Links` | Normalized one-reference-per-row index with parent source, parent number, link type, reference, environment, and URL. |
| `Metadata` | Refresh time, record count, purpose, and refresh rule. |

The workbook intentionally has four source-specific data sheets instead of one large `Search Index` sheet. This makes source-level inspection and troubleshooting easier while retaining one combined Search dataset in memory.

### Shared relationship columns

Every source sheet uses the same normalized columns. The relationship fields consumed by Search are:

| Workbook column | API field | Meaning |
| --- | --- | --- |
| `Vendor Ticket` | `vendor_ticket` | PTC support case numbers. |
| `Azure Bug` | `azure_bug` | Azure bug IDs for SNOW rows; incident numbers for AZURE rows. |
| `Azure User Story` | `azure_user_story` | AOM/VPA story IDs for SNOW rows; incident numbers for AOM rows. |
| `PTC Articles` | `ptc_articles` | PTC article IDs related through the source incident. |
| `Incidents` | `incidents` | Reverse ServiceNow incident links for AZURE, PTC, and AOM rows. |
| `DCN Numbers` | `dcn_numbers` | Windchill DCN references, optionally with environment. |
| `Part Numbers` | `part_numbers` | Windchill part references, optionally with environment. |

Each relationship type has its own column. Incident numbers must only appear in
`Incidents`; they must never be stored under `Azure Bug`, `Azure User Story`, or
`PTC Articles`. A target row's own number is removed from its matching
relationship list, so a PTC case does not repeat itself under `Vendor Ticket`.

## How the data is built

### 1. Source records are normalized

`_build_data_from_sources()` reads the available source files and calls the existing source builders:

- `build_azure()`;
- `build_snow()`;
- `build_ptc()`; and
- `build_aom()`.

The resulting frames are concatenated into one common schema. Dates and priorities are normalized, missing values become empty strings, and every row receives a `Source` value.

### 2. SNOW provides the relationship authority

SNOW incidents contain the forward references extracted from incident fields such as resolution notes, work notes, and additional comments. Therefore, the reverse-link builder treats SNOW as the authoritative relationship source.

The key function is:

```python
_materialize_reverse_cross_links(df)
```

For every SNOW incident, it reads:

- `Vendor Ticket` for PTC cases;
- `Azure Bug` for AZURE records;
- `Azure User Story` for AOM records;
- `PTC Articles`;
- `DCN Numbers`; and
- `Part Numbers`.

### 3. Identifiers are normalized before matching

`_split_references()` handles comma-separated fields and performs source-specific normalization:

- empty and `nan` values are ignored;
- duplicate values are removed while order is preserved;
- AOM values such as `18170114|PROD` are matched by the ID before `|`;
- PTC values such as `C18129337` are matched without the leading `C`.

This allows a SNOW reference to match a source row even when its display format differs.

### 4. Reverse links are written onto target rows

The builder creates an index keyed by `(Source, Number)`. It then maps each SNOW reference to the matching source row.

Example input:

```text
SNOW INC111349851
  Vendor Ticket: C18129337
  Azure Bug: 914045
  Azure User Story: 18170114|PROD
  DCN Numbers: 130373WC|PROD
```

Materialized target values:

```text
AZURE 914045
  Incidents: INC111349851
  Vendor Ticket: 18129337
  Azure User Story: 18170114|PROD
  DCN Numbers: 130373WC|PROD

PTC 18129337
  Incidents: INC111349851
  PTC Articles: CS123
  Azure Bug: 914045
  Azure User Story: 18170114|PROD
  DCN Numbers: 130373WC|PROD

AOM 18170114
  Incidents: INC111349851
  Vendor Ticket: 18129337
  Azure Bug: 914045
  DCN Numbers: 130373WC|PROD
```

If several incidents reference the same target, `_merge_references()` keeps all unique incident numbers in stable order.

### 5. The workbook is written

`_write_unified_index()` adds hyperlink helper columns and creates the workbook.

For each source in this fixed order:

```text
AZURE, SNOW, PTC, AOM
```

it creates a separate sheet containing only that source's rows. Each sheet includes:

- a styled header;
- an Excel auto-filter;
- a frozen header row;
- readable column widths;
- direct record and reference hyperlinks; and
- all precomputed cross-link values.

The function also writes `Cross Links` and `Metadata`.

## When the workbook rebuilds

`_index_is_stale()` decides whether a rebuild is required.

A rebuild occurs when:

1. the workbook does not exist;
2. the workbook cannot be opened;
3. one or more required sheets are missing; or
4. a configured source file is newer than the workbook.

The required-sheet check is also the migration mechanism for the old workbook. A legacy workbook containing `Search Index`, `Cross Links`, and `Metadata` is automatically considered stale and rebuilt into the new six-sheet format.

The monitored source files are defined in `_SOURCE_PATHS`:

```python
data/Azure.csv
data/Snow.xlsx
data/Ptc.csv
data/AOM_user_stories.csv
data/AOM_user_stories.xlsx
```

## How Search loads the information

### Workbook load and memory cache

`load_data()` uses `_INDEX_LOCK` so only one thread can rebuild or load the workbook at a time.

It performs the following sequence:

1. Call `_index_is_stale()`.
2. Rebuild when necessary.
3. Compare the workbook modification time with `_INDEX_CACHE`.
4. Return a copy of the cached DataFrame when the modification time is unchanged.
5. Otherwise read `AZURE`, `SNOW`, `PTC`, and `AOM` with `pandas.read_excel()`.
6. Concatenate the four frames into one DataFrame.
7. Drop Excel-only hyperlink helper columns.
8. Read the refresh timestamp from `Metadata`.
9. Cache the combined DataFrame and return a copy.

The in-memory cache avoids reopening the workbook for every endpoint call. Returning a copy prevents request-level filtering or sorting from changing the cached source of truth.

### Search route serialization

`POST /search/issues` in `search/search_routes.py` calls `load_data()`, applies source, KPI, status, priority, group, date, and text filters, and serializes each matching row.

Relationship fields are passed directly into the JSON result:

```python
{
    "vendor_ticket": row.get("Vendor Ticket", ""),
    "azure_bug": row.get("Azure Bug", ""),
    "azure_user_story": row.get("Azure User Story", ""),
    "ptc_articles": row.get("PTC Articles", ""),
    "dcn_numbers": row.get("DCN Numbers", ""),
    "part_numbers": row.get("Part Numbers", ""),
}
```

No separate relationship lookup is needed for table rows.

### Browser rendering

`populateSearchTableRows()` in `search/statics/search.js` renders the fields already present on each result object.

The rendering rule depends on the row source:

- Every `azure_bug` value becomes an Azure work-item link.
- Every `azure_user_story` value becomes a VPA work-item link with an environment badge.
- Every `ptc_articles` value becomes a PTC article link.
- Every `incidents` value becomes a ServiceNow incident link.
- DCNs and parts use the existing Windchill badge renderer for every source.

The table always has a dedicated `Incidents` heading. It does not rename another
relationship column based on the active source filter.

## Preview dialog behavior

The table and the preview dialog intentionally use different loading strategies.

The table uses only precomputed workbook data. It does not call the relationship endpoint per row.

When a user explicitly opens one ticket preview, Search can still call:

```text
/api/command-center/tracker-preview-links
```

That on-demand preview request provides richer detail such as status, subject, owner, and the full incident report. One endpoint reference in `search.js` is therefore expected. Reintroducing the endpoint inside table rendering would recreate the original performance problem.

## Before and after

| Area | Before | After |
| --- | --- | --- |
| Workbook data sheets | One combined `Search Index` sheet. | Four source sheets: `AZURE`, `SNOW`, `PTC`, and `AOM`. |
| Reverse relationships | Calculated after rows appeared and displayed inside source-specific columns. | Materialized into a dedicated `Incidents` column during workbook refresh. |
| Table requests | Initial Search request plus one relationship request per visible AZURE/PTC/AOM row. | One Search request for the table. |
| Loading experience | Rows and relationship cells populated one by one; the loading status remained active. | Rows and cross-links render together from the returned data. |
| Source troubleshooting | Required filtering a single large sheet. | Each source can be inspected independently. |
| Workbook migration | No schema validation. | Missing required sheets force an automatic rebuild. |
| Preview detail | Loaded on demand. | Still loaded on demand; unchanged. |
| Normal Search cost | Included repeated server-side relationship scans. | Uses workbook-backed data plus an in-memory cache. |

## Performance expectations

There are two distinct operations:

### Workbook rebuild

A full rebuild reads and normalizes every source record, computes reverse links, and writes all workbook sheets. With approximately 11,000 records, this can take noticeable time. This is expected only when the workbook is missing, has the old schema, or source data has changed.

### Normal Search request

Once the workbook exists and the in-memory cache is warm, Search filters the combined DataFrame and returns the matching rows. Relationship cells should not load one by one and the browser should not issue table-level relationship requests.

## Troubleshooting guide

### Symptom: relationships still appear one by one

Check the browser Network panel while running a search.

Expected:

- one `/search/issues` request for the table;
- no `/api/command-center/tracker-preview-links` requests until a preview button is clicked.

If the relationship endpoint is called once per row, search `search/statics/search.js` for:

```text
enrichVisibleRelationshipRows
```

That function must not exist. Also confirm that `populateSearchTableRows()` does not call a relationship endpoint.

### Symptom: workbook still contains `Search Index`

Inspect the sheet names:

```powershell
python -c "from openpyxl import load_workbook; w=load_workbook('data/history/unified_search_cross_links.xlsx', read_only=True); print(w.sheetnames); w.close()"
```

Expected:

```text
['AZURE', 'SNOW', 'PTC', 'AOM', 'Cross Links', 'Metadata']
```

If the old format remains, verify that the running application uses the current `search/module/data_loader.py` and has permission to replace the workbook.

### Symptom: first Search request is slow

Check whether a rebuild is occurring:

- Is the workbook missing?
- Is a source file newer than the workbook?
- Are required sheets missing?
- Was the application restarted with an old workbook?

Compare modification times:

```powershell
Get-Item data\history\unified_search_cross_links.xlsx, data\Azure.csv, data\Snow.xlsx, data\Ptc.csv, data\AOM_user_stories.csv |
    Select-Object Name, Length, LastWriteTime
```

The first request after changed source data may rebuild the workbook. Repeated requests with unchanged sources should not.

### Symptom: Search rebuilds on every request

Run `_index_is_stale()` directly:

```powershell
python -c "from search.module.data_loader import _index_is_stale; print(_index_is_stale())"
```

If it always returns `True`:

1. verify all six required sheets exist;
2. compare source and workbook modification times;
3. confirm the workbook opens without corruption;
4. verify application write access to `data/history`; and
5. check whether another process continually rewrites a source file.

### Symptom: a target record has no incident link

Work from the relationship authority outward:

1. Find the expected incident in the `SNOW` sheet.
2. Confirm its forward-reference column contains the target ID.
3. Confirm the target row exists in its source sheet.
4. Compare normalized identities.

Common mismatches:

| Source | SNOW representation | Target-row representation | Matching rule |
| --- | --- | --- | --- |
| PTC | `C18129337` | `18129337` or `C18129337` | Remove leading `C`. |
| AOM | `18170114|PROD` | `18170114` | Match the value before `|`. |
| AZURE | `914045` | `914045` | Exact trimmed string. |

If the forward reference is absent from SNOW, troubleshoot the SNOW extraction logic rather than the reverse-link builder.

### Symptom: duplicate incident or cross-link values

`_split_references()` and `_merge_references()` deduplicate exact normalized strings while preserving order. Check for formatting differences such as:

- leading or trailing spaces;
- a PTC `C` prefix;
- inconsistent case;
- different environment suffixes; or
- IDs imported by Excel as decimal-like strings.

Normalize new identifier formats before adding them to the target index.

### Symptom: incident number opens the wrong system

Check both the field and row source. The same normalized field has different link behavior by source. In `search.js`, verify that:

- AZURE/AOM/PTC incident values use the ServiceNow URL;
- SNOW Azure bug values use the VCEWindchillPLM Azure URL;
- SNOW user stories use the VPA Azure URL; and
- SNOW articles use the PTC article URL.

### Symptom: Search shows old data after a successful rebuild

The cache key is the workbook modification time. Confirm the workbook timestamp changed. If a long-running process has an unexpected stale cache, restart the application once and retest. Do not add per-request workbook reads as a workaround; that would remove the intended cache benefit.

### Symptom: workbook cannot be written

Look for:

- the workbook being open and locked in Excel;
- insufficient write permission on `data/history`;
- antivirus or synchronization software holding the file;
- low disk space; or
- a second application process rebuilding at the same time.

Close Excel, stop duplicate application processes, and retry the rebuild.

## Manual rebuild and inspection

Force a rebuild:

```powershell
python -c "from search.module.data_loader import rebuild_unified_index; df, info = rebuild_unified_index(); print(len(df), info)"
```

Load the workbook through the same path used by Search:

```powershell
python -c "from search.module.data_loader import load_data; df, info = load_data(); print(len(df), info); print(df.groupby('Source').size())"
```

Inspect workbook row counts:

```powershell
python -c "from openpyxl import load_workbook; w=load_workbook('data/history/unified_search_cross_links.xlsx', read_only=True); print({s:w[s].max_row-1 for s in ('AZURE','SNOW','PTC','AOM')}); w.close()"
```

The 5 December 2026 rebuild produced this reference snapshot:

| Source | Rows |
| --- | ---: |
| AZURE | 1,868 |
| SNOW | 2,445 |
| PTC | 5,921 |
| AOM | 1,169 |
| Total | 11,403 |

Counts will change as source data changes. They are included only as a known-good reference for the initial migration.

## Validation

Run the focused regression suite:

```powershell
python -m pytest tests/test_search_cross_link_index.py tests/test_search_kpi_breakdown.py tests/test_search_ui_preview_parity.py tests/test_search_global_identifiers.py -q -p no:cacheprovider
```

The migration was validated with 13 passing tests.

Key test coverage includes:

- reverse incident links for AZURE, PTC, and AOM;
- propagation of DCN and part references;
- creation of four source-specific sheets;
- removal of the legacy `Search Index` sheet;
- absence of table-level per-row relationship enrichment;
- preservation of the on-demand preview endpoint;
- relationship heading behavior; and
- global identifier searching.

## Safe extension rules

When adding a new relationship type:

1. Add it to the common normalized DataFrame schema.
2. Extract it on the authoritative source row.
3. Define how its identifier must be normalized.
4. Materialize its reverse mapping during workbook creation.
5. Include it on all four source sheets if Search needs it.
6. Serialize it in `search/search_routes.py`.
7. Render it directly in `search.js` without a per-row request.
8. Add workbook, API, rendering, and no-N-plus-one regression tests.

When adding another top-level source, update all of the following together:

- source readers and builders;
- `_SOURCE_PATHS`;
- reverse-link matching rules;
- workbook source-sheet creation;
- required sheets in `_index_is_stale()`;
- `load_data()` sheet list;
- route URL selection;
- JavaScript rendering and dynamic headings; and
- focused tests.

## Design constraints to preserve

- Do not restore relationship fetches inside table-row rendering.
- Keep the preview dialog on demand; it may load richer data after user action.
- Keep SNOW as the relationship authority unless a documented source-of-truth change is made.
- Preserve stable deduplication so the workbook and UI do not reorder links unpredictably.
- Keep the source sheets on the same normalized schema so they can be concatenated safely.
- Return copies of the cached DataFrame so request filters do not mutate shared state.
- Treat a missing or legacy workbook schema as stale and rebuild it.
- Update tests whenever workbook sheet names or relationship-column meanings change.

## Quick support checklist

When Search cross-links are reported as slow or missing, check in this order:

1. Confirm the workbook has the six expected sheets.
2. Confirm the expected forward reference exists on the SNOW row.
3. Confirm the target ID normalizes to an existing AZURE, PTC, or AOM row.
4. Confirm `_index_is_stale()` becomes `False` after rebuild.
5. Confirm `load_data()` returns the expected source and relationship values.
6. Confirm `/search/issues` contains those values.
7. Confirm the browser makes no relationship calls while merely rendering the table.
8. Confirm source-specific JavaScript renders the field as the correct link type.
9. Run the focused regression suite.

Following this sequence isolates whether the problem is in source extraction, workbook materialization, workbook loading, route serialization, or browser rendering.
