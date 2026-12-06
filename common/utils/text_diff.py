"""
common/utils/text_diff.py
============================
Public line-level diff-row builder for plain-text/code files, used by
release_manager's per-file content-diff view. Same
difflib.SequenceMatcher.get_opcodes() technique as
word_compare/module/logic.py's _build_diff_rows (which is docx-paragraph
scoped and private to that module) — this is the general-purpose,
importable equivalent for any two lists of lines.
"""

import difflib


def build_diff_rows(old_lines, new_lines):
    """Returns (old_rows, new_rows), each a list of {"text", "css"} aligned
    side by side. css is one of "normal", "removed", "added", "updated",
    "blank" (padding on the side with no counterpart line)."""
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
    old_rows, new_rows = [], []

    for opcode, i1, i2, j1, j2 in matcher.get_opcodes():
        if opcode == "equal":
            for k in range(i2 - i1):
                old_rows.append({"text": old_lines[i1 + k], "css": "normal"})
                new_rows.append({"text": new_lines[j1 + k], "css": "normal"})

        elif opcode == "delete":
            for line in old_lines[i1:i2]:
                old_rows.append({"text": line, "css": "removed"})
                new_rows.append({"text": "", "css": "blank"})

        elif opcode == "insert":
            for line in new_lines[j1:j2]:
                old_rows.append({"text": "", "css": "blank"})
                new_rows.append({"text": line, "css": "added"})

        elif opcode == "replace":
            old_chunk = old_lines[i1:i2]
            new_chunk = new_lines[j1:j2]
            max_len = max(len(old_chunk), len(new_chunk))
            for k in range(max_len):
                o = old_chunk[k] if k < len(old_chunk) else ""
                n = new_chunk[k] if k < len(new_chunk) else ""
                old_rows.append({"text": o, "css": "updated" if o else "blank"})
                new_rows.append({"text": n, "css": "updated" if n else "blank"})

    return old_rows, new_rows


def read_text_lines(path, max_bytes=2_000_000):
    """Best-effort read of a text file's lines for diffing. Returns None for
    binary/too-large files (content diff isn't meaningful there — callers
    fall back to file-level added/removed/modified only)."""
    try:
        if path.stat().st_size > max_bytes:
            return None
        raw = path.read_bytes()
        if b"\x00" in raw:
            return None
        return raw.decode("utf-8", errors="replace").splitlines()
    except OSError:
        return None
