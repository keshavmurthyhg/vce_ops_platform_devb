# =====================================================
#  AZURE DEVOPS BUG LOADER
# =====================================================
#  Supports two modes, controlled by config.py:
#
#    USE_AZURE_API = False → reads data/Azure.csv
#    USE_AZURE_API = True  → calls Azure DevOps REST API
#
#  To enable live API:
#    1. Set USE_AZURE_API = True in modules/config.py
#    2. Set AZURE_ORG, AZURE_PROJECT, AZURE_PAT
#
#  PAT scope needed: Work Items (Read)
# =====================================================

import base64
import requests
import pandas as pd
from datetime import date

from common.config import (
    USE_AZURE_API,
    AZURE_ORG,
    AZURE_PROJECT,
    AZURE_PAT,
    AZURE_CSV_PATH,
    get_tracker_users,
)

from common.utils.parsers import (
    clean_person_name,
    format_tracker_date,
    parse_mixed_date,
)

# ─────────────────────────────────────────────
#  CONSTANTS
# ─────────────────────────────────────────────

# Load ALL statuses here — the full Azure table shows everything;
# the dashboard mini card hides Closed/Resolved via _default_azure().
ACTIVE_STATES = [
    "new",
    "active",
    "approved",
    "committed",
    "in progress",
    "on hold",
    "resolved",
    "closed",
]

# Fields to fetch from Azure DevOps API
AZURE_FIELDS = [
    "System.Id",
    "System.Title",
    "System.AssignedTo",
    "System.State",
    "System.CreatedBy",
    "System.CreatedDate",
    "Microsoft.VSTS.Common.Priority",
    "System.WorkItemType",
    "System.Description",
    "System.History",
]

# Keep the PAT-backed API as the default through 27-Jan-2027. The browser
# export fallback becomes the default source on 28-Jan-2027, without adding it
# to the current Operations Center background scheduler.
BROWSER_AUTOMATION_DEFAULT_FROM = date(2027, 1, 28)


def _to_sortable_date(val):
    """ISO yyyy-mm-dd string used as the sort key in operations_center_routes.py;
    empty string sorts last so undated rows never outrank dated ones."""
    dt = parse_mixed_date(val)
    return "" if pd.isna(dt) else dt.strftime("%Y-%m-%d")


# ─────────────────────────────────────────────
#  CSV FALLBACK
# ─────────────────────────────────────────────

def _load_from_csv():

    try:

        df = pd.read_csv(AZURE_CSV_PATH)

        df.columns = (
            df.columns
            .astype(str)
            .str.strip()
            .str.lower()
        )

        for col in ["created by", "assigned to", "state",
                    "release_windchill", "created date", "id", "title"]:
            if col not in df.columns:
                df[col] = ""
            df[col] = df[col].fillna("").astype(str)

        # Filter by created-by user
        tracker_users = get_tracker_users()
        df = df[
            df["created by"]
            .str.lower()
            .apply(
                lambda x: any(u in x for u in tracker_users)
            )
        ]

        # Filter active states
        df = df[
            df["state"]
            .str.strip()
            .str.lower()
            .isin(ACTIVE_STATES)
        ]

        azure_df = pd.DataFrame({
            "Number":      df.get("id", ""),
            "Vendor Ticket": "",
            "Description": df.get("title", ""),
            "Assigned To": df.get("assigned to", "").apply(clean_person_name),
            "Status":      df.get("state", ""),
            "Priority":    df.get("release_windchill", "").fillna(""),
            "Created By":  df.get("created by", "").apply(clean_person_name),
            "Created Date":df.get("created date", "").apply(format_tracker_date),
            "raw_created_date": df.get("created date", "").apply(_to_sortable_date),
            "Work Notes": df.get("comments", df.get("comment", df.get("discussion", ""))),
        })

        azure_df = azure_df.fillna("")

        print(f"[AZURE] CSV -> {len(azure_df)} active bugs")
        return azure_df.to_dict(orient="records")

    except Exception as e:

        print(f"[AZURE] CSV load failed: {e}")
        return []


# ─────────────────────────────────────────────
#  LIVE API  (USE_AZURE_API = True)
# ─────────────────────────────────────────────

def _get_auth_header():
    """Build Basic-auth header from PAT."""
    token = base64.b64encode(
        f":{AZURE_PAT}".encode("ascii")
    ).decode("ascii")
    return {
        "Authorization": f"Basic {token}",
        "Content-Type":  "application/json",
    }


def _run_wiql_query(headers):
    """
    Run WIQL query to get IDs of active bugs
    created by tracker users.
    """

    tracker_users = get_tracker_users()

    # Build user IN clause
    user_list = ", ".join(
        f"'{u}'" for u in tracker_users
    )

    # WIQL does substring match with Contains
    user_conditions = " OR ".join(
        f"[System.CreatedBy] Contains '{u}'"
        for u in tracker_users
    )

    state_list = ", ".join(
        f"'{s.title()}'" for s in ACTIVE_STATES
    )

    wiql = {
        "query": f"""
            SELECT [System.Id]
            FROM WorkItems
            WHERE
                [System.TeamProject] = '{AZURE_PROJECT}'
                AND [System.WorkItemType] = 'Bug'
                AND [System.State] IN ({state_list})
                AND ({user_conditions})
            ORDER BY [System.CreatedDate] DESC
        """
    }

    url = (
        f"https://dev.azure.com/{AZURE_ORG}/{AZURE_PROJECT}"
        f"/_apis/wit/wiql?api-version=7.1"
    )

    resp = requests.post(url, json=wiql, headers=headers, timeout=15)
    resp.raise_for_status()

    items = resp.json().get("workItems", [])
    return [str(i["id"]) for i in items]


def _get_work_item_details(ids, headers):
    """
    Batch-fetch full details for a list of work item IDs.
    Azure allows up to 200 per request.
    """

    all_rows = []
    batch_size = 200

    fields_param = ",".join(AZURE_FIELDS)

    for i in range(0, len(ids), batch_size):

        batch = ids[i: i + batch_size]
        ids_param = ",".join(batch)

        url = (
            f"https://dev.azure.com/{AZURE_ORG}/{AZURE_PROJECT}"
            f"/_apis/wit/workitems?ids={ids_param}"
            f"&fields={fields_param}&api-version=7.1"
        )

        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()

        all_rows.extend(resp.json().get("value", []))

    return all_rows


def _load_from_api():
    """
    Calls Azure DevOps WIQL + Work Items API.

    Step 1: WIQL query → get matching IDs
    Step 2: Batch fetch full item details
    Step 3: Normalize to standard row format
    """

    headers = _get_auth_header()

    try:
        ids = _run_wiql_query(headers)
    except Exception as e:
        print(f"[AZURE] WIQL query failed: {e}")
        print("[AZURE] Falling back to CSV")
        return _load_from_csv()

    if not ids:
        print("[AZURE] API -> 0 bugs found")
        return []

    try:
        items = _get_work_item_details(ids, headers)
    except Exception as e:
        print(f"[AZURE] Work item detail fetch failed: {e}")
        print("[AZURE] Falling back to CSV")
        return _load_from_csv()

    rows = []

    for item in items:

        f = item.get("fields", {})

        created_by_raw = f.get("System.CreatedBy", {})
        assigned_to_raw = f.get("System.AssignedTo", {})

        created_by = (
            created_by_raw.get("displayName", "")
            if isinstance(created_by_raw, dict)
            else str(created_by_raw)
        )

        assigned_to = (
            assigned_to_raw.get("displayName", "")
            if isinstance(assigned_to_raw, dict)
            else str(assigned_to_raw)
        )

        rows.append({
            "Number":
                str(f.get("System.Id", "")),
            "Vendor Ticket": "",
            "Description":
                str(f.get("System.Title", "")),
            "Assigned To":
                clean_person_name(assigned_to),
            "Status":
                str(f.get("System.State", "")),
            "Priority":
                str(f.get("Microsoft.VSTS.Common.Priority", "")),
            "Created By":
                clean_person_name(created_by),
            "Created Date":
                format_tracker_date(
                    str(f.get("System.CreatedDate", ""))
                ),
            "raw_created_date":
                str(f.get("System.CreatedDate", "")).split("T")[0],
            "Work Notes": str(f.get("System.History", "") or f.get("System.Description", "")),
        })

    print(f"[AZURE] API -> {len(rows)} active bugs")
    return rows


# ─────────────────────────────────────────────
#  PUBLIC ENTRY POINT
# ─────────────────────────────────────────────

def load_azure_tracker(refresh=False):
    # Page rendering must be disk-only. Live API/browser collection belongs to
    # the explicit Azure automation path so a slow network cannot stall every
    # Operations Center navigation or reload.
    if not refresh:
        print("[AZURE] Mode: cached CSV")
        return _load_from_csv()

    if date.today() >= BROWSER_AUTOMATION_DEFAULT_FROM:
        print("[AZURE] Mode: browser CSV automation (effective 28-Jan-2027)")
        try:
            from operations_center.module.ops_azure_bugs_features_download import (
                refresh_azure_csv_if_due,
            )
            result = refresh_azure_csv_if_due()
            if not result.get("success"):
                print(f"[AZURE] Browser refresh failed; using existing CSV: {result.get('message', '')}")
        except Exception as exc:
            print(f"[AZURE] Browser refresh raised {exc!r}; using existing CSV")
        return _load_from_csv()

    if USE_AZURE_API:
        print("[AZURE] Mode: LIVE API")
        return _load_from_api()
    else:
        print("[AZURE] Mode: CSV file (API disabled)")
        return _load_from_csv()
