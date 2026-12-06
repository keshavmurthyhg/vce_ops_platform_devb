# =============================================================================
#  WINDCHILL DEBUGGER — HELP CONTENT API
#  windchill_debugger/help/windchill_debugger_help.py
#
#  Register in app.py:
#      from windchill_debugger.help.windchill_debugger_help import windchill_debugger_help_bp
#      app.register_blueprint(windchill_debugger_help_bp)
# =============================================================================

from flask import Blueprint, jsonify

windchill_debugger_help_bp = Blueprint("windchill_debugger_help", __name__)

_TOPICS = [
    {
        "id":    "overview",
        "title": "📋 Overview",
        "content": """
<h3>Windchill Debugger</h3>
<p>Paste a Windchill error message or stack trace, or upload a Windchill log file, and get a
diagnosis grounded in PTC's own Windchill Help Center documentation — across 8 tracked Windchill
versions.</p>
<p>Unlike <strong>Debug Studio</strong> (which debugs this ops platform's own source code) and
<strong>Log Analyzer</strong> (a browser-only log viewer with no knowledge base), Windchill Debugger
is scoped to diagnosing actual Windchill product issues by cross-referencing PTC's official docs.</p>
<p><strong>No external AI call.</strong> Analysis is fully local: your error text never leaves this
server. See "How analysis works" below for why, and what that means for the results.</p>
""",
    },
    {
        "id":    "how-to-use",
        "title": "🚀 How to Use",
        "content": """
<h3>Step-by-Step Guide</h3>
<h4>Step 1 — Describe the issue</h4>
<p>Paste an error message, exception, or stack trace into the text box, and/or choose a Windchill
log file to upload. Either one alone is enough; both together give the analyzer more to work with.</p>
<h4>Step 2 — Optionally pick a version</h4>
<p>If you know which Windchill version is involved, select it from the dropdown to restrict the
search to that version's docs. Leave it on "All versions" to search everything indexed.</p>
<h4>Step 3 — Analyze</h4>
<p>Click <strong>Analyze</strong>. The result is a short report: a Summary, PTC Technical Context
(excerpts from the actual matched documentation, not just one), Recommended Next Actions, and
Reference Documents — with a confidence badge and links to the real PTC pages used.</p>
<h4>What this report is not</h4>
<p>It's not a full RCA investigation. This tool only sees what you paste and PTC's published docs —
it has no access to your Windchill environment, job/worker logs, or CAD file contents, so it can't
compare against a working object, open files in a viewer, or rule things out the way a hands-on
investigation would. Every response says so explicitly (the note at the bottom) rather than leaving
it implicit.</p>
""",
    },
    {
        "id":    "how-it-works",
        "title": "⚙️ How analysis works",
        "content": """
<h3>Fully local, retrieval-grounded — not generative</h3>
<p>The original plan called for a Claude-backed analysis step. Two things ruled that out: this
platform's Anthropic access can run into corporate-network friction, and there's no local LLM
runtime installed here (and no dedicated GPU to run one at usable speed). So instead, analysis
is deterministic:</p>
<ol>
  <li>Your error/log text is parsed into structured entries (exception type, message, stack trace).</li>
  <li>A search query is built from the exception's distinguishing terms — generic filler words are
  stripped out so common words don't drag in unrelated matches.</li>
  <li>The local full-text index (built from the scraped PTC docs) is searched for the best-matching
  topics.</li>
  <li>The explanation shown is pulled <strong>verbatim</strong> from the matched doc's own text —
  nothing is generated or invented.</li>
</ol>
<p><strong>Confidence is honest, not optimistic.</strong> "High" confidence only appears when the
exception's own class name is actually found in the matched documentation. Since PTC's Help Center
is a feature guide, not an error-code knowledge base, most real queries will land at "medium" or
"low" — topically related documentation, not a page that explicitly names your exact exception. The
tool says so rather than pretending otherwise.</p>
""",
    },
    {
        "id":    "corpus",
        "title": "📚 Documentation corpus",
        "content": """
<h3>What's indexed</h3>
<p>8 Windchill versions are tracked: r13.1.2.0, r13.1.1.0, r13.1.0.0, r13.0.2.0, r13.0.1.0,
r13.0.0.0, r12.1.2.0, and the "plus" r12.0.2.0 edition — the core product versions currently listed
on PTC's own Windchill Help Center index page.</p>
<p>The corpus is built by a background crawler, rate-limited to be polite to PTC's servers (roughly
1 page/second), which can mean a full refresh across all 8 versions takes a while. Use
<code>GET /windchill-debugger/corpus-status</code> to check per-version page counts and whether a
refresh is currently running, and <code>POST /windchill-debugger/refresh-corpus</code> to trigger
one manually.</p>
""",
    },
]


@windchill_debugger_help_bp.route("/api/help/windchill-debugger")
def windchill_debugger_help():
    return jsonify({
        "module_title": "Windchill Debugger — Help",
        "topics": _TOPICS,
    })
