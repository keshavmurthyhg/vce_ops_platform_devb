"""
common/access_control.py
==========================
App-wide login gate + role/module restrictions, registered once in app.py
via `register_access_control(app)`.

Rule of thumb:
    - Not logged in           -> redirect to /login (HTML) or 401 JSON (API).
    - Logged in as admin      -> full access, no further checks.
    - Logged in as viewer     -> access is per-module (data/users.json
                                  "module_access": {module_id: [capability,
                                  ...]}, a Windchill-style ACL set via the
                                  admin console — see
                                  common/utils/auth.py's MODULE_CAPABILITIES
                                  and common/module_capabilities.py for what
                                  each capability actually unlocks per
                                  route). A module absent from module_access
                                  (or with an empty capability list) isn't
                                  reachable at all, regardless of method.
                                  Within a reachable module, each route
                                  requires a specific capability
                                  (common/module_capabilities.required_capability);
                                  anything not individually classified there
                                  requires full_control.
                                  /api/download-package/*, /api/download-desktop/*
                                  and everything under the "admin" blueprint
                                  is always blocked for non-admins, full_control
                                  modules included.
"""

from flask import request, redirect, url_for, jsonify, render_template

from common.utils.auth import current_user, module_allowed, module_has_capability, ALL_MODULE_IDS
from common.utils.site_status import load_site_status, DEFAULT_MESSAGES
from common.module_capabilities import required_capability
from common.home_tiles import HOME_TILES

# Endpoints reachable without being logged in at all.
PUBLIC_ENDPOINTS = {
    "auth.login",
    "auth.logout",
    "auth.signup",
    "auth.forgot_password",
    "auth.brand_asset",
}

# request.blueprint's registered name doesn't always match the module id
# used in common/home_tiles.py + data/users.json "module_access" — only
# excel_merge's blueprint is misnamed today, but this map is the single
# place to patch if another module's Blueprint(...) name ever drifts.
BLUEPRINT_TO_MODULE_ID = {
    "excel_merge_bp": "excel_merge",
    # Incident closure is a Gantt sub-feature (triggered only from the Gantt
    # page's resolve flow, never navigated to on its own) — gate it on the
    # same "gantt" module_access grant rather than introducing a whole new
    # module_access entry that every existing user would need to be given.
    "incident_closure": "gantt",
}

# Endpoints any authenticated user (any role) may always write to, without a
# module_access grant — each one only ever touches that caller's own
# per-user data (see common/utils/preferences.py's "home_<username>" key),
# never shared/global state, so no module-level capability applies.
SELF_SCOPED_WRITE_ENDPOINTS = {
    "save_home_preferences_route",
    "account.change_password",
    "account.update_profile",
    "account.upload_avatar",
    "account.delete_avatar",
    "account.heartbeat",
    "account.notification_subscription",
}


def _wants_json():
    return (
        request.path.startswith("/api/")
        or request.accept_mimetypes.best == "application/json"
        or request.headers.get("X-Requested-With") == "XMLHttpRequest"
    )


def _site_down_response(site_status):
    status = site_status["status"]  # "offline" or "maintenance"
    message = site_status.get("message") or DEFAULT_MESSAGES.get(status, "")

    if _wants_json():
        return jsonify({"error": message, "site_status": status}), 503
    return render_template(
        "site_down.html", status=status, message=message,
        maintenance_end_at=site_status.get("maintenance_end_at"),
    ), 503


def register_access_control(app):
    @app.before_request
    def _enforce_login_and_role():
        endpoint = request.endpoint or ""
        blueprint = request.blueprint or ""

        if endpoint in PUBLIC_ENDPOINTS:
            return None
        if endpoint.endswith(".static"):
            return None

        user = current_user()

        # ── Site-wide offline / scheduled-maintenance gate ──────────
        # Server process keeps running; admins keep full access (so they can
        # flip it back via Process Monitor) — everyone else sees the
        # down/maintenance page instead of whatever they asked for.
        site_status = load_site_status()
        if site_status["status"] != "online" and not (user and user["role"] == "admin"):
            return _site_down_response(site_status)

        if not user:
            if _wants_json():
                return jsonify({"error": "Not authenticated"}), 401
            return redirect(url_for("auth.login", next=request.path))

        if user["role"] == "admin":
            return None

        # ── Viewer restrictions ──────────────────────────────────
        if blueprint == "admin" or endpoint in ("download_module_package", "download_desktop_app"):
            return jsonify({"error": "This section is admin-only."}), 403

        # Blueprints that aren't in ALL_MODULE_IDS (help pages, none-module
        # top-level app.py routes where request.blueprint is "") aren't
        # gated on module_access at all — but they still can't be written
        # to by a non-admin (no module to grant capabilities on).
        module_id = BLUEPRINT_TO_MODULE_ID.get(blueprint, blueprint)
        is_real_module = module_id in ALL_MODULE_IDS

        if not is_real_module:
            if endpoint in SELF_SCOPED_WRITE_ENDPOINTS:
                return None
            if request.method not in ("GET", "HEAD", "OPTIONS"):
                return jsonify({"error": "Your account is read-only and cannot make this change."}), 403
            return None

        if not module_allowed(user, module_id):
            if _wants_json():
                return jsonify({"error": "You don't have access to this module. Ask your admin to grant it."}), 403
            return redirect(url_for("home"))

        needed = required_capability(endpoint, request.method)
        if not module_has_capability(user, module_id, needed):
            return jsonify({"error": "Your account doesn't have permission to do that in this module."}), 403

        return None

    @app.context_processor
    def _inject_current_user():
        blueprint = request.blueprint or ""
        module_id = BLUEPRINT_TO_MODULE_ID.get(blueprint, blueprint)
        user = current_user()
        return {
            "current_user": user,
            "current_module_id": module_id if module_id in ALL_MODULE_IDS else None,
            "waffle_quick_launch_tiles": _waffle_quick_launch_tiles(user),
            "waffle_favorite_tiles": _waffle_favorite_tiles(user),
        }


def _load_home_prefs(user):
    from common.utils.preferences import load_preferences
    return load_preferences(f"home_{user['username']}", {"favorites": [], "quick_launch": [], "hidden": []})


def _waffle_quick_launch_tiles(user):
    """Same Quick Launch selection logic as the home page (tile.quick_launch
    or user-pinned via preferences.quick_launch, minus hidden, minus
    module_access) — reused here so the waffle menu's Quick Launch section
    always matches what that user sees on the home page. Runs on every
    request (context processor), so keep it cheap — a single small per-user
    JSON read."""
    if not user:
        return []
    prefs = _load_home_prefs(user)
    quick_launch_ids = prefs.get("quick_launch", [])
    hidden = prefs.get("hidden", [])
    is_admin = user["role"] == "admin"
    mods = user.get("module_access") or {}

    return [
        t for t in HOME_TILES
        if t["id"] not in hidden
        and (t.get("quick_launch") or t["id"] in quick_launch_ids)
        and (is_admin or t["id"] in mods)
    ]


def _waffle_favorite_tiles(user):
    """Tiles the user has starred (preferences.favorites), minus hidden,
    minus module_access — purely for the waffle menu's Favorites section;
    unlike quick_launch this never affects the home page's Quick Launch
    panel."""
    if not user:
        return []
    prefs = _load_home_prefs(user)
    favorites = prefs.get("favorites", [])
    hidden = prefs.get("hidden", [])
    is_admin = user["role"] == "admin"
    mods = user.get("module_access") or {}

    return [
        t for t in HOME_TILES
        if t["id"] not in hidden
        and t["id"] in favorites
        and (is_admin or t["id"] in mods)
    ]
