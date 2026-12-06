/* ======================================================
   EVENT VIEWER — floating window
   Draggable/resizable panel wrapping an iframe onto /event-viewer, so the
   page you were on never reloads or loses state. The iframe's src is set
   once on first open and never cleared, so re-opening after a close
   restores exactly where you left off instead of reloading.
====================================================== */

const EventViewerFloat = (() => {
    const STORAGE_KEY = 'evf_geometry_v1';
    const MIN_WIDTH = 480;
    const MIN_HEIGHT = 340;

    let win, iframe, header, resizeHandle;
    let iframeLoaded = false;
    let drag = null;   // {startX, startY, startLeft, startTop}
    let resize = null; // {startX, startY, startWidth, startHeight}

    function viewerUrl() {
        const params = new URLSearchParams();
        const defaults = window.EVENT_VIEWER_DEFAULTS || {};
        if (defaults.user) params.set('user', defaults.user);
        if (defaults.module) params.set('module', defaults.module);
        const query = params.toString();
        return '/event-viewer' + (query ? '?' + query : '');
    }

    function init() {
        // This script also loads inside the floating window's own iframe
        // (it extends the same layout) — never let the embedded copy open
        // a second, nested floating window.
        if (window.self !== window.top) return;

        win = document.getElementById('evfWindow');
        iframe = document.getElementById('evfIframe');
        header = document.getElementById('evfHeader');
        resizeHandle = document.getElementById('evfResizeHandle');
        if (!win) return;

        applyGeometry(loadGeometry());

        header.addEventListener('pointerdown', onDragStart);
        resizeHandle.addEventListener('pointerdown', onResizeStart);
        window.addEventListener('pointermove', onPointerMove);
        window.addEventListener('pointerup', onPointerUp);
        window.addEventListener('resize', clampIntoViewport);
    }

    function defaultGeometry() {
        const width = Math.min(900, window.innerWidth - 40);
        const height = Math.min(600, window.innerHeight - 80);
        return {
            width, height,
            left: window.innerWidth - width - 24,
            top: Math.max(64, window.innerHeight - height - 24),
        };
    }

    function loadGeometry() {
        try {
            const raw = localStorage.getItem(STORAGE_KEY);
            if (raw) return JSON.parse(raw);
        } catch (e) {}
        return defaultGeometry();
    }

    function saveGeometry() {
        try {
            localStorage.setItem(STORAGE_KEY, JSON.stringify({
                left: win.offsetLeft, top: win.offsetTop,
                width: win.offsetWidth, height: win.offsetHeight,
            }));
        } catch (e) {}
    }

    function applyGeometry(g) {
        win.style.left = g.left + 'px';
        win.style.top = g.top + 'px';
        win.style.width = g.width + 'px';
        win.style.height = g.height + 'px';
    }

    function clampIntoViewport() {
        // While hidden (display:none) offsetLeft/offsetWidth all read as 0,
        // which would corrupt the real position — nothing to clamp yet.
        if (win.classList.contains('hidden')) return;
        const maxLeft = window.innerWidth - 120;
        const maxTop = window.innerHeight - 40;
        let left = Math.min(Math.max(win.offsetLeft, -(win.offsetWidth - 120)), maxLeft);
        let top = Math.min(Math.max(win.offsetTop, 0), maxTop);
        win.style.left = left + 'px';
        win.style.top = top + 'px';
    }

    function setShield(on) {
        // While dragging/resizing, the iframe would otherwise swallow
        // pointermove events as the cursor crosses into it, stalling the
        // drag — a transparent shield in front of it keeps events on us.
        iframe.style.pointerEvents = on ? 'none' : 'auto';
    }

    function onDragStart(e) {
        if (e.target.closest('.evf-icon-btn')) return;
        drag = { startX: e.clientX, startY: e.clientY, startLeft: win.offsetLeft, startTop: win.offsetTop };
        setShield(true);
        header.setPointerCapture(e.pointerId);
    }

    function onResizeStart(e) {
        resize = { startX: e.clientX, startY: e.clientY, startWidth: win.offsetWidth, startHeight: win.offsetHeight };
        setShield(true);
        resizeHandle.setPointerCapture(e.pointerId);
    }

    function onPointerMove(e) {
        if (drag) {
            win.style.left = (drag.startLeft + (e.clientX - drag.startX)) + 'px';
            win.style.top = (drag.startTop + (e.clientY - drag.startY)) + 'px';
        } else if (resize) {
            const w = Math.max(MIN_WIDTH, resize.startWidth + (e.clientX - resize.startX));
            const h = Math.max(MIN_HEIGHT, resize.startHeight + (e.clientY - resize.startY));
            win.style.width = w + 'px';
            win.style.height = h + 'px';
        }
    }

    function onPointerUp() {
        if (drag || resize) {
            drag = null; resize = null;
            setShield(false);
            clampIntoViewport();
            saveGeometry();
        }
    }

    function open() {
        if (!iframeLoaded) {
            iframe.src = viewerUrl();
            iframeLoaded = true;
        }
        win.classList.remove('hidden');
        clampIntoViewport();
    }

    function close() {
        win.classList.add('hidden');
    }

    function toggle() {
        if (win.classList.contains('hidden')) open();
        else close();
    }

    function openFullPage() {
        window.open(viewerUrl(), '_blank');
    }

    document.addEventListener('DOMContentLoaded', init);

    return { toggle, open, close, openFullPage };
})();

window.EventViewerFloat = EventViewerFloat;
