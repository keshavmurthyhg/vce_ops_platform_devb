# =============================================================================
#  CONVERTER MODULE — HELP CONTENT API
#  converter/help/converter_help.py
#
#  Register in app.py:
#      from converter.help.converter_help import converter_help_bp
#      app.register_blueprint(converter_help_bp)
# =============================================================================

from flask import Blueprint, jsonify

converter_help_bp = Blueprint("converter_help", __name__)

_TOPICS = [
    # ── 1. OVERVIEW ──────────────────────────────────────────────────────────
    {
        "id":    "overview",
        "title": "📋 Overview",
        "content": """
<h3>Converter Module — Windchill RCA Document Suite</h3>
<p>The Converter module is a multi-tool suite for creating, editing, and
exporting Windchill RCA and incident documentation:</p>
<ul>
  <li><strong>RCA Sub-tool</strong> — guided Root Cause Analysis report builder
      with data pulled directly from Windchill</li>
  <li><strong>Rich Text Editor</strong> — WYSIWYG editor for adding structured
      narrative sections with inline formatting</li>
  <li><strong>PPT Creator</strong> — generates PowerPoint slide decks from
      completed RCA data, with a configurable slide template</li>
  <li><strong>Image Lightbox</strong> — full-screen image viewer for embedded
      screenshots, with annotation overlay support</li>
</ul>
<h4>Output formats</h4>
<p>Word (.docx), PowerPoint (.pptx), PDF (via LibreOffice), and plain text.
All exports are saved to <code>outputs/converter/</code>.</p>
""",
    },

    # ── 2. HOW TO USE ─────────────────────────────────────────────────────────
    {
        "id":    "how-to-use",
        "title": "🚀 How to Use",
        "content": """
<h3>Converting Incident Data</h3>

<h4>Step 1 — Load source data</h4>
<p>Open the <strong>RCA</strong> tab. Enter an incident ID or upload a source
JSON/Excel file. Click <strong>Load</strong> to populate the fields.</p>

<h4>Step 2 — Compose the document</h4>
<ul>
  <li>Fill in structured fields (date, system, impact, timeline)</li>
  <li>Use the <strong>Rich Text Editor</strong> for free-form narrative sections</li>
  <li>Use the <strong>Image Lightbox</strong> to attach and order screenshots</li>
</ul>

<h4>Step 3 — Select output format</h4>
<p>Click <strong>Export</strong> (or press <kbd>Ctrl</kbd>+<kbd>E</kbd>) and
choose:</p>
<ul>
  <li><strong>Word (.docx)</strong> — editable report using the Windchill RCA
      Word template</li>
  <li><strong>PowerPoint (.pptx)</strong> — slide deck via the PPT Creator</li>
  <li><strong>PDF</strong> — locked export via LibreOffice headless</li>
</ul>

<h4>PPT Creator — quick start</h4>
<ol>
  <li>Switch to the <strong>PPT Creator</strong> sub-module tab</li>
  <li>Select a slide template from the dropdown</li>
  <li>Choose which RCA sections to include as slides</li>
  <li>Click <strong>Generate PPT</strong></li>
  <li>The .pptx is saved to <code>outputs/converter/</code> and opened for
      download</li>
</ol>
""",
    },

    # ── 3. FILTERS & OPTIONS ─────────────────────────────────────────────────
    {
        "id":    "filters",
        "title": "🔍 Filters & Options",
        "content": """
<h3>Document Options</h3>

<h4>Section visibility</h4>
<p>Use the <strong>Section Manager</strong> (☰ icon) to show/hide individual
report sections. Hidden sections are excluded from exports but content is
retained in the draft.</p>

<h4>Template selection</h4>
<p>Choose a Word or PowerPoint template from <strong>Settings → Template</strong>.
Templates control heading styles, fonts, colours, and logo placement.</p>

<h4>RCA sub-tool options</h4>
<ul>
  <li><strong>Environment</strong> — PROD / UAT / DEV (determines which
      Windchill endpoint is queried)</li>
  <li><strong>Language</strong> — English / German (controls report headings
      and labels)</li>
  <li><strong>Heading style</strong> — Numbered (1.1, 1.2) or Lettered (A, B)</li>
</ul>

<h4>PPT Creator options</h4>
<ul>
  <li>Slide count — choose which sections become slides</li>
  <li>Theme — Light or Dark slide background</li>
  <li>Speaker notes — include/exclude auto-generated notes per slide</li>
</ul>

<h4>Rich Text Editor options</h4>
<ul>
  <li>Font, size, colour, highlight — standard text formatting toolbar</li>
  <li>Tables — insert structured data tables inside narrative sections</li>
  <li>Paste as plain text — strip external formatting on paste</li>
</ul>
""",
    },

    # ── 4. RESULTS & OUTPUT ───────────────────────────────────────────────────
    {
        "id":    "results",
        "title": "📊 Results & Output",
        "content": """
<h3>Preview &amp; Generated Documents</h3>

<h4>Live document preview</h4>
<p>The main pane shows a paginated A4 preview of the current document. The
preview re-renders within 1 second of any field change.</p>

<h4>PPT Creator preview</h4>
<p>A slide carousel previews each generated slide. Click any slide thumbnail
to see the full-resolution preview in the Lightbox.</p>

<h4>Image Lightbox</h4>
<p>Opens attached images full-screen with navigation arrows. Supports:</p>
<ul>
  <li>Zoom in/out (mouse wheel or +/- buttons)</li>
  <li>Pan (click and drag)</li>
  <li>Annotation overlay (draw rectangles and text labels)</li>
  <li>Download the annotated image as PNG</li>
</ul>

<h4>Exported file details</h4>
<table style="width:100%;border-collapse:collapse;font-size:12px;margin-top:8px;">
  <thead><tr style="background:#e0f2fe;">
    <th style="padding:5px 8px;text-align:left;border:1px solid #bae6fd;">Format</th>
    <th style="padding:5px 8px;border:1px solid #bae6fd;">Filename pattern</th>
    <th style="padding:5px 8px;border:1px solid #bae6fd;">Location</th>
  </tr></thead>
  <tbody>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;">.docx</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">RCA_&lt;ID&gt;_&lt;YYYYMMDD&gt;.docx</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">outputs/converter/</td></tr>
    <tr style="background:#f8fafc;">
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">.pptx</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">RCA_&lt;ID&gt;_&lt;YYYYMMDD&gt;.pptx</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">outputs/converter/</td></tr>
    <tr><td style="padding:5px 8px;border:1px solid #e2e8f0;">.pdf</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">RCA_&lt;ID&gt;_&lt;YYYYMMDD&gt;.pdf</td>
        <td style="padding:5px 8px;border:1px solid #e2e8f0;">outputs/converter/</td></tr>
  </tbody>
</table>
""",
    },

    # ── 5. DOWNLOADS & EXPORT ─────────────────────────────────────────────────
    {
        "id":    "downloads",
        "title": "📥 Downloads & Export",
        "content": """
<h3>Exporting Documents</h3>
<p>Click <strong>⬇ Export</strong> in the toolbar or use <kbd>Ctrl</kbd>+<kbd>E</kbd>
to open the export dialog.</p>

<h4>Export options</h4>
<ul>
  <li><strong>Word (.docx)</strong> — editable document using the Windchill
      RCA template. Best for review and sign-off.</li>
  <li><strong>PowerPoint (.pptx)</strong> — generated via PPT Creator.
      Requires a slide template to be configured.</li>
  <li><strong>PDF</strong> — requires LibreOffice installed. Alternatively,
      open the .docx in Word and Save As PDF.</li>
  <li><strong>Plain Text</strong> — strips all formatting; useful for copying
      into other systems.</li>
</ul>

<h4>Draft autosave</h4>
<p>The document autosaves every 60 seconds to
<code>outputs/converter/drafts/</code>. To restore, use
<strong>File → Open Draft</strong>.</p>

<h4>Batch export</h4>
<p>In the <strong>History</strong> view, select multiple saved incidents and
click <strong>Export Selected</strong> to generate .docx files for all at once.</p>
""",
    },

    # ── 6. ACTIVITY LOGS ──────────────────────────────────────────────────────
    {
        "id":    "logs",
        "title": "📋 Activity Logs",
        "content": """
<h3>Activity Logs</h3>
<p>Converter module server-side activity is logged to:</p>
<p><code>&lt;project_root&gt;/converter/logs/converter.log</code></p>
<p>Sub-module logs are also stored here:</p>
<ul>
  <li>PPT Creator activity → same file, tagged <code>[ppt_creator]</code></li>
  <li>RCA sub-tool activity → same file, tagged <code>[rca]</code></li>
</ul>
<p>Logs rotate at <strong>5 MB</strong> and keep <strong>7 backups</strong>.</p>
<h4>What is logged</h4>
<ul>
  <li>Data loads and field parsing results</li>
  <li>Template loads and configuration changes</li>
  <li>Export operations — format, file size, duration</li>
  <li>PPT generation: slide count, template used, duration</li>
  <li>Server-side errors with full tracebacks</li>
</ul>
""",
    },

    # ── 7. TROUBLESHOOTING ────────────────────────────────────────────────────
    {
        "id":    "troubleshoot",
        "title": "🔧 Troubleshooting",
        "content": """
<h3>Troubleshooting</h3>

<h4>❌ .docx is missing content sections</h4>
<p>Hidden sections are excluded from the export. Open the <strong>Section
Manager</strong> and verify all required sections are visible.</p>

<h4>❌ PPT Creator shows "Template not found"</h4>
<p>Ensure the PPTX template file is in <code>converter/templates/</code> and
that its filename matches the one selected in Settings → Template.</p>

<h4>❌ PDF export fails</h4>
<p>LibreOffice (7.x+) must be installed and <code>soffice</code> must be on
the system PATH. Run <code>soffice --version</code> in a terminal to check.
Alternatively, open the .docx in Word and save as PDF manually.</p>

<h4>❌ Rich Text Editor content not saved</h4>
<p>Autosave runs every 60 seconds. Confirm by checking the autosave timestamp
in the bottom status bar. If the status shows "Save failed", check disk space
in <code>outputs/converter/drafts/</code> and file write permissions.</p>

<h4>❌ Lightbox images appear blurred</h4>
<p>Images are stored at their original resolution. Blurriness is caused by
upscaling small screenshots. Capture at full resolution (100% display zoom,
full-size window) for best results.</p>

<h4>❌ RCA data load returns empty fields</h4>
<p>Verify the incident ID exists in the selected environment (PROD/UAT).
Check <code>converter.log</code> for HTTP status errors from the Windchill
endpoint. Ensure the server has network access to Windchill.</p>
""",
    },
]


@converter_help_bp.route("/api/help/converter")
def converter_help_api():
    return jsonify({
        "module_title": "Converter — Help",
        "topics": _TOPICS,
    })
