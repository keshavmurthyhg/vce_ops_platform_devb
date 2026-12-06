---
title: Admin Console (Desktop App)
---

# Admin Console

The Admin Console is a separate desktop control room for PROD, DEVA, and TEST. It runs independently
on port 8090 and remains available when any managed environment is stopped or unhealthy. The console
itself has no login; pages opened inside an environment still require that environment's normal login.

![Current Admin Console dashboard](../../assets/screenshots/admin_console/dashboard.png)

## Reading an environment card

Each card displays the environment name, port, folder, server process, process owner, live
RUNNING/STOPPED state, signed-in user presence, and an expandable stdout/stderr log. Status refreshes
every five seconds. Presence comes from the selected environment's account heartbeat.

![Current environment card with its safe example log expanded](../../assets/screenshots/admin_console/card-with-log.png)

## Per-environment controls

| Control | Action |
|---|---|
| Start / Stop / Restart | Changes that environment's server process. Restart terminates the current listener before starting the configured application. |
| Environment name | Opens that environment's home page in a native window. |
| Eye | Opens Event Viewer. |
| People | Opens Manage Users. |
| Cube | Opens Release Manager when installed. |
| Code brackets | Opens Debug Studio. |
| Download arrow | Opens Data Rehost when installed. |
| External-link arrow | Opens the environment in the operating-system browser. |
| Chain link | Copies a LAN-reachable link instead of a localhost URL. |
| Lightning | Starts the supported Operations Center and Windchill Monitoring collectors once. This changes live state and can take several minutes. |
| Power | Opens that environment's authenticated per-tracker Automation Controls page. |
| View log | Expands the captured environment log for startup and automation progress. |

## Shared toolbar

The current toolbar appears at the upper right in this order:

| Control | Action |
|---|---|
| Email notifications | Opens the authenticated Notification Controls page for recipients, subscriptions, and individual send tests. |
| Automation | Opens the module-by-environment unattended-schedule matrix. |
| Trash — Clear Cache | Clears only the desktop console's saved passwords, autofill, and cookies, then relaunches it. |
| Magnifying glass — Troubleshoot | Runs read-only UI, startup, listener, and restart-permission checks across all three environments. |
| ? — Help | Opens the console's built-in control and troubleshooting guide. |
| Refresh | Fetches current environment status immediately. **Last updated** reports the last successful poll, not the application release time. |

![Current built-in Help dialog](../../assets/screenshots/admin_console/help-modal.png)

## Automation matrix

Check a cell to enable an unattended schedule for that module and environment; clear it to pause the
schedule. The grid covers Windchill Monitoring, Operations Center, and DCN Analytics independently
for PROD, DEVA, and TEST. Select **Save changes** and wait for confirmation. A module's manual Run Now
action remains available while its background schedule is paused.

![Current Automation control matrix](../../assets/screenshots/admin_console/automation-control-modal.png)

The card's lightning and power buttons are different: lightning starts a one-off collection, while
power opens the detailed per-tracker switches. See [Automation Controls](automation-controls.html).

## Email notification controls

**Email notifications** opens the authenticated Notification Controls page. Administrators can add
or remove members, select each notification type per member, save the matrix, and deliberately run an
individual notification test. These actions can send real email. See
[Notification Controls](notification-controls.html) for its screenshot and complete workflow.

## Troubleshoot

Troubleshoot compares the served Admin Console UI with its current local files and checks startup
configuration, listeners, and Windows termination rights. It displays findings and saves a timestamped
report under the console's `logs/` folder. It does not restart services, clear cache, or run automation.

![Current Troubleshoot Admin Console dialog](../../assets/screenshots/admin_console/troubleshoot-modal.png)

Use the reported next step when a process cannot restart or new controls do not appear. A protected
process may require Windows administrator approval. Clear Cache does not change process permissions.

## Common problems

1. If a restart remains pending after roughly 30 seconds, refresh and inspect that card's log.
2. If process buttons remain disabled, run Troubleshoot and verify the listener and restart rights.
3. If updated buttons are missing, run Troubleshoot, close and reopen the desktop console, and compare
   it with `http://127.0.0.1:8090` in a browser.
4. If quick-access windows repeatedly request login, clear the console profile and save credentials
   again. This does not change application accounts.
5. If an environment reports RUNNING but cannot be reached, compare the address in its log with the
   intended LAN/DNS address.
6. If scheduled Windchill work does not run, confirm the VPN/network prerequisite and inspect
   scheduler lines in that environment's log.

## End-user desktop clients

The PROD and environment-picker clients are separate thin clients. They connect to configured server
addresses and keep their own profiles under `%LOCALAPPDATA%`; clearing the Admin Console profile does
not clear either client.
