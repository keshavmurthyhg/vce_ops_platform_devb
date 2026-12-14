/* =========================================
   GLOBAL STATE
========================================= */

let allSearchResults = [];
let currentResults = [];
let activeSourceFilter = "";
let activeKpiFilter = null;
let currentPage = 1;
let rowsPerPage = 10;

// UGM modal state
let ugmAllUsers = [];
let ugmGroupMembers = [];


/* =========================================
   SHOW SEARCH SECTION
========================================= */
function showSearchSection(section, el) {

    document.querySelectorAll(".dock-section")
        .forEach(e => e.classList.remove("active-section"));

    document.querySelectorAll(".dock-item")
        .forEach(e => e.classList.remove("active-dock"));

    const target = document.getElementById(section + "-section");
    if (target) target.classList.add("active-section");

    if (el) el.classList.add("active-dock");
}

/* =========================================
   LOAD FILTER OPTIONS
========================================= */

async function loadFilterOptions() {

    try {

        const response =
            await fetch("/search/filter-options");

        const data =
            await response.json();

        if (!response.ok || data.error) throw new Error(data.error || response.statusText);


        populateDropdown(
            "statusFilter",
            data.status,
            "Status"
        );

        populateDropdown(
            "priorityFilter",
            data.priority,
            "Priority"
        );

        populateDropdown(
            "groupFilter",
            data.groups,
            "Group"
        );

        populateDropdown(
            "reportGroupFilter",
            data.groups,
            "Select Group"
        );

        populateDropdown("attachmentGroup", data.groups, "All Groups");
        const attachmentStatus = document.getElementById("attachmentStatus");
        if (attachmentStatus) {
            const statuses = Array.from(new Set(["Resolved", ...(data.status || [])]));
            attachmentStatus.innerHTML = statuses.map(value => `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`).join("");
            attachmentStatus.value = statuses.includes("Resolved") ? "Resolved" : (statuses[0] || "");
        }

        updateInitialSearchSummary(data);
        setSearchTableLoading(false);

    }

    catch(error) {

        console.error(error);

        setSearchTableLoading(true, "Search data could not be loaded", true);

    }
}

let attachmentPollTimer = null;
let attachmentLastState = "idle";

function attachmentIsoDate(value) {
    const pad = number => String(number).padStart(2, "0");
    return `${value.getFullYear()}-${pad(value.getMonth() + 1)}-${pad(value.getDate())}`;
}

function applyAttachmentPreset() {
    const preset = document.getElementById("attachmentPreset")?.value || "all";
    const customRange = document.getElementById("attachmentCustomRange");
    const start = document.getElementById("attachmentStartDate");
    const end = document.getElementById("attachmentEndDate");
    if (customRange) customRange.hidden = preset !== "custom";
    if (!start || !end || preset === "custom") return;
    if (preset === "all") { start.value = ""; end.value = ""; return; }
    const today = new Date();
    const from = new Date(today);
    from.setDate(today.getDate() - Number(preset));
    start.value = attachmentIsoDate(from);
    end.value = attachmentIsoDate(today);
}

function renderAttachmentStatus(job) {
    const button = document.getElementById("startAttachmentDownloadBtn");
    const state = job.state || "idle";
    const active = ["queued", "running"].includes(state);
    if (button) button.disabled = active;
    attachmentLastState = state;
    if (state === "idle") return;

    const dot = document.getElementById("statusDot");
    const status = document.getElementById("statusMessage");
    const wrapper = document.getElementById("progressWrapper");
    const fill = document.getElementById("progressFill");
    const progressText = document.getElementById("progressText");
    if (!status || !wrapper || !fill || !progressText) return;

    const total = Number(job.total || 0);
    const processed = Number(job.processed || 0);
    const percent = state === "completed" || state === "failed"
        ? 100 : (total ? Math.max(2, Math.round(processed * 100 / total)) : 2);
    const totals = total
        ? `${processed} of ${total} • Downloaded ${job.downloaded || 0} • Skipped ${job.skipped || 0} • Failed ${job.failed || 0}`
        : (job.message || "Preparing incident list…");
    const logName = job.log_file ? String(job.log_file).split(/[\\/]/).pop() : "";

    wrapper.classList.remove("hidden");
    fill.classList.remove("ops-bar-processing", "ops-bar-completed", "ops-bar-failed");
    fill.style.width = `${percent}%`;
    if (state === "completed") {
        status.textContent = `Completed — ${job.message || totals}`;
        progressText.textContent = logName;
        fill.classList.add("ops-bar-completed");
        if (dot) dot.style.background = "#22c55e";
    } else if (state === "failed") {
        status.textContent = `Attachment download failed — ${job.message || "Unknown error"}`;
        progressText.textContent = logName;
        fill.classList.add("ops-bar-failed");
        if (dot) dot.style.background = "#ef4444";
    } else {
        status.textContent = job.current ? `Downloading ${job.current}` : (job.message || "Preparing attachments");
        progressText.textContent = totals;
        fill.classList.add("ops-bar-processing");
        if (dot) dot.style.background = "#f97316";
    }
    if (!active && attachmentPollTimer) { clearInterval(attachmentPollTimer); attachmentPollTimer = null; }
}

async function pollAttachmentStatus() {
    try {
        const response = await fetch("/search/attachments/status");
        const job = await response.json();
        renderAttachmentStatus(job);
        return job;
    } catch (_) { /* Preserve progress and retry on the next poll. */ }
    return null;
}

async function restoreAttachmentJobStatus() {
    const job = await pollAttachmentStatus();
    if (["queued", "running"].includes(job?.state || attachmentLastState) && !attachmentPollTimer) {
        attachmentPollTimer = setInterval(pollAttachmentStatus, 2000);
    }
}

async function startAttachmentDownload() {
    const body = {
        group: document.getElementById("attachmentGroup")?.value || "",
        status: document.getElementById("attachmentStatus")?.value || "Resolved",
        date_field: document.getElementById("attachmentDateField")?.value || "resolved",
        start_date: document.getElementById("attachmentStartDate")?.value || "",
        end_date: document.getElementById("attachmentEndDate")?.value || ""
    };
    renderAttachmentStatus({state: "queued", message: "Starting attachment download…"});
    try {
        const response = await fetch("/search/attachments/start", {
            method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.message || `HTTP ${response.status}`);
        renderAttachmentStatus(data.job);
        if (!attachmentPollTimer) attachmentPollTimer = setInterval(pollAttachmentStatus, 2000);
    } catch (error) {
        renderAttachmentStatus({state: "failed", message: error.message});
    }
}

function setSearchTableLoading(loading, message = "Loading Search data", isError = false) {
    const panel = document.getElementById("searchTableLoading");
    if (!panel) return;
    const container = panel.closest(".search-results-container");
    const table = document.getElementById("searchResultsTable");
    if (container) container.classList.toggle("is-loading", loading);
    if (table) table.setAttribute("aria-busy", String(loading));
    panel.hidden = !loading;
    panel.classList.toggle("is-error", isError);
    const heading = document.getElementById("searchLoadingHeading");
    if (heading) heading.textContent = message;
}

function updateInitialSearchSummary(data) {
    const kpi = data.kpi || {};
    for (const bucket of ["total", "open", "closed", "cancelled"]) {
        const total = document.getElementById(`kpi${bucket[0].toUpperCase()}${bucket.slice(1)}`);
        if (total) total.textContent = kpi[bucket] ?? 0;
        document.querySelectorAll(`.kpi-source-row[data-kpi-bucket="${bucket}"]`).forEach(button => {
            const source = (button.dataset.kpiSource || "").toLowerCase();
            const value = button.querySelector("strong");
            if (value) value.textContent = kpi.sources?.[source]?.[bucket] ?? 0;
        });
    }
    const refreshed = document.getElementById("searchLastRefresh");
    if (refreshed) refreshed.textContent = data.last_refresh || "Unavailable";
    const status = document.getElementById("searchRefreshStatus");
    if (status) status.setAttribute("aria-label", `Data last refreshed ${data.last_refresh || "unavailable"} IST`);
}

async function refreshSearchData() {
    const button = document.getElementById("searchRefreshButton");
    const label = document.getElementById("searchLastRefresh");
    const previousLabel = label?.textContent || "";
    if (button?.disabled) return;
    if (button) {
        button.disabled = true;
        button.classList.add("is-refreshing");
    }
    if (label) label.textContent = "Downloading latest SNOW data...";
    updateProcessingStatus(
        "Collecting latest SNOW incidents",
        "Opening ServiceNow and preparing the incident report...",
        "processing"
    );

    try {
        const response = await fetch("/search/refresh", {method: "POST"});
        const data = await response.json();
        if (!response.ok || data.error) throw new Error(data.error || response.statusText);
        populateDropdown("statusFilter", data.status || [], "Status");
        populateDropdown("priorityFilter", data.priority || [], "Priority");
        populateDropdown("groupFilter", data.groups || [], "Group");
        updateInitialSearchSummary(data);
        const merge = data.download?.merge || {};
        updateProcessingStatus(
            "SNOW incident refresh completed",
            `${merge.updated_rows ?? 0} updated, ${merge.new_rows ?? 0} new, ${merge.retained_rows ?? 0} retained`,
            "completed"
        );
    } catch (error) {
        console.error(error);
        if (label) label.textContent = previousLabel || "Refresh failed";
        const status = document.getElementById("searchRefreshStatus");
        if (status) status.setAttribute("aria-label", `Search refresh failed: ${error.message}`);
        updateProcessingStatus("SNOW incident refresh failed", error.message, "failed");
    } finally {
        if (button) {
            button.disabled = false;
            button.classList.remove("is-refreshing");
        }
    }
}


/* =========================================
   POPULATE DROPDOWN
========================================= */

function populateDropdown(id, values, label) {

    const dropdown =
        document.getElementById(id);

    // Several Search controls are role-specific (for example, attachment
    // collection is admin-only). A missing optional dropdown must not abort
    // the shared filter/KPI initialization used by normal users.
    if (!dropdown) return;

    dropdown.innerHTML =
        `<option value="">${label}</option>`;

    values.forEach(value => {

        dropdown.innerHTML += `
            <option value="${value}">
                ${value}
            </option>
        `;
    });
}

/* =========================================
   GET SEARCH-IN FIELDS
========================================= */

function getSearchInFields() {

    return Array.from(
        document.querySelectorAll(".search-in-item:checked")
    ).map(el => el.value);
}

/* =========================================
   SEARCH
========================================= */

async function performSearch() {

    try {

        setSearchTableLoading(true, "Loading Search results");

        const query =
            document.getElementById("searchInput").value.trim();

        updateProcessingStatus(STATUS_MESSAGES.LOADING, query || "all records", "processing");

        const selectedSources = Array.from(
            document.querySelectorAll(".source-item:checked")
        ).map(el => el.value);

        const searchInFields = getSearchInFields();

        const selectedStatus =
            document.getElementById("statusFilter").value;

        const selectedPriority =
            document.getElementById("priorityFilter").value;

        const selectedGroup =
            document.getElementById("groupFilter").value;

        const dateField =
            document.getElementById("dateField").value;

        // ── Resolve start/end dates from whichever filter mode is active ──
        let startDate = "";
        let endDate   = "";

        const filterType = document.getElementById("dateFilterType").value;

        if (filterType === "range") {
            // Direct date inputs
            startDate = document.getElementById("startDate").value;
            endDate   = document.getElementById("endDate").value;

        } else if (filterType === "year") {
            const yr = document.getElementById("yearFilter").value;
            if (yr) {
                startDate = `${yr}-01-01`;
                endDate   = `${yr}-12-31`;
            }

        } else if (filterType === "quick") {
            const days = parseInt(document.getElementById("quickDate").value);
            if (days) {
                const now   = new Date();
                const from  = new Date();
                from.setDate(now.getDate() - days);
                const pad   = n => String(n).padStart(2, "0");
                startDate = `${from.getFullYear()}-${pad(from.getMonth()+1)}-${pad(from.getDate())}`;
                endDate   = `${now.getFullYear()}-${pad(now.getMonth()+1)}-${pad(now.getDate())}`;
            }
        }

        const response = await fetch("/search/issues", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                query,
                sources: selectedSources,
                search_in: searchInFields,
                status: selectedStatus,
                priority: selectedPriority,
                group: selectedGroup,
                date_field: dateField,
                start_date: startDate,
                end_date: endDate
            })
        });

        const data = await response.json();

        if (!response.ok || data.error) throw new Error(data.error || response.statusText);

        allSearchResults = data.results || [];
        activeSourceFilter = "";
        activeKpiFilter = null;
        currentResults = [...allSearchResults];
        currentPage = 1;
        // Apply preference sort only if user has explicitly changed it
        if (_sortKey && _prefSortApplied) {
            applySort();
        }
        renderCurrentPage();
        updateSummary();
        updateKpiFilterState();

        updateProcessingStatus(
            STATUS_MESSAGES.COMPLETED,
            `${currentResults.length} result${currentResults.length !== 1 ? "s" : ""} found`,
            "completed"
        );

        setSearchTableLoading(false);

    } catch(error) {

        console.error(error);
        updateProcessingStatus(STATUS_MESSAGES.FAILED, error.message, "failed");
        setSearchTableLoading(true, "Search results could not be loaded", true);
    }
}

async function performKpiSearch(bucket, source) {
    try {
        setSearchTableLoading(true, "Loading Search results");
        const label = source ? `${source} ${bucket}` : bucket;
        updateProcessingStatus(STATUS_MESSAGES.LOADING, `${label} KPI records`, "processing");
        const response = await fetch("/search/issues", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                query: "",
                sources: source ? [source] : [],
                search_in: ["short_description"],
                kpi_scope: true,
                kpi_bucket: bucket
            })
        });
        const data = await response.json();
        if (!response.ok || data.error) throw new Error(data.error || response.statusText);

        allSearchResults = data.results || [];
        currentResults = [...allSearchResults];
        activeSourceFilter = "";
        activeKpiFilter = { bucket, source };
        currentPage = 1;
        if (_sortKey && _prefSortApplied) applySort();
        renderCurrentPage();
        updateSummary();
        updateKpiFilterState();
        updateProcessingStatus(STATUS_MESSAGES.COMPLETED,
            `${currentResults.length} ${label} record${currentResults.length === 1 ? "" : "s"} found`, "completed");
        setSearchTableLoading(false);
    } catch (error) {
        console.error(error);
        updateProcessingStatus(STATUS_MESSAGES.FAILED, error.message, "failed");
        setSearchTableLoading(true, "Search results could not be loaded", true);
    }
}

function updateKpiFilterState() {
    document.querySelectorAll(".kpi-filter-button").forEach(button => {
        const isActive = activeKpiFilter
            && button.dataset.kpiBucket === activeKpiFilter.bucket
            && button.dataset.kpiSource === activeKpiFilter.source;
        button.classList.toggle("is-active", Boolean(isActive));
        button.setAttribute("aria-pressed", String(Boolean(isActive)));
    });
}

document.querySelectorAll(".kpi-filter-button").forEach(button => {
    button.addEventListener("click", () =>
        performKpiSearch(button.dataset.kpiBucket, button.dataset.kpiSource));
});


/* =========================================
   EVENTS
========================================= */

document
    .getElementById("searchBtn")
    .addEventListener("click", performSearch);


document
    .getElementById("searchInput")
    .addEventListener("keypress", function(e) {

        if (e.key === "Enter") {
            performSearch();
        }
    });


/* =========================================
   CLEAR
========================================= */

function clearSearchWorkspace() {

    document.getElementById("searchInput").value = "";

    document.getElementById("searchResultsBody").innerHTML = `
        <tr>
            <td colspan="15" class="empty-search-message">Workspace cleared</td>
        </tr>
    `;

    allSearchResults = [];
    currentResults = [];
    activeSourceFilter = "";
    activeKpiFilter = null;
    currentPage = 1;
    updateSummary();
    updateKpiFilterState();
    updatePageInfo();

    // Reset source checkboxes to default (ALL sources checked)
    const sourceAll = document.getElementById("source_all");
    if (sourceAll) sourceAll.checked = true;
    document.querySelectorAll(".source-item").forEach(cb => cb.checked = true);

    // Reset "Search In" checkboxes to default (Short Description only)
    const searchInDefaults = { searchInShortDesc: true, searchInDescription: false, searchInResolution: false };
    Object.entries(searchInDefaults).forEach(([id, checked]) => {
        const el = document.getElementById(id);
        if (el) el.checked = checked;
    });

    // Reset status/priority/group filters
    ["statusFilter", "priorityFilter", "groupFilter"].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.selectedIndex = 0;
    });

    // Reset date filter
    const dateField = document.getElementById("dateField");
    if (dateField) dateField.selectedIndex = 0;
    const dateFilterType = document.getElementById("dateFilterType");
    if (dateFilterType) dateFilterType.value = "none";
    const startDate = document.getElementById("startDate");
    if (startDate) startDate.value = "";
    const endDate = document.getElementById("endDate");
    if (endDate) endDate.value = "";
    if (typeof handleDateFilterType === "function") handleDateFilterType();

    // Reset the predefined report to its documented defaults.
    document.querySelectorAll(".report-created-source").forEach(cb => {
        cb.checked = ["PTC", "AZURE", "AOM"].includes(cb.value);
    });
    document.querySelectorAll(".report-assigned-source").forEach(cb => {
        cb.checked = cb.value === "SNOW";
    });
    ["reportStartDate", "reportEndDate"].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.value = "";
    });
    const reportError = document.getElementById("predefinedReportError");
    if (reportError) reportError.textContent = "";
    const reportGroup = document.getElementById("reportGroupFilter");
    if (reportGroup) reportGroup.selectedIndex = 0;

    updateProcessingStatus(STATUS_MESSAGES.COMPLETED, STATUS_MESSAGES.WORKSPACE_CLEARED, "completed");
}

// Global rail "Clear workspace" broom button (common/templates/main.html) calls
// clearWorkspace() — override the generic common.js version so it fully
// resets search results, filter checkboxes, and date/status filters instead
// of falling back to the generic input-blanking behavior (whose hardcoded
// #searchResults id doesn't even exist on this page).
window.clearWorkspace = clearSearchWorkspace;


/* =========================================
   SOURCE CHECKBOXES
========================================= */

const allCheckbox =
    document.getElementById("source_all");

const sourceCheckboxes =
    document.querySelectorAll(".source-item");


allCheckbox.addEventListener("change", function () {

    sourceCheckboxes.forEach(cb => {
        cb.checked = allCheckbox.checked;
    });

});


sourceCheckboxes.forEach(cb => {

    cb.addEventListener("change", function () {

        const checkedCount = Array.from(
            sourceCheckboxes
        ).filter(x => x.checked).length;

        allCheckbox.checked =
            checkedCount === sourceCheckboxes.length;

    });

});


/* =========================================
   TABLE
========================================= */

function populateSearchTableRows(results) {

    const tbody = document.getElementById(
        "searchResultsBody"
    );

    tbody.innerHTML = "";


    // -----------------------------------
    // EMPTY
    // -----------------------------------
    if (!results.length) {
        return;
    }


    // -----------------------------------
    // BUILD HTML STRING
    // -----------------------------------
    let rowsHtml = "";

    const startIndex = (currentPage - 1) * rowsPerPage;

    results.forEach((item, index) => {

        const jiraReferenceKeys = String(item.jira_references || "")
            .split(",").map(value => value.trim().toUpperCase()).filter(value => /^VCEPLM-\d+$/.test(value));
        const jiraDisplayLabel = (archiveIndex, fallback) => jiraReferenceKeys[archiveIndex] || fallback;

        // ── Vendor Ticket (SNOW only) — PTC case link
        // Values: numeric like 18076027 or C18028229 → support.ptc.com case URL
        function vendorTicketUrl(v) {
            if (!v) return "";
            // Strip leading C if present to get numeric case ID
            const id = v.replace(/^C/i, "");
            return `https://support.ptc.com/appserver/cs/view/case.jsp?n=${id}`;
        }
        const vendorTicketCell = (item.vendor_ticket && item.vendor_ticket !== "nan")
            ? item.vendor_ticket.split(",").map(v => v.trim()).filter(Boolean)
                .map(v => `<a href="${vendorTicketUrl(v)}" target="_blank" class="vendor-ticket-badge">${v}</a>`)
                .join(" ")
            : "";

        const incidentsCell = (item.incidents && item.incidents !== "nan")
            ? item.incidents.split(",").map(value => value.trim()).filter(Boolean)
                .map(value => {
                    const url = `https://volvoitsm.service-now.com/nav_to.do?uri=incident.do?sysparm_query=number=${value}`;
                    return `<a href="${url}" target="_blank" class="linked-table-chip">${value}</a>`;
                }).join(" ")
            : "";

        // ── Azure Bug (VCEWindchill, from Resolution Notes only)
        let azureBugCell = "";
        if (item.azure_bug && item.azure_bug !== "nan") {
            azureBugCell = item.azure_bug.split(",").map(s => s.trim()).filter(Boolean)
                .map((id, archiveIndex) => {
                    const project = item.source === "JIRA" ? "ARCHIVE_VCEWindchillPLM" : "VCEWindchillPLM";
                    const url = `https://dev.azure.com/VolvoGroup-DVP/${project}/_workitems/edit/${id}`;
                    const display = item.source === "JIRA" ? item.number : jiraDisplayLabel(archiveIndex, id);
                    return `<a href="${url}" target="_blank" class="azure-bug-chip">${display}</a>`;
                }).join(", ");
        }

        let azureFeatureCell = "";
        if (item.azure_feature && item.azure_feature !== "nan") {
            azureFeatureCell = item.azure_feature.split(",").map(s => s.trim()).filter(Boolean)
                .map((id, archiveIndex) => `<a href="https://dev.azure.com/VolvoGroup-DVP/ARCHIVE_VCEWindchillPLM/_workitems/edit/${id}" target="_blank" class="azure-bug-chip">${item.source === "JIRA" ? item.number : jiraDisplayLabel(archiveIndex, id)}</a>`)
                .join(", ");
        }

        // ── Azure User Story (VPA, from Work Notes + Additional Comments)
        // Stored as "ID|ENV, ID|ENV, ..."
        let azureUserStoryCell = "";
        if (item.azure_user_story && item.azure_user_story !== "nan") {
            azureUserStoryCell = item.azure_user_story.split(",").map(s => s.trim()).filter(Boolean)
                .map((entry, archiveIndex) => {
                    const [id, env] = entry.split("|");
                    if (!id) return "";
                    const project = item.source === "JIRA" ? "ARCHIVE_VCEWindchillPLM" : "VPA";
                    const url = `https://dev.azure.com/VolvoGroup-DVP/${project}/_workitems/edit/${id}`;
                    const envBadge = WcBadges.renderEnvBadge(env);
                    const display = item.source === "JIRA" ? item.number : jiraDisplayLabel(archiveIndex, id);
                    return `<a href="${url}" target="_blank" class="azure-vpa-chip">${display}</a>${envBadge}`;
                }).join(", ");
        }

        // ── PTC Articles (from Work Notes + Additional Comments)
        let ptcArticlesCell = "";
        if (item.ptc_articles && item.ptc_articles !== "nan") {
            ptcArticlesCell = item.ptc_articles.split(",").map(s => s.trim()).filter(Boolean)
                .map(aid => {
                    const url = `https://www.ptc.com/en/support/article/${aid}`;
                    return `<a href="${url}" target="_blank" class="ptc-article-chip">${aid}</a>`;
                }).join(", ");
        }

        // ── DCN Numbers / Part Numbers (from Work Notes + Additional Comments)
        // Stored as "NUMBER|ENV, NUMBER|ENV, ..." — badge links to the
        // mentioned environment's Windchill homepage (see badges.js).
        let dcnNumbersCell = "";
        if (item.dcn_numbers && item.dcn_numbers !== "nan") {
            dcnNumbersCell = item.dcn_numbers.split(",").map(s => s.trim()).filter(Boolean)
                .map(entry => {
                    const [num, env] = entry.split("|");
                    return num ? WcBadges.renderWcBadge(num, env, "dcn") : "";
                }).join(" ");
        }

        let partNumbersCell = "";
        if (item.part_numbers && item.part_numbers !== "nan") {
            partNumbersCell = item.part_numbers.split(",").map(s => s.trim()).filter(Boolean)
                .map(entry => {
                    const [num, env] = entry.split("|");
                    return num ? WcBadges.renderWcBadge(num, env, "part") : "";
                }).join(" ");
        }

        // ── Status colour map
        const STATUS_DOT_COLOR = {
            "open":        "#D97706",
            "in progress": "#2563EB",
            "on hold":     "#DB2777",
            "resolved":    "#059669",
            "closed":      "#059669",
            "cancelled":   "#6B7280",
            "new":         "#7C3AED",
        };
        const STATUS_TEXT_COLOR = {
            "open":        "#92400E",
            "in progress": "#1E40AF",
            "on hold":     "#9D174D",
            "resolved":    "#065F46",
            "closed":      "#065F46",
            "cancelled":   "#374151",
            "new":         "#4C1D95",
        };
        const STATUS_BG_COLOR = {
            "open":        "#FEF3C7",
            "in progress": "#DBEAFE",
            "on hold":     "#FCE7F3",
            "resolved":    "#D1FAE5",
            "closed":      "#D1FAE5",
            "cancelled":   "#F3F4F6",
            "new":         "#EDE9FE",
        };

        const statusKey  = (item.status || "").toLowerCase().trim();
        const dotColor   = STATUS_DOT_COLOR[statusKey]  || "#9CA3AF";
        const textColor  = STATUS_TEXT_COLOR[statusKey] || "#111827";
        const statusBg   = STATUS_BG_COLOR[statusKey]   || "transparent";
        const statusDot  = `<span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${dotColor};margin-right:5px;vertical-align:middle;flex-shrink:0"></span>`;
        const statusCell = `<span style="display:inline-flex;align-items:center;color:${textColor};font-weight:600;font-size:11px;background:${statusBg};padding:2px 7px;border-radius:10px;white-space:nowrap">${statusDot}${item.status}</span>`;
        const numberDot  = `<span style="display:inline-block;width:7px;height:7px;border-radius:50%;background:${dotColor};margin-right:4px;vertical-align:middle;flex-shrink:0"></span>`;

        // Build the number URL: prefer server-supplied url, fall back to known patterns
        function buildNumberUrl(src, num) {
            if (!num) return "";
            if (src === "SNOW")  return `https://volvoitsm.service-now.com/nav_to.do?uri=incident.do?sysparm_query=number=${num}`;
            if (src === "AZURE") return `https://dev.azure.com/VolvoGroup-DVP/VCEWindchillPLM/_workitems/edit/${num}`;
            if (src === "PTC")   return `https://support.ptc.com/appserver/cs/view/case.jsp?n=${num}`;
            if (src === "AOM")   return `https://dev.azure.com/VolvoGroup-DVP/VPA/_workitems/edit/${num}`;
            if (src === "JIRA")  return item.url || "";
            return "";
        }
        const numberUrl = item.url || buildNumberUrl(item.source, item.number);

        rowsHtml += `
            <tr data-source="${item.source}" data-preview-number="${escapeHtml(item.number)}" data-record-key="${escapeHtml(`${item.source}:${item.number}`)}">

                <td>${startIndex + index + 1}</td>

                <td>

                    ${
                        numberUrl
                            ? `<a href="${numberUrl}"
                                target="_blank"
                                class="number-link number-link--${(item.source || "").toLowerCase()}">
                                    ${numberDot}${item.number}
                               </a>`
                            : `${numberDot}${item.number}`
                    }

                </td>

                <td title="${item.description}">
                    ${truncate(item.description, 45)}
                </td>

                <td data-linked-column="vendorticket">${vendorTicketCell}</td>

                <td data-linked-column="azurebug">${azureBugCell}</td>
                <td data-linked-column="azurefeature">${azureFeatureCell}</td>

                <td data-linked-column="azureuserstory">${azureUserStoryCell}</td>

                <td data-linked-column="ptcarticles">${ptcArticlesCell}</td>

                <td data-linked-column="incidents">${incidentsCell}</td>

                <td data-linked-column="dcnnumbers">${dcnNumbersCell}</td>

                <td data-linked-column="partnumbers">${partNumbersCell}</td>

                <td>${item.priority}</td>

                <td>${statusCell}</td>

                <td>${item.created_by}</td>

                <td>${item.created_date}</td>

                <td>${item.assigned_to}</td>

                <td>${item.resolved_date}</td>


            </tr>
        `;
    });


    // -----------------------------------
    // SINGLE DOM UPDATE
    // -----------------------------------
    tbody.innerHTML = rowsHtml;

    applyColClasses();
    applySearchColumnOrder();
    if (_rowColorsEnabled) applyRowColors();
}

/* =========================================
   PAGINATION
========================================= */

function renderCurrentPage() {

    rowsPerPage = parseInt(

        document.getElementById(
            "rowsPerPage"
        ).value

    );

    const start =
        (currentPage - 1) * rowsPerPage;

    const end =
        start + rowsPerPage;

    const pagedResults =
        currentResults.slice(start, end);


    populateSearchTableRows(
        pagedResults
    );

    updatePageInfo();
}


/* =========================================
   PAGE INFO
========================================= */

function updatePageInfo() {

    const total =
        currentResults.length;

    const totalPages = Math.max(
        1,
        Math.ceil(total / rowsPerPage)
    );

    const start =
        total === 0
            ? 0
            : ((currentPage - 1) * rowsPerPage) + 1;

    const end =
        Math.min(
            currentPage * rowsPerPage,
            total
        );


    document.getElementById("pageInfo").innerText = `${start}–${end} of ${total}`;

    const buttons = document.getElementById("searchPageButtons");
    if (!buttons) return;
    buttons.replaceChildren();
    const addButton = (label, page, disabled = false, active = false) => {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = label;
        button.disabled = disabled;
        button.classList.toggle("active", active);
        if (active) button.setAttribute("aria-current", "page");
        button.addEventListener("click", () => {
            currentPage = page;
            renderCurrentPage();
        });
        buttons.appendChild(button);
    };
    addButton("‹", currentPage - 1, currentPage === 1);
    const first = Math.max(1, Math.min(currentPage - 2, totalPages - 4));
    const last = Math.min(totalPages, first + 4);
    for (let page = first; page <= last; page += 1) addButton(String(page), page, false, page === currentPage);
    addButton("›", currentPage + 1, currentPage === totalPages);
}

/* =========================================
   SUMMARY
========================================= */

function updateSummary() {

    const visibleResults = Array.isArray(currentResults) ? currentResults : [];
    const completeResults = Array.isArray(allSearchResults) ? allSearchResults : [];
    const sourceCounts = completeResults.reduce((counts, item) => {
        const source = String(item && item.source || "").trim().toUpperCase();
        if (Object.prototype.hasOwnProperty.call(counts, source)) counts[source] += 1;
        return counts;
    }, { AZURE: 0, SNOW: 0, PTC: 0, AOM: 0, JIRA: 0 });

    document.getElementById("resultCount").innerText = visibleResults.length;
    const countLabel = document.getElementById("resultsCountLabel");
    if (countLabel) {
        countLabel.classList.toggle("results-count--empty", visibleResults.length === 0);
        countLabel.classList.toggle("results-count--found", visibleResults.length > 0);
    }

    document.getElementById("azureCount").innerText = sourceCounts.AZURE;
    document.getElementById("snowCount").innerText = sourceCounts.SNOW;
    document.getElementById("ptcCount").innerText = sourceCounts.PTC;

    const aomEl = document.getElementById("aomCount");
    if (aomEl) aomEl.innerText = sourceCounts.AOM;
    const jiraEl = document.getElementById("jiraCount");
    if (jiraEl) jiraEl.innerText = sourceCounts.JIRA;

    document.querySelectorAll(".source-count-filter").forEach(button => {
        const source = button.dataset.source;
        const count = sourceCounts[source] || 0;
        const isActive = activeSourceFilter === source;
        button.classList.toggle("is-active", isActive);
        button.setAttribute("aria-pressed", String(isActive));
        button.disabled = count === 0;
        button.title = isActive
            ? `Show all results (currently showing ${source})`
            : `Show only ${source} results`;
    });
}

function filterResultsBySource(source) {
    activeSourceFilter = activeSourceFilter === source ? "" : source;
    currentResults = activeSourceFilter
        ? allSearchResults.filter(item => item.source === activeSourceFilter)
        : [...allSearchResults];
    currentPage = 1;

    if (_sortKey && _prefSortApplied) applySort();
    renderCurrentPage();
    updateSummary();
}

document.querySelectorAll(".source-count-filter").forEach(button => {
    button.addEventListener("click", () => filterResultsBySource(button.dataset.source));
});


/* =========================================
   TRUNCATE
========================================= */

function truncate(text, len) {

    if (!text) return "";

    return text.length > len
        ? text.substring(0, len) + "..."
        : text;
}

/* =========================================
   APPLY FILTERS
========================================= */

function applySearchFilters() {

    document.getElementById("searchStatusText").innerText =
        "Filters updated";

}

/* =========================================
   INITIAL LOAD
========================================= */

loadFilterOptions();
restoreAttachmentJobStatus();

/* =========================================
   DATE FILTER MODES
========================================= */

function handleDateFilterType() {

    // hide all
    document
        .querySelectorAll(".date-sub-section")
        .forEach(el => {
            el.classList.remove(
                "active-date-section"
            );
        });


    const type =
        document.getElementById(
            "dateFilterType"
        ).value;


    // no filter
    if (type === "none") {
        return;
    }


    // date range
    if (type === "range") {

        document
            .getElementById(
                "dateRangeSection"
            )
            .classList.add(
                "active-date-section"
            );
    }


    // year
    if (type === "year") {

        document
            .getElementById(
                "yearSection"
            )
            .classList.add(
                "active-date-section"
            );
    }


    // quick
    if (type === "quick") {

        document
            .getElementById(
                "quickSection"
            )
            .classList.add(
                "active-date-section"
            );
    }
}


/* =========================================
   INITIALIZE DATE FILTER
========================================= */

handleDateFilterType();


/* =========================================
   ROWS
========================================= */

document
    .getElementById("rowsPerPage")
    .addEventListener("change", function() {

        currentPage = 1;

        renderCurrentPage();
    });


/* =========================================================
   COLUMN RESIZE + SAVE PREFERENCE
========================================================= */

const COLUMN_STORAGE_KEY = "search_table_column_widths";

const defaultColumnWidths = {
    slno: 70,
    number: 150,
    description: 420,
    priority: 150,
    status: 140,
    createdby: 220,
    createddate: 160,
    assignedto: 220,
    resolveddate: 160
};

/* =========================================================
   LOAD SAVED WIDTHS
========================================================= */

function loadColumnWidths() {

    const saved =
        JSON.parse(
            localStorage.getItem(COLUMN_STORAGE_KEY)
        ) || defaultColumnWidths;

    Object.keys(saved).forEach(column => {

        const col = document.getElementById(`col-${column}`);

        if (col) {
            col.style.width = `${saved[column]}px`;
        }
    });
}

/* =========================================================
   SAVE WIDTH
========================================================= */

function saveColumnWidth(column, width) {

    const saved =
        JSON.parse(
            localStorage.getItem(COLUMN_STORAGE_KEY)
        ) || defaultColumnWidths;

    saved[column] = width;

    localStorage.setItem(
        COLUMN_STORAGE_KEY,
        JSON.stringify(saved)
    );
}

/* =========================================================
   ENABLE RESIZE
========================================================= */

function enableColumnResize() {

    const headers =
        document.querySelectorAll(
            "#searchResultsTable th"
        );

    headers.forEach(header => {

        const handle =
            header.querySelector(".resize-handle");

        if (!handle) return;

        handle.addEventListener("mousedown", function (e) {

            e.preventDefault();

            const column =
                header.dataset.column;

            const col =
                document.getElementById(
                    `col-${column}`
                );

            const startX = e.pageX;

            const startWidth =
                col.offsetWidth;

            function mouseMoveHandler(e) {

                const newWidth =
                    startWidth +
                    (e.pageX - startX);

                if (newWidth < 60) return;

                col.style.width =
                    `${newWidth}px`;
            }

            function mouseUpHandler(e) {

                const finalWidth =
                    col.offsetWidth;

                saveColumnWidth(
                    column,
                    finalWidth
                );

                document.removeEventListener(
                    "mousemove",
                    mouseMoveHandler
                );

                document.removeEventListener(
                    "mouseup",
                    mouseUpHandler
                );
            }

            document.addEventListener(
                "mousemove",
                mouseMoveHandler
            );

            document.addEventListener(
                "mouseup",
                mouseUpHandler
            );
        });
    });
}

/* =========================================================
   INITIALIZE
========================================================= */

document.addEventListener(
    "DOMContentLoaded",
    function () {

        loadColumnWidths();

        enableColumnResize();

        const tbody = document.getElementById("searchResultsBody");
        if (tbody) {
            tbody.addEventListener("click", (e) => {
                if (e.target.closest("a, button, input, select, textarea, label")) return;
                const row = e.target.closest("tr[data-record-key]");
                if (!row) return;
                openTicketPreview(row.dataset.source, row.dataset.previewNumber);
            });
        }
    }
);


/* =========================================
   EXISTING GROUPS (sidebar)
========================================= */

function toggleExistingGroupsSection() {

    const existing =
        document.getElementById(
            "existingGroupsSection"
        );

    const isVisible =
        existing.classList.contains(
            "active-group-section"
        );

    existing.classList.toggle(
        "active-group-section",
        !isVisible
    );

    if (!isVisible) {

        loadExistingGroups();
    }
}


/* =========================================
   LOAD EXISTING GROUPS (sidebar — individual collapsible)
========================================= */

async function loadExistingGroups() {

    const container = document.getElementById("existingGroupsContainer");
    container.innerHTML = "";

    try {

        const response = await fetch("/search/group-members");
        const data     = await response.json();
        const groups   = data.groups || {};

        if (!Object.keys(groups).length) {
            container.innerHTML =
                `<div style="color:rgba(255,255,255,0.5);font-size:12px;padding:8px 0;">No groups defined yet.</div>`;
            return;
        }

        Object.keys(groups).sort().forEach(groupName => {

            const members = Array.isArray(groups[groupName]) ? groups[groupName] : [];
            const safeId  = groupName.replace(/\W/g, "_");
            const btnId   = "grp-btn-"   + safeId;
            const panelId = "grp-panel-" + safeId;

            // Group toggle button
            const btn = document.createElement("button");
            btn.className = "sidebar-group-btn";
            btn.id = btnId;
            btn.innerHTML =
                `<span class="sidebar-group-name">${groupName}</span>` +
                `<span class="sidebar-group-count">${members.length}</span>` +
                `<span class="sidebar-group-arrow">▾</span>`;

            btn.addEventListener("click", () => {
                const panel = document.getElementById(panelId);
                const arrow = btn.querySelector(".sidebar-group-arrow");
                const isOpen = panel.classList.contains("sidebar-group-open");

                // Collapse all other panels
                document.querySelectorAll(".sidebar-group-panel").forEach(p => p.classList.remove("sidebar-group-open"));
                document.querySelectorAll(".sidebar-group-btn").forEach(b => {
                    b.classList.remove("sidebar-group-active");
                    b.querySelector(".sidebar-group-arrow").textContent = "▾";
                });

                if (!isOpen) {
                    panel.classList.add("sidebar-group-open");
                    btn.classList.add("sidebar-group-active");
                    arrow.textContent = "▴";
                }
            });

            // Member panel
            const panel = document.createElement("div");
            panel.className = "sidebar-group-panel";
            panel.id = panelId;

            members.forEach(m => {
                const row = document.createElement("div");
                row.className = "sidebar-group-member";
                row.textContent = m;
                panel.appendChild(row);
            });

            container.appendChild(btn);
            container.appendChild(panel);
        });

    } catch(error) {
        console.error(error);
    }
}


/* =========================================
   USER GROUP MODAL — OPEN
========================================= */

async function openUserGroupModal() {

    document.getElementById("userGroupModal").classList.add("ugm-visible");
    document.getElementById("ugmGroupNameInput").value = "";
    ugmGroupMembers = [];
    renderUgmGroupMembers();

    // Always open on Manage tab
    switchUgmTab("manage");
    await loadUgmAllUsers();
}


/* =========================================
   TAB SWITCHING
========================================= */

function switchUgmTab(tab) {

    // Deactivate all tabs + panels
    document.querySelectorAll(".ugm-tab").forEach(t => t.classList.remove("active-ugm-tab"));
    document.querySelectorAll(".ugm-tab-panel").forEach(p => p.classList.add("ugm-tab-hidden"));

    document.getElementById("tab-" + tab).classList.add("active-ugm-tab");
    document.getElementById("panel-" + tab).classList.remove("ugm-tab-hidden");

    if (tab === "existing") {
        loadUgmExistingGroups();
    }
}


/* =========================================
   USER GROUP MODAL — CLOSE
========================================= */

function closeUserGroupModal() {
    document.getElementById("userGroupModal").classList.remove("ugm-visible");
}

function closeUserGroupModalOutside(event) {
    if (event.target === document.getElementById("userGroupModal")) {
        closeUserGroupModal();
    }
}


/* =========================================
   LOAD ALL USERS INTO MODAL
========================================= */

async function loadUgmAllUsers() {

    const container = document.getElementById("ugmAllUsersList");
    container.innerHTML = `<div class="ugm-loading">Loading users...</div>`;

    try {

        const response = await fetch("/search/group-users");
        const data = await response.json();

        ugmAllUsers = (data.users || []).sort();
        renderUgmAllUsers(ugmAllUsers);

    } catch(error) {

        container.innerHTML = `<div class="ugm-loading">Failed to load users</div>`;
        console.error(error);
    }
}


/* =========================================
   RENDER ALL USERS LIST
========================================= */

function renderUgmAllUsers(users) {

    const container = document.getElementById("ugmAllUsersList");
    container.innerHTML = "";

    if (!users.length) {
        container.innerHTML = `<div class="ugm-loading">No users found</div>`;
        return;
    }

    users.forEach(user => {

        // skip already in group
        if (ugmGroupMembers.includes(user)) return;

        const row = document.createElement("div");
        row.className = "ugm-user-row";
        row.dataset.user = user;
        row.textContent = user;

        row.addEventListener("click", function() {
            document.querySelectorAll(".ugm-user-row.ugm-selected")
                .forEach(r => r.classList.remove("ugm-selected"));
            row.classList.toggle("ugm-selected");
        });

        row.addEventListener("dblclick", function() {
            addUserToGroup(user);
        });

        container.appendChild(row);
    });
}


/* =========================================
   FILTER USERS
========================================= */

function filterUgmUsers() {

    const query = document.getElementById("ugmSearchUserInput").value.toLowerCase();
    const filtered = ugmAllUsers.filter(u => u.toLowerCase().includes(query));
    renderUgmAllUsers(filtered);
}

function clearUgmSearch() {
    document.getElementById("ugmSearchUserInput").value = "";
    renderUgmAllUsers(ugmAllUsers);
}


/* =========================================
   ADD SELECTED USERS TO GROUP
========================================= */

function addSelectedToGroup() {

    const selected = Array.from(
        document.querySelectorAll(".ugm-user-row.ugm-selected")
    ).map(el => el.dataset.user);

    if (!selected.length) {
        // try to add all visible if none selected
        return;
    }

    selected.forEach(user => addUserToGroup(user));
}

function addUserToGroup(user) {

    if (!ugmGroupMembers.includes(user)) {
        ugmGroupMembers.push(user);
        ugmGroupMembers.sort();
    }

    renderUgmGroupMembers();

    // refresh left list
    const query = document.getElementById("ugmSearchUserInput").value.toLowerCase();
    const filtered = ugmAllUsers.filter(u => u.toLowerCase().includes(query));
    renderUgmAllUsers(filtered);
}


/* =========================================
   RENDER GROUP MEMBERS (right panel)
========================================= */

function renderUgmGroupMembers() {

    const container = document.getElementById("ugmGroupMembersList");
    container.innerHTML = "";

    ugmGroupMembers.forEach(user => {

        const row = document.createElement("div");
        row.className = "ugm-member-row";
        row.dataset.user = user;
        row.textContent = user;

        row.addEventListener("click", function() {
            document.querySelectorAll(".ugm-member-row.ugm-selected")
                .forEach(r => r.classList.remove("ugm-selected"));
            row.classList.toggle("ugm-selected");
        });

        container.appendChild(row);
    });
}


/* =========================================
   REMOVE SELECTED FROM GROUP
========================================= */

function removeSelectedFromGroup() {

    const selected = Array.from(
        document.querySelectorAll(".ugm-member-row.ugm-selected")
    ).map(el => el.dataset.user);

    ugmGroupMembers = ugmGroupMembers.filter(u => !selected.includes(u));

    renderUgmGroupMembers();

    const query = document.getElementById("ugmSearchUserInput").value.toLowerCase();
    const filtered = ugmAllUsers.filter(u => u.toLowerCase().includes(query));
    renderUgmAllUsers(filtered);
}


/* =========================================
   SAVE GROUP FROM MODAL
========================================= */

async function saveGroupMappingFromModal() {

    const groupName = document.getElementById("ugmGroupNameInput").value.trim();

    if (!groupName) {
        alert("Please enter a group name.");
        return;
    }

    if (!ugmGroupMembers.length) {
        alert("Please add at least one member to the group.");
        return;
    }

    try {

        const response = await fetch("/search/save-group", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                group_name: groupName,
                users: ugmGroupMembers
            })
        });

        const result = await response.json();

        if (result.success) {
            alert(`Group "${groupName}" saved successfully.`);
            loadFilterOptions();
            loadExistingGroups();
        } else {
            alert("Save failed: " + (result.message || "Unknown error"));
        }

    } catch(error) {

        console.error(error);
        alert("Save failed.");
    }
}

async function saveAndCloseGroupModal() {
    await saveGroupMappingFromModal();
    closeUserGroupModal();
}


/* =========================================
   DOWNLOAD RESULTS EXCEL
========================================= */

document
    .getElementById("downloadBtn")
    .addEventListener("click", () => downloadResults());


/* =========================================
   DOWNLOAD FUNCTION
========================================= */

function downloadResults(downloadOptions = {}) {

    if (!currentResults.length) {
        alert("No results available");
        return;
    }

    // Sort by number descending before sending
    const sorted = [...currentResults].sort((a, b) => {
        const na = parseInt(String(a.number || "").replace(/\D/g, "")) || 0;
        const nb = parseInt(String(b.number || "").replace(/\D/g, "")) || 0;
        return nb - na;
    });

    const btn = document.getElementById("downloadBtn");
    const iconButton = btn?.classList.contains("search-icon-btn");
    const origText = btn ? btn.textContent : "";
    if (btn) {
        if (!iconButton) btn.textContent = "Building…";
        btn.disabled = true;
        btn.setAttribute("aria-busy", "true");
    }

    fetch("/search/download", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ rows: sorted, ...downloadOptions })
    })
    .then(res => {
        if (!res.ok) return res.json().then(e => { throw new Error(e.error || res.statusText); });
        // Extract filename from Content-Disposition header
        const cd  = res.headers.get("Content-Disposition") || "";
        const m   = cd.match(/filename[^;=\n]*=(['"]?)([^\n;]+)\1/);
        const fn  = m ? m[2].trim() : "search-report.xlsx";
        return res.blob().then(blob => ({ blob, fn }));
    })
    .then(({ blob, fn }) => {
        const url = URL.createObjectURL(blob);
        const a   = document.createElement("a");
        a.href    = url;
        a.download = fn;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
    })
    .catch(err => {
        console.error("Download error:", err);
        alert("Download failed: " + err.message);
    })
    .finally(() => {
        if (btn) {
            if (!iconButton) btn.textContent = origText;
            btn.disabled = false;
            btn.removeAttribute("aria-busy");
        }
    });
}

async function applyPredefinedReport(downloadAfterApply = false) {
    const errorEl = document.getElementById("predefinedReportError");
    const applyBtn = document.getElementById("applyPredefinedReportBtn");
    const reportDownloadBtn = document.getElementById("downloadPredefinedReportBtn");
    const startDate = document.getElementById("reportStartDate").value;
    const endDate = document.getElementById("reportEndDate").value;
    const reportGroup = document.getElementById("reportGroupFilter").value;
    const createdSources = Array.from(document.querySelectorAll(".report-created-source:checked"), el => el.value);
    const assignedSources = Array.from(document.querySelectorAll(".report-assigned-source:checked"), el => el.value);

    errorEl.textContent = "";
    if (!reportGroup) {
        errorEl.textContent = "Select a user group.";
        return;
    }
    if (!createdSources.length && !assignedSources.length) {
        errorEl.textContent = "Select at least one source field.";
        return;
    }
    if ((startDate && !endDate) || (!startDate && endDate)) {
        errorEl.textContent = "Select both From and To dates.";
        return;
    }
    if (startDate && endDate && startDate > endDate) {
        errorEl.textContent = "From date cannot be later than To date.";
        return;
    }

    applyBtn.disabled = true;
    reportDownloadBtn.disabled = true;
    updateProcessingStatus(STATUS_MESSAGES.LOADING, "predefined report", "processing");
    try {
        const response = await fetch("/search/issues", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                predefined_report: true,
                query: "",
                sources: [],
                search_in: ["short_description"],
                date_field: "created",
                start_date: startDate,
                end_date: endDate,
                report_group: reportGroup,
                report_created_sources: createdSources,
                report_assigned_sources: assignedSources
            })
        });
        const data = await response.json();
        if (!response.ok || data.error) throw new Error(data.error || response.statusText);

        allSearchResults = data.results || [];
        activeSourceFilter = "";
        currentResults = [...allSearchResults];
        currentPage = 1;
        renderCurrentPage();
        updateSummary();
        updateProcessingStatus(STATUS_MESSAGES.COMPLETED, `${currentResults.length} predefined report results`, "completed");

        if (downloadAfterApply) {
            if (!currentResults.length) {
                errorEl.textContent = "No matching records to download.";
            } else {
                downloadResults({ predefined_report: true, start_date: startDate, end_date: endDate });
            }
        }
    } catch (error) {
        errorEl.textContent = error.message;
        updateProcessingStatus(STATUS_MESSAGES.FAILED, error.message, "failed");
    } finally {
        applyBtn.disabled = false;
        reportDownloadBtn.disabled = false;
    }
}


function cleanUserDisplay(value) {
    if (!value) return "";
    return String(value).replace(/<.*?>/g, "").trim();
}

/* =========================================
   REFRESH USERS FROM DATA FILES
========================================= */

async function runCollectUsers() {

    const btn = document.getElementById("ugmRefreshBtn");
    const status = document.getElementById("ugmRefreshStatus");
    const preview = document.getElementById("ugmRefreshPreview");
    const countBadge = document.getElementById("ugmRefreshCount");
    const userList = document.getElementById("ugmRefreshUserList");

    btn.disabled = true;
    btn.textContent = "⏳ Collecting...";
    status.className = "ugm-refresh-status ugm-status-info";
    status.textContent = "Reading data files and parsing user names...";
    preview.classList.add("ugm-tab-hidden");

    try {

        const response = await fetch("/search/collect-users", {
            method: "POST",
            headers: { "Content-Type": "application/json" }
        });

        // Guard against HTML error pages (404, 500, server not restarted)
        const contentType = response.headers.get("content-type") || "";
        if (!contentType.includes("application/json")) {
            const html = await response.text();
            status.className = "ugm-refresh-status ugm-status-error";
            if (response.status === 404) {
                status.innerHTML = `
                    ❌ <strong>Route not found (404)</strong> — the server needs to be restarted
                    to load the new <code>/search/collect-users</code> endpoint.<br><br>
                    <strong>Fix:</strong> Stop the server and run <code>python search/app.py</code> again,
                    then click Refresh Users.
                `;
            } else {
                status.innerHTML = `❌ Server error (HTTP ${response.status}). Please restart the server and try again.`;
            }
            return;
        }

        const data = await response.json();

        if (!data.success) {
            status.className = "ugm-refresh-status ugm-status-error";
            status.textContent = "❌ Error: " + (data.error || "Unknown error");
            return;
        }

        // Success
        status.className = "ugm-refresh-status ugm-status-success";
        status.textContent = `✅ Successfully collected ${data.count} unique users and saved to user_group_mapping.csv`;

        countBadge.textContent = data.count;

        // Render preview list
        userList.innerHTML = "";
        (data.users || []).forEach(u => {
            const row = document.createElement("div");
            row.className = "ugm-refresh-user-row";
            row.textContent = u;
            userList.appendChild(row);
        });

        preview.classList.remove("ugm-tab-hidden");

        // Also refresh the main user list so new users appear immediately
        ugmAllUsers = data.users || [];

        // Collection can change UNASSIGNED and other group totals. Refresh both
        // existing-group views immediately instead of leaving stale counts until
        // the panel or modal is reopened.
        await loadExistingGroups();
        const existingTab = document.getElementById("panel-existing");
        if (existingTab && !existingTab.classList.contains("ugm-tab-hidden")) {
            await loadUgmExistingGroups();
        }

    } catch(error) {

        status.className = "ugm-refresh-status ugm-status-error";
        status.textContent = "❌ Network error: " + error.message;
        console.error(error);

    } finally {

        btn.disabled = false;
        btn.textContent = "🔄 Refresh Users from Data Files";
    }
}


/* =========================================
   LOAD EXISTING GROUPS (modal tab)
========================================= */

async function loadUgmExistingGroups() {

    const container = document.getElementById("ugmExistingGroupsContainer");
    container.innerHTML = `<div class="ugm-loading">Loading groups...</div>`;

    try {

        const response = await fetch("/search/group-members");
        const data = await response.json();
        const groups = data.groups || {};

        if (!Object.keys(groups).length) {
            container.innerHTML = `<div class="ugm-loading">No groups defined yet. Use "Manage Group" to create one.</div>`;
            return;
        }

        container.innerHTML = "";

        Object.keys(groups).sort().forEach(groupName => {

            const members = Array.isArray(groups[groupName]) ? groups[groupName] : [];

            const card = document.createElement("div");
            card.className = "ugm-existing-card";

            const header = document.createElement("div");
            header.className = "ugm-existing-card-header";

            const title = document.createElement("div");
            title.className = "ugm-existing-card-title";
            title.textContent = groupName;

            const editBtn = document.createElement("button");
            editBtn.className = "ugm-edit-group-btn";
            editBtn.textContent = "✏ Edit";
            editBtn.onclick = () => loadGroupForEditing(groupName, members);

            const countPill = document.createElement("span");
            countPill.className = "ugm-member-count";
            countPill.textContent = members.length + " member" + (members.length !== 1 ? "s" : "");

            header.appendChild(title);
            header.appendChild(countPill);
            header.appendChild(editBtn);

            const memberDiv = document.createElement("div");
            memberDiv.className = "ugm-existing-members";

            members.forEach(m => {
                const row = document.createElement("div");
                row.className = "ugm-existing-member-row";
                row.textContent = m;
                memberDiv.appendChild(row);
            });

            card.appendChild(header);
            card.appendChild(memberDiv);
            container.appendChild(card);
        });

    } catch(error) {

        container.innerHTML = `<div class="ugm-loading">Failed to load groups.</div>`;
        console.error(error);
    }
}


/* =========================================
   LOAD GROUP FOR EDITING
========================================= */

async function loadGroupForEditing(groupName, members) {

    // Switch to Manage tab
    switchUgmTab("manage");

    // Pre-fill group name
    document.getElementById("ugmGroupNameInput").value = groupName;

    // Pre-fill members
    ugmGroupMembers = [...members];
    renderUgmGroupMembers();

    // Refresh user list if empty
    if (!ugmAllUsers.length) {
        await loadUgmAllUsers();
    } else {
        renderUgmAllUsers(ugmAllUsers);
    }
}

/* =========================================
   SEARCH HELP MODAL
   Integrates with common.js toggleHelpSystemModal() via
   loadModuleHelpData() callback — called automatically when
   the top-nav ? button is clicked.
========================================= */

let helpSections = [];

// Called by common.js toggleHelpSystemModal() when modal opens
async function loadModuleHelpData() {

    if (helpSections.length) {
        // Already loaded — just make sure first item is selected
        if (!document.querySelector(".help-index-item.active-help-topic")) {
            if (helpSections.length) showHelpSection(helpSections[0].id);
        }
        return;
    }

    try {
        const response = await fetch("/search/help-data");
        const data = await response.json();
        helpSections = data.sections || [];
        renderHelpNav();
        if (helpSections.length) showHelpSection(helpSections[0].id);
    } catch(e) {
        const nav = document.getElementById("helpNav");
        if (nav) nav.innerHTML = `<div class="help-empty-state">Failed to load help.</div>`;
    }
}

// Close when clicking backdrop
function handleHelpBackdropClick(event) {
    if (event.target === document.getElementById("helpSystemModal")) {
        toggleHelpSystemModal();
    }
}

function renderHelpNav() {

    const nav = document.getElementById("helpNav");
    if (!nav) return;
    nav.innerHTML = "";

    helpSections.forEach(section => {

        const btn = document.createElement("button");
        btn.className = "help-index-item";    // common.css class
        btn.id = "help-nav-" + section.id;
        btn.innerHTML = `<span style="margin-right:8px">${section.icon}</span>${section.title}`;
        btn.addEventListener("click", () => showHelpSection(section.id));
        nav.appendChild(btn);
    });
}

function showHelpSection(id) {

    const section = helpSections.find(s => s.id === id);
    if (!section) return;

    // Highlight active nav item using common.css class
    document.querySelectorAll(".help-index-item")
        .forEach(b => b.classList.remove("active-help-topic"));
    const navBtn = document.getElementById("help-nav-" + id);
    if (navBtn) navBtn.classList.add("active-help-topic");

    // Render content into right pane
    const pane = document.getElementById("helpContent");
    if (pane) {
        pane.innerHTML =
            `<h3>${section.icon} ${section.title}</h3>` +
            section.content;
    }
}


/* =========================================
   TABLE COLUMN SORTING
========================================= */

// ── Sort state ──────────────────────────────────────────────────────────────
let _sortKey          = "";     // empty = no sort applied yet
let _sortDir          = "asc";
let _prefSortApplied  = false;  // true only after user sets a preference sort

const SEARCH_SORT_KEY_BY_COLUMN = {
    number: "number", description: "description", vendorticket: "vendor_ticket",
    azurebug: "azure_bug", azurefeature: "azure_feature", azureuserstory: "azure_user_story",
    ptcarticles: "ptc_articles", incidents: "incidents", dcnnumbers: "dcn_numbers",
    partnumbers: "part_numbers", priority: "priority", status: "status",
    createdby: "created_by", createddate: "created_date", assignedto: "assigned_to",
    resolveddate: "resolved_date"
};
const searchSortableColumns = new Set(["number", "description", "priority", "status", "createddate", "resolveddate"]);

function sortResults(key) {
    const columnKey = Object.keys(SEARCH_SORT_KEY_BY_COLUMN).find(column => SEARCH_SORT_KEY_BY_COLUMN[column] === key);
    if (!columnKey || !searchSortableColumns.has(columnKey)) return;
    // Toggle direction if same key, else new key ascending
    if (_sortKey === key) {
        _sortDir = (_sortDir === "asc") ? "desc" : "asc";
    } else {
        _sortKey = key;
        _sortDir = "asc";
    }
    _prefSortApplied = false;   // manual column click, not preference

    // Update header arrow indicators
    document.querySelectorAll("th[data-sort]").forEach(th => {
        th.classList.remove("sort-asc","sort-desc");
        if (th.dataset.sort === key) {
            th.classList.add(_sortDir === "asc" ? "sort-asc" : "sort-desc");
        }
    });

    applySort();
    currentPage = 1;
    renderCurrentPage();
}

function applySort() {
    if (!_sortKey || !currentResults.length) return;
    const key = _sortKey;
    const dir = _sortDir;
    currentResults.sort((a, b) => {
        let va = a[key] || "";
        let vb = b[key] || "";

        // Numeric sort for Number column (strip non-digits)
        if (key === "number") {
            const na = parseInt(String(va).replace(/\D/g, "")) || 0;
            const nb = parseInt(String(vb).replace(/\D/g, "")) || 0;
            return dir === "asc" ? na - nb : nb - na;
        }
        // Date sort
        if (key === "created_date" || key === "resolved_date") {
            const da = va ? new Date(va) : new Date(0);
            const db = vb ? new Date(vb) : new Date(0);
            return dir === "asc" ? da - db : db - da;
        }
        // String sort (case-insensitive)
        va = String(va).toLowerCase();
        vb = String(vb).toLowerCase();
        if (va < vb) return dir === "asc" ? -1 : 1;
        if (va > vb) return dir === "asc" ?  1 : -1;
        return 0;
    });
}

function applyPreferenceSort() {
    const byEl  = document.getElementById("pref-sort-by");
    const dirEl = document.getElementById("pref-sort-dir");
    if (!byEl || !dirEl || !currentResults.length) return;
    _sortKey         = byEl.value;
    _sortDir         = dirEl.value;
    _prefSortApplied = true;

    // Clear column header arrows (preference overrides manual click)
    document.querySelectorAll("th[data-sort]").forEach(th => {
        th.classList.remove("sort-asc","sort-desc");
    });

    applySort();
    currentPage = 1;
    renderCurrentPage();
}

/* =========================================
   SETTINGS / PREFERENCES
========================================= */

// --- Column visibility ---
const _hiddenCols = new Set();

function toggleColumn(colKey, visible) {
    const col = document.getElementById(`col-${colKey}`);
    const ths = document.querySelectorAll(`th[data-column="${colKey}"]`);
    const tds = document.querySelectorAll(`td.col-${colKey}`);

    if (visible) {
        _hiddenCols.delete(colKey);
        if (col) col.style.display = "";
        ths.forEach(el => el.style.display = "");
        tds.forEach(el => el.style.display = "");
    } else {
        _hiddenCols.add(colKey);
        if (col) col.style.display = "none";
        ths.forEach(el => el.style.display = "none");
        tds.forEach(el => el.style.display = "none");
    }

    // Re-render so new rows get the right class
    renderCurrentPage();
}

function initializeSearchColumnsMenu() {
    const button = document.getElementById("searchColumnsButton");
    const menu = document.getElementById("searchColumnsMenu");
    const table = document.getElementById("searchResultsTable");
    if (!button || !menu || !table) return;

    menu.replaceChildren();
    const heading = document.createElement("div");
    heading.className = "search-columns-menu-heading";
    heading.innerHTML = "<span>Visible</span><span>Sortable</span>";
    menu.appendChild(heading);
    table.querySelectorAll("thead th[data-column]").forEach(header => {
        const key = header.dataset.column;
        const label = document.createElement("label");
        const name = document.createElement("span");
        name.textContent = header.textContent.trim();
        const visibleCheckbox = document.createElement("input");
        visibleCheckbox.type = "checkbox";
        visibleCheckbox.title = `Show ${name.textContent}`;
        visibleCheckbox.checked = !_hiddenCols.has(key);
        visibleCheckbox.addEventListener("change", () => {
            toggleColumn(key, visibleCheckbox.checked);
            const preferenceToggle = document.getElementById(`col-toggle-${key}`);
            if (preferenceToggle) preferenceToggle.checked = visibleCheckbox.checked;
        });
        const sortCheckbox = document.createElement("input");
        sortCheckbox.type = "checkbox";
        sortCheckbox.title = `Allow sorting by ${name.textContent}`;
        sortCheckbox.disabled = !SEARCH_SORT_KEY_BY_COLUMN[key];
        sortCheckbox.checked = searchSortableColumns.has(key);
        sortCheckbox.addEventListener("change", () => {
            if (sortCheckbox.checked) searchSortableColumns.add(key);
            else searchSortableColumns.delete(key);
            configureSearchSorting();
        });
        label.append(name, visibleCheckbox, sortCheckbox);
        menu.appendChild(label);
    });

    button.addEventListener("click", event => {
        event.stopPropagation();
        menu.hidden = !menu.hidden;
        button.setAttribute("aria-expanded", String(!menu.hidden));
    });
    document.addEventListener("click", event => {
        if (!event.target.closest(".search-columns-control")) {
            menu.hidden = true;
            button.setAttribute("aria-expanded", "false");
        }
    });
}

initializeSearchColumnsMenu();

const SEARCH_COLUMN_ORDER_KEY = "search_table_column_order_v1";
const SEARCH_DEFAULT_COLUMN_ORDER = [
    "slno", "number", "description", "vendorticket", "azurebug", "azurefeature",
    "azureuserstory", "ptcarticles", "incidents", "dcnnumbers", "partnumbers",
    "priority", "status", "createdby", "createddate", "assignedto", "resolveddate"
];
let searchColumnOrder = (() => {
    try {
        const saved = JSON.parse(localStorage.getItem(SEARCH_COLUMN_ORDER_KEY) || "[]");
        return saved.length === SEARCH_DEFAULT_COLUMN_ORDER.length
            && SEARCH_DEFAULT_COLUMN_ORDER.every(key => saved.includes(key)) ? saved : [...SEARCH_DEFAULT_COLUMN_ORDER];
    } catch (_) {
        return [...SEARCH_DEFAULT_COLUMN_ORDER];
    }
})();

function applySearchColumnOrder() {
    const table = document.getElementById("searchResultsTable");
    if (!table) return;
    const colgroup = table.querySelector("colgroup");
    const headerRow = table.querySelector("thead tr");
    const columns = new Map([...colgroup.children].map(col => [col.id.replace(/^col-/, ""), col]));
    const headers = new Map([...headerRow.children].map(th => [th.dataset.column, th]));
    searchColumnOrder.forEach(key => {
        if (columns.has(key)) colgroup.appendChild(columns.get(key));
        if (headers.has(key)) headerRow.appendChild(headers.get(key));
    });
    table.querySelectorAll("tbody tr").forEach(row => {
        const cells = new Map([...row.cells].map(cell => {
            const className = [...cell.classList].find(name => name.startsWith("col-"));
            return [className?.replace(/^col-/, ""), cell];
        }));
        searchColumnOrder.forEach(key => { if (cells.has(key)) row.appendChild(cells.get(key)); });
    });
}

function configureSearchSorting() {
    document.querySelectorAll("#searchResultsTable thead th[data-column]").forEach(header => {
        const key = header.dataset.column;
        const sortKey = SEARCH_SORT_KEY_BY_COLUMN[key];
        const sortable = Boolean(sortKey && searchSortableColumns.has(key));
        header.classList.toggle("sortable", sortable);
        header.dataset.sort = sortable ? sortKey : "";
        header.onclick = event => {
            if (sortable && !event.target.closest(".resize-handle") && !header.classList.contains("search-column-dragging")) sortResults(sortKey);
        };
    });
}

function initializeSearchColumnReorder() {
    applySearchColumnOrder();
    document.querySelectorAll("#searchResultsTable thead th[data-column]").forEach(header => {
        header.draggable = true;
        header.ondragstart = event => {
            if (event.target.closest(".resize-handle")) { event.preventDefault(); return; }
            header.classList.add("search-column-dragging");
            event.dataTransfer.effectAllowed = "move";
            event.dataTransfer.setData("text/plain", header.dataset.column);
        };
        header.ondragover = event => { event.preventDefault(); header.classList.add("search-column-drop-target"); };
        header.ondragleave = () => header.classList.remove("search-column-drop-target");
        header.ondrop = event => {
            event.preventDefault();
            header.classList.remove("search-column-drop-target");
            const fromKey = event.dataTransfer.getData("text/plain");
            const toKey = header.dataset.column;
            const fromIndex = searchColumnOrder.indexOf(fromKey);
            const toIndex = searchColumnOrder.indexOf(toKey);
            if (fromIndex < 0 || toIndex < 0 || fromIndex === toIndex) return;
            const [moved] = searchColumnOrder.splice(fromIndex, 1);
            searchColumnOrder.splice(toIndex, 0, moved);
            localStorage.setItem(SEARCH_COLUMN_ORDER_KEY, JSON.stringify(searchColumnOrder));
            applySearchColumnOrder();
        };
        header.ondragend = () => header.classList.remove("search-column-dragging", "search-column-drop-target");
    });
    configureSearchSorting();
}

initializeSearchColumnReorder();

// Attach col class to each <td> so toggleColumn can target them
// Called after populateSearchTableRows builds innerHTML
function applyColClasses() {
    const table = document.querySelector("#searchResultsBody");
    if (!table) return;
    const colOrder = [
        "slno","number","description",
        "vendorticket","azurebug","azurefeature","azureuserstory","ptcarticles","incidents",
        "dcnnumbers","partnumbers",
        "priority","status","createdby","createddate","assignedto","resolveddate"
    ];
    table.querySelectorAll("tr").forEach(tr => {
        Array.from(tr.cells).forEach((td, i) => {
            if (colOrder[i]) td.classList.add(`col-${colOrder[i]}`);
            // Apply hidden state
            if (colOrder[i] && _hiddenCols.has(colOrder[i])) {
                td.style.display = "none";
            }
        });
    });
}

// --- Row source colouring ---
let _rowColorsEnabled = true;

function toggleRowColors(enabled) {
    _rowColorsEnabled = enabled;
    renderCurrentPage();
}

function applyRowColors() {
    if (!_rowColorsEnabled) return;
    document.querySelectorAll("#searchResultsBody tr").forEach(tr => {
        const src = tr.dataset.source || "";
        tr.classList.remove("row-snow","row-azure","row-ptc","row-aom");
        if (src === "SNOW")  tr.classList.add("row-snow");
        if (src === "AZURE") tr.classList.add("row-azure");
        if (src === "PTC")   tr.classList.add("row-ptc");
        if (src === "AOM")   tr.classList.add("row-aom");
        if (src === "JIRA")  tr.classList.add("row-jira");
    });
}

/* =========================================================
   TICKET PREVIEW MODAL
========================================================= */

function escapeHtml(str) {
    if (str === null || str === undefined) return "";
    return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

// Preserve line breaks / URLs from raw ServiceNow-style text without
// re-flowing it — shown "as it is" inside the preview sections.
function formatNoteBody(text) {
    const escaped = escapeHtml(text || "").trim();
    if (!escaped) return `<span class="tpv-empty-inline">—</span>`;
    const linked = escaped.replace(
        /(https?:\/\/[^\s<]+)/g,
        '<a href="$1" target="_blank" rel="noopener">$1</a>'
    );
    return linked.replace(/\n/g, "<br>");
}

function openTicketPreview(source, number) {
    const modal = document.getElementById("ticketPreviewModal");
    const body  = document.getElementById("tpvBody");

    document.getElementById("tpvNumber").innerText = number || "";
    const badge = document.getElementById("tpvSourceBadge");
    badge.innerText = source || "";
    badge.className = `tpv-source-badge tpv-source-badge--${(source || "").toLowerCase()}`;

    const linkEl = document.getElementById("tpvExternalLink");
    linkEl.style.visibility = "hidden";
    linkEl.href = "#";

    body.innerHTML = `<div class="tpv-loading">Loading…</div>`;
    modal.classList.add("tpv-visible");

    fetch(`/search/preview?source=${encodeURIComponent(source)}&number=${encodeURIComponent(number)}`)
        .then(r => r.json())
        .then(data => {
            if (data.error) {
                body.innerHTML = `<div class="tpv-error">${escapeHtml(data.error)}</div>`;
                return;
            }
            if (data.url) {
                linkEl.href = data.url;
                linkEl.style.visibility = "visible";
            }
            renderTicketPreview(data);
        })
        .catch(err => {
            body.innerHTML = `<div class="tpv-error">Failed to load preview: ${escapeHtml(err.message || err)}</div>`;
        });
}

function closeTicketPreview() {
    document.getElementById("ticketPreviewModal").classList.remove("tpv-visible");
}

function closeTicketPreviewOutside(event) {
    if (event.target.id === "ticketPreviewModal") closeTicketPreview();
}

function renderNoteThread(entries) {
    if (!entries || !entries.length) {
        return `<div class="tpv-empty">No entries.</div>`;
    }
    return entries.map(e => `
        <div class="tpv-note-card">
            <div class="tpv-note-meta">
                <span class="tpv-note-author">${escapeHtml(e.author) || "Unknown"}</span>
                ${e.timestamp ? `<span class="tpv-note-time">${escapeHtml(e.timestamp)}</span>` : ""}
            </div>
            <div class="tpv-note-text">${formatNoteBody(e.text)}</div>
        </div>
    `).join("");
}

function renderTicketPreview(data) {
    const body = document.getElementById("tpvBody");

    const fields = [
        ["Priority", data.priority],
        ["Status", data.status],
        ["Created By", data.created_by],
        ["Created Date", data.created_date],
        ["Assigned To", data.assigned_to],
        ["Resolved Date", data.resolved_date],
    ];

    const fieldsHtml = fields.map(([label, val]) => `
        <div class="tpv-field">
            <span class="tpv-field-label">${label}</span>
            <span class="tpv-field-value">${escapeHtml(val) || "—"}</span>
        </div>
    `).join("");

    const hasFullDesc = data.full_description && data.full_description.trim();
    const hasResolution = data.resolution_notes && data.resolution_notes.trim();

    body.innerHTML = `
        <div class="tpv-title">${escapeHtml(data.description)}</div>

        <div class="tpv-fields-grid">${fieldsHtml}</div>

        ${hasFullDesc ? `
        <div class="tpv-section">
            <div class="tpv-section-heading">Description</div>
            <div class="tpv-plain-text">${formatNoteBody(data.full_description)}</div>
        </div>` : ""}

        <div class="tpv-section">
            <div class="tpv-section-heading">Resolution Notes</div>
            ${hasResolution
                ? `<div class="tpv-plain-text">${formatNoteBody(data.resolution_notes)}</div>`
                : `<div class="tpv-empty">No resolution notes.</div>`}
        </div>

        ${data.source === "SNOW" ? `
        <div class="tpv-section">
            <div class="tpv-section-heading">Additional Comments <span class="tpv-count-badge">${(data.additional_comments || []).length}</span></div>
            ${renderNoteThread(data.additional_comments)}
        </div>

        <div class="tpv-section">
            <div class="tpv-section-heading">Work Notes <span class="tpv-count-badge">${(data.work_notes || []).length}</span></div>
            ${renderNoteThread(data.work_notes)}
        </div>` : ""}
    `;
}

/* =========================================================
   COMMAND CENTER PREVIEW PARITY
   These later declarations intentionally replace the legacy Search preview.
   Email communication history returned by enrichment is never rendered or exported.
========================================================= */

async function openTicketPreview(source, number) {
    const modal = document.getElementById("ticketPreviewModal");
    const body = document.getElementById("tpvBody");
    document.getElementById("tpvNumber").innerText = number || "";
    document.getElementById("tpvSourceBadge").innerText = source || "";
    modal.dataset.tracker = source === "PTC" ? "ptc_case" : source === "AOM" ? "azure_story" : source === "AZURE" ? "azure_bug" : "incident";
    const link = document.getElementById("tpvExternalLink");
    const attachment = document.getElementById("tpvAttachmentDownload");
    link.hidden = true;
    if (attachment) { attachment.hidden = true; attachment.dataset.number = ""; attachment.disabled = false; }
    body.innerHTML = '<div class="cc-preview-loading">Loading&hellip;</div>';
    modal.classList.add("visible");
    try {
        const response = await fetch(`/search/preview?source=${encodeURIComponent(source)}&number=${encodeURIComponent(number)}`);
        const data = await response.json();
        if (!response.ok || data.error) throw new Error(data.error || `HTTP ${response.status}`);
        try {
            const linkedResponse = await fetch(`/api/search/cross-link-preview?module=search&communication=0&source=${encodeURIComponent(source)}&number=${encodeURIComponent(number)}`);
            if (linkedResponse.ok) {
                const enriched = await linkedResponse.json();
                data.linked_records = enriched.linked_records || [];
                data.incident_report = enriched.incident_report || null;
                data.incident_reports = enriched.incident_reports || (data.incident_report ? [data.incident_report] : []);
            }
        } catch (_) { data.linked_records = []; }
        if (data.url) { link.href = data.url; link.hidden = false; }
        if (attachment && data.attachment_available && data.attachment_download_url) {
            attachment.dataset.number = number;
            attachment.title = `Download evidence package containing ${data.attachment_filename || "incident attachments"} and HTML preview`;
            attachment.hidden = false;
        }
        renderCommandCenterSearchPreview(data);
    } catch (error) {
        body.innerHTML = `<div class="cc-preview-empty">Failed to load preview: ${escapeHtml(error.message || error)}</div>`;
    }
}

async function downloadAttachmentPackage(button) {
    const modal = document.getElementById("ticketPreviewModal");
    const number = button.dataset.number || modal?._searchPreviewPayload?.number || "";
    if (!number || !modal?._searchPreviewPayload) return;
    button.disabled = true;
    updateProcessingStatus("Preparing evidence package", `${number}: attachments and HTML preview`, "processing");
    try {
        const response = await fetch(`/search/attachments/package/${encodeURIComponent(number)}`, {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify(modal._searchPreviewPayload)
        });
        const contentType = response.headers.get("Content-Type") || "";
        if (!response.ok) {
            const error = contentType.includes("json") ? (await response.json()).error : `HTTP ${response.status}`;
            throw new Error(error || `HTTP ${response.status}`);
        }
        const blob = await response.blob();
        const disposition = response.headers.get("Content-Disposition") || "";
        const match = disposition.match(/filename\*?=(?:UTF-8''|\")?([^\";]+)/i);
        const filename = decodeURIComponent((match?.[1] || `${number}_Evidence_Package.zip`).replace(/^\"|\"$/g, ""));
        const anchor = document.createElement("a");
        anchor.href = URL.createObjectURL(blob); anchor.download = filename;
        document.body.appendChild(anchor); anchor.click(); anchor.remove();
        setTimeout(() => URL.revokeObjectURL(anchor.href), 1000);
        updateProcessingStatus("Completed", `${filename} downloaded`, "completed");
    } catch (error) {
        updateProcessingStatus("Evidence package failed", error.message, "failed");
    } finally { button.disabled = false; }
}

function closeTicketPreview() {
    document.getElementById("ticketPreviewModal").classList.remove("visible");
}

function searchPreviewInitials(author) {
    return (String(author || "?").trim().split(/\s+/).slice(0, 2).map(part => part[0]).join("") || "?").toUpperCase();
}

function searchPreviewNotes(entries) {
    return entries.map(entry => `
        <article class="cc-preview-note cc-preview-note-${escapeHtml((entry.kind || "note").toLowerCase().replace(/\s+/g, "-"))}">
            <div class="cc-preview-note-meta"><span class="cc-preview-note-avatar">${escapeHtml(searchPreviewInitials(entry.author))}</span><strong>${escapeHtml(entry.author) || "Unknown"}</strong><span class="cc-preview-note-trailing"><span class="cc-preview-note-kind">${escapeHtml(entry.kind || "Note")}</span>${entry.timestamp ? `<span aria-hidden="true">&bull;</span><time>${escapeHtml(searchPreviewTimestamp(entry.timestamp))}</time>` : ""}</span></div>
            <div class="cc-preview-note-content">${formatNoteBody(entry.text)}</div>
            <button class="cc-preview-note-copy" type="button" data-search-note-copy title="Copy note">&#128203;</button>
        </article>`).join("");
}

function searchPreviewTimestamp(value) {
    const text = String(value || "").trim();
    if (!text || /\b(?:IST|CET|CEST)\b$/i.test(text)) return text;
    const match = text.match(/^(\d{1,2})-([A-Za-z]{3})-(\d{4})/);
    if (!match) return `${text} CET/CEST`;
    const month = {jan:0, feb:1, mar:2, apr:3, may:4, jun:5, jul:6, aug:7, sep:8, oct:9, nov:10, dec:11}[match[2].toLowerCase()];
    const date = new Date(Date.UTC(Number(match[3]), month, Number(match[1])));
    const lastSunday = targetMonth => {
        const end = new Date(Date.UTC(date.getUTCFullYear(), targetMonth + 1, 0));
        return end.getUTCDate() - end.getUTCDay();
    };
    const day = date.getUTCDate();
    const summer = month > 2 && month < 9 || (month === 2 && day >= lastSunday(2)) || (month === 9 && day < lastSunday(9));
    return `${text} ${summer ? "CEST" : "CET"}`;
}

function searchPreviewLinked(records) {
    return records.length ? `
        <div class="cc-preview-linked-field">
            <span>Linked records</span>
            <div class="cc-preview-linked-list">${records.map(record => { const isAzureUserStory = /user story/i.test(record.type || ""); return `<div class="cc-preview-linked-row">
                <div class="cc-preview-linked-record" role="link" tabindex="0" data-search-linked-url="${escapeHtml(record.url || "#")}" aria-label="Open ${escapeHtml(record.number)}">
                    <span class="cc-preview-linked-type">${escapeHtml(isAzureUserStory ? "AZ US" : record.type)}</span>
                    <span class="cc-preview-linked-identity${isAzureUserStory ? " cc-preview-linked-identity-azure" : ""}"><span class="cc-preview-linked-number"><strong>${escapeHtml(record.number)}</strong>${/^INC\d+$/i.test(record.number || "") ? `<a class="cc-preview-archive-retry" href="https://volvoitsm.service-now.com/now/nav/ui/classic/params/target/ar_incident.do%3Fsysparm_query%3Dnumber%3D${encodeURIComponent(record.number)}" target="_blank" rel="noopener noreferrer" title="Open archived incident" aria-label="Open archived incident"><span class="common-archive-icon" aria-hidden="true"></span></a>` : ""}</span>${isAzureUserStory ? searchPreviewEnvironmentBadge(record.environment, true) : ""}</span>
                    <span class="cc-preview-linked-status" data-status="${escapeHtml(String(record.status || "").toLowerCase())}">${escapeHtml(record.status || "Not available")}</span>
                    <span class="cc-preview-linked-subject" title="${escapeHtml(record.subject || "")}">${escapeHtml(record.subject || "—")}</span>
                </div></div>`; }).join("")}</div>
        </div>` : "";
}

function searchPreviewEnvironmentBadge(environment, hideWhenEmpty = false) {
    const label = String(environment || "").trim();
    const rawKey = label.replace(/[^A-Za-z0-9]+/g, "").toUpperCase();
    const key = rawKey === "DEV" ? "DEVA" : rawKey;
    const emptyClass = !label && hideWhenEmpty ? " cc-preview-env-badge-empty" : "";
    const hidden = !label && hideWhenEmpty ? ' aria-hidden="true"' : "";
    return `<span class="cc-preview-env-badge${emptyClass}" data-environment="${escapeHtml(key)}"${hidden}>${escapeHtml(key || "—")}</span>`;
}

function searchPreviewWindchill(references) {
    if (!references.length) return "";
    const dcns = references.filter(ref => ref.type === "dcn");
    const parts = references.filter(ref => ref.type === "part");
    const copyAttr = ref => ref.number
        ? ` data-copy-number="${escapeHtml(String(ref.number))}" title="Click to copy and open in Windchill"`
        : "";
    return `<div class="cc-preview-linked-field"><span>Windchill References</span><div class="cc-preview-reference-table" data-windchill-references><div class="cc-preview-reference-row cc-preview-reference-head"><span>DCN Number</span><span>Environment</span><span>Part Number</span><span>Environment</span></div>${Array.from({length: Math.max(dcns.length, parts.length)}, (_, index) => { const dcn = dcns[index] || {}; const part = parts[index] || {}; return `<div class="cc-preview-reference-row"><a class="cc-preview-reference-number-dcn" href="${escapeHtml(dcn.url || "#")}" target="_blank"${copyAttr(dcn)}>${escapeHtml(dcn.number || "—")}</a>${searchPreviewEnvironmentBadge(dcn.environment)}<a class="cc-preview-reference-number-part" href="${escapeHtml(part.url || "#")}" target="_blank"${copyAttr(part)}>${escapeHtml(part.number || "—")}</a>${searchPreviewEnvironmentBadge(part.environment)}</div>`; }).join("")}</div></div>`;
}

function searchPreviewSection(title, content, count = null) {
    return `<section class="cc-section-collapsed"><h3 class="cc-collapsible-heading"><span>${escapeHtml(title)}${count === null ? "" : ` (${count})`}</span><button type="button" class="cc-section-toggle" aria-expanded="false" title="Show section">&#9660;</button></h3><div class="cc-preview-section-scroll">${content}</div></section>`;
}

function searchPreviewReportDate(value) {
    const text = String(value || "").trim();
    if (!text) return "";
    let match = /^(\d{4})-(\d{2})-(\d{2})/.exec(text);
    if (match) return `${match[3]}-${["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][Number(match[2]) - 1]}-${match[1]}`;
    match = /^(\d{1,2})-([A-Za-z]{3})-(\d{4})/.exec(text);
    return match ? `${String(match[1]).padStart(2, "0")}-${match[2][0].toUpperCase()}${match[2].slice(1).toLowerCase()}-${match[3]}` : text;
}

function renderCommandCenterSearchPreview(data) {
    const modal = document.getElementById("ticketPreviewModal");
    const report = data.incident_report || null;
    const linked = data.linked_records || [];
    const windchill = report?.windchill_references || [];
    const dcnRefs = windchill.filter(ref => ref.type === "dcn");
    const partRefs = windchill.filter(ref => ref.type === "part");
    const windchillExportItems = Array.from({length: Math.max(dcnRefs.length, partRefs.length)}, (_, index) => ({
        dcn_number: dcnRefs[index]?.number || "", dcn_environment: dcnRefs[index]?.environment || "", dcn_url: dcnRefs[index]?.url || "",
        part_number: partRefs[index]?.number || "", part_environment: partRefs[index]?.environment || "", part_url: partRefs[index]?.url || ""
    }));
    const primaryLinkedIncident = linked.filter(record => /incident|snow/i.test(String(record.type || "")) || /^INC\d+$/i.test(String(record.number || ""))).sort((left, right) => Number(String(right.number || "").replace(/\D/g, "")) - Number(String(left.number || "").replace(/\D/g, "")))[0];
    const incidentStatus = String(primaryLinkedIncident?.status || report?.status || data.status || "").trim().toLowerCase();
    const resolvedDate = ["on hold", "onhold", "new", "in progress", "in-progress"].includes(incidentStatus) ? "" : (report?.resolved_date || data.resolved_date);
    const fields = [["Priority", report?.priority || data.priority], ["Status", report?.status || data.status], ["Created By", report?.created_by || data.created_by], ["Created Date", searchPreviewReportDate(report?.created_date || data.created_date)], ["Assigned To", report?.assigned_to || data.assigned_to], ["Resolved Date", searchPreviewReportDate(resolvedDate)]];
    const description = report?.description || data.full_description || "";
    const comments = (report?.additional_comments?.length ? report.additional_comments : data.additional_comments) || [];
    const workNotes = (report?.work_notes?.length ? report.work_notes : data.work_notes) || [];
    const resolution = report?.resolution_notes || data.resolution_notes;
    const activity = [...(resolution ? [{kind: "Resolution note", author: data.resolved_by || report?.assigned_to || data.assigned_to, timestamp: report?.resolved_date || data.resolved_date, text: resolution}] : []), ...comments.map(item => ({...item, kind: "Additional comment"})), ...workNotes.map(item => ({...item, kind: "Work note"}))].sort((a, b) => (Date.parse(b.timestamp || "") || 0) - (Date.parse(a.timestamp || "") || 0));
    const incidentReports = data.incident_reports || (report ? [report] : []);
    const rcaSections = incidentReports.filter(item => /resolved|closed/.test(String(item.status || "").toLowerCase())).map(item => ({number: item.number, createdDate: searchPreviewReportDate(item.created_date), resolvedDate: searchPreviewReportDate(item.resolved_date), rows: [["Problem Statement", item.problem], ["Root Cause", item.analysis], ["Resolution", item.resolution]].filter(([, value]) => value)})).filter(item => item.rows.length);
    document.getElementById("tpvBody").innerHTML = `<div class="cc-preview-title">${escapeHtml(report?.short_description || data.description || "Details")}</div><h3 class="cc-preview-info-heading cc-collapsible-heading"><span>Information</span><button type="button" class="cc-section-toggle" aria-expanded="true" title="Hide information">&#9650;</button></h3><div class="cc-preview-fields" data-collapse-content="info">${fields.map(([label, value]) => `<div><span>${label}</span><strong>${label === "Resolved Date" && !value ? "" : escapeHtml(value) || "—"}</strong></div>`).join("")}${searchPreviewLinked(linked)}${searchPreviewWindchill(windchill)}</div>${description ? searchPreviewSection("Description", `<div class="cc-preview-text">${formatNoteBody(description)}</div>`) : ""}${rcaSections.map(item => searchPreviewSection(`RCA — ${item.number || "Incident"} — Created Date: ${item.createdDate || "-"} — Resolved Date: ${item.resolvedDate || "-"}`, `<div class="cc-preview-text">${item.rows.map(([label, value]) => `<div class="cc-preview-rca-row"><strong>${label}</strong><div>${formatNoteBody(value)}</div></div>`).join("")}</div>`)).join("")}${activity.length ? searchPreviewSection("Incident Activity", searchPreviewNotes(activity), activity.length) : ""}`;
    modal._searchPreviewPayload = {source: data.source, number: data.number, title: report?.short_description || data.description || "Preview", record_url: data.url || "", accent: "0f6cbd", fields: fields.map(([label, value]) => ({label, value: value || "—"})), blocks: [...(linked.length ? [{kind: "links", heading: "Linked Records", items: linked}] : []), ...(windchillExportItems.length ? [{kind: "windchill_references", heading: "Windchill References", items: windchillExportItems}] : []), ...(description ? [{kind: "text", heading: "Description", text: description}] : []), ...(activity.length ? [{kind: "cards", heading: "Incident Activity", items: activity.map(item => ({...item, tags: [item.kind], state: item.kind === "Work note" ? "work-note" : "comment"}))}] : [])], incident_report: report, incident_reports: incidentReports};
}

function focusSearchPreviewSection(heading) {
    const body = heading?.closest(".cc-preview-body");
    if (!body) return;
    if (heading.classList.contains("cc-preview-info-heading")) {
        body.scrollTop = 0;
        body.querySelector(':scope > .cc-preview-fields[data-collapse-content="info"]')?.scrollTo({top: 0});
        return;
    }
    window.requestAnimationFrame(() => {
        const bodyTop = body.getBoundingClientRect().top;
        const headingTop = heading.getBoundingClientRect().top;
        body.scrollTo({top: body.scrollTop + headingTop - bodyTop, behavior: "smooth"});
    });
}

function collapseOtherSearchPreviewSections(body, activeHeading) {
    const fields = body?.querySelector(':scope > .cc-preview-fields[data-collapse-content="info"]');
    const infoHeading = fields?.previousElementSibling;
    if (fields && infoHeading !== activeHeading) {
        fields.hidden = true;
        const infoToggle = infoHeading?.querySelector(".cc-section-toggle");
        infoToggle?.setAttribute("aria-expanded", "false");
        if (infoToggle) { infoToggle.innerHTML = "&#9660;"; infoToggle.title = "Show information"; }
    }
    body?.querySelectorAll(":scope > section").forEach(section => {
        const heading = section.querySelector(":scope > h3");
        if (heading === activeHeading) return;
        section.classList.add("cc-section-collapsed");
        const toggle = heading?.querySelector(".cc-section-toggle");
        toggle?.setAttribute("aria-expanded", "false");
        if (toggle) { toggle.innerHTML = "&#9660;"; toggle.title = "Show section"; }
    });
}

document.addEventListener("click", async event => {
    const windchillReference = event.target.closest("#ticketPreviewModal [data-copy-number]");
    if (windchillReference && window.WcBadges) {
        WcBadges.copyToClipboard(windchillReference.dataset.copyNumber || "");
    }
    const linkedRecord = event.target.closest("#ticketPreviewModal [data-search-linked-url]");
    if (linkedRecord && !event.target.closest(".cc-preview-archive-retry")) {
        window.open(linkedRecord.dataset.searchLinkedUrl, "_blank", "noopener,noreferrer");
    }
    const toggle = event.target.closest("#ticketPreviewModal .cc-section-toggle");
    if (toggle) {
        const heading = toggle.closest(".cc-collapsible-heading");
        const section = heading?.closest("section");
        if (section) {
            const collapsed = section.classList.toggle("cc-section-collapsed");
            if (!collapsed) collapseOtherSearchPreviewSections(heading.closest(".cc-preview-body"), heading);
            toggle.setAttribute("aria-expanded", String(!collapsed));
            toggle.innerHTML = collapsed ? "&#9660;" : "&#9650;";
            toggle.title = collapsed ? "Show section" : "Hide section";
            if (!collapsed) focusSearchPreviewSection(heading);
        } else {
            const body = heading?.closest(".cc-preview-body");
            const fields = body?.querySelector(':scope > .cc-preview-fields[data-collapse-content="info"]');
            if (fields) {
                fields.hidden = !fields.hidden;
                if (!fields.hidden) collapseOtherSearchPreviewSections(body, heading);
                toggle.setAttribute("aria-expanded", String(!fields.hidden));
                toggle.innerHTML = fields.hidden ? "&#9660;" : "&#9650;";
                toggle.title = fields.hidden ? "Show information" : "Hide information";
                if (!fields.hidden) focusSearchPreviewSection(heading);
            }
        }
    }
    const copy = event.target.closest("#ticketPreviewModal [data-search-note-copy]");
    if (copy) { const text = copy.closest(".cc-preview-note")?.querySelector(".cc-preview-note-content")?.innerText || ""; if (text) await navigator.clipboard.writeText(text); copy.title = "Copied"; setTimeout(() => { copy.title = "Copy note"; }, 1200); }
    const exportButton = event.target.closest("#ticketPreviewModal [data-search-preview-export]");
    if (exportButton) exportSearchPreview(exportButton);
});

document.addEventListener("keydown", event => {
    const linkedRecord = event.target.closest("#ticketPreviewModal [data-search-linked-url]");
    if (linkedRecord && (event.key === "Enter" || event.key === " ")) {
        event.preventDefault();
        window.open(linkedRecord.dataset.searchLinkedUrl, "_blank", "noopener,noreferrer");
    }
});

async function exportSearchPreview(button) {
    const modal = document.getElementById("ticketPreviewModal"); const format = button.dataset.searchPreviewExport;
    if (!modal._searchPreviewPayload) return; button.disabled = true;
    try {
        const payload = {...modal._searchPreviewPayload, export_sections: window.getCrossLinkExportSections?.() || {}};
        const response = await fetch(`/api/search/preview-export/${format}?module=search`, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)});
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const blob = await response.blob(); const disposition = response.headers.get("Content-Disposition") || ""; const filename = disposition.match(/filename\*?=(?:UTF-8''|\")?([^\";]+)/i)?.[1] || `search-preview.${format}`; const anchor = document.createElement("a"); anchor.href = URL.createObjectURL(blob); anchor.download = decodeURIComponent(filename.replace(/^\"|\"$/g, "")); document.body.appendChild(anchor); anchor.click(); anchor.remove(); setTimeout(() => URL.revokeObjectURL(anchor.href), 1000);
    } catch (_) { button.title = "Export failed"; } finally { button.disabled = false; }
}

document.addEventListener("keydown", event => {
    if (event.key === "Escape" && document.getElementById("ticketPreviewModal")?.classList.contains("visible")) closeTicketPreview();
});
