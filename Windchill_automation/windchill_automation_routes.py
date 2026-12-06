"""
windchill_automation_routes.py — Flask blueprint for Windchill Automation Test Automation.

All long-running operations (search, where-used, create CN, scenarios) run as
background threads and are polled via /api/windchill-automation/job/<id>.
"""
import os
import uuid
import threading
import re
from datetime import datetime

from flask import Blueprint, render_template, jsonify, request, send_file
from Windchill_automation.module.dropdown_config import (
    is_selectable_product, method3_category_rule, method3_lifecycle_states,
    method3_part_categories,
)

try:
    from common.logger import setup_logger
    log = setup_logger("windchill_automation")
except Exception:
    import logging
    log = logging.getLogger("windchill_automation")

_HERE = os.path.dirname(os.path.abspath(__file__))

windchill_automation_bp = Blueprint(
    "windchill_automation", __name__,
    template_folder=os.path.join(_HERE, "templates"),
    static_folder=os.path.join(_HERE, "statics"),
    static_url_path="/windchill_automation/static",
)

# ── Job registry (in-memory) ──────────────────────────────────────────────────
_jobs: dict = {}


def _normalise_part_numbers(values):
    """Return a stable, case-insensitive de-duplicated part-number list."""
    if isinstance(values, str):
        values = re.split(r"[\s,;]+", values)
    seen, result = set(), []
    for raw in values or []:
        number = str(raw or "").strip()
        key = number.casefold()
        if number and key not in seen:
            seen.add(key)
            result.append(number)
    return result


def _classify_requested_objects(values):
    """Use only plain numeric identifiers for WTPart lookup."""
    requested = _normalise_part_numbers(values)
    cad_pattern = re.compile(
        r"\.(?:ASM|PRT|DRW|CATPART|CATPRODUCT|CATDRAWING|PRX)$", re.I
    )
    cad_numbers = [number for number in requested if cad_pattern.search(number)]
    wtpart_numbers = [number for number in requested if re.fullmatch(r"\d+", number)]
    excluded_documents = [number for number in requested if number not in wtpart_numbers]
    return wtpart_numbers, cad_numbers, excluded_documents


def _lifecycle_route(state):
    """Return the supported DCT route for a Windchill lifecycle label."""
    normalized = re.sub(r"[^a-z]", "", str(state or "").casefold())
    if (
        "manufacturingreleased" in normalized
        or "servicereleased" in normalized
        or normalized == "released"
    ):
        return "revise"
    if "inwork" in normalized:
        return "resulting"
    if "nonproduction" in normalized or "underreview" in normalized or "approved" in normalized:
        return "exclude"
    return None


def _is_np_released_state(state):
    """Return whether a WTPart is eligible for a non-production DCN."""
    normalized = re.sub(r"[^a-z]", "", str(state or "").casefold())
    return (
        "manufacturingreleased" in normalized
        or "servicereleased" in normalized
        or normalized == "released"
    )


def _dcn_description(change_summary, part_numbers, extra_description=""):
    """Combine the shared summary with an auditable affected-part list."""
    sections = [(change_summary or "").strip()]
    if (extra_description or "").strip():
        sections.append((extra_description or "").strip())
    sections.append("Affected part numbers ({}):\n{}".format(
        len(part_numbers), "\n".join(f"- {number}" for number in part_numbers)
    ))
    return "\n\n".join(section for section in sections if section)


def _dcn_name_prefix(environment):
    """Return the stable, environment-specific prefix used by automated DCNs."""
    environment = re.sub(r"[^A-Z0-9_-]", "", str(environment or "TEST").upper()) or "TEST"
    return f"Automated {environment} DCN"


def _automatic_dcn_name(change_summary, part_numbers, source_name="", environment="TEST"):
    """Build a stable DCN name when the operator does not supply one."""
    prefix = _dcn_name_prefix(environment)
    summary = " ".join(str(change_summary or "").split())
    if summary:
        summary = re.sub(r"^Automated\s+[A-Z0-9_-]+\s+DCN\b", prefix, summary, flags=re.I)
        return summary[:256]
    source = os.path.basename(str(source_name or ""))
    suffix = f" from {source}" if source else (f" - {len(part_numbers)} PARTS" if part_numbers else "")
    return f"{prefix}{suffix}"[:256]


def _new_job():
    job_id = str(uuid.uuid4())[:8]
    _jobs[job_id] = {
        "status": "running", "steps": [], "result": None, "error": None,
        "pipeline": {"stage": "validate", "state": "active", "message": "Request accepted; validating inputs."},
    }
    return job_id


def _pipeline(job_id, stage, message, state="active"):
    _jobs[job_id]["pipeline"] = {"stage": stage, "state": state, "message": message}
    _jobs[job_id]["steps"].append(f"[{stage.upper()}] {message}")
    getattr(log, "error" if state == "error" else "info")(f"job={job_id} stage={stage} {message}")


def _run_bg(job_id, fn, *args, **kwargs):
    def target():
        try:
            result = fn(*args, steps=_jobs[job_id]["steps"], **kwargs)
            if _jobs[job_id].get("status") == "cancelled":
                return
            _jobs[job_id]["result"] = result
            _jobs[job_id]["status"] = (
                "awaiting_approval" if result and result.get("requires_approval") else "done"
            )
        except Exception as exc:
            _jobs[job_id]["error"] = str(exc)
            _jobs[job_id]["status"] = "error"
            current = _jobs[job_id].get("pipeline", {}).get("stage", "validate")
            _pipeline(job_id, current, f"{type(exc).__name__}: {exc}", "error")
    threading.Thread(target=target, daemon=True).start()


# ── Page ──────────────────────────────────────────────────────────────────────

@windchill_automation_bp.route("/windchill-automation")
def windchill_automation_page():
    log.info("Windchill Automation page loaded")
    return render_template("windchill_automation.html")


# ── Environment ───────────────────────────────────────────────────────────────

@windchill_automation_bp.route("/api/windchill-automation/set-environment", methods=["POST"])
def set_environment_api():
    data = request.json or {}
    env  = data.get("environment", "TEST")
    try:
        from Windchill_automation.module.wc_driver import set_environment, ENVIRONMENTS
        result = set_environment(env)
        log.info(f"Environment switched to {env}")
        return jsonify(result)
    except Exception as exc:
        log.error(f"set_environment error: {exc}")
        return jsonify({"success": False, "message": str(exc)}), 500


@windchill_automation_bp.route("/api/windchill-automation/get-environment", methods=["GET"])
def get_environment_api():
    try:
        from Windchill_automation.module.wc_driver import get_active_environment, ENVIRONMENTS
        info = get_active_environment()
        info["available"] = list(ENVIRONMENTS.keys())
        return jsonify(info)
    except Exception as exc:
        return jsonify({"success": False, "message": str(exc)}), 500


# ── Environment registry (register / list / remove custom environments) ──────

@windchill_automation_bp.route("/api/windchill-automation/environments", methods=["GET"])
def list_environments_api():
    try:
        from Windchill_automation.module.wc_driver import list_environments
        return jsonify({"success": True, "environments": list_environments()})
    except Exception as exc:
        return jsonify({"success": False, "message": str(exc)}), 500


@windchill_automation_bp.route("/api/windchill-automation/environments", methods=["POST"])
def add_environment_api():
    data = request.json or {}
    try:
        from Windchill_automation.module.wc_driver import add_environment
        result = add_environment(data.get("name", ""), data.get("base_url", ""))
        log.info(f"Environment registered: {result}")
        return jsonify(result), (200 if result.get("success") else 400)
    except Exception as exc:
        log.error(f"add_environment error: {exc}")
        return jsonify({"success": False, "message": str(exc)}), 500


@windchill_automation_bp.route("/api/windchill-automation/environments/seed-defaults", methods=["POST"])
def seed_default_environments_api():
    try:
        from Windchill_automation.module.wc_driver import seed_default_environments
        result = seed_default_environments()
        log.info(f"Seeded default environments: {result.get('added')}")
        return jsonify(result)
    except Exception as exc:
        log.error(f"seed_default_environments error: {exc}")
        return jsonify({"success": False, "message": str(exc)}), 500


@windchill_automation_bp.route("/api/windchill-automation/environments/<key>", methods=["DELETE"])
def remove_environment_api(key):
    try:
        from Windchill_automation.module.wc_driver import remove_environment
        result = remove_environment(key)
        return jsonify(result), (200 if result.get("success") else 400)
    except Exception as exc:
        log.error(f"remove_environment error: {exc}")
        return jsonify({"success": False, "message": str(exc)}), 500


# ── Connection ────────────────────────────────────────────────────────────────

@windchill_automation_bp.route("/api/windchill-automation/launch-edge", methods=["POST"])
def launch_edge_api():
    data        = request.json or {}
    environment = data.get("environment")          # optional; keeps current if omitted
    try:
        from Windchill_automation.module.wc_driver import launch_edge
        result = launch_edge(environment=environment)
        log.info(f"Edge launched — env={result.get('environment', '?')}")
        return jsonify(result)
    except Exception as exc:
        log.error(f"launch_edge error: {exc}")
        return jsonify({"success": False, "message": str(exc)}), 500


@windchill_automation_bp.route("/api/windchill-automation/test-connection", methods=["POST"])
def test_connection_api():
    try:
        from Windchill_automation.module.wc_driver import test_connection
        result = test_connection()
        return jsonify(result)
    except Exception as exc:
        return jsonify({"success": False, "message": str(exc)}), 500


# ── Products ──────────────────────────────────────────────────────────────────

@windchill_automation_bp.route("/api/windchill-automation/get-products", methods=["POST"])
def get_products_api():
    try:
        from Windchill_automation.module.environment_workflows import workflow_for
        steps = []
        workflow = workflow_for()
        prods = workflow.load_products(steps=steps)
        return jsonify({
            "success": True,
            "products": prods,
            "method3_lifecycle_states": method3_lifecycle_states(),
            "method3_part_categories": method3_part_categories(),
            "steps": steps,
        })
    except Exception as exc:
        log.error(f"get_products error: {exc}")
        return jsonify({"success": False, "message": str(exc), "products": []}), 500


# ── Search ────────────────────────────────────────────────────────────────────

@windchill_automation_bp.route("/api/windchill-automation/search", methods=["POST"])
def search_api():
    data              = request.json or {}
    product           = data.get("product", "")
    part_types        = data.get("part_types", ["wt.part.WTPart"])
    lifecycle_states  = data.get("lifecycle_states", [])
    keyword           = data.get("keyword", "")

    if not product:
        return jsonify({"success": False, "message": "Product name is required"}), 400

    job_id = _new_job()
    log.info(f"Search job {job_id} started — product={product}")

    def _run(steps):
        from Windchill_automation.module.wc_driver import build_driver
        from Windchill_automation.module.wc_search import search_parts
        driver = build_driver()
        return search_parts(driver, product, part_types, lifecycle_states, keyword, steps)

    _run_bg(job_id, _run)
    return jsonify({"job_id": job_id})


# ── Where Used ────────────────────────────────────────────────────────────────

@windchill_automation_bp.route("/api/windchill-automation/where-used", methods=["POST"])
def where_used_api():
    data  = request.json or {}
    parts = data.get("parts", [])

    if not parts:
        return jsonify({"success": False, "message": "No parts provided"}), 400

    job_id = _new_job()
    log.info(f"Where-used job {job_id} started — {len(parts)} part(s)")

    def _run(steps):
        from Windchill_automation.module.wc_driver import build_driver
        from Windchill_automation.module.wc_where_used import find_where_used
        driver = build_driver()
        return find_where_used(driver, parts, steps)

    _run_bg(job_id, _run)
    return jsonify({"job_id": job_id})


# ── Create CN ─────────────────────────────────────────────────────────────────

@windchill_automation_bp.route("/api/windchill-automation/create-cn", methods=["POST"])
def create_cn_api():
    data            = request.json or {}
    product         = data.get("product", "")
    cn_name         = data.get("cn_name", "")
    cn_description  = data.get("cn_description", "")
    parts           = data.get("parts", [])

    if not product or not cn_name:
        return jsonify({"success": False, "message": "product and cn_name are required"}), 400

    job_id = _new_job()
    log.info(f"Create-CN job {job_id} started — product={product}, name={cn_name}")

    def _run(steps):
        from Windchill_automation.module.wc_driver import build_driver
        from Windchill_automation.module.wc_change_notice import create_change_notice
        driver = build_driver()
        return create_change_notice(driver, product, cn_name, cn_description, parts, steps)

    _run_bg(job_id, _run)
    return jsonify({"job_id": job_id})


# ── Excel file parsing ────────────────────────────────────────────────────────

@windchill_automation_bp.route("/api/windchill-automation/parse-excel", methods=["POST"])
def parse_excel_api():
    """
    Parse an uploaded Excel/CSV file and return the extracted part numbers.
    Accepts multipart/form-data with fields: file, column (optional).
    """
    if "file" not in request.files:
        return jsonify({"success": False, "message": "No file uploaded"}), 400

    f           = request.files["file"]
    column_hint = request.form.get("column", "").strip() or None
    filename    = f.filename or "upload.xlsx"

    try:
        file_bytes = f.read()
        from Windchill_automation.module.wc_excel import parse_part_numbers
        result = parse_part_numbers(file_bytes, filename, column_hint)
        log.info(
            f"Excel parse: {filename} → {len(result.get('part_numbers', []))} part(s) "
            f"(column: {result.get('column', '?')})"
        )
        return jsonify(result)
    except Exception as exc:
        log.error(f"parse_excel error: {exc}")
        return jsonify({"success": False, "message": str(exc)}), 500


# ── Test Scenarios ────────────────────────────────────────────────────────────
#
# Scenario 1 — Create DCN from Excel part numbers
# Scenario 2 — Validate Part Existence from Excel
# Scenario 3 — Bulk Where-Used Report from Excel

@windchill_automation_bp.route("/api/windchill-automation/scenario/method3-sample", methods=["POST"])
def scenario_method3_sample():
    """Randomly sample released Parts from the selected product context."""
    data = request.json or {}
    environment = str(data.get("environment", "TEST")).strip().upper()
    product = str(data.get("product", "")).strip()
    state = str(data.get("state", "")).strip()
    category = str(data.get("category", "")).strip()
    try:
        count = int(data.get("count", 0))
    except (TypeError, ValueError):
        count = 0
    if environment not in {"QA", "TEST", "DEVA"}:
        return jsonify({"success": False, "message": "Method 3 supports QA, TEST, and DEVA"}), 400
    if not product:
        return jsonify({"success": False, "message": "product is required"}), 400
    if state not in set(method3_lifecycle_states()):
        return jsonify({"success": False, "message": "Select a supported released state"}), 400
    category_rule = method3_category_rule(category)
    if not category_rule:
        return jsonify({"success": False, "message": "Select a supported part category"}), 400
    product_scope = category_rule.get("product_scope", "")
    if product_scope and product_scope.casefold() not in product.casefold():
        return jsonify({"success": False, "message": f"{category} is available only in {product_scope}"}), 400
    if count < 1 or count > 200:
        return jsonify({"success": False, "message": "Number of objects must be between 1 and 200"}), 400

    job_id = _new_job()

    def _run(steps):
        from Windchill_automation.module.wc_driver import (
            build_driver, debug_port_ready, launch_edge, set_environment,
        )
        from Windchill_automation.module.environment_methods import method_for

        _pipeline(job_id, "environment", f"Connecting Method 3 to {environment}.")
        selected = set_environment(environment)
        if not selected.get("success"):
            message = selected.get("message") or "Environment selection failed."
            _pipeline(job_id, "environment", message, "error")
            return {"success": False, "message": message, "steps": steps}
        debug_port = selected.get("debug_port")
        if not debug_port_ready(timeout=2):
            launched = launch_edge(environment)
            if not launched.get("success"):
                message = launched.get("message") or f"Could not launch Edge for {environment}."
                _pipeline(job_id, "environment", message, "error")
                return {"success": False, "message": message, "steps": steps}
        try:
            driver = build_driver()
        except Exception as exc:
            message = f"Could not attach to Edge for {environment} on port {debug_port}: {exc}"
            _pipeline(job_id, "environment", message, "error")
            return {"success": False, "message": message, "steps": steps}
        _pipeline(job_id, "environment", f"Connected to {environment}.", "complete")
        _pipeline(job_id, "lookup", f"Filtering {product} Folder Contents to {category} Parts and {state}.")
        result = method_for(environment, "method3").collect_random_released_parts(
            driver, product, state, count, steps, category=category,
        )
        parts = result["selected"]
        _pipeline(
            job_id, "lookup",
            f"Randomly selected {len(parts)} of {result['available_count']} eligible Parts.",
            "complete",
        )
        from Windchill_automation.module.wc_change_notice import default_dcn_fields
        from Windchill_automation.module.environment_workflows import workflow_for
        numbers = [part["number"] for part in parts]
        summary = f"Automated {environment} DCN from {len(parts)} randomly selected {category} {state} Parts"
        cn_name = _automatic_dcn_name(summary, numbers, "Method 3", environment)
        description = _dcn_description(summary, numbers)
        mandatory_fields = default_dcn_fields(parts)
        approval_parts = [{
            "number": part.get("number", ""), "url": part.get("url", ""),
            "version": part.get("version", ""), "state": part.get("state", ""),
            "context": product, "created": part.get("created", ""),
            "modified": part.get("modified", ""), "action": _lifecycle_route(part.get("state")),
        } for part in parts]
        approval = {
            "requires_approval": True, "environment": environment,
            "product": product, "product_options": [product],
            "cn_name": cn_name, "name_prefix": _dcn_name_prefix(environment),
            "description": description, "mandatory_fields": mandatory_fields,
            "field_options": workflow_for(environment).field_options(mandatory_fields["template"]),
            "parts": approval_parts, "not_found": [], "source_name": "Method 3",
            "workflow_method": "method3", "available_count": result["available_count"],
            "selection_state": state, "search_export": result.get("export_name"),
            "part_category": category,
            "search_export_path": result.get("export_path"),
        }

        def _resume(steps):
            approved_fields = _jobs[job_id].pop("approved_fields", mandatory_fields)
            approved_product = str(_jobs[job_id].pop("approved_product", product) or "").strip()
            approved_name = str(_jobs[job_id].pop("approved_name", cn_name) or "").strip()
            approved_description = str(
                _jobs[job_id].pop("approved_description", description) or ""
            ).strip()
            hold_before_submit = bool(_jobs[job_id].pop("hold_before_submit", False))
            template = str(approved_fields.get("template") or "")
            is_np = bool(re.search(r"\bStage\s+NP\s+DCN\b", template, re.I))
            creation_parts = [part for part in parts if _is_np_released_state(part.get("state"))] if is_np else parts
            if not creation_parts:
                raise ValueError("The selected lifecycle state has no parts eligible for the approved DCN template")
            _pipeline(job_id, "compose", "Approval received; continuing in the preserved Method 3 Edge window.")
            if is_np:
                from importlib import import_module
                method_module = import_module(
                    f"Windchill_automation.module.environment_methods.{environment}.NP_DCN.method2"
                )
            else:
                method_module = method_for(environment, "method2")
            cn_result = method_module.create_change_notice_from_search_results(
                driver, approved_product, approved_name, approved_description, creation_parts, steps,
                dcn_fields=approved_fields, hold_before_submit=hold_before_submit,
                selection_source="context_folder",
            )
            cn_result.update({
                "environment": environment, "product": approved_product,
                "cn_name": approved_name, "source_name": "Method 3",
                "requested_parts": numbers, "workflow_method": "method3",
                "found_count": len(creation_parts), "not_found": [],
                "environment_url": selected.get("base_url") or "",
                "search_export": result.get("export_name"),
                "search_export_path": result.get("export_path"),
                "search_exported_rows": result.get("available_count", 0),
            })
            if cn_result.get("success") and not cn_result.get("held_before_submit"):
                history_path = workflow_for(environment).record_created_dcn(
                    cn_result, job_id=job_id, source_name="Method 3", part_numbers=numbers,
                )
                cn_result["history_path"] = history_path
                if not history_path:
                    raise RuntimeError(
                        f"Verified DCN {cn_result.get('cn_number') or ''} was not written to history"
                    )
                steps.append(
                    f"Recorded DCN {cn_result.get('cn_number')} in {history_path}"
                )
                _pipeline(job_id, "review", f"Method 3 created DCN {cn_result.get('cn_number') or ''}.", "complete")
            elif not cn_result.get("success"):
                _pipeline(job_id, "compose", cn_result.get("message") or "Method 3 creation failed.", "error")
            return cn_result

        _jobs[job_id]["resume"] = _resume
        _pipeline(job_id, "approve", "Folder selection is preserved in Edge. Review and approve the DCN/DCT values.")
        return approval

    _run_bg(job_id, _run)
    return jsonify({"success": True, "job_id": job_id})


@windchill_automation_bp.route("/api/windchill-automation/scenario/dcn-from-excel", methods=["POST"])
@windchill_automation_bp.route("/api/windchill-automation/scenario/dcn-from-parts", methods=["POST"])
def scenario_dcn_from_excel():
    """
    Create a DCN from pasted or Excel-derived part numbers.

    Expects JSON: { environment, product, cn_name, change_summary,
                    cn_description, part_numbers: [str, ...] }
    Searches exact part numbers, deduplicates them, and creates one DCN with a
    shared summary and auditable affected-part list.
    """
    data           = request.json or {}
    product        = data.get("product", "")
    cn_name        = data.get("cn_name", "")
    cn_description = data.get("cn_description", "")
    change_summary = data.get("change_summary", "")
    source_name     = data.get("source_name", "")
    environment    = str(data.get("environment", "TEST")).strip().upper()
    workflow_method = str(data.get("workflow_method", "method1")).strip().lower()
    dcn_stage = str(data.get("dcn_stage", "")).strip().upper()
    lookup_mode = str(data.get("lookup_mode", "advanced_search")).strip().lower()
    prevalidated_parts = data.get("prevalidated_parts") or []
    if lookup_mode == "context_folder":
        wtpart_numbers, cad_numbers, excluded_documents = part_numbers, [], []
    part_numbers   = _normalise_part_numbers(data.get("part_numbers", []))
    wtpart_numbers, cad_numbers, excluded_documents = _classify_requested_objects(part_numbers)
    cn_name = str(cn_name or "").strip() or _automatic_dcn_name(
        change_summary, part_numbers, data.get("source_name", ""), environment
    )
    name_prefix = _dcn_name_prefix(environment)

    if not product:
        return jsonify({"success": False, "message": "product is required"}), 400
    if not part_numbers:
        return jsonify({"success": False, "message": "part_numbers list is empty"}), 400
    if workflow_method not in {"method1", "method2"}:
        return jsonify({"success": False, "message": "workflow_method must be method1 or method2"}), 400
    if dcn_stage not in {"", "NP"}:
        return jsonify({"success": False, "message": "dcn_stage must be NP when supplied"}), 400
    if lookup_mode not in {"advanced_search", "context_folder"}:
        return jsonify({"success": False, "message": "Unsupported lookup_mode"}), 400
    if lookup_mode == "context_folder" and not prevalidated_parts:
        return jsonify({"success": False, "message": "Method 3 folder results are required"}), 400

    job_id = _new_job()
    log.info(f"Scenario DCN-from-Excel job {job_id} — {len(part_numbers)} part(s), product={product}")

    def _run(steps):
        from Windchill_automation.module.wc_driver import (
            build_driver, debug_port_ready, launch_edge, set_environment,
        )
        from Windchill_automation.module.wc_batch_search import batch_search_wtparts
        from Windchill_automation.module.wc_change_notice import default_dcn_fields
        from Windchill_automation.module.environment_workflows import workflow_for

        _pipeline(job_id, "environment", f"Confirming target environment {environment} and Edge session.")
        selected = set_environment(environment)
        if not selected.get("success"):
            _pipeline(job_id, "environment", selected.get("message") or "Environment selection failed.", "error")
            return {"success": False, "message": selected.get("message"), "steps": steps}
        debug_port = selected.get("debug_port")
        if not debug_port_ready(timeout=2):
            _pipeline(
                job_id, "environment",
                f"No reusable Edge session on port {debug_port}; launching Edge for {environment}.",
            )
            launched = launch_edge(environment)
            if not launched.get("success"):
                message = launched.get("message") or f"Could not launch Edge for {environment}."
                _pipeline(job_id, "environment", message, "error")
                return {"success": False, "message": message, "steps": steps}
        _pipeline(job_id, "environment", f"Edge debug port {debug_port} is ready; attaching automation session.")
        try:
            driver = build_driver()
        except Exception as exc:
            message = (
                f"Could not attach to Edge for {environment} on port {debug_port}: {exc}. "
                "Use Launch Edge, complete any sign-in prompt, then drop the workbook again."
            )
            _pipeline(job_id, "environment", message, "error")
            return {"success": False, "message": message, "steps": steps}
        _pipeline(job_id, "environment", f"Connected to {environment}; starting exact part lookup.", "complete")

        steps.append(f"Create DCN in {environment} — {len(part_numbers)} exact part number(s) to look up")
        steps.append(f"Product: {product}  |  CN name: {cn_name}")

        _pipeline(job_id, "lookup", (
            f"Using {len(prevalidated_parts)} Parts selected directly from the product context folder."
            if lookup_mode == "context_folder" else
            f"Running one WTPart Advanced Search for {len(wtpart_numbers)} number(s), then exporting XLSX."
        ))
        if cad_numbers:
            steps.append(
                f"Deferred {len(cad_numbers)} CAD document(s) from lookup; "
                "they will be added directly to DCT Resulting Objects."
            )
        if excluded_documents:
            steps.append(
                f"Excluded {len(excluded_documents)} non-WTPart file(s) from lookup: "
                + ", ".join(excluded_documents)
            )
        if not wtpart_numbers:
            message = "No WTPart numbers remain after excluding document file extensions."
            _pipeline(job_id, "lookup", message, "error")
            return {
                "success": False, "message": message,
                "excluded_documents": excluded_documents, "steps": steps,
            }
        if lookup_mode == "context_folder":
            allowed_numbers = {number.casefold() for number in wtpart_numbers}
            found_parts = []
            for raw_part in prevalidated_parts:
                if not isinstance(raw_part, dict):
                    continue
                number = str(raw_part.get("number") or "").strip()
                state = str(raw_part.get("state") or "").strip()
                if number.casefold() not in allowed_numbers or not _is_np_released_state(state):
                    continue
                found_parts.append({
                    "number": number,
                    "state": state,
                    "version": str(raw_part.get("version") or "").strip(),
                    "oid": str(raw_part.get("url") or raw_part.get("oid") or "").strip(),
                    "url": str(raw_part.get("url") or "").strip(),
                    "context": product,
                })
            batch_result = {"parts": found_parts, "not_found": []}
            steps.append(
                f"Method 3 used {len(found_parts)} released Parts from Folder Contents; Advanced Search was skipped."
            )
        elif workflow_method == "method2":
            from Windchill_automation.module.method2.lookup_advanced_search import (
                run_lookup_advanced_search,
            )
            batch_result = run_lookup_advanced_search(
                driver, wtpart_numbers, steps, product_name=product,
                progress=lambda message: _pipeline(job_id, "lookup", message),
            )
        else:
            batch_result = batch_search_wtparts(
                driver, wtpart_numbers, steps, product_name=product,
                progress=lambda message: _pipeline(job_id, "lookup", message),
            )
        found_parts = batch_result.get("parts") or []
        not_found = batch_result.get("not_found") or []

        # Deduplicate by part number
        seen, unique_parts = set(), []
        for p in found_parts:
            key = p.get("number", "")
            if key and key not in seen:
                seen.add(key)
                unique_parts.append(p)

        steps.append(
            f"Lookup complete — {len(unique_parts)} found, "
            f"{len(not_found)} not found: {not_found or 'none'}"
        )
        revision_results = []
        for part in unique_parts:
            version = str(part.get("version") or "").strip()
            revision = str(part.get("revision") or (version.split(".", 1)[0] if version else "")).strip()
            part["revision"] = revision
            label = (
                f"WTPart {part.get('number')} found — Revision {revision or 'not displayed'}, "
                f"Version {version or 'not displayed'}"
            )
            revision_results.append({
                "number": part.get("number", ""),
                "revision": revision,
                "version": version,
                "state": part.get("state", ""),
            })
            steps.append(label)

        if not unique_parts:
            _pipeline(job_id, "lookup", "No eligible WTParts were found; creation stopped.", "error")
            return {
                "success":    False,
                "message":    "None of the requested part numbers were found in Windchill.",
                "not_found":  not_found,
                "steps":      steps,
            }

        _pipeline(job_id, "route", f"Classifying {len(unique_parts)} part(s) by lifecycle state for affected/resulting routing.")
        lifecycle_labels = [
            "{}: {}".format(p.get("number"), p.get("state") or "Unknown")
            for p in unique_parts
        ]
        steps.append("Lifecycle states: " + ", ".join(lifecycle_labels))
        excluded_lifecycle = []
        eligible_parts = []
        for part in unique_parts:
            if _lifecycle_route(part.get("state")) == "exclude":
                state = str(part.get("state") or "Unknown")
                excluded_lifecycle.append({
                    **part,
                    "exclusion_reason": f"{state}: lifecycle state is not eligible for a new DCN",
                })
            else:
                eligible_parts.append(part)
        if excluded_lifecycle:
            labels = ", ".join(
                f"{p.get('number') or '?'} ({p.get('state') or 'Unknown'})"
                for p in excluded_lifecycle
            )
            steps.append(f"Ignored lifecycle-ineligible object(s): {labels}")
        unique_parts = eligible_parts
        if not unique_parts:
            message = "No P - Manufacturing Released WTParts remain after lifecycle exclusions."
            _pipeline(job_id, "route", message, "error")
            return {"success": False, "message": message, "not_found": not_found, "steps": steps}
        unsupported = [p for p in unique_parts if not _lifecycle_route(p.get("state"))]
        if unsupported:
            labels = ", ".join(f"{p.get('number')} ({p.get('state') or 'Unknown'})" for p in unsupported)
            _pipeline(job_id, "route", f"Review required for unsupported lifecycle state(s): {labels}", "error")
            return {"success": False, "message": f"Unsupported lifecycle state(s): {labels}", "not_found": not_found, "steps": steps}

        product_options = workflow_for(environment).load_products(driver, steps)
        dcn_product, part_contexts = _select_dcn_product(
            unique_parts, product, product_options
        )
        if len(part_contexts) > 1:
            steps.append(
                f"Parts span multiple contexts ({', '.join(part_contexts)}); "
                f"using {dcn_product} for DCN creation."
            )
        else:
            steps.append(f"Using part context {dcn_product} for DCN creation.")
        automatic_summary = change_summary or f"{name_prefix} for {len(part_numbers)} validated part number(s)."
        description = _dcn_description(automatic_summary, part_numbers, cn_description)
        steps.append(f"Description includes the shared summary and all {len(part_numbers)} requested part number(s).")
        approval_parts = [{
            "number": p.get("number", ""),
            "url": p.get("oid", p.get("url", "")),
            "version": p.get("version", ""),
            "state": p.get("state", ""),
            "context": p.get("context", ""),
            "created": p.get("created", p.get("created_on", "")),
            "modified": p.get("modified", p.get("last_modified", "")),
            "action": _lifecycle_route(p.get("state")),
        } for p in unique_parts]
        mandatory_fields = default_dcn_fields(unique_parts)
        if dcn_stage == "NP":
            mandatory_fields.update({
                "template": "Stage NP DCN",
                "reason_code": "NP - Service",
                "release_target": "Non Production",
            })
        approval = {
            "requires_approval": True,
            "product": dcn_product,
            "product_options": product_options,
            "environment": environment,
            "cn_name": cn_name,
            "name_prefix": name_prefix,
            "description": description,
            "mandatory_fields": mandatory_fields,
            "field_options": workflow_for(environment).field_options(
                mandatory_fields["template"]
            ),
            "parts": approval_parts,
            "cad_numbers": cad_numbers,
            "not_found": not_found,
            "source_name": source_name,
            "workflow_method": workflow_method,
        }

        from Windchill_automation.module.dcn_precreation_report import generate_precreation_report
        report_id = f"DCN-RPT-{datetime.now().strftime('%Y%m%d')}-{job_id.upper()}"
        report_path = generate_precreation_report(
            report_id=report_id,
            job_id=job_id, environment=environment, product=dcn_product, cn_name=cn_name,
            fields=mandatory_fields, included=approval_parts,
            excluded=excluded_lifecycle, not_found=not_found, source_name=source_name,
        )
        _jobs[job_id]["precreation_report_id"] = report_id
        _jobs[job_id]["precreation_report_path"] = report_path
        approval["precreation_report_url"] = f"/api/windchill-automation/job/{job_id}/precreation-report"
        approval["precreation_report_id"] = report_id
        approval["excluded_parts"] = excluded_lifecycle
        steps.append(f"Generated pre-creation Excel report: {os.path.basename(report_path)}")

        def _resume(steps):
            hold_before_submit = bool(_jobs[job_id].pop("hold_before_submit", False))
            approved_fields = _jobs[job_id].pop(
                "approved_fields", approval["mandatory_fields"]
            )
            approved_product = str(
                _jobs[job_id].pop("approved_product", dcn_product) or ""
            ).strip()
            approved_name = str(
                _jobs[job_id].pop("approved_name", cn_name) or ""
            ).strip()
            approved_description = str(
                _jobs[job_id].pop("approved_description", description) or ""
            ).strip()
            template = str(approved_fields.get("template") or "")
            is_np = bool(re.search(r"\bStage\s+NP\s+DCN\b", template, re.I))
            creation_parts = unique_parts
            if is_np:
                ignored = [p for p in unique_parts if not _is_np_released_state(p.get("state"))]
                creation_parts = [p for p in unique_parts if _is_np_released_state(p.get("state"))]
                if ignored:
                    labels = ", ".join(
                        f"{p.get('number') or '?'} ({p.get('state') or 'Unknown'})"
                        for p in ignored
                    )
                    steps.append(f"Stage NP ignored non-released object(s): {labels}")
                if not creation_parts:
                    raise ValueError(
                        "Stage NP DCN requires at least one P - Manufacturing Released "
                        "or S - Service Released object"
                    )
            if not approved_product:
                raise ValueError("A product is required for DCN creation")
            if not approved_name.startswith(name_prefix):
                raise ValueError(f"DCN name must start with '{name_prefix}'")
            _pipeline(job_id, "compose", f"Approval received; creating DCN/DCT in {approved_product}.")
            steps.append(f"Creating Change Notice '{approved_name}' with {len(creation_parts)} validated object(s)...")
            use_search_result_creation = workflow_method == "method2"
            if use_search_result_creation:
                if is_np and str(environment).strip().upper() in {"TEST", "QA", "DEVA"}:
                    from importlib import import_module
                    environment_key = str(environment).strip().upper()
                    method_module = import_module(
                        "Windchill_automation.module.environment_methods."
                        f"{environment_key}.NP_DCN.method2"
                    )
                else:
                    from Windchill_automation.module.environment_methods import method_for
                    method_module = method_for(environment, "method2")
                cn_result = method_module.create_change_notice_from_search_results(
                    driver, approved_product, approved_name, approved_description, creation_parts, steps,
                    cad_numbers=cad_numbers, dcn_fields=approved_fields,
                    hold_before_submit=hold_before_submit,
                )
            else:
                from Windchill_automation.module.environment_methods import method_for
                method_module = method_for(environment, "method1")
                cn_result = method_module.create_change_notice(
                    driver, approved_product, approved_name, approved_description, creation_parts, steps,
                    cad_numbers=cad_numbers, dcn_fields=approved_fields,
                    hold_before_submit=hold_before_submit,
                )
            environment_url = selected.get("base_url") or ""
            for dcn in cn_result.get("latest_dcns") or []:
                if not dcn.get("url"):
                    dcn["url"] = environment_url
            cn_result.update({
                "product": approved_product, "part_contexts": part_contexts,
                "cn_name": approved_name,
                "environment": environment, "change_summary": change_summary,
                "environment_url": environment_url,
                "source_name": source_name, "requested_parts": part_numbers,
                "workflow_method": workflow_method,
                "found_count": len(unique_parts), "not_found": not_found,
                "not_found_count": len(not_found), "revision_results": revision_results,
                "excluded_documents": excluded_documents,
                "search_export": batch_result.get("export_name"),
                "search_export_path": batch_result.get("export_path"),
                "search_exported_rows": batch_result.get("exported_rows", 0),
            })
            if cn_result.get("held_before_submit"):
                _pipeline(
                    job_id, "review",
                    "Testing completed successfully: all validation and DCT processing passed; no Change Notice was submitted.",
                    "complete",
                )
            elif cn_result.get("success"):
                history_path = workflow_for(environment).record_created_dcn(
                    cn_result, job_id=job_id, source_name=source_name,
                    part_numbers=part_numbers,
                )
                cn_result["history_path"] = history_path
                if not history_path:
                    raise RuntimeError(
                        f"Verified DCN {cn_result.get('cn_number') or ''} was not written to history"
                    )
                steps.append(f"Recorded DCN {cn_result.get('cn_number')} in {history_path}")
                _pipeline(job_id, "review", f"Finished automatically. DCN {cn_result.get('cn_number') or 'created'} is ready for further processing.", "complete")
            else:
                _pipeline(job_id, "compose", cn_result.get("message") or "DCN preparation failed.", "error")
            return cn_result

        _jobs[job_id]["resume"] = _resume
        _pipeline(job_id, "approve", "Validation complete. Review the DCN/DCT values and part actions, then approve generation.", "active")
        return approval

    _run_bg(job_id, _run)
    return jsonify({"job_id": job_id})


@windchill_automation_bp.route("/api/windchill-automation/job/<job_id>/approve", methods=["POST"])
def approve_dcn_job(job_id):
    """Resume a validated DCN job only after an explicit operator approval."""
    job = _jobs.get(job_id)
    if not job:
        return jsonify({"success": False, "message": "Job not found"}), 404
    if job.get("status") != "awaiting_approval" or not callable(job.get("resume")):
        return jsonify({"success": False, "message": "Job is not awaiting approval"}), 409
    from Windchill_automation.module.wc_change_notice import validate_dcn_fields
    try:
        payload = request.get_json(silent=True) or {}
        submitted = payload.get("mandatory_fields")
        approved_product = str(payload.get("product") or "").strip()
        approved_name = str(payload.get("cn_name") or "").strip()
        approved_description = str(payload.get("cn_description") or "").strip()
        description_changed = bool(payload.get("description_changed", False))
        if submitted is not None:
            submitted = dict(submitted)
            submitted["mcn_planned_date"] = str(payload.get("mcn_planned_date") or "").strip()
        job["hold_before_submit"] = bool(payload.get("hold_before_submit", False))
        if submitted is None:
            submitted = (job.get("result") or {}).get("mandatory_fields")
        if submitted is not None:
            job["approved_fields"] = validate_dcn_fields(submitted)
        if approved_product:
            job["approved_product"] = approved_product
        if approved_name:
            expected_prefix = str((job.get("result") or {}).get("name_prefix") or "")
            if expected_prefix and not approved_name.startswith(expected_prefix):
                raise ValueError(f"DCN name must start with '{expected_prefix}'")
            if len(approved_name) > 256:
                raise ValueError("DCN name must be 256 characters or fewer")
            job["approved_name"] = approved_name
        if description_changed or ("description_changed" not in payload and approved_description):
            job["approved_description"] = approved_description
        result = job.get("result") or {}
        approved_template = str((job.get("approved_fields") or {}).get("template") or "")
        result_parts = result.get("parts") or []
        result_states = [
            re.sub(r"[^a-z]", "", str(part.get("state") or "").casefold())
            for part in result_parts
        ]
        is_np = bool(re.search(r"\bStage\s+NP\s+DCN\b", approved_template, re.I))
        if is_np:
            result_parts = [
                part for part in result_parts
                if _is_np_released_state(part.get("state"))
            ]
            if not result_parts:
                raise ValueError(
                    "Stage NP DCN requires at least one P - Manufacturing Released "
                    "or S - Service Released object"
                )
        report_parts = [
            {**part, "action": "resulting" if is_np else part.get("action")}
            for part in result_parts
        ]
        from Windchill_automation.module.dcn_precreation_report import generate_precreation_report
        report_path = generate_precreation_report(
            report_id=job.get("precreation_report_id") or f"DCN-RPT-{datetime.now().strftime('%Y%m%d')}-{job_id.upper()}",
            job_id=job_id,
            environment=result.get("environment", ""),
            product=approved_product or result.get("product", ""),
            cn_name=approved_name or result.get("cn_name", ""),
            fields=job.get("approved_fields") or result.get("mandatory_fields") or {},
            included=report_parts, excluded=result.get("excluded_parts") or [],
            not_found=result.get("not_found") or [], source_name=result.get("source_name", ""),
        )
        job["precreation_report_path"] = report_path
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400
    resume = job.pop("resume")
    job["status"] = "running"
    job["result"] = None
    job["error"] = None
    _run_bg(job_id, resume)
    return jsonify({"success": True, "job_id": job_id})


@windchill_automation_bp.route("/api/windchill-automation/job/<job_id>/precreation-report")
def download_precreation_report(job_id):
    """Download the server-generated report for this validated DCN job."""
    job = _jobs.get(job_id)
    path = str((job or {}).get("precreation_report_path") or "")
    if not path or not os.path.isfile(path):
        return jsonify({"success": False, "message": "Pre-creation report is not available"}), 404
    return send_file(path, as_attachment=True, download_name=os.path.basename(path))


@windchill_automation_bp.route("/api/windchill-automation/job/<job_id>/cancel", methods=["POST"])
def cancel_dcn_job(job_id):
    """Cancel a DCN workflow while it is paused at the approval gate."""
    job = _jobs.get(job_id)
    if not job:
        return jsonify({"success": False, "message": "Job not found"}), 404
    if job.get("status") != "awaiting_approval":
        return jsonify({
            "success": False,
            "message": "The workflow can only be cancelled before DCN/DCT generation starts",
        }), 409
    job.pop("resume", None)
    job["status"] = "cancelled"
    job["result"] = None
    job["error"] = None
    _pipeline(job_id, "approve", "Workflow cancelled by the operator; no DCN/DCT was created.", "complete")
    return jsonify({"success": True, "job_id": job_id, "status": "cancelled"})


def _select_dcn_product(parts, fallback="", product_options=None):
    """Choose the catalog product that owns the first distinct part context.

    Windchill exports a location rather than a pure product name in some
    environments (for example ``CEX-Compact/MigratedParts``).  The approval
    form and product navigation must use the exact name maintained in the
    shared Products worksheet, never that folder-qualified location.
    """
    contexts = []
    seen = set()
    for part in parts or []:
        context = str(part.get("context") or "").strip().lstrip("/")
        key = context.casefold()
        if context and key not in seen:
            seen.add(key)
            contexts.append(context)
    candidate = contexts[0] if contexts else str(fallback or "").strip()
    catalog = [str(value or "").strip() for value in product_options or []]
    catalog = [value for value in catalog if is_selectable_product(value)]
    if not is_selectable_product(candidate):
        candidate = ""
    normalized_candidate = str(candidate).replace("\\", "/").strip(" /").casefold()
    matches = [
        value for value in catalog
        if normalized_candidate == value.replace("\\", "/").strip(" /").casefold()
        or normalized_candidate.startswith(
            value.replace("\\", "/").strip(" /").casefold() + "/"
        )
    ]
    if matches:
        candidate = max(matches, key=len)
    elif catalog:
        fallback_key = _normalise_product_context(fallback)
        candidate = next(
            (value for value in catalog if _normalise_product_context(value) == fallback_key),
            candidate,
        )
    return candidate, contexts


def _normalise_product_context(value):
    """Compare Windchill product names with optional folder suffixes."""
    text = str(value or "").strip().replace("\\", "/").rstrip("/")
    return re.sub(r"/(?:parts|folders?)$", "", text, flags=re.I).strip().casefold()


@windchill_automation_bp.route("/api/windchill-automation/scenario/validate-parts", methods=["POST"])
def scenario_validate_parts():
    """
    Scenario: Verify which part numbers from an Excel file exist in Windchill.

    Expects JSON: { product, part_numbers: [str, ...] }
    Returns a found/not-found report without creating anything.
    """
    data         = request.json or {}
    product      = data.get("product", "")
    part_numbers = data.get("part_numbers", [])

    if not product:
        return jsonify({"success": False, "message": "product is required"}), 400
    if not part_numbers:
        return jsonify({"success": False, "message": "part_numbers list is empty"}), 400

    job_id = _new_job()
    log.info(f"Scenario Validate-Parts job {job_id} — {len(part_numbers)} part(s), product={product}")

    def _run(steps):
        from Windchill_automation.module.wc_driver import build_driver
        from Windchill_automation.module.wc_search import search_parts

        driver = build_driver()

        steps.append(f"Scenario: Validate Part Existence — {len(part_numbers)} part(s) to check")
        steps.append(f"Product: {product}")

        found_map = {}
        not_found = []

        for pn in part_numbers:
            steps.append(f"  Checking: {pn}")
            result = search_parts(driver, product, ["wt.part.WTPart"], [], pn, steps)
            hits = result.get("parts", []) if result.get("success") else []
            if hits:
                found_map[pn] = hits[0]   # keep first match details
            else:
                not_found.append(pn)

        steps.append(
            f"Validation complete — {len(found_map)}/{len(part_numbers)} found  |  "
            f"Missing: {not_found or 'none'}"
        )

        return {
            "success":       True,
            "found":         found_map,
            "not_found":     not_found,
            "found_count":   len(found_map),
            "total":         len(part_numbers),
            "summary":       f"{len(found_map)}/{len(part_numbers)} parts found in {product}",
            "steps":         steps,
        }

    _run_bg(job_id, _run)
    return jsonify({"job_id": job_id})


@windchill_automation_bp.route("/api/windchill-automation/scenario/bulk-where-used", methods=["POST"])
def scenario_bulk_where_used():
    """
    Scenario: Run Where-Used for every part number in an Excel file.

    Expects JSON: { product, part_numbers: [str, ...] }
    Returns a consolidated where-used map.
    """
    data         = request.json or {}
    product      = data.get("product", "")
    part_numbers = data.get("part_numbers", [])

    if not product:
        return jsonify({"success": False, "message": "product is required"}), 400
    if not part_numbers:
        return jsonify({"success": False, "message": "part_numbers list is empty"}), 400

    job_id = _new_job()
    log.info(f"Scenario Bulk-Where-Used job {job_id} — {len(part_numbers)} part(s)")

    def _run(steps):
        from Windchill_automation.module.wc_driver import build_driver
        from Windchill_automation.module.wc_search import search_parts
        from Windchill_automation.module.wc_where_used import find_where_used

        driver = build_driver()

        steps.append(f"Scenario: Bulk Where-Used — {len(part_numbers)} part(s)")
        steps.append(f"Product: {product}")

        # Step 1: find the part objects in Windchill
        parts_to_check = []
        not_found      = []

        for pn in part_numbers:
            steps.append(f"  Looking up: {pn}")
            result = search_parts(driver, product, ["wt.part.WTPart"], [], pn, steps)
            hits = result.get("parts", []) if result.get("success") else []
            if hits:
                parts_to_check.append(hits[0])
            else:
                not_found.append(pn)

        if not parts_to_check:
            return {
                "success":   False,
                "message":   "None of the Excel part numbers were found in Windchill.",
                "not_found": not_found,
                "steps":     steps,
            }

        steps.append(f"Running Where-Used for {len(parts_to_check)} found part(s)...")
        wu_result = find_where_used(driver, parts_to_check, steps)

        wu_result["not_found"]      = not_found
        wu_result["not_found_count"] = len(not_found)
        wu_result["checked_count"]  = len(parts_to_check)
        return wu_result

    _run_bg(job_id, _run)
    return jsonify({"job_id": job_id})


# ── Job polling ───────────────────────────────────────────────────────────────

@windchill_automation_bp.route("/api/windchill-automation/job/<job_id>")
def job_status_api(job_id):
    job = _jobs.get(job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    return jsonify({
        "status": job["status"],
        "steps":  job["steps"],
        "result": job["result"],
        "error":  job["error"],
        "pipeline": job.get("pipeline"),
    })


@windchill_automation_bp.route("/api/windchill-automation/dcn-history")
def dcn_history_api():
    """Return DCNs persisted in the shared Excel history workbook."""
    from Windchill_automation.module.dcn_history import load_dcn_history
    try:
        limit = min(max(int(request.args.get("limit", 100)), 1), 500)
    except (TypeError, ValueError):
        limit = 100
    rows = load_dcn_history(limit=limit)
    return jsonify({"success": True, "count": len(rows), "dcns": rows})
