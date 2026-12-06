import json
import os
import copy

PREFERENCES_DIR = "data/preferences"


def _path_for(module_key):
    return os.path.join(PREFERENCES_DIR, f"{module_key}_preferences.json")


def _deep_merge(base, overrides):
    """Merge `overrides` onto `base`, recursing into nested dicts.
    Keys present in `overrides` win; keys only in `base` are kept."""
    merged = copy.deepcopy(base)
    for key, value in (overrides or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_preferences(module_key, defaults):
    """Read data/preferences/<module_key>_preferences.json, deep-merged onto
    `defaults` so new keys added later don't break an older saved file.
    Creates the file with defaults if it doesn't exist yet."""
    path = _path_for(module_key)
    if not os.path.exists(path):
        save_preferences(module_key, defaults)
        return copy.deepcopy(defaults)

    try:
        with open(path, "r", encoding="utf-8") as f:
            saved = json.load(f)
    except Exception:
        saved = {}

    return _deep_merge(defaults, saved)


def save_preferences(module_key, data):
    """Deep-merge `data` onto the currently stored preferences (falling back
    to `data` itself if nothing is stored yet) and write back."""
    os.makedirs(PREFERENCES_DIR, exist_ok=True)
    path = _path_for(module_key)

    current = {}
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                current = json.load(f)
        except Exception:
            current = {}

    merged = _deep_merge(current, data) if current else copy.deepcopy(data)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2)

    return merged
