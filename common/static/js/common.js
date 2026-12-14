/* ======================================================
   OPS PLATFORM — COMMON JS
   Power BI-inspired layout interactions
====================================================== */

/* Any page can be loaded inside the Event Viewer floating window's iframe
   (see event_viewer_float.js) — when it is, hide the outer app shell
   (top bar / icon rail / fly panel) so only the page's own content shows,
   instead of nesting a whole second copy of the app chrome. */
if (window.self !== window.top) {
    document.documentElement.classList.add('embedded-frame');
}

/* ── Clipboard (works over plain HTTP too, not just HTTPS/localhost) ──
   navigator.clipboard only exists in a "secure context" (HTTPS or
   localhost) — on a plain-HTTP LAN/VPN address (e.g. what remote
   colleagues use to reach a shared server), it's simply undefined, so any
   code doing `if (navigator.clipboard) {...}` silently no-ops there while
   still telling the user "Copied!". copyToClipboard() falls back to the
   legacy execCommand('copy') hidden-textarea trick, which isn't gated by
   secure-context rules, and resolves to whether a copy actually happened
   so callers can show accurate success/failure feedback instead of
   assuming success. */
function copyToClipboard(text) {
    // Copy synchronously while the originating click still owns user
    // activation. Opening a target=_blank link can consume that activation
    // before the asynchronous Clipboard API promise is serviced.
    const fallbackCopied = _copyToClipboardFallback(text);
    if (window.isSecureContext && navigator.clipboard && navigator.clipboard.writeText) {
        return navigator.clipboard.writeText(text).then(() => true).catch(() => fallbackCopied);
    }
    return Promise.resolve(fallbackCopied);
}

function _copyToClipboardFallback(text) {
    try {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.left = '-9999px';
        ta.style.top = '0';
        document.body.appendChild(ta);
        ta.focus();
        ta.select();
        const ok = document.execCommand('copy');
        document.body.removeChild(ta);
        return ok;
    } catch (e) {
        return false;
    }
}

/* ── Waffle menu ──────────────────────────────────── */

function toggleWaffleMenu() {
    const menu    = document.getElementById('waffleMenu');
    const overlay = document.getElementById('waffleOverlay');
    const btn     = document.getElementById('waffleBtn');

    if (!menu) return;

    const isOpen = !menu.classList.contains('hidden');

    if (isOpen) {
        menu.classList.add('hidden');
        overlay.classList.add('hidden');
        btn.classList.remove('active');
    } else {
        menu.classList.remove('hidden');
        overlay.classList.remove('hidden');
        btn.classList.add('active');
    }
}

function closeWaffleMenu() {
    document.getElementById('waffleMenu')?.classList.add('hidden');
    document.getElementById('waffleOverlay')?.classList.add('hidden');
    document.getElementById('waffleBtn')?.classList.remove('active');
}

document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
        closeWaffleMenu();
        closeHelpDropdown();
        closeSettingsModal();
    }
});


/* ── Fly panel ────────────────────────────────────── */

let _activePanelId = null;
let _activeRailBtn = null;

/* Rail buttons previously displayed both the browser's native title bubble
   and our styled CSS tooltip. Move the label to one dedicated attribute and
   retain it as the accessible name, so every module gets one tooltip only. */
function _normalizeRailTooltips(root = document) {
    root.querySelectorAll('.rail-btn[title]').forEach(btn => {
        const label = btn.getAttribute('title');
        if (!label) return;
        btn.dataset.railTooltip = label;
        if (!btn.hasAttribute('aria-label')) btn.setAttribute('aria-label', label);
        btn.removeAttribute('title');
    });
}

/**
 * openFlyPanel(sectionId, btnEl, title)
 * Called by each rail-btn click.
 * Hides all panel sections, shows the requested one, opens the panel.
 */
function openFlyPanel(sectionId, btnEl, title) {
    const panel = document.getElementById('flyPanel');
    if (!panel) return;

    // Clicking the already-active icon toggles the panel closed
    if (_activePanelId === sectionId && panel.classList.contains('open')) {
        closeFlyPanel();
        return;
    }

    // Switch section visibility
    document.querySelectorAll('.panel-section').forEach(s => s.classList.remove('active'));
    const section = document.getElementById(sectionId);
    if (section) section.classList.add('active');

    // Update title
    const titleEl = document.getElementById('flyPanelTitle');
    if (titleEl) titleEl.textContent = title || 'Panel';

    // Mark active rail button
    if (_activeRailBtn) _activeRailBtn.classList.remove('rail-active');
    _activeRailBtn = btnEl;
    if (btnEl) btnEl.classList.add('rail-active');

    // Open panel
    panel.classList.add('open');
    _activePanelId = sectionId;
    _updateFlyPanelScrim(true);
}

function closeFlyPanel() {
    const panel = document.getElementById('flyPanel');
    if (panel) panel.classList.remove('open');

    if (_activeRailBtn) {
        _activeRailBtn.classList.remove('rail-active');
        _activeRailBtn = null;
    }
    _activePanelId = null;
    _updateFlyPanelScrim(false);
}

/**
 * Only themes whose fly-panel overlays content instead of pushing it
 * (currently "wc" — see common_wc.css) show a dim click-to-close scrim
 * behind the panel. Light/Dark/Snow push .main-area aside, so there's
 * nothing to dim.
 */
function _updateFlyPanelScrim(open) {
    const scrim = document.getElementById('flyPanelScrim');
    if (!scrim) return;
    const isOverlayTheme = document.documentElement.getAttribute('data-theme') === 'wc';
    scrim.classList.toggle('open', open && isOverlayTheme);
}

/* Outside-click-to-close for the "wc" overlay tray. The scrim itself is
   pointer-events:none (dim only) so this is what actually closes the
   panel — checked separately from whatever else the click landed on, so
   a click on a link/category header/etc. underneath still reaches that
   element normally instead of being eaten by the old scrim. */
document.addEventListener('click', (e) => {
    const panel = document.getElementById('flyPanel');
    if (!panel || !panel.classList.contains('open')) return;
    if (document.documentElement.getAttribute('data-theme') !== 'wc') return;
    if (document.body.dataset.flyPanelPersistent === 'true') return;
    if (panel.contains(e.target)) return;
    if (document.getElementById('iconRail')?.contains(e.target)) return;
    closeFlyPanel();
});


/* ══════════════════════════════════════════════════════
   WC (WINDCHILL) THEME — in-tray toolbar & resizable tray
   The toolbar row and resize handle are display:none for every other
   theme (see common.css's reset + common_wc.css), so these are all
   safe no-ops elsewhere.
══════════════════════════════════════════════════════ */

function refreshActiveFlyPanel() {
    const btn = document.querySelector('.fly-panel-toolbar .fly-toolbar-icon-btn');
    if (btn) {
        btn.classList.add('spinning');
        setTimeout(() => btn.classList.remove('spinning'), 500);
    }
    /* Modules can optionally define window.onFlyPanelRefresh for a real
       data refresh hook; safe no-op otherwise. */
    if (typeof window.onFlyPanelRefresh === 'function') window.onFlyPanelRefresh();
}

function toggleFlyPanelSearch(force) {
    const wrapper = document.getElementById('flyToolbarSearchWrapper');
    const input   = document.getElementById('flyToolbarSearchInput');
    if (!wrapper) return;
    const show = force !== undefined ? force : !wrapper.classList.contains('expanded');
    wrapper.classList.toggle('expanded', show);
    if (show) {
        input?.focus();
    } else if (input) {
        input.value = '';
        filterActiveFlyPanel('');
    }
}

/**
 * Generic text filter over whatever is inside the currently open
 * .panel-section — hides direct child rows whose text doesn't match, so
 * it works against any module's tray content without per-module wiring.
 */
function filterActiveFlyPanel(query) {
    const section = document.querySelector('.panel-section.active');
    if (!section) return;
    const q = query.trim().toLowerCase();
    section.querySelectorAll(':scope > *').forEach(row => {
        row.style.display = (!q || row.textContent.toLowerCase().includes(q)) ? '' : 'none';
    });
}

/* ── Drag-to-resize ──
   Clamped width, persisted to the same prefs blob as everything else so
   it survives reloads. Only ever engages while data-theme="wc" — the
   handle itself is invisible/non-interactive otherwise. */
const _WC_TRAY_MIN = 220;
const _WC_TRAY_MAX = 480;

function _initFlyPanelResize() {
    const handle = document.getElementById('flyPanelResizeHandle');
    const panel  = document.getElementById('flyPanel');
    if (!handle || !panel || handle.dataset.wired) return;
    handle.dataset.wired = '1';

    let dragging = false, startX = 0, startWidth = 0;

    handle.addEventListener('mousedown', (e) => {
        if (document.documentElement.getAttribute('data-theme') !== 'wc') return;
        dragging = true;
        startX = e.clientX;
        startWidth = panel.getBoundingClientRect().width;
        handle.classList.add('resizing');
        document.body.style.userSelect = 'none';
        e.preventDefault();
    });

    document.addEventListener('mousemove', (e) => {
        if (!dragging) return;
        const next = Math.min(_WC_TRAY_MAX, Math.max(_WC_TRAY_MIN, startWidth + (e.clientX - startX)));
        panel.style.width = next + 'px';
        panel.style.minWidth = next + 'px';
    });

    document.addEventListener('mouseup', () => {
        if (!dragging) return;
        dragging = false;
        handle.classList.remove('resizing');
        document.body.style.userSelect = '';
        savePref('wcTrayWidth', parseInt(panel.style.width, 10));
    });
}

function _applyWcTrayWidth() {
    const panel = document.getElementById('flyPanel');
    if (!panel) return;
    const saved = _getPrefs().wcTrayWidth;
    if (saved) {
        panel.style.width = saved + 'px';
        panel.style.minWidth = saved + 'px';
    }
}


/* ── Global page search ───────────────────────────── */

function executePageSearch(query) {
    const contentArea = document.querySelector('.page-scroll');
    if (!contentArea) return;

    removePageSearchHighlights(contentArea);

    const q = query.trim().toLowerCase();
    if (!q || q.length < 2) return;

    const walkDOM = (node) => {
        if (node.nodeType === 3) {
            const text  = node.nodeValue;
            const idx   = text.toLowerCase().indexOf(q);
            if (idx >= 0) {
                const span = document.createElement('span');
                span.className = 'page-search-highlight';
                span.textContent = text.substring(idx, idx + q.length);
                const after = document.createTextNode(text.substring(idx + q.length));
                node.nodeValue = text.substring(0, idx);
                node.parentNode.insertBefore(span, node.nextSibling);
                node.parentNode.insertBefore(after, span.nextSibling);
            }
        } else if (
            node.nodeType === 1 &&
            node.childNodes &&
            !['SCRIPT','STYLE','INPUT','TEXTAREA'].includes(node.tagName)
        ) {
            Array.from(node.childNodes).forEach(walkDOM);
        }
    };

    walkDOM(contentArea);
}

/* ── Snow theme's collapsible search trigger (top-bar-right) ──────────── */
function toggleSnowSearch() {
    const wrapper = document.getElementById('snowSearchWrapper');
    const input = document.getElementById('snowSearchInput');
    if (!wrapper || !input) return;

    if (!wrapper.classList.contains('expanded')) {
        wrapper.classList.add('expanded');
        input.focus();
    } else {
        input.value = '';
        executePageSearch('');
        wrapper.classList.remove('expanded');
    }
}

function removePageSearchHighlights(container) {
    container.querySelectorAll('.page-search-highlight').forEach(span => {
        const parent = span.parentNode;
        if (parent) {
            parent.replaceChild(document.createTextNode(span.textContent), span);
            parent.normalize();
        }
    });
}

// Clear search when input is empty
document.addEventListener('DOMContentLoaded', () => {
    const input = document.getElementById('globalSearchInput');
    if (input) {
        input.addEventListener('keyup', () => {
            if (!input.value) {
                const area = document.querySelector('.page-scroll');
                if (area) removePageSearchHighlights(area);
            }
        });
    }
});


/* ── Status message constants ─────────────────────── */

const STATUS_MESSAGES = {
    // Primary status labels
    LOADING:    "Loading",
    PROCESSING: "Processing",
    COMPLETED:  "Completed",
    READY:      "Ready",
    FAILED:     "Failed",
    WARNING:    "Warning",
    ERROR:      "Error",

    // Common detail strings
    FETCHING_INCIDENT:  "Fetching incident data...",
    PREVIEW_LOADED:     "Preview loaded",
    WORKSPACE_CLEARED:  "Workspace cleared",

    // Report / PPT
    CREATING_PPT:       "Creating PPT…",
    PPT_READY:          "PPT ready",

    // Windchill monitoring
    LOADING_CSV:        "Loading from history CSV files…",
    RUNNING_AUTOMATION: "Running live automation…",
    SCRAPING_WVS:       "Scraping WVS job queue live…",
    SCRAPING_CADADMIN:  "Scraping cadadmin checkouts…",
    READING_STATS:      "Reading Job Statistics from Edge popup (up to 60s)…",
    TX_FILTER:          "Running transaction filter automation…",
    DASHBOARD_LOADED:   "Dashboard loaded from CSV history.",

    // Excel merge
    PREPARING_MERGE:    "Preparing merge...",
    MERGING_RECORDS:    "Merging records...",
    MERGE_COMPLETED:    "Excel merge completed successfully",
    MERGE_FAILED:       "Excel merge failed",
};


/* ── Progress / status helpers ────────────────────── */

function updateProcessingStatus(message, detail, state) {
    const dot       = document.getElementById('statusDot');
    const statusEl  = document.getElementById('statusMessage');
    const wrapperEl = document.getElementById('progressWrapper');
    const fillEl    = document.getElementById('progressFill');
    const textEl    = document.getElementById('progressText');

    if (state === undefined) state = 'completed';

    if (statusEl) statusEl.textContent = message || 'Ready';
    if (textEl)   textEl.textContent   = detail  || '';

    if (!fillEl || !wrapperEl) return;

    fillEl.classList.remove('ops-bar-processing', 'ops-bar-completed', 'ops-bar-failed');

    if (state === 'processing') {
        if (dot) dot.style.background = '#f97316';
        wrapperEl.classList.remove('hidden');
        fillEl.style.width = '70%';
        fillEl.classList.add('ops-bar-processing');

    } else if (state === 'completed' || state === 'done') {
        if (dot) dot.style.background = '#22c55e';
        wrapperEl.classList.remove('hidden');
        fillEl.style.width = '100%';
        fillEl.classList.add('ops-bar-completed');
        setTimeout(() => {
            wrapperEl.classList.add('hidden');
            fillEl.style.width = '0%';
            fillEl.classList.remove('ops-bar-completed');
        }, 2000);

    } else if (state === 'failed' || state === 'error') {
        if (dot) dot.style.background = '#ef4444';
        if (statusEl) statusEl.textContent = (message || 'Failed') + (detail ? ': ' + detail : '');
        wrapperEl.classList.remove('hidden');
        fillEl.style.width = '100%';
        fillEl.classList.add('ops-bar-failed');
        setTimeout(() => {
            wrapperEl.classList.add('hidden');
            fillEl.style.width = '0%';
            fillEl.classList.remove('ops-bar-failed');
        }, 3000);

    } else {
        // idle / ready
        if (dot) dot.style.background = '#22c55e';
        wrapperEl.classList.add('hidden');
        fillEl.style.width = '0%';
    }
}

// Legacy shims so existing module code keeps working
function showProgress(message)             { updateProcessingStatus(message, '', 'processing'); }
function updateProgress(percent, message)  { updateProcessingStatus(message, percent + '%', 'processing'); }
function completeProgress(message)         { updateProcessingStatus(message || STATUS_MESSAGES.COMPLETED, '', 'completed'); }
function failProgress(message)             { updateProcessingStatus(STATUS_MESSAGES.FAILED, message, 'failed'); }
function resetProcessingStatus()           { updateProcessingStatus(STATUS_MESSAGES.READY, '', 'idle'); }

/* Dedicated multi-step automation bar. This does not alter the standard
   progress component used by other modules. */
let _segmentedProgressHideTimer = null;
function updateSegmentedAutomationProgress(message, detail, completed, total, state) {
    const wrapper = document.getElementById('segmentedProgressWrapper');
    const track = document.getElementById('segmentedProgressTrack');
    const fill = document.getElementById('segmentedProgressFill');
    const text = document.getElementById('segmentedProgressText');
    const status = document.getElementById('statusMessage');
    const dot = document.getElementById('statusDot');
    if (!wrapper || !track || !fill) return;

    window.clearTimeout(_segmentedProgressHideTimer);
    const count = Math.max(1, Number(total) || 1);
    const done = Math.min(count, Math.max(0, Number(completed) || 0));
    track.style.setProperty('--segment-count', String(count));
    fill.style.width = `${(done / count) * 100}%`;
    fill.classList.toggle('is-failed', state === 'failed');
    if (status) status.textContent = message || 'Running automation';
    if (text) text.textContent = detail || '';
    if (dot) dot.style.background = state === 'failed' ? '#ef4444' : '#22c55e';
    wrapper.classList.remove('hidden');

    if (state === 'completed' || state === 'failed') {
        if (state === 'completed') fill.style.width = '100%';
        _segmentedProgressHideTimer = window.setTimeout(() => {
            wrapper.classList.add('hidden');
            fill.style.width = '0%';
            fill.classList.remove('is-failed');
        }, state === 'failed' ? 3000 : 2000);
    }
}


/* ── Clear workspace ──────────────────────────────── */

function clearWorkspace() {
    document.querySelectorAll("input[type='file']").forEach(i => { i.value = ''; });
    document.querySelectorAll("input[type='text']").forEach(i => { i.value = ''; });
    document.querySelectorAll('select').forEach(s => { s.selectedIndex = 0; });

    ['previewContainer','slidePreviewContainer','searchResults','rcaPreviewContainer']
        .forEach(id => {
            const el = document.getElementById(id);
            if (el) el.innerHTML = '';
        });

    resetProcessingStatus();
}


/* ── Home navigation ──────────────────────────────── */
function goHome() { window.location.href = '/'; }


/* ══════════════════════════════════════════════════════
   HELP DROPDOWN  (Windows Explorer sub-menu style)
   Topics list anchored top-right; content panel slides
   in to the LEFT when a topic is clicked or hovered 3s.
══════════════════════════════════════════════════════ */

let _helpDropdownOpen = false;
let _helpHoverTimer   = null;
let _helpTopicObserver = null;

// Automation Controls and Notification Controls use the shared shell but
// intentionally keep their page JS focused on operational controls. Supply
// their help loader here so the common ? button behaves like every module.
if (['/automation-controls', '/notification-controls'].includes(window.location.pathname)) {
    window.loadModuleHelpData = async function () {
        const indexPane = document.getElementById('helpModalIndexPane');
        const contentPane = document.getElementById('helpModalContentPane');
        if (!indexPane || !contentPane) return;
        indexPane.innerHTML = '<div style="font-size:12px;color:#a19f9d;padding:12px;">Loading…</div>';
        try {
            const response = await fetch('/api/help' + window.location.pathname);
            if (!response.ok) throw new Error('Help request failed');
            const data = await response.json();
            document.getElementById('helpModuleTitle').textContent = data.module_title;
            indexPane.innerHTML = '';
            data.topics.forEach(topic => {
                const button = document.createElement('button');
                button.className = 'help-index-item';
                button.textContent = topic.title;
                button.onclick = () => {
                    indexPane.querySelectorAll('.help-index-item').forEach(item => item.classList.remove('active-help-topic'));
                    button.classList.add('active-help-topic');
                    contentPane.innerHTML = topic.content;
                };
                indexPane.appendChild(button);
            });
            if (indexPane.firstElementChild) indexPane.firstElementChild.click();
        } catch (error) {
            indexPane.innerHTML = '<div style="font-size:12px;color:#ef4444;padding:12px;">Failed to load help.</div>';
        }
    };
}

// Admin Preferences pages share the platform shell but most do not carry a
// page-specific JavaScript bundle. Resolve their help provider from the URL so
// every admin-only feature has useful, contextual documentation.
if (window.location.pathname.startsWith('/admin/')) {
    window.loadModuleHelpData = async function () {
        const indexPane = document.getElementById('helpModalIndexPane');
        const contentPane = document.getElementById('helpModalContentPane');
        if (!indexPane || !contentPane) return;
        const path = window.location.pathname.replace(/\/$/, '');
        const feature = path === '/admin/preferences' || path.startsWith('/admin/preferences/')
            ? 'preferences'
            : path.split('/').pop();
        indexPane.innerHTML = '<div style="font-size:12px;color:#a19f9d;padding:12px;">Loading…</div>';
        try {
            const response = await fetch('/api/help/admin-feature/' + encodeURIComponent(feature));
            if (!response.ok) throw new Error('Help request failed');
            const data = await response.json();
            document.getElementById('helpModuleTitle').textContent = data.module_title;
            indexPane.innerHTML = '';
            data.topics.forEach(topic => {
                const button = document.createElement('button');
                button.className = 'help-index-item';
                button.textContent = topic.title;
                button.onclick = () => {
                    indexPane.querySelectorAll('.help-index-item').forEach(item => item.classList.remove('active-help-topic'));
                    button.classList.add('active-help-topic');
                    contentPane.innerHTML = topic.content;
                };
                indexPane.appendChild(button);
            });
            indexPane.firstElementChild?.click();
        } catch (error) {
            indexPane.innerHTML = '<div style="font-size:12px;color:#ef4444;padding:12px;">Failed to load help.</div>';
        }
    };
}

function toggleHelpDropdown(e) {
    if (e) e.stopPropagation();
    _helpDropdownOpen ? closeHelpDropdown() : openHelpDropdown();
}

function openHelpDropdown() {
    const dropdown = document.getElementById('helpDropdown');
    const overlay  = document.getElementById('helpDropdownOverlay');
    const trigger  = document.getElementById('helpTriggerBtn');
    if (!dropdown) return;

    dropdown.classList.remove('hidden');
    overlay?.classList.remove('hidden');
    trigger?.classList.add('active');
    trigger?.setAttribute('aria-expanded', 'true');
    _helpDropdownOpen = true;

    if (!dropdown.dataset.focusTrap) {
        dropdown.dataset.focusTrap = '1';
        dropdown.addEventListener('keydown', _trapHelpFocus);
    }
    dropdown.focus();

    _setupHelpTopicObserver(); // must be first — observer must exist before data loads

    if (typeof loadModuleHelpData === 'function') {
        loadModuleHelpData();
    } else {
        const pane = document.getElementById('helpModalIndexPane');
        if (pane) pane.innerHTML =
            '<div style="padding:16px;font-size:12px;color:#888">No help available for this module.</div>';
    }
}

function closeHelpDropdown() {
    const wasOpen = _helpDropdownOpen;
    document.getElementById('helpDropdown')?.classList.add('hidden');
    document.getElementById('helpDropdownOverlay')?.classList.add('hidden');
    const trigger = document.getElementById('helpTriggerBtn');
    trigger?.classList.remove('active');
    trigger?.setAttribute('aria-expanded', 'false');
    closeHelpContent();
    _helpDropdownOpen = false;
    clearTimeout(_helpHoverTimer);
    if (wasOpen) trigger?.focus();
}

function closeHelpContent() {
    const panel = document.getElementById('helpDropdownContent');
    const activeTopic = document.querySelector('#helpModalIndexPane .active-help-topic');
    panel?.classList.remove('open');
    panel?.setAttribute('aria-hidden', 'true');
    document.querySelectorAll('#helpModalIndexPane .help-index-item')
            .forEach(b => b.classList.remove('active-help-topic'));
    if (_helpDropdownOpen) activeTopic?.focus();
}

function _openContentPanel(btn) {
    const panel = document.getElementById('helpDropdownContent');
    if (panel) {
        panel.classList.add('open');
        panel.setAttribute('aria-hidden', 'false');
    }
    const title = document.getElementById('helpContentTitle');
    if (title && btn) title.textContent = btn.textContent.replace('›','').trim();
}

function _trapHelpFocus(event) {
    if (event.key !== 'Tab') return;
    const dropdown = document.getElementById('helpDropdown');
    if (!dropdown) return;
    const focusable = [...dropdown.querySelectorAll(
        'button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
    )].filter(el => el.offsetParent !== null);
    if (!focusable.length) {
        event.preventDefault();
        dropdown.focus();
        return;
    }
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && (document.activeElement === first || document.activeElement === dropdown)) {
        event.preventDefault();
        last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
    }
}

function _setupHelpTopicObserver() {
    const indexPane = document.getElementById('helpModalIndexPane');
    if (!indexPane || _helpTopicObserver) return;

    /* Add hover-timer only — we detect active-topic via attribute observation below */
    const wireHover = (btn) => {
        if (btn.dataset.hooked) return;
        btn.dataset.hooked = '1';
        btn.addEventListener('mouseenter', () => {
            clearTimeout(_helpHoverTimer);
            _helpHoverTimer = setTimeout(() => btn.click(), 3200);
        });
        btn.addEventListener('mouseleave', () => clearTimeout(_helpHoverTimer));
    };

    _helpTopicObserver = new MutationObserver((mutations) => {
        for (const m of mutations) {
            if (m.type === 'childList') {
                /* New topics loaded — wire hover timers */
                indexPane.querySelectorAll('.help-index-item').forEach(wireHover);
                const firstTopic = indexPane.querySelector('.help-index-item');
                if (_helpDropdownOpen && firstTopic && !indexPane.contains(document.activeElement)) {
                    firstTopic.focus();
                }
            }
            if (m.type === 'attributes' && m.attributeName === 'class') {
                /* A topic became active (auto-click or user click) — open content panel */
                if (m.target.classList && m.target.classList.contains('active-help-topic')) {
                    _openContentPanel(m.target);
                }
            }
        }
    });

    _helpTopicObserver.observe(indexPane, {
        childList: true,
        subtree: true,
        attributes: true,
        attributeFilter: ['class'],
    });

    indexPane.querySelectorAll('.help-index-item').forEach(wireHover);
}

/* Legacy shims — modules that call the old API still work */
function toggleHelpSystemModal() { toggleHelpDropdown(); }
function closeHelpModal()        { closeHelpDropdown(); }


/* ══════════════════════════════════════════════════════
   SETTINGS & PREFERENCES
   Saved to localStorage under key "opsPlatformPrefs".
══════════════════════════════════════════════════════ */

const _PREFS_KEY = 'opsPlatformPrefs';
const _ACCENT_COLORS = [
    '#0f6cbd','#107c10','#c4314b','#7b1fa2','#e65100',
    '#00695c','#1565c0','#8b6914','#bf360c','#4527a0'
];

function _getPrefs() {
    try { return JSON.parse(localStorage.getItem(_PREFS_KEY) || '{}'); }
    catch { return {}; }
}

function savePref(key, value) {
    const p = _getPrefs();
    p[key] = value;
    localStorage.setItem(_PREFS_KEY, JSON.stringify(p));
}

/* Common module-level preferences. These deliberately use body classes so
   every module receives the same behaviour without module-specific wiring. */
function applyModuleDensity(value, save = true) {
    const density = value === 'compact' ? 'compact' : 'comfortable';
    if (save) savePref('moduleDensity', density);
    document.body.classList.toggle('module-density-compact', density === 'compact');
    const select = document.getElementById('prefModuleDensity');
    if (select) select.value = density;
}

function applyModulePanelWidth(value, save = true) {
    const width = value === 'wide' ? 'wide' : 'standard';
    if (save) savePref('modulePanelWidth', width);
    document.body.classList.toggle('module-panel-wide', width === 'wide');
    const select = document.getElementById('prefModulePanelWidth');
    if (select) select.value = width;
}

function applyModuleAnimations(enabled, save = true) {
    const on = enabled !== false;
    if (save) savePref('moduleAnimations', on);
    document.body.classList.toggle('module-animations-off', !on);
    const checkbox = document.getElementById('prefModuleAnimations');
    if (checkbox) checkbox.checked = on;
}

/* ── Theme ── */
function applyTheme(theme, save = true) {
    if (save) savePref('theme', theme);
    let resolved = theme;
    if (theme === 'system') {
        resolved = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
    }
    document.documentElement.setAttribute('data-theme', resolved);
    /* system class enables OS fonts + AccentColor CSS keyword */
    document.documentElement.classList.toggle('theme-system', theme === 'system');
    const radio = document.querySelector(`input[name="prefTheme"][value="${theme}"]`);
    if (radio) radio.checked = true;

    if (resolved === 'dark') {
        requestAnimationFrame(_applyDarkToContent);
    } else {
        _removeDarkFromContent();
    }

    if (resolved === 'wc') {
        _applyWcTrayWidth();
    } else {
        /* A drag-resized width is an inline style, which beats any
           stylesheet rule regardless of specificity — clear it so other
           themes' fixed fly-panel width isn't silently overridden after
           the user resized the tray under "wc". */
        const panel = document.getElementById('flyPanel');
        if (panel) { panel.style.width = ''; panel.style.minWidth = ''; }
    }
}

/* ── Dark content scanner ──────────────────────────────
   Scans every element inside .page-scroll and forces
   dark background + light text on elements that have
   hardcoded light backgrounds in module-specific CSS.
   Uses inline style so it can be removed on light switch.
─────────────────────────────────────────────────────── */
let _darkContentObs = null;
let _darkContentDebounce = null;

function _applyDarkToContent() {
    const scroll = document.querySelector('.page-scroll');
    if (!scroll || document.documentElement.getAttribute('data-theme') !== 'dark') return;

    scroll.querySelectorAll('*').forEach(el => {
        const bg = getComputedStyle(el).backgroundColor;
        if (!bg || bg === 'rgba(0, 0, 0, 0)' || bg === 'transparent') return;
        const m = bg.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
        if (!m) return;
        const lum = (0.299 * +m[1] + 0.587 * +m[2] + 0.114 * +m[3]) / 255;
        if (lum > 0.7) {
            el.dataset.origBg = el.style.background || '';
            el.style.setProperty('background', '#1e1e1e', 'important');
        } else if (lum > 0.5 && lum <= 0.7) {
            el.dataset.origBg = el.style.background || '';
            el.style.setProperty('background', '#252525', 'important');
        }
    });
}

function _removeDarkFromContent() {
    document.querySelectorAll('[data-orig-bg]').forEach(el => {
        el.style.background = el.dataset.origBg || '';
        delete el.dataset.origBg;
    });
}

function _observeDarkContent() {
    const scroll = document.querySelector('.page-scroll');
    if (!scroll || _darkContentObs) return;

    _darkContentObs = new MutationObserver(() => {
        if (document.documentElement.getAttribute('data-theme') !== 'dark') return;
        clearTimeout(_darkContentDebounce);
        _darkContentDebounce = setTimeout(_applyDarkToContent, 80);
    });
    _darkContentObs.observe(scroll, { childList: true, subtree: true });
}

/* ── Font size ──────────────────────────────────────────
   Scores of elements across the theme stylesheets hardcode
   their own font-size in px, so an inline font-size on <body>
   never cascades to them (an element's own declared value
   always beats an inherited one), and scaling the whole page
   with `zoom` resized layout, icons and spacing along with the
   text. Instead, walk every same-origin stylesheet once, record
   each rule's own px font-size, and inject an override
   stylesheet that restates those same selectors at the scaled
   size with !important — text scales, layout doesn't.
─────────────────────────────────────────────────────── */
let _fontScaleRules = null;

function _collectFontSizeRules() {
    const out = [];
    for (const sheet of document.styleSheets) {
        if (sheet.ownerNode && sheet.ownerNode.id === '_opFontScaleStyle') continue;
        let rules;
        try { rules = sheet.cssRules; } catch (e) { continue; }
        if (rules) _walkFontSizeRules(rules, null, out);
    }
    return out;
}

function _walkFontSizeRules(cssRules, mediaText, out) {
    for (const rule of cssRules) {
        if (rule instanceof CSSMediaRule) {
            _walkFontSizeRules(rule.cssRules, rule.media.mediaText, out);
        } else if (rule instanceof CSSStyleRule) {
            const fs = rule.style.getPropertyValue('font-size').trim();
            if (/^[0-9.]+px$/.test(fs)) {
                out.push({ selector: rule.selectorText, media: mediaText, basePx: parseFloat(fs) });
            }
        }
    }
}

function applyFontSize(size, save = true) {
    if (save) savePref('fontSize', size);
    const map = { small: 0.88, medium: 1, large: 1.15 };
    const scale = map[size] || 1;

    document.body.style.zoom = '';
    if (!_fontScaleRules) _fontScaleRules = _collectFontSizeRules();

    let styleEl = document.getElementById('_opFontScaleStyle');
    if (!styleEl) {
        styleEl = document.createElement('style');
        styleEl.id = '_opFontScaleStyle';
        document.head.appendChild(styleEl);
    }

    if (scale === 1) {
        styleEl.textContent = '';
    } else {
        const byMedia = new Map();
        for (const r of _fontScaleRules) {
            const key = r.media || '';
            if (!byMedia.has(key)) byMedia.set(key, []);
            byMedia.get(key).push(r);
        }
        let css = '';
        for (const [media, list] of byMedia) {
            const body = list.map(r => `${r.selector}{font-size:${(r.basePx * scale).toFixed(2)}px !important}`).join('');
            css += media ? `@media ${media}{${body}}` : body;
        }
        styleEl.textContent = css;
    }

    const radio = document.querySelector(`input[name="prefFontSize"][value="${size}"]`);
    if (radio) radio.checked = true;
}

/* ── Font family ── */
const _FONT_CLASSES = ['font-segoe','font-inter','font-roboto','font-arial','font-georgia','font-mono'];
function applyFontFamily(family, save = true) {
    if (save) savePref('fontFamily', family);
    _FONT_CLASSES.forEach(c => document.documentElement.classList.remove(c));
    if (family && family !== 'default') {
        document.documentElement.classList.add('font-' + family);
    }
    const sel = document.getElementById('prefFontFamily');
    if (sel) sel.value = family || 'default';
}

/* ── Font color ── */
const _FONT_COLORS = [
    { name: 'Default',    value: '' },
    { name: 'Soft White', value: '#e8e8e8' },
    { name: 'Warm Gray',  value: '#d4cfc9' },
    { name: 'Cool Gray',  value: '#c8d0d8' },
    { name: 'Cream',      value: '#f5f0e8' },
    { name: 'Mint',       value: '#c8e8d8' },
];

function applyFontColor(color, save = true) {
    if (save) savePref('fontColor', color);
    let s = document.getElementById('_opFontColorStyle');
    if (!s) {
        s = document.createElement('style');
        s.id = '_opFontColorStyle';
        document.head.appendChild(s);
    }
    if (color) {
        s.textContent = `
            body, .page-scroll, .fly-panel-body, .main-area,
            .settings-content, .help-content-body,
            .page-scroll p, .page-scroll span, .page-scroll div, .page-scroll label,
            .fly-panel-body p, .fly-panel-body span, .fly-panel-body div,
            .fly-panel-body label, .fly-panel-body small, .fly-panel-body strong,
            .fly-panel-body .filter-label,
            .main-area p, .main-area span, .main-area div, .main-area label,
            .settings-content p, .settings-content span, .settings-content div, .settings-content label,
            .help-content-body p, .help-content-body span, .help-content-body div, .help-content-body label
                { color: ${color} !important; }

            /* Dark & Snow themes hardcode text colors with the same (or higher)
               specificity as the rules above, so they'd otherwise still win.
               Repeat their exact selectors here — this stylesheet is injected
               after theirs, so on a specificity tie this one wins. */
            [data-theme="dark"] .fly-panel-body span,
            [data-theme="dark"] .fly-panel-body small,
            [data-theme="dark"] .fly-panel-body strong,
            [data-theme="dark"] .fly-panel-body p,
            [data-theme="dark"] .fly-panel-body .filter-label,
            [data-theme="dark"] .page-scroll h1,
            [data-theme="dark"] .page-scroll h2,
            [data-theme="dark"] .page-scroll h3,
            [data-theme="dark"] .page-scroll h4,
            [data-theme="dark"] .page-scroll h5,
            [data-theme="dark"] .page-scroll label,
            [data-theme="snow"] .fly-panel-body label,
            [data-theme="snow"] .fly-panel-body span,
            [data-theme="snow"] .fly-panel-body div,
            [data-theme="snow"] .fly-panel-body small,
            [data-theme="snow"] .fly-panel-body strong,
            [data-theme="snow"] .fly-panel-body h1,
            [data-theme="snow"] .fly-panel-body h2,
            [data-theme="snow"] .fly-panel-body h3,
            [data-theme="snow"] .fly-panel-body h4,
            [data-theme="snow"] .fly-panel-body .section-title,
            [data-theme="snow"] .fly-panel-body p,
            [data-theme="snow"] .fly-panel-body .filter-label
                { color: ${color} !important; }
        `;
    } else {
        s.textContent = '';
    }
    document.querySelectorAll('.font-color-swatch').forEach(sw => {
        sw.classList.toggle('selected', (sw.dataset.color || '') === color);
    });
}

/* ── Accent color — dynamic <style> injection ── */
function applyAccentColor(color, save = true) {
    if (save) savePref('accentColor', color);

    const hover = _shadeHex(color, -14);  /* slightly darker for hover */
    const tint  = color + '18';           /* 9% opacity — pale wash for active bg */

    let s = document.getElementById('_opAccentStyle');
    if (!s) {
        s = document.createElement('style');
        s.id = '_opAccentStyle';
        document.head.appendChild(s);
    }

    s.textContent = `
        /* ── Accent fill ── */
        .primary-btn,
        .panel-btn.accent, .mod-btn.accent,
        .settings-download-btn, .settings-save-btn,
        .help-dropdown-header,
        .avatar-chip { background: ${color} !important; border-color: ${color} !important; }

        .primary-btn:hover,
        .panel-btn.accent:hover, .mod-btn.accent:hover,
        .settings-download-btn:hover, .settings-save-btn:hover
            { background: ${hover} !important; border-color: ${hover} !important; }

        /* ── Accent text ── */
        .home-card-title, .home-card-link, .home-card-link:hover,
        .waffle-home-link, .waffle-explore-link,
        .kpi-chip .kpi-val,
        .rail-btn.rail-active,
        .settings-nav-item.active,
        .help-index-item.active-help-topic,
        #helpContentTitle,
        .help-content-body h3,
        .help-content-body h4                   { color: ${color} !important; }

        /* ── Accent rail ── */
        .rail-btn.rail-active { background: ${tint} !important; color: ${color} !important; }
        .rail-btn.rail-active::before { background: ${color} !important; }

        /* ── Accent focus rings ── */
        .panel-input:focus, .panel-select:focus,
        .settings-input:focus, .settings-select:focus,
        .toolbar-search-input:focus, .toolbar-select:focus {
            border-color: ${color} !important;
            box-shadow: 0 0 0 1px ${color} !important;
        }

        /* ── Accent radio / checkbox ── */
        input[type="radio"], input[type="checkbox"] { accent-color: ${color}; }

        /* ── Active states ── */
        .mod-tab.active { color: ${color} !important; }
        .mod-btn.active { background: ${tint} !important; border-color: ${color} !important; color: ${color} !important; }
        .help-trigger-btn.active { background: rgba(255,255,255,0.15) !important; }
        .settings-nav-item.active { background: ${tint} !important; border-left-color: ${color} !important; color: ${color} !important; }
        .help-index-item.active-help-topic { background: ${tint} !important; }
    `;

    document.querySelectorAll('.settings-swatch').forEach(sw => {
        sw.classList.toggle('selected', sw.dataset.color === color);
    });
}

/* Lighten (+) or darken (−) a hex color by `amount` (0-255 scale each channel) */
function _shadeHex(hex, amount) {
    const n = parseInt(hex.replace('#', ''), 16);
    const clamp = (v) => Math.max(0, Math.min(255, v));
    const r = clamp(((n >> 16) & 0xff) + amount);
    const g = clamp(((n >>  8) & 0xff) + amount);
    const b = clamp(( n        & 0xff) + amount);
    return '#' + [r, g, b].map(v => v.toString(16).padStart(2, '0')).join('');
}

/* ── Open / close ──────────────────────────────────────
   scope = 'general' (default — app-level Appearance/Files/Data Sources,
   reached via the top-bar gear) or 'module' (module-specific tabs like
   WM/OPS Automation, reached via the rail's Module Settings icon). Each
   .settings-nav-item is tagged data-scope="general" (built-ins) or
   data-scope="module" (module-injected via extra_settings_nav) — only
   the matching scope's tabs are shown in the nav so the two entry points
   never show overlapping content. ── */
function openSettingsModal(section, scope) {
    const modal = document.getElementById('settingsModal');
    if (!modal) return;
    modal.classList.remove('hidden');
    _populateSettingsUI();
    _populateAccountSettings();
    _populateHomeTileManageList();

    const effectiveScope = scope || 'general';
    document.querySelectorAll('.settings-nav-item').forEach(n => {
        const itemScope = n.dataset.scope || 'module';
        n.classList.toggle('hidden', itemScope !== effectiveScope);
    });

    if (!section && effectiveScope === 'general') section = 'appearance';
    if (section) {
        const navEl = document.querySelector(
            `.settings-nav-item[onclick*="'${section}'"]`
        );
        showSettingsSection(section, navEl);
    }
}

function closeSettingsModal() {
    document.getElementById('settingsModal')?.classList.add('hidden');
    // Home-tile visibility changes are applied server-side immediately
    // but only reflected on screen once the modal is dismissed, so a
    // checkbox click doesn't blow away the open modal with a reload.
    if (_homePrefsDirty && window.location.pathname === '/') {
        _homePrefsDirty = false;
        location.reload();
    }
}

function showSettingsSection(id, navEl) {
    document.querySelectorAll('.settings-section').forEach(s => s.classList.remove('active'));
    document.querySelectorAll('.settings-nav-item').forEach(n => n.classList.remove('active'));
    document.getElementById('settings-' + id)?.classList.add('active');
    if (navEl) navEl.classList.add('active');
}

function toggleCustomNaming(show) {
    document.getElementById('customNamingRow')?.classList.toggle('hidden', !show);
}

function _populateSettingsUI() {
    const p = _getPrefs();

    applyModuleDensity(p.moduleDensity || 'comfortable', false);
    applyModulePanelWidth(p.modulePanelWidth || 'standard', false);
    applyModuleAnimations(p.moduleAnimations !== false, false);

    /* Theme */
    const themeRadio = document.querySelector(
        `input[name="prefTheme"][value="${p.theme || 'light'}"]`);
    if (themeRadio) themeRadio.checked = true;

    /* Font size */
    const fsRadio = document.querySelector(
        `input[name="prefFontSize"][value="${p.fontSize || 'medium'}"]`);
    if (fsRadio) fsRadio.checked = true;

    /* Accent swatches — build once */
    const swatches = document.getElementById('accentSwatches');
    if (swatches && !swatches.children.length) {
        _ACCENT_COLORS.forEach(color => {
            const sw = document.createElement('div');
            sw.className = 'settings-swatch' +
                (color === (p.accentColor || '#0f6cbd') ? ' selected' : '');
            sw.style.background = color;
            sw.dataset.color = color;
            sw.title = color;
            sw.onclick = () => applyAccentColor(color);
            swatches.appendChild(sw);
        });
    }

    /* Font family */
    const ffSel = document.getElementById('prefFontFamily');
    if (ffSel) ffSel.value = p.fontFamily || 'default';

    /* Font color swatches — build once */
    const fcSwatches = document.getElementById('fontColorSwatches');
    if (fcSwatches && !fcSwatches.children.length) {
        _FONT_COLORS.forEach(({ name, value }) => {
            const sw = document.createElement('div');
            sw.className = 'font-color-swatch' + (value === (p.fontColor || '') ? ' selected' : '');
            sw.title = name;
            sw.dataset.color = value;
            sw.style.cssText = value
                ? `background:${value};border:2px solid rgba(0,0,0,0.15);`
                : 'background:linear-gradient(135deg,#fff 0%,#e0e0e0 50%,#fff 100%);border:2px solid #ccc;';
            sw.onclick = () => applyFontColor(value);
            fcSwatches.appendChild(sw);
        });
    }

    /* File paths */
    _setVal('prefUploadPath',   p.uploadPath   || '');
    _setVal('prefOutputPath',   p.outputPath   || '');
    _setVal('prefNameTemplate', p.nameTemplate || '');
    _setVal('prefSnowPath',     p.snowPath     || '');
    _setVal('prefAzurePath',    p.azurePath    || '');
    _setVal('prefPtcPath',      p.ptcPath      || '');
    _setVal('prefDcnAnalyticsPath', p.dcnAnalyticsPath || '');
    _setVal('prefAzureAomPath',     p.azureAomPath     || '');

    /* File naming */
    const namingVal = p.fileNaming || 'default';
    const namingR = document.querySelector(`input[name="prefNaming"][value="${namingVal}"]`);
    if (namingR) namingR.checked = true;
    toggleCustomNaming(namingVal === 'custom');

    /* Data mode */
    const dmR = document.querySelector(`input[name="prefDataMode"][value="${p.dataMode || 'api'}"]`);
    if (dmR) dmR.checked = true;
}

function _setVal(id, val) {
    const el = document.getElementById(id);
    if (el) el.value = val;
}

/* ── Account / Company Settings ─────────────────────────
   Server-backed (not localStorage) — writes to
   data/company_config.json and .env so the app can be reconfigured
   for a different company without editing source. ── */
function _populateAccountSettings() {
    fetch('/api/account/settings')
        .then(r => r.json())
        .then(({ fields, secrets_set }) => {
            _setVal('acctSnowInstance',      fields.SNOW_INSTANCE);
            _setVal('acctSnowUsername',      fields.SNOW_USERNAME);
            _setVal('acctAzureOrg',          fields.AZURE_ORG);
            _setVal('acctAzureProject',      fields.AZURE_PROJECT);
            _setVal('acctPtcBaseUrl',        fields.PTC_BASE_URL);
            _setVal('acctPtcUsername',       fields.PTC_USERNAME);
            _setVal('acctWindchillUrl',      fields.WINDCHILL_TEST_URL);
            _setVal('acctWindchillUsername', fields.WINDCHILL_TEST_USERNAME);

            const statusText = (isSet) => isSet ? '● currently set' : '○ not set';
            document.getElementById('acctSnowPasswordStatus').textContent  = statusText(secrets_set.SNOW_PASSWORD);
            document.getElementById('acctAzurePatStatus').textContent      = statusText(secrets_set.AZURE_PAT);
            document.getElementById('acctPtcPasswordStatus').textContent   = statusText(secrets_set.PTC_PASSWORD);
        })
        .catch(() => {});
}

/* ── Dashboard tab — manage home page tiles (restore hidden ones) ── */
function _populateHomeTileManageList() {
    const list = document.getElementById('homeTileManageList');
    if (!list) return;

    fetch('/api/home/preferences')
        .then(r => r.json())
        .then(({ preferences, tiles }) => {
            const hidden = preferences.hidden || [];
            list.innerHTML = tiles.map(t => `
                <label class="settings-radio-option" style="display:flex;align-items:center;gap:6px;">
                    <input type="checkbox" data-tile-id="${t.id}" ${hidden.includes(t.id) ? '' : 'checked'}
                           onchange="_toggleHomeTileVisibility('${t.id}', this.checked)">
                    ${t.title} <span class="settings-hint">(${t.category})</span>
                </label>`).join('');
        })
        .catch(() => { list.innerHTML = '<span class="settings-hint">Failed to load tiles.</span>'; });
}

let _homePrefsDirty = false;

function _toggleHomeTileVisibility(id, visible) {
    fetch('/api/home/preferences')
        .then(r => r.json())
        .then(({ preferences }) => {
            let hidden = preferences.hidden || [];
            let favorites = preferences.favorites || [];
            let quick_launch = preferences.quick_launch || [];
            if (visible) {
                hidden = hidden.filter(h => h !== id);
            } else if (!hidden.includes(id)) {
                hidden.push(id);
                favorites = favorites.filter(f => f !== id);
                quick_launch = quick_launch.filter(q => q !== id);
            }
            return fetch('/api/home/preferences', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ hidden, favorites, quick_launch }),
            });
        })
        .then(() => { _homePrefsDirty = true; });
}

function saveAccountSettings() {
    const payload = {
        SNOW_INSTANCE:           document.getElementById('acctSnowInstance').value.trim(),
        SNOW_USERNAME:           document.getElementById('acctSnowUsername').value.trim(),
        SNOW_PASSWORD:           document.getElementById('acctSnowPassword').value,
        AZURE_ORG:               document.getElementById('acctAzureOrg').value.trim(),
        AZURE_PROJECT:           document.getElementById('acctAzureProject').value.trim(),
        AZURE_PAT:               document.getElementById('acctAzurePat').value,
        PTC_BASE_URL:            document.getElementById('acctPtcBaseUrl').value.trim(),
        PTC_USERNAME:            document.getElementById('acctPtcUsername').value.trim(),
        PTC_PASSWORD:            document.getElementById('acctPtcPassword').value,
        WINDCHILL_TEST_URL:      document.getElementById('acctWindchillUrl').value.trim(),
        WINDCHILL_TEST_USERNAME: document.getElementById('acctWindchillUsername').value.trim(),
    };

    const status = document.getElementById('acctSaveStatus');
    status.textContent = 'Saving…';

    fetch('/api/account/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    })
        .then(r => r.json())
        .then(() => {
            status.textContent = 'Saved. Restart the app for changes to take effect.';
            document.getElementById('acctSnowPassword').value = '';
            document.getElementById('acctAzurePat').value = '';
            document.getElementById('acctPtcPassword').value = '';
            _populateAccountSettings();
        })
        .catch(() => { status.textContent = 'Save failed — check the server log.'; });
}

function resetPreferences() {
    if (!confirm('Reset all preferences to defaults?')) return;
    localStorage.removeItem(_PREFS_KEY);
    applyTheme('light', false);
    applyFontSize('medium', false);
    applyFontFamily('default', false);
    applyFontColor('', false);
    applyModuleDensity('comfortable', false);
    applyModulePanelWidth('standard', false);
    applyModuleAnimations(true, false);
    _populateSettingsUI();
}

/* ── Load saved preferences on startup ── */
function _loadPreferences() {
    const p = _getPrefs();
    if (p.theme)       applyTheme(p.theme, false);
    if (p.fontSize)    applyFontSize(p.fontSize, false);
    if (p.accentColor) applyAccentColor(p.accentColor, false);
    if (p.fontFamily)  applyFontFamily(p.fontFamily, false);
    if (p.fontColor)   applyFontColor(p.fontColor, false);
    applyModuleDensity(p.moduleDensity || 'comfortable', false);
    applyModulePanelWidth(p.modulePanelWidth || 'standard', false);
    applyModuleAnimations(p.moduleAnimations !== false, false);

    /* Watch system colour-scheme changes when theme = 'system' */
    window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
        if ((_getPrefs().theme || 'light') === 'system') applyTheme('system', false);
    });

    /* If dark mode is already active, scan content once DOM is fully painted */
    if (document.documentElement.getAttribute('data-theme') === 'dark') {
        requestAnimationFrame(_applyDarkToContent);
    }
}


/* ══════════════════════════════════════════════════════
   DOWNLOAD PANEL
══════════════════════════════════════════════════════ */

function openDownloadPanel() {
    document.getElementById('downloadPanel')?.classList.remove('hidden');
}

function closeDownloadPanel() {
    document.getElementById('downloadPanel')?.classList.add('hidden');
    const status = document.getElementById('packageDownloadStatus');
    if (status) { status.className = 'hidden'; status.textContent = ''; }
}

/* ── Close on backdrop click ── */
document.addEventListener('DOMContentLoaded', () => {
    const backdrop = document.getElementById('downloadPanel');
    if (backdrop) {
        backdrop.addEventListener('click', (e) => {
            if (e.target === backdrop) closeDownloadPanel();
        });
    }
});


/* ══════════════════════════════════════════════════════
   PACKAGE DOWNLOAD
══════════════════════════════════════════════════════ */

let _pkgFormat = 'zip';

const _PKG_DOWNLOAD_ICON = `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor"
    stroke-width="2" width="15" height="15">
    <path d="M10 2v10"/><polyline points="6 8 10 12 14 8"/>
    <path d="M4 14v2a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2v-2"/></svg>`;

/* Switches the panel between "Source ZIP" (any module, runs with Python)
   and "Desktop App" (.exe — only modules with a PyInstaller build, see
   _DESKTOP_APPS in app.py, expose the data-desktop-app="1" option flag). */
function setPackageFormat(format) {
    _pkgFormat = format;
    const select     = document.getElementById('packageModuleSelect');
    const zipOptions = document.getElementById('pkgZipOptions');
    const exeNote    = document.getElementById('pkgExeNote');
    const desc       = document.getElementById('pkgFormatDesc');
    const btn        = document.getElementById('pkgDownloadBtn');
    if (!select) return;

    const isExe = format === 'exe';
    zipOptions?.classList.toggle('hidden', isExe);
    exeNote?.classList.toggle('hidden', !isExe);
    if (desc) {
        desc.textContent = isExe
            ? 'Download a pre-built Windows desktop app for a module that has one — a native app window, not a browser tab or Python source.'
            : 'Download a module as a self-contained ZIP for offline or standalone installation. Includes the module code, common framework, help files, and optionally data folders.';
    }

    let pickedDesktopOption = false;
    Array.from(select.options).forEach(opt => {
        const isDesktopOption = opt.dataset.desktopApp === '1';
        const show = !isExe || isDesktopOption;
        opt.hidden = !show;
        opt.disabled = !show;
        if (isExe && isDesktopOption && !pickedDesktopOption) {
            select.value = opt.value;
            pickedDesktopOption = true;
        }
    });

    if (btn) btn.innerHTML = `${_PKG_DOWNLOAD_ICON} ${isExe ? 'Download Desktop App' : 'Download Package'}`;
}

function downloadModulePackage() {
    const select = document.getElementById('packageModuleSelect');
    const status = document.getElementById('packageDownloadStatus');
    const btn    = document.getElementById('pkgDownloadBtn');
    if (!select) return;

    const module = select.value;
    const isExe  = _pkgFormat === 'exe';

    let url, filename;
    if (isExe) {
        url = `/api/download-desktop/${module}`;
        filename = `${module}-desktop-app.zip`;
    } else {
        const data    = document.getElementById('pkgIncludeData')?.checked    ? '1' : '0';
        const help    = document.getElementById('pkgIncludeHelp')?.checked    ? '1' : '0';
        const folders = document.getElementById('pkgIncludeFolders')?.checked ? '1' : '0';
        url = `/api/download-package/${module}?data=${data}&help=${help}&folders=${folders}`;
        filename = `ops-platform-${module}.zip`;
    }

    if (btn) { btn.disabled = true; btn.textContent = isExe ? 'Preparing desktop app…' : 'Preparing…'; }
    if (status) {
        status.className = '';
        status.textContent = isExe ? 'Packaging desktop app…' : 'Packaging files…';
        status.classList.remove('hidden');
    }

    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);

    setTimeout(() => {
        if (status) { status.className = 'pkg-success'; status.textContent = '✓ Download started'; }
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = `${_PKG_DOWNLOAD_ICON} ${isExe ? 'Download Desktop App' : 'Download Package'}`;
        }
    }, 1200);
}


/* ── Wire everything on DOM ready ────────────────────── */
document.addEventListener('DOMContentLoaded', () => {
    _normalizeRailTooltips();
    _loadPreferences();
    _observeDarkContent(); /* watch for dynamically loaded module content */
    _initFlyPanelResize();

    /* Legacy .help-btn elements */
    document.querySelectorAll('.help-btn').forEach(btn => {
        btn.addEventListener('click', toggleHelpDropdown);
    });
});


/* ── Legacy dock toggle shim (no-op, kept for safety) ── */
function toggleDock() { /* replaced by fly panel */ }
function applyFilters() {
    const fp = document.getElementById('filterPanel');
    if (fp) fp.classList.toggle('active');
}

/* Admin-only per-module tracker timing editor used by Ops Center and DCN. */
const _moduleTimingCache = {};
function _timingTitle(value) {
    return String(value).split('_').map(part => part.charAt(0).toUpperCase() + part.slice(1)).join(' ');
}
function _timingEscape(value) {
    const node = document.createElement('span'); node.textContent = value; return node.innerHTML;
}
async function loadModuleTimings(moduleKey) {
    const container = document.getElementById(`${moduleKey}TimingRows`);
    if (!container) return;
    const response = await fetch('/api/admin/tracker-timings');
    const data = await response.json();
    if (!response.ok) { container.textContent = data.error || 'Unable to load timings.'; return; }
    const prefix = `${moduleKey}_`;
    const timings = Object.fromEntries(Object.entries(data.timings || {}).filter(([key]) => key.startsWith(prefix)));
    _moduleTimingCache[moduleKey] = timings;
    container.innerHTML = Object.entries(timings).map(([tracker, settings]) => `
        <div class="settings-group module-timing-card" data-tracker="${_timingEscape(tracker)}">
            <label class="settings-label">${_timingEscape(_timingTitle(tracker.slice(prefix.length)))}</label>
            ${Object.entries(settings).map(([setting, value]) => `<label class="settings-radio-option" style="display:grid;grid-template-columns:minmax(150px,1fr) 90px 55px;gap:8px;align-items:center;">
                <span>${_timingEscape(_timingTitle(setting))}</span>
                <input type="number" min="0.1" max="3600" step="0.1" data-setting="${_timingEscape(setting)}" value="${Number(value)}">
                <span class="settings-hint">seconds</span>
            </label>`).join('')}
        </div>`).join('');
}
async function saveModuleTimings(moduleKey) {
    const status = document.getElementById(`${moduleKey}TimingStatus`);
    const timings = {};
    document.querySelectorAll(`#${moduleKey}TimingRows .module-timing-card`).forEach(card => {
        timings[card.dataset.tracker] = {};
        card.querySelectorAll('input[data-setting]').forEach(input => {
            timings[card.dataset.tracker][input.dataset.setting] = Number(input.value);
        });
    });
    status.textContent = 'Saving...';
    const response = await fetch('/api/admin/tracker-timings', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({timings})
    });
    const data = await response.json();
    status.textContent = response.ok ? 'Saved. Values apply on the next tracker run.' : (data.error || 'Save failed.');
}
