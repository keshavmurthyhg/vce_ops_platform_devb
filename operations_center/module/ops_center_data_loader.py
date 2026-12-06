import re
import csv
import json
import pandas as pd
import os
import threading
import hashlib
from datetime import datetime
from pathlib import Path

from operations_center.module.ops_server_mapping import SERVER_MAP

try:
    from common.logger import setup_logger
    log = setup_logger("operations_center")
except Exception:
    import logging
    log = logging.getLogger("operations_center")


DATA_FILE    = os.path.join("data", "operations_tracker.xlsx")
HISTORY_DIR  = os.path.join("data", "history")

# Default number of rows to read from each CSV history file when the caller
# doesn't specify one. Overridable per-call — routes.py threads the
# Settings -> Automation "Records to collect" preference through here so a
# high-volume day (e.g. a weekend integration outage) doesn't get truncated
# out of a "Last 90 Days" filter.
DEFAULT_HISTORY_LIMIT = 500

_ENV_TAGS = ["PROD", "TESTB", "TEST", "QA", "QB", "DEVA", "DEVB", "DEVC", "MBM"]

def _derive_integration(subject: str) -> str:
    m = re.search(r"for\s+([A-Z0-9_-]+)", str(subject), re.IGNORECASE)
    return m.group(1).upper() if m else ""

_FAILURE_TIME_FORMATS = (
    "%d-%b-%Y %H:%M CET",
    "%d-%m-%y %H:%M",       # older collector output, e.g. "11-06-26 21:45"
    "%Y-%m-%d %H:%M:%S",    # current collector output (msg.ReceivedTime), e.g. "2026-07-19 16:28:07"
    "%Y-%m-%d %H:%M",
)


def parse_failure_time(val):
    """Integration failures' "Failure Time" column has two formats mixed
    in the same history CSV — the collector's timestamp format changed at
    some point (see ops_integration_failure_collector.py's
    msg.ReceivedTime.strftime call vs. older rows already on disk). Tries
    each known format in turn; returns None if val doesn't match any of
    them, same as a failed parse anywhere else in this module."""
    val = str(val or "").strip()
    for fmt in _FAILURE_TIME_FORMATS:
        try:
            return datetime.strptime(val, fmt)
        except ValueError:
            continue
    return None


def _derive_environment(subject: str, server: str) -> str:
    subj = str(subject).upper()
    for tag in _ENV_TAGS:
        if f"[{tag}]" in subj:
            return tag
    return SERVER_MAP.get(str(server).strip().lower(), "")


def _load_csv_history(filename, limit=DEFAULT_HISTORY_LIMIT):
    """Read the most recent *limit* rows from a CSV history file."""
    path = os.path.join(HISTORY_DIR, filename)
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return []
    try:
        df = pd.read_csv(path, encoding="utf-8")
        # A legacy UTF-8 BOM in the first header made the history appender
        # treat (for example) ``\ufeffdate_received`` and ``date_received`` as
        # different fields. Pandas exposes the later duplicate as
        # ``date_received.1``. Coalesce such duplicate columns so newly
        # collected rows are not left with a blank timestamp and sorted
        # behind older mail.
        for column in list(df.columns):
            match = re.fullmatch(r"(.+)\.\d+", str(column))
            if not match or match.group(1) not in df.columns:
                continue
            base = match.group(1)
            empty = df[base].isna() | df[base].astype(str).str.strip().eq("")
            df.loc[empty, base] = df.loc[empty, column]
            df = df.drop(columns=[column])
        total = len(df)
        if limit and total > limit:
            df = df.tail(limit)
            log.info(f"[Loader] {filename}: read {limit}/{total} rows (raise "
                      f"Settings -> Automation -> Records to collect to see more history)")
        return df.fillna("").to_dict(orient="records")
    except Exception as e:
        log.error(f"[Loader] CSV read error ({filename}): {e}", exc_info=True)
        return []


_FAILURE_HISTORY_PATH = Path(HISTORY_DIR) / "integration_failures_history.csv"
_FAILURE_CACHE_PATH = Path("data") / "cache" / "integration_failures_cache.json"
_FAILURE_TABLE_WORKBOOK_PATH = Path("data") / "cache" / "integration_failures_by_environment.xlsx"
_FAILURE_CACHE_LOCK = threading.RLock()
_FAILURE_CACHE_VERSION = 2

_SUPPORT_HISTORY_PATH = Path(HISTORY_DIR) / "support_emails_history.csv"
_SUPPORT_CACHE_PATH = Path("data") / "cache" / "support_emails_cache.json"
_SUPPORT_TABLE_WORKBOOK_PATH = Path("data") / "cache" / "support_emails_by_category.xlsx"
_SUPPORT_CACHE_LOCK = threading.RLock()
_SUPPORT_CACHE_VERSION = 4


def format_failure_time(value):
    """Return the dashboard's canonical CET failure timestamp."""
    parsed = value if isinstance(value, datetime) else parse_failure_time(value)
    return parsed.strftime("%d-%b-%Y %H:%M CET") if parsed else str(value or "").strip()


def _failure_key(row):
    parsed = parse_failure_time(row.get("Failure Time", row.get("failure_time", "")))
    timestamp = parsed.strftime("%Y-%m-%d %H:%M") if parsed else str(
        row.get("Failure Time", row.get("failure_time", ""))
    ).strip()
    return (
        timestamp,
        str(row.get("Object Number", row.get("Object", ""))).strip(),
        str(row.get("Integration", "")).strip(),
    )


def _normalise_failure_rows(records):
    deduped = {}
    for source in records:
        row = dict(source)
        if "Failure Time" not in row:
            row["Failure Time"] = row.get("failure_time", "")
        if "Integration" not in row:
            subject = row.get("Subject", row.get("subject", ""))
            row["Integration"] = row.get("integration") or _derive_integration(subject)
        if str(row.get("Environment", "")).strip().upper() in ("", "UNKNOWN"):
            subject = row.get("Subject", row.get("subject", ""))
            server = row.get("Windchill Server", row.get("wc_server", ""))
            derived = _derive_environment(subject, server)
            if derived:
                row["Environment"] = derived
        row["Failure Time"] = format_failure_time(row.get("Failure Time", ""))
        deduped.setdefault(_failure_key(row), row)
    rows = list(deduped.values())
    rows.sort(
        key=lambda row: parse_failure_time(row.get("Failure Time", "")) or datetime.min,
        reverse=True,
    )
    return rows


def _failure_source_state():
    try:
        stat = _FAILURE_HISTORY_PATH.stat()
        return {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns}
    except OSError:
        return {"size": 0, "mtime_ns": 0}


def _write_failure_cache(rows):
    _FAILURE_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": _FAILURE_CACHE_VERSION, "source": _failure_source_state(), "rows": rows}
    temporary = _FAILURE_CACHE_PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, _FAILURE_CACHE_PATH)
    _write_failure_table_workbook(rows)


def _failure_sheet_name(environment):
    value = str(environment or "UNKNOWN").strip().upper() or "UNKNOWN"
    return re.sub(r"[\\/*?:\[\]]", "_", value)[:31]


def _write_failure_table_workbook(rows):
    """Write the consolidated main sheet plus one sheet per environment."""
    _FAILURE_TABLE_WORKBOOK_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = _FAILURE_TABLE_WORKBOOK_PATH.with_name(
        f"{_FAILURE_TABLE_WORKBOOK_PATH.stem}.tmp.xlsx"
    )
    frame = pd.DataFrame(rows)
    try:
        with pd.ExcelWriter(temporary, engine="openpyxl") as writer:
            frame.to_excel(writer, index=False, sheet_name="Integration_Failure")
            if "Environment" in frame.columns:
                environments = frame["Environment"].fillna("").astype(str).str.strip().str.upper()
                sheet_environments = environments.replace("", "UNKNOWN")
                for environment in sorted(set(sheet_environments) or {"UNKNOWN"}):
                    frame.loc[sheet_environments == environment].to_excel(
                        writer, index=False, sheet_name=_failure_sheet_name(environment)
                    )
        os.replace(temporary, _FAILURE_TABLE_WORKBOOK_PATH)
    except Exception as exc:
        log.warning(f"Could not update integration failure table workbook: {exc}")
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def load_integration_failures_for_table(environment="PROD"):
    """Read only the requested environment sheet for detailed table display."""
    requested = str(environment or "PROD").strip().upper()
    requested_environments = [value.strip() for value in requested.split(",") if value.strip()]
    sheets = (
        ["Integration_Failure"] if requested == "ALL"
        else [_failure_sheet_name(value) for value in requested_environments]
    )
    with _FAILURE_CACHE_LOCK:
        cached = _read_failure_cache()
        missing = not _FAILURE_TABLE_WORKBOOK_PATH.exists()
        stale = (
            not missing and _FAILURE_CACHE_PATH.exists()
            and _FAILURE_TABLE_WORKBOOK_PATH.stat().st_mtime_ns < _FAILURE_CACHE_PATH.stat().st_mtime_ns
        )
        if (missing or stale) and cached is not None:
            _write_failure_table_workbook(cached)
        try:
            frames = [
                pd.read_excel(_FAILURE_TABLE_WORKBOOK_PATH, sheet_name=sheet, dtype=str)
                for sheet in sheets
            ]
            if not frames:
                return []
            frame = pd.concat(frames, ignore_index=True) if len(frames) > 1 else frames[0]
            records = frame.fillna("").to_dict(orient="records")
            return _normalise_failure_rows(records)
        except ValueError:
            return []
        except (OSError, ImportError) as exc:
            log.warning(f"Could not read failure table sheets {sheets}: {exc}")

    rows = load_integration_failures(limit=0)
    if requested == "ALL":
        return rows
    return [
        row for row in rows
        if (str(row.get("Environment", "")).strip().upper() or "UNKNOWN")
        in requested_environments
    ]


def _read_failure_cache():
    try:
        payload = json.loads(_FAILURE_CACHE_PATH.read_text(encoding="utf-8"))
        if (
            payload.get("version") == _FAILURE_CACHE_VERSION
            and payload.get("source") == _failure_source_state()
            and isinstance(payload.get("rows"), list)
        ):
            return payload["rows"]
    except (OSError, ValueError, TypeError):
        pass
    return None


def update_integration_failure_cache(new_rows):
    """Merge newly collected failures without reprocessing the full CSV."""
    if not new_rows:
        return
    with _FAILURE_CACHE_LOCK:
        try:
            payload = json.loads(_FAILURE_CACHE_PATH.read_text(encoding="utf-8"))
            cached = payload.get("rows", []) if payload.get("version") == _FAILURE_CACHE_VERSION else []
        except (OSError, ValueError, TypeError):
            cached = []
        if not cached:
            cached = _load_csv_history("integration_failures_history.csv", limit=0)
        _write_failure_cache(_normalise_failure_rows(list(cached) + list(new_rows)))


def _support_category(row):
    return str(row.get("Categories", row.get("Category", row.get("category", ""))) or "").strip()


def _support_categories(row):
    """Return the individual Outlook categories attached to one message."""
    return [value.strip() for value in _support_category(row).split(",") if value.strip()]


def _normalise_support_rows(records):
    deduped = {}
    for source in records:
        row = dict(source)
        row.setdefault("Date Received", row.get("date_received", ""))
        row.setdefault("Name", row.get("name", ""))
        row.setdefault("Subject", row.get("subject", ""))
        row.setdefault("Importance", row.get("importance", ""))
        row.setdefault("Categories", row.get("Category", row.get("category", "")))
        # Some legacy snapshots predate collection of Outlook's ReceivedTime.
        # Keep their original blank value in the fallback dedupe key so
        # repeated captures still collapse, then use the earliest available
        # capture timestamp for display rather than leaving Date Received
        # empty. A real Outlook timestamp always takes precedence.
        received = str(row.get("Date Received", "") or "").strip()
        key = str(row.get("entry_id", "")).strip() or "\x1f".join(
            str(row.get(field, "")).strip()
            for field in ("Date Received", "Name", "Subject", "Categories")
        )
        if not received:
            received = str(row.get("capture_timestamp", "") or "").strip()
            row["Date Received"] = received
            row["date_received"] = received
            if received:
                row["date_source"] = "capture_timestamp"
        deduped.setdefault(key, row)
    rows = list(deduped.values())
    rows.sort(key=lambda row: str(row.get("Date Received", "")), reverse=True)
    return rows


def _support_source_state():
    try:
        stat = _SUPPORT_HISTORY_PATH.stat()
        return {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns}
    except OSError:
        return {"size": 0, "mtime_ns": 0}


def _support_sheet_name(category, used=None):
    preferred = {
        "ACTION REQUIRED": "Action_Required",
        "AWAITING CALLER": "Awaiting_Caller",
        "AWAITING AOM": "Awaiting_AOM",
        "AWAITING VENDOR": "Awaiting_Vendor",
        "FORWARDED TO L1": "Forwarded_to_L1",
        "AWAITING L3": "Awaiting_L3",
        # Preserve compatibility with the misspelling already present in Outlook.
        "AWAIITING L3": "Awaiting_L3",
    }
    value = str(category or "UNCATEGORIZED").strip()
    name = preferred.get(value.upper()) or re.sub(r"[\\/*?:\[\]]", "_", value or "UNCATEGORIZED")[:31]
    if used is not None and name.lower() in used:
        suffix = hashlib.sha1(value.encode("utf-8")).hexdigest()[:7]
        name = f"{name[:23]}_{suffix}"
    if used is not None:
        used.add(name.lower())
    return name


def _write_support_table_workbook(rows):
    """Write all messages and one sheet per individual Outlook category."""
    _SUPPORT_TABLE_WORKBOOK_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = _SUPPORT_TABLE_WORKBOOK_PATH.with_name(
        f"{_SUPPORT_TABLE_WORKBOOK_PATH.stem}.tmp.xlsx"
    )
    frame = pd.DataFrame(rows)
    categories = sorted({category for row in rows for category in _support_categories(row)}, key=str.lower)
    used = {"support_email", "category_index"}
    sheet_map = {category: _support_sheet_name(category, used) for category in categories}
    try:
        with pd.ExcelWriter(temporary, engine="openpyxl") as writer:
            frame.to_excel(writer, index=False, sheet_name="Support_Email")
            pd.DataFrame(
                [{"Category": category, "Sheet": sheet} for category, sheet in sheet_map.items()]
            ).to_excel(writer, index=False, sheet_name="Category_Index")
            for category, sheet in sheet_map.items():
                mask = frame.apply(
                    lambda item: category.lower() in {
                        value.lower() for value in _support_categories(item.to_dict())
                    },
                    axis=1,
                )
                frame.loc[mask].to_excel(writer, index=False, sheet_name=sheet)
        os.replace(temporary, _SUPPORT_TABLE_WORKBOOK_PATH)
    except Exception as exc:
        log.warning(f"Could not update support email table workbook: {exc}")
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def _read_support_cache():
    try:
        payload = json.loads(_SUPPORT_CACHE_PATH.read_text(encoding="utf-8"))
        if (
            payload.get("version") == _SUPPORT_CACHE_VERSION
            and payload.get("source") == _support_source_state()
            and isinstance(payload.get("rows"), list)
        ):
            return payload["rows"]
    except (OSError, ValueError, TypeError):
        pass
    return None


def _write_support_cache(rows):
    _SUPPORT_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": _SUPPORT_CACHE_VERSION, "source": _support_source_state(), "rows": rows}
    temporary = _SUPPORT_CACHE_PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, _SUPPORT_CACHE_PATH)
    _write_support_table_workbook(rows)


def load_support_mails_for_table(category="Action Required"):
    """Load one Outlook-category sheet; use the consolidated sheet for All/composites."""
    requested = str(category or "Action Required").strip()
    with _SUPPORT_CACHE_LOCK:
        cached = _read_support_cache()
        missing = not _SUPPORT_TABLE_WORKBOOK_PATH.exists()
        stale = (
            not missing and _SUPPORT_CACHE_PATH.exists()
            and _SUPPORT_TABLE_WORKBOOK_PATH.stat().st_mtime_ns < _SUPPORT_CACHE_PATH.stat().st_mtime_ns
        )
        if (missing or stale) and cached is not None:
            _write_support_table_workbook(cached)
        try:
            sheet = "Support_Email"
            if requested.upper() != "ALL":
                index = pd.read_excel(_SUPPORT_TABLE_WORKBOOK_PATH, sheet_name="Category_Index", dtype=str).fillna("")
                match = index.loc[index["Category"].str.lower() == requested.lower(), "Sheet"]
                if not match.empty:
                    sheet = match.iloc[0]
            frame = pd.read_excel(_SUPPORT_TABLE_WORKBOOK_PATH, sheet_name=sheet, dtype=str)
            return _normalise_support_rows(frame.fillna("").to_dict(orient="records"))
        except (OSError, ValueError, ImportError, KeyError) as exc:
            log.warning(f"Could not read support email table category {requested}: {exc}")

    rows = load_support_mails(limit=0)
    if requested.upper() == "ALL":
        return rows
    return [row for row in rows if requested.lower() in {value.lower() for value in _support_categories(row)}]


def load_support_mails(limit=DEFAULT_HISTORY_LIMIT):
    """Load support emails.

    Primary source: data/history/support_emails_history.csv  (Outlook-collected)
    Fallback:       data/operations_tracker.xlsx  Support_Mail sheet (Power Query)
    """
    with _SUPPORT_CACHE_LOCK:
        cached = _read_support_cache()
    if cached is not None:
        selected = cached[:limit] if limit and len(cached) > limit else cached
        return [dict(row) for row in selected]

    records = _load_csv_history("support_emails_history.csv", limit=0)
    if records:
        # Normalise column names from Outlook collector (lowercase) to display names
        for row in records:
            if "Date Received" not in row:
                row["Date Received"] = row.get("date_received", "")
            if "Name" not in row:
                row["Name"] = row.get("name", "")
            if "Subject" not in row:
                row["Subject"] = row.get("subject", "")
            if "Importance" not in row:
                row["Importance"] = row.get("importance", "")
            if "Categories" not in row:
                row["Categories"] = row.get("category", "")
        records = _normalise_support_rows(records)
        try:
            with _SUPPORT_CACHE_LOCK:
                _write_support_cache(records)
        except OSError as exc:
            log.warning(f"Could not write support email cache: {exc}")
        return records[:limit] if limit and len(records) > limit else records

    # Fallback: Power Query Excel
    try:
        df = pd.read_excel(DATA_FILE, sheet_name="Support_Mail")
        records = df.fillna("").to_dict(orient="records")
        for row in records:
            if "Date Received" not in row or row["Date Received"] == "":
                row["Date Received"] = (
                    row.get("DateTimeReceived") or row.get("date_received")
                    or row.get("Received") or row.get("Date") or ""
                )
        return records
    except Exception as e:
        log.error(f"Support Mail Load Error: {e}", exc_info=True)
        return []


def load_integration_failures(limit=DEFAULT_HISTORY_LIMIT):
    """Load integration failures.

    Primary source: data/history/integration_failures_history.csv  (Outlook-collected)
    Fallback:       data/operations_tracker.xlsx  Integration_Failure sheet (Power Query)
    """
    # A valid persistent cache avoids re-reading and deduplicating the large
    # append-only history on every page/API request.
    with _FAILURE_CACHE_LOCK:
        cached = _read_failure_cache()
    if cached is not None:
        selected = cached[:limit] if limit and len(cached) > limit else cached
        return [dict(row) for row in selected]

    # Always read the FULL history (limit=0) before dedup/limit — the
    # collector (ops_integration_failure_collector.py) re-scans its Outlook
    # folder and re-appends every message it sees on every run, so this CSV
    # accumulates massive duplication of the same underlying failure
    # (observed: 147,500 raw rows for only ~4,600 real distinct failures,
    # one object seen 564 times). Deduping BEFORE applying `limit` matters:
    # the old `_load_csv_history(..., limit=500)` truncated to the last 500
    # *raw* (mostly-duplicate) rows first, which could leave a caller with
    # only a handful of real failures even though thousands existed — this
    # is why the Command Center's Integration Failures KPI tile and the
    # PROD-failure alert (which used limit=0) told wildly different stories
    # for the same data.
    records = _load_csv_history("integration_failures_history.csv", limit=0)
    if records:
        # Normalise collector column names
        for row in records:
            if "Failure Time" not in row:
                row["Failure Time"] = row.get("failure_time", "")
            if "Integration" not in row:
                subj = row.get("Subject", row.get("subject", ""))
                row["Integration"] = row.get("integration") or _derive_integration(subj)
            # Re-derive even if already set to "" / "UNKNOWN" — the server
            # mapping may have been fixed/extended since this row was
            # collected (see Settings -> Server Mapping), so previously
            # unmatched rows can now resolve to a real environment.
            if str(row.get("Environment", "")).strip().upper() in ("", "UNKNOWN"):
                subj    = row.get("Subject", row.get("subject", ""))
                server  = row.get("Windchill Server", row.get("wc_server", ""))
                derived = _derive_environment(subj, server)
                if derived:
                    row["Environment"] = derived

        # Dedupe: same (Failure Time, Object Number, Integration) is the
        # same captured email re-scraped on a later run, not a second
        # distinct failure — a genuinely new failure for the same object
        # gets a new Failure Time. Failure Time is normalized through
        # parse_failure_time() first (dropping seconds) so the two formats
        # mixed in this file (see parse_failure_time's docstring) collapse
        # against each other instead of looking like different moments.
        deduped = {}
        for row in records:
            parsed = parse_failure_time(row.get("Failure Time", ""))
            ft_key = parsed.strftime("%Y-%m-%d %H:%M") if parsed else str(row.get("Failure Time", "")).strip()
            key = (
                ft_key,
                str(row.get("Object Number", row.get("Object", ""))).strip(),
                str(row.get("Integration", "")).strip(),
            )
            deduped.setdefault(key, row)
        records = list(deduped.values())

        # Sort by the PARSED datetime, not the raw string — the two mixed
        # formats in this file don't compare correctly as plain strings
        # (e.g. "30-05-26 7:23" vs "2026-07-19 16:28:07" — string order
        # bears no relationship to actual chronological order between
        # them). Unparseable rows sort last rather than jumping to the top.
        records.sort(
            key=lambda r: parse_failure_time(r.get("Failure Time", "")) or datetime.min,
            reverse=True
        )
        records = _normalise_failure_rows(records)
        try:
            with _FAILURE_CACHE_LOCK:
                _write_failure_cache(records)
        except OSError as exc:
            log.warning(f"Could not write integration failure cache: {exc}")
        if limit and len(records) > limit:
            records = records[:limit]
        return records

    # Fallback: Power Query Excel
    try:
        df = pd.read_excel(DATA_FILE, sheet_name="Integration_Failure")
        records = df.fillna("").to_dict(orient="records")
        for row in records:
            subject = row.get("Subject", "")
            server  = row.get("Windchill Server", "")
            if not row.get("Integration"):
                row["Integration"] = _derive_integration(subject)
            if not row.get("Environment"):
                row["Environment"] = _derive_environment(subject, server)
        return records
    except Exception as e:
        log.error(f"Integration Failure Load Error: {e}", exc_info=True)
        return []


def load_incident_tracker():

    try:

        df = pd.read_excel(
            DATA_FILE,
            sheet_name="Incident_Tracker"
        )

        return (
            df.fillna("")
              .to_dict(orient="records")
        )

    except Exception as e:

        log.error(f"Incident Tracker Load Error: {e}", exc_info=True)

        return []
