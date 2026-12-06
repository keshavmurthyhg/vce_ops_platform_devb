"""
linkage_service.py
===================
Finds which vendor-ticket / Azure bug-or-story / support-email Gantt items
belong to a given SNOW incident, so incident closure can auto-resolve them
and include them in the closure Gantt report.

Three different linkage mechanisms, since each category is tracked
differently in gantt_data.json (see gantt/module/gantt_service.py):

  - Vendor tickets  — direct: synced vendor-ticket items already carry
                      `parent_ref` = the parent incident's SNOW number.
  - Azure bug/story — indirect: the incident's own SNOW resolution/work
                      notes usually contain a pasted Azure DevOps work-item
                      URL. Reuses the same URL regexes the `search` module
                      already uses to build its Azure Bug / Azure User Story
                      columns (search/module/data_loader.py), rather than
                      re-deriving that pattern here.
  - Support emails  — direct: gantt_service.py's `_extract_email_ref()`
                      already stamps a support email's `ref` with the
                      incident number / vendor-ticket number / Azure number
                      found in its subject — just match against the refs
                      collected from the two steps above (plus the incident
                      number itself).
"""

import re

from common.logger import setup_logger

logger = setup_logger("incident_closure")


def _digits(ref: str) -> str:
    return re.sub(r"\D", "", ref or "")


def _find_azure_ids(incident_number: str):
    """Return (bug_ids, story_ids) — sets of numeric Azure DevOps work-item
    ids referenced in the incident's own SNOW notes. Empty sets (not an
    error) when the incident isn't in Snow.xlsx or has no such links —
    Azure linkage is best-effort, unlike the direct parent_ref linkage."""
    try:
        from report.module.report_service import load_incident_data
        from search.module.data_loader import _AZURE_BUG_RE, _AZURE_VPA_RE
    except Exception as exc:
        logger.warning(f"Linkage: Azure regex/loader import failed — {exc}")
        return set(), set()

    try:
        raw = load_incident_data(incident_number)
    except Exception as exc:
        logger.info(f"Linkage: {incident_number} not in Snow.xlsx, skipping Azure note-scan — {exc}")
        return set(), set()

    resolution_notes = raw.get("resolution_notes", "") or raw.get("resolution notes", "")
    combined = "\n".join(filter(None, [
        raw.get("work_notes", "") or raw.get("work notes", ""),
        raw.get("additional_comments", "") or raw.get("additional comments", ""),
        resolution_notes,
    ]))

    bug_ids   = {m.group(1) for m in _AZURE_BUG_RE.finditer(resolution_notes)}
    story_ids = {m.group(1) for m in _AZURE_VPA_RE.finditer(combined)}
    return bug_ids, story_ids


def find_linked_items(incident_ref: str, gantt_items: list) -> dict:
    """Return {'vendor_tickets': [...], 'azure_items': [...], 'support_emails': [...]}
    — the Gantt line items (not yet resolved) linked to `incident_ref`
    (e.g. "INC110532380"). All three lists exclude items already resolved,
    since those don't need auto-resolving or re-listing."""
    incident_ref = (incident_ref or "").strip()

    vendor_tickets = [
        i for i in gantt_items
        if i.get("category") == "vendor_ticket"
        and i.get("parent_ref") == incident_ref
        and i.get("status") != "resolved"
    ]

    bug_ids, story_ids = _find_azure_ids(incident_ref)
    azure_items = [
        i for i in gantt_items
        if i.get("category") == "azure"
        and i.get("status") != "resolved"
        and (
            (i.get("ref", "").upper().startswith("AB-") and _digits(i["ref"]) in bug_ids)
            or (i.get("ref", "").upper().startswith("US-") and _digits(i["ref"]) in story_ids)
        )
    ]

    # A support email's ref (see gantt_service.py _extract_email_ref) is the
    # incident number, a vendor-ticket case number, or an Azure AB-/US- ref
    # pulled straight from its subject — match against all three.
    vendor_case_digits = {_digits(vt.get("ref", "")) for vt in vendor_tickets}
    azure_refs = {i.get("ref", "").upper() for i in azure_items}
    azure_digits = {_digits(r) for r in azure_refs}

    def _email_matches(ref: str) -> bool:
        ref = (ref or "").upper()
        if not ref:
            return False
        if ref == incident_ref.upper():
            return True
        if _digits(ref) and _digits(ref) in vendor_case_digits:
            return True
        if ref in azure_refs or (_digits(ref) and _digits(ref) in azure_digits):
            return True
        return False

    support_emails = [
        i for i in gantt_items
        if i.get("category") == "support"
        and i.get("status") != "resolved"
        and _email_matches(i.get("ref", ""))
    ]

    return {
        "vendor_tickets": vendor_tickets,
        "azure_items": azure_items,
        "support_emails": support_emails,
    }
