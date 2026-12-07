"""
OPS Platform — DEVB Environment
==============================
Same module set and role-based config as DEVA/DEVB/PROD/TEST, running on DEVB's
own port range. Personal/experimental tools that are NOT part of the ops
platform (budget_planner, pdf_editor, mechanical, dcn_sequence,
template_builder) live in a separate app — see Desktop/my-apps-keshava.

    python app.py  →  http://localhost:6100

Individual modules can also be run standalone:
    python bulk/app.py                      → port 6105
    python converter/app.py                 → port 6104
    python dcn_analytics/app.py             → port 6109
    python excel_compare/app.py             → port 6106
    python excel_merge/app.py               → port 6107
    python operations_center/app.py         → port 6101
    python report/app.py                    → port 6102
    python search/app.py                    → port 6103
    python word_compare/app.py              → port 6110
    python windchill_monitoring/app.py      → port 6111
    python gz_reader/app.py                 → port 6112
    python log_analyzer/app.py              → port 6113
    python Windchill_automation/app.py      → port 6115
    python gantt/app.py                     → port 6116
    python checklist/app.py                 → port 6117
    python env_data_sync/app.py             → port 6118
    python release_manager/app.py           → port 6119
    python debug_studio/app.py              → port 6123
    python leave_tracker/app.py             → port 6122
"""

import io
import os
import sys
import zipfile
from datetime import timedelta
from pathlib import Path

_HERE = os.path.dirname(os.path.abspath(__file__))
_HAS_TREND_ANALYTICS = os.path.isdir(os.path.join(_HERE, "trend_analytics"))
_HAS_NEW_LOOK = os.path.isdir(os.path.join(_HERE, "new_look"))
_HAS_INVESTIGATION_CENTER = os.path.isdir(os.path.join(_HERE, "investigation_center"))

# Windows console defaults to cp1252, which can't encode arrows/em-dashes
# used in module print()/log statements and crashes the whole request.
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

from flask import Flask, jsonify, render_template, request, send_file, send_from_directory
from werkzeug.exceptions import HTTPException

from common.logger import setup_logger
from common.utils.company_config import load_company_config, save_company_config
from common.utils.env_writer import update_env_values
from common.utils.preferences import load_preferences, save_preferences
from common.home_tiles import HOME_TILES

# ── Common blueprint (shared layout + static assets) ──────────────
# Blueprint name = "common_static"
# Flask auto-creates endpoint "common_static.static" for static files.
# Templates must use:  url_for('common_static.static', filename='...')
from common.common_blueprint import common_bp

# ── Auth (login/logout + role-based access gate) ──────────────────
from common.auth_routes import auth_bp
from common.admin_routes import admin_bp
from common.account_routes import account_bp
from common.access_control import register_access_control
from common.utils.auth import current_user

# ── Module blueprints ─────────────────────────────────────────────
from bulk.bulk_routes                               import bulk_bp
from converter.converter_routes                     import converter_bp
from dcn_analytics.dcn_analytics_routes             import dcn_analytics_bp
from excel_compare.excel_compare_routes             import excel_compare_bp
from excel_merge.excel_merge_routes                 import excel_merge_bp
from operations_center.operations_center_routes     import operations_center_bp
if _HAS_TREND_ANALYTICS:
    from trend_analytics.trend_analytics_routes import trend_analytics_bp
from report.report_routes                           import report_bp
from search.search_routes                           import search_bp
from word_compare.word_compare_routes               import word_compare_bp
from windchill_monitoring.windchill_routes          import windchill_monitoring_bp
from windchill_monitoring.windchill_page2_routes    import windchill_monitoring_page2_bp
from gz_reader.gz_reader_routes                     import gz_reader_bp
from log_analyzer.log_analyzer_routes               import log_analyzer_bp
from Windchill_automation.windchill_automation_routes import windchill_automation_bp
from gantt.gantt_routes                             import gantt_bp
from checklist.checklist_routes                     import checklist_bp
from event_viewer.event_viewer_routes               import event_viewer_bp
from incident_closure.closure_routes                import incident_closure_bp
from module_map.module_map_routes                   import module_map_bp
from debug_studio.debug_studio_routes               import debug_studio_bp
from leave_tracker.leave_tracker_routes             import leave_tracker_bp
from notification_controls import notification_controls_bp
from notification_controls.routes import start_notification_scheduler
from common.config import ENV
from automation_controls import automation_controls_bp
from rca_diagram.rca_diagram_routes                 import rca_diagram_bp
from command_center.command_center_routes           import command_center_bp
if _HAS_NEW_LOOK:
    from new_look.workspace_routes import workspace_bp
if _HAS_INVESTIGATION_CENTER:
    from investigation_center.investigation_center_routes import investigation_center_bp
    from investigation_center.failure_incidents import failure_incidents_bp
    from investigation_center.module.database import Database as InvestigationDatabase
    from investigation_center.module.migrations import migrate as migrate_investigations
    from investigation_center.module.operations import start_backup_scheduler as start_investigation_backup_scheduler

# env_data_sync and release_manager are DEVB-only orchestration tools: per
# common/utils/environment_paths.py, "DEVB" always resolves to wherever this
# running process's own code lives, and both modules reach OUT to DEVA/TEST/PROD
# by configured filesystem path from there — they're not meant to run a
# second copy inside DEVA/TEST/PROD's own process, and those folders are
# deliberately not part of what release_manager promotes between
# environments (see release_manager/module/scope.py). Importing them
# unconditionally crashed app.py with ModuleNotFoundError the moment it was
# promoted anywhere that doesn't have these two folders; gating on whether
# the folder actually exists here makes this file portable to any
# environment copy without needing to know which one it is.
_HAS_ENV_DATA_SYNC = os.path.isdir(os.path.join(_HERE, "env_data_sync"))
_HAS_RELEASE_MANAGER = os.path.isdir(os.path.join(_HERE, "release_manager"))
# Module Builder scaffolds new modules by writing source files and patching
# this very app.py / common/home_tiles.py — a DEV-only authoring tool, same
# reasoning as env_data_sync/release_manager above, so it's gated the same
# way instead of shipping to DEVA/TEST/PROD.

if _HAS_ENV_DATA_SYNC:
    from env_data_sync.env_data_sync_routes import env_data_sync_bp
    from env_data_sync.help.env_data_sync_help import env_data_sync_help_bp

if _HAS_RELEASE_MANAGER:
    from release_manager.release_manager_routes import release_manager_bp
    from release_manager.help.release_manager_help import release_manager_help_bp

# ── Help blueprints ───────────────────────────────────────────────
from bulk.help.bulk_help                           import bulk_help_bp
from common.help.home_help                         import home_help_bp
from common.help.admin_help                        import admin_help_bp
from common.help.control_modules_help               import control_modules_help_bp
from common.help.admin_features_help                import admin_features_help_bp
from converter.help.converter_help                 import converter_help_bp
from dcn_analytics.help.dcn_analytics_help         import dcn_help_bp
from excel_compare.help.excel_compare_help         import excel_compare_help_bp
from excel_merge.help.excel_merge_help             import excel_merge_help_bp
from gz_reader.help.gz_reader_help                 import gz_reader_help_bp
from log_analyzer.help.log_analyzer_help           import log_analyzer_help_bp
from operations_center.help.ops_help               import ops_help_bp
from report.help.report_help                       import report_help_bp
from search.help.search_help                       import search_help_bp
from windchill_monitoring.help.wm_help             import wm_help_bp
from Windchill_automation.help.windchill_automation_help import windchill_automation_help_bp
from word_compare.help.word_compare_help           import word_compare_help_bp
from gantt.help.gantt_help                         import gantt_help_bp
from checklist.help.checklist_help                 import checklist_help_bp
from event_viewer.help.event_viewer_help           import event_viewer_help_bp
from module_map.help.module_map_help                import module_map_help_bp
from debug_studio.help.debug_studio_help            import debug_studio_help_bp
from leave_tracker.help.leave_tracker_help          import leave_tracker_help_bp
from command_center.help.command_center_help        import command_center_help_bp
from rca_diagram.help.rca_diagram_help              import rca_diagram_help_bp

# ── App init ──────────────────────────────────────────────────────
app = Flask(__name__)
app.secret_key = "ops_platform_secret"

# "Keep me signed in" sessions last this long; normal (non-remember) logins
# stay only for the browser session (session.permanent is False by default).
app.permanent_session_lifetime = timedelta(days=30)

# Disable static file cache so JS/CSS changes load immediately
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
app.config["ENV"] = ENV.upper()
app.config["INVESTIGATION_RESTORE_NOTIFY_EMAIL"] = os.environ.get("INVESTIGATION_RESTORE_NOTIFY_EMAIL")
if _HAS_INVESTIGATION_CENTER:
    _investigation_database = InvestigationDatabase()
    migrate_investigations(_investigation_database)
    app.extensions["investigation_center_database"] = _investigation_database

# ── Shared upload/output folders ──────────────────────────────────
for folder in ("uploads", "outputs"):
    os.makedirs(folder, exist_ok=True)
app.config["UPLOAD_FOLDER"] = "uploads"
app.config["OUTPUT_FOLDER"] = "outputs"

# ── Register common blueprint FIRST ──────────────────────────────
# Must be registered before any module blueprint so that
# url_for('common_static.static', ...) resolves in every template.
app.register_blueprint(common_bp)

# ── Register auth + wire up the login/role gate ────────────────────
# Must come after common_bp (needs its "templates" folder + static endpoint)
# and before any module blueprint (the gate applies to every route below).
app.register_blueprint(auth_bp)
app.register_blueprint(admin_bp)
app.register_blueprint(account_bp)
register_access_control(app)

# ── Register module blueprints ────────────────────────────────────
app.register_blueprint(bulk_bp)
app.register_blueprint(converter_bp)
app.register_blueprint(dcn_analytics_bp)
app.register_blueprint(excel_compare_bp, url_prefix="")
app.register_blueprint(excel_merge_bp)
app.register_blueprint(operations_center_bp)
if _HAS_NEW_LOOK:
    app.register_blueprint(workspace_bp)
if _HAS_TREND_ANALYTICS:
    app.register_blueprint(trend_analytics_bp)
app.register_blueprint(report_bp)
app.register_blueprint(search_bp)
app.register_blueprint(word_compare_bp)
app.register_blueprint(windchill_monitoring_bp)
app.register_blueprint(windchill_monitoring_page2_bp)
app.register_blueprint(gz_reader_bp)
app.register_blueprint(log_analyzer_bp)
app.register_blueprint(windchill_automation_bp)
app.register_blueprint(gantt_bp)
app.register_blueprint(checklist_bp)
app.register_blueprint(event_viewer_bp)
app.register_blueprint(incident_closure_bp)
app.register_blueprint(module_map_bp)
app.register_blueprint(command_center_bp)
if _HAS_INVESTIGATION_CENTER:
    app.register_blueprint(investigation_center_bp)
    app.register_blueprint(failure_incidents_bp)
if _HAS_ENV_DATA_SYNC:
    app.register_blueprint(env_data_sync_bp)
if _HAS_RELEASE_MANAGER:
    app.register_blueprint(release_manager_bp)
app.register_blueprint(debug_studio_bp)
app.register_blueprint(leave_tracker_bp)
app.register_blueprint(notification_controls_bp)
# Every environment owns its local notification settings and schedule.  The
# scheduler itself checks each saved enablement switch and recipient list, so
# a disabled alert or automation remains inert in DEVA, TEST, and PROD alike.
start_notification_scheduler()
if _HAS_INVESTIGATION_CENTER and ENV.upper() in {"TEST", "PROD"}:
    _ic_data_root = Path(__file__).resolve().parent / "data" / "investigation_center"
    start_investigation_backup_scheduler(
        _investigation_database,
        _ic_data_root / "backups",
        _ic_data_root / "backup_schedule.json",
        app.logger,
    )
app.register_blueprint(automation_controls_bp)
app.register_blueprint(rca_diagram_bp)

# ── Register help blueprints ──────────────────────────────────────
app.register_blueprint(dcn_help_bp)
app.register_blueprint(ops_help_bp)
app.register_blueprint(wm_help_bp)
app.register_blueprint(report_help_bp)
app.register_blueprint(bulk_help_bp)
app.register_blueprint(converter_help_bp)
app.register_blueprint(gz_reader_help_bp)
app.register_blueprint(log_analyzer_help_bp)
app.register_blueprint(search_help_bp)
app.register_blueprint(home_help_bp)
app.register_blueprint(admin_help_bp)
app.register_blueprint(control_modules_help_bp)
app.register_blueprint(admin_features_help_bp)
app.register_blueprint(excel_compare_help_bp)
app.register_blueprint(excel_merge_help_bp)
app.register_blueprint(word_compare_help_bp)
app.register_blueprint(windchill_automation_help_bp)
app.register_blueprint(gantt_help_bp)
app.register_blueprint(checklist_help_bp)
app.register_blueprint(event_viewer_help_bp)
app.register_blueprint(module_map_help_bp)
if _HAS_ENV_DATA_SYNC:
    app.register_blueprint(env_data_sync_help_bp)
if _HAS_RELEASE_MANAGER:
    app.register_blueprint(release_manager_help_bp)
app.register_blueprint(debug_studio_help_bp)
app.register_blueprint(rca_diagram_help_bp)
app.register_blueprint(leave_tracker_help_bp)
app.register_blueprint(command_center_help_bp)

# ── Home page ─────────────────────────────────────────────────────
# Only tiles for modules actually wired up in THIS environment are shown —
# keeps DEVA's home page in sync with the module set below even if
# home_tiles.py briefly drifts (e.g. a tile added before its blueprint is).
_AVAILABLE_MODULE_IDS = {
    "operations_center", "operations_workspace", "windchill_monitoring", "windchill_automation",
    "gantt", "checklist", "dcn_analytics", "search", "report", "bulk",
    "converter", "excel_compare", "excel_merge", "word_compare", "log_analyzer",
    "gz_reader", "event_viewer", "module_map",
    "debug_studio", "leave_tracker", "rca_diagram", "command_center", "notification_controls",
    "automation_controls",
} | ({"env_data_sync"} if _HAS_ENV_DATA_SYNC else set()) \
  | ({"release_manager"} if _HAS_RELEASE_MANAGER else set()) \
  | ({"trend_analytics"} if _HAS_TREND_ANALYTICS else set()) \
  | ({"investigation_center"} if _HAS_INVESTIGATION_CENTER else set())
HOME_TILES = [t for t in HOME_TILES if t["id"] in _AVAILABLE_MODULE_IDS]

# Favorites/quick_launch/hidden are per-user (data/preferences/
# home_<username>_preferences.json) — each user's Quick Launch is their own,
# seeded at account-creation time from that user's role default (see
# common/utils/role_defaults.py). "favorites" only affects the waffle menu's
# Favorites section; "quick_launch" is what (in addition to any tile with a
# static quick_launch=True) shows in the Quick Launch panel/waffle section.
HOME_DEFAULTS = {"favorites": [], "quick_launch": [], "hidden": [], "highlighted_tile": None}


def _home_prefs_key(user):
    return f"home_{user['username']}"


@app.route("/")
def home():
    user = current_user()
    home_prefs = load_preferences(_home_prefs_key(user), HOME_DEFAULTS) if user else HOME_DEFAULTS
    tiles = HOME_TILES if (user and user["role"] == "admin") else [
        t for t in HOME_TILES if user and t["id"] in (user.get("module_access") or {})
    ]
    return render_template(
        "index.html",
        tiles=tiles,
        module_count=len(HOME_TILES),
        workspace_count=len({t["category"] for t in HOME_TILES}),
        favorites=home_prefs.get("favorites", []),
        quick_launch_ids=home_prefs.get("quick_launch", []),
        hidden=home_prefs.get("hidden", []),
        highlighted_tile=home_prefs.get("highlighted_tile"),
    )


_error_logger = setup_logger("common")


@app.errorhandler(Exception)
def handle_unexpected_error(e):
    """The desktop build (see Desktop/vce_ops_platform/desktop.py) runs this
    app inside a bare pywebview window with no browser chrome — no back/
    forward/reload buttons of any kind. Without this handler, an unhandled
    exception replaced the whole window with Werkzeug's raw traceback/500
    page and there was no way to navigate off it short of quitting and
    relaunching the app. HTTPException (404, 403, the auth redirect, etc.)
    is intentional control flow, not a bug — let Flask's default handling
    render those as usual. In dev (app.debug True), re-raise so the
    interactive Werkzeug debugger still shows the traceback as before."""
    if isinstance(e, HTTPException):
        return e
    _error_logger.error("Unhandled exception on %s", request.path, exc_info=True)
    if app.debug:
        raise e
    return render_template("error.html"), 500


@app.route("/api/home/preferences", methods=["GET"])
def get_home_preferences():
    user = current_user()
    return jsonify({
        "success": True,
        "preferences": load_preferences(_home_prefs_key(user), HOME_DEFAULTS) if user else HOME_DEFAULTS,
        "tiles": [{"id": t["id"], "title": t["title"], "category": t["category"]} for t in HOME_TILES],
    })


@app.route("/api/home/preferences", methods=["POST"])
def save_home_preferences_route():
    user = current_user()
    data = request.get_json(silent=True) or {}
    saved = save_preferences(_home_prefs_key(user), data)
    return jsonify({"success": True, "preferences": saved})


# ── Help Center (ops_platform_help_center/) ────────────────────────
# Static site generated by ops_platform_help_center/tools/build_site.py —
# rebuild it after editing anything under ops_platform_help_center/content/.
# Linked from the icon rail's "Help Center" button (common/templates/main.html,
# opens in a new tab) on every module page. Any logged-in user can reach it —
# same ungated-for-viewers treatment as the "?" help flyout's /api/help/*
# routes, since access_control.py only restricts routes tied to a real
# module_access entry and this isn't one. Only exists on the combined
# server — a standalone module package doesn't include
# ops_platform_help_center/, so this route (and the rail icon's link) 404s
# there; that's an accepted, documented limitation, same as cross-module
# waffle links in a standalone package.
_HELP_CENTER_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ops_platform_help_center", "site")


@app.route("/help-center/")
@app.route("/help-center/<path:filename>")
def help_center(filename="index.html"):
    return send_from_directory(_HELP_CENTER_DIR, filename)


# ── Account / Company Settings ─────────────────────────────────────
# Non-secret values (URLs, usernames, org/project) live in
# data/company_config.json; secrets go to .env. common/config.py reads both
# at import time, so changes here require an app restart to take effect.
_ACCOUNT_FIELDS = [
    "SNOW_INSTANCE", "SNOW_USERNAME",
    "AZURE_ORG", "AZURE_PROJECT",
    "PTC_BASE_URL", "PTC_USERNAME",
    "WINDCHILL_TEST_URL", "WINDCHILL_TEST_USERNAME",
]
_ACCOUNT_SECRET_ENV_KEYS = ["SNOW_PASSWORD", "AZURE_PAT", "PTC_PASSWORD"]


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

    # Blank fields mean "leave unchanged" — never overwrite with empty values.
    fields = {key: data[key] for key in _ACCOUNT_FIELDS if data.get(key)}
    if fields:
        save_company_config(fields)

    secrets = {key: data[key] for key in _ACCOUNT_SECRET_ENV_KEYS if data.get(key)}
    if secrets:
        update_env_values(secrets)

    return jsonify({"status": "ok", "restart_required": True})


# ── Package download ───────────────────────────────────────────────
#  module_map, env_data_sync, and release_manager are deliberately excluded:
#  module_map's scan targets the full platform's PROJECT_ROOT (nothing
#  meaningful to scan in isolation), and env_data_sync/release_manager both
#  require multi-environment (PROD/TEST/DEVA) file access that only exists
#  on this platform's own host — packaging either standalone would produce
#  a ZIP that can't actually do its job. See the "Standalone Modules" help
#  topic (common/help/home_help.py) for the user-facing version of this.
_VALID_MODULES = {
    'bulk', 'converter', 'dcn_analytics',
    'excel_compare', 'excel_merge', 'operations_center', 'report',
    'search', 'word_compare', 'windchill_monitoring', 'gz_reader', 'log_analyzer',
    'windchill_automation', 'gantt', 'checklist', 'event_viewer', 'debug_studio',
    'leave_tracker',
}

_MODULE_HELP = {
    'bulk':               ('bulk/help/bulk_help.py',                       'bulk_help_bp'),
    'converter':          ('converter/help/converter_help.py',             'converter_help_bp'),
    'dcn_analytics':      ('dcn_analytics/help/dcn_analytics_help.py',    'dcn_help_bp'),
    'excel_compare':      ('excel_compare/help/excel_compare_help.py',    'excel_compare_help_bp'),
    'excel_merge':        ('excel_merge/help/excel_merge_help.py',        'excel_merge_help_bp'),
    'gz_reader':          ('gz_reader/help/gz_reader_help.py',            'gz_reader_help_bp'),
    'log_analyzer':       ('log_analyzer/help/log_analyzer_help.py',      'log_analyzer_help_bp'),
    'operations_center':  ('operations_center/help/ops_help.py',          'ops_help_bp'),
    'report':             ('report/help/report_help.py',                  'report_help_bp'),
    'search':             ('search/help/search_help.py',                  'search_help_bp'),
    'windchill_monitoring': ('windchill_monitoring/help/wm_help.py',      'wm_help_bp'),
    'windchill_automation': ('Windchill_automation/help/windchill_automation_help.py', 'windchill_automation_help_bp'),
    'word_compare':       ('word_compare/help/word_compare_help.py',      'word_compare_help_bp'),
    'gantt':              ('gantt/help/gantt_help.py',                    'gantt_help_bp'),
    'checklist':          ('checklist/help/checklist_help.py',            'checklist_help_bp'),
    'event_viewer':       ('event_viewer/help/event_viewer_help.py',      'event_viewer_help_bp'),
    'debug_studio':       ('debug_studio/help/debug_studio_help.py',      'debug_studio_help_bp'),
    'leave_tracker':      ('leave_tracker/help/leave_tracker_help.py',    'leave_tracker_help_bp'),
    'command_center':     ('command_center/help/command_center_help.py', 'command_center_help_bp'),
}

_SKIP_DIRS = {'__pycache__', 'venv', '.venv', '.git', 'node_modules', 'logs', '.pytest_cache'}
_SKIP_EXTS = {'.pyc', '.pyo', '.log', '.tmp', '.db'}


def _add_dir(zf, src_dir, arc_prefix):
    for root, dirs, files in os.walk(src_dir):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        for fname in files:
            if os.path.splitext(fname)[1].lower() in _SKIP_EXTS:
                continue
            full = os.path.join(root, fname)
            rel  = os.path.relpath(full, src_dir)
            zf.write(full, os.path.join(arc_prefix, rel))


def _make_standalone_app(module_name):
    port_map = {
        'bulk': 6105, 'converter': 6104, 'dcn_analytics': 6109,
        'excel_compare': 6106, 'excel_merge': 6107,
        'operations_center': 6101, 'report': 6102, 'search': 6103,
        'word_compare': 6110, 'windchill_monitoring': 6111,
        'gz_reader': 6112, 'log_analyzer': 6113, 'windchill_automation': 6115,
        'gantt': 6116, 'checklist': 6117, 'debug_studio': 6123, 'event_viewer': 6121,
        'leave_tracker': 6122, 'windchill_debugger': 6124,
}
    # debug_studio would land on 6020 under the same +1000-from-DEV offset
    # as everything else here (DEV's own debug_studio is 5020) - but 6020
    # is this environment's own combined-app port (see bottom of this
    # file), so standalone debug_studio uses 6023 (next free slot after
    # leave_tracker) instead of colliding with it.
    bp_map = {
        'bulk':                 ('bulk.bulk_routes',               'bulk_bp'),
        'converter':            ('converter.converter_routes',     'converter_bp'),
        'dcn_analytics':        ('dcn_analytics.dcn_analytics_routes', 'dcn_analytics_bp'),
        'excel_compare':        ('excel_compare.excel_compare_routes', 'excel_compare_bp'),
        'excel_merge':          ('excel_merge.excel_merge_routes', 'excel_merge_bp'),
        'operations_center':    ('operations_center.operations_center_routes', 'operations_center_bp'),
        'report':               ('report.report_routes',           'report_bp'),
        'search':               ('search.search_routes',           'search_bp'),
        'word_compare':         ('word_compare.word_compare_routes', 'word_compare_bp'),
        'windchill_monitoring': ('windchill_monitoring.windchill_routes', 'windchill_monitoring_bp'),
        'gz_reader':            ('gz_reader.gz_reader_routes',     'gz_reader_bp'),
        'log_analyzer':         ('log_analyzer.log_analyzer_routes', 'log_analyzer_bp'),
        'windchill_automation': ('Windchill_automation.windchill_automation_routes', 'windchill_automation_bp'),
        'gantt':                ('gantt.gantt_routes',             'gantt_bp'),
        'checklist':            ('checklist.checklist_routes',     'checklist_bp'),
        'event_viewer':         ('event_viewer.event_viewer_routes', 'event_viewer_bp'),
        'debug_studio':         ('debug_studio.debug_studio_routes', 'debug_studio_bp'),
        'leave_tracker':        ('leave_tracker.leave_tracker_routes', 'leave_tracker_bp'),
    }
    port = port_map.get(module_name, 6020)
    module_path, bp_name = bp_map.get(module_name, (f'{module_name}.{module_name}_routes', f'{module_name}_bp'))
    help_import = ''
    help_register = ''
    if module_name in _MODULE_HELP:
        rel_path, bp_var = _MODULE_HELP[module_name]
        import_path = rel_path.replace('/', '.').replace('.py', '')
        help_import = f'from {import_path} import {bp_var}\n'
        help_register = f'app.register_blueprint({bp_var})\n'
    return (
        f'"""\n{module_name.replace("_"," ").title()} — Standalone\n'
        f'Run: python app.py  →  http://localhost:{port}\n"""\n'
        f'import os\nfrom flask import Flask\n'
        f'from common.common_blueprint import common_bp\n'
        f'from {module_path} import {bp_name}\n'
        f'{help_import}\n'
        f'app = Flask(__name__)\n'
        f'app.secret_key = "ops_platform_secret"\n'
        f'app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0\n'
        f'for f in ("uploads", "outputs"): os.makedirs(f, exist_ok=True)\n'
        f'app.config["UPLOAD_FOLDER"] = "uploads"\n'
        f'app.config["OUTPUT_FOLDER"] = "outputs"\n'
        f'app.register_blueprint(common_bp)\n'
        f'app.register_blueprint({bp_name})\n'
        f'{help_register}'
        f'if __name__ == "__main__":\n'
        f'    app.run(host="0.0.0.0", port={port}, debug=True, use_reloader=False)\n'
    )


@app.route("/api/download-package/<module_name>")
def download_module_package(module_name):
    if module_name not in _VALID_MODULES and module_name != 'all':
        return jsonify({'error': 'Invalid module name'}), 400

    include_data    = request.args.get('data',    '1') == '1'
    include_help    = request.args.get('help',    '1') == '1'
    include_folders = request.args.get('folders', '1') == '1'

    base = os.path.dirname(os.path.abspath(__file__))
    buf  = io.BytesIO()

    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        # Common framework (always included)
        common_dir = os.path.join(base, 'common')
        if os.path.isdir(common_dir):
            _add_dir(zf, common_dir, 'common')

        # Data files
        if include_data:
            data_dir = os.path.join(base, 'data')
            if os.path.isdir(data_dir):
                _add_dir(zf, data_dir, 'data')

        # Placeholder upload/output folders
        if include_folders:
            for folder in ('uploads', 'outputs'):
                zf.writestr(os.path.join(folder, '.gitkeep'), '')

        # requirements.txt
        req = os.path.join(base, 'requirements.txt')
        if os.path.isfile(req):
            zf.write(req, 'requirements.txt')

        # Module(s)
        modules = _VALID_MODULES if module_name == 'all' else {module_name}
        for mod in sorted(modules):
            mod_dir_name = 'Windchill_automation' if mod == 'windchill_automation' else mod
            mod_dir = os.path.join(base, mod_dir_name)
            if os.path.isdir(mod_dir):
                _add_dir(zf, mod_dir, mod_dir_name)

        # Help files are embedded in each module's help/ subfolder,
        # so they are already included by _add_dir above.

        # Standalone app.py
        if module_name == 'all':
            main_app = os.path.join(base, 'app.py')
            if os.path.isfile(main_app):
                zf.write(main_app, 'app.py')
        else:
            zf.writestr('app.py', _make_standalone_app(module_name))

    buf.seek(0)
    return send_file(
        buf,
        mimetype='application/zip',
        as_attachment=True,
        download_name=f'ops-platform-{module_name}.zip',
    )


# ── Desktop app download ─────────────────────────────────────────
# Modules that have been packaged as a standalone Windows desktop app
# (PyInstaller + pywebview — see excel_merge/app_desktop.py and
# excel_merge/excel_merge_desktop.spec). Each entry's dist_dir must exist
# under dist/ on THIS machine (built via:
#   pyinstaller <module>/<module>_desktop.spec --noconfirm --distpath dist --workpath build
# ) — the zip below packages whatever is already built, it does not build
# on demand (a PyInstaller build takes minutes and needs pyinstaller +
# pywebview installed, which a production server may not have).
_DESKTOP_APPS = {
    'excel_merge': {'display': 'Excel Merge', 'dist_dir': 'ExcelMerge', 'exe_name': 'ExcelMerge.exe'},
}


@app.route("/api/download-desktop/<module_name>")
def download_desktop_app(module_name):
    info = _DESKTOP_APPS.get(module_name)
    if not info:
        return jsonify({'error': 'No desktop app build is available for this module yet'}), 404

    base = os.path.dirname(os.path.abspath(__file__))
    dist_dir = os.path.join(base, 'dist', info['dist_dir'])
    if not os.path.isdir(dist_dir):
        return jsonify({
            'error': f"Desktop build not found on the server ('dist/{info['dist_dir']}/' is missing) "
                     f"— it needs to be built with PyInstaller first."
        }), 404

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        _add_dir(zf, dist_dir, info['dist_dir'])

    buf.seek(0)
    return send_file(
        buf,
        mimetype='application/zip',
        as_attachment=True,
        download_name=f'{module_name}-desktop-app.zip',
    )


# ── Run ───────────────────────────────────────────────────────────
# host="0.0.0.0" so other machines on the LAN can reach this box at
# http://<this-pc-ip>:6100 — 127.0.0.1-only (Flask's default) would only
# ever be reachable from this machine itself.
#
# Plain HTTP for now — the self-signed HTTPS stopgap (see
# scripts/generate_https_cert.py) caused page loads to time out / go very
# slow in practice, so it's reverted. threaded=True is kept: it lets the
# dev server handle this app's many static-asset requests per page
# concurrently instead of one at a time, which is a plain win either way.
if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=6100,
        debug=True,
        use_reloader=False,
        threaded=True,
    )
