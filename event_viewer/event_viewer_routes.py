"""
event_viewer/event_viewer_routes.py
Endpoints:
  GET  /event-viewer                    → main page
  GET  /api/event-viewer/modules        → discovered module ids/labels
  GET  /api/event-viewer/events         → filtered/paginated log entries
  GET  /api/event-viewer/events/download → filtered entries as CSV/TXT
  GET  /api/help/event-viewer           → help topics (registered via help bp)
"""

import csv
import io

from flask import Blueprint, render_template, request, jsonify, Response

from common.logger import setup_logger
from common.utils import log_reader
from common.utils.report_naming import report_filename

logger = setup_logger("event_viewer")

event_viewer_bp = Blueprint(
    "event_viewer", __name__,
    template_folder="templates",
    static_folder="statics",
    static_url_path="/event_viewer/static",
    url_prefix="",
)


@event_viewer_bp.route("/event-viewer")
def index():
    logger.info("Event Viewer page loaded")
    return render_template("event_viewer.html")


@event_viewer_bp.route("/api/event-viewer/modules")
def api_modules():
    mods = [{"id": m["id"], "label": m["label"]} for m in log_reader.discover_modules()]
    return jsonify({"modules": mods})


def _query_params():
    a = request.args
    return dict(
        modules=a.getlist("module") or None,
        levels=a.getlist("level") or None,
        user=a.get("user") or None,
        host=a.get("host") or None,
        q=a.get("q") or None,
        start=a.get("start") or None,
        end=a.get("end") or None,
        include_archived=a.get("include_archived") == "1",
    )


@event_viewer_bp.route("/api/event-viewer/events")
def api_events():
    limit = min(int(request.args.get("limit", 500)), 2000)
    offset = max(int(request.args.get("offset", 0)), 0)
    events, total = log_reader.query_events(**_query_params(), limit=limit, offset=offset)
    return jsonify({"events": events, "total": total})


@event_viewer_bp.route("/api/event-viewer/events/download")
def api_events_download():
    params = _query_params()
    events, _total = log_reader.query_events(**params, limit=50000, offset=0)
    fmt = request.args.get("format", "csv")
    logger.info("Event Viewer export — format=%s rows=%d filters=%s", fmt, len(events), params)

    if fmt == "txt":
        body = "\n".join(
            f'{e["ts"]} [{e["level"]:<8}] {e["module"]} [{e["user"]}@{e["host"]}] — {e["message"]}'
            for e in events
        )
        # BOM so Notepad/Excel detect UTF-8 instead of guessing cp1252 and
        # mangling em-dashes/ellipses from log messages into "â€"" / "â€¦".
        return Response(body.encode("utf-8-sig"), mimetype="text/plain", headers={
            "Content-Disposition": f"attachment; filename={report_filename('event_viewer_export', 'txt')}"
        })

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Timestamp", "Level", "Module", "User", "Machine", "Message"])
    for e in events:
        writer.writerow([e["ts"], e["level"], e["module"], e["user"], e["host"], e["message"]])
    # BOM so Excel opens the CSV as UTF-8 instead of cp1252 (same mojibake fix as above).
    return Response(buf.getvalue().encode("utf-8-sig"), mimetype="text/csv", headers={
        "Content-Disposition": f"attachment; filename={report_filename('event_viewer_export', 'csv')}"
    })
