# PROD Failure environment sheets and lazy table loading

## Purpose

The Operations Center can contain several thousand integration-failure records. Rendering every record when a user opens the PROD Failures table can block the browser and cause a "page isn't responding" warning.

The detailed failure table therefore loads one environment at a time from an environment-partitioned Excel workbook. No history rows are discarded or capped. Dashboard calculations continue to use the complete consolidated history.

## Architecture

```text
Outlook Integration Failure folder
              |
              v
ops_integration_failure_collector.py
              |
              v
integration_failures_history.csv        Canonical append-only input
              |
              v
load_integration_failures()              Normalize, deduplicate, sort
              |
              +--> integration_failures_cache.json
              |        Full consolidated cache used by dashboard services
              |
              +--> integration_failures_by_environment.xlsx
                       Integration_Failure (all consolidated rows)
                       PROD
                       QA
                       TEST
                       TESTB
                       DEVA
                       DEVB
                       ...one sheet for every detected environment
              
UI chip/dropdown --> table API --> requested workbook sheet(s) --> table rows
Dashboard       --> full consolidated cache/history --> KPIs and mini cards
```

## Files involved

| File | Responsibility |
| --- | --- |
| `operations_center/module/ops_integration_failure_collector.py` | Reads Outlook messages, extracts failure fields, rejects already-known failures, and appends new records. |
| `data/history/integration_failures_history.csv` | Canonical persisted failure history. This remains the input source. |
| `operations_center/module/ops_center_data_loader.py` | Normalizes and deduplicates history, maintains the JSON cache and partitioned workbook, and reads requested table sheets. |
| `data/cache/integration_failures_cache.json` | Full normalized failure cache. Its source metadata is checked against the CSV. |
| `data/cache/integration_failures_by_environment.xlsx` | Generated table-read workbook containing the complete main sheet and per-environment sheets. Do not treat it as the canonical input. |
| `operations_center/operations_center_routes.py` | Exposes the read-only environment table API. |
| `operations_center/statics/operations_center.js` | Connects KPI chips and the environment dropdown to lazy sheet loading. |
| `operations_center/templates/operations_center.html` | Provides the empty table body and versioned JavaScript asset reference. |
| `tests/test_ops_center_prod_failure_defaults.py` | Covers lazy loading, cache merging, workbook partitioning, and expected chip configuration. |

## Data collection and consolidation

1. The automation calls `get_integration_failures()` in `ops_integration_failure_collector.py`.
2. Outlook messages are converted to rows containing fields such as Failure Time, Integration, Object Number, Error Message, Environment, and Windchill Server.
3. Existing consolidated records are loaded and compared using this logical key:

   ```text
   normalized failure minute + object number + integration
   ```

4. Only genuinely new rows are appended to `integration_failures_history.csv`.
5. `update_integration_failure_cache(new_rows)` merges the new rows into the existing normalized cache.
6. `_normalise_failure_rows()` deduplicates, normalizes timestamps and environments, and sorts newest first.
7. `_write_failure_cache()` writes the JSON cache and then regenerates the environment workbook.

The workbook is also generated lazily if the API is called and the workbook is missing or older than the JSON cache.

## Workbook layout

The generated workbook is `data/cache/integration_failures_by_environment.xlsx`.

| Sheet | Contents |
| --- | --- |
| `Integration_Failure` | Every normalized, deduplicated failure. This is the consolidated main sheet. |
| `PROD` | Only rows whose normalized Environment is PROD. |
| `QA` | Only QA rows. |
| `TEST` | Only TEST rows. |
| `TESTB` | Only TESTB rows. |
| `DEVA` | Only DEVA rows. |
| `DEVB` | Only DEVB rows. |
| Other detected names | Automatically created for environments such as DEVC, QB, MBM, or INT-VCE. |
| `UNKNOWN` | Rows with an empty or UNKNOWN environment. |

Sheet names are uppercased, made Excel-safe, and limited to 31 characters. An environment does not need to be hardcoded before its sheet can be created.

The workbook is a generated read optimization. Manual edits to it can be overwritten during the next consolidation.

## Table API

The table uses this read-only endpoint:

```http
GET /api/operations-center/integration-failure-table?environment=PROD
```

Typical response:

```json
{
  "success": true,
  "environment": "PROD",
  "count": 230,
  "data": []
}
```

The `data` array contains the selected environment's complete row set. There is no 500- or 1000-row display cap.

Supported request forms:

| Query value | Workbook read |
| --- | --- |
| `PROD` | `PROD` sheet only |
| `TESTB` | `TESTB` sheet only |
| `DEVA,DEVB` | Reads and combines both requested sheets |
| `ALL` | Reads the `Integration_Failure` main sheet |

The loader reads requested sheets with string data types so identifiers such as object numbers are not unintentionally converted to numeric values.

## UI chip wiring

The Failure table KPI chips are configured in `OPS_KPI_CONFIG.failure` in `operations_center.js`.

The chip index-to-sheet mapping in `filterByKpi()` is:

| Chip index | Label | API environment value |
| ---: | --- | --- |
| 0 | PROD | `PROD` |
| 1 | QA | `QA` |
| 2 | TEST | `TEST` |
| 3 | TESTB | `TESTB` |
| 4 | DEVA | `DEVA` |
| 5 | DEVB | `DEVB` |

When a chip is clicked:

1. `filterByKpi("failure", chipIndex)` selects the chip.
2. The chip index is translated to an environment value.
3. The Environment dropdown is synchronized with that value.
4. The Windchill Server dropdown is reset to All.
5. `loadFailureTableEnvironment(environment)` calls the table API.
6. The returned rows replace `window.failureTableData`.
7. `_opsRenderTable("failure", ...)` creates table rows only for that environment.
8. Server and date filters are applied to the newly rendered rows.

PROD is selected and loaded when the Failure section first opens.

The Total Failed chip requests `ALL`, clears the environment filter, and reads the consolidated `Integration_Failure` sheet. Because that intentionally renders every row, it can be slower than an environment chip.

## Environment dropdown behavior

The sidebar Environment dropdown uses the same `loadFailureTableEnvironment()` function as the chips. Selecting an environment therefore reads that environment's sheet rather than filtering a previously rendered all-history table.

Environments without a visible KPI chip, such as DEVC or UNKNOWN, remain accessible from the dropdown. Changing the dropdown clears the selected KPI chip so a stale chip filter cannot hide the newly loaded rows.

## Dashboard behavior is intentionally unchanged

The dashboard still uses `window.failureData` and the complete consolidated dataset returned by `get_operations_dashboard_data()`.

The environment workbook and `window.failureTableData` are used only for detailed table population. Dashboard KPI counts, mini cards, alert calculations, digest logic, and other consumers continue to use the full normalized cache/history.

This separation is important:

- `window.failureData`: full dataset for dashboard calculations.
- `window.failureTableData`: currently requested environment rows for DOM table rendering.

## Cache and rebuild behavior

`_FAILURE_CACHE_VERSION` invalidates incompatible JSON caches. When the version changes, the next full load rebuilds the cache and workbook from the CSV history.

The workbook is written to a temporary `.xlsx` file and atomically replaced after a successful write. This prevents the table API from reading a partially written workbook.

If workbook generation or reading fails, the loader logs a warning and falls back to filtering the consolidated in-memory failure data. Users still receive data, although the fallback does not provide the same I/O optimization.

## Adding or changing chips

When adding a chip, update both locations in `operations_center.js`:

1. The environment array in the Failure branch of `filterByKpi()`.
2. The corresponding entry in `OPS_KPI_CONFIG.failure.chips`.

The order must match exactly because the chip index selects the environment array entry.

Then update the static asset version in `operations_center.html` so browsers do not reuse an older JavaScript file, and update the assertions in `tests/test_ops_center_prod_failure_defaults.py`.

Creating a new workbook sheet usually requires no code change. If incoming rows contain a new Environment value, the next consolidation automatically creates its sheet.

## Verification

Run the focused regression tests from the repository root:

```powershell
python -m pytest tests/test_ops_center_prod_failure_defaults.py -q
```

Manual verification:

1. Open Operations Center and select PROD Failures.
2. Confirm PROD loads by default and the browser remains responsive.
3. Click QA, TEST, TESTB, DEVA, and DEVB.
4. Confirm each table contains only the selected environment and its server filter is populated.
5. Select an environment from the sidebar dropdown and confirm the table reloads.
6. Run the failure automation, then confirm newly collected rows appear on both `Integration_Failure` and their environment sheet.
7. Confirm dashboard counts and mini cards remain unchanged.

## Troubleshooting

### A chip shows zero or no rows

- Confirm the chip index mapping and `OPS_KPI_CONFIG.failure.chips` order match.
- Confirm the Environment value in source rows exactly matches the requested value after uppercasing.
- Check whether the expected sheet exists in `integration_failures_by_environment.xlsx`.
- Inspect the table API response in browser developer tools.

### A newly collected row is missing

- Confirm it was appended to `integration_failures_history.csv`.
- Check whether its deduplication key matches an existing failure.
- Confirm `update_integration_failure_cache()` ran after the append.
- Check application logs for workbook write warnings or an Excel file lock.

### Counts differ between a chip and the dashboard

The table chip represents the complete selected environment sheet, subject to visible table filters. Dashboard KPIs may use their configured date range, such as the default seven-day failure range. A difference can therefore be expected.

### The browser still serves old chips

Increment the version query value on the `operations_center.js` script tag in `operations_center.html`, restart/reload the application, and hard-refresh the browser.

