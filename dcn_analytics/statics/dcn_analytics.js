let monthlyChartInstance = null;


// ======================================================
// PAGE LOAD
// ======================================================
document.addEventListener(
    "DOMContentLoaded",
    () => {

        initializeDashboard();

    }
);


// ======================================================
// INITIALIZE
// ======================================================
function initializeDashboard() {

    bindEvents();

    showSidebarPanel("kpi");

    handleDateFilterType();

    loadDashboard();

}


// ======================================================
// EVENTS
// ======================================================
function bindEvents() {

    // ==========================================
    // REFRESH
    // ==========================================
    document
        .getElementById("refreshBtn")
        ?.addEventListener(
            "click",
            loadDashboard
        );


    // ==========================================
    // APPLY FILTERS (FIXED EVENT LISTENER MATCHES)
    // ==========================================
    // 1. Check for standard local ID names
    document
        .getElementById("applyFiltersBtn")
        ?.addEventListener("click", applyDashboardFilters);

    // 2. Add structural string match fallback for the top platform layout action header
    const topBarFilterBtn = Array.from(document.querySelectorAll("button")).find(
        btn => btn.textContent.trim() === "Apply Filters"
    );
    if (topBarFilterBtn) {
        topBarFilterBtn.addEventListener("click", applyDashboardFilters);
        console.log("✓ Attached filter interceptor to Platform Header Button");
    }

    // ==========================================
    // DOWNLOAD BUTTONS
    // ==========================================
    document
        .getElementById("downloadMonthlyBtn")
        ?.addEventListener(
            "click",
            downloadMonthlyReport
        );

    document
        .getElementById("downloadDailyBtn")
        ?.addEventListener(
            "click",
            downloadDailyReport
        );

    // ==========================================
    // UPLOAD EXCEL INTERCEPTOR
    // ==========================================
    document
        .getElementById("uploadExcel")
        ?.addEventListener(
            "change",
            handleExcelUpload
        );

    // ==========================================
    // FULL CONSOLIDATED DASHBOARD DOWNLOAD
    // ==========================================
    document
        .getElementById("downloadFullDashboardBtn")
        ?.addEventListener(
            "click",
            () => { triggerDownload("/api/dcn-analytics/download/full-dashboard"); }
        );

    // Clear Workspace Fix
    document.getElementById("clearWorkspaceBtn")?.addEventListener("click", () => {
        // Reset inputs
        if(document.getElementById("dateFilterType")) document.getElementById("dateFilterType").value = "none";
        if(document.getElementById("startDate")) document.getElementById("startDate").value = "";
        if(document.getElementById("endDate")) document.getElementById("endDate").value = "";
        
        // Check all year checkboxes
        document.querySelectorAll('#yearSection .year-checkbox-grid input[type="checkbox"]').forEach(cb => cb.checked = true);
        
        // Uncheck quick radio buttons
        document.querySelectorAll('input[name="quickDate"]').forEach(rb => rb.checked = false);
        
        handleDateFilterType();
        loadDashboard(); // Restores baseline dataset view
    });
}


// ======================================================
// SIDEBAR PANEL SWITCH
// ======================================================
function showSidebarPanel(type) {

    // ==========================================
    // REMOVE ACTIVE
    // ==========================================
    document
        .querySelectorAll(".dock-item")
        .forEach(item => {

            item.classList.remove(
                "active-dock"
            );

        });


    // ==========================================
    // HIDE PANELS
    // ==========================================
    document
        .querySelectorAll(".dock-section")
        .forEach(section => {

            section.classList.remove(
                "active-section"
            );

        });


    // ==========================================
    // KPI
    // ==========================================
    if (type === "kpi") {

        document
            .getElementById("kpi-section")
            ?.classList.add(
                "active-section"
            );

        document
            .getElementById("kpiDockBtn")
            ?.classList.add(
                "active-dock"
            );

    }


    // ==========================================
    // FILTER
    // ==========================================
    else if (type === "filter") {

        document
            .getElementById("filter-section")
            ?.classList.add(
                "active-section"
            );

        document
            .getElementById("filterDockBtn")
            ?.classList.add(
                "active-dock"
            );

    }


    // ==========================================
    // DOWNLOAD
    // ==========================================
    else if (type === "download") {

        document
            .getElementById("download-section")
            ?.classList.add(
                "active-section"
            );

        document
            .getElementById("downloadDockBtn")
            ?.classList.add(
                "active-dock"
            );

    }

}


// ======================================================
// FILTER TYPE HANDLER
// ======================================================
function handleDateFilterType() {

    // ==========================================
    // HIDE ALL
    // ==========================================
    document
        .querySelectorAll(".date-sub-section")
        .forEach(section => {

            section.classList.remove(
                "active-date-section"
            );

        });


    const filterType =
        document.getElementById(
            "dateFilterType"
        )?.value;


    // ==========================================
    // RANGE
    // ==========================================
    if (filterType === "range") {

        document
            .getElementById(
                "dateRangeSection"
            )
            ?.classList.add(
                "active-date-section"
            );

    }


    // ==========================================
    // YEAR
    // ==========================================
    else if (filterType === "year") {

        document
            .getElementById(
                "yearSection"
            )
            ?.classList.add(
                "active-date-section"
            );

    }


    // ==========================================
    // QUICK
    // ==========================================
    else if (filterType === "quick") {

        document
            .getElementById(
                "quickSection"
            )
            ?.classList.add(
                "active-date-section"
            );

    }

}


// ======================================================
// LOAD DASHBOARD
// ======================================================
async function loadDashboard() {

    try {

        updateProcessingStatus(
            STATUS_MESSAGES.LOADING,
            "Fetching dashboard data…",
            "processing"
        );

        const response = await fetch(
            "/api/dcn-analytics/dashboard"
        );

        const data = await response.json();

        console.log(data);

        if (!data.success) {

            updateProcessingStatus(
                STATUS_MESSAGES.FAILED,
                data.message || "Failed to load dashboard",
                "failed"
            );

            return;

        }

        updateProcessingStatus(
            STATUS_MESSAGES.PROCESSING,
            "Rendering KPI summary and charts…",
            "processing"
        );

        renderKPI(
            data.kpi
        );

        renderMonthlyChart(
            data.chart_data
        );

        renderPivotTable(
            data.monthly_pivot
        );

        renderDailySummary(
            data.daily_summary
        );

        updateProcessingStatus(
            STATUS_MESSAGES.READY,
            "Dashboard loaded",
            "completed"
        );

    }
    catch (error) {

        console.error(error);

        updateProcessingStatus(
            STATUS_MESSAGES.FAILED,
            error.message,
            "failed"
        );

    }

}


// ======================================================
// KPI
// ======================================================
function renderKPI(kpi) {

    setText(
        "totalMissingKpi",
        kpi.total_missing
    );

    setText(
        "currentMonthKpi",
        kpi.current_month
    );

    document.getElementById(
        "latestDcnKpi"
    ).innerHTML = `

        <div class="kpi-latest-dcn">
            ${kpi.latest_dcn || "-"}
        </div>

    `;

    setText(
        "lastUpdatedKpi",
        kpi.last_updated
    );

    setText(
        "dataRefreshedToolbar",
        kpi.data_refreshed_at
    );

}


// ======================================================
// PIVOT TABLE WITH COLUMN TOTALS
// ======================================================
function renderPivotTable(rows) {

    const tbody = document.getElementById("pivotTableBody");
    const tfoot = document.getElementById("pivotTableFoot");
    if (!tbody) return;

    tbody.innerHTML = "";
    if (tfoot) tfoot.innerHTML = "";

    if (!rows || rows.length === 0) {
        tbody.innerHTML = `
            <tr>
                <td colspan="5">No pivot data available</td>
            </tr>
        `;
        return;
    }

    // Accumulators for column totals
    let total2023 = 0;
    let total2024 = 0;
    let total2025 = 0;
    let total2026 = 0;

    // Render monthly data rows
    rows.forEach(row => {
        const val2023 = parseInt(row["2023"] || 0, 10);
        const val2024 = parseInt(row["2024"] || 0, 10);
        const val2025 = parseInt(row["2025"] || 0, 10);
        const val2026 = parseInt(row["2026"] || 0, 10);

        total2023 += val2023;
        total2024 += val2024;
        total2025 += val2025;
        total2026 += val2026;

        const tr = document.createElement("tr");
        tr.innerHTML = `
            <td>${row.Month || "-"}</td>
            <td>${val2023}</td>
            <td>${val2024}</td>
            <td>${val2025}</td>
            <td>${val2026}</td>
        `;
        tbody.appendChild(tr);
    });

    // Append the calculated Totals row into <tfoot> so it behaves as a proper
    // sticky table footer (fixes the row detaching from the data in the WC
    // theme — <tfoot> gets first-class sticky/layout treatment from the
    // browser, unlike a plain last-<tr> in <tbody>).
    const totalTr = document.createElement("tr");
    totalTr.className = "pivot-total-row";
    totalTr.innerHTML = `
        <td>Total</td>
        <td>${total2023}</td>
        <td>${total2024}</td>
        <td>${total2025}</td>
        <td>${total2026}</td>
    `;
    (tfoot || tbody).appendChild(totalTr);
}


// ======================================================
// DAILY SUMMARY
// ======================================================
function renderDailySummary(rows) {

    const tbody =
        document.getElementById(
            "dailySummaryBody"
        );

    if (!tbody) return;

    tbody.innerHTML = "";

    if (!rows || rows.length === 0) {

        tbody.innerHTML = `

            <tr>
                <td colspan="4">
                    No daily summary data
                </td>
            </tr>

        `;

        return;
    }

    rows.forEach((row, index) => {

        const tr =
            document.createElement("tr");

        tr.innerHTML = `

            <td>${index + 1}</td>
            <td>${row.Date || "-"}</td>
            <td>${row["Sequence Skipped"] || 0}</td>
            <td>${row["Skipped DCN Numbers"] || "-"}</td>

        `;

        tbody.appendChild(tr);

    });

}


// ======================================================
// APPLY FILTERS (FIXED DOM SCANNER & EXPLICIT MAPPINGS)
// ======================================================
async function applyDashboardFilters() {
    try {
        updateProcessingStatus(STATUS_MESSAGES.PROCESSING, "Reading filter selections…", "processing");

        // 1. Fetch exact element choices based on your sidebar HTML structure
        const filterType = document.getElementById("dateFilterType")?.value || "none";
        const startDate = document.getElementById("startDate")?.value || "";
        const endDate = document.getElementById("endDate")?.value || "";

        // 2. Extract ALL checked checkboxes from your year-checkbox-grid
        const checkedYearBoxes = document.querySelectorAll('#yearSection .year-checkbox-grid input[type="checkbox"]:checked');
        const selectedYears = Array.from(checkedYearBoxes).map(box => parseInt(box.value, 10));

        // 3. Extract checked quick-select radio button
        const quickOptionEl = document.querySelector('input[name="quickDate"]:checked');
        const quickOption = quickOptionEl ? quickOptionEl.value : "";

        // Assemble precise payload profile matching the new multi-select structure
        const payload = {
            filter_type: filterType,
            start_date: startDate,
            end_date: endDate,
            years: selectedYears, // Transmits as an array, e.g., [2025, 2026]
            quick_option: quickOption
        };

        console.log("SENDING FILTER PAYLOAD:", payload);

        updateProcessingStatus(STATUS_MESSAGES.PROCESSING, `Applying ${filterType} filter…`, "processing");

        // 4. API Request
        const response = await fetch("/api/dcn-analytics/apply-filters", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });

        const data = await response.json();

        if (!data.success) {
            updateProcessingStatus(STATUS_MESSAGES.FAILED, data.message || "Filter execution failed", "failed");
            return;
        }

        updateProcessingStatus(STATUS_MESSAGES.PROCESSING, "Rendering filtered results…", "processing");

        // 5. Live UI Components Refresh
        renderKPI(data.kpi);
        renderMonthlyChart(data.chart_data);
        renderPivotTable(data.monthly_pivot);
        renderDailySummary(data.daily_summary);

        updateProcessingStatus(STATUS_MESSAGES.READY, "Filter applied", "completed");

    } catch (error) {
        console.error("Filter Interception Error:", error);
        updateProcessingStatus(STATUS_MESSAGES.FAILED, error.message, "failed");
    }
}


// ======================================================
// DOWNLOADS
// ======================================================
// Triggers the browser's native save-file download for `url` without
// opening/leaving a new tab or window — window.open(url, "_blank") on a
// Content-Disposition:attachment response still spawns a real (blank)
// tab/window in some browsers/embedded views before the download kicks
// in and it closes/blanks out. A throwaway <a download> click never
// navigates anywhere, so there's nothing left to see.
function triggerDownload(url) {
    const link = document.createElement("a");
    link.href = url;
    link.download = "";
    document.body.appendChild(link);
    link.click();
    link.remove();
}

function downloadMonthlyReport() {
    triggerDownload("/api/dcn-analytics/download/monthly");
}


function downloadDailyReport() {
    triggerDownload("/api/dcn-analytics/download/daily");
}


// ======================================================
// STATUS
// ======================================================
// Uses the shared updateProcessingStatus(message, detail, state) from
// common.js (fly-panel footer) — same convention as gantt.js/gz_reader.js.


// ======================================================
// HELPERS
// ======================================================
function setText(id, value) {

    const element =
        document.getElementById(id);

    if (element) {

        element.textContent =
            value ?? "-";

    }

}

// ======================================================
// HANDLE EXCEL FILE UPLOAD
// ======================================================
async function handleExcelUpload(event) {
    const fileInput = event.target;
    if (!fileInput.files || fileInput.files.length === 0) return;

    const file = fileInput.files[0];
    const formData = new FormData();
    formData.append("file", file);

    try {
        updateProcessingStatus(
            STATUS_MESSAGES.LOADING,
            `Uploading ${file.name}…`,
            "processing"
        );

        const response = await fetch("/api/dcn-analytics/upload", {
            method: "POST",
            body: formData
        });

        const data = await response.json();

        if (!data.success) {
            updateProcessingStatus(
                STATUS_MESSAGES.FAILED,
                data.message || "Upload failed",
                "failed"
            );
            fileInput.value = ""; // Reset file picker input cache
            return;
        }

        updateProcessingStatus(
            STATUS_MESSAGES.PROCESSING,
            "Reloading dashboard with new data…",
            "processing"
        );

        // Clear file input cache and completely reload view components
        fileInput.value = "";
        await loadDashboard();

    } catch (error) {
        console.error(error);
        updateProcessingStatus(
            STATUS_MESSAGES.FAILED,
            "Upload Error: " + error.message,
            "failed"
        );
        fileInput.value = "";
    }
}

// Active tracking variable for visual control selections
let selectedChartType = "bar";

// Bind active chart button group toggles
document.querySelectorAll("#chartTypeIconGroup .chart-icon-btn").forEach(btn => {
    btn.addEventListener("click", function() {
        document.querySelectorAll("#chartTypeIconGroup .chart-icon-btn").forEach(b => b.classList.remove("active-chart-view"));
        this.classList.add("active-chart-view");
        selectedChartType = this.getAttribute("data-type");
        loadDashboard(); // Instant redraw
    });
});

// OVERRIDE CORE MODULE WORKSPACE CLEANING MECHANIC
window.clearWorkspace = function() {
    console.log("Utilizing standard main framework workspace reset...");
    
    // Reset filters
    if(document.getElementById("dateFilterType")) document.getElementById("dateFilterType").value = "none";
    if(document.getElementById("startDate")) document.getElementById("startDate").value = "";
    if(document.getElementById("endDate")) document.getElementById("endDate").value = "";
    
    document.querySelectorAll('#yearSection .year-checkbox-grid input[type="checkbox"]').forEach(cb => cb.checked = true);
    document.querySelectorAll('input[name="quickDate"]').forEach(rb => rb.checked = false);
    
    if(typeof handleDateFilterType === "function") handleDateFilterType();
    
    // Clear status fill bars
    const progressWrapper = document.getElementById("progressWrapper");
    if (progressWrapper) progressWrapper.classList.add("hidden");
    
    loadDashboard(); // Force baseline metric restore
};

// ======================================================
// MONTHLY CHART (bar/line/pie — chartData is data.chart_data from the
// dashboard/apply-filters API, the exact same source build_monthly_pivot
// uses, so this always matches the pivot table numerically)
// ======================================================
function renderMonthlyChart(chartData) {
    const canvas = document.getElementById("monthlyTrendChart");
    if (!canvas) return;

    const ctx = canvas.getContext("2d");
    if (monthlyChartInstance) { monthlyChartInstance.destroy(); }
    if (!chartData || !chartData.labels || !chartData.datasets) { return; }

    const colors = ["#4e79a7", "#f28e2b", "#e15759", "#bab0ac"];
    let datasets = [];
    let processedLabels = chartData.labels;

    if (selectedChartType === "pie") {
        // FIXED: Sum rows to present a pure yearly count dataset responsive to filter slices
        processedLabels = chartData.datasets.map(d => d.label);
        const yearlySums = chartData.datasets.map(d => d.data.reduce((a, b) => a + b, 0));
        
        datasets = [{
            data: yearlySums,
            backgroundColor: colors.slice(0, yearlySums.length)
        }];
    } else {
        datasets = chartData.datasets.map((dataset, index) => ({
            label: dataset.label,
            data: dataset.data,
            borderColor: colors[index],
            backgroundColor: selectedChartType === "line" ? "transparent" : colors[index],
            borderWidth: selectedChartType === "line" ? 2.5 : 1,
            pointRadius: selectedChartType === "line" ? 4 : 0,
            tension: 0.1
        }));
    }

    monthlyChartInstance = new Chart(ctx, {
        type: selectedChartType,
        data: { labels: processedLabels, datasets: datasets },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: true, position: "top" }
            },
            scales: selectedChartType === "pie" ? {} : {
                x: { grid: { display: false } },
                y: { beginAtZero: true, grid: { display: false }, ticks: { precision: 0 } }
            }
        }
    });
    window.dispatchEvent(new Event("resize"));
}

// Local cache placeholder for runtime topic indices
let cachedHelpTopics = [];

async function loadModuleHelpData() {
    const indexPane = document.getElementById("helpModalIndexPane");
    const contentPane = document.getElementById("helpModalContentPane");
    if (!indexPane || !contentPane) return;

    indexPane.innerHTML = "<div class='help-load-state'>Loading topics...</div>";
    contentPane.innerHTML = "";

    try {
        const response = await fetch("/api/help/dcn-analytics");
        if (!response.ok) throw new Error(`Help request failed (${response.status})`);
        const data = await response.json();
        const moduleTitle = document.getElementById("helpModuleTitle");
        if (moduleTitle) moduleTitle.textContent = data.module_title || "DCN Analytics Help";
        cachedHelpTopics = Array.isArray(data.topics) ? data.topics : [];
        indexPane.innerHTML = "";

        if (cachedHelpTopics.length === 0) {
            indexPane.innerHTML = "<div class='help-load-state'>No help topics are available.</div>";
            return;
        }

        cachedHelpTopics.forEach((topic) => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "help-index-item";
            btn.textContent = topic.title;
            btn.setAttribute("data-topic-id", topic.id);
            btn.addEventListener("click", () => switchHelpTopic(topic.id));
            indexPane.appendChild(btn);
        });

        switchHelpTopic(cachedHelpTopics[0].id);
    } catch (err) {
        console.error("Help System Fault:", err);
        cachedHelpTopics = [];
        indexPane.innerHTML = "<div class='help-load-state help-load-error' role='alert'>Help topics could not be loaded. Please try again.</div>";
    }
}

function switchHelpTopic(topicId) {
    // Sync graphical active toggles
    document.querySelectorAll("#helpModalIndexPane .help-index-item").forEach(btn => {
        if (btn.getAttribute("data-topic-id") === topicId) {
            btn.classList.add("active-help-topic");
        } else {
            btn.classList.remove("active-help-topic");
        }
    });

    const contentPane = document.getElementById("helpModalContentPane");
    const targetTopic = cachedHelpTopics.find(t => t.id === topicId);

    if (contentPane && targetTopic) {
        contentPane.innerHTML = targetTopic.content;
    }
}

// ======================================================
// STRICT ENTER-KEY GLOBAL SEARCH PATTERN (NO HANGING)
// ======================================================
(function() {
    // Target both standard inputs and top navbar framework overrides
    const searchInput = document.querySelector(".toolbar-search-input") || document.querySelector(".top-search-input");
    
    if (searchInput) {
        // 1. Clone the node to strip away any implicit typing listeners from common.js
        const secureInput = searchInput.cloneNode(true);
        searchInput.parentNode.replaceChild(secureInput, searchInput);

        // 2. Bind exclusively to the 'Enter' key press event
        secureInput.addEventListener("keydown", function(event) {
            if (event.key === "Enter") {
                event.preventDefault(); // Block accidental layout form refreshes
                
                const searchKeyword = this.value.toLowerCase().trim();
                console.log(`Strict Enter-Key search executed for token: "${searchKeyword}"`);
                
                filterTablesByGlobalSearch(searchKeyword);
            }
        });
    }
})();

function filterTablesByGlobalSearch(keyword) {
    const dailyRows = document.querySelectorAll("#dailySummaryBody tr");

    dailyRows.forEach(row => {
        if (row.cells.length <= 1 && row.textContent.includes("No daily summary")) return;

        const rowText = row.textContent.toLowerCase();

        if (keyword === "" || rowText.includes(keyword)) {
            row.style.display = "";
        } else {
            row.style.display = "none";
        }
    });
}

// ======================================================
// SAVED-SEARCH AUTOMATION (server-side scheduler: "yesterday" job runs
// every weekday, "full_range" runs monthly, "today" is on-demand only.
// Each job's exact Windchill saved-search name is editable below — it's
// stored in preferences, not hardcoded, since Windchill saved searches get
// renamed/rotated (e.g. the full-range search's year suffix) independently
// of this app.)
// ======================================================
let dcnPrefs = null;

// Fallback labels only, shown until preferences load.
const DCN_JOB_LABELS = {
    yesterday:   "DCN_Yesterday",
    full_range:  "DCN_25Aug2023-30Sep2027",
};

async function loadDcnPreferences() {
    try {
        const r = await fetch("/api/dcn-analytics/automation/preferences");
        const j = await r.json();
        if (j.success) dcnPrefs = j.preferences;
    } catch (e) { console.error("[DCN Automation] preferences load failed", e); }
    renderDcnPreferencesUI();
    renderDcnFilteringUI();
}

// ── Filtering tab — user-defined output filters on the daily summary ────────
const DCN_FILTER_OPS = [
    { value: "contains",     label: "contains" },
    { value: "not_contains", label: "does not contain" },
    { value: "equals",       label: "equals" },
    { value: "not_equals",   label: "does not equal" },
];

function renderDcnFilteringUI() {
    const el = document.getElementById("dcnFilteringSectionBody");
    if (!el || !dcnPrefs) return;
    const filters = dcnPrefs.custom_filters || [];
    const opOptions = DCN_FILTER_OPS.map(o => `<option value="${o.value}">${o.label}</option>`).join("");

    const rows = filters.map((f, i) => `
        <div class="dcn-pref-row" data-index="${i}" style="display:flex;gap:6px;align-items:center;margin-bottom:6px;">
            <input type="text" class="dcn-filter-field" placeholder="field, e.g. Year" value="${f.field || ""}" style="width:110px;font-size:11px;">
            <select class="dcn-filter-op" style="font-size:11px;">${opOptions.replace(
                `<option value="${f.op}">`, `<option value="${f.op}" selected>`)}</select>
            <input type="text" class="dcn-filter-value" placeholder="value" value="${f.value || ""}" style="width:100px;font-size:11px;">
            <button type="button" class="panel-btn" style="padding:2px 8px;" onclick="dcnRemoveFilterRow(this)">✕</button>
        </div>`).join("");

    el.innerHTML = `
        <div id="dcnFilterRows">${rows}</div>
        <button type="button" class="panel-btn" style="margin-top:4px;" onclick="dcnAddFilterRow()">+ Add filter</button>
        <div><button class="settings-save-btn" style="margin-top:14px;" onclick="saveDcnFilters()">💾 Save Filters</button></div>`;
}

function dcnAddFilterRow() {
    if (!dcnPrefs) dcnPrefs = {};
    if (!dcnPrefs.custom_filters) dcnPrefs.custom_filters = [];
    dcnPrefs.custom_filters.push({ tracker: "dcn", field: "", op: "contains", value: "" });
    renderDcnFilteringUI();
}

function dcnRemoveFilterRow(btn) {
    const index = Number(btn.closest(".dcn-pref-row").dataset.index);
    dcnPrefs.custom_filters.splice(index, 1);
    renderDcnFilteringUI();
}

async function saveDcnFilters() {
    const custom_filters = [];
    document.querySelectorAll("#dcnFilterRows .dcn-pref-row").forEach(row => {
        const field = row.querySelector(".dcn-filter-field").value.trim();
        if (!field) return;
        custom_filters.push({
            tracker: "dcn",
            field,
            op: row.querySelector(".dcn-filter-op").value,
            value: row.querySelector(".dcn-filter-value").value,
        });
    });
    try {
        const r = await fetch("/api/dcn-analytics/automation/preferences", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ custom_filters })
        });
        const j = await r.json();
        if (j.success) {
            dcnPrefs = j.preferences;
            renderDcnFilteringUI();
        }
    } catch (e) { console.error("[DCN Filters] save failed", e); }
}

// 12-hour label for a 0-23 IST hour value, e.g. 16 -> "4:00 PM"
function formatHourLabel(hour) {
    const period = hour < 12 ? "AM" : "PM";
    let hour12 = hour % 12;
    if (hour12 === 0) hour12 = 12;
    return `${hour12}:00 ${period}`;
}

function renderDcnPreferencesUI() {
    if (!dcnPrefs) return;

    const masterEl = document.getElementById("dcnPrefMasterEnabled");
    if (masterEl) masterEl.checked = !!dcnPrefs.automation.master_enabled;

    const rowsEl = document.getElementById("dcnPrefJobRows");
    if (!rowsEl) return;

    const hourOptions = (selected) => Array.from({ length: 24 }, (_, h) =>
        `<option value="${h}" ${h === selected ? "selected" : ""}>${formatHourLabel(h)}</option>`
    ).join("");

    const dayOptions = (selected) => Array.from({ length: 28 }, (_, i) => i + 1).map(d =>
        `<option value="${d}" ${d === selected ? "selected" : ""}>${d}</option>`
    ).join("");

    rowsEl.innerHTML = Object.keys(DCN_JOB_LABELS).map(key => {
        const j = (dcnPrefs.automation.jobs && dcnPrefs.automation.jobs[key]) || {};
        const lastRun = j.last_run_date || j.last_run_month || "never";
        const hour = j.trigger_hour ?? 16;
        const isFullRange = key === "full_range";

        const scheduleControls = isFullRange
            ? (() => {
                const day = j.trigger_day ?? 1;
                const windowEnd = Math.min(day + 6, 28);
                return `
                <span>Monthly, day</span>
                <select class="dcn-pref-day" style="font-size:11px;">${dayOptions(day)}</select>
                <span>–${windowEnd} at</span>
                <select class="dcn-pref-hour" style="font-size:11px;">${hourOptions(hour)}</select>
                <span>IST</span>`;
            })()
            : `
                <span>Every weekday at</span>
                <select class="dcn-pref-hour" style="font-size:11px;">${hourOptions(hour)}</select>
                <span>IST</span>`;

        const savedSearchName = j.saved_search_name || DCN_JOB_LABELS[key] || "";

        return `
        <div class="dcn-pref-row" data-job="${key}" style="border:1px solid #e5e7eb;border-radius:8px;padding:8px 10px;margin-bottom:8px;">
            <label style="font-size:12px;font-weight:600;display:flex;align-items:center;gap:6px;">
                <input type="checkbox" class="dcn-pref-enabled" ${j.enabled !== false ? "checked" : ""}>
                <input type="text" class="dcn-pref-search-name" value="${savedSearchName.replace(/"/g, "&quot;")}" placeholder="Windchill saved search name" style="font-size:12px;font-weight:600;flex:1;min-width:140px;">
            </label>
            <div class="dcn-schedule-controls" style="display:flex;align-items:center;flex-wrap:wrap;gap:6px;font-size:11px;color:#616161;margin-top:6px;">
                ${scheduleControls}
            </div>
            <div style="font-size:10px;color:#a19f9d;margin-top:4px;">Last run: ${lastRun}</div>
            <button type="button" class="panel-btn dcn-pref-run" style="margin-top:6px;padding:2px 8px;font-size:11px;">Run Now</button>
        </div>`;
    }).join("");

    const todaySearchEl = document.getElementById("dcnTodaySavedSearchName");
    if (todaySearchEl) {
        const todayJob = (dcnPrefs.automation.jobs && dcnPrefs.automation.jobs.today) || {};
        todaySearchEl.value = todayJob.saved_search_name || "DCN_Today";
    }

    rowsEl.querySelectorAll(".dcn-pref-run").forEach(btn => {
        btn.addEventListener("click", (e) => {
            const key = e.target.closest(".dcn-pref-row").dataset.job;
            runDcnJob(key);
        });
    });
    rowsEl.querySelectorAll(".dcn-pref-enabled, .dcn-pref-hour, .dcn-pref-day").forEach(el => {
        el.addEventListener("change", () => saveDcnPreferences());
    });
    rowsEl.querySelectorAll(".dcn-pref-search-name").forEach(el => {
        el.addEventListener("change", () => saveDcnPreferences());
    });
}

function dcnCollectPreferencesFromUI() {
    const jobs = {};
    document.querySelectorAll("#dcnPrefJobRows .dcn-pref-row").forEach(row => {
        const key = row.dataset.job;
        const existing = (dcnPrefs && dcnPrefs.automation.jobs[key]) || {};
        const hourEl = row.querySelector(".dcn-pref-hour");
        const dayEl = row.querySelector(".dcn-pref-day");
        const nameEl = row.querySelector(".dcn-pref-search-name");
        jobs[key] = {
            ...existing,
            enabled: row.querySelector(".dcn-pref-enabled").checked,
            trigger_hour: hourEl ? parseInt(hourEl.value, 10) : existing.trigger_hour,
        };
        if (dayEl) jobs[key].trigger_day = parseInt(dayEl.value, 10);
        if (nameEl && nameEl.value.trim()) jobs[key].saved_search_name = nameEl.value.trim();
    });

    const todaySearchEl = document.getElementById("dcnTodaySavedSearchName");
    if (todaySearchEl && todaySearchEl.value.trim()) {
        jobs.today = { ...((dcnPrefs && dcnPrefs.automation.jobs.today) || {}), saved_search_name: todaySearchEl.value.trim() };
    }

    return {
        automation: {
            master_enabled: document.getElementById("dcnPrefMasterEnabled")?.checked ?? true,
            jobs
        }
    };
}

async function saveDcnPreferences() {
    try {
        const payload = dcnCollectPreferencesFromUI();
        const r = await fetch("/api/dcn-analytics/automation/preferences", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });
        const j = await r.json();
        if (j.success) {
            dcnPrefs = j.preferences;
            renderDcnPreferencesUI();
        }
        const statusEl = document.getElementById("dcnPrefStatus");
        if (statusEl) { statusEl.textContent = j.success ? "Saved" : (j.message || "Save failed"); setTimeout(() => statusEl.textContent = "", 3000); }
    } catch (e) { console.error("[DCN Automation] preferences save failed", e); }
}

async function runDcnJob(jobKey) {
    const isToday = jobKey === "today";
    const isCatchup = jobKey === "catchup";
    const statusEl = document.getElementById(isToday ? "dcnTodayStatus" : "dcnPrefStatus");
    const btn = isToday
        ? [document.getElementById("dcnRunTodayBtn"), document.getElementById("runDcnTodayToolbarBtn")]
        : isCatchup ? [document.getElementById("runDcnCatchupToolbarBtn")] : [];

    try {
        if (statusEl) statusEl.textContent = isCatchup
            ? "Running catch-up… If dcn_analytics_history.xlsx is open, close it; the automation will resume automatically."
            : "Running… (this can take a few minutes)";
        btn.forEach(b => { if (b) b.disabled = true; });
        updateProcessingStatus(
            STATUS_MESSAGES.PROCESSING,
            isCatchup
                ? "Running catch-up… Close dcn_analytics_history.xlsx if it is open; waiting will continue automatically."
                : `Running ${jobKey} automation…`,
            "processing"
        );

        const r = await fetch(`/api/dcn-analytics/automation/run/${jobKey}`, { method: "POST" });
        const j = await r.json();

        if (statusEl) statusEl.textContent = j.message || (j.success ? "Done" : "Failed");

        if (j.success) {
            updateProcessingStatus(STATUS_MESSAGES.PROCESSING, "Reloading dashboard…", "processing");
            await loadDashboard();
            updateProcessingStatus(STATUS_MESSAGES.READY, j.message || "Automation completed", "completed");
        } else {
            updateProcessingStatus(STATUS_MESSAGES.FAILED, j.message || "Automation failed", "failed");
        }
        await loadDcnPreferences();
    } catch (error) {
        console.error("[DCN Automation] run failed", error);
        if (statusEl) statusEl.textContent = "Error: " + error.message;
        updateProcessingStatus(STATUS_MESSAGES.FAILED, error.message, "failed");
    } finally {
        btn.forEach(b => { if (b) b.disabled = false; });
    }
}

async function launchDcnEdge() {
    const btn = document.getElementById("dcnLaunchEdgeBtn");
    try {
        if (btn) { btn.disabled = true; btn.textContent = "Launching…"; }
        const r = await fetch("/api/dcn-analytics/launch-edge", { method: "POST" });
        const j = await r.json();
        alert(j.message || (j.success ? "Edge launched." : "Launch failed."));
    } catch (error) {
        alert("Error: " + error.message);
    } finally {
        if (btn) { btn.disabled = false; btn.textContent = "🌐 Launch Edge Debug"; }
    }
}

document.addEventListener("DOMContentLoaded", () => {
    loadDcnPreferences();
});
