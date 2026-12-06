# =============================================================================
#  OPS PLATFORM — SHARED ACTIVITY LOGGER
#  common/logger.py
#
#  DO NOT MODIFY — this is a shared file used by all modules.
#
#  Provides a consistent rotating file logger for all platform modules.
#  Log files are written to:  <project_root>/<module_name>/logs/<module_name>.log
#
#  Sub-modules that belong to a parent module (e.g. ppt_creator → converter,
#  rca → report) write to the parent module's logs/ folder instead.
#
#  The project root is auto-detected as the parent of the "common" folder,
#  so logs always land inside the running ops-platform directory regardless
#  of where the app is installed or which user runs it.
#
#  Usage:
#      from common.logger import setup_logger
#      logger = setup_logger("operations_center")
#      logger.info("Dashboard loaded")
#      logger.warning("File not found")
#      logger.error("Failed", exc_info=True)
#
#  Log file: <project_root>/<module_name>/logs/<module_name>.log
#  Rotation: 5 MB × 7 backups
# =============================================================================

import getpass
import logging
import os
import socket
import json
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

# ── Resolve project root ──────────────────────────────────────────────────────
# __file__ = <project_root>/common/logger.py
# .parent   = <project_root>/common/
# .parent.parent = <project_root>/
_PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Process identity — computed once, stamped onto every record. This app has
# no login system, so "user" here is the OS account running the app, not a
# per-request identity. Read by Event Viewer to attribute log lines when a
# module is shared/exported across machines.
try:
    _PROC_USER = getpass.getuser()
except Exception:
    _PROC_USER = "unknown"
_PROC_HOST = socket.gethostname()


class _ContextFilter(logging.Filter):
    def filter(self, record):
        record.user = _PROC_USER
        record.host = _PROC_HOST
        return True

# Rotation settings
_MAX_BYTES    = 5 * 1024 * 1024   # 5 MB per file
_BACKUP_COUNT = 7                  # keep 7 rotated backups

# Sub-modules whose logs belong to a parent module's logs/ folder
_PARENT_MAP: dict[str, str] = {
    "ppt_creator":         "converter",
    "rca":                 "report",
    "doc_to_pdf":          "converter",
    "ppt_slide_renderer":  "converter",
    "ppt_to_doc":          "converter",
    "doc_generator":       "report",
    "preview_service":     "report",
    "admin":               "common",
}

# Internal cache: one logger instance per module name
_loggers: dict = {}
_LEVELS_FILE = _PROJECT_ROOT / "data" / "logger_levels.json"
_LEVEL_LOCK = threading.Lock()
# ALL means every standard level emitted by the platform.  Do not use
# logging.NOTSET here: a NOTSET named logger inherits the root logger's level
# and can unexpectedly discard DEBUG/INFO records.
LOGGER_LEVELS = {"OFF": logging.CRITICAL + 1, "FATAL": logging.CRITICAL,
                 "ERROR": logging.ERROR, "WARN": logging.WARNING,
                 "INFO": logging.INFO, "DEBUG": logging.DEBUG,
                 "TRACE": logging.DEBUG, "ALL": logging.DEBUG}
DEFAULT_LOGGER_LEVEL = "ERROR"
MODULE_DEFAULT_LOGGER_LEVELS = {
    # Unattended schedulers and browser collectors record health and
    # successful tracker runs at INFO.  Defaulting them to ERROR makes a
    # healthy automation look completely dead after preferences are cleaned
    # or restored.
    "operations_center": "INFO",
    "windchill_monitoring": "INFO",
}
MANAGED_LOGGER_MODULES = frozenset({
    "operations_center", "windchill_monitoring", "command_center",
})


def _load_logger_levels() -> dict[str, str]:
    try:
        raw = json.loads(_LEVELS_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {str(k): str(v).upper() for k, v in raw.items()
                    if str(v).upper() in LOGGER_LEVELS}
    except (OSError, ValueError, TypeError):
        pass
    return {}


def get_logger_level(module_name: str) -> str:
    """Return the persisted recording level for a managed module."""
    if module_name not in MANAGED_LOGGER_MODULES:
        return "DEBUG"
    return _load_logger_levels().get(
        module_name, MODULE_DEFAULT_LOGGER_LEVELS.get(module_name, DEFAULT_LOGGER_LEVEL)
    )


def set_logger_level(module_name: str, level_name: str) -> str:
    """Persist and immediately apply one module's recording level."""
    if module_name not in MANAGED_LOGGER_MODULES:
        raise ValueError("Logger level control is not enabled for this module.")
    level_name = str(level_name).upper()
    if level_name not in LOGGER_LEVELS:
        raise ValueError("Unsupported logger level.")
    with _LEVEL_LOCK:
        levels = _load_logger_levels()
        levels[module_name] = level_name
        _LEVELS_FILE.parent.mkdir(parents=True, exist_ok=True)
        temp = _LEVELS_FILE.with_suffix(".tmp")
        temp.write_text(json.dumps(levels, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(temp, _LEVELS_FILE)
    active = _loggers.get(module_name) or logging.Logger.manager.loggerDict.get(module_name)
    if isinstance(active, logging.Logger):
        active.setLevel(LOGGER_LEVELS[level_name])
    return level_name


def _get_module_log_dir(module_name: str) -> Path:
    """Return the logs/ directory for module_name, respecting _PARENT_MAP."""
    parent = _PARENT_MAP.get(module_name, module_name)
    return _PROJECT_ROOT / parent / "logs"


def setup_logger(module_name: str) -> logging.Logger:
    """
    Return a named logger for the given module.

    Creates and configures on first call; returns cached instance on repeat
    calls — safe to call multiple times from different files.

    Log file location: <project_root>/<module>/logs/<module_name>.log

    Args:
        module_name: Short identifier e.g. "operations_center",
                     "windchill_monitoring", "dcn_analytics".

    Returns:
        Configured logging.Logger writing to file + console.
    """
    if module_name in _loggers:
        return _loggers[module_name]

    logs_dir = _get_module_log_dir(module_name)

    # ── Ensure log directory exists ───────────────────────────────────────────
    try:
        logs_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        # Cannot create directory — fall back to console-only logger
        fallback = logging.getLogger(module_name)
        fallback.setLevel(logging.DEBUG)
        if not fallback.handlers:
            fallback.addHandler(logging.StreamHandler())
        fallback.warning(f"[Logger] Cannot create log directory {logs_dir}: {e}")
        _loggers[module_name] = fallback
        return fallback

    log_file = logs_dir / f"{module_name}.log"

    logger = logging.getLogger(module_name)
    logger.setLevel(LOGGER_LEVELS[get_logger_level(module_name)])

    # Avoid duplicate handlers on Flask hot-reload
    if logger.handlers:
        _loggers[module_name] = logger
        return logger

    logger.addFilter(_ContextFilter())

    # Shared format: timestamp [LEVEL] module_name [user@host] — message
    fmt = logging.Formatter(
        fmt     = "%(asctime)s [%(levelname)-5s] %(name)s [%(user)s@%(host)s] — %(message)s",
        datefmt = "%Y-%m-%d %H:%M:%S"
    )

    # ── Rotating file handler ─────────────────────────────────────────────────
    try:
        fh = RotatingFileHandler(
            filename    = str(log_file),
            maxBytes    = _MAX_BYTES,
            backupCount = _BACKUP_COUNT,
            encoding    = "utf-8"
        )
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(fmt)
        logger.addHandler(fh)
    except OSError as e:
        logger.warning(f"[Logger] Cannot open log file {log_file}: {e}")

    # ── Console handler (INFO+) ───────────────────────────────────────────────
    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)
    logger.addHandler(ch)

    # Prevent propagation to root logger (avoids duplicate console output)
    logger.propagate = False

    _loggers[module_name] = logger
    logger.info(f"Logger started → {log_file}")
    return logger
