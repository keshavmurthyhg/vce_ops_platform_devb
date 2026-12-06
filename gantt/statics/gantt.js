/* ═══════════════════════════════════════════════════
   GANTT CHART MODULE  —  gantt.js
═══════════════════════════════════════════════════ */

const Gantt = (() => {

    /* ── State ──────────────────────────────────── */
    let _items      = [];
    let _daysBefore = 14;
    let _daysAfter  = 14;
    let _collapsed  = {};        // { category: bool }
    let _catFilter  = new Set(['incident','vendor_ticket','azure','integration','support']);
    let _stFilter   = new Set(['open','in_progress','resolved','blocked']);
    let _ownerFilter   = null;   // null = all owners; Set<string> = whitelist
    let _srcTypeFilter = null;   // null = all source_types; Set<string> = whitelist
    let _ctxItemId  = null;
    let _sortBy     = 'date';    // 'date' | 'priority' | 'status' | 'owner' | 'type'

    /* Hardcoded team members shown in the owner filter panel. */
    const _TEAM_MEMBERS = [
        'Keshava Murthy HG',
        'Keshavamurthy Hg',
        'Maciej Pilch',
        'Pardeep Singh',
        'Pradnya Shinde',
        'Praveen Patil',
        'Ramesh Sh',
        'Surendranath Reddy',
        'Surendranath Reddy Suram',
        'Surendranath Suram',
    ];

    /* ── Category / status metadata ─────────────── */
    const CATS = [
        { key: 'incident',      label: 'Incidents / SNOW',     stripe: 'g-stripe-incident',      bar: 'g-bar-incident',      hdr: 'g-cat-incident'      },
        { key: 'vendor_ticket', label: 'Vendor Tickets',       stripe: 'g-stripe-vendor_ticket', bar: 'g-bar-vendor_ticket', hdr: 'g-cat-vendor_ticket' },
        { key: 'azure',         label: 'Azure Bugs & Stories', stripe: 'g-stripe-azure',         bar: 'g-bar-azure',         hdr: 'g-cat-azure'         },
        { key: 'integration',   label: 'Integration Failures', stripe: 'g-stripe-integration',   bar: 'g-bar-integration',   hdr: 'g-cat-integration'   },
        { key: 'support',       label: 'Support Emails',       stripe: 'g-stripe-support',       bar: 'g-bar-support',       hdr: 'g-cat-support'       },
    ];

    const STATUS = {
        open:        { label: 'Open',        cls: 'g-badge-open'        },
        in_progress: { label: 'In Progress', cls: 'g-badge-in_progress' },
        resolved:    { label: 'Resolved',    cls: 'g-badge-resolved'    },
        blocked:     { label: 'On Hold',     cls: 'g-badge-blocked'     },
    };

    /* Sort precedence — most urgent/active first */
    const _PRIORITY_ORDER = { P1: 1, P2: 2, P3: 3, P4: 4 };
    const _STATUS_ORDER   = { blocked: 1, in_progress: 2, open: 3, resolved: 4 };

    /* ── Sort ───────────────────────────────────── */
    function setSortBy(val) {
        _sortBy = val || 'date';
        render();
    }

    function _sortItems(items) {
        const sorted = items.slice();
        const byDate = (a, b) => (a.start_date || '').localeCompare(b.start_date || '');
        switch (_sortBy) {
            case 'priority':
                sorted.sort((a, b) =>
                    (_PRIORITY_ORDER[a.priority] || 9) - (_PRIORITY_ORDER[b.priority] || 9) || byDate(a, b));
                break;
            case 'status':
                sorted.sort((a, b) =>
                    (_STATUS_ORDER[a.status] || 9) - (_STATUS_ORDER[b.status] || 9) || byDate(a, b));
                break;
            case 'owner':
                sorted.sort((a, b) =>
                    (a.created_by || a.owner || '').localeCompare(b.created_by || b.owner || '') || byDate(a, b));
                break;
            case 'type':
                sorted.sort((a, b) =>
                    (a.item_type || '').localeCompare(b.item_type || '') || byDate(a, b));
                break;
            case 'date':
            default:
                sorted.sort(byDate);
        }
        return sorted;
    }

    /* ── Date helpers ───────────────────────────── */
    function todayStr() {
        return new Date().toISOString().slice(0, 10);
    }

    function buildDateRange() {
        const dates = [];
        const base  = new Date();
        base.setHours(0, 0, 0, 0);
        const start = new Date(base);
        start.setDate(start.getDate() - _daysBefore);
        const end = new Date(base);
        end.setDate(end.getDate() + _daysAfter);
        const cur = new Date(start);
        while (cur <= end) {
            dates.push(cur.toISOString().slice(0, 10));
            cur.setDate(cur.getDate() + 1);
        }
        return dates;
    }

    function fmtFull(d) {
        return new Date(d + 'T00:00:00').toLocaleDateString('en-US',
            { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' });
    }

    function fmtShort(d) {
        return new Date(d + 'T00:00:00').toLocaleDateString('en-US',
            { month: 'short', day: 'numeric' });
    }

    function dayName(d)  { return new Date(d + 'T00:00:00').toLocaleDateString('en-US', { weekday: 'short' }); }
    function dayNum(d)   { return new Date(d + 'T00:00:00').getDate(); }
    function monName(d)  { return new Date(d + 'T00:00:00').toLocaleDateString('en-US', { month: 'short' }); }
    function isWeekend(d){ const w = new Date(d + 'T00:00:00').getDay(); return w === 0 || w === 6; }

    function inRange(d, start, end) {
        if (!start) return false;
        if (d < start) return false;
        if (end && d > end) return false;
        return true;
    }

    /* ── HTML helpers ───────────────────────────── */
    function esc(s) {
        return String(s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
    }
    function escAttr(s) { return esc(s).replace(/'/g,'&#39;'); }

    /* Render item.ref_links (a vendor ticket may hold several comma-separated
       PTC case numbers) as individually clickable links. Returns null when
       there's nothing to split (i.e. fewer than 2 links) so callers fall
       back to their existing single-ref rendering. */
    function _refLinksHtml(item) {
        if (!item.ref_links || item.ref_links.length < 2) return null;
        return item.ref_links.map(rl => rl.url
            ? `<a class="g-item-ref g-item-ref-link" href="${escAttr(rl.url)}" target="_blank" rel="noopener noreferrer" title="Open ${escAttr(rl.ref)}" onclick="event.stopPropagation()">${esc(rl.ref)}</a>`
            : `<span class="g-item-ref">${esc(rl.ref)}</span>`
        ).join(', ');
    }

    /* ── Toast (small, self-contained — no existing toast component here) ── */
    function _showToast(msg, type) {
        let t = document.getElementById('ganttToast');
        if (!t) {
            t = document.createElement('div');
            t.id = 'ganttToast';
            t.style.cssText = 'position:fixed;bottom:24px;right:24px;z-index:99997;max-width:420px;padding:12px 18px;border-radius:10px;font-size:13px;font-weight:600;box-shadow:0 4px 20px rgba(0,0,0,.18);transition:opacity .4s;cursor:pointer;display:none;color:#fff;';
            t.onclick = () => { t.style.opacity = '0'; setTimeout(() => { t.style.display = 'none'; }, 400); };
            document.body.appendChild(t);
        }
        const bg = { info: '#1e3a5f', success: '#16a34a', warning: '#d97706', error: '#dc2626' };
        t.style.background = bg[type] || bg.info;
        t.style.display = 'block';
        t.style.opacity = '1';
        t.textContent = msg;
        clearTimeout(t._t);
        t._t = setTimeout(() => { t.style.opacity = '0'; setTimeout(() => { t.style.display = 'none'; }, 400); }, 6000);
    }

    /* Support Email -> reply. A server-side "open in Outlook" (COM automation)
       used to handle this, but that only ever opened Outlook on whichever
       machine runs the Flask server — broken for every other user on a
       shared/remote deployment. mailto: opens in *this* browser's own
       configured mail client instead, which works the same for everyone;
       the tradeoff is it composes a new email to the sender rather than
       reopening the original received item/thread. */
    function openSupportEmail(email, subject) {
        if (!email) {
            _showToast("No sender address captured for this email. Re-sync to pick up new items.", 'warning');
            return;
        }
        const params = subject ? `?subject=${encodeURIComponent('RE: ' + subject)}` : '';
        window.location.href = `mailto:${email}${params}`;
    }

    /* Integration Failure -> Windchill. No OID/deep-link is available from
       the collected data (just a plain object number), so — same pattern as
       operations_center/windchill_monitoring — copy the number to the
       clipboard and open Windchill's home page; the user pastes it into the
       global search box, presses Enter, then clicks the matching row. */
    const WINDCHILL_HOME_URL = 'https://vcewindchill.got.volvo.net/Windchill';
    function openInWindchill(number) {
        if (!number || number === '—' || number === '-' || number === 'N/A') return;
        // Copy BEFORE opening the new tab — window.open() shifts focus away
        // from this page, and the execCommand('copy') fallback (used on
        // plain-HTTP origins where navigator.clipboard doesn't exist) only
        // works while this document still has focus.
        const copyPromise = copyToClipboard(number);
        window.open(WINDCHILL_HOME_URL, '_blank');
        copyPromise.then(ok => {
            _showToast(ok
                ? `Copied "${number}" — paste into Windchill's search box, press Enter, then click the matching row in the results`
                : `Couldn't copy "${number}" automatically — select and copy it manually, then paste into Windchill's search box`,
            ok ? 'info' : 'warning');
        });
    }

    /* ── API ────────────────────────────────────── */
    async function api(url, opts = {}) {
        const r = await fetch(url, { headers: {'Content-Type':'application/json'}, ...opts });
        if (!r.ok) {
            const text = await r.text();
            let message = text;
            try { message = JSON.parse(text).error || text; } catch (e) { /* not JSON — use raw text */ }
            throw new Error(message);
        }
        return r.json();
    }

    /* ── Sync from ops center then load ────────── */
    /* Drives the shared sidebar Processing Status bar via the global
       updateProcessingStatus(message, detail, state) from common.js —
       same convention excel_merge.js/gz_reader.js/etc. use — instead of
       Gantt's own main-content loading overlay. */
    async function syncAndLoad() {
        updateProcessingStatus(STATUS_MESSAGES.PROCESSING, 'Syncing from Operations Center…', 'processing');
        try {
            const res  = await fetch('/api/gantt/sync', { method: 'POST' });
            const info = await res.json();
            if (info.added > 0) {
                console.log(`Gantt sync: ${info.added} new item(s) added from ops center`);
            }
        } catch (e) {
            console.warn('Gantt ops-center sync failed (loading saved data):', e);
        }
        await loadData();
    }

    /* ── Load ───────────────────────────────────── */
    async function loadData() {
        const empty = document.getElementById('ganttEmpty');
        const outer = document.getElementById('ganttOuter');

        updateProcessingStatus(STATUS_MESSAGES.PROCESSING, 'Loading chart data…', 'processing');
        if (empty) empty.classList.add('hidden');
        if (outer) outer.classList.add('hidden');

        try {
            const data = await api('/api/gantt/data');
            _items = data.items || [];
            render();
            _updateSubtitle();
            _updateSyncList();
            _updateOwnerPanel();
            updateProcessingStatus(STATUS_MESSAGES.READY,
                `Loaded ${_items.length} item${_items.length === 1 ? '' : 's'}`, 'completed');

            /* Deep link from the Checklist module: /gantt?focus=<item-id> */
            const focusId = new URLSearchParams(window.location.search).get('focus');
            if (focusId) {
                history.replaceState(null, '', window.location.pathname);
                setTimeout(() => focusItem(focusId), 150);
            }
        } catch(e) {
            console.error('Gantt load failed', e);
            updateProcessingStatus(STATUS_MESSAGES.ERROR,
                'Failed to load chart data: ' + (e.message || 'network error'), 'failed');
        }
    }

    /* ══════════════════════════════════════════════
       RENDER
    ══════════════════════════════════════════════ */
    function render() {
        const table = document.getElementById('ganttTable');
        const empty = document.getElementById('ganttEmpty');
        const outer = document.getElementById('ganttOuter');

        if (_items.length === 0) {
            table.innerHTML = '';
            outer.classList.add('hidden');
            empty.classList.remove('hidden');
            return;
        }

        empty.classList.add('hidden');
        outer.classList.remove('hidden');

        const dates    = buildDateRange();
        const today    = todayStr();
        const totalCols = dates.length + 1;   // +1 for info column

        let html = '';

        /* ── THEAD ────────────────────────────────── */
        html += '<thead><tr>';
        const allCollapsed = _allCategoriesCollapsed();
        html += `<th class="th-label gantt-col-sticky" style="width:320px;min-width:320px">
                   <span style="font-size:10px;opacity:.7;letter-spacing:.03em">CATEGORY / ITEM</span>
                   <button class="g-collapse-all-btn" onclick="Gantt.toggleAllCategories()"
                           title="${allCollapsed ? 'Expand every category' : 'Collapse every category'}">
                     ${allCollapsed ? '▸ Expand All' : '▾ Collapse All'}
                   </button>
                 </th>`;

        for (const d of dates) {
            const cls = ['th-day',
                isWeekend(d) ? 'th-weekend' : '',
                d === today  ? 'th-today'   : '',
            ].filter(Boolean).join(' ');
            html += `<th class="${cls}" title="${esc(fmtFull(d))}">
                       <span class="th-day-name">${esc(dayName(d))}</span>
                       <span class="th-day-num">${dayNum(d)}</span>
                       <span class="th-day-mon">${esc(monName(d))}</span>
                     </th>`;
        }
        html += '</tr></thead>';

        /* ── TBODY ────────────────────────────────── */
        html += '<tbody>';

        for (const cat of CATS) {
            const allCatItems = _items.filter(i => i.category === cat.key);
            if (allCatItems.length === 0) continue;

            const visItems  = allCatItems.filter(i =>
                _catFilter.has(i.category) && _stFilter.has(i.status)
                && _ownerMatch(i) && _srcTypeMatch(i));
            const collapsed = !!_collapsed[cat.key];
            const colCls    = collapsed ? 'g-collapsed' : '';

            /* Category header */
            html += `<tr class="g-cat-row ${cat.hdr} ${colCls}" data-cat="${cat.key}">
                       <td colspan="${totalCols}"
                           onclick="Gantt.toggleCategory('${cat.key}')">
                         <span class="g-cat-label-sticky">
                           <i class="g-cat-chevron">▾</i>
                           ${esc(cat.label)}
                           <span class="g-cat-count">(${visItems.length} of ${allCatItems.length})</span>
                         </span>
                         <span class="g-cat-hint">${collapsed ? 'Click to expand' : 'Click to collapse'}</span>
                       </td>
                     </tr>`;

            /* Item rows */
            for (const item of _sortItems(allCatItems)) {
                const hidden = collapsed
                    || !_catFilter.has(item.category)
                    || !_stFilter.has(item.status)
                    || !_ownerMatch(item)
                    || !_srcTypeMatch(item);
                const hidCls = hidden ? 'g-hidden' : '';

                const sm   = STATUS[item.status] || { label: item.status, cls: '' };
                const pCls = item.priority ? `g-p${item.priority[1] || '2'}` : '';
                const dp   = item.daily_progress || {};

                html += `<tr class="g-item-row ${hidCls}"
                             data-id="${item.id}" data-cat="${item.category}">`;

                /* Info cell */
                const multiRefHtml = _refLinksHtml(item);
                const refHtml = item.category === 'support' && item.email && window.IS_ADMIN
                    ? `<span class="g-item-ref g-item-ref-link" title="Reply: ${escAttr(item.title || '')}" onclick="event.stopPropagation(); Gantt.openSupportEmail('${escAttr(item.email)}','${escAttr(item.title || '')}')">${esc(item.ref)}</span>`
                    : (multiRefHtml !== null
                        ? multiRefHtml
                        : (item.ref
                            ? (item.ref_url
                                ? `<a class="g-item-ref g-item-ref-link" href="${escAttr(item.ref_url)}" target="_blank" rel="noopener noreferrer" title="Open ${escAttr(item.ref)}" onclick="event.stopPropagation()">${esc(item.ref)}</a>`
                                : `<span class="g-item-ref">${esc(item.ref)}</span>`)
                            : ''));
                const typeHtml = item.item_type
                    ? `<span class="g-item-vendor-ref" title="Work item type">${esc(item.item_type)}</span>`
                    : '';
                const wcHtml = (item.category === 'integration' && item.object_number)
                    ? `<span class="g-item-ref g-item-ref-link" title="Open ${escAttr(item.object_number)} in Windchill" onclick="event.stopPropagation(); Gantt.openInWindchill('${escAttr(item.object_number)}')">${esc(item.object_number)}</span>`
                    : '';

                /* Integration failures: name + part# + priority + status on
                   one line (e.g. "KOLA 12345678 P2 Open"), the actual error
                   text below it — instead of the generic title-then-badges
                   layout, since the integration name is more useful up top
                   than the long error text (in item.title). WM-transaction
                   items key their sync/dedup on `ref` (a unique TX-... id),
                   so the readable name lives in `integration_name` instead —
                   prefer that, falling back to `ref` for OPS-CSV-sourced
                   items where the two are the same value anyway. */
                const integrationName = item.integration_name || item.ref;
                const infoInner = item.category === 'integration'
                    ? `<div class="g-item-title g-item-integration-head">
                         <span class="g-item-ref">${esc(integrationName || '—')}</span>
                         ${wcHtml}
                         ${item.priority ? `<span class="g-item-priority ${pCls}">${esc(item.priority)}</span>` : ''}
                         <span class="g-badge ${sm.cls}">${sm.label}</span>
                       </div>
                       <div class="g-item-meta g-item-error-text" title="${escAttr(item.title || '')}">${esc(item.title || '')}</div>`
                    : `<div class="g-item-title" title="${escAttr(item.title || '')}">${esc(item.title || '—')}</div>
                       <div class="g-item-meta">
                         ${refHtml}
                         ${wcHtml}
                         ${typeHtml}
                         <span class="g-badge ${sm.cls}">${sm.label}</span>
                         ${item.priority ? `<span class="g-item-priority ${pCls}">${esc(item.priority)}</span>` : ''}
                         ${item.owner   ? `<span class="g-item-owner">· ${esc(item.owner)}</span>` : ''}
                       </div>`;

                html += `<td class="g-info-cell gantt-col-sticky"
                             onclick="Gantt.openItemEdit('${item.id}')"
                             oncontextmenu="Gantt.showCtx(event,'${item.id}')">
                           <div class="g-info-stripe ${cat.stripe}"></div>
                           <div class="g-info-inner">
                             ${infoInner}
                           </div>
                         </td>`;

                /* Day cells */
                const itemEnd = item.end_date || (item.status === 'resolved' ? (item.updated_at || '').slice(0,10) : today);

                for (const d of dates) {
                    const active  = inRange(d, item.start_date, itemEnd);
                    const hasProg = Object.prototype.hasOwnProperty.call(dp, d);
                    const prog    = hasProg ? dp[d] : null;
                    const progSt  = prog ? prog.status : null;
                    const comment = prog ? (prog.comment || '') : '';
                    const tip     = comment
                        ? `${fmtShort(d)}: ${comment.substring(0,100)}${comment.length > 100 ? '…' : ''}`
                        : fmtFull(d);

                    const weekend  = isWeekend(d);
                    const selectable = !weekend || hasProg;

                    const cls = ['g-day-cell'];
                    if (weekend) cls.push('g-day-weekend');
                    if (weekend && !hasProg) cls.push('g-day-disabled');
                    if (d === today)  cls.push('g-day-today');
                    if (hasProg) {
                        cls.push(progSt ? `g-prog-${progSt}` : cat.bar);
                    } else if (active) {
                        cls.push(cat.bar);
                    }

                    const cellTip = selectable ? tip : `${fmtFull(d)} — weekend, not tracked`;

                    html += `<td class="${cls.join(' ')}"
                                 title="${escAttr(cellTip)}"
                                 ${selectable ? `onclick="Gantt.openProgress('${item.id}','${d}')"` : ''}>`;

                    if (hasProg) {
                        html += `<span class="g-note-icon">💬</span>`;
                    } else if (d === today && active) {
                        html += `<div class="g-today-stripe"></div>`;
                    }

                    html += '</td>';
                }

                html += '</tr>';
            }
        }

        html += '</tbody>';
        table.innerHTML = html;
    }

    /* ── Owner / source-type filter helpers ────── */
    function _ownerMatch(item) {
        // support emails and integration failures always show regardless of owner filter
        if (item.category === 'support' || item.category === 'integration') return true;
        if (_ownerFilter === null) return true;
        if (_ownerFilter.size === 0) return false;
        const o = (item.owner || '').trim();
        return o ? _ownerFilter.has(o) : _ownerFilter.has('__unassigned__');
    }

    function _srcTypeMatch(item) {
        if (_srcTypeFilter === null) return true;
        if (_srcTypeFilter.size === 0) return false;
        return _srcTypeFilter.has(item.source_type || '');
    }

    /* ── Populate the Owner filter panel (hardcoded team list) ─────── */
    function _updateOwnerPanel() {
        const el = document.getElementById('ownerFilterList');
        if (!el) return;

        let html = '';
        for (const owner of _TEAM_MEMBERS) {
            const checked = _ownerFilter === null || _ownerFilter.has(owner);
            html += `<label class="gantt-filter-row">
                       <input type="checkbox" ${checked ? 'checked' : ''}
                              data-owner="${escAttr(owner)}">
                       <span class="gantt-owner-dot gantt-owner-team"></span>
                       <span class="gantt-filter-owner">${esc(owner)}</span>
                     </label>`;
        }
        el.innerHTML = html;

        el.querySelectorAll('[data-owner]').forEach(cb => {
            cb.addEventListener('change', () => { _applyOwnerFilter(); render(); _updateSubtitle(); });
        });
    }

    function _applyOwnerFilter() {
        const all     = [...document.querySelectorAll('[data-owner]')];
        const checked = all.filter(cb => cb.checked);
        _ownerFilter  = checked.length === all.length
            ? null
            : new Set(checked.map(cb => cb.dataset.owner));
    }

    function _applySourceTypeFilter() {
        const all     = [...document.querySelectorAll('[data-srctype]')];
        const checked = all.filter(cb => cb.checked);
        _srcTypeFilter = checked.length === all.length
            ? null
            : new Set(checked.map(cb => cb.dataset.srctype));
    }

    /* ── Owner quick-select actions ─────────────── */
    function ownersSelectAll() {
        _ownerFilter = null;
        document.querySelectorAll('[data-owner]').forEach(cb => { cb.checked = true; });
        render(); _updateSubtitle();
    }

    function ownersClearAll() {
        _ownerFilter = new Set();
        document.querySelectorAll('[data-owner]').forEach(cb => { cb.checked = false; });
        render(); _updateSubtitle();
    }

    function ownersSelectTeam() {
        // The panel already shows only team members, so "Team Only" == Select All
        ownersSelectAll();
    }

    /* ── Subtitle ───────────────────────────────── */
    function _updateSubtitle() {
        const el = document.getElementById('ganttSubtitle');
        if (!el) return;
        const total = _items.length;
        const open  = _items.filter(i => i.status === 'open').length;
        const ip    = _items.filter(i => i.status === 'in_progress').length;
        const bl    = _items.filter(i => i.status === 'blocked').length;
        const res   = _items.filter(i => i.status === 'resolved').length;
        el.textContent =
            `${total} items · ${open} open · ${ip} in progress · ${bl} on hold · ${res} resolved`;
    }

    /* ── Sync list ──────────────────────────────── */
    function _updateSyncList() {
        const el = document.getElementById('syncList');
        if (!el) return;

        const active = _items.filter(i =>
            ['open','in_progress','blocked'].includes(i.status));

        if (active.length === 0) {
            el.innerHTML = '<p style="font-size:12px;color:#888;padding:4px 0">No active items — all clear!</p>';
            return;
        }

        const today = todayStr();
        let html = '';
        for (const cat of CATS) {
            const catItems = _sortItems(active.filter(i => i.category === cat.key));
            if (!catItems.length) continue;
            for (const item of catItems) {
                const dp          = item.daily_progress || {};
                const dates       = Object.keys(dp).sort().reverse();
                const latestDate  = dates[0];
                const latestNote  = latestDate ? (dp[latestDate].comment || '') : '';
                const daysActive  = item.start_date
                    ? Math.max(0, Math.floor((Date.now() - new Date(item.start_date + 'T00:00:00')) / 86400000))
                    : 0;
                const updatedToday = latestDate === today;

                const multiSyncRefHtml = item.ref_links && item.ref_links.length > 1
                    ? `<strong>${item.ref_links.map(rl => rl.url
                        ? `<a href="${escAttr(rl.url)}" target="_blank" rel="noopener noreferrer" style="color:inherit;text-decoration:underline;text-underline-offset:2px" onclick="event.stopPropagation()">${esc(rl.ref)}</a>`
                        : esc(rl.ref)).join(', ')}</strong> · `
                    : null;
                const syncRefHtml = item.category === 'integration'
                    ? `<strong>${esc(item.integration_name || item.ref || '')}</strong> · `
                    : (item.category === 'support' && item.email && window.IS_ADMIN
                        ? `<strong><span style="text-decoration:underline;text-underline-offset:2px;cursor:pointer" title="Reply: ${escAttr(item.title || '')}" onclick="event.stopPropagation(); Gantt.openSupportEmail('${escAttr(item.email)}','${escAttr(item.title || '')}')">${esc(item.ref)}</span></strong> · `
                        : (multiSyncRefHtml !== null
                            ? multiSyncRefHtml
                            : (item.ref
                                ? (item.ref_url
                                    ? `<strong><a href="${escAttr(item.ref_url)}" target="_blank" rel="noopener noreferrer" style="color:inherit;text-decoration:underline;text-underline-offset:2px" onclick="event.stopPropagation()">${esc(item.ref)}</a></strong> · `
                                    : `<strong>${esc(item.ref)}</strong> · `)
                                : '')));
                const syncWcHtml = (item.category === 'integration' && item.object_number)
                    ? `<strong><span style="text-decoration:underline;text-underline-offset:2px;cursor:pointer" title="Open in Windchill" onclick="event.stopPropagation(); Gantt.openInWindchill('${escAttr(item.object_number)}')">${esc(item.object_number)}</span></strong> · `
                    : '';

                html += `<div class="gantt-sync-item g-cat-${cat.key}">
                           <div class="gantt-sync-title">${esc(item.title)}</div>
                           <div class="gantt-sync-meta">
                             ${syncRefHtml}
                             ${syncWcHtml}
                             ${item.status.replace('_',' ')} · ${daysActive}d active
                             ${updatedToday ? ' · <strong style="color:#16a34a">✓ Updated today</strong>' : ''}
                           </div>
                           ${latestNote ? `<div class="gantt-sync-comment">"${esc(latestNote.substring(0,100))}${latestNote.length>100?'…':''}"</div>` : ''}
                         </div>`;
            }
        }
        el.innerHTML = html;
    }

    /* ══════════════════════════════════════════════
       TOGGLE CATEGORY
    ══════════════════════════════════════════════ */
    function toggleCategory(cat) {
        _collapsed[cat] = !_collapsed[cat];
        render();
    }

    function _catsWithItems() {
        return CATS.filter(cat => _items.some(i => i.category === cat.key));
    }

    /* True once every category that actually has items is collapsed —
       drives both the header button's label and what a click does next. */
    function _allCategoriesCollapsed() {
        const cats = _catsWithItems();
        return cats.length > 0 && cats.every(cat => !!_collapsed[cat.key]);
    }

    function toggleAllCategories() {
        const target = !_allCategoriesCollapsed();
        for (const cat of _catsWithItems()) _collapsed[cat.key] = target;
        render();
    }

    /* ══════════════════════════════════════════════
       SCROLL TO TODAY
    ══════════════════════════════════════════════ */
    function scrollToToday() {
        const th = document.querySelector('.th-today');
        if (th) th.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'center' });
    }

    /* ══════════════════════════════════════════════
       FOCUS A SPECIFIC ITEM  (deep link from Checklist)
    ══════════════════════════════════════════════ */
    function focusItem(itemId) {
        const item = _items.find(i => i.id === itemId);
        if (!item) return;

        closeAddItemModal();
        closeProgressModal();

        if (_collapsed[item.category]) _collapsed[item.category] = false;
        if (!_catFilter.has(item.category)) {
            _catFilter.add(item.category);
            const cb = document.querySelector(`[data-cat="${item.category}"]`);
            if (cb) cb.checked = true;
        }
        if (!_stFilter.has(item.status)) {
            _stFilter.add(item.status);
            const cb = document.querySelector(`[data-status="${item.status}"]`);
            if (cb) cb.checked = true;
        }
        render();

        setTimeout(() => {
            const row = document.querySelector(`tr.g-item-row[data-id="${CSS.escape(itemId)}"]`);
            if (!row) return;
            row.scrollIntoView({ behavior: 'smooth', block: 'center' });
            row.classList.add('g-row-focus-flash');
            setTimeout(() => row.classList.remove('g-row-focus-flash'), 2500);
        }, 80);
    }

    /* ══════════════════════════════════════════════
       DATE RANGE ADJUST
    ══════════════════════════════════════════════ */
    function adjustDateRange() {
        _daysBefore = Math.max(1, parseInt(document.getElementById('daysBefore').value) || 14);
        _daysAfter  = Math.max(1, parseInt(document.getElementById('daysAfter').value)  || 14);
        render();
    }

    /* ══════════════════════════════════════════════
       PROGRESS MODAL
    ══════════════════════════════════════════════ */
    function openProgress(itemId, dateStr) {
        const item = _items.find(i => i.id === itemId);
        if (!item) return;

        const dp       = item.daily_progress || {};
        const existing = dp[dateStr] || {};

        document.getElementById('progressItemId').value  = itemId;
        document.getElementById('progressDate').value    = dateStr;
        document.getElementById('progressModalDate').textContent = fmtFull(dateStr);
        document.getElementById('progressModalItem').textContent = item.title || '';
        document.getElementById('progressStatus').value  = existing.status  || '';
        document.getElementById('progressComment').value = existing.comment || '';

        /* Mirror the server's lock rules so the UI doesn't invite an edit
           that will just come back as a 403: resolved incidents freeze the
           note entirely (admins excepted); otherwise a note already saved
           on a previous day is read-only past that day. */
        const isAdmin      = !!window.IS_ADMIN;
        const resolvedLock = item.status === 'resolved' && !isAdmin;
        const staleLock     = !!existing.updated_at && existing.updated_at.slice(0, 10) !== todayStr() && !isAdmin;
        const locked        = resolvedLock || staleLock;

        document.getElementById('progressStatus').disabled  = locked;
        document.getElementById('progressComment').disabled = locked;
        document.getElementById('saveProgressBtn').disabled  = locked;

        const lockMsg = document.getElementById('progressLockMsg');
        lockMsg.classList.toggle('hidden', !locked);
        lockMsg.textContent = resolvedLock
            ? '🔒 This incident is resolved — only an admin can edit progress notes.'
            : (staleLock ? '🔒 This note is from a previous day and can no longer be edited.' : '');

        const clearBtn = document.getElementById('clearProgressBtn');
        clearBtn.classList.toggle('hidden', !dp[dateStr] || locked);

        /* Show previous notes for this item */
        const prevBlock = document.getElementById('prevNotesBlock');
        const prevList  = document.getElementById('prevNotesList');
        const prevDates = Object.keys(dp).filter(d => d !== dateStr).sort().reverse().slice(0, 5);
        if (prevDates.length > 0) {
            prevList.innerHTML = prevDates.map(d => `
                <div class="gantt-prev-note-row">
                    <span class="gantt-prev-note-date">${fmtShort(d)}</span>
                    <span class="gantt-prev-note-text">${esc(dp[d].comment || '—')}</span>
                </div>`).join('');
            prevBlock.classList.remove('hidden');
        } else {
            prevBlock.classList.add('hidden');
        }

        document.getElementById('progressOverlay').classList.remove('hidden');
        refreshChecklistBtnVisibility();
        if (!locked) setTimeout(() => document.getElementById('progressComment').focus(), 60);
    }

    function closeProgressModal() {
        document.getElementById('progressOverlay').classList.add('hidden');
    }

    async function saveProgress() {
        const itemId  = document.getElementById('progressItemId').value;
        const dateStr = document.getElementById('progressDate').value;
        const status  = document.getElementById('progressStatus').value;
        const comment = document.getElementById('progressComment').value.trim();

        const item = _items.find(i => i.id === itemId);

        /* Picking a status here is a quick way to update the item's live
           status (the "— Keep item status —" option is what skips this).
           Resolving goes through the same checklist nudge as the other
           two places that flip status to resolved — except SNOW incidents,
           which hand off to the closure pipeline (auto-RCA/checklist/gantt
           report + linked-item auto-resolve) instead of a plain status PUT. */
        if (item && status === 'resolved' && status !== item.status) {
            if (item.category === 'incident') {
                closeProgressModal();
                IncidentClosure.open(itemId, item.title);
                return;
            }
            const proceed = await _confirmChecklistBeforeResolve(itemId, item.title, item.category);
            if (!proceed) return;
        }

        try {
            await api('/api/gantt/progress', {
                method: 'POST',
                body: JSON.stringify({ item_id: itemId, date: dateStr, status, comment }),
            });

            if (item) {
                if (!item.daily_progress) item.daily_progress = {};
                if (comment || status) {
                    item.daily_progress[dateStr] = {
                        comment, status, updated_at: new Date().toISOString(),
                    };
                } else {
                    delete item.daily_progress[dateStr];
                }

                if (status && status !== item.status) {
                    const itemUpdates = { status };
                    if (status === 'resolved') itemUpdates.end_date = dateStr;
                    const updated = await api(`/api/gantt/item/${itemId}`, {
                        method: 'PUT',
                        body: JSON.stringify(itemUpdates),
                    });
                    Object.assign(item, updated);
                }
            }

            closeProgressModal();
            render();
            _updateSyncList();
        } catch(e) {
            alert('Failed to save note: ' + e.message);
        }
    }

    async function clearProgress() {
        const itemId  = document.getElementById('progressItemId').value;
        const dateStr = document.getElementById('progressDate').value;

        try {
            await api('/api/gantt/progress', {
                method: 'POST',
                body: JSON.stringify({ item_id: itemId, date: dateStr, status: '', comment: '' }),
            });

            const item = _items.find(i => i.id === itemId);
            if (item && item.daily_progress) delete item.daily_progress[dateStr];

            closeProgressModal();
            render();
            _updateSyncList();
        } catch(e) {
            alert('Failed to clear note: ' + e.message);
        }
    }

    /* ══════════════════════════════════════════════
       ADD / EDIT ITEM MODAL
    ══════════════════════════════════════════════ */
    function openAddItemModal(catPreset) {
        document.getElementById('editItemId').value         = '';
        document.getElementById('addItemModalTitle').textContent = 'Add New Item';
        document.getElementById('itemCategory').value       = catPreset || 'incident';
        document.getElementById('itemTitle').value          = '';
        document.getElementById('itemRef').value            = '';
        document.getElementById('itemStatus').value         = 'open';
        document.getElementById('itemPriority').value       = 'P2';
        document.getElementById('itemStartDate').value      = todayStr();
        document.getElementById('itemEndDate').value        = '';
        document.getElementById('itemOwner').value          = '';
        document.getElementById('itemTitle').classList.remove('g-error');
        document.getElementById('addItemOverlay').classList.remove('hidden');
        refreshChecklistBtnVisibility();
        setTimeout(() => document.getElementById('itemTitle').focus(), 60);
    }

    function openItemEdit(itemId) {
        const item = _items.find(i => i.id === itemId);
        if (!item) return;
        document.getElementById('editItemId').value         = item.id;
        document.getElementById('addItemModalTitle').textContent = 'Edit Item';
        document.getElementById('itemCategory').value       = item.category    || 'incident';
        document.getElementById('itemTitle').value          = item.title       || '';
        document.getElementById('itemRef').value            = item.ref         || '';
        document.getElementById('itemStatus').value         = item.status      || 'open';
        document.getElementById('itemPriority').value       = item.priority    || 'P2';
        document.getElementById('itemStartDate').value      = item.start_date  || todayStr();
        document.getElementById('itemEndDate').value        = item.end_date    || '';
        document.getElementById('itemOwner').value          = item.owner       || '';
        document.getElementById('itemTitle').classList.remove('g-error');
        document.getElementById('addItemOverlay').classList.remove('hidden');
        refreshChecklistBtnVisibility();
    }

    /* ══════════════════════════════════════════════
       CHECKLIST INTEGRATION
    ══════════════════════════════════════════════ */
    /* Checklist entry points only surface once an item is actually being
       resolved (or already is), rather than being visible for the whole
       lifetime of an incident — it's a resolve-time artifact. The checklist
       itself stays fillable earlier too, via the non-blocking pre-resolve
       nudge in _confirmChecklistBeforeResolve, which opens it directly. */
    function refreshChecklistBtnVisibility() {
        const editId = document.getElementById('editItemId').value;
        const editBtn = document.getElementById('editItemChecklistBtn');
        if (editId) {
            const nearResolve = document.getElementById('itemStatus').value === 'resolved';
            editBtn.classList.toggle('hidden', !nearResolve);
        } else {
            editBtn.classList.add('hidden');
        }

        const progressId = document.getElementById('progressItemId').value;
        const progressBtn = document.getElementById('progressChecklistBtn');
        if (progressId) {
            const item = _items.find(i => i.id === progressId);
            const nearResolve = document.getElementById('progressStatus').value === 'resolved'
                || (item && item.status === 'resolved');
            progressBtn.classList.toggle('hidden', !nearResolve);
        } else {
            progressBtn.classList.add('hidden');
        }
    }

    function openChecklistFromEdit() {
        const id = document.getElementById('editItemId').value;
        if (!id || !window.Checklist) return;
        Checklist.open(id, document.getElementById('itemTitle').value,
                        document.getElementById('itemCategory').value);
    }

    function openChecklistFromProgress() {
        const id = document.getElementById('progressItemId').value;
        const item = _items.find(i => i.id === id);
        if (!id || !item || !window.Checklist) return;
        Checklist.open(id, item.title, item.category);
    }

    /* Before flipping an item's status to Resolved, nudge toward reviewing
       its checklist (non-blocking — Fail states are advisory, not a gate,
       so this only warns and lets the user proceed either way). */
    async function _confirmChecklistBeforeResolve(id, title, category) {
        try {
            const params = new URLSearchParams({ title: title || '', category: category || '' });
            const res  = await fetch(`/api/checklist/${id}?${params}`);
            const data = await res.json();
            const s = data.summary;
            if (s.pending > 0 || s.fail > 0) {
                const reviewFirst = confirm(
                    `This incident's checklist isn't fully cleared yet ` +
                    `(${s.pending} pending, ${s.fail} failed).\n\n` +
                    `Click OK to review the checklist first, or Cancel to save anyway.`);
                if (reviewFirst) {
                    closeAddItemModal();
                    closeProgressModal();
                    Checklist.open(id, title, category);
                    return false;
                }
            }
        } catch (e) {
            console.warn('Checklist pre-check failed (continuing without it):', e);
        }
        return true;
    }

    function closeAddItemModal() {
        document.getElementById('addItemOverlay').classList.add('hidden');
    }

    async function saveItem() {
        const editId  = document.getElementById('editItemId').value;
        const titleEl = document.getElementById('itemTitle');
        const payload = {
            category:   document.getElementById('itemCategory').value,
            title:      titleEl.value.trim(),
            ref:        document.getElementById('itemRef').value.trim(),
            status:     document.getElementById('itemStatus').value,
            priority:   document.getElementById('itemPriority').value,
            start_date: document.getElementById('itemStartDate').value,
            end_date:   document.getElementById('itemEndDate').value || null,
            owner:      document.getElementById('itemOwner').value.trim(),
        };

        if (!payload.title) {
            titleEl.classList.add('g-error');
            titleEl.focus();
            return;
        }
        titleEl.classList.remove('g-error');

        if (editId && payload.status === 'resolved') {
            const existing = _items.find(i => i.id === editId);
            if (existing && existing.status !== 'resolved') {
                if (existing.category === 'incident') {
                    /* Save the other field edits (title/priority/dates/owner)
                       first, without flipping status, then hand off to the
                       closure pipeline for the actual resolve — it sets
                       status/end_date itself once the report generates. */
                    try {
                        const updated = await api(`/api/gantt/item/${editId}`, {
                            method: 'PUT',
                            body: JSON.stringify({ ...payload, status: existing.status }),
                        });
                        const idx = _items.findIndex(i => i.id === editId);
                        if (idx >= 0) _items[idx] = { ..._items[idx], ...updated };
                    } catch(e) {
                        alert('Failed to save item: ' + e.message);
                        return;
                    }
                    closeAddItemModal();
                    render();
                    IncidentClosure.open(editId, payload.title);
                    return;
                }
                const proceed = await _confirmChecklistBeforeResolve(editId, payload.title, payload.category);
                if (!proceed) return;
            }
        }

        try {
            if (editId) {
                const updated = await api(`/api/gantt/item/${editId}`, {
                    method: 'PUT',
                    body: JSON.stringify(payload),
                });
                const idx = _items.findIndex(i => i.id === editId);
                if (idx >= 0) _items[idx] = { ..._items[idx], ...updated };
            } else {
                const newItem = await api('/api/gantt/item', {
                    method: 'POST',
                    body: JSON.stringify(payload),
                });
                _items.push(newItem);
            }

            closeAddItemModal();
            render();
            _updateSubtitle();
            _updateSyncList();
        } catch(e) {
            alert('Failed to save item: ' + e.message);
        }
    }

    /* ══════════════════════════════════════════════
       CONTEXT MENU
    ══════════════════════════════════════════════ */
    function showCtx(e, itemId) {
        e.preventDefault();
        e.stopPropagation();
        _ctxItemId = itemId;

        const menu = document.getElementById('itemCtxMenu');
        menu.classList.remove('hidden');
        const x = Math.min(e.clientX, window.innerWidth  - 190);
        const y = Math.min(e.clientY, window.innerHeight - 150);
        menu.style.left = x + 'px';
        menu.style.top  = y + 'px';
    }

    function _hideCtx() {
        document.getElementById('itemCtxMenu').classList.add('hidden');
    }

    function editItemFromCtx() {
        _hideCtx();
        if (_ctxItemId) openItemEdit(_ctxItemId);
    }

    function addTodayProgress() {
        _hideCtx();
        if (_ctxItemId) openProgress(_ctxItemId, todayStr());
    }

    async function resolveItemFromCtx() {
        _hideCtx();
        if (!_ctxItemId) return;

        const item = _items.find(i => i.id === _ctxItemId);
        if (item && item.status !== 'resolved') {
            if (item.category === 'incident') {
                IncidentClosure.open(_ctxItemId, item.title);
                return;
            }
            const proceed = await _confirmChecklistBeforeResolve(_ctxItemId, item.title, item.category);
            if (!proceed) return;
        }

        try {
            const updated = await api(`/api/gantt/item/${_ctxItemId}`, {
                method: 'PUT',
                body: JSON.stringify({ status: 'resolved', end_date: todayStr() }),
            });
            const idx = _items.findIndex(i => i.id === _ctxItemId);
            if (idx >= 0) _items[idx] = { ..._items[idx], ...updated };
            render();
            _updateSubtitle();
            _updateSyncList();
        } catch(e) {
            alert('Failed to resolve: ' + e.message);
        }
    }

    async function deleteItemFromCtx() {
        _hideCtx();
        if (!_ctxItemId) return;
        const item = _items.find(i => i.id === _ctxItemId);
        if (!item) return;
        if (!confirm(`Delete "${item.title}"?\n\nThis will also remove all daily notes. This cannot be undone.`)) return;
        try {
            await api(`/api/gantt/item/${_ctxItemId}`, { method: 'DELETE' });
            _items = _items.filter(i => i.id !== _ctxItemId);
            render();
            _updateSubtitle();
            _updateSyncList();
        } catch(e) {
            alert('Failed to delete: ' + e.message);
        }
    }

    /* ══════════════════════════════════════════════
       FILTERS
    ══════════════════════════════════════════════ */
    function _bindFilters() {
        document.querySelectorAll('[data-cat]').forEach(cb => {
            cb.addEventListener('change', () => {
                const c = cb.dataset.cat;
                cb.checked ? _catFilter.add(c) : _catFilter.delete(c);
                render(); _updateSubtitle();
            });
        });
        document.querySelectorAll('[data-status]').forEach(cb => {
            cb.addEventListener('change', () => {
                const s = cb.dataset.status;
                cb.checked ? _stFilter.add(s) : _stFilter.delete(s);
                render(); _updateSubtitle();
            });
        });
        document.querySelectorAll('[data-srctype]').forEach(cb => {
            cb.addEventListener('change', () => { _applySourceTypeFilter(); render(); _updateSubtitle(); });
        });
    }

    /* ── Clear workspace (global rail broom button) ─────────────
       Resets every filter control back to its page-load default:
       all category/status/source-type checkboxes re-checked, owners
       re-selected, sort back to date, and the visible date window
       back to +/-14 days. */
    function clearFilters() {
        document.querySelectorAll('[data-cat]').forEach(cb => { cb.checked = true; });
        _catFilter = new Set(['incident', 'vendor_ticket', 'azure', 'integration', 'support']);

        document.querySelectorAll('[data-status]').forEach(cb => { cb.checked = true; });
        _stFilter = new Set(['open', 'in_progress', 'resolved', 'blocked']);

        document.querySelectorAll('[data-srctype]').forEach(cb => { cb.checked = true; });
        _srcTypeFilter = null;

        document.querySelectorAll('[data-owner]').forEach(cb => { cb.checked = true; });
        _ownerFilter = null;

        const sortSelect = document.getElementById('sortBySelect');
        if (sortSelect) sortSelect.value = 'date';
        _sortBy = 'date';

        const daysBefore = document.getElementById('daysBefore');
        if (daysBefore) daysBefore.value = 14;
        const daysAfter = document.getElementById('daysAfter');
        if (daysAfter) daysAfter.value = 14;
        _daysBefore = 14;
        _daysAfter = 14;

        render();
        _updateSubtitle();
        scrollToToday();
    }

    /* ══════════════════════════════════════════════
       DOWNLOAD
    ══════════════════════════════════════════════ */
    function downloadGantt()         { window.location.href = '/api/gantt/export/working'; }
    function downloadWorkingReport() { window.location.href = '/api/gantt/export/working'; }
    function downloadClosedReport()  { window.location.href = '/api/gantt/export/closed'; }

    /* ══════════════════════════════════════════════
       OVERLAY CLOSE HELPER  (click outside modal)
    ══════════════════════════════════════════════ */
    function overlayClose(e, overlayId) {
        if (e.target.id === overlayId) {
            document.getElementById(overlayId).classList.add('hidden');
        }
    }

    /* ══════════════════════════════════════════════
       KEYBOARD SUPPORT
    ══════════════════════════════════════════════ */
    function _bindKeys() {
        document.addEventListener('keydown', e => {
            if (e.key === 'Escape') {
                closeAddItemModal();
                closeProgressModal();
                _hideCtx();
            }
            /* Ctrl/Cmd+Enter to save in open modal */
            if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                if (!document.getElementById('progressOverlay').classList.contains('hidden')) {
                    saveProgress();
                } else if (!document.getElementById('addItemOverlay').classList.contains('hidden')) {
                    saveItem();
                }
            }
        });
    }

    /* ══════════════════════════════════════════════
       INIT
    ══════════════════════════════════════════════ */
    function init() {
        syncAndLoad();
        _bindFilters();
        _bindKeys();

        /* Close context menu on any click */
        document.addEventListener('click', () => _hideCtx());

        /* Scroll to today once data loads */
        setTimeout(scrollToToday, 800);
    }

    /* ── Public API ─────────────────────────────── */
    return {
        init,
        syncAndLoad,
        loadData,
        render,
        downloadGantt,
        downloadWorkingReport,
        downloadClosedReport,
        ownersSelectAll,
        ownersClearAll,
        ownersSelectTeam,
        setSortBy,
        toggleCategory,
        toggleAllCategories,
        clearFilters,
        scrollToToday,
        focusItem,
        adjustDateRange,
        openProgress,
        closeProgressModal,
        saveProgress,
        clearProgress,
        openAddItemModal,
        openItemEdit,
        closeAddItemModal,
        saveItem,
        openChecklistFromEdit,
        openChecklistFromProgress,
        refreshChecklistBtnVisibility,
        showCtx,
        editItemFromCtx,
        addTodayProgress,
        resolveItemFromCtx,
        deleteItemFromCtx,
        downloadGantt,
        overlayClose,
        openSupportEmail,
        openInWindchill,
    };

})();

/* ── Global shims for inline onclick handlers ── */
window.Gantt = Gantt;

function loadGanttData()          { Gantt.syncAndLoad(); }
function syncGanttData()          { Gantt.syncAndLoad(); }
function downloadGantt()          { Gantt.downloadWorkingReport(); }
function downloadWorkingReport()  { Gantt.downloadWorkingReport(); }
function downloadClosedReport()   { Gantt.downloadClosedReport(); }
function adjustDateRange()        { Gantt.adjustDateRange(); }
function scrollToToday()          { Gantt.scrollToToday(); }

// Global rail "Clear workspace" broom button (common/templates/main.html) calls
// clearWorkspace() — override the generic common.js version so it resets
// every category/status/source-type/owner filter checkbox back to checked.
function clearWorkspace()         { Gantt.clearFilters(); }
function openAddItemModal(cat)    { Gantt.openAddItemModal(cat); }
function closeAddItemModal()      { Gantt.closeAddItemModal(); }
function saveItem()               { Gantt.saveItem(); }
function closeProgressModal()     { Gantt.closeProgressModal(); }
function saveProgress()           { Gantt.saveProgress(); }
function clearProgress()          { Gantt.clearProgress(); }
function downloadGantt()          { Gantt.downloadGantt(); }
function overlayClose(e, id)      { Gantt.overlayClose(e, id); }
function editItemFromCtx()        { Gantt.editItemFromCtx(); }
function addTodayProgress()       { Gantt.addTodayProgress(); }
function resolveItemFromCtx()     { Gantt.resolveItemFromCtx(); }
function deleteItemFromCtx()      { Gantt.deleteItemFromCtx(); }
function openChecklistFromEdit()     { Gantt.openChecklistFromEdit(); }
function openChecklistFromProgress() { Gantt.openChecklistFromProgress(); }
window.GanttFocusItem = (id) => Gantt.focusItem(id);

/* Init as soon as DOM is ready — works whether script loads before or after DOMContentLoaded */
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => Gantt.init());
} else {
    Gantt.init();
}
