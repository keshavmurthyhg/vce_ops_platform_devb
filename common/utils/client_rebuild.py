"""
common/utils/client_rebuild.py
==================================
Admin-triggered rebuild of the standalone desktop clients (client_prod.py /
client_picker.py — see client/README.md) after this machine's LAN IP drifts.
common/utils/host_status.py only *flags* that drift on the Process Monitor
page; this is what actually fixes it — without an admin needing to open a
terminal, hand-edit the fallback host list, run PyInstaller + Inno Setup,
and zip the result themselves.

Reuses CLIENT_PROD_PY (the absolute path to the sibling client project) and
the outbound-interface IP detection from host_status.py, so there is one
place to update if that project ever moves.
"""

import ast
import os
import re
import subprocess
import zipfile
import io

from common.utils.host_status import CLIENT_PROD_PY, _current_lan_ip

CLIENT_DIR = os.path.dirname(CLIENT_PROD_PY)
CLIENT_PICKER_PY = os.path.join(CLIENT_DIR, "client_picker.py")
VENV_PYTHON = os.path.join(CLIENT_DIR, "venv", "Scripts", "python.exe")
ICON_PATH = os.path.join(CLIENT_DIR, "icon.ico")
# %LOCALAPPDATA% is per-user, same as where the "Rebuilding" section of
# client/README.md points — matches how this was built by hand.
ISCC_EXE = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Inno Setup 6", "ISCC.exe")

_IP_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")

# Captures the list literal after "PROD_HOSTS =" / "HOSTS =" so a new IP can
# be spliced in without disturbing the rest of the line (comments above it,
# PROD_PORT on the line below, etc.).
_PROD_HOSTS_RE = re.compile(r"(PROD_HOSTS\s*=\s*\[)([^\]]*)(\])")
_PICKER_HOSTS_RE = re.compile(r"(HOSTS\s*=\s*\[)([^\]]*)(\])")


def _insert_ip(path, pattern, ip):
    """Adds `ip` right after the DNS name (index 1) in the file's host
    list, unless it's already present anywhere in the list. Returns True if
    the file was changed."""
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()
    match = pattern.search(src)
    if not match:
        raise RuntimeError(f"Could not find a host list to update in {path}")

    items = ast.literal_eval("[" + match.group(2) + "]")
    if ip in items:
        return False

    items.insert(1, ip)
    new_list_src = ", ".join(repr(i) for i in items)
    new_src = src[:match.start()] + match.group(1) + new_list_src + match.group(3) + src[match.end():]
    with open(path, "w", encoding="utf-8") as f:
        f.write(new_src)
    return True


def _run(cmd, cwd):
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        tail_out = result.stdout[-2000:] if result.stdout else ""
        tail_err = result.stderr[-2000:] if result.stderr else ""
        raise RuntimeError(f"Command failed: {' '.join(cmd)}\n{tail_out}\n{tail_err}")
    return result


def rebuild_clients(ip=None):
    """Adds `ip` (or the auto-detected current LAN IP, if `ip` is falsy) to
    both clients' fallback host lists, rebuilds both portable exes + both
    installers, and returns (zip_bytes: io.BytesIO, ip_used: str).

    Raises RuntimeError with a user-facing message on any failure (bad IP,
    missing venv/Inno Setup, PyInstaller/ISCC non-zero exit, etc.).
    """
    if not ip:
        ip = _current_lan_ip()
        if not ip:
            raise RuntimeError(
                "Could not auto-detect this machine's LAN IP (no outbound network route). "
                "Enter one manually."
            )
    ip = ip.strip()
    if not _IP_RE.match(ip):
        raise RuntimeError(f"'{ip}' doesn't look like a valid IPv4 address.")

    if not os.path.isdir(CLIENT_DIR):
        raise RuntimeError(f"Client project not found at {CLIENT_DIR}")
    if not os.path.isfile(VENV_PYTHON):
        raise RuntimeError(f"Client venv Python not found at {VENV_PYTHON}")
    if not os.path.isfile(ISCC_EXE):
        raise RuntimeError(f"Inno Setup compiler not found at {ISCC_EXE}")

    _insert_ip(CLIENT_PROD_PY, _PROD_HOSTS_RE, ip)
    _insert_ip(CLIENT_PICKER_PY, _PICKER_HOSTS_RE, ip)

    # --icon needs an absolute path: --specpath build makes PyInstaller
    # resolve a relative icon path against build\, not the cwd (see
    # client/README.md's "Note" under Rebuilding).
    _run([
        VENV_PYTHON, "-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed",
        "--name", "OPS Platform", "--icon", ICON_PATH,
        "--distpath", os.path.join("dist", "prod"), "--workpath", os.path.join("build", "prod"),
        "--specpath", "build", "client_prod.py",
    ], cwd=CLIENT_DIR)

    _run([
        VENV_PYTHON, "-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed",
        "--name", "OPS Platform Picker", "--icon", ICON_PATH,
        "--distpath", os.path.join("dist", "picker"), "--workpath", os.path.join("build", "picker"),
        "--specpath", "build", "client_picker.py",
    ], cwd=CLIENT_DIR)

    _run([ISCC_EXE, "installer_prod.iss"], cwd=CLIENT_DIR)
    _run([ISCC_EXE, "installer_picker.iss"], cwd=CLIENT_DIR)

    buf = io.BytesIO()
    dist_dir = os.path.join(CLIENT_DIR, "dist")
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for sub in ("prod", "picker", "installers"):
            d = os.path.join(dist_dir, sub)
            if not os.path.isdir(d):
                continue
            for root, _dirs, files in os.walk(d):
                for fname in files:
                    full = os.path.join(root, fname)
                    rel = os.path.relpath(full, dist_dir)
                    zf.write(full, rel)
    buf.seek(0)
    return buf, ip
