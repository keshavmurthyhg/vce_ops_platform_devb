const EventViewer = (() => {
    let allModules = [];        // [{id, label}]
    let selectedModules = [];   // [] means "All Modules"
    let selectedLevels = [];    // [] means all levels
    let debounceTimer = null;
    let lastEvents = [];

    function init() {
        applyInitialFilters();

        fetch('/api/event-viewer/modules')
            .then(r => r.json())
            .then(d => {
                allModules = d.modules || [];
                renderChips();
                renderModulePicker('');
            })
            .catch(() => {});

        document.addEventListener('click', (e) => {
            const wrap = document.getElementById('evModulePicker');
            if (wrap && !wrap.contains(e.target)) closeModulePicker();
        });

        refresh();
    }

    function applyInitialFilters() {
        const params = new URLSearchParams(window.location.search);
        selectedModules = params.getAll('module').filter(Boolean);
        const user = params.get('user');
        if (user) document.getElementById('evUserFilter').value = user;
        renderChips();
    }

    function goBack() {
        if (document.referrer && document.referrer.indexOf(window.location.origin) === 0) {
            window.location.href = document.referrer;
        } else if (window.history.length > 1) {
            window.history.back();
        } else {
            window.location.href = '/';
        }
    }

    // ── Module picker (chips + searchable list) ──────────────────────────
    function openModulePicker() {
        document.getElementById('evModuleList').classList.remove('hidden');
    }
    function closeModulePicker() {
        document.getElementById('evModuleList').classList.add('hidden');
    }
    function filterModulePicker(text) {
        openModulePicker();
        renderModulePicker(text);
    }
    function renderModulePicker(filterText) {
        const list = document.getElementById('evModuleList');
        const ft = (filterText || '').toLowerCase();
        list.innerHTML = '';
        allModules
            .filter(m => m.label.toLowerCase().includes(ft) || m.id.toLowerCase().includes(ft))
            .forEach(m => {
                const row = document.createElement('div');
                row.className = 'ev-modpicker-item' + (selectedModules.includes(m.id) ? ' selected' : '');
                row.textContent = m.label;
                row.onclick = () => toggleModule(m.id);
                list.appendChild(row);
            });
        if (!list.children.length) {
            list.innerHTML = '<div class="ev-modpicker-empty">No matching modules</div>';
        }
    }
    function toggleModule(id) {
        const idx = selectedModules.indexOf(id);
        if (idx >= 0) selectedModules.splice(idx, 1);
        else selectedModules.push(id);
        renderChips();
        renderModulePicker(document.getElementById('evModuleSearch').value);
        onFilterChange();
    }
    function removeModule(id) {
        selectedModules = selectedModules.filter(m => m !== id);
        renderChips();
        onFilterChange();
    }
    function renderChips() {
        const wrap = document.getElementById('evModuleChips');
        const allChip = document.getElementById('evAllModulesChip');
        wrap.innerHTML = '';
        if (!selectedModules.length) {
            wrap.appendChild(allChip);
            allChip.classList.add('active');
            return;
        }
        allChip.classList.remove('active');
        selectedModules.forEach(id => {
            const m = allModules.find(x => x.id === id);
            const chip = document.createElement('span');
            chip.className = 'ev-chip';
            chip.textContent = (m ? m.label : id) + ' ';
            const x = document.createElement('button');
            x.className = 'ev-chip-remove';
            x.textContent = '✕';
            x.onclick = (e) => { e.stopPropagation(); removeModule(id); };
            chip.appendChild(x);
            wrap.appendChild(chip);
        });
    }

    // ── Level chips ────────────────────────────────────────────────────────
    function toggleLevel(level, btn) {
        const idx = selectedLevels.indexOf(level);
        if (idx >= 0) { selectedLevels.splice(idx, 1); btn.classList.remove('active'); }
        else { selectedLevels.push(level); btn.classList.add('active'); }
        onFilterChange();
    }

    // ── Clear workspace (global rail broom button) ──────────────────────────
    function clearFilters() {
        selectedModules = [];
        renderChips();
        renderModulePicker('');
        const modSearch = document.getElementById('evModuleSearch');
        if (modSearch) modSearch.value = '';

        selectedLevels = [];
        document.querySelectorAll('.ev-lvl-chip').forEach(b => b.classList.remove('active'));

        const userF = document.getElementById('evUserFilter'); if (userF) userF.value = '';
        const hostF = document.getElementById('evHostFilter'); if (hostF) hostF.value = '';
        const kwF = document.getElementById('evKeywordFilter'); if (kwF) kwF.value = '';
        const startF = document.getElementById('evStartFilter'); if (startF) startF.value = '';
        const endF = document.getElementById('evEndFilter'); if (endF) endF.value = '';
        const archived = document.getElementById('evIncludeArchived'); if (archived) archived.checked = false;

        refresh();
    }

    // ── Query building / fetch ──────────────────────────────────────────────
    function buildParams(extra) {
        const p = new URLSearchParams();
        selectedModules.forEach(m => p.append('module', m));
        selectedLevels.forEach(l => p.append('level', l));
        const user = document.getElementById('evUserFilter').value.trim();
        const host = document.getElementById('evHostFilter').value.trim();
        const q = document.getElementById('evKeywordFilter').value.trim();
        const start = document.getElementById('evStartFilter').value;
        const end = document.getElementById('evEndFilter').value;
        const archived = document.getElementById('evIncludeArchived').checked;
        if (user) p.set('user', user);
        if (host) p.set('host', host);
        if (q) p.set('q', q);
        if (start) p.set('start', start.replace('T', ' ') + ':00');
        if (end) p.set('end', end.replace('T', ' ') + ':59');
        if (archived) p.set('include_archived', '1');
        if (extra) Object.entries(extra).forEach(([k, v]) => p.set(k, v));
        return p;
    }

    function onFilterChange() {
        clearTimeout(debounceTimer);
        debounceTimer = setTimeout(refresh, 300);
    }

    function refresh() {
        const params = buildParams({ limit: 500 });
        const tbody = document.getElementById('evTableBody');
        tbody.innerHTML = '<tr><td colspan="6" class="ev-empty">Loading…</td></tr>';
        fetch('/api/event-viewer/events?' + params.toString())
            .then(r => r.json())
            .then(d => renderTable(d.events || [], d.total || 0))
            .catch(() => { tbody.innerHTML = '<tr><td colspan="6" class="ev-empty">Failed to load events.</td></tr>'; });
    }

    function levelClass(level) {
        const l = (level || '').toUpperCase();
        if (l === 'CRITICAL') return 'ev-lvl-fatal';
        if (l === 'ERROR') return 'ev-lvl-error';
        if (l === 'WARNING' || l === 'WARN') return 'ev-lvl-warn';
        if (l === 'INFO') return 'ev-lvl-info';
        if (l === 'DEBUG') return 'ev-lvl-debug';
        return 'ev-lvl-trace';
    }

    function renderTable(events, total) {
        lastEvents = events;
        document.getElementById('evResultCount').textContent =
            total > events.length ? `Showing ${events.length} of ${total}` : `${total} event${total === 1 ? '' : 's'}`;

        const tbody = document.getElementById('evTableBody');
        tbody.innerHTML = '';
        if (!events.length) {
            tbody.innerHTML = '<tr><td colspan="6" class="ev-empty">No matching events.</td></tr>';
            return;
        }
        events.forEach((e, i) => {
            const tr = document.createElement('tr');
            tr.className = 'ev-row';
            tr.onclick = () => showDetail(e);
            const firstLine = (e.message || '').split('\n')[0];
            const multi = (e.message || '').includes('\n');
            tr.innerHTML = `
                <td class="ev-col-ts">${escapeHtml(e.ts)}</td>
                <td class="ev-col-lvl"><span class="ev-lvl-badge ${levelClass(e.level)}">${escapeHtml(e.level)}</span></td>
                <td class="ev-col-mod">${escapeHtml(e.module_label || e.module)}</td>
                <td class="ev-col-user">${escapeHtml(e.user)}</td>
                <td class="ev-col-host">${escapeHtml(e.host)}</td>
                <td class="ev-col-msg">${escapeHtml(firstLine)}${multi ? ' <span class="ev-more">…more</span>' : ''}</td>
            `;
            tbody.appendChild(tr);
        });
    }

    function showDetail(e) {
        document.getElementById('evDetailTitle').textContent =
            `${e.ts} · ${e.level} · ${e.module_label || e.module} · ${e.user}@${e.host}`;
        document.getElementById('evDetailBody').textContent = e.message || '';
        document.getElementById('evDetailBackdrop').classList.remove('hidden');
    }
    function closeDetail(evt) {
        if (evt && evt.target.id !== 'evDetailBackdrop' && evt.target.className !== 'ev-detail-close') return;
        document.getElementById('evDetailBackdrop').classList.add('hidden');
    }

    function download(format) {
        const params = buildParams({ format });
        window.location.href = '/api/event-viewer/events/download?' + params.toString();
    }

    function escapeHtml(s) {
        return String(s == null ? '' : s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    return {
        init, goBack, openModulePicker, filterModulePicker, toggleLevel,
        onFilterChange, refresh, download, closeDetail,
        clearFilters,
    };
})();

window.EventViewer = EventViewer;

// Global rail "Clear workspace" broom button (common/templates/main.html) calls
// clearWorkspace() — override the generic common.js version so it resets
// module/level selections and re-runs the query instead of leaving stale rows.
function clearWorkspace() { EventViewer.clearFilters(); }
