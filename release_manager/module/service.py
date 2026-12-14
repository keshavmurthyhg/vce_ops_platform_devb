"""
release_manager/module/service.py
====================================
Orchestrates the Promote -> Deploy -> Validate -> Finalize (Release) -> or
Rollback workflow. An advisory per-target-environment lock
(release_manager/data/lock_<ENV>.json) prevents two admins from racing
conflicting deploys. Expired locks remain recoverable because they also hold
the only reference to the staging backup needed for a safe cancellation.
"""

import hashlib
import json
import os
import re
import subprocess
import tempfile
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from common.logger import setup_logger
from common.utils.environment_paths import get_environment_root
from common.utils.fs_diff import diff_scans
from common.utils.safe_copy import copy_selected, remove_selected, resolve_safe
from common.utils.version_manager import (
    load_versions, save_versions, is_valid_version, is_greater, next_bugfix_version,
    append_history, next_release_version, parse_semver,
)
from common.utils.text_diff import build_diff_rows, read_text_lines
from common.utils.env_ignore import (
    has_env_specific_rule, merge_preserving_env_lines, ignorable_line_indices,
    masked_sha256,
)
from common.utils.diff_xlsx import build_diff_workbook, build_detailed_diff_workbook

from release_manager.module.scope import (
    scan_environment_code, MODULE_IDS, path_module_id, ROOT_FILES,
    _text_content_sha256, is_promotable_code_path, is_text_code_path,
)
from release_manager.module import backup_manager, validate as validate_mod

logger = setup_logger("release_manager")

SELF_PROMOTION_ENVS = {"DEVA", "DEVB"}
_HISTORY_NOTE_PATH_RE = re.compile(r"^\s*[~+\-]\s+(.+?)\s+\((?:modified|added|removed)\)\s*$")


def _history_changed_paths(entry):
    """Return exact audited paths, with legacy release-note fallback."""
    explicit = entry.get("restored_paths") or entry.get("deployed_paths")
    if explicit is not None:
        return set(explicit)
    return {
        match.group(1)
        for line in str(entry.get("notes") or "").splitlines()
        if (match := _HISTORY_NOTE_PATH_RE.match(line))
    }

LOCK_DIR = Path("release_manager/data")
LOCK_STALE_AFTER = timedelta(minutes=30)


class EnvironmentNotConfigured(Exception):
    def __init__(self, env_name):
        super().__init__(
            f"'{env_name}' has no configured, reachable path yet — "
            f"set it in Release Manager > Settings > Environment Paths first."
        )


class LockHeld(Exception):
    def __init__(self, holder, expires_at):
        super().__init__(f"A release to this environment is already in progress (started by {holder}).")
        self.holder = holder
        self.expires_at = expires_at


class NoPendingDeploy(Exception):
    def __init__(self):
        super().__init__("No in-progress deploy found for this environment — Deploy first.")


def _require_root(env_name):
    root = get_environment_root(env_name)
    if root is None:
        raise EnvironmentNotConfigured(env_name)
    return root


def _lock_path(env):
    return LOCK_DIR / f"lock_{env}.json"


def _read_lock(env):
    path = _lock_path(env)
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            lock = json.load(f)
    except Exception:
        return None
    # Keep expired locks as durable recovery records. They hold the staging
    # backup reference required to undo a deploy interrupted by a restart.
    try:
        lock["stale"] = datetime.now() >= datetime.fromisoformat(lock["expires_at"])
    except (KeyError, TypeError, ValueError):
        lock["stale"] = True
    return lock


def _write_lock(env, lock):
    LOCK_DIR.mkdir(parents=True, exist_ok=True)
    with open(_lock_path(env), "w", encoding="utf-8") as f:
        json.dump(lock, f, indent=2)


def _clear_lock(env):
    _lock_path(env).unlink(missing_ok=True)


def discard_stale_lock(env, actor):
    """Release an expired recovery lock without touching target files.

    This is deliberately separate from ``cancel``. Cancel restores the
    staging backup and is appropriate immediately after a deploy. Restoring
    a months-old staging backup while clearing an abandoned lock can instead
    overwrite newer releases, so stale recovery records get an explicit,
    metadata-only escape hatch.
    """
    lock = _read_lock(env)
    if not lock:
        raise NoPendingDeploy()
    if not lock.get("stale"):
        raise ValueError("The deployment lock is still active; use Cancel Deploy or Finalize.")
    _clear_lock(env)
    logger.warning(
        "Stale deploy lock for %s discarded by %s without restoring staging backup %s",
        env, actor, lock.get("staging_backup") or "(none)",
    )


def _self_draft_path(env):
    return LOCK_DIR / f"self_promotion_draft_{env}.json"


def _read_self_draft(env):
    try:
        with open(_self_draft_path(env), "r", encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError, TypeError):
        return None


def _write_self_draft(env, draft):
    LOCK_DIR.mkdir(parents=True, exist_ok=True)
    with open(_self_draft_path(env), "w", encoding="utf-8") as file:
        json.dump(draft, file, indent=2)


def _clear_self_draft(env):
    _self_draft_path(env).unlink(missing_ok=True)


def get_lock_status(env):
    lock = _read_lock(env)
    if not lock:
        return None
    result = dict(lock)
    try:
        source_version = result.get("source_version")
        target_root = _require_root(env)
        target_version = load_versions(env, root=target_root)["platform_version"]
        options = promotion_version_options(source_version, env, target_version)
        result["suggested_versions"] = options
        result["suggested_version"] = options["promoted"]
    except (EnvironmentNotConfigured, KeyError, TypeError, ValueError):
        pass
    return result


DATA_HISTORY_DIRS = {
    "data", "history", "output", "outputs", "logs", "cache", "caches",
    "uploads", "downloads", "backups", "archive", "archives",
}
DATA_HISTORY_EXTS = {
    ".xlsx", ".xls", ".xlsm", ".csv", ".tsv", ".db", ".sqlite",
    ".sqlite3", ".parquet", ".feather", ".zip", ".pdf", ".png",
    ".jpg", ".jpeg", ".gif", ".webp",
}


def is_data_or_history_path(rel_path):
    """Flag generated/operational artifacts without hiding them from review."""
    path = Path(rel_path)
    parts = {part.lower() for part in path.parts[:-1]}
    return bool(parts & DATA_HISTORY_DIRS) or path.suffix.lower() in DATA_HISTORY_EXTS


def _snapshot_scan(backup_ref):
    """Build a scan_tree-compatible map from an immutable release zip."""
    path = Path(backup_ref or "")
    if not path.is_file():
        raise ValueError("The selected release snapshot is no longer available.")
    result = {}
    with zipfile.ZipFile(path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            rel_path = Path(info.filename).as_posix()
            # The module registry and live scans use the on-disk directory
            # spelling. Normalize legacy snapshots that used the lowercase
            # module id to that same canonical path before scope filtering.
            if rel_path.lower().startswith("windchill_automation/"):
                rel_path = "Windchill_automation/" + rel_path.split("/", 1)[1]
            if not is_promotable_code_path(rel_path):
                continue
            raw = zf.read(info)
            if is_text_code_path(rel_path):
                lines = raw.decode("utf-8", errors="replace").splitlines()
                digest = (masked_sha256(rel_path, lines)
                          if has_env_specific_rule(rel_path)
                          else _text_content_sha256(lines))
            else:
                digest = hashlib.sha256(raw).hexdigest()
            result[rel_path] = {
                "size": info.file_size,
                "mtime": datetime(*info.date_time).timestamp(),
                "sha256": digest,
            }
    return result


def list_release_baselines(source_env):
    """List source releases, including legacy entries without snapshots."""
    _require_root(source_env)
    manifest = load_versions(source_env)
    return [
        {"version": entry.get("version"),
         "released_at": entry.get("released_at"),
         "notes": entry.get("notes", ""),
         "snapshot_available": Path(entry.get("backup_ref") or "").is_file()}
        for entry in reversed(manifest.get("history", []))
        if entry.get("action") == "release"
        and entry.get("version")
        and entry.get("released_at")
    ]


def _baseline_entry(source_env, version):
    manifest = load_versions(source_env)
    entry = next((item for item in manifest.get("history", [])
                  if item.get("version") == version and item.get("action") == "release"), None)
    if not entry:
        raise ValueError(f"Release {version} was not found for {source_env}.")
    return entry


def _resolve_release_commit(source_env, version, entry=None):
    """Return recorded lineage, or recover it from an older release commit."""
    entry = entry or _baseline_entry(source_env, version)
    if source_env == "DEVB":
        # DEVB was bootstrapped from a release snapshot, so inherited DEVA
        # SHAs are not members of its independent Git repository. Prefer the
        # local release commit whose subject names this version.
        git_root = _require_root(source_env)
        log = subprocess.run(
            ["git", "log", "--all", "--format=%H%x09%s"], cwd=git_root,
            capture_output=True, text=True, timeout=30,
        )
        suffix = f": v{version}"
        match = next((line for line in log.stdout.splitlines()
                      if "\t" in line and line.split("\t", 1)[1].endswith(suffix)), None)
        if match:
            return match.split("\t", 1)[0]
    if entry.get("source_commit"):
        return entry["source_commit"]
    # TEST/PROD releases retain the version they originated from. Follow that
    # pointer back to DEVA so a TEST -> PROD promotion preserves the exact
    # source commit even when an older target manifest stored an empty value.
    source_release_version = entry.get("source_release_version")
    if source_env != "DEVA" and source_release_version:
        source_entry = _baseline_entry("DEVA", source_release_version)
        return _resolve_release_commit("DEVA", source_release_version, source_entry)
    git_root = _require_root("DEVA")
    log = subprocess.run(
        ["git", "log", "--all", "--format=%H%x09%s"], cwd=git_root,
        capture_output=True, text=True, timeout=30,
    )
    if log.returncode != 0:
        raise ValueError(log.stderr.strip() or "Could not read Git release commits.")
    suffix = f": v{version}"
    match = next((line for line in log.stdout.splitlines()
                  if "\t" in line and line.split("\t", 1)[1].endswith(suffix)), None)
    if not match:
        raise ValueError(f"Release v{version} has no source Git commit lineage.")
    return match.split("\t", 1)[0]


def _resolve_release_prefix(entry, commit=None):
    """Preserve feature/bug-fix intent, including for legacy manifests."""
    prefix = entry.get("source_prefix")
    if prefix in ("feature", "bug-fix"):
        return prefix
    if commit:
        git_root = _require_root("DEVA")
        subject = subprocess.run(
            ["git", "show", "-s", "--format=%s", commit], cwd=git_root,
            capture_output=True, text=True, timeout=15,
        )
        if subject.returncode == 0 and subject.stdout.strip().startswith("feature:"):
            return "feature"
    return "bug-fix"


def _release_branch_name(prefix, version):
    """Build the canonical release branch name from a valid SemVer."""
    if prefix not in ("bug-fix", "feature"):
        raise ValueError("Branch prefix must be 'bug-fix' or 'feature'.")
    if not is_valid_version(version):
        raise ValueError(f"Release version {version!r} is not valid SemVer.")
    # Manifests retain strict SemVer (alpha.3); branches use the established
    # URL-friendly prerelease spelling (alpha-3).
    branch_version = version.replace("-alpha.", "-alpha-")
    branch_version = branch_version.replace("-beta.", "-beta-")
    branch_version = branch_version.replace("-rc.", "-rc-")
    return f"{prefix}/v{branch_version}"


def _current_release_entry(manifest):
    """Return the release entry representing an environment's current state.

    History is append-only, so after a rollback the newest *release* is not
    necessarily the code that is currently installed.  Resolve by the current
    platform version and deliberately ignore rollback records, whose backup is
    the state from immediately before the rollback rather than that version's
    immutable release snapshot.
    """
    current_version = manifest.get("platform_version")
    return next(
        (entry for entry in reversed(manifest.get("history", []))
         if entry.get("action") == "release"
         and entry.get("version") == current_version),
        None,
    )


def _module_versions_at_entry(manifest, target_entry):
    """Rebuild per-module version pointers as they stood at an entry."""
    versions = {}
    for history_entry in manifest.get("history", []):
        for module in history_entry.get("modules_changed", []):
            module_id, version = module.get("module_id"), module.get("version")
            if module_id and version:
                versions[module_id] = version
        if history_entry is target_entry:
            break
    return [
        {"module_id": module_id, "version": version}
        for module_id, version in sorted(versions.items())
    ]


def _target_release_commit(target_env):
    """Return the DEVA commit represented by the target's current state."""
    manifest = load_versions(target_env)
    entry = _current_release_entry(manifest)
    if not entry:
        return None
    commit = entry.get("source_commit")
    if commit:
        return commit
    source_version = entry.get("source_release_version")
    if source_version:
        try:
            source_entry = _baseline_entry("DEVA", source_version)
            return _resolve_release_commit("DEVA", source_version, source_entry)
        except ValueError:
            return None
    # DEVA releases are their own lineage and legacy entries can recover it
    # from the canonical release commit subject.
    if target_env == "DEVA" and entry.get("version"):
        try:
            return _resolve_release_commit("DEVA", entry["version"], entry)
        except ValueError:
            return None
    return None


def _release_commit_diff(source_env, target_env, version):
    """Build target differences from a finalized release's complete state."""
    source_root = _require_root(source_env)
    target_root = _require_root(target_env)
    entry = _baseline_entry(source_env, version)
    git_root = source_root if source_env == "DEVB" else _require_root("DEVA")
    commit = _resolve_release_commit(source_env, version, entry)
    def snapshot_diff():
        snapshot_ref = entry.get("backup_ref")
        if not snapshot_ref or not Path(snapshot_ref).is_file():
            return None
        rows = diff_scans(_snapshot_scan(snapshot_ref), scan_environment_code(target_root))
        for row in rows:
            row["is_data_or_history"] = is_data_or_history_path(row["path"])
        return rows

    if source_env == "DEVB":
        # A versioned promotion must compare the same immutable state that
        # deploy() copies below. Comparing DEVB's live tree here meant files
        # changed after Finalize were selected from the live tree, copied from
        # the older release snapshot, then reported as unexpectedly different
        # by the post-deploy completeness check.
        rows = snapshot_diff()
        if rows is None:
            rows = diff_scans(scan_environment_code(source_root), scan_environment_code(target_root))
            for row in rows:
                row["is_data_or_history"] = is_data_or_history_path(row["path"])
        prefix = _resolve_release_prefix(entry, commit)
        return rows, commit, entry, prefix
    base_commit = _target_release_commit(target_env)
    # TEST can contain a release promoted from DEVB. DEVA and DEVB are
    # independent repositories, so neither repository necessarily contains
    # both the TEST source commit and PROD's current source commit. The
    # finalized snapshot is the content source of truth across that boundary.
    if entry.get("source_environment") == "DEVB":
        rows = snapshot_diff()
        if rows is not None:
            return rows, commit, entry, _resolve_release_prefix(entry, commit)
    diff_args = (["git", "diff", "--name-status", f"{base_commit}..{commit}"]
                 if base_commit else
                 ["git", "diff-tree", "--root", "--no-commit-id", "--name-status", "-r", commit])
    changed = subprocess.run(
        diff_args,
        cwd=git_root, capture_output=True, text=True, timeout=30,
    )
    if changed.returncode != 0:
        rows = snapshot_diff()
        if rows is not None:
            logger.warning(
                "Git lineage diff failed for %s v%s -> %s; using immutable snapshot: %s",
                source_env, version, target_env, changed.stderr.strip(),
            )
            return rows, commit, entry, _resolve_release_prefix(entry, commit)
        raise ValueError(changed.stderr.strip() or "Could not read the release commit files.")
    target_scan = scan_environment_code(target_root)
    try:
        mtime = datetime.fromisoformat(entry.get("released_at", "")).timestamp()
    except (TypeError, ValueError):
        mtime = 0
    rows = []
    for line in changed.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        git_status, paths = parts[0], parts[1:]
        candidates = []
        if git_status.startswith("R") and len(paths) == 2:
            candidates = [(paths[0], "D"), (paths[1], "A")]
        else:
            candidates = [(paths[-1], git_status[0])]
        for path, status in candidates:
            path = Path(path).as_posix()
            if not is_promotable_code_path(path):
                continue
            target_meta = target_scan.get(path)
            if status == "D":
                if target_meta:
                    rows.append({"path": path, "status": "removed",
                                 "source_meta": None, "target_meta": target_meta})
                continue
            blob = subprocess.run(
                ["git", "show", f"{commit}:{path}"], cwd=git_root,
                capture_output=True, timeout=30,
            )
            if blob.returncode != 0:
                raise ValueError(f"Could not read {path} from release commit {commit[:7]}.")
            if is_text_code_path(path):
                lines = blob.stdout.decode("utf-8", errors="replace").splitlines()
                digest = (masked_sha256(path, lines) if has_env_specific_rule(path)
                          else _text_content_sha256(lines))
            else:
                digest = hashlib.sha256(blob.stdout).hexdigest()
            source_meta = {"size": len(blob.stdout), "mtime": mtime, "sha256": digest}
            if not target_meta or source_meta["sha256"] != target_meta.get("sha256"):
                rows.append({"path": path, "status": "added" if not target_meta else "modified",
                             "source_meta": source_meta, "target_meta": target_meta})
    for row in rows:
        row["is_data_or_history"] = is_data_or_history_path(row["path"])
    subject_result = subprocess.run(
        ["git", "show", "-s", "--format=%s", commit], cwd=git_root,
        capture_output=True, text=True, timeout=15,
    )
    subject = subject_result.stdout.strip()
    prefix = "feature" if subject.startswith("feature:") else "bug-fix"
    return rows, commit, entry, prefix


def _changes_since_entry(source_scan, entry):
    """Return (changed paths, mode) for a release-history baseline."""
    snapshot_available = Path(entry.get("backup_ref") or "").is_file()
    if snapshot_available:
        baseline_scan = _snapshot_scan(entry.get("backup_ref"))
        return {row["path"] for row in diff_scans(source_scan, baseline_scan)}, "snapshot"
    try:
        released_at = datetime.fromisoformat(entry["released_at"]).timestamp()
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(
            f"Release {entry.get('version')} has neither a snapshot nor a valid release time."
        ) from exc
    return {
        path for path, meta in source_scan.items() if meta.get("mtime", 0) > released_at
    }, "timestamp"


def diff(source_env, target_env, module_ids=None, baseline_version=None, release_version=None):
    source_root = _require_root(source_env)
    target_root = _require_root(target_env)

    if release_version:
        rows, commit, entry, prefix = _release_commit_diff(source_env, target_env, release_version)
        if module_ids:
            wanted = set(module_ids)
            rows = [row for row in rows if path_module_id(row["path"]) in wanted]
        return {
            "source_env": source_env, "target_env": target_env, "rows": rows,
            "summary": {status: sum(1 for row in rows if row["status"] == status)
                        for status in ("added", "removed", "modified")},
            "module_ids": MODULE_IDS, "baseline": None, "baseline_excluded_paths": [],
            "source_release": {"version": release_version, "commit": commit,
                               "short_commit": commit[:7], "released_at": entry.get("released_at"),
                               "prefix": prefix},
        }

    source_scan = scan_environment_code(source_root, module_ids)
    target_scan = scan_environment_code(target_root, module_ids)
    rows = diff_scans(source_scan, target_scan)
    baseline_excluded_paths = []
    baseline = None
    if baseline_version:
        entry = _baseline_entry(source_env, baseline_version)
        changed_since, baseline_mode = _changes_since_entry(source_scan, entry)
        baseline_excluded_paths = sorted(
            row["path"] for row in rows if row["path"] not in changed_since
        )
        rows = [row for row in rows if row["path"] in changed_since]
        baseline = {"version": entry.get("version"),
                    "released_at": entry.get("released_at"),
                    "mode": baseline_mode}

    for row in rows:
        row["is_data_or_history"] = is_data_or_history_path(row["path"])
    return {
        "source_env": source_env,
        "target_env": target_env,
        "rows": rows,
        "summary": {
            "added": sum(1 for r in rows if r["status"] == "added"),
            "removed": sum(1 for r in rows if r["status"] == "removed"),
            "modified": sum(1 for r in rows if r["status"] == "modified"),
        },
        "module_ids": MODULE_IDS,
        "baseline": baseline,
        "baseline_excluded_paths": baseline_excluded_paths,
    }


def self_diff(env_name="DEVA", baseline_version=None, full_scan=False):
    """Compare an environment's current code with its latest own release."""
    root = _require_root(env_name)
    manifest = load_versions(env_name)
    releases = [entry for entry in manifest.get("history", [])
                if entry.get("action") == "release"]
    if not releases:
        raise ValueError(f"{env_name} has no previous release to compare against.")
    entry = (_baseline_entry(env_name, baseline_version) if baseline_version
             else _current_release_entry(manifest))
    if not entry:
        raise ValueError(f"{env_name} current version has no release baseline.")
    current_scan = scan_environment_code(root)
    changed_paths, mode = _changes_since_entry(current_scan, entry)

    if mode == "snapshot":
        baseline_scan = _snapshot_scan(entry.get("backup_ref"))
        rows = [row for row in diff_scans(current_scan, baseline_scan)
                if row["path"] in changed_paths]
    else:
        rows = [{
            "path": path,
            "status": "modified",
            "source_meta": current_scan[path],
            "target_meta": None,
        } for path in sorted(changed_paths)]

    previous_exclusions = set(entry.get("excluded_paths") or [])
    ignored_previous_exclusions = 0
    if not full_scan:
        before = len(rows)
        try:
            released_at = datetime.fromisoformat(entry.get("released_at") or "").timestamp()
        except (TypeError, ValueError):
            released_at = None

        def was_previously_skipped(row):
            if row["path"] in previous_exclusions:
                return True
            # Older releases did not persist excluded_paths. A file absent from
            # the committed snapshot but already present before the release was
            # necessarily skipped in that release, not newly added afterwards.
            source_mtime = (row.get("source_meta") or {}).get("mtime")
            return (row.get("status") == "added" and released_at is not None
                    and source_mtime is not None and source_mtime <= released_at)

        rows = [row for row in rows if not was_previously_skipped(row)]
        ignored_previous_exclusions = before - len(rows)

    for row in rows:
        row["is_data_or_history"] = is_data_or_history_path(row["path"])
    try:
        uncommitted_paths = sorted(_git_uncommitted_paths(root) & {row["path"] for row in rows})
    except ValueError:
        uncommitted_paths = []
    draft = _read_self_draft(env_name)
    if draft:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, timeout=15,
        )
        if head.returncode != 0 or head.stdout.strip() != draft.get("head"):
            draft = None
    parsed = parse_semver(manifest.get("platform_version")) or {
        "major": 0, "minor": 0, "patch": 0, "stage": None,
        "stage_number": None,
    }
    core = f'{parsed["major"]}.{parsed["minor"]}.{parsed["patch"]}'
    continue_number = (parsed["stage_number"] or 0) + 1 if parsed["stage"] == "alpha" else 1
    return {
        "environment": env_name,
        "current_version": manifest.get("platform_version"),
        "baseline": {"version": entry.get("version"),
                     "released_at": entry.get("released_at"), "mode": mode},
        "full_scan": bool(full_scan),
        "ignored_previous_exclusions": ignored_previous_exclusions,
        "rows": rows,
        "uncommitted_paths": uncommitted_paths,
        "resume_draft": draft,
        "suggested_versions": {
            "continue": f"{core}-alpha.{continue_number}",
            "bug-fix": f'{parsed["major"]}.{parsed["minor"]}.{parsed["patch"] + 1}-alpha.1',
            "feature": f'{parsed["major"]}.{parsed["minor"] + 1}.0-alpha.1',
        },
    }


def suggested_promotion_version(source_version, target_env, target_version):
    """Keep the source numeric release line and apply the target's channel."""
    source = parse_semver(source_version)
    target = parse_semver(target_version)
    if not source:
        raise ValueError(f"Source version {source_version!r} is not valid SemVer.")
    core_tuple = (source["major"], source["minor"], source["patch"])
    core = ".".join(str(part) for part in core_tuple)
    stage = {"DEVA": "alpha", "DEVB": "alpha", "TEST": "beta", "PROD": None}.get(target_env)
    if target_env not in ("DEVA", "DEVB", "TEST", "PROD"):
        raise ValueError(f"No release channel is configured for {target_env}.")
    if stage is None:
        return core
    number = 1
    if target:
        target_core = (target["major"], target["minor"], target["patch"])
        if target_core == core_tuple and target["stage"] == stage:
            number = (target["stage_number"] or 0) + 1
    return f"{core}-{stage}.{number}"


def promotion_version_options(source_version, target_env, target_version):
    """Suggested target versions for same-line, feature, and bug-fix intents."""
    parsed = parse_semver(source_version)
    if not parsed:
        raise ValueError(f"Source version {source_version!r} is not valid SemVer.")
    stage = {"DEVA": "alpha", "DEVB": "alpha", "TEST": "beta", "PROD": None}.get(target_env)
    if target_env not in ("DEVA", "DEVB", "TEST", "PROD"):
        raise ValueError(f"No release channel is configured for {target_env}.")

    def candidate(major, minor, patch):
        core = f"{major}.{minor}.{patch}"
        return core if stage is None else f"{core}-{stage}.1"

    return {
        "promoted": suggested_promotion_version(source_version, target_env, target_version),
        "feature": candidate(parsed["major"], parsed["minor"] + 1, 0),
        "bugfix": candidate(parsed["major"], parsed["minor"], parsed["patch"] + 1),
    }


def finalize_self_promotion(env_name, selected_paths, excluded_paths, version_mode,
                            notes, actor, manual_signoff, baseline_version=None,
                            full_scan=False):
    """Snapshot and version already-running DEVA code without copying files."""
    if env_name not in SELF_PROMOTION_ENVS:
        raise ValueError("Self promotion is supported only for alpha development environments.")
    if version_mode not in ("continue", "bug-fix", "feature"):
        raise ValueError("version_mode must be 'continue', 'bug-fix', or 'feature'.")
    if not manual_signoff:
        raise ValueError("Manual functionality sign-off is required.")

    current = self_diff(env_name, baseline_version=baseline_version, full_scan=full_scan)
    current_paths = {row["path"] for row in current["rows"]}
    selected = set(selected_paths or [])
    excluded = set(excluded_paths or [])
    if selected & excluded:
        raise ValueError("Paths cannot be both selected and excluded.")
    if selected | excluded != current_paths:
        raise ValueError("The self-promotion plan is stale or incomplete; compare again.")
    if not selected:
        raise ValueError("Select at least one committed code change to release.")

    root = _require_root(env_name)
    uncommitted = _git_uncommitted_paths(root)
    selected_uncommitted = sorted(selected & uncommitted)
    if selected_uncommitted:
        raise ValueError(
            "Commit the selected files before self promotion. Uncommitted: "
            + ", ".join(selected_uncommitted)
        )
    existing = sorted(path for path in selected if (root / path).is_file())
    validation = validate_mod.validate_files(root, existing)
    if not validation.get("ok"):
        raise ValueError("Selected files failed static validation.")

    current_version = current["current_version"]
    new_version = current["suggested_versions"][version_mode]
    backup_ref = backup_manager.backup_git_snapshot(root, env_name, new_version)
    modules_changed = [
        {"module_id": module_id, "version": new_version}
        for module_id in sorted({path_module_id(path) for path in selected})
    ]
    entry = append_history(
        env_name, version=new_version, modules_changed=modules_changed,
        notes=notes or "", released_by=actor, backup_ref=backup_ref,
        action="release", previous_version=current_version, root=root,
    )
    manifest = load_versions(env_name, root=root)
    if manifest.get("history"):
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root,
            capture_output=True, text=True, timeout=15,
        )
        if head.returncode != 0 or not head.stdout.strip():
            raise ValueError(head.stderr.strip() or "Could not record the release Git commit.")
        source_commit = head.stdout.strip()
        draft = _read_self_draft(env_name) or {}
        source_prefix = draft.get("prefix")
        if source_prefix not in ("feature", "bug-fix"):
            source_prefix = "feature" if version_mode == "feature" else "bug-fix"
        manifest["history"][-1].update({
            "excluded_paths": sorted(excluded),
            "source_commit": source_commit,
            "source_prefix": source_prefix,
            "source_environment": env_name,
            "deployed_paths": sorted(selected),
            "deployed_at": datetime.now().isoformat(timespec="seconds"),
            "deployed_by": actor,
        })
        save_versions(env_name, manifest, root=root)
        entry["excluded_paths"] = sorted(excluded)
        entry["source_commit"] = source_commit
        entry["source_prefix"] = source_prefix
    save_versions(env_name, load_versions(env_name, root=root))
    _clear_self_draft(env_name)
    logger.info(f"Self promotion {current_version} -> {new_version} on {env_name} by {actor}")
    return {**entry, "version_mode": version_mode, "selected_paths": sorted(selected),
            "excluded_paths": sorted(excluded), "validation": validation}


def _git_uncommitted_paths(root):
    result = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"], cwd=root,
        capture_output=True, text=True, timeout=120,
    )
    if result.returncode != 0:
        raise ValueError(result.stderr.strip() or "Git status failed.")
    paths = set()
    for line in result.stdout.splitlines():
        raw = line[3:].strip()
        if " -> " in raw:
            raw = raw.split(" -> ", 1)[1]
        if raw:
            paths.add(Path(raw.strip('"')).as_posix())
    return paths


def git_publish_status(env_name="DEVA"):
    root = _require_root(env_name)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, timeout=15,
    )
    if head.returncode != 0:
        raise ValueError(f"{env_name} is not a readable Git repository.")
    uncommitted = _git_uncommitted_paths(root)
    remote = subprocess.run(
        ["git", "remote", "get-url", "origin"], cwd=root, capture_output=True, text=True, timeout=15,
    )
    manifest = load_versions(env_name)
    return {
        "head": head.stdout.strip(),
        "short_head": head.stdout.strip()[:7],
        "uncommitted_count": len(uncommitted),
        "remote": remote.stdout.strip() if remote.returncode == 0 else "",
        "version": manifest.get("platform_version"),
    }


def commit_self_promotion(env_name, selected_paths, version_mode, prefix,
                          version, confirm_message, notes="", baseline_version=None,
                          full_scan=False):
    """Commit only selected self-promotion paths, leaving other work untouched."""
    if env_name not in SELF_PROMOTION_ENVS:
        raise ValueError("Self-promotion commits are supported only for alpha development environments.")
    if prefix not in ("bug-fix", "feature"):
        raise ValueError("Commit prefix must be 'bug-fix' or 'feature'.")
    current = self_diff(env_name, baseline_version=baseline_version, full_scan=full_scan)
    expected_version = current["suggested_versions"].get(version_mode)
    if not expected_version or version != expected_version:
        raise ValueError(f"The proposed release version changed; reload {env_name} changes.")
    message = f"{prefix}: v{version}"
    if confirm_message != message:
        raise ValueError("Commit confirmation did not match.")

    known = {row["path"] for row in current["rows"]}
    selected = set(selected_paths or [])
    unknown = sorted(selected - known)
    if unknown:
        raise ValueError("Selected paths are stale or out of scope: " + ", ".join(unknown))
    root = _require_root(env_name)
    uncommitted = _git_uncommitted_paths(root)
    to_commit = sorted(selected & uncommitted)
    if not to_commit:
        raise ValueError("The selected files are already committed; continue to Finalize.")

    staged = subprocess.run(
        ["git", "add", "-A", "--", *to_commit], cwd=root,
        capture_output=True, text=True, timeout=300,
    )
    if staged.returncode != 0:
        raise ValueError(staged.stderr.strip() or "Could not stage the selected files.")
    committed = subprocess.run(
        ["git", "commit", "--only", "-m", message, "--", *to_commit], cwd=root,
        capture_output=True, text=True, timeout=300,
    )
    if committed.returncode != 0:
        raise ValueError(committed.stderr.strip() or "Could not commit the selected files.")
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, timeout=15,
    )
    draft = {
        "head": head.stdout.strip(), "short_head": head.stdout.strip()[:7],
        "paths": sorted(selected), "version_mode": version_mode,
        "prefix": prefix, "version": version, "message": message,
        "notes": notes or "", "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    _write_self_draft(env_name, draft)
    logger.info(f"Committed {len(to_commit)} selected path(s) for {message}")
    return {**draft, "committed_paths": to_commit}


def publish_release_branch(env_name, prefix, version, confirm_branch):
    """Create and push a release branch from committed HEAD only."""
    if env_name not in SELF_PROMOTION_ENVS:
        raise ValueError("Git publishing is supported only for alpha development environments.")
    manifest = load_versions(env_name)
    if version != manifest.get("platform_version"):
        raise ValueError(f"The requested version is not {env_name}'s current finalized release.")
    branch = _release_branch_name(prefix, version)
    if confirm_branch != branch:
        raise ValueError("Branch confirmation did not match.")
    root = _require_root(env_name)
    status = git_publish_status(env_name)

    check = subprocess.run(
        ["git", "check-ref-format", "--branch", branch], cwd=root,
        capture_output=True, text=True, timeout=15,
    )
    if check.returncode != 0:
        raise ValueError("The generated release branch name is invalid.")
    existing = subprocess.run(
        ["git", "rev-parse", "--verify", f"refs/heads/{branch}"], cwd=root,
        capture_output=True, text=True, timeout=15,
    )
    if existing.returncode == 0 and existing.stdout.strip() != status["head"]:
        raise ValueError(f"Local branch {branch} already points to a different commit.")
    if existing.returncode != 0:
        created = subprocess.run(
            ["git", "branch", branch, status["head"]], cwd=root,
            capture_output=True, text=True, timeout=15,
        )
        if created.returncode != 0:
            raise ValueError(created.stderr.strip() or "Could not create the release branch.")
    remote_ref = f"refs/heads/{branch}"
    push_error = ""
    try:
        pushed = subprocess.run(
            ["git", "push", "-u", "origin", branch], cwd=root,
            capture_output=True, text=True, timeout=120,
        )
        push_error = pushed.stderr.strip() if pushed.returncode != 0 else ""
    except subprocess.TimeoutExpired:
        # The remote may accept the branch before a slow hook/connection ends.
        push_error = "Git push timed out."

    reconciled = False
    if push_error:
        try:
            remote = subprocess.run(
                ["git", "ls-remote", "--heads", "origin", remote_ref], cwd=root,
                capture_output=True, text=True, timeout=60,
            )
            remote_head = remote.stdout.split()[0] if remote.returncode == 0 and remote.stdout.strip() else ""
        except subprocess.TimeoutExpired:
            remote_head = ""
        if remote_head != status["head"]:
            raise ValueError(push_error)
        reconciled = True
    logger.info(f"Published {branch} at {status['head']} ({status['uncommitted_count']} uncommitted excluded)")
    return {**status, "branch": branch, "pushed": True, "reconciled": reconciled}


def publish_promoted_release_branch(env_name, prefix, version):
    """Push a target-version branch to the target environment's repository.

    The promoted branch intentionally points to the original DEVA release
    commit, but its destination remote belongs to the finalized target. Pushing from
    the DEVA object database avoids checking out or modifying the target
    environment's working tree, which may contain live operational data.
    """
    if env_name not in ("DEVA", "TEST", "PROD"):
        raise ValueError("Promoted release publishing requires a release environment.")
    manifest = load_versions(env_name)
    entry = next((item for item in reversed(manifest.get("history", []))
                  if item.get("action") == "release" and item.get("version") == version), None)
    if not entry:
        raise ValueError(f"Release v{version} was not found on {env_name}.")
    commit = entry.get("source_commit")
    if not commit and entry.get("source_release_version"):
        source_entry = _baseline_entry("DEVA", entry["source_release_version"])
        commit = _resolve_release_commit("DEVA", entry["source_release_version"], source_entry)
    if not commit:
        raise ValueError(f"Release v{version} has no source Git commit lineage.")
    prefix = prefix if prefix in ("feature", "bug-fix") else _resolve_release_prefix(entry, commit)
    return _push_promoted_release_branch(
        env_name, prefix, version, commit,
        source_env=entry.get("source_environment") or "DEVA",
    )


def _push_promoted_release_branch(env_name, prefix, version, commit, source_env="DEVA"):
    """Push a known DEVA commit to a target release branch.

    Kept separate from manifest lookup so finalize can make publication a
    required step before it records the release and releases the target lock.
    """
    branch = _release_branch_name(prefix, version)
    source_root = _require_root(source_env)
    target_root = _require_root(env_name)
    check = subprocess.run(["git", "check-ref-format", "--branch", branch], cwd=source_root,
                           capture_output=True, text=True, timeout=15)
    if check.returncode != 0:
        raise ValueError("The generated release branch name is invalid.")

    commit_check = subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"],
                                  cwd=source_root, capture_output=True, text=True, timeout=15)
    if commit_check.returncode != 0:
        raise ValueError(f"Source commit {commit[:7]} is not available in the DEVA repository.")
    remote = subprocess.run(["git", "remote", "get-url", "origin"], cwd=target_root,
                            capture_output=True, text=True, timeout=15)
    remote_url = remote.stdout.strip()
    if remote.returncode != 0 or not remote_url:
        raise ValueError(f"{env_name} has no Git origin configured.")
    remote_ref = f"refs/heads/{branch}"
    existing = subprocess.run(["git", "ls-remote", "--heads", remote_url, remote_ref],
                              cwd=source_root, capture_output=True, text=True, timeout=60)
    if existing.returncode != 0:
        raise ValueError(existing.stderr.strip() or f"Could not inspect {env_name}'s Git origin.")
    if existing.stdout.strip():
        existing_commit = existing.stdout.split()[0]
        if existing_commit != commit:
            raise ValueError(f"Remote branch {branch} already points to a different commit.")
        return {"branch": branch, "commit": commit, "short_commit": commit[:7],
                "remote": remote_url, "environment": env_name, "pushed": True,
                "already_exists": True, "remote_validated": True}
    # The first cross-repository promotion may need to transfer DEVA history
    # and LFS objects to the target origin, so allow enough time for that
    # one-off upload rather than reporting a false timeout after two minutes.
    push_error = ""
    try:
        pushed = subprocess.run(["git", "push", remote_url, f"{commit}:{remote_ref}"], cwd=source_root,
                                capture_output=True, text=True, timeout=900)
        push_error = pushed.stderr.strip() if pushed.returncode != 0 else ""
    except subprocess.TimeoutExpired:
        push_error = "Git push timed out."

    # Git can create the remote ref before a connection timeout or a failing
    # post-receive hook is reported locally. The remote SHA is the authority.
    try:
        validated = subprocess.run(["git", "ls-remote", "--heads", remote_url, remote_ref],
                                   cwd=source_root, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"Push completed but online validation of {branch} timed out.") from exc
    if validated.returncode != 0:
        raise ValueError(validated.stderr.strip() or
                         f"Push completed but the {env_name} branch could not be validated online.")
    remote_commit = validated.stdout.split()[0] if validated.stdout.strip() else ""
    if remote_commit != commit:
        if remote_commit:
            raise ValueError(f"Online validation failed: {branch} points to {remote_commit[:7]}, expected {commit[:7]}.")
        raise ValueError(push_error or f"Online validation failed: {branch} was not found on {env_name} origin.")
    logger.info(f"Published {branch} at {commit[:7]} to {env_name} origin")
    return {"branch": branch, "commit": commit, "short_commit": commit[:7],
            "remote": remote_url, "environment": env_name, "pushed": True,
            "already_exists": False, "remote_validated": True,
            "reconciled": bool(push_error)}


def diff_workbook(source_env, target_env, module_ids=None, baseline_version=None,
                  release_version=None):
    """Same comparison as diff(), packaged as a downloadable .xlsx (see
    common/utils/diff_xlsx.py)."""
    result = diff(source_env, target_env, module_ids, baseline_version, release_version)
    return build_diff_workbook(
        result["rows"], source_env, target_env, sheet_title="Code Diff",
        source_release=result.get("source_release"),
    )


def diff_detailed_workbook(source_env, target_env, module_ids=None, baseline_version=None,
                           release_version=None):
    """Same comparison as diff(), but packaged as a .xlsx with the actual
    line-level content diff for every MODIFIED file (added/removed files
    have nothing to line-diff — see common/utils/diff_xlsx.py)."""
    result = diff(source_env, target_env, module_ids, baseline_version, release_version)
    modified_paths = [r["path"] for r in result["rows"] if r["status"] == "modified"]
    file_diffs = {p: file_content_diff(source_env, target_env, p) for p in modified_paths}
    return build_detailed_diff_workbook(
        result["rows"], source_env, target_env, file_diffs,
        source_release=result.get("source_release"),
    )


def file_content_diff(source_env, target_env, rel_path):
    """Per-file line diff for the Promote tab's expandable row view. Returns
    {"available": bool, "old_rows"?, "new_rows"?, "reason"?}."""
    from release_manager.module.scope import MODULE_IDS as _MID, ADMIN_CONSOLE_EXCLUDE_PATHS as _EXCL, ROOT_FILES as _ROOT
    top = rel_path.split("/")[0]
    if (top not in _MID and rel_path not in _ROOT) or rel_path in _EXCL:
        return {"available": False, "reason": "path not in scope"}

    source_root = _require_root(source_env)
    target_root = _require_root(target_env)
    source_file = source_root / rel_path
    target_file = target_root / rel_path

    old_lines = read_text_lines(target_file) if target_file.is_file() else []
    new_lines = read_text_lines(source_file) if source_file.is_file() else []
    if old_lines is None or new_lines is None:
        return {"available": False, "reason": "binary or too large for inline diff"}

    old_rows, new_rows = build_diff_rows(old_lines, new_lines)
    _demote_env_specific_rows(rel_path, old_lines, new_lines, old_rows, new_rows)
    return {"available": True, "old_rows": old_rows, "new_rows": new_rows}


def _demote_env_specific_rows(rel_path, old_lines, new_lines, old_rows, new_rows):
    """Recolors any diff row pair that's ONLY different because of an
    environment-specific value (see common/utils/env_ignore.py — this now
    covers whole multi-line constructs like the module docstring or an
    app.run(...) call, not just single-line patterns) from
    added/removed/updated to "env-specific" — this view is what an admin
    reviews before deploying, and a plain "updated" would misleadingly
    suggest the target's line is about to be overwritten when
    merge_preserving_env_lines (used by the actual deploy/rollback copy)
    guarantees it won't be.

    build_diff_rows() pads each side with "blank" rows so old_rows/new_rows
    stay aligned — this walks both in lockstep, advancing a pointer into
    old_lines/new_lines only on non-blank rows, to map each row back to the
    original line index that ignorable_line_indices() classified."""
    if not has_env_specific_rule(rel_path):
        return
    old_ignorable = ignorable_line_indices(rel_path, old_lines)
    new_ignorable = ignorable_line_indices(rel_path, new_lines)

    old_idx = new_idx = 0
    for old_row, new_row in zip(old_rows, new_rows):
        old_has_text = old_row["css"] != "blank"
        new_has_text = new_row["css"] != "blank"
        old_is_env = (old_idx in old_ignorable) if old_has_text else True
        new_is_env = (new_idx in new_ignorable) if new_has_text else True
        if old_has_text:
            old_idx += 1
        if new_has_text:
            new_idx += 1

        if old_row["css"] == "normal" and new_row["css"] == "normal":
            continue
        if (old_has_text or new_has_text) and old_is_env and new_is_env:
            old_row["css"] = "env-specific"
            new_row["css"] = "env-specific"


def _copy_preserving_env_lines(source_root, target_root, rel_paths, scope_dirnames):
    """Same contract as safe_copy.copy_selected, but for files with an
    environment-specific-line rule (see common/utils/env_ignore.py):
    instead of a raw byte copy, writes source's content with the target's
    own value kept for any line the rule flags (port/host binding, ENV
    flag, ...) — a plain copy would otherwise carry the SOURCE environment's
    port/identity onto the target the moment the file also has a real,
    promotable change elsewhere in it."""
    copied, skipped = [], []
    for rel in rel_paths:
        src = resolve_safe(Path(source_root), rel, scope_dirnames)
        dest = resolve_safe(Path(target_root), rel, scope_dirnames)
        if src is None or dest is None or not src.is_file():
            skipped.append({"path": rel, "reason": "invalid or out-of-scope path"})
            continue

        source_lines = read_text_lines(src)
        target_lines = read_text_lines(dest) if dest.is_file() else []
        if source_lines is None:
            skipped.append({"path": rel, "reason": "binary/too large — cannot merge env-specific lines"})
            continue

        merged = merge_preserving_env_lines(rel, source_lines, target_lines or [])
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text("\n".join(merged) + "\n", encoding="utf-8")
            copied.append(rel)
        except OSError as exc:
            skipped.append({"path": rel, "reason": f"copy failed: {exc}"})

    return {"copied": copied, "skipped": skipped}


def _venv_python(root):
    """<root>/venv/Scripts/python.exe — the Windows venv layout every
    environment on this machine uses (mirrors vce_ops_platform/process_utils.py's
    venv_python() — a separate, unrelated admin-tool codebase, not importable
    from here, so this is a small reimplementation of the same convention)."""
    return Path(root) / "venv" / "Scripts" / "python.exe"


def _run_requirements_install(source_root, target_root, steps):
    """Installs source's requirements.txt into target's own venv before any
    files are copied, so a module that starts importing a newly-added
    package (see env_data_sync/anthropic-style incidents) doesn't get
    copied onto a target that can't import it yet."""
    python_exe = _venv_python(target_root)
    if not python_exe.is_file():
        raise FileNotFoundError(f"Target environment has no venv — expected {python_exe}")

    if steps is not None:
        steps.append("Installing requirements…")
    result = subprocess.run(
        [str(python_exe), "-m", "pip", "install", "-r", str(Path(source_root) / "requirements.txt")],
        capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if result.returncode != 0:
        tail = (result.stderr or result.stdout or "").strip()[-2000:]
        raise RuntimeError(f"pip install failed:\n{tail}")
    if steps is not None:
        steps.append("Requirements installed.")


_DEVA_V2_SENTINELS = (
    "v2/app.py",
    "v2/command_center/routes.py",
    "v2/investigation_center/investigation_center_routes.py",
    "v2/windchill_automation/windchill_automation_routes.py",
    "v2/operations_workspace/workspace_routes.py",
)
_DEVA_V2_SHARED_HOOKS = {
    "app.py",
    "common/access_control.py",
    "common/home_tiles.py",
    "common/logger.py",
    "common/module_capabilities.py",
    "common/utils/dependency_analyzer.py",
    "command_center/command_center_routes.py",
    "command_center/templates/command_center.html",
    "command_center/statics/command_center_experience_switch.css",
    "command_center/statics/command_center_experience_switch.js",
}


def _deva_v2_overlay_conflicts(source_env, target_env, source_root, target_root, selected):
    """Protect DEVA's forward-only V2 integration during a DEVB overlay."""
    if source_env.upper() != "DEVB" or target_env.upper() != "DEVA":
        return []
    target_has_v2 = all((Path(target_root) / path).is_file() for path in _DEVA_V2_SENTINELS)
    source_has_v2 = all((Path(source_root) / path).is_file() for path in _DEVA_V2_SENTINELS)
    if not target_has_v2 or source_has_v2:
        return []
    return sorted(path for path in selected if path in _DEVA_V2_SHARED_HOOKS)


def deploy(source_env, target_env, selected_paths, actor, steps=None, excluded_paths=None,
           release_version=None):
    """Backs up the target's current copies of the selected files (staging,
    cancel-safety only), copies the selection over, runs static validation,
    and leaves the environment locked pending Finalize or Cancel.

    `steps`, when given a list, gets human-readable progress appended to it
    as each stage runs — used by the background-job path (see
    release_manager_routes.py) when requirements.txt is part of the
    selection, since installing it can take a while."""
    existing_lock = _read_lock(target_env)
    if existing_lock:
        if existing_lock["holder"] != actor:
            raise LockHeld(existing_lock["holder"], existing_lock["expires_at"])
        raise ValueError(
            f"A pending deployment to {target_env} already exists. Resume it in "
            "Release Wizard or Cancel it before starting another deployment."
        )

    source_root = _require_root(source_env)
    target_root = _require_root(target_env)

    # Re-validate against a fresh diff — never trust the client's selection.
    current = diff(source_env, target_env, release_version=release_version)
    current_by_path = {r["path"]: r for r in current["rows"]}
    selected = set(selected_paths)
    excluded = set(excluded_paths or [])
    unknown = sorted((selected | excluded) - set(current_by_path))
    overlap = sorted(selected & excluded)
    unaccounted = sorted(set(current_by_path) - selected - excluded)
    if unknown:
        raise ValueError(f"Promotion plan contains stale or out-of-scope paths: {', '.join(unknown)}")
    if overlap:
        raise ValueError(f"Paths cannot be both selected and excluded: {', '.join(overlap)}")
    if unaccounted:
        raise ValueError("Every detected change must be selected or explicitly excluded. "
                         f"Unaccounted paths: {', '.join(unaccounted)}")
    protected_conflicts = _deva_v2_overlay_conflicts(
        source_env, target_env, source_root, target_root, selected
    )
    if protected_conflicts:
        raise ValueError(
            "DEVB is the PROD maintenance replica and does not contain DEVA's complete "
            "Ops Platform V2 boundary. Exclude these shared V2 integration hooks, then "
            "manually port any applicable maintenance change into their DEVA versions: "
            + ", ".join(protected_conflicts)
        )
    to_copy = sorted(p for p in selected if current_by_path[p]["status"] in ("added", "modified"))
    to_remove = sorted(p for p in selected if current_by_path[p]["status"] == "removed")

    copy_source_root = source_root
    release_temp = None
    if release_version:
        release_entry = _baseline_entry(source_env, release_version)
        snapshot_ref = release_entry.get("backup_ref")
        release_temp = tempfile.TemporaryDirectory(prefix="release_manager_commit_")
        copy_source_root = Path(release_temp.name)
        if snapshot_ref and Path(snapshot_ref).is_file():
            with zipfile.ZipFile(snapshot_ref, "r") as archive:
                for path in to_copy:
                    try:
                        raw = archive.read(path)
                    except KeyError as exc:
                        legacy_path = ("Windchill_automation/" + path.split("/", 1)[1]
                                       if path.startswith("windchill_automation/") else None)
                        if not legacy_path:
                            raise ValueError(f"Release snapshot is missing {path}.") from exc
                        try:
                            raw = archive.read(legacy_path)
                        except KeyError:
                            raise ValueError(f"Release snapshot is missing {path}.") from exc
                    staged_path = copy_source_root / path
                    staged_path.parent.mkdir(parents=True, exist_ok=True)
                    staged_path.write_bytes(raw)
        else:
            commit = current["source_release"]["commit"]
            git_root = _require_root("DEVA")
            for path in to_copy:
                blob = subprocess.run(["git", "show", f"{commit}:{path}"], cwd=git_root,
                                      capture_output=True, timeout=30)
                if blob.returncode != 0:
                    raise ValueError(f"Could not stage {path} from release commit {commit[:7]}.")
                staged_path = copy_source_root / path
                staged_path.parent.mkdir(parents=True, exist_ok=True)
                staged_path.write_bytes(blob.stdout)

    if "requirements.txt" in to_copy:
        _run_requirements_install(copy_source_root, target_root, steps)

    staging_backup = backup_manager.backup_changed_files(target_root, to_copy + to_remove)

    scope_dirnames = set(MODULE_IDS) | {"app.py", "requirements.txt"}
    env_rule_paths = [p for p in to_copy if has_env_specific_rule(p)]
    normal_paths = [p for p in to_copy if p not in env_rule_paths]

    if steps is not None:
        steps.append(f"Copying {len(to_copy)} file(s)…")
    normal_result = copy_selected(copy_source_root, target_root, normal_paths, scope_dirnames=scope_dirnames)
    env_result = _copy_preserving_env_lines(copy_source_root, target_root, env_rule_paths, scope_dirnames)
    copy_result = {
        "copied": normal_result["copied"] + env_result["copied"],
        "skipped": normal_result["skipped"] + env_result["skipped"],
    }
    remove_result = remove_selected(target_root, to_remove, scope_dirnames=scope_dirnames)
    copy_result["removed"] = remove_result["removed"]
    copy_result["skipped"] += remove_result["skipped"]
    if release_temp is not None:
        release_temp.cleanup()
    if steps is not None:
        steps.append("Validating…")
    validation = validate_mod.validate_files(target_root, copy_result["copied"])
    for rel in copy_result["removed"]:
        missing = not (target_root / rel).exists()
        validation["results"].append({"path": rel, "ok": missing,
                                      "error": None if missing else "file still exists after removal"})
        validation["ok"] = validation["ok"] and missing

    post_diff = diff(source_env, target_env, release_version=release_version)
    remaining = sorted(r["path"] for r in post_diff["rows"])
    completeness = {
        "ok": (not copy_result["skipped"] and set(remaining) == excluded),
        "remaining_excluded": remaining,
        "unexpected_remaining": sorted(set(remaining) - excluded),
        "missing_exclusions": sorted(excluded - set(remaining)),
        "skipped": copy_result["skipped"],
    }

    deployed_paths = copy_result["copied"] + copy_result["removed"]
    module_ids_touched = sorted({path_module_id(p) for p in deployed_paths})
    source_version = release_version or load_versions(source_env, root=source_root)["platform_version"]
    target_version = load_versions(target_env, root=target_root)["platform_version"]
    version_options = promotion_version_options(source_version, target_env, target_version)
    promoted_version = version_options["promoted"]

    now = datetime.now()
    lock = {
        "holder": actor,
        "started_at": now.isoformat(timespec="seconds"),
        "expires_at": (now + LOCK_STALE_AFTER).isoformat(timespec="seconds"),
        "source_env": source_env,
        "source_release_version": release_version,
        "source_commit": current.get("source_release", {}).get("commit"),
        "source_prefix": current.get("source_release", {}).get("prefix"),
        "source_version": source_version,
        "suggested_version": promoted_version,
        "suggested_versions": version_options,
        "source_prefix": current.get("source_release", {}).get("prefix"),
        "target_env": target_env,
        "deployed_paths": deployed_paths,
        "copied_paths": copy_result["copied"],
        "removed_paths": copy_result["removed"],
        "added_paths": sorted(p for p in selected if current_by_path[p]["status"] == "added"),
        "excluded_paths": sorted(excluded),
        "environment_specific_paths": sorted(p for p in selected if has_env_specific_rule(p)),
        "validation": validation,
        "completeness": completeness,
        "module_ids_touched": module_ids_touched,
        "staging_backup": staging_backup,
    }
    _write_lock(target_env, lock)

    logger.info(f"Deploy {source_env} -> {target_env} by {actor}: "
                f"{len(copy_result['copied'])} copied, {len(copy_result['removed'])} removed, "
                f"validation_ok={validation['ok']}, completeness_ok={completeness['ok']}")

    return {
        "copied": copy_result["copied"],
        "removed": copy_result["removed"],
        "excluded": sorted(excluded),
        "environment_specific_paths": lock["environment_specific_paths"],
        "skipped": copy_result["skipped"],
        "validation": validation,
        "completeness": completeness,
        "module_ids_touched": module_ids_touched,
        "source_version": source_version,
        "suggested_version": promoted_version,
        "suggested_versions": version_options,
    }


def cancel(target_env, actor):
    lock = _read_lock(target_env)
    if not lock:
        raise NoPendingDeploy()
    if lock.get("holder") != actor:
        raise LockHeld(lock.get("holder", "another administrator"), lock.get("expires_at"))
    target_root = _require_root(target_env)
    if lock.get("staging_backup"):
        backup_manager.restore_staging(lock["staging_backup"], target_root)
    # Added files have no pre-deploy copy in the staging zip, so cancellation
    # must remove them explicitly to restore the exact prior state.
    scope_dirnames = set(MODULE_IDS) | {"app.py", "requirements.txt"}
    remove_selected(target_root, lock.get("added_paths", []), scope_dirnames=scope_dirnames)
    _clear_lock(target_env)
    logger.info(f"Deploy to {target_env} cancelled by {actor} — staging backup restored")


def finalize_release(target_env, version_type, explicit_version, notes, actor,
                      manual_signoff):
    """version_type: "promoted" follows the source line; "feature" uses an
    explicit version and "bugfix" auto-increments the target patch. It must be greater
    than current — except for an environment's very first release, see
    is_first_release below) or "bugfix" (auto patch-increment)."""
    lock = _read_lock(target_env)
    if not lock:
        raise NoPendingDeploy()
    if lock.get("holder") != actor:
        raise LockHeld(lock.get("holder", "another administrator"), lock.get("expires_at"))
    if not manual_signoff:
        raise ValueError("Manual functionality sign-off is required before finalizing a release.")
    if not lock.get("validation", {}).get("ok"):
        raise ValueError("Static validation has not passed; cancel or correct the deployment before finalizing.")
    if not lock.get("completeness", {}).get("ok"):
        completeness = lock.get("completeness", {})
        details = []
        unexpected = completeness.get("unexpected_remaining", [])
        missing = completeness.get("missing_exclusions", [])
        skipped = completeness.get("skipped", [])
        if unexpected:
            details.append("still different after deploy: " + ", ".join(unexpected))
        if missing:
            details.append("excluded paths no longer differ: " + ", ".join(missing))
        if skipped:
            details.append("copy/remove skipped: " + ", ".join(
                f"{item.get('path', 'unknown')} ({item.get('reason', 'unknown reason')})"
                for item in skipped
            ))
        suffix = " " + "; ".join(details) + "." if details else ""
        raise ValueError(
            "Deployment completeness checks have not passed."
            + suffix
            + " Cancel and redeploy a complete plan."
        )

    target_root = _require_root(target_env)
    copied_paths = lock.get("copied_paths", lock.get("deployed_paths", []))
    removed_paths = lock.get("removed_paths", [])
    validation = validate_mod.validate_files(target_root, copied_paths)
    removed_ok = all(not (target_root / rel).exists() for rel in removed_paths)
    fresh = diff(lock["source_env"], target_env,
                 release_version=lock.get("source_release_version"))
    remaining = {row["path"] for row in fresh["rows"]}
    expected_remaining = set(lock.get("excluded_paths", []))
    if not validation["ok"] or not removed_ok:
        raise ValueError("Deployed files changed or failed validation after Deploy; cancel and redeploy.")
    if remaining != expected_remaining:
        raise ValueError("Promotion state changed before freeze; cancel and rerun the comparison/deploy checks.")
    # This target-local manifest powers the deployed app's header badge.
    manifest = load_versions(target_env, root=target_root)
    current_version = manifest["platform_version"]
    # _default_manifest() pre-seeds platform_version as "1.0" even though no
    # release has happened yet, so a truly first release (empty history)
    # can't be strictly greater than that placeholder — allow it through
    # as-is instead of demanding e.g. "1.1" for what is actually v1.0.
    is_first_release = not manifest["history"]

    if version_type == "promoted":
        source_version = lock.get("source_version")
        if not source_version:
            source_root = _require_root(lock["source_env"])
            source_version = load_versions(lock["source_env"], root=source_root)["platform_version"]
        new_version = suggested_promotion_version(source_version, target_env, current_version)
        if not is_first_release and not is_greater(new_version, current_version):
            raise ValueError(
                f"Source release line v{source_version} cannot advance {target_env} from "
                f"v{current_version}; promote a newer source release."
            )
    elif version_type == "bugfix":
        new_version = next_bugfix_version(current_version)
    else:
        if not explicit_version or not is_valid_version(explicit_version):
            raise ValueError("Enter a valid SemVer version (e.g. 1.1.0-beta.1 or 1.1.0).")
        if not is_first_release and not is_greater(explicit_version, current_version):
            raise ValueError(f"New version must be greater than the current version ({current_version}).")
        new_version = explicit_version

    backup_ref = backup_manager.backup_full_snapshot(target_root, target_env, new_version)

    modules_changed = [{"module_id": m, "version": new_version} for m in lock.get("module_ids_touched", [])]
    entry = append_history(
        target_env,
        version=new_version,
        modules_changed=modules_changed,
        notes=notes or "",
        released_by=actor,
        backup_ref=backup_ref,
        action="release",
        previous_version=current_version,
        root=target_root,
    )
    target_manifest = load_versions(target_env, root=target_root)
    if target_manifest.get("history"):
        lineage = {
            "source_commit": lock.get("source_commit"),
            "source_release_version": lock.get("source_release_version"),
            "source_prefix": lock.get("source_prefix"),
            "source_environment": lock.get("source_env"),
            "deployed_paths": lock.get("deployed_paths", []),
            "deployed_at": lock.get("started_at"),
            "deployed_by": lock.get("holder"),
        }
        target_manifest["history"][-1].update(lineage)
        entry.update(lineage)
        save_versions(target_env, target_manifest, root=target_root)
    # Retain the controller-side copy used by the Version History tab.
    save_versions(target_env, target_manifest)
    _clear_lock(target_env)
    logger.info(f"Release {new_version} finalized on {target_env} by {actor} "
                f"({len(modules_changed)} module(s) changed)")
    return entry


def rollback(target_env, restore_to_version, actor):
    target_root = _require_root(target_env)
    manifest = load_versions(target_env, root=target_root)
    # Only immutable release snapshots are valid rollback targets.  A rollback
    # history row points to the pre-rollback safety backup and must never be
    # mistaken for the requested version's snapshot when versions repeat.
    entry = next(
        (h for h in reversed(manifest["history"])
         if h.get("action") == "release" and h.get("version") == restore_to_version),
        None,
    )
    if not entry or not entry.get("backup_ref"):
        raise ValueError(f"No restorable backup found for version {restore_to_version} on {target_env}.")
    restored_module_versions = _module_versions_at_entry(manifest, entry)

    existing_lock = _read_lock(target_env)
    if existing_lock and existing_lock["holder"] != actor:
        raise LockHeld(existing_lock["holder"], existing_lock["expires_at"])

    # Snapshot current state first so the rollback itself is undoable.
    pre_rollback_backup = backup_manager.backup_full_snapshot(
        target_root, target_env, f"pre-rollback-from-{manifest['platform_version']}"
    )

    restored = backup_manager.restore_full_snapshot(entry["backup_ref"], target_root)
    validation = validate_mod.validate_files(target_root, restored)

    new_entry = append_history(
        target_env,
        version=restore_to_version,
        modules_changed=restored_module_versions,
        notes=f"Rolled back from v{manifest['platform_version']} to v{restore_to_version}.",
        released_by=actor,
        backup_ref=pre_rollback_backup,
        action="rollback",
        previous_version=manifest["platform_version"],
        root=target_root,
    )
    # Preserve the restored release's source lineage on the rollback record.
    # This makes the current state explicit and keeps future promotion diffs
    # correct for DEVA, TEST, and PROD without relying on history order.
    restored_manifest = load_versions(target_env, root=target_root)
    if restored_manifest.get("history"):
        lineage = {
            key: entry.get(key)
            for key in ("source_commit", "source_release_version", "source_prefix")
            if entry.get(key)
        }
        restored_manifest["history"][-1].update(lineage)
        new_entry.update(lineage)
        save_versions(target_env, restored_manifest, root=target_root)
    # Retain the controller-side copy used by comparisons and Version History.
    save_versions(target_env, restored_manifest)
    _clear_lock(target_env)
    logger.info(f"Rollback on {target_env} to v{restore_to_version} by {actor} "
                f"({len(restored)} files restored)")
    return {"entry": new_entry, "restored_count": len(restored), "validation": validation}


def _release_snapshot_entry(target_env, version):
    target_root = _require_root(target_env)
    manifest = load_versions(target_env, root=target_root)
    entry = next(
        (h for h in reversed(manifest.get("history", []))
         if h.get("action") == "release" and h.get("version") == version),
        None,
    )
    if not entry or not entry.get("backup_ref") or not Path(entry["backup_ref"]).is_file():
        raise ValueError(f"No restorable backup found for version {version} on {target_env}.")
    return target_root, entry


def snapshot_files(target_env, version):
    target_root, entry = _release_snapshot_entry(target_env, version)
    details = backup_manager.snapshot_file_details(entry["backup_ref"], target_root)
    manifest = load_versions(target_env, root=target_root)
    releases = [
        item for item in manifest.get("history", [])
        if item.get("action") == "release"
        and item.get("backup_ref")
        and Path(item["backup_ref"]).is_file()
    ]
    selected_index = next(
        (index for index in range(len(releases) - 1, -1, -1)
         if releases[index].get("backup_ref") == entry.get("backup_ref")),
        len(releases) - 1,
    )
    relevant = releases[:selected_index + 1]
    release_fingerprints = [
        backup_manager.snapshot_file_fingerprints(item["backup_ref"])
        for item in releases
    ]
    fingerprints = release_fingerprints[:selected_index + 1]
    selected_fingerprints = fingerprints[-1] if fingerprints else {}

    for detail in details:
        path = detail["path"]
        fingerprint = selected_fingerprints.get(path)
        origin_index = len(relevant) - 1
        while origin_index > 0 and fingerprints[origin_index - 1].get(path) == fingerprint:
            origin_index -= 1
        origin = relevant[origin_index] if relevant else entry
        source = str(origin.get("source_environment") or target_env).upper()
        target = str(target_env).upper()
        detail.update({
            "change_source": f"{target} self" if source == target else f"{source} → {target}",
            "change_version": origin.get("version") or version,
            "change_date": origin.get("released_at") or "",
        })
        if detail.get("status") == "missing":
            detail.update({"disk_change_source": "Not on disk", "disk_change_version": ""})
            continue

        disk_audit = next((
            item for item in reversed(manifest.get("history", []))
            if path in _history_changed_paths(item)
        ), None)
        if disk_audit:
            audit_source = str(disk_audit.get("source_environment") or target_env).upper()
            audit_label = (f"{target} self" if audit_source == target
                           else f"{audit_source} → {target}")
            if disk_audit.get("action") == "selective_restore":
                audit_label = f"Selective restore by {disk_audit.get('released_by') or 'unknown'}"
            detail.update({
                "disk_change_source": audit_label,
                "disk_change_version": disk_audit.get("restored_from_version") or disk_audit.get("version") or "",
                "disk_source_certainty": "recorded",
            })
            continue

        disk_fingerprint = (detail.get("disk_size"), detail.get("disk_crc"))
        matching_index = next((
            index for index in range(len(releases) - 1, -1, -1)
            if release_fingerprints[index].get(path) == disk_fingerprint
        ), None)
        if matching_index is not None:
            detail.update({
                "disk_change_source": "Unknown (legacy audit)",
                "disk_change_version": "",
                "disk_source_certainty": "unknown",
                "disk_content_match_version": releases[matching_index].get("version") or "",
            })
        else:
            detail.update({
                "disk_change_source": "Unknown/manual",
                "disk_change_version": "",
                "disk_source_certainty": "unknown",
                "disk_content_match_version": "",
            })
    return details


def snapshot_file_diff(target_env, version, rel_path):
    target_root, entry = _release_snapshot_entry(target_env, version)
    normalized = Path(rel_path or "").as_posix()
    if not normalized or Path(normalized).is_absolute() or ".." in Path(normalized).parts:
        raise ValueError("Invalid snapshot file path.")
    with zipfile.ZipFile(entry["backup_ref"], "r") as archive:
        try:
            info = archive.getinfo(normalized)
        except KeyError as exc:
            raise ValueError(f"File is not present in snapshot v{version}.") from exc
        if info.file_size > 2 * 1024 * 1024:
            return {"available": False, "reason": "File is too large for inline diff."}
        raw = archive.read(normalized)
    if b"\x00" in raw:
        return {"available": False, "reason": "Binary file; compare size and timestamps instead."}
    try:
        snapshot_lines = raw.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return {"available": False, "reason": "File is not UTF-8 text."}
    disk_file = target_root / normalized
    disk_lines = read_text_lines(disk_file) if disk_file.is_file() else []
    if disk_lines is None:
        return {"available": False, "reason": "Current disk file is binary or too large for inline diff."}
    disk_rows, snapshot_rows = build_diff_rows(disk_lines, snapshot_lines)
    _demote_env_specific_rows(normalized, disk_lines, snapshot_lines, disk_rows, snapshot_rows)
    return {
        "available": True,
        "old_rows": disk_rows,
        "new_rows": snapshot_rows,
        "target": target_env,
        "version": version,
    }


def restore_selected(target_env, version, paths, actor):
    target_root, entry = _release_snapshot_entry(target_env, version)
    existing_lock = _read_lock(target_env)
    if existing_lock and existing_lock["holder"] != actor:
        raise LockHeld(existing_lock["holder"], existing_lock["expires_at"])

    normalized = sorted({Path(path).as_posix() for path in (paths or [])})
    if not normalized:
        raise ValueError("Select at least one snapshot file to restore.")
    if len(normalized) > 2000:
        raise ValueError("Select no more than 2000 files per restore operation.")
    if any(Path(path).is_absolute() or ".." in Path(path).parts for path in normalized):
        raise ValueError("Invalid snapshot file path.")
    available = set(backup_manager.list_snapshot_files(entry["backup_ref"]))
    missing = [path for path in normalized if path not in available]
    if missing:
        raise ValueError(f"Files are not present in this snapshot: {', '.join(missing[:3])}")
    details = {
        item["path"]: item
        for item in backup_manager.snapshot_file_details(entry["backup_ref"], target_root)
    }
    unchanged = [path for path in normalized if details[path]["status"] == "same"]
    actionable = [path for path in normalized if details[path]["status"] != "same"]
    if not actionable:
        return {
            "restored": [], "restored_count": 0, "skipped_unchanged": unchanged,
            "safety_backup": None, "validation": {"valid": True, "results": []},
        }
    safety_backup = backup_manager.backup_changed_files(target_root, actionable)
    restored = backup_manager.restore_selected_files(
        entry["backup_ref"], target_root, actionable
    )
    validation = validate_mod.validate_files(target_root, restored)
    manifest = load_versions(target_env, root=target_root)
    manifest.setdefault("history", []).append({
        "version": manifest.get("platform_version"),
        "previous_version": manifest.get("platform_version"),
        "released_at": datetime.now().isoformat(timespec="seconds"),
        "released_by": actor,
        "modules_changed": [],
        "notes": f"Selectively restored {len(restored)} file(s) from v{version}.",
        "backup_ref": safety_backup,
        "action": "selective_restore",
        "source_environment": target_env,
        "restored_from_version": version,
        "restored_paths": restored,
    })
    save_versions(target_env, manifest, root=target_root)
    save_versions(target_env, manifest)
    logger.info(
        "Selective restore on %s from v%s by %s (%d files; safety backup %s)",
        target_env, version, actor, len(restored), safety_backup or "none",
    )
    return {
        "restored": restored,
        "restored_count": len(restored),
        "skipped_unchanged": unchanged,
        "safety_backup": safety_backup,
        "validation": validation,
    }
