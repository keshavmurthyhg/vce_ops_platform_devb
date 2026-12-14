import base64, html, json, socket, threading, time
import inspect
from datetime import datetime
from pathlib import Path
from flask import Blueprint, jsonify, render_template, request
from .settings import ALERT_RULE_LABELS, NOTIFICATIONS, load_settings, recipients_for, save_settings
from common.config import ENV

ROOT = Path(__file__).resolve().parents[1]
notification_controls_bp = Blueprint("notification_controls", __name__, template_folder="templates", static_folder="static", static_url_path="/notification-controls/static")
_jobs = {}
_lock = threading.Lock()
_job_dir = ROOT / "data" / "notification_jobs"
_scheduler_started = False
_central_alert_hour_state = {"alerts": None, "freshness": None}
_schedule_state_path = ROOT / "data" / "preferences" / "notification_schedule_state.json"
_central_alert_schedule_path = ROOT / "data" / "preferences" / "central_alert_schedule.json"
_alert_master_path = ROOT / "data" / "preferences" / "alert_master.json"
_prod_access_state_path = ROOT / "data" / "preferences" / "prod_access_ip_state.json"
_prod_access_check_lock = threading.Lock()
_CENTRAL_ALERT_SCHEDULE_DEFAULTS = {
    "enabled": True,
    "minute_after_hour": 15,
    "freshness_minutes": 60,
}
_DIGEST_REFRESH_RETRY_DELAYS = (30, 90)

# The WM scheduler retains legacy configuration keys for backward
# compatibility.  Never expose those keys in operator-facing digest text:
# ``change_report`` actually runs Failed ESI Transaction collection and
# ``distribution_targets`` runs Pending ESI Transaction collection.
_DIGEST_SOURCE_LABELS = {
    ("wm", "change_report"): "Failed ESI Transaction",
    ("wm", "distribution_targets"): "Pending ESI Transaction",
    ("wm", "onr_doc"): "ONR Document History",
}

_JOB_LABELS = {
    "command_summary": "Monthly Report Card",
    "command_daily_digest": "Enhanced Daily Digest",
    "prod_access": "PROD access notification",
    "command_alert": "Command Center Alerts",
    "windchill_alert": "Windchill Alerts",
    "support_alert": "Support Email Alerts",
    "failure_alert": "PROD Failure Alerts",
}


def _current_lan_ip():
    """Return the interface address used for normal outbound LAN traffic."""
    connection = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # UDP connect selects a route without sending a packet.  This avoids
        # gethostbyname(hostname), which can return loopback or a stale adapter.
        connection.connect(("8.8.8.8", 80))
        return connection.getsockname()[0]
    finally:
        connection.close()


def check_prod_access_ip():
    """Notify subscribed members once per PROD IP, retrying failed recipients."""
    if str(ENV).upper() != "PROD":
        return {"checked": False, "reason": "not_prod", "sent": 0}
    if not _prod_access_check_lock.acquire(blocking=False):
        return {"checked": False, "reason": "already_running", "sent": 0}
    try:
        recipients = recipients_for("prod_access")
        if not recipients:
            return {"checked": True, "reason": "no_recipients", "sent": 0}
        address = _current_lan_ip()
        if not address or address.startswith("127.") or address == "0.0.0.0":
            raise RuntimeError("No usable PROD LAN IP was detected.")
        try:
            state = json.loads(_prod_access_state_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, ValueError, TypeError):
            state = {}
        notified = state.get("notified") if isinstance(state.get("notified"), dict) else {}
        notified = {email: value for email, value in notified.items() if email in recipients}
        pending = [email for email in recipients if notified.get(email, {}).get("ip") != address]
        if not pending:
            return {"checked": True, "reason": "unchanged", "ip": address, "sent": 0}

        from common.utils.teams_notifier import send_teams_message
        url = f"http://{address}:5000"
        checked = datetime.now().astimezone().isoformat(timespec="seconds")
        body = (
            "<html><body><h2>PROD OPS Platform access</h2>"
            f"<p>Current network IP: <b>{html.escape(address)}</b><br>Checked: {html.escape(checked)}</p>"
            f'<p><a href="{html.escape(url)}">Open PROD OPS Platform</a></p>'
            "<p>Connect to the company network or the appropriate VPN to use this link.</p>"
            "</body></html>"
        )
        failures = []
        for email in pending:
            result = send_teams_message("PROD OPS Platform access", body, to=email)
            if not result.get("success"):
                failures.append(email)
                continue
            notified[email] = {"ip": address, "submitted_at": checked}
            _prod_access_state_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = _prod_access_state_path.with_suffix(f".{time.time_ns():x}.tmp")
            temporary.write_text(json.dumps({"notified": notified}, indent=2), encoding="utf-8")
            temporary.replace(_prod_access_state_path)
        if failures:
            raise RuntimeError("PROD access email failed for: " + ", ".join(failures))
        return {"checked": True, "reason": "changed", "ip": address, "sent": len(pending)}
    finally:
        _prod_access_check_lock.release()


def _digest_sections_for_period(settings, period):
    """Return sections selected for this digest, accepting legacy booleans."""
    wanted = "morning" if period == "morning" else "evening"
    included = []
    for key, selection in (settings.get("sections") or {}).items():
        if selection is True or selection == "both" or selection == wanted:
            included.append(key)
    return included


def _set_job(job_id, values):
    """Persist status so Flask workers/reloader processes see the same job."""
    with _lock:
        current = dict(_jobs.get(job_id) or {})
        current.update(values)
        _jobs[job_id] = current
        _job_dir.mkdir(parents=True, exist_ok=True)
        target = _job_dir / f"{job_id}.json"
        temporary = target.with_suffix(f".{time.time_ns():x}.tmp")
        temporary.write_text(json.dumps(current), encoding="utf-8")
        temporary.replace(target)
    return current


def _get_job(job_id):
    with _lock:
        if job_id in _jobs:
            return dict(_jobs[job_id])
    try:
        return json.loads((_job_dir / f"{job_id}.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError):
        return None


def _send_outlook_for_job(send_outlook, subject, body, recipient, attachments, kind, job_id):
    """Pass correlation metadata while retaining compatibility with injected senders."""
    parameters = inspect.signature(send_outlook).parameters
    kwargs = {}
    if "notification_type" in parameters:
        kwargs["notification_type"] = kind
    if "job_id" in parameters:
        kwargs["job_id"] = job_id
    return send_outlook(subject, body, recipient, attachments, **kwargs)


def _failed_digest_sources(failures):
    """Convert display labels from the refresh coordinator into a selection."""
    selected = {"ops": [], "wm": []}
    for failure in failures or ():
        group, separator, tracker = str(failure).partition(" ")
        key = group.strip().lower()
        tracker = tracker.strip()
        if separator and key in selected and tracker and tracker not in selected[key]:
            selected[key].append(tracker)
    return selected


def _refresh_digest_sources(prepare_recent_data, freshness_minutes, sleep=time.sleep):
    """Refresh digest inputs, retrying only failed collectors with backoff.

    Retries are deliberately bounded.  A persistent upstream outage must not
    hold the notification worker forever or prevent the digest from being
    delivered with the last available snapshot.
    """
    result = prepare_recent_data(
        max_age_minutes=freshness_minutes,
        respect_schedule=False,
    )
    attempts = 1
    for delay in _DIGEST_REFRESH_RETRY_DELAYS:
        failures = result.get("failures") or []
        selected = _failed_digest_sources(failures)
        if not failures or not any(selected.values()):
            break
        sleep(delay)
        retry = prepare_recent_data(
            max_age_minutes=freshness_minutes,
            selected=selected,
            respect_schedule=False,
        )
        attempts += 1
        # The retry is authoritative for the selected failed sources, while
        # the first result retains the full refreshed/reused source summary.
        result["failures"] = retry.get("failures") or []
        result["error"] = retry.get("error")
        result["ok"] = not result["failures"]
        for group in ("ops", "wm"):
            refreshed = result.setdefault("refreshed", {}).setdefault(group, [])
            for tracker in (retry.get("refreshed", {}).get(group) or []):
                if tracker not in refreshed:
                    refreshed.append(tracker)
    result["attempts"] = attempts
    return result


def _digest_partial_data_warning(html_body, failures, attempts):
    display_sources = []
    for item in failures:
        group, separator, tracker = str(item).partition(" ")
        key = group.strip().lower()
        tracker = tracker.strip()
        label = _DIGEST_SOURCE_LABELS.get((key, tracker)) if separator else None
        display_sources.append(f"{group.upper()} {label}" if label else str(item))
    sources = ", ".join(html.escape(item) for item in display_sources)
    warning = (
        '<div style="margin:0 0 16px;padding:12px 16px;border:1px solid #d97706;'
        'background:#fff7ed;color:#7c2d12;font:600 14px Segoe UI,Arial,sans-serif">'
        f'Partial data notice: {sources} could not be refreshed after {attempts} attempts. '
        'The affected sections use the last available saved snapshot.</div>'
    )
    body = str(html_body or "")
    lower = body.lower()
    body_index = lower.find("<body")
    if body_index >= 0:
        close_index = body.find(">", body_index)
        if close_index >= 0:
            return body[:close_index + 1] + warning + body[close_index + 1:]
    return warning + body


def _worker(job_id, kind, scheduled_digest_slot=None):
    from common.automation_health import finish_run, start_run
    health_run = start_run(f"Notification - {_JOB_LABELS.get(kind, kind)}", trigger="scheduled",
                           details={"notification_type": kind, "job_id": job_id})
    try:
        label = _JOB_LABELS.get(kind, NOTIFICATIONS.get(kind, kind.replace("_", " ").title()))
        initial_message = (
            "Checking source freshness before generating the Enhanced Daily Digest..."
            if kind == "command_daily_digest"
            else f"Running {label} automation..."
        )
        _set_job(job_id, {"status": "running", "phase": "automation", "message": initial_message})
        if kind == "command_summary":
            from command_center.daily_digest.run_digest import send_outlook
            from command_center.monthly_report import build_monthly_report, collect_monthly_data, monthly_report_filename, write_monthly_attachment, write_monthly_charts

            monthly_settings = load_settings()["alerts"]["command_summary"]
            data = collect_monthly_data(date_range=monthly_settings.get("date_range"))
            included_charts = [key for key, enabled in (monthly_settings.get("sections") or {}).items() if enabled]
            chart_types = monthly_settings.get("chart_types") or {}
            report = build_monthly_report(data, included_charts=included_charts, chart_types=chart_types)
            output_dir = ROOT / "outputs" / "command_center" / "monthly_report"
            attachment = write_monthly_attachment(
                data, output_dir / monthly_report_filename(data),
                included_charts=included_charts, chart_types=chart_types,
            )
            chart_attachments = write_monthly_charts(
                data, output_dir, included_charts=included_charts, chart_types=chart_types
            )
            recipients = recipients_for(kind)
            _set_job(job_id, {"status": "running", "phase": "email", "message": f"{label} automation completed. Triggering email..."})
            failed = [email for email in recipients if not _send_outlook_for_job(
                send_outlook, report["subject"], report["html"], email,
                [attachment, *chart_attachments], kind, job_id,
            ).get("success")]
            if failed:
                raise RuntimeError("Outlook submission failed for: " + ", ".join(failed))
            message = f"Monthly report card submitted to Outlook for {len(recipients)} enabled member(s)."
        elif kind == "command_daily_digest":
            from command_center.daily_digest.report import IST, build_digest, collect_digest_data, write_daily_attachment
            from command_center.daily_digest.morning_refresh import prepare_recent_data
            from command_center.daily_digest.run_digest import outlook_asset_attachments, send_outlook

            digest_settings = load_settings()["alerts"][kind]
            freshness_minutes = digest_settings["schedule"].get("freshness_minutes", 60)
            # A digest is a point-in-time report.  Stale sources must be
            # refreshed even when their standalone automation is disabled or
            # not due; otherwise old persisted rows can be emailed as current.
            refresh_results = _refresh_digest_sources(
                prepare_recent_data, freshness_minutes,
            )
            failures = refresh_results.get("failures") or []

            refreshed = refresh_results.get("refreshed") or {}
            refreshed_sources = [
                f"{group.upper()} {tracker}"
                for group in ("ops", "wm")
                for tracker in (refreshed.get(group) or [])
            ]
            freshness_summary = (
                f"Refreshed {len(refreshed_sources)} stale source(s): " + ", ".join(refreshed_sources)
                if refreshed_sources
                else f"All source data is within the {freshness_minutes}-minute freshness window; reused without automation"
            )

            now = datetime.now(IST)
            digest_slot = scheduled_digest_slot or ("morning" if now.hour < 12 else "evening")
            report_period = "morning" if digest_slot == "morning" else "afternoon"
            data = collect_digest_data(report_period, now=now)
            included_sections = _digest_sections_for_period(digest_settings, digest_slot)
            data["_included_sections"] = included_sections
            show_switch = digest_settings.get("show_outlook_switch_animation", True)
            digest = build_digest(data, show_outlook_switch=show_switch)
            if failures:
                digest["html"] = _digest_partial_data_warning(
                    digest["html"], failures, refresh_results.get("attempts", 1),
                )
            output_dir = ROOT / "command_center" / "daily_digest" / "output"
            report_attachment = write_daily_attachment(
                data, output_dir / f"command_center_daily_report_{now:%Y%m%d_%H%M}.xlsx",
                included_sections=included_sections,
            )
            job_log_attachments = []
            if digest_slot == "morning":
                from command_center.daily_digest.job_log_attachments import (
                    collect_morning_digest_job_logs,
                )
                job_log_attachments = collect_morning_digest_job_logs(data)
            recipients = recipients_for(kind, digest_period=digest_slot)
            _set_job(job_id, {
                "status": "running",
                "phase": "email",
                "message": f"{freshness_summary}. Triggering email...",
            })
            failed = [
                email for email in recipients
                if not _send_outlook_for_job(
                    send_outlook, digest["subject"], digest["html"], email,
                    [report_attachment, *job_log_attachments, *outlook_asset_attachments(include_switch=show_switch)], kind, job_id,
                ).get("success")
            ]
            if failed:
                raise RuntimeError("Outlook submission failed for: " + ", ".join(failed))
            message = f"Enhanced {digest_slot} digest submitted to Outlook for {len(recipients)} enabled member(s)."
            if failures:
                message += " Partial data used after refresh retries failed: " + ", ".join(failures) + "."
        elif kind == "prod_access":
            from common.utils.teams_notifier import send_teams_message
            address = _current_lan_ip()
            url = f"http://{address}:5000"
            html = f'<html><body><h2>PROD OPS Platform access</h2><p><a href="{url}">Open PROD OPS Platform</a></p></body></html>'
            _set_job(job_id, {"status": "running", "phase": "email", "message": f"Triggering {label} email..."})
            failed = [email for email in recipients_for(kind) if not send_teams_message("PROD OPS Platform access", html, to=email).get("success")]
            if failed:
                raise RuntimeError("Outlook submission failed for: " + ", ".join(failed))
            message = f"Submitted to Outlook for {len(recipients_for(kind))} enabled member(s)."
        elif kind in {"command_alert", "windchill_alert", "support_alert", "failure_alert"}:
            # Paper-rocket sends use the same scoped data, rule state, KPI
            # summary, headed tables, and attachments as the central cards.
            # Daily/monthly digest builders remain intentionally separate.
            from notification_controls.alert_runner import refresh_and_run_alerts
            manual_targets = {
                "command_alert": ("command_center", None),
                "windchill_alert": ("windchill", None),
                "support_alert": ("operations", "aging_support_emails"),
                "failure_alert": ("operations", "prod_integration_failures"),
            }
            tracker, only_rule = manual_targets[kind]
            outcome = refresh_and_run_alerts(
                tracker, send=True, force_refresh=False, only_rule=only_rule,
            )
            if not outcome.get("success"):
                tracker_result = (outcome.get("results") or {}).get(tracker) or {}
                raise RuntimeError(
                    tracker_result.get("message") or outcome.get("message")
                    or "Central alert evaluation failed."
                )
            tracker_result = (outcome.get("results") or {}).get(tracker) or {}
            event_count = len(tracker_result.get("events") or [])
            if tracker_result.get("master_paused"):
                message = tracker_result.get("message") or "All alert emails are paused by the admin master switch."
            elif outcome.get("sent"):
                message = f"Sent {event_count} central alert event(s) using the latest scoped data."
            else:
                message = "No new alert condition was found, so no email was sent."
        else:
            raise RuntimeError(f"No manual runner is registered for {kind}.")
        result = {"status": "complete", "phase": "complete", "message": message}
    except Exception as exc:
        result = {"status": "failed", "phase": "failed", "message": str(exc)}
    _set_job(job_id, result)
    finish_run(
        health_run, success=result["status"] == "complete", message=result.get("message", ""),
        email_expected=kind in {"command_summary", "command_daily_digest", "prod_access"},
        next_action=("No action required; verify the next scheduled occurrence."
                     if result["status"] == "complete"
                     else "Correct the reported automation or Outlook failure and rerun this notification."),
    )


def _scheduled_key(kind, now):
    """Return the latest schedule slot that is due at *now*.

    The scheduler polls in the background, so requiring an exact ``HH:MM``
    match makes a notification disappear for the whole day whenever the
    process is starting, paused, or busy during that one-minute window.
    Treat a slot as due after its configured time instead.  For twice-daily
    schedules, evaluate the latest slot first so an evening restart does not
    send a stale morning digest immediately before the evening digest.
    ``run_due_notifications`` still de-duplicates the returned period key.
    """
    alert = load_settings()["alerts"].get(kind) or {}
    schedule = alert.get("schedule") or {}
    if not alert.get("enabled"):
        return None
    current_time = now.strftime("%H:%M")
    if schedule.get("frequency") == "twice_daily":
        due_slots = []
        for slot in ("morning", "evening"):
            slot_schedule = schedule.get(slot) or {}
            scheduled_time = slot_schedule.get("time")
            if slot_schedule.get("enabled") and scheduled_time and current_time >= scheduled_time:
                due_slots.append((scheduled_time, slot))
        if due_slots:
            _, slot = max(due_slots)
            return f"{kind}:{slot}:{now:%Y-%m-%d}"
        return None
    if current_time < schedule.get("time", ""):
        return None
    if schedule.get("frequency") == "monthly":
        if now.day != schedule.get("day", 1):
            return None
        return f"{kind}:{now:%Y-%m}"
    return f"{kind}:{now:%Y-%m-%d}"


def run_due_notifications(now=None):
    """Start each due scheduled notification once for the current period."""
    now = now or datetime.now().astimezone()
    try:
        state = json.loads(_schedule_state_path.read_text(encoding="utf-8"))
    except Exception:
        state = {}
    started = []
    # Critical, support-aging, and PROD-failure rules are evaluated by the
    # central per-tracker alert runner. Do not also schedule their legacy jobs.
    for kind in ("command_summary", "command_daily_digest"):
        key = _scheduled_key(kind, now)
        digest_period = key.split(":")[1] if key and kind == "command_daily_digest" else None
        if (not key or state.get(kind) == key
                or not recipients_for(kind, digest_period=digest_period)):
            continue
        # Claim the period before starting, preventing the minute poll from
        # launching duplicates while Outlook/the digest runner is busy.
        state[kind] = key
        _schedule_state_path.parent.mkdir(parents=True, exist_ok=True)
        _schedule_state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
        job_id = f"scheduled-{kind}-{time.time_ns():x}"
        label = _JOB_LABELS.get(kind, NOTIFICATIONS.get(kind, kind.replace("_", " ").title()))
        _set_job(job_id, {"status": "running", "phase": "queued", "message": f"Starting {label} automation...", "scheduled": True})
        threading.Thread(target=_worker, args=(job_id, kind, digest_period), daemon=True).start()
        started.append(kind)
    return started


def run_due_central_alerts(now=None):
    """Run the configurable hourly alert pass after normal automation."""
    global _central_alert_hour_state
    now = now or datetime.now().astimezone()
    schedule = load_central_alert_schedule()
    from notification_controls.alert_runner import alerts_master_enabled
    master = load_alert_master()
    freshness_due = schedule["enabled"] and now.minute >= schedule["minute_after_hour"]
    alert_due = alerts_master_enabled() and now.minute >= master["minute_after_hour"]
    hour_key = now.strftime("%Y-%m-%dT%H")
    run_freshness = freshness_due and _central_alert_hour_state["freshness"] != hour_key
    run_alerts = alert_due and _central_alert_hour_state["alerts"] != hour_key
    if not run_freshness and not run_alerts:
        return False
    if run_freshness:
        _central_alert_hour_state["freshness"] = hour_key
    if run_alerts:
        _central_alert_hour_state["alerts"] = hour_key
    def worker():
        from notification_controls.alert_runner import refresh_and_run_alerts, run_current_alerts
        if run_freshness:
            # Recovery check: reuse healthy recent results and launch only
            # sources older than the configured freshness window.
            refresh_and_run_alerts(
                send=True, force_refresh=False,
                freshness_minutes=schedule["freshness_minutes"],
            )
        elif run_alerts:
            run_current_alerts(send=True)
    threading.Thread(target=worker, daemon=True, name="central-alert-hourly").start()
    return True


def validate_central_alert_schedule(payload):
    if not isinstance(payload, dict) or type(payload.get("enabled")) is not bool:
        raise ValueError("Hourly central-alert scheduler enabled must be true or false.")
    try:
        minute = int(payload.get("minute_after_hour"))
        freshness = int(payload.get("freshness_minutes"))
    except (TypeError, ValueError):
        raise ValueError("Run minute and freshness window must be whole numbers.")
    if not 0 <= minute <= 59:
        raise ValueError("Run minute must be between 0 and 59.")
    if not 1 <= freshness <= 1440:
        raise ValueError("Freshness window must be between 1 and 1440 minutes.")
    return {"enabled": payload["enabled"], "minute_after_hour": minute, "freshness_minutes": freshness}


def load_central_alert_schedule():
    try:
        return validate_central_alert_schedule(json.loads(_central_alert_schedule_path.read_text(encoding="utf-8")))
    except (FileNotFoundError, OSError, ValueError, json.JSONDecodeError):
        return dict(_CENTRAL_ALERT_SCHEDULE_DEFAULTS)


def save_central_alert_schedule(payload):
    schedule = validate_central_alert_schedule(payload)
    _central_alert_schedule_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = _central_alert_schedule_path.with_suffix(f".{time.time_ns():x}.tmp")
    temporary.write_text(json.dumps(schedule, indent=2), encoding="utf-8")
    temporary.replace(_central_alert_schedule_path)
    return schedule


def load_alert_master():
    defaults = {"enabled": True, "minute_after_hour": 15, "freshness_minutes": 60}
    try:
        return validate_central_alert_schedule(json.loads(_alert_master_path.read_text(encoding="utf-8")))
    except (FileNotFoundError, OSError, ValueError, json.JSONDecodeError):
        return defaults


def save_alert_master(payload):
    settings = validate_central_alert_schedule(payload)
    _alert_master_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = _alert_master_path.with_suffix(f".{time.time_ns():x}.tmp")
    temporary.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    temporary.replace(_alert_master_path)
    return settings


def start_notification_scheduler():
    """Start this deployment's notification loop once.

    Environment is deliberately not a gate: DEVA, TEST, and PROD each have
    independent settings and state.  Individual saved alert/digest enablement
    and recipient controls decide whether a due action actually runs.
    """
    global _scheduler_started
    with _lock:
        if _scheduler_started:
            return False
        _scheduler_started = True
    def loop():
        while True:
            try:
                run_due_notifications()
                run_due_central_alerts()
                from common.automation_health import send_due_summary
                send_due_summary()
                # Keep this last: a temporary Outlook/network failure must not
                # prevent normal digest and central-alert scheduling.
                check_prod_access_ip()
            except Exception:
                pass
            time.sleep(30)
    threading.Thread(target=loop, name="notification-scheduler", daemon=True).start()
    return True


@notification_controls_bp.route("/notification-controls")
def page():
    return render_template("notification_controls.html")


@notification_controls_bp.route("/api/notification-controls/settings", methods=["GET", "POST"])
def settings_api():
    try:
        payload = request.get_json(silent=True) or {}
        if request.method == "POST":
            current = load_settings()
            # Recipient subscriptions (including CC daily/monthly selections)
            # are independent persisted state. A partial alert-settings save
            # must never replace them with defaults or an empty list.
            members = payload["members"] if "members" in payload else current["members"]
            alerts = payload["alerts"] if "alerts" in payload else current["alerts"]
            data = save_settings(members, alerts)
        else:
            data = load_settings()
        return jsonify(
            ok=True,
            notifications=NOTIFICATIONS,
            alert_rule_labels=ALERT_RULE_LABELS,
            **data,
        )
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400


@notification_controls_bp.route("/api/notification-controls/automation-triggers", methods=["GET", "POST"])
def automation_triggers_api():
    try:
        schedule = (
            save_central_alert_schedule(request.get_json(silent=True) or {})
            if request.method == "POST" else load_central_alert_schedule()
        )
        return jsonify(
            ok=True,
            schedule=schedule,
            cause=(
                "The hourly central-alert freshness check can directly start stale OPS and "
                "Windchill Monitoring collectors. It is separate from the daily digest."
            ),
            affected={
                "ops": ["Support", "PROD failures", "Incidents", "Azure", "PTC"],
                "wm": ["Transactions", "WVS", "Worker statistics", "Cadadmin", "ESI", "ONR"],
            },
        )
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400


@notification_controls_bp.route("/api/notification-controls/alert-master", methods=["GET", "POST"])
def alert_master_api():
    try:
        settings = save_alert_master(request.get_json(silent=True) or {}) if request.method == "POST" else load_alert_master()
        return jsonify(ok=True, settings=settings)
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400


@notification_controls_bp.route("/api/notification-controls/automation-health-email", methods=["GET", "POST"])
def automation_health_email_api():
    from common.automation_health import load_email_settings, save_email_settings
    try:
        settings = (
            save_email_settings(request.get_json(silent=True) or {})
            if request.method == "POST" else load_email_settings()
        )
        return jsonify(ok=True, settings=settings)
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400


@notification_controls_bp.route("/api/notification-controls/automation-health-email/send", methods=["POST"])
def send_automation_health_email_now():
    from common.automation_health import send_due_summary
    result = send_due_summary(force=True)
    if not result.get("success"):
        return jsonify(ok=False, error=result.get("error") or "Automation health summary failed."), 500
    return jsonify(ok=True, message=f"Combined summary submitted with {result.get('run_count', 0)} automation run(s).", result=result)


@notification_controls_bp.route("/api/notification-controls/critical-rules", methods=["GET", "POST"])
def critical_rules_api():
    from notification_controls.alert_runner import load_rules, save_rules
    try:
        rules = save_rules((request.get_json(silent=True) or {}).get("rules")) if request.method == "POST" else load_rules()
        return jsonify(ok=True, rules=rules)
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400


@notification_controls_bp.route("/api/notification-controls/active-alerts")
def active_alerts_api():
    from notification_controls.alert_runner import active_alerts
    tracker = request.args.get("tracker") or None
    if tracker not in {None, "command_center", "operations", "windchill"}:
        return jsonify(ok=False, error="Unknown tracker."), 400
    return jsonify(ok=True, alerts=active_alerts(tracker))


@notification_controls_bp.route("/api/notification-controls/deliveries")
def deliveries_api():
    """Show the recent Outlook submission pipeline and actionable failures."""
    from notification_controls.delivery_monitor import list_deliveries
    status_filter = (request.args.get("status") or "").strip().lower() or None
    if status_filter not in {None, "queued", "sending", "submitted", "failed"}:
        return jsonify(ok=False, error="Unknown delivery status."), 400
    try:
        limit = int(request.args.get("limit", 200))
    except ValueError:
        return jsonify(ok=False, error="Limit must be a number."), 400
    return jsonify(ok=True, **list_deliveries(limit=limit, status=status_filter))


@notification_controls_bp.route("/api/notification-controls/central-alerts/<tracker>/trigger", methods=["POST"])
def trigger_central_alerts(tracker):
    if tracker not in {"command_center", "operations", "windchill"}:
        return jsonify(ok=False, error="Unknown tracker."), 404
    rule = str((request.get_json(silent=True) or {}).get("rule") or "").strip() or None
    from notification_controls.alert_runner import TRACKER_RULES
    if rule not in TRACKER_RULES[tracker]:
        return jsonify(ok=False, error="Choose a valid alert rule for this tracker."), 400
    notification_type = (
        "windchill_alert" if tracker == "windchill"
        else "failure_alert" if tracker == "operations"
        else "command_alert"
    )
    if not recipients_for(notification_type):
        return jsonify(
            ok=False,
            error=(
                "No members are enabled for this alert. Enable at least one "
                "recipient under Email IDs & Manual Send."
            ),
        ), 409
    job_id = f"central-{tracker}-{time.time_ns():x}"
    _set_job(job_id, {"status": "running", "phase": "refresh", "message": "Refreshing tracker data before evaluating alerts..."})
    def worker():
        from notification_controls.alert_runner import RULE_SOURCES, refresh_and_run_alerts
        try:
            result = refresh_and_run_alerts(
                tracker, send=True, force_refresh=False, only_rule=rule,
                force_current=True,
            )
            if not result.get("success"):
                raise RuntimeError(result.get("message") or "Alert refresh failed.")
            reused_sources = {
                key for values in result.get("refresh", {}).get("reused", {}).values()
                for key in values
            }
            expected_sources = {
                key for values in RULE_SOURCES.get(rule, {}).values() for key in values
            }
            action = "reused" if expected_sources and expected_sources <= reused_sources else "refreshed"
            tracker_result = result.get("results", {}).get(tracker, {})
            if tracker_result.get("master_paused"):
                outcome = tracker_result.get("message") or "All alert emails are paused by the admin master switch."
            elif tracker_result.get("sent"):
                outcome = "Alert condition met; email submitted to the enabled recipient(s)."
            elif tracker_result.get("events"):
                outcome = tracker_result.get("message") or "Alert condition met, but the email was not sent."
            else:
                outcome = "No new alert condition was found, so no email was sent."
            _set_job(job_id, {
                "status": "complete", "phase": "complete",
                "message": (
                    f"{rule.replace('_', ' ').title()} evaluated; source data {action}. "
                    f"{outcome}"
                ),
            })
        except Exception as exc:
            _set_job(job_id, {"status": "failed", "phase": "failed", "message": str(exc)})
    threading.Thread(target=worker, daemon=True, name=f"central-alert-manual-{tracker}").start()
    return jsonify(ok=True, job_id=job_id), 202


@notification_controls_bp.route("/api/notification-controls/central-alerts/<tracker>/preview", methods=["POST"])
def preview_central_alerts(tracker):
    if tracker not in {"command_center", "operations", "windchill"}:
        return jsonify(ok=False, error="Unknown tracker."), 404
    from notification_controls.alert_runner import active_alerts, ALERT_FRESHNESS_MINUTES
    rows = active_alerts(tracker)
    body = "".join(f"<li><strong>{html.escape(str(row.get('title', 'Alert')))}</strong> — actual {html.escape(str(row.get('actual')))}, threshold {html.escape(str(row.get('threshold')))}</li>" for row in rows)
    return f"<html><body style='font:13px Segoe UI,Arial;padding:20px'><h2>{tracker.replace('_', ' ').title()} Alert Preview</h2><p>Hourly freshness gap: {ALERT_FRESHNESS_MINUTES} minutes. Manual Run Now forces a refresh before email.</p><ul>{body or '<li>No active alerts.</li>'}</ul></body></html>", 200, {"Content-Type": "text/html; charset=utf-8"}


@notification_controls_bp.route("/api/notification-controls/trigger/<kind>", methods=["POST"])
def trigger(kind):
    if kind not in NOTIFICATIONS:
        return jsonify(ok=False, error="Unknown notification type."), 404
    digest_period = None
    if kind == "command_daily_digest":
        now = datetime.now().astimezone()
        digest_period = "morning" if now.hour < 12 else "evening"
    if not recipients_for(kind, digest_period=digest_period):
        return jsonify(ok=False, error="No members are enabled for this notification."), 409
    job_id = f"{time.time_ns():x}"
    label = _JOB_LABELS.get(kind, NOTIFICATIONS.get(kind, kind.replace("_", " ").title()))
    _set_job(job_id, {"status": "running", "phase": "queued", "message": f"Starting {label} automation..."})
    threading.Thread(target=_worker, args=(job_id, kind), daemon=True).start()
    return jsonify(ok=True, job_id=job_id), 202


@notification_controls_bp.route("/api/notification-controls/preview/command_daily_digest", methods=["POST"])
def preview_command_daily_digest():
    from command_center.daily_digest.report import IST, build_digest, collect_digest_data
    from command_center.daily_digest.run_digest import inline_digest_assets
    try:
        now = datetime.now(IST)
        settings = load_settings()["alerts"]["command_daily_digest"]
        period = "morning" if now.hour < 12 else "afternoon"
        included = _digest_sections_for_period(settings, period)
        data = collect_digest_data(period, now=now)
        data["_included_sections"] = included
        digest = build_digest(
            data,
            show_outlook_switch=settings.get("show_outlook_switch_animation", True),
        )
        return inline_digest_assets(digest["html"]), 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}
    except Exception as exc:
        return jsonify(ok=False, error=f"Preview generation failed: {exc}"), 500


@notification_controls_bp.route("/api/notification-controls/preview/command_summary", methods=["POST"])
def preview_command_summary():
    from command_center.monthly_report import build_monthly_report, collect_monthly_data, write_monthly_charts
    try:
        settings = load_settings()["alerts"]["command_summary"]
        included = [key for key, enabled in (settings.get("sections") or {}).items() if enabled]
        chart_types = settings.get("chart_types") or {}
        data = collect_monthly_data(date_range=settings.get("date_range"))
        report = build_monthly_report(data, included_charts=included, chart_types=chart_types)
        preview_dir = ROOT / "outputs" / "command_center" / "monthly_report" / "preview"
        html = report["html"]
        for path, content_id in write_monthly_charts(
            data, preview_dir, included_charts=included, chart_types=chart_types
        ):
            encoded = base64.b64encode(path.read_bytes()).decode("ascii")
            html = html.replace(f"cid:{content_id}", f"data:image/png;base64,{encoded}")
        return html, 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}
    except Exception as exc:
        return jsonify(ok=False, error=f"Preview generation failed: {exc}"), 500


@notification_controls_bp.route("/api/notification-controls/status/<job_id>")
def status(job_id):
    job = _get_job(job_id)
    return jsonify(ok=True, **job) if job else (jsonify(ok=False, error="Job not found."), 404)
