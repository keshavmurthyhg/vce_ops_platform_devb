"""Safe, shared download-directory handling for the persistent Edge profile.

``Browser.setDownloadBehavior`` is browser-wide and survives the Selenium
session which issued it.  Never leave it pointing at a run-scoped temporary
directory: once that directory is removed Edge reports the next download as
"Couldn't download - No permissions".
"""

from __future__ import annotations

import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def environment_output_root() -> Path:
    """Return this deployed environment's own ``outputs`` directory."""
    return PROJECT_ROOT / "outputs"


def module_download_directory(module: str) -> Path:
    safe_module = str(module or "browser").strip().lower().replace(" ", "_")
    if not safe_module or any(char in safe_module for char in '<>:"/\\|?*'):
        raise ValueError(f"Invalid download module name: {module!r}")
    preference_keys = {
        "cadadmin": "wm_cadadmin_download", "dcn": "dcn_download",
        "snow": "ops_snow_download", "command_center": "command_center_download",
        "search": "search_download", "azure": "ops_azure_download",
        "ptc": "ops_ptc_download",
    }
    preference_key = preference_keys.get(safe_module)
    if preference_key:
        from common.utils.directory_preferences import directory_path
        return directory_path(preference_key)
    return environment_output_root() / safe_module


DEFAULT_DOWNLOAD_DIR = environment_output_root() / "browser"
FALLBACK_DOWNLOAD_DIR = environment_output_root() / "_recovery"


def writable_download_directory(preferred: str | os.PathLike | None = None) -> Path:
    """Return a created, verified writable directory, with a durable fallback."""
    candidates = [Path(preferred).expanduser() if preferred else DEFAULT_DOWNLOAD_DIR]
    if FALLBACK_DOWNLOAD_DIR not in candidates:
        candidates.append(FALLBACK_DOWNLOAD_DIR)

    errors = []
    for candidate in candidates:
        try:
            path = candidate.resolve()
            path.mkdir(parents=True, exist_ok=True)
            # mkdir alone is insufficient for ACL/read-only/OneDrive failures.
            fd, probe = tempfile.mkstemp(prefix=".edge-download-probe-", dir=path)
            os.close(fd)
            Path(probe).unlink()
            return path
        except OSError as exc:
            errors.append(f"{candidate}: {exc}")
    raise OSError("No writable Edge download directory: " + "; ".join(errors))


def configure_download_directory(driver, preferred=None) -> Path:
    """Point Chromium at a verified path and return the path actually used."""
    path = writable_download_directory(preferred)
    params = {
        "behavior": "allow",
        "downloadPath": str(path),
        "eventsEnabled": True,
    }
    try:
        driver.execute_cdp_cmd("Browser.setDownloadBehavior", params)
    except Exception:
        # Older Chromium/Selenium combinations only expose the Page command.
        driver.execute_cdp_cmd("Page.setDownloadBehavior", params)
    return path


def restore_durable_download_directory(driver, module: str = "browser") -> Path:
    """Heal stale temporary paths and leave the persistent browser usable."""
    return configure_download_directory(driver, module_download_directory(module))


@contextmanager
def temporary_download_directory(driver, module: str, *, prefix: str = ".tracker-"):
    """Use an isolated folder and never leave Chromium pointing at its deletion.

    If restoring the verified durable destination fails, the run directory is
    retained.  This prevents Edge's misleading ``No permissions`` error on the
    next manual or automated download.
    """
    durable = writable_download_directory(module_download_directory(module))
    run_path = Path(tempfile.mkdtemp(prefix=prefix, dir=durable))
    configure_download_directory(driver, run_path)
    restored = False
    try:
        yield run_path
    finally:
        try:
            configure_download_directory(driver, durable)
            restored = True
        finally:
            if restored:
                shutil.rmtree(run_path, ignore_errors=True)
