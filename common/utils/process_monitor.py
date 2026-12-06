"""
common/utils/process_monitor.py
==================================
Admin-only visibility into this platform's own server processes across the
3 known environments (dev/test/prod) — the "python app.py" process each
environment runs, plus, on Windows, the orphaned worker child a venv's
python.exe launcher can leave behind if only the parent stub gets killed
(a venv's Scripts\\python.exe re-launches the base interpreter as a child
process; Stop-Process on the stub alone leaves that child running and
still bound to the port — this tool exists to see and clean those up).

Intentionally scoped to ONLY python processes whose working directory is
one of KNOWN_ENVIRONMENTS — list_platform_processes() and kill_process()
will never touch anything outside those 3 folders, so this can't become a
general task manager.
"""

import os
import time

import psutil

# Absolute root folder for each environment this tool knows about. Update
# this if an environment folder is ever renamed or moved.
KNOWN_ENVIRONMENTS = {
    "dev": r"C:\Users\a447927\Desktop\vce_ops_platform_deva",
    "test": r"C:\Users\a447927\Desktop\vce_ops_platform_test",
    "prod": r"C:\Users\a447927\Desktop\vce_ops_platform_prod",
}


def _env_for_cwd(cwd):
    if not cwd:
        return None
    cwd_norm = os.path.normcase(os.path.normpath(cwd))
    for env, root in KNOWN_ENVIRONMENTS.items():
        if cwd_norm == os.path.normcase(os.path.normpath(root)):
            return env
    return None


def _is_orphan(p):
    """True if this process's parent is gone or isn't a python process —
    the signature of a venv worker child left behind after its launcher
    stub was killed directly instead of through this tool."""
    try:
        ppid = p.ppid()
        if not ppid or not psutil.pid_exists(ppid):
            return True
        return "python" not in (psutil.Process(ppid).name() or "").lower()
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return True


def list_platform_processes():
    """Returns one dict per python.exe process whose cwd is one of the 3
    known environment roots, sorted by environment then PID. Matched
    processes get a real (briefly-blocking) CPU% sample; this tool only
    ever matches a handful of processes, so the added latency is small."""
    matches = []
    for p in psutil.process_iter(["pid", "name"]):
        try:
            if "python" not in (p.info.get("name") or "").lower():
                continue
            env = _env_for_cwd(p.cwd())
            if env:
                matches.append((p, env))
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue

    # Prime cpu_percent() on every match first — it needs one throwaway
    # call before the interval-based one below returns a real number.
    for p, _ in matches:
        try:
            p.cpu_percent(interval=None)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    if matches:
        time.sleep(0.1)

    out = []
    for p, env in matches:
        try:
            with p.oneshot():
                out.append({
                    "pid": p.pid,
                    "ppid": p.ppid(),
                    "environment": env,
                    "cmdline": " ".join(p.cmdline() or []),
                    "cwd": p.cwd(),
                    "cpu_percent": round(p.cpu_percent(interval=None), 1),
                    "memory_mb": round(p.memory_info().rss / (1024 * 1024), 1),
                    "num_threads": p.num_threads(),
                    "uptime_seconds": round(time.time() - p.create_time()),
                    "status": p.status(),
                    "is_orphan": _is_orphan(p),
                })
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue

    out.sort(key=lambda r: (r["environment"], r["pid"]))
    return out


def kill_process(pid):
    """Kills `pid` only if it's a python.exe process whose cwd is one of
    the 3 known environment roots — refuses anything else, always.
    Returns (ok: bool, message: str)."""
    try:
        p = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return False, f"PID {pid}: no such process (already gone)."

    name = (p.name() or "").lower()
    if "python" not in name:
        return False, f"Refused: PID {pid} is '{p.name()}', not a python process."

    env = _env_for_cwd(p.cwd())
    if not env:
        return False, f"Refused: PID {pid} isn't running in a known environment folder."

    try:
        p.terminate()
        try:
            p.wait(timeout=3)
        except psutil.TimeoutExpired:
            p.kill()
        return True, f"Stopped PID {pid} ({env})."
    except psutil.NoSuchProcess:
        return True, f"PID {pid} was already gone."
    except psutil.AccessDenied:
        return False, f"Access denied killing PID {pid}."
