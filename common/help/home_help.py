# =============================================================================
#  HOME / PLATFORM — HELP CONTENT API
#  common/help/home_help.py
#
#  Register in app.py:
#      from common.help.home_help import home_help_bp
#      app.register_blueprint(home_help_bp)
#
#  Route: GET /api/help/home-platform — this is the ONLY blueprint that may
#  own that route. A duplicate copy of this route once lived in
#  excel_compare_routes.py (pointing at a since-deleted HomeHelpProvider
#  class) and silently won because it was registered earlier in app.py,
#  which is why this file's content didn't actually reach the browser for a
#  while — worth remembering if the home help ever looks stale again: check
#  for a second route claiming this same path before assuming this file is
#  wrong.
# =============================================================================

from flask import Blueprint, jsonify

home_help_bp = Blueprint("home_help", __name__)

_TOPICS = [
    # ── 1. OVERVIEW ──────────────────────────────────────────────────────────
    {
        "id":    "overview",
        "title": "📋 Overview",
        "content": """
<h3>Ops Platform — Home</h3>
<p>An internal toolset for Windchill Operations work — incident tracking, RCA reporting, DCN/CN
automation, file comparison/conversion, and a handful of engineering and personal-productivity
utilities. All modules share one login, one navigation shell, and one server.</p>
<p>The home page lists <strong>26 modules across 6 workspaces</strong>. Its release value is read from
the current environment's Release Manager manifest, so the home summary and top-bar badge stay in
sync (v1.4 for this release). Module Builder is a DEVA-only authoring utility and is not part of the
user-facing module/help catalog.</p>
<h4>Modules</h4>
<table style="width:100%;border-collapse:collapse;font-size:12px;margin-top:8px;">
  <thead><tr style="background:#e0f2fe;">
    <th style="padding:5px 8px;text-align:left;border:1px solid #bae6fd;">Module</th>
    <th style="padding:5px 8px;text-align:left;border:1px solid #bae6fd;">Purpose</th>
  </tr></thead>
  <tbody>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;"><b>Operations</b></td><td style="padding:5px 8px;border:1px solid #e2e8f0;"></td></tr>
    <tr style="background:#f8fafc;"><td style="padding:5px 8px;border:1px solid #e2e8f0;">Command Center</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Unified work queue, team board, operational KPIs, alerts, and digests</td></tr>
    <tr style="background:#f8fafc;"><td style="padding:5px 8px;border:1px solid #e2e8f0;">Operations Center</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Live unified view of incidents, support emails, Azure/PTC/failures — the usual starting point</td></tr>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;">Windchill Monitoring</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">System performance tracking and Windchill health logs</td></tr>
    <tr style="background:#f8fafc;"><td style="padding:5px 8px;border:1px solid #e2e8f0;">Windchill CN Automation</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Search TEST Windchill, run Where Used, create Change Notices to reproduce PROD issues</td></tr>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;">Gantt Chart</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Daily progress tracking across incidents/Azure/PTC/failures/support emails, exportable</td></tr>
    <tr style="background:#f8fafc;"><td style="padding:5px 8px;border:1px solid #e2e8f0;">Incident Checklists</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Auto-generated pass/fail checklists per incident type</td></tr>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;">Incident Closure</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Gantt-launched workflow that packages closure evidence and resolves linked work</td></tr>
    <tr style="background:#f8fafc;"><td style="padding:5px 8px;border:1px solid #e2e8f0;">Leave Tracker</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Team working-hours, leave, comp-off, and holiday calendar</td></tr>

    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;"><b>Analytics</b></td><td style="padding:5px 8px;border:1px solid #e2e8f0;"></td></tr>
    <tr style="background:#f8fafc;"><td style="padding:5px 8px;border:1px solid #e2e8f0;">DCN Analytics Dashboard</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Trends and history for skipped DCN sequences</td></tr>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;">Search Module</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Cross-tracker search across incidents, bugs and cases</td></tr>

    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;"><b>Reports &amp; Documents</b></td><td style="padding:5px 8px;border:1px solid #e2e8f0;"></td></tr>
    <tr style="background:#f8fafc;"><td style="padding:5px 8px;border:1px solid #e2e8f0;">RCA Report Generator</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Create, preview and download root cause analysis reports (Word/PDF/PPT/ZIP)</td></tr>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;">Bulk Generator</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Generate bulk change/document packages from filtered incidents</td></tr>
    <tr style="background:#f8fafc;"><td style="padding:5px 8px;border:1px solid #e2e8f0;">Document Converter</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Convert between PPT, Word and PDF; build RCA docs from a PPT</td></tr>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;">RCA Diagram Builder</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Build editable 5-Why and Fishbone diagrams</td></tr>

    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;"><b>Compare &amp; Merge</b></td><td style="padding:5px 8px;border:1px solid #e2e8f0;"></td></tr>
    <tr style="background:#f8fafc;"><td style="padding:5px 8px;border:1px solid #e2e8f0;">Excel Compare</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Diff two Excel workbooks side by side</td></tr>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;">Word Compare</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Diff two Word documents side by side</td></tr>
    <tr style="background:#f8fafc;"><td style="padding:5px 8px;border:1px solid #e2e8f0;">Excel Merge</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Merge multiple Excel workbooks into one</td></tr>

    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;"><b>Diagnostics</b></td><td style="padding:5px 8px;border:1px solid #e2e8f0;"></td></tr>
    <tr style="background:#f8fafc;"><td style="padding:5px 8px;border:1px solid #e2e8f0;">Log Analyzer</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Parse Windchill MethodServer log4j files in the browser</td></tr>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;">GZ Reader</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Read and search compressed .gz log archives</td></tr>
    <tr style="background:#f8fafc;"><td style="padding:5px 8px;border:1px solid #e2e8f0;">Event Viewer</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Cross-module activity log search + read-only environment variable view</td></tr>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;">Debug Studio</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Load a codebase, search it by keyword, then get an AI-assisted root cause and fix staged as a reviewable diff</td></tr>
    <tr style="background:#f8fafc;"><td style="padding:5px 8px;border:1px solid #e2e8f0;">Module Map</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Static import-graph scan of every module — see which files are reachable from app.py</td></tr>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;">Windchill Debugger</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Local, PTC-documentation-grounded diagnosis for Windchill errors</td></tr>

    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;"><b>Admin</b></td><td style="padding:5px 8px;border:1px solid #e2e8f0;"></td></tr>
    <tr style="background:#f8fafc;"><td style="padding:5px 8px;border:1px solid #e2e8f0;">Automation Controls</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Enable, disable, or pause scheduled collectors by module and tracker</td></tr>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;">Notification Controls</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Manage email subscriptions and manually verify individual OPS notifications</td></tr>
    <tr style="background:#f8fafc;"><td style="padding:5px 8px;border:1px solid #e2e8f0;">Data Rehost</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Diff PROD's operational data against TEST/DEVA and selectively pull changed files over, with an automatic pre-overwrite backup</td></tr>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;">Release Manager</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Promote code from DEV to TEST/PROD with a diff-and-select view, then Deploy → Validate → Finalize into a versioned release</td></tr>
  </tbody>
</table>
""",
    },

    # ── 2. HOW TO USE ─────────────────────────────────────────────────────────
    {
        "id":    "how-to-use",
        "title": "🚀 How to Use",
        "content": """
<h3>Getting Started</h3>

<h4>Signing in</h4>
<p>Every page requires an account. If you don't have one yet, ask your admin for the current invite
code and create one at <code>/signup</code> — new accounts start as read-only Viewers with
<strong>no modules enabled</strong> until an admin grants you access (see the "Accounts &amp;
Permissions" topic).</p>

<h4>Finding a module</h4>
<ul>
  <li>The home page's <strong>Quick Launch</strong> panel shows your most commonly used modules;
      <strong>All Modules</strong> (right-hand panel) lists everything you have access to, grouped by
      category.</li>
  <li>From any module, click the <strong>waffle icon</strong> (top-left, next to "Ops Platform") to
      jump directly to another module without going back to the home page.</li>
  <li>You'll only ever see modules you've actually been granted — everything else is simply absent
      from these lists.</li>
</ul>

<h4>Inside a module</h4>
<p>The left <strong>icon rail</strong> opens a sliding panel (filters, actions, module-specific
settings) without leaving the page. The top toolbar carries module-specific actions (e.g. Download,
Add Item). The status line at the bottom of the panel reports background task progress.</p>

<h4>Getting help on any page</h4>
<p>Click the <strong>?</strong> icon in the top-right toolbar. A flyout opens listing that module's
help topics — click one to read it.</p>

<h4>Downloading a module as a standalone package</h4>
<p>Admins only: the download icon in the top-right toolbar opens a panel to package any module as a
self-contained ZIP. See the "Standalone Modules" topic for details.</p>
""",
    },

    # ── 3. NAVIGATION ─────────────────────────────────────────────────────────
    {
        "id":    "shortcuts",
        "title": "⌨️ Navigation",
        "content": """
<h3>Navigation</h3>
<ul>
  <li><kbd>Esc</kbd> closes whatever panel, modal, or flyout is currently open — the one keyboard
      shortcut wired up platform-wide today.</li>
  <li>The <strong>waffle menu</strong> (top-left) is the fastest way to switch modules — it only
      lists the ones you have access to.</li>
  <li>The <strong>global search bar</strong> at the top of most pages filters what's already loaded
      on the page as you type — it doesn't query the server.</li>
  <li><strong>Clear workspace</strong> (icon rail, bottom) resets a module's in-progress state —
      clears uploaded files, filters, and cached previews back to a clean slate.</li>
</ul>
<p>If a shortcut you'd expect (Ctrl+something, Alt+number) doesn't do anything, that's expected —
this section lists only what's actually implemented, not what might be nice to add later.</p>
""",
    },

    # ── 4. SETTINGS & CONFIGURATION ───────────────────────────────────────────
    {
        "id":    "settings",
        "title": "⚙️ Settings & Configuration",
        "content": """
<h3>Platform Settings</h3>
<p>Click the <strong>⚙</strong> gear icon in the top-right toolbar to open Settings.</p>

<h4>Appearance — everyone can change this</h4>
<ul>
  <li><strong>Theme</strong> — Light / Dark / System / Snow (navy) / Windchill (WC UI)</li>
  <li><strong>Accent color</strong>, <strong>font size</strong> (Small/Medium/Large), <strong>font
      style</strong>, and <strong>text color</strong> overrides — all apply instantly, no reload
      needed, and are remembered per-browser.</li>
</ul>

<h4>Files &amp; Paths, Data Sources, Account, Dashboard — admins only</h4>
<p>Viewers only see the Appearance tab. These other tabs configure things that affect every user of
the platform (upload/output folders, which data source feeds each tracker, company/environment
credentials, home page tile defaults) — restricted to admins so a Viewer account can't
accidentally change shared configuration. See "Accounts &amp; Permissions" for the full access
model.</p>

<h4>Module Settings</h4>
<p>Some modules have their own settings panel behind the icon rail (module-specific automation
schedules, thresholds, etc.) — also admin-only, for the same reason.</p>
""",
    },

    # ── 5. DARK MODE ─────────────────────────────────────────────────────────
    {
        "id":    "dark-mode",
        "title": "🌙 Themes",
        "content": """
<h3>Themes</h3>
<p>Five themes are available — Light, Dark, System, Snow (navy), and Windchill (WC UI) — applying
consistently across every module, table, and modal.</p>

<h4>How to switch</h4>
<ol>
  <li>Click the <strong>⚙</strong> gear icon in the top-right toolbar</li>
  <li>Under <strong>Appearance → Theme</strong>, pick one</li>
</ol>
<p>The theme applies immediately — no page reload.</p>

<h4>System mode</h4>
<p><em>System</em> follows your OS light/dark preference and updates live if you change it while the
app is open.</p>

<h4>Preference is per-browser</h4>
<p>Your choice is saved in this browser's <code>localStorage</code>, not on the server — it won't
follow you to a different machine or browser, and clearing site data resets it to default.</p>
""",
    },

    # ── 6. STANDALONE MODULES ─────────────────────────────────────────────────
    {
        "id":    "standalone",
        "title": "📦 Standalone Modules",
        "content": """
<h3>Downloading Standalone Module Packages</h3>
<p><strong>Admin-only feature.</strong> Most modules can be packaged as a self-contained ZIP to run
independently of this server — useful for handing one tool to someone without giving them access to
everything else.</p>
<p><strong>Not offered for standalone download:</strong> Module Map (it scans this platform's own
codebase — there's nothing meaningful to scan once it's the only thing in the package), and Data
Rehost / Release Manager (both require live access to this platform's PROD/TEST/DEVA
environments, which only exists on this host).</p>

<h4>How to download a package</h4>
<ol>
  <li>Open the download icon in the top-right toolbar (admins only — hidden for Viewer accounts)</li>
  <li>Pick a module (or "All Modules" for the full platform) and what to include</li>
  <li>Extract the ZIP on the target machine</li>
  <li>From that folder: <code>pip install -r requirements.txt</code>, then
      <code>python app.py</code></li>
</ol>
<p>There's no generated launcher script — running it is the same <code>python app.py</code> pattern
as the combined server, just scoped to one module's blueprint.</p>

<h4>What's included</h4>
<ul>
  <li>The module's own source, templates, static files, and help content</li>
  <li>The shared <code>common/</code> library</li>
  <li>A generated standalone <code>app.py</code>, plus <code>requirements.txt</code></li>
  <li>Data files and upload/output folder stubs, if selected</li>
</ul>

<h4>Standalone limitations</h4>
<ul>
  <li>Cross-module navigation links (waffle menu entries to other modules) won't resolve — this
      package only contains the one module</li>
  <li>No login system is included — a standalone package has no accounts of its own</li>
  <li>Any live-Windchill/browser-automation features still need Edge + the driver setup that the
      full platform relies on</li>
</ul>

<h4>Desktop app builds</h4>
<p>Excel Merge additionally has a pre-built Windows desktop executable (PyInstaller) available from
the same download panel — a proper standalone .exe, not a Python package. No other module has one
built yet.</p>
""",
    },

    # ── 7. ACCOUNTS & PERMISSIONS ─────────────────────────────────────────────
    {
        "id":    "permissions",
        "title": "🔐 Accounts & Permissions",
        "content": """
<h3>Accounts &amp; Permissions</h3>
<p>Every account has a role — <b>Admin</b> (full access to everything, including the Manage Users
console) or <b>Viewer</b> (access is granted per module by an admin, using a 5-capability ACL). A
Viewer with no capabilities granted for a module can't see it at all — it's absent from the home
page and the waffle menu, and direct URLs to it are blocked too.</p>

<h4>The 5 capabilities</h4>
<p>For each module a Viewer is granted, an admin checks any combination of these — similar to a
Windchill ACL:</p>
<table style="width:100%;border-collapse:collapse;font-size:12px;margin-top:8px;">
  <thead><tr style="background:#e0f2fe;">
    <th style="padding:5px 8px;text-align:left;border:1px solid #bae6fd;">Capability</th>
    <th style="padding:5px 8px;text-align:left;border:1px solid #bae6fd;">What it allows</th>
  </tr></thead>
  <tbody>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;"><b>Full Control</b></td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Everything in the module — including
        deletes, automation/scraping triggers, and anything touching shared platform-wide data.
        Equivalent to admin, scoped to just this one module.</td></tr>
    <tr style="background:#f8fafc;">
        <td style="padding:5px 8px;border:1px solid #e2e8f0;"><b>Read</b></td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">View the module's pages and data —
        the baseline, implied by any other capability.</td></tr>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;"><b>Download</b></td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Generate/download a file — reports,
        exports, etc.</td></tr>
    <tr style="background:#f8fafc;">
        <td style="padding:5px 8px;border:1px solid #e2e8f0;"><b>Modify</b></td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Edit interactive content (e.g. Gantt
        progress notes, RCA report text) — no file uploads.</td></tr>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;"><b>Modify Content</b></td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">Upload a file scoped to your own work
        (a PPT to convert, images attached to a report) — not shared platform data.</td></tr>
  </tbody>
</table>
<p style="margin-top:8px;">Some modules haven't been individually audited into these five buckets
yet — for those, anything beyond Read requires Full Control regardless of what else is checked.</p>
<p>If an admin grants you <b>Full Control</b> on a module, it's temporary — a countdown badge (⏱)
appears next to that module's name in the top bar, and access automatically drops back to whatever
you had before once it reaches 0:00. Ask your admin to re-grant it if you need more time.</p>

<h4>Managing accounts (admins)</h4>
<p>Avatar menu (top right) → <b>Manage users</b> — change roles, grant/revoke per-module
capabilities, suspend or delete accounts, reset passwords, unlock a failed-login lockout, and review
recent sign-in activity. That page has its own detailed Help panel covering login mechanics, the ACL,
and security monitoring in full.</p>
""",
    },

    # ── 8. TROUBLESHOOTING ────────────────────────────────────────────────────
    {
        "id":    "troubleshoot",
        "title": "🔧 Troubleshooting",
        "content": """
<h3>Troubleshooting</h3>

<h4>❌ Redirected straight back to the login page</h4>
<p>Your session expired, or an admin suspended/deleted your account, or (if using "Keep me signed
in") the account itself was changed — access is re-checked on every request, not cached. Sign in
again; if that also fails, ask your admin to check your account status.</p>

<h4>❌ "Your account is read-only and cannot make this change" / "You don't have access to this
module"</h4>
<p>Your account doesn't have the capability that action needs (see "Accounts &amp; Permissions").
Ask your admin to grant the specific module + capability (e.g. Modify, Modify Content) you need —
not just any access.</p>

<h4>❌ Account locked after failed sign-in attempts</h4>
<p>5 failed attempts within 15 minutes locks the account for 15 minutes. Wait it out, or ask an admin
to clear the lockout early from the Manage Users console.</p>

<h4>❌ A module is missing from the home page / waffle menu</h4>
<p>Most likely you simply don't have any capability granted for it — ask an admin. If you're an
admin and a module is missing for everyone, check the server terminal for a blueprint import error
on startup.</p>

<h4>❌ Page shows "404 Not Found" for a module</h4>
<p>Confirm you're on the combined server's URL/port, not a leftover standalone module URL from a
different port.</p>

<h4>❌ Help flyout says "No help available for this module" or shows nothing</h4>
<p>Open the browser console (F12) and check for a failed <code>GET /api/help/…</code> request —
usually a startup import error in that module's help blueprint. Restart the server.</p>

<h4>❌ Downloading a file triggers a Chrome "insecure" warning</h4>
<p>The server currently runs over plain HTTP, not HTTPS — Chrome flags any download over an
unencrypted connection this way. This is a known, deliberate tradeoff for now (a prior HTTPS attempt
with a self-signed certificate caused page loads to time out) — not something to try to fix locally
per-browser.</p>

<h4>❌ Theme reverts after switching browsers or clearing site data</h4>
<p>Theme/font preferences live in this browser's <code>localStorage</code>, not your account — they
don't follow you across browsers or machines.</p>
""",
    },
]


@home_help_bp.route("/api/help/home-platform")
def home_help_api():
    return jsonify({
        "module_title": "Ops Platform — Help",
        "topics": _TOPICS,
    })
