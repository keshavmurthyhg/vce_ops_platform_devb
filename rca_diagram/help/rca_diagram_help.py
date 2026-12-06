from flask import Blueprint, jsonify


rca_diagram_help_bp = Blueprint("rca_diagram_help", __name__)


_TOPICS = [
    {
        "id": "overview",
        "title": "Overview",
        "content": """
<h3>RCA Diagram Builder</h3>
<p>Build and maintain an incident's <strong>5-Why</strong> and <strong>Fishbone</strong> diagrams.
The first load seeds both diagrams from the RCA Report Generator data; the result remains editable
and is saved separately for future sessions.</p>
""",
    },
    {
        "id": "how-to-use",
        "title": "🚀 How to Use",
        "content": """
<h3>Load and edit a diagram</h3>
<ol>
  <li>Enter the incident number in the top toolbar and select <strong>Load</strong>.</li>
  <li>Switch between <strong>5-Why</strong> and <strong>Fishbone</strong>.</li>
  <li>Select text inside a diagram box and type to edit it.</li>
  <li>Use the diagram controls to add, remove, or reorder Why steps, categories, and causes.</li>
  <li>Select <strong>Save</strong> to persist the active diagram.</li>
</ol>
<p>Structural changes redraw the active canvas. Text edits remain in the in-memory model until Save
is selected.</p>
""",
    },
    {
        "id": "results",
        "title": "📊 Results & Output",
        "content": """
<h3>Results &amp; Output</h3>
<p>The editor produces two incident-scoped diagrams:</p>
<ul>
  <li><strong>5-Why</strong> — a sequential cause chain ending in the identified root cause.</li>
  <li><strong>Fishbone</strong> — contributing causes grouped into editable categories.</li>
</ul>
<p>Saved diagram models are stored in
<code>&lt;project_root&gt;/data/history/rca_diagrams.json</code> and reopen with the incident.</p>
<p>Exports render the current browser model, including unsaved edits, as Word, PDF, PowerPoint,
or a ZIP containing Word and PDF. Review generated RCA wording before using it in a final report.</p>
""",
    },
    {
        "id": "reseed",
        "title": "Reseed from RCA",
        "content": """
<h3>Reseed the active diagram</h3>
<p><strong>Reseed from RCA</strong> replaces the active 5-Why or Fishbone model with a fresh diagram
generated from the incident's current RCA extraction. Review the generated wording and structure,
then edit and save it. Reseeding is useful after the source incident/RCA content changes, but it
overwrites unsaved edits in the active view.</p>
<p>The banner identifies auto-generated content. If seeding cannot read the source RCA, the page
shows the reason while preserving any saved diagram that could be loaded.</p>
""",
    },
    {
        "id": "downloads",
        "title": "Downloads",
        "content": """
<h3>Download diagram documents</h3>
<p>Open <strong>Download</strong> after loading an incident:</p>
<ul>
  <li><strong>Word</strong> — RCA metadata and both diagrams in a DOCX document.</li>
  <li><strong>PDF</strong> — print-ready RCA content and both diagrams.</li>
  <li><strong>PPT</strong> — a PowerPoint presentation containing the RCA diagram material.</li>
  <li><strong>ZIP (Word+PDF)</strong> — both document formats in one archive.</li>
</ul>
<p>Exports render a clean copy from the current in-browser model, including edits that have not yet
been saved. Long labels are wrapped and the diagram canvas expands to keep the exported text visible.</p>
""",
    },
    {
        "id": "logs",
        "title": "📋 Activity Logs",
        "content": """
<h3>Activity Logs</h3>
<p>RCA Diagram Builder activity is logged to:</p>
<p><code>&lt;project_root&gt;/rca_diagram/logs/rca_diagram.log</code></p>
<p>Logs rotate at <strong>5 MB</strong> and keep <strong>7 backups</strong>.</p>
<ul>
  <li>Page loads and incident diagram loads</li>
  <li>Seed and reseed outcomes</li>
  <li>Diagram saves, including diagram type</li>
  <li>Word, PDF, PowerPoint, and ZIP exports</li>
  <li>Load, save, reseed, and rendering errors</li>
</ul>
""",
    },
    {
        "id": "troubleshoot",
        "title": "🔧 Troubleshooting",
        "content": """
<h3>Troubleshooting</h3>
<ul>
  <li><strong>Incident not found:</strong> verify the number exists in the RCA Report Generator's
      configured source data.</li>
  <li><strong>Generated content is incomplete:</strong> update the source RCA, then reseed only the
      affected diagram and review it before saving.</li>
  <li><strong>Download fails:</strong> load an incident first, then retry after the canvases finish
      rendering. Check the RCA Diagram module log for the underlying document-rendering error.</li>
</ul>
""",
    },
]


@rca_diagram_help_bp.route("/api/help/rca-diagram")
def rca_diagram_help_api():
    return jsonify({"module_title": "RCA Diagram Builder — Help", "topics": _TOPICS})
