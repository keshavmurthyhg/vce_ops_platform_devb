# =============================================================================
#  COMMAND CENTER — HELP CONTENT API
#  command_center/help/command_center_help.py
#
#  Register in app.py:
#      from command_center.help.command_center_help import command_center_help_bp
#      app.register_blueprint(command_center_help_bp)
# =============================================================================

from flask import Blueprint, jsonify

command_center_help_bp = Blueprint("command_center_help", __name__)

_COMMAND_CENTER_HELP_TOPICS = [
    # ── 1. OVERVIEW ──────────────────────────────────────────────────────────
    {
        "id":    "overview",
        "title": "📋 Overview",
        "content": """
<h3>Command Center</h3>
<p>Command Center is a cross-tool rollup: it pulls SNOW incidents, Azure DevOps
bugs &amp; user stories, PTC cases, Outlook support mail, and PROD Windchill
integration failures into one <strong>Unified Work Queue</strong>, one
<strong>Team Command Board</strong> (Kanban, now editable — see below), and
one KPI strip — so you don't have to open Operations Center, Azure DevOps,
PTC, Outlook and Windchill Monitoring separately to see where things stand.</p>
<p>It does not collect or own any data itself — every number and row comes
from the same loaders Operations Center and Windchill Monitoring already
use, read fresh on every request (the one exception: manually moving/
cancelling a Team Board card, which <em>is</em> Command Center's own data —
see Team Command Board below).</p>
<ul>
  <li><strong>Dashboard tab</strong> — KPI strip (Operations Center parity) +
      Windchill Monitoring KPI strip + the filterable Unified Work Queue table</li>
  <li><strong>Team Board tab</strong> — the same queue grouped into
      Backlog / Active / Blocked / Resolved columns, click any card for full
      details and to move/cancel it</li>
</ul>
<p>Command Center also drives a background alert/digest system (PROD
integration-failure alerts, stuck-job/checkout-backlog alerts, a daily
aging-support-mail alert, and daily/monthly email digests) — see
<strong>Alerts &amp; Digests</strong> below for what each one does and when
it fires.</p>
""",
    },

    # ── 2. LOADING EXPERIENCE ────────────────────────────────────────────────
    {
        "id":    "loading-experience",
        "title": "⏳ Loading Experience",
        "content": """
<h3>Loading Experience</h3>
<p>While Command Center gathers the full cross-system queue, the table area
shows a guided slider instead of an empty grid. The slides are grouped into
<strong>KPI Overview</strong>, <strong>Work Queue Table</strong>, and
<strong>Team Board</strong> tips. Use the dots to choose a slide; hovering or
clicking the slider pauses playback.</p>
<p>Users with <code>full_control</code> can open the left-side
<strong>Loading Experience</strong> panel to edit the heading, pinned message,
slide text, slide groups, and display duration. One to twenty non-empty slides
are supported, and the duration can be set from 3 to 20 seconds. Reset restores
the built-in values in the form; select Save to apply them.</p>
<p>The loading message is informational. Data continues loading in the
background, and the slider is replaced automatically when the queue is ready.</p>
""",
    },

    {
        # Section 3
        "id":    "kpis",
        "title": "🔢 KPI Strip",
        "content": """
<h3>Two KPI Rows</h3>
<h4>Row 1 — Operations work</h4>
<p>Open Incidents, Critical Incidents, Azure Bugs, User Stories, Support
Emails, Integration Failures and PTC Cases. The counts are built from the same
deduplicated, all-time rows used by the Work Queue: tracker items use the
configured active/resolved rules, Support Emails require an "Action Required"
category, and PROD Integration Failures use the last seven days. Repeated
snapshots of the same support-mail thread on the same calendar day count once.</p>

<h4>Row 2 — Windchill Monitoring parity</h4>
<p>Integration Failures, Active WVS Jobs, Worker Nodes, Cadadmin Checked Out,
Failed ESI Transaction, Pending ESI Transaction, and ONR Doc Cache Update —
read from the same persisted tracker data and custom filters as Windchill
Monitoring, without triggering live Selenium automation. Counts represent the
rule printed under each tile; ONR displays the age of its latest cached update.</p>

<h4>Clicking a KPI tile</h4>
<p>Every tile is clickable. Row 1 tiles filter the all-time Work Queue; Row 2
tiles switch the shared grid to the corresponding Windchill Monitoring tracker
and adjust its column labels. The tile's printed time rule is applied
automatically. Click the active tile again to clear it and return to the normal
queue.</p>

<h4>Dashboard data ranges</h4>
<p>Admins and users with Full Control can open <strong>Module Settings → Dashboard Data
Ranges</strong>. Keep a tracker on <strong>Default</strong> to reproduce the built-in behavior, or
enable its manual override and set separate <strong>KPI days</strong> and <strong>Mini-card
days</strong>. Enter <code>0</code> for all available data. Overrides are available independently for
ServiceNow Incidents, Azure Bugs, Azure User Stories, Support Emails, Integration Failures, and PTC
Cases; saving reloads the KPI summary, Work Queue, and Team Board.</p>
""",
    },

    # ── 4. UNIFIED WORK QUEUE ────────────────────────────────────────────────
    {
        "id":    "queue",
        "title": "📑 Unified Work Queue",
        "content": """
<h3>The Table</h3>
<p>Columns: Type, ID (clickable — opens the source record in SNOW / Azure
DevOps / PTC), Title, Owner, Status, Created By, Created Date. Source isn't
shown as a column (use the source buttons instead) to leave room for Title.
All columns are center-aligned except Title.</p>
<p>Five operations sources feed this table: <strong>SNOW</strong>, <strong>ADO</strong>
(Bugs + User Stories), <strong>PTC</strong>, <strong>Outlook</strong>
(support mail), and <strong>Windchill</strong> — PROD-environment
integration failures only (non-PROD failures aren't tracked here at all;
they're not alerted on either — see Alerts &amp; Digests). Windchill rows
have no linkable source URL and no real "person" — the Team (default)
person filter doesn't apply to them.</p>
<p>Windchill Monitoring KPI click-throughs reuse this grid for seven native
tracker views. In that mode the headings change to Tracker, Record, Details,
Node / Target, Status / State, Metadata, and Timestamp. Clear the selected KPI
to restore the operations queue.</p>

<h4>Filters</h4>
<ul>
  <li><strong>Source buttons</strong> (All / ADO / Outlook / PTC / SNOW /
      Windchill — only sources with at least one row show a button) —
      switching sources resets Status and Person back to their Active/Team
      defaults, so you always land on a clean view of that source rather
      than whatever was left selected from browsing a different one.</li>
  <li><strong>Status</strong> — "Active (default)" means "not Resolved":
      excludes closed/resolved/cancelled/completed/forwarded-etc. work,
      keeps everything else (including Blocked/Awaiting items — they're
      still open, just waiting on someone else). Outlook is special-cased
      because its status is really a free-form Categories tag bag, not a
      clean single value — matched by keyword instead of exact value, and
      per-source Active keywords are configurable (see Data Limits).</li>
  <li><strong>Person</strong> — "Team (default)" matches the Team Roster
      set in Data Limits (⚙️ Module Settings → 🎚️ Data Limits) — Assigned To
      for SNOW, Created By everywhere else. Individual names and "Everyone"
      are also selectable. Windchill rows always pass this filter — an
      integration failure isn't "owned" by a team member the way a ticket
      is.</li>
  <li><strong>Date range</strong> — All Time, rolling presets (30 days /
      month / 3 months / year), a specific month or year picker, or a
      custom from/to range. All Time requests the complete server history
      instead of applying the configurable display caps. <strong>Today</strong>,
      <strong>Yesterday</strong>, and <strong>Last 1 Day</strong> are also available. When a Failed
      or Pending ESI KPI is selected, these short ranges are sent back to the server and filter by
      the transaction's start date—not the history capture timestamp—so the KPI and table stay in
      sync.</li>
</ul>
<p>Repeated Outlook snapshots of the same normalized subject/sender thread on
the same calendar day are collapsed to one row. Separate days remain separate
work records.</p>
<p>The row count above the table ("X of Y rows") scopes its denominator to
whichever source is currently selected — "15 of 82" while viewing ADO, not
"15 of 1335" against the whole queue.</p>
<p>Created Date is always shown as <code>DD-Mon-YYYY</code> regardless of
source, even though Windchill's underlying data is stored with full
time-of-day precision (needed so two failures for the same object on the
same day stay distinct on the Team Board) — hover a date to see the exact
value in the tooltip.</p>

<h4>Download Report</h4>
<p>Exports exactly what's currently filtered on screen (server-side, it
never re-derives the filter) to a styled <code>.xlsx</code> — title bar,
header row, borders and blue hyperlinked IDs, matching the Gantt module's
own export style.</p>
""",
    },

    # ── 4. TEAM COMMAND BOARD ────────────────────────────────────────────────
    {
        "id":    "board",
        "title": "🗂️ Team Command Board",
        "content": """
<h3>Kanban View</h3>
<p>The same Unified Work Queue, grouped into four equal-width columns:</p>
<ul>
  <li><strong>Backlog</strong> — matches a Backlog status word (default:
      New), or for Outlook, anything matching none of the Active/Blocked/
      Resolved words below (e.g. "Duplicate", "Information", no category
      at all — genuinely untriaged, not automatically "done"). Windchill
      PROD integration-failure rows also start here by default, since that
      data has no resolved/closed signal of its own.</li>
  <li><strong>Active</strong> — for SNOW/ADO/PTC, the default bucket for
      any status that isn't explicitly Backlog/Blocked/Resolved. For
      Outlook, an explicit allowlist instead (default: "Action Required") —
      its status is a free-form Categories tag bag, not a clean value, so
      "everything not otherwise classified" doesn't work the same way.</li>
  <li><strong>Blocked</strong> — matches a Blocked status word (default: On
      Hold; Outlook: "Awaiting ..." — typo-tolerant, also matches the real
      "Awaiiting ..." double-i data)</li>
  <li><strong>Resolved</strong> — matches a Resolved status word (default:
      Closed/Resolved/Cancelled/Done/Rejected/Completed/Snow Resolved/
      Forwarded...)</li>
</ul>
<p>Which words count as Active/Blocked/Backlog/Resolved — per source — is
configurable; see <strong>Data Limits</strong> below.</p>
<p><strong>Resolved has a lookback window</strong> (default 90 days, also
in Data Limits): closed items older than that drop off the board entirely
rather than piling up forever. Without it, a tracker's whole closed
history — years of it, for a tracker that's been in use a while — would
sit in that one column, burying anything actually recent. Backlog/Active/
Blocked are never lookback-limited since those represent current,
still-open work regardless of age.</p>
<p>Each card shows a status dot, a source · type · ID badge (the ID is
clickable when a source URL exists — same links as the table), the title,
an avatar with the owner's initials, and age in days. Cards sort
oldest-first within their column (Resolved sorts newest-first — the most
recently closed item is the interesting one there). Each column scrolls
independently — the page itself never scrolls.</p>

<h3>Editing a card</h3>
<p><strong>Click any card</strong> to open its full details in a popup —
untruncated title, owner, status, priority, created date, and age. If
you have <code>full_control</code> on Command Center (⚙️ Module Settings
→ 🎚️ Data Limits gates the same way), you'll also see action buttons:</p>
<ul>
  <li><strong>Move to Backlog / Active / Blocked / Resolved</strong> — one
      button per column other than the one the card's currently in.</li>
  <li><strong>Cancel</strong> — moves the card to Resolved and tags it
      "Cancelled" (shown as a red badge), distinguishing a dismissed item
      from one that was genuinely completed.</li>
  <li><strong>Reset to Automatic</strong> — only shown once you've moved or
      cancelled a card; reverts it back to whatever column its live status
      would normally place it in.</li>
</ul>
<p>A move is <strong>permanent until you change it again</strong> — it's
recorded and always overrides the automatic column the card's live status
would otherwise put it in, including across every future automation run/
data refresh. This is what makes moving a Windchill integration-failure
card actually stick, since that data source has no "resolved" signal of
its own to move it there automatically.</p>
<p>Moves/cancels update the board instantly (no page reload, no waiting on
a server round-trip) — only "Reset to Automatic" does a full refresh,
since correctly reverting to the live-derived column needs the same
server-side logic the automatic bucketing uses.</p>
""",
    },

    # ── 4b. DATA LIMITS ──────────────────────────────────────────────────────
    {
        "id":    "data-limits",
        "title": "🎚️ Data Limits",
        "content": """
<h3>Settings that shape what the Unified Work Queue and Team Board show</h3>
<p>Open via the gear icon in the left rail → <strong>Module Settings</strong>
→ <strong>Data Limits</strong> (admins only; everyone sees the effect).
Every field takes effect immediately on save — no restart, and the Work
Queue/Team Board both re-fetch automatically.</p>

<h4>Row Limits (SNOW / Azure Bug / Azure User Story / PTC)</h4>
<p>Each tracker is fetched newest-first, then kept only up to its own row
limit before the data ever reaches the browser — a hard cutoff, not a
display limit, so a date-range filter can't recover anything past it
because it was never sent. Set a limit to <code>0</code> for no limit at
all. Raising a limit costs load time, not correctness.</p>
<p><strong>Azure User Story exception:</strong> this one can only narrow,
never widen, past 500 — the shared Azure DevOps collector behind it (also
used by the Gantt and Operations Center modules) has its own hard 500-item
ceiling upstream of Command Center's own limit.</p>

<h4>Team Roster</h4>
<p>A comma-separated list of name fragments. This is the single source of
truth for "the team" across <em>every</em> tracker loader (SNOW's Assigned
To; Azure/PTC/User Stories' Created By / Case Contact) <em>and</em> the
Work Queue's "Team (default)" person filter — add a new hire or remove
someone who's left here and it takes effect everywhere at once, including
Operations Center and Gantt (which read the same loaders), no code change
or restart required.</p>

<h4>Active Status Words — per source</h4>
<p>Comma-separated, case-insensitive, one list per source (SNOW, ADO, PTC,
Outlook, Windchill) — drives BOTH the Team Board's Active column and the
Work Queue's "Active (default)" filter, so the two can't disagree with
each other. Leave a source's list blank to use its normal default instead
(SNOW/ADO/PTC: anything not explicitly Resolved/Blocked/Backlog; Windchill:
always Backlog, since PROD-failure rows have no real status vocabulary).
Outlook needs a real default ("action required") because its status is a
free-form Categories tag bag, not a clean status word — matched by
substring, not exact value. <strong>Don't add "awai" here</strong> — it
belongs in Blocked Status Words below; this list is checked first, so
including it here would put "Awaiting ..." mail in Active before the
Blocked check ever runs.</p>

<h4>Resolved / Blocked / Backlog Status Words</h4>
<p>Comma-separated, case-insensitive status words that classify a ticket
for the Team Board's columns and the Work Queue's "Active (default)"
status filter (which excludes anything matching a Resolved word). If a
tracker introduces a new status these lists don't already cover, it falls
into Active by default (or, for Outlook, into Backlog — see Team Command
Board above) — add the word here instead of waiting on a code change. For
Outlook, matched by substring against the Categories tag bag: "awai"
(not "await"/"awaiting") deliberately matches both "Awaiting ..." and the
"Awaiiting ..." double-i typo that shows up in real data; "forwarded"
matches every "Forwarded to ..." variant in one word.</p>

<h4>Team Board — Resolved Lookback (days)</h4>
<p>How far back the Resolved column reaches before an old ticket drops off
the board entirely (it's still reachable in the Work Queue table via its
own status/date filters — this only trims the Kanban view). <code>0</code>
means no limit.</p>
""",
    },

    # ── 4c. ALERTS & DIGESTS ─────────────────────────────────────────────────
    {
        "id":    "alerts",
        "title": "🔔 Alerts &amp; Digests",
        "content": """
<h3>Background email alerts</h3>
<p>These run independently of anyone having Command Center open — sent via
the local Outlook desktop client, direct to inbox. Each one de-dupes itself
so you're not re-alerted on the same thing repeatedly.</p>

<h4>WVS stuck jobs / cadadmin checkout backlog</h4>
<p>Fires from the Windchill Monitoring automation scheduler (hourly), not
from page views. Alerts if: Ready WVS jobs exceed 300 (immediate), a WVS
job has been stuck Executing across 3 consecutive automation runs, or
cadadmin checked-out objects exceed 50 for 3 consecutive automation runs
in a row (a momentary spike doesn't trigger it — it has to hold).</p>

<h4>PROD integration failures</h4>
<p>Full detail (Failure Time, Integration, Object, Server, Error) for
Windchill integration failures — <strong>PROD environment only</strong>;
other environments aren't alerted on. Triggers at most once per object per
day, and each alerted object is also added to the Team Board's Backlog
column (see Team Command Board above) so it's tracked until someone moves
it.</p>

<h4>Aging support email</h4>
<p>Daily check for Outlook support mail sitting in the Team Board's Active
column ("Action Required") or Blocked column ("Awaiting ...") for more
than 1 day — itemized with subject, sender, category and age. Fires at
most once per calendar day.</p>

<h4>Daily &amp; monthly digest</h4>
<p>Daily: yesterday's integration failures (every environment) plus a
current Windchill Monitoring snapshot (WVS queue, worker stats, cadadmin
count). Monthly: the same rollup for the previous calendar month, broken
down by environment. Neither duplicates the PROD-failure alert above —
these are trend/visibility digests, not action alerts.</p>

<p style="opacity:.75;font-size:12px;">None of the above are configurable
from this UI yet — thresholds and recipients are set in code
(<code>common/utils/teams_notifier.py</code>, <code>wm_streak_tracker.py</code>).
The daily/monthly digest scripts also need a one-time Task Scheduler
registration on the host machine to actually run unattended.</p>
""",
    },

    # ── 5. NAVIGATION ─────────────────────────────────────────────────────────
    {
        "id":    "navigation",
        "title": "🧭 Navigation",
        "content": """
<h3>Switching Modules</h3>
<p>The toolbar's top-right buttons jump straight to <strong>Operations
Center</strong>, <strong>Windchill Monitoring</strong>, or the
<strong>Gantt Chart</strong> — useful since Command Center is a summary
view, not a replacement for those modules' full detail/automation
controls (collecting new Outlook mail, running live Windchill scrapes,
editing Gantt items, etc. all still happen there).</p>
""",
    },

    # ── 6. TROUBLESHOOTING ────────────────────────────────────────────────────
    {
        "id":    "troubleshoot",
        "title": "🔧 Troubleshooting",
        "content": """
<h3>Troubleshooting</h3>

<h4>❌ A KPI number and its filtered table don't match</h4>
<p>They're computed by the exact same rule (see KPI Strip above) — if they
ever disagree, the filter selection was probably changed manually after
the KPI click. Click the KPI tile again to re-apply its exact filter.</p>

<h4>❌ Support Emails / Integration Failures look different from Operations
Center</h4>
<p>They shouldn't — both read <code>get_operations_dashboard_data()</code>'s
own summary. If they diverge, the two pages fetched at different moments
and the underlying mailbox/history changed in between; refresh both.</p>

<h4>❌ A row's ID isn't clickable</h4>
<p>Only rows with a resolvable source reference link (SNOW incident number,
Azure work item ID, PTC case number) get a link. Outlook rows link out only
when a SNOW/PTC number was found in the subject line — otherwise the ID
column shows a short keyword snippet instead, which has nowhere to link to.</p>

<h4>❌ Nothing loads / KPIs stuck at 0</h4>
<p>Command Center has no data of its own to check — if a section is empty,
the underlying source is empty too. Check Operations Center or Windchill
Monitoring directly; whatever's wrong there is what's showing up here.</p>

<h4>❌ I can't find a ticket older than a certain date</h4>
<p>That tracker's Row Limit (Data Limits settings) is cutting it off — each
tracker loads newest-first and keeps only its configured row count, so
anything past that cutoff never reaches the browser at all and no
date-range filter can recover it. Raise the limit for that source (or set
it to <code>0</code> for no limit) and reload.</p>

<h4>❌ The Team Board's Resolved column is flooded with old tickets</h4>
<p>Lower <strong>Resolved Lookback (days)</strong> in Data Limits — items
closed further back than that many days now drop off the board
automatically (default 90). If it looks the other way — recently-closed
items missing — the lookback may have been set too low or to a value
someone forgot about; raise it or set it to <code>0</code> for no limit.</p>

<h4>❌ I added a new team member but still don't see their tickets</h4>
<p>Check the name fragment in <strong>Team Roster</strong> (Data Limits)
actually matches how that person's name appears in the source system — SNOW
matches against Assigned To, Azure/PTC/User Stories match against Created
By / Case Contact, as a case-insensitive substring. A first name is usually
enough (e.g. <code>keshava</code> matches "Keshava Murthy HG"), but an
unusual display name may need a different fragment.</p>

<h4>❌ A status like "Rejected" shows up as Active instead of Resolved</h4>
<p>The status word isn't in the <strong>Resolved / Blocked / Backlog Status
Words</strong> lists (Data Limits) yet — add it (comma-separated,
case-insensitive) and save; both the Team Board and the Work Queue's
"Active (default)" filter pick it up immediately.</p>

<h4>❌ I moved/cancelled a card and it reverted back on its own</h4>
<p>It shouldn't — a move is recorded and always wins over the automatic
column going forward, including across automation runs. If it really did
revert, someone (possibly you) clicked "Reset to Automatic" on that same
card, which intentionally un-does the override.</p>

<h4>❌ I don't see Move/Cancel buttons on a card, only the details</h4>
<p>Those actions need <code>full_control</code> on Command Center — the
same permission that gates saving Data Limits. You can still open a card
to see its full details either way.</p>

<h4>❌ Moving a card felt slow / took minutes to actually move</h4>
<p>Shouldn't happen — moves update the board instantly without a server
round-trip. If it's slow, it's more likely the underlying data (e.g. a
very large Integration Failures history) taking a while on the next
regular refresh, not the move itself.</p>

<h4>❌ There's no Windchill tab / button on the Work Queue</h4>
<p>Source buttons only appear for sources that actually have at least one
row. The Windchill button (and KPI-adjacent Integration Failures data) only
shows up once there's at least one PROD-environment integration failure on
record.</p>
""",
    },
]


@command_center_help_bp.route("/api/help/command-center")
def command_center_help_api():
    return jsonify({
        "module_title": "Command Center — Help",
        "topics":       _COMMAND_CENTER_HELP_TOPICS,
    })
