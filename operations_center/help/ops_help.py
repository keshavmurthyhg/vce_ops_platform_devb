# =============================================================================
#  OPERATIONS CENTER — HELP CONTENT API
#  operations_center/help/ops_help.py
#
#  Register in app.py:
#      from operations_center.help.ops_help import ops_help_bp
#      app.register_blueprint(ops_help_bp)
# =============================================================================

from flask import Blueprint, jsonify

ops_help_bp = Blueprint("ops_help", __name__)

_OPS_HELP_TOPICS = [
    # ── 1. OVERVIEW ──────────────────────────────────────────────────────────
    {
        "id":    "overview",
        "title": "📋 Overview",
        "content": """
<h3>Operations Center</h3>
<p>The Operations Center aggregates live data from five sources into a single
unified monitoring view:</p>
<ul>
  <li><strong>Support Emails</strong> — collected directly from Outlook (win32com), no Excel involved</li>
  <li><strong>PROD Failures</strong> — Windchill integration-failure alerts, collected directly from Outlook</li>
  <li><strong>SNOW Incidents</strong> — ServiceNow tickets (live API or <code>data/Snow.xlsx</code> fallback)</li>
  <li><strong>Azure Bugs</strong> — Azure DevOps bugs/stories (live API or <code>data/Azure.csv</code> fallback)</li>
  <li><strong>PTC Cases</strong> — PTC support-portal cases (<code>data/Ptc.csv</code>)</li>
</ul>
<p>Click any KPI tile at the top to jump to the full table for that category.
The mini cards on the dashboard show the most recent items from each source with
a last-updated timestamp at the bottom.</p>
""",
    },

    # ── 2. HOW TO USE ─────────────────────────────────────────────────────────
    {
        "id":    "how-to-use",
        "title": "🚀 How to Use",
        "content": """
<h3>Using All Five Operations Trackers</h3>

<h4>Step 1 — Collecting Support Emails &amp; PROD Failures</h4>
<p>These two trackers connect straight to Outlook (via win32com) — <strong>no Excel is
involved by default</strong>. Collected rows are appended to
<code>data/history/support_emails_history.csv</code> and
<code>data/history/integration_failures_history.csv</code>, which is the
permanent historical record the dashboard reads from (not the live Outlook
mailbox), so date-range filters like "Last 90 Days" keep working even after
old emails are cleared out of Outlook.</p>
<p>Trigger a collection from the <strong>Data Sources</strong> dock
(<strong>Collect Support Emails</strong> / <strong>Collect PROD Failures</strong>), or
let the per-tracker background automation do it — see Settings below.</p>

<h4>Step 2 — SNOW / Azure / PTC</h4>
<p>These three read from a live API when configured (see <code>common/config.py</code>),
falling back to an Excel/CSV export otherwise:</p>
<ul>
  <li><code>data/Snow.xlsx</code> — ServiceNow incident export</li>
  <li><code>data/Azure.csv</code> — Azure DevOps bug export</li>
  <li><code>data/Ptc.csv</code> — PTC Case Tracker CSV export</li>
</ul>
<p>Use <strong>Upload Latest Data Files</strong> in the Data Sources dock to replace
these manually, or <strong>Refresh Power Query</strong> to pull them via the Excel
workbook (<code>data/operations_tracker.xlsx</code>) if that's how your environment
is wired. Power Query refresh is a separate manual action; scheduled tracker collection does not
require opening the workbook.</p>
<p>The current Run Now/KPI refresh paths can also collect directly from the source systems:
ServiceNow downloads and retains the latest incident report, Azure refreshes Bugs, Features, and
AOM User Stories, and PTC downloads its latest case export. Successful runs reload the corresponding
table, cards, KPI values, and completion timestamp. These browser automations require the configured
credentials/directories and the shared Edge debug session.</p>

<h4>Step 3 — Filter and explore</h4>
<p>Use the <strong>Filters</strong> dock (funnel icon) to narrow results with the controls available
for the active tracker, including date, status/category, ownership/group, environment, or server.</p>

<h4>Step 4 — Open a tracker and use its KPI chips</h4>
<p>Select a dashboard KPI tile, mini-card <strong>View all</strong> link, toolbar tab, or Navigate
panel item. KPI-tile clicks can both open the table and run that tracker, depending on
Settings → Automation. Inside a table, select a KPI chip to filter to that category; select the
active chip again or Total to clear it. Use <strong>Dashboard</strong> to return.</p>

<h4>Step 5 — Create reports or digests</h4>
<p>Open <strong>Reports</strong> for Daily, Weekly, Summary, or custom Date Range reports. Choose the
date preset, included trackers, and HTML preview, multi-sheet Excel, or print/PDF output. Use
<strong>Prepare Digest</strong> to build the nine daily HTML digest files and review alert results.</p>

<h4>Refresh Data versus Run Now</h4>
<p><strong>Refresh Data</strong> reloads the latest saved data. <strong>Run Now</strong> executes all
enabled Operations Center collectors. Individual collection buttons and KPI automation run only
the selected source.</p>
""",
    },

    # ── 3. SETTINGS ────────────────────────────────────────────────────────────
    {
        "id":    "settings",
        "title": "⚙️ Settings",
        "content": """
<h3>Settings (rail Settings icon)</h3>

<h4>🤖 Automation</h4>
<ul>
  <li><strong>Automation Enabled</strong> — master on/off switch for all background collection.</li>
  <li><strong>Records to collect</strong> — how many items to pull from Outlook per
      collection run for Support Emails / PROD Failures, and how many history rows to
      load for display &amp; filtering (default 500). <strong>Raise this after a
      high-volume period</strong> (e.g. a weekend integration outage produced 400+
      failures) — otherwise a date filter like "Last 90 Days" can come back empty even
      though the rows exist in history, because only the most recent N rows were loaded.</li>
  <li><strong>Per-tracker rows</strong> (Support / PROD Failures / SNOW / Azure / PTC) —
      enable/disable each tracker individually, set its refresh interval in minutes, or
      pause it for 30 min / 1 hr / 4 hrs.</li>
  <li><strong>Trigger automation on KPI click</strong> / <strong>Open table on KPI click</strong> —
      control what clicking a dashboard KPI tile does.</li>
</ul>

<h4>⏱ Tracker Timings (Admin Only)</h4>
<p>Controls collector timeouts, waits, retry timing, and related automation timing values. Save
changes only after confirming the source-system response time; values that are too short can stop a
download before it completes, while excessive waits make failed runs slow to recover.</p>

<h4>🔎 Filtering</h4>
<p>Add your own output filters per tracker (field / operator / value — contains, does
not contain, equals, does not equal). A row must pass every filter for its tracker to
remain visible anywhere in the app, including exports and digests.</p>

<h4>📋 Reports &amp; Alerts</h4>
<p>Configure report identity (title, from/to email), alert thresholds per tracker, the
default date range for generated reports, and status-badge appearance.</p>

<h4>🧩 Dashboard</h4>
<p>Show or hide individual KPI tiles and configure separate KPI and mini-card lookback ranges for
each tracker. Automatic mode follows the tracker range; manual mode accepts a day count, where
<strong>0 days</strong> means all available data. A tile closed with ✕ is restored here.</p>

<h4>🖧 Server Mapping</h4>
<p>Maps a Windchill server to an Environment (PROD/TEST/QA/DEV.../etc.) — this is what
classifies each PROD Failures row. Each entry has:</p>
<ul>
  <li><strong>Environment</strong> — e.g. PROD, TEST, DEVB</li>
  <li><strong>Actual Server</strong> — the full server FQDN, e.g. <code>segotl2689.got.volvo.net</code></li>
  <li><strong>Parsed Server</strong> — the short hostname some failure emails use instead
      of the FQDN, e.g. <code>segotl2689</code></li>
</ul>
<p>Both forms are matched (case-insensitive), so a row is classified correctly whether
the source email included the domain suffix or not. Add new servers or edit existing
ones here, then <strong>Save</strong> — this both updates the live lookup immediately
and rewrites <code>operations_center/module/ops_server_mapping.py</code> so it persists
across restarts. If PROD Failures are showing as <code>UNKNOWN</code> environment, check
here first for a missing server.</p>
""",
    },

    # ── 4. FILTERS & OPTIONS ─────────────────────────────────────────────────
    {
        "id":    "filters",
        "title": "🔍 Filters & Options",
        "content": """
<h3>Filtering &amp; Searching</h3>
<p>Use the <strong>Filters</strong> dock (funnel icon) in the left sidebar to
narrow results within any active section:</p>
<ul>
  <li>Filters apply to the currently visible tab (Support, Failures, Incidents, etc.)</li>
  <li>Date Filter supports Quick Select presets (e.g. Last 90 Days) or a custom range</li>
  <li>Environment and Windchill Server dropdowns narrow PROD Failures further</li>
  <li>Click <strong>Apply Filters</strong> to refresh the view, or clear the workspace to reset</li>
</ul>
<p>Filtering runs against whatever was loaded into the browser — if you're not seeing
expected older rows, check Settings → Automation → "Records to collect"; a low limit
can truncate history before a date filter ever gets a chance to run.</p>
<p>KPI-chip filters and rail filters work together. Select Total to clear the tracker-specific,
group, and date filters and restore the complete loaded table.</p>
""",
    },

    # ── 5. RESULTS & OUTPUT ───────────────────────────────────────────────────
    {
        "id":    "results",
        "title": "📊 Results & Output",
        "content": """
<h3>Dashboard Panels</h3>
<h4>KPI Tiles</h4>
<p>The KPI tiles at the top of the dashboard show counts per data source. Click
any tile to jump directly to that section's full table (configurable in
Settings → Dashboard and Settings → Automation → "Trigger automation on KPI click").</p>
<p>The smaller KPI chips inside a tracker are also filters. Their counts are
calculated from the full tracker dataset, not only the currently visible rows.
Selecting a chip opens that exact category even when the section has a default
filter. Selecting <strong>Total</strong> clears the tracker, group, and date filters
so the complete tracker table is shown; clicking the active chip also clears it.</p>

<h4>Support Email Categories and Live Refresh</h4>
<p>The Support Emails view includes a dedicated <strong>Awaiting Caller</strong> KPI/filter alongside
Pending Actions and the other mailbox categories. After <strong>Collect Support Emails</strong> or
<strong>Run Now</strong> completes, the dashboard counts, open table, KPI chips, and detail view are
updated immediately from the newly deduplicated history; a page reload is not required.</p>
<p>Older history rows that predate Outlook received-time capture display their first collection time.
Hover that date to see the legacy-data explanation. Rows with a real Outlook received time always use
that value.</p>

<h4>Mini Cards</h4>
<p>Each mini card shows the most recent items from a live source with a
last-updated timestamp. If a timestamp looks stale, use the Data Sources
dock to collect/refresh that source, or check the per-tracker automation
interval in Settings → Automation.</p>

<h4>Completion Times</h4>
<p>Each tracker footer shows its last successful collection time. The server
stores these timestamps and the page synchronizes them periodically, so runs
from the background scheduler or another browser tab appear without a full
reload. Failed or skipped attempts do not replace the last successful time.</p>

<h4>Section Tables</h4>
<ul>
  <li><strong>Support Emails:</strong> Date Received, Name, Subject, Importance, Category.</li>
  <li><strong>PROD Failures:</strong> Failure Time, Integration, Object Number, Error Message,
      Environment, Windchill Server.</li>
  <li><strong>SNOW Incidents:</strong> Number, Vendor Ticket, Description, Assigned To, Status,
      Priority, Created Date.</li>
  <li><strong>Azure Bugs &amp; Stories:</strong> Number, Type, Description, Assigned To, Status,
      Priority, Created By, Created Date.</li>
  <li><strong>PTC Tracking:</strong> Number, Description, Assigned To, Status, Priority, Created By,
      Created Date.</li>
</ul>
<p>Tables respect rail filters, group mapping, Settings → Filtering rules, and the selected KPI chip.</p>

<h4>Current KPI Chip Configuration</h4>
<ul>
  <li><strong>Support:</strong> Pending Actions, Awaiting Caller, Awaiting AOM, Awaiting Vendor,
      Awaiting L3. The initial table opens on Action Required/Pending Actions.</li>
  <li><strong>PROD Failures:</strong> Total Failed plus PROD, QA, TEST, TESTB, DEVA, and DEVB.</li>
  <li><strong>SNOW:</strong> Total, On Hold, In Progress, Resolved, Closed, and Cancelled.</li>
  <li><strong>Azure:</strong> Total; Bugs/User Stories; New, Active, Approved, On Hold,
      Verification, Resolved, and Closed.</li>
  <li><strong>PTC:</strong> Total, Working, On Hold, Info Received, In Progress, Closed, and Cancelled.</li>
</ul>
<p>Total uses the complete loaded tracker dataset. Category chips show the matching count for their
configured category and filter the current table. Selecting Total clears tracker, group, and date
filters so the full loaded table is restored.</p>

<h4>Alert Indicators</h4>
<p>Items needing immediate attention are highlighted with coloured badges.
Red = critical, amber = warning, grey = informational.</p>
""",
    },

    # ── 6. DOWNLOADS & EXPORT ─────────────────────────────────────────────────
    {
        "id":    "downloads",
        "title": "📥 Downloads & Export",
        "content": """
<h3>Exporting Data</h3>
<p>Operations Center downloads are created from the <strong>Reports</strong> and
<strong>Prepare Digest</strong> panels; there is no separate Downloads panel.</p>

<h4>Report downloads</h4>
<ul>
  <li>Choose <strong>Daily</strong>, <strong>Weekly</strong>, <strong>Summary</strong>, or
      <strong>Date Range Report</strong>.</li>
  <li>Select a date preset or custom From/To range.</li>
  <li>Select any combination of Integration Failures, Support Emails, Incidents, Azure Bugs,
      PTC Cases, Windchill Transactions, WVS Queue, and Worker Stats.</li>
  <li><strong>HTML</strong> opens a preview in a new tab; <strong>Excel</strong> downloads a
      multi-sheet workbook; <strong>PDF</strong> opens the print-ready report flow.</li>
</ul>

<h4>Daily digest output</h4>
<p><strong>Prepare Digest</strong> generates all nine configured HTML digest types, marks which
ones contain threshold alerts, saves them under <code>data/email_digests/</code>, and opens a results
panel where each digest can be viewed and its email subject copied.</p>

<h4>What report exports include</h4>
<p>Reports use their selected date window and tracker checklist; they are not a download of only the
currently visible table rows. Settings → Reports &amp; Alerts controls report identity, recipients,
default date range, alert thresholds, and whether status badges appear.</p>

<h4>Transaction and document tracker exports</h4>
<p>Failed ESI Transactions, Pending ESI Transactions, and ONR Document History are exported from
the Windchill Monitoring module's Reports panel. They are documented there because they are not
currently selectable in the Operations Center report dialog.</p>

<h4>Automation downloads versus browser exports</h4>
<p>A source refresh may download a ServiceNow, Azure/AOM, or PTC file into the configured server-side
working/archive directories. That retained source file is different from a CSV/Excel report you
download through the browser. Administrators configure these locations under
<strong>Admin Preferences → Download &amp; Backup Directories</strong>.</p>
""",
    },

    # ── 7. ACTIVITY LOGS ──────────────────────────────────────────────────────
    {
        "id":    "logs",
        "title": "📋 Activity Logs",
        "content": """
<h3>Activity Logs</h3>
<p>All Operations Center activity is logged to:</p>
<p><code>&lt;project_root&gt;/operations_center/logs/operations_center.log</code></p>
<p>Log files rotate at <strong>5 MB</strong> and keep <strong>7 backups</strong>.
Each entry includes:</p>
<ul>
  <li>Timestamp (YYYY-MM-DD HH:MM:SS)</li>
  <li>Level — INFO, WARNING, or ERROR</li>
  <li>Module name</li>
  <li>Activity description</li>
</ul>
<p>This log now covers: dashboard data loads (row counts per tracker), Outlook
collection runs for Support Emails / PROD Failures (including skipped/unparsable
messages and rows that resolved to an <code>UNKNOWN</code> environment), Excel Power
Query refreshes, Server Mapping saves, preference saves, report/digest generation,
and file uploads — every route that can fail now writes the underlying exception here,
not just to the browser.</p>
<p>Check this log first when the UI shows an error message but you need the full
stack trace, when diagnosing data-loading failures, or unexpected empty dashboards.</p>
""",
    },

    # ── 8. TROUBLESHOOTING ────────────────────────────────────────────────────
    {
        "id":    "troubleshoot",
        "title": "🔧 Troubleshooting",
        "content": """
<h3>Troubleshooting</h3>

<h4>❌ Dashboard shows no data</h4>
<p>Check that the relevant source file/history CSV exists under <code>data/</code>. Use
the Data Sources dock to collect/refresh. Check <code>operations_center.log</code> for
the underlying error — every collection and load path now logs there.</p>

<h4>❌ PROD Failures shows 0 results for an Environment or date filter</h4>
<p>This usually means recent rows resolved to <code>UNKNOWN</code> environment because
the Windchill server in the email wasn't recognized. Open Settings → Server Mapping and
confirm the server is listed under both its full FQDN and short hostname form. Rows
already in history self-heal automatically once the mapping is fixed — no need to
re-collect from Outlook.</p>
<p>If the filter still comes back empty, check Settings → Automation → "Records to
collect" — a high-volume period (e.g. a weekend outage) can produce more rows than the
default 500-row load limit, which truncates older matches out of a "Last 90 Days" search.
Raise the limit and refresh.</p>

<h4>❌ Support Emails / PROD Failures collection fails</h4>
<p>These connect directly to Outlook via COM — Outlook must be installed and signed in
on the machine running the app. Check <code>operations_center.log</code> for the specific
COM error (mailbox/folder not found, Outlook not running, etc.) — it's now logged with
a full stack trace instead of only showing a short message in the UI.</p>

<h4>❌ Excel Power Query refresh is slow, hangs, or conflicts with my Excel session</h4>
<p>This is expected — it opens a full Excel instance via COM and can take 1–5 minutes.
It's <strong>disabled by default</strong> for background automation (Settings → Automation
→ "Enable Excel Power Query background refresh"). Leave it off unless you specifically
need SNOW/Azure/PTC refreshed via the Excel workbook, and use the manual
<strong>Refresh Power Query</strong> button in the Data Sources dock when you do.</p>

<h4>❌ Report is empty or missing a tracker</h4>
<p>Reopen the report dialog and confirm the tracker is selected and its date window contains data.
For older Outlook history, raise Settings → Automation → Records to collect, refresh the dashboard,
and generate the report again.</p>
""",
    },
]


@ops_help_bp.route("/api/help/operations-center")
def ops_help_api():
    return jsonify({
        "module_title": "Operations Center — Help",
        "topics":       _OPS_HELP_TOPICS,
    })
