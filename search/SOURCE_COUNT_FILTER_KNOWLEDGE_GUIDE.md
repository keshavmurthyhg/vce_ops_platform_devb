# Search Source Count Filter Knowledge Guide

This guide explains the clickable AZURE, SNOW, PTC, and AOM counts below the Search results heading. It is written for developers who are new to HTML, CSS, JavaScript, or this repository.

The feature is a browser-side filter. A search still retrieves all matching rows from the server once. Clicking a source count then filters the rows already stored in the browser, so it does not send another request to the server.

## Feature summary

After a search, the page shows a source breakdown such as:

```text
667 Results
AZURE: 126 | SNOW: 502 | PTC: 24 | AOM: 15
```

Each source count is now a button:

- Click **AZURE: 126** to show only AZURE rows.
- Click **SNOW: 502** to switch to only SNOW rows.
- Click the currently active source again to return to all 667 rows.
- A source with zero results is disabled.
- The active source has a highlighted background.
- The table result count and pagination describe the filtered rows.
- The four source counts continue to describe the complete search result, making it possible to switch to another source.
- Sorting and Download operate on the rows currently shown by the source filter.
- Starting another search, applying a predefined report, or clearing the workspace resets the source filter.

## Files involved

| File | Responsibility |
| --- | --- |
| `search/templates/search.html` | Defines the source count buttons in the page structure. |
| `search/statics/search.css` | Makes the buttons look clickable and highlights the active button. |
| `search/statics/search.js` | Stores the full result set, applies the selected source filter, renders the table, and updates counts and pagination. |

The server route in `search/search_routes.py` did not need to change. The server already returns a `source` value on every result row.

## How it worked before

The source breakdown was plain text in `search.html`:

```html
<div class="results-breakdown">
    AZURE: <span id="azureCount">0</span> |
    SNOW: <span id="snowCount">0</span> |
    PTC: <span id="ptcCount">0</span> |
    AOM: <span id="aomCount">0</span>
</div>
```

JavaScript stored the returned rows in one array:

```javascript
let currentResults = [];
```

That array served two different purposes:

1. It represented everything returned by the search.
2. It represented everything rendered, paginated, sorted, and downloaded.

Because the labels were not buttons and there was no separate full-result array, users could see the source totals but could not use them to filter the table.

## How it works now

### The labels are real buttons

Each label in `search.html` is a semantic HTML button:

```html
<button type="button"
        class="source-count-filter"
        data-source="AZURE"
        aria-pressed="false">
    AZURE: <span id="azureCount">0</span>
</button>
```

Important parts:

- `type="button"` prevents accidental form submission.
- `class="source-count-filter"` connects the button to shared CSS and JavaScript.
- `data-source="AZURE"` tells JavaScript which source the button represents.
- `aria-pressed` tells assistive technology whether this toggle button is active.
- `azureCount` is still the element where JavaScript writes the numeric count.

The same pattern is used for SNOW, PTC, and AOM.

### Full and visible results are stored separately

The global state in `search.js` now contains:

```javascript
let allSearchResults = [];
let currentResults = [];
let activeSourceFilter = "";
```

Each variable has one job:

| Variable | Meaning |
| --- | --- |
| `allSearchResults` | Every row returned by the latest search or predefined report. This is the unfiltered source of truth. |
| `currentResults` | Rows currently available to the table, pagination, sorting, and Download. |
| `activeSourceFilter` | The selected source, such as `"SNOW"`. An empty string means show all sources. |

Keeping the arrays separate is the key design change. Without `allSearchResults`, filtering `currentResults` repeatedly could permanently discard rows. For example, filtering AZURE rows and then trying to filter SNOW rows would find no SNOW rows inside the already-filtered AZURE array.

### A new search resets the filter

When the server returns results, JavaScript performs the equivalent of:

```javascript
allSearchResults = data.results || [];
activeSourceFilter = "";
currentResults = [...allSearchResults];
currentPage = 1;
```

`[...allSearchResults]` creates a new array containing the same row objects. This allows the visible array to be sorted or replaced without directly replacing the full-result array.

### Clicking a count applies or removes the filter

The central function is:

```javascript
function filterResultsBySource(source) {
    activeSourceFilter = activeSourceFilter === source ? "" : source;
    currentResults = activeSourceFilter
        ? allSearchResults.filter(item => item.source === activeSourceFilter)
        : [...allSearchResults];
    currentPage = 1;

    if (_sortKey && _prefSortApplied) applySort();
    renderCurrentPage();
    updateSummary();
}
```

In plain language:

1. If the clicked source is already active, clear the filter. Otherwise, make the clicked source active.
2. Build `currentResults` from the full `allSearchResults` array.
3. Return to page 1 because the filtered result may have fewer pages.
4. Reapply an active preference sort when needed.
5. Render the correct page of table rows.
6. Refresh totals, button states, and accessibility attributes.

The event listener connects every source button to this function:

```javascript
document.querySelectorAll(".source-count-filter").forEach(button => {
    button.addEventListener("click", () =>
        filterResultsBySource(button.dataset.source)
    );
});
```

### Summary counts have two meanings

The large result count uses `currentResults.length`, because it should say how many rows are currently available in the table.

The individual source counts use `allSearchResults`, because they should remain a navigation choice even while one source is selected.

Example:

| Display | Before clicking SNOW | After clicking SNOW |
| --- | ---: | ---: |
| Main result count | 667 | 502 |
| AZURE count | 126 | 126 |
| SNOW count | 502 | 502 |
| PTC count | 24 | 24 |
| AOM count | 15 | 15 |
| Table rows available | All sources | SNOW only |

If the AZURE count changed to zero after selecting SNOW, the user would lose an obvious way to switch directly from SNOW to AZURE. This is why individual counts always use the full result set.

### Styling communicates state

The CSS provides four useful states:

- Default: looks like a compact count label.
- Hover: background and underline indicate it is clickable.
- Keyboard focus: a visible outline supports keyboard navigation.
- Active: a blue background and bold text identify the selected source.
- Disabled: a faded zero-count button cannot be clicked.

The JavaScript adds or removes the `is-active` class and updates `aria-pressed`. Styling and accessibility therefore reflect the same application state.

## Expected result and acceptance checks

Use a search that returns at least two different sources, then verify:

1. The AZURE, SNOW, PTC, and AOM labels are clickable when their count is greater than zero.
2. Clicking a source displays only rows whose `data-source` and result `source` match that source.
3. The main Results number changes to the selected source count.
4. The selected source button is highlighted.
5. The pagination text changes, for example from `1 to 10 of 667` to `1 to 10 of 502`.
6. Filtering while on a later page returns the table to page 1.
7. Clicking another source switches directly to that source.
8. Clicking the active source again restores every row.
9. A zero-count source is disabled.
10. A new search removes the previous active source filter.
11. Clear removes the rows, sets counts to zero, and removes the active state.
12. Download after selecting a source contains only the currently filtered rows.

Keyboard check:

1. Press Tab until a source count has focus.
2. Confirm a visible focus outline appears.
3. Press Enter or Space.
4. Confirm the same filtering behavior as a mouse click.

## Validation performed

The implementation was checked with:

```powershell
node --check search/statics/search.js
python -m pytest tests/test_search_predefined_report.py -q -p no:cacheprovider
git diff --check -- search/templates/search.html search/statics/search.css search/statics/search.js
```

At implementation time, the JavaScript syntax check passed, the existing Search predefined-report tests passed with `2 passed`, and the changed files passed `git diff --check`.

## Troubleshooting

### Counts appear but are not clickable

Check the browser developer tools Elements panel. Each source should be a `button.source-count-filter`, not only a `span`.

Then check that `search.js` loaded without an error. In the Console, look for errors near the event-listener code. A JavaScript error earlier in the file can stop later event listeners from being registered.

Run:

```powershell
node --check search/statics/search.js
```

### Clicking a source shows no rows even though its count is greater than zero

Source matching is exact and case-sensitive:

```javascript
item.source === activeSourceFilter
```

Inspect a result in the browser Network response for `/search/issues`. Expected values are exactly `AZURE`, `SNOW`, `PTC`, or `AOM`. Values such as `Azure`, `SNOW `, or a missing `source` field will not match.

Also verify the button's `data-source` value has the same spelling and capitalization.

### The main count is right but the wrong rows are shown

Confirm `renderCurrentPage()` slices `currentResults`, not `allSearchResults`:

```javascript
const pagedResults = currentResults.slice(start, end);
```

Also confirm `populateSearchTableRows(pagedResults)` receives that sliced array.

### Pagination shows the old total or an empty page

Confirm the filter function sets:

```javascript
currentPage = 1;
renderCurrentPage();
```

`updatePageInfo()` should calculate its total from `currentResults.length`. If it uses `allSearchResults.length`, the page controls will describe the unfiltered data.

### Source counts change to zero after selecting one source

The individual count calculations must use `allSearchResults`, not `currentResults`.

Correct:

```javascript
allSearchResults.filter(x => x.source === "AZURE").length
```

Incorrect:

```javascript
currentResults.filter(x => x.source === "AZURE").length
```

### A new search remains stuck on the previous source

Both regular search and predefined-report success handlers must reset:

```javascript
activeSourceFilter = "";
```

They must also replace `allSearchResults` and rebuild `currentResults`.

### Clear leaves a highlighted button

`clearSearchWorkspace()` must empty both arrays, clear `activeSourceFilter`, and call `updateSummary()`:

```javascript
allSearchResults = [];
currentResults = [];
activeSourceFilter = "";
updateSummary();
```

### Download includes every source instead of the selected source

`downloadResults()` should build its payload from `currentResults`. Do not change it to `allSearchResults` unless the product requirement changes to always download the full search.

### Buttons work in light mode but look wrong in dark mode

Inspect the computed styles for `.source-count-filter`, its hover state, and `.is-active`. Shared theme styles may override `color`, `background`, or outlines. Add theme-specific rules only when the existing CSS variables or inherited colors do not provide sufficient contrast.

### Changes do not appear after deployment

The browser may have cached the previous JavaScript or CSS. Use a hard refresh, confirm the Network panel downloads the latest `search.js` and `search.css`, and check the deployed file contents. If the application adds static asset version parameters, confirm the version changed during deployment.

## Safe extension ideas

Future changes should preserve `allSearchResults` as the unfiltered source of truth. Useful extensions include:

- Add an explicit **ALL** button instead of using a second click to clear the active filter.
- Store the selected source in the URL so a filtered view can be bookmarked.
- Add a small “Showing SNOW only” message beside the Results heading.
- Add a browser-level automated test that clicks every count and checks table rows and pagination.
- Generalize the filter to allow multiple active sources, which would require storing a set of selected sources instead of one string.

When adding multi-select behavior, do not mutate or progressively filter `currentResults`. Always rebuild the visible rows from `allSearchResults`; this keeps switching and clearing filters predictable.

## Beginner learning points

This change demonstrates several reusable front-end concepts:

- Use semantic HTML elements such as `button` when an item performs an action.
- Keep original data separate from derived or filtered data.
- Store the selected UI state explicitly instead of trying to infer it from rendered rows.
- Re-render all dependent UI after state changes: rows, counts, pagination, button styling, and accessibility attributes.
- Reset pagination when a filter can reduce the number of pages.
- Use `data-*` attributes to connect reusable HTML elements to JavaScript values.
- Make mouse, keyboard, and assistive-technology behavior part of the feature, not an afterthought.
- Prefer browser-side filtering when all required rows are already loaded and the dataset is reasonably sized.

The most important pattern is simple: keep one trustworthy full dataset, derive the visible dataset from it, and render the interface from the visible dataset.
