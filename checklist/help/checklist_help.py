from flask import Blueprint, jsonify

checklist_help_bp = Blueprint('checklist_help', __name__)

_TOPICS = [
    {
        'id':    'overview',
        'title': '📋 Overview',
        'content': '''
<h3>Incident Checklists</h3>
<p>Auto-generates a structured resolution checklist for any incident — a fixed set of
<strong>Intake &amp; Triage &rarr; Diagnosis &rarr; Resolution &rarr; Verification &rarr; Closure</strong>
steps, plus a domain-specific add-on section (Access, WTPart/Data, Workflow, Integration, Infra,
Vendor Ticket, or Environment/Release) picked automatically from the incident's category/title.</p>
<p>This page is a standalone preview against incidents currently active in the Gantt chart. The same
checklist is also reachable directly from the Gantt Chart's Edit Item / Daily Progress dialogs once
an item's status is being set to (or already is) Resolved — see the Gantt Chart help's "Incident
Checklist" and "Closing an Incident" topics for how it fits into the resolve/closure flow there.</p>
'''
    },
    {
        'id':    'how-to-use',
        'title': '🚀 How to Use',
        'content': '''
<h3>Using a Checklist</h3>
<ul>
  <li>Click <strong>Checklist</strong> next to an incident to auto-generate (first time) or
      re-open its checklist</li>
  <li>Each item has three states — click <strong>&#10003; Pass</strong>, <strong>&#10007; Fail</strong>,
      or <strong>N/A</strong>; clicking the active state again resets it back to pending</li>
  <li>Add a free-text <strong>comment</strong> on any item — it saves automatically when you click
      away from the field</li>
  <li>The domain selector at the top lets you change the incident's type, which swaps out the
      domain add-on section — core sections and any custom items keep their existing state</li>
</ul>
'''
    },
    {
        'id':    'results',
        'title': '📊 Results & Output',
        'content': '''
<h3>Results &amp; Output</h3>
<p>Each incident checklist contains the standard resolution sections, a domain-specific section,
and any custom checks. Every row records a state of <strong>Pending</strong>,
<strong>Pass</strong>, <strong>Fail</strong>, or <strong>N/A</strong>, plus an optional comment.</p>
<p>Checklist state is saved in
<code>&lt;project_root&gt;/data/history/checklists.json</code> and reopens with the incident. The
Gantt incident-closure workflow can include the completed checklist in its generated closure
package.</p>
<p>The standalone page is a working preview of incidents currently active in Gantt; it does not
create a separate download by itself.</p>
'''
    },
    {
        'id':    'custom-items',
        'title': '➕ Custom Items',
        'content': '''
<h3>Custom Items</h3>
<p>Use the <strong>Add</strong> field at the bottom of the checklist to append a one-off check
that isn't part of the standard template — useful for incident-specific steps.</p>
<ul>
  <li>Custom items appear in their own <strong>Custom Checks</strong> section</li>
  <li>Only custom items can be deleted; the standard template items are fixed</li>
  <li>A custom item follows the same lock rule as built-in items — editable through the day it was
      last touched, then locked from the next day on (it does <em>not</em> lock the instant you
      touch it)</li>
</ul>
'''
    },
    {
        'id':    'locking',
        'title': '🔒 Locking & Admin Reset',
        'content': '''
<h3>Locking &amp; Admin Reset</h3>
<ul>
  <li>An item counts as "committed" once it has a non-pending state or a comment — from that point
      it stays editable only through the rest of that same calendar day, then locks</li>
  <li>Once the parent incident is marked <strong>Resolved</strong>, the entire checklist locks for
      everyone except admins</li>
  <li>An <strong>admin</strong> account can always edit any item, regardless of lock state</li>
  <li>The <strong>↺ Reset</strong> button (admin-only, shown on any committed item) clears an item's
      state and comment back to pending — use it to correct another user's mistake instead of
      fighting the locked fields directly</li>
  <li>A custom item that's still pending (untouched) can be deleted by anyone; a locked/committed
      custom item can only be deleted by an admin</li>
</ul>
'''
    },
    {
        'id':    'domain-types',
        'title': '🗂️ Domain Types',
        'content': '''
<h3>Domain Types</h3>
<p>The incident's category/title is matched against keywords to guess a domain automatically
(e.g. "login/SSO" &rarr; Access, "workflow/robot" &rarr; Workflow), falling back to General if
nothing matches. You can always override the guess from the dropdown.</p>
<table style="width:100%;border-collapse:collapse;font-size:13px">
  <tr><td style="padding:6px 8px"><strong>Access / Security</strong></td><td style="padding:6px 8px;color:#555">LDAP/SSO sync, group/role access, lockouts</td></tr>
  <tr><td style="padding:6px 8px"><strong>WTPart / WTDocument / CAD Data</strong></td><td style="padding:6px 8px;color:#555">Checkout/checkin, revision/lifecycle, CAD worker queue, BOM integrity</td></tr>
  <tr><td style="padding:6px 8px"><strong>Workflow</strong></td><td style="padding:6px 8px;color:#555">Instance status, participant/role, escalation, template config</td></tr>
  <tr><td style="padding:6px 8px"><strong>Integration</strong></td><td style="padding:6px 8px;color:#555">ERP/MES/ThingWorx/GTX queue, mapping config, end-to-end retest</td></tr>
  <tr><td style="padding:6px 8px"><strong>Batch / Index / Infra</strong></td><td style="padding:6px 8px;color:#555">Method server/queue, index/search health, scheduled jobs, DB pool</td></tr>
  <tr><td style="padding:6px 8px"><strong>Vendor (PTC) Ticket</strong></td><td style="padding:6px 8px;color:#555">PTC case tracking, severity alignment, patch validation</td></tr>
  <tr><td style="padding:6px 8px"><strong>Environment / Release</strong></td><td style="padding:6px 8px;color:#555">Test/stage validation, downstream impact, rollback plan</td></tr>
</table>
'''
    },
    {
        'id':    'logs',
        'title': '📝 Activity Logs',
        'content': '''
<h3>Activity Logs</h3>
<p>Server-side actions are logged to <code>checklist/logs/checklist.log</code> (rotates at 5MB,
7 backups kept):</p>
<ul>
  <li>Page loads</li>
  <li>Domain type changes, and unknown-type requests rejected</li>
  <li>Item added, updated (state/comment), or deleted — with the checklist/item identifiers</li>
</ul>
'''
    },
    {
        'id':    'troubleshoot',
        'title': '🛠️ Troubleshooting',
        'content': '''
<h3>Troubleshooting</h3>
<ul>
  <li><strong>No active incidents listed</strong> — this page only shows non-resolved items
      currently tracked in the Gantt chart's <code>gantt_data.json</code></li>
  <li><strong>Checklist won't open</strong> — check <code>checklist/logs/checklist.log</code> for
      the failed request</li>
  <li><strong>Can't delete an item</strong> — only custom (manually added) items can be deleted;
      standard template items are fixed by design. A <em>locked</em> custom item needs an admin
      to delete it — see "Locking &amp; Admin Reset"</li>
  <li><strong>An item looks permanently stuck / an admin can't fix it</strong> — first confirm the
      logged-in account's role is actually <code>admin</code> in Preferences; only real admin
      accounts bypass the lock, regardless of what module access they otherwise have</li>
</ul>
'''
    },
]


@checklist_help_bp.route('/api/help/checklist')
def checklist_help_api():
    return jsonify({
        'module_title': 'Incident Checklists — Help',
        'topics':       _TOPICS,
    })
