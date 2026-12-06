"""
wc_driver.py — Selenium Edge driver management for Windchill environments.

Supports TEST and PROD out of the box via set_environment(), plus any number
of additional environments registered at runtime (see add_environment() /
seed_default_environments()) and persisted to
data/preferences/windchill_automation_preferences.json so they survive a restart.
Each environment uses a distinct debug port and Edge profile so several can
run side-by-side without conflict.

TEST_WC_BASE and DEBUG_PORT are module-level variables updated by
set_environment(); wc_search.py reads them dynamically through the module
reference so it always sees the current environment.

Port map:
  windchill_monitoring : 9222  (C:\\EdgeDebug)
  windchill_automation TEST    : 9223  (C:\\EdgeDebugTest)
  windchill_automation PROD    : 9225  (C:\\EdgeDebugProd)
  windchill_automation (other) : 9226+ (auto-assigned per environment)
"""
import os
import re
import subprocess
import time

from common.utils.windchill_env import BUILTIN_ENVIRONMENTS, DEFAULT_ENV_SEED

# ── Environment registry ──────────────────────────────────────────────────────
#
# BUILTIN_ENVIRONMENTS are fixed (their ports/profiles are documented above and
# used elsewhere); anything registered through add_environment() /
# seed_default_environments() is "custom" and persisted separately so it never
# overwrites a builtin. BUILTIN_ENVIRONMENTS and DEFAULT_ENV_SEED themselves
# live in common/utils/windchill_env.py so the badge-link feature (Search/RCA)
# can resolve the same environment list without depending on this module.

ENVIRONMENTS: dict = dict(BUILTIN_ENVIRONMENTS)


def _slugify(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", (name or "").strip()).strip("_").upper()


def _next_debug_port() -> int:
    used = {cfg["debug_port"] for cfg in ENVIRONMENTS.values()}
    port = 9226
    while port in used:
        port += 1
    return port


def _load_custom_environments() -> None:
    try:
        from common.utils.preferences import load_preferences
        data = load_preferences("windchill_automation", {"environments": {}})
        for key, cfg in (data.get("environments") or {}).items():
            if key not in BUILTIN_ENVIRONMENTS:
                ENVIRONMENTS[key] = cfg
    except Exception:
        pass  # no persisted custom environments yet, or preferences unavailable


def _save_custom_environments() -> None:
    # save_preferences() deep-merges onto whatever is already on disk, which
    # only ever adds/updates keys — it can never delete one. That's wrong for
    # this list (removing an environment must actually drop it), so the
    # "environments" key is fully overwritten here instead of merged.
    import json
    from common.utils.preferences import PREFERENCES_DIR
    os.makedirs(PREFERENCES_DIR, exist_ok=True)
    path = os.path.join(PREFERENCES_DIR, "windchill_automation_preferences.json")

    current = {}
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                current = json.load(f)
        except Exception:
            current = {}

    current["environments"] = {k: v for k, v in ENVIRONMENTS.items() if k not in BUILTIN_ENVIRONMENTS}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(current, f, indent=2)


_load_custom_environments()


def list_environments() -> list:
    """Return every registered environment for the Connect panel's dropdown
    and the Environments settings tab."""
    return [
        {
            "key":         key,
            "label":       cfg["label"],
            "base_url":    cfg["base_url"],
            "debug_port":  cfg["debug_port"],
            "builtin":     key in BUILTIN_ENVIRONMENTS,
            "active":      key == _active_env,
        }
        for key, cfg in ENVIRONMENTS.items()
    ]


def add_environment(name: str, base_url: str) -> dict:
    """Register a single custom environment (name + base URL)."""
    name     = (name or "").strip()
    base_url = (base_url or "").strip().rstrip("/")
    if base_url.lower().endswith("/app"):
        base_url = base_url[: -len("/app")]

    if not name or not base_url:
        return {"success": False, "message": "Name and base URL are required."}

    key = _slugify(name)
    if not key:
        return {"success": False, "message": "Invalid environment name."}

    host = re.sub(r"/Windchill$", "", base_url.split("//")[-1].rstrip("/"), flags=re.IGNORECASE)
    ENVIRONMENTS[key] = {
        "base_url":      base_url,
        "debug_port":    _next_debug_port(),
        "user_data_dir": rf"C:\EdgeDebug_{key}",
        "label":         f"{name} — {host}",
    }
    _save_custom_environments()
    return {"success": True, "environment": key}


def remove_environment(key: str) -> dict:
    """Unregister a custom environment. Builtins and the active environment
    can't be removed."""
    if key in BUILTIN_ENVIRONMENTS:
        return {"success": False, "message": f"'{key}' is a built-in environment and cannot be removed."}
    if key == _active_env:
        return {"success": False, "message": "Cannot remove the currently active environment."}
    if key not in ENVIRONMENTS:
        return {"success": False, "message": f"Environment '{key}' not found."}

    del ENVIRONMENTS[key]
    _save_custom_environments()
    return {"success": True}


def seed_default_environments() -> dict:
    """Bulk-register the standard Volvo Windchill environment list. Existing
    keys (including the two builtins) are left untouched."""
    added = []
    for name, base_url in DEFAULT_ENV_SEED:
        key = _slugify(name)
        if key in ENVIRONMENTS:
            continue
        host = re.sub(r"/Windchill$", "", base_url.split("//")[-1].rstrip("/"), flags=re.IGNORECASE)
        ENVIRONMENTS[key] = {
            "base_url":      base_url.rstrip("/"),
            "debug_port":    _next_debug_port(),
            "user_data_dir": rf"C:\EdgeDebug_{key}",
            "label":         f"{name} — {host}",
        }
        added.append(key)

    if added:
        _save_custom_environments()
    return {"success": True, "added": added, "count": len(added)}


# Active environment — mutated by set_environment()
_active_env:    str = "TEST"
TEST_WC_BASE:   str = ENVIRONMENTS["TEST"]["base_url"]
DEBUG_PORT:     int = ENVIRONMENTS["TEST"]["debug_port"]
_USER_DATA_DIR: str = ENVIRONMENTS["TEST"]["user_data_dir"]


# ── Environment control ───────────────────────────────────────────────────────

def set_environment(env_name: str) -> dict:
    """
    Switch the active Windchill environment.

    Updates the module-level TEST_WC_BASE / DEBUG_PORT so every module that
    imports wc_driver sees the new value without a restart.
    """
    global _active_env, TEST_WC_BASE, DEBUG_PORT, _USER_DATA_DIR

    if env_name not in ENVIRONMENTS:
        return {
            "success": False,
            "message": f"Unknown environment '{env_name}'. Valid options: {list(ENVIRONMENTS)}",
        }

    cfg = ENVIRONMENTS[env_name]
    _active_env    = env_name
    TEST_WC_BASE   = cfg["base_url"]
    DEBUG_PORT     = cfg["debug_port"]
    _USER_DATA_DIR = cfg["user_data_dir"]

    return {
        "success":     True,
        "environment": env_name,
        "base_url":    TEST_WC_BASE,
        "debug_port":  DEBUG_PORT,
        "message":     f"Environment set to {env_name} ({TEST_WC_BASE})",
    }


def get_active_environment() -> dict:
    """Return the currently active environment info."""
    return {
        "environment": _active_env,
        "base_url":    TEST_WC_BASE,
        "debug_port":  DEBUG_PORT,
        "label":       ENVIRONMENTS[_active_env]["label"],
    }


# ── Edge management ───────────────────────────────────────────────────────────

def _edge_exe():
    for path in [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]:
        if os.path.exists(path):
            return path
    return None


def launch_edge(environment: str = None) -> dict:
    """
    Launch Edge on the debug port for the chosen environment, pointed at
    that environment's Windchill home page.

    If `environment` is provided it becomes the active environment before
    launching; otherwise the current active environment is used.
    """
    if environment:
        result = set_environment(environment)
        if not result["success"]:
            return result

    edge = _edge_exe()
    if not edge:
        raise RuntimeError("Microsoft Edge not found on this machine.")

    subprocess.Popen([
        edge,
        f"--remote-debugging-port={DEBUG_PORT}",
        f"--user-data-dir={_USER_DATA_DIR}",
        "--no-first-run",
        "--no-default-browser-check",
        "--new-window",
        "--auth-server-whitelist=*.volvo.net",
        "--auth-negotiate-delegate-whitelist=*.volvo.net",
        f"{TEST_WC_BASE}/app/",
    ])
    time.sleep(4)
    return {
        "success":     True,
        "environment": _active_env,
        "message": (
            f"Edge launched for {_active_env} Windchill on debug port {DEBUG_PORT} "
            f"(profile: {_USER_DATA_DIR}). "
            "Log in, then click Test Connection."
        ),
    }


def build_driver():
    """Attach Selenium to the running Edge session on the active environment's debug port."""
    from selenium import webdriver
    from selenium.webdriver.edge.options import Options

    opts = Options()
    opts.use_chromium = True
    opts.add_experimental_option("debuggerAddress", f"127.0.0.1:{DEBUG_PORT}")
    driver = webdriver.Edge(options=opts)
    driver.set_page_load_timeout(30)
    return driver


def test_connection() -> dict:
    """Return connection status dict for the active environment."""
    try:
        driver = build_driver()
        url    = driver.current_url
        title  = driver.title
        ok     = any(kw in url.lower() for kw in ("windchill", "volvo"))
        return {
            "success":     True,
            "connected":   ok,
            "environment": _active_env,
            "url":         url,
            "title":       title,
        }
    except Exception as exc:
        return {
            "success":     False,
            "connected":   False,
            "environment": _active_env,
            "message":     str(exc),
            "hint":        f"Make sure Edge is running with --remote-debugging-port={DEBUG_PORT}",
        }
