import os
import base64
import uuid
import zipfile

from io import BytesIO

from flask import Blueprint, render_template, request, jsonify, send_file

from common.logger import setup_logger
from common.utils.auth import current_user
from common.utils.report_naming import report_filename, report_timestamp
from rca_diagram.module.services import diagram_service as svc

from report.module.report_service import load_incident_data
from report.module.doc_generator import prepare_data
from rca_diagram.module.renderers.word_renderer import generate_rca_diagram_word
from rca_diagram.module.renderers.pdf_renderer import generate_rca_diagram_pdf
from rca_diagram.module.renderers.ppt_creator import create_rca_diagram_pptx

logger = setup_logger("rca_diagram")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = "uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

rca_diagram_bp = Blueprint(
    "rca_diagram",
    __name__,
    template_folder="templates",
    static_folder="statics",
    static_url_path="/rca_diagram/static",
)


@rca_diagram_bp.route("/rca-diagram")
def rca_diagram_page():
    logger.info("RCA Diagram page loaded")
    return render_template("rca_diagram.html")


@rca_diagram_bp.route("/api/rca-diagram/load", methods=["POST"])
def load_diagram():
    try:
        data = request.get_json() or {}
        incident_number = (data.get("incident_number") or "").strip()
        if not incident_number:
            return jsonify({"error": "Incident number required"})

        record, seed_error = svc.ensure_diagram(incident_number)
        if seed_error:
            logger.warning("Seed failed for %s: %s", incident_number, seed_error)
        else:
            logger.info("Diagram loaded for %s", incident_number)

        return jsonify({"record": record, "seed_error": seed_error})

    except Exception as e:
        logger.error("Load failed: %s", str(e))
        return jsonify({"error": str(e)})


@rca_diagram_bp.route("/api/rca-diagram/save", methods=["POST"])
def save_diagram():
    try:
        data = request.get_json() or {}
        incident_number = (data.get("incident_number") or "").strip()
        diagram_type = data.get("diagram_type")
        diagram_data = data.get("data") or {}

        if not incident_number:
            return jsonify({"error": "Incident number required"})
        if diagram_type not in ("five_why", "fishbone"):
            return jsonify({"error": "Invalid diagram_type"})

        user = current_user()
        username = user["username"] if user else None

        record = svc.save_diagram(incident_number, diagram_type, diagram_data, username)
        logger.info("Diagram saved: %s / %s by %s", incident_number, diagram_type, username)
        return jsonify({"record": record})

    except Exception as e:
        logger.error("Save failed: %s", str(e))
        return jsonify({"error": str(e)})


@rca_diagram_bp.route("/api/rca-diagram/reseed", methods=["POST"])
def reseed_diagram():
    try:
        data = request.get_json() or {}
        incident_number = (data.get("incident_number") or "").strip()
        diagram_type = data.get("diagram_type")

        if not incident_number:
            return jsonify({"error": "Incident number required"})
        if diagram_type not in ("five_why", "fishbone"):
            return jsonify({"error": "Invalid diagram_type"})

        record, seed_error = svc.reseed_diagram(incident_number, diagram_type)
        logger.info("Diagram reseeded: %s / %s", incident_number, diagram_type)
        return jsonify({"record": record, "seed_error": seed_error})

    except Exception as e:
        logger.error("Reseed failed: %s", str(e))
        return jsonify({"error": str(e)})


# ─────────────────────────────────────────────────────────────────────────────
# DOWNLOAD — Word / PDF / PPT / ZIP, each with the full RCA metadata/
# description/references tables (same data prepare_data() feeds the RCA
# Report Generator) plus both diagrams, rasterized to PNG client-side.
# ─────────────────────────────────────────────────────────────────────────────

def _save_b64_png(data_url, prefix):
    """Decodes a `data:image/png;base64,...` string (or bare base64) to a
    temp file in uploads/. Returns None if data_url is empty."""
    if not data_url:
        return None
    raw_b64 = data_url.split(",", 1)[1] if "," in data_url else data_url
    path = os.path.join(UPLOAD_FOLDER, f"rca_diagram_{prefix}_{uuid.uuid4().hex}.png")
    with open(path, "wb") as f:
        f.write(base64.b64decode(raw_b64))
    return path


def _cleanup(paths):
    for p in paths:
        if p and os.path.exists(p):
            try:
                os.remove(p)
            except OSError:
                pass


def _prepared_data_and_images():
    """Shared setup for every download route: JSON body -> (prepared incident
    data, five_why image path, fishbone image path). Raises ValueError with a
    user-facing message on bad input."""
    data = request.get_json() or {}
    incident_number = (data.get("incident_number") or "").strip()
    if not incident_number:
        raise ValueError("Incident number required")

    raw = load_incident_data(incident_number)
    prepared = prepare_data(raw)

    five_why_path = _save_b64_png(data.get("five_why_image"), "five_why")
    fishbone_path = _save_b64_png(data.get("fishbone_image"), "fishbone")

    return incident_number, prepared, five_why_path, fishbone_path


@rca_diagram_bp.route("/api/rca-diagram/download/word", methods=["POST"])
def download_word():
    five_why_path = fishbone_path = None
    try:
        incident_number, prepared, five_why_path, fishbone_path = _prepared_data_and_images()
        file_bytes = generate_rca_diagram_word(prepared, five_why_path, fishbone_path)
        filename = report_filename(f"{incident_number}_RCA_Diagram", "docx")
        logger.info("Word diagram export: %s", incident_number)
        return send_file(BytesIO(file_bytes), as_attachment=True, download_name=filename)
    except ValueError as e:
        return jsonify({"error": str(e)})
    except Exception as e:
        logger.error("Word diagram export failed: %s", str(e))
        return jsonify({"error": str(e)})
    finally:
        _cleanup([five_why_path, fishbone_path])


@rca_diagram_bp.route("/api/rca-diagram/download/pdf", methods=["POST"])
def download_pdf():
    five_why_path = fishbone_path = None
    try:
        incident_number, prepared, five_why_path, fishbone_path = _prepared_data_and_images()
        file_bytes = generate_rca_diagram_pdf(prepared, five_why_path, fishbone_path)
        filename = report_filename(f"{incident_number}_RCA_Diagram", "pdf")
        logger.info("PDF diagram export: %s", incident_number)
        return send_file(BytesIO(file_bytes), as_attachment=True, download_name=filename)
    except ValueError as e:
        return jsonify({"error": str(e)})
    except Exception as e:
        logger.error("PDF diagram export failed: %s", str(e))
        return jsonify({"error": str(e)})
    finally:
        _cleanup([five_why_path, fishbone_path])


@rca_diagram_bp.route("/api/rca-diagram/download/ppt", methods=["POST"])
def download_ppt():
    five_why_path = fishbone_path = None
    try:
        incident_number, prepared, five_why_path, fishbone_path = _prepared_data_and_images()
        file_bytes = create_rca_diagram_pptx(prepared, incident_number, five_why_path, fishbone_path)
        filename = report_filename(f"{incident_number}_RCA_Diagram", "pptx")
        logger.info("PPT diagram export: %s", incident_number)
        return send_file(BytesIO(file_bytes), as_attachment=True, download_name=filename)
    except ValueError as e:
        return jsonify({"error": str(e)})
    except Exception as e:
        logger.error("PPT diagram export failed: %s", str(e))
        return jsonify({"error": str(e)})
    finally:
        _cleanup([five_why_path, fishbone_path])


@rca_diagram_bp.route("/api/rca-diagram/download/zip", methods=["POST"])
def download_zip():
    five_why_path = fishbone_path = None
    try:
        incident_number, prepared, five_why_path, fishbone_path = _prepared_data_and_images()
        word_bytes = generate_rca_diagram_word(prepared, five_why_path, fishbone_path)
        pdf_bytes = generate_rca_diagram_pdf(prepared, five_why_path, fishbone_path)

        zip_buffer = BytesIO()
        stamp = report_timestamp()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(f"{incident_number}_RCA_Diagram_{stamp}.docx", word_bytes)
            z.writestr(f"{incident_number}_RCA_Diagram_{stamp}.pdf", pdf_bytes)
        zip_buffer.seek(0)

        logger.info("ZIP diagram export: %s", incident_number)
        return send_file(zip_buffer, as_attachment=True, download_name=f"{incident_number}_RCA_Diagram_{stamp}.zip")
    except ValueError as e:
        return jsonify({"error": str(e)})
    except Exception as e:
        logger.error("ZIP diagram export failed: %s", str(e))
        return jsonify({"error": str(e)})
    finally:
        _cleanup([five_why_path, fishbone_path])
