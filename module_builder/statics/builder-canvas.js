// builder-canvas.js — the visual block canvas: palette, live-rendering
// canvas, and a schema-driven inspector panel. In-memory pageSpec is the
// single source of truth; every edit re-invokes BlockRenderer.renderBlock
// directly in the browser (no server round-trip) — this IS the live preview.
window.ModuleBuilderCanvas = (function () {
    'use strict';

    let blockSchema = { block_types: [] };
    let blockTypesById = {};
    let iconsList = [];
    let iconsById = {};
    let pageSpec = { blocks: [] };
    let selectedBlockId = null;
    let nextBlockNum = 1;
    let dataFilesList = null;              // lazily loaded, cached
    const sampleDataByBlock = {};          // blockId -> {columns, sample_rows}, transient (not saved in config)

    function uid() {
        return 'b' + (nextBlockNum++) + '_' + Math.random().toString(36).slice(2, 7);
    }

    function defaultForField(field) {
        if (field.default !== undefined) return field.default;
        if (field.type === 'items') return [];
        if (field.type === 'columns') return [];
        if (field.type === 'bool') return false;
        if (field.type === 'data_source') return null;
        return '';
    }

    function defaultConfigFor(blockType) {
        const cfg = {};
        (blockType.fields || []).forEach(f => { cfg[f.name] = defaultForField(f); });
        return cfg;
    }

    // ── Init ──────────────────────────────────────────────────────────

    async function init() {
        const [schemaRes, iconsRes] = await Promise.all([
            fetch('/api/module-builder/block-schema').then(r => r.json()),
            fetch('/api/module-builder/icons').then(r => r.json()),
        ]);
        blockSchema = schemaRes;
        (blockSchema.block_types || []).forEach(bt => { blockTypesById[bt.id] = bt; });
        iconsList = iconsRes.icons || [];
        iconsList.forEach(i => { iconsById[i.id] = i; });

        renderPalette();
        renderCanvas();
        renderInspector();
        initCanvasDropZone();
    }

    // ── Palette ───────────────────────────────────────────────────────

    function renderPalette() {
        const box = document.getElementById('mbPaletteReview') || document.getElementById('mbPalette');
        if (!box) return;
        box.innerHTML = '';
        (blockSchema.block_types || []).forEach(bt => {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'mb-palette-btn';
            btn.appendChild(BlockRenderer.iconSvg(bt.icon, iconsById, 16));
            btn.appendChild(document.createTextNode(' ' + bt.label));
            btn.addEventListener('click', () => addBlock(bt.id));
            box.appendChild(btn);
        });
    }

    function nextFreeRow() {
        return pageSpec.blocks.reduce((max, b) => Math.max(max, b.y + b.h), 0);
    }

    function addBlock(typeId) {
        const bt = blockTypesById[typeId];
        if (!bt) return;
        const size = bt.default_size || { w: 6, h: 2 };
        const block = {
            id: uid(),
            type: typeId,
            x: 0, y: nextFreeRow(), w: size.w, h: size.h,
            config: defaultConfigFor(bt),
        };
        pageSpec.blocks.push(block);
        selectedBlockId = block.id;
        renderCanvas();
        renderInspector();
    }

    function deleteBlock(id) {
        pageSpec.blocks = pageSpec.blocks.filter(b => b.id !== id);
        if (selectedBlockId === id) selectedBlockId = null;
        renderCanvas();
        renderInspector();
    }

    function selectBlock(id) {
        selectedBlockId = id;
        renderCanvas();
        renderInspector();
    }

    // ── Canvas: free-form 12-column grid with drag-to-move + resize ────

    const GRID_COLS = 12;

    function gridMetrics(canvas) {
        const rect = canvas.getBoundingClientRect();
        const rowHeight = (blockSchema.grid && blockSchema.grid.row_height) || 40;
        return { colWidth: rect.width / GRID_COLS, rowHeight, rect };
    }

    function clamp(v, min, max) { return Math.max(min, Math.min(max, v)); }

    function renderCanvas() {
        const canvas = document.getElementById('mbCanvasReview') || document.getElementById('mbCanvas');
        if (!canvas) return;
        canvas.innerHTML = '';
        if (!pageSpec.blocks.length) {
            canvas.appendChild(BlockRenderer.text('div', 'mb-canvas-placeholder',
                'Empty page — add a block from the palette on the left.'));
            window.dispatchEvent(new CustomEvent('module-builder-page-change'));
            return;
        }
        pageSpec.blocks.forEach(block => {
            const bt = blockTypesById[block.type] || { label: block.type };
            const wrapper = document.createElement('div');
            wrapper.className = 'mb-canvas-block' + (block.id === selectedBlockId ? ' selected' : '');
            wrapper.dataset.blockId = block.id;
            wrapper.style.gridColumn = (block.x + 1) + ' / span ' + block.w;
            wrapper.style.gridRow = (block.y + 1) + ' / span ' + block.h;

            const header = document.createElement('div');
            header.className = 'mb-canvas-block-header';
            header.draggable = true;
            header.title = 'Drag to move';
            header.appendChild(BlockRenderer.text('span', 'mb-canvas-block-type', bt.label));
            const delBtn = document.createElement('button');
            delBtn.type = 'button';
            delBtn.className = 'mb-canvas-block-del';
            delBtn.textContent = '✕';
            delBtn.title = 'Delete block';
            delBtn.addEventListener('click', (e) => { e.stopPropagation(); deleteBlock(block.id); });
            header.appendChild(delBtn);
            wrapper.appendChild(header);

            header.addEventListener('dragstart', (e) => {
                e.dataTransfer.setData('text/plain', block.id);
                e.dataTransfer.effectAllowed = 'move';
                wrapper.classList.add('dragging');
            });
            header.addEventListener('dragend', () => wrapper.classList.remove('dragging'));

            const body = document.createElement('div');
            body.className = 'mb-canvas-block-body';
            const cached = sampleDataByBlock[block.id];
            body.appendChild(BlockRenderer.renderBlock(block, {
                iconsById,
                sampleRows: cached ? cached.sample_rows : null,
            }));
            wrapper.appendChild(body);

            const resizeHandle = document.createElement('div');
            resizeHandle.className = 'mb-resize-handle';
            attachResizeHandlers(resizeHandle, block, canvas);
            wrapper.appendChild(resizeHandle);

            wrapper.addEventListener('click', () => selectBlock(block.id));
            canvas.appendChild(wrapper);
        });
        window.dispatchEvent(new CustomEvent('module-builder-page-change'));
    }

    function attachResizeHandlers(handle, block, canvas) {
        handle.addEventListener('pointerdown', (e) => {
            e.stopPropagation();
            e.preventDefault();
            handle.setPointerCapture(e.pointerId);
            const { colWidth, rowHeight } = gridMetrics(canvas);
            const startX = e.clientX, startY = e.clientY;
            const startW = block.w, startH = block.h;

            function onMove(ev) {
                const deltaCols = Math.round((ev.clientX - startX) / colWidth);
                const deltaRows = Math.round((ev.clientY - startY) / rowHeight);
                block.w = clamp(startW + deltaCols, 1, GRID_COLS - block.x);
                block.h = clamp(startH + deltaRows, 1, 40);
                renderCanvas();
            }
            function onUp(ev) {
                handle.releasePointerCapture(e.pointerId);
                document.removeEventListener('pointermove', onMove);
                document.removeEventListener('pointerup', onUp);
            }
            document.addEventListener('pointermove', onMove);
            document.addEventListener('pointerup', onUp);
        });
    }

    function initCanvasDropZone() {
        const canvas = document.getElementById('mbCanvasReview') || document.getElementById('mbCanvas');
        if (!canvas) return;
        canvas.addEventListener('dragover', (e) => {
            e.preventDefault();
            e.dataTransfer.dropEffect = 'move';
            canvas.classList.add('mb-drag-over');
        });
        canvas.addEventListener('dragleave', (e) => {
            if (e.target === canvas) canvas.classList.remove('mb-drag-over');
        });
        canvas.addEventListener('drop', (e) => {
            e.preventDefault();
            canvas.classList.remove('mb-drag-over');
            const id = e.dataTransfer.getData('text/plain');
            const block = pageSpec.blocks.find(b => b.id === id);
            if (!block) return;
            const { colWidth, rowHeight, rect } = gridMetrics(canvas);
            const relX = e.clientX - rect.left;
            const relY = e.clientY - rect.top;
            block.x = clamp(Math.round(relX / colWidth), 0, GRID_COLS - block.w);
            block.y = clamp(Math.round(relY / rowHeight), 0, 200);
            renderCanvas();
        });
    }

    // ── Inspector (schema-driven generic form) ──────────────────────────

    function currentBlock() {
        return pageSpec.blocks.find(b => b.id === selectedBlockId) || null;
    }

    function renderInspector() {
        const box = document.getElementById('mbInspectorReview') || document.getElementById('mbInspector');
        if (!box) return;
        box.innerHTML = '';
        const block = currentBlock();
        if (!block) {
            box.appendChild(BlockRenderer.text('div', 'mb-canvas-placeholder', 'Select a block to edit its settings.'));
            return;
        }
        const bt = blockTypesById[block.type];
        box.appendChild(BlockRenderer.text('div', 'mb-inspector-title', bt.label));
        box.appendChild(renderLayoutControls(block));

        (bt.fields || []).forEach(field => {
            box.appendChild(renderField(block, field));
        });
    }

    function renderLayoutControls(block) {
        const wrap = document.createElement('div');
        wrap.className = 'mb-layout-controls';
        wrap.appendChild(BlockRenderer.text('div', 'mb-layout-controls-label', 'Placement (grid)'));
        [['x', 'Column'], ['y', 'Row'], ['w', 'Width'], ['h', 'Height']].forEach(([key, label]) => {
            const field = document.createElement('label');
            field.textContent = label;
            const input = document.createElement('input');
            input.type = 'number';
            input.min = key === 'w' || key === 'h' ? 1 : 0;
            input.max = key === 'x' ? GRID_COLS - block.w : (key === 'w' ? GRID_COLS - block.x : 200);
            input.value = block[key];
            input.addEventListener('change', () => {
                const value = Number(input.value);
                if (!Number.isFinite(value)) return;
                if (key === 'x') block.x = clamp(Math.round(value), 0, GRID_COLS - block.w);
                else if (key === 'y') block.y = clamp(Math.round(value), 0, 200);
                else if (key === 'w') block.w = clamp(Math.round(value), 1, GRID_COLS - block.x);
                else block.h = clamp(Math.round(value), 1, 40);
                renderCanvas();
                renderInspector();
            });
            field.appendChild(input);
            wrap.appendChild(field);
        });
        return wrap;
    }

    function updateBlock(block, fieldName, value) {
        block.config[fieldName] = value;
        renderCanvas();
    }

    function renderField(block, field) {
        const wrap = document.createElement('div');
        wrap.className = 'mb-field';
        const label = document.createElement('label');
        label.textContent = field.label;
        wrap.appendChild(label);

        const value = block.config[field.name];

        if (field.type === 'text') {
            const input = document.createElement('input');
            input.type = 'text';
            input.className = 'panel-input';
            input.value = value || '';
            input.addEventListener('input', () => updateBlock(block, field.name, input.value));
            wrap.appendChild(input);

        } else if (field.type === 'number') {
            const input = document.createElement('input');
            input.type = 'number';
            input.className = 'panel-input';
            input.value = value != null ? value : '';
            input.addEventListener('input', () => updateBlock(block, field.name, input.value === '' ? '' : Number(input.value)));
            wrap.appendChild(input);

        } else if (field.type === 'bool') {
            const cbLabel = document.createElement('label');
            cbLabel.className = 'mb-checkbox-label';
            const input = document.createElement('input');
            input.type = 'checkbox';
            input.checked = !!value;
            input.addEventListener('change', () => updateBlock(block, field.name, input.checked));
            cbLabel.appendChild(input);
            cbLabel.appendChild(document.createTextNode(' ' + field.label));
            wrap.innerHTML = '';
            wrap.appendChild(cbLabel);

        } else if (field.type === 'select') {
            const select = document.createElement('select');
            select.className = 'panel-select';
            (field.options || []).forEach(opt => {
                const o = document.createElement('option');
                o.value = opt.value;
                o.textContent = opt.label;
                if (opt.value === value) o.selected = true;
                select.appendChild(o);
            });
            select.addEventListener('change', () => updateBlock(block, field.name, select.value));
            wrap.appendChild(select);

        } else if (field.type === 'icon') {
            const select = document.createElement('select');
            select.className = 'panel-select';
            iconsList.forEach(icon => {
                const o = document.createElement('option');
                o.value = icon.id;
                o.textContent = icon.label;
                if (icon.id === value) o.selected = true;
                select.appendChild(o);
            });
            select.addEventListener('change', () => updateBlock(block, field.name, select.value));
            wrap.appendChild(select);

        } else if (field.type === 'items') {
            wrap.appendChild(renderItemsField(block, field));

        } else if (field.type === 'columns') {
            wrap.appendChild(renderColumnsField(block, field));

        } else if (field.type === 'data_source') {
            wrap.appendChild(renderDataSourceField(block, field));
        }

        return wrap;
    }

    function renderItemsField(block, field) {
        const box = document.createElement('div');
        box.className = 'mb-repeat-list';
        const items = block.config[field.name] || (block.config[field.name] = []);

        items.forEach((item, idx) => {
            const row = document.createElement('div');
            row.className = 'mb-repeat-row';
            (field.item_fields || []).forEach(subField => {
                if (subField.type === 'select') {
                    const select = document.createElement('select');
                    select.className = 'panel-select';
                    (subField.options || []).forEach(opt => {
                        const o = document.createElement('option');
                        o.value = opt.value; o.textContent = opt.label;
                        if (opt.value === item[subField.name]) o.selected = true;
                        select.appendChild(o);
                    });
                    select.addEventListener('change', () => { item[subField.name] = select.value; renderCanvas(); });
                    row.appendChild(select);
                } else if (subField.type === 'icon') {
                    const select = document.createElement('select');
                    select.className = 'panel-select';
                    iconsList.forEach(icon => {
                        const o = document.createElement('option');
                        o.value = icon.id; o.textContent = icon.label;
                        if (icon.id === item[subField.name]) o.selected = true;
                        select.appendChild(o);
                    });
                    select.addEventListener('change', () => { item[subField.name] = select.value; renderCanvas(); });
                    row.appendChild(select);
                } else if (subField.type === 'bool') {
                    const cb = document.createElement('input');
                    cb.type = 'checkbox';
                    cb.checked = !!item[subField.name];
                    cb.title = subField.label;
                    cb.addEventListener('change', () => { item[subField.name] = cb.checked; renderCanvas(); });
                    row.appendChild(cb);
                } else {
                    const input = document.createElement('input');
                    input.type = 'text';
                    input.placeholder = subField.label;
                    input.value = item[subField.name] != null ? item[subField.name] : '';
                    input.addEventListener('input', () => { item[subField.name] = input.value; renderCanvas(); });
                    row.appendChild(input);
                }
            });
            const removeBtn = document.createElement('button');
            removeBtn.type = 'button';
            removeBtn.className = 'mb-remove-row';
            removeBtn.textContent = '✕';
            removeBtn.addEventListener('click', () => {
                items.splice(idx, 1);
                renderInspector();
                renderCanvas();
            });
            row.appendChild(removeBtn);
            box.appendChild(row);
        });

        const addBtn = document.createElement('button');
        addBtn.type = 'button';
        addBtn.className = 'panel-btn';
        addBtn.textContent = '+ Add';
        addBtn.addEventListener('click', () => {
            const newItem = {};
            (field.item_fields || []).forEach(sf => { newItem[sf.name] = sf.default !== undefined ? sf.default : ''; });
            items.push(newItem);
            renderInspector();
            renderCanvas();
        });
        box.appendChild(addBtn);
        return box;
    }

    function renderColumnsField(block, field) {
        const box = document.createElement('div');
        box.className = 'mb-repeat-list';
        const columns = block.config[field.name] || (block.config[field.name] = []);

        const FORMAT_OPTIONS = [
            { value: 'text', label: 'Text' }, { value: 'number', label: 'Number' },
            { value: 'date', label: 'Date' }, { value: 'name', label: 'Name' },
            { value: 'url', label: 'URL' }, { value: 'status', label: 'Status/Chip' },
            { value: 'formula', label: 'Formula' },
        ];
        const OPTIONS_HINT = {
            date: 'Pattern, e.g. %Y-%m-%d',
            url: '"domain" or "param:name"',
            formula: 'e.g. CONCAT({First}, " ", {Last})',
        };

        columns.forEach((col, idx) => {
            const row = document.createElement('div');
            row.className = 'mb-repeat-row';
            const nameInput = document.createElement('input');
            nameInput.type = 'text';
            nameInput.placeholder = 'Column name';
            nameInput.value = col.name || '';
            nameInput.addEventListener('input', () => { col.name = nameInput.value; renderCanvas(); });
            row.appendChild(nameInput);

            const formatSelect = document.createElement('select');
            formatSelect.className = 'panel-select';
            FORMAT_OPTIONS.forEach(opt => {
                const o = document.createElement('option');
                o.value = opt.value; o.textContent = opt.label;
                if (opt.value === (col.format || 'text')) o.selected = true;
                formatSelect.appendChild(o);
            });
            formatSelect.addEventListener('change', () => {
                col.format = formatSelect.value;
                optionsInput.style.display = OPTIONS_HINT[col.format] ? '' : 'none';
                optionsInput.placeholder = OPTIONS_HINT[col.format] || '';
                renderCanvas();
            });
            row.appendChild(formatSelect);

            const optionsInput = document.createElement('input');
            optionsInput.type = 'text';
            optionsInput.value = col.options || '';
            optionsInput.style.display = OPTIONS_HINT[col.format || 'text'] ? '' : 'none';
            optionsInput.placeholder = OPTIONS_HINT[col.format] || '';
            optionsInput.addEventListener('input', () => { col.options = optionsInput.value; renderCanvas(); });
            row.appendChild(optionsInput);

            const removeBtn = document.createElement('button');
            removeBtn.type = 'button';
            removeBtn.className = 'mb-remove-row';
            removeBtn.textContent = '✕';
            removeBtn.addEventListener('click', () => { columns.splice(idx, 1); renderInspector(); renderCanvas(); });
            row.appendChild(removeBtn);
            box.appendChild(row);
        });

        const addBtn = document.createElement('button');
        addBtn.type = 'button';
        addBtn.className = 'panel-btn';
        addBtn.textContent = '+ Add column';
        addBtn.addEventListener('click', () => {
            columns.push({ name: '', format: 'text', options: '' });
            renderInspector();
            renderCanvas();
        });
        box.appendChild(addBtn);
        return box;
    }

    async function ensureDataFilesList() {
        if (dataFilesList) return dataFilesList;
        const r = await fetch('/api/module-builder/browse-data-files');
        const d = await r.json();
        dataFilesList = d.files || [];
        return dataFilesList;
    }

    function renderDataSourceField(block, field) {
        const box = document.createElement('div');
        box.className = 'mb-data-source-field';
        const src = block.config[field.name] || { type: 'none' };

        const typeSelect = document.createElement('select');
        typeSelect.className = 'panel-select';
        [['none', 'None (sample data)'], ['file', 'File under data/'], ['url', 'URL (JSON)']].forEach(([val, lbl]) => {
            const o = document.createElement('option');
            o.value = val; o.textContent = lbl;
            if (val === (src.type || 'none')) o.selected = true;
            typeSelect.appendChild(o);
        });
        box.appendChild(typeSelect);

        const detailBox = document.createElement('div');
        box.appendChild(detailBox);

        const statusBox = document.createElement('div');
        statusBox.className = 'mb-hint';
        box.appendChild(statusBox);

        function setStatus(msg, isError) {
            statusBox.textContent = msg || '';
            statusBox.style.color = isError ? '#c4314b' : '';
        }

        async function loadAndPreview(sourceSpec) {
            setStatus('Loading…');
            try {
                const r = await fetch('/api/module-builder/inspect-source', {
                    method: 'POST', headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(sourceSpec),
                });
                const d = await r.json().catch(() => ({}));
                if (!r.ok) { setStatus(d.error || 'Failed to load.', true); return; }
                sampleDataByBlock[block.id] = d;
                setStatus(`Loaded ${d.sample_rows.length} sample row(s), ${d.columns.length} column(s).`);
                if (!(block.config.columns || []).length && d.columns.length) {
                    block.config.columns = d.columns.map(name => ({ name, format: 'text' }));
                    renderInspector();
                }
                renderCanvas();
            } catch (e) {
                setStatus(e && e.message ? `Failed to load: ${e.message}` : 'Failed to load.', true);
            }
        }

        async function renderDetail() {
            detailBox.innerHTML = '';
            const currentType = typeSelect.value;
            if (currentType === 'file') {
                const fileSelect = document.createElement('select');
                fileSelect.className = 'panel-select';
                const files = await ensureDataFilesList();
                files.forEach(f => {
                    const o = document.createElement('option');
                    o.value = f; o.textContent = f;
                    if (src.type === 'file' && src.path === f) o.selected = true;
                    fileSelect.appendChild(o);
                });
                detailBox.appendChild(fileSelect);
                const loadBtn = document.createElement('button');
                loadBtn.type = 'button';
                loadBtn.className = 'panel-btn';
                loadBtn.textContent = 'Load';
                loadBtn.addEventListener('click', () => {
                    block.config[field.name] = { type: 'file', path: fileSelect.value };
                    loadAndPreview(block.config[field.name]);
                });
                detailBox.appendChild(loadBtn);
            } else if (currentType === 'url') {
                const urlInput = document.createElement('input');
                urlInput.type = 'text';
                urlInput.className = 'panel-input';
                urlInput.placeholder = 'https://…';
                urlInput.value = src.type === 'url' ? (src.url || '') : '';
                detailBox.appendChild(urlInput);
                const loadBtn = document.createElement('button');
                loadBtn.type = 'button';
                loadBtn.className = 'panel-btn';
                loadBtn.textContent = 'Load';
                loadBtn.addEventListener('click', () => {
                    block.config[field.name] = { type: 'url', url: urlInput.value.trim() };
                    loadAndPreview(block.config[field.name]);
                });
                detailBox.appendChild(loadBtn);
            } else {
                block.config[field.name] = null;
                delete sampleDataByBlock[block.id];
                setStatus('Showing placeholder sample data.');
                renderCanvas();
            }
        }

        typeSelect.addEventListener('change', renderDetail);
        renderDetail();
        return box;
    }

    // ── Public API ────────────────────────────────────────────────────

    function getPageSpec() {
        return { blocks: pageSpec.blocks };
    }

    function reset() {
        pageSpec = { blocks: [] };
        selectedBlockId = null;
        renderCanvas();
        renderInspector();
    }

    return { init, getPageSpec, reset };
})();
