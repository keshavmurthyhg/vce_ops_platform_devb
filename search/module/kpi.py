import re

from common.config import get_snow_tracker_users, get_tracker_users


_OPEN_STATUSES = {
    "open", "on hold", "information received", "waiting customer",
    "waiting for customer", "awaiting customer", "awaiting caller",
    "active", "new", "verification", "in progress", "working", "pending",
    "reopened", "approved", "committed", "implementing", "spr filed",
}
_CLOSED_STATUSES = {"closed", "resolved"}


def _normalise_status(value):
    return re.sub(r"[\s_-]+", " ", str(value or "").strip().lower())


def status_bucket(value):
    status = _normalise_status(value)
    if "cancel" in status:
        return "cancelled"
    if status in _CLOSED_STATUSES:
        return "closed"
    if status in _OPEN_STATUSES:
        return "open"
    return None


def _contains_team_member(value, users):
    text = str(value or "").strip().lower()
    return any(str(user).strip().lower() in text for user in users if str(user).strip())


def team_scoped_kpi_rows(df):
    """Mirror the Ops Center ownership scope used for tracker KPIs."""
    tracker_users = get_tracker_users()
    snow_users = get_snow_tracker_users()

    def included(row):
        source = str(row.get("Source", "")).strip().upper()
        users = snow_users if source == "SNOW" else tracker_users
        ownership_field = "Assigned To" if source == "SNOW" else "Created By"
        return _contains_team_member(row.get(ownership_field, ""), users)

    return df[df.apply(included, axis=1)].copy()


def _counts(df):
    buckets = df["Status"].map(status_bucket) if "Status" in df else []
    return {
        "total": int(len(df)),
        "open": int(sum(bucket == "open" for bucket in buckets)),
        "closed": int(sum(bucket == "closed" for bucket in buckets)),
        "cancelled": int(sum(bucket == "cancelled" for bucket in buckets)),
    }


# -----------------------------------------------
# EXTRACT AZURE TICKET IDs FROM RESOLUTION NOTES
# -----------------------------------------------
def extract_azure_ids(text):
    """
    Parse Azure bug/work item IDs from a resolution notes string.
    Looks for patterns like: AB#1234, #1234, Bug 1234, WI-1234, or bare integers.
    Returns a list of unique ID strings found.
    """
    if not text or str(text).strip() in ("", "nan"):
        return []

    s = str(text)

    patterns = [
        r'AB#\s*(\d+)',          # AB#12345
        r'Bug\s*[#:]?\s*(\d+)',  # Bug 12345 / Bug #12345
        r'WI[#\-]?\s*(\d+)',     # WI-12345
        r'#(\d{4,})',            # #12345 (4+ digits to avoid short refs)
    ]

    found = []
    for pat in patterns:
        for m in re.finditer(pat, s, re.IGNORECASE):
            found.append(m.group(1))

    # Deduplicate while preserving order
    seen = set()
    unique = []
    for x in found:
        if x not in seen:
            seen.add(x)
            unique.append(x)

    return unique


# -----------------------------------------------
# CALCULATE KPI
# -----------------------------------------------
def calculate_kpi(df):
    live_df = (
        df[df["Source"].astype(str).str.upper() != "JIRA"]
        if not df.empty and "Source" in df else df
    )
    scoped = team_scoped_kpi_rows(live_df) if not live_df.empty else live_df
    result = _counts(scoped)
    result["sources"] = {
        source.lower(): _counts(scoped[scoped["Source"].astype(str).str.upper() == source])
        for source in ("AZURE", "SNOW", "PTC", "AOM")
    }
    return result


# -----------------------------------------------
# CALCULATE REPORT BREAKDOWN
# -----------------------------------------------
def calculate_report(df):
    """
    Returns a dict with per-source counts and, for SNOW rows,
    a list of Azure ticket IDs parsed from Resolution Notes.
    """
    if df.empty:
        return {
            "incident": {"total": 0, "open": 0, "closed": 0},
            "azure":    {"total": 0, "open": 0, "closed": 0},
            "ptc":      {"total": 0, "open": 0, "closed": 0},
            "azure_from_snow": []
        }

    def source_stats(src):
        sub    = df[df["Source"] == src]
        status = sub["Status"].astype(str).str.lower()
        return {
            "total":  len(sub),
            "open":   int(status.str.contains("open|new|progress|hold", na=False).sum()),
            "closed": int(status.str.contains("closed|resolved|complete", na=False).sum()),
        }

    # Parse Azure ticket IDs embedded in SNOW Resolution Notes
    snow_df   = df[df["Source"] == "SNOW"].copy()
    azure_ids = []

    if "Resolution Notes" in snow_df.columns:
        for notes in snow_df["Resolution Notes"].dropna():
            azure_ids.extend(extract_azure_ids(notes))

    # Deduplicate
    seen       = set()
    unique_ids = []
    for aid in azure_ids:
        if aid not in seen:
            seen.add(aid)
            unique_ids.append(aid)

    return {
        "incident":        source_stats("SNOW"),
        "azure":           source_stats("AZURE"),
        "ptc":             source_stats("PTC"),
        "azure_from_snow": unique_ids
    }
