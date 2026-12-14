"""CLI for previewing, refreshing and sending the isolated daily digest."""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import threading
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Windows Task Scheduler commonly gives Python a legacy cp1252 console. Some
# existing collectors print Unicode arrows/status glyphs; without this guard a
# harmless progress message can abort the live scrape before any data is read.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from command_center.daily_digest.report import (
    IST,
    apply_digest_changes,
    build_digest,
    build_digest_change_snapshot,
    collect_digest_data,
    write_daily_attachment,
)
from common.utils.teams_notifier import DEFAULT_RECIPIENT
from common.utils.report_naming import report_filename
from common.logger import setup_logger
from common.output_paths import module_output_dir


OUTPUT_DIR = module_output_dir("command_center", "daily_digest")
CHANGE_SNAPSHOT_PATH = OUTPUT_DIR / "last_sent_digest_snapshot.json"
ASSET_DIR = PROJECT_ROOT / "command_center" / "daily_digest" / "assets"
# Only these images contain meaningful animation.  The old card/table corner
# GIFs are no longer referenced by the report, so attaching every digest GIF
# needlessly exposed them in Outlook's attachment tray.
ANIMATED_ASSET_NAMES = (
    "digest-change-pointer.gif",
    "digest-switch-new-outlook.gif",
)
OUTLOOK_ASSET_PATHS = tuple(ASSET_DIR / name for name in ANIMATED_ASSET_NAMES)
log = setup_logger("command_center")


def outlook_asset_attachments(include_switch=True):
    """Return every digest image with the CID used by the generated HTML."""
    return [
        (asset_path, asset_path.stem) for asset_path in OUTLOOK_ASSET_PATHS
        if include_switch or asset_path.name != "digest-switch-new-outlook.gif"
    ]


def inline_digest_assets(html_body):
    """Make CID images self-contained for HTTP/browser previews."""
    rendered = html_body
    for asset_path in OUTLOOK_ASSET_PATHS:
        encoded = base64.b64encode(asset_path.read_bytes()).decode("ascii")
        rendered = rendered.replace(
            f"cid:{asset_path.stem}", f"data:image/gif;base64,{encoded}"
        )
    return rendered


def _load_change_snapshot():
    try:
        return json.loads(CHANGE_SNAPSHOT_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError, TypeError):
        return None


def _save_change_snapshot(snapshot):
    temporary = CHANGE_SNAPSHOT_PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary.replace(CHANGE_SNAPSHOT_PATH)


def refresh_real_data():
    """Refresh OPS and WM sources before building a sendable report."""
    results = {}
    from operations_center.module.ops_scheduler import run_now as run_ops
    from windchill_monitoring.module.wm_scheduler import run_now as run_wm

    try:
        results["ops"] = run_ops()
    except Exception as exc:
        results["ops"] = {"ok": False, "error": str(exc)}
    try:
        results["wm"] = run_wm()
    except Exception as exc:
        results["wm"] = {"ok": False, "error": str(exc)}
    return results


def refresh_failures(results):
    """Return required collectors that did not produce genuinely fresh data."""
    failures = []
    ops = results.get("ops", {})
    if not ops.get("ok"):
        failures.append("OPS refresh")
    for key, value in (ops.get("results") or {}).items():
        if not value.get("success"):
            failures.append(f"OPS {key}")

    wm = results.get("wm", {})
    if not wm.get("ok"):
        failures.append("WM refresh")
    for key in ("transactions", "wvs", "worker_stats", "cadadmin"):
        value = (wm.get("results") or {}).get(key, {})
        if not value.get("success"):
            failures.append(f"WM {key}")
    return failures


def send_outlook(subject, html_body, recipient, attachments=(), notification_type="outlook_message", job_id=None,
                 source="outlook_digest"):
    import pythoncom
    import win32com.client
    from notification_controls.delivery_monitor import create_delivery, update_delivery

    stage = "CoInitialize"
    delivery = create_delivery(recipient=recipient, subject=subject, notification_type=notification_type,
                               source=source, job_id=job_id)
    log.info(
        "Digest Outlook send starting: pid=%s thread=%s user=%s session=%s python=%s recipient=%s attachments=%s",
        os.getpid(), threading.get_ident(), os.environ.get("USERNAME", "unknown"),
        os.environ.get("SESSIONNAME", "unknown"), sys.executable, recipient, len(attachments),
    )
    initialized = False
    try:
        pythoncom.CoInitialize()
        initialized = True
        update_delivery(delivery["id"], "sending", stage=stage)
        stage = "Dispatch Outlook.Application"
        log.info("Digest Outlook stage: %s", stage)
        outlook = win32com.client.Dispatch("Outlook.Application")
        stage = "CreateItem"
        log.info("Digest Outlook attached: version=%s", getattr(outlook, "Version", "unknown"))
        mail = outlook.CreateItem(0)
        stage = "populate message"
        mail.To = recipient
        mail.Subject = subject
        mail.HTMLBody = html_body
        for attachment in attachments:
            path, content_id = attachment if isinstance(attachment, tuple) else (attachment, None)
            stage = f"attach {Path(path).name}"
            outlook_attachment = mail.Attachments.Add(str(Path(path).resolve()))
            if content_id:
                accessor = outlook_attachment.PropertyAccessor
                accessor.SetProperty("http://schemas.microsoft.com/mapi/proptag/0x3712001F", content_id)
                accessor.SetProperty("http://schemas.microsoft.com/mapi/proptag/0x370E001F", "image/gif")
                accessor.SetProperty("http://schemas.microsoft.com/mapi/proptag/0x7FFE000B", True)
        stage = "Send"
        log.info("Digest Outlook stage: %s", stage)
        mail.Send()
        update_delivery(delivery["id"], "submitted", stage="Outlook Outbox")
        return {"success": True, "message": f"Submitted via Outlook to {recipient}", "delivery_id": delivery["id"]}
    except Exception as exc:
        hresult = getattr(exc, "hresult", None)
        log.error("Digest Outlook failed at %s: hresult=%s error=%r", stage, hresult, exc, exc_info=True)
        update_delivery(delivery["id"], "failed", stage=stage, error=exc)
        return {"success": False, "message": str(exc), "stage": stage, "hresult": hresult, "delivery_id": delivery["id"]}
    finally:
        if initialized:
            pythoncom.CoUninitialize()


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--period", choices=("morning", "afternoon"), required=True)
    parser.add_argument("--send", action="store_true", help="Send after rendering; default is preview only.")
    parser.add_argument("--recipient", default=DEFAULT_RECIPIENT)
    parser.add_argument("--skip-refresh", action="store_true", help="Use persisted data; intended for preview/tests only.")
    args = parser.parse_args(argv)

    now = datetime.now(IST)
    if now.weekday() >= 5:
        print(json.dumps({"success": True, "skipped": True, "message": "Weekend - no digest sent."}))
        return 0

    refresh = {"skipped": True}
    failures = []
    if not args.skip_refresh:
        from command_center.daily_digest.morning_refresh import prepare_recent_data
        refresh = prepare_recent_data(now=now, max_age_minutes=60)
        failures = refresh.get("failures") or (
            [] if refresh.get("ok") else [refresh.get("error", "Digest freshness check")]
        )

    data = collect_digest_data(args.period, now=now)
    apply_digest_changes(data, _load_change_snapshot())
    current_change_snapshot = build_digest_change_snapshot(data)
    from notification_controls.settings import load_settings
    digest_settings = load_settings()["alerts"]["command_daily_digest"]
    show_switch = digest_settings.get("show_outlook_switch_animation", True)
    digest = build_digest(data, show_outlook_switch=show_switch)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    html_path = OUTPUT_DIR / f"daily_digest_{args.period}.html"
    preview_html = digest["html"]
    for asset_path in OUTLOOK_ASSET_PATHS:
        preview_asset = OUTPUT_DIR / asset_path.name
        preview_asset.write_bytes(asset_path.read_bytes())
        preview_html = preview_html.replace(f"cid:{asset_path.stem}", asset_path.name)
    html_path.write_text(preview_html, encoding="utf-8")
    report_attachment = write_daily_attachment(
        data, OUTPUT_DIR / report_filename("command_center_daily_report", "xlsx", now)
    )
    result = {
        "success": not failures,
        "preview": str(html_path),
        "report_attachment": str(report_attachment),
        "refresh": refresh,
        "freshness_failures": failures,
    }
    if args.send:
        if args.period == "morning" and datetime.now(IST).time() >= datetime.strptime("06:30", "%H:%M").time():
            failures.append("06:30 IST morning send deadline passed")
        if failures:
            result["send"] = {
                "success": False,
                "message": "Not sent: required live collectors failed: " + ", ".join(failures),
            }
        else:
            job_log_attachments = []
            if args.period == "morning":
                from command_center.daily_digest.job_log_attachments import (
                    collect_morning_digest_job_logs,
                )
                job_log_attachments = collect_morning_digest_job_logs(data)
            attachments = [
                report_attachment, *job_log_attachments,
                *outlook_asset_attachments(include_switch=show_switch),
            ]
            result["send"] = send_outlook(digest["subject"], digest["html"], args.recipient, attachments)
            result["success"] = result["send"]["success"]
            if result["send"]["success"]:
                _save_change_snapshot(current_change_snapshot)
    print(json.dumps(result, indent=2, default=str))
    return 0 if result["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
