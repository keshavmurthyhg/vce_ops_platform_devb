"""
windchill_env.py — canonical Windchill environment registry.

Single source of truth for "environment name -> base URL", shared by any
module that needs to resolve a Windchill environment label (as seen in
Snow ticket Work Notes / Additional Comments, e.g. "DEVA", "QA", "PROD")
to a clickable Windchill URL — currently the Search and RCA (report)
badge features (see common/utils/wc_badges.py).

windchill_automation/module/wc_driver.py imports BUILTIN_ENVIRONMENTS and
DEFAULT_ENV_SEED from here rather than defining its own copy, so the two
never drift apart. That module's own ENVIRONMENTS registry (which also
supports user-added custom environments, persisted to
data/preferences/windchill_automation_preferences.json) is unaffected — it just
seeds from the same list.
"""
import re
from common.utils.links import WINDCHILL_PROD_URL

# ── Built-in environments (fixed ports/profiles, used by windchill_automation's
#    Selenium automation) ──────────────────────────────────────────────
BUILTIN_ENVIRONMENTS: dict = {
    "TEST": {
        "base_url":      "https://testvcewindchill.got.volvo.net/Windchill",
        "debug_port":    9223,
        "user_data_dir": r"C:\EdgeDebugTest",
        "label":         "TEST — testvcewindchill.got.volvo.net",
    },
    "PROD": {
        "base_url":      WINDCHILL_PROD_URL,
        "debug_port":    9225,
        "user_data_dir": r"C:\EdgeDebugProd",
        "label":         "PROD — vcewindchill.got.volvo.net",
    },
    "QA": {
        "base_url":      "https://qavcewindchill.got.volvo.net/Windchill",
        "debug_port":    9226,
        "user_data_dir": r"C:\EdgeDebugQA",
        "label":         "QA — qavcewindchill.got.volvo.net",
    },
    "DEVA": {
        "base_url":      "https://devavcewindchill.got.volvo.net/Windchill",
        "debug_port":    9227,
        "user_data_dir": r"C:\EdgeDebugDEVA",
        "label":         "DEVA — devavcewindchill.got.volvo.net",
    },
}

# Full default Windchill environment list (name, base_url) — used by
# windchill_automation's seed_default_environments() to bulk-register the standard
# set, and by get_windchill_home_url() below to resolve a badge link
# without requiring that seeding step to have happened.
DEFAULT_ENV_SEED: list = [
    ("PROD",    WINDCHILL_PROD_URL),
    ("QA",      "https://qavcewindchill.got.volvo.net/Windchill"),
    ("QB",      "https://qbvcewindchill.got.volvo.net/Windchill"),
    ("TEST",    "https://testvcewindchill.got.volvo.net/Windchill"),
    ("TestA",   "https://testavcewindchill.got.volvo.net/Windchill"),
    ("TestB",   "https://testbvcewindchill.got.volvo.net/Windchill"),
    ("MBM",     "https://mbmvcewindchill.got.volvo.net/Windchill"),
    ("DevA",    "https://devavcewindchill.got.volvo.net/Windchill"),
    ("DevB",    "https://devbvcewindchill.got.volvo.net/Windchill"),
    ("DevC",    "https://devcvcewindchill.got.volvo.net/Windchill"),
    ("DevMA",   "https://devmavcewindchill.got.volvo.net/Windchill"),
    ("DEV-WCU", "https://wcuvcewindchill.got.volvo.net/Windchill"),
    ("INT VCE", "https://intvcewindchill.got.volvo.net/Windchill"),
    ("EDU2",    "https://edu2vcewindchill.got.volvo.net/Windchill"),
    ("AOM DEV", "https://aomdevvcewindchill.got.volvo.net/Windchill"),
    ("WC13",    "https://wc13vcewindchill.got.volvo.net/Windchill"),
    ("WCU",     "https://wcuvcewindchill.got.volvo.net/Windchill"),
]


def _normalize_key(name: str) -> str:
    """'DevA' / 'DEV-WCU' / 'INT VCE' -> 'DEVA' / 'DEVWCU' / 'INTVCE'."""
    return re.sub(r"[^A-Za-z0-9]+", "", (name or "")).upper()


# Normalized-label -> base URL, built once from DEFAULT_ENV_SEED (BUILTIN_
# ENVIRONMENTS entries are a subset of the same PROD/TEST rows already
# present in DEFAULT_ENV_SEED, so no separate merge is needed).
_ENV_URL_BY_KEY: dict = {
    _normalize_key(name): base_url.rstrip("/") for name, base_url in DEFAULT_ENV_SEED
}

# Loose text tokens seen in Snow Work Notes / Additional Comments -> the
# normalized key above. Anything not listed here is looked up as-is
# (already normalized), so e.g. "PROD"/"QA"/"WC13" resolve without an
# alias entry. Generic "DEV"/"TEST" (no suffix letter) can't be mapped to
# one specific environment, so they deliberately have no alias — those
# stay label-only badges with no link.
ENV_ALIASES: dict = {
    "DEVA":     "DEVA",
    "DEVB":     "DEVB",
    "DEVC":     "DEVC",
    "DEVMA":    "DEVMA",
    "TESTA":    "TESTA",
    "TESTB":    "TESTB",
    "DEVWCU":   "DEVWCU",
    "INTVCE":   "INTVCE",
    "AOMDEV":   "AOMDEV",
}


def normalize_env_label(label: str) -> str:
    """Canonicalize a loose environment token (as detected from free text)
    to the form used by ENV_ALIASES / _ENV_URL_BY_KEY lookups."""
    key = _normalize_key(label)
    return ENV_ALIASES.get(key, key)


def get_windchill_home_url(env_label: str) -> str:
    """Resolve an environment label to that environment's Windchill homepage
    URL. Falls back to PROD when the label is missing or doesn't map to a
    known environment (e.g. a generic 'UAT'/'STAGE' mention, or plain
    'DEV'/'TEST' with no suffix) — DCN/Part badges should always be
    clickable, defaulting to PROD when the environment can't be pinned down."""
    key = normalize_env_label(env_label) if env_label else ""
    base_url = _ENV_URL_BY_KEY.get(key) or _ENV_URL_BY_KEY["PROD"]
    return f"{base_url}/app/#ptc1/homepage"


def get_environments_for_frontend() -> dict:
    """Normalized env key -> Windchill homepage URL, for injecting into page
    JS (see common/templates/main.html window.WC_ENVIRONMENTS). Keyed the
    same way normalize_env_label()/badges.js's own JS-side normalization
    produce, so the client can look up window.WC_ENVIRONMENTS[normalized]
    directly without needing ENV_ALIASES duplicated in JS."""
    return {
        key: f"{base_url}/app/#ptc1/homepage"
        for key, base_url in _ENV_URL_BY_KEY.items()
    }
