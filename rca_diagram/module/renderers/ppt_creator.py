"""
rca_diagram/module/renderers/ppt_creator.py
================================================
PPTX export for the RCA Diagram Builder. Reuses report/module/ppt_creator's
slide builders directly — _slide_incident() already renders the exact
metadata/description/RCA/references tables this module needs, and
_slides_rca() already lays out a title band + a single image nicely, so
each diagram is passed through it as a 1-image "section" instead of
reimplementing PPTX shape layout from scratch.
"""

import os
from io import BytesIO

from report.module.ppt_creator import (
    Presentation, SLIDE_W, SLIDE_H, C_PROBLEM, C_ROOT,
    _slide_incident, _slides_rca,
)

from common.logger import setup_logger

logger = setup_logger("rca_diagram")


def create_rca_diagram_pptx(incident_data, incident_number, five_why_image_path, fishbone_image_path):
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    _slide_incident(prs, incident_data or {}, incident_number or "")

    _slides_rca(prs, "five_why", "5-Why Analysis", C_PROBLEM, "",
                [five_why_image_path] if five_why_image_path and os.path.exists(five_why_image_path) else [])
    _slides_rca(prs, "fishbone", "Fishbone (Ishikawa) Analysis", C_ROOT, "",
                [fishbone_image_path] if fishbone_image_path and os.path.exists(fishbone_image_path) else [])

    buffer = BytesIO()
    prs.save(buffer)
    buffer.seek(0)
    pptx_bytes = buffer.getvalue()
    logger.info("RCA diagram PPTX built for %s (%d KB)", incident_number, len(pptx_bytes) // 1024)
    return pptx_bytes
