# Support Emails Cache and Table Flow

## Purpose

Support Emails uses the same general pattern as PROD Failures and SNOW Incidents: collected history is normalized into a persistent cache, partitioned into Excel sheets, and served to the table by a read-only API. KPI clicks load only the relevant category sheet.

## Files

| Purpose | Path |
|---|---|
| Outlook history | `data/history/support_emails_history.csv` |
| Normalized JSON cache | `data/cache/support_emails_cache.json` |
| Category workbook | `data/cache/support_emails_by_category.xlsx` |
| Loader/cache code | `operations_center/module/ops_center_data_loader.py` |
| API routes | `operations_center/operations_center_routes.py` |
| KPI and table behavior | `operations_center/statics/operations_center.js` |
| UI template | `operations_center/templates/operations_center.html` |
| Regression tests | `tests/test_ops_center_support_kpis.py` |

The two files under `data/cache` are generated artifacts. If deleted while the application is stopped, they are rebuilt from the history CSV during the next Support load.

## Complete data flow

```text
Outlook Support Inbox
    -> ops_support_email_collector.py
    -> append to support_emails_history.csv
    -> load_support_mails(limit=0)
    -> normalize, deduplicate, sort
    -> support_emails_cache.json
    -> support_emails_by_category.xlsx
    -> /api/operations-center/support-email-table?category=...
    -> Support Emails table
```

Collection and table reads are intentionally separate. Reading a category sheet never launches Outlook automation.

## History normalization and deduplication

`load_support_mails()` first tries `support_emails_cache.json`. The cache is valid only when its schema version and recorded history-file state match the current source CSV.

When the cache is missing or stale, the loader reads the complete history and normalizes collector fields:

| Collector field | Display field |
|---|---|
| `date_received` | `Date Received` |
| `name` | `Name` |
| `subject` | `Subject` |
| `importance` | `Importance` |
| `category` | `Categories` |

Rows are deduplicated using Outlook `entry_id`. Older rows without an entry ID use Date Received, Name, Subject, and Categories as a fallback identity. The final rows are sorted newest first.

Cache writes use temporary files followed by an atomic replacement so readers do not see partially written data.

## Cache validation

The JSON cache stores:

- `_SUPPORT_CACHE_VERSION`;
- source CSV size;
- source CSV modification time in nanoseconds;
- normalized rows.

The current schema version is `2`. Increment `_SUPPORT_CACHE_VERSION` whenever the normalized data shape or workbook layout changes. This prevents an older workbook layout from being treated as current.

When Outlook collection appends history, the CSV state changes. The next `load_support_mails()` call invalidates the old cache and rebuilds both generated files.

## Workbook structure

`support_emails_by_category.xlsx` contains:

- `Support_Email`: all normalized, deduplicated messages;
- `Category_Index`: the exact Outlook category-to-sheet mapping;
- one sheet for every individual Outlook category found in history.

Outlook may assign multiple comma-separated categories to one email. Each category is split into an individual value, and the email is included in every applicable sheet. For example, `Awaiting AOM, Information` is included in both the Awaiting AOM and Information sheets.

Excel names are sanitized and limited to 31 characters. A stable hash suffix resolves name collisions. Frequently used categories have readable sheet names:

| Outlook category | Sheet |
|---|---|
| Action Required | `Action_Required` |
| Awaiting AOM | `Awaiting_AOM` |
| Awaiting Vendor | `Awaiting_Vendor` |
| Awaiiting L3 | `Awaiting_L3` |

`Awaiiting L3` is the spelling currently present in Outlook data. The user-facing KPI is labeled **Awaiting L3**.

## Table API

The read-only table endpoint is:

```text
GET /api/operations-center/support-email-table?category=<category>
```

`load_support_mails_for_table()` uses `Category_Index` to locate and read the requested category sheet. `ALL` reads `Support_Email`.

The sidebar Category dropdown remains populated from real Outlook values. If it supplies a composite category string that has no individual sheet, the loader returns the consolidated sheet and the existing browser filter applies the exact dropdown value.

The collection endpoint remains:

```text
GET /api/operations-center/support-emails
```

It runs Outlook collection, appends history, and triggers cache validation/rebuilding.

## Support UI and KPI behavior

Opening Support Emails:

1. Builds the Category dropdown from actual Outlook data.
2. Selects Action Required by default.
3. Requests the `Action_Required` cache sheet.
4. Selects Pending Actions as the default KPI.

Support Emails does not display a Total KPI chip. Its clickable chips are:

| KPI | Requested cached category |
|---|---|
| Pending Actions | `Action Required` |
| Awaiting AOM | `Awaiting AOM` |
| Awaiting Vendor | `Awaiting Vendor` |
| Awaiting L3 | `Awaiiting L3` |

There is no Awaiting L1 KPI. If `Forwarded to L1` exists in Outlook, it still receives a normal category sheet.

Other Operations Center trackers retain their Total KPI count, but Total is display-only and cannot be clicked. Their other KPI chips remain interactive.

## Maintenance and troubleshooting

To force a clean Support cache rebuild:

1. Stop the application. This prevents an older running process from recreating an obsolete cache.
2. Delete only:
   - `data/cache/support_emails_cache.json`
   - `data/cache/support_emails_by_category.xlsx`
3. Restart the application or perform a Support data load.
4. Check `Category_Index` and the expected category sheets.

If a KPI count is present but its table is empty, verify:

- the exact Outlook spelling in `Category_Index`;
- the running server was restarted after backend changes;
- the browser loaded the latest `operations_center.js` asset version;
- the JSON cache version equals `_SUPPORT_CACHE_VERSION`;
- the workbook is not older than the JSON cache.

## Verification commands

```powershell
node --check operations_center/statics/operations_center.js
python -m py_compile operations_center/module/ops_center_data_loader.py operations_center/operations_center_routes.py
python -m pytest -q -p no:tmpdir tests/test_ops_center_support_kpis.py tests/test_ops_center_prod_failure_defaults.py tests/test_ops_center_snow_incident_sheets.py
```
