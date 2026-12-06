"""Page-specific help for the Admin Preferences workspace."""

from flask import Blueprint, jsonify


admin_features_help_bp = Blueprint("admin_features_help", __name__)


def _topic(topic_id, title, content):
    return {"id": topic_id, "title": title, "content": content}


_HELP = {
    "preferences": (
        "Admin Preferences — Help",
        [
            _topic("overview", "Workspace overview", """
<h3>Admin Preferences</h3>
<p>This admin-only workspace groups platform controls into four areas:</p>
<ul>
  <li><strong>Access &amp; security</strong> — accounts, sign-up, roles, defaults, and module ACLs.</li>
  <li><strong>Automation &amp; communication</strong> — schedules, tracker delays, credentials,
      alerts/digests, and branding.</li>
  <li><strong>Platform health</strong> — processes, logs, site availability, and host identity.</li>
  <li><strong>Environment &amp; releases</strong> — environment settings, directories, data rehost,
      and controlled releases.</li>
</ul>
<p>Select a category heading to focus its cards and toolbar. Changes here can affect every user or
background job, so confirm the active environment before saving.</p>
"""),
            _topic("safe-use", "Safe administration", """
<h3>Safe administration</h3>
<ul>
  <li>Use the least-permissive role/capability combination that meets the user's need.</li>
  <li>Change one scheduler or timeout group at a time, then confirm its next run in Platform Logs.</li>
  <li>Test directories and credentials before enabling unattended automation.</li>
  <li>Use maintenance mode before disruptive work and Release Manager for code promotion/rollback.</li>
  <li>Never copy masked secrets from Environment Variables as though they were complete values.</li>
</ul>
"""),
        ],
    ),
    "automations": (
        "Automations — Help",
        [
            _topic("controls", "Scheduler controls", """
<h3>Automation controls</h3>
<p>Each module card controls the same saved scheduler settings used by that module.</p>
<ul>
  <li><strong>Module switch</strong> enables or disables every scheduled tracker in that module.</li>
  <li><strong>Tracker switch</strong> affects only that collector.</li>
  <li><strong>Interval / start time</strong> controls when a tracker becomes due.</li>
  <li><strong>Priority/order</strong> controls execution sequence when multiple trackers are due.</li>
  <li><strong>Pause</strong> temporarily skips scheduled execution until the displayed expiry.</li>
</ul>
<p>Disabling or pausing scheduling does not block an authorized manual Run Now action. Select
<strong>Refresh</strong> to re-read the persisted state after a run or another administrator's edit.</p>
"""),
            _topic("modules", "Included modules", """
<h3>Included automation</h3>
<p>The console covers Windchill Monitoring, Operations Center, and DCN Analytics. Windchill includes
transaction, WVS, worker, Cadadmin, Failed/Pending ESI, and ONR jobs; Operations includes ServiceNow,
PTC, Azure Bugs/Features, and AOM User Stories; DCN includes Yesterday, Today, and Full Range jobs.
Some trackers expose subcategories, such as WVS states, which can be enabled independently.</p>
"""),
        ],
    ),
    "tracker-timings": (
        "Tracker Delays — Help",
        [
            _topic("timings", "Timing controls", """
<h3>Per-tracker delay and waiting times</h3>
<p>Choose Windchill Monitoring, Operations Center, or DCN Analytics, then edit timeout, polling,
settling, download, and deliberate wait values for individual browser automations. Values are in
seconds and apply on the next run without restarting the server.</p>
<p>Select <strong>Save all timings</strong> to persist every displayed tracker. <strong>Restore
defaults</strong> restores the built-in values in the form; save afterward to persist them.</p>
"""),
            _topic("guidance", "Tuning guidance", """
<h3>How to tune safely</h3>
<p>Increase a timeout when logs show a page, popup, export, or download regularly finishes just after
the current limit. Increase polling intervals only when the target system needs breathing room.
Very small values create false failures; very large values make genuine failures slow to surface.
Record the old value and validate one complete tracker run after each change.</p>
"""),
        ],
    ),
    "credentials": (
        "Automation Credentials — Help",
        [
            _topic("manage", "Manage credentials", """
<h3>Edge automation credentials</h3>
<p>Credentials are encrypted at rest and used by approved Edge/Selenium automations.</p>
<ul>
  <li><strong>Save / Replace</strong> stores the URL, username/email, and password.</li>
  <li>When editing an existing entry, leave Password blank to keep the stored password.</li>
  <li><strong>Add credential</strong> creates a custom site entry.</li>
  <li><strong>Remove</strong> deletes the stored secret and may stop dependent automation.</li>
</ul>
<p>The configured indicator confirms that a secret exists; it never reveals the password. Verify the
site URL and account access in the shared Edge debug session before scheduling unattended runs.</p>
"""),
        ],
    ),
    "brand-studio": (
        "Brand Studio — Help",
        [
            _topic("branding", "Brand & welcome", """
<h3>Brand and welcome content</h3>
<p>Edit the product/client names, login welcome text, tagline, post-login welcome text, primary logo,
and favicon. Select a text field to open typography controls for font, size, color, bold, italic,
and underline. The preview updates immediately; the live platform changes only after
<strong>Save all changes</strong>.</p>
"""),
            _topic("slides-news", "Slides & news", """
<h3>Login slides and news</h3>
<p>Add, edit, or remove up to eight preview slides and news items. Slide delay controls rotation.
News scroll speed and end pause control the announcement feed. Transition and section-background
settings affect their corresponding login-preview area. Review the preview in all supported themes
before saving, especially after uploading light/dark logo assets.</p>
"""),
        ],
    ),
    "processes": (
        "Process Monitor — Help",
        [
            _topic("monitor", "Monitor processes", """
<h3>Process Monitor</h3>
<p>Shows platform Python processes for the registered DEVA, TEST, and PROD roots, including PID,
parent PID, CPU, memory, threads, uptime, status, and command line. Orphan markers identify worker
children whose launcher is gone. <strong>Refresh</strong> re-reads the operating-system state.</p>
<p><strong>Kill</strong> stops the selected environment process and disconnects its users. Confirm the
environment and PID first; use Site Status/maintenance mode and coordinate a restart when appropriate.
Processes outside registered platform roots are intentionally not exposed.</p>
"""),
        ],
    ),
    "logs": (
        "Platform Logs — Help",
        [
            _topic("inspect", "Search logs", """
<h3>Inspect platform logs</h3>
<p>Filter by message text, severity, module, From/To time, and current versus archived files. Reset
clears filters; Refresh queries again. Select a result to inspect its timestamp, logger, source, and
message. Archived searches may take longer.</p>
"""),
            _topic("levels-download", "Levels & downloads", """
<h3>Runtime levels and export</h3>
<p>Logger Levels is a trial runtime control for Operations Center, Windchill Monitoring, and Command
Center. ERROR is the normal default; DEBUG/TRACE/ALL can generate high volume and should be temporary.
OFF can hide evidence needed for diagnosis.</p>
<p>CSV/TXT downloads use the current module, severity, text, date, and archive filters and include up
to 50,000 matching events. Log exports may contain operational identifiers and paths; handle them as
internal diagnostic data.</p>
"""),
        ],
    ),
    "site-status": (
        "Site Status — Help",
        [
            _topic("status", "Availability modes", """
<h3>Site availability</h3>
<ul>
  <li><strong>Online</strong> — normal user access.</li>
  <li><strong>Maintenance</strong> — blocks ordinary use while administrators perform planned work.</li>
  <li><strong>Offline</strong> — marks the environment unavailable.</li>
</ul>
<p>Select a mode and Save. This changes the application's access state; it does not stop the Python
process. Use Process Monitor or the approved environment restart workflow when the server itself must
be stopped or restarted. Confirm the environment before changing availability.</p>
"""),
        ],
    ),
    "host-id": (
        "Host ID — Help",
        [
            _topic("identity", "Host identity", """
<h3>Host and client identity</h3>
<p>Displays the server host name/address and the requesting client's detected address, together with
configuration-drift indicators used to diagnose environment or network mismatches. Refresh after a
VPN, DNS, host, or interface change. This page is diagnostic and does not modify network settings.</p>
"""),
        ],
    ),
    "environment-variables": (
        "Environment Variables — Help",
        [
            _topic("variables", "Review variables", """
<h3>Environment-driven configuration</h3>
<p><strong>Project</strong> lists shared platform variables. <strong>Module</strong> shows variables
associated with the selected module. Values come from the running process/environment registry and
are read-only here.</p>
<p>Secret-like values are masked. A masked value confirms configuration, not the original plaintext;
do not paste it into another environment. To change a variable, use the approved host/service
configuration process and restart the affected environment if that variable is read at startup.</p>
"""),
        ],
    ),
    "cross-link-preview": (
        "Cross-link Preview & Export — Help",
        [
            _topic("policy", "Shared policy", """
<h3>Shared preview and report policy</h3>
<p>The <strong>Shared cross-link</strong> switch enables or disables every listed integration. The
Search, Command Center, and OPS Center selectors control their interactive preview and exported
report content independently.</p>
<p>Preview switches affect on-screen modals. Export switches remove content server-side from newly
downloaded HTML, Word, PDF, and Excel reports.</p>
"""),
            _topic("rca", "RCA tools", """
<h3>RCA generation tools</h3>
<p>RCA Generator, Converter, and Bulk RCA Generator share the report builder but retain separate
controllers and section policies. Save changes before refreshing other open pages.</p>
"""),
        ],
    ),
    "directories": (
        "Download & Backup Directories — Help",
        [
            _topic("directories", "Configure directories", """
<h3>Server-side working and backup folders</h3>
<p>Set the download/working, archive, and release-backup paths used by supported trackers and admin
tools. These paths are on the server running the platform—not the browser user's Downloads folder.</p>
<ol>
  <li>Enter an absolute local or approved network/UNC path for each feature.</li>
  <li>Confirm the platform service account can create, read, move, and delete the files that workflow
      manages.</li>
  <li>Select <strong>Save directories</strong>, then run the affected tracker once and verify its log.</li>
</ol>
<p>Changing a path does not move old files. Avoid pointing two environments at the same mutable
working directory; release backups should use a durable location with adequate free space.</p>
"""),
        ],
    ),
}


@admin_features_help_bp.route("/api/help/admin-feature/<feature>")
def admin_feature_help_api(feature):
    title, topics = _HELP.get(feature, _HELP["preferences"])
    return jsonify({"module_title": title, "topics": topics})
