"""
env_data_sync/module/scope.py
================================
Data-scope definition for the Data Rehost tool: every directory literally
named "data", "preferences", or "history" found anywhere under an
environment root is in scope — this matches the existing repo-wide
convention (see README.md's Module Structure) where per-module operational
state lives in exactly those folder names, as opposed to code
(module/, templates/, statics/) or transient scratch (uploads/, outputs/,
logs/, __pycache__).

Deliberately excludes this feature's own backup/version bookkeeping
(env_data_sync/data/backups, release_manager/data) so a rehost never scans
or copies its own safety-net archives, plus module_map (an admin/meta tool,
not operational data — see release_manager/module/scope.py's
NON_PROMOTABLE_MODULE_IDS for the code-side equivalent) and the platform's
own login/user-account data, which each environment must keep independent
of the others (rehosting PROD's accounts/access into TEST would silently
change who can log into TEST). Per user direction, 2026-07-12.
"""

import os
from pathlib import Path

from common.utils.fs_diff import sha256_of

SCOPE_DIRNAMES = {"data", "preferences", "history"}

# Top-level module dirs whose own "data" folder should be EXCLUDED from
# scanning — these are this feature's own bookkeeping (or another admin/meta
# tool's), not operational state to rehost.
_SELF_EXCLUDE_TOP = {"env_data_sync", "release_manager", "module_map"}

# Platform-wide login/access-control files (see common/utils/auth.py) —
# excluded by exact relative path since they live directly under the
# top-level data/ folder alongside ordinary rehostable data.
_EXCLUDE_RELATIVE_PATHS = {
    "data/users.json",
    "data/auth_settings.json",
    "data/login_audit.jsonl",
    "data/login_lockouts.json",
    "data/role_defaults.json",
}

_EXCLUDE_EXTS = {".log", ".pyc", ".tmp"}


_PRUNE_ALWAYS = {"__pycache__", "venv", ".venv", ".git"}


def scan_environment_data(env_root):
    """Scan env_root for every data/preferences/history directory, returning
    the same {rel_path: meta} shape as fs_diff.scan_tree. Nested "data" dirs
    (e.g. windchill_monitoring/data/history/*.csv) can only be found by
    walking the whole tree, but files are only ever stat()'d/hashed once the
    walk is actually inside a scope-named directory — everywhere else
    (dist/, nltk_data/, other modules' code, etc.) is traversed structurally
    only, never read. Without this split, scanning would sha256 every file
    in the whole repo before filtering, which is needlessly slow on a real
    deployment (see the plain scan_tree()-then-filter version this replaced)."""
    root = Path(env_root)
    result = {}

    for dirpath, dirnames, filenames in os.walk(root):
        cur = Path(dirpath)
        dirnames[:] = [d for d in dirnames if d not in _PRUNE_ALWAYS]

        rel_parts = cur.relative_to(root).parts
        if rel_parts and rel_parts[0] in _SELF_EXCLUDE_TOP:
            dirnames[:] = []  # don't descend into an excluded module at all
            continue

        if not any(part in SCOPE_DIRNAMES for part in rel_parts):
            continue  # not inside a scope dir yet — keep walking, don't hash here

        for fname in filenames:
            if os.path.splitext(fname)[1].lower() in _EXCLUDE_EXTS:
                continue
            full = cur / fname
            rel = full.relative_to(root).as_posix()
            if rel in _EXCLUDE_RELATIVE_PATHS:
                continue
            try:
                stat = full.stat()
                result[rel] = {"size": stat.st_size, "mtime": stat.st_mtime, "sha256": sha256_of(full)}
            except OSError:
                continue

    return result
