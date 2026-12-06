# =============================================================================
#  WINDCHILL MONITORING — HELP CONTENT API
#  windchill_monitoring/help/wm_help.py
#
#  Register in app.py:
#      from windchill_monitoring.help.wm_help import wm_help_bp
#      app.register_blueprint(wm_help_bp)
# =============================================================================

from flask import Blueprint, jsonify

wm_help_bp = Blueprint("wm_help", __name__)

_WM_HELP_TOPICS = [
    # ── 1. OVERVIEW ──────────────────────────────────────────────────────────
    {
        "id":    "overview",
        "title": "📋 Overview",
        "content": """
<h3>Windchill Active Operations Monitoring</h3>
<p>The Windchill Monitoring module provides seven scheduled dashboard trackers across two
dashboard views, plus an on-demand Target System Transaction Export workflow:</p>
<ul>
  <li><strong>⚠️ Integration Failures</strong> — failed transaction exports from
      Windchill to downstream systems over the last 7 days</li>
  <li><strong>⚡ WVS Job Queue</strong> — live queue of CAD visualisation (WVS)
      jobs in Ready, Executing, or Failed state</li>
  <li><strong>🖥️ CAD Worker Stats</strong> — publishing performance metrics per
      worker node including failure rates and busy-time</li>
  <li><strong>🔒 Cadadmin Checkout</strong> — CAD documents currently checked out
      by the shared <code>cadadmin</code> account, found by running the
      <code>cadadmin checked out</code> saved search live in Windchill</li>
  <li><strong>📋 Failed ESI Transactions</strong> — failed Change Notice distributions with enriched
      transaction details and failure reasons</li>
  <li><strong>📦 Pending ESI Transactions</strong> — pending Distribution Target records collected and
      enriched in two passes</li>
  <li><strong>📄 ONR Document History</strong> — ONR versions and weekday cache-update gaps</li>
</ul>
<p>Each tracker has its own enablement, interval, pause state, collection range, and completion time
under <strong>Settings → Automation</strong>. <strong>Run Now</strong> runs the enabled trackers;
individual KPI actions can run a single tracker when KPI automation is enabled.</p>
<p><strong>Target System Transaction Export</strong> is a separate on-demand workflow that captures
all matching Windchill transactions for a target, date range, and status into Excel.</p>
<h4>Read-only accounts</h4>
<p>Live scraping (Run Now, Collect Stats, and the per-tracker auto-refresh itself) drives Selenium
against Windchill with stored credentials, so it's restricted to accounts with <strong>Full Control</strong>
on this module. A Viewer without Full Control sees the dashboard update only when an admin's session
last wrote to the shared history CSVs — their Run Now / Collect Stats buttons are disabled with a
tooltip explaining why, rather than silently failing.</p>
""",
    },

    # ── 2. HOW TO USE ─────────────────────────────────────────────────────────
    {
        "id":    "page-2",
        "title": "🧭 Navigation",
        "content": """
<h3>🧭 Navigate Between the Two Monitoring Dashboards</h3>
<p>The dashboard carousel separates the primary operational trackers from transaction and document
monitoring while keeping all tracker tables in the same module.</p>
<ol>
  <li>Return to <strong>Dashboard</strong> if a tracker detail table is open.</li>
  <li>Select the <strong>right carousel arrow</strong> beside the KPI cards, or the second navigation
      dot below them, to view 📋 Failed ESI Transactions, 📦 Pending ESI Transactions, and
      📄 ONR Document History.</li>
  <li>Select the <strong>left carousel arrow</strong>, or the first navigation dot, to return to
      Integration Failures, WVS Queue, CAD Worker Statistics, and Cadadmin Checkout.</li>
</ol>
<p>The tracker buttons above the dashboard change with the selected dashboard, so the visible
buttons always match the KPI cards currently displayed. Opening a tracker table and selecting its
<strong>Dashboard</strong> button returns you to the dashboard group from which it was opened.</p>
""",
    },

    {
        "id":    "how-to-use",
        "title": "🚀 How to Use",
        "content": """
<h3>Using All Eight Monitoring Workflows</h3>
<p>Launch <strong>Edge Debug</strong>, sign in to Windchill, and use <strong>Run Now</strong> for
enabled automated trackers. <strong>Refresh Data</strong> only reloads saved history. Live collection
requires Full Control; viewers can inspect the latest shared results.</p>

<h4>Primary dashboard</h4>
<ol>
  <li><strong>Integration Failures</strong> — collects failed Windchill transaction exports. Open its
      table from the tile or toolbar, then use Total, 7/30/90-day, or target-system chips.</li>
  <li><strong>WVS Job Queue</strong> — collects Ready, Executing, Failed, and Successful publishing jobs.
      Its table chips filter by job state.</li>
  <li><strong>CAD Worker Statistics</strong> — open WVS Monitor → Actions → Job Statistics → Display
      Summary Statistics, wait for the totals, then select <strong>Collect Stats</strong>. Queue chips
      filter the worker table.</li>
  <li><strong>Cadadmin Checkout</strong> — runs the saved <code>cadadmin checked out</code> search,
      reads the exported XLSX where possible, and falls back to the visible grid. The temporary source
      XLSX is removed after history is updated.</li>
</ol>

<h4>Transaction and document dashboard</h4>
<ol start="5">
  <li><strong>📋 Failed ESI Transactions</strong> — failed Change Notice distributions with DCN/part,
      target, status, date, and failure reason. Use All, 1 Day, 7 Days, or 30 Days chips.</li>
  <li><strong>📦 Pending ESI Transactions</strong> — pending Distribution Target records gathered in a
      fast first pass and enriched in a second pass. It uses the same table-range chips.</li>
  <li><strong>📄 ONR Document History</strong> — document version history and weekday cache-update gaps.
      Its chips show All Rows plus dynamically generated missed-workday groups.</li>
</ol>
<p>Use the carousel arrows or navigation dots to reach this dashboard; the separate
<strong>🧭 Navigation</strong> topic provides the exact steps. Its filter panel narrows
📋 Failed and 📦 Pending ESI rows by created date and Distribution Target without running automation.</p>

<h4>Target-specific transaction workflow</h4>
<ol start="8">
  <li><strong>Target System Transaction Export</strong> — open <strong>Target Export</strong>, enter a
      target system, From/To dates, and optional status, then select <strong>Run &amp; Export to Excel</strong>.
      This is an on-demand full-grid collection workflow rather than a dashboard KPI tracker.</li>
</ol>

<h4>Scheduling and exports</h4>
<p>Settings → Automation controls tracker enablement, interval, pause/resume, collection ranges, and
KPI-click behavior. Completion times are server-owned and synchronize across browser tabs. Use the
Reports panel to export each of the seven dashboard tracker tables as timestamped CSV files; Target
System Transaction Export produces XLSX and also updates its separate history workbook.</p>
""",
    },

    # ── 3. SETTINGS (AUTOMATION / FILTERING / DASHBOARD) ─────────────────────
    {
        "id":    "settings",
        "title": "⚙️ Settings",
        "content": """
<h3>Settings (gear icon in the rail)</h3>
<p>Automation, Tracker Timings, and Filtering are admin-only because they configure live collection.
Dashboard preferences are available to all users, including read-only accounts.</p>

<h4>🤖 Automation</h4>
<ul>
  <li><strong>Automation Enabled (all trackers)</strong> — master switch. Off stops every tracker's
      auto-refresh regardless of its own settings; live Run Now / Collect Stats still work manually.</li>
  <li><strong>Trackers</strong> — one row per scheduled tracker: Transaction List, WVS Queue, Worker
      Nodes, Cadadmin Checkout, 📋 Failed ESI Transactions, 📦 Pending ESI Transactions, and
      📄 ONR Document History. Each has its own <strong>enabled</strong> checkbox and refresh <strong>interval in
      minutes</strong>. A tracker can also be <strong>paused</strong> for 30 min / 1 hour / 4 hours
      without disabling it outright — a countdown shows until it auto-resumes, or click
      <strong>Resume</strong> to end the pause early.</li>
  <li><strong>KPI Tile Behavior</strong> — whether clicking a dashboard KPI tile (a) jumps to that
      tracker's full table and/or (b) triggers an immediate live run of that tracker. Either or both can
      be turned off if clicks should just navigate without kicking off automation.</li>
</ul>

<h4>⏱ Tracker Timings (Admin Only)</h4>
<p>Configures scraper timeouts and step waits for the Windchill collectors. The same wait values drive
the Edge countdown banner. Short values can end a slow Windchill step prematurely; long values increase
the time needed to surface a failed run.</p>

<h4>🔎 Filtering</h4>
<p>Per-tracker output filters — narrow what shows in a tracker's table without touching the underlying
history data. Each filter row picks a tracker, a field name, an operator (<code>contains</code> /
<code>does not contain</code> / <code>equals</code> / <code>does not equal</code>), and a value. Add as
many rows as needed; they apply every time that tracker's data is loaded or refreshed, live and from
CSV alike.</p>

<h4>🧩 Dashboard</h4>
<p>Controls visibility for all seven KPI tiles and configures each tracker's KPI and mini-card data
range. Automatic mode follows the tracker range; manual mode accepts separate day counts, with
<strong>0</strong> meaning all available data. Closing a tile with <strong>✕</strong> hides it until it is
restored here. Dashboard preferences remain available to read-only accounts.</p>
""",
    },

    # ── 4. RESULTS & OUTPUT ───────────────────────────────────────────────────
    {
        "id":    "results",
        "title": "📊 Results & Output",
        "content": """
<h3>Dashboard Panels</h3>

<h4>⚠️ Integration Failures</h4>
<p>Columns: Transaction ID, Timestamp, Target, Action, Status, Object, State, Attempts, and Notes.</p>

<h4>⚡ WVS Job Queue</h4>
<p>Columns: row number, Queue, Job ID, Status, Number, Name, Version, Context, and User.</p>

<h4>🖥️ CAD Worker Stats</h4>
<p>Columns: Worker, Total, Failed, Success, % Failed, % Success, and Busy Time.</p>

<h4>🔒 Cadadmin Checkout</h4>
<p>Table of CAD documents checked out by <code>cadadmin</code>, with columns:
Number, Name, Version, Type, State, Checked Out By, Checkout Date, and
Location. Each row's data comes from the XLSX export whenever possible (it's
the only reliable source for Number and Version); the on-screen grid is used
only as a fallback if the export fails, and the same row shape is returned
either way.</p>

<h4>📋 Failed ESI Transactions</h4>
<p>Columns: DCN Number, Part Number, Name, State, Description, Distribution Target, Status,
Start Date, and Reason for Failure. DCN and part numbers open through the Windchill lookup flow.</p>

<h4>📦 Pending ESI Transactions</h4>
<p>Columns: DCN Number, Part Number, Name, State, Description, Action Taken, Distribution Target,
Status, Start Date, and Reason. DCN and part numbers are also clickable Windchill lookups.</p>

<h4>📄 ONR Document History</h4>
<p>Columns: Version, State, File Name, Size, Comments, Modified By, Last Modified, and Missed
Workdays. The dashboard card highlights weekday gaps between cache updates.</p>

<h4>Target System Transaction Export</h4>
<p>This workflow returns a filtered Excel report rather than a dashboard table. The result contains
all transactions captured from the Windchill grid for the selected target, date range, and status,
and the same rows are merged into the separate transaction-export history workbook.</p>

<h4>Alert Thresholds</h4>
<ul>
  <li><strong>Worker failure rate &gt; 40%</strong> — warning badge + modal alert</li>
  <li><strong>WVS Ready queue &gt; 750 jobs and growing</strong> — raised after
      3 consecutive refreshes with increasing Ready count</li>
  <li><strong>Executing jobs stuck</strong> — same job in Executing state across
      3+ refreshes triggers an alert</li>
</ul>
<p>Click <strong>Acknowledge</strong> in the alert modal to dismiss. Alerts
re-trigger on the next refresh if the condition persists.</p>

<h4>Using KPI Chips as Table Filters</h4>
<ul>
  <li><strong>Integration Failures:</strong> Total clears both date and target filters; 7, 30, and
      90 Days set the table period; dynamically generated target chips narrow that period by target.</li>
  <li><strong>WVS Queue:</strong> Total, Ready, Executing, Failed, and Successful filter by status.
      Ready/Executing totals come from Windchill's full grid counters; harvested table rows may be fewer.</li>
  <li><strong>CAD Workers:</strong> Workers shows all rows; the remaining chips are dynamically grouped
      by queue, such as HUGEASM, ATB, CATIA, CREO, or OFFICE.</li>
  <li><strong>Cadadmin Checkout:</strong> Checked Out displays the current total and represents all rows.</li>
  <li><strong>📋 Failed and 📦 Pending ESI:</strong> All, 1 Day, 7 Days, and 30 Days filter each table by
      Start Date after the shared created-date and Distribution Target filters are applied.</li>
  <li><strong>ONR History:</strong> All Rows clears the table filter; dynamic “N Days Missed” chips show
      only versions associated with that exact weekday cache-gap length.</li>
</ul>
<p>For category/state/queue chips, select an active chip again or select the total/all chip to restore
the complete loaded table. Chip counts describe their loaded dataset and do not trigger collection.</p>

<h4>Windchill Links and Dates</h4>
<p>Transaction and object identifiers, including DCN and part numbers on the
ESI views, can be clicked to open the item through the shared Windchill lookup
flow. Cadadmin checkout cards preserve the source wall-clock time and timezone
label instead of silently converting it.</p>

<h4>Closing / restoring a KPI tile</h4>
<p>Each KPI tile has its own <strong>✕</strong> to remove it from the dashboard — useful if a tile
isn't relevant to you. Bring it back any time from <strong>⚙ Settings → Dashboard</strong> (see the
Settings topic). This is a per-account preference, available even to read-only accounts.</p>
""",
    },

    # ── 5. DOWNLOADS & EXPORT ─────────────────────────────────────────────────
    {
        "id":    "downloads",
        "title": "📥 Downloads & Export",
        "content": """
<h3>Exporting Reports</h3>
<p>Switch to the <strong>Reports</strong> dock (📊 icon) in the left sidebar:</p>
<ul>
  <li><strong>📥 Export Failures</strong> — downloads the full integration failure
      log as a CSV file</li>
  <li><strong>📥 Export WVS Queue</strong> — downloads the current job queue
      snapshot as CSV</li>
  <li><strong>📥 Export Workers</strong> — downloads CAD worker performance data
      as CSV</li>
  <li><strong>📥 Export Cadadmin Checkout</strong> — downloads the current
      cadadmin checkout snapshot as CSV</li>
  <li><strong>📥 Export Failed ESI Transactions</strong> — downloads the failed
      Change Notice distribution transactions currently shown in the table as CSV</li>
  <li><strong>📥 Export Pending ESI Transactions</strong> — downloads the pending
      Distribution Target transaction rows currently shown in the table as CSV</li>
  <li><strong>📥 Export ONR Document History</strong> — downloads the ONR version
      history and cache-update information currently shown in the table as CSV</li>
</ul>
<p>Open the <strong>Reports</strong> panel and choose the export that matches the tracker.
Each export uses that tracker's current table, including the active ESI &amp; ONR filters where
applicable. Files are saved to your browser's default download folder with a timestamped filename.</p>
<p><strong>Note:</strong> the Cadadmin Checkout tracker also downloads its own
temporary XLSX file directly from Windchill during each scrape (separate from
the exports above). That file is parsed and deleted automatically once its
rows are folded into history — it will not accumulate in your Downloads
folder run after run.</p>
""",
    },

    # ── 5b. TARGET SYSTEM EXPORT ──────────────────────────────────────────────
    {
        "id":    "target-export",
        "title": "📤 Target Export",
        "content": """
<h3>Target System Transaction Export</h3>
<p>A one-off report, separate from the dashboard's Integration Failures tracker. Switch to the
<strong>📤 Target Export</strong> tab, then fill in:</p>
<ul>
  <li><strong>Target System</strong> — free text (e.g. <code>GLOPPS</code>, <code>SPIS</code>,
      <code>RAPID</code>). Typed straight into the Filter Transaction popup's own Target System
      field, so Windchill narrows the grid itself; results are then re-checked case-insensitively
      as a substring against each transaction's Target column (so <code>GLOPPS</code> also matches
      <code>GLOPPS -&gt; WINDCHILL</code>) as a safety net.</li>
  <li><strong>From Date</strong> / <strong>To Date</strong> — the exact date range to filter the
      Transaction List by (defaults to the last 7 days).</li>
  <li><strong>Status</strong> — <code>All</code> (default), <code>Success</code>, or
      <code>Failed</code>. Selects whichever option in the popup's own Status dropdown contains
      the chosen word, same as Target System — leave it on <code>All</code> to get every status.</li>
</ul>
<p>Click <strong>📊 Run &amp; Export to Excel</strong>. This drives the same Filter Transaction
popup as the dashboard's Failures tracker, but fills in Target System (and Status, if not left on
<code>All</code>). Because a target-system match can run into the hundreds of objects — far more
than a typical Failures result — it then walks the whole result grid in small scroll steps,
expanding a handful of rows at a time (clicking every expand icon on a 400-row grid in one burst
silently drops most of them — Windchill can't keep up), and capturing every transaction along the
way. This is deliberately slower than the Failures tracker and can take several minutes on a wide
date range or a common target system — let it run.</p>
<p>The matched rows download to you as an <code>.xlsx</code> file, and are also merged (by
Transaction ID) into a separate rolling history workbook,
<code>data/history/transaction_export_history.xlsx</code> — distinct from
<code>transactions_history.csv</code>, which only the Failures tracker writes to.</p>
<p>Requires <strong>Full Control</strong> on this module, same as Run Now / Collect Stats — it
drives the same live Selenium session against Windchill.</p>
""",
    },

    # ── 6. ACTIVITY LOGS ──────────────────────────────────────────────────────
    {
        "id":    "logs",
        "title": "📋 Activity Logs",
        "content": """
<h3>Activity Logs</h3>
<p>All Windchill monitoring activity is logged to:</p>
<p><code>&lt;project_root&gt;/windchill_monitoring/logs/windchill_monitoring.log</code></p>
<p>Log files rotate at <strong>5 MB</strong> and keep <strong>7 backups</strong>.
Each entry includes:</p>
<ul>
  <li>Timestamp (YYYY-MM-DD HH:MM:SS)</li>
  <li>Level — INFO, WARNING, or ERROR</li>
  <li>Module name</li>
  <li>Activity description and any exception detail</li>
</ul>
<p>Use these logs to diagnose Edge connection failures, scraping errors, or
unexpected empty panels after a Run Now.</p>
<p>Cadadmin Checkout logs its own detailed step-by-step trace under the
<code>[CadadminCheckout]</code> prefix, including which data source produced
the result — look for a line reading
<code>DATA SOURCE: downloaded Excel file ...</code> or
<code>DATA SOURCE: on-screen UI grid ...</code> to confirm which path ran.
It also saves a screenshot and full page HTML to
<code>data/debug/cadadmin_search_result_&lt;timestamp&gt;.png/.html</code>
after every run, useful for diagnosing unexpected result counts.</p>
""",
    },

    # ── 7. TROUBLESHOOTING ────────────────────────────────────────────────────
    {
        "id":    "troubleshoot",
        "title": "🔧 Troubleshooting",
        "content": """
<h3>Troubleshooting</h3>

<h4>❌ Panels show no data after Run Now</h4>
<p>Check that Edge is still open in debug mode and that you are logged into
Windchill. Check <code>windchill_monitoring.log</code> for connection errors
(e.g. "Could not connect to port 9222").</p>

<h4>❌ Launch Edge Debug does nothing</h4>
<p>Edge must be installed and accessible via the default Windows path. If Edge
was installed in a non-standard location, update the path in the configuration.</p>

<h4>❌ Worker Stats panel is empty</h4>
<p>Worker statistics require a manual step in Windchill's WVS Monitor page
(see How to Use, Step 3). The panel will remain empty until <strong>Collect
Stats</strong> is clicked after the stats popup has loaded.</p>

<h4>❌ Stuck jobs alert keeps appearing</h4>
<p>A job in Executing state for more than 3 refresh cycles triggers the alert.
Investigate the stuck job in Windchill's WVS Job Queue UI and cancel or requeue
it if necessary.</p>

<h4>❌ Auto-refresh stopped</h4>
<p>Check <strong>⚙ Settings → Automation</strong>: a tracker may be paused, disabled, not yet due,
or the master "Automation Enabled" switch may be off. The recurring scheduler runs on the server and
does not require this dashboard tab to stay open, but live scraping still requires the configured Edge
debug session to be reachable and signed in. A failed run retains the previous successful completion
time; inspect the activity log for the current failure.</p>

<h4>❌ Run Now / Collect Stats buttons are greyed out</h4>
<p>You're on a read-only account (no Full Control on this module). Live automation is restricted to
Full Control because it drives Selenium against Windchill with stored credentials — ask an admin to run
it, or to grant Full Control if you need to trigger it yourself. You'll still see whatever data an
admin's last automation run wrote to the shared history CSVs.</p>

<h4>❌ Cadadmin Checkout shows the wrong objects (e.g. workspace names instead
of CAD parts)</h4>
<p>This was caused by a historical scoping bug where the scraper matched a
homepage portlet instead of the real search results panel — fixed by
anchoring on Windchill's <code>#searchResultTableDiv</code> container. If it
recurs, check the <code>[CadadminCheckout]</code> log lines for the
<code>DATA SOURCE:</code> line and the saved debug screenshot/HTML in
<code>data/debug/</code> to see exactly what the scraper found.</p>

<h4>❌ Target Export is slow / taking several minutes</h4>
<p>Expected for a large match. Unlike the Failures tracker, Target Export doesn't just read whatever
happens to be on screen — it deliberately expands the result grid a small batch of rows at a time
(clicking every expand icon on a large grid in one burst makes Windchill silently drop most of the
clicks), so a target system with hundreds of matching objects can take a few minutes. Check
<code>windchill_monitoring.log</code> for <code>[Export] Round N: ...</code> lines — as long as the
captured count keeps climbing, it's working; let it finish.</p>

<h4>❌ Target Export says "0 rows captured" even though Grid count is &gt; 0</h4>
<p>The popup applied the filter (Grid count reflects Windchill's own match), but nothing was
successfully expanded/read afterward — usually a sign the live Windchill session hiccupped mid-run
(a stale popup, a lost frame context) rather than a bad Target System value. Re-run it; if it
persists, check <code>windchill_monitoring.log</code> for <code>[Export]</code> lines around the
failure.</p>
""",
    },
]


@wm_help_bp.route("/api/help/windchill-monitoring")
def wm_help_api():
    return jsonify({
        "module_title": "Windchill Monitoring — Help",
        "topics":       _WM_HELP_TOPICS,
    })
