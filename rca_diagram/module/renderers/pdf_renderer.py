"""
rca_diagram/module/renderers/pdf_renderer.py
================================================
PDF export for the RCA Diagram Builder. Header and description tables are
imported directly from report/module/layout/ — that module's PDF renderer
already factors them into standalone functions (unlike its Word sibling),
so this reuses them as-is instead of duplicating. The references table is
duplicated, matching report's own pdf_renderer.py/word_renderer.py not
sharing that block with each other either.
"""

from io import BytesIO

from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image, PageBreak, Table, TableStyle
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.styles import ParagraphStyle

from report.module.layout.header import build_pdf_header
from report.module.layout.description import build_pdf_description
from report.module.layout.styles import get_pdf_styles
from report.module.layout.footer import pdf_footer

from common.utils.links import get_url, make_pdf_link
from common.utils.formatters import format_date, safe_table


def _add_diagram_section(elements, styles, title, image_path):
    elements.append(Paragraph(f"<b>{title}</b>", styles["Heading1"]))
    elements.append(Spacer(1, 8))
    if image_path:
        try:
            from PIL import Image as PILImage
            with PILImage.open(image_path) as im:
                iw, ih = im.size
            max_w, max_h = 500, 380
            ratio = min(max_w / iw, max_h / ih, 1)
            elements.append(Image(image_path, width=iw * ratio, height=ih * ratio))
        except Exception:
            elements.append(Paragraph("Diagram image could not be embedded.", styles["Normal"]))
    else:
        elements.append(Paragraph("No diagram was built for this section.", styles["Normal"]))
    elements.append(Spacer(1, 16))


def _build_references_table(elements, styles, refs):
    elements.append(PageBreak())
    elements.append(Paragraph("<b>REFERENCES</b>", styles["Heading1"]))
    elements.append(Spacer(1, 6))

    hdr_center = ParagraphStyle("hdr_center", parent=styles["Normal"], alignment=TA_CENTER, fontName="Helvetica-Bold")
    hdr_left = ParagraphStyle("hdr_left", parent=styles["Normal"], alignment=TA_LEFT, fontName="Helvetica-Bold")
    dat_center = ParagraphStyle("dat_center", parent=styles["Normal"], alignment=TA_CENTER, fontName="Helvetica")
    dat_left = ParagraphStyle("dat_left", parent=styles["Normal"], alignment=TA_LEFT, fontName="Helvetica")

    table_data = [[
        Paragraph("REFERENCE", hdr_center),
        Paragraph("ENVIRONMENT", hdr_center),
        Paragraph("LINK &amp; CONTEXT", hdr_left),
    ]]
    for r in refs:
        env = r.get("environment") or "-"
        url = r.get("url", "")
        ctx = r.get("context", "")
        label = r.get("label", "")
        link_markup = f'<link href="{url}" color="#000000">{url}</link>'
        ctx_markup = f"<br/><font size='8' color='#64748b'>{ctx}</font>" if ctx else ""
        table_data.append([
            Paragraph(f"<b>{label}</b>", dat_center),
            Paragraph(env, dat_center),
            Paragraph(link_markup + ctx_markup, dat_left),
        ])

    ref_table = Table(table_data, colWidths=[160, 92, 280])
    ref_table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 1, colors.black),
        ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    elements.append(ref_table)


def generate_rca_diagram_pdf(data, five_why_image_path, fishbone_image_path):
    styles, center_style, bullet_style = get_pdf_styles()

    buffer = BytesIO()
    elements = []

    doc = SimpleDocTemplate(
        buffer, pagesize=letter,
        leftMargin=40, rightMargin=40, topMargin=40, bottomMargin=50,
    )

    elements.append(Paragraph("<b>RCA DIAGRAM REPORT</b>", styles["Title"]))
    elements.append(Spacer(1, 10))

    try:
        header = build_pdf_header(
            data,
            lambda field, value: make_pdf_link(
                safe_table("-" if str(value).lower() in ("nan", "none", "nat") else value),
                get_url(field, value),
                styles,
            ),
            format_date,
        )
        elements.append(header)
    except Exception as e:
        elements.append(Paragraph("Header could not be rendered", styles["Normal"]))
        print("Header error:", e)

    elements.append(Spacer(1, 15))

    try:
        elements.append(build_pdf_description(data, center_style, styles))
    except Exception as e:
        elements.append(Paragraph("Description error", styles["Normal"]))
        print("Description error:", e)

    elements.append(Spacer(1, 20))

    _add_diagram_section(elements, styles, "5-WHY ANALYSIS", five_why_image_path)
    _add_diagram_section(elements, styles, "FISHBONE (ISHIKAWA) ANALYSIS", fishbone_image_path)

    refs = data.get("references") or []
    if refs:
        _build_references_table(elements, styles, refs)

    footer = pdf_footer(data)
    doc.build(elements, onFirstPage=footer, onLaterPages=footer)

    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes
