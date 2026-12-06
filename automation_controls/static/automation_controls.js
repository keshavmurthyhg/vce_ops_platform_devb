(() => {
  const body = document.getElementById('automation-modules');
  const message = document.getElementById('automation-message');
  const note = (text, error = false) => {
    message.textContent = text;
    message.classList.toggle('error', error);
  };
  async function api(url, options = {}) {
    const response = await fetch(url, {headers: {'Content-Type': 'application/json'}, ...options});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw Error(data.error || `Request failed (${response.status})`);
    return data;
  }
  const formatTime = value => value ? new Date(value).toLocaleString() : 'never';
  const paused = value => value && new Date(value).getTime() > Date.now();
  function badge(module, tracker) {
    if (!module.master_enabled) return '<span class="ac-badge off">module off</span>';
    if (paused(tracker.paused_until)) return `<span class="ac-badge paused">paused until ${new Date(tracker.paused_until).toLocaleTimeString('en-GB', {hour: '2-digit', minute: '2-digit'})}</span>`;
    return tracker.enabled ? '<span class="ac-badge on">on</span>' : '<span class="ac-badge off">off</span>';
  }
  async function load() {
    body.innerHTML = '<div class="ac-empty">Loading…</div>';
    try {
      const data = await api('/api/admin/automations');
      const modules = data.modules || [];
      if (!modules.length) {
        body.innerHTML = '<div class="ac-empty">No automation modules registered.</div>';
        return;
      }
      body.innerHTML = modules.map(module => `<article class="ac-module"><div class="ac-master"><label><input class="ac-master-toggle" type="checkbox" data-module="${module.key}" ${module.master_enabled ? 'checked' : ''}>${module.title} — all scheduled trackers</label><span class="ac-last-run">Last scheduled run: ${formatTime(module.last_run)}</span></div><table class="ac-table"><thead><tr><th>Tracker</th><th>Status</th><th>Interval</th><th>Scheduled</th></tr></thead><tbody>${module.trackers.map(tracker => `<tr data-module="${module.key}" data-tracker="${tracker.key}"><td>${tracker.label}${tracker.categories.length ? `<div>${tracker.categories.map(category => `<label><input class="ac-category-toggle" type="checkbox" data-category="${category.key}" ${category.enabled ? 'checked' : ''}> ${category.label}</label>`).join(' ')}</div>` : ''}</td><td>${badge(module, tracker)}</td><td>every ${tracker.interval_minutes} min</td><td><label class="ac-toggle"><input class="ac-tracker-toggle" type="checkbox" data-module="${module.key}" data-tracker="${tracker.key}" ${tracker.enabled ? 'checked' : ''}>${tracker.enabled ? 'On' : 'Off'}</label></td></tr>`).join('')}</tbody></table></article>`).join('');
      body.querySelectorAll('.ac-master-toggle').forEach(input => input.onchange = () => save(`/api/admin/automations/${input.dataset.module}/master`, input.checked));
      body.querySelectorAll('.ac-tracker-toggle').forEach(input => input.onchange = () => save(`/api/admin/automations/${input.dataset.module}/tracker/${input.dataset.tracker}`, input.checked));
      body.querySelectorAll('.ac-category-toggle').forEach(input => input.onchange = async () => {
        const row = input.closest('tr');
        const categories = {};
        row.querySelectorAll('.ac-category-toggle').forEach(category => categories[category.dataset.category] = category.checked);
        await api(`/api/admin/automations/${row.dataset.module}/tracker/${row.dataset.tracker}`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({categories})});
        load();
      });
      note('');
    } catch (error) {
      body.innerHTML = '<div class="ac-empty">Unable to load automation controls.</div>';
      note(error.message, true);
    }
  }
  async function save(url, enabled) {
    body.querySelectorAll('input').forEach(input => input.disabled = true);
    note('Saving…');
    try {
      await api(url, {method: 'POST', body: JSON.stringify({enabled})});
      await load();
      note('Saved.');
    } catch (error) {
      await load();
      note(error.message, true);
    }
  }
  document.getElementById('automation-refresh').onclick = load;
  load();
})();
