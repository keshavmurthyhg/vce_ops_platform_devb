from flask import (
    Blueprint,
    render_template,
    request,
    jsonify,
    send_file
)

import pandas as pd
from io import BytesIO
import zipfile

from bulk.module.bulk_service import (
    filter_incidents,
    generate_bulk_zip_file
)
from search.module.cross_link_preferences import rca_tool_enabled

from common.logger import setup_logger
from common.utils.report_naming import report_filename

logger = setup_logger("bulk")

bulk_bp = Blueprint(
    "bulk",
    __name__,
    template_folder="templates",
    static_folder="statics",
    static_url_path="/bulk/static"
)


# -----------------------------
# BULK PAGE
# -----------------------------
@bulk_bp.route("/bulk")
def bulk_page():
    logger.info("Bulk page loaded")
    return render_template("bulk.html")


# -----------------------------
# FILTER INCIDENTS
# -----------------------------
@bulk_bp.route("/bulk/filter-incidents", methods=["POST"])
def bulk_filter_route():
    try:
        data = request.json
        logger.info("Filter incidents: priority=%s year=%s",
                    data.get("priority"), data.get("year"))

        incidents = filter_incidents(
            priority=data.get("priority"),
            year=data.get("year"),
            from_date=data.get("from_date"),
            to_date=data.get("to_date")
        )

        logger.info("Filter returned %d incidents", len(incidents))
        return jsonify({"success": True, "incidents": incidents})

    except Exception as e:
        logger.error("Filter failed: %s", str(e))
        return jsonify({"success": False, "message": str(e)})


# -----------------------------
# DOWNLOAD ZIP
# -----------------------------
@bulk_bp.route("/bulk/download-zip", methods=["POST"])
def bulk_download_zip_route():
    if not rca_tool_enabled("bulk_rca_generator"):
        return jsonify({"error": "Bulk RCA Generator is disabled by admin preferences"}), 403
    try:
        data            = request.json
        incident_text   = data.get("incidents", "")
        output_type     = data.get("output_type", "both")
        if data.get("include_attachments"):
            from search.module.servicenow_attachment_preferences import attachment_download_enabled
            if not attachment_download_enabled("bulk_package_enabled"):
                return jsonify({"error": "Bulk attachment packages are disabled by admin preferences"}), 403

        incident_numbers = [
            x.strip()
            for x in incident_text.split(",")
            if x.strip()
        ]

        logger.info("Bulk ZIP requested: %d incidents, format=%s",
                    len(incident_numbers), output_type)

        zip_buffer = generate_bulk_zip_file(incident_numbers, output_type)

        if data.get("include_attachments"):
            from search.module.servicenow_attachment_scraper import find_attachment_archive
            with zipfile.ZipFile(zip_buffer, "a", zipfile.ZIP_DEFLATED) as package:
                for number in incident_numbers:
                    archive = find_attachment_archive(number)
                    if archive:
                        package.write(archive, arcname=f"{number.upper()}/attachments/{archive.name}")
            zip_buffer.seek(0)

        logger.info("Bulk ZIP generated successfully")
        return send_file(
            zip_buffer,
            as_attachment=True,
            download_name=report_filename("bulk_reports", "zip"),
            mimetype="application/zip"
        )

    except Exception as e:
        logger.error("Bulk ZIP failed: %s", str(e))
        return str(e)


# -----------------------------
# FAILED REPORT DOWNLOAD
# -----------------------------
@bulk_bp.route("/bulk/download-failed-report", methods=["POST"])
def bulk_failed_report():
    try:
        data              = request.json
        failed_incidents  = data.get("failed_incidents", [])

        if not failed_incidents:
            return jsonify({"success": False, "message": "No failed incidents found"})

        logger.info("Failed report download: %d incidents", len(failed_incidents))

        df = pd.DataFrame({"Incident Number": failed_incidents})
        csv_buffer = BytesIO()
        # utf-8-sig so Excel detects UTF-8 instead of guessing cp1252 (BOM fix)
        df.to_csv(csv_buffer, index=False, encoding="utf-8-sig")
        csv_buffer.seek(0)

        return send_file(
            csv_buffer,
            as_attachment=True,
            download_name=report_filename("failed_incidents", "csv"),
            mimetype="text/csv"
        )

    except Exception as e:
        logger.error("Failed report download error: %s", str(e))
        return str(e)
