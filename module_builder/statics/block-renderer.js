// block-renderer.js — pure functions: block spec -> DOM node.
// Mirrors the markup/classes file_templates.py emits server-side (.vce-table,
// .card, .kpi-chip, .toggle-switch, .sub-toolbar, .rail-btn) so the live
// canvas preview looks like the eventual generated page, not an approximation.
(function (global) {
    'use strict';

    function el(tag, attrs, children) {
        const e = document.createElement(tag);
        if (attrs) {
            for (const k in attrs) {
                if (k === 'class') e.className = attrs[k];
                else e.setAttribute(k, attrs[k]);
            }
        }
        (children || []).forEach(c => { if (c) e.appendChild(c); });
        return e;
    }

    function text(tag, className, str) {
        const e = document.createElement(tag);
        if (className) e.className = className;
        e.textContent = str == null ? '' : String(str);
        return e;
    }

    function iconSvg(iconId, iconsById, size) {
        size = size || 16;
        const icon = (iconsById && iconsById[iconId]) || { svg: '' };
        const span = document.createElement('span');
        span.className = 'mb-inline-icon';
        span.innerHTML = '<svg width="' + size + '" height="' + size +
            '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" ' +
            'stroke-linecap="round" stroke-linejoin="round">' + (icon.svg || '') + '</svg>';
        return span;
    }

    // ── Sample data (placeholder, until Phase C binds a real source) ──────

    function samplePlaceholder(col, i) {
        switch (col.format || 'text') {
            case 'number': return (i * 10);
            case 'date': return '2026-0' + Math.min(i, 9) + '-1' + Math.min(i, 9);
            default: return (col.name || 'Value') + ' ' + i;
        }
    }

    function sampleRowsFor(columns) {
        const rows = [];
        for (let i = 1; i <= 3; i++) {
            const row = {};
            columns.forEach(col => { row[col.name] = samplePlaceholder(col, i); });
            rows.push(row);
        }
        return rows;
    }

    // ── Per-block-type renderers ───────────────────────────────────────

    function renderTitle(cfg) {
        const tag = cfg.size || 'h2';
        return text(tag, 'mb-canvas-title', cfg.text || '');
    }

    function renderCards(cfg) {
        const wrap = el('div', { class: 'mb-cards-row' });
        const items = cfg.items || [];
        if (!items.length) {
            wrap.appendChild(text('div', 'mb-canvas-empty', 'No cards added — use the inspector to add one.'));
            return wrap;
        }
        items.forEach(item => {
            const card = el('div', { class: 'card' });
            if (cfg.style === 'grid') {
                card.appendChild(text('div', '', (item.label || 'Card') + ': ' + (item.value || '')));
            } else {
                const chip = el('div', { class: 'kpi-chip' });
                chip.appendChild(text('span', 'kpi-val', item.value || '0'));
                chip.appendChild(document.createTextNode(' ' + (item.label || '')));
                card.appendChild(chip);
            }
            wrap.appendChild(card);
        });
        return wrap;
    }

    function renderChips(cfg) {
        const wrap = el('div', { class: 'mb-chips-row' });
        const items = cfg.items || [];
        if (!items.length) {
            wrap.appendChild(text('div', 'mb-canvas-empty', 'No chips added — use the inspector to add one.'));
            return wrap;
        }
        items.forEach(item => {
            wrap.appendChild(text('span', 'mb-chip mb-chip-' + (item.variant || 'status'), item.label || ''));
        });
        return wrap;
    }

    function renderToolbar(cfg, iconsById) {
        const wrap = el('div', { class: 'sub-toolbar mb-canvas-toolbar' });
        const left = el('div', { class: 'sub-toolbar-left' });
        if (cfg.search) left.appendChild(el('input', { class: 'toolbar-search-input', type: 'text', placeholder: 'Search…' }));
        (cfg.buttons || []).forEach(b => {
            const btn = el('button', { class: 'secondary-btn' }, [iconSvg(b.icon_id, iconsById, 14)]);
            btn.appendChild(document.createTextNode(' ' + (b.label || '')));
            left.appendChild(btn);
        });
        const right = el('div', { class: 'sub-toolbar-right' });
        if (cfg.upload) right.appendChild(text('button', 'secondary-btn', 'Upload'));
        if (cfg.download) right.appendChild(text('button', 'primary-btn', 'Download'));
        wrap.appendChild(left);
        wrap.appendChild(right);
        if (!cfg.search && !cfg.upload && !cfg.download && !(cfg.buttons || []).length) {
            wrap.appendChild(text('div', 'mb-canvas-empty', 'No toolbar buttons enabled yet.'));
        }
        return wrap;
    }

    function renderSwitches(cfg) {
        const wrap = el('div', { class: 'mb-switches-list' });
        const items = cfg.items || [];
        if (!items.length) {
            wrap.appendChild(text('div', 'mb-canvas-empty', 'No switches added — use the inspector to add one.'));
            return wrap;
        }
        items.forEach(item => {
            const row = el('div', { class: 'mb-switch-row' });
            const label = el('label', { class: 'toggle-switch' });
            const input = el('input', { type: 'checkbox' });
            if (item.default) input.setAttribute('checked', 'checked');
            label.appendChild(input);
            label.appendChild(el('span', { class: 'toggle-slider' }));
            row.appendChild(label);
            row.appendChild(text('span', 'mb-switch-label', item.label || ''));
            wrap.appendChild(row);
        });
        return wrap;
    }

    function renderRailPanel(cfg, iconsById) {
        const wrap = el('div', { class: 'mb-rail-preview' });
        wrap.appendChild(el('div', { class: 'mb-rail-preview-icon' }, [iconSvg(cfg.icon_id, iconsById, 20)]));
        const body = el('div', { class: 'mb-rail-preview-body' });
        body.appendChild(text('div', 'mb-rail-preview-title', cfg.title || 'Panel'));
        body.appendChild(text('div', 'mb-rail-preview-type', 'Fly-rail panel · ' + (cfg.content_type || 'blank')));
        wrap.appendChild(body);
        return wrap;
    }

    function formatCellValue(row, col) {
        const fmt = col.format || 'text';
        if (fmt === 'formula') {
            return window.FormulaEngine ? window.FormulaEngine.evaluate(col.options || '', row) : '';
        }
        const raw = row[col.name];
        if (!window.FormulaEngine) return raw;
        if (fmt === 'date') {
            return window.FormulaEngine.applyColumnFormat(raw, 'date', { pattern: col.options || '%Y-%m-%d' });
        }
        if (fmt === 'url') {
            let opts = {};
            const o = col.options || '';
            if (o.startsWith('param:')) opts = { mode: 'param', param: o.slice(6) };
            else if (o === 'domain') opts = { mode: 'domain' };
            return window.FormulaEngine.applyColumnFormat(raw, 'url', opts);
        }
        if (fmt === 'name' || fmt === 'number') {
            return window.FormulaEngine.applyColumnFormat(raw, fmt);
        }
        return raw;
    }

    function renderTable(cfg, iconsById, sampleRowsOverride) {
        const wrap = el('div', { class: 'mb-table-wrap' });
        if (cfg.title) wrap.appendChild(text('div', 'mb-block-title', cfg.title));
        const columns = (cfg.columns && cfg.columns.length) ? cfg.columns : [{ name: 'Column A' }, { name: 'Column B' }];
        const table = el('table', { class: 'vce-table' });
        const thead = el('thead');
        const headRow = el('tr');
        columns.forEach(col => headRow.appendChild(text('th', cfg.sortable ? 'vce-sortable' : '', col.name)));
        thead.appendChild(headRow);
        table.appendChild(thead);

        const tbody = el('tbody');
        const rows = (sampleRowsOverride && sampleRowsOverride.length) ? sampleRowsOverride : sampleRowsFor(columns);
        rows.forEach(row => {
            const tr = el('tr');
            columns.forEach(col => {
                const val = formatCellValue(row, col);
                tr.appendChild(text('td', '', val == null ? '' : val));
            });
            tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        wrap.appendChild(table);

        if (cfg.pagination === 'classic') {
            const pag = el('div', { class: 'pagination-controls' });
            pag.appendChild(text('button', 'page-btn', '‹'));
            pag.appendChild(text('span', 'page-info', 'Page 1 of 1'));
            pag.appendChild(text('button', 'page-btn', '›'));
            wrap.appendChild(pag);
        }
        return wrap;
    }

    function renderBlock(block, ctx) {
        ctx = ctx || {};
        const iconsById = ctx.iconsById || {};
        const cfg = block.config || {};
        switch (block.type) {
            case 'title': return renderTitle(cfg);
            case 'table': return renderTable(cfg, iconsById, ctx.sampleRows);
            case 'cards': return renderCards(cfg);
            case 'chips': return renderChips(cfg);
            case 'toolbar': return renderToolbar(cfg, iconsById);
            case 'switches': return renderSwitches(cfg);
            case 'rail_panel': return renderRailPanel(cfg, iconsById);
            default: return text('div', 'mb-canvas-empty', 'Unknown block type: ' + block.type);
        }
    }

    global.BlockRenderer = { renderBlock, iconSvg, el, text, sampleRowsFor };
})(window);
