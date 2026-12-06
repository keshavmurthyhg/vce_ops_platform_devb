"""Orchestrate batch WTPart search, XLSX export, and workbook comparison."""
import os
from Windchill_automation.module.wc_advanced_search import submit_wtpart_batch_search
from Windchill_automation.module.wc_excel_compare import compare_requested_with_export
from Windchill_automation.module.wc_search_export import export_search_results_xlsx


def batch_search_wtparts(
    driver, part_numbers, steps, product_name="", progress=None,
    search_submitter=None,
):
    requested = _unique(part_numbers)
    if not requested:
        raise ValueError("At least one WTPart number is required for batch search")
    steps.append("Advanced Search object types restricted to VolvoPart and Part")
    submitter = search_submitter or submit_wtpart_batch_search
    has_results = submitter(driver, requested, steps)
    if not has_results:
        steps.append(f"Batch comparison complete — 0 WTPart(s) found, {len(requested)} not found")
        if progress:
            progress(
                f"Advanced Search completed with 0 objects; all {len(requested)} requested "
                "WTPart(s) were not found."
            )
        return {
            "parts": [],
            "not_found": requested,
            "export_path": "",
            "export_name": "",
            "exported_rows": 0,
        }
    if progress:
        progress(f"Part-only search returned results; exporting {len(requested)} requested WTPart(s) to XLSX.")
    export_path = export_search_results_xlsx(driver, steps)
    if progress:
        progress(f"Downloaded {os.path.basename(export_path)}; comparing it with the uploaded Change Summary.")
    result = compare_requested_with_export(requested, export_path, product_name)
    result["export_path"] = export_path
    result["export_name"] = os.path.basename(export_path)
    steps.append(
        f"Batch comparison complete — {len(result['parts'])} WTPart(s) found, "
        f"{len(result['not_found'])} not found"
    )
    if progress:
        progress(
            f"Comparison complete: {len(result['parts'])} matched, "
            f"{len(result['not_found'])} not found; continuing to lifecycle routing."
        )
    return result


def _unique(values):
    seen, result = set(), []
    for value in values or []:
        number = str(value or "").strip()
        key = number.casefold()
        if number and key not in seen:
            seen.add(key)
            result.append(number)
    return result
