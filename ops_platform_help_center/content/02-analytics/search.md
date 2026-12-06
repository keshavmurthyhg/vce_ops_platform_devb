---
title: Search Module
---

# Search Module

**Category:** Analytics · **URL:** `/search`

Unified cross-tracker search across ServiceNow, Azure DevOps, PTC Windchill, and AOM/VPA Azure user
stories — loaded fresh from local files on each request (no live API calls per search).

![Search Module page — its real default landing state: KPI totals loaded, results table empty until Search is clicked](../../assets/screenshots/search/search.png)

## Workflow

```workflow
1. Filters populate from distinct Status/Priority values and saved user groups
2. Apply source, status, priority, group, date-range, and keyword filters together, then click Search
3. Review results — sortable columns, cross-reference badges, and per-row deep links back to the source system
4. Click anywhere on a result row to open its preview; click the Number link to open the source record directly
5. Optionally save a custom user group, or re-collect users from the source files
6. Download a styled 2-sheet workbook: results + a dashboard sheet with KPIs and a chart
```

**Nothing loads until you click Search** (toolbar button or the Source panel's own Search button) —
the landing view shows the KPI totals only, with an empty results table; this is the module's actual
default state, not a loading delay.

## KPI bar

Four tiles above the results — **Total, Open, Closed, Cancelled** — computed from the full underlying
dataset (server-rendered on page load), independent of whatever filters are currently applied to the
table below.

## Results table

Columns: SL No, Number (linked to the source record, colored dot matches status), Description, Vendor
Ticket, Azure Bug, Azure User Story, PTC Articles, DCN Numbers, Part Numbers, Priority, Status
(colored pill), Created By, Created Date, Assigned To, Resolved Date. Number/Description/Status/
Created Date columns are sortable (click the header); every other column header can be dragged
narrower/wider via its resize handle. Rows can be tinted by source (Settings → Row Highlight).

**Cross-reference badges** show both forward and reverse relationships across SNOW, Azure, PTC, and
AOM. SNOW references are extracted from Work Notes/Additional Comments/Resolution Notes and
materialized into the unified cross-link history so related incidents are also visible from Azure,
PTC, and AOM rows. Each reference is rendered as a clickable chip:

| Column | Badge links to |
|---|---|
| Vendor Ticket | PTC support case (`support.ptc.com`), leading `C` stripped from the ID first |
| Azure Bug | VCEWindchillPLM Azure DevOps work item |
| Azure User Story | VPA Azure DevOps work item, plus an environment badge (PROD/QA/TEST/UAT/DEV/WC13) |
| PTC Articles | `ptc.com` support article |
| DCN Numbers | The mentioned DCN's environment-specific Windchill homepage |
| Part Numbers | The mentioned part's environment-specific Windchill homepage |

DCN/Part badges share their environment-detection and rendering logic with the RCA Report Generator
(`common/utils/wc_badges.py`) — a DCN or part number recognized here is recognized the same way there.

## Ticket Preview

Click anywhere on a table row to open its Command Center-style preview without leaving Search. Link
clicks remain independent: clicking the Number or another relationship badge opens that source record
instead of opening the preview.

The preview contains:

- source badge, record number, and an **Open** link;
- Priority, Status, Created By, Created Date, Assigned To, and Resolved Date;
- aligned linked-record rows for incidents, Azure bugs/user stories, PTC cases/articles, and Windchill references;
- a full-row active-record link for every linked record;
- an archive icon next to an incident number that opens only the archived ServiceNow incident;
- Description and, when available, Problem Statement, Root Cause, and Resolution;
- Incident Activity for SNOW and for Azure/PTC/AOM records that have a linked incident;
- Work Note/Additional Comment labels separated from timestamps, with CET/CEST shown; and
- HTML, Word, PDF, and Excel export actions.

Only one collapsible preview section can be open at a time. Opening a section closes the previous
section and scrolls the selected heading into the visible modal viewport. Search deliberately excludes
email Communication History while sharing the remaining Command Center preview and export behavior.

Preview details are fetched from `/search/preview` and enriched through
`/api/command-center/tracker-preview-links`.

### Multiple linked incidents and RCA

The enrichment response includes every linked incident report. When several incidents are linked—for
example, one Closed incident and another On Hold incident—each closed/resolved incident with RCA data
gets a separately labeled section such as **RCA — INC111314372**. On Hold incidents remain visible in
Linked Records but do not show unavailable RCA content. The same incident-number headings are used in
Search preview, Command Center preview, and HTML, Word, PDF, and Excel exports.

### Preview exports

The export primary table contains only the latest incident, latest Azure bug, and latest PTC case,
including their statuses. Older incidents, bugs, cases, user stories, and articles are placed under
Linked Records. Compound tracker values are split and deduplicated before export. Communication
History is not included in Search exports.

## Global record-number search

The keyword box also accepts exact tracker identifiers. Incident numbers (`INC...`), Azure work-item
IDs, and PTC case numbers (`C...` or their numeric form) are matched globally across normalized source
records and cross-links, so a user can locate a record without first knowing which source contains the
relationship.

## Result-state and sorting behavior

The table no longer renders a centered "No records found" row that could be hidden beyond the
horizontal viewport. The result count is red at zero and green when matches exist. Sortable headers
show only the active ascending or descending arrow instead of a permanent two-headed icon.

## Beginner implementation and troubleshooting guide

This section records the complete change history in the order the issues were discussed. It is intended
for a developer who is new to this repository, Flask, JavaScript, CSS, and report generation.

### How the feature flows through the code

```text
User types a query and clicks Search
        |
        v
POST /search/issues                         search/search_routes.py
        |
        v
filter_issues()                             search/module/search.py
        |
        v
JSON result rows
        |
        v
renderCurrentPage()                         search/statics/search.js
        |
        +---- row click ----> /search/preview
        |                         |
        |                         +----> /api/command-center/tracker-preview-links
        |                                      |
        |                                      v
        |                         linked records + incident report(s)
        |                                      |
        v                                      v
Search table                         shared CC-style preview
                                               |
                                               v
                           /api/command-center/preview-export/<format>
                                               |
                                               v
                         HTML / Word / PDF / Excel report builders
```

The important design rule is that Search does not maintain a second reporting system. Search obtains
linked incident data from Command Center and sends the same structured payload to the shared export
service. Search excludes Communication History, which is the one intentional difference.

### Change 1 — global search by incident, Azure, or PTC number

#### Issue

Search originally treated the query as ordinary text and checked only the selected **Search In** fields.
A user who entered an incident number, Azure work-item number, or PTC case number could receive zero
results when that identifier was stored in a relationship column rather than the description.

#### Cause

The old filter joined the selected description fields and performed one text match. Identifier columns
such as `Number`, `Vendor Ticket`, `Azure Bug`, `Azure User Story`, `PTC Articles`, and `Incidents` were
not consistently included. The top-bar global search is navigation-oriented and does not own the Search
module's normalized tracker dataset, so wiring this behavior into the top bar would have duplicated
filtering and routing logic.

#### Resolution and code changes

The existing Search keyword box was extended in `search/module/search.py`. `filter_issues()` now searches:

- the user-selected text fields for normal keyword queries; and
- normalized identifier and relationship fields for record-number queries.

This keeps source, status, priority, group, and date filters working in the same request. No separate
top-bar result page or API was required.

| Before | After |
| --- | --- |
| `INC...`, Azure IDs, and `C...` case numbers could be missed. | Identifiers match the primary Number and cross-link columns globally. |
| Behavior depended on selected description checkboxes. | Identifier lookup works regardless of the selected text fields. |
| A top-bar implementation risked a second search path. | One Search endpoint remains the source of truth. |

**Expected result:** entering a known primary or linked identifier returns its related rows.

**Actual verified result:** focused identifier tests cover SNOW, Azure, and PTC number matching.

#### Troubleshooting

1. Confirm the identifier exists in the normalized DataFrame returned by `load_data()`.
2. Check whether it is in `Number` or a relationship column.
3. Inspect `filter_issues()` and verify the identifier columns are included.
4. Confirm `/search/issues` returns the row before investigating browser rendering.
5. If reverse links are missing, rebuild or inspect `data/history/unified_search_cross_links.xlsx`.

### Change 2 — empty results, result-count color, and sorting arrows

#### Issue

The table inserted a centered **No records found** row spanning all columns. In a wide table it appeared
outside the initial viewport and was visible only after horizontal scrolling. Sort headers also showed a
permanent two-headed arrow, which did not communicate the active direction.

#### Cause

The empty message lived inside the horizontally scrollable table body. Sorting used a static header
symbol rather than CSS state classes.

#### Resolution and code changes

- `populateSearchTableRows()` in `search/statics/search.js` now leaves the body empty at zero results.
- `updateSummary()` applies `results-count--empty` or `results-count--found`.
- `search/statics/search.css` renders zero in red and a positive count in green.
- Sort logic applies `sort-asc` or `sort-desc`; CSS draws only the relevant single arrowhead.

| Before | After |
| --- | --- |
| Empty-state text was hidden at the horizontal center of a wide table. | The visible result count communicates the empty state. |
| `0 Results` looked the same as a successful search. | Zero is red; one or more results are green. |
| A two-headed arrow was always visible. | Only the active ascending or descending indicator is shown. |

**Expected and actual result:** the user can understand result state and sort direction without horizontal scrolling.

#### Troubleshooting

1. Inspect `#resultsCountLabel` and confirm its state class changes after a search.
2. Check that no JavaScript path writes `No records found` into the table body.
3. Inspect the sorted `<th>` for `sort-asc` or `sort-desc`.
4. If arrows are missing, check the CSS pseudo-elements rather than adding text symbols back to HTML.

### Change 3 — adopt Command Center preview and exports

#### Issue

Search had a smaller, separate preview implementation. It did not provide Command Center sections,
linked records, activity presentation, or all export formats.

#### Cause

The Search preview evolved independently and used different markup and export assumptions. This caused
behavior and styling to drift from Command Center.

#### Resolution and code changes

- Search imports `command_center.css` and renders Command Center-compatible classes.
- `/api/command-center/tracker-preview-links` enriches Search data.
- `/api/command-center/preview-export/<format>` creates HTML, Word, PDF, and Excel output.
- Search intentionally omits `communication_history` from its preview/export payload.

| Before | After |
| --- | --- |
| Search-specific modal with limited content. | Command Center-style sections, fields, linked records, and activity. |
| Limited download behavior. | HTML, Word, PDF, and Excel buttons use the shared exporter. |
| Preview and reports could diverge. | Both consume the same structured incident data. |

**Expected and actual result:** Search preview matches Command Center except for excluded email communication history.

#### Troubleshooting

1. Check `/search/preview` first for the base record.
2. Check `/api/command-center/tracker-preview-links` for linked records and incident reports.
3. Inspect `modal._searchPreviewPayload` before debugging an export builder.
4. Confirm `command_center.css` loads before Search-specific overrides.
5. Do not copy Communication History into Search merely to achieve visual parity.

### Change 4 — linked-record overlap and accordion visibility

#### Issue

Linked-record status and description appeared too close or overlapped. More than one preview section
could remain open, and newly opened content could be outside the visible modal area.

#### Cause

Search markup did not fully match the grid expected by Command Center CSS. Its accordion handler toggled
only the selected section and did not close siblings or reposition the scroll container.

#### Resolution and code changes

- `searchPreviewLinked()` produces the required linked-record columns.
- `collapseOtherSearchPreviewSections()` closes Information and sibling sections.
- `focusSearchPreviewSection()` scrolls the opened heading into view.
- Toggle buttons update `aria-expanded`, arrow direction, and tooltip text.

| Before | After |
| --- | --- |
| Status and description competed for space. | Fixed grid columns keep type, number, environment, status, and description aligned. |
| Two or more sections could be open. | Opening one section closes all others. |
| Opened content could remain below the viewport. | The selected section is scrolled into view. |

**Expected and actual result:** one readable, visible section is open at a time.

#### Troubleshooting

1. Compare the rendered child order with `.cc-preview-linked-record` grid columns.
2. Look for broad rules such as `.cc-preview-fields div` overriding `display:grid`.
3. Confirm the click reaches the shared section-toggle handler only once.
4. Check whether the modal body, rather than the page, is the element being scrolled.

### Change 5 — primary export records versus linked records

#### Issue

Exports could place compound or older incident, Azure, and PTC identifiers in the primary summary.
The requirement was one latest record of each core type, with everything else under Linked Records.

#### Cause

Tracker fields can contain comma-, semicolon-, or newline-separated identifiers. The original exporter
selected the first matching record and did not fully deduplicate the primary record, link block, and
incident-report values.

#### Resolution and code changes

`command_center/module/preview_export_service.py` now:

- splits compound identifier fields with `_split_record_numbers()`;
- normalizes source types such as `AZURE` to `Azure bug`;
- merges duplicate records while retaining richer status and description metadata;
- selects the numerically latest incident, Azure bug, and PTC case in `_primary_records()`; and
- sends every non-primary record to `_secondary_records()`.

A preview opened directly from a PTC/email reference remains anchored to that selected PTC case.

| Before | After |
| --- | --- |
| Multiple PTC values could appear in one primary cell. | Only the latest PTC case and its status appear in primary summary. |
| The first matching incident/bug might win. | Latest core records are selected consistently. |
| Some older records could disappear. | All non-primary records are retained under Linked Records. |

**Expected and actual result:** all four export formats share the same primary/secondary record selection.

#### Troubleshooting

1. Print or test `_records(payload)` to see the normalized list.
2. Check duplicate keys after removing a leading `C` from PTC numbers.
3. Inspect `_primary_records()` independently from the renderer.
4. If a record is missing, determine whether it was merged as a duplicate or excluded before rendering.

### Change 6 — archive placement, activity parity, and table row preview

#### Issue

The archived-incident icon appeared outside the linked row. Azure/PTC/AOM preview activity was missing,
and activity metadata lacked Command Center's separator and timezone. Search still required a small eye
button to open preview.

#### Cause

The archive action was a separate grid item. Activity was read only from the selected record instead of
the linked incident report. The Search result table had a click handler limited to `.preview-btn`.

#### Resolution and code changes

- The archive icon is grouped beside the incident number.
- Activity falls back to `incident_report.additional_comments` and `incident_report.work_notes`.
- `searchPreviewTimestamp()` appends CET or CEST using the same daylight-saving rule as Command Center.
- A bullet separates Work Note/Additional Comment from the timestamp.
- The eye button was removed; clicking a non-interactive part of a result row opens preview.
- Clicking Number, badges, buttons, inputs, or other links keeps its normal action and does not open preview.

| Before | After |
| --- | --- |
| Archive icon sat outside the incident card. | Archive icon sits beside the incident number. |
| Azure/PTC/AOM could have no activity despite a linked incident. | Linked incident activity is shown. |
| `Work note 03-Dec...` lacked clear separation/timezone. | `Work note • 03-Dec... CET/CEST`. |
| Users had to target an eye icon. | The whole Search result row opens preview. |

**Expected and actual result:** activity and row interaction match Command Center conventions.

#### Troubleshooting

1. Confirm the enriched response contains `incident_report.work_notes` and `additional_comments`.
2. If activity is empty, verify a linked `INC...` was discovered.
3. If a Number click also opens preview, inspect the row handler's interactive-element guard.
4. If timezone is absent, check whether the source timestamp already ends in IST/CET/CEST.

### Change 7 — restore horizontal linked-record rows and remove diagonal arrows

#### Issue

After making linked rows clickable, every value appeared vertically in one column. Diagonal open arrows
were redundant. The desired behavior was: click any linked row for its active URL, but click the archive
icon for the archived incident URL.

#### Cause

Changing the linked-record root from an anchor to a `div` allowed the broad Information rule
`.cc-preview-fields div { display:flex; flex-direction:column; }` to override the grid layout.

#### Resolution and code changes

- A more specific Search rule restores `display:grid` and explicit columns.
- Every linked card has `data-search-linked-url`, `role="link"`, and keyboard support.
- The diagonal arrow was removed.
- Clicking the card opens the active URL.
- Clicking `.cc-preview-archive-retry` stops the active-row action and opens the archive URL only.

| Before | After |
| --- | --- |
| Type, number, status, and description stacked vertically. | Values occupy consistent horizontal columns. |
| Diagonal arrow duplicated the row action. | No diagonal arrow; the row itself is the action. |
| Incident active/archive targets were ambiguous. | Row = active incident; archive icon = archived incident. |

**Expected and actual result:** all linked record types align identically and expose clear active/archive actions.

#### Troubleshooting

1. Use browser styles to find which rule supplies `display` to `.cc-preview-linked-record`.
2. Confirm Search's ID-scoped grid rule wins the CSS cascade.
3. Check that the archive anchor remains inside the number cell.
4. Verify archive clicks do not bubble into the linked-row handler.
5. Test Enter and Space on a focused linked row for keyboard access.

### Change 8 — multiple linked incidents and incident-specific RCA

#### Issue

When several incidents were linked—for example, one Closed and one On Hold—the RCA content had no
incident header. Users could not tell which incident supplied the Problem Statement, Root Cause, and
Resolution. Reports had the same ambiguity.

#### Cause

`tracker_preview_links()` stopped after preparing the first incident and returned one
`incident_report` object. Preview and export code therefore assumed one RCA source.

#### Resolution and code changes

- `command_center/command_center_routes.py` collects every unique linked `INC...` and returns
  `incident_reports` while retaining `incident_report` for backward compatibility.
- Search and Command Center render one `RCA — INC<number>` section per eligible incident.
- Only Closed/Resolved incidents with RCA values receive an RCA section.
- `_incident_reports()` accepts the new list and falls back to the legacy single object.
- `_closed_rca_reports()` centralizes eligibility for Word, PDF, HTML, and Excel.

| Before | After |
| --- | --- |
| Only one incident report was prepared. | Every linked incident can contribute structured data. |
| RCA labels did not identify their incident. | Each section is headed `RCA — INC<number>`. |
| On Hold and Closed context could be confused. | On Hold remains linked; only eligible Closed/Resolved RCA is rendered. |
| Reports could not distinguish multiple RCAs. | All export formats use the same incident-specific headings. |

**Expected result:** a Closed incident and an On Hold incident are both visible, but only the Closed
incident's available RCA appears under its own incident-number heading.

**Actual verified result:** Word, PDF, HTML, and Excel tests confirm the Closed incident header/content
and confirm that the On Hold incident's RCA content is absent.

#### Troubleshooting

1. Call `/api/command-center/tracker-preview-links` and inspect both `incident_report` and `incident_reports`.
2. Confirm every expected incident number exists in `linked_records`.
3. Check each report's `status`, `problem`, `analysis`, and `resolution` values.
4. If preview is correct but export is wrong, inspect `_closed_rca_reports(payload)`.
5. If old clients break, confirm the backward-compatible singular `incident_report` is still present.

### Validation and regression coverage

The changes are protected by focused tests:

| Test file | Main coverage |
| --- | --- |
| `tests/test_search_global_identifiers.py` | Global incident/Azure/PTC identifier matching. |
| `tests/test_search_ui_preview_parity.py` | Empty state, count colors, sorting indicators, row clicks, linked-row markup, activity, exports, and RCA payload wiring. |
| `tests/test_command_center_preview_export.py` | Record selection, deduplication, links, archive behavior, activity exclusion rules, and all four export formats including multi-incident RCA. |

Useful local checks:

```powershell
node --check search/statics/search.js
node --check command_center/statics/command_center.js
python -m compileall -q search command_center
python -m pytest tests/test_search_global_identifiers.py tests/test_search_ui_preview_parity.py tests/test_command_center_preview_export.py -q -p no:cacheprovider
git diff --check -- search command_center tests ops_platform_help_center/content/02-analytics/search.md
```

If Windows reports access errors for an old pytest temporary directory, choose a new explicit
`--basetemp` path. That error concerns stale test-folder permissions; it does not by itself mean the
Search implementation failed.

### Beginner debugging checklist

When a new problem is reported, debug one layer at a time:

1. **Data:** Is the value present in the source file and normalized DataFrame?
2. **Search API:** Does `/search/issues` return the expected row and relationship values?
3. **Preview base API:** Does `/search/preview` return the selected record details?
4. **Enrichment API:** Does `tracker-preview-links` return linked records and all incident reports?
5. **Browser state:** Does `renderCommandCenterSearchPreview()` receive the expected object?
6. **Markup:** Are the expected classes and data attributes in the DOM?
7. **CSS:** Which rule wins for `display`, grid columns, overflow, and visibility?
8. **Interaction:** Is the click on the row, a normal link, or the archive link?
9. **Export payload:** Does `_searchPreviewPayload` contain the same information shown in preview?
10. **Renderer:** Does the failure affect one format or the shared normalization step?
11. **Regression test:** Add the smallest test that reproduces the reported behavior before closing the fix.

## Data mapping

`search/module/data_loader.py` column-normalizes each source to lowercase and maps aliases per
source — e.g. SNOW's `number`/`short description`/`incident state`/`opened by` map to
Number/Description/Status/Created By; Azure's `id`/`title`/`release_windchill`/`state` map the same
way; PTC's `case number`/`subject`/`severity` likewise. A 4th source, AOM user stories, is searchable
from `data/AOM_user_stories.csv|xlsx`.

Regex extractors scrape SNOW work-notes/comments/resolution text to auto-populate the cross-reference
columns above (`search/module/wc_badge_extractor.py`, sharing its DCN/Part number logic with the RCA
module via `common/utils/wc_badges.py`). Environment tagging (PROD/QA/TEST/UAT/DEV/WC13) for VPA story
IDs resolves via an AOM lookup table.

## User groups

"Collect Users" re-scans all three trackers' Created By/Assigned To columns and runs a name-cleaning
heuristic (strips emails, `DOMAIN\user` prefixes, system-account patterns, and known group/team/queue
keywords) to extract genuine human names, merging with `data/user_group_mapping.csv` while preserving
any prior group assignments.

## Data sources

`data/Snow.xlsx` · `data/Azure.csv` · `data/Ptc.csv` · optional `data/AOM_user_stories.csv|xlsx` ·
`data/user_group_mapping.csv`

## Icon rail panels

**Source** — toggle which trackers (SNOW/Azure/PTC/AOM) are included in results, and which fields
("Search In": Short Description / Description / Resolution Notes) the keyword box matches against.
![Source rail panel](../../assets/screenshots/search/rail-source.png)

**User Group** — pick or save a named group of users to filter by.
![User Group rail panel](../../assets/screenshots/search/rail-user-group.png)

**Status Filter** — filter by the normalized status/priority values, or a saved user group.
![Status Filter rail panel](../../assets/screenshots/search/rail-status-filter.png)

**Date Filter** — Created Date / Resolved Date, with No Filter / Date Range / By Year / Quick Select
modes.
![Date Filter rail panel](../../assets/screenshots/search/rail-date-filter.png)

**Settings** — per-user display preferences, saved independently of the search filters above:
- **Visible Columns** — show/hide each cross-reference column (Vendor Ticket, Azure Bug, Azure User
  Story, PTC Articles, DCN Numbers, Part Numbers) plus Created By and Resolved Date, individually
- **Row Highlight** — tint each row's background by its source
- **Default Sort** — which column and direction the table opens sorted by

![Settings rail panel](../../assets/screenshots/search/rail-settings.png)

## Clear Workspace

Resets the "Search in" checkboxes to their defaults and clears the status/priority/group filter
selects and the date field/type/start/end — the filter state, not the currently loaded results. See
[UI Nomenclature](../00-overview/ui-nomenclature.html#clear-workspace) for the generic behavior every
module starts from.

## Key files

`search/search_routes.py` · `search/module/data_loader.py` · `search/module/search.py` ·
`search/module/wc_badge_extractor.py` · `common/utils/wc_badges.py` · `search/help/search_help.py`
