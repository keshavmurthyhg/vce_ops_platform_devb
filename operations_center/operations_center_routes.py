import os
import pandas as pd
from io import BytesIO
from datetime import datetime, timezone
from pathlib import Path
from flask import (
    Blueprint,
    render_template,
    jsonify,
    send_file,
    request,
    Response,
)

from operations_center.module.ops_center_excel_refresh import refresh_power_query
from operations_center.module.ops_server_mapping import get_server_map_entries, save_server_map_entries
from operations_center.module.ops_ptc_auto_download import download_latest_ptc_csv
from operations_center.module.ops_servicenow_incident_download import download_incident_report
from operations_center.module.ops_center_service import get_operations_dashboard_data, _default_azure, filter_dashboard_range
from operations_center.module.ops_center_data_loader import (
    load_support_mails,
    load_support_mails_for_table,
    load_integration_failures,
    load_integration_failures_for_table,
)
from operations_center.module.ops_center_incident_loader import load_incidents_for_table
from common.utils.links import get_archive_incident_url, get_url, parse_ptc_cases
from operations_center.module.ops_azure_collector import azure_cases
from common.utils.user_group import load_group_mapping
from common.utils.preferences import load_preferences, save_preferences
from common.utils.custom_filters import apply_custom_filters
from common.utils.report_naming import report_filename
from common.utils.auth import current_user, module_has_capability
from windchill_monitoring.module.edge_manager import (
    DEBUG_PORT,
    build_driver,
    ensure_edge_debug_ready,
    is_debug_port_alive,
    preserve_application_tabs,
)
from windchill_monitoring.module.windchill_credentials import sign_in_if_needed

try:
    from common.logger import setup_logger
    log = setup_logger("operations_center")
except Exception:
    import logging
    log = logging.getLogger("operations_center")

# Calculate explicit absolute paths to your module's structure paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_DIR = os.path.join(BASE_DIR, 'templates')
STATIC_DIR = os.path.join(BASE_DIR, 'statics')

operations_center_bp = Blueprint(
    'operations_center',
    __name__,
    template_folder=TEMPLATE_DIR,
    static_folder=STATIC_DIR
)

# ── Support Email / Integration Failure automation (server-side scheduler) ──
from operations_center.module.ops_scheduler import start_scheduler as _start_ops_scheduler

# Starts once (idempotent) whichever entrypoint registers this blueprint —
# root app.py or the standalone operations_center/app.py.
_start_ops_scheduler()


def _record_ops_completion(tracker):
    """Persist and return the UTC completion time for one successful tracker run."""
    completed_at = datetime.now(timezone.utc).isoformat()
    save_preferences("ops_completion_times", {tracker: completed_at})
    return completed_at


def _prepare_operations_dashboard_data(refresh_azure=False):
    """Load, merge and filter the data used by both the page and refresh API."""
    dashboard_data = get_operations_dashboard_data(refresh_azure=refresh_azure)

    try:
        from operations_center.module.ops_user_stories_collector import load_user_stories_tracker
        merged = list(dashboard_data.get("azure_data", [])) + list(load_user_stories_tracker())
        merged.sort(key=lambda r: r.get("raw_created_date", ""), reverse=True)
        dashboard_data["azure_data"] = merged
    except Exception as exc:
        log.warning(f"Could not merge Azure user stories: {exc}")

    dashboard_data = _apply_ops_custom_filters(dashboard_data)

    # Recalculate after the merge (and custom filters). Previously summary was
    # calculated by ops_center_service from bugs alone, so the dashboard KPI
    # omitted every active User Story even though the Azure table contained it.
    ranges = load_preferences("ops", OPS_DEFAULTS).get("dashboard_data_ranges", {})
    azure_default = _default_azure(dashboard_data.get("azure_data", []))
    azure_range = ranges.get("azure", {})
    dashboard_data["azure_dashboard"] = filter_dashboard_range(azure_default, azure_range.get("mini_card_days", 0) if azure_range.get("mode") == "manual" else 0)
    dashboard_data.setdefault("summary", {})["azure_count"] = len(
        filter_dashboard_range(azure_default, azure_range.get("kpi_days", 0) if azure_range.get("mode") == "manual" else 0)
    )
    return dashboard_data


def _add_operations_links(dashboard_data):
    """Add browser links to API/page data without doing any source I/O."""
    for row in dashboard_data.get("incident_data", []):
        row["number_url"] = get_url("incident", row.get("Number"))
        row["archive_url"] = get_archive_incident_url(row.get("Number"))
        parsed = parse_ptc_cases(row.get("Vendor Ticket", ""))
        row["vendor_ticket_links"] = [
            {"display": display, "url": get_url("ptc case", num_id)}
            for display, num_id in parsed
        ]

    for row in dashboard_data.get("azure_data", []):
        row["number_url"] = get_url("azure bug", row.get("Number"))

    for row in dashboard_data.get("ptc_data", []):
        row["number_url"] = get_url("ptc case", row.get("Number"))

    return dashboard_data

# Bind both route variations so both entry points render the new layout shell
@operations_center_bp.route('/operations_center')
@operations_center_bp.route('/operations-center')
def operations_center_page():
    """Render the workspace shell immediately; data hydrates via the API."""

    # Collect Support Emails / Collect Integration Failures / Refresh Power
    # Query all reach out live (Outlook COM, Excel COM) — full_control only,
    # same risk class as windchill_monitoring's Selenium scraping endpoints.
    # KPI-tile clicks trigger these too, so the client needs to know not to.
    can_automate = module_has_capability(current_user(), "operations_center", "full_control")

    return render_template(
        "operations_center.html",
        support_data=[], failure_data=[], failure_dashboard=[],
        incident_data=[], azure_data=[], azure_dashboard=[], ptc_data=[],
        incident_dashboard=[], ptc_dashboard=[], summary={}, data_ages={},
        ops_can_automate=can_automate,
    )


@operations_center_bp.route("/api/operations-center/dashboard-data")
def operations_dashboard_data():
    """Return persisted dashboard data after the lightweight shell is visible."""
    try:
        dashboard_data = _add_operations_links(_prepare_operations_dashboard_data())
        return jsonify({"success": True, **dashboard_data})
    except Exception as exc:
        log.exception(f"Operations Center initial data load failed: {exc}")
        return jsonify({"success": False, "message": str(exc)}), 500

@operations_center_bp.route("/api/operations-center/export", methods=["POST"])
def export_operations_view():
    try:
        payload = request.get_json()
        rows = payload.get("rows", [])
        tracker = payload.get("tracker", "operations")
        df = pd.DataFrame(rows)
        output = BytesIO()
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name=tracker[:31])
        output.seek(0)
        return send_file(
            output,
            as_attachment=True,
            download_name=report_filename(tracker, "xlsx"),
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
    except Exception as e:
        log.exception(f"Export view failed: {e}")
        return jsonify({"success": False, "message": str(e)}), 500

@operations_center_bp.route("/api/operations-center/refresh")
def refresh_operations_data():
    tracker = (request.args.get("tracker") or "").strip().lower()
    dashboard_data = _add_operations_links(
        _prepare_operations_dashboard_data(refresh_azure=tracker == "azure")
    )
    completed_at = _record_ops_completion(tracker) if tracker in {
        "support", "failure", "incident", "azure", "ptc"
    } else None
    if completed_at:
        from notification_controls.alert_runner import run_current_ops_alerts_async
        run_current_ops_alerts_async()
    status_file = Path("data/refresh_status.txt")
    refresh_time = "Never"
    if status_file.exists():
        refresh_time = status_file.read_text(encoding="utf-8").strip()

    return jsonify({
        "success": True,
        "refresh_time": refresh_time,
        "support_data": dashboard_data["support_data"],
        "failure_data": dashboard_data["failure_data"],
        "failure_dashboard": dashboard_data["failure_dashboard"],
        "incident_data": dashboard_data["incident_data"],
        "incident_dashboard": dashboard_data["incident_dashboard"],
        "azure_data": dashboard_data["azure_data"],
        "azure_dashboard": dashboard_data["azure_dashboard"],
        "ptc_data": dashboard_data["ptc_data"],
        "ptc_dashboard": dashboard_data["ptc_dashboard"],
        "summary": dashboard_data["summary"],
        "data_ages": dashboard_data.get("data_ages", {}),
        "completed_at": completed_at,
        "completion_times": load_preferences("ops_completion_times", {})
    })


@operations_center_bp.route("/api/operations-center/completion-times")
def operations_completion_times():
    """Lightweight footer sync for server-scheduler and other browser tabs."""
    return jsonify({
        "success": True,
        "completion_times": load_preferences("ops_completion_times", {}),
    })


@operations_center_bp.route("/api/operations-center/download-snow-report", methods=["POST"])
def download_snow_report_route():
    """Retain a fresh ServiceNow export and merge it into data/Snow.xlsx."""
    try:
        result = download_incident_report()
        if result.get("success"):
            from notification_controls.alert_runner import run_current_ops_alerts_async
            run_current_ops_alerts_async()
        return jsonify(result), (200 if result.get("success") else 500)
    except Exception as e:
        log.exception(f"ServiceNow incident report download failed: {e}")
        return jsonify({"success": False, "file": None, "message": str(e)}), 500


@operations_center_bp.route("/api/operations-center/download-ptc-report", methods=["POST"])
def download_ptc_report_route():
    """Export PTC cases, update data/Ptc.csv, and persist run completion."""
    try:
        result = download_latest_ptc_csv()
        if result.get("success"):
            completed_at = result.get("completed_at") or datetime.now(timezone.utc).isoformat()
            save_preferences("ops_completion_times", {"ptc": completed_at})
            result["completed_at"] = completed_at
            from notification_controls.alert_runner import run_current_ops_alerts_async
            run_current_ops_alerts_async()
        return jsonify(result), (200 if result.get("success") else 500)
    except Exception as e:
        log.exception(f"PTC case report download failed: {e}")
        return jsonify({"success": False, "file": None, "message": str(e)}), 500

@operations_center_bp.route("/api/operations-center/refresh-power-query")
def refresh_power_query_route():
    result = refresh_power_query()
    if not result.get("success"):
        log.error(f"Power Query refresh failed: {result.get('message')}")
    else:
        log.info(f"Power Query refresh succeeded: {result.get('message')}")
    return jsonify(result)

@operations_center_bp.route("/api/operations-center/launch-edge-debug", methods=["POST"])
def launch_edge_debug_route():
    # A plain launcher opens only the durable hourly Windchill session.
    # SNOW/PTC/Azure collectors pass their own start URL when they are
    # actually triggered, so daily/custom jobs no longer open prematurely.
    from common.utils.links import WINDCHILL_AUTOMATION_URL
    try:
        if is_debug_port_alive():
            return jsonify({
                "success": True,
                "message": f"Edge debug is already running on port {DEBUG_PORT}.",
            })

        if not ensure_edge_debug_ready(start_url=WINDCHILL_AUTOMATION_URL, wait_secs=25):
            message = (
                f"Edge could not be launched or did not become reachable "
                f"on port {DEBUG_PORT}."
            )
            log.error(f"Launch Edge Debug failed: {message}")
            return jsonify({"success": False, "message": message}), 500

        driver = build_driver()
        preserve_application_tabs(driver)
        automatic_sign_in = sign_in_if_needed(driver)
        return jsonify({
            "success": True,
            "message": (
                f"Edge debug launched and is ready on port {DEBUG_PORT}. "
                + ("Saved Windchill credentials were submitted."
                   if automatic_sign_in else "Log in to Windchill if prompted.")
            ),
        })
    except Exception as e:
        log.exception(f"Launch Edge Debug failed: {e}")
        return jsonify({"success": False, "message": str(e)}), 500

@operations_center_bp.route("/api/operations-center/upload-data", methods=["POST"])
def upload_data_file():
    ALLOWED_DESTS = {"Snow.xlsx", "Azure.csv", "Ptc.csv", "AOM_user_stories.csv"}
    try:
        if "file" not in request.files:
            return jsonify({"success": False, "message": "No file"}), 400
        f = request.files["file"]
        dest = request.form.get("dest", "").strip()
        if dest not in ALLOWED_DESTS:
            return jsonify({"success": False, "message": "Invalid destination"}), 400
        data_dir = Path("data")
        data_dir.mkdir(parents=True, exist_ok=True)
        f.save(str(data_dir / dest))
        log.info(f"Uploaded data file: {dest}")
        return jsonify({"success": True, "message": f"Saved {dest}"})
    except Exception as e:
        log.exception(f"Upload data file failed: {e}")
        return jsonify({"success": False, "message": str(e)}), 500

@operations_center_bp.route("/api/refresh-status")
def get_refresh_status():
    status_file = Path("data/refresh_status.txt")
    return jsonify({"last_refresh": status_file.read_text(encoding="utf-8").strip() if status_file.exists() else "Never"})


def _get_records_limit():
    """Settings -> Automation -> "Records to collect" — how many items to
    pull from Outlook per collection run. Raise this if a high-volume period
    (e.g. a weekend integration outage) produced more than the default cap."""
    return load_preferences("ops", OPS_DEFAULTS).get("automation", {}).get("records_limit", 500)


def _get_tracker_date_range_preset(tracker_key):
    """Settings -> Automation -> per-tracker date-range preset. "none" keeps
    the original most-recent-N-regardless-of-date behavior."""
    trackers = load_preferences("ops", OPS_DEFAULTS).get("automation", {}).get("trackers", {})
    return trackers.get(tracker_key, {}).get("date_range_preset", "none")


@operations_center_bp.route("/api/operations-center/support-emails")
def collect_support_emails():
    """Collect support emails from Outlook and append to CSV history."""
    limit = _get_records_limit()
    date_range_preset = _get_tracker_date_range_preset("support")
    try:
        from operations_center.module.ops_support_email_collector import get_support_emails
        rows = get_support_emails(limit=limit, date_range_preset=date_range_preset)
        rows = load_support_mails(limit=0)
        from notification_controls.alert_runner import run_current_ops_alerts_async
        run_current_ops_alerts_async()
        log.info(f"Collected {len(rows)} support emails from Outlook (limit={limit}, date_range_preset={date_range_preset})")
        return jsonify({"success": True, "data": rows, "count": len(rows),
                        "completed_at": _record_ops_completion("support")})
    except Exception as e:
        log.exception(f"Support email collection failed (limit={limit}): {e}")
        return jsonify({"success": False, "message": str(e), "data": []}), 500


@operations_center_bp.route("/api/operations-center/integration-failures")
def collect_integration_failures():
    """Collect integration failures from Outlook and append to CSV history."""
    limit = _get_records_limit()
    date_range_preset = _get_tracker_date_range_preset("failure")
    try:
        from operations_center.module.ops_integration_failure_collector import get_integration_failures
        rows = get_integration_failures(limit=limit, date_range_preset=date_range_preset)
        rows = load_integration_failures(limit=0)
        from notification_controls.alert_runner import run_current_ops_alerts_async
        run_current_ops_alerts_async()
        log.info(f"Collected {len(rows)} integration failures from Outlook (limit={limit}, date_range_preset={date_range_preset})")
        return jsonify({"success": True, "data": rows, "count": len(rows),
                        "completed_at": _record_ops_completion("failure")})
    except Exception as e:
        log.exception(f"Integration failure collection failed (limit={limit}): {e}")
        return jsonify({"success": False, "message": str(e), "data": []}), 500


@operations_center_bp.route("/api/operations-center/support-email-table")
def support_email_table():
    """Return one cached Outlook-category sheet without running automation."""
    category = (request.args.get("category") or "Action Required").strip()
    rows = load_support_mails_for_table(category)
    return jsonify({"success": True, "category": category, "data": rows, "count": len(rows)})


@operations_center_bp.route("/api/operations-center/integration-failure-table")
def integration_failure_table():
    """Return one environment partition without running Outlook automation."""
    environment = (request.args.get("environment") or "PROD").strip().upper()
    rows = load_integration_failures_for_table(environment)
    return jsonify({"success": True, "environment": environment, "data": rows, "count": len(rows)})


@operations_center_bp.route("/api/operations-center/snow-incident-table")
def snow_incident_table():
    """Return one status partition without running browser automation."""
    status = (request.args.get("status") or "ON HOLD").strip().upper()
    rows = load_incidents_for_table(status)
    for row in rows:
        row["number_url"] = get_url("incident", row.get("Number"))
        row["archive_url"] = get_archive_incident_url(row.get("Number"))
    return jsonify({"success": True, "status": status, "data": rows, "count": len(rows)})


@operations_center_bp.route("/api/operations-center/run-automation-now", methods=["POST"])
def run_automation_now():
    """Manual force-run of the full support+failure automation, bypassing
    the scheduler's hourly due-check — used by the Restart Manager's
    "Run automation now" button so it can kick things off without anyone
    opening this module in a browser."""
    from operations_center.module.ops_scheduler import run_now
    try:
        return jsonify(run_now())
    except Exception as e:
        log.exception(f"Manual automation trigger failed: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


@operations_center_bp.route("/api/operations-center/user-groups")
def get_user_groups():
    """Return user→group mapping from data/user_group_mapping.csv (via the
    same common.utils.user_group loader the Search module uses)."""
    try:
        mapping = load_group_mapping()
        groups = dict(zip(mapping["Name"], mapping["Group"]))
        return jsonify({"success": True, "groups": groups})
    except Exception as e:
        log.exception(f"User group mapping load failed: {e}")
        return jsonify({"success": False, "groups": {}, "message": str(e)}), 500


# ── Preferences (automation scheduling + KPI-click behavior) ─────────────────
OPS_DEFAULTS = {
    "automation": {
        "master_enabled": True,
        # How many items to pull from Outlook per collection run (Support
        # Emails / PROD Failures), and how many CSV history rows to load for
        # display/filtering. Raise this if a high-volume period (e.g. a
        # weekend integration outage) produced more rows than the default
        # cap, otherwise a "Last 90 Days" filter can come up empty even
        # though the rows exist in history — they just got truncated out.
        "records_limit": 500,
        "trackers": {
            # date_range_preset restricts collection to a date window (in
            # addition to records_limit's count cap) — "none" preserves the
            # original behavior of most-recent-N regardless of date.
            "support":  {"enabled": True, "interval_minutes": 60, "paused_until": None, "date_range_preset": "none"},
            "failure":  {"enabled": True, "interval_minutes": 60, "paused_until": None, "date_range_preset": "none"},
            "incident": {"enabled": True, "interval_minutes": 60, "paused_until": None},
            "azure":    {"enabled": True, "interval_minutes": 60, "paused_until": None},
            "ptc":      {"enabled": True, "interval_minutes": 60, "paused_until": None},
        }
    },
    "kpi_click": {"trigger_automation": True, "open_table": True},
    "dashboard_data_ranges": {
        key: {
            "mode": "default",
            "kpi_days": 7 if key == "failure" else 0,
            "mini_card_days": 7 if key == "failure" else 0,
        }
        for key in ("support", "failure", "incident", "azure", "ptc")
    },
    "custom_filters": [],
    "dashboard_widgets": {
        "kpi_support": True, "kpi_failure": True, "kpi_incident": True,
        "kpi_azure": True, "kpi_ptc": True,
    }
}


def _apply_ops_custom_filters(dashboard_data):
    """Apply user-defined filters (Settings → Filtering tab) to each
    tracker's data before it's rendered/returned."""
    custom_filters = load_preferences("ops", OPS_DEFAULTS).get("custom_filters", [])
    if not custom_filters:
        return dashboard_data
    for tracker in ("support", "failure", "incident", "azure", "ptc"):
        key = f"{tracker}_data"
        if key in dashboard_data:
            dashboard_data[key] = apply_custom_filters(dashboard_data[key], custom_filters, tracker=tracker)
    return dashboard_data


@operations_center_bp.route("/api/operations-center/preferences", methods=["GET"])
def get_ops_preferences():
    return jsonify({"success": True, "preferences": load_preferences("ops", OPS_DEFAULTS)})


@operations_center_bp.route("/api/operations-center/preferences", methods=["POST"])
def save_ops_preferences():
    try:
        data = request.get_json(force=True) or {}
        # Read-only accounts reach this endpoint only through the Dashboard
        # settings tab (restoring a KPI tile they closed via its own ✕) — every
        # other preference (automation scheduling, custom filters, KPI-click
        # behavior) stays full_control-only no matter what a payload claims.
        if not module_has_capability(current_user(), "operations_center", "full_control"):
            data = {"dashboard_widgets": data["dashboard_widgets"]} if "dashboard_widgets" in data else {}
        dashboard_ranges = data.get("dashboard_data_ranges")
        if dashboard_ranges is not None:
            if not isinstance(dashboard_ranges, dict):
                return jsonify({"success": False, "message": "dashboard_data_ranges must be an object."}), 400
            for tracker, tracker_range in dashboard_ranges.items():
                if tracker not in OPS_DEFAULTS["dashboard_data_ranges"] or not isinstance(tracker_range, dict):
                    return jsonify({"success": False, "message": f"Unknown dashboard tracker: {tracker}"}), 400
                if tracker_range.get("mode", "default") not in {"default", "manual"}:
                    return jsonify({"success": False, "message": f"Invalid range mode for {tracker}."}), 400
                for key in ("kpi_days", "mini_card_days"):
                    if key not in tracker_range:
                        continue
                    try:
                        tracker_range[key] = int(tracker_range[key])
                    except (TypeError, ValueError):
                        return jsonify({"success": False, "message": f"{key} must be a whole number."}), 400
                    if not 0 <= tracker_range[key] <= 3650:
                        return jsonify({"success": False, "message": f"{key} must be between 0 and 3650."}), 400
        saved = save_preferences("ops", data)
        return jsonify({"success": True, "preferences": saved})
    except Exception as e:
        log.exception(f"Save preferences failed: {e}")
        return jsonify({"success": False, "message": str(e)}), 500


# ── Server Mapping (Settings -> Server Mapping) ───────────────────────────────
@operations_center_bp.route("/api/operations-center/server-mapping", methods=["GET"])
def get_server_mapping():
    return jsonify({"success": True, "entries": get_server_map_entries()})


@operations_center_bp.route("/api/operations-center/server-mapping", methods=["POST"])
def save_server_mapping():
    try:
        data = request.get_json(force=True) or {}
        entries = save_server_map_entries(data.get("entries", []))
        log.info(f"Server mapping saved: {len(entries)} entries")
        return jsonify({"success": True, "entries": entries})
    except Exception as e:
        log.exception(f"Save server mapping failed: {e}")
        return jsonify({"success": False, "message": str(e)}), 500


def _load_wm_history(filename, limit=500):
    """Read up to *limit* rows from a history CSV file in data/history/."""
    path = Path("data/history") / filename
    if not path.exists():
        return []
    try:
        df = pd.read_csv(path, encoding="utf-8").tail(limit)
        return df.fillna("").to_dict(orient="records")
    except Exception:
        return []


@operations_center_bp.route("/api/operations-center/prepare-all-digests", methods=["POST"])
def prepare_all_digests_route():
    """Build and save all email digests for today/yesterday window."""
    try:
        from operations_center.module.email_digest import prepare_all_digests, DIGEST_BASE
        dashboard = get_operations_dashboard_data()
        results = prepare_all_digests(
            support_data   = dashboard.get("support_data",  []),
            failure_data   = dashboard.get("failure_data",  []),
            incident_data  = dashboard.get("incident_data", []),
            azure_data     = dashboard.get("azure_data",    []),
            ptc_data       = dashboard.get("ptc_data",      []),
            transactions   = _load_wm_history("transactions_history.csv"),
            wvs_queue      = _load_wm_history("wvs_queue_history.csv"),
            worker_stats   = _load_wm_history("worker_stats_history.csv"),
        )
        alert_types  = [r["digest_type"] for r in results if r.get("success") and r.get("is_alert")]
        today_folder = str(DIGEST_BASE / datetime.now().strftime("%Y-%m-%d"))
        log.info(f"Prepared {len(results)} digests ({len(alert_types)} alerts) -> {today_folder}")
        return jsonify({
            "success"    : True,
            "total"      : len(results),
            "results"    : results,
            "alert_types": alert_types,
            "folder"     : today_folder,
        })
    except Exception as e:
        log.exception(f"Prepare all digests failed: {e}")
        return jsonify({"success": False, "message": str(e)}), 500


@operations_center_bp.route("/api/operations-center/view-digest")
def view_digest():
    """Serve a saved digest HTML file. ?file=<relative_path>"""
    try:
        rel = request.args.get("file", "").strip()
        if not rel:
            return "No file specified", 400
        path = Path(rel)
        if not path.exists() or path.suffix != ".html":
            return "File not found", 404
        # Safety: must be inside data/email_digests/
        resolved = path.resolve()
        base     = Path("data/email_digests").resolve()
        if not str(resolved).startswith(str(base)):
            return "Access denied", 403
        return Response(resolved.read_text(encoding="utf-8"), mimetype="text/html")
    except Exception as e:
        log.exception(f"View digest failed: {e}")
        return str(e), 500


@operations_center_bp.route("/api/operations-center/generate-report", methods=["POST"])
def generate_report_route():
    """Generate an HTML or Excel operations report."""
    try:
        from operations_center.module.report_engine import build_html_report, build_excel_report
        payload     = request.get_json(force=True) or {}
        report_type = payload.get("report_type", "daily_report")
        from_date   = payload.get("from_date") or None
        to_date     = payload.get("to_date")   or None
        date_label  = payload.get("date_label", "")
        trackers    = payload.get("trackers", ["failure","support","incident","azure","ptc"])
        fmt         = payload.get("format", "html")
        settings    = payload.get("settings", {})

        dashboard = get_operations_dashboard_data()
        now       = datetime.now().strftime("%d %b %Y, %H:%M")

        kwargs = dict(
            report_type   = report_type,
            date_label    = date_label,
            now           = now,
            support_data  = dashboard.get("support_data",  []),
            failure_data  = dashboard.get("failure_data",  []),
            incident_data = dashboard.get("incident_data", []),
            azure_data    = dashboard.get("azure_data",    []),
            ptc_data      = dashboard.get("ptc_data",      []),
            transactions  = _load_wm_history("transactions_history.csv"),
            wvs_queue     = _load_wm_history("wvs_queue_history.csv"),
            worker_stats  = _load_wm_history("worker_stats_history.csv"),
            trackers      = trackers,
            settings      = settings,
            from_date     = from_date,
            to_date       = to_date,
        )

        if fmt == "excel":
            xls_bytes = build_excel_report(**kwargs)
            buf = BytesIO(xls_bytes)
            buf.seek(0)
            fname = report_filename("ops_report", "xlsx", now)
            return send_file(
                buf,
                as_attachment=True,
                download_name=fname,
                mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )

        # HTML (default) — also used as PDF source
        html = build_html_report(**kwargs)
        return Response(html, mimetype="text/html")

    except Exception as e:
        log.exception(f"Generate report failed (type={locals().get('report_type', '?')}): {e}")
        return jsonify({"success": False, "message": str(e)}), 500
