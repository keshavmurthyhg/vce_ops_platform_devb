"""
env_data_sync/env_data_sync_routes.py
========================================
"Data Rehost" — diff a source environment's operational data (default PROD)
against a target's (TEST or DEVA) and let an admin selectively pull changed
files over, with an automatic pre-overwrite backup. Admin-only end to end:
every route hard-checks is_admin() in addition to being left unclassified in
common/module_capabilities.py (defaults to full_control-only there too) —
deliberate defense in depth given this can overwrite another deployment's
live data.

Endpoints:
  GET  /env-data-sync                       → main page
  GET  /api/env-data-sync/environments      → configured env names + roots
  GET  /api/env-data-sync/diff              → diff two envs' data
  GET  /api/env-data-sync/diff/download     → diff two envs' data, as .xlsx
  POST /api/env-data-sync/apply             → copy/remove selected paths
"""

import os
from datetime import datetime

from flask import Blueprint, render_template, jsonify, request, send_file

from common.logger import setup_logger
from common.utils.auth import is_admin, current_user
from common.utils.environment_paths import load_environment_paths, KNOWN_ENVS
from common.utils.report_naming import report_filename

from env_data_sync.module import service

logger = setup_logger("env_data_sync")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_DIR = os.path.join(BASE_DIR, "templates")
STATIC_DIR = os.path.join(BASE_DIR, "statics")

env_data_sync_bp = Blueprint(
    "env_data_sync",
    __name__,
    template_folder=TEMPLATE_DIR,
    static_folder=STATIC_DIR,
    static_url_path="/env_data_sync/static",
)


def _forbidden():
    return jsonify({"error": "Admin access required"}), 403


@env_data_sync_bp.route("/env-data-sync")
def index():
    logger.info("Data Rehost page loaded")
    return render_template("env_data_sync.html", known_envs=KNOWN_ENVS)


@env_data_sync_bp.route("/api/env-data-sync/environments")
def api_environments():
    if not is_admin():
        return _forbidden()
    paths = load_environment_paths()
    return jsonify({
        "environments": [
            {"name": env, "configured": bool(paths.get(env)), "path": paths.get(env, "")}
            for env in KNOWN_ENVS
        ]
    })


@env_data_sync_bp.route("/api/env-data-sync/diff")
def api_diff():
    if not is_admin():
        return _forbidden()
    source_env = request.args.get("source", "PROD")
    target_env = request.args.get("target", "TEST")
    if source_env == target_env:
        return jsonify({"error": "Source and target must be different environments"}), 400
    try:
        result = service.diff(source_env, target_env)
    except service.EnvironmentNotConfigured as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@env_data_sync_bp.route("/api/env-data-sync/diff/download")
def api_diff_download():
    if not is_admin():
        return _forbidden()
    source_env = request.args.get("source", "PROD")
    target_env = request.args.get("target", "TEST")
    if source_env == target_env:
        return jsonify({"error": "Source and target must be different environments"}), 400
    try:
        buf = service.diff_workbook(source_env, target_env)
    except service.EnvironmentNotConfigured as exc:
        return jsonify({"error": str(exc)}), 400
    fname = report_filename(f"env_data_sync_diff_{source_env}_to_{target_env}", "xlsx")
    logger.info(f"Diff report downloaded: {source_env} -> {target_env}")
    return send_file(buf, as_attachment=True, download_name=fname,
                      mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@env_data_sync_bp.route("/api/env-data-sync/apply", methods=["POST"])
def api_apply():
    if not is_admin():
        return _forbidden()
    payload = request.get_json(silent=True) or {}
    source_env = payload.get("source")
    target_env = payload.get("target")
    selected = payload.get("paths") or []
    also_remove = bool(payload.get("also_remove_missing"))

    if not source_env or not target_env or source_env == target_env:
        return jsonify({"error": "Valid, distinct source and target environments are required"}), 400
    if not isinstance(selected, list) or not selected:
        return jsonify({"error": "No paths selected"}), 400

    user = current_user()
    try:
        result = service.apply_rehost(source_env, target_env, selected, also_remove,
                                       actor=user["username"] if user else "unknown")
    except service.EnvironmentNotConfigured as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify({"success": True, **result})
