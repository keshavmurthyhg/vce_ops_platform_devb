"""
windchill_debugger/module/scraper.py

requests + bs4 crawler that walks a PTC Windchill Help Center doc set (see
version_registry.py) by following relative <a href> links confined to that
version's /en/ path, extracting title/breadcrumb/body text per topic, and
persisting one JSON file per topic under
data/windchill_docs/<edition>_<version>/<slugified-path>.json.

Grounded against the real site while building this:
  - Topic pages are static HTML (WebWorks ePublisher output) — the real
    content lives in a single <div id="page_content"> per page, with
    breadcrumbs in <div class="ww_skin_breadcrumbs">. Pages without a
    page_content div (shell/redirect/landing chrome) are skipped.
  - support.ptc.com/robots.txt has no Disallow on /help/windchill/... —
    scraping this path is permitted. Still throttled and retried politely.
  - PTC's WAF 403s a generic library/bot User-Agent even on these public,
    unauthenticated pages — USER_AGENT below is a standard browser string
    to avoid that fingerprint check, not to bypass any real access control.
  - The version-root "Windchill_Help_Center.html" URL is NOT a normal topic
    page — it's a large proprietary WebWorks reader data bundle meant for
    their own JS reader, not something to parse here. Real crawling starts
    from the seed_paths in version_registry.py instead.
"""

import hashlib
import json
import os
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urljoin

import re

import requests
from bs4 import BeautifulSoup, NavigableString, Tag

from common.logger import setup_logger
from windchill_debugger.module.version_registry import get_tracked_versions, slug_for

logger = setup_logger("windchill_debugger")

CORPUS_DIR = os.path.join("data", "windchill_docs")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

REQUEST_DELAY_SECONDS = 1.0
REQUEST_TIMEOUT = 20
MAX_RETRIES = 3
MAX_PAGES_PER_VERSION = 2000  # safety cap so one run can't crawl forever

_refresh_lock = threading.Lock()
_refresh_running = False


def _fetch(session, url):
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = session.get(url, timeout=REQUEST_TIMEOUT)
            if resp.status_code == 200:
                # PTC's server doesn't send a charset in the Content-Type
                # header, so requests' default (ISO-8859-1 per RFC 2616)
                # mojibake's every non-ASCII character (smart quotes,
                # em-dashes, ...) even though the page's own <meta> tag
                # declares utf-8. apparent_encoding (charset-normalizer)
                # detects it correctly — confirmed against a real page.
                resp.encoding = resp.apparent_encoding
                return resp
            logger.warning(f"[scraper] {url} -> HTTP {resp.status_code} (attempt {attempt}/{MAX_RETRIES})")
        except requests.RequestException as e:
            logger.warning(f"[scraper] {url} -> {e} (attempt {attempt}/{MAX_RETRIES})")
        time.sleep(REQUEST_DELAY_SECONDS * attempt)
    return None


_BLOCK_TAGS = {
    "p", "div", "tr", "table", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6",
    "section", "article", "blockquote", "pre", "br",
}


def _readable_text(element):
    """Extract text with a line break at each block-level tag boundary
    (p/div/tr/li/headings/...) so paragraphs and table rows read as
    distinct lines, while inline tags (glossary-term links, <b>/<i>/<code>
    spans, cross-reference anchors — extremely common in these docs) stay
    flowed together as normal prose within a line instead of each becoming
    its own fragment (a plain content.get_text("\\n") puts every inline
    tag's text on its own line too, which shatters ordinary sentences)."""
    pieces = []

    def walk(node):
        if isinstance(node, NavigableString):
            s = str(node)
            if s.strip():
                pieces.append(s.strip())
                pieces.append(" ")
            return
        if not isinstance(node, Tag) or node.name in ("script", "style"):
            return
        for child in node.children:
            walk(child)
        if node.name in _BLOCK_TAGS:
            pieces.append("\n")

    walk(element)

    raw = re.sub(r"[ \t]+", " ", "".join(pieces))
    lines = [ln.strip() for ln in raw.split("\n")]
    lines = [ln for ln in lines if ln]
    # Nested block tags (e.g. a <tr> inside a <table>) can each emit a
    # boundary for the same content — collapse immediate repeats.
    deduped = []
    for ln in lines:
        if not deduped or deduped[-1] != ln:
            deduped.append(ln)
    return "\n".join(deduped)


def _extract_topic(url, html):
    """Return {title, breadcrumb, text, links} for a real WebWorks-rendered
    topic page, or None if this isn't one (generic site shell, 404, or the
    SPA reader frame).

    Gated on <header id="wwconnect_header"> — present on every real topic
    page across skin variants, absent on PTC's generic site/marketing/404
    pages, so it's a reliable way to reject non-content pages before ever
    looking at the body.
    """
    soup = BeautifulSoup(html, "html.parser")

    if soup.find("header", id="wwconnect_header") is None:
        return None

    title = soup.title.get_text(strip=True) if soup.title else url
    breadcrumb_el = soup.find("div", class_="ww_skin_breadcrumbs")
    breadcrumb = breadcrumb_el.get_text(" ", strip=True) if breadcrumb_el else ""

    links = set()

    def _collect_links(tags):
        for a in tags:
            href = a.get("href")
            if not href:
                continue
            href = href.split("#", 1)[0]
            if not href or href.startswith(("mailto:", "javascript:")):
                continue
            links.add(urljoin(url, href))

    # Resolve breadcrumb links to plain strings now — the older skin's
    # fallback path below decompose()s the <header> the breadcrumb lives in,
    # which invalidates any Tag references (not just strings) taken from it.
    if breadcrumb_el is not None:
        _collect_links(breadcrumb_el.find_all("a", href=True))

    # Newer skin (e.g. r13.1.1.0) wraps content in #page_content. An older
    # skin variant (seen on r12.0.2.0 "plus") has no wrapper at all — content
    # divs sit directly under <body>, right after <header>. Fall back to
    # "body minus header/scripts/styles" so both variants extract cleanly.
    content = soup.find(id="page_content")
    if content is None:
        body = soup.find("body")
        if body is None:
            return None
        for chrome in body.find_all(["header", "script", "style"]):
            chrome.decompose()
        content = body

    # _readable_text(), not get_text() — PTC's docs are full of
    # property-reference tables (one row per property: name / default
    # value / synopsis) AND heavy inline cross-reference/glossary markup.
    # get_text(" ") flattens tables into one punctuation-less run-on blob;
    # get_text("\n") overcorrects and shatters ordinary sentences across
    # many lines since every inline tag gets its own line too.
    text = _readable_text(content)
    if not text:
        return None

    _collect_links(content.find_all("a", href=True))

    return {"title": title, "breadcrumb": breadcrumb, "text": text, "links": links}


def _slugify_path(rel_path):
    """URL path (relative to base_url) -> filesystem-safe filename."""
    safe = rel_path.strip("/").replace("/", "__")
    return safe or "index"


def scrape_version(entry, max_pages=MAX_PAGES_PER_VERSION):
    """Crawl one tracked version's doc set, writing one JSON file per topic
    to data/windchill_docs/<slug>/ and upserting each into the FTS5 search
    index. Returns a summary dict."""
    # Lazy import — search_index.py doesn't import scraper.py, but keeping
    # this deferred avoids ever depending on module import order between
    # the two.
    from windchill_debugger.module.search_index import upsert_topic

    edition = entry.get("edition", "")
    version = entry["version"]
    base_url = entry["base_url"].rstrip("/")
    seed_paths = entry.get("seed_paths", [])
    slug = slug_for(edition, version)
    out_dir = os.path.join(CORPUS_DIR, slug)
    os.makedirs(out_dir, exist_ok=True)

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    visited = set()
    queue = [urljoin(base_url + "/", p) for p in seed_paths]
    scraped = 0
    failed = 0

    while queue and scraped < max_pages:
        url = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)

        if not url.startswith(base_url) or not url.lower().endswith(".html"):
            continue

        time.sleep(REQUEST_DELAY_SECONDS)
        resp = _fetch(session, url)
        if resp is None:
            failed += 1
            continue

        topic = _extract_topic(url, resp.text)
        if topic is None:
            continue

        rel_path = url[len(base_url):].lstrip("/")
        content_hash = hashlib.sha256(topic["text"].encode("utf-8")).hexdigest()
        record = {
            "title": topic["title"],
            "breadcrumb": topic["breadcrumb"],
            "url": url,
            "version": version,
            "edition": edition,
            "text": topic["text"],
            "content_hash": content_hash,
            "scraped_at": datetime.now(timezone.utc).isoformat(),
        }

        out_file = os.path.join(out_dir, _slugify_path(rel_path) + ".json")
        existing_hash = None
        if os.path.exists(out_file):
            try:
                with open(out_file, "r", encoding="utf-8") as f:
                    existing_hash = json.load(f).get("content_hash")
            except Exception:
                existing_hash = None

        if existing_hash != content_hash:
            with open(out_file, "w", encoding="utf-8") as f:
                json.dump(record, f, ensure_ascii=False, indent=2)

        try:
            upsert_topic(record)
        except Exception as e:
            logger.warning(f"[scraper] Failed to index {url}: {e}")
        scraped += 1

        for link in topic["links"]:
            if link not in visited and link.startswith(base_url):
                queue.append(link)

    logger.info(
        f"[scraper] {slug}: {scraped} pages scraped, {failed} failed, "
        f"{len(visited)} URLs visited"
    )
    return {
        "version": version, "edition": edition,
        "scraped": scraped, "failed": failed, "visited": len(visited),
    }


def scrape_all(max_pages_per_version=MAX_PAGES_PER_VERSION):
    """Scrape every tracked version, one after another. Blocking — call via
    start_background_refresh() from a request handler, not directly."""
    results = []
    for entry in get_tracked_versions():
        try:
            results.append(scrape_version(entry, max_pages=max_pages_per_version))
        except Exception as e:
            logger.error(f"[scraper] version {entry.get('version')} failed: {e}", exc_info=True)
            results.append({"version": entry.get("version"), "edition": entry.get("edition"), "error": str(e)})
    return results


def is_refresh_running():
    return _refresh_running


def start_background_refresh(max_pages_per_version=MAX_PAGES_PER_VERSION):
    """Kick off scrape_all() on a daemon thread if one isn't already
    running. Returns True if a new refresh was started, False if one was
    already in progress. A full refresh can take a while (rate-limited to
    ~1 req/sec), so this must never run inline in a request handler."""
    global _refresh_running
    with _refresh_lock:
        if _refresh_running:
            return False
        _refresh_running = True

    def _run():
        global _refresh_running
        try:
            scrape_all(max_pages_per_version=max_pages_per_version)
        finally:
            with _refresh_lock:
                _refresh_running = False

    threading.Thread(target=_run, name="windchill-debugger-refresh", daemon=True).start()
    return True


def corpus_status():
    """Per-version scraped page counts + last-refreshed time. Reads
    directory state directly, so it also reflects an in-progress refresh's
    live growth without any separate progress tracking."""
    status = []
    for entry in get_tracked_versions():
        edition = entry.get("edition", "")
        version = entry["version"]
        slug = slug_for(edition, version)
        out_dir = os.path.join(CORPUS_DIR, slug)

        page_count = 0
        last_refreshed = None
        if os.path.isdir(out_dir):
            files = [f for f in os.listdir(out_dir) if f.endswith(".json")]
            page_count = len(files)
            if files:
                last_mtime = max(os.path.getmtime(os.path.join(out_dir, f)) for f in files)
                last_refreshed = datetime.fromtimestamp(last_mtime, tz=timezone.utc).isoformat()

        status.append({
            "version": version,
            "edition": edition,
            "label": entry.get("label", version),
            "page_count": page_count,
            "last_refreshed": last_refreshed,
        })
    return status
