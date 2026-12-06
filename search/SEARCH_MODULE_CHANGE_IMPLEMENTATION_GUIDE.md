# Search Module Change Implementation and Troubleshooting Guide

**Audience:** Beginner developers  
**Last updated:** 06 December 2026  
**Scope:** Search, shared Command Center preview, and HTML/Word/PDF/Excel preview exports

## 1. Purpose

This document explains every Search-module change from the recent review conversations. It records:

- the reported issue;
- why it happened;
- the resolution;
- files and functions changed;
- behavior before and after;
- expected and verified results; and
- troubleshooting steps.

The document is deliberately code-oriented but assumes no prior knowledge of Flask, JavaScript, CSS,
or the report builders.

## 2. End-to-end architecture

```text
Search form
   |
   v
POST /search/issues
   |  search/search_routes.py
   v
filter_issues()
   |  search/module/search.py
   v
JSON results
   |
   v
Search table
   |  search/statics/search.js
   |
   +-- row click --> GET /search/preview
                         |
                         +--> GET /api/command-center/tracker-preview-links
                                      |
                                      v
                         linked records + incident report(s)
                                      |
                                      v
                         CC-compatible Search preview
                                      |
                                      v
                 POST /api/command-center/preview-export/<format>
                                      |
                                      v
                         HTML / Word / PDF / Excel
```

Search and Command Center share preview enrichment and export code. Search intentionally excludes
email Communication History.

## 3. Change history by conversation break

### 3.1 Global search by incident, Azure, and PTC number

#### Issue

The Search module supported keywords but could not reliably find a record by incident number, Azure
work-item number, or PTC case number when that value existed in a cross-link column.

#### Cause

The query filter searched only fields selected under **Search In**, such as Short Description,
Description, and Resolution Notes. Relationship fields were not consistently included.

The top-bar search was considered, but it is intended for navigation across modules. It does not own
the normalized Search dataset or the Search page's source/status/date filters.

#### Resolution

The existing Search keyword box was extended. `filter_issues()` in `search/module/search.py` now uses:

- selected text fields for normal keywords; and
- global identifier fields for tracker numbers.

Identifier fields include the primary Number and normalized relationship fields such as Vendor Ticket,
Azure Bug, Azure User Story, PTC Articles, and Incidents.

#### Before and after

| Before | After |
| --- | --- |
| Identifier matching depended on description fields. | Identifiers match primary and linked-record fields. |
| A linked number could return zero results. | Related rows are returned regardless of where the number is stored. |
| A new top-bar search path was being considered. | The existing Search endpoint remains the single source of truth. |

#### Expected result

Entering a known `INC...`, Azure ID, or `C...`/numeric PTC case finds the relevant records while still
respecting the other Search filters.

#### Actual result

Focused tests verify primary and cross-linked identifier matching for SNOW, Azure, and PTC.

#### Troubleshooting

1. Confirm the value exists in the DataFrame returned by `load_data()`.
2. Locate the value in Number or a relationship column.
3. Call `/search/issues` and inspect its JSON before debugging the browser.
4. Inspect `filter_issues()` and its identifier columns.
5. If reverse links are absent, inspect `data/history/unified_search_cross_links.xlsx`.

### 3.2 Empty results, result-count colors, and sorting arrows

#### Issue

The centered **No records found** table row was visible only after scrolling horizontally. The sort
indicator was a two-headed arrow and did not identify ascending versus descending order.

#### Cause

The empty message was inside a very wide scrollable table. Sorting used a permanent text symbol instead
of state-specific CSS.

#### Resolution

- `populateSearchTableRows()` leaves the table body empty at zero results.
- `updateSummary()` adds `results-count--empty` or `results-count--found`.
- CSS renders zero results in red and positive results in green.
- Sort code adds `sort-asc` or `sort-desc`.
- CSS draws only the active arrowhead.

#### Before and after

| Before | After |
| --- | --- |
| Empty text could be outside the viewport. | The visible count communicates the state. |
| Zero and positive counts looked the same. | Zero is red; matches are green. |
| Two-headed arrow was always shown. | One ascending or descending indicator is shown. |

#### Expected and actual result

The result state and direction are understandable without horizontal scrolling. Focused UI tests pass.

#### Troubleshooting

1. Inspect `#resultsCountLabel` for its state class.
2. Ensure no code writes `No records found` into the table body.
3. Inspect the sorted header for `sort-asc` or `sort-desc`.
4. If the arrow is missing, check CSS pseudo-elements before changing HTML.

### 3.3 Command Center preview and export parity

#### Issue

Search had a separate preview with fewer fields, sections, and export options than Command Center.

#### Cause

The two previews evolved independently and their markup and report payloads diverged.

#### Resolution

- Search loads `command_center.css`.
- Search uses `/api/command-center/tracker-preview-links` for enrichment.
- Search uses `/api/command-center/preview-export/<format>` for HTML, Word, PDF, and Excel.
- Search omits Communication History by design.

#### Before and after

| Before | After |
| --- | --- |
| Search-only modal with limited details. | Command Center-compatible sections and styling. |
| Incomplete export choices. | HTML, Word, PDF, and Excel are available. |
| Preview and export rules could differ. | Shared structured payload and builders. |

#### Expected and actual result

Search matches Command Center preview/export behavior except for email history. Regression tests confirm
all four formats.

#### Troubleshooting

1. Check `/search/preview` for base record data.
2. Check `tracker-preview-links` for linked data.
3. Inspect `modal._searchPreviewPayload`.
4. Confirm Command Center CSS loads before Search overrides.
5. Do not add Communication History to Search for visual parity.

### 3.4 Linked-record overlap and accordion behavior

#### Issue

Linked status and description overlapped. Two sections could remain open, and newly opened content was
not brought into the visible modal viewport.

#### Cause

Search markup did not initially match the Command Center grid. Its accordion toggled only the clicked
section and did not close siblings or scroll the modal body.

#### Resolution

- `searchPreviewLinked()` renders the expected linked-record column order.
- `collapseOtherSearchPreviewSections()` closes sibling sections.
- `focusSearchPreviewSection()` scrolls the selected heading into view.
- Toggle state updates its arrow, title, and `aria-expanded` value.

#### Before and after

| Before | After |
| --- | --- |
| Status and description could overlap. | Fixed columns keep all fields aligned. |
| Multiple sections could be open. | Only one section remains open. |
| Open content could remain outside view. | The opened section is brought into view. |

#### Troubleshooting

1. Compare child order with `.cc-preview-linked-record` grid columns.
2. Look for broad CSS selectors overriding `display:grid`.
3. Verify only one toggle listener handles the click.
4. Confirm the modal body, not the document, is scrolled.

### 3.5 Export primary table and linked records

#### Issue

The primary export table could contain multiple or older incidents, Azure bugs, and PTC cases. Other
linked records were not consistently placed in Linked Records.

#### Cause

Tracker fields can contain comma-, semicolon-, or newline-separated values. Data from the selected
record, linked block, and incident report could duplicate the same identifier.

#### Resolution

`command_center/module/preview_export_service.py` now:

- splits compound values with `_split_record_numbers()`;
- normalizes generic source types;
- deduplicates records while preserving richer metadata;
- chooses the latest incident, Azure bug, and PTC case in `_primary_records()`; and
- returns every remaining record from `_secondary_records()`.

A preview opened directly from a PTC/email reference remains anchored to that selected case.

#### Before and after

| Before | After |
| --- | --- |
| Compound PTC values could appear in one cell. | One latest PTC case and status are primary. |
| First matching incident/bug could win. | Latest core records are selected. |
| Some older records could disappear. | All remaining records appear under Linked Records. |

#### Troubleshooting

1. Unit-test `_records(payload)`.
2. Check deduplication after removing a leading PTC `C`.
3. Unit-test `_primary_records()` separately.
4. Determine whether a missing record was merged or excluded.

### 3.6 Archive placement, activity, and Search-table row clicks

#### Issue

The archive icon was outside the incident row. Azure/PTC/AOM previews could miss Incident Activity.
Activity lacked a separator and timezone. Users had to click a small eye icon.

#### Cause

The archive link was a separate grid column. Activity was read only from the selected record, not the
linked incident. The table listener handled only `.preview-btn`.

#### Resolution

- The archive action is placed beside the incident number.
- Activity uses the linked incident report's comments and work notes when necessary.
- `searchPreviewTimestamp()` adds CET/CEST.
- A bullet separates note type and timestamp.
- The eye icon was removed.
- A non-interactive click anywhere on a result row opens preview.
- Normal links continue opening their original URLs.

#### Before and after

| Before | After |
| --- | --- |
| Archive action was detached from the number. | Archive icon appears beside the incident number. |
| Non-SNOW preview activity could be empty. | Linked incident activity is shown. |
| Metadata was visually crowded. | `Work note • timestamp CET/CEST`. |
| Preview required the eye button. | The full Search result row opens preview. |

#### Troubleshooting

1. Confirm `incident_report.work_notes` and `additional_comments` exist.
2. Verify the selected record has a linked incident.
3. Inspect the result-row interactive-element guard if links also open preview.
4. Check whether timestamps already include a supported timezone suffix.

### 3.7 Single-column regression and clickable linked rows

#### Issue

After linked rows became clickable, all values stacked into one vertical column. The diagonal arrow was
unnecessary. Incident rows needed separate active and archive actions.

#### Cause

Changing the linked-record root from an anchor to a `div` caused this broad rule to win:

```css
.cc-preview-fields div {
    display: flex;
    flex-direction: column;
}
```

That rule overrode the intended linked-record grid.

#### Resolution

- A more specific Search rule restores the grid and explicit columns.
- Linked cards use `data-search-linked-url`, `role="link"`, and keyboard handling.
- The diagonal arrow was removed.
- Clicking any linked row opens its active URL.
- Clicking the incident archive icon opens only the archived URL.

#### Before and after

| Before | After |
| --- | --- |
| Linked values stacked vertically. | All record types use aligned horizontal columns. |
| Diagonal arrow duplicated the action. | The row itself is clickable. |
| Active versus archive action was unclear. | Incident row = active; archive icon = archived. |

#### Troubleshooting

1. Inspect the computed `display` for `.cc-preview-linked-record`.
2. Confirm the ID-scoped Search grid rule wins the cascade.
3. Ensure the archive link remains inside the number cell.
4. Verify archive clicks do not trigger the row action.
5. Test Enter and Space for keyboard operation.

### 3.8 Multiple incidents and incident-specific RCA

#### Issue

When one linked incident was Closed and another On Hold, RCA sections did not identify which incident
owned the Problem Statement, Root Cause, and Resolution. Reports had the same ambiguity.

#### Cause

`tracker_preview_links()` prepared only the first incident and returned one `incident_report` object.
All preview/export code therefore assumed one RCA source.

#### Resolution

- `command_center/command_center_routes.py` collects every unique linked incident.
- The response includes `incident_reports` and retains singular `incident_report` for compatibility.
- Search and Command Center render `RCA — INC<number>` for each eligible incident.
- Only Closed/Resolved incidents containing RCA data get an RCA section.
- `_incident_reports()` handles list and legacy payloads.
- `_closed_rca_reports()` supplies the same eligible records to HTML, Word, PDF, and Excel.

#### Before and after

| Before | After |
| --- | --- |
| Only one linked incident was prepared. | Every linked incident can be represented. |
| RCA owner was ambiguous. | Every RCA header contains the incident number. |
| Closed and On Hold context could be confused. | Only eligible Closed/Resolved RCA is rendered. |
| Export formats could differ. | All formats use the same RCA selection helper. |

#### Expected result

Both incidents remain visible in Linked Records. The Closed incident's RCA appears under its own
number; the On Hold incident does not show unavailable RCA.

#### Actual result

Automated Word, PDF, HTML, and Excel tests confirm the incident-number header, Closed RCA content, and
absence of On Hold RCA content.

#### Troubleshooting

1. Inspect `incident_reports` in the enrichment response.
2. Confirm each expected `INC...` is present in linked records.
3. Check `status`, `problem`, `analysis`, and `resolution` on every report.
4. If preview works but export fails, unit-test `_closed_rca_reports(payload)`.
5. Confirm singular `incident_report` remains available for older clients.

## 4. Files changed and responsibilities

| File | Responsibility |
| --- | --- |
| `search/module/search.py` | Keyword and global identifier filtering. |
| `search/search_routes.py` | Search and base preview HTTP endpoints. |
| `search/templates/search.html` | Search table, count label, preview modal, and export buttons. |
| `search/statics/search.js` | Results, row clicks, preview rendering, activity, accordion, and export payload. |
| `search/statics/search.css` | Result states, sorting, linked-row grid, and interaction styles. |
| `command_center/command_center_routes.py` | Shared linked-record and multi-incident preview enrichment. |
| `command_center/statics/command_center.js` | Command Center preview, incident RCA, and export payload. |
| `command_center/statics/command_center.css` | Shared preview, linked-record, activity, and RCA styling. |
| `command_center/module/preview_export_service.py` | Shared normalization and HTML/Word/PDF/Excel builders. |

## 5. Validation

| Test file | Coverage |
| --- | --- |
| `tests/test_search_global_identifiers.py` | Global SNOW/Azure/PTC identifier matching. |
| `tests/test_search_ui_preview_parity.py` | Result state, sorting, row clicks, linked rows, activity, exports, and RCA wiring. |
| `tests/test_command_center_preview_export.py` | Deduplication, latest records, links, archives, and all export formats including multi-incident RCA. |

Recommended checks:

```powershell
node --check search/statics/search.js
node --check command_center/statics/command_center.js
python -m compileall -q search command_center
python -m pytest tests/test_search_global_identifiers.py tests/test_search_ui_preview_parity.py tests/test_command_center_preview_export.py -q -p no:cacheprovider
git diff --check -- search command_center tests
```

If Windows rejects an old pytest temporary folder, rerun with a new explicit `--basetemp` directory.
That is a temporary-folder permission problem, not evidence that the feature failed.

## 6. Beginner debugging checklist

Debug one layer at a time:

1. **Source data:** Is the expected value present?
2. **Normalization:** Is it mapped to the expected common column?
3. **Search API:** Does `/search/issues` return the row?
4. **Base preview:** Does `/search/preview` return the selected record?
5. **Enrichment:** Does `tracker-preview-links` return linked records and incident reports?
6. **JavaScript state:** Does the preview renderer receive those values?
7. **DOM:** Are expected classes/data attributes present?
8. **CSS:** Which selector wins for display, grid, overflow, or visibility?
9. **Click target:** Is the event on the row, normal link, or archive link?
10. **Export payload:** Does it contain the same incident reports shown in preview?
11. **Shared builder:** Does one format fail, or does normalization fail for all formats?
12. **Regression test:** Add the smallest automated test that reproduces the issue.

## 7. Definition of done

A future Search preview change is complete only when:

- Search and Command Center behavior remain intentionally aligned;
- normal links and row clicks do not conflict;
- active and archived incident actions remain distinct;
- every linked record is retained in preview or Linked Records export output;
- multi-incident RCA is labeled by incident number;
- Search still excludes Communication History;
- JavaScript and Python syntax checks pass; and
- focused Search and Command Center export tests pass.
