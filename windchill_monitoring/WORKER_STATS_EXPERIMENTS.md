# Worker Statistics Automation Experiments

## Purpose

This document records the Worker Statistics investigation performed on
2026-10-21. It is intended to prevent future maintainers from repeating the
same experiments without reviewing the observed behavior first.

All experimental code described below was rolled back. The repository was
returned to its original, working implementation after the investigation.

## Original working flow

The original automatic scraper is implemented in:

- `windchill_monitoring/module/wvs_stats_scraper_auto.py`
- `windchill_monitoring/module/wvs_stats_scraper.py`
- `windchill_monitoring/windchill_routes.py`

Its relevant behavior is:

1. Open a fresh WVS Job Summary tab.
2. Open the Job Statistics popup.
3. Wait for the legacy Windchill JSP to initialize.
4. Locate `addVisVetoWiz:SubmitButton` in the `pubstatisticswiz` frame.
5. Invoke Selenium's native `button.click()`.
6. Wait for the configured fixed interval.
7. Parse `pubstatisticslist` once.
8. Save worker history and close the collection windows.

The Worker KPI originally calls `collectStats`, while the separate standalone
Worker Statistics route uses `collectWorkerAuto`.

## Requested experiment

The requested behavior was modeled on the WVS Jobs automation:

- Treat the configured wait as a maximum rather than a fixed delay.
- Poll the result table and stop the timer as soon as worker data is loaded.
- Accept only real worker names containing `segot` or `segow`.
- Close the automation only after valid worker rows are captured.
- Load worker details when collection is launched from the Worker KPI card.

## Experiments performed

### Polling and early timer cancellation

A `_wait_for_worker_stats` polling loop was added temporarily. It parsed the
result frame every two seconds and required two consecutive identical valid
worker snapshots before returning. The maximum result wait was increased to
300 seconds.

Unit tests confirmed that the loop:

- Returned early for stable valid rows.
- Ignored the `Worker Utilization` heading because it is not a worker name.
- Cleared the visible wait timer on every exit path.

Live automation did not reach valid rows because the result form was not being
submitted, so this experiment could not prove successful end-to-end behavior.

### Valid worker-name filtering

Parsed worker rows were filtered using the existing
`_is_real_worker_name` helper. Only names matching the existing `segot` or
`segow` convention were retained.

This prevented the placeholder/header text `Worker Utilization` from being
mistaken for a worker. It also meant an empty or placeholder-only result could
not be considered successful.

### KPI rewiring

The Worker KPI was temporarily changed from `collectStats` to
`collectWorkerAuto`. The standalone request timeout was increased to ten
minutes and additional status messages were displayed.

This exposed an important difference between the two routes: the standalone
worker collector was wrapped by `fresh_edge_for_tracker`, whereas the working
manual collection reused the active debug browser session.

### Direct `displaytable()` invocation

The legacy button has this inline behavior:

```text
onclick="displaytable()"
```

The live `displaytable()` function sets the form action to
`edrpubstatisticslist.jsp`, targets `pubstatisticslist`, submits the form, and
then clears the action and target.

Calling `window.displaytable()` directly through JavaScript returned without
an exception but did not navigate or populate the result frame. This approach
should not be assumed equivalent to a successful manual click.

### Foregrounding the popup

`Page.bringToFront` was tested before submission because Selenium can switch
its logical window without activating the Chromium page. Foregrounding alone
did not resolve the failed submission.

### Pointer-action click

A W3C `ActionChains` move/pause/click sequence was implemented and covered by
unit tests as a closer approximation of a physical click. It was not verified
in a freshly restarted application before the user requested a complete
rollback. Treat this as unproven, not as a confirmed fix.

### Retry after an empty result

One experiment retried the Display Summary Statistics action after 30 seconds
when only placeholder content was present. This was removed because it changed
the previously working submission path and could submit the form twice.

### Preserving windows after failure

The scraper was temporarily changed to leave its Job Summary and Job
Statistics windows open when no valid workers were found. However,
`fresh_edge_for_tracker` always closes the entire automation browser in its
`finally` block. Therefore, preserving popup windows inside the scraper alone
cannot keep Edge open after the decorated collector returns.

### Removing `fresh_edge_for_tracker`

The decorator was temporarily removed from `_collect_worker_stats` so the KPI
route would reuse the existing debug Edge session, like the working manual
route. This was a plausible architectural fix for both the background-click
and forced-close differences, but the user requested rollback before a clean
end-to-end verification.

## Live observations

### Successful manual result

After the user clicked Display Summary Statistics manually:

- The result-frame URL ended at `edrpubstatisticslist.jsp` without the initial
  `containerOid` query string.
- Eight summary rows and 26 worker rows were parsed.
- Worker names followed the expected valid naming convention.
- The result document was approximately 116 KB with about 3 KB of visible
  text.

### Failed automated result

After the automated click attempt:

- The wizard contained the correct filter value (`3`).
- Both dates were populated with the expected previous-day date.
- `displaytable` existed and the document was fully loaded.
- The result-frame URL remained on the initial
  `edrpubstatisticslist.jsp?containerOid=...&popupWindow=true` URL.
- No summary rows were parsed.
- The only parsed worker-like row was `Worker Utilization`.
- The result document was approximately 43–44 KB with about 415 visible text
  characters.

These observations indicate that the failure occurred before worker parsing:
the form submission did not navigate the result frame.

## Debugging constraints observed

- Only one automation client should control the debug browser during a run.
  Secondary Selenium attachments sometimes blocked until the active request
  released its browser connection.
- Inspecting the popup was most reliable after the route completed or while
  using a short, read-only attachment.
- Selenium `get_attribute()` raised a JavaScript compatibility error in the
  installed Edge/Selenium combination. Reading DOM properties with
  `execute_script` worked around it for diagnostics.
- Application source changes require restarting the dashboard process. Merely
  relaunching the Edge debug session does not reload Python route or scraper
  code.

## Final rollback state

The following experimental changes were removed:

- Early-stop polling and stable-row detection.
- `segot`/`segow` filtering in the automatic statistics scraper.
- Increased worker timeout and polling preferences.
- Empty-result window-preservation behavior.
- JavaScript, foreground, pointer-action, and retry click experiments.
- Worker KPI rewiring and extended client timeout/status messages.
- Removal of `fresh_edge_for_tracker` from the standalone worker collector.
- All experiment-specific tests and temporary diagnostic scripts.

After rollback, the original Worker Statistics test suite passed with six
tests, and all affected tracked files matched their pre-experiment Git state.

## Recommended approach for any future attempt

1. Preserve the original native submission path initially.
2. Reproduce the working manual route and failing KPI route in the same build.
3. Instrument the result-frame URL immediately before and after the click.
4. Verify form navigation before adding polling, filtering, or timer changes.
5. Test whether `fresh_edge_for_tracker` is the differentiating factor using a
   single isolated change.
6. Only after submission is proven should early-stop polling be introduced.
7. Keep a live end-to-end acceptance criterion: the result URL navigates, at
   least one valid worker is parsed, history is saved, and cleanup occurs only
   after success.
