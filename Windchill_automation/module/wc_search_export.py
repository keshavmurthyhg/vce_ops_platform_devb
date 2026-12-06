"""Export the active Windchill search-results table to XLSX."""
import os
from windchill_monitoring.module.cadadmin_checkout_scraper import (
    _click_results_xlsx, _configure_download_directory,
    _snapshot_downloads, _wait_for_new_xlsx,
)


def export_search_results_xlsx(driver, steps, timeout=120):
    _configure_download_directory(driver)
    before = _snapshot_downloads()
    if not _click_results_xlsx(driver):
        raise RuntimeError("Actions > Export List to File > Export List to XLSX was not available")
    path = _wait_for_new_xlsx(before, timeout=timeout)
    if not path:
        raise RuntimeError(f"Windchill XLSX export did not finish within {timeout} seconds")
    steps.append(f"Windchill search result exported: {os.path.basename(path)}")
    return path
