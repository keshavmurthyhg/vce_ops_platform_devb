from flask import Blueprint, jsonify

leave_tracker_help_bp = Blueprint('leave_tracker_help', __name__)

_TOPICS = [
    {
        'id':    'overview',
        'title': '📋 Overview',
        'content': '''
<h3>Leave Tracker</h3>
<p>A year-on-year replacement for the team's Excel leave sheets — tracks each team member's working
hours, their planned/sick/comp-off/away leave, and the org's Restricted Holiday (RH) / Company
Holiday (CH) calendar, all in one place.</p>
<p>There is no live Microsoft Teams/presence integration here — "away &gt; 2hr" is a self-reported
leave type you log manually, not something auto-detected from Teams status.</p>
'''
    },
    {
        'id':    'team-tracker',
        'title': '🗓️ Team Tracker',
        'content': '''
<h3>Team Tracker tab</h3>
<p>The primary year-on-year calendar — one row per active team member, one column per month, day
numbers tagged by leave type (Sick / Comp / RH / CH / Away, or untagged for a plain planned day).
Half-day entries show <code>(0.5)</code>. Click any day chip to edit or delete that entry. Switch the
year dropdown at top-right to view a different year's data.</p>
'''
    },
    {
        'id':    'ledger',
        'title': '📒 My Leave Ledger',
        'content': '''
<h3>My Leave Ledger tab</h3>
<p>Pick a team member to see their personal planned/sick/comp-off/away history for the selected
year, with a running total — this mirrors the old "Earned Leave Tracker" sheet. Restricted and
Company Holidays are intentionally excluded here since those come out of the org calendar, not an
individual's own leave quota; see the Holiday Calendar tab for those.</p>
'''
    },
    {
        'id':    'holiday-calendar',
        'title': '🏢 Holiday Calendar',
        'content': '''
<h3>Holiday Calendar tab</h3>
<p>The org-wide Restricted Holiday (RH) and Company Holiday (CH) reference dates per location
(Bang/Pune) and year — independent of any one person. Use the edit form at the bottom to update the
comma-separated date lists for the selected year/location.</p>
<p>Only 2026 was fully transcribed from the source screenshots when this module was seeded; 2022–2025
carry the correct yearly totals but the exact dates weren't legible in the source image and are left
blank for you to fill in.</p>
'''
    },
    {
        'id':    'manage-team',
        'title': '👥 Manage Team',
        'content': '''
<h3>Manage Team</h3>
<p>Add a new team member (name, support group, and their starting working hours) or edit an existing
one. A schedule change is <strong>added</strong> as a new "working hours" entry with its own
effective start date rather than overwriting the old one — so past weeks keep whatever hours were
actually in effect at the time. Deactivating a member hides them from the Team Tracker grid without
deleting their leave history.</p>
'''
    },
    {
        'id':    'adding-leave',
        'title': '➕ Adding a Leave Entry',
        'content': '''
<h3>Adding a Leave Entry</h3>
<ul>
  <li>Click <strong>+ Add Leave</strong>, pick the team member, leave type, and date (or a date
      range — every weekday in the range gets its own entry)</li>
  <li><strong>Hours</strong> defaults to 1 (full day); use 0.5 for a half day, or the actual number
      of hours for an <strong>Away &gt; 2hr</strong> entry (must be more than 2 hours — shorter
      absences during working hours don't need logging)</li>
</ul>
'''
    },
    {
        'id':    'troubleshooting',
        'title': '🛠️ Troubleshooting',
        'content': '''
<h3>Troubleshooting</h3>
<ul>
  <li><strong>A new module tile/page 403s</strong> — new modules aren't auto-granted to existing
      accounts; an admin needs to grant "Leave Tracker" access via Admin &gt; Manage Users (or the
      account's role defaults)</li>
  <li><strong>Server logs</strong> — check <code>leave_tracker/logs/leave_tracker.log</code></li>
</ul>
'''
    },
]


@leave_tracker_help_bp.route('/api/help/leave_tracker')
def leave_tracker_help_api():
    return jsonify({
        'module_title': 'Leave Tracker — Help',
        'topics':       _TOPICS,
    })
