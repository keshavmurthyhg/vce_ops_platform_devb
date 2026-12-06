# VCE Ops Platform

VCE Ops Platform is a Windows-hosted, modular Flask application for Windchill L2 operations. It brings operational collection, system monitoring, incident handling, analytics, diagnostics, reporting, document utilities, administration, and release tooling into one authenticated web shell.

This document describes the application end to end as it exists in this repository on **26 September 2026**. The previous README is preserved as `README.backup-20260926.md`.

## Contents

- [What the platform does](#what-the-platform-does)
- [Architecture and request flow](#architecture-and-request-flow)
- [Modules](#modules)
- [Installation](#installation)
- [Configuration and credentials](#configuration-and-credentials)
- [Running the platform](#running-the-platform)
- [Authentication and authorization](#authentication-and-authorization)
- [Automation and integrations](#automation-and-integrations)
- [Data, preferences, logs, and generated files](#data-preferences-logs-and-generated-files)
- [Administration](#administration)
- [Release and environment management](#release-and-environment-management)
- [Development guide](#development-guide)
- [Testing and validation](#testing-and-validation)
- [Operations and troubleshooting](#operations-and-troubleshooting)
- [Known constraints](#known-constraints)

## What the platform does

The combined application provides a single login, common navigation, per-user dashboard, themes, module-level permissions, help, logging, and shared configuration for the platform's user-facing modules. Its primary operational flow is:

```text
External systems and local files
  |-- ServiceNow incidents
  |-- Azure DevOps work items
  |-- PTC cases and Windchill pages
  |-- Outlook support mail
  |-- Windchill logs, queues, workers and transactions
  `-- Excel/CSV/JSON history files
             |
             v
Collectors, Selenium/Edge automation and file loaders
             |
             v
Local operational history under data/ and module data folders
             |
             v
Flask blueprints and service modules
             |
             v
Dashboards, search, alerts, exports, reports and incident artifacts
```

The normal user journey is: sign in, open Operations Center or Command Center, inspect current KPIs and work queues, drill into Windchill Monitoring or source records, investigate with diagnostics/search, then produce checklists, RCA material, diagrams, Gantt exports, or closure packages as required.

## Architecture and request flow

`app.py` is the combined DEVA entry point. It creates the Flask application, configures sessions and logging, registers the shared/auth/admin blueprints, registers each module blueprint and help blueprint, installs the access-control gate, and exposes the home page and shared settings/download APIs.

```text
Browser
  -> Flask app.py on port 6020
      -> common/access_control.py (site status, login and ACL gate)
      -> module blueprint route
      -> module service/parser/collector
      -> data/, uploads/, outputs/ or external system
      -> JSON, HTML or downloadable artifact response
```

The repository follows a mostly consistent module structure:

```text
<module>/
|-- app.py                         optional standalone runner
|-- <module>_routes.py             Flask blueprint and HTTP/API endpoints
|-- templates/<module>.html        page markup
|-- statics/<module>.css           module styling
|-- statics/<module>.js            browser behavior
|-- module/                         services, collectors and business logic
`-- help/<module>_help.py          in-app help endpoint
```

Shared concerns live under `common/`:

| Area | Main implementation |
|---|---|
| Authentication and sessions | `common/auth_routes.py`, `common/utils/auth.py` |
| Authorization | `common/access_control.py`, `common/module_capabilities.py` |
| Accounts and platform administration | `common/admin_routes.py` |
| Common shell and static assets | `common/common_blueprint.py`, `common/templates/`, `common/static/` |
| Module registry/home tiles | `common/home_tiles.py` |
| Configuration and environment values | `common/config.py`, `common/utils/env_registry.py`, `common/utils/env_writer.py` |
| Preferences | `common/utils/preferences.py`, `data/preferences/` |
| Logging and event inspection | `common/logger.py`, `common/utils/log_reader.py`, `logs/` |
| Version and host state | `common/utils/version_manager.py`, `common/utils/host_status.py` |
| Reusable parsing/report helpers | `common/utils/` and `common/ui/` |

The home page and menus are data-driven from `common/home_tiles.py`. Additions or renames should be made there instead of hard-coding a second module list in templates.

## Modules

### Operations

| Module | Route | Purpose |
|---|---|---|
| Command Center | `/command-center` | Unified KPI and work-queue view across ServiceNow, Azure DevOps, support mail, integration failures, and the team board. |
| Operations Center | `/operations-center` | Main day-to-day operations dashboard for incidents, support mail, PTC/Azure work, and integration data. |
| Windchill Monitoring | `/windchill-monitoring` | Collects and displays transaction, WVS queue, worker, CAD-admin checkout, ESI, ONR, and related Windchill health/history data. |
| Windchill Automation | `/windchill-automation` | Searches TEST Windchill for parts, runs Where Used, and creates Change Notices for reproduction workflows. |
| Gantt Chart | `/gantt` | Tracks daily progress across operational work and exports Gantt reporting. |
| Incident Checklists | `/checklist` | Creates incident-type-specific pass/fail checklists and persists checklist history. |
| Incident Closure | linked workflow/API | Assembles checklist, Gantt, RCA, linkage, and related incident artifacts into a closure package. |
| Leave Tracker | `/leave-tracker` | Maintains team members, work hours, leave, comp-off, and holiday calendars. |

### Analytics

| Module | Route | Purpose |
|---|---|---|
| DCN Analytics | `/dcn-analytics` | Analyzes skipped DCN sequences, daily/monthly trends, saved-search results, KPIs, filters, and Excel/CSV exports. |
| Search | `/search` | Cross-tracker search, predefined reports, notes parsing, KPIs, and Windchill badge extraction. |

### Reports and documents

| Module | Route | Purpose |
|---|---|---|
| RCA Report Generator | `/report` | Creates, previews, and downloads root-cause-analysis reports. |
| RCA Diagram Builder | `/rca-diagram` | Builds editable 5-Why and Fishbone/Ishikawa diagrams, including incident-seeded content. |
| Bulk Generator | `/bulk` | Generates bulk change/document packages. |
| Document Converter | `/converter` | Converts and previews supported PowerPoint, Word, PDF, image, and related document formats. |

### Compare and merge

| Module | Route | Purpose |
|---|---|---|
| Excel Compare | `/excel-compare` | Compares two workbooks and presents differences. |
| Word Compare | `/word-compare` | Compares two Word documents. |
| Excel Merge | `/excel-merge` | Validates, deduplicates, and merges workbooks; it also has an optional packaged Windows desktop build. |

### Diagnostics

| Module | Route | Purpose |
|---|---|---|
| Log Analyzer | `/log-analyzer` | Parses and filters Windchill MethodServer log4j files in the browser. |
| GZ Reader | `/gz-reader` | Reads and searches compressed `.gz` log archives. |
| Event Viewer | `/event-viewer` | Searches platform activity by time, module, user, and machine. |
| Debug Studio | `/debug-studio` | Loads a local codebase, searches and previews source, and can generate an AI-assisted diagnosis and reviewable patch. |
| Module Map | `/module-map` | Builds a static Python import graph from `app.py` and identifies reachable or potentially unused files. |

### Administration

| Module | Route | Purpose |
|---|---|---|
| Admin Preferences | `/admin/preferences` | Entry point for users, access, platform health, processes, logs, environment values, credentials, and preferences. |
| Automation Controls | `/automation-controls` | Enables, disables, pauses, schedules, or manually runs supported trackers. |
| Notification Controls | `/notification-controls` | Manages member subscriptions and manual operational notifications. |
| Data Rehost | `/env-data-sync` | DEVA/DEV-only comparison and selective copy of operational data from PROD to TEST/DEVA with backup-before-overwrite behavior. |
| Release Manager | `/release-manager` | DEVA/DEV-only diff, selective promotion, validation, finalization, versioning, and rollback workflow. |

`module_builder/` is a DEVA-only developer utility that scaffolds module code and edits the application registry. It is intentionally excluded from the released user module count and Help Center. Admin Preferences is the shared administration surface rather than a separately packaged business module.

## Installation

### Required software

- Windows with PowerShell or Command Prompt.
- A supported Python 3 installation and `venv`.
- Microsoft Edge and the matching `drivers/msedgedriver.exe` for authenticated browser automation.
- Microsoft Office plus `pywin32` for Outlook, Excel Power Query, Word, and PowerPoint COM workflows.
- Poppler on `PATH` for PDF image rendering through `pdf2image`.
- Network/VPN access to the configured ServiceNow, Azure DevOps, PTC, and Windchill endpoints.
- The repository includes local NLTK data under `nltk_data/` for RCA tokenization.

### Create the environment

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Core dependencies include Flask, pandas, openpyxl, python-docx, reportlab, Pillow, pdf2image, Selenium, requests, psutil, python-dotenv, pywin32, and the Anthropic SDK used by Debug Studio.

### Configure local values

```powershell
Copy-Item .env.example .env
```

Populate only the integrations used in the target environment. Do not commit `.env`, real passwords, PATs, API keys, browser profiles, or generated authentication data.

## Configuration and credentials

`.env.example` documents these secret-bearing values:

| Variable | Used for |
|---|---|
| `SNOW_PASSWORD` | ServiceNow incident collection authentication. |
| `AZURE_PAT` | Azure DevOps API access. |
| `PTC_PASSWORD` | PTC case collection. |
| `WINDCHILL_TEST_USERNAME` | TEST Windchill automation identity. |
| `ANTHROPIC_API_KEY` | Optional Debug Studio AI diagnosis/fix generation. |
| `CC_AUTOMATION_PASSWORD` | Command Center automation authentication. |

Some non-secret names, URLs, email lists, environment paths, and behavior defaults are loaded through `common/config.py`, company configuration, the Admin UI, and JSON preferences. Use the Admin environment/credential pages where available so masking and validation stay consistent.

Important environment-specific settings must not be promoted blindly. In particular, Edge remote-debug ports are intentionally distinct:

- DEVA: `9222`
- TEST: `9223`
- PROD: `9224`

Environment paths are managed by `data/environment_paths.json` and `common/utils/environment_paths.py`. Treat these as host-specific deployment configuration.

## Running the platform

### Combined DEVA application

```powershell
.\venv\Scripts\Activate.ps1
python app.py
```

Or run `start_deva.bat`. The server listens on all interfaces at port `6020`:

- Local: `http://localhost:6020`
- LAN: `http://<host-ip>:6020`

The current entry point uses Flask's development server with `debug=True`, `use_reloader=False`, and `threaded=True`. It is plain HTTP. Restrict network exposure appropriately; for a hardened deployment, place it behind an approved production WSGI/reverse-proxy arrangement and TLS.

### Standalone module runners

| Module | Command | Port |
|---|---|---:|
| Operations Center | `python operations_center/app.py` | 6001 |
| RCA Report Generator | `python report/app.py` | 6002 |
| Search | `python search/app.py` | 6003 |
| Document Converter | `python converter/app.py` | 6004 |
| Bulk Generator | `python bulk/app.py` | 6005 |
| Excel Compare | `python excel_compare/app.py` | 6006 |
| Excel Merge | `python excel_merge/app.py` | 6007 |
| DCN Analytics | `python dcn_analytics/app.py` | 6009 |
| Word Compare | `python word_compare/app.py` | 6010 |
| Windchill Monitoring | `python windchill_monitoring/app.py` | 6011 |
| GZ Reader | `python gz_reader/app.py` | 6012 |
| Log Analyzer | `python log_analyzer/app.py` | 6013 |
| Windchill Automation | `python Windchill_automation/app.py` | 6015 |
| Gantt | `python gantt/app.py` | 6016 |
| Incident Checklists | `python checklist/app.py` | 6017 |
| Data Rehost | `python env_data_sync/app.py` | 6018 |
| Release Manager | `python release_manager/app.py` | 6019 |
| Leave Tracker | `python leave_tracker/app.py` | 6022 |
| Debug Studio | `python debug_studio/app.py` | 6023 |

Standalone packages do not necessarily include the combined shell's authentication, accounts, menus, ACLs, or background orchestration. Use `python app.py` for normal platform operation.

## Authentication and authorization

Authentication is local and file-backed. Passwords are stored as Werkzeug hashes rather than plaintext. Session cookies carry identity; current role, active status, and permissions are re-read so administrative changes take effect without waiting for a long-lived remembered session to expire.

There are two roles:

- `admin`: unrestricted platform and administration access.
- `viewer`: explicitly granted per-module access.

Viewer grants support view, edit, and full-control behavior as defined by `common/module_capabilities.py`. Full control is still module-scoped and does not grant the admin console, whole-platform package downloads, or unrelated modules. Sensitive routes also perform explicit server-side admin checks.

The global gate in `common/access_control.py` enforces:

1. Site availability/maintenance state.
2. Authentication, except for approved auth/static endpoints.
3. Active-account state.
4. Admin-only route restrictions.
5. Module access and endpoint capability checks.

The auth subsystem also supports invite-controlled signup, failed-login lockout, password changes, remember-me sessions, account suspension, audit logging, and role defaults. Authentication state is held in local files under `data/`, including user, auth-settings, lockout, and login-audit records; protect and back up this directory.

## Automation and integrations

### Operations Center scheduler

`operations_center/module/ops_scheduler.py` runs a daemon scheduler aligned to local wall-clock boundaries. It evaluates the master automation setting plus each tracker's enabled, paused, interval, and start-time preferences. Supported collectors include support email and integration failure collection, with additional incident/Azure/PTC collection services available through Operations Center. Manual runs bypass the due-time check but still respect the relevant control and serialization safeguards.

### Windchill Monitoring scheduler

`windchill_monitoring/module/wm_scheduler.py` coordinates Edge-dependent collection. The scheduler waits for configured network/VPN reachability, serializes browser automation, and evaluates per-tracker controls before running transaction, WVS, worker-statistics, CAD-admin, and page-two monitoring jobs. Page-one collection follows local-hour boundaries; page-two jobs use their configured CET/CEST boundaries.

The Edge manager isolates application tabs/profiles and uses the environment-specific remote-debug port. A running server alone is not enough: Edge driver compatibility, a valid authenticated browser session, VPN reachability, and accessible target pages are all required.

### DCN Analytics scheduler

`dcn_analytics/module/logic/dcn_scheduler.py` checks every 60 seconds using IST. It supports a weekday previous-day saved-search job and a configurable monthly full-range job. Trigger hour/day and enablement are read from current preferences, so changes do not require a server restart. The Flask process must be running at or after the applicable trigger window.

### Notifications

Email and Teams-style operational digests use Outlook/COM and shared notification services. Notification Controls stores subscriptions and provides manual triggers. Its in-process scheduler starts in DEVA, TEST, and PROD; each deployment uses its own saved settings, recipients, and de-duplication state. Enabled daily/monthly notifications run when due, and the enabled central-alert schedule evaluates alert rules and refresh automation. Disabled notification controls remain inert. Because the scheduler lives in the Flask process, restart the environment after scheduler code changes; saved enablement and schedule changes are read on each polling cycle and do not require a restart. Scheduled scripts under `scripts/` include daily/monthly operations digests and Command Center digest/screenshot senders.

### External systems

| System | Integration style |
|---|---|
| ServiceNow | Authenticated web/API collection for incidents. |
| Azure DevOps | PAT-backed API collection for bugs, features, and user stories. |
| PTC | Authenticated case download/collection. |
| Windchill | Selenium/Edge scraping, saved searches, queue/worker pages, transactions, ESI and ONR workflows. |
| Outlook | `pywin32` COM access for support mailbox collection and outgoing notifications. |
| Microsoft Office | COM and file libraries for Excel refresh, document conversion, comparison, and reporting. |

Collectors write history incrementally. Avoid running overlapping standalone and combined schedulers against the same data directory unless the relevant module explicitly serializes them.

## Data, preferences, logs, and generated files

| Location | Contents |
|---|---|
| `data/` | Shared operational inputs, application state, environment paths, authentication files, and current datasets. |
| `data/history/` | Long-lived CSV/XLSX/JSON histories for Windchill, operations, checklists, diagrams, DCN, Azure, support mail, and other trackers. |
| `data/preferences/` | Per-user dashboard/theme preferences and per-module scheduler/control settings. |
| `logs/` | Rotating application/activity logs consumed by Event Viewer and admin log analysis. |
| `uploads/` | Temporary or user-supplied input files. |
| `outputs/` | Generated reports and downloadable artifacts. |
| `data/debug/` | Diagnostic HTML, screenshots, and collector evidence; not production source material. |
| `release_manager/data/` | Per-environment release/version state. |

Generated report downloads use the platform-wide filename suffix
`DDMonYYYY_HHMMIST` (for example, `09Nov2026_1425IST`). Build report names
with `common.utils.report_naming.report_filename()` so the timestamp is always
rendered in IST. This convention applies to reports created by Ops Platform;
source uploads, converted user files, application packages, and stored evidence
retain their original or domain-specific names.

Many files are live runtime state and change while collectors run. Before copying, promoting, or editing them, understand whether the destination expects source code, host configuration, operational history, credentials, or user preferences. Release Manager and Data Rehost maintain explicit scopes to prevent those categories from being mixed.

The platform logger records timestamp, level, module, host/user context, and message. Use Event Viewer or Admin > Logs to filter and inspect it. Debug captures can contain page content or operational identifiers and should be handled as internal diagnostic data.

## Administration

The admin area groups the main operational controls:

- Users: create, suspend, delete, unlock, reset, assign roles, and grant per-module capabilities.
- Preferences: configure common platform and dashboard behavior.
- Platform health: view site/host state and place non-admin access into maintenance/offline modes.
- Processes: inspect relevant runtime processes.
- Automations: inspect schedules, enablement, paused state, last run, and manual actions.
- Logs: search, filter, analyze, and download platform log events.
- Environment variables and credentials: review masked state and update supported values.
- Role defaults: seed home/module preferences for newly created viewer accounts.

Automation Controls is the operational front door for tracker enablement. Notification Controls is separate because delivery subscriptions and manual notification runs have a different permission and risk model.

## Release and environment management

The intended promotion direction is DEVA/DEV to TEST to PROD. Release Manager is only imported in the development environment and uses environment paths configured on that host.

The release workflow is:

1. Select the target environment and inspect the source/target diff.
2. Select only intended files within the release scope.
3. Deploy the staged selection.
4. Run validation and address failures.
5. Finalize the release to update the target version/history.
6. Use the stored release metadata/backups for rollback when required.

Do not promote runtime data, secrets, local browser state, caches, debug evidence, or environment-specific ports as application code. `release_manager/module/scope.py` and environment-ignore rules define the supported boundary; update and test those rules when adding a new host-specific file.

Data Rehost solves the opposite problem: it compares operational data in PROD with TEST/DEVA and selectively pulls selected data files into the lower environment. It creates a backup before overwriting. Use it for realistic troubleshooting data, not for source promotion.

The displayed application version comes from the environment-specific release version file and is surfaced through the common header and home page.

## Development guide

### Add or change a module

1. Create or update the module blueprint, template, static assets, services, and help endpoint.
2. Register new blueprints and help blueprints in `app.py`.
3. Add one canonical tile entry to `common/home_tiles.py`.
4. Map its route prefixes/endpoints and viewer capabilities in `common/module_capabilities.py`.
5. Add module documentation under `ops_platform_help_center/content/`.
6. Add focused tests under `tests/`.
7. Confirm release scope and environment-ignore behavior if the module adds generated or host-specific files.
8. Restart Flask because blueprint registration occurs at process startup.

The DEVA-only Module Builder can scaffold the standard files, preview a generated page, bind sample file/URL data, arrange a 12-column layout, and stage source changes. Always review its diff before applying it.

### Shared UI conventions

- Extend the shared shell rather than duplicating global navigation.
- Reference common assets through the `common_static` blueprint.
- Keep home/menu metadata in `common/home_tiles.py`.
- Use the shared preferences and logger helpers.
- Enforce permissions server-side; hiding a button is not authorization.
- Return structured JSON errors from APIs and let the common error handling log unexpected exceptions.

### Help Center

Markdown under `ops_platform_help_center/content/` is the source of truth for the generated Help Center. Rebuild it with:

```powershell
python ops_platform_help_center/tools/build_site.py
```

Follow `ops_platform_help_center/README.md` for screenshot capture and validation. Keep captures passive: documentation automation must not trigger production collectors or mutations.

### Desktop packaging

Excel Merge has an optional PyInstaller/pywebview desktop build described by `excel_merge/excel_merge_desktop.spec`. The combined application only packages an already-built `dist/ExcelMerge/` directory; it does not build the executable on demand.

## Testing and validation

Run the test suite from the repository root:

```powershell
.\venv\Scripts\Activate.ps1
python -m pytest tests
```

The current focused tests cover release scope, environment-ignore behavior, Edge profile/tab isolation, scheduler timing and serialization, tracker timing preferences, Windchill credentials, transaction/WVS/worker/CAD-admin history, ESI and ONR scraping, page-two routes/KPIs, PTC downloads, DCN wait timing, search reports, and admin log analysis.

For a smaller change, run its closest tests first, then the full suite. Changes involving live external systems also require a controlled manual check because unit tests cannot validate current credentials, VPN state, browser login, page markup, Office COM availability, or production endpoint behavior.

Before a release, verify at minimum:

- The combined app imports and starts without blueprint conflicts.
- Login, logout, admin access, and a restricted viewer account behave correctly.
- Home tiles and Help links resolve.
- Changed APIs return expected success and failure payloads.
- Automation controls do not create duplicate jobs.
- Generated reports/downloads open correctly.
- Release scope excludes secrets, data, caches, and host-specific settings.

## Operations and troubleshooting

### Application does not start

- Activate the repository's virtual environment and reinstall `requirements.txt`.
- Read the first traceback in the console or `logs/`; a blueprint import often identifies the missing package or syntax error.
- Check that required JSON configuration files are readable and valid.
- Ensure port `6020` is not already held by another process.

### Login or access fails

- Confirm the account is active and not locked out.
- Admins can unlock accounts and inspect recent sign-in activity.
- For a viewer, verify both module access and the requested endpoint's capability level.
- If every non-admin is blocked, inspect platform site/maintenance status.

### A scheduled collector did not run

- Confirm the combined Flask process was running at the trigger boundary.
- Check the module master switch and the individual tracker's enabled/paused state.
- Verify interval, start time, time zone, last-run state, and the relevant scheduler log.
- Confirm VPN/DNS reachability and that another automation run is not holding the shared lock.

### Edge/Windchill automation fails

- Match the Edge browser and `msedgedriver.exe` versions.
- Verify the correct environment debug port and isolated browser profile.
- Confirm the browser is authenticated to the intended Windchill environment.
- Inspect `data/debug/` captures and Windchill Monitoring logs for changed selectors, frames, popups, or empty results.
- Do not reuse a PROD-authenticated tab for TEST automation.

### Office, email, or document actions fail

- Run the Flask process under a Windows account with the required Office profile/mailbox access.
- Confirm Office and `pywin32` are installed for the active Python interpreter.
- Clear orphaned Office processes only after confirming they are platform-owned and not a user's active document session.
- For PDF previews, verify Poppler is installed and on `PATH`.

### Data or charts look stale

- Compare current source files with the associated `data/history/` file and the scheduler's recorded last run.
- Check filters, date/time-zone assumptions, and per-user preferences.
- Use a manual run only after confirming another collector is not active.
- Preserve the suspect files and debug evidence before rehosting, repairing, or rebuilding history.

## Known constraints

- The main DEVA entry point currently uses Flask's development server and plain HTTP.
- Authentication and application state are file-backed, so file permissions, backups, and single-host write coordination matter.
- Several integrations are Windows- and desktop-session-dependent because they use Edge and Microsoft Office COM automation.
- External page markup and authentication flows can change independently of this code and break Selenium collectors.
- Background schedulers live inside the Flask process; when the process is stopped, scheduled work is stopped.
- Running multiple application processes against the same data directory can duplicate schedulers or contend on state unless explicitly serialized.
- Debug captures and operational histories may contain sensitive internal information and should not be committed or broadly shared.
- Standalone runners are useful for module development but do not reproduce every combined-shell behavior.

## Reference files

- `app.py` — combined application composition and DEVA server entry point.
- `common/home_tiles.py` — canonical user-facing module registry.
- `common/module_capabilities.py` — viewer capability classification.
- `common/access_control.py` — global authentication/authorization gate.
- `.env.example` — secret variable template.
- `requirements.txt` — Python dependency manifest with module annotations.
- `ops_platform_help_center/README.md` — Help Center build/capture guide.
- `windchill_monitoring/readme_v1.4.md` and `windchill_monitoring/CHANGES.md` — monitoring-specific release detail.
- `CHANGES_command_center_notifications.md` — Command Center notification history.
- `VCE_OPS_PLATFORM_Windchill_L2_Roadmap.md` — forward-looking roadmap; it is not a statement of delivered behavior.

When behavior and documentation disagree, treat the registered routes, service code, environment scope, and tests in the current branch as authoritative, then update this README and the Help Center together.
