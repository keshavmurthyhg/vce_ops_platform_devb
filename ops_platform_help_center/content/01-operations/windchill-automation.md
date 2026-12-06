---
title: Windchill Automation (CN Automation)
---

# Windchill Automation

**Category:** Operations · **URL:** `/windchill-automation`

Browser-driven automation to reproduce PROD issues in TEST (or any registered environment) — search
parts, run Where Used, and create Change Notices — plus Excel-driven bulk test scenarios.

![Windchill Automation landing page](../../assets/screenshots/windchill_automation/windchill-automation.png)

## Workflow

```workflow
1. Connection panel: pick environment (TEST/PROD/custom), Launch Edge, log in, Test Connection
2. Search: product name + part types + lifecycle state + keyword, runs as a pollable background job
3. Where Used: tick parts from search results
4. Change Notice: name + description creates a CN and adds Resulting Objects
5. Test Scenarios: upload an Excel/CSV of part numbers, run DCN-from-Excel / validate-parts / bulk-where-used
```

Uses its own Selenium/Edge debug session on **port 9223** — deliberately separate from Windchill
Monitoring's port 9222, so the two modules' automation never collide if both are running at once.
Long operations (search, Where Used, CN creation, bulk scenarios) run as daemon threads with
in-memory job state, polled by the browser rather than blocking the request.

## Test Scenarios (bulk mode)

Upload `.xlsx` / `.xls` / `.xlsm` / `.csv` — the part-number column is auto-detected, or you can hint
it explicitly. Three scenario types then run against the parsed list: build a DCN from the sheet,
validate each part number exists, or run Where Used across the whole batch.

## Settings

**Environments registry** (admin-only) — add/edit/delete named environments (URL, credentials
approach) or seed the defaults (TEST = `testvcewindchill.got.volvo.net`, PROD =
`vcewindchill.got.volvo.net`). Reached via the rail's **Manage Environments** button, which opens the
Settings modal directly to this module's own section (not a fly panel — not pictured below for that
reason, same as every other Settings-modal shortcut).

## Icon rail panels

**Dashboard** — job status / recent results overview (default landing tab).
![Dashboard rail panel](../../assets/screenshots/windchill_automation/rail-dashboard.png)

**Connection** — pick environment, Launch Edge, log in, Test Connection.
![Connection rail panel](../../assets/screenshots/windchill_automation/rail-connection.png)

**Search** — product name + part types + lifecycle state + keyword form.
![Search rail panel](../../assets/screenshots/windchill_automation/rail-search.png)

**Change Notice** — name/description form for creating a CN from search results.
![Change Notice rail panel](../../assets/screenshots/windchill_automation/rail-change-notice.png)

**Test Scenarios** — upload an Excel/CSV part list and pick a scenario type.
![Test Scenarios rail panel](../../assets/screenshots/windchill_automation/rail-test-scenarios.png)

**Help** — this module's own in-app help flyout, reachable from the rail directly as well as the top-bar **?** icon.
![Help rail panel](../../assets/screenshots/windchill_automation/rail-help.png)

**Module Settings** — TOC into this module's Settings-modal sections — admin only.
![Module Settings rail panel](../../assets/screenshots/windchill_automation/rail-module-settings.png)

## Clear Workspace

Clears the product/keyword search inputs and suggestions dropdown, resets part-type/lifecycle-state
checkboxes to their defaults, clears the Change Notice name/description fields and the "include where
used" checkbox, and clears search results. See
[UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for the generic behavior every
module starts from.

## Key files

`Windchill_automation/windchill_automation_routes.py` · `Windchill_automation/module/wc_driver.py`
(environments registry, debug port 9223) · `module/wc_search.py` · `module/wc_change_notice.py` ·
`module/wc_excel.py` · `Windchill_automation/help/windchill_automation_help.py`
