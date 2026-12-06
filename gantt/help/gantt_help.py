from flask import Blueprint, jsonify

gantt_help_bp = Blueprint('gantt_help', __name__)

_TOPICS = [
    {
        'id':    'overview',
        'title': '📋 Overview',
        'content': '''
<h3>Gantt Chart</h3>
<p>The Gantt Chart lets you track day-by-day progress across all operational work items —
incidents, Azure bugs, PTC cases, integration failures, and support emails — in a single
scrollable timeline.</p>
<ul>
  <li><strong>Rows</strong> = individual work items grouped by category</li>
  <li><strong>Columns</strong> = calendar days (scroll left / right)</li>
  <li><strong>Colored bars</strong> = item is active on that day</li>
  <li><strong>💬 icon</strong> = a progress note exists for that day</li>
</ul>
<p>Click any day cell to add or view the daily progress note for that item.</p>
'''
    },
    {
        'id':    'how-to-use',
        'title': '🚀 How to Use',
        'content': '''
<h3>Step-by-Step Guide</h3>

<h4>Step 1 — Sync the current work queue</h4>
<p>The chart syncs when the page opens. To refresh it later, open the
<strong>Data Sources</strong> panel and click <strong>Sync Now</strong>. This imports current
ServiceNow incidents, vendor tickets, Azure work items, integration failures, and support emails.</p>

<h4>Step 2 — Narrow the chart</h4>
<p>Open <strong>Views &amp; Filters</strong> to choose the date range, sort order, categories,
and statuses. Use the owner and source-type panels when you need a smaller working set.</p>

<h4>Step 3 — Review or update an item</h4>
<p>Click an item's reference link to open its source record. Right-click the row to edit the
item, add today's note, mark it resolved, or delete it. You can also click any day cell to
record progress for that date.</p>

<h4>Step 4 — Prepare for the daily sync</h4>
<p>Open <strong>Sync Preview</strong> to review active items, their latest progress note,
and which items were updated today.</p>

<h4>Step 5 — Download a report</h4>
<p>Use <strong>Working Report</strong> for active work or <strong>Closed Report</strong> for
resolved items and their work-note history. Both downloads are Excel workbooks.</p>
'''
    },
    {
        'id':    'adding-items',
        'title': '➕ Adding Items',
        'content': '''
<h3>Adding Items</h3>
<p>Click <strong>Add Item</strong> in the toolbar or the <strong>+</strong> rail icon.</p>
<ul>
  <li><strong>Category</strong> — Incident/SNOW, Vendor Ticket, Azure Bug/User Story, Integration Failure, or Support Email</li>
  <li><strong>Title</strong> — Full description (e.g. <em>INC0001234 — Login broken</em>)</li>
  <li><strong>Ref #</strong> — Ticket or case number for quick reference</li>
  <li><strong>Status</strong> — Open / In Progress / On Hold / Resolved</li>
  <li><strong>Priority</strong> — P1 (critical) through P4 (low)</li>
  <li><strong>Start / End Date</strong> — Leave end blank for ongoing items</li>
</ul>
<p>Right-click any item row for quick actions: Edit, Add Today's Note, Mark Resolved, Delete.</p>
'''
    },
    {
        'id':    'daily-notes',
        'title': '💬 Daily Progress Notes',
        'content': '''
<h3>Daily Progress Notes</h3>
<p>Click any day cell to open the <strong>Progress Note</strong> dialog for that item and date.</p>
<ul>
  <li>Enter what happened — actions taken, findings, blockers, next steps</li>
  <li>Optionally set a <strong>status override</strong> for that specific day</li>
  <li>Previous notes for the same item appear at the bottom for context</li>
  <li>Use <strong>Ctrl+Enter</strong> to save quickly without closing</li>
  <li>Click <strong>Clear Note</strong> to remove an existing entry</li>
</ul>
<p>Days with notes show a 💬 icon and a stronger bar color. Hover any cell to preview the note text.</p>
'''
    },
    {
        'id':    'categories',
        'title': '🎨 Categories & Colors',
        'content': '''
<h3>Categories & Colors</h3>
<table style="width:100%;border-collapse:collapse;font-size:13px">
  <tr><td style="padding:6px 8px"><span style="display:inline-block;width:12px;height:12px;background:#c0392b;border-radius:2px;margin-right:6px;vertical-align:middle"></span><strong>Incidents / SNOW</strong></td><td style="padding:6px 8px;color:#555">ServiceNow tickets assigned to the team</td></tr>
  <tr><td style="padding:6px 8px"><span style="display:inline-block;width:12px;height:12px;background:#0d7377;border-radius:2px;margin-right:6px;vertical-align:middle"></span><strong>Vendor Tickets</strong></td><td style="padding:6px 8px;color:#555">PTC support cases raised against an incident</td></tr>
  <tr><td style="padding:6px 8px"><span style="display:inline-block;width:12px;height:12px;background:#1565c0;border-radius:2px;margin-right:6px;vertical-align:middle"></span><strong>Azure Bugs &amp; Stories</strong></td><td style="padding:6px 8px;color:#555">Active Azure DevOps bugs and user stories</td></tr>
  <tr><td style="padding:6px 8px"><span style="display:inline-block;width:12px;height:12px;background:#d68910;border-radius:2px;margin-right:6px;vertical-align:middle"></span><strong>Integration Failures</strong></td><td style="padding:6px 8px;color:#555">PROD integration / interface failures. The <strong>Ref #</strong> shown is the target system (e.g. RAPID, KOLA, SPIS) — the error text and any Windchill part number are on the line below it</td></tr>
  <tr><td style="padding:6px 8px"><span style="display:inline-block;width:12px;height:12px;background:#1e8449;border-radius:2px;margin-right:6px;vertical-align:middle"></span><strong>Support Emails</strong></td><td style="padding:6px 8px;color:#555">Emails requiring action or follow-up. The <strong>Ref #</strong> is the incident/vendor-ticket/Azure number pulled from the email subject when one is found, else the subject itself</td></tr>
</table>
<p style="margin-top:10px">Each category section is <strong>collapsible</strong> — click the header bar to expand or collapse a single one, or click <strong>Collapse All</strong> / <strong>Expand All</strong> at the top-right of the Category / Item column to toggle every section at once.</p>
'''
    },
    {
        'id':    'checklist',
        'title': '✅ Incident Checklist',
        'content': '''
<h3>Incident Checklist</h3>
<p>Every incident gets an auto-generated resolution checklist — Intake &amp; Triage &rarr; Diagnosis
&rarr; Resolution &rarr; Verification &rarr; Closure, plus a domain-specific add-on section
(Access, WTPart/Data, Workflow, Integration, Infra, Vendor Ticket, or Environment/Release).</p>
<ul>
  <li>The <strong>Checklist</strong> button appears in the Edit Item and Daily Progress dialogs
      only once the item's status is being set to (or already is) <strong>Resolved</strong> — it's
      a resolve-time artifact, not something you need open throughout an incident's life</li>
  <li>Each item is <strong>&#10003; Pass / &#10007; Fail / N/A</strong> plus an optional comment —
      click the active state again to reset it to pending</li>
  <li>A built-in item stays editable through the day it was last touched, then locks the next day;
      a custom item follows the same rule (it does <em>not</em> lock instantly on first touch)</li>
  <li>Once the parent incident is <strong>Resolved</strong>, the whole checklist locks for everyone
      except admins</li>
</ul>
<p><strong>Restrictions:</strong> only an <strong>admin</strong> account can edit a locked item, use
the <strong>↺ Reset</strong> button (clears an item's state/comment — meant for correcting another
user's mistake), or delete a locked custom item. A non-committed custom item (still pending, no
comment) can always be deleted by anyone, admin or not.</p>
'''
    },
    {
        'id':    'closure',
        'title': '📦 Closing an Incident',
        'content': '''
<h3>Closing an Incident</h3>
<p>Setting a <strong>SNOW incident</strong>'s status to <strong>Resolved</strong> — from the Daily
Progress dialog, the Edit Item dialog, or right-click &rarr; Mark Resolved — opens the
<strong>Close Incident</strong> dialog instead of saving immediately.</p>
<ul>
  <li>It lists the vendor tickets, Azure bugs/stories, and support emails automatically linked to
      this incident (via the incident's own SNOW notes and matching reference numbers), which will
      be auto-resolved together with it</li>
  <li>The current checklist completion is shown for reference — it does <em>not</em> block closing</li>
  <li>You can optionally attach a closure deck — <strong>.ppt / .pptx only</strong></li>
  <li><strong>Close &amp; Generate Report</strong> builds an RCA Word doc, a checklist Excel export,
      and an incident-scoped Gantt Excel report, zips them together with any attachment, and
      downloads the zip automatically — named
      <code>IncidentNumber_DDMMMYYYY_HHMMSS.zip</code>, with each file inside named
      <code>incidentnumber_rca/checklist/gantt_DDMMMYYYY_HHMMSS.ext</code></li>
  <li>Only after the report generates successfully does the incident (and its linked items) actually
      get marked Resolved</li>
</ul>
<p><strong>Restrictions:</strong> this flow only applies to <strong>Incidents / SNOW</strong> items —
Vendor Tickets, Azure Bugs &amp; Stories, Integration Failures, and Support Emails still resolve the
plain way, no report/zip. Auto-resolving linked items is a <strong>local status change only</strong> —
nothing is written back to the real Azure DevOps, PTC, or ServiceNow systems.</p>
<p><strong>Known limitation:</strong> the RCA text is auto-generated from the incident's SNOW notes
using simple sentence classification — review it before relying on it, it can occasionally
mischaracterize the root cause or resolution.</p>
'''
    },
    {
        'id':    'sync-prep',
        'title': '📅 Sync Prep',
        'content': '''
<h3>Sync Prep Panel</h3>
<p>Click the <strong>calendar</strong> rail icon to open the Sync Preview panel.</p>
<p>It lists all <em>open, in-progress, and on-hold</em> items — exactly what you need to discuss
in the next daily sync-up call, along with the latest progress note for each item.</p>
<p>Items that were updated today are marked <strong style="color:#16a34a">✓ Updated today</strong>
so you can see at a glance what's been progressed.</p>
'''
    },
    {
        'id':    'results',
        'title': '📊 Results & Output',
        'content': '''
<h3>Results &amp; Output</h3>

<h4>Chart results</h4>
<p>The main chart groups matching items by category. Each row shows the item title,
reference, status, priority, owner, active date range, and daily progress across the timeline.</p>
<ul>
  <li>Category colors identify the source of each work item</li>
  <li>Status styling distinguishes open, in-progress, on-hold, and resolved work</li>
  <li>A progress marker indicates that a daily note exists; hover or open the cell to read it</li>
  <li>The subtitle reports how many items are visible after filters are applied</li>
</ul>

<h4>Saved data</h4>
<p>Item details and daily progress are saved in
<code>&lt;project_root&gt;/data/history/gantt_data.json</code>. A source sync refreshes
auto-synced records while preserving manually created items.</p>

<h4>Excel output</h4>
<ul>
  <li><strong>Working Report</strong> — active items in <strong>Gantt Chart</strong>,
      <strong>Daily Comments</strong>, and <strong>Sync Prep</strong> sheets</li>
  <li><strong>Closed Report</strong> — resolved items in <strong>Closed Items</strong> and
      <strong>Work Notes Log</strong> sheets</li>
</ul>
<p>Downloads use the Ops Platform report suffix <code>DDMonYYYY_HHMMIST</code>,
for example <code>gantt_working_report_09Nov2026_1425IST.xlsx</code>.</p>
'''
    },
    {
        'id':    'export',
        'title': '⬇ Export to Excel',
        'content': '''
<h3>Export Gantt to Excel</h3>
<p>Click <strong>Export Gantt</strong> in the toolbar to download a fully formatted Excel workbook with three sheets:</p>
<ul>
  <li><strong>Gantt Chart</strong> — Color-coded timeline bars per item, frozen panes, category group headers</li>
  <li><strong>Daily Comments</strong> — All progress notes sorted by date newest-first, with full item context</li>
  <li><strong>Sync Prep</strong> — Active items with days-open count and their latest update note</li>
</ul>
<p>The workbook uses <em>Segoe UI</em> fonts and the same color scheme as the web view.
Today's column is highlighted in amber; weekends appear in gray.</p>
<p>For Integration Failure rows, the <strong>Item/Title</strong> column prefixes the Windchill part
number onto the error text (there's no separate part-number column) — the <strong>Ref #</strong>
column stays just the target system name.</p>
'''
    },
    {
        'id':    'filters',
        'title': '🔍 Filters & Date Range',
        'content': '''
<h3>Filters & Date Range</h3>
<p>Click the <strong>bar-chart</strong> rail icon to open the Views &amp; Filters panel.</p>
<ul>
  <li><strong>Days before/after today</strong> — Adjust how many days the timeline shows on each side</li>
  <li><strong>Category Filter</strong> — Show/hide individual categories</li>
  <li><strong>Status Filter</strong> — Show/hide Open, In Progress, On Hold, and Resolved items</li>
  <li><strong>Jump to Today</strong> — Scroll the timeline to center on the current date</li>
</ul>
<p>Filters are applied in real time without reloading data.</p>
'''
    },
    {
        'id':    'logs',
        'title': '📋 Activity Logs',
        'content': '''
<h3>Activity Logs</h3>
<p>Gantt server-side activity is logged to:</p>
<p><code>&lt;project_root&gt;/gantt/logs/gantt.log</code></p>
<p>Log files rotate at <strong>5 MB</strong> and keep <strong>7 backups</strong>.</p>
<h4>What is logged</h4>
<ul>
  <li>Gantt page loads</li>
  <li>Source-sync counts, status updates, field refreshes, and stale-item reconciliation</li>
  <li>Source loading or lookup warnings and failures</li>
  <li>Closed-report export counts</li>
  <li>Server-side errors with tracebacks where available</li>
</ul>
<p>Use the platform's <strong>Event Viewer</strong> or open this file directly when diagnosing
sync and source-data problems.</p>
'''
    },
    {
        'id':    'troubleshoot',
        'title': '🔧 Troubleshooting',
        'content': '''
<h3>Troubleshooting</h3>

<h4>❌ The chart is empty or items are missing</h4>
<p>Open <strong>Data Sources</strong> and click <strong>Sync Now</strong>, then clear category,
status, owner, and source-type filters. Also widen the displayed date range. If the item is still
missing, check <code>gantt.log</code> for a source-loader warning.</p>

<h4>❌ Sync completes but a source does not update</h4>
<p>Confirm that the source data file or upstream collector is available and current. Synced
categories only include records that meet the configured team, status, and date-window rules;
review the sync counts and warnings in <code>gantt.log</code>.</p>

<h4>❌ A progress note cannot be edited</h4>
<p>Non-admin users cannot change a note after the day on which it was last saved. Resolved items
are also locked. Ask an administrator to make the correction when the dialog reports a lock.</p>

<h4>❌ Resolving an incident opens the closure dialog</h4>
<p>This is expected for ServiceNow incidents. Complete the closure flow to generate the report
package and resolve linked local items. Other categories use the normal resolve action.</p>

<h4>❌ An Excel download fails</h4>
<p>Retry after refreshing the page. If the server reports that <code>openpyxl</code> is missing,
install the project requirements. For other failures, check <code>gantt.log</code> and confirm the
server can read <code>data/history/gantt_data.json</code>.</p>
'''
    },
]


@gantt_help_bp.route('/api/help/gantt')
def gantt_help_api():
    return jsonify({
        'module_title': 'Gantt Chart — Help',
        'topics':       _TOPICS,
    })
