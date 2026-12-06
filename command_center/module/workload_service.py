# =============================================================================
#  COMMAND CENTER — TEAM COMMAND BOARD
#  command_center/module/workload_service.py
#
#  Buckets the Unified Work Queue into a Backlog / Active / Blocked /
#  Resolved board (Kanban-style), and computes each item's age in days so
#  the board can be sorted oldest-first within a column.
# =============================================================================

import pandas as pd

from command_center.module.unified_queue_service import (
    get_unified_queue, get_cc_preferences, ACTIVE_STATES_SOURCES
)
from command_center.module.board_override_service import board_key, get_overrides
from common.utils.parsers import parse_mixed_date

try:
    from common.logger import setup_logger
    log = setup_logger("command_center")
except Exception:
    import logging
    log = logging.getLogger("command_center")


_BOARD_COLUMNS = ["Backlog", "Active", "Blocked", "Resolved"]


def _status_word_sets():
    """Resolved/Blocked/Backlog status vocab, editable via the Data Limits
    settings tab (data/preferences/command_center_preferences.json) so a
    tracker introducing a new terminal status (e.g. PTC's "Rejected", which
    wasn't originally in this list and was silently falling into Active)
    doesn't need a code change to be classified correctly. Active is
    per-source — see _active_words_by_source()."""
    prefs = get_cc_preferences()
    return (
        {str(s).strip().lower() for s in prefs.get("resolved_states", [])},
        {str(s).strip().lower() for s in prefs.get("blocked_states", [])},
        {str(s).strip().lower() for s in prefs.get("backlog_states", [])},
    )


def _active_words_by_source():
    """Per-source Active override, editable via the same Data Limits
    settings tab — this is the SAME config command_center.js's
    isActiveStatus() reads for the Work Queue table's "Active (default)"
    filter, so the two mechanisms can't drift out of sync the way Outlook's
    old hardcoded OUTLOOK_ACTIVE_KEYWORDS did against this board's rules.
    An empty list for a source means "no override" — see _bucket()."""
    prefs = get_cc_preferences()
    raw = prefs.get("active_states_by_source", {})
    return {
        src: {str(w).strip().lower() for w in raw.get(src, [])}
        for src in ACTIVE_STATES_SOURCES
    }


def _support_mail_bucket(s, resolved_states, blocked_states, active_words) -> str:
    """Support Mail's "status" is really Outlook's raw Categories field — a
    comma-separated bag of tags (e.g. "Surendra Reddy, Awaiting AOM, Action
    Required"), not a clean single status word like the other sources — so
    each list is substring-matched against the whole bag rather than
    exact-matched like tracker statuses are below. Anything matching none
    of the three lists (e.g. "Bug Created", "Duplicate", "Information", or
    no category at all) falls into Backlog — still-untriaged, rather than
    silently defaulting to Resolved the way this used to work, which is
    also what let routine automated notification mail (no category at all)
    sit in the Resolved column looking like real closed work."""
    if any(kw in s for kw in active_words):
        return "Active"
    if any(kw in s for kw in blocked_states):
        return "Blocked"
    if any(kw in s for kw in resolved_states):
        return "Resolved"
    return "Backlog"


def _bucket(status, work_type, source, resolved_states, blocked_states, backlog_states, active_words) -> str:
    s = str(status or "").strip().lower()

    if work_type == "Support Mail":
        return _support_mail_bucket(s, resolved_states, blocked_states, active_words)

    # Integration failures have no resolved/closed signal in the source data
    # (Outlook history rows, not a ticket with a status field, and the
    # "status" this ever sees is always the same hardcoded "PROD Failure" —
    # unified_queue_service.py) — every one stays in Backlog until this
    # data source itself changes, UNLESS an admin has explicitly configured
    # active_states_by_source.Windchill for some future, more nuanced
    # status vocabulary. Only PROD failures are added to the queue at all,
    # so this never sees non-PROD rows.
    if work_type == "Integration Failure":
        if active_words and any(kw in s for kw in active_words):
            return "Active"
        return "Backlog"

    # Trackers (SNOW/ADO/PTC): active_words is an explicit override,
    # consulted first — empty by default, so this changes nothing unless an
    # admin populates it. Below that, the original rule stands: anything
    # not explicitly resolved/blocked/backlog defaults to Active ("in
    # progress", "approved", "committed", "open", etc.).
    if active_words and any(kw in s for kw in active_words):
        return "Active"
    if s in resolved_states:
        return "Resolved"
    if s in blocked_states:
        return "Blocked"
    if s in backlog_states:
        return "Backlog"

    return "Active"


def _age_days(raw_date):
    if not raw_date:
        return None

    dt = parse_mixed_date(raw_date)
    if pd.isna(dt):
        return None

    return (pd.Timestamp.now().normalize() - dt.normalize()).days


def _sort_key(item, newest_first):
    """Backlog/Active/Blocked read oldest→newest (the longest-sitting item
    is the one to triage first); Resolved reads latest→oldest (the most
    recently closed item is the one worth seeing first). Items with an
    unparseable/missing created date sort last either way, rather than
    jumping to the top of a newest-first column."""

    age = item["age_days"]
    if age is None:
        return (1, 0)

    return (0, age if newest_first else -age)


def get_team_board() -> dict:
    """Return the Unified Work Queue grouped into Backlog/Active/Blocked/Resolved.

    Backlog/Active/Blocked always show every matching item — those are
    current work by definition, however old it's been sitting. Resolved is
    capped to the last `resolved_lookback_days` (Data Limits settings,
    default 90): without a cutoff, a tracker's *entire* closed history ends
    up in that one column forever (e.g. 252 of PTC's 254 tracked-team cases
    are simply "closed", most of them years old) and drowns out anything
    actually recent — this is the "showing all PTC cases/ADO bugs/user
    stories" behavior the lookback exists to fix. Items with no parseable
    created date are kept rather than silently dropped."""

    board = {col: [] for col in _BOARD_COLUMNS}

    resolved_states, blocked_states, backlog_states = _status_word_sets()
    active_words_by_source = _active_words_by_source()
    overrides = get_overrides()

    lookback_days = get_cc_preferences().get("resolved_lookback_days", 90)
    try:
        lookback_days = int(lookback_days)
    except (TypeError, ValueError):
        lookback_days = 90

    for item in get_unified_queue():

        age_days = _age_days(item.get("created", ""))
        source = item.get("source", "")
        bucket = _bucket(
            item.get("status"), item.get("type"), source,
            resolved_states, blocked_states, backlog_states,
            active_words_by_source.get(source, set())
        )

        key = board_key(source, item.get("type", ""),
                         item.get("id", ""), item.get("created", ""))
        override = overrides.get(key)
        cancelled = False
        if override:
            # A manual move always wins over the live-derived bucket above,
            # indefinitely — this is what makes a move survive the next
            # automation run instead of the card reverting to wherever its
            # live status would otherwise place it.
            bucket = override.get("stage", bucket)
            cancelled = bool(override.get("cancelled", False))

        if (
            bucket == "Resolved"
            and lookback_days > 0
            and age_days is not None
            and age_days > lookback_days
        ):
            continue

        board[bucket].append({
            "board_key": key,
            "source": item.get("source", ""),
            "type": item.get("type", ""),
            "id": item.get("id", ""),
            "url": item.get("url"),
            "title": item.get("title", ""),
            "owner": item.get("owner", ""),
            "status": item.get("status", ""),
            "priority": item.get("priority", ""),
            "created": item.get("created", ""),
            "age_days": age_days,
            "cancelled": cancelled,
            "has_override": override is not None
        })

    for col in _BOARD_COLUMNS:
        board[col].sort(key=lambda r: _sort_key(r, newest_first=(col == "Resolved")))

    log.info(
        "Team Command Board: "
        + ", ".join(f"{col}={len(board[col])}" for col in _BOARD_COLUMNS)
    )

    return board
