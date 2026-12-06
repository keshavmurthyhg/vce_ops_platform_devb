"""Durable, process-safe telemetry for email submissions.

Outlook's ``Send`` call confirms submission to the local Outbox, not final
mailbox delivery.  Records therefore use the precise ``submitted`` state.
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DELIVERY_DIR = ROOT / "data" / "email_delivery"
TERMINAL = {"submitted", "failed"}


def _now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _path(delivery_id):
    safe = re.sub(r"[^a-zA-Z0-9_-]", "", str(delivery_id))
    return DELIVERY_DIR / f"{safe}.json"


def _write(record):
    DELIVERY_DIR.mkdir(parents=True, exist_ok=True)
    target = _path(record["id"])
    temporary = target.with_suffix(f".{os.getpid()}.{time.time_ns()}.tmp")
    temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(target)
    return dict(record)


def classify_failure(error, stage=""):
    """Turn low-level COM errors into an operator-friendly cause and fix."""
    text = f"{stage} {error}".casefold()
    if "coinitialize" in text or "coinitialized" in text:
        return "Outlook COM initialization failed", "Run the service in an interactive Windows user session and restart the notification worker."
    if "class not registered" in text or "invalid class string" in text or "dispatch" in text:
        return "Outlook desktop is unavailable", "Install/configure classic Outlook, sign in to the sending mailbox, and start Outlook once."
    if "logon" in text or "profile" in text or "0x80040111" in text:
        return "No usable Outlook profile", "Open classic Outlook as the service user and complete mailbox profile sign-in."
    if "recipient" in text or "resolve" in text or "0x8004010f" in text:
        return "Recipient could not be resolved", "Correct the email address or verify it in the Outlook address book, then resend."
    if "attachment" in text or "attach " in text or "path" in text or "file" in text:
        return "Attachment could not be added", "Verify the attachment still exists and the service account can read it, then resend."
    if "access denied" in text or "permission" in text or "0x80070005" in text:
        return "Outlook access was denied", "Allow programmatic Outlook access and confirm the Windows user can send from this mailbox."
    if "network" in text or "offline" in text or "server unavailable" in text:
        return "Outlook is offline", "Restore network connectivity, take Outlook out of Work Offline mode, and resend."
    return "Outlook submission failed", "Open Outlook and check the signed-in profile and Outbox; retry after resolving the displayed error."


def create_delivery(*, recipient, subject, notification_type="email", source="notification_controls", job_id=None):
    delivery_id = f"mail-{time.time_ns():x}-{uuid.uuid4().hex[:8]}"
    now = _now()
    return _write({
        "id": delivery_id, "job_id": job_id, "notification_type": notification_type,
        "source": source, "recipient": str(recipient), "subject": str(subject),
        "status": "queued", "stage": "queued", "created_at": now,
        "updated_at": now, "submitted_at": None, "error": None,
        "failure_cause": None, "recommended_fix": None,
    })


def update_delivery(delivery_id, status, *, stage=None, error=None):
    target = _path(delivery_id)
    try:
        record = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    record.update(status=status, stage=stage or status, updated_at=_now())
    if status == "submitted":
        record["submitted_at"] = record["updated_at"]
    if status == "failed":
        cause, fix = classify_failure(error or "", stage or "")
        record.update(error=str(error or "Unknown error"), failure_cause=cause, recommended_fix=fix)
    return _write(record)


def list_deliveries(*, limit=200, status=None):
    try:
        paths = sorted(DELIVERY_DIR.glob("mail-*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    except OSError:
        paths = []
    all_records = []
    for path in paths:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        all_records.append(record)
        if len(all_records) >= 1000:
            break
    records = [item for item in all_records if not status or item.get("status") == status]
    records = records[:max(1, min(int(limit), 1000))]
    counts = {key: 0 for key in ("queued", "sending", "submitted", "failed")}
    for record in all_records:
        state = record.get("status")
        if state in counts:
            counts[state] += 1
    counts["pipeline"] = counts["queued"] + counts["sending"]
    return {"records": records, "counts": counts}
