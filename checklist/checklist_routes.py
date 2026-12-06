import os
import json
from copy import deepcopy

from flask import Blueprint, render_template, jsonify, request
from common.logger import setup_logger
from common.utils.auth import is_admin
from checklist.module import checklist_service as svc
from checklist.module.checklist_service import ChecklistLocked

logger = setup_logger("checklist")

BASE_DIR       = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_DIR   = os.path.join(BASE_DIR, 'templates')
STATIC_DIR     = os.path.join(BASE_DIR, 'statics')
GANTT_DATA_FILE = os.path.join(os.path.dirname(BASE_DIR), 'data', 'history', 'gantt_data.json')

checklist_bp = Blueprint(
    'checklist',
    __name__,
    template_folder=TEMPLATE_DIR,
    static_folder=STATIC_DIR,
    static_url_path='/checklist/static',
)


def _load_gantt_incidents():
    """Real incidents already tracked in the Gantt chart — used by the demo
    page so checklists can be tried against actual data instead of fakes."""
    if not os.path.exists(GANTT_DATA_FILE):
        return []
    with open(GANTT_DATA_FILE, 'r', encoding='utf-8') as f:
        data = json.load(f)
    items = [i for i in data.get('items', []) if i.get('status') != 'resolved']
    items.sort(key=lambda i: (i.get('priority', 'P4'), i.get('title', '')))
    return items


def _incident_is_resolved(incident_id):
    """Whether the parent Gantt item for this checklist is Resolved — once
    it is, the whole checklist freezes for everyone except admins."""
    if not os.path.exists(GANTT_DATA_FILE):
        return False
    with open(GANTT_DATA_FILE, 'r', encoding='utf-8') as f:
        data = json.load(f)
    item = next((i for i in data.get('items', []) if i.get('id') == incident_id), None)
    return bool(item and item.get('status') == 'resolved')


def _require_unlocked(incident_id):
    """Returns a (response, status) tuple to short-circuit with if this
    incident is resolved and the caller isn't an admin, else None."""
    if is_admin():
        return None
    if _incident_is_resolved(incident_id):
        return jsonify({'error': 'This incident is resolved — the checklist is locked. Only an admin can make further changes.'}), 403
    return None


def _decorate(record, admin):
    """Response-only copy of the record with a per-item `locked` flag and
    incident-level `resolved`/`is_admin` flags baked in, computed fresh on
    every request so the client never has to re-derive lock rules (which
    depend on server-side 'today' and the parent incident's live status)."""
    out = deepcopy(record)
    resolved = _incident_is_resolved(record['incident_id'])
    out['resolved'] = resolved
    out['is_admin'] = admin
    for section in out['sections']:
        for item in section['items']:
            if admin:
                item['locked'] = False
            elif resolved:
                item['locked'] = True
            else:
                item['locked'] = svc.is_item_locked(item)
    return out


# ── Pages ────────────────────────────────────────────────────────────────────

@checklist_bp.route('/checklist')
def checklist_demo_page():
    incidents = _load_gantt_incidents()
    for item in incidents:
        item['guessed_type'] = svc.guess_incident_type(item.get('category', ''), item.get('title', ''))
    logger.info("Checklist demo page loaded")
    return render_template('checklist_demo.html',
                            incidents=incidents,
                            incident_types=svc.INCIDENT_TYPES)


# ── API ──────────────────────────────────────────────────────────────────────

@checklist_bp.route('/api/checklist/types')
def get_types():
    return jsonify(svc.INCIDENT_TYPES)


@checklist_bp.route('/api/checklist/<incident_id>')
def get_checklist(incident_id):
    title = request.args.get('title', '')
    type_key = request.args.get('type', '') or svc.guess_incident_type(
        request.args.get('category', ''), title)
    record = svc.ensure_checklist(incident_id, title, type_key)
    admin = is_admin()
    record = _decorate(record, admin)
    return jsonify({'checklist': record, 'summary': svc.summary(record)})


@checklist_bp.route('/api/checklist/<incident_id>/type', methods=['POST'])
def change_type(incident_id):
    locked = _require_unlocked(incident_id)
    if locked:
        return locked
    payload = request.json or {}
    type_key = payload.get('type', 'general')
    if type_key not in svc.DOMAIN_ADDONS and type_key != 'general':
        logger.warning(f"Checklist {incident_id}: unknown type requested — {type_key}")
        return jsonify({'error': 'unknown type'}), 400
    record = svc.set_type(incident_id, type_key, payload.get('title'))
    logger.info(f"Checklist {incident_id}: type set to {type_key}")
    admin = is_admin()
    record = _decorate(record, admin)
    return jsonify({'checklist': record, 'summary': svc.summary(record)})


@checklist_bp.route('/api/checklist/<incident_id>/item', methods=['POST'])
def add_item(incident_id):
    locked = _require_unlocked(incident_id)
    if locked:
        return locked
    payload = request.json or {}
    text = (payload.get('text') or '').strip()
    if not text:
        return jsonify({'error': 'text required'}), 400
    record = svc.add_item(incident_id, text, payload.get('section_key', 'custom'))
    if not record:
        logger.warning(f"Checklist {incident_id}: add_item failed — checklist not found")
        return jsonify({'error': 'checklist not found'}), 404
    logger.info(f"Checklist {incident_id}: item added — {text}")
    admin = is_admin()
    record = _decorate(record, admin)
    return jsonify({'checklist': record, 'summary': svc.summary(record)})


@checklist_bp.route('/api/checklist/<incident_id>/item/<item_id>', methods=['PATCH'])
def update_item(incident_id, item_id):
    locked = _require_unlocked(incident_id)
    if locked:
        return locked
    payload = request.json or {}
    state = payload.get('state')
    comment = payload.get('comment')
    if state is None and comment is None:
        return jsonify({'error': 'state or comment required'}), 400
    admin = is_admin()
    try:
        record = svc.set_item_state(incident_id, item_id, state, comment, admin=admin)
    except ValueError as exc:
        logger.warning(f"Checklist {incident_id}: update_item {item_id} rejected — {exc}")
        return jsonify({'error': str(exc)}), 400
    except ChecklistLocked as exc:
        logger.warning(f"Checklist {incident_id}: update_item {item_id} blocked — {exc}")
        return jsonify({'error': str(exc)}), 403
    if not record:
        return jsonify({'error': 'not found'}), 404
    logger.info(f"Checklist {incident_id}: item {item_id} updated"
                f"{f' (state={state})' if state is not None else ''}"
                f"{' (comment)' if comment is not None else ''}")
    record = _decorate(record, admin)
    return jsonify({'checklist': record, 'summary': svc.summary(record)})


@checklist_bp.route('/api/checklist/<incident_id>/item/<item_id>/reset', methods=['POST'])
def reset_item(incident_id, item_id):
    admin = is_admin()
    try:
        record = svc.reset_item(incident_id, item_id, admin=admin)
    except ChecklistLocked as exc:
        logger.warning(f"Checklist {incident_id}: reset_item {item_id} blocked — {exc}")
        return jsonify({'error': str(exc)}), 403
    if not record:
        return jsonify({'error': 'not found'}), 404
    logger.info(f"Checklist {incident_id}: item {item_id} reset by admin")
    record = _decorate(record, admin)
    return jsonify({'checklist': record, 'summary': svc.summary(record)})


@checklist_bp.route('/api/checklist/<incident_id>/item/<item_id>', methods=['DELETE'])
def delete_item(incident_id, item_id):
    locked = _require_unlocked(incident_id)
    if locked:
        return locked
    admin = is_admin()
    try:
        record = svc.delete_item(incident_id, item_id, admin=admin)
    except ChecklistLocked as exc:
        logger.warning(f"Checklist {incident_id}: delete_item {item_id} blocked — {exc}")
        return jsonify({'error': str(exc)}), 403
    if not record:
        return jsonify({'error': 'not found (or item is not custom)'}), 404
    logger.info(f"Checklist {incident_id}: item {item_id} deleted")
    record = _decorate(record, admin)
    return jsonify({'checklist': record, 'summary': svc.summary(record)})
