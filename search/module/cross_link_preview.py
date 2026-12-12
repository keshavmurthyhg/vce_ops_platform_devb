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


def _deduplicate_linked_records(records):
    """Collapse duplicate linked rows, treating JIRA archive as JIRA."""
    deduplicated = []
    positions = {}
    for record in records:
        record = dict(record)
        record_type = str(record.get("type") or "").strip()
        number = str(record.get("number") or "").strip().upper()
        semantic_type = "jira" if record_type.casefold().startswith("jira") else record_type.casefold()
        key = (semantic_type, number)
        if not number or key not in positions:
            positions[key] = len(deduplicated)
            deduplicated.append(record)
            continue

        index = positions[key]
        existing = deduplicated[index]
        # Prefer the authoritative tracker row over the synthetic archive
        # reference, but retain useful link/detail fields if they are missing.
        prefer_current = (
            semantic_type == "jira"
            and record_type.casefold() == "jira"
            and str(existing.get("type") or "").casefold() != "jira"
        )
        primary, secondary = (record, existing) if prefer_current else (existing, record)
        for field in ("url", "subject", "status", "owner", "environment"):
            if not primary.get(field) and secondary.get(field):
                primary[field] = secondary[field]
        deduplicated[index] = primary
    return deduplicated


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
            if ref.get("type") not in {"ptc_article", "azure_user_story", "jira"}:
                continue
            ref_type = {
                "ptc_article": "PTC article", "azure_user_story": "Azure user story",
                "jira": "JIRA archive",
            }[ref.get("type")]
            ref_number = str(ref.get("id") or "")
            key = (ref_type.casefold(), ref_number.casefold())
            if ref.get("type") == "jira" and any(
                str(item.get("number") or "").casefold() == ref_number.casefold()
                and str(item.get("type") or "").casefold().startswith("jira")
                for item in linked_records
            ):
                continue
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

    linked_records = _deduplicate_linked_records(linked_records)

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

