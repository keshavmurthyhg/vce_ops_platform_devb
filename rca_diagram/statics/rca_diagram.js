/* rca_diagram.js — 5-Why / Fishbone diagram builder.
 * All diagram rendering is hand-built SVG (document.createElementNS) — no
 * charting/diagramming library exists elsewhere in this codebase. Text nodes
 * are editable via <foreignObject><div contenteditable> (plain text only,
 * no rich-text toolbar — a simpler subset of report.js's RCA zone pattern).
 * Structural edits (add/remove/reorder) re-render the whole canvas; typing
 * only updates the in-memory model so contenteditable focus/cursor is never
 * disturbed mid-edit.
 */
const RcaDiagram = (() => {
    const SVG_NS = 'http://www.w3.org/2000/svg';
    const HTML_NS = 'http://www.w3.org/1999/xhtml';

    const CARD_W = 460, CARD_H = 90, GAP = 46;
    const FB_CAUSE_H = 26;

    let incidentNumber = '';
    let record = null;
    let activeView = 'five_why';

    // ── helpers ──────────────────────────────────────────────────────────

    function svgEl(tag, attrs) {
        const el = document.createElementNS(SVG_NS, tag);
        for (const k in attrs) el.setAttribute(k, attrs[k]);
        return el;
    }

    function htmlDiv(cls, text) {
        const div = document.createElementNS(HTML_NS, 'div');
        div.className = cls;
        if (text !== undefined) div.innerText = text;
        return div;
    }

    function editableForeignObject(x, y, w, h, text, onInput, cls) {
        const fo = svgEl('foreignObject', {x, y, width: w, height: h});
        const div = htmlDiv(cls || 'rd-editable-text', text || '');
        div.setAttribute('contenteditable', 'true');
        div.addEventListener('input', () => onInput(div.innerText));
        fo.appendChild(div);
        return fo;
    }

    // Pointer-capture list-reorder — same primitive as
    // common/static/js/event_viewer_float.js's window-drag (pointerdown
    // capture, compute on move/up), constrained to a single-axis list swap
    // instead of free 2D movement. `direction` flips the axis for stacks
    // that grow upward (Fishbone's "above spine" categories).
    function wireReorderHandle(handleEl, arr, index, itemHeight, rerenderFn, direction = 1) {
        let start = null;
        handleEl.addEventListener('pointerdown', (e) => {
            start = { y: e.clientY };
            handleEl.setPointerCapture(e.pointerId);
            handleEl.classList.add('rd-dragging');
        });
        handleEl.addEventListener('pointerup', (e) => {
            if (!start) return;
            const deltaY = (e.clientY - start.y) * direction;
            const shift = Math.round(deltaY / itemHeight);
            const target = Math.max(0, Math.min(arr.length - 1, index + shift));
            handleEl.classList.remove('rd-dragging');
            start = null;
            if (target !== index) {
                const [item] = arr.splice(index, 1);
                arr.splice(target, 0, item);
                rerenderFn();
            }
        });
    }

    async function postJSON(url, body) {
        const r = await fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
        });
        return r.json();
    }

    // ── Export-only SVG builders (for downloads) ────────────────────────
    // The LIVE diagram uses <foreignObject><div contenteditable> for editable
    // text — great for in-page editing, but rasterizing it via <img>+canvas is
    // unreliable: many browsers either drop foreignObject content entirely
    // when an SVG is loaded as a plain image, or mark the canvas "tainted"
    // and throw on toDataURL() — and since that throw happens inside an
    // async onload callback (not the Promise executor), it doesn't reject
    // the promise, it just hangs forever with no visible error. The export
    // path below sidesteps all of that by building a second, throwaway SVG
    // straight from the `record` model using only <text>/<tspan> (manually
    // word-wrapped) — no foreignObject anywhere — which rasterizes the same
    // way any plain SVG does. It also captures the "Problem" box, which in
    // the live view is a plain HTML sibling of the <svg>, not part of it.
    const EXPORT_FONT = "'Segoe UI',Arial,sans-serif";

    // Pixel-accurate word wrap via canvas measureText() — the earlier
    // chars-per-line heuristic (width / (fontSize*0.55)) was an approximation
    // that under/over-estimated real glyph widths (bold vs regular, actual
    // font metrics) enough to still overflow the box in some cases. A single
    // offscreen canvas context is reused and just has its `font` reset per
    // call, which is cheap and always in sync with what will actually render.
    let _measureCtx = null;
    function _measureTextWidth(text, fontSize, bold) {
        if (!_measureCtx) _measureCtx = document.createElement('canvas').getContext('2d');
        _measureCtx.font = `${bold ? '700 ' : ''}${fontSize}px ${EXPORT_FONT}`;
        return _measureCtx.measureText(text).width;
    }

    function wrapText(text, maxWidth, fontSize = 13, bold = false) {
        const words = (text || '').trim().split(/\s+/).filter(Boolean);
        if (!words.length) return [''];
        const lines = [];
        let cur = '';
        for (const w of words) {
            const cand = cur ? `${cur} ${w}` : w;
            if (_measureTextWidth(cand, fontSize, bold) > maxWidth && cur) { lines.push(cur); cur = w; }
            else cur = cand;
        }
        if (cur) lines.push(cur);
        return lines;
    }

    function exportText(x, y, width, text, opts = {}) {
        const { fontSize = 13, bold = false, color = '#172b46', align = 'start', lineHeight = 1.4 } = opts;
        const lines = wrapText(text, width, fontSize, bold);
        const anchorX = align === 'middle' ? x + width / 2 : x;
        const t = svgEl('text', {
            x: anchorX, y,
            'font-size': fontSize,
            'font-family': EXPORT_FONT,
            'font-weight': bold ? '700' : '400',
            fill: color,
            'text-anchor': align,
        });
        lines.forEach((line, i) => {
            const tspan = svgEl('tspan', { x: anchorX, dy: i === 0 ? 0 : fontSize * lineHeight });
            tspan.textContent = line;
            t.appendChild(tspan);
        });
        return { el: t, lineCount: lines.length };
    }

    function _buildFiveWhyExportSvg() {
        // No Problem box — the problem statement already appears in the
        // exported document's own tabular data (description table), so the
        // diagram itself starts directly at Why 1.
        const diagram = record.five_why;
        const W = 560, PAD = 24;
        const boxW = W - PAD * 2;
        const textW = boxW - 32;
        let y = PAD;

        const svg = svgEl('svg', { xmlns: SVG_NS });

        diagram.steps.forEach((step, i) => {
            if (i > 0) {
                svg.appendChild(svgEl('line', { x1: W / 2, y1: y - 26, x2: W / 2, y2: y - 4, stroke: '#94a3b8', 'stroke-width': 2 }));
                svg.appendChild(svgEl('polygon', { points: `${W / 2 - 6},${y - 10} ${W / 2 + 6},${y - 10} ${W / 2},${y}`, fill: '#94a3b8' }));
            }
            const lines = wrapText(step.text || '', textW, 13);
            const h = 32 + Math.max(1, lines.length) * 18 + 10;
            svg.appendChild(svgEl('rect', { x: PAD, y, width: boxW, height: h, rx: 10, fill: 'white', stroke: '#dce3ea', 'stroke-width': 1.5 }));
            const label = svgEl('text', { x: PAD + 16, y: y + 20, 'font-size': 10, 'font-weight': '700', fill: '#0f6cbd', 'font-family': EXPORT_FONT });
            label.textContent = `WHY ${i + 1}`;
            svg.appendChild(label);
            svg.appendChild(exportText(PAD + 16, y + 38, boxW - 32, step.text || '', { fontSize: 13 }).el);
            y += h + 36;
        });

        const totalH = Math.round(y - 12);
        svg.setAttribute('viewBox', `0 0 ${W} ${totalH}`);
        svg.setAttribute('width', W);
        svg.setAttribute('height', totalH);
        return svg;
    }

    function _buildFishboneExportSvg() {
        // Every box below is sized from its own wrapped-line count instead
        // of a fixed constant — the earlier fixed 80px effect box / 22px
        // cause rows overflowed badly on anything longer than a couple of
        // short words. Two passes: measure everything first (so the spine's
        // vertical position and total canvas height can be derived from the
        // actual content), then draw using those measurements.
        const diagram = record.fishbone;
        const W = 1040;
        const EFFECT_W = 200;
        const CAUSE_W = 150;
        const BONE_OFFSET = 140;
        const MARGIN = 30;
        const catColors = ['#f97316', '#0ea5e9', '#22c55e', '#a855f7', '#ef4444', '#eab308'];

        // ── Pass 1: measure ──────────────────────────────────────────
        const effLines = wrapText(diagram.effect || '', EFFECT_W - 20, 13, true);
        const effH = Math.max(80, 30 + effLines.length * 18 + 14);

        const catMeta = diagram.categories.map((cat, i) => {
            const group = i % 2;
            const causeHeights = cat.causes.map((c) => {
                const lines = wrapText(c.text || '', CAUSE_W - 12, 11);
                return Math.max(22, 14 + lines.length * 14 + 8);
            });
            const stackH = causeHeights.reduce((sum, h) => sum + h + 6, 0);
            return { group, causeHeights, extent: BONE_OFFSET + 36 + stackH };
        });

        const upExtents = catMeta.filter((c) => c.group === 0).map((c) => c.extent);
        const downExtents = catMeta.filter((c) => c.group === 1).map((c) => c.extent);
        const maxUp = Math.max(BONE_OFFSET, ...upExtents);
        const maxDown = Math.max(BONE_OFFSET, ...downExtents);

        const topNeeded = Math.max(maxUp, effH / 2) + MARGIN;
        const bottomNeeded = Math.max(maxDown, effH / 2) + MARGIN;
        const spineY = topNeeded;
        const totalH = topNeeded + bottomNeeded;

        // ── Pass 2: draw ─────────────────────────────────────────────
        const svg = svgEl('svg', { xmlns: SVG_NS });
        const effectX = W - 40 - EFFECT_W;
        const effY = spineY - effH / 2;

        svg.appendChild(svgEl('line', { x1: 40, y1: spineY, x2: effectX, y2: spineY, stroke: '#172b46', 'stroke-width': 3 }));
        svg.appendChild(svgEl('polygon', { points: `${effectX - 14},${spineY - 8} ${effectX - 14},${spineY + 8} ${effectX},${spineY}`, fill: '#172b46' }));
        svg.appendChild(svgEl('rect', { x: effectX, y: effY, width: EFFECT_W, height: effH, rx: 10, fill: '#eef2ff', stroke: '#172b46', 'stroke-width': 1.5 }));
        svg.appendChild(exportText(effectX + 10, effY + 26, EFFECT_W - 20, diagram.effect || '', { fontSize: 13, bold: true, align: 'middle' }).el);

        diagram.categories.forEach((cat, i) => {
            const group = i % 2;
            const direction = group === 0 ? -1 : 1;
            const slot = Math.floor(i / 2);
            const boneX = 120 + slot * 220;
            const boneEndY = spineY + direction * BONE_OFFSET;
            const color = catColors[i % catColors.length];
            const { causeHeights } = catMeta[i];

            svg.appendChild(svgEl('line', { x1: boneX, y1: boneEndY, x2: boneX + 90, y2: spineY, stroke: color, 'stroke-width': 2.5 }));
            svg.appendChild(exportText(boneX - 50, group === 0 ? boneEndY - 10 : boneEndY + 22, 140, cat.label || '', { fontSize: 13, bold: true, align: 'middle' }).el);

            let cursor = group === 0 ? boneEndY - 30 : boneEndY + 30;
            cat.causes.forEach((cause, ci) => {
                const h = causeHeights[ci];
                const rowY = group === 0 ? cursor - h : cursor;
                svg.appendChild(svgEl('rect', { x: boneX - 60, y: rowY, width: CAUSE_W, height: h, rx: 4, fill: '#f8fafc', stroke: '#e2e8f0' }));
                svg.appendChild(exportText(boneX - 54, rowY + 15, CAUSE_W - 12, cause.text || '', { fontSize: 11 }).el);
                cursor = group === 0 ? rowY - 6 : rowY + h + 6;
            });
        });

        svg.setAttribute('viewBox', `0 0 ${W} ${Math.round(totalH)}`);
        svg.setAttribute('width', W);
        svg.setAttribute('height', Math.round(totalH));
        return svg;
    }

    function _rasterizeSvg(svgElement, scale = 2) {
        return new Promise((resolve, reject) => {
            const w = parseFloat(svgElement.getAttribute('width')) || 800;
            const h = parseFloat(svgElement.getAttribute('height')) || 400;
            const svgString = new XMLSerializer().serializeToString(svgElement);
            const blob = new Blob([svgString], { type: 'image/svg+xml;charset=utf-8' });
            const url = URL.createObjectURL(blob);

            const timeoutId = setTimeout(() => {
                URL.revokeObjectURL(url);
                reject(new Error('Timed out rendering diagram image.'));
            }, 8000);

            const img = new Image();
            img.onload = () => {
                clearTimeout(timeoutId);
                try {
                    const canvas = document.createElement('canvas');
                    canvas.width = w * scale;
                    canvas.height = h * scale;
                    const ctx = canvas.getContext('2d');
                    ctx.fillStyle = 'white';
                    ctx.fillRect(0, 0, canvas.width, canvas.height);
                    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
                    URL.revokeObjectURL(url);
                    resolve(canvas.toDataURL('image/png'));
                } catch (e) {
                    URL.revokeObjectURL(url);
                    reject(e);
                }
            };
            img.onerror = () => {
                clearTimeout(timeoutId);
                URL.revokeObjectURL(url);
                reject(new Error('Failed to render diagram image.'));
            };
            img.src = url;
        });
    }

    async function _captureDiagramImages() {
        const [fiveWhyImage, fishboneImage] = await Promise.all([
            _rasterizeSvg(_buildFiveWhyExportSvg()),
            _rasterizeSvg(_buildFishboneExportSvg()),
        ]);
        return { fiveWhyImage, fishboneImage };
    }

    function toggleDownloadMenu(e) {
        e.stopPropagation();
        document.getElementById('rdDownloadMenu').classList.toggle('hidden');
    }

    document.addEventListener('click', (e) => {
        const menu = document.getElementById('rdDownloadMenu');
        const wrapper = document.getElementById('rdDownloadWrapper');
        if (!menu || menu.classList.contains('hidden')) return;
        if (wrapper && wrapper.contains(e.target)) return;
        menu.classList.add('hidden');
    });

    async function download(type) {
        if (!record) { alert('Load an incident first.'); return; }
        document.getElementById('rdDownloadMenu').classList.add('hidden');

        const btn = document.getElementById('rdDownloadBtn');
        const originalLabel = btn.textContent;
        btn.textContent = 'Generating…';
        btn.disabled = true;

        try {
            const { fiveWhyImage, fishboneImage } = await _captureDiagramImages();
            const r = await fetch(`/api/rca-diagram/download/${type}`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    incident_number: incidentNumber,
                    five_why_image: fiveWhyImage,
                    fishbone_image: fishboneImage,
                }),
            });

            const contentType = r.headers.get('Content-Type') || '';
            if (!r.ok || contentType.includes('application/json')) {
                const err = await r.json();
                throw new Error(err.error || `Download failed (${r.status})`);
            }

            const blob = await r.blob();
            const disposition = r.headers.get('Content-Disposition') || '';
            const match = disposition.match(/filename="?([^";]+)"?/);
            const filename = match ? match[1] : `${incidentNumber}_RCA_Diagram.${type === 'zip' ? 'zip' : type}`;

            const blobUrl = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = blobUrl;
            a.download = filename;
            document.body.appendChild(a);
            a.click();
            a.remove();
            URL.revokeObjectURL(blobUrl);
        } catch (e) {
            alert(e.message || 'Download failed.');
        } finally {
            btn.textContent = originalLabel;
            btn.disabled = false;
        }
    }

    // ── load / save / reseed ────────────────────────────────────────────

    async function load() {
        const input = document.getElementById('incident_number');
        const inc = (input?.value || '').trim();
        if (!inc) { alert('Please enter a valid Incident Number.'); return; }

        const data = await postJSON('/api/rca-diagram/load', { incident_number: inc });
        if (data.error) { alert(data.error); return; }

        incidentNumber = inc;
        record = data.record;
        document.getElementById('rdStatusCard').style.display = '';
        renderMeta(data.seed_error);
        renderAll();
    }

    async function saveActive() {
        if (!record) { alert('Load an incident first.'); return; }
        const diagram = record[activeView];
        const payload = activeView === 'five_why'
            ? { problem: diagram.problem, steps: diagram.steps }
            : { effect: diagram.effect, categories: diagram.categories };

        const data = await postJSON('/api/rca-diagram/save', {
            incident_number: incidentNumber,
            diagram_type: activeView,
            data: payload,
        });
        if (data.error) { alert(data.error); return; }
        record = data.record;
        renderMeta(null);
    }

    async function reseedActive() {
        if (!record) { alert('Load an incident first.'); return; }
        const label = activeView === 'five_why' ? '5-Why' : 'Fishbone';
        if (!confirm(`This will overwrite the current ${label} diagram with a fresh auto-generated version. Continue?`)) return;

        const data = await postJSON('/api/rca-diagram/reseed', {
            incident_number: incidentNumber,
            diagram_type: activeView,
        });
        if (data.error) { alert(data.error); return; }
        record = data.record;
        renderMeta(data.seed_error);
        renderAll();
    }

    // ── view state ───────────────────────────────────────────────────────

    function setView(view) {
        activeView = view;
        document.getElementById('rdViewBtnFiveWhy').classList.toggle('active', view === 'five_why');
        document.getElementById('rdViewBtnFishbone').classList.toggle('active', view === 'fishbone');
        document.getElementById('rdFiveWhyCanvas').classList.toggle('hidden', view !== 'five_why');
        document.getElementById('rdFishboneCanvas').classList.toggle('hidden', view !== 'fishbone');
        if (record) renderMeta(null);
    }

    function renderMeta(seedError) {
        const banner = document.getElementById('rdSeedBanner');
        const errEl = document.getElementById('rdSeedError');
        const metaEl = document.getElementById('rdMeta');
        const diagram = record[activeView];

        banner.classList.toggle('hidden', !!diagram.edited);

        if (seedError) {
            errEl.textContent = `Could not auto-seed from RCA: ${seedError}. You can still build the diagram manually.`;
            errEl.classList.remove('hidden');
        } else {
            errEl.classList.add('hidden');
        }

        metaEl.textContent = diagram.updated_by
            ? `Last edited by ${diagram.updated_by} at ${new Date(diagram.updated_at).toLocaleString()}`
            : '';
    }

    function renderAll() {
        renderFiveWhy();
        renderFishbone();
    }

    // ── 5-Why renderer ───────────────────────────────────────────────────

    function renderFiveWhy() {
        const container = document.getElementById('rdFiveWhyCanvas');
        container.innerHTML = '';
        if (!record) return;
        const diagram = record.five_why;

        const wrap = document.createElement('div');
        wrap.className = 'rd-fivewhy-wrap';

        const problemBox = document.createElement('div');
        problemBox.className = 'rd-problem-box';
        const problemLabel = document.createElement('div');
        problemLabel.className = 'rd-box-label';
        problemLabel.textContent = 'Problem';
        const problemText = document.createElement('div');
        problemText.className = 'rd-editable-text rd-problem-text';
        problemText.contentEditable = 'true';
        problemText.innerText = diagram.problem || '';
        problemText.addEventListener('input', () => { diagram.problem = problemText.innerText; });
        problemBox.appendChild(problemLabel);
        problemBox.appendChild(problemText);
        wrap.appendChild(problemBox);

        const svgHeight = diagram.steps.length * (CARD_H + GAP);
        const svg = svgEl('svg', { viewBox: `0 0 ${CARD_W + 40} ${svgHeight}`, class: 'rd-fivewhy-svg' });
        svg.style.height = svgHeight + 'px';

        diagram.steps.forEach((step, i) => {
            const y = i * (CARD_H + GAP);

            if (i > 0) {
                svg.appendChild(svgEl('line', {
                    x1: CARD_W / 2 + 20, y1: y - GAP + 10, x2: CARD_W / 2 + 20, y2: y - 2,
                    class: 'rd-connector',
                }));
                svg.appendChild(svgEl('polygon', {
                    points: `${CARD_W / 2 + 14},${y - 8} ${CARD_W / 2 + 26},${y - 8} ${CARD_W / 2 + 20},${y + 2}`,
                    class: 'rd-arrowhead',
                }));
            }

            const g = svgEl('g', {});
            g.appendChild(svgEl('rect', { x: 20, y, width: CARD_W, height: CARD_H, rx: 12, class: 'rd-card-rect' }));

            const handleFO = svgEl('foreignObject', { x: 20, y, width: 28, height: CARD_H });
            const handleDiv = htmlDiv('rd-drag-handle', '⋮⋮');
            handleFO.appendChild(handleDiv);
            g.appendChild(handleFO);
            wireReorderHandle(handleDiv, diagram.steps, i, CARD_H + GAP, renderFiveWhy);

            const label = svgEl('text', { x: 54, y: y + 18, class: 'rd-why-label' });
            label.textContent = `Why ${i + 1}`;
            g.appendChild(label);

            g.appendChild(editableForeignObject(
                50, y + 22, CARD_W - 60, CARD_H - 30,
                step.text, (val) => { step.text = val; }, 'rd-editable-text rd-why-text',
            ));

            const delFO = svgEl('foreignObject', { x: CARD_W - 4, y: y + 4, width: 24, height: 24 });
            const delDiv = htmlDiv('rd-del-btn', '×');
            delDiv.title = 'Remove this step';
            delDiv.addEventListener('click', () => {
                if (diagram.steps.length <= 1) { alert('Keep at least one Why step.'); return; }
                diagram.steps.splice(i, 1);
                renderFiveWhy();
            });
            delFO.appendChild(delDiv);
            g.appendChild(delFO);

            svg.appendChild(g);
        });

        wrap.appendChild(svg);

        const addBtn = document.createElement('button');
        addBtn.className = 'rd-add-btn';
        addBtn.textContent = '+ Add Why';
        addBtn.onclick = () => {
            diagram.steps.push({ id: 'wy-' + Date.now(), text: '', seeded: false });
            renderFiveWhy();
        };
        wrap.appendChild(addBtn);

        container.appendChild(wrap);
    }

    // ── Fishbone renderer ────────────────────────────────────────────────

    function renderFishbone() {
        const container = document.getElementById('rdFishboneCanvas');
        container.innerHTML = '';
        if (!record) return;
        const diagram = record.fishbone;

        const width = 1040;
        const height = 640;
        const spineY = height / 2;
        const effectX = width - 160;
        const catColors = ['#f97316', '#0ea5e9', '#22c55e', '#a855f7', '#ef4444', '#eab308'];

        const svg = svgEl('svg', { viewBox: `0 0 ${width} ${height}`, class: 'rd-fishbone-svg' });
        svg.style.height = height + 'px';

        svg.appendChild(svgEl('line', { x1: 40, y1: spineY, x2: effectX, y2: spineY, class: 'rd-spine' }));
        svg.appendChild(svgEl('polygon', {
            points: `${effectX - 14},${spineY - 8} ${effectX - 14},${spineY + 8} ${effectX},${spineY}`,
            class: 'rd-spine-arrow',
        }));

        svg.appendChild(svgEl('rect', { x: effectX, y: spineY - 40, width: 148, height: 80, rx: 10, class: 'rd-effect-rect' }));
        svg.appendChild(editableForeignObject(
            effectX + 4, spineY - 36, 140, 72,
            diagram.effect, (val) => { diagram.effect = val; }, 'rd-editable-text rd-effect-text',
        ));

        diagram.categories.forEach((cat, i) => {
            const group = i % 2;           // 0 = above spine, 1 = below spine
            const direction = group === 0 ? -1 : 1;
            const slot = Math.floor(i / 2);
            const boneX = 120 + slot * 220;
            const boneEndY = spineY + direction * 140;
            const color = catColors[i % catColors.length];

            const bone = svgEl('line', { x1: boneX, y1: boneEndY, x2: boneX + 90, y2: spineY, class: 'rd-bone' });
            bone.style.stroke = color;
            svg.appendChild(bone);

            svg.appendChild(editableForeignObject(
                boneX - 50, group === 0 ? boneEndY - 30 : boneEndY + 6, 140, 24,
                cat.label, (val) => { cat.label = val; }, 'rd-editable-text rd-cat-label',
            ));

            cat.causes.forEach((cause, ci) => {
                const rowY = group === 0
                    ? boneEndY - 34 - (ci + 1) * FB_CAUSE_H
                    : boneEndY + 10 + (ci + 1) * FB_CAUSE_H;

                const handleFO = svgEl('foreignObject', { x: boneX - 78, y: rowY, width: 16, height: FB_CAUSE_H - 4 });
                const handleDiv = htmlDiv('rd-drag-handle rd-drag-handle-sm', '⋮');
                handleFO.appendChild(handleDiv);
                svg.appendChild(handleFO);
                wireReorderHandle(handleDiv, cat.causes, ci, FB_CAUSE_H, renderFishbone, direction);

                svg.appendChild(editableForeignObject(
                    boneX - 60, rowY, 150, FB_CAUSE_H - 4,
                    cause.text, (val) => { cause.text = val; }, 'rd-editable-text rd-cause-text',
                ));

                const delFO = svgEl('foreignObject', { x: boneX + 92, y: rowY, width: 20, height: FB_CAUSE_H - 4 });
                const delDiv = htmlDiv('rd-del-btn rd-del-btn-sm', '×');
                delDiv.addEventListener('click', () => { cat.causes.splice(ci, 1); renderFishbone(); });
                delFO.appendChild(delDiv);
                svg.appendChild(delFO);
            });

            const addY = group === 0
                ? boneEndY - 34 - (cat.causes.length + 1) * FB_CAUSE_H
                : boneEndY + 10 + (cat.causes.length + 1) * FB_CAUSE_H;
            const addFO = svgEl('foreignObject', { x: boneX - 60, y: addY, width: 130, height: FB_CAUSE_H - 4 });
            const addDiv = htmlDiv('rd-add-cause-btn', '+ add cause');
            addDiv.addEventListener('click', () => {
                cat.causes.push({ id: 'c-' + Date.now(), text: '' });
                renderFishbone();
            });
            addFO.appendChild(addDiv);
            svg.appendChild(addFO);
        });

        container.appendChild(svg);
    }

    return { load, setView, saveActive, reseedActive, download, toggleDownloadMenu };
})();
