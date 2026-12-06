# =============================================================================
#  REPORT MODULE — HELP CONTENT API
#  report/help/report_help.py
#
#  Register in app.py:
#      from report.help.report_help import report_help_bp
#      app.register_blueprint(report_help_bp)
# =============================================================================

from flask import Blueprint, jsonify

report_help_bp = Blueprint("report_help", __name__)

_TOPICS = [
    # ── 1. OVERVIEW ──────────────────────────────────────────────────────────
    {
        "id":    "overview",
        "title": "📋 Overview",
        "content": """
<h3>Report Module — Windchill RCA Report Builder</h3>
<p>The Report module generates structured Root Cause Analysis (RCA) reports for
Windchill incidents. It pulls live data from the Windchill PROD environment,
lets you enrich it with rich-text analysis, attach screenshots, embed
references, and publish a finished Word report.</p>
<h4>Sub-modules</h4>
<ul>
  <li><strong>RCA Builder</strong> — primary report composition view</li>
  <li><strong>Rich Text Editor</strong> — inline WYSIWYG editor for adding
      narrative sections</li>
  <li><strong>Image Manager</strong> — attach and caption screenshots</li>
  <li><strong>Reference Manager</strong> — add links to related tickets, KB
      articles, or internal wikis</li>
  <li><strong>Data Source Inspector</strong> — view raw data pulled from
      Windchill for the selected incident</li>
</ul>
<h4>Output</h4>
<p>Reports are exported as <strong>.docx</strong> files using a standardized
Windchill RCA template. PDFs can be generated from the export dialog.</p>
""",
    },

    # ── 2. HOW TO USE ─────────────────────────────────────────────────────────
    {
        "id":    "how-to-use",
        "title": "🚀 How to Use",
        "content": """
<h3>Building an RCA Report</h3>

<h4>Step 1 — Select an incident</h4>
<p>Open the <strong>Data Source</strong> panel (database icon), select the
Windchill environment, and enter the incident or failure ID. Click
<strong>Load Data</strong> to pull fields into the report form.</p>

<h4>Step 2 — Complete the report fields</h4>
<p>Fill in the structured fields: Incident Date, System, Impact, Timeline,
Root Cause, Resolution, and Preventive Actions. Required fields are marked
with a red asterisk.</p>

<h4>Step 3 — Add rich-text analysis</h4>
<p>Click the <strong>+ Add Section</strong> button inside any narrative block.
A rich-text editor opens — use it to add formatted descriptions, bullet
points, or tables without leaving the report view.</p>

<h4>Step 4 — Attach images</h4>
<p>Open the <strong>Images</strong> tab, drag screenshots onto the drop zone,
add captions, and arrange their order. Images are embedded directly in the
output .docx.</p>

<h4>Step 5 — Add references</h4>
<p>In the <strong>References</strong> tab, paste ServiceNow ticket URLs, Azure
bug links, or KB article links. The exporter formats them as a numbered
reference list.</p>

<h4>Step 6 — Export</h4>
<p>Click <strong>Export Report</strong> (⬇ icon). Choose .docx or .pdf format.
The file saves to <code>outputs/report/</code> with a timestamped filename.</p>
""",
    },

    # ── 3. FILTERS & OPTIONS ─────────────────────────────────────────────────
    {
        "id":    "filters",
        "title": "🔍 Filters & Options",
        "content": """
<h3>Report Options &amp; Configuration</h3>

<h4>Template selection</h4>
<p>Click the <strong>⚙ Settings</strong> cog in the toolbar to choose a report
template. Templates define which sections appear and in what order.</p>

<h4>Section visibility</h4>
<p>Toggle individual sections on/off using the section header checkbox. Hidden
sections are excluded from the export but their content is saved.</p>

<h4>Data source filter</h4>
<p>In the <strong>Data Source</strong> panel, filter the incident list by
environment (PROD / UAT), date range, or failure type before selecting an
incident.</p>

<h4>Language</h4>
<p>The report can be generated in English or German. Select the output language
from the <strong>Settings → Language</strong> dropdown.</p>

<h4>Heading style</h4>
<p>Choose between <em>Numbered sections</em> (1.1, 1.2…) or <em>Lettered
sections</em> (A, B…) from the settings panel.</p>
""",
    },

    # ── 4. RESULTS & OUTPUT ───────────────────────────────────────────────────
    {
        "id":    "results",
        "title": "📊 Results & Output",
        "content": """
<h3>Report Preview &amp; Live View</h3>
<p>The centre pane shows a live preview of the report as you fill it in. The
preview auto-updates when you change any field.</p>

<h4>Section structure</h4>
<ul>
  <li><strong>Header</strong> — Incident ID, Date, System, Author</li>
  <li><strong>Executive Summary</strong> — short description of impact and
      resolution</li>
  <li><strong>Timeline</strong> — table of events from first alert to resolution</li>
  <li><strong>Root Cause Analysis</strong> — free-text narrative section</li>
  <li><strong>Resolution Steps</strong> — numbered remediation steps</li>
  <li><strong>Preventive Actions</strong> — follow-up items with owners</li>
  <li><strong>Appendix</strong> — raw data table, images, references</li>
</ul>

<h4>Word count</h4>
<p>A word count badge is shown for each narrative section. Aim for 50–200 words
per section. Sections under 30 words are highlighted as incomplete.</p>

<h4>Print preview</h4>
<p>Use the Print button (🖨️) in the toolbar to open a browser print dialog
for a formatted A4 layout of the report. This preview matches the .docx output
closely.</p>
""",
    },

    # ── 5. DOWNLOADS & EXPORT ─────────────────────────────────────────────────
    {
        "id":    "downloads",
        "title": "📥 Downloads & Export",
        "content": """
<h3>Exporting the Report</h3>
<p>Click the <strong>⬇ Export Report</strong> button (or use the keyboard
shortcut <kbd>Ctrl</kbd>+<kbd>E</kbd>) to open the export dialog.</p>

<h4>Export formats</h4>
<ul>
  <li><strong>.docx</strong> — editable Microsoft Word format using the
      Windchill RCA template. Recommended for review and sign-off.</li>
  <li><strong>.pdf</strong> — locked PDF for distribution. Generated from
      the .docx via LibreOffice headless (must be installed).</li>
</ul>

<h4>Output location</h4>
<p>Files are saved to:
<code>&lt;project_root&gt;/outputs/report/RCA_&lt;IncidentID&gt;_&lt;timestamp&gt;.docx</code></p>

<h4>Draft autosave</h4>
<p>The report is autosaved every 60 seconds to
<code>outputs/report/drafts/draft_&lt;timestamp&gt;.json</code>. To restore a
draft, click <strong>File → Open Draft</strong> and select the saved JSON.</p>

<h4>Batch export</h4>
<p>The RCA List view (accessible from the sidebar) shows all saved drafts and
allows multi-select export. Check the incidents you want and click
<strong>Export Selected</strong> to generate .docx files for all at once.</p>
""",
    },

    # ── 6. ACTIVITY LOGS ──────────────────────────────────────────────────────
    {
        "id":    "logs",
        "title": "📋 Activity Logs",
        "content": """
<h3>Activity Logs</h3>
<p>Report module server-side activity is logged to:</p>
<p><code>&lt;project_root&gt;/report/logs/report.log</code></p>
<p>Logs rotate at <strong>5 MB</strong> and keep <strong>7 backups</strong>.</p>
<h4>What is logged</h4>
<ul>
  <li>Incident data loads and field parsing results</li>
  <li>Export operations — format, filename, file size</li>
  <li>PDF generation calls and errors</li>
  <li>Draft save and restore events</li>
  <li>Server-side errors with full tracebacks</li>
</ul>
<h4>Log format</h4>
<p><code>YYYY-MM-DD HH:MM:SS [LEVEL] report — message</code></p>
""",
    },

    # ── 7. TROUBLESHOOTING ────────────────────────────────────────────────────
    {
        "id":    "troubleshoot",
        "title": "🔧 Troubleshooting",
        "content": """
<h3>Troubleshooting</h3>

<h4>❌ "No data returned" when loading an incident</h4>
<p>Verify that the incident ID exists in the selected Windchill environment and
that the server has network access to that environment. Check
<code>report.log</code> for connection or authentication errors.</p>

<h4>❌ .docx export is missing images</h4>
<p>Images must be uploaded (dropped onto the drop zone) before exporting. Images
linked by URL are not embedded — they must be downloaded and uploaded locally.</p>

<h4>❌ PDF export fails with "LibreOffice not found"</h4>
<p>Install LibreOffice (7.x+) and ensure <code>soffice</code> is on the system
PATH. Alternatively, open the .docx in Word and Save As PDF.</p>

<h4>❌ Rich text editor loses formatting on save</h4>
<p>Pasting from Microsoft Word or PowerPoint can bring in unsupported styles.
Use <strong>Paste as Plain Text</strong> (<kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>V</kbd>)
to strip word formatting before pasting, then apply formatting in the editor.</p>

<h4>❌ Draft not found after page refresh</h4>
<p>Autosave writes every 60 seconds. If the page crashed immediately after a
change, the last 60 seconds may not be saved. Check the most recent file in
<code>outputs/report/drafts/</code> for the latest autosave.</p>
""",
    },
]


@report_help_bp.route("/api/help/report")
def report_help_api():
    return jsonify({
        "module_title": "Report — Help",
        "topics": _TOPICS,
    })
