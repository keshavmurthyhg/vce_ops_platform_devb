"""
release_manager/module/scope.py
==================================
Code-scope definition for the Promote/Release workflow: every top-level Flask
module folder (same list dependency_analyzer.py already maintains as
SCOPE_DIRS, the authoritative registry of "real modules" in this app), minus
the platform's own admin/meta tooling (see NON_PROMOTABLE_MODULE_IDS below),
plus the root app.py entry point. Data/log/scratch folders are excluded
everywhere via exclude_dirnames, mirroring the exclude philosophy root
app.py already uses for its own package-download feature
(_SKIP_DIRS/_SKIP_EXTS), tightened to also drop "data" (a code promotion
must never touch operational data — see env_data_sync for that).
"""

import hashlib
from pathlib import Path

from common.utils.fs_diff import scan_tree, sha256_of
from common.utils.dependency_analyzer import SCOPE_DIRS as _DEP_SCOPE_DIRS
from common.utils.text_diff import read_text_lines
from common.utils.env_ignore import has_env_specific_rule, masked_sha256

# These exist in every environment already as part of the shared codebase
# (not something DEV "ships" to TEST/PROD independently) and manage the
# platform itself rather than doing work for end users, so they're never
# eligible to be diffed/promoted/rehosted — each environment's copy is
# expected to stay in lockstep with its own deployment, not with another
# environment's. Per user direction, 2026-07-12.
NON_PROMOTABLE_MODULE_IDS = {
    "env_data_sync",
    "module_map",
    "new_look",
    "investigation_center",
    "windchill_automation",
}

MODULE_IDS = sorted((set(_DEP_SCOPE_DIRS) | {"release_manager", "env_data_sync"}) - NON_PROMOTABLE_MODULE_IDS)

# Admin routes, templates, and help are application code and must be promoted
# together. Excluding the backend while promoting its JavaScript/templates
# creates an incompatible deployment (for example, a new UI calling routes
# that do not exist in the target). Environment-specific users, credentials,
# and preferences live under excluded data directories, so promoting this
# code cannot overwrite the target environment's operational state.
ADMIN_CONSOLE_EXCLUDE_PATHS = set()

CODE_EXCLUDE_DIRNAMES = {
    "data", "logs", "uploads", "output", "outputs", "downloads", "backups",
    "__pycache__", "venv", ".venv", "node_modules", ".git", ".pytest_cache",
}
CODE_EXCLUDE_EXTS = {".log", ".pyc", ".pyo", ".tmp", ".db", ".md", ".bak"}

# Environment-owned UI experiments live inside an otherwise shared module.
# A source environment that does not carry these files must not report them
# as removals (or delete them from a target) during promotion.
CODE_EXCLUDE_PATH_PREFIXES = {
    "command_center/statics/concepts/",
    "command_center/templates/concepts/",
}
CODE_EXCLUDE_PATHS = {
    "common/home_tiles_local.py",
}

# Text file extensions eligible for a per-file content diff (text_diff);
# anything else still gets an added/removed/modified verdict but no inline
# content view.
TEXT_EXTS = {
    ".py", ".html", ".js", ".css", ".txt", ".json",
    ".ps1", ".svg", ".spec",
}


def is_text_code_path(rel_path):
    """Return whether a release path should be compared as logical text.

    Timestamped editor backups such as ``page.html.bak_20260923`` have a
    synthetic final suffix, but their content is still HTML.  Treat them as
    text so Git archive newline normalization cannot create a false change.
    """
    path = Path(rel_path)
    name = path.name.lower()
    return path.suffix.lower() in TEXT_EXTS or ".html.bak_" in name

# Each environment owns a deliberately different root app.py composition.
# Comparing or promoting DEVA's entry point would reintroduce DEVA-only
# modules into DEVB/TEST/PROD, so only shared root files are in release scope.
ROOT_FILES = ["requirements.txt"]


def _text_content_sha256(lines):
    """Hash logical text lines independently of their original separators."""
    return hashlib.sha256(
        "\n".join(lines).encode("utf-8", errors="replace")
    ).hexdigest()


def _mask_env_specific(full_path, meta, full_file_path: Path):
    """Use a content-oriented hash for text files.

    ``read_text_lines`` removes line terminators, just like the side-by-side
    diff. Hashing those lines prevents LF/CRLF-only changes (or a missing
    final newline) from producing a misleading ``modified`` row.
    Binary/unreadable files retain their raw byte hash.
    """
    if not is_text_code_path(full_path):
        return meta
    lines = read_text_lines(full_file_path)
    if lines is None:
        return meta
    if has_env_specific_rule(full_path):
        digest = masked_sha256(full_path, lines)
    else:
        digest = _text_content_sha256(lines)
    return {**meta, "sha256": digest}


def scan_environment_code(env_root, module_ids=None):
    """Scan env_root for every in-scope module's code, returning
    {"<module>/<relpath>": meta} (root files are keyed by their bare name,
    e.g. "app.py"). module_ids restricts the scan to a subset of
    MODULE_IDS — pass None for everything."""
    root = Path(env_root)
    wanted = set(module_ids) if module_ids else set(MODULE_IDS)
    result = {}

    for module_id in sorted(wanted & set(MODULE_IDS)):
        dir_name = module_id
        module_root = root / dir_name
        if not module_root.is_dir():
            continue
        scanned = scan_tree(module_root, exclude_dirnames=CODE_EXCLUDE_DIRNAMES,
                             exclude_exts=CODE_EXCLUDE_EXTS)
        for rel, meta in scanned.items():
            full_path = f"{module_id}/{rel}"
            if full_path in CODE_EXCLUDE_PATHS:
                continue
            if any(full_path.startswith(prefix) for prefix in CODE_EXCLUDE_PATH_PREFIXES):
                continue
            if full_path in ADMIN_CONSOLE_EXCLUDE_PATHS:
                continue
            result[full_path] = _mask_env_specific(full_path, meta, module_root / rel)

    if module_ids is None or "app.py" in (module_ids or []):
        for fname in ROOT_FILES:
            f = root / fname
            if f.is_file():
                stat = f.stat()
                meta = {"size": stat.st_size, "mtime": stat.st_mtime, "sha256": sha256_of(f)}
                result[fname] = _mask_env_specific(fname, meta, f)

    return result


def path_module_id(rel_path):
    """Best-effort module id for a scanned path (first path segment, or
    'app.py' itself for the root entry file)."""
    return rel_path.split("/")[0]


def is_promotable_code_path(rel_path):
    """Return whether a normalized relative path belongs to release code scope."""
    path = Path(rel_path)
    normalized = path.as_posix()
    if normalized in ROOT_FILES:
        return True
    if normalized in CODE_EXCLUDE_PATHS:
        return False
    if any(normalized.startswith(prefix) for prefix in CODE_EXCLUDE_PATH_PREFIXES):
        return False
    if not path.parts or path_module_id(normalized) not in MODULE_IDS:
        return False
    if any(part in CODE_EXCLUDE_DIRNAMES for part in path.parts[:-1]):
        return False
    return path.suffix.lower() not in CODE_EXCLUDE_EXTS
