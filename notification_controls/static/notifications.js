(() => {
  const grid = document.getElementById('notification-grid');
  const msg = document.getElementById('notification-msg');
  const save = document.getElementById('notifications-save');
  const input = document.getElementById('notification-email');
  const cards = document.getElementById('alert-cards');
  const alertSave = document.getElementById('alerts-save');
  const alertTitle = document.getElementById('alert-settings-title');
  const masterEnabled = document.getElementById('alerts-master-enabled');
  const masterState = document.getElementById('alerts-master-state');
  const alertRunMinute = document.getElementById('alerts-run-minute');
  const memberModal = document.getElementById('member-alert-modal');
  const memberModalTitle = document.getElementById('member-alert-modal-title');
  const memberAlertOptions = document.getElementById('member-alert-options');
  const recoveryEnabled = document.getElementById('alert-recovery-enabled');
  const recoveryMinute = document.getElementById('alert-recovery-minute');
  const recoveryWindow = document.getElementById('alert-recovery-window');
  const tabs = [...document.querySelectorAll('.nc-tab')];
  const alertPanel = document.querySelector('[data-panel="alerts"]');
  const recipientPanel = document.querySelector('[data-panel="recipients"]');
  const deliveryPanel = document.querySelector('[data-panel="delivery"]');
  const healthPanel = document.querySelector('[data-panel="health"]');
  const deliveryBody = document.getElementById('delivery-body');
  const deliveryKpis = document.getElementById('delivery-kpis');
  const tabMeta = {
    command: {title: 'Command Center alerts', keys: ['command_summary', 'command_daily_digest']},
    windchill: {title: 'Windchill Monitoring alerts', keys: []},
    operations: {title: 'Operations alerts', keys: []}
  };
  const criticalRuleTabs = {
    command: ['case_status_changes', 'incident_sla_breach', 'critical_incidents', 'aging_support_emails'],
    windchill: ['ready_jobs', 'executing_jobs', 'worker_failures', 'cadadmin_checkouts', 'esi_transactions', 'onr_gap'],
    operations: ['prod_integration_failures']
  };
  const criticalLabels = {
    case_status_changes:'PTC / Azure status changes', incident_sla_breach:'Incident SLA breach percentage',
    critical_incidents:'Priority 1 / 2 incidents', aging_support_emails:'Aging support emails',
    ready_jobs:'Ready WVS job levels / hourly increase', executing_jobs:'Executing in consecutive runs',
    worker_failures:'Worker failed percentage', cadadmin_checkouts:'Cadadmin checked-out levels + Excel',
    esi_transactions:'New failed / pending ESI objects', onr_gap:'ONR long update gap',
    prod_integration_failures:'New PROD integration failures (OPS + WM)'
  };
  const notificationTriggerHelp = {
    prod_access: 'Sends the current PROD Ops Platform access link to every selected recipient.',
    command_summary: 'Builds and sends the monthly Command Center report card, including the configured charts and workbook.',
    command_daily_digest: 'Refreshes stale OPS and Windchill sources, then sends the Enhanced Daily Digest and workbook.',
    command_alert: 'Checks enabled Command Center rules: PTC/Azure status changes, incident SLA breaches, Priority 1/2 incidents, and aging support emails. Email is sent only when a rule produces an alert.',
    windchill_alert: 'Checks enabled Windchill rules: Ready and executing WVS jobs, worker failure rate, Cadadmin checkouts, ESI failures/pending objects, and ONR update gaps. Email is sent only when a rule produces an alert.',
    support_alert: 'Checks the aging-support-email rule using the latest scoped data. Email is sent only when matching aged messages are found.',
    failure_alert: 'Checks for new PROD integration failures from OPS and WM. Email is sent only when a new matching failure is found.'
  };
  const centralTracker = tab => tab === 'command' ? 'command_center' : tab;
  let activeTab = sessionStorage.getItem('notificationControlsTab') || 'command';
  let members = [], types = {}, alertRuleLabels = {}, alerts = {}, alertSchedule = {}, recoverySchedule = {}, healthSettings = {}, dirty = false, alertsDirty = false, healthDirty = false, busy = false;
  let editingMemberIndex = -1;
  let criticalRules = {};
  let noteClearTimer = null;
  function renderMasterSwitch() {
    const enabled = alertSchedule.enabled !== false;
    masterEnabled.checked = enabled;
    masterState.textContent = enabled ? 'All alerts enabled' : 'All alerts paused';
    alertRunMinute.value = alertSchedule.minute_after_hour ?? 15;
    masterEnabled.closest('.alert-master-toggle').classList.toggle('paused', !enabled);
  }
  const note = (text, error = false, success = false, clearAfter = 0) => {
    if (noteClearTimer) { clearTimeout(noteClearTimer); noteClearTimer = null; }
    msg.textContent = text;
    msg.classList.toggle('error', error);
    msg.classList.toggle('success', Boolean(text) && success && !error);
    if (text && success && !error && clearAfter > 0) {
      noteClearTimer = setTimeout(() => {
        msg.textContent = '';
        msg.classList.remove('error', 'success');
        noteClearTimer = null;
      }, clearAfter);
    }
  };
  const orderedTypes = () => Object.entries(types).sort(([left], [right]) =>
    left === 'prod_access' ? -1 : right === 'prod_access' ? 1 : 0
  );
  const setMemberNotification = (member, key, enabled) => {
    member.notifications[key] = enabled;
    if (key === 'command_daily_digest') {
      member.digest_periods = {morning: enabled, evening: enabled};
    }
  };
  function render() {
    grid.tHead.replaceChildren();
    const row = grid.tHead.insertRow();
    const typeEntries = orderedTypes();
    const markChanged = () => { dirty = true; render(); note('Unsaved changes.'); };
    const setState = (checkbox, values) => {
      checkbox.checked = values.length > 0 && values.every(Boolean);
      checkbox.indeterminate = values.some(Boolean) && !checkbox.checked;
    };
    ['Member email', ...typeEntries.map(([, label]) => label), 'Actions'].forEach((label, i) => {
      const th = document.createElement('th');
      th.scope = 'col';
      if (i && i <= typeEntries.length) {
        th.classList.add('notification-tracker-header');
        const key = typeEntries[i - 1][0];
        const button = document.createElement('button');
        button.type = 'button'; button.className = 'notification-trigger';
        const help = notificationTriggerHelp[key] || `Runs ${label} now for every selected recipient.`;
        button.dataset.tooltip = help;
        button.setAttribute('aria-label', `Run ${label} now. ${help}`);
        button.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M22 2 11 13"/><path d="m22 2-7 20-4-9-9-4Z"/></svg><span>Run</span>';
        button.onclick = () => trigger(key, label);
        const span = document.createElement('span'); span.textContent = label;
        const selectAll = document.createElement('input'); selectAll.type = 'checkbox'; selectAll.className = 'matrix-select-all';
        selectAll.title = `Select or clear ${label} for every member`; selectAll.setAttribute('aria-label', selectAll.title);
        setState(selectAll, members.map(member => member.notifications[key] === true));
        selectAll.onchange = () => { members.forEach(member => setMemberNotification(member, key, selectAll.checked)); markChanged(); };
        const headerControls = document.createElement('span'); headerControls.className = 'notification-header-controls';
        headerControls.append(button, selectAll); th.append(headerControls, span);
      } else if (i === 0) {
        const span = document.createElement('span'); span.textContent = label;
        const selectAll = document.createElement('input'); selectAll.type = 'checkbox'; selectAll.className = 'matrix-select-all matrix-select-everything';
        selectAll.title = 'Select or clear every notification for every member'; selectAll.setAttribute('aria-label', selectAll.title);
        setState(selectAll, members.flatMap(member => typeEntries.map(([key]) => member.notifications[key] === true)));
        selectAll.onchange = () => {
          members.forEach(member => typeEntries.forEach(([key]) => setMemberNotification(member, key, selectAll.checked)));
          markChanged();
        };
        th.append(span, selectAll);
      } else th.textContent = label;
      row.append(th);
    });
    grid.tBodies[0].replaceChildren();
    members.forEach((member, index) => {
      const tr = grid.tBodies[0].insertRow(), name = document.createElement('th');
      name.scope = 'row'; name.className = 'member-email-cell';
      const email = document.createElement('span'); email.className = 'member-email'; email.textContent = member.email;
      const selectRow = document.createElement('input'); selectRow.type = 'checkbox'; selectRow.className = 'matrix-select-all';
      selectRow.title = `Select or clear every notification for ${member.email}`; selectRow.setAttribute('aria-label', selectRow.title);
      setState(selectRow, typeEntries.map(([key]) => member.notifications[key] === true));
      selectRow.onchange = () => { typeEntries.forEach(([key]) => setMemberNotification(member, key, selectRow.checked)); markChanged(); };
      name.append(email, selectRow); tr.append(name);
      typeEntries.forEach(([key, label]) => {
        const cb = document.createElement('input'); cb.type = 'checkbox'; cb.className = 'matrix-item-checkbox';
        cb.checked = member.notifications[key] === true;
        cb.setAttribute('aria-label', `${label} for ${member.email}`);
        cb.onchange = () => { setMemberNotification(member, key, cb.checked); markChanged(); };
        tr.insertCell().append(cb);
      });
      const edit = document.createElement('button');
      edit.type = 'button'; edit.className = 'notification-edit';
      edit.title = `Edit individual alerts for ${member.email}`; edit.setAttribute('aria-label', edit.title);
      edit.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m4 20 4.5-1 10-10-3.5-3.5-10 10L4 20Z"/><path d="m13.5 7 3.5 3.5"/></svg>';
      edit.onclick = () => openMemberAlertModal(index);
      const remove = document.createElement('button');
      remove.type = 'button'; remove.className = 'btn-danger notification-delete';
      remove.title = `Delete ${member.email}`; remove.setAttribute('aria-label', remove.title);
      remove.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16"/><path d="M9 7V4h6v3"/><path d="m6 7 1 13h10l1-13"/><path d="M10 11v5M14 11v5"/></svg>';
      remove.onclick = () => { members.splice(index, 1); dirty = true; render(); note('Unsaved changes.'); };
      const actions = tr.insertCell(); actions.className = 'notification-actions'; actions.append(edit, remove);
    });
  }
  function renderAlerts() {
    cards.replaceChildren();
    (criticalRuleTabs[activeTab] || []).forEach(key => {
      const rule = criticalRules[key]; if (!rule) return;
      const article = document.createElement('article'); article.className = 'alert-card central-alert-card'; article.dataset.alertKey = key;
      const top = document.createElement('div'); top.className = 'alert-card-top';
      const title = document.createElement('div'); title.innerHTML = '<span class="alert-module">Central alert engine</span><h3></h3><p>Runs after hourly automation · freshness gap 60 minutes</p>';
      title.querySelector('h3').textContent = criticalLabels[key] || key;
      title.querySelector('p').textContent = `Evaluates the latest saved tracker result at minute ${alertSchedule.minute_after_hour ?? 15} after each hour; does not rerun automation`;
      const headerActions = document.createElement('div'); headerActions.className = 'alert-header-actions';
      const preview = document.createElement('button'); preview.type = 'button'; preview.className = 'btn-secondary alert-preview'; preview.textContent = 'Preview';
      preview.onclick = () => previewCentralAlerts(centralTracker(activeTab));
      const run = document.createElement('button'); run.type = 'button'; run.className = 'btn-primary alert-run-now'; run.textContent = 'Run Alert Now';
      run.onclick = () => triggerCentralAlerts(centralTracker(activeTab), key);
      const toggle = document.createElement('label'); toggle.className = 'alert-toggle';
      const checkbox = document.createElement('input'); checkbox.type = 'checkbox'; checkbox.checked = rule.enabled;
      const state = document.createElement('span'); state.textContent = rule.enabled ? 'Enabled' : 'Disabled';
      checkbox.onchange = () => { rule.enabled = checkbox.checked; state.textContent = checkbox.checked ? 'Enabled' : 'Disabled'; alertsDirty = true; note('Unsaved alert changes.'); };
      toggle.append(checkbox, state); headerActions.append(run, preview, toggle); top.append(title, headerActions); article.append(top);
      const controls = document.createElement('div'); controls.className = 'alert-controls';
      Object.entries(rule).filter(([name]) => name !== 'enabled').forEach(([name, value]) => {
        const label = document.createElement('label'); label.textContent = name.replaceAll('_', ' ');
        const input = document.createElement('input');
        if (typeof value === 'boolean') { input.type = 'checkbox'; input.checked = value; label.classList.add('central-boolean-control'); }
        else input.value = Array.isArray(value) ? value.join(', ') : value;
        input.onchange = () => { rule[name] = typeof value === 'boolean' ? input.checked : Array.isArray(value) ? input.value.split(',').map(v => v.trim()).filter(Boolean).map(v => /^\d+(\.\d+)?$/.test(v) ? Number(v) : v) : typeof value === 'number' ? Number(input.value) : input.value; alertsDirty = true; note('Unsaved alert changes.'); };
        label.append(input); controls.append(label);
      });
      article.append(controls); cards.append(article);
    });
    const visibleKeys = (tabMeta[activeTab] || tabMeta.command).keys;
    Object.entries(alerts).filter(([key]) => visibleKeys.includes(key)).forEach(([key, alert]) => {
      const article = document.createElement('article'); article.className = 'alert-card'; article.dataset.alertKey = key;
      if (key === 'command_daily_digest') article.classList.add('daily-digest-card');
      if (key === 'command_summary') article.classList.add('monthly-report-card');
      if (key === 'command_daily_digest' || key === 'command_summary') article.classList.add('report-card');
      const top = document.createElement('div'); top.className = 'alert-card-top';
      const title = document.createElement('div');
      title.innerHTML = `<span class="alert-module"></span><h3></h3><p></p>`;
      title.querySelector('.alert-module').textContent = alert.module;
      title.querySelector('h3').textContent = alert.title;
      title.querySelector('p').textContent = alert.description;
      const headerActions = document.createElement('div'); headerActions.className = 'alert-header-actions';
      const toggle = document.createElement('label'); toggle.className = 'alert-toggle';
      const enabled = document.createElement('input'); enabled.type = 'checkbox'; enabled.checked = alert.enabled;
      const toggleText = document.createElement('span'); toggleText.textContent = alert.enabled ? 'Enabled' : 'Disabled';
      enabled.onchange = () => { alert.enabled = enabled.checked; toggleText.textContent = enabled.checked ? 'Enabled' : 'Disabled'; alertsDirty = true; note('Unsaved alert changes.'); };
      toggle.append(enabled, toggleText); headerActions.append(toggle); top.append(title, headerActions); article.append(top);
      const controls = document.createElement('div'); controls.className = 'alert-controls';
      let digestScheduleColumn = null;
      let monthlyScheduleColumn = null;
      Object.entries(alert.criteria || {}).forEach(([criterion, rule]) => {
        const label = document.createElement('label'); label.textContent = `${rule.label} ${rule.operator}`;
        const input = document.createElement('input'); input.value = rule.value; input.dataset.criterion = criterion;
        input.type = typeof rule.value === 'number' ? 'number' : 'text'; if (input.type === 'number') { input.min = '0'; input.step = '1'; }
        input.oninput = () => { rule.value = input.type === 'number' ? Number(input.value) : input.value; alertsDirty = true; note('Unsaved alert changes.'); };
        const unit = document.createElement('small'); unit.textContent = rule.unit || 'value'; label.append(input, unit); controls.append(label);
      });
      if (alert.mode === 'automatic') {
        const label = document.createElement('label'); label.textContent = 'Repeat cooldown';
        const input = document.createElement('input'); input.type = 'number'; input.min = '1'; input.max = '10080'; input.value = alert.cooldown_minutes;
        input.oninput = () => { alert.cooldown_minutes = Number(input.value); alertsDirty = true; note('Unsaved alert changes.'); };
        const unit = document.createElement('small'); unit.textContent = 'minutes'; label.append(input, unit); controls.append(label);
      } else if (alert.mode === 'scheduled') {
        if (alert.schedule.frequency === 'twice_daily') {
          digestScheduleColumn = document.createElement('div'); digestScheduleColumn.className = 'digest-schedule-column';
          controls.append(digestScheduleColumn);
          const freshnessLabel = document.createElement('label'); freshnessLabel.className = 'compact-number-control';
          const freshnessCaption = document.createElement('span'); freshnessCaption.textContent = 'Freshness gap';
          const freshness = document.createElement('input'); freshness.type = 'number'; freshness.min = '1'; freshness.max = '1440'; freshness.value = alert.schedule.freshness_minutes;
          freshness.oninput = () => { alert.schedule.freshness_minutes = Number(freshness.value); alertsDirty = true; note('Unsaved alert changes.'); };
          const freshnessUnit = document.createElement('small'); freshnessUnit.textContent = 'minutes'; freshnessLabel.append(freshnessCaption, freshness, freshnessUnit); digestScheduleColumn.append(freshnessLabel);
          ['morning', 'evening'].forEach(slot => {
            const row = document.createElement('label'); row.className = 'digest-schedule-row';
            const checkbox = document.createElement('input'); checkbox.type = 'checkbox'; checkbox.checked = alert.schedule[slot].enabled;
            const caption = document.createElement('span'); caption.textContent = `${slot[0].toUpperCase()}${slot.slice(1)} send`;
            const time = document.createElement('input'); time.type = 'time'; time.value = alert.schedule[slot].time; time.disabled = !checkbox.checked;
            const timezone = document.createElement('small'); timezone.className = 'timer-timezone'; timezone.textContent = 'IST';
            const timeLine = document.createElement('span'); timeLine.className = 'digest-time-line'; timeLine.append(time, timezone);
            checkbox.onchange = () => { alert.schedule[slot].enabled = checkbox.checked; time.disabled = !checkbox.checked; alertsDirty = true; note('Unsaved alert changes.'); };
            time.oninput = () => { alert.schedule[slot].time = time.value; alertsDirty = true; note('Unsaved alert changes.'); };
            row.append(checkbox, caption, timeLine); digestScheduleColumn.append(row);
          });
          if (key === 'command_daily_digest') {
            const row = document.createElement('label'); row.className = 'alert-toggle outlook-switch-toggle';
            const checkbox = document.createElement('input'); checkbox.type = 'checkbox';
            checkbox.checked = alert.show_outlook_switch_animation !== false;
            const caption = document.createElement('span'); caption.textContent = 'Show new Outlook switch animation';
            checkbox.onchange = () => { alert.show_outlook_switch_animation = checkbox.checked; alertsDirty = true; note('Unsaved alert changes.'); };
            row.append(checkbox, caption); headerActions.insertBefore(row, toggle);
          }
        } else {
          if (alert.schedule.frequency === 'monthly') {
            monthlyScheduleColumn = document.createElement('div'); monthlyScheduleColumn.className = 'monthly-schedule-column';
            controls.append(monthlyScheduleColumn);
          }
          const label = document.createElement('label'); label.className = 'schedule-time-control';
          const caption = document.createElement('span'); caption.textContent = 'Send at';
          const input = document.createElement('input'); input.type = 'time'; input.value = alert.schedule.time;
          input.oninput = () => { alert.schedule.time = input.value; alertsDirty = true; note('Unsaved alert changes.'); };
          const unit = document.createElement('small'); unit.textContent = 'IST'; label.append(caption, input, unit); (monthlyScheduleColumn || controls).append(label);
        }
        if (alert.schedule.frequency === 'monthly') {
          const dayLabel = document.createElement('label'); dayLabel.className = 'compact-number-control';
          const dayCaption = document.createElement('span'); dayCaption.textContent = 'Day of month';
          const day = document.createElement('input'); day.type = 'number'; day.min = '1'; day.max = '28'; day.value = alert.schedule.day;
          day.oninput = () => { alert.schedule.day = Number(day.value); alertsDirty = true; note('Unsaved alert changes.'); };
          const dayUnit = document.createElement('small'); dayUnit.textContent = '1–28'; dayLabel.append(dayCaption, day, dayUnit); (monthlyScheduleColumn || controls).append(dayLabel);
        }
      }
      if (key === 'command_summary' && alert.date_range) {
        const rangeGroup = document.createElement('fieldset'); rangeGroup.className = 'report-date-range monthly-date-range';
        const legend = document.createElement('legend'); legend.textContent = 'Report date range'; rangeGroup.append(legend);
        const presets = [
          ['last_7_days', 'Last 7 days'], ['last_30_days', 'Last 30 days'],
          ['last_90_days', 'Last 90 days'], ['this_month', 'This month'],
          ['previous_month', 'Previous month'], ['custom', 'Custom']
        ];
        const presetRow = document.createElement('div'); presetRow.className = 'date-preset-row';
        const customRow = document.createElement('div'); customRow.className = 'custom-date-row';
        const startLabel = document.createElement('label'); startLabel.textContent = 'Start date';
        const start = document.createElement('input'); start.type = 'date'; start.value = alert.date_range.start || '';
        const endLabel = document.createElement('label'); endLabel.textContent = 'End date';
        const end = document.createElement('input'); end.type = 'date'; end.value = alert.date_range.end || '';
        const setDirty = () => { alertsDirty = true; note('Unsaved alert changes.'); };
        const refreshRange = () => {
          [...presetRow.children].forEach(button => {
            const selected = button.dataset.preset === alert.date_range.preset;
            button.classList.toggle('active', selected); button.setAttribute('aria-pressed', String(selected));
          });
          customRow.hidden = alert.date_range.preset !== 'custom';
        };
        presets.forEach(([preset, caption]) => {
          const button = document.createElement('button'); button.type = 'button'; button.className = 'date-preset';
          button.dataset.preset = preset; button.textContent = caption;
          button.onclick = () => { alert.date_range.preset = preset; refreshRange(); setDirty(); };
          presetRow.append(button);
        });
        start.oninput = () => { alert.date_range.start = start.value; setDirty(); };
        end.oninput = () => { alert.date_range.end = end.value; setDirty(); };
        startLabel.append(start); endLabel.append(end); customRow.append(startLabel, endLabel);
        rangeGroup.append(presetRow, customRow); controls.append(rangeGroup); refreshRange();
      }
      if ((key === 'command_daily_digest' || key === 'command_summary') && alert.sections) {
        const sectionGroup = document.createElement('fieldset'); sectionGroup.className = 'digest-sections';
        if (key === 'command_summary') sectionGroup.classList.add('monthly-charts-grid');
        const legend = document.createElement('legend'); legend.textContent = key === 'command_summary' ? 'Monthly charts (uncheck to skip)' : 'Report sections · left morning · right evening · full both'; sectionGroup.append(legend);
        Object.entries(alert.section_labels || {}).forEach(([sectionKey, sectionLabel]) => {
          const row = document.createElement('label');
          if (key === 'command_summary') row.className = 'monthly-chart-row';
          const caption = document.createElement('span'); caption.textContent = sectionLabel; caption.title = sectionLabel;
          if (key === 'command_summary') {
            const checkbox = document.createElement('input'); checkbox.type = 'checkbox'; checkbox.checked = alert.sections[sectionKey] !== false;
            checkbox.onchange = () => { alert.sections[sectionKey] = checkbox.checked; alertsDirty = true; note('Unsaved alert changes.'); };
            const select = document.createElement('select');
            select.setAttribute('aria-label', `${sectionLabel} chart type`);
            Object.entries(alert.chart_type_options || {}).forEach(([value, label]) => {
              const option = document.createElement('option'); option.value = value; option.textContent = label;
              option.selected = (alert.chart_types || {})[sectionKey] === value;
              select.append(option);
            });
            select.onchange = () => {
              alert.chart_types = alert.chart_types || {};
              alert.chart_types[sectionKey] = select.value;
              alertsDirty = true; note('Unsaved alert changes.');
            };
            const chartControl = document.createElement('span'); chartControl.className = 'monthly-chart-control';
            chartControl.append(caption, select);
            row.append(checkbox, chartControl);
          } else {
            const states = ['none', 'morning', 'evening', 'both'];
            const legacy = alert.sections[sectionKey];
            if (legacy === true) alert.sections[sectionKey] = 'both';
            if (legacy === false) alert.sections[sectionKey] = 'none';
            const periodButton = document.createElement('button');
            periodButton.type = 'button'; periodButton.className = 'digest-period-button';
            const morningHalf = document.createElement('span'); morningHalf.className = 'digest-period-half morning';
            const eveningHalf = document.createElement('span'); eveningHalf.className = 'digest-period-half evening';
            const updatePeriodButton = () => {
              const state = alert.sections[sectionKey] || 'none';
              periodButton.dataset.state = state;
              periodButton.title = `${sectionLabel}: ${state === 'none' ? 'skip' : state}`;
              periodButton.setAttribute('aria-label', periodButton.title);
            };
            periodButton.onclick = () => {
              const current = states.indexOf(alert.sections[sectionKey]);
              alert.sections[sectionKey] = states[(current + 1) % states.length];
              updatePeriodButton(); alertsDirty = true; note('Unsaved alert changes.');
            };
            periodButton.append(morningHalf, eveningHalf); updatePeriodButton();
            row.append(periodButton, caption);
          }
          sectionGroup.append(row);
        });
        if (key === 'command_daily_digest' && digestScheduleColumn) sectionGroup.classList.add('digest-period-sections');
        controls.append(sectionGroup);
      }
      if (alert.manual_action_label) {
        const run = document.createElement('button');
        run.type = 'button'; run.className = 'btn-primary alert-run-now';
        run.textContent = alert.manual_action_label;
        run.onclick = () => trigger(key, alert.title);
        headerActions.insertBefore(run, toggle);
      }
      if (alert.preview_action_label) {
        const preview = document.createElement('button'); preview.type = 'button'; preview.className = 'btn-secondary alert-preview';
        preview.textContent = alert.preview_action_label;
        preview.onclick = async () => {
          if (alertsDirty) return note('Save section choices before previewing.', true);
          const win = window.open('', '_blank');
          if (!win) return note('Preview was blocked by the browser. Allow pop-ups for this site and try again.', true);
          win.document.write('<p style="font:14px Segoe UI,Arial;padding:20px">Generating digest preview&hellip;</p>');
          try {
            const response = await fetch(`/api/notification-controls/preview/${key}`, {method: 'POST'});
            if (!response.ok) {
              let message = 'Preview could not be generated.';
              try { const problem = await response.json(); message = problem.error || message; } catch (_) {}
              throw Error(message);
            }
            const html = await response.text(); win.document.open(); win.document.write(html); win.document.close();
          } catch (error) {
            win.document.open();
            win.document.write(`<p style="font:14px Segoe UI,Arial;padding:20px;color:#c4314b">${String(error.message).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}</p>`);
            win.document.close(); note(error.message, true);
          }
        };
        headerActions.insertBefore(preview, toggle);
      }
      const mode = document.createElement('span'); mode.className = `alert-mode ${alert.mode}`; mode.textContent = alert.mode;
      article.append(controls, mode); cards.append(article);
    });
    renderAlertCardSelector();
  }
  function renderAlertCardSelector() {
    const articles = [...cards.querySelectorAll(':scope > .alert-card')];
    if (!articles.length) { cards.innerHTML = '<div class="alert-card-tabs"><span>No alert settings are registered.</span></div>'; return; }
    const storageKey = `notificationControlsAlert-${activeTab}`;
    let selectedKey = sessionStorage.getItem(storageKey) || articles[0].dataset.alertKey;
    if (!articles.some(article => article.dataset.alertKey === selectedKey)) selectedKey = articles[0].dataset.alertKey;
    const rail = document.createElement('nav'); rail.className = 'alert-card-tabs'; rail.setAttribute('aria-label', `${tabMeta[activeTab]?.title || 'Alert'} settings`);
    articles.forEach(article => {
      const key = article.dataset.alertKey;
      const button = document.createElement('button'); button.type = 'button'; button.className = `alert-card-tab${key === selectedKey ? ' active' : ''}`;
      button.textContent = article.querySelector('h3')?.textContent || key.replaceAll('_', ' ');
      button.setAttribute('aria-selected', String(key === selectedKey));
      article.classList.toggle('active', key === selectedKey);
      button.onclick = () => {
        sessionStorage.setItem(storageKey, key);
        rail.querySelectorAll('.alert-card-tab').forEach(item => { const active = item === button; item.classList.toggle('active', active); item.setAttribute('aria-selected', String(active)); });
        articles.forEach(item => item.classList.toggle('active', item === article));
        article.scrollTop = 0;
      };
      rail.append(button);
    });
    cards.prepend(rail);
  }
  function selectTab(tab) {
    activeTab = (tabMeta[tab] || ['recipients', 'delivery', 'health'].includes(tab)) ? tab : 'command';
    sessionStorage.setItem('notificationControlsTab', activeTab);
    tabs.forEach(button => {
      const selected = button.dataset.tab === activeTab;
      button.classList.toggle('active', selected); button.setAttribute('aria-selected', String(selected));
    });
    const recipients = activeTab === 'recipients', delivery = activeTab === 'delivery', health = activeTab === 'health';
    alertPanel.hidden = recipients || delivery || health; alertPanel.classList.toggle('active', !recipients && !delivery && !health);
    recipientPanel.hidden = !recipients; recipientPanel.classList.toggle('active', recipients);
    deliveryPanel.hidden = !delivery; deliveryPanel.classList.toggle('active', delivery);
    healthPanel.hidden = !health; healthPanel.classList.toggle('active', health);
    if (delivery) loadDeliveries();
    else if (!recipients && !health) { alertTitle.textContent = tabMeta[activeTab].title; renderAlerts(); }
  }
  async function loadDeliveries() {
    deliveryBody.innerHTML = '<tr><td colspan="5">Loading delivery records…</td></tr>';
    try {
      const response = await fetch('/api/notification-controls/deliveries?limit=200', {cache:'no-store'});
      const data = await response.json();
      if (!response.ok || !data.ok) throw Error(data.error || 'Delivery records could not be loaded.');
      const labels = [['pipeline','In pipeline'],['submitted','Submitted'],['failed','Failed']];
      deliveryKpis.replaceChildren(...labels.map(([key, label]) => {
        const card = document.createElement('div'); card.className = `delivery-kpi ${key}`;
        const value = document.createElement('strong'); value.textContent = data.counts[key] || 0;
        const caption = document.createElement('span'); caption.textContent = label; card.append(value, caption); return card;
      }));
      deliveryBody.replaceChildren();
      if (!data.records.length) deliveryBody.innerHTML = '<tr><td colspan="5">No monitored email submissions yet.</td></tr>';
      data.records.forEach(record => {
        const row = document.createElement('tr');
        const status = row.insertCell(); const badge = document.createElement('span'); badge.className = `delivery-status ${record.status}`; badge.textContent = record.status; status.append(badge);
        const subject = row.insertCell(); const type = document.createElement('small'); type.textContent = (record.notification_type || 'email').replaceAll('_',' '); const title = document.createElement('div'); title.textContent = record.subject || '—'; subject.append(type, title);
        row.insertCell().textContent = record.recipient || '—';
        row.insertCell().textContent = record.updated_at ? new Date(record.updated_at).toLocaleString() : '—';
        const diagnosis = row.insertCell();
        if (record.status === 'failed') { const cause = document.createElement('strong'); cause.textContent = record.failure_cause || 'Submission failed'; const fix = document.createElement('div'); fix.textContent = record.recommended_fix || record.error || ''; diagnosis.append(cause, fix); diagnosis.title = record.error || ''; }
        else diagnosis.textContent = record.status === 'submitted' ? 'Accepted by Outlook Outbox' : `Current stage: ${record.stage || record.status}`;
        deliveryBody.append(row);
      });
    } catch (error) { deliveryBody.innerHTML = `<tr><td colspan="5">${String(error.message).replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]))}</td></tr>`; }
  }
  document.getElementById('delivery-refresh').onclick = loadDeliveries;
  async function load() {
    try {
      const [r, cr, sr, rr, hr] = await Promise.all([fetch('/api/notification-controls/settings', {cache: 'no-store'}), fetch('/api/notification-controls/critical-rules', {cache: 'no-store'}), fetch('/api/notification-controls/alert-master', {cache: 'no-store'}), fetch('/api/notification-controls/automation-triggers', {cache: 'no-store'}), fetch('/api/notification-controls/automation-health-email', {cache: 'no-store'})]);
      const d = await r.json(), cd = await cr.json(), sd = await sr.json(), rd = await rr.json(), hd = await hr.json();
      if (!r.ok || !d.ok) throw Error(d.error || 'Load failed.');
      if (!cr.ok || !cd.ok) throw Error(cd.error || 'Critical alert rules could not be loaded.');
      if (!sr.ok || !sd.ok) throw Error(sd.error || 'Alert master control could not be loaded.');
      if (!rr.ok || !rd.ok) throw Error(rd.error || 'Stale-data recovery control could not be loaded.');
      if (!hr.ok || !hd.ok) throw Error(hd.error || 'Automation health controls could not be loaded.');
      members = d.members; types = d.notifications; alertRuleLabels = d.alert_rule_labels || {}; alerts = d.alerts; criticalRules = cd.rules; alertSchedule = {...sd.settings, freshness_minutes: sd.settings.freshness_minutes ?? 60}; recoverySchedule = rd.schedule; healthSettings = hd.settings; dirty = false; alertsDirty = false; healthDirty = false; recoveryEnabled.checked = recoverySchedule.enabled; recoveryMinute.value = recoverySchedule.minute_after_hour; recoveryWindow.value = recoverySchedule.freshness_minutes; renderMasterSwitch(); renderHealth(); selectTab(activeTab); render();
      note('');
    } catch (e) { note(e.message, true); }
  }
  async function trigger(key, label) {
    if (dirty || alertsDirty || healthDirty) return note('Save your changes before sending.', true);
    const count = members.filter(m => m.notifications[key]).length;
    if (!count) return note(`Enable ${label} for at least one member.`, true);
    if (!confirm(`Send ${label} now to ${count} enabled member${count === 1 ? '' : 's'}?`)) return;
    busy = true; document.querySelectorAll('button,input').forEach(e => e.disabled = true); note(`Starting ${label} automation...`);
    try {
      let r = await fetch(`/api/notification-controls/trigger/${encodeURIComponent(key)}`, {method: 'POST'}), d = await r.json();
      if (!r.ok || !d.ok) throw Error(d.error);
      for (;;) {
        r = await fetch(`/api/notification-controls/status/${d.job_id}`, {cache: 'no-store'});
        const status = await r.json();
        if (!r.ok || !status.ok) throw Error(status.error || 'Could not read notification job status.');
        if (status.status === 'running') {
          note(status.message || `Running ${label} automation...`);
          await new Promise(x => setTimeout(x, 1000));
          continue;
        }
        if (status.status === 'failed') throw Error(status.message);
        if (status.status !== 'complete') throw Error(`Unexpected job status: ${status.status || 'missing'}`);
        note(`${label}: ${status.message || 'Completed.'}`, false, true, 10000); break;
      }
    } catch (e) { note(`${label}: ${e.message}`, true); }
    finally { busy = false; document.querySelectorAll('button,input').forEach(e => e.disabled = false); }
  }
  async function previewCentralAlerts(tracker) {
    const win = window.open('', '_blank');
    if (!win) return note('Preview was blocked by the browser.', true);
    win.document.write('<p style="font:13px Segoe UI;padding:20px">Preparing alert preview…</p>');
    try {
      const response = await fetch(`/api/notification-controls/central-alerts/${tracker}/preview`, {method:'POST'});
      if (!response.ok) throw Error('Alert preview failed.');
      const body = await response.text(); win.document.open(); win.document.write(body); win.document.close();
    } catch (error) { win.close(); note(error.message, true); }
  }
  async function triggerCentralAlerts(tracker, rule) {
    if (alertsDirty) return note('Save alert settings before running.', true);
    const label = criticalLabels[rule] || rule;
    if (!confirm(`Evaluate ${label} using source data within the 60-minute freshness window?`)) return;
    busy = true; document.querySelectorAll('button,input').forEach(element => element.disabled = true);
    try {
      let response = await fetch(`/api/notification-controls/central-alerts/${tracker}/trigger`, {
        method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({rule})
      });
      let data = await response.json(); if (!response.ok || !data.ok) throw Error(data.error || 'Could not start alert run.');
      for (;;) {
        await new Promise(resolve => setTimeout(resolve, 1000));
        response = await fetch(`/api/notification-controls/status/${data.job_id}`, {cache:'no-store'});
        const status = await response.json(); if (!response.ok || !status.ok) throw Error(status.error || 'Could not read alert status.');
        note(status.message || 'Running alert automation…');
        if (status.status === 'failed') throw Error(status.message);
        if (status.status === 'complete') {
          note(status.message || 'Alert evaluation completed.', false, true, 10000);
          break;
        }
      }
    } catch (error) { note(error.message, true); }
    finally { busy = false; document.querySelectorAll('button,input').forEach(element => element.disabled = false); }
  }
  document.getElementById('notification-add-form').onsubmit = e => {
    e.preventDefault(); const email = input.value.trim().toLowerCase();
    if (members.some(m => m.email === email)) return note('This member is already listed.', true);
    members.push({email, notifications: Object.fromEntries(Object.keys(types).map(k => [k, k === 'prod_access'])), alert_rules:Object.fromEntries(Object.keys(alertRuleLabels).map(k => [k, true])), digest_periods:{morning:false, evening:false}});
    input.value = ''; dirty = true; render(); note('Member added. Select notifications and save.');
  };
  save.onclick = async () => {
    if (busy) return; note('Saving…');
    try {
      const r = await fetch('/api/notification-controls/settings', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({members, alerts})}), d = await r.json();
      if (!r.ok || !d.ok) throw Error(d.error);
      const criticalResponse = await fetch('/api/notification-controls/critical-rules', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({rules:criticalRules})});
      const criticalData = await criticalResponse.json();
      if (!criticalResponse.ok || !criticalData.ok) throw Error(criticalData.error || 'Critical alert rules could not be saved.');
      const scheduleResponse = await fetch('/api/notification-controls/alert-master', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(alertSchedule)});
      const scheduleData = await scheduleResponse.json();
      if (!scheduleResponse.ok || !scheduleData.ok) throw Error(scheduleData.error || 'Alert master control could not be saved.');
      alertSchedule = scheduleData.settings;
      members = d.members; alerts = d.alerts; dirty = false; alertsDirty = false; renderAlerts(); render(); note('Saved.');
    } catch (e) { note(e.message, true); }
  };
  alertSave.onclick = () => save.click();
  function openMemberAlertModal(index) {
    editingMemberIndex = index;
    const member = members[index];
    member.alert_rules ||= Object.fromEntries(Object.keys(alertRuleLabels).map(key => [key, true]));
    member.digest_periods ||= {morning: member.notifications.command_daily_digest === true, evening: member.notifications.command_daily_digest === true};
    memberModalTitle.textContent = member.email;
    const digestOptions = [['morning', 'Daily digest — Morning'], ['evening', 'Daily digest — Evening']].map(([period, label]) => {
      const option = document.createElement('label'); option.className = 'member-digest-option';
      const checkbox = document.createElement('input'); checkbox.type = 'checkbox'; checkbox.dataset.digestPeriod = period; checkbox.checked = member.digest_periods[period] === true;
      const text = document.createElement('span'); text.textContent = label; option.append(checkbox, text); return option;
    });
    const ruleOptions = Object.entries(alertRuleLabels).map(([key, label]) => {
      const option = document.createElement('label');
      const checkbox = document.createElement('input'); checkbox.type = 'checkbox'; checkbox.dataset.rule = key; checkbox.checked = member.alert_rules[key] !== false;
      const text = document.createElement('span'); text.textContent = label; option.append(checkbox, text); return option;
    });
    memberAlertOptions.replaceChildren(...digestOptions, ...ruleOptions);
    memberModal.showModal();
  }
  memberModal.addEventListener('close', () => {
    if (memberModal.returnValue !== 'save' || editingMemberIndex < 0) return;
    const member = members[editingMemberIndex];
    member.alert_rules = Object.fromEntries([...memberAlertOptions.querySelectorAll('input[data-rule]')].map(control => [control.dataset.rule, control.checked]));
    member.digest_periods = Object.fromEntries([...memberAlertOptions.querySelectorAll('input[data-digest-period]')].map(control => [control.dataset.digestPeriod, control.checked]));
    member.notifications.command_daily_digest = Object.values(member.digest_periods).some(Boolean);
    dirty = true; note('Unsaved member alert changes.');
  });
  masterEnabled.onchange = () => {
    alertSchedule.enabled = masterEnabled.checked;
    alertsDirty = true;
    renderMasterSwitch();
    note(masterEnabled.checked ? 'Unsaved change: all alerts will be enabled.' : 'Unsaved change: all alerts will be paused.');
  };
  alertRunMinute.onchange = () => { alertSchedule.minute_after_hour = Number(alertRunMinute.value); alertsDirty = true; renderAlerts(); note('Unsaved alert timer changes.'); };
  document.getElementById('alert-recovery-save').onclick = async () => {
    recoverySchedule = {
      enabled: recoveryEnabled.checked,
      minute_after_hour: Number(recoveryMinute.value),
      freshness_minutes: Number(recoveryWindow.value)
    };
    try {
      const response = await fetch('/api/notification-controls/automation-triggers', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(recoverySchedule)});
      const data = await response.json();
      if (!response.ok || !data.ok) throw Error(data.error || 'Recovery settings could not be saved.');
      recoverySchedule = data.schedule;
      note('Optional stale-data recovery saved.', false, true, 10000);
    } catch (error) { note(error.message, true); }
  };
  function renderHealth() {
    const enabled = document.getElementById('health-enabled');
    const state = document.getElementById('health-enabled-state');
    enabled.checked = healthSettings.enabled !== false; state.textContent = enabled.checked ? 'Enabled' : 'Disabled';
    document.getElementById('health-failures-only').checked = healthSettings.failures_only !== false;
    document.getElementById('health-interval').value = healthSettings.interval_hours || 6;
    document.getElementById('health-recipient').value = healthSettings.recipient || '';
    document.getElementById('health-include-disabled').checked = healthSettings.include_disabled !== false;
    [enabled, document.getElementById('health-failures-only'), document.getElementById('health-interval'), document.getElementById('health-recipient'), document.getElementById('health-include-disabled')].forEach(control => {
      control.onchange = () => { state.textContent = enabled.checked ? 'Enabled' : 'Disabled'; healthDirty = true; note('Unsaved health-email changes.'); };
    });
  }
  document.getElementById('health-save').onclick = async () => {
    healthSettings = {
      enabled: document.getElementById('health-enabled').checked,
      failures_only: document.getElementById('health-failures-only').checked,
      interval_hours: Number(document.getElementById('health-interval').value),
      combine_runs: true,
      include_disabled: document.getElementById('health-include-disabled').checked,
      recipient: document.getElementById('health-recipient').value.trim()
    };
    try {
      const response = await fetch('/api/notification-controls/automation-health-email', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(healthSettings)});
      const data = await response.json(); if (!response.ok || !data.ok) throw Error(data.error || 'Health controls could not be saved.');
      healthSettings = data.settings; healthDirty = false; renderHealth(); note('Automation health email controls saved.', false, true, 10000);
    } catch (error) { note(error.message, true); }
  };
  document.getElementById('health-send-now').onclick = async () => {
    if (healthDirty) return note('Save health-email changes before sending.', true);
    if (!confirm('Send one combined automation health summary now?')) return;
    try {
      const response = await fetch('/api/notification-controls/automation-health-email/send', {method:'POST'});
      const data = await response.json(); if (!response.ok || !data.ok) throw Error(data.error || 'Summary could not be sent.');
      note(data.message, false, true, 10000);
    } catch (error) { note(error.message, true); }
  };
  tabs.forEach(button => button.onclick = () => selectTab(button.dataset.tab));
  load();
})();
