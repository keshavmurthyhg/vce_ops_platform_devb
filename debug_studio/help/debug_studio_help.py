# =============================================================================
#  DEBUG STUDIO — HELP CONTENT API
# =============================================================================
from flask import Blueprint, jsonify

debug_studio_help_bp = Blueprint("debug_studio_help", __name__)

_TOPICS = [
    {
        "id": "overview",
        "title": "📋 Overview",
        "content": """
<h3>Debug Studio</h3>
<p>Load any local codebase, search it by keyword, preview a file's structure, understand what any
block of code does, then get an AI-assisted root cause and fix — staged as a reviewable diff
before it ever touches your files.</p>
<ol>
  <li><strong>Load</strong> — point it at any local folder to index its files, either typed/pasted
      or picked with <strong>Browse…</strong>.</li>
  <li><strong>Search / Preview</strong> — find code by keyword, then open a file to see its
      content and structure without running anything.</li>
  <li><strong>Explain Code</strong> — click any line to see what its enclosing block does and
      why, grouped and (for HTML) rendered right there in the preview. 100% local — no AI call.</li>
  <li><strong>Linked Code</strong> — for whichever block is selected, shows the exact code from
      other files it's tied to (the CSS rule styling it, the JS reacting to it, the real
      definition of a function it calls) — also 100% local.</li>
  <li><strong>Analyze</strong> — describe the bug or paste a traceback; Claude reads the
      selected file(s) and proposes a root cause plus a fix.</li>
  <li><strong>Review &amp; Apply</strong> — the fix is staged as a working copy with a diff
      against the original. Edit it if needed, then Apply to overwrite the real file (a
      timestamped backup is made first) or Discard.</li>
</ol>
<p>Nothing is written to your codebase until you click Apply.</p>
""",
    },
    {
        "id": "how-to-use",
        "title": "🚀 How to Use",
        "content": """
<h3>Step-by-Step Guide</h3>
<ol>
  <li>Enter or browse to a local project folder and click <strong>Load Codebase</strong>.</li>
  <li>Search or browse the tree, then preview the relevant file.</li>
  <li>Click a line or outline item to inspect its block and linked code locally.</li>
  <li>Click <strong>Use as target</strong> for each file needed to diagnose the issue.</li>
  <li>Describe the bug and click <strong>Analyze &amp; Propose Fix</strong>.</li>
  <li>Review and optionally edit the staged diff. Click <strong>Apply</strong> only when it is
      correct, or <strong>Discard</strong> to leave the source untouched.</li>
</ol>
""",
    },
    {
        "id": "load",
        "title": "📂 Loading a Codebase",
        "content": """
<h3>Loading a Codebase</h3>
<p>Either type/paste the full local path to a folder (e.g. <code>C:\\path\\to\\your\\project</code>)
into the load strip, or click <strong>Browse…</strong> to pick one with a native folder dialog —
then click <strong>Load Codebase</strong>. Debug Studio indexes every file under that folder into a
workspace and shows a file count once done — large or deep folders may show as <em>truncated</em>
if the file count is capped.</p>
<p><strong>Browse…</strong> opens pywebview's native folder dialog when running inside the desktop
app shell (<code>desktop.py</code>); in a plain browser tab it falls back to a Tk folder dialog on
the same machine running the server. Either way, the dialog runs on the server's machine, not
necessarily your browser's — if they differ, type/paste the path directly instead.</p>
<p>Only one workspace is active at a time in the browser — loading a new path replaces the
current one. There's no save/restore between sessions; reload the same path again next time you
open the module.</p>
""",
    },
    {
        "id": "search-preview",
        "title": "🔍 Search & Preview",
        "content": """
<h3>Search</h3>
<p>The search box (left pane) is disabled until a codebase is loaded. Type a keyword and press
Enter to search across every indexed file. Two options and one filter refine it:</p>
<ul>
  <li><strong>regex</strong> — treat the query as a regular expression instead of a literal
      string</li>
  <li><strong>case-sensitive</strong> — otherwise matching ignores case</li>
  <li><strong>ext</strong> — restrict results to one file extension (e.g. <code>py</code>)</li>
</ul>
<h3>Preview</h3>
<p>Click a file in the tree, or a search result, to load it into the middle pane — content plus
a structural outline (functions/classes), read-only. Click <strong>Use as target</strong> to add
the currently previewed file to the analysis context on the right.</p>
""",
    },
    {
        "id": "explain-code",
        "title": "🧩 Explain Code",
        "content": """
<h3>Explain Code</h3>
<p>Once a file is previewed, every line number in the code pane becomes clickable. Click one to
see what its <strong>enclosing block</strong> does and why — the block highlights in the code, and
a panel appears above it with:</p>
<ul>
  <li><strong>What it does</strong> — signature/selector/tag, plus the calls it makes</li>
  <li><strong>Why</strong> — decorators, plus a count of other places in the loaded workspace that
      reference this block by name (a CSS class used in HTML, a Python function called from
      another file, a JS function's callers, etc.) — deliberately just a summary, not a list</li>
  <li><strong>Preview</strong> (HTML blocks only) — a live rendered card showing what that block
      actually looks like, styled with whatever CSS could be resolved from the page (see below)</li>
  <li>A <strong>"See linked code (N) →"</strong> button, when there are cross-file references —
      jumps straight to the <strong>Linked Code</strong> tab, which shows the actual code at each
      reference (not just a location), rather than duplicating that list here</li>
</ul>
<p>The <strong>Explain Code</strong> tab on the right shows the same breakdown for every block in
the file at once, instead of one at a time.</p>
<p><strong>Everything here is 100% local</strong> — plain static analysis (Python's <code>ast</code>,
plus regex/brace-matching for other languages) and a search across the files already loaded into
the workspace. No network call, no AI, no credentials required. This is separate from
<strong>Analyze &amp; Propose Fix</strong> below, which does call Claude.</p>
<h4>What counts as a "block"?</h4>
<ul>
  <li><strong>Python</strong> — function / class (via <code>ast</code>)</li>
  <li><strong>JS / TS / JSX / TSX</strong> — function / class / arrow-const</li>
  <li><strong>HTML</strong> — top-level tag/section (<code>section</code>, <code>div</code>,
      <code>header</code>, <code>nav</code>, <code>script</code>, …), nesting supported</li>
  <li><strong>CSS</strong> — each top-level rule block</li>
  <li><strong>PowerShell</strong> — <code>function</code> blocks</li>
  <li><strong>Anything else</strong> — chunked on blank-line boundaries</li>
</ul>
<h4>About the HTML preview card</h4>
<p>It's a <strong>best-effort, static</strong> render — no live app or server data is behind it.
Jinja tags like <code>{{ env.label }}</code> or <code>{% for %}</code> show up as literal text
since there's nothing to fill them in with. To find CSS, it checks the file's own
<code>&lt;style&gt;</code>/<code>&lt;link&gt;</code> tags (resolving <code>url_for('static',
filename=...)</code> too), and — since child templates usually don't carry their own
<code>&lt;link&gt;</code> tags — one level up through <code>{% extends %}</code> into the base
template. The card only appears for HTML tag/section blocks; other file types show What/Why only,
no preview.</p>
""",
    },
    {
        "id": "linked-code",
        "title": "🔗 Linked Code",
        "content": """
<h3>Linked Code</h3>
<p>Once a block is selected (click a line, an outline item, or an Explain Code card), switch to
the <strong>Linked Code</strong> tab to see the exact code from other files that block is tied to —
not just a matching line, but the full function/rule/element it lives in. This is what makes it
practical to fix placement/CSS/behavior without hunting across files:</p>
<ul>
  <li>An <strong>HTML element</strong> shows the CSS rule(s) that style it by id/class, and any JS
      function that references it</li>
  <li>A <strong>CSS rule</strong> shows the HTML element(s) using that class/id</li>
  <li>A <strong>function/class</strong> shows the real source of the functions it calls (when
      they're defined somewhere in the loaded workspace)</li>
</ul>
<p>Each card is clickable — it opens that file in the preview at the right line. Like Explain Code,
this is entirely local (a workspace-wide text scan plus the same per-language grouping), no AI
call. Generic/very short call names (<code>get</code>, <code>id</code>, <code>read</code>, …) are
skipped since they're almost always stdlib/builtin calls, not something defined in your workspace.</p>
""",
    },
    {
        "id": "analyze",
        "title": "🤖 Analyze & Propose Fix",
        "content": """
<h3>Root Cause &amp; Fix</h3>
<p>Add one or more files as targets (via <strong>Use as target</strong> in the preview pane),
describe the bug or paste a traceback/error message into the text box, then click
<strong>Analyze &amp; Propose Fix</strong>.</p>
<p>Debug Studio sends the target file(s) and your description to Claude (Opus), which returns:</p>
<ul>
  <li>A short <strong>root cause</strong> statement</li>
  <li>A longer <strong>explanation</strong> of why it happens and how the fix addresses it</li>
  <li>Full replacement content for each file that needs to change — it only changes what's
      needed and preserves existing style/formatting/unrelated logic</li>
</ul>
<p>If no confident fix is possible, it returns an explanation with no proposed file changes
rather than guessing.</p>
""",
    },
    {
        "id": "review-apply",
        "title": "✅ Review, Apply & Discard",
        "content": """
<h3>Reviewing a Proposed Fix</h3>
<p>Each changed file shows as a diff against the original in the results panel. You can hand-edit
the proposed content directly — editing re-diffs it against the original so the preview always
reflects what would actually be written.</p>
<h4>Apply</h4>
<p>Click Apply to overwrite the real file on disk. A timestamped backup of the original is made
first, so an unwanted change can always be restored manually from the backup.</p>
<h4>Discard</h4>
<p>Drops the staged fix for that file without touching the real file. Nothing was written to
disk in the first place, so Discard is just cleanup of the in-memory staged copy.</p>
""",
    },
    {
        "id": "results",
        "title": "📊 Results & Output",
        "content": """
<h3>Results &amp; Output</h3>
<ul>
  <li><strong>Search results</strong> — matching files and lines from the indexed workspace.</li>
  <li><strong>Explain Code</strong> — local block summaries, references, and supported HTML previews.</li>
  <li><strong>Linked Code</strong> — related definitions, callers, selectors, and elements.</li>
  <li><strong>Analysis</strong> — an AI-generated root cause, explanation, and proposed replacement
      content for affected files.</li>
  <li><strong>Working copy</strong> — an editable staged diff; it does not alter source files.</li>
</ul>
<p>Applying a proposal overwrites the selected source file only after creating a timestamped backup.
Discarding removes the staged copy without changing the codebase.</p>
""",
    },
    {
        "id": "logs",
        "title": "📋 Activity Logs",
        "content": """
<h3>Activity Logs</h3>
<p>Debug Studio activity is logged to:</p>
<p><code>&lt;project_root&gt;/debug_studio/logs/debug_studio.log</code></p>
<p>Logs rotate at <strong>5 MB</strong> and keep <strong>7 backups</strong>.</p>
<ul>
  <li>Page and codebase loads, including indexed file counts</li>
  <li>AI explanation/analysis completion details</li>
  <li>Applied fixes and backup paths</li>
  <li>Folder-picker, analysis, and explanation failures with tracebacks</li>
</ul>
""",
    },
    {
        "id": "troubleshoot",
        "title": "🔧 Troubleshooting",
        "content": """
<h3>Troubleshooting</h3>
<h4>❌ "Load Codebase" fails or shows 0 files</h4>
<p>Confirm the path exists on the machine running the server (not your local browser machine, if
they differ) and that it's a folder, not a file.</p>
<h4>❌ Explain Code / click-to-group isn't showing up at all</h4>
<p>This module's server process does <strong>not</strong> auto-reload on code changes
(<code>use_reloader=False</code>) — if Debug Studio was updated, the running server still has the
old code in memory until it's restarted. Stop and re-run <code>python app.py</code> (or
<code>python debug_studio/app.py</code> for the standalone version), then hard-refresh the browser
tab (Ctrl+Shift+R) to bust any cached JS/CSS, and reload the codebase again.</p>
<h4>❌ No "Preview" render card appears when I click a line</h4>
<p>The render card only appears for <strong>HTML</strong> blocks (tag/section groups) — Python,
JS, CSS, and PowerShell blocks show What/Why text only, no preview, by design. If you clicked
inside an HTML file and still see no card: confirm the enclosing block is actually a section-level
tag (a line inside <code>&lt;head&gt;</code> or very deeply nested markup may not resolve to a
group at all — the panel will say so), and see the reload note above if the feature is missing
entirely rather than just not rendering for that click.</p>
<h4>❌ Render card preview looks unstyled or wrong</h4>
<p>CSS resolution is best-effort: it reads the file's own <code>&lt;style&gt;</code>/
<code>&lt;link&gt;</code> tags (including <code>url_for('static', filename=...)</code>) plus one
level up through <code>{% extends %}</code> into the base template. Deeper template chains,
dynamically-injected styles, or external (http/https) stylesheets aren't resolved, so some
templates will preview only partially styled.</p>
<h4>❌ "Browse…" does nothing or errors</h4>
<p>It opens a dialog on the machine running the server. Inside the desktop app shell it uses
pywebview's native picker; in a plain browser tab it falls back to Tk, which needs a desktop
session on that machine — a headless/remote server has neither, and the endpoint returns a 503.
Type/paste the path directly in that case.</p>
<h4>❌ Linked Code tab is empty for a block that clearly has related CSS/JS</h4>
<p>Linked Code only resolves names that exist as an id/class (HTML/CSS) or an actual function/class
call — dynamically-constructed names (built from a variable, e.g. <code>class="card-" + key</code>)
or references outside the loaded folder won't be found. Also check that the relevant file is
inside the loaded workspace and under the search-size limit (2&nbsp;MB per file).</p>
<h4>❌ Analyze &amp; Propose Fix button stays disabled</h4>
<p>You need at least one target file (via <strong>Use as target</strong> in the preview pane) and
a non-empty issue description before analysis can run.</p>
<h4>❌ Analysis fails with a configuration/service error</h4>
<p>This applies to <strong>Analyze &amp; Propose Fix</strong> only (Explain Code and Linked Code
need no credentials). It calls the Anthropic API directly and needs valid API credentials
configured on the server (<code>ANTHROPIC_API_KEY</code> in <code>.env</code>, or an equivalent
auth setup) — ask an admin to check the server's environment if this keeps happening. A few
distinct failure messages you might see for this same feature:</p>
<ul>
  <li><strong>"No Anthropic API credentials found"</strong> — either <code>ANTHROPIC_API_KEY</code>
      isn't set in <code>.env</code> at all, or the value there isn't a real key (a real key is
      ~100+ characters and starts with <code>sk-ant-</code> — get one from
      <code>console.anthropic.com</code> under API Keys). Restart the server after editing
      <code>.env</code> — env vars only load at process startup.</li>
  <li><strong>"certificate verify failed: self-signed certificate in certificate chain"</strong> —
      a corporate network security proxy is intercepting HTTPS with its own root certificate,
      which Python's own trust store doesn't know about (Windows already trusts it). Fix: install
      <code>pip-system-certs</code> into the server's venv
      (<code>pip install pip-system-certs</code>) — it patches Python to also trust the Windows
      certificate store, no code changes needed. Restart the server afterward.</li>
  <li><strong>"Your credit balance is too low"</strong> — the key is valid and the connection
      works, but the Anthropic account behind it has no usable credits. Add credits/billing at
      <code>console.anthropic.com</code> under Plans &amp; Billing, or use a different key that
      has them. This only affects Analyze &amp; Propose Fix — everything else in Debug Studio
      keeps working with no credits at all.</li>
</ul>
<h4>❌ Proposed fix looks wrong or touches unrelated code</h4>
<p>Hand-edit the staged content in the diff view before Apply, or Discard and re-run Analyze with
a more specific issue description and fewer/more precise target files.</p>
<h4>❌ Applied a fix I didn't want</h4>
<p>Apply always writes a timestamped backup of the original file first — restore from that backup
to undo.</p>
""",
    },
]


@debug_studio_help_bp.route("/api/help/debug-studio")
def debug_studio_help_api():
    return jsonify({"module_title": "Debug Studio — Help", "topics": _TOPICS})
