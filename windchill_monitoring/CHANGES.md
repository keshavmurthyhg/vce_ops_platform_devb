# Windchill Monitoring — changes & progress

Working log of everything built while fixing the ONR Document History
tracker, the dashboard's automation-triggering behavior, and adding
centralized automation control. Kept here (in the module folder itself,
unlike the command_center notifications log at the repo root) so the
reasoning behind each fix — especially the ONR scraper's DOM-structure
findings — isn't lost.

## Timeline (2026-08-10)

### 1. ONR Document History scraper — silently captured zero rows every run
Reported as "the page is opening but the information is not captured."
Pulled the debug HTML snapshots the scraper had already been saving on
every failure (`data/debug/onr_doc_no_rows_*.html`) and found two real,
confirmed-against-real-DOM bugs in `onr_doc_history_scraper.py`:

- **Scope matched a decoy.** `_get_version_table_scope()` searched for the
  text "Version History" and climbed up from whatever it found — but that
  text also labels a tab-strip link (not the panel above the grid), and
  climbing from *that* element lands on the tab strip's own tiny layout
  table (e.g. its "Customize" button) long before reaching the real grid.
  **Fix:** target the grid's real, stable container ID directly —
  `#table__version.history.document_TABLE` — same pattern already used for
  the ESI Transaction Admin page's `#esiTxnSearchResultsTree`.
- **Row parsing silently dropped every row.** The header cells aren't real
  `<th>` elements, so the header-map lookup always came back empty and
  every row fell back to guessing columns by position — a guess that broke
  on the real DOM's leading "Org" (`VOE`) column, shifting every field over
  by one and failing the version-cell's sanity check. **Fix:** read each
  `<td>`'s stable `x-grid3-td-<field>` CSS class directly (e.g.
  `x-grid3-td-version`, `x-grid3-td-fileName`) instead of header text or
  cell position — validated by replaying real captured HTML through the
  new parser offline before shipping it.

### 2. Dashboard Card 3 ("ONR Doc Version") removed
Per request — the version number itself isn't operationally useful, only
whether the recurring cache-update job is still alive is (Card 4, "ONR Doc
Cache Update"). Removed the KPI tile, its mini-card, its Settings-tab
widget toggle (`kpi_onr_version`), and the now-unused CSS
(`windchill_monitoring_page2.css`) end to end.

### 3. Cache Update staleness — fixed threshold replaced with a dynamic one
The "ONR Doc Cache Update" card used a static `onr_stale_threshold_hours`
(default 6h) — but this doc's real cadence is 1–4 days between updates
(sometimes longer over a weekend), so a 6h threshold meant the card read
"stale" almost permanently. Replaced with a threshold computed from the
doc's own recent history: every update-to-update gap from the last 30
calendar days, measured in **weekday-only business hours**
(`_onrBusinessMsBetween` — Sat/Sun excluded entirely, since this job never
fires on weekends), and alert only once the current silence exceeds **3×
the median** of those gaps (falling back to the configured floor when
there's not enough history yet).

### 4. Automation triggering on page open / KPI click — root cause found
Reported as "automation triggers when the page opens" and "clicking a KPI
card triggers everything." Root cause: `windchill_monitoring.js` had a
**client-side scheduler** (`startAutoRefresh`/`scheduleTracker`) firing on
every `DOMContentLoaded`, staggering all 7 trackers to auto-run between 5s
and 185s after the page loaded — running **independently alongside** the
server-side `wm_scheduler.py`, which already does the same thing hourly
regardless of whether anyone has the dashboard open. Opening the dashboard
(or clicking a KPI card during that ~3-minute window) looked like
"everything triggers at once" because two uncoordinated automation
sources really were both live. `wmKpiClick()` itself was already correctly
scoped to just the clicked card's own automation — verified, no bug there.

**Fix:** removed the client-side scheduler entirely
(`WM_TRACKER_RUNNERS`, `wmTrackerIsActive`, `WM_TRACKER_INITIAL_STAGGER_MS`,
`scheduleTracker`, `startAutoRefresh`, `collectWorkerAuto` — all dead code
once the caller was gone). Opening/reloading the dashboard now only ever
reads the last-saved history CSVs; it never launches Selenium.

### 5. Server-side scheduler ignored each tracker's individual on/off switch
`wm_scheduler.py`'s hourly `_check_and_run()` only ever checked the single
`automation.master_enabled` flag and ran all 7 steps unconditionally —
turning an individual tracker off (in the module's own Settings tab, or
the new Admin Console below) had no server-side effect at all. Added
`_tracker_active()` (checks per-tracker `enabled` + `paused_until`) and
gated each of the 7 steps behind it, in their existing fixed sequence.
Same fix applied to `operations_center/module/ops_scheduler.py` for its
two server-scheduled collectors (support/failure). `run_now()` (the
explicit manual-override path) deliberately keeps ignoring these flags,
same as it already ignored `master_enabled` — an explicit "run it now"
should still work on a paused environment.

**Defined sequence** (unchanged, now enforced/documented): Transaction
List → WVS Jobs Queue → Worker (Job) Statistics → Cadadmin Checked-Out →
Change Report → Distribution Targets → ONR Document History.

### 6. Admin Console "Automations" page — new, cross-module
Request: list every automation under Windchill Monitoring and Operations
Center in the Admin Console, individually toggleable. New page at
`/admin/automations` (`common/admin_routes.py` + new
`common/templates/admin_automations.html`) listing all 7 WM trackers and
all 5 Ops trackers, in their real execution order, each with its own
on/off toggle plus a module-level master switch. Reads/writes the exact
same `"wm"`/`"ops"` preference stores each module's own Settings tab
already uses (via `common/utils/preferences.py`) — no separate storage, no
sync step; a change from either place shows up in the other immediately.
Linked from `admin_users.html` and `admin_processes.html`.

Also fixed a display bug caught right after shipping: a tracker not yet
present in a module's saved preferences file (e.g. Change Report,
Distribution Targets, ONR Doc History, which predate a few preference-file
saves) showed the wrong default interval in the new page (a flat 60 min
fallback instead of that tracker's real default). `AUTOMATION_MODULES`'
sequence entries now carry each tracker's real default interval alongside
its key/label.

### 7. Launcher app — "Automations" quick-access link added
The Admin Console lives *inside* each running environment
(PROD/DEVA/TEST), but there's also a separate small launcher app
(`c:\Users\a447927\Desktop\vce_ops_platform\`) that starts/stops/restarts
those three environments from the outside and offers "quick access" deep
links per environment (Manage Users, Release Manager, etc.). Added
`"automations": ("/admin/automations", "Automations")` to its
`QUICK_LINKS` whitelist (`app.py`) and a matching icon button next to
"Manage Users" (`templates/index.html`), so the new per-tracker page is
reachable the same way the existing per-module pages already are.

### 8. ONR read still failing after the fix — traced to a missing restart, not a bug
A user-reported failure log after the above fixes shipped was replayed
offline: the exact debug HTML captured at the moment of failure parses
correctly under the fixed code (23/23 rows). This confirms the running
DEVA process was still executing the pre-fix code — this app runs with
`use_reloader=False` (see command_center's own changelog, §21's closing
note), so **every code change here needs a manual restart to take
effect**, the same as every other module in this codebase.

### 9. ONR grid only rendered ~25 of 1825+ rows — added scroll-and-capture
Even once the scope/parsing fix was live, the grid never had enough rows
in the DOM to reach 30 days of history in one read — it's a classic ExtJS
buffered grid that only renders ~23–25 rows at a time
(`.x-grid3-scroller` wraps `.x-grid3-body`, which only ever had that many
`.x-grid3-row` children in the captured DOM, despite the panel reporting
1825+ total objects).

**Fix:** new `_capture_rows_covering_days()` — scrolls the grid's own
internal `.x-grid3-scroller` (`scrollTop = scrollHeight`) and re-reads it,
merging newly-revealed rows (deduped by version) into a running
collection, until either the oldest row captured is ≥30 days old (normal
exit), 3 consecutive scrolls add nothing new (grid exhausted), or a safety
ceiling is hit. Replaced the old fixed `MAX_ROWS_CAPTURED = 30` cap
(which, if left in place, would have kept re-capturing only the first 25
rows on every scroll pass and never made progress) with
`CAPTURE_DAYS_BACK` / `MAX_SCROLL_ATTEMPTS` / `MAX_STALL_SCROLLS` /
`HARD_ROW_CAP`. Also replaced the old blind `time.sleep(3)` before the
first read with `_wait_for_version_rows()` — polls up to 20s for the grid
to actually have parseable rows, since a real captured failure showed the
grid still mid-load ("25 of more than 25 objects", spinner visible)
several seconds after the sub-tab click.

### 10. Cache Update Gaps report — new, on the ONR detail page
Request: report last modified / gap / next-updated for the last 30 days,
ignoring weekends, flagging any gap of 2+ days. New panel on the ONR
Document History detail page ("View All" from the dashboard card):

- A **max-gap** headline stat for the last 30 days.
- A table of every gap ≥ 2 **business** days (weekends excluded from the
  count, so a Friday→Monday gap isn't flagged just for spanning a
  weekend), columns: Last Modified / Gap / Next Updated.

Built from `_onrBuildGapReport()` (reuses `_onrBusinessMsBetween` from
item 3) + `renderOnrGapReport()`, rendered into new `#onrGapMaxStat` /
`#onrGapTable`/`#onrGapBody` elements. Validated against the doc's real
captured timestamps before shipping — correctly flagged the four genuine
≥2-business-day gaps in that sample (including a 7d6h one) while leaving
same-day/next-day gaps alone.

## Current file map

| File | Role |
|---|---|
| `windchill_monitoring/module/onr_doc_history_scraper.py` | Scope fix, class-based row parsing, wait-for-rows polling, scroll-and-capture (items 1, 9) |
| `windchill_monitoring/module/wm_scheduler.py` | Per-tracker `enabled`/`paused_until` gating in `_check_and_run()` (item 5) |
| `windchill_monitoring/windchill_routes.py` | Removed `kpi_onr_version` from `WM_DEFAULTS.dashboard_widgets` (item 2) |
| `windchill_monitoring/templates/windchill_monitoring.html` | Card 3 markup removed; Cache Update Gaps panel markup added (items 2, 10) |
| `windchill_monitoring/statics/windchill_monitoring.js` | Card 3 render logic + dead client scheduler removed; dynamic staleness calc + gap report builder/renderer added (items 2, 3, 4, 10) |
| `windchill_monitoring/statics/windchill_monitoring_page2.css` | Card 3 CSS removed; 3-column Page 2 grid override added |
| `operations_center/module/ops_scheduler.py` | Same per-tracker gating as `wm_scheduler.py`, for support/failure (item 5) |
| `common/admin_routes.py` | New Automations section — registry + 3 routes (item 6) |
| `common/templates/admin_automations.html` | New — Admin Console Automations page (item 6) |
| `common/templates/admin_users.html` | Added link to Automations page |
| `common/templates/admin_processes.html` | Added link to Automations page |
| `c:\Users\a447927\Desktop\vce_ops_platform\app.py` | Separate launcher repo — added `"automations"` to `QUICK_LINKS` (item 7) |
| `c:\Users\a447927\Desktop\vce_ops_platform\templates\index.html` | Separate launcher repo — Automations icon button + help entry (item 7) |

## Scope note

Everything above is **DEVA-only** (`vce_ops_platform_deva`), except item 7
which lives in the separate launcher app
(`c:\Users\a447927\Desktop\vce_ops_platform\`, not one of the three
PROD/DEVA/TEST environment copies). None of this has been synced to PROD
or TEST.

## Known follow-ups

- **Restart DEVA to pick up every fix above** — `use_reloader=False` means
  none of this takes effect until the process is restarted (see item 8).
- Item 9's scroll-and-capture hasn't been observed running against the
  live grid yet (only validated offline against previously-captured HTML)
  — worth watching its first real run's log (`[OnrDoc] Scroll N/40: +X new
  row(s)...`) to confirm the stopping logic behaves as expected before
  trusting it unattended.
- Change Report / Distribution Targets ("the actual filters sometimes
  work but results aren't captured, process closes before results load")
  is a separate, not-yet-fixed timing issue in
  `esi_transaction_admin_scraper.py` — flagged early in this effort,
  deliberately deferred to fix ONR first.
- The Admin Console's Automations page (item 6) only lists WM and
  Operations Center — if a third module ever grows a similar per-tracker
  automation scheduler, add it to `AUTOMATION_MODULES` in
  `common/admin_routes.py`.
