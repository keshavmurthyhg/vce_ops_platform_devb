"""
debug_studio/module/keyword_search.py
Keyword/regex search across every indexed file in a loaded workspace.
"""

import re
from pathlib import Path

from .workspace import MAX_FILE_BYTES_FOR_SEARCH, get_workspace

MAX_RESULTS = 500
MAX_LINE_PREVIEW = 300


def search_codebase(
    workspace_id: str,
    query: str,
    *,
    regex: bool = False,
    case_sensitive: bool = False,
    ext_filter: str | None = None,
) -> list[dict]:
    ws = get_workspace(workspace_id)
    root = Path(ws["root"])

    query = (query or "").strip()
    if not query:
        return []

    flags = 0 if case_sensitive else re.IGNORECASE
    try:
        pattern = re.compile(query if regex else re.escape(query), flags)
    except re.error as e:
        raise ValueError(f"Invalid regex: {e}")

    ext_filter = (ext_filter or "").lstrip(".").lower() or None

    results = []
    for f in ws["files"]:
        if ext_filter and f["ext"] != ext_filter:
            continue
        if f["size"] > MAX_FILE_BYTES_FOR_SEARCH:
            continue
        try:
            text = (root / f["path"]).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            if pattern.search(line):
                results.append({
                    "path": f["path"],
                    "line": lineno,
                    "text": line.strip()[:MAX_LINE_PREVIEW],
                })
                if len(results) >= MAX_RESULTS:
                    return results
    return results
