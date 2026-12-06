# Search Dashboard Layout and Theme Knowledge Guide

This guide documents the Search dashboard UI refinements completed on 6 December 2026. It covers the refresh timestamp placement, timezone label, source colour identity, dark-theme visibility, pagination alignment, and results-table height.

## Purpose

The Search dashboard already displayed KPI cards, a result summary, source counts, pagination controls, and a scrollable results table. Several presentation details made the page harder to scan, especially in the dark theme:

- the last-refreshed timestamp occupied a separate line below the table;
- the timestamp did not state its timezone;
- result and pagination counts had insufficient dark-theme contrast;
- source count colours did not clearly match the table's four row identities;
- pagination arrow glyphs were not centered inside their buttons; and
- the results table stopped too far above the bottom of the viewport;
- table headers and content rows used more vertical space than needed; and
- the table scrollbars were thick and visually heavy while idle.

These changes are presentation-only. Search requests, filtering, sorting, pagination calculations, downloads, and server-side data loading are unchanged.

## Files involved

| File | Responsibility |
| --- | --- |
| `search/templates/search.html` | Places the refresh timestamp and timezone in the right side of the Search toolbar. |
| `search/statics/search.css` | Defines source colours, dark-theme contrast, pagination alignment, toolbar timestamp styling, and results-table height. |
| `common/templates/main.html` | Provides the existing `toolbar_right` block used by the Search template; it was not changed. |

## Refresh timestamp in the toolbar

The old timestamp was rendered after the results table:

```html
<div class="last-refresh">Last refreshed: {{ last_refresh }}</div>
```

It is now rendered through the existing `toolbar_right` template block:

```html
{% block toolbar_right %}
<div class="search-refresh-status"
     role="status"
     aria-label="Data last refreshed {{ last_refresh }} IST">
    <span class="search-refresh-label">Last refreshed:</span>
    <strong>{{ last_refresh }}</strong>
    <span class="search-refresh-timezone">IST</span>
</div>
{% endblock %}
```

Important decisions:

- `last_refresh` continues to come from the existing Search route and data loader.
- The visible timezone label is the compact `IST` requested by the UI design.
- The accessible label includes both the timestamp and timezone.
- The old footer timestamp was removed so the same information is not displayed twice.
- The timestamp uses `white-space: nowrap` to remain a single compact toolbar item.

## Source colour identity

The table uses a distinct background identity for each source:

| Source | Table identity | Light-theme count colour | Dark-theme count colour |
| --- | --- | --- | --- |
| SNOW | Sky blue | `#0369a1` | `#38bdf8` |
| AZURE | Violet | `#6d28d9` | `#c4b5fd` |
| PTC | Yellow | `#a16207` | `#facc15` |
| AOM | Green | `#047857` | `#34d399` |

The source-specific selectors use the existing data attributes:

```css
.source-count-filter[data-source="SNOW"]  { color: #0369a1; }
.source-count-filter[data-source="AZURE"] { color: #6d28d9; }
.source-count-filter[data-source="PTC"]   { color: #a16207; }
.source-count-filter[data-source="AOM"]   { color: #047857; }
```

The dark-theme variants deliberately use brighter values so the identities remain distinct on the navy page background. In particular, PTC remains yellow instead of using the teal number-link colour. This is intentional: the requirement is to match the table row identity, not the link-chip palette.

The same light-theme identity is applied to the source labels and values inside each KPI card through `data-kpi-source`. This keeps the source meaning consistent between KPI cards, result breakdown, and table rows.

When adding another source, update all three presentation areas together:

1. table row identity;
2. KPI source label and value; and
3. result-summary source count in both light and dark themes.

## Dark-theme visibility

The Search stylesheet now contains explicit dark-theme rules for elements that previously inherited low-contrast light-theme colours:

- main Results count;
- empty and found result states;
- source breakdown and separators;
- individual source count filters;
- page range text, such as `1 to 10 of 16`;
- rows-per-page selector;
- pagination buttons, including disabled buttons; and
- toolbar refresh timestamp and IST badge.

The rules are scoped under `[data-theme="dark"]`, matching the shared application theme mechanism. They should remain in the Search stylesheet because they correct Search-specific components rather than global controls.

When troubleshooting dark mode, inspect the computed style rather than only the declared Search rule. Shared theme styles load alongside module styles and can affect inherited foreground and background colours.

## Pagination arrow alignment

The original pagination buttons used the typographic characters `«`, `‹`, `›`, and `»`. Flexbox centered each character's font box, but the visible strokes still appeared offset because fonts assign uneven side bearings and glyph bounds to these characters.

The final implementation replaces the font characters with inline SVG chevrons. Each SVG uses a fixed `16 × 16` view box and symmetric path coordinates. The buttons retain flexbox centering:

```css
.page-btn {
    padding: 0;
    height: 26px;
    min-width: 26px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    line-height: 1;
}
```

The icon styling is:

```css
.page-icon {
    display: block;
    width: 14px;
    height: 14px;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.8;
    stroke-linecap: round;
    stroke-linejoin: round;
    pointer-events: none;
}

.page-icon-double { width: 16px; }
```

Single-chevron icons are 14 pixels wide and double-chevron icons are 16 pixels wide. Both remain centered within the same 26-pixel button boundary. `currentColor` allows enabled, disabled, hover, and dark-theme button colours to apply automatically.

Each button now includes `type="button"`, an `aria-label`, and a matching tooltip. The SVG itself has `aria-hidden="true"`, so assistive technology announces the action rather than trying to interpret the path.

`align-items: center` centers vertically, while `justify-content: center` centers horizontally. Keep the zero padding unless the button width is increased as well. Do not restore font glyphs as a shortcut; their visual alignment varies by operating system and browser font.

The stylesheet contains an earlier general `.page-btn` definition and a later compact-pagination definition. The later compact rule is the effective layout rule because it appears later in the cascade. Pagination layout changes must be made there or consolidated carefully to avoid an earlier rule being overridden.

## Results-table height and uniform outer spacing

Moving the timestamp out of the footer released vertical space. An interim implementation used a fixed `calc(100vh - 275px)` table height plus a separate bottom margin. That made the visible top and bottom gutters dependent on other layout heights and could leave more space below the table than above the dashboard.

The final implementation gives the Search page one uniform 8-pixel inset and uses flex layout for the remaining height:

```css
.page-scroll {
    display: flex;
    flex-direction: column;
    min-height: 0;
    padding: 8px;
    overflow: hidden;
}

.search-results-container {
    flex: 1 1 auto;
    min-height: 0;
    height: auto;
    margin-bottom: 0;
}
```

This creates the same 8-pixel gutter at the top, right, bottom, and left of Search content. The KPI and results-summary rows keep their internal spacing, while the table consumes all remaining vertical space. The table's internal wrapper remains independently scrollable, so large result sets do not expand the page.

`min-height: 0` is required on both flex containers. Without it, the results table may refuse to shrink below its content height and can overflow the page. The Search stylesheet owns this `.page-scroll` override only while the Search module stylesheet is loaded; other modules retain the shared page spacing.

## Compact table header and content rows

The Search table was compacted so more results remain visible without making badges or links difficult to read.

| Element | Previous value | Current value |
| --- | ---: | ---: |
| Header height | `38px` | `28px` |
| Header padding | `8px 10px` | `4px 8px` |
| Header line height | inherited | `16px` |
| Content-row height | `34px` | `28px` |
| Cell padding | `6px 10px` | `3px 8px` |
| Cell line height | `18px` | `16px` |

The final rules remain scoped to `#searchResultsTable` so other application tables keep their existing density. Headers and cells retain `vertical-align: middle` behavior, ellipsis overflow, borders, and sticky-column positioning.

When reducing the rows further, test rows containing environment badges, linked-ticket chips, preview controls, and multi-value cells. Text-only rows are not a sufficient acceptance sample because inline controls can set the practical minimum height.

## Thin interactive scrollbars

Both the horizontal and vertical table scrollbars use the same slim styling:

```css
.table-scroll-wrapper {
    scrollbar-width: thin;
    scrollbar-color: #cbd5e1 transparent;
}

.table-scroll-wrapper::-webkit-scrollbar {
    width: 6px;
    height: 6px;
}

.table-scroll-wrapper::-webkit-scrollbar-track {
    background: transparent;
}

.table-scroll-wrapper::-webkit-scrollbar-thumb {
    background: #cbd5e1;
    border-radius: 10px;
}

.table-scroll-wrapper::-webkit-scrollbar-thumb:hover {
    background: #475569;
}
```

The idle thumb is light and unobtrusive. Hovering directly over it changes it to a darker slate colour. The transparent track prevents a heavy gutter around the results table.

`scrollbar-width` and `scrollbar-color` provide the supported Firefox behavior. The `::-webkit-scrollbar*` rules provide the exact 6-pixel size and hover state in Chromium-based browsers used by the application. Firefox may use its platform-defined thin width and does not expose the same thumb-hover pseudo-element.

## Expected result and acceptance checks

Verify the Search page in both light and dark themes:

1. `Last refreshed:` appears at the right side of the toolbar.
2. The timestamp is followed by an `IST` badge only; the long timezone name is not visible.
3. No refresh timestamp appears below the table.
4. SNOW is sky blue, AZURE is violet, PTC is yellow, and AOM is green.
5. Those four identities are visibly distinct in KPI source rows and the result breakdown.
6. The Results total is readable in the dark theme for both zero and nonzero states.
7. The page-range text and rows-per-page selector are readable in the dark theme.
8. Enabled and disabled pagination buttons remain distinguishable.
9. The SVG First, Previous, Next, and Last icons are centered horizontally and vertically.
10. The Search content has the same 8-pixel outer gutter at the top, right, bottom, and left.
11. The results table expands into all remaining space inside that gutter.
12. The table continues to scroll internally with a large result set.
13. Header and content rows are visibly more compact without clipping badges, links, or text.
14. Horizontal and vertical scrollbars are 6 pixels thick in Chromium-based browsers.
15. Scrollbar thumbs are light while idle and darken when hovered.
16. Source filtering and pagination calculations behave exactly as before.

## Validation performed

The implementation was checked with focused template and stylesheet assertions, Python compilation, and whitespace validation:

```powershell
python -m compileall -q search
git diff --check -- search/templates/search.html search/statics/search.css
```

The focused assertions confirmed:

- the toolbar contains the refresh status and `IST` label;
- the footer timestamp is absent;
- every source has a light and dark colour rule;
- result and pagination contrast rules exist;
- all four pagination buttons contain fixed-size SVG icons and accessible labels;
- pagination buttons use flex centering;
- the Search page uses one 8-pixel outer inset and the results container fills the remaining flex space;
- header and content rows use the compact dimensions; and
- the table wrapper contains thin, light-idle, dark-hover scrollbar rules.

At implementation time these checks passed. The broader `tests/test_search_ui_preview_parity.py` file also contained an unrelated existing failure: it expected `/api/command-center/tracker-preview-links` in `search.js`, but that string was already absent from the current script. This UI work did not change preview endpoint behavior.

## Troubleshooting

### Source colours look too similar

Confirm the computed dark-theme values are the four distinct colours in the table above. Do not reuse the number-link palette for PTC, because its teal link colour conflicts with the table's yellow PTC identity.

Also confirm the element has the expected uppercase attribute, for example:

```html
data-source="PTC"
```

CSS attribute matching is exact for these selectors.

### Source colour changes do not affect KPI cards

The result breakdown uses `data-source`, while KPI rows use `data-kpi-source`. Both selector groups must be updated. A rule for `.source-count-filter` alone will not recolour KPI source rows.

### Pagination arrows are still off-center

Confirm the button contains `svg.page-icon` rather than a font character. Then inspect the later compact `.page-btn` rule and confirm that `display: inline-flex`, both centering properties, and `padding: 0` are active. Verify the SVG width and height have not been overridden by a global `svg` rule.

### Compact rows clip a badge or control

Inspect the clipped child element's computed height, padding, and line height. Prefer reducing that component's excess vertical padding before increasing every table row. If the component genuinely requires more than 28 pixels, increase the shared row height enough to accommodate it and retest ordinary text rows.

### Scrollbars remain thick

Confirm scrolling occurs on `.table-scroll-wrapper`, not another ancestor. In Chromium, verify the `::-webkit-scrollbar` width and height rules are active. In Firefox, the browser controls the exact pixel width for `scrollbar-width: thin`.

### Scrollbar does not darken on hover

The hover selector applies when the pointer is over the scrollbar thumb itself, not merely anywhere over the table. The exact hover effect is available through the WebKit scrollbar pseudo-elements used by Chromium-based browsers; Firefox may retain its platform thumb behavior.

### Outer padding looks uneven

Confirm the Search-specific `.page-scroll` rule has `padding: 8px` and that `.search-results-container` does not add a bottom margin. The table should use flex growth rather than a `calc(100vh - ...)` height. Also check for browser-injected margins or a later theme rule overriding the page padding.

### Table extends past the bottom

Confirm both `.page-scroll` and `.search-results-container` retain `min-height: 0`, and that the page scroll area uses `overflow: hidden`. The inner `.table-scroll-wrapper` should own table scrolling.

### Timestamp wraps or overlaps toolbar controls

Confirm `.search-refresh-status` retains `white-space: nowrap`. At very narrow widths, introduce a responsive toolbar layout rather than hiding the timestamp or removing the timezone.

### Dark-theme page text becomes invisible again

Verify the document root still uses `data-theme="dark"`. If the theme mechanism changes, migrate the Search selectors to the new shared theme contract instead of duplicating selectors for multiple theme systems.

## Maintenance principles

- Keep source identity consistent across the table, KPI cards, and result summary.
- Treat row identity and number-link styling as separate palettes when their semantic colours differ.
- Scope module-specific dark-theme fixes to the Search module.
- Use fixed-view-box SVG icons and layout centering for navigation buttons instead of compensating for font glyph metrics.
- Keep refresh metadata in the toolbar and avoid duplicate footer information.
- Let flex layout allocate the remaining table height instead of maintaining a fixed viewport subtraction.
- Preserve the uniform 8-pixel outer gutter on all four sides.
- Keep compact table rules scoped to `#searchResultsTable` and validate rows containing real badges and controls.
- Style both scrollbar axes together and retain a visible hover state for discoverability.

