---
title: Platform Overview
---

# Ops Platform — Help Center

The Ops Platform is an internal toolset for Windchill Operations work — incident tracking, RCA
reporting, DCN/Change Notice automation, file comparison/conversion, and a set of engineering
diagnostics and admin tools. Its 23 modules (22 with a home-page tile, plus
[Incident Closure](../01-operations/incident-closure.html) which is reached only from Gantt) each
share one Flask server, one login, one navigation shell (the top bar + waffle menu + home page), and
one set of appearance/theme settings — per environment; see "Environments" below.

This help center is the standalone, browsable counterpart to the in-app "?" help flyout every module
carries — same source facts, organized so you can read the whole platform end to end, print a page,
or hand a teammate a link instead of clicking through the UI. **It is meant to be kept up to date by
hand** as modules change: edit the relevant file under `content/`, then re-run
`python ops_platform_help_center/tools/build_site.py` to regenerate the browsable site under `site/`.

![Ops Platform home page — Quick Launch and All Modules](../../assets/screenshots/home/home-quicklaunch.png)

## Where to start

- **New to the platform?** Read [How Login Works](accounts-permissions.html) first, then pick a
  module below that matches what you're trying to do.
- **Don't recognize a UI term** (waffle menu, icon rail, fly panel, sub-toolbar...)? See
  [UI Nomenclature](ui-nomenclature.html) — every region of the app, labeled on a real screenshot.
- **Understanding how it all fits together?** See the [Architecture Overview](architecture.html) —
  client → server → background automation → data → external integrations, with a full diagram.
- **Configuring appearance or admin-only settings?** See
  [Settings & Themes](settings-themes.html).
- **Need to hand someone a single module without giving them the whole platform?** See
  [Standalone Modules](standalone-packaging.html).
- **Managing accounts, roles, or module access?** See [Manage Users (Admin Console)](../06-admin/manage-users.html).

## Modules, by category

### Operations
| Module | Purpose |
|---|---|
| [Operations Center](../01-operations/operations-center.html) | Live unified view of incidents, support emails, Azure/PTC/integration failures — the usual starting point |
| [Windchill Monitoring](../01-operations/windchill-monitoring.html) | Selenium-driven scraping of Windchill's own health: integration failures, WVS job queue, CAD worker stats, cadadmin checkouts |
| [Windchill Automation](../01-operations/windchill-automation.html) | Search TEST Windchill, run Where Used, create Change Notices, and run Excel-driven bulk scenarios to reproduce PROD issues |
| [Gantt Chart](../01-operations/gantt.html) | Daily progress tracking across incidents/Azure/PTC/failures/support emails, exportable |
| [Incident Checklists](../01-operations/checklist.html) | Auto-generated pass/fail resolution checklist per incident, by domain type |
| [Incident Closure](../01-operations/incident-closure.html) | Sub-feature reached from Gantt's "Mark Resolved" — packages an RCA + checklist + Gantt export zip and auto-resolves linked items |
| [Leave Tracker](../01-operations/leave-tracker.html) | Team leave/working-hours calendar, ledger, and org holiday calendar — a year-on-year replacement for the old Excel sheet |

### Analytics
| Module | Purpose |
|---|---|
| [DCN Analytics Dashboard](../02-analytics/dcn-analytics.html) | Trends and history for skipped DCN sequence numbers, with a scheduled Windchill saved-search collector |
| [Search Module](../02-analytics/search.html) | Cross-tracker search across SNOW, Azure, PTC, and AOM user stories |

### Reports & Documents
| Module | Purpose |
|---|---|
| [RCA Report Generator](../03-reports-documents/report.html) | Create, preview and download a single incident's root cause analysis report (Word/PDF/PPT/ZIP) |
| [Bulk Generator](../03-reports-documents/bulk.html) | Generate RCA Word/PDF documents for many incidents at once, filtered from `Snow.xlsx` |
| [Document Converter](../03-reports-documents/converter.html) | Convert a Windchill RCA PowerPoint into a structured RCA document (and back again) |
| [RCA Diagram Builder](../03-reports-documents/rca-diagram.html) | Interactive 5-Why and Fishbone diagrams, auto-seeded from an incident's RCA text, exportable alongside the rest of the RCA paperwork |

### Compare & Merge
| Module | Purpose |
|---|---|
| [Excel Compare](../04-compare-merge/excel-compare.html) | Row/cell-level diff between two Excel workbooks, sheet by sheet |
| [Word Compare](../04-compare-merge/word-compare.html) | Section-aware diff between two Word documents, with tracked-change-style highlighting |
| [Excel Merge](../04-compare-merge/excel-merge.html) | Merge two ServiceNow exports on a unique key column into one deduplicated workbook |

### Diagnostics
| Module | Purpose |
|---|---|
| [Log Analyzer](../05-diagnostics/log-analyzer.html) | Parse Windchill MethodServer log4j files entirely in the browser |
| [GZ Reader](../05-diagnostics/gz-reader.html) | Stream-decompress and search `.gz` Windchill JMX exports |
| [Event Viewer](../05-diagnostics/event-viewer.html) | Search every module's own activity log in one place, plus a read-only environment-variable inspector |
| [Debug Studio](../05-diagnostics/debug-studio.html) | AI-assisted (Claude) root-cause analysis and staged, reviewable code fixes for any local codebase |
| [Module Map](../05-diagnostics/module-map.html) | Static import-graph scan of this platform's own code — find dead files and move them to `unused/` |

### Admin
| Module | Purpose |
|---|---|
| [Data Rehost](../06-admin/env-data-sync.html) | Diff and selectively pull PROD's operational data into TEST/DEVA, with an automatic pre-overwrite backup |
| [Release Manager](../06-admin/release-manager.html) | Promote code DEV → TEST/PROD through a gated Deploy → Validate → Finalize pipeline, versioned and rollback-able |
| [Manage Users](../06-admin/manage-users.html) | Accounts, roles, the 5-capability module ACL, login security monitoring, Process Monitor, Host ID |
| [Admin Console](../06-admin/admin-console.html) | A separate desktop app (not a page in here) that starts/stops/restarts PROD/DEVA/TEST from the outside, with quick access and automation control |

## Environments

This platform runs as multiple independent copies on the same machine — currently **PROD**, **DEVA**,
and **TEST** — each its own folder, its own port, its own `data/` (own accounts, own trackers), and
its own running Flask process. The colored pill next to "Ops Platform" in the top bar (e.g. `DEV`,
`DEVA`) always names *which copy you're actually in* — worth checking before you act on anything, since
the same module page looks identical in every environment.

![Home page in this environment — badge reads DEVA](../../assets/screenshots/home/home-deva-badge.png)

(Other screenshots throughout this help center were captured at different points and may show an
older `DEV` badge from before this platform was split into separate PROD/DEVA/TEST copies — the badge
text is the one thing that can differ page-to-page here; everything else about the UI is identical.)

The [Admin Console](../06-admin/admin-console.html) desktop app is what starts, stops, and monitors all
three environments at once from outside any of them — see that page for the full picture, including
the exact Port/Folder pairing for each (PROD on 5000, DEVA on 6020, TEST on 7020, at last check).

## Navigating the live app

- **Quick Launch / All Modules** on the home page shows what you have access to; the **waffle icon**
  (top-left of every module page) jumps directly between modules without returning home.
- The left **icon rail** inside a module opens filters/actions/settings without leaving the page — a
  new **Help Center** button at the bottom of every rail (just above Clear workspace) opens this site
  in a new tab.
- Click the **?** icon (top-right toolbar) on any page to open that module's in-app help flyout —
  the same content this help center draws from.
- <kbd>Esc</kbd> closes whatever panel/modal/flyout is open — the one platform-wide keyboard shortcut
  implemented today.

| Waffle Menu (open) | Help Flyout (open) |
|---|---|
| ![Waffle menu open, showing Quick Launch tiles](../../assets/screenshots/platform_ui/waffle-menu.png) | ![Help flyout open, topic list on the right](../../assets/screenshots/platform_ui/help-flyout-topics.png) |

Clicking a topic in the Help Flyout slides its content in from the left:

![Help flyout with a topic's content open](../../assets/screenshots/platform_ui/help-flyout-topic-content.png)

This help center, opened via the rail's new book icon, looks like this from inside the app:

![This help center, reached from the icon rail, served at /help-center/](../../assets/screenshots/platform_ui/help-center-from-app.png)
