import re
from datetime import datetime

# ServiceNow work notes / additional comments entries look like:
#   2026-07-22 22:10:50 - Keshavamurthy Hg (Work notes)
#   <body text, possibly multi-line>
#
#   2026-07-22 22:10:38 - Keshavamurthy Hg (Additional comments)
#   <body text>
# Entries are newest-first and separated by a blank line.
_HEADER_RE = re.compile(
    r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s*-\s*(.*?)\s*\(([^)]*)\)\s*',
    re.DOTALL
)
_SPLIT_RE = re.compile(r'\n(?=\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\s*-\s*)')


def _format_ts(raw):
    try:
        return datetime.strptime(raw, "%Y-%m-%d %H:%M:%S").strftime("%d-%b-%Y %H:%M")
    except Exception:
        return raw


def parse_note_entries(text):
    """
    Parse ServiceNow-style work notes / additional comments text into a list
    of {timestamp, author, text} dicts, in source order (newest first).
    Falls back to a single untimestamped entry if the text doesn't match the
    expected "<timestamp> - <author> (<label>)" header format.
    """
    if text is None:
        return []

    text = str(text).strip()
    if not text or text.lower() == "nan":
        return []

    entries = []
    for block in _SPLIT_RE.split(text):
        block = block.strip("\n")
        if not block.strip():
            continue

        m = _HEADER_RE.match(block)
        if m:
            raw_ts, author, _label = m.groups()
            body = block[m.end():].strip()
            entries.append({
                "timestamp": _format_ts(raw_ts),
                "author": author.strip(),
                "text": body
            })
        else:
            entries.append({
                "timestamp": "",
                "author": "",
                "text": block.strip()
            })

    return entries
