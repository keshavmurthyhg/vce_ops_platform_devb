"""
common/help/admin_help.py
===========================
Help content for the admin console (/admin/users) — accounts, login, and
the 5-capability ACL. Register in app.py:

    from common.help.admin_help import admin_help_bp
    app.register_blueprint(admin_help_bp)
"""

from flask import Blueprint, jsonify

admin_help_bp = Blueprint("admin_help", __name__)

_TOPICS = [
    {
        "id": "overview",
        "title": "📋 Overview",
        "content": """
<h3>Accounts &amp; Permissions — Overview</h3>
<p>Every person who uses this platform signs in with their own account. Each account has exactly one
role:</p>
<ul>
  <li><strong>Admin</strong> — full access to every module and every action, plus this Manage Users
      console. Nothing about an admin account is restricted.</li>
  <li><strong>Viewer</strong> — access is granted per module by an admin, using a 5-capability ACL
      (see the "Capabilities (ACL)" topic). A module a Viewer has no capabilities for is completely
      invisible to them — it doesn't appear on the home page, the module switcher (waffle menu), or
      respond to direct URLs.</li>
</ul>
<p>Accounts, sessions, and settings are stored locally in this server's <code>data/</code> folder
(<code>users.json</code>, <code>auth_settings.json</code>, <code>login_lockouts.json</code>,
<code>login_audit.jsonl</code>, <code>role_defaults.json</code>) — nothing is sent anywhere external.</p>
<p>This console also covers two admin-only areas beyond accounts themselves: <strong>Role Defaults</strong>
(what a brand-new account starts with) and, as a separate linked page, <strong>Process Monitor</strong>
(this platform's own server processes across dev/test/prod) — see their own topics in this list.</p>
""",
    },
    {
        "id": "login",
        "title": "🔑 How login works",
        "content": """
<h3>How Login Works</h3>
<h4>Signing in</h4>
<p>A username + password is checked against the stored account. On success, a session cookie is set
identifying just the username — your role and module access are re-read fresh from the account store
on <em>every</em> request, not cached in the cookie. That means if an admin suspends, demotes, or
deletes your account, or changes what you can access, it takes effect on your very next click — not
whenever your browser session happens to expire.</p>
<h4>"Keep me signed in"</h4>
<p>Unchecked, your session ends when you close the browser. Checked, it can last up to 30 days.</p>
<h4>Failed-login lockout</h4>
<p>5 failed password attempts for the same username within 15 minutes locks that account for 15
minutes — shown in this console under each account's status, and in the Recent Sign-in Activity table
below (with timestamp + source IP for each attempt, success or failure). An admin can clear a lockout
early from the account's row.</p>
<h4>Self sign-up</h4>
<p>If enabled (top of this page), anyone with the current invite code can create their own account at
<code>/signup</code>. New accounts are always created as Viewers, with module access seeded from
whatever is currently configured under <strong>Role Defaults</strong> below — not automatically zero
access, and not automatically full access either. If Role Defaults' Viewer entry is empty, that's what
a self-signed-up account gets; adjust Role Defaults if new accounts should start with something to work
with. Regenerate the invite code any time to invalidate the old one; turn self sign-up off entirely to
require admins to create every account via <code>scripts/manage_users.py add</code> instead.</p>
""",
    },
    {
        "id": "role-defaults",
        "title": "🎛️ Role Defaults",
        "content": """
<h3>Role Defaults</h3>
<p>Sets what a brand-new account starts with, per role — applied automatically the moment an account is
first assigned that role (self sign-up always lands as Viewer; an admin-created or CLI account can land
as either). Two tabs, one per role:</p>
<ul>
  <li><strong>Module access</strong> — the same 5-capability checkboxes as the Accounts table, applied
      once at creation time. Editing Role Defaults afterward does <strong>not</strong> retroactively
      change any existing account — only accounts created from that point on get the new defaults.
      Adjust an existing account's access individually in Accounts instead.</li>
  <li><strong>Quick Launch by default</strong> — seeds that new account's own home-page Quick Launch /
      hidden tile preferences (stored per-user, so the person can still customize it afterward; the
      seed only pre-populates it once, at account creation).</li>
</ul>
<p>The <strong>Admin</strong> tab's module-access grid is stored for record-keeping only — the admin
role bypasses every module-access check outright, so nothing checked or unchecked there changes what an
admin account can actually reach. Its Quick Launch defaults still take effect, though.</p>
<p>Save applies to whichever tab (Viewer / Admin) is currently open — the other tab's unsaved edits, if
any, are not touched.</p>
""",
    },
    {
        "id": "acl",
        "title": "🔐 Capabilities (ACL)",
        "content": """
<h3>The 5-Capability ACL</h3>
<p>For each module, an admin checks any combination of 5 capabilities for a Viewer — similar to a
Windchill ACL. Checking any capability other than Read implicitly includes Read (you can't act on a
page you can't see).</p>
<table style="width:100%;border-collapse:collapse;font-size:12px;margin-top:8px;">
  <thead><tr style="background:#e0f2fe;">
    <th style="padding:5px 8px;text-align:left;border:1px solid #bae6fd;">Capability</th>
    <th style="padding:5px 8px;text-align:left;border:1px solid #bae6fd;">What it unlocks</th>
  </tr></thead>
  <tbody>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;"><b>Full Control</b></td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Every action in that module, with no
        further checks — equivalent to admin, scoped to just this one module. This is what covers
        deletes, live automation/scraping triggers (e.g. Windchill Monitoring, Windchill CN), and any
        action that overwrites platform-wide shared data (e.g. replacing the master DCN/Ops tracker
        file) — none of those are reachable through the other 4 capabilities, by design.</td></tr>
    <tr style="background:#f8fafc;">
        <td style="padding:5px 8px;border:1px solid #e2e8f0;"><b>Read</b></td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">View the module's pages and data.
        The baseline capability — implied whenever any other box is checked.</td></tr>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;"><b>Download</b></td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Generate/download a file: reports,
        exports, RCA Word/PDF/PPT, Gantt export, etc.</td></tr>
    <tr style="background:#f8fafc;">
        <td style="padding:5px 8px;border:1px solid #e2e8f0;"><b>Modify</b></td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Edit interactive content in the module —
        e.g. Gantt progress notes and items, RCA report text, Checklist items — without uploading a
        file.</td></tr>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;"><b>Modify Content</b></td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Upload a file scoped to the user's own
        work — a PPT to convert, images attached to a report, files to compare. Distinct from actions
        that overwrite shared platform data, which stay behind Full Control regardless.</td></tr>
  </tbody>
</table>
<h4>⏱ Full Control auto-expires after 60 minutes</h4>
<p>Checking <b>Full Control</b> for a Viewer on a module is always temporary — it automatically
reverts <b>60 minutes</b> after you check it, back to whatever capabilities that module had
immediately before (or to no access at all, if it had none). This is unconditional: there's no
option to make a Viewer's Full Control grant permanent from this console — if someone genuinely
needs standing full access everywhere, make them an Admin instead.</p>
<ul>
  <li>The countdown only starts the moment Full Control actually turns <em>on</em> — re-saving an
      already-Full-Control module (e.g. toggling an unrelated checkbox on the same row) doesn't
      reset the clock.</li>
  <li>If you manually uncheck Full Control yourself before the hour is up, the pending countdown is
      cancelled immediately — the module keeps whatever capabilities you just set instead of waiting
      to auto-revert.</li>
  <li>The remaining time shows as a badge next to the module name in this console, and as a live
      countdown in that user's own top bar next to the module name, whenever they're on that
      module's page.</li>
  <li>Demoting an Admin down to Viewer starts a fresh 60-minute countdown on every module that's
      currently Full Control (an Admin's access was never subject to this rule, so there's no prior
      Viewer-level baseline to fall back to — those modules revert to no access at all once the timer
      runs out, unless you grant something else first).</li>
  <li>This only applies to grants made from this console. Accounts created directly via
      <code>scripts/manage_users.py add</code> keep their default Full Control permanently — that's a
      one-time setup choice, not an ad-hoc elevation.</li>
</ul>
<h4>Modules not yet fully classified</h4>
<p>Only the modules planned for PROD have been individually audited route-by-route into these 5
buckets. For any module not yet audited, checking Download/Modify/Modify Content has no additional
effect — anything beyond Read there still requires Full Control. Budget Planner, PDF Editor,
Mechanical Design Calculator, DCN Sequence Finder, Template Builder, and Excel Merge are in this
category today.</p>
<h4>Admin role</h4>
<p>Changing a user's role to Admin automatically sets every module to Full Control and unlocks this
console for them. There's no way to be an Admin with restricted module access — if you need someone
restricted, keep them a Viewer and grant specific capabilities instead.</p>
""",
    },
    {
        "id": "managing",
        "title": "🛠️ Managing accounts",
        "content": """
<h3>Managing Accounts</h3>
<p>Each row in the Accounts table supports:</p>
<ul>
  <li><strong>Role</strong> — switch between Admin and Viewer. You cannot demote your own account
      (prevents accidentally locking yourself out of admin).</li>
  <li><strong>Modules</strong> — per-module capability checkboxes (see "Capabilities (ACL)"). Changes
      save immediately per checkbox, no separate Save button.</li>
  <li><strong>Suspend / Reactivate</strong> — suspending blocks sign-in immediately without deleting
      the account or its history; the person's <em>current</em> session is also cut off on their next
      request. You cannot suspend your own account.</li>
  <li><strong>Unlock</strong> — appears only when an account is failed-login-locked; clears it early.</li>
  <li><strong>Reset password</strong> — sets a new password immediately (admin sets it directly, no
      email flow) — share it with the user through a channel of your choice.</li>
  <li><strong>Delete</strong> — permanently removes the account. You cannot delete your own account.
      Irreversible; there's no undo.</li>
</ul>
<h4>Creating accounts from the command line</h4>
<p>As an alternative to self sign-up, run on this machine:</p>
<pre style="background:#f1f5f9;padding:8px 10px;border-radius:6px;font-size:11.5px;overflow-x:auto;">venv\\Scripts\\python.exe scripts\\manage_users.py add</pre>
<p>Interactive prompts (username, display name, role, password via hidden input). Accounts created
this way default to <strong>Full Control on every module</strong> — narrow them down afterward here if
needed. Other CLI commands: <code>list</code>, <code>passwd</code>, <code>role</code>,
<code>suspend</code>, <code>activate</code>, <code>unlock</code>, <code>remove</code> — run the script
with no arguments to see usage.</p>
""",
    },
    {
        "id": "security",
        "title": "🛡️ Security monitoring",
        "content": """
<h3>Security Monitoring</h3>
<p>The Recent Sign-in Activity table (bottom of this page) logs every login attempt — timestamp,
username, success/failure, source IP, and failure reason (bad password vs. account locked). Watch for:</p>
<ul>
  <li>Repeated failures from an unfamiliar IP against a real username — possible credential guessing.</li>
  <li>Failures against usernames that don't exist — someone probing for valid accounts.</li>
  <li>An account showing "Locked" that you didn't expect to be under attack — worth asking that
      person, or resetting their password before unlocking.</li>
</ul>
<p>If you suspect an account is compromised or being targeted: suspend it immediately (blocks sign-in
and cuts off any active session on the next request), reset its password, then reactivate once you're
confident, or delete it if it's no longer needed.</p>
<h4>What you don't control from here</h4>
<p>This console governs application-level accounts and permissions only. It doesn't control network
reachability (VPN routing, firewall rules) or HTTPS/TLS — those are separate, machine- and
network-level concerns.</p>
""",
    },
    {
        "id": "process-monitor",
        "title": "🖥️ Process Monitor",
        "content": """
<h3>Process Monitor</h3>
<p>A separate admin-only page (<code>/admin/processes</code>, linked from the top of Manage Users) —
read-only visibility plus a kill switch for this platform's own <code>python app.py</code> server
processes across all <strong>3 known environments</strong>: dev, test, and prod. It groups processes
under an environment heading and shows PID, PPID, status, CPU%, memory, thread count, uptime, and full
command line for each.</p>
<h4>Orphaned worker children</h4>
<p>A venv's <code>Scripts\\python.exe</code> launcher re-launches the base interpreter as a child
process. Stopping the launcher stub directly (e.g. closing its console window) can leave that child
running and still bound to the port, with no obvious way to find it again. Process Monitor flags these
as <span style="color:#b3261e;font-weight:600;">orphan</span> — parent process gone or not python — so
they can be spotted and killed instead of quietly holding a port open.</p>
<h4>Scoping — this is not a general task manager</h4>
<p>Only python processes whose working directory is exactly one of the 3 known environment folders are
ever listed or killable here. Anything else on the machine — other Python scripts, other applications,
processes in any other folder — is invisible to this page and cannot be killed through it, by design.</p>
<h4>Killing a process</h4>
<p>Click <strong>Kill</strong> on a row and confirm. The process is asked to terminate gracefully first,
then force-killed after a short timeout if it hasn't exited. This immediately stops that environment's
server — anyone using it will be disconnected. Every kill is logged with the requesting admin's
username and the target PID.</p>
""",
    },
    {
        "id": "platform-administration",
        "title": "Platform Administration",
        "content": """
<h3>Admin Preferences Hub</h3>
<p>The admin hub groups controls into Accounts &amp; Access, Automation &amp; Communication,
Platform Health, and Environment &amp; Releases. Opening a group keeps the same cards but focuses the
selected category.</p>
<h4>Automation, credentials, and timings</h4>
<ul>
  <li><strong>Automations</strong> controls module/tracker scheduler state, interval, order, pause,
      and last-run information.</li>
  <li><strong>Tracker Delays</strong> separates Windchill Monitoring, Operations Center, and DCN
      Analytics into tabs. Changes apply to the next browser-automation run without a restart.</li>
  <li><strong>Credentials</strong> stores encrypted application credentials. A blank password while
      editing keeps the existing password; Remove deletes the stored credential.</li>
  <li><strong>Alert Emails &amp; Digests</strong> manages alert criteria, schedules, recipients, and
      manual sends.</li>
</ul>
<h4>Download &amp; Backup Directories</h4>
<p>Use this page to set server-side working, archive, and release-backup folders for supported
trackers and modules. These are filesystem locations on the server, not the browser's download
folder. Validate that the platform service account can read and write a directory before relying on
it for scheduled automation.</p>
<h4>Platform health</h4>
<p>Platform Logs provides module log inspection and temporary runtime-level controls. Site Status
switches the environment between online, maintenance, and offline modes. Host ID reports server and
client-address identity, while Environment Variables shows configured values with secrets masked.</p>
""",
    },
]


@admin_help_bp.route("/api/help/admin-users")
def admin_help_api():
    return jsonify({
        "module_title": "Manage Users — Help",
        "topics": _TOPICS,
    })
