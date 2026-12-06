"""
common/utils/host_status.py
==============================
Admin-only visibility into whether this machine's current LAN IP still
matches the fallback list hardcoded into the standalone desktop clients
(Desktop/vce_ops_platform/client/client_prod.py's PROD_HOSTS,
client_picker.py's HOSTS — kept identical, so only client_prod.py needs
reading here). Those clients try that list in order at startup; if the
machine's real IP drifts out of it (DHCP lease renewal, VPN reconnect,
etc. — this has already happened more than once), every already-
distributed client silently stops working until someone notices and
rebuilds/redistributes (see client/README.md). This surfaces that drift
on the Process Monitor page instead of waiting for a user to report it.
"""

import ast
import re
import socket

# Absolute path to the sibling client project on this same machine. Update
# this if the client folder is ever moved.
CLIENT_PROD_PY = r"C:\Users\a447927\Desktop\vce_ops_platform\client\client_prod.py"

_HOSTS_RE = re.compile(r"PROD_HOSTS\s*=\s*(\[[^\]]*\])")


def _current_lan_ip():
    """The address Flask's own dev-server banner would print for the
    outbound-facing interface. Connecting a UDP socket doesn't actually
    send anything — it just makes the OS pick the route/interface it
    would use to reach that address, which is what we want (not
    127.0.0.1, not an unrelated virtual-adapter IP)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def _client_fallback_hosts():
    """Parses PROD_HOSTS straight out of client_prod.py's source rather
    than importing it - that file imports pywebview and isn't guaranteed
    to be installed in this app's own venv (separate project, separate
    venv), and has no business being executed just to read a list
    literal."""
    try:
        with open(CLIENT_PROD_PY, "r", encoding="utf-8") as f:
            src = f.read()
    except OSError:
        return None
    match = _HOSTS_RE.search(src)
    if not match:
        return None
    try:
        return ast.literal_eval(match.group(1))
    except (ValueError, SyntaxError):
        return None


def get_host_status():
    """Returns {current_ip, fallback_hosts, stale}. stale=True means the
    live IP isn't anywhere in the client's fallback list, so every
    already-distributed desktop client just silently lost this address."""
    current_ip = _current_lan_ip()
    fallback_hosts = _client_fallback_hosts()
    stale = (
        current_ip is not None
        and fallback_hosts is not None
        and current_ip not in fallback_hosts
    )
    return {
        "current_ip": current_ip,
        "fallback_hosts": fallback_hosts,
        "stale": stale,
    }
