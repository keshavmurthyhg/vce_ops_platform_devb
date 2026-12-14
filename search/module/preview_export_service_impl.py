"""Report-standard Word/PDF/HTML rendering for Command Center previews."""

from io import BytesIO
from pathlib import Path
from datetime import datetime
from html import escape as html_escape
import base64
import re
from xml.sax.saxutils import escape

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from common.report_standards import (
    REPORT_BODY_PT, REPORT_FONT, REPORT_SECTION_PT, REPORT_TITLE_PT,
    is_incident, record_link, status_colors,
)
from common.utils.report_naming import report_filename
from common.utils.links import get_archive_incident_url


def _safe(value, fallback=""):
    return str(value or fallback).strip()


def _split_record_numbers(value):
    """Split compound tracker fields into individual record identifiers."""
    return [item.strip() for item in re.split(r"[,;\n]+", _safe(value)) if item.strip()]


def _field(payload, label, fallback="-"):
    return next((_safe(item.get("value"), fallback) for item in payload.get("fields") or []
                 if _safe(item.get("label")).casefold() == label.casefold()), fallback)


def _records(payload):
    records = []
    if payload.get("number"):
        source = _safe(payload.get("source"))
        number = _safe(payload.get("number"))
        record_type = {
            "snow": "SNOW incident",
            "azure": "Azure bug",
            "ptc": "PTC case",
            "aom": "Azure user story",
        }.get(source.casefold(), source)
        record_status = _field(payload, "Status")
        if source.casefold() == "email" and re.fullmatch(r"C?\d{7,}", number, re.IGNORECASE):
            record_type = "PTC case"
            record_status = _safe(payload.get("record_status"), record_status)
        elif source.casefold() == "email" and re.fullmatch(r"INC\d+", number, re.IGNORECASE):
            record_type = "SNOW incident"
            record_status = _safe(payload.get("record_status"), record_status)
        records.append({"type": record_type, "number": number, "_primary_reference": True,
                        "url": payload.get("record_url"), "status": record_status,
                        "subject": payload.get("title")})
    for block in payload.get("blocks") or []:
        if block.get("kind") == "links":
            records.extend(block.get("items") or [])
    report = payload.get("incident_report") or {}
    additions = []
    additions.extend({"type": "SNOW incident", "number": number, "url": record_link("incident", number), "subject": report.get("short_description"), "status": report.get("status")}
                     for number in _split_record_numbers(report.get("number")))
    additions.extend({"type": "Azure bug", "number": number, "url": record_link("azure bug", number), "subject": "", "status": ""}
                     for number in _split_record_numbers(report.get("azure_bug")))
    additions.extend({"type": "PTC case", "number": number, "url": record_link("ptc case", number), "subject": "", "status": ""}
                     for number in _split_record_numbers(report.get("ptc_case")))
    additions.extend({
        "type": {"ptc_article": "PTC article", "azure_user_story": "Azure user story", "jira": "JIRA archive"}[ref.get("type")],
        "number": ref.get("id"), "url": ref.get("url"), "subject": ref.get("context") or ref.get("label"),
        "status": "Reference", "environment": ref.get("environment") or "",
    } for ref in report.get("references") or [] if ref.get("type") in {"ptc_article", "azure_user_story", "jira"})
    # The primary record and linked-record block can contain the same item.
    # Collapse duplicates while retaining the richest status/subject metadata.
    unique_records = []
    by_key = {}
    for record in records:
        key = str(record.get("number", "")).lstrip("C").casefold()
        if not key:
            continue
        if key not in by_key:
            by_key[key] = record
            unique_records.append(record)
            continue
        current = by_key[key]
        for field in ("type", "url", "status", "subject", "environment", "owner"):
            if not current.get(field) and record.get(field):
                current[field] = record.get(field)
        if record.get("_primary_reference"):
            current["_primary_reference"] = True
    records = unique_records
    existing = set(by_key)
    for record in additions:
        key = str(record.get("number", "")).lstrip("C").casefold()
        if not record.get("number"):
            continue
        if key not in existing:
            records.append(record); existing.add(key)
        else:
            current = next((item for item in records if str(item.get("number", "")).lstrip("C").casefold() == key), None)
            if current and is_incident(record.get("type"), record.get("number")) and record.get("status"):
                current["status"] = record.get("status")
            if current and _safe(current.get("type")).casefold() in {"ado", "azure"} and _safe(record.get("type")).casefold() == "azure bug":
                current["type"] = "Azure bug"
    for record in records:
        record["url"] = record.get("url") or record_link(record.get("type"), record.get("number"))
        if is_incident(record.get("type"), record.get("number")):
            record["archive_url"] = get_archive_incident_url(record.get("number"))
    return records


def _find(records, *terms):
    return next((record for record in records if any(
        term in f"{record.get('type', '')} {record.get('number', '')}".casefold() for term in terms
    )), None)


def _primary_records(records):
    def newest(candidates):
        def sort_key(record):
            digits = re.findall(r"\d+", _safe(record.get("number")))
            return int(digits[-1]) if digits else -1
        return max(candidates, key=sort_key, default=None)

    incident = newest([record for record in records if is_incident(record.get("type"), record.get("number"))])
    azure_bug = newest([record for record in records if _safe(record.get("type")).casefold() in {"azure bug", "az bug", "ado", "azure"}])
    ptc_records = [record for record in records if (
        "ptc" in _safe(record.get("type")).casefold()
        and "case" in _safe(record.get("type")).casefold()
    )]
    # A preview opened directly from a PTC/email reference remains anchored to
    # that case. For all other sources, use the newest linked PTC case.
    ptc_case = next((record for record in ptc_records if record.get("_primary_reference")), None) or newest(ptc_records)
    return incident, azure_bug, ptc_case


def _secondary_records(records, primary):
    primary_ids = {id(record) for record in primary if record}
    return [record for record in records if id(record) not in primary_ids]


def _record_type_label(record):
    kind = _safe((record or {}).get("type"))
    return "AZ US" if "user story" in kind.casefold() else kind


def _word_hyperlink(paragraph, label, url):
    if not url:
        run = paragraph.add_run(label); run.font.name = REPORT_FONT; run.font.size = Pt(REPORT_BODY_PT)
        return
    rel = paragraph.part.relate_to(url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True)
    hyperlink = OxmlElement("w:hyperlink"); hyperlink.set(qn("r:id"), rel)
    run = OxmlElement("w:r"); props = OxmlElement("w:rPr")
    for tag, attr in (("w:color", ("w:val", "000000")), ("w:u", ("w:val", "none")),
                      ("w:sz", ("w:val", str(REPORT_BODY_PT * 2)))):
        node = OxmlElement(tag); node.set(qn(attr[0]), attr[1]); props.append(node)
    fonts = OxmlElement("w:rFonts"); fonts.set(qn("w:ascii"), REPORT_FONT); fonts.set(qn("w:hAnsi"), REPORT_FONT); props.append(fonts)
    run.append(props); text = OxmlElement("w:t"); text.text = label; run.append(text); hyperlink.append(run); paragraph._p.append(hyperlink)


def _shade(cell, fill):
    node = OxmlElement("w:shd"); node.set(qn("w:fill"), fill); cell._tc.get_or_add_tcPr().append(node)


def _word_value(cell, value, url=None, bold=False, center=False, archive_url=None):
    paragraph = cell.paragraphs[0]; paragraph.clear()
    if center: paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if url:
        _word_hyperlink(paragraph, _safe(value, "-"), url)
        if archive_url:
            paragraph.add_run(" ")
            _word_hyperlink(paragraph, "[archive]", archive_url)
    else:
        run = paragraph.add_run(_safe(value, "-")); run.bold = bold; run.font.name = REPORT_FONT; run.font.size = Pt(REPORT_BODY_PT)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def _word_status(cell, status):
    fill, foreground = status_colors(status); _shade(cell, fill)
    _word_value(cell, status, bold=True, center=True)
    for run in cell.paragraphs[0].runs: run.font.color.rgb = RGBColor.from_string(foreground)


def _environment_colors(environment):
    return {
        "PROD": ("FEE2E2", "991B1B"),
        "TEST": ("CFFAFE", "155E75"),
        "QA": ("FFEDD5", "9A3412"),
        "UAT": ("F3E8FF", "6B21A8"),
        "DEVA": ("CCFBF1", "0F766E"),
        "DEVB": ("E0E7FF", "3730A3"),
    }.get(_safe(environment).upper(), ("FFFFFF", "000000"))


def _word_environment(cell, environment):
    value = _safe(environment, "-").upper()
    if value == "DEV":
        value = "DEVA"
    fill, foreground = _environment_colors(value)
    _shade(cell, fill); _word_value(cell, value, bold=value != "-", center=True)
    for run in cell.paragraphs[0].runs: run.font.color.rgb = RGBColor.from_string(foreground)


def _set_word_styles(document):
    normal = document.styles["Normal"]; normal.font.name = REPORT_FONT; normal.font.size = Pt(REPORT_BODY_PT)
    for name, size in (("Title", REPORT_TITLE_PT), ("Heading 1", REPORT_SECTION_PT), ("Heading 2", REPORT_SECTION_PT)):
        style = document.styles[name]; style.font.name = REPORT_FONT; style.font.size = Pt(size); style.font.color.rgb = RGBColor(0, 0, 0)


def _description(payload):
    report = payload.get("incident_report") or {}
    if report.get("description"):
        return _safe(report.get("description"))
    return next((_safe(block.get("text")) for block in payload.get("blocks") or []
                 if _safe(block.get("heading")).casefold() == "description"), _safe(payload.get("title"), "-"))


def _report_value(payload, key, field_label=None):
    report = payload.get("incident_report") or {}
    return _safe(report.get(key), _field(payload, field_label or key.replace("_", " ").title()))


def _ops_date(value):
    text = _safe(value, "-")
    if text == "-":
        return text
    cleaned = text.rsplit(" ", 1)[0] if text.upper().endswith((" IST", " CET", " CEST")) else text
    for pattern in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d", "%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%d-%b-%Y"):
        try:
            return datetime.strptime(cleaned, pattern).strftime("%d-%b-%Y")
        except ValueError:
            continue
    return text


def _incident_closed(payload):
    report = payload.get("incident_report") or {}
    status = _safe(report.get("status"), _field(payload, "Status")).casefold()
    return "resolved" in status or "closed" in status


def _resolved_date(payload, primary_incident=None):
    """Hide a stale resolution date while the primary incident is still active."""
    report = payload.get("incident_report") or {}
    status = _safe((primary_incident or {}).get("status"), report.get("status") or _field(payload, "Status")).casefold()
    if status in {"on hold", "onhold", "new", "in progress", "in-progress"}:
        return ""
    return _ops_date(_report_value(payload, "resolved_date", "Resolved Date"))


def _rca_heading(report):
    number = _safe(report.get("number"), "INCIDENT")
    created = _ops_date(report.get("created_date"))
    resolved = _ops_date(report.get("resolved_date"))
    return f"RCA — {number} — Created Date: {created} — Resolved Date: {resolved}"


def _incident_reports(payload):
    reports = payload.get("incident_reports") or []
    if not reports and payload.get("incident_report"):
        reports = [payload.get("incident_report")]
    return [report for report in reports if report]


def _closed_rca_reports(payload):
    return [report for report in _incident_reports(payload) if (
        ("resolved" in _safe(report.get("status")).casefold() or "closed" in _safe(report.get("status")).casefold())
        and any(report.get(key) for key in ("problem", "analysis", "resolution"))
    )]


def _word_record_value(cell, record, include_status=False):
    record = record or {}
    _word_value(cell, record.get("number"), record.get("url"), archive_url=record.get("archive_url"))
    status = _safe(record.get("status")) if include_status else ""
    if status:
        _, foreground = status_colors(status)
        run = cell.paragraphs[0].add_run(f" - {status.upper()}")
        run.bold = True; run.font.name = REPORT_FONT; run.font.size = Pt(9)
        run.font.color.rgb = RGBColor.from_string(foreground)


def _word_card(document, item):
    state = item.get("state") or "neutral"
    accent = {"sent": "16A34A", "received-action": "DC2626", "received-information": "F59E0B", "work-note": "EAB308", "comment": "8B5CF6"}.get(state, "64748B")
    fill = {"sent": "F0FDF4", "received-action": "FEF2F2", "received-information": "FFFBEB", "work-note": "FEFCE8", "comment": "F5F3FF"}.get(state, "F8FAFC")
    table = document.add_table(rows=1, cols=1); cell = table.cell(0, 0); _shade(cell, fill)
    borders = OxmlElement("w:tcBorders"); left = OxmlElement("w:left")
    for name, value in (("w:val", "single"), ("w:sz", "28"), ("w:color", accent)):
        left.set(qn(name), value)
    borders.append(left); cell._tc.get_or_add_tcPr().append(borders)
    p = cell.paragraphs[0]
    p.paragraph_format.tab_stops.add_tab_stop(Inches(6.0), WD_TAB_ALIGNMENT.RIGHT)
    author = p.add_run(_safe(item.get("author"), "Unknown")); author.bold = True; author.font.name = REPORT_FONT
    if item.get("tags"):
        for tag in item.get("tags") or []:
            badge = p.add_run(f"   {tag}"); badge.bold = True; badge.font.name = REPORT_FONT; badge.font.size = Pt(9)
            badge.font.color.rgb = RGBColor.from_string(accent)
    timestamp = p.add_run(f"\t{_safe(item.get('timestamp'))}"); timestamp.font.name = REPORT_FONT
    text = p.add_run(f"\n{_safe(item.get('text'), '-')}"); text.font.name = REPORT_FONT; text.font.size = Pt(REPORT_BODY_PT)
    document.add_paragraph("").paragraph_format.space_after = Pt(0)


def _word_reference_table(document, block):
    document.add_heading(_safe(block.get("heading"), "REFERENCES").upper(), level=2)
    table = document.add_table(rows=1, cols=4); table.style = "Table Grid"
    for index, label in enumerate(("DCN NUMBER", "ENVIRONMENT", "PART NUMBER", "ENVIRONMENT")):
        _shade(table.rows[0].cells[index], "D9D9D9"); _word_value(table.rows[0].cells[index], label, bold=True, center=True)
    for item in block.get("items") or []:
        cells = table.add_row().cells
        _word_value(cells[0], item.get("dcn_number"), item.get("dcn_url"), center=True)
        _word_environment(cells[1], item.get("dcn_environment"))
        _word_value(cells[2], item.get("part_number"), item.get("part_url"), center=True)
        _word_environment(cells[3], item.get("part_environment"))


def build_preview_docx(payload):
    document = Document(); _set_word_styles(document)
    section = document.sections[0]; section.top_margin = section.bottom_margin = Inches(.6); section.left_margin = section.right_margin = Inches(1)
    title = document.add_paragraph(style="Title"); title.alignment = WD_ALIGN_PARAGRAPH.CENTER; title.add_run("INCIDENT REPORT")
    records = _records(payload); incident, azure, ptc = _primary_records(records)
    if not incident:
        warning = document.add_paragraph(); warning.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = warning.add_run("No linked incident was found. Create and link an INC before using this report.")
        run.bold = True; run.font.color.rgb = RGBColor(0x9A, 0x34, 0x12)
    secondary = _secondary_records(records, (incident, azure, ptc))
    header = document.add_table(rows=4, cols=4); header.style = "Table Grid"
    rows = [
        ("INCIDENT", incident, "CREATED BY", _report_value(payload, "created_by", "Created By")),
        ("AZURE BUG", azure, "CREATED DATE", _report_value(payload, "created_date", "Created Date")),
        ("PTC CASE", ptc, "ASSIGNED TO", _report_value(payload, "assigned_to", "Assigned To")),
        ("PRIORITY", {"number": _report_value(payload, "priority", "Priority")}, "RESOLVED DATE", _resolved_date(payload, incident)),
    ]
    for index, (label, record, right_label, right_value) in enumerate(rows):
        for cell_index, heading in ((0, label), (2, right_label)):
            _shade(header.rows[index].cells[cell_index], "D9D9D9"); _word_value(header.rows[index].cells[cell_index], heading, bold=True)
        _word_record_value(header.rows[index].cells[1], record, include_status=label in {"INCIDENT", "AZURE BUG", "PTC CASE"})
        if right_label == "RESOLVED DATE" and not right_value:
            header.rows[index].cells[3].paragraphs[0].clear()
        else:
            _word_value(header.rows[index].cells[3], _ops_date(right_value) if right_label in {"CREATED DATE", "RESOLVED DATE"} else right_value)
    document.add_paragraph("")
    description = document.add_table(rows=2, cols=2); description.style = "Table Grid"
    for index, label in enumerate(("SHORT DESCRIPTION", "DESCRIPTION")):
        _shade(description.rows[0].cells[index], "D9D9D9"); _word_value(description.rows[0].cells[index], label, bold=True, center=True)
    _word_value(description.rows[1].cells[0], _report_value(payload, "short_description") or payload.get("title")); _word_value(description.rows[1].cells[1], _description(payload))
    for report in _closed_rca_reports(payload):
        document.add_paragraph("")
        document.add_heading(_rca_heading(report), level=2)
        rca = document.add_table(rows=0, cols=2); rca.style = "Table Grid"
        for label, value in (("PROBLEM STATEMENT", report.get("problem")), ("ROOT CAUSE", report.get("analysis")), ("RESOLUTION", report.get("resolution"))):
            cells = rca.add_row().cells; _shade(cells[0], "F1F5F9")
            _word_value(cells[0], label, bold=True); _word_value(cells[1], value)
    if secondary:
        document.add_heading("LINKED RECORDS", level=2)
        table = document.add_table(rows=1, cols=5); table.style = "Table Grid"
        for index, label in enumerate(("TYPE", "RECORD", "DESCRIPTION", "ENVIRONMENT", "STATUS")):
            _shade(table.rows[0].cells[index], "D9D9D9"); _word_value(table.rows[0].cells[index], label, bold=True, center=True)
        for record in secondary:
            cells = table.add_row().cells
            _word_value(cells[0], _record_type_label(record), center=True)
            _word_value(cells[1], record.get("number"), record.get("url"), center=True, archive_url=record.get("archive_url"))
            _word_value(cells[2], record.get("subject")); _word_environment(cells[3], record.get("environment"))
            _word_status(cells[4], record.get("status"))
    for block in payload.get("blocks") or []:
        if block.get("kind") in {"links", "warning"} or _safe(block.get("heading")).casefold() in {"description", "problem statement", "root cause", "resolution"}: continue
        if block.get("kind") == "windchill_references":
            _word_reference_table(document, block); continue
        document.add_heading(_safe(block.get("heading"), "DETAILS").upper(), level=2)
        if block.get("kind") == "cards":
            for item in block.get("items") or []:
                _word_card(document, item)
        else: document.add_paragraph(_safe(block.get("text"), "No information available."))
    output = BytesIO(); document.save(output); output.seek(0); return output


def build_preview_xlsx(payload):
    """Build the focused CC preview workbook using the platform Excel style."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "CC Preview"
    thin = Side(style="thin", color="CCCCCC")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    dark_fill = PatternFill("solid", fgColor="1E2A3A")
    header_fill = PatternFill("solid", fgColor="2C3E50")
    label_fill = PatternFill("solid", fgColor="E8EBEF")
    white_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
    label_font = Font(name="Segoe UI", size=10, bold=True, color="242424")
    value_font = Font(name="Segoe UI", size=10, color="242424")
    link_font = Font(name="Segoe UI", size=10, color="000000", underline=None)
    left = Alignment(horizontal="left", vertical="top", wrap_text=True)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)

    def style_range(row, start, end, *, fill=None, font=None, alignment=None):
        for column in range(start, end + 1):
            cell = sheet.cell(row=row, column=column)
            cell.border = border
            cell.fill = fill or PatternFill(fill_type=None)
            cell.font = font or value_font
            cell.alignment = alignment or left

    def add_section_title(row, title):
        sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=6)
        cell = sheet.cell(row=row, column=1, value=title)
        style_range(row, 1, 6, fill=header_fill, font=white_font, alignment=left)
        sheet.row_dimensions[row].height = 22
        return row + 1

    def set_link(cell, value, url):
        cell.value = _safe(value, "-")
        cell.font = link_font if url else value_font
        if url:
            cell.hyperlink = url
            cell.style = "Hyperlink"
            cell.font = link_font

    records = _records(payload)
    incident, azure, ptc = _primary_records(records)
    secondary = _secondary_records(records, (incident, azure, ptc))
    report = payload.get("incident_report") or {}

    sheet.merge_cells("A1:F1")
    title = sheet["A1"]
    title.value = f"Command Center — Incident Report — {_safe(payload.get('number') or payload.get('title'), 'Preview')}"
    style_range(1, 1, 6, fill=dark_fill, font=Font(name="Segoe UI", size=13, bold=True, color="FFFFFF"), alignment=left)
    sheet.row_dimensions[1].height = 28

    summary = [
        ("Incident", incident, "Created By", _report_value(payload, "created_by", "Created By")),
        ("Azure Bug", azure, "Created Date", _ops_date(_report_value(payload, "created_date", "Created Date"))),
        ("PTC Case", ptc, "Assigned To", _report_value(payload, "assigned_to", "Assigned To")),
        ("Priority", {"number": _report_value(payload, "priority", "Priority")}, "Resolved Date", _resolved_date(payload, incident)),
    ]
    row = 3
    for left_label, record, right_label, right_value in summary:
        sheet.cell(row, 1, left_label); style_range(row, 1, 1, fill=label_fill, font=label_font, alignment=left)
        left_value = sheet.cell(row, 2)
        set_link(left_value, (record or {}).get("number"), (record or {}).get("url"))
        status = _safe((record or {}).get("status")) if left_label in {"Incident", "Azure Bug", "PTC Case"} else ""
        if status:
            left_value.value = f"{left_value.value} — {status.upper()}"
        style_range(row, 2, 2, font=value_font, alignment=left)
        if (record or {}).get("url"):
            left_value.font = link_font
        sheet.cell(row, 3, right_label); style_range(row, 3, 3, fill=label_fill, font=label_font, alignment=left)
        displayed_right_value = "" if right_label == "Resolved Date" and not right_value else _safe(right_value, "-")
        sheet.cell(row, 4, displayed_right_value); style_range(row, 4, 5, font=value_font, alignment=left)
        if left_label == "Incident" and (record or {}).get("archive_url"):
            set_link(sheet.cell(row, 5), "[archive]", record.get("archive_url"))
        else:
            sheet.merge_cells(start_row=row, start_column=4, end_row=row, end_column=5)
        row += 1

    row += 1
    row = add_section_title(row, "DESCRIPTION")
    for column, label in ((1, "Short Description"), (3, "Description")):
        sheet.cell(row, column, label)
    sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=2)
    sheet.merge_cells(start_row=row, start_column=3, end_row=row, end_column=5)
    style_range(row, 1, 5, fill=label_fill, font=label_font, alignment=left)
    row += 1
    sheet.cell(row, 1, _report_value(payload, "short_description") or payload.get("title"))
    sheet.cell(row, 3, _description(payload))
    sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=2)
    sheet.merge_cells(start_row=row, start_column=3, end_row=row, end_column=5)
    style_range(row, 1, 5, font=value_font, alignment=left)
    sheet.row_dimensions[row].height = 60
    row += 2

    for rca_report in _closed_rca_reports(payload):
        row = add_section_title(row, _rca_heading(rca_report))
        for label, value in (("Problem Statement", rca_report.get("problem")), ("Root Cause", rca_report.get("analysis")), ("Resolution", rca_report.get("resolution"))):
            sheet.cell(row, 1, label); sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=2)
            sheet.cell(row, 3, _safe(value, "-")); sheet.merge_cells(start_row=row, start_column=3, end_row=row, end_column=6)
            style_range(row, 1, 2, fill=label_fill, font=label_font, alignment=left)
            style_range(row, 3, 6, font=value_font, alignment=left)
            row += 1
        row += 1

    if secondary:
        row = add_section_title(row, "LINKED RECORDS")
        for column, label in enumerate(("Type", "Record", "Description", "Environment", "Status", "Archive"), 1):
            sheet.cell(row, column, label)
        style_range(row, 1, 6, fill=label_fill, font=label_font, alignment=center)
        row += 1
        for item in secondary:
            values = (_record_type_label(item), item.get("number"), item.get("subject"), item.get("environment"), item.get("status"))
            for column, value in enumerate(values, 1):
                sheet.cell(row, column, _safe(value, "-"))
            set_link(sheet.cell(row, 2), item.get("number"), item.get("url"))
            set_link(sheet.cell(row, 6), "[archive]" if item.get("archive_url") else "-", item.get("archive_url"))
            style_range(row, 1, 6, font=value_font, alignment=left)
            if item.get("url"): sheet.cell(row, 2).font = link_font
            if item.get("archive_url"): sheet.cell(row, 6).font = link_font
            row += 1
        row += 1

    reference_items = [item for block in payload.get("blocks") or [] if block.get("kind") == "windchill_references" for item in block.get("items") or []]
    if reference_items:
        row = add_section_title(row, "WINDCHILL REFERENCES")
        for column, label in enumerate(("DCN Number", "Environment", "Part Number", "Environment"), 1):
            sheet.cell(row, column, label)
        style_range(row, 1, 4, fill=label_fill, font=label_font, alignment=center)
        row += 1
        for item in reference_items:
            set_link(sheet.cell(row, 1), item.get("dcn_number"), item.get("dcn_url"))
            sheet.cell(row, 2, _safe(item.get("dcn_environment"), "-"))
            set_link(sheet.cell(row, 3), item.get("part_number"), item.get("part_url"))
            sheet.cell(row, 4, _safe(item.get("part_environment"), "-"))
            style_range(row, 1, 4, font=value_font, alignment=center)
            if item.get("dcn_url"): sheet.cell(row, 1).font = link_font
            if item.get("part_url"): sheet.cell(row, 3).font = link_font
            row += 1

    for index, width in enumerate((22, 24, 55, 24, 20, 14), 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = "A3"
    sheet.sheet_view.showGridLines = False
    output = BytesIO(); workbook.save(output); output.seek(0); return output


def build_preview_html(payload):
    """Build a portable, self-contained preview with offline interactions."""
    def h(value, fallback=""):
        return html_escape(_safe(value, fallback), quote=True)

    def link(value, url, archive_url=None):
        label = h(value, "-")
        primary = f'<a href="{h(url)}" target="_blank" rel="noopener noreferrer">{label}</a>' if url else label
        retry = (f' <a class="archive-retry" href="{h(archive_url)}" target="_blank" '
                 f'rel="noopener noreferrer" title="Active record not found? Try archived incident" '
                 f'aria-label="Try archived incident"><img src="/common/static/icons/archive.svg" width="14" height="14" alt=""></a>') if archive_url else ""
        return primary + retry

    def windchill_link(value, url):
        label = h(value, "-")
        if not value or not url:
            return label
        return (f'<a href="{h(url)}" target="_blank" rel="noopener noreferrer" '
                f'data-copy-number="{h(value)}" title="Copy {h(value)} and open Windchill">{label}</a>')

    section_index = 0
    def section(heading, content, searchable=""):
        nonlocal section_index
        section_index += 1
        return (f'<details open id="section-{section_index}" data-section data-title="{h(heading, "Details")}" data-search="{h(searchable)}"><summary>{h(heading, "Details")}'
                f'</summary><div class="section-body">{content}</div></details>')

    records = _records(payload)
    incident, azure, ptc = _primary_records(records)
    report = payload.get("incident_report") or {}
    metadata = [
        ("Incident", incident, "Created by", _report_value(payload, "created_by", "Created By")),
        ("Azure bug", azure, "Created date", _ops_date(_report_value(payload, "created_date", "Created Date"))),
        ("PTC case", ptc, "Assigned to", _report_value(payload, "assigned_to", "Assigned To")),
        ("Priority", {"number": _report_value(payload, "priority", "Priority")}, "Resolved date", _resolved_date(payload, incident)),
    ]
    meta_html = "".join(
        f'<div class="label">{h(left_label)}</div><div>{link((left or {}).get("number"), (left or {}).get("url"), (left or {}).get("archive_url"))}'
        f'{f" <span class=status>{h(_safe((left or {}).get(chr(115)+chr(116)+chr(97)+chr(116)+chr(117)+chr(115))).upper())}</span>" if (left or {}).get("status") and left_label in {"Incident", "Azure bug", "PTC case"} else ""}</div>'
        f'<div class="label">{h(right_label)}</div><div>{"" if right_label == "Resolved date" and not right_value else h(right_value, "-")}</div>'
        for left_label, left, right_label, right_value in metadata
    )
    sections = []
    description_html = (f'<div class="description-grid"><div><b>Short description</b><p>{h(_report_value(payload, "short_description") or payload.get("title"), "-")}</p></div>'
                        f'<div><b>Description</b><p>{h(_description(payload), "-")}</p></div></div>')
    sections.append(section("Description", description_html, _description(payload)))

    for rca_report in _closed_rca_reports(payload):
        rca = [("Problem statement", rca_report.get("problem")), ("Root cause", rca_report.get("analysis")), ("Resolution", rca_report.get("resolution"))]
        sections.append(section(_rca_heading(rca_report), "".join(
            f'<div class="analysis"><b>{h(label)}</b><p>{h(value, "-")}</p></div>' for label, value in rca
        ), " ".join(_safe(value) for _, value in rca)))

    secondary = _secondary_records(records, (incident, azure, ptc))
    if secondary:
        rows = "".join(f'<tr><td>{h(_record_type_label(item))}</td><td>{link(item.get("number"), item.get("url"), item.get("archive_url"))}</td>'
                       f'<td>{h(item.get("subject"), "-")}</td><td>{h(item.get("environment"), "-")}</td><td>{h(item.get("status"), "-")}</td></tr>' for item in secondary)
        sections.append(section("Linked records", f'<div class="table-wrap"><table class="linked-records-table"><thead><tr><th>Type</th><th>Record</th><th>Description</th><th>Environment</th><th>Status</th></tr></thead><tbody>{rows}</tbody></table></div>', " ".join(str(item) for item in secondary)))

    for block in payload.get("blocks") or []:
        kind, heading = block.get("kind"), _safe(block.get("heading"), "Details")
        if kind in {"links", "warning"} or heading.casefold() in {"description", "problem statement", "root cause", "resolution"}:
            continue
        if kind == "windchill_references":
            rows = "".join(f'<tr><td>{windchill_link(item.get("dcn_number"), item.get("dcn_url"))}</td><td>{h(item.get("dcn_environment"), "-")}</td>'
                           f'<td>{windchill_link(item.get("part_number"), item.get("part_url"))}</td><td>{h(item.get("part_environment"), "-")}</td></tr>' for item in block.get("items") or [])
            content = f'<div class="table-wrap"><table class="windchill-references-table"><thead><tr><th>DCN</th><th>Environment</th><th>Part number</th><th>Environment</th></tr></thead><tbody>{rows}</tbody></table></div>'
        elif kind == "cards":
            cards = []
            for item in block.get("items") or []:
                author = _safe(item.get("author"), "Unknown")
                initials = "".join(part[0] for part in author.split()[:2]).upper() or "?"
                state = _safe(item.get("state"), "neutral")
                tags = item.get("tags") or []
                if state in {"work-note", "comment"}:
                    note_class = "cc-preview-note-work-notes" if state == "work-note" else "cc-preview-note-additional-comments"
                    kind_label = next((_safe(tag) for tag in tags if tag), "Work note" if state == "work-note" else "Additional comment")
                    cards.append(f'<article class="cc-preview-note {note_class}"><div class="cc-preview-note-meta">'
                                 f'<span class="cc-preview-note-avatar">{h(initials)}</span><strong>{h(author)}</strong>'
                                 f'<span class="cc-preview-note-trailing"><span class="cc-preview-note-kind">{h(kind_label)}</span>'
                                 f'<span class="cc-preview-note-separator" aria-hidden="true">&bull;</span>'
                                 f'<time>{h(item.get("timestamp"))}</time></span></div>'
                                 f'<div class="cc-preview-note-content">{h(item.get("text"), "-")}</div>'
                                 f'<button class="cc-preview-note-copy" type="button" title="Copy note" aria-label="Copy note">&#128203;</button></article>')
                else:
                    state_class = f" cc-support-communication-{h(state)}" if state != "neutral" else ""
                    tag_html = "".join(f'<span class="{("cc-support-direction-sent" if "sent" in _safe(tag).casefold() else "cc-support-direction-received" if "recv" in _safe(tag).casefold() else "cc-support-action-required" if "action" in _safe(tag).casefold() else "")}">{h(tag)}</span>' for tag in tags)
                    cards.append(f'<article class="cc-support-communication{state_class}"><div class="cc-support-communication-head">'
                                 f'<strong>{h(author)}</strong><div class="cc-support-communication-tags">{tag_html}</div>'
                                 f'<time>{h(item.get("timestamp"))}</time></div><div class="cc-support-communication-subject">{h(item.get("text"), "-")}</div></article>')
            content = '<div class="cc-preview-activity-list">' + "".join(cards) + "</div>"
        else:
            content = f'<p class="pre">{h(block.get("text"), "No information available.")}</p>'
        sections.append(section(heading, content, str(block)))

    warning = "" if incident else '<div class="warning">No linked incident was found. Create and link an INC before using this report.</div>'
    title = h(payload.get("number") or payload.get("title"), "Preview")
    download_base = re.sub(r"[^A-Za-z0-9_-]+", "_", _safe(payload.get("number") or payload.get("title"), "tracker_preview")).strip("_") or "tracker_preview"
    export_stem = f"command_center_{download_base}_preview"
    word_filename = report_filename(export_stem, "docx")
    pdf_filename = report_filename(export_stem, "pdf")
    excel_filename = report_filename(export_stem, "xlsx")
    word_data = base64.b64encode(build_preview_docx(payload).getvalue()).decode("ascii")
    pdf_data = base64.b64encode(build_preview_pdf(payload).getvalue()).decode("ascii")
    excel_data = base64.b64encode(build_preview_xlsx(payload).getvalue()).decode("ascii")
    logo_path = Path(__file__).resolve().parents[2] / "common" / "static" / "images" / "ops-platform-logo.svg"
    logo_data = base64.b64encode(logo_path.read_bytes()).decode("ascii") if logo_path.exists() else ""
    document = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Command Center {title} preview</title><style>
:root{{--accent:#{h(payload.get("accent"), "0F6CBD")};color-scheme:light}}*{{box-sizing:border-box}}html{{scroll-behavior:smooth}}body{{margin:0;background:#f5f4f3;color:#242424;font:13px 'Segoe UI',Arial,sans-serif;overflow:hidden}}.app-shell{{display:flex;flex-direction:column;height:100vh;overflow:hidden}}.top-bar{{height:48px;min-height:48px;display:flex;align-items:center;gap:12px;padding:0 12px 0 4px;background:#1f1f1f;color:#fff}}.top-bar-left,.top-bar-right{{display:flex;align-items:center;gap:9px}}.top-bar-left{{min-width:330px}}.top-bar-center{{display:flex;flex:1;justify-content:center}}.top-bar-right{{justify-content:flex-end;min-width:190px}}.waffle-btn,.top-icon-btn{{display:grid;place-items:center;width:36px;height:36px;padding:0;border:0;background:transparent;color:#fff}}.top-icon-btn svg,.rail-btn svg{{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}}.waffle-grid{{display:grid;grid-template-columns:repeat(3,3px);gap:3px}}.waffle-grid i{{width:3px;height:3px;background:currentColor}}.brand-logo{{width:30px;height:30px;object-fit:contain}}.brand-name{{font-weight:600}}.brand-divider{{color:#777}}.module-label{{font-weight:600}}.global-search{{width:min(560px,100%);height:32px;padding:0 12px;border:1px solid #ffffff2e;background:#ffffff1a;color:#fff}}.global-search::placeholder{{color:#ffffff8c}}.avatar{{display:grid;width:30px;height:30px;place-items:center;border-radius:50%;background:#0f6cbd;font-weight:700}}.body-row{{display:flex;min-height:0;flex:1}}.icon-rail{{width:48px;flex:none;padding-top:8px;background:#f3f2f1;border-right:1px solid #e1dfdd}}.rail-btn{{display:grid;width:48px;height:44px;padding:0;place-items:center;border:0;border-radius:0;background:transparent;color:#616161;font-size:18px}}.rail-btn.rail-active{{color:#0f6cbd;background:#edebe9;border-left:3px solid #0f6cbd}}.fly-panel{{width:250px;flex:none;display:flex;flex-direction:column;background:#fff;border-right:1px solid #e1dfdd}}.fly-panel-header{{height:48px;display:flex;align-items:center;padding:0 16px;border-bottom:1px solid #e1dfdd;font-size:14px;font-weight:600}}.fly-panel-body{{min-height:0;overflow:auto;padding:10px}}.navigator h2{{font-size:10px;text-transform:uppercase;color:#616161;margin:8px}}.navigator button{{display:block;width:100%;border:0;text-align:left;margin:2px 0;padding:9px;border-radius:4px}}.navigator button.active{{background:#edebe9;color:#0f6cbd;font-weight:600}}.main-area{{display:flex;min-width:0;flex:1;flex-direction:column}}.sub-toolbar{{height:44px;min-height:44px;display:flex;align-items:center;gap:8px;padding:0 14px;background:#fff;border-bottom:1px solid #e1dfdd}}.sub-toolbar .toolbar-title{{margin-right:auto;font-weight:600}}.sub-toolbar input{{width:min(420px,35vw);height:30px}}.page-scroll{{min-height:0;flex:1;overflow:auto}}main{{max-width:1280px;margin:18px auto;padding:0 18px 40px}}.hero{{background:#fff;border-top:5px solid var(--accent);border-radius:8px;box-shadow:0 2px 8px #0000000d;padding:22px}}h1{{margin:0;font-size:27px}}.subtitle{{color:#616161;margin:5px 0 20px}}button,input{{font:inherit;border:1px solid #aeb8c4;border-radius:4px;padding:8px 11px;background:#fff}}button{{cursor:pointer}}button:hover{{background:#edebe9}}.download{{border-color:#0f6cbd;color:#0f6cbd;font-weight:600}}.metadata{{display:grid;grid-template-columns:140px 1fr 140px 1fr;border:1px solid #cbd2da;border-bottom:0}}.metadata>div{{padding:9px;border-bottom:1px solid #cbd2da}}.label,th{{background:#e8ebef;font-weight:700;text-transform:uppercase;font-size:12px}}a{{color:#075ea8;font-weight:600}}.status{{display:inline-block;background:#e8eef8;border-radius:99px;padding:2px 7px;font-size:12px}}.warning{{margin-top:16px;padding:11px;background:#fff2df;color:#8a4200;border-left:4px solid #e78300}}#preview{{margin-top:14px}}details{{scroll-margin-top:18px;background:#fff;margin-bottom:14px;border:1px solid #e1dfdd;border-radius:8px;overflow:hidden}}summary{{cursor:pointer;padding:13px 16px;background:#f7f8fa;font-weight:700;text-transform:uppercase}}.section-body{{padding:16px}}.description-grid{{display:grid;grid-template-columns:1fr 2fr;gap:22px}}p{{white-space:pre-wrap;line-height:1.45}}table{{width:100%;border-collapse:collapse}}th,td{{padding:9px;border:1px solid #cbd2da;text-align:left}}.table-wrap{{overflow:auto}}.linked-records-table tbody td:not(:nth-child(3)){{text-align:center;vertical-align:middle}}.windchill-references-table th,.windchill-references-table td{{text-align:center;vertical-align:middle}}.cc-preview-activity-list{{display:grid;gap:8px}}.cc-support-communication{{padding:10px 12px;border:1px solid #dbe2ea;border-left:5px solid #dc2626;border-radius:6px;background:#fff}}.cc-support-communication-sent{{border-left-color:#16a34a;background:#f7fff9}}.cc-support-communication-received-information{{border-left-color:#f59e0b;background:#fffdf5}}.cc-support-communication-received-action{{border-left-color:#dc2626;background:#fff8f8}}.cc-support-communication-head{{display:flex;align-items:center;gap:9px}}.cc-support-communication-head strong{{color:#172b46;font-size:12px}}.cc-support-communication-head time{{margin-left:auto;color:#64748b;font-size:10.5px}}.cc-support-communication-tags{{display:flex;gap:5px}}.cc-support-communication-tags span{{padding:2px 7px;border-radius:999px;background:#f1f5f9;color:#475569;font-size:9.5px;font-weight:700}}.cc-support-direction-sent{{background:#dcfce7!important;color:#166534!important}}.cc-support-direction-received{{background:#dbeafe!important;color:#1d4ed8!important}}.cc-support-action-required{{background:#fee2e2!important;color:#b91c1c!important}}.cc-support-communication-subject{{margin-top:8px;color:#334155;font-size:12px;line-height:1.45}}.cc-preview-note{{position:relative;padding:12px 42px 25px 14px;border:1px solid #e5e7eb;border-left:5px solid #0f6cbd;border-radius:6px;background:#fff;color:#333;font-size:12.5px;line-height:1.5}}.cc-preview-note-work-notes{{border-left-color:#facc15}}.cc-preview-note-additional-comments{{border-left-color:#0f6cbd}}.cc-preview-note-meta{{display:flex;align-items:center;gap:8px;margin-bottom:12px}}.cc-preview-note-avatar{{display:inline-flex;width:30px;height:30px;flex:0 0 30px;align-items:center;justify-content:center;border-radius:50%;background:#f3f4f6;color:#334155;font-size:11px}}.cc-preview-note-trailing{{display:flex;align-items:center;gap:7px;margin-left:auto;color:#64748b;white-space:nowrap}}.cc-preview-note-kind{{font-size:12px}}.cc-preview-note-copy{{position:absolute;right:10px;bottom:8px;width:24px;height:24px;padding:0;border:0;background:transparent}}.modal-backdrop{{position:fixed;inset:0;z-index:50;display:grid;place-items:center;background:#0008}}.help-dialog{{width:min(560px,calc(100vw - 32px));max-height:80vh;overflow:auto;padding:22px;border-radius:8px;background:#fff;box-shadow:0 16px 48px #0005}}.help-dialog header{{display:flex;align-items:center;justify-content:space-between}}.help-dialog header button{{border:0;font-size:22px}}[hidden]{{display:none!important}}@media(max-width:800px){{.top-bar-center,.top-bar-right{{display:none}}.top-bar-left{{min-width:0}}.fly-panel{{width:210px}}.metadata{{grid-template-columns:110px 1fr}}.description-grid{{grid-template-columns:1fr}}}}@media print{{body{{overflow:visible;background:#fff}}.top-bar,.icon-rail,.fly-panel,.sub-toolbar,.modal-backdrop{{display:none}}.body-row,.main-area,.page-scroll{{display:block;overflow:visible}}main{{max-width:none;margin:0}}details{{break-inside:avoid}}}}
</style></head><body><div class="app-shell"><header class="top-bar"><div class="top-bar-left"><button class="waffle-btn" type="button" title="Modules"><span class="waffle-grid">{''.join('<i></i>' for _ in range(9))}</span></button><img class="brand-logo" src="data:image/svg+xml;base64,{logo_data}" alt="Ops Platform logo"><span class="brand-name">Ops Platform</span><span class="brand-divider">|</span><span class="module-label">Command Center</span></div><div class="top-bar-center"><input class="global-search" type="search" placeholder="Search incidents, reports, and modules..." disabled></div><div class="top-bar-right"><button class="top-icon-btn" id="help-open" type="button" title="Help" aria-label="Help"><svg viewBox="0 0 20 20"><circle cx="10" cy="10" r="8"/><path d="M7.8 7.4a2.4 2.4 0 1 1 3.1 2.3c-.7.3-.9.8-.9 1.5"/><path d="M10 14.5h.01"/></svg></button><button class="top-icon-btn" type="button" title="Settings" aria-label="Settings"><svg viewBox="0 0 20 20"><circle cx="10" cy="10" r="2.5"/><path d="M10 2.5v2M10 15.5v2M2.5 10h2M15.5 10h2M4.7 4.7l1.4 1.4M13.9 13.9l1.4 1.4M15.3 4.7l-1.4 1.4M6.1 13.9l-1.4 1.4"/></svg></button><button class="top-icon-btn" type="button" title="Event Viewer" aria-label="Event Viewer"><svg viewBox="0 0 20 20"><rect x="3" y="3" width="14" height="14" rx="1.5"/><path d="M6 13l2.5-3 2 2 3.5-5"/></svg></button><span class="avatar">CC</span></div></header><div class="body-row"><aside class="icon-rail"><button class="rail-btn rail-active" type="button" title="Report sections" aria-label="Report sections"><svg viewBox="0 0 20 20"><path d="M4 5h12M4 10h12M4 15h12"/></svg></button></aside><aside class="fly-panel"><div class="fly-panel-header">Report sections</div><nav class="fly-panel-body navigator" aria-label="Report sections"><h2>Sections</h2><div id="nav"></div></nav></aside><div class="main-area"><div class="sub-toolbar"><span class="toolbar-title">CC Preview</span><input id="search" type="search" placeholder="Search this preview..." aria-label="Search preview"><button class="download" type="button" data-download="word">Word</button><button class="download" type="button" data-download="pdf">PDF</button><button class="download" type="button" data-download="excel">Excel</button><button id="expand" type="button">Expand all</button><button id="collapse" type="button">Collapse all</button><button type="button" onclick="window.print()">Print</button></div><div class="page-scroll"><main><section class="hero"><h1>Incident report</h1><div class="subtitle">{h(payload.get("source"), "Tracker")} &middot; {title}</div>{warning}<div class="metadata">{meta_html}</div></section><section id="preview">{''.join(sections)}<p id="empty" hidden>No matching sections found.</p></section></main></div></div></div></div><div class="modal-backdrop" id="help-modal" hidden><section class="help-dialog" role="dialog" aria-modal="true" aria-labelledby="help-title"><header><h2 id="help-title">CC Preview Help</h2><button id="help-close" type="button" aria-label="Close help">&times;</button></header><p>Search and navigate the report sections, expand or collapse content, print the preview, or download Word, PDF, and Excel copies.</p><p>The Excel file contains summary information, description, linked records, and Windchill references. Available record links remain clickable.</p></section></div>
<script>const embedded={{word:{{mime:'application/vnd.openxmlformats-officedocument.wordprocessingml.document',name:'{h(word_filename)}',data:'{word_data}'}},pdf:{{mime:'application/pdf',name:'{h(pdf_filename)}',data:'{pdf_data}'}}}};document.querySelectorAll('[data-download]').forEach(b=>b.onclick=()=>{{const f=embedded[b.dataset.download],raw=atob(f.data),bytes=new Uint8Array(raw.length);for(let i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i);const a=document.createElement('a'),url=URL.createObjectURL(new Blob([bytes],{{type:f.mime}}));a.href=url;a.download=f.name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}});document.querySelectorAll('.cc-preview-note-copy').forEach(b=>b.onclick=async()=>{{const text=b.closest('.cc-preview-note').querySelector('.cc-preview-note-content').textContent;try{{await navigator.clipboard.writeText(text);b.textContent='✓';setTimeout(()=>b.innerHTML='&#128203;',1200)}}catch(_e){{}}}});const sections=[...document.querySelectorAll('[data-section]')],search=document.querySelector('#search'),empty=document.querySelector('#empty'),nav=document.querySelector('#nav');sections.forEach((s,i)=>{{const b=document.createElement('button');b.type='button';b.textContent=s.dataset.title;b.dataset.target=s.id;b.onclick=()=>{{s.open=true;s.scrollIntoView({{behavior:'smooth',block:'start'}});setActive(b)}};nav.appendChild(b);if(i===0)b.classList.add('active')}});const navButtons=[...nav.children];function setActive(active){{navButtons.forEach(b=>b.classList.toggle('active',b===active))}}function filter(){{const q=search.value.trim().toLowerCase();let shown=0;sections.forEach((s,i)=>{{const yes=!q||s.textContent.toLowerCase().includes(q);s.hidden=!yes;navButtons[i].hidden=!yes;if(yes){{shown++;if(q)s.open=true}}}});empty.hidden=shown!==0}}search.addEventListener('input',filter);document.querySelector('#expand').onclick=()=>sections.filter(s=>!s.hidden).forEach(s=>s.open=true);document.querySelector('#collapse').onclick=()=>sections.filter(s=>!s.hidden).forEach(s=>s.open=false);const observer=new IntersectionObserver(entries=>{{const visible=entries.filter(e=>e.isIntersecting).sort((a,b)=>a.boundingClientRect.top-b.boundingClientRect.top)[0];if(visible)setActive(navButtons[sections.indexOf(visible.target)])}},{{rootMargin:'-10% 0px -70% 0px'}});sections.forEach(s=>observer.observe(s));</script></body></html>'''
    clipboard_script = ("function copyWindchillNumber(text){const ta=document.createElement('textarea');"
                        "ta.value=text;ta.style.position='fixed';ta.style.left='-9999px';document.body.appendChild(ta);"
                        "ta.focus();ta.select();try{document.execCommand('copy')}catch(_e){}ta.remove();"
                        "if(window.isSecureContext&&navigator.clipboard)navigator.clipboard.writeText(text).catch(()=>{});};"
                        "document.querySelectorAll('[data-copy-number]').forEach(a=>a.addEventListener('click',()=>copyWindchillNumber(a.dataset.copyNumber||'')));"
                        "document.querySelectorAll('.cc-preview-note-copy')")
    document = document.replace("document.querySelectorAll('.cc-preview-note-copy')", clipboard_script, 1)
    excel_entry = ("},excel:{mime:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',name:'"
                   + h(excel_filename) + "',data:'" + excel_data + "'}")
    document = document.replace("}};document.querySelectorAll('[data-download]')", excel_entry + "};document.querySelectorAll('[data-download]')", 1)
    dynamic_naming = ("const exportStem='" + h(export_stem) + "';"
                      "function downloadName(original){const parts=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata',day:'2-digit',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(new Date()).reduce((result,part)=>(result[part.type]=part.value,result),{});const extension=original.split('.').pop().toLowerCase();return `${exportStem}_${parts.day}${parts.month}${parts.year}_${parts.hour}${parts.minute}IST.${extension}`};")
    document = document.replace("<script>const embedded=", "<script>" + dynamic_naming + "const embedded=", 1)
    document = document.replace("a.download=f.name", "a.download=downloadName(f.name)", 1)
    old_settings_icon = ('<svg viewBox="0 0 20 20"><circle cx="10" cy="10" r="2.5"/>'
                         '<path d="M10 2.5v2M10 15.5v2M2.5 10h2M15.5 10h2M4.7 4.7l1.4 1.4M13.9 13.9l1.4 1.4M15.3 4.7l-1.4 1.4M6.1 13.9l-1.4 1.4"/></svg>')
    settings_icon = ('<svg viewBox="0 0 20 20"><circle cx="10" cy="10" r="2.6"/>'
                     '<path d="M10 2.2v2M10 15.8v2M2.2 10h2M15.8 10h2M4.5 4.5l1.4 1.4M14.1 14.1l1.4 1.4M15.5 4.5l-1.4 1.4M5.9 14.1l-1.4 1.4"/>'
                     '<circle cx="10" cy="10" r="6"/></svg>')
    document = document.replace(old_settings_icon, settings_icon, 1)
    document = document.replace(
        "a{color:#075ea8;font-weight:600}",
        "a{color:#000;font-weight:400;text-decoration:none}",
        1,
    )
    help_script = """<script>(()=>{const modal=document.querySelector('#help-modal'),open=document.querySelector('#help-open'),close=document.querySelector('#help-close');if(!modal||!open||!close)return;open.onclick=()=>{modal.hidden=false;close.focus()};close.onclick=()=>modal.hidden=true;modal.onclick=e=>{if(e.target===modal)modal.hidden=true};document.addEventListener('keydown',e=>{if(e.key==='Escape')modal.hidden=true})})();</script>"""
    document = document.replace("</body></html>", help_script + "</body></html>")
    return BytesIO(document.encode("utf-8"))


def _pdf_fonts():
    try:
        folder = Path("C:/Windows/Fonts")
        pdfmetrics.registerFont(TTFont("Calibri", str(folder / "calibri.ttf")))
        pdfmetrics.registerFont(TTFont("Calibri-Bold", str(folder / "calibrib.ttf")))
        return "Calibri", "Calibri-Bold"
    except Exception:
        return "Helvetica", "Helvetica-Bold"


def _pdf_text(value):
    return escape(_safe(value, "-")).replace("\n", "<br/>")


def _pdf_optional_text(value):
    return escape(_safe(value)).replace("\n", "<br/>")


def build_preview_pdf(payload):
    output = BytesIO(); regular, bold = _pdf_fonts()
    document = SimpleDocTemplate(output, pagesize=letter, leftMargin=40, rightMargin=40, topMargin=40, bottomMargin=45)
    samples = getSampleStyleSheet()
    body = ParagraphStyle("CCBody", parent=samples["BodyText"], fontName=regular, fontSize=REPORT_BODY_PT, leading=14)
    center = ParagraphStyle("CCCenter", parent=body, alignment=TA_CENTER)
    title = ParagraphStyle("CCTitle", parent=center, fontName=bold, fontSize=REPORT_TITLE_PT, leading=18, spaceAfter=14)
    heading = ParagraphStyle("CCHeading", parent=body, fontName=bold, fontSize=REPORT_SECTION_PT, leading=15, spaceBefore=10, spaceAfter=5)
    story = [Paragraph("INCIDENT REPORT", title)]
    records = _records(payload); incident, azure, ptc = _primary_records(records)
    if not incident:
        warning = ParagraphStyle("CCWarning", parent=center, fontName=bold, textColor=colors.HexColor("#9A3412"), spaceAfter=8)
        story.append(Paragraph("No linked incident was found. Create and link an INC before using this report.", warning))
    secondary = _secondary_records(records, (incident, azure, ptc))
    def link(record, include_status=False, paragraph_style=None):
        if not record: return Paragraph("-", body)
        url = escape(_safe(record.get("url"))); value = _pdf_text(record.get("number"))
        linked = f'<link href="{url}" color="#000000">{value}</link>' if url else value
        archive_url = escape(_safe(record.get("archive_url")))
        if archive_url:
            linked += f' <link href="{archive_url}" color="#000000">[archive]</link>'
        status = _safe(record.get("status")) if include_status else ""
        if status:
            _, foreground = status_colors(status)
            linked += f' - <font color="#{foreground}"><b>{_pdf_text(status.upper())}</b></font>'
        return Paragraph(linked, paragraph_style or body)
    metadata = [
        [Paragraph("<b>INCIDENT</b>", body), link(incident, True), Paragraph("<b>CREATED BY</b>", body), Paragraph(_pdf_text(_report_value(payload,"created_by","Created By")), body)],
        [Paragraph("<b>AZURE BUG</b>", body), link(azure, True), Paragraph("<b>CREATED DATE</b>", body), Paragraph(_pdf_text(_ops_date(_report_value(payload,"created_date","Created Date"))), body)],
        [Paragraph("<b>PTC CASE</b>", body), link(ptc, True), Paragraph("<b>ASSIGNED TO</b>", body), Paragraph(_pdf_text(_report_value(payload,"assigned_to","Assigned To")), body)],
        [Paragraph("<b>PRIORITY</b>", body), Paragraph(_pdf_text(_report_value(payload,"priority","Priority")), body), Paragraph("<b>RESOLVED DATE</b>", body), Paragraph(_pdf_optional_text(_resolved_date(payload, incident)), body)],
    ]
    table = Table(metadata, colWidths=[82,145,100,145]); table.setStyle(TableStyle([("GRID",(0,0),(-1,-1),.6,colors.HexColor("#D9D9D9")),("BACKGROUND",(0,0),(0,-1),colors.HexColor("#D9D9D9")),("BACKGROUND",(2,0),(2,-1),colors.HexColor("#D9D9D9")),("VALIGN",(0,0),(-1,-1),"MIDDLE"),("PADDING",(0,0),(-1,-1),6)])); story += [table, Spacer(1,12)]
    description = Table([[Paragraph("<b>SHORT DESCRIPTION</b>",center),Paragraph("<b>DESCRIPTION</b>",center)],[Paragraph(_pdf_text(_report_value(payload,"short_description") or payload.get("title")),body),Paragraph(_pdf_text(_description(payload)),body)]], colWidths=[236,236])
    description.setStyle(TableStyle([("GRID",(0,0),(-1,-1),.6,colors.HexColor("#D9D9D9")),("BACKGROUND",(0,0),(-1,0),colors.HexColor("#D9D9D9")),("VALIGN",(0,0),(-1,-1),"TOP"),("PADDING",(0,0),(-1,-1),6)])); story.append(description)
    for rca_report in _closed_rca_reports(payload):
        story += [Spacer(1,12), Paragraph(_pdf_text(_rca_heading(rca_report)), heading)]
        rca_rows = [("PROBLEM STATEMENT", rca_report.get("problem")), ("ROOT CAUSE", rca_report.get("analysis")), ("RESOLUTION", rca_report.get("resolution"))]
        rca = Table([[Paragraph(f"<b>{label}</b>", center), Paragraph(_pdf_text(value), body)] for label, value in rca_rows], colWidths=[118,354])
        rca.setStyle(TableStyle([("GRID",(0,0),(-1,-1),.5,colors.HexColor("#D9D9D9")),("BACKGROUND",(0,0),(0,-1),colors.HexColor("#F1F5F9")),("ALIGN",(0,0),(0,-1),"CENTER"),("VALIGN",(0,0),(0,-1),"MIDDLE"),("VALIGN",(1,0),(1,-1),"TOP"),("PADDING",(0,0),(-1,-1),6)]))
        story.append(rca)
    if secondary:
        story.append(Paragraph("LINKED RECORDS", heading)); rows = [[Paragraph(f"<b>{label}</b>",center) for label in ("TYPE","RECORD","DESCRIPTION","ENV","STATUS")]]
        for record in secondary:
            environment = _safe(record.get("environment"), "-")
            _, environment_foreground = _environment_colors(environment)
            _, foreground = status_colors(record.get("status")); rows.append([Paragraph(_pdf_text(_record_type_label(record)),center),link(record, paragraph_style=center),Paragraph(_pdf_text(record.get("subject")),body),Paragraph(f'<font color="#{environment_foreground}"><b>{_pdf_text(environment)}</b></font>',center),Paragraph(f'<font color="#{foreground}"><b>{_pdf_text(record.get("status"))}</b></font>',center)])
        linked = Table(rows, colWidths=[66,78,184,74,70], repeatRows=1); styles = [("GRID",(0,0),(-1,-1),.5,colors.HexColor("#D9D9D9")),("BACKGROUND",(0,0),(-1,0),colors.HexColor("#D9D9D9")),("VALIGN",(0,0),(-1,-1),"MIDDLE"),("PADDING",(0,0),(-1,-1),5)]
        for index, record in enumerate(secondary,1):
            styles.append(("BACKGROUND",(3,index),(3,index),colors.HexColor("#"+_environment_colors(record.get("environment"))[0])))
            styles.append(("BACKGROUND",(4,index),(4,index),colors.HexColor("#"+status_colors(record.get("status"))[0])))
        linked.setStyle(TableStyle(styles)); story.append(linked)
    for block in payload.get("blocks") or []:
        if block.get("kind") in {"links","warning"} or _safe(block.get("heading")).casefold() in {"description", "problem statement", "root cause", "resolution"}: continue
        if block.get("kind") == "windchill_references":
            story.append(Paragraph(_pdf_text(block.get("heading")).upper(), heading))
            rows = [[Paragraph(f"<b>{label}</b>", center) for label in ("DCN NUMBER", "ENV", "PART NUMBER", "ENV")]]
            for item in block.get("items") or []:
                values = []
                for prefix in ("dcn", "part"):
                    environment = _safe(item.get(f"{prefix}_environment"), "-")
                    _, foreground = _environment_colors(environment)
                    url = escape(_safe(item.get(f"{prefix}_url"))); number = _pdf_text(item.get(f"{prefix}_number"))
                    values.extend([Paragraph(f'<link href="{url}" color="#000000">{number}</link>' if url else number, center), Paragraph(f'<font color="#{foreground}"><b>{_pdf_text(environment)}</b></font>', center)])
                rows.append(values)
            reference_table = Table(rows, colWidths=[142,94,142,94], repeatRows=1)
            styles = [("GRID",(0,0),(-1,-1),.5,colors.HexColor("#D9D9D9")),("BACKGROUND",(0,0),(-1,0),colors.HexColor("#D9D9D9")),("VALIGN",(0,0),(-1,-1),"MIDDLE"),("PADDING",(0,0),(-1,-1),5)]
            for index, item in enumerate(block.get("items") or [], 1):
                styles.append(("BACKGROUND",(1,index),(1,index),colors.HexColor("#" + _environment_colors(item.get("dcn_environment"))[0])))
                styles.append(("BACKGROUND",(3,index),(3,index),colors.HexColor("#" + _environment_colors(item.get("part_environment"))[0])))
            reference_table.setStyle(TableStyle(styles)); story.append(reference_table); continue
        story.append(Paragraph(_pdf_text(block.get("heading")).upper(),heading))
        if block.get("kind") == "cards":
            for item in block.get("items") or []:
                tags = " | ".join(map(str, item.get("tags") or []))
                state = item.get("state") or "neutral"
                accent = {"sent":"#16A34A","received-action":"#DC2626","received-information":"#F59E0B","work-note":"#EAB308","comment":"#8B5CF6"}.get(state,"#64748B")
                fill = {"sent":"#F0FDF4","received-action":"#FEF2F2","received-information":"#FFFBEB","work-note":"#FEFCE8","comment":"#F5F3FF"}.get(state,"#F8FAFC")
                timestamp_style = ParagraphStyle("CCTimestamp", parent=body, alignment=2)
                card = Table([
                    [Paragraph(f'<b>{_pdf_text(item.get("author") or "Unknown")}</b>', body),
                     Paragraph(f'<font color="{accent}"><b>{_pdf_text(tags)}</b></font>', body),
                     Paragraph(_pdf_text(item.get("timestamp")), timestamp_style)],
                    [Paragraph(_pdf_text(item.get("text")), body), "", ""],
                ], colWidths=[150,202,120])
                card.setStyle(TableStyle([("SPAN",(0,1),(-1,1)),("BACKGROUND",(0,0),(-1,-1),colors.HexColor(fill)),("LINEBEFORE",(0,0),(0,-1),4,colors.HexColor(accent)),("BOX",(0,0),(-1,-1),.5,colors.HexColor("#D9D9D9")),("VALIGN",(0,0),(-1,-1),"TOP"),("PADDING",(0,0),(-1,-1),8)]))
                story += [card, Spacer(1,5)]
        else:
            story.append(Paragraph(_pdf_text(block.get("text") or " "),body))
    document.build(story); output.seek(0); return output
