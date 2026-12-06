---
title: Event Viewer
---

# Event Viewer

**Category:** Diagnostics · **URL:** `/event-viewer`

Cross-module log search — reads every module's own `<module>/logs/<name>.log` files into one
searchable view, plus a read-only environment-variable inspector. Distinct from
[Log Analyzer](log-analyzer.html), which parses Windchill's own log4j files client-side.

![Event Viewer page](../../assets/screenshots/event_viewer/event-viewer.png)

## Workflow

```workflow
1. Modules are auto-discovered from any folder with a logs/ directory
2. Filter by module, level, user/machine, keyword, and date range
3. Optionally include archived (rotated) logs, not just the live file
4. Download up to 50,000 matching rows as CSV or plain text
5. Separately, browse Project-wide or per-module environment variables (secrets masked)
```

## Notes

"User"/"Machine" reflect the OS account/hostname of the machine running the Flask process, not a
per-request login identity — blank for log lines written before this feature existed. Multi-line
tracebacks are kept as one entry, not split into rows. Environment variable values only refresh on
app restart.

## Clear Workspace

Resets this module's own filter controls (module, level, user/machine, keyword, date range) — not the
loaded log rows themselves. See
[UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for the generic behavior every
module starts from.

## Key files

`event_viewer/event_viewer_routes.py` · `common/utils/log_reader.py` · `common/utils/env_registry.py` ·
`event_viewer/help/event_viewer_help.py`
