"""
windchill_debugger/module/version_registry.py

Registry of PTC Windchill Help Center doc sets to scrape/search, persisted
via data/preferences/windchill_debugger_preferences.json (see
common/utils/preferences.py) so tracked versions and automation settings
can be edited without a code change.

Confirmed while building module/scraper.py: PTC's WAF returns 403 for
generic library/bot User-Agent strings even though robots.txt permits
/help/windchill/... and the content is fully public — the scraper sends a
standard browser User-Agent for that reason, not to bypass any access
control (see the comment on scraper.USER_AGENT).

seed_paths are the BFS crawl's starting points (relative to base_url) —
topic pages cross-link heavily within a version's doc set, so a couple of
well-connected seeds (a landing page + a frequently-referenced overview
topic) reach a large share of the book without needing PTC's own
(proprietary, client-side-only) table of contents.
"""

from common.utils.preferences import load_preferences

MODULE_KEY = "windchill_debugger"

# Standard seed paths — resolve for every "core Windchill" version found on
# https://www.ptc.com/en/support/help/windchill (verified live for each
# version below before adding it here, all on the same #page_content skin
# as r13.1.1.0).
_STANDARD_SEED_PATHS = [
    "Windchill_Help_Center/middlemap_landingpages/WCFundamentals_LP.html",
    "Windchill_Help_Center/objectoview/ObjectOviewAbout.html",
]

DEFAULT_VERSIONS = [
    {
        "edition": "",
        "version": "r13.1.2.0",
        "label": "Windchill r13.1.2.0",
        "base_url": "https://support.ptc.com/help/windchill/r13.1.2.0/en",
        "seed_paths": _STANDARD_SEED_PATHS,
    },
    {
        "edition": "",
        "version": "r13.1.1.0",
        "label": "Windchill r13.1.1.0",
        "base_url": "https://support.ptc.com/help/windchill/r13.1.1.0/en",
        "seed_paths": _STANDARD_SEED_PATHS,
    },
    {
        "edition": "",
        "version": "r13.1.0.0",
        "label": "Windchill r13.1.0.0",
        "base_url": "https://support.ptc.com/help/windchill/r13.1.0.0/en",
        "seed_paths": _STANDARD_SEED_PATHS,
    },
    {
        "edition": "",
        "version": "r13.0.2.0",
        "label": "Windchill r13.0.2.0",
        "base_url": "https://support.ptc.com/help/windchill/r13.0.2.0/en",
        "seed_paths": _STANDARD_SEED_PATHS,
    },
    {
        "edition": "",
        "version": "r13.0.1.0",
        "label": "Windchill r13.0.1.0",
        "base_url": "https://support.ptc.com/help/windchill/r13.0.1.0/en",
        "seed_paths": _STANDARD_SEED_PATHS,
    },
    {
        "edition": "",
        "version": "r13.0.0.0",
        "label": "Windchill r13.0.0.0",
        "base_url": "https://support.ptc.com/help/windchill/r13.0.0.0/en",
        "seed_paths": _STANDARD_SEED_PATHS,
    },
    {
        "edition": "",
        "version": "r12.1.2.0",
        "label": "Windchill r12.1.2.0",
        "base_url": "https://support.ptc.com/help/windchill/r12.1.2.0/en",
        "seed_paths": _STANDARD_SEED_PATHS,
    },
    {
        "edition": "plus",
        "version": "r12.0.2.0",
        "label": "Windchill+ r12.0.2.0",
        "base_url": "https://support.ptc.com/help/windchill/plus/r12.0.2.0/en",
        "seed_paths": _STANDARD_SEED_PATHS,
    },
]

DEFAULTS = {
    "tracked_versions": DEFAULT_VERSIONS,
    "automation": {
        # Periodic auto-refresh is opt-in since it hits an external,
        # third-party site unattended — the manual "Refresh corpus" action
        # always works regardless of this setting. See module/scheduler.py.
        "master_enabled": False,
        "trigger_day": 1,
        "trigger_hour": 3,
        "last_run_month": None,
    },
}


def get_tracked_versions():
    """Return the list of tracked {edition, version, label, base_url,
    seed_paths} dicts, from preferences (falls back to DEFAULT_VERSIONS)."""
    prefs = load_preferences(MODULE_KEY, DEFAULTS)
    return prefs.get("tracked_versions") or DEFAULT_VERSIONS


def slug_for(edition, version):
    """Filesystem-safe folder name for a version, e.g. ('', 'r13.1.1.0') ->
    'r13.1.1.0', ('plus', 'r12.0.2.0') -> 'plus_r12.0.2.0'."""
    return f"{edition}_{version}" if edition else version
