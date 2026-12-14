async function loadModuleHelpData() {
    const indexPane = document.getElementById('helpModalIndexPane');
    const contentPane = document.getElementById('helpModalContentPane');
    if (!indexPane || !contentPane) return;
    indexPane.innerHTML = "<div style='font-size:12px;color:#a19f9d;padding:12px;'>Loading…</div>";
    try {
        const response = await fetch('/api/help/command-center');
        if (!response.ok) throw new Error('Help request failed');
        const data = await response.json();
        document.getElementById('helpModuleTitle').textContent = data.module_title;
        indexPane.innerHTML = '';
        data.topics.forEach(topic => {
            const button = document.createElement('button');
            button.className = 'help-index-item';
            button.textContent = topic.title;
            button.onclick = () => {
                indexPane.querySelectorAll('.help-index-item')
                    .forEach(item => item.classList.remove('active-help-topic'));
                button.classList.add('active-help-topic');
                contentPane.innerHTML = topic.content;
            };
            indexPane.appendChild(button);
        });
        if (indexPane.firstElementChild) indexPane.firstElementChild.click();
    } catch (error) {
        indexPane.innerHTML = "<div style='font-size:12px;color:#ef4444;padding:12px;'>Failed to load help.</div>";
        contentPane.innerHTML = '';
    }
}

function showSection(name) {

    document.getElementById("dashboardSection").style.display =
        name === "dashboard" ? "" : "none";

    document.getElementById("boardSection").style.display =
        name === "board" ? "" : "none";

    document.getElementById("dashboardToolbarBtn").classList.toggle("active", name === "dashboard");
    document.getElementById("boardToolbarBtn").classList.toggle("active", name === "board");

    // The board is derived from the same relatively expensive tracker
    // sources as the queue. Do not build it during the dashboard's critical
    // loading path; fetch it only when somebody actually opens Team Board.
    if (name === "board" && !teamBoardLoaded) loadTeamBoard();
}

function renderSummary(data) {
    if (!data) return;
    document.getElementById('open_incidents').innerText = data.open_incidents;
    document.getElementById('critical_incidents').innerText = data.critical_incidents;
    document.getElementById('azure_bugs').innerText = data.azure_bugs;
    document.getElementById('user_stories').innerText = data.user_stories;
    document.getElementById('support_emails').innerText = data.support_emails;
    document.getElementById('integration_failures').innerText = data.integration_failures;
    document.getElementById('ptc_cases').innerText = data.ptc_cases;
}

async function loadSummary() {

    const response =
        await fetch(
            '/api/command-center/summary'
        );

    const data =
        await response.json();

    renderSummary(data);
}

let latestWvsQueueSummary = [];
let latestWvsSummaryCapturedAt = '';

function renderCcWvsSummary(rows, capturedAt) {
    const body = document.getElementById('ccWvsSummaryBody');
    if (!body) return;
    body.replaceChildren();
    const cleanRows = Array.isArray(rows) ? rows : [];
    if (!cleanRows.length) {
        const row = body.insertRow();
        const cell = row.insertCell();
        cell.colSpan = 3;
        cell.className = 'cc-wvs-summary-empty';
        cell.textContent = 'No collected WVS queue summary is available.';
        return;
    }
    let readyTotal = 0;
    let executingTotal = 0;
    cleanRows.forEach(item => {
        const ready = Number(item.ready_jobs) || 0;
        const executing = Number(item.executing_jobs) || 0;
        readyTotal += ready;
        executingTotal += executing;
        const row = body.insertRow();
        [item.queue_name || '', ready.toLocaleString(), executing.toLocaleString()].forEach(value => {
            row.insertCell().textContent = value;
        });
    });
    const totalRow = body.insertRow();
    totalRow.className = 'cc-wvs-summary-total';
    ['Total', readyTotal.toLocaleString(), executingTotal.toLocaleString()].forEach(value => {
        totalRow.insertCell().textContent = value;
    });
    const captured = document.getElementById('ccWvsSummaryCapturedAt');
    if (captured && capturedAt) {
        const timestamp = new Date(capturedAt);
        captured.textContent = Number.isNaN(timestamp.getTime()) ? capturedAt : `Collected ${timestamp.toLocaleString()}`;
    }
}

function openWvsJobsModal() {
    renderCcWvsSummary(latestWvsQueueSummary, latestWvsSummaryCapturedAt);
    document.getElementById('wvsJobsModalBackdrop')?.classList.remove('hidden');
}

function closeWvsJobsModal() {
    document.getElementById('wvsJobsModalBackdrop')?.classList.add('hidden');
}

async function loadWmKpis() {

    const esiRange = selectedEsiDateRange();

    const response =
        await fetch(
            `/api/command-center/wm-kpis?esi_range=${encodeURIComponent(esiRange)}`
        );

    const data =
        await response.json();

    document.getElementById('wm_integration_failures').innerText = data.integration_failures;
    document.getElementById('wm_active_wvs_jobs').innerText = data.active_wvs_jobs;
    document.getElementById('wm_worker_nodes').innerText = data.worker_nodes;
    document.getElementById('wm_cadadmin_checked_out').innerText = data.cadadmin_checked_out;
    document.getElementById('wm_failed_esi_transactions').innerText = data.failed_esi_transactions;
    document.getElementById('wm_pending_esi_transactions').innerText = data.pending_esi_transactions;
    document.getElementById('wm_onr_cache_age').innerText = data.onr_cache_age;
    latestWvsQueueSummary = Array.isArray(data.wvs_queue_summary) ? data.wvs_queue_summary : [];
    latestWvsSummaryCapturedAt = data.wvs_summary_captured_at || '';
    if (!document.getElementById('wvsJobsModalBackdrop')?.classList.contains('hidden')) {
        renderCcWvsSummary(latestWvsQueueSummary, latestWvsSummaryCapturedAt);
    }
}

async function reloadEsiData() {
    const select = document.getElementById("dateRangeSelect");
    const value = selectedEsiDateRange();
    const label = value === "today" ? "Today" : value === "yesterday" ? "Yesterday" : "Last 1 Day";
    document.querySelectorAll(".esi-range-label").forEach(el => { el.textContent = label; });
    await loadWmKpis();
    try {
        const response = await fetch(`/api/command-center/wm-table?esi_range=${encodeURIComponent(value)}`);
        if (!response.ok) throw new Error(`WM table HTTP ${response.status}`);
        wmTableRows = await response.json();
        applyQueueFilters();
    } catch (error) {
        console.error("[Command Center] ESI range reload failed", error);
    }
}

function selectedEsiDateRange() {
    const value = document.getElementById("dateRangeSelect")?.value;
    return ["last_1_day", "today", "yesterday"].includes(value) ? value : "last_1_day";
}

let allQueueRows = [];
let wmTableRows = [];
let lastFilteredRows = [];
let activeSourceFilter = "all";
let activeKpiFilter = null;
let queueDisplayRows = [];
let queuePage = 1;
let queuePageSize = 10;
let classicQueueSort = { key: "", direction: "asc" };
const classicQueueSortableColumns = new Set(["created", "created_by", "status", "priority", "type", "owner", "id"]);
const classicQueueColumnLayouts = new Map();
const classicQueueColumnOrders = new Map();
let classicColumnDragActive = false;

const QUEUE_COLUMNS = [
    { key: "type", label: "Type" },
    { key: "id", label: "ID" },
    { key: "title", label: "Title / Description" },
    { key: "owner", label: "Assigned To" },
    { key: "status", label: "Status" },
    { key: "priority", label: "Priority" },
    { key: "created_by", label: "Created By" },
    { key: "created", label: "Created Date" }
];
const WORKER_NODE_COLUMNS = [
    { key: "id", label: "Worker" }, { key: "owner", label: "Type" },
    { key: "title", label: "Statistics" }, { key: "created_by", label: "Total" },
    { key: "status", label: "Status" }, { key: "priority", label: "Priority" },
    { key: "created", label: "Captured" }
];
const ONR_CACHE_COLUMNS = [
    { key: "type", label: "Tracker" }, { key: "id", label: "Version" },
    { key: "title", label: "File Name" }, { key: "owner", label: "Modified By" },
    { key: "status", label: "State" }, { key: "created_by", label: "File Metadata" },
    { key: "created", label: "Last Modified" }, { key: "age", label: "Age" }
];
const WM_TABLE_HEADERS = {
    wm_integration_failures: ["Tracker", "Transaction", "Object", "Target", "State", "Priority", "Details", "Captured"],
    wm_worker_nodes: ["Worker", "Type", "Statistics", "Total", "Status", "Priority", "Captured"],
    wm_active_wvs_jobs: ["Tracker", "Job", "Name", "Queue", "State", "Priority", "User", "Captured"],
    wm_cadadmin_checked_out: ["Tracker", "Object", "Object Name", "Location", "State", "Priority", "Metadata", "Checked Out"],
    wm_failed_esi_transactions: ["Tracker", "DCN", "Name / Description", "Distribution Target", "State", "Priority", "Failure Reason", "Started"],
    wm_pending_esi_transactions: ["Tracker", "DCN / Part", "Name / Description", "Distribution Target", "State", "Priority", "Pending Reason", "Started"],
    wm_onr_cache_age: ["Tracker", "Version", "File Name", "Modified By", "State", "File Metadata", "Last Modified", "Age"]
};
const SUPPORT_TABLE_HEADERS = ["Type", "Reference", "Subject", "Record Owner", "Direction", "Categories", "Communication By", "Communication Time"];
const hiddenQueueColumns = new Set();

// Seeded synchronously from the server-rendered preferences (see the
// window.CC_PREFS assignment at the bottom of command_center.html) so the
// very first render — status/person default filters, dropdown population —
// never races a fetch. saveCcPreferences() keeps this (and window.CC_PREFS)
// in sync after an edit, so no page reload is needed to see it take effect.
let ccPrefs = window.CC_PREFS || {};

const CC_DEFAULT_LOADING_EXPERIENCE = {
    header: "Preparing your Command Center",
    message: "Please don’t refresh this page or go back while the table is loading.",
    bullets: [
        "Start with the KPI tiles. Select a tile to focus the work queue on the items that need attention.",
        "Select a KPI tile such as Critical Incidents or Integration Failures to apply its matching queue filter.",
        "KPI tiles summarize open work across connected systems so you can spot the areas needing attention first.",
        "Use the source buttons to focus on ServiceNow, Azure DevOps, Outlook, PTC, or Windchill work.",
        "Narrow the queue quickly. Use source, status, team member, and date filters together.",
        "The Active default includes open and blocked work while excluding items classified as resolved.",
        "Use the date selector for recent work, a specific month or year, or an exact custom date range.",
        "The Team default focuses the queue on your configured support roster; choose Everyone when you need the wider view.",
        "Open records from the table. Select an ID to view the source item in a new tab.",
        "Use Download Report to export the currently filtered work queue for sharing or offline analysis.",
        "Plan work on the Team Board. Switch tabs to review Backlog, Active, Blocked, and Resolved items.",
        "On the Team Board, older Backlog, Active, and Blocked cards appear first so long-waiting work is easier to spot.",
        "Select a Team Board card to review its owner, status, priority, created date, and age without leaving the page."
    ],
    slide_groups: [
        "KPI Overview", "KPI Overview", "KPI Overview",
        "Work Queue Table", "Work Queue Table", "Work Queue Table", "Work Queue Table", "Work Queue Table", "Work Queue Table",
        "Team Board", "Team Board", "Team Board"
    ],
    slide_seconds: 12
};

function getLoadingExperience() {
    const config = { ...CC_DEFAULT_LOADING_EXPERIENCE, ...(ccPrefs.loading_experience || {}) };
    if (!Array.isArray(config.slide_groups) || config.slide_groups.length !== config.bullets.length) {
        config.slide_groups = config.bullets.map((_, index) => index < 3 ? "KPI Overview" : index < 9 ? "Work Queue Table" : "Team Board");
    }
    return config;
}

function applyLoadingExperience(config = getLoadingExperience()) {
    const heading = document.getElementById("ccLoadingHeading");
    const note = document.getElementById("ccLoadingNote");
    const slider = document.querySelector(".cc-loading-slider");
    const dots = document.querySelector(".cc-loading-dots");
    if (!heading || !note || !slider || !dots) return;
    heading.textContent = config.header;
    note.lastChild.textContent = ` ${config.message}`;
    slider.innerHTML = "";
    dots.innerHTML = "";
    config.bullets.forEach((bullet, index) => {
        const tip = document.createElement("div");
        tip.className = `cc-loading-tip${index === 0 ? " is-active" : ""}`;
        const icon = document.createElement("span");
        icon.className = "cc-loading-tip-icon";
        icon.setAttribute("aria-hidden", "true");
        icon.textContent = String(index + 1);
        const content = document.createElement("span");
        content.className = "cc-loading-tip-copy";
        const group = document.createElement("span");
        group.className = "cc-loading-tip-group";
        group.textContent = config.slide_groups[index];
        const message = document.createElement("span");
        message.textContent = bullet;
        content.append(group, message);
        tip.append(icon, content);
        slider.appendChild(tip);
        const dot = document.createElement("button");
        dot.type = "button";
        dot.setAttribute("aria-label", `Show slide ${index + 1}: ${config.slide_groups[index]}`);
        dot.addEventListener("click", event => {
            event.stopPropagation();
            showLoadingTip(index, true);
        });
        if (index === 0) dot.className = "is-active";
        dots.appendChild(dot);
    });
}

function renderLoadingExperienceForm(config = getLoadingExperience()) {
    const set = (id, value) => { const el = document.getElementById(id); if (el) el.value = value; };
    set("ccLoadingHeader", config.header);
    set("ccLoadingMessage", config.message);
    set("ccLoadingSpeed", config.slide_seconds);
    const fields = document.getElementById("ccLoadingBulletFields");
    if (fields) {
        fields.innerHTML = "";
        config.bullets.forEach((bullet, index) => {
            appendLoadingSlideField(bullet, index + 1, config.slide_groups[index]);
        });
    }
    previewLoadingExperience();
}

function appendLoadingSlideField(value = "", number = null, group = "KPI Overview") {
    const fields = document.getElementById("ccLoadingBulletFields");
    if (!fields || fields.children.length >= 20) return false;
    const row = document.createElement("div");
    row.className = "cc-loading-bullet-row";
    row.innerHTML = `<span class="cc-loading-bullet-number"></span><select class="panel-select" aria-label="Slide group"><option>KPI Overview</option><option>Work Queue Table</option><option>Team Board</option></select><textarea class="panel-input" rows="2" maxlength="500"></textarea><button class="cc-remove-slide-btn" type="button" title="Remove slide" aria-label="Remove slide">&times;</button>`;
    row.querySelector("select").value = group;
    row.querySelector("textarea").value = value;
    row.querySelector(".cc-remove-slide-btn").addEventListener("click", () => {
        if (fields.children.length === 1) {
            row.querySelector("textarea").value = "";
            row.querySelector("textarea").focus();
            return;
        }
        row.remove();
        renumberLoadingSlideFields();
    });
    fields.appendChild(row);
    renumberLoadingSlideFields();
    return true;
}

function renumberLoadingSlideFields() {
    document.querySelectorAll("#ccLoadingBulletFields .cc-loading-bullet-row").forEach((row, index) => {
        row.querySelector(".cc-loading-bullet-number").textContent = String(index + 1);
        row.querySelector("textarea").setAttribute("aria-label", `Slider bullet ${index + 1}`);
    });
}

function addLoadingSlide() {
    const status = document.getElementById("ccLoadingSaveStatus");
    if (!appendLoadingSlideField()) {
        if (status) status.textContent = "A maximum of 20 slides can be added.";
        return;
    }
    const fields = document.getElementById("ccLoadingBulletFields");
    fields.lastElementChild.querySelector("textarea").focus();
    if (status) status.textContent = "";
}

function readLoadingExperienceForm() {
    return {
        header: document.getElementById("ccLoadingHeader")?.value.trim(),
        message: document.getElementById("ccLoadingMessage")?.value.trim(),
        bullets: [...document.querySelectorAll("#ccLoadingBulletFields textarea")].map(el => el.value.trim()).filter(Boolean),
        slide_groups: [...document.querySelectorAll("#ccLoadingBulletFields .cc-loading-bullet-row")]
            .filter(row => row.querySelector("textarea").value.trim())
            .map(row => row.querySelector("select").value),
        slide_seconds: Number(document.getElementById("ccLoadingSpeed")?.value)
    };
}

function previewLoadingExperience() {
    const speed = document.getElementById("ccLoadingSpeed")?.value || 12;
    const output = document.getElementById("ccLoadingSpeedValue");
    if (output) output.textContent = `${speed} seconds`;
}

function resetLoadingExperienceForm() {
    renderLoadingExperienceForm(CC_DEFAULT_LOADING_EXPERIENCE);
    const status = document.getElementById("ccLoadingSaveStatus");
    if (status) status.textContent = "Defaults restored in the form. Select Save to apply them.";
}

async function saveLoadingExperience() {
    const status = document.getElementById("ccLoadingSaveStatus");
    const config = readLoadingExperienceForm();
    if (!config.header || !config.message || !config.bullets.length) {
        if (status) status.textContent = "Header, pinned message, and at least one bullet are required.";
        return;
    }
    try {
        const response = await fetch("/api/command-center/preferences", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ loading_experience: config })
        });
        const result = await response.json();
        if (!result.success) throw new Error(result.message || "Save failed");
        ccPrefs = result.preferences;
        window.CC_PREFS = ccPrefs;
        applyLoadingExperience();
        renderLoadingExperienceForm();
        if (status) status.textContent = "Saved. New loading sessions will use these settings.";
    } catch (error) {
        if (status) status.textContent = error.message;
    }
}

const CC_DEFAULT_ROW_CAPS = { snow: 500, azure_bug: 500, user_story: 500, ptc: 500 };
// Mirrors unified_queue_service.py's CC_DEFAULTS — used only if the server
// preferences object is somehow missing a key (fresh install race, etc.).
const CC_DEFAULT_RESOLVED_STATES = ["resolved", "closed", "cancelled", "canceled", "done", "rejected",
                                     "completed", "snow resolved", "forwarded"];
const CC_DEFAULT_BLOCKED_STATES = ["on hold", "awai", "waiting for"];
const CC_DEFAULT_BACKLOG_STATES = ["new"];
// "awai" deliberately NOT included here — it's in CC_DEFAULT_BLOCKED_STATES
// instead; see unified_queue_service.py's CC_DEFAULTS comment for why
// (this list is checked first, so including it here would short-circuit
// "Awaiting ..." mail into Active before the Blocked check ever runs).
const CC_DEFAULT_ACTIVE_STATES_BY_SOURCE = {
    SNOW: [], ADO: [], PTC: [], Outlook: ["action required"], Windchill: []
};

function parseCommaList(text) {
    return String(text || "")
        .split(",")
        .map(s => s.trim().toLowerCase())
        .filter(Boolean);
}

// Mirrors unified_queue_service.py's ACTIVE_STATES_SOURCES — the 5 sources
// the Work Queue/Team Board deal with. Field ids follow "ccPrefActive_<source>".
const ACTIVE_STATES_SOURCES = ["SNOW", "ADO", "PTC", "Outlook", "Windchill"];
const CC_DASHBOARD_TRACKERS = {
    incident: "ServiceNow Incidents", azure_bug: "Azure Bugs", user_story: "Azure User Stories",
    support: "Support Emails", failure: "Integration Failures", ptc: "PTC Cases"
};
const CC_DASHBOARD_DEFAULTS = {
    incident: "All available data", azure_bug: "All available data", user_story: "All available data",
    support: "All available data", failure: "KPI: last 7 days; mini cards: all available data", ptc: "All available data"
};

function renderCcDashboardRanges() {
    const el = document.getElementById("ccDashboardRangeRows");
    if (!el) return;
    const ranges = ccPrefs.dashboard_data_ranges || {};
    const defaultRows = Object.entries(CC_DASHBOARD_TRACKERS).map(([key, label]) => `
        <div style="display:flex;justify-content:space-between;gap:16px;padding:7px 0;border-bottom:1px solid #e5e7eb;">
            <strong style="font-size:12px;">${label}</strong><span class="settings-hint" style="margin:0;text-align:right;">${CC_DASHBOARD_DEFAULTS[key]}</span>
        </div>`).join("");
    const manualRows = Object.entries(CC_DASHBOARD_TRACKERS).map(([key, label]) => {
        const value = ranges[key] || {};
        const manual = value.mode === "manual";
        return `<div class="settings-subgroup cc-dashboard-range-row" data-tracker="${key}" style="border:1px solid #e5e7eb;border-radius:8px;padding:10px;margin-bottom:8px;">
            <label class="settings-sublabel" style="display:flex;align-items:center;gap:7px;">
                <input type="checkbox" class="cc-range-manual" ${manual ? "checked" : ""} onchange="ccToggleRangeMode(this)"> Use manual range for ${label}
            </label>
            <div class="cc-default-range-label settings-hint" style="margin:6px 0 0;${manual ? "display:none;" : ""}">Default: ${CC_DASHBOARD_DEFAULTS[key]}</div>
            <div class="cc-manual-range-fields" style="display:${manual ? "grid" : "none"};grid-template-columns:1fr 1fr;gap:8px;margin-top:8px;">
                <label class="settings-hint" style="margin:0;">KPI days<input type="number" class="settings-input cc-kpi-days" min="0" max="3650" value="${value.kpi_days ?? (key === "failure" ? 7 : 0)}" ${!manual ? "disabled" : ""}></label>
                <label class="settings-hint" style="margin:0;">Mini-card days<input type="number" class="settings-input cc-mini-days" min="0" max="3650" value="${value.mini_card_days ?? 0}" ${!manual ? "disabled" : ""}></label>
            </div>
        </div>`;
    }).join("");
    el.innerHTML = `<section class="settings-group" style="border:1px solid #dbeafe;border-radius:9px;padding:12px;background:#f8fbff;">
        <h4 style="margin:0 0 5px;">Default ranges</h4>
        <span class="settings-hint">These values reproduce the current dashboard behavior.</span>${defaultRows}
        </section>
        <section class="settings-group" style="margin-top:14px;">
        <h4 style="margin:0 0 5px;">Manual overrides</h4>
        <span class="settings-hint">Enable only the trackers you want to override. Enter 0 for all available data.</span>${manualRows}
        </section>`;
}

function ccToggleRangeMode(checkbox) {
    const row = checkbox.closest(".cc-dashboard-range-row");
    row.querySelector(".cc-default-range-label").style.display = checkbox.checked ? "none" : "";
    row.querySelector(".cc-manual-range-fields").style.display = checkbox.checked ? "grid" : "none";
    row.querySelectorAll("input[type=number]").forEach(input => { input.disabled = !checkbox.checked; });
}

function collectCcDashboardRanges() {
    const result = {};
    for (const row of document.querySelectorAll(".cc-dashboard-range-row")) {
        const kpi_days = Number(row.querySelector(".cc-kpi-days").value);
        const mini_card_days = Number(row.querySelector(".cc-mini-days").value);
        if (![kpi_days, mini_card_days].every(v => Number.isInteger(v) && v >= 0 && v <= 3650)) return null;
        result[row.dataset.tracker] = { mode: row.querySelector(".cc-range-manual").checked ? "manual" : "default", kpi_days, mini_card_days };
    }
    return result;
}

function renderCcPreferencesUI() {
    const caps = ccPrefs.row_caps || CC_DEFAULT_ROW_CAPS;
    const set = (id, val) => { const el = document.getElementById(id); if (el) el.value = val; };

    set("ccPrefSnowRowCap", caps.snow ?? 500);
    set("ccPrefAzureBugRowCap", caps.azure_bug ?? 500);
    set("ccPrefUserStoryRowCap", caps.user_story ?? 500);
    set("ccPrefPtcRowCap", caps.ptc ?? 500);
    set("ccPrefTeamMembers", (ccPrefs.team_members || []).join(", "));

    const activeBySource = ccPrefs.active_states_by_source || CC_DEFAULT_ACTIVE_STATES_BY_SOURCE;
    ACTIVE_STATES_SOURCES.forEach(src => {
        set(`ccPrefActive_${src}`, (activeBySource[src] || []).join(", "));
    });

    set("ccPrefResolvedStates", (ccPrefs.resolved_states || CC_DEFAULT_RESOLVED_STATES).join(", "));
    set("ccPrefBlockedStates", (ccPrefs.blocked_states || CC_DEFAULT_BLOCKED_STATES).join(", "));
    set("ccPrefBacklogStates", (ccPrefs.backlog_states || CC_DEFAULT_BACKLOG_STATES).join(", "));
    set("ccPrefResolvedLookbackDays", ccPrefs.resolved_lookback_days ?? 90);
    renderCcDashboardRanges();
    applyLoadingExperience();
    renderLoadingExperienceForm();
}

// Saves every Data Limits field at once (row caps for all four trackers,
// team roster, status-word classification, Team Board lookback), then
// refreshes both the Work Queue and Team Board so the change is reflected
// immediately instead of only on next page load.
async function saveCcPreferences() {
    const status = document.getElementById("ccPrefSaveStatus");
    const num = (id) => Number(document.getElementById(id)?.value);

    const rowCapIds = {
        snow: "ccPrefSnowRowCap",
        azure_bug: "ccPrefAzureBugRowCap",
        user_story: "ccPrefUserStoryRowCap",
        ptc: "ccPrefPtcRowCap",
    };
    const row_caps = {};
    for (const [key, id] of Object.entries(rowCapIds)) {
        const v = num(id);
        if (!Number.isFinite(v) || v < 0) {
            if (status) status.textContent = "Row limits must be 0 or a positive number.";
            return;
        }
        row_caps[key] = v;
    }

    const team_members = parseCommaList(document.getElementById("ccPrefTeamMembers")?.value);
    if (!team_members.length) {
        if (status) status.textContent = "Team Roster can't be empty — the queue would return nothing.";
        return;
    }

    const resolved_lookback_days = num("ccPrefResolvedLookbackDays");
    if (!Number.isFinite(resolved_lookback_days) || resolved_lookback_days < 0) {
        if (status) status.textContent = "Resolved Lookback must be 0 or a positive number.";
        return;
    }
    const dashboard_data_ranges = collectCcDashboardRanges();
    if (!dashboard_data_ranges) { if (status) status.textContent = "Dashboard ranges must be whole numbers from 0 to 3650."; return; }

    const active_states_by_source = {};
    ACTIVE_STATES_SOURCES.forEach(src => {
        active_states_by_source[src] = parseCommaList(document.getElementById(`ccPrefActive_${src}`)?.value);
    });

    const payload = {
        row_caps,
        team_members,
        active_states_by_source,
        resolved_states: parseCommaList(document.getElementById("ccPrefResolvedStates")?.value),
        blocked_states: parseCommaList(document.getElementById("ccPrefBlockedStates")?.value),
        backlog_states: parseCommaList(document.getElementById("ccPrefBacklogStates")?.value),
        resolved_lookback_days,
        dashboard_data_ranges,
    };

    try {
        const r = await fetch("/api/command-center/preferences", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });
        const j = await r.json();
        if (j.success) {
            ccPrefs = j.preferences;
            window.CC_PREFS = ccPrefs;
            renderCcPreferencesUI();
            if (status) status.textContent = "Saved — reloading queue and board…";
            await Promise.all([loadSummary(), loadWorkQueue(), loadTeamBoard()]);
            if (status) status.textContent = "Saved.";
        } else if (status) {
            status.textContent = j.message || "Save failed.";
        }
    } catch (e) {
        console.error("[Preferences] save failed", e);
        if (status) status.textContent = "Save failed.";
    }
}

// Mirrors get_critical_incident_count() in command_center_service.py —
// exact (not substring) match against the lower-cased priority string.
function isCriticalPriority(priority) {
    const p = String(priority || "").toLowerCase();
    return ["1", "critical", "high", "sev1", "p1"].includes(p);
}

// Mirrors workload_service.py's _bucket()/_support_mail_bucket() exactly —
// same 4-way Backlog/Active/Blocked/Resolved classification the Team
// Board uses, driven by the same active_states_by_source/resolved_states/
// blocked_states/backlog_states config, so the two views can't drift out
// of sync the way they used to (Outlook had its own hardcoded
// OUTLOOK_ACTIVE_KEYWORDS here, separate from the Board's rule, and it
// only ever recognized "action required"/"awai" as active — "Duplicate"
// or uncategorized mail silently vanished from the default view instead
// of showing up as the untriaged work it actually is).
function computeQueueBucket(row) {
    const s = String(row.status || "").toLowerCase();
    const resolved = ccPrefs.resolved_states || CC_DEFAULT_RESOLVED_STATES;
    const blocked = ccPrefs.blocked_states || CC_DEFAULT_BLOCKED_STATES;
    const backlog = ccPrefs.backlog_states || CC_DEFAULT_BACKLOG_STATES;
    const bySource = ccPrefs.active_states_by_source || CC_DEFAULT_ACTIVE_STATES_BY_SOURCE;
    const activeWords = bySource[row.source] || [];

    if (row.type === "Support Mail") {
        // Substring-matched against the whole Categories bag-string —
        // an exact match against the raw field would be a no-op, since
        // it's a comma-separated bag of tags, not one clean status word.
        if (activeWords.some(kw => s.includes(kw))) return "Active";
        if (blocked.some(kw => s.includes(kw))) return "Blocked";
        if (resolved.some(kw => s.includes(kw))) return "Resolved";
        return "Backlog";
    }

    if (row.type === "Integration Failure") {
        if (activeWords.length && activeWords.some(kw => s.includes(kw))) return "Active";
        return "Backlog";
    }

    // Trackers (SNOW/ADO/PTC): active override first (empty by default —
    // no-op unless configured), then the original exact-match rule.
    if (activeWords.length && activeWords.some(kw => s.includes(kw))) return "Active";
    if (resolved.includes(s)) return "Resolved";
    if (blocked.includes(s)) return "Blocked";
    if (backlog.includes(s)) return "Backlog";
    return "Active";
}

// The Work Queue table's "Active (default)" filter is binary — "still
// open work" vs. "done" — so Active AND Blocked (both genuinely
// unresolved, just one is waiting on someone else) count as active here;
// only Resolved is excluded. The Team Board keeps the full 4-way split via
// computeQueueBucket() directly.
function isActiveStatus(row) {
    return computeQueueBucket(row) !== "Resolved";
}

// SNOW rows only carry a meaningful "created by" via their assignee (the
// loader leaves Created By blank for that source); everywhere else the
// creator/reporter field is what's actually populated.
function personFieldFor(row) {
    return row.source === "SNOW" ? row.owner : row.created_by;
}

function matchesTrackedTeam(value) {
    const v = String(value || "").toLowerCase();
    return (ccPrefs.team_members || []).some(name => v.includes(name));
}

// Each test mirrors the EXACT default-view function in
// operations_center/module/ops_center_service.py that produces the
// matching KPI number (_default_incident/_default_azure/_default_support/
// _default_ptc) — not the generic "not closed" active check, which uses a
// different (broader) status set and would undercount/overcount relative
// to the tile.
const KPI_FILTERS = {
    open_incidents:     { label: "Open Incidents",     test: row => row.source === "SNOW" && row.type === "Incident" && isActiveStatus(row) },
    critical_incidents: { label: "Critical Incidents", test: row => row.source === "SNOW" && row.type === "Incident" && isActiveStatus(row) && isCriticalPriority(row.priority) },
    azure_bugs:          { label: "Azure Bugs",          test: row => row.source === "ADO" && row.type === "Bug" && isActiveStatus(row) },
    user_stories:        { label: "User Stories",        test: row => row.source === "ADO" && row.type === "User Story" && isActiveStatus(row) },
    support_emails:      { label: "Support Emails",      test: row => row.source === "Outlook" && String(row.status || "").toLowerCase().includes("action required") },
    integration_failures:{ label: "Integration Failures", dateRange: "last_7_days", test: row => row.source === "Windchill" && row.type === "Integration Failure" },
    ptc_cases:            { label: "PTC Cases",            test: row => row.source === "PTC" && row.type === "Case" && isActiveStatus(row) },
    wm_integration_failures:    { label: "WM Integration Failures", dateRange: "last_7_days", test: row => row.wm_kpi === "wm_integration_failures" },
    wm_active_wvs_jobs:         { label: "Active WVS Jobs",           test: row => row.wm_kpi === "wm_active_wvs_jobs" },
    wm_worker_nodes:            { label: "Worker Nodes",              test: row => row.wm_kpi === "wm_worker_nodes" },
    wm_cadadmin_checked_out:    { label: "Cadadmin Checked Out",      test: row => row.wm_kpi === "wm_cadadmin_checked_out" },
    wm_failed_esi_transactions: { label: "Failed ESI Transaction", dateRange: "last_1_day", test: row => row.wm_kpi === "wm_failed_esi_transactions" },
    wm_pending_esi_transactions:{ label: "Pending ESI Transaction", dateRange: "last_1_day", test: row => row.wm_kpi === "wm_pending_esi_transactions" },
    wm_onr_cache_age:            { label: "ONR Doc Cache Update",      test: row => row.wm_kpi === "wm_onr_cache_age" }
};

function setKpiFilter(key) {
    activeKpiFilter = activeKpiFilter === key ? null : key;

    document.querySelectorAll(".cc-kpi-tile[data-kpi]").forEach(tile => {
        tile.classList.toggle("kpi-active", tile.dataset.kpi === activeKpiFilter);
    });

    // A KPI's test() already encodes the exact status/ownership criteria
    // behind its number (see KPI_FILTERS above) — applyQueueFilters()
    // bypasses the generic status/person dropdowns entirely while a KPI is
    // active so they can't double-filter and silently undercount relative
    // to the tile. Setting them to the Active/Team default here is purely
    // cosmetic, matching what the KPI's own filtering represents.
    activeSourceFilter = "all";
    document.querySelectorAll("#sourceFilterBtns .cc-filter-btn").forEach(btn => {
        btn.classList.toggle("active", btn.dataset.source === "all");
    });
    refreshStatusOptions();
    document.getElementById("statusFilterSelect").value = "__active__";
    document.getElementById("personFilterSelect").value = "__team__";
    document.getElementById("dateRangeSelect").value = KPI_FILTERS[key]?.dateRange || "all";
    document.getElementById("monthPicker").style.display = "none";
    document.getElementById("yearPicker").style.display = "none";
    document.getElementById("fromDatePicker").style.display = "none";
    document.getElementById("toDatePicker").style.display = "none";
    document.getElementById("customRangeSep").style.display = "none";

    applyQueueFilters();
    if (key === "wm_failed_esi_transactions" || key === "wm_pending_esi_transactions") {
        reloadEsiData();
    }
}

function initKpiFilterTiles() {
    document.querySelectorAll(".cc-kpi-tile[data-kpi]").forEach(tile => {
        tile.addEventListener("click", () => {
            if (tile.dataset.kpi === "wm_active_wvs_jobs") {
                openWvsJobsModal();
                return;
            }
            setKpiFilter(tile.dataset.kpi);
        });
    });
}

const MONTH_ABBR = {
    jan: 0, feb: 1, mar: 2, apr: 3, may: 4, jun: 5,
    jul: 6, aug: 7, sep: 8, oct: 9, nov: 10, dec: 11
};

// Row "created" values arrive in three shapes depending on source:
//   "14-May-2026"           (SNOW / Azure / PTC — format_tracker_date)
//   "2026-05-14"            (Azure / PTC raw_created_date)
//   "2026-08-03 14:22:10"   (Outlook Date Received)
// new Date() doesn't reliably parse the first form across browsers, so
// each is matched and parsed explicitly.
function parseMixedDate(val) {
    if (!val) return null;

    let m = /^(\d{1,2})-([A-Za-z]{3})-(\d{4})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?$/.exec(val);
    if (m) {
        const mon = MONTH_ABBR[m[2].toLowerCase()];
        if (mon === undefined) return null;
        return new Date(Number(m[3]), mon, Number(m[1]), Number(m[4] || 0), Number(m[5] || 0), Number(m[6] || 0));
    }

    m = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?/.exec(val);
    if (m) {
        return new Date(
            Number(m[1]), Number(m[2]) - 1, Number(m[3]),
            Number(m[4] || 0), Number(m[5] || 0), Number(m[6] || 0)
        );
    }

    const d = new Date(val);
    return isNaN(d.getTime()) ? null : d;
}

const MONTH_ABBR_BY_INDEX = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];

// Display-only formatting for the Work Queue table's Created Date column —
// normalizes every source's `created` value to "DD-Mon-YYYY" so a longer
// raw shape (e.g. Windchill's full "YYYY-MM-DD HH:MM:SS", kept full-
// precision on the data side because it also feeds the Team Board's
// override key — see unified_queue_service.py's comment) doesn't overflow
// a column sized for the short SNOW/Azure/PTC/Outlook convention. Sorting,
// date-range filtering, and age all still operate on the raw `row.created`
// value via parseMixedDate() — only the rendered text changes here.
function formatQueueDate(val) {
    const d = parseMixedDate(val);
    if (!d) return val || "";
    const day = String(d.getDate()).padStart(2, "0");
    return `${day}-${MONTH_ABBR_BY_INDEX[d.getMonth()]}-${d.getFullYear()}`;
}

function resolveDateRange() {
    const preset = document.getElementById("dateRangeSelect").value;
    if (preset === "all") return null;

    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const throughEndOfDay = d => {
        const end = new Date(d);
        end.setHours(23, 59, 59, 999);
        return end;
    };

    if (preset === "today") return [today, throughEndOfDay(today)];
    if (preset === "yesterday") {
        const yesterday = new Date(today);
        yesterday.setDate(yesterday.getDate() - 1);
        return [yesterday, throughEndOfDay(yesterday)];
    }
    if (preset === "last_1_day") {
        const from = new Date(today);
        from.setDate(from.getDate() - 1);
        return [from, throughEndOfDay(today)];
    }

    if (preset === "last_7_days") {
        const from = new Date(today);
        from.setDate(from.getDate() - 7);
        return [from, throughEndOfDay(today)];
    }
    if (preset === "last_30_days") {
        const from = new Date(today);
        from.setDate(from.getDate() - 30);
        return [from, throughEndOfDay(today)];
    }
    if (preset === "last_month") {
        const firstThisMonth = new Date(today.getFullYear(), today.getMonth(), 1);
        const lastPrevMonth = new Date(firstThisMonth);
        lastPrevMonth.setDate(0);
        const firstPrevMonth = new Date(lastPrevMonth.getFullYear(), lastPrevMonth.getMonth(), 1);
        return [firstPrevMonth, throughEndOfDay(lastPrevMonth)];
    }
    if (preset === "last_3_months") {
        const from = new Date(today);
        from.setMonth(from.getMonth() - 3);
        return [from, throughEndOfDay(today)];
    }
    if (preset === "last_year") {
        const from = new Date(today);
        from.setFullYear(from.getFullYear() - 1);
        return [from, throughEndOfDay(today)];
    }
    if (preset === "month") {
        const val = document.getElementById("monthPicker").value; // "YYYY-MM"
        if (!val) return null;
        const [y, mo] = val.split("-").map(Number);
        return [new Date(y, mo - 1, 1), throughEndOfDay(new Date(y, mo, 0))];
    }
    if (preset === "year") {
        const val = document.getElementById("yearPicker").value;
        if (!val) return null;
        const y = Number(val);
        return [new Date(y, 0, 1), throughEndOfDay(new Date(y, 11, 31))];
    }
    if (preset === "custom") {
        const fromVal = document.getElementById("fromDatePicker").value;
        const toVal = document.getElementById("toDatePicker").value;
        if (!fromVal || !toVal) return null;
        return [new Date(fromVal), throughEndOfDay(new Date(toVal))];
    }
    return null;
}

function populateFilterOptions(rows) {
    const sourceGroup = document.getElementById("sourceFilterBtns");
    const sources = [...new Set(rows.map(r => r.source))].sort();
    sources.forEach(src => {
        const btn = document.createElement("button");
        btn.className = "cc-filter-btn";
        btn.dataset.source = src;
        btn.textContent = src;
        btn.onclick = () => setSourceFilter(src);
        sourceGroup.appendChild(btn);
    });

    const personSelect = document.getElementById("personFilterSelect");
    (ccPrefs.team_members || []).forEach(name => {
        const opt = document.createElement("option");
        opt.value = name;
        opt.textContent = name.charAt(0).toUpperCase() + name.slice(1);
        personSelect.appendChild(opt);
    });

    refreshStatusOptions();
}

// Status options are scoped to the active source filter — e.g. selecting
// "SNOW" only lists statuses that actually occur on SNOW rows, not the
// full cross-source list (Outlook's "Action Required" has no business
// showing up while filtering PTC cases).
function refreshStatusOptions() {
    const statusSelect = document.getElementById("statusFilterSelect");
    const currentVal = statusSelect.value;

    const scoped = rowsForSourceFilter();

    const statuses = [...new Set(scoped.map(r => r.status).filter(Boolean))].sort();

    statusSelect.innerHTML = "";

    const activeOpt = document.createElement("option");
    activeOpt.value = "__active__";
    activeOpt.textContent = "Active (default)";
    statusSelect.appendChild(activeOpt);

    const allOpt = document.createElement("option");
    allOpt.value = "all";
    allOpt.textContent = "All Statuses";
    statusSelect.appendChild(allOpt);

    statuses.forEach(st => {
        const opt = document.createElement("option");
        opt.value = st;
        opt.textContent = st;
        statusSelect.appendChild(opt);
    });

    // Preserve the current selection only if it's still valid for this
    // source; otherwise fall back to the default "Active" view rather than
    // silently keeping a filter that can no longer match anything or
    // dropping to the unfiltered (including closed) list.
    statusSelect.value =
        currentVal === "__active__" || currentVal === "all" || statuses.includes(currentVal)
            ? currentVal
            : "__active__";
}

function clearKpiFilter() {
    if (!activeKpiFilter) return;
    activeKpiFilter = null;
    document.querySelectorAll(".cc-kpi-tile[data-kpi]").forEach(tile => {
        tile.classList.remove("kpi-active");
    });
}

function rowsForSourceFilter() {
    if (activeSourceFilter === "all") return allQueueRows;
    if (activeSourceFilter === "Windchill") {
        return allQueueRows.filter(row => row.source === "Windchill").concat(
            wmTableRows.filter(row => row.wm_kpi === "wm_integration_failures")
        );
    }
    return allQueueRows.filter(row => row.source === activeSourceFilter);
}

function setSourceFilter(source) {
    clearKpiFilter();
    activeSourceFilter = source;
    document.querySelectorAll("#sourceFilterBtns .cc-filter-btn").forEach(btn => {
        btn.classList.toggle("active", btn.dataset.source === source);
    });
    // Every source tab opens on the Active/Team default, not whatever
    // status/person selection happened to be left over from browsing a
    // different source.
    refreshStatusOptions();
    document.getElementById("statusFilterSelect").value = "__active__";
    document.getElementById("personFilterSelect").value = "__team__";
    document.getElementById("dateRangeSelect").value =
        source === "Windchill" ? "last_7_days" : "all";
    applyQueueFilters();
}

function applyQueueFilters() {
    const statusFilter = document.getElementById("statusFilterSelect").value;
    const personFilter = document.getElementById("personFilterSelect").value;
    const range = resolveDateRange();
    const kpiTest = activeKpiFilter ? KPI_FILTERS[activeKpiFilter].test : null;
    const isWmKpi = Boolean(activeKpiFilter && activeKpiFilter.startsWith("wm_"));
    const candidateRows = isWmKpi ? wmTableRows : rowsForSourceFilter();

    const filtered = candidateRows.filter(row => {
        if (kpiTest) {
            // The KPI's own test() is already the exact, precise criteria
            // behind its number — running the generic status/person/source
            // filters on top would double-filter (e.g. Azure's 2-status
            // exclusion plus the generic 4-status one) and undercount
            // relative to the tile, so skip them entirely while a KPI lens
            // is active. Date range still stacks — "Open Incidents from
            // the last 30 days" is a reasonable combination.
            if (!kpiTest(row)) return false;
        } else {
            if (activeSourceFilter !== "all" && activeSourceFilter !== "Windchill" && row.source !== activeSourceFilter) return false;
            if (activeSourceFilter === "Windchill"
                && row.source !== "Windchill"
                && row.wm_kpi !== "wm_integration_failures") return false;

            if (statusFilter === "__active__") {
                if (!isActiveStatus(row)) return false;
            } else if (statusFilter !== "all" && row.status !== statusFilter) {
                return false;
            }

            // Windchill rows (PROD integration failures) aren't "owned" by a
            // team member the way SNOW/Azure/PTC items are — created_by is
            // always blank (see unified_queue_service.py) — so the person
            // filter is a no-op for this source, same reasoning as WM's
            // worker/job data being everyone's concern rather than one
            // person's. Without this, "Team (default)" (the default view)
            // silently hid every Windchill row, since an empty string never
            // matches a team member's name.
            if (row.source !== "Windchill" && row.wm_kpi !== "wm_integration_failures") {
                if (personFilter === "__team__") {
                    if (!matchesTrackedTeam(personFieldFor(row))) return false;
                } else if (personFilter !== "all") {
                    if (!String(personFieldFor(row) || "").toLowerCase().includes(personFilter)) return false;
                }
            }
        }

        if (range) {
            const d = parseMixedDate(row.created);
            if (!d || d < range[0] || d > range[1]) return false;
        }
        return true;
    }).map((row, index) => ({ row, index }))
      .sort((a, b) => {
          const aDate = parseMixedDate(a.row.created);
          const bDate = parseMixedDate(b.row.created);
          const aTime = aDate ? aDate.getTime() : Number.NEGATIVE_INFINITY;
          const bTime = bDate ? bDate.getTime() : Number.NEGATIVE_INFINITY;
          return bTime - aTime || a.index - b.index;
      })
      .map(entry => entry.row);

    renderQueueRows(filtered);
    lastFilteredRows = filtered;

    // Denominator is scoped to the active source — "15 of 1335" while
    // looking at just ADO (82 rows total) reads as a bug, not a filter.
    const sourceScopedTotal = activeKpiFilter
        ? candidateRows.filter(kpiTest).length
        : activeSourceFilter === "all"
            ? allQueueRows.length
            : rowsForSourceFilter().length;

    const sourceLabels = { ADO: "Azure", Outlook: "Support Emails", SNOW: "Incidents", PTC: "PTC Cases", Windchill: "Windchill" };
    const contextLabel = activeKpiFilter
        ? KPI_FILTERS[activeKpiFilter].label
        : (sourceLabels[activeSourceFilter] || "All Sources");
    const kpiLabel = contextLabel ? ` — ${contextLabel}` : "";
    const resultCountEl = document.getElementById("ccQueueResultCount");
    if (resultCountEl) resultCountEl.textContent = `${filtered.length} of ${sourceScopedTotal} rows${kpiLabel}`;
}

// Downloads exactly what's currently on screen — the server only formats
// the rows it's handed, it never re-derives the filter itself, so the
// report always matches whatever active/team/date/KPI filter is applied.
async function downloadQueueReport() {
    const btn = document.getElementById("ccQueueExportButton") || document.getElementById("downloadReportBtn");
    if (btn) btn.disabled = true;
    try {
        const response = await fetch("/api/command-center/export-report", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(lastFilteredRows)
        });
        if (!response.ok) throw new Error(`Export failed (${response.status})`);

        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `command_center_work_queue_${new Date().toISOString().slice(0, 10)}.xlsx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
    } catch (e) {
        console.error("Download report failed:", e);
        alert("Could not generate the report: " + e.message);
    } finally {
        if (btn) btn.disabled = false;
    }
}

const WINDCHILL_HOME_URL = "https://vcewindchill.got.volvo.net/Windchill";
const WINDCHILL_NUMBER_RE = /\b(?:\d{5,9}WC|\d{6,9}(?:_[A-Z0-9-]+)*\.(?:CATPART|CATPRODUCT|CATDRAWING|PRT|ASM|DRW)|\d{7,9})\b/gi;

function openCommandCenterWindchillNumber(number) {
    if (navigator.clipboard?.writeText) {
        navigator.clipboard.writeText(number).catch(() => {});
    }
    window.open(WINDCHILL_HOME_URL, "_blank", "noopener");
}

function appendWindchillNumberLinks(cell, value) {
    const text = String(value || "");
    let cursor = 0;
    WINDCHILL_NUMBER_RE.lastIndex = 0;
    for (const match of text.matchAll(WINDCHILL_NUMBER_RE)) {
        cell.appendChild(document.createTextNode(text.slice(cursor, match.index)));
        const link = document.createElement("a");
        link.href = WINDCHILL_HOME_URL;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.className = "cc-id-link cc-windchill-link";
        link.textContent = match[0];
        link.title = `${match[0]} — open Windchill (number is copied for search)`;
        link.addEventListener("click", event => {
            event.preventDefault();
            openCommandCenterWindchillNumber(match[0]);
        });
        cell.appendChild(link);
        cursor = match.index + match[0].length;
    }
    cell.appendChild(document.createTextNode(text.slice(cursor)));
}

function renderQueueRows(rows) {

    // The opt-in Modern Command Center owns its table presentation while
    // reusing this controller's exact filtered row set. Classic keeps the
    // original renderer below unchanged.
    if (document.body.classList.contains("cc-new-look-page")
        && typeof window.renderModernQueueRows === "function") {
        window.renderModernQueueRows(rows);
        return;
    }

    queueDisplayRows = Array.isArray(rows) ? rows : [];
    queuePage = 1;
    renderQueuePage();
}

function renderQueuePage() {
    const rows = sortedClassicQueueRows(queueDisplayRows);
    const pageCount = Math.max(1, Math.ceil(rows.length / queuePageSize));
    queuePage = Math.min(Math.max(1, queuePage), pageCount);
    const start = (queuePage - 1) * queuePageSize;
    const visibleRows = rows.slice(start, start + queuePageSize);
    const wmView = Boolean(activeKpiFilter && activeKpiFilter.startsWith("wm_"));
    const supportView = activeKpiFilter === "support_emails" || activeSourceFilter === "Outlook";
    const workerView = activeKpiFilter === "wm_worker_nodes";
    const tableColumns = activeQueueColumnDefinitions();
    document.getElementById("workQueue")?.classList.toggle("cc-support-table-view", supportView);
    document.getElementById("workQueue")?.classList.toggle("cc-worker-table-view", workerView);
    document.getElementById("workQueue")?.classList.toggle("cc-onr-table-view", activeKpiFilter === "wm_onr_cache_age");
    applyClassicQueueColumnLayout(tableColumns);
    const windchillNumberView = wmView || activeSourceFilter === "Windchill";
    document.querySelectorAll("#workQueue thead th").forEach((th, index) => {
        th.textContent = tableColumns[index]?.label || "";
        th.hidden = index >= tableColumns.length;
    });

    const tbody =
        document.querySelector(
            "#workQueue tbody"
        );

    tbody.innerHTML = "";

    // Every filter/card selection starts at the newest row. Reusing the
    // wrapper's previous scrollTop made a newly selected table appear to
    // open halfway through its results.
    const wrapper = document.querySelector("#workQueue").closest(".table-wrapper");
    if (wrapper) wrapper.scrollTop = 0;

    visibleRows.forEach(row => {

        const tr = document.createElement("tr");
        tr.className = "cc-queue-row";
        tr.dataset.source = row.source || "";
        tr.dataset.type = row.type || "";
        tr.dataset.kpi = row.wm_kpi || "";
        tr.tabIndex = 0;
        tr.setAttribute("role", "button");
        tr.setAttribute("aria-label", `View details for ${row.id || row.title || "this item"}`);
        tr.addEventListener("click", event => {
            if (!event.target.closest("a,button,input,select")) openQueueDetailModal(row);
        });
        tr.addEventListener("keydown", event => {
            if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                openQueueDetailModal(row);
            }
        });

        tableColumns.forEach(({ key }) => {
            const td = document.createElement("td");
            td.dataset.column = key;
            td.classList.toggle("cc-column-hidden", hiddenQueueColumns.has(key));

            if (key === "type") {
                const badge = document.createElement("span");
                badge.className = "cc-type-badge";
                badge.dataset.source = row.source || "";
                badge.dataset.kpi = row.wm_kpi || "";
                badge.textContent = queueTypeShort(row);
                td.appendChild(badge);
            } else if (row.wm_kpi === "wm_worker_nodes" && key === "title") {
                const stats = document.createElement("span");
                stats.className = "cc-worker-stats";
                const success = document.createElement("span");
                success.className = "cc-worker-count cc-worker-count-success";
                success.textContent = `${row.worker_success || 0} Successful`;
                success.title = `${row.worker_success || 0} successful jobs`;
                stats.append(success);
                if (Number(row.worker_failed || 0) > 0) {
                    const failed = document.createElement("span");
                    failed.className = "cc-worker-count cc-worker-count-failed";
                    failed.textContent = `${row.worker_failed} Failed`;
                    failed.title = `${row.worker_failed} failed jobs`;
                    stats.append(failed);
                }
                td.appendChild(stats);
            } else if (row.wm_kpi === "wm_worker_nodes" && key === "priority") {
                const priority = String(row.priority || "").trim();
                if (priority) {
                    const badge = document.createElement("span");
                    badge.className = `cc-worker-priority cc-worker-priority-${priority.toLowerCase()}`;
                    badge.textContent = priority;
                    badge.title = `${Number(row.worker_failure_rate || 0).toFixed(2)}% failed`;
                    td.appendChild(badge);
                }
            } else if (row.source === "Outlook" && key === "status") {
                const direction = String(row.communication_direction || "Received").trim();
                const state = String(row.communication_state || "received-action");
                const badge = document.createElement("span");
                badge.className = `cc-mail-direction cc-mail-direction-${state}`;
                badge.textContent = state === "received-information" ? "Info Recv." : direction === "Received" ? "Recv." : direction;
                badge.title = direction === "Sent" ? "Reply sent by L2" : "Message received by L2";
                td.appendChild(badge);
            } else if (row.source === "Outlook" && key === "priority") {
                td.classList.add("cc-mail-categories-cell");
                const categories = Array.isArray(row.categories) ? row.categories : String(row.status || "").split(/[,;]/).map(value => value.trim()).filter(Boolean);
                const wrap = document.createElement("span");
                wrap.className = "cc-mail-categories";
                categories.forEach(category => {
                    const badge = document.createElement("span");
                    badge.className = "cc-mail-category";
                    badge.dataset.category = category.toLowerCase();
                    badge.textContent = supportCategoryShort(category);
                    badge.title = category;
                    wrap.appendChild(badge);
                });
                td.appendChild(wrap);
            } else if (key === "status" || key === "priority") {
                const value = String(row[key] || "").trim();
                if (value && !["-", "\u2014"].includes(value)) {
                    const badge = document.createElement("span");
                    badge.className = `cc-value-badge cc-value-badge-${key}`;
                    badge.textContent = value;
                    badge.dataset.value = value.toLowerCase();
                    td.appendChild(badge);
                }
            } else if (key === "owner" && row.wm_kpi === "wm_worker_nodes") {
                const value = String(row.owner || "").trim();
                if (value) {
                    const badge = document.createElement("span");
                    badge.className = "cc-worker-queue-badge";
                    badge.dataset.queue = value;
                    badge.textContent = value;
                    td.appendChild(badge);
                }
            } else if (key === "id" && row.url) {
                const a = document.createElement("a");
                a.className = "cc-id-link";
                a.href = row.url;
                a.target = "_blank";
                a.rel = "noopener noreferrer";
                a.textContent = row.id;
                td.appendChild(a);
                if (row.archive_url) {
                    const archive = document.createElement("a");
                    archive.className = "cc-archive-retry";
                    archive.href = row.archive_url;
                    archive.target = "_blank";
                    archive.rel = "noopener noreferrer";
                    archive.title = "Active record not found? Try archived incident";
                    archive.setAttribute("aria-label", "Try archived incident");
                    archive.innerHTML = '<span class="common-archive-icon" aria-hidden="true"></span>';
                    td.appendChild(archive);
                }
            } else if ((key === "id" || key === "title") && windchillNumberView) {
                appendWindchillNumberLinks(td, row[key]);
            } else if (key === "created") {
                td.textContent = row.wm_kpi === "wm_onr_cache_age" ? (row.onr_last_modified_display || row.created || "") :
                    row.wm_kpi === "wm_worker_nodes" ? (row.worker_captured_display || row.created || "") :
                    row.source === "Outlook" ? (row.communication_timestamp || row.created || "") : formatQueueDate(row.created);
            } else {
                td.textContent = row[key];
            }

            td.title = row[key] || "";
            tr.appendChild(td);
        });

        tbody.appendChild(tr);
    });

    document.querySelectorAll("#workQueue thead th").forEach((th, index) => {
        th.dataset.column = tableColumns[index]?.key || "";
        th.hidden = index >= tableColumns.length;
        th.classList.toggle("cc-column-hidden", hiddenQueueColumns.has(th.dataset.column));
    });
    const columnsMenu = document.getElementById("ccQueueColumnsMenu");
    if (columnsMenu && !columnsMenu.hidden) renderQueueColumnsMenu();
    enableClassicQueueSorting(tableColumns);
    enableClassicQueueColumnReorder(tableColumns);
    enableClassicQueueColumnResize(tableColumns);
    requestAnimationFrame(refreshClassicQueueCellTooltips);
    renderQueuePagination();
}

function classicQueueSortValue(row, key) {
    if (key === "created") {
        const raw = String(row.onr_last_modified_display || row.communication_timestamp || row.created || "")
            .replace(/\s+(?:CEST|CET|IST|UTC|GMT|Z)$/i, "");
        return parseMixedDate(raw)?.getTime() ?? Number.NEGATIVE_INFINITY;
    }
    if (key === "priority" && row.source === "Outlook") {
        return (Array.isArray(row.categories) ? row.categories : [row.status]).filter(Boolean).join(", ");
    }
    if (key === "type" && row.wm_kpi) return row.type || row.wm_kpi;
    return row[key] ?? "";
}

function sortedClassicQueueRows(rows) {
    if (document.body.classList.contains("cc-new-look-page") || !classicQueueSort.key) return rows;
    const { key, direction } = classicQueueSort;
    const factor = direction === "asc" ? 1 : -1;
    return [...rows].sort((left, right) => {
        const leftValue = classicQueueSortValue(left, key);
        const rightValue = classicQueueSortValue(right, key);
        if (typeof leftValue === "number" && typeof rightValue === "number") return (leftValue - rightValue) * factor;
        return String(leftValue).localeCompare(String(rightValue), undefined, { numeric: true, sensitivity: "base" }) * factor;
    });
}

function enableClassicQueueSorting(tableColumns) {
    if (document.body.classList.contains("cc-new-look-page")) return;
    document.querySelectorAll("#workQueue thead th").forEach((heading, index) => {
        const key = tableColumns[index]?.key || "";
        const sortable = !heading.hidden && classicQueueSortableColumns.has(key);
        heading.classList.toggle("cc-sortable-column", sortable);
        heading.classList.toggle("cc-sort-ascending", sortable && classicQueueSort.key === key && classicQueueSort.direction === "asc");
        heading.classList.toggle("cc-sort-descending", sortable && classicQueueSort.key === key && classicQueueSort.direction === "desc");
        heading.tabIndex = sortable ? 0 : -1;
        heading.setAttribute("aria-sort", classicQueueSort.key === key
            ? (classicQueueSort.direction === "asc" ? "ascending" : "descending") : "none");
        const sort = () => {
            if (!sortable) return;
            const sameColumn = classicQueueSort.key === key;
            classicQueueSort = {
                key,
                direction: sameColumn ? (classicQueueSort.direction === "asc" ? "desc" : "asc") : (key === "created" ? "desc" : "asc")
            };
            queuePage = 1;
            renderQueuePage();
        };
        heading.onclick = event => { if (!classicColumnDragActive && !event.target.closest(".cc-column-resizer")) sort(); };
        heading.onkeydown = event => {
            if (sortable && (event.key === "Enter" || event.key === " ")) {
                event.preventDefault(); sort();
            }
        };
    });
}

function refreshClassicQueueCellTooltips() {
    if (document.body.classList.contains("cc-new-look-page")) return;
    document.querySelectorAll("#workQueue tbody td").forEach(cell => {
        const value = cell.innerText.trim();
        const nestedClip = [...cell.querySelectorAll("*")].some(element =>
            element.scrollWidth > element.clientWidth + 1
        );
        if (value && (cell.scrollWidth > cell.clientWidth + 1 || nestedClip)) cell.title = value;
        else cell.removeAttribute("title");
    });
}

function classicQueueLayoutKey() {
    if (activeKpiFilter) return `kpi:${activeKpiFilter}`;
    if (activeSourceFilter && activeSourceFilter !== "all") return `source:${activeSourceFilter}`;
    return "queue:all";
}

function applyClassicQueueColumnLayout(tableColumns) {
    if (document.body.classList.contains("cc-new-look-page")) return;
    const table = document.getElementById("workQueue");
    if (!table) return;
    const columns = [...table.querySelectorAll("colgroup col")];
    columns.forEach((column, index) => {
        column.style.width = "";
        column.style.display = hiddenQueueColumns.has(tableColumns[index]?.key) ? "none" : "";
    });
    table.style.width = "";
    table.style.minWidth = "";
    const layout = classicQueueColumnLayouts.get(classicQueueLayoutKey());
    if (!layout) return;
    let visibleTableWidth = 0;
    tableColumns.forEach((column, index) => {
        const width = layout.widthByKey?.[column.key];
        if (columns[index] && width) {
            columns[index].style.width = `${width}px`;
            if (!hiddenQueueColumns.has(column.key)) visibleTableWidth += width;
        }
    });
    if (visibleTableWidth) {
        table.style.width = `${visibleTableWidth}px`;
        table.style.minWidth = `${visibleTableWidth}px`;
    }
}

function captureClassicQueueColumnLayout(tableColumns = activeQueueColumnDefinitions()) {
    if (document.body.classList.contains("cc-new-look-page")) return;
    const table = document.getElementById("workQueue");
    if (!table) return;
    const columns = [...table.querySelectorAll("colgroup col")];
    classicQueueColumnLayouts.set(classicQueueLayoutKey(), {
        widthByKey: Object.fromEntries(tableColumns.map((definition, index) => [
            definition.key,
            parseFloat(columns[index]?.style.width) || table.querySelectorAll("thead th")[index]?.getBoundingClientRect().width || 0
        ])),
        tableWidth: table.getBoundingClientRect().width
    });
}

function enableClassicQueueColumnReorder(tableColumns) {
    if (document.body.classList.contains("cc-new-look-page")) return;
    document.querySelectorAll("#workQueue thead th").forEach((heading, index) => {
        if (heading.hidden || !tableColumns[index]) return;
        heading.draggable = true;
        heading.dataset.reorderIndex = String(index);
        heading.ondragstart = event => {
            if (event.target.closest(".cc-column-resizer")) {
                event.preventDefault();
                return;
            }
            classicColumnDragActive = true;
            heading.classList.add("cc-column-dragging");
            event.dataTransfer.effectAllowed = "move";
            event.dataTransfer.setData("text/plain", String(index));
        };
        heading.ondragover = event => {
            event.preventDefault();
            event.dataTransfer.dropEffect = "move";
            heading.classList.add("cc-column-drop-target");
        };
        heading.ondragleave = () => heading.classList.remove("cc-column-drop-target");
        heading.ondrop = event => {
            event.preventDefault();
            heading.classList.remove("cc-column-drop-target");
            const fromIndex = Number(event.dataTransfer.getData("text/plain"));
            if (!Number.isInteger(fromIndex) || fromIndex === index) return;
            const order = tableColumns.map(column => column.key);
            const [moved] = order.splice(fromIndex, 1);
            order.splice(index, 0, moved);
            classicQueueColumnOrders.set(classicQueueLayoutKey(), order);
            renderQueuePage();
        };
        heading.ondragend = () => {
            heading.classList.remove("cc-column-dragging", "cc-column-drop-target");
            setTimeout(() => { classicColumnDragActive = false; }, 0);
        };
    });
}

function enableClassicQueueColumnResize(tableColumns) {
    if (document.body.classList.contains("cc-new-look-page")) return;
    const table = document.getElementById("workQueue");
    if (!table) return;
    const columns = table.querySelectorAll("colgroup col");
    table.querySelectorAll("thead th").forEach((heading, index) => {
        if (heading.hidden || heading.querySelector(".cc-column-resizer")) return;
        const handle = document.createElement("span");
        handle.className = "cc-column-resizer";
        handle.setAttribute("aria-hidden", "true");
        handle.title = "Drag to resize this column independently";
        handle.addEventListener("pointerdown", event => {
            event.preventDefault();
            event.stopPropagation();
            if (event.detail > 1) return;
            const column = columns[index];
            if (!column) return;
            const startX = event.clientX;
            const startWidth = heading.getBoundingClientRect().width;
            const startTableWidth = table.getBoundingClientRect().width;
            const measuredWidths = [...table.querySelectorAll("thead th")].map(cell => cell.getBoundingClientRect().width);
            columns.forEach((item, columnIndex) => {
                if (measuredWidths[columnIndex]) item.style.width = `${measuredWidths[columnIndex]}px`;
            });
            table.style.width = `${startTableWidth}px`;
            table.style.minWidth = `${startTableWidth}px`;
            document.body.classList.add("cc-column-resizing");
            const move = moveEvent => {
                const nextWidth = Math.max(48, startWidth + moveEvent.clientX - startX);
                const appliedDelta = nextWidth - startWidth;
                column.style.width = `${nextWidth}px`;
                table.style.width = `${Math.max(320, startTableWidth + appliedDelta)}px`;
                table.style.minWidth = table.style.width;
                refreshClassicQueueCellTooltips();
            };
            const stop = () => {
                captureClassicQueueColumnLayout(tableColumns);
                document.body.classList.remove("cc-column-resizing");
                document.removeEventListener("pointermove", move);
                document.removeEventListener("pointerup", stop);
                refreshClassicQueueCellTooltips();
            };
            document.addEventListener("pointermove", move);
            document.addEventListener("pointerup", stop);
        });
        handle.addEventListener("dblclick", event => {
            event.preventDefault();
            event.stopPropagation();
        });
        heading.appendChild(handle);
    });
}

function supportCategoryShort(category) {
    const value = String(category || "").trim();
    const key = value.toLowerCase();
    if (key === "action required") return "Action Req.";
    if (key === "information" || key === "information received") return "Info";
    if (key.includes("awaiting aom")) return "Awtg. AOM";
    if (key.includes("awaiting l3")) return "Awtg. L3";
    if (key.includes("awaiting vendor")) return "Awtg. Vendor";
    if (key.includes("completed")) return "Done";
    if (key.includes("snow resolved")) return "Resolved";
    if (key.includes("forwarded")) return "Forwarded";
    return value.length > 12 ? `${value.slice(0, 11)}\u2026` : value;
}

function queueTypeShort(row) {
    const wmShort = {
        wm_integration_failures: "INT",
        wm_active_wvs_jobs: "WVS",
        wm_worker_nodes: "Node",
        wm_cadadmin_checked_out: "Checked out",
        wm_failed_esi_transactions: "ESI-F",
        wm_pending_esi_transactions: "ESI-P",
        wm_onr_cache_age: "ONR"
    };
    if (row.wm_kpi && wmShort[row.wm_kpi]) return wmShort[row.wm_kpi];
    const type = String(row.type || "").toLowerCase();
    if (type === "incident") return "INC";
    if (type === "support mail") return "Email";
    if (type === "integration failure") return "INT";
    if (type === "case") return "PTC";
    if (type === "bug") return "BUG";
    if (type === "user story") return "US";
    if (type.includes("worker")) return "Node";
    if (type.includes("job")) return "Job";
    if (type.includes("transaction")) return "ESI";
    return row.type || "\u2014";
}

function setQueuePage(page) {
    queuePage = Number(page) || 1;
    renderQueuePage();
}

function setQueuePageSize(size) {
    queuePageSize = Number(size) || 10;
    queuePage = 1;
    renderQueuePage();
}

function renderQueuePagination() {
    const total = queueDisplayRows.length;
    const pages = Math.max(1, Math.ceil(total / queuePageSize));
    const start = total ? (queuePage - 1) * queuePageSize + 1 : 0;
    const end = Math.min(queuePage * queuePageSize, total);
    const summary = document.getElementById("ccQueuePageSummary");
    const buttons = document.getElementById("ccQueuePageButtons");
    if (summary) summary.textContent = `${start}\u2013${end} of ${total}`;
    if (!buttons) return;
    buttons.replaceChildren();
    const addButton = (label, page, disabled = false, current = false) => {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = label;
        button.disabled = disabled;
        button.classList.toggle("active", current);
        if (current) button.setAttribute("aria-current", "page");
        button.addEventListener("click", () => setQueuePage(page));
        buttons.appendChild(button);
    };
    addButton("\u2039", queuePage - 1, queuePage === 1);
    const first = Math.max(1, Math.min(queuePage - 2, pages - 4));
    const last = Math.min(pages, first + 4);
    for (let page = first; page <= last; page += 1) addButton(String(page), page, false, page === queuePage);
    addButton("\u203a", queuePage + 1, queuePage === pages);
}

function activeQueueColumnDefinitions() {
    const workerView = activeKpiFilter === "wm_worker_nodes";
    const wmView = Boolean(activeKpiFilter && activeKpiFilter.startsWith("wm_"));
    const supportView = activeKpiFilter === "support_emails" || activeSourceFilter === "Outlook";
    const columns = activeKpiFilter === "wm_onr_cache_age" ? ONR_CACHE_COLUMNS : (workerView ? WORKER_NODE_COLUMNS : QUEUE_COLUMNS);
    const trackerHeaders = WM_TABLE_HEADERS[activeKpiFilter];
    const definitions = columns.map((column, index) => ({
        ...column,
        label: trackerHeaders?.[index]
            || (supportView ? SUPPORT_TABLE_HEADERS[index] : (wmView ? column.label : column.label))
            || column.label
    }));
    const order = classicQueueColumnOrders.get(classicQueueLayoutKey());
    if (!order) return definitions;
    const byKey = new Map(definitions.map(column => [column.key, column]));
    return [...order.map(key => byKey.get(key)).filter(Boolean), ...definitions.filter(column => !order.includes(column.key))];
}

function renderQueueColumnsMenu() {
    const menu = document.getElementById("ccQueueColumnsMenu");
    if (!menu) return;
    menu.innerHTML = "";
    const heading = document.createElement("div");
    heading.className = "cc-columns-menu-heading";
    heading.innerHTML = "<span>Visible</span><span>Sortable</span>";
    menu.appendChild(heading);
    activeQueueColumnDefinitions().forEach(column => {
        const label = document.createElement("label");
        const name = document.createElement("span");
        name.textContent = column.label;
        const visibleCheckbox = document.createElement("input");
        visibleCheckbox.type = "checkbox";
        visibleCheckbox.title = `Show ${column.label}`;
        visibleCheckbox.checked = !hiddenQueueColumns.has(column.key);
        visibleCheckbox.addEventListener("change", () => {
            captureClassicQueueColumnLayout();
            if (visibleCheckbox.checked) hiddenQueueColumns.delete(column.key);
            else hiddenQueueColumns.add(column.key);
            renderQueuePage();
        });
        const sortCheckbox = document.createElement("input");
        sortCheckbox.type = "checkbox";
        sortCheckbox.title = `Allow sorting by ${column.label}`;
        sortCheckbox.checked = classicQueueSortableColumns.has(column.key);
        sortCheckbox.addEventListener("change", () => {
            if (sortCheckbox.checked) classicQueueSortableColumns.add(column.key);
            else classicQueueSortableColumns.delete(column.key);
            enableClassicQueueSorting(activeQueueColumnDefinitions());
        });
        label.append(name, visibleCheckbox, sortCheckbox);
        menu.appendChild(label);
    });
}

function toggleQueueColumnsMenu(event) {
    event?.stopPropagation();
    const menu = document.getElementById("ccQueueColumnsMenu");
    const button = document.getElementById("ccQueueColumnsButton");
    if (!menu || !button) return;
    renderQueueColumnsMenu();
    menu.hidden = !menu.hidden;
    button.setAttribute("aria-expanded", String(!menu.hidden));
}

document.addEventListener("click", event => {
    const menu = document.getElementById("ccQueueColumnsMenu");
    const control = event.target.closest(".cc-columns-control");
    if (menu && !control) {
        menu.hidden = true;
        document.getElementById("ccQueueColumnsButton")?.setAttribute("aria-expanded", "false");
    }
});

function escapeQueueDetail(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    })[char]);
}

function queueNoteInitials(name) {
    const cleanName = cleanPreviewPersonName(name);
    const parts = cleanName.split(/\s+/).filter(Boolean);
    if (/^keshavamurthy\b/i.test(cleanName)) return "KM";
    return (parts.length > 1 ? `${parts[0][0]}${parts.at(-1)[0]}` : parts[0]?.slice(0, 2) || "?").toUpperCase();
}

function cleanPreviewPersonName(name) {
    return String(name || "Unknown").replace(/\s*\([^)]*\)/g, "").replace(/\s+/g, " ").trim() || "Unknown";
}

function previewTimestamp(value, sourceKind) {
    const text = String(value || "").trim();
    if (!text || /\b(?:IST|CET|CEST)\b$/i.test(text)) return text;
    if (sourceKind === "email") return `${text} IST`;
    const match = text.match(/^(\d{1,2})-([A-Za-z]{3})-(\d{4})/);
    if (!match) return `${text} CET/CEST`;
    const month = { jan:0, feb:1, mar:2, apr:3, may:4, jun:5, jul:6, aug:7, sep:8, oct:9, nov:10, dec:11 }[match[2].toLowerCase()];
    const date = new Date(Date.UTC(Number(match[3]), month, Number(match[1])));
    const lastSunday = targetMonth => {
        const end = new Date(Date.UTC(date.getUTCFullYear(), targetMonth + 1, 0));
        return end.getUTCDate() - end.getUTCDay();
    };
    const day = date.getUTCDate();
    const isSummer = month > 2 && month < 9
        || (month === 2 && day >= lastSunday(2))
        || (month === 9 && day < lastSunday(9));
    return `${text} ${isSummer ? "CEST" : "CET"}`;
}

function queuePreviewSource(row) {
    if (row.source === "ADO") return row.type === "User Story" ? "AOM" : "AZURE";
    if (row.source === "Outlook") {
        if (/^INC\d+$/i.test(row.id || "")) return "SNOW";
        if (/^C\d+$/i.test(row.id || "")) return "PTC";
        return "";
    }
    return ["SNOW", "PTC"].includes(row.source) ? row.source : "";
}

function linkedRecordsMarkup(records, excludedReference = "") {
    const excluded = String(excludedReference || "").replace(/^C/i, "").toLowerCase();
    const visibleRecords = records.filter(record => !excluded || String(record.number || "").replace(/^C/i, "").toLowerCase() !== excluded);
    return visibleRecords.length ? `
        <div class="cc-preview-linked-field">
            <span>Linked records</span>
            <div class="cc-preview-linked-list">${visibleRecords.map(record => { const isAzureUserStory = /user story/i.test(record.type || ""); return `<div class="cc-preview-linked-row cc-preview-linked-record" data-linked-record-url="${escapeQueueDetail(record.url || "")}" role="link" tabindex="0" aria-label="Open ${escapeQueueDetail(record.number || "linked record")}">
                    <span class="cc-preview-linked-type">${escapeQueueDetail(isAzureUserStory ? "AZ US" : record.type)}</span>
                    <span class="cc-preview-linked-identity${isAzureUserStory ? " cc-preview-linked-identity-azure" : ""}"><span class="cc-preview-linked-number"><strong>${escapeQueueDetail(record.number)}</strong>${/^INC\d+$/i.test(record.number || "") ? `<a class="cc-preview-archive-retry" href="${escapeQueueDetail(record.archive_url || `https://volvoitsm.service-now.com/now/nav/ui/classic/params/target/ar_incident.do%3Fsysparm_query%3Dnumber%3D${encodeURIComponent(record.number)}`)}" target="_blank" rel="noopener noreferrer" title="Open archived incident" aria-label="Open archived incident ${escapeQueueDetail(record.number)}"><span class="common-archive-icon" aria-hidden="true"></span></a>` : ""}</span>${isAzureUserStory ? previewEnvironmentBadgeMarkup(record.environment, { hideWhenEmpty: true }) : ""}</span>
                    <span class="cc-preview-linked-status" data-status="${escapeQueueDetail(String(record.status || "").toLowerCase())}">${escapeQueueDetail(record.status || "Not available")}</span>
                    <span class="cc-preview-linked-subject" title="${escapeQueueDetail(record.subject || "")}">${escapeQueueDetail(record.subject || "")}</span>
                </div>`; }).join("")}</div>
        </div>` : "";
}

function previewEnvironmentBadgeMarkup(environment, { hideWhenEmpty = false, fallback = "—" } = {}) {
    const label = String(environment || "").trim();
    const rawKey = label.replace(/[^A-Za-z0-9]+/g, "").toUpperCase();
    const key = rawKey === "DEV" ? "DEVA" : rawKey;
    const displayLabel = key || fallback;
    const emptyClass = !label && hideWhenEmpty ? " cc-preview-env-badge-empty" : "";
    const hidden = !label && hideWhenEmpty ? ' aria-hidden="true"' : "";
    return `<span class="cc-preview-env-badge${emptyClass}" data-environment="${escapeQueueDetail(key)}"${hidden}>${escapeQueueDetail(displayLabel)}</span>`;
}

function windchillReferencesMarkup(references) {
    const dcns = (references || []).filter(reference => reference.type === "dcn");
    const parts = (references || []).filter(reference => reference.type === "part");
    const rowCount = Math.max(dcns.length, parts.length);
    if (!rowCount) return "";
    const cells = (reference, kind) => reference ? `
        <a class="cc-preview-reference-number cc-preview-reference-number-${kind}" href="${escapeQueueDetail(reference.url || "#")}" target="_blank" rel="noopener noreferrer" data-copy-number="${escapeQueueDetail(reference.number)}" title="Copy ${escapeQueueDetail(reference.number)} and open ${escapeQueueDetail(reference.environment || "PROD")} Windchill"><strong>${escapeQueueDetail(reference.number)}</strong></a>
        ${previewEnvironmentBadgeMarkup(reference.environment, { fallback: "PROD" })}` : "<span></span><span></span>";
    return `<div class="cc-preview-linked-field cc-preview-windchill-field" data-windchill-references>
        <span>Windchill references</span>
        <div class="cc-preview-reference-table" role="table" aria-label="Windchill references">
            <div class="cc-preview-reference-row cc-preview-reference-head" role="row"><span>DCN Number</span><span>Environment</span><span>Part Number</span><span>Environment</span></div>
            ${Array.from({ length: rowCount }, (_, index) => `<div class="cc-preview-reference-row" role="row">${cells(dcns[index], "dcn")}${cells(parts[index], "part")}</div>`).join("")}
        </div>
    </div>`;
}

function supportReminderMarkup(latestCommunication, category) {
    if (!latestCommunication || latestCommunication.direction !== "Sent") return "";
    const normalized = String(category || "").toLowerCase();
    let action = "";
    if (normalized.includes("awaiting l3")) action = "Send a reminder to L3.";
    else if (normalized.includes("awaiting aom")) action = "Send a reminder to AOM.";
    else if (normalized.includes("awaiting ptc") || normalized.includes("awaiting vendor")) action = "Send a reminder to PTC.";
    else if (!normalized.includes("completed")) action = "Change this email category to Completed in Outlook.";
    if (!action) return "";
    return `<div class="cc-support-category-warning" role="status">
        Latest reply was sent by <strong>${escapeQueueDetail(cleanPreviewPersonName(latestCommunication.author))}</strong> on
        ${escapeQueueDetail(previewTimestamp(latestCommunication.timestamp, "email"))}. <strong>${escapeQueueDetail(action)}</strong>
    </div>`;
}

function supportCommunicationMarkup(entries, heading = "Communication History") {
    const communicationTime = value => {
        const match = String(value || "").trim().match(/^(\d{1,2})-([A-Za-z]{3})-(\d{4})\s+(\d{1,2}):(\d{2})(?::(\d{2}))?$/);
        if (!match) return Date.parse(value || "") || 0;
        const months = { jan:0, feb:1, mar:2, apr:3, may:4, jun:5, jul:6, aug:7, sep:8, oct:9, nov:10, dec:11 };
        return Date.UTC(Number(match[3]), months[match[2].toLowerCase()], Number(match[1]), Number(match[4]), Number(match[5]), Number(match[6] || 0));
    };
    const sortedEntries = [...entries].sort((left, right) => communicationTime(right.timestamp) - communicationTime(left.timestamp));
    return sortedEntries.length ? `
        <section class="cc-support-history cc-preview-searchable-section" data-support-history>
            <h3>${escapeQueueDetail(heading)} <span class="cc-preview-count">${sortedEntries.length}</span></h3>
            ${previewSectionSearchMarkup(heading, sortedEntries.length)}
            <div class="cc-support-history-list cc-preview-section-scroll" data-preview-search-list>${sortedEntries.map(entry => entry.kind
                ? previewNoteThread([entry])
                : `
                <article class="cc-support-communication cc-support-communication-${escapeQueueDetail(entry.communication_state || "received-action")}">
                    <div class="cc-support-communication-head">
                        <span class="cc-preview-note-avatar" aria-hidden="true">${escapeQueueDetail(queueNoteInitials(entry.author))}</span>
                        <strong>${escapeQueueDetail(cleanPreviewPersonName(entry.author))}</strong>
                        <div class="cc-support-communication-tags">
                        <span class="cc-support-direction cc-support-direction-${String(entry.direction || "").toLowerCase()}">${escapeQueueDetail(entry.direction === "Received" ? "Recv." : entry.direction || "")}</span>
                        ${entry.action_required ? '<span class="cc-support-action-required">Action required</span>' : ""}
                        ${entry.category ? `<span title="${escapeQueueDetail(entry.category)}">${escapeQueueDetail(supportCategoryShort(entry.category))}</span>` : ""}
                        </div>
                        <time>${escapeQueueDetail(previewTimestamp(entry.timestamp, "email"))}</time>
                    </div>
                    <div class="cc-support-communication-subject">${escapeQueueDetail(entry.subject || "")}</div>
                </article>`).join("")}</div>
            <div class="cc-preview-search-empty" data-preview-search-empty hidden>No matching communication history.</div>
        </section>` : "";
}

function previewSectionSearchMarkup(heading, count) {
    const label = `Search ${heading}`;
    return `<div class="cc-preview-section-search">
        <span aria-hidden="true">&#128269;</span>
        <input type="search" data-preview-section-search aria-label="${escapeQueueDetail(label)}" placeholder="Keyword, phrase, number..." autocomplete="off">
        <span class="cc-preview-search-status" data-preview-search-status aria-live="polite">${count} items</span>
    </div>`;
}

function previewActivityMarkup(entries) {
    return `<section class="cc-preview-searchable-section" data-support-activity>
        <h3>Incident Activity <span class="cc-preview-count">${entries.length}</span></h3>
        ${previewSectionSearchMarkup("Incident Activity", entries.length)}
        <div class="cc-preview-activity-list cc-preview-section-scroll" data-preview-search-list>${previewNoteThread(entries)}</div>
        <div class="cc-preview-search-empty" data-preview-search-empty hidden>No matching incident activity.</div>
    </section>`;
}

function previewNoteThread(entries, fallbackKind = "Comment") {
    return entries.length ? entries.map(entry => `
        <article class="cc-preview-note cc-preview-note-${String(entry.kind || fallbackKind).toLowerCase().replace(/\s+/g, "-")}">
            <div class="cc-preview-note-meta">
                <span class="cc-preview-note-avatar" aria-hidden="true">${escapeQueueDetail(queueNoteInitials(entry.author))}</span>
                <strong>${escapeQueueDetail(cleanPreviewPersonName(entry.author))}</strong>
                <span class="cc-preview-note-trailing"><span class="cc-preview-note-kind">${escapeQueueDetail(entry.kind || fallbackKind)}</span>${entry.timestamp ? `<span aria-hidden="true">&bull;</span><time>${escapeQueueDetail(previewTimestamp(entry.timestamp, "snow"))}</time>` : ""}</span>
            </div>
            <div class="cc-preview-note-content">${escapeQueueDetail(entry.text || "").replace(/\n/g, "<br>")}</div>
            <button class="cc-preview-note-copy" type="button" data-note-copy aria-label="Copy note" title="Copy note">&#128203;</button>
        </article>`).join("") : '<div class="cc-preview-empty">No entries.</div>';
}

function incidentRcaMarkup(reports) {
    return (Array.isArray(reports) ? reports : reports ? [reports] : []).map(report => {
        const status = String(report?.status || "").trim().toLowerCase();
        if (!/(?:resolved|closed)/.test(status)) return "";
        const rows = [["Problem Statement", report?.problem], ["Root Cause", report?.analysis], ["Resolution", report?.resolution]].filter(([, value]) => value);
        if (!rows.length) return "";
        const heading = `RCA — ${report?.number || "Incident"} — Created Date: ${formatQueueDate(report?.created_date) || "-"} — Resolved Date: ${formatQueueDate(report?.resolved_date) || "-"}`;
        return `<section data-support-incident-rca><h3>${escapeQueueDetail(heading)}</h3><div class="cc-preview-text">${rows.map(([label, value]) => `<div class="cc-preview-rca-row"><strong>${label}</strong><div>${escapeQueueDetail(value).replace(/\n/g, "<br>")}</div></div>`).join("")}</div></section>`;
    }).join("");
}

function previewExportPayload(modal) {
    const body = modal.querySelector(".cc-preview-body");
    const rgb = (getComputedStyle(modal.querySelector(".cc-preview-header")).backgroundColor.match(/\d+/g) || [15, 108, 189]);
    const toHex = values => values.slice(0, 3).map(value => Number(value).toString(16).padStart(2, "0")).join("");
    const fields = [...body.querySelectorAll(".cc-preview-fields > div:not(.cc-preview-linked-field)")].map(field => ({
        label: field.querySelector("span")?.innerText.trim() || "",
        value: field.querySelector("strong")?.innerText.trim() || ""
    })).filter(field => field.label || field.value);
    const blocks = [];
    const linked = [...body.querySelectorAll(".cc-preview-linked-record")].map(record => ({
        type: record.querySelector(".cc-preview-linked-type")?.innerText.trim() || "Linked record",
        number: record.querySelector("strong")?.innerText.trim() || "",
        environment: record.querySelector(".cc-preview-env-badge")?.innerText.trim() || "",
        status: record.querySelector(".cc-preview-linked-status")?.innerText.trim() || "",
        subject: record.querySelector(".cc-preview-linked-subject")?.innerText.trim() || "",
        color: toHex(getComputedStyle(record.querySelector(".cc-preview-linked-status")).color.match(/\d+/g) || [100, 116, 139]),
        url: record.dataset.linkedRecordUrl || ""
    }));
    if (linked.length) blocks.push({ kind: "links", heading: "Linked Records", items: linked });
    body.querySelectorAll("[data-windchill-references]").forEach(table => {
        const items = [...table.querySelectorAll(".cc-preview-reference-row:not(.cc-preview-reference-head)")].map(row => {
            const badges = row.querySelectorAll(".cc-preview-env-badge");
            const dcn = row.querySelector(".cc-preview-reference-number-dcn");
            const part = row.querySelector(".cc-preview-reference-number-part");
            return {
                dcn_number: dcn?.innerText.trim() || "", dcn_environment: dcn ? badges[0]?.innerText.trim() || "" : "", dcn_url: dcn?.href || "",
                part_number: part?.innerText.trim() || "", part_environment: part ? badges[badges.length - 1]?.innerText.trim() || "" : "", part_url: part?.href || ""
            };
        });
        if (items.length) blocks.push({ kind: "windchill_references", heading: "Windchill References", items });
    });
    const warning = body.querySelector(".cc-support-category-warning")?.innerText.trim();
    if (warning) blocks.push({ kind: "text", heading: "Outlook Category Warning", text: warning });
    const incidentWarning = body.querySelector(".cc-incident-link-warning")?.innerText.trim();
    if (incidentWarning) blocks.push({ kind: "warning", heading: "Incident Link Required", text: incidentWarning });
    body.querySelectorAll(":scope > section").forEach(section => {
        if (section.matches("[data-support-incident-rca]")) return;
        const heading = section.querySelector(":scope > h3")?.childNodes[0]?.textContent.trim() || "Details";
        const cards = [...section.querySelectorAll(":scope > .cc-support-history-list > article, article.cc-preview-note")];
        if (cards.length) {
            const isCommunicationHistory = cards.some(card => card.classList.contains("cc-support-communication"));
            blocks.push({ kind: "cards", section_key: isCommunicationHistory ? "communication_history" : "incident_activity", heading, items: cards.map(card => ({
                author: card.querySelector("strong")?.innerText.trim() || "Unknown",
                timestamp: card.querySelector("time")?.innerText.trim() || "",
                tags: [...card.querySelectorAll(".cc-support-communication-tags span, .cc-preview-note-kind")].map(tag => tag.innerText.trim()).filter(Boolean),
                text: card.querySelector(".cc-support-communication-subject, .cc-preview-note-content")?.innerText.trim() || "",
                state: card.classList.contains("cc-support-communication-sent") ? "sent" :
                    card.classList.contains("cc-support-communication-received-information") ? "received-information" :
                    card.classList.contains("cc-support-communication-received-action") ? "received-action" :
                    card.classList.contains("cc-preview-note-work-notes") || card.classList.contains("cc-preview-note-work-note") ? "work-note" :
                    card.classList.contains("cc-preview-note-additional-comments") || card.classList.contains("cc-preview-note-additional-comment") ? "comment" : "neutral"
            })) });
        } else {
            const text = [...section.children].filter(child => child.tagName !== "H3").map(child => child.innerText.trim()).filter(Boolean).join("\n\n");
            blocks.push({ kind: "text", heading, text });
        }
    });
    return {
        source: modal.querySelector(".cc-preview-source")?.innerText.trim() || "Tracker",
        number: modal.querySelector("[data-case-number], [data-modal-record]")?.innerText.trim() || "",
        title: body.querySelector(".cc-preview-title, [data-modal-heading]")?.innerText.trim() || "Preview",
        record_url: modal.querySelector("[data-case-link]:not([hidden]), [data-modal-link]:not([hidden])")?.href || "",
        accent: toHex(rgb), fields, blocks,
        record_status: modal.querySelector('[data-field="id"]')?.dataset.recordStatus || "",
        incident_report: modal._ccIncidentReport || null,
        incident_reports: modal._ccIncidentReports || (modal._ccIncidentReport ? [modal._ccIncidentReport] : [])
    };
}

async function exportPreviewModal(button) {
    const modal = button.closest(".cc-preview-overlay");
    const format = button.dataset.previewExport;
    if (!modal || !["docx", "pdf", "html", "xlsx"].includes(format)) return;
    button.disabled = true;
    try {
        const payload = previewExportPayload(modal);
        payload.export_sections = window.getCrossLinkExportSections?.() || {};
        const response = await fetch(`/api/command-center/preview-export/${format}`, {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const blob = await response.blob();
        const disposition = response.headers.get("Content-Disposition") || "";
        const filename = disposition.match(/filename\*?=(?:UTF-8''|\")?([^\";]+)/i)?.[1] || `tracker-preview.${format}`;
        const link = document.createElement("a");
        link.href = URL.createObjectURL(blob);
        link.download = decodeURIComponent(filename.replace(/^"|"$/g, ""));
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    } catch (_) {
        button.title = "Export failed";
        const label = format === "docx" ? "Word" : format === "xlsx" ? "Excel" : format.toUpperCase();
        setTimeout(() => { button.title = `Save preview to ${label}`; }, 1800);
    } finally {
        button.disabled = false;
    }
}

async function downloadPreviewAttachmentPackage(button) {
    const modal=button.closest(".cc-preview-overlay"), payload=previewExportPayload(modal);
    if(!modal || !payload.number) return;
    button.disabled=true;
    try{
        const response=await fetch(`/search/attachments/package/${encodeURIComponent(payload.number)}`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
        if(!response.ok) throw new Error(`HTTP ${response.status}`);
        const blob=await response.blob(), disposition=response.headers.get("Content-Disposition")||"";
        const link=document.createElement("a"); link.href=URL.createObjectURL(blob);
        link.download=decodeURIComponent((disposition.match(/filename\*?=(?:UTF-8''|\")?([^";]+)/i)?.[1]||`${payload.number}_Evidence_Package.zip`).replace(/^"|"$/g,""));
        document.body.appendChild(link); link.click(); link.remove(); setTimeout(()=>URL.revokeObjectURL(link.href),1000);
    }finally{button.disabled=false;}
}

document.addEventListener("click", event => {
    const button = event.target.closest("[data-preview-export]");
    if (button) exportPreviewModal(button);
    const attachmentButton = event.target.closest("[data-preview-attachment]");
    if (attachmentButton) downloadPreviewAttachmentPackage(attachmentButton);
    const reference = event.target.closest("[data-copy-number]");
    if (reference && window.WcBadges) WcBadges.copyToClipboard(reference.dataset.copyNumber || "");
    const linkedRecord = event.target.closest("[data-linked-record-url]");
    if (linkedRecord && !event.target.closest("a, button")) {
        const url = linkedRecord.dataset.linkedRecordUrl;
        if (url) window.open(url, "_blank", "noopener,noreferrer");
    }
});

document.addEventListener("keydown", event => {
    const linkedRecord = event.target.closest("[data-linked-record-url]");
    if (!linkedRecord || event.target.closest("a, button") || !["Enter", " "].includes(event.key)) return;
    event.preventDefault();
    const url = linkedRecord.dataset.linkedRecordUrl;
    if (url) window.open(url, "_blank", "noopener,noreferrer");
});

function renderQueueDetail(data, fallbackRow, body, modalKey = caseModalKey(fallbackRow)) {
    const report = data.incident_report || null;
    body.closest(".cc-preview-overlay")._ccIncidentReport = report;
    body.closest(".cc-preview-overlay")._ccIncidentReports = data.incident_reports || (report ? [report] : []);
    const linkedRecords = Array.isArray(data.linked_records) ? data.linked_records : [];
    const primaryLinkedIncident = linkedRecords.filter(record => /incident|snow/i.test(String(record.type || "")) || /^INC\d+$/i.test(String(record.number || ""))).sort((left, right) => Number(String(right.number || "").replace(/\D/g, "")) - Number(String(left.number || "").replace(/\D/g, "")))[0];
    const activeIncidentStatus = String(primaryLinkedIncident?.status || report?.status || "").trim().toLowerCase();
    const resolvedDate = ["on hold", "onhold", "new", "in progress", "in-progress"].includes(activeIncidentStatus) ? "" : (report?.resolved_date || data.resolved_date);
    const fields = [
        ["Priority", report?.priority || data.priority || fallbackRow.priority], ["Status", data.status || fallbackRow.status],
        ["Created By", report?.created_by || data.created_by || fallbackRow.created_by], ["Created Date", formatQueueDate(report?.created_date || data.created_date || fallbackRow.created)],
        ["Assigned To", report?.assigned_to || data.assigned_to || fallbackRow.owner], ["Resolved Date", formatQueueDate(resolvedDate)]
    ];
    const notes = data.resolution_notes || "";
    const workNotes = Array.isArray(data.work_notes) ? data.work_notes : [];
    const comments = Array.isArray(data.additional_comments) ? data.additional_comments : [];
    const isIncident = modalKey === "incident";
    const isPtc = modalKey === "ptc_case";
    const showDescription = Boolean(data.full_description);
    const showResolution = isIncident || isPtc || Boolean(notes);
    const showComments = isIncident || comments.length > 0;
    const showWorkNotes = isIncident || workNotes.length > 0;
    const communicationHistory = Array.isArray(data.communication_history) ? data.communication_history : [];
    const linkedRecordsHtml = linkedRecordsMarkup(linkedRecords);
    const windchillReferencesHtml = windchillReferencesMarkup(report?.windchill_references || []);
    const hasIncident = isIncident || /^INC\d+$/i.test(String(fallbackRow.id || "")) || linkedRecords.some(record =>
        /incident|snow/i.test(String(record.type || "")) || /^INC\d+$/i.test(String(record.number || ""))
    );
    const incidentWarning = hasIncident ? "" : '<div class="cc-incident-link-warning" role="alert">No linked incident was found. Create and link an INC before exporting this record.</div>';
    const incidentStatus = String(report?.status || (isIncident ? data.status || fallbackRow.status : "")).trim().toLowerCase();
    const incidentClosed = /(?:resolved|closed)/.test(incidentStatus);
    const incidentTimeline = [
        ...(notes ? [{ kind: "Comment", author: data.resolved_by || data.assigned_to || fallbackRow.owner, timestamp: data.resolved_date || "", text: notes }] : []),
        ...comments.map(entry => ({ ...entry, kind: "Additional comments" })),
        ...workNotes.map(entry => ({ ...entry, kind: "Work notes" }))
    ].sort((left, right) => {
        const leftTime = Date.parse(left.timestamp || "");
        const rightTime = Date.parse(right.timestamp || "");
        if (Number.isNaN(leftTime) && Number.isNaN(rightTime)) return 0;
        if (Number.isNaN(leftTime)) return 1;
        if (Number.isNaN(rightTime)) return -1;
        return rightTime - leftTime;
    });
    body.innerHTML = `
        <div class="cc-preview-title">${escapeQueueDetail(report?.short_description || data.description || fallbackRow.title)}</div>
        ${incidentWarning}
        <div class="cc-preview-fields">${fields.map(([label, value]) => `<div><span>${label}</span><strong>${label === "Resolved Date" && !value ? "" : escapeQueueDetail(value) || "\u2014"}</strong></div>`).join("")}${linkedRecordsHtml}${windchillReferencesHtml}</div>
        ${(report?.description || showDescription) ? `<section><h3>Description</h3><div class="cc-preview-text">${escapeQueueDetail(report?.description || data.full_description).replace(/\n/g, "<br>")}</div></section>` : ""}
        ${incidentRcaMarkup(data.incident_reports || (report ? [report] : []))}
        ${supportCommunicationMarkup(communicationHistory)}
        ${isIncident ? previewActivityMarkup(incidentTimeline) : ""}
        ${!isIncident && incidentTimeline.length ? previewActivityMarkup(incidentTimeline) : ""}
    `;
    enablePreviewCollapsibles(body.closest(".cc-preview-overlay"), true);
}

function enablePreviewCollapsibles(modal, reset = false) {
    const body = modal?.querySelector(".cc-preview-body");
    if (!body) return;
    const fields = body.querySelector(":scope > .cc-preview-fields");
    if (fields) {
        let heading = fields.previousElementSibling;
        if (!heading?.classList.contains("cc-preview-info-heading")) {
            heading = document.createElement("h3");
            heading.className = "cc-preview-info-heading cc-collapsible-heading";
            heading.innerHTML = '<span>Information</span><button type="button" class="cc-section-toggle" aria-expanded="true" title="Hide information" aria-label="Hide information">&#9650;</button>';
            fields.before(heading);
        }
        heading.dataset.collapseTarget = "info";
        fields.dataset.collapseContent = "info";
        if (reset) {
            fields.hidden = false;
            heading.classList.add("cc-section-active");
            const toggle = heading.querySelector(".cc-section-toggle");
            toggle?.setAttribute("aria-expanded", "true");
            if (toggle) {
                toggle.innerHTML = "&#9650;";
                toggle.title = "Hide information";
            }
        }
    }
    body.querySelectorAll(":scope > section").forEach((section, index) => {
        const heading = section.querySelector(":scope > h3");
        if (!heading) return;
        heading.classList.add("cc-collapsible-heading");
        const isNewSection = !heading.querySelector(".cc-section-toggle");
        if (isNewSection) {
            heading.insertAdjacentHTML("beforeend", '<button type="button" class="cc-section-toggle" aria-expanded="false" title="Show section" aria-label="Show section">&#9660;</button>');
        }
        section.dataset.collapseSection = String(index);
        if (reset || isNewSection) {
            section.classList.add("cc-section-collapsed");
            heading.classList.remove("cc-section-active");
            const toggle = heading.querySelector(".cc-section-toggle");
            toggle?.setAttribute("aria-expanded", "false");
            if (toggle) {
                toggle.innerHTML = "&#9660;";
                toggle.title = "Show section";
            }
        }
    });
}

function focusPreviewSection(heading) {
    const body = heading?.closest(".cc-preview-body");
    if (!body) return;
    if (heading.classList.contains("cc-preview-info-heading")) {
        body.scrollTop = 0;
        const fields = body.querySelector(':scope > .cc-preview-fields[data-collapse-content="info"]');
        if (fields) fields.scrollTop = 0;
        return;
    }
    window.requestAnimationFrame(() => {
        const bodyTop = body.getBoundingClientRect().top;
        const headingTop = heading.getBoundingClientRect().top;
        body.scrollTo({ top: body.scrollTop + headingTop - bodyTop, behavior: "smooth" });
    });
}

function collapseOtherPreviewSections(body, activeHeading) {
    const fields = body?.querySelector(':scope > .cc-preview-fields[data-collapse-content="info"]');
    const infoHeading = fields?.previousElementSibling;
    if (fields && infoHeading !== activeHeading) {
        fields.hidden = true;
        infoHeading?.classList.remove("cc-section-active");
        const infoToggle = infoHeading?.querySelector(".cc-section-toggle");
        infoToggle?.setAttribute("aria-expanded", "false");
        if (infoToggle) {
            infoToggle.innerHTML = "&#9660;";
            infoToggle.title = "Show information";
        }
    }
    body?.querySelectorAll(":scope > section").forEach(section => {
        const heading = section.querySelector(":scope > h3");
        if (heading === activeHeading) return;
        section.classList.add("cc-section-collapsed");
        heading?.classList.remove("cc-section-active");
        const toggle = heading?.querySelector(".cc-section-toggle");
        toggle?.setAttribute("aria-expanded", "false");
        if (toggle) {
            toggle.innerHTML = "&#9660;";
            toggle.title = "Show section";
        }
    });
}

document.addEventListener("click", event => {
    const toggle = event.target.closest(".cc-section-toggle");
    if (!toggle) return;
    const heading = toggle.closest(".cc-collapsible-heading");
    const section = heading?.closest("section");
    if (section) {
        const collapsed = section.classList.toggle("cc-section-collapsed");
        if (!collapsed) collapseOtherPreviewSections(heading.closest(".cc-preview-body"), heading);
        heading.classList.toggle("cc-section-active", !collapsed);
        toggle.setAttribute("aria-expanded", String(!collapsed));
        toggle.innerHTML = collapsed ? "&#9660;" : "&#9650;";
        toggle.title = collapsed ? "Show section" : "Hide section";
        if (!collapsed) focusPreviewSection(heading);
        return;
    }
    const body = heading?.closest(".cc-preview-body");
    const fields = body?.querySelector(':scope > .cc-preview-fields[data-collapse-content="info"]');
    if (fields) {
        fields.hidden = !fields.hidden;
        if (!fields.hidden) collapseOtherPreviewSections(body, heading);
        heading.classList.toggle("cc-section-active", !fields.hidden);
        toggle.setAttribute("aria-expanded", String(!fields.hidden));
        toggle.innerHTML = fields.hidden ? "&#9660;" : "&#9650;";
        toggle.title = fields.hidden ? "Show information" : "Hide information";
        if (!fields.hidden) focusPreviewSection(heading);
    }
});

document.addEventListener("click", async event => {
    const button = event.target.closest("[data-note-copy]");
    if (!button) return;
    const text = button.closest(".cc-preview-note")?.querySelector(".cc-preview-note-content")?.innerText || "";
    if (!text) return;
    try {
        await navigator.clipboard.writeText(text);
        button.title = "Copied";
        setTimeout(() => { button.title = "Copy note"; }, 1200);
    } catch (_) {
        button.title = "Copy unavailable";
    }
});

document.addEventListener("input", event => {
    const input = event.target.closest("[data-preview-section-search]");
    if (!input) return;
    const section = input.closest(".cc-preview-searchable-section");
    const list = section?.querySelector("[data-preview-search-list]");
    if (!list) return;
    const query = input.value.trim().toLocaleLowerCase();
    const items = [...list.children].filter(item => item.matches("article"));
    let visible = 0;
    items.forEach(item => {
        const matches = !query || item.innerText.toLocaleLowerCase().includes(query);
        item.hidden = !matches;
        if (matches) visible += 1;
    });
    const status = section.querySelector("[data-preview-search-status]");
    if (status) status.textContent = query ? `${visible} of ${items.length}` : `${items.length} items`;
    const empty = section.querySelector("[data-preview-search-empty]");
    if (empty) empty.hidden = visible !== 0;
    list.scrollTop = 0;
});

const CASE_MODAL_IDS = {
    incident: "incidentPreviewModal",
    ptc_case: "ptcCasePreviewModal",
    azure_bug: "azureBugPreviewModal",
    azure_story: "azureStoryPreviewModal"
};

function caseModalKey(row) {
    if (row.source === "SNOW") return "incident";
    if (row.source === "PTC") return "ptc_case";
    if (row.source === "ADO") return row.type === "User Story" ? "azure_story" : "azure_bug";
    return "";
}

function closeCaseModal(target) {
    const modal = target?.classList?.contains("cc-case-modal")
        ? target
        : target?.closest?.(".cc-case-modal");
    modal?.classList.remove("visible");
}

const TRACKER_MODAL_IDS = {
    support_email: "supportEmailModal",
    windchill_integration: "windchillIntegrationModal",
    wm_integration_failures: "wmIntegrationModal",
    wm_active_wvs_jobs: "wvsJobModal",
    wm_worker_nodes: "workerNodeModal",
    wm_cadadmin_checked_out: "checkedOutModal",
    wm_failed_esi_transactions: "esiFailedModal",
    wm_pending_esi_transactions: "esiPendingModal",
    wm_onr_cache_age: "onrModal"
};

function trackerModalKey(row) {
    if (row.source === "Outlook") return "support_email";
    if (row.source === "Windchill") return "windchill_integration";
    return row.wm_kpi || "";
}

function openTrackerModal(row) {
    const modal = document.getElementById(TRACKER_MODAL_IDS[trackerModalKey(row)]);
    if (!modal) return false;
    const values = { ...row, created: formatQueueDate(row.created) };
    modal.querySelector("[data-modal-record]").textContent = row.id || "";
    const modalLink = modal.querySelector("[data-modal-link]");
    if (modalLink) {
        modalLink.href = row.url || "#";
        modalLink.hidden = !row.url;
    }
    modal.querySelector("[data-modal-heading]").textContent = row.title || row.type || "Details";
    modal.querySelectorAll("[data-field]").forEach(field => {
        field.textContent = values[field.dataset.field] || "\u2014";
    });
    const details = modal.querySelector("[data-modal-details]");
    if (details) details.textContent = row.created_by || row.title || "No additional details available.";
    modal.querySelectorAll(".cc-preview-linked-field, [data-support-history], [data-support-activity], [data-support-incident-rca], .cc-support-category-warning, .cc-reference-status-under").forEach(element => element.remove());
    const referencedField = modal.querySelector('[data-field="id"]');
    if (referencedField) delete referencedField.dataset.recordStatus;
    const requestKey = `${row.id || "support"}-${Date.now()}-${Math.random()}`;
    modal.dataset.previewRequest = requestKey;
    modal._ccIncidentReport = null;
    modal.classList.add("visible");
    enablePreviewCollapsibles(modal, true);
    if (trackerModalKey(row) === "support_email" && /^(?:INC\d+|C?\d{7,})$/i.test(row.id || "")) {
        const previewBody = modal.querySelector(".cc-preview-body");
        previewBody?.setAttribute("aria-busy", "true");
        previewBody?.insertAdjacentHTML("beforeend", '<div class="cc-preview-loading cc-preview-loading-overlay" data-preview-loading role="status">Loading&hellip;</div>');
        fetch(`/api/command-center/tracker-preview-links?source=SUPPORT&number=${encodeURIComponent(row.id)}`)
            .then(response => response.ok ? response.json() : { linked_records: [] })
            .then(data => {
                if (modal.dataset.previewRequest !== requestKey) return;
                modal._ccIncidentReport = data.incident_report || null;
                modal._ccIncidentReports = data.incident_reports || (data.incident_report ? [data.incident_report] : []);
                const latestCommunication = (data.communication_history || [])[0];
                const normalizedReference = String(row.id || "").replace(/^C/i, "").toLowerCase();
                const ownerRecord = (data.linked_records || []).find(record =>
                    String(record.number || "").replace(/^C/i, "").toLowerCase() === normalizedReference && record.owner
                ) || (data.linked_records || []).find(record => record.owner);
                const referenceRecord = (data.linked_records || []).find(record =>
                    String(record.number || "").replace(/^C/i, "").toLowerCase() === normalizedReference
                );
                const ownerField = modal.querySelector('[data-field="owner"]');
                if (ownerField) ownerField.textContent = ownerRecord?.owner || row.owner || "\u2014";
                const issueField = modal.querySelector('[data-field="title"]');
                if (issueField && referenceRecord?.subject) issueField.textContent = referenceRecord.subject;
                if (referenceRecord?.status) {
                    const referenceField = modal.querySelector('[data-field="id"]');
                    if (referenceField) {
                        referenceField.dataset.recordStatus = referenceRecord.status;
                        referenceField.insertAdjacentHTML("afterend", `<span class="cc-preview-linked-status cc-reference-status-under" data-status="${escapeQueueDetail(String(referenceRecord.status).toLowerCase())}">${escapeQueueDetail(referenceRecord.status)}</span>`);
                    }
                }
                const communicatorField = modal.querySelector('[data-field="created_by"]');
                if (communicatorField && latestCommunication?.author) communicatorField.textContent = cleanPreviewPersonName(latestCommunication.author);
                if (latestCommunication?.timestamp) {
                    const receivedField = modal.querySelector('[data-field="created"]');
                    if (receivedField) receivedField.textContent = previewTimestamp(latestCommunication.timestamp, "email");
                    const directionLabel = receivedField?.parentElement?.querySelector("span");
                    if (directionLabel) directionLabel.textContent = latestCommunication.direction === "Sent" ? "Sent" : "Received";
                }
                const markup = linkedRecordsMarkup(data.linked_records || [], row.id);
                const windchillMarkup = windchillReferencesMarkup(data.incident_report?.windchill_references || []);
                if ((markup || windchillMarkup) && modal.classList.contains("visible")) {
                    modal.querySelector(".cc-preview-fields")?.insertAdjacentHTML("beforeend", markup + windchillMarkup);
                }
                const incidentComments = data.incident_report?.additional_comments || [];
                const incidentWorkNotes = data.incident_report?.work_notes || [];
                const incidentActivity = [
                    ...incidentComments.map(entry => ({ ...entry, kind: "Additional comment" })),
                    ...incidentWorkNotes.map(entry => ({ ...entry, kind: "Work note" }))
                ].sort((left, right) => {
                    const leftTime = Date.parse(left.timestamp || "");
                    const rightTime = Date.parse(right.timestamp || "");
                    if (Number.isNaN(leftTime) && Number.isNaN(rightTime)) return 0;
                    if (Number.isNaN(leftTime)) return 1;
                    if (Number.isNaN(rightTime)) return -1;
                    return rightTime - leftTime;
                });
                const historyMarkup = supportCommunicationMarkup(data.communication_history || []);
                const rcaMarkup = incidentRcaMarkup(data.incident_reports || data.incident_report);
                const activityMarkup = incidentActivity.length
                    ? previewActivityMarkup(incidentActivity)
                    : "";
                if ((rcaMarkup || historyMarkup || activityMarkup) && modal.classList.contains("visible")) {
                    modal.querySelector(".cc-preview-fields")?.insertAdjacentHTML("afterend", `${rcaMarkup}${historyMarkup}${activityMarkup}`);
                }
                const category = String(modal.querySelector('[data-field="status"]')?.textContent || "");
                const reminderMarkup = supportReminderMarkup(latestCommunication, category);
                if (reminderMarkup && modal.classList.contains("visible")) {
                    modal.querySelector(".cc-preview-fields")?.insertAdjacentHTML("afterend", reminderMarkup);
                }
                enablePreviewCollapsibles(modal, false);
            })
            .catch(() => {})
            .finally(() => {
                if (modal.dataset.previewRequest !== requestKey) return;
                previewBody?.removeAttribute("aria-busy");
                previewBody?.querySelector("[data-preview-loading]")?.remove();
            });
    }
    return true;
}

function closeTrackerModal(target) {
    const modal = target?.classList?.contains("cc-tracker-modal")
        ? target
        : target?.closest?.(".cc-tracker-modal");
    modal?.classList.remove("visible");
}

async function openQueueDetailModal(row) {
    if (openTrackerModal(row)) return;
    const modal = document.getElementById(CASE_MODAL_IDS[caseModalKey(row)]);
    if (!modal) return;
    const source = queuePreviewSource(row);
    const requestKey = `${row.id || "case"}-${Date.now()}-${Math.random()}`;
    modal.dataset.previewRequest = requestKey;
    const link = modal.querySelector("[data-case-link]");
    const body = modal.querySelector("[data-case-body]");
    const attachmentButton = modal.querySelector("[data-preview-attachment]");
    if (attachmentButton) attachmentButton.hidden = true;
    modal.querySelector("[data-case-number]").textContent = row.id || "Details";
    link.href = row.url || "#";
    link.hidden = !row.url;
    body.innerHTML = '<div class="cc-preview-loading">Loading details\u2026</div>';
    modal.classList.add("visible");
    if (!source || !row.id) {
        renderQueueDetail({}, row, body, caseModalKey(row));
        return;
    }
    try {
        const response = await fetch(`/search/preview?source=${encodeURIComponent(source)}&number=${encodeURIComponent(row.id)}`);
        if (modal.dataset.previewRequest !== requestKey) return;
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        if (data.error) throw new Error(data.error);
        if (["incident", "ptc_case", "azure_bug", "azure_story"].includes(caseModalKey(row))) {
            try {
                const linkedResponse = await fetch(`/api/command-center/tracker-preview-links?source=${encodeURIComponent(source)}&number=${encodeURIComponent(row.id)}`);
                if (modal.dataset.previewRequest !== requestKey) return;
                if (linkedResponse.ok) {
                    const linkedData = await linkedResponse.json();
                    data.linked_records = linkedData.linked_records || [];
                    data.communication_history = linkedData.communication_history || [];
                    data.incident_report = linkedData.incident_report || null;
                    data.incident_reports = linkedData.incident_reports || (data.incident_report ? [data.incident_report] : []);
                }
            } catch (_) {
                data.linked_records = [];
            }
        }
        if (data.url) {
            link.href = data.url;
            link.hidden = false;
        }
        const attachmentButton=modal.querySelector("[data-preview-attachment]");
        if(attachmentButton) attachmentButton.hidden=!(source==="SNOW" && data.attachment_available);
        renderQueueDetail(data, row, body, caseModalKey(row));
    } catch (error) {
        if (modal.dataset.previewRequest === requestKey) renderQueueDetail({}, row, body, caseModalKey(row));
    }
}

function closeQueueDetailModal() {
    document.querySelectorAll(".cc-case-modal.visible").forEach(closeCaseModal);
}

document.addEventListener("keydown", event => {
    if (event.key === "Escape") {
        closeQueueDetailModal();
        document.querySelectorAll(".cc-tracker-modal.visible").forEach(closeTrackerModal);
    }
});

function initQueueFilterControls() {
    document.getElementById("statusFilterSelect").addEventListener("change", () => {
        clearKpiFilter();
        applyQueueFilters();
    });

    document.getElementById("personFilterSelect").addEventListener("change", () => {
        clearKpiFilter();
        applyQueueFilters();
    });

    const dateRangeSelect = document.getElementById("dateRangeSelect");
    const monthPicker = document.getElementById("monthPicker");
    const yearPicker = document.getElementById("yearPicker");
    const fromDatePicker = document.getElementById("fromDatePicker");
    const toDatePicker = document.getElementById("toDatePicker");
    const customRangeSep = document.getElementById("customRangeSep");

    dateRangeSelect.addEventListener("change", () => {
        clearKpiFilter();
        const val = dateRangeSelect.value;
        monthPicker.style.display = val === "month" ? "" : "none";
        yearPicker.style.display = val === "year" ? "" : "none";
        fromDatePicker.style.display = val === "custom" ? "" : "none";
        toDatePicker.style.display = val === "custom" ? "" : "none";
        customRangeSep.style.display = val === "custom" ? "" : "none";
        applyQueueFilters();
        reloadEsiData();
    });

    [monthPicker, yearPicker, fromDatePicker, toDatePicker].forEach(el => {
        el.addEventListener("change", () => {
            clearKpiFilter();
            applyQueueFilters();
        });
    });

    initKpiFilterTiles();
}

let queueTipTimer = null;
let queueTipIndex = 0;
let queueTipsPaused = false;
let queueTipsHoverPaused = false;

function updateQueueCarouselState() {
    const state = document.getElementById("ccCarouselState");
    if (!state) return;
    state.textContent = queueTipsPaused
        ? "Paused · click to play"
        : queueTipsHoverPaused
            ? "Paused while you’re reading"
            : "Playing · hover or click to pause";
}

function showLoadingTip(index, restartTimer = false) {
    const panel = document.getElementById("queueLoadingPanel");
    if (!panel) return;
    const tips = [...panel.querySelectorAll(".cc-loading-tip")];
    const dots = [...panel.querySelectorAll(".cc-loading-dots button, .cc-loading-dots span")];
    if (!tips.length) return;
    queueTipIndex = (index + tips.length) % tips.length;
    tips.forEach((tip, i) => tip.classList.toggle("is-active", i === queueTipIndex));
    dots.forEach((dot, i) => dot.classList.toggle("is-active", i === queueTipIndex));
    if (restartTimer && !queueTipsPaused && !queueTipsHoverPaused) restartQueueTipTimer();
}

function restartQueueTipTimer() {
    clearInterval(queueTipTimer);
    queueTipTimer = null;
    if (queueTipsPaused || queueTipsHoverPaused) return;
    queueTipTimer = setInterval(
        () => showLoadingTip(queueTipIndex + 1),
        getLoadingExperience().slide_seconds * 1000
    );
}

function showPreviousLoadingTip() { showLoadingTip(queueTipIndex - 1, true); }
function showNextLoadingTip() { showLoadingTip(queueTipIndex + 1, true); }

function toggleQueueTipsPlayback() {
    queueTipsPaused = !queueTipsPaused;
    if (queueTipsPaused) {
        clearInterval(queueTipTimer);
        queueTipTimer = null;
    } else if (!queueTipsHoverPaused) {
        restartQueueTipTimer();
    }
    updateQueueCarouselState();
}

function startQueueLoadingTips() {
    const panel = document.getElementById("queueLoadingPanel");
    if (!panel) return;
    panel.hidden = false;
    panel.classList.remove("is-error");
    panel.querySelector(".cc-loading-heading").textContent = getLoadingExperience().header;
    queueTipIndex = 0;
    queueTipsPaused = false;
    queueTipsHoverPaused = false;
    showLoadingTip(0);
    const carousel = document.getElementById("ccLoadingCarousel");
    if (carousel && !carousel.dataset.playbackBound) {
        carousel.dataset.playbackBound = "1";
        carousel.addEventListener("click", toggleQueueTipsPlayback);
        carousel.addEventListener("mouseenter", () => {
            queueTipsHoverPaused = true;
            clearInterval(queueTipTimer);
            queueTipTimer = null;
            updateQueueCarouselState();
        });
        carousel.addEventListener("mouseleave", () => {
            queueTipsHoverPaused = false;
            if (!queueTipsPaused) restartQueueTipTimer();
            updateQueueCarouselState();
        });
    }
    updateQueueCarouselState();
    restartQueueTipTimer();
}

function finishQueueLoading(errorMessage = "") {
    const panel = document.getElementById("queueLoadingPanel");
    clearInterval(queueTipTimer);
    queueTipTimer = null;
    if (!panel) return;
    if (errorMessage) {
        panel.classList.add("is-error");
        panel.querySelector(".cc-loading-heading").textContent = errorMessage;
        return;
    }
    panel.hidden = true;
}

async function loadWorkQueue(){
    startQueueLoadingTips();
    try {
        // Render the main queue as soon as it is ready. WM history is an
        // independent feed and must not leave the entire table blank if it
        // is slow or returns an error.
        const queueResponse = await fetch("/api/command-center/work-queue?all_time=1&include_summary=1");
        if (!queueResponse.ok) throw new Error(`Work queue HTTP ${queueResponse.status}`);
        const queuePayload = await queueResponse.json();
        allQueueRows = Array.isArray(queuePayload) ? queuePayload : (queuePayload.rows || []);
        if (!Array.isArray(queuePayload)) renderSummary(queuePayload.summary);
        populateFilterOptions(allQueueRows);
        initQueueFilterControls();
        applyQueueFilters();
        finishQueueLoading();

        try {
            const esiRange = selectedEsiDateRange();
            const wmResponse = await fetch(`/api/command-center/wm-table?esi_range=${encodeURIComponent(esiRange)}`);
            wmTableRows = wmResponse.ok ? await wmResponse.json() : [];
        } catch (wmError) {
            console.error("[Command Center] WM table load failed", wmError);
            wmTableRows = [];
        }
        applyQueueFilters();
    } catch (error) {
        console.error("[Command Center] Work queue load failed", error);
        finishQueueLoading("The work queue could not be loaded. Please try again in a moment.");
    }
}

function initials(name) {
    const parts = (name || "").trim().split(/\s+/).filter(Boolean);
    if (!parts.length) return "?";
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

// Backlog/Active/Blocked default to oldest-first (the longest-sitting item
// is the one to triage); Resolved defaults to newest-first (the most
// recently closed item is the interesting one). Per-column, user-toggleable
// from here — the server's own default sort (workload_service.py) matches
// this on first load, but everything past that is re-sorted client-side so
// toggling doesn't need a re-fetch.
const BOARD_DEFAULT_NEWEST_FIRST = { Backlog: false, Active: false, Blocked: false, Resolved: true };
const BOARD_COLUMNS = ["Backlog", "Active", "Blocked", "Resolved"];
let boardSortState = { ...BOARD_DEFAULT_NEWEST_FIRST };
let teamBoardLoaded = false;
let lastBoardData = {};
let openBoardCardKey = null;   // which card's detail modal is currently open, if any

function sortBoardItems(items, newestFirst) {
    return [...items].sort((a, b) => {
        const aAge = a.age_days, bAge = b.age_days;
        if (aAge === null || aAge === undefined) return 1;
        if (bAge === null || bAge === undefined) return -1;
        return newestFirst ? aAge - bAge : bAge - aAge;
    });
}

function buildBoardCard(item, colName) {

    const card =
        document.createElement("div");
    card.className = "cc-board-card";
    if (item.cancelled) card.classList.add("cc-board-card-cancelled");
    card.addEventListener("click", () => openBoardCardModal(item, colName));

    const top =
        document.createElement("div");
    top.className = "cc-card-top";

    const dot =
        document.createElement("span");
    dot.className = "cc-status-dot col-" + colName;

    const badge =
        document.createElement("span");
    badge.className = "cc-card-badge";
    badge.appendChild(
        document.createTextNode(`${item.source} · ${item.type}`)
    );

    if (item.id) {
        badge.appendChild(document.createTextNode(" · "));
        if (item.url) {
            const idLink = document.createElement("a");
            idLink.className = "cc-id-link";
            idLink.href = item.url;
            idLink.target = "_blank";
            idLink.rel = "noopener noreferrer";
            idLink.textContent = item.id;
            idLink.addEventListener("click", event => event.stopPropagation());
            badge.appendChild(idLink);
            if (item.archive_url) {
                const archive = document.createElement("a");
                archive.className = "cc-archive-retry";
                archive.href = item.archive_url;
                archive.target = "_blank";
                archive.rel = "noopener noreferrer";
                archive.title = "Active record not found? Try archived incident";
                archive.setAttribute("aria-label", "Try archived incident");
                archive.innerHTML = '<span class="common-archive-icon" aria-hidden="true"></span>';
                archive.addEventListener("click", event => event.stopPropagation());
                badge.appendChild(archive);
            }
        } else {
            badge.appendChild(document.createTextNode(item.id));
        }
    }

    top.appendChild(dot);
    top.appendChild(badge);

    const title =
        document.createElement("div");
    title.className = "cc-board-card-title";
    title.textContent = item.title || "(no title)";

    const meta =
        document.createElement("div");
    meta.className = "cc-board-card-meta";

    const avatar =
        document.createElement("span");
    avatar.className = "cc-avatar";
    avatar.textContent = initials(item.owner);
    avatar.title = item.owner || "Unassigned";

    const owner =
        document.createElement("span");
    owner.className = "cc-card-owner";
    owner.textContent = item.owner || "Unassigned";

    const ownerWrap =
        document.createElement("span");
    ownerWrap.style.display = "flex";
    ownerWrap.style.alignItems = "center";
    ownerWrap.style.gap = "6px";
    ownerWrap.style.overflow = "hidden";
    ownerWrap.appendChild(avatar);
    ownerWrap.appendChild(owner);

    const age =
        document.createElement("span");
    age.className = "cc-card-age";
    age.textContent =
        item.age_days === null || item.age_days === undefined
            ? ""
            : `${item.age_days}d`;

    meta.appendChild(ownerWrap);
    meta.appendChild(age);

    card.appendChild(top);
    card.appendChild(title);
    card.appendChild(meta);
    return card;
}

function renderBoardColumn(colName) {

    const col = document.querySelector(`#teamBoard .cc-board-col[data-col="${colName}"]`);
    if (!col) return;

    const items = sortBoardItems(lastBoardData[colName] || [], boardSortState[colName]);

    col.querySelector(".cc-board-count").textContent = items.length;

    const toggle = col.querySelector(".cc-sort-toggle");
    if (toggle) {
        toggle.textContent = boardSortState[colName] ? "↓ Newest" : "↑ Oldest";
        toggle.title = boardSortState[colName]
            ? "Showing newest first — click to show oldest first"
            : "Showing oldest first — click to show newest first";
    }

    const cardsEl = col.querySelector(".cc-board-cards");
    cardsEl.innerHTML = "";

    items.forEach(item => cardsEl.appendChild(buildBoardCard(item, colName)));
}

function toggleBoardSort(colName) {
    boardSortState[colName] = !boardSortState[colName];
    renderBoardColumn(colName);
}

async function loadTeamBoard() {

    const response =
        await fetch(
            "/api/command-center/board"
        );

    lastBoardData = await response.json();
    teamBoardLoaded = true;

    document.querySelectorAll("#teamBoard .cc-board-col").forEach(col => {
        renderBoardColumn(col.dataset.col);
    });

    // Keep the modal in sync if it's open across a refresh (e.g. after a
    // move) — find the same card by key in the freshly-loaded data and
    // re-render it; if it's gone (fell off a column, e.g. aged out of
    // Resolved), just close the modal rather than showing stale details.
    if (openBoardCardKey) {
        const found = BOARD_COLUMNS
            .map(col => (lastBoardData[col] || []).find(it => it.board_key === openBoardCardKey))
            .find(Boolean);
        if (found) {
            const col = BOARD_COLUMNS.find(c => (lastBoardData[c] || []).includes(found));
            openBoardCardModal(found, col);
        } else {
            closeBoardCardModal();
        }
    }
}

function openBoardCardModal(item, colName) {

    openBoardCardKey = item.board_key;

    document.getElementById("boardCardModalSource").textContent = `${item.source} · ${item.type}`;
    document.getElementById("boardCardModalCancelled").classList.toggle("hidden", !item.cancelled);
    document.getElementById("boardCardModalTitleFull").textContent = item.title || "(no title)";

    document.getElementById("boardCardModalOwner").textContent = item.owner || "Unassigned";
    document.getElementById("boardCardModalStatus").textContent = item.status || "—";
    document.getElementById("boardCardModalPriority").textContent = item.priority || "—";
    document.getElementById("boardCardModalCreated").textContent = item.created || "—";
    document.getElementById("boardCardModalAge").textContent =
        item.age_days === null || item.age_days === undefined ? "—" : `${item.age_days} day(s)`;

    const idField = document.getElementById("boardCardModalId");
    idField.innerHTML = "";
    if (item.url) {
        const link = document.createElement("a");
        link.href = item.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = item.id || "(open)";
        idField.appendChild(link);
    } else {
        idField.textContent = item.id || "—";
    }

    const previewModalId = TRACKER_MODAL_IDS[trackerModalKey(item)] || CASE_MODAL_IDS[caseModalKey(item)];
    if (previewModalId && document.getElementById(previewModalId)) {
        const previewLink = document.createElement("a");
        previewLink.href = "#";
        previewLink.className = "cc-board-preview-link";
        previewLink.textContent = "Preview details";
        previewLink.addEventListener("click", event => {
            event.preventDefault();
            closeBoardCardModal();
            openQueueDetailModal(item);
        });
        idField.appendChild(previewLink);
    }

    const buttonsEl = document.getElementById("boardCardModalMoveButtons");
    if (buttonsEl) {
        buttonsEl.innerHTML = "";

        if (window.CC_CAN_EDIT_BOARD) {
            BOARD_COLUMNS
                .filter(col => col !== colName)
                .forEach(col => {
                    const btn = document.createElement("button");
                    btn.className = "cc-card-modal-btn";
                    btn.textContent = `Move to ${col}`;
                    btn.onclick = () => moveBoardItem(item.board_key, col, false);
                    buttonsEl.appendChild(btn);
                });

            if (!item.cancelled) {
                const cancelBtn = document.createElement("button");
                cancelBtn.className = "cc-card-modal-btn cc-card-modal-btn-danger";
                cancelBtn.textContent = "Cancel";
                cancelBtn.onclick = () => moveBoardItem(item.board_key, "Resolved", true);
                buttonsEl.appendChild(cancelBtn);
            }

            if (item.has_override) {
                const resetBtn = document.createElement("button");
                resetBtn.className = "cc-card-modal-btn cc-card-modal-btn-ghost";
                resetBtn.textContent = "Reset to Automatic";
                resetBtn.onclick = () => clearBoardItemOverride(item.board_key);
                buttonsEl.appendChild(resetBtn);
            }
        }
    }

    document.getElementById("boardCardModalBackdrop").classList.remove("hidden");
}

function closeBoardCardModal() {
    openBoardCardKey = null;
    document.getElementById("boardCardModalBackdrop").classList.add("hidden");
}

// Moves the card in lastBoardData / the DOM immediately rather than
// re-fetching /api/command-center/board — that endpoint also runs
// maybe_send_support_email_alert() (command_center_routes.py's
// team_board()) before it responds, which can trigger a real Outlook COM
// send and block for a long time. That was fine when the endpoint was
// only hit once per page load; it made every single move/cancel click
// feel like it hung for minutes once this feature started re-fetching it
// on every action. The POST to /board/move itself is cheap (just writes a
// small JSON file) — only the unrelated GET was slow.
function applyBoardMoveLocally(key, stage, cancelled) {
    let item = null;
    let fromCol = null;

    for (const col of BOARD_COLUMNS) {
        const list = lastBoardData[col] || [];
        const idx = list.findIndex(it => it.board_key === key);
        if (idx !== -1) {
            item = list[idx];
            fromCol = col;
            list.splice(idx, 1);
            break;
        }
    }
    if (!item) return;

    item.cancelled = cancelled;
    item.has_override = true;

    lastBoardData[stage] = lastBoardData[stage] || [];
    lastBoardData[stage].push(item);

    renderBoardColumn(fromCol);
    if (stage !== fromCol) renderBoardColumn(stage);

    if (openBoardCardKey === key) {
        openBoardCardModal(item, stage);
    }
}

async function moveBoardItem(key, stage, cancelled) {
    try {
        const response = await fetch("/api/command-center/board/move", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ key, stage, cancelled })
        });
        const result = await response.json();
        if (!result.success) {
            alert("Could not move card: " + (result.message || "Unknown error"));
            return;
        }
        applyBoardMoveLocally(key, stage, cancelled);
    } catch (e) {
        alert("Could not move card: " + e.message);
    }
}

async function clearBoardItemOverride(key) {
    try {
        const response = await fetch("/api/command-center/board/move/clear", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ key })
        });
        const result = await response.json();
        if (!result.success) {
            alert("Could not reset card: " + (result.message || "Unknown error"));
            return;
        }
        await loadTeamBoard();
    } catch (e) {
        alert("Could not reset card: " + e.message);
    }
}

document.addEventListener(
    "DOMContentLoaded",
    () => {
        renderCcPreferencesUI();
        // Marks document.body once both KPI-tile fetches have actually
        // populated the DOM — the screenshot automation
        // (scripts/send_command_center_kpi_screenshot.py) polls this
        // instead of guessing a fixed sleep, since loadSummary()'s data
        // source is slow enough that a short sleep caught it mid-fetch
        // and screenshotted the tiles' hardcoded "0" placeholders.
        Promise.all([loadWorkQueue(), loadWmKpis()]).then(() => {
            document.body.setAttribute("data-kpi-ready", "1");
        });
    }
);

// Re-hit the summary endpoint periodically so the server-side Teams
// threshold check (in command_center_summary()) keeps running even when
// nobody is actively refreshing the page.
setInterval(loadSummary, 5 * 60 * 1000);

// Icon-only button — feedback is a brief color/tooltip change on the icon
// itself rather than a separate status label, to keep the top bar clean.
function _flashTeamsIcon(btn, ok, message) {
    btn.style.color = ok ? "#22c55e" : "#ef4444";
    btn.title = message;
    setTimeout(() => {
        btn.style.color = "";
        btn.title = "Post to Teams";
    }, 5000);
}

async function postToTeams() {

    const btn = document.getElementById("postToTeamsBtn");

    btn.disabled = true;
    btn.title = "Posting…";

    try {
        const response =
            await fetch(
                "/api/command-center/notify-teams",
                { method: "POST" }
            );

        const result = await response.json();

        _flashTeamsIcon(btn, result.success, result.success ? "Posted to Teams" : result.message);
    } catch (err) {
        _flashTeamsIcon(btn, false, "Failed to reach server");
    } finally {
        btn.disabled = false;
    }
}
