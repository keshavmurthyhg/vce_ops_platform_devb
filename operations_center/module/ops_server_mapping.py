# =====================================================================
#  SERVER MAPPING
# =====================================================================
#  SERVER_MAP_ENTRIES is the source of truth (editable via
#  Settings -> Server Mapping in the UI, which POSTs to
#  /api/operations-center/server-mapping and rewrites the entries block
#  below in place).
#
#  "actual_server"  - the full FQDN as it appears in Windchill config
#                     (e.g. segotl2689.got.volvo.net)
#  "parsed_server"  - the short hostname Outlook failure emails often use
#                     instead of the FQDN (e.g. segotl2689). Both forms
#                     are indexed into SERVER_MAP so environment lookups
#                     succeed regardless of which form shows up in the
#                     email body.
# =====================================================================

# === SERVER_MAP_ENTRIES:BEGIN ===
SERVER_MAP_ENTRIES = [
    {"environment": 'PROD', "actual_server": 'segotl2689.got.volvo.net', "parsed_server": 'segotl2689'},
    {"environment": 'PROD', "actual_server": 'segotl3789.got.volvo.net', "parsed_server": 'segotl3789'},
    {"environment": 'PROD', "actual_server": 'segotl2690.got.volvo.net', "parsed_server": 'segotl2690'},
    {"environment": 'PROD', "actual_server": 'segotl3786.got.volvo.net', "parsed_server": 'segotl3786'},
    {"environment": 'PROD', "actual_server": 'segotl3787.got.volvo.net', "parsed_server": 'segotl3787'},
    {"environment": 'PROD', "actual_server": 'segotl3785.got.volvo.net', "parsed_server": 'segotl3785'},
    {"environment": 'TEST', "actual_server": 'segotl0658.got.volvo.net', "parsed_server": 'segotl0658'},
    {"environment": 'TESTB', "actual_server": 'segotl3660.got.volvo.net', "parsed_server": 'segotl3660'},
    {"environment": 'QA', "actual_server": 'segotl2606.got.volvo.net', "parsed_server": 'segotl2606'},
    {"environment": 'QA', "actual_server": 'segotl3788.got.volvo.net', "parsed_server": 'segotl3788'},
    {"environment": 'QA', "actual_server": 'segotl2607.got.volvo.net', "parsed_server": 'segotl2607'},
    {"environment": 'QA', "actual_server": 'segotl3783.got.volvo.net', "parsed_server": 'segotl3783'},
    {"environment": 'QA', "actual_server": 'segotl3784.got.volvo.net', "parsed_server": 'segotl3784'},
    {"environment": 'QB', "actual_server": 'segotl5085.got.volvo.net', "parsed_server": 'segotl5085'},
    {"environment": 'QB', "actual_server": 'segotl5086.got.volvo.net', "parsed_server": 'segotl5086'},
    {"environment": 'QB', "actual_server": 'segotl2807.got.volvo.net', "parsed_server": 'segotl2807'},
    {"environment": 'DEVA', "actual_server": 'segotl3146.got.volvo.net', "parsed_server": 'segotl3146'},
    {"environment": 'DEVB', "actual_server": 'segotl3106.got.volvo.net', "parsed_server": 'segotl3106'},
    {"environment": 'DEVC', "actual_server": 'segotl2956.got.volvo.net', "parsed_server": 'segotl2956'},
    {"environment": 'MBM', "actual_server": 'segotl3061.got.volvo.net', "parsed_server": 'segotl3061'},
    {"environment": 'MBM', "actual_server": 'segotl3782.got.volvo.net', "parsed_server": 'segotl3782'},
    {"environment": 'DEV-AOM', "actual_server": 'segotl1349.got.volvo.net', "parsed_server": 'segotl1349'},
    {"environment": 'TWX-Non-Prod', "actual_server": 'segotn15042.got.volvo.net', "parsed_server": 'segotn15042'},
    {"environment": 'INT-VCE', "actual_server": 'segotl3486.got.volvo.net', "parsed_server": 'segotl3486'},
    {"environment": 'EDU2', "actual_server": 'segotl3664.got.volvo.net', "parsed_server": 'segotl3664'},
    {"environment": 'WC13', "actual_server": 'segotl3901.got.volvo.net', "parsed_server": 'segotl3901'},
    {"environment": 'WCU', "actual_server": 'segotl3574.got.volvo.net', "parsed_server": 'segotl3574'},
    {"environment": 'TIBCO-PROD', "actual_server": 'segotl3791.got.volvo.net', "parsed_server": 'segotl3791'},
    {"environment": 'TIBCO-TEST', "actual_server": 'segotl3489.got.volvo.net', "parsed_server": 'segotl3489'},
]
# === SERVER_MAP_ENTRIES:END ===


def _build_server_map(entries):
    """Index each entry under both its FQDN and short-hostname forms
    (lower-cased) so a lookup succeeds no matter which form the source
    email used."""
    built = {}
    for entry in entries:
        env = entry.get("environment", "")
        actual = (entry.get("actual_server") or "").strip().lower()
        parsed = (entry.get("parsed_server") or "").strip().lower()
        if actual:
            built[actual] = env
        if parsed:
            built[parsed] = env
    return built


# Live lookup dict used by ops_integration_failure_collector.py and
# ops_center_data_loader.py. Kept as the SAME dict object across saves
# (mutated in place, never reassigned) so modules that already did
# `from ...ops_server_mapping import SERVER_MAP` see updates immediately,
# without needing a process restart.
SERVER_MAP = _build_server_map(SERVER_MAP_ENTRIES)


def get_server_map_entries():
    """Return the current server mapping entries (list of dicts) for the
    Settings -> Server Mapping UI."""
    return [dict(e) for e in SERVER_MAP_ENTRIES]


def save_server_map_entries(entries):
    """Replace the server mapping with `entries`, persist it back into this
    file (between the SERVER_MAP_ENTRIES markers), and refresh the
    in-memory SERVER_MAP (in place) so the change is picked up immediately
    by anything already holding a reference to it."""
    cleaned = []
    for e in (entries or []):
        env    = str(e.get("environment", "")).strip()
        actual = str(e.get("actual_server", "")).strip()
        parsed = str(e.get("parsed_server", "")).strip()
        if not env or not (actual or parsed):
            continue
        cleaned.append({
            "environment": env,
            "actual_server": actual,
            "parsed_server": parsed,
        })

    SERVER_MAP_ENTRIES[:] = cleaned

    SERVER_MAP.clear()
    SERVER_MAP.update(_build_server_map(SERVER_MAP_ENTRIES))

    _rewrite_entries_block(SERVER_MAP_ENTRIES)

    return get_server_map_entries()


_BEGIN_MARKER = "# === SERVER_MAP_ENTRIES:BEGIN ==="
_END_MARKER   = "# === SERVER_MAP_ENTRIES:END ==="


def _rewrite_entries_block(entries):
    """Rewrite only the text between the SERVER_MAP_ENTRIES markers in this
    .py file, leaving the rest of the file (comments, functions below)
    untouched, so the mapping survives a process restart."""
    import os

    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ops_server_mapping.py")

    with open(path, "r", encoding="utf-8") as f:
        source = f.read()

    start = source.index(_BEGIN_MARKER)
    end = source.index(_END_MARKER, start) + len(_END_MARKER)

    entry_lines = "\n".join(
        "    {\"environment\": %r, \"actual_server\": %r, \"parsed_server\": %r}," % (
            e["environment"], e["actual_server"], e["parsed_server"]
        )
        for e in entries
    )

    new_block = (
        _BEGIN_MARKER + "\n"
        "SERVER_MAP_ENTRIES = [\n"
        + entry_lines + "\n"
        "]\n"
        + _END_MARKER
    )

    updated = source[:start] + new_block + source[end:]

    with open(path, "w", encoding="utf-8") as f:
        f.write(updated)
