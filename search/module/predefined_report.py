"""Predefined cross-source report rules for the Search module.

The report intentionally applies different people fields by source:

* PTC, Azure Bug and AOM -> Created By
* SNOW                    -> Assigned To

The UI may enable additional source/field combinations, but these defaults
remain in one obvious place for future maintenance.
"""

from datetime import datetime
import re
from zoneinfo import ZoneInfo

import pandas as pd

from common.utils.user_group import normalize_user_name
from common.utils.report_naming import report_filename


DEFAULT_CREATED_BY_SOURCES = ("PTC", "AZURE", "AOM")
DEFAULT_ASSIGNED_TO_SOURCES = ("SNOW",)
IST = ZoneInfo("Asia/Kolkata")


def filter_predefined_report(
    dataframe,
    allowed_users,
    created_by_sources=None,
    assigned_to_sources=None,
    start_date="",
    end_date="",
):
    """Return rows matching a selected group's users in enabled fields.

    Created-By and Assigned-To matches are combined with OR. Date limits are
    inclusive and always use Created Date.
    """
    created_sources = list(
        DEFAULT_CREATED_BY_SOURCES
        if created_by_sources is None
        else created_by_sources
    )
    assigned_sources = list(
        DEFAULT_ASSIGNED_TO_SOURCES
        if assigned_to_sources is None
        else assigned_to_sources
    )

    if not created_sources and not assigned_sources:
        raise ValueError("Select at least one source field")
    users = {
        normalize_user_name(user).casefold()
        for user in allowed_users
        if normalize_user_name(user)
    }
    if not users:
        raise ValueError("The selected group has no users")
    if bool(start_date) != bool(end_date):
        raise ValueError("Select both From and To dates")

    start = pd.to_datetime(start_date) if start_date else None
    end = pd.to_datetime(end_date) if end_date else None
    if start is not None and start > end:
        raise ValueError("From date cannot be later than To date")

    created_match = (
        dataframe["Source"].isin(created_sources)
        & dataframe["Created By"].map(normalize_user_name).str.casefold().isin(users)
    )
    assigned_match = (
        dataframe["Source"].isin(assigned_sources)
        & dataframe["Assigned To"].map(normalize_user_name).str.casefold().isin(users)
    )
    result = dataframe[created_match | assigned_match]

    if start is not None:
        # Include the complete selected To date when source values have times.
        end_exclusive = end + pd.Timedelta(days=1)
        result = result[
            (result["Created Date"] >= start)
            & (result["Created Date"] < end_exclusive)
        ]
    return result


def build_predefined_report_filename(start_date="", end_date="", now=None):
    """Build the requested report filename with an explicit IST timestamp."""
    date_range = (
        f"{start_date}-to-{end_date}"
        if start_date and end_date
        else "all-dates"
    )
    safe_range = re.sub(r"[^0-9A-Za-z-]+", "-", date_range).strip("-")
    return report_filename(f"Azure-PTC-Snow_{safe_range}", "xlsx", now)
