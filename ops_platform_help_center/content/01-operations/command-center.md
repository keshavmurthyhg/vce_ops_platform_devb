---
title: Command Center
---

# Command Center

**Category:** Operations · **URL:** `/command-center`

A cross-tool rollup: pulls SNOW incidents, Azure DevOps bugs & user stories, PTC cases, Outlook
support mail, and PROD Windchill integration failures into one **Unified Work Queue**, one **Team
Command Board** (Kanban, editable), and one KPI strip — so you don't have to open Operations Center,
Azure DevOps, PTC, Outlook and Windchill Monitoring separately to see where things stand. It owns no
data of its own (every row comes from the same loaders Operations Center and Windchill Monitoring
already use, read fresh on every request) — the one exception is a manually moved/cancelled Team
Board card, which *is* Command Center's own persisted state.

![Command Center dashboard and Unified Work Queue](../../assets/screenshots/command_center/command-center.png)

## Workflow

```workflow
1. Dashboard tab: Operations Center-parity KPI strip + Windchill Monitoring KPI strip + the filterable Unified Work Queue
2. Click a KPI tile to filter the queue to exactly the rows behind that number; click again to clear
3. Team Board tab: the same queue grouped into Backlog / Active / Blocked / Resolved columns
4. Click a card to see full details; with Full Control, move it to another column, cancel it, or reset it to automatic
5. Background alert/digest system runs independently of anyone having the page open — see Alerts & Digests
```

## Tabs

**Dashboard · Team Board**

![Command Center Team Board](../../assets/screenshots/command_center/tab-team-board.png)

## KPI strip

Two rows. Row 1 (Open Incidents, Critical Incidents, Azure Bugs, User Stories, Support Emails,
Integration Failures, PTC Cases) is computed the *exact same way* Operations Center's own dashboard
computes them, so the two never disagree. Row 2 (Integration Failures, Active WVS Jobs, Worker Nodes,
Cadadmin Checked Out) reads the same history CSVs Windchill Monitoring's dashboard reads, without
ever triggering live Selenium automation. Six of the seven Row 1 tiles are clickable (Integration
Failures isn't — not part of the Unified Work Queue).

## Unified Work Queue

Five sources: **SNOW, ADO** (Bugs + User Stories), **PTC, Outlook** (support mail), and
**Windchill** — PROD-environment integration failures only; non-PROD failures aren't tracked or
alerted on here at all. Columns: Type, ID (clickable through to the source record), Title, Owner,
Status, Created By, Created Date. Filters: source buttons (only sources with ≥1 row show a button —
switching source resets Status/Person to their defaults), Status ("Active (default)" = not Resolved),
Person ("Team (default)" = the Team Roster; Windchill rows always pass — an integration failure isn't
"owned" the way a ticket is), and Date range. **Download Report** exports exactly what's filtered on
screen to a styled `.xlsx`, matching the Gantt module's export style.

## Team Command Board

The same queue grouped into four equal-width, independently-scrolling columns — **Backlog / Active /
Blocked / Resolved** — bucketed by configurable per-source status words (see Data Limits below).
Windchill PROD-failure rows start in Backlog by default since that source has no resolved/closed
signal of its own. Resolved has a lookback window (default 90 days) so old closed items drop off the
board rather than piling up forever; Backlog/Active/Blocked are never lookback-limited.

Click any card for full untruncated details. With **Full Control**, action buttons appear:

- **Move to Backlog / Active / Blocked / Resolved** — one button per other column
- **Cancel** — moves the card to Resolved, tagged "Cancelled" (red badge), distinct from a
  genuinely completed item
- **Reset to Automatic** — reverts to whatever column the card's live status would normally place it in

A move is **permanent until changed again** — it always overrides the automatic column, including
across every future automation run/data refresh. This is what lets a Windchill integration-failure
card (no "resolved" signal of its own) actually leave Backlog. Moves/cancels update the board
instantly (no server round-trip); only "Reset to Automatic" does a full refresh, since correctly
reverting to the live-derived column needs the server's own bucketing logic.

## Data Limits (Module Settings — admin only)

Everyone sees the effect; only admins edit it. Effective immediately on save, no restart.

- **Row Limits** (SNOW / Azure Bug / Azure User Story / PTC) — hard cutoff before data reaches the
  browser, `0` = no limit. Azure User Story can only narrow, never widen, past 500 (the shared Azure
  DevOps collector's own ceiling, also used by Gantt and Operations Center).
- **Team Roster** — comma-separated name fragments; single source of truth for "the team" across
  every tracker loader *and* the Work Queue's Person filter — shared with Operations Center and Gantt.
- **Active / Resolved / Blocked / Backlog Status Words** — comma-separated, case-insensitive,
  per source (SNOW, ADO, PTC, Outlook, Windchill). Drives both the Team Board columns and the Work
  Queue's "Active (default)" filter so the two can't disagree. Outlook is matched by substring against
  its free-form Categories tag bag rather than an exact status value (e.g. `awai` matches both
  "Awaiting ..." and the real-data "Awaiiting ..." double-i typo; `forwarded` covers every
  "Forwarded to ..." variant). Don't put `awai` in Active Status Words — it belongs in Blocked, since
  Active is checked first.
- **Team Board — Resolved Lookback (days)** — `0` = no limit.

## Alerts & digests

Background email alerts, independent of anyone having the page open, sent via the local Outlook
desktop client direct to inbox, each self-deduping so the same thing doesn't repeat:

| Alert | Trigger | Notes |
|---|---|---|
| WVS stuck jobs / cadadmin backlog | Windchill Monitoring's hourly automation scheduler, not page views | Ready WVS jobs > 300 fires immediately; a stuck-Executing job or cadadmin checkout > 50 must hold for **3 consecutive automation runs** before it fires |
| PROD integration failures | Once per object per day | PROD environment only; full detail (Failure Time, Integration, Object, Server, Error); each alerted object is also added to the Team Board's Backlog |
| Aging support email | Once per calendar day | Outlook mail sitting in Active ("Action Required") or Blocked ("Awaiting ...") more than 1 day, itemized with subject/sender/category/age |
| Daily digest | Daily, ~07:00 CET (Task Scheduler) | Yesterday's integration failures (all environments) + a current Windchill Monitoring snapshot |
| Monthly digest | 1st of each month (Task Scheduler) | Same rollup for the previous calendar month, broken down by environment |

None of the above are configurable from the UI yet — thresholds and recipients are set in code
(`common/utils/teams_notifier.py`, `common/utils/wm_streak_tracker.py`). Teams-channel posting itself
is currently **paused** in favor of direct email (Outlook COM proved reliable where both a Teams
webhook and direct SMTP were dead ends on this network) — flip `teams_notifier.py`'s
`DEFAULT_RECIPIENT` constant back to resume it. The daily/monthly digest scripts
(`scripts/send_daily_ops_digest.py`, `scripts/send_monthly_ops_digest.py`) need a one-time Task
Scheduler registration on the host machine to run unattended; until then they only fire when someone
loads the Command Center board page (dedupe state makes that safe, just not actually daily/monthly).

Alert checks run on a background thread, not inline in the API response — driving Outlook via COM has
unbounded latency, and running it synchronously on `/summary`, `/board`, and `/wm-kpis` was making
page loads (and every Team Board move/cancel click) hang for however long Outlook COM took.

## Navigation

Toolbar buttons jump straight to **Operations Center**, **Windchill Monitoring**, or the **Gantt
Chart** — Command Center is a summary view, not a replacement for those modules' own detail/
automation controls (collecting new Outlook mail, running live Windchill scrapes, editing Gantt items
still happen there).

## Permissions

Board move/cancel routes require **Full Control**; Data Limits saves require admin. Everyone else
gets full read access to the KPI strip, Work Queue, and Team Board (card details included), just no
edit actions.

## Key files

`command_center/command_center_routes.py` · `command_center/module/command_center_service.py` ·
`command_center/module/unified_queue_service.py` · `command_center/module/workload_service.py` ·
`command_center/module/board_override_service.py` · `command_center/module/wm_kpi_service.py` ·
`command_center/module/report_service.py` · `common/utils/teams_notifier.py` ·
`common/utils/email_notifier.py` · `common/utils/wm_streak_tracker.py` ·
`command_center/help/command_center_help.py`
