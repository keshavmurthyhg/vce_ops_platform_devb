"""
rca_diagram/module/services/diagram_service.py
================================================
Persistence + auto-seed logic for the RCA Diagram Builder (5-Why /
Fishbone). Mirrors checklist/module/checklist_service.py's flat-JSON
_load()/_save() convention, and seeds new diagrams from the existing
RCA text pipeline (report/module/report_service.py + rca_service.py)
instead of duplicating any Snow.xlsx parsing or classification logic.
"""

import os
import json
import uuid
from datetime import datetime

from report.module.report_service import load_incident_data
from report.module.services.rca_service import build_rca

# This file sits one level deeper than checklist_service.py
# (module/services/ vs checklist's module/), so reaching PROJECT_ROOT
# needs one extra dirname() call.
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))          # .../rca_diagram/module/services
_MODULE_DIR = os.path.dirname(os.path.dirname(_THIS_DIR))       # .../rca_diagram
PROJECT_ROOT = os.path.dirname(_MODULE_DIR)                     # project root
DATA_FILE = os.path.join(PROJECT_ROOT, 'data', 'history', 'rca_diagrams.json')

DEFAULT_FISHBONE_CATEGORIES = [
    ('methods',     'Methods'),
    ('machines',    'Machines'),
    ('materials',   'Materials'),
    ('manpower',    'People'),
    ('measurement', 'Measurement'),
    ('environment', 'Environment'),
]


# ── Persistence ──────────────────────────────────────────────────────────────

def _load():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}


def _save(data):
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    with open(DATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, default=str)


# ── Seeding ──────────────────────────────────────────────────────────────────

def _seed_from_rca(incident_number):
    """Returns (problem_statement, root_cause, seed_error). On failure,
    problem_statement/root_cause are empty strings and seed_error carries
    a human-readable message — callers should still build an empty-but-
    editable diagram rather than failing the whole request."""
    try:
        raw = load_incident_data(incident_number)
    except Exception as exc:
        return "", "", str(exc)

    rca = build_rca(raw)
    return rca.get("problem_statement", ""), rca.get("root_cause", ""), None


def _build_five_why_seed(problem, root_cause):
    return {
        "problem": problem,
        "steps": [
            {"id": f"wy-{uuid.uuid4().hex}", "text": root_cause, "seeded": True},
            {"id": f"wy-{uuid.uuid4().hex}", "text": "", "seeded": True},
        ],
        "seeded": True,
        "edited": False,
        "updated_at": datetime.now().isoformat(),
        "updated_by": None,
    }


def _build_fishbone_seed(problem, root_cause):
    categories = []
    for key, label in DEFAULT_FISHBONE_CATEGORIES:
        causes = []
        if key == "methods" and root_cause:
            causes.append({"id": f"c-{uuid.uuid4().hex}", "text": root_cause})
        categories.append({"key": key, "label": label, "causes": causes})

    return {
        "effect": problem,
        "categories": categories,
        "seeded": True,
        "edited": False,
        "updated_at": datetime.now().isoformat(),
        "updated_by": None,
    }


# ── Public API ───────────────────────────────────────────────────────────────

def ensure_diagram(incident_number):
    """Return the existing record for this incident, or auto-seed both
    diagram types on first access. Returns (record, seed_error) — seed_error
    is None on success, or a message if the incident wasn't found in
    Snow.xlsx (the record is still created/returned, just empty)."""
    data = _load()
    record = data.get(incident_number)
    if record:
        return record, None

    problem, root_cause, seed_error = _seed_from_rca(incident_number)

    record = {
        "incident_number": incident_number,
        "created_at": datetime.now().isoformat(),
        "five_why": _build_five_why_seed(problem, root_cause),
        "fishbone": _build_fishbone_seed(problem, root_cause),
    }
    data[incident_number] = record
    _save(data)
    return record, seed_error


def save_diagram(incident_number, diagram_type, diagram_data, username):
    if diagram_type not in ("five_why", "fishbone"):
        raise ValueError(f"invalid diagram_type: {diagram_type}")

    data = _load()
    record = data.get(incident_number)
    if not record:
        record, _ = ensure_diagram(incident_number)
        data = _load()

    diagram = record[diagram_type]
    if diagram_type == "five_why":
        diagram["problem"] = diagram_data.get("problem", diagram["problem"])
        diagram["steps"] = diagram_data.get("steps", diagram["steps"])
    else:
        diagram["effect"] = diagram_data.get("effect", diagram["effect"])
        diagram["categories"] = diagram_data.get("categories", diagram["categories"])

    diagram["edited"] = True
    diagram["updated_at"] = datetime.now().isoformat()
    diagram["updated_by"] = username

    record[diagram_type] = diagram
    data[incident_number] = record
    _save(data)
    return record


def reseed_diagram(incident_number, diagram_type):
    """Re-runs seeding for a single diagram type and overwrites it,
    resetting seeded=True/edited=False. Returns (record, seed_error)."""
    if diagram_type not in ("five_why", "fishbone"):
        raise ValueError(f"invalid diagram_type: {diagram_type}")

    data = _load()
    record = data.get(incident_number)
    if not record:
        record, seed_error = ensure_diagram(incident_number)
        return record, seed_error

    problem, root_cause, seed_error = _seed_from_rca(incident_number)
    if diagram_type == "five_why":
        record["five_why"] = _build_five_why_seed(problem, root_cause)
    else:
        record["fishbone"] = _build_fishbone_seed(problem, root_cause)

    data[incident_number] = record
    _save(data)
    return record, seed_error
