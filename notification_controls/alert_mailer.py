"""Outlook delivery for central alerts, including generated Excel files."""
import tempfile
from pathlib import Path

import pythoncom
import win32com.client

from notification_controls.alert_attachments import rows_to_excel
from notification_controls.settings import recipients_for


def send_alert(subject, html, events, notification_type):
    from notification_controls.delivery_monitor import create_delivery, update_delivery
    recipients = recipients_for(notification_type)
    if not recipients:
        return {"success": False, "message": "No enabled recipients for this alert."}
    failures = []
    with tempfile.TemporaryDirectory(prefix="ops-central-alert-") as folder:
        event_attachments = {}
        for event in events:
            attachments = []
            for supplied in getattr(event, "attachment_paths", ()):
                path = Path(supplied)
                if path.is_file():
                    attachments.append(path)
            if event.attachment_name and event.details:
                path = Path(folder) / event.attachment_name
                path.write_bytes(rows_to_excel(event.details, event.title).getvalue())
                attachments.append(path)
            event_attachments[event.rule] = attachments
        pythoncom.CoInitialize()
        try:
            outlook = win32com.client.Dispatch("Outlook.Application")
            for recipient in recipients:
                selected_events = [event for event in events if recipient in recipients_for(notification_type, event.rule)]
                if not selected_events:
                    continue
                recipient_subject, recipient_html = subject, html
                if len(selected_events) != len(events):
                    from notification_controls.alert_runner import _render
                    tracker = "windchill" if notification_type == "windchill_alert" else "operations" if notification_type in {"support_alert", "failure_alert"} else "command_center"
                    recipient_subject, recipient_html = _render(selected_events, tracker=tracker)
                attachments = [path for event in selected_events for path in event_attachments.get(event.rule, ())]
                delivery = create_delivery(recipient=recipient, subject=recipient_subject, notification_type=notification_type,
                                           source="central_alert")
                try:
                    update_delivery(delivery["id"], "sending", stage="CreateItem")
                    mail = outlook.CreateItem(0)
                    mail.To = recipient
                    mail.Subject = recipient_subject
                    mail.HTMLBody = recipient_html
                    for path in attachments:
                        mail.Attachments.Add(str(path.resolve()))
                    mail.Send()
                    update_delivery(delivery["id"], "submitted", stage="Outlook Outbox")
                except Exception as exc:
                    update_delivery(delivery["id"], "failed", stage="Outlook Send", error=exc)
                    failures.append(recipient)
        finally:
            pythoncom.CoUninitialize()
    return {"success": not failures, "message": "Sent central alert." if not failures else "Failed: " + ", ".join(failures)}
