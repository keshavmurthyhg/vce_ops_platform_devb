"""Build the Command Center monthly report card email."""
from collections import Counter
from datetime import date, datetime, timedelta
from html import escape
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import pandas as pd
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.drawing.image import Image as OpenpyxlImage
from openpyxl.utils import get_column_letter
from PIL import Image, ImageDraw, ImageFont

from common.config import get_tracker_users
from common.utils.parsers import parse_mixed_date
from operations_center.module.ops_center_azure_loader import load_azure_tracker
from operations_center.module.ops_center_data_loader import load_integration_failures, parse_failure_time
from operations_center.module.ops_center_incident_loader import load_incident_tracker
from operations_center.module.ops_center_ptc_loader import load_ptc_tracker
from operations_center.module.ops_user_stories_collector import load_user_stories_tracker
from common.config import ENV
from windchill_monitoring.module.windchill_scraper import scrape_windchill_data

IST = ZoneInfo("Asia/Kolkata")


def monthly_report_filename(data):
    """Return the Ops Platform filename with the covered range and IST run time."""
    generated = data.get("generated_at") or datetime.now(IST)
    generated = generated.replace(tzinfo=IST) if generated.tzinfo is None else generated.astimezone(IST)
    return (
        f"command_center_monthly_report_{data['start']:%d%b%Y}-"
        f"{data['end']:%d%b%Y}_{generated:%H%M}IST.xlsx"
    )


def _value(row, *keys):
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            return str(value).strip()
    return "-"


def _last_30_days(now):
    end = now.date()
    return end - timedelta(days=29), end


def resolve_date_range(selection=None, now=None):
    """Resolve a saved preset or custom inclusive date range."""
    now = now or datetime.now(IST)
    end = now.date()
    selection = selection or {"preset": "last_30_days"}
    preset = selection.get("preset", "last_30_days")
    if preset in {"last_7_days", "last_30_days", "last_90_days"}:
        days = int(preset.split("_")[1])
        return end - timedelta(days=days - 1), end
    if preset == "this_month":
        return end.replace(day=1), end
    if preset == "previous_month":
        previous_end = end.replace(day=1) - timedelta(days=1)
        return previous_end.replace(day=1), previous_end
    if preset == "custom":
        start = date.fromisoformat(selection["start"])
        custom_end = date.fromisoformat(selection["end"])
        if start > custom_end or (custom_end - start).days > 365:
            raise ValueError("Custom date range must be ordered and no longer than 366 days.")
        return start, custom_end
    raise ValueError("Unknown monthly-report date-range preset.")


def _filter_window(rows, start, end, date_keys, parser=parse_mixed_date):
    """Keep only rows whose source date falls inside the inclusive window."""
    filtered = []
    for row in rows:
        raw_date = next((row.get(key) for key in date_keys if row.get(key) not in (None, "")), None)
        parsed = parser(raw_date)
        if parsed is None or pd.isna(parsed):
            continue
        if hasattr(parsed, "to_pydatetime"):
            parsed = parsed.to_pydatetime()
        row_date = parsed.date() if hasattr(parsed, "date") else parsed
        if start <= row_date <= end:
            filtered.append(row)
    return filtered


def _filter_any_window(rows, start, end, date_keys):
    """Keep rows when any of the supplied event dates falls in the window."""
    filtered = []
    for row in rows:
        for key in date_keys:
            parsed = parse_mixed_date(row.get(key))
            if parsed is not None and not pd.isna(parsed) and start <= parsed.date() <= end:
                filtered.append(row)
                break
    return filtered


def _is_l2_member(value):
    normalized = str(value or "").strip().casefold()
    return bool(normalized) and any(
        str(member).strip().casefold() in normalized
        for member in get_tracker_users()
        if str(member).strip()
    )


def _filter_l2(rows, person_keys):
    return [
        row for row in rows
        if _is_l2_member(next((row.get(key) for key in person_keys if row.get(key)), ""))
    ]


def _prod_failures(ops_rows, wm_rows, start, end):
    ops = _filter_window(ops_rows, start, end, ("Failure Time", "failure_time"), parser=parse_failure_time)
    result = [
        dict(row, Source="OPS") for row in ops
        if _value(row, "Environment", "environment").upper() == "PROD"
    ]
    wm = _filter_window(wm_rows, start, end, ("time", "collected_at"))
    result.extend({
        "Source": "WM",
        "Environment": "PROD",
        "Failure Time": _value(row, "time", "collected_at"),
        "Integration": _value(row, "target", "action", "Integration"),
        "Object Number": _value(row, "object", "tx_id"),
        "Error Message": _value(row, "notes", "status", "state"),
    } for row in wm if _value(row, "environment", "Environment").upper() in ("-", "PROD"))
    return result


CHART_COLORS = ("#0875c1", "#31a7df", "#55b79f", "#f0a23b", "#8b6fc0", "#df6b72",
                "#497aa8", "#91b84b", "#c978b4", "#7f8c9a", "#d08b5b", "#46a3a3")


def _chart_counts(rows, keys):
    counts = Counter(_value(row, *keys) for row in rows)
    counts.pop("-", None)
    return counts.most_common(12)


def _pivot(title, rows, keys, cid, note=""):
    items = _chart_counts(rows, keys)
    if not items:
        content = '<p style="margin:18px;color:#63788a">No count data available.</p>'
    else:
        total = sum(count for _, count in items)
        legend = "".join(
            '<tr><td width="20" valign="middle" style="width:20px;padding:5px 8px 5px 0">'
            '<table role="presentation" width="12" cellpadding="0" cellspacing="0" border="0" style="width:12px;border-collapse:collapse">'
            f'<tr><td width="12" height="12" bgcolor="{CHART_COLORS[index % len(CHART_COLORS)]}" '
            f'style="width:12px;height:12px;background-color:{CHART_COLORS[index % len(CHART_COLORS)]};font-size:1px;line-height:1px;mso-line-height-rule:exactly">&nbsp;</td></tr></table>'
            f'</td><td class="legend-label" width="113" style="width:113px;padding:5px 0;color:#243b53;text-align:left">{escape(label)}</td></tr>'
            for index, (label, count) in enumerate(items)
        )
        content = (
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
            f'<td width="350" align="center" valign="middle"><img src="cid:{cid}" width="350" height="185" '
            f'alt="{escape(title)} chart; total {total}" style="display:block;border:0;width:350px;height:185px;margin:0 auto"></td>'
            '<td width="12" style="font-size:1px">&nbsp;</td>'
            f'<td width="133" align="left" valign="middle"><table role="presentation" width="133" cellpadding="0" cellspacing="0" style="width:133px">{legend}</table></td>'
            '</tr></table>'
        )
    return (
        '<td width="50%" valign="top" style="width:50%;padding:8px">'
        '<table class="report-card" role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'bgcolor="#ffffff" style="width:100%;background:#ffffff;border:1px solid #b8cad9;border-radius:12px;'
        'border-collapse:separate;overflow:hidden"><tr><td style="padding:18px">'
        f'<h2 style="margin:0 0 6px;color:#173f61;font-size:17px;text-align:center">{escape(title)}</h2>'
        f'<p style="margin:0 0 14px;color:#536b80;font-size:12px;text-align:center">{escape(note)}</p>{content}'
        '</td></tr></table></td>'
    )


def _with_resolution_sla(rows):
    """Add elapsed calendar days without assuming an unconfigured SLA target."""
    result = []
    for source in rows:
        row = dict(source)
        created = parse_mixed_date(_value(row, "raw_created_date", "Created Date", "created_date"))
        resolved = parse_mixed_date(_value(
            row, "Closed Date", "closed_at", "Resolved Date", "resolved_at"
        ))
        if created is not None and resolved is not None and not pd.isna(created) and not pd.isna(resolved):
            row["Resolution SLA (Days)"] = max(0, (resolved.date() - created.date()).days)
        else:
            row["Resolution SLA (Days)"] = ""
        result.append(row)
    return result


def _incident_excel_rows(data):
    """Union created-month and terminal-month rows for the single incident sheet."""
    combined = []
    positions = {}
    for row in [*data["incidents"], *data.get("resolved_incidents", [])]:
        identity = _value(row, "Number", "number")
        identity = identity if identity != "-" else tuple(sorted((str(k), str(v)) for k, v in row.items()))
        if identity in positions:
            combined[positions[identity]].update({key: value for key, value in row.items() if value not in (None, "")})
            continue
        positions[identity] = len(combined)
        combined.append(dict(row))
    return combined


def _font(size, bold=False):
    for name in (("arialbd.ttf", "Arial Bold.ttf") if bold else ("arial.ttf", "Arial.ttf")):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def _fitted_font(draw, text, max_width, start_size=20, minimum_size=14, bold=True):
    for size in range(start_size, minimum_size - 1, -1):
        font = _font(size, bold)
        if draw.textbbox((0, 0), text, font=font)[2] <= max_width:
            return font
    return _font(minimum_size, bold)


def _write_beveled_doughnut(items, output_path):
    """Draw a circular, mail-safe doughnut with quadrant-aware leaders."""
    image = Image.new("RGB", (720, 380), "white")
    draw = ImageDraw.Draw(image)
    center_x, center_y = 360, 190
    radius, ring_width = 100, 52
    box = (center_x - radius, center_y - radius, center_x + radius, center_y + radius)
    if not items:
        draw.ellipse(box, outline="#e8eef3", width=ring_width)
        draw.text((center_x, center_y), "No data", fill="#63788a", font=_font(22, True), anchor="mm")
    else:
        total = sum(count for _, count in items)
        angles, start = [], -90.0
        for _, count in items:
            end = start + count / total * 360.0
            angles.append((start, end))
            start = end

        # Build the 3-D effect entirely inside a true circle. The darker outer
        # and inner rims form a bevel without adding vertical extrusion that
        # would make the doughnut's silhouette look oval.
        for index, (start, end) in enumerate(angles):
            inset = 1.2 if end - start > 4 else 0.25
            color = CHART_COLORS[index % len(CHART_COLORS)]
            dark = tuple(max(0, int(color[pos:pos + 2], 16) - 48) for pos in (1, 3, 5))
            draw.arc(box, start=start + inset, end=end - inset, fill=dark, width=ring_width + 8)
            face_box = (box[0] + 4, box[1] + 4, box[2] - 4, box[3] - 4)
            draw.arc(face_box, start=start + inset, end=end - inset, fill=color, width=ring_width - 4)
        draw.text((center_x, center_y - 8), str(total), fill="#173f61", font=_font(28, True), anchor="mm")
        draw.text((center_x, center_y + 18), "TOTAL", fill="#63788a", font=_font(12, True), anchor="mm")

        labels = []
        for index, ((label, count), (start, end)) in enumerate(zip(items, angles)):
            angle = math.radians((start + end) / 2.0)
            sine, cosine = math.sin(angle), math.cos(angle)
            labels.append({
                "index": index,
                "label": str(label),
                "count": count,
                "side": 1 if cosine >= 0 else -1,
                "vertical": "top" if sine < -0.20 else "bottom" if sine > 0.20 else "middle",
                "x1": center_x + cosine * (radius + 1),
                "y1": center_y + sine * (radius + 1),
                "x2": center_x + cosine * (radius + 18),
                "y2": center_y + sine * (radius + 18),
                "desired_y": center_y + sine * 150,
            })

        # Separate labels into the four corners plus the direct left/right
        # bands. This keeps top slices at the top, bottom slices at the bottom,
        # and prevents leaders from crossing the doughnut.
        for side in (-1, 1):
            for vertical, band_top, band_bottom in (
                ("top", 28, 125), ("middle", 155, 225), ("bottom", 270, 352)
            ):
                group = sorted(
                    (item for item in labels if item["side"] == side and item["vertical"] == vertical),
                    key=lambda item: item["desired_y"],
                )
                if not group:
                    continue
                if len(group) == 1:
                    ys = [max(band_top, min(band_bottom, group[0]["desired_y"]))]
                else:
                    step = min(30, (band_bottom - band_top) / (len(group) - 1))
                    midpoint = sum(item["desired_y"] for item in group) / len(group)
                    first = max(
                        band_top,
                        min(band_bottom - step * (len(group) - 1),
                            midpoint - step * (len(group) - 1) / 2),
                    )
                    ys = [first + position * step for position in range(len(group))]
                for item, y in zip(group, ys):
                    elbow_x = 490 if side > 0 else 230
                    line_end_x = 515 if side > 0 else 205
                    draw.line(
                        (item["x1"], item["y1"], item["x2"], item["y2"], elbow_x, y, line_end_x, y),
                        fill=CHART_COLORS[item["index"] % len(CHART_COLORS)], width=2,
                    )
                    label = item["label"] if len(item["label"]) <= 24 else item["label"][:23] + "…"
                    text = f"{label} {item['count']}"
                    draw.text(
                        (520 if side > 0 else 200, y), text, fill="#243b53",
                        font=_fitted_font(draw, text, 195), anchor="lm" if side > 0 else "rm",
                    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path, "PNG", optimize=True)
    return output_path


def _draw_chart_leaders(draw, items, angles, center_x=360, center_y=190, radius=100):
    labels = []
    for index, ((label, count), (start, end)) in enumerate(zip(items, angles)):
        angle = math.radians((start + end) / 2.0)
        sine, cosine = math.sin(angle), math.cos(angle)
        labels.append({
            "index": index, "label": str(label), "count": count,
            "side": 1 if cosine >= 0 else -1,
            "vertical": "top" if sine < -0.20 else "bottom" if sine > 0.20 else "middle",
            "x1": center_x + cosine * (radius + 1), "y1": center_y + sine * (radius + 1),
            "x2": center_x + cosine * (radius + 18), "y2": center_y + sine * (radius + 18),
            "desired_y": center_y + sine * 150,
        })
    for side in (-1, 1):
        for vertical, band_top, band_bottom in (
            ("top", 28, 125), ("middle", 155, 225), ("bottom", 270, 352)
        ):
            group = sorted(
                (item for item in labels if item["side"] == side and item["vertical"] == vertical),
                key=lambda item: item["desired_y"],
            )
            if not group:
                continue
            if len(group) == 1:
                ys = [max(band_top, min(band_bottom, group[0]["desired_y"]))]
            else:
                step = min(30, (band_bottom - band_top) / (len(group) - 1))
                midpoint = sum(item["desired_y"] for item in group) / len(group)
                first = max(band_top, min(
                    band_bottom - step * (len(group) - 1), midpoint - step * (len(group) - 1) / 2
                ))
                ys = [first + position * step for position in range(len(group))]
            for item, y in zip(group, ys):
                elbow_x, line_end_x = (490, 515) if side > 0 else (230, 205)
                draw.line(
                    (item["x1"], item["y1"], item["x2"], item["y2"], elbow_x, y, line_end_x, y),
                    fill=CHART_COLORS[item["index"] % len(CHART_COLORS)], width=2,
                )
                label = item["label"] if len(item["label"]) <= 24 else item["label"][:23] + "…"
                text = f"{label} {item['count']}"
                draw.text((520 if side > 0 else 200, y), text, fill="#243b53",
                          font=_fitted_font(draw, text, 195), anchor="lm" if side > 0 else "rm")


def _write_chart(items, output_path, chart_type="3d_doughnut"):
    """Render the chart style selected for one monthly tracker."""
    if chart_type == "doughnut":
        return _write_beveled_doughnut(items, output_path)
    image = Image.new("RGB", (720, 380), "white")
    draw = ImageDraw.Draw(image)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not items:
        draw.text((360, 190), "No data", fill="#63788a", font=_font(24, True), anchor="mm")
    elif chart_type == "bar":
        maximum = max(count for _, count in items)
        row_height = min(42, 330 / max(1, len(items)))
        bar_height = max(10, min(22, row_height - 8))
        top = (380 - row_height * len(items)) / 2
        for index, (label, count) in enumerate(items):
            y = top + index * row_height + row_height / 2
            display_label = str(label) if len(str(label)) <= 20 else str(label)[:19] + "…"
            draw.text((205, y), display_label, fill="#243b53", font=_font(18, True), anchor="rm")
            width = max(2, count / maximum * 400)
            draw.rounded_rectangle((220, y - bar_height / 2, 220 + width, y + bar_height / 2),
                                   radius=bar_height / 2, fill=CHART_COLORS[index % len(CHART_COLORS)])
            draw.text((228 + width, y), str(count), fill="#173f61", font=_font(18, True), anchor="lm")
    elif chart_type == "stacked_bar":
        total = sum(count for _, count in items)
        left, right, top, bottom = 70, 650, 155, 225
        bar_layer = Image.new("RGB", image.size, "white")
        bar_draw = ImageDraw.Draw(bar_layer)
        cursor = left
        label_positions, small_positions = [], []
        for index, (_, count) in enumerate(items):
            end = right if index == len(items) - 1 else cursor + (right - left) * count / total
            bar_draw.rectangle((cursor, top, end, bottom), fill=CHART_COLORS[index % len(CHART_COLORS)])
            if end - cursor >= 34:
                label_positions.append(((cursor + end) / 2, count))
            else:
                small_positions.append(((cursor + end) / 2, count))
            cursor = end
        mask = Image.new("L", image.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((left, top, right, bottom), radius=14, fill=255)
        image.paste(bar_layer, (0, 0), mask)
        draw = ImageDraw.Draw(image)
        for x, count in label_positions:
            draw.text((x, (top + bottom) / 2), str(count), fill="white",
                      font=_font(18, True), anchor="mm")
        for position, (x, count) in enumerate(small_positions):
            label_y = 125 if position % 2 == 0 else 260
            edge_y = top if position % 2 == 0 else bottom
            draw.line((x, edge_y, x, label_y + (10 if position % 2 == 0 else -10)),
                      fill="#173f61", width=2)
            draw.text((x, label_y), str(count), fill="#173f61", font=_font(18, True), anchor="mm")
        draw.rounded_rectangle((left, top, right, bottom), radius=14, outline="#173f61", width=2)
        draw.text((360, 285), f"TOTAL {total}", fill="#173f61", font=_font(20, True), anchor="mm")
    else:
        total = sum(count for _, count in items)
        center_x, center_y, radius, ring_width = 360, 190, 100, 52
        box = (center_x - radius, center_y - radius, center_x + radius, center_y + radius)
        angles, start = [], -90.0
        for _, count in items:
            end = start + count / total * 360.0
            angles.append((start, end))
            start = end
        is_doughnut = chart_type == "3d_doughnut"
        is_3d = chart_type in {"3d_pie", "3d_doughnut"}
        hole_radius = radius - ring_width
        if is_3d:
            for offset in range(16, 0, -2):
                shadow_box = (box[0], box[1] + offset, box[2], box[3] + offset)
                for index, (start, end) in enumerate(angles):
                    color = CHART_COLORS[index % len(CHART_COLORS)]
                    dark = tuple(max(0, int(color[pos:pos + 2], 16) - 48) for pos in (1, 3, 5))
                    draw.pieslice(shadow_box, start=start, end=end, fill=dark)
                if is_doughnut:
                    draw.ellipse((center_x - hole_radius, center_y - hole_radius + offset,
                                  center_x + hole_radius, center_y + hole_radius + offset), fill="white")
        for index, (start, end) in enumerate(angles):
            draw.pieslice(box, start=start, end=end, fill=CHART_COLORS[index % len(CHART_COLORS)],
                          outline="white", width=2)
        if is_doughnut:
            draw.ellipse((center_x - hole_radius, center_y - hole_radius,
                          center_x + hole_radius, center_y + hole_radius), fill="white")
            draw.text((center_x, center_y - 8), str(total), fill="#173f61", font=_font(28, True), anchor="mm")
            draw.text((center_x, center_y + 18), "TOTAL", fill="#63788a", font=_font(12, True), anchor="mm")
        _draw_chart_leaders(draw, items, angles, center_x, center_y, radius)
    image.save(output_path, "PNG", optimize=True)
    return output_path


def _write_doughnut(items, output_path):
    """Backward-compatible default renderer."""
    return _write_chart(items, output_path, "3d_doughnut")


def write_monthly_charts(data, output_dir, included_charts=None, chart_types=None):
    """Create inline charts and return ``(path, content_id)`` attachment pairs."""
    definitions = (
        ("monthly-incidents", data["incidents"], ("Status",)),
        ("monthly-ptc", data["ptc_cases"], ("Status",)),
        ("monthly-azure-bugs", data["azure_bugs"], ("Status", "State", "state")),
        ("monthly-azure-stories", data["azure_stories"], ("Status", "State", "state")),
        ("monthly-integration", data["integration_failures"], ("Integration", "Target", "target")),
    )
    included = {
        "incidents", "ptc_cases", "azure_bugs", "azure_stories", "integration_failures"
    } if included_charts is None else set(included_charts)
    chart_keys = {
        "monthly-incidents": "incidents",
        "monthly-ptc": "ptc_cases",
        "monthly-azure-bugs": "azure_bugs",
        "monthly-azure-stories": "azure_stories",
        "monthly-integration": "integration_failures",
    }
    definitions = tuple(definition for definition in definitions if chart_keys[definition[0]] in included)
    output_dir = Path(output_dir)
    chart_types = chart_types or {}
    return [(_write_chart(_chart_counts(rows, keys), output_dir / f"{cid}.png",
                          chart_types.get(chart_keys[cid], "3d_doughnut")), cid)
            for cid, rows, keys in definitions]


def collect_monthly_data(now=None, date_range=None):
    now = now or datetime.now(IST)
    start, end = resolve_date_range(date_range, now)
    incidents = load_incident_tracker()
    ptc_cases = load_ptc_tracker()
    azure_bugs = load_azure_tracker()
    azure_stories = load_user_stories_tracker()
    ops_failures = load_integration_failures(limit=0)
    try:
        wm_failures = scrape_windchill_data(status_mode="FAILED").get("transactions", [])
    except Exception:
        wm_failures = []
    l2_incidents = _filter_l2(incidents, ("Assigned To", "assigned_to"))
    created_incidents = _filter_window(
        l2_incidents, start, end, ("raw_created_date", "Created Date", "created_date")
    )
    resolved_incidents = _with_resolution_sla(_filter_any_window(
        l2_incidents, start, end,
        ("Resolved Date", "resolved_at", "Closed Date", "closed_at")
    ))
    return {
        "generated_at": now, "start": start, "end": end,
        "incidents": created_incidents,
        "resolved_incidents": resolved_incidents,
        "ptc_cases": _filter_window(
            _filter_l2(ptc_cases, ("Created By", "created_by", "Case Contact")), start, end,
            ("raw_created_date", "Created Date", "created_date")
        ),
        # Azure is a current-work snapshot (the same curated trackers used by
        # the daily digest), not a creation-event feed.  Keeping active backlog
        # rows here prevents valid bugs/stories from disappearing merely because
        # they were created before the selected reporting window.
        "azure_bugs": list(azure_bugs),
        "azure_stories": list(azure_stories),
        "integration_failures": _prod_failures(ops_failures, wm_failures, start, end),
    }


def build_monthly_report(data, included_charts=None, chart_types=None):
    generated = data["generated_at"]
    label = f"{data['start']:%d %b} - {data['end']:%d %b %Y}"
    included = {
        "incidents", "ptc_cases", "azure_bugs", "azure_stories", "integration_failures"
    } if included_charts is None else set(included_charts)
    month_name = data["start"].strftime("%b-%Y")
    chart_specs = (
        ("incidents", f"{month_name} created incidents by status", data["incidents"], ("Status",), "monthly-incidents",
         f"Total resolved/closed in {month_name}: {len(data.get('resolved_incidents', []))}"),
        ("ptc_cases", "PTC cases by status", data["ptc_cases"], ("Status",), "monthly-ptc", ""),
        ("azure_bugs", "Azure bugs by status", data["azure_bugs"], ("Status", "State", "state"), "monthly-azure-bugs", ""),
        ("azure_stories", "Azure user stories by status", data["azure_stories"], ("Status", "State", "state"), "monthly-azure-stories", ""),
        ("integration_failures", "PROD integration failures by integration (OPS + WM)", data["integration_failures"], ("Integration", "Target", "target"), "monthly-integration", ""),
    )
    charts = [_pivot(title, rows, keys, cid, note) for key, title, rows, keys, cid, note in chart_specs if key in included]
    # Match the daily digest KPI palette and icon language.
    totals = [
        ("Incidents", len(data["incidents"]), "#f59e0b", "&#128203;"),
        ("PTC cases", len(data["ptc_cases"]), "#7c3aed", "&#128295;"),
        ("Azure bugs", len(data["azure_bugs"]), "#e85d04", "&#128027;"),
        ("User stories", len(data["azure_stories"]), "#0ea5e9", "&#9729;"),
    ]
    card_cells = [
        '<td width="25%" valign="top" style="width:25%;padding:8px">'
        '<table class="kpi-card" role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'bgcolor="#ffffff" style="width:100%;background:#ffffff;border:1px solid #b8cad9;border-left:7px solid {color};'
        'border-radius:10px;border-collapse:separate;overflow:hidden"><tr><td style="padding:10px 12px;text-align:center">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
        f'<tr><td align="center" style="font-size:16px;line-height:18px;color:{color}">{icon}</td></tr>'
        f'<tr><td align="center" style="font-size:25px;line-height:29px;font-weight:bold;color:{color}">{count}</td></tr>'
        f'<tr><td align="center" style="font-weight:bold;line-height:18px">{label_}</td></tr>'
        '</table></td></tr></table></td>'
        for label_, count, color, icon in totals
    ]
    cards = "".join(card_cells)
    chart_rows = []
    for index in range(0, len(charts), 2):
        pair = charts[index:index + 2]
        right = pair[1] if len(pair) == 2 else '<td width="50%" style="width:50%;padding:8px"></td>'
        chart_rows.append(f'<tr>{pair[0]}{right}</tr>')
    chart_rows = "".join(chart_rows) or '<tr><td style="background:#fff;border:1px solid #b8cad9;padding:24px;text-align:center;color:#63788a">No monthly charts selected.</td></tr>'
    day_count = (data["end"] - data["start"]).days + 1
    html = f'<!doctype html><html><head><meta charset="utf-8"><meta name="color-scheme" content="light only"><meta name="supported-color-schemes" content="light only"><style>:root{{color-scheme:light only!important;supported-color-schemes:light only!important}}.mail-bg{{background:#edf3f8!important;color:#243b53!important}}.report-card,.kpi-card{{background:#ffffff!important}}.legend-label{{color:#243b53!important}}[data-ogsc] .mail-bg{{background:#edf3f8!important;color:#243b53!important}}[data-ogsc] .report-card,[data-ogsc] .kpi-card{{background:#ffffff!important}}[data-ogsc] .legend-label{{color:#243b53!important}}</style></head><body class="mail-bg" bgcolor="#edf3f8" style="margin:0;background:#edf3f8;color:#243b53;font:13px Segoe UI,Arial"><table class="mail-bg" role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#edf3f8" style="background:#edf3f8"><tr><td align="center"><table role="presentation" width="1180" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:1180px"><tr><td style="padding:18px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr><td style="padding:8px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#123f68" style="width:100%;background:#123f68;border-radius:14px;border-collapse:separate;overflow:hidden"><tr><td align="center" style="padding:22px;color:#ffffff;text-align:center"><h1 style="margin:0 0 8px;text-align:center">Command Center Monthly Report Card</h1><p style="margin:0;color:#d8e8f5;text-align:center">Reporting window {label} ({day_count} days) &middot; Generated {generated:%d %b %Y %H:%M IST} &middot; Configurable charts</p></td></tr></table></td></tr></table><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>{cards}</tr></table><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{chart_rows}</table><p style="padding:18px;text-align:center;color:#536b80">Detailed records for the selected window are included in the attached Excel workbook.</p></td></tr></table></td></tr></table></body></html>'
    return {"subject": f"[{str(ENV).upper()}] [Command Center] Monthly Report Card ({label})", "html": html}


def write_monthly_attachment(data, output_path, included_charts=None, chart_types=None):
    """Write a chart summary followed by the detailed monthly datasets."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheets = [
        (f"{data['start']:%b-%Y} Incidents", _incident_excel_rows(data)),
        ("PTC Cases", data["ptc_cases"]),
        ("Azure Bugs", data["azure_bugs"]),
        ("Azure User Stories", data["azure_stories"]),
        ("Integration Failures", data["integration_failures"]),
    ]
    with TemporaryDirectory(prefix="monthly-report-charts-") as chart_dir:
        with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
            workbook = writer.book
            summary = workbook.create_sheet("Report Summary", 0)
            summary.sheet_view.showGridLines = False
            summary.freeze_panes = "A8"
            for column in range(1, 18):
                summary.column_dimensions[get_column_letter(column)].width = 8.5

            summary.merge_cells("A1:Q1")
            summary["A1"] = "Command Center Monthly Report Card"
            summary["A1"].font = Font(name="Arial", size=18, bold=True, color="FFFFFF")
            summary["A1"].fill = PatternFill("solid", fgColor="123F68")
            summary["A1"].alignment = Alignment(horizontal="center", vertical="center")
            summary.row_dimensions[1].height = 32
            summary.merge_cells("A2:Q2")
            summary["A2"] = (
                f"Reporting window {data['start']:%d %b} - {data['end']:%d %b %Y}  |  "
                f"Generated {data['generated_at']:%d %b %Y %H:%M IST}"
            )
            summary["A2"].font = Font(name="Arial", size=10, color="D8E8F5")
            summary["A2"].fill = PatternFill("solid", fgColor="123F68")
            summary["A2"].alignment = Alignment(horizontal="center", vertical="center")

            kpis = (
                ("A4:D6", "Incidents", len(data["incidents"]), "F59E0B"),
                ("E4:H6", "PTC cases", len(data["ptc_cases"]), "7C3AED"),
                ("J4:M6", "Azure bugs", len(data["azure_bugs"]), "E85D04"),
                ("N4:Q6", "User stories", len(data["azure_stories"]), "0EA5E9"),
            )
            for cell_range, label, value, color in kpis:
                summary.merge_cells(cell_range)
                cell = summary[cell_range.split(":")[0]]
                cell.value = f"{value}\n{label}"
                cell.font = Font(name="Arial", size=14, bold=True, color=color)
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                cell.fill = PatternFill("solid", fgColor="FFFFFF")
                cell.border = Border(
                    left=Side(style="thick", color=color), right=Side(style="thin", color="B8CAD9"),
                    top=Side(style="thin", color="B8CAD9"), bottom=Side(style="thin", color="B8CAD9"),
                )

            chart_anchors = ("A9", "J9", "A32", "J32", "A55")
            title_ranges = ("A8:H8", "J8:Q8", "A31:H31", "J31:Q31", "A54:H54")
            included = {
                "incidents", "ptc_cases", "azure_bugs", "azure_stories", "integration_failures"
            } if included_charts is None else set(included_charts)
            chart_title_specs = (
                ("incidents", f"{data['start']:%b-%Y} created incidents by status"),
                ("ptc_cases", "PTC cases by status"),
                ("azure_bugs", "Azure bugs by status"),
                ("azure_stories", "Azure user stories by status"),
                ("integration_failures", "PROD integration failures by integration (OPS + WM)"),
            )
            chart_titles = tuple(title for key, title in chart_title_specs if key in included)
            chart_files = write_monthly_charts(
                data, chart_dir, included_charts=included_charts, chart_types=chart_types
            )
            for title, title_range, anchor, (chart_path, _) in zip(
                chart_titles, title_ranges, chart_anchors, chart_files
            ):
                summary.merge_cells(title_range)
                title_cell = summary[title_range.split(":")[0]]
                title_cell.value = title
                title_cell.font = Font(name="Arial", size=11, bold=True, color="173F61")
                title_cell.alignment = Alignment(horizontal="left", vertical="center")
                image = OpenpyxlImage(chart_path)
                image.width, image.height = 430, 227
                summary.add_image(image, anchor)

            for sheet_name, rows in sheets:
                frame = pd.DataFrame(rows)
                if frame.empty:
                    frame = pd.DataFrame({"Status": ["No records available"]})
                frame.to_excel(writer, sheet_name=sheet_name, index=False)
                sheet = workbook[sheet_name]
                sheet.freeze_panes = "A2"
                sheet.auto_filter.ref = sheet.dimensions
                sheet.sheet_view.showGridLines = False
                for cell in sheet[1]:
                    cell.fill = PatternFill("solid", fgColor="1F4E78")
                    cell.font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                for column_index, cells in enumerate(sheet.iter_cols(), 1):
                    width = min(45, max(12, max(len(str(cell.value or "")) for cell in cells) + 2))
                    sheet.column_dimensions[get_column_letter(column_index)].width = width
                    for cell in cells[1:]:
                        cell.font = Font(name="Arial", size=10)
                        cell.alignment = Alignment(vertical="top", wrap_text=width >= 40)
    return output_path
