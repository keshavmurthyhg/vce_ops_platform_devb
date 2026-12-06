"""Run both WVS job summary scrapers and optionally email the full result."""
from __future__ import annotations

import json
import sys

from command_center.module.executing_jobs_scraper import scrape_executing_jobs_summary
from command_center.module.ready_jobs_scraper import scrape_ready_jobs_summary
from notification_controls.alert_mailer import send_alert
from notification_controls.alert_runner import AlertEvent, _render, load_rules


def run(send: bool = True) -> dict:
    ready = scrape_ready_jobs_summary()
    executing = scrape_executing_jobs_summary()
    ready_counts = {
        row["application"]: row["ready_jobs"] for row in ready["details"]
    }
    executing_counts = {
        row["application"]: row["executing_jobs"] for row in executing["details"]
    }
    # Preserve every queue returned by either scraper, including admin-managed
    # queues, instead of restricting the KPI to the built-in default list.
    applications = list(ready_counts)
    applications.extend(name for name in executing_counts if name not in applications)
    combined = [{
        "application": application,
        "ready_jobs": ready_counts.get(application, 0),
        "executing_jobs": executing_counts.get(application, 0),
    } for application in applications]
    # Alerts and KPI reporting use the same per-queue totals as the dashboard;
    # the standalone Windchill header count is deliberately not authoritative.
    ready_total = sum(int(row["ready_jobs"] or 0) for row in combined)
    executing_total = sum(int(row["executing_jobs"] or 0) for row in combined)

    rules = load_rules()
    ready_levels = [int(value) for value in rules["ready_jobs"].get("levels", [])]
    reached = [level for level in ready_levels if ready_total >= level]
    ready_threshold = max(reached) if reached else (
        min(ready_levels) if ready_levels else None
    )
    events = [
        AlertEvent(
            "ready_jobs", f"Ready jobs count is {ready_total}", combined,
            ready_total, ready_threshold,
        ),
        AlertEvent(
            "executing_jobs", f"Executing jobs count is {executing_total}", [],
            executing_total, None,
        ),
    ]
    mail = {"success": True, "message": "Email not requested."}
    if send:
        subject, body = _render(events)
        mail = send_alert(subject, body, events, "windchill_alert")
    return {
        "ready": ready,
        "executing": executing,
        "combined": combined,
        "mail": mail,
    }


if __name__ == "__main__":
    result = run(send="--no-email" not in sys.argv)
    print("COMPLETE_AUTOMATION_RESULT=" + json.dumps(result, default=str))
