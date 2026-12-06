import os
import re
import json
import uuid
from datetime import datetime, date

MODULE_DIR  = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(MODULE_DIR)
DATA_FILE = os.path.join(PROJECT_ROOT, 'data', 'history', 'checklists.json')

STATES = ('pending', 'pass', 'fail', 'na')


class ChecklistLocked(Exception):
    """Raised when a non-admin caller tries to edit/delete an item that
    business rules say is no longer editable (see is_item_locked)."""

# ── Incident type taxonomy ──────────────────────────────────────────────────
# Nothing like this exists elsewhere in the app yet — defined fresh here so a
# checklist's domain add-on section can be picked automatically.
INCIDENT_TYPES = [
    {'key': 'general',     'label': 'General'},
    {'key': 'access',      'label': 'Access / Security'},
    {'key': 'data',        'label': 'WTPart / WTDocument / CAD Data'},
    {'key': 'workflow',    'label': 'Workflow'},
    {'key': 'integration', 'label': 'Integration (ERP / MES / ThingWorx / GTX)'},
    {'key': 'infra',       'label': 'Batch / Index / Infra'},
    {'key': 'vendor',      'label': 'Vendor (PTC) Ticket'},
    {'key': 'release',     'label': 'Environment / Release'},
]
_TYPE_LABELS = {t['key']: t['label'] for t in INCIDENT_TYPES}

CORE_CHECKLIST = [
    {'key': 'triage', 'label': 'Intake & Triage', 'items': [
        'Priority (P1-P4) and category confirmed',
        'Impacted users / site / business unit identified',
        'Reporter acknowledged within SLA',
        'Checked for duplicate / parent incident',
        'Environment confirmed (PROD/STAGE/TEST) and Windchill version noted',
    ]},
    {'key': 'diagnosis', 'label': 'Diagnosis', 'items': [
        'Issue reproduced or repro steps confirmed',
        'Relevant logs pulled (MethodServer, Info*Engine, queue, index/search)',
        'Known error code / wt.* exception checked',
        'Root-cause domain determined',
        'Vendor (PTC) ticket opened if code-level defect suspected',
    ]},
    {'key': 'resolution', 'label': 'Resolution', 'items': [
        'Fix validated in non-prod first (if applicable)',
        'DCN / change raised if config or code change needed',
        'Fix applied to affected environment',
        'Data cleanup / orphan object correction verified',
        'Background job / queue reprocessed if applicable',
    ]},
    {'key': 'verification', 'label': 'Verification', 'items': [
        'Reporter confirms resolution',
        'Regression check on related workflows/objects',
        'Monitoring/performance normal post-fix',
    ]},
    {'key': 'closure', 'label': 'Closure', 'items': [
        'Root cause documented (link RCA doc if one was generated)',
        'Resolution notes added',
        'Preventive action identified if recurring',
        'Correct resolution code applied',
        'Stakeholders notified',
    ]},
]

DOMAIN_ADDONS = {
    'access': {'label': 'Domain Check: Access / Security', 'items': [
        'LDAP/SSO sync verified',
        "User's Windchill groups/roles/domain access checked",
        'Ad hoc / team access privileges reviewed',
        'Account lockout / password state checked',
    ]},
    'data': {'label': 'Domain Check: WTPart / WTDocument / CAD Data', 'items': [
        'Checkout/checkin state verified',
        'Revision/iteration and lifecycle state checked',
        'CAD worker / visualization queue status checked',
        'Structure/BOM (WTPart usage links) integrity checked',
        'Content vault storage/replication checked',
    ]},
    'workflow': {'label': 'Domain Check: Workflow', 'items': [
        'Workflow instance status/current activity identified',
        'Assigned participant/role validated',
        'Escalation rule / robot task checked',
        'Workflow template/process config reviewed for defect',
    ]},
    'integration': {'label': 'Domain Check: Integration', 'items': [
        'Integration queue/message log checked',
        'Mapping/config table verified',
        'End-to-end test transaction re-run',
        'Corresponding system (SAP/MES/ThingWorx) status confirmed',
    ]},
    'infra': {'label': 'Domain Check: Batch / Index / Infra', 'items': [
        'Background method server / queue status checked',
        'Index rebuild / search service health checked',
        'Scheduled job (backup, purge, replication) logs reviewed',
        'License server / DB connection pool checked',
    ]},
    'vendor': {'label': 'Domain Check: Vendor (PTC) Ticket', 'items': [
        'PTC case opened with repro steps + logs attached',
        'Severity aligned with internal priority',
        'Case status tracked and kept in sync with Gantt vendor_ticket',
        'PTC-provided fix/patch validated before prod deployment',
    ]},
    'release': {'label': 'Domain Check: Environment / Release', 'items': [
        'Change validated in test/stage before Prod',
        'Downstream impact checked (e.g. CAD admin checkout scraper)',
        'Rollback plan documented',
        'Post-deployment smoke test executed',
    ]},
}

# Keyword -> type, used to auto-guess a type for existing incidents that have
# no explicit tag. First match wins; falls back to 'general'.
_KEYWORD_TYPE_HINTS = [
    ('vendor_ticket', None, 'vendor'),
    (None, ('login', 'sso', 'ldap', 'access', 'password', 'locked', 'permission'), 'access'),
    (None, ('workflow', 'activity', 'robot', 'escalat'), 'workflow'),
    (None, ('part', 'document', 'dcn', 'cad', 'creo', 'checkout', 'checkin', 'revision', 'bom', 'structure'), 'data'),
    (None, ('integration', 'erp', 'thingworx', 'gtx', 'sap', 'mes', 'interface'), 'integration'),
    (None, ('index', 'queue', 'batch', 'replicat', 'backup', 'license', 'method server'), 'infra'),
    (None, ('migration', 'deploy', 'release', 'rollback', 'upgrade'), 'release'),
]


def guess_incident_type(category='', title=''):
    """Whole-word keyword match (not substring) — a naive `'sso' in text`
    check misfires on words like "associated", so keywords are matched on
    word boundaries via regex instead."""
    cat = (category or '').lower()
    text = (title or '').lower()
    for cat_match, keywords, type_key in _KEYWORD_TYPE_HINTS:
        if cat_match and cat == cat_match:
            return type_key
        if keywords and any(re.search(rf'\b{re.escape(k)}\b', text) for k in keywords):
            return type_key
    return 'general'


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


def _new_item(text, custom=False):
    return {
        'id': uuid.uuid4().hex,
        'text': text,
        'state': 'pending',
        'comment': '',
        'custom': custom,
        'updated_at': None,
    }


def _build_sections(incident_type):
    sections = [
        {'key': s['key'], 'label': s['label'], 'items': [_new_item(t) for t in s['items']]}
        for s in CORE_CHECKLIST
    ]
    addon = DOMAIN_ADDONS.get(incident_type)
    if addon:
        sections.append({
            'key': 'domain',
            'label': addon['label'],
            'items': [_new_item(t) for t in addon['items']],
        })
    return sections


# ── Public API ───────────────────────────────────────────────────────────────

def get_checklist(incident_id):
    return _load().get(incident_id)


def ensure_checklist(incident_id, incident_title='', incident_type='general'):
    """Return the existing checklist for an incident, generating it on first
    access — this is the 'auto-generated as soon as an incident is reported'
    entry point."""
    data = _load()
    record = data.get(incident_id)
    if record:
        return record

    now = datetime.now().isoformat()
    record = {
        'incident_id': incident_id,
        'incident_title': incident_title,
        'type': incident_type,
        'type_label': _TYPE_LABELS.get(incident_type, incident_type),
        'generated_at': now,
        'updated_at': now,
        'sections': _build_sections(incident_type),
    }
    data[incident_id] = record
    _save(data)
    return record


def set_type(incident_id, incident_type, incident_title=None):
    """Change an incident's domain type, replacing its domain add-on section
    with the one for the new type. Core sections and any custom items keep
    their existing state untouched."""
    data = _load()
    record = data.get(incident_id)
    if not record:
        record = ensure_checklist(incident_id, incident_title or '', incident_type)
        return record

    if incident_title is not None:
        record['incident_title'] = incident_title
    record['type'] = incident_type
    record['type_label'] = _TYPE_LABELS.get(incident_type, incident_type)

    record['sections'] = [s for s in record['sections'] if s['key'] != 'domain']
    addon = DOMAIN_ADDONS.get(incident_type)
    if addon:
        record['sections'].append({
            'key': 'domain',
            'label': addon['label'],
            'items': [_new_item(t) for t in addon['items']],
        })

    record['updated_at'] = datetime.now().isoformat()
    data[incident_id] = record
    _save(data)
    return record


def is_item_committed(item):
    """An item counts as 'committed' once it carries any real content — a
    non-pending state or a non-empty comment — the point past which its
    content should stop being casually overwritten."""
    return item['state'] != 'pending' or bool(item.get('comment'))


def is_item_locked(item):
    """True when a non-admin should no longer be able to edit (or, for
    custom items, delete) this item.

    Both built-in and custom items stay editable through the calendar day
    they were last touched (fixing a typo, or a stray click on a just-added
    custom item, same-day is fine), then lock from the next day on — custom
    items don't get a shorter fuse than built-ins just for being ad-hoc."""
    if not is_item_committed(item):
        return False
    updated_at = item.get('updated_at') or ''
    return updated_at[:10] != date.today().isoformat()


def set_item_state(incident_id, item_id, state=None, comment=None, admin=False):
    if state is not None and state not in STATES:
        raise ValueError(f'invalid state: {state}')

    data = _load()
    record = data.get(incident_id)
    if not record:
        return None

    for section in record['sections']:
        for item in section['items']:
            if item['id'] == item_id:
                if not admin and is_item_locked(item):
                    raise ChecklistLocked('This item is locked and can no longer be edited.')
                if state is not None:
                    item['state'] = state
                if comment is not None:
                    item['comment'] = comment
                item['updated_at'] = datetime.now().isoformat()
                record['updated_at'] = item['updated_at']
                data[incident_id] = record
                _save(data)
                return record
    return None


def reset_item(incident_id, item_id, admin=False):
    """Admin-only: force an item (locked or not) back to its untouched
    pending/no-comment state, for correcting another user's mistake.
    Non-admins get the same ChecklistLocked treatment as any other write —
    this is not a general-purpose editing bypass, only a correction tool."""
    if not admin:
        raise ChecklistLocked('Only an admin can reset a checklist item.')

    data = _load()
    record = data.get(incident_id)
    if not record:
        return None

    for section in record['sections']:
        for item in section['items']:
            if item['id'] == item_id:
                item['state'] = 'pending'
                item['comment'] = ''
                item['updated_at'] = datetime.now().isoformat()
                record['updated_at'] = item['updated_at']
                data[incident_id] = record
                _save(data)
                return record
    return None


def add_item(incident_id, text, section_key='custom'):
    data = _load()
    record = data.get(incident_id)
    if not record:
        return None

    section = next((s for s in record['sections'] if s['key'] == section_key), None)
    if not section:
        section = {'key': 'custom', 'label': 'Custom Checks', 'items': []}
        record['sections'].append(section)

    section['items'].append(_new_item(text, custom=True))
    record['updated_at'] = datetime.now().isoformat()
    data[incident_id] = record
    _save(data)
    return record


def delete_item(incident_id, item_id, admin=False):
    data = _load()
    record = data.get(incident_id)
    if not record:
        return None

    for section in record['sections']:
        target = next((i for i in section['items'] if i['id'] == item_id and i['custom']), None)
        if not target:
            continue
        if not admin and is_item_locked(target):
            raise ChecklistLocked('This custom check item has already been committed and can no longer be deleted.')
        section['items'] = [i for i in section['items'] if i['id'] != item_id]
        record['sections'] = [s for s in record['sections'] if s['items'] or s['key'] != 'custom']
        record['updated_at'] = datetime.now().isoformat()
        data[incident_id] = record
        _save(data)
        return record
    return None


def summary(record):
    counts = {'pending': 0, 'pass': 0, 'fail': 0, 'na': 0}
    for section in record.get('sections', []):
        for item in section['items']:
            counts[item['state']] += 1
    total = sum(counts.values())
    done = total - counts['pending']
    return {
        **counts,
        'total': total,
        'percent_complete': round(done / total * 100) if total else 0,
    }
