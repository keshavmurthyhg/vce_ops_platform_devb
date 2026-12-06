"""
wc_badge_extractor.py — Search module's hook into the shared DCN/Part-number
badge extraction (common/utils/wc_badges.py). Called from build_snow() in
data_loader.py the same way _extract_azure_vpa()/_extract_ptc_articles() are,
producing the "DCN Numbers"/"Part Numbers" columns.

The actual regex/environment-detection logic is shared with the RCA module
(search/module/reference_service.py) via common/utils/wc_badges.py
so both surfaces recognize the same DCN/part mentions the same way.
"""
from common.utils.wc_badges import extract_dcn_numbers, extract_part_numbers


def extract_dcn_column(combined: str) -> str:
    """Return a comma-joined 'NUMBERWC|ENV' string for the DCN Numbers column."""
    return ", ".join(extract_dcn_numbers(combined))


def extract_part_column(combined: str) -> str:
    """Return a comma-joined 'NUMBER|ENV' string for the Part Numbers column."""
    return ", ".join(extract_part_numbers(combined))
