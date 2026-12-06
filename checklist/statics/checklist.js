/* Incident Checklist popup — self-contained widget.
 * Include checklist.css + checklist.js on any page, then call:
 *     Checklist.open(incidentId, title, category)
 * It mounts its own modal into <body> on first use, so it can be dropped
 * into the Gantt page later with no other markup changes required. */

const Checklist = (() => {
    let state = { incidentId: null, record: null, summary: null };

    function ensureMounted() {
        if (document.getElementById('clModalOverlay')) return;

        const overlay = document.createElement('div');
        overlay.id = 'clModalOverlay';
        overlay.className = 'cl-modal-overlay hidden';
        overlay.onclick = (e) => { if (e.target === overlay) close(); };
        overlay.innerHTML = `
            <div class="cl-modal-box">
                <div class="cl-modal-header">
                    <div>
                        <div class="cl-modal-title" id="clModalTitle">Incident Checklist</div>
                        <div class="cl-modal-subtitle" id="clModalSubtitle"></div>
                    </div>
                    <div style="display:flex; align-items:flex-start; gap:10px;">
                        <button class="cl-btn" id="clViewInGanttBtn" onclick="Checklist._viewInGantt()">View in Gantt &#8599;</button>
                        <button class="cl-modal-close" onclick="Checklist.close()">&times;</button>
                    </div>
                </div>
                <div class="cl-modal-body">
                    <div class="cl-lock-banner hidden" id="clLockBanner">&#128274; This incident is resolved — the checklist is locked. Only an admin can make further changes.</div>
                    <div class="cl-toolbar">
                        <select class="cl-type-select" id="clTypeSelect" onchange="Checklist._changeType(this.value)"></select>
                        <div class="cl-progress-track"><div class="cl-progress-fill" id="clProgressFill" style="width:0%"></div></div>
                        <div class="cl-progress-label" id="clProgressLabel">0%</div>
                    </div>
                    <div id="clSections"></div>
                    <div class="cl-add-row" id="clAddRow">
                        <input class="cl-add-input" id="clAddInput" placeholder="Add a custom check item..."
                               onkeydown="if(event.key==='Enter') Checklist._addItem()">
                        <button class="cl-btn" id="clAddBtn" onclick="Checklist._addItem()">Add</button>
                    </div>
                </div>
                <div class="cl-modal-footer">
                    <span class="cl-fail-warning hidden" id="clFailWarning">&#9888; One or more checks failed</span>
                    <button class="cl-btn cl-btn-primary" onclick="Checklist.close()">Done</button>
                </div>
            </div>`;
        document.body.appendChild(overlay);
    }

    async function open(incidentId, title, category) {
        ensureMounted();
        state.incidentId = incidentId;

        const params = new URLSearchParams({ title: title || '', category: category || '' });
        const res = await fetch(`/api/checklist/${incidentId}?${params}`);
        const data = await res.json();
        state.record = data.checklist;
        state.summary = data.summary;

        document.getElementById('clModalSubtitle').textContent = title || incidentId;
        render(data);
        document.getElementById('clModalOverlay').classList.remove('hidden');
    }

    /* Shared write helper — surfaces a clean error message on 4xx/5xx
       instead of letting callers blindly assume { checklist, summary }
       came back, and never mutates state.record/summary on failure so a
       rejected write can't corrupt what's rendered. */
    async function _apiCall(url, opts) {
        const res = await fetch(url, opts);
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
            alert(data.error || 'That action was not allowed.');
            return null;
        }
        return data;
    }

    function close() {
        const overlay = document.getElementById('clModalOverlay');
        if (overlay) overlay.classList.add('hidden');
    }

    function render(data) {
        const record = data.checklist;
        const summary = data.summary;
        const resolved = !!record.resolved;
        const isAdmin = !!record.is_admin;
        const wholeLocked = resolved && !isAdmin;

        const typeSelect = document.getElementById('clTypeSelect');
        if (!typeSelect.dataset.loaded) {
            fetch('/api/checklist/types').then(r => r.json()).then(types => {
                typeSelect.innerHTML = types.map(t =>
                    `<option value="${t.key}">${t.label}</option>`).join('');
                typeSelect.value = record.type;
                typeSelect.dataset.loaded = '1';
            });
        } else {
            typeSelect.value = record.type;
        }
        typeSelect.disabled = wholeLocked;

        document.getElementById('clLockBanner').classList.toggle('hidden', !wholeLocked);

        const addInput = document.getElementById('clAddInput');
        const addBtn   = document.getElementById('clAddBtn');
        addInput.disabled = wholeLocked;
        addBtn.disabled = wholeLocked;
        document.getElementById('clAddRow').classList.toggle('cl-add-row-locked', wholeLocked);

        document.getElementById('clProgressFill').style.width = summary.percent_complete + '%';
        document.getElementById('clProgressLabel').textContent =
            `${summary.percent_complete}% (${summary.pass} pass / ${summary.fail} fail / ${summary.na} n-a / ${summary.pending} open)`;

        document.getElementById('clFailWarning').classList.toggle('hidden', summary.fail === 0);

        const sectionsEl = document.getElementById('clSections');
        sectionsEl.innerHTML = record.sections.map(section => `
            <div class="cl-section">
                <div class="cl-section-label">${section.label}</div>
                ${section.items.map(item => renderItem(item, isAdmin)).join('')}
            </div>
        `).join('');
    }

    function renderItem(item, isAdmin) {
        const locked = !!item.locked;
        const committed = item.state !== 'pending' || !!item.comment;
        const stateBtn = (s, icon) => `
            <button class="cl-state-btn ${item.state === s ? 'active' : ''}"
                    data-state="${s}" title="${s}" ${locked ? 'disabled' : ''}
                    onclick="Checklist._setState('${item.id}','${s}')">${icon}</button>`;
        const lockTag = locked
            ? `<span class="cl-item-lock-tag" title="Locked — only an admin can change this">&#128274;</span>`
            : '';
        const resetBtn = (isAdmin && committed)
            ? `<button class="cl-btn cl-reset-btn" title="Admin: reset this item back to pending, clearing its state/comment"
                        onclick="Checklist._resetItem('${item.id}')">&#8635; Reset</button>`
            : '';
        const deleteBtn = item.custom
            ? `<button class="cl-btn cl-delete-btn" title="${locked ? 'Locked — only an admin can delete this' : 'Delete this custom check item'}"
                        ${locked ? 'disabled' : ''}
                        onclick="Checklist._deleteItem('${item.id}')">&#128465;</button>`
            : '';
        return `
            <div class="cl-item state-${item.state} ${locked ? 'cl-item-locked' : ''}">
                <div class="cl-item-text">${escapeHtml(item.text)}${item.custom ? '<span class="cl-item-custom-tag">custom</span>' : ''}${lockTag}</div>
                <input class="cl-item-comment" placeholder="Comment..." value="${escapeAttr(item.comment || '')}" ${locked ? 'disabled' : ''}
                       onblur="Checklist._setComment('${item.id}', this.value)"
                       onkeydown="if(event.key==='Enter'){ this.blur(); }">
                <div class="cl-state-btns">
                    ${stateBtn('pass', '&#10003;')}
                    ${stateBtn('fail', '&#10007;')}
                    ${stateBtn('na', 'N/A')}
                </div>
                ${resetBtn}
                ${deleteBtn}
            </div>`;
    }

    function escapeHtml(str) {
        const div = document.createElement('div');
        div.textContent = str;
        return div.innerHTML;
    }

    function escapeAttr(str) {
        return escapeHtml(str).replace(/"/g, '&quot;');
    }

    async function _setState(itemId, newState) {
        const current = findItem(itemId);
        if (current && current.locked) return;
        const nextState = current && current.state === newState ? 'pending' : newState;
        const data = await _apiCall(`/api/checklist/${state.incidentId}/item/${itemId}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ state: nextState }),
        });
        if (!data) return;
        state.record = data.checklist;
        state.summary = data.summary;
        render(data);
    }

    function findItem(itemId) {
        for (const section of (state.record?.sections || [])) {
            for (const item of section.items) {
                if (item.id === itemId) return item;
            }
        }
        return null;
    }

    async function _changeType(typeKey) {
        const data = await _apiCall(`/api/checklist/${state.incidentId}/type`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ type: typeKey }),
        });
        if (!data) { render({ checklist: state.record, summary: state.summary }); return; }
        state.record = data.checklist;
        state.summary = data.summary;
        render(data);
    }

    async function _setComment(itemId, comment) {
        const current = findItem(itemId);
        if (current && current.locked) { render({ checklist: state.record, summary: state.summary }); return; }
        if (current && (current.comment || '') === comment) return;
        const data = await _apiCall(`/api/checklist/${state.incidentId}/item/${itemId}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ comment }),
        });
        if (!data) { render({ checklist: state.record, summary: state.summary }); return; }
        state.record = data.checklist;
        state.summary = data.summary;
        render(data);
    }

    async function _resetItem(itemId) {
        if (!confirm('Reset this item back to pending and clear its comment? This is meant for correcting another user\'s mistake.')) return;
        const data = await _apiCall(`/api/checklist/${state.incidentId}/item/${itemId}/reset`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
        });
        if (!data) return;
        state.record = data.checklist;
        state.summary = data.summary;
        render(data);
    }

    async function _deleteItem(itemId) {
        if (!confirm('Delete this custom check item? This cannot be undone.')) return;
        const data = await _apiCall(`/api/checklist/${state.incidentId}/item/${itemId}`, {
            method: 'DELETE',
        });
        if (!data) return;
        state.record = data.checklist;
        state.summary = data.summary;
        render(data);
    }

    /* Jump to this incident's row in the Gantt chart. If Gantt is already
       loaded on the page (gantt.js exposes window.GanttFocusItem), scroll to
       it in place; otherwise open the Gantt page in a new tab with a
       ?focus= deep link that gantt.js picks up on load. */
    function _viewInGantt() {
        const id = state.incidentId;
        if (!id) return;
        if (window.GanttFocusItem) {
            close();
            window.GanttFocusItem(id);
        } else {
            window.open(`/gantt?focus=${encodeURIComponent(id)}`, '_blank');
        }
    }

    async function _addItem() {
        const input = document.getElementById('clAddInput');
        const text = input.value.trim();
        if (!text) return;
        const data = await _apiCall(`/api/checklist/${state.incidentId}/item`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ text }),
        });
        if (!data) return;
        state.record = data.checklist;
        state.summary = data.summary;
        input.value = '';
        render(data);
    }

    return { open, close, _setState, _setComment, _changeType, _addItem, _resetItem, _deleteItem, _viewInGantt };
})();

window.Checklist = Checklist;
