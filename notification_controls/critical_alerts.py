"""Stateful alert evaluation, intentionally independent of all scrapers.

Collectors pass their already-normalised rows to :class:`CriticalAlertEngine`.
This module only compares snapshots and returns alert events; it never starts a
browser, refreshes a tracker, or sends email.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from ast import literal_eval
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


DEFAULT_RULES = {
    "case_status_changes": {"enabled": True},
    "incident_sla_breach": {"enabled": True, "percent": 100},
    "critical_incidents": {"enabled": True, "priorities": [1, 2]},
    "prod_integration_failures": {"enabled": True, "sources": ["OPS", "WM"]},
    "ready_jobs": {
        "enabled": True,
        "levels": [500, 1000, 1500, 2000, 2500],
        "alert_on_hourly_increase": True,
        "alert_on_each_breached_snapshot": True,
    },
    "executing_jobs": {"enabled": True, "consecutive_runs": 2},
    "worker_failures": {"enabled": True, "failed_percent": 50},
    "cadadmin_checkouts": {"enabled": True, "levels": [10, 20, 30, 50]},
    "esi_transactions": {"enabled": True},
    "onr_gap": {"enabled": True, "days": 3},
    "aging_support_emails": {"enabled": True, "days": 1},
}


@dataclass
class AlertEvent:
    rule: str
    title: str
    details: list[dict[str, Any]] = field(default_factory=list)
    actual: Any = None
    threshold: Any = None
    attachment_name: str | None = None
    attachment_paths: list[str] = field(default_factory=list)


def _text(row: dict, *keys: str) -> str:
    for key in keys:
        value = row.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def _identity(row: dict, *keys: str) -> str:
    return "|".join(_text(row, key).lower() for key in keys)


def _normalized_status(row: dict) -> str:
    """Normalize tracker status spellings for exact lifecycle comparisons."""
    value = _text(row, "status", "state", "incident state")
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


_STATUS_RANKS = {
    "new": 10, "information received": 10, "open": 10,
    "active": 20, "in progress": 20, "working": 20,
    "on hold": 30, "pending": 30,
    "resolved": 40,
    "cancelled": 50, "canceled": 50, "closed": 50,
}


def _is_forward_status_change(previous_status: str, new_status: str) -> bool:
    """Reject stale lifecycle regressions while allowing unfamiliar states.

    Azure, PTC and ServiceNow exports can briefly be read from different
    generations of their files.  A lower-ranked state is therefore stale, not
    a real transition.  Closed is explicitly terminal across all three.
    """
    previous = re.sub(r"[^a-z0-9]+", " ", previous_status.casefold()).strip()
    current = re.sub(r"[^a-z0-9]+", " ", new_status.casefold()).strip()
    if previous == "closed":
        return False
    old_rank, new_rank = _STATUS_RANKS.get(previous), _STATUS_RANKS.get(current)
    return old_rank is None or new_rank is None or new_rank >= old_rank


def _status_change_detail(
    row: dict, previous_status: str, new_status: str, *, is_incident: bool
) -> dict:
    """Build an alert row without leaking an incident's full activity history."""
    detail = {**row, "previous_status": previous_status, "new_status": new_status}
    previous = re.sub(r"[^a-z0-9]+", " ", previous_status.casefold()).strip()
    current = re.sub(r"[^a-z0-9]+", " ", new_status.casefold()).strip()
    journal_fields = {
        "work note", "work notes", "worknote", "worknotes",
        "additional comment", "additional comments",
    }
    resolved_to_closed = is_incident and previous == "resolved" and current == "closed"
    cleaned = {}
    for key, value in detail.items():
        normalized_key = re.sub(
            r"[^a-z0-9]+", " ", str(key).casefold()
        ).strip()
        if normalized_key not in journal_fields:
            cleaned[key] = value
        elif not resolved_to_closed:
            cleaned[key] = latest_journal_value(value, normalized_key)

    # Closing an already-resolved incident does not create a useful new work
    # note. Keep Resolution Notes, when supplied, but omit the journal fields.
    return cleaned


def latest_journal_value(value: Any, field_name: str) -> Any:
    """Return only the latest useful entry from an accumulated journal."""
    entries = value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return value
        if text[:1] in {"[", "{"}:
            try:
                entries = json.loads(text)
            except (TypeError, ValueError):
                try:
                    entries = literal_eval(text)
                except (SyntaxError, ValueError):
                    entries = value
        if isinstance(entries, str):
            # ServiceNow exports journal blocks newest-first. Retain the first
            # timestamped block without changing its human-readable format.
            return re.split(
                r"\n(?=\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\s*-\s*)",
                text,
                maxsplit=1,
            )[0].strip()
    if isinstance(entries, dict):
        return entries
    if not isinstance(entries, (list, tuple)) or not entries:
        return value

    # All source journals are newest-first, including the unified queue's
    # merged Work Note / Additional Comment timeline. One item means one item:
    # never retain a second entry merely because it has another category.
    return list(entries[:1])


def _percent(value: Any) -> float:
    """Parse worker percentages from either numeric or display-formatted data."""
    text = str(value or "").strip().replace(",", "")
    if text.endswith("%"):
        text = text[:-1].strip()
    try:
        return float(text or 0)
    except (TypeError, ValueError):
        return 0.0


def _integer(value: Any) -> int:
    """Parse tracker counters without letting UI placeholders break alerts."""
    text = str(value if value is not None else "").strip().replace(",", "")
    if not text or text in {"-", "—", "–"}:
        return 0
    try:
        return int(float(text))
    except (TypeError, ValueError):
        return 0


def _tier(value: int, levels: Iterable[int]) -> int | None:
    reached = [int(level) for level in levels if value >= int(level)]
    return max(reached) if reached else None


class CriticalAlertEngine:
    def __init__(self, state_path: str | Path, rules: dict | None = None):
        self.state_path = Path(state_path)
        self.rules = json.loads(json.dumps(DEFAULT_RULES))
        for name, values in (rules or {}).items():
            if name in self.rules and isinstance(values, dict):
                self.rules[name].update(values)
        self.state = self._load()

    def _load(self) -> dict:
        try:
            value = json.loads(self.state_path.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix="alerts-", suffix=".tmp", dir=self.state_path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self.state, handle, indent=2, default=str)
            os.replace(name, self.state_path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def evaluate(self, snapshot: dict[str, Any]) -> list[AlertEvent]:
        events: list[AlertEvent] = []
        self._status_changes(snapshot, events)
        self._incidents(snapshot, events)
        self._new_rows(snapshot, events)
        self._wvs(snapshot, events)
        self._workers(snapshot, events)
        self._cadadmin(snapshot, events)
        self._onr(snapshot, events)
        self._support(snapshot, events)
        self.state["evaluated_at"] = datetime.now(timezone.utc).isoformat()
        self._save()
        return events

    def _enabled(self, name: str) -> bool:
        return bool(self.rules.get(name, {}).get("enabled", False))

    def _status_changes(self, snapshot: dict, events: list[AlertEvent]) -> None:
        if "cases" not in snapshot and "incidents" not in snapshot:
            return
        # Command Center supplies Azure/PTC work items as cases and SNOW rows
        # as incidents.  They share the same lifecycle-change notification.
        case_rows = snapshot.get("cases", [])
        incident_rows = snapshot.get("incidents", [])
        rows = case_rows + incident_rows
        incident_row_ids = {id(row) for row in incident_rows}
        previous = self.state.get("case_statuses", {})
        # Dashboard fallbacks may deliberately expose an old CSV when Azure is
        # unavailable.  Such rows are useful for visibility, but must not
        # rewrite lifecycle state or generate a reverse/duplicate transition.
        authoritative = [r for r in rows if r.get("status_authoritative", True) is not False]
        current = {
            _identity(r, "source", "id", "number"): _text(r, "status", "state")
            for r in authoritative
        }
        changes = [
            _status_change_detail(
                row, previous[key], current[key], is_incident=id(row) in incident_row_ids,
            )
            for row in authoritative
            if (key := _identity(row, "source", "id", "number")) in previous
            and previous[key] != current[key]
            and _is_forward_status_change(previous[key], current[key])
        ]
        if self._enabled("case_status_changes") and changes:
            events.append(AlertEvent("case_status_changes", f"{len(changes)} tracker status change(s)", changes, len(changes)))
        retained = {
            _identity(row, "source", "id", "number"): previous.get(
                _identity(row, "source", "id", "number")
            )
            for row in rows if row.get("status_authoritative", True) is False
            and _identity(row, "source", "id", "number") in previous
        }
        accepted = {
            key: status for key, status in current.items()
            if key not in previous or _is_forward_status_change(previous[key], status)
        }
        rejected = {
            key: previous[key] for key, status in current.items()
            if key in previous and not _is_forward_status_change(previous[key], status)
        }
        self.state["case_statuses"] = {**accepted, **rejected, **retained}

    def _incidents(self, snapshot: dict, events: list[AlertEvent]) -> None:
        rows = snapshot.get("incidents", [])
        if self._enabled("incident_sla_breach"):
            limit = float(self.rules["incident_sla_breach"]["percent"])
            breached = [r for r in rows if float(r.get("sla_breach_percent") or 0) >= limit]
            if breached:
                events.append(AlertEvent("incident_sla_breach", f"{len(breached)} SLA-breached incident(s)", breached, len(breached), limit))
        if self._enabled("critical_incidents"):
            priorities = {str(x).lower().replace("priority", "").strip() for x in self.rules["critical_incidents"]["priorities"]}
            # On Hold is still an active incident state.  P1/P2 incidents are
            # commonly moved there while the support team waits for a vendor
            # or caller, and must remain visible as critical alerts.
            active_statuses = {"new", "in progress", "on hold", "open"}
            critical = [
                r for r in rows
                if _text(r, "priority").lower().replace("priority", "").strip() in priorities
                and _normalized_status(r) in active_statuses
            ]
            if critical:
                events.append(AlertEvent("critical_incidents", f"{len(critical)} Priority 1/2 incident(s)", critical, len(critical)))

    def _new_rows(self, snapshot: dict, events: list[AlertEvent]) -> None:
        specs = (
            ("prod_integration_failures", "integration_failures", ("source", "object", "failure_time"), "New PROD integration failure(s)"),
            ("esi_transactions", "esi_transactions", ("type", "dcn", "part", "reason"), "New failed/pending ESI transaction(s)"),
        )
        for rule, key, identity, title in specs:
            if key not in snapshot:
                continue
            rows = snapshot.get(key, [])
            if rule == "prod_integration_failures":
                sources = {x.upper() for x in self.rules[rule]["sources"]}
                rows = [r for r in rows if _text(r, "environment").upper() == "PROD" and _text(r, "source").upper() in sources]
            current = {_identity(row, *identity): row for row in rows if _identity(row, *identity)}
            previous = set(self.state.get(f"{key}_ids", []))
            new = [row for item, row in current.items() if item not in previous]
            if self._enabled(rule) and previous and new:
                events.append(AlertEvent(rule, title, new, len(new)))
            self.state[f"{key}_ids"] = list(current)

    def _wvs(self, snapshot: dict, events: list[AlertEvent]) -> None:
        if "ready_jobs" in snapshot:
            ready = _integer(snapshot.get("ready_jobs"))
            rule = self.rules["ready_jobs"]
            tier = _tier(ready, rule["levels"])
            marker = str(snapshot.get("ready_snapshot_marker") or "")
            last_alerted = _integer(self.state.get("ready_jobs_alerted"))
            worsened_since_email = bool(tier and (
                not last_alerted or ready > last_alerted
            ))
            if self._enabled("ready_jobs") and worsened_since_email:
                events.append(AlertEvent("ready_jobs", f"Ready jobs threshold breached at {ready}", snapshot.get("ready_job_details", []), ready, tier))
                self.state["ready_jobs_alerted"] = ready
            self.state["ready_jobs"] = ready
            if marker:
                self.state["ready_snapshot_marker"] = marker

        if "wvs_jobs" not in snapshot:
            return
        jobs = snapshot.get("wvs_jobs", [])
        streaks = self.state.get("executing_streaks", {})
        snapshot_markers = sorted({
            _text(row, "captured_at", "capture_timestamp")
            for row in jobs
            if _text(row, "captured_at", "capture_timestamp")
        })
        snapshot_marker = snapshot_markers[-1] if snapshot_markers else ""
        previous_marker = str(self.state.get("wvs_snapshot_marker") or "")
        # Alert evaluations may reuse a fresh (<60 minute) scraper result.
        # Re-evaluating that same capture is not another consecutive run.
        reused_snapshot = bool(snapshot_marker and snapshot_marker == previous_marker)
        # Migration guard: existing streak state predates snapshot markers.
        # Baseline it without incrementing or sending a stale alert.
        migrating_snapshot_state = bool(snapshot_marker and not previous_marker and streaks)
        current, stuck = {}, []
        for row in jobs:
            if _text(row, "status").upper() != "EXECUTING":
                continue
            key = _identity(row, "queue", "job", "part", "name")
            if reused_snapshot or migrating_snapshot_state:
                current[key] = _integer(streaks.get(key, 1))
            else:
                current[key] = _integer(streaks.get(key, 0)) + 1
            if (not reused_snapshot and not migrating_snapshot_state
                    and current[key] == _integer(self.rules["executing_jobs"]["consecutive_runs"])):
                stuck.append({**row, "consecutive_runs": current[key]})
        if self._enabled("executing_jobs") and stuck:
            events.append(AlertEvent("executing_jobs", f"{len(stuck)} job(s) executing in consecutive runs", stuck, len(stuck), self.rules["executing_jobs"]["consecutive_runs"]))
        self.state["executing_streaks"] = current
        if snapshot_marker:
            self.state["wvs_snapshot_marker"] = snapshot_marker

    def _workers(self, snapshot: dict, events: list[AlertEvent]) -> None:
        if "workers" not in snapshot and "authoring_apps" not in snapshot:
            return
        limit = float(self.rules["worker_failures"]["failed_percent"])
        workers = [
            {**r, "statistics_type": "Worker node"}
            for r in snapshot.get("workers", [])
            if _percent(r.get("failed_percent") or r.get("failed_pct")) >= limit
        ]
        applications = [
            {**r, "statistics_type": "Authoring application"}
            for r in snapshot.get("authoring_apps", [])
            if _percent(r.get("failed_percent") or r.get("failed_pct")) >= limit
        ]
        rows = applications + workers
        current = {}
        for row in rows:
            identity = _identity(
                row, "statistics_type", "authoring_application", "application",
                "worker", "worker_name", "name", "worker_type",
            )
            current[identity] = {
                "failed_percent": _percent(row.get("failed_percent") or row.get("failed_pct")),
                "failed": _integer(row.get("failed") or row.get("failure_count")),
                "total": _integer(row.get("total") or row.get("publishing_count")),
            }
        previous = self.state.get("worker_failure_alert", {})
        worsened = bool(rows) and (
            not previous
            or len(current) > len(previous)
            or any(
                key not in previous
                or values["failed_percent"] > _percent(previous[key].get("failed_percent"))
                or values["failed"] > _integer(previous[key].get("failed"))
                or values["total"] > _integer(previous[key].get("total"))
                for key, values in current.items()
            )
        )
        if self._enabled("worker_failures") and worsened:
            title = (
                f"{len(applications)} authoring application(s) and "
                f"{len(workers)} worker(s) at or above {limit:g}% failures"
            )
            events.append(AlertEvent("worker_failures", title, rows, len(rows), limit))
            # This is the last alert-worthy snapshot. Improvements deliberately
            # do not lower it, so a later partial recovery is not called worse.
            self.state["worker_failure_alert"] = current

    def _cadadmin(self, snapshot: dict, events: list[AlertEvent]) -> None:
        if "cadadmin_checkouts" not in snapshot and "cadadmin_count" not in snapshot:
            return
        rows = snapshot.get("cadadmin_checkouts", [])
        count = len(rows) if rows else _integer(snapshot.get("cadadmin_count"))
        tier, old = _tier(count, self.rules["cadadmin_checkouts"]["levels"]), self.state.get("cadadmin_tier")
        if self._enabled("cadadmin_checkouts") and tier and tier != old:
            events.append(AlertEvent("cadadmin_checkouts", f"Cadadmin checked-out count is {count}", rows, count, tier, "cadadmin_checkouts.xlsx"))
        self.state["cadadmin_tier"] = tier

    def _onr(self, snapshot: dict, events: list[AlertEvent]) -> None:
        if "onr_gap_days" not in snapshot:
            return
        days = float(snapshot.get("onr_gap_days") or 0)
        limit = float(self.rules["onr_gap"]["days"])
        if self._enabled("onr_gap") and days > limit:
            events.append(AlertEvent("onr_gap", f"ONR update gap is {days:g} days", snapshot.get("onr_details", []), days, limit))

    def _support(self, snapshot: dict, events: list[AlertEvent]) -> None:
        if "support_emails" not in snapshot:
            return
        limit = float(self.rules["aging_support_emails"]["days"])
        rows = [r for r in snapshot.get("support_emails", []) if float(r.get("age_days") or 0) > limit]
        current = {
            _identity(
                row, "id", "message_id", "entry_id", "store_id", "subject",
                "from", "sender", "name", "email", "received",
                "date_received", "received_time", "capture_timestamp",
            ): row
            for row in rows
            if _identity(
                row, "id", "message_id", "entry_id", "store_id", "subject",
                "from", "sender", "name", "email", "received",
                "date_received", "received_time", "capture_timestamp",
            )
        }
        previous = set(self.state.get("support_email_ids", []))
        newly_aging = [row for key, row in current.items() if key not in previous]
        if self._enabled("aging_support_emails") and previous and newly_aging:
            events.append(AlertEvent(
                "aging_support_emails",
                f"{len(newly_aging)} newly aging support email(s)",
                newly_aging, len(newly_aging), limit,
            ))
        self.state["support_email_ids"] = list(current)


def events_as_dicts(events: Iterable[AlertEvent]) -> list[dict[str, Any]]:
    return [asdict(event) for event in events]
