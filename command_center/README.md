# Command Center

A cross-tool rollup dashboard: SNOW incidents, Azure DevOps bugs & user
stories, PTC cases and Outlook support mail combined into one Unified Work
Queue, one Kanban-style Team Command Board, and one KPI strip — plus a
second KPI strip mirroring Windchill Monitoring. It owns no data of its
own; every loader it calls is one Operations Center / Windchill Monitoring
already uses, read fresh on every request.

## Routes

| Route | Purpose |
|---|---|
| `GET /command-center` | The page itself (Dashboard + Team Board tabs) |
| `GET /api/command-center/summary` | KPI strip (row 1) values; triggers `maybe_send_command_center_alert()` in the background (non-blocking) |
| `GET /api/command-center/wm-kpis` | KPI strip (row 2) values, Windchill Monitoring parity; triggers `maybe_send_wm_alert()` in the background |
| `GET /api/command-center/work-queue` | Unified Work Queue rows — each source already row-capped and team-filtered server-side (see Data Limits below); remaining filtering is client-side |
| `GET /api/command-center/board` | Team Command Board, grouped by column (Resolved additionally lookback-limited, manual overrides applied); triggers `maybe_send_support_email_alert()` in the background |
| `POST /api/command-center/board/move` | Manually move/cancel a Team Board card — persists an override that always wins over the live-derived column. `full_control` required |
| `POST /api/command-center/board/move/clear` | Revert a card back to fully automatic bucketing. `full_control` required |
| `GET /api/command-center/preferences` | Current Data Limits preferences (row caps, team roster, per-source Active status words, resolved/blocked/backlog status words, resolved lookback) |
| `POST /api/command-center/preferences` | Save Data Limits preferences — `full_control` on the `command_center` module required |
| `POST /api/command-center/export-report` | Downloads whatever rows the browser posts (its current filtered view) as a styled `.xlsx` |
| `GET /api/help/command-center` | In-app help modal content |

Background alert checks (`/summary`, `/board`, `/wm-kpis`) run on a daemon
thread via `_run_alert_check_async()` rather than blocking the response —
they can call into Outlook COM (`teams_notifier.send_teams_message()`),
which has no bounded latency. Discovered because the Team Board's move/
cancel feature originally re-fetched `/board` after every click; a
blocking alert check there made every move feel like it hung for minutes.
Moves are now applied client-side instead (see Team Command Board below),
but the underlying blocking issue was real and independent of that, so
it's fixed at the route level for all three endpoints.

## File layout

```
command_center/
├── command_center_routes.py         Blueprint + all routes above
├── module/
│   ├── command_center_service.py    KPI strip (row 1) — reuses ops_center_service's
│   │                                 own summary computation for exact parity
│   ├── wm_kpi_service.py            KPI strip (row 2) — reads WM's history CSVs,
│   │                                 never triggers live Selenium automation
│   ├── unified_queue_service.py     Pulls + normalizes all 5 sources (SNOW, ADO,
│   │                                 PTC, Outlook, Windchill PROD failures) into
│   │                                 one row shape, builds clickable source URLs,
│   │                                 applies per-source row caps (Data Limits)
│   ├── workload_service.py          Buckets the unified queue into the Team
│   │                                 Command Board's 4 columns, using the
│   │                                 configurable per-source Active + shared
│   │                                 Resolved/Blocked/Backlog status-word lists,
│   │                                 the Resolved lookback window, and any
│   │                                 manual override (board_override_service.py)
│   ├── board_override_service.py    Persists manual Team Board card moves/
│   │                                 cancels — always wins over the live-derived
│   │                                 column, until changed again
│   └── report_service.py            Builds the downloadable .xlsx (openpyxl,
│                                     styled like gantt/gantt_routes.py's exports)
├── help/
│   └── command_center_help.py       In-app help modal topics
├── templates/command_center.html
└── statics/
    ├── command_center.css
    └── command_center.js            All client-side filtering — the work-queue
                                       API returns everything; source/status/
                                       person/date/KPI filters all run in-browser
```

## Data model

Every row in the Unified Work Queue has this shape:

```
{ source, type, id, url, title, owner, status, priority, created, created_by }
```

Team Board cards (`workload_service.get_team_board()`) carry the same
fields plus three board-specific ones:

```
{ ...above, board_key, cancelled, has_override }
```

- **source**: `SNOW` / `ADO` / `Outlook` / `PTC` / `Windchill`
- **type**: `Incident` / `Bug` / `User Story` / `Support Mail` / `Case` /
  `Integration Failure`
- **id**: the record number. For Outlook (which has no ticket number of its
  own), this is a SNOW/PTC number regex-extracted from the subject line, or
  a short keyword snippet as a last resort. For Windchill, the integration
  failure's Object Number — **not guaranteed unique across time**, the same
  object can fail again later (see `board_key` below).
- **url**: a clickable link to the source system, built from
  `common/utils/links.py`'s `get_url()` — `None` when there's nothing to
  link to (e.g. an Outlook row with only a keyword snippet, or any
  Windchill row — integration failures have no source system link).
- **created** (Work Queue display) / **created_by**: uniformly
  `dd-Mon-YYYY` formatted across all five sources (`formatQueueDate()` in
  `command_center.js`, display-only). The underlying `row.created` value
  used for sorting/filtering/`board_key` stays full-precision for
  Windchill (`YYYY-MM-DD HH:MM:SS`, not shortened to a bare date) — see
  `board_key` below for why. For SNOW, `created_by` is the incident's
  Opened By (falling back to Caller) — the person who logged/reported it,
  which is usually *not* one of the tracked team (that's who it's
  *assigned to*). Because of that, filtering/team-membership logic still
  uses Assigned To for SNOW everywhere it needs a "who" — `created_by` is
  display-only for this source (see `personFieldFor()` in
  `command_center.js`). Windchill rows have no real "who" at all — the
  Team (default) person filter is a no-op for this source.
- **board_key**: `source|type|id|created`, the composite key
  `board_override_service.py` persists manual moves under. Includes
  `created` (not just `source|type|id`) specifically because Windchill's
  `id` isn't unique across time — two separate failures for the same
  object need independent override state, which is also why Windchill's
  `created` is kept full-precision instead of day-only.
- **cancelled** / **has_override**: `true` once a card's been manually
  moved/cancelled (see Team Command Board below); both are always `false`
  for a card still on its automatic, live-derived column.

## KPI parity with Operations Center

Command Center's first KPI row calls
`operations_center.module.ops_center_service.get_operations_dashboard_data()`
directly and reads its `summary` dict, so **the numbers are never
independently computed** — Open Incidents, Azure Bugs, Support Emails,
Integration Failures and PTC Cases are always exactly what Operations
Center's own dashboard shows. Each of these has a precise definition (not
just "not closed"):

| KPI | Ops Center source | Exact rule |
|---|---|---|
| Open Incidents | `active_incidents` | SNOW `Status == "On Hold"` |
| Azure Bugs | `azure_count` | ADO Bug, `Status not in (closed, resolved)` |
| Support Emails | `support_count` | Outlook, `"Action Required" in Categories` |
| Integration Failures | `failure_count` | PROD-environment failures only |
| PTC Cases | `ptc_count` | PTC, `Status in (On Hold, Information Received)` |

Critical Incidents and User Stories have no Operations Center equivalent
and use their own logic. **Clicking a KPI tile applies this exact same
rule** to the Unified Work Queue (bypassing the generic Active/Team
filters, which use a different, looser rule) — so the filtered row count
always matches the tile you clicked.

## Filters (Unified Work Queue)

`/api/command-center/work-queue` already returns rows that are row-capped
and team-filtered server-side (see Data Limits below). On top of that, the
following filters run entirely client-side against whatever that endpoint
returned:

- **Source** buttons — switching sources resets Status/Person back to
  their Active/Team defaults. Only sources with at least one row get a
  button (Windchill's only shows up once there's a PROD integration
  failure on record).
- **Status** — "Active (default)" means **not Resolved** —
  `isActiveStatus()` calls `computeQueueBucket()` (a JS port of
  `workload_service.py`'s `_bucket()`/`_support_mail_bucket()`, kept in
  sync deliberately — see Data Limits) and excludes only the Resolved
  result; Active *and* Blocked both count as "still open" here, since
  Blocked just means waiting on someone else, not done. Outlook's status
  is really its raw comma-separated Categories tag bag (e.g.
  `"Surendra Reddy, Awaiting AOM, Action Required"`), not a clean single
  value, so it's classified by substring match against the same
  Active/Blocked/Resolved word lists the Team Board uses, not exact value.
- **Person** — "Team (default)" matches the Team Roster set in Data Limits
  (see below), the same roster every tracker loader filters to at the
  source. SNOW checks the assignee; every other source checks Created By.
  Windchill rows always pass — that data has no "who" to filter on.
- **Date range** — All Time, rolling presets, specific month/year, or a
  custom range.

The status dropdown's option list itself is scoped to whatever source is
currently selected (no point listing Outlook's tags while viewing PTC).

## Data Limits (Preferences)

Runtime-editable settings behind the gear icon → **Module Settings** →
**🎚️ Data Limits** (visible/editable to admins; the effect is visible to
everyone). Stored via the shared `common/utils/preferences.py` helper in
`data/preferences/command_center_preferences.json`, deep-merged onto
`unified_queue_service.py`'s `CC_DEFAULTS` so old/partial preference files
never break on a schema change. No restart required — every loader and the
Team Board read the file fresh on each request.

| Field | Default | Effect |
|---|---|---|
| `row_caps.snow` | 500 | SNOW incidents kept, newest-first, before reaching the browser |
| `row_caps.azure_bug` | 500 | Azure Bugs kept, newest-first |
| `row_caps.user_story` | 500 | Azure User Stories kept, newest-first — can only *narrow*, not widen, past 500: `ops_user_stories_collector.py` (shared with Gantt/Operations Center) has its own hard 500-ID ceiling upstream of this cap |
| `row_caps.ptc` | 500 | PTC cases kept, newest-first |
| `team_members` | `common/config.py`'s original `TRACKER_USERS` list | The roster every tracker loader filters to (SNOW: Assigned To; Azure/PTC/User Stories: Created By/Case Contact) *and* the Work Queue's "Team (default)" filter. `common/config.py`'s `get_tracker_users()` reads this same preference (falling back to the static list), so it's the single source of truth app-wide — Gantt's and Operations Center's Azure/PTC/SNOW-incident loaders pick up a roster change too |
| `active_states_by_source` | `{SNOW: [], ADO: [], PTC: [], Outlook: ["action required"], Windchill: []}` | Per-source Active override, consulted by both `workload_service._bucket()` (Team Board) and `command_center.js`'s `computeQueueBucket()` (Work Queue filter) — the same rule everywhere. An empty list for a source means "no override, use the default rule below." Substring-matched against Support Mail's Categories bag; exact-matched for trackers. **Don't put `awai` here for Outlook** — it belongs in `blocked_states`, and this list is checked first, so it would short-circuit "Awaiting ..." mail into Active before the Blocked check runs. |
| `resolved_states` | `resolved, closed, cancelled, canceled, done, rejected, completed, snow resolved, forwarded` | Status words the Work Queue's "Active (default)" filter excludes and the Team Board buckets into Resolved. For Support Mail, substring-matched — `forwarded` alone covers every "Forwarded to ..." category variant |
| `blocked_states` | `on hold, awai, waiting for` | → Team Board's Blocked column. `awai` (not `await`/`awaiting`) deliberately matches both "Awaiting ..." and the real "Awaiiting ..." double-i typo in the data |
| `backlog_states` | `new` | → Team Board's Backlog column. Not used by Support Mail — its Backlog is "matched none of Active/Blocked/Resolved" (see Team Command Board below) |
| `resolved_lookback_days` | 90 | Team Board only — Resolved items older than this drop off the board entirely (`0` = no limit); applies to manually-Resolved/Cancelled cards too, same as naturally-resolved ones |

A row cap of `0` means no limit for that source. Every field takes effect
immediately on save — `saveCcPreferences()` in `command_center.js` POSTs
the whole form, then re-fetches both the Work Queue and Team Board.

**Why this exists:** every tracker loader used to hard-filter to a
hardcoded `TRACKER_USERS` list in `common/config.py`, and SNOW alone
hard-sliced to the newest 500 rows in `unified_queue_service.py` — a fixed
row count, not a fixed date, so its effective cutoff quietly crept forward
every time a new incident was created. A team of 5 tracked users with ~1650
matching SNOW incidents meant only the newest ~500 (cutting off around
September 2025 at the time this was found) were ever visible; nothing
older could be recovered by any client-side filter because it was never
sent to the browser. Extending the same mechanism to Azure Bugs/User
Stories/PTC, and making the roster and status-word lists editable instead
of hardcoded, means a new hire, a departure, or a tracker introducing a new
status value (PTC's `Rejected` was falling through to "Active" because it
wasn't in the original hardcoded Resolved-state set) no longer needs a
code change.

## Team Command Board

Same queue, grouped into **Backlog / Active / Blocked / Resolved** —
equal-width columns, each scrolling independently (the page itself never
scrolls; sticky headers stay visible in the table too). Card IDs link out
the same way the table's do. Unlike the Work Queue table, the board is
built server-side (`workload_service.py`) and has no status/person filter
controls of its own — instead its Resolved column is bounded by the
`resolved_lookback_days` Data Limits setting (default 90 days), since
otherwise every closed ticket a tracker has ever accumulated would sit
there permanently and drown out anything current.

Support Mail's bucketing is a 3-way substring-match allowlist against its
Categories tag bag, not the exact-match rule trackers use:
`active_states_by_source.Outlook` → Active, `blocked_states` → Blocked,
`resolved_states` → Resolved, **anything matching none of those → Backlog**
(untriaged — "Bug Created", "Duplicate", "Information", no category at
all — rather than the old behavior of silently defaulting to Resolved,
which is what let routine automated notification mail with no category
look like closed work). Windchill Integration Failure rows always start in
Backlog too — that data source has no resolved/closed signal of its own.

### Editing the board

Click any card to open its full (untruncated) details. With
`full_control`, you'll also get action buttons: **Move to** each of the
other 3 columns, **Cancel** (→ Resolved, tagged `cancelled`, shown with a
red badge — distinguishes a dismissed item from a genuinely completed
one), and **Reset to Automatic** (only shown once a card has an override).

Moves are persisted via `board_override_service.py`
(`data/preferences/command_center_board_overrides.json`, keyed by
`board_key`) and **always win over the live-derived bucket, indefinitely**
— this is what makes moving a Windchill card actually stick, since that
source has no resolved signal to move it there on its own otherwise, and
what makes a move survive the next automation run / data refresh instead
of reverting. The Resolved-lookback cutoff still applies to a manually-
Resolved/Cancelled card exactly like a naturally-resolved one.

Move/Cancel apply instantly client-side (`applyBoardMoveLocally()` in
`command_center.js` splices the card between `lastBoardData` columns and
re-renders only the two affected ones) rather than re-fetching
`/api/command-center/board` — see the Routes section above for why that
endpoint being slow used to matter here. Reset to Automatic still does a
full refresh, since correctly reverting to the live-derived bucket needs
the same `_bucket()`/lookback logic the automatic path uses server-side.

## Alerts &amp; Digests

Independent of anyone having Command Center open — driven by
`common/utils/teams_notifier.py` (Outlook COM, `DEFAULT_RECIPIENT`),
`common/utils/wm_streak_tracker.py`, and
`windchill_monitoring/module/wm_scheduler.py`'s automation ticks:

| Alert | Trigger | De-dupe |
|---|---|---|
| WVS stuck job / cadadmin backlog | `wm_scheduler.py`'s hourly tick (not page views) — Ready jobs > 300 immediately, OR a job stuck Executing / cadadmin > 50 for 3 consecutive automation runs in a row | Streak state in `command_center_wm_streaks.json`; alert cooldown in `command_center_teams_wm_state.json` |
| PROD integration failure | `maybe_send_prod_failure_alert()`, called from `scripts/send_daily_ops_digest.py` | Once per object per day, `command_center_prod_failure_state.json`. Also adds the object to the Team Board's Backlog (see above) |
| Aging support email | `maybe_send_support_email_alert()`, called from the same daily script (and harmlessly on `/board` page loads too) | Once per calendar day, `command_center_teams_support_state.json`. Sources from the Board's Active + Blocked columns (not Backlog — see bucketing above) |
| Daily digest | `scripts/send_daily_ops_digest.py` | N/A — always sends |
| Monthly digest | `scripts/send_monthly_ops_digest.py` | N/A — always sends |

Both digest scripts need a one-time Windows Task Scheduler registration to
actually run unattended (their docstrings have the settings) — without
that, the daily-cadence alerts above only fire when someone happens to
load the Team Board page, which their own de-dupe makes harmless but not
actually daily. Full details on each alert in the in-app Help modal's
**Alerts &amp; Digests** topic.

## Download Report

Exports precisely what's currently filtered in the browser (posted to the
server, which only formats — it never re-derives the filter) as a styled
`.xlsx`: navy title bar, dark header row, thin borders, blue hyperlinked
IDs — matching `gantt/gantt_routes.py`'s own export style. Registered as a
`download`-capability endpoint (`common/module_capabilities.py`), not
`full_control`-only, so any user with export rights can use it.

---

## Change log

**Bring-up**
- Fixed the original `ImportError`s — `command_center_service.py` and
  `unified_queue_service.py` were stubs with no real implementation.
- Migrated the whole module from `vce_ops_platform_prod` into
  `vce_ops_platform_deva` (its own independent clone) and wired the
  blueprint into DEVA's `app.py`.
- Fixed module visibility: added a `home_tiles.py` entry and added
  `command_center` to `app.py`'s `_AVAILABLE_MODULE_IDS` allowlist (a
  tile can exist in the registry without showing up until its blueprint
  is confirmed wired — this is that confirmation).

**Core dashboard**
- Built the Team Command Board (`workload_service.py`).
- KPI strip redesign: single-row, horizontally-scrollable, Operations
  Center-style tiles; added the Windchill Monitoring KPI row
  (`wm_kpi_service.py`, history-CSV only, no live automation triggered);
  Kanban card redesign; split into Dashboard/Team Board tabs.
- Added Unified Work Queue filters: source buttons, status dropdown, date
  range presets; fixed the table to fit on screen without horizontal
  scroll (fixed column widths, Title truncation with ellipsis + tooltip).
- Made KPI tiles clickable as work-queue filters.

**Data quality**
- Fixed the Outlook "Active" default to actually mean something against
  its compound Categories field (was previously comparing the whole
  multi-tag string against a closed-state allowlist — a no-op).
- Removed the Source column, added Created By / Created Date columns.
- Made IDs clickable (`common/utils/links.py`'s `get_url()`).
- Smart Outlook ID extraction — regex-pulls a SNOW/PTC number out of the
  subject line instead of showing the raw email date.
- Added default status filter (exclude closed/resolved/cancelled) and
  default person filter (Team, via `TRACKER_USERS`).
- Fixed KPI values to exactly match Operations Center's own dashboard
  (previously raw unfiltered totals) by reusing
  `get_operations_dashboard_data()` directly.
- Fixed Azure/PTC/Outlook date formatting to a single consistent
  `dd-Mon-YYYY` across all sources.
- Cleaned Outlook sender names through the existing `clean_person_name()`
  utility (was showing raw `"Pradnya Shinde (2) (Consultant)"`-style
  strings).

**Layout / scroll**
- Made only the table body (sticky headers) and the board's card columns
  scroll — the outer page no longer scrolls. Along the way, fixed a real
  CSS bug: `overflow:hidden` was on the `<table>` itself for rounded
  corners, which silently breaks `position:sticky` headers by making the
  table its own non-scrolling sticky ancestor instead of the actual
  scroll wrapper.
- Fixed a dark-mode bug where the KPI tiles' colored left-border accent
  disappeared (a shorthand `border-color` override was clobbering the
  per-tile `border-left-color`).
- Fixed equal-width Team Board columns (classic CSS Grid gotcha — a long
  unbreakable string can force one `1fr` track wider than its siblings
  without `min-width:0`).
- Fixed a horizontal-scroll leak in Team Board columns (per the overflow
  spec, `overflow-y:auto` alone implicitly turns `overflow-x` auto too).
- Center-aligned all table columns except Title; minimized padding
  throughout.
- Removed the "Unified Work Queue" / "Team Command Board" section
  headers.

**Navigation & export**
- Added Operations Center / Windchill Monitoring / Gantt Chart switcher
  buttons to the toolbar.
- Added the Download Report feature (styled `.xlsx`, classified as a
  `download`-capability endpoint rather than `full_control`-only).

**Precision fixes**
- Found and fixed a subtle double-filtering bug: once KPI values were
  switched to Operations Center's *exact* default-view rules (e.g. "On
  Hold only" for incidents, not "anything not closed"), the KPI
  click-through filter was still layering the generic Active/Team filter
  on top — undercounting relative to the tile for some KPIs (Azure Bugs'
  2-status exclusion vs. the generic 4-status one). Fixed by giving each
  KPI its own exact test and having a KPI click bypass the generic
  filters entirely.
- Fixed the row-count display ("X of Y rows") to scope its denominator to
  the active source instead of always showing the full cross-source
  total.
- Fixed the static "All" source button, which had no click handler wired
  up at all.
- Made Team Board card IDs clickable too (the board items didn't carry
  the `url` field the table already had).

**Help**
- Added the in-app "?" help modal (`help/command_center_help.py`,
  `/api/help/command-center`) and this README.

**Data Limits (row caps, team roster, status classification)**
- Added a per-source row cap (SNOW only at first) after discovering
  `unified_queue_service.py`'s hardcoded `incidents[:500]` was silently
  cutting off SNOW history: ~1650 of 2123 SNOW incidents matched the
  5-person tracked-team roster, but only the newest 500 survived the
  slice, pushing the visible cutoff to ~September 2025 with no client-side
  filter able to recover anything older — the row count was fixed, so the
  effective date crept forward with every new ticket.
- Extended that same row cap to Azure Bugs, Azure User Stories, and PTC
  Cases (`row_caps` in preferences), sorting each source newest-first
  first (PTC's loader didn't sort at all; Azure's CSV fallback didn't
  either) so a cap always keeps the *newest* rows, not an arbitrary slice.
  Azure User Stories can only narrow past 500, not widen — the shared
  collector it comes from has its own hard ceiling.
- Made the team roster editable: promoted `common/config.py`'s
  `TRACKER_USERS` from a hardcoded constant to `get_tracker_users()`,
  reading from the same Command Center preference (with the original list
  as fallback) so every loader — SNOW/Azure/PTC/User Stories, shared with
  Gantt and Operations Center — picks up a roster change without a code
  edit or restart.
- Fixed the Team Command Board showing a tracker's *entire* closed
  history at once (252 of PTC's 254 tracked-team cases are simply
  "closed", most of them years old) by adding a configurable
  `resolved_lookback_days` (default 90) that drops old Resolved items off
  the board entirely; Backlog/Active/Blocked are unaffected since those
  represent current work regardless of age.
- Made the Resolved/Blocked/Backlog status-word lists
  (`workload_service.py`'s bucketing, `command_center.js`'s "Active
  (default)" filter) editable instead of hardcoded, and along the way
  fixed a real bug found while auditing them: PTC's `Rejected` status
  wasn't in the original Resolved set, so rejected cases were silently
  bucketed into Active/counted as open work.
- Added the **Data Limits** settings tab (gear icon → Module Settings,
  admin-only to edit) covering all of the above, plus matching help-modal
  topic and troubleshooting entries.
- Fixed the Work Queue's default Status filter silently opening on "All
  Statuses" instead of "Active (default)" — the template's placeholder
  `<option>` still had `value="all"` from before the "Active (default)"
  option existed, and the JS's option-preserving logic (correctly) treats
  an existing selection as deliberate, so it never got corrected on first
  load. Fixed by pointing the placeholder at `value="__active__"` to match.
- Fixed SNOW's `created_by` always being blank: the loader hardcoded it to
  `""` because SNOW's own audit-trail "Created By" column is full of
  employee IDs and integration account names (`A392524`,
  `hcl_integration`), not people. Switched to Opened By (falling back to
  Caller), both of which are real names in the source data.

**Windchill integration + alerting system (2026-08-10)**
- Added Windchill as a 5th Work Queue/Team Board source — PROD-environment
  integration failures only (non-PROD isn't alerted on or tracked here).
  Windchill rows always start in Backlog (no resolved/closed signal of
  their own) and are exempt from the Team (default) person filter (no
  "who" to filter on).
- Fixed `integration_failures_history.csv` accumulating massive duplicate
  rows (147,500 raw rows for ~4,100 real unique failures, one object
  logged 564 times) — the collector re-scanned its Outlook folder every
  automation run and unconditionally re-appended everything it saw, since
  that folder is never cleared. Fixed at both read-time (dedup + sort by
  *parsed* datetime instead of raw string — the two mixed timestamp
  formats in that file don't compare correctly as strings) and write-time
  (skip re-appending already-known rows).
- Fixed the "Worker Utilization" non-worker summary row (part of
  Windchill's own Job Statistics grid) leaking into server-side digests/
  alerts — the live dashboard already filtered it client-side, but nothing
  server-side did until now.
- New WVS-stuck-job / cadadmin-sustained-checkout alerts, PROD-only
  integration-failure alert (once per object per day, also lands the
  object on the Team Board's Backlog), daily/monthly email digests. Full
  detail in the **Alerts &amp; Digests** section above and the in-app Help
  modal.
- Made the Team Board editable: click a card for full details, Move/
  Cancel/Reset to Automatic, persisted overrides that always win over the
  live-derived column. Built specifically because Windchill rows had no
  other way to leave Backlog — see Team Command Board above.
- Redesigned Support Mail's Team Board bucketing around the team's actual
  Outlook category vocabulary (Active Required/Awaiting .../Completed/
  Snow Resolved/Forwarded .../etc., discovered to differ from what the
  code originally assumed — e.g. "Waiting For" never existed in real data,
  the real category is "Awaiting ..."), including a fix for automated
  no-category notification mail (e.g. routine "Volvo Sequence Number
  Summary" reports) silently looking like resolved work under the old
  "anything uncategorized defaults to Resolved" rule.
- Made "Active" status words configurable per source (`active_states_by_source`)
  instead of Outlook having its own hardcoded, JS-only keyword list
  separate from the Team Board's rule — `command_center.js`'s
  `computeQueueBucket()` now mirrors `workload_service.py`'s bucketing
  logic exactly (ported, not just parallel), so the Work Queue's "Active
  (default)" filter and the Team Board's Active column can no longer
  disagree with each other.
- Fixed `/summary`/`/board`/`/wm-kpis` blocking their JSON response on a
  synchronous Outlook COM alert-check call (`maybe_send_*_alert()`) —
  could hang for however long Outlook took whenever an alert had something
  to send. Pre-existing issue, surfaced hard by the Team Board edit
  feature originally re-fetching `/board` on every move (since fixed to
  apply client-side instead) — fixed at the route level regardless, since
  the underlying blocking call was always a latent problem.
