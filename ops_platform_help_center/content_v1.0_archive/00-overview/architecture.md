---
title: Architecture Overview
---

# Architecture Overview — How a Request Becomes an Outcome

This page traces a request end to end: browser → Flask server → the login/permission gate → a
module's own logic → background automation (if any) → the data it reads/writes → the external
systems it talks to. It's the "how it all fits together" reference for anyone extending a module or
debugging why something didn't happen.

## The five tiers

![Ops Platform runtime architecture — client, web/app, background/automation, data, and integration tiers](../../assets/diagrams/architecture.svg)

### 1. Client tier
Any browser on the LAN/VPN. There is no separate frontend build — every page is a server-rendered
Jinja2 template (`common/templates/main.html` as the shared shell, extended by each module's own
`templates/<module>.html`) plus module-specific CSS/JS served from that module's own `statics/`
folder. There is no SPA framework and no client-side router; navigating between modules is a normal
page load.

### 2. Web & application tier
A single Flask process, `app.py`, run with `threaded=True` on port 5000 (`host="0.0.0.0"`, so any
machine on the network can reach it — not just `localhost`). Blueprint registration order matters:

```workflow
1. common_bp — shared layout, static assets, must be first so url_for('common_static.static', ...) resolves
2. auth_bp + admin_bp, then register_access_control(app) — the login/permission gate, applies to every route below it
3. 21 module blueprints (operations_center, gantt, report, excel_compare, ...)
4. 21 help blueprints (one *_help.py per module, GET /api/help/<module>)
```

Every module follows the same self-contained folder layout — `<module>_routes.py` (the Blueprint),
`templates/`, `statics/`, a `module/` package for business logic, and `help/` for its in-app help
content — documented in the repo root `README.md`. Modules can also run standalone on their own port
(`python <module>/app.py`) for handing one tool to someone without platform-wide access; see
[Standalone Modules](standalone-packaging.html).

### 3. Background / automation tier
There is **no central job scheduler**. Each module that needs background work owns it independently:

- **DCN Analytics** — a thread-based scheduler (`dcn_analytics/module/logic/dcn_scheduler.py`) started
  once at blueprint import, ticking every 60 seconds, running IST-scheduled Windchill saved searches
  over a shared Selenium/Edge session (debug port **9222**).
- **Windchill Monitoring** — the *same* Selenium debug port 9222, but on-demand (Run Now / per-tracker
  auto-refresh intervals configured in preferences, not a server-side cron).
- **Windchill Automation** — a *separate* Selenium/Edge debug port **9223**, always on-demand, run as
  daemon threads with in-memory job state polled by the browser.
- **Operations Center** — Outlook COM (`win32com.client`) pulls support emails and integration
  failures directly from the local Outlook client; Excel Power Query COM refresh for the master
  tracker (off by default — heavy operation).
- **Release Manager / Data Rehost** — no timers except an advisory 30-minute auto-expiring lock on the
  target environment during a deploy; everything else is synchronous, admin-triggered.

### 4. Data tier
Flat files on the same host — no external database:

- `data/` — live trackers (`Snow.xlsx`, `Azure.csv`, `Ptc.csv`), `history/` (Gantt, DCN, checklists,
  scraped monitoring history), `users.json` + ACL, `environment_paths.json`, preferences.
- `uploads/` / `outputs/` — per-request files (comparisons, generated reports), plus module-scoped
  subfolders (e.g. `uploads/gz_reader/`, `outputs/excel_merge/`).
- Module-local `logs/` — one rotating log per module (5MB × 7 backups is the common convention),
  read cross-module by [Event Viewer](../05-diagnostics/event-viewer.html).
- Versioned backups — `env_data_sync/data/backups/` (pre-overwrite zips) and
  `release_manager/data/backups/` (staging + full immutable snapshots per release).

### 5. External integrations
- **ServiceNow, Azure DevOps, PTC Support** — each has a live-API toggle in `common/config.py`
  (`USE_SNOW_API`, `USE_AZURE_API`, `USE_PTC_API`). Azure is on by default (PAT auth works through the
  firewall); SNOW and PTC are off by default (blocked by the corporate firewall today) and fall back
  to a local Excel/CSV export (`data/Snow.xlsx`, `data/Ptc.csv`) that gets refreshed manually or via
  Excel Power Query.
- **Windchill TEST / PROD** — browser automation only (Selenium), authenticated via NTLM/corporate SSO
  on the VPN — no stored password needed for this one.
- **Outlook** — local COM automation, not an API; requires the app to run on a machine with Outlook
  installed and signed in.
- **Anthropic API** — Debug Studio only, for the AI-assisted root-cause/fix step; requires
  `ANTHROPIC_API_KEY` in the server environment.

## The permission gate, request by request

Every single request — API or page — passes through one `before_request` hook
(`common/access_control.py`, `register_access_control(app)`) before it ever reaches a module's own
view function:

![Request lifecycle through the login and permission gate](../../assets/diagrams/request-lifecycle.svg)

Key points that aren't obvious from the UI alone:

- **Nothing is cached in the session cookie except the username.** Role and module access are
  re-read from `data/users.json` on *every* request — an admin suspending or changing your access
  takes effect on your very next click, not whenever your session happens to expire.
- **Admins skip every check below "logged in."** There is no way to be an admin with restricted module
  access — restrict someone by keeping them a Viewer with specific capabilities instead.
- **A module absent from a Viewer's `module_access` is invisible**, not just blocked — it doesn't
  appear on the home page or the waffle menu, and direct URLs to it are also blocked.
- **Site-wide offline/maintenance mode** (Process Monitor / admin console) still lets admins through,
  specifically so they can flip it back.

See [Accounts & Permissions](accounts-permissions.html) for the 5-capability ACL itself, and
[Manage Users](../06-admin/manage-users.html) for how an admin configures it.

## Two governed, multi-stage pipelines

Two admin-only modules don't fit the simple "request in, response out" shape — they're gated,
multi-step pipelines that move real code or real operational data between environments. Both re-diff
on the server before acting (never trust the client's selection) and take a backup before writing
anything.

![Release Manager code promotion pipeline: Diff, Deploy, Validate, Finalize, with Cancel and Rollback branches](../../assets/diagrams/release-manager-pipeline.svg)

![Data Rehost pipeline: Diff, Select, Confirm, Apply with automatic backup](../../assets/diagrams/env-data-sync-pipeline.svg)

Full detail: [Release Manager](../06-admin/release-manager.html), [Data Rehost](../06-admin/env-data-sync.html).
