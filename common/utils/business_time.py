"""Business-time helpers shared by operational age and gap calculations."""
from datetime import timedelta


def weekday_hours_between(start, end):
    """Return elapsed hours while excluding complete Saturday/Sunday periods.

    The calculation preserves the supplied clock times.  A Friday-to-Monday
    interval therefore contains Friday's remaining hours and Monday's elapsed
    hours, but contributes zero hours for Saturday and Sunday.
    """
    if start is None or end is None or end <= start:
        return 0.0
    if start.tzinfo is not None and end.tzinfo is not None:
        end = end.astimezone(start.tzinfo)
    cursor = start
    seconds = 0.0
    while cursor < end:
        next_day = (cursor + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        boundary = min(next_day, end)
        if cursor.weekday() < 5:
            seconds += (boundary - cursor).total_seconds()
        cursor = boundary
    return seconds / 3600.0
