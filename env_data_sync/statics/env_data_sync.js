/* Data Rehost — diff two environments' data folders and selectively copy. */
const EDS = (() => {
    let currentRows = [];
    let selection = new Set();
    let filter = 'all';
    let lastDiff = null;

    async function init() {
        try {
            const r = await fetch('/api/env-data-sync/environments');
            const d = await r.json();
            const source = document.getElementById('edsSource');
            const target = document.getElementById('edsTarget');
            if (!source || !target) return;
            source.innerHTML = '';
            target.innerHTML = '';
            (d.environments || []).forEach(env => {
                const label = env.configured ? env.name : `${env.name} (not configured)`;
                source.appendChild(new Option(label, env.name));
                target.appendChild(new Option(label, env.name));
            });
            source.value = 'PROD';
            target.value = 'TEST';
        } catch (e) {
            showMessage('Failed to load environment list.', 'error');
        }
    }

    function showMessage(text, kind) {
        const el = document.getElementById('edsMessage');
        if (!el) return;
        el.textContent = text;
        el.className = `eds-message eds-message-${kind}`;
        el.classList.remove('hidden');
    }

    function hideMessage() {
        const el = document.getElementById('edsMessage');
        if (el) el.classList.add('hidden');
    }

    async function loadDiff() {
        const source = document.getElementById('edsSource').value;
        const target = document.getElementById('edsTarget').value;
        hideMessage();
        selection = new Set();
        updateSelectedCount();

        const body = document.getElementById('edsTableBody');
        body.innerHTML = '<tr><td colspan="5" class="eds-empty">Comparing…</td></tr>';

        try {
            const r = await fetch(`/api/env-data-sync/diff?source=${encodeURIComponent(source)}&target=${encodeURIComponent(target)}`);
            const d = await r.json();
            if (!r.ok) {
                body.innerHTML = '<tr><td colspan="5" class="eds-empty">No comparison run yet.</td></tr>';
                showMessage(d.error || 'Comparison failed.', 'error');
                document.getElementById('edsDownloadBtn').disabled = true;
                return;
            }
            lastDiff = d;
            currentRows = d.rows || [];
            document.getElementById('edsDownloadBtn').disabled = currentRows.length === 0;
            render();
        } catch (e) {
            showMessage('Comparison failed — see console.', 'error');
        }
    }

    function downloadDiff() {
        if (!lastDiff) return;
        const url = `/api/env-data-sync/diff/download?source=${encodeURIComponent(lastDiff.source_env)}&target=${encodeURIComponent(lastDiff.target_env)}`;
        window.location.href = url;
    }

    function setFilter(f) {
        filter = f;
        document.querySelectorAll('#edsFilters .eds-chip').forEach(c =>
            c.classList.toggle('active', c.dataset.status === f));
        render();
    }

    function fmtMeta(meta) {
        if (!meta) return '—';
        const kb = (meta.size / 1024).toFixed(1);
        const dt = new Date(meta.mtime * 1000).toLocaleString();
        return `${kb} KB · ${dt}`;
    }

    function render() {
        const body = document.getElementById('edsTableBody');
        const rows = currentRows.filter(r => filter === 'all' || r.status === filter);
        if (!rows.length) {
            body.innerHTML = '<tr><td colspan="5" class="eds-empty">No differences in this filter.</td></tr>';
            return;
        }
        body.innerHTML = rows.map(r => `
            <tr>
                <td><input type="checkbox" class="eds-row-check" data-path="${escapeAttr(r.path)}"
                    ${selection.has(r.path) ? 'checked' : ''} onclick="EDS.toggleRow('${escapeJs(r.path)}', this.checked)"></td>
                <td class="eds-path">${escapeHtml(r.path)}</td>
                <td><span class="eds-status eds-status-${r.status}">${r.status}</span></td>
                <td class="eds-meta">${fmtMeta(r.source_meta)}</td>
                <td class="eds-meta">${fmtMeta(r.target_meta)}</td>
            </tr>
        `).join('');
    }

    function toggleRow(path, checked) {
        if (checked) selection.add(path); else selection.delete(path);
        updateSelectedCount();
    }

    function toggleSelectAll(checked) {
        const visible = currentRows.filter(r => filter === 'all' || r.status === filter);
        visible.forEach(r => checked ? selection.add(r.path) : selection.delete(r.path));
        render();
        updateSelectedCount();
    }

    function updateSelectedCount() {
        const el = document.getElementById('edsSelectedCount');
        if (el) el.textContent = `${selection.size} selected`;
        const btn = document.getElementById('edsApplyBtn');
        if (btn) btn.disabled = selection.size === 0;
    }

    function openConfirm() {
        if (!selection.size || !lastDiff) return;
        document.getElementById('edsConfirmSummary').textContent =
            `${selection.size} file(s) will be copied from ${lastDiff.source_env} to ${lastDiff.target_env}.`;
        document.getElementById('edsConfirmTargetName').textContent = lastDiff.target_env;
        document.getElementById('edsConfirmInput').value = '';
        document.getElementById('edsConfirmModal').classList.remove('hidden');
    }

    function closeConfirm() {
        document.getElementById('edsConfirmModal').classList.add('hidden');
    }

    async function apply() {
        const typed = document.getElementById('edsConfirmInput').value.trim();
        if (!lastDiff || typed !== lastDiff.target_env) {
            showMessage('Target name did not match — apply cancelled.', 'error');
            return;
        }
        closeConfirm();
        showMessage('Applying…', 'info');
        try {
            const r = await fetch('/api/env-data-sync/apply', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    source: lastDiff.source_env,
                    target: lastDiff.target_env,
                    paths: Array.from(selection),
                    also_remove_missing: document.getElementById('edsAlsoRemove').checked,
                }),
            });
            const d = await r.json();
            if (!r.ok) {
                showMessage(d.error || 'Apply failed.', 'error');
                return;
            }
            showMessage(
                `Done — ${d.copied.length} copied, ${d.removed.length} removed, ${d.skipped.length} skipped.` +
                (d.backup_ref ? ` Backup saved.` : ''),
                'success'
            );
            loadDiff();
        } catch (e) {
            showMessage('Apply failed — see console.', 'error');
        }
    }

    function escapeHtml(s) {
        return s.replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    }
    function escapeAttr(s) { return escapeHtml(s); }
    function escapeJs(s) { return s.replace(/\\/g, '\\\\').replace(/'/g, "\\'"); }

    document.addEventListener('DOMContentLoaded', init);

    // ── Clear workspace (global rail broom button) ──────────────────────────
    function clearWorkspace() {
        currentRows = [];
        selection = new Set();
        lastDiff = null;
        filter = 'all';
        document.querySelectorAll('#edsFilters .eds-chip').forEach(c =>
            c.classList.toggle('active', c.dataset.status === 'all'));

        const selectAll = document.getElementById('edsSelectAll');
        if (selectAll) selectAll.checked = false;
        const alsoRemove = document.getElementById('edsAlsoRemove');
        if (alsoRemove) alsoRemove.checked = false;

        const body = document.getElementById('edsTableBody');
        if (body) body.innerHTML = '<tr><td colspan="5" class="eds-empty">No comparison run yet.</td></tr>';

        const downloadBtn = document.getElementById('edsDownloadBtn');
        if (downloadBtn) downloadBtn.disabled = true;

        updateSelectedCount();
        hideMessage();
    }

    return { loadDiff, setFilter, toggleRow, toggleSelectAll, openConfirm, closeConfirm, apply, downloadDiff, clearWorkspace };
})();

// Global rail "Clear workspace" broom button (common/templates/main.html) calls
// clearWorkspace() — override the generic common.js version so it resets the
// diff table, selection checkboxes, and filter chips instead of leaving them stale.
function clearWorkspace() { EDS.clearWorkspace(); }
