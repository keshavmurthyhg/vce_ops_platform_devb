"""In-app help topics for the user-facing admin control modules."""

from flask import Blueprint, jsonify


control_modules_help_bp = Blueprint("control_modules_help", __name__)


@control_modules_help_bp.route("/api/help/automation-controls")
def automation_controls_help_api():
    return jsonify({
        "module_title": "Automation Controls — Help",
        "topics": [
            {
                "id": "overview",
                "title": "Overview",
                "content": """
<h3>Automation Controls</h3>
<p>An admin-only view of every scheduled live-data collector in PROD, grouped by module and shown
in its real execution order. The page reads and writes the same settings as each source module.</p>
""",
            },
            {
                "id": "using-controls",
                "title": "Using the controls",
                "content": """
<h3>Enable, disable, or pause a tracker</h3>
<ol>
  <li>Find the source module and tracker.</li>
  <li>Change its enabled or paused state.</li>
  <li>Use <strong>Refresh</strong> to confirm the saved value.</li>
</ol>
<p>The change takes effect on the next scheduler cycle and does not affect unrelated trackers.</p>
<p><strong>Refresh</strong> re-reads state. The module checkbox controls all of that module's
scheduled collectors; each tracker row shows Status, Interval, Scheduled, and last-run information.
The row checkbox changes only that tracker.</p>
<p>The execution sequence mirrors the real scheduler order. Tracker intervals, scheduled state,
pause countdowns, and last-run values come from each source module rather than a separate copy.</p>
""",
            },
            {
                "id": "run-now",
                "title": "Scheduled vs. Run Now",
                "content": """
<h3>Scheduled runs and one-off runs</h3>
<p>Disabling or pausing a tracker stops its scheduled step. It does not block an authorized user
from deliberately choosing that module's <strong>Run Now</strong> action for a one-off collection.</p>
""",
            },
        ],
    })


@control_modules_help_bp.route("/api/help/notification-controls")
def notification_controls_help_api():
    return jsonify({
        "module_title": "Alert Emails & Digests — Help",
        "topics": [
            {
                "id": "overview",
                "title": "Overview",
                "content": """
<h3>Alert Emails &amp; Digests</h3>
<p>An admin-only control center for alert criteria, schedules, enablement, recipients, and manual
sends across Command Center, Windchill Monitoring, and Operations Center.</p>
""",
            },
            {
                "id": "alert-settings",
                "title": "Alert criteria & schedules",
                "content": """
<h3>Configure automatic alerts and digests</h3>
<p>Use the <strong>Command Center</strong>, <strong>Windchill Monitoring</strong>, and
<strong>Operations &amp; Digests</strong> tabs to edit the settings for that group.</p>
<ul>
  <li><strong>Enabled</strong> controls whether the alert or digest can run automatically.</li>
  <li><strong>Criteria</strong> define the count, status, age, or tracker condition that triggers an alert.</li>
  <li><strong>Repeat cooldown</strong> prevents an automatic alert from being sent again too quickly.</li>
  <li><strong>Send at</strong> and <strong>Day of month</strong> control scheduled daily/monthly digests;
      displayed times use the server's local time.</li>
</ul>
<p>Click <strong>Save settings</strong> before leaving the tab or sending a manual notification.</p>
""",
            },
            {
                "id": "how-it-works",
                "title": "How it works",
                "content": """
<h3>From tracker data to an alert email</h3>
<ol>
  <li><strong>Collect or refresh data.</strong> Command Center and Windchill collectors produce the
      current incidents, cases, support messages, failures, queues, workers, checkouts, ESI, and ONR data.
      Scheduled CC digests refresh their required live sources before building the report.</li>
  <li><strong>Evaluate the saved rule.</strong> The alert engine compares current values with the
      enabled rule, configured threshold, age, priority, status change, or previous snapshot.</li>
  <li><strong>Prevent duplicates.</strong> Stateful alerts remember previously seen objects or values.
      Cooldowns suppress unchanged threshold alerts; support alerts are limited to once per day; PROD
      failure alerts suppress an already-alerted object for that day.</li>
  <li><strong>Resolve recipients.</strong> The system reads the saved Email IDs matrix and keeps only
      members checked for that exact column. Each column is independent. The global Enabled switch
      controls automatic evaluation; admin recipient checkboxes control who receives the result.</li>
  <li><strong>Build the message.</strong> Exception alerts create a focused HTML table and any supported
      Excel attachment. Daily/monthly CC reports build their configured sections, charts, and workbook.</li>
  <li><strong>Send and report status.</strong> Outlook submits one message to each enabled recipient.
      The page displays queued, automation, email, complete, or failed status for manual runs.</li>
</ol>
<h3>Automatic versus manual runs</h3>
<p><strong>Automatic runs</strong> occur after tracker refreshes, on the hourly alert pass, or at the
saved digest schedule. <strong>Manual runs</strong> start from the send icon, use the same saved recipient
column, and evaluate current data immediately. An exception alert sends only when qualifying data exists;
it does not send a blank test email.</p>
<p>Changes made in the matrix are drafts until <strong>Save changes</strong> is selected. A manual run
always uses the last successfully saved recipient choices.</p>
""",
            },
            {
                "id": "subscriptions",
                "title": "Member subscriptions",
                "content": """
<h3>Manage subscriptions</h3>
<p>Open <strong>Email IDs &amp; Manual Send</strong> to manage the recipient matrix.</p>
<ol>
  <li>Add a valid member email address.</li>
  <li>Select the notifications that member should receive.</li>
  <li>Click <strong>Save changes</strong>.</li>
</ol>
<p>The saved matrix controls future scheduled deliveries.</p>
<p>The columns cover Command Center alerts and enhanced daily/monthly reports, PROD failure
alerts, PROD access/IP changes, support-email alerts, and Windchill alerts. Each checkbox controls
one member independently, including PROD access/IP changes. <strong>Remove</strong>
deletes a row from the draft; <strong>Save changes</strong> persists the entire matrix.</p>
""",
            },
            {
                "id": "column-reference",
                "title": "Alert column reference",
                "content": """
<h3>What each recipient column sends</h3>
<p>A checked box subscribes that member only to the notification in that column. The column's
send icon runs the same notification for every checked member.</p>
<table style="width:100%;border-collapse:collapse;font-size:12px;">
  <thead><tr>
    <th style="text-align:left;padding:7px;border:1px solid #d8dee6;">Column</th>
    <th style="text-align:left;padding:7px;border:1px solid #d8dee6;">Function and included information</th>
  </tr></thead>
  <tbody>
    <tr><td style="padding:7px;border:1px solid #d8dee6;"><strong>PROD access / IP changes</strong></td>
      <td style="padding:7px;border:1px solid #d8dee6;">Sends the current OPS Platform PROD URL,
      built from the server's active IP address. Use it after an IP or access-link change so members
      can reach the platform. This is the first column and admins may enable or disable it per member.</td></tr>
    <tr><td style="padding:7px;border:1px solid #d8dee6;"><strong>Command Center alerts</strong></td>
      <td style="padding:7px;border:1px solid #d8dee6;">Exception alerts from Command Center data:
      PTC/Azure case status changes, incidents at the configured SLA-breach percentage, and incidents
      in the configured critical priorities (normally Priority 1 and 2). The legacy threshold check
      also covers configured critical-incident, open-incident, Azure-bug, and PTC-case totals.
      Repeated automatic alerts are subject to the configured cooldown.</td></tr>
    <tr><td style="padding:7px;border:1px solid #d8dee6;"><strong>Enhanced Command Center daily digest</strong></td>
      <td style="padding:7px;border:1px solid #d8dee6;">The scheduled morning/evening operational
      report. It refreshes live sources, applies the freshness limit, and includes the enabled sections:
      Unified Incident Action Register, Support Emails Action Review, Azure user stories requiring
      follow-up, PROD integration failures, WVS jobs, worker statistics, Cadadmin checked-out objects,
      ESI transactions, and ONR master-document cache. The email includes one consolidated Excel workbook.</td></tr>
    <tr><td style="padding:7px;border:1px solid #d8dee6;"><strong>Command Center monthly report card</strong></td>
      <td style="padding:7px;border:1px solid #d8dee6;">The scheduled monthly report for the selected
      date range. It contains incident, PTC-case, Azure-bug, Azure-user-story, and PROD integration-failure
      results, plus the enabled status charts using each chart's selected type. The generated workbook
      and chart files are attached.</td></tr>
    <tr><td style="padding:7px;border:1px solid #d8dee6;"><strong>PROD failure alerts</strong></td>
      <td style="padding:7px;border:1px solid #d8dee6;">Alerts on newly detected PROD integration
      failures from OPS and Windchill Monitoring sources. Included rows identify the integration/source,
      failed object, environment, failure time, status, and available error details. Automatic delivery
      suppresses the same object for the rest of that day.</td></tr>
    <tr><td style="padding:7px;border:1px solid #d8dee6;"><strong>Support email alerts</strong></td>
      <td style="padding:7px;border:1px solid #d8dee6;">Lists Action Required or Waiting For support
      messages older than the configured number of days. Each row includes subject, sender, category,
      received date, and age. Resolved and uncategorized backlog messages are not treated as aging-action
      messages. Automatic delivery is limited to once per day.</td></tr>
    <tr><td style="padding:7px;border:1px solid #d8dee6;"><strong>Windchill alerts</strong></td>
      <td style="padding:7px;border:1px solid #d8dee6;">Windchill operational exceptions: Ready WVS
      job levels or hourly increases, jobs remaining Executing across consecutive runs, worker failure
      percentage, Cadadmin checked-out count levels, new failed/pending ESI transactions, and an ONR
      update gap beyond the configured days. Detailed rows are included; Cadadmin threshold alerts also
      attach an Excel file. Repeated automatic alerts use the configured cooldown.</td></tr>
  </tbody>
</table>
<p><strong>Not shown:</strong> the former Daily Ops digest and Monthly Ops digest columns were retired.
Their supported reporting is now provided by the enhanced Command Center daily digest and monthly report card.</p>
""",
            },
            {
                "id": "manual-trigger",
                "title": "Send a notification now",
                "content": """
<h3>Manual notification trigger</h3>
<p>The send icon above a notification heading runs that notification immediately. This is a real
outbound action, not a preview. Confirm the selected recipients before triggering it and wait for
the displayed completion or failure status before trying again.</p>
<p>Digest/report icons build and send the complete report. The PROD access icon sends the current
access link. Exception-alert icons evaluate current data first; if no threshold, aging item, or new
failure qualifies, the run completes without sending an empty alert. Saved recipient checkboxes,
not unsaved changes in the browser, determine delivery.</p>
""",
            },
        ],
    })
