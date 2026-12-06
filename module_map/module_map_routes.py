"""
module_map/module_map_routes.py
Static import-graph dependency map — shows, per module, which .py files are
actually reachable from a real entry point (the combined app.py or a
module's own standalone app.py) versus orphaned/dead files, and lets an
admin move the dead ones into unused/ preserving their original relative
path (matching the existing unused/<module>/<path> convention).

Endpoints:
  GET  /module-map                    → main page
  GET  /api/module-map/data           → dependency graph JSON (see
                                         common/utils/dependency_analyzer)
  POST /api/module-map/move-unused    → move selected files to unused/
"""

import shutil
from pathlib import Path

from flask import Blueprint, render_template, jsonify, request

from common.logger import setup_logger
from common.utils.dependency_analyzer import get_module_map, SCOPE_DIRS, PROJECT_ROOT

logger = setup_logger("module_map")

module_map_bp = Blueprint(
    "module_map", __name__,
    template_folder="templates",
    static_folder="statics",
    static_url_path="/module_map/static",
    url_prefix="",
)


@module_map_bp.route("/module-map")
def index():
    logger.info("Module Map page loaded")
    return render_template("module_map.html")


@module_map_bp.route("/api/module-map/data")
def api_data():
    data = get_module_map()
    return jsonify(data)


def _current_unused_paths() -> set[str]:
    data = get_module_map()
    return {
        f["path"]
        for m in data["modules"]
        for f in m["files"]
        if f["status"] == "unused"
    }


def _prune_empty_dirs(start: Path, stop_at: Path):
    """Remove start and any now-empty ancestor directories, up to (but not
    including) stop_at. __pycache__ leftovers don't block removal."""
    d = start
    while d != stop_at and stop_at in d.parents:
        try:
            entries = list(d.iterdir())
        except (FileNotFoundError, OSError):
            return
        pycache = d / "__pycache__"
        if entries == [pycache] and pycache.is_dir():
            shutil.rmtree(pycache, ignore_errors=True)
            entries = []
        if entries:
            return
        try:
            d.rmdir()
        except OSError:
            return
        d = d.parent


@module_map_bp.route("/api/module-map/move-unused", methods=["POST"])
def api_move_unused():
    payload = request.get_json(silent=True) or {}
    requested = payload.get("paths") or []
    if not isinstance(requested, list) or not requested:
        return jsonify({"success": False, "error": "No paths provided"}), 400

    # Re-validate against a fresh scan — never trust client-submitted status,
    # only move what the analyzer independently still classifies unused
    # right now (guards against stale UI state or a tampered request).
    still_unused = _current_unused_paths()

    moved, skipped = [], []
    for rel in requested:
        if rel not in still_unused:
            skipped.append({"path": rel, "reason": "no longer classified unused"})
            continue

        src = (PROJECT_ROOT / rel).resolve()
        top = rel.split("/")[0]
        if top not in SCOPE_DIRS or PROJECT_ROOT not in src.parents or not src.is_file():
            skipped.append({"path": rel, "reason": "invalid path"})
            continue

        dest = PROJECT_ROOT / "unused" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            skipped.append({"path": rel, "reason": f"unused/{rel} already exists"})
            continue

        shutil.move(str(src), str(dest))
        _prune_empty_dirs(src.parent, PROJECT_ROOT / top)
        moved.append(rel)
        logger.info(f"Moved unused file → unused/{rel}")

    return jsonify({"success": True, "moved": moved, "skipped": skipped})
