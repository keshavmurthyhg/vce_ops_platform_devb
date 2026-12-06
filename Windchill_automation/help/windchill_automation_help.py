# =============================================================================
#  WINDCHILL AUTOMATION — HELP CONTENT API
# =============================================================================
from flask import Blueprint, jsonify

windchill_automation_help_bp = Blueprint("windchill_automation_help", __name__)

_TOPICS = [
    {
        "id": "overview",
        "title": "Overview",
        "content": """
<h3>Windchill Automation</h3>
<p>This module automates browser-driven workflows against Windchill — reproducing production
issues in TEST, or running the same workflow across any registered environment. It drives
Windchill via Microsoft Edge browser automation (remote debugging on port 9223).</p>
<ul>
  <li><strong>Step 1 — Connect</strong>: Pick an environment, launch Edge and log in once.</li>
  <li><strong>Step 2 — Search</strong>: Find parts/documents by type and lifecycle state.</li>
  <li><strong>Step 3 — Where Used</strong>: See which assemblies or documents use those parts.</li>
  <li><strong>Step 4 — Create CN</strong>: Create a Change Notice and attach the selected parts
      as Resulting Objects.</li>
</ul>
<p>The <strong>Test Scenarios</strong> panel (grid icon) runs the same building blocks as
end-to-end workflows driven by an uploaded Excel/CSV of part numbers, without walking through
the 4 steps manually each time.</p>
""",
    },
    {
        "id": "connection",
        "title": "Connection Setup",
        "content": """
<h3>Connecting to Windchill</h3>
<h4>Step 1 — Pick an environment</h4>
<p>Open the <strong>Connection panel</strong> (arrow icon in the left rail) and choose an
environment from the dropdown. <strong>TEST</strong> (testvcewindchill.got.volvo.net) and
<strong>PROD</strong> (vcewindchill.got.volvo.net) are built in; an admin can register more
under Settings → <strong>🌐 Environments</strong> (see the "Environments" topic).</p>
<h4>Step 2 — Launch Edge</h4>
<p>Click <strong>Launch Edge</strong>. This opens Microsoft Edge with remote-debugging enabled
on port 9223 and navigates to the selected environment automatically. Port 9223 is used to
avoid conflicts with the Windchill Monitoring module, which uses port 9222.</p>
<h4>Step 3 — Log in</h4>
<p>In the Edge window that opens, enter your corporate credentials. Edge uses NTLM/SSO so on
the corporate network this may auto-complete.</p>
<h4>Step 4 — Test Connection</h4>
<p>Return to this app and click <strong>Test Connection</strong>. You should see a green
"Connected" indicator. If not, check that you are on the corporate network/VPN and that you
successfully logged in to Windchill in the Edge window.</p>
""",
    },
    {
        "id": "search",
        "title": "Searching for Parts",
        "content": """
<h3>Search Configuration</h3>
<p>Open the <strong>Search panel</strong> (magnifying-glass icon in the left rail).</p>
<h4>Product</h4>
<p>Enter the exact product name (e.g. <code>AEnCT-Other</code>) or click the
refresh icon to load the list from Windchill. Click a suggestion to auto-fill.</p>
<h4>Part Types</h4>
<p>Select one or more Windchill object types:</p>
<ul>
  <li><strong>Part (WTPart)</strong> — hardware/software parts</li>
  <li><strong>Document (WTDocument)</strong> — specification documents</li>
  <li><strong>Change Order</strong> — WTChangeOrder2 objects</li>
  <li><strong>Change Request</strong> — WTChangeRequest2 objects</li>
</ul>
<h4>Lifecycle State</h4>
<p>Match the states from the issue you're reproducing. <strong>Released</strong> is the most
common state for reported issues.</p>
<h4>Keyword</h4>
<p>Optional — filters results to rows whose part number or name contains this text.</p>
""",
    },
    {
        "id": "whereused",
        "title": "Where Used",
        "content": """
<h3>Finding Where Parts Are Used</h3>
<p>After search results appear, tick the checkboxes for the parts you are
interested in, then click <strong>Find Where Used</strong>.</p>
<p>The tool navigates to each part's info page in Windchill and looks for the
<em>Where Used</em> tab. If the tab is not directly visible it tries the
<em>Actions</em> menu.</p>
<p>Results are shown below the search table, grouped by part number. Each row
lists an assembly or document that references the part.</p>
""",
    },
    {
        "id": "createcn",
        "title": "Creating a Change Notice",
        "content": """
<h3>Creating a Change Notice</h3>
<p>Open the <strong>Change Notice panel</strong> (pencil icon in the left rail).</p>
<h4>CN Name</h4>
<p>Use a naming convention like <code>TEST-REPRO-2026-001</code> so it is easy
to identify in Windchill.</p>
<h4>Description</h4>
<p>Describe the issue you are reproducing: which subsystem, what
symptom, which part types are affected.</p>
<h4>Run Where Used</h4>
<p>If this checkbox is ticked, the tool automatically runs a Where Used check
on selected parts before creating the CN.</p>
<h4>Create CN + Add Selected</h4>
<p>The tool will:</p>
<ol>
  <li>Navigate to the product's <em>Change Management</em> section.</li>
  <li>Click <strong>New → Change Notice</strong>.</li>
  <li>Fill in the Name and Description you provided.</li>
  <li>Save the CN.</li>
  <li>Open the <em>Resulting Objects</em> section and add each selected part.</li>
</ol>
<p>The CN number and a success/failure message are shown once complete.</p>
""",
    },
    {
        "id": "scenarios",
        "title": "Test Scenarios",
        "content": """
<h3>Test Scenarios</h3>
<p>Open the <strong>Test Scenarios panel</strong> (grid icon in the left rail). Each scenario
takes an uploaded Excel/CSV of part numbers and runs an end-to-end workflow against them,
without manually stepping through Connect → Search → Where Used → Create CN each time.</p>

<h4>1. Create DCN from Excel</h4>
<p>Upload a file, optionally give a column hint (leave blank to auto-detect the part number
column), then click <strong>Parse Part Numbers</strong> to preview what was extracted. Fill in
Product, DCN Name and Description, then <strong>Run: Create DCN</strong> — the tool searches
for each part and creates a DCN with them as Resulting Objects.</p>

<h4>2. Validate Part Existence</h4>
<p>Same file/parse flow, but read-only — it checks which part numbers from the file actually
exist in the selected environment and reports the results. No Windchill objects are created
or changed.</p>

<h4>3. Bulk Where-Used Report</h4>
<p>Runs Where-Used for every part number in the file and shows a consolidated usage report
across all of them in one pass, instead of checking parts one at a time from the Search panel.</p>

<h4>File format</h4>
<p>Accepts <code>.xlsx</code>, <code>.xls</code>, <code>.xlsm</code>, or <code>.csv</code>.
Part numbers can be in any column — the auto-detect looks for a column that looks like part
numbers, or you can name the column explicitly via the column hint field.</p>
""",
    },
    {
        "id": "environments",
        "title": "Environments",
        "content": """
<h3>Managing Environments</h3>
<p><strong>Admin-only.</strong> TEST and PROD are available by default. To work against other
environments (e.g. DevD), open Settings → <strong>🌐 Environments</strong>.</p>
<h4>Load Default Environments</h4>
<p>Click <strong>⬇ Load Default Environments</strong> to add the standard Volvo Windchill
environment list in one step.</p>
<h4>Add Custom Environment</h4>
<p>Provide a name (e.g. <code>DevD</code>) and its base URL (e.g.
<code>https://devdvcewindchill.got.volvo.net/Windchill</code>), then click
<strong>+ Add Environment</strong>.</p>
<p>Registered environments appear in the Connection panel's environment dropdown for anyone
using this module — this is shared platform configuration, which is why it's admin-only.</p>
""",
    },
    {
        "id": "troubleshoot",
        "title": "Troubleshooting",
        "content": """
<h3>Troubleshooting</h3>
<h4>Test Connection says "not connected"</h4>
<p>Confirm Edge is running with <code>--remote-debugging-port=9223</code>.
Close all other Edge windows first, then click <em>Launch Edge</em> again.</p>
<h4>Product not found</h4>
<p>The product name must match exactly as shown in Windchill (case-sensitive).
Use the refresh icon to load and pick from the product list.</p>
<h4>Search returns 0 results</h4>
<p>Try removing lifecycle state filters first. Some parts may be in different
states in different environments. Also check that the part type is correct.</p>
<h4>CN creation fails at "New button not found"</h4>
<p>Windchill requires you to be inside a product context to create objects.
The tool navigates to the product automatically — check the Activity Log
to see which step failed and verify that Windchill is visible in Edge.</p>
<h4>Test Scenario can't find any part numbers in my file</h4>
<p>Click <em>Parse Part Numbers</em> first and check the preview — if it's empty, set an
explicit column hint naming the column that holds the part numbers.</p>
<h4>Activity Log</h4>
<p>All steps are recorded in the Activity Log at the bottom of the page.
Each line shows the exact action taken, which helps identify where the
browser automation diverged from the expected UI flow.</p>
""",
    },
]


@windchill_automation_help_bp.route("/api/help/windchill-automation")
def windchill_automation_help_api():
    return jsonify({"module_title": "Windchill Automation — Help", "topics": _TOPICS})
