"""
module_builder/module/port_registry.py
========================================
Suggests the next free standalone-app port by scanning app.py for every
":  port <number>" / "port=<number>" mention already in use (the
module-list docstring at the top plus the download-package port_map at
the bottom) — mirrors how each module's own app.py picks a port by hand
today (see app.py's module docstring, ports 6001-6024 in this env copy).
"""

import os
import re

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP_PY_PATH = os.path.join(PROJECT_ROOT, "app.py")

_PORT_RE = re.compile(r"port[=:]?\s*(\d{4,5})", re.IGNORECASE)


def next_free_port(default_base=6001):
    used = set()
    if os.path.isfile(APP_PY_PATH):
        with open(APP_PY_PATH, "r", encoding="utf-8") as f:
            content = f.read()
        used = {int(m) for m in _PORT_RE.findall(content)}
    if not used:
        return default_base
    return max(used) + 1
