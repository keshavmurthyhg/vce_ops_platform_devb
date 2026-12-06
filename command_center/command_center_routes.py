from flask import (
    Blueprint,
    render_template,
    jsonify,
    request,
    send_file
)

from command_center.module.command_center_service import (
    get_command_center_summary
)

from command_center.module.unified_queue_service import (
    get_unified_queue,
    deduplicate_support_mails_daily,
    CC_DEFAULTS,
    ACTIVE_STATES_SOURCES
)

from command_center.module.workload_service import (
    get_team_board
)

from command_center.module.board_override_service import (
    set_override, clear_override, VALID_STAGES
)

from command_center.module.wm_kpi_service import (
    get_wm_kpis, get_wm_table_rows
)

from command_center.module.report_service import (
    build_queue_report
)
from search.module.preview_export_service import (
    build_preview_docx, build_preview_html, build_preview_pdf, build_preview_xlsx,
)
from search.module.cross_link_preview import build_cross_link_preview
from command_center.daily_digest.report import (
    get_support_communication_history,
    get_tracker_linked_records,
)
from report.module.services.preview_service import get_preview_data
from search.module.notes_parser import parse_note_entries
from common.utils.wc_badges import extract_dcn_numbers, extract_part_numbers

from common.utils.preferences import load_preferences, save_preferences
from common.utils.auth import current_user, module_has_capability
from common.utils.report_naming import report_filename
from common.utils.teams_notifier import (
    build_command_center_digest,
    send_teams_message
)
from datetime import date
import threading

command_center_bp = Blueprint(
    "command_center",
    __name__,
    template_folder="templates",
    static_folder="statics",
    static_url_path="/command_center/static"
)


def _incident_windchill_env_overrides(incident_number, work_notes):
    """Return narrowly approved corrections for one incident/date.

    INC111153993 omitted TEST from its 26-Nov-2026 work note.  Derive the
    affected identifiers from that dated note instead of applying a phrase-
    based rule globally or hard-coding individual DCN/part numbers.
    """
    if str(incident_number or "").upper() != "INC111153993":
        return {}
    overrides = {}
    for entry in parse_note_entries(work_notes or ""):
        if not str(entry.get("timestamp") or "").startswith("26-Nov-2026"):
            continue
        text = entry.get("text") or ""
        for kind, values in (("dcn", extract_dcn_numbers(text)), ("part", extract_part_numbers(text))):
            for value in values:
                number = value.partition("|")[0]
                if number:
                    overrides[(kind, number)] = "TEST"
    return overrides


def _run_alert_check_async(fn, *args, label="alert check"):
    """Runs a maybe_send_*_alert() check on a background thread instead of
    blocking the response — these can end up calling send_teams_message()
    (Outlook COM mail.Send()), which has no bounded latency and was making
    every hit of the routes below (page load, periodic polling, and now
    every Team Board move/cancel click) hang for however long Outlook
    COM took. Fire-and-forget is safe here: the alert functions have no
    return value the caller needs, and each already wraps its own
    Outlook COM call in try/except internally."""
    def _run():
        try:
            fn(*args)
        except Exception as ex:
            print(f"{label} failed (background) : {ex}")
    threading.Thread(target=_run, daemon=True).start()


@command_center_bp.route("/command-center")
def command_center_home():
    return render_template(
        "command_center.html",
        cc_preferences=load_preferences("command_center", CC_DEFAULTS),
        can_edit_board=module_has_capability(current_user(), "command_center", "full_control")
    )


@command_center_bp.route(
    "/api/command-center/summary"
)
def command_center_summary():

    summary = get_command_center_summary()

    return jsonify(summary)


@command_center_bp.route(
    "/api/command-center/notify-teams",
    methods=["POST"]
)
def notify_teams():

    summary = get_command_center_summary()
    digest = build_command_center_digest(summary)
    result = send_teams_message(digest["subject"], digest["html"], notification_type="command_summary")

    status_code = 200 if result.get("success") else 502

    return jsonify(result), status_code

@command_center_bp.route(
    "/api/command-center/work-queue"
)
def work_queue():
    rows = deduplicate_support_mails_daily(get_unified_queue(
            include_all_history=request.args.get("all_time", "").lower()
            in {"1", "true", "yes"}
        ))
    if request.args.get("include_summary", "").lower() in {"1", "true", "yes"}:
        return jsonify({
            "rows": rows,
            "summary": get_command_center_summary(rows=rows),
        })
    return jsonify(rows)


@command_center_bp.get("/api/command-center/tracker-preview-links")
def tracker_preview_links():
    number = str(request.args.get("number", "")).strip()
    source = str(request.args.get("source", "")).strip()
    if not number:
        return jsonify({"error": "number is required"}), 400
    from search.module.cross_link_preferences import get_cross_link_preferences, module_enabled, sanitize_preview_result
    preferences = get_cross_link_preferences()
    if not module_enabled("command_center", preferences):
        return jsonify({"error": "Cross-link preview is disabled for Command Center"}), 403
    return jsonify(sanitize_preview_result(
        build_cross_link_preview(source, number, include_communication=True), preferences, "command_center"
    ))
    linked_records = get_tracker_linked_records(source, number)
    incident_numbers = []
    for candidate in ([number] + [record.get("number", "") for record in linked_records]):
        candidate = str(candidate or "").upper()
        if candidate.startswith("INC") and candidate not in incident_numbers:
            incident_numbers.append(candidate)
    incident_report = None
    incident_reports = []
    for incident_number in incident_numbers:
        try:
            prepared = get_preview_data(incident_number)
            windchill_env_overrides = _incident_windchill_env_overrides(
                incident_number, prepared.get("work_notes", "")
            )
            incident_report = {
                key: prepared.get(key, "") for key in (
                    "number", "short_description", "description", "priority",
                    "status", "created_by", "created_date", "assigned_to", "resolved_date",
                    "azure_bug", "ptc_case", "problem", "analysis", "resolution",
                    "references",
                )
            }
            incident_report["work_notes"] = parse_note_entries(prepared.get("work_notes", ""))
            incident_report["additional_comments"] = parse_note_entries(prepared.get("additional_comments", ""))
            existing = {(str(item.get("type", "")).casefold(), str(item.get("number", "")).casefold()) for item in linked_records}
            for reference in prepared.get("references") or []:
                if reference.get("type") not in {"ptc_article", "azure_user_story"}:
                    continue
                ref_type = "PTC article" if reference.get("type") == "ptc_article" else "Azure user story"
                ref_number = str(reference.get("id") or "")
                if (ref_type.casefold(), ref_number.casefold()) in existing:
                    continue
                linked_records.append({
                    "type": ref_type, "number": ref_number,
                    "environment": reference.get("environment") or "",
                    "status": "Reference", "owner": "",
                    "subject": reference.get("context") or reference.get("label") or "",
                    "url": reference.get("url") or "",
                })
            incident_report["windchill_references"] = [
                {
                    "type": reference.get("type"),
                    "number": str(reference.get("id") or ""),
                    "environment": windchill_env_overrides.get(
                        (reference.get("type"), str(reference.get("id") or "")),
                        reference.get("environment") or "",
                    ),
                    "url": reference.get("url") or "",
                }
                for reference in prepared.get("references") or []
                if reference.get("type") in {"dcn", "part"} and reference.get("id")
            ]
            incident_reports.append(incident_report)
        except Exception as ex:
            print(f"Command Center incident report enrichment failed: {ex}")
    incident_report = incident_reports[0] if incident_reports else None
    communication_references = [number] + [
        record.get("number", "") for record in linked_records
    ]
    return jsonify({
        "linked_records": linked_records,
        "communication_history": get_support_communication_history(communication_references),
        "incident_report": incident_report,
        "incident_reports": incident_reports,
    })


@command_center_bp.post("/api/command-center/preview-export/<export_format>")
def preview_export(export_format):
    """Export the exact Classic CC preview content without coupling to Search."""
    from search.module.cross_link_preferences import export_enabled, get_cross_link_preferences, module_enabled, sanitize_export_payload
    preferences = get_cross_link_preferences()
    if not module_enabled("command_center", preferences):
        return jsonify({"error": "Cross-link preview is disabled for Command Center"}), 403
    if not export_enabled(export_format, preferences):
        return jsonify({"error": f"{export_format.upper()} export is disabled by an administrator"}), 403
    builders = {"docx": build_preview_docx, "pdf": build_preview_pdf, "html": build_preview_html, "xlsx": build_preview_xlsx}
    if export_format not in builders:
        return jsonify({"error": "Supported formats are docx, pdf, html and xlsx"}), 400
    payload = sanitize_export_payload(request.get_json(silent=True) or {}, preferences, "command_center")
    if not payload.get("number") and not payload.get("title"):
        return jsonify({"error": "Preview content is required"}), 400
    output = builders[export_format](payload)
    base = str(payload.get("number") or payload.get("title") or "tracker-preview")
    safe_base = "".join(char if char.isalnum() or char in "-_" else "_" for char in base).strip("_")
    mimetype = {
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "pdf": "application/pdf", "html": "text/html; charset=utf-8",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }[export_format]
    return send_file(
        output, mimetype=mimetype, as_attachment=True,
        download_name=report_filename(
            f"command_center_{safe_base or 'tracker_preview'}_preview", export_format
        ),
    )


@command_center_bp.get("/api/command-center/wm-table")
def wm_table():
    return jsonify(get_wm_table_rows(request.args.get("esi_range", "last_1_day")))

@command_center_bp.route(
    "/api/command-center/preferences",
    methods=["GET"]
)
def get_command_center_preferences():

    return jsonify({
        "success": True,
        "preferences": load_preferences("command_center", CC_DEFAULTS)
    })


def _clean_word_list(value):
    """Lower/strip/dedupe a list of status words, dropping blanks."""
    seen = []
    for w in (value or []):
        w = str(w).strip().lower()
        if w and w not in seen:
            seen.append(w)
    return seen


def _clean_name_list(value):
    """Lower/strip/dedupe a list of team-member name fragments."""
    seen = []
    for n in (value or []):
        n = str(n).strip().lower()
        if n and n not in seen:
            seen.append(n)
    return seen


def _validate_cc_preferences(data):
    """Validates whatever subset of the schema was posted (partial updates
    are fine — save_preferences deep-merges). Returns (cleaned, error)."""

    cleaned = {}

    if "loading_experience" in data:
        value = data["loading_experience"]
        if not isinstance(value, dict):
            return None, "loading_experience must be an object."
        loading = {}
        for key in ("header", "message"):
            if key in value:
                text = str(value[key]).strip()
                if not text:
                    return None, f"loading_experience.{key} can't be empty."
                loading[key] = text[:300]
        if "bullets" in value:
            if not isinstance(value["bullets"], list):
                return None, "loading_experience.bullets must be a list."
            bullets = [str(item).strip()[:500] for item in value["bullets"] if str(item).strip()]
            if not bullets or len(bullets) > 20:
                return None, "loading_experience.bullets must contain 1 to 20 messages."
            loading["bullets"] = bullets
        if "slide_groups" in value:
            if not isinstance(value["slide_groups"], list):
                return None, "loading_experience.slide_groups must be a list."
            allowed_groups = {"KPI Overview", "Work Queue Table", "Team Board"}
            groups = [str(item).strip() for item in value["slide_groups"]]
            if not groups or len(groups) > 20 or any(group not in allowed_groups for group in groups):
                return None, "Each slide group must be KPI Overview, Work Queue Table, or Team Board."
            if "bullets" in loading and len(groups) != len(loading["bullets"]):
                return None, "Each loading slide must have one slide group."
            loading["slide_groups"] = groups
        if "slide_seconds" in value:
            try:
                seconds = int(value["slide_seconds"])
            except (TypeError, ValueError):
                return None, "loading_experience.slide_seconds must be a whole number."
            if not 3 <= seconds <= 20:
                return None, "Slide duration must be between 3 and 20 seconds."
            loading["slide_seconds"] = seconds
        if not loading:
            return None, "No recognized loading experience fields in request."
        cleaned["loading_experience"] = loading

    if "row_caps" in data:
        if not isinstance(data["row_caps"], dict):
            return None, "row_caps must be an object."
        row_caps = {}
        for key, val in data["row_caps"].items():
            if key not in CC_DEFAULTS["row_caps"]:
                return None, f"Unknown row_caps key: {key}"
            try:
                cap = int(val)
            except (TypeError, ValueError):
                return None, f"row_caps.{key} must be a whole number."
            if cap < 0:
                return None, f"row_caps.{key} can't be negative."
            row_caps[key] = cap
        cleaned["row_caps"] = row_caps

    if "team_members" in data:
        if not isinstance(data["team_members"], list):
            return None, "team_members must be a list."
        members = _clean_name_list(data["team_members"])
        if not members:
            return None, "team_members can't be empty — the queue would return nothing."
        cleaned["team_members"] = members

    for key in ("resolved_states", "blocked_states", "backlog_states"):
        if key in data:
            if not isinstance(data[key], list):
                return None, f"{key} must be a list."
            cleaned[key] = _clean_word_list(data[key])

    if "active_states_by_source" in data:
        val = data["active_states_by_source"]
        if not isinstance(val, dict):
            return None, "active_states_by_source must be an object."
        cleaned_map = {}
        for src in ACTIVE_STATES_SOURCES:
            if src in val and not isinstance(val[src], list):
                return None, f"active_states_by_source.{src} must be a list."
            cleaned_map[src] = _clean_word_list(val.get(src, []))
        cleaned["active_states_by_source"] = cleaned_map

    if "resolved_lookback_days" in data:
        try:
            days = int(data["resolved_lookback_days"])
        except (TypeError, ValueError):
            return None, "resolved_lookback_days must be a whole number."
        if days < 0:
            return None, "resolved_lookback_days can't be negative."
        cleaned["resolved_lookback_days"] = days

    if "dashboard_data_ranges" in data:
        value = data["dashboard_data_ranges"]
        if not isinstance(value, dict):
            return None, "dashboard_data_ranges must be an object."
        ranges = {}
        for tracker, tracker_value in value.items():
            if tracker not in CC_DEFAULTS["dashboard_data_ranges"] or not isinstance(tracker_value, dict):
                return None, f"Unknown dashboard tracker: {tracker}"
            ranges[tracker] = {}
            mode = tracker_value.get("mode", "default")
            if mode not in {"default", "manual"}:
                return None, f"Invalid range mode for {tracker}."
            ranges[tracker]["mode"] = mode
            for key in ("kpi_days", "mini_card_days"):
                if key not in tracker_value:
                    continue
                try:
                    days = int(tracker_value[key])
                except (TypeError, ValueError):
                    return None, f"dashboard_data_ranges.{tracker}.{key} must be a whole number."
                if days < 0 or days > 3650:
                    return None, f"dashboard_data_ranges.{tracker}.{key} must be between 0 and 3650."
                ranges[tracker][key] = days
        if ranges:
            cleaned["dashboard_data_ranges"] = ranges

    if not cleaned:
        return None, "No recognized preference fields in request."

    return cleaned, None


@command_center_bp.route(
    "/api/command-center/preferences",
    methods=["POST"]
)
def save_command_center_preferences():

    if not module_has_capability(current_user(), "command_center", "full_control"):
        return jsonify({
            "success": False,
            "message": "Not authorized to change Command Center settings."
        }), 403

    data = request.get_json(silent=True) or {}

    cleaned, error = _validate_cc_preferences(data)
    if error:
        return jsonify({"success": False, "message": error}), 400

    saved = save_preferences("command_center", cleaned)

    return jsonify({"success": True, "preferences": saved})


@command_center_bp.route(
    "/api/command-center/board"
)
def team_board():

    board = get_team_board()

    return jsonify(board)

@command_center_bp.route(
    "/api/command-center/board/move",
    methods=["POST"]
)
def move_board_item():
    """Manually moves (or cancels) a Team Board card — persists a override
    that always wins over the live-derived bucket on every future
    get_team_board() call, until changed again (see
    board_override_service.py). `cancelled` is layered on top of `stage`
    rather than being its own board column — a cancelled card lives in
    Resolved, just tagged."""

    if not module_has_capability(current_user(), "command_center", "full_control"):
        return jsonify({
            "success": False,
            "message": "Not authorized to move Team Board cards."
        }), 403

    data = request.get_json(silent=True) or {}
    key = data.get("key")
    stage = data.get("stage")
    cancelled = bool(data.get("cancelled", False))

    if not key:
        return jsonify({"success": False, "message": "Missing key."}), 400
    if stage not in VALID_STAGES:
        return jsonify({"success": False, "message": f"stage must be one of {VALID_STAGES}."}), 400

    moved_by = (current_user() or {}).get("username")

    override = set_override(key, stage, cancelled=cancelled, moved_by=moved_by)

    return jsonify({"success": True, "override": override})


@command_center_bp.route(
    "/api/command-center/board/move/clear",
    methods=["POST"]
)
def clear_board_item_override():
    """Reverts a card back to fully automatic (live-status-derived)
    bucketing — the "undo" for a mistaken move/cancel."""

    if not module_has_capability(current_user(), "command_center", "full_control"):
        return jsonify({
            "success": False,
            "message": "Not authorized to change Team Board cards."
        }), 403

    data = request.get_json(silent=True) or {}
    key = data.get("key")

    if not key:
        return jsonify({"success": False, "message": "Missing key."}), 400

    cleared = clear_override(key)

    return jsonify({"success": True, "cleared": cleared})


@command_center_bp.route(
    "/api/command-center/wm-kpis"
)
def wm_kpis():

    kpis = get_wm_kpis(request.args.get("esi_range", "last_1_day"))

    # Dashboard polling is read-only. Windchill alerts are evaluated by the
    # scheduler only after its automation cycle has completed, so a page
    # refresh cannot alert from an older persisted snapshot.

    # worker_stats/stuck_wvs_jobs/cadadmin_streak are only in get_wm_kpis()'s
    # return for maybe_send_wm_alert above to inspect — the browser's KPI
    # tiles never read them (loadWmKpis() only pulls summary fields), so
    # they're dropped here rather than shipped
    # over the wire.
    _internal_only = {
        "worker_stats", "stuck_wvs_jobs", "cadadmin_streak", "wvs_jobs",
        "cadadmin_rows", "failed_esi_rows", "pending_esi_rows", "onr_rows",
    }
    return jsonify({k: v for k, v in kpis.items() if k not in _internal_only})

@command_center_bp.route(
    "/api/command-center/export-report",
    methods=["POST"]
)
def export_report():
    """Formats whatever rows the browser posts (its current filtered
    view — see downloadQueueReport() in command_center.js) into a styled
    .xlsx. Never re-derives the filter itself, so the download always
    matches what's on screen."""

    rows = request.get_json(silent=True) or []

    buf = build_queue_report(rows)

    return send_file(
        buf,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=report_filename("command_center_work_queue", "xlsx"),
    )
