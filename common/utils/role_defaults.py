"""
common/utils/role_defaults.py
================================
Admin-configurable per-role defaults, applied when an account is assigned
that role for the first time (self sign-up always lands as "viewer" —
common/auth_routes.py — an admin-created/CLI account can be either):

  - module_access: {module_id: [capability, ...]} granted automatically.
  - quick_launch_ids / hidden_ids / highlighted_tile_id: seed values written into that new
    account's own per-user home-page preferences (see
    common/utils/preferences.py — home prefs are stored per username as
    "home_<username>", one file per user).

Stored in data/role_defaults.json. Unlike common/utils/preferences.py's
save_preferences() (which deep-merges), a save here fully replaces the
given role's entry — dropping a module from the defaults should actually
drop it, not linger because of a merge.
"""

import json
import os

from common.home_tiles import HOME_TILES
from common.utils.preferences import save_preferences

ROLE_DEFAULTS_PATH = "data/role_defaults.json"

_ALL_MODULE_IDS = [t["id"] for t in HOME_TILES]
_QUICK_LAUNCH_IDS = [t["id"] for t in HOME_TILES if t.get("quick_launch")]


def _built_in_defaults():
    return {
        "admin": {
            "module_access": {m: ["full_control"] for m in _ALL_MODULE_IDS},
            "quick_launch_ids": list(_QUICK_LAUNCH_IDS),
            "hidden_ids": [],
            "highlighted_tile_id": None,
        },
        "viewer": {
            "module_access": {},
            "quick_launch_ids": list(_QUICK_LAUNCH_IDS),
            "hidden_ids": [],
            "highlighted_tile_id": None,
        },
    }


def load_role_defaults():
    """Returns {"admin": {module_access, quick_launch_ids, hidden_ids},
    "viewer": {...}}, seeding the file with sensible built-ins the first
    time it's read."""
    defaults = _built_in_defaults()
    if not os.path.exists(ROLE_DEFAULTS_PATH):
        os.makedirs(os.path.dirname(ROLE_DEFAULTS_PATH), exist_ok=True)
        with open(ROLE_DEFAULTS_PATH, "w", encoding="utf-8") as f:
            json.dump(defaults, f, indent=2)
        return defaults

    try:
        with open(ROLE_DEFAULTS_PATH, "r", encoding="utf-8") as f:
            saved = json.load(f)
    except Exception:
        saved = {}

    for role in ("admin", "viewer"):
        entry = saved.get(role)
        if isinstance(entry, dict):
            defaults[role] = {
                "module_access": entry.get("module_access", defaults[role]["module_access"]),
                "quick_launch_ids": entry.get("quick_launch_ids", defaults[role]["quick_launch_ids"]),
                "hidden_ids": entry.get("hidden_ids", defaults[role]["hidden_ids"]),
                "highlighted_tile_id": entry.get("highlighted_tile_id"),
            }
    return defaults


def save_role_defaults(role, module_access=None, quick_launch_ids=None, hidden_ids=None,
                       highlighted_tile_id=None, highlighted_tile_id_supplied=False):
    """Fully replaces the stored entry for `role` (admin|viewer) — no merge."""
    if role not in ("admin", "viewer"):
        raise ValueError(f"Invalid role '{role}'.")

    current = load_role_defaults() if os.path.exists(ROLE_DEFAULTS_PATH) else _built_in_defaults()
    current[role] = {
        "module_access": module_access if module_access is not None else current[role]["module_access"],
        "quick_launch_ids": quick_launch_ids if quick_launch_ids is not None else current[role]["quick_launch_ids"],
        "hidden_ids": hidden_ids if hidden_ids is not None else current[role]["hidden_ids"],
        "highlighted_tile_id": highlighted_tile_id if highlighted_tile_id_supplied else current[role].get("highlighted_tile_id"),
    }

    os.makedirs(os.path.dirname(ROLE_DEFAULTS_PATH), exist_ok=True)
    with open(ROLE_DEFAULTS_PATH, "w", encoding="utf-8") as f:
        json.dump(current, f, indent=2)
    return current[role]


def get_role_default(role):
    return load_role_defaults().get(role) or _built_in_defaults()[role]


def seed_home_preferences_for_role(username, role):
    """Writes this brand-new user's own home-page preferences file
    (data/preferences/home_<username>_preferences.json), pre-populated
    with that role's default Quick Launch / hidden tiles. Safe to call
    even if the file already exists — save_preferences deep-merges, so an
    existing customization for this user is preserved over the seed."""
    defaults = get_role_default(role)
    save_preferences(f"home_{username}", {
        "quick_launch": defaults["quick_launch_ids"],
        "hidden": defaults["hidden_ids"],
        "highlighted_tile": defaults.get("highlighted_tile_id"),
    })
