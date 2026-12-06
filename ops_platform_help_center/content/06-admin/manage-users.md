---
title: Manage Users (Admin Console)
---

# Manage Users — Admin Console

Avatar menu (top right) → **Manage users**. Admin-only. This is the console behind
[Accounts & Permissions](../00-overview/accounts-permissions.html) — where an admin actually grants
roles, capabilities, and manages account lifecycle.

![Manage Users console — Self sign-up and Role Defaults](../../assets/screenshots/admin/manage-users.png)

The **Self sign-up** panel at the top (invite code, Regenerate, notify-on-signup) is covered in full
in [Accounts & Permissions](../00-overview/accounts-permissions.html#self-sign-up-and-the-invite-code) —
this page focuses on managing accounts once they exist.

## Creating an account

The **Accounts** section (below Self sign-up and Role Defaults) has its own **Create account** form
— Username, Display name, Password, Role — that makes an account immediately with no invite code,
seeded from that role's Role Defaults. See
[Accounts & Permissions](../00-overview/accounts-permissions.html#creating-an-account-directly-no-invite-code)
for the full detail.

## Managing accounts

Each row in the Accounts table supports:

| Action | Behavior |
|---|---|
| Role | Switch Admin ↔ Viewer. You cannot demote your own account. |
| Modules | Per-module capability checkboxes (see the ACL below). Saves immediately per checkbox — no separate Save button. |
| Suspend / Reactivate | Blocks sign-in immediately without deleting the account or history; also cuts off any *current* session on that user's next request. You cannot suspend your own account. |
| Unlock | Appears only when an account is failed-login-locked; clears it early. |
| Reset password | Sets a new password immediately (no email flow) — share it with the user yourself. |
| Delete | Permanently removes the account. You cannot delete your own account. Irreversible. |

Suspending flips that row's status to a red **Suspended** badge and swaps its button to **Reactivate**;
you cannot suspend or delete your own account (both buttons are simply absent from your own row), which
is why the screenshot below uses two throwaway accounts rather than a real one:

![One account Active with a Suspend button, another Suspended with a Reactivate button](../../assets/screenshots/admin/account-suspended-reactivate.png)

### Presence

Each row also carries a colored **presence dot** next to the username — online (recently active),
away, or offline — computed from that account's last heartbeat (a lightweight background ping sent
every ~30 seconds from any page a user has open; see
[Profile management](../00-overview/accounts-permissions.html#profile-management)). It's polled and
refreshed independently from the rest of the table every 15 seconds, deliberately, so it doesn't
interrupt an admin mid-edit elsewhere on the page.

![Accounts table with presence dots next to each username](../../assets/screenshots/admin/accounts-table-presence.png)

### Creating accounts from the command line

As an alternative to self sign-up:
```
venv\Scripts\python.exe scripts\manage_users.py add
```
Interactive prompts (username, display name, role, password via hidden `getpass` input — never
echoed or logged). Accounts created this way default to **Full Control on every module** — narrow
them down afterward in this console if needed. Other commands: `list`, `passwd`, `role`, `suspend`,
`activate`, `unlock`, `remove` — run with no arguments for usage.

## The 5-capability ACL

Full detail and the auto-expiry rule for a Viewer's Full Control grant:
[Accounts & Permissions](../00-overview/accounts-permissions.html). One extra admin-console-specific
behavior worth knowing: **demoting an Admin down to Viewer starts a fresh 60-minute countdown on
every module that's currently Full Control** — an Admin's access was never subject to the auto-expiry
rule, so there's no prior Viewer-level baseline to fall back to; those modules revert to no access at
all once the timer runs out unless you grant something else first.

## Role Defaults

Sets what a brand-new account starts with, per role — applied automatically the moment an account is
first assigned that role. Two tabs (Viewer / Admin), each with:

- **Module access** — same 5-capability checkboxes as the Accounts table, applied once at creation
  time. Editing Role Defaults afterward does **not** retroactively change any existing account.
- **Quick Launch by default** — seeds that new account's own home-page Quick Launch/hidden-tile
  preferences (stored per-user, still customizable afterward — the seed only pre-populates it once).

The Admin tab's module-access grid is record-keeping only — the admin role bypasses every
module-access check outright. Its Quick Launch defaults still take effect, though. Save applies to
whichever tab is currently open.

![Role Defaults — Admin tab, with the "bypasses every module-access check" note](../../assets/screenshots/admin/role-defaults-admin-tab.png)

## Security monitoring

The Recent Sign-in Activity table (bottom of the page) logs every login attempt: timestamp, username,
success/failure, source IP, and failure reason.

![Recent Sign-in Activity table — timestamp, username, success/failure, source IP, reason](../../assets/screenshots/admin/recent-signin-activity.png)

Watch for:

- Repeated failures from an unfamiliar IP against a real username (possible credential guessing)
- Failures against usernames that don't exist (someone probing for valid accounts)
- An unexpected "Locked" account

If an account looks compromised or targeted: suspend it immediately (blocks sign-in, cuts off any
active session on next request), reset its password, then reactivate once confident, or delete it if
no longer needed. This console governs application-level accounts only — it doesn't control network
reachability (VPN/firewall) or HTTPS/TLS.

## Process Monitor

A separate admin-only page, `/admin/processes`, linked from the top of Manage Users.

![Process Monitor page — Site Status control above the process list](../../assets/screenshots/admin/process-monitor.png)

### Site Status

The switch at the top of this page controls whether **ordinary users can reach the app at all**:

| Status | Effect |
|---|---|
| **Online** | Normal operation — the default. |
| **Scheduled Maintenance** | Every non-admin visitor sees a down/maintenance page instead of the app, with the message you set below the radio buttons. |
| **Offline** | Same as Maintenance, but framed as an unplanned outage rather than a planned one. |

The server process itself keeps running either way — this doesn't stop or restart anything, it's
purely a gate in `access_control.py`'s `before_request` check (see
[Architecture Overview](../00-overview/architecture.html#the-permission-gate-request-by-request)).
**Admins are never blocked**, specifically so an admin who switches the site to Maintenance can always
get back in here to switch it back. The current status line shows who set it and when, so it's obvious
who to ask if you find the app down unexpectedly.

### Process list

Read-only visibility plus a kill switch for this platform's own `python app.py` server processes
across all 3 known environments (dev/test/prod). Shows PID, PPID, status, CPU%, memory, thread count,
uptime, and full command line per process, grouped under an environment heading.

```workflow
1. Open Process Monitor from Manage Users
2. Find the environment/process you need
3. Click Kill and confirm
4. Process is asked to terminate gracefully, then force-killed after a short timeout
5. Kill is logged with the requesting admin's username and the target PID
```

**Orphaned worker children** — a venv's `Scripts\python.exe` launcher re-launches the base interpreter
as a child process; stopping the launcher stub directly (e.g. closing its console window) can leave
that child running and still bound to the port. Process Monitor flags these as **orphan** (parent
process gone or not python) so they can be found and killed instead of quietly holding a port open.

**Scoping** — this is not a general task manager. Only python processes whose working directory is
exactly one of the 3 known environment folders are ever listed or killable here.

### Host ID

The last section on the Process Monitor page — flags when this machine's current LAN IP has drifted
out of the fallback address list baked into the standalone desktop clients (see
[Admin Console — end-user desktop clients](admin-console.html#the-end-user-desktop-clients)).

![Host ID panel — current IP vs. the client fallback list](../../assets/screenshots/admin/host-id.png)

This machine's own admin console has no copy of that list — `common/utils/host_status.py` reads
`client/client_prod.py`'s source directly off disk (regex + `ast.literal_eval` on the `PROD_HOSTS`
list literal, deliberately not importing that file, since it pulls in `pywebview` and isn't guaranteed
to be installed in this app's own venv) and compares it against this machine's current outbound LAN
IP. A **stale** badge means every already-distributed desktop client just silently lost this address —
the fix is rebuilding and redistributing the client (see `client/README.md`), not anything on this
page itself. **Refresh** just re-reads both values; it has no side effects.

## Automations

A separate admin-only page, `/admin/automations`, linked from the top of both Manage
Users and Process Monitor. Lists every scheduled live-data automation across the platform — all seven
[Windchill Monitoring](../01-operations/windchill-monitoring.html) trackers and all five
[Operations Center](../01-operations/operations-center.html) trackers — in the exact order each one
actually runs, with a module-level master switch plus one on/off toggle per tracker.

Reads and writes the exact same `"wm"`/`"ops"` preference stores each module's own Settings tab
already uses (via `common/utils/preferences.py`) — no separate storage, no sync step: a change made
here shows up in that module's own Settings immediately, and vice versa. Turning off one tracker here
stops only that step of the server-side background schedule; it doesn't affect other trackers or the
"Run Now" button's ability to force a one-off run regardless of enabled/paused state.

This is a page inside the running app (works per environment, same as everything else in Manage
Users), distinct from the [Admin Console](admin-console.html) desktop app's own ⏻ automation
pause/resume, which only has one module-level switch per environment, not a per-tracker one — this
page is the finer-grained control the desktop app's own automation modal doesn't have.
