from flask import Blueprint, render_template, jsonify, request

from common.logger import setup_logger
from windchill_debugger.module.version_registry import get_tracked_versions
from windchill_debugger.module.scraper import (
    corpus_status, start_background_refresh, is_refresh_running, MAX_PAGES_PER_VERSION,
)
from windchill_debugger.module.search_index import index_status
from windchill_debugger.module.diagnosis_engine import analyze
from windchill_debugger.module.scheduler import start_scheduler

logger = setup_logger("windchill_debugger")

MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB — generous for a single log rotation file

windchill_debugger_bp = Blueprint(
    'windchill_debugger',
    __name__,
    template_folder='templates',
    static_folder='statics',
    static_url_path='/windchill_debugger/static'
)

start_scheduler()


@windchill_debugger_bp.route('/windchill-debugger')
def index():
    logger.info("Windchill Debugger page loaded")
    return render_template('windchill_debugger.html')


@windchill_debugger_bp.route('/windchill-debugger/versions')
def versions():
    return jsonify({"versions": get_tracked_versions()})


@windchill_debugger_bp.route('/windchill-debugger/corpus-status')
def corpus_status_route():
    return jsonify({
        "versions": corpus_status(),
        "refresh_running": is_refresh_running(),
        "index": index_status(),
    })


@windchill_debugger_bp.route('/windchill-debugger/refresh-corpus', methods=['POST'])
def refresh_corpus():
    max_pages = request.args.get('max_pages', type=int) or MAX_PAGES_PER_VERSION
    started = start_background_refresh(max_pages_per_version=max_pages)
    if started:
        logger.info(f"Corpus refresh triggered manually (max_pages={max_pages})")
        return jsonify({"started": True})
    return jsonify({"started": False, "message": "A refresh is already running."}), 409

@windchill_debugger_bp.route('/windchill-debugger/analyze', methods=['POST'])
def analyze_route():
    issue_text = (request.form.get('issue_text') or '').strip()
    version = (request.form.get('version') or '').strip()
    versions = [version] if version else None

    file_text = ''
    log_file = request.files.get('log_file')
    if log_file and log_file.filename:
        raw = log_file.read()
        if len(raw) > MAX_UPLOAD_BYTES:
            return jsonify({'error': f'File too large (max {MAX_UPLOAD_BYTES // (1024 * 1024)} MB).'}), 400
        file_text = raw.decode('utf-8', errors='replace').strip()

    combined = '\n'.join(t for t in (issue_text, file_text) if t)
    if not combined:
        return jsonify({'error': 'Paste an error message or upload a log file.'}), 400

    logger.info(
        f"Analyze requested (issue_text_len={len(issue_text)}, "
        f"file={'yes, ' + str(len(file_text)) + ' chars' if file_text else 'no'}, version={version or 'all'})"
    )
    try:
        result = analyze(combined, versions=versions)
    except Exception as e:
        logger.error(f"Analyze failed: {e}", exc_info=True)
        return jsonify({'error': 'Analysis failed — check server logs.'}), 500

    return jsonify(result)
