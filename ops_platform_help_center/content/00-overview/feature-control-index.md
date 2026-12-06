---
title: Complete Feature & Control Index
---

# Complete Feature & Control Index

This is the one-page map of the application. Follow the linked module name for screenshots,
step-by-step workflows, permissions, data sources, outputs, troubleshooting, and implementation
notes. Labels below match the live UI wherever possible.

## Shared application controls

| Area | Controls and options | What they do |
|---|---|---|
| Top bar | Waffle menu, environment badge, release badge, global search, Help (`?`), Appearance, activity/status, Download, account menu | Switch modules, identify PROD/DEVA/TEST and release, search, open help/preferences, package modules, and manage the signed-in account |
| Home | Quick Launch, All Modules, favorite star, pin/unpin, hide/show tile | Personalize module discovery without changing permissions |
| Icon rail | Module panels, Module Settings, Help Center book, Clear workspace broom | Open passive panels, jump to settings/docs, or reset the current module's inputs |
| Settings: Appearance | Light, Dark, System, Snow, Windchill; accent; font size/style; text-color override | Browser-local appearance preferences |
| Settings: Files & Paths | Upload and output locations | Admin-only shared filesystem configuration |
| Settings: Data Sources | Live API versus local file choices for SNOW, Azure, and PTC | Admin-only source selection; restart after changing import-time configuration |
| Settings: Account | Company/environment URLs, usernames, configured-secret indicators | Admin-only connection configuration; stored secrets are never displayed back |
| Settings: Dashboard | Default Quick Launch tiles | Seeds dashboard choices for new accounts/roles |
| Download panel | Module or Full Platform; source ZIP or supported desktop app; include data/help options | Builds a standalone package without changing the running module |

See [UI Nomenclature](ui-nomenclature.html), [Settings & Themes](settings-themes.html),
[Accounts & Permissions](accounts-permissions.html), and
[Standalone Modules](standalone-packaging.html) for complete shared behavior.
For field-by-field change instructions and screenshots, see
[Preferences & Module Settings](preferences-module-settings.html).

## Operations workspace

| Module | Features | Main controls and options |
|---|---|---|
| [Command Center](../01-operations/command-center.html) | Cross-source KPIs, Unified Work Queue, editable Team Command Board, alerts, daily/monthly digests | Dashboard/Board tabs; source/status/owner/age filters; add/edit/move/delete board item; refresh; alert thresholds, recipients, schedules, and notification settings |
| [Operations Center](../01-operations/operations-center.html) | Support mail, PROD failures, SNOW incidents, Azure bugs, PTC cases, mapping, reports, digest | Source tabs; Data Sources, Reports, Prepare Digest, Filters, Module Settings; date/environment/server filters; refresh/upload/export; daily/weekly/summary/date-range formats |
| [Windchill Monitoring](../01-operations/windchill-monitoring.html) | Transaction failures, WVS queue, worker statistics, cadadmin checkout, Change Report, Distribution Targets, ONR history, Target Export | Dashboard, Automation, Export Reports, Module Settings; Run Now; per-tracker enable/interval/pause; CSV export; target system/from/to/status and Run & Export |
| [Windchill Automation](../01-operations/windchill-automation.html) | TEST Windchill search, Where Used, Change Notice creation, Excel-driven bulk scenarios | Search type/number/context filters; launch/connect Edge; Where Used; create CN; upload scenario workbook; validate/run/export; environment and automation options |
| [Gantt Chart](../01-operations/gantt.html) | Cross-source daily plan, progress notes, custom items, Excel export, resolution workflow | Date/view/source/owner/status filters; add/edit item; progress/status updates; sync/refresh; export; Mark Resolved and closure preview |
| [Incident Checklists](../01-operations/checklist.html) | Domain-specific resolution checklists, evidence/status tracking, reusable incident workflow | Incident/domain selection; pass/fail/pending state; notes/evidence; add/edit/reset/export checklist |
| [Incident Closure](../01-operations/incident-closure.html) | Linked-work preview, RCA/checklist/Gantt packaging, local resolution | Preview; closing PPT upload; checklist warning; confirm closure; download timestamped ZIP |
| [Leave Tracker](../01-operations/leave-tracker.html) | Working-hours calendar, planned/sick/comp-off leave, ledger, holiday calendar | Year/month/team-member views; add/edit/delete entry; leave type/duration/status; holiday management; filters and export |

## Analytics workspace

| Module | Features | Main controls and options |
|---|---|---|
| [DCN Analytics](../02-analytics/dcn-analytics.html) | Sequence-gap detection, historical trends, saved-search collection, charts and export | Job/date/status filters; refresh/run collection; saved-search names; per-job schedule/enable/pause; table/chart views and export |
| [Search](../02-analytics/search.html) | Cross-tracker search over SNOW, Azure, PTC, AOM and local history; ticket preview | Keyword; source chips; field/status/date filters; quick date versus custom range; Search, Reset, row Preview, pagination, export |

## Reports & Documents workspace

| Module | Features | Main controls and options |
|---|---|---|
| [RCA Report Generator](../03-reports-documents/report.html) | Incident lookup, editable RCA sections, preview, Word/PDF/PPT/ZIP generation | Incident/search; template and section editors; attachments/images; Preview; output format; Generate/Download |
| [RCA Diagram Builder](../03-reports-documents/rca-diagram.html) | Editable 5-Why and Fishbone diagrams seeded from incident RCA text | Diagram type; incident import; add/edit/remove causes; branch/category controls; zoom/reset; image/document export |
| [Bulk Generator](../03-reports-documents/bulk.html) | Filtered multi-incident RCA document generation | Source/upload; filters and row selection; output type; Generate; progress/errors; bundle download |
| [Document Converter](../03-reports-documents/converter.html) | PowerPoint/Word/PDF conversion, RCA extraction, slide preview | Input upload; conversion direction/type; slide/page preview; include/exclude options; Convert and Download |

## Compare & Merge workspace

| Module | Features | Main controls and options |
|---|---|---|
| [Excel Compare](../04-compare-merge/excel-compare.html) | Workbook/sheet/row/cell comparison with highlighted differences | Old/new upload; sheet and key-column selection; comparison options; Compare; filters; side-by-side/detail views; export |
| [Word Compare](../04-compare-merge/word-compare.html) | Section-aware document comparison with tracked-change-style output | Old/new upload; comparison mode/options; Compare; section navigation; additions/deletions filters; download result |
| [Excel Merge](../04-compare-merge/excel-merge.html) | Key-based merge and deduplication of ServiceNow exports | File uploads; sheet/key selection; precedence/duplicate handling; Merge; preview; workbook download |

## Diagnostics workspace

| Module | Features | Main controls and options |
|---|---|---|
| [Log Analyzer](../05-diagnostics/log-analyzer.html) | Client-side log4j parsing, severity/thread/class analysis, timelines, export | File/folder input; level/thread/logger/time/text filters; Analyze, Reset, row detail, charts, pagination, export |
| [GZ Reader](../05-diagnostics/gz-reader.html) | Stream-decompress and search `.gz` archives | File upload; text/case/regex filters; line/context controls; Search, Clear, pagination and export |
| [Event Viewer](../05-diagnostics/event-viewer.html) | Cross-module activity logs and masked environment-variable inspection | Module multi-select; level/user/machine/keyword/date; archived logs; row detail; CSV/text download; Project/Module scope; advanced OS variables |
| [Debug Studio](../05-diagnostics/debug-studio.html) | Local codebase indexing/search, AI root-cause analysis, staged diff review/apply | Project path; include/exclude patterns; search; file outline/preview; Analyze; model prompt/context; diff accept/reject/apply; history/settings |
| [Windchill Debugger](../05-diagnostics/windchill-debugger.html) | Local diagnosis grounded in indexed PTC Help Center versions | Windchill version; error/code/keyword input; Search/Diagnose; matched-document/source filters; result detail and copy/export |
| [Module Map](../05-diagnostics/module-map.html) | Static import graph, reachable/unused/review classification | Module picker; Called From/Files/Depends On diagram; used/unused/review filters; rescan; file preview; move-to-unused review action |

## Admin workspace

| Module | Features | Main controls and options |
|---|---|---|
| [Automation Controls](../06-admin/automation-controls.html) | Central PROD scheduler status and tracker control | Refresh; module master checkbox; per-tracker Scheduled checkbox; current on/off/paused status, interval and last-run display |
| [Notification Controls](../06-admin/notification-controls.html) | Recipient matrix and individual OPS notification verification | Member email, Add member, per-notification checkboxes, send icon per notification, Remove, Save changes, progress/error status |
| [Data Rehost](../06-admin/env-data-sync.html) | PROD-to-TEST/DEVA data diff, selective pull, pre-overwrite backup | Source/target; Compare; file selection; content diff; Pull selected; validation/result; backup reference and restore guidance |
| [Release Manager](../06-admin/release-manager.html) | Governed code promotion, validation, finalization, history, rollback | Promote/Release Wizard/Version History/Settings; source/target/module/file selection; Diff, Deploy, Validate, attestation, Finalize, Cancel, Rollback; notes/version bump/ignore rules |

## Administration outside the six home workspaces

| Area | Features and controls |
|---|---|
| [Manage Users](../06-admin/manage-users.html) | Self-signup toggle, invite-code regeneration, signup notification address, Viewer/Admin role defaults, default Quick Launch, five-capability ACL, create/suspend/activate/delete/reset/unlock account, temporary Full Control, Process Monitor and Automations links |
| [Admin Console](../06-admin/admin-console.html) | External desktop control of PROD/DEVA/TEST: start, stop, restart, open, process/log inspection, release/data tools, and one-off automation launch |

## Help and safe operation

- The **?** button gives concise help for the current module; the **book** button opens this complete
  guide. Module Builder is intentionally excluded because it is a DEVA-only source-authoring tool.
- Buttons that upload, modify, delete, trigger automation, send notifications, deploy, rehost,
  finalize, or roll back are permission-gated and may change shared state. Each module page identifies
  those actions explicitly.
- Screenshots show passive views. Email addresses, invite codes, credentials, filesystem paths, and
  tokens are masked by the capture workflow before an image is saved.
