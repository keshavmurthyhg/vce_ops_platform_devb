"""Shared subject convention for operational alerts and email digests.

Pattern: ``<short description> [<ENVIRONMENT>/<SOURCE>]``.

The description comes first because Outlook previews truncate the right side.
Keep source tags short (for example WM, OPS, or CC). Future email producers
should call :func:`format_alert_subject` instead of building custom prefixes.
"""
from __future__ import annotations


def format_alert_subject(
    description: object,
    *,
    environment: object,
    source: object,
    max_length: int = 120,
) -> str:
    """Return a normalized subject while always preserving ``[ENV/SOURCE]``."""
    detail = " ".join(str(description or "Alert").split()) or "Alert"
    env_tag = str(environment or "UNKNOWN").strip().upper()
    source_tag = str(source or "ALERT").strip().upper()
    suffix = f"[{env_tag}/{source_tag}]"
    available = max_length - len(suffix) - 1
    if available < 4:
        raise ValueError("max_length is too short for the environment/source suffix")
    if len(detail) > available:
        detail = detail[:available - 3].rstrip() + "..."
    return f"{detail} {suffix}"
