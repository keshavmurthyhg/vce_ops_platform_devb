"""
common/module_capabilities.py
===============================
Endpoint -> required capability, for the 5-level Windchill-style ACL
(full_control / read / download / modify / modify_content) enforced in
common/access_control.py.

Only routes in modules going to PROD have been individually audited (per
user direction, 2026-07-10; excel_merge added 2026-07-12; leave_tracker added
2026-07-15): operations_center and windchill_monitoring,
gantt, checklist, dcn_analytics, search, report, bulk, converter,
excel_compare, excel_merge, word_compare, log_analyzer, gz_reader,
event_viewer, leave_tracker. Modules NOT going to PROD yet
(budget_planner, pdf_editor, mechanical, dcn_sequence, template_builder) are
deliberately left unclassified — every write action in those modules
requires "full_control" until/unless they get audited too.

env_data_sync and release_manager (2026-07-12) are deliberately left almost
entirely unclassified too, but for the opposite reason: every route in both
modules can overwrite or roll back another deployment's live code/data, so
every mutating action stays "full_control"-only intentionally, permanently
— not a placeholder pending audit. Each module also hard-checks is_admin()
in its own routes on top of this ACL, as defense in depth. The one
exception is release_manager's tiny "current version" read endpoint below,
which any logged-in user (not just admins) should be able to see, matching
the version badge shown on every page.

Capability meanings:
    read           — GET pages/data, or a POST/PUT endpoint that only
                     reads/filters (payload-in-body, no persisted change).
    download       — generates/streams a file back (GET or POST).
    modify_content — uploads a file scoped to the user's own work (no
                     cross-user blast radius).
    modify         — writes/edits interactive state without uploading a
                     file and without shared-data/automation risk.
    (unclassified) — requires full_control. Covers anything that overwrites
                     shared platform-wide data (e.g. the master DCN/Ops
                     tracker files), triggers live browser automation/
                     scraping against Windchill with stored credentials, or
                     deletes something.
"""

# GET endpoints that would otherwise auto-resolve to "read" (see
# required_capability's GET shortcut) but actually trigger live automation
# with side effects — Outlook COM collection, Excel Power Query refresh —
# same risk class as windchill_monitoring's POST scraping endpoints, just
# implemented as a GET route. Checked before the GET shortcut so these stay
# full_control-only regardless of HTTP method.
FULL_CONTROL_ENDPOINTS = {
    "operations_center.collect_support_emails",
    "operations_center.collect_integration_failures",
    "operations_center.refresh_power_query_route",
}

# Shared preferences-save endpoints that ARE persisted, but whose handler
# itself restricts a non-full_control caller's payload to only the
# dashboard_widgets key (see save_wm_preferences / save_ops_preferences) —
# every other section of the same file (automation scheduling, custom
# filters, KPI-click behavior) stays full_control-only regardless of this
# capability tier. This lets a read-only user restore a KPI tile they closed
# by mistake via the tile's own ✕, which is otherwise unrecoverable for them
# since the rest of the settings modal stays admin-only.
READ_ENDPOINTS_WITH_SERVER_SIDE_WRITE_FILTER = {
    "windchill_monitoring.save_wm_preferences",
    "operations_center.save_ops_preferences",
}

# POST/PUT endpoints that are functionally read-only (payload carried in the
# request body/JSON rather than the URL, but nothing is persisted).
READ_ENDPOINTS = {
    "search.search_issues",
    "report.get_rca_data",
    "dcn_analytics.apply_filters_api",
    "bulk.bulk_filter_route",
    "release_manager.api_version_current",
    "rca_diagram.load_diagram",
}

# Endpoints that generate/stream a file back to the browser (GET or POST).
DOWNLOAD_ENDPOINTS = {
    "bulk.bulk_download_zip_route",
    "bulk.bulk_failed_report",
    "converter.download_images_zip",
    "converter.download_converter",
    "converter.download_slide_image",
    "converter.download_pptx",
    "converter.download_converter_package",
    "report.download_word",
    "report.download_pdf",
    "report.download_html",
    "report.download_xlsx",
    "report.download_zip",
    "report.download_ppt",
    "rca_diagram.download_word",
    "rca_diagram.download_pdf",
    "rca_diagram.download_zip",
    "rca_diagram.download_ppt",
    "search.download_excel",
    "search.download_servicenow_attachment",
    "search.download_servicenow_evidence_package",
    "dcn_analytics.download_monthly_report",
    "dcn_analytics.download_daily_report",
    "dcn_analytics.download_full_excel_dashboard",
    "operations_center.export_operations_view",
    "operations_center.generate_report_route",
    "gantt.export_excel",
    "gantt.export_closed_excel",
    "command_center.export_report",
    "excel_compare.download_report",
    "excel_merge_bp.download_output",
    "word_compare.download_report",
    "gz_reader.chunk_download",
    "gz_reader.download",
    "gz_reader.save_summary",
    "log_analyzer.save_summary",
    "event_viewer.api_events_download",
}

# Endpoints that upload a file scoped to the user's own work — no shared
# platform-wide data is touched. Contrast with e.g. dcn_analytics's
# upload_excel_api or operations_center's upload_data_file, which overwrite
# the shared master dataset used by every user and are deliberately left
# unclassified (full_control-only) below instead of listed here.
MODIFY_CONTENT_ENDPOINTS = {
    "converter.preview_converter",
    "converter.convert_ppt_route",
    "converter.generate_converter",
    "converter.generate_rca_converter",
    "converter.create_rca_ppt",
    "report.update_preview",
    "excel_compare.compare_files",
    "excel_merge_bp.process_merge",
    "word_compare.compare_files",
    "gz_reader.upload",
}

# Endpoints that write/edit interactive state without uploading a file and
# without the shared-data/automation risk that keeps other writes at
# full_control.
MODIFY_ENDPOINTS = {
    "converter.clear_cache",
    "gantt.create_item",
    "gantt.update_item",
    "gantt.update_progress",
    "gantt.sync_from_ops",
    "incident_closure.close",
    "checklist.change_type",
    "checklist.add_item",
    "checklist.update_item",
    "rca_diagram.save_diagram",
    "rca_diagram.reseed_diagram",
    "leave_tracker.add_member",
    "leave_tracker.update_member",
    "leave_tracker.deactivate_member",
    "leave_tracker.add_working_hours",
    "leave_tracker.delete_working_hours",
    "leave_tracker.add_leave",
    "leave_tracker.update_leave",
    "leave_tracker.delete_leave",
}


def required_capability(endpoint, method):
    """Returns "read" | "download" | "modify_content" | "modify" |
    "full_control" — the minimum capability this endpoint needs."""
    if endpoint in FULL_CONTROL_ENDPOINTS:
        return "full_control"
    if endpoint in READ_ENDPOINTS_WITH_SERVER_SIDE_WRITE_FILTER:
        return "read"
    if endpoint in READ_ENDPOINTS:
        return "read"
    if endpoint in DOWNLOAD_ENDPOINTS:
        return "download"
    if method in ("GET", "HEAD", "OPTIONS"):
        return "read"
    if endpoint in MODIFY_CONTENT_ENDPOINTS:
        return "modify_content"
    if endpoint in MODIFY_ENDPOINTS:
        return "modify"
    return "full_control"
