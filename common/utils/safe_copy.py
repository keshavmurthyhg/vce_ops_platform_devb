"""
common/utils/safe_copy.py
============================
Path-validated file copy/remove between two environment roots, shared by
env_data_sync/ (data rehost) and release_manager/ (code promotion/rollback).

Mirrors module_map/module_map_routes.py's existing safety pattern exactly:
never trust a client-submitted path list at face value — every path is
re-validated here against the same rules module_map uses (resolved path must
land inside the target root, via Path.resolve() + a parents check; top-level
component must be in the caller's allowed scope, when given) before any
filesystem mutation happens.
"""

import shutil
from pathlib import Path


def resolve_safe(root: Path, rel_path: str, scope_dirnames):
    """Returns the resolved absolute Path for rel_path under root, or None if
    it fails any safety check (traversal outside root, empty, or — when
    scope_dirnames is given — a top-level component not in that allow-list).
    Public so other callers needing the same path-safety check without a
    plain byte copy (e.g. release_manager's env-specific-line-preserving
    write) don't have to re-implement it."""
    if not rel_path or rel_path.startswith("/") or ".." in Path(rel_path).parts:
        return None

    top = rel_path.split("/")[0]
    if scope_dirnames is not None and top not in scope_dirnames:
        return None

    candidate = (root / rel_path).resolve()
    root_resolved = root.resolve()
    if root_resolved != candidate and root_resolved not in candidate.parents:
        return None
    return candidate


# Old private name kept as an alias — internal callers below were written
# against it before this was made public.
_resolve_safe = resolve_safe


def copy_selected(src_root, dest_root, rel_paths, scope_dirnames=None):
    """Copy each rel_path from src_root to dest_root (creating parent dirs as
    needed), preserving mtime via shutil.copy2. Returns
    {"copied": [rel_path...], "skipped": [{"path", "reason"}...]}."""
    src_root, dest_root = Path(src_root), Path(dest_root)
    copied, skipped = [], []

    for rel in rel_paths:
        src = _resolve_safe(src_root, rel, scope_dirnames)
        if src is None:
            skipped.append({"path": rel, "reason": "invalid or out-of-scope path"})
            continue
        if not src.is_file():
            skipped.append({"path": rel, "reason": "source file no longer exists"})
            continue

        dest = _resolve_safe(dest_root, rel, scope_dirnames)
        if dest is None:
            skipped.append({"path": rel, "reason": "invalid destination path"})
            continue

        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(src), str(dest))
            copied.append(rel)
        except OSError as exc:
            skipped.append({"path": rel, "reason": f"copy failed: {exc}"})

    return {"copied": copied, "skipped": skipped}


def remove_selected(root, rel_paths, scope_dirnames=None):
    """Delete each rel_path under root. Returns
    {"removed": [...], "skipped": [{"path", "reason"}...]}. Used only for the
    explicit, opt-in "also remove files missing from source" path in
    env_data_sync — never called implicitly."""
    root = Path(root)
    removed, skipped = [], []

    for rel in rel_paths:
        target = _resolve_safe(root, rel, scope_dirnames)
        if target is None:
            skipped.append({"path": rel, "reason": "invalid or out-of-scope path"})
            continue
        if not target.is_file():
            skipped.append({"path": rel, "reason": "already gone"})
            continue
        try:
            target.unlink()
            removed.append(rel)
        except OSError as exc:
            skipped.append({"path": rel, "reason": f"remove failed: {exc}"})

    return {"removed": removed, "skipped": skipped}
