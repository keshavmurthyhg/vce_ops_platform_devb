"""Compatibility entry point for the preserved WVS queue collector.

The original implementation is retained in ``wvs_queue_scraper_bak.py``.
All names are re-exported, including diagnostic helpers used by tests.
"""
import sys

from windchill_monitoring.module import wvs_queue_scraper_bak as _backup

globals().update({
    name: value for name, value in vars(_backup).items()
    if name not in {"__name__", "__package__", "__loader__", "__spec__"}
})
# Make importers receive the implementation module itself. This preserves
# monkeypatching and diagnostic behavior exactly while retaining this stable
# import path for the rest of WM.
sys.modules[__name__] = _backup
