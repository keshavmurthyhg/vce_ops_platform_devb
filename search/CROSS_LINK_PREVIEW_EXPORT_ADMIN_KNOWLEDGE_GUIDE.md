# Shared Cross-link Preview, Tables, Archive Links, and Export

## Purpose

This guide explains the shared cross-link behavior used by Search, Command Center (CC), and Operations Center (OPS). It covers ownership, request flow, admin controls, preview sections, exports, ServiceNow archive links, extension steps, and troubleshooting.

## Architecture at a glance

Search is the single owner of the feature. Other modules are consumers.

```text
Search / Command Center / OPS Center table
                |
                v
     Search cross-link HTTP contract
                |
      +---------+----------+
      |                    |
      v                    v
preview enrichment   preview export builders
      |                    |
      +---------+----------+
                |
                v
 Admin cross-link preferences
```

Canonical code:

- `search/module/cross_link_preview.py` — linked-record and incident enrichment.
- `search/module/cross_link_preferences.py` — defaults, validation, module enablement, section filtering, and export sanitization.
- `search/module/preview_export_service.py` — public Search export API.
- `search/module/preview_export_service_impl.py` — HTML, Word, PDF, and Excel implementations.
- `search/statics/cross_link_preview.js` — reusable OPS table cells and preview client.
- `search/statics/cross_link_preferences.js` — client visibility policy.
- `search/search_routes.py` — canonical HTTP endpoints.

Compatibility only:

- `command_center/module/preview_export_service.py` contains imports only. It must not gain export logic.
- Command Center legacy endpoints remain aliases so old browser sessions and callers do not break.

## Before and after

### Before

- Command Center owned the exporter.
- Search duplicated Command Center modal behavior in `search.js`.
- OPS used a separate, smaller SNOW-only modal.
- Table-number links, preview buttons, and ServiceNow archive retry links were rendered independently.
- There was no single admin switch for module wiring, sections, tables, or formats.
- Hiding a UI section could not guarantee that the same data was absent from an export.

### After

- Search owns enrichment, policy, client helpers, APIs, and every export implementation.
- CC compatibility imports and routes delegate to Search.
- OPS uses `CrossLinkPreview.ticketCell()` for SNOW, Azure, Azure User Story, and PTC rows.
- OPS Support Email rows use the same detailed modal and exports, with communication history disabled.
- ServiceNow numbers expose the active URL and the archive retry URL consistently.
- Admin preferences control the master feature, consumers, displayed/report sections, and formats.
- Export sanitization happens on the server. A hidden section cannot be restored by editing browser HTML or submitting an old payload.

## Request flow step by step

1. A table renders a preview trigger and source link.
2. For SNOW, `archive_url` is supplied by `common.utils.links.get_archive_incident_url()` and displayed beside the active link.
3. The browser calls `GET /api/search/cross-link-preview` with `module`, `source`, `number`, and optionally `communication=0`.
4. `search_routes.cross_link_preview()` loads the current admin policy.
5. The route rejects a disabled consumer with HTTP 403.
6. `build_cross_link_preview()` discovers related SNOW, Azure, PTC, PTC article, Azure User Story, and Windchill references.
7. Incident preview data is normalized, including notes, comments, RCA data, and Windchill environment metadata.
8. `sanitize_preview_result()` removes disabled sections before JSON leaves the server.
9. The modal renders the remaining sections. Client preferences also hide disabled export buttons.
10. Export calls go to `POST /api/search/preview-export/<format>?module=<consumer>`.
11. The server checks module and format enablement, sanitizes the payload again, and only then calls the Search-owned builder.

## Admin preferences

Open **Admin Preferences → Automation & Communication → Cross-link Preview & Export** or go to `/admin/cross-link-preview`.

Preferences are stored in:

```text
data/preferences/search_cross_link_preferences.json
```

### Master switch

`enabled` controls the complete shared feature. When off, canonical preview and export requests return 403. Preview triggers are hidden after client policy loads.

### Module wiring

- `search` — Search results preview and export.
- `command_center` — Command Center preview and export aliases.
- `operations_center` — OPS Support Email, SNOW, Azure, User Story, and PTC previews and exports.

Disabling one consumer does not disable the other consumers.

### Module-specific preview modal sections

- `information` — the primary field table: priority, status, creators, owners, and dates.
- `linked_records` — linked SNOW, Azure, PTC, article, and user-story table.
- `windchill_references` — DCN/part number and environment table.
- `description` — detailed description.
- `rca` — problem statement, root cause, and resolution for closed/resolved incidents.
- `incident_activity` — work notes, additional comments, and resolution activity cards.

Each consumer has its own `preview_sections_by_module` matrix. Disabling a section here changes only that module's interactive modal.

### Module-specific export file sections

The same six section controls are independently available under `export_sections_by_module` for Search, Command Center, and OPS Center. These settings control HTML, Word, PDF, and Excel content without forcing the corresponding modal section off. `sanitize_export_payload()` is the server-side security boundary, so stale or manually submitted browser payloads cannot restore disabled export content.

### Export formats

- `html` — portable interactive HTML.
- `docx` — Word report.
- `pdf` — PDF report.
- `xlsx` — focused Excel workbook.

Disabled buttons are hidden, and direct requests are rejected server-side.

### RCA Generator, Converter, and Bulk RCA Generator

Search's cross-link preview uses `report.module.services.preview_service` to obtain prepared incident RCA fields. Its existing module-specific `rca` switch therefore controls the three RCA narratives inside the Search/CC/OPS cross-link modal and cross-link exports.

The three RCA tools are not cross-link consumers. They are separate controllers that pivot through the same Report engine:

- **RCA Generator** owns `/get-rca-data`, `/update-preview`, and its Word/PDF/ZIP/PPT downloads.
- **Converter** owns its PPT conversion, live preview, RCA document, and PPT creation routes, while reusing Report preview and document renderers.
- **Bulk RCA Generator** owns filtering and ZIP orchestration, while reusing the RCA builder and Report Word/PDF renderers.

For that reason the admin page exposes them individually under **RCA generation tools** rather than pretending that Search's `rca` switch controls all three. Each tool has:

- an enable/controller switch;
- independent `problem`, `root_cause`, and `resolution` preview switches where an interactive preview exists;
- independent export switches that remove the disabled heading, narrative, and assigned images before document generation.

Bulk RCA has no interactive preview, so its preview controls are visibly disabled; only its controller and export section switches are active. Direct generation calls return HTTP 403 when that tool is disabled. The shared renderer enforcement lives in Search's preference module, while the three tool routes only call that policy boundary.

## Communication history rule

Command Center may request support communication history. Search and OPS call the canonical endpoint with `communication=0`; therefore their preview and export payloads do not contain communication history. Incident activity remains independently controlled by the `incident_activity` preference.

## Table behavior and archive links

`CrossLinkPreview.ticketCell(source, number, url, archiveUrl)` produces the shared OPS cell behavior:

- eye/preview action;
- primary source-system link;
- ServiceNow archive retry icon for SNOW;
- consistent accessibility titles and `rel="noopener noreferrer"`.

Server-side link generation remains in `common/utils/links.py`. Do not hard-code a second archive URL format in a consumer module.

## HTML export activity metadata

Activity cards render author, note type, a bullet separator, and timestamp. The separator is an explicit `.cc-preview-note-separator` element containing `&bull;`, matching the on-screen modal and avoiding concatenated text such as `Work note16-Nov-2026 08:46`.

## Adding a new preview section

1. Add a stable key to `SECTION_KEYS`, `DEFAULTS["preview_sections_by_module"]`, and `DEFAULTS["export_sections_by_module"]` in `cross_link_preferences.py`.
2. Add the checkbox and human-readable label to both module-specific matrices in `admin_cross_link_preview.html`.
3. Add the normalized data to `build_cross_link_preview()` or the calling payload.
4. Remove it in both `sanitize_preview_result()` and `sanitize_export_payload()` when disabled.
5. Render it in the shared client or Search/CC renderer.
6. Implement it in all four Search-owned export builders when the section is exportable.
7. Add tests for enabled, disabled, and stale/direct export requests.
8. Update this guide.

Never implement the section in `command_center/module/preview_export_service.py`; that file is a compatibility bridge only.

## Adding a new consumer module

1. Add its key to `MODULE_KEYS` and the default module map.
2. Add an admin checkbox.
3. Pass `module=<key>` to preview and export requests.
4. Include `cross_link_preferences.js` and set `window.CROSS_LINK_CONSUMER` before it loads.
5. Reuse `cross_link_preview.js` or call the canonical endpoint with a module-specific renderer.
6. Confirm access-control classification for the new routes/module.
7. Test disabled module behavior (403 and hidden triggers).

## Adding or removing an export format

1. Update `FORMAT_KEYS` and defaults.
2. Add/remove the admin checkbox.
3. Add/remove the builder in `search/module/preview_export_service.py`.
4. Update MIME type and extension handling in `search_routes.py`.
5. Update client buttons and download handling.
6. Add content, hyperlink, filename, and disabled-format tests.

## Troubleshooting

### Preview button is missing

- Check the master switch and the consumer module switch.
- Inspect `GET /api/search/cross-link-preferences`.
- Confirm `window.CROSS_LINK_CONSUMER` is set before `cross_link_preferences.js`.
- Check the browser console for a preference-loading warning.

### Preview returns 403

- The master switch or consumer module is disabled.
- Confirm the request contains the correct `module` query parameter.
- Re-enable it from the admin page; no restart is required.

### A section appears in the modal but not export, or vice versa

- Verify the key is handled by both sanitizers and in the correct module matrix.
- Confirm the client renderer uses `result.preferences.sections`.
- Check that the export payload block has the correct `kind`.
- Old tabs may show stale buttons, but the server still enforces policy. Refresh after saving preferences.

### An RCA section still appears in one generator

- Confirm you changed the correct tool tab; RCA Generator, Converter, and Bulk RCA have independent matrices.
- Preview and export switches are intentionally independent.
- Bulk RCA has no preview; its disabled preview checkboxes are informational.
- Confirm the route calls `apply_rca_export_values()` before invoking the shared renderer.
- Confirm the Word/PDF renderer receives the `_enabled_sections` marker in its images policy object.

### Export format button is absent

- Check the format toggle.
- Refresh the consumer page after changing preferences.
- A direct request to a disabled format should return 403 with a descriptive JSON error.

### Linked records are empty

- Confirm `linked_records` is enabled.
- Verify source/number normalization and source data availability.
- Test `/api/search/cross-link-preview?module=search&source=SNOW&number=<INC>`.
- Check Search and report-module logs for enrichment failures.

### Archive icon is missing

- The number must be a valid SNOW incident reference.
- Confirm the API row has `archive_url`.
- Use `get_archive_incident_url()` rather than constructing a URL locally.

### Note type and timestamp run together in HTML

- Confirm the generated HTML contains `cc-preview-note-separator` and `&bull;`.
- Ensure the active builder is `search/module/preview_export_service_impl.py`, not an old deployed Command Center copy.

## Verification checklist

- Search, CC, and OPS previews open when enabled.
- Every consumer is independently disableable.
- Each section disappears from both modal data and exports.
- Each format is independently disableable and returns 403 when called directly.
- OPS Support Email excludes communication history.
- SNOW rows contain active and archive links.
- HTML activity metadata displays `type • timestamp`.
- Word, PDF, HTML, and Excel exports retain allowed record hyperlinks.
- Command Center compatibility imports contain no implementation logic.

