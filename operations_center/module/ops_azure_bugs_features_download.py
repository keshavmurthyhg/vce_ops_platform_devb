"""Browser fallback for Azure DevOps bugs and features.

This module is intentionally not registered with the current background
scheduler. The Operations Center loader activates ``refresh_azure_csv_if_due``
from 01-Dec-2026, after the existing PAT-backed collection period ends.

It opens the configured saved-query URL directly, then uses the query-toolbar
ellipsis to export to CSV. Direct navigation is important because Azure only
shows a subset of saved queries in the initial Queries view (and query names
can be moved or renamed). It does not click Run query or any work-item row
menu.
"""
from __future__ import annotations

import sys
import tempfile
import time
import traceback
from datetime import date, datetime
from pathlib import Path
from typing import Callable

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from selenium.common.exceptions import TimeoutException
from selenium.webdriver.support.ui import WebDriverWait

from operations_center.module.ops_aom_user_stories_download import (
    CONTROL_TIMEOUT,
    DOWNLOAD_TIMEOUT,
    PAGE_TIMEOUT,
    _build_nonblocking_driver,
    _click,
    _configure_download,
    _more_actions_control,
    _open_or_reuse_azure_tab,
    _text_control,
    _validate_export,
    _wait_for_csv,
    _merge_csv,
)
from windchill_monitoring.module.edge_manager import (
    AUTOMATION_LOCK,
    ensure_edge_debug_ready,
    fresh_edge_for_tracker,
)
from common.tracker_timing_preferences import tracker_timing
from common.utils.automation_download_organizer import archive_completed_export


AZURE_ORGANIZATION_URL = "https://dev.azure.com/VolvoGroup-DVP"
PROJECT_NAME = "VCEWindchillPLM"
QUERY_NAME = "All-VCE-Bugs"
QUERY_ID = "c4f1eb6d-e93a-4aa2-92e0-3faeb8e5dc3f"
QUERY_URL = (
    f"{AZURE_ORGANIZATION_URL}/{PROJECT_NAME}/_queries/query/{QUERY_ID}/"
)
AZURE_CSV_DEST = PROJECT_ROOT / "data" / "Azure.csv"
QUERY_LOAD_WAIT = 10


def _log_result(messages: list[str], message: str) -> None:
    line = f"[{datetime.now():%H:%M:%S}] {message}"
    messages.append(line)
    print(line)


def _export_open_query(
    driver, folder: Path, query_name: str, log: Callable[[str], None]
) -> Path:
    log(f"Waiting {QUERY_LOAD_WAIT} seconds for {query_name} to finish loading")
    from common.utils.wait_timer_banner import wait_with_timer
    wait_with_timer(driver, QUERY_LOAD_WAIT, "Query results")
    WebDriverWait(driver, PAGE_TIMEOUT).until(
        lambda d: _text_control(d, "Run query") and _more_actions_control(d)
    )

    log(f"Opening the {query_name} query-toolbar More actions menu")
    more_actions = WebDriverWait(driver, CONTROL_TIMEOUT).until(_more_actions_control)
    _click(driver, more_actions)
    export = WebDriverWait(driver, CONTROL_TIMEOUT).until(
        lambda d: _text_control(d, "Export to CSV")
    )

    started = time.time() - 1
    _click(driver, export)
    downloaded = _wait_for_csv(folder, started)
    _, rows = _validate_export(downloaded)
    log(f"Downloaded {query_name}: {len(rows)} rows")
    return downloaded


def _run_browser_flow(driver, folder: Path, log: Callable[[str], None]) -> Path:
    _open_or_reuse_azure_tab(driver)
    log(f"STEP 1/2 - Opening saved Azure query: {QUERY_URL}")
    driver.get(QUERY_URL)
    WebDriverWait(driver, PAGE_TIMEOUT).until(
        lambda d: QUERY_ID in (d.current_url or "").lower()
        and (_text_control(d, "Run query") or _more_actions_control(d))
    )
    log(f"STEP 2/2 - Exporting {QUERY_NAME}")
    return _export_open_query(driver, folder, QUERY_NAME, log)


@fresh_edge_for_tracker(AZURE_ORGANIZATION_URL)
def download_and_merge_azure_bugs_features() -> dict:
    global PAGE_TIMEOUT, CONTROL_TIMEOUT, DOWNLOAD_TIMEOUT, QUERY_LOAD_WAIT
    PAGE_TIMEOUT = tracker_timing("ops_azure", "page_timeout")
    CONTROL_TIMEOUT = tracker_timing("ops_azure", "control_timeout")
    DOWNLOAD_TIMEOUT = tracker_timing("ops_azure", "download_timeout")
    QUERY_LOAD_WAIT = tracker_timing("ops_azure", "query_load_wait")
    # The shared CSV polling helper reads its source module's timeout.
    from operations_center.module import ops_aom_user_stories_download as shared_azure
    shared_azure.DOWNLOAD_TIMEOUT = DOWNLOAD_TIMEOUT
    """Download both query exports and atomically merge them into Azure.csv."""
    messages: list[str] = []
    log = lambda message: _log_result(messages, message)
    driver = None
    try:
        AZURE_CSV_DEST.parent.mkdir(parents=True, exist_ok=True)
        if not ensure_edge_debug_ready(AZURE_ORGANIZATION_URL):
            raise RuntimeError("Dedicated Edge automation session could not be started")
        with AUTOMATION_LOCK:
            driver = _build_nonblocking_driver()
            from common.utils.browser_downloads import module_download_directory
            download_root = module_download_directory("azure")
            download_root.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".azure-bugs-features-", dir=download_root) as name:
                folder = Path(name)
                try:
                    _configure_download(driver, folder)
                    downloaded = _run_browser_flow(driver, folder, log)
                    _, exported_rows = _validate_export(downloaded)
                    merge = _merge_csv(AZURE_CSV_DEST, downloaded)
                    try:
                        archived = archive_completed_export(downloaded, "azure")
                        log(f"Raw Azure export archived: {archived}")
                    except Exception as exc:
                        log(f"Raw Azure export archive failed; source retained: {exc}")
                finally:
                    from common.utils.browser_downloads import restore_durable_download_directory
                    restore_durable_download_directory(driver, "azure")
        log(
            f"Azure merge completed from {len(exported_rows)} exported rows: "
            f"{merge['updated_rows']} updated, {merge['new_rows']} new, "
            f"{merge['retained_rows']} retained ({merge['total_rows']} total)"
        )
        return {
            "success": True,
            "message": "\n".join(messages),
            "file": str(AZURE_CSV_DEST),
            "merge": merge,
        }
    except TimeoutException as exc:
        log(f"Azure bugs/features automation timed out: {exc}")
    except Exception as exc:
        log(f"Azure bugs/features automation failed: {type(exc).__name__}: {exc}")
        log(traceback.format_exc())
    finally:
        if driver is not None:
            try:
                driver.quit()
            except Exception:
                pass
    return {"success": False, "message": "\n".join(messages), "file": None}


def refresh_azure_csv_if_due(today: date | None = None) -> dict:
    """Refresh at most once per local calendar day."""
    today = today or date.today()
    if AZURE_CSV_DEST.exists():
        modified = datetime.fromtimestamp(AZURE_CSV_DEST.stat().st_mtime).date()
        if modified >= today:
            return {
                "success": True,
                "skipped": True,
                "message": f"Azure.csv already refreshed on {modified.isoformat()}",
                "file": str(AZURE_CSV_DEST),
            }
    return download_and_merge_azure_bugs_features()


if __name__ == "__main__":
    result = download_and_merge_azure_bugs_features()
    raise SystemExit(0 if result["success"] else 1)
