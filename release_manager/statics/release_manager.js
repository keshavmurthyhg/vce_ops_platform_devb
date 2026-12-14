/* Release Manager — Promote/Deploy/Validate/Finalize + Version History + Settings. */
const RM = (() => {
    const selfEnvironment = (window.RELEASE_MANAGER_CURRENT_ENV || 'DEVA').toUpperCase();
    let currentRows = [];
    let selection = new Set();
    let deployInProgress = false;
    let filter = 'all';
    let lastDiff = null;
    let lastDeploy = null;      // {target, copied, module_ids_touched, validation}
    let confirmAction = null;   // fn to run when confirm modal's Confirm button is clicked
    let lastIsFirstRelease = false; // true when the target has no release history yet
    let currentDiffPath = null;      // path shown in the file-diff modal, for re-fetch after ignoring lines
    let ignoreCandidates = [];        // [{text}] indexed by data-idx on each diff-line checkbox
    let ignoreSelection = new Set();  // selected indices into ignoreCandidates
    let ignorePatterns = [];          // last-loaded custom ignore rules (Settings tab)
    let excludedArtifacts = new Set(); // data/history rows excluded by the review helper
    let lastRangePath = null;           // anchor for Shift+click range selection in Compare
    let lastSelfRangePath = null;       // anchor for Shift+click range selection in Self Promotion
    let selfDiff = null;
    let selfFilter = 'all';
    let selfSelection = new Set();
    let selfExcluded = new Set();
    let selfNotesAutomatic = true;
    let gitStatus = null;
    let promotedGitStatus = null;
    const selfSelectionStorageKey = `release-manager:self-selection:${selfEnvironment}`;

    function readSavedSelfSelection() {
        try {
            const value = JSON.parse(window.sessionStorage.getItem(selfSelectionStorageKey) || '[]');
            return new Set(Array.isArray(value) ? value.filter(path => typeof path === 'string') : []);
        } catch (_) {
            return new Set();
        }
    }

    function saveSelfSelection() {
        try {
            window.sessionStorage.setItem(selfSelectionStorageKey, JSON.stringify(Array.from(selfSelection)));
        } catch (_) {
            // Selection persistence is a convenience; browser storage can be disabled.
        }
    }

    function clearSavedSelfSelection() {
        try { window.sessionStorage.removeItem(selfSelectionStorageKey); } catch (_) { /* no-op */ }
    }

    async function init() {
        document.getElementById('rmSelfNotes')?.addEventListener('input', () => {
            selfNotesAutomatic = false;
        });
        await loadEnvironments();
        document.getElementById('rmSource')?.addEventListener('change', loadBaselines);
        await loadBaselines();
        await loadEnvPathsForm();
        await loadIgnorePatterns();
        const recovered = await recoverPendingDeploy();
        showTab(recovered ? 'wizard' : 'self');
    }

    async function recoverPendingDeploy() {
        for (const target of ['TEST', 'PROD']) {
            try {
                const response = await fetch(`/api/release-manager/lock?env=${encodeURIComponent(target)}`);
                const data = await response.json();
                if (!response.ok || !data.lock) continue;

                const lock = data.lock;
                const copied = lock.copied_paths || [];
                const removed = lock.removed_paths || [];
                const added = new Set(lock.added_paths || []);
                const removedSet = new Set(removed);
                lastDeploy = {
                    target: lock.target_env || target,
                    copied,
                    removed,
                    excluded: lock.excluded_paths || [],
                    environment_specific_paths: lock.environment_specific_paths || [],
                    validation: lock.validation || { ok: false, results: [] },
                    completeness: lock.completeness || { ok: false },
                    module_ids_touched: lock.module_ids_touched || [],
                    source_version: lock.source_version,
                    suggested_version: lock.suggested_version,
                    suggested_versions: lock.suggested_versions,
                    source_prefix: lock.source_prefix,
                    recovered: true,
                    stale: Boolean(lock.stale),
                };
                const deployed = [...copied, ...removed];
                lastDiff = {
                    source_env: lock.source_env || 'DEVA',
                    target_env: lock.target_env || target,
                    source_release: lock.source_release_version ? {
                        version: lock.source_release_version,
                        commit: lock.source_commit,
                    } : null,
                    rows: deployed.map(path => ({
                        path,
                        status: removedSet.has(path) ? 'removed' : (added.has(path) ? 'added' : 'modified'),
                    })),
                };
                const state = lock.stale ? 'stale pending' : 'pending';
                const recovery = lock.stale
                    ? 'Discard the stale lock without restoring its old staging backup, or resume finalization after verification.'
                    : 'Resume finalization or Cancel Deploy to restore the target.';
                showMessage(`Recovered ${state} deployment to ${target}. ${recovery}`, lock.stale ? 'warning' : 'success');
                return true;
            } catch (e) { /* try the next target */ }
        }
        return false;
    }

    // ── Tabs ──────────────────────────────────────────────
    function showTab(tab) {
        document.querySelectorAll('.rm-tab').forEach(t => t.classList.toggle('active', t.dataset.tab === tab));
        document.querySelectorAll('.rm-panel').forEach(p => p.classList.add('hidden'));
        const panel = document.getElementById('rmPanel' + tab.charAt(0).toUpperCase() + tab.slice(1));
        if (panel) panel.classList.remove('hidden');
        if (tab === 'wizard') refreshWizard();
        if (tab === 'self') loadGitStatus();
        if (tab === 'history') loadHistory();
    }

    // ── Messages ──────────────────────────────────────────
    function showMessage(text, kind) {
        const el = document.getElementById('rmMessage');
        if (!el) return;
        el.textContent = text;
        el.className = `rm-message rm-message-${kind}`;
        el.classList.remove('hidden');
    }
    function hideMessage() {
        const el = document.getElementById('rmMessage');
        if (el) el.classList.add('hidden');
    }
    function setButtonBusy(id, busy, workingText, idleText) {
        const button = document.getElementById(id);
        if (!button) return;
        button.disabled = busy;
        button.textContent = busy ? workingText : idleText;
    }
    function showWizardMessage(section, text, kind = 'error') {
        const id = section === 'signoff' ? 'rmSignoffMessage' : 'rmFinalizeMessage';
        const el = document.getElementById(id);
        if (!el) return;
        el.textContent = text;
        el.className = `rm-message rm-section-message rm-message-${kind}`;
        el.classList.remove('hidden');
    }
    function clearWizardMessage(section) {
        const id = section === 'signoff' ? 'rmSignoffMessage' : 'rmFinalizeMessage';
        document.getElementById(id)?.classList.add('hidden');
    }

    function completenessFailureText(complete) {
        const details = [];
        const unexpected = complete.unexpected_remaining || [];
        const missing = complete.missing_exclusions || [];
        const skipped = complete.skipped || [];
        if (unexpected.length) details.push(`Still different after deploy: ${unexpected.join(', ')}`);
        if (missing.length) details.push(`Excluded paths no longer differ: ${missing.join(', ')}`);
        if (skipped.length) {
            details.push(`Skipped: ${skipped.map(item => `${item.path || 'unknown'} (${item.reason || 'unknown reason'})`).join(', ')}`);
        }
        return details.length
            ? `Deployment completeness failed. ${details.join('. ')}. Cancel and redeploy after resolving these items.`
            : 'Deployment completeness failed. Cancel and redeploy a complete plan.';
    }

    // ── Environments ──────────────────────────────────────
    async function loadEnvironments() {
        try {
            const r = await fetch('/api/release-manager/environments');
            const d = await r.json();
            ['rmSource', 'rmTarget', 'rmHistoryEnv'].forEach(id => {
                const sel = document.getElementById(id);
                if (!sel) return;
                sel.innerHTML = '';
                (d.environments || []).forEach(env => {
                    const label = env.configured ? env.name : `${env.name} (not configured)`;
                    sel.appendChild(new Option(label, env.name));
                });
            });
            document.getElementById('rmSource').value = selfEnvironment;
            document.getElementById('rmTarget').value = 'TEST';
            document.getElementById('rmHistoryEnv').value = 'TEST';
        } catch (e) {
            showMessage('Failed to load environment list.', 'error');
        }
    }

    async function loadBaselines() {
        const source = document.getElementById('rmSource')?.value || selfEnvironment;
        const select = document.getElementById('rmSourceRelease');
        if (!select) return;
        select.innerHTML = '<option value="">Select finalized release</option>';
        try {
            const r = await fetch(`/api/release-manager/baselines?source=${encodeURIComponent(source)}`);
            const d = await r.json();
            (d.releases || []).forEach(release => {
                const date = release.released_at ? formatModified(Date.parse(release.released_at) / 1000) : '';
                select.appendChild(new Option(`v${release.version}${date ? ` - ${date}` : ''}`, release.version));
            });
            if ((d.releases || []).length) select.value = d.releases[0].version;
            if (source === selfEnvironment) populateSelfBaselines(d.releases || []);
        } catch (e) {
            showMessage('Previous promotion list could not be loaded.', 'error');
        }
    }

    function populateSelfBaselines(releases) {
        const select = document.getElementById('rmSelfSourceRelease');
        if (!select) return;
        select.innerHTML = '<option value="__full__">Full scan</option>';
        releases.forEach(release => {
            const date = release.released_at ? formatModified(Date.parse(release.released_at) / 1000) : '';
            select.appendChild(new Option(`v${release.version}${date ? ` - ${date}` : ''}`, release.version));
        });
        if (releases.length) select.value = releases[0].version;
    }

    // ── Promote / Diff ────────────────────────────────────
    async function loadDiff() {
        if (deployInProgress) return;
        const source = document.getElementById('rmSource').value;
        const target = document.getElementById('rmTarget').value;
        const releaseVersion = document.getElementById('rmSourceRelease').value;
        if (!releaseVersion) { showMessage('Select a finalized source release.', 'error'); return; }
        setButtonBusy('rmCompareBtn', true, 'Comparing...', 'Compare');
        hideMessage();
        deployInProgress = false;
        selection = new Set();
        excludedArtifacts = new Set();
        lastRangePath = null;
        updateSelectedCount();

        const body = document.getElementById('rmTableBody');
        body.innerHTML = '<tr><td colspan="6" class="rm-empty">Comparing…</td></tr>';

        try {
            const releaseArg = `&release_version=${encodeURIComponent(releaseVersion)}`;
            const r = await fetch(`/api/release-manager/diff?source=${encodeURIComponent(source)}&target=${encodeURIComponent(target)}${releaseArg}`);
            const d = await r.json();
            if (!r.ok) {
                body.innerHTML = '<tr><td colspan="6" class="rm-empty">No comparison run yet.</td></tr>';
                showMessage(d.error || 'Comparison failed.', 'error');
                document.getElementById('rmDownloadBtn').disabled = true;
                document.getElementById('rmDownloadDetailedBtn').disabled = true;
                return;
            }
            lastDiff = d;
            currentRows = d.rows || [];
            const artifactCount = currentRows.filter(row => row.is_data_or_history).length;
            const artifactBtn = document.getElementById('rmExcludeDataBtn');
            artifactBtn.classList.toggle('hidden', artifactCount === 0);
            artifactBtn.textContent = `Exclude data/history files (${artifactCount})`;
            const hint = document.getElementById('rmBaselineHint');
            hint.textContent = d.source_release
                ? `Promoting finalized v${d.source_release.version} from Git commit ${d.source_release.short_commit}. Only files in that release commit are shown.`
                : 'Choose a finalized source release to promote.';
            document.getElementById('rmDownloadBtn').disabled = currentRows.length === 0;
            document.getElementById('rmDownloadDetailedBtn').disabled = !currentRows.some(r => r.status === 'modified');
            render();
        } catch (e) {
            showMessage('Comparison failed — see console.', 'error');
        } finally {
            setButtonBusy('rmCompareBtn', false, 'Comparing...', 'Compare');
        }
    }

    function downloadDiff() {
        if (!lastDiff) return;
        const release = lastDiff.source_release?.version ? `&release_version=${encodeURIComponent(lastDiff.source_release.version)}` : '';
        const url = `/api/release-manager/diff/download?source=${encodeURIComponent(lastDiff.source_env)}&target=${encodeURIComponent(lastDiff.target_env)}${release}`;
        window.location.href = url;
    }

    function downloadDetailedDiff() {
        if (!lastDiff) return;
        const release = lastDiff.source_release?.version ? `&release_version=${encodeURIComponent(lastDiff.source_release.version)}` : '';
        const url = `/api/release-manager/diff/download-detailed?source=${encodeURIComponent(lastDiff.source_env)}&target=${encodeURIComponent(lastDiff.target_env)}${release}`;
        window.location.href = url;
    }

    function setFilter(f) {
        filter = f;
        lastRangePath = null;
        document.querySelectorAll('#rmFilters .rm-chip').forEach(c => c.classList.toggle('active', c.dataset.status === f));
        render();
    }

    function moduleOf(path) { return path.split('/')[0]; }

    function render() {
        const body = document.getElementById('rmTableBody');
        const rows = currentRows.filter(r => filter === 'all' || r.status === filter);
        if (!rows.length) {
            body.innerHTML = '<tr><td colspan="6" class="rm-empty">No differences in this filter.</td></tr>';
            return;
        }
        body.innerHTML = rows.map(r => `
            <tr>
                <td><input type="checkbox" class="rm-row-check" ${selection.has(r.path) ? 'checked' : ''}
                    ${excludedArtifacts.has(r.path) ? 'disabled title="Excluded data/history artifact"' : ''}
                    onclick="RM.toggleRow('${escapeJs(r.path)}', this.checked, event.shiftKey)"
                    title="Click to select; Shift+click to select a range"></td>
                <td class="rm-path">${escapeHtml(r.path)}</td>
                <td class="rm-module">${escapeHtml(moduleOf(r.path))}</td>
                <td><span class="rm-status rm-status-${r.status}">${r.status}</span></td>
                <td class="rm-modified">${escapeHtml(formatModified((r.source_meta || r.target_meta || {}).mtime))}</td>
                <td>${r.status === 'modified' ? `<button class="rm-link-btn" onclick="RM.viewFileDiff('${escapeJs(r.path)}')">View diff</button>` : ''}</td>
            </tr>
        `).join('');
    }

    function toggleRow(path, checked, shiftKey = false) {
        if (excludedArtifacts.has(path)) return;
        const visible = currentRows.filter(r => filter === 'all' || r.status === filter);
        const anchorIndex = visible.findIndex(r => r.path === lastRangePath);
        const currentIndex = visible.findIndex(r => r.path === path);

        if (shiftKey && anchorIndex !== -1 && currentIndex !== -1) {
            const start = Math.min(anchorIndex, currentIndex);
            const end = Math.max(anchorIndex, currentIndex);
            visible.slice(start, end + 1).forEach(row => {
                if (excludedArtifacts.has(row.path)) return;
                if (checked) selection.add(row.path); else selection.delete(row.path);
            });
            render();
        } else if (checked) {
            selection.add(path);
        } else {
            selection.delete(path);
        }
        lastRangePath = path;
        updateSelectedCount();
    }

    function toggleSelectAll(checked) {
        lastRangePath = null;
        const visible = currentRows.filter(r => filter === 'all' || r.status === filter);
        visible.forEach(r => checked && !excludedArtifacts.has(r.path) ? selection.add(r.path) : selection.delete(r.path));
        render();
        updateSelectedCount();
    }

    function excludeDataHistory() {
        lastRangePath = null;
        currentRows.filter(row => row.is_data_or_history).forEach(row => {
            excludedArtifacts.add(row.path);
            selection.delete(row.path);
        });
        render();
        updateSelectedCount();
        showMessage(`${excludedArtifacts.size} data/history artifact(s) excluded from this promotion.`, 'success');
    }

    // ── Self Promotion ───────────────────────────────────
    function setSelfStatus(id, text, state = '') {
        const element = document.getElementById(id);
        if (!element) return;
        element.className = `rm-git-status${state ? ` rm-commit-${state}` : ''}`;
        element.textContent = text;
    }

    async function loadSelfDiff() {
        setButtonBusy('rmLoadSelfDiffBtn', true, `Loading ${selfEnvironment} changes...`, `Load ${selfEnvironment} changes`);
        hideMessage();
        const baseline = document.getElementById('rmSelfSourceRelease')?.value || '__full__';
        const savedSelection = readSavedSelfSelection();
        const body = document.getElementById('rmSelfTableBody');
        body.innerHTML = `<tr><td colspan="5" class="rm-empty">Comparing ${selfEnvironment} with its current release…</td></tr>`;
        selfSelection = new Set();
        selfExcluded = new Set();
        selfNotesAutomatic = true;
        lastSelfRangePath = null;
        try {
            const r = await fetch(`/api/release-manager/self-promotion/diff?baseline=${encodeURIComponent(baseline)}`);
            const d = await r.json();
            if (!r.ok) { setSelfStatus('rmSelfReviewStatus', d.error || 'Self-promotion comparison failed.', 'error'); return; }
            selfDiff = d;
            if (d.resume_draft) {
                const available = new Set(d.rows.map(row => row.path));
                selfSelection = new Set((d.resume_draft.paths || []).filter(path => available.has(path)));
                const mode = document.querySelector(`input[name="rmSelfKind"][value="${d.resume_draft.version_mode}"]`);
                if (mode) mode.checked = true;
                if (d.resume_draft.prefix) document.getElementById('rmGitPrefix').value = d.resume_draft.prefix;
                document.getElementById('rmSelfNotes').value = d.resume_draft.notes || '';
                selfNotesAutomatic = !d.resume_draft.notes;
            } else {
                const available = new Set(d.rows.map(row => row.path));
                selfSelection = new Set(Array.from(savedSelection).filter(path => available.has(path)));
                document.getElementById('rmSelfNotes').value = '';
            }
            const artifactCount = d.rows.filter(row => row.is_data_or_history).length;
            const artifactBtn = document.getElementById('rmSelfExcludeDataBtn');
            artifactBtn.classList.toggle('hidden', artifactCount === 0);
            artifactBtn.textContent = `Exclude data/history files (${artifactCount})`;
            document.getElementById('rmSelfBaselineHint').textContent =
                `${d.environment} v${d.current_version}; ${d.full_scan ? 'full scan against' : 'showing new changes after'} v${d.baseline.version}` +
                `${d.ignored_previous_exclusions ? `; ${d.ignored_previous_exclusions} previously skipped path(s) ignored` : ''}` +
                `${d.baseline.mode === 'timestamp' ? ' (release-time fallback)' : ''}.`;
            renderSelfRows();
            updateSelfVersion();
            if (d.resume_draft) {
                setSelfStatus('rmSelfReviewStatus',
                    `Resumed committed plan ${d.resume_draft.short_head} with ${selfSelection.size} selected file(s).`, 'success');
                setSelfStatus('rmGitCommitStatus',
                    `Commit ${d.resume_draft.short_head} is ready. Continue to sign-off and Finalize.`, 'success');
            } else {
                const restored = selfSelection.size ? ` Restored ${selfSelection.size} previous selection(s) for this browser tab.` : '';
                setSelfStatus('rmSelfReviewStatus', `Loaded ${d.rows.length} change(s) for review.${restored}`, 'success');
            }
        } catch (e) { setSelfStatus('rmSelfReviewStatus', 'Self-promotion comparison failed - see console.', 'error'); }
        finally {
            setButtonBusy('rmLoadSelfDiffBtn', false, `Loading ${selfEnvironment} changes...`, `Load ${selfEnvironment} changes`);
        }
    }

    function renderSelfRows() {
        const body = document.getElementById('rmSelfTableBody');
        const rows = (selfDiff?.rows || []).filter(row => selfFilter === 'all' || row.status === selfFilter);
        if (!rows.length) {
            body.innerHTML = `<tr><td colspan="5" class="rm-empty">No ${selfEnvironment} changes detected after the current release.</td></tr>`;
        } else {
            body.innerHTML = rows.map(row => `
                <tr>
                    <td><input type="checkbox" ${selfSelection.has(row.path) ? 'checked' : ''}
                        ${selfExcluded.has(row.path) ? 'disabled' : ''}
                        onclick="RM.toggleSelfRow('${escapeJs(row.path)}', this.checked, event)"
                        title="${selfExcluded.has(row.path) ? 'Excluded from this promotion' : 'Click to select; Ctrl/Cmd+click to add or remove; Shift+click to select a range'}"></td>
                    <td class="rm-path">${escapeHtml(row.path)}</td>
                    <td class="rm-module">${escapeHtml(moduleOf(row.path))}</td>
                    <td><span class="rm-status rm-status-${row.status}">${row.status}</span></td>
                    <td class="rm-modified">${escapeHtml(formatModified((row.source_meta || row.target_meta || {}).mtime))}</td>
                </tr>`).join('');
        }
        updateSelfSelectedCount();
    }

    function setSelfFilter(value) {
        selfFilter = value;
        lastSelfRangePath = null;
        document.querySelectorAll('#rmSelfFilters .rm-chip').forEach(chip =>
            chip.classList.toggle('active', chip.dataset.status === value));
        renderSelfRows();
    }

    function toggleSelfRow(path, checked, event = {}) {
        if (selfExcluded.has(path)) return;
        const visible = (selfDiff?.rows || []).filter(row => selfFilter === 'all' || row.status === selfFilter);
        const anchorIndex = visible.findIndex(row => row.path === lastSelfRangePath);
        const currentIndex = visible.findIndex(row => row.path === path);

        if (event.shiftKey && anchorIndex !== -1 && currentIndex !== -1) {
            const start = Math.min(anchorIndex, currentIndex);
            const end = Math.max(anchorIndex, currentIndex);
            visible.slice(start, end + 1).forEach(row => {
                if (selfExcluded.has(row.path)) return;
                if (checked) selfSelection.add(row.path); else selfSelection.delete(row.path);
            });
            renderSelfRows();
        } else {
            // Checkboxes are additive by default. Keeping Ctrl/Cmd clicks on this
            // same path makes the familiar desktop multi-select gesture explicit.
            if (checked) selfSelection.add(path); else selfSelection.delete(path);
        }
        lastSelfRangePath = path;
        updateSelfSelectedCount();
    }

    function toggleSelfSelectAll(checked) {
        lastSelfRangePath = null;
        (selfDiff?.rows || []).filter(row => selfFilter === 'all' || row.status === selfFilter).forEach(row => {
            if (checked && !selfExcluded.has(row.path)) selfSelection.add(row.path);
            else selfSelection.delete(row.path);
        });
        renderSelfRows();
    }

    function excludeSelfDataHistory() {
        lastSelfRangePath = null;
        (selfDiff?.rows || []).filter(row => row.is_data_or_history).forEach(row => {
            selfExcluded.add(row.path);
            selfSelection.delete(row.path);
        });
        renderSelfRows();
        setSelfStatus('rmSelfReviewStatus', `${selfExcluded.size} ${selfEnvironment} data/history artifact(s) excluded.`, 'success');
    }

    function excludeSelfReleaseManager() {
        lastSelfRangePath = null;
        let count = 0;
        (selfDiff?.rows || []).filter(row => moduleOf(row.path) === 'release_manager').forEach(row => {
            if (!selfExcluded.has(row.path)) count += 1;
            selfExcluded.add(row.path);
            selfSelection.delete(row.path);
        });
        renderSelfRows();
        setSelfStatus('rmSelfReviewStatus', `${count} Release Manager change(s) excluded from this promotion.`, 'success');
    }

    function updateSelfSelectedCount() {
        document.getElementById('rmSelfSelectedCount').textContent = `${selfSelection.size} selected`;
        saveSelfSelection();
        if (selfNotesAutomatic) regenerateSelfNotes();
        updateSelfCommitState();
    }

    function buildSelfAutoNotes() {
        if (!selfDiff || !selfSelection.size) return '';
        const selectedRows = (selfDiff.rows || []).filter(row => selfSelection.has(row.path));
        const byModule = {};
        selectedRows.forEach(row => {
            const mod = moduleOf(row.path);
            (byModule[mod] = byModule[mod] || []).push(row);
        });
        const modules = Object.keys(byModule).sort();
        const kind = document.querySelector('input[name="rmSelfKind"]:checked')?.value || 'continue';
        const version = selfDiff.suggested_versions?.[kind] || selfDiff.current_version;
        const markers = { added: '+', removed: '-', modified: '~' };
        const header = `Self-promote ${selfEnvironment} to v${version} — ${selectedRows.length} change(s) across ${modules.length} module(s)`;
        const sections = modules.map(mod => {
            const lines = byModule[mod].slice().sort((a, b) => a.path.localeCompare(b.path)).map(row =>
                `  ${markers[row.status] || '~'} ${row.path} (${row.status || 'modified'})`);
            return `${mod}:\n${lines.join('\n')}`;
        });
        return [header, '', ...sections].join('\n');
    }

    function regenerateSelfNotes() {
        const notes = document.getElementById('rmSelfNotes');
        if (!notes) return;
        notes.value = buildSelfAutoNotes();
        selfNotesAutomatic = true;
    }

    function updateSelfCommitState() {
        const commitBtn = document.getElementById('rmGitCommitBtn');
        const finalizeBtn = document.getElementById('rmSelfFinalizeBtn');
        if (!selfDiff || !selfSelection.size) {
            if (commitBtn) commitBtn.disabled = true;
            if (finalizeBtn) finalizeBtn.disabled = true;
            setSelfStatus('rmGitCommitStatus', selfDiff
                ? 'No files selected. In Step 1, check at least one changed file to enable Commit.'
                : 'Load changes in Step 1, then select the files to commit.');
            return;
        }
        const uncommitted = new Set(selfDiff.uncommitted_paths || []);
        const selectedUncommitted = Array.from(selfSelection).filter(path => uncommitted.has(path));
        const kind = document.querySelector('input[name="rmSelfKind"]:checked').value;
        const version = selfDiff.suggested_versions[kind];
        const prefix = document.getElementById('rmGitPrefix').value;
        document.getElementById('rmGitCommitPreview').textContent = `${prefix}: v${version}`;
        commitBtn.disabled = selectedUncommitted.length === 0;
        finalizeBtn.disabled = selectedUncommitted.length !== 0;
        finalizeBtn.title = selectedUncommitted.length ? 'Commit the selected files first.' : '';
        const commitStatus = document.getElementById('rmGitCommitStatus');
        if (selectedUncommitted.length === 0 &&
                !commitStatus.classList.contains('rm-commit-success')) {
            setSelfStatus('rmGitCommitStatus',
                `No commit needed: all ${selfSelection.size} selected file(s) already match committed Git HEAD. Continue to manual verification and Finalize.`,
                'success');
        } else if (selectedUncommitted.length > 0 &&
                !commitStatus.classList.contains('rm-commit-working') &&
                !commitStatus.classList.contains('rm-commit-error')) {
            setSelfStatus('rmGitCommitStatus',
                `${selectedUncommitted.length} selected file(s) have uncommitted Git content and are ready to commit.`);
        }
    }

    function updateSelfVersion() {
        if (!selfDiff) return;
        const kind = document.querySelector('input[name="rmSelfKind"]:checked').value;
        const version = selfDiff.suggested_versions[kind];
        document.getElementById('rmSelfVersionHint').textContent =
            `Will promote ${selfEnvironment} from v${selfDiff.current_version} to v${version}.`;
        if (kind === 'bug-fix' || kind === 'feature') {
            document.getElementById('rmGitPrefix').value = kind;
        }
        if (selfNotesAutomatic) regenerateSelfNotes();
        updateSelfCommitState();
        updateGitBranchPreview();
    }

    function commitSelectedChanges() {
        if (!selfDiff || !selfSelection.size) return;
        hideMessage();
        const kind = document.querySelector('input[name="rmSelfKind"]:checked').value;
        const version = selfDiff.suggested_versions[kind];
        const prefix = document.getElementById('rmGitPrefix').value;
        const message = `${prefix}: v${version}`;
        openConfirm('Commit selected release files',
            `Commit only ${selfSelection.size} selected path(s) as "${message}". Unselected work remains untouched.`,
            message, async () => {
                closeConfirm();
                const commitBtn = document.getElementById('rmGitCommitBtn');
                const commitStatus = document.getElementById('rmGitCommitStatus');
                commitBtn.disabled = true;
                commitBtn.textContent = 'Committing...';
                commitStatus.className = 'rm-git-status rm-commit-working';
                commitStatus.textContent = `Staging ${selfSelection.size} selected file(s) and creating "${message}"...`;
                try {
                    const r = await fetch('/api/release-manager/git/commit-selected', {
                        method: 'POST', headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ paths: Array.from(selfSelection), version_mode: kind,
                            prefix, version, confirm_message: message,
                            notes: document.getElementById('rmSelfNotes').value.trim(),
                            baseline: document.getElementById('rmSelfSourceRelease')?.value || '__full__' }),
                    });
                    const d = await r.json();
                    if (!r.ok) {
                        commitStatus.className = 'rm-git-status rm-commit-error';
                        commitStatus.textContent = d.error || 'Git commit failed.';
                        return;
                    }
                    const committed = new Set(d.paths || []);
                    selfDiff.uncommitted_paths = (selfDiff.uncommitted_paths || []).filter(path => !committed.has(path));
                    updateSelfCommitState();
                    commitStatus.className = 'rm-git-status rm-commit-success';
                    commitStatus.textContent = `Commit ${d.short_head} created successfully with ${d.paths.length} selected file(s).`;
                } catch (e) {
                    commitStatus.className = 'rm-git-status rm-commit-error';
                    commitStatus.textContent = 'Git commit request failed. Check the server log and retry.';
                } finally {
                    commitBtn.textContent = 'Commit selected files';
                    updateSelfCommitState();
                }
            }, 'the exact commit message');
    }

    function finalizeSelfPromotion() {
        if (!selfDiff || !selfSelection.size) return;
        hideMessage();
        const kind = document.querySelector('input[name="rmSelfKind"]:checked').value;
        const version = selfDiff.suggested_versions[kind];
        const notes = document.getElementById('rmSelfNotes').value.trim();
        const signoff = document.getElementById('rmSelfSignoff').checked;
        if (!signoff) { setSelfStatus('rmSelfFinalizeStatus', 'Manual sign-off is required.', 'error'); return; }
        openConfirm(`Finalize ${selfEnvironment} Self Promotion`,
            `Record v${version} from ${selfSelection.size} selected change(s) and snapshot ${selfEnvironment}.`,
            selfEnvironment, async () => {
                closeConfirm();
                const selected = Array.from(selfSelection);
                const excluded = (selfDiff.rows || []).filter(row => !selfSelection.has(row.path)).map(row => row.path);
                const finalizeBtn = document.getElementById('rmSelfFinalizeBtn');
                const signoffControl = document.getElementById('rmSelfSignoff');
                finalizeBtn.disabled = true;
                signoffControl.disabled = true;
                finalizeBtn.textContent = 'Finalizing...';
                setSelfStatus('rmSelfFinalizeStatus',
                    `Finalizing ${selfEnvironment} v${version}. Please keep this page open and do not click other release actions until this finishes.`,
                    'working');
                try {
                    const r = await fetch('/api/release-manager/self-promotion/finalize', {
                        method: 'POST', headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ paths: selected, excluded_paths: excluded,
                            version_mode: kind, notes, manual_signoff: signoff,
                            baseline: document.getElementById('rmSelfSourceRelease')?.value || '__full__' }),
                    });
                    const d = await r.json();
                    if (!r.ok) { setSelfStatus('rmSelfFinalizeStatus', d.error || 'Self promotion failed.', 'error'); return; }
                    setSelfStatus('rmSelfFinalizeStatus', `Self-promoted ${selfEnvironment} to v${d.release.version}. Continue to Push.`, 'success');
                    clearSavedSelfSelection();
                    document.getElementById('rmSelfSignoff').checked = false;
                    await loadSelfDiff();
                    await loadGitStatus();
                } catch (e) { setSelfStatus('rmSelfFinalizeStatus', 'Self promotion failed - see console.', 'error'); }
                finally {
                    finalizeBtn.textContent = 'Finalize Self Promotion';
                    signoffControl.disabled = false;
                    updateSelfCommitState();
                }
            });
    }

    async function loadGitStatus() {
        setButtonBusy('rmGitRefreshBtn', true, 'Refreshing...', 'Refresh Git status');
        try {
            const r = await fetch('/api/release-manager/git/status');
            const d = await r.json();
            if (!r.ok) { setSelfStatus('rmGitStatus', d.error || 'Git status failed.', 'error'); return; }
            gitStatus = d;
            document.getElementById('rmGitStatus').textContent =
                `Committed HEAD ${d.short_head} · release v${d.version} · ${d.uncommitted_count} uncommitted file(s) excluded · ${d.remote || 'origin not configured'}`;
            document.getElementById('rmGitStatus').className = 'rm-git-status';
            document.getElementById('rmGitPushBtn').disabled = !d.remote;
            updateGitBranchPreview();
        } catch (e) { setSelfStatus('rmGitStatus', 'Git status failed - see console.', 'error'); }
        finally { setButtonBusy('rmGitRefreshBtn', false, 'Refreshing...', 'Refresh Git status'); }
    }

    function releaseBranchName(prefix, version) {
        const branchVersion = String(version).replace(/-(alpha|beta|rc)\.(\d+)$/, '-$1-$2');
        return `${prefix}/v${branchVersion}`;
    }

    function updateGitBranchPreview() {
        const prefix = document.getElementById('rmGitPrefix').value;
        if (gitStatus) document.getElementById('rmGitBranchPreview').textContent = releaseBranchName(prefix, gitStatus.version);
        updateSelfCommitState();
    }

    function pushReleaseBranch() {
        if (!gitStatus) return;
        const prefix = document.getElementById('rmGitPrefix').value;
        const branch = releaseBranchName(prefix, gitStatus.version);
        openConfirm('Push committed release to Git',
            `Create and push ${branch} from committed HEAD ${gitStatus.short_head}. ${gitStatus.uncommitted_count} uncommitted file(s) will not be included.`,
            branch, async () => {
                closeConfirm();
                const pushBtn = document.getElementById('rmGitPushBtn');
                const refreshBtn = document.getElementById('rmGitRefreshBtn');
                pushBtn.disabled = true;
                refreshBtn.disabled = true;
                pushBtn.textContent = 'Pushing...';
                setSelfStatus('rmGitStatus',
                    `Pushing ${branch} to Git. Please keep this page open and do not click other release actions until this finishes.`,
                    'working');
                try {
                    const r = await fetch('/api/release-manager/git/push', {
                        method: 'POST', headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ prefix, version: gitStatus.version, confirm_branch: branch }),
                    });
                    const d = await r.json();
                    if (!r.ok) { setSelfStatus('rmGitStatus', d.error || 'Git push failed.', 'error'); return; }
                    const note = d.reconciled ? ' Remote branch verified after the push response timed out or failed.' : '';
                    setSelfStatus('rmGitStatus', `Pushed ${d.branch} at ${d.short_head}.${note}`, 'success');
                    showRestartPrompt(selfEnvironment, 'rmSelfRestartPrompt');
                } catch (e) { setSelfStatus('rmGitStatus', 'Git push failed - see console.', 'error'); }
                finally {
                    pushBtn.textContent = 'Push committed release';
                    pushBtn.disabled = !gitStatus?.remote;
                    refreshBtn.disabled = false;
                }
            }, 'the exact branch name');
    }

    function updateSelectedCount() {
        const el = document.getElementById('rmSelectedCount');
        if (el) el.textContent = `${selection.size} selected`;
        const btn = document.getElementById('rmDeployBtn');
        if (btn) btn.disabled = deployInProgress || selection.size === 0;
    }

    // Rows eligible to be marked "ignore" are the ones actually flagged as a
    // difference — normal/blank/already-env-specific rows have nothing to fix.
    // "removed" only ever has text on the "old" (current) side, "added" only
    // ever has text on the "new" (incoming) side, "updated" has it on both.
    const IGNORABLE_CSS = new Set(['added', 'removed', 'updated']);

    function diffLineHtml(row, side) {
        if (!IGNORABLE_CSS.has(row.css) || !row.text) {
            return `<div class="rm-diff-line rm-diff-${row.css}">${escapeHtml(row.text) || '&nbsp;'}</div>`;
        }
        const idx = ignoreCandidates.push({ text: row.text, status: row.css, side }) - 1;
        return `<div class="rm-diff-line rm-diff-${row.css} rm-diff-line-checkable">
            <input type="checkbox" class="rm-diff-line-check" data-idx="${idx}" data-status="${row.css}" onclick="RM.toggleIgnoreCandidate(${idx}, this.checked)">
            <span>${escapeHtml(row.text)}</span>
        </div>`;
    }

    // Per-column "select all of this category" checkboxes — added/removed
    // only ever appear on one side, "updated" (Modified) appears on both,
    // so it gets offered in both column headers.
    function groupCheckboxesHtml(side, statuses) {
        return `<span class="rm-diff-col-header-groups">${statuses.map(([status, label]) => `
            <label><input type="checkbox" onclick="RM.toggleIgnoreGroup('${side}', '${status}', this.checked)"> All ${label}</label>
        `).join('')}</span>`;
    }

    async function viewFileDiff(path) {
        if (!lastDiff) return;
        currentDiffPath = path;
        ignoreCandidates = [];
        ignoreSelection = new Set();
        document.getElementById('rmDiffModalTitle').textContent = path;
        const pane = document.getElementById('rmContentDiff');
        pane.innerHTML = '<div class="rm-empty">Loading…</div>';
        document.getElementById('rmDiffModal').classList.remove('hidden');
        try {
            const r = await fetch(`/api/release-manager/file-diff?source=${encodeURIComponent(lastDiff.source_env)}&target=${encodeURIComponent(lastDiff.target_env)}&path=${encodeURIComponent(path)}`);
            const d = await r.json();
            if (!d.available) {
                pane.innerHTML = `<div class="rm-empty">${escapeHtml(d.reason || 'Diff unavailable')}</div>`;
                return;
            }
            const hasEnvSpecific = d.old_rows.some(r => r.css === 'env-specific') || d.new_rows.some(r => r.css === 'env-specific');
            pane.innerHTML = `
                ${hasEnvSpecific ? '<div class="rm-diff-legend">Grey italic lines are environment-specific (port/host binding, ENV flag) — deploying this file keeps the target\'s own value for those lines regardless of what\'s shown here.</div>' : ''}
                <div class="rm-diff-ignore-bar">
                    <label><input type="checkbox" id="rmIgnoreSelectAll" onclick="RM.toggleIgnoreSelectAll(this.checked)"> Select all</label>
                    <span id="rmIgnoreSelectedCount">0 line(s) selected</span>
                    <button class="rm-btn" id="rmIgnoreSelectedBtn" disabled onclick="RM.ignoreSelectedLines()">Mark selected lines as environment-specific</button>
                </div>
                <div class="rm-content-diff-cols">
                    <div class="rm-diff-col" data-side="old">
                        <div class="rm-diff-col-header">
                            <span>${escapeHtml(lastDiff.target_env)} (current)</span>
                            ${groupCheckboxesHtml('old', [['removed', 'Removed'], ['updated', 'Modified']])}
                        </div>
                        <div class="rm-diff-col-body" id="rmDiffBodyOld">${d.old_rows.map(row => diffLineHtml(row, 'old')).join('')}</div>
                    </div>
                    <div class="rm-diff-col" data-side="new">
                        <div class="rm-diff-col-header">
                            <span>${escapeHtml(lastDiff.source_env)} (incoming)</span>
                            ${groupCheckboxesHtml('new', [['added', 'Added'], ['updated', 'Modified']])}
                        </div>
                        <div class="rm-diff-col-body" id="rmDiffBodyNew">${d.new_rows.map(row => diffLineHtml(row, 'new')).join('')}</div>
                    </div>
                </div>
            `;
            attachDiffScrollSync();
        } catch (e) {
            pane.innerHTML = '<div class="rm-empty">Failed to load diff.</div>';
        }
    }
    function closeFileDiff() { document.getElementById('rmDiffModal').classList.add('hidden'); }

    // The two columns are now independently scrolling boxes (see
    // release_manager.css's .rm-diff-col-body comment for why), so their
    // row-for-row alignment only holds if scrolling one moves the other by
    // the same amount — horizontal scroll stays independent per column on
    // purpose (each side can have differently-long lines).
    function attachDiffScrollSync() {
        const oldBody = document.getElementById('rmDiffBodyOld');
        const newBody = document.getElementById('rmDiffBodyNew');
        if (!oldBody || !newBody) return;
        let syncing = false;
        function mirror(src, dst) {
            if (syncing) return;
            syncing = true;
            dst.scrollTop = src.scrollTop;
            syncing = false;
        }
        oldBody.addEventListener('scroll', () => mirror(oldBody, newBody));
        newBody.addEventListener('scroll', () => mirror(newBody, oldBody));
    }

    function updateIgnoreSelectedUi() {
        document.getElementById('rmIgnoreSelectedCount').textContent = `${ignoreSelection.size} line(s) selected`;
        document.getElementById('rmIgnoreSelectedBtn').disabled = ignoreSelection.size === 0;
        const allBox = document.getElementById('rmIgnoreSelectAll');
        if (allBox) allBox.checked = ignoreCandidates.length > 0 && ignoreSelection.size === ignoreCandidates.length;
    }

    function toggleIgnoreCandidate(idx, checked) {
        if (checked) ignoreSelection.add(idx); else ignoreSelection.delete(idx);
        updateIgnoreSelectedUi();
    }

    // Bulk-selects (or deselects) every checkbox for one status within one
    // column (e.g. "All Added" in the incoming column) — lets an admin pick
    // up every line in that category by default, then individually uncheck
    // whichever ones turn out to need a real review instead of an ignore.
    function toggleIgnoreGroup(side, status, checked) {
        document.querySelectorAll(`.rm-diff-col[data-side="${side}"] .rm-diff-line-check[data-status="${status}"]`).forEach(cb => {
            cb.checked = checked;
            const idx = parseInt(cb.dataset.idx, 10);
            if (checked) ignoreSelection.add(idx); else ignoreSelection.delete(idx);
        });
        updateIgnoreSelectedUi();
    }

    function toggleIgnoreSelectAll(checked) {
        document.querySelectorAll('.rm-diff-line-check').forEach(cb => { cb.checked = checked; });
        ignoreSelection = checked ? new Set(ignoreCandidates.map((_, i) => i)) : new Set();
        updateIgnoreSelectedUi();
    }

    async function ignoreSelectedLines() {
        if (!ignoreSelection.size || !currentDiffPath) return;
        setButtonBusy('rmIgnoreSelectedBtn', true, 'Saving...', 'Mark selected lines as environment-specific');
        const lines = Array.from(ignoreSelection).map(i => ignoreCandidates[i].text).filter(t => t);
        try {
            for (const line_text of lines) {
                const r = await fetch('/api/release-manager/settings/ignore-patterns', {
                    method: 'POST', headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ path: currentDiffPath, line_text }),
                });
                if (!r.ok) { const d = await r.json(); showMessage(d.error || 'Failed to save ignore rule.', 'error'); return; }
            }
            showMessage(`${lines.length} line pattern(s) marked as environment-specific.`, 'success');
            viewFileDiff(currentDiffPath);
        } catch (e) {
            showMessage('Failed to save ignore rule(s) — see console.', 'error');
        } finally {
            setButtonBusy('rmIgnoreSelectedBtn', false, 'Saving...', 'Mark selected lines as environment-specific');
            updateIgnoreSelectedUi();
        }
    }

    // ── Deploy ────────────────────────────────────────────
    function _onDeployResult(d) {
        lastDeploy = { target: lastDiff.target_env, ...d };
        const changed = d.copied.length + (d.removed || []).length;
        showMessage(`Deployed ${changed} change(s) to ${lastDiff.target_env} — continue in the Release Wizard tab.`, 'success');
        showTab('wizard');
    }

    // requirements.txt-involving deploys run as a background job (pip
    // install can take a while) — poll job status and stream its `steps`
    function pollDeployJob(jobId) {
        const progress = document.getElementById('rmDeployProgress');
        const log = document.getElementById('rmDeployProgressLog');
        progress.classList.remove('hidden');
        log.innerHTML = '';

        return new Promise(resolve => {
            const timer = setInterval(async () => {
                let job;
                try {
                    const r = await fetch(`/api/release-manager/deploy/job/${jobId}`);
                    job = await r.json();
                } catch (e) { return; }

                const existing = log.querySelectorAll('li').length;
                (job.steps || []).slice(existing).forEach(s => {
                    const li = document.createElement('li');
                    li.textContent = s;
                    log.appendChild(li);
                });

                if (job.status === 'done' || job.status === 'error') {
                    clearInterval(timer);
                    if (job.status === 'error') {
                        deployInProgress = false;
                        updateSelectedCount();
                        showMessage(job.error || 'Deploy failed.', 'error');
                    } else {
                        _onDeployResult(job.result);
                    }
                    resolve();
                }
            }, 1200);
        });
    }

    function deploy() {
        if (!selection.size || !lastDiff) return;
        const excludedCount = currentRows.length - selection.size;
        openConfirm(
            'Confirm Deploy',
            `${selection.size} change(s) will be deployed from ${lastDiff.source_env} to ${lastDiff.target_env}; ` +
            `${excludedCount} change(s) will be explicitly excluded. The target stays locked pending Finalize.`,
            lastDiff.target_env,
            async () => {
                closeConfirm();
                deployInProgress = true;
                updateSelectedCount();
                showMessage('Deploying…', 'info');
                try {
                    const r = await fetch('/api/release-manager/deploy', {
                        method: 'POST', headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            source: lastDiff.source_env,
                            target: lastDiff.target_env,
                            paths: Array.from(selection),
                            excluded_paths: [
                                ...currentRows.filter(row => !selection.has(row.path)).map(row => row.path),
                                ...(lastDiff.baseline_excluded_paths || []),
                            ],
                            release_version: lastDiff.source_release?.version || null,
                        }),
                    });
                    const d = await r.json();
                    if (!r.ok) {
                        deployInProgress = false;
                        updateSelectedCount();
                        showMessage(d.error || 'Deploy failed.', 'error');
                        return;
                    }
                    if (d.job_id) { await pollDeployJob(d.job_id); return; }
                    _onDeployResult(d);
                } catch (e) {
                    deployInProgress = false;
                    updateSelectedCount();
                    showMessage('Deploy failed — see console.', 'error');
                }
            }
        );
    }

    async function refreshWizard() {
        const list = document.getElementById('rmDeployedList');
        const valList = document.getElementById('rmValidationList');
        const lockStatus = document.getElementById('rmLockStatus');
        const cancelBtn = document.getElementById('rmCancelDeployBtn');

        if (!lastDeploy) {
            cancelBtn.textContent = 'Cancel Deploy';
            list.innerHTML = '<li class="rm-empty">Nothing deployed yet — deploy from the Promote tab first.</li>';
            valList.innerHTML = '';
            lockStatus.innerHTML = '';
            clearWizardMessage('signoff');
            clearWizardMessage('finalize');
            return;
        }

        cancelBtn.textContent = lastDeploy.stale ? 'Discard Stale Lock' : 'Cancel Deploy';

        const deployed = [
            ...lastDeploy.copied.map(p => `Copied: ${p}`),
            ...(lastDeploy.removed || []).map(p => `Removed: ${p}`),
        ];
        list.innerHTML = deployed.map(p => `<li>${escapeHtml(p)}</li>`).join('') || '<li class="rm-empty">Nothing deployed.</li>';
        if ((lastDeploy.excluded || []).length) {
            list.innerHTML += `<li class="rm-empty">Explicitly excluded: ${lastDeploy.excluded.map(escapeHtml).join(', ')}</li>`;
        }
        if ((lastDeploy.environment_specific_paths || []).length) {
            list.innerHTML += `<li class="rm-empty">Target settings preserved in: ${lastDeploy.environment_specific_paths.map(escapeHtml).join(', ')}</li>`;
        }
        valList.innerHTML = (lastDeploy.validation.results || []).map(v => `
            <li class="rm-val-${v.ok ? 'ok' : 'fail'}">${v.ok ? '✓' : '✗'} ${escapeHtml(v.path)}${v.error ? ` — ${escapeHtml(v.error)}` : ''}</li>
        `).join('');
        const complete = lastDeploy.completeness || {};
        valList.innerHTML += `<li class="rm-val-${complete.ok ? 'ok' : 'fail'}">${complete.ok ? '✓' : '✗'} Deployment completeness</li>`;
        if (!complete.ok) {
            (complete.unexpected_remaining || []).forEach(path => {
                valList.innerHTML += `<li class="rm-val-fail">Still different after deploy: ${escapeHtml(path)}</li>`;
            });
            (complete.missing_exclusions || []).forEach(path => {
                valList.innerHTML += `<li class="rm-val-fail">Excluded path no longer differs: ${escapeHtml(path)}</li>`;
            });
            (complete.skipped || []).forEach(item => {
                valList.innerHTML += `<li class="rm-val-fail">Skipped: ${escapeHtml(item.path || 'unknown')} — ${escapeHtml(item.reason || 'unknown reason')}</li>`;
            });
            showWizardMessage('finalize', completenessFailureText(complete));
        } else {
            clearWizardMessage('finalize');
        }

        try {
            const r = await fetch(`/api/release-manager/lock?env=${encodeURIComponent(lastDeploy.target)}`);
            const d = await r.json();
            if (d.lock) {
                const recovered = d.lock.stale ? ' (recovered after interruption)' : '';
                lockStatus.innerHTML = `<span class="rm-lock-badge">🔒 Locked by ${escapeHtml(d.lock.holder)} — ${escapeHtml(lastDeploy.target)} pending finalize${recovered}</span>`;
            } else {
                lockStatus.innerHTML = '';
            }
        } catch (e) { /* non-fatal */ }

        document.getElementById('rmCurrentVersionHint').textContent =
            `Current version on ${lastDeploy.target}: fetching…`;
        lastIsFirstRelease = false;
        try {
            const r = await fetch(`/api/release-manager/version/current?env=${encodeURIComponent(lastDeploy.target)}`);
            const d = await r.json();
            const proposed = lastDeploy.suggested_version ? `; automatic promotion: v${lastDeploy.suggested_version}` : '';
            document.getElementById('rmCurrentVersionHint').textContent = `Current version on ${lastDeploy.target}: v${d.platform_version}${proposed}`;
            const sourceVersion = lastDeploy.source_version ? `v${lastDeploy.source_version}` : 'selected release';
            const targetVersion = lastDeploy.suggested_version ? `v${lastDeploy.suggested_version}` : 'calculated target version';
            document.getElementById('rmPromotionVersionHint').textContent =
                `${lastDiff ? lastDiff.source_env : 'Source'} ${sourceVersion} -> ${lastDeploy.target} ${targetVersion}`;
            populatePromotionTargetVersions(d.platform_version);
            lastIsFirstRelease = !d.released_at;
        } catch (e) { /* non-fatal */ }

        const notes = document.getElementById('rmReleaseNotes');
        if (!notes.value) notes.value = buildAutoNotes();
    }

    // Builds release notes from the last compare's per-file status
    // (added/modified/removed), grouped by module — this is what actually
    // shipped in this deploy, not just a flat file list. When the target has
    // no release history yet (lastIsFirstRelease), phrases it as an initial
    // release rather than implying a prior version was promoted over.
    function buildAutoNotes() {
        if (!lastDeploy || (!lastDeploy.copied.length && !(lastDeploy.removed || []).length)) return '';
        const statusByPath = {};
        (lastDiff && lastDiff.rows || []).forEach(r => { statusByPath[r.path] = r.status; });

        const byModule = {};
        [...lastDeploy.copied, ...(lastDeploy.removed || [])].forEach(p => {
            const mod = moduleOf(p);
            (byModule[mod] = byModule[mod] || []).push(p);
        });
        const modules = Object.keys(byModule).sort();

        const markers = { added: '+', removed: '-', modified: '~' };
        const header = lastIsFirstRelease
            ? `Initial release on ${lastDeploy.target} — ${lastDeploy.copied.length + (lastDeploy.removed || []).length} change(s) across ${modules.length} module(s)`
            : `Promoted ${lastDiff ? lastDiff.source_env : '?'} -> ${lastDeploy.target} — ` +
              `${lastDeploy.copied.length + (lastDeploy.removed || []).length} change(s) across ${modules.length} module(s)`;
        const sections = modules.map(mod => {
            const lines = byModule[mod].slice().sort().map(p => {
                const status = statusByPath[p] || 'modified';
                return `  ${markers[status] || '~'} ${p} (${status})`;
            });
            return `${mod}:\n${lines.join('\n')}`;
        });
        return [header, '', ...sections].join('\n');
    }

    function regenerateNotes() {
        if (!lastDeploy) { showWizardMessage('finalize', 'Nothing deployed yet — deploy from the Promote tab first.'); return; }
        document.getElementById('rmReleaseNotes').value = buildAutoNotes();
    }

    function onVersionTypeChange() {
        populatePromotionTargetVersions();
    }

    function populatePromotionTargetVersions() {
        const select = document.getElementById('rmPromotionTargetVersion');
        if (!select || !lastDeploy?.source_version) return;
        const type = document.querySelector('input[name="rmVersionType"]:checked').value;
        const suggestions = lastDeploy.suggested_versions || { promoted: lastDeploy.suggested_version };
        const suggested = suggestions[type] || lastDeploy.suggested_version;
        const core = suggested.split('-')[0];
        const options = [suggested];
        if (lastDeploy.target === 'TEST') {
            const match = suggested.match(/-beta\.(\d+)$/);
            const next = match ? Number(match[1]) : 1;
            for (let number = next + 1; number <= next + 2; number += 1) {
                options.push(`${core}-beta.${number}`);
            }
        } else if (lastDeploy.target === 'DEVA') {
            const match = suggested.match(/-alpha\.(\d+)$/);
            const next = match ? Number(match[1]) : 1;
            options.push(`${core}-alpha.${next + 1}`);
        }
        select.innerHTML = '';
        [...new Set(options)].forEach((candidate, index) => {
            select.appendChild(new Option(`v${candidate}${index === 0 ? ' (recommended)' : ''}`, candidate));
        });
        select.value = suggested;
        const feature = suggestions.feature || '';
        const bugfix = suggestions.bugfix || '';
        document.getElementById('rmFeatureVersionLabel').textContent = feature ? `(feature/v${feature})` : '';
        document.getElementById('rmBugfixVersionLabel').textContent = bugfix ? `(bug-fix/v${bugfix})` : '';
        onPromotionTargetVersionChange();
    }

    function onPromotionTargetVersionChange() {
        if (!lastDeploy) return;
        const selected = document.getElementById('rmPromotionTargetVersion').value;
        const sourceVersion = lastDeploy.source_version ? `v${lastDeploy.source_version}` : 'selected release';
        document.getElementById('rmPromotionVersionHint').textContent =
            `${lastDiff ? lastDiff.source_env : 'Source'} ${sourceVersion} -> ${lastDeploy.target} v${selected}`;
        const type = document.querySelector('input[name="rmVersionType"]:checked').value;
        const prefix = type === 'feature' ? 'feature' : (type === 'bugfix' ? 'bug-fix' : (lastDeploy.source_prefix || 'bug-fix'));
        document.getElementById('rmPromotedBranchPreview').textContent = `${prefix}/v${selected}`;
    }

    function cancelDeploy() {
        if (!lastDeploy) return;
        const stale = Boolean(lastDeploy.stale);
        const title = stale ? 'Discard Stale Lock' : 'Cancel Deploy';
        const prompt = stale
            ? `This releases ${lastDeploy.target}'s expired deployment lock without restoring the old staging backup. Current target files will not be changed.`
            : `This restores ${lastDeploy.target}'s pre-deploy files and releases the lock.`;
        openConfirm(title, prompt,
            lastDeploy.target, async () => {
                closeConfirm();
                const cancelBtn = document.getElementById('rmCancelDeployBtn');
                cancelBtn.disabled = true;
                cancelBtn.textContent = stale ? 'Discarding...' : 'Cancelling...';
                try {
                    const endpoint = stale
                        ? '/api/release-manager/lock/discard-stale'
                        : '/api/release-manager/cancel';
                    const r = await fetch(endpoint, {
                        method: 'POST', headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ target: lastDeploy.target }),
                    });
                    const d = await r.json();
                    if (!r.ok) { showWizardMessage('finalize', d.error || `${title} failed.`); return; }
                    deployInProgress = false;
                    lastDeploy = null;
                    showMessage(stale
                        ? 'Stale deployment lock discarded; target files were not changed.'
                        : 'Deploy cancelled — target restored.', 'success');
                    refreshWizard();
                } catch (e) { showWizardMessage('finalize', `${title} failed — see console.`); }
                finally {
                    if (lastDeploy) {
                        cancelBtn.disabled = false;
                        cancelBtn.textContent = title;
                    }
                }
            });
    }

    // Finalize is a single synchronous backend call (bump version -> full
    // snapshot -> append history) with no server-sent progress events, so
    // these steps are a timed approximation to give feedback on a call that
    // can take a while (the snapshot copies the whole target codebase) —
    // "snapshot" simply stays active for however long the fetch takes.
    const FINALIZE_STEPS = ['version', 'snapshot', 'history'];

    function setFinalizeStep(step, state) {
        const li = document.querySelector(`#rmProgressSteps .rm-step[data-step="${step}"]`);
        if (li) li.className = state ? `rm-step ${state}` : 'rm-step';
    }

    async function finalize() {
        if (!lastDeploy) return;
        const versionType = document.querySelector('input[name="rmVersionType"]:checked').value;
        const selectedPromotedVersion = document.getElementById('rmPromotionTargetVersion').value;
        const requestVersionType = versionType === 'promoted' && selectedPromotedVersion === lastDeploy.suggested_version
            ? 'promoted' : 'feature';
        const requestVersion = selectedPromotedVersion;
        const notes = document.getElementById('rmReleaseNotes').value.trim();
        const signoff = document.getElementById('rmManualSignoff').checked;
        const branchPrefix = versionType === 'feature' ? 'feature'
            : (versionType === 'bugfix' ? 'bug-fix' : (lastDeploy.source_prefix || 'bug-fix'));

        clearWizardMessage('finalize');
        if (!signoff) {
            showWizardMessage('signoff', 'Manual sign-off checkbox is required before finalizing.');
            document.getElementById('rmManualSignoff').focus();
            return;
        }
        clearWizardMessage('signoff');
        const proposedVersion = `v${selectedPromotedVersion}`;
        openConfirm('Finalize Release', `Finalize ${lastDeploy.target} as ${proposedVersion}. This takes a permanent, immutable snapshot and records the release history.`,
            lastDeploy.target, async () => {
                closeConfirm();
                const progress = document.getElementById('rmFinalizeProgress');
                const finalizeBtn = document.getElementById('rmFinalizeBtn');
                const cancelBtn = document.getElementById('rmCancelDeployBtn');

                hideMessage();
                FINALIZE_STEPS.forEach(s => setFinalizeStep(s, ''));
                progress.classList.remove('hidden');
                finalizeBtn.disabled = true;
                cancelBtn.disabled = true;
                setFinalizeStep('version', 'active');
                const toSnapshot = setTimeout(() => {
                    setFinalizeStep('version', 'done');
                    setFinalizeStep('snapshot', 'active');
                }, 450);

                try {
                    const r = await fetch('/api/release-manager/finalize', {
                        method: 'POST', headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            target: lastDeploy.target,
                            version_type: requestVersionType,
                            version: requestVersion,
                            notes,
                            manual_signoff: signoff,
                        }),
                    });
                    clearTimeout(toSnapshot);
                    setFinalizeStep('version', 'done');
                    setFinalizeStep('snapshot', 'done');
                    setFinalizeStep('history', 'active');
                    const d = await r.json();
                    if (!r.ok) {
                        setFinalizeStep('history', 'error');
                        showWizardMessage('finalize', d.error || 'Finalize failed.');
                        return;
                    }
                    setFinalizeStep('history', 'done');
                    const finalizedTarget = lastDeploy.target;
                    promotedGitStatus = {
                        target: finalizedTarget,
                        version: d.release.version,
                        prefix: branchPrefix,
                    };
                    updatePromotedGitStatus();
                    showMessage(`Released v${d.release.version} on ${finalizedTarget}. Continue to Push.`, 'success');
                    showRestartPrompt(finalizedTarget);
                    deployInProgress = false;
                    lastDeploy = null;
                    document.getElementById('rmReleaseNotes').value = '';
                    document.getElementById('rmManualSignoff').checked = false;
                    refreshWizard();
                } catch (e) {
                    clearTimeout(toSnapshot);
                    setFinalizeStep('snapshot', 'error');
                    showWizardMessage('finalize', 'Finalize failed — see console.');
                } finally {
                    finalizeBtn.disabled = false;
                    cancelBtn.disabled = false;
                    setTimeout(() => progress.classList.add('hidden'), 1200);
                }
            });
    }

    function updatePromotedGitStatus() {
        const status = document.getElementById('rmPromotedGitStatus');
        const preview = document.getElementById('rmPromotedBranchPreview');
        const button = document.getElementById('rmPromotedGitPushBtn');
        if (!promotedGitStatus) {
            status.textContent = 'Finalize a release to enable Git push.';
            preview.textContent = '';
            button.disabled = true;
            return;
        }
        const branch = releaseBranchName(promotedGitStatus.prefix, promotedGitStatus.version);
        status.textContent = `Finalized ${promotedGitStatus.target} v${promotedGitStatus.version} is ready to push.`;
        preview.textContent = branch;
        button.disabled = false;
    }

    function pushPromotedReleaseBranch() {
        if (!promotedGitStatus) return;
        const { target, prefix, version } = promotedGitStatus;
        const branch = releaseBranchName(prefix, version);
        openConfirm('Push finalized release to Git',
            `Push ${branch} to ${target} origin.`, branch, async () => {
                closeConfirm();
                const pushBtn = document.getElementById('rmPromotedGitPushBtn');
                let pushed = false;
                pushBtn.disabled = true;
                pushBtn.textContent = `Pushing to ${target}...`;
                setSelfStatus('rmPromotedGitStatus',
                    `Pushing ${branch} to ${target} origin. Please keep this page open and do not click other release actions until this finishes.`,
                    'working');
                try {
                    const r = await fetch('/api/release-manager/git/push-promoted', {
                        method: 'POST', headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ target, prefix, version }),
                    });
                    const d = await r.json();
                    if (!r.ok) { setSelfStatus('rmPromotedGitStatus', d.error || 'Git push failed.', 'error'); return; }
                    const validation = d.remote_validated ? ' Online branch verified.' : '';
                    const reconciliation = d.reconciled ? ' The remote result was recovered after the push response failed or timed out.' : '';
                    setSelfStatus('rmPromotedGitStatus', `Pushed ${d.branch} at ${d.short_commit}.${validation}${reconciliation}`, 'success');
                    pushed = true;
                } catch (e) { setSelfStatus('rmPromotedGitStatus', 'Git push failed - see console.', 'error'); }
                finally {
                    pushBtn.textContent = 'Push finalized release';
                    pushBtn.disabled = pushed;
                }
            }, 'the exact branch name');
    }

    // The separate launcher tool this proxies through (see
    // release_manager_routes.py's LAUNCHER_ENV_KEYS) manages the deployed
    // DEVA/DEVB/TEST/PROD environments.
    const RESTARTABLE_ENVS = ['DEV', 'DEVA', 'DEVB', 'TEST', 'PROD'];

    function showRestartPrompt(target, elementId = 'rmRestartPrompt') {
        const el = document.getElementById(elementId);
        const text = `<span>Restart ${escapeHtml(target)} for changes to take effect.</span>`;
        el.innerHTML = RESTARTABLE_ENVS.includes(target)
            ? `${text}<button class="rm-btn rm-btn-primary" onclick="RM.restartEnv('${escapeJs(target)}')">Restart ${escapeHtml(target)} now</button>`
            : text;
        el.classList.remove('hidden');
    }

    function setRestartStatus(target, text, kind) {
        const promptId = target === selfEnvironment ? 'rmSelfRestartPrompt' : 'rmRestartPrompt';
        const prompt = document.getElementById(promptId);
        if (!prompt) return;
        prompt.textContent = text;
        prompt.className = `rm-restart-prompt rm-message-${kind}`;
    }

    const restartDelay = ms => new Promise(resolve => setTimeout(resolve, ms));

    async function waitForRestart(target, requireOffline) {
        let sawOffline = !requireOffline;
        for (let attempt = 0; attempt < 60; attempt++) {
            await restartDelay(1500);
            try {
                const r = await fetch(`/api/release-manager/restart/status?target=${encodeURIComponent(target)}`, {
                    cache: 'no-store',
                });
                const d = await r.json();
                if (!r.ok || !d.running) {
                    sawOffline = true;
                    continue;
                }
                if (sawOffline) return true;
            } catch (e) {
                // Expected while DEVA is stopping the server serving this page.
                sawOffline = true;
            }
        }
        return false;
    }

    async function restartEnv(target) {
        setRestartStatus(target, `${target} restart requested. Waiting for it to come back online...`, 'info');
        let responseReceived = false;
        try {
            const r = await fetch('/api/release-manager/restart', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ target }),
            });
            responseReceived = true;
            const d = await r.json().catch(() => ({}));
            if (!r.ok) { setRestartStatus(target, d.error || 'Restart failed — restart manually.', 'error'); return; }
        } catch (e) {
            // Restarting DEVA terminates this request before it can return. Verify
            // the actual environment state instead of treating that as failure.
        }
        const restarted = await waitForRestart(target, !responseReceived);
        if (restarted) {
            setRestartStatus(target, `${target} restarted successfully and is back online.`, 'success');
        } else {
            setRestartStatus(target, `${target} restart was initiated, but it did not come back online within 90 seconds. Check the launcher log.`, 'error');
        }
    }

    // ── Version History ───────────────────────────────────
    async function loadHistory() {
        const env = document.getElementById('rmHistoryEnv').value;
        const body = document.getElementById('rmHistoryBody');
        body.innerHTML = '<tr><td colspan="7" class="rm-empty">Loading…</td></tr>';
        try {
            const r = await fetch(`/api/release-manager/version/history?env=${encodeURIComponent(env)}`);
            const d = await r.json();
            const history = (d.history || []).slice().reverse();
            if (!history.length) {
                body.innerHTML = '<tr><td colspan="7" class="rm-empty">No releases recorded yet.</td></tr>';
                return;
            }
            body.innerHTML = history.map(h => `
                <tr>
                    <td>v${escapeHtml(h.version)}</td>
                    <td>${escapeHtml(h.released_at || '')}</td>
                    <td>${escapeHtml(h.released_by || '')}</td>
                    <td>${escapeHtml(h.action || 'release')}</td>
                    <td>${(h.modules_changed || []).map(m => `<span class="rm-mod-chip">${escapeHtml(m.module_id)} v${escapeHtml(m.version)}</span>`).join(' ')}</td>
                    <td class="rm-notes-cell">${escapeHtml(h.notes || '')}</td>
                    <td>
                        ${h.action === 'release' ? `<button class="rm-link-btn" onclick="RM.pushHistoryRelease('${escapeJs(env)}','${escapeJs(h.version)}','${escapeJs(h.source_prefix || '')}')">Push branch</button>` : ''}
                        ${h.action === 'release' && h.backup_ref ? `<button class="rm-link-btn" onclick="RM.openSelectiveRestore('${escapeJs(env)}','${escapeJs(h.version)}')">Restore files</button>` : ''}
                        ${h.action === 'release' && h.backup_ref ? `<button class="rm-link-btn" onclick="RM.rollback('${escapeJs(env)}','${escapeJs(h.version)}')">Restore this version</button>` : ''}
                    </td>
                </tr>
            `).join('');
        } catch (e) {
            body.innerHTML = '<tr><td colspan="7" class="rm-empty">Failed to load history.</td></tr>';
        }
    }

    function rollback(env, version) {
        openConfirm('Confirm Rollback', `${env} will be restored to v${version}. A snapshot of its current state is taken first.`,
            env, async () => {
                closeConfirm();
                showMessage('Rolling back…', 'info');
                try {
                    const r = await fetch('/api/release-manager/rollback', {
                        method: 'POST', headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ target: env, version }),
                    });
                    const d = await r.json();
                    if (!r.ok) { showMessage(d.error || 'Rollback failed.', 'error'); return; }
                    showMessage(`Rolled back ${env} to v${version} (${d.restored_count} files restored).`, 'success');
                    loadHistory();
                } catch (e) { showMessage('Rollback failed — see console.', 'error'); }
            });
    }

    let selectiveRestore = { env: '', version: '', files: [], selected: new Set(), lastPath: null };

    async function openSelectiveRestore(env, version) {
        selectiveRestore = { env, version, files: [], selected: new Set(), lastPath: null };
        document.getElementById('rmSelectiveRestoreTitle').textContent = `Restore files from ${env} v${version}`;
        document.getElementById('rmSelectiveRestoreSearch').value = '';
        document.getElementById('rmSelectiveRestoreStatus').value = 'actionable';
        document.getElementById('rmSelectiveRestoreDiskAge').value = 'all';
        document.getElementById('rmSelectiveRestoreSource').innerHTML = '<option value="all">All change sources</option>';
        document.getElementById('rmSelectiveRestoreFiles').innerHTML = '<div class="rm-empty">Loading snapshot…</div>';
        document.getElementById('rmSelectiveRestoreModal').classList.remove('hidden');
        try {
            const r = await fetch(`/api/release-manager/snapshot-files?target=${encodeURIComponent(env)}&version=${encodeURIComponent(version)}`);
            const d = await r.json();
            if (!r.ok) throw new Error(d.error || 'Could not load snapshot files.');
            selectiveRestore.files = d.files || [];
            const sources = [...new Set(selectiveRestore.files.map(file => file.change_source).filter(Boolean))].sort();
            document.getElementById('rmSelectiveRestoreSource').innerHTML = '<option value="all">All change sources</option>'
                + sources.map(source => `<option value="${escapeHtml(source)}">${escapeHtml(source)}</option>`).join('');
            renderSelectiveRestore();
        } catch (e) {
            document.getElementById('rmSelectiveRestoreFiles').innerHTML = `<div class="rm-empty">${escapeHtml(e.message)}</div>`;
        }
    }

    function closeSelectiveRestore() {
        document.getElementById('rmSelectiveRestoreModal').classList.add('hidden');
    }

    function visibleSelectiveRestoreFiles() {
        const query = document.getElementById('rmSelectiveRestoreSearch').value.trim().toLowerCase();
        const status = document.getElementById('rmSelectiveRestoreStatus').value;
        const source = document.getElementById('rmSelectiveRestoreSource').value;
        const diskAge = document.getElementById('rmSelectiveRestoreDiskAge').value;
        const now = Date.now();
        return selectiveRestore.files.filter(file => {
            const searchable = [file.path, file.change_source, file.change_version, file.change_date,
                file.disk_modified_at, file.disk_change_source, file.disk_change_version].join(' ').toLowerCase();
            const matchesPath = !query || searchable.includes(query);
            const matchesStatus = status === 'all'
                || (status === 'actionable' && file.status !== 'same')
                || file.status === status;
            const matchesSource = source === 'all' || file.change_source === source;
            const diskTime = file.disk_modified_at ? Date.parse(file.disk_modified_at) : NaN;
            const ageDays = Number.isNaN(diskTime) ? null : (now - diskTime) / 86400000;
            const matchesDiskAge = diskAge === 'all'
                || (diskAge === 'older' && ageDays !== null && ageDays > 30)
                || (diskAge !== 'older' && ageDays !== null && ageDays <= Number(diskAge));
            return matchesPath && matchesStatus && matchesSource && matchesDiskAge;
        });
    }

    function renderSelectiveRestore() {
        const visible = visibleSelectiveRestoreFiles();
        document.getElementById('rmSelectiveRestoreFiles').innerHTML = visible.length ? visible.map(file => `
            <label class="rm-restore-file-row">
                <input type="checkbox" data-restore-path="${escapeHtml(file.path)}" ${selectiveRestore.selected.has(file.path) ? 'checked' : ''}
                    onclick="RM.toggleSelectiveRestorePath('${escapeJs(file.path)}', this.checked, event.shiftKey)">
                <span>${escapeHtml(file.path)}</span>
                <span class="rm-restore-status-cell">
                    <span class="rm-restore-file-status ${escapeHtml(file.status)}">${escapeHtml(file.status)}</span>
                    ${file.status === 'changed' ? `<button type="button" class="rm-link-btn rm-restore-view-btn" onclick="event.preventDefault(); event.stopPropagation(); RM.viewSnapshotFileDiff('${escapeJs(file.path)}')">View changes</button>` : ''}
                </span>
                <span class="rm-restore-file-source">${escapeHtml(file.change_source || '—')}</span>
                <span class="rm-restore-file-version">v${escapeHtml(file.change_version || '—')}<br>${escapeHtml(file.change_date || '')}</span>
                <span class="rm-restore-disk-date">${escapeHtml(file.disk_modified_at || 'Missing')}</span>
                <span class="rm-restore-disk-source">${escapeHtml(file.disk_change_source || 'Unknown/manual')}${file.disk_change_version ? `<br>v${escapeHtml(file.disk_change_version)}` : ''}${file.disk_content_match_version ? `<br><em>Content also captured in v${escapeHtml(file.disk_content_match_version)}; not proof it wrote the file</em>` : ''}</span>
            </label>`).join('') : '<div class="rm-empty">No matching files.</div>';
        const allVisible = visible.length > 0 && visible.every(file => selectiveRestore.selected.has(file.path));
        document.getElementById('rmSelectiveRestoreAll').checked = allVisible;
        document.getElementById('rmSelectiveRestoreCount').textContent = `${selectiveRestore.selected.size} selected`;
        document.getElementById('rmSelectiveRestoreBtn').disabled = selectiveRestore.selected.size === 0;
    }

    function filterSelectiveRestore() { renderSelectiveRestore(); }
    function toggleSelectiveRestorePath(path, checked, shiftKey) {
        const visible = visibleSelectiveRestoreFiles();
        if (shiftKey && selectiveRestore.lastPath) {
            const start = visible.findIndex(file => file.path === selectiveRestore.lastPath);
            const end = visible.findIndex(file => file.path === path);
            if (start >= 0 && end >= 0) {
                visible.slice(Math.min(start, end), Math.max(start, end) + 1).forEach(file => {
                    if (checked) selectiveRestore.selected.add(file.path); else selectiveRestore.selected.delete(file.path);
                });
            }
        } else if (checked) selectiveRestore.selected.add(path); else selectiveRestore.selected.delete(path);
        selectiveRestore.lastPath = path;
        renderSelectiveRestore();
    }
    function toggleSelectiveRestoreAll(checked) {
        visibleSelectiveRestoreFiles().forEach(file => checked ? selectiveRestore.selected.add(file.path) : selectiveRestore.selected.delete(file.path));
        renderSelectiveRestore();
    }

    function confirmSelectiveRestore() {
        const { env, version } = selectiveRestore;
        const paths = [...selectiveRestore.selected];
        closeSelectiveRestore();
        openConfirm('Confirm selective restore', `${paths.length} selected file(s) will be restored on ${env} from v${version}. Existing files are backed up first.`, env, async () => {
            closeConfirm();
            showMessage('Restoring selected files…', 'info');
            try {
                const r = await fetch('/api/release-manager/restore-selected', {
                    method: 'POST', headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ target: env, version, paths }),
                });
                const d = await r.json();
                if (!r.ok) { showMessage(d.error || 'Selective restore failed.', 'error'); return; }
                const skipped = (d.skipped_unchanged || []).length;
                showMessage(`Restored ${d.restored_count} file(s) on ${env}${skipped ? `; skipped ${skipped} unchanged file(s)` : ''}. Restart the environment to load them.`, 'success');
            } catch (e) { showMessage('Selective restore failed — see console.', 'error'); }
        });
    }

    function snapshotDiffLineHtml(row) {
        return `<div class="rm-diff-line rm-diff-${escapeHtml(row.css)}">${escapeHtml(row.text) || '&nbsp;'}</div>`;
    }

    async function viewSnapshotFileDiff(path) {
        const { env, version } = selectiveRestore;
        document.getElementById('rmDiffModalTitle').textContent = `${path} — disk vs snapshot v${version}`;
        const pane = document.getElementById('rmContentDiff');
        pane.innerHTML = '<div class="rm-empty">Loading changes…</div>';
        document.getElementById('rmDiffModal').classList.remove('hidden');
        try {
            const url = `/api/release-manager/snapshot-file-diff?target=${encodeURIComponent(env)}&version=${encodeURIComponent(version)}&path=${encodeURIComponent(path)}`;
            const r = await fetch(url);
            const d = await r.json();
            if (!r.ok || !d.available) {
                pane.innerHTML = `<div class="rm-empty">${escapeHtml(d.error || d.reason || 'Diff unavailable')}</div>`;
                return;
            }
            pane.innerHTML = `<div class="rm-content-diff-cols">
                <div class="rm-diff-col">
                    <div class="rm-diff-col-header"><span>${escapeHtml(env)} disk (current)</span></div>
                    <div class="rm-diff-col-body" id="rmDiffBodyOld">${d.old_rows.map(snapshotDiffLineHtml).join('')}</div>
                </div>
                <div class="rm-diff-col">
                    <div class="rm-diff-col-header"><span>Snapshot v${escapeHtml(version)} (restore candidate)</span></div>
                    <div class="rm-diff-col-body" id="rmDiffBodyNew">${d.new_rows.map(snapshotDiffLineHtml).join('')}</div>
                </div>
            </div>`;
            attachDiffScrollSync();
        } catch (e) {
            pane.innerHTML = '<div class="rm-empty">Failed to load snapshot comparison.</div>';
        }
    }

    function pushHistoryRelease(target, version, prefix) {
        promotedGitStatus = { target, version, prefix: prefix || 'bug-fix' };
        showTab('wizard');
        updatePromotedGitStatus();
        document.getElementById('rmPromotedGitStatus').scrollIntoView({ behavior: 'smooth', block: 'center' });
    }

    // ── Settings ──────────────────────────────────────────
    async function loadEnvPathsForm() {
        const form = document.getElementById('rmEnvPathsForm');
        if (!form) return;
        try {
            const r = await fetch('/api/release-manager/settings/environment-paths');
            const d = await r.json();
            form.innerHTML = Object.keys(d).filter(env => env !== 'DEV').map(env => `
                <div class="rm-form-row">
                    <label>${escapeHtml(env)}${env === selfEnvironment ? ' (current, fixed)' : ''}</label>
                    <input type="text" id="rmEnvPath_${escapeHtml(env)}" value="${escapeHtml(d[env] || '')}"
                        placeholder="e.g. \\\\server\\share\\ops-platform-${env.toLowerCase()}" ${env === selfEnvironment ? 'disabled' : ''}>
                </div>
            `).join('');
        } catch (e) {
            form.innerHTML = '<div class="rm-empty">Failed to load environment paths.</div>';
        }
    }

    async function saveEnvPaths() {
        setButtonBusy('rmSaveEnvPathsBtn', true, 'Saving...', 'Save Environment Paths');
        const inputs = document.querySelectorAll('#rmEnvPathsForm input:not([disabled])');
        const updates = {};
        inputs.forEach(i => { updates[i.id.replace('rmEnvPath_', '')] = i.value.trim(); });
        try {
            const r = await fetch('/api/release-manager/settings/environment-paths', {
                method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(updates),
            });
            if (!r.ok) { showMessage('Failed to save environment paths.', 'error'); return; }
            showMessage('Environment paths saved.', 'success');
            loadEnvironments();
        } catch (e) { showMessage('Failed to save environment paths.', 'error'); }
        finally { setButtonBusy('rmSaveEnvPathsBtn', false, 'Saving...', 'Save Environment Paths'); }
    }

    // ── Settings: Ignore Patterns ──────────────────────────
    async function loadIgnorePatterns() {
        const body = document.getElementById('rmIgnorePatternsBody');
        if (!body) return;
        try {
            const r = await fetch('/api/release-manager/settings/ignore-patterns');
            const d = await r.json();
            ignorePatterns = d.rules || [];
            renderIgnorePatterns();
        } catch (e) {
            body.innerHTML = '<tr><td colspan="5" class="rm-empty">Failed to load ignore patterns.</td></tr>';
        }
    }

    function renderIgnorePatterns() {
        const body = document.getElementById('rmIgnorePatternsBody');
        if (!body) return;
        if (!ignorePatterns.length) {
            body.innerHTML = '<tr><td colspan="5" class="rm-empty">No custom ignore rules yet.</td></tr>';
            return;
        }
        body.innerHTML = ignorePatterns.map(rule => `
            <tr>
                <td class="rm-path">${escapeHtml(rule.path)}</td>
                <td>${escapeHtml(rule.label)}</td>
                <td>${escapeHtml(rule.created_by || '')}</td>
                <td style="font-size:11px;color:var(--ds-text-muted);">${escapeHtml(rule.created_at || '')}</td>
                <td><button class="rm-link-btn" onclick="RM.deleteIgnorePattern('${escapeJs(rule.id)}', this)">Delete</button></td>
            </tr>
        `).join('');
    }

    async function addIgnorePatternManual() {
        const path = document.getElementById('rmIgnorePatternPath').value.trim();
        const lineText = document.getElementById('rmIgnorePatternLine').value;
        if (!path || !lineText.trim()) { showMessage('Path and line text are both required.', 'error'); return; }
        setButtonBusy('rmAddIgnoreRuleBtn', true, 'Adding...', 'Add Ignore Rule');
        try {
            const r = await fetch('/api/release-manager/settings/ignore-patterns', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ path, line_text: lineText }),
            });
            const d = await r.json();
            if (!r.ok) { showMessage(d.error || 'Failed to add rule.', 'error'); return; }
            ignorePatterns = d.rules;
            renderIgnorePatterns();
            document.getElementById('rmIgnorePatternPath').value = '';
            document.getElementById('rmIgnorePatternLine').value = '';
            showMessage('Ignore rule added.', 'success');
        } catch (e) { showMessage('Failed to add rule — see console.', 'error'); }
        finally { setButtonBusy('rmAddIgnoreRuleBtn', false, 'Adding...', 'Add Ignore Rule'); }
    }

    async function deleteIgnorePattern(ruleId, button) {
        if (button) button.disabled = true;
        try {
            const r = await fetch(`/api/release-manager/settings/ignore-patterns/${encodeURIComponent(ruleId)}`, { method: 'DELETE' });
            const d = await r.json();
            if (!r.ok) { showMessage(d.error || 'Failed to delete rule.', 'error'); return; }
            ignorePatterns = d.rules;
            renderIgnorePatterns();
        } catch (e) { showMessage('Failed to delete rule — see console.', 'error'); }
        finally { if (button?.isConnected) button.disabled = false; }
    }

    // ── Confirm modal (generic) ────────────────────────────
    function openConfirm(title, summary, targetName, onConfirm, promptText = 'the target environment name') {
        const input = document.getElementById('rmConfirmInput');
        const actionBtn = document.getElementById('rmConfirmActionBtn');
        document.getElementById('rmConfirmTitle').textContent = title;
        document.getElementById('rmConfirmSummary').textContent = summary;
        document.getElementById('rmConfirmTargetName').textContent = targetName;
        document.getElementById('rmConfirmPrompt').textContent = promptText;
        input.value = '';
        actionBtn.disabled = true;
        input.oninput = () => {
            actionBtn.disabled = input.value.trim() !== targetName;
        };
        confirmAction = () => {
            const typed = input.value.trim();
            if (typed !== targetName) { showMessage('Confirmation text did not match - action cancelled.', 'error'); closeConfirm(); return; }
            onConfirm();
        };
        actionBtn.onclick = () => confirmAction();
        document.getElementById('rmConfirmModal').classList.remove('hidden');
        input.focus();
    }
    function closeConfirm() { document.getElementById('rmConfirmModal').classList.add('hidden'); }

    // ── Utils ─────────────────────────────────────────────
    function escapeHtml(s) {
        return String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    }
    function escapeJs(s) { return String(s).replace(/\\/g, '\\\\').replace(/'/g, "\\'"); }
    function formatModified(seconds) {
        if (!seconds) return '—';
        const date = new Date(Number(seconds) * 1000);
        if (Number.isNaN(date.getTime())) return '—';
        return date.toLocaleString([], {
            year: 'numeric', month: 'short', day: '2-digit',
            hour: '2-digit', minute: '2-digit',
        });
    }

    document.addEventListener('DOMContentLoaded', init);

    // ── Clear workspace (global rail broom button) ──────────────────────────
    // Resets the diff table/selection/filter and — because it's a compliance
    // attestation, not a UI preference — the manual sign-off checkbox too, so
    // it can never carry over and misrepresent verification of a *different*
    // release the user loads next.
    function clearWorkspace() {
        currentRows = [];
        selection = new Set();
        lastDiff = null;
        filter = 'all';
        ignoreCandidates = [];
        ignoreSelection = new Set();
        excludedArtifacts = new Set();
        lastRangePath = null;
        currentDiffPath = null;

        document.querySelectorAll('#rmFilters .rm-chip').forEach(c => c.classList.toggle('active', c.dataset.status === 'all'));

        const selectAll = document.getElementById('rmSelectAll');
        if (selectAll) selectAll.checked = false;
        const signoff = document.getElementById('rmManualSignoff');
        if (signoff) signoff.checked = false;

        const body = document.getElementById('rmTableBody');
        if (body) body.innerHTML = '<tr><td colspan="6" class="rm-empty">No comparison run yet.</td></tr>';
        document.getElementById('rmExcludeDataBtn')?.classList.add('hidden');

        const downloadBtn = document.getElementById('rmDownloadBtn');
        if (downloadBtn) downloadBtn.disabled = true;
        const downloadDetailedBtn = document.getElementById('rmDownloadDetailedBtn');
        if (downloadDetailedBtn) downloadDetailedBtn.disabled = true;

        closeFileDiff();
        updateSelectedCount();
        hideMessage();
        clearWizardMessage('signoff');
        clearWizardMessage('finalize');
    }

    return {
        showTab, loadDiff, setFilter, setSelfFilter, toggleRow, toggleSelectAll, viewFileDiff, closeFileDiff,
        deploy, cancelDeploy, onVersionTypeChange, onPromotionTargetVersionChange, finalize, restartEnv, regenerateNotes, regenerateSelfNotes, loadHistory, rollback, pushHistoryRelease,
        openSelectiveRestore, closeSelectiveRestore, filterSelectiveRestore, toggleSelectiveRestorePath, toggleSelectiveRestoreAll, confirmSelectiveRestore,
        viewSnapshotFileDiff,
        saveEnvPaths, closeConfirm, downloadDiff, downloadDetailedDiff,
        toggleIgnoreCandidate, toggleIgnoreGroup, toggleIgnoreSelectAll, ignoreSelectedLines,
        addIgnorePatternManual, deleteIgnorePattern, excludeDataHistory,
        loadSelfDiff, toggleSelfRow, toggleSelfSelectAll, excludeSelfDataHistory, excludeSelfReleaseManager,
        updateSelfVersion, commitSelectedChanges, finalizeSelfPromotion, loadGitStatus, updateGitBranchPreview,
        pushPromotedReleaseBranch,
        pushReleaseBranch, clearWorkspace, clearWizardMessage,
    };
})();

// Global rail "Clear workspace" broom button (common/templates/main.html) calls
// clearWorkspace() — override the generic common.js version so it resets the
// deploy diff table, selection, and the manual sign-off attestation checkbox.
function clearWorkspace() { RM.clearWorkspace(); }
