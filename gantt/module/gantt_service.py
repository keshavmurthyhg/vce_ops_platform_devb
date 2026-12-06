# =============================================================================
#  GANTT CHART — SERVICE LAYER
#  gantt/module/gantt_service.py
#
#  Data sources
#  ─────────────────────────────────────────────────────────────────────────────
#  SNOW Incidents     data/Snow.xlsx  (active, assigned to TRACKER_USERS only)
#  Vendor Tickets     extracted from SNOW "Vendor Ticket" field;
#                     priority looked up from data/Ptc.csv by case number
#  Azure Bugs         ops_center_azure_loader.load_azure_tracker() — live Azure
#                     DevOps API, falls back to data/Azure.csv
#  Azure User Stories ops_user_stories_collector.load_user_stories_tracker() —
#                     live Azure DevOps API (valid through Dec-2026), falls
#                     back to data/AOM_user_stories.csv
#  Integration fails  data/history/integration_failures_history.csv  (OPS PROD)
#                     data/history/transactions_history.csv  (WM — PROD default)
#                     Combined, deduplicated, last 14 days only
#  Support emails     data/history/support_emails_history.csv
#                     "Action Required" category, past/next 14 days only
#
#  Filters
#  ─────────────────────────────────────────────────────────────────────────────
#  SNOW               Active incidents assigned to TRACKER_USERS (common/config.py)
#  Vendor Tickets     non-blank vendor ticket field; priority/status from
#                     Ptc.csv — hidden once its CURRENT Ptc.csv status is closed
#  Azure Bugs/Stories Created by TRACKER_USERS (same group filter as Operations
#                     Center's "Azure Bugs & Stories" tile); status other than
#                     Closed/Resolved (CLOSED_STATUSES below)
#  Integration OPS    Environment == PROD; last 14 days; deduped by (integration, date_day)
#  Integration WM     non-success transactions, PROD by default, last 14 days
#  Support            Categories contains "Action Required"; within ±14 days
#
#  Reference links (incident / vendor_ticket / azure) are all built through
#  common/utils/links.py — see _make_ref_url() below.
# =============================================================================

import os
import re
import time
import uuid
import pandas as pd
from datetime import date, datetime, timedelta

from common.logger import setup_logger
from common.config import TRACKER_USERS, SNOW_INSTANCE
from common.utils.links import get_url, parse_ptc_cases

logger = setup_logger("gantt")

# ── Tracker user slugs (SNOW incident assigned-to filter) ─────────────────────
_TRACKER = [u.strip().lower() for u in TRACKER_USERS]

# ── Rolling window for date-scoped categories (integration failures) ─────────
INTEGRATION_WINDOW_DAYS = 14

# ── Status buckets ────────────────────────────────────────────────────────────
CLOSED_STATUSES = {
    "resolved", "closed", "cancelled", "canceled",
    "done", "won't fix", "wont fix", "duplicate", "rejected",
}

_WM_TX_SUCCESS = {"complete", "success", "completed", "done"}

_STATUS_MAP = {
    "on hold":              "open",
    "new":                  "in_progress",
    "open":                 "in_progress",
    "active":               "in_progress",
    "approved":             "in_progress",
    "committed":            "in_progress",
    "in progress":          "in_progress",
    "information received": "in_progress",
    "spr filed":            "blocked",
    "pending":              "open",
    "pending vendor":       "blocked",
    "error":                "blocked",
    "failed":               "blocked",
}

# ── Priority normalisation ────────────────────────────────────────────────────
_PRIORITY_MAP = {
    "1": "P1",  "2": "P2",  "3": "P3",  "4": "P4",
    "p1": "P1", "p2": "P2", "p3": "P3", "p4": "P4",
    "priority 1": "P1", "priority 2": "P2", "priority 3": "P3", "priority 4": "P4",
    "1 - critical": "P1", "2 - high": "P2",
    "3 - moderate": "P3", "3 - medium": "P3", "4 - low": "P4",
    "severity 1": "P1", "severity 2": "P2", "severity 3": "P3", "severity 4": "P4",
    "critical": "P1", "high": "P2", "medium": "P3", "low": "P4",
}

_VENDOR_TICKET_BLANKS = {"", "nan", "none", "0", "n/a", "na", "-"}

# ── Module-level PTC priority cache ──────────────────────────────────────────
_ptc_priority_cache: dict | None = None


def _map_priority(raw: str) -> str:
    return _PRIORITY_MAP.get(str(raw).strip().lower(), "P3")


def _map_status(raw: str) -> str:
    return _STATUS_MAP.get(str(raw).strip().lower(), "open")


def _is_tracker_user(name: str) -> bool:
    n = str(name).strip().lower()
    return any(u in n for u in _TRACKER)


def _to_iso(raw, fallback: str) -> str:
    if not raw:
        return fallback
    s = str(raw).strip()
    if not s or s.lower() in ("nan", "nat", "none", ""):
        return fallback
    m = re.search(r"(\d{4}-\d{2}-\d{2})", s)
    if m:
        return m.group(1)
    for fmt in ("%d-%b-%Y", "%m/%d/%Y", "%d/%m/%Y", "%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(s[:20], fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return fallback


def _csv_safe(path: str) -> bool:
    return os.path.exists(path) and os.path.getsize(path) > 0


def _extract_wc_number(raw: str) -> str:
    """WM transaction 'object' values are a Windchill number/filename
    followed by a comma-separated human-readable description, e.g.
    "56726158, NIPPLE;with orifice;1 mm, VOE, 01.4 (Design)" or
    "53886653.CATDrawing, VOE, 03.2" — the description isn't part of the
    identifier and breaks a paste into Windchill's global search bar.
    Keep only the leading token, which also preserves any CAD file
    extension (.prt/.asm/.drw/CATPart/CATProduct/CATDrawing/etc.) since
    those always sit before the first comma, not after."""
    return str(raw).split(",", 1)[0].strip()


# ── Reference URL builder (delegates to common/utils/links.py) ───────────────

def _make_ref_url(category: str, ref: str) -> str:
    """
    Build the clickable URL for a gantt ref, reusing the shared link builders
    in common/utils/links.py instead of hand-rolling URLs per module.
    """
    if not ref:
        return ""
    r = ref.strip()
    if category == "incident":
        return get_url("incident", r) or ""
    elif category == "vendor_ticket":
        # Some "vendor tickets" are actually SNOW refs (INC/CHG/PRB/...);
        # everything else is a PTC case number (Ptc.csv "case number").
        if re.match(r"^(INC|CHG|PRB|RITM|REQ)\d+", r, re.IGNORECASE):
            return get_url("incident", r) or ""
        cases = parse_ptc_cases(r)
        if cases:
            return get_url("ptc case", cases[0][1]) or ""
        return ""
    elif category == "azure":
        if re.match(r"^US-", r, re.IGNORECASE):
            story_id = re.sub(r"^US-", "", r, flags=re.IGNORECASE).strip()
            return get_url("azure_vpa", story_id) or "" if story_id.isdigit() else ""
        if re.match(r"^AB-", r, re.IGNORECASE):
            bug_id = re.sub(r"^AB-", "", r, flags=re.IGNORECASE).strip()
            return get_url("azure bug", bug_id) or "" if bug_id.isdigit() else ""
        return ""
    else:
        return ""


# ── Support-email ref extraction ──────────────────────────────────────────────
#  Support-email subjects usually name the incident/vendor-ticket/Azure item
#  they're about — pull that out instead of repeating the (already shown as
#  title) subject line in the Ref # column. Same identifier this will later
#  use to auto-resolve a support email alongside its incident.
#
#  Two ways each reference shows up: an explicit prefixed token already in
#  the subject text (kept verbatim, e.g. "C18083297", "AB-1234", "US-5678"),
#  or a bare number following a keyword with no prefix of its own (e.g.
#  "Case # 17921345", "User Story 784159", "Bug 12345") — those are reported
#  as the bare digits, matching how the subject itself names them.
_EMAIL_REF_INCIDENT     = re.compile(r"\bINC\d{6,}\b", re.IGNORECASE)
_EMAIL_REF_VENDOR_C     = re.compile(r"\bC\d{6,9}\b")
_EMAIL_REF_VENDOR_CASE  = re.compile(r"\bCase\s*#?\s*(\d{6,9})\b", re.IGNORECASE)
_EMAIL_REF_AZURE_BUG    = re.compile(r"\bAB-(\d{3,8})\b", re.IGNORECASE)
_EMAIL_REF_AZURE_STORY  = re.compile(r"\bUS-(\d{3,8})\b", re.IGNORECASE)
_EMAIL_REF_USER_STORY   = re.compile(r"\bUser\s+Story\s+(\d{3,8})\b", re.IGNORECASE)
_EMAIL_REF_BUG          = re.compile(r"\bBug\s+(\d{3,8})\b", re.IGNORECASE)


def _extract_email_ref(subject: str):
    """Return (ref, ref_url) for the first incident/vendor-ticket/Azure
    reference found in an email subject, or (None, '') if none matched."""
    subject = subject or ""

    m = _EMAIL_REF_INCIDENT.search(subject)
    if m:
        ref = m.group(0).upper()
        return ref, get_url("incident", ref) or ""

    m = _EMAIL_REF_VENDOR_C.search(subject)
    if m:
        ref = m.group(0).upper()
        cases = parse_ptc_cases(ref)
        return ref, (get_url("ptc case", cases[0][1]) if cases else "") or ""

    m = _EMAIL_REF_VENDOR_CASE.search(subject)
    if m:
        digits = m.group(1)
        return digits, get_url("ptc case", digits) or ""

    m = _EMAIL_REF_AZURE_BUG.search(subject)
    if m:
        digits = m.group(1)
        return f"AB-{digits}", get_url("azure bug", digits) or ""

    m = _EMAIL_REF_AZURE_STORY.search(subject)
    if m:
        digits = m.group(1)
        return f"US-{digits}", get_url("azure_vpa", digits) or ""

    m = _EMAIL_REF_USER_STORY.search(subject)
    if m:
        digits = m.group(1)
        return digits, get_url("azure_vpa", digits) or ""

    m = _EMAIL_REF_BUG.search(subject)
    if m:
        digits = m.group(1)
        return digits, get_url("azure bug", digits) or ""

    return None, ""


def _build_ref_links(category: str, ref: str) -> list:
    """
    Return [{"ref": display, "url": url}, ...] for a gantt ref — usually one
    entry, but for a vendor ticket holding multiple comma-separated PTC case
    numbers (e.g. "17979095, 17993513, 18004286, 18007960") this splits it
    into one entry per case so each is individually clickable, instead of a
    single link that only ever opens the first case (see _make_ref_url()).
    """
    if not ref:
        return []
    r = ref.strip()
    if category == "vendor_ticket" and not re.match(r"^(INC|CHG|PRB|RITM|REQ)\d+", r, re.IGNORECASE):
        cases = parse_ptc_cases(r)
        if len(cases) > 1:
            return [{"ref": disp, "url": get_url("ptc case", num) or ""} for disp, num in cases]
    return [{"ref": r, "url": _make_ref_url(category, r)}]


# ── PTC priority / status lookup (for vendor tickets) ────────────────────────

def _load_ptc_priority_lookup() -> dict:
    """
    Build {case_number_lower: {priority, status}} from Ptc.csv.
    Vendor ticket numbers in SNOW are expected to match PTC case numbers.
    """
    global _ptc_priority_cache
    if _ptc_priority_cache is not None:
        return _ptc_priority_cache
    _ptc_priority_cache = {}
    try:
        df = pd.read_csv("data/Ptc.csv", dtype=str, engine="python")
        df.columns = df.columns.str.strip().str.lower()
        df = df.fillna("")
        for _, r in df.iterrows():
            case_num = str(r.get("case number", "")).strip()
            if not case_num or case_num == "nan":
                continue
            _ptc_priority_cache[case_num.lower()] = {
                "priority": str(r.get("severity", "")).strip(),
                "status":   str(r.get("status",   "")).strip(),
            }
        logger.info(f"PTC priority lookup: {len(_ptc_priority_cache)} cases")
    except Exception as exc:
        logger.warning(f"PTC priority lookup from Ptc.csv failed: {exc}")
    return _ptc_priority_cache


def _resolve_vendor_ticket_ptc(vt: str, ptc_lookup: dict, fallback_priority: str, fallback_status: str):
    """
    Resolve (status, priority, all_closed) for a vendor ticket field that may
    hold several comma-separated PTC case numbers.

    The naive `ptc_lookup.get(vt.lower())` only ever matches a *single*-case
    vendor ticket, because Ptc.csv is keyed by one case number per row — a
    joined string like "17979095, 17993513, 18004286, 18007960" never matches
    any key, so multi-case tickets silently fell back to the parent incident's
    priority (or the P3 default). This looks up each case individually.

    all_closed is True only when every parsed case resolves to a closed
    status, so the ticket is hidden only once nothing about it is still open
    in Ptc.csv (falls back to False — i.e. keep showing it — when no case
    matched at all, same as the previous single-lookup behaviour).
    """
    cases   = parse_ptc_cases(vt)
    matched = [ptc_lookup[disp.lower()] for disp, _num in cases if disp.lower() in ptc_lookup]
    if not matched:
        info = ptc_lookup.get(vt.lower(), {})
        if info:
            matched = [info]

    if not matched:
        return fallback_status, fallback_priority, False

    statuses   = [m.get("status", "") for m in matched if m.get("status")]
    priorities = [m.get("priority", "") for m in matched if m.get("priority")]

    all_closed  = bool(statuses) and all(s.strip().lower() in CLOSED_STATUSES for s in statuses)
    open_status = next((s for s in statuses if s.strip().lower() not in CLOSED_STATUSES), None)
    status      = open_status or (statuses[0] if statuses else fallback_status)

    priority = min(priorities, key=lambda p: {"P1": 1, "P2": 2, "P3": 3, "P4": 4}.get(_map_priority(p), 5)) \
        if priorities else fallback_priority

    return status, priority, all_closed


# ── SNOW: load active incidents assigned to tracker users from Snow.xlsx ─────

def _load_snow_all_active() -> list:
    """
    Load active (non-closed) incidents from Snow.xlsx, restricted to
    TRACKER_USERS (same "Assigned To" substring match used by
    operations_center's incident/PTC loaders — see _is_tracker_user()).
    """
    try:
        snow = pd.read_excel("data/Snow.xlsx", engine="openpyxl")
        snow.columns = snow.columns.str.strip().str.lower()
        snow = snow.fillna("")

        _vt_cols = ("vendor ticket", "u_vendor_reference", "vendor_ticket",
                    "vendor reference", "external ticket")

        result = []
        for _, r in snow.iterrows():
            status_raw = str(r.get("incident state", "")).strip()
            if status_raw.lower() in CLOSED_STATUSES:
                continue
            ref = str(r.get("number", "")).strip()
            if not ref or ref == "nan":
                continue
            assigned_to = str(r.get("assigned to", "")).strip()
            if not _is_tracker_user(assigned_to):
                continue

            # Vendor ticket: first non-blank column wins
            vt = ""
            for vc in _vt_cols:
                if vc in snow.columns:
                    vt = str(r.get(vc, "")).strip()
                    if vt and vt.lower() not in _VENDOR_TICKET_BLANKS:
                        break

            result.append({
                "Number":        ref,
                "Description":   str(r.get("short description",
                                           r.get("description", ""))).strip(),
                "Status":        status_raw,
                "Priority":      str(r.get("priority", "")).strip(),
                "Assigned To":   assigned_to,
                "Vendor Ticket": vt,
                "Created Date":  str(r.get("created",
                                  r.get("opened", r.get("opened at", "")))).strip(),
                "Created By":    str(r.get("opened by",
                                  r.get("created by", ""))).strip(),
            })
        logger.info(f"Snow direct load: {len(result)} active incidents (tracker users only)")
        return result
    except Exception as exc:
        logger.error(f"Snow.xlsx direct load failed: {exc}", exc_info=True)
        return []


# ── Azure Bugs & User Stories — live loaders (group filter applied inside) ───
#  Both reuse the exact same loaders Operations Center's "Azure Bugs &
#  Stories" tile is built from, so the two views stay in sync. Each returns
#  EVERY status for items created by TRACKER_USERS — callers decide what
#  counts as "active" (see CLOSED_STATUSES).
#
#  A single /api/gantt/sync call fetches each of these twice (once via
#  get_current_source_statuses(), once via build_gantt_items_from_ops()) —
#  a short cache avoids doubling the live Azure DevOps API round-trip
#  within one sync click while still refetching on the next one.
_AZURE_CACHE_TTL = 30  # seconds
_azure_bug_cache:   tuple | None = None  # (fetched_at, rows)
_azure_story_cache: tuple | None = None  # (fetched_at, rows)


def _load_azure_bug_rows() -> list:
    """Azure Bugs — live Azure DevOps API, falls back to data/Azure.csv."""
    global _azure_bug_cache
    if _azure_bug_cache and time.time() - _azure_bug_cache[0] < _AZURE_CACHE_TTL:
        return _azure_bug_cache[1]
    try:
        from operations_center.module.ops_center_azure_loader import load_azure_tracker
        rows = load_azure_tracker()
        _azure_bug_cache = (time.time(), rows)
        return rows
    except Exception as exc:
        logger.warning(f"Azure bug load failed: {exc}")
        return _azure_bug_cache[1] if _azure_bug_cache else []


def _load_azure_story_rows() -> list:
    """Azure User Stories — live Azure DevOps API (PAT valid through
    Dec-2026), falls back to data/AOM_user_stories.csv."""
    global _azure_story_cache
    if _azure_story_cache and time.time() - _azure_story_cache[0] < _AZURE_CACHE_TTL:
        return _azure_story_cache[1]
    try:
        from operations_center.module.ops_user_stories_collector import load_user_stories_tracker
        rows = load_user_stories_tracker()
        _azure_story_cache = (time.time(), rows)
        return rows
    except Exception as exc:
        logger.warning(f"Azure user story load failed: {exc}")
        return _azure_story_cache[1] if _azure_story_cache else []


# ── Build candidate gantt items ───────────────────────────────────────────────

def build_gantt_items_from_ops() -> list:
    """
    Return list of gantt item dicts ready for upsert.
    Only ACTIVE (non-closed) items are returned.
    Deduplication key: (category, ref)
    """
    today = date.today().isoformat()
    items: list = []

    # ══════════════════════════════════════════════════════════════════════════
    #  1. SNOW Incidents — ALL active, no assigned-to pre-filter
    #  1b. Vendor Tickets — for incidents with a non-blank Vendor Ticket field
    #      Priority sourced from Ptc.csv (vendor ticket = PTC case number)
    # ══════════════════════════════════════════════════════════════════════════
    try:
        ptc_lookup = _load_ptc_priority_lookup()
        raw        = _load_snow_all_active()
        inc_cnt    = 0
        vt_cnt     = 0

        for row in raw:
            status_raw = str(row.get("Status", "")).strip()
            # double-check closed filter (already done in loader but be safe)
            if status_raw.lower() in CLOSED_STATUSES:
                continue
            ref = str(row.get("Number", "")).strip()
            if not ref:
                continue

            # ── SNOW Incident ──────────────────────────────────────────────────
            items.append({
                "id":             str(uuid.uuid4()),
                "category":       "incident",
                "title":          str(row.get("Description", "")).strip() or ref,
                "ref":            ref,
                "ref_url":        _make_ref_url("incident", ref),
                "status":         _map_status(status_raw),
                "priority":       _map_priority(row.get("Priority", "")),
                "owner":          str(row.get("Assigned To", "")).strip(),
                "created_by":     str(row.get("Created By", "")).strip(),
                "start_date":     _to_iso(row.get("Created Date", ""), today),
                "end_date":       None,
                "daily_progress": {},
                "source":         "snow",
                "source_type":    "SNOW",
                "source_status":  status_raw,
            })
            inc_cnt += 1

            # ── Vendor Ticket — priority/status from Ptc.csv ──────────────────
            # Only listed while its CURRENT Ptc.csv status is still active —
            # a vendor ticket already closed in Ptc.csv is not shown. Each
            # case number (there may be several, comma-separated) is looked
            # up individually via _resolve_vendor_ticket_ptc() instead of
            # matching the whole joined string against Ptc.csv.
            vt = str(row.get("Vendor Ticket", "")).strip()
            if vt.lower() not in _VENDOR_TICKET_BLANKS:
                vt_status, vt_priority, all_closed = _resolve_vendor_ticket_ptc(
                    vt, ptc_lookup, row.get("Priority", ""), status_raw)
                if all_closed:
                    continue
                items.append({
                    "id":             str(uuid.uuid4()),
                    "category":       "vendor_ticket",
                    "title":          str(row.get("Description", "")).strip() or vt,
                    "ref":            vt,
                    "ref_url":        _make_ref_url("vendor_ticket", vt),
                    "ref_links":      _build_ref_links("vendor_ticket", vt),
                    "status":         _map_status(vt_status),
                    "priority":       _map_priority(vt_priority),
                    "owner":          str(row.get("Assigned To", "")).strip(),
                    "created_by":     str(row.get("Created By", "")).strip(),
                    "start_date":     _to_iso(row.get("Created Date", ""), today),
                    "end_date":       None,
                    "daily_progress": {},
                    "source":         "snow",
                    "source_type":    "SNOW_VENDOR",
                    "source_status":  vt_status,
                    "parent_ref":     ref,
                })
                vt_cnt += 1

        logger.info(f"Gantt sync: {inc_cnt} SNOW incidents, {vt_cnt} vendor tickets")
    except Exception as exc:
        logger.error(f"Gantt sync: SNOW/vendor load failed — {exc}", exc_info=True)

    # ══════════════════════════════════════════════════════════════════════════
    #  2. Azure Bugs & User Stories
    #     Created by TRACKER_USERS (same group filter as Operations Center's
    #     "Azure Bugs & Stories" tile); status other than Closed/Resolved.
    # ══════════════════════════════════════════════════════════════════════════
    before = len(items)
    try:
        for row in _load_azure_bug_rows():
            status_raw = str(row.get("Status", "")).strip()
            if status_raw.lower() in CLOSED_STATUSES:
                continue
            num = str(row.get("Number", "")).strip()
            if not num or num == "nan":
                continue
            ref = f"AB-{num}"
            items.append({
                "id":             str(uuid.uuid4()),
                "category":       "azure",
                "title":          str(row.get("Description", "")).strip() or ref,
                "ref":            ref,
                "ref_url":        _make_ref_url("azure", ref),
                "status":         _map_status(status_raw),
                "priority":       _map_priority(row.get("Priority", "")),
                "owner":          str(row.get("Assigned To", "")).strip(),
                "created_by":     str(row.get("Created By", "")).strip(),
                "item_type":      "Bug",
                "start_date":     _to_iso(row.get("Created Date", ""), today),
                "end_date":       None,
                "daily_progress": {},
                "source":         "ops_center",
                "source_type":    "AZURE_BUG",
                "source_status":  status_raw,
            })
    except Exception as exc:
        logger.error(f"Gantt sync: Azure bugs failed — {exc}", exc_info=True)

    try:
        for row in _load_azure_story_rows():
            status_raw = str(row.get("Status", "")).strip() or "Active"
            if status_raw.lower() in CLOSED_STATUSES:
                continue
            num = str(row.get("Number", "")).strip()
            if not num or num == "nan":
                continue
            ref = f"US-{num}"
            items.append({
                "id":             str(uuid.uuid4()),
                "category":       "azure",
                "title":          str(row.get("Description", "")).strip() or ref,
                "ref":            ref,
                "ref_url":        _make_ref_url("azure", ref),
                "status":         _map_status(status_raw),
                "priority":       _map_priority(row.get("Priority", "")),
                "owner":          str(row.get("Assigned To", "")).strip(),
                "created_by":     str(row.get("Created By", "")).strip(),
                "item_type":      row.get("item_type") or "User Story",
                "start_date":     _to_iso(row.get("Created Date", ""), today),
                "end_date":       None,
                "daily_progress": {},
                "source":         "ops_center",
                "source_type":    "AOM",
                "source_status":  status_raw,
            })
    except Exception as exc:
        logger.error(f"Gantt sync: Azure user stories failed — {exc}", exc_info=True)

    logger.info(f"Gantt sync: {len(items) - before} Azure bugs + user stories (group filter)")

    # ══════════════════════════════════════════════════════════════════════════
    #  3. Integration Failures — OPS (PROD) + WM (PROD), deduplicated
    # ══════════════════════════════════════════════════════════════════════════
    before = len(items)
    _load_integration_items(items, today)
    logger.info(f"Gantt sync: {len(items) - before} integration failures + WM transactions")

    # ══════════════════════════════════════════════════════════════════════════
    #  4. Support Emails — "Action Required", within ±14 days
    # ══════════════════════════════════════════════════════════════════════════
    try:
        from operations_center.module.ops_center_data_loader import load_support_mails
        raw      = load_support_mails()
        before   = len(items)
        date_min = (date.today() - timedelta(days=14)).isoformat()
        date_max = (date.today() + timedelta(days=14)).isoformat()

        for row in raw:
            if "Action Required" not in str(row.get("Categories", "")):
                continue
            received_iso = _to_iso(str(row.get("Date Received", "")).strip(), "")
            if received_iso and (received_iso < date_min or received_iso > date_max):
                continue
            subject = str(row.get("Subject", "")).strip()
            name    = str(row.get("Name",    "")).strip()
            title   = subject or name or "Support Email"
            extracted_ref, extracted_url = _extract_email_ref(subject)
            ref     = extracted_ref or subject[:80]
            if not ref:
                continue
            items.append({
                "id":             str(uuid.uuid4()),
                "category":       "support",
                "title":          title,
                "ref":            ref,
                "ref_url":        extracted_url,
                "entry_id":       str(row.get("entry_id", "")).strip(),
                "store_id":       str(row.get("store_id", "")).strip(),
                "status":         "open",
                "priority":       "P3",
                "owner":          name,
                "start_date":     received_iso or today,
                "end_date":       None,
                "daily_progress": {},
                "source":         "ops_center",
                "source_type":    "SUPPORT",
                "source_status":  "Action Required",
            })
        logger.info(f"Gantt sync: {len(items) - before} support emails (±14 days)")
    except Exception as exc:
        logger.error(f"Gantt sync: support email load failed — {exc}", exc_info=True)

    logger.info(f"Gantt sync: {len(items)} total candidates")
    return items


# ── Integration items: OPS PROD + WM, combined and deduplicated ───────────────

def _load_integration_items(items: list, today: str) -> None:
    """
    OPS failures: PROD only, last INTEGRATION_WINDOW_DAYS days, deduped by (integration_name, date_day).
    WM transactions: non-success, PROD by default, last INTEGRATION_WINDOW_DAYS days, deduped by tx_id.
    """
    seen_integ: set = set()
    date_min = (date.today() - timedelta(days=INTEGRATION_WINDOW_DAYS)).isoformat()

    fail_path = os.path.join("data", "history", "integration_failures_history.csv")
    if _csv_safe(fail_path):
        try:
            df = pd.read_csv(fail_path, dtype=str).fillna("")
            for _, r in df.iterrows():
                if str(r.get("Environment", "")).strip().upper() != "PROD":
                    continue
                subject     = str(r.get("Subject",     "")).strip()
                integration = str(r.get("Integration", "")).strip()
                date_day    = _to_iso(str(r.get("Failure Time", "")).strip(), today)
                if date_day < date_min:
                    continue
                dedup_key   = (integration or subject[:60], date_day)
                if dedup_key in seen_integ:
                    continue
                seen_integ.add(dedup_key)
                # Ref # is the short integration name (POTS/KOLA/RAPID/...);
                # Title is the actual error text — previously swapped, which
                # left Ref # showing a whole overloaded subject line and
                # Title showing just the bare integration name.
                ref   = integration or subject[:80] or "Integration Failure"
                title = subject or integration or "Integration Failure"
                if not ref:
                    continue
                items.append({
                    "id":               str(uuid.uuid4()),
                    "category":         "integration",
                    "title":            title,
                    "ref":              ref,
                    "ref_url":          "",
                    "integration_name": ref,
                    "object_number":    str(r.get("Object Number", "")).strip(),
                    "status":           "open",
                    "priority":         "P2",
                    "owner":            "",
                    "start_date":       date_day,
                    "end_date":         None,
                    "daily_progress":   {},
                    "source":           "ops_center",
                    "source_type":      "INTEGRATION",
                    "source_status":    "PROD Error",
                })
        except Exception as exc:
            logger.warning(f"Integration failures CSV failed: {exc}")
    else:
        try:
            from operations_center.module.ops_center_data_loader import load_integration_failures
            for row in load_integration_failures():
                if str(row.get("Environment", "")).upper() != "PROD":
                    continue
                subject     = str(row.get("Subject", row.get("subject", ""))).strip()
                integration = str(row.get("Integration", "")).strip()
                date_day    = _to_iso(str(row.get("Failure Time", "")).strip(), today)
                if date_day < date_min:
                    continue
                dedup_key   = (integration or subject[:60], date_day)
                if dedup_key in seen_integ:
                    continue
                seen_integ.add(dedup_key)
                ref   = integration or subject[:80] or "Integration Failure"
                title = subject or integration or "Integration Failure"
                if not ref:
                    continue
                items.append({
                    "id":               str(uuid.uuid4()),
                    "category":         "integration",
                    "title":            title,
                    "ref":              ref,
                    "ref_url":          "",
                    "integration_name": ref,
                    "object_number":    str(row.get("Object Number", row.get("object_number", ""))).strip(),
                    "status":           "open",
                    "priority":         "P2",
                    "owner":            "",
                    "start_date":       date_day,
                    "end_date":         None,
                    "daily_progress":   {},
                    "source":           "ops_center",
                    "source_type":      "INTEGRATION",
                    "source_status":    "PROD Error",
                })
        except Exception as exc:
            logger.warning(f"Integration failures loader fallback failed: {exc}")

    tx_path = os.path.join("data", "history", "transactions_history.csv")
    if not _csv_safe(tx_path):
        return
    try:
        df      = pd.read_csv(tx_path, dtype=str).fillna("")
        seen_tx: set = set()
        for _, r in df.iterrows():
            tx_status = str(r.get("status", "")).strip().lower()
            tx_state  = str(r.get("state",  "")).strip().lower()
            if tx_status in _WM_TX_SUCCESS or tx_state in _WM_TX_SUCCESS:
                continue
            tx_id = str(r.get("tx_id", "")).strip()
            if not tx_id or tx_id in seen_tx:
                continue
            tx_date_day = _to_iso(r.get("time", ""), today)
            if tx_date_day < date_min:
                continue
            seen_tx.add(tx_id)
            action   = str(r.get("action", "")).strip()
            obj      = str(r.get("object", "")).strip()
            target   = str(r.get("target", "")).strip()
            title    = " — ".join(filter(None, [action, obj])) or f"Transaction {tx_id}"
            # `ref` stays the unique transaction id — it's the sync/dedup key
            # (see gantt_routes.py sync_from_ops, matches by (category, ref)),
            # and multiple transactions can share the same target, so target
            # can't be the key itself. `integration_name` is what's actually
            # shown to the user (see _display_ref/_display_title in
            # gantt_routes.py and gantt.js render()).
            ref      = f"TX-{tx_id}"
            gantt_st = "blocked" if tx_status in ("error", "failed") else "in_progress"
            items.append({
                "id":               str(uuid.uuid4()),
                "category":         "integration",
                "title":            title,
                "ref":              ref,
                "ref_url":          "",
                "integration_name": target or action or "Integration",
                "object_number":    _extract_wc_number(obj) if obj and obj != "N/A" else "",
                "status":           gantt_st,
                "priority":         "P2",
                "owner":            "",
                "start_date":       tx_date_day,
                "end_date":         None,
                "daily_progress":   {},
                "source":           "wm",
                "source_type":      "WM_TRANSACTION",
                "source_status":    str(r.get("status", "")).strip(),
            })
    except Exception as exc:
        logger.warning(f"WM transactions CSV failed: {exc}")


# ── Current-status lookup (for syncing existing gantt items) ──────────────────

def get_current_source_statuses() -> dict:
    """
    Return {(category, ref): source_status_string}.
    Used by the sync route to detect items closed/reopened since last sync.
    """
    result: dict = {}

    # SNOW incidents and vendor tickets
    try:
        for row in _load_snow_all_active():
            ref        = str(row.get("Number", "")).strip()
            status_raw = str(row.get("Status", "")).strip()
            if ref:
                result[("incident", ref)] = status_raw
            vt = str(row.get("Vendor Ticket", "")).strip()
            if vt and vt.lower() not in _VENDOR_TICKET_BLANKS:
                vt_status, _vt_priority, _all_closed = _resolve_vendor_ticket_ptc(
                    vt, _load_ptc_priority_lookup(), "", status_raw)
                result[("vendor_ticket", vt)] = vt_status
    except Exception as exc:
        logger.warning(f"Status lookup: SNOW failed — {exc}")

    # Azure Bugs & User Stories
    try:
        for row in _load_azure_bug_rows():
            num, status_raw = str(row.get("Number", "")).strip(), str(row.get("Status", "")).strip()
            if num and status_raw:
                result[("azure", f"AB-{num}")] = status_raw
    except Exception as exc:
        logger.warning(f"Status lookup: Azure bugs failed — {exc}")

    try:
        for row in _load_azure_story_rows():
            num, status_raw = str(row.get("Number", "")).strip(), str(row.get("Status", "")).strip()
            if num and status_raw:
                result[("azure", f"US-{num}")] = status_raw
    except Exception as exc:
        logger.warning(f"Status lookup: Azure user stories failed — {exc}")

    logger.info(f"Status lookup: {len(result)} items checked")
    return result
