"""Editable timeout/wait preferences for Windchill Monitoring trackers.

All values are seconds.  Keep tracker-specific automation timing here rather
than scattering magic numbers through the individual Selenium scrapers.
"""

from common.utils.preferences import load_preferences, save_preferences


TRACKER_TIMINGS = {
    "windchill_automation": {
        "edge_launch_timeout": 25,
        "authentication_timeout": 20,
        "page_ready_wait": 4,
        "navigation_retry_wait": 5,
        "navigator_timeout": 30,
        "advanced_form_timeout": 45,
        "search_results_timeout": 300,
        "table_update_timeout": 15,
        "suggestion_timeout": 10,
        "wizard_transition_wait": 3,
        "wizard_step_ready_timeout": 15,
        "wizard_next_retry_interval": 2,
        "navigation_settle_wait": 3,
        "form_refresh_wait": 3,
        "change_notice_creation_wait": 5,
        "change_task_revision_timeout": 15,
        "created_dcn_confirmation_timeout": 300,
        "created_dcn_poll_interval": 5,
        "participant_scroll_settle_wait": 0.15,
        "participant_role_clear_wait": 0.25,
        "participant_role_expand_wait": 0.5,
        "participant_group_expand_wait": 0.25,
        "release_target_menu_wait": 1,
        "release_target_update_wait": 1,
        "suggestion_poll_interval": 0.25,
        "poll_interval": 0.5,
    },
    "windchill_method2": {
        "approved_row_selection_timeout": 15,
        "actions_toolbar_timeout": 15,
        "new_change_notice_menu_timeout": 15,
        "new_change_notice_window_timeout": 15,
        "context_page_timeout": 15,
        "context_popup_open_timeout": 15,
        "context_search_results_timeout": 15,
        "context_popup_close_timeout": 15,
    },
    "windchill_method3": {
        "folder_export_timeout": 120,
        "folder_control_timeout": 15,
        "folder_filter_settle_wait": 15,
        "poll_interval": 0.5,
    },
    "transactions": {
        "automation_lock_timeout": 240,
        "filter_button_timeout": 30,
        "filter_button_poll_interval": 1,
        "popup_timeout": 15,
        "filtered_grid_wait": 40,
        "failed_rows_retry_wait": 10,
    },
    "wvs": {
        "automation_lock_timeout": 240,
        "full_load_timeout": 120,
        "filter_timeout": 60,
        "ready_total_settle_wait": 300,
        "ready_queue_load_wait": 20,
        "queue_search_settle_wait": 7,
        "poll_interval": 3,
        "scroll_pause": 0.5,
    },
    "wvs_ready_jobs": {
        "full_load_timeout": 120,
        "filter_timeout": 60,
        "ready_total_settle_wait": 300,
        "ready_queue_load_wait": 20,
        "queue_search_settle_wait": 7,
        "poll_interval": 3,
    },
    "wvs_executing_jobs": {
        "full_load_timeout": 120,
        "filter_timeout": 60,
        "ready_total_settle_wait": 300,
        "ready_queue_load_wait": 20,
        "queue_search_settle_wait": 7,
        "poll_interval": 3,
    },
    "worker": {
        "automation_lock_timeout": 240,
        "result_wait": 300,
        "download_timeout": 30,
        "popup_timeout": 20,
        "job_summary_settle_wait": 10,
        "stats_page_settle_wait": 10,
    },
    "cadadmin": {
        "automation_lock_timeout": 240,
        "page_load_wait": 8,
        "navigator_settle_wait": 3,
        "search_wait": 60,
        "result_timeout": 240,
        "download_timeout": 90,
    },
    "change_report": {
        "automation_lock_timeout": 240,
        "stage1_table_load_wait": 60,
        "failure_popup_timeout": 15,
        "post_capture_close_wait": 5,
        "search_results_timeout": 60,
        "search_poll_interval": 2.5,
    },
    "distribution_targets": {
        "automation_lock_timeout": 240,
        "search_results_timeout": 60,
        "search_poll_interval": 2.5,
    },
    "onr_doc": {
        "automation_lock_timeout": 240,
        "version_rows_timeout": 20,
        "version_rows_poll_interval": 1.5,
        "pre_scroll_wait": 45,
    },
    "ops_snow": {
        "page_timeout": 45,
        "report_timeout": 180,
        "download_timeout": 180,
        "automation_lock_timeout": 360,
        "tab_poll_interval": 0.5,
        "interaction_wait": 1,
    },
    "ops_ptc": {
        "login_timeout": 300,
        "control_timeout": 20,
        "filter_settle_wait": 7,
        "minimum_results_wait": 60,
        "results_timeout": 180,
        "download_timeout": 90,
        "download_poll_interval": 1,
    },
    "ops_azure": {
        "page_timeout": 60,
        "control_timeout": 30,
        "query_load_wait": 10,
        "download_timeout": 120,
        "download_poll_interval": 1,
    },
    "ops_aom": {
        "page_timeout": 60,
        "control_timeout": 30,
        "query_load_wait": 10,
        "download_timeout": 120,
        "download_poll_interval": 1,
    },
    "ic_servicenow": {
        "form_load_timeout": 45,
        "form_load_poll_interval": 0.5,
        "form_settle_wait": 2,
        "field_timeout": 15,
        "field_poll_interval": 0.4,
        "choice_settle_wait": 0.3,
        "reference_result_timeout": 12,
        "reference_poll_interval": 0.25,
        "reference_verify_timeout": 8,
    },
    "ic_rapid": {
        "page_stabilize_wait": 20,
        "login_settle_wait": 2,
        "search_results_timeout": 30,
        "search_poll_interval": 0.25,
        "details_load_timeout": 45,
        "screenshot_settle_wait": 0.5,
    },
    "ic_rapid_wc": {
        "search_results_timeout": 45,
        "download_timeout": 90,
        "poll_interval": 0.5,
        "screenshot_scroll_settle_wait": 0.5,
    },
    "dcn_yesterday": {
        "page_load_wait": 8,
        "navigator_settle_wait": 3,
        "initial_search_wait": 60,
        "search_result_timeout": 60,
        "action_menu_timeout": 15,
        "export_menu_timeout": 6,
        "format_menu_timeout": 5,
        "menu_settle_wait": 1.5,
        "format_settle_wait": 0.8,
        "download_timeout": 900,
        "download_poll_interval": 1.5,
    },
    "dcn_today": {
        "page_load_wait": 8,
        "navigator_settle_wait": 3,
        "initial_search_wait": 60,
        "search_result_timeout": 60,
        "action_menu_timeout": 15,
        "export_menu_timeout": 6,
        "format_menu_timeout": 5,
        "menu_settle_wait": 1.5,
        "format_settle_wait": 0.8,
        "download_timeout": 900,
        "download_poll_interval": 1.5,
    },
    "dcn_full_range": {
        "page_load_wait": 8,
        "navigator_settle_wait": 3,
        "initial_search_wait": 60,
        "search_result_timeout": 60,
        "action_menu_timeout": 15,
        "export_menu_timeout": 6,
        "format_menu_timeout": 5,
        "menu_settle_wait": 1.5,
        "format_settle_wait": 0.8,
        "download_timeout": 900,
        "download_poll_interval": 1.5,
    },
    "dcn_catchup": {
        "page_load_wait": 8,
        "navigator_settle_wait": 3,
        "initial_search_wait": 60,
        "search_result_timeout": 60,
        "action_menu_timeout": 15,
        "export_menu_timeout": 6,
        "format_menu_timeout": 5,
        "menu_settle_wait": 1.5,
        "format_settle_wait": 0.8,
        "download_timeout": 900,
        "download_poll_interval": 1.5,
    },
}

PREFERENCE_KEY = "tracker_timings"


def load_tracker_timings():
    """Load persisted timings, deep-merged with the code defaults."""
    return load_preferences(PREFERENCE_KEY, TRACKER_TIMINGS)


def save_tracker_timings(values):
    """Validate and persist a complete/partial tracker timing mapping."""
    cleaned = {}
    for tracker, settings in (values or {}).items():
        if tracker not in TRACKER_TIMINGS or not isinstance(settings, dict):
            raise ValueError(f"Unknown tracker: {tracker}")
        cleaned[tracker] = {}
        for setting, value in settings.items():
            if setting not in TRACKER_TIMINGS[tracker]:
                raise ValueError(f"Unknown tracker timing: {tracker}.{setting}")
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"Timing must be numeric: {tracker}.{setting}")
            if value < 0.1 or value > 3600:
                raise ValueError(f"Timing must be between 0.1 and 3600 seconds: {tracker}.{setting}")
            cleaned[tracker][setting] = value
    return save_preferences(PREFERENCE_KEY, cleaned)


def tracker_timing(tracker, setting):
    """Return a positive numeric timing value for a tracker setting."""
    try:
        value = load_tracker_timings()[tracker][setting]
    except KeyError as exc:
        raise KeyError(f"Unknown tracker timing: {tracker}.{setting}") from exc
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise ValueError(f"Tracker timing must be positive: {tracker}.{setting}")
    return value
