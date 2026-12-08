import re


# ---------------- AUTOMATION LANDING URLS ---------------- #
# These open authenticated application pages for Selenium automation. They
# are deliberately separate from the clickable record-link templates below.
AZURE_AUTOMATION_URL = "https://dev.azure.com/VolvoGroup-DVP/"
JIRA_ARCHIVE_QUERY_URL = (
    "https://dev.azure.com/VolvoGroup-DVP/ARCHIVE_VCEWindchillPLM/"
    "_queries/query/3d55d3c6-04a9-4943-873e-95a8d65238d9/"
)
SNOW_AUTOMATION_URL = "https://volvoitsm.service-now.com/now/sow/home"
PTC_AUTOMATION_URL = "https://www.ptc.com/en/support/cstracker/casetracker#"
WINDCHILL_AUTOMATION_URL = "https://vcewindchill.got.volvo.net/Windchill"


# ---------------- CLICKABLE LINK URLS ---------------- #
# These templates produce direct links for UI, PDF and Word output records.
SNOW_INCIDENT_URL = (
    "https://volvoitsm.service-now.com/"
    "nav_to.do?uri=incident.do?sysparm_query=number={value}"
)
SNOW_ARCHIVE_INCIDENT_URL = (
    "https://volvoitsm.service-now.com/now/nav/ui/classic/params/target/"
    "ar_incident.do%3Fsysparm_query%3Dnumber%3D{value}"
)
AZURE_BUG_URL = (
    "https://dev.azure.com/VolvoGroup-DVP/"
    "VCEWindchillPLM/_workitems/edit/{value}"
)
AZURE_VPA_URL = "https://dev.azure.com/VolvoGroup-DVP/VPA/_workitems/edit/{value}"
JIRA_ARCHIVE_URL = (
    "https://dev.azure.com/VolvoGroup-DVP/"
    "ARCHIVE_VCEWindchillPLM/_workitems/edit/{value}"
)
PTC_CASE_URL = "https://support.ptc.com/appserver/cs/view/case.jsp?n={value}"
PTC_ARTICLE_URL = "https://www.ptc.com/en/support/article/{value}"
WINDCHILL_PROD_URL = "https://vcewindchill.got.volvo.net/Windchill"


# ── Shared PTC case parser ────────────────────────────────────────────────────
def parse_ptc_cases(raw):
    """
    Parse a PTC case field into a list of (display, numeric_id) tuples.

    Handles:
      - single:             "17979095"
      - comma-separated:    "17979095, 17993513, 18004286"
      - alpha-prefixed:     "C1234567"  →  display="C1234567", id="1234567"
      - mixed:              "C1234567, 18007960"

    Returns [] when value is empty / nan / "-".
    """
    if not raw:
        return []
    raw = str(raw).strip()
    if raw.lower() in ("nan", "none", "nat", "-", ""):
        return []
    result = []
    for part in [p.strip() for p in raw.split(",") if p.strip()]:
        digits = re.sub(r"[^0-9]", "", part)
        if digits:
            result.append((part, digits))   # (original display, numeric id)
    return result


def extract_azure_id(text):
    if not text:
        return None

    match = re.search(r'/edit/(\d+)', text)
    if match:
        return match.group(1)

    match = re.search(r'\b\d{6,}\b', text)
    return match.group(0) if match else None


def get_url(field, value):
    """
    Return a URL for a known field type and value.

    field values:
        "incident"         → ServiceNow incident URL
        "azure bug"        → Azure DevOps VCEWindchillPLM work item URL
        "ptc case"         → PTC case support URL
        "azure_vpa"        → Azure DevOps VPA user story URL  (NEW)
        "ptc_article"      → PTC article URL                  (NEW)
    """
    if not value or value == "-":
        return None

    value = str(value).strip()
    field = field.lower()

    if field == "incident":
        return SNOW_INCIDENT_URL.format(value=value)

    elif field == "azure bug":
        return AZURE_BUG_URL.format(value=value)

    elif field == "ptc case":
        return PTC_CASE_URL.format(value=value)

    # ── NEW: VPA Azure user story (from references_service) ──────────────────
    elif field == "azure_vpa":
        return AZURE_VPA_URL.format(value=value)

    elif field in {"jira", "jira archive"}:
        return JIRA_ARCHIVE_URL.format(value=value)

    # ── NEW: PTC article (from references_service) ───────────────────────────
    elif field == "ptc_article":
        return PTC_ARTICLE_URL.format(value=value)

    return None


def get_archive_incident_url(value):
    """Return the explicit ServiceNow archive-table retry URL."""
    if not value or str(value).strip() == "-":
        return None
    return SNOW_ARCHIVE_INCIDENT_URL.format(value=str(value).strip())


# ---------------- PDF LINKS ---------------- #
def make_pdf_link(value, url, styles):
    """
    Render a clickable PDF link — black text, no underline.
    Matches the document-wide hyperlink style preference.
    """
    from reportlab.platypus import Paragraph

    if not value or not url:
        return Paragraph("-", styles["Normal"])

    archive = get_archive_incident_url(value) if str(value).upper().startswith("INC") else None
    retry = (
        f' <link href="{archive}" color="#000000">[archive]</link>'
        if archive else ""
    )
    return Paragraph(
        f'<link href="{url}" color="#000000">{value}</link>{retry}',
        styles["Normal"]
    )


# ---------------- WORD LINKS ---------------- #
def apply_word_url(paragraph, value, url):
    """
    Creates clickable hyperlinks in Word
    WITHOUT blue color
    WITHOUT underline
    """

    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    value = str(value or "-").strip()

    if value in ["-", "", "nan", "None", "NaT"]:
        paragraph.add_run("-")
        return

    # No valid URL → plain text
    if not url:
        paragraph.add_run(value)
        return

    part = paragraph.part

    r_id = part.relate_to(
        url,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True
    )

    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), r_id)

    new_run = OxmlElement("w:r")
    rPr = OxmlElement("w:rPr")

    # -----------------------------
    # BLACK FONT
    # -----------------------------
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "000000")
    rPr.append(color)

    # -----------------------------
    # REMOVE UNDERLINE
    # -----------------------------
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "none")
    rPr.append(underline)

    new_run.append(rPr)

    text_elem = OxmlElement("w:t")
    text_elem.text = value
    new_run.append(text_elem)

    hyperlink.append(new_run)
    paragraph._p.append(hyperlink)


def apply_word_link(paragraph, key, value):
    """Create a Word hyperlink for a supported shared record type."""
    value = str(value or "-").strip()
    apply_word_url(paragraph, value, get_url(key.lower(), value))
    if key.lower() == "incident" and value not in {"-", ""}:
        paragraph.add_run(" ")
        apply_word_url(
            paragraph,
            "[archive]",
            get_archive_incident_url(value),
        )


# ---------------- UI LINKS ---------------- #
def make_ui_link(type_, value):
    url = get_url(type_, value)

    if not value:
        return "-"

    if not url:
        return str(value)

    primary = f'<a href="{url}" target="_blank">{value}</a>'
    if str(type_).strip().lower() == "incident":
        archive = get_archive_incident_url(value)
        return (
            f'{primary} <a href="{archive}" target="_blank" '
            'class="snow-archive-retry" title="Try archived incident" '
            'aria-label="Try archived incident">&#8635;</a>'
        )
    return primary
