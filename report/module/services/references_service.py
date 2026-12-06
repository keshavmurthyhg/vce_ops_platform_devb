"""Compatibility API for the Search-owned cross-link reference collector.

New code must import from :mod:`search.module.reference_service` directly.
"""

from search.module.reference_service import (  # noqa: F401
    extract_references,
    format_references_text,
    render_references_html,
)

__all__ = ["extract_references", "format_references_text", "render_references_html"]
