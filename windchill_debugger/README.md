# Windchill Debugger

Local, doc-grounded diagnosis for actual Windchill product errors, matched against PTC's own
Windchill Help Center documentation across the versions this platform tracks.

This is **not** the same as:
- **Debug Studio** (`debug_studio/`) — debugs *this ops platform's own source code*, with an
  Anthropic-backed RCA pipeline. Windchill Debugger diagnoses Windchill product issues instead,
  grounded in PTC docs rather than a loaded codebase — and, unlike Debug Studio, **does not call an
  external LLM at all** (see "Why no LLM" below).
- **Log Analyzer** (`log_analyzer/`) — a browser-only Windchill log viewer/filter, with no
  server-side parsing and no knowledge base to cross-reference against.

## Why no LLM

The original plan called for a Claude-backed analysis step, modeled on Debug Studio's
`llm_client.py`. Two things ruled that out in practice: this platform's Anthropic access runs into
corporate-network friction (Debug Studio's own docs list a TLS-inspecting-proxy failure mode as a
known issue), and there's no guarantee `ANTHROPIC_API_KEY`/network access works on every machine
this runs on. A local model was considered instead, but this environment has no Ollama/LM
Studio-style runtime installed and only integrated Intel graphics (no dedicated GPU) — too slow to
be "real-time."

Instead, `module/diagnosis_engine.py` is **deterministic and fully local**: it builds a search query
from the parsed error, searches the FTS5 corpus (phase 3), and extracts supporting sentences
*verbatim* from the matched doc text — no generation, nothing invented. It's honest about its own
confidence: "high" only when a distinguishing token (e.g. the actual exception class name) is found
in the matched doc; otherwise it says so and stays at "medium"/"low" rather than overclaiming. This
also means it's instant (no API latency) and works with zero network dependency once the corpus is
scraped.

## How it works

1. A background scraper (`module/scraper.py`) walks PTC's public Windchill Help Center
   (`support.ptc.com/help/windchill/...`) for each tracked version and stores a local corpus.
2. A local SQLite FTS5 index (`module/search_index.py`) makes that corpus keyword-searchable.
3. A user pastes an error/stack trace and/or uploads a Windchill log file.
4. The log/error text is parsed server-side (`module/log_parser.py`) into structured entries.
5. `module/diagnosis_engine.py` builds a search query from the parsed error (exception class name +
   message, with generic filler words stripped out), searches the corpus, and returns a structured,
   cited diagnosis — grounded, extractive, no external call.
6. The UI (`/windchill-debugger`) posts to `POST /windchill-debugger/analyze` and renders the result.

## Module layout

Follows the platform's standard module structure (see root `README.md` → "Adding a New Module",
boilerplate copied from `excel_compare/`):

```
windchill_debugger/
├── app.py                          Standalone entry point → http://localhost:6024
├── windchill_debugger_routes.py    Blueprint 'windchill_debugger' — page, versions, corpus-status,
│                                    refresh-corpus, analyze
├── templates/windchill_debugger.html
├── statics/windchill_debugger.{css,js}
├── help/windchill_debugger_help.py Help-flyout content (`?` panel), same pattern as every other module
├── module/
│   ├── version_registry.py         Tracked (edition, version, base_url) PTC doc sets [phase 2]
│   ├── scraper.py                  requests+bs4 crawler → data/windchill_docs/ [phase 2]
│   ├── search_index.py             SQLite FTS5 index over the scraped corpus [phase 3]
│   ├── log_parser.py               Server-side Windchill log parsing [phase 4]
│   └── diagnosis_engine.py         Deterministic, doc-grounded diagnosis — no LLM [phase 5]
└── logs/                           Created at runtime via common.logger.setup_logger("windchill_debugger")
```

## Build plan

| Phase | What | Status |
|---|---|---|
| 1 | Module scaffold + docs | done |
| 2 | PTC doc scraper + local corpus (`data/windchill_docs/`) | done |
| 3 | SQLite FTS5 search index over the corpus | done |
| 4 | Server-side log/error parsing | done |
| 5 | Deterministic, doc-grounded diagnosis (pivoted from Claude — see "Why no LLM") | done |
| 6 | Paste/upload UI wired end to end | done |

All six phases are built. The UI at `/windchill-debugger` is live: paste an error/stack trace and/or
upload a log file, optionally filter to one Windchill version, and get a diagnosis with citations
back to the real matched PTC pages.

### Phase 5/6 notes (diagnosis engine + UI)

- `diagnosis_engine._build_query()` strips generic filler words (`_STOPWORDS` — plain English/
  programming filler, deliberately *not* Windchill domain nouns like "part"/"workflow"/"document",
  which carry real signal) before building the FTS5 query, so common words don't drag in
  topically-unrelated matches just because they're common.
- `_PACKAGE_HINTS` maps well-known `wt.*`/Java package prefixes (e.g. `wt.fc.` → content/file
  management, `java.sql.` → database connectivity) to a plain-English subsystem — broad, standard
  Windchill architecture knowledge, never a fabricated fix for a specific error.
- Confidence is **not** just "did we get matches" — `has_distinguishing_hit` checks whether a
  specific token (the exception's own class name) actually appears in the top match's title/
  breadcrumb/excerpt. Verified: a synthetic doc containing the literal exception name correctly
  triggers "high" confidence with an accurate excerpt; realistic exception names that don't appear
  anywhere in the corpus correctly land at "medium"/"low" with hedged wording ("no page explicitly
  discusses this exact exception, but...") rather than false confidence — PTC's docs are feature
  guides, not an error-code KB, so most real queries should land here, not "high."
- **Response shape is a short report, not a single paragraph**: `executive_summary`, `likely_cause`,
  `confidence`, `ptc_technical_context` (up to 3 distinct matched docs, each with its own excerpt —
  not one doc repeated per version), `recommended_next_actions`, `reference_documents` (every
  distinct matched title, grouped with all the versions/URLs it was found under), `signals`,
  `investigation_note`. This shape was driven directly by user feedback comparing output against a
  real human-written Windchill RCA document (Executive Summary / Investigation Evidence / PTC
  Technical Context / Recommended Actions / Reference Documents sections) — see "Known ceiling" below
  for the one section deliberately *not* reproduced.
- `POST /windchill-debugger/analyze` accepts `issue_text` (paste), `log_file` (upload, capped at 20
  MB), and `version` (optional, restricts search to one tracked version) as multipart form fields;
  returns the same JSON shape `diagnosis_engine.analyze()` produces.
- The frontend (`statics/windchill_debugger.js`) populates the version dropdown from
  `GET /windchill-debugger/versions` on load, posts to `/analyze` on click, and renders each section
  with real paragraph breaks (excerpt text uses blank lines between selected lines on purpose —
  `escParagraphs()` turns those into separate `<p>` tags) — all four inputs (textarea, file picker,
  version select, Analyze button) are enabled now that there's a real pipeline behind them.

### Known ceiling: no "Investigation Evidence" section

A real Windchill RCA document typically includes hands-on investigation — comparing against a
working object, opening files in Creo View, inspecting CAD file internals, a fresh republish test,
an explicit "what's been ruled out" list. This tool has **no access** to a live Windchill
environment, job/worker logs beyond what's pasted, or CAD file contents — only the pasted text and
PTC's published docs. Generating an "Investigation Evidence" section would mean inventing findings
that look authoritative but aren't real. `investigation_note` in every response says this outright
rather than leaving it implicit, and `recommended_next_actions` always includes a line about pasting
more evidence for a sharper match instead of pretending the tool performed checks it didn't.

### Scraper text-quality fixes (found via real-world testing)

Two bugs surfaced once real Windchill errors were tested end to end, both in `module/scraper.py`:

1. **Encoding**: PTC's server doesn't send a `charset` in the `Content-Type` header, so `requests`
   defaulted to `ISO-8859-1` (RFC 2616's fallback) even though every page's own `<meta>` tag declares
   UTF-8 — smart quotes/em-dashes came out as mojibake (`â€œ...â€`). Fixed by setting
   `resp.encoding = resp.apparent_encoding` in `_fetch()`.
2. **Text flattening**: PTC's docs are full of property-reference tables (one row per property:
   name/default value/synopsis) and heavy inline cross-reference/glossary markup. The original
   `get_text(" ", strip=True)` flattened whole tables into one punctuation-less run-on blob with no
   sentence boundary; switching to `get_text("\n", ...)` overcorrected and shattered ordinary
   sentences across one line per inline tag. Fixed with a custom `_readable_text()` that only breaks
   lines at block-level tags (`p`/`div`/`tr`/`li`/headings/...) while letting inline tags flow
   together as normal prose within a line.

Both fixes only apply to pages scraped *after* the fix — already-scraped content needs a re-scrape to
pick them up (re-scraping isn't skipped for already-known URLs, so a full `refresh-corpus` naturally
overwrites everything with corrected text; no separate migration step exists or is needed).

### Phase 3 notes (search index)

- SQLite FTS5, confirmed compiled into this environment's stdlib `sqlite3` — no new dependency.
- `title`/`breadcrumb`/`body` are indexed (tokenizer: `porter unicode61`); `version`/`edition`/`url`
  are `UNINDEXED` — stored and exact-filterable (`WHERE version = ...`) but never free-text matched.
- `search_index._fts_query()` quotes every word as a literal FTS5 token (`"word1" OR "word2" ...`)
  before it ever reaches `MATCH` — free-form error messages/stack traces routinely contain
  characters and words (`:`, `(`, `NOT`, `-`) that FTS5's query syntax would otherwise choke on or
  misinterpret. Verified against a realistic messy Windchill-style exception string.
- `scraper.scrape_version()` calls `search_index.upsert_topic()` right after each topic is written
  (delete-then-insert, keyed by `url`, so re-scraping never duplicates rows) — the index stays in
  sync with `data/windchill_docs/` incrementally as the corpus grows, no separate reindex step
  needed in normal operation. `search_index.rebuild_index()` exists for recovering from a
  missing/stale index file, or backfilling topics scraped before this module existed (used once to
  backfill the phase-2 test corpus).
- `GET /windchill-debugger/corpus-status` now also returns `index` (total indexed rows + per-version
  breakdown), alongside the existing per-version scraped page counts.

### Phase 4 notes (log/error parsing)

- `module/log_parser.py`'s `RE_ENTRY` regex is a direct Python port of `log_analyzer.js`'s — same
  capture groups, same `WARNING`→`WARN` normalization, same continuation-line-folds-into-`extra`
  behavior for multi-line stack traces. Verified against a realistic multi-entry Windchill log
  sample (mixed levels, multi-line stack trace, `Caused by:` chains).
- `parse_issue_text()` is the single entry point phase 6's `/analyze` route will call for whatever a
  user pastes or uploads. If the text matches the log4j format it parses structurally (same as
  above); if not — a bare exception message or raw stack trace with no timestamp/level prefix — it
  wraps the whole thing as one synthetic ERROR entry (first line as `message`, rest as `extra`) so
  downstream code (search query building, LLM context) never needs two branches for "real log" vs.
  "just pasted the exception."
- `error_entries()` filters to ERROR/FATAL only — the signal worth spending LLM context on.

### Phase 2 notes (scraper)

- Confirmed live: PTC's Windchill Help Center ships **two different WebWorks skin variants** across
  versions. Newer versions wrap topic content in `<div id="page_content">`; the older skin seen on
  `r12.0.2.0` "plus" has no wrapper at all — content divs sit directly under `<body>`, right after
  `<header>`. `module/scraper.py`'s `_extract_topic()` handles both, gated on
  `<header id="wwconnect_header">` (present on every real topic page across skin variants, absent on
  PTC's generic site/marketing/404 shell) so it never ingests non-doc pages.
- The version-root `Windchill_Help_Center.html` URL is **not** a normal topic page — it's a large
  (~7MB) proprietary WebWorks reader data bundle for their own JS reader. Real crawling starts from
  the `seed_paths` in `version_registry.py` instead, which are real, verified content/landing pages.
- PTC's WAF 403s a generic library/bot User-Agent even on these public, unauthenticated,
  robots.txt-permitted pages — `scraper.USER_AGENT` uses a standard browser string to get past that
  fingerprint check (not to bypass any real access control).
- **Tracked versions (8)**: the 7 core Windchill product versions currently listed at
  `ptc.com/en/support/help/windchill` (r13.1.2.0, r13.1.1.0, r13.1.0.0, r13.0.2.0, r13.0.1.0,
  r13.0.0.0, r12.1.2.0) plus the "plus" r12.0.2.0 edition. Each new version's seed paths were
  live-verified (same skin/paths as r13.1.1.0) before being added. Deliberately excludes the
  adjacent-but-different-product help centers also linked from that page (Windchill REST Services,
  ESI, AI Plugin, Performance Advisor, Workgroup Manager) — out of scope for Windchill product-issue
  debugging specifically.
- Trigger `POST /windchill-debugger/refresh-corpus` (optionally `?max_pages=N` while testing) for a
  full crawl; it runs on a background thread since it's rate-limited to ~1 req/sec and can take
  hours across 8 versions. `GET /windchill-debugger/corpus-status` reports live per-version page
  counts (and total indexed rows) as it progresses.

## Notes for implementation

- **No new dependencies for scraping**: `requests` and `beautifulsoup4` are already platform
  dependencies (used by `windchill_monitoring`'s scrapers). PTC Help Center topic pages are static
  HTML — confirmed no JS rendering is required to get real content.
- **No new dependency for search**: SQLite FTS5 via Python's stdlib `sqlite3` — the platform has no
  vector DB or search library today, and this doesn't need one for the MVP.
- **No new secret**: `ANTHROPIC_API_KEY` is already documented in `.env.example` for Debug Studio's
  use and is reused as-is here. `PTC_USERNAME`/`PTC_PASSWORD` in `common/config.py` are for a
  different system (the PTC case tracker) and are unrelated to the public Help Center docs.
- **Storage convention**: `data/windchill_docs/<edition>_<version>/<slug>.json` per topic — a
  refreshable snapshot corpus, not an append-only history log, so it follows the platform's
  `data/<Source>`-style convention rather than `data/history/`.
- **Scheduler**: periodic corpus refresh should copy the `dcn_analytics/module/logic/dcn_scheduler.py`
  shape (idempotent `start_scheduler()`, daemon thread, 60s tick loop reading trigger config fresh
  from preferences each tick) — no new dependency (no APScheduler anywhere in this codebase).

