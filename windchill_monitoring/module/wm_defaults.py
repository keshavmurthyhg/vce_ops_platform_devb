"""Shared Windchill Monitoring defaults used during clean startup."""

WM_DEFAULTS = {
    "automation": {
        "master_enabled": True,
        "transaction_date_range_days": 7,
        "transaction_date_range_preset": "custom",
        "esi_failed_date_range_days": 1,
        "esi_pending_date_range_days": 1,
        "onr_date_range_days": 30,
        "trackers": {
            "worker": {"enabled": True, "interval_minutes": 60, "paused_until": None},
            "wvs_history_download": {
                "enabled": True, "interval_minutes": 1440,
                "start_time_eu": "23:50", "paused_until": None,
            },
            "cadadmin": {"enabled": True, "interval_minutes": 120, "paused_until": None},
            "transactions": {"enabled": True, "interval_minutes": 60, "paused_until": None},
            "wvs": {
                "enabled": True,
                "interval_minutes": 60,
                "paused_until": None,
                "categories": {"ready": True, "executing": True, "failed": True},
            },
            "change_report": {"enabled": True, "interval_minutes": 360, "paused_until": None},
            "distribution_targets": {"enabled": True, "interval_minutes": 360, "paused_until": None},
            "onr_doc": {"enabled": True, "interval_minutes": 360, "paused_until": None},
        },
    },
    "kpi_click": {"trigger_automation": True, "open_table": True},
    "dashboard_data_ranges": {
        key: {"mode": "default", "kpi_days": 0, "mini_card_days": 0}
        for key in ("worker", "cadadmin", "transactions", "wvs", "change_report", "distribution_targets", "onr_doc")
    },
    "custom_filters": [],
    "dashboard_widgets": {
        "kpi_failure": True,
        "kpi_wvs": True,
        "kpi_worker": True,
        "kpi_cadadmin": True,
        "kpi_change_report": True,
        "kpi_disttarget": True,
        "kpi_onr_cache": True,
    },
}
