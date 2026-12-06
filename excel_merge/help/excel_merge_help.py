# =============================================================================
#  EXCEL MERGE TOOL — HELP CONTENT API
#  excel_merge/help/excel_merge_help.py
#
#  Register in app.py:
#      from excel_merge.help.excel_merge_help import excel_merge_help_bp
#      app.register_blueprint(excel_merge_help_bp)
# =============================================================================

from flask import Blueprint, jsonify

excel_merge_help_bp = Blueprint("excel_merge_help", __name__)

_TOPICS = [
    # ── 1. OVERVIEW ──────────────────────────────────────────────────────────
    {
        "id":    "overview",
        "title": "📋 Overview",
        "content": """
<h3>Excel Merge Tool</h3>
<p>The Excel Merge Tool combines two ServiceNow Excel exports (Old and New) into a
single deduplicated master file. It detects new rows, updated cells, and duplicate
entries — giving you a clean merged output with full change visibility.</p>
<h4>Key capabilities</h4>
<ul>
  <li>Merge two <code>.xlsx</code> exports on a configurable unique key column</li>
  <li>Detects new rows (only in new file) and updated cells (same key, changed value)</li>
  <li>Deduplicates rows by key; optionally uses a date column to keep the latest</li>
  <li>Preview merged result with colour-coded change highlighting before downloading</li>
  <li>KPI summary: total rows, updated rows, new rows, duplicates removed</li>
</ul>
""",
    },

    # ── 2. HOW TO USE ─────────────────────────────────────────────────────────
    {
        "id":    "how-to-use",
        "title": "🚀 How to Use",
        "content": """
<h3>Step-by-Step Guide</h3>

<h4>Step 1 — Upload the old file</h4>
<p>Click <strong>Choose Old Excel</strong> to select your earlier
<code>.xlsx</code> export (e.g. <code>Snow_22Apr2025.xlsx</code>).</p>

<h4>Step 2 — Upload the new file</h4>
<p>Click <strong>Choose New Excel</strong> to select the latest export
(e.g. <code>Snow_18Jun2026.xlsx</code>).</p>

<h4>Step 3 — Configure merge settings</h4>
<p>Open the <strong>⚙️ Actions</strong> dock and set:</p>
<ul>
  <li><strong>Unique Key Column</strong> — the column that uniquely identifies each
      row (e.g. <code>number</code> for incident numbers). Required.</li>
  <li><strong>Prefer New File / Old File</strong> — which file wins when the same
      key has different values. Default: Prefer New File.</li>
  <li><strong>Date Column</strong> — optional. When duplicates are found, keeps the
      row with the most recent date in this column.</li>
</ul>

<h4>Step 4 — Merge</h4>
<p>Click <strong>Merge</strong> in the toolbar. The preview table and KPI strip
populate with the merged result.</p>

<h4>Step 5 — Download</h4>
<p>Click <strong>Download Output</strong> to save the merged <code>.xlsx</code>
file to your computer.</p>
""",
    },

    # ── 3. FILTERS & OPTIONS ─────────────────────────────────────────────────
    {
        "id":    "filters",
        "title": "🔍 Filters & Options",
        "content": """
<h3>Merge Settings (Actions Panel)</h3>
<p>Configure the merge via the <strong>⚙️ Actions</strong> dock:</p>
<ul>
  <li><strong>Unique Key Column</strong> — identifies each row uniquely. The merge
      will fail if this is not set or if the column doesn't exist in both files.</li>
  <li><strong>Prefer New File</strong> (default) — when the same key appears in
      both files with different values, the new file's data overwrites the old.</li>
  <li><strong>Prefer Old File</strong> — the old file's data is preserved when
      there is a conflict. Useful when you want to protect historical records.</li>
  <li><strong>Date Column</strong> — optional deduplication helper. When multiple
      rows share the same key, the row with the most recent date is kept.</li>
</ul>
<h4>Column normalisation</h4>
<p>Column headers are automatically normalised (lowercased, stripped of extra spaces)
before merging, so minor header casing differences are handled automatically.</p>
""",
    },

    # ── 4. RESULTS & OUTPUT ───────────────────────────────────────────────────
    {
        "id":    "results",
        "title": "📊 Results & Output",
        "content": """
<h3>Preview Table & KPI Summary</h3>
<h4>KPI strip</h4>
<p>After a successful merge the KPI strip above the table shows:</p>
<ul>
  <li><strong>Total Rows</strong> — total records in the merged output</li>
  <li><strong>Updated Rows</strong> — rows where one or more cell values changed
      (highlighted in amber in the table)</li>
  <li><strong>New Rows</strong> — rows present only in the new file
      (highlighted in green)</li>
  <li><strong>Duplicates Removed</strong> — rows deduplicated by key + date logic</li>
</ul>
<h4>Preview table</h4>
<ul>
  <li>The <strong>first column</strong> (key column) is frozen and stays visible
      while scrolling horizontally.</li>
  <li><span style="background:#dcfce7;padding:2px 8px;border-radius:4px;color:#166534">Green rows</span>
      — records that are new (only in the new file).</li>
  <li><span style="background:#fef3c7;padding:2px 8px;border-radius:4px;color:#92400e">Amber cells</span>
      — individual cells where values changed between old and new.</li>
  <li>Hover over any truncated cell to see the full value in a tooltip.</li>
</ul>
""",
    },

    # ── 5. DOWNLOADS & EXPORT ─────────────────────────────────────────────────
    {
        "id":    "downloads",
        "title": "📥 Downloads & Export",
        "content": """
<h3>Downloading the Merged File</h3>
<p>After a successful merge, click <strong>Download Output</strong> in the toolbar
to download the merged <code>.xlsx</code> file.</p>
<p>The downloaded file includes:</p>
<ul>
  <li>All columns from both source files</li>
  <li>Merge strategy applied (new or old preferred)</li>
  <li>Updated and new rows exactly as shown in the preview table</li>
</ul>
<h4>Output file naming</h4>
<p><code>merged_YYYYMMDD_HHMMSS.xlsx</code></p>
""",
    },

    # ── 6. ACTIVITY LOGS ──────────────────────────────────────────────────────
    {
        "id":    "logs",
        "title": "📋 Activity Logs",
        "content": """
<h3>Activity Logs</h3>
<p>All Excel Merge activity is logged to:</p>
<p><code>&lt;project_root&gt;/excel_merge/logs/excel_merge.log</code></p>
<p>Logs rotate at <strong>5 MB</strong> and keep <strong>7 backups</strong>.</p>
<h4>What is logged</h4>
<ul>
  <li>File uploads with row counts and column lists</li>
  <li>Merge execution: key column used, strategy, duplicate count</li>
  <li>KPI results: new rows, updated rows, removed duplicates</li>
  <li>Download requests and output file sizes</li>
  <li>Errors with full tracebacks</li>
</ul>
""",
    },

    # ── 7. TROUBLESHOOTING ────────────────────────────────────────────────────
    {
        "id":    "troubleshoot",
        "title": "🔧 Troubleshooting",
        "content": """
<h3>Troubleshooting</h3>

<h4>❌ Merge fails — "Key column not found"</h4>
<p>The column name set in <strong>Unique Key Column</strong> does not exist in one
or both files. Check spelling and casing (headers are normalised to lowercase, so
<code>Number</code> and <code>number</code> are treated the same).</p>

<h4>❌ All rows show as "new"</h4>
<p>The key column may have different values between the two files. Verify that the
unique key column contains the same identifiers in both exports.</p>

<h4>❌ Unexpected row count after merge</h4>
<p>Duplicates may be present. Enable the <strong>Date Column</strong> option to
deduplicate rows with the same key, keeping the most recent one.</p>

<h4>❌ Download button missing after merge</h4>
<p>The download button appears only after a successful merge. If the merge produced
an error, check the KPI strip for a warning message and
<code>excel_merge.log</code> for details.</p>

<h4>❌ Column casing differences causing issues</h4>
<p>Column headers are automatically lowercased and stripped. If you still have
issues, open both files in Excel and ensure column names are identical before
uploading.</p>
""",
    },
]


@excel_merge_help_bp.route("/api/help/excel-merge")
def excel_merge_help_api():
    return jsonify({
        "module_title": "Excel Merge Tool — Help",
        "topics":       _TOPICS,
    })
