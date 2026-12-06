# =====================================================
#  SERVICENOW INCIDENT LOADER
# =====================================================
#  Supports two modes, controlled by config.py:
#
#    USE_SNOW_API = False  → reads data/Snow.xlsx
#    USE_SNOW_API = True   → calls SNOW REST API
#
#  To enable live API:
#    1. Set USE_SNOW_API = True in modules/config.py
#    2. Fill in SNOW_INSTANCE, SNOW_USERNAME, SNOW_PASSWORD
# =====================================================

import os
import re
import threading
from pathlib import Path

import pandas as pd
import requests
from requests.auth import HTTPBasicAuth

from common.config import (
    USE_SNOW_API,
    SNOW_INSTANCE,
    SNOW_USERNAME,
    SNOW_PASSWORD,
    SNOW_EXCEL_PATH,
    get_snow_tracker_users,
)

from common.utils.parsers import (
    clean_person_name,
    format_tracker_date,
)

# ─────────────────────────────────────────────
#  CONSTANTS
# ─────────────────────────────────────────────

# Load ALL states — JS filter handles status filtering in the UI
# This allows users to filter by Closed/Resolved in the table
ACTIVE_STATES = [
    "on hold",
    "in progress",
    "open",
    "new",
    "resolved",
    "closed",
    "cancelled",
    "canceled",
]

# SNOW numeric state values (API uses numbers)
# 1=New, 2=In Progress, 3=On Hold, 6=Resolved, 7=Closed
SNOW_ACTIVE_STATES = "1,2,3,6,7,8"  # 1=New,2=In Progress,3=On Hold,6=Resolved,7=Closed,8=Cancelled

_SNOW_TABLE_WORKBOOK_PATH = Path("data") / "cache" / "snow_incidents_by_status.xlsx"
_SNOW_TABLE_LOCK = threading.RLock()
_SNOW_TABLE_COLUMNS = [
    "Number", "Vendor Ticket", "Description", "Assigned To",
    "Status", "Priority", "Created By", "Created Date", "Resolved Date", "Closed Date",
]


def _snow_sheet_name(status):
    value = str(status or "UNKNOWN").strip().upper() or "UNKNOWN"
    return re.sub(r'[\\/*?:\[\]]', "_", value)[:31]


def _write_snow_table_workbook(rows):
    """Write the consolidated incident table and one sheet per status."""
    _SNOW_TABLE_WORKBOOK_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = _SNOW_TABLE_WORKBOOK_PATH.with_name(
        f"{_SNOW_TABLE_WORKBOOK_PATH.stem}.tmp.xlsx"
    )
    frame = pd.DataFrame(rows)
    for column in _SNOW_TABLE_COLUMNS:
        if column not in frame.columns:
            frame[column] = ""
    frame = frame[_SNOW_TABLE_COLUMNS]
    statuses = frame["Status"].fillna("").astype(str).str.strip().str.upper()
    sheet_statuses = statuses.replace("", "UNKNOWN")
    try:
        with pd.ExcelWriter(temporary, engine="openpyxl") as writer:
            frame.to_excel(writer, index=False, sheet_name="SNOW_Incidents")
            for status in sorted(set(sheet_statuses) or {"UNKNOWN"}):
                frame.loc[sheet_statuses == status].to_excel(
                    writer, index=False, sheet_name=_snow_sheet_name(status)
                )
        os.replace(temporary, _SNOW_TABLE_WORKBOOK_PATH)
    except Exception as exc:
        print(f"[SNOW] Could not update incident table workbook: {exc}")
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def _snow_table_is_stale():
    if not _SNOW_TABLE_WORKBOOK_PATH.exists():
        return True
    try:
        return (
            not USE_SNOW_API
            and Path(SNOW_EXCEL_PATH).stat().st_mtime_ns
            > _SNOW_TABLE_WORKBOOK_PATH.stat().st_mtime_ns
        )
    except OSError:
        return True


# ─────────────────────────────────────────────
#  EXCEL FALLBACK
# ─────────────────────────────────────────────

def _load_from_excel():

    try:

        snow = pd.read_excel(
            SNOW_EXCEL_PATH,
            engine="openpyxl"
        )

    except Exception as e:

        print(f"[SNOW] Excel load failed: {e}")
        return []

    snow.columns = (
        snow.columns
        .astype(str)
        .str.strip()
        .str.lower()
    )

    def get_col(df, *names):
        for n in names:
            if n in df.columns:
                return df[n]
        return pd.Series([""] * len(df))

    incident_df = pd.DataFrame({

        "Number":
            get_col(snow, "number"),

        "Vendor Ticket":
            get_col(
                snow,
                "vendor ticket",
                "vendor incident",
                "vendor reference",
                "external ticket",
            ),

        "Description":
            get_col(
                snow,
                "short description",
                "description",
            ),

        "Assigned To":
            get_col(snow, "assigned to")
            .apply(clean_person_name),

        "Status":
            get_col(snow, "incident state"),

        "Priority":
            get_col(snow, "priority"),

        # SNOW's own "Created By" column is a sys-audit field full of
        # employee IDs / integration account names (e.g. "A392524",
        # "hcl_integration") rather than a person — not useful to show.
        # "Opened By" (who logged the incident) and "Caller" (who reported
        # it) are both human-readable names; prefer Opened By, fall back to
        # Caller when it's blank.
        "Created By":
            get_col(
                snow,
                "opened by",
                "caller",
            ).apply(clean_person_name),

        "Created Date":
            get_col(
                snow,
                "created",
                "opened",
                "opened at",
                "created date",
                "date",
            ).apply(format_tracker_date),

        "Resolved Date": get_col(
            snow, "resolved", "resolved at", "resolved date"
        ).apply(format_tracker_date),

        "Closed Date": get_col(
            snow, "closed", "closed at", "closed date"
        ).apply(format_tracker_date),

        "Work Notes": get_col(snow, "work notes", "work_notes"),
        "Additional Comments": get_col(snow, "additional comments", "comments"),
        "Resolution Notes": get_col(snow, "resolution notes", "close notes"),
    })

    incident_df = incident_df.fillna("")

    # Filter active states
    incident_df = incident_df[
        incident_df["Status"]
        .astype(str)
        .str.lower()
        .str.strip()
        .isin(ACTIVE_STATES)
    ]

    # Filter tracker users
    tracker_users = get_snow_tracker_users()
    incident_df = incident_df[
        incident_df["Assigned To"]
        .astype(str)
        .str.lower()
        .apply(
            lambda x: any(
                u in x for u in tracker_users
            )
        )
    ]

    # Sort newest first
    try:
        incident_df["_sort"] = pd.to_datetime(
            incident_df["Created Date"],
            errors="coerce"
        )
        incident_df = incident_df.sort_values(
            "_sort", ascending=False
        )
        incident_df.drop(columns=["_sort"], inplace=True)
    except Exception:
        pass

    print(f"[SNOW] Excel -> {len(incident_df)} active incidents")
    return incident_df.to_dict(orient="records")


# ─────────────────────────────────────────────
#  LIVE API  (USE_SNOW_API = True)
# ─────────────────────────────────────────────

def _load_from_api():
    """
    Calls ServiceNow Table API.

    Fetches incidents assigned to tracker users
    that are Open / In Progress / On Hold.

    Requires:
      SNOW_INSTANCE  e.g. "volvoitsm"
      SNOW_USERNAME  your SNOW login
      SNOW_PASSWORD  your SNOW password
    """

    base = f"https://{SNOW_INSTANCE}.service-now.com"

    # Build user filter  e.g. assigned_to.nameLIKEkeshava^ORassigned_to.nameLIKEramesh
    user_filter = "^OR".join(
        f"assigned_to.nameLIKE{u}"
        for u in get_snow_tracker_users()
    )

    params = {
        "sysparm_query":
            f"state={SNOW_ACTIVE_STATES.replace(',', '^ORstate=')}^{user_filter}",
        "sysparm_fields":
            "number,short_description,assigned_to,state,priority,vendor_ticket,"
            "opened_at,opened_by,work_notes,comments,close_notes,resolved_at,closed_at",
        "sysparm_limit": 500,
        "sysparm_display_value": "true",
    }

    # Rewrite state filter cleanly
    state_q = "^OR".join(
        f"state={s}" for s in SNOW_ACTIVE_STATES.split(",")
    )
    params["sysparm_query"] = f"({state_q})^({user_filter})"

    try:

        resp = requests.get(
            f"{base}/api/now/table/incident",
            params=params,
            auth=HTTPBasicAuth(SNOW_USERNAME, SNOW_PASSWORD),
            timeout=15,
        )

        resp.raise_for_status()
        records = resp.json().get("result", [])

    except Exception as e:

        print(f"[SNOW] API call failed: {e}")
        print("[SNOW] Falling back to Excel file")
        return _load_from_excel()

    rows = []

    for r in records:

        rows.append({
            "Number":
                str(r.get("number", "")),
            "Vendor Ticket":
                str(r.get("vendor_ticket", "")),
            "Description":
                str(r.get("short_description", "")),
            "Assigned To":
                clean_person_name(
                    r.get("assigned_to", {}).get("display_value", "")
                    if isinstance(r.get("assigned_to"), dict)
                    else str(r.get("assigned_to", ""))
                ),
            "Status":
                str(r.get("state", "")),
            "Priority":
                str(r.get("priority", "")),
            "Created By":
                clean_person_name(
                    r.get("opened_by", {}).get("display_value", "")
                    if isinstance(r.get("opened_by"), dict)
                    else str(r.get("opened_by", ""))
                ),
            "Created Date":
                format_tracker_date(
                    r.get("opened_at", "")
                ),
            "Resolved Date": format_tracker_date(r.get("resolved_at", "")),
            "Closed Date": format_tracker_date(r.get("closed_at", "")),
            "Work Notes": str(r.get("work_notes", "")),
            "Additional Comments": str(r.get("comments", "")),
            "Resolution Notes": str(r.get("close_notes", "")),
        })

    print(f"[SNOW] API -> {len(rows)} active incidents")
    return rows


# ─────────────────────────────────────────────
#  PUBLIC ENTRY POINT
# ─────────────────────────────────────────────

def load_incident_tracker():

    if USE_SNOW_API:
        print("[SNOW] Mode: LIVE API")
        rows = _load_from_api()
    else:
        print("[SNOW] Mode: Excel file (API disabled)")
        rows = _load_from_excel()
    # The dashboard renders ``rows`` directly while the detailed table reads
    # the status workbook below.  Always rebuild that workbook from the same
    # snapshot so a preserved/copied Snow.xlsx timestamp cannot leave the two
    # views showing different incidents.
    with _SNOW_TABLE_LOCK:
        _write_snow_table_workbook(rows)
    return rows


def load_incidents_for_table(status="ON HOLD"):
    """Read only the requested status sheet(s) for detailed table display."""
    requested = str(status or "ON HOLD").strip().upper()
    requested_statuses = [value.strip() for value in requested.split(",") if value.strip()]
    sheets = (
        ["SNOW_Incidents"] if requested == "ALL"
        else [_snow_sheet_name(value) for value in requested_statuses]
    )
    with _SNOW_TABLE_LOCK:
        if _snow_table_is_stale():
            rows = _load_from_api() if USE_SNOW_API else _load_from_excel()
            _write_snow_table_workbook(rows)
        try:
            frames = []
            for sheet in sheets:
                try:
                    frames.append(pd.read_excel(
                        _SNOW_TABLE_WORKBOOK_PATH, sheet_name=sheet, dtype=str
                    ))
                except ValueError:
                    # Combined aliases such as CANCELLED,CANCELED may have
                    # only one of the two sheets in a particular export.
                    continue
            if not frames:
                return []
            frame = pd.concat(frames, ignore_index=True) if len(frames) > 1 else frames[0]
            return frame.fillna("").to_dict(orient="records")
        except (OSError, ImportError) as exc:
            print(f"[SNOW] Could not read incident table sheets {sheets}: {exc}")

    rows = _load_from_api() if USE_SNOW_API else _load_from_excel()
    if requested == "ALL":
        return rows
    return [
        row for row in rows
        if (str(row.get("Status", "")).strip().upper() or "UNKNOWN") in requested_statuses
    ]
