(() => {
  const path = location.pathname.toLowerCase();
  const tracker = path.startsWith('/operations-center') ? 'operations'
    : path.startsWith('/windchill-monitoring') ? 'windchill'
    : path.startsWith('/command-center') ? 'command_center' : null;
  if (!tracker) return;
  const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const dismissedKey = `ops-tracker-alerts-dismissed:${tracker}`;
  const fingerprint = alerts => alerts
    .map(alert => `${alert.rule || ''}:${alert.created_at || ''}:${alert.actual ?? ''}:${alert.threshold ?? ''}`)
    .sort()
    .join('|');
  async function loadTrackerAlerts() {
    try {
      const response = await fetch(`/api/notification-controls/active-alerts?tracker=${tracker}`, {cache:'no-store'});
      const data = await response.json();
      if (!response.ok || !data.ok || !data.alerts.length) return;
      const currentFingerprint = fingerprint(data.alerts);
      if (localStorage.getItem(dismissedKey) === currentFingerprint) return;
      const host = document.querySelector('main') || document.querySelector('.main-content') || document.body;
      const section = document.createElement('section');
      section.className = 'tracker-next-actions';
      section.style.cssText = 'position:relative;margin:10px 14px;padding:12px 46px 12px 14px;border:1px solid #f2c94c;border-left:6px solid #d97706;border-radius:7px;background:#fff8df;color:#3f2d08;font:12px Segoe UI,Arial,sans-serif;';
      const rows = data.alerts.map(alert => {
        const detail = (alert.details || []).slice(0, 5).map(row => escape(row.number || row.id || row.object || row.dcn || row.part || row.subject || row.name || row.job || '')).filter(Boolean).join(', ');
        return `<li style="margin:6px 0"><strong>👉 ${escape(alert.title)}</strong>${detail ? `<div style="margin:3px 0 0 20px;color:#6b4c0a">${detail}</div>` : ''}</li>`;
      }).join('');
      section.innerHTML = `<button type="button" class="tracker-next-actions-close" aria-label="Dismiss current alerts" title="Hide until these alerts change" style="position:absolute;top:7px;right:9px;display:grid;place-items:center;width:28px;height:28px;margin:0;padding:0;border:1px solid #d5a72a;border-radius:50%;background:#fff;color:#5d4306;font-family:Arial,sans-serif;font-size:18px;font-weight:400;line-height:1;cursor:pointer">&times;</button><details open><summary style="cursor:pointer;font-size:14px;font-weight:800">Next actions from active alerts (${data.alerts.length})</summary><ul style="margin:8px 0 0;padding-left:20px">${rows}</ul></details>`;
      section.querySelector('.tracker-next-actions-close').addEventListener('click', () => {
        localStorage.setItem(dismissedKey, currentFingerprint);
        section.remove();
      });
      host.insertBefore(section, host.firstChild);
    } catch (_) { /* Tracker data remains usable if the optional feed is unavailable. */ }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', loadTrackerAlerts);
  else loadTrackerAlerts();
})();
