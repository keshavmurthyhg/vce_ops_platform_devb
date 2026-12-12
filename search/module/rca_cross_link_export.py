"""Search-owned adapter from RCA data to the shared cross-link exporters."""

from search.module.preview_export_service import PREVIEW_BUILDERS
from search.module.cross_link_preferences import (
    rca_export_enabled, sanitize_rca_cross_link_payload,
)


def build_rca_export_payload(data, problem="", root_cause="", resolution=""):
    references = list(data.get("references") or [])
    linked = [{
        "type": {"ptc_article": "PTC article", "azure_user_story": "Azure user story", "jira": "JIRA archive"}[ref.get("type")],
        "number": ref.get("id"), "url": ref.get("url"),
        "environment": ref.get("environment") or "", "status": "Reference",
        "subject": ref.get("context") or ref.get("label") or "",
    } for ref in references if ref.get("type") in {"ptc_article", "azure_user_story", "jira"}]
    windchill = [{
        "type": ref.get("type"), "number": ref.get("id"),
        "url": ref.get("url"), "environment": ref.get("environment") or "",
    } for ref in references if ref.get("type") in {"dcn", "part"}]
    blocks = []
    if linked:
        blocks.append({"kind": "links", "heading": "Linked Records", "items": linked})
    if windchill:
        blocks.append({"kind": "windchill_references", "heading": "Windchill References", "items": windchill})
    for heading, text in (("Problem Statement", problem), ("Root Cause", root_cause), ("Resolution", resolution)):
        if text:
            blocks.append({"kind": "text", "heading": heading, "text": text})
    return {
        "source": "SNOW", "number": data.get("number") or data.get("incident_number"),
        "title": data.get("short_description") or data.get("description") or "RCA Report",
        "record_url": data.get("url") or "", "blocks": blocks,
        "incident_report": {**data, "references": references},
    }


def build_rca_cross_link_export(export_format, data, problem="", root_cause="", resolution="", tool="rca_generator"):
    if not rca_export_enabled(tool, export_format):
        raise ValueError(f"{export_format.upper()} export is disabled for {tool}")
    payload = build_rca_export_payload(data, problem, root_cause, resolution)
    return PREVIEW_BUILDERS[export_format](
        sanitize_rca_cross_link_payload(payload, tool)
    )
