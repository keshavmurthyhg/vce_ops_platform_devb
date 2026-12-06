/* Module Map — static import-graph dependency browser.
   Data comes from GET /api/module-map/data (common/utils/dependency_analyzer.py).
   Selection of "unused" rows persists across module switches (a project-wide
   review), and is submitted to POST /api/module-map/move-unused, which
   re-validates every path server-side before moving anything. */

const ModuleMap = (() => {
    let data = null;
    let selectedModuleId = null;
    const selection = new Set();   // relative paths selected for move-to-unused
    let activeView = 'diagram';    // 'diagram' | 'files' — persists across module switches
    let diagramZoom = 1;
    const ZOOM_MIN = 0.4, ZOOM_MAX = 2.5, ZOOM_STEP = 0.15;

    function applyDiagramZoom() {
        const svg = document.querySelector('#mmDiagramWrap svg');
        if (svg) svg.style.zoom = diagramZoom;
        const pct = document.getElementById('mmZoomPct');
        if (pct) pct.textContent = Math.round(diagramZoom * 100) + '%';
    }
    function zoomIn() { diagramZoom = Math.min(ZOOM_MAX, +(diagramZoom + ZOOM_STEP).toFixed(2)); applyDiagramZoom(); }
    function zoomOut() { diagramZoom = Math.max(ZOOM_MIN, +(diagramZoom - ZOOM_STEP).toFixed(2)); applyDiagramZoom(); }
    function zoomReset() { diagramZoom = 1; applyDiagramZoom(); }

    function escapeHtml(s) {
        return String(s).replace(/[&<>"']/g, c => ({
            '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
        }[c]));
    }

    async function init() {
        await fetchData();
        render();
        // Open the module list by default — otherwise there's no way to
        // change modules without knowing to click the rail icon first.
        const railBtn = document.getElementById('mmRailModules');
        if (railBtn && typeof openFlyPanel === 'function') {
            openFlyPanel('panel-modules', railBtn, 'Modules');
        }
    }

    const RESCAN_BTN_HTML = `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" width="14" height="14">
        <path d="M16 4v4h-4M4 16v-4h4"/>
        <path d="M4.6 9a5.5 5.5 0 0 1 9.4-3.2L16 8M15.4 11a5.5 5.5 0 0 1-9.4 3.2L4 12"/>
    </svg> Rescan`;

    async function rescan() {
        const btn = document.getElementById('mmRescanBtn');
        if (btn) { btn.disabled = true; btn.textContent = 'Scanning…'; }
        await fetchData();
        render();
        if (btn) { btn.disabled = false; btn.innerHTML = RESCAN_BTN_HTML; }
    }

    async function fetchData() {
        const res = await fetch('/api/module-map/data');
        data = await res.json();
        const t = document.getElementById('mmScanTime');
        if (t) t.textContent = 'Scanned ' + new Date().toLocaleTimeString();
        if (selectedModuleId && !data.modules.some(m => m.id === selectedModuleId)) {
            selectedModuleId = null;
        }
    }

    function render() {
        renderStats();
        renderModuleList();
        if (!selectedModuleId && data.modules.length) {
            selectedModuleId = data.modules.find(m => m.unused > 0)?.id || data.modules[0].id;
        }
        if (selectedModuleId) selectModule(selectedModuleId);
    }

    function renderStats() {
        const s = data.summary;
        const el = document.getElementById('mmToolbarKpis');
        if (!el) return;
        const chips = [
            { label: 'Modules', value: s.modules_scanned, cls: '' },
            { label: 'Files',   value: s.total_files,     cls: '' },
            { label: 'Used',    value: s.used,            cls: 'success' },
            { label: 'Unused',  value: s.unused,          cls: 'danger' },
            { label: 'Review',  value: s.syntax_error,    cls: 'warning', title: 'Parse errors' },
        ];
        el.innerHTML = chips.map(t => `
            <span class="mm-tb-kpi ${t.cls}" ${t.title ? `title="${escapeHtml(t.title)}"` : ''}>
                <span class="mm-tb-kpi-val">${t.value}</span>${t.label}
            </span>
        `).join('');
    }

    function filterModuleList(q) {
        renderModuleList(q.trim().toLowerCase());
    }

    function renderModuleList(filter = '') {
        const el = document.getElementById('mmModuleList');
        if (!el) return;
        const mods = data.modules.filter(m =>
            !filter || m.id.includes(filter) || m.label.toLowerCase().includes(filter));
        el.innerHTML = mods.map(m => `
            <div class="mm-module-item ${m.id === selectedModuleId ? 'active' : ''}" onclick="ModuleMap.selectModule('${m.id}')">
                <span class="mm-module-name" title="${escapeHtml(m.label)}">${escapeHtml(m.label)}</span>
                <span class="mm-module-badges">
                    <span class="mm-count-pill used" title="Used">${m.used}</span>
                    ${m.unused ? `<span class="mm-count-pill unused" title="Unused candidates">${m.unused}</span>` : ''}
                    ${m.syntax_error ? `<span class="mm-count-pill err" title="Parse errors">${m.syntax_error}</span>` : ''}
                </span>
            </div>
        `).join('') || '<div class="mm-empty">No modules match.</div>';
    }

    function selectModule(id) {
        selectedModuleId = id;
        renderModuleList(document.getElementById('mmModuleSearch')?.value.trim().toLowerCase() || '');
        const mod = data.modules.find(m => m.id === id);
        const main = document.getElementById('mmMain');
        if (!mod || !main) return;

        main.innerHTML = `
            <div class="mm-tabs">
                <button class="mm-tab" data-view="diagram" onclick="ModuleMap.showView('diagram', this)">Diagram</button>
                <button class="mm-tab" data-view="files" onclick="ModuleMap.showView('files', this)">Files${mod.unused ? ` <span class="mm-tab-count">${mod.unused}</span>` : ''}</button>
                <span class="mm-tabs-modname">${escapeHtml(mod.label)}</span>
            </div>
            <div class="mm-view-wrap">
                <div class="mm-view" id="mmDiagramView">
                    <div class="mm-card-head">
                        <span class="mm-card-hint">Hover a box to isolate its connections</span>
                        <div class="mm-zoom-toolbar">
                            <button class="mm-btn mm-zoom-btn" onclick="ModuleMap.zoomOut()" title="Zoom out">−</button>
                            <span class="mm-zoom-pct" id="mmZoomPct">100%</span>
                            <button class="mm-btn mm-zoom-btn" onclick="ModuleMap.zoomIn()" title="Zoom in">+</button>
                            <button class="mm-btn" onclick="ModuleMap.zoomReset()" title="Reset zoom">Reset</button>
                        </div>
                    </div>
                    <div class="mm-diagram-wrap" id="mmDiagramWrap"></div>
                    <div class="mm-diagram-legend">
                        <span class="mm-legend-item"><span class="mm-legend-swatch used"></span>Used</span>
                        <span class="mm-legend-item"><span class="mm-legend-swatch unused"></span>Unused candidate</span>
                        <span class="mm-legend-item"><span class="mm-legend-swatch syntax_error"></span>Parse error</span>
                        <span class="mm-legend-item"><span class="mm-legend-swatch entry"></span>External caller / dependency</span>
                        <span class="mm-legend-item">→ arrow points from importer to imported file</span>
                    </div>
                </div>
                <div class="mm-view" id="mmFilesView">
                    <div class="mm-card-head">
                        <label class="mm-card-hint" style="cursor:pointer">
                            <input type="checkbox" id="mmSelectAllUnused" onchange="ModuleMap.toggleSelectAllUnused('${mod.id}', this.checked)">
                            Select all unused in this module
                        </label>
                    </div>
                    <div class="mm-table-wrap" id="mmTableWrap"></div>
                </div>
            </div>
        `;

        const diagramWrap = document.getElementById('mmDiagramWrap');
        diagramWrap.innerHTML = renderDiagram(mod);
        wireDiagramInteractivity(diagramWrap);
        applyDiagramZoom();
        document.getElementById('mmTableWrap').innerHTML = renderTable(mod);
        updateSelectAllCheckbox(mod);
        renderSelectionBar();

        showView(activeView, main.querySelector(`.mm-tab[data-view="${activeView}"]`));
    }

    function showView(view, btnEl) {
        activeView = view;
        document.querySelectorAll('.mm-tab').forEach(b => b.classList.remove('active'));
        document.querySelectorAll('.mm-view').forEach(v => v.classList.remove('active'));
        (btnEl || document.querySelector(`.mm-tab[data-view="${view}"]`))?.classList.add('active');
        document.getElementById(view === 'files' ? 'mmFilesView' : 'mmDiagramView')?.classList.add('active');
    }

    // ── Diagram ──────────────────────────────────────────────────────────
    function renderDiagram(mod) {
        const memberPaths = new Set(mod.files.map(f => f.path));
        const rowH = 26, nodeH = 20;
        // Wide gaps between columns (90px) so a line has room to travel and
        // its arrowhead is clearly separated from the node it's leaving,
        // rather than the two columns' edges nearly touching.
        const colX = { left: 20, mid: 290, right: 650 };
        const colW = { left: 180, mid: 270, right: 180 };

        // External callers (left) / dependencies (right), grouped by owning module.
        const inOwners = new Map();   // ownerLabel -> Set(external file paths)
        const outOwners = new Map();
        mod.files.forEach(f => {
            f.imported_by.filter(p => !memberPaths.has(p)).forEach(p => {
                const owner = p.includes('/') ? p.split('/')[0] : p;
                if (!inOwners.has(owner)) inOwners.set(owner, new Set());
                inOwners.get(owner).add(p);
            });
            f.imports.filter(p => !memberPaths.has(p)).forEach(p => {
                const owner = p.includes('/') ? p.split('/')[0] : p;
                if (!outOwners.has(owner)) outOwners.set(owner, new Set());
                outOwners.get(owner).add(p);
            });
        });
        const midNodes = mod.files;

        // Order left/right owners by the average row of the mid-files they
        // touch (barycenter heuristic) so edges run roughly parallel instead
        // of criss-crossing the whole column — cheap, and visibly reduces
        // raw edge-crossing count versus a plain count-sort.
        function barycenter(owner, files, useImportedBy) {
            const rows = midNodes
                .map((f, i) => {
                    const list = useImportedBy ? f.imported_by : f.imports;
                    return list.some(p => (p.includes('/') ? p.split('/')[0] : p) === owner) ? i : null;
                })
                .filter(i => i !== null);
            return rows.reduce((a, b) => a + b, 0) / rows.length;
        }
        const leftNodes = [...inOwners.entries()]
            .map(([owner, files]) => [owner, files, barycenter(owner, files, true)])
            .sort((a, b) => a[2] - b[2]);
        const rightNodes = [...outOwners.entries()]
            .map(([owner, files]) => [owner, files, barycenter(owner, files, false)])
            .sort((a, b) => a[2] - b[2]);

        const rows = Math.max(leftNodes.length, midNodes.length, rightNodes.length, 1);
        const height = rows * rowH + 40;
        const width = colX.right + colW.right + 20;

        const midY = {};
        const nodeId = (col, key) => `mm-n-${col}-${key.replace(/[^a-zA-Z0-9]/g, '_')}`;
        let svg = '';
        // Arrowheads point from importer -> imported file (edge direction).
        // marker-end is set via CSS (module_map.css) so the hover/dim state
        // can recolor it along with the rest of the edge.
        svg += `<defs>
            <marker id="mm-arrow" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="4.5" markerHeight="4.5" orient="auto">
                <path class="mm-arrow-fill" d="M0,0 L10,5 L0,10 z"></path>
            </marker>
            <marker id="mm-arrow-hi" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="4.5" markerHeight="4.5" orient="auto">
                <path class="mm-arrow-fill-hi" d="M0,0 L10,5 L0,10 z"></path>
            </marker>
        </defs>`;
        svg += `<text class="mm-col-label" x="${colX.left}" y="16">Called From</text>`;
        svg += `<text class="mm-col-label" x="${colX.mid}" y="16">${escapeHtml(mod.label)}</text>`;
        svg += `<text class="mm-col-label" x="${colX.right}" y="16">Depends On</text>`;

        leftNodes.forEach(([owner, files], i) => {
            const y = 28 + i * rowH;
            svg += nodeRect(nodeId('left', owner), colX.left, y, colW.left, nodeH, 'entry',
                `${escapeHtml(owner)} (${files.size})`, [...files].join('\n'));
        });

        midNodes.forEach((f, i) => {
            const y = 28 + i * rowH;
            midY[f.path] = y + nodeH / 2;
            const label = (f.is_entry ? '▶ ' : '') + f.name;
            svg += nodeRect(nodeId('mid', f.path), colX.mid, y, colW.mid, nodeH, f.status, escapeHtml(label), f.path);
        });

        rightNodes.forEach(([owner, files], i) => {
            const y = 28 + i * rowH;
            svg += nodeRect(nodeId('right', owner), colX.right, y, colW.right, nodeH, 'external',
                `${escapeHtml(owner)} (${files.size})`, [...files].join('\n'));
        });

        const edges = [];   // {src, dst, x1, y1, x2, y2}
        // Left owner -> mid file (if any file from that owner calls into f)
        leftNodes.forEach(([owner], i) => {
            const y1 = 28 + i * rowH + nodeH / 2;
            const srcId = nodeId('left', owner);
            midNodes.forEach(f => {
                if (f.imported_by.some(p => (p.includes('/') ? p.split('/')[0] : p) === owner)) {
                    edges.push({ src: srcId, dst: nodeId('mid', f.path), x1: colX.left + colW.left, y1, x2: colX.mid, y2: midY[f.path] });
                }
            });
        });
        // Mid file -> mid file (internal)
        midNodes.forEach(f => {
            f.imports.filter(p => memberPaths.has(p) && midY[p] !== undefined).forEach(dest => {
                edges.push({ src: nodeId('mid', f.path), dst: nodeId('mid', dest), x1: colX.mid + colW.mid, y1: midY[f.path], x2: colX.mid, y2: midY[dest] });
            });
        });
        // Mid file -> right owner
        rightNodes.forEach(([owner], i) => {
            const y2 = 28 + i * rowH + nodeH / 2;
            const dstId = nodeId('right', owner);
            midNodes.forEach(f => {
                if (f.imports.some(p => (p.includes('/') ? p.split('/')[0] : p) === owner)) {
                    edges.push({ src: nodeId('mid', f.path), dst: dstId, x1: colX.mid + colW.mid, y1: midY[f.path], x2: colX.right, y2 });
                }
            });
        });

        // Straight lines rather than bezier curves — a curve's bend, needed
        // to fan overlapping edges apart, was making the arrowhead's angle
        // ambiguous right where several edges converged on one node (looked
        // like it was pointing backwards). A straight line's direction is
        // never ambiguous: each edge already has a distinct (x1,y1)-(x2,y2)
        // pair since it connects two different rows, so no separate lane
        // offset is needed to tell edges apart.
        edges.forEach(e => { svg += edgePath(e); });

        return `<svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">${svg}</svg>`;
    }

    function nodeRect(id, x, y, w, h, status, label, title) {
        return `
            <g class="mm-node-group" data-node="${id}">
                <title>${escapeHtml(title)}</title>
                <rect class="mm-node-rect ${status}" x="${x}" y="${y}" width="${w}" height="${h}" rx="4"></rect>
                <text class="mm-node-text" x="${x + 6}" y="${y + h / 2 + 3.5}">${clip(label, w)}</text>
            </g>`;
    }

    function clip(label, w) {
        const maxChars = Math.floor(w / 6);
        return label.length > maxChars ? escapeHtml(label.slice(0, maxChars - 1)) + '…' : label;
    }

    function edgePath(e) {
        const { x1, y1, x2, y2, src, dst } = e;
        const d = `M${x1},${y1} L${x2},${y2}`;
        // Two-path group: a fat invisible "hit" path makes a 1.2px line easy
        // to hover, the thin visible path is what actually renders.
        return `
            <g class="mm-edge-group" data-src="${src}" data-dst="${dst}">
                <path class="mm-edge-hit" d="${d}"></path>
                <path class="mm-edge" d="${d}"></path>
            </g>`;
    }

    function wireDiagramInteractivity(wrap) {
        const svg = wrap.querySelector('svg');
        if (!svg) return;
        const edgeGroups = [...svg.querySelectorAll('.mm-edge-group')];
        const nodeGroups = [...svg.querySelectorAll('.mm-node-group')];

        function clear() {
            edgeGroups.forEach(g => g.classList.remove('mm-hi', 'mm-dim'));
            nodeGroups.forEach(n => n.classList.remove('mm-dim'));
        }
        function highlight(related, matchesEdge) {
            edgeGroups.forEach(g => {
                const isRel = matchesEdge(g);
                g.classList.toggle('mm-hi', isRel);
                g.classList.toggle('mm-dim', !isRel);
                if (isRel) { related.add(g.dataset.src); related.add(g.dataset.dst); }
            });
            nodeGroups.forEach(n => n.classList.toggle('mm-dim', !related.has(n.dataset.node)));
        }

        nodeGroups.forEach(n => {
            n.addEventListener('mouseenter', () => highlight(new Set([n.dataset.node]),
                g => g.dataset.src === n.dataset.node || g.dataset.dst === n.dataset.node));
            n.addEventListener('mouseleave', clear);
        });
        edgeGroups.forEach(g => {
            g.addEventListener('mouseenter', () => highlight(new Set(), other => other === g));
            g.addEventListener('mouseleave', clear);
        });
    }

    // ── Table ────────────────────────────────────────────────────────────
    function renderTable(mod) {
        const rows = mod.files.map(f => {
            const checked = selection.has(f.path) ? 'checked' : '';
            const checkbox = f.status === 'unused'
                ? `<input type="checkbox" ${checked} onchange="ModuleMap.toggleRowSelect('${f.path}', this.checked)">`
                : '';
            const badge = `<span class="mm-badge ${f.status}">${f.status.replace('_', ' ')}</span>`;
            const entry = f.is_entry ? '<span class="mm-badge entry">entry point</span>' : '';
            const errorNote = f.error ? `<div class="mm-details-empty">${escapeHtml(f.error)}</div>` : '';
            const imports = f.imports.length
                ? `<ul class="mm-details-list">${f.imports.slice(0, 5).map(p => `<li title="${escapeHtml(p)}">${escapeHtml(p)}</li>`).join('')}${f.imports.length > 5 ? `<li class="mm-details-empty">+${f.imports.length - 5} more</li>` : ''}</ul>`
                : '<span class="mm-details-empty">none</span>';
            const importedBy = f.imported_by.length
                ? `<ul class="mm-details-list">${f.imported_by.slice(0, 5).map(p => `<li title="${escapeHtml(p)}">${escapeHtml(p)}</li>`).join('')}${f.imported_by.length > 5 ? `<li class="mm-details-empty">+${f.imported_by.length - 5} more</li>` : ''}</ul>`
                : '<span class="mm-details-empty">none</span>';
            return `
                <tr>
                    <td>${checkbox}</td>
                    <td class="mm-mono">${escapeHtml(f.path)}</td>
                    <td>${badge}${entry}${errorNote}</td>
                    <td>${f.loc}</td>
                    <td>${importedBy}</td>
                    <td>${imports}</td>
                </tr>`;
        }).join('');

        return `
            <table class="mm-table">
                <thead>
                    <tr>
                        <th style="width:28px"></th>
                        <th>Path</th>
                        <th>Status</th>
                        <th>LOC</th>
                        <th>Imported By</th>
                        <th>Imports</th>
                    </tr>
                </thead>
                <tbody>${rows}</tbody>
            </table>`;
    }

    function toggleRowSelect(path, checked) {
        if (checked) selection.add(path); else selection.delete(path);
        const mod = data.modules.find(m => m.id === selectedModuleId);
        if (mod) updateSelectAllCheckbox(mod);
        renderSelectionBar();
    }

    function toggleSelectAllUnused(modId, checked) {
        const mod = data.modules.find(m => m.id === modId);
        if (!mod) return;
        mod.files.filter(f => f.status === 'unused').forEach(f => {
            if (checked) selection.add(f.path); else selection.delete(f.path);
        });
        document.querySelectorAll('#mmTableWrap tbody input[type="checkbox"]').forEach(cb => cb.checked = checked);
        renderSelectionBar();
    }

    function updateSelectAllCheckbox(mod) {
        const box = document.getElementById('mmSelectAllUnused');
        if (!box) return;
        const unusedPaths = mod.files.filter(f => f.status === 'unused').map(f => f.path);
        box.checked = unusedPaths.length > 0 && unusedPaths.every(p => selection.has(p));
        box.disabled = unusedPaths.length === 0;
    }

    function renderSelectionBar() {
        const wrap = document.getElementById('mmSelectionBarWrap');
        if (!wrap) return;
        if (selection.size === 0) {
            wrap.innerHTML = '';
            return;
        }
        wrap.innerHTML = `
            <div class="mm-card mm-selection-bar">
                <span class="mm-selected-count"><strong>${selection.size}</strong> file(s) selected across all modules</span>
                <div style="display:flex;gap:8px">
                    <button class="mm-btn" onclick="ModuleMap.clearSelection()">Clear</button>
                    <button class="mm-btn mm-btn-danger" onclick="ModuleMap.openMoveModal()">Move to unused/</button>
                </div>
            </div>`;
    }

    function clearSelection() {
        selection.clear();
        document.querySelectorAll('#mmTableWrap tbody input[type="checkbox"]').forEach(cb => cb.checked = false);
        const mod = data.modules.find(m => m.id === selectedModuleId);
        if (mod) updateSelectAllCheckbox(mod);
        renderSelectionBar();
    }

    // ── Move to unused/ ─────────────────────────────────────────────────
    function openMoveModal() {
        const backdrop = document.getElementById('mmMoveModalBackdrop');
        const text = document.getElementById('mmMoveModalText');
        const list = document.getElementById('mmMoveModalList');
        text.textContent = `${selection.size} file(s) will be moved to unused/<original path>. The server re-checks each one is still unused right before moving it.`;
        list.innerHTML = [...selection].sort().map(p => `<div>${escapeHtml(p)}</div>`).join('');
        backdrop.classList.remove('hidden');
    }

    function closeMoveModal() {
        document.getElementById('mmMoveModalBackdrop').classList.add('hidden');
    }

    async function confirmMove() {
        const paths = [...selection];
        closeMoveModal();
        const res = await fetch('/api/module-map/move-unused', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ paths }),
        });
        const result = await res.json();
        selection.clear();
        await fetchData();
        render();
        const moved = result.moved?.length || 0;
        const skipped = result.skipped?.length || 0;
        alert(`Moved ${moved} file(s) to unused/.` + (skipped ? `\n${skipped} file(s) skipped:\n` + result.skipped.map(s => `${s.path} — ${s.reason}`).join('\n') : ''));
    }

    return {
        init, rescan, filterModuleList, selectModule, showView,
        toggleRowSelect, toggleSelectAllUnused, clearSelection,
        openMoveModal, closeMoveModal, confirmMove,
        zoomIn, zoomOut, zoomReset,
    };
})();

window.ModuleMap = ModuleMap;

// Global rail "Clear workspace" broom button (common/templates/main.html) calls
// clearWorkspace() — the generic common.js version blanks #mmModuleSearch by
// setting .value directly, which doesn't fire an `input` event, so the module
// list stayed filtered even though the box looked empty. Re-run the filter
// explicitly instead.
function clearWorkspace() {
    const search = document.getElementById('mmModuleSearch');
    if (search) search.value = '';
    ModuleMap.filterModuleList('');
}

document.addEventListener('DOMContentLoaded', () => ModuleMap.init());

// ── Help dropdown wiring (see common/static/js/common.js toggleHelpDropdown) ──
function loadModuleHelpData() {
    fetch('/api/help/module_map')
        .then(r => r.json())
        .then(help => {
            const titleEl = document.getElementById('helpModuleTitle');
            if (titleEl) titleEl.textContent = '💡 ' + (help.module_title || 'Help');

            const indexPane = document.getElementById('helpModalIndexPane');
            const contentPane = document.getElementById('helpModalContentPane');
            if (!indexPane || !contentPane) return;

            indexPane.innerHTML = '';
            contentPane.innerHTML = '';
            const topics = help.topics || [];
            if (!topics.length) {
                contentPane.innerHTML = '<p>No help topics available.</p>';
                return;
            }
            // Class must be "help-index-item" — that's what common.js's
            // hover-to-preview timer and the open-panel MutationObserver
            // both key off (see _setupHelpTopicObserver in common.js).
            topics.forEach(topic => {
                const btn = document.createElement('button');
                btn.className = 'help-index-item';
                btn.textContent = topic.title;
                btn.onclick = () => {
                    document.querySelectorAll('.help-index-item').forEach(b => b.classList.remove('active-help-topic'));
                    btn.classList.add('active-help-topic');
                    contentPane.innerHTML = topic.content;
                };
                indexPane.appendChild(btn);
            });
            // A real click (not a pre-set class) so the MutationObserver
            // sees a genuine attribute change and slides the content panel
            // open at its correct width — matching every other module's
            // help center.
            indexPane.firstChild.click();
        })
        .catch(err => console.error('Help load failed:', err));
}
