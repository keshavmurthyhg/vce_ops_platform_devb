# =============================================================================
#  EXCEL COMPARE — HELP CONTENT API
#  excel_compare/help/excel_compare_help.py
#
#  Register in app.py:
#      from excel_compare.help.excel_compare_help import excel_compare_help_bp
#      app.register_blueprint(excel_compare_help_bp)
# =============================================================================

from flask import Blueprint, jsonify

excel_compare_help_bp = Blueprint("excel_compare_help", __name__)

_TOPICS = [
    # ── 1. OVERVIEW ──────────────────────────────────────────────────────────
    {
        "id":    "overview",
        "title": "📋 Overview",
        "content": """
<h3>Excel Compare</h3>
<p>Upload two Excel workbooks and instantly see a row-by-row diff of their contents.
Changed cells are highlighted; new and deleted rows are clearly marked.</p>
<h4>Key capabilities</h4>
<ul>
  <li>Compare any two <code>.xlsx</code> / <code>.xls</code> files</li>
  <li>Select which sheet to compare when workbooks contain multiple sheets</li>
  <li>Colour-coded diff:
    <span style="color:#16a34a">added</span>,
    <span style="color:#dc2626">removed</span>,
    <span style="color:#d97706">modified</span></li>
  <li>Column-level KPI showing how many cells changed in each field</li>
  <li>Download the comparison report as Excel with highlighted cells</li>
</ul>
""",
    },

    # ── 2. HOW TO USE ─────────────────────────────────────────────────────────
    {
        "id":    "how-to-use",
        "title": "🚀 How to Use",
        "content": """
<h3>Step-by-Step Guide</h3>

<h4>Step 1 — Upload the original file</h4>
<p>Click <strong>Browse</strong> (or drag-and-drop) into the
<em>Original File</em> drop zone and select your base Excel file.</p>

<h4>Step 2 — Upload the revised file</h4>
<p>Repeat for the <em>New / Revised File</em> drop zone — upload the newer
version you want to compare against.</p>

<h4>Step 3 — Select the sheet (multi-sheet workbooks)</h4>
<p>If either workbook has multiple sheets, a dropdown appears. Choose the sheet
to compare from each workbook.</p>

<h4>Step 4 — Compare</h4>
<p>Click <strong>Compare</strong> to run the diff. Results appear in the table
below with colour-coded highlights.</p>

<h4>Step 5 — Export (optional)</h4>
<p>Click <strong>Download Excel</strong> or <strong>Download CSV</strong> in the
toolbar to save the comparison report.</p>
""",
    },

    # ── 3. FILTERS & OPTIONS ─────────────────────────────────────────────────
    {
        "id":    "filters",
        "title": "🔍 Filters & Options",
        "content": """
<h3>Filters & Options</h3>
<h4>Sheet selection</h4>
<p>When workbooks contain multiple sheets, use the <strong>Sheet</strong> dropdowns
to select which sheet to compare in each file independently.</p>

<h4>Column filter</h4>
<p>Use the <strong>Columns</strong> toggle to show only the columns that contain
changes. This hides unchanged columns to make the diff easier to read in wide
workbooks.</p>

<h4>Diff mode</h4>
<ul>
  <li><strong>Row-level</strong> (default) — highlights entire rows that are
      added or removed, plus individual changed cells within matching rows.</li>
  <li><strong>Cell-level</strong> — shows only the cells that differ, regardless
      of row position.</li>
</ul>
<h4>Key column</h4>
<p>Set a <strong>Key Column</strong> (e.g. <code>Number</code>) so the diff
engine matches rows by that unique identifier rather than by row position. This
prevents false mismatches when rows are reordered between versions.</p>
""",
    },

    # ── 4. RESULTS & OUTPUT ───────────────────────────────────────────────────
    {
        "id":    "results",
        "title": "📊 Results & Output",
        "content": """
<h3>Reading the Results</h3>
<p>Results appear in a scrollable table below the upload zone.</p>
<table style="width:100%;border-collapse:collapse;font-size:12px;margin-top:8px;">
<tr style="background:#f3f2f1;">
  <th style="padding:5px 8px;text-align:left;border:1px solid #e1dfdd;">Colour</th>
  <th style="padding:5px 8px;text-align:left;border:1px solid #e1dfdd;">Meaning</th>
</tr>
<tr><td style="padding:5px 8px;border:1px solid #e1dfdd;background:#dcfce7;color:#166534;">Green row</td>
    <td style="padding:5px 8px;border:1px solid #e1dfdd;">Row exists only in the new file (added)</td></tr>
<tr><td style="padding:5px 8px;border:1px solid #e1dfdd;background:#fee2e2;color:#991b1b;">Red row</td>
    <td style="padding:5px 8px;border:1px solid #e1dfdd;">Row exists only in the original file (deleted)</td></tr>
<tr><td style="padding:5px 8px;border:1px solid #e1dfdd;background:#fef9c3;color:#713f12;">Yellow cell</td>
    <td style="padding:5px 8px;border:1px solid #e1dfdd;">Cell value changed between files</td></tr>
<tr><td style="padding:5px 8px;border:1px solid #e1dfdd;">No colour</td>
    <td style="padding:5px 8px;border:1px solid #e1dfdd;">Unchanged</td></tr>
</table>
<p style="margin-top:8px;">The <strong>Legend &amp; KPI</strong> panel (rail button)
shows a summary count of changes per column.</p>
""",
    },

    # ── 5. DOWNLOADS & EXPORT ─────────────────────────────────────────────────
    {
        "id":    "downloads",
        "title": "📥 Downloads & Export",
        "content": """
<h3>Exporting Results</h3>
<ul>
  <li><strong>Download Excel</strong> — exports the diff as an <code>.xlsx</code>
      workbook with conditional formatting preserved (green/red/yellow highlights).</li>
  <li><strong>Download CSV</strong> — plain text diff for further processing
      in other tools or scripts.</li>
</ul>
<h4>Output file naming</h4>
<p><code>compare_&lt;original&gt;_vs_&lt;new&gt;_YYYYMMDD_HHMMSS.xlsx</code><br>
You can change this pattern in <strong>Settings → Files &amp; Paths → File Naming</strong>.</p>
""",
    },

    # ── 6. ACTIVITY LOGS ──────────────────────────────────────────────────────
    {
        "id":    "logs",
        "title": "📋 Activity Logs",
        "content": """
<h3>Activity Logs</h3>
<p>All Excel Compare activity is logged to:</p>
<p><code>&lt;project_root&gt;/excel_compare/logs/excel_compare.log</code></p>
<p>Logs rotate at <strong>5 MB</strong> and keep <strong>7 backups</strong>.</p>
<h4>What is logged</h4>
<ul>
  <li>File uploads with sheet names and row counts</li>
  <li>Comparison execution time and change summary</li>
  <li>Export requests and output file sizes</li>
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

<h4>❌ Every row shows as changed</h4>
<p>The files may have different column structures or the rows are in a different
order. Set a <strong>Key Column</strong> (e.g. <code>Number</code>) so the engine
matches rows by value rather than by position.</p>

<h4>❌ Upload fails / unsupported format</h4>
<p>Ensure both files are <code>.xlsx</code> (Excel 2007+). Legacy
<code>.xls</code> files may need to be re-saved in Excel as <code>.xlsx</code>
before uploading.</p>

<h4>❌ Sheet dropdown does not appear</h4>
<p>The workbook has only one sheet — the sheet is selected automatically.
The dropdown only appears for multi-sheet workbooks.</p>

<h4>❌ Extra columns flagged as differences</h4>
<p>This is expected when the two files have different columns. Check the
<strong>Legend &amp; KPI</strong> panel for column-level change counts.
Use the column filter to hide unchanged columns.</p>

<h4>❌ Comparison is very slow</h4>
<p>Very large sheets (50,000+ rows) may take 15–30 seconds. The comparison
runs server-side. Check <code>excel_compare.log</code> for timing details.</p>
""",
    },
]


@excel_compare_help_bp.route("/api/help/excel-compare")
def excel_compare_help():
    return jsonify({
        "module_title": "Excel Compare — Help",
        "topics": _TOPICS,
    })
