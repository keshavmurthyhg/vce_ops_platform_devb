"""
closure_routes.py
==================
API for closing a SNOW incident from the Gantt chart: auto-resolves its
linked vendor tickets / Azure bugs & stories / support emails, generates an
RCA doc + checklist export + incident-scoped Gantt report, optionally bundles
user-attached PPT(s), zips everything, and hands the zip back for the
browser to auto-download. See incident_closure/module/ for the actual
generation logic — this file is just the HTTP layer + the resolve/save step.
"""

import os
from datetime import datetime, date

from flask import Blueprint, jsonify, request, send_file
from io import BytesIO

from common.logger import setup_logger
from gantt.gantt_routes import _load, _save
from checklist.module import checklist_service as checklist_svc
from incident_closure.module import linkage_service, zip_builder

logger = setup_logger("incident_closure")

BASE_DIR   = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, 'statics')

incident_closure_bp = Blueprint(
    'incident_closure',
    __name__,
    static_folder=STATIC_DIR,
    static_url_path='/incident-closure/static',
)

MAX_PPT_BYTES = 40 * 1024 * 1024  # 40MB per file, generous for a deck with images
_ALLOWED_PPT_EXT = ('.ppt', '.pptx')


def _find_item(items, incident_id):
    return next((i for i in items if i.get('id') == incident_id), None)


@incident_closure_bp.route('/api/incident-closure/<incident_id>/preview')
def preview(incident_id):
    """Linked-items + checklist summary for the closure modal, computed
    without touching any data — safe to call repeatedly while the modal is
    open (e.g. if the user reopens it)."""
    data = _load()
    items = data.get('items', [])
    incident = _find_item(items, incident_id)
    if not incident:
        logger.warning(f"Closure preview: {incident_id} not found")
        return jsonify({'error': 'incident not found'}), 404
    if incident.get('category') != 'incident':
        logger.warning(f"Closure preview: {incident_id} rejected — category is "
                        f"'{incident.get('category')}', not 'incident'")
        return jsonify({'error': 'not an incident item'}), 400

    linked = linkage_service.find_linked_items(incident.get('ref', ''), items)

    checklist_summary = None
    record = checklist_svc.get_checklist(incident_id)
    if record:
        checklist_summary = checklist_svc.summary(record)

    def _brief(i):
        return {'id': i.get('id'), 'title': i.get('title', ''),
                'ref': i.get('integration_name') or i.get('ref', ''),
                'status': i.get('status', '')}

    return jsonify({
        'incident': _brief(incident),
        'vendor_tickets': [_brief(i) for i in linked['vendor_tickets']],
        'azure_items':    [_brief(i) for i in linked['azure_items']],
        'support_emails': [_brief(i) for i in linked['support_emails']],
        'checklist_summary': checklist_summary,
    })


@incident_closure_bp.route('/api/incident-closure/<incident_id>/close', methods=['POST'])
def close(incident_id):
    data = _load()
    items = data.get('items', [])
    incident = _find_item(items, incident_id)
    if not incident:
        logger.warning(f"Incident closure: {incident_id} not found")
        return jsonify({'error': 'incident not found'}), 404
    if incident.get('category') != 'incident':
        logger.warning(f"Incident closure: {incident_id} rejected — category is "
                        f"'{incident.get('category')}', not 'incident'")
        return jsonify({'error': 'Only SNOW incident items can be closed this way'}), 400

    ppt_files = []
    for f in request.files.getlist('ppt_files'):
        if not f or not f.filename:
            continue
        ext = os.path.splitext(f.filename)[1].lower()
        if ext not in _ALLOWED_PPT_EXT:
            logger.warning(f"Incident closure: {incident_id} rejected attachment "
                            f"\"{f.filename}\" — not a .ppt/.pptx file")
            return jsonify({'error': f'"{f.filename}" is not a .ppt/.pptx file'}), 400
        content = f.read()
        if len(content) > MAX_PPT_BYTES:
            logger.warning(f"Incident closure: {incident_id} rejected attachment "
                            f"\"{f.filename}\" — {len(content)//1024}KB exceeds the 40MB limit")
            return jsonify({'error': f'"{f.filename}" exceeds the 40MB attachment limit'}), 400
        ppt_files.append((f.filename, content))

    try:
        zip_bytes, zip_filename, linked = zip_builder.build_closure_zip(incident, items, ppt_files)
    except Exception as exc:
        logger.error(f"Incident closure failed for {incident_id}: {exc}", exc_info=True)
        return jsonify({'error': f'Report generation failed: {exc}'}), 500

    # Generation succeeded — now apply the actual status changes. Local
    # status flip only for linked items (no write-back to Azure DevOps /
    # PTC / SNOW), per the earlier "auto-resolve scope" decision.
    now = datetime.now().isoformat()
    today = date.today().isoformat()
    resolved_count = 0
    for it in [incident] + linked['vendor_tickets'] + linked['azure_items'] + linked['support_emails']:
        if it.get('status') != 'resolved':
            it['status'] = 'resolved'
            it['end_date'] = it.get('end_date') or today
            it['updated_at'] = now
            resolved_count += 1
    data['items'] = items
    _save(data)
    logger.info(f"Incident closure: {incident_id} closed, {resolved_count} item(s) marked resolved, "
                f"zip={zip_filename} ({len(zip_bytes)//1024}KB, {len(ppt_files)} attachment(s))")

    return send_file(
        BytesIO(zip_bytes),
        mimetype='application/zip',
        as_attachment=True,
        download_name=zip_filename,
    )
