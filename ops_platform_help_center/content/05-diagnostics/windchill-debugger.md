---
title: Windchill Debugger
---

# Windchill Debugger

**Category:** Diagnostics · **URL:** `/windchill-debugger`

Paste a Windchill error message or stack trace, or upload a Windchill log file, and get a diagnosis
grounded in PTC's own Windchill Help Center documentation, across 8 tracked Windchill versions.
Analysis is fully local — no external AI call, no data leaves the server.

This is a different tool from [Debug Studio](debug-studio.html) (which debugs this ops platform's
own source code) and [Log Analyzer](log-analyzer.html) (a browser-only Windchill log viewer with no
knowledge base) — Windchill Debugger is scoped to diagnosing actual Windchill product issues by
cross-referencing PTC's official documentation.

## Workflow

```workflow
1. Paste an error/stack trace and/or upload a Windchill log file
2. Optionally restrict the search to one Windchill version
3. Click Analyze — the error is parsed, matched against the local doc corpus, and a report is returned
4. Review the Summary, PTC Technical Context excerpts, Recommended Next Actions, and Reference Documents
```

The report deliberately does **not** include an "Investigation Evidence" section — that would mean
comparing against a working object, opening files in a viewer, or inspecting CAD contents, none of
which this tool has access to. Every response says so explicitly rather than implying more than it
did.

## Why no LLM

The original plan called for an externally configured analysis-service step, modeled on Debug Studio's
integration. Two things ruled that out: this platform's Anthropic access can run into corporate-
network friction (Debug Studio documents a TLS-inspecting-proxy failure mode), and there's no local
LLM runtime installed in this environment — and no dedicated GPU to run one at usable speed even if
there were.

Instead, analysis is **deterministic and retrieval-grounded**: the parsed error's distinguishing
terms (exception class name, message, with generic filler stripped out) build a search query against
a local full-text index built from the scraped PTC docs, and the explanation shown is pulled
**verbatim** from the matched documentation — nothing is generated or invented. Confidence is
reported honestly: "high" only when the exception's own class name is actually found in the matched
doc text; otherwise the tool says the match is topical rather than overclaiming, since PTC's Help
Center is a feature guide, not an error-code knowledge base.

## Documentation corpus

8 Windchill versions are tracked — r13.1.2.0, r13.1.1.0, r13.1.0.0, r13.0.2.0, r13.0.1.0, r13.0.0.0,
r12.1.2.0, and the "plus" r12.0.2.0 edition — the core product versions currently listed on PTC's own
Windchill Help Center index page. A background crawler builds the corpus, rate-limited to be polite
to PTC's servers (~1 page/second), so a full refresh across all 8 versions can take a while.

## Requirements

None — no API key, no external network dependency for analysis itself (only the one-time/periodic
corpus scrape needs outbound access to `support.ptc.com`).

## Key files

`windchill_debugger/windchill_debugger_routes.py` · `windchill_debugger/module/version_registry.py` ·
`windchill_debugger/module/scraper.py` · `windchill_debugger/module/search_index.py` ·
`windchill_debugger/module/log_parser.py` · `windchill_debugger/module/diagnosis_engine.py` ·
`windchill_debugger/help/windchill_debugger_help.py`
