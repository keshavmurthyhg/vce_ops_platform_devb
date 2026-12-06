"""
rca_export_service.py
======================
Builds the RCA Word document for a single incident at closure time, reusing
the `report` module's generation pipeline (report/module/report_service.py,
report/module/doc_generator.py) instead of duplicating it.

`report.module.doc_generator.generate_word_doc_wrapper()` already does the
whole job when handed a raw incident dict — it builds the RCA text itself
via `rca_service.build_rca()` internally (see prepare_data() there), so no
separate RCA-building step is needed here.

Falls back to a minimal document built from whatever the Gantt item itself
knows (title + daily progress notes) when the incident is no longer present
in data/Snow.xlsx (which only holds *active* SNOW incidents — by the time
someone resolves it in Gantt, SNOW itself may have already closed the
ticket and dropped it from that export).
"""

from datetime import date

from common.logger import setup_logger

logger = setup_logger("incident_closure")


def _collect_progress_notes(gantt_item: dict) -> str:
    dp = gantt_item.get("daily_progress") or {}
    lines = []
    for d in sorted(dp.keys()):
        comment = (dp[d] or {}).get("comment", "")
        if comment:
            lines.append(f"{d}: {comment}")
    return "\n".join(lines)


def _fallback_raw_data(incident_ref: str, gantt_item: dict) -> dict:
    """Same shape as report.module.report_service.load_incident_data()'s
    return value, built from Gantt data instead of a Snow.xlsx row."""
    title = gantt_item.get("title", "") or incident_ref
    notes = _collect_progress_notes(gantt_item)
    return {
        "number":               incident_ref,
        "short_description":    title,
        "description":          title,
        "priority":             gantt_item.get("priority", ""),
        "created_by":           gantt_item.get("created_by", ""),
        "opened_by":            gantt_item.get("created_by", ""),
        "assigned_to":          gantt_item.get("owner", ""),
        "created_date":         gantt_item.get("start_date", ""),
        "resolved_date":        gantt_item.get("end_date") or date.today().isoformat(),
        "ptc_case":             "",
        "resolution notes":     notes,
        "work notes":           notes,
        "additional comments":  "",
        "resolution_notes":     notes,
        "work_notes":           notes,
        "additional_comments":  "",
    }


def build_rca_docx_bytes(incident_ref: str, gantt_item: dict) -> bytes:
    """Return the RCA .docx file content for this incident as bytes."""
    from report.module.report_service import load_incident_data
    from report.module.doc_generator import generate_word_doc_wrapper

    try:
        raw_data = load_incident_data(incident_ref)
        logger.info(f"RCA export: {incident_ref} loaded from Snow.xlsx")
    except Exception as exc:
        logger.warning(
            f"RCA export: {incident_ref} not found in Snow.xlsx ({exc}) — "
            f"building a fallback RCA from Gantt data instead")
        raw_data = _fallback_raw_data(incident_ref, gantt_item)

    return generate_word_doc_wrapper(data=raw_data)
