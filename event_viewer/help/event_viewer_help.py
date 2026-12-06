from flask import Blueprint, jsonify

event_viewer_help_bp = Blueprint('event_viewer_help', __name__)

_TOPICS = [
    {
        'id':    'overview',
        'title': '📋 Overview',
        'content': '''
<h3>Event Viewer</h3>
<p>Searches and filters the activity logs every module already writes to
<code>&lt;module&gt;/logs/&lt;name&gt;.log</code> — one place to see what happened, when,
by which user account, and on which machine, across the whole platform or a single module.</p>
<p>Looking for the browser-based Windchill MethodServer log4j parser instead? That's a
different tool — see <strong>Log Analyzer</strong>.</p>
'''
    },
    {
        'id':    'how-to-use',
        'title': '🚀 How to Use',
        'content': '''
<h3>Step-by-Step Guide</h3>
<ol>
  <li>Select one or more modules, or leave the selector empty to search all logs.</li>
  <li>Choose the levels and optional user, machine, keyword, and date filters.</li>
  <li>Enable <strong>Include archived logs</strong> when older rotated entries are needed.</li>
  <li>Run the search and inspect the matching rows and expanded messages.</li>
  <li>Download the filtered result as CSV or plain text when it needs to be shared.</li>
</ol>
'''
    },
    {
        'id':    'searching',
        'title': '🔍 Searching & Filtering',
        'content': '''
<h3>Searching &amp; Filtering</h3>
<ul>
  <li><strong>Modules</strong> — leave empty for "All Modules", or pick one or more from the
      selector to narrow the results</li>
  <li><strong>Level</strong> — toggle DEBUG / INFO / WARNING / ERROR / CRITICAL</li>
  <li><strong>User / Machine</strong> — filters on the OS account and hostname that produced
      the line (see "User &amp; Machine" below)</li>
  <li><strong>Keyword</strong> — matches anywhere in the message text</li>
  <li><strong>Date range</strong> — restricts to a start/end timestamp</li>
  <li><strong>Include archived logs</strong> — off by default (searches only the live
      <code>.log</code> file); switch on to also search rotated backups
      (<code>.log.1</code>&ndash;<code>.log.7</code>)</li>
</ul>
'''
    },
    {
        'id':    'user-machine',
        'title': '🖥️ User & Machine',
        'content': '''
<h3>User &amp; Machine</h3>
<p>This app has no login system, so "User" and "Machine" identify the OS account and hostname
of whichever computer ran the Flask process that produced the log line — not a per-request
identity. Log lines written before this feature shipped won't have a user/machine value and
display blank.</p>
'''
    },
    {
        'id':    'results',
        'title': '📊 Results & Output',
        'content': '''
<h3>Results &amp; Output</h3>
<p>Each result contains the event timestamp, severity, module, OS user, machine, and message.
Continuation lines such as tracebacks remain attached to the originating event.</p>
<p>The displayed count and table reflect all active filters. Export downloads the same filtered
result as:</p>
<ul>
  <li><strong>CSV</strong> — structured columns for sorting or analysis</li>
  <li><strong>Text</strong> — readable log-style lines for tickets or troubleshooting notes</li>
</ul>
'''
    },
    {
        'id':    'logs',
        'title': '📋 Activity Logs',
        'content': '''
<h3>Activity Logs</h3>
<p>Event Viewer reads each module's rotating log files from
<code>&lt;project_root&gt;/&lt;module&gt;/logs/</code>. Live files end in <code>.log</code> and archived
backups use <code>.log.1</code> through <code>.log.7</code>.</p>
<p>Event Viewer's own activity is logged to
<code>&lt;project_root&gt;/event_viewer/logs/event_viewer.log</code>, including page loads and export
format, row count, and active filters. Logs rotate at <strong>5 MB</strong> with
<strong>7 backups</strong>.</p>
'''
    },
    {
        'id':    'troubleshoot',
        'title': '🛠️ Troubleshooting',
        'content': '''
<h3>Troubleshooting</h3>
<ul>
  <li><strong>A module is missing from the list</strong> — it hasn't written any log entries
      yet (its <code>logs/</code> folder is created on first use)</li>
  <li><strong>User/Machine columns are blank</strong> — those lines were written before this
      feature shipped; new entries will populate correctly</li>
  <li><strong>A traceback shows as one long message</strong> — that's intentional; multi-line
      entries (e.g. from an error with <code>exc_info=True</code>) are kept together instead
      of being split into separate rows</li>
</ul>
'''
    },
]


@event_viewer_help_bp.route('/api/help/event_viewer')
def event_viewer_help_api():
    return jsonify({
        'module_title': 'Event Viewer — Help',
        'topics':       _TOPICS,
    })
