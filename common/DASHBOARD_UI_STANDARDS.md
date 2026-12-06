# Dashboard UI standards

Use the shared dashboard primitives for every new Ops Center or Windchill Monitoring dashboard, tracker, KPI card, mini card, KPI chip, and table. Do not copy their CSS into a module stylesheet.

## Tables

- Use `ops-table` on the table and place it inside `table-wrapper`.
- Headers use the shared orange (`#f28c38`), white 12 px bold text, and centered alignment.
- Cell text is 11 px and centered by default.
- Narrative columns named `Description`, `Subject`, `Error Message`, `Name`, `Reason`, `Reason for Failure`, `Notes`, or `Comments` are left aligned. Add `dashboard-text-column` explicitly when a differently named field is narrative.
- Every header remains centered, including headers for left-aligned narrative cells.
- Tables scroll vertically only. Reallocate widths and wrap cell content instead of introducing horizontal scrolling.
- Never truncate identifiers/numbers, dates, timestamps, state, or status. Give stable fields a fixed width and allow them to wrap when the viewport is narrow.
- Let ordinary columns size to their content. Reserve fixed/proportional widths for narrative, person-name, date, and timestamp columns; keep serial/index columns compact.
- Use semantic header names. The shared client normalizer uses the header to apply date formatting, person-name cleanup, alignment, and badges.
- Do not add page-specific header colors, font rules, or alignment overrides.

## Dates and names

- Display timestamps as `DD-MMM-YYYY HH:MM CET` (example: `01-Oct-2026 14:05 CET`) and genuine date-only fields as `DD-MMM-YYYY`.
- Python/data preparation must use `common.utils.parsers.format_tracker_datetime` for timestamps and `format_tracker_date` for date-only business fields. Never invent a midnight timestamp for a source that contains no time.
- Person fields must reuse `common.utils.parsers.clean_person_name`. It removes email addresses and bracketed consultant, supplier, numeric, contact, or informational qualifiers while preserving the person's display name.
- Dynamically rendered tracker tables are also normalized by `common/static/js/dashboard_components.js`.

## Badges

- Status, state, category, type, and environment values should be rendered as badges. Prefer the shared `dashboard-badge` plus a semantic modifier: `--success`, `--danger`, `--warning`, `--info`, `--neutral`, or `--env`.
- Do not encode meaning using color alone; always keep the text label.
- Existing interactive badges/links are preserved and should not be wrapped again.

## KPI cards, mini cards, and chips

- KPI cards communicate module-level totals; mini cards show a short actionable preview; KPI chips filter or summarize the current table.
- Put table KPI chips in `ops-section-kpi-bar`, centered in `ops-section-title-row`, with the title left and Dashboard/back action right.
- Use `ops-kpi-chip`, `ops-kpi-chip-val`, and `ops-kpi-chip-lbl`. Give each metric a stable semantic color; Page 2 metrics should remain visually distinct from one another.
- Keep labels short, uppercase, and visible. A chip that filters rows must be keyboard-focusable and expose its active state.
- Cards and mini cards should link to the same underlying tracker and use the same count/filter definition as its table.

## Creation checklist

1. Define the metric and filtering rule once in the data/service layer.
2. Use the shared parser for dates and names before serializing data.
3. Build the title/KPI/action row, then the `table-wrapper` and `ops-table`.
4. Mark only narrative columns for left alignment; center all other headers and values.
5. Badge applicable status/category/environment fields.
6. Verify light and dark themes, empty data, long content, keyboard focus, and internal scrolling.
7. Add tests for parser edge cases and the metric/filter rule. Avoid screenshots as the only verification.
