import os
from datetime import datetime, timezone
from threading import Lock
from uuid import uuid4
from flask import Blueprint, render_template, jsonify, request, send_file
from windchill_monitoring.module.windchill_scraper import scrape_windchill_data
from windchill_monitoring.module.advanced_transaction_scraper import run_transaction_filter_automation
from windchill_monitoring.module.transaction_export_scraper import (
    run_transaction_export_automation, build_transaction_export_workbook
)
from windchill_monitoring.module.wvs_jobs_scraper import (
    load_wvs_job_summary, scrape_wvs_jobs_sequence,
)
from windchill_monitoring.module.wvs_stats_scraper import (
    open_stats_popup, wait_for_data_after_manual_click,
    parse_stats_from_frame, save_worker_history,
    find_stats_handle, auto_click_display_summary_statistics,
    _build_driver, _get_wvs_handle, _close_stale_stats,
    WORKER_HISTORY_CSV, WVS_MONITOR_URL
)
from windchill_monitoring.module.authoring_app_statistics_scraper import (
    scrape_worker_stats_advanced as scrape_worker_stats_auto,
    download_wvs_job_history,
)
from windchill_monitoring.module.cadadmin_checkout_scraper import (
    scrape_cadadmin_checkouts, load_cadadmin_checkout_from_history
)
from windchill_monitoring.module.edge_manager import (
    ensure_edge_debug_ready, launch_edge_debug, is_debug_port_alive,
    wait_for_debug_port, DEBUG_PORT, serialized_automation_sequence,
    fresh_edge_for_tracker,
)
from common.utils.preferences import load_preferences, save_preferences
from common.utils.monitoring_entities import load_monitoring_entities
from common.tracker_timing_preferences import (
    tracker_timing, load_tracker_timings, save_tracker_timings,
)
from common.utils.custom_filters import apply_custom_filters
from common.utils.auth import current_user, module_has_capability, is_admin
from common.utils.report_naming import report_filename
from windchill_monitoring.module.wm_defaults import WM_DEFAULTS

# ── Platform logger ───────────────────────────────────────────────────────────
try:
    from common.logger import setup_logger
    log = setup_logger("windchill_monitoring")
except Exception:
    import logging
    log = logging.getLogger("windchill_monitoring")

_HERE = os.path.dirname(os.path.abspath(__file__))

# ── Preferences (automation scheduling + KPI-click behavior) ─────────────────
# Maps the dict keys used in API payloads to the tracker id used in filters.
_WM_TRACKER_KEYS = {
    "transactions":        "transactions",
    "wvs_queue":           "wvs",
    "worker_stats":        "worker",
    "cadadmin_checkouts":  "cadadmin",
}

# Timing preferences share one persisted document across modules.  Keep the
# WM API explicitly scoped so this page cannot display or update the Ops/DCN
# entries that happen to live beside its own values in that document.
_WM_TIMING_TRACKERS = tuple(WM_DEFAULTS["automation"]["trackers"])


def _wm_tracker_timings(timings=None):
    timings = load_tracker_timings() if timings is None else timings
    return {key: timings[key] for key in _WM_TIMING_TRACKERS if key in timings}


def _apply_wm_custom_filters(data):
    """Apply user-defined filters (Settings → Filtering tab) to a dict of
    tracker lists (transactions/wvs_queue/worker_stats/cadadmin_checkouts)."""
    custom_filters = load_preferences("wm", WM_DEFAULTS).get("custom_filters", [])
    if not custom_filters:
        return data
    for data_key, tracker in _WM_TRACKER_KEYS.items():
        if data_key in data:
            data[data_key] = apply_custom_filters(data[data_key], custom_filters, tracker=tracker)
    return data


windchill_monitoring_bp = Blueprint(
    "windchill_monitoring", __name__,
    template_folder=os.path.join(_HERE, "templates"),
    static_folder=os.path.join(_HERE, "statics"),
    static_url_path="/windchill_monitoring/static"
)

# ── Transaction/WVS/cadadmin automation (server-side scheduler) ─────────────
from windchill_monitoring.module.wm_scheduler import start_scheduler as _start_wm_scheduler
from windchill_monitoring.module.wm_run_state import (
    record_tracker_completion, scheduled_run_state, tracker_last_runs,
)

# Starts once (idempotent) whichever entrypoint registers this blueprint —
# root app.py or the standalone windchill_monitoring/app.py.
_start_wm_scheduler()


def _clean(val):
    return "" if val is None else str(val)


def _clean_row(row):
    return {k: _clean(v) for k, v in (row or {}).items()}


def _clean_list(lst):
    return [_clean_row(r) for r in (lst or [])]


def _stamp_worker_ts(workers):
    """Job-Statistics-popup rows arrive with no timestamp of their own
    (unlike history-CSV rows, which already carry captured_at). Stamp the
    live-collect time on so the dashboard footer can show an actual last-run
    time instead of "now" — setdefault leaves CSV-fallback rows untouched."""
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for w in workers:
        w.setdefault("captured_at", ts)
    return workers


@windchill_monitoring_bp.route("/windchill-monitoring")
def monitoring_dashboard():
    log.info("Windchill monitoring dashboard page loaded.")
    # Live scraping endpoints (run-automation, filter-transactions, wvs-queue,
    # cadadmin-checkout, worker-stats-auto, collect-stats) all require
    # full_control — they drive Selenium against Windchill with stored
    # credentials. Viewers only ever see what an admin's session last wrote
    # to the shared history CSVs, so the client must know not to try.
    can_automate = module_has_capability(current_user(), "windchill_monitoring", "full_control")
    return render_template("windchill_monitoring.html", wm_can_automate=can_automate,
                           monitoring_entities=load_monitoring_entities())


# ── Refresh from CSV ──────────────────────────────────────────────────────────
@windchill_monitoring_bp.route("/api/windchill-monitoring/refresh")
def windchill_monitoring_refresh_api():
    try:
        status_mode = request.args.get("status_mode", "FAILED")
        log.info(f"Refresh API called — status_mode={status_mode}")
        payload = scrape_windchill_data(status_mode=status_mode)
        tx  = len(payload.get("transactions", []))
        wvs = len(payload.get("wvs_queue", []))
        wk  = len(payload.get("worker_stats", []))
        log.info(f"Refresh complete — {tx} transactions, {wvs} WVS jobs, {wk} workers")
        checkouts, co_count = load_cadadmin_checkout_from_history()
        # The Failure detail table must always be backed by the complete
        # failed-transaction history. Keep this unfiltered copy separate from
        # the configurable dashboard/custom-filter dataset below; the table's
        # 7/30/90-day and target chips apply their own filters in the browser.
        failure_history = _clean_list(payload.get("transactions", []))
        data = _apply_wm_custom_filters({
            "transactions":    _clean_list(payload.get("transactions", [])),
            "wvs_queue":       _clean_list(payload.get("wvs_queue",    [])),
            "worker_stats":    _clean_list(payload.get("worker_stats", [])),
            "cadadmin_checkouts": _clean_list(checkouts),
        })
        data["failure_history"] = failure_history
        data["wvs_snapshot_ts"] = payload.get("wvs_snapshot_ts", "")
        data["wvs_grid_counts"] = payload.get("wvs_grid_counts", {})
        wvs_summary = load_wvs_job_summary()
        data["wvs_queue_summary"] = wvs_summary.get("queue_summary", [])
        data["wvs_summary_captured_at"] = wvs_summary.get("captured_at", "")
        data["cadadmin_count"]  = len(data["cadadmin_checkouts"])
        # Transactions' own collected_at is per-row and only bumps when that
        # row's data actually changed (see _append_csv in
        # transaction_filter_scraper.py) — an hourly run that finds nothing
        # new never touches it, so deriving "last filter run" from it makes
        # a healthy, currently-running automation look stale/dead on the
        # dashboard. wm_scheduler's last_run is written unconditionally on
        # every run attempt (manual button and scheduler alike — see
        # run_automation_api below), so it's the true "did automation run
        # recently" signal.
        data["last_run"] = load_preferences("wm_scheduler", {}).get("last_run")
        data["tracker_last_runs"] = tracker_last_runs()
        data["scheduled_run"] = scheduled_run_state()
        return jsonify({"success": True, "data": data})
    except Exception as e:
        log.error(f"Refresh API error: {e}", exc_info=True)
        return jsonify({"success": False, "message": str(e)}), 500


# ── Worker stats collection (shared by full automation + standalone route) ───
@fresh_edge_for_tracker(WVS_MONITOR_URL)
def _collect_worker_stats():
    """Open Job Statistics, click Display Summary Statistics, wait 60 seconds,
    and capture worker rows in a tracker-scoped Edge process; fall back to the
    last-saved history CSV on error.  The outer browser lifecycle is important
    here: closing the popup and Job Summary tab still leaves Windchill's
    authentication/bootstrap tab alive, which otherwise appears as a stranded
    ``about:blank`` window after scheduled Worker Stats completes.
    Returns (worker_stats_list, error_message_or_None)."""
    from windchill_monitoring.module.edge_manager import AUTOMATION_LOCK
    if not AUTOMATION_LOCK.acquire(timeout=tracker_timing("worker", "automation_lock_timeout")):
        log.warning("Job stats: another Windchill browser automation is currently running — using history CSV.")
        snap = scrape_windchill_data(status_mode="FAILED")
        return _clean_list(snap.get("worker_stats", [])), None
    try:
        log.info("Opening Job Statistics and requesting summary statistics…")
        _, workers = scrape_worker_stats_auto(result_wait=tracker_timing("worker", "result_wait"))
        if workers:
            log.info(f"Job stats collected: {len(workers)} worker rows.")
            return _stamp_worker_ts(_clean_list(workers)), None
        log.info("No worker data captured — falling back to history CSV.")
        snap = scrape_windchill_data(status_mode="FAILED")
        return (_clean_list(snap.get("worker_stats", [])),
                "Job stats returned no worker rows; loaded saved history.")
    except Exception as e:
        log.error(f"Job stats exception: {e}")
        try:
            snap = scrape_windchill_data(status_mode="FAILED")
            return _clean_list(snap.get("worker_stats", [])), f"Job stats failed: {e}"
        except Exception:
            return [], f"Job stats failed: {e}"
    finally:
        AUTOMATION_LOCK.release()


# ── Worker stats (standalone, schedulable) ────────────────────────────────────
@windchill_monitoring_bp.route("/api/windchill-monitoring/worker-stats-auto", methods=["POST"])
def worker_stats_auto_api():
    log.info("Worker stats auto-collect triggered (standalone).")
    worker_stats, error = _collect_worker_stats()
    completed_at = record_tracker_completion("worker") if error is None else None
    return jsonify({
        "success": error is None,
        "worker_stats": worker_stats,
        "worker_stats_stale": error is not None,
        "completed_at": completed_at,
        "message": error or f"{len(worker_stats)} worker rows loaded."
    })


@fresh_edge_for_tracker(WVS_MONITOR_URL)
def _download_wvs_history():
    from windchill_monitoring.module.edge_manager import AUTOMATION_LOCK
    if not AUTOMATION_LOCK.acquire(timeout=tracker_timing("worker", "automation_lock_timeout")):
        return {"success": False, "message": "Another Windchill automation is running."}
    try:
        return download_wvs_job_history()
    finally:
        AUTOMATION_LOCK.release()


@windchill_monitoring_bp.route("/api/windchill-monitoring/wvs-history-download", methods=["POST"])
def wvs_history_download_api():
    """On-demand counterpart of the daily 23:50 CET/CEST download."""
    try:
        result = _download_wvs_history()
        return jsonify(result), (200 if result.get("success") else 409)
    except Exception as exc:
        log.error(f"WVS history download failed: {exc}", exc_info=True)
        return jsonify({"success": False, "message": str(exc)}), 500


# ── Preferences (automation scheduling + KPI-click behavior) ─────────────────
@windchill_monitoring_bp.route("/api/windchill-monitoring/preferences", methods=["GET"])
def get_wm_preferences():
    return jsonify({"success": True, "preferences": load_preferences("wm", WM_DEFAULTS)})


@windchill_monitoring_bp.route("/api/windchill-monitoring/preferences", methods=["POST"])
def save_wm_preferences():
    try:
        data = request.get_json(force=True) or {}
        # Read-only accounts reach this endpoint only through the Dashboard
        # settings tab (restoring a KPI tile they closed via its own ✕) — every
        # other preference (automation scheduling, custom filters, KPI-click
        # behavior) stays full_control-only no matter what a payload claims.
        if not module_has_capability(current_user(), "windchill_monitoring", "full_control"):
            data = {"dashboard_widgets": data["dashboard_widgets"]} if "dashboard_widgets" in data else {}
        dashboard_ranges = data.get("dashboard_data_ranges")
        if dashboard_ranges is not None:
            if not isinstance(dashboard_ranges, dict):
                return jsonify({"success": False, "message": "dashboard_data_ranges must be an object."}), 400
            for tracker, tracker_range in dashboard_ranges.items():
                if tracker not in WM_DEFAULTS["dashboard_data_ranges"] or not isinstance(tracker_range, dict):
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
        saved = save_preferences("wm", data)
        return jsonify({"success": True, "preferences": saved})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@windchill_monitoring_bp.route("/api/windchill-monitoring/timing-preferences", methods=["GET"])
def get_wm_timing_preferences():
    if not is_admin():
        return jsonify({"success": False, "message": "Administrator access required."}), 403
    return jsonify({"success": True, "timings": _wm_tracker_timings()})


@windchill_monitoring_bp.route("/api/windchill-monitoring/timing-preferences", methods=["POST"])
def save_wm_timing_preferences():
    if not is_admin():
        return jsonify({"success": False, "message": "Administrator access required."}), 403
    try:
        data = request.get_json(force=True) or {}
        timings = data.get("timings", data)
        non_wm_trackers = set(timings) - set(_WM_TIMING_TRACKERS)
        if non_wm_trackers:
            raise ValueError(
                "Unknown WM tracker timing: " + ", ".join(sorted(non_wm_trackers))
            )
        saved = save_tracker_timings(timings)
        return jsonify({"success": True, "timings": _wm_tracker_timings(saved)})
    except (TypeError, ValueError) as exc:
        return jsonify({"success": False, "message": str(exc)}), 400


# ── Run full automation ───────────────────────────────────────────────────────
_automation_progress = {}
_automation_progress_lock = Lock()


def _start_automation_step(run_id, tracker):
    """Publish the step that is actually controlling Edge right now."""
    if not run_id:
        return
    with _automation_progress_lock:
        progress = _automation_progress.setdefault(
            run_id, {"completed": {}, "current": None, "errors": {}, "done": False}
        )
        progress["current"] = tracker


def _mark_automation_step(run_id, tracker, error=None):
    """Publish an attempted step's completion, including failed attempts."""
    if not run_id:
        return
    with _automation_progress_lock:
        progress = _automation_progress.setdefault(
            run_id, {"completed": {}, "current": None, "errors": {}, "done": False}
        )
        progress["completed"][tracker] = datetime.now(timezone.utc).isoformat()
        if error:
            progress["errors"][tracker] = str(error)
        if progress.get("current") == tracker:
            progress["current"] = None


@windchill_monitoring_bp.route("/api/windchill-monitoring/automation-progress/<run_id>")
def automation_progress_api(run_id):
    with _automation_progress_lock:
        progress = _automation_progress.get(
            run_id, {"completed": {}, "current": None, "errors": {}, "done": False}
        )
        response = {
            "success": True, "completed": dict(progress["completed"]),
            "current": progress.get("current"),
            "errors": dict(progress.get("errors", {})), "done": progress["done"],
        }
        # The browser's final poll acknowledges the completed run and keeps
        # this short-lived registry from growing indefinitely.
        if progress["done"]:
            _automation_progress.pop(run_id, None)
        return jsonify(response)


@windchill_monitoring_bp.route("/api/windchill-monitoring/run-automation", methods=["POST"])
@serialized_automation_sequence
def run_automation_api():
    log.info("Full automation triggered.")
    payload = request.get_json(silent=True) or {}
    run_id = str(payload.get("run_id") or uuid4())
    with _automation_progress_lock:
        _automation_progress[run_id] = {
            "completed": {}, "current": None, "errors": {}, "done": False
        }
    wm_automation_prefs = load_preferences("wm", WM_DEFAULTS).get("automation", {})
    result = {
        "success": True, "transactions": [], "wvs_queue": [],
        "wvs_success": False,
        "worker_stats": [], "cadadmin_checkouts": [], "cadadmin_count": 0,
        "errors": [], "new_count": 0,
        "tx_grid_count": 0, "wvs_grid_counts": {}, "message": "",
        "skipped_trackers": [],
    }

    _start_automation_step(run_id, "transactions")

    # ── Step 0: Ensure Edge debug is running (auto-launch if needed) ──────────
    # ── Step 1: Transactions ──────────────────────────────────────────────────
    try:
        log.info("Step 1/4 — Running transaction filter automation…")
        date_range_days = wm_automation_prefs.get("transaction_date_range_days", 7)
        date_range_preset = wm_automation_prefs.get("transaction_date_range_preset", "custom")
        tx = run_transaction_filter_automation(date_range_days=date_range_days, date_range_preset=date_range_preset)
        if tx.get("success"):
            result["transactions"]  = _clean_list(tx.get("transactions", []))
            result["new_count"]     = tx.get("new_count", 0)
            result["tx_grid_count"] = tx.get("grid_count", 0)
            log.info(f"Transactions: {result['tx_grid_count']} failures captured.")
            record_tracker_completion("transactions")
            _mark_automation_step(run_id, "transactions")
        else:
            error = f"Transactions: {tx.get('message', 'unknown')}"
            result["errors"].append(error)
            _mark_automation_step(run_id, "transactions", error)
            log.warning(f"Transaction scraper: {tx.get('message')}")
    except Exception as e:
        error = f"Transaction scraper failed: {e}"
        result["errors"].append(error)
        _mark_automation_step(run_id, "transactions", error)
        log.error(f"Transaction exception: {e}")

    # ── Step 2: WVS Queue ─────────────────────────────────────────────────────
    # IMPORTANT: extract _grid_counts BEFORE cleaning so WVS rows are not corrupted
    _start_automation_step(run_id, "wvs")
    try:
        log.info("Step 2/4 — Scraping WVS job queue…")
        wvs_run = scrape_wvs_jobs_sequence(save_history=True)
        result["wvs_queue"] = _clean_list(wvs_run["wvs_queue"])
        result["wvs_grid_counts"] = wvs_run["wvs_grid_counts"]
        result["wvs_queue_summary"] = wvs_run["wvs_queue_summary"]
        result["wvs_summary_captured_at"] = wvs_run["wvs_summary_captured_at"]
        result["wvs_success"]     = True
        log.info(f"WVS queue: {len(result['wvs_queue'])} jobs. Grid counts: {result['wvs_grid_counts']}")
        record_tracker_completion("wvs")
        _mark_automation_step(run_id, "wvs")
    except Exception as e:
        error = f"WVS queue scraper failed: {e}"
        result["errors"].append(error)
        _mark_automation_step(run_id, "wvs", error)
        log.error(f"WVS exception: {e}")

    # ── Step 3: Job Statistics — isolated in a new Job Summary tab ───────────
    log.info("Step 3/4 — Opening a new Job Summary tab for Job Statistics…")
    _start_automation_step(run_id, "worker")
    worker_stats, worker_error = _collect_worker_stats()
    result["worker_stats"] = worker_stats
    if worker_error:
        result["errors"].append(worker_error)
        _mark_automation_step(run_id, "worker", worker_error)
    else:
        record_tracker_completion("worker")
        _mark_automation_step(run_id, "worker")

    # ── Step 4: Cadadmin checkouts (live scrape via Edge) ─────────────────────
    _start_automation_step(run_id, "cadadmin")
    try:
        log.info("Step 4/4 — Running cadadmin checkout scrape…")
        co = scrape_cadadmin_checkouts(save_history=True)
        result["cadadmin_checkouts"]   = _clean_list(co.get("checkouts", []))
        result["cadadmin_count"]       = co.get("count", 0)
        result["cadadmin_data_source"] = co.get("data_source")
        if co.get("success"):
            record_tracker_completion("cadadmin")
            log.info(f"Cadadmin checkout: {co.get('count', 0)} objects found "
                     f"(source: {co.get('data_source', 'unknown')}).")
            _mark_automation_step(run_id, "cadadmin")
        else:
            error = f"Cadadmin checkout: {co.get('message', 'unknown')}"
            result["errors"].append(error)
            _mark_automation_step(run_id, "cadadmin", error)
            log.warning(f"Cadadmin checkout: {co.get('message')}")
    except Exception as e:
        error = f"Cadadmin checkout scraper failed: {e}"
        result["errors"].append(error)
        _mark_automation_step(run_id, "cadadmin", error)
        log.error(f"Cadadmin exception: {e}")

    # ── Apply user-defined output filters (Settings → Filtering tab) ─────────
    result.update(_apply_wm_custom_filters({
        "transactions":       result["transactions"],
        "wvs_queue":          result["wvs_queue"],
        "worker_stats":       result["worker_stats"],
        "cadadmin_checkouts": result["cadadmin_checkouts"],
    }))

    # ── Summary ───────────────────────────────────────────────────────────────
    parts = []
    if result["transactions"]:
        parts.append(f"{result['tx_grid_count'] or len(result['transactions'])} failures")
    if result["wvs_queue"]:
        parts.append(f"{len(result['wvs_queue'])} WVS jobs")
    if result["cadadmin_count"] >= 0:
        parts.append(f"{result['cadadmin_count']} cadadmin checkout(s)")
    result["message"] = "Updated: " + ", ".join(parts) if parts else "No new data found."
    if result["errors"]:
        result["message"] += " | Errors: " + "; ".join(result["errors"])
        result["success"] = len(result["errors"]) < 4  # tolerate partial Page 1 failures

    # Shared with wm_scheduler.py's own last_run write — this is the one
    # "did automation actually run" marker the dashboard footer should
    # trust, since it's set on every real run attempt regardless of
    # whether any individual tracker found new data (unlike transactions'
    # per-row collected_at — see windchill_monitoring_refresh_api above).
    last_run = datetime.now(timezone.utc).isoformat()
    save_preferences("wm_scheduler", {"last_run": last_run})
    result["last_run"] = last_run
    # The overall run time must not be presented as a successful completion
    # time for a tracker that failed or was skipped during this run.
    result["tracker_last_runs"] = tracker_last_runs()
    result["run_id"] = run_id
    with _automation_progress_lock:
        _automation_progress.setdefault(run_id, {"completed": {}})["done"] = True

    log.info(f"Automation complete: {result['message']}")
    return jsonify(result)


# ── Filter transactions only ──────────────────────────────────────────────────
@windchill_monitoring_bp.route("/api/windchill-monitoring/filter-transactions", methods=["POST"])
def windchill_filter_transactions_api():
    try:
        request_data = request.get_json(silent=True) or {}
        current_day_only = request_data.get("scan_mode") == "current_day"
        wm_automation_prefs = load_preferences("wm", WM_DEFAULTS)["automation"]
        date_range_days = wm_automation_prefs.get("transaction_date_range_days", 7)
        date_range_preset = wm_automation_prefs.get("transaction_date_range_preset", "custom")
        result = run_transaction_filter_automation(
            date_range_days=date_range_days,
            date_range_preset=date_range_preset,
            current_day_only=current_day_only,
        )
        if "transactions" in result:
            result["transactions"] = _clean_list(result["transactions"])
        result["tx_grid_count"] = result.get("grid_count", 0)
        result["completed_at"] = (
            record_tracker_completion("transactions") if result.get("success") else None
        )
        return jsonify(result), (200 if result.get("success") else 500)
    except Exception as e:
        return jsonify({"success": False, "message": str(e), "transactions": [],
                        "new_count": 0, "grid_count": 0, "tx_grid_count": 0}), 500


# ── Target-system transaction export (ad-hoc report, own history workbook) ───
@windchill_monitoring_bp.route("/api/windchill-monitoring/export-transactions-excel", methods=["POST"])
def windchill_export_transactions_excel_api():
    try:
        data = request.get_json(force=True) or {}
        target_system = (data.get("target_system") or "").strip()
        from_date = (data.get("from_date") or "").strip()
        to_date = (data.get("to_date") or "").strip()
        status = (data.get("status") or "").strip()
        if not target_system:
            return jsonify({"success": False, "message": "Target system is required."}), 400
        if not from_date or not to_date:
            return jsonify({"success": False, "message": "From date and To date are required."}), 400

        log.info(f"Transaction export triggered — target_system={target_system}, "
                 f"range={from_date}->{to_date}, status={status or 'All'}")
        result = run_transaction_export_automation(target_system, from_date, to_date, status)
        if not result.get("success"):
            log.warning(f"Transaction export failed: {result.get('message')}")
            return jsonify(result), 500

        rows = result.get("transactions", [])
        if not rows:
            return jsonify({"success": True, "message": result.get("message", "No matching transactions found."),
                            "transactions": []}), 200

        buf = build_transaction_export_workbook(rows, target_system, from_date, to_date)
        safe_target = "".join(c if c.isalnum() or c in "-_" else "_" for c in target_system)
        fname = report_filename(
            f"windchill_transactions_{safe_target}_{from_date}_to_{to_date}",
            "xlsx",
        )
        log.info(f"Transaction export complete — {len(rows)} row(s) for '{target_system}'.")
        return send_file(buf, as_attachment=True, download_name=fname,
                          mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    except Exception as e:
        log.error(f"Transaction export API error: {e}", exc_info=True)
        return jsonify({"success": False, "message": str(e)}), 500


# ── Open Job Statistics popup ─────────────────────────────────────────────────
@windchill_monitoring_bp.route("/api/windchill-monitoring/open-stats-popup", methods=["POST"])
def open_stats_popup_api():
    from windchill_monitoring.module.edge_manager import AUTOMATION_LOCK
    if not AUTOMATION_LOCK.acquire(timeout=tracker_timing("worker", "automation_lock_timeout")):
        return jsonify({"success": False, "message": "Another Windchill browser automation is currently running. Try again shortly."})
    try:
        driver = _build_driver()
        monitor_handle = _get_wvs_handle(driver)
        if not monitor_handle:
            driver.switch_to.window(driver.window_handles[0])
            driver.get(WVS_MONITOR_URL)
            import time; time.sleep(4)
            monitor_handle = driver.current_window_handle
        _close_stale_stats(driver, monitor_handle)
        stats_handle = open_stats_popup(driver, monitor_handle)
        if stats_handle:
            return jsonify({"success": True, "message": "Job Statistics popup opened in Edge."})
        return jsonify({"success": False, "message": "Could not open stats popup. Is Edge running on port 9222?"})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        AUTOMATION_LOCK.release()


# ── Collect stats (long-poll) ─────────────────────────────────────────────────
@windchill_monitoring_bp.route("/api/windchill-monitoring/collect-stats", methods=["POST"])
def collect_stats_api():
    log.info("Collect Stats clicked — starting automatic Job Statistics collection.")
    from windchill_monitoring.module.edge_manager import AUTOMATION_LOCK
    if not AUTOMATION_LOCK.acquire(timeout=tracker_timing("worker", "automation_lock_timeout")):
        return jsonify({"success": False, "message": "Another Windchill browser automation is currently running. Try again shortly."})
    try:
        summary, workers = scrape_worker_stats_auto(
            result_wait=tracker_timing("worker", "result_wait")
        )

        if workers:
            completed_at = record_tracker_completion("worker")
            return jsonify({
                "success": True,
                "worker_stats": _stamp_worker_ts(_clean_list(workers)),
                "summary_stats": _clean_list(summary),
                "completed_at": completed_at,
                "message": f"Collected {len(workers)} worker stat rows."
            })
        return jsonify({"success": False,
                        "message": "Summary statistics completed, but no worker data was found."})
    except Exception as e:
        log.error(f"Collect Stats failed: {e}", exc_info=True)
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        AUTOMATION_LOCK.release()


# ── Launch Edge (automation profile) ─────────────────────────────────────────
@windchill_monitoring_bp.route("/api/windchill-monitoring/launch-edge", methods=["POST"])
def windchill_launch_edge_api():
    try:
        if is_debug_port_alive():
            return jsonify({
                "success": True,
                "message": f"Edge automation profile already running on port {DEBUG_PORT}."
            })
        launched = launch_edge_debug()
        if not launched:
            return jsonify({"success": False, "message": "Edge not found on this machine."}), 404
        # launch_edge_debug() only starts the process; the debug port isn't
        # bound instantly. Without waiting here, the button reported success
        # immediately and a "Run Now" click seconds later could still hit
        # "Edge automation profile is not running" even though the launch
        # genuinely worked — it just hadn't finished starting yet.
        if not wait_for_debug_port(timeout=25):
            return jsonify({
                "success": False,
                "message": f"Edge did not become reachable on port {DEBUG_PORT} within 25s."
            }), 500
        from windchill_monitoring.module.edge_manager import preserve_application_tabs
        from windchill_monitoring.module.windchill_credentials import sign_in_if_needed
        driver = _build_driver()
        preserve_application_tabs(driver)
        automatic_sign_in = sign_in_if_needed(driver)
        return jsonify({
            "success": True,
            "message": (
                f"Edge automation profile launched on port {DEBUG_PORT}. "
                + ("Saved Windchill credentials were submitted."
                   if automatic_sign_in else
                   "Log in to Windchill when the browser opens; the session will be saved.")
            )
        })
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


# ── WVS Queue (live scrape, standalone) ──────────────────────────────────────
@windchill_monitoring_bp.route("/api/windchill-monitoring/wvs-queue", methods=["POST"])
def wvs_queue_api():
    log.info("WVS queue live scrape triggered (standalone).")
    try:
        edge_ready = ensure_edge_debug_ready(wait_secs=25)
        if not edge_ready:
            return jsonify({
                "success": False, "wvs_queue": [], "wvs_grid_counts": {},
                "message": "Edge automation profile could not start. Check that msedge.exe is installed and port is free."
            }), 500
        wvs_run = scrape_wvs_jobs_sequence(save_history=True)
        clean_wvs = _clean_list(wvs_run["wvs_queue"])
        log.info(f"WVS queue sequence: {len(clean_wvs)} jobs and {len(wvs_run['wvs_queue_summary'])} queue summaries.")
        return jsonify({
            "success": True,
            "wvs_queue": clean_wvs,
            "wvs_grid_counts": wvs_run["wvs_grid_counts"],
            "wvs_queue_summary": wvs_run["wvs_queue_summary"],
            "wvs_summary_captured_at": wvs_run["wvs_summary_captured_at"],
            "completed_at": record_tracker_completion("wvs"),
            "message": f"{len(clean_wvs)} WVS jobs loaded."
        })
    except Exception as e:
        log.error(f"WVS queue standalone API error: {e}", exc_info=True)
        return jsonify({"success": False, "wvs_queue": [], "wvs_grid_counts": {}, "message": str(e)}), 500


# ── Cadadmin Checkout (live scrape) ───────────────────────────────────────────
@windchill_monitoring_bp.route("/api/windchill-monitoring/cadadmin-checkout", methods=["POST"])
def cadadmin_checkout_api():
    log.info("Cadadmin checkout scrape triggered.")
    try:
        result = scrape_cadadmin_checkouts(save_history=True)
        result["checkouts"] = _clean_list(result.get("checkouts", []))
        result["completed_at"] = (
            record_tracker_completion("cadadmin") if result.get("success") else None
        )
        status = 200 if result.get("success") else 500
        if result.get("success"):
            log.info(f"Cadadmin checkout standalone: {result.get('count', 0)} objects "
                     f"(source: {result.get('data_source', 'unknown')}).")
        return jsonify(result), status
    except Exception as e:
        log.error(f"Cadadmin checkout API error: {e}", exc_info=True)
        return jsonify({"success": False, "checkouts": [], "count": 0, "message": str(e)}), 500


# ── Manual full-automation trigger (bypasses the hourly scheduler) ──────────
@windchill_monitoring_bp.route("/api/windchill-monitoring/run-automation-now", methods=["POST"])
def run_automation_now():
    """Manual force-run of transactions+wvs+cadadmin, bypassing the
    scheduler's hourly due-check (still subject to the VPN reachability
    gate) — used by the Restart Manager's "Run automation now" button so
    it can kick things off without anyone opening this module in a
    browser."""
    from windchill_monitoring.module.wm_scheduler import run_now
    try:
        return jsonify(run_now())
    except Exception as e:
        log.error(f"Manual automation trigger failed: {e}", exc_info=True)
        return jsonify({"ok": False, "error": str(e)}), 500
