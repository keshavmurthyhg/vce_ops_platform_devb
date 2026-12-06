# Six-Consumer Cross-link Preview and Export Knowledge Guide

## Purpose

This document describes the shared cross-link data source, preview policy, and export controls used by the six consumers shown together in **Admin Preferences > Automation & Communication > Cross-link Preview & Export**:

1. Search
2. Command Center
3. OPS Center
4. RCA Generator
5. Converter
6. Bulk RCA Generator

The six buttons are one selector row in the admin page. Selecting a button displays only that consumer's cards. The selector changes which preferences are being edited; it does not move data ownership into the selected consumer.

## Single-source architecture

Search owns the shared implementation and reference collector. The other five modules consume the Search-owned contract or adapter.

```text
                         Admin preferences
                                |
                                v
Source records --> Search cross-link and reference services
                                |
          +---------------------+---------------------+
          |                     |                     |
          v                     v                     v
 Search / CC / OPS       RCA Generator          Converter / Bulk
 preview + export        export adapter          export adapter
```

Canonical ownership:

| File | Responsibility |
| --- | --- |
| `search/module/cross_link_preview.py` | Builds and enriches the shared interactive preview. |
| `search/module/reference_service.py` | Collects and formats RCA references for every consuming module. |
| `search/module/cross_link_preferences.py` | Stores defaults, validates changes, and enforces section and format policy. |
| `search/module/preview_export_service.py` | Public Search-owned export-builder contract. |
| `search/module/preview_export_service_impl.py` | Implements HTML, Word, PDF, and Excel builders. |
| `search/module/rca_cross_link_export.py` | Adapts prepared RCA data to the shared Search export payload. |
| `common/templates/admin_cross_link_preview.html` | Renders the six selectors and their preference cards. |

`report/module/services/references_service.py` is a compatibility import only. Do not restore a second reference collector in Report, Converter, or Bulk.

## Shared reference data

RCA Generator, Converter, and Bulk RCA Generator use `search/module/reference_service.py` for reference extraction. A reference is collected once and can then be used by multiple modules.

Supported reference groups include:

- linked PTC articles;
- linked Azure user stories;
- Windchill DCN references;
- Windchill part references; and
- environment and source context where available.

The Search-owned RCA adapter converts these references into the same `links` and `windchill_references` blocks used by the common export builders.

## Admin page layout

The selector order is:

```text
Search | Command Center | OPS Center | RCA Generator | Converter | Bulk RCA Generator
```

Only the cards area scrolls. The title, shared cross-link switch, Reset, Save, and selector row remain visible. Help is opened from the top-bar Help button.

All card checkboxes appear before their label text. The page uses design-system variables so its content remains readable in Light, Dark, System, Snow, and Windchill themes.

## Controls common to all six consumers

### Master switch

**Shared cross-link** is the platform-wide controller. Turning it off disables the shared feature at the server boundary.

### Shared content sections

The shared section keys are:

| Key | Content |
| --- | --- |
| `information` | Primary record fields such as number, state, ownership, priority, and dates. |
| `linked_records` | Related SNOW, Azure, PTC, article, and user-story records. |
| `windchill_references` | DCN and part references, including environment metadata. |
| `description` | Record description or detailed narrative. |
| `rca` | Problem, root-cause analysis, and resolution content. |
| `incident_activity` | Work notes, comments, and resolution activity. |

### Shared export formats

The common format keys are:

| Key | Output |
| --- | --- |
| `html` | Interactive HTML file. |
| `docx` | Microsoft Word document. |
| `pdf` | PDF document. |
| `xlsx` | Microsoft Excel workbook. |

Preference checks are enforced server-side. Hiding a button in the browser is not the security boundary.

## Consumer 1: Search

Search is both the owner and a consumer of the shared feature.

- Its preview-section matrix controls the Search result modal.
- Its export-section matrix independently controls exported file content.
- It uses the canonical `/api/search/cross-link-preview` and `/api/search/preview-export/<format>` endpoints.
- It can be disabled without disabling the other five consumers.

## Consumer 2: Command Center

Command Center uses the Search-owned preview and export implementation through compatibility routes.

- Its preview and export section matrices are independent of Search and OPS.
- Existing Command Center endpoint aliases remain for compatibility.
- Export implementation must not be added to `command_center/module/preview_export_service.py`.

## Consumer 3: OPS Center

OPS Center uses the common preview for SNOW, Azure, Azure User Story, PTC, and Support Email tracker rows.

- Its preview and export sections are independently configurable.
- Support Email requests omit communication history while retaining independently controlled incident activity.
- ServiceNow rows can expose both the active record link and the archive retry link.

## Consumer 4: RCA Generator

RCA Generator uses the Search-owned reference collector and RCA export adapter.

Its admin cards provide:

- a tool enable switch;
- six shared export-section checkboxes;
- HTML, Word, PDF, and Excel format checkboxes;
- Problem Statement, Root Cause, and Resolution preview controls; and
- separate export controls for those three RCA narratives and their assigned images.

The narrative controls remain separate because they also govern the RCA editor and image placement, which are not generic cross-link sections.

## Consumer 5: Converter

Converter reuses the same Search-owned reference and export contracts while retaining its conversion-specific workflow.

Its admin cards provide:

- a tool enable switch;
- six shared export-section checkboxes;
- per-tool HTML, Word, PDF, and Excel format checkboxes; and
- independent RCA narrative preview and export controls.

Converter-specific PowerPoint conversion and slide-preview behavior remains owned by Converter. Cross-link collection must not be duplicated there.

## Consumer 6: Bulk RCA Generator

Bulk RCA Generator orchestrates multiple incidents while sharing the same reference source and export policy.

Its admin cards provide:

- a tool enable switch;
- six shared export-section checkboxes;
- per-tool HTML, Word, PDF, and Excel format checkboxes; and
- RCA narrative export controls.

Bulk has no interactive RCA editor preview. Its narrative preview checkboxes are disabled, while export and controller preferences remain active. Bulk packaging and failed-item reporting remain owned by the Bulk module.

## Preference structure

Preferences are stored under the `search_cross_link` preference key. The important groups are:

| Preference group | Consumers | Purpose |
| --- | --- | --- |
| `modules` | Search, CC, OPS | Enables each interactive preview consumer. |
| `preview_sections_by_module` | Search, CC, OPS | Controls modal content per consumer. |
| `export_sections_by_module` | Search, CC, OPS | Controls file content per consumer. |
| `exports` | Shared platform policy | Provides the global format gate. |
| `rca_tools` | RCA, Converter, Bulk | Enables each generation tool. |
| `rca_cross_link_sections_by_tool` | RCA, Converter, Bulk | Controls Search-builder content per tool. |
| `rca_exports_by_tool` | RCA, Converter, Bulk | Controls formats independently per tool. |
| `rca_preview_sections_by_tool` | RCA, Converter, Bulk | Controls Problem/Root Cause/Resolution editor visibility where a preview exists. |
| `rca_export_sections_by_tool` | RCA, Converter, Bulk | Removes disabled narratives and their images from output. |

Reset selects every checkbox locally. Save persists the complete preference payload. New requests use the saved policy immediately.

## Enforcement rules

1. A consumer or tool must pass the master and consumer-specific enable checks.
2. A format must pass the global format gate and, for an RCA tool, its per-tool format gate.
3. Search, CC, and OPS preview responses are filtered before JSON leaves the server.
4. Export payloads are sanitized before a builder is called.
5. RCA shared export payloads are filtered with `sanitize_rca_cross_link_payload()` for the selected tool.
6. RCA narrative and image values are filtered separately with the RCA section policy.

## Change rules

When adding a shared section:

1. Add its key to `SECTION_KEYS` and every applicable default matrix.
2. Add its checkbox to both consumer families on the admin page.
3. Add server-side preview and export sanitization.
4. Implement the section in all supported export builders.
5. Add enabled and disabled regression tests.
6. Update this document.

When adding a format:

1. Add it to `FORMAT_KEYS` and both global and per-tool defaults.
2. Register its Search-owned builder, extension, and MIME type.
3. Add the format checkbox and client download action.
4. Enforce direct-request rejection when disabled.
5. Test Search, CC, OPS, RCA Generator, Converter, and Bulk behavior.

## Verification checklist

- All six buttons appear in one selector row.
- Selecting one button hides every other consumer's cards.
- Checkbox controls appear before their text.
- Search, CC, and OPS retain separate preview and export matrices.
- RCA Generator, Converter, and Bulk retain separate shared-section and format matrices.
- The three RCA tools use the Search-owned reference collector.
- Disabled export sections are absent from the generated payload, not merely hidden.
- A disabled format is rejected by the server.
- Bulk has no active interactive-preview controls.
- The cards area scrolls without moving the control row or selectors.
- Text, borders, cards, and headings remain legible in all supported themes.

## Troubleshooting

### A selector shows the wrong cards

Confirm `clearClSelection()` removes the active state from both standard and RCA selectors and panels before activating the requested consumer.

### An RCA reference is missing in every output

Inspect `search/module/reference_service.py` and the prepared incident data. Do not add a local collector to Report, Converter, or Bulk.

### A reference appears in one format but not another

Confirm the adapter emitted the same normalized block and that every Search-owned builder handles that block kind.

### A disabled section still appears

Confirm the request identifies the correct consumer/tool and passes through the applicable server sanitizer. Refresh old browser tabs after saving preferences.

### A format is unavailable

Check the global `exports` gate first, then the selected tool's `rca_exports_by_tool` entry. Both must be enabled.
