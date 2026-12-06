# WVS Queue-Based Ready and Executing Table

## Purpose

This document explains the change made to the WVS Jobs table in Windchill Monitoring.

The table previously displayed individual WVS job and part details. It now displays one row per configured WVS queue, with the number of Ready and Executing jobs in that queue.

This guide is written for beginners and explains the reason for the change, the old and new behavior, the data flow, each code change, validation, and troubleshooting.

## Short summary

The old WVS table showed individual job records with columns such as Job ID, Part Number, Part Name, Version, Context, and User. Ready and Executing job rows could make the table large and difficult to use for queue monitoring.

The updated table answers a simpler operational question:

> Which WVS queues contain Ready or Executing jobs, and how many jobs are in each queue?

The new table contains these columns:

| Column | Meaning |
| --- | --- |
| `#` | Row number. |
| Queue Name | The configured WVS application or queue. |
| Ready Jobs | Jobs waiting to run in that queue. |
| Executing Jobs | Jobs currently running in that queue. |

The raw WVS job records are still retained in JavaScript memory because existing failed-job counts and alert logic use them. They are no longer rendered as part-detail rows in this table.

## Files changed

| File | Responsibility |
| --- | --- |
| `windchill_monitoring/templates/windchill_monitoring.html` | Defines the table title, columns, and column widths. |
| `windchill_monitoring/statics/windchill_monitoring.js` | Renders queue-summary rows and calculates KPI totals. |
| `windchill_monitoring/statics/windchill_monitoring.css` | Aligns and colors the new Ready and Executing count columns. |
| `tests/test_wvs_jobs_sequence.py` | Verifies that the table uses queue-summary fields and no longer renders part-detail fields. |

## Terms used in this document

| Term | Beginner-level meaning |
| --- | --- |
| WVS | Windchill Visualization Services, which processes publishing and visualization work. |
| Queue | A named group of WVS jobs, often associated with an application or processing type. |
| Ready job | A job waiting for processing to begin. |
| Executing job | A job currently being processed. |
| Part details | Information about an individual Windchill object, such as Number, Name, Version, and Context. |
| Queue summary | Aggregated counts for a queue instead of individual job records. |
| Render | Convert data into visible HTML on the browser page. |
| Template | The HTML file that defines the table structure. |
| KPI | A dashboard value, such as total Ready or Executing jobs. |
| Cached data | Data temporarily stored in browser memory for reuse. |

## The issue

The WVS Jobs table was designed like an individual-job report. It showed one row for every harvested WVS job and included the following columns:

- Queue
- Job ID
- Status
- Number
- Name
- Version
- Context
- User

This was not the clearest format for monitoring Ready and Executing workload.

For example, if a queue contained 100 Ready jobs, the page could show many individual part rows when the operator mainly needed to know that the queue had 100 waiting jobs.

The individual rows caused several usability problems:

- Important queue totals were spread across many rows.
- Operators had to interpret job-level details to understand queue load.
- Ready and Executing part information occupied most of the table.
- The table did not match the queue-based summary already used by the Active WVS Jobs dashboard card.
- The visible table and KPI values could appear to represent different levels of detail.

## The existing data already supported the new table

No new backend scraper was required for this UI change.

The WVS API response already includes two different collections:

### Raw job rows

```javascript
wvs_queue
```

These records contain individual job fields, for example:

```json
{
  "queue": "OFFICEQUEUE",
  "job": "12345",
  "status": "READY",
  "number": "PART-001",
  "name": "Example Part",
  "version": "A.1",
  "context": "Product A",
  "user": "user1"
}
```

### Queue-summary rows

```javascript
wvs_queue_summary
```

These records contain aggregated queue counts, for example:

```json
{
  "queue_name": "OFFICEQUEUE",
  "ready_jobs": 12,
  "executing_jobs": 3
}
```

The dashboard card already used the second collection. The change makes the main WVS table use the same queue-summary collection.

## Behavior before the change

The table structure was similar to this:

| # | Queue | Job ID | Status | Number | Name | Ver | Context | User |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | OFFICEQUEUE | 12345 | READY | PART-001 | Example Part | A.1 | Product A | user1 |
| 2 | OFFICEQUEUE | 12346 | READY | PART-002 | Another Part | B.2 | Product A | user2 |
| 3 | CATIAQUEUE | 12347 | EXECUTING | PART-003 | Assembly | C.1 | Product B | user3 |

The JavaScript looped through `wvsQueue`, which contains raw job rows:

```javascript
(wvsQueue || []).forEach((q, idx) => {
    // Build one table row from q.job, q.number, q.name, and other fields.
});
```

## Behavior after the change

The table now looks like this:

| # | Queue Name | Ready Jobs | Executing Jobs |
| --- | --- | --- | --- |
| 1 | OFFICEQUEUE | 12 | 3 |
| 2 | CATIAQUEUE | 7 | 1 |
| 3 | THUMBNAIL | 0 | 2 |

The JavaScript loops through `summaryRows`, which contains one aggregate record per queue:

```javascript
summaryRows.map((row, idx) => {
    // Build one table row from queue_name, ready_jobs, and executing_jobs.
});
```

## Before-and-after workflow

### Before

```text
WVS API response
      |
      v
Read individual wvs_queue job rows
      |
      v
Render one HTML row per job or part
      |
      v
Show Job ID, Status, Number, Name, Version, Context, and User
```

### After

```text
WVS API response
      |
      v
Read wvs_queue_summary rows
      |
      v
Render one HTML row per queue
      |
      v
Show Queue Name, Ready count, and Executing count
```

The raw `wvs_queue` records remain available for existing alert and failed-job calculations, but the main table does not display their part details.

## Comparison

| Area | Before | After |
| --- | --- | --- |
| Row meaning | One row represented an individual job. | One row represents a queue. |
| Main data source | `wvsQueue` | `cachedWvsQueueSummary` |
| Ready workload | Spread across job rows. | Displayed as a numeric queue total. |
| Executing workload | Spread across job rows. | Displayed as a numeric queue total. |
| Part Number and Name | Displayed. | Removed. |
| Job ID and User | Displayed. | Removed. |
| Operational readability | Required scanning many rows. | Queue load is visible directly. |
| KPI source | Summary for dashboard total, raw grid values in some chips. | Queue summary is used consistently when available. |

## HTML template change

The table is defined in:

```text
windchill_monitoring/templates/windchill_monitoring.html
```

### New section title

```html
<span class="section-title">WVS Ready and Executing Jobs by Queue</span>
```

Line-by-line explanation:

- `<span>` creates an inline text container.
- `class="section-title"` applies the existing section-title styling.
- The new text clearly describes the table's purpose.
- The title no longer suggests that the table is a general individual-job listing.

### New column widths

```html
<colgroup>
    <col style="width:8%;"><col style="width:52%;">
    <col style="width:20%;"><col style="width:20%;">
</colgroup>
```

Explanation:

- `<colgroup>` defines widths for the table columns.
- The first column receives `8%` for the row number.
- Queue Name receives `52%` because queue names may be long.
- Ready Jobs receives `20%`.
- Executing Jobs receives `20%`.
- The widths total 100%.

### New table headings

```html
<thead><tr>
    <th>#</th><th>Queue Name</th><th>Ready Jobs</th><th>Executing Jobs</th>
</tr></thead>
```

Explanation:

- `<thead>` identifies the table header area.
- `<tr>` creates one header row.
- Each `<th>` creates a column heading.
- Only the four queue-summary columns remain.

The following old headings were removed:

- Job ID
- Status
- Number
- Name
- Ver
- Context
- User

### Table body placeholder

```html
<tbody id="wvsQueueBody"></tbody>
```

- The table body remains empty in the template.
- JavaScript finds it using the ID `wvsQueueBody`.
- JavaScript then inserts current queue-summary rows into it.

## JavaScript rendering change

The rendering code is in:

```text
windchill_monitoring/statics/windchill_monitoring.js
```

The relevant function is:

```javascript
function renderWvsQueue(wvsQueue, gridCounts, queueSummary)
```

### Preserve raw data and update summary data

```javascript
cachedWvsQueue = wvsQueue || [];
if (Array.isArray(queueSummary)) cachedWvsQueueSummary = queueSummary;
```

Explanation:

- `cachedWvsQueue` still stores raw job rows.
- `wvsQueue || []` uses an empty list if raw rows are missing.
- Raw rows are still needed for failed and successful job counts.
- `Array.isArray(queueSummary)` checks that the summary is a real JavaScript array.
- When valid, it updates `cachedWvsQueueSummary`.

This is why the UI change does not remove raw data from the application. It changes only what the main table displays.

### Find the table body

```javascript
const wvsBody = document.getElementById("wvsQueueBody");
```

- `document.getElementById(...)` searches the HTML page for the matching ID.
- `const` creates a variable that will not be reassigned.
- `wvsBody` refers to the table body where rows will be inserted.

### Select queue-summary rows

```javascript
const summaryRows = cachedWvsQueueSummary || [];
```

- The renderer now uses the cached queue summary.
- If no summary is available, it safely uses an empty array.
- This line is the main data-source change for the table.

### Check that the table exists

```javascript
if (wvsBody) {
```

- The code inside runs only if the browser found the table body.
- This prevents a JavaScript error on pages where that element is absent.

### Choose between data rows and an empty message

```javascript
wvsBody.innerHTML = summaryRows.length
    ? /* build queue rows */
    : /* show an empty message */;
```

- `innerHTML` controls the visible content inside the table body.
- `summaryRows.length` is the number of available queue rows.
- The `? :` syntax is a ternary expression, which is a short form of `if/else`.
- If rows exist, the code builds table rows.
- If no rows exist, the code displays a helpful message.

### Convert every summary object into a table row

```javascript
summaryRows.map((row, idx) => `<tr>
```

- `.map(...)` processes every queue-summary record.
- `row` is the current queue record.
- `idx` is its zero-based position in the array.
- `<tr>` starts an HTML table row.
- The arrow `=>` begins the function that creates HTML for each record.

### Display a human-friendly row number

```javascript
<td>${idx + 1}</td>
```

- JavaScript array positions begin at zero.
- Adding one makes the displayed numbering begin at 1.
- `${...}` inserts a JavaScript value into the HTML template string.

### Display the queue name

```javascript
<td><code>${row.queue_name || "—"}</code></td>
```

- `row.queue_name` reads the queue name from the summary object.
- `|| "—"` shows an em dash if the name is missing or empty.
- `<code>` uses the existing code-style presentation for technical queue names.

### Display the Ready count

```javascript
<td class="wvs-queue-ready">${Number(row.ready_jobs) || 0}</td>
```

- `row.ready_jobs` reads the Ready count.
- `Number(...)` converts strings such as `"12"` into the number `12`.
- `|| 0` uses zero when the value is missing, empty, or not a usable number.
- `wvs-queue-ready` applies the Ready-specific color and weight.

### Display the Executing count

```javascript
<td class="wvs-queue-executing">${Number(row.executing_jobs) || 0}</td>
```

- This is the same pattern as Ready Jobs.
- It reads `executing_jobs` and displays a safe numeric value.
- The Executing-specific CSS class gives the value a different color.

### Combine all generated rows

```javascript
</tr>`).join("")
```

- `</tr>` closes each table row.
- `.map(...)` creates an array of HTML strings.
- `.join("")` combines those strings without commas between them.
- The final HTML is assigned to the table body.

### Empty-state message

```javascript
<tr><td colspan="4" class="wm-empty-msg">
    Queue summary will appear after the WVS automation runs.
</td></tr>
```

- A single row is displayed when no queue summary is available.
- `colspan="4"` makes the message span all four columns.
- The message tells the operator how the table obtains data.

## KPI consistency change

The page already calculates queue-summary totals:

```javascript
const summaryReady = cachedWvsQueueSummary.reduce(
    (sum, row) => sum + (Number(row.ready_jobs) || 0), 0
);

const summaryExecuting = cachedWvsQueueSummary.reduce(
    (sum, row) => sum + (Number(row.executing_jobs) || 0), 0
);
```

Beginner explanation:

- `.reduce(...)` combines many queue values into one total.
- `sum` is the running total.
- `row` is the current queue.
- Each queue's Ready or Executing count is added to the total.
- The final `0` is the starting value.

The code chooses queue-summary totals when a summary exists:

```javascript
const ready = hasSummary ? summaryReady : /* fallback */;
const exec = hasSummary ? summaryExecuting : /* fallback */;
```

The KPI chips now display those same selected values:

```javascript
const readyValue = ready ?? "—";
const executingValue = exec ?? "—";
```

- `??` is the nullish-coalescing operator.
- It uses the em dash only when the value is `null` or `undefined`.
- A real numeric zero remains visible as `0`.

The HTML then uses:

```javascript
${readyValue}
${executingValue}
```

This makes the WVS table, Total KPI, Ready KPI, and Executing KPI use the same queue-summary source whenever it is available.

## What remains unchanged

This was a presentation change, not a removal of backend data.

The following behavior remains:

- The WVS automation still collects the required raw job data.
- `cachedWvsQueue` still stores raw job rows.
- Failed-job counts still examine raw statuses.
- Successful-job counts still examine raw statuses if such rows are present.
- Existing WVS alert logic can continue using raw data.
- The API still returns `wvs_queue` and `wvs_queue_summary`.
- The dashboard Active WVS Jobs card continues using queue-summary data.
- The table can still be exported through its existing table export control.

## CSS changes

The styling is in:

```text
windchill_monitoring/statics/windchill_monitoring.css
```

### Queue-name alignment

```css
#wvsQueueTable thead th:nth-child(2) {
    text-align: left;
}

#wvsQueueTable tbody td:nth-child(2) {
    text-align: left;
}
```

Explanation:

- `#wvsQueueTable` selects the WVS table by ID.
- `thead th:nth-child(2)` selects the second header cell.
- `tbody td:nth-child(2)` selects the second cell in each data row.
- Queue names are left-aligned because text is easier to scan that way.
- Numeric columns retain centered alignment.

Old selectors for the removed Name column were deleted because the table no longer has a sixth column.

### Ready count style

```css
#wvsQueueTable .wvs-queue-ready {
    color: #d97706;
    font-weight: 700;
}
```

- The selector targets Ready count cells inside the WVS table.
- `#d97706` is an amber color associated with waiting work.
- `font-weight: 700` makes the count bold.

### Executing count style

```css
#wvsQueueTable .wvs-queue-executing {
    color: #2563eb;
    font-weight: 700;
}
```

- The selector targets Executing count cells.
- `#2563eb` is a blue color associated with active work.
- The bold weight makes the count easy to identify.

## Example data flow

Suppose the API returns:

```json
{
  "wvs_queue": [
    {"status": "READY", "number": "PART-001"},
    {"status": "JOB FAILED", "number": "PART-002"}
  ],
  "wvs_queue_summary": [
    {"queue_name": "OFFICEQUEUE", "ready_jobs": 12, "executing_jobs": 3},
    {"queue_name": "CATIAQUEUE", "ready_jobs": 7, "executing_jobs": 1}
  ]
}
```

The page handles it as follows:

1. The raw `wvs_queue` list is stored in `cachedWvsQueue`.
2. The summary list is stored in `cachedWvsQueueSummary`.
3. The main table renders two rows: OFFICEQUEUE and CATIAQUEUE.
4. It does not render PART-001 or PART-002 as part-detail rows.
5. Ready total becomes `12 + 7 = 19`.
6. Executing total becomes `3 + 1 = 4`.
7. Total active WVS jobs becomes `19 + 4 = 23`.
8. The raw failed record can still contribute to the Failed KPI or alert logic.

## Empty-summary behavior

When `wvs_queue_summary` is empty, the table does not fall back to displaying raw part rows.

Instead, it displays:

```text
Queue summary will appear after the WVS automation runs.
```

This is intentional. Falling back to raw rows would make the table switch unpredictably between two different meanings:

- Sometimes one row per queue.
- Sometimes one row per job.

Keeping one consistent table meaning avoids operator confusion.

## Regression test

The regression test is:

```python
test_wvs_jobs_table_uses_queue_summary_instead_of_part_details
```

It is located in:

```text
tests/test_wvs_jobs_sequence.py
```

### Template checks

The test isolates the WVS table HTML and confirms that it contains:

- Queue Name
- Ready Jobs
- Executing Jobs

It confirms that the old headings are absent:

- Job ID
- Number
- Name
- Ver
- Context
- User

### JavaScript checks

The test isolates the `renderWvsQueue` function and confirms that it uses:

- `summaryRows.map`
- `row.queue_name`
- `row.ready_jobs`
- `row.executing_jobs`

It also confirms that the renderer no longer uses:

- `q.number`
- `q.name`

These assertions protect the table from accidentally returning to individual part-detail rendering.

## Validation performed

The focused tests passed:

```text
3 passed
```

Additional validation included:

- JavaScript syntax validation with `node --check`.
- Git whitespace and diff validation.
- Manual inspection of the resulting HTML, JavaScript, and CSS structure.

## Benefits

- Operators can understand WVS workload without scanning individual parts.
- Queue pressure is visible directly.
- The main WVS table matches the dashboard's queue-based view.
- Ready and Executing KPI values use the same summary source as the table.
- The table uses fewer columns and is easier to read.
- Raw job information remains available for existing failed-job logic.
- The empty state has one clear and consistent meaning.

## Troubleshooting

### The table shows the empty-summary message

Check the following:

1. Confirm that the WVS automation completed successfully.
2. Confirm that the API response contains `wvs_queue_summary`.
3. Confirm that `wvs_queue_summary` is an array.
4. Confirm that the saved WVS job summary file is current.
5. Check the browser console for a JavaScript error before `renderWvsQueue` completes.

### Queue names appear but all counts are zero

Check:

1. Whether Ready and Executing were actually zero at collection time.
2. Whether the Ready and Executing summary scrapers returned detail rows.
3. Whether `ready_jobs` and `executing_jobs` exist on each summary object.
4. Whether the zero-active-jobs fast path was correctly used because both overall counts were zero.

### KPI values do not match the table

Check:

1. Sum the visible Ready Jobs column.
2. Sum the visible Executing Jobs column.
3. Confirm that `cachedWvsQueueSummary` contains the same rows being rendered.
4. Confirm that the current JavaScript uses `readyValue` and `executingValue` in the KPI chips.
5. Clear the browser cache if an older JavaScript asset is still loaded.

### Part details still appear

Check:

1. Confirm that the deployed template has only four WVS table headings.
2. Confirm that `renderWvsQueue` uses `summaryRows.map`.
3. Confirm that the browser loaded the latest JavaScript bundle.
4. Hard-refresh the page after deployment.

## Maintenance guidance

When modifying this table in the future:

- Keep one row equal to one queue.
- Do not reintroduce part-level fields into this queue-summary table.
- If job details are needed later, place them in a separate dedicated view or modal.
- Keep the table and KPI totals based on the same summary data.
- Preserve raw `wvsQueue` data if failed-job and alert logic still requires it.
- Update the template, renderer, CSS, and regression test together when adding or removing columns.
- Preserve the empty-summary message instead of silently rendering stale or unrelated data.
- Treat numeric zero as a valid result, not as missing data.

## Final outcome

The WVS Jobs table is now a queue-monitoring table rather than an individual part-detail table. It displays Queue Name, Ready Jobs, and Executing Jobs using the existing `wvs_queue_summary` data. The page retains raw job records internally for existing failed-job and alert behavior, while presenting operators with a clearer and more useful view of active WVS workload.
