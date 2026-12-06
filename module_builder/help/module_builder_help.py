from flask import Blueprint, jsonify

module_builder_help_bp = Blueprint('module_builder_help', __name__)

_TOPICS = [
    {
        'id': 'overview',
        'title': '📋 Overview',
        'content': '''
<h3>Module Builder</h3>
<p>A form-driven wizard for scaffolding a brand-new ops-platform module — a folder with
<code>routes.py</code>, a service module, <code>help.py</code>, CSS/JS, an HTML page and (optionally)
a standalone <code>app.py</code> runner — generated from this platform's own conventions instead of
copy-pasting an existing module by hand.</p>
<p><strong>DEV-only tool.</strong> It writes new source files and edits <code>app.py</code> /
<code>common/home_tiles.py</code> directly, so it's deliberately not shipped to TEST/PROD — same
treatment as Data Rehost and Release Manager.</p>
'''
    },
    {
        'id': 'basic-info',
        'title': '1️⃣ Basic Info',
        'content': '''
<h3>Basic Info</h3>
<ul>
  <li><strong>Title</strong> — the display name shown on its home tile and page header.</li>
  <li><strong>Module id</strong> — auto-derived from the title, editable; must be a valid
      lowercase/underscore identifier and not collide with an existing module folder or
      <code>HOME_TILES</code> id.</li>
  <li><strong>Icon / color / category</strong> — feed straight into the generated
      <code>HOME_TILES</code> entry.</li>
  <li><strong>Port</strong> — pre-filled with the next free standalone port found in
      <code>app.py</code>, editable.</li>
</ul>
'''
    },
    {
        'id': 'files-backend',
        'title': '2️⃣ Files & Backend',
        'content': '''
<h3>Files &amp; Backend</h3>
<p>Choose which optional pieces to generate: a service module under <code>module/</code>, the
<code>help.py</code> "?" flyout blueprint, and a standalone <code>app.py</code> runner. You can also
link the new module to one or more existing modules — this adds a reference comment in the service
module and a quick-link button on the page.</p>
'''
    },
    {
        'id': 'ui-components',
        'title': '3️⃣ UI Components',
        'content': '''
<h3>UI Components</h3>
<p>Configure the page pieces most modules need, all drawn from the platform's shared design
system: a sortable/paginated table (<code>.vce-table</code>), KPI or content cards, chips, one or
more fly-rail icon + panel pairs, toolbar buttons (upload/download/search/custom), toggle switches
(<code>.toggle-switch</code>), and a Module Settings TOC entry.</p>
'''
    },
    {
        'id': 'review-generate',
        'title': '4️⃣ Review & Generate',
        'content': '''
<h3>Review &amp; Generate</h3>
<p>Shows every generated file plus the exact diff that will be applied to <code>app.py</code> and
<code>common/home_tiles.py</code>. Nothing is written until you type the module id to confirm and
click Create.</p>
<p><strong>After creating a module, restart the dev server</strong> (<code>python app.py</code>) —
Flask blueprint registration can't hot-reload. Granting non-admin users access to the new module is
a separate manual step in Admin &gt; Manage Users.</p>
'''
    },
    {
        'id': 'troubleshooting',
        'title': '🔧 Troubleshooting',
        'content': '''
<h3>Troubleshooting</h3>
<ul>
  <li><strong>New tile doesn't show up</strong> — restart the app; blueprint registration only
      happens at import time.</li>
  <li><strong>"Module id already exists"</strong> — pick a different id; the check looks at
      existing folders and <code>HOME_TILES</code> entries.</li>
  <li><strong>app.py / home_tiles.py diff looks wrong</strong> — the patcher anchors on this
      repo's current section-comment markers; if those files have since been restructured, the
      diff preview will show a warning instead of a silently-broken insertion.</li>
</ul>
'''
    },
    {
        'id': 'visual-builder',
        'title': 'Visual Canvas & Data',
        'content': '''
<h3>Visual Canvas</h3>
<p>Build the page on a 12-column canvas. Add components, drag them to a new grid position, and resize
them with the component handles. The live preview updates in the browser before any source files are
written, so layout changes can be checked throughout the wizard.</p>
<h3>Data Sources</h3>
<p>Bind supported components to uploaded/sample files or URL-backed data. The builder reads sample
rows to populate the preview and generated binding configuration; verify column names and sample
types before generating.</p>
<h3>Formatting and formulas</h3>
<p>Table columns support formatting presets. Derived values use the builder's restricted formula
engine rather than arbitrary Python or JavaScript. Invalid field references and unsupported
expressions are reported in the preview so they can be corrected before generation.</p>
'''
    },
]


@module_builder_help_bp.route('/api/help/module-builder')
def module_builder_help_api():
    return jsonify({
        'module_title': 'Module Builder — Help',
        'topics': _TOPICS,
    })
