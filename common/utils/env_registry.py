"""
common/utils/env_registry.py
Read-only registry of which environment-driven settings (secrets, data-source
toggles, company config) are active project-wide and per module, for the
the Admin Preferences Environment Variables page. Values sourced from common.config
are bound at import time — editing .env / data/company_config.json requires
an app restart to take effect (same caveat as app.py's Account settings).
"""

import os
import re

from common import config
from common.utils.company_config import load_company_config

# Suffix-based so newly added secrets (e.g. a future *_TOKEN) stay masked
# automatically instead of needing a hand-maintained key list.
_SECRET_SUFFIX_RE = re.compile(r"(PASSWORD|PAT|TOKEN|SECRET|KEY)$", re.IGNORECASE)

# Read via os.environ directly rather than exposed as a common.config
# attribute (confirmed by grep of operations_center/common email_notifier.py
# and windchill_monitoring/module/edge_manager.py).
_RAW_ENV_NAMES = {"EMAIL_PASSWORD", "LOCALAPPDATA"}

_TOGGLE_NAMES = {"USE_SNOW_API", "USE_AZURE_API", "USE_PTC_API"}
_ENV_FILE_NAMES = {"SNOW_PASSWORD", "AZURE_PAT", "PTC_PASSWORD", "EMAIL_PASSWORD"}
_COMPANY_OVERRIDABLE = {
    "SNOW_INSTANCE", "SNOW_USERNAME", "AZURE_ORG", "AZURE_PROJECT",
    "PTC_BASE_URL", "PTC_USERNAME", "WINDCHILL_TEST_URL", "WINDCHILL_TEST_USERNAME",
}

# Curated per-module relevance, built by grepping each module for
# `from common.config import ...` / `from common import config` /
# `os.environ.get(...)`. Modules not listed here don't consume any
# env-driven setting directly — they'll only show up in the Project tab.
MODULE_ENV_MAP = {
    "operations_center": [
        "USE_SNOW_API", "USE_AZURE_API", "USE_PTC_API",
        "SNOW_INSTANCE", "SNOW_USERNAME", "SNOW_PASSWORD", "SNOW_EXCEL_PATH",
        "AZURE_ORG", "AZURE_PROJECT", "AZURE_PAT", "AZURE_CSV_PATH",
        "PTC_BASE_URL", "PTC_USERNAME", "PTC_PASSWORD", "PTC_CSV_PATH",
        "TRACKER_USERS", "EMAIL_PASSWORD",
    ],
    "gantt": ["SNOW_INSTANCE", "TRACKER_USERS"],
    "windchill_monitoring": ["LOCALAPPDATA"],
}


def is_secret(name):
    return bool(_SECRET_SUFFIX_RE.search(name))


def _value_of(name):
    return os.environ.get(name) if name in _RAW_ENV_NAMES else getattr(config, name, None)


def _source_of(name):
    if name in _TOGGLE_NAMES:
        return "config.py (toggle)"
    if name in _ENV_FILE_NAMES:
        return ".env"
    if name in load_company_config():
        return "company_config.json"
    if name in _COMPANY_OVERRIDABLE:
        return "config.py (default)"
    if name in _RAW_ENV_NAMES:
        return "OS environment"
    return "config.py"


def _row(name):
    value = _value_of(name)
    if is_secret(name):
        display = "•••• (set)" if value else "•••• (not set)"
    else:
        display = value if value not in (None, "") else "(not set)"
    return {"key": name, "value": display, "source": _source_of(name)}


def get_project_vars():
    names = sorted({n for names in MODULE_ENV_MAP.values() for n in names} | _COMPANY_OVERRIDABLE | _TOGGLE_NAMES)
    return [_row(n) for n in names]


def get_module_vars(module_id):
    return [_row(n) for n in MODULE_ENV_MAP.get(module_id, [])]


def get_os_environment():
    rows = []
    for k in sorted(os.environ):
        v = os.environ[k]
        rows.append({"key": k, "value": ("•••• (set)" if is_secret(k) and v else v)})
    return rows


RESTART_REQUIRED_NOTE = (
    "config.py-sourced values are bound at import time — restart the app "
    "after editing .env or Settings › Account."
)
