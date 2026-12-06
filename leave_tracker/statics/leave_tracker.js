/* Leave Tracker — team leave/holiday tracker.
 * Self-contained widget in the same style as checklist.js: an IIFE exposing
 * `LeaveTracker.*` on window, modals mounted into <body> on first use. */

const LeaveTracker = (() => {
    const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    const LOCATIONS = ['Bang', 'Pune'];
    const TYPE_ABBR = { planned: '', sick: 'Sick', comp_off: 'Comp', rh: 'RH', ch: 'CH', away: 'Away' };
    const ROLE_OPTIONS = ['L1', 'L2', 'L3'];

    let state = {
        tab: 'team',
        year: null,
        location: 'Bang',
        members: [],
        typesByKey: {},
    };

    function typesByKey() {
        if (!Object.keys(state.typesByKey).length) {
            (window.LEAVE_TYPES || []).forEach(t => { state.typesByKey[t.key] = t; });
        }
        return state.typesByKey;
    }

    async function _apiCall(url, opts) {
        const res = await fetch(url, opts);
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
            alert(data.error || 'That action was not allowed.');
            return null;
        }
        return data;
    }

    function escapeHtml(str) {
        const div = document.createElement('div');
        div.textContent = str == null ? '' : String(str);
        return div.innerHTML;
    }

    function escapeAttr(str) {
        return escapeHtml(str).replace(/"/g, '&quot;');
    }

    // ── Init ─────────────────────────────────────────────────────────────

    function init() {
        state.year = document.getElementById('ltYearSelect').value;
        renderLegend();
        loadMembers().then(() => {
            loadTeamGrid();
        });
        buildLocationTabs();
    }

    function renderLegend() {
        const el = document.getElementById('ltLegend');
        el.innerHTML = (window.LEAVE_TYPES || []).map(t => `
            <span class="lt-legend-chip">
                <span class="lt-legend-dot" style="background:${t.color}"></span>${t.label}
            </span>`).join('');
    }

    function switchTab(tab) {
        state.tab = tab;
        document.querySelectorAll('.lt-tab').forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
        document.getElementById('ltPanelTeam').classList.toggle('hidden', tab !== 'team');
        document.getElementById('ltPanelLedger').classList.toggle('hidden', tab !== 'ledger');
        document.getElementById('ltPanelHolidays').classList.toggle('hidden', tab !== 'holidays');

        if (tab === 'team') loadTeamGrid();
        if (tab === 'ledger') loadLedger();
        if (tab === 'holidays') loadHolidayCalendar();
    }

    function onYearChange(year) {
        state.year = year;
        if (state.tab === 'team') loadTeamGrid();
        if (state.tab === 'ledger') loadLedger();
        if (state.tab === 'holidays') loadHolidayCalendar();
    }

    // ── Members ──────────────────────────────────────────────────────────

    async function loadMembers() {
        const data = await _apiCall('/api/leave-tracker/members?include_inactive=1', {});
        if (!data) return;
        state.members = data.members;

        // The ledger lets you look up anyone's history, including former team
        // members who no longer appear in the (active-only) Team Tracker grid.
        // state.members is already sorted by group then name (server-side).
        const ledgerSelect = document.getElementById('ltLedgerMemberSelect');
        ledgerSelect.innerHTML = state.members.map(m =>
            `<option value="${m.id}">${escapeHtml(m.name)}${m.active ? '' : ' (inactive)'}</option>`).join('');
    }

    // ── Team Tracker ─────────────────────────────────────────────────────

    async function loadTeamGrid() {
        const data = await _apiCall(`/api/leave-tracker/team-grid?year=${state.year}`, {});
        if (!data) return;
        const tbody = document.getElementById('ltTeamTbody');
        tbody.innerHTML = data.rows.map(row => `
            <tr class="${row.active ? '' : 'lt-row-inactive'}">
                <td class="lt-col-name">${escapeHtml(row.name)}<div class="lt-row-sub">${escapeHtml(row.support_group || '')}${row.active ? '' : ' — inactive'}</div></td>
                ${MONTHS.map((_, i) => `<td>${renderMonthCell(row.months[String(i + 1)])}</td>`).join('')}
                <td class="lt-col-total">${row.total_days}</td>
            </tr>
        `).join('') || `<tr><td colspan="14" class="lt-empty">No team members with data for this year yet — use "Manage Team" to add one.</td></tr>`;
    }

    function renderMonthCell(entries) {
        if (!entries || !entries.length) return '';
        return entries.map(e => {
            const day = parseInt(e.date.slice(8, 10), 10);
            const abbr = TYPE_ABBR[e.type];
            const half = e.hours === 0.5 ? ' (0.5)' : '';
            const tag = abbr ? ` <span class="lt-chip-tag">${abbr}</span>` : '';
            const type = typesByKey()[e.type];
            const color = type ? type.color : '#888';
            return `<span class="lt-chip" style="border-color:${color};color:${color}" title="${escapeHtml(type ? type.label : e.type)}${e.note ? ' — ' + escapeHtml(e.note) : ''}"
                        onclick="LeaveTracker.openLeaveModal('${e.id}')">${day}${half}${tag}</span>`;
        }).join(' ');
    }

    // ── My Leave Ledger ──────────────────────────────────────────────────

    async function loadLedger() {
        const memberId = document.getElementById('ltLedgerMemberSelect').value;
        if (!memberId) return;
        const data = await _apiCall(`/api/leave-tracker/ledger?member_id=${memberId}&year=${state.year}`, {});
        if (!data) return;
        const tbody = document.getElementById('ltLedgerTbody');
        tbody.innerHTML = MONTHS.map((label, i) => {
            const entries = data.months[String(i + 1)] || [];
            const cell = entries.length ? renderMonthCell(entries) : '<span class="lt-empty-cell">—</span>';
            return `<tr><td class="lt-col-name">${label}</td><td>${cell}</td></tr>`;
        }).join('');
        document.getElementById('ltLedgerTotal').innerHTML = `<strong>${data.total_days}</strong>`;
    }

    // ── Holiday Calendar ─────────────────────────────────────────────────

    function buildLocationTabs() {
        const el = document.getElementById('ltLocationTabs');
        el.innerHTML = LOCATIONS.map(loc => `
            <button class="lt-loc-tab ${loc === state.location ? 'active' : ''}" data-loc="${loc}"
                    onclick="LeaveTracker.switchLocation('${loc}')">${loc}</button>`).join('');
    }

    function switchLocation(loc) {
        state.location = loc;
        document.querySelectorAll('.lt-loc-tab').forEach(b => b.classList.toggle('active', b.dataset.loc === loc));
        loadHolidayCalendar();
    }

    async function loadHolidayCalendar() {
        const data = await _apiCall(`/api/leave-tracker/holiday-calendar?year=${state.year}`, {});
        if (!data) return;
        const locData = (data.calendar || {})[state.location] || { RH: [], CH: [] };

        const byMonth = (dates) => {
            const out = Array.from({ length: 12 }, () => []);
            (dates || []).forEach(d => out[parseInt(d.slice(5, 7), 10) - 1].push(parseInt(d.slice(8, 10), 10)));
            return out;
        };
        const rhByMonth = byMonth(locData.RH);
        const chByMonth = byMonth(locData.CH);

        document.getElementById('ltHolidayTbody').innerHTML = MONTHS.map((label, i) => `
            <tr>
                <td class="lt-col-name">${label}</td>
                <td>${rhByMonth[i].join(', ')}</td>
                <td>${chByMonth[i].join(', ')}</td>
            </tr>`).join('');

        document.getElementById('ltHolidayNote').textContent = locData.note || '';
        document.getElementById('ltHolidayRhInput').value = (locData.RH || []).join(', ');
        document.getElementById('ltHolidayChInput').value = (locData.CH || []).join(', ');
    }

    async function saveHolidayCalendar() {
        const rh = document.getElementById('ltHolidayRhInput').value.split(',').map(s => s.trim()).filter(Boolean);
        const ch = document.getElementById('ltHolidayChInput').value.split(',').map(s => s.trim()).filter(Boolean);
        const data = await _apiCall('/api/leave-tracker/holiday-calendar', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ year: state.year, location: state.location, rh, ch }),
        });
        if (!data) return;
        loadHolidayCalendar();
    }

    // ── Manage Team modal ────────────────────────────────────────────────

    function ensureTeamModal() {
        if (document.getElementById('ltTeamModalOverlay')) return;
        const overlay = document.createElement('div');
        overlay.id = 'ltTeamModalOverlay';
        overlay.className = 'lt-modal-overlay hidden';
        overlay.onclick = (e) => { if (e.target === overlay) closeTeamModal(); };
        overlay.innerHTML = `
            <div class="lt-modal-box">
                <div class="lt-modal-header">
                    <div class="lt-modal-title">Manage Team</div>
                    <button class="lt-modal-close" onclick="LeaveTracker.closeTeamModal()">&times;</button>
                </div>
                <div class="lt-modal-body">
                    <div class="lt-add-member-form">
                        <h4>Add a new team member</h4>
                        <div class="lt-form-row">
                            <input id="ltNewMemberName" placeholder="Full name" class="lt-input">
                            <select id="ltNewMemberGroup" class="lt-input">
                                ${ROLE_OPTIONS.map(r => `<option value="${r}" ${r === 'L2' ? 'selected' : ''}>${r}</option>`).join('')}
                            </select>
                        </div>
                        <div class="lt-form-row">
                            <label>Start time <input id="ltNewMemberStart" type="time" value="09:00" class="lt-input"></label>
                            <label>End time <input id="ltNewMemberEnd" type="time" value="18:00" class="lt-input"></label>
                            <label>Effective from <input id="ltNewMemberDate" type="date" class="lt-input"></label>
                        </div>
                        <button class="lt-btn lt-btn-primary" onclick="LeaveTracker._addMember()">+ Add Member</button>
                    </div>
                    <div id="ltTeamMemberList"></div>
                </div>
                <div class="lt-modal-footer">
                    <button class="lt-btn lt-btn-primary" onclick="LeaveTracker.closeTeamModal()">Done</button>
                </div>
            </div>`;
        document.body.appendChild(overlay);
    }

    function renderTeamMemberList() {
        const el = document.getElementById('ltTeamMemberList');
        el.innerHTML = state.members.map(m => {
            const roleOptions = ROLE_OPTIONS.includes(m.support_group) ? ROLE_OPTIONS : [m.support_group, ...ROLE_OPTIONS];
            return `
            <div class="lt-member-card ${m.active ? '' : 'lt-member-inactive'}">
                <div class="lt-member-header">
                    <span class="lt-member-avatar">${escapeHtml((m.name || '?').slice(0, 1).toUpperCase())}</span>
                    <div class="lt-member-info">
                        <input class="lt-input lt-member-name-input" id="ltNameInput_${m.id}" value="${escapeAttr(m.name)}">
                        <select class="lt-input lt-member-role-select" id="ltRoleInput_${m.id}">
                            ${roleOptions.map(r => `<option value="${escapeAttr(r)}" ${r === m.support_group ? 'selected' : ''}>${escapeHtml(r)}</option>`).join('')}
                        </select>
                        ${m.active ? '' : '<div class="lt-member-group">inactive</div>'}
                    </div>
                    <button class="lt-btn lt-btn-xs" onclick="LeaveTracker._saveMemberInfo('${m.id}')">Save</button>
                    <button class="lt-btn" onclick="LeaveTracker._toggleActive('${m.id}', ${!m.active})">${m.active ? 'Deactivate' : 'Reactivate'}</button>
                </div>
                <div class="lt-working-hours">
                    ${(m.working_hours || []).map((w, i) => `
                        <div class="lt-wh-row">
                            <span>${w.start_time}–${w.end_time} <em>(${escapeHtml(w.label || '')})</em> from ${w.start_date}</span>
                            ${m.working_hours.length > 1 ? `<button class="lt-btn lt-btn-xs" onclick="LeaveTracker._deleteWorkingHours('${m.id}', ${i})">Remove</button>` : ''}
                        </div>`).join('')}
                    <div class="lt-wh-add-row">
                        <input type="time" class="lt-input lt-input-xs" id="ltWhStart_${m.id}" value="09:00">
                        <input type="time" class="lt-input lt-input-xs" id="ltWhEnd_${m.id}" value="18:00">
                        <input type="date" class="lt-input lt-input-xs" id="ltWhDate_${m.id}">
                        <button class="lt-btn lt-btn-xs" onclick="LeaveTracker._addWorkingHours('${m.id}')">+ New timing</button>
                    </div>
                </div>
            </div>`;
        }).join('');
    }

    async function openTeamModal() {
        ensureTeamModal();
        await loadMembers();
        renderTeamMemberList();
        document.getElementById('ltTeamModalOverlay').classList.remove('hidden');
    }

    function closeTeamModal() {
        document.getElementById('ltTeamModalOverlay').classList.add('hidden');
        loadTeamGrid();
    }

    async function _addMember() {
        const name = document.getElementById('ltNewMemberName').value.trim();
        if (!name) { alert('Name is required.'); return; }
        const data = await _apiCall('/api/leave-tracker/members', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                name,
                support_group: document.getElementById('ltNewMemberGroup').value.trim() || 'L2',
                start_time: document.getElementById('ltNewMemberStart').value,
                end_time: document.getElementById('ltNewMemberEnd').value,
                start_date: document.getElementById('ltNewMemberDate').value || null,
            }),
        });
        if (!data) return;
        document.getElementById('ltNewMemberName').value = '';
        await loadMembers();
        renderTeamMemberList();
    }

    async function _toggleActive(memberId, active) {
        const data = await _apiCall(`/api/leave-tracker/members/${memberId}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ active }),
        });
        if (!data) return;
        await loadMembers();
        renderTeamMemberList();
    }

    async function _saveMemberInfo(memberId) {
        const name = document.getElementById(`ltNameInput_${memberId}`).value.trim();
        const supportGroup = document.getElementById(`ltRoleInput_${memberId}`).value;
        if (!name) { alert('Name is required.'); return; }
        const data = await _apiCall(`/api/leave-tracker/members/${memberId}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, support_group: supportGroup }),
        });
        if (!data) return;
        await loadMembers();
        renderTeamMemberList();
        loadTeamGrid();
    }

    async function _addWorkingHours(memberId) {
        const startDate = document.getElementById(`ltWhDate_${memberId}`).value;
        if (!startDate) { alert('Effective start date is required.'); return; }
        const data = await _apiCall(`/api/leave-tracker/members/${memberId}/working-hours`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                start_date: startDate,
                start_time: document.getElementById(`ltWhStart_${memberId}`).value,
                end_time: document.getElementById(`ltWhEnd_${memberId}`).value,
                label: 'Updated',
            }),
        });
        if (!data) return;
        await loadMembers();
        renderTeamMemberList();
    }

    async function _deleteWorkingHours(memberId, index) {
        const data = await _apiCall(`/api/leave-tracker/members/${memberId}/working-hours/${index}`, { method: 'DELETE' });
        if (!data) return;
        await loadMembers();
        renderTeamMemberList();
    }

    // ── Add / Edit Leave modal ───────────────────────────────────────────

    function ensureLeaveModal() {
        if (document.getElementById('ltLeaveModalOverlay')) return;
        const overlay = document.createElement('div');
        overlay.id = 'ltLeaveModalOverlay';
        overlay.className = 'lt-modal-overlay hidden';
        overlay.onclick = (e) => { if (e.target === overlay) closeLeaveModal(); };
        const typeOptions = (window.LEAVE_TYPES || []).map(t => `<option value="${t.key}">${t.label}</option>`).join('');
        overlay.innerHTML = `
            <div class="lt-modal-box lt-modal-box-sm">
                <div class="lt-modal-header">
                    <div class="lt-modal-title" id="ltLeaveModalTitle">Add Leave</div>
                    <button class="lt-modal-close" onclick="LeaveTracker.closeLeaveModal()">&times;</button>
                </div>
                <div class="lt-modal-body">
                    <input type="hidden" id="ltLeaveId">
                    <label>Team member
                        <select id="ltLeaveMember" class="lt-input"></select>
                    </label>
                    <label>Type
                        <select id="ltLeaveType" class="lt-input">${typeOptions}</select>
                    </label>
                    <div class="lt-form-row">
                        <label>Date <input type="date" id="ltLeaveDate" class="lt-input"></label>
                        <label>Through (optional range) <input type="date" id="ltLeaveEndDate" class="lt-input"></label>
                    </div>
                    <label>Hours (1 = full day, 0.5 = half day, or actual hours away)
                        <input type="number" id="ltLeaveHours" class="lt-input" step="0.5" min="0.5" value="1">
                    </label>
                    <label>Note
                        <textarea id="ltLeaveNote" class="lt-input" rows="2"></textarea>
                    </label>
                </div>
                <div class="lt-modal-footer">
                    <button class="lt-btn lt-btn-danger hidden" id="ltLeaveDeleteBtn" onclick="LeaveTracker._deleteLeave()">Delete</button>
                    <div style="flex:1"></div>
                    <button class="lt-btn" onclick="LeaveTracker.closeLeaveModal()">Cancel</button>
                    <button class="lt-btn lt-btn-primary" onclick="LeaveTracker._saveLeave()">Save</button>
                </div>
            </div>`;
        document.body.appendChild(overlay);
    }

    async function openLeaveModal(leaveId) {
        ensureLeaveModal();
        const memberSelect = document.getElementById('ltLeaveMember');
        memberSelect.innerHTML = state.members.filter(m => m.active)
            .map(m => `<option value="${m.id}">${escapeHtml(m.name)}</option>`).join('');

        document.getElementById('ltLeaveId').value = '';
        document.getElementById('ltLeaveEndDate').value = '';
        document.getElementById('ltLeaveHours').value = '1';
        document.getElementById('ltLeaveNote').value = '';
        document.getElementById('ltLeaveDeleteBtn').classList.add('hidden');
        document.getElementById('ltLeaveModalTitle').textContent = 'Add Leave';

        if (leaveId) {
            const data = await _apiCall(`/api/leave-tracker/leaves?year=${state.year}`, {});
            const entry = data && data.leaves.find(l => l.id === leaveId);
            if (entry) {
                document.getElementById('ltLeaveId').value = entry.id;
                memberSelect.value = entry.member_id;
                document.getElementById('ltLeaveType').value = entry.type;
                document.getElementById('ltLeaveDate').value = entry.date;
                document.getElementById('ltLeaveHours').value = entry.hours;
                document.getElementById('ltLeaveNote').value = entry.note || '';
                document.getElementById('ltLeaveDeleteBtn').classList.remove('hidden');
                document.getElementById('ltLeaveModalTitle').textContent = 'Edit Leave';
            }
        } else {
            document.getElementById('ltLeaveDate').value = '';
        }
        document.getElementById('ltLeaveModalOverlay').classList.remove('hidden');
    }

    function closeLeaveModal() {
        document.getElementById('ltLeaveModalOverlay').classList.add('hidden');
    }

    async function _saveLeave() {
        const id = document.getElementById('ltLeaveId').value;
        const memberId = document.getElementById('ltLeaveMember').value;
        const type = document.getElementById('ltLeaveType').value;
        const date = document.getElementById('ltLeaveDate').value;
        const endDate = document.getElementById('ltLeaveEndDate').value;
        const hours = parseFloat(document.getElementById('ltLeaveHours').value);
        const note = document.getElementById('ltLeaveNote').value;

        if (!memberId || !date) { alert('Team member and date are required.'); return; }

        let data;
        if (id) {
            data = await _apiCall(`/api/leave-tracker/leaves/${id}`, {
                method: 'PATCH',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ type, date, hours, note }),
            });
        } else {
            data = await _apiCall('/api/leave-tracker/leaves', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ member_id: memberId, type, date, start_date: date, end_date: endDate || date, hours, note }),
            });
        }
        if (!data) return;
        closeLeaveModal();
        if (state.tab === 'team') loadTeamGrid();
        if (state.tab === 'ledger') loadLedger();
    }

    async function _deleteLeave() {
        const id = document.getElementById('ltLeaveId').value;
        if (!id || !confirm('Delete this leave entry?')) return;
        const data = await _apiCall(`/api/leave-tracker/leaves/${id}`, { method: 'DELETE' });
        if (!data) return;
        closeLeaveModal();
        if (state.tab === 'team') loadTeamGrid();
        if (state.tab === 'ledger') loadLedger();
    }

    document.addEventListener('DOMContentLoaded', init);

    return {
        switchTab, onYearChange, switchLocation, saveHolidayCalendar,
        openTeamModal, closeTeamModal, _addMember, _toggleActive, _saveMemberInfo, _addWorkingHours, _deleteWorkingHours,
        openLeaveModal, closeLeaveModal, _saveLeave, _deleteLeave,
        loadLedger,
    };
})();

window.LeaveTracker = LeaveTracker;
