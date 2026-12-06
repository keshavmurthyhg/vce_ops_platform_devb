import os
import json
import uuid
from datetime import datetime, timedelta

MODULE_DIR   = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(MODULE_DIR)
DATA_DIR     = os.path.join(PROJECT_ROOT, 'data', 'leave_tracker')

MEMBERS_FILE  = os.path.join(DATA_DIR, 'team_members.json')
LEAVES_FILE   = os.path.join(DATA_DIR, 'leaves.json')
CALENDAR_FILE = os.path.join(DATA_DIR, 'holiday_calendar.json')

# Leave types a user can log against a date. "away" is the manual stand-in
# for the "away more than 2 hours during working hours" rule — there is no
# live Teams/Graph presence signal wired into this platform, so it's a
# self-reported entry rather than something auto-detected.
LEAVE_TYPES = [
    {'key': 'planned',  'label': 'Planned Leave', 'color': '#1565c0'},
    {'key': 'sick',     'label': 'Sick Leave',    'color': '#c4314b'},
    {'key': 'comp_off', 'label': 'Comp Off',      'color': '#6a1b9a'},
    {'key': 'rh',       'label': 'Restricted Holiday (RH)', 'color': '#e65100'},
    {'key': 'ch',       'label': 'Company Holiday (CH)',    'color': '#2e7d32'},
    {'key': 'away',     'label': 'Away > 2hr (working hours)', 'color': '#8b6914'},
]
_TYPE_KEYS = {t['key'] for t in LEAVE_TYPES}

# Types counted in the personal "earned leave" ledger — org-wide RH/CH are
# tracked separately (they aren't drawn from an individual's own leave quota).
LEDGER_TYPES = {'planned', 'sick', 'comp_off', 'away'}


class LeaveTrackerError(ValueError):
    """Raised for any client-correctable validation failure."""


# ── Generic JSON load/save ──────────────────────────────────────────────────

def _load(path, default):
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    return default


def _save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2)


def _load_members():
    return _load(MEMBERS_FILE, [])


def _save_members(data):
    _save(MEMBERS_FILE, data)


def _load_leaves():
    return _load(LEAVES_FILE, [])


def _save_leaves(data):
    _save(LEAVES_FILE, data)


def _load_calendar():
    return _load(CALENDAR_FILE, {})


def _save_calendar(data):
    _save(CALENDAR_FILE, data)


def _parse_date(value):
    try:
        return datetime.strptime(value, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        raise LeaveTrackerError(f'invalid date: {value!r} (expected YYYY-MM-DD)')


# ── Team members ─────────────────────────────────────────────────────────────

def _sorted_by_group_then_name(members):
    return sorted(members, key=lambda m: (m.get('support_group', ''), m.get('name', '')))


def list_members(include_inactive=False):
    members = _load_members()
    if not include_inactive:
        members = [m for m in members if m.get('active', True)]
    return _sorted_by_group_then_name(members)


def get_member(member_id):
    return next((m for m in _load_members() if m['id'] == member_id), None)


def _slugify(name):
    slug = ''.join(c.lower() if c.isalnum() else '-' for c in name.strip())
    while '--' in slug:
        slug = slug.replace('--', '-')
    return slug.strip('-') or uuid.uuid4().hex[:8]


def add_member(name, support_group='L2', start_time='09:00', end_time='18:00', start_date=None):
    name = (name or '').strip()
    if not name:
        raise LeaveTrackerError('name is required')

    members = _load_members()
    base_id = _slugify(name)
    member_id = base_id
    n = 2
    existing_ids = {m['id'] for m in members}
    while member_id in existing_ids:
        member_id = f'{base_id}-{n}'
        n += 1

    member = {
        'id': member_id,
        'name': name,
        'support_group': support_group or 'L2',
        'active': True,
        'working_hours': [{
            'start_date': start_date or datetime.now().date().isoformat(),
            'start_time': start_time or '09:00',
            'end_time': end_time or '18:00',
            'label': 'Standard',
        }],
    }
    members.append(member)
    _save_members(members)
    return member


def update_member(member_id, patch):
    members = _load_members()
    member = next((m for m in members if m['id'] == member_id), None)
    if not member:
        return None

    if 'name' in patch and patch['name']:
        member['name'] = patch['name'].strip()
    if 'support_group' in patch and patch['support_group']:
        member['support_group'] = patch['support_group']
    if 'active' in patch:
        member['active'] = bool(patch['active'])

    _save_members(members)
    return member


def add_working_hours(member_id, start_date, start_time, end_time, label='Updated'):
    """Appends a new working-hours period rather than overwriting the
    existing schedule, so past weeks keep the hours that were actually in
    effect at the time."""
    _parse_date(start_date)
    members = _load_members()
    member = next((m for m in members if m['id'] == member_id), None)
    if not member:
        return None

    member.setdefault('working_hours', []).append({
        'start_date': start_date,
        'start_time': start_time,
        'end_time': end_time,
        'label': label or 'Updated',
    })
    member['working_hours'].sort(key=lambda w: w['start_date'])
    _save_members(members)
    return member


def delete_working_hours(member_id, index):
    members = _load_members()
    member = next((m for m in members if m['id'] == member_id), None)
    if not member or not (0 <= index < len(member.get('working_hours', []))):
        return None
    if len(member['working_hours']) <= 1:
        raise LeaveTrackerError('a member must keep at least one working-hours entry')
    member['working_hours'].pop(index)
    _save_members(members)
    return member


def resolve_working_hours(member, on_date):
    """The working-hours entry in effect on the given date — the one with
    the latest start_date that is still <= on_date."""
    schedule = sorted(member.get('working_hours', []), key=lambda w: w['start_date'])
    on_date_str = on_date if isinstance(on_date, str) else on_date.isoformat()
    current = None
    for entry in schedule:
        if entry['start_date'] <= on_date_str:
            current = entry
        else:
            break
    return current or (schedule[0] if schedule else None)


def deactivate_member(member_id):
    return update_member(member_id, {'active': False})


# ── Leave entries ────────────────────────────────────────────────────────────

def list_leaves(year=None, member_id=None):
    leaves = _load_leaves()
    if year:
        year = str(year)
        leaves = [l for l in leaves if l['date'][:4] == year]
    if member_id:
        leaves = [l for l in leaves if l['member_id'] == member_id]
    return sorted(leaves, key=lambda l: l['date'])


def _validate_type_hours(leave_type, hours):
    if leave_type not in _TYPE_KEYS:
        raise LeaveTrackerError(f'unknown leave type: {leave_type!r}')
    try:
        hours = float(hours)
    except (TypeError, ValueError):
        raise LeaveTrackerError('hours must be a number')
    if hours <= 0:
        raise LeaveTrackerError('hours must be greater than 0')
    if leave_type == 'away' and hours <= 2:
        raise LeaveTrackerError('an "away" entry must record more than 2 hours — shorter absences during working hours do not need to be logged')
    return hours


def add_leave(member_id, date, leave_type, hours=1, note=''):
    if not get_member(member_id):
        raise LeaveTrackerError('unknown team member')
    _parse_date(date)
    hours = _validate_type_hours(leave_type, hours)

    leaves = _load_leaves()
    entry = {
        'id': uuid.uuid4().hex,
        'member_id': member_id,
        'date': date,
        'type': leave_type,
        'hours': hours,
        'note': (note or '').strip(),
    }
    leaves.append(entry)
    _save_leaves(leaves)
    return entry


def add_leave_range(member_id, start_date, end_date, leave_type, hours=1, note='', skip_weekends=True):
    start = _parse_date(start_date)
    end = _parse_date(end_date)
    if end < start:
        raise LeaveTrackerError('end_date must not be before start_date')

    created = []
    day = start
    while day <= end:
        if not skip_weekends or day.weekday() < 5:
            created.append(add_leave(member_id, day.isoformat(), leave_type, hours, note))
        day += timedelta(days=1)
    return created


def update_leave(leave_id, patch):
    leaves = _load_leaves()
    entry = next((l for l in leaves if l['id'] == leave_id), None)
    if not entry:
        return None

    new_type = patch.get('type', entry['type'])
    new_hours = patch.get('hours', entry['hours'])
    entry['hours'] = _validate_type_hours(new_type, new_hours)
    entry['type'] = new_type
    if 'date' in patch:
        _parse_date(patch['date'])
        entry['date'] = patch['date']
    if 'note' in patch:
        entry['note'] = (patch['note'] or '').strip()

    _save_leaves(leaves)
    return entry


def delete_leave(leave_id):
    leaves = _load_leaves()
    remaining = [l for l in leaves if l['id'] != leave_id]
    if len(remaining) == len(leaves):
        return False
    _save_leaves(remaining)
    return True


# ── Holiday calendar (org-wide RH/CH reference) ─────────────────────────────

def get_holiday_calendar(year):
    return _load_calendar().get(str(year), {})


def set_holiday_calendar(year, location, rh_dates, ch_dates):
    calendar = _load_calendar()
    year_key = str(year)
    calendar.setdefault(year_key, {})
    calendar[year_key][location] = {
        'RH': sorted(set(rh_dates or [])),
        'CH': sorted(set(ch_dates or [])),
    }
    _save_calendar(calendar)
    return calendar[year_key][location]


# ── Aggregation ──────────────────────────────────────────────────────────────

def team_grid(year):
    """One row per member who was actually 'present' that year: anyone with
    at least one leave entry that year (active or not — so a former team
    member's history keeps showing up for the years they were present, and
    quietly drops off in years after they left), plus every active member
    for the current real-world year specifically, so the current roster is
    always visible even before anyone's logged a leave yet this year."""
    leaves = list_leaves(year=year)
    by_member = {}
    for l in leaves:
        by_member.setdefault(l['member_id'], []).append(l)

    is_current_year = str(year) == str(datetime.now().year)
    members = _sorted_by_group_then_name([
        m for m in _load_members()
        if m['id'] in by_member or (is_current_year and m.get('active', True))
    ])

    rows = []
    for member in members:
        entries = sorted(by_member.get(member['id'], []), key=lambda l: l['date'])
        months = {str(m): [] for m in range(1, 13)}
        total = 0.0
        for e in entries:
            month = str(int(e['date'][5:7]))
            months[month].append(e)
            total += e['hours']
        rows.append({
            'member_id': member['id'],
            'name': member['name'],
            'support_group': member.get('support_group', ''),
            'active': member.get('active', True),
            'months': months,
            'total_days': round(total, 2),
        })
    return rows


def individual_ledger(member_id, year):
    """A single member's personal leave ledger — excludes org-wide RH/CH,
    same distinction as the 'Earned Leave Tracker' sheet vs the RH/CH one."""
    entries = [e for e in list_leaves(year=year, member_id=member_id) if e['type'] in LEDGER_TYPES]
    months = {str(m): [] for m in range(1, 13)}
    total = 0.0
    for e in entries:
        month = str(int(e['date'][5:7]))
        months[month].append(e)
        total += e['hours']
    return {'member_id': member_id, 'year': int(year), 'months': months, 'total_days': round(total, 2)}
