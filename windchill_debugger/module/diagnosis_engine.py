"""
windchill_debugger/module/diagnosis_engine.py

Deterministic, retrieval-grounded diagnosis for a parsed Windchill issue —
no LLM call. This replaces the originally planned "Claude-backed analysis"
phase: this platform's Anthropic access runs into corporate-network
friction (see debug_studio's documented TLS-inspecting-proxy failure
mode), and this machine has no local LLM runtime and no dedicated GPU, so
a local model would be too slow to be useful either. Instead, this builds
on what's already real and dependency-free: module/log_parser.py's
structured entries and module/search_index.py's FTS5 corpus search.

Everything here is extractive, not generative — excerpt text is pulled
verbatim from matched PTC doc text, never synthesized.

IMPORTANT SCOPE NOTE: this tool only ever sees two things — the text a
user pastes/uploads, and PTC's published Help Center documentation. It has
no access to a live Windchill environment, job/worker logs beyond what was
pasted, or CAD file internals. A real investigation report (comparing
against a working object, opening files in the viewer, inspecting source
CAD geometry, trying a fresh republish, ruling out specific causes one by
one) requires exactly that kind of hands-on access this tool doesn't have.
So the output below deliberately does NOT include an "Investigation
Evidence" or "What's Been Ruled Out" section — fabricating one would look
authoritative while being invented. `investigation_note` in the response
says this explicitly rather than leaving it implicit.

analyze() is the single entry point the /analyze route calls. Output:
{
    executive_summary: str,
    likely_cause: str,
    confidence: "high" | "medium" | "low" | "none",
    ptc_technical_context: [{title, breadcrumb, url, version, edition, excerpt}, ...]  up to 3, one per distinct doc title
    recommended_next_actions: [str, ...],
    reference_documents: [{title, breadcrumb, versions: [{version, edition, url}, ...]}, ...],  every distinct matched title
    signals: {exception_classes, package_hint, additional_errors},
    is_structured_log: bool,
    investigation_note: str,
}
"""

import re

from windchill_debugger.module.log_parser import parse_issue_text
from windchill_debugger.module.search_index import search

_INVESTIGATION_NOTE = (
    "This analysis is based only on the text you provided and PTC's published Windchill "
    "documentation — it has no access to your Windchill environment, job/worker logs beyond what "
    "you pasted, or CAD file contents. It cannot perform environment-specific investigation (e.g. "
    "comparing against a working object, opening files in a viewer, inspecting source CAD geometry, "
    "or a fresh republish test). If you have that kind of evidence, include it in the paste box for "
    "a sharper match, or use the matched documentation below as a starting reference for your own "
    "investigation."
)

# Well-known Windchill/Java package prefixes -> plain-English subsystem.
# Deliberately conservative: broad, well-established architecture
# knowledge (which subsystem an exception package belongs to), never a
# specific fabricated remediation for a specific error.
_PACKAGE_HINTS = [
    ("wt.fc.",        "Content/file management (vaulting, checkout/download, file storage)"),
    ("wt.pom.",       "Persistent object model / database layer"),
    ("wt.method.",    "Method Server invocation / remote method execution"),
    ("wt.workflow.",  "Workflow / process management"),
    ("wt.epm.",       "EPMDocument / CAD document management"),
    ("wt.part.",      "Part / product structure management"),
    ("wt.change.",    "Change management (change notices/requests)"),
    ("wt.doc.",       "Document management"),
    ("wt.enterprise.", "Enterprise/organization data"),
    ("wt.access.",    "Access control / permissions"),
    ("wt.org.",       "Organization/team management"),
    ("wt.session.",   "Session management"),
    ("wt.load.",      "Data loader"),
    ("wt.query.",     "Query/search engine"),
    ("java.sql.",     "Database connectivity (JDBC)"),
    ("java.lang.OutOfMemoryError", "JVM memory/heap exhaustion"),
    ("javax.naming.", "Directory service / authentication (LDAP)"),
    ("java.net.",     "Network connectivity"),
]

_EXCEPTION_RE = re.compile(r"\b([A-Za-z_][\w]*(?:\.[A-Za-z_][\w]*)+(?:Exception|Error))\b")
_WORD_RE = re.compile(r"[A-Za-z0-9_]+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")

# Generic English/programming filler that shows up in virtually every error
# message and every doc page — excluded from the search query so it doesn't
# drag in topically-unrelated matches just because they share these common
# words. Deliberately does NOT include Windchill domain nouns (part,
# workflow, document, vault, ...) — those carry real signal about which
# subsystem is involved and should stay in the query.
_STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "if", "then", "else", "for", "to", "of", "in", "on",
    "at", "by", "with", "from", "into", "during", "could", "not", "no", "is", "are", "was", "were",
    "be", "been", "being", "this", "that", "these", "those", "it", "its", "as", "up", "down",
    "get", "got", "set", "see", "log", "logs", "error", "errors", "exception", "exceptions",
    "fail", "failed", "failure", "issue", "issues", "problem", "problems", "please", "details",
    "detail", "occurred", "occur", "when", "while", "object", "objects", "access", "update",
    "updated", "handle", "handling", "call", "called", "invoke", "invoked", "method", "user",
    "value", "values", "null", "cannot", "unable", "found", "cause", "caused", "java", "lang",
    "end", "job", "with", "does", "exist",
}

MAX_CONTEXT_DOCS = 3
MAX_EXCERPT_LINES = 4
MAX_EXCERPT_CHARS = 500


def _extract_exception_classes(text):
    """Dotted Java exception/error class names found in the text, most
    specific (longest) first — e.g. 'wt.fc.FcException'."""
    found = _EXCEPTION_RE.findall(text or "")
    seen, ordered = set(), []
    for cls in sorted(found, key=len, reverse=True):
        if cls not in seen:
            seen.add(cls)
            ordered.append(cls)
    return ordered


def _package_hint(exception_class):
    for prefix, hint in _PACKAGE_HINTS:
        if exception_class.startswith(prefix) or prefix in exception_class:
            return hint
    return None


def _distinguishing_tokens(exception_classes):
    """The specific, rare tokens most likely to distinguish this error from
    generic doc text — the last (most specific) segment of each exception
    class name, e.g. 'FcException' out of 'wt.fc.FcException'. Used both to
    build a focused query and to judge whether a match is actually
    relevant, not just coincidentally sharing common words."""
    return {cls.rsplit(".", 1)[-1] for cls in exception_classes}


def _build_query(primary_entry, exception_classes):
    """Search query text: the error message with generic filler words
    stripped out (so common words don't drag in topically-unrelated
    matches), plus the exception class name(s) and logger — always
    included even if short, since they're the most distinguishing signal.
    search_index._fts_query() handles tokenizing/quoting this safely
    regardless of punctuation."""
    message_tokens = [
        t for t in _WORD_RE.findall(primary_entry.get("message") or "")
        if t.lower() not in _STOPWORDS
    ]
    parts = list(message_tokens)
    parts.extend(exception_classes)
    if primary_entry.get("logger"):
        parts.append(primary_entry["logger"])
    return " ".join(parts)


def _excerpt_for(body_text, query_tokens):
    """Pick the most relevant lines from a matched doc's body — split on
    newlines first (module/scraper.py now preserves paragraph/table-row
    boundaries there), falling back to sentence-punctuation splitting for
    older/oddly-formatted text. Selected lines are joined with blank lines
    between them so they render as distinct paragraphs, not one run-on
    block — this directly replaces the old sentence-joiner, which produced
    unreadable walls of text on table-heavy pages. Returns '' if nothing
    overlaps the query."""
    if not body_text or not query_tokens:
        return ""

    units = [u.strip() for u in body_text.split("\n") if u.strip()]
    if len(units) <= 1:
        units = [u.strip() for u in _SENTENCE_SPLIT_RE.split(body_text) if u.strip()]

    scored = []
    for u in units:
        tokens = {t.lower() for t in _WORD_RE.findall(u)}
        overlap = len(tokens & query_tokens)
        if overlap:
            scored.append((overlap, u))

    if not scored:
        return ""

    top = sorted(scored, key=lambda x: -x[0])[:MAX_EXCERPT_LINES]
    top_set = {u for _, u in top}
    ordered = [u for u in units if u in top_set]

    excerpt = "\n\n".join(ordered)
    if len(excerpt) > MAX_EXCERPT_CHARS:
        excerpt = excerpt[:MAX_EXCERPT_CHARS].rsplit(" ", 1)[0] + "…"
    return excerpt


def _fetch_body(url):
    from windchill_debugger.module.search_index import _connect
    try:
        conn = _connect()
        row = conn.execute("SELECT body FROM topics WHERE url = ? LIMIT 1", (url,)).fetchone()
        conn.close()
        return row[0] if row else ""
    except Exception:
        return ""


def _group_by_title(matches):
    """Every distinct matched doc title, with the list of (version,
    edition, url) it was found under — collapses the same topic appearing
    once per Windchill version into a single reference-documents row."""
    grouped = {}
    order = []
    for m in matches:
        key = m["title"]
        if key not in grouped:
            grouped[key] = {"title": m["title"], "breadcrumb": m["breadcrumb"], "versions": []}
            order.append(key)
        grouped[key]["versions"].append(
            {"version": m["version"], "edition": m["edition"], "url": m["url"]}
        )
    return [grouped[k] for k in order]


def analyze(issue_text, versions=None, top_k=10):
    """Parse issue_text (Windchill log paste/upload or a bare exception),
    search the doc corpus, and return a structured, doc-grounded diagnosis
    report. Never fabricates — excerpts are pulled verbatim from matched
    docs, and reference lists are empty (not guessed) when nothing matches."""
    parsed = parse_issue_text(issue_text)
    error_entries = parsed["error_entries"]

    if not error_entries:
        return {
            "executive_summary": "No error text was found to analyze.",
            "likely_cause": None,
            "confidence": "none",
            "ptc_technical_context": [],
            "recommended_next_actions": [],
            "reference_documents": [],
            "signals": {"exception_classes": [], "package_hint": None, "additional_errors": 0},
            "is_structured_log": parsed["is_structured_log"],
            "investigation_note": _INVESTIGATION_NOTE,
        }

    primary = error_entries[0]
    combined_text = f"{primary['message']} {primary.get('extra') or ''}"
    exception_classes = _extract_exception_classes(combined_text)
    package_hint = _package_hint(exception_classes[0]) if exception_classes else None
    distinguishing = _distinguishing_tokens(exception_classes)

    query_text = _build_query(primary, exception_classes)
    query_tokens = {t.lower() for t in _WORD_RE.findall(query_text)}
    matches = search(query_text, versions=versions, top_k=top_k)

    reference_documents = _group_by_title(matches)

    # Build technical context from up to MAX_CONTEXT_DOCS distinct titles
    # (not the same doc repeated once per Windchill version).
    ptc_technical_context = []
    seen_titles = set()
    for m in matches:
        if m["title"] in seen_titles:
            continue
        seen_titles.add(m["title"])
        body = _fetch_body(m["url"])
        excerpt = _excerpt_for(body, query_tokens) or m["snippet"]
        ptc_technical_context.append({
            "title": m["title"], "breadcrumb": m["breadcrumb"], "url": m["url"],
            "version": m["version"], "edition": m["edition"], "excerpt": excerpt,
        })
        if len(ptc_technical_context) >= MAX_CONTEXT_DOCS:
            break

    if matches:
        top_match = matches[0]
        top_context = ptc_technical_context[0] if ptc_technical_context else None
        top_text = f"{top_match['title']} {top_match['breadcrumb']} {(top_context or {}).get('excerpt', '')}".lower()
        has_distinguishing_hit = any(tok.lower() in top_text for tok in distinguishing)

        num_docs = len(reference_documents)
        num_versions = len({v["version"] for d in reference_documents for v in d["versions"]})

        if has_distinguishing_hit:
            likely_cause = (
                f"Matches Windchill documentation on \"{top_match['title']}\" ({top_match['breadcrumb']})."
            )
            confidence = "high"
            executive_summary = (
                f"This error's exception type was found directly in Windchill documentation on "
                f"\"{top_match['title']}\". {num_docs} related topic(s) matched across {num_versions} "
                f"tracked version(s)."
            )
        else:
            likely_cause = (
                f"No page explicitly discusses this exact exception, but the following Windchill "
                f"documentation is topically related to \"{top_match['title']}\" ({top_match['breadcrumb']})."
            )
            confidence = "medium" if num_docs >= 2 else "low"
            executive_summary = (
                f"No PTC documentation explicitly names this exception. The closest topical match is "
                f"\"{top_match['title']}\" — {num_docs} related topic(s) found across {num_versions} "
                f"tracked version(s). Treat this as a starting point, not a confirmed root cause."
            )

        recommended_next_actions = [
            f"Review \"{d['title']}\" ({', '.join(v['version'] for v in d['versions'])}) — see PTC Technical Context below."
            for d in reference_documents[:3]
        ]
        if package_hint:
            recommended_next_actions.append(f"This exception is in an area related to: {package_hint}.")
        if confidence in ("medium", "low"):
            recommended_next_actions.append(
                "Paste additional context (full stack trace, surrounding log lines, or what you were "
                "doing when this happened) for a sharper match."
            )
        recommended_next_actions.append(
            "Perform environment-specific investigation this tool can't do — see the note below."
        )
    else:
        likely_cause = (
            f"No confident match found in the indexed Windchill documentation ({package_hint})."
            if package_hint else
            "No confident match found in the indexed Windchill documentation for this error."
        )
        executive_summary = (
            "No matching Windchill documentation was found for this error in the indexed corpus."
        )
        confidence = "low"
        recommended_next_actions = [
            "Check GET /windchill-debugger/corpus-status — the relevant Windchill version's docs may not be scraped yet.",
            "Search PTC's support case tracker for this exact exception text.",
        ]
        if package_hint:
            recommended_next_actions.append(f"This exception is in an area related to: {package_hint}.")

    return {
        "executive_summary": executive_summary,
        "likely_cause": likely_cause,
        "confidence": confidence,
        "ptc_technical_context": ptc_technical_context,
        "recommended_next_actions": recommended_next_actions,
        "reference_documents": reference_documents,
        "signals": {
            "exception_classes": exception_classes,
            "package_hint": package_hint,
            "additional_errors": len(error_entries) - 1,
        },
        "is_structured_log": parsed["is_structured_log"],
        "investigation_note": _INVESTIGATION_NOTE,
    }
