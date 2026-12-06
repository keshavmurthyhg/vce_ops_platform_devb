import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path

import pandas as pd

from operations_center.module.ops_center_incident_loader import (
    load_incident_tracker
)

import operations_center.module.ops_center_azure_loader as azure_loader

from operations_center.module.ops_user_stories_collector import (
    load_user_stories_tracker
)

from operations_center.module.ops_center_data_loader import (
    load_support_mails, load_integration_failures, parse_failure_time
)

from operations_center.module.ops_center_ptc_loader import (
    load_ptc_tracker
)

from common.config import PTC_CSV_PATH, TRACKER_USERS
from common.utils.links import get_archive_incident_url, get_url
from common.utils.parsers import format_tracker_date, clean_person_name, parse_mixed_date
from common.utils.preferences import load_preferences
from search.module.notes_parser import parse_note_entries


_INC_RE = re.compile(r"\bINC\d{6,}\b", re.IGNORECASE)
_PTC_CASE_RE = re.compile(r"\bC\d{6,}\b")
_AZURE_REF_RE = re.compile(r"\b(?:azure|ado|bug|user\s*story|work\s*item)\D{0,12}(\d{5,8})\b", re.IGNORECASE)
_REPLY_PREFIX_RE = re.compile(r"^(RE|FW|FWD)\s*:\s*", re.IGNORECASE)

# Every tracker (SNOW/Azure Bug/User Story/PTC) is sorted newest-first, then
# sliced to its own row cap before ever reaching the browser — so anything
# older than a cap's cutoff date is never visible, no matter what date-range
# filter is applied client-side. All of this is user-configurable via the
# Data Limits settings tab (see command_center_routes.py's preferences
# endpoints) so a growing team/tracker doesn't need a code change to adjust:
#   - row_caps: per-source row ceilings (0 = no limit). Note the "user_story"
#     cap can only ever narrow, not widen, past 500 — ops_user_stories_
#     collector.py (shared with Gantt/Operations Center) has its own hard
#     500-ID ceiling upstream of this.
#   - team_members: the roster every loader filters to (mirrors
#     common/config.py's TRACKER_USERS, which is itself now sourced from
#     this same preference via get_tracker_users() — see common/config.py).
#   - resolved_states / blocked_states / backlog_states: the status words
#     the Team Command Board buckets on (workload_service.py) and the Work
#     Queue table's "Active (default)" filter excludes (command_center.js).
#   - resolved_lookback_days: Team Board only — how far back the Resolved
#     column reaches before an old ticket drops off the board entirely.
CC_DEFAULTS = {
    "loading_experience": {
        "header": "Preparing your Command Center",
        "message": "Please don’t refresh this page or go back while the table is loading.",
        "bullets": [
            "Start with the KPI tiles. Select a tile to focus the work queue on the items that need attention.",
            "Select a KPI tile such as Critical Incidents or Integration Failures to apply its matching queue filter.",
            "KPI tiles summarize open work across connected systems so you can spot the areas needing attention first.",
            "Use the source buttons to focus on ServiceNow, Azure DevOps, Outlook, PTC, or Windchill work.",
            "Narrow the queue quickly. Use source, status, team member, and date filters together.",
            "The Active default includes open and blocked work while excluding items classified as resolved.",
            "Use the date selector for recent work, a specific month or year, or an exact custom date range.",
            "The Team default focuses the queue on your configured support roster; choose Everyone when you need the wider view.",
            "Open records from the table. Select an ID to view the source item in a new tab.",
            "Use Download Report to export the currently filtered work queue for sharing or offline analysis.",
            "Plan work on the Team Board. Switch tabs to review Backlog, Active, Blocked, and Resolved items.",
            "On the Team Board, older Backlog, Active, and Blocked cards appear first so long-waiting work is easier to spot.",
            "Select a Team Board card to review its owner, status, priority, created date, and age without leaving the page.",
        ],
        "slide_groups": [
            "KPI Overview", "KPI Overview", "KPI Overview",
            "Work Queue Table", "Work Queue Table", "Work Queue Table", "Work Queue Table", "Work Queue Table", "Work Queue Table",
            "Team Board", "Team Board", "Team Board",
        ],
        "slide_seconds": 12,
    },
    "row_caps": {
        "snow": 500,
        "azure_bug": 500,
        "user_story": 500,
        "ptc": 500,
    },
    "team_members": TRACKER_USERS,
    # "awai" (not "await"/"awaiting") deliberately matches both "Awaiting
    # AOM" and the "Awaiiting L3" (double-i) typo that shows up in real
    # Outlook category data — same reasoning as command_center.js's
    # OUTLOOK_ACTIVE_KEYWORDS. "completed"/"snow resolved"/"forwarded"
    # (matches "Forwarded to AOM Team", "...to GTT", "...to L1", "...to
    # other Group" all via one keyword) are Support Mail's real category
    # vocabulary for "done" — these are substring-matched against the
    # whole Categories bag-string (workload_service._bucket()), not
    # exact-matched like tracker statuses are.
    "resolved_states": ["resolved", "closed", "cancelled", "canceled", "done", "rejected",
                          "completed", "snow resolved", "forwarded"],
    "blocked_states": ["on hold", "awai", "waiting for"],
    "backlog_states": ["new"],
    # Per-source Active override — consulted by BOTH workload_service.py's
    # Team Board bucketing and command_center.js's Work Queue "Active
    # (default)" status filter (isActiveStatus()/computeQueueBucket()), so
    # the two mechanisms stay in sync instead of drifting (Outlook used to
    # have its own hardcoded OUTLOOK_ACTIVE_KEYWORDS, separate from the
    # Team Board's rule — now both read this same config). An empty list
    # for a source means "no override" — SNOW/ADO/PTC/Windchill fall back
    # to their existing default (not-explicitly-resolved/blocked/backlog =
    # Active for trackers; always-Backlog for Windchill's Integration
    # Failure rows, since PROD Failure has no real status vocabulary to
    # match against). Outlook needs a real default because its "status" is
    # a free-text Categories bag, not a clean single status word — matched
    # the same way resolved_states/blocked_states are for Support Mail
    # (substring, not exact). Deliberately just "action required", NOT
    # also "awai" — "awai" already lives in blocked_states above, and this
    # list is checked FIRST in _support_mail_bucket()/computeQueueBucket(),
    # so including it here would short-circuit "Awaiting ..." mail into
    # Active before the Blocked check ever runs, defeating the Team
    # Board's whole Active-vs-Blocked distinction. The Work Queue's binary
    # "Active (default)" filter doesn't need "awai" here either — it
    # already treats Blocked as "still open" (not Resolved), same as
    # Active.
    "active_states_by_source": {
        "SNOW": [],
        "ADO": [],
        "PTC": [],
        "Outlook": ["action required"],
        "Windchill": [],
    },
    "resolved_lookback_days": 90,
    "dashboard_data_ranges": {
        "incident": {"mode": "default", "kpi_days": 0, "mini_card_days": 0},
        "azure_bug": {"mode": "default", "kpi_days": 0, "mini_card_days": 0},
        "user_story": {"mode": "default", "kpi_days": 0, "mini_card_days": 0},
        "support": {"mode": "default", "kpi_days": 0, "mini_card_days": 0},
        "failure": {"mode": "default", "kpi_days": 7, "mini_card_days": 0},
        "ptc": {"mode": "default", "kpi_days": 0, "mini_card_days": 0},
    },
}

ACTIVE_STATES_SOURCES = ("SNOW", "ADO", "PTC", "Outlook", "Windchill")


def get_cc_preferences():
    return load_preferences("command_center", CC_DEFAULTS)


def get_row_cap(source_key):
    """0 (or any non-positive value) means "no limit"."""
    caps = get_cc_preferences().get("row_caps", {})
    cap = caps.get(source_key, CC_DEFAULTS["row_caps"].get(source_key, 500))
    try:
        return int(cap)
    except (TypeError, ValueError):
        return CC_DEFAULTS["row_caps"].get(source_key, 500)


def _cap_newest_first(items, cap, date_key="Created Date"):
    """Sort newest-first by date_key and keep only the newest `cap` rows.
    cap <= 0 means no limit — items are still returned newest-first so the
    default (unfiltered) queue order is consistent across every source."""
    if not items:
        return items

    items = sorted(
        items,
        key=lambda it: parse_mixed_date(it.get(date_key, "")) or pd.Timestamp.min,
        reverse=True,
    )

    if cap > 0:
        items = items[:cap]

    return items


def _extract_outlook_ref(subject):
    """Support mail has no ticket number of its own — pull the SNOW
    incident or PTC case number the email is actually about out of its
    subject line, falling back to a short keyword snippet when neither
    pattern is present."""

    subject = subject or ""

    m = _INC_RE.search(subject)
    if m:
        return m.group(0).upper()

    m = _PTC_CASE_RE.search(subject)
    if m:
        return m.group(0)

    m = _AZURE_REF_RE.search(subject)
    if m:
        return m.group(1)

    clean = _REPLY_PREFIX_RE.sub("", subject).strip()
    words = clean.split()
    snippet = " ".join(words[:4])
    return snippet[:40]


def _daily_date_key(value):
    """Return a stable calendar-day key for tracker date values."""
    parsed = parse_mixed_date(value)
    if parsed is not None and not pd.isna(parsed):
        return parsed.strftime("%Y-%m-%d")
    return str(value or "").strip().lower()


def _support_thread_key(row):
    """Identify one support-mail conversation on one calendar day.

    Outlook history can contain the same message once per collection run.
    Reply/forward prefixes do not make those repeated thread entries distinct
    for the Command Center's daily table view.
    """
    subject = str(row.get("title") or "").strip()
    while _REPLY_PREFIX_RE.match(subject):
        subject = _REPLY_PREFIX_RE.sub("", subject, count=1).strip()
    return (
        _daily_date_key(row.get("created")),
        " ".join(subject.casefold().split()),
        " ".join(str(row.get("communication_author") or row.get("owner") or "").casefold().split()),
    )


def deduplicate_support_mails_daily(rows):
    """Keep one instance of each support-mail thread per calendar day."""
    result, seen = [], set()
    for row in rows:
        if row.get("source") != "Outlook" or row.get("type") != "Support Mail":
            result.append(row)
            continue
        identity = _support_thread_key(row)
        if identity in seen:
            continue
        seen.add(identity)
        result.append(row)
    return result


def _row_url(source, type_, row_id):

    if not row_id:
        return None

    if source == "SNOW":
        return get_url("incident", row_id)
    if source == "ADO" and type_ == "Bug":
        return get_url("azure bug", row_id)
    if source == "ADO" and type_ == "User Story":
        return get_url("azure_vpa", row_id)
    if source == "PTC":
        return get_url("ptc case", row_id)
    if source == "Outlook":
        if _INC_RE.fullmatch(row_id):
            return get_url("incident", row_id)
        if _PTC_CASE_RE.fullmatch(row_id):
            return get_url("ptc case", row_id)

    return None


def _worknote_entries(item):
    """Merge real work notes/comments into a newest-first activity timeline."""
    entries = []
    for key, category in (
        ("Work Notes", "Work note"),
        ("Additional Comments", "Additional comment"),
    ):
        for entry in parse_note_entries(item.get(key, "")):
            entries.append({**entry, "category": category})

    def note_timestamp(entry):
        parsed = pd.to_datetime(entry.get("timestamp", ""), errors="coerce", dayfirst=True)
        return parsed if not pd.isna(parsed) else pd.Timestamp.min

    return sorted(entries, key=note_timestamp, reverse=True)


def _load_unified_queue_from_sources(include_all_history=False):
    """Build the shared queue.

    ``include_all_history`` bypasses the configurable display caps.  The
    browser needs the complete set because its date selector includes an
    actual All Time view; applying a cap here made older rows impossible to
    recover client-side.
    """

    queue = []
    incidents, bugs, stories = [], [], []

    try:
        incidents = load_incident_tracker()
        incidents = _cap_newest_first(incidents, 0 if include_all_history else get_row_cap("snow"))

        for item in incidents:

            row_id = item.get("Number", "")

            queue.append({
                "source": "SNOW",
                "type": "Incident",
                "id": row_id,
                "url": _row_url("SNOW", "Incident", row_id),
                "archive_url": get_archive_incident_url(row_id),
                "title": item.get("Description", ""),
                "owner": item.get("Assigned To", ""),
                "status": item.get("Status", ""),
                "priority": item.get("Priority", ""),
                "created": item.get("Created Date", ""),
                "created_by": item.get("Created By", ""),
                "status_authoritative": item.get("status_authoritative", True),
                "data_source": item.get("data_source", "unknown"),
                "work_notes": _worknote_entries(item)
            })
    except Exception:
        pass

    try:
        bugs = azure_loader.load_azure_tracker()
        bugs = _cap_newest_first(bugs, 0 if include_all_history else get_row_cap("azure_bug"))

        for item in bugs:

            row_id = item.get("Number", "")

            queue.append({
                "source": "ADO",
                "type": "Bug",
                "id": row_id,
                "url": _row_url("ADO", "Bug", row_id),
                "title": item.get("Description", ""),
                "owner": item.get("Assigned To", ""),
                "status": item.get("Status", ""),
                "priority": item.get("Priority", ""),
                "created": item.get("Created Date", "") or item.get("raw_created_date", ""),
                "created_by": item.get("Created By", ""),
                "work_notes": _worknote_entries(item)
            })
    except Exception:
        pass

    try:
        stories = load_user_stories_tracker()
        stories = _cap_newest_first(stories, 0 if include_all_history else get_row_cap("user_story"))

        for item in stories:

            row_id = item.get("Number", "")

            queue.append({
                "source": "ADO",
                "type": "User Story",
                "id": row_id,
                "url": _row_url("ADO", "User Story", row_id),
                "title": item.get("Description", ""),
                "owner": item.get("Assigned To", ""),
                "status": item.get("Status", ""),
                "priority": item.get("Priority", ""),
                "created": item.get("Created Date", "") or item.get("raw_created_date", ""),
                "created_by": item.get("Created By", ""),
                "work_notes": _worknote_entries(item)
            })
    except Exception:
        pass

    try:
        mails = load_support_mails(limit=0 if include_all_history else get_row_cap("support"))

        incident_owners = {
            str(item.get("Number") or "").strip().upper(): clean_person_name(item.get("Assigned To", ""))
            for item in (incidents or [])
        }
        azure_owners = {
            str(item.get("Number") or "").strip(): clean_person_name(item.get("Assigned To", ""))
            for item in [*(bugs or []), *(stories or [])]
        }
        azure_urls = {
            str(item.get("Number") or "").strip(): _row_url("ADO", "Bug", item.get("Number", ""))
            for item in (bugs or [])
        }
        azure_urls.update({
            str(item.get("Number") or "").strip(): _row_url("ADO", "User Story", item.get("Number", ""))
            for item in (stories or [])
        })
        ptc_owners = {}
        try:
            ptc_frame = pd.read_csv(PTC_CSV_PATH, dtype=str, encoding="utf-8-sig", low_memory=False).fillna("")
            ptc_frame.columns = ptc_frame.columns.astype(str).str.strip().str.lower()
            ptc_owners = {
                f"C{str(row.get('case number') or '').strip().lstrip('Cc')}": clean_person_name(row.get("case assignee", ""))
                for row in ptc_frame.to_dict(orient="records")
                if str(row.get("case number") or "").strip()
            }
        except Exception:
            pass

        for item in mails:

            received = item.get("Date Received", "")
            sender = clean_person_name(item.get("Name", ""))
            subject = item.get("Subject", "")
            row_id = _extract_outlook_ref(subject)
            normalized_id = str(row_id or "").strip()
            owner = (
                incident_owners.get(normalized_id.upper())
                or ptc_owners.get(normalized_id.upper())
                or azure_owners.get(normalized_id)
                or ""
            )
            sender_email = str(item.get("email") or "").strip().casefold()
            sender_key = sender.casefold()
            sent = (
                sender_key.startswith("support vce.windchill.2nd")
                or sender_email == "support.vce.windchill.2nd@volvo.com"
                or any(name in sender_key for name in ("pradnya", "surendra", "keshava", "ramesh"))
            )
            categories = str(item.get("Categories", "") or "").strip()
            category_key = categories.casefold()
            communication_state = (
                "sent" if sent else
                "received-action" if "action required" in category_key else
                "received-information" if "information" in category_key else
                "received-action"
            )
            parsed_received = parse_mixed_date(received)
            communication_timestamp = (
                parsed_received.strftime("%d-%b-%Y %H:%M")
                if parsed_received is not None and not pd.isna(parsed_received)
                else str(received or "").strip()
            )

            queue.append({
                "source": "Outlook",
                "type": "Support Mail",
                "id": row_id,
                "url": _row_url("Outlook", "Support Mail", row_id) or azure_urls.get(normalized_id),
                "title": subject,
                "owner": owner,
                "status": categories,
                "priority": "",
                "created": received,
                "created_by": sender,
                "communication_author": sender,
                "communication_direction": "Sent" if sent else "Received",
                "communication_state": communication_state,
                "communication_timestamp": communication_timestamp,
                "categories": [part.strip() for part in re.split(r"[,;]", categories) if part.strip()],
            })
    except Exception:
        pass

    try:
        # PROD-only, deliberately — non-PROD failures aren't alerted on
        # (see teams_notifier.py's THRESHOLDS comment) and have no reason to
        # sit on the Team Board. Every row here always lands in Backlog
        # (workload_service._bucket) since this data source has no resolved
        # signal of its own.
        failures = load_integration_failures(limit=0)

        for item in failures:

            if str(item.get("Environment", "")).strip().upper() != "PROD":
                continue

            row_id = item.get("Object Number", "") or item.get("Object", "")
            integration = item.get("Integration", "")
            error = item.get("Error Message", "") or item.get("Notes", "")

            # "Failure Time" comes in two different raw formats within the
            # same history file (see ops_center_data_loader.parse_failure_time's
            # docstring) — normalized to "YYYY-MM-DD HH:MM:SS" here so it
            # sorts and parses correctly everywhere `created` is consumed:
            # workload_service._age_days() (parse_mixed_date's SNOW branch
            # matches this exact shape) and command_center.js's
            # parseMixedDate() (its `^(\d{4})-(\d{2})-(\d{2})` regex).
            # Deliberately kept full-precision (not shortened to a bare
            # date) — this value also feeds board_override_service.board_key(),
            # and the same object can fail more than once on the same
            # calendar day; a day-only value would collide two distinct
            # failures onto the same override key. The Work Queue table's
            # date column display is formatted separately, client-side (see
            # formatQueueDate() in command_center.js) — that's the layer
            # that should be short, not this one. Left as the raw string if
            # unparseable, same fallback every other source already uses.
            parsed_failure_time = parse_failure_time(item.get("Failure Time", ""))
            created = (
                parsed_failure_time.strftime("%Y-%m-%d %H:%M:%S")
                if parsed_failure_time else item.get("Failure Time", "")
            )

            queue.append({
                "source": "Windchill",
                "type": "Integration Failure",
                "id": row_id,
                "url": None,
                "title": f"{integration}: {error}" if integration else error,
                "owner": item.get("Windchill Server", ""),
                "status": "PROD Failure",
                "priority": "",
                "created": created,
                "created_by": ""
            })
    except Exception:
        pass

    try:
        cases = load_ptc_tracker()
        cases = _cap_newest_first(cases, 0 if include_all_history else get_row_cap("ptc"))

        for item in cases:

            row_id = item.get("Number", "")

            queue.append({
                "source": "PTC",
                "type": "Case",
                "id": row_id,
                "url": _row_url("PTC", "Case", row_id),
                "title": item.get("Description", ""),
                "owner": item.get("Assigned To", ""),
                "status": item.get("Status", ""),
                "priority": item.get("Priority", ""),
                "created": item.get("Created Date", "") or item.get("raw_created_date", ""),
                "created_by": item.get("Created By", ""),
                "work_notes": _worknote_entries(item)
            })
    except Exception:
        pass

    return queue


# Command Center snapshot.  The UI used to execute every source loader on
# every request (including remote API loaders).  Keep one durable workbook in
# history instead: one sheet per tracker, plus a small metadata sheet used to
# detect local source-file changes.  A stale workbook is still returned
# immediately while a daemon thread refreshes it, so a collector write never
# turns the next page load into a long wait.
CC_HISTORY_WORKBOOK = Path("data") / "history" / "command_center_history.xlsx"
_CC_CACHE_LOCK = threading.RLock()
_CC_BUILD_LOCK = threading.Lock()
_CC_REFRESHING = False
_CC_MEMORY_ROWS = None
_CC_MEMORY_MTIME_NS = None
_CC_KNOWN_FINGERPRINT = None
_CC_MAX_AGE_SECONDS = 300
_CC_COLUMNS = (
    "source", "type", "id", "url", "archive_url", "title", "owner",
    "status", "priority", "created", "created_by", "status_authoritative",
    "data_source", "work_notes", "communication_author",
    "communication_direction", "communication_state",
    "communication_timestamp", "categories",
)
_CC_SHEETS = (
    ("SNOW_Incidents", "SNOW", "Incident"),
    ("ADO_Bugs", "ADO", "Bug"),
    ("ADO_User_Stories", "ADO", "User Story"),
    ("Outlook_Support", "Outlook", "Support Mail"),
    ("Windchill_Failures", "Windchill", "Integration Failure"),
    ("PTC_Cases", "PTC", "Case"),
)


def _cc_source_paths():
    """Files written by the six collectors that feed Command Center."""
    from common.config import AZURE_CSV_PATH, PTC_CSV_PATH, SNOW_EXCEL_PATH
    from operations_center.module.ops_user_stories_collector import US_CSV_PATH
    return (
        Path(SNOW_EXCEL_PATH), Path(AZURE_CSV_PATH), Path(US_CSV_PATH),
        Path("data/history/support_emails_history.csv"),
        Path("data/history/integration_failures_history.csv"),
        Path(PTC_CSV_PATH),
    )


def _cc_source_fingerprint():
    values = []
    for path in _cc_source_paths():
        try:
            stat = path.stat()
            values.append(f"{path.as_posix()}:{stat.st_mtime_ns}:{stat.st_size}")
        except OSError:
            values.append(f"{path.as_posix()}:missing")
    return "|".join(values)


def _cc_cell(value):
    if isinstance(value, (list, dict, tuple)):
        encoded = json.dumps(value, ensure_ascii=False, default=str)
        if len(encoded) <= 32767:
            return encoded
        # Excel cells have a hard 32,767-character limit.  Activity lists
        # are newest-first, so retain as many recent entries as fit while
        # keeping valid JSON that can be restored by the reader.
        if isinstance(value, (list, tuple)):
            kept = []
            for item in value:
                candidate = json.dumps([*kept, item], ensure_ascii=False, default=str)
                if len(candidate) > 32767:
                    break
                kept.append(item)
            return json.dumps(kept, ensure_ascii=False, default=str)
        return json.dumps({"truncated": True}, ensure_ascii=False)
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return ""
    return value


def _cc_restore_cell(column, value):
    if column not in {"work_notes", "categories"}:
        return "" if pd.isna(value) else value
    if pd.isna(value) or value == "":
        return []
    try:
        return json.loads(str(value))
    except (TypeError, ValueError, json.JSONDecodeError):
        return []


def refresh_cc_history_workbook():
    """Rebuild the workbook atomically from current tracker data."""
    global _CC_MEMORY_ROWS, _CC_MEMORY_MTIME_NS, _CC_KNOWN_FINGERPRINT
    with _CC_BUILD_LOCK:
        rows = _load_unified_queue_from_sources(include_all_history=True)
        fingerprint = _cc_source_fingerprint()
        CC_HISTORY_WORKBOOK.parent.mkdir(parents=True, exist_ok=True)
        temporary = CC_HISTORY_WORKBOOK.with_name(
            f"{CC_HISTORY_WORKBOOK.stem}.{os.getpid()}.tmp.xlsx"
        )
        try:
            with pd.ExcelWriter(temporary, engine="openpyxl") as writer:
                for sheet, source, row_type in _CC_SHEETS:
                    selected = [row for row in rows if row.get("source") == source and row.get("type") == row_type]
                    frame = pd.DataFrame(
                        [{column: _cc_cell(row.get(column, "")) for column in _CC_COLUMNS} for row in selected],
                        columns=_CC_COLUMNS,
                    )
                    frame.to_excel(writer, index=False, sheet_name=sheet)
                pd.DataFrame([{
                    "refreshed_at": datetime.now().isoformat(timespec="seconds"),
                    "source_fingerprint": fingerprint,
                    "row_count": len(rows),
                }]).to_excel(writer, index=False, sheet_name="_Metadata")
            os.replace(temporary, CC_HISTORY_WORKBOOK)
            stat = CC_HISTORY_WORKBOOK.stat()
            with _CC_CACHE_LOCK:
                _CC_MEMORY_ROWS = rows
                _CC_MEMORY_MTIME_NS = stat.st_mtime_ns
                _CC_KNOWN_FINGERPRINT = fingerprint
            return rows
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def _read_cc_history_workbook():
    global _CC_MEMORY_ROWS, _CC_MEMORY_MTIME_NS, _CC_KNOWN_FINGERPRINT
    stat = CC_HISTORY_WORKBOOK.stat()
    with _CC_CACHE_LOCK:
        if _CC_MEMORY_ROWS is not None and _CC_MEMORY_MTIME_NS == stat.st_mtime_ns:
            return list(_CC_MEMORY_ROWS)
    rows = []
    workbook = pd.ExcelFile(CC_HISTORY_WORKBOOK, engine="openpyxl")
    for sheet, _source, _row_type in _CC_SHEETS:
        frame = pd.read_excel(workbook, sheet_name=sheet, dtype=object).fillna("")
        for record in frame.to_dict(orient="records"):
            rows.append({column: _cc_restore_cell(column, record.get(column, "")) for column in _CC_COLUMNS})
    with _CC_CACHE_LOCK:
        _CC_MEMORY_ROWS = rows
        _CC_MEMORY_MTIME_NS = stat.st_mtime_ns
        try:
            metadata = pd.read_excel(workbook, sheet_name="_Metadata", dtype=str).fillna("")
            _CC_KNOWN_FINGERPRINT = metadata.iloc[0].get("source_fingerprint", "") if not metadata.empty else ""
        except (ValueError, KeyError, IndexError):
            _CC_KNOWN_FINGERPRINT = ""
    return list(rows)


def _cc_workbook_is_stale():
    try:
        workbook_stat = CC_HISTORY_WORKBOOK.stat()
        if datetime.now().timestamp() - workbook_stat.st_mtime > _CC_MAX_AGE_SECONDS:
            return True
        with _CC_CACHE_LOCK:
            saved = _CC_KNOWN_FINGERPRINT
        if saved is None:
            metadata = pd.read_excel(CC_HISTORY_WORKBOOK, sheet_name="_Metadata", dtype=str).fillna("")
            saved = metadata.iloc[0].get("source_fingerprint", "") if not metadata.empty else ""
        return saved != _cc_source_fingerprint()
    except (OSError, ValueError, KeyError, IndexError):
        return True


def _refresh_cc_history_in_background():
    global _CC_REFRESHING
    with _CC_CACHE_LOCK:
        if _CC_REFRESHING:
            return
        _CC_REFRESHING = True

    def run():
        global _CC_REFRESHING
        try:
            refresh_cc_history_workbook()
        except Exception as exc:
            print(f"Command Center history refresh failed: {exc}")
        finally:
            with _CC_CACHE_LOCK:
                _CC_REFRESHING = False

    threading.Thread(target=run, name="command-center-history-refresh", daemon=True).start()


def _apply_cc_row_caps(rows, include_all_history):
    if include_all_history:
        return rows
    result = []
    cap_keys = {
        ("SNOW", "Incident"): "snow", ("ADO", "Bug"): "azure_bug",
        ("ADO", "User Story"): "user_story", ("Outlook", "Support Mail"): "support",
        ("PTC", "Case"): "ptc",
    }
    for _sheet, source, row_type in _CC_SHEETS:
        selected = [row for row in rows if row.get("source") == source and row.get("type") == row_type]
        key = cap_keys.get((source, row_type))
        result.extend(_cap_newest_first(selected, get_row_cap(key), date_key="created") if key else selected)
    return result


def get_unified_queue(include_all_history=False):
    """Read the fast Command Center workbook and refresh it on source change."""
    if not CC_HISTORY_WORKBOOK.exists():
        rows = refresh_cc_history_workbook()
    else:
        try:
            rows = _read_cc_history_workbook()
        except Exception:
            rows = refresh_cc_history_workbook()
        if _cc_workbook_is_stale():
            _refresh_cc_history_in_background()
    return _apply_cc_row_caps(rows, include_all_history)
