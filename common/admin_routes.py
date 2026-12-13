"""
common/admin_routes.py
========================
Admin console: manage user accounts (role, module access, suspend/delete,
unlock), signup/invite-code settings, and the recent login audit log.

Every route here is admin-only. That's enforced centrally in
common/access_control.py (any endpoint under the "admin" blueprint is
blocked for non-admins, GET included) — not repeated per-route here.
"""

import os
import csv
import io
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, render_template, request, jsonify, Response

from common.utils.auth import (
    load_users, save_users, hash_password, current_user, create_user,
    VALID_ROLES, ALL_MODULE_IDS, MODULE_CAPABILITIES, is_locked_out, clear_lockout,
    read_recent_audit, load_auth_settings, save_auth_settings, generate_invite_code,
    _sync_temp_grants, TEMP_FULL_CONTROL_DURATION, presence_status,
)
from common.home_tiles import HOME_TILES
from common.config import ENV
from common.utils.role_defaults import (
    load_role_defaults, save_role_defaults, get_role_default, seed_home_preferences_for_role,
)
from common.utils.process_monitor import list_platform_processes, kill_process
from common.utils.site_status import (
    load_site_status, load_site_status_history, save_site_status, VALID_STATUSES,
)
from common.utils.host_status import get_host_status
from common.utils.preferences import load_preferences, save_preferences
from common.utils.monitoring_entities import load_monitoring_entities, save_monitoring_entities
from common.utils.directory_preferences import (
    DIRECTORY_DEFINITIONS, load_directory_preferences, save_directory_preferences,
)
from common.utils.brand_settings import (
    load_brand_settings, save_brand_settings, save_brand_asset, find_brand_asset,
)
from common.tracker_timing_preferences import (
    TRACKER_TIMINGS,
    load_tracker_timings,
    save_tracker_timings,
)
from common.logger import (setup_logger, get_logger_level, set_logger_level,
                           LOGGER_LEVELS, MANAGED_LOGGER_MODULES)
from common.utils import log_reader, env_registry
from common.utils.report_naming import report_timestamp
from windchill_monitoring.module.windchill_credentials import (
    CREDENTIAL_SITES,
    create_credential_site,
    credential_statuses,
    credential_sites,
    delete_credential_site,
    delete_site_credentials,
    load_site_credentials,
    save_site_label,
    save_site_url,
    save_site_credentials,
)

logger = setup_logger("admin")

admin_bp = Blueprint("admin", __name__, template_folder=os.path.join(os.path.dirname(__file__), "templates"))

# env_data_sync and release_manager (HOME_TILES category "Admin") already
# hard-check is_admin() in every one of their own routes and are left
# permanently full_control-only in module_capabilities.py — granting them
# to a viewer via module_access would be a no-op. Excluding them here too
# is just so the admin console doesn't misleadingly offer to grant modules
# that can never actually work for a non-admin account.
GRANTABLE_HOME_TILES = [t for t in HOME_TILES if t["category"] != "Admin"]
NON_GRANTABLE_MODULE_IDS = {t["id"] for t in HOME_TILES if t["category"] == "Admin"}


@admin_bp.route("/admin/preferences")
def admin_preferences_page():
    """Admin-only management hub. Individual tools remain separate views so
    the workspace never mixes unrelated controls on one long page."""
    return render_template("admin_preferences.html")


@admin_bp.route("/admin/cross-link-preview")
def admin_cross_link_preview_page():
    from search.module.cross_link_preferences import get_cross_link_preferences
    return render_template(
        "admin_cross_link_preview.html",
        preferences=get_cross_link_preferences(),
        admin_view="cross_link_preview",
        admin_title="Cross-link Preview & Export",
    )


@admin_bp.route("/admin/servicenow-attachments")
def admin_servicenow_attachments_page():
    from search.module.servicenow_attachment_preferences import get_attachment_preferences
    return render_template(
        "admin_servicenow_attachments.html",
        preferences=get_attachment_preferences(),
        admin_view="servicenow_attachments",
        admin_title="ServiceNow Attachments",
    )


@admin_bp.route("/api/admin/servicenow-attachments", methods=["GET", "POST"])
def admin_servicenow_attachment_preferences():
    from search.module.servicenow_attachment_preferences import (
        get_attachment_preferences, update_attachment_preferences,
    )
    if request.method == "GET":
        return jsonify({"preferences": get_attachment_preferences()})
    try:
        saved = update_attachment_preferences(request.get_json(silent=True) or {})
    except (ValueError, OSError) as exc:
        return jsonify({"error": str(exc)}), 400
    logger.info("ServiceNow attachment preferences updated by %s", (current_user() or {}).get("username", "admin"))
    return jsonify({"success": True, "preferences": saved})


@admin_bp.route("/api/admin/cross-link-preview", methods=["GET", "POST"])
def admin_cross_link_preview_preferences():
    from search.module.cross_link_preferences import (
        get_cross_link_preferences, update_cross_link_preferences,
    )
    if request.method == "GET":
        return jsonify({"preferences": get_cross_link_preferences()})
    try:
        saved = update_cross_link_preferences(request.get_json(silent=True) or {})
    except (ValueError, OSError) as exc:
        return jsonify({"error": str(exc)}), 400
    logger.info("Cross-link preview preferences updated by %s", (current_user() or {}).get("username", "admin"))
    return jsonify({"success": True, "preferences": saved})


@admin_bp.route("/admin/monitoring-entities")
def admin_monitoring_entities_page():
    return render_template("admin_monitoring_entities.html", admin_view="monitoring_entities",
                           admin_title="Monitoring Names")


@admin_bp.route("/api/admin/monitoring-entities", methods=["GET", "POST"])
def admin_monitoring_entities():
    from operations_center.module.ops_server_mapping import get_server_map_entries, save_server_map_entries
    if request.method == "GET":
        result = load_monitoring_entities()
        result["servers"] = get_server_map_entries()
        return jsonify({"entities": result})
    data = request.get_json(silent=True) or {}
    try:
        saved = save_monitoring_entities(data)
        saved["servers"] = save_server_map_entries(data.get("servers", []))
    except (TypeError, ValueError, OSError) as exc:
        return jsonify({"error": str(exc)}), 400
    logger.info("Monitoring names updated by %s", (current_user() or {}).get("username", "admin"))
    return jsonify({"success": True, "entities": saved})


@admin_bp.route("/admin/directories")
def admin_directories_page():
    return render_template("admin_directories.html", admin_view="directories",
                           admin_title="Download & Backup Directories")


@admin_bp.route("/api/admin/directories", methods=["GET", "POST"])
def admin_directories():
    if request.method == "GET":
        return jsonify({"directories": load_directory_preferences(),
                        "definitions": DIRECTORY_DEFINITIONS})
    data = request.get_json(silent=True) or {}
    try:
        saved = save_directory_preferences(data.get("directories", data))
    except (TypeError, ValueError, OSError) as exc:
        return jsonify({"error": str(exc)}), 400
    logger.info("Storage directories updated by %s",
                (current_user() or {}).get("username", "admin"))
    return jsonify({"success": True, "directories": saved})


@admin_bp.route("/admin/brand-studio")
def admin_brand_studio_page():
    return render_template("admin_brand_studio.html", admin_view="brand_studio",
                           admin_title="Brand Studio")


@admin_bp.route("/api/admin/brand-studio", methods=["GET", "POST"])
def admin_brand_studio_settings():
    if request.method == "GET":
        return jsonify({"settings": load_brand_settings(),
                        "has_logo": bool(find_brand_asset("logo")),
                        "has_icon": bool(find_brand_asset("icon"))})
    settings = save_brand_settings(request.get_json(silent=True) or {})
    logger.info("Brand Studio text updated by %s", (current_user() or {}).get("username", "admin"))
    return jsonify({"success": True, "settings": settings})


@admin_bp.route("/api/admin/brand-studio/asset/<kind>", methods=["POST"])
def admin_brand_studio_asset(kind):
    upload = request.files.get("asset")
    if not upload or not upload.filename:
        return jsonify({"error": "Choose an image to upload."}), 400
    if request.content_length and request.content_length > 2 * 1024 * 1024:
        return jsonify({"error": "Brand images must be smaller than 2 MB."}), 413
    if not (upload.mimetype or "").startswith("image/"):
        return jsonify({"error": "The selected file is not an image."}), 400
    try:
        save_brand_asset(kind, upload)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    logger.info("Brand Studio %s updated by %s", kind, (current_user() or {}).get("username", "admin"))
    return jsonify({"success": True, "url": f"/brand-assets/{kind}?v={int(datetime.now().timestamp())}"})


@admin_bp.route("/admin/environment-variables")
def admin_environment_variables_page():
    return render_template("admin_environment_variables.html")


@admin_bp.route("/api/admin/environment-variables")
def admin_environment_variables():
    scope = request.args.get("scope", "project")
    module = request.args.get("module")
    rows = (env_registry.get_module_vars(module)
            if scope == "module" and module
            else env_registry.get_project_vars())
    modules = [{"id": item["id"], "label": item["label"]}
               for item in log_reader.discover_modules()]
    return jsonify({
        "scope": scope,
        "module": module,
        "modules": modules,
        "rows": rows,
        "os_environment": env_registry.get_os_environment(),
        "restart_required_note": env_registry.RESTART_REQUIRED_NOTE,
    })


@admin_bp.route("/admin/logs")
def admin_logs_page():
    return render_template("admin_logs.html", admin_view="logs", admin_title="Platform Logs")


@admin_bp.route("/api/admin/logs/modules")
def admin_log_modules():
    modules = [{"id": m["id"], "label": m["label"],
                "configurable": m["id"] in MANAGED_LOGGER_MODULES,
                "level": get_logger_level(m["id"])}
               for m in log_reader.discover_modules()]
    return jsonify({"modules": modules, "levels": list(LOGGER_LEVELS),
                    "default_level": "ERROR"})


@admin_bp.route("/api/admin/logs/events")
def admin_log_events():
    try:
        limit = min(max(int(request.args.get("limit", 500)), 1), 2000)
        offset = max(int(request.args.get("offset", 0)), 0)
    except (TypeError, ValueError):
        return jsonify({"error": "limit and offset must be integers."}), 400
    events, total = log_reader.query_events(
        modules=request.args.getlist("module") or None,
        levels=request.args.getlist("level") or None,
        q=request.args.get("q") or None,
        start=request.args.get("start") or None,
        end=request.args.get("end") or None,
        include_archived=request.args.get("include_archived") == "1",
        limit=limit, offset=offset,
    )
    return jsonify({"events": events, "total": total})


@admin_bp.route("/api/admin/logs/download")
def admin_log_download():
    args = request.args
    params = dict(
        modules=args.getlist("module") or None,
        levels=args.getlist("level") or None,
        q=args.get("q") or None,
        start=args.get("start") or None,
        end=args.get("end") or None,
        include_archived=args.get("include_archived") == "1",
    )
    events, _ = log_reader.query_events(**params, limit=50000, offset=0)
    fmt = args.get("format", "csv").lower()
    selected_modules = args.getlist("module")
    module_part = selected_modules[0] if len(selected_modules) == 1 else (
        "all_modules" if not selected_modules else "multiple_modules"
    )
    module_part = re.sub(r"[^a-z0-9_-]+", "_", module_part.lower()).strip("_")
    timestamp = report_timestamp()
    filename_base = f"platform_logs_{module_part}_{ENV.lower()}_{timestamp}"
    if fmt == "txt":
        body = "\n".join(
            f'{e["ts"]} [{e["level"]:<8}] {e["module"]} '
            f'[{e["user"]}@{e["host"]}] — {e["message"]}' for e in events
        )
        return Response(body.encode("utf-8-sig"), mimetype="text/plain", headers={
            "Content-Disposition": f"attachment; filename={filename_base}.txt"
        })
    if fmt != "csv":
        return jsonify({"error": "format must be csv or txt."}), 400
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Timestamp", "Level", "Module", "User", "Machine", "Message"])
    for event in events:
        writer.writerow([event["ts"], event["level"], event["module"],
                         event["user"], event["host"], event["message"]])
    return Response(buf.getvalue().encode("utf-8-sig"), mimetype="text/csv", headers={
        "Content-Disposition": f"attachment; filename={filename_base}.csv"
    })


@admin_bp.route("/api/admin/logs/logger-level", methods=["POST"])
def admin_set_logger_level():
    data = request.get_json(silent=True) or {}
    module_name = str(data.get("module") or "").strip()
    if module_name not in MANAGED_LOGGER_MODULES:
        return jsonify({"error": "Logger control is only enabled for trial modules."}), 400
    try:
        level = set_logger_level(module_name, data.get("level") or "")
    except (ValueError, OSError) as exc:
        return jsonify({"error": str(exc)}), 400
    actor = (current_user() or {}).get("username", "admin")
    logger.error("Logger recording level changed by %s: %s -> %s", actor, module_name, level)
    return jsonify({"success": True, "module": module_name, "level": level})


ADMIN_PREFERENCE_CATEGORIES = {
    "access-security": "Access & security",
    "automation-communication": "Automation & communication",
    "platform-health": "Platform health",
    "environment-releases": "Environment & releases",
}


@admin_bp.route("/admin/preferences/<category>")
def admin_preferences_category_page(category):
    category_title = ADMIN_PREFERENCE_CATEGORIES.get(category)
    if not category_title:
        return jsonify({"error": "Unknown admin preference category."}), 404
    return render_template("admin_preferences.html", category_view=category,
                           category_title=category_title)


@admin_bp.route("/admin/users")
def admin_users_page():
    return render_template("admin_users.html", modules=GRANTABLE_HOME_TILES,
                           admin_view="accounts", admin_title="Accounts")


@admin_bp.route("/admin/role-defaults")
def admin_role_defaults_page():
    return render_template("admin_users.html", modules=GRANTABLE_HOME_TILES,
                           admin_view="role_defaults", admin_title="Role Defaults / ACL")


def _user_summary(username, info):
    home_preferences = load_preferences(
        f"home_{username}",
        {"favorites": [], "quick_launch": [], "hidden": [], "highlighted_tile": None},
    )
    return {
        "username": username,
        "display_name": info.get("display_name", username),
        "role": info.get("role"),
        "active": info.get("active", True),
        "module_access": info.get("module_access", {}),
        "temp_grants": info.get("temp_grants", {}),
        "created_at": info.get("created_at"),
        "created_by": info.get("created_by"),
        "locked_until": is_locked_out(username),
        "avatar": info.get("avatar"),
        "presence": presence_status(info.get("last_active")),
        "highlighted_tile": home_preferences.get("highlighted_tile"),
    }


@admin_bp.route("/api/admin/users", methods=["GET"])
def list_users():
    users = load_users()
    summaries = [_user_summary(u, info) for u, info in users.items()]
    summaries.sort(key=lambda u: u.get("created_at") or "", reverse=True)
    return jsonify({"users": summaries, "modules": [{"id": t["id"], "title": t["title"]} for t in GRANTABLE_HOME_TILES]})


@admin_bp.route("/api/admin/users", methods=["POST"])
def create_user_account():
    """Direct account creation (no invite code / self sign-up flow) —
    lands the new account on that role's current Role Defaults, same as
    self sign-up does for viewer (common/auth_routes.py's signup())."""
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    display_name = (data.get("display_name") or "").strip()
    role = data.get("role") or "viewer"

    if role not in VALID_ROLES:
        return jsonify({"error": f"Invalid role. Must be one of {VALID_ROLES}."}), 400
    if len(password) < 4:
        return jsonify({"error": "Password must be at least 4 characters."}), 400

    try:
        role_default = get_role_default(role)
        user = create_user(
            username, password, role=role,
            display_name=display_name or username,
            module_access=role_default["module_access"],
            created_by=(current_user() or {}).get("username", "admin"),
        )
        seed_home_preferences_for_role(username, role)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    return jsonify({"success": True, "user": _user_summary(username, user)})


@admin_bp.route("/api/admin/presence", methods=["GET"])
def list_presence():
    """Lightweight companion to /api/admin/users, polled on its own faster
    interval so the online/away dots can refresh without re-rendering the
    whole accounts table (which would blow away any in-progress role/module
    edits an admin has mid-click)."""
    users = load_users()
    return jsonify({u: presence_status(info.get("last_active")) for u, info in users.items()})


@admin_bp.route("/api/admin/users/<username>/role", methods=["POST"])
def update_role(username):
    role = (request.get_json(silent=True) or {}).get("role")
    if role not in VALID_ROLES:
        return jsonify({"error": f"Invalid role. Must be one of {VALID_ROLES}."}), 400

    users = load_users()
    if username not in users:
        return jsonify({"error": "No such user."}), 404
    if username == current_user()["username"] and role != "admin":
        return jsonify({"error": "You cannot demote your own account."}), 400

    old_role = users[username].get("role")
    users[username]["role"] = role
    if role == "admin":
        users[username]["module_access"] = {m: ["full_control"] for m in ALL_MODULE_IDS}
        users[username]["temp_grants"] = {}
    elif old_role == "admin":
        # Coming from admin (unrestricted) down to viewer — whatever
        # full_control entries are sitting in module_access were never
        # subject to the 60-minute rule while this account was admin, so
        # treat every one of them as a brand-new grant now (no known prior
        # viewer-level baseline to restore to, unlike a normal admin-console
        # checkbox grant — see _sync_temp_grants).
        expires_at = (datetime.now() + TEMP_FULL_CONTROL_DURATION).isoformat(timespec="seconds")
        users[username]["temp_grants"] = {
            m: {"expires_at": expires_at, "restore_to": []}
            for m, caps in (users[username].get("module_access") or {}).items()
            if "full_control" in caps
        }
    save_users(users)
    return jsonify({"success": True})


@admin_bp.route("/api/admin/users/<username>/modules", methods=["POST"])
def update_modules(username):
    module_access = (request.get_json(silent=True) or {}).get("module_access")
    if not isinstance(module_access, dict):
        return jsonify({"error": "module_access must be an object of {module_id: [capability, ...]}."}), 400

    cleaned = {}
    for m, caps in module_access.items():
        if m not in ALL_MODULE_IDS or m in NON_GRANTABLE_MODULE_IDS or not isinstance(caps, list):
            continue
        valid_caps = [c for c in caps if c in MODULE_CAPABILITIES]
        if valid_caps:
            cleaned[m] = valid_caps

    users = load_users()
    if username not in users:
        return jsonify({"error": "No such user."}), 404

    _sync_temp_grants(users[username], cleaned)
    users[username]["module_access"] = cleaned
    save_users(users)
    return jsonify({"success": True})


@admin_bp.route("/api/admin/users/<username>/highlighted-tile", methods=["POST"])
def update_highlighted_tile(username):
    users = load_users()
    if username not in users:
        return jsonify({"error": "No such user."}), 404

    highlighted_tile = (request.get_json(silent=True) or {}).get("highlighted_tile")
    if highlighted_tile is not None:
        if not isinstance(highlighted_tile, str) or highlighted_tile not in ALL_MODULE_IDS:
            return jsonify({"error": "highlighted_tile must be null or a valid module ID."}), 400

    save_preferences(f"home_{username}", {"highlighted_tile": highlighted_tile})
    return jsonify({"success": True, "highlighted_tile": highlighted_tile})


@admin_bp.route("/api/admin/users/<username>/active", methods=["POST"])
def update_active(username):
    active = (request.get_json(silent=True) or {}).get("active")
    if not isinstance(active, bool):
        return jsonify({"error": "active must be true/false."}), 400

    users = load_users()
    if username not in users:
        return jsonify({"error": "No such user."}), 404
    if username == current_user()["username"] and not active:
        return jsonify({"error": "You cannot suspend your own account."}), 400

    users[username]["active"] = active
    save_users(users)
    return jsonify({"success": True})


@admin_bp.route("/api/admin/users/<username>/password", methods=["POST"])
def reset_password(username):
    password = (request.get_json(silent=True) or {}).get("password") or ""
    if len(password) < 4:
        return jsonify({"error": "Password must be at least 4 characters."}), 400

    users = load_users()
    if username not in users:
        return jsonify({"error": "No such user."}), 404

    users[username]["password_hash"] = hash_password(password)
    save_users(users)
    return jsonify({"success": True})


@admin_bp.route("/api/admin/users/<username>/unlock", methods=["POST"])
def unlock_user(username):
    clear_lockout(username)
    return jsonify({"success": True})


@admin_bp.route("/api/admin/users/<username>", methods=["DELETE"])
def delete_user(username):
    users = load_users()
    if username not in users:
        return jsonify({"error": "No such user."}), 404
    if username == current_user()["username"]:
        return jsonify({"error": "You cannot delete your own account."}), 400

    del users[username]
    save_users(users)
    clear_lockout(username)
    return jsonify({"success": True})


@admin_bp.route("/api/admin/audit", methods=["GET"])
def audit_log():
    return jsonify({"entries": read_recent_audit(200)})


@admin_bp.route("/api/admin/signup-settings", methods=["GET"])
def get_signup_settings():
    return jsonify(load_auth_settings())


@admin_bp.route("/api/admin/signup-settings", methods=["POST"])
def update_signup_settings():
    data = request.get_json(silent=True) or {}
    settings = load_auth_settings()
    if "signup_enabled" in data:
        settings["signup_enabled"] = bool(data["signup_enabled"])
    if "notify_email" in data:
        settings["notify_email"] = (data["notify_email"] or "").strip()
    save_auth_settings(settings)
    return jsonify(settings)


@admin_bp.route("/api/admin/signup-settings/regenerate-code", methods=["POST"])
def regenerate_invite_code():
    settings = load_auth_settings()
    settings["invite_code"] = generate_invite_code()
    save_auth_settings(settings)
    return jsonify(settings)


# ── Role Defaults ────────────────────────────────────────────────────
# Applied automatically whenever an account is assigned that role for the
# first time — self sign-up always lands as "viewer" (common/auth_routes.py);
# see common/utils/role_defaults.py. Admin's own module_access defaults
# here are stored for consistency/record-keeping only — the admin role
# bypasses every module_access check outright (common/access_control.py),
# so editing them has no effect on what an admin can actually do.

@admin_bp.route("/api/admin/role-defaults", methods=["GET"])
def get_role_defaults():
    return jsonify({
        "defaults": load_role_defaults(),
        "modules": [{"id": t["id"], "title": t["title"], "category": t["category"]} for t in GRANTABLE_HOME_TILES],
    })


@admin_bp.route("/api/admin/role-defaults/<role>", methods=["POST"])
def update_role_defaults(role):
    if role not in VALID_ROLES:
        return jsonify({"error": f"Invalid role. Must be one of {VALID_ROLES}."}), 400

    data = request.get_json(silent=True) or {}

    module_access = data.get("module_access")
    if module_access is not None:
        if not isinstance(module_access, dict):
            return jsonify({"error": "module_access must be an object of {module_id: [capability, ...]}."}), 400
        cleaned = {}
        for m, caps in module_access.items():
            if m not in ALL_MODULE_IDS or m in NON_GRANTABLE_MODULE_IDS or not isinstance(caps, list):
                continue
            valid_caps = [c for c in caps if c in MODULE_CAPABILITIES]
            if valid_caps:
                cleaned[m] = valid_caps
        module_access = cleaned

    quick_launch_ids = data.get("quick_launch_ids")
    if quick_launch_ids is not None:
        if not isinstance(quick_launch_ids, list):
            return jsonify({"error": "quick_launch_ids must be a list."}), 400
        quick_launch_ids = [m for m in quick_launch_ids if m in ALL_MODULE_IDS]

    hidden_ids = data.get("hidden_ids")
    if hidden_ids is not None:
        if not isinstance(hidden_ids, list):
            return jsonify({"error": "hidden_ids must be a list."}), 400
        hidden_ids = [m for m in hidden_ids if m in ALL_MODULE_IDS]

    highlighted_tile_id_supplied = "highlighted_tile_id" in data
    highlighted_tile_id = data.get("highlighted_tile_id")
    if highlighted_tile_id_supplied and highlighted_tile_id is not None:
        if not isinstance(highlighted_tile_id, str) or highlighted_tile_id not in ALL_MODULE_IDS:
            return jsonify({"error": "highlighted_tile_id must be null or a valid module ID."}), 400

    entry = save_role_defaults(role, module_access=module_access,
                                quick_launch_ids=quick_launch_ids, hidden_ids=hidden_ids,
                                highlighted_tile_id=highlighted_tile_id,
                                highlighted_tile_id_supplied=highlighted_tile_id_supplied)
    return jsonify({"success": True, "role": role, "defaults": entry})


# ── Process Monitor ──────────────────────────────────────────────────
# Read-only visibility + kill switch for this platform's OWN server
# processes across the 3 known environments only — see
# common/utils/process_monitor.py for the scoping guarantee.

@admin_bp.route("/admin/processes")
def admin_processes_page():
    return render_template("admin_processes.html", admin_view="processes", admin_title="Process Monitor")


@admin_bp.route("/admin/site-status")
def admin_site_status_page():
    return render_template("admin_processes.html", admin_view="site_status", admin_title="Site Status")


@admin_bp.route("/admin/host-id")
def admin_host_id_page():
    return render_template("admin_processes.html", admin_view="host_id", admin_title="Host ID")


@admin_bp.route("/api/admin/processes", methods=["GET"])
def api_list_processes():
    return jsonify({"processes": list_platform_processes()})


@admin_bp.route("/api/admin/processes/<int:pid>/kill", methods=["POST"])
def api_kill_process(pid):
    ok, message = kill_process(pid)
    actor = (current_user() or {}).get("username", "unknown")
    logger.info("Process kill requested by %s: PID %s -> %s", actor, pid, message)
    return jsonify({"success": ok, "message": message})


# ── Host ID ───────────────────────────────────────────────────────────
# Flags when this machine's live LAN IP has drifted out of the fallback
# list baked into the standalone desktop clients — see
# common/utils/host_status.py.

@admin_bp.route("/api/admin/host-status", methods=["GET"])
def api_host_status():
    return jsonify(get_host_status())


# ── Site Status ──────────────────────────────────────────────────────
# App-wide "online / offline / scheduled maintenance" switch — see
# common/utils/site_status.py and common/access_control.py's site-down gate.
# Lives on the Process Monitor page: the server keeps running either way,
# this just controls whether non-admins can reach it.

@admin_bp.route("/api/admin/site-status", methods=["GET"])
def api_get_site_status():
    status = load_site_status()
    status["history"] = load_site_status_history(limit=50)
    return jsonify(status)


@admin_bp.route("/api/admin/site-status", methods=["POST"])
def api_update_site_status():
    data = request.get_json(silent=True) or {}
    status = data.get("status")
    if status not in VALID_STATUSES:
        return jsonify({"error": f"Invalid status. Must be one of {VALID_STATUSES}."}), 400

    maintenance_end_at = None
    maintenance_timezone = None
    if status == "maintenance":
        stop_background_work = data.get("stop_background_work", False)
        if type(stop_background_work) is not bool:
            return jsonify({"error": "stop_background_work must be true/false."}), 400
        maintenance_timezone = data.get("maintenance_timezone") or "Asia/Kolkata"
        try:
            local_end = datetime.fromisoformat(str(data.get("maintenance_end_at") or ""))
            if local_end.tzinfo is not None:
                maintenance_end_at = local_end.astimezone(timezone.utc).isoformat()
            else:
                maintenance_end_at = local_end.replace(
                    tzinfo=ZoneInfo(maintenance_timezone)
                ).astimezone(timezone.utc).isoformat()
        except (ValueError, TypeError, KeyError):
            return jsonify({"error": "Enter a valid future maintenance end date, time, and timezone."}), 400

    actor = (current_user() or {}).get("username", "unknown")
    try:
        entry = save_site_status(
            status, data.get("message", ""), updated_by=actor,
            maintenance_end_at=maintenance_end_at,
            maintenance_timezone=maintenance_timezone,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    stopped = None
    restored = None
    if status == "maintenance" and stop_background_work:
        # Persist the same master switches exposed by the Automations and
        # Notification Controls pages. This is intentionally opt-in: some
        # maintenance windows only concern the web UI and still need data
        # collection to continue in the background.
        from notification_controls.routes import (
            load_alert_master, load_central_alert_schedule,
            save_alert_master, save_central_alert_schedule,
        )
        from common.automation_health import load_email_settings, save_email_settings

        # Snapshot the effective master controls once. Re-saving maintenance
        # must not replace the original values with the temporary false state.
        snapshot_store = load_preferences("site_background_state", {})
        if not snapshot_store.get("pending_restore"):
            save_preferences("site_background_state", {
                "pending_restore": True,
                "snapshot": {
                    "automations": {
                        module_key: load_preferences(
                            module_key, _automation_defaults(module_key)
                        ).get("automation", {}).get("master_enabled", True)
                        for module_key in AUTOMATION_MODULES
                    },
                    "alert_master": load_alert_master(),
                    "freshness_schedule": load_central_alert_schedule(),
                    "health_email": load_email_settings(),
                },
            })

        for module_key in AUTOMATION_MODULES:
            save_preferences(module_key, {"automation": {"master_enabled": False}})

        alert_master = load_alert_master()
        alert_master["enabled"] = False
        save_alert_master(alert_master)

        freshness_schedule = load_central_alert_schedule()
        freshness_schedule["enabled"] = False
        save_central_alert_schedule(freshness_schedule)

        health_email = load_email_settings()
        health_email["enabled"] = False
        save_email_settings(health_email)

        stopped = {
            "automations": list(AUTOMATION_MODULES),
            "email_alerts": ["central_alerts", "automation_health"],
        }
        logger.info("Maintenance background work stopped by %s: %s", actor, stopped)
    elif status == "online":
        snapshot_store = load_preferences("site_background_state", {})
        snapshot = snapshot_store.get("snapshot") or {}
        if snapshot_store.get("pending_restore") and snapshot:
            from notification_controls.routes import save_alert_master, save_central_alert_schedule
            from common.automation_health import save_email_settings

            restored_automations = []
            for module_key, enabled in (snapshot.get("automations") or {}).items():
                if module_key in AUTOMATION_MODULES and type(enabled) is bool:
                    save_preferences(module_key, {"automation": {"master_enabled": enabled}})
                    restored_automations.append(module_key)
            if isinstance(snapshot.get("alert_master"), dict):
                save_alert_master(snapshot["alert_master"])
            if isinstance(snapshot.get("freshness_schedule"), dict):
                save_central_alert_schedule(snapshot["freshness_schedule"])
            if isinstance(snapshot.get("health_email"), dict):
                save_email_settings(snapshot["health_email"])
            save_preferences("site_background_state", {
                "pending_restore": False,
                "snapshot": {},
            })
            restored = {
                "automations": restored_automations,
                "email_alerts": ["central_alerts", "automation_health"],
            }
            logger.info("Pre-maintenance background settings restored by %s: %s", actor, restored)
    logger.info("Site status changed by %s -> %s", actor, status)
    if stopped:
        entry["stopped"] = stopped
    if restored:
        entry["restored"] = restored
    return jsonify(entry)


# ── Automations ───────────────────────────────────────────────────────
# Central, cross-module list of every scheduled live-data automation
# (Selenium/Outlook/API collectors), each individually switchable, so an
# admin doesn't have to open Windchill Monitoring's or Operations Center's
# own Settings tab separately to see or change what's running. This reads
# and writes the SAME "wm"/"ops" preference stores each module's own
# Settings tab already uses (common/utils/preferences.py) — there's no
# separate storage here, so a change made from either place is immediately
# visible in the other.
#
# The tracker keys/labels/sequence below intentionally duplicate (rather
# than import) windchill_monitoring/windchill_routes.py's WM_DEFAULTS and
# operations_center/operations_center_routes.py's OPS_DEFAULTS: importing
# either would drag this lightweight admin blueprint through those modules'
# own Selenium/Outlook-heavy import chains for no benefit — this page only
# ever needs the tracker keys/labels/default shape, not the scrapers
# themselves. Keep this list in sync with those two DEFAULTS dicts (and
# with WM_TRACKER_LABELS/OPS_TRACKER_LABELS in each module's own JS) if a
# tracker is ever added, renamed, or removed.
AUTOMATION_MODULES = {
    "wm": {
        "title": "Windchill Monitoring",
        # (key, label, default interval_minutes) — interval default must
        # match windchill_routes.py's WM_DEFAULTS exactly, or a tracker
        # never saved to wm_preferences.json yet would display the wrong
        # "every N min" here even though it's harmless in practice (the
        # actual server cadence is wm_scheduler.py's single shared hourly
        # tick, not a real per-tracker timer — see its module docstring).
        # Execution order matches the server-side scheduler's real order
        # (wm_scheduler.py's _check_and_run / windchill_routes.py's
        # run_automation_api Step 1/7..7/7) — shown in this same order so
        # the admin console reflects the real sequence, not just a list.
        "sequence": [
            ("transactions",         "1. Transaction List (Failures)",   60),
            ("wvs",                  "2. WVS Jobs Queue",                60),
            ("worker",               "3. Authoring App + Worker Statistics", 60),
            ("wvs_history_download", "4. WVS Job History Download (23:50 CET/CEST)", 1440),
            ("cadadmin",             "5. Cadadmin Checked-Out Objects", 120),
            ("change_report",        "5. Failed ESI Transaction",      360),
            ("distribution_targets", "6. Pending ESI transaction",     360),
            ("onr_doc",              "7. ONR Document History",         360),
        ],
    },
    "ops": {
        "title": "Operations Center",
        # Only "support" and "failure" actually run on a server-side
        # schedule today (ops_scheduler.py) — "incident"/"azure"/"ptc" are
        # listed too so their enabled flag (used elsewhere in the module)
        # can be seen/controlled from the same place, but toggling them has
        # no separate background job to start/stop.
        "sequence": [
            ("support",  "Support Emails",       60),
            ("failure",  "PROD Failures",         60),
            ("incident", "SNOW Incidents",        60),
            ("azure",    "Azure Bugs & Stories",  60),
            ("ptc",      "PTC Cases",             60),
        ],
    },
    "search": {
        "title": "Search",
        "sequence": [
            ("unified_index", "Unified Data Rebuild", 60),
        ],
    },
    "dcn": {
        "title": "DCN Analytics",
        "schedule_type": "fixed",
        "sequence": [
            ("yesterday", "DCN Yesterday", 0),
            ("full_range", "DCN Full Range", 0),
        ],
    },
}

WVS_AUTOMATION_CATEGORIES = (
    ("ready", "Ready Jobs"),
    ("executing", "Executing Jobs"),
    ("failed", "Failed Jobs"),
)
FIXED_DAILY_TRACKERS = {("wm", "wvs_history_download")}


def _automation_defaults(module_key):
    """Minimal automation.trackers default shape for load_preferences()'s
    deep-merge — just enough that a tracker never added to that module's
    own saved preferences.json yet (e.g. a newer tracker on an older save)
    still shows up here with sane defaults instead of being silently
    missing from the list."""
    if module_key == "dcn":
        return {"automation": {"master_enabled": True, "order": ["yesterday", "full_range"], "jobs": {
            "yesterday": {"enabled": True, "trigger_hour": 16, "trigger_minute": 0},
            "full_range": {"enabled": True, "trigger_hour": 16, "trigger_minute": 0, "trigger_day": 1},
        }}}
    trackers = {key: {"enabled": True, "interval_minutes": interval, "start_time_ist": "00:00", "paused_until": None}
                for key, _, interval in AUTOMATION_MODULES[module_key]["sequence"]}
    if module_key == "wm":
        trackers["wvs"]["categories"] = {key: True for key, _ in WVS_AUTOMATION_CATEGORIES}
    return {"automation": {"master_enabled": True, "order": list(trackers), "trackers": trackers}}


@admin_bp.route("/admin/automations")
def admin_automations_page():
    return render_template("admin_automations.html", admin_view="automations", admin_title="Automations")


@admin_bp.route("/admin/credentials")
def admin_credentials_page():
    return render_template("admin_automations.html", admin_view="credentials", admin_title="Credentials")


@admin_bp.route("/admin/tracker-timings")
def admin_tracker_timings_page():
    return render_template(
        "admin_automations.html",
        admin_view="tracker_timings",
        admin_title="Tracker Delays",
    )


@admin_bp.route("/api/admin/tracker-timings", methods=["GET"])
def get_admin_tracker_timings():
    return jsonify({"timings": load_tracker_timings(), "defaults": TRACKER_TIMINGS})


@admin_bp.route("/api/admin/tracker-timings", methods=["POST"])
def update_admin_tracker_timings():
    data = request.get_json(silent=True) or {}
    try:
        saved = save_tracker_timings(data.get("timings", data))
    except (TypeError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400
    actor = (current_user() or {}).get("username", "unknown")
    logger.info("Tracker timing preferences updated by %s", actor)
    return jsonify({"success": True, "timings": saved})


@admin_bp.route("/api/admin/edge-credentials", methods=["GET"])
def get_edge_credentials():
    return jsonify({"credentials": credential_statuses()})


@admin_bp.route("/api/admin/edge-credentials", methods=["POST"])
def create_edge_credential():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    url = (data.get("url") or "").strip()
    label = (data.get("label") or "").strip()
    if not label or not url or not username or not password:
        return jsonify({"error": "Name, URL, username, and password are required."}), 400
    site = None
    try:
        site = create_credential_site(label, url)
        save_site_credentials(site, username, password)
    except (RuntimeError, ValueError) as exc:
        if site:
            try:
                delete_credential_site(site)
            except (RuntimeError, ValueError):
                pass
        return jsonify({"error": str(exc)}), 400
    logger.info("Edge automation credential created for %s by %s", site, current_user()["username"])
    return jsonify({"success": True, "key": site}), 201


@admin_bp.route("/api/admin/edge-credentials/<site>", methods=["PUT"])
def put_edge_credentials(site):
    if site not in credential_sites():
        return jsonify({"error": "Unknown credential site."}), 404
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    url = (data.get("url") or "").strip()
    label = (data.get("label") or "").strip()
    if not label or not url:
        return jsonify({"error": "Name and URL are required."}), 400
    existing = load_site_credentials(site)
    if password and not username:
        return jsonify({"error": "Username is required when changing the password."}), 400
    if not password and existing is None:
        return jsonify({"error": "Username and password are required for an unconfigured credential."}), 400
    if not password and existing and username != existing[0]:
        return jsonify({"error": "Enter the password to change the username."}), 400
    try:
        save_site_url(site, url)
        save_site_label(site, label)
        if password:
            save_site_credentials(site, username, password)
    except (RuntimeError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400
    logger.info("Edge automation credential updated for %s by %s", site, current_user()["username"])
    return jsonify({"success": True})


@admin_bp.route("/api/admin/edge-credentials/<site>", methods=["DELETE"])
def remove_edge_credentials(site):
    if site not in credential_sites():
        return jsonify({"error": "Unknown credential site."}), 404
    removed = (delete_site_credentials(site) if site in CREDENTIAL_SITES
               else delete_credential_site(site))
    logger.info("Edge automation credential removed for %s by %s", site, current_user()["username"])
    return jsonify({"success": True, "removed": removed})


@admin_bp.route("/api/admin/automations", methods=["GET"])
def api_list_automations():
    modules = []
    for module_key, meta in AUTOMATION_MODULES.items():
        prefs = load_preferences(module_key, _automation_defaults(module_key))
        automation = prefs.get("automation", {})
        trackers = automation.get("jobs" if module_key == "dcn" else "trackers", {})
        last_run = load_preferences(f"{module_key}_scheduler", {}).get("last_run")
        default_order = [key for key, _, _ in meta["sequence"]]
        saved_order = automation.get("order", [])
        order = [key for key in saved_order if key in default_order]
        order.extend(key for key in default_order if key not in order)
        sequence_by_key = {key: (label, interval) for key, label, interval in meta["sequence"]}
        display_label_by_key = {
            key: re.sub(r"^\d+\.\s*", "", label)
            for key, label, _ in meta["sequence"]
        }
        modules.append({
            "key": module_key,
            "title": meta["title"],
            "master_enabled": automation.get("master_enabled", True),
            "last_run": last_run,
            "schedule_type": meta.get("schedule_type", "interval"),
            "trackers": [
                {
                    "key": key,
                    "label": (
                        f"{position}. {display_label_by_key[key]}"
                        if module_key in {"ops", "wm"}
                        else sequence_by_key[key][0]
                    ),
                    "enabled": (trackers.get(key) or {}).get("enabled", True),
                    "interval_minutes": (trackers.get(key) or {}).get("interval_minutes", sequence_by_key[key][1]),
                    "start_time_ist": (trackers.get(key) or {}).get("start_time_ist", "00:00"),
                    "start_time_eu": (trackers.get(key) or {}).get("start_time_eu", "23:50"),
                    "fixed_daily": (module_key, key) in FIXED_DAILY_TRACKERS,
                    "trigger_hour": (trackers.get(key) or {}).get("trigger_hour", 16),
                    "trigger_minute": (trackers.get(key) or {}).get("trigger_minute", 0),
                    "trigger_day": (trackers.get(key) or {}).get("trigger_day"),
                    "paused_until": (trackers.get(key) or {}).get("paused_until"),
                    "categories": ([
                        {
                            "key": category_key,
                            "label": category_label,
                            "enabled": (trackers.get(key) or {}).get("categories", {}).get(category_key, True),
                        }
                        for category_key, category_label in WVS_AUTOMATION_CATEGORIES
                    ] if module_key == "wm" and key == "wvs" else []),
                }
                for position, key in enumerate(order, start=1)
            ],
        })
    return jsonify({"modules": modules})


@admin_bp.route("/api/admin/automations/<module_key>/master", methods=["POST"])
def api_set_automation_master(module_key):
    if module_key not in AUTOMATION_MODULES:
        return jsonify({"error": f"Unknown module '{module_key}'."}), 404
    enabled = (request.get_json(silent=True) or {}).get("enabled")
    if not isinstance(enabled, bool):
        return jsonify({"error": "enabled must be true/false."}), 400

    save_preferences(module_key, {"automation": {"master_enabled": enabled}})
    actor = (current_user() or {}).get("username", "unknown")
    logger.info("Automations: %s changed %s master automation -> %s", actor, module_key, enabled)
    return jsonify({"success": True})


@admin_bp.route("/api/admin/automations/<module_key>/tracker/<tracker_key>", methods=["POST"])
def api_set_automation_tracker(module_key, tracker_key):
    if module_key not in AUTOMATION_MODULES:
        return jsonify({"error": f"Unknown module '{module_key}'."}), 404
    valid_keys = {key for key, _, _ in AUTOMATION_MODULES[module_key]["sequence"]}
    if tracker_key not in valid_keys:
        return jsonify({"error": f"Unknown tracker '{tracker_key}' for module '{module_key}'."}), 404
    data = request.get_json(silent=True) or {}
    enabled = data.get("enabled")
    if enabled is not None and not isinstance(enabled, bool):
        return jsonify({"error": "enabled must be true/false."}), 400
    update = {}
    if enabled is not None:
        update["enabled"] = enabled
    if module_key == "dcn":
        try:
            update["trigger_hour"] = max(0, min(23, int(data["trigger_hour"])))
            update["trigger_minute"] = max(0, min(59, int(data.get("trigger_minute", 0))))
            if tracker_key == "full_range" and "trigger_day" in data:
                update["trigger_day"] = max(1, min(28, int(data["trigger_day"])))
        except (KeyError, TypeError, ValueError):
            if enabled is None:
                return jsonify({"error": "A valid scheduled hour is required."}), 400
        collection = "jobs"
    else:
        if "interval_minutes" in data:
            try:
                update["interval_minutes"] = max(1, int(data["interval_minutes"]))
            except (TypeError, ValueError):
                return jsonify({"error": "interval_minutes must be a positive integer."}), 400
        if "start_time_ist" in data:
            value = str(data["start_time_ist"])
            try:
                hour, minute = map(int, value.split(":"))
                if not (0 <= hour <= 23 and 0 <= minute <= 59): raise ValueError
            except (ValueError, TypeError):
                return jsonify({"error": "start_time_ist must be HH:MM."}), 400
            update["start_time_ist"] = value
        if "start_time_eu" in data:
            value = str(data["start_time_eu"])
            try:
                hour, minute = map(int, value.split(":"))
                if not (0 <= hour <= 23 and 0 <= minute <= 59): raise ValueError
            except (ValueError, TypeError):
                return jsonify({"error": "start_time_eu must be HH:MM."}), 400
            if (module_key, tracker_key) not in FIXED_DAILY_TRACKERS:
                return jsonify({"error": "A fixed Europe time is not supported for this tracker."}), 400
            update["start_time_eu"] = value
        if "categories" in data:
            if module_key != "wm" or tracker_key != "wvs":
                return jsonify({"error": "Categories are only supported for the WM WVS tracker."}), 400
            categories = data["categories"]
            valid_categories = {key for key, _ in WVS_AUTOMATION_CATEGORIES}
            if (not isinstance(categories, dict)
                    or set(categories) - valid_categories
                    or any(not isinstance(value, bool) for value in categories.values())):
                return jsonify({"error": "categories must contain boolean ready, executing, or failed values."}), 400
            update["categories"] = categories
        collection = "trackers"
    save_preferences(module_key, {"automation": {collection: {tracker_key: update}}})
    actor = (current_user() or {}).get("username", "unknown")
    logger.info("Automations: %s changed %s/%s automation -> %s", actor, module_key, tracker_key, enabled)
    return jsonify({"success": True})


@admin_bp.route("/api/admin/automations/<module_key>/order", methods=["POST"])
def api_set_automation_order(module_key):
    if module_key not in AUTOMATION_MODULES:
        return jsonify({"error": f"Unknown module '{module_key}'."}), 404
    order = (request.get_json(silent=True) or {}).get("order")
    valid = [key for key, _, _ in AUTOMATION_MODULES[module_key]["sequence"]]
    if not isinstance(order, list) or len(order) != len(valid) or set(order) != set(valid):
        return jsonify({"error": "order must contain every automation exactly once."}), 400
    save_preferences(module_key, {"automation": {"order": order}})
    return jsonify({"success": True, "order": order})
