"""Admin-managed server-side directories used by collectors and backups."""

from __future__ import annotations

import os
from pathlib import Path

from common.utils.preferences import load_preferences, save_preferences


PREFERENCE_KEY = "storage_directories"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
LEGACY_EXPORT_ROOT = Path(
    r"C:\Users\a447927\OneDrive - Volvo Group\Keshava\Downloads\ops_downloads"
)

DIRECTORY_DEFINITIONS = {
    "wm_cadadmin_download": {
        "label": "Windchill Monitoring / Cadadmin downloads",
        "kind": "download",
        "default": str(PROJECT_ROOT / "data" / "downloads" / "cadadmin"),
    },
    "dcn_download": {
        "label": "DCN Analytics browser downloads",
        "kind": "download",
        "default": str(Path.home() / "Downloads"),
    },
    "ops_snow_download": {
        "label": "Operations Center / SNOW downloads",
        "kind": "download",
        "default": str(Path.home() / "Downloads"),
    },
    "command_center_download": {
        "label": "Command Center downloads", "kind": "download",
        "default": str(PROJECT_ROOT / "outputs" / "command_center"),
    },
    "search_download": {
        "label": "Search / attachment downloads", "kind": "download",
        "default": str(PROJECT_ROOT / "outputs" / "search"),
    },
    "ops_azure_download": {
        "label": "Operations Center / Azure downloads", "kind": "download",
        "default": str(PROJECT_ROOT / "outputs" / "azure"),
    },
    "ops_ptc_download": {
        "label": "Operations Center / PTC downloads", "kind": "download",
        "default": str(PROJECT_ROOT / "outputs" / "ptc"),
    },
    "dcn_backup": {
        "label": "DCN Analytics archived exports",
        "kind": "backup",
        "default": str(LEGACY_EXPORT_ROOT / "dcn"),
    },
    "ops_snow_backup": {
        "label": "Operations Center / SNOW archived exports",
        "kind": "backup",
        "default": str(LEGACY_EXPORT_ROOT / "snow"),
    },
    "ops_azure_backup": {
        "label": "Operations Center / Azure archived exports",
        "kind": "backup",
        "default": str(LEGACY_EXPORT_ROOT / "azure"),
    },
    "ops_ptc_backup": {
        "label": "Operations Center / PTC archived exports",
        "kind": "backup",
        "default": str(LEGACY_EXPORT_ROOT / "ptc"),
    },
    "release_manager_backup": {
        "label": "Release Manager snapshots",
        "kind": "backup",
        "default": str(PROJECT_ROOT / "release_manager" / "data" / "backups"),
    },
}


def _defaults():
    return {key: item["default"] for key, item in DIRECTORY_DEFINITIONS.items()}


def _normalize(value: str) -> str:
    expanded = Path(os.path.expandvars(os.path.expanduser(value.strip())))
    if not expanded.is_absolute():
        expanded = PROJECT_ROOT / expanded
    return str(expanded.resolve())


def load_directory_preferences() -> dict[str, str]:
    saved = load_preferences(PREFERENCE_KEY, {"directories": _defaults()})
    values = saved.get("directories", {})
    return {key: _normalize(str(values.get(key) or definition["default"]))
            for key, definition in DIRECTORY_DEFINITIONS.items()}


def directory_path(key: str, *, create: bool = False) -> Path:
    if key not in DIRECTORY_DEFINITIONS:
        raise KeyError(f"Unknown directory preference: {key}")
    path = Path(load_directory_preferences()[key])
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def save_directory_preferences(values: dict) -> dict[str, str]:
    if not isinstance(values, dict):
        raise ValueError("directories must be an object")
    unknown = set(values) - set(DIRECTORY_DEFINITIONS)
    if unknown:
        raise ValueError(f"Unknown directory setting(s): {', '.join(sorted(unknown))}")
    normalized = load_directory_preferences()
    for key, value in values.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{key} must be a non-empty directory path")
        path = Path(_normalize(value))
        if path.exists() and not path.is_dir():
            raise ValueError(f"{key} points to a file, not a directory")
        normalized[key] = str(path)
    save_preferences(PREFERENCE_KEY, {"directories": normalized})
    return normalized
