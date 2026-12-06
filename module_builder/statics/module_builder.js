// Module Builder — wizard JS
(function () {
  'use strict';

  const state = {
    icons: [],
    colorPresets: [],
    categories: [],
    existingModules: [],
    selectedIcon: 'box',
    selectedColor: null,
  };

  const TABS = ['basic', 'files', 'review'];
  let currentTabIndex = 0;

  function slugify(title) {
    return (title || '')
      .trim()
      .replace(/[^a-zA-Z0-9]+/g, '_')
      .replace(/^_+|_+$/g, '')
      .toLowerCase();
  }

  // ── Tabs ─────────────────────────────────────────────────────────────

  function showTab(name) {
    document.querySelectorAll('.mb-tab').forEach(t => t.classList.toggle('active', t.dataset.tab === name));
    document.querySelectorAll('.mb-tab-panel').forEach(p => p.classList.toggle('active', p.id === 'tab-' + name));
    currentTabIndex = TABS.indexOf(name);
    document.getElementById('mbPrevBtn').style.visibility = currentTabIndex === 0 ? 'hidden' : 'visible';
    document.getElementById('mbNextBtn').style.visibility = currentTabIndex === TABS.length - 1 ? 'hidden' : 'visible';
  }

  document.querySelectorAll('.mb-tab').forEach(t => t.addEventListener('click', () => showTab(t.dataset.tab)));
  document.getElementById('mbPrevBtn').addEventListener('click', () => showTab(TABS[Math.max(0, currentTabIndex - 1)]));
  document.getElementById('mbNextBtn').addEventListener('click', () => showTab(TABS[Math.min(TABS.length - 1, currentTabIndex + 1)]));

  // ── Load reference data ─────────────────────────────────────────────

  async function loadReferenceData() {
    const [iconsRes, portRes, modulesRes] = await Promise.all([
      fetch('/api/module-builder/icons').then(r => r.json()),
      fetch('/api/module-builder/next-port').then(r => r.json()),
      fetch('/api/module-builder/existing-modules').then(r => r.json()),
    ]);
    state.icons = iconsRes.icons;
    state.colorPresets = iconsRes.color_presets;
    state.categories = iconsRes.categories;
    state.existingModules = modulesRes;

    document.getElementById('mbPort').value = portRes.port;

    const catSel = document.getElementById('mbCategory');
    catSel.innerHTML = state.categories.map(c => `<option value="${c}">${c}</option>`).join('');

    renderIconGrid();
    renderColorSwatches();
    renderLinkedModules();
  }

  function renderIconGrid() {
    const grid = document.getElementById('mbIconGrid');
    grid.innerHTML = '';
    state.icons.forEach(icon => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'mb-icon-btn' + (icon.id === state.selectedIcon ? ' selected' : '');
      btn.title = icon.label;
      btn.innerHTML = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${icon.svg}</svg>`;
      btn.addEventListener('click', () => {
        state.selectedIcon = icon.id;
        grid.querySelectorAll('.mb-icon-btn').forEach(b => b.classList.remove('selected'));
        btn.classList.add('selected');
      });
      grid.appendChild(btn);
    });
  }

  function renderColorSwatches() {
    const row = document.getElementById('mbColorPresets');
    row.innerHTML = '';
    state.colorPresets.forEach((c, i) => {
      const sw = document.createElement('div');
      sw.className = 'mb-swatch' + (i === 0 ? ' selected' : '');
      sw.style.background = c.fg;
      sw.title = `${c.bg} / ${c.fg}`;
      sw.addEventListener('click', () => {
        state.selectedColor = c;
        row.querySelectorAll('.mb-swatch').forEach(s => s.classList.remove('selected'));
        sw.classList.add('selected');
      });
      row.appendChild(sw);
    });
    state.selectedColor = state.colorPresets[0] || { bg: '#eceff1', fg: '#37474f' };
  }

  function renderLinkedModules() {
    const box = document.getElementById('mbLinkedModules');
    box.innerHTML = state.existingModules.map(m =>
      `<label class="mb-checkbox-label"><input type="checkbox" class="mb-linked-module" value="${m.id}"> ${m.title}</label>`
    ).join('');
  }

  // ── Title -> id auto-derivation + collision check ───────────────────

  const titleInput = document.getElementById('mbTitle');
  const idInput = document.getElementById('mbId');
  let idManuallyEdited = false;

  titleInput.addEventListener('input', () => {
    if (!idManuallyEdited) {
      idInput.value = slugify(titleInput.value);
      checkSlug();
    }
  });
  idInput.addEventListener('input', () => { idManuallyEdited = true; checkSlug(); });

  let slugCheckTimer = null;
  function checkSlug() {
    clearTimeout(slugCheckTimer);
    slugCheckTimer = setTimeout(async () => {
      const id = idInput.value.trim();
      if (!id) return;
      const r = await fetch(`/api/module-builder/slug-check?id=${encodeURIComponent(id)}`);
      const d = await r.json();
      document.getElementById('mbIdHint').textContent = (d.collisions || []).join(' ');
    }, 300);
  }

  // ── Gather payload ───────────────────────────────────────────────────
  // UI Components (table/cards/chips/rail panels/toolbar/switches) now come
  // from the live canvas (builder-canvas.js) as a single page_spec, instead
  // of flat per-component fields.

  function gatherPayload() {
    return {
      title: titleInput.value.trim(),
      id: idInput.value.trim(),
      description: document.getElementById('mbDescription').value.trim(),
      category: document.getElementById('mbCategory').value,
      icon_id: state.selectedIcon,
      color_bg: state.selectedColor ? state.selectedColor.bg : '#eceff1',
      color_fg: state.selectedColor ? state.selectedColor.fg : '#37474f',
      quick_launch: document.getElementById('mbQuickLaunch').checked,
      featured: document.getElementById('mbFeatured').checked,
      port: parseInt(document.getElementById('mbPort').value, 10) || null,
      gen_service: document.getElementById('mbGenService').checked,
      gen_help: document.getElementById('mbGenHelp').checked,
      gen_standalone_app: document.getElementById('mbGenStandalone').checked,
      linked_modules: Array.from(document.querySelectorAll('.mb-linked-module:checked')).map(el => el.value),
      page_spec: window.ModuleBuilderCanvas ? window.ModuleBuilderCanvas.getPageSpec() : { blocks: [] },
    };
  }

  // ── Preview / Create ─────────────────────────────────────────────────

  function escapeHtml(s) {
    return (s || '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function renderDiff(diffText) {
    if (!diffText.trim()) return '<div class="mb-diff">(no changes)</div>';
    const lines = diffText.split('\n').map(line => {
      const cls = line.startsWith('+') ? 'add-line' : line.startsWith('-') ? 'del-line' : '';
      return `<span class="${cls}">${escapeHtml(line)}</span>`;
    });
    return `<div class="mb-diff">${lines.join('\n')}</div>`;
  }

  let lastPreview = null;

  let exactPreviewTimer = null;
  async function refreshExactPagePreview() {
    const frame = document.getElementById('mbExactPagePreview');
    const payload = gatherPayload();
    if (!frame || !payload.title || !payload.id) return;
    try {
      const r = await fetch('/api/module-builder/rendered-preview', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
      });
      const d = await r.json();
      if (r.ok && d.url) frame.src = d.url;
    } catch (e) {
      // The editor stays usable if the disposable preview cannot be refreshed.
    }
  }

  function scheduleExactPagePreview() {
    clearTimeout(exactPreviewTimer);
    exactPreviewTimer = setTimeout(refreshExactPagePreview, 350);
  }

  // Render the same page specification that will be written to the generated
  // template.  The canvas deliberately includes editing chrome (block headers,
  // delete buttons and resize handles); this preview does not, so the Review
  // step answers the more useful question: "what will the module page look
  // like to its users?"
  function renderGeneratedPagePreview(host, payload) {
    if (!host || !window.BlockRenderer) return;

    const blocks = (payload.page_spec && payload.page_spec.blocks) || [];
    const iconsById = {};
    state.icons.forEach(icon => { iconsById[icon.id] = icon; });
    const page = document.createElement('section');
    page.className = 'mb-generated-page';

    const header = document.createElement('div');
    header.className = 'mb-generated-page-header';
    header.textContent = payload.title || 'New module';
    page.appendChild(header);

    const layout = document.createElement('div');
    layout.className = 'mb-generated-page-layout';
    const rail = document.createElement('aside');
    rail.className = 'mb-generated-page-rail';
    const content = document.createElement('div');
    content.className = 'mb-generated-page-content';
    layout.appendChild(rail);
    layout.appendChild(content);
    page.appendChild(layout);

    const panels = blocks.filter(block => block.type === 'rail_panel');
    panels.forEach((block, index) => {
      const cfg = block.config || {};
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'rail-btn' + (index === 0 ? ' active' : '');
      button.title = cfg.title || 'Panel';
      button.appendChild(BlockRenderer.iconSvg(cfg.icon_id, iconsById, 18));
      button.addEventListener('click', () => {
        rail.querySelectorAll('.rail-btn').forEach(el => el.classList.remove('active'));
        button.classList.add('active');
      });
      rail.appendChild(button);
    });
    if (!panels.length) rail.classList.add('mb-generated-page-rail-empty');

    blocks.filter(block => block.type === 'toolbar').forEach(block => {
      const toolbar = BlockRenderer.renderBlock(block, { iconsById });
      toolbar.classList.add('mb-generated-page-toolbar');
      content.appendChild(toolbar);
    });

    const intro = document.createElement('p');
    intro.className = 'mb-generated-page-intro';
    intro.textContent = payload.description || 'Your module content will appear here.';
    content.appendChild(intro);

    const grid = document.createElement('div');
    grid.className = 'mb-generated-page-grid';
    const contentBlocks = blocks.filter(block => !['toolbar', 'rail_panel'].includes(block.type));
    contentBlocks.forEach(block => {
      const wrapper = document.createElement('div');
      wrapper.className = 'mb-generated-page-block';
      wrapper.style.gridColumn = (block.x + 1) + ' / span ' + block.w;
      wrapper.style.gridRow = (block.y + 1) + ' / span ' + block.h;
      wrapper.appendChild(BlockRenderer.renderBlock(block, { iconsById }));
      grid.appendChild(wrapper);
    });
    if (!contentBlocks.length) {
      grid.appendChild(BlockRenderer.text('div', 'mb-canvas-empty',
        'No content blocks have been added. Return to UI Components to build the page.'));
    }
    content.appendChild(grid);
    host.appendChild(page);
  }

  async function runPreview() {
    const resultBox = document.getElementById('mbPreviewResult');
    resultBox.innerHTML = '<p style="font-size:13px;color:var(--ds-text-muted)">Generating preview…</p>';
    const payload = gatherPayload();
    const r = await fetch('/api/module-builder/preview', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    });
    const d = await r.json();
    if (!r.ok) {
      resultBox.innerHTML = `<div class="mb-error-box">${escapeHtml(d.error || 'Preview failed.')}</div>`;
      return;
    }
    lastPreview = { payload, result: d };

    let html = '';
    if (d.collisions && d.collisions.length) {
      html += `<div class="mb-error-box">${d.collisions.map(escapeHtml).join('<br>')}</div>`;
    }
    if (d.warnings && d.warnings.length) {
      html += `<div class="mb-warning-box">${d.warnings.map(escapeHtml).join('<br>')}</div>`;
    }

    const fileNames = Object.keys(d.files);
    html += `<details class="mb-generated-files"><summary>Generated files and source changes (${fileNames.length} files)</summary>`;
    html += `<div class="mb-file-tree"><div id="mbFileList">`;
    html += fileNames.map((f, i) => `<div class="mb-file-item${i === 0 ? ' active' : ''}" data-file="${escapeHtml(f)}">${escapeHtml(f)}</div>`).join('');
    html += `</div><div class="mb-file-content" id="mbFileContent">${escapeHtml(d.files[fileNames[0]] || '')}</div></div>`;

    html += `<div class="mb-subheading" style="margin-top:14px">app.py changes</div>${renderDiff(d.app_py_diff)}`;
    html += `<div class="mb-subheading" style="margin-top:14px">common/home_tiles.py changes</div>${renderDiff(d.home_tiles_diff)}</details>`;

    if (!d.collisions || !d.collisions.length) {
      html += `
        <div class="mb-confirm-row">
          <input type="text" id="mbConfirmId" class="panel-input" placeholder="Type '${escapeHtml(d.spec.id)}' to confirm">
          <button class="primary-btn" id="mbCreateBtn" type="button">Create Module</button>
        </div>`;
    }

    resultBox.innerHTML = html;
    refreshExactPagePreview();

    document.querySelectorAll('.mb-file-item').forEach(item => {
      item.addEventListener('click', () => {
        document.querySelectorAll('.mb-file-item').forEach(i => i.classList.remove('active'));
        item.classList.add('active');
        document.getElementById('mbFileContent').textContent = d.files[item.dataset.file] || '';
      });
    });

    const createBtn = document.getElementById('mbCreateBtn');
    if (createBtn) createBtn.addEventListener('click', doCreate);
  }

  async function doCreate() {
    const confirmInput = document.getElementById('mbConfirmId');
    if (!lastPreview || confirmInput.value.trim() !== lastPreview.result.spec.id) {
      alert('Type the exact module id to confirm.');
      return;
    }
    const payload = Object.assign({}, lastPreview.payload, { confirmed: true });
    const r = await fetch('/api/module-builder/create', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    });
    const d = await r.json();
    const resultBox = document.getElementById('mbPreviewResult');
    if (!r.ok) {
      resultBox.insertAdjacentHTML('beforeend', `<div class="mb-error-box">${escapeHtml(d.error || 'Create failed.')}</div>`);
      return;
    }
    let html = `<div class="mb-success-box"><strong>Module created.</strong> ${d.files_written.length} files written.
      <br><strong>Restart the dev server</strong> (python app.py) to load the new module.</div>`;
    if (d.warnings && d.warnings.length) {
      html += `<div class="mb-warning-box">${d.warnings.map(escapeHtml).join('<br>')}</div>`;
    }
    resultBox.insertAdjacentHTML('beforeend', html);
  }

  document.getElementById('mbPreviewBtn').addEventListener('click', runPreview);
  window.addEventListener('module-builder-page-change', scheduleExactPagePreview);
  [titleInput, idInput, document.getElementById('mbDescription')].forEach(el =>
    el.addEventListener('input', scheduleExactPagePreview));

  loadReferenceData();
  if (window.ModuleBuilderCanvas) window.ModuleBuilderCanvas.init();
})();

/* ── Connect Help button to Module Builder's help topics ── */
async function loadModuleHelpData() {
    const ip = document.getElementById('helpModalIndexPane');
    const cp = document.getElementById('helpModalContentPane');
    const mt = document.getElementById('helpModuleTitle');
    if (!ip || !cp) return;
    ip.innerHTML = "<div style='padding:14px;font-size:12px;color:#888'>Loading help…</div>";
    try {
        const r = await fetch('/api/help/module-builder');
        const d = await r.json();
        if (mt) mt.textContent = d.module_title || 'Module Builder Help';
        ip.innerHTML = '';
        (d.topics || []).forEach(t => {
            const b = document.createElement('button');
            b.className = 'help-index-item';
            b.textContent = t.title;
            b.onclick = () => {
                document.querySelectorAll('.help-index-item').forEach(x => x.classList.remove('active-help-topic'));
                b.classList.add('active-help-topic');
                cp.innerHTML = t.content || '';
            };
            ip.appendChild(b);
        });
        if (d.topics && d.topics.length) ip.firstChild.click();
    } catch (e) {
        ip.innerHTML = "<div style='padding:14px;font-size:12px;color:#ef4444'>Help failed to load.</div>";
    }
}
