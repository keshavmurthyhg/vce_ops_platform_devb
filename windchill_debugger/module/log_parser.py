"""
windchill_debugger/module/log_parser.py

Server-side Python port of log_analyzer/statics/log_analyzer.js's RE_ENTRY
parser (currently JS-only, browser-side, in that other module) for
Windchill MethodServer-style log4j lines. Needed here — unlike in
log_analyzer — because the LLM analysis step (module/llm_client.py, phase
5) needs structured ERROR/FATAL entries as context server-side.

Log line shape (identical to log_analyzer.js's RE_ENTRY):
    2026-06-25 10:58:56,336 ERROR [ajp-nio-127.0.0.1-8011-exec-103] wt.servlet.ServletRequestMonitor.request A546072 - <message>
    <continuation lines…>

Non-matching lines are folded into the preceding entry's `extra` field
(stack-trace continuation lines) — same behavior as the JS parser.

parse_issue_text() is the entry point the analyze route (phase 6) will
use for whatever a user pastes/uploads: real Windchill log lines, or a
bare exception/stack trace with no log4j prefix at all. Both come out as
the same {entries, error_entries, is_structured_log} shape so downstream
search/LLM code doesn't need two code paths.
"""

import re

RE_ENTRY = re.compile(
    r"^(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2}:\d{2}[,.]\d{3})\s+"
    r"(FATAL|ERROR|WARN|WARNING|INFO|DEBUG|TRACE)\s+"
    r"\[([^\]]+)\]\s+(\S+)\s+(\S+)\s+-\s+(.*)$"
)


def parse_log_text(text, source_name="pasted"):
    """Parse Windchill MethodServer-style log4j text into a list of entry
    dicts: {ts, date, time, level, thread, logger, user, message, extra,
    source, line_no}. Lines before the first matching entry are dropped —
    same as log_analyzer.js, which has no `current` entry yet to attach
    them to."""
    entries = []
    current = None

    for line_no, line in enumerate((text or "").splitlines(), start=1):
        m = RE_ENTRY.match(line)
        if m:
            if current:
                entries.append(current)
            date, time, level, thread, logger, user, message = m.groups()
            level = "WARN" if level == "WARNING" else level
            current = {
                "ts": f"{date} {time.replace(',', '.')}",
                "date": date,
                "time": time,
                "level": level,
                "thread": thread,
                "logger": logger,
                "user": user,
                "message": message,
                "extra": "",
                "source": source_name,
                "line_no": line_no,
            }
        elif current is not None:
            current["extra"] = f"{current['extra']}\n{line}" if current["extra"] else line

    if current:
        entries.append(current)

    return entries


def error_entries(entries):
    """ERROR/FATAL entries only — the signal worth sending to the LLM."""
    return [e for e in entries if e["level"] in ("ERROR", "FATAL")]


def parse_issue_text(text, source_name="pasted"):
    """Parse whatever a user pastes or uploads into structured entries.

    If the text matches the log4j format, parse it structurally. If not
    (e.g. a bare `java.lang.NullPointerException: ...` paste with no
    timestamp/level prefix, or a raw stack trace), wrap the whole thing as
    one synthetic ERROR entry (first line as `message`, the rest as
    `extra`) so callers always get the same {entries, error_entries,
    is_structured_log} shape either way."""
    entries = parse_log_text(text, source_name=source_name)
    if entries:
        return {
            "entries": entries,
            "error_entries": error_entries(entries),
            "is_structured_log": True,
        }

    stripped = (text or "").strip()
    if not stripped:
        return {"entries": [], "error_entries": [], "is_structured_log": False}

    lines = stripped.splitlines()
    synthetic = {
        "ts": None,
        "date": None,
        "time": None,
        "level": "ERROR",
        "thread": None,
        "logger": None,
        "user": None,
        "message": lines[0],
        "extra": "\n".join(lines[1:]),
        "source": source_name,
        "line_no": 1,
    }
    return {
        "entries": [synthetic],
        "error_entries": [synthetic],
        "is_structured_log": False,
    }
