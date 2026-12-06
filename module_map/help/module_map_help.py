from flask import Blueprint, jsonify

module_map_help_bp = Blueprint('module_map_help', __name__)

_TOPICS = [
    {
        'id':    'overview',
        'title': '📋 Overview',
        'content': '''
<h3>Module Map</h3>
<p>A static import-graph analyzer for the platform's own codebase. It parses every
first-party <code>.py</code> file under each registered module folder (plus
<code>common/</code>) and traces which ones are actually reachable from a real entry
point — the combined <code>app.py</code>, or a module's own standalone
<code>&lt;module&gt;/app.py</code> — versus orphaned/dead files left behind by
refactors.</p>
<p>No code is executed — files are parsed with Python's <code>ast</code> module, so
running a scan is always safe.</p>
'''
    },
    {
        'id':    'how-to-use',
        'title': '🚀 How to Use',
        'content': '''
<h3>Step-by-Step Guide</h3>
<ol>
  <li>Open Module Map and allow the initial repository scan to finish.</li>
  <li>Select a module from the left panel.</li>
  <li>Use the diagram to trace callers, files owned by the module, and external dependencies.</li>
  <li>Use the table and filters for precise file-level review.</li>
  <li>Inspect every red unused candidate before selecting it.</li>
  <li>Click <strong>Move to unused/</strong> only after confirming the file is not invoked outside
      the static import graph.</li>
</ol>
<p>Run or refresh the scan after code changes so the map reflects the current imports.</p>
'''
    },
    {
        'id':    'reading',
        'title': '🎨 Reading the Diagram',
        'content': '''
<h3>Reading the Diagram</h3>
<p>Pick a module from the left list. The diagram has three columns:</p>
<ul>
  <li><strong>Called From</strong> — other modules (or the combined app.py) that import
      into this module, grouped by owner</li>
  <li><strong><em>&lt;module name&gt;</em></strong> (middle) — this module's own files,
      colored green (used), red (unused candidate) or amber (couldn't be parsed — has a
      syntax error)</li>
  <li><strong>Depends On</strong> — other modules this module's files import from,
      grouped by owner</li>
</ul>
<p>Arrows point in the direction of the import (importer → imported file). Hover any box
to dim everything except its own connections — the lines are dense by default on modules
with lots of files. Use the zoom controls above the diagram, or the browser's own zoom, if
it's too small to read.</p>
<p>The table below the diagram is the same data in sortable/filterable rows — use it
for the actual review, the diagram is there to get oriented quickly.</p>
'''
    },
    {
        'id':    'confidence',
        'title': '⚠️ How reliable is "Unused"?',
        'content': '''
<h3>How reliable is "Unused"?</h3>
<p>The scan only sees <code>import</code> statements. It also checks for
<code>importlib.import_module()</code> / <code>__import__()</code> string-based dynamic
loading and flags any it finds — the platform currently has none, so every "unused"
result here is a real static-analysis finding, not a guess.</p>
<p>It does <strong>not</strong> know about a file being invoked as an external process
(<code>subprocess</code> launching a separate <code>python other.py</code>) — the
platform was checked by hand and has no such cross-file launches today, but if one gets
added later without an import statement, this tool won't see it. Always skim a file
before moving it, especially anything with "scraper", "driver", or "collector" in the
name.</p>
'''
    },
    {
        'id':    'cleanup',
        'title': '🧹 Moving Files to unused/',
        'content': '''
<h3>Moving Files to unused/</h3>
<p>Select unused rows and click <strong>Move to unused/</strong>. Before moving
anything, the server re-runs the full scan and only moves files still classified
unused at that moment — if you (or a teammate) fixed the import in the meantime, that
file is skipped automatically rather than moved incorrectly.</p>
<p>Files land at <code>unused/&lt;original relative path&gt;</code>, matching how past
cleanups were organized — nothing is deleted, so anything moved by mistake can be moved
back by hand.</p>
'''
    },
    {
        'id':    'results',
        'title': '📊 Results & Output',
        'content': '''
<h3>Results &amp; Output</h3>
<p>The scan returns a repository-wide dependency model and a per-module file table.</p>
<ul>
  <li><strong>Green</strong> — reachable from a registered application entry point</li>
  <li><strong>Red</strong> — unused candidate with no discovered import path</li>
  <li><strong>Amber</strong> — file could not be parsed and needs manual review</li>
  <li><strong>Called From / Depends On</strong> — cross-module import relationships</li>
</ul>
<p>No report file is generated. The only filesystem output occurs when you explicitly move
confirmed candidates to <code>unused/&lt;original relative path&gt;</code>.</p>
'''
    },
    {
        'id':    'logs',
        'title': '📋 Activity Logs',
        'content': '''
<h3>Activity Logs</h3>
<p>Module Map activity is logged to:</p>
<p><code>&lt;project_root&gt;/module_map/logs/module_map.log</code></p>
<p>Logs rotate at <strong>5 MB</strong> and keep <strong>7 backups</strong>.</p>
<ul>
  <li>Module Map page loads</li>
  <li>Files successfully moved into <code>unused/</code></li>
  <li>Server-side scan or move errors emitted by the application</li>
</ul>
'''
    },
    {
        'id':    'troubleshoot',
        'title': '🔧 Troubleshooting',
        'content': '''
<h3>Troubleshooting</h3>
<h4>❌ A module or file is missing</h4>
<p>Confirm it is inside a registered module folder or <code>common/</code>, uses a
<code>.py</code> extension, and refresh the scan after filesystem changes.</p>
<h4>❌ A file is amber</h4>
<p>The Python AST parser could not read it. Open the file, correct its syntax error, and rescan.</p>
<h4>❌ A used file appears red</h4>
<p>Check for subprocess execution, generated imports, plugin loading, or other runtime references
that static analysis cannot see. Do not move the file until those call paths are ruled out.</p>
<h4>❌ Move to unused/ skips a selection</h4>
<p>The server rescans immediately before moving. A file that became reachable is intentionally
skipped. Refresh the page to view its current classification.</p>
'''
    },
]


@module_map_help_bp.route('/api/help/module_map')
def module_map_help_api():
    return jsonify({
        'module_title': 'Module Map — Help',
        'topics':       _TOPICS,
    })
