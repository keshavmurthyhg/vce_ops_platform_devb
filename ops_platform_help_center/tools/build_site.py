"""
ops_platform_help_center/tools/build_site.py
==============================================
Renders every Markdown page under content/ into a static, browsable HTML
site under site/ — sidebar navigation grouped by category (mirroring the
folder layout), a client-side search-as-you-type filter over the nav (no
server, no build step needed to view it: just open site/index.html).

Run from anywhere:
    python ops_platform_help_center/tools/build_site.py

Re-run this after editing any file under content/ or assets/.
"""

import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from md_to_html import parse_frontmatter, render  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                       # ops_platform_help_center/
CONTENT_DIR = os.path.join(ROOT, "content")
ASSETS_DIR = os.path.join(ROOT, "assets")
SITE_DIR = os.path.join(ROOT, "site")

# Bump this by hand whenever content/ gets a significant pass (a new module
# added, a restructure, a big screenshot refresh) — shown as a pill next to
# "Help Center" in the topbar, the same way the live app shows its own
# Release Manager-driven version next to the brand name. This one isn't
# wired to Release Manager (this folder isn't a promotable module — see
# release-manager.md's "What's never promotable" list) so it's just a
# plain constant, not a generated build number.
HELP_CENTER_VERSION = "v1.0.0"

CATEGORY_TITLES = {
    "00-overview": "Overview",
    "01-operations": "Operations",
    "02-analytics": "Analytics",
    "03-reports-documents": "Reports & Documents",
    "04-compare-merge": "Compare & Merge",
    "05-diagnostics": "Diagnostics",
    "06-admin": "Admin",
}

# Explicit page order within each category (falls back to alphabetical for
# anything not listed here).
PAGE_ORDER = {
    "00-overview": [
        "platform-overview", "feature-control-index", "preferences-module-settings", "ui-nomenclature", "architecture", "accounts-permissions",
        "settings-themes", "standalone-packaging",
    ],
    "01-operations": [
        "command-center", "operations-center", "windchill-monitoring", "windchill-automation",
        "gantt", "checklist", "incident-closure", "leave-tracker",
    ],
    "02-analytics": ["dcn-analytics", "search"],
    "03-reports-documents": ["report", "bulk", "converter", "rca-diagram"],
    "04-compare-merge": ["excel-compare", "word-compare", "excel-merge"],
    "05-diagnostics": ["servicenow-archived-incident-links", "log-analyzer", "gz-reader", "event-viewer", "debug-studio", "windchill-debugger", "module-map"],
    "06-admin": ["automation-controls", "notification-controls", "env-data-sync", "release-manager", "manage-users", "admin-console"],
}

TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} — Ops Platform Help Center</title>
<link rel="stylesheet" href="{root_prefix}assets/css/help-center.css">
</head>
<body>
<div class="hc-shell">
  <header class="hc-topbar">
    <div class="hc-topbar-left">
      <a class="hc-brand-link" href="{root_prefix}index.html">Ops Platform</a>
      <span class="hc-brand-divider">|</span>
      <span class="hc-page-label">Help Center</span>
      <span class="hc-version-badge" title="Help center content version — bumped by hand on significant content passes">{version}</span>
    </div>
    <div class="hc-topbar-center">
      <input class="hc-search" type="search" placeholder="Search modules and topics..." id="hc-search-input" autocomplete="off">
    </div>
    <div class="hc-topbar-right"></div>
  </header>
  <div class="hc-body">
    <nav class="hc-sidebar" id="hc-sidebar">
      {sidebar}
    </nav>
    <main class="hc-content">
      <div class="hc-breadcrumb">{breadcrumb}</div>
      <article class="hc-article">
        {body}
      </article>
    </main>
  </div>
</div>
<script src="{root_prefix}assets/js/help-center.js"></script>
</body>
</html>
"""


def _title_for(meta, filename):
    return meta.get("title") or filename.replace("-", " ").title()


def _slugify_dir(name):
    return re.sub(r"^\d+-", "", name)


def _collect_pages():
    """Return list of (category_dir, filename_no_ext, title, out_rel_path)."""
    pages = []
    for category_dir in sorted(os.listdir(CONTENT_DIR)):
        cat_path = os.path.join(CONTENT_DIR, category_dir)
        if not os.path.isdir(cat_path):
            continue
        order = PAGE_ORDER.get(category_dir, [])
        files = [f for f in os.listdir(cat_path) if f.endswith(".md")]

        def sort_key(f):
            stem = f[:-3]
            return (order.index(stem) if stem in order else 999, stem)

        for f in sorted(files, key=sort_key):
            stem = f[:-3]
            full = os.path.join(cat_path, f)
            with open(full, encoding="utf-8") as fh:
                text = fh.read()
            meta, _ = parse_frontmatter(text)
            title = _title_for(meta, stem)
            out_rel = f"{category_dir}/{stem}.html"
            pages.append({"category": category_dir, "stem": stem, "title": title, "out_rel": out_rel, "src": full})
    return pages


def _build_sidebar(pages, current_out_rel, root_prefix):
    by_cat = {}
    for p in pages:
        by_cat.setdefault(p["category"], []).append(p)

    html = []
    for cat in sorted(by_cat):
        cat_title = CATEGORY_TITLES.get(cat, _slugify_dir(cat).replace("-", " ").title())
        html.append(f'<div class="hc-nav-group"><div class="hc-nav-group-title">{cat_title}</div><ul>')
        for p in by_cat[cat]:
            active = " class=\"active\"" if p["out_rel"] == current_out_rel else ""
            html.append(f'<li><a href="{root_prefix}{p["out_rel"]}"{active} data-title="{p["title"].lower()}">{p["title"]}</a></li>')
        html.append("</ul></div>")
    return "\n".join(html)


def _copy_static_assets():
    css_dir = os.path.join(SITE_DIR, "assets", "css")
    js_dir = os.path.join(SITE_DIR, "assets", "js")
    diagrams_dir = os.path.join(SITE_DIR, "assets", "diagrams")
    screenshots_dir = os.path.join(SITE_DIR, "assets", "screenshots")
    os.makedirs(css_dir, exist_ok=True)
    os.makedirs(js_dir, exist_ok=True)

    src_css = os.path.join(HERE, "help-center.css")
    src_js = os.path.join(HERE, "help-center.js")
    if os.path.isfile(src_css):
        shutil.copy(src_css, os.path.join(css_dir, "help-center.css"))
    if os.path.isfile(src_js):
        shutil.copy(src_js, os.path.join(js_dir, "help-center.js"))

    if os.path.isdir(os.path.join(ASSETS_DIR, "diagrams")):
        shutil.copytree(os.path.join(ASSETS_DIR, "diagrams"), diagrams_dir, dirs_exist_ok=True)
    if os.path.isdir(os.path.join(ASSETS_DIR, "screenshots")):
        shutil.copytree(os.path.join(ASSETS_DIR, "screenshots"), screenshots_dir, dirs_exist_ok=True)


def _rewrite_asset_paths(body_html, root_prefix):
    """content/*.md reference images as ../../assets/... (relative to the .md
    file's own folder) — rewrite to the site's own assets/ root so both the
    Markdown (viewed on GitHub/editor) and the generated HTML resolve
    correctly without maintaining two different path conventions by hand."""
    return body_html.replace("../../assets/", f"{root_prefix}assets/")


def build():
    # Overwrite in place rather than wiping site/ first — on Windows a stale
    # file handle (antivirus scan, an open browser tab) can make rmtree()
    # fail with WinError 32 for no reason that matters here. Every page and
    # asset gets rewritten below regardless; nothing is left orphaned unless
    # a content/*.md file was deleted, which a clean checkout won't have.
    os.makedirs(SITE_DIR, exist_ok=True)

    pages = _collect_pages()
    _copy_static_assets()

    for p in pages:
        depth = p["out_rel"].count("/")
        root_prefix = "../" * depth

        with open(p["src"], encoding="utf-8") as fh:
            text = fh.read()
        meta, body_text = parse_frontmatter(text)
        body_html = render(body_text)
        body_html = _rewrite_asset_paths(body_html, root_prefix)

        cat_title = CATEGORY_TITLES.get(p["category"], p["category"])
        breadcrumb = f'{cat_title} &rsaquo; {p["title"]}'
        sidebar = _build_sidebar(pages, p["out_rel"], root_prefix)

        html = TEMPLATE.format(
            title=p["title"],
            root_prefix=root_prefix,
            sidebar=sidebar,
            breadcrumb=breadcrumb,
            body=body_html,
            version=HELP_CENTER_VERSION,
        )

        out_path = os.path.join(SITE_DIR, p["out_rel"])
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(html)

    # index.html = a redirect to the platform overview page (not a duplicate
    # render): the overview page's body links are relative to its own
    # 00-overview/ folder, so re-rendering that same body at the site root
    # would silently break every one of those links. A redirect keeps there
    # being exactly one rendered copy of each page.
    overview = next((p for p in pages if p["stem"] == "platform-overview"), pages[0])
    redirect_html = (
        '<!DOCTYPE html><html><head><meta charset="UTF-8">'
        f'<meta http-equiv="refresh" content="0; url={overview["out_rel"]}">'
        f'<link rel="canonical" href="{overview["out_rel"]}">'
        "</head><body>"
        f'Redirecting to <a href="{overview["out_rel"]}">{overview["title"]}</a>...'
        "</body></html>"
    )
    with open(os.path.join(SITE_DIR, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(redirect_html)

    print(f"Built {len(pages)} pages into {SITE_DIR}")
    print(f"Open: {os.path.join(SITE_DIR, 'index.html')}")


if __name__ == "__main__":
    build()
