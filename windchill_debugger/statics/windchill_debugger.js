// windchill_debugger/statics/windchill_debugger.js
// Paste/upload -> POST /windchill-debugger/analyze -> render a doc-grounded,
// locally-computed diagnosis report (no external AI call — see
// diagnosis_engine.py).

(function () {
    const issueText   = document.getElementById('wcdIssueText');
    const logFile     = document.getElementById('wcdLogFile');
    const versionSel  = document.getElementById('wcdVersionFilter');
    const analyzeBtn  = document.getElementById('wcdAnalyzeBtn');
    const statusPanel = document.getElementById('wcdStatusPanel');
    const resultsBox  = document.getElementById('wcdResults');

    if (!analyzeBtn) return; // not on this page

    function setStatus(message, kind) {
        statusPanel.textContent = message || '';
        statusPanel.className = 'wcd-status-panel' + (kind ? ' wcd-status-' + kind : '');
        statusPanel.style.display = message ? '' : 'none';
    }

    function esc(s) {
        const div = document.createElement('div');
        div.textContent = s == null ? '' : String(s);
        return div.innerHTML;
    }

    // Turn "line one\n\nline two\n\nline three" into separate <p> tags —
    // diagnosis_engine.py's excerpts use blank lines between distinct
    // extracted lines/sentences on purpose, so this is where those become
    // real paragraph breaks instead of running together.
    function escParagraphs(s) {
        if (!s) return '';
        return String(s).split(/\n\s*\n/).map(p => `<p>${esc(p.trim())}</p>`).join('');
    }

    function loadVersions() {
        fetch('/windchill-debugger/versions')
            .then(r => r.json())
            .then(data => {
                (data.versions || []).forEach(v => {
                    const opt = document.createElement('option');
                    opt.value = v.version;
                    opt.textContent = v.label || v.version;
                    versionSel.appendChild(opt);
                });
            })
            .catch(() => { /* version filter stays "All versions" only */ });
    }

    function renderReferenceDocs(docs) {
        if (!docs || !docs.length) {
            return '<p class="wcd-no-sources">No matching documentation found in the indexed corpus for this error.</p>';
        }
        const items = docs.map(d => {
            const links = d.versions.map(v =>
                `<a href="${esc(v.url)}" target="_blank" rel="noopener">${esc(v.version)}${v.edition ? ' (' + esc(v.edition) + ')' : ''}</a>`
            ).join(', ');
            return `<li>
                <span class="wcd-ref-title">${esc(d.title)}</span>
                <span class="wcd-source-meta">${esc(d.breadcrumb)}</span>
                <span class="wcd-ref-versions">${links}</span>
            </li>`;
        }).join('');
        return `<ul class="wcd-sources">${items}</ul>`;
    }

    function renderTechnicalContext(context) {
        if (!context || !context.length) return '';
        return context.map(c => `
            <div class="wcd-context-item">
                <h5><a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.title)}</a>
                    <span class="wcd-source-meta">${esc(c.version)}${c.edition ? ' (' + esc(c.edition) + ')' : ''}</span></h5>
                <p class="wcd-context-breadcrumb">${esc(c.breadcrumb)}</p>
                <div class="wcd-context-excerpt">${escParagraphs(c.excerpt)}</div>
            </div>`).join('');
    }

    function renderResults(result) {
        if (result.confidence === 'none') {
            resultsBox.innerHTML = `<div class="wcd-result-card wcd-confidence-none">
                <p>${esc(result.executive_summary || 'No error text was found to analyze.')}</p>
            </div>`;
            return;
        }

        const confidence = result.confidence || 'low';
        const signals = result.signals || {};
        const excClasses = (signals.exception_classes || []).map(esc).join(', ');
        const actions = (result.recommended_next_actions || []).map(s => `<li>${esc(s)}</li>`).join('');

        resultsBox.innerHTML = `
            <div class="wcd-result-card wcd-confidence-${esc(confidence)}">
                <div class="wcd-result-header">
                    <span class="wcd-confidence-badge">${esc(confidence)} confidence</span>
                    ${result.is_structured_log ? '<span class="wcd-tag">parsed as Windchill log</span>' : '<span class="wcd-tag">free-form text</span>'}
                </div>

                <h4 class="wcd-section-label">Summary</h4>
                <p class="wcd-explanation">${esc(result.executive_summary)}</p>
                <p class="wcd-likely-cause">${esc(result.likely_cause)}</p>
                ${excClasses ? `<p class="wcd-signals"><strong>Detected exception type(s):</strong> ${excClasses}${signals.package_hint ? ' — ' + esc(signals.package_hint) : ''}</p>` : ''}
                ${signals.additional_errors ? `<p class="wcd-signals">+${signals.additional_errors} additional error/fatal entr${signals.additional_errors === 1 ? 'y' : 'ies'} found in the upload (only the first was analyzed).</p>` : ''}

                ${result.ptc_technical_context && result.ptc_technical_context.length ? `
                <h4 class="wcd-section-label">PTC Technical Context</h4>
                <div class="wcd-context-list">${renderTechnicalContext(result.ptc_technical_context)}</div>` : ''}

                ${actions ? `<h4 class="wcd-section-label">Recommended Next Actions</h4><ol class="wcd-steps">${actions}</ol>` : ''}

                <h4 class="wcd-section-label">Reference Documents</h4>
                ${renderReferenceDocs(result.reference_documents)}

                <div class="wcd-investigation-note">${esc(result.investigation_note)}</div>
            </div>`;
    }

    function analyze() {
        const text = issueText.value.trim();
        const file = logFile.files[0];
        if (!text && !file) {
            setStatus('Paste an error message or choose a log file first.', 'warn');
            return;
        }

        const formData = new FormData();
        formData.append('issue_text', text);
        if (file) formData.append('log_file', file);
        if (versionSel.value) formData.append('version', versionSel.value);

        analyzeBtn.disabled = true;
        analyzeBtn.textContent = 'Analyzing…';
        setStatus('Analyzing…', 'info');
        resultsBox.innerHTML = '';

        fetch('/windchill-debugger/analyze', { method: 'POST', body: formData })
            .then(async r => {
                const data = await r.json();
                if (!r.ok) throw new Error(data.error || 'Analysis failed.');
                return data;
            })
            .then(result => {
                setStatus('', null);
                renderResults(result);
            })
            .catch(err => {
                setStatus(err.message || 'Analysis failed.', 'error');
            })
            .finally(() => {
                analyzeBtn.disabled = false;
                analyzeBtn.textContent = 'Analyze';
            });
    }

    analyzeBtn.addEventListener('click', analyze);
    loadVersions();
})();
