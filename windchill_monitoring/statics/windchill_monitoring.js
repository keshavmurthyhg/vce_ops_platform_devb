/**
 * windchill_monitoring.js — v14 CLEAN
 * No override chains. Single authoritative implementation.
 *
 * Toolbar: nav tabs + Refresh Data + OPS switcher
 * Sidebar: Run Now, Launch Edge, Collect Stats, Export
 *
 * Auto-refresh: Tx + WVS every 30 min · Worker CSV every 60 min
 * Alerts: Worker >40% · WVS Ready >750 growing · Executing stuck 3x
 * Footer timestamps: show automation run time (not CSV load time)
 */

// ── State ─────────────────────────────────────────────────────────────────────
let cachedTransactions      = [];
let cachedDashboardTransactions = [];
let cachedWvsQueue          = [];
let cachedWvsQueueSummary   = [];
let cachedWorkers           = [];
let cachedCadadminCheckouts = [];

// WVS alert state
let prevReadyCount     = 0;
let readyRisingCount   = 0;
let stuckExecutingHits = {};
let autoRefreshCount   = 0;

const WORKER_FAIL_THRESHOLD = 40.0;
const WVS_READY_THRESHOLD   = 750;
const WVS_STUCK_REFRESHES   = 3;

// Compress noisy raw object identifiers for mini-card display only — the
// full Transactions table always shows the original value untouched.
const MINI_ID_ABBREV = { "Scheduler MCN Planned Date Update": "MCN Scheduler" };
function shortenMiniId(value) {
    const v = (value || "").trim();
    if (!v) return v;
    if (MINI_ID_ABBREV[v]) return MINI_ID_ABBREV[v];
    const m = v.match(/^wt\.\w+\.WT(\w+):(\d+)/);
    if (m) return m[1].charAt(0).toUpperCase() + m[2];
    return v;
}

// Automation preferences (loaded from server, controls per-tracker
// interval/enabled/pause + KPI-click behavior). See wmPreferences section
// near the bottom of this file.
let wmPrefs = null;
let wmSeenTrackerRuns = {};
let wmCompletionSyncBusy = false;
let wmSeenWorkerSnapshot = "";
let wmLastWorkerAlertFingerprint = "";
let wmScheduledRunActive = false;
let wmScheduledRunStartedAt = null;

function wmWorkerSnapshotFingerprint(rows) {
    return JSON.stringify(rows || []);
}

// ── Automation permission gate ────────────────────────────────────────────────
// window.WM_CAN_AUTOMATE is set server-side (windchill_monitoring.html) from
// the logged-in user's module capability. Live scraping endpoints 403 for
// anyone without full_control — read-only accounts only ever see whatever an
// admin's session last wrote to the shared history CSVs. Gate client-side so
// those accounts get a clear message instead of a silently-swallowed 403 and
// a table that never updates.
function wmAutomationBlocked(actionLabel) {
    if (window.WM_CAN_AUTOMATE !== false) return false;
    updateLocalStatus(STATUS_MESSAGES.WARNING,
        `Read-only account — ${actionLabel} requires an admin. Showing last saved data.`,
        "warning");
    return true;
}

// ── Processing status bar ─────────────────────────────────────────────────────
// Wires to the common main.html IDs: statusMessage, progressWrapper,
// progressFill, progressText — same elements used by common.js.
// States:
//   "processing" → orange bar, blinking animation, shows wrapper
//   "completed"  → green bar, stable, auto-hides after 2 s
//   "failed"     → red bar, blinking animation, auto-hides after 3 s
//   "warning"    → orange bar, stable, auto-hides after 3 s
//   (other/reset)→ hides wrapper, resets bar
function updateLocalStatus(msg, detail, state) {
    const statusEl  = document.getElementById("statusMessage");
    const wrapper   = document.getElementById("progressWrapper");
    const fill      = document.getElementById("progressFill");
    const textEl    = document.getElementById("progressText");

    // Always update status text
    if (statusEl) statusEl.innerText = msg || "";
    if (textEl)   textEl.innerText   = detail || "";

    if (!fill || !wrapper) return;

    // Remove any existing state classes
    fill.classList.remove("wm-bar-processing", "wm-bar-completed", "wm-bar-failed");

    if (state === "processing") {
        wrapper.classList.remove("hidden");
        fill.style.width = "70%";
        fill.style.background = "";        // let CSS class set colour
        fill.classList.add("wm-bar-processing");

    } else if (state === "completed") {
        wrapper.classList.remove("hidden");
        fill.style.width = "100%";
        fill.style.background = "";
        fill.classList.add("wm-bar-completed");
        setTimeout(() => {
            wrapper.classList.add("hidden");
            fill.style.width = "0%";
            fill.classList.remove("wm-bar-completed");
        }, 2000);

    } else if (state === "failed") {
        wrapper.classList.remove("hidden");
        fill.style.width = "100%";
        fill.style.background = "";
        fill.classList.add("wm-bar-failed");
        setTimeout(() => {
            wrapper.classList.add("hidden");
            fill.style.width = "0%";
            fill.classList.remove("wm-bar-failed");
        }, 3000);

    } else if (state === "warning") {
        wrapper.classList.remove("hidden");
        fill.style.width = "100%";
        fill.style.background = "#f97316";
        setTimeout(() => {
            wrapper.classList.add("hidden");
            fill.style.width = "0%";
            fill.style.background = "";
        }, 3000);

    } else {
        // idle / reset
        wrapper.classList.add("hidden");
        fill.style.width = "0%";
        fill.style.background = "";
    }
}

// ── Sidebar + section nav ─────────────────────────────────────────────────────
function showSidebarSection(id, el) {
    document.querySelectorAll(".dock-section").forEach(s => s.style.display = "none");
    const t = document.getElementById(id);
    if (t) t.style.display = "block";
    document.querySelectorAll(".dock-item").forEach(i => i.classList.remove("active-dock"));
    if (el) el.classList.add("active-dock");
}

function showSection(name) {
    document.querySelectorAll(".operations-section").forEach(el => el.style.display = "none");
    // Deactivate all nav tabs (both .wm-tab and .tracker-btn variants)
    document.querySelectorAll(".wm-tab, .tracker-btn").forEach(b => b.classList.remove("active"));
    const sec = document.getElementById(name + "Section");
    const btn = document.getElementById(name + "ToolbarBtn");
    if (sec) sec.style.display = "flex";
    if (btn) btn.classList.add("active");
    document.dispatchEvent(new CustomEvent("wm:section-change", { detail: { button: btn } }));
    if (name === "dashboard") closeFlyPanel();
}

// ── Utilities ─────────────────────────────────────────────────────────────────
function fmtDate(raw) {
    if (!raw || raw === "N/A") return raw || "N/A";
    if (window.DashboardUI) return window.DashboardUI.formatDateTime(raw);
    const dt = new Date(raw.replace(/ (CEST|CET|UTC|EST|PST|BST)$/, "").replace(" ", "T"));
    if (isNaN(dt)) return raw;
    const M = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
    return `${String(dt.getDate()).padStart(2,"0")}-${M[dt.getMonth()]}-${dt.getFullYear()} `
         + `${String(dt.getHours()).padStart(2,"0")}:${String(dt.getMinutes()).padStart(2,"0")} CET`;
}

function setBtn(id, text, disabled) {
    const b = document.getElementById(id);
    if (b) { b.textContent = text; b.disabled = disabled; }
}

function setEl(id, val) { const e = document.getElementById(id); if (e) e.textContent = val; }

// Detail-table KPI chips are filters, not only counters. Event delegation is
// intentional: every tracker renderer replaces its KPI bar during refresh.
const _wmTableKpiSelection = {};
const _wmFailureFilters = { days: 7, target: null };

function _wmTransactionDate(row) {
    const raw = String(row?.time || "").trim()
        .replace(/\s+(CEST|CET|UTC|EST|PST|BST)$/i, "")
        .replace(" ", "T");
    const date = new Date(raw);
    return isNaN(date.getTime()) ? null : date;
}

function _wmTransactionIdentity(row) {
    const day = String(row?.time || "").trim().slice(0, 10);
    const object = String(row?.object || "").trim().toUpperCase();
    const fallback = `TX:${String(row?.tx_id || "").trim()}`;
    return `${day}|${object && object !== "N/A" ? object : fallback}`;
}

function _wmIsReportableTransaction(row) {
    const empty = value => {
        const normalized = String(value || "").trim();
        return !normalized || normalized === "N/A" || normalized === "null" ||
            normalized === "—" || normalized === "â€”";
    };
    return !empty(row?.object) || !empty(row?.notes);
}

function _wmFailureRows(days, target) {
    const dayCount = Number(days);
    const cutoff = dayCount > 0 ? new Date() : null;
    if (cutoff) {
        cutoff.setHours(0, 0, 0, 0);
        cutoff.setDate(cutoff.getDate() - (dayCount - 1));
    }
    const wantedTarget = target ? String(target).toUpperCase() : null;
    return cachedTransactions.filter(row => {
        const date = _wmTransactionDate(row);
        const rowTarget = String(row.target || "UNKNOWN").trim().toUpperCase() || "UNKNOWN";
        return (!cutoff || !date || date >= cutoff) && (!wantedTarget || rowTarget === wantedTarget);
    });
}

function _wmApplyFailureFilters() {
    const body = document.getElementById("transactionsBody");
    if (!body) return;
    const visible = new Set(_wmFailureRows(_wmFailureFilters.days, _wmFailureFilters.target));
    body.querySelectorAll("tr.tx-compact-row").forEach((row, index) => {
        row.style.display = visible.has(cachedTransactions[index]) ? "" : "none";
    });
}

function _wmKpiRowValue(section, row) {
    if (section === "failure") return (row.cells[2]?.innerText || "UNKNOWN").trim().toUpperCase();
    if (section === "worker") {
        const badge = row.cells[0]?.querySelector(".ops-type-pill, .wk-q-badge");
        return (badge?.textContent || _workerQueue(row.cells[0]?.innerText || "")).trim().toUpperCase();
    }
    if (section === "wvs") return (row.cells[3]?.innerText || "").trim().toUpperCase();
    return "ALL";
}

function _wmApplyKpiFilter(section, value) {
    const bodyIds = { failure:"transactionsBody", worker:"workerStatsBody", wvs:"wvsQueueBody", cadadmin:"cadadminCheckoutBody" };
    const body = document.getElementById(bodyIds[section]);
    if (!body) return;
    _wmTableKpiSelection[section] = value;
    const bodies = section === "worker"
        ? [body, document.getElementById("authoringApplicationStatsBody")].filter(Boolean)
        : [body];
    bodies.forEach(filterBody => filterBody.querySelectorAll("tr").forEach(row => {
        const rowValue = section === "worker" && row.dataset.kpiValue
            ? row.dataset.kpiValue.toUpperCase()
            : _wmKpiRowValue(section, row);
        const matches = value == null || rowValue === value ||
            (section === "wvs" && value === "FAILED" && rowValue.includes("FAIL"));
        row.style.display = matches ? "" : "none";
    }));
}

document.addEventListener("click", function(event) {
    const chip = event.target.closest(".ops-section-kpi-bar .ops-kpi-chip");
    if (!chip) return;
    const bar = chip.closest(".ops-section-kpi-bar");
    const sections = { failureKpiBar:"failure", workerKpiBar:"worker", wvsKpiBar:"wvs", cadadminKpiBar:"cadadmin" };
    const section = sections[bar.id];
    if (!section) return;

    if (section === "failure" && chip.dataset.filterKind) {
        if (chip.dataset.filterKind === "total") {
            _wmFailureFilters.days = 0;
            _wmFailureFilters.target = null;
        } else if (chip.dataset.filterKind === "days") {
            _wmFailureFilters.days = Number(chip.dataset.filterValue) || 7;
        } else if (chip.dataset.filterKind === "target") {
            const target = (chip.dataset.filterValue || "").toUpperCase();
            _wmFailureFilters.target = _wmFailureFilters.target === target ? null : target;
        }
        _updateWmTxKpiBar();
        _wmApplyFailureFilters();
        return;
    }

    const label = (chip.querySelector(".ops-kpi-chip-lbl")?.textContent || "").trim();
    let value = (chip.dataset.kpiValue || label).trim().toUpperCase();
    if (section === "worker") {
        const aliases = { HUGEASM:"CATIAHUGEASM", ATB:"CATIAATB", CATIA:"CATIAQUEUE", CREO:"CREOQUEUE", OFFICE:"OFFICEQUEUE" };
        value = aliases[value] || value;
    }
    if (section === "wvs") {
        const aliases = { SUCCESSFUL:"JOB SUCCESSFUL", FAILED:"FAILED" };
        value = aliases[value] || value;
    }
    const isTotal = chip.classList.contains("ops-kpi-chip-total") || /^(TOTAL|TOTAL \(ALL\)|WORKERS|CHECKED OUT|FILTERED)$/.test(value);
    const next = isTotal || _wmTableKpiSelection[section] === value ? null : value;
    bar.querySelectorAll(".ops-kpi-chip").forEach(item => item.classList.remove("active"));
    if (next == null) bar.querySelector(".ops-kpi-chip-total, .ops-kpi-chip")?.classList.add("active");
    else chip.classList.add("active");
    _wmApplyKpiFilter(section, next);
});

// ── Click-to-open in Windchill (Transactions / Cadadmin Checkout) ────────────
// No OID is captured for these rows, so a direct deep link isn't possible —
// copy the number to the clipboard and open Windchill's home page, where the
// user pastes it into the global search box (matches the existing manual
// lookup workflow). Search-by-number can match several related objects
// (part, drawing, CAD file, version report), so the search box alone never
// resolves straight to one object — the matching row in the results table
// still has to be clicked to land on the real object with its resolved OID.
const WINDCHILL_HOME_URL = "https://vcewindchill.got.volvo.net/Windchill";

function _jsEsc(s) { return String(s == null ? "" : s).replace(/'/g, "\\'"); }

function _htmlEsc(s) {
    return String(s == null ? "" : s)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

function wmObjectLinksHtml(value) {
    const objects = String(value || "").split(/\s*;\s*/).map(v => v.trim()).filter(Boolean);
    return objects.map(object =>
        `<span class="wc-open-link tx-object-link" title="${_htmlEsc(object)} — click to open in Windchill" onclick="wmOpenInWindchill('${_jsEsc(object)}')">${_htmlEsc(object)}</span>`
    ).join('<span class="tx-object-separator">; </span>');
}

function wmOpenInWindchill(number) {
    if (!number || number === "—" || number === "-" || number === "N/A") return;
    // The Transactions view's "Object" column comes straight from Windchill's
    // own transaction tree UI, which sometimes packs it as
    // "<number>, <name>, <project>, <version>" instead of a bare number —
    // only the leading number/part-number token (e.g. "56726158" or
    // "14680944.CATPart") is useful pasted into Windchill's search box, so
    // strip anything from the first comma/whitespace onward before copying.
    // Cadadmin Checkout numbers are already bare, so this is a no-op there.
    const cleanNumber = (number.match(/^[^\s,]+/) || [number])[0];
    // Copy BEFORE opening the new tab — window.open() shifts focus away
    // from this page, and the execCommand('copy') fallback (used on
    // plain-HTTP origins where navigator.clipboard doesn't exist) only
    // works while this document still has focus.
    const copyPromise = copyToClipboard(cleanNumber);
    window.open(WINDCHILL_HOME_URL, "_blank");
    copyPromise.then(ok => {
        if (typeof _showToast !== "function") return;
        _showToast(ok
            ? `Copied "${cleanNumber}" — paste into Windchill's search box, press Enter, then click the matching row in the results`
            : `Couldn't copy "${cleanNumber}" automatically — select and copy it manually, then paste into Windchill's search box`,
        ok ? "info" : "warning");
    });
}
function nowTime() {
    const now = new Date();
    return now.toLocaleDateString("en-GB", { day:"2-digit", month:"short", year:"numeric" })
        + ", " + now.toLocaleTimeString("en-GB", { hour:"2-digit", minute:"2-digit" });
}

/* Persist footer timestamps across browser refreshes */
const _FOOTER_STORAGE_PREFIX = "wm_ft_v2_";
const _FOOTER_IDS = [
    "coreFooterTime", "wvsFooterTime", "workerFooterTime", "cadadminFooterTime",
    "changeReportFooterTime", "distTargetFooterTime", "onrCacheFooterTime"
];
function setFooterTime(id, val) {
    setEl(id, val);
    try { localStorage.setItem(_FOOTER_STORAGE_PREFIX + id, val); } catch (_) {}
}

// Footer timestamps must reflect when the data was actually last scraped by
// automation, not when this browser happened to load/refresh the page —
// Refresh Data just re-reads the shared history CSVs, it doesn't run
// anything. Each row already carries its own scrape timestamp (collected_at
// for transactions, captured_at for WVS/workers, capture_timestamp for
// cadadmin — see windchill_routes.py/_stamp_worker_ts and the scraper
// modules), so pull the newest one out of whatever rows we just rendered.
function _formatWmFooterDate(date) {
    const zoneParts = (timeZone) => {
        const parts = Object.fromEntries(
            new Intl.DateTimeFormat("en-GB", {
                timeZone, day: "2-digit", month: "2-digit", year: "numeric",
                hour: "2-digit", minute: "2-digit", hour12: false
            })
                .formatToParts(date).map(({type, value}) => [type, value])
        );
        return parts;
    };
    const eu = zoneParts("Europe/Berlin");
    const ist = zoneParts("Asia/Kolkata");
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
        "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    const istDate = `${ist.day}-${months[Number(ist.month) - 1]}-${ist.year}`;
    const euDateKey = `${eu.year}-${eu.month}-${eu.day}`;
    const istDateKey = `${ist.year}-${ist.month}-${ist.day}`;
    // Between IST midnight and the EU rollover (03:30 during CEST, 04:30
    // during CET), the European clock is still on the previous date.
    const previousDay = euDateKey < istDateKey ? " −1d" : "";
    return `${istDate} · ${eu.hour}:${eu.minute} CET${previousDay} | ${ist.hour}:${ist.minute} IST`;
}
function footerNowTime() {
    return _formatWmFooterDate(new Date());
}
function _parseWmTimestamp(raw) {
    if (!raw) return null;
    let value = String(raw).trim();
    value = value
        .replace(/\s+CEST$/i, "+02:00")
        .replace(/\s+CET$/i, "+01:00")
        .replace(/\s+IST$/i, "+05:30")
        .replace(/\s+UTC$/i, "Z")
        .replace(" ", "T");
    // Timestamp strings written without a zone come from this server and are
    // local IST values. Make that explicit instead of letting each browser
    // reinterpret them in its own local time zone.
    if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?$/.test(value)) {
        value += "+05:30";
    }
    const date = new Date(value);
    return isNaN(date.getTime()) ? null : date;
}
function _fmtRowTs(raw) {
    const date = _parseWmTimestamp(raw);
    return date ? _formatWmFooterDate(date) : null;
}
function _formatCadadminCheckoutDate(raw) {
    if (!raw) return "—";
    const value = String(raw).trim();
    // Preserve the Windchill wall-clock time and its source time-zone label.
    const match = value.match(/^(\d{4})-(\d{2})-(\d{2})[T\s]+(\d{2}):(\d{2})(?::\d{2})?(?:\s*(CET|CEST|IST|UTC|Z))?$/i);
    if (!match) return value;
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
        "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    const month = months[Number(match[2]) - 1];
    if (!month) return value;
    const zone = match[6] ? ` ${match[6].toUpperCase()}` : "";
    return `${match[3]}-${month}-${match[1]} ${match[4]}:${match[5]}${zone}`;
}
function latestRunTime(rows, fields, dualZone = true) {
    let best = null;
    (rows || []).forEach(r => {
        for (const f of fields) {
            const v = r && r[f];
            if (v && (!best || String(v) > best)) { best = String(v); break; }
        }
    });
    if (dualZone) return _fmtRowTs(best);
    const date = _parseWmTimestamp(best);
    return date ? date.toLocaleDateString("en-GB", {day:"2-digit", month:"short", year:"numeric"})
        + ", " + date.toLocaleTimeString("en-GB", {hour:"2-digit", minute:"2-digit"}) : null;
}
function restoreFooterTimes() {
    _FOOTER_IDS.forEach(id => {
        try {
            const saved = localStorage.getItem(_FOOTER_STORAGE_PREFIX + id);
            if (saved) setEl(id, saved);
        } catch (_) {}
    });
}

// Keep every open WM tab in sync. Only the tab that wins the scheduler's
// localStorage lock performs the automation; setFooterTime writes the result
// to localStorage, and the other tabs receive that completion immediately.
window.addEventListener("storage", event => {
    if (!event.key || !event.key.startsWith(_FOOTER_STORAGE_PREFIX) || !event.newValue) return;
    const id = event.key.slice(_FOOTER_STORAGE_PREFIX.length);
    if (_FOOTER_IDS.includes(id)) setEl(id, event.newValue);
});

function showSidebarStatus(html, cls) {
    const box = document.getElementById("automationStatus");
    if (!box) return;
    box.style.display = "block";
    box.className = "filter-status-box " + (cls || "filter-status-running");
    box.innerHTML = html;
}

// ── Alert popup ───────────────────────────────────────────────────────────────
function showAlert(icon, title, bodyHtml, headerBg) {
    setEl("alertIcon",  icon);
    setEl("alertTitle", title);
    const b = document.getElementById("alertBody");
    if (b) b.innerHTML = bodyHtml;
    const h = document.getElementById("alertHeader");
    if (h) h.style.background = headerBg || "#fef2f2";
    const o = document.getElementById("alertOverlay");
    if (o) o.style.display = "flex";
}
function closeAlert() { const o = document.getElementById("alertOverlay"); if (o) o.style.display = "none"; }

// ── Worker alerts ─────────────────────────────────────────────────────────────
function _workerValue(worker, keys, fallback = "—") {
    for (const key of keys) {
        const value = worker && worker[key];
        if (value !== undefined && value !== null && String(value).trim() !== "") return value;
    }
    return fallback;
}

// Worker rows come from both the live Windchill grid and the normalized
// history CSV. Keep their two field-name conventions from changing the alert.
function _workerStats(worker) {
    return {
        name: _workerValue(worker, ["name", "Worker Name", "worker_name"], "Unknown"),
        total: _workerValue(worker, ["total", "Total Jobs", "total_jobs"]),
        failed: _workerValue(worker, ["failed", "Failed Jobs", "failed_jobs"]),
        success: _workerValue(worker, ["success", "Successful Jobs", "successful_jobs"]),
        failedPct: _workerValue(worker, ["failed_pct", "% Failed Jobs", "failed_percent"], "0"),
        successPct: _workerValue(worker, ["success_pct", "% Successful Jobs", "success_percent"]),
        busyTime: _workerValue(worker, ["busy_time", "Busy Time"]),
    };
}

function _workerTypeBadge(name) {
    const queue = _workerQueue(name);
    if (queue === "CATIAATB") return "ATB";
    if (queue === "CATIATWXQUEUE") return "TWX";
    if (queue === "CATIAQUEUE" || queue === "CATIAHUGEASM") return "Catia";
    if (queue === "CREOQUEUE" || queue === "CREOILLUSTRATE") return "Creo";
    if (queue === "OFFICEQUEUE") return "Office";
    if (queue === "THUMBNAIL") return "Thumbnail";
    return "Other";
}

function checkWorkerAlerts(workers) {
    const high = workers.filter(w => parseFloat(_workerStats(w).failedPct) > WORKER_FAIL_THRESHOLD);
    const badge = document.getElementById("workerAlertBadge");
    if (badge) badge.style.display = high.length > 0 ? "block" : "none";
    if (high.length === 0) return;
    // The worker tracker is rendered once when it finishes and again when the
    // complete Page 1 run is published. Those payloads use different field
    // names but represent the same snapshot, so only open one modal.
    const alertFingerprint = JSON.stringify(high.map(w => {
        const stats = _workerStats(w);
        const canonicalNumber = value => {
            const parsed = parseFloat(value);
            return Number.isNaN(parsed) ? String(value).trim() : String(parsed);
        };
        return [String(stats.name).trim().toLowerCase(), canonicalNumber(stats.total),
            canonicalNumber(stats.failed), canonicalNumber(stats.failedPct)];
    }).sort((a, b) => String(a[0]).localeCompare(String(b[0]))));
    if (alertFingerprint === wmLastWorkerAlertFingerprint) return;
    wmLastWorkerAlertFingerprint = alertFingerprint;
    const list = high.map(w => {
        const stats = _workerStats(w);
        const fp = parseFloat(stats.failedPct);
        const type = _workerTypeBadge(stats.name);
        return `<div class="wm-alert-worker-row">
            <span class="wm-alert-worker-identity">
                <span class="wm-alert-worker-name">${stats.name}</span>
                <span class="wm-alert-worker-type wm-alert-worker-type-${type.toLowerCase()}">${type}</span>
            </span>
            <span class="wm-alert-worker-pct">⚠ ${fp.toFixed(2)}% failed</span>
            <span class="wm-alert-worker-detail">Total: ${stats.total} · Failed: ${stats.failed}</span>
        </div>`;
    }).join("");
    showAlert("🚨", "High Worker Failure Rate Detected",
        `<p class="wm-alert-intro">${high.length} worker node${high.length>1?"s":""} exceed the
         <strong>${WORKER_FAIL_THRESHOLD}% failure threshold</strong>:</p>
         <div class="wm-alert-worker-list">${list}</div>
         <p class="wm-alert-action">Check the <strong>Workers</strong> tab for full details.</p>`,
        "#fef2f2");
}

// ── WVS alerts ────────────────────────────────────────────────────────────────
function checkWvsAlerts(queue) {
    const readyJobs     = queue.filter(q => (q.status || "").toUpperCase() === "READY");
    const executingJobs = queue.filter(q => (q.status || "").toUpperCase() === "EXECUTING");
    const readyCount    = readyJobs.length;
    const wvsBadge      = document.getElementById("wvsAlertBadge");

    if (readyCount > WVS_READY_THRESHOLD) {
        if (readyCount > prevReadyCount) readyRisingCount++;
        if (wvsBadge) wvsBadge.style.display = "inline";
        if (readyRisingCount >= 2) {
            showAlert("⚡", "WVS Ready Queue Overload",
                `<p class="wm-alert-intro">The WVS <strong>Ready</strong> queue has exceeded
                 <strong>${WVS_READY_THRESHOLD} jobs</strong> and is growing after
                 ${readyRisingCount} consecutive auto-refreshes.</p>
                 <div class="wm-alert-stat-row">
                     <span class="wm-alert-stat-num">${readyCount}</span>
                     <span class="wm-alert-stat-lbl">Ready jobs currently queued</span>
                 </div>
                 <p class="wm-alert-action">Check worker capacity — queue may be backing up.</p>`,
                "#fef9c3");
        }
    } else {
        readyRisingCount = 0;
        if (wvsBadge) wvsBadge.style.display = "none";
    }
    prevReadyCount = readyCount;

    if (autoRefreshCount > 0) {
        const newStuck = {};
        executingJobs.forEach(j => {
            const key = `${j.queue}|${j.job}`;
            newStuck[key] = (stuckExecutingHits[key] || 0) + 1;
        });
        stuckExecutingHits = newStuck;
        const stuck = executingJobs.filter(j => {
            const key = `${j.queue}|${j.job}`;
            return (stuckExecutingHits[key] || 0) >= WVS_STUCK_REFRESHES;
        });
        if (stuck.length > 0) {
            const stuckList = stuck.map(j =>
                `<div class="wm-alert-worker-row">
                    <span class="wm-alert-worker-name">${j.queue}</span>
                    <span class="wm-alert-worker-pct">Job: ${j.job}</span>
                    <span class="wm-alert-worker-detail">${(j.name||"").substring(0,40)} · ${j.user||""}</span>
                </div>`
            ).join("");
            showAlert("⏱️", "Stuck Executing Jobs Detected",
                `<p class="wm-alert-intro">${stuck.length} job${stuck.length>1?"s":""} ha${stuck.length>1?"ve":"s"} been
                 <strong>Executing</strong> unchanged for <strong>${WVS_STUCK_REFRESHES}+ auto-refreshes</strong>:</p>
                 <div class="wm-alert-worker-list">${stuckList}</div>
                 <p class="wm-alert-action">These jobs may be stalled. Consider checking the worker or resubmitting.</p>`,
                "#f0fdf4");
        }
    }
}

// ── Stale worker stats check ──────────────────────────────────────────────────
function checkWorkerStatsAge(workers) {
    if (!workers || workers.length === 0) return;
    let latestTs = null;
    workers.forEach(w => {
        const ts = w.captured_at || w.capture_timestamp || "";
        if (ts && (!latestTs || ts > latestTs)) latestTs = ts;
    });
    if (!latestTs) return;
    const lastUpdate = new Date(latestTs.replace(" ", "T"));
    if (isNaN(lastUpdate)) return;
    const ageMs  = Date.now() - lastUpdate.getTime();
    const ageMin = Math.round(ageMs / 60000);
    if (ageMs > 60 * 60 * 1000) {
        const ageHrs    = Math.floor(ageMin / 60);
        const ageMinRem = ageMin % 60;
        const ageStr    = ageHrs > 0 ? `${ageHrs}h ${ageMinRem}m` : `${ageMin} minutes`;
        const dash = document.getElementById("dashWorkerContainer");
        if (dash) {
            const old = dash.querySelector(".wm-stale-banner");
            if (old) old.remove();
            const banner = document.createElement("div");
            banner.className = "wm-stale-banner";
            banner.innerHTML = `⚠️ Worker stats are <strong>${ageStr} old</strong> (last: ${latestTs}).
                Click <strong>Collect Stats</strong> in sidebar to refresh.`;
            dash.insertBefore(banner, dash.firstChild);
        }
        const badge = document.getElementById("workerAlertBadge");
        if (badge && badge.style.display === "none") {
            badge.style.display = "block";
            badge.textContent   = `⏰ Stats ${ageStr} old`;
            badge.style.background = "#fef9c3";
            badge.style.color      = "#92400e";
        }
    }
}

function showWorkerStaleWarning(workers, message) {
    const lastSuccess = latestRunTime(workers || [], ["captured_at", "capture_timestamp"], false);
    const dash = document.getElementById("dashWorkerContainer");
    if (dash) {
        const old = dash.querySelector(".wm-stale-banner");
        if (old) old.remove();
        const banner = document.createElement("div");
        banner.className = "wm-stale-banner";
        banner.innerHTML = `⚠️ Latest collection failed. Showing the previous successful data${lastSuccess ? ` from <strong>${lastSuccess}</strong>` : ""}.`;
        banner.title = message || "The latest worker-stat collection did not return data.";
        dash.insertBefore(banner, dash.firstChild);
    }
    const badge = document.getElementById("workerAlertBadge");
    if (badge) {
        badge.style.display = "block";
        badge.textContent = `⚠ Showing last successful run${lastSuccess ? `: ${lastSuccess}` : ""}`;
        badge.style.background = "#fef9c3";
        badge.style.color = "#92400e";
    }
}

// ── Render: Worker Stats ──────────────────────────────────────────────────────

// Worker queue name classification
// Based on production worker table:
//   vm1480, vm1481             → CATIATXQUEUE
//   vm1482-1485                → CATIAQUEUE
//   vm1486-1488                → CATIAHUGEASM
//   vm1602, vm1603, vm1604     → CATIAQUEUE
//   vm1605                     → CATIAHUGEASM
//   13403-x, 13404-x           → CREOQUEUE
//   15670 (OFFICE suffix)      → OFFICEQUEUE
//   15670-1-THUMBNAIL          → THUMBNAIL
//   15669/15666 (ILLUSTRATE)   → CREOILLUSTRATE
//   18415-x, 19368-x           → CATIAATB
function _workerQueue(name) {
    const n = (name || "").toLowerCase();
    const configured = ((window.MONITORING_ENTITIES || {}).workers || []).find(function(worker) {
        return String(worker.name || "").toLowerCase() === n;
    });
    if (configured && configured.queue) return configured.queue;
    // Exact number matches first (most specific)
    if (/wvm1(480|481)/.test(n)) return "CATIATWXQUEUE";
    if (/wvm1(486|487|488|605)/.test(n)) return "CATIAHUGEASM";
    if (/wvm1(482|483|484|485|602|603|604)/.test(n)) return "CATIAQUEUE";
    // segotwvm catch-all
    if (n.includes("wvm")) return "CATIAQUEUE";
    // Production workers
    if (n.includes("13403") || n.includes("13404")) return "CREOQUEUE";
    if (n.includes("18415") || n.includes("19368")) return "CATIAATB";
    if (n.includes("thumbnail")) return "THUMBNAIL";
    if (n.includes("15669") || n.includes("15666") || n.includes("illustrat")) return "CREOILLUSTRATE";
    if (n.includes("15670") || n.includes("office")) return "OFFICEQUEUE";
    return "OTHER";
}

const QUEUE_COLORS = {
    CREOQUEUE      : "#3b82f6",
    CATIAATB       : "#8b5cf6",
    CATIAQUEUE     : "#f59e0b",
    CATIAHUGEASM   : "#ef4444",
    OFFICEQUEUE    : "#16a34a",
    CATIATWXQUEUE  : "#06b6d4",
    THUMBNAIL      : "#ec4899",
    CREOILLUSTRATE : "#14b8a6",
    OTHER          : "#a3e635",
};

function _workerShortName(name) {
    const fullName = name || "";
    const shortName = fullName
        .replace(/\.got\.volvo\.net.*$/i, "")
        .replace(/\.vcn\.ds\.volvo\.net.*$/i, "")
        .replace(/-(?:PROE|CATIAV5|THUMBNAIL|ILLUSTRATE|OFFICE):\d+$/i, "")
        .replace(/^segotwvm/i, "vm")
        .replace(/^segotn/i,   "")
        .replace(/^segotw/i,   "w")
        .trim();
    return shortName || fullName.split(".")[0];
}

function renderWorkerStats(workers) {
    cachedWorkers = workers;
    // Remove non-worker rows (e.g. "Worker Utilization" header row from scraper)
    workers = (workers || []).filter(function(w) {
        const n = (w.name || w["Worker Name"] || "").toLowerCase();
        const registered = ((window.MONITORING_ENTITIES || {}).workers || []).some(function(worker) {
            return String(worker.name || "").toLowerCase() === n;
        });
        return registered || n.includes("segot") || n.includes("segow");
    }).sort(function(a, b) {
        const aName = _workerShortName(a.name || a["Worker Name"] || "");
        const bName = _workerShortName(b.name || b["Worker Name"] || "");
        return aName.localeCompare(bName, undefined, { numeric: true, sensitivity: "base" });
    });

    const body  = document.getElementById("workerStatsBody");
    const dash  = document.getElementById("dashWorkerContainer");
    if (body) body.innerHTML = "";
    if (dash) dash.innerHTML = "";
    let unstable = 0;
    const workerCount = document.getElementById("workerStatisticsCount");
    if (workerCount) workerCount.textContent = workers.length;

    const queueCounts = {};  // { queueName: { total: n, failed: n, workers: [] } }

    workers.forEach(w => {
        const stats      = _workerStats(w);
        const name       = stats.name;
        const total      = parseInt(stats.total) || 0;
        const failed     = parseInt(stats.failed) || 0;
        const success    = stats.success;
        const failedPct  = stats.failedPct;
        const successPct = stats.successPct;
        const busyTime   = stats.busyTime;
        const fp         = parseFloat(failedPct);
        const isHigh     = fp > WORKER_FAIL_THRESHOLD;
        const isMed      = fp > 5 && !isHigh;
        if (isHigh) unstable++;
        const pillCls = isHigh ? "status-failed" : isMed ? "status-warn" : "status-success";
        const queue   = _workerQueue(name);
        const qcol    = QUEUE_COLORS[queue] || "#9ca3af";

        if (!queueCounts[queue]) queueCounts[queue] = { total: 0, failed: 0, workers: 0 };
        queueCounts[queue].total   += total;
        queueCounts[queue].failed  += failed;
        queueCounts[queue].workers += 1;

        // Parse worker number + display label
        // Full: "segotwvm1482.vcn.ds.volvo.net-CATIAV5:1" → "vm1482"
        // Full: "segotn13403-1.got.volvo.net-PROE:1"      → "13403-1"
        // Full: "SEGOTN15670.vcn.ds.volvo.net-OFFICE:1"   → "15670"
        const shortName = _workerShortName(name);

        if (body) body.innerHTML += `<tr class="${isHigh ? "wm-row-alert" : ""}" data-kpi-value="${queue}">
            <td class="wk-cell">
                <span class="wk-num" title="${name}">${shortName}</span><span class="wk-q-badge worker-queue-badge" style="--worker-queue-color:${qcol};">${queue}</span>
            </td>
            <td>${total}</td><td>${failed}</td><td>${success}</td>
            <td><span class="status-pill ${pillCls}">${failedPct}</span></td>
            <td>${successPct}</td><td>${busyTime}</td></tr>`;

        if (dash) {
            // Mini card: number + queue badge on left, total and fail% on right
            dash.innerHTML += `<div class="wcard-row ${isHigh ? "wcard-row-alert" : ""}">
                <span class="wcard-name" title="${name}">${shortName}</span>
                <span class="ops-type-pill worker-queue-badge" style="--worker-queue-color:${qcol};font-size:9px;padding:1px 5px;flex-shrink:0;">${queue.replace("CATIAHUGEASM","HUGEASM").replace("QUEUE","").replace("CATIAATB","ATB")}</span>
                <span class="wcard-total" style="margin-left:auto;">T:${total}</span>
                <span class="wcard-pill ${isHigh?"wcard-fail":isMed?"wcard-warn":"wcard-ok"}" style="flex-shrink:0;">
                    ${isHigh?"⚠ ":isMed?"△ ":"✓ "}${failedPct}</span>
            </div>`;
        }
    });

    renderAuthoringApplicationStats(workers);

    // Worker KPI bar
    const wkpiBar = document.getElementById("workerKpiBar");
    if (wkpiBar) {
        let html = `<button type="button" class="ops-kpi-chip ops-kpi-chip-total${_wmTableKpiSelection.worker == null ? " active" : ""}" style="color:#374151;border-color:#374151;">
            <span class="ops-kpi-chip-val">${workers.length}</span>
            <span class="ops-kpi-chip-lbl">Workers</span></button>`;
        Object.entries(queueCounts).sort((a,b)=>b[1].workers-a[1].workers).forEach(([q,d])=>{
            const col = QUEUE_COLORS[q]||"#6b7280";
            const fpct = d.total>0 ? ((d.failed/d.total)*100).toFixed(1) : "0.0";
            const active = _wmTableKpiSelection.worker === q ? " active" : "";
            html += `<button type="button" class="ops-kpi-chip${active}" data-kpi-value="${q}" style="color:${col};border-color:${col};" title="Filter both tables to ${q}: ${d.workers} workers">
                <span class="ops-kpi-chip-val">${d.workers}</span>
                <span class="ops-kpi-chip-lbl">${q.replace("CATIAHUGEASM","HUGEASM").replace("QUEUE","").replace("CATIAATB","ATB")}</span></button>`;
        });
        wkpiBar.innerHTML = html;
    }

    _wmApplyKpiFilter("worker", _wmTableKpiSelection.worker);

    setEl("kpiTotalWorkers", workers.length || "—");
    const kpiU = document.getElementById("kpiUnstableWorkers");
    if (kpiU) kpiU.textContent = unstable > 0
        ? `⚠ ${unstable} above ${WORKER_FAIL_THRESHOLD}% threshold`
        : "All workers healthy";

    if (unstable > 0) checkWorkerAlerts(workers);
    checkWorkerStatsAge(workers);
}

function renderAuthoringApplicationStats(workers) {
    const body = document.getElementById("authoringApplicationStatsBody");
    const count = document.getElementById("authoringApplicationCount");
    if (!body) return;
    const names = {
        CREOQUEUE: "Creo Parametric", CREOILLUSTRATE: "Creo Illustrate",
        CATIAATB: "CATIA ATB", CATIATWXQUEUE: "CATIA 3DEXPERIENCE",
        CATIAQUEUE: "CATIA V5", CATIAHUGEASM: "CATIA Huge Assembly",
        OFFICEQUEUE: "Microsoft Office", THUMBNAIL: "Thumbnail Generator", OTHER: "Other",
    };
    const applications = {};
    (workers || []).forEach(function(worker) {
        const stats = _workerStats(worker);
        const queue = _workerQueue(stats.name);
        const name = names[queue] || names.OTHER;
        if (!applications[name]) applications[name] = { queue, workers: 0, total: 0, failed: 0, success: 0 };
        applications[name].workers += 1;
        applications[name].total += parseInt(stats.total) || 0;
        applications[name].failed += parseInt(stats.failed) || 0;
        applications[name].success += parseInt(stats.success) || 0;
    });
    const rows = Object.entries(applications).sort((a, b) => b[1].total - a[1].total || a[0].localeCompare(b[0]));
    if (count) count.textContent = rows.length;
    if (!rows.length) {
        body.innerHTML = '<tr><td colspan="6" class="worker-statistics-empty">No authoring application data available.</td></tr>';
        return;
    }
    body.innerHTML = rows.map(function([name, data]) {
        const failedPct = data.total ? data.failed / data.total * 100 : 0;
        const pillClass = failedPct > WORKER_FAIL_THRESHOLD ? "status-failed" : failedPct > 5 ? "status-warn" : "status-success";
        const color = QUEUE_COLORS[data.queue] || QUEUE_COLORS.OTHER;
        return `<tr data-kpi-value="${data.queue}"><td><span class="authoring-app-name"><i style="--app-color:${color}"></i>${name}</span></td>
            <td>${data.workers}</td><td>${data.total}</td><td>${data.failed}</td><td>${data.success}</td>
            <td><span class="status-pill ${pillClass}">${failedPct.toFixed(2)}%</span></td></tr>`;
    }).join("");
}

// ── Render: Cadadmin Checkouts ────────────────────────────────────────────────
function renderCadadminCheckout(checkouts, count) {
    cachedCadadminCheckouts = checkouts || [];
    const body   = document.getElementById("cadadminCheckoutBody");
    const dash   = document.getElementById("dashCadadminContainer");
    const kpiBar = document.getElementById("cadadminKpiBar");
    if (body) body.innerHTML = "";
    if (dash) dash.innerHTML = "";

    const total = (count && count > 0) ? count : cachedCadadminCheckouts.length;
    setEl("kpiCadadminCheckout", total || "—");
    setEl("statusWMCheckout", total + " checked out");

    const kpiSub = document.getElementById("kpiCadadminSub");
    if (kpiSub) kpiSub.textContent = total > 0
        ? `${total} object${total !== 1 ? "s" : ""} locked by cadadmin`
        : "No objects checked out";

    if (kpiBar) {
        kpiBar.innerHTML = `
            <div class="ops-kpi-chip" style="color:#0ea5e9;border-color:#0ea5e9;">
                <span class="ops-kpi-chip-val">${total}</span>
                <span class="ops-kpi-chip-lbl">Checked Out</span></div>`;
    }

    if (cachedCadadminCheckouts.length === 0) {
        if (body) body.innerHTML = `<tr><td colspan="8" style="text-align:center;color:#9ca3af;padding:20px;">No data — click <strong>Run Now</strong>.</td></tr>`;
        if (dash) dash.innerHTML = `<div class="wm-empty-msg">No checked-out objects found. Click <strong>▶ Run Now</strong>.</div>`;
        return;
    }

    cachedCadadminCheckouts.forEach((row, idx) => {
        const num     = row.number         || "—";
        const name    = row.name           || "—";
        const type    = row.type           || "—";
        const state   = row.state          || "—";
        const by      = row.checked_out_by || "cadadmin";
        const date    = row.checkout_date  || "—";
        const cardDate = _formatCadadminCheckoutDate(row.checkout_date);
        const loc     = row.location       || "—";
        const version = row.version        || "";
        const context = row.context        || loc;

        const numHtml = (num && num !== "—")
            ? `<code class="wc-open-link" title="${num} - Click to open in Windchill" onclick="wmOpenInWindchill('${_jsEsc(num)}')">${num}</code>`
            : `<code>${num}</code>`;

        if (body) body.innerHTML += `<tr>
            <td>${numHtml}</td>
            <td title="${name}">${name.length > 35 ? name.substring(0,35)+"…" : name}</td>
            <td style="font-size:11px;color:#374151;">${version || "—"}</td>
            <td style="font-size:11px;">${type || "—"}</td>
            <td><span class="status-pill ${state === 'Released' ? 'status-success' : state === 'In Work' ? 'status-info' : 'status-warn'}">${state}</span></td>
            <td>${by}</td>
            <td>${date}</td>
            <td title="${loc}" style="font-size:11px;color:#64748b;">${loc.length > 30 ? loc.substring(0,30)+"…" : loc}</td>
        </tr>`;

        if (dash && idx < 12) {
            dash.innerHTML += `<div class="wcard-row wcard-cadadmin">
                <div class="wcard-line1">
                    ${(num && num !== "—")
                        ? `<code class="wcard-num wc-open-link" title="${num} - Click to open in Windchill" onclick="wmOpenInWindchill('${_jsEsc(num)}')">${num}</code>`
                        : `<code class="wcard-num">${num}</code>`}
                    ${version ? `<span class="wcard-ver">${version}</span>` : ""}
                    <span class="wcard-ctx" title="${context}">${context}</span>
                    <span class="wcard-pill wcard-warn">${state}</span>
                </div>
                <div class="wcard-line2">
                    <span class="wcard-name-full" title="${name}">${name}</span>
                </div>
                <div class="wcard-cadadmin-details" title="${context} · ${cardDate}">
                    <span class="wcard-cadadmin-context">${context}</span>
                    <time class="wcard-cadadmin-date">${cardDate}</time>
                </div>
            </div>`;
        }
    });
}

// ── Render: WVS Queue ─────────────────────────────────────────────────────────
const WVS_STATUS_STYLE = {
    "READY":          { bg:"#fef3c7", color:"#d97706", border:"#f59e0b", icon:"⚡" },
    "EXECUTING":      { bg:"#eff6ff", color:"#2563eb", border:"#3b82f6", icon:"⚙"  },
    "JOB SUCCESSFUL": { bg:"#f0fdf4", color:"#16a34a", border:"#22c55e", icon:"✓"  },
    "JOB FAILED":     { bg:"#fef2f2", color:"#dc2626", border:"#ef4444", icon:"✗"  },
    "FAILED":         { bg:"#fef2f2", color:"#dc2626", border:"#ef4444", icon:"✗"  },
    "DEFAULT":        { bg:"#f8fafc", color:"#475569", border:"#94a3b8", icon:"·"  },
};

function renderWvsQueue(wvsQueue, gridCounts, queueSummary) {
    cachedWvsQueue = wvsQueue || [];
    if (Array.isArray(queueSummary)) cachedWvsQueueSummary = queueSummary;
    const wvsBody = document.getElementById("wvsQueueBody");
    const dashWvs = document.getElementById("dashWvsContainer");
    if (wvsBody) wvsBody.innerHTML = "";
    if (dashWvs) dashWvs.innerHTML = "";

    const summaryRows = cachedWvsQueueSummary || [];
    if (wvsBody) {
        wvsBody.innerHTML = summaryRows.length
            ? summaryRows.map((row, idx) => `<tr>
                <td>${idx + 1}</td>
                <td><code>${row.queue_name || "—"}</code></td>
                <td class="wvs-queue-ready">${Number(row.ready_jobs) || 0}</td>
                <td class="wvs-queue-executing">${Number(row.executing_jobs) || 0}</td>
            </tr>`).join("")
            : `<tr><td colspan="4" class="wm-empty-msg">Queue summary will appear after the WVS automation runs.</td></tr>`;
    }

    if (dashWvs) {
        const rows = summaryRows;
        dashWvs.innerHTML = rows.length ? `
            <div class="wvs-summary-grid wvs-summary-head">
                <span>Queue Name</span><span>Ready Jobs</span><span>Executing Jobs</span>
            </div>
            ${rows.map(row => `<div class="wvs-summary-grid">
                <span class="wvs-summary-name">${row.queue_name || "—"}</span>
                <span class="wvs-summary-count wvs-summary-ready">${row.ready_jobs ?? 0}</span>
                <span class="wvs-summary-count wvs-summary-executing">${row.executing_jobs ?? 0}</span>
            </div>`).join("")}`
            : `<div class="wm-empty-msg">Queue summary will appear after the WVS automation runs.</div>`;
    }

    // Harvested rows may cover only the visible grid. Only Windchill's
    // full totals (persisted with this snapshot) represent active jobs.
    const gc = gridCounts || {};
    const summaryReady = cachedWvsQueueSummary.reduce(
        (sum, row) => sum + (Number(row.ready_jobs) || 0), 0
    );
    const summaryExecuting = cachedWvsQueueSummary.reduce(
        (sum, row) => sum + (Number(row.executing_jobs) || 0), 0
    );
    const hasSummary = cachedWvsQueueSummary.length > 0;
    // The dashboard KPI is the sum of the per-queue Ready and Executing
    // columns. Preserve the original Windchill grid totals only as a fallback
    // until the first combined WVS automation has produced a summary.
    const ready = hasSummary
        ? summaryReady
        : (Number.isInteger(gc.ready) && gc.ready >= 0 ? gc.ready : null);
    const exec = hasSummary
        ? summaryExecuting
        : (Number.isInteger(gc.executing) && gc.executing >= 0 ? gc.executing : null);
    const total = ready !== null && exec !== null ? ready + exec : "—";
    const failedA = gc.failed_approx || 0;

    setEl("kpiTotalWvsJobs", total);

    // WVS KPI bar
    const vkpiBar = document.getElementById("wvsKpiBar");
    if (vkpiBar) {
        const readyValue = ready ?? "—";
        const executingValue = exec ?? "—";
        const failed  = (wvsQueue||[]).filter(q=>(q.status||"").toUpperCase().includes("FAIL")).length;
        const succ    = (wvsQueue||[]).filter(q=>(q.status||"").toUpperCase().includes("SUCC")).length;
        vkpiBar.innerHTML = `
            <div class="ops-kpi-chip" style="color:#0ea5e9;border-color:#0ea5e9;">
                <span class="ops-kpi-chip-val">${total}</span>
                <span class="ops-kpi-chip-lbl">Total</span></div>
            <div class="ops-kpi-chip" style="color:#d97706;border-color:#f59e0b;">
                <span class="ops-kpi-chip-val">${readyValue}</span>
                <span class="ops-kpi-chip-lbl">Ready</span></div>
            <div class="ops-kpi-chip" style="color:#2563eb;border-color:#3b82f6;">
                <span class="ops-kpi-chip-val">${executingValue}</span>
                <span class="ops-kpi-chip-lbl">Executing</span></div>
            <div class="ops-kpi-chip" style="color:#dc2626;border-color:#ef4444;">
                <span class="ops-kpi-chip-val">${failed}</span>
                <span class="ops-kpi-chip-lbl">Failed</span></div>
            <div class="ops-kpi-chip" style="color:#16a34a;border-color:#22c55e;">
                <span class="ops-kpi-chip-val">${succ}</span>
                <span class="ops-kpi-chip-lbl">Successful</span></div>`;
    }
    const kpiSub = document.getElementById("kpiWvsSub");
    if (kpiSub) kpiSub.textContent = total === "—"
        ? "Full total unavailable — collect WVS Queue to update"
        : `${ready} Ready · ${exec} Executing`;
}

// Merge live-scrape transaction rows into the existing cache by tx_id (upsert)
// instead of replacing it outright. A live grid scrape only captures whatever
// target-system tab/page loaded within that run's wait window, so wholesale
// replacement silently dropped rows the CSV history still has (e.g. VPM's
// newest failures missing a run because that tab hadn't finished loading) —
// they'd vanish from the dashboard list until the next "Refresh Data" pulled
// the full merged history back in. Mirrors the server's own _append_csv()
// merge-by-tx_id logic so the client cache never regresses behind the CSV.
function _mergeTransactionsById(existing, incoming) {
    // Keep the same newest-per-day/object identity as the advanced
    // scraper. A tx_id-only map hides expanded retries that occurred on
    // different dates until the next complete history refresh.
    const eventKey = t => {
        const day = String(t?.time || "").trim().slice(0, 10);
        const object = String(t?.object || "").trim().toUpperCase() || `TX:${t?.tx_id || ""}`;
        return `${day}|${object}`;
    };
    const eventTime = t => {
        const parsed = new Date(String(t?.time || "").replace(/ (CEST|CET|UTC|EST|PST|BST)$/, ""));
        return Number.isNaN(parsed.getTime()) ? 0 : parsed.getTime();
    };
    const isDetailed = t => {
        const object = String(t?.object || "").trim();
        const notes = String(t?.notes || "").trim();
        const empty = value => !value || value === "N/A" || value === "â€”" || value === "—";
        return !empty(object) || !empty(notes);
    };
    const incomingDetailedIds = new Set(
        (incoming || []).filter(isDetailed).map(t => String(t.tx_id || "").trim())
    );
    const mergedInput = [
        ...(existing || []).filter(t => {
            const txId = String(t?.tx_id || "").trim();
            return !(incomingDetailedIds.has(txId) && !isDetailed(t));
        }),
        ...(incoming || []),
    ];
    const byEvent = new Map();
    mergedInput.forEach(t => {
        if (!t || !t.tx_id) return;
        const key = eventKey(t);
        const current = byEvent.get(key);
        if (!current || eventTime(t) >= eventTime(current)) byEvent.set(key, t);
    });
    return [...byEvent.values()];
}

// ── Render: Transactions ──────────────────────────────────────────────────────
function renderTransactions(txGridCount) {
    // Never report parent-only collector placeholders. They stay in history
    // solely so a later run can enrich the transaction with child details.
    cachedTransactions = cachedTransactions.filter(_wmIsReportableTransaction);
    cachedDashboardTransactions = cachedDashboardTransactions.filter(_wmIsReportableTransaction);
    cachedTransactions.sort((a, b) => {
        const ta = new Date((a.time||"").replace(/ (CEST|CET|UTC|EST|PST|BST)$/, ""));
        const tb = new Date((b.time||"").replace(/ (CEST|CET|UTC|EST|PST|BST)$/, ""));
        return tb - ta;
    });

    const txBody   = document.getElementById("transactionsBody");
    const dashFail = document.getElementById("dashFailureContainer");
    if (txBody)   txBody.innerHTML   = "";
    if (dashFail) dashFail.innerHTML = "";

    const rows     = cachedTransactions;
    const dashboardRows = cachedDashboardTransactions.length ? cachedDashboardTransactions : rows;
    const kpiRows = wmDashboardRangeRows(dashboardRows, "kpi_days", "transactions");
    // Use real Windchill grid count if available, otherwise count CSV rows
    const txRangeManual = wmPrefs?.dashboard_data_ranges?.transactions?.mode === "manual";
    const kpiCount = (!txRangeManual && txGridCount && txGridCount > 0) ? txGridCount : kpiRows.length;
    setEl("kpiTotalFailures", kpiCount || "—");
    const defaultKpiDays = Number(wmPrefs?.automation?.transaction_date_range_days || 7);
    const effectiveKpiDays = wmDashboardEffectiveDays("transactions", "kpi_days", defaultKpiDays);
    setEl("kpiTotalFailuresSub", effectiveKpiDays > 0
        ? `Last ${effectiveKpiDays} day${effectiveKpiDays === 1 ? "" : "s"} · Failed status`
        : "All available data · Failed status");

    // KPI bar
    // Store total (FIXED) for dynamic KPI reference
    window._wmTxTotal = kpiCount;
    _updateWmTxKpiBar();
    // Render actual table rows
    renderTransactionsRows();
}

// Update WM transaction KPI bar — total FIXED, counts by target DYNAMIC (visible rows)
function _updateWmTxKpiBar() {
    const kpiBar = document.getElementById("failureKpiBar");
    if (!kpiBar) return;
    const counts   = {};
    _wmFailureRows(_wmFailureFilters.days, null).forEach(row => {
        const tgt = String(row.target || "UNKNOWN").trim().toUpperCase() || "UNKNOWN";
        counts[tgt] = (counts[tgt]||0) + 1;
    });
    const COLORS   = {RAPID:"#3b82f6",POTS:"#f59e0b","ESW-SYNCPART":"#8b5cf6",ODC:"#06b6d4",
                      KOLA:"#8b5cf6",GLOPPS:"#06b6d4",BEAT:"#f28c38",DEFAULT:"#6b7280"};
    const dateColors = {7:"#ef4444", 30:"#f59e0b", 90:"#8b5cf6"};
    const totalActive = _wmFailureFilters.days === 0 && !_wmFailureFilters.target ? " active" : "";
    let html = `<button type="button" class="ops-kpi-chip ops-kpi-chip-total${totalActive}" data-filter-kind="total" style="border-color:#ef4444;color:#ef4444;" title="Show all integration failures"><span class="ops-kpi-chip-val">${cachedTransactions.length}</span><span class="ops-kpi-chip-lbl">Total</span></button>`;
    html += [7, 30, 90].map(days => {
        const count = _wmFailureRows(days, _wmFailureFilters.target).length;
        const col = dateColors[days];
        const active = _wmFailureFilters.days === days ? " active" : "";
        return `<button type="button" class="ops-kpi-chip${active}" data-filter-kind="days" data-filter-value="${days}" style="border-color:${col};color:${col};" title="Show failures from the last ${days} days"><span class="ops-kpi-chip-val">${count}</span><span class="ops-kpi-chip-lbl">${days} Days</span></button>`;
    }).join("");
    Object.entries(counts).sort((a,b)=>b[1]-a[1]).forEach(([tgt,cnt])=>{
        const col = COLORS[tgt] || COLORS.DEFAULT;
        const attrValue = tgt.replace(/&/g,"&amp;").replace(/"/g,"&quot;");
        const active = _wmFailureFilters.target === tgt ? " active" : "";
        html += `<button type="button" class="ops-kpi-chip${active}" data-filter-kind="target" data-filter-value="${attrValue}" style="border-color:${col};color:${col};" title="Filter target ${tgt}: ${cnt}">
            <span class="ops-kpi-chip-val">${cnt}</span>
            <span class="ops-kpi-chip-lbl">${tgt.length>10?tgt.substring(0,10)+"…":tgt}</span>
        </button>`;
    });
    if (kpiBar) kpiBar.innerHTML = html;
}

function renderTransactionsRows() {
    const txBody   = document.getElementById("transactionsBody");
    const dashFail = document.getElementById("dashFailureContainer");
    const rows     = cachedTransactions;

    if (rows.length === 0) {
        if (txBody)   txBody.innerHTML   = `<tr><td colspan="9" style="text-align:center;color:#9ca3af;padding:20px;">No data — click <strong>Run Now</strong>.</td></tr>`;
        if (dashFail) dashFail.innerHTML = `<div class="wm-empty-msg">Click <strong>Run Now</strong> in the sidebar.</div>`;
        return;
    }

    const dashboardRows = cachedDashboardTransactions.length ? cachedDashboardTransactions : rows;
    const miniRows = wmDashboardRangeRows(dashboardRows, "mini_card_days", "transactions");
    const miniRowKeys = new Set(miniRows.map(_wmTransactionIdentity));
    let miniIndex = 0;
    rows.forEach((t, idx) => {
        const failed  = !!(t.status||"").toUpperCase().match(/FAIL|ERR/);
        const badge   = failed ? "status-failed" : "status-success";
        const notes   = (t.notes   && t.notes   !== "N/A" && t.notes   !== "null") ? t.notes   : "—";
        const obj     = (t.object  && t.object  !== "N/A") ? t.object  : "—";
        const state   = (t.state   && t.state   !== "N/A") ? t.state   : "—";
        const att     = (t.attempts&& t.attempts!== "N/A") ? t.attempts: "—";
        const action  = t.action || "—";
        const actionText = action.length > 18 ? action.substring(0,18) + "…" : action;
        const objText = obj;
        const objHtml = (obj !== "—")
            ? wmObjectLinksHtml(objText)
            : objText;

        if (txBody) txBody.innerHTML += `<tr class="tx-compact-row">
            <td title="${t.tx_id}"><code class="tx-code">${t.tx_id}</code></td>
            <td class="tx-time">${fmtDate(t.time)}</td>
            <td>${t.target||"—"}</td>
            <td class="tx-action" title="${action}">${actionText}</td>
            <td><span class="status-pill ${badge}">${t.status}</span></td>
            <td class="tx-obj">${objHtml}</td>
            <td>${state}</td>
            <td class="tx-att">${att}</td>
            <td class="tx-notes ${notes!=="—"?"tx-notes-alert":""}" title="${notes}">${notes.length>35?notes.substring(0,35)+"…":notes}</td>
        </tr>`;

        if (dashFail && miniRowKeys.has(_wmTransactionIdentity(t)) && miniIndex++ < 15) {
            const rawObj = (t.object && t.object !== "N/A") ? t.object : "";
            const abbrev = rawObj ? shortenMiniId(rawObj) : "";
            const row1   = (abbrev && abbrev !== rawObj)
                ? abbrev
                : (rawObj ? (rawObj.match(/^([A-Z0-9][A-Z0-9._-]{3,})/i)||[,""])[1]||rawObj.substring(0,22) : t.tx_id.substring(0,14));
            dashFail.innerHTML += `<div class="tx-mini-card" style="border-left-color:${failed?"#ef4444":"#22c55e"};">
                <div class="tx-mini-row1">
                    ${rawObj
                        ? `<span class="tx-mini-obj wc-open-link" title="${rawObj} — click to open in Windchill" onclick="wmOpenInWindchill('${_jsEsc(rawObj)}')">${row1}</span>`
                        : `<span class="tx-mini-obj" title="${t.tx_id}">${row1}</span>`}
                    <span class="tx-mini-target">${t.target||"—"}</span>
                    <span class="tx-mini-time">${fmtDate(t.time)}</span>
                </div>
                <div class="tx-mini-row2">
                    <span class="tx-mini-status ${failed?"tx-mini-status-fail":"tx-mini-status-ok"}">${t.status}</span>
                    <span class="tx-mini-notes">${notes.length>45?notes.substring(0,45)+"…":notes||"—"}</span>
                </div>
            </div>`;
        }
    });
    _wmApplyFailureFilters();
}

// Resolves a Transaction Filter date-range preset to a {from, to} bound.
// `to` is null unless the preset needs an upper bound too (this_week/
// this_month have an implicit "today" upper bound anyway; last_week/
// last_month must exclude the current, still-in-progress period).
// Mirrors common/utils/date_presets.py's resolve_date_range — keep in sync.
function wmResolveDateRange(preset, customDays) {
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const daysAgo = (n) => { const d = new Date(today); d.setDate(d.getDate() - n); return d; };
    switch (preset) {
        case "last_7_days":  return { from: daysAgo(7),  to: null };
        case "last_30_days": return { from: daysAgo(30), to: null };
        case "last_60_days": return { from: daysAgo(60), to: null };
        case "last_90_days": return { from: daysAgo(90), to: null };
        case "this_week":    return { from: daysAgo((today.getDay() + 6) % 7), to: null };
        case "last_week": {
            const thisMonday = daysAgo((today.getDay() + 6) % 7);
            const lastMonday = new Date(thisMonday); lastMonday.setDate(lastMonday.getDate() - 7);
            const lastSunday = new Date(thisMonday); lastSunday.setDate(lastSunday.getDate() - 1);
            lastSunday.setHours(23, 59, 59, 999);
            return { from: lastMonday, to: lastSunday };
        }
        case "this_month":   return { from: new Date(today.getFullYear(), today.getMonth(), 1), to: null };
        case "last_month": {
            const firstThis = new Date(today.getFullYear(), today.getMonth(), 1);
            const firstPrev = new Date(firstThis.getFullYear(), firstThis.getMonth() - 1, 1);
            const lastPrev = new Date(firstThis); lastPrev.setDate(lastPrev.getDate() - 1);
            lastPrev.setHours(23, 59, 59, 999);
            return { from: firstPrev, to: lastPrev };
        }
        default: return { from: daysAgo(Number(customDays) || 7), to: null };
    }
}

function wmTransactionsInConfiguredRange(transactions) {
    const rangePreset = (wmPrefs && wmPrefs.automation && wmPrefs.automation.transaction_date_range_preset) || "custom";
    const rangeDays = (wmPrefs && wmPrefs.automation && wmPrefs.automation.transaction_date_range_days) || 7;
    const { from, to } = wmResolveDateRange(rangePreset, rangeDays);
    return (transactions || []).filter(function(t) {
        const raw = (t.time || "").replace(/ CEST| CET| UTC/g, "").trim();
        if (!raw) return true;
        const date = new Date(raw.replace(" ", "T"));
        if (isNaN(date.getTime())) return true;
        return date >= from && (!to || date <= to);
    });
}

// Called after renderTransactions to populate table rows
// Split so _updateWmTxKpiBar can reference DOM rows properly
// ── Load from CSV (page load + Refresh Data button) ───────────────────────────
async function loadFromCSV() {
    setBtn("btnRefreshCSV", "⏳ Loading…", true);
    updateLocalStatus(STATUS_MESSAGES.PROCESSING, STATUS_MESSAGES.LOADING_CSV, "processing");
    try {
        const res = await fetch("/api/windchill-monitoring/refresh");
        const r   = await res.json();
        if (r.success && r.data) {
            // Filter transactions to the configured date range on CSV load (matches
            // live automation window — see wmPrefs.automation.transaction_date_range_days).
            // Always replace the cache with what was just fetched, even if that's an
            // empty result — Refresh Data is supposed to refresh. A guard here used to
            // only replace the cache when the new fetch was non-empty, which silently
            // preserved a stale (or still-default-empty, on first page load) cache
            // whenever a fetch legitimately/transiently came back with nothing, making
            // the transaction list look empty even though the backend had current data.
            cachedDashboardTransactions = r.data.transactions || [];
            // Detail-table filtering starts from every failed row in the
            // complete history file, not the automation/dashboard lookback.
            cachedTransactions = [...(r.data.failure_history || cachedDashboardTransactions)];
            renderTransactions(0);    // CSV load — no grid count
            // Refresh Data only re-reads the shared history CSVs — it did not just
            // run automation, so the footer must show each tracker's actual last
            // scrape time (from the row data), not "now".
            //
            // Transactions is the one exception: collected_at is per-row and only
            // bumps when that row's data actually changed (see _append_csv in
            // transaction_filter_scraper.py), so an hourly run that finds nothing
            // new never touches it — deriving the footer from it made a healthy,
            // currently-running automation look stale/dead. last_run (from
            // windchill_monitoring_refresh_api, backed by the wm_scheduler
            // preference) is written unconditionally on every run attempt instead.
            const trackerRuns = r.data.tracker_last_runs || {};
            wmSeenTrackerRuns = { ...trackerRuns };
            const txTs = _fmtRowTs(trackerRuns.transactions) || latestRunTime(r.data.transactions, ["collected_at"]);
            if (txTs) setFooterTime("coreFooterTime", txTs);
            renderWvsQueue(r.data.wvs_queue || [], r.data.wvs_grid_counts || {}, r.data.wvs_queue_summary || []);
            const wvsTs = _fmtRowTs(trackerRuns.wvs) || latestRunTime(r.data.wvs_queue, ["captured_at"]);
            if (wvsTs) setFooterTime("wvsFooterTime", wvsTs);
            renderWorkerStats(r.data.worker_stats || []);
            wmSeenWorkerSnapshot = wmWorkerSnapshotFingerprint(r.data.worker_stats);
            const workerTs = latestRunTime(
                r.data.worker_stats, ["captured_at", "capture_timestamp"]
            ) || _fmtRowTs(trackerRuns.worker);
            if (workerTs) setFooterTime("workerFooterTime", workerTs);
            renderCadadminCheckout(r.data.cadadmin_checkouts || [], r.data.cadadmin_count || 0);
            const cadadminTs = _fmtRowTs(trackerRuns.cadadmin) || latestRunTime(r.data.cadadmin_checkouts, ["capture_timestamp"]);
            if (cadadminTs) setFooterTime("cadadminFooterTime", cadadminTs);
            document.dispatchEvent(new CustomEvent("wm:data-refreshed"));
            updateLocalStatus(STATUS_MESSAGES.COMPLETED, STATUS_MESSAGES.DASHBOARD_LOADED, "completed");
        } else {
            updateLocalStatus(STATUS_MESSAGES.FAILED, r.message || "Could not load CSV.", "failed");
        }
    } catch (e) {
        updateLocalStatus(STATUS_MESSAGES.FAILED, e.message, "failed");
    } finally {
        setBtn("btnRefreshCSV", "🔄 Refresh Data", false);
    }
}

// The toolbar is shared by both dashboard pages. Manual actions follow the
// page the user is viewing; the server scheduler remains responsible for all
// enabled trackers across both pages.
function wmManualRefresh() {
    if (window.WMPage2 && window.WMPage2.isPage2Context()) {
        return window.WMPage2.refresh();
    }
    return loadFromCSV();
}

function wmManualRunNow() {
    if (window.WMPage2 && window.WMPage2.isPage2Context()) {
        return window.WMPage2.runAll();
    }
    return runFullAutomation();
}

// ── Run full automation ───────────────────────────────────────────────────────
async function syncCompletedTrackers() {
    if (wmCompletionSyncBusy || document.hidden) return;
    wmCompletionSyncBusy = true;
    try {
        const res = await fetch("/api/windchill-monitoring/refresh", { cache: "no-store" });
        const body = await res.json();
        if (!body.success || !body.data) return;
        const data = body.data;
        syncScheduledRunProgress(data.scheduled_run);
        const runs = data.tracker_last_runs || {};
        if (runs.transactions && runs.transactions !== wmSeenTrackerRuns.transactions) {
            cachedDashboardTransactions = data.transactions || [];
            cachedTransactions = [...(data.failure_history || cachedDashboardTransactions)];
            renderTransactions(0);
            setFooterTime("coreFooterTime", _fmtRowTs(runs.transactions));
        }
        if (runs.wvs && runs.wvs !== wmSeenTrackerRuns.wvs) {
            renderWvsQueue(data.wvs_queue || [], data.wvs_grid_counts || {}, data.wvs_queue_summary || []);
            setFooterTime("wvsFooterTime", _fmtRowTs(runs.wvs));
        }
        // The scheduler publishes worker rows at tracker completion. Prefer
        // that in-memory snapshot while the rest of the cycle is running so
        // Worker Nodes updates immediately after its automation tabs close.
        const scheduledWorkerRows = data.scheduled_run && data.scheduled_run.results &&
            data.scheduled_run.results.worker;
        const workerRows = Array.isArray(scheduledWorkerRows)
            ? scheduledWorkerRows : (data.worker_stats || []);
        const workerSnapshot = wmWorkerSnapshotFingerprint(workerRows);
        if ((runs.worker && runs.worker !== wmSeenTrackerRuns.worker) ||
                workerSnapshot !== wmSeenWorkerSnapshot) {
            renderWorkerStats(workerRows);
            const workerTs = latestRunTime(
                workerRows, ["captured_at", "capture_timestamp"]
            ) || _fmtRowTs(runs.worker);
            if (workerTs) setFooterTime("workerFooterTime", workerTs);
        }
        wmSeenWorkerSnapshot = workerSnapshot;
        if (runs.cadadmin && runs.cadadmin !== wmSeenTrackerRuns.cadadmin) {
            renderCadadminCheckout(data.cadadmin_checkouts || [], data.cadadmin_count || 0);
            setFooterTime("cadadminFooterTime", _fmtRowTs(runs.cadadmin));
        }
        const page2Changed = ["change_report", "distribution_targets", "onr_doc"]
            .some(tracker => runs[tracker] && runs[tracker] !== wmSeenTrackerRuns[tracker]);
        if (page2Changed && window.WMPage2) await window.WMPage2.loadHistory();
        wmSeenTrackerRuns = { ...runs };
    } catch (error) {
        console.debug("[WM completion sync]", error);
    } finally {
        wmCompletionSyncBusy = false;
    }
}

function syncScheduledRunProgress(run) {
    if (!run || !Array.isArray(run.trackers)) return;
    const total = run.trackers.length;
    if (run.active && total) {
        if (!wmScheduledRunActive || run.started_at !== wmScheduledRunStartedAt) {
            wmLastWorkerAlertFingerprint = "";
        }
        wmScheduledRunActive = true;
        wmScheduledRunStartedAt = run.started_at || null;
        const completed = Array.isArray(run.completed) ? run.completed.length : 0;
        const tracker = run.current || run.trackers[Math.min(completed, total - 1)];
        updateSegmentedAutomationProgress(
            `Running ${Math.min(completed + 1, total)} of ${total}`,
            `${WM_TRACKER_LABELS[tracker] || tracker} automation is in progress…`,
            completed, total, "processing"
        );
        return;
    }
    // Only announce completion for a run this tab actually observed active;
    // otherwise every page load would replay the last scheduled result.
    if (wmScheduledRunActive &&
            (!wmScheduledRunStartedAt || run.started_at === wmScheduledRunStartedAt)) {
        const errors = run.errors || {};
        const failed = Object.keys(errors).length > 0;
        updateSegmentedAutomationProgress(
            failed ? "Completed with errors" : STATUS_MESSAGES.COMPLETED,
            failed ? `${Object.keys(errors).map(key => WM_TRACKER_LABELS[key] || key).join(", ")} failed.`
                   : "Scheduled automation completed.",
            total, total, failed ? "failed" : "completed"
        );
    }
    wmScheduledRunActive = false;
    wmScheduledRunStartedAt = null;
}

async function runFullAutomation(silent = false) {
    if (wmAutomationBlocked("Run Now")) return;
    wmLastWorkerAlertFingerprint = "";
    const automationTrackers = ["transactions", "wvs", "worker", "cadadmin"];
    const runId = (window.crypto && typeof window.crypto.randomUUID === "function")
        ? window.crypto.randomUUID()
        : `wm-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    let progressTimer = null;
    if (!silent) {
        setBtn("btnRunAutomation", "⏳ Running…", true);
        showSidebarStatus(
            `<div class="filter-status-title">🔄 Running…</div>
             <div class="filter-status-msg">Transactions filter + WVS Queue live scrape…</div>`,
            "filter-status-running");
        updateSegmentedAutomationProgress(
            "Running 1 of " + automationTrackers.length,
            "Transaction List (Failures) automation is in progress…",
            0, automationTrackers.length, "processing"
        );
        const pollProgress = async () => {
            try {
                const response = await fetch(
                    `/api/windchill-monitoring/automation-progress/${encodeURIComponent(runId)}`,
                    { cache: "no-store" }
                );
                const progress = await response.json();
                const completed = Object.keys(progress.completed || {}).length;
                if (!progress.done && completed < automationTrackers.length) {
                    const tracker = progress.current || automationTrackers[completed];
                    const trackerIndex = Math.max(0, automationTrackers.indexOf(tracker));
                    updateSegmentedAutomationProgress(
                        `Running ${trackerIndex + 1} of ${automationTrackers.length}`,
                        `${WM_TRACKER_LABELS[tracker] || tracker} automation is in progress…`,
                        trackerIndex, automationTrackers.length, "processing"
                    );
                }
            } catch (error) {
                console.debug("[WM automation progress]", error);
            }
        };
        progressTimer = window.setInterval(pollProgress, 1000);
    }
    try {
        const res = await fetch("/api/windchill-monitoring/run-automation", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ run_id: runId })
        });
        const r   = await res.json();
        const runTs = _fmtRowTs(r.last_run) || footerNowTime();
        const trackerRuns = r.tracker_last_runs || {};

        // Transactions — merge, don't replace (see _mergeTransactionsById)
        cachedDashboardTransactions = _mergeTransactionsById(cachedDashboardTransactions, r.transactions);
        cachedTransactions = [...cachedDashboardTransactions];
        renderTransactions(r.tx_grid_count || r.grid_count || 0);

        // Footer shows each tracker's actual scrape time (from row data),
        // not just the full automation's final completion time.
        const txTs = _fmtRowTs(trackerRuns.transactions) || latestRunTime(r.transactions, ["collected_at"]);
        if (txTs) setFooterTime("coreFooterTime", txTs);

        // WVS Queue — if automation returned 0 jobs, fall back to history CSV
        const liveWvs = r.wvs_queue || [];
        if (!r.wvs_success) {
            // Show warning banner on WVS section
            const banner = document.getElementById("wvsStaleBanner");
            if (banner) {
                banner.textContent = "⚠ WVS Queue could not be collected in last automation run. Showing last saved data from history.";
                banner.style.display = "block";
            }
            // Keep existing cachedWvsQueue if available, or reload from server via Refresh Data
            if (cachedWvsQueue && cachedWvsQueue.length > 0) {
                renderWvsQueue(cachedWvsQueue, null, cachedWvsQueueSummary);
            }
            // The live count is unknown because the scrape failed.
            const dashKpi = document.getElementById("kpiTotalWvsJobs");
            if (dashKpi) dashKpi.textContent = "?";
        } else {
            // Clear stale banner since we have fresh data
            const banner = document.getElementById("wvsStaleBanner");
            if (banner) banner.style.display = "none";
            renderWvsQueue(liveWvs, r.wvs_grid_counts || null, r.wvs_queue_summary || []);
        }
        const wvsTs = _fmtRowTs(trackerRuns.wvs) ||
            latestRunTime(r.wvs_success ? liveWvs : cachedWvsQueue, ["captured_at"]) || runTs;
        setFooterTime("wvsFooterTime", wvsTs);
        setEl("wmLogTime", runTs);

        // Worker stats: the server returns the previous successful snapshot
        // when this run fails.  Always render non-empty data, and make the
        // fallback explicit instead of blanking the KPI card.
        if ((r.worker_stats || []).length > 0) {
            renderWorkerStats(r.worker_stats);
            const workerTs = latestRunTime(r.worker_stats, ["captured_at", "capture_timestamp"]) || runTs;
            setFooterTime("workerFooterTime", workerTs);
            if (r.worker_stats_stale) showWorkerStaleWarning(r.worker_stats, r.worker_stats_message);
        }

        // Cadadmin checkouts
        if ((r.cadadmin_checkouts || []).length > 0 || r.cadadmin_count >= 0) {
            renderCadadminCheckout(r.cadadmin_checkouts || [], r.cadadmin_count || 0);
            const cadadminTs = latestRunTime(r.cadadmin_checkouts, ["capture_timestamp"]) || runTs;
            setFooterTime("cadadminFooterTime", cadadminTs);
        }
        // Update last-run display
        const lrEl = document.getElementById("filterLastRunTime");
        const lrDEl = document.getElementById("filterLastRun");
        if (lrEl)  lrEl.textContent    = runTs;
        if (lrDEl) lrDEl.style.display = "block";

        checkWvsAlerts(cachedWvsQueue);
        autoRefreshCount++;

        const hasErrors = (r.errors || []).length > 0;
        if (!silent) {
            const gc = r.wvs_grid_counts || {};
            const parts = [];
            if (r.tx_grid_count > 0) parts.push(`${r.tx_grid_count} failures`);
            if (gc.ready !== undefined) parts.push(`${gc.ready} Ready, ${gc.executing} Executing`);
            showSidebarStatus(
                `<div class="filter-status-title">${hasErrors ? "⚠️ Completed with errors" : "✅ Completed"}</div>
                 <div class="filter-status-msg">${parts.join(" · ") || r.message}</div>`,
                hasErrors ? "filter-status-error" : "filter-status-success");
            updateSegmentedAutomationProgress(
                hasErrors ? "Completed with errors" : STATUS_MESSAGES.COMPLETED,
                r.message,
                automationTrackers.length,
                automationTrackers.length,
                hasErrors ? "failed" : "completed"
            );
            showSection("dashboard");
        }
    } catch (e) {
        if (!silent) {
            showSidebarStatus(`<div class="filter-status-title">❌ Error</div><div class="filter-status-msg">${e.message}</div>`, "filter-status-error");
            updateSegmentedAutomationProgress(
                STATUS_MESSAGES.FAILED,
                "Automation error: " + e.message,
                0, automationTrackers.length, "failed"
            );
        }
    } finally {
        if (progressTimer !== null) window.clearInterval(progressTimer);
        if (!silent) setBtn("btnRunAutomation", "▶ Run Now", false);
    }
}

// ── Launch Edge ───────────────────────────────────────────────────────────────
async function launchEdgeDebug() {
    setBtn("btnLaunchEdge", "⏳…", true);
    try {
        const r = await fetch("/api/windchill-monitoring/launch-edge", { method: "POST" });
        const j = await r.json();
        setBtn("btnLaunchEdge", j.success ? "✅ Edge Running" : "🌐 Launch Edge Debug", false);
        if (!j.success) updateLocalStatus(STATUS_MESSAGES.FAILED, j.message, "failed");
        else setTimeout(() => setBtn("btnLaunchEdge", "🌐 Launch Edge Debug", false), 4000);
    } catch (e) {
        setBtn("btnLaunchEdge", "🌐 Launch Edge Debug", false);
        updateLocalStatus(STATUS_MESSAGES.FAILED, e.message, "failed");
    }
}

// ── Collect Stats ─────────────────────────────────────────────────────────────
async function collectStats() {
    if (wmAutomationBlocked("Collect Stats")) return;
    wmLastWorkerAlertFingerprint = "";
    setBtn("btnCollectStats", "⏳ Collecting…", true);
    updateLocalStatus(STATUS_MESSAGES.PROCESSING, STATUS_MESSAGES.READING_STATS, "processing");
    showSidebarStatus(
        `<div class="filter-status-title">⏳ Collecting…</div>
         <div class="filter-status-msg">Opening Job Statistics and collecting application and worker rows as soon as the result appears.</div>`,
        "filter-status-running");
    try {
        const r = await fetch("/api/windchill-monitoring/collect-stats", {
            method: "POST",
            // Opening the Windchill popup can take 30–50s before the
            // settle time and 60s statistics calculation.
            signal: AbortSignal.timeout(300 * 1000)
        });
        const j = await r.json();
        if ((j.worker_stats || []).length > 0) {
            renderWorkerStats(j.worker_stats);
            setFooterTime("workerFooterTime", _fmtRowTs(j.completed_at) || latestRunTime(j.worker_stats, ["captured_at", "capture_timestamp"]) || footerNowTime());
            if (j.worker_stats_stale || !j.success) showWorkerStaleWarning(j.worker_stats, j.message);
            updateLocalStatus(j.success ? STATUS_MESSAGES.COMPLETED : STATUS_MESSAGES.WARNING, j.message,
                j.success ? "completed" : "warning");
            showSidebarStatus(
                `<div class="filter-status-title">${j.success ? "✅ Collected" : "⚠️ Showing saved data"}</div>
                 <div class="filter-status-msg">${j.message}</div>`,
                j.success ? "filter-status-success" : "filter-status-error");
        } else {
            updateLocalStatus(STATUS_MESSAGES.WARNING, j.message || "No worker data received.", "warning");
            showSidebarStatus(
                `<div class="filter-status-title">⚠️ No Data</div>
                 <div class="filter-status-msg">${j.message || "No worker data found."}</div>`,
                "filter-status-error");
        }
    } catch (e) {
        updateLocalStatus(STATUS_MESSAGES.FAILED, "Collect stats error: " + e.message, "failed");
        showSidebarStatus(`<div class="filter-status-title">❌ Error</div><div class="filter-status-msg">${e.message}</div>`, "filter-status-error");
    } finally {
        setBtn("btnCollectStats", "📥 Collect Stats", false);
    }
}

async function downloadWvsHistory() {
    if (wmAutomationBlocked("Download WVS Job History")) return;
    setBtn("btnDownloadWvsHistory", "⏳ Downloading…", true);
    updateLocalStatus(STATUS_MESSAGES.PROCESSING, "Downloading WVS job history…", "processing");
    try {
        const response = await fetch("/api/windchill-monitoring/wvs-history-download", {
            method: "POST",
            signal: AbortSignal.timeout(360 * 1000)
        });
        const result = await response.json();
        if (!response.ok || !result.success) throw new Error(result.message || "Download failed.");
        updateLocalStatus(STATUS_MESSAGES.COMPLETED, result.message, "completed");
        showSidebarStatus(`<div class="filter-status-title">✅ WVS history saved</div><div class="filter-status-msg">${result.message}</div>`, "filter-status-success");
    } catch (error) {
        updateLocalStatus(STATUS_MESSAGES.FAILED, error.message, "failed");
        showSidebarStatus(`<div class="filter-status-title">❌ Download failed</div><div class="filter-status-msg">${error.message}</div>`, "filter-status-error");
    } finally {
        setBtn("btnDownloadWvsHistory", "📦 Download WVS Job History", false);
    }
}

// ── KPI-specific automations ──────────────────────────────────────────────────
async function runFailuresAutomation(scanMode = "full") {
    if (wmAutomationBlocked("the Failures automation")) return;
    updateLocalStatus(STATUS_MESSAGES.PROCESSING, STATUS_MESSAGES.TX_FILTER, "processing");
    try {
        const res = await fetch("/api/windchill-monitoring/filter-transactions", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ scan_mode: scanMode === "current_day" ? "current_day" : "full" })
        });
        const r   = await res.json();
        // Merge, don't replace (see _mergeTransactionsById) — this runs
        // unattended on a timer, so a partial live scrape silently dropping
        // rows here is exactly how 14-Jul failures went missing from the
        // auto-collected list while still being present in the CSV history.
        if (r.success) {
            cachedDashboardTransactions = _mergeTransactionsById(cachedDashboardTransactions, r.transactions);
            cachedTransactions = [...cachedDashboardTransactions];
        }
        renderTransactions(r.tx_grid_count || r.grid_count || 0);
        setFooterTime("coreFooterTime", _fmtRowTs(r.completed_at) || latestRunTime(r.transactions, ["collected_at"]) || footerNowTime());
        updateLocalStatus(r.success ? STATUS_MESSAGES.COMPLETED : STATUS_MESSAGES.WARNING,
            r.message || `${(r.transactions||[]).length} failures loaded.`,
            r.success ? "completed" : "warning");
    } catch (e) {
        updateLocalStatus(STATUS_MESSAGES.FAILED, "Failures automation error: " + e.message, "failed");
    }
}

async function runWvsAutomation() {
    if (wmAutomationBlocked("the WVS Queue automation")) return;
    updateLocalStatus(STATUS_MESSAGES.PROCESSING, STATUS_MESSAGES.SCRAPING_WVS, "processing");
    try {
        const res = await fetch("/api/windchill-monitoring/wvs-queue", { method: "POST" });
        const r   = await res.json();
        if (r.success) {
            renderWvsQueue(r.wvs_queue || [], r.wvs_grid_counts || null, r.wvs_queue_summary || []);
            setFooterTime("wvsFooterTime", _fmtRowTs(r.completed_at) || latestRunTime(r.wvs_queue, ["captured_at"]) || footerNowTime());
            checkWvsAlerts(cachedWvsQueue);
        }
        updateLocalStatus(r.success ? STATUS_MESSAGES.COMPLETED : STATUS_MESSAGES.WARNING,
            r.message || "WVS queue loaded.",
            r.success ? "completed" : "warning");
    } catch (e) {
        updateLocalStatus(STATUS_MESSAGES.FAILED, "WVS automation error: " + e.message, "failed");
    }
}

async function runCadadminAutomation() {
    if (wmAutomationBlocked("the Cadadmin Checkout automation")) return;
    updateLocalStatus(STATUS_MESSAGES.PROCESSING, STATUS_MESSAGES.SCRAPING_CADADMIN, "processing");
    try {
        const res = await fetch("/api/windchill-monitoring/cadadmin-checkout", { method: "POST" });
        const r   = await res.json();
        if (r.success || (r.checkouts || []).length > 0) {
            renderCadadminCheckout(r.checkouts || [], r.count || 0);
            setFooterTime("cadadminFooterTime", _fmtRowTs(r.completed_at) || latestRunTime(r.checkouts, ["capture_timestamp"]) || footerNowTime());
        }
        updateLocalStatus(r.success ? STATUS_MESSAGES.COMPLETED : STATUS_MESSAGES.WARNING,
            r.message || `${r.count || 0} checkouts loaded.`,
            r.success ? "completed" : "warning");
    } catch (e) {
        updateLocalStatus(STATUS_MESSAGES.FAILED, "Cadadmin automation error: " + e.message, "failed");
    }
}

// Standalone worker-stats automation (schedulable — unlike collectStats()
// this doesn't require a human to have already opened the popup manually;
// it auto-clicks if the popup is open, else falls back to history CSV).
async function collectWorkerAuto() {
    if (wmAutomationBlocked("the Worker Stats automation")) return;
    wmLastWorkerAlertFingerprint = "";
    try {
        const res = await fetch("/api/windchill-monitoring/worker-stats-auto", { method: "POST" });
        const r   = await res.json();
        if ((r.worker_stats || []).length > 0) {
            renderWorkerStats(r.worker_stats);
            setFooterTime("workerFooterTime", _fmtRowTs(r.completed_at) || latestRunTime(r.worker_stats, ["captured_at", "capture_timestamp"]) || footerNowTime());
            if (r.worker_stats_stale || !r.success) showWorkerStaleWarning(r.worker_stats, r.message);
        }
        updateLocalStatus(r.success ? STATUS_MESSAGES.COMPLETED : STATUS_MESSAGES.WARNING,
            r.message || "Worker stats checked.",
            r.success ? "completed" : "warning");
    } catch (e) {
        updateLocalStatus(STATUS_MESSAGES.FAILED, "Worker automation error: " + e.message, "failed");
    }
}

// ── KPI tile click — gated by preferences ────────────────────────────────────
function wmKpiClick(section, automationFn) {
    const kc = (wmPrefs && wmPrefs.kpi_click) || { trigger_automation: true, open_table: true };
    if (kc.open_table !== false) showSection(section);
    if (kc.trigger_automation !== false && typeof automationFn === "function") automationFn();
}

// ── Export ────────────────────────────────────────────────────────────────────
function exportTable(tableId, name) {
    try {
        let csv = "";
        document.getElementById(tableId).querySelectorAll("tr").forEach(r => {
            csv += Array.from(r.querySelectorAll("th,td")).map(c => `"${c.innerText.replace(/"/g,'""')}"`).join(",") + "\r\n";
        });
        // Leading BOM so Excel detects UTF-8 instead of guessing cp1252 and
        // mangling em-dashes/ellipses (e.g. "—" -> "â€"") in cell text.
        const blob = new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8;" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `windchill_${name}_${new Date().toISOString().slice(0,10)}.csv`;
        document.body.appendChild(a); a.click(); document.body.removeChild(a);
        URL.revokeObjectURL(url);
        updateLocalStatus(STATUS_MESSAGES.COMPLETED, "CSV downloaded.", "completed");
    } catch (e) { updateLocalStatus(STATUS_MESSAGES.FAILED, "Export error.", "failed"); }
}

// ── Preferences-driven per-tracker scheduler ──────────────────────────────────
// Each tracker runs on its own recursive setTimeout (not setInterval) so a
// preference change (interval, enabled, pause) takes effect on the tracker's
// next tick without needing a page reload.
const WM_TRACKER_RUNNERS = {
    worker:       collectWorkerAuto,
    cadadmin:     runCadadminAutomation,
    transactions: () => runFailuresAutomation("current_day"),
    wvs:          runWvsAutomation,
};

function wmTrackerIsActive(key) {
    if (window.WM_CAN_AUTOMATE === false) return false;
    if (!wmPrefs || !wmPrefs.automation || !wmPrefs.automation.master_enabled) return false;
    const t = wmPrefs.automation.trackers && wmPrefs.automation.trackers[key];
    if (!t || !t.enabled) return false;
    if (t.paused_until && new Date(t.paused_until).getTime() > Date.now()) return false;
    return true;
}

// All 4 trackers used to fire together 5s after every page load, driving 4
// concurrent Selenium automations against the one shared Edge browser at
// once. Reloading/revisiting the dashboard (or leaving it open in more than
// one tab) stacked overlapping bursts on top of each other, each degrading
// the shared browser's tab state further for the next. Staggering each
// tracker's FIRST fire spreads a single page load's burst out so they run
// one at a time instead of all at once.
const WM_TRACKER_INITIAL_STAGGER_MS = {
    worker:       5000,
    cadadmin:     35000,
    transactions: 65000,
    wvs:          95000,
};

function scheduleTracker(key) {
    const runFn = WM_TRACKER_RUNNERS[key];
    // The stagger above only spreads out one page load's own 4 trackers.
    // It does nothing for the dashboard being open in multiple tabs/windows
    // at once — each tab runs this exact same scheduler independently, on
    // its own clock, with no coordination between them. Having N dashboard
    // tabs open meant N concurrent automations firing on unrelated
    // schedules, which looks like continuous triggering from outside.
    // localStorage is shared across same-origin tabs, so recording each
    // tracker's last-run time there lets every tab agree on whether it's
    // actually due, regardless of which tab happens to run it.
    const storageKey = `wm_tracker_last_run_${key}`;
    const tick = async () => {
        const t = wmPrefs && wmPrefs.automation && wmPrefs.automation.trackers[key];
        const intervalMin = (t && t.interval_minutes) || 60;
        if (wmTrackerIsActive(key)) {
            const lastRun = Number(localStorage.getItem(storageKey) || 0);
            const dueAt = lastRun + intervalMin * 60 * 1000;
            if (Date.now() >= dueAt) {
                localStorage.setItem(storageKey, String(Date.now()));
                console.log(`[AutoRefresh:${key}] running at ` + nowTime());
                try { await runFn(true); } catch (e) { console.error(`[AutoRefresh:${key}]`, e); }
                setEl("wmLogTime", nowTime());
            } else {
                console.log(`[AutoRefresh:${key}] skipped — another tab ran it at ` + new Date(lastRun).toLocaleTimeString());
            }
        }
        const delayMs = wmTrackerIsActive(key) ? intervalMin * 60 * 1000 : 60 * 1000;
        setTimeout(tick, delayMs);
    };
    setTimeout(tick, WM_TRACKER_INITIAL_STAGGER_MS[key] || 5000);
}

function startAutoRefresh() {
    // Edge-dependent automation is owned by the server scheduler. Starting
    // it here would make every page refresh create another set of timers.
    setEl("wmLogTime", nowTime());
    setEl("autoRefreshStatus", window.WM_CAN_AUTOMATE === false
        ? "Auto-refresh: read-only account — showing admin's last saved data"
        : "Auto-refresh: per-tracker (see Preferences)");
}

// ── Preferences panel ─────────────────────────────────────────────────────────
const WM_TRACKER_LABELS = {
    worker:       "Worker Nodes",
    cadadmin:     "Cadadmin Checkout",
    transactions: "Transaction List (Failures)",
    wvs:          "WVS Queue",
    change_report: "Failed ESI Transaction",
    distribution_targets: "Pending ESI Transaction",
    onr_doc:      "ONR Document History",
};

const WM_TIMING_TRACKER_LABELS = {
    transactions: "Transaction List (Failures)", wvs: "WVS Queue",
    worker: "Worker Nodes", cadadmin: "Cadadmin Checkout",
};
let wmTimingPrefs = null;

function wmTimingLabel(key) {
    return key.split("_").map(word => word.charAt(0).toUpperCase() + word.slice(1)).join(" ");
}

async function loadWmTimingPreferences() {
    if (!window.WM_IS_ADMIN) return;
    const status = document.getElementById("wmTimingStatus");
    try {
        const r = await fetch("/api/windchill-monitoring/timing-preferences", {cache: "no-store"});
        const j = await r.json();
        if (!r.ok || !j.success) throw new Error(j.message || "Could not load timing preferences.");
        wmTimingPrefs = j.timings;
        renderWmTimingPreferences();
        if (status) status.textContent = "";
    } catch (e) {
        if (status) status.textContent = e.message;
    }
}

function renderWmTimingPreferences() {
    const host = document.getElementById("wmTimingRows");
    if (!host || !wmTimingPrefs) return;
    host.innerHTML = Object.entries(wmTimingPrefs).map(([tracker, settings]) => `
        <div class="settings-group" data-timing-tracker="${tracker}" style="border:1px solid #e5e7eb;border-radius:8px;padding:10px;margin-bottom:10px;">
            <label class="settings-label">${WM_TIMING_TRACKER_LABELS[tracker] || wmTimingLabel(tracker)}</label>
            <div style="display:grid;grid-template-columns:minmax(180px,1fr) 90px;gap:6px 10px;align-items:center;">
                ${Object.entries(settings).map(([setting, value]) => `
                    <label for="wmTiming-${tracker}-${setting}" style="font-size:11px;">${wmTimingLabel(setting)}</label>
                    <input id="wmTiming-${tracker}-${setting}" class="wm-timing-input" data-setting="${setting}"
                           type="number" min="0.1" max="3600" step="0.1" value="${value}" style="width:82px;" required>
                `).join("")}
            </div>
        </div>`).join("");
}

async function saveWmTimingPreferences() {
    if (!window.WM_IS_ADMIN) return;
    const timings = {};
    let invalid = false;
    document.querySelectorAll("#wmTimingRows [data-timing-tracker]").forEach(row => {
        const tracker = row.dataset.timingTracker;
        timings[tracker] = {};
        row.querySelectorAll(".wm-timing-input").forEach(input => {
            const value = Number(input.value);
            if (!Number.isFinite(value) || value < 0.1 || value > 3600) invalid = true;
            timings[tracker][input.dataset.setting] = value;
        });
    });
    const status = document.getElementById("wmTimingStatus");
    if (invalid) {
        if (status) status.textContent = "Enter values between 0.1 and 3600 seconds.";
        return;
    }
    try {
        const r = await fetch("/api/windchill-monitoring/timing-preferences", {
            method: "POST", headers: {"Content-Type": "application/json"},
            body: JSON.stringify({timings}),
        });
        const j = await r.json();
        if (!r.ok || !j.success) throw new Error(j.message || "Could not save timing preferences.");
        wmTimingPrefs = j.timings;
        renderWmTimingPreferences();
        if (status) status.textContent = "Saved " + nowTime();
    } catch (e) {
        if (status) status.textContent = e.message;
    }
}

// Quick date-range presets for the Transaction Filter date range setting.
// Values must match common/utils/date_presets.py's DATE_PRESETS.
const WM_DATE_PRESETS = [
    ["last_7_days",  "Last 7 Days"],
    ["last_30_days", "Last 30 Days"],
    ["last_60_days", "Last 60 Days"],
    ["last_90_days", "Last 90 Days"],
    ["this_week",    "This Week"],
    ["last_week",    "Last Week"],
    ["this_month",   "This Month"],
    ["last_month",   "Last Month"],
];

function wmDashboardRangeRows(rows, key, tracker) {
    const value = wmPrefs?.dashboard_data_ranges?.[tracker] || {};
    const defaultDays = tracker === "transactions"
        ? Number(wmPrefs?.automation?.transaction_date_range_days || 7)
        : 0;
    const days = value.mode === "manual" ? Number(value[key] || 0) : defaultDays;
    if (!days) return rows || [];
    const cutoff = new Date();
    cutoff.setHours(0, 0, 0, 0);
    cutoff.setDate(cutoff.getDate() - (days - 1));
    // ESI history can be captured again long after the transaction started.
    // Its dashboard age must therefore come from the Windchill transaction
    // date, not from the history snapshot timestamp.
    const esiTracker = tracker === "change_report" || tracker === "distribution_targets";
    const fields = esiTracker
        ? ["start_date"]
        : ["time", "captured_at", "checkout_date", "start_date", "last_modified", "created"];
    return (rows || []).filter(row => {
        const raw = fields.map(field => row?.[field]).find(Boolean);
        if (!raw) return false;
        const date = new Date(String(raw).replace(/ (CEST|CET|UTC)$/, "").replace(" ", "T"));
        return !Number.isNaN(date.getTime()) && date >= cutoff;
    });
}

function wmDashboardEffectiveDays(tracker, key, defaultDays) {
    const value = wmPrefs?.dashboard_data_ranges?.[tracker] || {};
    return value.mode === "manual" ? Number(value[key] || 0) : Number(defaultDays || 0);
}

async function loadWmPreferences() {
    try {
        const r = await fetch("/api/windchill-monitoring/preferences");
        const j = await r.json();
        if (j.success) wmPrefs = j.preferences;
    } catch (e) { console.error("[Preferences] load failed", e); }
    renderWmPreferencesUI();
    renderWmFilteringUI();
    applyWmWidgetVisibility();
    renderWmDashboardUI();
    if (window.WMPage2) await window.WMPage2.loadHistory();
}

// ── Dashboard tab — show/hide KPI tiles ──────────────────────────────────────
const WM_WIDGET_LABELS = {
    kpi_failure:  "Integration Failures tile",
    kpi_wvs:      "Active WVS Jobs tile",
    kpi_worker:   "Worker Nodes tile",
    kpi_cadadmin: "Cadadmin Checked Out tile",
    kpi_change_report: "Failed ESI Transaction tile",
    kpi_disttarget: "Pending ESI Transaction tile",
    kpi_onr_cache: "ONR Doc Cache Update tile",
};

function applyWmWidgetVisibility() {
    const widgets = (wmPrefs && wmPrefs.dashboard_widgets) || {};
    document.querySelectorAll("[data-widget]").forEach(el => {
        const key = el.dataset.widget;
        el.style.display = (widgets[key] === false) ? "none" : "";
    });
}

async function wmCloseWidget(key) {
    if (!wmPrefs) wmPrefs = {};
    if (!wmPrefs.dashboard_widgets) wmPrefs.dashboard_widgets = {};
    wmPrefs.dashboard_widgets[key] = false;
    applyWmWidgetVisibility();
    try {
        const r = await fetch("/api/windchill-monitoring/preferences", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ dashboard_widgets: { [key]: false } })
        });
        const j = await r.json();
        if (j.success) { wmPrefs = j.preferences; renderWmDashboardUI(); }
    } catch (e) { console.error("[Dashboard] close widget failed", e); }
}

function renderWmDashboardUI() {
    const el = document.getElementById("wmDashboardSectionBody");
    if (!el) return;
    const widgets = (wmPrefs && wmPrefs.dashboard_widgets) || {};
    const ranges = (wmPrefs && wmPrefs.dashboard_data_ranges) || {};
    const automation = (wmPrefs && wmPrefs.automation) || {};
    const defaultLabels = {
        worker: "KPI and mini cards: current worker snapshot",
        cadadmin: "KPI and mini cards: current checkout snapshot",
        transactions: `KPI and mini cards: last ${automation.transaction_date_range_days || 7} days`,
        wvs: "KPI and mini cards: current WVS queue snapshot",
        change_report: `KPI and mini cards: last ${automation.esi_failed_date_range_days || 1} day${Number(automation.esi_failed_date_range_days || 1) === 1 ? "" : "s"}`,
        distribution_targets: `KPI and mini cards: last ${automation.esi_pending_date_range_days || 1} day${Number(automation.esi_pending_date_range_days || 1) === 1 ? "" : "s"}`,
        onr_doc: `KPI: latest cache update; mini cards: last ${automation.onr_date_range_days || 30} days`,
    };
    const rangeRows = Object.entries(WM_TRACKER_LABELS).map(([key, label]) => {
        const value = ranges[key] || {}, manual = value.mode === "manual";
        return `<div class="settings-subgroup wm-dashboard-range-row" data-tracker="${key}"><label class="settings-sublabel">${label}</label>
            <select class="settings-input wm-range-mode" onchange="wmToggleRangeMode(this)"><option value="default" ${!manual ? "selected" : ""}>Default (current behavior)</option><option value="manual" ${manual ? "selected" : ""}>Manual</option></select>
            <div class="wm-default-range-label settings-hint" style="margin:6px 0 0;${manual ? "display:none;" : ""}">Default: ${defaultLabels[key]}</div>
            <div class="wm-manual-range-fields" style="${!manual ? "display:none;" : ""}"><span class="settings-hint">KPI days</span><input type="number" class="settings-input wm-kpi-days" min="0" max="3650" value="${value.kpi_days || 0}" ${!manual ? "disabled" : ""}>
            <span class="settings-hint">Mini-card days</span><input type="number" class="settings-input wm-mini-days" min="0" max="3650" value="${value.mini_card_days || 0}" ${!manual ? "disabled" : ""}></div></div>`;
    }).join("");
    el.innerHTML = rangeRows + Object.keys(WM_WIDGET_LABELS).map(key => {
        const visible = widgets[key] !== false;
        return `<label class="settings-radio-option" style="display:flex;align-items:center;gap:6px;">
            <input type="checkbox" ${visible ? "checked" : ""} onchange="wmSetWidgetVisible('${key}', this.checked)">
            ${WM_WIDGET_LABELS[key]}</label>`;
    }).join("") + '<button class="settings-save-btn" style="margin-top:14px" onclick="saveWmDashboardRange()">Save dashboard ranges</button>';
}

async function saveWmDashboardRange() {
    const dashboard_data_ranges = {};
    for (const row of document.querySelectorAll(".wm-dashboard-range-row")) {
        const mode = row.querySelector(".wm-range-mode").value;
        const kpi_days = Number(row.querySelector(".wm-kpi-days").value);
        const mini_card_days = Number(row.querySelector(".wm-mini-days").value);
        if (![kpi_days, mini_card_days].every(v => Number.isInteger(v) && v >= 0 && v <= 3650)) return;
        dashboard_data_ranges[row.dataset.tracker] = {mode, kpi_days, mini_card_days};
    }
    const r = await fetch("/api/windchill-monitoring/preferences", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({dashboard_data_ranges})});
    const j = await r.json();
    if (j.success) {
        wmPrefs = j.preferences;
        await loadFromCSV();
        if (window.WMPage2) await window.WMPage2.loadHistory();
        renderWmDashboardUI();
    }
}

function wmToggleRangeMode(select) {
    const row = select.closest(".wm-dashboard-range-row");
    const manual = select.value === "manual";
    row.querySelector(".wm-default-range-label").style.display = manual ? "none" : "";
    row.querySelector(".wm-manual-range-fields").style.display = manual ? "" : "none";
    row.querySelectorAll("input").forEach(input => { input.disabled = !manual; });
}

async function wmSetWidgetVisible(key, visible) {
    if (!wmPrefs) wmPrefs = {};
    if (!wmPrefs.dashboard_widgets) wmPrefs.dashboard_widgets = {};
    wmPrefs.dashboard_widgets[key] = visible;
    applyWmWidgetVisibility();
    try {
        const r = await fetch("/api/windchill-monitoring/preferences", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ dashboard_widgets: { [key]: visible } })
        });
        const j = await r.json();
        if (j.success) wmPrefs = j.preferences;
    } catch (e) { console.error("[Dashboard] save widget visibility failed", e); }
}

// ── Filtering tab — user-defined output filters per tracker ─────────────────
const WM_FILTER_OPS = [
    { value: "contains",     label: "contains" },
    { value: "not_contains", label: "does not contain" },
    { value: "equals",       label: "equals" },
    { value: "not_equals",   label: "does not equal" },
];

function renderWmFilteringUI() {
    const el = document.getElementById("wmFilteringSectionBody");
    if (!el || !wmPrefs) return;
    const filters = wmPrefs.custom_filters || [];
    const trackerOptions = Object.keys(WM_TRACKER_LABELS)
        .map(k => `<option value="${k}">${WM_TRACKER_LABELS[k]}</option>`).join("");
    const opOptions = WM_FILTER_OPS.map(o => `<option value="${o.value}">${o.label}</option>`).join("");

    const rows = filters.map((f, i) => `
        <div class="wm-pref-row" data-index="${i}" style="display:flex;gap:6px;align-items:center;margin-bottom:6px;">
            <select class="wm-filter-tracker" style="font-size:11px;">${trackerOptions.replace(
                `<option value="${f.tracker}">`, `<option value="${f.tracker}" selected>`)}</select>
            <input type="text" class="wm-filter-field" placeholder="field" value="${f.field || ""}" style="width:110px;font-size:11px;">
            <select class="wm-filter-op" style="font-size:11px;">${opOptions.replace(
                `<option value="${f.op}">`, `<option value="${f.op}" selected>`)}</select>
            <input type="text" class="wm-filter-value" placeholder="value" value="${f.value || ""}" style="width:100px;font-size:11px;">
            <button type="button" class="panel-btn" style="padding:2px 8px;" onclick="wmRemoveFilterRow(this)">✕</button>
        </div>`).join("");

    el.innerHTML = `
        <div id="wmFilterRows">${rows}</div>
        <button type="button" class="panel-btn" style="margin-top:4px;" onclick="wmAddFilterRow()">+ Add filter</button>
        <div><button class="settings-save-btn" style="margin-top:14px;" onclick="saveWmFilters()">💾 Save Filters</button></div>`;
}

function wmAddFilterRow() {
    if (!wmPrefs) wmPrefs = {};
    if (!wmPrefs.custom_filters) wmPrefs.custom_filters = [];
    wmPrefs.custom_filters.push({ tracker: Object.keys(WM_TRACKER_LABELS)[0], field: "", op: "contains", value: "" });
    renderWmFilteringUI();
}

function wmRemoveFilterRow(btn) {
    const index = Number(btn.closest(".wm-pref-row").dataset.index);
    wmPrefs.custom_filters.splice(index, 1);
    renderWmFilteringUI();
}

async function saveWmFilters() {
    const custom_filters = [];
    document.querySelectorAll("#wmFilterRows .wm-pref-row").forEach(row => {
        const field = row.querySelector(".wm-filter-field").value.trim();
        if (!field) return;
        custom_filters.push({
            tracker: row.querySelector(".wm-filter-tracker").value,
            field,
            op: row.querySelector(".wm-filter-op").value,
            value: row.querySelector(".wm-filter-value").value,
        });
    });
    try {
        const r = await fetch("/api/windchill-monitoring/preferences", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ custom_filters })
        });
        const j = await r.json();
        if (j.success) {
            wmPrefs = j.preferences;
            renderWmFilteringUI();
            _showToast("✅ Filters saved", "success");
        }
    } catch (e) { console.error("[Filters] save failed", e); }
}

function renderWmPreferencesUI() {
    if (!wmPrefs) return;
    const masterEl = document.getElementById("wmPrefMasterEnabled");
    if (masterEl) masterEl.checked = !!wmPrefs.automation.master_enabled;

    const dateRangeEl = document.getElementById("wmPrefTxDateRangeDays");
    if (dateRangeEl) dateRangeEl.value = wmPrefs.automation.transaction_date_range_days || 7;

    const activePreset = wmPrefs.automation.transaction_date_range_preset || "custom";
    const presetRowsEl = document.getElementById("wmPrefTxDateRangePresetRows");
    if (presetRowsEl) {
        presetRowsEl.innerHTML = WM_DATE_PRESETS.map(([value, label]) => `
            <label class="settings-radio-option" style="gap:6px;">
                <input type="radio" name="wmPrefTxDateRangePreset" value="${value}"
                       ${activePreset === value ? "checked" : ""} onchange="saveWmPreferences()">
                ${label}
            </label>`).join("");
    }
    const customRadioEl = document.getElementById("wmPrefTxDateRangePresetCustom");
    if (customRadioEl) customRadioEl.checked = activePreset === "custom";

    const page2Ranges = {
        wmPrefEsiFailedDateRangeDays: ["esi_failed_date_range_days", 1],
        wmPrefEsiPendingDateRangeDays: ["esi_pending_date_range_days", 1],
        wmPrefOnrDateRangeDays: ["onr_date_range_days", 30],
    };
    Object.entries(page2Ranges).forEach(([id, [key, fallback]]) => {
        const input = document.getElementById(id);
        if (input) input.value = wmPrefs.automation[key] || fallback;
    });

    const trigEl = document.getElementById("wmPrefKpiTriggerAutomation");
    const openEl = document.getElementById("wmPrefKpiOpenTable");
    if (trigEl) trigEl.checked = wmPrefs.kpi_click.trigger_automation !== false;
    if (openEl) openEl.checked = wmPrefs.kpi_click.open_table !== false;

    const rowsEl = document.getElementById("wmPrefTrackerRows");
    if (!rowsEl) return;
    rowsEl.innerHTML = Object.keys(WM_TRACKER_LABELS).map(key => {
        const t = wmPrefs.automation.trackers[key] || {};
        const pausedActive = t.paused_until && new Date(t.paused_until).getTime() > Date.now();
        const pausedText = pausedActive
            ? `Paused until ${new Date(t.paused_until).toLocaleTimeString("en-GB", {hour:"2-digit",minute:"2-digit"})}`
            : "";
        const categoryControls = key === "wvs" ? `
            <div class="wm-pref-categories" style="display:flex;flex-wrap:wrap;gap:10px;margin-top:7px;font-size:11px;">
                ${[["ready", "Ready Jobs"], ["executing", "Executing Jobs"], ["failed", "Failed Jobs"]].map(([categoryKey, label]) => `
                    <label><input type="checkbox" class="wm-pref-category" data-category="${categoryKey}"
                        ${t.categories?.[categoryKey] !== false ? "checked" : ""}> ${label}</label>
                `).join("")}
            </div>` : "";
        return `
        <div class="wm-pref-row" data-tracker="${key}" style="border:1px solid #e5e7eb;border-radius:8px;padding:8px 10px;margin-bottom:8px;">
            <label style="font-size:12px;font-weight:600;display:flex;align-items:center;gap:6px;">
                <input type="checkbox" class="wm-pref-enabled" ${t.enabled ? "checked" : ""}>
                ${WM_TRACKER_LABELS[key]}
            </label>
            <div style="display:flex;align-items:center;gap:6px;margin-top:6px;font-size:11px;">
                <span>Every</span>
                <input type="number" class="wm-pref-interval" min="5" step="5" value="${t.interval_minutes || 60}" style="width:56px;">
                <span>min</span>
                <select class="wm-pref-pause" style="margin-left:auto;font-size:11px;">
                    <option value="">Pause…</option>
                    <option value="30">30 min</option>
                    <option value="60">1 hour</option>
                    <option value="240">4 hours</option>
                </select>
                ${pausedActive ? `<button type="button" class="panel-btn wm-pref-resume" style="padding:2px 8px;">Resume</button>` : ""}
            </div>
            ${pausedText ? `<div style="font-size:10px;color:#d97706;margin-top:4px;">${pausedText}</div>` : ""}
            ${categoryControls}
        </div>`;
    }).join("");

    rowsEl.querySelectorAll(".wm-pref-resume").forEach(btn => {
        btn.addEventListener("click", (e) => {
            const key = e.target.closest(".wm-pref-row").dataset.tracker;
            wmPrefs.automation.trackers[key].paused_until = null;
            saveWmPreferences();
        });
    });
    rowsEl.querySelectorAll(".wm-pref-enabled, .wm-pref-interval, .wm-pref-category").forEach(el => {
        el.addEventListener("change", () => saveWmPreferences());
    });
    rowsEl.querySelectorAll(".wm-pref-pause").forEach(el => {
        el.addEventListener("change", (e) => { if (e.target.value) saveWmPreferences(); });
    });
}

function wmCollectPreferencesFromUI() {
    const trackers = {};
    document.querySelectorAll("#wmPrefTrackerRows .wm-pref-row").forEach(row => {
        const key = row.dataset.tracker;
        const existing = (wmPrefs && wmPrefs.automation.trackers[key]) || {};
        const pauseMinutes = row.querySelector(".wm-pref-pause").value;
        let paused_until = existing.paused_until || null;
        if (pauseMinutes) paused_until = new Date(Date.now() + Number(pauseMinutes) * 60000).toISOString();
        trackers[key] = {
            enabled: row.querySelector(".wm-pref-enabled").checked,
            interval_minutes: Number(row.querySelector(".wm-pref-interval").value) || existing.interval_minutes || 60,
            paused_until
        };
        const categoryInputs = row.querySelectorAll(".wm-pref-category");
        if (categoryInputs.length) {
            trackers[key].categories = {};
            categoryInputs.forEach(input => trackers[key].categories[input.dataset.category] = input.checked);
        }
    });
    const checkedPreset = document.querySelector('input[name="wmPrefTxDateRangePreset"]:checked');
    return {
        automation: {
            master_enabled: document.getElementById("wmPrefMasterEnabled")?.checked ?? true,
            transaction_date_range_days: Number(document.getElementById("wmPrefTxDateRangeDays")?.value) || 7,
            transaction_date_range_preset: checkedPreset ? checkedPreset.value : "custom",
            esi_failed_date_range_days: Number(document.getElementById("wmPrefEsiFailedDateRangeDays")?.value) || 1,
            esi_pending_date_range_days: Number(document.getElementById("wmPrefEsiPendingDateRangeDays")?.value) || 1,
            onr_date_range_days: Number(document.getElementById("wmPrefOnrDateRangeDays")?.value) || 30,
            trackers
        },
        kpi_click: {
            trigger_automation: document.getElementById("wmPrefKpiTriggerAutomation")?.checked ?? true,
            open_table: document.getElementById("wmPrefKpiOpenTable")?.checked ?? true
        }
    };
}

// ── Toast (shared, safe to re-declare with guard) ────────────────────────────
if (typeof window._showToast === "undefined") {
    window._showToast = function(msg, type) {
        var t = document.getElementById("opsToast");
        if (!t) {
            t = document.createElement("div");
            t.id = "opsToast";
            t.style.cssText = "position:fixed;bottom:24px;right:24px;z-index:99997;max-width:420px;padding:12px 18px;border-radius:10px;font-size:13px;font-weight:600;box-shadow:0 4px 20px rgba(0,0,0,.18);transition:opacity .4s;cursor:pointer;display:none;color:#fff;";
            t.onclick = function(){ t.style.opacity="0"; setTimeout(function(){t.style.display="none";},400); };
            document.body.appendChild(t);
        }
        var bg = {info:"#1e3a5f",success:"#16a34a",warning:"#d97706",error:"#dc2626"};
        t.style.background = bg[type]||bg.info;
        t.style.display="block"; t.style.opacity="1";
        t.textContent = msg;
        clearTimeout(t._t);
        t._t = setTimeout(function(){t.style.opacity="0";setTimeout(function(){t.style.display="none";},400);},6000);
    };
}

async function saveWmPreferences() {
    const payload = wmCollectPreferencesFromUI();
    try {
        const r = await fetch("/api/windchill-monitoring/preferences", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });
        const j = await r.json();
        if (j.success) {
            wmPrefs = j.preferences;
            renderWmPreferencesUI();
            const statusEl = document.getElementById("wmPrefStatus");
            if (statusEl) { statusEl.textContent = "Saved " + nowTime(); setTimeout(() => statusEl.textContent = "", 3000); }
            _showToast("✅ Automation preferences saved", "success");
        } else {
            _showToast("❌ " + (j.message || "Save failed"), "error");
        }
    } catch (e) {
        console.error("[Preferences] save failed", e);
        _showToast("❌ Save failed", "error");
    }
}

// Disables the live-automation buttons for read-only accounts up front,
// instead of letting them be clicked and 403 (see wmAutomationBlocked).
function applyWmAutomationAccessUI() {
    if (window.WM_CAN_AUTOMATE !== false) return;
    const tip = "Read-only account — ask an admin to run live automation.";
    ["btnRunAutomation", "btnRunAutomationTb", "btnCollectStats", "btnCollectStatsTb", "btnRunExport"].forEach(id => {
        const el = document.getElementById(id);
        if (!el) return;
        el.disabled = true;
        el.title = tip;
        el.classList.add("wm-disabled");
    });
}

// ── Target System Export (ad-hoc report — no history storage) ───────────────
function _wmDefaultExportDates() {
    const toEl = document.getElementById("exportToDate");
    const fromEl = document.getElementById("exportFromDate");
    if (!toEl || !fromEl || toEl.value || fromEl.value) return;
    const today = new Date();
    const weekAgo = new Date(today); weekAgo.setDate(weekAgo.getDate() - 7);
    const iso = (d) => d.toISOString().slice(0, 10);
    toEl.value = iso(today);
    toEl.max = iso(today);
    fromEl.value = iso(weekAgo);
    fromEl.max = iso(today);
}

async function runTransactionExport() {
    if (wmAutomationBlocked("the Target Export report")) return;
    const targetSystem = (document.getElementById("exportTargetSystem").value || "").trim();
    const fromDate = document.getElementById("exportFromDate").value;
    const toDate = document.getElementById("exportToDate").value;
    const status = document.getElementById("exportStatus").value || "";
    const resultBox = document.getElementById("exportResultBox");

    if (!targetSystem) {
        updateLocalStatus(STATUS_MESSAGES.WARNING, "Enter a target system first.", "warning");
        return;
    }
    if (!fromDate || !toDate) {
        updateLocalStatus(STATUS_MESSAGES.WARNING, "Pick both a From and To date.", "warning");
        return;
    }
    if (fromDate > toDate) {
        updateLocalStatus(STATUS_MESSAGES.WARNING, "From date must be before To date.", "warning");
        return;
    }

    setBtn("btnRunExport", "⏳ Running…", true);
    if (resultBox) resultBox.textContent = "";
    updateLocalStatus(STATUS_MESSAGES.PROCESSING,
        `Filtering "${targetSystem}" transactions (${fromDate} → ${toDate}, status=${status || "All"})… `
        + `this can take a while for large result sets.`, "processing");
    try {
        const res = await fetch("/api/windchill-monitoring/export-transactions-excel", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ target_system: targetSystem, from_date: fromDate, to_date: toDate, status })
        });
        const ct = res.headers.get("Content-Type") || "";
        if (res.ok && ct.includes("spreadsheet")) {
            const blob = await res.blob();
            const url = URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = url;
            a.download = `windchill_transactions_${targetSystem}_${fromDate}_to_${toDate}.xlsx`;
            document.body.appendChild(a); a.click(); document.body.removeChild(a);
            URL.revokeObjectURL(url);
            if (resultBox) resultBox.textContent = `Excel report downloaded for "${targetSystem}".`;
            updateLocalStatus(STATUS_MESSAGES.COMPLETED, "Excel report downloaded.", "completed");
        } else {
            const j = await res.json();
            if (resultBox) resultBox.textContent = j.message || "No matching transactions found.";
            updateLocalStatus(j.success ? STATUS_MESSAGES.COMPLETED : STATUS_MESSAGES.WARNING,
                j.message || "Export failed.", j.success ? "completed" : "warning");
        }
    } catch (e) {
        if (resultBox) resultBox.textContent = "Export error: " + e.message;
        updateLocalStatus(STATUS_MESSAGES.FAILED, "Export error: " + e.message, "failed");
    } finally {
        setBtn("btnRunExport", "📊 Run & Export to Excel", false);
    }
}

// ── Init ──────────────────────────────────────────────────────────────────────
/* Add the complete value as a tooltip only when a responsive table cell is
   actually truncated. Delegation covers rows rendered after page load. */
document.addEventListener("mouseover", (event) => {
    const cell = event.target.closest(".wm-table-card .ops-table tbody td");
    if (!cell || cell.dataset.wmOverflowTitleChecked === "1") return;
    cell.dataset.wmOverflowTitleChecked = "1";
    if (cell.scrollWidth > cell.clientWidth && !cell.title) {
        cell.title = cell.textContent.trim();
    }
});

document.addEventListener("DOMContentLoaded", async () => {
    restoreFooterTimes();   // show last-known timestamps instantly, before CSV fetch
    applyWmAutomationAccessUI();
    _wmDefaultExportDates();
    // loadFromCSV()'s date-range filter reads wmPrefs.automation — must wait
    // for preferences to load first, or every fresh page load (incl. an app
    // restart) silently falls back to the 7-day default instead of the
    // user's saved range, hiding rows that are actually within their window.
    await loadWmPreferences();
    await loadFromCSV();
    startAutoRefresh();
    setInterval(syncCompletedTrackers, 2000);
});
