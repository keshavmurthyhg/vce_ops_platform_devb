"""
windchill_automation_routes.py — Flask blueprint for Windchill Automation Test Automation.

All long-running operations (search, where-used, create CN, scenarios) run as
background threads and are polled via /api/windchill-automation/job/<id>.
"""
import os
import uuid
import threading

from flask import Blueprint, render_template, jsonify, request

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
        from Windchill_automation.module.wc_driver import build_driver
        from Windchill_automation.module.wc_search import get_products
        driver = build_driver()
        steps  = []
        prods  = get_products(driver, steps)
        return jsonify({"success": True, "products": prods, "steps": steps})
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

@windchill_automation_bp.route("/api/windchill-automation/scenario/dcn-from-excel", methods=["POST"])
def scenario_dcn_from_excel():
    """
    Scenario: Create DCN using part numbers read from an Excel file.

    Expects JSON: { product, cn_name, cn_description, part_numbers: [str, ...] }
    Searches for each part number in Windchill, deduplicates, then creates the CN.
    """
    data           = request.json or {}
    product        = data.get("product", "")
    cn_name        = data.get("cn_name", "")
    cn_description = data.get("cn_description", "")
    part_numbers   = data.get("part_numbers", [])

    if not product:
        return jsonify({"success": False, "message": "product is required"}), 400
    if not cn_name:
        return jsonify({"success": False, "message": "cn_name is required"}), 400
    if not part_numbers:
        return jsonify({"success": False, "message": "part_numbers list is empty — parse an Excel file first"}), 400

    job_id = _new_job()
    log.info(f"Scenario DCN-from-Excel job {job_id} — {len(part_numbers)} part(s), product={product}")

    def _run(steps):
        from Windchill_automation.module.wc_driver import build_driver
        from Windchill_automation.module.wc_search import search_parts
        from Windchill_automation.module.wc_change_notice import create_change_notice

        driver = build_driver()

        steps.append(f"Scenario: Create DCN from Excel — {len(part_numbers)} part number(s) to look up")
        steps.append(f"Product: {product}  |  CN name: {cn_name}")

        # Search for each part number individually using keyword filter
        found_parts = []
        not_found   = []

        for pn in part_numbers:
            steps.append(f"  Looking up: {pn}")
            result = search_parts(
                driver, product, ["wt.part.WTPart"], [], pn, steps
            )
            if result.get("success") and result.get("parts"):
                found_parts.extend(result["parts"])
            else:
                not_found.append(pn)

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

        if not unique_parts:
            return {
                "success":    False,
                "message":    "None of the Excel part numbers were found in Windchill.",
                "not_found":  not_found,
                "steps":      steps,
            }

        steps.append(f"Creating Change Notice '{cn_name}' with {len(unique_parts)} resulting object(s)...")
        cn_result = create_change_notice(
            driver, product, cn_name, cn_description, unique_parts, steps
        )
        cn_result["found_count"]    = len(unique_parts)
        cn_result["not_found"]      = not_found
        cn_result["not_found_count"] = len(not_found)
        return cn_result

    _run_bg(job_id, _run)
    return jsonify({"job_id": job_id})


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
    })
