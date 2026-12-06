"""
common/utils/log_reader.py
Discovers and parses every module's activity log (written by common/logger.py)
for the Event Viewer. Modules are discovered dynamically by scanning
<root>/*/logs/*.log* for filename stems, so parent/child logger relationships
(e.g. converter/logs/ holding both converter.log and ppt_creator.log) fall out
naturally without duplicating common/logger.py's _PARENT_MAP.
"""

import re
from pathlib import Path

from common.home_tiles import HOME_TILES_BY_ID

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

# Non-module top-level dirs. "logs" itself is a stale root folder that
# predates the per-module logs/ convention.
_EXCLUDE_TOP_DIRS = {
    "logs", "venv", ".venv", "__pycache__", ".git", "node_modules",
    "unused", "common", "data", "drivers", "jobs", "nltk_data",
    "outputs", "uploads", "ptc_downloads", "scripts", "wvs_output",
    "test_ui",
}

# The [user@host] group is optional so pre-upgrade log lines (written before
# common/logger.py stamped process identity) still parse.
_LINE_RE = re.compile(
    r'^(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s+'
    r'\[(?P<level>[A-Z]+)\s*\]\s+(?P<name>\S+)\s+'
    r'(?:\[(?P<user>[^@\]]*)@(?P<host>[^\]]*)\]\s+)?'
    r'—\s?(?P<message>.*)$'
)

# path -> (mtime, size, parsed entries) — avoids re-parsing unchanged files
# on every filter tweak; self-invalidates on rotation.
_file_cache = {}


def discover_modules():
    """Scan <root>/*/logs/*.log* for distinct logger names (filename stems,
    not folder names)."""
    found = {}
    for top in sorted(p for p in _PROJECT_ROOT.iterdir()
                       if p.is_dir() and p.name not in _EXCLUDE_TOP_DIRS):
        logs_dir = top / "logs"
        if not logs_dir.is_dir():
            continue
        for f in logs_dir.glob("*.log*"):
            stem = f.name.split(".log")[0]
            entry = found.setdefault(stem, {"id": stem, "folder": top.name, "files": []})
            entry["files"].append(f)

    for m in found.values():
        m["files"].sort()
        m["label"] = HOME_TILES_BY_ID.get(m["id"], {}).get("title") or m["id"].replace("_", " ").title()

    return sorted(found.values(), key=lambda m: m["label"])


def _parse_file(path):
    entries = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                m = _LINE_RE.match(line.rstrip("\n"))
                if m:
                    entries.append({
                        "ts": m.group("ts"),
                        "level": m.group("level").strip(),
                        "logger": m.group("name"),
                        "user": m.group("user") or "",
                        "host": m.group("host") or "",
                        "message": m.group("message"),
                        "file": path.name,
                    })
                elif entries:
                    entries[-1]["message"] += "\n" + line.rstrip("\n")
    except OSError:
        pass
    return entries


def _parse_file_cached(path):
    try:
        st = path.stat()
    except OSError:
        return []
    key = str(path)
    cached = _file_cache.get(key)
    if cached and cached[0] == st.st_mtime and cached[1] == st.st_size:
        return cached[2]
    entries = _parse_file(path)
    _file_cache[key] = (st.st_mtime, st.st_size, entries)
    return entries


def query_events(modules=None, levels=None, user=None, host=None, q=None,
                  start=None, end=None, include_archived=False,
                  limit=500, offset=0):
    """modules/levels: iterable of ids/level names, falsy = no filter.
    user/host/q: case-insensitive substring match. start/end: 'YYYY-MM-DD
    HH:MM:SS' strings — plain string comparison works since the timestamp
    format is zero-padded and lexicographically ordered."""
    mod_set = set(modules) if modules else None
    entries = []
    for m in discover_modules():
        if mod_set and m["id"] not in mod_set:
            continue
        files = m["files"] if include_archived else [f for f in m["files"] if f.suffix == ".log"]
        for f in files:
            entries.extend({**e, "module": m["id"], "module_label": m["label"]}
                            for e in _parse_file_cached(f))

    if levels:
        lv = {l.upper() for l in levels}
        entries = [e for e in entries if e["level"] in lv]
    if user:
        ul = user.lower()
        entries = [e for e in entries if ul in e["user"].lower()]
    if host:
        hl = host.lower()
        entries = [e for e in entries if hl in e["host"].lower()]
    if q:
        ql = q.lower()
        entries = [e for e in entries if ql in e["message"].lower()]
    if start:
        entries = [e for e in entries if e["ts"] >= start]
    if end:
        entries = [e for e in entries if e["ts"] <= end]

    entries.sort(key=lambda e: e["ts"], reverse=True)
    total = len(entries)
    return entries[offset:offset + limit], total
