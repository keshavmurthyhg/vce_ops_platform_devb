"""
edge_manager.py — Centralized Edge debug session manager.

Launches Edge with --user-data-dir pointing to a dedicated automation profile
so it is completely isolated from the user's normal Edge browsing.
All scrapers import build_driver() from here instead of defining their own.
"""
import os
import subprocess
import threading
import time
import json
import urllib.request
from functools import wraps
from pathlib import Path

from common.utils.links import (
    AZURE_AUTOMATION_URL,
    PTC_AUTOMATION_URL,
    SNOW_AUTOMATION_URL,
    WINDCHILL_AUTOMATION_URL,
)

# DEV keeps its original port + profile — TEST (9223) and PROD (9224) were
# moved onto their own isolated ports so all three environments now have a
# unique port/profile pair and none of them collide with each other.
DEBUG_PORT = 9222
DEVTOOLS_HEALTH_TIMEOUT = 2.0
# Windchill's WVS URL commonly crosses several authenticated redirects before
# the monitor is usable.  The previous 30-second RemoteConnection timeout
# expired inside driver.get() even though the WVS collector itself permits a
# much longer load window.  Keep the transport timeout above the page-load
# timeout so Selenium can report a normal TimeoutException instead of an
# urllib3 HTTPConnectionPool read timeout that kills the complete WVS run.
SELENIUM_COMMAND_TIMEOUT = max(
    30.0, float(os.environ.get("WM_SELENIUM_COMMAND_TIMEOUT", "150") or 150)
)
SELENIUM_PAGE_LOAD_TIMEOUT = max(
    30.0, float(os.environ.get("WM_SELENIUM_PAGE_LOAD_TIMEOUT", "120") or 120)
)
# Keep the dedicated debug browser alive while an automation owns the shared
# lock, then close it shortly after the complete workflow (including Phase 2
# Failed-popup capture and history persistence) releases that lock.
EDGE_IDLE_CLOSE_SECONDS = max(
    0.0, float(os.environ.get("WM_EDGE_IDLE_CLOSE_SECONDS", "15") or 15)
)

# Every scraper (transaction filter, cadadmin checkout, WVS queue/stats)
# attaches its own Selenium session to this same DEBUG_PORT, i.e. they all
# drive the same physical Edge browser. Without serialization, one
# automation's driver.get()/switch_to.window() can steal or navigate away a
# tab that another automation is mid-use on. Callers must hold this lock for
# the full duration of any browser interaction.
class _CrossProcessRLock:
    """Re-entrant thread lock backed by an OS file lock.

    WM can be hosted by the root app, its standalone app, or a maintenance
    process. A plain threading.RLock cannot prevent one process from closing
    the shared debug Edge browser while another process is scraping it.
    """

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.RLock()
        self._owner = None
        self._depth = 0
        self._handle = None

    @staticmethod
    def _try_file_lock(handle):
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                return True
            except OSError:
                return False
        import fcntl
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

    @staticmethod
    def _file_unlock(handle):
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def acquire(self, blocking=True, timeout=-1):
        started = time.monotonic()
        local_timeout = timeout if blocking and timeout is not None and timeout >= 0 else -1
        if blocking:
            acquired = self._local.acquire(timeout=local_timeout)
        else:
            acquired = self._local.acquire(blocking=False)
        if not acquired:
            return False

        thread_id = threading.get_ident()
        if self._owner == thread_id:
            self._depth += 1
            return True

        handle = open(self.path, "a+b")
        if handle.seek(0, os.SEEK_END) == 0:
            handle.write(b"\0")
            handle.flush()
        while not self._try_file_lock(handle):
            if not blocking or (timeout is not None and timeout >= 0
                                and time.monotonic() - started >= timeout):
                handle.close()
                self._local.release()
                return False
            time.sleep(0.1)

        self._handle = handle
        self._owner = thread_id
        self._depth = 1
        return True

    def release(self):
        if self._owner != threading.get_ident() or self._depth < 1:
            raise RuntimeError("cannot release un-acquired WM automation lock")
        self._depth -= 1
        if self._depth == 0:
            self._file_unlock(self._handle)
            self._handle.close()
            self._handle = None
            self._owner = None
        self._local.release()

    def locked(self):
        if self._owner is not None:
            return True
        handle = open(self.path, "a+b")
        try:
            if handle.seek(0, os.SEEK_END) == 0:
                handle.write(b"\0")
                handle.flush()
            acquired = self._try_file_lock(handle)
            if acquired:
                self._file_unlock(handle)
            return not acquired
        finally:
            handle.close()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.release()


# A complete scheduler/Run Now workflow owns this lock across all of its
# steps. Individual scrapers also acquire it, so it is re-entrant within one
# thread and exclusive across every process that shares debug port 9223.
AUTOMATION_LOCK = _CrossProcessRLock(
    Path(__file__).resolve().parents[2] / "data" / "wm_automation.lock"
)

# A composite collector may call other collectors that are independently
# exposed as tracker entry points.  Keep one browser lifecycle for the whole
# call tree: nested entry points reuse the parent's Edge process instead of
# restarting it and leaving one bootstrap tab per child collector.
_TRACKER_LIFECYCLE = threading.local()
_IDLE_WATCHDOG_LOCK = threading.Lock()
_idle_watchdog = None
_preserve_next_idle = False


def preserve_edge_for_manual_review() -> None:
    """Keep the current automation browser open after its lock is released.

    Interactive workflows such as a prefilled ServiceNow form must survive the
    normal idle cleanup so the operator can review and submit them manually.
    The request is consumed by the current watchdog; a later automation run
    starts a fresh watchdog and therefore retains the usual cleanup behavior.
    """
    global _preserve_next_idle
    with _IDLE_WATCHDOG_LOCK:
        _preserve_next_idle = True


def serialized_automation_sequence(func):
    """Prevent another browser automation from interleaving workflow steps."""
    @wraps(func)
    def wrapper(*args, **kwargs):
        with AUTOMATION_LOCK:
            return func(*args, **kwargs)
    return wrapper

EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]

# Dedicated profile — Selenium can only see windows in THIS profile,
# never the user's normal Edge tabs.
AUTOMATION_PROFILE = os.path.join(
    os.environ.get("LOCALAPPDATA", r"C:\Users\Default\AppData\Local"),
    f"WindchillAutomationEdge_{DEBUG_PORT}"
)

# Preserve the normal automation profile if it is locked or corrupted. This
# alternate profile avoids deleting a saved Windchill session or touching the
# user's ordinary Edge profile.
RECOVERY_AUTOMATION_PROFILE = os.path.join(
    os.environ.get("LOCALAPPDATA", r"C:\Users\Default\AppData\Local"),
    f"WindchillAutomationEdge_Recovered_{DEBUG_PORT}"
)

WINDCHILL_BASE = WINDCHILL_AUTOMATION_URL

# One durable landing tab per authenticated application.  All scheduled
# browser automations share this Edge profile, so these tabs preserve their
# cookies while transient report/pop-up tabs are removed after a run.
APPLICATION_TABS = {
    "ptc": {
        "url": PTC_AUTOMATION_URL,
        "hosts": ("ptc.com", "support.ptc.com"),
    },
    "snow": {
        "url": SNOW_AUTOMATION_URL,
        "hosts": ("service-now.com",),
    },
    "azure": {
        "url": AZURE_AUTOMATION_URL,
        "hosts": ("dev.azure.com", "visualstudio.com"),
    },
    "windchill": {
        "url": WINDCHILL_BASE,
        "hosts": (
            "vcewindchill.got.volvo.net",
            "testvcewindchill.got.volvo.net",
            "qavcewindchill.got.volvo.net",
            "devavcewindchill.got.volvo.net",
        ),
    },
}


def _application_for_url(url: str) -> str | None:
    """Classify a tab using its URL, including common authentication URLs."""
    value = (url or "").lower()
    return next((key for key, spec in APPLICATION_TABS.items()
                 if any(host in value for host in spec["hosts"])), None)


def _edge_launch_url(start_url: str | None) -> str:
    """Choose the initial page without applying Windchill auth to other trackers."""
    url = start_url or WINDCHILL_BASE
    return "about:blank" if _application_for_url(url) == "windchill" else url


def preserve_application_tabs(driver) -> dict[str, str]:
    """Leave exactly one Windchill tab after an automation run.

    The application needed by a run is opened on demand by that collector's
    ``ensure_edge_debug_ready(start_url=...)`` call.  Keeping SNOW, PTC and
    Azure tabs permanently made every launcher look as though it started all
    automations, even though those collectors may run only daily or manually.
    Windchill is the sole persistent tab because its monitoring runs hourly.

    This automation profile is dedicated to Selenium, so every other tab
    (including unrelated, transient and duplicate tabs) is safe to close.
    """
    kept = {}
    handles = list(driver.window_handles)
    # Find an existing Windchill tab before closing anything. Chromium closes
    # the whole browser when its final tab is closed, so when none exists we
    # reuse one current tab as the new Windchill landing page.
    windchill_handle = None
    for handle in handles:
        try:
            driver.switch_to.window(handle)
            if _application_for_url(driver.current_url) == "windchill":
                windchill_handle = handle
                break
        except Exception as exc:
            print(f"[EdgeManager] Could not inspect tab {handle}: {exc}")

    if windchill_handle is None and handles:
        windchill_handle = handles[0]
        driver.switch_to.window(windchill_handle)
        driver.get(APPLICATION_TABS["windchill"]["url"])
        print("[EdgeManager] Reused a tab for persistent windchill.")

    for handle in list(driver.window_handles):
        try:
            if handle == windchill_handle:
                kept["windchill"] = handle
                continue
            driver.switch_to.window(handle)
            driver.close()
        except Exception as exc:
            print(f"[EdgeManager] Could not inspect/close tab {handle}: {exc}")

    if "windchill" not in kept:
        spec = APPLICATION_TABS["windchill"]
        driver.switch_to.new_window("tab")
        handle = driver.current_window_handle
        driver.get(spec["url"])
        kept["windchill"] = handle
        print("[EdgeManager] Opened persistent windchill tab.")

    driver.switch_to.window(kept["windchill"])
    return kept


def close_stale_blank_tabs(driver) -> int:
    """Remove launch-only blank tabs once a real application tab exists.

    Windchill starts on ``about:blank`` so CDP can install the HTTP-auth
    handler before the first protected request.  Edge can occasionally keep
    that bootstrap target when the authenticated navigation is handed to a
    different target.  Because every scheduled tracker attaches a new
    WebDriver, those otherwise harmless targets used to accumulate visibly.

    Never close the only tab (or all tabs): Chromium exits when its final page
    target is closed, and a sole blank tab is still needed during bootstrap.
    """
    handles = list(driver.window_handles)
    if len(handles) < 2:
        return 0

    original_handle = getattr(driver, "current_window_handle", None)
    blank_handles = []
    nonblank_handles = []
    for handle in handles:
        try:
            driver.switch_to.window(handle)
            url = (driver.current_url or "").strip().lower()
            if url in {"about:blank", "edge://newtab/", "edge://newtab"}:
                blank_handles.append(handle)
            else:
                nonblank_handles.append(handle)
        except Exception as exc:
            print(f"[EdgeManager] Could not inspect possible blank tab {handle}: {exc}")

    if not nonblank_handles:
        if original_handle in handles:
            driver.switch_to.window(original_handle)
        return 0

    closed = 0
    for handle in blank_handles:
        try:
            driver.switch_to.window(handle)
            driver.close()
            closed += 1
        except Exception as exc:
            print(f"[EdgeManager] Could not close stale blank tab {handle}: {exc}")

    remaining = list(driver.window_handles)
    restore_handle = (
        original_handle if original_handle in remaining else nonblank_handles[0]
    )
    driver.switch_to.window(restore_handle)
    if closed:
        print(f"[EdgeManager] Closed {closed} stale launch blank tab(s).")
    return closed


def wait_for_windchill_credentials(driver, timeout: float = 300) -> str:
    """Keep one Windchill tab open while the user completes authentication."""
    from windchill_monitoring.module.windchill_credentials import sign_in_if_needed

    kept = preserve_application_tabs(driver)
    handle = kept["windchill"]
    deadline = time.time() + timeout
    authenticated_checks = 0
    print("[EdgeManager] Waiting for Windchill credentials before automation...")
    automatic_sign_in_attempted = False
    while time.time() < deadline:
        try:
            driver.switch_to.window(handle)
            url = (driver.current_url or "").lower()
            ready = driver.execute_script("return document.readyState") == "complete"
            has_password = bool(driver.find_elements("css selector", "input[type='password']"))
            if has_password and not automatic_sign_in_attempted:
                automatic_sign_in_attempted = True
                if sign_in_if_needed(driver):
                    print("[EdgeManager] Submitted saved Windchill credentials.")
                    time.sleep(2)
                    continue
            authenticated = (
                "vcewindchill.got.volvo.net/windchill" in url
                and ready
                and not has_password
            )
            authenticated_checks = authenticated_checks + 1 if authenticated else 0
            if authenticated_checks >= 2:
                print("[EdgeManager] Windchill credentials are active.")
                return handle
        except Exception:
            authenticated_checks = 0
        time.sleep(2)
    raise RuntimeError(
        "Timed out waiting for Windchill sign-in. Complete the credentials in "
        "the single open Windchill tab, then run the automation again."
    )


def is_debug_port_alive(timeout: float = 1.5) -> bool:
    """Return True only when Edge's DevTools endpoint is responsive.

    A TCP connect is not a sufficient health check: a disconnected/hung Edge
    process can keep the port listening while every Selenium session fails.
    /json/version is cheap and proves that DevTools can still answer requests.
    """
    try:
        request = urllib.request.Request(
            f"http://127.0.0.1:{DEBUG_PORT}/json/version",
            headers={"Connection": "close"},
        )
        with urllib.request.urlopen(
            request, timeout=min(timeout, DEVTOOLS_HEALTH_TIMEOUT)
        ) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if not payload.get("webSocketDebuggerUrl"):
            return False
        # The browser may already have been running before this app process
        # started, so use every successful health check to ensure PROD's
        # environment label is also being maintained on its current/new tabs.
        from common.config import ENV
        from common.utils.edge_banner import ensure_banner_worker
        ensure_banner_worker(DEBUG_PORT, ENV)
        return True
    except (OSError, ValueError, json.JSONDecodeError):
        return False


def close_edge_debug(timeout: float = 8) -> bool:
    """Close only the Edge browser attached to this manager's debug port.

    ``Browser.close`` is sent to the DevTools browser endpoint, which scopes
    shutdown to the dedicated automation instance and cannot close the user's
    ordinary Edge profile.
    """
    if not is_debug_port_alive():
        # Also remove a launch that displayed a window but never succeeded in
        # binding the debug port (the usual source of a leftover blank tab).
        _terminate_dedicated_edge_processes()
        return True
    connection = None
    devtools_close_sent = False
    try:
        import websocket

        request = urllib.request.Request(
            f"http://127.0.0.1:{DEBUG_PORT}/json/version",
            headers={"Connection": "close"},
        )
        with urllib.request.urlopen(request, timeout=2) as response:
            payload = json.loads(response.read().decode("utf-8"))
        browser_socket = payload.get("webSocketDebuggerUrl")
        if not browser_socket:
            raise RuntimeError("DevTools did not provide a browser WebSocket URL")
        connection = websocket.create_connection(
            browser_socket, timeout=2, suppress_origin=True
        )
        connection.send(json.dumps({"id": 1, "method": "Browser.close"}))
        devtools_close_sent = True
    except Exception as exc:
        print(f"[EdgeManager] Could not close Edge debug session: {exc}")
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass

    # Give a successfully submitted Browser.close time to drain. If DevTools
    # rejected the request, go directly to the process-scoped fallback.
    deadline = time.monotonic() + (timeout if devtools_close_sent else 0)
    while time.monotonic() < deadline:
        if not is_debug_port_alive(timeout=0.5):
            # A primary-profile launch can create a visible Edge window but
            # fail to bind the debug port; ensure_edge_debug_ready() then
            # starts the recovery profile. Browser.close only reaches the
            # recovery browser, leaving that failed primary launch behind as
            # an about:blank window. Sweep both dedicated profile trees after
            # DevTools closes so no automation window survives the tracker.
            _terminate_dedicated_edge_processes()
            print(f"[EdgeManager] Edge debug session on port {DEBUG_PORT} closed.")
            return True
        time.sleep(0.25)
    print(
        f"[EdgeManager] DevTools shutdown did not close port {DEBUG_PORT}; "
        "terminating the dedicated automation-profile process tree."
    )
    if not _terminate_dedicated_edge_processes():
        return False
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not is_debug_port_alive(timeout=0.5):
            print(f"[EdgeManager] Dedicated Edge process on port {DEBUG_PORT} closed.")
            return True
        time.sleep(0.25)
    return False


def _terminate_dedicated_edge_processes() -> bool:
    """Terminate only Edge trees launched with this manager's debug port/profile."""
    try:
        import psutil

        port_arg = f"--remote-debugging-port={DEBUG_PORT}".lower()
        profile_markers = {
            os.path.normcase(os.path.abspath(AUTOMATION_PROFILE)),
            os.path.normcase(os.path.abspath(RECOVERY_AUTOMATION_PROFILE)),
        }
        # When the Flask scheduler runs as LocalSystem, launch_edge_debug()
        # relocates these profiles into the interactive desktop user's
        # LOCALAPPDATA.  The module-level absolute paths still point at the
        # service account, so comparing only those paths misses the visible
        # Edge processes and leaves their about:blank windows behind.  The
        # profile directory names and debug port are unique to this manager;
        # accept the same names under either account's LOCALAPPDATA.
        profile_names = {
            os.path.normcase(os.path.basename(marker.rstrip("\\/")))
            for marker in profile_markers
        }
        roots = []
        for process in psutil.process_iter(["name", "cmdline"]):
            try:
                if (process.info.get("name") or "").lower() != "msedge.exe":
                    continue
                arguments = process.info.get("cmdline") or []
                command = " ".join(arguments)
                normalized = os.path.normcase(command)
                profile_matches = any(marker in normalized for marker in profile_markers)
                if not profile_matches:
                    for argument in arguments:
                        if not str(argument).lower().startswith("--user-data-dir="):
                            continue
                        profile_path = str(argument).split("=", 1)[1].strip('"')
                        profile_matches = (
                            os.path.normcase(os.path.basename(profile_path.rstrip("\\/")))
                            in profile_names
                        )
                        break
                if port_arg in command.lower() and profile_matches:
                    roots.append(process)
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                continue

        if not roots:
            print("[EdgeManager] No matching dedicated Edge process was found.")
            return False

        targets = []
        for root in roots:
            try:
                targets.extend(root.children(recursive=True))
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                pass
            targets.append(root)
        unique = {process.pid: process for process in targets}
        for process in unique.values():
            try:
                process.terminate()
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                pass
        _, alive = psutil.wait_procs(list(unique.values()), timeout=3)
        for process in alive:
            try:
                process.kill()
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                pass
        return True
    except Exception as exc:
        print(f"[EdgeManager] Dedicated Edge process cleanup failed: {exc}")
        return False


def _idle_shutdown_worker() -> None:
    """Close Edge after a completed automation leaves the shared lock idle."""
    if EDGE_IDLE_CLOSE_SECONDS <= 0:
        return
    global _preserve_next_idle
    observed_automation = False
    idle_since = None
    while is_debug_port_alive():
        if AUTOMATION_LOCK.locked():
            observed_automation = True
            idle_since = None
        elif observed_automation:
            with _IDLE_WATCHDOG_LOCK:
                if _preserve_next_idle:
                    _preserve_next_idle = False
                    return
            idle_since = idle_since or time.monotonic()
            if time.monotonic() - idle_since >= EDGE_IDLE_CLOSE_SECONDS:
                # Recheck while holding the automation lock. A new KPI click
                # or scheduled run may have started during the grace period.
                if AUTOMATION_LOCK.acquire(blocking=False):
                    try:
                        close_edge_debug()
                    finally:
                        AUTOMATION_LOCK.release()
                    return
                idle_since = None
        time.sleep(0.5)


def ensure_idle_shutdown_watchdog() -> None:
    """Start one lifecycle watcher for the current Edge debug process."""
    global _idle_watchdog
    if EDGE_IDLE_CLOSE_SECONDS <= 0:
        return
    with _IDLE_WATCHDOG_LOCK:
        if _idle_watchdog is not None and _idle_watchdog.is_alive():
            return
        _idle_watchdog = threading.Thread(
            target=_idle_shutdown_worker,
            name=f"edge-idle-shutdown-{DEBUG_PORT}",
            daemon=True,
        )
        _idle_watchdog.start()


def _find_edge_exe() -> str | None:
    return next((p for p in EDGE_PATHS if os.path.exists(p)), None)


def _is_local_system() -> bool:
    """Inspect the process token; SYSTEM's USERNAME may be the machine name."""
    if os.name != "nt":
        return False
    import win32api
    import win32con
    import win32security

    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    try:
        sid, _ = win32security.GetTokenInformation(token, win32security.TokenUser)
        return win32security.ConvertSidToStringSid(sid) == "S-1-5-18"
    finally:
        token.Close()


def _interactive_user_context():
    """Return an active desktop user's token/environment when running as SYSTEM."""
    if not _is_local_system():
        return None
    try:
        import win32profile
        import win32ts

        sessions = win32ts.WTSEnumerateSessions(None, 1, 0)
        active = [s["SessionId"] for s in sessions
                  if s["State"] == win32ts.WTSActive and s["SessionId"] != 0]
        console = win32ts.WTSGetActiveConsoleSessionId()
        if console in active:
            session_id = console
        elif len(active) == 1:
            session_id = active[0]
        else:
            raise RuntimeError("No unambiguous active Windows desktop. Log in to the PROD host and retry.")
        token = win32ts.WTSQueryUserToken(session_id)
        try:
            environment = win32profile.CreateEnvironmentBlock(token, False)
            if not _env_value(environment, "LOCALAPPDATA"):
                raise RuntimeError("The desktop user's LOCALAPPDATA is unavailable.")
            return token, environment
        except Exception:
            token.Close()
            raise
    except Exception as e:
        raise RuntimeError(f"Could not obtain the interactive user token: {e}") from e


def _env_value(environment, name: str) -> str | None:
    """Read a case-insensitive value from a Windows environment mapping."""
    name = name.upper()
    return next((str(v) for k, v in environment.items() if str(k).upper() == name), None)


def _spawn_edge(cmd: list[str], user_context=None) -> None:
    """Start Edge normally, or on the active desktop when hosted by SYSTEM."""
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    if user_context is None:
        try:
            subprocess.Popen(cmd, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB)
        except OSError as e:
            print(f"[EdgeManager] Breakaway launch failed ({e}) — retrying without job breakaway.")
            subprocess.Popen(cmd, creationflags=flags)
        return

    import win32con
    import win32process

    token, environment = user_context
    startup = win32process.STARTUPINFO()
    startup.lpDesktop = r"winsta0\default"
    try:
        process_info = win32process.CreateProcessAsUser(
            token, None, subprocess.list2cmdline(cmd), None, None, False,
            flags | win32con.CREATE_UNICODE_ENVIRONMENT,
            environment, None, startup,
        )
        process_info[0].Close()
        process_info[1].Close()
    finally:
        token.Close()


def launch_edge_debug(start_url: str | None = None, profile_dir: str | None = None) -> bool:
    """
    Launch Edge in debug mode using the dedicated automation profile.
    This process is completely separate from the user's normal Edge:
    - different user-data-dir → different cookies, tabs, windows
    - Selenium on DEBUG_PORT ONLY sees windows in this automation profile
    Returns True if the process was started, False if Edge exe not found.
    """
    edge_exe = _find_edge_exe()
    if not edge_exe:
        print("[EdgeManager] ERROR: Microsoft Edge not found.")
        return False

    url = start_url or WINDCHILL_BASE
    try:
        user_context = _interactive_user_context()
    except Exception as e:
        print(f"[EdgeManager] ERROR: {e}")
        return False
    if user_context is not None:
        local_app_data = _env_value(user_context[1], "LOCALAPPDATA")
        if local_app_data:
            profile_dir = os.path.join(
                local_app_data, os.path.basename(profile_dir or AUTOMATION_PROFILE)
            )
    profile_dir = profile_dir or AUTOMATION_PROFILE
    cmd = [
        edge_exe,
        f"--remote-debugging-port={DEBUG_PORT}",
        "--remote-debugging-address=127.0.0.1",
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-background-networking",
        # The scrapers drive whichever tab is current via CDP, but that tab is
        # often not the one visually on top (user has other tabs/windows in
        # front). Chromium throttles JS timers and defers rendering for tabs
        # it considers backgrounded/occluded — which breaks Windchill's ExtJS
        # menus (Actions, filter dropdowns, Filter Transaction) since they
        # render on a showDelay timer that never fires while throttled. These
        # flags disable that throttling so automation works the same whether
        # or not its tab happens to be the one on screen.
        "--disable-background-timer-throttling",
        "--disable-backgrounding-occluded-windows",
        "--disable-renderer-backgrounding",
        "--disable-features=CalculateNativeWinOcclusion,IntensiveWakeUpThrottling",
        # Windchill must start blank so wait_for_debug_port() can install its
        # HTTP-auth handler before the first request. Other trackers have no
        # such challenge and must open their requested URL directly; leaving
        # them on the temporary blank target can race Selenium attachment.
        _edge_launch_url(url),
    ]
    print(f"[EdgeManager] Launching Edge (automation profile) on port {DEBUG_PORT}…")
    print(f"[EdgeManager] Profile dir: {profile_dir}")
    try:
        _spawn_edge(cmd, user_context)
    except Exception as e:
        print(f"[EdgeManager] ERROR: Failed to launch Edge: {e}")
        return False
    return True


def wait_for_debug_port(
    timeout: float = 25,
    poll: float = 1.0,
    start_url: str | None = None,
) -> bool:
    """Block until the debug port is accepting connections or timeout."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if is_debug_port_alive():
            print(f"[EdgeManager] Debug port {DEBUG_PORT} ready.")
            requested_url = start_url or WINDCHILL_BASE
            if _application_for_url(requested_url) == "windchill":
                try:
                    from windchill_monitoring.module.windchill_credentials import (
                        authenticate_http_challenge,
                    )
                    if authenticate_http_challenge(
                        DEBUG_PORT,
                        navigate_url=requested_url,
                    ):
                        print("[EdgeManager] Submitted saved credentials to the Windchill HTTP challenge.")
                except Exception as exc:
                    print(f"[EdgeManager] Saved credential submission was unavailable: {exc}")
                    # A Windchill-scoped browser must never remain parked at
                    # an interactive credential prompt.
                    close_edge_debug()
                    return False
            ensure_idle_shutdown_watchdog()
            return True
        time.sleep(poll)
    print(f"[EdgeManager] Timed out waiting for debug port after {timeout}s.")
    return False


def _synchronize_windchill_http_auth(start_url: str | None = None) -> bool:
    """Resolve Windchill's native HTTP challenge before Selenium attaches."""
    requested_url = start_url or WINDCHILL_BASE
    if _application_for_url(requested_url) != "windchill":
        return True
    try:
        from windchill_monitoring.module.windchill_credentials import (
            authenticate_http_challenge,
        )
        return bool(authenticate_http_challenge(
            DEBUG_PORT,
            navigate_url=requested_url,
        ))
    except Exception as exc:
        print(f"[EdgeManager] Saved credential submission was unavailable: {exc}")
        return False


def ensure_edge_debug_ready(start_url: str | None = None, wait_secs: float = 25) -> bool:
    """
    Ensure the Edge debug session is running.
    If the port is already alive → do nothing (already up).
    If not → launch Edge with the automation profile and wait.
    Returns True if the session is ready, False on failure.
    """
    if is_debug_port_alive():
        print(f"[EdgeManager] Edge debug already running on port {DEBUG_PORT}.")
        # ``fresh_edge_for_tracker`` authenticated and navigated before it
        # entered the collector.  Nested/local readiness helpers must not
        # repeat that navigation; they only need the live DevTools endpoint.
        lifecycle_active = getattr(_TRACKER_LIFECYCLE, "depth", 0) > 0
        if not lifecycle_active and not _synchronize_windchill_http_auth(start_url):
            return False
        ensure_idle_shutdown_watchdog()
        return True
    print("[EdgeManager] Debug port not available — auto-launching Edge…")
    launched = launch_edge_debug(start_url)
    if not launched:
        # A failed spawn can still create a visible automation-profile window
        # without binding DevTools. It is outside the tracker's later
        # try/finally lifecycle, so clean it here.
        close_edge_debug()
        return False
    primary_wait = min(wait_secs, 10)
    if wait_for_debug_port(timeout=primary_wait, start_url=start_url or WINDCHILL_BASE):
        return True

    # Edge exits without binding a port when this profile's SingletonLock is
    # held or unusable. Retry separately rather than destroying the profile.
    print("[EdgeManager] Primary profile did not start; trying recovery profile…")
    launched = launch_edge_debug(start_url, profile_dir=RECOVERY_AUTOMATION_PROFILE)
    ready = launched and wait_for_debug_port(
        timeout=max(wait_secs - primary_wait, 1),
        start_url=start_url or WINDCHILL_BASE,
    )
    if not ready:
        # PTC and ServiceNow normally navigate directly. If Edge fails before
        # DevTools attaches, that failed launch can remain as about:blank.
        # Sweep both dedicated profile process trees before returning failure.
        close_edge_debug()
    return bool(ready)


def restart_edge_debug(start_url: str | None = None, wait_secs: float = 25) -> bool:
    """Restart the dedicated automation browser with its persistent profile.

    Rebuilding a WebDriver does not clear stale Chromium targets because it
    attaches to the same browser process. A process restart does, while the
    dedicated user-data directory preserves Windchill cookies and settings.
    """
    if not close_edge_debug():
        raise RuntimeError(
            f"Could not close the Edge automation browser on port {DEBUG_PORT}."
        )
    return ensure_edge_debug_ready(start_url=start_url, wait_secs=wait_secs)


def fresh_edge_for_tracker(start_url: str):
    """Run one tracker in one browser opened directly at its required URL.

    Any previous automation browser is closed before launch. The tracker uses
    the launch tab and the browser is normally closed when it finishes, so the
    next tracker cannot inherit windows or DevTools targets from this one.
    """
    def decorate(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            if getattr(_TRACKER_LIFECYCLE, "depth", 0):
                _TRACKER_LIFECYCLE.depth += 1
                try:
                    return func(*args, **kwargs)
                finally:
                    _TRACKER_LIFECYCLE.depth -= 1

            # Restarting is itself a destructive browser operation.  It must
            # be serialized with the complete tracker lifecycle, not done
            # before the decorated collector acquires this lock internally.
            # Otherwise a second scheduled/Run Now tracker can issue
            # Browser.close while the first tracker is waiting for results.
            with AUTOMATION_LOCK:
                if not restart_edge_debug(start_url=start_url):
                    raise RuntimeError(
                        f"Could not start Edge for tracker {func.__name__}."
                    )
                tracker_error = None
                _TRACKER_LIFECYCLE.depth = 1
                _TRACKER_LIFECYCLE.start_url = start_url
                _TRACKER_LIFECYCLE.tab_normalized = False
                try:
                    return func(*args, **kwargs)
                except BaseException as exc:
                    tracker_error = exc
                    raise
                finally:
                    try:
                        if close_edge_debug():
                            print(f"[EdgeManager] Closed Edge after {func.__name__}.")
                        else:
                            print(
                                f"[EdgeManager] Edge cleanup after {func.__name__} "
                                "did not complete; result preserved."
                            )
                    except Exception as close_error:
                        if tracker_error is None:
                            raise
                        print(
                            f"[EdgeManager] Edge cleanup after {func.__name__} also failed: "
                            f"{close_error}"
                        )
                    finally:
                        _TRACKER_LIFECYCLE.depth = 0
                        _TRACKER_LIFECYCLE.start_url = None
                        _TRACKER_LIFECYCLE.tab_normalized = False
        return wrapper
    return decorate


def build_driver(apply_saved_credentials: bool = True):
    """
    Return a Selenium WebDriver attached to the running Edge debug session.
    Raises WebDriverException if no session is available on DEBUG_PORT.
    """
    from selenium import webdriver
    from selenium.webdriver.edge.options import Options
    from selenium.webdriver.edge.service import Service
    opts = Options()
    opts.use_chromium = True
    opts.add_experimental_option("debuggerAddress", f"127.0.0.1:{DEBUG_PORT}")
    # Selenium defaults to inheriting handles on Windows. An orphaned driver
    # can then retain Flask's listening socket after the server exits, leaving
    # port 5000 accepting connections without a process serving requests.
    # No executable_path is intentional: Edge is updated by corporate policy,
    # so Selenium Manager must resolve a driver matching the installed browser.
    service = Service(popen_kw={"close_fds": True})
    driver = webdriver.Edge(options=opts, service=service)
    prepare_tracker_driver(driver)
    # Apply the timeout after Selenium has constructed its RemoteConnection.
    # Selenium versions deployed in PROD do not all expose _client_config as a
    # class attribute, so touching RemoteConnection._client_config before this
    # point prevents the driver from attaching at all.
    executor = driver.command_executor
    client_config = getattr(executor, "_client_config", None)
    if client_config is not None:
        client_config.timeout = SELENIUM_COMMAND_TIMEOUT
    else:
        # Compatibility path for older Selenium releases.
        executor.set_timeout(SELENIUM_COMMAND_TIMEOUT)
    driver.set_page_load_timeout(SELENIUM_PAGE_LOAD_TIMEOUT)
    # Heal a stale browser-wide CDP destination left by an interrupted or old
    # collector run.  Individual collectors may override this while active,
    # but must restore a durable destination before deleting temporary paths.
    from common.utils.browser_downloads import restore_durable_download_directory
    restore_durable_download_directory(driver)
    # Authentication can hand navigation from the deliberately blank launch
    # target to another page target. Remove the abandoned bootstrap tabs on
    # every attach so hourly/scheduled runs cannot accumulate them.
    close_stale_blank_tabs(driver)
    try:
        from windchill_monitoring.module.windchill_credentials import sign_in_if_needed
        if apply_saved_credentials and sign_in_if_needed(driver):
            print("[EdgeManager] Submitted saved credentials for the current application.")
    except Exception as exc:
        # Attaching to the browser must still succeed when no credential is
        # configured or the current page uses SSO/MFA instead of an HTML form.
        print(f"[EdgeManager] Saved HTML credential submission was unavailable: {exc}")
    return driver


def _normalized_navigation_url(value: str | None) -> str:
    """Normalize only harmless trailing-slash differences for reload checks."""
    return str(value or "").strip().rstrip("/")


def prepare_tracker_driver(driver):
    """Apply the active tracker lifecycle's single-tab/navigation contract.

    Authentication may hand a fresh launch from one Chromium target to a
    second non-blank target.  Keep the target WebDriver currently controls and
    close its siblings once per outer lifecycle.  Also make exact repeated
    ``driver.get()`` calls idempotent so legacy collectors cannot reload the
    URL that the lifecycle has already authenticated and opened.
    """
    if getattr(_TRACKER_LIFECYCLE, "depth", 0) <= 0:
        return driver

    if not getattr(_TRACKER_LIFECYCLE, "tab_normalized", False):
        handles = list(driver.window_handles)
        retained = getattr(driver, "current_window_handle", None)
        if retained not in handles and handles:
            retained = handles[-1]
        closed = 0
        for handle in handles:
            if handle == retained:
                continue
            try:
                driver.switch_to.window(handle)
                driver.close()
                closed += 1
            except Exception as exc:
                print(f"[EdgeManager] Could not close duplicate tracker tab {handle}: {exc}")
        if retained is not None:
            driver.switch_to.window(retained)
        _TRACKER_LIFECYCLE.tab_normalized = True
        print(f"[EdgeManager] Tracker retained one authenticated tab; closed {closed} duplicate(s).")

    if not getattr(driver, "_tracker_navigation_guard", False):
        original_get = driver.get

        def get_once(url):
            try:
                current = _normalized_navigation_url(driver.current_url)
            except Exception:
                current = ""
            requested = _normalized_navigation_url(url)
            if current and current == requested:
                print(f"[EdgeManager] Reusing already loaded tracker URL: {url}")
                return None
            return original_get(url)

        driver.get = get_once
        driver._tracker_navigation_guard = True
    return driver


_FOREGROUND_PS = r"""
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class WCWin32 {{
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
}}
"@
$matches = Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" | Where-Object {{
    $_.CommandLine -like '*{port}*' -and $_.CommandLine -like '*{profile_marker}*'
}}
foreach ($m in $matches) {{
    $proc = Get-Process -Id $m.ProcessId -ErrorAction SilentlyContinue
    if ($proc -and $proc.MainWindowHandle -ne 0) {{
        [WCWin32]::ShowWindow($proc.MainWindowHandle, 9) | Out-Null
        [WCWin32]::SetForegroundWindow($proc.MainWindowHandle) | Out-Null
        Write-Output "activated"
        break
    }}
}}
"""


def bring_edge_to_foreground(timeout: float = 10) -> bool:
    """
    Selenium's switch_to.window() and CDP's Page.bringToFront only change
    which tab/target the browser itself considers "active" — neither
    reliably raises the actual OS-level window above whatever else has
    focus. In a multi-step automation, a later step can run against a
    genuinely backgrounded renderer (a different tab/window left on top by
    an earlier step) and silently fail or time out — screenshot capture,
    ExtJS hover-menus, XLSX download completion — even though Selenium
    considers the right tab "current". This shells out to PowerShell's
    user32.dll SetForegroundWindow (no new Python dependency) to actually
    raise the window, filtered to the msedge.exe process launched with
    THIS automation's debug port + profile dir specifically, so it can
    never touch the user's own normal Edge windows or another automation
    profile's window.
    """
    profile_marker = os.path.basename(AUTOMATION_PROFILE)
    script = _FOREGROUND_PS.format(port=DEBUG_PORT, profile_marker=profile_marker)
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            capture_output=True, text=True, timeout=timeout
        )
        if "activated" in (result.stdout or ""):
            return True
        print(f"[EdgeManager] Foreground activation: no matching window found. "
              f"stderr={(result.stderr or '').strip()[:200]}")
        return False
    except Exception as e:
        print(f"[EdgeManager] Foreground activation failed: {e}")
        return False
