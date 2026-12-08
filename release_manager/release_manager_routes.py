"""
release_manager/release_manager_routes.py
============================================
"Code Promotion & Release" — diff a source environment's code (default DEV)
against a target's (TEST or PROD), let an admin pick what to promote, then
run it through Deploy -> Validate -> Finalize (bumps version, writes release
notes, takes an immutable full-code snapshot) or Rollback to any past
version. Admin-only end to end (hard is_admin() check per route, plus left
unclassified in common/module_capabilities.py so the ACL system's default
also requires full_control) — the one exception is the tiny "current
version" read endpoint, open to any logged-in user, matching how the
version badge in common/templates/main.html is meant to be visible platform-
wide (that badge itself is server-rendered via a context processor in
common/common_blueprint.py, not this endpoint — this exists for API
parity/programmatic use).

Endpoints:
  GET  /release-manager                              → main page
  GET  /api/release-manager/environments              → configured env names/roots
  GET  /api/release-manager/settings/environment-paths → read env path config
  POST /api/release-manager/settings/environment-paths → save env path config
  GET  /api/release-manager/diff                       → code diff between two envs
  GET  /api/release-manager/diff/download-detailed      → per-modified-file line diff, as .xlsx
  GET  /api/release-manager/settings/ignore-patterns     → list custom env-specific-line rules
  POST /api/release-manager/settings/ignore-patterns     → add a custom env-specific-line rule
  DELETE /api/release-manager/settings/ignore-patterns/<id> → remove a custom rule
  POST /api/release-manager/deploy                     → stage + copy selected files, validate
  POST /api/release-manager/cancel                      → undo an in-progress (not yet finalized) deploy
  POST /api/release-manager/finalize                    → bump version, write release notes, snapshot
  GET  /api/release-manager/lock                        → current lock status for an env
  GET  /api/release-manager/version/current             → latest release info (any logged-in user)
  GET  /api/release-manager/version/history              → full release history for an env
  POST /api/release-manager/rollback                     → restore a past version
"""

import os
import threading
import uuid
from datetime import datetime

import requests
from flask import Blueprint, render_template, jsonify, request, send_file

from common.logger import setup_logger
from common.utils.auth import is_admin, current_user
from common.utils.environment_paths import load_environment_paths, save_environment_paths, KNOWN_ENVS
from common.utils.version_manager import load_versions, get_current as get_current_version
from common.config import ENV as CURRENT_ENV
from common.utils.report_naming import report_filename

from release_manager.module import service, ignore_rules
from release_manager.module.scope import MODULE_IDS

logger = setup_logger("release_manager")
SELF_PROMOTION_ENV = CURRENT_ENV.upper()
RELEASE_ENVIRONMENTS = tuple(dict.fromkeys((SELF_PROMOTION_ENV, "DEVA", "TEST", "PROD")))

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_DIR = os.path.join(BASE_DIR, "templates")
STATIC_DIR = os.path.join(BASE_DIR, "statics")

release_manager_bp = Blueprint(
    "release_manager",
    __name__,
    template_folder=TEMPLATE_DIR,
    static_folder=STATIC_DIR,
    static_url_path="/release_manager/static",
)

# The separate local "OPS Platform" admin/launcher tool (vce_ops_platform/app.py
# — a different, unrelated codebase from this one, runs on this same machine)
# already owns real start/stop/restart process control. Release Manager calls
# into it rather than reimplementing process management. Its legacy ``prod``
# route controls DEVA on port 6020, ``devb`` controls DEVB on port 6100,
# while ``dev`` controls PROD on port 5000.
LAUNCHER_BASE_URL = "http://127.0.0.1:8090"
LAUNCHER_ENV_KEYS = {"DEVA": "prod", "DEVB": "devb", "TEST": "test", "PROD": "dev"}
RESTART_ENV_PORTS = {"DEVA": 6020, "DEVB": 6100, "TEST": 7020, "PROD": 5000}

# In-memory job registry for Deploy's requirements.txt-install path (mirrors
# pattern — a pip install can take a while, so it runs off-request and the
# frontend polls status instead of blocking the POST).
_jobs = {}


def _new_job():
    job_id = str(uuid.uuid4())[:8]
    _jobs[job_id] = {"status": "running", "steps": [], "result": None, "error": None}
    return job_id


def _run_bg(job_id, fn, *args, **kwargs):
    def target():
        try:
            result = fn(*args, steps=_jobs[job_id]["steps"], **kwargs)
            _jobs[job_id]["result"] = result
            _jobs[job_id]["status"] = "done"
        except Exception as exc:
            _jobs[job_id]["error"] = str(exc)
            _jobs[job_id]["status"] = "error"
    threading.Thread(target=target, daemon=True).start()


def _forbidden():
    return jsonify({"error": "Admin access required"}), 403


def _actor():
    user = current_user()
    return user["username"] if user else "unknown"


@release_manager_bp.route("/release-manager")
def index():
    logger.info("Release Manager page loaded")
    return render_template("release_manager.html", known_envs=KNOWN_ENVS, module_ids=MODULE_IDS,
                            current_env=CURRENT_ENV)


@release_manager_bp.route("/api/release-manager/environments")
def api_environments():
    if not is_admin():
        return _forbidden()
    paths = load_environment_paths()
    return jsonify({
        "environments": [
            {"name": env, "configured": bool(paths.get(env)), "path": paths.get(env, "")}
            for env in RELEASE_ENVIRONMENTS
        ],
        "module_ids": MODULE_IDS,
    })


@release_manager_bp.route("/api/release-manager/settings/environment-paths", methods=["GET"])
def api_get_env_paths():
    if not is_admin():
        return _forbidden()
    return jsonify(load_environment_paths())


@release_manager_bp.route("/api/release-manager/settings/environment-paths", methods=["POST"])
def api_save_env_paths():
    if not is_admin():
        return _forbidden()
    payload = request.get_json(silent=True) or {}
    saved = save_environment_paths(payload)
    logger.info(f"Environment paths updated by {_actor()}")
    return jsonify(saved)


@release_manager_bp.route("/api/release-manager/diff")
def api_diff():
    if not is_admin():
        return _forbidden()
    source_env = request.args.get("source", "DEV")
    target_env = request.args.get("target", "TEST")
    module_ids = request.args.getlist("module_id") or None
    baseline_version = request.args.get("baseline") or None
    release_version = request.args.get("release_version") or None
    if source_env == target_env:
        return jsonify({"error": "Source and target must be different environments"}), 400
    try:
        result = service.diff(source_env, target_env, module_ids, baseline_version, release_version)
    except (service.EnvironmentNotConfigured, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@release_manager_bp.route("/api/release-manager/baselines")
def api_baselines():
    if not is_admin():
        return _forbidden()
    source_env = request.args.get("source", "DEV")
    try:
        releases = service.list_release_baselines(source_env)
    except service.EnvironmentNotConfigured as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"source_env": source_env, "releases": releases})


@release_manager_bp.route("/api/release-manager/self-promotion/diff")
def api_self_promotion_diff():
    if not is_admin():
        return _forbidden()
    try:
        baseline = request.args.get("baseline") or None
        return jsonify(service.self_diff(
            SELF_PROMOTION_ENV, baseline_version=None if baseline == "__full__" else baseline,
            full_scan=baseline == "__full__",
        ))
    except (service.EnvironmentNotConfigured, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400


@release_manager_bp.route("/api/release-manager/self-promotion/finalize", methods=["POST"])
def api_self_promotion_finalize():
    if not is_admin():
        return _forbidden()
    payload = request.get_json(silent=True) or {}
    try:
        release = service.finalize_self_promotion(
            SELF_PROMOTION_ENV, payload.get("paths") or [], payload.get("excluded_paths") or [],
            payload.get("version_mode"), payload.get("notes", ""), _actor(),
            bool(payload.get("manual_signoff")),
            baseline_version=None if payload.get("baseline") == "__full__" else payload.get("baseline"),
            full_scan=payload.get("baseline") == "__full__",
        )
    except (service.EnvironmentNotConfigured, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"success": True, "release": release})


@release_manager_bp.route("/api/release-manager/git/status")
def api_git_publish_status():
    if not is_admin():
        return _forbidden()
    try:
        return jsonify(service.git_publish_status(SELF_PROMOTION_ENV))
    except (service.EnvironmentNotConfigured, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400


@release_manager_bp.route("/api/release-manager/git/commit-selected", methods=["POST"])
def api_git_commit_selected():
    if not is_admin():
        return _forbidden()
    payload = request.get_json(silent=True) or {}
    try:
        result = service.commit_self_promotion(
            SELF_PROMOTION_ENV, payload.get("paths") or [], payload.get("version_mode"),
            payload.get("prefix"), payload.get("version"),
            payload.get("confirm_message"), payload.get("notes", ""),
            baseline_version=None if payload.get("baseline") == "__full__" else payload.get("baseline"),
            full_scan=payload.get("baseline") == "__full__",
        )
    except (service.EnvironmentNotConfigured, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"success": True, **result})


@release_manager_bp.route("/api/release-manager/git/push", methods=["POST"])
def api_git_push_release():
    if not is_admin():
        return _forbidden()
    payload = request.get_json(silent=True) or {}
    try:
        result = service.publish_release_branch(
            SELF_PROMOTION_ENV, payload.get("prefix"), payload.get("version"),
            payload.get("confirm_branch"),
        )
    except (service.EnvironmentNotConfigured, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"success": True, **result})


@release_manager_bp.route("/api/release-manager/git/push-promoted", methods=["POST"])
def api_git_push_promoted_release():
    if not is_admin():
        return _forbidden()
    payload = request.get_json(silent=True) or {}
    try:
        result = service.publish_promoted_release_branch(
            payload.get("target"), payload.get("prefix"), payload.get("version"),
        )
    except (service.EnvironmentNotConfigured, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"success": True, **result})


@release_manager_bp.route("/api/release-manager/diff/download")
def api_diff_download():
    if not is_admin():
        return _forbidden()
    source_env = request.args.get("source", "DEV")
    target_env = request.args.get("target", "TEST")
    module_ids = request.args.getlist("module_id") or None
    baseline_version = request.args.get("baseline") or None
    release_version = request.args.get("release_version") or None
    if source_env == target_env:
        return jsonify({"error": "Source and target must be different environments"}), 400
    try:
        buf = service.diff_workbook(source_env, target_env, module_ids, baseline_version,
                                    release_version)
    except (service.EnvironmentNotConfigured, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400
    fname = report_filename(f"release_manager_diff_{source_env}_to_{target_env}", "xlsx")
    logger.info(f"Diff report downloaded by {_actor()}: {source_env} -> {target_env}")
    return send_file(buf, as_attachment=True, download_name=fname,
                      mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@release_manager_bp.route("/api/release-manager/file-diff")
def api_file_diff():
    if not is_admin():
        return _forbidden()
    source_env = request.args.get("source", "DEV")
    target_env = request.args.get("target", "TEST")
    rel_path = request.args.get("path")
    if not rel_path:
        return jsonify({"error": "path is required"}), 400
    try:
        result = service.file_content_diff(source_env, target_env, rel_path)
    except service.EnvironmentNotConfigured as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@release_manager_bp.route("/api/release-manager/diff/download-detailed")
def api_diff_download_detailed():
    if not is_admin():
        return _forbidden()
    source_env = request.args.get("source", "DEV")
    target_env = request.args.get("target", "TEST")
    module_ids = request.args.getlist("module_id") or None
    baseline_version = request.args.get("baseline") or None
    release_version = request.args.get("release_version") or None
    if source_env == target_env:
        return jsonify({"error": "Source and target must be different environments"}), 400
    try:
        buf = service.diff_detailed_workbook(source_env, target_env, module_ids, baseline_version,
                                             release_version)
    except (service.EnvironmentNotConfigured, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400
    fname = report_filename(f"release_manager_code_changes_{source_env}_to_{target_env}", "xlsx")
    logger.info(f"Detailed code-changes report downloaded by {_actor()}: {source_env} -> {target_env}")
    return send_file(buf, as_attachment=True, download_name=fname,
                      mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@release_manager_bp.route("/api/release-manager/settings/ignore-patterns", methods=["GET"])
def api_list_ignore_patterns():
    if not is_admin():
        return _forbidden()
    return jsonify({"rules": ignore_rules.list_rules()})


@release_manager_bp.route("/api/release-manager/settings/ignore-patterns", methods=["POST"])
def api_add_ignore_pattern():
    if not is_admin():
        return _forbidden()
    payload = request.get_json(silent=True) or {}
    rel_path, line_text = payload.get("path"), payload.get("line_text")
    try:
        rules = ignore_rules.add_rule(rel_path, line_text, _actor())
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    logger.info(f"Ignore pattern added by {_actor()}: {rel_path} -> {line_text!r}")
    return jsonify({"rules": rules})


@release_manager_bp.route("/api/release-manager/settings/ignore-patterns/<rule_id>", methods=["DELETE"])
def api_delete_ignore_pattern(rule_id):
    if not is_admin():
        return _forbidden()
    rules = ignore_rules.delete_rule(rule_id)
    logger.info(f"Ignore pattern {rule_id} deleted by {_actor()}")
    return jsonify({"rules": rules})


@release_manager_bp.route("/api/release-manager/lock")
def api_lock_status():
    if not is_admin():
        return _forbidden()
    env = request.args.get("env", "TEST")
    return jsonify({"lock": service.get_lock_status(env)})


@release_manager_bp.route("/api/release-manager/lock/discard-stale", methods=["POST"])
def api_discard_stale_lock():
    if not is_admin():
        return _forbidden()
    payload = request.get_json(silent=True) or {}
    target_env = payload.get("target")
    if not target_env:
        return jsonify({"error": "target is required"}), 400
    try:
        service.discard_stale_lock(target_env, _actor())
    except (service.NoPendingDeploy, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"success": True})


@release_manager_bp.route("/api/release-manager/deploy", methods=["POST"])
def api_deploy():
    if not is_admin():
        return _forbidden()
    payload = request.get_json(silent=True) or {}
    source_env, target_env = payload.get("source"), payload.get("target")
    selected = payload.get("paths") or []
    excluded = payload.get("excluded_paths") or []
    release_version = payload.get("release_version") or None
    if not source_env or not target_env or source_env == target_env:
        return jsonify({"error": "Valid, distinct source and target environments are required"}), 400
    if not isinstance(selected, list) or not selected or not all(isinstance(p, str) for p in selected):
        return jsonify({"error": "No paths selected"}), 400
    if not isinstance(excluded, list) or not all(isinstance(p, str) for p in excluded):
        return jsonify({"error": "excluded_paths must be a list of paths"}), 400

    if "requirements.txt" not in selected:
        try:
            result = service.deploy(source_env, target_env, selected, _actor(), excluded_paths=excluded,
                                    release_version=release_version)
        except (service.EnvironmentNotConfigured, service.LockHeld, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify({"success": True, **result})

    # requirements.txt is part of this deploy — pip install can take a
    # while, so run it as a background job the frontend polls instead of
    # blocking this request.
    job_id = _new_job()
    actor = _actor()

    def _run(steps):
        return service.deploy(source_env, target_env, selected, actor, steps=steps,
                              excluded_paths=excluded, release_version=release_version)

    _run_bg(job_id, _run)
    return jsonify({"job_id": job_id})


@release_manager_bp.route("/api/release-manager/deploy/job/<job_id>")
def api_deploy_job(job_id):
    if not is_admin():
        return _forbidden()
    job = _jobs.get(job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    return jsonify(job)


@release_manager_bp.route("/api/release-manager/cancel", methods=["POST"])
def api_cancel():
    if not is_admin():
        return _forbidden()
    payload = request.get_json(silent=True) or {}
    target_env = payload.get("target")
    if not target_env:
        return jsonify({"error": "target is required"}), 400
    try:
        service.cancel(target_env, _actor())
    except (service.EnvironmentNotConfigured, service.NoPendingDeploy, service.LockHeld) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"success": True})


@release_manager_bp.route("/api/release-manager/finalize", methods=["POST"])
def api_finalize():
    if not is_admin():
        return _forbidden()
    payload = request.get_json(silent=True) or {}
    target_env = payload.get("target")
    version_type = payload.get("version_type")  # "promoted" | "feature" | "bugfix"
    explicit_version = payload.get("version")
    notes = payload.get("notes", "")
    manual_signoff = bool(payload.get("manual_signoff"))

    if not target_env or version_type not in ("promoted", "feature", "bugfix"):
        return jsonify({"error": "target and a valid version type are required"}), 400

    try:
        entry = service.finalize_release(target_env, version_type, explicit_version, notes,
                                          _actor(), manual_signoff)
    except (service.EnvironmentNotConfigured, service.NoPendingDeploy, service.LockHeld, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"success": True, "release": entry})


@release_manager_bp.route("/api/release-manager/restart", methods=["POST"])
def api_restart_env():
    if not is_admin():
        return _forbidden()
    payload = request.get_json(silent=True) or {}
    target_env = payload.get("target")
    key = LAUNCHER_ENV_KEYS.get(target_env)
    if not key:
        return jsonify({"error": f"No managed restart available for {target_env} — restart it manually."}), 400
    try:
        r = requests.post(f"{LAUNCHER_BASE_URL}/api/{key}/restart", timeout=5)
        try:
            data = r.json()
        except ValueError:
            data = {}
    except requests.exceptions.RequestException:
        return jsonify({
            "error": "Could not reach the OPS Platform launcher tool (is it running?) — restart manually.",
        }), 502
    if not r.ok:
        return jsonify({
            "error": data.get("error") or f"Launcher restart request failed (HTTP {r.status_code}).",
        }), 502
    if not data.get("ok"):
        return jsonify({"error": data.get("error") or "Restart failed."}), 500
    logger.info(f"Restart triggered for {target_env} by {_actor()} via launcher tool")
    return jsonify({"success": True})


@release_manager_bp.route("/api/release-manager/restart/status")
def api_restart_status():
    """Return launcher-observed readiness for one managed environment."""
    if not is_admin():
        return _forbidden()
    target_env = request.args.get("target")
    key = LAUNCHER_ENV_KEYS.get(target_env)
    if not key:
        return jsonify({"error": f"No managed restart status available for {target_env}."}), 400
    try:
        response = requests.get(f"{LAUNCHER_BASE_URL}/api/status", timeout=3)
        response.raise_for_status()
        environments = response.json()
    except (requests.exceptions.RequestException, ValueError):
        return jsonify({"running": False, "launcher_reachable": False}), 503
    status = next((item for item in environments if item.get("key") == key), None)
    if status is None:
        return jsonify({"running": False, "launcher_reachable": True}), 404
    expected_port = RESTART_ENV_PORTS[target_env]
    if status.get("port") != expected_port:
        logger.error(
            "Launcher mapping mismatch for %s: expected port %s, received %s",
            target_env, expected_port, status.get("port"),
        )
        return jsonify({
            "running": False,
            "launcher_reachable": True,
            "error": f"Launcher mapping mismatch for {target_env}.",
        }), 502
    return jsonify({
        "running": bool(status.get("running")),
        "launcher_reachable": True,
        "port": expected_port,
    })


@release_manager_bp.route("/api/release-manager/version/current")
def api_version_current():
    if not current_user():
        return jsonify({"error": "Login required"}), 401
    env = request.args.get("env", CURRENT_ENV)
    return jsonify(get_current_version(env))


@release_manager_bp.route("/api/release-manager/version/history")
def api_version_history():
    if not is_admin():
        return _forbidden()
    env = request.args.get("env", "TEST")
    data = load_versions(env)
    return jsonify(data)


@release_manager_bp.route("/api/release-manager/rollback", methods=["POST"])
def api_rollback():
    if not is_admin():
        return _forbidden()
    payload = request.get_json(silent=True) or {}
    target_env = payload.get("target")
    restore_to_version = payload.get("version")
    if not target_env or not restore_to_version:
        return jsonify({"error": "target and version are required"}), 400
    try:
        result = service.rollback(target_env, restore_to_version, _actor())
    except (service.EnvironmentNotConfigured, service.LockHeld, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"success": True, **result})


@release_manager_bp.route("/api/release-manager/snapshot-files")
def api_snapshot_files():
    if not is_admin():
        return _forbidden()
    target_env = request.args.get("target")
    version = request.args.get("version")
    if not target_env or not version:
        return jsonify({"error": "target and version are required"}), 400
    try:
        files = service.snapshot_files(target_env, version)
    except (service.EnvironmentNotConfigured, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"success": True, "files": files})


@release_manager_bp.route("/api/release-manager/snapshot-file-diff")
def api_snapshot_file_diff():
    if not is_admin():
        return _forbidden()
    target_env = request.args.get("target")
    version = request.args.get("version")
    rel_path = request.args.get("path")
    if not target_env or not version or not rel_path:
        return jsonify({"error": "target, version and path are required"}), 400
    try:
        result = service.snapshot_file_diff(target_env, version, rel_path)
    except (service.EnvironmentNotConfigured, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@release_manager_bp.route("/api/release-manager/restore-selected", methods=["POST"])
def api_restore_selected():
    if not is_admin():
        return _forbidden()
    payload = request.get_json(silent=True) or {}
    target_env = payload.get("target")
    version = payload.get("version")
    paths = payload.get("paths")
    if not target_env or not version or not isinstance(paths, list) or not paths:
        return jsonify({"error": "target, version and at least one path are required"}), 400
    try:
        result = service.restore_selected(target_env, version, paths, _actor())
    except (service.EnvironmentNotConfigured, service.LockHeld, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"success": True, **result})
