# =============================================================================
#  TEAMS CHANNEL NOTIFIER (via channel email, sent through Outlook COM)
#  common/utils/teams_notifier.py
#
#  Posts Command Center alerts/digests to the L2 Support Team channel by
#  emailing its channel address — Teams renders inbound mail as channel
#  posts. Sent via the local Outlook desktop client (win32com), the same
#  pattern operations_center/module/ops_support_email_collector.py already
#  uses to read the support mailbox — no SMTP password needed, since it
#  rides on Outlook's own signed-in session.
#
#  Two things were tried and ruled out first:
#   - Power Automate/Workflows webhook: blocked by the org's data policy.
#   - Direct SMTP (smtp.office365.com, EMAIL_PASSWORD): connection dropped
#     mid-handshake — outbound SMTP submission appears blocked on this
#     network regardless of credentials.
#
#  Formatting note: Teams strips <style> blocks when it converts inbound
#  email into a channel post, so anything relying on CSS classes (the
#  original chip-row divs, shared with email_notifier.py's SMTP alerts)
#  collapses into raw, duplicated-looking text — e.g. "1334Open Incidents"
#  right below a bullet list already saying the same thing. Every element
#  built here uses fully inline styles instead, and a plain HTML <table>
#  for the KPI grid (the one layout method every mail/webmail renderer,
#  including Teams', handles consistently).
# =============================================================================

import json
import os
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path

import pythoncom
import win32com.client

from command_center.module.workload_service import get_team_board
from common.config import get_team_emails
from common.utils.email_notifier import _STYLE
from operations_center.module.ops_center_data_loader import load_integration_failures
from notification_controls.settings import alert_settings

from common.logger import setup_logger

log = setup_logger("command_center")

# ── Config ────────────────────────────────────────────────────────────────────
# L2 Support Team - VCE Windchill AMS Team channel email
TEAMS_CHANNEL_EMAIL = "5690b4df.groups.volvo.com@emea.teams.ms"

# PAUSED (see CHANGES_command_center_notifications.md §11): Teams-channel
# posting is on hold in favor of emailing individuals directly while that's
# proven more reliable. Every send in this module defaults here instead of
# TEAMS_CHANNEL_EMAIL — flip this back to TEAMS_CHANNEL_EMAIL (and restore
# the `cc=get_team_emails()` calls this file used before) to resume Teams
# posting later. get_team_emails() (imported above) is untouched and ready
# for that.
DEFAULT_RECIPIENT = "keshavamurthy.hg@consultant.volvo.com"

# ── Alert thresholds (Command Center summary fields) ────────────────────────
# open_incidents/critical_incidents/azure_bugs/ptc_cases are already
# team-scoped where it comes from — the underlying loaders
# (ops_center_incident_loader.py, ops_center_azure_loader.py,
# ops_center_ptc_loader.py) filter by get_tracker_users() (the team roster)
# before this summary ever sees the data, same as the KPI tiles. Then the
# usual On Hold / not-closed / Information Received status filter narrows
# it further (see ops_center_service.py's _default_incident/_default_azure/
# _default_ptc). integration_failures stays org-wide on purpose — the raw
# PROD-failure data has no per-person "Assigned To" concept to filter by.
# support_emails is NOT a count threshold here — see
# build_support_email_alert_message() below, which itemizes stale
# Action-Required emails instead of alerting on a raw count.
THRESHOLDS = {
    "critical_incidents":   3,
    "open_incidents":       15,
    "azure_bugs":           5,
    "ptc_cases":            3,
    # integration_failures intentionally NOT alerted here — PROD failures
    # get their own dedicated, itemized, once-per-object-per-day alert
    # (see build_prod_failure_alert_message/maybe_send_prod_failure_alert
    # below); non-PROD failures aren't alerted on at all.
}

# Support Mail rows older than this (Team Board's Active/Blocked columns —
# see build_support_email_alert_message()) still tagged "Action Required"
# or "Awaiting ..." are what actually matters, not a raw daily count.
SUPPORT_EMAIL_MIN_AGE_DAYS = 1

_LABELS = {
    "critical_incidents":   "Critical Incidents",
    "open_incidents":       "Open Incidents",
    "azure_bugs":           "Azure Bugs",
    "user_stories":         "User Stories",
    "support_emails":       "Support Emails",
    "integration_failures": "Integration Failures",
    "ptc_cases":             "PTC Cases",
}

# ── Windchill Monitoring thresholds — separate data source/shape from the
# Command Center summary above, so a separate dict + dedupe state. Worker
# nodes and WVS queue jobs aren't "owned" by a team member the way SNOW/
# Azure/PTC items are, so there's no team-scoping question here — every
# node/job is everyone's concern.
#
# cadadmin_checked_out and the WVS "stuck job" rule are NOT immediate
# thresholds — both require the breach to hold across 3 consecutive
# wm_scheduler.py automation runs before alerting (see
# common/utils/wm_streak_tracker.py, which is the only thing allowed to
# advance that streak). ready_jobs stays immediate — a queue backlog that
# large is worth flagging the moment it's seen.
WM_THRESHOLDS = {
    "cadadmin_checked_out": 50,
    "ready_jobs":           300,
    "worker_fail_pct":      50.0,  # per-worker — a genuinely failing node, not routine noise
}

WM_STREAK_TRIGGERS = 3

# ── Alert de-dupe state (avoid re-posting the same breach on every refresh) ─
_STATE_FILE = Path("data/preferences/command_center_teams_state.json")
_WM_STATE_FILE = Path("data/preferences/command_center_teams_wm_state.json")
_SUPPORT_STATE_FILE = Path("data/preferences/command_center_teams_support_state.json")
_PROD_FAILURE_STATE_FILE = Path("data/preferences/command_center_prod_failure_state.json")
_ALERT_COOLDOWN_MINUTES = 60
_PROD_FAILURE_STATE_RETENTION_DAYS = 30


def _load_state(state_file=_STATE_FILE):
    try:
        return json.loads(state_file.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(state, state_file=_STATE_FILE):
    try:
        state_file.parent.mkdir(parents=True, exist_ok=True)
        state_file.write_text(json.dumps(state), encoding="utf-8")
    except Exception as exc:
        log.warning(f"Could not persist Teams alert state ({state_file}): {exc}")


# ─────────────────────────────────────────────────────────────────────────────
#  Inline-styled KPI grid — see the formatting note up top for why this
#  isn't CSS-class-based.
# ─────────────────────────────────────────────────────────────────────────────

def _kpi_cell(label, value, value_color):
    return (
        '<td style="padding:6px;">'
        '<table role="presentation" cellpadding="0" cellspacing="0" '
        'style="border:1px solid #e5e7eb;border-radius:6px;background:#ffffff;width:150px;">'
        '<tr><td style="padding:10px 12px;text-align:center;">'
        f'<div style="font-size:22px;font-weight:800;color:{value_color};line-height:1.2;">{value}</div>'
        f'<div style="font-size:10px;font-weight:700;text-transform:uppercase;'
        f'letter-spacing:.05em;color:#6b7280;margin-top:2px;">{label}</div>'
        '</td></tr></table></td>'
    )


def _kpi_table(pairs, value_color="#1e3a5f", per_row=3):
    """pairs: list of (label, value). Wraps into rows of `per_row` cells so
    it stays readable in Teams' narrow message pane instead of one wide row
    that gets clipped."""
    rows = []
    for i in range(0, len(pairs), per_row):
        chunk = pairs[i:i + per_row]
        cells = "".join(_kpi_cell(label, value, value_color) for label, value in chunk)
        rows.append(f"<tr>{cells}</tr>")
    return f'<table role="presentation" cellpadding="0" cellspacing="0">{"".join(rows)}</table>'


# ─────────────────────────────────────────────────────────────────────────────
#  Message builders
# ─────────────────────────────────────────────────────────────────────────────

def build_command_center_message(summary: dict) -> dict:
    """
    Compares the Command Center summary counts against THRESHOLDS and builds
    an email-to-channel payload. Returns {"should_send", "subject", "html", "alerts"}.
    """
    now = datetime.now().strftime("%d %b %Y %H:%M")

    config = alert_settings("command_alert") or {}
    if not config.get("enabled", True):
        return {"should_send": False, "subject": "", "html": "", "alerts": []}
    thresholds = {key: rule["value"] for key, rule in config.get("criteria", {}).items()} or THRESHOLDS
    breaches = []
    for key, limit in thresholds.items():
        value = summary.get(key, 0) or 0
        if value >= limit:
            breaches.append((key, value, limit))

    alerts = [f"{_LABELS.get(k, k)}: {v} (threshold {l})" for k, v, l in breaches]
    pairs = [(_LABELS.get(k, k), v) for k, v, l in breaches]
    table_html = _kpi_table(pairs, value_color="#dc2626")

    html = f"""<div style="font-family:Segoe UI,Arial,sans-serif;color:#1f2937;">
<h2 style="margin:0 0 4px;font-size:16px;">⚠ Command Center — Critical Alert</h2>
<p style="margin:0 0 14px;font-size:12px;color:#6b7280;">Generated: {now} &middot; auto-triggered by threshold breach</p>
{table_html}
</div>"""

    return {
        "should_send": bool(breaches),
        "subject": f"[Command Center] Critical thresholds breached — {now}",
        "html": html,
        "alerts": alerts,
    }


def build_command_center_digest(summary: dict) -> dict:
    """Plain snapshot of current counts, regardless of thresholds."""
    now = datetime.now().strftime("%d %b %Y %H:%M")

    fields = ["open_incidents", "critical_incidents", "azure_bugs",
              "user_stories", "support_emails", "integration_failures"]
    if "ptc_cases" in summary:
        fields.append("ptc_cases")

    pairs = [(_LABELS.get(k, k), summary.get(k, 0)) for k in fields]
    table_html = _kpi_table(pairs, value_color="#1e3a5f")

    html = f"""<div style="font-family:Segoe UI,Arial,sans-serif;color:#1f2937;">
<h2 style="margin:0 0 4px;font-size:16px;">📊 Command Center — Summary</h2>
<p style="margin:0 0 14px;font-size:12px;color:#6b7280;">Generated: {now}</p>
{table_html}
</div>"""

    return {"subject": f"[Command Center] Summary — {now}", "html": html}


def build_wm_alert_message(wm_kpis: dict) -> dict:
    """
    Compares Windchill Monitoring's cadadmin-checked-out / ready-jobs counts,
    stuck-WVS-job streaks, and each worker node's failed_pct against
    WM_THRESHOLDS. Returns {"should_send", "subject", "html", "alerts"} —
    same shape as build_command_center_message so maybe_send_wm_alert can
    reuse the same dedupe pattern.
    """
    config = alert_settings("windchill_alert") or {}
    if not config.get("enabled", True):
        return {"should_send": False, "subject": "", "html": "", "alerts": []}
    configured = {key: rule["value"] for key, rule in config.get("criteria", {}).items()}
    thresholds = {**WM_THRESHOLDS, **{key: value for key, value in configured.items() if key in WM_THRESHOLDS}}
    streak_trigger = configured.get("streak_runs", WM_STREAK_TRIGGERS)
    now = datetime.now().strftime("%d %b %Y %H:%M")

    alerts = []
    pairs = []

    cadadmin = wm_kpis.get("cadadmin_checked_out", 0) or 0
    cadadmin_streak = wm_kpis.get("cadadmin_streak", 0) or 0
    if cadadmin > thresholds["cadadmin_checked_out"] and cadadmin_streak >= streak_trigger:
        alerts.append(
            f"Cadadmin Checked Out: {cadadmin} (threshold {thresholds['cadadmin_checked_out']}, "
            f"sustained {cadadmin_streak} consecutive automation runs)"
        )
        pairs.append(("Cadadmin Checked Out", cadadmin))

    ready = wm_kpis.get("ready_jobs", 0) or 0
    if ready > thresholds["ready_jobs"]:
        alerts.append(f"Ready WVS Jobs: {ready} (threshold {thresholds['ready_jobs']})")
        pairs.append(("Ready WVS Jobs", ready))

    stuck_jobs = wm_kpis.get("stuck_wvs_jobs", []) or []
    if stuck_jobs:
        alerts.append(
            f"WVS jobs stuck Executing across {streak_trigger}+ consecutive automation runs: "
            + ", ".join(f"{j.get('name') or j.get('job')} (queue {j.get('queue')})" for j in stuck_jobs)
        )
        pairs.append(("Stuck WVS Jobs", len(stuck_jobs)))

    high_fail_workers = []
    for w in wm_kpis.get("worker_stats", []):
        try:
            pct = float(str(w.get("failed_pct", "0")).replace("%", "").strip())
        except (TypeError, ValueError):
            continue
        if pct >= thresholds["worker_fail_pct"]:
            high_fail_workers.append({
                "name": w.get("name", "?"),
                "pct": pct,
                "total": w.get("total", "?"),
                "failed": w.get("failed", "?"),
                "success": w.get("success", "?"),
            })

    if high_fail_workers:
        names = ", ".join(f"{w['name']} ({w['pct']:.1f}%)" for w in high_fail_workers)
        alerts.append(f"High-failure worker nodes (≥{thresholds['worker_fail_pct']:.0f}%): {names}")
        pairs.append(("High-Fail Workers", len(high_fail_workers)))

    table_html = _kpi_table(pairs, value_color="#dc2626") if pairs else ""
    worker_list_html = ""
    if high_fail_workers:
        rows = "".join(
            f'<tr><td style="padding:6px 10px;border-bottom:1px solid #f3f4f6;">{w["name"]}</td>'
            f'<td style="padding:6px 10px;border-bottom:1px solid #f3f4f6;color:#dc2626;font-weight:700;">{w["pct"]:.1f}%</td>'
            f'<td style="padding:6px 10px;border-bottom:1px solid #f3f4f6;">{w["failed"]} / {w["total"]}</td>'
            f'<td style="padding:6px 10px;border-bottom:1px solid #f3f4f6;">{w["success"]}</td></tr>'
            for w in high_fail_workers
        )
        worker_list_html = f"""
<table role="presentation" cellpadding="0" cellspacing="0" style="margin-top:12px;font-size:12px;border-collapse:collapse;width:100%;">
<tr>
  <th style="text-align:left;padding:6px 10px;border-bottom:2px solid #e5e7eb;color:#6b7280;">Worker Node</th>
  <th style="text-align:left;padding:6px 10px;border-bottom:2px solid #e5e7eb;color:#6b7280;">Fail %</th>
  <th style="text-align:left;padding:6px 10px;border-bottom:2px solid #e5e7eb;color:#6b7280;">Failed / Total</th>
  <th style="text-align:left;padding:6px 10px;border-bottom:2px solid #e5e7eb;color:#6b7280;">Success</th>
</tr>
{rows}
</table>"""

    stuck_jobs_html = ""
    if stuck_jobs:
        rows = "".join(
            f'<tr><td style="padding:6px 10px;border-bottom:1px solid #f3f4f6;">{j.get("queue","")}</td>'
            f'<td style="padding:6px 10px;border-bottom:1px solid #f3f4f6;">{j.get("job","")}</td>'
            f'<td style="padding:6px 10px;border-bottom:1px solid #f3f4f6;">{j.get("name","")}</td>'
            f'<td style="padding:6px 10px;border-bottom:1px solid #f3f4f6;">{j.get("version","")}</td>'
            f'<td style="padding:6px 10px;border-bottom:1px solid #f3f4f6;color:#dc2626;font-weight:700;">{j.get("streak",0)}</td></tr>'
            for j in stuck_jobs
        )
        stuck_jobs_html = f"""
<table role="presentation" cellpadding="0" cellspacing="0" style="margin-top:12px;font-size:12px;border-collapse:collapse;width:100%;">
<tr>
  <th style="text-align:left;padding:6px 10px;border-bottom:2px solid #e5e7eb;color:#6b7280;">Queue</th>
  <th style="text-align:left;padding:6px 10px;border-bottom:2px solid #e5e7eb;color:#6b7280;">Job</th>
  <th style="text-align:left;padding:6px 10px;border-bottom:2px solid #e5e7eb;color:#6b7280;">Name</th>
  <th style="text-align:left;padding:6px 10px;border-bottom:2px solid #e5e7eb;color:#6b7280;">Version</th>
  <th style="text-align:left;padding:6px 10px;border-bottom:2px solid #e5e7eb;color:#6b7280;">Consecutive Runs Stuck</th>
</tr>
{rows}
</table>"""

    html = f"""<div style="font-family:Segoe UI,Arial,sans-serif;color:#1f2937;">
<h2 style="margin:0 0 4px;font-size:16px;">⚠ Windchill Monitoring — Critical Alert</h2>
<p style="margin:0 0 14px;font-size:12px;color:#6b7280;">Generated: {now} &middot; auto-triggered by threshold breach</p>
{table_html}
{stuck_jobs_html}
{worker_list_html}
</div>"""

    return {
        "should_send": bool(alerts),
        "subject": f"[Windchill Monitoring] Critical thresholds breached — {now}",
        "html": html,
        "alerts": alerts,
    }


def maybe_send_wm_alert(wm_kpis: dict) -> dict:
    """Same threshold-triggered + cooldown-deduped pattern as
    maybe_send_command_center_alert, against the Windchill Monitoring KPI
    strip instead of the Command Center summary."""
    built = build_wm_alert_message(wm_kpis)

    if not built["should_send"]:
        _save_state({}, _WM_STATE_FILE)
        return {"success": False, "message": "No WM thresholds breached."}

    state = _load_state(_WM_STATE_FILE)
    signature = "|".join(sorted(built["alerts"]))
    last_signature = state.get("signature")
    last_sent = state.get("sent_at")

    if last_signature == signature and last_sent:
        try:
            elapsed = (datetime.now() - datetime.fromisoformat(last_sent)).total_seconds() / 60
            cooldown = (alert_settings("windchill_alert") or {}).get("cooldown_minutes", _ALERT_COOLDOWN_MINUTES)
            if elapsed < cooldown:
                return {"success": False, "message": "WM alert already sent recently (cooldown)."}
        except Exception:
            pass

    result = send_teams_message(built["subject"], built["html"], notification_type="windchill_alert")
    if result["success"]:
        _save_state({"signature": signature, "sent_at": datetime.now().isoformat()}, _WM_STATE_FILE)
    return result


def build_support_email_alert_message() -> dict:
    """
    Itemized alert for "Action Required" (Active column) / "Awaiting ..."
    (Blocked column) support emails older than SUPPORT_EMAIL_MIN_AGE_DAYS —
    sourced from the Team Command Board (get_team_board(),
    command_center/module/workload_service.py), which already buckets
    Support Mail rows by those rules (workload_service._bucket /
    _support_mail_bucket) and computes age_days per item. Only Active and
    Blocked are checked — Resolved means genuinely done (Completed/Snow
    Resolved/Forwarded), and Backlog is the uncategorized-or-unmatched
    catch-all (e.g. "Bug Created", "Duplicate", no category at all), not
    "still needs a response" the way it used to be treated. This shows
    *which* emails are stale (subject, sender, category, received date,
    age), not just a raw count.
    """
    config = alert_settings("support_alert") or {}
    if not config.get("enabled", True):
        return {"should_send": False, "subject": "", "html": "", "alerts": []}
    min_age_days = config.get("criteria", {}).get("min_age_days", {}).get("value", SUPPORT_EMAIL_MIN_AGE_DAYS)
    now = datetime.now().strftime("%d %b %Y %H:%M")

    board = get_team_board()
    stale = [
        item for col in ("Active", "Blocked") for item in board.get(col, [])
        if item.get("source") == "Outlook"
        and item.get("age_days") is not None
        and item.get("age_days") > min_age_days
    ]
    stale.sort(key=lambda it: it.get("age_days") or 0, reverse=True)

    if not stale:
        return {"should_send": False, "subject": "", "html": "", "alerts": []}

    alerts = [
        f"{(it.get('title') or '(no subject)')[:60]} — {it['age_days']}d old (from {it.get('owner') or 'unknown'})"
        for it in stale
    ]

    rows = "".join(
        f'<tr><td style="padding:6px 10px;border-bottom:1px solid #f3f4f6;">{(it.get("title") or "(no subject)")[:70]}</td>'
        f'<td style="padding:6px 10px;border-bottom:1px solid #f3f4f6;">{it.get("owner") or "—"}</td>'
        f'<td style="padding:6px 10px;border-bottom:1px solid #f3f4f6;">{it.get("status") or "—"}</td>'
        f'<td style="padding:6px 10px;border-bottom:1px solid #f3f4f6;">{it.get("created") or "—"}</td>'
        f'<td style="padding:6px 10px;border-bottom:1px solid #f3f4f6;color:#dc2626;font-weight:700;">{it["age_days"]}d</td></tr>'
        for it in stale
    )
    table_html = f"""
<table role="presentation" cellpadding="0" cellspacing="0" style="font-size:12px;border-collapse:collapse;width:100%;">
<tr>
  <th style="text-align:left;padding:6px 10px;border-bottom:2px solid #e5e7eb;color:#6b7280;">Subject</th>
  <th style="text-align:left;padding:6px 10px;border-bottom:2px solid #e5e7eb;color:#6b7280;">From</th>
  <th style="text-align:left;padding:6px 10px;border-bottom:2px solid #e5e7eb;color:#6b7280;">Category</th>
  <th style="text-align:left;padding:6px 10px;border-bottom:2px solid #e5e7eb;color:#6b7280;">Received</th>
  <th style="text-align:left;padding:6px 10px;border-bottom:2px solid #e5e7eb;color:#6b7280;">Age</th>
</tr>
{rows}
</table>"""

    html = f"""<div style="font-family:Segoe UI,Arial,sans-serif;color:#1f2937;">
<h2 style="margin:0 0 4px;font-size:16px;">⚠ Support Emails — Action Required / Waiting For, Aging</h2>
<p style="margin:0 0 14px;font-size:12px;color:#6b7280;">Generated: {now} &middot; {len(stale)} email(s) older than {min_age_days} day(s), still needing a response</p>
{table_html}
</div>"""

    return {
        "should_send": True,
        "subject": f"[Command Center] {len(stale)} support email(s) awaiting response — {now}",
        "html": html,
        "alerts": alerts,
    }


def maybe_send_support_email_alert() -> dict:
    """Daily-deduped: fires at most once per calendar day, regardless of
    which items are stale that day (a 60-minute cooldown wasn't a real
    "every day" guarantee — this is meant to be called once from a daily
    scheduled script, see scripts/send_daily_ops_digest.py, plus optionally
    again on-demand from the board page load, which this dedupe makes
    harmless)."""
    built = build_support_email_alert_message()

    if not built["should_send"]:
        _save_state({}, _SUPPORT_STATE_FILE)
        return {"success": False, "message": "No stale support emails."}

    today = datetime.now().date().isoformat()
    state = _load_state(_SUPPORT_STATE_FILE)

    if state.get("date") == today:
        return {"success": False, "message": "Support email alert already sent today."}

    result = send_teams_message(built["subject"], built["html"], notification_type="support_alert")
    if result["success"]:
        _save_state({"date": today, "signature": "|".join(sorted(built["alerts"]))}, _SUPPORT_STATE_FILE)
    return result


def build_prod_failure_alert_message(failures: list) -> dict:
    """Full-detail alert for PROD-only integration failures — `failures`
    must already be filtered to the objects that haven't been alerted on
    yet today (see maybe_send_prod_failure_alert, which does that
    filtering); this just renders whatever it's handed."""
    now = datetime.now().strftime("%d %b %Y %H:%M")

    if not failures:
        return {"should_send": False, "subject": "", "html": "", "alerts": []}

    alerts = [
        f"{f.get('Object Number') or f.get('Object') or '(no object)'} — "
        f"{f.get('Integration', '')} ({f.get('Failure Time', '')})"
        for f in failures
    ]

    def _v(row, *keys):
        for k in keys:
            v = row.get(k, "")
            if v and str(v).strip() and str(v).strip().lower() not in ("nan", "none"):
                return str(v).strip()
        return "—"

    rows = "".join(
        f'<tr><td style="padding:6px 10px;border-bottom:1px solid #f3f4f6;">{_v(f,"Failure Time")}</td>'
        f'<td style="padding:6px 10px;border-bottom:1px solid #f3f4f6;">{_v(f,"Integration")}</td>'
        f'<td style="padding:6px 10px;border-bottom:1px solid #f3f4f6;">{_v(f,"Object Number","Object")}</td>'
        f'<td style="padding:6px 10px;border-bottom:1px solid #f3f4f6;">{_v(f,"Windchill Server")}</td>'
        f'<td style="padding:6px 10px;border-bottom:1px solid #f3f4f6;">{_v(f,"Error Message","Notes")}</td></tr>'
        for f in failures
    )
    table_html = f"""
<table role="presentation" cellpadding="0" cellspacing="0" style="font-size:12px;border-collapse:collapse;width:100%;">
<tr>
  <th style="text-align:left;padding:6px 10px;border-bottom:2px solid #e5e7eb;color:#6b7280;">Failure Time</th>
  <th style="text-align:left;padding:6px 10px;border-bottom:2px solid #e5e7eb;color:#6b7280;">Integration</th>
  <th style="text-align:left;padding:6px 10px;border-bottom:2px solid #e5e7eb;color:#6b7280;">Object</th>
  <th style="text-align:left;padding:6px 10px;border-bottom:2px solid #e5e7eb;color:#6b7280;">Windchill Server</th>
  <th style="text-align:left;padding:6px 10px;border-bottom:2px solid #e5e7eb;color:#6b7280;">Error</th>
</tr>
{rows}
</table>"""

    html = f"""<div style="font-family:Segoe UI,Arial,sans-serif;color:#1f2937;">
<h2 style="margin:0 0 4px;font-size:16px;">🔴 PROD Integration Failure(s)</h2>
<p style="margin:0 0 14px;font-size:12px;color:#6b7280;">Generated: {now} &middot; {len(failures)} new PROD failure(s) — also added to the Team Board's Backlog</p>
{table_html}
</div>"""

    return {
        "should_send": True,
        "subject": f"[Command Center] {len(failures)} new PROD integration failure(s) — {now}",
        "html": html,
        "alerts": alerts,
    }


def maybe_send_prod_failure_alert() -> dict:
    """Once-per-object-per-day dedupe — deliberately NOT the signature/
    cooldown pattern the other maybe_send_* functions use, since the
    requirement is "alert on each object at most once per day", not "alert
    on this exact combination of objects at most once per hour". State:
    {"<object_number>": "<YYYY-MM-DD last alerted>"}, pruned of entries
    older than _PROD_FAILURE_STATE_RETENTION_DAYS so it doesn't grow
    forever."""
    config = alert_settings("failure_alert") or {}
    if not config.get("enabled", True):
        return {"success": False, "message": "PROD failure alert is disabled."}
    environment = config.get("criteria", {}).get("environment", {}).get("value", "PROD")
    today = datetime.now().date()
    today_str = today.isoformat()

    try:
        failures = load_integration_failures(limit=0)
    except Exception as exc:
        log.error(f"PROD failure alert: could not load integration failures: {exc}")
        return {"success": False, "message": f"Could not load integration failures: {exc}"}

    prod_failures = [f for f in failures if str(f.get("Environment", "")).strip().upper() == environment]

    state = _load_state(_PROD_FAILURE_STATE_FILE)

    cutoff = today - timedelta(days=_PROD_FAILURE_STATE_RETENTION_DAYS)
    state = {
        obj: date_str for obj, date_str in state.items()
        if _safe_date(date_str) is None or _safe_date(date_str) >= cutoff
    }

    new_failures = []
    for f in prod_failures:
        obj = f.get("Object Number") or f.get("Object") or ""
        if not obj:
            continue
        if state.get(obj) == today_str:
            continue
        new_failures.append(f)

    if not new_failures:
        _save_state(state, _PROD_FAILURE_STATE_FILE)
        return {"success": False, "message": "No new PROD integration failures."}

    built = build_prod_failure_alert_message(new_failures)
    result = send_teams_message(built["subject"], built["html"], notification_type="failure_alert")

    if result["success"]:
        for f in new_failures:
            obj = f.get("Object Number") or f.get("Object") or ""
            state[obj] = today_str
        _save_state(state, _PROD_FAILURE_STATE_FILE)

    return result


def _safe_date(date_str):
    try:
        return datetime.fromisoformat(date_str).date()
    except (TypeError, ValueError):
        return None


# ─────────────────────────────────────────────────────────────────────────────
#  Sender — via local Outlook desktop client (win32com), not SMTP
# ─────────────────────────────────────────────────────────────────────────────

def _send_outlook_message(subject: str, html: str, to: str = None, cc: list = None) -> dict:
    """to defaults to DEFAULT_RECIPIENT (currently the requester's own
    inbox — see the PAUSED note above) rather than the Teams channel.
    cc: optional list of additional individual addresses."""
    recipient = to or DEFAULT_RECIPIENT

    stage = "CoInitialize"
    log.info(
        "Outlook send starting: pid=%s thread=%s user=%s session=%s python=%s recipient=%s subject=%r",
        os.getpid(), threading.get_ident(), os.environ.get("USERNAME", "unknown"),
        os.environ.get("SESSIONNAME", "unknown"), sys.executable, recipient, subject,
    )
    pythoncom.CoInitialize()
    try:
        stage = "Dispatch Outlook.Application"
        log.info("Outlook send stage: %s", stage)
        outlook = win32com.client.Dispatch("Outlook.Application")
        stage = "CreateItem"
        log.info("Outlook COM attached: version=%s; stage=%s", getattr(outlook, "Version", "unknown"), stage)
        mail = outlook.CreateItem(0)  # olMailItem
        stage = "populate message"
        mail.To = recipient
        if cc:
            mail.CC = "; ".join(cc)
        mail.Subject = subject
        mail.HTMLBody = html
        stage = "Send"
        log.info("Outlook send stage: %s", stage)
        mail.Send()

        target = f"{recipient} (cc: {', '.join(cc)})" if cc else recipient
        log.info(f"Teams channel email sent → {target}: {subject}")
        return {"success": True, "message": f"Sent via Outlook to {target}"}
    except Exception as exc:
        hresult = getattr(exc, "hresult", None)
        log.error("Outlook send failed at %s: hresult=%s error=%r", stage, hresult, exc, exc_info=True)
        return {"success": False, "message": str(exc), "stage": stage, "hresult": hresult}
    finally:
        pythoncom.CoUninitialize()


def maybe_send_command_center_alert(summary: dict) -> dict:
    """
    Threshold-triggered alert with cooldown de-dupe, meant to be called from
    the summary API route so it fires whenever anyone (or a periodic client
    refresh) hits that endpoint — no background scheduler required.
    """
    built = build_command_center_message(summary)

    if not built["should_send"]:
        _save_state({})  # breach cleared — reset so the next breach re-alerts
        return {"success": False, "message": "No thresholds breached."}

    state = _load_state()
    signature = "|".join(sorted(built["alerts"]))
    last_signature = state.get("signature")
    last_sent = state.get("sent_at")

    if last_signature == signature and last_sent:
        try:
            elapsed = (datetime.now() - datetime.fromisoformat(last_sent)).total_seconds() / 60
            cooldown = (alert_settings("command_alert") or {}).get("cooldown_minutes", _ALERT_COOLDOWN_MINUTES)
            if elapsed < cooldown:
                return {"success": False, "message": "Alert already sent recently (cooldown)."}
        except Exception:
            pass

    result = send_teams_message(built["subject"], built["html"], notification_type="command_alert")
    if result["success"]:
        _save_state({"signature": signature, "sent_at": datetime.now().isoformat()})
    return result


def send_test_teams_message() -> dict:
    now = datetime.now().strftime("%d %b %Y %H:%M:%S")
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">{_STYLE}</head>
<body><div class="wrap">
<div class="header"><h1>✅ Ops Platform — Teams Channel Test</h1><p>Sent: {now}</p></div>
<div class="body">
  <p style="font-size:14px;">This is a <strong>test message</strong> from the Command Center, sent via
  email to the L2 Support Team channel address.</p>
  <p style="color:#16a34a;font-weight:700;">✅ If you can see this in Teams, the wiring works.</p>
</div>
<div class="footer">Ops Platform · Teams Channel Test · {now}</div>
</div></body></html>"""

    return send_teams_message(f"[Command Center] Teams channel test — {now}", html)


def send_teams_message(subject: str, html: str, to: str = None, cc: list = None,
                       notification_type: str = None) -> dict:
    """Use Admin Console subscriptions for registered digest/alert types."""
    if notification_type is None:
        return _send_outlook_message(subject, html, to=to, cc=cc)
    try:
        import importlib.util
        settings_path = Path(__file__).resolve().parents[2] / "notification_controls" / "settings.py"
        spec = importlib.util.spec_from_file_location("ops_notification_subscriptions", settings_path)
        settings = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(settings)
        recipients = settings.recipients_for(notification_type)
    except Exception as exc:
        log.error("Cannot load notification subscriptions: %s", exc)
        return {"success": False, "message": "Cannot load notification subscriptions; nothing sent."}
    if not recipients:
        return {"success": False, "message": "No enabled recipients for this notification."}
    failures = []
    for recipient in recipients:
        result = _send_outlook_message(subject, html, to=recipient)
        if not result.get("success"):
            failures.append(recipient)
    return {"success": not failures,
            "message": ("Outlook submission failed for: " + ", ".join(failures)) if failures
                       else f"Submitted via Outlook to {len(recipients)} enabled member(s)"}
