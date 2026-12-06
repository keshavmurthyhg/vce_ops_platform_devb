"""
wc_driver.py — Selenium Edge driver management for Windchill environments.

Supports TEST, QA, DEVA and PROD out of the box via set_environment(), plus any number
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
import urllib.request

from common.utils.windchill_env import BUILTIN_ENVIRONMENTS, DEFAULT_ENV_SEED
from common.tracker_timing_preferences import tracker_timing
from common.config import ENV as OPS_ENV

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
    port = 9228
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


def recover_surviving_window(driver, steps=None) -> str:
    """Rebind Selenium when a Windchill wizard closed its current tab.

    Windchill's ``Submit Later`` flow closes the named wizard window.  Edge
    can leave Selenium's current handle pointing at that closed web view even
    though the original search/product tab is still alive.  Probe the current
    view first, then select the newest surviving handle that accepts commands.
    """
    # Edge can briefly answer ``current_url`` for a web view that has already
    # disappeared.  Treat the current view as usable only while its handle is
    # still present in the browser's live handle list.
    try:
        current = driver.current_window_handle
        handles = list(driver.window_handles)
        if current in handles:
            _ = driver.current_url
            return current
    except Exception:
        handles = []

    last_error = None
    try:
        handles = list(driver.window_handles)
    except Exception as exc:
        handles = []
        last_error = exc
    for handle in reversed(handles):
        try:
            driver.switch_to.window(handle)
            _ = driver.current_url
            if steps is not None:
                steps.append("Recovered the surviving Windchill tab after the wizard closed")
            return handle
        except Exception as exc:
            last_error = exc

    # If Submit Later closed the only tracked web view, create a clean tab in
    # the same Edge session.  The caller will navigate it to the active
    # environment's Windchill URL immediately afterwards.
    try:
        driver.switch_to.new_window("tab")
        handle = driver.current_window_handle
        if steps is not None:
            steps.append("Opened a new Windchill tab after the wizard closed")
        return handle
    except Exception as exc:
        last_error = exc

    detail = f": {last_error}" if last_error else ""
    raise RuntimeError(f"Could not reuse or open a Windchill browser tab{detail}")


# ── Edge management ───────────────────────────────────────────────────────────

def _edge_exe():
    for path in [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]:
        if os.path.exists(path):
            return path
    return None


def debug_port_ready(timeout: float = 1.0) -> bool:
    """Return quickly when the active environment's Edge debug endpoint is usable."""
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{DEBUG_PORT}/json/version", timeout=timeout
        ) as response:
            return response.status == 200
    except Exception:
        return False


def _collapse_duplicate_windchill_tabs():
    """Keep one active Windchill tab after a fresh profile launch."""
    driver = build_driver()
    active = driver.current_window_handle
    expected_host = re.sub(r"^https?://", "", TEST_WC_BASE).split("/", 1)[0].casefold()
    matching = []
    for handle in driver.window_handles:
        driver.switch_to.window(handle)
        host = re.sub(r"^https?://", "", driver.current_url).split("/", 1)[0].casefold()
        if host == expected_host:
            matching.append(handle)
    if len(matching) < 2:
        return
    keep = active if active in matching else matching[-1]
    for handle in matching:
        if handle == keep:
            continue
        driver.switch_to.window(handle)
        driver.close()
    driver.switch_to.window(keep)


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
        "about:blank",
    ])
    edge_launch_timeout = tracker_timing("windchill_automation", "edge_launch_timeout")
    deadline = time.time() + edge_launch_timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{DEBUG_PORT}/json/version", timeout=1
            ):
                break
        except Exception:
            time.sleep(0.5)
    else:
        return {"success": False, "message": f"Edge debug port {DEBUG_PORT} did not start"}

    try:
        from windchill_monitoring.module.windchill_credentials import (
            authenticate_http_challenge,
        )
        authenticated = authenticate_http_challenge(
            DEBUG_PORT,
            timeout=tracker_timing("windchill_automation", "authentication_timeout"),
            navigate_url=f"{TEST_WC_BASE}/app/",
        )
    except Exception as exc:
        return {
            "success": False,
            "environment": _active_env,
            "message": f"Saved Windchill credential authentication failed: {exc}",
        }
    if not authenticated:
        return {
            "success": False,
            "environment": _active_env,
            "message": (
                "No saved Windchill credential was available for automatic "
                f"authentication on {TEST_WC_BASE}."
            ),
        }
    # Edge may restore the previous profile tab in addition to the page target
    # used for authentication. Normalize the fresh launch to one Windchill tab
    # so Selenium cannot attach to a stale duplicate.
    _collapse_duplicate_windchill_tabs()
    return {
        "success":     True,
        "environment": _active_env,
        "message": (
            f"Edge launched for {_active_env} Windchill on debug port {DEBUG_PORT} "
            f"(profile: {_USER_DATA_DIR}) and authenticated with the saved "
            "OPS Platform Windchill credential."
        ),
    }


def build_driver():
    """Attach Selenium to the running Edge session on the active environment's debug port."""
    if not debug_port_ready(timeout=2):
        raise RuntimeError(
            f"Edge debug port {DEBUG_PORT} is not available for {_active_env}. "
            "Launch Edge for this environment and sign in if prompted."
        )
    # A reusable Edge profile may already be stopped at Chromium's native
    # HTTP-auth dialog. Selenium cannot see or operate that browser chrome, so
    # install the DevTools auth handler and reload the target before attaching.
    # This also refreshes credentials changed in OPS Platform without requiring
    # the operator to close and relaunch Edge.
    from windchill_monitoring.module.windchill_credentials import (
        authenticate_http_challenge,
    )
    try:
        authenticated = authenticate_http_challenge(
            DEBUG_PORT,
            timeout=tracker_timing("windchill_automation", "authentication_timeout"),
            navigate_url=f"{TEST_WC_BASE}/app/",
        )
    except Exception as exc:
        raise RuntimeError(f"Saved Windchill credential authentication failed: {exc}") from exc
    if not authenticated:
        raise RuntimeError(
            "No saved Windchill credential was available for automatic "
            f"authentication on {TEST_WC_BASE}."
        )
    from selenium import webdriver
    from selenium.webdriver.edge.options import Options

    opts = Options()
    opts.use_chromium = True
    opts.add_experimental_option("debuggerAddress", f"127.0.0.1:{DEBUG_PORT}")
    driver = webdriver.Edge(options=opts)
    driver.set_page_load_timeout(30)
    # DCN automation uses its own Edge profiles/ports, so the monitoring
    # module's banner worker does not cover these tabs. Inject immediately in
    # the attached tab and keep a worker alive for refreshes and wizard popups.
    from common.utils.edge_banner import banner_script, ensure_banner_worker
    try:
        driver.execute_script(banner_script(OPS_ENV, DEBUG_PORT, _active_env))
    except Exception:
        pass
    ensure_banner_worker(DEBUG_PORT, OPS_ENV, _active_env)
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
