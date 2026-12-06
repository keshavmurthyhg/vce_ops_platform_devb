# =============================================================================
#  WORD COMPARE — HELP CONTENT API
#  word_compare/help/word_compare_help.py
#
#  Register in app.py:
#      from word_compare.help.word_compare_help import word_compare_help_bp
#      app.register_blueprint(word_compare_help_bp)
# =============================================================================

from flask import Blueprint, jsonify

word_compare_help_bp = Blueprint("word_compare_help", __name__)

_TOPICS = [
    # ── 1. OVERVIEW ──────────────────────────────────────────────────────────
    {
        "id":    "overview",
        "title": "📋 Overview",
        "content": """
<h3>Word Compare</h3>
<p>Upload two <code>.docx</code> Word documents and see a side-by-side or inline
diff of their content, broken down by heading sections.</p>
<h4>Key capabilities</h4>
<ul>
  <li>Paragraph-level and inline word-level diff</li>
  <li>Sections matched by heading structure (H1 / H2 / H3)</li>
  <li>Added, removed, and changed paragraphs clearly highlighted</li>
  <li>KPI panel shows per-section change count</li>
  <li>Download the annotated diff as a Word document or plain text summary</li>
</ul>
<h4>What is compared</h4>
<p>Text runs within body paragraphs and table cells are compared. Images, text boxes,
shapes, and OLE objects are not compared — only text content.</p>
""",
    },

    # ── 2. HOW TO USE ─────────────────────────────────────────────────────────
    {
        "id":    "how-to-use",
        "title": "🚀 How to Use",
        "content": """
<h3>Step-by-Step Guide</h3>

<h4>Step 1 — Upload the original document</h4>
<p>Click <strong>Browse</strong> or drag a <code>.docx</code> file into the
<em>Original Document</em> drop zone.</p>

<h4>Step 2 — Upload the revised document</h4>
<p>Repeat for the <em>Revised Document</em> drop zone — select the newer version
you want to compare against.</p>

<h4>Step 3 — Compare</h4>
<p>Click <strong>Compare</strong>. The diff table appears below, grouped by
document section.</p>

<h4>Step 4 — Read the results</h4>
<p>Green text = added in the revised document. Red strikethrough = removed from
the original. Plain text = unchanged.</p>

<h4>Step 5 — Export (optional)</h4>
<p>Click <strong>Download Diff (Word)</strong> or <strong>Download Summary (Text)</strong>
to save the comparison results.</p>
""",
    },

    # ── 3. FILTERS & OPTIONS ─────────────────────────────────────────────────
    {
        "id":    "filters",
        "title": "🔍 Filters & Options",
        "content": """
<h3>Filters & Options</h3>
<h4>Diff mode</h4>
<ul>
  <li><strong>Paragraph-level</strong> (default) — marks entire paragraphs as
      added or removed when they differ significantly.</li>
  <li><strong>Word-level</strong> — highlights individual words that changed
      within otherwise similar paragraphs.</li>
</ul>

<h4>Section filter</h4>
<p>Use the <strong>Section</strong> dropdown to jump to a specific heading section
in the results. Useful when comparing long documents.</p>

<h4>Change type filter</h4>
<p>Use the <strong>Show</strong> toggle to display:</p>
<ul>
  <li><strong>All</strong> — additions, deletions, and unchanged text</li>
  <li><strong>Changes only</strong> — only paragraphs that differ; unchanged
      paragraphs are hidden to reduce clutter</li>
</ul>

<h4>Tips for best results</h4>
<ul>
  <li>Ensure both documents use consistent heading styles (Heading 1, 2, 3) for
      accurate section matching</li>
  <li>Reformatted-only paragraphs (same text, different font) may show as changed
      — this is expected behaviour</li>
</ul>
""",
    },

    # ── 4. RESULTS & OUTPUT ───────────────────────────────────────────────────
    {
        "id":    "results",
        "title": "📊 Results & Output",
        "content": """
<h3>Reading the Diff</h3>
<p>The result table groups changes by document section (heading).</p>
<table style="width:100%;border-collapse:collapse;font-size:12px;margin-top:8px;">
<tr style="background:#f3f2f1;">
  <th style="padding:5px 8px;text-align:left;border:1px solid #e1dfdd;">Colour</th>
  <th style="padding:5px 8px;text-align:left;border:1px solid #e1dfdd;">Meaning</th>
</tr>
<tr><td style="padding:5px 8px;border:1px solid #e1dfdd;background:#dcfce7;color:#166534;">Green</td>
    <td style="padding:5px 8px;border:1px solid #e1dfdd;">Text added in the revised document</td></tr>
<tr><td style="padding:5px 8px;border:1px solid #e1dfdd;background:#fee2e2;color:#991b1b;text-decoration:line-through;">Red strikethrough</td>
    <td style="padding:5px 8px;border:1px solid #e1dfdd;">Text removed from the original</td></tr>
<tr><td style="padding:5px 8px;border:1px solid #e1dfdd;">Plain</td>
    <td style="padding:5px 8px;border:1px solid #e1dfdd;">Unchanged text</td></tr>
</table>
<p style="margin-top:8px;">The <strong>Legend &amp; KPI</strong> rail panel shows
total additions, deletions, and section-level stats. Click any section chip to
jump directly to that section in the diff table.</p>
""",
    },

    # ── 5. DOWNLOADS & EXPORT ─────────────────────────────────────────────────
    {
        "id":    "downloads",
        "title": "📥 Downloads & Export",
        "content": """
<h3>Exporting Results</h3>
<ul>
  <li><strong>Download Diff (Word)</strong> — creates a <code>.docx</code> with
      tracked-changes-style markup (added text in green, removed in red strikethrough).</li>
  <li><strong>Download Summary (Text)</strong> — plain-text listing of all changes
      by section, suitable for email or ticket comments.</li>
</ul>
<h4>Output file naming</h4>
<p><code>compare_&lt;original&gt;_vs_&lt;revised&gt;_YYYYMMDD_HHMMSS.docx</code></p>
""",
    },

    # ── 6. ACTIVITY LOGS ──────────────────────────────────────────────────────
    {
        "id":    "logs",
        "title": "📋 Activity Logs",
        "content": """
<h3>Activity Logs</h3>
<p>All Word Compare activity is logged to:</p>
<p><code>&lt;project_root&gt;/word_compare/logs/word_compare.log</code></p>
<p>Logs rotate at <strong>5 MB</strong> and keep <strong>7 backups</strong>.</p>
<h4>What is logged</h4>
<ul>
  <li>File uploads with word counts and section counts</li>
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

<h4>❌ Upload fails — unsupported format</h4>
<p>Only <code>.docx</code> (Word 2007+ Open XML) is supported. Legacy
<code>.doc</code> files must be re-saved as <code>.docx</code> in Word first.</p>

<h4>❌ Sections not matched correctly</h4>
<p>The diff engine matches sections by heading text. If headings changed between
the two documents, sections may not align. For best results, avoid renaming
headings — only change body content.</p>

<h4>❌ Every paragraph shows as changed</h4>
<p>This can happen if the documents use different paragraph styles, spacing, or
encoding. Try switching to <strong>Word-level</strong> diff mode to see
finer-grained changes within paragraphs.</p>

<h4>❌ Images / tables not compared</h4>
<p>This is by design — the module compares text content only. Images, embedded
objects, and text in shapes are outside the comparison scope.</p>

<h4>❌ Downloaded Word diff looks wrong in older Word versions</h4>
<p>The diff uses Open XML revision markup. Open with Word 2016+ or later for
best rendering. LibreOffice Writer also supports this format.</p>
""",
    },
]


@word_compare_help_bp.route("/api/help/word-compare")
def word_compare_help():
    return jsonify({
        "module_title": "Word Compare — Help",
        "topics": _TOPICS,
    })
