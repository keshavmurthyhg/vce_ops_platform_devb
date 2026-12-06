/* Incident Closure popup — self-contained widget, mirrors checklist.js's
 * pattern (self-mounting modal injected into <body> on first use).
 *     IncidentClosure.open(incidentId, title)
 * Triggered from gantt.js only when a `category: 'incident'` item's status
 * is being set to 'resolved' — everything else (vendor tickets, Azure
 * items, integration failures, support emails) still resolves the normal
 * way, this modal is only for the SNOW-incident closure pipeline. */

const IncidentClosure = (() => {
    let state = { incidentId: null, title: null, busy: false };

    function ensureMounted() {
        if (document.getElementById('icModalOverlay')) return;

        const overlay = document.createElement('div');
        overlay.id = 'icModalOverlay';
        overlay.className = 'ic-modal-overlay hidden';
        overlay.onclick = (e) => { if (e.target === overlay && !state.busy) close(); };
        overlay.innerHTML = `
            <div class="ic-modal-box">
                <div class="ic-modal-header">
                    <div>
                        <div class="ic-modal-title">Close Incident</div>
                        <div class="ic-modal-subtitle" id="icModalSubtitle"></div>
                    </div>
                    <button class="ic-modal-close" onclick="IncidentClosure.close()">&times;</button>
                </div>
                <div class="ic-modal-body">
                    <div id="icLoading" class="ic-loading">Loading linked items…</div>
                    <div id="icContent" class="hidden">
                        <div class="ic-section">
                            <div class="ic-section-label">Will be auto-resolved with this incident</div>
                            <div id="icLinkedList" class="ic-linked-list"></div>
                        </div>
                        <div class="ic-section" id="icChecklistSection">
                            <div class="ic-section-label">Checklist</div>
                            <div id="icChecklistSummary" class="ic-checklist-summary"></div>
                        </div>
                        <div class="ic-section">
                            <div class="ic-section-label">Attach closure deck (optional)</div>
                            <input type="file" id="icPptInput" class="ic-file-input"
                                   accept=".ppt,.pptx" multiple>
                            <div class="ic-hint">.ppt / .pptx only — included in the closure zip as-is.</div>
                        </div>
                    </div>
                    <div id="icError" class="ic-error hidden"></div>
                    <div id="icProgress" class="ic-progress hidden">
                        Generating RCA report, checklist export, and Gantt report… this can take a few seconds.
                    </div>
                </div>
                <div class="ic-modal-footer">
                    <button class="ic-btn" id="icCancelBtn" onclick="IncidentClosure.close()">Cancel</button>
                    <button class="ic-btn ic-btn-primary" id="icCloseBtn"
                            onclick="IncidentClosure._submit()">Close &amp; Generate Report</button>
                </div>
            </div>`;
        document.body.appendChild(overlay);
    }

    async function open(incidentId, title) {
        ensureMounted();
        state.incidentId = incidentId;
        state.title = title;
        state.busy = false;

        document.getElementById('icModalSubtitle').textContent = title || incidentId;
        document.getElementById('icLoading').classList.remove('hidden');
        document.getElementById('icContent').classList.add('hidden');
        document.getElementById('icError').classList.add('hidden');
        document.getElementById('icProgress').classList.add('hidden');
        document.getElementById('icCloseBtn').disabled = false;
        document.getElementById('icCancelBtn').disabled = false;
        document.getElementById('icModalOverlay').classList.remove('hidden');

        try {
            const res = await fetch(`/api/incident-closure/${incidentId}/preview`);
            const data = await res.json();
            if (!res.ok) throw new Error(data.error || 'Failed to load linked items');
            render(data);
        } catch (e) {
            document.getElementById('icLoading').classList.add('hidden');
            const err = document.getElementById('icError');
            err.textContent = 'Could not load closure preview: ' + e.message;
            err.classList.remove('hidden');
        }
    }

    function close() {
        if (state.busy) return;
        const overlay = document.getElementById('icModalOverlay');
        if (overlay) overlay.classList.add('hidden');
    }

    function render(data) {
        document.getElementById('icLoading').classList.add('hidden');
        document.getElementById('icContent').classList.remove('hidden');

        const groups = [
            ['Vendor Tickets', data.vendor_tickets],
            ['Azure Bugs / Stories', data.azure_items],
            ['Support Emails', data.support_emails],
        ];
        const rows = [];
        for (const [label, list] of groups) {
            if (!list || !list.length) continue;
            for (const item of list) {
                rows.push(`<div class="ic-linked-row">
                    <span class="ic-linked-cat">${esc(label)}</span>
                    <span class="ic-linked-ref">${esc(item.ref || '')}</span>
                    <span class="ic-linked-title">${esc(item.title || '')}</span>
                </div>`);
            }
        }
        document.getElementById('icLinkedList').innerHTML = rows.length
            ? rows.join('')
            : '<div class="ic-linked-empty">No linked vendor tickets, Azure items, or support emails found.</div>';

        const cs = data.checklist_summary;
        const checklistEl = document.getElementById('icChecklistSummary');
        if (cs) {
            checklistEl.innerHTML = `${cs.percent_complete}% complete
                (${cs.pass} pass / ${cs.fail} fail / ${cs.na} n-a / ${cs.pending} pending)`;
            if (cs.pending > 0 || cs.fail > 0) {
                checklistEl.innerHTML += `<div class="ic-checklist-warn">⚠ Not fully cleared — you can still close, this is informational only.</div>`;
            }
        } else {
            checklistEl.textContent = 'No checklist started for this incident yet.';
        }
    }

    function esc(str) {
        const div = document.createElement('div');
        div.textContent = str == null ? '' : String(str);
        return div.innerHTML;
    }

    async function _submit() {
        if (state.busy) return;
        state.busy = true;
        document.getElementById('icCloseBtn').disabled = true;
        document.getElementById('icCancelBtn').disabled = true;
        document.getElementById('icError').classList.add('hidden');
        document.getElementById('icProgress').classList.remove('hidden');

        const fd = new FormData();
        const fileInput = document.getElementById('icPptInput');
        for (const file of (fileInput.files || [])) {
            fd.append('ppt_files', file);
        }

        try {
            const res = await fetch(`/api/incident-closure/${state.incidentId}/close`, {
                method: 'POST',
                body: fd,
            });
            if (!res.ok) {
                const errData = await res.json().catch(() => ({}));
                throw new Error(errData.error || `Server returned ${res.status}`);
            }

            const disposition = res.headers.get('Content-Disposition') || '';
            const match = disposition.match(/filename="?([^"]+)"?/);
            const filename = match ? match[1] : `${state.incidentId}_closure.zip`;

            const blob = await res.blob();
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = filename;
            document.body.appendChild(a);
            a.click();
            a.remove();
            URL.revokeObjectURL(url);

            state.busy = false;
            close();
            if (window.Gantt && window.Gantt.loadData) window.Gantt.loadData();
        } catch (e) {
            state.busy = false;
            document.getElementById('icProgress').classList.add('hidden');
            document.getElementById('icCloseBtn').disabled = false;
            document.getElementById('icCancelBtn').disabled = false;
            const err = document.getElementById('icError');
            err.textContent = 'Closure failed: ' + e.message;
            err.classList.remove('hidden');
        }
    }

    return { open, close, _submit };
})();

window.IncidentClosure = IncidentClosure;
