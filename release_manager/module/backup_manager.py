"""
release_manager/module/backup_manager.py
===========================================
Two kinds of backup, serving different purposes:

1. Staging backup (backup_changed_files) — a lightweight zip of just the
   handful of files about to be overwritten by a Deploy step, taken right
   before copying. Exists purely so an in-progress release can be
   cancelled cleanly (Cancel restores it) — NOT part of the permanent
   version history.

2. Full snapshot (backup_full_snapshot) — taken at Finalize time, once
   validation has passed and the admin commits to a new version number.
   Captures the ENTIRE code scope on the target (every in-scope module,
   not just the ones touched this release), because rolling back to an
   old version later needs to restore the whole app to how it looked then,
   not just the files one particular release happened to touch. This zip
   becomes that version's immutable backup_ref in
   common/utils/version_manager's history — never edited after creation,
   only ever read back for a restore.
"""

import zipfile
import subprocess
from datetime import datetime
from pathlib import Path

from common.logger import setup_logger
from common.utils.env_ignore import has_env_specific_rule, merge_preserving_env_lines
from release_manager.module.scope import scan_environment_code, MODULE_IDS, is_promotable_code_path

logger = setup_logger("release_manager")

BACKUPS_DIR = Path("release_manager/data/backups")
STAGING_DIR = BACKUPS_DIR / "_staging"


def backup_changed_files(target_root, rel_paths):
    target_root = Path(target_root)
    existing = [p for p in rel_paths if (target_root / p).is_file()]
    if not existing:
        return None

    STAGING_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path = STAGING_DIR / f"staging_{stamp}.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in existing:
            zf.write(target_root / rel, rel)

    logger.info(f"Staging backup written → {path} ({len(existing)} files)")
    return str(path)


def restore_staging(staging_path, target_root):
    """Restores a staging backup onto target_root, overwriting whatever's
    there now — used by Cancel to undo an in-progress (not yet finalized)
    deploy."""
    target_root = Path(target_root)
    restored = []
    with zipfile.ZipFile(staging_path, "r") as zf:
        for name in zf.namelist():
            dest = (target_root / name).resolve()
            if target_root.resolve() not in dest.parents:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(name) as src, open(dest, "wb") as out:
                out.write(src.read())
            restored.append(name)
    logger.info(f"Restored staging backup {staging_path} → {len(restored)} files")
    return restored


def backup_full_snapshot(target_root, env_name, version_label):
    """Zips the target's entire in-scope code (all MODULE_IDS + root
    app.py) — this becomes the immutable backup_ref for a released
    version."""
    target_root = Path(target_root)
    scan = scan_environment_code(target_root, module_ids=None)

    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_version = version_label.replace("/", "_")
    path = BACKUPS_DIR / f"{env_name}_{safe_version}__{stamp}.zip"

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in scan:
            zf.write(target_root / rel, rel)

    logger.info(f"Full version snapshot written → {path} ({len(scan)} files)")
    return str(path)


def backup_git_snapshot(repo_root, env_name, version_label, commit="HEAD"):
    """Create an immutable release snapshot from committed Git state only."""
    repo_root = Path(repo_root)
    listed = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", commit], cwd=repo_root,
        capture_output=True, text=True, timeout=30,
    )
    if listed.returncode != 0:
        raise ValueError(listed.stderr.strip() or "Could not list committed release files.")
    paths = {Path(path).as_posix() for path in listed.stdout.splitlines()
             if is_promotable_code_path(Path(path).as_posix())}
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_version = version_label.replace("/", "_")
    path = BACKUPS_DIR / f"{env_name}_{safe_version}__{stamp}.zip"
    archived = subprocess.run(
        ["git", "archive", "--format=zip", f"--output={path.resolve()}",
         commit, "--", *sorted(paths)],
        cwd=repo_root, capture_output=True, timeout=120,
    )
    if archived.returncode != 0:
        raise ValueError(archived.stderr.decode(errors="replace").strip()
                         or "Could not archive committed release files.")
    logger.info(f"Committed Git snapshot written: {path} ({len(paths)} files)")
    return str(path)


def restore_full_snapshot(backup_path, target_root):
    """Restores a full snapshot onto target_root. Only overwrites/creates
    files present in the snapshot — files added to target after that
    version (by later releases) that aren't in this snapshot are left
    alone, a known/documented limitation of file-level rollback. For files
    with an environment-specific-line rule (port/host binding,
    common/config.py's ENV flag — see common/utils/env_ignore.py), the
    target's OWN current value for those lines is kept rather than being
    overwritten by whatever the old snapshot happened to record — a
    rollback restoring old code must not also roll back which environment
    the target thinks it is."""
    target_root = Path(target_root)
    restored = []
    with zipfile.ZipFile(backup_path, "r") as zf:
        snapshot_names = {
            Path(name).as_posix() for name in zf.namelist()
            if not name.endswith("/") and is_promotable_code_path(Path(name).as_posix())
        }
        removed = []
        for name in sorted(set(scan_environment_code(target_root)) - snapshot_names):
            dest = (target_root / name).resolve()
            if target_root.resolve() in dest.parents and dest.is_file():
                dest.unlink()
                removed.append(name)

        for name in sorted(snapshot_names):
            top = name.split("/")[0]
            if top not in MODULE_IDS and name != "app.py":
                continue
            dest = (target_root / name).resolve()
            if target_root.resolve() not in dest.parents:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)

            with zf.open(name) as src:
                raw = src.read()

            if has_env_specific_rule(name) and dest.is_file():
                try:
                    snapshot_lines = raw.decode("utf-8", errors="replace").splitlines()
                    target_lines = dest.read_text(encoding="utf-8", errors="replace").splitlines()
                    merged = merge_preserving_env_lines(name, snapshot_lines, target_lines)
                    dest.write_text("\n".join(merged) + "\n", encoding="utf-8")
                    restored.append(name)
                    continue
                except OSError:
                    pass  # fall through to a plain restore below

            with open(dest, "wb") as out:
                out.write(raw)
            restored.append(name)
    logger.info(f"Restored full snapshot {backup_path} → {len(restored)} files")
    return restored
