---
title: Module Map
---

# Module Map

**Category:** Diagnostics · **URL:** `/module-map`

Static (AST-based, no code execution) import-graph analyzer of the platform's own codebase —
identifies which `.py` files under each registered module (plus `common/`) are actually reachable
from a real entry point, versus orphaned/dead files.

![Module Map page](../../assets/screenshots/module_map/module-map.png)

## Workflow

```workflow
1. Scan runs get_module_map() over every registered module + common/, parsing each .py with the ast module
2. A toolbar KPI bar shows Modules / Files / Used / Unused / Review counts platform-wide
3. Pick a module (auto-selects one on load) to see a 3-column diagram: Called From, its own files (used/unused/parse-error), Depends On — pan/zoom the diagram, hover a node to highlight its connections, and use the legend to read node colors
4. Switch to the Files tab for the same data as a filterable table (rail's module search filters it; there is no column-sort — the table is filter-only)
5. Select unused files (a selection bar tracks the count across both tabs) and Move Unused
6. Server re-scans fresh at that instant and only moves files still classified unused — files are moved to unused/, never deleted
```

Diagram and Files are separate tabs, not shown together. A **Rescan** button plus a last-scan
timestamp let you force a fresh scan instead of relying on the one taken at page load.

## Confidence caveat

Detects dynamic `importlib.import_module()` / `__import__()` loads, but cannot detect an external
process spawning another script via `subprocess` — a manual check at write time found none of those
in this platform, but that's a point-in-time fact, not a structural guarantee.

Not offered for standalone download — see
[Standalone Modules](../00-overview/standalone-packaging.html) for why.

## Icon rail panels

**Modules** — the module picker that drives the 3-column Called From / Files / Depends On diagram.
![Modules rail panel](../../assets/screenshots/module_map/rail-modules.png)

## Clear Workspace

Clears the module search box and re-runs the filter (a module-specific fix over the generic default,
which only blanked the box without re-applying the filter). See
[UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for the generic behavior every
module starts from.

## Key files

`module_map/module_map_routes.py` · `common/utils/dependency_analyzer.py` (`SCOPE_DIRS`,
`PROJECT_ROOT`) · destination `unused/`
