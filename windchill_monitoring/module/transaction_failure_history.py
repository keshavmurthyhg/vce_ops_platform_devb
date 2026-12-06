"""Normalization helpers for the Windchill transaction failure history."""

from __future__ import annotations

from datetime import datetime


_EMPTY_OBJECTS = {"", "N/A", "NULL", "—", "-"}


def _parse_timestamp(value):
    clean = (value or "").strip()
    for suffix in (" CEST", " CET", " UTC", " IST"):
        if clean.endswith(suffix):
            clean = clean[: -len(suffix)]
            break
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%d-%m-%y %H:%M:%S",
        "%d-%m-%y %H:%M",
    ):
        try:
            return datetime.strptime(clean, fmt)
        except ValueError:
            pass
    return datetime.min


def daily_object_key(row):
    """Return the identity used for one displayed failure per object/day.

    Dashboard reporting is one row per part number per day. Target and
    transaction id do not create additional reported rows for the same part;
    the newest child attempt wins. Rows without a usable object fall back to
    transaction ID internally and are filtered from reporting separately.
    """
    occurred = _parse_timestamp(row.get("time", ""))
    day = occurred.date().isoformat() if occurred != datetime.min else ""
    object_number = " ".join((row.get("object") or "").strip().upper().split())
    if object_number in _EMPTY_OBJECTS:
        object_number = f"TX:{(row.get('tx_id') or '').strip()}"
    return day, object_number


def deduplicate_daily_objects(rows):
    """Keep the newest, richest failure for each day/target/object."""
    selected = {}
    order = []
    for row in rows:
        key = daily_object_key(row)
        if key not in selected:
            selected[key] = row
            order.append(key)
            continue
        current = selected[key]
        candidate_rank = (
            _parse_timestamp(row.get("time", "")),
            _parse_timestamp(row.get("collected_at", "")),
            sum(bool((row.get(field) or "").strip()) for field in row),
        )
        current_rank = (
            _parse_timestamp(current.get("time", "")),
            _parse_timestamp(current.get("collected_at", "")),
            sum(bool((current.get(field) or "").strip()) for field in current),
        )
        if candidate_rank > current_rank:
            selected[key] = row
    return [selected[key] for key in order]

