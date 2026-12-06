/* ==========================================================================
   Debug Studio — client logic
   Load a codebase -> browse/search -> preview a file -> analyze an issue
   -> review a staged diff -> apply or discard.
   ========================================================================== */
(function () {
    'use strict';

    const state = {
        workspaceId: null,
        tree: [],
        currentPreviewPath: null,
        targets: [],              // ordered list of rel paths used as analysis context
        searchDebounce: null,
        explainData: null,        // local (no-LLM) breakdown of currentPreviewPath, once loaded
        explainPath: null,        // which path explainData belongs to
        explainLoading: false,
        selectedGroup: null,      // group currently highlighted in the preview (drives the Linked Code tab)
    };

    const $ = (id) => document.getElementById(id);

    function escapeHtml(s) {
        return String(s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    async function api(url, options) {
        const resp = await fetch(url, options);
        let data;
        try {
            data = await resp.json();
        } catch (e) {
            throw new Error(`Request failed (${resp.status})`);
        }
        if (!resp.ok) {
            throw new Error(data.error || `Request failed (${resp.status})`);
        }
        return data;
    }

    // ── Load codebase ──────────────────────────────────────────────────────
    function initLoad() {
        $('dsLoadBtn').addEventListener('click', loadCodebase);
        $('dsLoadPath').addEventListener('keydown', (e) => {
            if (e.key === 'Enter') loadCodebase();
        });
        $('dsBrowseBtn').addEventListener('click', browseForFolder);
    }

    async function browseForFolder() {
        const statusEl = $('dsLoadStatus');
        const btn = $('dsBrowseBtn');
        btn.disabled = true;
        try {
            const data = await api('/debug-studio/api/browse-folder', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ start: $('dsLoadPath').value.trim() }),
            });
            if (data.path) {
                $('dsLoadPath').value = data.path;
                loadCodebase();
            }
        } catch (e) {
            statusEl.textContent = e.message;
            statusEl.className = 'ds-load-status ds-status-error';
        } finally {
            btn.disabled = false;
        }
    }

    async function loadCodebase() {
        const path = $('dsLoadPath').value.trim();
        const statusEl = $('dsLoadStatus');
        if (!path) return;

        statusEl.textContent = 'Loading…';
        statusEl.className = 'ds-load-status';

        try {
            const data = await api('/debug-studio/api/load', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ path }),
            });
            state.workspaceId = data.workspace_id;
            state.tree = data.tree;
            state.targets = [];
            renderTree();
            renderTargets();

            $('dsSearchInput').disabled = false;
            statusEl.textContent = `Loaded ${data.file_count} file(s)${data.truncated ? ' (list truncated)' : ''}`;
            statusEl.className = 'ds-load-status ds-status-ok';
            $('dsWorkspaceInfo').textContent = data.root;
        } catch (e) {
            statusEl.textContent = e.message;
            statusEl.className = 'ds-load-status ds-status-error';
        }
    }

    // ── File tree ───────────────────────────────────────────────────────────
    function renderTree() {
        const container = $('dsTreeScroll');
        container.innerHTML = '';
        if (!state.tree.length) {
            container.innerHTML = '<div class="ds-empty-hint">This folder has no indexable files.</div>';
            return;
        }
        container.appendChild(renderNodes(state.tree, true));
    }

    function renderNodes(nodes, topLevel) {
        const wrap = document.createDocumentFragment();
        nodes.forEach((node) => {
            const el = document.createElement('div');
            el.className = 'ds-node';
            const row = document.createElement('div');
            row.className = 'ds-node-row';

            if (node.type === 'dir') {
                row.innerHTML = `<span class="ds-node-icon">📁</span><span class="ds-node-name">${escapeHtml(node.name)}</span>`;
                row.addEventListener('click', () => el.classList.toggle('ds-node-open'));
                el.appendChild(row);
                const childrenWrap = document.createElement('div');
                childrenWrap.className = 'ds-node-children';
                childrenWrap.appendChild(renderNodes(node.children, false));
                el.appendChild(childrenWrap);
                if (topLevel) el.classList.add('ds-node-open');
            } else {
                row.dataset.path = node.path;
                row.innerHTML = `<span class="ds-node-icon">📄</span><span class="ds-node-name">${escapeHtml(node.name)}</span>`;
                row.addEventListener('click', () => previewFile(node.path));
                el.appendChild(row);
            }
            wrap.appendChild(el);
        });
        return wrap;
    }

    function highlightActiveNode(path) {
        document.querySelectorAll('.ds-node-row.ds-node-active').forEach((el) => el.classList.remove('ds-node-active'));
        const row = document.querySelector(`.ds-node-row[data-path="${CSS.escape(path)}"]`);
        if (row) row.classList.add('ds-node-active');
    }

    // ── Search ──────────────────────────────────────────────────────────────
    function initSearch() {
        $('dsSearchInput').addEventListener('input', () => {
            clearTimeout(state.searchDebounce);
            state.searchDebounce = setTimeout(runSearch, 250);
        });
        $('dsSearchRegex').addEventListener('change', runSearch);
        $('dsSearchCase').addEventListener('change', runSearch);
        $('dsSearchExt').addEventListener('input', () => {
            clearTimeout(state.searchDebounce);
            state.searchDebounce = setTimeout(runSearch, 250);
        });
    }

    async function runSearch() {
        const q = $('dsSearchInput').value.trim();
        if (!q) {
            renderTree();
            return;
        }
        const params = new URLSearchParams({
            q,
            regex: $('dsSearchRegex').checked ? '1' : '0',
            case: $('dsSearchCase').checked ? '1' : '0',
            ext: $('dsSearchExt').value.trim(),
        });
        try {
            const data = await api(`/debug-studio/api/search/${state.workspaceId}?${params}`);
            renderSearchResults(data.results);
        } catch (e) {
            $('dsTreeScroll').innerHTML = `<div class="ds-empty-hint">${escapeHtml(e.message)}</div>`;
        }
    }

    function renderSearchResults(results) {
        const container = $('dsTreeScroll');
        container.innerHTML = '';
        if (!results.length) {
            container.innerHTML = '<div class="ds-empty-hint">No matches.</div>';
            return;
        }
        const wrap = document.createElement('div');
        wrap.className = 'ds-search-results';
        results.forEach((r) => {
            const row = document.createElement('div');
            row.className = 'ds-search-result-row';
            row.innerHTML = `
                <span class="ds-search-result-path">${escapeHtml(r.path)}:${r.line}</span>
                <span class="ds-search-result-line">${escapeHtml(r.text)}</span>`;
            row.addEventListener('click', () => previewFile(r.path, r.line));
            wrap.appendChild(row);
        });
        container.appendChild(wrap);
    }

    // ── Preview ─────────────────────────────────────────────────────────────
    async function previewFile(path, jumpToLine) {
        if (!state.workspaceId) return;

        // Jumping to a line inside the file already loaded (e.g. a Linked
        // Code entry pointing back into the current file) — just scroll/
        // select against the data already in memory, no reload/re-analyze.
        if (path === state.currentPreviewPath && $('dsCodeBlock')) {
            if (jumpToLine) selectGroupAtLine(jumpToLine);
            return;
        }

        state.currentPreviewPath = path;
        $('dsPreviewPath').textContent = path;
        $('dsUseAsTargetBtn').disabled = false;
        $('dsExplainBtn').disabled = false;
        $('dsExplainTarget').innerHTML = `<span class="ds-target-chip"><span>${escapeHtml(path)}</span></span>`;
        highlightActiveNode(path);
        hideGroupInfo();
        state.explainData = null;
        state.explainPath = null;
        state.selectedGroup = null;
        renderLinkedResult();

        const body = $('dsPreviewBody');
        body.innerHTML = '<div class="ds-empty-hint">Loading…</div>';

        try {
            const data = await api(`/debug-studio/api/preview/${state.workspaceId}/${encodeURIComponent(path).replace(/%2F/g, '/')}`);
            renderPreview(data);
            if (jumpToLine) selectGroupAtLine(jumpToLine);
            loadExplainData(path); // fire-and-forget; local + fast, powers click-to-group
        } catch (e) {
            body.innerHTML = `<div class="ds-empty-hint">${escapeHtml(e.message)}</div>`;
        }
    }

    function renderPreview(data) {
        const body = $('dsPreviewBody');
        body.innerHTML = '';

        if (data.outline && data.outline.length) {
            const outline = document.createElement('div');
            outline.className = 'ds-outline';
            outline.innerHTML = '<div class="ds-outline-title">Outline</div>';
            data.outline.forEach((item) => {
                const row = document.createElement('div');
                row.className = 'ds-outline-item';
                row.title = item.doc || '';
                row.innerHTML = `<span class="ds-outline-kind">${item.kind === 'class' ? 'C' : 'f'}</span><span>${escapeHtml(item.name)}</span>`;
                row.addEventListener('click', () => selectGroupAtLine(item.line));
                outline.appendChild(row);
            });
            body.appendChild(outline);
        }

        const linesWrap = document.createElement('div');
        linesWrap.className = 'ds-code';
        linesWrap.id = 'dsCodeBlock';
        const codeLines = data.content.split('\n');
        codeLines.forEach((lineText, idx) => {
            const lineNo = idx + 1;
            const row = document.createElement('div');
            row.className = 'ds-code-row';
            row.dataset.line = lineNo;

            const gutter = document.createElement('span');
            gutter.className = 'ds-code-lineno';
            gutter.textContent = lineNo;
            gutter.title = 'Click to group this line\'s enclosing function/class';
            gutter.addEventListener('click', () => selectGroupAtLine(lineNo));
            row.appendChild(gutter);

            const text = document.createElement('span');
            text.className = 'ds-code-text';
            text.textContent = lineText.length ? lineText : ' ';
            row.appendChild(text);

            linesWrap.appendChild(row);
        });
        body.appendChild(linesWrap);
    }

    function scrollCodeToLine(lineNo) {
        const row = document.querySelector(`#dsCodeBlock .ds-code-row[data-line="${lineNo}"]`);
        if (row) row.scrollIntoView({ block: 'center' });
    }

    // ── Analysis targets ───────────────────────────────────────────────────
    function initTargets() {
        $('dsUseAsTargetBtn').addEventListener('click', () => {
            if (state.currentPreviewPath) addTarget(state.currentPreviewPath);
        });
        $('dsIssueInput').addEventListener('input', updateAnalyzeButton);
    }

    function addTarget(path) {
        if (!state.targets.includes(path)) state.targets.push(path);
        renderTargets();
        updateAnalyzeButton();
    }

    function removeTarget(path) {
        state.targets = state.targets.filter((p) => p !== path);
        renderTargets();
        updateAnalyzeButton();
    }

    function renderTargets() {
        const wrap = $('dsRcaTargets');
        wrap.innerHTML = '';
        if (!state.targets.length) {
            wrap.innerHTML = '<span class="ds-empty-hint-inline">No target files selected yet — preview a file and click "Use as target", or just paste a traceback below.</span>';
            return;
        }
        state.targets.forEach((path) => {
            const chip = document.createElement('span');
            chip.className = 'ds-target-chip';
            chip.innerHTML = `<span>${escapeHtml(path)}</span>`;
            const btn = document.createElement('button');
            btn.textContent = '✕';
            btn.addEventListener('click', () => removeTarget(path));
            chip.appendChild(btn);
            wrap.appendChild(chip);
        });
    }

    function updateAnalyzeButton() {
        const hasIssue = $('dsIssueInput').value.trim().length > 0;
        $('dsAnalyzeBtn').disabled = !state.workspaceId || !hasIssue;
    }

    // ── Analyze / fix workflow ──────────────────────────────────────────────
    function initAnalyze() {
        $('dsAnalyzeBtn').addEventListener('click', runAnalysis);
    }

    async function runAnalysis() {
        const issueDescription = $('dsIssueInput').value.trim();
        const statusEl = $('dsAnalyzeStatus');
        const resultsEl = $('dsRcaResults');
        statusEl.textContent = 'Analyzing… this can take a bit for larger files.';
        statusEl.className = 'ds-analyze-status';
        $('dsAnalyzeBtn').disabled = true;

        try {
            const data = await api('/debug-studio/api/analyze', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    workspace_id: state.workspaceId,
                    issue_description: issueDescription,
                    target_paths: state.targets,
                }),
            });
            statusEl.textContent = '';
            renderAnalysisResult(data);
        } catch (e) {
            statusEl.textContent = e.message;
            statusEl.className = 'ds-analyze-status ds-status-error';
        } finally {
            $('dsAnalyzeBtn').disabled = false;
        }
    }

    function renderAnalysisResult(data) {
        const resultsEl = $('dsRcaResults');
        resultsEl.innerHTML = '';

        const rc = document.createElement('div');
        rc.className = 'ds-rca-block';
        rc.innerHTML = `
            <div class="ds-rca-block-title">Root cause</div>
            <div class="ds-rca-block-text">${escapeHtml(data.root_cause || '(none given)')}</div>`;
        resultsEl.appendChild(rc);

        if (data.explanation) {
            const ex = document.createElement('div');
            ex.className = 'ds-rca-block';
            ex.innerHTML = `
                <div class="ds-rca-block-title">Explanation</div>
                <div class="ds-rca-block-text">${escapeHtml(data.explanation)}</div>`;
            resultsEl.appendChild(ex);
        }

        if (!data.diffs || !data.diffs.length) {
            const none = document.createElement('div');
            none.className = 'ds-empty-hint-inline';
            none.textContent = 'No fix was proposed. Try adding more context files or refining the description.';
            resultsEl.appendChild(none);
            return;
        }

        data.diffs.forEach((diff) => resultsEl.appendChild(renderFixCard(diff)));
    }

    function renderDiffHtml(diffText) {
        if (!diffText) return '(no changes)';
        return diffText.split('\n').map((line) => {
            const esc = escapeHtml(line);
            if (line.startsWith('+') && !line.startsWith('+++')) return `<span class="ds-diff-add">${esc}</span>`;
            if (line.startsWith('-') && !line.startsWith('---')) return `<span class="ds-diff-del">${esc}</span>`;
            if (line.startsWith('@@')) return `<span class="ds-diff-hunk">${esc}</span>`;
            return `<span>${esc}</span>`;
        }).join('\n');
    }

    function renderFixCard(diff) {
        const card = document.createElement('div');
        card.className = 'ds-fix-card';
        card.dataset.path = diff.path;

        const header = document.createElement('div');
        header.className = 'ds-fix-card-header';
        header.innerHTML = `
            <span class="ds-fix-card-path">${escapeHtml(diff.path)}</span>
            <button class="ds-small-btn ds-btn-edit">Edit</button>`;
        card.appendChild(header);

        const diffPre = document.createElement('pre');
        diffPre.className = 'ds-fix-diff';
        diffPre.innerHTML = renderDiffHtml(diff.diff);
        card.appendChild(diffPre);

        const editArea = document.createElement('textarea');
        editArea.className = 'ds-fix-edit';
        card.appendChild(editArea);

        const actions = document.createElement('div');
        actions.className = 'ds-fix-actions';
        actions.innerHTML = `
            <button class="ds-small-btn ds-btn-restage" style="display:none">Save &amp; Re-diff</button>
            <button class="ds-small-btn ds-btn-apply">Apply to codebase</button>
            <button class="ds-small-btn ds-btn-discard">Discard</button>`;
        card.appendChild(actions);

        header.querySelector('.ds-btn-edit').addEventListener('click', async () => {
            const editing = editArea.style.display === 'block';
            if (editing) {
                editArea.style.display = 'none';
                diffPre.style.display = 'block';
                actions.querySelector('.ds-btn-restage').style.display = 'none';
            } else {
                try {
                    const wc = await api(`/debug-studio/api/working-copy/${state.workspaceId}/${encodeURIComponent(diff.path).replace(/%2F/g, '/')}`);
                    editArea.value = wc.content;
                } catch (e) {
                    editArea.value = '';
                }
                editArea.style.display = 'block';
                diffPre.style.display = 'none';
                actions.querySelector('.ds-btn-restage').style.display = 'inline-block';
            }
        });

        actions.querySelector('.ds-btn-restage').addEventListener('click', async () => {
            try {
                const newDiff = await api('/debug-studio/api/restage', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ workspace_id: state.workspaceId, path: diff.path, content: editArea.value }),
                });
                diffPre.innerHTML = renderDiffHtml(newDiff.diff);
                editArea.style.display = 'none';
                diffPre.style.display = 'block';
                actions.querySelector('.ds-btn-restage').style.display = 'none';
            } catch (e) {
                alert(`Could not re-diff: ${e.message}`);
            }
        });

        actions.querySelector('.ds-btn-apply').addEventListener('click', async () => {
            if (!confirm(`Apply this fix to ${diff.path} in your codebase?\n\nA timestamped backup of the current file will be created first.`)) return;
            try {
                const result = await api('/debug-studio/api/apply', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ workspace_id: state.workspaceId, path: diff.path }),
                });
                actions.innerHTML = '';
                const note = document.createElement('div');
                note.className = 'ds-fix-applied-note';
                note.textContent = result.backup
                    ? `Applied. Original backed up to ${result.backup}`
                    : 'Applied.';
                card.appendChild(note);
            } catch (e) {
                alert(`Apply failed: ${e.message}`);
            }
        });

        actions.querySelector('.ds-btn-discard').addEventListener('click', async () => {
            try {
                await api('/debug-studio/api/discard', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ workspace_id: state.workspaceId, path: diff.path }),
                });
                card.remove();
            } catch (e) {
                alert(`Could not discard: ${e.message}`);
            }
        });

        return card;
    }

    // ── Mode tabs (Fix a Bug / Explain Code / Linked Code) ─────────────────
    const MODES = {
        fix: { tab: 'dsModeTabFix', body: 'dsModeFix' },
        explain: { tab: 'dsModeTabExplain', body: 'dsModeExplain' },
        linked: { tab: 'dsModeTabLinked', body: 'dsModeLinked' },
    };

    function initModeTabs() {
        Object.keys(MODES).forEach((mode) => {
            $(MODES[mode].tab).addEventListener('click', () => switchMode(mode));
        });
    }

    function switchMode(mode) {
        Object.keys(MODES).forEach((m) => {
            const active = m === mode;
            $(MODES[m].tab).classList.toggle('ds-mode-tab-active', active);
            $(MODES[m].body).style.display = active ? '' : 'none';
        });
        if (mode === 'linked') renderLinkedResult();
    }

    // ── Explain Code: local static analysis, no LLM/network call ──────────
    // Loaded automatically whenever a file is previewed (fast — pure ast
    // parsing + an in-workspace keyword search, no external API), then used
    // both by the click-to-group preview gutter and the "Explain Code" tab.
    function initExplain() {
        $('dsExplainBtn').addEventListener('click', () => {
            if (state.explainPath === state.currentPreviewPath && state.explainData) {
                $('dsExplainStatus').textContent = '';
                renderExplainResult(state.explainData);
            } else {
                loadExplainData(state.currentPreviewPath, { forTab: true });
            }
        });
    }

    async function loadExplainData(path, opts) {
        opts = opts || {};
        if (!state.workspaceId || !path) return;
        state.explainLoading = true;
        if (opts.forTab) {
            $('dsExplainStatus').textContent = 'Analyzing…';
            $('dsExplainStatus').className = 'ds-analyze-status';
            $('dsExplainResults').innerHTML = '';
        }

        try {
            const url = `/debug-studio/api/explain/${state.workspaceId}/${encodeURIComponent(path).replace(/%2F/g, '/')}`;
            const data = await api(url);
            if (state.currentPreviewPath !== path) return; // user moved on to another file
            state.explainData = data;
            state.explainPath = path;
            if (opts.forTab) {
                $('dsExplainStatus').textContent = '';
                renderExplainResult(data);
            }
        } catch (e) {
            if (opts.forTab) {
                $('dsExplainStatus').textContent = e.message;
                $('dsExplainStatus').className = 'ds-analyze-status ds-status-error';
            }
        } finally {
            state.explainLoading = false;
        }
    }

    function renderExplainResult(data) {
        const resultsEl = $('dsExplainResults');
        resultsEl.innerHTML = '';

        const overview = document.createElement('div');
        overview.className = 'ds-rca-block';
        overview.innerHTML = `
            <div class="ds-rca-block-title">Overview</div>
            <div class="ds-rca-block-text">${escapeHtml(data.overview || '(no overview given)')}</div>`;
        resultsEl.appendChild(overview);

        if (!data.groups || !data.groups.length) {
            const none = document.createElement('div');
            none.className = 'ds-empty-hint-inline';
            none.textContent = 'No groupable blocks were found in this file — see the overview above.';
            resultsEl.appendChild(none);
            return;
        }

        data.groups.forEach((group) => resultsEl.appendChild(renderExplainGroupCard(group)));
    }

    const KIND_BADGES = { function: 'f', class: 'C', rule: '§', element: '<>', chunk: '¶', line: '•' };
    function kindBadge(kind) { return KIND_BADGES[kind] || '?'; }

    function renderExplainGroupCard(group) {
        const card = document.createElement('div');
        card.className = 'ds-fix-card ds-explain-card';

        const header = document.createElement('div');
        header.className = 'ds-fix-card-header ds-explain-card-header';
        header.innerHTML = `
            <span class="ds-outline-kind">${kindBadge(group.kind)}</span>
            <span class="ds-fix-card-path">${escapeHtml(group.name)}</span>
            <span class="ds-explain-lines">L${group.line}–${group.end_line}</span>`;
        header.addEventListener('click', () => selectGroupAtLine(group.line));
        card.appendChild(header);

        const body = document.createElement('div');
        body.className = 'ds-explain-card-body';
        body.appendChild(buildGroupDetail(group));
        card.appendChild(body);

        return card;
    }

    // ── Click-to-group in the preview pane itself ──────────────────────────
    function findGroupAtLine(lineNo) {
        const groups = (state.explainData && state.explainData.groups) || [];
        let best = null;
        groups.forEach((g) => {
            if (lineNo >= g.line && lineNo <= g.end_line) {
                if (!best || (g.end_line - g.line) < (best.end_line - best.line)) best = g;
            }
        });
        return best;
    }

    function clearGroupHighlight() {
        document.querySelectorAll('#dsCodeBlock .ds-code-row.ds-code-row-active')
            .forEach((el) => el.classList.remove('ds-code-row-active'));
    }

    function highlightGroupRows(group) {
        clearGroupHighlight();
        if (!group) return;
        for (let ln = group.line; ln <= group.end_line; ln++) {
            const row = document.querySelector(`#dsCodeBlock .ds-code-row[data-line="${ln}"]`);
            if (row) row.classList.add('ds-code-row-active');
        }
    }

    function hideGroupInfo() {
        const panel = $('dsPreviewGroupInfo');
        panel.style.display = 'none';
        panel.innerHTML = '';
        clearGroupHighlight();
    }

    function selectGroupAtLine(lineNo) {
        scrollCodeToLine(lineNo);

        if (state.explainLoading) {
            renderPreviewGroupInfoLoading();
            // Try again shortly once loadExplainData resolves.
            setTimeout(() => { if (!state.explainLoading) selectGroupAtLine(lineNo); }, 200);
            return;
        }

        const group = findGroupAtLine(lineNo);
        highlightGroupRows(group);
        renderPreviewGroupInfo(group, lineNo);
        state.selectedGroup = group;
        renderLinkedResult();
    }

    function renderPreviewGroupInfoLoading() {
        const panel = $('dsPreviewGroupInfo');
        panel.style.display = 'block';
        panel.innerHTML = '<div class="ds-empty-hint-inline">Analyzing…</div>';
    }

    // Best-effort, offline "render card": renders the group's raw HTML with
    // whatever CSS could be resolved from the page (or its {% extends %}
    // base template) in a script-disabled sandboxed iframe. Jinja tags like
    // {{ env.label }} show up as literal placeholder text since there's no
    // live app/data behind this — that's expected for a static preview.
    function buildRenderCard(group) {
        const wrap = document.createElement('div');
        wrap.className = 'ds-render-card';

        const title = document.createElement('div');
        title.className = 'ds-rca-block-title';
        title.textContent = 'Preview';
        wrap.appendChild(title);

        const iframe = document.createElement('iframe');
        iframe.className = 'ds-render-frame';
        iframe.setAttribute('sandbox', '');
        wrap.appendChild(iframe);

        const css = (state.explainData && state.explainData.preview_css) || '';
        iframe.srcdoc = `<!DOCTYPE html><html><head><style>${css}</style></head><body>${group.snippet}</body></html>`;

        return wrap;
    }

    // Deliberately just what/why here — the exact cross-file code (CSS
    // rules, JS handlers, backend routes) lives only in the Linked Code tab,
    // so this doesn't repeat it in a second, differently-formatted list.
    function buildGroupDetail(group) {
        const wrap = document.createElement('div');

        if (group.kind === 'element') {
            wrap.appendChild(buildRenderCard(group));
        }

        const text = document.createElement('div');
        text.innerHTML = `
            <div class="ds-rca-block-title">What it does</div>
            <div class="ds-rca-block-text">${escapeHtml(group.what || '(no explanation given)')}</div>
            <div class="ds-rca-block-title" style="margin-top:8px">Why</div>
            <div class="ds-rca-block-text">${escapeHtml(group.why || '(no explanation given)')}</div>`;
        wrap.appendChild(text);

        if (group.linked && group.linked.length) {
            const link = document.createElement('button');
            link.className = 'ds-small-btn';
            link.style.marginTop = '8px';
            link.textContent = `See linked code (${group.linked.length}) →`;
            link.addEventListener('click', () => {
                state.selectedGroup = group;
                switchMode('linked');
            });
            wrap.appendChild(link);
        }

        return wrap;
    }

    function renderPreviewGroupInfo(group, lineNo) {
        const panel = $('dsPreviewGroupInfo');
        panel.style.display = 'block';
        panel.innerHTML = '';

        if (!group) {
            const msg = `Line ${lineNo} isn't inside a grouped block.`;
            panel.innerHTML = `<div class="ds-empty-hint-inline">${escapeHtml(msg)}</div>`;
            return;
        }

        const header = document.createElement('div');
        header.className = 'ds-group-info-header';
        header.innerHTML = `
            <span class="ds-outline-kind">${kindBadge(group.kind)}</span>
            <span class="ds-fix-card-path">${escapeHtml(group.signature)}</span>
            <span class="ds-explain-lines">L${group.line}–${group.end_line}</span>
            <button class="ds-small-btn ds-group-info-close" title="Close">✕</button>`;
        header.querySelector('.ds-group-info-close').addEventListener('click', hideGroupInfo);
        panel.appendChild(header);

        panel.appendChild(buildGroupDetail(group));
    }

    // ── Linked Code tab: the exact code from files the selected block
    // depends on (CSS styling an HTML element, JS reacting to it, the real
    // definition of a function it calls) — reuses the same `linked` data
    // the backend already computed alongside what/why for that group.
    function renderLinkedResult() {
        const resultsEl = $('dsLinkedResults');
        const targetEl = $('dsLinkedTarget');
        if (!resultsEl || !targetEl) return; // tab not on screen yet during init

        const group = state.selectedGroup;
        if (!group) {
            targetEl.innerHTML = '<span class="ds-empty-hint-inline">Click a line in the preview to see its linked code here.</span>';
            resultsEl.innerHTML = `<div class="ds-empty-hint-inline" style="padding:10px 0">
                Shows the exact code from other files this block depends on — the CSS rule
                styling an element, the JS reacting to it, the real source of a function it
                calls — so you can fix placement/CSS/behavior without hunting for the file.</div>`;
            return;
        }

        targetEl.innerHTML = `
            <span class="ds-outline-kind">${kindBadge(group.kind)}</span>
            <span class="ds-fix-card-path">${escapeHtml(group.signature)}</span>
            <span class="ds-explain-lines">L${group.line}–${group.end_line}</span>`;

        resultsEl.innerHTML = '';
        if (!group.linked || !group.linked.length) {
            resultsEl.innerHTML = '<div class="ds-empty-hint-inline">No linked code found in this workspace for this block.</div>';
            return;
        }
        group.linked.forEach((entry) => resultsEl.appendChild(renderLinkedCard(entry)));
    }

    function renderLinkedCard(entry) {
        const card = document.createElement('div');
        card.className = 'ds-fix-card ds-explain-card';

        const header = document.createElement('div');
        header.className = 'ds-fix-card-header ds-explain-card-header';
        header.innerHTML = `
            <span class="ds-outline-kind">${kindBadge(entry.kind)}</span>
            <span class="ds-fix-card-path">${escapeHtml(entry.name)}</span>
            <span class="ds-explain-lines">${escapeHtml(entry.path)}:${entry.line}</span>`;
        header.addEventListener('click', () => previewFile(entry.path, entry.line));
        card.appendChild(header);

        const relation = document.createElement('div');
        relation.className = 'ds-linked-relation';
        relation.textContent = entry.relation;
        card.appendChild(relation);

        const snippetPre = document.createElement('pre');
        snippetPre.className = 'ds-fix-diff';
        snippetPre.textContent = entry.snippet || '';
        card.appendChild(snippetPre);

        return card;
    }

    document.addEventListener('DOMContentLoaded', () => {
        initLoad();
        initSearch();
        initTargets();
        initAnalyze();
        initModeTabs();
        initExplain();
    });

    // Global rail "Clear workspace" broom button (common/templates/main.html)
    // calls clearWorkspace() — the generic common.js version misses the
    // regex/case-sensitive search checkboxes and the RCA results panel.
    window.clearWorkspace = function () {
        const searchInput = $('dsSearchInput');
        if (searchInput) searchInput.value = '';
        const searchExt = $('dsSearchExt');
        if (searchExt) searchExt.value = '';
        const regexCb = $('dsSearchRegex');
        if (regexCb) regexCb.checked = false;
        const caseCb = $('dsSearchCase');
        if (caseCb) caseCb.checked = false;
        renderTree();

        const rcaResults = $('dsRcaResults');
        if (rcaResults) rcaResults.innerHTML = '';

        const explainResults = $('dsExplainResults');
        if (explainResults) explainResults.innerHTML = '';
        const explainTarget = $('dsExplainTarget');
        if (explainTarget) explainTarget.innerHTML = '<span class="ds-empty-hint-inline">Preview a file, then click Explain.</span>';
        const explainBtn = $('dsExplainBtn');
        if (explainBtn) explainBtn.disabled = true;
        state.explainData = null;
        state.explainPath = null;
        state.selectedGroup = null;
        hideGroupInfo();
        renderLinkedResult();

        if (typeof resetProcessingStatus === 'function') resetProcessingStatus();
    };
})();
