"""
zip_builder.py
===============
Assembles the incident-closure zip: RCA docx + checklist xlsx + incident
Gantt xlsx + any user-attached PPT files, all named per the agreed
convention:

    zip:            <IncidentNumber>_<DDMMMYYYY>_<HHMMSS>.zip
    internal files: <incidentnumber>_rca_<DDMMMYYYY>_<HHMMSS>.docx
                     <incidentnumber>_checklist_<DDMMMYYYY>_<HHMMSS>.xlsx
                     <incidentnumber>_gantt_<DDMMMYYYY>_<HHMMSS>.xlsx
                     <incidentnumber>_attachment_<n>_<DDMMMYYYY>_<HHMMSS>.<ext>

All three generated documents share one timestamp per closure run, taken
once up front, so every file in a given zip (and the zip itself) line up.
"""

import os
import zipfile
from io import BytesIO

from common.logger import setup_logger
from common.utils.report_naming import report_timestamp

from incident_closure.module import (
    linkage_service,
    rca_export_service,
    checklist_export_service,
    gantt_export_service,
)

logger = setup_logger("incident_closure")


def build_closure_zip(incident_item: dict, gantt_items: list, ppt_files: list):
    """
    incident_item: the Gantt item dict for the incident being closed.
    gantt_items:   full list of all Gantt items (to search for linked ones).
    ppt_files:     list of (filename, bytes) tuples for user-attached PPTs.

    Returns (zip_bytes, zip_filename, linked_dict).
    """
    incident_ref = incident_item.get("ref", "") or incident_item.get("id", "")
    stamp = report_timestamp()

    linked = linkage_service.find_linked_items(incident_ref, gantt_items)
    logger.info(
        f"Closure zip: {incident_ref} — {len(linked['vendor_tickets'])} vendor ticket(s), "
        f"{len(linked['azure_items'])} Azure item(s), {len(linked['support_emails'])} support email(s) linked")

    rca_bytes = rca_export_service.build_rca_docx_bytes(incident_ref, incident_item)
    checklist_bytes = checklist_export_service.build_checklist_xlsx_bytes(
        incident_item.get("id", ""), incident_item.get("title", ""))
    gantt_bytes = gantt_export_service.build_incident_gantt_xlsx_bytes(incident_item, linked)

    zip_buf = BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{incident_ref}_rca_{stamp}.docx", rca_bytes)
        z.writestr(f"{incident_ref}_checklist_{stamp}.xlsx", checklist_bytes)
        z.writestr(f"{incident_ref}_gantt_{stamp}.xlsx", gantt_bytes)
        for idx, (filename, file_bytes) in enumerate(ppt_files, start=1):
            ext = os.path.splitext(filename or "")[1] or ".pptx"
            z.writestr(f"{incident_ref}_attachment_{idx}_{stamp}{ext}", file_bytes)
    zip_buf.seek(0)

    zip_filename = f"{incident_ref}_{stamp}.zip"
    return zip_buf.getvalue(), zip_filename, linked
