"""Executing Jobs trigger routed through the combined single-session collector."""
from windchill_monitoring.module import executing_jobs_scraper as _helpers
from windchill_monitoring.module import combined_wvs_summary_scraper as _combined

globals().update({
    name: value for name, value in vars(_helpers).items()
    if name not in {"__name__", "__package__", "__loader__", "__spec__"}
})
scrape_executing_jobs_summary = _combined.scrape_executing_jobs_summary
