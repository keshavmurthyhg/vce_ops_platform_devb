# Command Center Data Collection, Preview Modal, and Export Knowledge Base

## Purpose

This document explains how Command Center (CC) collects data, displays record previews, and exports preview content. It also records the preview-modal issues corrected during the December 2026 maintenance work, including their symptoms, root causes, resolutions, verification, and reusable code-level lessons.

The intended audience is a developer who is new to this repository. No prior knowledge of the CC implementation is assumed.

## Scope

This guide covers:

- collection and normalization of ServiceNow, Azure DevOps, PTC, Outlook, and Windchill records;
- enrichment of a selected record with linked records, incident details, communication history, activity, RCA information, and Windchill references;
- rendering and interaction behavior of the Classic CC preview modal;
- construction of the common preview-export payload;
- generation of HTML, Word, PDF, and Excel preview files;
- the UI defects fixed in this maintenance conversation;
- troubleshooting and regression-testing procedures.

## Key files

| File | Responsibility |
|---|---|
| `command_center/module/unified_queue_service.py` | Loads source data, applies limits, normalizes records, creates active and archived URLs, and supplies linked-record information. |
| `command_center/command_center_routes.py` | Exposes queue, preview-enrichment, and export HTTP endpoints. |
| `command_center/statics/command_center.js` | Opens modals, fetches enrichment data, renders linked records/activity, handles row clicks, builds export payloads, and starts downloads. |
| `command_center/statics/command_center.css` | Controls modal layout, linked-record columns, status badges, archive icons, loading overlay, responsive behavior, and dark mode. |
| `command_center/templates/modals/_tracker_modal.html` | Reusable modal shell for Outlook and tracker-specific previews. |
| `command_center/templates/modals/_case_modal.html` | Reusable modal shell for ServiceNow, PTC, and Azure case previews. |
| `command_center/module/preview_export_service.py` | Converts one normalized preview payload into DOCX, XLSX, standalone HTML, or PDF. |
| `common/utils/links.py` | Builds active and archived source-system URLs. |
| `search/module/notes_parser.py` | Parses tracker work notes and additional comments into structured entries. |

## End-to-end architecture

```text
Source tracker files and collectors
        |
        v
unified_queue_service.get_unified_queue()
        |
        | normalized queue row
        v
GET /api/command-center/work-queue
        |
        v
command_center.js renders the table/board
        |
        | user opens a preview
        v
openTrackerModal() or openQueueDetailModal()
        |
        +--> GET /search/preview
        |
        +--> GET /api/command-center/tracker-preview-links
        |         |
        |         +--> linked records
        |         +--> incident report(s)
        |         +--> communication history
        |         +--> activity and Windchill references
        v
Preview modal DOM
        |
        | user selects HTML, Word, PDF, or Excel
        v
previewExportPayload()
        |
        v
POST /api/command-center/preview-export/<format>
        |
        v
preview_export_service.build_preview_<format>()
        |
        v
downloaded report
```

The important design rule is that the export is built from the preview's normalized data, not by taking a screenshot of the modal. This keeps exports structured, searchable, and usable outside the browser.

## 1. Data collection and normalization

### 1.1 Shared source loaders

`unified_queue_service.py` deliberately reuses Operations Center loaders rather than maintaining a second data-collection implementation:

- ServiceNow incidents: `load_incident_tracker()`
- Azure DevOps bugs: `load_azure_tracker()` through the Azure loader module
- Azure user stories: `load_user_stories_tracker()`
- PTC cases: `load_ptc_tracker()`
- Outlook support mail: `load_support_mails()`
- Windchill integration failures: `load_integration_failures()`

This is a useful beginner lesson: when two screens must show the same business data, reuse the collector and normalize its result. Copying collection rules into a second module makes the screens drift over time.

### 1.2 Common queue-row shape

Every source is converted to a common object similar to:

```json
{
  "source": "SNOW",
  "type": "Incident",
  "id": "INC111262531",
  "url": "<active-record URL>",
  "archive_url": "<archived-record URL>",
  "title": "Problem with drawing check-out",
  "owner": "Assigned engineer",
  "status": "Closed",
  "priority": "3 - Moderate",
  "created": "02-Dec-2026 10:24",
  "created_by": "Reporter"
}
```

Not every source supplies every field. The UI and exports therefore use safe fallbacks such as an empty string or an em dash.

### 1.3 Active and archived ServiceNow links

For incidents, the service supplies two separate destinations:

- `url`: the active ServiceNow incident URL;
- `archive_url`: the archived ServiceNow incident URL from `get_archive_incident_url()`.

These links must remain separate. The main preview row opens `url`, while the circular archive icon next to the incident number opens `archive_url`.

### 1.4 Outlook reference extraction

Outlook messages do not have a tracker number of their own. `_extract_outlook_ref()` searches the subject for:

1. a ServiceNow incident number;
2. a PTC case number;
3. an Azure work-item reference;
4. a short subject snippet as a fallback.

The extracted reference decides which preview can be enriched and which source URL can be created.

### 1.5 Row caps and all-time collection

`get_unified_queue(include_all_history=False)` applies configurable newest-first caps. Passing `include_all_history=True` bypasses those display caps so the browser's All Time filter can receive older records.

When troubleshooting a missing historical item, check the source loader and server-side cap before investigating browser filters. A client-side filter cannot display a record the server never returned.

### 1.6 Daily Outlook de-duplication

`deduplicate_support_mails_daily()` keeps one instance of a support-mail conversation per calendar day. The identity includes the normalized subject and communication author. Reply/forward prefixes are removed before comparison.

## 2. Preview data enrichment

### 2.1 Preview entry points

There are two JavaScript entry paths:

- `openTrackerModal(row)` for support mail and specialized tracker modals;
- `openQueueDetailModal(row)` for ServiceNow, PTC, Azure bug, and Azure story previews.

Both paths display a modal and then enrich it asynchronously where required.

### 2.2 Preview-enrichment endpoint

`GET /api/command-center/tracker-preview-links?source=<source>&number=<number>` is implemented by `tracker_preview_links()` in `command_center_routes.py`.

Its response contains:

```json
{
  "linked_records": [],
  "communication_history": [],
  "incident_report": {},
  "incident_reports": []
}
```

The route performs these steps:

1. Validate that a reference number was supplied.
2. Call `get_tracker_linked_records(source, number)`.
3. Collect the selected incident and every linked incident number without duplicates.
4. Call `get_preview_data()` for each incident.
5. Parse work notes and additional comments with `parse_note_entries()`.
6. Add PTC articles and Azure user stories discovered in incident references.
7. Build Windchill DCN and part-number references, including environment overrides inferred from work notes.
8. Load support-email communication history for all relevant references.
9. Return both the first `incident_report` for backward compatibility and the complete `incident_reports` collection.

### 2.3 Modal sections

Depending on the available data, the modal can show:

- Information fields;
- Linked Records;
- Windchill References;
- Outlook category warning;
- Problem Statement, Root Cause, and Resolution/RCA information;
- Communication History;
- Incident Activity.

Sections are omitted when there is no useful content unless the product behavior intentionally requires an empty section.

## 3. Linked-record interaction model

### 3.1 Five-column layout

Every linked record uses the same five logical columns:

```text
Type | Record number | Environment | Status | Subject
```

The CSS grid is defined in `command_center.css`:

```css
.cc-preview-fields div.cc-preview-linked-record {
    display: grid;
    grid-template-columns: 110px 92px 42px 90px minmax(120px, 1fr);
}
```

The record number cell contains both the number and, only for an incident, the archive icon. Because the archive icon is inside the number cell, it does not create a sixth column or wrap to a separate row.

### 3.2 Active-row click behavior

The row is a keyboard-focusable `div` with:

```html
<div
  class="cc-preview-linked-row cc-preview-linked-record"
  data-linked-record-url="..."
  role="link"
  tabindex="0">
</div>
```

The delegated click handler opens the active URL when the user clicks anywhere in the row except an interactive child:

```javascript
const linkedRecord = event.target.closest("[data-linked-record-url]");
if (linkedRecord && !event.target.closest("a, button")) {
    window.open(linkedRecord.dataset.linkedRecordUrl, "_blank", "noopener,noreferrer");
}
```

The keyboard handler provides equivalent Enter/Space behavior. It also excludes anchors and buttons so pressing Enter on the archive icon does not open both URLs.

### 3.3 Archived-incident behavior

Only an incident number receives the archived-record link:

```html
<a class="cc-preview-archive-retry"
   href="<archive URL>"
   target="_blank"
   rel="noopener noreferrer"
   title="Open archived incident">&#8635;</a>
```

`&#8635;` renders the circular arrow used by the existing archived-incident design. The archive link is placed immediately after the incident number inside `.cc-preview-linked-number`.

## 4. Loading behavior

### Problem

The support-email modal became visible before its linked records, incident data, and communication history finished loading. Users could see incomplete content and assume the preview had finished.

### Cause

`openTrackerModal()` populated the fields already present on the queue row, opened the modal, and started a fetch without adding a busy state.

### Resolution

The modal body now receives:

- `aria-busy="true"` for assistive technology;
- a `role="status"` loading overlay;
- removal of both in the promise's `finally()` block.

The request key is checked before removal. This prevents an older request from clearing the loading state of a newer preview opened in the same reusable modal.

### Expected result

The user immediately sees `Loading…` after opening an asynchronously enriched preview. The overlay disappears whether the request succeeds or fails.

### Actual verified result

The loading markup and cleanup execute around the asynchronous support-preview request, and the JavaScript syntax and focused regression tests pass.

## 5. Preview export pipeline

### 5.1 Building the payload in the browser

`previewExportPayload(modal)` reads the rendered modal and creates one normalized payload containing:

- source, number, title, record URL, and accent color;
- primary information fields;
- linked records and their active URLs;
- Windchill references;
- warnings;
- communication and activity cards;
- incident report/RCA data.

After the linked row changed from an anchor to a clickable `div`, the active URL could no longer be read from `record.href`. It is now read from:

```javascript
record.dataset.linkedRecordUrl
```

This small change is essential. Without it, the modal would still navigate correctly, but exported linked records would lose their URLs.

### 5.2 Export endpoint

The modal posts the payload to:

```text
POST /api/command-center/preview-export/docx
POST /api/command-center/preview-export/pdf
POST /api/command-center/preview-export/html
POST /api/command-center/preview-export/xlsx
```

`preview_export()` validates the format and requires at least a preview number or title. It chooses the corresponding builder and returns a timestamped download with the correct MIME type.

### 5.3 Format builders

`preview_export_service.py` provides:

- `build_preview_docx(payload)` — Word document with headings, tables, status styling, and hyperlinks;
- `build_preview_xlsx(payload)` — workbook with formatted cells and clickable links;
- `build_preview_html(payload)` — standalone interactive report with embedded Word, PDF, and Excel downloads;
- `build_preview_pdf(payload)` — printable PDF using ReportLab tables, paragraphs, colors, and hyperlinks.

The builders should consume the same semantic payload. Format-specific code should control presentation, not redefine business rules.

## 6. Issue-by-issue maintenance record

### Fix 1: Replace the angled open arrow for incidents

**Issue:** Linked records displayed an angled external-link arrow. An incident also needed a clear way to open its archived record.

**Cause:** The original row was one anchor ending in `&#8599;`. It represented only the active URL and did not clearly separate active and archived destinations.

**Before:**

```html
<a class="cc-preview-linked-record" href="active-url">
    ...
    <span class="cc-preview-linked-open">&#8599;</span>
</a>
```

**Resolution:** Remove the angled arrow, make the row open the active record, and add the circular archived-record icon only beside ServiceNow incident numbers.

**After:**

```html
<div class="cc-preview-linked-record" data-linked-record-url="active-url">
    <span class="cc-preview-linked-number">
        <strong>INC111262531</strong>
        <a class="cc-preview-archive-retry" href="archive-url">&#8635;</a>
    </span>
</div>
```

**Expected result:** Row click opens the active record. Circular-arrow click opens the archived incident. No angled arrow is shown.

**Actual result:** Implemented with separate navigation paths and accessible labels.

### Fix 2: Make every linked-record row clickable

**Issue:** Users had to target a small arrow/link rather than selecting the record row.

**Cause:** Navigation was tied to a specific anchor presentation.

**Resolution:** Store the active URL in `data-linked-record-url` and use delegated click and keyboard handlers.

**Expected result:** SNOW, PTC, Azure, and reference rows open from any non-interactive area of the row.

**Actual result:** Mouse, Enter, and Space navigation are supported. The archive anchor is excluded to prevent double navigation.

### Fix 3: Archived icon appeared on a new row

**Issue:** The archive icon rendered below the incident row.

**Cause:** The first implementation placed the icon in a separate outer grid column. At the available modal width, that column wrapped visually beneath the main record.

**Resolution:** Move the archive anchor into `.cc-preview-linked-number` next to `<strong>INC…</strong>` and remove the separate archive column/spacer.

**Expected result:** The circular arrow remains directly beside the incident number at normal modal widths.

**Actual result:** The icon occupies an 18-by-18-pixel inline-flex area within the number cell.

### Fix 4: PTC article columns were misaligned

**Issue:** PTC article rows did not line up with SNOW, PTC case, and Azure rows.

**Causes:**

1. Optional subject markup could remove a grid cell.
2. The archive control temporarily added a separate column only for incident rows.
3. Changing the row element from `a` to `div` exposed a broader CSS selector that changed its display mode.

**Resolution:**

- Always render the subject `<span>`, even when its value is empty.
- Keep the archive control inside the record-number cell.
- Use one identical five-column grid for every linked-record type.
- Use a selector specific enough to override the generic modal-field rule.

**Expected result:** Type, number, environment, status, and subject start at the same horizontal positions for every row, including PTC articles.

**Actual result:** All record types use the same grid definition.

### Fix 5: Everything displayed in one vertical column

**Issue:** After replacing the row anchor with a `div`, every value appeared vertically in a single card.

**Cause:** This existing generic rule had greater CSS specificity than `.cc-preview-linked-record`:

```css
.cc-preview-fields div {
    display: flex;
    flex-direction: column;
}
```

Because the old row was an `a`, the rule did not apply. Once the row became a `div`, it won the cascade and changed the row from grid to flex.

**Before (insufficient specificity):**

```css
.cc-preview-linked-record { display: grid; }
```

**After (wins against the generic rule):**

```css
.cc-preview-fields div.cc-preview-linked-record {
    display: grid;
    grid-template-columns: 110px 92px 42px 90px minmax(120px, 1fr);
}
```

**Expected result:** Records display horizontally in five aligned columns.

**Actual result:** The five-column layout was restored; focused UI tests passed.

### Fix 6: Rename Activity to Incident Activity

**Issue:** `Activity` was ambiguous in a modal that can contain email communication and multiple tracker records.

**Resolution:** Rename the section heading, search label, and empty-state message to `Incident Activity`.

**Expected result:** Users can distinguish tracker notes/comments from Communication History.

**Actual result:** The visible heading and related accessibility/search text now use `Incident Activity`.

## 7. Troubleshooting guide

### Symptom: Linked-record fields stack vertically

1. Inspect the row in browser developer tools.
2. Confirm it has `cc-preview-linked-record`.
3. In Computed Styles, inspect `display`.
4. It must be `grid`, not `flex`.
5. Check whether a broader selector such as `.cc-preview-fields div` is winning.
6. Confirm `.cc-preview-fields div.cc-preview-linked-record` is loaded after deployment and not served from stale browser cache.

### Symptom: Archived icon opens the active record too

1. Confirm the icon is an `a` inside the row.
2. Confirm the delegated row handler excludes `event.target.closest("a, button")`.
3. Check the keyboard handler for the same exclusion.
4. Verify the icon's `href` is `archive_url`, not `url`.

### Symptom: Archived icon appears below the incident

1. Confirm the archive anchor is inside `.cc-preview-linked-number`.
2. Confirm `.cc-preview-linked-number` is `inline-flex` with `align-items:center`.
3. Ensure there is no archive-only outer grid column.
4. Check for custom CSS changing the number cell to `display:block`.

### Symptom: PTC article is still misaligned

1. Compare the DOM child count of a PTC article row with a SNOW row.
2. Both must contain type, number, environment, status, and subject cells.
3. Confirm an empty subject still renders an empty subject `<span>`.
4. Confirm every row uses the same grid template.
5. Check that a long type label is not introducing a source-specific style override.

### Symptom: Preview opens with incomplete data and no loading message

1. Confirm the selected record uses the asynchronous enrichment path.
2. Check the Network panel for `/api/command-center/tracker-preview-links`.
3. Confirm the modal body has `aria-busy="true"` during the request.
4. Confirm `[data-preview-loading]` exists until the request settles.
5. Check the request key; a stale response must not update the current modal.
6. Inspect server logs for enrichment exceptions.

### Symptom: Export contains records but their links are missing

1. Inspect `previewExportPayload()` in the browser debugger.
2. Confirm each linked item has `url` populated from `record.dataset.linkedRecordUrl`.
3. Confirm the modal row has `data-linked-record-url`.
4. Inspect the POST request payload.
5. If the payload is correct, inspect the format builder's hyperlink code.

### Symptom: Export omits incident activity or RCA information

1. Confirm the relevant modal sections were rendered before export.
2. Inspect the payload's `blocks`, `incident_report`, and `incident_reports` fields.
3. Confirm the builder consumes the current payload contract.
4. Check whether the section is intentionally skipped to avoid duplicating structured incident-report data.

### Symptom: Old UI remains after deployment

1. Hard-refresh the browser.
2. Verify the served `command_center.js` and `command_center.css` contain the new selectors and markup.
3. Check static-file cache/version configuration.
4. Restart the application only if the deployment method does not reload static assets automatically.

## 8. Verification procedure

### Automated checks

Run JavaScript syntax validation:

```powershell
node --check command_center/statics/command_center.js
```

Run whitespace/error validation:

```powershell
git diff --check -- command_center/statics/command_center.js command_center/statics/command_center.css
```

Run focused UI and archive-link tests:

```powershell
python -m pytest `
  tests/test_search_ui_preview_parity.py `
  tests/test_servicenow_archive_links.py `
  tests/test_command_center_ui.py `
  -q -p no:cacheprovider
```

Run preview-export tests:

```powershell
python -m pytest tests/test_command_center_preview_export.py -q -p no:cacheprovider
```

### Manual validation matrix

| Scenario | Action | Expected result |
|---|---|---|
| Active SNOW record | Click empty area of incident row | Active incident opens in a new tab. |
| Archived SNOW record | Click circular arrow beside incident number | Archived incident opens; active record does not also open. |
| Keyboard active record | Focus row and press Enter or Space | Active record opens. |
| Keyboard archive link | Focus archive icon and press Enter | Only archived incident opens. |
| PTC case/article | Compare against SNOW row | All five columns align. No angled arrow appears. |
| Azure linked record | Click row | Azure record opens from the entire row. |
| Support preview | Open modal while enrichment is slow | Loading overlay appears and later disappears. |
| Activity section | Expand lower modal sections | Heading reads Incident Activity. |
| Word export | Select Word | DOCX downloads with preview fields and links. |
| PDF export | Select PDF | PDF downloads with readable sections and links. |
| Excel export | Select Excel | XLSX downloads with formatted cells and hyperlinks. |
| HTML export | Select HTML | Standalone report opens and embedded downloads work. |

## 9. Beginner code-level lessons

### Lesson 1: HTML element changes can activate unrelated CSS

Changing `<a>` to `<div>` looks small, but selectors such as `.container div` begin matching immediately. Always inspect the computed style after changing an element type.

### Lesson 2: CSS specificity matters more than file order alone

A later rule does not necessarily win if an earlier selector is more specific. Compare:

```css
.cc-preview-fields div          /* class + element */
.cc-preview-linked-record       /* one class only */
```

The first selector is more specific. The corrected selector combines the context, element, and component class.

### Lesson 3: Keep semantic destinations separate

An active record and an archived record are two different actions. One should be the row's primary action; the other should be an explicit nested control with its own label and URL.

### Lesson 4: Avoid nested anchors

HTML does not allow an anchor inside another anchor. Making the whole row an anchor and placing an archive anchor inside it would create invalid markup and unpredictable click behavior. A focusable row container plus a real archive anchor is safer.

### Lesson 5: Preserve keyboard accessibility when replacing anchors

An anchor receives keyboard behavior automatically. A clickable `div` does not. Add `role="link"`, `tabindex="0"`, a useful `aria-label`, and Enter/Space handling.

### Lesson 6: Keep DOM-to-export adapters synchronized

When a linked row stopped being an anchor, `record.href` stopped existing. The export adapter had to switch to `record.dataset.linkedRecordUrl`. Any UI refactor should include a search for code that reads the old DOM shape.

### Lesson 7: Stable grids require stable cells

If a subject is optional, omit its text—not its grid cell. Rendering the empty cell preserves the column position for every row type.

### Lesson 8: Always clear loading state in `finally`

Success-only cleanup leaves a modal permanently busy after a failed request. A `finally()` block runs after success or failure.

### Lesson 9: Guard reusable modals against stale responses

The same modal can be reopened before a previous request completes. A request key prevents late data from the old record overwriting the new record.

### Lesson 10: One payload, many export formats

Normalize once in `previewExportPayload()` and make each builder present that same data. This prevents Word, PDF, HTML, and Excel from disagreeing about which records or sections exist.

## 10. Definition of done for future preview changes

A CC preview change is complete when:

- the source data and URL fields are correct;
- the modal shows a busy state during asynchronous work;
- mouse and keyboard interactions behave consistently;
- active and archived actions do not conflict;
- all linked-record types share the intended alignment;
- the export payload still includes every required value and URL;
- DOCX, PDF, HTML, and XLSX builders remain compatible;
- syntax, diff, focused UI, archive-link, and export tests pass;
- the behavior is manually checked at normal and narrow modal widths;
- dark mode and browser cache behavior are considered.

## Maintenance note

This document describes the current code contract and the UI corrections made during the December 2026 CC preview work. If the preview DOM, payload schema, or export builders change, update this knowledge base in the same change so troubleshooting instructions do not become stale.
