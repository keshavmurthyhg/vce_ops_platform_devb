"""
common/utils/data_binding.py
==============================
Reads a small preview (or the full set, for JSON files small enough to fit
in memory) of a local data file or a JSON URL, for Module Builder's table
block binding — used both at design time (canvas preview) and at runtime by
a *generated* module's own /rows endpoint. Lives in common/ (not
module_builder/) specifically because generated modules import from here
and must keep working after promotion to TEST/PROD, where module_builder
itself doesn't exist.

Security posture:
  - Local files are sandboxed to this project's data/ directory — a path
    that resolves outside of it (via .., a symlink, etc.) is rejected.
  - A fixed set of known-sensitive files (password hashes, auth secrets —
    the same list .gitignore already treats as sensitive) is never listed
    or readable through this module, regardless of path.
  - URLs are restricted to http/https and a short timeout + response-size
    cap; loopback/link-local/multicast/reserved addresses are rejected
    (baseline SSRF hygiene) — ordinary internal/corporate hosts (RFC1918
    ranges) are deliberately NOT blocked, since reaching internal servers
    is exactly what this platform's other modules already do.
"""

import ipaddress
import json
import os
import socket
from datetime import date, datetime
from urllib.parse import urlparse

import pandas as pd
import requests

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA_DIR = os.path.join(PROJECT_ROOT, "data")

ALLOWED_EXTENSIONS = {".csv", ".json", ".xlsx", ".xls"}

# Same sensitive-file list as .gitignore's "never commit this" section —
# these must never be listed or read through the data-binding UI either.
_SENSITIVE_RELATIVE_PATHS = {
    "company_config.json",
    "users.json",
    "auth_settings.json",
    "login_lockouts.json",
    "login_audit.jsonl",
}

MAX_URL_RESPONSE_BYTES = 2 * 1024 * 1024  # 2MB
MAX_SAMPLE_ROWS = 20


class DataBindingError(ValueError):
    """Raised for anything unsafe or unreadable — message is safe to show the user."""


def _is_sensitive(rel_path):
    norm = rel_path.replace("\\", "/").lstrip("/")
    return norm in _SENSITIVE_RELATIVE_PATHS or norm.startswith("certs/")


def list_data_files():
    """Every readable, non-sensitive CSV/JSON/Excel file under data/,
    as paths relative to data/ (forward-slash, for use in URLs/UI)."""
    results = []
    for root, dirs, files in os.walk(DATA_DIR):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", "debug", "certs", "windchill_docs")]
        for fname in files:
            ext = os.path.splitext(fname)[1].lower()
            if ext not in ALLOWED_EXTENSIONS:
                continue
            full = os.path.join(root, fname)
            rel = os.path.relpath(full, DATA_DIR).replace("\\", "/")
            if _is_sensitive(rel):
                continue
            results.append(rel)
    return sorted(results)


def _resolve_safe_path(rel_path):
    if not rel_path or ".." in rel_path.replace("\\", "/").split("/"):
        raise DataBindingError("Invalid file path.")
    if _is_sensitive(rel_path):
        raise DataBindingError("This file cannot be used as a data source.")
    abs_path = os.path.realpath(os.path.join(DATA_DIR, rel_path))
    data_dir_real = os.path.realpath(DATA_DIR)
    if os.path.commonpath([abs_path, data_dir_real]) != data_dir_real:
        raise DataBindingError("File path must stay within the data/ directory.")
    if not os.path.isfile(abs_path):
        raise DataBindingError("File not found.")
    return abs_path


def _rows_from_records(records):
    records = records[:MAX_SAMPLE_ROWS]
    columns = []
    for rec in records:
        for k in rec.keys():
            if k not in columns:
                columns.append(k)
    return columns, records


def _json_safe(value):
    """Convert dataframe values to values Flask can return as JSON."""
    if value is None or pd.isna(value):
        return None
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if hasattr(value, "item"):
        try:
            return value.item()
        except ValueError:
            pass
    return value


def _dataframe_preview(df):
    """Return a JSON-safe preview of a dataframe."""
    df = df.where(pd.notnull(df), None)
    rows = [
        {str(key): _json_safe(value) for key, value in row.items()}
        for row in df.to_dict("records")
    ]
    return {"columns": [str(column) for column in df.columns], "sample_rows": rows}


def _infer_columns_rows_from_json(data):
    if isinstance(data, list):
        records = [r for r in data if isinstance(r, dict)]
        if records:
            return _rows_from_records(records)
        return [], []
    if isinstance(data, dict):
        # Common convention in this codebase (e.g. gantt_data.json): a dict
        # with one list-of-dicts value holding the actual records.
        list_values = [v for v in data.values() if isinstance(v, list) and v and isinstance(v[0], dict)]
        if list_values:
            return _rows_from_records(list_values[0])
        return list(data.keys()), [data]
    return [], []


def inspect_file(rel_path):
    """Returns {'columns': [...], 'sample_rows': [...]} for a file under data/."""
    abs_path = _resolve_safe_path(rel_path)
    ext = os.path.splitext(abs_path)[1].lower()

    if ext == ".csv":
        df = pd.read_csv(abs_path, nrows=MAX_SAMPLE_ROWS)
        return _dataframe_preview(df)

    if ext in (".xlsx", ".xls"):
        df = pd.read_excel(abs_path, nrows=MAX_SAMPLE_ROWS)
        return _dataframe_preview(df)

    if ext == ".json":
        with open(abs_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        columns, rows = _infer_columns_rows_from_json(data)
        return {"columns": columns, "sample_rows": rows}

    raise DataBindingError(f"Unsupported file type: {ext}")


def _validate_url_target(url):
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise DataBindingError("Only http:// and https:// URLs are supported.")
    if not parsed.hostname:
        raise DataBindingError("Invalid URL.")
    try:
        addr = socket.gethostbyname(parsed.hostname)
        ip = ipaddress.ip_address(addr)
    except (socket.gaierror, ValueError):
        raise DataBindingError("Could not resolve host.")
    if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
        raise DataBindingError("This address is not allowed as a data source.")


def fetch_url(url):
    """Returns {'columns': [...], 'sample_rows': [...]} for a JSON URL."""
    _validate_url_target(url)
    try:
        resp = requests.get(url, timeout=8, stream=True)
        resp.raise_for_status()
        chunks = []
        total = 0
        for chunk in resp.iter_content(chunk_size=8192):
            total += len(chunk)
            if total > MAX_URL_RESPONSE_BYTES:
                raise DataBindingError("Response too large.")
            chunks.append(chunk)
        data = json.loads(b"".join(chunks).decode("utf-8", errors="replace"))
    except requests.RequestException as exc:
        raise DataBindingError(f"Request failed: {exc}")
    except json.JSONDecodeError:
        raise DataBindingError("Response was not valid JSON.")
    columns, rows = _infer_columns_rows_from_json(data)
    return {"columns": columns, "sample_rows": rows}


def load_source(source):
    """source = {'type': 'file'|'url', 'path': ...} or {'type': 'url', 'url': ...}.
    Single entry point generated routes.py code calls at request time."""
    if not source:
        return {"columns": [], "sample_rows": []}
    if source.get("type") == "file":
        return inspect_file(source.get("path"))
    if source.get("type") == "url":
        return fetch_url(source.get("url"))
    return {"columns": [], "sample_rows": []}
