"""Dormant backup of the Pending ESI historical-bootstrap behavior.
This module is intentionally not imported by the active scraper.  It preserves
the one-time, blank-date historical capture removed on 2026-09-24 when Pending
ESI automation was standardized on a one-day window for every trigger source.
"""

import os
from datetime import datetime


def is_first_capture(marker_path: str) -> bool:
    """An absent completion marker meant the historical capture was due."""
    return not os.path.exists(marker_path)


def bootstrap_date_range(marker_path: str, normal_from: str, normal_to: str) -> tuple[str, str, bool]:
    """Return the former blank-date bootstrap range or the normal range."""
    historical_capture = is_first_capture(marker_path)
    if historical_capture:
        return "", "", True
    return normal_from, normal_to, False


def mark_historical_capture_complete(marker_path: str) -> None:
    """Formerly called after both Pending ESI phases completed successfully."""
    os.makedirs(os.path.dirname(marker_path), exist_ok=True)
    with open(marker_path, "w", encoding="utf-8") as handle:
        handle.write(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
