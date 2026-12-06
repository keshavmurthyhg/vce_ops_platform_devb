import os
import json
import uuid
from datetime import datetime, date, timedelta
from io import BytesIO

from flask import Blueprint, render_template, jsonify, request, send_file
from common.logger import setup_logger
from common.utils.auth import is_admin
from common.utils.report_naming import report_filename

logger = setup_logger("gantt")

BASE_DIR     = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_DIR = os.path.join(BASE_DIR, 'templates')
STATIC_DIR   = os.path.join(BASE_DIR, 'statics')
DATA_FILE    = os.path.join(os.path.dirname(BASE_DIR), 'data', 'history', 'gantt_data.json')

gantt_bp = Blueprint(
    'gantt',
    __name__,
    template_folder=TEMPLATE_DIR,
    static_folder=STATIC_DIR,
    static_url_path='/gantt/static',
)


# ── Persistence helpers ───────────────────────────────────────────────────────

def _load():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {'items': []}


def _save(data):
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    with open(DATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, default=str)


# ── Routes ────────────────────────────────────────────────────────────────────

@gantt_bp.route('/gantt')
@gantt_bp.route('/gantt-chart')
def gantt_page():
    logger.info("Gantt Chart page loaded")
    return render_template('gantt.html')


@gantt_bp.route('/api/gantt/data')
def get_data():
    return jsonify(_load())



@gantt_bp.route('/api/gantt/item', methods=['POST'])
def create_item():
    data = _load()
    item = request.json or {}
    item['id']             = str(uuid.uuid4())
    item['created_at']     = datetime.now().isoformat()
    item.setdefault('daily_progress', {})
    item.setdefault('status',     'open')
    item.setdefault('start_date', date.today().isoformat())
    item.setdefault('end_date',   None)
    item.setdefault('priority',   'P2')
    item.setdefault('owner',      '')
    data['items'].append(item)
    _save(data)
    return jsonify(item), 201


RESOLVED_LOCK_MSG = 'This incident is resolved and can no longer be modified. Only an admin can make further changes.'


@gantt_bp.route('/api/gantt/item/<item_id>', methods=['PUT'])
def update_item(item_id):
    data = _load()
    for i, item in enumerate(data['items']):
        if item['id'] == item_id:
            if item.get('status') == 'resolved' and not is_admin():
                return jsonify({'error': RESOLVED_LOCK_MSG}), 403
            updates = request.json or {}
            updates.pop('id',         None)
            updates.pop('created_at', None)
            data['items'][i].update(updates)
            data['items'][i]['updated_at'] = datetime.now().isoformat()
            _save(data)
            return jsonify(data['items'][i])
    return jsonify({'error': 'Not found'}), 404


@gantt_bp.route('/api/gantt/item/<item_id>', methods=['DELETE'])
def delete_item(item_id):
    data = _load()
    target = next((i for i in data['items'] if i['id'] == item_id), None)
    if not target:
        return jsonify({'error': 'Not found'}), 404
    if target.get('status') == 'resolved' and not is_admin():
        return jsonify({'error': RESOLVED_LOCK_MSG}), 403
    data['items'] = [i for i in data['items'] if i['id'] != item_id]
    _save(data)
    return jsonify({'ok': True})


@gantt_bp.route('/api/gantt/progress', methods=['POST'])
def update_progress():
    payload  = request.json or {}
    item_id  = payload.get('item_id')
    date_str = payload.get('date')
    comment  = payload.get('comment', '').strip()
    status   = payload.get('status', '')

    if not item_id or not date_str:
        return jsonify({'error': 'item_id and date required'}), 400

    admin = is_admin()
    data = _load()
    for item in data['items']:
        if item['id'] == item_id:
            if not admin:
                if item.get('status') == 'resolved':
                    return jsonify({'error': 'This incident is resolved — progress notes are locked. Only an admin can make further changes.'}), 403
                existing = (item.get('daily_progress') or {}).get(date_str)
                if existing:
                    entry_day = (existing.get('updated_at') or '')[:10]
                    if entry_day and entry_day != date.today().isoformat():
                        return jsonify({'error': 'This note is from a previous day and can no longer be edited.'}), 403

            dp = item.setdefault('daily_progress', {})
            if comment or status:
                dp[date_str] = {
                    'comment':    comment,
                    'status':     status,
                    'updated_at': datetime.now().isoformat(),
                }
            elif date_str in dp:
                del dp[date_str]
            _save(data)
            return jsonify({'ok': True, 'entry': dp.get(date_str)})

    return jsonify({'error': 'Item not found'}), 404


# ── Ops-center sync ──────────────────────────────────────────────────────────

#  Source values gantt_service.py assigns to auto-synced (non-manual) items —
#  anything else was created by hand through the UI and must never be touched
#  by the auto-update/reconcile steps below.
_AUTO_SYNC_SOURCES = ('snow', 'ops_center', 'wm', 'search')

#  Categories fully recomputed from source on every sync — membership itself
#  (not just status) is source-of-truth: SNOW incidents only while assigned to
#  TRACKER_USERS, Azure bugs/stories only while created by TRACKER_USERS and
#  not Closed/Resolved, vendor tickets only while active in Ptc.csv,
#  integration failures only within the rolling PROD/14-day window. Anything
#  previously synced into these categories that no longer appears among
#  fresh candidates is stale and must not stick around indefinitely.
_RECONCILED_CATEGORIES = {'incident', 'vendor_ticket', 'azure', 'integration'}


@gantt_bp.route('/api/gantt/sync', methods=['POST'])
def sync_from_ops():
    """
    Pull fresh data from all ops center sources, then:
      1. Update the source_status (and gantt status) of existing tracked items
         — if a ticket is now closed in the source, mark it resolved in the gantt.
      1b. Reconcile stale items in _RECONCILED_CATEGORIES that no longer appear
          among the fresh candidates (e.g. Azure bug/story now Closed/Resolved,
          vendor ticket closed in Ptc.csv, integration failure aged out of the
          14-day/PROD window) — dropped if never annotated, else marked
          resolved so any daily-progress history is preserved.
      2. Upsert new active items not yet present in the gantt.
    """
    from gantt.module.gantt_service import (
        build_gantt_items_from_ops,
        get_current_source_statuses,
        CLOSED_STATUSES,
        _make_ref_url,
    )

    now   = datetime.now().isoformat()
    today = date.today().isoformat()

    # ── Step 0: (re)build ref_url for incident/vendor_ticket/azure via links.py ─
    # Always recompute (not just backfill blanks) so every clickable link stays
    # centrally managed by common/utils/links.py, even for items synced before
    # that module was wired in here.
    try:
        data     = _load()
        existing = data.get('items', [])
        backfilled = 0
        for item in existing:
            if item.get('category') not in ('incident', 'vendor_ticket', 'azure'):
                continue
            if not item.get('ref'):
                continue
            url = _make_ref_url(item.get('category', ''), item.get('ref', ''))
            if url and url != item.get('ref_url'):
                item['ref_url'] = url
                backfilled += 1
        if backfilled:
            _save(data)
            logger.info(f"Gantt sync: refreshed ref_url for {backfilled} existing items")
    except Exception as exc:
        logger.warning(f"Gantt sync: ref_url refresh failed — {exc}")

    # ── Step 1: fetch current source statuses and update existing items ───────
    updated = 0
    try:
        current_statuses = get_current_source_statuses()
        data     = _load()
        existing = data.get('items', [])

        for item in existing:
            # Only auto-update items that came from an ops-center/SNOW source
            if item.get('source') not in _AUTO_SYNC_SOURCES:
                continue
            key = (item.get('category', ''), item.get('ref', ''))
            if key not in current_statuses:
                continue

            new_src_status = current_statuses[key]
            old_src_status = item.get('source_status', '')

            if new_src_status == old_src_status:
                continue

            item['source_status'] = new_src_status
            item['updated_at']    = now

            if new_src_status.lower() in CLOSED_STATUSES:
                if item.get('status') != 'resolved':
                    item['status']   = 'resolved'
                    item['end_date'] = item.get('end_date') or today
                    updated += 1
            else:
                # Ticket was re-opened or status changed within active range
                from gantt.module.gantt_service import _map_status as _gs_map
                new_gantt = _gs_map(new_src_status)
                if item.get('status') in ('resolved',) or item.get('status') != new_gantt:
                    item['status']   = new_gantt
                    item['end_date'] = None
                    updated += 1

        data['items'] = existing
        _save(data)
        logger.info(f"Gantt sync step 1: {updated} items status-updated")
    except Exception as exc:
        logger.error(f"Sync status-update failed: {exc}", exc_info=True)
        return jsonify({'error': str(exc)}), 500

    # ── Build fresh candidates once, shared by reconcile (1b) and add (2) ─────
    try:
        candidates = build_gantt_items_from_ops()
    except Exception as exc:
        logger.error(f"Sync build_items failed: {exc}", exc_info=True)
        return jsonify({'ok': True, 'added': 0, 'updated': updated,
                        'total': len(existing), 'warning': str(exc)})

    fresh_keys = {
        (c.get('category', ''), c.get('ref', ''))
        for c in candidates
    }

    # ── Step 1b0: refresh priority/type/created_by/ref_links from candidates ──
    # gantt_service.py's data-fetching fixes (multi-case PTC lookups, Azure
    # priority enrichment, item_type/created_by capture) only take effect for
    # a field when it's recomputed — items that were already synced before
    # this ran would otherwise stay stuck with their old (often defaulted)
    # values forever, since step 1 above only touches status. Refresh these
    # fields on every existing auto-synced item that still matches a fresh
    # candidate, same pattern as the object_number/entry_id backfills below.
    try:
        candidate_by_key = {
            (c.get('category', ''), c.get('ref', '')): c
            for c in candidates
        }
        data       = _load()
        existing   = data.get('items', [])
        backfilled = 0
        for item in existing:
            if item.get('category') not in ('incident', 'vendor_ticket', 'azure'):
                continue
            if item.get('source') not in _AUTO_SYNC_SOURCES:
                continue
            cand = candidate_by_key.get((item.get('category', ''), item.get('ref', '')))
            if not cand:
                continue
            changed = False
            for field in ('priority', 'item_type', 'created_by', 'ref_links'):
                if field in cand and cand[field] != item.get(field):
                    item[field] = cand[field]
                    changed = True
            if changed:
                item['updated_at'] = now
                backfilled += 1
        if backfilled:
            _save(data)
            logger.info(f"Gantt sync: refreshed priority/type/created_by/ref_links for {backfilled} existing items")
    except Exception as exc:
        logger.warning(f"Gantt sync: field refresh backfill failed — {exc}")

    # ── Step 1c: backfill object_number/integration_name for existing items ───
    # Integration items that were kept as-is (unchanged) in step 1b below never
    # get their fields refreshed from the fresh candidate — so an item synced
    # before object_number/integration_name existed would stay stuck without a
    # Windchill link, or without its display name, forever. Copy them over
    # here whenever the candidate has a value we're missing.
    try:
        candidate_by_key = {
            (c.get('category', ''), c.get('ref', '')): c
            for c in candidates
            if c.get('category') == 'integration'
        }
        if candidate_by_key:
            data     = _load()
            existing = data.get('items', [])
            backfilled = 0
            for item in existing:
                if item.get('category') != 'integration':
                    continue
                key = (item.get('category', ''), item.get('ref', ''))
                cand = candidate_by_key.get(key)
                if not cand:
                    continue
                changed = False
                new_obj = cand.get('object_number', '')
                if new_obj and new_obj != item.get('object_number'):
                    item['object_number'] = new_obj
                    changed = True
                new_name = cand.get('integration_name', '')
                if new_name and new_name != item.get('integration_name'):
                    item['integration_name'] = new_name
                    changed = True
                if changed:
                    backfilled += 1
            if backfilled:
                _save(data)
                logger.info(f"Gantt sync: backfilled object_number/integration_name for {backfilled} existing integration items")
    except Exception as exc:
        logger.warning(f"Gantt sync: object_number/integration_name backfill failed — {exc}")

    # ── Step 1d: backfill entry_id/store_id for existing support items ────────
    # Same problem as Step 1c above, for Support Emails instead of Integration
    # Failures: items synced before entry_id/store_id were tracked (or from a
    # sync where the lookup briefly failed) stay stuck with entry_id="" and
    # never become clickable "open in Outlook" links.
    #
    # Deliberately NOT sourced from `candidates` here — those are filtered to
    # rows currently Categories="Action Required" within the +/-14 day window,
    # but a tracked item's underlying email keeps getting re-captured under
    # whatever category Outlook has it in now (e.g. "Completed"/"Information"
    # once someone actions it), so it silently drops out of `candidates`
    # forever while still very much needing its entry_id filled in. entry_id
    # is a property of the captured message, not of its current category, so
    # look it up against the full raw history regardless of category/date.
    try:
        from operations_center.module.ops_center_data_loader import load_support_mails
        entry_by_ref = {}
        for row in load_support_mails():
            entry_id = str(row.get('entry_id', '')).strip()
            if not entry_id:
                continue
            ref = str(row.get('Subject', '')).strip()[:80]
            if not ref:
                continue
            entry_by_ref[ref] = (entry_id, str(row.get('store_id', '')).strip(), str(row.get('email', '')).strip())

        if entry_by_ref:
            data     = _load()
            existing = data.get('items', [])
            backfilled = 0
            changed = False
            for item in existing:
                if item.get('category') != 'support':
                    continue
                new_entry_id, new_store_id, new_email = entry_by_ref.get(item.get('ref', ''), ('', '', ''))
                if new_entry_id and new_entry_id != item.get('entry_id'):
                    item['entry_id'] = new_entry_id
                    item['store_id'] = new_store_id
                    backfilled += 1
                    changed = True
                if new_email and new_email != item.get('email'):
                    item['email'] = new_email
                    changed = True
            if changed:
                _save(data)
                logger.info(f"Gantt sync: backfilled entry_id for {backfilled} existing support items")
    except Exception as exc:
        logger.warning(f"Gantt sync: entry_id backfill failed — {exc}")

    # ── Step 1b: reconcile stale items no longer valid under current filters ──
    removed = 0
    stale_resolved = 0
    try:
        data     = _load()
        existing = data.get('items', [])
        kept     = []

        for item in existing:
            cat = item.get('category', '')
            if (cat in _RECONCILED_CATEGORIES
                    and item.get('source') in _AUTO_SYNC_SOURCES):
                key = (cat, item.get('ref', ''))
                if key not in fresh_keys:
                    if item.get('daily_progress'):
                        # Has manual work-note history — keep, mark resolved.
                        if item.get('status') != 'resolved':
                            item['status']   = 'resolved'
                            item['end_date'] = item.get('end_date') or today
                            item['updated_at'] = now
                        stale_resolved += 1
                        kept.append(item)
                    else:
                        # Pure sync artifact that no longer qualifies — drop it.
                        removed += 1
                        continue
                else:
                    kept.append(item)
            else:
                kept.append(item)

        data['items'] = kept
        _save(data)
        logger.info(f"Gantt sync step 1b: {removed} stale items removed, "
                    f"{stale_resolved} stale items resolved (history kept)")
    except Exception as exc:
        logger.error(f"Sync reconcile failed: {exc}", exc_info=True)
        return jsonify({'error': str(exc)}), 500

    # ── Step 2: add new active items not yet in gantt ─────────────────────────
    added = 0
    data     = _load()
    existing = data.get('items', [])

    existing_keys = {
        (i.get('category', ''), i.get('ref', ''))
        for i in existing
    }

    for candidate in candidates:
        key = (candidate.get('category', ''), candidate.get('ref', ''))
        if key not in existing_keys:
            candidate['created_at'] = now
            existing.append(candidate)
            existing_keys.add(key)
            added += 1

    data['items'] = existing
    _save(data)
    logger.info(f"Gantt sync complete: {added} new, {updated} updated, "
                f"{removed} stale removed, {stale_resolved} stale resolved, {len(existing)} total")
    return jsonify({
        'ok': True, 'added': added, 'updated': updated,
        'stale_removed': removed, 'stale_resolved': stale_resolved,
        'total': len(existing),
    })


# ── Excel export ──────────────────────────────────────────────────────────────

_CAT_LABELS = {
    'incident':      'Incidents / SNOW',
    'vendor_ticket': 'Vendor Tickets',
    'azure':         'Azure Bugs & Stories',
    'integration':   'Integration Failures',
    'support':       'Support Emails',
}
_CAT_ORDER = ['incident', 'vendor_ticket', 'azure', 'integration', 'support']

_CAT_HEADER_HEX = {
    'incident': 'C0392B', 'vendor_ticket': '0D7377', 'azure': '1565C0',
    'integration': 'D68910', 'support': '1E8449',
}
_CAT_BAR_HEX = {
    'incident': 'FFCDD2', 'vendor_ticket': 'CCF2F4', 'azure': 'BBDEFB',
    'integration': 'FFF9C4', 'support': 'C8E6C9',
}
_STATUS_CELL_HEX = {
    'open': 'EF9A9A', 'in_progress': '90CAF9',
    'resolved': 'A5D6A7', 'blocked': 'FFE082',
}
_STATUS_BAR_HEX = {
    'open': 'E53935', 'in_progress': '1976D2',
    'resolved': '2E7D32', 'blocked': 'F9A825',
}
#  Display labels only — the stored status value stays 'blocked' so existing
#  data/sync/filter logic keyed on it doesn't need a migration.
_STATUS_LABELS = {
    'open': 'Open', 'in_progress': 'In Progress',
    'resolved': 'Resolved', 'blocked': 'On Hold',
}


def _status_label(status):
    return _STATUS_LABELS.get(status, (status or '').replace('_', ' ').title())


def _display_title(item):
    """Item/Title column value for reports. Integration-failure items carry
    the Windchill part number separately in `object_number` (the Ref # column
    holds the integration name instead, e.g. POTS/KOLA/RAPID — see
    gantt_service.py) — prefix it here so the part number is still visible
    without needing a dedicated column."""
    obj_num = item.get('object_number')
    title = item.get('title', '')
    return f'{obj_num} — {title}' if obj_num else title


def _display_ref(item):
    """Ref # column value. Integration items prefer `integration_name`
    (the human-readable target system, e.g. RAPID/KOLA/SPIS) over `ref` —
    for WM-transaction-sourced items, `ref` is a unique transaction id
    (TX-...) kept only for sync/dedup matching, not meant for display. See
    gantt_service.py `_load_integration_items`."""
    return item.get('integration_name') or item.get('ref', '')


@gantt_bp.route('/api/gantt/export')
@gantt_bp.route('/api/gantt/export/working')
def export_excel():
    """Export working (non-resolved) items as a Gantt chart Excel workbook."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
        from openpyxl.utils import get_column_letter
    except ImportError:
        return jsonify({'error': 'openpyxl not installed'}), 500

    data  = _load()
    # Working report: only active (non-resolved) items
    items = [i for i in data.get('items', []) if i.get('status') != 'resolved']
    today = date.today()

    # ── Build date range ─────────────────────────────────────────────
    all_dates = [today.isoformat()]
    for item in items:
        for key in ('start_date', 'end_date'):
            if item.get(key):
                all_dates.append(item[key])
        all_dates.extend(item.get('daily_progress', {}).keys())

    parsed      = sorted(set(d for d in all_dates if d))
    range_start = datetime.strptime(parsed[0],  '%Y-%m-%d').date() - timedelta(days=2)
    range_end   = max(today + timedelta(days=7),
                      datetime.strptime(parsed[-1], '%Y-%m-%d').date() + timedelta(days=3))

    date_range = []
    cur = range_start
    while cur <= range_end:
        date_range.append(cur)
        cur += timedelta(days=1)

    # ── Workbook setup ───────────────────────────────────────────────
    wb = Workbook()
    ws = wb.active
    ws.title = 'Gantt Chart'

    thin   = Side(style='thin', color='CCCCCC')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    def fill(hex_color):
        return PatternFill(fill_type='solid', fgColor=hex_color)

    def font(bold=False, color='000000', size=10):
        return Font(bold=bold, color=color, size=size, name='Segoe UI')

    def center():
        return Alignment(horizontal='center', vertical='center', wrap_text=True)

    def left():
        return Alignment(horizontal='left', vertical='center', wrap_text=True)

    FIXED = 5      # Item, Ref, Status, Priority, Start Date
    DATE_COL = FIXED + 1

    # ── Row 1: Title banner ──────────────────────────────────────────
    ws.row_dimensions[1].height = 30
    c = ws.cell(row=1, column=1,
                value=f'Operations Gantt Chart — {today.strftime("%B %Y")}')
    c.font  = Font(bold=True, size=14, color='FFFFFF', name='Segoe UI')
    c.fill  = fill('1E2A3A')
    c.alignment = left()
    ws.merge_cells(start_row=1, start_column=1,
                   end_row=1, end_column=FIXED + len(date_range))

    # ── Row 2: Column headers ────────────────────────────────────────
    ws.row_dimensions[2].height = 22
    for ci, h in enumerate(['Item / Title', 'Ref #', 'Status', 'Priority', 'Start Date'],
                            start=1):
        c = ws.cell(row=2, column=ci, value=h)
        c.font = font(bold=True, color='FFFFFF')
        c.fill = fill('2C3E50')
        c.alignment = center()
        c.border = border

    for i, d in enumerate(date_range):
        col    = DATE_COL + i
        is_today   = (d == today)
        is_weekend = d.weekday() >= 5
        c = ws.cell(row=2, column=col,
                    value=f"{d.strftime('%d')}\n{d.strftime('%a')}")
        c.font  = font(bold=True, color='FFFFFF' if not is_weekend else 'AAAAAA', size=8)
        c.fill  = fill('FFB300' if is_today else ('444444' if is_weekend else '2C3E50'))
        c.alignment = center()
        c.border = border
        ws.column_dimensions[get_column_letter(col)].width = 5.5

    # Fixed column widths
    ws.column_dimensions['A'].width = 40
    ws.column_dimensions['B'].width = 14
    ws.column_dimensions['C'].width = 13
    ws.column_dimensions['D'].width = 10
    ws.column_dimensions['E'].width = 12

    # Freeze: row 3, column DATE_COL
    ws.freeze_panes = ws.cell(row=3, column=DATE_COL)

    current_row = 3

    for cat in _CAT_ORDER:
        cat_items = [it for it in items if it.get('category') == cat]
        if not cat_items:
            continue

        # Category header row
        ws.row_dimensions[current_row].height = 18
        label = f'  {_CAT_LABELS.get(cat, cat.title())} ({len(cat_items)})'
        c = ws.cell(row=current_row, column=1, value=label)
        c.font = font(bold=True, color='FFFFFF', size=10)
        c.fill = fill(_CAT_HEADER_HEX.get(cat, '444444'))
        c.alignment = left()
        ws.merge_cells(start_row=current_row, start_column=1,
                       end_row=current_row, end_column=FIXED + len(date_range))
        current_row += 1

        for item in cat_items:
            ws.row_dimensions[current_row].height = 20
            item_start = item.get('start_date', '')
            item_end   = item.get('end_date') or today.isoformat()
            dp         = item.get('daily_progress', {})
            status     = item.get('status', 'open')
            row_fill   = fill(_CAT_BAR_HEX.get(cat, 'F5F5F5'))

            vals = [_display_title(item), _display_ref(item),
                    _status_label(status),
                    item.get('priority', ''), item_start]
            for ci, v in enumerate(vals, start=1):
                c = ws.cell(row=current_row, column=ci, value=v)
                c.fill      = row_fill
                c.alignment = left() if ci == 1 else center()
                c.font      = font(size=9)
                c.border    = border

            # Hyperlink on Ref # column (col 2) when ref_url is available
            ref_url = item.get('ref_url', '')
            if ref_url:
                ref_cell = ws.cell(row=current_row, column=2)
                ref_cell.hyperlink = ref_url
                ref_cell.font = Font(size=9, color='1565C0', underline='single', name='Segoe UI')

            # Status cell coloring
            ws.cell(row=current_row, column=3).fill = fill(
                _STATUS_CELL_HEX.get(status, 'EEEEEE'))

            # Gantt bar cells
            for i, d in enumerate(date_range):
                col   = DATE_COL + i
                d_str = d.isoformat()
                c     = ws.cell(row=current_row, column=col)

                in_range   = bool(item_start and d_str >= item_start and d_str <= item_end)
                has_prog   = d_str in dp
                is_weekend = d.weekday() >= 5
                is_today   = d == today

                if has_prog:
                    prog_status = dp[d_str].get('status', status)
                    c.fill  = fill(_STATUS_BAR_HEX.get(prog_status, '1976D2'))
                    c.value = '●'
                    c.font  = Font(color='FFFFFF', size=8, name='Segoe UI')
                    c.alignment = center()
                elif in_range and is_today:
                    c.fill  = fill('FFB300')
                    c.value = '▶'
                    c.font  = Font(color='FFFFFF', size=8)
                    c.alignment = center()
                elif in_range:
                    c.fill = fill(_CAT_BAR_HEX.get(cat, 'E0E0E0'))
                elif is_weekend:
                    c.fill = fill('F0F0F0')
                else:
                    c.fill = fill('FAFAFA')

                if is_today and not has_prog and not in_range:
                    c.fill = fill('FFF8E1')

                c.border = border

            current_row += 1

        current_row += 1  # spacer after category

    # ── Sheet 2: Daily Comments ──────────────────────────────────────
    ws2 = wb.create_sheet('Daily Comments')
    headers2 = ['Date', 'Category', 'Item', 'Ref', 'Status', 'Comment', 'Updated At']
    ws2.append(headers2)
    ws2.row_dimensions[1].height = 20
    for ci in range(1, len(headers2) + 1):
        c = ws2.cell(row=1, column=ci)
        c.font = font(bold=True, color='FFFFFF')
        c.fill = fill('2C3E50')
    ws2.column_dimensions['A'].width = 12
    ws2.column_dimensions['B'].width = 18
    ws2.column_dimensions['C'].width = 40
    ws2.column_dimensions['D'].width = 14
    ws2.column_dimensions['E'].width = 14
    ws2.column_dimensions['F'].width = 55
    ws2.column_dimensions['G'].width = 22

    rows2 = []
    for item in items:
        for d_str, prog in item.get('daily_progress', {}).items():
            rows2.append((
                d_str,
                _CAT_LABELS.get(item.get('category', ''), item.get('category', '')),
                _display_title(item),
                _display_ref(item),
                _status_label(prog.get('status', '')),
                prog.get('comment', ''),
                prog.get('updated_at', ''),
            ))
    for row in sorted(rows2, reverse=True):
        ws2.append(row)

    # ── Sheet 3: Sync Prep ───────────────────────────────────────────
    ws3 = wb.create_sheet('Sync Prep')
    headers3 = ['Category', 'Item', 'Ref', 'Priority', 'Status', 'Days Active', 'Latest Update']
    ws3.append(headers3)
    ws3.row_dimensions[1].height = 20
    for ci in range(1, len(headers3) + 1):
        c = ws3.cell(row=1, column=ci)
        c.font = font(bold=True, color='FFFFFF')
        c.fill = fill('2C3E50')
    for col, w in zip('ABCDEFG', [18, 42, 14, 10, 14, 12, 55]):
        ws3.column_dimensions[col].width = w

    sync_items = [it for it in items if it.get('status') in ('open', 'in_progress', 'blocked')]
    for item in sync_items:
        start       = item.get('start_date', '')
        days_active = 0
        if start:
            try:
                days_active = (today - datetime.strptime(start, '%Y-%m-%d').date()).days
            except Exception:
                pass
        dp             = item.get('daily_progress', {})
        latest_comment = ''
        if dp:
            latest_key     = max(dp.keys())
            latest_comment = f"{latest_key}: {dp[latest_key].get('comment', '')}"
        ws3.append([
            _CAT_LABELS.get(item.get('category', ''), item.get('category', '')),
            _display_title(item),
            _display_ref(item),
            item.get('priority', ''),
            _status_label(item.get('status', '')),
            days_active,
            latest_comment,
        ])

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(
        buf,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=report_filename('gantt_working_report', 'xlsx'),
    )


# ── Closed items report ───────────────────────────────────────────────────────

@gantt_bp.route('/api/gantt/export/closed')
def export_closed_excel():
    """Export resolved/closed items with their full daily work notes."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
    except ImportError:
        return jsonify({'error': 'openpyxl not installed'}), 500

    data         = _load()
    closed_items = [i for i in data.get('items', []) if i.get('status') == 'resolved']
    today        = date.today()

    wb  = Workbook()
    ws  = wb.active
    ws.title = 'Closed Items'

    thin   = Side(style='thin', color='CCCCCC')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    def fill(hex_color):
        return PatternFill(fill_type='solid', fgColor=hex_color)

    def font(bold=False, color='000000', size=10):
        return Font(bold=bold, color=color, size=size, name='Segoe UI')

    def left():
        return Alignment(horizontal='left', vertical='center', wrap_text=True)

    def center():
        return Alignment(horizontal='center', vertical='center', wrap_text=True)

    # ── Sheet 1: Closed Items Summary ────────────────────────────────────────
    title_cell = ws.cell(row=1, column=1,
                         value=f'Closed / Resolved Items — Generated {today.strftime("%d %b %Y")}')
    title_cell.font = Font(bold=True, size=13, color='FFFFFF', name='Segoe UI')
    title_cell.fill = fill('1E2A3A')
    title_cell.alignment = left()
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=9)
    ws.row_dimensions[1].height = 28

    headers = ['Category', 'Item / Title', 'Ref #', 'Priority',
               'Source Status', 'Owner', 'Start Date', 'End Date', 'Days Active']
    ws.row_dimensions[2].height = 20
    for ci, h in enumerate(headers, start=1):
        c = ws.cell(row=2, column=ci, value=h)
        c.font      = font(bold=True, color='FFFFFF')
        c.fill      = fill('2C3E50')
        c.alignment = center()
        c.border    = border

    col_widths = [18, 45, 14, 10, 18, 22, 12, 12, 12]
    for idx, w in enumerate(col_widths, start=1):
        from openpyxl.utils import get_column_letter
        ws.column_dimensions[get_column_letter(idx)].width = w

    _cat_fill = {
        'incident': 'FFCDD2', 'vendor_ticket': 'CCF2F4', 'azure': 'BBDEFB',
        'integration': 'FFF9C4', 'support': 'C8E6C9',
    }

    row_idx = 3
    for item in sorted(closed_items, key=lambda x: x.get('category', '')):
        start       = item.get('start_date', '')
        end         = item.get('end_date', today.isoformat())
        days_active = 0
        if start and end:
            try:
                days_active = (datetime.strptime(end,   '%Y-%m-%d').date() -
                               datetime.strptime(start, '%Y-%m-%d').date()).days
            except Exception:
                pass

        cat     = item.get('category', '')
        row_fill = fill(_cat_fill.get(cat, 'F5F5F5'))
        vals = [
            _CAT_LABELS.get(cat, cat.title()),
            _display_title(item),
            _display_ref(item),
            item.get('priority', ''),
            item.get('source_status', 'Resolved'),
            item.get('owner', ''),
            start,
            end,
            days_active,
        ]
        ws.row_dimensions[row_idx].height = 18
        for ci, v in enumerate(vals, start=1):
            c = ws.cell(row=row_idx, column=ci, value=v)
            c.fill      = row_fill
            c.alignment = left() if ci == 2 else center()
            c.font      = font(size=9)
            c.border    = border

        # Hyperlink on Ref # column (col 3) when ref_url is available
        ref_url = item.get('ref_url', '')
        if ref_url:
            ref_cell = ws.cell(row=row_idx, column=3)
            ref_cell.hyperlink = ref_url
            ref_cell.font = Font(size=9, color='1565C0', underline='single', name='Segoe UI')

        row_idx += 1

    # ── Sheet 2: Work Notes Log ──────────────────────────────────────────────
    ws2 = wb.create_sheet('Work Notes Log')
    ws2.row_dimensions[1].height = 20
    h2 = ['Date', 'Category', 'Item / Title', 'Ref #', 'Note Status', 'Progress Note', 'Updated At']
    for ci, h in enumerate(h2, start=1):
        c = ws2.cell(row=1, column=ci, value=h)
        c.font = font(bold=True, color='FFFFFF')
        c.fill = fill('2C3E50')
    for col, w in zip('ABCDEFG', [12, 18, 45, 14, 14, 60, 22]):
        ws2.column_dimensions[col].width = w

    notes_rows = []
    for item in closed_items:
        cat_label = _CAT_LABELS.get(item.get('category', ''), item.get('category', ''))
        for d_str, prog in item.get('daily_progress', {}).items():
            notes_rows.append((
                d_str,
                cat_label,
                _display_title(item),
                _display_ref(item),
                _status_label(prog.get('status', '')),
                prog.get('comment', ''),
                prog.get('updated_at', ''),
            ))
    for row in sorted(notes_rows, reverse=True):
        ws2.append(row)

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    logger.info(f"Closed report exported: {len(closed_items)} items")
    return send_file(
        buf,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=report_filename('gantt_closed_report', 'xlsx'),
    )
