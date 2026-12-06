---
title: Accounts & Permissions
---

# Accounts & Permissions

Every account has exactly one role:

- **Admin** — full access to every module and every action, plus the Manage Users console. Nothing
  about an admin account is restricted, and there's no way to make a partially-restricted admin.
- **Viewer** — access is granted per module by an admin, using a 5-capability ACL (below). A module a
  Viewer has no capabilities for is completely invisible to them — absent from the home page, the
  waffle menu, and blocked even by a direct URL.

Accounts, sessions, and settings are stored locally in this server's `data/` folder (`users.json`,
`auth_settings.json`, `login_lockouts.json`, `login_audit.jsonl`, `role_defaults.json`) — nothing is
sent anywhere external.

## Signing in

![Sign-in page](../../assets/screenshots/login/login.png)

A username + password is checked against the stored account. On success, a session cookie identifies
just the username — role and module access are re-read fresh from `users.json` on every request, not
cached in the cookie (see [Architecture Overview](architecture.html) for why that matters).

- **"Keep me signed in"** — unchecked, your session ends when you close the browser; checked, it can
  last up to 30 days (`app.permanent_session_lifetime`).
- **Failed-login lockout** — 5 failed attempts for the same username within 15 minutes locks that
  account for 15 minutes. An admin can clear it early from Manage Users.
- **"Forgot password?"** — a link on the login page itself opens a modal that lets you set a new
  password *before* signing in, by proving you know the current one (not a "reset via email" flow) —
  distinct from the avatar-menu "Change password" path under Profile management below, which requires
  an active session.

## Self sign-up and the invite code

If self sign-up is enabled, anyone who knows the current **invite code** can create their own account
at `/signup` — no admin action needed per account. This is the main alternative to an admin creating
every account by hand.

![Manage Users — Self sign-up panel with the invite code and Regenerate button](../../assets/screenshots/admin/manage-users.png)

- **It's one shared code for the whole platform**, not a per-person invite link — anyone who has it
  can sign up, so treat it like a password: share it only with people you actually want to have
  access.
- **New accounts always land as Viewer**, never Admin — self sign-up can't be used to grant admin
  access. Module access is seeded from whatever is currently configured under **Role Defaults** (see
  [Manage Users](../06-admin/manage-users.html)) — not automatically zero access, and not
  automatically full access either. If Role Defaults' Viewer entry is empty, that's exactly what a
  self-signed-up account gets: an account that can log in but sees no modules until an admin grants
  some.
- **Regenerate** (Manage Users, admin only) immediately invalidates the old code — anyone who still
  has the old one can no longer use it to sign up; only the newly generated code works from that
  point on. Do this if the code leaks or you just want to close the window for new signups without
  turning the feature off entirely.
- **Turning "Allow self sign-up" off** removes `/signup` as a path to a new account entirely —
  every account then has to be created by an admin, either from this console or via
  `scripts/manage_users.py add` (see [Manage Users](../06-admin/manage-users.html)).

## Creating an account directly (no invite code)

Manage Users' own **Accounts** section has a **Create account** form — Username, Display name,
Password, Role — separate from self sign-up. Clicking **Create account** makes the account
immediately, with no invite code involved, seeded from that role's current Role Defaults (module
access + Quick Launch), same as a self-signed-up Viewer would get. This is the fastest way for an
admin to hand someone a working login on the spot, without sharing the platform-wide invite code or
touching a terminal. Its individual grants can be adjusted afterward in the Accounts table below it.

![Manage Users — Accounts section, with the Create account form above the accounts table](../../assets/screenshots/admin/accounts-section.png)
- **Notify email on new signup** (optional, same panel) — if set, that address gets an email whenever
  someone self-registers, so an admin doesn't have to keep checking the Accounts table for
  surprises.

## Profile management

Every account — Admin or Viewer — can manage their own profile from the avatar menu (top-right chip,
click to open): **Edit profile** and **Change password**. Both open the same **My Profile** modal;
"Change password" just opens it focused on the password fields.

![Regular-user My Profile modal — profile, notification requests, and password](../../assets/screenshots/platform_ui/profile-modal.png)

```workflow
1. Click your avatar chip (top-right)
2. Edit profile (or Change password)
3. Profile picture: Choose image — server center-crops and resizes to a 256x256 PNG
4. Display name: edit the text field, Save name
5. Viewer notification request: enter the administrator-registered email ID, select subscriptions, Submit request
6. Change password: current password + new password twice, Change password
```

### Email notification requests for regular users

The notification section appears for **Viewer accounts**; administrators manage the shared member
registry from Notification Controls instead. The email address must already have been registered by
an administrator. A viewer can then subscribe or unsubscribe that address from **Command Center
alerts**, **Command Center summary**, **Daily Ops digest**, **PROD failure alerts**, **Monthly Ops
digest**, **PROD access / IP changes**, **Support email alerts**, and **Windchill alerts**.

Opening My Profile loads the current choices. **Submit request** saves all eight checkbox states and
links the registered email to that signed-in account. One registered address can belong to only one
account. An unknown address is rejected with instructions to ask an administrator; clearing a noisy
checkbox pauses that notification, and selecting it again resumes it.

This is entirely self-scoped — it only ever touches *your own* account, never anyone else's, which is
why it works identically for a Viewer with zero module access as it does for an Admin. There's no
self-service view of your own role or module grants here, though — that stays admin-only in
[Manage Users](../06-admin/manage-users.html).

While you're signed in, the app also pings the server roughly every 30 seconds in the background to
keep a "last active" timestamp current — purely to drive the presence dot admins see next to your
name in Manage Users (see [Manage Users](../06-admin/manage-users.html#presence)); it doesn't send or
store anything beyond that timestamp.

## The 5-capability ACL

For each module a Viewer is granted, an admin checks any combination of these — similar to a
Windchill ACL. Checking anything beyond Read implicitly includes Read.

| Capability | What it unlocks |
|---|---|
| **Full Control** | Everything in the module — deletes, live automation/scraping triggers, anything overwriting shared platform-wide data. Equivalent to admin, scoped to one module. |
| **Read** | View the module's pages and data — the baseline, implied by any other capability. |
| **Download** | Generate/download a file — reports, exports, RCA Word/PDF/PPT, Gantt export, etc. |
| **Modify** | Edit interactive content (Gantt progress notes, RCA report text, checklist items) — no file uploads. |
| **Modify Content** | Upload a file scoped to your own work (a PPT to convert, images attached to a report) — not shared platform data. |

Some modules haven't been individually audited route-by-route into these five buckets yet — for
those, anything beyond Read requires Full Control regardless of what's checked (as of this writing:
Budget Planner, PDF Editor, Mechanical Design Calculator, DCN Sequence Finder, Template Builder, and
Excel Merge).

### Full Control is always temporary for a Viewer

Checking **Full Control** for a Viewer on a module auto-reverts **60 minutes** after it's checked,
back to whatever that module had immediately before (or no access, if it had none). A countdown badge
(⏱) shows next to the module's name in both the admin console and that user's own top bar. There's no
way to make a Viewer's Full Control grant permanent from the console — if someone needs standing full
access everywhere, make them an Admin instead. (Accounts created directly via
`scripts/manage_users.py add` are the one exception — their default Full Control is a one-time setup
choice, not a temporary elevation, and doesn't expire.)

## Troubleshooting

**Redirected straight back to the login page** — your session expired, or an admin
suspended/changed your account; access is re-checked on every request, not cached. Sign in again.

**"Your account is read-only and cannot make this change" / "You don't have access to this module"**
— your account lacks the specific capability that action needs. Ask your admin for that module +
capability (e.g. Modify, Modify Content), not just any access.

**Account locked after failed sign-in attempts** — wait 15 minutes, or ask an admin to clear the
lockout early.

**A module is missing from the home page / waffle menu** — most likely you don't have any capability
granted for it yet.
