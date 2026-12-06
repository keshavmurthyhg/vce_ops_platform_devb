"""Authoritative timezone conversion for OPS and Windchill timestamps."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo


IST = ZoneInfo("Asia/Kolkata")
WINDCHILL_TZ = ZoneInfo("Europe/Berlin")


def berlin_timestamp(value: datetime | str | None = None, *, naive_zone=timezone.utc) -> str:
    """Return ``YYYY-mm-dd HH:MM:SS CET/CEST`` using EU DST rules.

    Naive values require an explicit source assumption; UTC is the default for
    persisted ISO captures.  Aware values retain their absolute instant.
    """
    if value is None:
        parsed = datetime.now(timezone.utc)
    elif isinstance(value, datetime):
        parsed = value
    else:
        raw = str(value).strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=naive_zone)
    local = parsed.astimezone(WINDCHILL_TZ)
    return local.strftime("%Y-%m-%d %H:%M:%S %Z")


def berlin_iso(value: datetime | str | None = None, *, naive_zone=timezone.utc) -> str:
    """Return a machine-readable Europe/Berlin timestamp with UTC offset."""
    if value is None:
        parsed = datetime.now(timezone.utc)
    elif isinstance(value, datetime):
        parsed = value
    else:
        raw = str(value).strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=naive_zone)
    return parsed.astimezone(WINDCHILL_TZ).isoformat(timespec="seconds")
