"""
common/utils/version_manager.py
==================================
Per-environment release/version manifest — the source of truth for "what
version is currently deployed here" and its release history. Lives in
common/utils (not release_manager/module) so it has no dependency on the
release_manager blueprint being registered: common/common_blueprint.py's
app-wide context processor reads it directly to power the version badge on
every page, in every module, including standalone single-module apps.

Persisted to release_manager/data/versions_<ENV>.json, one file per
environment name (see common/utils/environment_paths.py for the same
DEV/TEST/PROD/DEVA naming). Normal application reads use the local manifest.
Release Manager may pass a configured deployment root when finalizing or
rolling back another environment so the target's badge and the controller's
history view stay in sync.
"""

import json
import os
import re
from datetime import datetime

VERSIONS_DIR = "release_manager/data"


def _versions_path(env, root=None):
    """Return a manifest path, optionally rooted in another deployment."""
    path = os.path.join(VERSIONS_DIR, f"versions_{env}.json")
    return os.path.join(os.fspath(root), path) if root is not None else path


def _default_manifest():
    return {"platform_version": "1.0", "modules": {}, "history": []}


def load_versions(env, root=None):
    path = _versions_path(env, root)
    # DEVB was split from DEVA with the existing alpha history. Until DEVB
    # records its first independent release, retain that history as the local
    # baseline instead of displaying 1.0 and making self-promotion unusable.
    if not os.path.exists(path) and str(env).upper() == "DEVB":
        legacy_path = _versions_path("DEVA", root)
        if os.path.exists(legacy_path):
            path = legacy_path
    if not os.path.exists(path):
        return _default_manifest()
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return _default_manifest()
    defaults = _default_manifest()
    return {**defaults, **data}


def save_versions(env, data, root=None):
    path = _versions_path(env, root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def get_current(env):
    """Returns {"platform_version", "released_at", "released_by", "notes",
    "modules_changed"} — the latest history entry, or a "no release yet"
    stub if history is empty."""
    data = load_versions(env)
    if data["history"]:
        last = data["history"][-1]
        return {
            "platform_version": data["platform_version"],
            "released_at": last.get("released_at"),
            "released_by": last.get("released_by"),
            "notes": last.get("notes", ""),
            "modules_changed": last.get("modules_changed", []),
        }
    return {
        "platform_version": data["platform_version"],
        "released_at": None,
        "released_by": None,
        "notes": "No release recorded yet.",
        "modules_changed": [],
    }


_VERSION_RE = re.compile(
    r"^(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)\.(?P<patch>0|[1-9]\d*)"
    r"(?:-(?P<stage>alpha|beta|rc)\.(?P<number>[1-9]\d*))?$"
)
RELEASE_TYPES = ("initial", "major", "minor", "patch")
RELEASE_STAGES = ("alpha", "beta", "rc", "final")


def _parse(version):
    """Return the SemVer numeric core; tolerate legacy numeric manifests."""
    match = _VERSION_RE.match(version or "")
    if match:
        return tuple(int(match.group(k)) for k in ("major", "minor", "patch"))
    if not re.match(r"^\d+(\.\d+){0,2}$", version or ""):
        return None
    parts = [int(p) for p in version.split(".")]
    return tuple((parts + [0, 0])[:3])


def is_valid_version(version):
    return _parse(version) is not None


def is_greater(candidate, current):
    """Return whether ``candidate`` is later in SemVer release order.

    Numeric cores compare first. For the same core, prereleases advance by
    stage (alpha < beta < rc < final) and then by their sequence number.
    """
    c, cur = _parse(candidate), _parse(current)
    if c is None or cur is None:
        return False
    if c != cur:
        return c > cur

    candidate_parts = parse_semver(candidate)
    current_parts = parse_semver(current)
    stage_rank = {"alpha": 0, "beta": 1, "rc": 2, None: 3}
    candidate_precedence = (
        stage_rank[candidate_parts["stage"]],
        candidate_parts["stage_number"] or 0,
    )
    current_precedence = (
        stage_rank[current_parts["stage"]],
        current_parts["stage_number"] or 0,
    )
    return candidate_precedence > current_precedence


def parse_semver(version):
    """Return SemVer components, upgrading legacy numeric versions in memory."""
    match = _VERSION_RE.match(version or "")
    core = _parse(version)
    if core is None:
        return None
    return {
        "major": core[0], "minor": core[1], "patch": core[2],
        "stage": match.group("stage") if match else None,
        "stage_number": int(match.group("number")) if match and match.group("number") else None,
    }


def next_release_version(current, release_type, *, stage="final", has_history=True):
    """Calculate MAJOR.MINOR.PATCH[-alpha|beta|rc.N] automatically."""
    if release_type not in RELEASE_TYPES:
        raise ValueError(f"Unknown release type: {release_type}")
    if stage not in RELEASE_STAGES:
        raise ValueError(f"Unknown release stage: {stage}")
    parsed = parse_semver(current) or {
        "major": 0, "minor": 0, "patch": 0, "stage": None, "stage_number": None,
    }
    major, minor, patch = parsed["major"], parsed["minor"], parsed["patch"]

    if release_type == "initial":
        core = (1, 0, 0)
    elif parsed["stage"]:
        # Moving alpha -> beta -> rc -> final keeps the same candidate core.
        core = (major, minor, patch)
    elif release_type == "major":
        core = (major + 1, 0, 0)
    elif release_type == "minor":
        core = (major, minor + 1, 0)
    else:
        core = (major, minor, patch + 1)

    result = ".".join(str(p) for p in core)
    if stage != "final":
        number = 1
        if parsed["stage"] == stage and core == (major, minor, patch):
            number = (parsed["stage_number"] or 0) + 1
        result += f"-{stage}.{number}"
    return result


def next_bugfix_version(current):
    """Backward-compatible alias for a SemVer patch release."""
    return next_release_version(current, "patch")


def append_history(env, *, version, modules_changed, notes, released_by,
                    backup_ref=None, action="release", previous_version=None,
                    root=None):
    """Appends a history entry and updates platform_version /
    modules[module_id] pointers. `modules_changed` is a list of
    {"module_id", "version"} for per-module version tracking."""
    data = load_versions(env, root=root)
    entry = {
        "version": version,
        "previous_version": previous_version or data["platform_version"],
        "released_at": datetime.now().isoformat(timespec="seconds"),
        "released_by": released_by,
        "modules_changed": modules_changed,
        "notes": notes,
        "backup_ref": backup_ref,
        "action": action,
    }
    data["history"].append(entry)
    data["platform_version"] = version
    for m in modules_changed:
        if m.get("module_id") and m.get("version"):
            data["modules"][m["module_id"]] = m["version"]
    save_versions(env, data, root=root)
    return entry
