"""Single entry point for all critical/aging alerts.

Existing scrapers remain producers only. Routes/schedulers may submit their
already-collected tracker payload here; legacy alert builders are not called.
"""
from __future__ import annotations

import html
import json
import os
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from common.config import ENV
from common.utils.alert_subjects import format_alert_subject
from common.utils.timezones import IST, WINDCHILL_TZ
from common.utils.windchill_env import BUILTIN_ENVIRONMENTS
from notification_controls.critical_alerts import (
    AlertEvent,
    CriticalAlertEngine,
    latest_journal_value,
)

ROOT = Path(__file__).resolve().parents[1]
STATE_PATH = ROOT / "data" / "preferences" / "critical_alert_engine_state.json"
RULES_PATH = ROOT / "data" / "critical_alert_rules.json"
FEED_PATH = ROOT / "data" / "preferences" / "critical_alert_feed.json"
ALERT_MASTER_PATH = ROOT / "data" / "preferences" / "alert_master.json"
_lock = threading.Lock()
ALERT_FRESHNESS_MINUTES = 60
OPS_ENV_TAG = str(ENV or "DEVA").strip().upper()


def alerts_master_enabled() -> bool:
    """Return the deployment-wide alert kill-switch state.

    Missing/invalid settings retain the historical enabled default. Digests
    have their own controls and are deliberately outside this switch.
    """
    try:
        value = json.loads(ALERT_MASTER_PATH.read_text(encoding="utf-8"))
        return value.get("enabled") is not False if isinstance(value, dict) else True
    except (OSError, ValueError):
        return True


def load_rules() -> dict:
    defaults = CriticalAlertEngine(STATE_PATH).rules
    try:
        value = json.loads(RULES_PATH.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            return defaults
    except (OSError, ValueError):
        return defaults
    for name, default in defaults.items():
        supplied = value.get(name)
        if isinstance(supplied, dict):
            default.update(supplied)
    return defaults


def save_rules(rules: dict) -> dict:
    if not isinstance(rules, dict):
        raise ValueError("Critical alert rules must be an object.")
    allowed = set(CriticalAlertEngine(STATE_PATH).rules)
    if set(rules) != allowed:
        raise ValueError("Submit every registered critical alert rule.")
    for name, rule in rules.items():
        if not isinstance(rule, dict) or type(rule.get("enabled")) is not bool:
            raise ValueError(f"{name}: enabled must be true or false.")
    RULES_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = RULES_PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps(rules, indent=2), encoding="utf-8")
    temporary.replace(RULES_PATH)
    return rules


def _queue_snapshot(rows: list[dict], tracker: str = "command_center") -> dict:
    cases, incidents, failures, support = [], [], [], []
    for row in rows or []:
        source = str(row.get("source") or "").lower()
        kind = str(row.get("type") or row.get("item_type") or "").lower()
        if "incident" in kind or source in {"snow", "servicenow"}:
            incidents.append(row)
        elif "support" in kind or source == "outlook":
            support.append(row)
        elif "integration" in kind:
            failures.append({**row,
                "source": row.get("source") or row.get("Source") or row.get("Integration") or "OPS",
                "environment": row.get("environment") or row.get("Environment") or "",
                "object": row.get("object") or row.get("Object") or row.get("Object Number") or row.get("number"),
                "failure_time": row.get("failure_time") or row.get("Failure Time") or row.get("created"),
            })
        elif source in {"ptc", "azure", "ado"}:
            cases.append(row)
    if tracker == "operations":
        return {"integration_failures": failures, "support_emails": support}
    return {"cases": cases, "incidents": incidents}


def _captured_at(value, naive_zone=IST) -> datetime | None:
    """Parse a capture timestamp using its collector's documented timezone."""
    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value or "").strip().replace("Z", "+00:00")
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=naive_zone)
    return parsed.astimezone(timezone.utc)


def _fresh_capture_rows(rows: list[dict], now: datetime | None = None,
                        naive_zone=IST) -> list[dict]:
    """Keep only rows from a recent capture; undated rows remain compatible."""
    rows = list(rows or [])
    timestamps = [
        parsed for row in rows
        if (parsed := _captured_at(
            row.get("captured_at") or row.get("capture_timestamp"), naive_zone
        ))
    ]
    if not timestamps:
        return rows
    newest = max(timestamps)
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if current - newest > timedelta(minutes=ALERT_FRESHNESS_MINUTES):
        return []
    return [
        row for row in rows
        if _captured_at(
            row.get("captured_at") or row.get("capture_timestamp"), naive_zone
        ) == newest
    ]


def _wm_snapshot(kpis: dict) -> dict:
    esi = []
    for row in (kpis.get("failed_esi_rows") or []) + (kpis.get("pending_esi_rows") or []):
        esi.append({**row,
            "dcn": row.get("dcn") or row.get("dcn_number"),
            "part": row.get("part") or row.get("part_number"),
            "reason": row.get("reason") or row.get("description") or row.get("error"),
        })
    age = str(kpis.get("onr_cache_age") or "")
    onr_days = float(age[:-1]) if age.endswith("d") and age[:-1].replace(".", "", 1).isdigit() else 0
    snapshot = {
        "wvs_jobs": kpis.get("wvs_jobs") or kpis.get("wvs_queue") or [],
        "workers": _fresh_capture_rows(kpis.get("worker_stats") or [], naive_zone=IST),
        "authoring_apps": _fresh_capture_rows(
            kpis.get("authoring_app_stats") or [], naive_zone=WINDCHILL_TZ,
        ),
        "cadadmin_count": kpis.get("cadadmin_checked_out", 0),
        "cadadmin_checkouts": kpis.get("cadadmin_rows") or [],
        "esi_transactions": esi,
        "onr_gap_days": kpis.get("onr_gap_days", onr_days),
        "onr_details": kpis.get("onr_rows") or [],
    }
    # Absence is not zero. During an atomic WVS summary refresh the KPI loader
    # can briefly have no usable per-queue total. The previous default reset
    # alert state to zero and hid a real high-queue condition.
    ready_jobs = kpis.get("ready_jobs")
    if (kpis.get("wvs_summary_available") is not False
            and isinstance(ready_jobs, int) and not isinstance(ready_jobs, bool)
            and ready_jobs >= 0):
        snapshot["ready_jobs"] = ready_jobs
        snapshot["ready_snapshot_marker"] = str(
            kpis.get("wvs_summary_captured_at") or ""
        )
    return snapshot


_COLUMN_LABELS = {
    "failed_pct": "Failed %", "failed_percent": "Failed %",
    "success_pct": "Success %", "success_percent": "Success %",
    "failure_time": "Failure Time", "created_at": "Created At",
    "previous_status": "Previous Status", "new_status": "New Status",
    "consecutive_runs": "Consecutive Runs", "dcn": "DCN",
    "dcn_number": "DCN", "onr": "ONR", "esi": "ESI",
}


def _column_label(key: object) -> str:
    text = str(key)
    return _COLUMN_LABELS.get(text.casefold(), text.replace("_", " ").strip().title())


_JOURNAL_FIELDS = {
    "work note", "work notes", "worknote", "worknotes",
    "additional comment", "additional comments",
}


def _journal_timestamp(value) -> float:
    entry = value[0] if isinstance(value, (list, tuple)) and value else value
    if isinstance(entry, dict):
        raw = next((entry.get(key) for key in (
            "timestamp", "created_at", "created", "date", "sys_created_on",
        ) if entry.get(key)), "")
    else:
        raw = str(entry or "")[:19]
    text = str(raw or "").strip().replace("Z", "+00:00")
    if not text:
        return 0.0
    try:
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        pass
    for pattern in ("%d-%b-%Y %H:%M", "%d-%b-%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, pattern).timestamp()
        except ValueError:
            continue
    return 0.0


def _email_safe_detail_row(row: dict) -> dict:
    """Keep exactly one latest Work Note/Additional Comment per email row."""
    cleaned, journals = {}, []
    for position, (key, value) in enumerate(row.items()):
        normalized = str(key).casefold().replace("_", " ").replace("-", " ").strip()
        if normalized not in _JOURNAL_FIELDS:
            cleaned[key] = value
            continue
        latest = latest_journal_value(value, normalized)
        if latest not in (None, "", [], ()):
            journals.append((_journal_timestamp(latest), -position, key, latest))
    if journals:
        _timestamp, _position, key, latest = max(journals)
        cleaned[key] = latest
    return cleaned


def _status_change_type(row: dict) -> str:
    """Combine lifecycle source and item kind into one email-facing Type."""
    source = str(row.get("source") or "").strip()
    kind = str(row.get("type") or row.get("item_type") or "").strip()
    normalized_source = source.casefold()
    normalized_kind = kind.casefold().replace("_", " ").replace("-", " ")
    if normalized_source in {"snow", "servicenow"}:
        return "SNOW Incident"
    if normalized_source == "ptc":
        return "PTC Case"
    if normalized_source in {"azure", "ado", "azure devops"}:
        if "user story" in normalized_kind or normalized_kind in {"story", "userstory"}:
            return "Azure User Story"
        if "bug" in normalized_kind:
            return "Azure Bug"
        return f"Azure {kind}".strip()
    return " ".join(value for value in (source, kind) if value).strip()


def _details_table(event: AlertEvent) -> str:
    """Render alert detail, separating WM application and worker trackers."""
    if event.rule != "worker_failures":
        return _details_table_single(event)

    groups = (
        ("Authoring Applications", "authoring application"),
        ("Worker Nodes", "worker node"),
    )
    sections = []
    for label, statistics_type in groups:
        rows = [
            row for row in event.details
            if isinstance(row, dict)
            and str(row.get("statistics_type") or "").casefold() == statistics_type
        ]
        if not rows:
            continue
        grouped_event = AlertEvent(
            rule=event.rule,
            title=label,
            details=rows,
            actual=len(rows),
            threshold=event.threshold,
        )
        sections.append(
            "<div style='margin-top:14px'>"
            f"<h4 style='margin:0 0 6px;color:#315b7d'>{html.escape(label)}</h4>"
            f"{_details_table_single(grouped_event)}"
            "</div>"
        )
    # Compatibility for manually-created/legacy events without tracker type.
    return "".join(sections) if sections else _details_table_single(event)


def _details_table_single(event: AlertEvent) -> str:
    if event.rule == "cadadmin_checkouts":
        try:
            if int(event.actual or 0) > 10:
                return ""
        except (TypeError, ValueError):
            return ""
    rows = event.details
    rows = [row for row in rows[:100] if isinstance(row, dict)]
    # Email rendering is the final privacy/readability boundary. Apply this to
    # every alert type, including manually constructed events and future rules
    # that do not pass through the lifecycle-change evaluator.
    rows = [_email_safe_detail_row(row) for row in rows]
    if event.rule == "case_status_changes":
        normalized_rows = []
        for row in rows:
            row = dict(row)
            combined_type = _status_change_type(row)
            row.pop("source", None)
            row.pop("item_type", None)
            if combined_type:
                row["type"] = combined_type
            normalized_rows.append(row)
        rows = normalized_rows
    if not rows:
        return ""
    columns = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    if event.rule == "case_status_changes":
        # URL is represented by the clickable ID, while the current Status is
        # redundant with New Status. Keep the two people columns together.
        excluded = {"url", "status", "state", "incident state"}
        available = [key for key in columns if str(key).casefold() not in excluded]
        preferred = (
            "type", "id", "number", "title",
            "description", "owner", "created_by", "created by", "priority",
            "created", "created_at", "created date", "previous_status",
            "new_status",
        )
        columns = []
        for wanted in preferred:
            columns.extend(
                key for key in available
                if str(key).casefold() == wanted and key not in columns
            )
        columns.extend(key for key in available if key not in columns)
        # Status-change mail is intentionally compact: New Status is the final
        # column. Source metadata and journal payloads belong in the app.
        new_status_index = next(
            (index for index, key in enumerate(columns)
             if str(key).casefold() == "new_status"), None
        )
        if new_status_index is not None:
            columns = columns[:new_status_index + 1]
    elif event.rule == "worker_failures":
        # The heading already distinguishes authoring applications/workers.
        columns = [
            key for key in columns
            if str(key).casefold() != "statistics_type"
        ]
    centered_header = "padding:7px 8px;border:1px solid #b8c7d9;background:#315b7d;color:#fff;text-align:center;vertical-align:middle"
    header = f"<th style='{centered_header}'>#</th>"
    header += "".join(
        f"<th style='{centered_header};{'text-align:left' if str(key).casefold() in {'name', 'description'} else ''}'>{html.escape(_column_label(key))}</th>"
        for key in columns
    )
    body = []
    for index, row in enumerate(rows, 1):
        centered_cell = "padding:6px 8px;border:1px solid #d6dee8;text-align:center;vertical-align:middle"
        cells = [f"<td style='{centered_cell}'>{index}</td>"]
        for key in columns:
            raw_value = row.get(key, "")
            normalized_key = str(key).casefold().replace(" ", "_")
            if normalized_key in {"captured_at", "capture_timestamp"} and raw_value:
                if event.rule == "worker_failures" and str(
                    row.get("statistics_type") or ""
                ).casefold() == "authoring application":
                    source_zone = WINDCHILL_TZ
                else:
                    source_zone = IST
                parsed = _captured_at(raw_value, source_zone)
                if parsed:
                    display_zone = source_zone if getattr(raw_value, "tzinfo", None) is None else raw_value.tzinfo
                    if isinstance(raw_value, str) and ("+00:00" in raw_value or raw_value.endswith("Z")):
                        display_zone = timezone.utc
                    raw_value = parsed.astimezone(display_zone).strftime("%Y-%m-%d %H:%M:%S %Z")
            value = html.escape(str(raw_value))
            if event.rule == "case_status_changes" and str(key).casefold() in {"id", "number"}:
                url = str(row.get("url") or "").strip()
                if url.casefold().startswith(("https://", "http://")):
                    value = (
                        f"<a href='{html.escape(url, quote=True)}' "
                        "style='color:#0563c1;text-decoration:underline;font-weight:600'>"
                        f"{value}</a>"
                    )
            alignment = "text-align:left" if str(key).casefold() in {"name", "description", "title"} else ""
            cells.append(f"<td style='{centered_cell};{alignment}'>{value}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    if event.rule in {"ready_jobs", "executing_jobs"} and (
        "ready_jobs" in columns or "executing_jobs" in columns
    ):
        total_style = (
            "padding:7px 8px;border:1px solid #9fb8cf;background:#d9eaf7;"
            "color:#173a5e;font-weight:700;text-align:center;vertical-align:middle"
        )
        total_cells = [f"<td style='{total_style}'></td>"]
        for key in columns:
            if key == "application":
                value = "Total"
            elif key in {"ready_jobs", "executing_jobs"}:
                value = sum(int(row.get(key) or 0) for row in rows)
            else:
                value = ""
            total_cells.append(
                f"<td style='{total_style}'>{html.escape(str(value))}</td>"
            )
        body.append("<tr>" + "".join(total_cells) + "</tr>")
    return (
        "<table role='presentation' style='width:100%;border-collapse:collapse;margin-top:10px;font-size:12px'>"
        f"<thead><tr>{header}</tr></thead><tbody>{''.join(body)}</tbody></table>"
    )


def _windchill_source(environment: str | None = None) -> tuple[str, str]:
    selected = (environment or os.environ.get("WINDCHILL_NOTIFICATION_ENV") or "PROD").strip().upper()
    if selected not in BUILTIN_ENVIRONMENTS:
        valid = ", ".join(BUILTIN_ENVIRONMENTS)
        raise ValueError(f"Unsupported Windchill environment '{selected}'. Choose one of: {valid}")
    return selected, BUILTIN_ENVIRONMENTS[selected]["base_url"]


def _alert_subject(events: list[AlertEvent], tracker: str | None) -> str:
    """Build a subject that identifies the source and operational problem."""
    source = "WM" if tracker == "windchill" else "OPS"
    summaries = []
    for event in events:
        if event.rule == "worker_failures":
            applications = sum(
                1 for row in event.details
                if str(row.get("statistics_type") or "").casefold()
                == "authoring application"
            )
            workers = sum(
                1 for row in event.details
                if str(row.get("statistics_type") or "").casefold()
                == "worker node"
            )
            threshold = f"{float(event.threshold):g}" if event.threshold is not None else "configured"
            summaries.append(
                f"Worker failures: {applications} app, {workers} nodes >={threshold}%"
            )
        else:
            summaries.append(str(event.title or event.rule.replace("_", " ").title()))
    if len(events) > 1:
        labels = {
            "ready_jobs": "Ready jobs",
            "executing_jobs": "Executing jobs",
            "worker_failures": "Worker failures",
            "cadadmin_checkouts": "Cadadmin checkouts",
            "esi_transactions": "ESI transactions",
            "onr_gap": "ONR gap",
        }
        issue_names = [labels.get(event.rule, event.rule.replace("_", " ").title()) for event in events]
        detail = " + ".join(issue_names)
    else:
        detail = summaries[0] if summaries else "Alert"
    # Shared convention: description first, then [ENV/SOURCE], ensuring the
    # condition remains visible in Outlook's truncated preview.
    return format_alert_subject(
        detail, environment=OPS_ENV_TAG, source=source,
    )


def _render(events, tracker: str | None = None, windchill_env: str | None = None) -> tuple[str, str]:
    title = _alert_subject(events, tracker)
    sections = []
    for event in events:
        threshold = event.threshold if event.threshold is not None else "Event"
        if event.rule in {"worker_failures", "ready_jobs", "executing_jobs"}:
            # ``actual`` is a breached-row count while ``threshold`` is a
            # percentage. Putting them side by side implies comparable units.
            # The title and the two tracker tables communicate both clearly.
            summary = ""
        else:
            summary_header = (
                "<th style='padding:6px 10px;border:1px solid #b8c7d9;background:#315b7d;"
                "color:#fff;text-align:center;vertical-align:middle'>Actual</th>"
            )
            summary_cells = (
                f"<td style='padding:6px 10px;border:1px solid #d6dee8;text-align:center;"
                f"vertical-align:middle'>{html.escape(str(event.actual))}</td>"
            )
            if event.rule != "executing_jobs":
                summary_header += (
                    "<th style='padding:6px 10px;border:1px solid #b8c7d9;background:#315b7d;"
                    "color:#fff;text-align:center;vertical-align:middle'>Threshold</th>"
                )
                summary_cells += (
                    f"<td style='padding:6px 10px;border:1px solid #d6dee8;text-align:center;"
                    f"vertical-align:middle'>{html.escape(str(threshold))}</td>"
                )
            summary = (
                "<table role='presentation' style='border-collapse:collapse;margin:8px 0 0;font-size:12px'>"
                f"<thead><tr>{summary_header}</tr></thead>"
                f"<tbody><tr>{summary_cells}</tr></tbody></table>"
            )
        sections.append(
            "<section style='margin:0 0 22px'>"
            f"<h3 style='margin:0 0 6px'>{html.escape(event.title)}</h3>"
            f"{summary}{_details_table(event)}"
            "</section>"
        )
    source = ""
    if tracker == "windchill":
        wc_env, wc_url = _windchill_source(windchill_env)
        source = (
            f"Data collected from <strong>{html.escape(wc_env)} Windchill</strong> "
            f"({html.escape(wc_url)}) · "
        )
    disclaimer = (
        "<div style='font-family:Segoe UI,Arial;margin:18px 0 0;padding:10px 12px;"
        "border-top:1px solid #b8c7d9;color:#66788a;font-size:11px'>"
        f"{source}Sent from {html.escape(OPS_ENV_TAG)} Ops Platform. This is an automated notification."
        "</div>"
    )
    return title, "<div style='font-family:Segoe UI,Arial'>" + "".join(sections) + disclaimer + "</div>"


def _add_wvs_job_application_counts(events: list[AlertEvent], rules: dict) -> None:
    """Add live Ready/Executing totals and a combined application table."""
    from command_center.module.executing_jobs_scraper import (
        scrape_executing_jobs_summary,
    )
    from command_center.module.ready_jobs_scraper import (
        APPLICATIONS,
        scrape_ready_jobs_summary,
    )

    scrapers = {
        "ready_jobs": ("Ready Jobs", scrape_ready_jobs_summary),
        "executing_jobs": ("Executing Jobs", scrape_executing_jobs_summary),
    }
    summaries = {}

    def load(rule):
        if rule not in summaries:
            label, scraper = scrapers[rule]
            try:
                summaries[rule] = scraper()
            except Exception as exc:
                print(f"[CriticalAlerts] {label} application detail scrape failed: {exc}")
                summaries[rule] = None
        return summaries[rule]

    for event in events:
        if event.rule not in scrapers:
            continue
        # A consecutive-run event already contains the exact stuck WVS rows
        # needed by the email and job-log scraper.  Do not launch the separate
        # Ready/Executing application-summary collectors for this alert.
        if event.rule == "executing_jobs" and any(
            isinstance(row, dict) and row.get("consecutive_runs")
            for row in event.details
        ):
            continue
        primary = load(event.rule)
        if not primary:
            continue
        event.actual = int(primary["actual"])
        if event.rule == "ready_jobs":
            levels = [
                int(level) for level in rules.get("ready_jobs", {}).get("levels", [])
                if event.actual >= int(level)
            ]
            event.threshold = max(levels) if levels else None
            event.title = (
                f"Ready jobs: {event.actual} (threshold {event.threshold})"
                if event.threshold is not None
                else f"Ready jobs: {event.actual} (below configured threshold)"
            )
        else:
            event.title = f"Executing jobs count is {event.actual}"

        ready = load("ready_jobs")
        executing = load("executing_jobs")
        ready_counts = {
            row.get("application"): row.get("ready_jobs", 0)
            for row in (ready or {}).get("details", [])
        }
        executing_counts = {
            row.get("application"): row.get("executing_jobs", 0)
            for row in (executing or {}).get("details", [])
        }
        captured_at = (
            (ready or {}).get("captured_at")
            or (executing or {}).get("captured_at")
            or datetime.now(timezone.utc).isoformat()
        )
        event.details = [{
            "application": application,
            "ready_jobs": ready_counts.get(application, 0),
            "executing_jobs": executing_counts.get(application, 0),
            "captured_at": captured_at,
        } for application in APPLICATIONS]

    # The final live count is authoritative. A count can drop between the KPI
    # snapshot that opened this alert and the detail scrape used by the email.
    # Never send a Ready alert whose live count no longer breaches any tier.
    events[:] = [
        event for event in events
        if event.rule != "ready_jobs" or event.threshold is not None
    ]

    # These are live collector results, not merely formatting derived from
    # the persisted KPI payload. Record them through the same helper used by
    # the normal WVS scheduler so alert-triggered automation never creates an
    # email-only snapshot that is missing from history.
    if summaries.get("ready_jobs") and summaries.get("executing_jobs"):
        from windchill_monitoring.module.wvs_jobs_scraper import (
            build_and_save_wvs_job_summary,
        )
        build_and_save_wvs_job_summary(
            summaries["ready_jobs"], summaries["executing_jobs"],
            captured_at=(summaries["ready_jobs"].get("captured_at")
                         or summaries["executing_jobs"].get("captured_at")),
        )


def _load_feed() -> list[dict]:
    try:
        rows = json.loads(FEED_PATH.read_text(encoding="utf-8"))
        return rows if isinstance(rows, list) else []
    except (OSError, ValueError):
        return []


def active_alerts(tracker: str | None = None, max_age_hours: int = 24) -> list[dict]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
    rows = []
    for row in _load_feed():
        try:
            created = datetime.fromisoformat(row["created_at"])
        except (KeyError, TypeError, ValueError):
            continue
        if created >= cutoff and (not tracker or row.get("tracker") == tracker):
            rows.append(row)
    return sorted(rows, key=lambda row: row.get("created_at", ""), reverse=True)


TRACKER_RULES = {
    "command_center": {"case_status_changes", "incident_sla_breach", "critical_incidents"},
    "operations": {"prod_integration_failures", "aging_support_emails"},
    "windchill": {"ready_jobs", "executing_jobs", "worker_failures", "cadadmin_checkouts", "esi_transactions", "onr_gap"},
}


def _publish_feed(tracker: str, events, only_rule: str | None = None) -> None:
    now = datetime.now(timezone.utc).isoformat()
    current = active_alerts(max_age_hours=24)
    operations_rules = {"prod_integration_failures", "aging_support_emails"}
    event_trackers = {event.rule: ("operations" if event.rule in operations_rules else tracker) for event in events}
    # The feed represents the latest completed automation run, not a 24-hour
    # accumulation. Remove this tracker's previous results even when the new
    # evaluation produces no event.
    rules_to_replace = {only_rule} if only_rule else TRACKER_RULES.get(tracker, set())
    current = [
        row for row in current
        if not (row.get("tracker") == tracker and row.get("rule") in rules_to_replace)
    ]
    current.extend({
        "tracker": event_trackers[event.rule], "rule": event.rule, "title": event.title,
        "actual": event.actual, "threshold": event.threshold,
        "details": event.details[:100], "created_at": now,
    } for event in events)
    FEED_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = FEED_PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps(current, indent=2, default=str), encoding="utf-8")
    temporary.replace(FEED_PATH)


def run_tracker(tracker: str, payload, send: bool = True, only_rule: str | None = None,
                force_current: bool = False) -> dict:
    """Evaluate and send one tracker payload through the central engine."""
    if send and not alerts_master_enabled():
        return {
            "success": True, "sent": False, "events": [], "master_paused": True,
            "message": "All alert emails are paused by the admin master switch.",
        }
    snapshot = _queue_snapshot(payload, tracker) if tracker in {"command_center", "operations"} else _wm_snapshot(payload) if tracker == "windchill" else dict(payload or {})
    rules = load_rules()
    if only_rule:
        if only_rule not in TRACKER_RULES.get(tracker, set()):
            raise ValueError(f"{only_rule} is not a {tracker} alert rule.")
        for name in rules:
            rules[name]["enabled"] = name == only_rule and rules[name].get("enabled", False)
    with _lock:
        events = CriticalAlertEngine(STATE_PATH, rules).evaluate(snapshot)
        long_running_rows = [
            dict(row) for event in events if event.rule == "executing_jobs"
            for row in event.details
        ]
        # A manual Cadadmin run is an explicit request for the current result.
        # Scheduled runs remain tier-transition based, preventing hourly repeats.
        if force_current and only_rule == "cadadmin_checkouts" and not events:
            rows = snapshot.get("cadadmin_checkouts") or []
            count = len(rows) if rows else int(snapshot.get("cadadmin_count") or 0)
            levels = [int(value) for value in rules["cadadmin_checkouts"].get("levels", [])]
            reached = [level for level in levels if count >= level]
            if rules["cadadmin_checkouts"].get("enabled") and reached:
                events.append(AlertEvent(
                    "cadadmin_checkouts", f"Cadadmin checked-out count is {count}",
                    rows, count, max(reached), "cadadmin_checkouts.xlsx",
                ))
        _add_wvs_job_application_counts(events, rules)
        _publish_feed(tracker, events, only_rule=only_rule)
    if not events:
        return {"success": True, "sent": False, "events": []}
    subject, body = _render(events, tracker=tracker)
    if not send:
        return {"success": True, "sent": False, "events": [event.rule for event in events],
                "subject": subject, "html": body}
    from notification_controls.alert_mailer import send_alert
    notification_type = (
        "windchill_alert" if tracker == "windchill"
        else "support_alert" if only_rule == "aging_support_emails"
        else "failure_alert" if tracker == "operations"
        else "command_alert"
    )
    if long_running_rows:
        try:
            from command_center.module.long_running_job_log_scraper import (
                scrape_long_running_job_logs,
            )
            paths = scrape_long_running_job_logs(long_running_rows)
            valid_paths = [Path(path) for path in paths if Path(path).is_file()]
            if len(valid_paths) != len(long_running_rows):
                raise RuntimeError(
                    "A fresh job log was not downloaded for every identified "
                    f"long-running job ({len(valid_paths)}/{len(long_running_rows)})."
                )
            for event in events:
                if event.rule == "executing_jobs":
                    event.attachment_paths.extend(str(path) for path in valid_paths)
        except Exception as exc:
            print(f"[CriticalAlerts] Long-running WVS job-log scrape failed: {exc}")
            return {
                "success": False,
                "sent": False,
                "events": [event.rule for event in events],
                "message": (
                    "Long-running job alert was not sent because the live job "
                    f"log could not be downloaded: {exc}"
                ),
            }
    result = send_alert(subject, body, events, notification_type)
    return {**result, "sent": bool(result.get("success")), "events": [event.rule for event in events]}


RULE_SOURCES = {
    "ready_jobs": {"ops": (), "wm": ("wvs",)},
    "executing_jobs": {"ops": (), "wm": ("wvs",)},
    "worker_failures": {"ops": (), "wm": ("worker",)},
    "cadadmin_checkouts": {"ops": (), "wm": ("cadadmin",)},
    "esi_transactions": {"ops": (), "wm": ("change_report", "distribution_targets")},
    "onr_gap": {"ops": (), "wm": ("onr_doc",)},
    "critical_incidents": {"ops": ("incident",), "wm": ()},
    "incident_sla_breach": {"ops": ("incident",), "wm": ()},
    "case_status_changes": {"ops": ("ptc", "azure"), "wm": ()},
    "aging_support_emails": {"ops": ("support",), "wm": ()},
    "prod_integration_failures": {"ops": ("failure",), "wm": ()},
}


def refresh_and_run_alerts(tracker: str | None = None, send: bool = True,
                           force_refresh: bool = False, only_rule: str | None = None,
                           force_current: bool = False,
                           freshness_minutes: int | None = None) -> dict:
    """Refresh stale sources, then evaluate the requested tracker group(s)."""
    from command_center.daily_digest.morning_refresh import prepare_recent_data
    from command_center.module.unified_queue_service import get_unified_queue, deduplicate_support_mails_daily
    from command_center.module.wm_kpi_service import get_wm_kpis

    freshness = 0 if force_refresh else (
        ALERT_FRESHNESS_MINUTES if freshness_minutes is None else freshness_minutes
    )
    selected = RULE_SOURCES.get(only_rule) if only_rule else None
    refresh = prepare_recent_data(max_age_minutes=freshness, selected=selected)
    if not refresh.get("ok"):
        return {"success": False, "sent": False, "message": refresh.get("error") or "Tracker refresh failed.", "refresh": refresh}
    selected = {tracker} if tracker else {"command_center", "operations", "windchill"}
    results = {}
    if selected & {"command_center", "operations"}:
        rows = deduplicate_support_mails_daily(get_unified_queue(include_all_history=True))
        if "command_center" in selected:
            results["command_center"] = run_tracker("command_center", rows, send=send, only_rule=only_rule)
        if "operations" in selected:
            results["operations"] = run_tracker("operations", rows, send=send, only_rule=only_rule)
    if "windchill" in selected:
        results["windchill"] = run_tracker(
            "windchill", get_wm_kpis("last_1_day"), send=send,
            only_rule=only_rule, force_current=force_current,
        )
    success = all(value.get("success") for value in results.values())
    return {"success": success, "sent": any(value.get("sent") for value in results.values()),
            "results": results, "refresh": refresh, "freshness_minutes": freshness}


def run_tracker_async(tracker: str, payload) -> None:
    threading.Thread(target=run_tracker, args=(tracker, payload), daemon=True,
                     name=f"central-alert-{tracker}").start()


def run_current_ops_alerts(send: bool = True) -> dict:
    """Evaluate freshly persisted OPS data without starting collectors again."""
    from command_center.module.unified_queue_service import (
        deduplicate_support_mails_daily,
        get_unified_queue,
    )

    rows = deduplicate_support_mails_daily(
        get_unified_queue(include_all_history=True)
    )
    results = {
        "command_center": run_tracker("command_center", rows, send=send),
        "operations": run_tracker("operations", rows, send=send),
    }
    return {
        "success": all(result.get("success") for result in results.values()),
        "sent": any(result.get("sent") for result in results.values()),
        "results": results,
    }


def run_current_alerts(send: bool = True) -> dict:
    """Evaluate all persisted tracker snapshots without launching collectors."""
    from command_center.module.unified_queue_service import (
        deduplicate_support_mails_daily, get_unified_queue,
    )
    from command_center.module.wm_kpi_service import get_wm_kpis

    rows = deduplicate_support_mails_daily(get_unified_queue(include_all_history=True))
    results = {
        "command_center": run_tracker("command_center", rows, send=send),
        "operations": run_tracker("operations", rows, send=send),
        "windchill": run_tracker("windchill", get_wm_kpis("last_1_day"), send=send),
    }
    return {
        "success": all(result.get("success") for result in results.values()),
        "sent": any(result.get("sent") for result in results.values()),
        "results": results,
    }


def run_current_ops_alerts_async() -> None:
    """Evaluate state changes after a collector commits its fresh files."""
    threading.Thread(
        target=run_current_ops_alerts,
        daemon=True,
        name="central-alert-ops-refresh",
    ).start()
