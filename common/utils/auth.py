"""
common/utils/auth.py
=====================
Local username/password accounts + role-based access, backed by plain JSON
files (data/users.json, data/auth_settings.json, data/login_audit.jsonl) —
mirrors the load/save pattern used by company_config.py and preferences.py
elsewhere in common/utils.

Roles:
    admin  — full access to every route and every module.
    viewer — access is scoped per-module via "module_access":
             {module_id: [capability, ...]}, a Windchill-style ACL with 5
             capabilities (see common/module_capabilities.py for exactly
             which routes each one unlocks):
                 full_control    — everything in this module, no further
                                    checks (equivalent to admin, but scoped
                                    to this one module).
                 read            — view pages/data. Implied baseline
                                    whenever a module has ANY capability.
                 download        — generate/stream a file back.
                 modify          — edit interactive state, no upload.
                 modify_content  — upload a file scoped to the user's own
                                    work.
             A module absent from module_access (or with an empty list)
             isn't reachable at all. Always blocked from
             /api/download-package/* and the admin console regardless of
             any module's full_control.

             Granting a viewer "full_control" on a module from the admin
             console starts a 60-minute countdown (TEMP_FULL_CONTROL_DURATION)
             back to whatever that module's access was before the grant —
             see _sync_temp_grants/_expire_temp_grants. Shown as a live
             countdown in that user's topbar next to the module name.

Admin-created accounts (via scripts/manage_users.py) default to full_control
on every module. Self-signup accounts (via /signup) default to whatever the
admin has configured as the "viewer" role default (see
common/utils/role_defaults.py — Admin → Manage Users → Role Defaults), per
the invite-code-gated signup flow in common/auth_routes.py.
"""

import json
import os
import secrets
import string
from datetime import datetime, timedelta

from flask import session
from werkzeug.security import generate_password_hash, check_password_hash

from common.home_tiles import HOME_TILES

USERS_PATH = "data/users.json"
AUTH_SETTINGS_PATH = "data/auth_settings.json"
LOGIN_AUDIT_PATH = "data/login_audit.jsonl"
LOCKOUTS_PATH = "data/login_lockouts.json"

VALID_ROLES = ("admin", "viewer")
ALL_MODULE_IDS = [t["id"] for t in HOME_TILES]
MODULE_CAPABILITIES = ("full_control", "read", "download", "modify", "modify_content")

# Failed-login lockout policy
LOCKOUT_THRESHOLD = 5          # failed attempts...
LOCKOUT_WINDOW = timedelta(minutes=15)   # ...within this window...
LOCKOUT_DURATION = timedelta(minutes=15)  # ...triggers a lock for this long.

# A viewer granted Full Control on a module from the admin console auto-
# expires back to whatever access they had before, this long after the
# grant. Scoped to admin-console grants only (see _sync_temp_grants) — CLI-
# created accounts (scripts/manage_users.py) are a one-time setup choice,
# not an ad-hoc elevation, so they're intentionally exempt.
TEMP_FULL_CONTROL_DURATION = timedelta(minutes=60)

# Presence thresholds for the Manage Users "online/away" dot — driven by
# last_active, stamped via touch_last_active() on a periodic client-side
# heartbeat (common/account_routes.py, main.html). No websocket/session
# tracking involved: purely "how recently did this account last check in."
PRESENCE_ONLINE_WITHIN = timedelta(minutes=2)
PRESENCE_AWAY_WITHIN = timedelta(minutes=10)


# ── Users store ──────────────────────────────────────────────────────

def load_users():
    """Returns {username: {password_hash, role, display_name, active,
    module_access, created_at, created_by, avatar, last_active}}."""
    if not os.path.exists(USERS_PATH):
        return {}
    try:
        with open(USERS_PATH, "r", encoding="utf-8") as f:
            users = json.load(f)
    except Exception:
        return {}

    changed = _migrate_legacy_module_access(users)
    changed = _expire_temp_grants(users) or changed
    if changed:
        save_users(users)
    return users


def _migrate_legacy_module_access(users):
    """One-time, self-healing migration, chained across two earlier schemas:

    1. Oldest accounts stored a flat "allowed_modules" list (view-only,
       all-or-nothing per module) -> {module_id: "view"}.
    2. Next generation stored {module_id: "view"|"edit"} (binary view/edit
       split) -> {module_id: [capabilities]} (the 5-capability ACL this
       module now expects: "view" becomes ["read", "download"] — matching
       what a pure viewer could already do — and "edit" becomes
       ["full_control"]).

    Both steps are idempotent/self-healing so existing accounts keep working
    unchanged after each schema change. Returns True if anything changed."""
    changed = False
    for info in users.values():
        if "module_access" not in info and "allowed_modules" in info:
            info["module_access"] = {m: "view" for m in info.pop("allowed_modules") if m in ALL_MODULE_IDS}
            changed = True

        access = info.get("module_access")
        if isinstance(access, dict):
            for module_id, value in list(access.items()):
                if isinstance(value, str):
                    access[module_id] = ["full_control"] if value == "edit" else ["read", "download"]
                    changed = True

    return changed


def _expire_temp_grants(users):
    """Self-healing, checked on every load_users() call (same pattern as
    the migration above and is_locked_out()'s lazy expiry) — no background
    thread needed. Reverts any module whose temporary Full Control grant
    (see _sync_temp_grants) has passed its expires_at back to its
    pre-grant capability list. Returns True if anything changed."""
    changed = False
    now = datetime.now()
    for info in users.values():
        grants = info.get("temp_grants")
        if not grants:
            continue
        access = info.setdefault("module_access", {})
        for module_id, grant in list(grants.items()):
            try:
                expired = now >= datetime.fromisoformat(grant["expires_at"])
            except (KeyError, ValueError):
                expired = True  # malformed entry — don't leave it stuck forever
            if not expired:
                continue
            restore_to = grant.get("restore_to") or []
            if restore_to:
                access[module_id] = restore_to
            else:
                access.pop(module_id, None)
            del grants[module_id]
            changed = True
    return changed


def _sync_temp_grants(user_info, new_module_access):
    """Called from the admin console (common/admin_routes.py) right before
    a viewer's module_access is overwritten with new_module_access. Diffs
    old vs. new per module: a module newly gaining "full_control" (that
    didn't have it before) starts a TEMP_FULL_CONTROL_DURATION countdown to
    revert back to whatever it had before; a module losing "full_control"
    (admin manually changed it back) clears any pending countdown for it;
    a module that already had "full_control" and still does is left alone
    (doesn't reset an in-progress countdown just because the admin
    re-saved the same checkboxes). Mutates user_info["temp_grants"] in
    place — does not touch module_access itself."""
    if user_info.get("role") != "viewer":
        user_info["temp_grants"] = {}
        return

    old_access = user_info.get("module_access") or {}
    grants = user_info.setdefault("temp_grants", {})
    expires_at = (datetime.now() + TEMP_FULL_CONTROL_DURATION).isoformat(timespec="seconds")

    for module_id in ALL_MODULE_IDS:
        had_full = "full_control" in (old_access.get(module_id) or [])
        has_full = "full_control" in (new_module_access.get(module_id) or [])
        if has_full and not had_full:
            grants[module_id] = {"expires_at": expires_at, "restore_to": old_access.get(module_id) or []}
        elif not has_full and module_id in grants:
            del grants[module_id]


def save_users(users):
    os.makedirs(os.path.dirname(USERS_PATH), exist_ok=True)
    with open(USERS_PATH, "w", encoding="utf-8") as f:
        json.dump(users, f, indent=2)


def hash_password(password):
    return generate_password_hash(password)


def create_user(username, password, role, display_name=None, module_access=None, created_by=None):
    """Adds a new user to the store. Raises ValueError if invalid/duplicate.
    module_access: {module_id: [capability, ...]}. Defaults to full_control
    on every module for admin-created accounts — pass module_access={}
    explicitly for self-signup."""
    if not username or not password:
        raise ValueError("Username and password are required.")
    if role not in VALID_ROLES:
        raise ValueError(f"Invalid role '{role}'.")

    users = load_users()
    if username in users:
        raise ValueError(f"'{username}' already exists.")

    if module_access is None:
        module_access = {m: ["full_control"] for m in ALL_MODULE_IDS}

    users[username] = {
        "password_hash": hash_password(password),
        "role": role,
        "display_name": display_name or username,
        "active": True,
        "module_access": module_access,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "created_by": created_by or "self-signup",
        "avatar": None,
        "last_active": None,
    }
    save_users(users)
    return users[username]


# ── Self-service account management ─────────────────────────────────
# Unlike admin_routes.py's reset_password/update_role/etc (which act on any
# username an admin supplies), everything below only ever touches the
# caller's own record — see SELF_SCOPED_WRITE_ENDPOINTS in
# common/access_control.py, which is what lets a read-only viewer account
# use these despite having no module_access grants.

def change_own_password(username, current_password, new_password):
    """Raises ValueError on bad current password or too-short new one."""
    users = load_users()
    user = users.get(username)
    if not user:
        raise ValueError("No such user.")
    if not check_password_hash(user["password_hash"], current_password):
        raise ValueError("Current password is incorrect.")
    if len(new_password) < 4:
        raise ValueError("New password must be at least 4 characters.")

    user["password_hash"] = hash_password(new_password)
    save_users(users)


def update_display_name(username, display_name):
    display_name = (display_name or "").strip()
    if not display_name:
        raise ValueError("Display name cannot be empty.")

    users = load_users()
    user = users.get(username)
    if not user:
        raise ValueError("No such user.")

    user["display_name"] = display_name
    save_users(users)
    return display_name


def set_avatar(username, relative_path):
    users = load_users()
    user = users.get(username)
    if not user:
        raise ValueError("No such user.")

    user["avatar"] = relative_path
    save_users(users)


def remove_avatar(username):
    """Clears the stored avatar reference so the UI falls back to initials.
    Deleting the underlying file itself is the caller's job (see
    common/account_routes.py, which owns AVATAR_DIR)."""
    users = load_users()
    user = users.get(username)
    if not user:
        raise ValueError("No such user.")

    user["avatar"] = None
    save_users(users)


def touch_last_active(username):
    users = load_users()
    user = users.get(username)
    if not user:
        return
    user["last_active"] = datetime.now().isoformat(timespec="seconds")
    save_users(users)


def presence_status(last_active):
    """Returns "online"/"away"/"offline" for a stored last_active ISO
    timestamp (or None, which is always "offline" — e.g. never logged in
    since this feature shipped)."""
    if not last_active:
        return "offline"
    try:
        last = datetime.fromisoformat(last_active)
    except ValueError:
        return "offline"

    age = datetime.now() - last
    if age <= PRESENCE_ONLINE_WITHIN:
        return "online"
    if age <= PRESENCE_AWAY_WITHIN:
        return "away"
    return "offline"


def _module_capabilities(user, module_id):
    """Returns the set of capability strings this (session) user has for
    module_id. Admins get every capability for every module."""
    if not user:
        return set()
    if user["role"] == "admin":
        return set(MODULE_CAPABILITIES)
    caps = (user.get("module_access") or {}).get(module_id) or []
    return set(caps)


def module_allowed(user, module_id):
    """True if this (session) user may see/use this module at all."""
    return bool(_module_capabilities(user, module_id))


def module_has_capability(user, module_id, capability):
    """True if this (session) user has `capability` (or full_control) for
    module_id. "read" is always true once the module is allowed at all —
    it's the implied baseline, not something that can be individually
    revoked while other capabilities remain."""
    caps = _module_capabilities(user, module_id)
    if not caps:
        return False
    if capability == "read":
        return True
    return "full_control" in caps or capability in caps


# ── Login lockout ────────────────────────────────────────────────────

def _load_lockouts():
    if not os.path.exists(LOCKOUTS_PATH):
        return {}
    try:
        with open(LOCKOUTS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_lockouts(data):
    os.makedirs(os.path.dirname(LOCKOUTS_PATH), exist_ok=True)
    with open(LOCKOUTS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def is_locked_out(username):
    """Returns the ISO timestamp the lock expires at, or None if not locked."""
    entry = _load_lockouts().get(username)
    if not entry or not entry.get("locked_until"):
        return None
    locked_until = datetime.fromisoformat(entry["locked_until"])
    if datetime.now() >= locked_until:
        return None
    return entry["locked_until"]


def record_failed_login(username):
    lockouts = _load_lockouts()
    entry = lockouts.get(username, {"fail_count": 0, "first_fail_at": None, "locked_until": None})

    now = datetime.now()
    first_fail_at = datetime.fromisoformat(entry["first_fail_at"]) if entry.get("first_fail_at") else now
    if now - first_fail_at > LOCKOUT_WINDOW:
        # Window expired — start a fresh count.
        entry["fail_count"] = 0
        first_fail_at = now

    entry["fail_count"] += 1
    entry["first_fail_at"] = first_fail_at.isoformat(timespec="seconds")

    if entry["fail_count"] >= LOCKOUT_THRESHOLD:
        entry["locked_until"] = (now + LOCKOUT_DURATION).isoformat(timespec="seconds")

    lockouts[username] = entry
    _save_lockouts(lockouts)


def clear_lockout(username):
    lockouts = _load_lockouts()
    if username in lockouts:
        del lockouts[username]
        _save_lockouts(lockouts)


# ── Login audit log ──────────────────────────────────────────────────

def log_login_attempt(username, success, ip, reason=""):
    os.makedirs(os.path.dirname(LOGIN_AUDIT_PATH), exist_ok=True)
    entry = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "username": username,
        "success": success,
        "ip": ip,
        "reason": reason,
    }
    with open(LOGIN_AUDIT_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def read_recent_audit(limit=100):
    if not os.path.exists(LOGIN_AUDIT_PATH):
        return []
    with open(LOGIN_AUDIT_PATH, "r", encoding="utf-8") as f:
        lines = f.readlines()[-limit:]
    entries = []
    for line in lines:
        try:
            entries.append(json.loads(line))
        except Exception:
            continue
    entries.reverse()
    return entries


# ── Signup / invite-code settings ───────────────────────────────────

def generate_invite_code():
    return "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(8))


def load_auth_settings():
    defaults = {"signup_enabled": True, "invite_code": generate_invite_code(), "notify_email": ""}
    if not os.path.exists(AUTH_SETTINGS_PATH):
        save_auth_settings(defaults)
        return defaults
    try:
        with open(AUTH_SETTINGS_PATH, "r", encoding="utf-8") as f:
            saved = json.load(f)
        merged = {**defaults, **saved}
        return merged
    except Exception:
        return defaults


def save_auth_settings(settings):
    os.makedirs(os.path.dirname(AUTH_SETTINGS_PATH), exist_ok=True)
    with open(AUTH_SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2)


def verify_invite_code(code):
    settings = load_auth_settings()
    return bool(code) and code.strip() == settings.get("invite_code")


def is_signup_enabled():
    return load_auth_settings().get("signup_enabled", True)


# ── Session helpers ──────────────────────────────────────────────────

def verify_credentials(username, password):
    """Returns the user dict (with 'username' added) on success, else None.
    Does not check lockout — call is_locked_out() separately before this."""
    users = load_users()
    user = users.get(username)
    if not user or not user.get("active", True):
        return None
    if not check_password_hash(user["password_hash"], password):
        return None
    return {
        "username": username,
        "role": user["role"],
        "display_name": user.get("display_name", username),
        "module_access": user.get("module_access", {}),
        "temp_grants": user.get("temp_grants", {}),
        "avatar": user.get("avatar"),
    }


def login_user(user, remember=False):
    # Only the identity goes in the session cookie — role/active/allowed_modules
    # are re-read from data/users.json on every request (see current_user()) so
    # that an admin suspending/demoting/deleting an account takes effect on
    # that user's very next request, not whenever their session happens to
    # expire (sessions can last up to 30 days with "remember me").
    session.clear()
    session["username"] = user["username"]
    session.permanent = bool(remember)


def logout_user():
    session.clear()


def current_user():
    """Returns the logged-in user's *current* info from data/users.json, or
    None if not logged in, or if the account was deleted/deactivated since
    they logged in (which immediately signs them out on their next request)."""
    username = session.get("username")
    if not username:
        return None

    user = load_users().get(username)
    if not user or not user.get("active", True):
        session.clear()
        return None

    return {
        "username": username,
        "role": user["role"],
        "display_name": user.get("display_name", username),
        "module_access": user.get("module_access", {}),
        "temp_grants": user.get("temp_grants", {}),
        "avatar": user.get("avatar"),
    }


def is_admin():
    user = current_user()
    return bool(user and user["role"] == "admin")
