import pythoncom
import win32com.client
import re
from operations_center.module.ops_server_mapping import SERVER_MAP
from windchill_monitoring.module.data_logger import append_to_historical_log
from common.utils.date_presets import resolve_date_range

try:
    from common.logger import setup_logger
    log = setup_logger("operations_center")
except Exception:
    import logging
    log = logging.getLogger("operations_center")


def extract_environment(subject):
    subject = subject.upper()
    for env in ["PROD", "TEST", "TESTB", "QA", "DEVA", "DEVB"]:
        if f"[{env}]" in subject:
            return env
    return ""

def extract_server(body):
    match = re.search(r"Windchill Server:\s*(.+)", body, re.IGNORECASE)
    return match.group(1).strip() if match else ""

def get_environment_from_server(server):
    return SERVER_MAP.get(server.lower(), "UNKNOWN")

def shorten_server(server):
    return server.replace(".got.volvo.net", "").strip()

def extract_object_number(body):
    # (.+) used to be greedy to end-of-line, so an email body formatted like
    # "Object Number: 54523319, COTS components, Aurora, VAS, 05.2" (number
    # followed by name/project/group/version on the same line) captured the
    # whole trailing line instead of just the number — which is what a user
    # then had copied to their clipboard when clicking "Open in Windchill"
    # (see Gantt/Operations Center, which both source this field from here).
    # [^\s,]+ stops at the first whitespace or comma, correctly keeping a
    # bare number or a number+extension token (e.g. "54523319.CATPart")
    # while dropping anything appended after a comma or space.
    patterns = [r"Object Number:\s*([^\s,]+)", r"Part Number:\s*([^\s,]+)", r"QSS Object Number:\s*([^\s,]+)"]
    for pattern in patterns:
        match = re.search(pattern, body, re.IGNORECASE)
        if match:
            return match.group(1).strip()
    return ""

def extract_error_message(body):
    match = re.search(r"Error Message:\s*(.+?)(?:Windchill Server:|$)", body, re.IGNORECASE | re.DOTALL)
    return match.group(1).replace("\n", " ").strip() if match else ""

def extract_integration_type(subject):
    match = re.search(r"for\s+([A-Z0-9_-]+)", str(subject), re.IGNORECASE)
    return match.group(1).upper() if match else ""

def get_integration_failures(limit=500, date_range_preset="none"):
    pythoncom.CoInitialize()
    try:
        outlook = win32com.client.Dispatch("Outlook.Application").GetNamespace("MAPI")
        mailbox = outlook.Folders["keshavamurthy.hg@consultant.volvo.com"]
        inbox = mailbox.Folders["Inbox"]
        failure_folder = inbox.Folders["Integration Failure"]
    except Exception as e:
        log.error(f"Integration failure collection: Outlook connection failed: {e}", exc_info=True)
        raise

    messages = failure_folder.Items
    messages.Sort("[ReceivedTime]", True)

    # "none" preserves the original behavior: most-recent-`limit` regardless
    # of date. See get_support_emails() for why newer-than-window items are
    # skipped (continue) rather than treated as a stop condition.
    from_date = to_date = None
    if date_range_preset and date_range_preset != "none":
        from_date, to_date = resolve_date_range(date_range_preset)

    rows = []
    skipped = 0
    unknown_env = 0
    count = 0
    for msg in messages:
        try:
            msg_date = msg.ReceivedTime.date()
            if from_date is not None:
                if to_date is not None and msg_date > to_date:
                    continue
                if msg_date < from_date:
                    break
            body = str(msg.Body)
            server = extract_server(body)
            environment = extract_environment(msg.Subject) or get_environment_from_server(server.lower())
            if environment == "UNKNOWN":
                unknown_env += 1

            rows.append({
                "Failure Time": msg.ReceivedTime.strftime("%Y-%m-%d %H:%M:%S"),
                "Integration": extract_integration_type(msg.Subject),
                "Subject": str(msg.Subject),
                "Object Number": extract_object_number(body),
                "Error Message": extract_error_message(body),
                "Environment": environment,
                "Windchill Server": shorten_server(server),
            })
            count += 1
            if count >= limit:
                break
        except Exception as e:
            skipped += 1
            log.warning(f"Integration failure collection: skipped one message: {e}")
            continue

    if skipped:
        log.warning(f"Integration failure collection: skipped {skipped} unparsable messages")
    if unknown_env:
        log.warning(f"Integration failure collection: {unknown_env} rows resolved to UNKNOWN "
                     f"environment — check Settings -> Server Mapping for missing servers")

    # Send harvested payload to historical reports — but only rows not
    # already logged. The Outlook "Integration Failure" folder isn't
    # cleared/archived after processing, so every run re-reads the same
    # still-present messages; appending unconditionally (the old behavior)
    # turned a few hundred real failures into 147,500+ duplicate history
    # rows over time. Same (Failure Time, Object Number, Integration) key
    # ops_center_data_loader.load_integration_failures() dedupes on.
    if rows:
        try:
            from operations_center.module.ops_center_data_loader import (
                load_integration_failures, parse_failure_time
            )

            def _key(r):
                parsed = parse_failure_time(r.get("Failure Time", ""))
                ft = parsed.strftime("%Y-%m-%d %H:%M") if parsed else str(r.get("Failure Time", "")).strip()
                return (ft, str(r.get("Object Number", "")).strip(), str(r.get("Integration", "")).strip())

            existing_keys = {_key(r) for r in load_integration_failures(limit=0)}
        except Exception as e:
            log.warning(f"Integration failure collection: could not load existing history for dedup, "
                        f"appending unfiltered this run: {e}")
            existing_keys = set()
            _key = None

        new_rows = [r for r in rows if _key is None or _key(r) not in existing_keys]
        if new_rows:
            appended = append_to_historical_log("integration_failures", new_rows)
            if appended:
                from operations_center.module.ops_center_data_loader import (
                    update_integration_failure_cache,
                )
                update_integration_failure_cache(new_rows)
        log.info(f"Integration failure collection: {len(new_rows)} new row(s) appended "
                 f"({len(rows) - len(new_rows)} already in history, skipped)")

    log.info(f"Integration failure collection: {len(rows)} rows collected (limit={limit}, date_range_preset={date_range_preset})")
    return rows
