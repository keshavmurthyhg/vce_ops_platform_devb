"""
onr_doc_history_scraper.py

Scrapes ONR_MASTER_DOCUMENT's Version History from Windchill's modern
"tcomp/infoPage" document view. A new version gets appended automatically
on some recurring cadence with the comment "Cache updated" (per the
screenshots) — this is presumably a background cache-refresh job, so the
top (latest) row's Last Modified timestamp doubles as a staleness signal:
if that job stalls, the dashboard's "ONR Doc Cache Update" KPI (Card 4,
built from this same scrape) should visibly go stale.

Same self-contained-per-module convention as the other WM scrapers
(cadadmin_checkout_scraper.py, esi_transaction_admin_scraper.py) — duplicates
its own small set of Selenium helpers rather than importing shared ones.

Written from screenshots only (no live DOM access) — the History tab click,
Version History sub-tab, and column layout are best-effort guesses at the
modern Windchill 13 UI's markup. A debug screenshot+HTML snapshot is saved
to data/debug/ whenever the version table can't be found/parsed so a first
live run's failure can be diagnosed without guessing blind a second time.
"""
import csv
import glob
import os
import re
import time
from common.tracker_timing_preferences import tracker_timing
from datetime import datetime, timedelta

from selenium.webdriver.common.by import By
from selenium.common.exceptions import InvalidSessionIdException, WebDriverException, NoSuchWindowException
from common.utils.links import WINDCHILL_AUTOMATION_URL

# Scraper steps only ever went to print() (stdout), which never reaches
# windchill_monitoring.log — so a failure was invisible in the Event Viewer,
# the tool actually used to diagnose it, and only showed up as one opaque
# "Could not read the Version History table." line. Logging the key
# decision points (tab ready, History/Version History clicks, scope found,
# row count) through the same logger the routes use makes a future failure
# diagnosable from the Event Viewer alone, no debug snapshot needed.
try:
    from common.logger import setup_logger
    log = setup_logger("windchill_monitoring")
except Exception:
    import logging
    log = logging.getLogger("windchill_monitoring")

_HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.abspath(os.path.join(_HERE, "..", "..", "data", "history"))
DEBUG_DIR = os.path.abspath(os.path.join(_HERE, "..", "..", "data", "debug"))

ONR_DOC_URL = (
    f"{WINDCHILL_AUTOMATION_URL}/app/#ptc1/tcomp/infoPage"
    "?ContainerOid=OR%3Awt.inf.container.OrgContainer%3A4678"
    "&oid=VR%3Awt.doc.WTDocument%3A7607826057&u8=1"
)

ONR_DOC_HISTORY_CSV = os.path.join(DATA_DIR, "onr_doc_history.csv")
ONR_DOC_COMPLETE_HISTORY_CSV = os.path.join(DATA_DIR, "onr_doc_complete_history.csv")

FIELDNAMES = [
    "version", "state", "file_name", "size", "comments",
    "modified_by", "last_modified", "total_versions", "captured_at"
]


def _history_row(raw):
    """Map current and pre-cleanup display headers to the canonical schema."""
    normalized = {
        re.sub(r"[^a-z0-9]", "", str(key).lower()): (value or "")
        for key, value in (raw or {}).items()
        if key is not None
    }
    return {
        field: normalized.get(re.sub(r"[^a-z0-9]", "", field.lower()), "")
        for field in FIELDNAMES
    }


def _complete_history_path():
    """Return the canonical archive or the most complete cleanup backup.

    Environment-history cleanup deliberately excluded this one-shot artifact,
    which can leave the active directory with only the short rolling capture.
    Prefer the canonical file; otherwise recover the largest preserved exact-
    name archive without mixing the similarly named ``with_gaps`` export.
    """
    if (os.path.exists(ONR_DOC_COMPLETE_HISTORY_CSV)
            and os.path.getsize(ONR_DOC_COMPLETE_HISTORY_CSV) > 0):
        return ONR_DOC_COMPLETE_HISTORY_CSV
    pattern = os.path.join(DATA_DIR, "history_*", "*", "onr_doc_complete_history.csv")
    candidates = [path for path in glob.glob(pattern) if os.path.isfile(path)]
    return max(candidates, key=os.path.getsize, default="")

# This grid is a classic Windchill (Ext 3.x) component, same family as the
# ESI Transaction Admin grid — confirmed directly from a real saved debug
# snapshot's HTML (data/debug/onr_doc_no_rows_*.html), not guessed from
# screenshots. Two things that HTML revealed the original header-text-based
# approach got wrong:
#   1. Column headers are <td class="x-grid3-hd ... x-grid3-td-<field>">
#      inside a <thead>, not real <th> elements — _read_header_map's
#      `find_elements(By.CSS_SELECTOR, "th")` always found zero, so
#      col_map was always empty and every row fell through to the
#      positional-guess fallback.
#   2. That positional fallback assumed the first non-blank cell was
#      File Name, but a real row's first non-blank cell is actually the
#      Org column ("VOE") — an extra leading cell the fallback didn't
#      account for — which shifted every field over by one and made the
#      "version" field fail its `^\d+\.\d+` sanity check, silently
#      dropping every row.
# Fix: every <td> in both the header row AND data rows carries a stable
# `x-grid3-td-<dataIndex>` class (e.g. x-grid3-td-version,
# x-grid3-td-fileName) regardless of column order or how many leading
# icon/org columns precede it. Mapping directly off that class instead of
# either header text or cell position sidesteps both bugs at once.
_FIELD_CLASS_MAP = {
    "filename":                    "file_name",
    "version":                     "version",
    "filesize":                    "size",
    "state":                       "state",
    "iterationnote":                "comments",
    "modifier":                    "modified_by",
    "thepersistinfo_modifystamp":  "last_modified",
}
_TD_FIELD_CLASS_RE = re.compile(r'x-grid3-td-([A-Za-z0-9_]+)')

# The grid only ever renders a buffered window of ~23-25 rows at a time
# (confirmed from a real debug snapshot: .x-grid3-body has that many
# <div class="x-grid3-row"> children even though the panel reports 1825+
# total objects) — nowhere near enough to reach 30 calendar days back at
# this doc's cadence, so a single read is not enough. _capture_rows_
# covering_days scrolls the grid's own internal scroller and re-reads it
# repeatedly, accumulating unique rows, until the oldest one captured is
# at least CAPTURE_DAYS_BACK days old (or a safety limit below is hit) —
# see its docstring for the full stopping logic.
CAPTURE_DAYS_BACK = 30
MAX_SCROLL_ATTEMPTS = 40
MAX_STALL_SCROLLS = 3   # consecutive scrolls producing 0 new rows before giving up (grid exhausted)
HARD_ROW_CAP = 500      # absolute safety ceiling regardless of date coverage


# ── Driver / window helpers (same shape as the other WM scrapers) ───────────

def _build_driver():
    from windchill_monitoring.module.edge_manager import build_driver, ensure_edge_debug_ready
    ensure_edge_debug_ready()
    return build_driver()


def _ensure_valid_window(driver):
    try:
        handles = driver.window_handles
        if not handles:
            return False
        try:
            _ = driver.current_window_handle
        except Exception:
            driver.switch_to.window(handles[0])
        return True
    except Exception:
        return False


def _bring_to_front(driver):
    try:
        driver.execute_cdp_cmd("Page.bringToFront", {})
    except Exception as e:
        print(f"[OnrDoc] bringToFront failed (non-fatal): {e}")
    from windchill_monitoring.module.edge_manager import bring_edge_to_foreground
    bring_edge_to_foreground()


def _is_displayed_safe(driver, el):
    try:
        return el.is_displayed()
    except Exception:
        try:
            return bool(driver.execute_script(
                "var e=arguments[0];if(!e)return false;"
                "var r=e.getBoundingClientRect();"
                "var cs=window.getComputedStyle(e);"
                "return r.width>0 && r.height>0 && cs.visibility!=='hidden' && cs.display!=='none';",
                el))
        except Exception:
            return False


def _js_click(driver, el):
    driver.execute_script("arguments[0].scrollIntoView({block:'center', inline:'nearest'});", el)
    time.sleep(0.2)
    driver.execute_script("arguments[0].click();", el)


def _find_by_text(driver, text):
    for xp in [
        f"//*[normalize-space(text())='{text}']",
        f"//*[normalize-space(.)='{text}' and not(*)]",
    ]:
        try:
            for el in driver.find_elements(By.XPATH, xp):
                if _is_displayed_safe(driver, el):
                    return el
        except Exception:
            pass
    return None


def _click_text_if_present(driver, text, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        el = _find_by_text(driver, text)
        if el:
            _js_click(driver, el)
            return True
        time.sleep(0.5)
    return False


def _wait_for_page_ready(driver, timeout=25):
    """
    Poll for ANY recognizable text from the document info page (its own
    title, or the tab strip) instead of a blind fixed sleep — a brand-new
    tab has to boot the whole Angular/ExtJS app cold, which can take
    noticeably longer than reusing an already-warm tab, so a fixed 8s
    sleep either wastes time (warm tab) or isn't enough (cold tab) and
    then every subsequent step (History click, Version History click,
    row read) silently operates on a half-rendered page. Returns True once
    something recognizable shows up, False if it never does within timeout
    (a real, log-worthy sign the page didn't load).
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            body_text = driver.execute_script("return document.body ? document.body.innerText : '';") or ""
            if "ONR_MASTER_DOCUMENT" in body_text or "History" in body_text:
                return True
        except (InvalidSessionIdException, NoSuchWindowException, WebDriverException):
            return False
        except Exception:
            pass
        time.sleep(1)
    return False


ESI_ONR_TAB_NAME = "esiAdmin_onrDocHistory"


def _find_or_open_onr_tab(driver):
    """
    Dedicated, reused named tab for the ONR document page — same reasoning
    as _find_or_open_esi_tab in esi_transaction_admin_scraper.py: reusing
    whatever tab happened to be 'current' meant this scrape (or a human
    manually browsing to the same document, as shown in screenshots) could
    navigate away from / be navigated away from independently of each
    other. A dedicated tab, found by its window.name and reloaded fresh
    each run, keeps this scrape isolated from any other tab activity.
    """
    for h in driver.window_handles:
        try:
            driver.switch_to.window(h)
            if driver.execute_script("return window.name;") == ESI_ONR_TAB_NAME:
                log.info("[OnrDoc] Reusing dedicated ONR doc tab — reloading for a clean read.")
                driver.get(ONR_DOC_URL)
                ready = _wait_for_page_ready(driver, timeout=25)
                log.info(f"[OnrDoc] Page ready after reload: {ready} (url={driver.current_url[:100]})")
                return h if ready else None
        except Exception:
            continue
    log.info("[OnrDoc] Opening new dedicated ONR doc tab (cold boot — may take longer)…")
    h = driver.window_handles[0]
    driver.switch_to.window(h)
    driver.execute_script("window.name = arguments[0];", ESI_ONR_TAB_NAME)
    driver.get(ONR_DOC_URL)
    ready = _wait_for_page_ready(driver, timeout=25)
    log.info(f"[OnrDoc] Page ready after new tab open: {ready} (url={driver.current_url[:100]})")
    return h if ready else None


def _save_debug_snapshot(driver, label):
    try:
        os.makedirs(DEBUG_DIR, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        png_path = os.path.join(DEBUG_DIR, f"{label}_{ts}.png")
        html_path = os.path.join(DEBUG_DIR, f"{label}_{ts}.html")
        driver.save_screenshot(png_path)
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(driver.page_source)
        log.info(f"[OnrDoc] Debug snapshot saved: {png_path}")
        return True
    except Exception as e:
        log.warning(f"[OnrDoc] Debug snapshot failed (no artifact saved): {e}")
        return False


# ── Version History table ────────────────────────────────────────────────────

def _get_version_table_scope(driver):
    """
    #table__version.history.document_TABLE is the Version History grid's own
    stable container ID — confirmed directly from a real saved debug
    snapshot's HTML (data/debug/onr_doc_no_rows_*.html), same technique as
    _get_results_scope's #esiTxnSearchResultsTree fix in
    esi_transaction_admin_scraper.py. Targeting it directly avoids the bug
    in the previous 'climb up from the "Version History" heading text until
    some ancestor contains a <table>' approach: that heading text ALSO
    matches the "Version History" tab-strip label (a TOC/tab-of-contents
    link, not the panel above the grid), and climbing up from THAT decoy
    element lands on the tab strip's own small layout table (e.g. its
    "Customize" button, itself a <table>) long before reaching the real
    grid — silently scoping every count/row read to the wrong, empty
    container. Falls back to the old heading-climb only if the page
    structure ever changes and this ID disappears.
    """
    try:
        el = driver.find_element(By.ID, "table__version.history.document_TABLE")
        if el:
            return el
    except Exception:
        pass

    heading = _find_by_text(driver, "Version History")
    if not heading:
        return None
    try:
        return driver.execute_script(
            """
            var node = arguments[0];
            for (var i = 0; i < 8 && node; i++) {
                node = node.parentElement;
                if (node && node.querySelector('table')) return node;
            }
            return null;
            """,
            heading
        )
    except Exception:
        return None


def _get_total_versions(driver, scope=None):
    try:
        if scope is not None:
            text = scope.get_attribute("innerText") or scope.text or ""
            matches = re.findall(r'\(\s*(\d+)\s*(?:of more than \d+\s*)?objects?\s*\)', text)
            if matches:
                return int(matches[-1])
            return 0
        matches = re.findall(r'\(\s*(\d+)\s*(?:of more than \d+\s*)?objects?\s*\)', driver.page_source)
        if matches:
            return int(matches[-1])
    except Exception:
        pass
    return 0


def _read_version_rows(driver, scope=None):
    """Reads each grid row by mapping its <td> CSS classes (x-grid3-td-<field>)
    straight to our field names — see _FIELD_CLASS_MAP's comment for why
    this replaced the old header-text/positional approach."""
    rows_out = []
    try:
        cell_rows = driver.execute_script(
            """
            var root = arguments[0] || document;
            return Array.from(root.querySelectorAll('tr')).map(function (tr) {
                if ((tr.className || '').indexOf('x-grid3-hd-row') >= 0) return [];
                return Array.from(tr.querySelectorAll('td')).map(function (td) {
                    return {
                        cls: td.className || '',
                        text: (td.innerText || td.textContent || '').replace(/\u00a0/g, ' ').trim()
                    };
                });
            });
            """,
            scope,
        ) or []
        for cells in cell_rows:
            row = {k: "" for k in ("version", "state", "file_name", "size",
                                   "comments", "modified_by", "last_modified")}
            found_any = False
            for cell in cells or []:
                m = _TD_FIELD_CLASS_RE.search(cell.get("cls", ""))
                if not m:
                    continue
                field = _FIELD_CLASS_MAP.get(m.group(1).lower())
                if not field:
                    continue
                row[field] = (cell.get("text", "") or "").strip()
                found_any = True
            if found_any and re.match(r'^\d+\.\d+', row.get("version", "")):
                rows_out.append(row)
    except Exception as e:
        log.warning(f"[OnrDoc] DOM row read error: {e}")
    return rows_out


def _wait_for_version_rows(driver, timeout=20, poll_interval=1.5):
    """
    Poll for the grid to actually have parseable rows instead of a single
    blind time.sleep(3) + one-shot read. The grid is a classic Windchill
    Ext component that renders asynchronously — for a 1800+ version doc it
    can still be showing an empty/loading skeleton several seconds after
    the Version History sub-tab is clicked. A real production failure (2026
    -08-10 04:16, debug snapshot onr_doc_no_rows_20260810_041600.html/png)
    showed the grid still mid-load ("25 of more than 25 objects", spinner
    visible) — the fixed 3s sleep clearly wasn't always enough, and reading
    once at a fixed delay has no way to notice or recover from that; it
    just reports failure even though the exact same rows would parse fine
    a couple seconds later (confirmed by replaying that saved HTML through
    the row parser offline — every row parsed correctly).
    Returns (scope, rows, total_versions) — rows may still be empty if the
    grid genuinely never populated within timeout.
    """
    deadline = time.time() + timeout
    scope, rows, total_versions = None, [], 0
    while time.time() < deadline:
        scope = _get_version_table_scope(driver)
        rows = _read_version_rows(driver, scope)
        if rows:
            return scope, rows, _get_total_versions(driver, scope)
        time.sleep(poll_interval)
    # One last attempt after the loop so total_versions/scope reflect the
    # final state even on a genuine timeout (e.g. for the failure message).
    total_versions = _get_total_versions(driver, scope)
    return scope, rows, total_versions


def _sort_rows_by_version_desc(rows):
    def _key(r):
        m = re.match(r'^(\d+)\.(\d+)', r.get("version", "") or "")
        return (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    try:
        return sorted(rows, key=_key, reverse=True)
    except Exception:
        return rows


_TZ_SUFFIX_RE = re.compile(
    r'\s+(?:(?:CEST|CET|UTC|EST|PST|BST)|GMT[+-]\d{2}:?\d{2})$',
    re.IGNORECASE,
)


def _parse_last_modified(raw):
    """Parses this grid's 'YYYY-MM-DD HH:MM:SS TZ' Last Modified text into a
    naive datetime (TZ abbreviation just stripped, same simplification the
    dashboard's JS-side _onrParseTs makes) — used to know how far back in
    time the scroll-capture below has actually reached."""
    if not raw:
        return None
    cleaned = _TZ_SUFFIX_RE.sub('', raw.strip())
    for date_format in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(cleaned, date_format)
        except ValueError:
            continue
    return None


def build_cache_update_gaps(rows, lookback_days=CAPTURE_DAYS_BACK, now=None):
    """Return cache-update gaps that contain at least one missed weekday.

    Multiple versions created on the same date count as one update day.  Days
    at either end of a pair are not considered missed; only dates strictly
    between the two updates are checked.  Consequently Friday -> Monday is
    normal, while Wednesday -> Monday reports Thursday and Friday.
    """
    now = now or datetime.now()
    cutoff = (now - timedelta(days=max(14, int(lookback_days)))).date()

    parsed_rows = []
    for row in rows or []:
        timestamp = _parse_last_modified((row or {}).get("last_modified"))
        if timestamp:
            parsed_rows.append((timestamp, row or {}))

    # Prefer explicit cache-update versions when the grid contains other
    # manual document edits. Older snapshots may not have captured comments,
    # so retain all valid rows when no explicit cache rows are available.
    cache_rows = [
        item for item in parsed_rows
        if "cache update" in str(item[1].get("comments", "")).lower()
    ]
    candidates = cache_rows or parsed_rows
    update_dates = sorted({timestamp.date() for timestamp, _ in candidates})

    gaps = []
    for previous, current in zip(update_dates, update_dates[1:]):
        if current < cutoff:
            continue
        missed = []
        day = previous + timedelta(days=1)
        while day < current:
            if day.weekday() < 5:
                missed.append(day)
            day += timedelta(days=1)
        if missed:
            gaps.append({
                "previous_update": previous.isoformat(),
                "next_update": current.isoformat(),
                "missed_workdays": len(missed),
                "missed_dates": [day.isoformat() for day in missed],
                "calendar_days": (current - previous).days,
            })

    return sorted(gaps, key=lambda gap: gap["next_update"], reverse=True)


# ── Scroll-and-capture (grid only ever renders ~25 rows at a time) ─────────

def _get_grid_scroller(driver, scope):
    root = scope if scope is not None else driver
    try:
        return root.find_element(By.CSS_SELECTOR, ".x-grid3-scroller")
    except Exception:
        return None


def _scroll_grid_down(driver, scroller):
    """Scrolls the version-history grid's own internal scroller to its
    current bottom — a classic ExtJS 3.x grid buffers/renders only a
    windowed subset of rows at a time (see CAPTURE_DAYS_BACK's comment
    above), and it's this inner div (not the page) that has to be
    scrolled to make it render/fetch the next batch."""
    try:
        moved = driver.execute_script(
            """
            var el = arguments[0];
            var before = el.scrollTop;
            var maximum = Math.max(0, el.scrollHeight - el.clientHeight);
            var step = Math.max(120, Math.floor(el.clientHeight * 0.80));
            el.scrollTop = Math.min(maximum, before + step);
            el.dispatchEvent(new Event('scroll', {bubbles: true}));
            return el.scrollTop > before;
            """,
            scroller,
        )
        return bool(moved)
    except Exception as e:
        log.warning(f"[OnrDoc] Grid scroll failed: {e}")
        return False


def _capture_rows_covering_days(driver, scope, days_back=CAPTURE_DAYS_BACK,
                                 max_scrolls=MAX_SCROLL_ATTEMPTS):
    """
    Scrolls the Version History grid and re-reads it repeatedly, merging
    newly-revealed rows (deduped by version) into a running collection,
    until one of:
      - the oldest row collected so far is already >= days_back days old
        (full date coverage reached — this is the normal, expected exit),
      - MAX_STALL_SCROLLS consecutive scrolls add zero new rows (grid
        genuinely exhausted — fewer than days_back days of history exist,
        or the true bottom was reached),
      - max_scrolls or HARD_ROW_CAP is hit (safety ceiling, shouldn't
        normally trigger at this doc's cadence).
    Returns rows sorted newest-first, same shape as a single _read_version_
    rows() call.
    """
    collected = {}
    cutoff = datetime.now() - timedelta(days=days_back)
    stall = 0

    def _merge_current_rows():
        added = 0
        for r in _read_version_rows(driver, scope):
            v = r.get("version")
            if v and v not in collected:
                collected[v] = r
                added += 1
        return added

    _merge_current_rows()  # whatever's already rendered before any scrolling

    for attempt in range(1, max_scrolls + 1):
        oldest_ts = min(
            (t for t in (_parse_last_modified(r.get("last_modified")) for r in collected.values()) if t),
            default=None
        )
        if oldest_ts and oldest_ts <= cutoff:
            log.info(f"[OnrDoc] {len(collected)} row(s) captured, reaching back to "
                     f"{oldest_ts:%Y-%m-%d} — covers the requested {days_back}-day window, stopping scroll.")
            break
        if len(collected) >= HARD_ROW_CAP:
            log.info(f"[OnrDoc] Hit the {HARD_ROW_CAP}-row safety cap — stopping scroll.")
            break

        if attempt == 1:
            pre_scroll_wait = tracker_timing("onr_doc", "pre_scroll_wait")
            log.info(f"[OnrDoc] More history is required; waiting {pre_scroll_wait:g}s before scrolling")
            from common.utils.wait_timer_banner import show_wait_timer, clear_wait_timer
            show_wait_timer(driver, pre_scroll_wait, "ONR history settling before scroll")
            try:
                time.sleep(pre_scroll_wait)
            finally:
                clear_wait_timer(driver)

        scroller = _get_grid_scroller(driver, scope)
        if scroller is None or not _scroll_grid_down(driver, scroller):
            log.info("[OnrDoc] Could not find/scroll the grid's scroller — stopping.")
            break
        time.sleep(1.5)  # let the grid's buffered renderer fetch/render the next batch

        added = _merge_current_rows()
        log.info(f"[OnrDoc] Scroll {attempt}/{max_scrolls}: +{added} new row(s), "
                 f"{len(collected)} total so far.")
        if added == 0:
            stall += 1
            if stall >= MAX_STALL_SCROLLS:
                log.info(f"[OnrDoc] {MAX_STALL_SCROLLS} scroll(s) in a row produced no new rows — "
                         f"grid appears exhausted, stopping.")
                break
        else:
            stall = 0

    return _sort_rows_by_version_desc(list(collected.values()))


# ── Main scrape ──────────────────────────────────────────────────────────────

def _scrape_onr_doc_history_locked(days_back=CAPTURE_DAYS_BACK):
    driver = _build_driver()
    if not _ensure_valid_window(driver):
        return {"success": False, "rows": [], "total_versions": 0,
                "message": "No valid Edge window available."}

    log.info("[OnrDoc] Navigating to ONR_MASTER_DOCUMENT info page…")
    onr_handle = _find_or_open_onr_tab(driver)
    if not onr_handle:
        # HTTP authentication can replace the initial browser target and
        # invalidate the attached driver. Reattach once to the still-running
        # debug browser before declaring the document unavailable.
        try:
            driver = _build_driver()
            onr_handle = _find_or_open_onr_tab(driver)
        except (InvalidSessionIdException, WebDriverException, NoSuchWindowException):
            onr_handle = None
    if not onr_handle:
        return {"success": False, "rows": [], "total_versions": 0,
                "message": ("Windchill ONR document page did not become ready. "
                            "Check the automation browser sign-in and VPN connection.")}

    history_clicked = _click_text_if_present(driver, "History", timeout=10)
    log.info(f"[OnrDoc] 'History' tab clicked: {history_clicked}")
    time.sleep(2)
    # Land on Version History, not Timeline — the URL/tab default is
    # uncertain, so explicitly (re)select it; harmless no-op if it's
    # already the active sub-tab.
    vh_clicked = _click_text_if_present(driver, "Version History", timeout=5)
    log.info(f"[OnrDoc] 'Version History' sub-tab clicked: {vh_clicked}")
    time.sleep(1.5)  # let the sub-tab switch start rendering before the poll loop's first read

    version_wait = tracker_timing("onr_doc", "version_rows_timeout")
    from common.utils.wait_timer_banner import show_wait_timer, clear_wait_timer
    show_wait_timer(driver, version_wait, "Version history")
    try:
        scope, rows, total_versions = _wait_for_version_rows(
            driver,
            timeout=version_wait,
            poll_interval=tracker_timing("onr_doc", "version_rows_poll_interval"),
        )
    finally:
        clear_wait_timer(driver)
    log.info(f"[OnrDoc] Version table scope found: {scope is not None}")
    log.info(f"[OnrDoc] Total versions reported: {total_versions}")

    if not rows:
        snapshot_saved = _save_debug_snapshot(driver, "onr_doc_no_rows")
        try:
            page_title = driver.title
            page_url = driver.current_url
        except Exception:
            page_title, page_url = "?", "?"
        return {
            "success": False, "rows": [], "total_versions": total_versions,
            "message": (
                f"Could not read the Version History table "
                f"(History tab clicked={history_clicked}, Version History clicked={vh_clicked}, "
                f"scope found={scope is not None}, page title='{page_title}', "
                f"debug snapshot saved={snapshot_saved})."
            )
        }

    log.info(f"[OnrDoc] Grid confirmed live with {len(rows)} row(s) — scrolling to capture "
             f"the last {days_back} days of history…")
    rows = _capture_rows_covering_days(driver, scope, days_back=days_back)
    total_versions = _get_total_versions(driver, scope) or total_versions
    log.info(f"[OnrDoc] Parsed {len(rows)} version row(s) total after scroll-capture.")

    return {"success": True, "rows": rows, "total_versions": total_versions,
            "message": f"{total_versions} total version(s); latest is {rows[0].get('version', '?')}; "
                       f"{len(rows)} row(s) captured covering ~{days_back} days."}


from windchill_monitoring.module.edge_manager import fresh_edge_for_tracker


@fresh_edge_for_tracker(ONR_DOC_URL)
def scrape_onr_doc_history(save_history=True, days_back=CAPTURE_DAYS_BACK):
    from windchill_monitoring.module.edge_manager import AUTOMATION_LOCK
    if not AUTOMATION_LOCK.acquire(timeout=tracker_timing("onr_doc", "automation_lock_timeout")):
        return {"success": False, "rows": [], "total_versions": 0,
                "message": "Another Windchill browser automation is currently running. Try again shortly."}
    try:
        days_back = max(1, min(90, int(days_back)))
        result = _scrape_onr_doc_history_locked(days_back=days_back)
    except (InvalidSessionIdException, WebDriverException, NoSuchWindowException) as e:
        log.warning(f"[OnrDoc] Edge session error during scrape: {e}")
        result = {"success": False, "rows": [], "total_versions": 0,
                  "message": f"Edge session error during ONR document scrape: {e}"}
    except Exception as e:
        log.error(f"[OnrDoc] Unexpected error: {e}", exc_info=True)
        result = {"success": False, "rows": [], "total_versions": 0, "message": str(e)}
    finally:
        AUTOMATION_LOCK.release()

    if save_history and result.get("rows"):
        _save_history(result["rows"], result.get("total_versions", 0))
    return result


# ── History CSV ──────────────────────────────────────────────────────────────

def _save_history(rows, total_versions):
    os.makedirs(DATA_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    file_exists = os.path.exists(ONR_DOC_HISTORY_CSV) and os.path.getsize(ONR_DOC_HISTORY_CSV) > 0
    try:
        with open(ONR_DOC_HISTORY_CSV, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDNAMES, extrasaction="ignore")
            if not file_exists:
                writer.writeheader()
            for r in rows:
                row = dict(r)
                row["total_versions"] = total_versions
                row["captured_at"] = ts
                writer.writerow(row)
        print(f"[OnrDoc] Saved {len(rows)} row(s) to onr_doc_history.csv.")
    except PermissionError:
        print("[OnrDoc] onr_doc_history.csv locked (open in Excel?) — skipping save.")
    except Exception as e:
        print(f"[OnrDoc] History CSV save error: {e}")


def load_onr_doc_history_from_history():
    """Merge every available ONR version from complete and rolling history."""
    complete_rows = []
    complete_total = 0
    complete_path = _complete_history_path()
    if complete_path:
        try:
            with open(complete_path, "r", encoding="utf-8-sig") as f:
                complete_rows = [_history_row(r) for r in csv.DictReader(f)]
            if complete_rows:
                complete_total = int(complete_rows[0].get("total_versions") or 0)
        except (OSError, ValueError, csv.Error) as e:
            log.warning("[OnrDoc] Complete history load error: %s", e)

    """Return (rows, total_versions) from the most recent capture_timestamp
    snapshot — same 'walk snapshots newest-first' idea as
    load_cadadmin_checkout_from_history(). rows[0] is the latest version
    (already sorted desc at scrape time)."""
    if not os.path.exists(ONR_DOC_HISTORY_CSV) or os.path.getsize(ONR_DOC_HISTORY_CSV) == 0:
        return _sort_rows_by_version_desc(complete_rows), complete_total
    try:
        snapshots = {}
        with open(ONR_DOC_HISTORY_CSV, "r", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                mapped = _history_row(r)
                ts_raw = (mapped.get("captured_at", "") or "").strip()
                if not ts_raw:
                    continue
                snapshots.setdefault(ts_raw, []).append(mapped)
        if not snapshots:
            return _sort_rows_by_version_desc(complete_rows), complete_total
        # The rolling file is append-only and may contain partial captures.
        # Walk every capture oldest-to-newest so a newer copy of a version
        # refreshes its metadata without dropping versions absent from that run.
        rows = []
        total = 0
        for ts_raw in sorted(snapshots):
            capture_rows = snapshots[ts_raw]
            rows.extend(capture_rows)
            for row in capture_rows:
                try:
                    total = max(total, int(row.get("total_versions") or 0))
                except ValueError:
                    pass
        merged = {
            (row.get("version") or "").strip(): row
            for row in complete_rows
            if (row.get("version") or "").strip()
        }
        for row in rows:
            version = (row.get("version") or "").strip()
            if version:
                merged[version] = row
        merged_rows = _sort_rows_by_version_desc(list(merged.values()))
        return merged_rows, max(total, complete_total, len(merged_rows))
    except Exception as e:
        print(f"[OnrDoc] History load error: {e}")
        return _sort_rows_by_version_desc(complete_rows), complete_total
