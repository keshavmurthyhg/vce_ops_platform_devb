---
title: Admin Console (Desktop App)
---

# Admin Console

**A separate desktop app, not a page inside the Ops Platform itself.** Lives in its own top-level
folder (`Desktop/vce_ops_platform/`, a sibling of the PROD/DEVA/TEST environment folders it manages),
runs on its own port (8090), and has **no login of its own** — it manages PROD/DEVA/TEST from the
outside, so it stays up and usable even if all three are down or hung. Everything it does acts on an
environment's own port; opening a page from here still means logging into that environment normally.

![Admin Console dashboard — one card per environment](../../assets/screenshots/admin_console/dashboard.png)

## Why it's a separate app

`desktop.py` runs the exact same Flask app (`app.py`) in a background thread and opens it in a native
window via `pywebview` — no browser tab, no terminal window. Launched with `pythonw.exe` there's
nothing to flash on screen, ever. Starting/stopping an environment goes through a tiny intermediary
process (`env_launcher.py`) specifically so that killing or restarting *this* app's own process tree
(or `taskkill /T` on it) never takes PROD/DEV/TEST down with it — Windows always records the real
spawner as a process's parent, so without that intermediary, the environments would be Admin
Console's own child processes and die with it.

## Reading a card

Each card shows that environment's **Port**, **Folder**, and (while running) **PID** + owning Windows
user, a live **RUNNING/STOPPED** badge (polled every 5 seconds), and a **Users** list with an
online/away/offline dot per account — online within the last 2 minutes, away within 10, computed from
that environment's own `data/users.json` `last_active` heartbeat (same file, same threshold, its own
Manage Users page uses — see
[Accounts & Permissions](../00-overview/accounts-permissions.html#profile-management)). **View log**
expands a live tail of that environment's captured stdout/stderr — the only way to see startup errors
now that there's no console window to read them from.

![One card with its log expanded](../../assets/screenshots/admin_console/card-with-log.png)

## Every icon, from the app's own built-in Help

This app ships its own Help modal (the **?** icon, top right) — reproduced here rather than
re-described, since it's already accurate and complete:

![The built-in Help modal, documenting every icon](../../assets/screenshots/admin_console/help-modal.png)

Per-card actions, left to right as they appear on a card:

| Icon | Action |
|---|---|
| 🗑 Clear Cache | Wipes this desktop app's own saved passwords/autofill and restarts it. Applies to the whole Admin Console, not just one environment. |
| ▶ Start / ■ Stop / ↻ Restart | Start/stop/restart that one environment's server process. Restart force-kills whoever is currently listening on its port first, then relaunches it — whether this tool or something else started it originally. |
| ● RUNNING/STOPPED badge | Live status, polled every 5 seconds. |
| 👁 (eye) | Open that environment's home page — as another native window in desktop mode, the real OS browser otherwise. |
| 👤 (people) | Open that environment's Manage Users. |
| 📦 (cube) | Open Release Manager — only shown if that environment folder actually has a `release_manager/` folder. |
| `<>` (code) | Open Debug Studio. |
| ⬇ (download arrow) | Open Data Rehost — admin only, only shown if that environment folder has an `env_data_sync/` folder. |
| ↗ (external link) | Open in the real OS browser, regardless of desktop mode. |
| 🔗 (link) | Copy a shareable link — this machine's real LAN IP, not `localhost`, so a teammate can actually reach it. |
| ⚡ (lightning) | Run automation now — force-fires that environment's support/failure email collectors and Windchill transaction/WVS/cadadmin scrapers immediately, without opening those modules in a browser. Runs in a background thread; can take minutes — check that environment's own log for progress. |
| ⏻ (power) | Automation settings — pause/resume *this one environment's* hourly background automation (Windchill Monitoring / Operations Center / DCN Analytics). A module's own "Run Now" button still works even while paused; this only controls the unattended schedule. |

Global, top-right of the whole page: **⚡ Automation** (the same pause/resume grid, for all three
environments at once) and **↻ Refresh** (re-poll status immediately instead of waiting for the next
5-second tick).

## Automation control

Checking a box **enables** that module's hourly background automation for that environment;
unchecking **pauses** it (default is enabled — a missing/unreadable preferences file is treated as
enabled, not paused). Reads and writes the exact same
`data/preferences/<module>_preferences.json` `automation.master_enabled` flag that environment's own
Settings tab would — a change here takes effect on that environment's very next scheduler tick
(within ~60s), no restart needed, and works whether or not that environment happens to be running
right now. Deliberately file-based rather than an HTTP call to that environment: its own preference-save
routes require a real login session, which this tool doesn't have.

![Automation control — one row per module, one column per environment](../../assets/screenshots/admin_console/automation-control-modal.png)

## Troubleshooting (from the app's own Help)

1. **"…still waiting for it to come up" won't go away.** Give it ~30s — a toast confirms once status
   catches up. Still stuck? Click Refresh. Still wrong? The environment likely failed to start — open
   View log on that card for the last error/traceback.
2. **Start/Stop/Restart stay greyed out.** An action is genuinely still in progress; they unlock
   automatically (normally under ~20s). If they truly never unlock, close and reopen the app — nothing
   here is saved locally, so that's always safe.
3. **A quick-access window asks to log in every time.** Saved passwords aren't persisting — use Clear
   Cache to reset the saved-credentials profile, then save your password again next time.
4. **An environment shows RUNNING but its pages won't load.** The machine's LAN IP may have changed —
   check that environment's log for the "Running on http://…" line and compare against what you're
   trying to reach. See also [Host ID](manage-users.html#host-id) for the same class of problem
   affecting the standalone desktop clients specifically.
5. **Automation is on but nothing's collecting.** Windchill automation needs VPN connectivity — check
   that environment's log for `[scheduler]` lines; no VPN means it logs and skips the tick rather than
   erroring loudly.
6. **A user never shows online despite being logged in.** The dot depends on that environment's own
   heartbeat ping, which only starts once someone is actually signed in there.
7. **An environment won't come up, or keeps getting killed unexpectedly.** Check the Users/process
   panel — if the port is held by a PID under an unexpected username, someone else (or a different
   tool) is using it; coordinate before force-stopping it.

## The end-user desktop clients

A related but separate pair of thin clients (`Desktop/vce_ops_platform/client/`) — no module code, no
Flask backend, each just a native window pointed at a fixed server address, so regular users don't
need to know an IP:port:

| Client | Connects to |
|---|---|
| `client_prod.py` (`OPS Platform.exe`) | PROD only — DNS name first, old raw IPs as fallback, no picker screen |
| `client_picker.py` (`OPS Platform Picker.exe`) | Shows a DEV/PROD/TEST picker screen first |

Server addresses are hardcoded **at build time** as a fallback list, tried in order at startup. The
first entry is this machine's DNS name (kept current automatically by dynamic DNS), so a DHCP/VPN
-triggered IP change no longer breaks already-installed clients at all — no rebuild, no
redistribution. The raw IPs after it are a last-resort fallback only for the rare case DNS itself is
unreachable, and may already be stale — harmless, since they're only tried after DNS fails. Each
client persists its own saved passwords/session under
`%LOCALAPPDATA%\OpsPlatformClient` / `OpsPlatformPickerClient`, independent of the Admin Console's own
profile.
