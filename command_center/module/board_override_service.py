# =============================================================================
#  COMMAND CENTER — TEAM BOARD MANUAL OVERRIDES
#  command_center/module/board_override_service.py
#
#  get_team_board() (workload_service.py) derives every card's column purely
#  from its source system's live status — fine for SNOW/ADO/PTC/Outlook,
#  which have real resolved/closed states, but Windchill's PROD-failure
#  rows have no such signal and would sit in Backlog forever. This module
#  persists a manual "move this card to X" override that always wins over
#  the live-derived column, indefinitely, until changed again — so a move
#  survives the next automation run instead of reverting on the next data
#  refresh.
# =============================================================================

import json
import logging
from datetime import datetime
from pathlib import Path

log = logging.getLogger("command_center")

_OVERRIDES_FILE = Path("data/preferences/command_center_board_overrides.json")

VALID_STAGES = ("Backlog", "Active", "Blocked", "Resolved")


def _load_overrides() -> dict:
    try:
        return json.loads(_OVERRIDES_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_overrides(overrides: dict) -> None:
    try:
        _OVERRIDES_FILE.parent.mkdir(parents=True, exist_ok=True)
        _OVERRIDES_FILE.write_text(json.dumps(overrides, indent=2), encoding="utf-8")
    except Exception as exc:
        log.warning(f"Could not persist Team Board overrides: {exc}")


def board_key(source, type_, id_, created) -> str:
    """Composite key — `created` is included (not just source|type|id)
    because an id isn't always unique across time: Windchill's Object
    Number repeats across separate failure events, so the same object
    failing again later must be a distinct, independently-overridable
    card. SNOW/ADO/PTC ids are already globally unique, so this is
    redundant-but-harmless for them."""
    return f"{source}|{type_}|{id_}|{created}"


def get_overrides() -> dict:
    return _load_overrides()


def set_override(key: str, stage: str, cancelled: bool = False, moved_by: str = None) -> dict:
    if stage not in VALID_STAGES:
        raise ValueError(f"Invalid stage: {stage!r} — must be one of {VALID_STAGES}")

    overrides = _load_overrides()
    overrides[key] = {
        "stage": stage,
        "cancelled": bool(cancelled),
        "moved_at": datetime.now().isoformat(),
        "moved_by": moved_by,
    }
    _save_overrides(overrides)
    log.info(f"Team Board override set: {key} -> {stage}{' (cancelled)' if cancelled else ''} by {moved_by}")
    return overrides[key]


def clear_override(key: str) -> bool:
    """Reverts a card back to fully automatic (live-status-derived)
    bucketing. Returns False if there was no override to clear."""
    overrides = _load_overrides()
    if key not in overrides:
        return False
    del overrides[key]
    _save_overrides(overrides)
    log.info(f"Team Board override cleared: {key}")
    return True
