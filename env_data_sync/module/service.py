"""
env_data_sync/module/service.py
==================================
Orchestrates the Data Rehost workflow: diff a source environment's data
against a target's, then copy an admin-selected subset over — with an
automatic pre-overwrite backup of whatever's about to change on the target,
so a rehost is always undoable even though it isn't part of release_manager's
semantic version history (data isn't "released", it's just refreshed).
"""

import os
import zipfile
from datetime import datetime
from pathlib import Path

from common.logger import setup_logger
from common.utils.environment_paths import get_environment_root
from common.utils.fs_diff import diff_scans
from common.utils.safe_copy import copy_selected, remove_selected
from common.utils.diff_xlsx import build_diff_workbook

from env_data_sync.module.scope import scan_environment_data, SCOPE_DIRNAMES

logger = setup_logger("env_data_sync")

BACKUPS_DIR = Path("env_data_sync/data/backups")


class EnvironmentNotConfigured(Exception):
    def __init__(self, env_name):
        super().__init__(
            f"'{env_name}' has no configured, reachable path yet — "
            f"set it in Release Manager > Settings > Environment Paths first."
        )
        self.env_name = env_name


def _require_root(env_name):
    root = get_environment_root(env_name)
    if root is None:
        raise EnvironmentNotConfigured(env_name)
    return root


def diff(source_env, target_env):
    source_root = _require_root(source_env)
    target_root = _require_root(target_env)

    source_scan = scan_environment_data(source_root)
    target_scan = scan_environment_data(target_root)
    rows = diff_scans(source_scan, target_scan)

    return {
        "source_env": source_env,
        "target_env": target_env,
        "source_root": str(source_root),
        "target_root": str(target_root),
        "rows": rows,
        "summary": {
            "added": sum(1 for r in rows if r["status"] == "added"),
            "removed": sum(1 for r in rows if r["status"] == "removed"),
            "modified": sum(1 for r in rows if r["status"] == "modified"),
        },
    }


def diff_workbook(source_env, target_env):
    """Same comparison as diff(), packaged as a downloadable .xlsx (see
    common/utils/diff_xlsx.py)."""
    result = diff(source_env, target_env)
    return build_diff_workbook(result["rows"], source_env, target_env, sheet_title="Data Diff")


def _backup_target_files(target_root, rel_paths, target_env):
    """Zips the CURRENT content of rel_paths on target (pre-overwrite) —
    an undo safety net, not a semantic version snapshot."""
    existing = [p for p in rel_paths if (target_root / p).is_file()]
    if not existing:
        return None

    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = BACKUPS_DIR / f"{target_env}_{stamp}.zip"

    with zipfile.ZipFile(backup_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in existing:
            zf.write(target_root / rel, rel)

    logger.info(f"Data rehost backup written → {backup_path} ({len(existing)} files)")
    return str(backup_path)


def apply_rehost(source_env, target_env, selected_paths, also_remove_missing, actor):
    """Re-validates the selection against a fresh diff (never trusts the
    client's snapshot), backs up what's about to be overwritten/removed on
    the target, then copies added/modified files and — only if
    also_remove_missing is True — removes files present on target but
    missing from source. Returns a result dict for the UI."""
    source_root = _require_root(source_env)
    target_root = _require_root(target_env)

    current = diff(source_env, target_env)
    current_by_path = {r["path"]: r for r in current["rows"]}

    to_copy, to_remove, stale = [], [], []
    for rel in selected_paths:
        row = current_by_path.get(rel)
        if row is None:
            stale.append({"path": rel, "reason": "no longer different — selection is stale, refresh and retry"})
            continue
        if row["status"] in ("added", "modified"):
            to_copy.append(rel)
        elif row["status"] == "removed":
            if also_remove_missing:
                to_remove.append(rel)
            else:
                stale.append({"path": rel, "reason": "present only on target — enable 'also remove' to delete it"})

    backup_ref = _backup_target_files(target_root, to_copy + to_remove, target_env)

    copy_result = copy_selected(source_root, target_root, to_copy, scope_dirnames=None)
    remove_result = remove_selected(target_root, to_remove, scope_dirnames=None) \
        if to_remove else {"removed": [], "skipped": []}

    logger.info(
        f"Data rehost {source_env} -> {target_env} by {actor}: "
        f"{len(copy_result['copied'])} copied, {len(remove_result['removed'])} removed, "
        f"{len(copy_result['skipped']) + len(remove_result['skipped']) + len(stale)} skipped"
    )

    return {
        "backup_ref": backup_ref,
        "copied": copy_result["copied"],
        "removed": remove_result["removed"],
        "skipped": copy_result["skipped"] + remove_result["skipped"] + stale,
    }
