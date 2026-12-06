# =============================================================================
#  SEARCH MODULE — HELP CONTENT API
#  search/help/search_help.py
#
#  Register in app.py:
#      from search.help.search_help import search_help_bp
#      app.register_blueprint(search_help_bp)
# =============================================================================

from flask import Blueprint, jsonify

search_help_bp = Blueprint("search_help", __name__)

_TOPICS = [
    # ── 1. OVERVIEW ──────────────────────────────────────────────────────────
    {
        "id":    "overview",
        "title": "📋 Overview",
        "content": """
<h3>Search Module</h3>
<p>A unified cross-source issue search tool that lets you query tickets from
<strong>ServiceNow (SNOW)</strong>, <strong>Azure DevOps (AZURE)</strong>, and
<strong>PTC Windchill (PTC)</strong>, plus <strong>AOM User Stories (AOM)</strong>, in a single view.</p>
<h4>Key capabilities</h4>
<ul>
  <li>Search across four data sources simultaneously</li>
  <li>Choose <em>which fields</em> to search (Short Description, Description,
      Resolution Notes)</li>
  <li>Filter by Status, Priority, User Group, and Date</li>
  <li>Map users into custom groups for fast team-level filtering</li>
  <li>Paginate, resize columns, and download results as Excel</li>
  <li>Build a predefined cross-source team report by user group</li>
  <li>View live KPI counts at the top of the results area</li>
</ul>
<h4>Data sources</h4>
<ul>
  <li><code>data/Snow.xlsx</code> — ServiceNow incident exports</li>
  <li><code>data/Azure.csv</code> — Azure DevOps bug exports</li>
  <li><code>data/Ptc.csv</code> — PTC Windchill case exports</li>
  <li><code>data/AOM_user_stories.csv</code> — AOM user stories and Azure User Story environment mapping</li>
</ul>
<p>Data is loaded at server startup — no live API calls during search.</p>
""",
    },

    # ── 2. HOW TO USE ─────────────────────────────────────────────────────────
    {
        "id":    "how-to-use",
        "title": "🚀 How to Use",
        "content": """
<h3>Searching Issues</h3>
<h4>Basic search</h4>
<p>Type any keyword in the <strong>Search issue...</strong> box and press
<strong>Search</strong> or <kbd>Enter</kbd>. The search is case-insensitive
and checks for partial matches.</p>

<h4>Field selection (Search In)</h4>
<p>Use the <strong>Search In</strong> checkboxes (Source sidebar) to control
which fields are scanned:</p>
<ul>
  <li><strong>Short Description</strong> — ticket title/subject (default, fastest)</li>
  <li><strong>Description</strong> — full body text</li>
  <li><strong>Resolution Notes</strong> — close notes, resolution, or solution text</li>
</ul>

<h4>Source selection</h4>
<p>Use the <strong>ALL / AZURE / SNOW / PTC / AOM</strong> checkboxes to include or
exclude sources. Deselecting <em>ALL</em> unchecks all; checking it again
re-selects all four.</p>

<h4>Download results</h4>
<p>Click <strong>Download</strong> in the toolbar to export all currently filtered
results (not just the visible page) to an Excel file named
<code>Case_Report_DDMMMYYYY.xlsx</code>.</p>
""",
    },

    # ── 3. FILTERS & OPTIONS ─────────────────────────────────────────────────
    {
        "id":    "filters",
        "title": "🔍 Filters & Options",
        "content": """
<h3>Filters &amp; Options</h3>

<h4>Status filter</h4>
<p>Select a ticket status (Open, Closed, Cancelled) from the dropdown.
Leave blank to include all statuses.</p>

<h4>Priority filter</h4>
<p>Filter to a single priority level. Values are normalised across all three
sources into a common scale.</p>

<h4>Date filter</h4>
<ul>
  <li><strong>No Filter</strong> — all dates included (default)</li>
  <li><strong>Date Range</strong> — pick start and end dates manually</li>
  <li><strong>By Year</strong> — select a calendar year (2023–2026)</li>
  <li><strong>Quick Select</strong> — Last 7, 30, 90 days or last 1 year</li>
</ul>
<p>Date filters apply AND logic with keyword search and other filters. Tickets
with no date in the selected field are excluded when a date filter is active.</p>

<h4>User Group filter</h4>
<p>Filter results to only show tickets assigned to or created by members of a
specific user group. Groups are defined in the <strong>User Group Mapping</strong>
section (see sidebar).</p>

<h4>Apply Filters</h4>
<p>Click <strong>Apply Filters</strong> in the sidebar toolbar (or press the
Search button) to run the search with all active filter selections.</p>
""",
    },

    # ── 4. RESULTS & OUTPUT ───────────────────────────────────────────────────
    {
        "id":    "results",
        "title": "📊 Results & Output",
        "content": """
<h3>Results Table &amp; KPI Bar</h3>
<h4>KPI bar</h4>
<p>Shows four L2-team counters from the full dataset (not filtered): Total,
Open / On Hold, Closed, and Cancelled. Each card also shows the Azure, SNOW,
PTC, and AOM contribution. The result count below the KPI bar shows the
currently filtered count.</p>

<h4>Results table columns</h4>
<ul>
  <li><strong>SL No</strong> — sequential row number within the current page</li>
  <li><strong>Number</strong> — ticket ID (clickable link to the source system)</li>
  <li><strong>Description</strong> — short description (truncated; hover for full)</li>
  <li><strong>Priority</strong> — normalised priority level</li>
  <li><strong>Status</strong> — current ticket status</li>
  <li><strong>Created By / Assigned To</strong> — people fields</li>
  <li><strong>Created Date / Resolved Date</strong> — date fields</li>
</ul>

<h4>Column resizing</h4>
<p>Drag the right edge of any column header to resize it. Widths are saved to
<code>localStorage</code> and restored on next visit.</p>

<h4>Pagination</h4>
<p>Use the rows-per-page selector (10 / 25 / 50 / 100) and the navigation
arrows above the table.</p>

<h4>User Group Mapping</h4>
<p>Click the <strong>User Groups</strong> button to open the group manager.
Add users to named groups (e.g. L1, L2) and use the Group filter to see
only tickets for a specific team. Click <strong>Refresh Users</strong> to
re-scan all data files for new user names.</p>
""",
    },

    # ── 5. DOWNLOADS & EXPORT ─────────────────────────────────────────────────
    {
        "id":    "downloads",
        "title": "📥 Downloads & Export",
        "content": """
<h3>Exporting Data</h3>
<p>Click <strong>Download</strong> in the toolbar to export all currently filtered
results to Excel.</p>
<h4>Export details</h4>
<ul>
  <li>Exports <em>all matching rows</em>, not just the visible page</li>
  <li>File named: <code>Case_Report_DDMMMYYYY.xlsx</code></li>
  <li>Columns: Number, Description, Priority, Status, Created By, Created Date,
      Assigned To, Resolved Date, Source</li>
</ul>
<h4>Tips</h4>
<ul>
  <li>If no search has been run, the download button shows an alert ("No results
      available"). Run a search first.</li>
  <li>Very large result sets (&gt;10,000 rows) may take a few seconds to
      generate — this is normal.</li>
</ul>
""",
    },

    # ── 6. PREDEFINED REPORT ──────────────────────────────────────────────────
    {
        "id":    "predefined-report",
        "title": "📊 Predefined Report",
        "content": """
<h3>📊 Predefined Cross-Source Report</h3>
<p>Open <strong>Predefined Report</strong> from the left rail to build a team report without entering
a search term. Choose a User Group, the source fields to match, and an optional Created Date range.</p>
<ul>
  <li><strong>Created By</strong> defaults to PTC, Azure Bug, and AOM.</li>
  <li><strong>Assigned To</strong> defaults to SNOW.</li>
  <li>Matches from the two field groups are combined with OR.</li>
  <li>If a date range is used, both From and To are required and the complete To date is included.</li>
</ul>
<p><strong>Apply</strong> loads the matching rows into the normal results table. <strong>Download</strong>
applies the same criteria and exports the results immediately. The predefined workbook name includes
the selected date range (or <code>all-dates</code>) and an IST generation timestamp.</p>
<p>Use <strong>User Group Mapping</strong> to maintain group membership. At least one Created By or
Assigned To source must remain selected.</p>
""",
    },

    # ── 7. ACTIVITY LOGS ──────────────────────────────────────────────────────
    {
        "id":    "logs",
        "title": "📋 Activity Logs",
        "content": """
<h3>Activity Logs</h3>
<p>The Search module writes activity logs to:</p>
<p><code>&lt;project_root&gt;/search/logs/search.log</code></p>
<p>Logs rotate at <strong>5 MB</strong> and keep <strong>7 backups</strong>.</p>
<h4>What is logged</h4>
<ul>
  <li>Server startup and data load events</li>
  <li>Every search query (keyword, filters, result count)</li>
  <li>User group save and refresh operations</li>
  <li>Errors and exceptions with full tracebacks</li>
  <li>Filter option loads and page renders</li>
</ul>
<h4>Log format</h4>
<p><code>YYYY-MM-DD HH:MM:SS [LEVEL] search — message</code></p>
""",
    },

    # ── 8. TROUBLESHOOTING ────────────────────────────────────────────────────
    {
        "id":    "troubleshoot",
        "title": "🔧 Troubleshooting",
        "content": """
<h3>Troubleshooting</h3>

<h4>❌ "0 Results" after search</h4>
<p>Check that the correct sources are checked and the status/priority filter is
not too restrictive. Try searching with <strong>Short Description</strong> only
and no filters first.</p>

<h4>❌ Users missing from group mapping</h4>
<p>Click <strong>Refresh Users</strong> in the User Groups modal to re-scan the
data files. New engineers will appear in the user list after refreshing.</p>

<h4>❌ New route returns 404</h4>
<p>Restart the server after replacing files. Python caches old bytecode
(<code>.pyc</code>) — a restart is required to pick up changes.</p>

<h4>❌ Date filter returns nothing</h4>
<p>The selected date column may be empty for many tickets. Try switching between
Created Date and Resolved Date in the date field dropdown.</p>

<h4>❌ Download says "No results available"</h4>
<p>Run a search first. The download export reads from the last search result set —
it will be empty if no search has been performed in this session.</p>

<h4>❌ Group names case-sensitive</h4>
<p>Group names are case-sensitive — "L1" and "l1" are treated as different groups.
Use consistent naming when creating and filtering by groups.</p>
""",
    },
]


@search_help_bp.route("/api/help/search")
def search_help_api():
    return jsonify({
        "module_title": "Search — Help",
        "topics": _TOPICS,
    })
