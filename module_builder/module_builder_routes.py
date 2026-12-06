"""
module_builder/module_builder_routes.py
=========================================
Wizard for scaffolding a brand-new ops-platform module. DEV-only tool —
see app.py's _HAS_MODULE_BUILDER conditional import for why this folder
isn't expected to exist in TEST/PROD environment copies.
"""

import json
import os
import time
import uuid

from flask import Blueprint, Response, jsonify, render_template, render_template_string, request, url_for

from common.home_tiles import HOME_TILES
from common.logger import setup_logger
from common.utils.data_binding import DataBindingError, fetch_url, inspect_file, list_data_files
from module_builder.module import icon_library
from module_builder.module import scaffold_writer
from module_builder.module import file_templates
from module_builder.module.port_registry import next_free_port
from module_builder.module.spec import SpecError, check_collision, slugify

logger = setup_logger("module_builder")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_DIR = os.path.join(BASE_DIR, "templates")
STATIC_DIR = os.path.join(BASE_DIR, "statics")
BLOCK_SCHEMA_PATH = os.path.join(BASE_DIR, "module", "block_schema.json")

module_builder_bp = Blueprint(
    "module_builder",
    __name__,
    template_folder=TEMPLATE_DIR,
    static_folder=STATIC_DIR,
    static_url_path="/module-builder/static",
)

# Preview documents are intentionally held in process memory: they are an
# authoring aid only and must never create files before the user confirms.
_PAGE_PREVIEWS = {}
_PREVIEW_TTL_SECONDS = 60 * 30


def _preview_spec(token):
    item = _PAGE_PREVIEWS.get(token)
    if not item or item["expires"] < time.monotonic():
        _PAGE_PREVIEWS.pop(token, None)
        return None
    return item["spec"]


# ── Pages ────────────────────────────────────────────────────────────────

@module_builder_bp.route("/module-builder")
def module_builder_home():
    return render_template("module_builder.html")


# ── API ──────────────────────────────────────────────────────────────────

@module_builder_bp.route("/api/module-builder/existing-modules")
def existing_modules_api():
    return jsonify([
        {"id": t["id"], "title": t["title"], "category": t["category"], "href": t["href"]}
        for t in HOME_TILES
    ])


@module_builder_bp.route("/api/module-builder/block-schema")
def block_schema_api():
    with open(BLOCK_SCHEMA_PATH, "r", encoding="utf-8") as f:
        return jsonify(json.load(f))


@module_builder_bp.route("/api/module-builder/icons")
def icons_api():
    return jsonify({
        "icons": icon_library.ICONS,
        "color_presets": icon_library.COLOR_PRESETS,
        "categories": icon_library.CATEGORIES,
    })


@module_builder_bp.route("/api/module-builder/next-port")
def next_port_api():
    return jsonify({"port": next_free_port()})


@module_builder_bp.route("/api/module-builder/slug-check")
def slug_check_api():
    title = request.args.get("title", "")
    slug = request.args.get("id") or slugify(title)
    return jsonify({"id": slug, "collisions": check_collision(slug)})


@module_builder_bp.route("/api/module-builder/browse-data-files")
def browse_data_files_api():
    return jsonify({"files": list_data_files()})


@module_builder_bp.route("/api/module-builder/inspect-source", methods=["POST"])
def inspect_source_api():
    payload = request.json or {}
    try:
        if payload.get("type") == "file":
            result = inspect_file(payload.get("path"))
        elif payload.get("type") == "url":
            result = fetch_url(payload.get("url"))
        else:
            return jsonify({"error": "type must be 'file' or 'url'"}), 400
    except DataBindingError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception:
        logger.exception("Could not inspect module-builder data source")
        return jsonify({"error": "Could not read this data source. Check that the file is a valid, unlocked spreadsheet."}), 400
    return jsonify(result)


@module_builder_bp.route("/api/module-builder/preview", methods=["POST"])
def preview_api():
    payload = request.json or {}
    try:
        result = scaffold_writer.preview(payload)
    except SpecError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@module_builder_bp.route("/api/module-builder/rendered-preview", methods=["POST"])
def rendered_preview_api():
    """Prepare an exact, disposable module page for the review iframe."""
    payload = request.json or {}
    try:
        # Use the same normalization path as Generate Preview/Create so the
        # rendered document is always the page that would be generated.
        from module_builder.module.spec import normalize
        spec = normalize(payload)
    except SpecError as exc:
        return jsonify({"error": str(exc)}), 400

    now = time.monotonic()
    for key, item in list(_PAGE_PREVIEWS.items()):
        if item["expires"] < now:
            _PAGE_PREVIEWS.pop(key, None)
    token = uuid.uuid4().hex
    _PAGE_PREVIEWS[token] = {"spec": spec, "expires": now + _PREVIEW_TTL_SECONDS}
    return jsonify({"url": url_for("module_builder.rendered_page_preview", token=token)})


@module_builder_bp.route("/module-builder/rendered-preview")
def rendered_page_preview():
    token = request.args.get("token", "")
    spec = _preview_spec(token)
    if not spec:
        return "Preview expired. Generate it again from Module Builder.", 404

    slug = spec["id"]
    source = file_templates.build_html(spec)
    source = source.replace(
        "{{ url_for('" + slug + ".static', filename='" + slug + ".css') }}",
        "{{ url_for('module_builder.preview_css', token='" + token + "') }}",
    ).replace(
        "{{ url_for('" + slug + ".static', filename='" + slug + ".js') }}",
        "{{ url_for('module_builder.preview_js', token='" + token + "') }}",
    )
    return render_template_string(source)


@module_builder_bp.route("/module-builder/rendered-preview.css")
def preview_css():
    spec = _preview_spec(request.args.get("token", ""))
    if not spec:
        return "", 404
    return Response(file_templates.build_css(spec), mimetype="text/css")


@module_builder_bp.route("/module-builder/rendered-preview.js")
def preview_js():
    spec = _preview_spec(request.args.get("token", ""))
    if not spec:
        return "", 404
    return Response(file_templates.build_js(spec), mimetype="application/javascript")


@module_builder_bp.route("/api/module-builder/create", methods=["POST"])
def create_api():
    payload = request.json or {}
    if not payload.get("confirmed"):
        return jsonify({"error": "Confirmation required."}), 400
    try:
        result = scaffold_writer.create(payload)
    except SpecError as exc:
        return jsonify({"error": str(exc)}), 400
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 409
    logger.info("Module Builder created module '%s' — files: %s",
                payload.get("id") or payload.get("title"), result["files_written"])
    return jsonify(result)
