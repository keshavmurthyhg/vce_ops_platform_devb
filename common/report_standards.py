"""Shared typography and record-link standards for generated reports."""

from common.utils.links import get_url

REPORT_FONT = "Calibri"
REPORT_BODY_PT = 11
REPORT_SECTION_PT = 12
REPORT_TITLE_PT = 14


def record_link(record_type, number):
    """Return the canonical URL for a supported incident-related record."""
    kind = str(record_type or "").strip().casefold()
    if "incident" in kind or kind in {"snow", "inc"}:
        return get_url("incident", number)
    if "azure" in kind or "bug" in kind or "user story" in kind or kind in {"ado", "aom"}:
        return get_url("azure bug", number)
    if "ptc" in kind or "case" in kind:
        return get_url("ptc case", number)
    return None


def is_incident(record_type, number):
    return "incident" in str(record_type or "").casefold() or str(number or "").upper().startswith("INC")


def status_colors(status):
    value = str(status or "").casefold()
    if "active" in value:
        return "FEF9C3", "854D0E"
    if any(word in value for word in ("resolved", "closed", "sent", "success")):
        return "DCFCE7", "166534"
    if any(word in value for word in ("fail", "critical", "action required", "reject")):
        return "FEE2E2", "B91C1C"
    if any(word in value for word in ("hold", "await", "pending")):
        return "FEF3C7", "92400E"
    if any(word in value for word in ("verification", "approved")):
        return "EDE9FE", "6D28D9"
    return "DBEAFE", "1D4ED8"
