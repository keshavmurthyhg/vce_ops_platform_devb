/* ============================================================
   WORD_COMPARE.JS
   Wires the upload/compare toolbar to /word_compare/compare and
   renders the section diff, images and change-log views.
============================================================ */

let wcSections    = [];
let wcSectionData = {};
let wcTotals      = {};
let wcImagesOld   = [];
let wcImagesNew   = [];

let activeSection = null;
let rowsPerPage   = 10;
let currentPage   = 1;
let hasResults    = false;

const pageState = { maxPage: 1, total: 0 };

/* ============================================================
   UPLOAD STRIP
============================================================ */
function updateFileNameLabel(inputId, labelId, defaultText) {
    const input = document.getElementById(inputId);
    const label = document.getElementById(labelId);
    if (label) label.textContent = input?.files?.length ? input.files[0].name : defaultText;
    toggleCompareBtn();
}

function toggleCompareBtn() {
    const oldF = document.getElementById('oldFile');
    const newF = document.getElementById('newFile');
    const btn  = document.getElementById('compareBtn');
    if (btn) btn.disabled = !(oldF?.files?.length && newF?.files?.length);
}

/* ============================================================
   RUN COMPARE
============================================================ */
async function runCompare() {
    const oldF = document.getElementById('oldFile');
    const newF = document.getElementById('newFile');
    if (!oldF?.files?.length || !newF?.files?.length) {
        alert('Please select both the base and revision documents.');
        return;
    }

    const fd = new FormData();
    fd.append('oldFile', oldF.files[0]);
    fd.append('newFile', newF.files[0]);

    showProgress('Comparing documents...');
    try {
        const res  = await fetch('/word_compare/compare', { method: 'POST', body: fd });
        const data = await res.json();
        if (!res.ok || data.error) {
            failProgress(data.error || 'Compare failed');
            alert(data.error || 'Compare failed');
            return;
        }
        applyCompareResult(data);
        completeProgress('Comparison complete');
    } catch (e) {
        console.error(e);
        failProgress('Compare failed');
        alert('Compare failed');
    }
}

function applyCompareResult(data) {
    wcSections    = data.sections || [];
    wcSectionData = data.section_data || {};
    wcTotals      = data.totals || {};
    wcImagesOld   = data.images_old || [];
    wcImagesNew   = data.images_new || [];

    const oldHeader = document.getElementById('oldDocHeader');
    const newHeader = document.getElementById('newDocHeader');
    if (oldHeader) oldHeader.textContent = data.file1_name || 'Base Document';
    if (newHeader) newHeader.textContent = data.file2_name || 'Revised Document';

    setText('secKpiMod', wcTotals.modified ?? 0);
    setText('secKpiAdd', wcTotals.added ?? 0);
    setText('secKpiRem', wcTotals.removed ?? 0);

    setText('kpiAdded',    wcTotals.added ?? 0);
    setText('kpiRemoved',  wcTotals.removed ?? 0);
    setText('kpiModified', wcTotals.modified ?? 0);
    setText('kpiTotal',    wcTotals.total ?? 0);
    const kpiSidebar = document.getElementById('kpiSidebar');
    if (kpiSidebar) kpiSidebar.style.display = 'block';

    activeSection = wcSections[0] || null;
    currentPage   = 1;
    hasResults    = true;

    renderSectionTabs();
    renderDiffLines();
    renderImages();
    renderLog();

    const emptyState = document.getElementById('emptyState');
    if (emptyState) emptyState.style.display = 'none';

    const sidebarDl = document.getElementById('sidebarDownloadBtn');
    if (sidebarDl) sidebarDl.disabled = false;

    switchView('diff');
}

function setText(id, value) {
    const el = document.getElementById(id);
    if (el) el.textContent = value;
}

/* ============================================================
   SECTION TABS
============================================================ */
function renderSectionTabs() {
    const wrap = document.getElementById('sectionTabs');
    if (!wrap) return;
    wrap.innerHTML = '';

    wcSections.forEach(key => {
        const sd = wcSectionData[key] || {};
        const changes = (sd.added || 0) + (sd.removed || 0) + (sd.modified || 0);
        const label = key === '__preamble__' ? 'Preamble' : key;

        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'wc-section-tab' + (key === activeSection ? ' active' : '');
        btn.innerHTML = `<span class="tab-label">${escapeHtml(label)}</span>` +
            (changes > 0 ? `<span class="tab-badge">${changes}</span>` : '');
        btn.addEventListener('click', () => {
            activeSection = key;
            currentPage = 1;
            renderSectionTabs();
            renderDiffLines();
        });
        wrap.appendChild(btn);
    });
}

/* ============================================================
   DIFF LINES + PAGINATION
============================================================ */
function renderDiffLines() {
    const leftPane  = document.getElementById('leftLines');
    const rightPane = document.getElementById('rightLines');
    if (!leftPane || !rightPane) return;

    const sd      = wcSectionData[activeSection] || {};
    const oldRows = sd.old_rows || [];
    const newRows = sd.new_rows || [];
    const total   = Math.max(oldRows.length, newRows.length);
    const perPage = rowsPerPage >= 9999 ? Math.max(total, 1) : rowsPerPage;
    const maxPage = Math.max(1, Math.ceil(total / perPage));

    if (currentPage > maxPage) currentPage = maxPage;
    const start = (currentPage - 1) * perPage;
    const end   = Math.min(start + perPage, total);

    pageState.maxPage = maxPage;
    pageState.total   = total;

    leftPane.innerHTML  = '';
    rightPane.innerHTML = '';

    for (let i = start; i < end; i++) {
        const o = oldRows[i] || { text: '', css: 'blank' };
        const n = newRows[i] || { text: '', css: 'blank' };

        const l = document.createElement('div');
        l.className = `diff-line ${o.css}`;
        l.textContent = o.text;

        const r = document.createElement('div');
        r.className = `diff-line ${n.css}`;
        r.textContent = n.text;

        leftPane.appendChild(l);
        rightPane.appendChild(r);
    }

    const pgLabel = document.getElementById('pgLabel');
    if (pgLabel) pgLabel.textContent = total ? `${start + 1} to ${end} of ${total}` : '0 to 0 of 0';

    setDisabled('pgFirst', currentPage <= 1);
    setDisabled('pgPrev',  currentPage <= 1);
    setDisabled('pgNext',  currentPage >= maxPage);
    setDisabled('pgLast',  currentPage >= maxPage);
}

function setDisabled(id, value) {
    const el = document.getElementById(id);
    if (el) el.disabled = value;
}

function setTabsPerPage(value) {
    rowsPerPage = parseInt(value, 10);
    currentPage = 1;
    renderDiffLines();
}

function goPage(direction) {
    if (direction === 'first') currentPage = 1;
    else if (direction === 'prev') currentPage = Math.max(1, currentPage - 1);
    else if (direction === 'next') currentPage = Math.min(pageState.maxPage, currentPage + 1);
    else if (direction === 'last') currentPage = pageState.maxPage;
    renderDiffLines();
}

/* ============================================================
   IMAGES VIEW
============================================================ */
function renderImages() {
    fillImagesPanel('imagesOld', wcImagesOld);
    fillImagesPanel('imagesNew', wcImagesNew);
}

function fillImagesPanel(containerId, images) {
    const c = document.getElementById(containerId);
    if (!c) return;
    c.innerHTML = '';

    if (!images || !images.length) {
        c.innerHTML = '<div class="images-empty">No images found</div>';
        return;
    }

    images.forEach((img, idx) => {
        const card = document.createElement('div');
        card.className = 'doc-image-card';

        const im = document.createElement('img');
        im.src = `data:${img.mime};base64,${img.data}`;
        im.alt = `Image ${idx + 1}`;

        const cap = document.createElement('div');
        cap.className = 'doc-image-label';
        cap.textContent = `Image ${idx + 1}`;

        card.appendChild(im);
        card.appendChild(cap);
        c.appendChild(card);
    });
}

/* ============================================================
   CHANGE LOG VIEW
============================================================ */
function renderLog() {
    const body = document.getElementById('logBody');
    if (!body) return;
    body.innerHTML = '';

    let idx = 1;
    wcSections.forEach(key => {
        const sd = wcSectionData[key] || {};
        (sd.change_log || []).forEach(entry => {
            const tr = document.createElement('tr');
            tr.innerHTML = `<td>${idx}</td><td>${escapeHtml(key)}</td>` +
                `<td>${escapeHtml(capitalize(entry.type))}</td>` +
                `<td>${escapeHtml(entry.old)}</td><td>${escapeHtml(entry.new)}</td>`;
            body.appendChild(tr);
            idx++;
        });
    });

    if (idx === 1) {
        body.innerHTML = '<tr><td colspan="5" style="text-align:center;color:#94a3b8;padding:24px;">No changes recorded</td></tr>';
    }
}

/* ============================================================
   VIEW TOGGLE (Diff / Images / Change Log)
============================================================ */
function switchView(view) {
    if (!hasResults) return;

    const map = { diff: 'diffView', images: 'imagesView', log: 'logView' };
    Object.keys(map).forEach(key => {
        const el = document.getElementById(map[key]);
        if (el) el.style.display = key === view ? 'flex' : 'none';
    });

    document.getElementById('viewDiff')?.classList.toggle('active', view === 'diff');
    document.getElementById('viewImages')?.classList.toggle('active', view === 'images');
    document.getElementById('viewLog')?.classList.toggle('active', view === 'log');
}

/* ============================================================
   DOWNLOAD
============================================================ */
async function triggerDownload() {
    if (!hasResults) {
        alert('Run a comparison first.');
        return;
    }
    showProgress('Preparing download...');
    try {
        const res = await fetch('/word_compare/download');
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            failProgress(err.error || 'Download failed');
            alert(err.error || 'Download failed');
            return;
        }
        const blob = await res.blob();
        const cd = res.headers.get('content-disposition');
        const filename = cd?.match(/filename="?([^"]+)"?/)?.[1] || 'WordCompare.zip';

        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
        completeProgress(`Downloaded ${filename}`);
    } catch (e) {
        console.error(e);
        failProgress('Download failed');
        alert('Download failed');
    }
}

/* ============================================================
   CLEAR WORKSPACE (overrides the generic common.js version)
============================================================ */
function clearWorkspace() {
    const oldF = document.getElementById('oldFile');
    const newF = document.getElementById('newFile');
    if (oldF) oldF.value = '';
    if (newF) newF.value = '';
    setText('oldFileName', 'Select Base Document...');
    setText('newFileName', 'Select Revision Document...');
    setDisabled('compareBtn', true);
    setDisabled('sidebarDownloadBtn', true);

    wcSections = [];
    wcSectionData = {};
    wcTotals = {};
    wcImagesOld = [];
    wcImagesNew = [];
    activeSection = null;
    currentPage = 1;
    hasResults = false;

    const sectionTabs = document.getElementById('sectionTabs');
    if (sectionTabs) sectionTabs.innerHTML = '';
    const leftLines = document.getElementById('leftLines');
    if (leftLines) leftLines.innerHTML = '';
    const rightLines = document.getElementById('rightLines');
    if (rightLines) rightLines.innerHTML = '';
    fillImagesPanel('imagesOld', []);
    fillImagesPanel('imagesNew', []);
    const logBody = document.getElementById('logBody');
    if (logBody) logBody.innerHTML = '';

    setText('secKpiMod', '—');
    setText('secKpiAdd', '—');
    setText('secKpiRem', '—');
    const kpiSidebar = document.getElementById('kpiSidebar');
    if (kpiSidebar) kpiSidebar.style.display = 'none';
    const pgLabel = document.getElementById('pgLabel');
    if (pgLabel) pgLabel.textContent = '0 to 0 of 0';

    document.getElementById('diffView')?.style.setProperty('display', 'none');
    document.getElementById('imagesView')?.style.setProperty('display', 'none');
    document.getElementById('logView')?.style.setProperty('display', 'none');
    const emptyState = document.getElementById('emptyState');
    if (emptyState) emptyState.style.display = 'flex';

    document.getElementById('viewDiff')?.classList.add('active');
    document.getElementById('viewImages')?.classList.remove('active');
    document.getElementById('viewLog')?.classList.remove('active');

    if (typeof resetProcessingStatus === 'function') resetProcessingStatus();
}

/* ============================================================
   HELPERS
============================================================ */
function escapeHtml(str) {
    if (str === undefined || str === null) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}

function capitalize(s) {
    return s ? s.charAt(0).toUpperCase() + s.slice(1) : s;
}

/* ============================================================
   INIT
============================================================ */
document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('oldFile')?.addEventListener('change',
        () => updateFileNameLabel('oldFile', 'oldFileName', 'Select Base Document...'));
    document.getElementById('newFile')?.addEventListener('change',
        () => updateFileNameLabel('newFile', 'newFileName', 'Select Revision Document...'));
    document.getElementById('compareBtn')?.addEventListener('click', runCompare);

    document.getElementById('viewDiff')?.addEventListener('click', () => switchView('diff'));
    document.getElementById('viewImages')?.addEventListener('click', () => switchView('images'));
    document.getElementById('viewLog')?.addEventListener('click', () => switchView('log'));
});
