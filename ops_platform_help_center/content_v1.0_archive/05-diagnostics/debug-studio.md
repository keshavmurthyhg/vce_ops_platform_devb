---
title: Debug Studio
---

# Debug Studio

**Category:** Diagnostics · **URL:** `/debug-studio`

Load any local folder, keyword-search it, preview file structure, understand any block of code
with zero external calls, then get an AI-assisted (Claude/Anthropic API) root-cause analysis and a
staged, reviewable diff-based fix that only touches disk on explicit Apply.

![Debug Studio page](../../assets/screenshots/debug_studio/debug-studio.png)

## Workflow

```workflow
1. Load a folder — type/paste a path, or click Browse... for a native folder dialog — indexes files into an in-memory workspace (one active at a time, not persisted)
2. Search by keyword or regex, optionally filtered by extension/case-sensitivity
3. Preview any file's content and structural outline
4. Explain Code: click any line to see what its enclosing block does and why (local, no AI) — HTML blocks also get a live rendered preview card
5. Linked Code: for the selected block, see the exact code from other files it depends on (the CSS rule styling it, the JS reacting to it, a called function's real definition)
6. Mark files as analysis targets, then Analyze: describe the issue, get a root cause + explanation + full replacement content per file — staged, not written
7. Review the staged diff, hand-edit if needed (re-diffs against the original)
8. Apply (writes to disk, with a timestamped backup made first) or Discard (no disk write)
```

![Workspace loaded — file tree on the left, Load/Browse controls above](../../assets/screenshots/debug_studio/workspace-loaded.png)

![A previewed file — syntax-highlighted code, line numbers, and a function/class outline](../../assets/screenshots/debug_studio/file-preview.png)

## Explain Code

Every line number in the preview becomes clickable once a file is loaded. Clicking one finds its
enclosing block — function/class for Python (via `ast`), function/class/arrow-const for JS/TS,
top-level tag/section for HTML (nesting supported), rule block for CSS, `function` blocks for
PowerShell, and blank-line chunks for anything else — highlights it in the code, and shows:

- **What it does** — signature/selector/tag plus the calls it makes
- **Why** — decorators, plus a *count* of other places in the *loaded workspace* that reference
  this block by name (found via a plain text search across the already-indexed files) — a summary,
  not a list, so it doesn't duplicate what Linked Code already shows in full
- **Preview** (HTML blocks only) — a live rendered card, styled with CSS resolved from the file's
  own `<style>`/`<link>` tags (including `url_for('static', filename=...)`) and, one level up
  through `{% extends %}`, the base template. This is a best-effort *static* render — no live app
  or server data is behind it, so Jinja tags like `{{ env.label }}` show as literal placeholder text.
- A **"See linked code (N) →"** button, when there are cross-file references — jumps to the
  **Linked Code** tab

![Clicking a function in the outline — inline "What it does" / "Why" breakdown appears above the code](../../assets/screenshots/debug_studio/explain-inline.png)

The **Explain Code** tab on the right shows this same breakdown for every block in the file at
once. All of it — grouping, cross-references, and the render card — is local static analysis with
no network call and no credentials required, unlike Analyze below.

![Explain Code tab — every function/class in the file, each with What it does / Why](../../assets/screenshots/debug_studio/explain-code-tab.png)

## Linked Code

Once a block is selected (via a preview click, an outline item, or an Explain Code card), the
**Linked Code** tab shows the *exact code* — not just a matching line, the full enclosing block —
from other files it depends on:

- An HTML element → the CSS rule(s) styling it by id/class, and any JS function referencing it
- A CSS rule → the HTML element(s) using that class/id
- A function/class → the real source of the functions it calls, when defined in the workspace

![Linked Code tab — the exact calling code from two other files that reference the selected function](../../assets/screenshots/debug_studio/linked-code-tab.png)

This resolves each cross-file reference to its full block by re-running the same per-language
grouper against the referencing file and finding the smallest group containing that line — a
single workspace-wide scan, cached per file preview, not per click. Generic/short call names
(`get`, `id`, `read`, …) are excluded as noise since they're almost never workspace-local. Fully
local, same as Explain Code — no AI call.

## Requirements

Explain Code and Linked Code need nothing — both are fully local. `ANTHROPIC_API_KEY` (in `.env`,
or equivalent auth) is only needed for **Analyze & Propose Fix**; everything else works without
it, and Analyze returns a 503 (`LLMConfigError`) until it's set. Three distinct failure messages
you might see from this one feature:

- *"No Anthropic API credentials found"* — key missing from `.env`, or the value isn't a real key
  (real keys are ~100+ chars, start with `sk-ant-`; get one at `console.anthropic.com`). Restart
  the server after editing `.env`.
- *"certificate verify failed: self-signed certificate in certificate chain"* — a corporate
  TLS-inspecting proxy's root cert isn't in Python's trust store (Windows already trusts it). Fix:
  `pip install pip-system-certs` into the server's venv — patches Python to trust the Windows cert
  store, no code changes. Restart the server after installing.
- *"Your credit balance is too low"* — the key is valid and reachable, but the account has no
  usable credits. Add billing at `console.anthropic.com`, or use a different key. Only affects
  Analyze & Propose Fix.

`Browse…` needs a desktop session on the machine running the server (pywebview's native dialog
inside the desktop app shell, or a Tk fallback in a plain browser tab) — on a headless/remote
server, type/paste the path instead.

## Picking up code changes

Debug Studio's server process runs with `use_reloader=False`, so it does **not** auto-reload on
code edits. After updating any `debug_studio/` file, restart the process (`python app.py` or
`python debug_studio/app.py`) and hard-refresh the browser tab to pick up the change.

## Icon rail panels

**About Debug Studio** — a quick reference for the Load → Search → Preview → Analyze → Review → Apply flow, right inside the rail.
![About Debug Studio rail panel](../../assets/screenshots/debug_studio/rail-about-debug-studio.png)

## Clear Workspace

Clears the keyword search input, extension filter, and regex/case-sensitivity checkboxes, re-renders
the file tree, and clears the RCA results panel. Doesn't unload the workspace itself (the loaded
folder stays loaded) — see [UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for
the generic behavior every module starts from.

## Key files

`debug_studio/debug_studio_routes.py` · `module/workspace.py` · `module/keyword_search.py` ·
`module/preview.py` · `module/explain.py` · `module/code_groupers.py` · `module/folder_picker.py` ·
`module/rca.py` · `module/llm_client.py` · `module/fixer.py` · `debug_studio/help/debug_studio_help.py`
