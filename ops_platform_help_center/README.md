# Ops Platform Help Center

A standalone, browsable v1.0.0 documentation site for the Ops Platform — every user-facing module, the platform-wide
architecture and data flow, accounts/permissions, settings/themes, and standalone packaging. Built
from the same source facts as the in-app "?" help flyout (`*/help/*_help.py` across the codebase),
reorganized so the whole platform can be read end to end, printed, or linked to directly.

The catalog covers 25 launchable modules in 6 workspaces, including the admin-only Automation
Controls and Notification Controls. The DEVA-only Module Builder is deliberately excluded because
it is a source-authoring utility rather than a deployed user module.

Modeled loosely on PTC's own Windchill Help Center (sidebar navigation, one topic per page).

## Layout

```
ops_platform_help_center/
├── content/            Markdown source of truth — EDIT THIS when a module changes
│   ├── 00-overview/    Platform overview, architecture, accounts/permissions, settings/themes, packaging
│   ├── 01-operations/  ├── 06-admin/   one .md file per module, grouped like the home page's own categories
│   └── ...
├── assets/
│   ├── diagrams/        hand-built SVGs (architecture, request lifecycle, the two governed pipelines)
│   │                    + generated nomenclature-*.png (labeled screenshots, see annotate_nomenclature.py)
│   └── screenshots/      real UI captures, one folder per module (plus login/, home/, platform_ui/)
├── tools/
│   ├── md_to_html.py               tiny dependency-free Markdown → HTML converter
│   ├── build_site.py               renders content/ into the browsable site/
│   ├── capture_screenshots.py      Selenium/Edge script that refreshes assets/screenshots/
│   └── annotate_nomenclature.py    draws labeled callout boxes (Top Bar / Icon Rail / Fly Panel / ...)
│                                    over a real screenshot — regenerate after a layout change
└── site/                 GENERATED — open site/index.html in a browser. Do not hand-edit; rebuild instead.
```

## Keeping this up to date

Whenever a module's routes, settings, or workflow change:

1. Edit the relevant file under `content/<category>/<module>.md`.
2. Rebuild the site:
   ```
   python ops_platform_help_center/tools/build_site.py
   ```
3. Open `ops_platform_help_center/site/index.html` in a browser to check it.

`site/` is fully generated and safe to delete — nothing there should ever be hand-edited, and it's
excluded from version control (see the root `.gitignore`).

### Refreshing screenshots

`tools/capture_screenshots.py` logs into a running `python app.py` (localhost:5000) and captures each
module's landing page. It needs real credentials — the original build used a throwaway admin account
created via `scripts/manage_users.py add` and removed again afterward with
`scripts/manage_users.py remove <username>`, specifically so no real account's password had to be
used or reset. To refresh:

```
python app.py                                              # in one terminal
python ops_platform_help_center/tools/capture_screenshots.py <username> <password>
python ops_platform_help_center/tools/annotate_nomenclature.py   # only needed if the app shell layout changed
python ops_platform_help_center/tools/build_site.py
```

**Safety model baked into that script:** page navigation (GET) is always safe. For the icon rail, it
auto-discovers every rail button at runtime and only clicks the ones whose `onclick` is literally
`openFlyPanel(...)` — i.e. it just slides open a panel showing existing state, nothing more. A button
wired to anything else (a real action — `openAddItemModal()`, `downloadGantt()`, a live
Windchill/Outlook automation trigger, a Release Manager deploy, a Data Rehost pull, etc.) is
deliberately left unclicked and logged as "skip rail icon (not a passive panel)". The only other
interactions are the shared, verified-safe chrome (waffle menu, settings tabs, help flyout, download
panel — opened to look at, never submitted) and `applyTheme(name)` for the theme variants (pure
client-side, no network call). See the safety-rules comment at the top of `capture_screenshots.py`
before adding any capture that involves clicking something new.

### The Help Center icon rail button (live app feature)

Every module page's icon rail now carries a **Help Center** button (open-book icon, just above Clear
workspace — see `common/templates/main.html`) linking to `/help-center/`, a route in the root
`app.py` that serves this folder's generated `site/` via `send_from_directory`. It's reachable by any
logged-in user (same ungated-for-viewers treatment as the `?` help flyout). Only exists on the
combined server — a standalone module package doesn't include `ops_platform_help_center/`, so the
icon 404s there, same as cross-module waffle links in a standalone package.

### Adding a new module page

1. Create `content/<category>/<module-slug>.md` with frontmatter:
   ```yaml
   ---
   title: My New Module
   ---
   ```
2. Add its filename (no extension) to that category's list in `PAGE_ORDER` in `build_site.py` so it
   sorts where you want, and to the category README table in
   `content/00-overview/platform-overview.md`.
3. Rebuild.

### Markdown conventions this converter supports

Headings, paragraphs, **bold**/*italic*/`inline code`, links, images, unordered/ordered lists (single
level, wrapped continuation lines are fine), pipe tables, fenced code blocks, and one custom block for
pictorial step-by-step workflows:

````
```workflow
1. Upload old/new file
2. Server diffs sheet-by-sheet
3. Review results in the browser
4. Download the bundle
```
````

renders as a numbered "stepper" (no JS/diagram-tool dependency, easy to hand-edit later). For a
multi-stage *pipeline* with branches (Cancel/Rollback, etc.) rather than a straight-line workflow,
hand-build an SVG under `assets/diagrams/` instead — see `release-manager-pipeline.svg` for the
pattern (tiered boxes + `<marker>` arrowheads, matching the reference Windchill architecture diagram's
visual style).
