from __future__ import annotations

from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
import re

import pandas as pd
from flask import Blueprint, jsonify, render_template, request, send_file
from common.utils.report_naming import report_filename
from openpyxl import Workbook
from openpyxl.chart import BarChart, DoughnutChart, LineChart, PieChart, PieChart3D, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from werkzeug.datastructures import MultiDict

from common.logger import setup_logger


ROOT = Path(__file__).resolve().parent.parent
log = setup_logger("trend_analytics")

trend_analytics_bp = Blueprint(
    "trend_analytics", __name__,
    template_folder=str(Path(__file__).resolve().parent / "templates"),
    static_folder=str(Path(__file__).resolve().parent / "statics"),
    static_url_path="/trend-analytics/static",
)

CHARTS = {
    "snow": {"title": "SNOW incidents", "tab": "ops", "page": 1, "file": "data/Snow.xlsx", "kind": "items", "date": ["created", "opened at", "created date", "opened"], "group": ["incident state", "state", "priority"]},
    "ptc": {"title": "PTC cases", "tab": "ops", "page": 1, "file": "data/Ptc.csv", "kind": "items", "date": ["created date"], "group": ["status", "severity", "case assignee"]},
    "azure_bugs": {"title": "Azure bugs", "tab": "ops", "page": 1, "file": "data/Azure.csv", "kind": "items", "date": ["created date"], "group": ["state", "assigned to"], "where": ["work item type", "bug"]},
    "azure_stories": {"title": "Azure stories", "tab": "ops", "page": 1, "file": "data/AOM_user_stories.csv", "kind": "items", "date": ["created date"], "group": ["state", "assigned to"], "where": ["work item type", "user story"]},
    "prod_failures": {"title": "Integration failures by target", "tab": "ops", "page": 2, "file": "data/history/integration_failures_history.csv", "kind": "items", "date": ["failure time", "capture_timestamp"], "group": ["integration", "windchill server"], "prod": True},
    "wm_failures": {"title": "WM integration failures", "tab": "wm", "page": 1, "file": "data/history/transactions_history.csv", "kind": "items", "date": ["time", "collected_at"], "group": ["target", "status"]},
    "workers": {"title": "Worker statistics", "tab": "wm", "page": 1, "file": "data/history/worker_stats_history.csv", "kind": "worker", "date": ["captured_at"], "group": ["name"]},
    "wvs": {"title": "Active WVS jobs", "tab": "wm", "page": 1, "file": "data/history/wvs_queue_history.csv", "kind": "snapshot", "date": ["capture_timestamp"], "group": ["status", "queue"]},
    "cadadmin": {"title": "Cadadmin checkout objects", "tab": "wm", "page": 1, "file": "data/history/cadadmin_checkout_history.csv", "kind": "snapshot", "date": ["capture_timestamp"], "group": ["type", "location", "state"]},
}


def _read(spec):
    path = ROOT / spec["file"]
    if not path.exists():
        return pd.DataFrame(), path
    if path.suffix.lower() in {".xlsx", ".xls"}:
        frame = pd.read_excel(path, engine="openpyxl")
    else:
        frame = pd.read_csv(path, encoding="utf-8-sig", low_memory=False, on_bad_lines="skip")
    # Duplicate CSV headings are common in retained history; pandas suffixes them.
    frame.columns = [str(c).replace("\ufeff", "").strip().lower() for c in frame.columns]
    return frame, path


def _column(frame, candidates):
    for candidate in candidates:
        if candidate in frame.columns:
            return candidate
    return None


def _dates(series):
    # dayfirst handles the WM dd-mm-yy captures; pandas still recognizes ISO/US values.
    cleaned = (
        series.fillna("").astype(str)
        .str.replace(r"\s+(?:CEST|CET|IST|UTC|GMT)$", "", regex=True, case=False)
        .str.strip()
    )
    return pd.to_datetime(cleaned, errors="coerce", dayfirst=True, format="mixed")


def _chart_payload(chart_id, spec, args=None):
    args = request.args if args is None else args
    frame, path = _read(spec)
    if frame.empty:
        return {"id": chart_id, "title": spec["title"], "labels": [], "series": [], "filters": {"groups": []}, "total": 0, "source": str(path.relative_to(ROOT))}

    if spec.get("where"):
        col, value = spec["where"]
        if col in frame:
            frame = frame[frame[col].fillna("").astype(str).str.lower().eq(value)]
    if spec.get("prod"):
        env = _column(frame, ["environment"])
        if env:
            values = frame[env].fillna("").astype(str).str.upper()
            prod = values.str.contains("PROD", na=False)
            if prod.any():
                frame = frame[prod]

    date_col = _column(frame, spec["date"])
    group_candidates = [c for c in spec["group"] if c in frame.columns]
    group_col = args.get("group_by")
    if group_col not in group_candidates:
        group_col = group_candidates[0] if group_candidates else None
    frame = frame.copy()
    frame["_date"] = _dates(frame[date_col]) if date_col else pd.NaT
    frame = frame[frame["_date"].notna()]

    today = pd.Timestamp(datetime.now()).normalize()
    range_name = args.get("range", "days")
    try:
        days = max(1, min(730, int(args.get("days", 90))))
    except (TypeError, ValueError):
        days = 90
    worker_days = []
    if spec["kind"] == "worker":
        worker_days = sorted(frame.loc[frame["_date"] < today + pd.Timedelta(days=1), "_date"].dt.normalize().drop_duplicates(), reverse=True)
    if range_name == "today":
        # Worker collection may be intermittent. Use its newest available
        # snapshot day rather than presenting an empty chart as live data.
        effective_day = worker_days[0] if worker_days else today
        start, end = effective_day, effective_day + pd.Timedelta(days=1)
    elif range_name == "yesterday":
        effective_day = worker_days[1] if len(worker_days) > 1 else (worker_days[0] if worker_days else today - pd.Timedelta(days=1))
        start, end = effective_day, effective_day + pd.Timedelta(days=1)
    elif range_name == "last_week":
        # Previous completed Monday-Sunday week.
        this_monday = today - pd.Timedelta(days=today.weekday())
        start, end = this_monday - pd.Timedelta(days=7), this_monday
    elif range_name == "custom":
        start = pd.to_datetime(args.get("start"), errors="coerce")
        requested_end = pd.to_datetime(args.get("end"), errors="coerce")
        if pd.isna(start) or pd.isna(requested_end):
            start, requested_end = today - pd.Timedelta(days=29), today
        if start > requested_end:
            start, requested_end = requested_end, start
        start = max(start.normalize(), today - pd.Timedelta(days=729))
        end = min(requested_end.normalize(), today) + pd.Timedelta(days=1)
    else:
        start, end = today - pd.Timedelta(days=days - 1), today + pd.Timedelta(days=1)
    # The upper bound is intentional: retained history can contain malformed or
    # future timestamps, but Trend Analytics must never chart beyond today.
    end = min(end, today + pd.Timedelta(days=1))
    frame = frame[(frame["_date"] >= start) & (frame["_date"] < end)]
    selected = args.get("value", "").strip()
    if group_col:
        frame["_group"] = frame[group_col].fillna("Unknown").astype(str).str.strip().replace("", "Unknown")
        options = sorted(frame["_group"].drop_duplicates().tolist(), key=str.lower)[:250]
        if selected:
            frame = frame[frame["_group"].str.casefold() == selected.casefold()]
    else:
        frame["_group"] = "Total"
        options = []

    grain = args.get("grain", "day")
    rule = {"day": "D", "week": "W-MON", "month": "M"}.get(grain, "D")
    frame["_bucket"] = frame["_date"].dt.to_period("D").dt.start_time if rule == "D" else frame["_date"].dt.to_period(rule).dt.start_time
    kind = spec["kind"]
    value_col = None
    if kind == "worker":
        metric = args.get("metric", "total")
        value_col = metric if metric in {"total", "failed", "success"} and metric in frame else "total"
        frame["_value"] = pd.to_numeric(frame[value_col], errors="coerce").fillna(0)
        # Multiple captures can land in one display bucket. Average the
        # captured metric so collection frequency cannot inflate the trend.
        capture_key = frame[date_col].fillna("").astype(str)
        frame["_capture"] = capture_key
        snapshots = frame.groupby(["_bucket", "_capture", "_group"])["_value"].sum()
        grouped = snapshots.groupby(level=[0, 2]).mean()
    elif kind == "snapshot":
        # Each capture is a full snapshot. Average snapshot sizes inside the
        # display bucket so more frequent collectors do not create fake peaks.
        frame["_capture"] = frame[date_col].fillna("").astype(str)
        snapshots = frame.groupby(["_bucket", "_capture", "_group"]).size()
        grouped = snapshots.groupby(level=[0, 2]).mean()
    else:
        grouped = frame.groupby(["_bucket", "_group"]).size()

    table = grouped.unstack(fill_value=0).sort_index()
    if len(table.columns) > 8 and not selected:
        keep = grouped.groupby(level=1).sum().nlargest(8).index
        table = table[[c for c in table.columns if c in keep]]
    labels = [d.strftime("%d %b %Y") for d in table.index]
    series = [{"name": str(col), "values": [int(round(float(v))) for v in table[col].tolist()]} for col in table.columns]
    return {
        "id": chart_id, "title": spec["title"], "labels": labels, "series": series,
        "total": int(len(frame)), "source": str(path.relative_to(ROOT)),
        "filters": {"groups": group_candidates, "values": options, "group_by": group_col, "value": selected, "range": range_name, "days": days, "grain": grain, "metric": value_col},
    }


@trend_analytics_bp.get("/trend-analytics")
def trend_analytics_page():
    log.info("Trend Analytics workspace opened")
    return render_template("trend_analytics.html", chart_specs=CHARTS)


@trend_analytics_bp.get("/api/trend-analytics/chart/<chart_id>")
def trend_chart_api(chart_id):
    spec = CHARTS.get(chart_id)
    if not spec:
        return jsonify({"success": False, "message": "Unknown chart"}), 404
    try:
        return jsonify({"success": True, **_chart_payload(chart_id, spec)})
    except Exception as exc:
        log.exception("Trend chart failed: %s", chart_id)
        return jsonify({"success": False, "message": str(exc)}), 500


def _excel_chart(chart_type):
    if chart_type == "line":
        return LineChart()
    if chart_type in {"pie", "pie3d", "doughnut", "doughnut3d"}:
        return {"pie": PieChart, "pie3d": PieChart3D, "doughnut": DoughnutChart, "doughnut3d": DoughnutChart}[chart_type]()
    chart = BarChart()
    chart.type = "col"
    chart.grouping = "stacked" if chart_type == "bar" else "clustered"
    chart.overlap = 100 if chart_type == "bar" else 0
    return chart


def _safe_sheet_name(title, used):
    base = re.sub(r"[\\/*?:\[\]]", " ", title).strip()[:31] or "Trend"
    name = base
    index = 2
    while name in used:
        suffix = f" {index}"
        name = f"{base[:31-len(suffix)]}{suffix}"
        index += 1
    used.add(name)
    return name


def _trend_workbook(configurations):
    workbook = Workbook()
    workbook.remove(workbook.active)
    used = set()
    header_fill = PatternFill("solid", fgColor="366092")
    zebra_fill = PatternFill("solid", fgColor="F2F5F8")
    total_fill = PatternFill("solid", fgColor="D9E1F2")
    thin = Side(style="thin", color="D9D9D9")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    for config in configurations:
        chart_id = config.get("id")
        spec = CHARTS.get(chart_id)
        if not spec:
            continue
        params = MultiDict(config.get("filters") or {})
        payload = _chart_payload(chart_id, spec, params)
        sheet = workbook.create_sheet(_safe_sheet_name(spec["title"], used))
        sheet.sheet_view.showGridLines = False
        sheet.freeze_panes = "A6"
        sheet["A1"] = spec["title"]
        sheet["A1"].font = Font(name="Calibri", size=16, bold=True, color="1F4E78")
        sheet["A2"] = "Range"
        sheet["B2"] = str(params.get("range", "days")).replace("_", " ").title()
        sheet["C2"] = "Interval"
        sheet["D2"] = str(params.get("grain", "day")).title()
        sheet["E2"] = "Group by"
        sheet["F2"] = str(payload["filters"].get("group_by") or "Total").replace("_", " ").title()
        sheet["G2"] = "Filter value"
        sheet["H2"] = params.get("value") or "All"
        sheet["A3"] = "Source"
        sheet["B3"] = payload["source"]
        headers = ["Date", *[series["name"] for series in payload["series"]], "Total"]
        for column, value in enumerate(headers, 1):
            cell = sheet.cell(5, column, value)
            cell.font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center")
            cell.border = border
        for row_index, label in enumerate(payload["labels"], 6):
            values = [series["values"][row_index - 6] for series in payload["series"]]
            row = [label, *values, f"=SUM(B{row_index}:{sheet.cell(row_index, len(headers)-1).coordinate})"]
            for column, value in enumerate(row, 1):
                cell = sheet.cell(row_index, column, value)
                cell.border = border
                cell.alignment = Alignment(horizontal="center" if column > 1 else "left")
                if row_index % 2:
                    cell.fill = zebra_fill
        total_row = 6 + len(payload["labels"])
        sheet.cell(total_row, 1, "Total")
        series_totals = [sum(series["values"]) for series in payload["series"]]
        for column, value in enumerate([*series_totals, sum(series_totals)], 2):
            sheet.cell(total_row, column, value)
        for cell in sheet[total_row]:
            cell.font = Font(name="Calibri", bold=True)
            cell.fill = total_fill
            cell.border = border
        sheet.column_dimensions["A"].width = 16
        for column in range(2, len(headers) + 1):
            sheet.column_dimensions[sheet.cell(1, column).column_letter].width = 18

        if payload["labels"] and payload["series"]:
            chart_type = config.get("chart_type", "clustered")
            chart = _excel_chart(chart_type)
            chart.title = spec["title"]
            chart.style = 10
            chart.width = 14 if chart_type not in {"pie", "pie3d", "doughnut", "doughnut3d"} else 12
            chart.height = 8
            chart.legend.position = "b"
            if chart_type in {"pie", "pie3d", "doughnut", "doughnut3d"}:
                data = Reference(sheet, min_col=2, min_row=total_row, max_col=len(headers)-1, max_row=total_row)
                categories = Reference(sheet, min_col=2, min_row=5, max_col=len(headers)-1, max_row=5)
                chart.add_data(data, from_rows=True)
                chart.set_categories(categories)
            else:
                data = Reference(sheet, min_col=2, min_row=5, max_col=len(headers)-1, max_row=total_row-1)
                categories = Reference(sheet, min_col=1, min_row=6, max_row=total_row-1)
                chart.add_data(data, titles_from_data=True)
                chart.set_categories(categories)
            # Keep the pivot fully visible and place a bounded chart directly
            # below it, matching the DCN dashboard export layout.
            sheet.add_chart(chart, f"A{total_row + 2}")
    if not workbook.worksheets:
        workbook.create_sheet("No data")["A1"] = "No valid trend charts were selected."
    return workbook


def _send_trend_workbook(workbook, prefix):
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return send_file(output, as_attachment=True, download_name=report_filename(prefix, "xlsx"), mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@trend_analytics_bp.get("/api/trend-analytics/download/<chart_id>")
def download_trend_chart(chart_id):
    if chart_id not in CHARTS:
        return jsonify({"success": False, "message": "Unknown chart"}), 404
    config = {"id": chart_id, "chart_type": request.args.get("chart_type", "clustered"), "filters": request.args.to_dict()}
    return _send_trend_workbook(_trend_workbook([config]), f"Trend_{chart_id}")


@trend_analytics_bp.post("/api/trend-analytics/download-all")
def download_all_trends():
    configurations = (request.get_json(silent=True) or {}).get("charts", [])
    return _send_trend_workbook(_trend_workbook(configurations), "Trend_Analytics_All")
