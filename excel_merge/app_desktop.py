"""
Excel Merge — Desktop App
==========================
Packaged entry point (PyInstaller + pywebview). Launches Excel Merge as a
native Windows window — no address bar, no browser chrome — instead of the
plain-browser standalone server in app.py.

Preferences, company config, .env, uploads/outputs and logs all use paths
that are relative to the current working directory (or, for the logger,
relative to this file). Before importing anything, this file switches CWD
to a per-user, always-writable folder under %LOCALAPPDATA% so the app works
without admin rights regardless of where it's installed (e.g. Program Files,
which regular corporate users usually can't write to).

Build:  see build_desktop.py
Dev run (unpackaged):  python excel_merge/app_desktop.py
"""

import os
import socket
import sys
import threading

_APPDATA_DIR = os.path.join(
    os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "ExcelMerge"
)
os.makedirs(_APPDATA_DIR, exist_ok=True)

# pywebview resolves its default resource root from sys.argv[0] via
# os.path.realpath() *at import time* — do this before chdir() below, or a
# relative argv[0] silently resolves against the new (wrong) cwd.
sys.argv[0] = os.path.realpath(sys.argv[0])
os.chdir(_APPDATA_DIR)

if getattr(sys, "frozen", False):
    sys.path.insert(0, sys._MEIPASS)
else:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask, jsonify, redirect, request, url_for

from common.common_blueprint import common_bp
from common.home_tiles import HOME_TILES
from common.utils.company_config import load_company_config, save_company_config
from common.utils.env_writer import update_env_values
from common.utils.preferences import load_preferences, save_preferences
from excel_merge.excel_merge_routes import excel_merge_bp
from excel_merge.help.excel_merge_help import excel_merge_help_bp

UPLOAD_FOLDER = os.path.join(_APPDATA_DIR, "uploads")
OUTPUT_FOLDER = os.path.join(_APPDATA_DIR, "outputs")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)

app = Flask(__name__)
app.secret_key = "excel_merge_secret"
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["OUTPUT_FOLDER"] = OUTPUT_FOLDER

app.register_blueprint(common_bp)
app.register_blueprint(excel_merge_bp)
app.register_blueprint(excel_merge_help_bp)


@app.route("/")
def home_redirect():
    return redirect(url_for("excel_merge_bp.excel_merge"))


# ── Preferences / Settings ──────────────────────────────────────────────
# Ported from root app.py so the shared Settings modal (common/templates/
# main.html, loaded by every module page) doesn't 404 when run standalone.
HOME_DEFAULTS = {"favorites": [], "quick_launch": [], "hidden": []}

_ACCOUNT_FIELDS = [
    "SNOW_INSTANCE", "SNOW_USERNAME",
    "AZURE_ORG", "AZURE_PROJECT",
    "PTC_BASE_URL", "PTC_USERNAME",
    "WINDCHILL_TEST_URL", "WINDCHILL_TEST_USERNAME",
]
_ACCOUNT_SECRET_ENV_KEYS = ["SNOW_PASSWORD", "AZURE_PAT", "PTC_PASSWORD"]


@app.route("/api/home/preferences", methods=["GET"])
def get_home_preferences():
    return jsonify({
        "success": True,
        "preferences": load_preferences("home", HOME_DEFAULTS),
        "tiles": [{"id": t["id"], "title": t["title"], "category": t["category"]} for t in HOME_TILES],
    })


@app.route("/api/home/preferences", methods=["POST"])
def save_home_preferences_route():
    data = request.get_json(silent=True) or {}
    saved = save_preferences("home", data)
    return jsonify({"success": True, "preferences": saved})


@app.route("/api/account/settings", methods=["GET"])
def get_account_settings():
    company = load_company_config()
    return jsonify({
        "fields": {key: company.get(key, "") for key in _ACCOUNT_FIELDS},
        "secrets_set": {key: bool(os.getenv(key)) for key in _ACCOUNT_SECRET_ENV_KEYS},
    })


@app.route("/api/account/settings", methods=["POST"])
def save_account_settings():
    data = request.get_json(silent=True) or {}

    fields = {key: data[key] for key in _ACCOUNT_FIELDS if data.get(key)}
    if fields:
        save_company_config(fields)

    secrets = {key: data[key] for key in _ACCOUNT_SECRET_ENV_KEYS if data.get(key)}
    if secrets:
        update_env_values(secrets)

    return jsonify({"status": "ok", "restart_required": True})


def _free_port(preferred=5007):
    """Return `preferred` if free, else an OS-assigned open port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", preferred))
            return preferred
        except OSError:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]


def _run_server(port):
    app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False, threaded=True)


def main():
    port = _free_port()
    threading.Thread(target=_run_server, args=(port,), daemon=True).start()

    import webview
    webview.create_window(
        "Excel Merge",
        f"http://127.0.0.1:{port}/",
        width=1360,
        height=880,
        min_size=(1000, 650),
    )
    webview.start()


if __name__ == "__main__":
    main()
