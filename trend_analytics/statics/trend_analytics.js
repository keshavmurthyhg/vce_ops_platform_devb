(() => {
  const specs = JSON.parse(document.getElementById('chartSpecs').textContent);
  const savedDesign = JSON.parse(localStorage.getItem('trendChartDesign') || '{}');
  const state = { tab: 'ops', page: 1, layout: savedDesign.layout || '2x2' };
  const design = { legend: savedDesign.legend ?? true, legendPosition: savedDesign.legendPosition || (savedDesign.legend === false ? 'none' : 'auto'), legendOrientation: savedDesign.legendOrientation || 'horizontal', gridlines: savedDesign.gridlines ?? true, dataLabels: savedDesign.dataLabels || 'value', valueColor: savedDesign.valueColor || '#111827', valueColorCustom: savedDesign.valueColorCustom ?? false, valueSize: savedDesign.valueSize || 10, barSize: savedDesign.barSize || 1, barGap: savedDesign.barGap ?? 0.28, pieSize: savedDesign.pieSize || 0.85, palette: savedDesign.palette || 'office', lineWidth: savedDesign.lineWidth || 2, background: savedDesign.background || '#ffffff' };
  const paletteSets = {
    office: ['#0f9188', '#3276c6', '#e86f2c', '#8556b4', '#cf3e65', '#5e8f28', '#ba7a13', '#546779'],
    teal: ['#006d77', '#2a9d8f', '#83c5be', '#168aad', '#52b69a', '#76c893', '#99d98c', '#184e77'],
    vivid: ['#e63946', '#ff9f1c', '#2ec4b6', '#4361ee', '#9b5de5', '#f15bb5', '#00bbf9', '#80b918'],
    mono: ['#172a3a', '#34546d', '#527590', '#7196ad', '#91b5c7', '#afccd8', '#607d8b', '#263238']
  };
  const defaultTypes = { snow: 'clustered', ptc: 'line', azure_bugs: 'doughnut', azure_stories: 'bar', prod_failures: 'line', wm_failures: 'clustered', workers: 'line', wvs: 'pie3d', cadadmin: 'bar' };
  const chartTypes = { ...defaultTypes, ...(savedDesign.chartTypes || {}) };
  const chartStates = {};
  const chartZooms = {};
  const trackerOrder = {
    ops: ['snow', 'ptc', 'azure_bugs', 'azure_stories', 'prod_failures'],
    wm: ['wm_failures', 'workers', 'wvs', 'cadadmin']
  };
  const workspace = document.getElementById('chartWorkspace');
  const dots = document.getElementById('pageDots');

  function pageCount() {
    return Math.max(1, Math.ceil(Object.values(specs).filter(s => s.tab === state.tab).length / layoutCapacity()));
  }

  function visibleIds() {
    const ids = trackerOrder[state.tab].filter(id => specs[id]);
    const start = (state.page - 1) * layoutCapacity();
    return ids.slice(start, start + layoutCapacity());
  }

  function layoutCapacity() { return { '1x1': 1, '2x2': 4, '3x3': 9 }[state.layout] || 4; }
  function colors() { return paletteSets[design.palette] || paletteSets.office; }
  function saveDesign() { localStorage.setItem('trendChartDesign', JSON.stringify({ ...design, layout: state.layout, chartTypes })); }

  function card(id, spec) {
    return `<article class="chart-card" data-chart="${id}" style="background:${design.background}">
      <div class="chart-card-header"><button type="button" class="chart-title" data-enlarge title="Enlarge ${escapeHtml(spec.title)}">${escapeHtml(spec.title)}</button><div class="chart-card-actions"><div class="pie-zoom-controls" hidden><button type="button" data-pie-zoom="out" title="Zoom pie out" aria-label="Zoom pie out">−</button><span data-pie-zoom-label>100%</span><button type="button" data-pie-zoom="in" title="Zoom pie in" aria-label="Zoom pie in">+</button></div><button type="button" class="chart-download" data-download-chart title="Download this chart and pivot values as Excel" aria-label="Download ${escapeHtml(spec.title)} as Excel"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 3v12m0 0 5-5m-5 5-5-5"/><path d="M4 19h16"/></svg></button><span class="chart-total">Loading...</span></div></div>
      <div class="chart-filters">
        <label>Range<select data-filter="range"><option value="today">Today</option><option value="yesterday">Yesterday</option><option value="last_week">Last week</option><option value="days:30">30 days</option><option value="days:90" selected>90 days</option><option value="days:180">180 days</option><option value="days:365">1 year</option><option value="custom">In range...</option></select></label>
        <label>Interval<select data-filter="grain"><option value="day">Daily</option><option value="week">Weekly</option><option value="month" selected>Monthly</option></select></label>
        <label>Group by<select data-filter="group_by"><option>Loading...</option></select></label>
        <label>Filter value<select data-filter="value"><option value="">All</option></select></label>
        <label>Chart<select data-chart-type><option value="line"${chartTypes[id] === 'line' ? ' selected' : ''}>Line</option><option value="bar"${chartTypes[id] === 'bar' ? ' selected' : ''}>Stacked bar</option><option value="clustered"${chartTypes[id] === 'clustered' ? ' selected' : ''}>Clustered bar</option><option value="pie"${chartTypes[id] === 'pie' ? ' selected' : ''}>2D pie</option><option value="pie3d"${chartTypes[id] === 'pie3d' ? ' selected' : ''}>3D pie</option><option value="doughnut"${chartTypes[id] === 'doughnut' ? ' selected' : ''}>Doughnut</option><option value="doughnut3d"${chartTypes[id] === 'doughnut3d' ? ' selected' : ''}>3D doughnut</option></select></label>
      </div>
      <div class="custom-range" hidden><span class="custom-range-error" role="status"></span><label>From <input type="date" data-filter="start"></label><label>To <input type="date" data-filter="end"></label><button type="button" data-apply-range>Apply</button></div>
      <div class="chart-canvas-wrap"><div class="chart-state">Loading trend...</div><canvas class="chart-canvas" hidden></canvas><div class="chart-tooltip" hidden></div></div>
      <div class="chart-source"></div>
    </article>`;
  }

  function renderDots() {
    const count = pageCount();
    dots.innerHTML = Array.from({ length: count }, (_, i) =>
      `<button type="button" class="page-dot${i + 1 === state.page ? ' active' : ''}" data-page="${i + 1}" aria-label="Page ${i + 1}" aria-current="${i + 1 === state.page ? 'page' : 'false'}"></button>`
    ).join('');
  }

  function render() {
    const ids = visibleIds();
    const count = pageCount();
    workspace.innerHTML = `<section class="chart-grid layout-${state.layout}">${ids.map(id => card(id, specs[id])).join('')}</section>`;
    document.getElementById('pageLabel').textContent = `${state.tab === 'ops' ? 'Ops' : 'WM'} - Page ${state.page} of ${count}`;
    document.getElementById('previousPage').disabled = state.page === 1;
    document.getElementById('nextPage').disabled = state.page === count;
    renderDots();
    ids.forEach(load);
  }

  async function load(id) {
    const el = workspace.querySelector(`[data-chart="${id}"]`);
    if (!el) return;
    const qs = new URLSearchParams();
    el.querySelectorAll('[data-filter]').forEach(input => {
      if (!input.value) return;
      if (input.dataset.filter === 'range' && input.value.startsWith('days:')) { qs.set('range', 'days'); qs.set('days', input.value.split(':')[1]); }
      else qs.set(input.dataset.filter, input.value);
    });
    chartStates[id] = { id, chart_type: el.querySelector('[data-chart-type]').value, filters: Object.fromEntries(qs.entries()) };
    const message = el.querySelector('.chart-state');
    message.hidden = false;
    message.textContent = 'Loading trend...';
    el.querySelector('.chart-canvas').hidden = true;
    try {
      const response = await fetch(`/api/trend-analytics/chart/${id}?${qs}`);
      const data = await response.json();
      if (!data.success) throw Error(data.message || 'Unable to load');
      syncFilters(el, data.filters);
      el._trendData = data;
      el.querySelector('.chart-total').textContent = `${data.total.toLocaleString()} records`;
      el.querySelector('.chart-source').textContent = `Source: ${data.source}`;
      draw(el, data);
    } catch (error) {
      message.hidden = false;
      message.textContent = error.message;
      el.querySelector('.chart-canvas').hidden = true;
    }
  }

  function syncFilters(el, filters) {
    const group = el.querySelector('[data-filter="group_by"]');
    const value = el.querySelector('[data-filter="value"]');
    const oldGroup = group.value;
    const oldValue = value.value;
    group.innerHTML = (filters.groups || []).map(x => `<option value="${escapeHtml(x)}">${escapeHtml(x.replaceAll('_', ' '))}</option>`).join('');
    group.value = filters.group_by || oldGroup;
    value.innerHTML = '<option value="">All</option>' + (filters.values || []).map(x => `<option value="${escapeHtml(x)}">${escapeHtml(x)}</option>`).join('');
    value.value = filters.value || oldValue;
  }

  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, character => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[character]));
  }

  function dataLabel(value, total) {
    const rounded = String(Math.round(Number(value)));
    const percent = `${Math.round(Number(value) * 100 / Math.max(1, total))}%`;
    if (design.dataLabels === 'percent') return percent;
    if (design.dataLabels === 'both') return `${rounded} (${percent})`;
    return design.dataLabels === 'value' ? rounded : '';
  }

  function themeInk() {
    const dark = document.documentElement.getAttribute('data-theme') === 'dark';
    return { text: dark ? '#f1f5f9' : '#111827', muted: dark ? '#cbd5e1' : '#64748b', grid: dark ? '#64748b' : '#e4e9ef' };
  }

  function contrastInk(color) {
    const hex = color.replace('#', '');
    const red = parseInt(hex.slice(0, 2), 16);
    const green = parseInt(hex.slice(2, 4), 16);
    const blue = parseInt(hex.slice(4, 6), 16);
    return (red * 299 + green * 587 + blue * 114) / 1000 < 150 ? '#ffffff' : '#111827';
  }

  function valueInk(fallback) { return design.valueColorCustom ? design.valueColor : fallback; }
  function valueFont(weight = 700) { return `${weight} ${Number(design.valueSize)}px system-ui`; }
  function paintValue(el, context, text, x, y, align = 'center') {
    const width = context.measureText(text).width;
    const height = Number(design.valueSize) + 4;
    const left = align === 'center' ? x - width / 2 : (align === 'right' ? x - width : x);
    const box = { left: left - 2, right: left + width + 2, top: y - height, bottom: y + 3 };
    if ((el._labelBoxes || []).some(other => !(box.right < other.left || box.left > other.right || box.bottom < other.top || box.top > other.bottom))) return false;
    el._labelBoxes.push(box);
    context.textAlign = align;
    context.fillText(text, x, y);
    return true;
  }

  function distributePieCallouts(callouts, top, bottom, requestedGap) {
    if (!callouts.length) return;
    const gap = callouts.length > 1
      ? Math.min(requestedGap, Math.max(0, (bottom - top) / (callouts.length - 1)))
      : 0;
    callouts.forEach((item, index) => {
      const lowerBound = top + index * gap;
      const upperBound = bottom - (callouts.length - 1 - index) * gap;
      item.labelY = Math.max(lowerBound, Math.min(item.desiredY, upperBound));
      if (index) item.labelY = Math.max(item.labelY, callouts[index - 1].labelY + gap);
    });
    callouts.at(-1).labelY = Math.min(callouts.at(-1).labelY, bottom);
    for (let index = callouts.length - 2; index >= 0; index -= 1) {
      callouts[index].labelY = Math.min(callouts[index].labelY, callouts[index + 1].labelY - gap);
    }
  }

  function legendLayout(chartType) {
    const pie = ['pie', 'pie3d', 'doughnut', 'doughnut3d'].includes(chartType);
    if (design.legendPosition === 'auto') return { position: pie ? 'left' : 'top', orientation: pie ? 'vertical' : 'horizontal' };
    if (pie && design.legendPosition === 'inside' && design.legendOrientation === 'vertical') return { position: 'left', orientation: 'vertical' };
    return { position: design.legendPosition, orientation: design.legendOrientation };
  }

  function legendMetrics(context, series, width, layout) {
    if (!design.legend || layout.position === 'none' || !series.length) return { rows: 0, height: 0, width: 0, items: [] };
    context.font = '600 10px system-ui';
    const available = Math.max(100, width - 72);
    const items = [];
    let x = 0; let row = 0;
    series.forEach((entry, index) => {
      const itemWidth = Math.min(190, Math.max(72, context.measureText(entry.name).width + 31));
      if (layout.orientation === 'vertical') { x = 0; row = index; }
      else if (x && x + itemWidth > available) { x = 0; row += 1; }
      items.push({ index, x, row, width: itemWidth });
      x += itemWidth;
    });
    return { rows: row + 1, height: (row + 1) * 18, width: Math.max(...items.map(item => item.width), 0), items };
  }

  function paintLegend(context, data, metrics, width, height, palette, ink, layout, pad) {
    if (!metrics.rows) return;
    const inside = layout.position === 'inside';
    const left = layout.position === 'left';
    const baseY = left ? Math.max(pad.top, (height - metrics.height) / 2) : (layout.position === 'bottom' ? height - metrics.height - 3 : (inside ? 12 : 7));
    const baseX = left ? 12 : (inside ? 50 : 43);
    metrics.items.forEach(item => {
      const y = baseY + item.row * 18;
      const color = palette[item.index % palette.length];
      context.fillStyle = color; context.fillRect(baseX + item.x, y, 13, 7);
      context.fillStyle = color; context.font = '600 10px system-ui'; context.textAlign = 'left';
      context.fillText(data.series[item.index].name.slice(0, 24), baseX + item.x + 18, y + 7);
    });
  }

  function draw(el, data) {
    const canvas = el.querySelector('canvas');
    const empty = el.querySelector('.chart-state');
    if (!data.labels.length || !data.series.length) {
      empty.hidden = false;
      empty.textContent = 'No data for this filter';
      canvas.hidden = true;
      return;
    }
    empty.hidden = true;
    canvas.hidden = false;
    const box = canvas.parentElement.getBoundingClientRect();
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.max(1, Math.floor(box.width * ratio));
    canvas.height = Math.max(1, Math.floor(box.height * ratio));
    const context = canvas.getContext('2d');
    el._hitRegions = [];
    el._labelBoxes = [];
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    const width = box.width;
    const height = box.height;
    const ink = themeInk();
    const chartType = el.querySelector('[data-chart-type]').value;
    const pieChart = ['pie', 'pie3d', 'doughnut', 'doughnut3d'].includes(chartType);
    const effectiveLegend = legendLayout(chartType);
    const legend = legendMetrics(context, data.series, width, effectiveLegend);
    const reserveTop = effectiveLegend.position === 'top' ? legend.height + 9 : 0;
    const reserveBottom = effectiveLegend.position === 'bottom' ? legend.height + 6 : 0;
    const reserveLeft = effectiveLegend.position === 'left' ? Math.min(width * 0.34, legend.width + 24) : 0;
    const pad = { left: Math.max(43, reserveLeft), right: 28, top: Math.max(30, reserveTop), bottom: 35 + reserveBottom };
    const zoomControls = el.querySelector('.pie-zoom-controls');
    zoomControls.hidden = !pieChart;
    const chartZoom = chartZooms[el.dataset.chart] || 1;
    zoomControls.querySelector('[data-pie-zoom-label]').textContent = `${Math.round(chartZoom * 100)}%`;
    const palette = colors();
    const chartBackground = getComputedStyle(el).backgroundColor || design.background;
    if (pieChart) {
      const totals = data.series.map(series => series.values.reduce((sum, value) => sum + value, 0));
      const grandTotal = Math.max(1, totals.reduce((sum, value) => sum + value, 0));
      const is3d = chartType === 'pie3d' || chartType === 'doughnut3d';
      const isDoughnut = chartType === 'doughnut' || chartType === 'doughnut3d';
      const radius = Math.max(20, Math.min(height * (is3d ? 0.54 : 0.31), width * (is3d ? 0.27 : 0.18)) * Number(design.pieSize) * chartZoom);
      const centerX = (pad.left + width - pad.right) / 2;
      const centerY = (pad.top + height - pad.bottom) / 2;
      const slices = [];
      let start = -Math.PI / 2;
      totals.forEach((value, index) => {
        const end = start + Math.PI * 2 * value / grandTotal;
        slices.push({ start, end, index });
        start = end;
      });
      if (is3d) {
        const depth = Math.max(14, Math.min(28, radius * 0.16));
        const scaleY = 0.58;
        // Paint every vertical surface first, then the top faces. This makes each
        // sector a closed, extruded solid instead of two disconnected ellipses.
        slices.forEach(slice => drawExtrudedSliceWalls(context, {
          slice, centerX, centerY, radius, scaleY, depth, isDoughnut,
          color: palette[slice.index % palette.length],
          hovered: el._hoverKey === `pie:${slice.index}`
        }));
        slices.forEach(slice => drawExtrudedSliceTop(context, {
          slice, centerX, centerY, radius, scaleY, isDoughnut,
          color: palette[slice.index % palette.length], chartBackground,
          hovered: el._hoverKey === `pie:${slice.index}`
        }));
        if (isDoughnut) { context.fillStyle = ink.text; context.font = '600 11px system-ui'; context.textAlign = 'center'; context.fillText(String(Math.round(grandTotal)), centerX, centerY + 4); context.textAlign = 'left'; }
      } else {
        slices.forEach(slice => { const hovered = el._hoverKey === `pie:${slice.index}`; const angle = (slice.start + slice.end) / 2; const offset = hovered ? 9 : 0; const cx = centerX + Math.cos(angle) * offset; const cy = centerY + Math.sin(angle) * offset; context.beginPath(); context.moveTo(cx, cy); context.arc(cx, cy, radius + (hovered ? 3 : 0), slice.start, slice.end); context.closePath(); context.fillStyle = palette[slice.index % palette.length]; context.fill(); if (hovered) { context.strokeStyle='#ffffff'; context.lineWidth=2; context.stroke(); } });
        if (isDoughnut) {
          context.fillStyle = chartBackground; context.beginPath(); context.arc(centerX, centerY, radius * 0.52, 0, Math.PI * 2); context.fill();
          context.fillStyle = ink.text; context.font = '600 11px system-ui'; context.textAlign = 'center'; context.fillText(String(Math.round(grandTotal)), centerX, centerY + 4); context.textAlign = 'left';
        }
      }
      slices.forEach(slice => el._hitRegions.push({ key: `pie:${slice.index}`, type: 'pie', cx: centerX, cy: centerY, radius, innerRadius: isDoughnut ? radius * 0.52 : 0, scaleY: is3d ? 0.58 : 1, start: slice.start, end: slice.end, name: data.series[slice.index].name, label: data.series[slice.index].name, value: totals[slice.index], total: grandTotal, color: palette[slice.index % palette.length] }));
      if (design.dataLabels !== 'none') {
        context.font = valueFont(600);
        const scaleY = is3d ? 0.58 : 1;
        const leftLimit = effectiveLegend.position === 'left' ? reserveLeft + 4 : 4;
        const rightLimit = width - 4;
        const pieLeft = centerX - radius;
        const pieRight = centerX + radius;
        const callouts = slices.map(slice => {
          const angle = (slice.start + slice.end) / 2;
          const text = `${data.series[slice.index].name.slice(0, 18)} ${dataLabel(totals[slice.index], grandTotal)}`;
          const textWidth = context.measureText(text).width;
          const leftRoom = pieLeft - leftLimit;
          const rightRoom = rightLimit - pieRight;
          const naturalRight = Math.cos(angle) >= 0;
          const nearVertical = Math.abs(Math.cos(angle)) < 0.48;
          let right = naturalRight;
          if (nearVertical) right = rightRoom - textWidth >= leftRoom - textWidth;
          else if (right && rightRoom < textWidth + 22 && leftRoom > rightRoom) right = false;
          else if (!right && leftRoom < textWidth + 22 && rightRoom > leftRoom) right = true;
          return { slice, angle, right, text, textWidth, desiredY: centerY + Math.sin(angle) * radius * 1.16 * scaleY };
        });
        const gap = Number(design.valueSize) + 7;
        [true, false].forEach(right => {
          const side = callouts.filter(item => item.right === right).sort((a,b) => a.desiredY - b.desiredY);
          distributePieCallouts(side, pad.top + 6, height - pad.bottom - 6, gap);
          const widest = Math.max(...side.map(item => item.textWidth), 0);
          const sharedTextX = right
            ? Math.min(pieRight + 18, rightLimit - widest)
            : Math.max(pieLeft - 18, leftLimit + widest);
          side.forEach(item => { item.textX = sharedTextX; });
        });
        callouts.forEach(({ slice, angle, right, text, textX, labelY }) => {
          const x1 = centerX + Math.cos(angle) * radius * 0.82;
          const y1 = centerY + Math.sin(angle) * radius * 0.82 * scaleY;
          const radialX = centerX + Math.cos(angle) * radius * 1.14;
          const radialY = centerY + Math.sin(angle) * radius * 1.14 * scaleY;
          const edgeX = textX + (right ? -3 : 3);
          context.strokeStyle = palette[slice.index % palette.length]; context.beginPath(); context.moveTo(x1, y1); context.lineTo(radialX, radialY); context.lineTo(edgeX, radialY); context.lineTo(edgeX, labelY); context.stroke();
          context.fillStyle = valueInk(palette[slice.index % palette.length]);
          context.textAlign = right ? 'left' : 'right';
          context.fillText(text, textX, labelY + 3);
        });
        context.textAlign = 'left';
      }
      paintLegend(context, data, legend, width, height, palette, ink, effectiveLegend, pad);
      return;
    }
    const stackedTotals = data.labels.map((_, index) => data.series.reduce((sum, series) => sum + Number(series.values[index] || 0), 0));
    const max = Math.max(1, ...(chartType === 'bar' ? stackedTotals : data.series.flatMap(series => series.values)));
    context.font = '10px system-ui';
    context.strokeStyle = design.gridlines ? ink.grid : 'transparent';
    context.fillStyle = ink.muted;
    for (let i = 0; i < 5; i += 1) {
      const y = pad.top + (height - pad.top - pad.bottom) * i / 4;
      context.beginPath(); context.moveTo(pad.left, y); context.lineTo(width - pad.right, y); context.stroke();
      context.fillText(String(Math.round(max * (1 - i / 4))), 3, y + 3);
    }
    if (chartType === 'bar') {
      const plotWidth = width - pad.left - pad.right;
      const groupWidth = plotWidth / Math.max(1, data.labels.length);
      const barWidth = Math.max(3, Math.min(120, groupWidth * Math.min(0.96, (1 - Number(design.barGap)) * Number(design.barSize))));
      data.labels.forEach((_, labelIndex) => {
        const x = pad.left + plotWidth * (labelIndex + 0.5) / data.labels.length - barWidth / 2;
        let bottom = height - pad.bottom;
        data.series.forEach((series, seriesIndex) => { const value = Number(series.values[labelIndex] || 0); const barHeight = (height - pad.top - pad.bottom) * value / max; const key = `bar:${seriesIndex}:${labelIndex}`; const hovered = el._hoverKey === key; const rx = x - (hovered ? 3 : 0); const ry = bottom - barHeight - (hovered ? 2 : 0); const rw = barWidth + (hovered ? 6 : 0); const rh = barHeight + (hovered ? 2 : 0); context.fillStyle = palette[seriesIndex % palette.length]; context.fillRect(rx, ry, rw, rh); if (value) el._hitRegions.push({ key, type:'rect', x:rx, y:ry, width:rw, height:Math.max(rh,4), name:series.name, label:data.labels[labelIndex], value, total:stackedTotals[labelIndex], color:palette[seriesIndex % palette.length] }); bottom -= barHeight; });
        if (design.dataLabels !== 'none') { let cursor = height - pad.bottom; let lastOutsideY = height; data.series.forEach((series, seriesIndex) => { const value = Number(series.values[labelIndex] || 0); if (!value) return; const segmentHeight = (height - pad.top - pad.bottom) * value / max; const centerY = cursor - segmentHeight / 2 + 3; const text=dataLabel(value, stackedTotals[labelIndex]); context.font = valueFont(); if (segmentHeight >= Number(design.valueSize) + 3) { context.fillStyle = valueInk(contrastInk(palette[seriesIndex % palette.length])); paintValue(el, context, text, x + barWidth / 2, centerY); } else { const labelY = Math.min(centerY, lastOutsideY - Number(design.valueSize) - 2); context.fillStyle = valueInk(ink.text); if(paintValue(el, context, text, x + barWidth + 5, labelY, 'left')) lastOutsideY = labelY; } cursor -= segmentHeight; }); context.textAlign = 'left'; }
      });
    } else if (chartType === 'clustered') {
      const plotWidth = width - pad.left - pad.right;
      const groupWidth = plotWidth / Math.max(1, data.labels.length);
      const seriesCount = Math.max(1, data.series.length);
      const barWidth = Math.max(2, Math.min(80, groupWidth * Math.min(0.96, (1 - Number(design.barGap)) * Number(design.barSize)) / seriesCount));
      data.labels.forEach((_, labelIndex) => {
        const clusterWidth = barWidth * data.series.length;
        const clusterLeft = pad.left + groupWidth * (labelIndex + 0.5) - clusterWidth / 2;
        data.series.forEach((series, seriesIndex) => { const value = Number(series.values[labelIndex] || 0); const barHeight = (height - pad.top - pad.bottom) * value / max; const x = clusterLeft + seriesIndex * barWidth; const key = `bar:${seriesIndex}:${labelIndex}`; const hovered = el._hoverKey === key; const rx=x-(hovered?2:0); const ry=height-pad.bottom-barHeight-(hovered?3:0); const rw=Math.max(1,barWidth-1)+(hovered?4:0); const rh=barHeight+(hovered?3:0); context.fillStyle = palette[seriesIndex % palette.length]; context.fillRect(rx, ry, rw, rh); if(value) el._hitRegions.push({ key,type:'rect',x:rx,y:ry,width:rw,height:Math.max(rh,5),name:series.name,label:data.labels[labelIndex],value,total:stackedTotals[labelIndex],color:palette[seriesIndex % palette.length] }); if (design.dataLabels !== 'none' && value) { context.fillStyle=valueInk(ink.text); context.font=valueFont(600); paintValue(el, context, dataLabel(value, stackedTotals[labelIndex]), x + barWidth / 2, height - pad.bottom - barHeight - 3); context.textAlign='left'; } });
      });
    } else {
      data.series.forEach((series, seriesIndex) => {
        context.strokeStyle = palette[seriesIndex % palette.length]; context.lineWidth = Number(design.lineWidth); context.beginPath();
        series.values.forEach((value, index) => { const x = pad.left + (width - pad.left - pad.right) * (data.labels.length === 1 ? 0.5 : index / (data.labels.length - 1)); const y = height - pad.bottom - (height - pad.top - pad.bottom) * value / max; index ? context.lineTo(x, y) : context.moveTo(x, y); });
        context.stroke();
        series.values.forEach((value, index) => { if (!Number(value)) return; const x = pad.left + (width - pad.left - pad.right) * (data.labels.length === 1 ? 0.5 : index / (data.labels.length - 1)); const y = height - pad.bottom - (height - pad.top - pad.bottom) * value / max; const key=`line:${seriesIndex}:${index}`; const hovered=el._hoverKey===key; context.beginPath(); context.arc(x,y,hovered?6:3,0,Math.PI*2); context.fillStyle=palette[seriesIndex%palette.length]; context.fill(); if(hovered){context.strokeStyle='#fff';context.lineWidth=2;context.stroke();} el._hitRegions.push({key,type:'point',x,y,radius:9,name:series.name,label:data.labels[index],value:Number(value),total:stackedTotals[index],color:palette[seriesIndex%palette.length]}); });
        if (design.dataLabels !== 'none') series.values.forEach((value, index) => { if (!Number(value)) return; const x = pad.left + (width - pad.left - pad.right) * (data.labels.length === 1 ? 0.5 : index / (data.labels.length - 1)); const y = height - pad.bottom - (height - pad.top - pad.bottom) * value / max; context.fillStyle = valueInk(ink.text); context.font=valueFont(600); paintValue(el, context, String(Math.round(Number(value))), x, y - 5); });
      });
    }
    const labelCount = Math.min(data.labels.length, width < 520 ? 4 : 6);
    const labelIndexes = new Set(Array.from({ length: labelCount }, (_, slot) => Math.round(slot * (data.labels.length - 1) / Math.max(1, labelCount - 1))));
    data.labels.forEach((label, index) => {
      if (!labelIndexes.has(index)) return;
      const categorical = chartType === 'bar' || chartType === 'clustered';
      const x = categorical ? pad.left + (width - pad.left - pad.right) * (index + 0.5) / data.labels.length : pad.left + (width - pad.left - pad.right) * (data.labels.length === 1 ? 0.5 : index / (data.labels.length - 1));
      context.save(); context.textAlign = index === 0 ? 'left' : (index === data.labels.length - 1 ? 'right' : 'center'); context.fillText(label, x, height - 8); context.restore();
    });
    paintLegend(context, data, legend, width, height, palette, ink, effectiveLegend, pad);
  }

  function sliceGeometry(options) {
    const { slice, centerX, centerY, radius, scaleY, hovered, isDoughnut } = options;
    const middle = (slice.start + slice.end) / 2;
    const offset = hovered ? 9 : 0;
    return {
      cx: centerX + Math.cos(middle) * offset,
      cy: centerY + Math.sin(middle) * offset,
      outer: radius + (hovered ? 3 : 0),
      inner: isDoughnut ? radius * 0.52 : 0,
      scaleY
    };
  }

  function projectedPoint(geometry, radius, angle, depth = 0) {
    return {
      x: geometry.cx + Math.cos(angle) * radius,
      y: geometry.cy + Math.sin(angle) * radius * geometry.scaleY + depth
    };
  }

  function fillQuad(context, a, b, c, d, color) {
    context.beginPath(); context.moveTo(a.x, a.y); context.lineTo(b.x, b.y);
    context.lineTo(c.x, c.y); context.lineTo(d.x, d.y); context.closePath();
    context.fillStyle = color; context.lineJoin = 'round'; context.fill();
  }

  function drawCurvedWall(context, geometry, radius, start, end, depth, color, inner) {
    // Build each visible portion as one high-resolution path. A single fill
    // eliminates the hairline seams and faceting caused by separate wall quads.
    const segments = Math.max(24, Math.ceil((end - start) / (Math.PI / 120)));
    const runs = [];
    let run = [];
    for (let index = 0; index <= segments; index += 1) {
      const angle = start + (end - start) * index / segments;
      const visible = inner ? Math.sin(angle) <= 0.001 : Math.sin(angle) >= -0.001;
      if (visible) run.push(angle);
      if ((!visible || index === segments) && run.length) {
        if (run.length > 1) runs.push(run);
        run = [];
      }
    }
    const gradient = context.createLinearGradient(geometry.cx - radius, 0, geometry.cx + radius, 0);
    gradient.addColorStop(0, shadeColor(color, inner ? -54 : -43));
    gradient.addColorStop(0.45, shadeColor(color, inner ? -35 : -23));
    gradient.addColorStop(1, shadeColor(color, inner ? -57 : -46));
    runs.forEach(angles => {
      const top = angles.map(angle => projectedPoint(geometry, radius, angle));
      const bottom = angles.map(angle => projectedPoint(geometry, radius, angle, depth)).reverse();
      context.beginPath(); context.moveTo(top[0].x, top[0].y);
      top.slice(1).forEach(point => context.lineTo(point.x, point.y));
      bottom.forEach(point => context.lineTo(point.x, point.y));
      context.closePath(); context.fillStyle = gradient; context.lineJoin = 'round'; context.fill();
    });
  }

  function drawExtrudedSliceWalls(context, options) {
    const geometry = sliceGeometry(options);
    const { slice, depth, color, isDoughnut } = options;
    drawCurvedWall(context, geometry, geometry.outer, slice.start, slice.end, depth, color, false);
    if (isDoughnut) drawCurvedWall(context, geometry, geometry.inner, slice.start, slice.end, depth, color, true);

    // Close both cut edges of the sector. Adjacent sectors cover shared faces,
    // while exploded/hovered sectors reveal a properly filled end cap.
    [slice.start, slice.end].forEach(angle => {
      const innerRadius = isDoughnut ? geometry.inner : 0;
      const topInner = projectedPoint(geometry, innerRadius, angle);
      const topOuter = projectedPoint(geometry, geometry.outer, angle);
      const bottomOuter = projectedPoint(geometry, geometry.outer, angle, depth);
      const bottomInner = projectedPoint(geometry, innerRadius, angle, depth);
      fillQuad(context, topInner, topOuter, bottomOuter, bottomInner, shadeColor(color, -27));
    });
  }

  function drawExtrudedSliceTop(context, options) {
    const geometry = sliceGeometry(options);
    const { slice, color, chartBackground, hovered, isDoughnut } = options;
    context.save(); context.translate(geometry.cx, geometry.cy); context.scale(1, geometry.scaleY);
    context.beginPath();
    if (isDoughnut) {
      context.arc(0, 0, geometry.outer, slice.start, slice.end);
      context.arc(0, 0, geometry.inner, slice.end, slice.start, true);
    } else {
      context.moveTo(0, 0); context.arc(0, 0, geometry.outer, slice.start, slice.end); context.closePath();
    }
    context.fillStyle = color; context.fill();
    context.strokeStyle = hovered ? '#ffffff' : chartBackground;
    context.lineWidth = hovered ? 2.5 : 1; context.lineJoin = 'round';
    context.lineCap = 'round'; context.stroke(); context.restore();
  }

  function shadeColor(hex, amount) {
    const number = parseInt(hex.slice(1), 16);
    const red = Math.max(0, Math.min(255, (number >> 16) + amount));
    const green = Math.max(0, Math.min(255, ((number >> 8) & 255) + amount));
    const blue = Math.max(0, Math.min(255, (number & 255) + amount));
    return `rgb(${red},${green},${blue})`;
  }

  function regionAt(card, x, y) {
    return (card._hitRegions || []).find(region => {
      if (region.type === 'rect') return x >= region.x - 3 && x <= region.x + region.width + 3 && y >= region.y - 3 && y <= region.y + region.height + 3;
      if (region.type === 'point') return Math.hypot(x - region.x, y - region.y) <= region.radius;
      if (region.type === 'pie') {
        const dx = x - region.cx;
        const dy = (y - region.cy) / region.scaleY;
        const distance = Math.hypot(dx, dy);
        if (distance > region.radius + 10 || distance < (region.innerRadius || 0)) return false;
        let angle = Math.atan2(dy, dx);
        while (angle < region.start) angle += Math.PI * 2;
        return angle <= region.end;
      }
      return false;
    });
  }

  function clearHover(card) {
    if (!card || !card._hoverKey) return;
    card._hoverKey = '';
    card.querySelector('.chart-tooltip').hidden = true;
    if (card._trendData) draw(card, card._trendData);
  }

  workspace.addEventListener('pointermove', event => {
    const canvas = event.target.closest('.chart-canvas');
    const card = event.target.closest('.chart-card');
    workspace.querySelectorAll('.chart-card').forEach(other => { if (other !== card) clearHover(other); });
    if (!canvas || !card || !card._trendData) { clearHover(card); return; }
    const bounds = canvas.getBoundingClientRect();
    const x = event.clientX - bounds.left;
    const y = event.clientY - bounds.top;
    const region = regionAt(card, x, y);
    const key = region?.key || '';
    if (card._hoverKey !== key) {
      card._hoverKey = key;
      draw(card, card._trendData);
    }
    const tooltip = card.querySelector('.chart-tooltip');
    if (!region) { tooltip.hidden = true; canvas.style.cursor = 'default'; return; }
    const percent = Math.round(region.value * 10000 / Math.max(1, region.total)) / 100;
    tooltip.innerHTML = `<div class="chart-tooltip-title"><i style="background:${region.color}"></i>${escapeHtml(region.name)}</div><div>${escapeHtml(region.label)}</div><b>${Math.round(region.value).toLocaleString()} <span>(${percent}%)</span></b>`;
    tooltip.style.left = `${Math.min(x + 16, Math.max(8, bounds.width - 190))}px`;
    tooltip.style.top = `${Math.max(8, y - 28)}px`;
    tooltip.hidden = false;
    canvas.style.cursor = 'pointer';
  });
  workspace.addEventListener('pointerleave', () => workspace.querySelectorAll('.chart-card').forEach(clearHover));

  workspace.addEventListener('change', event => {
    const cardElement = event.target.closest('.chart-card');
    if (event.target.hasAttribute('data-chart-type')) { chartTypes[cardElement.dataset.chart] = event.target.value; saveDesign(); load(cardElement.dataset.chart); return; }
    if (!event.target.dataset.filter) return;
    if (event.target.dataset.filter === 'range') {
      const custom = event.target.value === 'custom';
      cardElement.querySelector('.custom-range').hidden = !custom;
      const grain = cardElement.querySelector('[data-filter="grain"]');
      grain.value = ['today', 'yesterday', 'last_week'].includes(event.target.value) ? 'day' : (event.target.value === 'days:30' ? 'week' : 'month');
      if (custom) {
        const today = new Date().toISOString().slice(0, 10);
        const start = cardElement.querySelector('[data-filter="start"]');
        const end = cardElement.querySelector('[data-filter="end"]');
        start.max = today; end.max = today;
        if (!end.value) end.value = today;
        if (!start.value) { const prior = new Date(); prior.setDate(prior.getDate() - 29); start.value = prior.toISOString().slice(0, 10); }
        return;
      }
    }
    if (event.target.dataset.filter === 'start' || event.target.dataset.filter === 'end') return;
    if (event.target.dataset.filter === 'group_by') cardElement.querySelector('[data-filter="value"]').value = '';
    load(cardElement.dataset.chart);
  });
  workspace.addEventListener('click', event => {
    const cardElement = event.target.closest('.chart-card');
    if (!cardElement) return;
    const zoomButton = event.target.closest('[data-pie-zoom]');
    if (zoomButton) {
      const id = cardElement.dataset.chart;
      const current = chartZooms[id] || 1;
      chartZooms[id] = Math.max(0.55, Math.min(1.65, current + (zoomButton.dataset.pieZoom === 'in' ? 0.1 : -0.1)));
      if (cardElement._trendData) draw(cardElement, cardElement._trendData);
      return;
    }
    if (event.target.closest('[data-download-chart]')) {
      const id = cardElement.dataset.chart;
      const stateForChart = chartStates[id] || { filters: {} };
      const params = new URLSearchParams(stateForChart.filters);
      params.set('chart_type', cardElement.querySelector('[data-chart-type]').value);
      const link = document.createElement('a');
      link.href = `/api/trend-analytics/download/${id}?${params}`;
      link.download = '';
      document.body.appendChild(link); link.click(); link.remove();
      return;
    }
    if (event.target.closest('[data-apply-range]')) {
      const range = cardElement.querySelector('[data-filter="range"]');
      const startInput = cardElement.querySelector('[data-filter="start"]');
      const endInput = cardElement.querySelector('[data-filter="end"]');
      const error = cardElement.querySelector('.custom-range-error');
      const start = startInput.value;
      const end = endInput.value;
      range.value = 'custom';
      if (!start || !end) { error.textContent = 'Select both dates'; return; }
      if (start > end) { error.textContent = 'From must be before To'; return; }
      error.textContent = '';
      const span = Math.abs(new Date(end) - new Date(start)) / 86400000 + 1;
      cardElement.querySelector('[data-filter="grain"]').value = span <= 7 ? 'day' : (span <= 30 ? 'week' : 'month');
      load(cardElement.dataset.chart);
      return;
    }
    if (event.target.closest('[data-enlarge]')) {
      cardElement.classList.toggle('chart-card-expanded');
      document.body.classList.toggle('trend-chart-expanded', cardElement.classList.contains('chart-card-expanded'));
      resizeExpandedForShell(); setTimeout(() => load(cardElement.dataset.chart), 30);
    }
  });
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    const expanded = workspace.querySelector('.chart-card-expanded');
    if (expanded) { expanded.classList.remove('chart-card-expanded'); document.body.classList.remove('trend-chart-expanded'); load(expanded.dataset.chart); }
  });
  document.querySelectorAll('.trend-toolbar-tab').forEach(button => {
    button.onclick = () => {
      state.tab = button.dataset.tab;
      state.page = 1;
      document.querySelectorAll('.trend-toolbar-tab').forEach(tab => {
        const active = tab === button;
        tab.classList.toggle('active', active);
        tab.setAttribute('aria-selected', String(active));
      });
      render();
    };
  });
  dots.addEventListener('click', event => { if (event.target.dataset.page) { state.page = Number(event.target.dataset.page); render(); } });
  document.getElementById('previousPage').onclick = () => { if (state.page > 1) { state.page -= 1; render(); } };
  document.getElementById('nextPage').onclick = () => { if (state.page < pageCount()) { state.page += 1; render(); } };
  document.getElementById('refreshAll').onclick = () => visibleIds().forEach(load);
  function responseFilename(response, fallback) {
    const disposition = response.headers.get('Content-Disposition') || '';
    const utf8 = disposition.match(/filename\*=UTF-8''([^;]+)/i);
    if (utf8) return decodeURIComponent(utf8[1].replace(/["']/g, ''));
    const plain = disposition.match(/filename="?([^";]+)"?/i);
    return plain ? plain[1] : fallback;
  }
  document.getElementById('downloadAll').onclick = async event => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      const charts = [...trackerOrder.ops, ...trackerOrder.wm].filter(id => specs[id]).map(id => chartStates[id] || { id, chart_type: chartTypes[id], filters: { range: 'days', days: '90', grain: 'month' } });
      const response = await fetch('/api/trend-analytics/download-all', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ charts }) });
      if (!response.ok) throw new Error('Unable to create Excel workbook');
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a'); link.href = url; link.download = responseFilename(response, 'Trend_Analytics_All.xlsx'); document.body.appendChild(link); link.click(); link.remove(); URL.revokeObjectURL(url);
    } catch (error) { window.alert(error.message); }
    finally { button.disabled = false; }
  };
  function syncDesignControls() {
    document.querySelectorAll('.layout-choice').forEach(button => button.classList.toggle('active', button.dataset.layout === state.layout));
    document.getElementById('designLegendPosition').value = design.legendPosition;
    document.getElementById('designLegendOrientation').value = design.legendOrientation;
    document.getElementById('designGridlines').checked = design.gridlines;
    document.getElementById('designDataLabels').value = design.dataLabels;
    document.getElementById('designValueColor').value = design.valueColor;
    document.getElementById('designValueSize').value = String(design.valueSize);
    document.getElementById('designPalette').value = design.palette;
    document.getElementById('designLineWidth').value = String(design.lineWidth);
    document.getElementById('designBarSize').value = String(design.barSize);
    document.getElementById('designBarGap').value = String(design.barGap);
    document.getElementById('designPieSize').value = String(design.pieSize);
    document.getElementById('designBackground').value = design.background;
  }
  document.getElementById('layoutPicker').addEventListener('click', event => {
    const button = event.target.closest('.layout-choice');
    if (!button) return;
    state.layout = button.dataset.layout;
    state.page = 1;
    saveDesign(); syncDesignControls(); render();
  });
  function redrawCurrentView({ syncChartTypes = false } = {}) {
    workspace.querySelectorAll('.chart-card').forEach(card => {
      card.style.background = design.background;
      if (syncChartTypes) card.querySelector('[data-chart-type]').value = chartTypes[card.dataset.chart];
      if (card._trendData) draw(card, card._trendData);
    });
  }
  function applyDesignChange(update) { update(); saveDesign(); redrawCurrentView(); }
  document.getElementById('designLegendPosition').onchange = event => applyDesignChange(() => { design.legendPosition = event.target.value; design.legend = event.target.value !== 'none'; });
  document.getElementById('designLegendOrientation').onchange = event => applyDesignChange(() => { design.legendOrientation = event.target.value; });
  document.getElementById('designGridlines').onchange = event => applyDesignChange(() => { design.gridlines = event.target.checked; });
  document.getElementById('designDataLabels').onchange = event => applyDesignChange(() => { design.dataLabels = event.target.value; });
  document.getElementById('designValueColor').onchange = event => applyDesignChange(() => { design.valueColor = event.target.value; design.valueColorCustom = true; });
  document.getElementById('designValueSize').onchange = event => applyDesignChange(() => { design.valueSize = Number(event.target.value); });
  document.getElementById('designPalette').onchange = event => applyDesignChange(() => { design.palette = event.target.value; });
  document.getElementById('designLineWidth').onchange = event => applyDesignChange(() => { design.lineWidth = Number(event.target.value); });
  document.getElementById('designBarSize').onchange = event => applyDesignChange(() => { design.barSize = Number(event.target.value); });
  document.getElementById('designBarGap').onchange = event => applyDesignChange(() => { design.barGap = Number(event.target.value); });
  document.getElementById('designPieSize').onchange = event => applyDesignChange(() => { design.pieSize = Number(event.target.value); });
  document.getElementById('designBackground').onchange = event => applyDesignChange(() => { design.background = event.target.value; });
  document.getElementById('resetChartDesign').onclick = () => { Object.assign(design, { legend: true, legendPosition: 'auto', legendOrientation: 'horizontal', gridlines: true, dataLabels: 'value', valueColor: '#111827', valueColorCustom: false, valueSize: 10, barSize: 1, barGap: 0.28, pieSize: 0.85, palette: 'office', lineWidth: 2, background: '#ffffff' }); Object.assign(chartTypes, defaultTypes); saveDesign(); syncDesignControls(); redrawCurrentView({ syncChartTypes: true }); };
  function resizeExpandedForShell() {
    const expanded = workspace.querySelector('.chart-card-expanded');
    if (!expanded) return;
    const main = document.getElementById('mainArea');
    const panel = document.getElementById('flyPanel');
    if (main) {
      let left = main.getBoundingClientRect().left;
      if (panel?.classList.contains('open')) left = Math.max(left, panel.getBoundingClientRect().right);
      document.documentElement.style.setProperty('--trend-expanded-left', `${Math.round(left)}px`);
    }
    clearTimeout(resizeTimer); resizeTimer = setTimeout(() => { if (expanded._trendData) draw(expanded, expanded._trendData); }, 240);
  }
  const mainArea = document.getElementById('mainArea');
  if (mainArea && window.ResizeObserver) new ResizeObserver(resizeExpandedForShell).observe(mainArea);
  const flyPanel = document.getElementById('flyPanel');
  if (flyPanel) new MutationObserver(resizeExpandedForShell).observe(flyPanel, { attributes: true, attributeFilter: ['class', 'style'] });
  new MutationObserver(() => document.querySelectorAll('.chart-card').forEach(card => { if (card._trendData) draw(card, card._trendData); })).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  let resizeTimer;
  window.addEventListener('resize', () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => document.querySelectorAll('.chart-card').forEach(card => { if (card._trendData) draw(card, card._trendData); }), 120); });
  syncDesignControls();
  render();
})();
