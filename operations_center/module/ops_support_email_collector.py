import pythoncom
import re
import win32com.client
from windchill_monitoring.module.data_logger import append_to_historical_log
from common.utils.date_presets import resolve_date_range

try:
    from common.logger import setup_logger
    log = setup_logger("operations_center")
except Exception:
    import logging
    log = logging.getLogger("operations_center")


def _latest_reply_has_approval(body):
    """Check only the newest reply block, excluding quoted mail history."""
    text = str(body or "")
    newest = re.split(
        r"(?:\r?\n){1,2}(?:From:|Sent:|-----Original Message-----)",
        text,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    return bool(re.search(r"\bapproved\b", newest, flags=re.IGNORECASE))


def _resolve_smtp_address(msg):
    """msg.SenderEmailAddress is a usable SMTP address for external senders,
    but for internal Exchange senders it's an X.500 DN (e.g.
    "/O=EXCHANGELABS/OU=..."), which is useless in a mailto: link. Resolve
    those through the Exchange user object to get a real SMTP address."""
    try:
        if str(msg.SenderEmailType) == "EX":
            return str(msg.Sender.GetExchangeUser().PrimarySmtpAddress or "")
        return str(msg.SenderEmailAddress or "")
    except Exception:
        return ""


def get_support_emails(limit=500, date_range_preset="none"):
    pythoncom.CoInitialize()
    try:
        outlook = win32com.client.Dispatch("Outlook.Application").GetNamespace("MAPI")
        mailbox = outlook.Folders["Support vce.windchill.2nd"]
        inbox = mailbox.Folders["Inbox"]
    except Exception as e:
        log.error(f"Support email collection: Outlook connection failed: {e}", exc_info=True)
        raise

    messages = inbox.Items
    messages.Sort("[ReceivedTime]", True)

    # "none" preserves the original behavior: most-recent-`limit` regardless
    # of date. Any other preset also bounds the window — since messages are
    # sorted newest-first, items newer than the window are skipped (not
    # broken on, since they still precede the window) and hitting an item
    # older than the window means everything after it is too, so we stop.
    from_date = to_date = None
    if date_range_preset and date_range_preset != "none":
        from_date, to_date = resolve_date_range(date_range_preset)

    rows = []
    skipped = 0
    count = 0
    for msg in messages:
        try:
            msg_date = msg.ReceivedTime.date()
            if from_date is not None:
                if to_date is not None and msg_date > to_date:
                    continue
                if msg_date < from_date:
                    break
            importance = {0: "Low", 1: "Normal", 2: "High"}.get(msg.Importance, "Normal")
            rows.append({
                "date_received": msg.ReceivedTime.strftime("%Y-%m-%d %H:%M:%S"),
                "name": str(msg.SenderName),
                "email": _resolve_smtp_address(msg),
                "subject": str(msg.Subject),
                "importance": importance,
                "category": str(msg.Categories or ""),
                # Store the derived signal, not the potentially sensitive or
                # very large message body. Quoted history is excluded.
                "latest_reply_approved": _latest_reply_has_approval(msg.Body),
                "entry_id": str(msg.EntryID),
                "store_id": str(inbox.StoreID)
            })
            count += 1
            if count >= limit:
                break
        except Exception as e:
            skipped += 1
            log.warning(f"Support email collection: skipped one message: {e}")
            continue

    if skipped:
        log.warning(f"Support email collection: skipped {skipped} unparsable messages")

    if rows:
        append_to_historical_log("support_emails", rows)

    log.info(f"Support email collection: {len(rows)} rows collected (limit={limit}, date_range_preset={date_range_preset})")
    return rows
