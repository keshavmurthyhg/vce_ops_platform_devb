"""Durable automation health telemetry and admin-only email reports."""
from __future__ import annotations

import html
import json
import os
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from common.config import ENV

ROOT = Path(__file__).resolve().parents[1]
RUN_DIR = ROOT / "data" / "automation_health"
ADMIN_EMAIL = os.environ.get("OPS_ADMIN_EMAIL", "keshavamurthy.hg@consultant.volvo.com")
SETTINGS_PATH = ROOT / "data" / "preferences" / "automation_health_email.json"
STATE_PATH = ROOT / "data" / "preferences" / "automation_health_email_state.json"
DEFAULT_EMAIL_SETTINGS = {
    "enabled": True,
    "failures_only": True,
    "interval_hours": 6,
    "combine_runs": True,
    "include_disabled": True,
    "recipient": ADMIN_EMAIL,
}
_email_lock = threading.Lock()


def _now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _write(record):
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    target = RUN_DIR / f"{record['id']}.json"
    temporary = target.with_suffix(f".{os.getpid()}.{time.time_ns()}.tmp")
    temporary.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary.replace(target)
    return dict(record)


def start_run(name, *, schedule=None, trigger="scheduled", details=None):
    run_id = f"run-{time.time_ns():x}-{uuid.uuid4().hex[:8]}"
    return _write({
        "id": run_id, "name": str(name), "environment": str(ENV).upper(),
        "trigger": trigger, "schedule": schedule, "status": "running",
        "started_at": _now(), "ended_at": None, "failure_reason": None,
        "next_action": "Wait for the automation to finish.", "details": details or {},
    })


def finish_run(run, *, success, message="", next_action=None, email_expected=None,
               alert_immediately=False):
    record = dict(run)
    record.update(
        status="success" if success else "failed", ended_at=_now(),
        failure_reason=None if success else (str(message) or "Automation returned an unsuccessful result."),
        next_action=next_action or (
            "No action required; verify the next scheduled occurrence."
            if success else "Review the failure reason, restore the dependency, and retry the automation."
        ),
    )
    if message:
        record.setdefault("details", {})["result"] = str(message)
    if email_expected is not None:
        record.setdefault("details", {})["email_expected"] = bool(email_expected)
    saved = _write(record)
    if str(ENV or "").upper() == "PROD":
        if not success and alert_immediately:
            threading.Thread(
                target=send_admin_report, args=(saved,), daemon=True,
                name="automation-health-immediate-failure",
            ).start()
        threading.Thread(target=send_due_summary, daemon=True,
                         name="automation-health-email").start()
    return saved


def record_not_started(name, reason, *, schedule=None, next_action=None, key=None):
    """Persist an expected run that did not start, de-duplicated by schedule key."""
    stable = str(key or f"{name}-{datetime.now().astimezone():%Y-%m-%d}")
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in stable)
    target = RUN_DIR / f"not-started-{safe}.json"
    if target.exists():
        return None
    record = {
        "id": f"not-started-{safe}", "name": str(name), "environment": str(ENV).upper(),
        "trigger": "scheduled", "schedule": schedule, "status": "not_started",
        "started_at": None, "ended_at": _now(), "failure_reason": str(reason),
        "next_action": next_action or "Enable the automation or correct its schedule, then run the missed occurrence.",
        "details": {},
    }
    saved = _write(record)
    if str(ENV or "").upper() == "PROD":
        threading.Thread(target=send_due_summary, daemon=True,
                         name="automation-health-email").start()
    return saved


def _load_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return default if default is not None else {}


def disabled_automations():
    """Return switches that intentionally prevent unattended work."""
    disabled = []
    dcn = _load_json(ROOT / "data/preferences/dcn_preferences.json", {})
    automation = dcn.get("automation") or {}
    if automation and not automation.get("master_enabled", True):
        disabled.append(("DCN Analytics", "master_enabled = false", "Enable DCN master automation."))
    for key, job in (automation.get("jobs") or {}).items():
        if "enabled" in job and not job.get("enabled"):
            disabled.append((f"DCN {key.replace('_', ' ').title()}", "enabled = false", f"Enable the DCN {key} job and run the missed occurrence."))

    notifications = _load_json(ROOT / "data/notification_settings.json", {})
    for key, alert in (notifications.get("alerts") or {}).items():
        if "enabled" in alert and not alert.get("enabled"):
            disabled.append((f"Notification {key}", "enabled = false", "Enable this notification if it is expected to run."))
        schedule = alert.get("schedule") or {}
        for slot in ("morning", "evening"):
            if slot in schedule and not (schedule.get(slot) or {}).get("enabled", True):
                disabled.append((f"Notification {key} ({slot})", "schedule slot disabled", "Enable this schedule slot if delivery is required."))

    for module, label in (("ops", "Operations Center"), ("wm", "Windchill Monitoring")):
        prefs = _load_json(ROOT / f"data/preferences/{module}_preferences.json", {})
        automation = prefs.get("automation") or {}
        if automation and not automation.get("master_enabled", True):
            disabled.append((label, "master_enabled = false", f"Enable {label} master automation."))
        for key, tracker in (automation.get("trackers") or {}).items():
            if not tracker.get("enabled", True):
                disabled.append((f"{label}: {key}", "tracker disabled", "Enable the tracker if scheduled collection is expected."))
    return disabled


def _email_rows(run):
    from notification_controls.delivery_monitor import list_deliveries
    started = run.get("started_at") or ""
    related_job_id = (run.get("details") or {}).get("job_id")
    rows = []
    for item in list_deliveries(limit=1000)["records"]:
        if item.get("source") == "automation_health":
            continue
        if related_job_id:
            if item.get("job_id") != related_job_id:
                continue
        elif started and item.get("created_at", "") < started:
            continue
        rows.append(item)
    return rows


def build_admin_report(run):
    esc = lambda value: html.escape(str(value or "-"))
    mail = _email_rows(run)
    submitted = [item for item in mail if item.get("status") == "submitted"]
    failed = [item for item in mail if item.get("status") == "failed"]
    pending = [item for item in mail if item.get("status") in {"queued", "sending"}]
    expected = (run.get("details") or {}).get("email_expected")
    if expected is True and not mail:
        mail_summary = "Not sent: the automation expected an email but created no delivery record. Data may have been insufficient or execution stopped before the email stage."
    elif mail:
        mail_summary = f"{len(submitted)} submitted to Outlook, {len(failed)} failed, {len(pending)} still pending. Outlook submission does not prove mailbox delivery."
    else:
        mail_summary = "No email was expected or generated by this automation run."
    failure_rows = "".join(
        f"<tr><td>{esc(x.get('subject'))}</td><td>{esc(x.get('stage'))}</td><td>{esc(x.get('failure_cause') or x.get('error'))}</td><td>{esc(x.get('recommended_fix'))}</td></tr>"
        for x in failed
    ) or "<tr><td colspan='4'>No email submission failures recorded.</td></tr>"
    disabled_rows = "".join(
        f"<tr><td>{esc(name)}</td><td>{esc(reason)}</td><td>{esc(action)}</td></tr>"
        for name, reason, action in disabled_automations()
    ) or "<tr><td colspan='3'>No disabled automation switches detected.</td></tr>"
    return f"""<html><body style='font-family:Segoe UI,Arial;color:#263238'>
<h2>[{esc(str(ENV).upper())}] Ops Platform automation health</h2>
<table cellpadding='6' cellspacing='0' border='1' style='border-collapse:collapse'>
<tr><th>Automation</th><th>Start</th><th>End</th><th>Status</th><th>Failure reason</th><th>Next action</th></tr>
<tr><td>{esc(run.get('name'))}</td><td>{esc(run.get('started_at'))}</td><td>{esc(run.get('ended_at'))}</td><td>{esc(run.get('status'))}</td><td>{esc(run.get('failure_reason'))}</td><td>{esc(run.get('next_action'))}</td></tr></table>
<h3>Email outcome</h3><p>{esc(mail_summary)}</p>
<table cellpadding='6' cellspacing='0' border='1' style='border-collapse:collapse'><tr><th>Email</th><th>Failure stage</th><th>Reason</th><th>Next action</th></tr>{failure_rows}</table>
<h3>Disabled / intentionally not started</h3>
<table cellpadding='6' cellspacing='0' border='1' style='border-collapse:collapse'><tr><th>Automation</th><th>Reason</th><th>Next action</th></tr>{disabled_rows}</table>
<p style='color:#607d8b'>Admin-only operational message. Recipient: {esc(ADMIN_EMAIL)}.</p></body></html>"""


def send_admin_report(run):
    """Submit the health report to the single admin address via Outlook."""
    from command_center.daily_digest.run_digest import send_outlook
    subject = f"[{str(ENV).upper()}] [OPS Health] {run.get('name')} - {run.get('status')}"
    return send_outlook(subject, build_admin_report(run), ADMIN_EMAIL,
                        notification_type="automation_health", job_id=run.get("id"),
                        source="automation_health")


def validate_email_settings(payload):
    if not isinstance(payload, dict):
        raise ValueError("Automation health email settings must be an object.")
    result = dict(DEFAULT_EMAIL_SETTINGS)
    for key in ("enabled", "failures_only", "combine_runs", "include_disabled"):
        value = payload.get(key, result[key])
        if type(value) is not bool:
            raise ValueError(f"{key.replace('_', ' ').title()} must be true or false.")
        result[key] = value
    try:
        result["interval_hours"] = int(payload.get("interval_hours", result["interval_hours"]))
    except (TypeError, ValueError):
        raise ValueError("Summary interval must be a whole number of hours.")
    if not 1 <= result["interval_hours"] <= 168:
        raise ValueError("Summary interval must be between 1 and 168 hours.")
    recipient = str(payload.get("recipient", result["recipient"])).strip()
    if "@" not in recipient or any(separator in recipient for separator in (",", ";", " ")):
        raise ValueError("Enter one valid automation-health recipient.")
    result["recipient"] = recipient
    return result


def load_email_settings():
    try:
        return validate_email_settings(_load_json(SETTINGS_PATH, {}))
    except ValueError:
        return dict(DEFAULT_EMAIL_SETTINGS)


def save_email_settings(payload):
    settings = validate_email_settings(payload)
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = SETTINGS_PATH.with_suffix(f".{time.time_ns():x}.tmp")
    temporary.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    temporary.replace(SETTINGS_PATH)
    return settings


def _parse_time(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed
    except (TypeError, ValueError):
        return None


def _summary_runs(since, now):
    records = []
    try:
        paths = list(RUN_DIR.glob("*.json"))
    except OSError:
        return records
    for path in paths:
        row = _load_json(path, None)
        ended = _parse_time((row or {}).get("ended_at"))
        if row and ended and since < ended <= now:
            records.append(row)
    return sorted(records, key=lambda row: row.get("ended_at") or "")


def build_admin_summary(runs, *, settings=None, window_start=None, window_end=None):
    settings = settings or load_email_settings()
    esc = lambda value: html.escape(str(value or "-"))
    failures = [row for row in runs if row.get("status") in {"failed", "not_started"}]
    successes = [row for row in runs if row.get("status") == "success"]
    rows = "".join(
        "<tr>" + "".join(f"<td>{esc(value)}</td>" for value in (
            row.get("name"), row.get("started_at"), row.get("ended_at"),
            row.get("status"), row.get("failure_reason"), row.get("next_action"),
        )) + "</tr>" for row in runs
    ) or "<tr><td colspan='6'>No completed automations in this window.</td></tr>"
    disabled = ""
    if settings.get("include_disabled"):
        disabled_rows = "".join(
            f"<tr><td>{esc(name)}</td><td>{esc(reason)}</td><td>{esc(action)}</td></tr>"
            for name, reason, action in disabled_automations()
        ) or "<tr><td colspan='3'>No disabled automation switches detected.</td></tr>"
        disabled = f"<h3>Disabled / intentionally not started</h3><table cellpadding='6' cellspacing='0' border='1' style='border-collapse:collapse'><tr><th>Automation</th><th>Reason</th><th>Next action</th></tr>{disabled_rows}</table>"
    return f"""<html><body style='font-family:Segoe UI,Arial;color:#263238'>
<h2>[{esc(str(ENV).upper())}] Ops Platform automation health summary</h2>
<p>Window: {esc(window_start)} to {esc(window_end)}. {len(runs)} completed; {len(successes)} successful; {len(failures)} failed or not started.</p>
<table cellpadding='6' cellspacing='0' border='1' style='border-collapse:collapse'><tr><th>Automation</th><th>Start</th><th>End</th><th>Status</th><th>Failure reason</th><th>Next action</th></tr>{rows}</table>
{disabled}<p style='color:#607d8b'>Combined operational message. Recipient: {esc(settings['recipient'])}.</p></body></html>"""


def send_due_summary(*, now=None, force=False):
    """Send at most one combined health email per configured interval."""
    if str(ENV or "").upper() != "PROD" and not force:
        return {"success": True, "skipped": True, "reason": "non-production"}
    settings = load_email_settings()
    if not settings["enabled"] and not force:
        return {"success": True, "skipped": True, "reason": "disabled"}
    current = now or datetime.now(timezone.utc).astimezone()
    with _email_lock:
        state = _load_json(STATE_PATH, {})
        last_sent = _parse_time(state.get("last_sent_at"))
        if last_sent is None:
            last_sent = current - timedelta(hours=settings["interval_hours"])
        due_at = last_sent + timedelta(hours=settings["interval_hours"])
        if current < due_at and not force:
            return {"success": True, "skipped": True, "reason": "not-due", "due_at": due_at.isoformat()}
        runs = _summary_runs(last_sent, current)
        failures = [row for row in runs if row.get("status") in {"failed", "not_started"}]
        if settings["failures_only"] and not failures and not force:
            # Advance the window so successful runs are not reconsidered forever.
            STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
            STATE_PATH.write_text(json.dumps({"last_sent_at": current.isoformat(), "last_result": "no-failures"}, indent=2), encoding="utf-8")
            return {"success": True, "skipped": True, "reason": "no-failures", "run_count": len(runs)}
        from command_center.daily_digest.run_digest import send_outlook
        status = "FAILURE" if failures else "OK"
        subject = f"[{str(ENV).upper()}] [OPS Health] {status} - {len(runs)} automations / {settings['interval_hours']}h"
        result = send_outlook(
            subject, build_admin_summary(runs, settings=settings, window_start=last_sent.isoformat(), window_end=current.isoformat()),
            settings["recipient"], notification_type="automation_health", source="automation_health_summary",
        )
        if result.get("success"):
            STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
            STATE_PATH.write_text(json.dumps({"last_sent_at": current.isoformat(), "last_result": status.lower()}, indent=2), encoding="utf-8")
        return {**result, "run_count": len(runs), "failure_count": len(failures)}
