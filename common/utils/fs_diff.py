"""
common/utils/fs_diff.py
==========================
Generic directory-tree scan + diff, shared by env_data_sync/ (data rehost)
and release_manager/ (code promotion). Deliberately dependency-free (stdlib
only) so it can run against any environment root without importing anything
module-specific.

scan_tree() walks a root directory (filtered by an include/exclude dirname
policy — see env_data_sync/module/scope.py and release_manager/module/scope.py
for the two concrete policies) and returns a flat {rel_path: meta} map.
diff_scans() compares two such maps and classifies every path as
added/removed/modified/unchanged, the same three-way split
excel_compare/word_compare already use for their own diffs.
"""

import hashlib
import os
from pathlib import Path

_HASH_CHUNK = 1024 * 1024


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(_HASH_CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def scan_tree(root, exclude_dirnames=(), exclude_exts=(), only_dirnames=None):
    """Walk `root` and return {posix_rel_path: {"size", "mtime", "sha256"}}.

    exclude_dirnames: directory names pruned anywhere in the tree (e.g.
        "__pycache__", "logs").
    exclude_exts: file extensions (with leading dot) skipped.
    only_dirnames: if given, ONLY descend into top-level entries whose name
        is literally in this set (used by env_data_sync's data-scope, which
        cares solely about directories named "data"/"preferences"/"history"
        found anywhere under root — every other top-level dir is skipped
        entirely rather than walked and filtered).
    """
    root = Path(root)
    if not root.is_dir():
        return {}

    exclude_dirnames = set(exclude_dirnames)
    exclude_exts = {e.lower() for e in exclude_exts}
    result = {}

    for dirpath, dirnames, filenames in os.walk(root):
        cur = Path(dirpath)

        if only_dirnames is not None and cur == root:
            dirnames[:] = [d for d in dirnames if d in only_dirnames]
        else:
            dirnames[:] = [d for d in dirnames if d not in exclude_dirnames]

        for fname in filenames:
            ext = os.path.splitext(fname)[1].lower()
            if ext in exclude_exts:
                continue
            full = cur / fname
            try:
                stat = full.stat()
                rel = full.relative_to(root).as_posix()
                result[rel] = {
                    "size": stat.st_size,
                    "mtime": stat.st_mtime,
                    "sha256": sha256_of(full),
                }
            except OSError:
                continue

    return result


def diff_scans(source_scan, target_scan):
    """Compare two scan_tree() outputs. Returns a list of
    {"path", "status", "source_meta", "target_meta"}, status one of
    "added" (in source only), "removed" (in target only),
    "modified" (both, hash differs). Unchanged files are omitted — callers
    that need the full picture can reconstruct it from the two scans
    directly."""
    rows = []
    all_paths = sorted(set(source_scan) | set(target_scan))

    for path in all_paths:
        src_meta = source_scan.get(path)
        tgt_meta = target_scan.get(path)

        if src_meta and not tgt_meta:
            status = "added"
        elif tgt_meta and not src_meta:
            status = "removed"
        elif src_meta["sha256"] != tgt_meta["sha256"]:
            status = "modified"
        else:
            continue

        rows.append({
            "path": path,
            "status": status,
            "source_meta": src_meta,
            "target_meta": tgt_meta,
        })

    return rows
