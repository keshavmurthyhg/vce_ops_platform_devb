"""
ops_user_stories_collector.py
===============================
Fetches Azure DevOps User Stories. Tries:
  1. Live Azure DevOps API (saved query 4614b947-0182-40f7-8681-2ace961e42e5)
  2. Inline WIQL if saved query fails
  3. CSV fallback: data/AOM_user_stories.csv   ← works when PAT expires Dec-2026

Only includes stories created by TRACKER_USERS. All statuses are returned
(callers filter out Closed/Resolved themselves) — mirrors
ops_center_azure_loader.load_azure_tracker()'s "load everything, let the
caller decide what's active" contract.

Call load_user_stories_tracker() to fetch fresh data on every call (used by
the Gantt chart and Operations Center dashboard). The module-level
`user_stories` list below is a one-time snapshot taken at import for any
older callers that still read it directly.
"""

import os
import csv
import base64
import tempfile
import requests
from datetime import date, datetime
from pathlib import Path

from common.config import (
    USE_AZURE_API, AZURE_PAT, get_tracker_users
)
from common.utils.parsers import clean_person_name, format_tracker_date

US_ORG      = "VolvoGroup-DVP"
US_PROJECT  = "VPA"
US_QUERY_ID = "4614b947-0182-40f7-8681-2ace961e42e5"
US_CSV_PATH = Path("data") / "AOM_user_stories.csv"
BROWSER_AUTOMATION_DEFAULT_FROM = date(2027, 1, 28)


def _load_from_csv():
    """Load user stories from data/AOM_user_stories.csv (PAT-expired fallback)."""
    rows = []
    if not US_CSV_PATH.exists():
        print(f"[UserStories] CSV not found: {US_CSV_PATH}")
        return rows
    try:
        with open(US_CSV_PATH, encoding="utf-8-sig") as f:
            tracker_users = get_tracker_users()
            for r in csv.DictReader(f):
                # Normalise column names (lowercase, strip)
                r_norm = {k.strip().lower(): (v or "").strip() for k, v in r.items()}
                cb_name = clean_person_name(
                    r_norm.get("created by", "") or r_norm.get("createdby", "")
                )
                # Apply user filter
                if tracker_users and not any(
                    u.lower() in cb_name.lower() for u in tracker_users
                ):
                    continue
                item_id = r_norm.get("id", "") or r_norm.get("number", "")
                rows.append({
                    "Number"      : item_id,
                    "Description" : r_norm.get("title", "") or r_norm.get("description",""),
                    "Assigned To" : clean_person_name(r_norm.get("assigned to","") or r_norm.get("assignedto","")),
                    "Status"      : r_norm.get("state","") or r_norm.get("status",""),
                    "Priority"    : r_norm.get("priority",""),
                    "Created By"  : cb_name,
                    "Created Date": format_tracker_date(r_norm.get("created date","") or r_norm.get("createddate","")),
                    "raw_created_date": r_norm.get("created date","") or r_norm.get("createddate",""),
                    "item_type"   : "User Story",
                    "number_url"  : (
                        f"https://dev.azure.com/{US_ORG}/{US_PROJECT}/_workitems/edit/{item_id}"
                        if item_id else ""
                    ),
                    "data_source" : "csv_fallback",
                    "status_authoritative": False,
                })
        print(f"[UserStories] CSV -> {len(rows)} user stories")
    except Exception as e:
        print(f"[UserStories] CSV load failed: {e}")
    return rows


def _load_from_api():
    """Load user stories from Azure DevOps API."""
    if not AZURE_PAT:
        raise Exception("AZURE_PAT not set")

    token   = base64.b64encode(f":{AZURE_PAT}".encode()).decode()
    headers = {"Content-Type": "application/json", "Authorization": f"Basic {token}"}

    # Try saved query first
    ids = []
    query_url = f"https://dev.azure.com/{US_ORG}/{US_PROJECT}/_apis/wit/wiql/{US_QUERY_ID}?api-version=7.1"
    resp = requests.get(query_url, headers=headers, timeout=20)
    if resp.status_code == 200:
        ids = [str(i["id"]) for i in resp.json().get("workItems", [])][:500]
    else:
        # Inline WIQL fallback
        wiql_url  = f"https://dev.azure.com/{US_ORG}/{US_PROJECT}/_apis/wit/wiql?api-version=7.1"
        wiql_body = {"query": """
            SELECT [System.Id],[System.Title],[System.State],[System.AssignedTo],
                   [Microsoft.VSTS.Common.Priority],[System.CreatedBy],[System.CreatedDate]
            FROM WorkItems
            WHERE [System.TeamProject]='VPA'
              AND [System.WorkItemType]='User Story'
              AND [System.State] <> 'Removed'
            ORDER BY [System.CreatedDate] DESC"""}
        r2 = requests.post(wiql_url, headers=headers, json=wiql_body, timeout=20)
        if r2.status_code != 200:
            raise Exception(f"WIQL query failed: {r2.status_code}")
        ids = [str(i["id"]) for i in r2.json().get("workItems", [])][:500]

    tracker_users = get_tracker_users()
    rows = []
    for i in range(0, len(ids), 200):
        batch = ids[i:i+200]
        url   = f"https://dev.azure.com/{US_ORG}/_apis/wit/workitems?ids={','.join(batch)}&api-version=7.1"
        det   = requests.get(url, headers=headers, timeout=20)
        if det.status_code != 200:
            continue
        for item in det.json().get("value", []):
            f        = item.get("fields", {})
            cb_raw   = f.get("System.CreatedBy",  {})
            at_raw   = f.get("System.AssignedTo", {})
            cb_name  = clean_person_name(cb_raw.get("displayName","") if isinstance(cb_raw,dict) else str(cb_raw))
            at_name  = clean_person_name(at_raw.get("displayName","") if isinstance(at_raw,dict) else str(at_raw))
            if tracker_users and not any(u.lower() in cb_name.lower() for u in tracker_users):
                continue
            raw_date = f.get("System.CreatedDate","").split("T")[0]
            try:
                fmt_date = datetime.strptime(raw_date, "%Y-%m-%d").strftime("%d-%b-%Y")
            except Exception:
                fmt_date = raw_date
            item_id = item.get("id","")
            rows.append({
                "Number"          : item_id,
                "Description"     : f.get("System.Title",""),
                "Assigned To"     : at_name,
                "Status"          : f.get("System.State",""),
                "Priority"        : f.get("Microsoft.VSTS.Common.Priority",""),
                "Created By"      : cb_name,
                "Created Date"    : fmt_date,
                "raw_created_date": raw_date,
                "item_type"       : "User Story",
                "number_url"      : f"https://dev.azure.com/{US_ORG}/{US_PROJECT}/_workitems/edit/{item_id}",
                "data_source"     : "azure_api",
                "status_authoritative": True,
            })
    return rows


_CSV_FIELDS = (
    "ID", "Work Item Type", "Created Date", "Created By", "Assigned To",
    "Title", "State", "Priority", "Resolved Date", "Tags",
)


def _persist_api_rows(rows: list[dict]) -> None:
    """Merge a successful API snapshot into the canonical daily CSV.

    The API query is capped, so older history is retained by ID.  The file is
    replaced atomically only after the complete merged CSV has been written.
    """
    existing = {}
    if US_CSV_PATH.exists():
        with US_CSV_PATH.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                item_id = str(row.get("ID") or row.get("Id") or "").strip()
                if item_id:
                    existing[item_id] = {field: row.get(field, "") for field in _CSV_FIELDS}
    for row in rows:
        item_id = str(row.get("Number") or "").strip()
        if not item_id:
            continue
        prior = existing.get(item_id, {})
        existing[item_id] = {
            "ID": item_id,
            "Work Item Type": "User Story",
            "Created Date": row.get("raw_created_date") or row.get("Created Date", ""),
            "Created By": row.get("Created By", ""),
            "Assigned To": row.get("Assigned To", ""),
            "Title": row.get("Description", ""),
            "State": row.get("Status", ""),
            "Priority": row.get("Priority", ""),
            "Resolved Date": prior.get("Resolved Date", ""),
            "Tags": prior.get("Tags", ""),
        }
    US_CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="aom-api-", suffix=".csv", dir=US_CSV_PATH.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=_CSV_FIELDS)
            writer.writeheader()
            writer.writerows(existing.values())
        os.replace(name, US_CSV_PATH)
    finally:
        if os.path.exists(name):
            os.unlink(name)


# ── Public entry point ────────────────────────────────────────────────────────

def load_user_stories_tracker(require_fresh: bool = False) -> list:
    """Fetch AOM/VPA user stories fresh — live API first, CSV fallback."""
    try:
        if date.today() >= BROWSER_AUTOMATION_DEFAULT_FROM:
            print("[UserStories] Mode: browser CSV automation (effective 28-Jan-2027)")
            try:
                from operations_center.module.ops_aom_user_stories_download import (
                    refresh_aom_csv_if_due,
                )
                result = refresh_aom_csv_if_due()
                if not result.get("success"):
                    print(
                        "[UserStories] Browser refresh failed; using existing CSV: "
                        f"{result.get('message', '')}"
                    )
            except Exception as browser_err:
                print(
                    f"[UserStories] Browser refresh raised {browser_err!r}; "
                    "using existing CSV"
                )
            return _load_from_csv()

        if USE_AZURE_API and AZURE_PAT:
            try:
                rows = _load_from_api()
                print(f"[UserStories] API -> {len(rows)} user stories")
                try:
                    _persist_api_rows(rows)
                except Exception as persist_err:
                    if require_fresh:
                        raise RuntimeError(
                            f"Azure user-story history update failed: {persist_err}"
                        ) from persist_err
                    print(f"[UserStories] API history update failed: {persist_err}")
                return rows
            except Exception as api_err:
                if require_fresh:
                    raise RuntimeError(f"Azure user-story API refresh failed: {api_err}") from api_err
                print(f"[UserStories] API failed ({api_err}), falling back to CSV")
                return _load_from_csv()
        else:
            return _load_from_csv()
    except Exception as e:
        if require_fresh:
            raise
        print(f"[UserStories] Collector error: {e}")
        return []


# Kept for import compatibility without doing network I/O as a module-import
# side effect. Active callers use load_user_stories_tracker().
user_stories = []
