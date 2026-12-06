---
title: Platform Overview
---

# Ops Platform — Help Center

The Ops Platform is an internal toolset for Windchill Operations work — incident tracking, RCA
reporting, DCN/Change Notice automation, file comparison/conversion, and a set of engineering
diagnostics and admin tools. Its **25 launchable modules across 6 workspaces** share one Flask
server, one login, one navigation shell (the top bar + waffle menu + home page), and one set of
appearance/theme settings — per environment; see "Environments" below.
[Incident Closure](../01-operations/incident-closure.html) is a documented workflow reached from
Gantt rather than a separate home-page tile. The DEVA-only Module Builder is intentionally outside
this user-facing Help Center.

This help center is the standalone, browsable counterpart to the in-app "?" help flyout every module
carries — same source facts, organized so you can read the whole platform end to end, print a page,
or hand a teammate a link instead of clicking through the UI. **It is meant to be kept up to date by
hand** as modules change: edit the relevant file under `content/`, then re-run
`python ops_platform_help_center/tools/build_site.py` to regenerate the browsable site under `site/`.

## Sign in and enter the workspace

The v1.0.0 journey begins at the branded sign-in page. Enter your username and password, optionally
select **Keep me signed in**, then choose **Sign in**. **Forgot password?** opens the current-password
verification flow; **Create an account** appears only when an administrator has enabled self sign-up.

![Ops Platform v1.0.0 sign-in page](../../assets/screenshots/login/login.png)

After successful authentication, the platform briefly displays the post-login landing page while it
loads the user's preferences, checks system health, and prepares Quick Launch. Choose **Skip to
workspace** to continue immediately; otherwise the page advances automatically.

![Post-login landing page preparing the workspace](../../assets/screenshots/welcome/post-login-welcome.png)

The home page then presents Quick Launch, the complete module catalog, favorites and user-specific
visibility choices. Administrators also receive the Admin Preferences tile.

![Ops Platform home page — Quick Launch and All Modules](../../assets/screenshots/home/home-quicklaunch.png)

## Where to start

- **New to the platform?** Read [How Login Works](accounts-permissions.html) first, then pick a
  module below that matches what you're trying to do.
- **Need a one-page inventory of every feature, button, and option?** Use the
  [Complete Feature & Control Index](feature-control-index.html).
- **Don't recognize a UI term** (waffle menu, icon rail, fly panel, sub-toolbar...)? See
  [UI Nomenclature](ui-nomenclature.html) — every region of the app, labeled on a real screenshot.
- **Understanding how it all fits together?** See the [Architecture Overview](architecture.html) —
  client → server → background automation → data → external integrations, with a full diagram.
- **Configuring appearance or admin-only settings?** See
  [Preferences & Module Settings](preferences-module-settings.html) for step-by-step changes and
  screenshots, or [Settings & Themes](settings-themes.html) for the appearance model.
- **Need to hand someone a single module without giving them the whole platform?** See
  [Standalone Modules](standalone-packaging.html).
- **Managing accounts, roles, or module access?** See [Manage Users (Admin Console)](../06-admin/manage-users.html).

## Modules, by category

### Operations
| Module | Purpose |
|---|---|
| [Command Center](../01-operations/command-center.html) | Cross-tool rollup — Unified Work Queue and editable Team Command Board across SNOW/Azure/PTC/Outlook/Windchill, plus background PROD-failure, stuck-job, and aging-mail alerts |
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
| [Debug Studio](../05-diagnostics/debug-studio.html) | Optional analysis-service root-cause analysis and staged, reviewable code fixes for any local codebase |
| [Windchill Debugger](../05-diagnostics/windchill-debugger.html) | Local, doc-grounded diagnosis for Windchill product errors — matched against PTC's own Windchill Help Center documentation, no external AI call |
| [Module Map](../05-diagnostics/module-map.html) | Static import-graph scan of this platform's own code — find dead files and move them to `unused/` |

### Admin
| Module | Purpose |
|---|---|
| [Automation Controls](../06-admin/automation-controls.html) | Enable, disable, or pause scheduled production collectors by module and tracker from one admin view |
| [Notification Controls](../06-admin/notification-controls.html) | Manage member email subscriptions and deliberately trigger individual OPS notifications for verification |
| [Data Rehost](../06-admin/env-data-sync.html) | Diff and selectively pull PROD's operational data into TEST/DEVA, with an automatic pre-overwrite backup |
| [Release Manager](../06-admin/release-manager.html) | Promote code DEV → TEST/PROD through a gated Deploy → Validate → Finalize pipeline, versioned and rollback-able |
| [Manage Users](../06-admin/manage-users.html) | Accounts, roles, the 5-capability module ACL, login security monitoring, Process Monitor, Host ID, per-tracker Automations |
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

## Admin Console showcase

The **Admin Console** is the companion desktop control room for the whole deployment. It stays
available independently of the three Ops Platform servers and presents PROD, DEVA, and TEST as
separate live environment cards.

![Admin Console dashboard with one operational card per environment](../../assets/screenshots/admin_console/dashboard.png)

| Capability | What the operator can see or do |
|---|---|
| Environment status | Port, folder, PID, process owner, RUNNING/STOPPED state, and signed-in user presence, refreshed automatically every five seconds |
| Process lifecycle | Start, Stop, and Restart one environment; Refresh immediately; inspect the captured stdout/stderr log when startup fails |
| Open and share | Open the environment in the native window or OS browser, open Manage Users, and copy a LAN-reachable link |
| Operational shortcuts | Open Automation Controls, Release Manager, Debug Studio, or Data Rehost when available for that environment |
| Automation | Run the supported collectors once, or enable/pause background automation per module and environment |
| Notifications | Open the authenticated Notification Controls page to maintain recipients, subscriptions, and individual send tests |
| Recovery | Clear the Admin Console's saved browser cache/profile when saved credentials or embedded windows misbehave |
| Diagnostics | Run the read-only Troubleshoot check for UI freshness, startup files, listeners, and restart permissions across PROD, DEVA, and TEST |

![Admin Console environment card with live log expanded](../../assets/screenshots/admin_console/card-with-log.png)

![Admin Console read-only troubleshooting results](../../assets/screenshots/admin_console/troubleshoot-modal.png)

The icons that **open** an automation page and those that **run** automation are intentionally
separate actions—always read the tooltip before clicking. Start/Stop/Restart and Run Automation
change live environment state; opening a page, viewing a log, copying a link, or refreshing status
does not. See the complete [Admin Console guide](../06-admin/admin-console.html) for every icon,
automation matrix, desktop-client behavior, and troubleshooting procedure.
