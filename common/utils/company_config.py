import json
import os

from common.utils.preferences import _deep_merge

COMPANY_CONFIG_PATH = "data/company_config.json"


def load_company_config():
    """Read data/company_config.json (non-secret per-company overrides for
    URLs/usernames/org/project). Returns {} if the file doesn't exist yet."""
    if not os.path.exists(COMPANY_CONFIG_PATH):
        return {}

    try:
        with open(COMPANY_CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_company_config(updates):
    """Deep-merge `updates` onto the currently stored company config and
    write back. Restart the app for common.config to pick up the change."""
    os.makedirs(os.path.dirname(COMPANY_CONFIG_PATH), exist_ok=True)

    current = load_company_config()
    merged = _deep_merge(current, updates) if current else dict(updates)

    with open(COMPANY_CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2)

    return merged
