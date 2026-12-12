import re

import pandas as pd


TEXT_FIELD_MAP = {
    "short_description": "Description",
    "description": "Full Description",
    "resolution_notes": "Resolution Notes",
}

# Identifier fields are intentionally independent of the ``Search In`` text
# checkboxes.  A ticket/case number entered in the Search module query box should
# find both the source record itself (``Number``) and an incident that links
# to that external PTC or Azure record.
GLOBAL_IDENTIFIER_COLUMNS = (
    "Number",
    "Vendor Ticket",
    "Azure Bug",
    "Azure Feature",
    "Azure User Story",
    "PTC Articles",
    "Incidents",
    "Azure Archive ID",
)

# The archived JIRA export is a one-time catalogue rather than a live tracker.
# Make all of its useful metadata discoverable from the single keyword box,
# regardless of which optional Search In text fields are selected.
JIRA_KEYWORD_COLUMNS = (
    "Number",
    "Azure Archive ID",
    "Description",
    "Full Description",
    "Assigned To",
    "Status",
    "Priority",
)


def apply_search(df, keyword, search_in=None):
    """
    Search the selected text fields and the global identifier fields.

    search_in: list of text-field keys to search in.
               Possible values: 'short_description', 'description', 'resolution_notes'
               Maps to DataFrame column 'Description' (short_description),
               'Full Description' (description), 'Resolution Notes' (resolution_notes).
               If None or empty, defaults to searching only 'Description' (short_description).

    Ticket identifiers are always searched in Number, Vendor Ticket, Azure Bug,
    and Azure User Story when those columns exist. This makes incident, PTC case,
    and Azure work-item numbers globally searchable regardless of the selected
    text fields.
    """
    if not keyword:
        return df

    keyword = str(keyword).strip().casefold()
    if not keyword:
        return df

    # Default: short description only
    if not search_in:
        search_in = ["short_description"]

    # Collect columns that exist in the dataframe
    columns_to_search = []
    for field in search_in:
        col = TEXT_FIELD_MAP.get(field)
        if col and col in df.columns:
            columns_to_search.append(col)

    # Fallback for datasets that do not contain the selected text columns.
    if not columns_to_search:
        if "Description" in df.columns:
            columns_to_search = ["Description"]

    columns_to_search.extend(
        column
        for column in GLOBAL_IDENTIFIER_COLUMNS
        if column in df.columns and column not in columns_to_search
    )

    if not columns_to_search:
        return df

    # Asterisk and question-mark use familiar glob semantics. Everything else
    # remains a literal substring search for backwards compatibility.
    wildcard = "*" in keyword or "?" in keyword
    pattern = None
    if wildcard:
        pattern = re.escape(keyword).replace(r"\*", ".*").replace(r"\?", ".")

    def matches(series):
        values = series.fillna("").astype(str).str.casefold()
        return values.str.contains(pattern if wildcard else keyword, regex=wildcard, na=False)

    # Build mask across selected columns
    mask = pd.Series([False] * len(df), index=df.index)
    for col in columns_to_search:
        mask = mask | matches(df[col])

    if "Source" in df.columns:
        jira_rows = df["Source"].fillna("").astype(str).str.upper().eq("JIRA")
        for col in JIRA_KEYWORD_COLUMNS:
            if col not in df.columns or col in columns_to_search:
                continue
            mask = mask | (jira_rows & matches(df[col]))

    return df[mask]
