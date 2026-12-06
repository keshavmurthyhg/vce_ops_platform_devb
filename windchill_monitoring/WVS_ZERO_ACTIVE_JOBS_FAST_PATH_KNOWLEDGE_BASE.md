# WVS Zero Active Jobs Fast Path

## Purpose

This document explains a performance issue in the Windchill Visualization Services (WVS) job collection process and the change made to correct it.

It is written for beginners. No detailed knowledge of Python or the WVS scraper is required.

## Short summary

The WVS automation first collected the overall number of Ready and Executing jobs. Even when both numbers were `0`, it still opened another WVS page and ran the two detailed summary scrapers.

Those extra scrapers could not find useful data because there were no active jobs. They only consumed browser time and made the automation cycle longer.

The updated code now does this:

1. Run the main WVS queue scraper.
2. Read the Ready and Executing totals returned by that scraper.
3. If both totals are explicitly `0`, do not run the two detailed summary scrapers.
4. Create and save a valid zero-count summary instead.
5. Continue using the existing behavior when either count is greater than zero or when a count is unavailable.

## Terms used in this document

| Term | Beginner-level meaning |
| --- | --- |
| WVS | Windchill Visualization Services, which processes publishing and visualization jobs. |
| Ready job | A job waiting to start. |
| Executing job | A job currently running. |
| Scraper | Code that opens a webpage and reads information from it. |
| Main or detailed queue scraper | The first WVS scraper. It collects queue rows and the overall Ready and Executing totals. |
| Summary scrapers | The additional Ready and Executing collectors that obtain counts for each configured queue or application. |
| Fast path | A shorter code path used when the full work is unnecessary. |
| Explicit zero | The scraper successfully returned the value `0`. This is different from a missing or unknown value. |
| KPI | A number displayed on a dashboard, such as the total number of active WVS jobs. |

## The issue

The first WVS scraper already knew that there were no active jobs:

```text
Ready jobs:     0
Executing jobs: 0
```

However, the orchestration code did not use those two totals to decide whether more scraping was necessary. It always launched the combined Ready/Executing summary scraper.

That combined scraper opened the WVS Job Summary page, changed filters, waited for page results, and searched the configured WVS queues. When both active-job totals were zero, all of this work was unnecessary.

The problem was not that the zero count was incorrect. The problem was that the zero count was ignored when deciding what to run next.

## Root cause

The function responsible for the workflow is:

```python
scrape_wvs_jobs_sequence(save_history=True)
```

Before the change, the function did the following:

```python
queue_rows, _detailed_grid_counts = _grid_counts(
    scrape_wvs_queue_live(save_history=save_history)
)
summaries = scrape_wvs_summaries(include_ready=True, include_executing=True)
ready = summaries["ready"]
executing = summaries["executing"]
```

The variable was named `_detailed_grid_counts`. In Python, a name beginning with an underscore often tells the reader, "This value is intentionally not being used here."

That is exactly what happened:

- `scrape_wvs_queue_live(...)` returned the queue rows and overall grid counts.
- `_grid_counts(...)` separated those two pieces of information.
- The code stored the counts in `_detailed_grid_counts`.
- The code never examined those counts.
- `scrape_wvs_summaries(...)` therefore ran every time.

There was no condition such as, "If Ready is zero and Executing is zero, skip the summary scraping."

## Behavior before the change

```text
Start WVS collection
        |
        v
Run main WVS queue scraper
        |
        v
Receive Ready and Executing totals
        |
        v
Ignore those totals for workflow decisions
        |
        v
Always run Ready summary scraper
        |
        v
Always run Executing summary scraper
        |
        v
Build and save dashboard summary
```

For `Ready = 0` and `Executing = 0`, the automation still opened the summary page and performed the detailed searches.

## Behavior after the change

```text
Start WVS collection
        |
        v
Run main WVS queue scraper
        |
        v
Read Ready and Executing totals
        |
        v
Are both values present and equal to zero?
       / \
     Yes  No
      |    |
      |    +--> Run the Ready and Executing summary scrapers
      |
      +-------> Create an empty zero-count summary in memory
                    |
                    v
          Build and save dashboard summary
```

The detailed summary collection still runs when it can provide useful data.

## Before-and-after comparison

| Situation | Before | After |
| --- | --- | --- |
| Ready `0`, Executing `0` | Both detailed summary scrapers ran. | Both detailed summary scrapers are skipped. |
| Ready greater than `0` | Summary scrapers ran. | Summary scrapers still run. |
| Executing greater than `0` | Summary scrapers ran. | Summary scrapers still run. |
| One or both totals are missing | Summary scrapers ran. | Summary scrapers still run as a safe fallback. |
| Dashboard output for zero active jobs | Built after unnecessary browser work. | Built immediately with valid zero values. |

## File changed

The production change is in:

```text
windchill_monitoring/module/wvs_jobs_scraper.py
```

The main changed section begins inside `scrape_wvs_jobs_sequence`.

## Updated code

```python
def scrape_wvs_jobs_sequence(save_history=True):
    """Run the legacy detail scrape, then both summaries in one Edge session."""
    queue_rows, detailed_grid_counts = _grid_counts(
        scrape_wvs_queue_live(save_history=save_history)
    )
    has_explicit_zero_active_jobs = (
        "ready" in detailed_grid_counts
        and "executing" in detailed_grid_counts
        and int(detailed_grid_counts["ready"] or 0) == 0
        and int(detailed_grid_counts["executing"] or 0) == 0
    )
    if has_explicit_zero_active_jobs:
        # The detailed collector has already verified that both active-job
        # filters are empty. Avoid opening the Job Summary page and searching
        # every configured queue when there can be no Ready/Executing details.
        ready = {"actual": 0, "details": []}
        executing = {"actual": 0, "details": []}
    else:
        summaries = scrape_wvs_summaries(
            include_ready=True, include_executing=True
        )
        ready = summaries["ready"]
        executing = summaries["executing"]
```

## Line-by-line explanation

### Function definition

```python
def scrape_wvs_jobs_sequence(save_history=True):
```

- `def` starts a Python function definition.
- `scrape_wvs_jobs_sequence` is the function name.
- `save_history=True` means history is saved by default.
- A caller can pass `False` when it does not want the main queue history saved.

### Run the first scraper and separate its results

```python
queue_rows, detailed_grid_counts = _grid_counts(
    scrape_wvs_queue_live(save_history=save_history)
)
```

This statement performs several small operations:

1. `scrape_wvs_queue_live(...)` runs the main WVS queue scraper.
2. `save_history=save_history` passes the function's history choice to that scraper.
3. `_grid_counts(...)` separates the returned information into two values.
4. `queue_rows` receives the detailed WVS queue rows.
5. `detailed_grid_counts` receives totals such as Ready and Executing.

An example value of `detailed_grid_counts` is:

```python
{
    "ready": 0,
    "executing": 0,
    "failed_approx": 3,
}
```

The important improvement is that the variable is now called `detailed_grid_counts`, without the leading underscore. This indicates that the function actively uses the value.

### Start the zero-count condition

```python
has_explicit_zero_active_jobs = (
```

- A new Boolean variable is created.
- A Boolean can be either `True` or `False`.
- The name describes the question being answered: "Do we explicitly know that there are zero active jobs?"
- Parentheses allow the condition to be written clearly across several lines.

### Confirm that the Ready value exists

```python
"ready" in detailed_grid_counts
```

- This checks whether the dictionary contains a `ready` key.
- It prevents a missing value from being incorrectly treated as a confirmed zero.

### Confirm that the Executing value exists

```python
and "executing" in detailed_grid_counts
```

- `and` means both this condition and the earlier condition must be true.
- This checks whether the dictionary contains an `executing` key.
- Both counts must be available before the fast path can be used.

### Check that Ready is zero

```python
and int(detailed_grid_counts["ready"] or 0) == 0
```

Read this from the inside outward:

1. `detailed_grid_counts["ready"]` gets the Ready value.
2. `or 0` provides zero if the stored value is empty or `None`.
3. `int(...)` converts the result to a whole number.
4. `== 0` checks whether that number is zero.

Because the previous line already confirmed that the key exists, this does not confuse a completely missing key with a real result.

### Check that Executing is zero

```python
and int(detailed_grid_counts["executing"] or 0) == 0
```

This performs the same conversion and comparison for the Executing count.

The overall Boolean becomes `True` only when all four checks succeed:

- The Ready key exists.
- The Executing key exists.
- Ready equals zero.
- Executing equals zero.

### Choose the fast path

```python
if has_explicit_zero_active_jobs:
```

- `if` tells Python to run the indented block only when the Boolean is `True`.
- This is the new decision point that was missing before.

### Create a zero Ready result

```python
ready = {"actual": 0, "details": []}
```

- No Ready summary scraper is called.
- `actual: 0` records the confirmed Ready total.
- `details: []` means there are no per-queue Ready job details.
- The object uses the same shape as a normal scraper result, so downstream code can process it normally.

### Create a zero Executing result

```python
executing = {"actual": 0, "details": []}
```

- No Executing summary scraper is called.
- The confirmed total is zero.
- The details list is empty because no active jobs exist.

### Use the normal path when zero is not confirmed

```python
else:
```

- `else` handles every situation in which the fast-path condition is false.
- This includes nonzero totals and missing totals.

### Run the combined summary scraper

```python
summaries = scrape_wvs_summaries(
    include_ready=True, include_executing=True
)
```

- The existing combined scraper is called.
- `include_ready=True` requests Ready details.
- `include_executing=True` requests Executing details.
- Both are collected in the existing shared Edge browser session.

### Extract the normal Ready result

```python
ready = summaries["ready"]
```

- This gets the detailed Ready result from the returned dictionary.

### Extract the normal Executing result

```python
executing = summaries["executing"]
```

- This gets the detailed Executing result from the returned dictionary.

## What happens after this code

Both paths produce variables named `ready` and `executing`. The remaining code does not need to know which path was used.

```python
summary = build_and_save_wvs_job_summary(ready, executing)
```

This builds the standard dashboard summary and saves it. When the fast path supplies empty detail lists, the existing merge logic adds the configured queue names with zero counts. This keeps the dashboard data format consistent.

The function then produces KPI counts:

```python
counts = {
    "ready": int(summary["ready_actual"]),
    "executing": int(summary["executing_actual"]),
}
```

For the fast path, both values are zero.

Finally, the usual result is returned:

```python
return {
    "wvs_queue": queue_rows,
    "wvs_grid_counts": counts,
    "wvs_queue_summary": summary["queue_summary"],
    "wvs_summary_captured_at": captured_at,
}
```

This means callers and dashboard code continue receiving the same fields as before.

## Why the code checks for keys before checking zero

It is important to distinguish these two situations:

```python
{"ready": 0, "executing": 0}
```

and:

```python
{}
```

The first dictionary says the scraper successfully found zero Ready and zero Executing jobs.

The second dictionary says the counts are unavailable. It does not prove that the counts are zero.

Skipping the detailed summary scrapers when counts are unavailable could hide active jobs. For safety, the fast path is used only when both keys are present and both values are zero.

## Examples

### Example 1: both totals are zero

Input:

```python
{"ready": 0, "executing": 0}
```

Result:

- `has_explicit_zero_active_jobs` is `True`.
- The Ready summary scraper is skipped.
- The Executing summary scraper is skipped.
- A zero-count dashboard summary is saved.

### Example 2: Ready jobs exist

Input:

```python
{"ready": 5, "executing": 0}
```

Result:

- `has_explicit_zero_active_jobs` is `False`.
- The combined summary scraper runs.
- Per-queue details are collected.

### Example 3: Executing jobs exist

Input:

```python
{"ready": 0, "executing": 2}
```

Result:

- The fast path is not used.
- The combined summary scraper runs.

### Example 4: a count is missing

Input:

```python
{"ready": 0}
```

Result:

- The `executing` key is missing.
- Zero active jobs are not fully confirmed.
- The combined summary scraper runs as the safe fallback.

### Example 5: failed jobs exist but active jobs do not

Input:

```python
{"ready": 0, "executing": 0, "failed_approx": 3}
```

Result:

- The two active-job summary scrapers are skipped.
- Failed-job information collected by the main WVS scraper is still preserved.
- The optimization concerns only Ready and Executing details.

## Regression test

The behavior is covered in:

```text
tests/test_wvs_jobs_sequence.py
```

The test is named:

```python
test_zero_ready_and_executing_skip_both_summary_scrapers
```

### What the test does

The test replaces the live main scraper with controlled sample data:

```python
{
    "ready": 0,
    "executing": 0,
    "failed_approx": 3,
}
```

It then replaces the combined summary scraper with a function that immediately fails the test if called:

```python
def unexpected_summary_scrape(**_options):
    raise AssertionError("Ready/Executing summary scrapers must be skipped")
```

This is a strong test because it does not merely inspect the final zero values. It proves that the unwanted scraper call never happens.

The test also confirms that the returned data remains valid:

```python
assert result["wvs_grid_counts"] == {"ready": 0, "executing": 0}
```

and that the configured queue still appears with zero values:

```python
assert result["wvs_queue_summary"] == [
    {"queue_name": "OFFICEQUEUE", "ready_jobs": 0, "executing_jobs": 0}
]
```

The existing nonzero-path test was also run. This verifies that the combined summary scraper still runs when active jobs exist.

## Validation performed

The two focused orchestration tests passed:

```text
2 passed
```

The changed Python module also passed compilation and whitespace/diff validation.

## Benefits

- Avoids opening an unnecessary WVS Job Summary browser page.
- Avoids unnecessary filter changes and per-queue searches.
- Reduces the duration of WVS automation cycles with no active jobs.
- Preserves dashboard and history output in the expected format.
- Preserves the existing full collection behavior whenever active jobs might exist.
- Does not remove or alter failed-job information from the first scraper.

## Troubleshooting checklist

If the detailed summary scrapers still run when the dashboard shows zero jobs, check the following:

1. Confirm that the main scraper returned both `ready` and `executing` keys.
2. Confirm that both values are numeric zero or can be converted to integer zero.
3. Confirm that `scrape_wvs_jobs_sequence` is the workflow entry point being used.
4. Confirm that the deployed version contains `has_explicit_zero_active_jobs`.
5. Check logs for an earlier main-scraper error that may have caused counts to be missing.

If one count is missing, the summary scraper running is expected and is the safer behavior.

## Maintenance guidance

When changing this workflow in the future:

- Do not treat a missing count as zero.
- Keep the fast-path result in the same dictionary format as a normal scraper result.
- Keep saving a summary so dashboard readers receive current zero values instead of stale older values.
- Retain tests for both branches: the zero fast path and the normal nonzero path.
- If the structure returned by `scrape_wvs_queue_live` changes, update the explicit-zero condition and its regression test together.

## Final outcome

The WVS workflow now uses information it already collected. When Ready and Executing are both explicitly zero, it avoids the two unnecessary detailed scrapers and immediately records a valid zero-active-jobs result.
