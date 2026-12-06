"""
rca_diagram/module/renderers/word_renderer.py
================================================
Word export for the RCA Diagram Builder. Header/description/references table
layout is intentionally duplicated from report/module/renderers/word_renderer.py
rather than imported — that module doesn't factor them into standalone
functions (unlike its PDF sibling), and this mirrors the existing precedent
of report's own Word vs PDF renderers not sharing that code with each other
either. Footer and image-embedding ARE reused as-is (already generic/shared).
"""

from io import BytesIO

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from report.module.layout.footer import apply_word_footer
from common.utils.links import apply_word_link, parse_ptc_cases
from common.utils.formatters import format_date, set_cell_bg, safe_text
from common.utils.text_cleaner import clean_text, format_description

_PTC_CASE_URL = "https://support.ptc.com/appserver/cs/view/case.jsp?n={}"


def _set_cell_padding(cell, top=120, start=120, bottom=120, end=120):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for margin_name, margin_value in [
        ("top", top), ("start", start), ("bottom", bottom), ("end", end),
    ]:
        node = OxmlElement(f"w:{margin_name}")
        node.set(qn("w:w"), str(margin_value))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def _apply_table_padding(table):
    for row in table.rows:
        for cell in row.cells:
            _set_cell_padding(cell)


def _clean_azure_bug(value):
    if value is None:
        return "-"
    value = str(value).strip()
    return "-" if value.lower() in ("nan", "none", "nat", "") else value


def _build_header_table(doc, data):
    table = doc.add_table(rows=4, cols=4)
    table.style = "Table Grid"
    table.autofit = False
    table.allow_autofit = False

    column_widths = [Inches(1.0), Inches(2.0), Inches(1.5), Inches(2.0)]
    for row in table.rows:
        for i, width in enumerate(column_widths):
            row.cells[i].width = width

    def fill(r, c, key, val):
        header_cell = table.rows[r].cells[c]
        value_cell = table.rows[r].cells[c + 1]

        p = header_cell.paragraphs[0]
        run = p.add_run(key.upper())
        run.bold = True
        set_cell_bg(header_cell)

        cleaned_val = safe_text(val)
        if str(cleaned_val).lower() in ("nan", "nat", "none", ""):
            cleaned_val = "-"

        apply_word_link(value_cell.paragraphs[0], key, cleaned_val)

    fill(0, 0, "Incident", data.get("number"))
    fill(0, 2, "Created By", data.get("created_by"))
    fill(1, 0, "Azure Bug", _clean_azure_bug(data.get("azure_bug")))
    fill(1, 2, "Created Date", format_date(data.get("created_date")))
    fill(2, 0, "PTC Case", data.get("ptc_case"))

    ptc_cell = table.rows[2].cells[1]
    ptc_para = ptc_cell.paragraphs[0]
    ptc_para.clear()
    ptc_cases = parse_ptc_cases(data.get("ptc_case"))
    if not ptc_cases:
        ptc_para.add_run("-")
    else:
        for i, (display, num_id) in enumerate(ptc_cases):
            if i > 0:
                sep = ptc_para.add_run(", ")
                sep.font.size = Pt(10)
            try:
                url = _PTC_CASE_URL.format(num_id)
                r_id = ptc_cell.part.relate_to(
                    url,
                    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
                    is_external=True,
                )
                hl = OxmlElement("w:hyperlink"); hl.set(qn("r:id"), r_id)
                wr = OxmlElement("w:r")
                rPr = OxmlElement("w:rPr")
                col = OxmlElement("w:color"); col.set(qn("w:val"), "000000")
                u_el = OxmlElement("w:u"); u_el.set(qn("w:val"), "none")
                sz = OxmlElement("w:sz"); sz.set(qn("w:val"), "20")
                szCs = OxmlElement("w:szCs"); szCs.set(qn("w:val"), "20")
                rPr.extend([col, u_el, sz, szCs])
                wr.append(rPr)
                t_el = OxmlElement("w:t"); t_el.text = display
                wr.append(t_el); hl.append(wr); ptc_para._p.append(hl)
            except Exception:
                run = ptc_para.add_run(display); run.font.size = Pt(10)

    fill(2, 2, "Assigned To", data.get("assigned_to"))
    fill(3, 0, "Priority", data.get("priority"))
    fill(3, 2, "Resolved Date", format_date(data.get("resolved_date")))

    _apply_table_padding(table)


def _build_description_table(doc, data):
    t2 = doc.add_table(rows=2, cols=2)
    t2.style = "Table Grid"
    t2.autofit = False
    t2.allow_autofit = False

    desc_widths = [Inches(3.0), Inches(3.5)]
    for row in t2.rows:
        for i, width in enumerate(desc_widths):
            row.cells[i].width = width

    for i, text in enumerate(["SHORT DESCRIPTION", "DESCRIPTION"]):
        cell = t2.rows[0].cells[i]
        p = cell.paragraphs[0]
        p.clear()
        run = p.add_run(text)
        run.bold = True
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_cell_bg(cell)

    t2.rows[1].cells[0].text = clean_text(safe_text(data.get("short_description")))
    t2.rows[1].cells[1].text = clean_text(format_description(safe_text(data.get("description"))))

    _apply_table_padding(t2)


def _build_references_table(doc, refs):
    doc.add_page_break()
    ref_heading = doc.add_heading("REFERENCES", level=1)
    ref_heading.alignment = WD_ALIGN_PARAGRAPH.LEFT
    doc.add_paragraph("")

    COL_WIDTHS = [Inches(2.3), Inches(1.0), Inches(3.2)]
    ref_table = doc.add_table(rows=1, cols=3)
    ref_table.style = "Table Grid"
    ref_table.autofit = False
    ref_table.allow_autofit = False

    def _set_cell_valign(cell, align="center"):
        tc = cell._tc
        tcPr = tc.get_or_add_tcPr()
        vAlign = OxmlElement("w:vAlign")
        vAlign.set(qn("w:val"), align)
        tcPr.append(vAlign)

    hdr_cells = ref_table.rows[0].cells
    for i, hdr_text in enumerate(["REFERENCE", "ENVIRONMENT", "LINK & CONTEXT"]):
        cell = hdr_cells[i]
        cell.width = COL_WIDTHS[i]
        set_cell_bg(cell)
        _set_cell_valign(cell, "center")
        p = cell.paragraphs[0]
        p.clear()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(hdr_text)
        run.bold = True
        run.font.size = Pt(10)

    for ref in refs:
        row_cells = ref_table.add_row().cells
        for i, cell in enumerate(row_cells):
            cell.width = COL_WIDTHS[i]

        p0 = row_cells[0].paragraphs[0]; p0.clear()
        p0.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_cell_valign(row_cells[0], "center")
        run0 = p0.add_run(ref.get("label", ""))
        run0.bold = True
        run0.font.size = Pt(10)

        p1 = row_cells[1].paragraphs[0]; p1.clear()
        p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_cell_valign(row_cells[1], "center")
        run1 = p1.add_run(ref.get("environment") or "-")
        run1.font.size = Pt(10)

        _set_cell_valign(row_cells[2], "center")
        p2 = row_cells[2].paragraphs[0]; p2.clear()
        p2.alignment = WD_ALIGN_PARAGRAPH.LEFT
        url = ref.get("url", "")
        ctx = ref.get("context", "")
        if url:
            try:
                r_id = row_cells[2].part.relate_to(
                    url,
                    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
                    is_external=True,
                )
                hl = OxmlElement("w:hyperlink"); hl.set(qn("r:id"), r_id)
                wr = OxmlElement("w:r")
                rPr = OxmlElement("w:rPr")
                col_el = OxmlElement("w:color"); col_el.set(qn("w:val"), "000000")
                u_el2 = OxmlElement("w:u"); u_el2.set(qn("w:val"), "none")
                rPr.append(col_el); rPr.append(u_el2)
                sz_el = OxmlElement("w:sz"); sz_el.set(qn("w:val"), "20")
                sz_cs = OxmlElement("w:szCs"); sz_cs.set(qn("w:val"), "20")
                rPr.append(sz_el); rPr.append(sz_cs)
                wr.append(rPr)
                t_el = OxmlElement("w:t"); t_el.text = url
                wr.append(t_el); hl.append(wr); p2._p.append(hl)
            except Exception:
                run = p2.add_run(url); run.font.size = Pt(10)
        if ctx:
            p_ctx = row_cells[2].add_paragraph()
            p_ctx.alignment = WD_ALIGN_PARAGRAPH.LEFT
            run_ctx = p_ctx.add_run(ctx)
            run_ctx.font.size = Pt(9)
            run_ctx.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)

    _apply_table_padding(ref_table)


def _add_diagram_section(doc, title, image_path):
    heading = doc.add_heading(title, level=1)
    heading.alignment = WD_ALIGN_PARAGRAPH.LEFT
    if image_path:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run()
        run.add_picture(image_path, width=Inches(6.5))
    else:
        doc.add_paragraph("No diagram was built for this section.")
    doc.add_paragraph("")


def generate_rca_diagram_word(data, five_why_image_path, fishbone_image_path):
    doc = Document()

    section = doc.sections[0]
    section.top_margin = Inches(0.6)
    section.bottom_margin = Inches(0.6)
    section.left_margin = Inches(1.0)
    section.right_margin = Inches(1.0)

    title = doc.add_heading("RCA DIAGRAM REPORT", 0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    _build_header_table(doc, data)
    doc.add_paragraph("")
    _build_description_table(doc, data)
    doc.add_paragraph("")

    _add_diagram_section(doc, "5-WHY ANALYSIS", five_why_image_path)
    _add_diagram_section(doc, "FISHBONE (ISHIKAWA) ANALYSIS", fishbone_image_path)

    refs = data.get("references") or []
    if refs:
        _build_references_table(doc, refs)

    apply_word_footer(doc, data)

    buffer = BytesIO()
    doc.save(buffer)
    buffer.seek(0)
    return buffer.getvalue()
