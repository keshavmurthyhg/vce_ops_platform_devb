# =============================================================================
#  BULK REPORT GENERATOR — HELP CONTENT API
#  bulk/help/bulk_help.py
#
#  Register in app.py:
#      from bulk.help.bulk_help import bulk_help_bp
#      app.register_blueprint(bulk_help_bp)
# =============================================================================

from flask import Blueprint, jsonify

bulk_help_bp = Blueprint("bulk_help", __name__)

_BULK_HELP_TOPICS = [
    # ── 1. OVERVIEW ──────────────────────────────────────────────────────────
    {
        "id":    "overview",
        "title": "📋 Overview",
        "content": """
<h3>Bulk Report Generator</h3>
<p>The Bulk Report Generator creates RCA documents for multiple ServiceNow incidents
in a single batch operation. It uses the same intelligent RCA classification engine
as the single-incident Report module.</p>
<h4>Key capabilities</h4>
<ul>
  <li>Process any number of incident numbers in one batch</li>
  <li>Output formats: PDF, Word, or Both — all packaged into a single ZIP</li>
  <li>Filter by priority, date range, or year before generating</li>
  <li>Tracks success/failure per incident in a live results table</li>
  <li>Download a CSV of failed incidents for easy re-submission</li>
</ul>
""",
    },

    # ── 2. HOW TO USE ─────────────────────────────────────────────────────────
    {
        "id":    "how-to-use",
        "title": "🚀 How to Use",
        "content": """
<h3>Step-by-Step Guide</h3>

<h4>Step 1 — Enter incident numbers</h4>
<p>Type one or more incident numbers into the <strong>Bulk Input</strong> text area,
separated by commas:</p>
<p><code>INC109720389, INC109720400, INC109720512</code></p>
<p>The system looks each number up in <code>data/Snow.xlsx</code> and generates
an RCA document for it.</p>

<h4>Step 2 — Select output format</h4>
<p>Open the <strong>⚡ Output Type</strong> dock and choose:</p>
<ul>
  <li><strong>PDF</strong> — one PDF per incident</li>
  <li><strong>Word</strong> — one <code>.docx</code> per incident</li>
  <li><strong>Both</strong> — PDF and Word for every incident</li>
</ul>

<h4>Step 3 — Apply filters (optional)</h4>
<p>Open the <strong>Filters</strong> dock (funnel icon) to restrict which incidents
are processed by priority, date range, or year.</p>

<h4>Step 4 — Generate</h4>
<p>Click <strong>Generate Reports</strong>. The Results table populates in real time
showing Success / Failed status per incident.</p>

<h4>Step 5 — Download</h4>
<p>Click <strong>⬇ Download ZIP</strong> in the Downloads dock once generation
completes. All documents are bundled into a single archive.</p>
""",
    },

    # ── 3. FILTERS & OPTIONS ─────────────────────────────────────────────────
    {
        "id":    "filters",
        "title": "🔍 Filters & Options",
        "content": """
<h3>Filters & Options</h3>
<p>Open the <strong>Filters</strong> dock (funnel icon) to narrow which incidents
from your input list are processed:</p>
<ul>
  <li><strong>Priority</strong> — process only incidents of a specific priority level
      (P1 / P2 / P3 / P4 / P5).</li>
  <li><strong>Date Range</strong> — use a preset (1 Week, 1 Month, etc.) or pick
      custom From / To dates.</li>
  <li><strong>Year</strong> — filter by incident creation year.</li>
</ul>
<p>Filters apply when you click <strong>Generate Reports</strong>. Incidents that
fall outside the filter range are skipped and do not appear in the results table.</p>
""",
    },

    # ── 4. RESULTS & OUTPUT ───────────────────────────────────────────────────
    {
        "id":    "results",
        "title": "📊 Results & Output",
        "content": """
<h3>Results Table</h3>
<p>The <strong>Bulk Results</strong> table shows the outcome for each incident after
generation:</p>
<ul>
  <li><strong>All</strong> — every processed incident</li>
  <li><strong>Successful</strong> — incidents where documents were generated without errors</li>
  <li><strong>Failed</strong> — incidents that could not be processed (not found in data,
      data errors, etc.)</li>
</ul>
<p>Click <strong>Resend Failed Jobs</strong> to retry all failed incidents automatically.</p>
<h4>Output columns</h4>
<ul>
  <li><strong>Incident</strong> — INC number</li>
  <li><strong>Output Type</strong> — PDF / Word / Both as selected</li>
  <li><strong>Status</strong> — ✓ Success or ✗ Failed with reason</li>
  <li><strong>Generated At</strong> — timestamp of generation</li>
</ul>
""",
    },

    # ── 5. DOWNLOADS & EXPORT ─────────────────────────────────────────────────
    {
        "id":    "downloads",
        "title": "📥 Downloads & Export",
        "content": """
<h3>Downloads</h3>
<p>After generation completes, open the <strong>Downloads</strong> dock (⬇ icon):</p>
<ul>
  <li><strong>⬇ Download ZIP</strong> — downloads all generated documents in a single
      ZIP archive. One file per incident (or two if Both is selected).</li>
  <li><strong>⚠ Failed Report</strong> — downloads a CSV listing all incident numbers
      that failed, for re-submission or manual handling.</li>
</ul>
<h4>ZIP naming</h4>
<p><code>bulk_reports_DDMonYYYY_HHMMIST.zip</code>, for example
<code>bulk_reports_09Nov2026_1425IST.zip</code>.</p>
""",
    },

    # ── 6. ACTIVITY LOGS ──────────────────────────────────────────────────────
    {
        "id":    "logs",
        "title": "📋 Activity Logs",
        "content": """
<h3>Activity Logs</h3>
<p>All bulk generation activity is logged to:</p>
<p><code>&lt;project_root&gt;/bulk/logs/bulk.log</code></p>
<p>Log files rotate at <strong>5 MB</strong> and keep <strong>7 backups</strong>.</p>
<h4>What is logged</h4>
<ul>
  <li>Batch start / end with incident count</li>
  <li>Per-incident generation status (success / fail with reason)</li>
  <li>Filter parameters applied</li>
  <li>ZIP packaging and file sizes</li>
</ul>
<p>Check this log first when diagnosing batch failures or unexpected empty outputs.</p>
""",
    },

    # ── 7. TROUBLESHOOTING ────────────────────────────────────────────────────
    {
        "id":    "troubleshoot",
        "title": "🔧 Troubleshooting",
        "content": """
<h3>Troubleshooting</h3>

<h4>❌ Incidents appear in Failed list</h4>
<p>Check <code>bulk.log</code> for the failure reason. Common causes:</p>
<ul>
  <li>Incident number not found in <code>data/Snow.xlsx</code> — refresh the export file</li>
  <li>Incident is filtered out by priority or date — relax the filters</li>
  <li>Data parsing error — check log for the specific column that failed</li>
</ul>

<h4>❌ Generate button does nothing</h4>
<p>Make sure at least one incident number is entered in the Bulk Input area and the
server is running. Check the browser console for JavaScript errors.</p>

<h4>❌ Download ZIP is empty</h4>
<p>Generation may have failed for all incidents. Check the Failed filter in the
results table and read <code>bulk.log</code> for details.</p>

<h4>❌ Resend Failed Jobs doesn't work</h4>
<p>Click <strong>Generate Reports</strong> again instead — Resend reads from the
current failed list. If the same incidents fail again, the data source file needs
to be updated.</p>

<h4>❌ Output format toggle has no effect</h4>
<p>Make sure to set the Output Type <em>before</em> clicking Generate. The selection
cannot be changed mid-batch.</p>
""",
    },
]


@bulk_help_bp.route("/api/help/bulk")
def bulk_help_api():
    return jsonify({
        "module_title": "Bulk Report Generator — Help",
        "topics":       _BULK_HELP_TOPICS,
    })
