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
import zlib
from datetime import datetime
from pathlib import Path

from common.logger import setup_logger
from common.utils.env_ignore import (
    has_env_specific_rule, masked_sha256, merge_preserving_env_lines,
)
from release_manager.module.scope import (
    scan_environment_code, MODULE_IDS, is_promotable_code_path,
    is_text_code_path, _text_content_sha256,
)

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


def list_snapshot_files(backup_path):
    """Return safe file names stored in an immutable release snapshot."""
    with zipfile.ZipFile(backup_path, "r") as zf:
        return sorted({
            Path(name).as_posix() for name in zf.namelist()
            if not name.endswith("/")
            and not Path(name).is_absolute()
            and ".." not in Path(name).parts
        })


def snapshot_file_details(backup_path, target_root):
    """Compare snapshot members with target disk files without extracting them."""
    target_root = Path(target_root).resolve()
    details = []
    with zipfile.ZipFile(backup_path, "r") as zf:
        for info in sorted(zf.infolist(), key=lambda item: item.filename):
            name = Path(info.filename).as_posix()
            if info.is_dir() or Path(name).is_absolute() or ".." in Path(name).parts:
                continue
            dest = (target_root / name).resolve()
            if target_root not in dest.parents or not dest.is_file():
                status = "missing"
                disk_size = None
                disk_crc = None
                disk_modified_at = None
            else:
                disk_stat = dest.stat()
                disk_size = disk_stat.st_size
                disk_modified_at = datetime.fromtimestamp(disk_stat.st_mtime).isoformat(timespec="seconds")
                crc = 0
                with open(dest, "rb") as disk_file:
                    for chunk in iter(lambda: disk_file.read(1024 * 1024), b""):
                        crc = zlib.crc32(chunk, crc)
                disk_crc = crc & 0xFFFFFFFF
                raw_snapshot = None
                if is_text_code_path(name) and info.file_size <= 2 * 1024 * 1024:
                    raw_snapshot = zf.read(info)
                if raw_snapshot is not None and b"\x00" not in raw_snapshot:
                    try:
                        snapshot_lines = raw_snapshot.decode("utf-8").splitlines()
                        disk_lines = dest.read_text(encoding="utf-8", errors="strict").splitlines()
                    except (UnicodeDecodeError, OSError):
                        snapshot_lines = disk_lines = None
                    if snapshot_lines is not None:
                        if has_env_specific_rule(name):
                            snapshot_digest = masked_sha256(name, snapshot_lines)
                            disk_digest = masked_sha256(name, disk_lines)
                        else:
                            snapshot_digest = _text_content_sha256(snapshot_lines)
                            disk_digest = _text_content_sha256(disk_lines)
                        status = "same" if snapshot_digest == disk_digest else "changed"
                    else:
                        status = "same" if disk_size == info.file_size and disk_crc == info.CRC else "changed"
                else:
                    status = "same" if disk_size == info.file_size and disk_crc == info.CRC else "changed"
            details.append({
                "path": name,
                "status": status,
                "snapshot_size": info.file_size,
                "disk_size": disk_size,
                "disk_crc": disk_crc,
                "disk_modified_at": disk_modified_at,
            })
    return details


def snapshot_file_fingerprints(backup_path):
    """Return compact ZIP fingerprints for release-to-release provenance."""
    with zipfile.ZipFile(backup_path, "r") as zf:
        return {
            Path(info.filename).as_posix(): (info.file_size, info.CRC)
            for info in zf.infolist()
            if not info.is_dir()
            and not Path(info.filename).is_absolute()
            and ".." not in Path(info.filename).parts
        }


def restore_selected_files(backup_path, target_root, rel_paths):
    """Restore only explicitly selected files from a release snapshot."""
    target_root = Path(target_root).resolve()
    requested = {Path(name).as_posix() for name in rel_paths}
    if not requested:
        raise ValueError("Select at least one snapshot file to restore.")
    if any(Path(name).is_absolute() or ".." in Path(name).parts for name in requested):
        raise ValueError("Invalid snapshot file path.")

    restored = []
    with zipfile.ZipFile(backup_path, "r") as zf:
        available = set(list_snapshot_files(backup_path))
        missing = sorted(requested - available)
        if missing:
            raise ValueError(f"Files are not present in this snapshot: {', '.join(missing[:3])}")

        for name in sorted(requested):
            dest = (target_root / name).resolve()
            if target_root not in dest.parents:
                raise ValueError(f"Invalid restore destination: {name}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            raw = zf.read(name)

            if has_env_specific_rule(name) and dest.is_file():
                snapshot_lines = raw.decode("utf-8", errors="replace").splitlines()
                target_lines = dest.read_text(encoding="utf-8", errors="replace").splitlines()
                merged = merge_preserving_env_lines(name, snapshot_lines, target_lines)
                dest.write_text("\n".join(merged) + "\n", encoding="utf-8")
            else:
                with open(dest, "wb") as out:
                    out.write(raw)
            restored.append(name)
    logger.info(f"Selectively restored {len(restored)} files from {backup_path}")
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
