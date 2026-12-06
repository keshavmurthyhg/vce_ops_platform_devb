import os
from datetime import datetime

from flask import Blueprint, render_template, jsonify, request

from common.logger import setup_logger
from leave_tracker.module import leave_tracker_service as svc
from leave_tracker.module.leave_tracker_service import LeaveTrackerError

logger = setup_logger("leave_tracker")

BASE_DIR     = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_DIR = os.path.join(BASE_DIR, 'templates')
STATIC_DIR   = os.path.join(BASE_DIR, 'statics')

leave_tracker_bp = Blueprint(
    'leave_tracker',
    __name__,
    template_folder=TEMPLATE_DIR,
    static_folder=STATIC_DIR,
    static_url_path='/leave_tracker/static',
)


# ── Page ─────────────────────────────────────────────────────────────────────

@leave_tracker_bp.route('/leave-tracker')
def leave_tracker_page():
    current_year = datetime.now().year
    years = sorted({current_year, current_year - 1, current_year - 2, current_year - 3, current_year - 4}, reverse=True)
    logger.info("Leave Tracker page loaded")
    return render_template(
        'leave_tracker.html',
        leave_types=svc.LEAVE_TYPES,
        years=years,
        current_year=current_year,
    )


# ── Team members ─────────────────────────────────────────────────────────────

@leave_tracker_bp.route('/api/leave-tracker/members')
def list_members():
    include_inactive = request.args.get('include_inactive') == '1'
    return jsonify({'members': svc.list_members(include_inactive=include_inactive)})


@leave_tracker_bp.route('/api/leave-tracker/members', methods=['POST'])
def add_member():
    payload = request.json or {}
    try:
        member = svc.add_member(
            payload.get('name', ''),
            support_group=payload.get('support_group', 'L2'),
            start_time=payload.get('start_time', '09:00'),
            end_time=payload.get('end_time', '18:00'),
            start_date=payload.get('start_date'),
        )
    except LeaveTrackerError as exc:
        return jsonify({'error': str(exc)}), 400
    logger.info(f"Team member added: {member['name']} ({member['id']})")
    return jsonify({'member': member})


@leave_tracker_bp.route('/api/leave-tracker/members/<member_id>', methods=['PATCH'])
def update_member(member_id):
    payload = request.json or {}
    member = svc.update_member(member_id, payload)
    if not member:
        return jsonify({'error': 'member not found'}), 404
    logger.info(f"Team member updated: {member_id}")
    return jsonify({'member': member})


@leave_tracker_bp.route('/api/leave-tracker/members/<member_id>', methods=['DELETE'])
def deactivate_member(member_id):
    member = svc.deactivate_member(member_id)
    if not member:
        return jsonify({'error': 'member not found'}), 404
    logger.info(f"Team member deactivated: {member_id}")
    return jsonify({'member': member})


@leave_tracker_bp.route('/api/leave-tracker/members/<member_id>/working-hours', methods=['POST'])
def add_working_hours(member_id):
    payload = request.json or {}
    try:
        member = svc.add_working_hours(
            member_id,
            payload.get('start_date'),
            payload.get('start_time', '09:00'),
            payload.get('end_time', '18:00'),
            payload.get('label', 'Updated'),
        )
    except LeaveTrackerError as exc:
        return jsonify({'error': str(exc)}), 400
    if not member:
        return jsonify({'error': 'member not found'}), 404
    logger.info(f"Working hours added for {member_id}: {payload.get('start_time')}-{payload.get('end_time')} from {payload.get('start_date')}")
    return jsonify({'member': member})


@leave_tracker_bp.route('/api/leave-tracker/members/<member_id>/working-hours/<int:index>', methods=['DELETE'])
def delete_working_hours(member_id, index):
    try:
        member = svc.delete_working_hours(member_id, index)
    except LeaveTrackerError as exc:
        return jsonify({'error': str(exc)}), 400
    if not member:
        return jsonify({'error': 'member or working-hours entry not found'}), 404
    logger.info(f"Working hours entry {index} removed for {member_id}")
    return jsonify({'member': member})


# ── Leave entries ────────────────────────────────────────────────────────────

@leave_tracker_bp.route('/api/leave-tracker/leaves')
def list_leaves():
    year = request.args.get('year')
    member_id = request.args.get('member_id')
    return jsonify({'leaves': svc.list_leaves(year=year, member_id=member_id), 'leave_types': svc.LEAVE_TYPES})


@leave_tracker_bp.route('/api/leave-tracker/leaves', methods=['POST'])
def add_leave():
    payload = request.json or {}
    member_id = payload.get('member_id')
    leave_type = payload.get('type')
    hours = payload.get('hours', 1)
    note = payload.get('note', '')

    try:
        if payload.get('end_date') and payload.get('start_date') and payload['end_date'] != payload['start_date']:
            entries = svc.add_leave_range(
                member_id, payload['start_date'], payload['end_date'], leave_type,
                hours=hours, note=note, skip_weekends=payload.get('skip_weekends', True),
            )
            logger.info(f"Leave range added for {member_id}: {payload['start_date']}..{payload['end_date']} ({leave_type})")
            return jsonify({'leaves': entries})

        date = payload.get('date') or payload.get('start_date')
        entry = svc.add_leave(member_id, date, leave_type, hours=hours, note=note)
    except LeaveTrackerError as exc:
        return jsonify({'error': str(exc)}), 400
    logger.info(f"Leave added for {member_id}: {entry['date']} ({leave_type})")
    return jsonify({'leave': entry})


@leave_tracker_bp.route('/api/leave-tracker/leaves/<leave_id>', methods=['PATCH'])
def update_leave(leave_id):
    payload = request.json or {}
    try:
        entry = svc.update_leave(leave_id, payload)
    except LeaveTrackerError as exc:
        return jsonify({'error': str(exc)}), 400
    if not entry:
        return jsonify({'error': 'leave entry not found'}), 404
    logger.info(f"Leave updated: {leave_id}")
    return jsonify({'leave': entry})


@leave_tracker_bp.route('/api/leave-tracker/leaves/<leave_id>', methods=['DELETE'])
def delete_leave(leave_id):
    if not svc.delete_leave(leave_id):
        return jsonify({'error': 'leave entry not found'}), 404
    logger.info(f"Leave deleted: {leave_id}")
    return jsonify({'success': True})


# ── Holiday calendar (org-wide RH/CH reference) ─────────────────────────────

@leave_tracker_bp.route('/api/leave-tracker/holiday-calendar')
def get_holiday_calendar():
    year = request.args.get('year')
    if not year:
        return jsonify({'error': 'year is required'}), 400
    return jsonify({'year': year, 'calendar': svc.get_holiday_calendar(year)})


@leave_tracker_bp.route('/api/leave-tracker/holiday-calendar', methods=['POST'])
def set_holiday_calendar():
    payload = request.json or {}
    year = payload.get('year')
    location = payload.get('location')
    if not year or not location:
        return jsonify({'error': 'year and location are required'}), 400
    result = svc.set_holiday_calendar(year, location, payload.get('rh', []), payload.get('ch', []))
    logger.info(f"Holiday calendar updated: {year}/{location}")
    return jsonify({'year': str(year), 'location': location, 'calendar': result})


# ── Aggregated views ─────────────────────────────────────────────────────────

@leave_tracker_bp.route('/api/leave-tracker/team-grid')
def team_grid():
    year = request.args.get('year', datetime.now().year)
    return jsonify({'year': int(year), 'rows': svc.team_grid(year)})


@leave_tracker_bp.route('/api/leave-tracker/ledger')
def ledger():
    member_id = request.args.get('member_id')
    year = request.args.get('year', datetime.now().year)
    if not member_id:
        return jsonify({'error': 'member_id is required'}), 400
    return jsonify(svc.individual_ledger(member_id, year))
