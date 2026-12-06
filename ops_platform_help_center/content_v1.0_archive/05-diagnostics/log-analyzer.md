---
title: Log Analyzer
---

# Log Analyzer

**Category:** Diagnostics · **URL:** `/log-analyzer`

Browser-side parser/viewer for Windchill MethodServer log4j files. All parsing happens client-side in
JavaScript — nothing is uploaded to the server until you explicitly save a summary.

![Log Analyzer page](../../assets/screenshots/log_analyzer/log-analyzer.png)

## Workflow

```workflow
1. Select one or more MethodServer-*.log.* rotation files (multi-select supported)
2. Browser reads them locally, auto-sorts by filename, and merges chronologically (up to 500,000 entries)
3. Filter by timestamp range, level, thread, logger/class, user/session, or message text
4. Optionally open the Error Summary panel for KPI counts and top error patterns/loggers
5. Download Summary posts the final report to the server for a real file download
```

## Parsing format

Expected log4j line shape:
```
2026-06-25 10:58:56,336 ERROR [ajp-nio-127.0.0.1-8011-exec-103] wt.servlet.ServletRequestMonitor.request A546072 - message text
```
Parsed into Timestamp, Level, Thread, Logger, User, Message — multi-line stack traces are grouped
under their parent entry rather than treated as separate rows.

## Icon rail panels

**Open Files** — the file picker for MethodServer log rotation files.
![Open Files rail panel](../../assets/screenshots/log_analyzer/rail-open-files.png)

**Filter & Search** — timestamp range, level, thread, logger, user/session, message text.
![Filter & Search rail panel](../../assets/screenshots/log_analyzer/rail-filter-search.png)

**Error Summary** — KPI counts, top error patterns, top loggers.
![Error Summary rail panel](../../assets/screenshots/log_analyzer/rail-error-summary.png)

## Clear Workspace

Aborts any in-flight parse, clears the loaded entries and level list, hides the table/raw/error
views, and clears the search/filter inputs and the file picker. See
[UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for the generic behavior every
module starts from.

## Key files

`log_analyzer/log_analyzer_routes.py` · `log_analyzer/templates/log_analyzer.html` ·
output `outputs/log_analyzer/log_summary_<timestamp>.txt` · `log_analyzer/help/log_analyzer_help.py`
