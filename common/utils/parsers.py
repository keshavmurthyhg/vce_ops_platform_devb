import re


def extract_azure_id(text):
    """
    Extract Azure work item ID ONLY from valid Azure DevOps URLs.

    Example:
    https://dev.azure.com/VolvoGroup-DVP/VCEWindchillPLM/_workitems/edit/123456
    """

    if not text:
        return ""

    text = str(text)

    match = re.search(
        r"dev\.azure\.com/VolvoGroup-DVP/VCEWindchillPLM/_workitems/edit/(\d{6})",
        text,
        re.IGNORECASE
    )

    if match:
        return match.group(1)

    return ""


import pandas as pd


# =========================================
# FORMAT DATE COLUMNS
# =========================================

def format_date_columns(df, columns):

    """
    Convert columns into proper datetime.
    Auto detect formats safely.
    """

    for col in columns:

        if col not in df.columns:
            continue

        df[col] = pd.to_datetime(
            df[col],
            errors="coerce"
        )

    return df


# =========================================
# CLEAN EMPTY VALUES
# =========================================

def clean_empty_values(df):

    """
    Replace NaN / NaT safely.
    """

    return df.fillna("")


# =========================================
# NORMALIZE COLUMN NAMES
# =========================================

def normalize_columns(df):

    df.columns = (
        df.columns
        .str.strip()
        .str.lower()
    )

    return df


# =========================================
# COMMON SEARCH DATA PREP
# =========================================

def prepare_search_dataframe(df):

    """
    Common dataframe cleanup
    for Search module.
    """

    df = normalize_columns(df)

    df = format_date_columns(

        df,

        [
            "created_date",
            "resolved_date",
            "created",
            "resolved"
        ]
    )

    df = clean_empty_values(df)

    return df

# =========================================
# FORMAT FOR UI DISPLAY
# =========================================

def format_display_date(val):

    """
    UI-safe formatter
    """

    if pd.isna(val):
        return ""

    try:
        return val.strftime("%d-%b-%Y")
    except:
        return ""


# =========================================
# NORMALIZE PRIORITY
# =========================================

def normalize_priority(val):

    """
    Convert:
    Severity 2 - Business Moderately Impacted

    TO:
    Severity 2
    """

    if pd.isna(val):
        return ""

    val = str(val).strip()

    if val.lower().startswith("severity"):

        return val.split("-")[0].strip()

    return val

# =========================================
# SOURCE SAFE DATE PARSER
# =========================================

def parse_mixed_date(val):

    """
    Parse Azure / Snow / PTC dates safely.
    """

    if pd.isna(val):
        return pd.NaT

    val = str(val).strip()

    try:

        # ---------------------------------
        # AZURE
        # 5/12/2026 5:55:44 PM
        # ---------------------------------
        if "/" in val and (
            "AM" in val.upper()
            or
            "PM" in val.upper()
        ):

            return pd.to_datetime(
                val,
                format="%m/%d/%Y %I:%M:%S %p",
                errors="coerce"
            )

        # ---------------------------------
        # SNOW
        # 2026-05-14 14:14:17
        # ---------------------------------
        elif "-" in val and ":" in val and "T" not in val:

            # PTC timestamps can omit seconds and append a display timezone
            # such as CET/CEST. Normalize that suffix before parsing.
            normalized = val
            for suffix in (" CEST", " CET", " UTC"):
                if normalized.upper().endswith(suffix):
                    normalized = normalized[:-len(suffix)].strip()
                    break

            for date_format in (
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M",
                "%d-%b-%Y %H:%M:%S",
                "%d-%b-%Y %H:%M",
            ):
                parsed = pd.to_datetime(
                    normalized,
                    format=date_format,
                    errors="coerce"
                )
                if not pd.isna(parsed):
                    return parsed
            return pd.NaT

        # ---------------------------------
        # AZURE DEVOPS API (ISO 8601)
        # 2026-07-10T12:34:56.789Z
        # ---------------------------------
        elif "-" in val and "T" in val:

            return pd.to_datetime(val, errors="coerce")

        # ---------------------------------
        # PTC
        # 08-May-26
        # ---------------------------------
        elif "-" in val and len(val.split("-")[-1]) == 2:

            return pd.to_datetime(
                val,
                format="%d-%b-%y",
                errors="coerce"
            )

        # ---------------------------------
        # FALLBACK
        # ---------------------------------
        return pd.to_datetime(
            val,
            errors="coerce"
        )

    except:
        return pd.NaT


# =========================================
# REMOVE EMAIL ADDRESS
# =========================================

def clean_person_name(val):

    if pd.isna(val):
        return ""

    val = str(val).strip()

    val = re.sub(r"<[^>]*@[^>]*>", "", val)
    val = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "", val)
    # Azure names are displayed as the pure person name. Parenthetical and
    # bracketed qualifiers contain supplier/consultant/contact metadata.
    val = re.sub(r"\s*[\[(][^\])]*[\])]\s*", " ", val)
    val = re.sub(r"\s*[/|]\s*(?:consultant|supplier|vendor)\b.*$", "", val, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", val).strip(" ,;")


# =========================================
# FORMAT TRACKER DATE
# =========================================

def _parse_tracker_datetime(val):

    dt = parse_mixed_date(val)

    # Windchill can append a timezone label that is for display only.
    if pd.isna(dt) and isinstance(val, str):
        normalized = val.strip()
        for suffix in (" CEST", " CET", " UTC"):
            if normalized.upper().endswith(suffix):
                dt = parse_mixed_date(normalized[:-len(suffix)].strip())
                break

    return None if pd.isna(dt) else dt


def format_tracker_date(val):
    """Format a genuine date-only tracker field as DD-MMM-YYYY."""
    dt = _parse_tracker_datetime(val)
    return "" if dt is None else dt.strftime("%d-%b-%Y")


def format_tracker_datetime(val):
    """Format a tracker timestamp as DD-MMM-YYYY HH:MM CET."""
    dt = _parse_tracker_datetime(val)
    return "" if dt is None else dt.strftime("%d-%b-%Y %H:%M CET")
