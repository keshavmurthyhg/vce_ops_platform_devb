"""
debug_studio/debug_studio_routes.py
Debug Studio — load a local codebase, search it by keyword, preview a file's
structure, then get an AI-assisted root-cause analysis and fix. Fixes are
staged as working copies (never touching the real file) with a diff for
review, and only overwrite the original on explicit Apply.

Endpoints:
  GET  /debug-studio                                  -> main page
  POST /debug-studio/api/browse-folder                -> native OS folder-picker dialog
  POST /debug-studio/api/load                         -> load a codebase folder
  GET  /debug-studio/api/tree/<workspace_id>           -> file tree
  GET  /debug-studio/api/search/<workspace_id>         -> keyword/regex search
  GET  /debug-studio/api/preview/<workspace_id>/<path> -> file content + outline
  GET  /debug-studio/api/explain/<workspace_id>/<path> -> local (no-LLM) per-function/class breakdown
  POST /debug-studio/api/analyze                       -> run RCA + stage fix(es)
  GET  /debug-studio/api/working-copy/<workspace_id>/<path> -> staged fix content
  POST /debug-studio/api/restage                        -> re-diff hand-edited fix
  POST /debug-studio/api/apply                          -> promote staged fix to real file
  POST /debug-studio/api/discard                        -> drop a staged fix
"""

from flask import Blueprint, jsonify, render_template, request

from common.logger import setup_logger

from .module import fixer
from .module.explain import explain_file
from .module.folder_picker import browse_for_folder
from .module.keyword_search import search_codebase
from .module.llm_client import LLMConfigError
from .module.preview import preview_file
from .module.rca import run_analysis
from .module.workspace import build_tree, get_workspace, load_codebase

logger = setup_logger("debug_studio")

debug_studio_bp = Blueprint(
    "debug_studio",
    __name__,
    template_folder="templates",
    static_folder="statics",
    static_url_path="/debug_studio/static",
)


@debug_studio_bp.route("/debug-studio")
def index():
    logger.info("Debug Studio page loaded")
    return render_template("debug_studio.html")


@debug_studio_bp.route("/debug-studio/api/browse-folder", methods=["POST"])
def api_browse_folder():
    data = request.get_json(silent=True) or {}
    start_dir = (data.get("start") or "").strip() or None

    try:
        path = browse_for_folder(start_dir)
    except Exception as e:
        logger.error("Folder picker failed: %s", e, exc_info=True)
        return jsonify({"error": f"No folder picker available on this server: {e}"}), 503

    return jsonify({"path": path})


@debug_studio_bp.route("/debug-studio/api/load", methods=["POST"])
def api_load():
    data = request.get_json(silent=True) or {}
    path = (data.get("path") or "").strip()
    if not path:
        return jsonify({"error": "A folder path is required"}), 400

    try:
        ws = load_codebase(path)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    logger.info("Codebase loaded: %s (%d files) -> workspace %s", ws["root"], len(ws["files"]), ws["id"])
    return jsonify({
        "workspace_id": ws["id"],
        "root": ws["root"],
        "file_count": len(ws["files"]),
        "truncated": ws["truncated"],
        "tree": build_tree(ws["files"]),
    })


@debug_studio_bp.route("/debug-studio/api/tree/<workspace_id>")
def api_tree(workspace_id):
    try:
        ws = get_workspace(workspace_id)
    except KeyError as e:
        return jsonify({"error": str(e)}), 404
    return jsonify({"tree": build_tree(ws["files"]), "file_count": len(ws["files"])})


@debug_studio_bp.route("/debug-studio/api/search/<workspace_id>")
def api_search(workspace_id):
    query = request.args.get("q", "")
    regex = request.args.get("regex") == "1"
    case_sensitive = request.args.get("case") == "1"
    ext_filter = request.args.get("ext") or None

    try:
        results = search_codebase(
            workspace_id, query, regex=regex, case_sensitive=case_sensitive, ext_filter=ext_filter
        )
    except KeyError as e:
        return jsonify({"error": str(e)}), 404
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    return jsonify({"results": results, "count": len(results)})


@debug_studio_bp.route("/debug-studio/api/preview/<workspace_id>/<path:rel_path>")
def api_preview(workspace_id, rel_path):
    try:
        return jsonify(preview_file(workspace_id, rel_path))
    except KeyError as e:
        return jsonify({"error": str(e)}), 404
    except FileNotFoundError:
        return jsonify({"error": f"File not found: {rel_path}"}), 404
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@debug_studio_bp.route("/debug-studio/api/explain/<workspace_id>/<path:rel_path>")
def api_explain(workspace_id, rel_path):
    try:
        result = explain_file(workspace_id, rel_path)
    except KeyError as e:
        return jsonify({"error": str(e)}), 404
    except FileNotFoundError:
        return jsonify({"error": f"File not found: {rel_path}"}), 404
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        logger.error("Explain failed: %s", e, exc_info=True)
        return jsonify({"error": f"Explain failed: {e}"}), 500

    logger.info(
        "Explain complete for workspace %s: %s (%d group(s))",
        workspace_id, rel_path, len(result["groups"]),
    )
    return jsonify(result)


@debug_studio_bp.route("/debug-studio/api/analyze", methods=["POST"])
def api_analyze():
    data = request.get_json(silent=True) or {}
    workspace_id = data.get("workspace_id", "")
    issue_description = data.get("issue_description", "")
    target_paths = data.get("target_paths") or []

    try:
        result = run_analysis(workspace_id, issue_description, target_paths)
    except KeyError as e:
        return jsonify({"error": str(e)}), 404
    except LLMConfigError as e:
        return jsonify({"error": str(e)}), 503
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        logger.error("Analysis failed: %s", e, exc_info=True)
        return jsonify({"error": f"Analysis failed: {e}"}), 500

    logger.info(
        "Analysis complete for workspace %s: %d file(s) proposed", workspace_id, len(result["diffs"])
    )
    return jsonify(result)


@debug_studio_bp.route("/debug-studio/api/working-copy/<workspace_id>/<path:rel_path>")
def api_working_copy(workspace_id, rel_path):
    try:
        content = fixer.get_working_copy(workspace_id, rel_path)
    except FileNotFoundError:
        return jsonify({"error": f"No staged fix for {rel_path}"}), 404
    return jsonify({"path": rel_path, "content": content})


@debug_studio_bp.route("/debug-studio/api/restage", methods=["POST"])
def api_restage():
    data = request.get_json(silent=True) or {}
    workspace_id = data.get("workspace_id", "")
    rel_path = data.get("path", "")
    content = data.get("content", "")

    try:
        diff = fixer.stage_fix(workspace_id, rel_path, content)
    except KeyError as e:
        return jsonify({"error": str(e)}), 404
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(diff)


@debug_studio_bp.route("/debug-studio/api/apply", methods=["POST"])
def api_apply():
    data = request.get_json(silent=True) or {}
    workspace_id = data.get("workspace_id", "")
    rel_path = data.get("path", "")

    try:
        result = fixer.apply_fix(workspace_id, rel_path)
    except KeyError as e:
        return jsonify({"error": str(e)}), 404
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    logger.info("Fix applied: workspace=%s path=%s backup=%s", workspace_id, rel_path, result.get("backup"))
    return jsonify(result)


@debug_studio_bp.route("/debug-studio/api/discard", methods=["POST"])
def api_discard():
    data = request.get_json(silent=True) or {}
    workspace_id = data.get("workspace_id", "")
    rel_path = data.get("path", "")

    try:
        fixer.discard_fix(workspace_id, rel_path)
    except KeyError as e:
        return jsonify({"error": str(e)}), 404
    return jsonify({"path": rel_path, "discarded": True})
