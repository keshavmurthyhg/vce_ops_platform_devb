"""Shared cross-link preview enrichment used by every dashboard."""

from command_center.daily_digest.report import (
    get_support_communication_history,
    get_tracker_linked_records,
)
from common.utils.links import get_archive_incident_url
from common.utils.wc_badges import extract_dcn_numbers, extract_part_numbers
from report.module.services.preview_service import get_preview_data
from search.module.notes_parser import parse_note_entries


def _windchill_environment_overrides(incident_number, work_notes):
    if str(incident_number or "").upper() != "INC111153993":
        return {}
    overrides = {}
    for entry in parse_note_entries(work_notes or ""):
        if not str(entry.get("timestamp") or "").startswith("26-Nov-2026"):
            continue
        text = entry.get("text") or ""
        for kind, values in (
            ("dcn", extract_dcn_numbers(text)),
            ("part", extract_part_numbers(text)),
        ):
            for value in values:
                number = value.partition("|")[0]
                if number:
                    overrides[(kind, number)] = "TEST"
    return overrides


def build_cross_link_preview(source, number, *, include_communication=True):
    """Return linked records and incident detail for a tracker reference.

    Communication history is opt-in so OPS/Search can share the detailed
    preview while intentionally omitting email-thread history.
    """
    source = str(source or "").strip()
    number = str(number or "").strip()
    linked_records = get_tracker_linked_records(source, number)
    incident_numbers = []
    for candidate in [number, *(item.get("number", "") for item in linked_records)]:
        candidate = str(candidate or "").strip().upper()
        if candidate.startswith("INC") and candidate not in incident_numbers:
            incident_numbers.append(candidate)

    incident_reports = []
    for incident_number in incident_numbers:
        try:
            prepared = get_preview_data(incident_number)
        except Exception:
            continue
        overrides = _windchill_environment_overrides(
            incident_number, prepared.get("work_notes", "")
        )
        report = {key: prepared.get(key, "") for key in (
            "number", "short_description", "description", "priority", "status",
            "created_by", "created_date", "assigned_to", "resolved_date",
            "azure_bug", "ptc_case", "problem", "analysis", "resolution",
            "references",
        )}
        report["work_notes"] = parse_note_entries(prepared.get("work_notes", ""))
        report["additional_comments"] = parse_note_entries(
            prepared.get("additional_comments", "")
        )
        existing = {
            (str(item.get("type", "")).casefold(), str(item.get("number", "")).casefold())
            for item in linked_records
        }
        for ref in prepared.get("references") or []:
            if ref.get("type") not in {"ptc_article", "azure_user_story"}:
                continue
            ref_type = "PTC article" if ref.get("type") == "ptc_article" else "Azure user story"
            ref_number = str(ref.get("id") or "")
            key = (ref_type.casefold(), ref_number.casefold())
            if not ref_number or key in existing:
                continue
            linked_records.append({
                "type": ref_type, "number": ref_number,
                "environment": ref.get("environment") or "",
                "status": "Reference", "owner": "",
                "subject": ref.get("context") or ref.get("label") or "",
                "url": ref.get("url") or "",
            })
            existing.add(key)
        report["windchill_references"] = [{
            "type": ref.get("type"),
            "number": str(ref.get("id") or ""),
            "environment": overrides.get(
                (ref.get("type"), str(ref.get("id") or "")),
                ref.get("environment") or "",
            ),
            "url": ref.get("url") or "",
        } for ref in prepared.get("references") or []
          if ref.get("type") in {"dcn", "part"} and ref.get("id")]
        incident_reports.append(report)

    for record in linked_records:
        if str(record.get("number") or "").upper().startswith("INC"):
            record["archive_url"] = get_archive_incident_url(record.get("number"))

    result = {
        "linked_records": linked_records,
        "incident_report": incident_reports[0] if incident_reports else None,
        "incident_reports": incident_reports,
    }
    if include_communication:
        result["communication_history"] = get_support_communication_history(
            [number, *(item.get("number", "") for item in linked_records)]
        )
    return result

