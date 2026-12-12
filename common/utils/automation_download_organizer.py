"""Archive completed tracker exports without coupling them to data ingestion.

Collectors call this only after their existing parse/merge work has finished.
An archive failure is deliberately non-fatal: the source export is left in
place and the collector's history/data result remains authoritative.
"""

from __future__ import annotations

import re
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# Browser-created files that can exist outside the collector's temporary
# working directory. Prefer these after ingestion so the visible Downloads
# folder is cleaned as part of the same completed automation cycle.
ORIGINAL_DOWNLOADS = {
    "snow": Path(r"C:\Users\a447927\Downloads\incident.xlsx"),
    "ptc": Path(r"C:\Users\a447927\Downloads\PTC_Cases_Report.csv"),
    "azure": Path(
        r"C:\Users\a447927\OneDrive - Volvo Group\Keshava\Downloads\AOM All Stories.csv"
    ),
}

_MODULE_FOLDERS = {
    "dcn": "dcn",
    "snow": "snow",
    "azure": "azure",
    "ptc": "ptc",
    "cadadmin": "cadadmin",
}


def _safe_name(value: str) -> str:
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip(" .")
    return value or "tracker"


def _clock(module: str, now: datetime | None) -> datetime:
    if module == "dcn":
        try:
            zone = ZoneInfo("Europe/Paris")
        except ZoneInfoNotFoundError:
            zone = timezone(timedelta(hours=2), name="CEST")
    else:
        zone = timezone(timedelta(hours=5, minutes=30), name="IST")
    if now is None:
        return datetime.now(zone)
    if now.tzinfo is None:
        return now.replace(tzinfo=zone)
    return now.astimezone(zone)


def _destination_folder(module: str) -> Path:
    from common.utils.browser_downloads import writable_download_directory, module_download_directory
    return writable_download_directory(module_download_directory(_MODULE_FOLDERS[module]))


def download_timestamp(module: str, now: datetime | None = None) -> str:
    """Return the common, module-aware timestamp used in downloaded filenames.

    ServiceNow and the other Ops trackers use ``DDMMMYYYY_HHMMIST`` with an
    uppercase English month token, for example ``11DEC2026_0908IST``.
    """
    module = module.lower().strip()
    if module not in _MODULE_FOLDERS:
        raise ValueError(f"Unsupported download module: {module!r}")
    timestamp = _clock(module, now)
    if module == "dcn":
        return timestamp.strftime("%Y%m%d_%H%M%Z")
    return timestamp.strftime("%d%b%Y_%H%MIST").upper()


def archive_completed_export(
    source: str | Path,
    module: str,
    *,
    tracker_name: str | None = None,
    now: datetime | None = None,
) -> Path:
    """Rename and move one completed raw export into its module folder."""
    module = module.lower().strip()
    if module not in _MODULE_FOLDERS:
        raise ValueError(f"Unsupported download module: {module!r}")

    source_path = Path(source)
    if not source_path.is_file():
        raise FileNotFoundError(f"Completed export was not found: {source_path}")

    base = _safe_name(tracker_name or source_path.stem)
    stamp = download_timestamp(module, now)
    suffix = source_path.suffix.lower()
    destination = _destination_folder(module) / f"{base}_{stamp}{suffix}"

    counter = 2
    while destination.exists():
        destination = destination.with_name(
            f"{base}_{stamp}_{counter}{suffix}"
        )
        counter += 1

    try:
        moved = Path(shutil.move(str(source_path), str(destination)))
    except OSError:
        # Keep recovery artifacts inside this deployment's outputs tree too.
        from common.utils.browser_downloads import environment_output_root
        fallback = environment_output_root() / "_recovery" / _MODULE_FOLDERS[module]
        fallback.mkdir(parents=True, exist_ok=True)
        fallback_destination = fallback / destination.name
        moved = Path(shutil.move(str(source_path), str(fallback_destination)))

    if source_path.exists():
        source_path.unlink()
    return moved


def archive_tracker_export(
    completed_source: str | Path,
    module: str,
    *,
    tracker_name: str | None = None,
    now: datetime | None = None,
) -> Path:
    """Archive the browser's original download, falling back to a work copy.

    Some collectors ingest a temporary copy while Edge also leaves a named
    file in the user's normal Downloads directory. The normal download is the
    cleanup target when present. ``shutil.move`` removes that original after a
    successful cross-folder copy.
    """
    module = module.lower().strip()
    original = ORIGINAL_DOWNLOADS.get(module)
    source = original if original is not None and original.is_file() else completed_source
    return archive_completed_export(
        source,
        module,
        tracker_name=tracker_name,
        now=now,
    )
