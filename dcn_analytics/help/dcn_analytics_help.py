# =============================================================================
#  DCN ANALYTICS — HELP CONTENT API
#  dcn_analytics/help/dcn_analytics_help.py
#
#  Register in app.py:
#      from dcn_analytics.help.dcn_analytics_help import dcn_help_bp
#      app.register_blueprint(dcn_help_bp)
# =============================================================================

from flask import Blueprint, jsonify

dcn_help_bp = Blueprint("dcn_analytics_help", __name__)

_TOPICS = [
    # ── 1. OVERVIEW ──────────────────────────────────────────────────────────
    {
        "id":    "overview",
        "title": "📋 Overview",
        "content": """
<h3>DCN Analytics Dashboard</h3>
<p>The DCN Analytics Dashboard provides an interactive visibility matrix tracking
sequence anomalies, gaps, and skipped numbers within your master data logs.</p>
<h4>Core visualizations</h4>
<ul>
  <li><strong>Monthly Trend Chart</strong> — historical breakdown of sequence gaps,
      toggleable between Bar, Line, and Yearly Pie chart aggregations.</li>
  <li><strong>Daily Skipped Summary</strong> — date-level detail with the skipped
      sequence count and the affected DCN numbers.</li>
  <li><strong>Monthly Pivot Summary</strong> — operations matrix organizing actual
      skipped frequencies by month and calendar year with live summary math.</li>
</ul>
<h4>Key capabilities</h4>
<ul>
  <li>Filter by date range, year, or quick select (last 7 / 30 / 90 days)</li>
  <li>Upload updated Excel datasets to refresh the dashboard</li>
  <li>Export styled Excel reports with embedded pivot tables and charts</li>
  <li>Automated saved-search collection from Windchill keeps the dataset current
      without manual exports — see the <strong>Automation</strong> topic</li>
</ul>
""",
    },

    # ── 2. HOW TO USE ─────────────────────────────────────────────────────────
    {
        "id":    "how-to-use",
        "title": "🚀 How to Use",
        "content": """
<h3>Step-by-Step Guide</h3>

<h4>Step 1 — Load data</h4>
<p>The dashboard loads automatically from the automation-maintained history
workbook (<code>data/history/dcn_analytics_history.xlsx</code>) if it exists;
otherwise it falls back to the manually uploaded
<code>data/DCN-analytics.xlsx</code>. If no data is shown, either run the
automation (see the <strong>Automation</strong> topic) or upload a file
(see Step 4).</p>

<h4>Step 2 — Apply filters</h4>
<p>Use the <strong>Filters</strong> dock on the left to narrow the date range
or select specific years. Click <strong>Apply Filters</strong> to refresh the
charts and pivot table.</p>

<h4>Step 3 — Read the charts</h4>
<p>The <strong>Monthly Trend Chart</strong> shows how many DCN sequence gaps
occurred each month. Toggle between Bar, Line, and Pie views using the chart
type buttons.</p>

<h4>Step 4 — Upload new data</h4>
<p>Click <strong>Upload Latest Excel</strong> to replace <code>data/DCN-analytics.xlsx</code>
with a newer export. The dashboard refreshes automatically after upload.</p>

<h4>Step 5 — Export report</h4>
<p>Open the <strong>Downloads</strong> dock and choose the full dashboard, monthly
pivot, or daily summary workbook.</p>
""",
    },

    # ── 3. FILTERS & OPTIONS ─────────────────────────────────────────────────
    {
        "id":    "filters",
        "title": "🔍 Filters & Options",
        "content": """
<h3>Filtering Options</h3>
<p>Open the Filters dock (funnel icon) to isolate metric subsets without modifying
the master dataset.</p>
<h4>Filter modes</h4>
<ul>
  <li><strong>Date Range</strong> — filters sequence anomalies strictly between a
      custom Start and End calendar boundary.</li>
  <li><strong>By Year</strong> — filters using checkboxes for each available year
      (2023–2026).</li>
  <li><strong>Quick Select</strong> — generates relative windows tracking backward
      from the newest master entry date (Last 7, 30, or 90 days).</li>
</ul>
<h4>Chart type</h4>
<p>Use the chart type toggle above the trend chart to switch between:</p>
<ul>
  <li><strong>Bar</strong> — monthly gap counts as bars (default)</li>
  <li><strong>Line</strong> — trend line across months</li>
  <li><strong>Pie</strong> — yearly proportions as a pie chart</li>
</ul>
""",
    },

    # ── 4. RESULTS & OUTPUT ───────────────────────────────────────────────────
    {
        "id":    "results",
        "title": "📊 Results & Output",
        "content": """
<h3>Dashboard Panels</h3>

<h4>Monthly Trend Chart</h4>
<p>Displays the count of DCN sequence gaps for each month in the selected date
range. Hover over bars/points to see the exact count and month label.</p>

<h4>Monthly Pivot Summary</h4>
<p>An operations matrix showing actual skipped DCN frequencies organised by month
(rows) and year (columns). Row and column totals are calculated automatically.</p>
<ul>
  <li>Grand total row shows the yearly sum</li>
  <li>Cells with 0 gaps are shown as empty for clarity</li>
</ul>

<h4>KPI strip</h4>
<p>Open the <strong>KPI Summary</strong> dock to see the total skipped count,
current-month count, the latest missing DCN numbers, and the latest detected gap
date. The toolbar's <strong>Data refreshed</strong> value is separate: it reports
the most recent successful automation run or manual upload.</p>
""",
    },

    # ── 5. DOWNLOADS & EXPORT ─────────────────────────────────────────────────
    {
        "id":    "downloads",
        "title": "📥 Downloads & Export",
        "content": """
<h3>Exporting Data</h3>
<p>Open the <strong>Downloads</strong> dock to access export options:</p>
<ul>
  <li><strong>Full Excel Dashboard</strong> — a styled master spreadsheet built
      with Calibri font, zero gridlines, frozen header panels, hidden unused columns,
      an interactive pivot table, and a live embedded chart object.</li>
  <li><strong>Monthly Missing DCNs</strong> — an Excel workbook containing the
      monthly pivot summary.</li>
  <li><strong>Daily Missing Summary</strong> — an Excel workbook containing the
      date-level skipped sequence detail.</li>
</ul>
""",
    },

    # ── 6. AUTOMATION ────────────────────────────────────────────────────────
    {
        "id":    "automation",
        "title": "🤖 Automation",
        "content": """
<h3>Saved-Search Automation</h3>
<p>DCN Analytics can pull DCN (Design Change Notice) records directly from
Windchill instead of relying on manual Excel exports, using the same
Navigator → saved search → Export List to XLSX click-path as the Windchill
Monitoring module's cadadmin checkout scraper.</p>

<h4>The 3 saved searches</h4>
<ul>
  <li><strong>DCN_Yesterday</strong> — scheduled automatically, every
      weekday at a configurable trigger hour (defaults to
      <strong>4:00 PM IST</strong>).</li>
  <li><strong>DCN_25Aug2023-30Sep2027</strong> — a full-range backfill search,
      scheduled automatically once a month on a configurable trigger day
      (defaults to day <strong>1</strong>), at a configurable trigger hour
      (defaults to <strong>4:00 PM IST</strong>). If the app is offline at the
      scheduled time, the job runs on the first scheduler tick after the app
      is available again.</li>
  <li><strong>DCN_Today</strong> — <strong>on-demand only</strong>, never
      scheduled. Trigger it with the <strong>▶ Run DCN_Today</strong> toolbar
      button or from the Automation settings tab.</li>
</ul>

<h4>How runs are merged</h4>
<p>Every run exports the saved search to XLSX, deletes the download from your
Downloads folder once parsed, and merges the rows into
<code>data/history/dcn_analytics_history.xlsx</code>, keyed by DCN
<strong>Number</strong>. The file is rewritten clean on every run — no
duplicate rows accumulate, even when DCN_Yesterday and DCN_Today overlap.</p>

<h4>Where it runs</h4>
<p>Scheduling happens <strong>server-side</strong> inside the Flask process
(not in your browser tab), so the 4 PM triggers fire even if nobody has the
dashboard open. The automation reuses the shared Edge debug session on port
9222 (same profile as Windchill Monitoring) and auto-launches it if it isn't
already running.</p>

<h4>Settings</h4>
<p>Open <strong>Settings &amp; Preferences → Automation</strong> (gear icon
in the module rail) to see each job's schedule and last-run date, toggle a
job on/off, <strong>edit its trigger hour</strong> (and, for the full-range
job, its trigger day of month), manually re-run any job, or launch the Edge
debug session. Edits save immediately and are picked up on the scheduler's
next 60-second tick — no server restart needed.</p>
""",
    },

    # ── 7. ACTIVITY LOGS ──────────────────────────────────────────────────────
    {
        "id":    "logs",
        "title": "📋 Activity Logs",
        "content": """
<h3>Activity Logs</h3>
<p>All DCN Analytics activity is logged to:</p>
<p><code>&lt;project_root&gt;/dcn_analytics/logs/dcn_analytics.log</code></p>
<p>Logs rotate at <strong>5 MB</strong> and keep <strong>7 backups</strong>.</p>
<h4>What is logged</h4>
<ul>
  <li>Page loads and filter requests with parameters</li>
  <li>Data file uploads and validation results</li>
  <li>Chart rendering and pivot table generation</li>
  <li>Export requests and file sizes</li>
  <li>Automation runs — saved-search job start/finish, XLSX export and
      download-cleanup steps, history merge counts (new vs. total rows),
      and every scheduler tick that triggers a job (including the matched
      trigger hour/day that fired it)</li>
  <li>Errors with full tracebacks</li>
</ul>
""",
    },

    # ── 8. TROUBLESHOOTING ────────────────────────────────────────────────────
    {
        "id":    "troubleshoot",
        "title": "🔧 Troubleshooting",
        "content": """
<h3>Troubleshooting</h3>

<h4>❌ Dashboard shows no data</h4>
<p>Ensure <code>data/DCN-analytics.xlsx</code> exists and contains the expected
columns. Upload the latest file using the <strong>Upload Latest Excel</strong>
button in the toolbar.</p>

<h4>❌ Chart does not update after filter change</h4>
<p>Click <strong>Apply Filters</strong> in the dock after changing filter values.
The dashboard does not auto-refresh on dropdown change.</p>

<h4>❌ Uploaded file rejected</h4>
<p>The file must be a valid <code>.xlsx</code> workbook. Ensure the required
date and gap count columns are present. Check <code>dcn_analytics.log</code>
for the specific column validation error.</p>

<h4>❌ Pivot table shows incorrect totals</h4>
<p>Totals are computed dynamically from the filtered data. If a filter is active,
totals reflect the filtered subset, not the full dataset. Clear filters to see
overall totals.</p>

<h4>❌ Excel export is empty</h4>
<p>Confirm that data is visible in the dashboard before exporting. If the date
filter excludes all rows, the export will be empty. Expand the date range and
retry.</p>

<h4>❌ "Run DCN_Today" / automation job fails</h4>
<p>Check <code>dcn_analytics.log</code> for the exact failure step. Common
causes: the Edge debug session isn't running (click <strong>Launch Edge
Debug</strong> in the Automation settings tab and log in to Windchill first),
the saved search name doesn't match exactly what's under Saved Searches →
Created by Me, or the search legitimately returned 0 results.</p>

<h4>❌ Scheduled job (DCN_Yesterday / DCN_25Aug2023-30Sep2027) didn't run</h4>
<p>Confirm <strong>Automation Enabled</strong> and the specific job's toggle
are both on in Settings → Automation, and check the trigger hour (and, for
the full-range job, the trigger day) configured there — these are editable
per job. Scheduling runs server-side against IST time, so it requires the
Flask app process to run. If it is offline at the configured time, the missed
job runs immediately when the process is available again. The browser does
not need to be open.</p>
""",
    },
]


@dcn_help_bp.route("/api/help/dcn-analytics")
def get_dcn_analytics_help():
    return jsonify({
        "module_title": "DCN Analytics Help",
        "topics": _TOPICS,
    })
