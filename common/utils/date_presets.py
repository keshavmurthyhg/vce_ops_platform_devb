from datetime import datetime, timedelta

# (value, label) — value is stored in preferences, label is shown in the UI.
# Order matches how they should be listed in settings panels.
DATE_PRESETS = [
    ("last_7_days",  "Last 7 Days"),
    ("last_30_days", "Last 30 Days"),
    ("last_60_days", "Last 60 Days"),
    ("last_90_days", "Last 90 Days"),
    ("this_week",    "This Week"),
    ("last_week",    "Last Week"),
    ("this_month",   "This Month"),
    ("last_month",   "Last Month"),
    ("custom",       "Custom"),
]
DATE_PRESET_VALUES = {v for v, _ in DATE_PRESETS}


def resolve_date_range(preset, custom_days=7, today=None):
    """
    Resolve a preset (or "custom") to a (from_date, to_date) pair of
    datetime.date objects. `custom_days` is only used for "custom" or an
    unrecognized preset value, so old stored preferences that only have a
    day count keep working unchanged.
    """
    today = today or datetime.now().date()

    if preset == "last_7_days":
        return today - timedelta(days=7), today
    if preset == "last_30_days":
        return today - timedelta(days=30), today
    if preset == "last_60_days":
        return today - timedelta(days=60), today
    if preset == "last_90_days":
        return today - timedelta(days=90), today
    if preset == "this_week":
        return today - timedelta(days=today.weekday()), today
    if preset == "last_week":
        this_monday = today - timedelta(days=today.weekday())
        return this_monday - timedelta(days=7), this_monday - timedelta(days=1)
    if preset == "this_month":
        return today.replace(day=1), today
    if preset == "last_month":
        first_this_month = today.replace(day=1)
        last_day_prev_month = first_this_month - timedelta(days=1)
        return last_day_prev_month.replace(day=1), last_day_prev_month

    try:
        days = int(custom_days)
    except (TypeError, ValueError):
        days = 7
    if days < 1:
        days = 1
    return today - timedelta(days=days), today
