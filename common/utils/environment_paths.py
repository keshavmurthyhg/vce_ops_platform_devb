"""
common/utils/environment_paths.py
====================================
Registry of filesystem roots for this Ops Platform's own DEV/TEST/PROD(/DEVA)
deployments — NOT the real Windchill PLM server tiers (see
common/utils/windchill_env.py for those). Used by env_data_sync/ (data
rehost) and release_manager/ (code promotion + release) so both can resolve
"TEST" or "PROD" to an actual folder to scan/diff/copy against.

Persisted to data/environment_paths.json, same direct-write JSON convention
as company_config.py / role_defaults.py. DEV always defaults to this app's
own running root (no config needed to diff/act against yourself); other
environments start unset until an admin fills them in from the
release_manager Settings tab — every consumer must treat an unset path as
"not configured" and refuse to scan/copy against it.
"""

import json
import os
from pathlib import Path

from common.config import ENV

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
ENV_PATHS_FILE = "data/environment_paths.json"

# Canonical environment keys this feature understands. DEVA is a second dev
# instance (per user's own naming), distinct from the DEV this process runs
# as.
LOCAL_ENV = ENV.upper()
KNOWN_ENVS = tuple(dict.fromkeys(("DEV", LOCAL_ENV, "TEST", "PROD", "DEVA")))


def _defaults():
    return {
        "DEV": str(PROJECT_ROOT),
        LOCAL_ENV: str(PROJECT_ROOT),
        "TEST": "",
        "PROD": "",
        "DEVA": "",
    }


def load_environment_paths():
    """Returns {env_name: absolute_path_str}. Unconfigured envs map to ''."""
    defaults = _defaults()
    if not os.path.exists(ENV_PATHS_FILE):
        return defaults
    try:
        with open(ENV_PATHS_FILE, "r", encoding="utf-8") as f:
            saved = json.load(f)
    except Exception:
        return defaults
    merged = {**defaults, **saved}
    # DEV is always this running process's own root — never let a stale
    # saved value point somewhere else out from under it.
    merged["DEV"] = str(PROJECT_ROOT)
    merged[LOCAL_ENV] = str(PROJECT_ROOT)
    return merged


def save_environment_paths(updates):
    """Merge `updates` (subset of KNOWN_ENVS -> path string) onto the stored
    registry and write back. DEV is not user-editable."""
    current = load_environment_paths()
    for env, path in updates.items():
        if env not in KNOWN_ENVS or env in ("DEV", LOCAL_ENV):
            continue
        current[env] = (path or "").strip()

    os.makedirs(os.path.dirname(ENV_PATHS_FILE), exist_ok=True)
    with open(ENV_PATHS_FILE, "w", encoding="utf-8") as f:
        json.dump(current, f, indent=2)
    return current


def get_environment_root(env_name):
    """Returns the configured Path for env_name, or None if unknown/unset/
    non-existent on disk. Callers must check for None before scanning/copying
    — an unconfigured environment must never silently resolve to something
    else."""
    paths = load_environment_paths()
    raw = paths.get(env_name)
    if not raw:
        return None
    p = Path(raw)
    if not p.is_dir():
        return None
    return p
