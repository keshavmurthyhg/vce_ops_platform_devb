/* Optional Windchill Monitoring dashboard Page 2.
 * No Page 1 behavior belongs here; removing this asset disables the feature UI.
 */
(function () {
    "use strict";

    const html = (value) => String(value == null ? "" : value).replace(/[&<>"']/g, (char) => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    })[char]);
    const rowsOrEmpty = (rows, cells) => rows.length ? rows : [{__empty: true, cells}];
    const windchillLink = (value, className = "") => {
        const text = String(value == null ? "" : value);
        if (!text || text === "â€”" || text === "-" || text === "N/A") return html(text);
        return `<span class="wc-open-link${className ? ` ${className}` : ""}" data-windchill-number="${html(text)}" title="${html(text)} - click to open in Windchill" onclick="wmOpenInWindchill(this.dataset.windchillNumber)">${html(text)}</span>`;
    };
    const rowTime = (rows) => typeof latestRunTime === "function"
        ? latestRunTime(rows, ["captured_at", "capture_timestamp", "last_modified", "start_date"])
        : "";
    const stampTime = (value) => value && typeof latestRunTime === "function"
        ? latestRunTime([{captured_at: value}], ["captured_at"])
        : "";
    const page2FooterEpochs = new Map();
    const latestRawTime = (rows) => {
        let latest = "";
        const fields = ["captured_at", "capture_timestamp", "last_modified", "start_date"];
        (rows || []).forEach((row) => fields.some((field) => {
            const value = String(row?.[field] || "").trim();
            if (!value) return false;
            if (!latest || value > latest) latest = value;
            return true;
        }));
        return latest;
    };
    function setPage2FooterTime(id, raw, formattedFallback = "") {
        const parsed = typeof _parseWmTimestamp === "function" ? _parseWmTimestamp(raw) : null;
        const epoch = parsed?.getTime();
        if (Number.isFinite(epoch)) {
            const current = page2FooterEpochs.get(id);
            if (Number.isFinite(current) && epoch < current) return;
            page2FooterEpochs.set(id, epoch);
        }
        const formatted = (raw ? stampTime(raw) : "") || formattedFallback;
        if (formatted) setFooterTime(id, formatted);
    }

    function formatChangeStamp(value) {
        if (window.DashboardUI) return window.DashboardUI.formatDateTime(value);
        const match = String(value || "").match(/^(\d{4})-(\d{2})-(\d{2})\s+(\d{2}):(\d{2})(?::\d{2})?\s*(\S+)?/);
        if (!match) return String(value || "—");
        const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
        return `${match[3]}-${months[Number(match[2]) - 1]}-${match[1]} · ${match[4]}:${match[5]} CET`;
    }

    function formatChangeDate(value) {
        if (window.DashboardUI) return window.DashboardUI.formatDateTime(value);
        const match = String(value || "").match(/^(\d{4})-(\d{2})-(\d{2})/);
        if (!match) return String(value || "-");
        const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
        return `${match[3]}-${months[Number(match[2]) - 1]}-${match[1]}`;
    }

    let dashboardPage = 0;
    let onrRowsWithGaps = [];
    let onrGapFilter = null;
    const page2Source = {changeReport: [], pendingEsi: []};
    const esiTableRange = {changeReport: "all", pendingEsi: "all"};
    const page2Meta = {changeReport: {}, pendingEsi: {}};
    let page2Filter = {preset: "all", from: "", to: "", distributionTarget: ""};

    function localIsoDate(date) {
        const offset = date.getTimezoneOffset() * 60000;
        return new Date(date.getTime() - offset).toISOString().slice(0, 10);
    }

    function presetBounds(preset) {
        const today = new Date();
        today.setHours(0, 0, 0, 0);
        const from = new Date(today);
        const to = new Date(today);
        if (preset === "all") return {from: "", to: ""};
        if (preset === "yesterday") { from.setDate(from.getDate() - 1); to.setDate(to.getDate() - 1); }
        if (preset === "last_7_days") from.setDate(from.getDate() - 6);
        if (preset === "last_30_days") from.setDate(from.getDate() - 29);
        if (preset === "this_month") from.setDate(1);
        return {from: localIsoDate(from), to: localIsoDate(to)};
    }

    function readPage2Filter() {
        const preset = document.getElementById("wmPage2DatePreset")?.value || "all";
        const bounds = preset === "custom" ? {
            from: document.getElementById("wmPage2DateFrom")?.value || "",
            to: document.getElementById("wmPage2DateTo")?.value || "",
        } : presetBounds(preset);
        return {
            preset,
            ...bounds,
            distributionTarget: document.getElementById("wmPage2DistributionTarget")?.value || "",
        };
    }

    function filterPage2Rows(rows) {
        const from = page2Filter.from ? new Date(`${page2Filter.from}T00:00:00`) : null;
        const to = page2Filter.to ? new Date(`${page2Filter.to}T23:59:59.999`) : null;
        return (rows || []).filter((row) => {
            const created = parseDate(row.start_date);
            if (from && (!created || created < from)) return false;
            if (to && (!created || created > to)) return false;
            return !page2Filter.distributionTarget
                || String(row.distribution_target || "").trim() === page2Filter.distributionTarget;
        });
    }

    function filterEsiTableRange(rows, range) {
        if (range === "all") return rows || [];
        const cutoff = new Date();
        cutoff.setHours(0, 0, 0, 0);
        cutoff.setDate(cutoff.getDate() - (Number(range) - 1));
        return (rows || []).filter((row) => {
            const date = parseDate(row.start_date);
            return date && date >= cutoff;
        });
    }

    function renderEsiRangeChips(kind, rows) {
        const bar = document.getElementById(kind === "changeReport" ? "changeReportKpiBar" : "distTargetKpiBar");
        if (!bar) return;
        const choices = [["all", "All"], ["1", "1 Day"], ["7", "7 Days"], ["30", "30 Days"]];
        const colors = {all:["#475569","#64748b"], "1":["#0ea5e9","#0ea5e9"], "7":["#8b5cf6","#8b5cf6"], "30":["#16a34a","#16a34a"]};
        bar.innerHTML = choices.map(([value, label]) => {
            const count = filterEsiTableRange(rows, value).length;
            const active = esiTableRange[kind] === value ? " active" : "";
            const [color, border] = colors[value];
            return `<button type="button" class="ops-kpi-chip esi-range-chip${active}" data-range="${value}" style="color:${color};border-color:${border};" title="Show ${html(label.toLowerCase())} of table history"><span class="ops-kpi-chip-val">${count}</span><span class="ops-kpi-chip-lbl">${html(label)}</span></button>`;
        }).join("");
        bar.querySelectorAll(".esi-range-chip").forEach((chip) => chip.addEventListener("click", () => {
            esiTableRange[kind] = chip.dataset.range;
            applyPage2Filters();
        }));
    }

    function refreshDistributionTargets() {
        const select = document.getElementById("wmPage2DistributionTarget");
        if (!select) return;
        const selected = page2Filter.distributionTarget || select.value;
        const targets = [...new Set([...page2Source.changeReport, ...page2Source.pendingEsi]
            .map((row) => String(row.distribution_target || "").trim()).filter(Boolean))]
            .sort((a, b) => a.localeCompare(b));
        select.innerHTML = '<option value="">All distribution targets</option>'
            + targets.map((target) => `<option value="${html(target)}">${html(target)}</option>`).join("");
        if (targets.includes(selected)) select.value = selected;
    }

    function applyPage2Filters() {
        page2Filter = readPage2Filter();
        const failedHistory = filterPage2Rows(page2Source.changeReport);
        const pendingHistory = filterPage2Rows(page2Source.pendingEsi);
        const failed = filterEsiTableRange(failedHistory, esiTableRange.changeReport);
        const pending = filterEsiTableRange(pendingHistory, esiTableRange.pendingEsi);
        renderChangeReport(failed, failed.length, page2Meta.changeReport, page2Meta.changeReport.change_report_current);
        renderPendingEsiTransactions(pending, pending.length, page2Meta.pendingEsi, page2Meta.pendingEsi.pending_esi_transactions_current);
        renderEsiRangeChips("changeReport", failedHistory);
        renderEsiRangeChips("pendingEsi", pendingHistory);
        const active = page2Filter.preset !== "all" || !!page2Filter.distributionTarget;
        document.getElementById("railPage2Filter")?.classList.toggle("wm-filter-active", active);
        const summary = document.getElementById("wmPage2FilterSummary");
        if (summary) summary.textContent = active
            ? `Showing ${failed.length} failed and ${pending.length} pending row${pending.length === 1 ? "" : "s"}.`
            : "Showing all Page 2 records.";
    }

    function setPage2DatePreset(preset) {
        const custom = preset === "custom";
        document.getElementById("wmPage2CustomDates")?.classList.toggle("is-visible", custom);
        if (!custom) {
            const bounds = presetBounds(preset);
            const from = document.getElementById("wmPage2DateFrom");
            const to = document.getElementById("wmPage2DateTo");
            if (from) from.value = bounds.from;
            if (to) to.value = bounds.to;
        }
        applyPage2Filters();
    }

    function clearPage2Filters() {
        const preset = document.getElementById("wmPage2DatePreset");
        const target = document.getElementById("wmPage2DistributionTarget");
        if (preset) preset.value = "all";
        if (target) target.value = "";
        document.getElementById("wmPage2CustomDates")?.classList.remove("is-visible");
        applyPage2Filters();
    }

    function renderTabPage(pageIndex) {
        dashboardPage = pageIndex === 1 ? 1 : 0;
        document.querySelectorAll(".wm-tab[data-dashboard-page]").forEach((tab) => {
            tab.classList.toggle("wm-tab-page-visible", Number(tab.dataset.dashboardPage) === dashboardPage);
        });
    }

    function slideDashTo(pageIndex) {
        const track = document.getElementById("dashTrack");
        if (!track) return;
        const index = pageIndex === 1 ? 1 : 0;
        renderTabPage(index);
        track.classList.toggle("wm-dash-at-1", index === 1);
        document.getElementById("dashArrowL")?.classList.toggle("wm-dash-arrow-hidden", index === 0);
        document.getElementById("dashArrowR")?.classList.toggle("wm-dash-arrow-hidden", index === 1);
        document.getElementById("dashDot0")?.classList.toggle("active", index === 0);
        document.getElementById("dashDot1")?.classList.toggle("active", index === 1);
    }

    function syncSection(button) {
        if (!button) return;
        // The shared Dashboard button has no page marker.  When returning
        // from a Page 2 card/table, keep the carousel on the page the user
        // came from instead of implicitly treating the missing marker as 0.
        if (button.id === "dashboardToolbarBtn") {
            slideDashTo(dashboardPage);
            return;
        }
        slideDashTo(button.dataset.dashboardPage === "1" ? 1 : 0);
    }

    function renderChangeReport(rows, gridCount, meta, cardRows) {
        rows = rows || [];
        const fields = ["dcn_number", "part_number", "name", "state", "description", "distribution_target", "status", "start_date", "reason"];
        const sortedRows = groupedEsiRowsLatestFirst(rows);
        const defaultRangeDays = Number(meta?.date_range_days ?? meta?.change_report_date_range_days) || 1;
        const rangeDays = wmDashboardEffectiveDays("change_report", "kpi_days", defaultRangeDays);
        // The result grid also counts child Transaction rows.  This KPI is
        // specifically the number of failed ESI Transaction/DCN cards.
        const manualRange = wmPrefs?.dashboard_data_ranges?.change_report?.mode === "manual";
        const dashboardRows = manualRange ? page2Source.changeReport : (cardRows || rows);
        const kpiRows = wmDashboardRangeRows(dashboardRows, "kpi_days", "change_report");
        const currentMiniRows = wmDashboardRangeRows(dashboardRows, "mini_card_days", "change_report");
        // Current-run rows drive which DCNs appear, but a preliminary scraper
        // snapshot can briefly contain blank reasons. Include matching history
        // rows as enrichment candidates so an already-captured reason is not
        // hidden by "Failure reason unavailable".
        const currentDcns = new Set(currentMiniRows.map((row) => row.dcn_number).filter(Boolean));
        const reasonHistoryRows = wmDashboardRangeRows(rows, "mini_card_days", "change_report")
            .filter((row) => currentDcns.has(row.dcn_number));
        const miniSourceRows = [...currentMiniRows, ...reasonHistoryRows];
        const dcnCount = new Set(kpiRows.map((row) => row.dcn_number).filter(Boolean)).size;
        setEl("kpiChangeReport", dcnCount);
        setEl("kpiChangeReportSub", rangeDays > 0
            ? `${dcnCount} failed DCN${dcnCount === 1 ? "" : "s"} found in the last ${rangeDays} day${rangeDays === 1 ? "" : "s"}`
            : `${dcnCount} failed DCN${dcnCount === 1 ? "" : "s"} found in all available data`);
        const body = document.getElementById("changeReportBody");
        if (body) body.innerHTML = rowsOrEmpty(sortedRows, fields.length).map((row) => row.__empty
            ? `<tr><td colspan="${fields.length}" class="wm-empty-msg">No Failed ESI Transaction records found.</td></tr>`
            : `<tr>${fields.map((field) => {
                const value = field === "start_date" ? formatChangeDate(row[field]) : row[field];
                const content = field === "dcn_number" || field === "part_number"
                    ? windchillLink(value)
                    : html(value);
                return `<td${field === "reason" ? ` title="${html(row[field])}"` : ""}>${content}</td>`;
            }).join("")}</tr>`).join("");
        const card = document.getElementById("dashChangeReportContainer");
        const groups = new Map();
        groupedEsiRowsLatestFirst(miniSourceRows).forEach((row) => {
            const dcn = row.dcn_number || "—";
            if (!groups.has(dcn)) groups.set(dcn, []);
            groups.get(dcn).push(row);
        });
        const miniRows = [...groups.entries()].map(([dcn, group]) => {
            const reasonRow = group.find((row) => String(row.reason || "").trim()) || group[0] || {};
            const targetRow = group.find((row) => String(row.distribution_target || "").trim()) || reasonRow;
            const dateRow = group.find((row) => String(row.start_date || "").trim()) || reasonRow;
            const stateRow = group.find((row) => String(row.dcn_state || "").trim())
                || group.find((row) => String(row.description || "").trim().toLowerCase() === "released object") || reasonRow;
            return {
                dcn_number: dcn,
                distribution_target: targetRow.distribution_target || "Unknown",
                start_date: dateRow.start_date || "",
                status: reasonRow.status || "Failed",
                dcn_state: stateRow.dcn_state || stateRow.state || "Unknown",
                reason: reasonRow.reason || "Failure reason unavailable",
            };
        }).sort(compareLatestFirst);
        if (card) card.innerHTML = miniRows.length
            ? miniRows.slice(0, 7).map((row) => `<div class="change-failure-item">
                <div class="change-failure-head esi-summary-head"><strong>${windchillLink(row.dcn_number)}</strong><span class="dcn-state-badge ${stateBadgeClass(row.dcn_state)}">${html(row.dcn_state)}</span><span class="change-target-badge" title="${html(row.distribution_target)}">${html(row.distribution_target)}</span><span class="change-failure-date">${html(formatChangeDate(row.start_date))}</span></div>
                <div class="change-failure-detail"><span class="change-status-badge">${html(row.status)}</span><span class="change-failure-reason" title="${html(row.reason)}">${html(row.reason)}</span></div>
            </div>`).join("")
            : '<div class="wm-empty-msg">No Failed ESI Transaction records found.</div>';
    }

    function renderPendingEsiTransactions(rows, gridCount, meta, cardRows) {
        rows = rows || [];
        const fields = ["dcn_number", "part_number", "name", "state", "description", "action_taken", "distribution_target", "status", "start_date", "reason"];
        const sortedRows = groupedEsiRowsLatestFirst(rows);
        const defaultRangeDays = Number(meta?.date_range_days ?? meta?.pending_esi_date_range_days) || 1;
        const rangeDays = wmDashboardEffectiveDays("distribution_targets", "kpi_days", defaultRangeDays);
        const manualRange = wmPrefs?.dashboard_data_ranges?.distribution_targets?.mode === "manual";
        const dashboardRows = manualRange ? page2Source.pendingEsi : (cardRows || sortedRows);
        const kpiRows = wmDashboardRangeRows(dashboardRows, "kpi_days", "distribution_targets");
        const miniSourceRows = wmDashboardRangeRows(dashboardRows, "mini_card_days", "distribution_targets");
        const pendingCount = new Set(kpiRows.map((row) => row.dcn_number || row.part_number).filter(Boolean)).size;
        setEl("kpiDistTarget", pendingCount);
        setEl("kpiDistTargetSub", rangeDays > 0
            ? `${pendingCount} pending DCN${pendingCount === 1 ? "" : "s"} found in the last ${rangeDays} day${rangeDays === 1 ? "" : "s"}`
            : `${pendingCount} pending DCN${pendingCount === 1 ? "" : "s"} found in all available data`);
        const body = document.getElementById("distributionTargetBody");
        if (body) body.innerHTML = rowsOrEmpty(sortedRows, fields.length).map((row) => row.__empty
            ? `<tr><td colspan="${fields.length}" class="wm-empty-msg">No pending ESI transactions found.</td></tr>`
            : `<tr>${fields.map((field) => {
                const content = field === "dcn_number" || field === "part_number"
                    ? windchillLink(row[field])
                    : html(row[field]);
                return `<td${field === "reason" ? ` title="${html(row[field])}"` : ""}>${content}</td>`;
            }).join("")}</tr>`).join("");
        const card = document.getElementById("dashDistTargetContainer");
        const groups = new Map();
        groupedEsiRowsLatestFirst(miniSourceRows).forEach((row) => {
            const dcn = row.dcn_number || row.part_number || "—";
            if (!groups.has(dcn)) groups.set(dcn, []);
            groups.get(dcn).push(row);
        });
        const miniRows = [...groups.entries()].map(([dcn, group]) => {
            const detailRow = group.find((row) => String(row.reason || row.description || row.name || "").trim()) || group[0] || {};
            const targetRow = group.find((row) => String(row.distribution_target || "").trim()) || detailRow;
            const dateRow = group.find((row) => String(row.start_date || "").trim()) || detailRow;
            const stateRow = group.find((row) => String(row.dcn_state || "").trim())
                || group.find((row) => String(row.description || "").trim().toLowerCase() === "released object") || detailRow;
            return {
                dcn_number: dcn,
                distribution_target: targetRow.distribution_target || "Unknown",
                start_date: dateRow.start_date || "",
                status: detailRow.status || "Pending",
                dcn_state: stateRow.dcn_state || stateRow.state || "Unknown",
                detail: detailRow.reason || detailRow.description || detailRow.name || "Awaiting ESI processing",
            };
        }).sort(compareLatestFirst);
        if (card) card.innerHTML = miniRows.length
            ? miniRows.slice(0, 7).map((row) => `<div class="change-failure-item pending-esi-item">
                <div class="change-failure-head esi-summary-head"><strong>${windchillLink(row.dcn_number)}</strong><span class="dcn-state-badge ${stateBadgeClass(row.dcn_state)}">${html(row.dcn_state)}</span><span class="change-target-badge" title="${html(row.distribution_target)}">${html(row.distribution_target)}</span><span class="change-failure-date">${html(formatChangeStamp(row.start_date))}</span></div>
                <div class="change-failure-detail"><span class="change-status-badge ${transactionStatusClass(row.status)}">${html(row.status)}</span><span class="change-failure-reason" title="${html(row.detail)}">${html(row.detail)}</span></div>
            </div>`).join("")
            : `<div class="wm-empty-msg">${rangeDays > 0 ? `No pending ESI transactions found in the last ${rangeDays} day${rangeDays === 1 ? "" : "s"}.` : "No pending ESI transactions found in available history."}</div>`;
    }

    function parseDate(value) {
        const parsed = new Date(String(value || "").replace(/ CEST| CET| UTC/g, ""));
        return isNaN(parsed.getTime()) ? null : parsed;
    }

    function compareLatestFirst(a, b) {
        const aTime = parseDate(a?.start_date)?.getTime() ?? -Infinity;
        const bTime = parseDate(b?.start_date)?.getTime() ?? -Infinity;
        if (aTime !== bTime) return bTime - aTime;
        return String(b?.dcn_number || "").localeCompare(String(a?.dcn_number || ""), undefined, {numeric: true});
    }

    function groupedEsiRowsLatestFirst(rows) {
        // Sort whole DCN blocks by their newest timestamp.  Never sort the
        // individual rows inside a block: the collector deliberately emits
        // the DCN summary followed by its related part/transaction rows.
        const groups = new Map();
        (rows || []).forEach((row, index) => {
            const key = String(row?.dcn_number || row?.part_number || `__row_${index}`);
            if (!groups.has(key)) groups.set(key, {key, rows: [], latest: -Infinity, index});
            const group = groups.get(key);
            group.rows.push(row);
            const timestamp = parseDate(row?.start_date)?.getTime() ?? -Infinity;
            if (timestamp > group.latest) group.latest = timestamp;
        });
        return [...groups.values()]
            .sort((left, right) => (right.latest - left.latest)
                || String(right.key).localeCompare(String(left.key), undefined, {numeric: true})
                || left.index - right.index)
            .flatMap((group) => group.rows);
    }

    function stateBadgeClass(value) {
        const state = String(value || "").trim().toLowerCase();
        if (state === "released") return "state-released";
        if (state === "resolved") return "state-resolved";
        return "state-other";
    }

    function transactionStatusClass(value) {
        const status = String(value || "").trim().toLowerCase();
        if (status === "failed") return "txn-status-failed";
        if (status === "pending") return "txn-status-pending";
        return "txn-status-other";
    }

    function formatOnrStamp(value) {
        const match = String(value || "").match(/^(\d{4})-(\d{2})-(\d{2})\s+(\d{2}):(\d{2})/);
        if (!match) return {date: String(value || "—"), time: "—"};
        const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
        const zone = match[6] || "CET";
        return {date: `${match[3]}-${months[Number(match[2]) - 1]}-${match[1]}`, time: `${match[4]}:${match[5]} ${zone}`};
    }

    function renderOnrGapCard(gaps, rows, lookbackDays) {
        const card = document.getElementById("dashOnrCacheContainer");
        if (!card) return;
        if (!gaps.length) {
            card.innerHTML = rows.length
                ? `<div class="wm-empty-msg">No weekday cache gaps in the last ${html(lookbackDays)} days.</div>`
                : '<div class="wm-empty-msg">No ONR history found.</div>';
            return;
        }
        const rowByDate = new Map();
        rows.forEach((row) => {
            const date = String(row.last_modified || "").slice(0, 10);
            if (date && !rowByDate.has(date)) rowByDate.set(date, row);
        });
        card.innerHTML = gaps.slice(0, 10).map((gap) => {
            const previous = rowByDate.get(gap.previous_update) || {};
            const next = rowByDate.get(gap.next_update) || {};
            const previousStamp = formatOnrStamp(previous.last_modified || gap.previous_update);
            const nextStamp = formatOnrStamp(next.last_modified || gap.next_update);
            const missed = Number(gap.missed_workdays) || 0;
            const severity = missed >= 2 ? "critical" : "warning";
            return `<div class="onr-gap-card-item onr-gap-${severity}">
                <div class="onr-gap-endpoint"><strong>${html(previousStamp.date)}</strong><span>${html(previousStamp.time)}</span><small>${html(previous.size || "Size unavailable")}</small></div>
                <span class="onr-gap-arrow" aria-hidden="true">→</span>
                <div class="onr-gap-endpoint"><strong>${html(nextStamp.date)}</strong><span>${html(nextStamp.time)}</span><small>${html(next.size || "Size unavailable")}</small></div>
                <span class="onr-gap-badge">${html(missed)} day${missed === 1 ? "" : "s"}<small>missed</small></span>
            </div>`;
        }).join("");
    }

    function renderOnrRows() {
        const visibleRows = onrGapFilter == null
            ? onrRowsWithGaps
            : onrRowsWithGaps.filter((row) => row.missed_workdays === onrGapFilter);
        const fields = ["version", "state", "file_name", "size", "comments", "modified_by", "last_modified"];
        const body = document.getElementById("onrDocBody");
        if (!body) return;
        body.innerHTML = visibleRows.length
            ? visibleRows.map((row) => `<tr>${fields.map((field) => {
                if (field !== "last_modified") return `<td>${html(row[field])}</td>`;
                const stamp = formatOnrStamp(row[field]);
                return `<td>${html(`${stamp.date} ${stamp.time}`)}</td>`;
            }).join("")}<td class="onr-gap-days">${row.missed_workdays == null ? "—" : html(row.missed_workdays)}</td></tr>`).join("")
            : `<tr><td colspan="8" class="wm-empty-msg">${onrRowsWithGaps.length ? "No rows match this missed-days filter." : "No ONR history found."}</td></tr>`;
    }

    function renderOnrGapChips() {
        const kpiBar = document.getElementById("onrDocKpiBar");
        if (!kpiBar) return;
        const counts = {};
        onrRowsWithGaps.forEach((row) => {
            if (row.missed_workdays > 0) counts[row.missed_workdays] = (counts[row.missed_workdays] || 0) + 1;
        });
        const active = (value) => (onrGapFilter === value ? " onr-gap-chip-active" : "");
        let chips = `<button type="button" class="ops-kpi-chip onr-gap-chip${active(null)}" data-gap-days="all" style="color:#475569;border-color:#64748b;" title="Show all captured rows"><span class="ops-kpi-chip-val">${onrRowsWithGaps.length}</span><span class="ops-kpi-chip-lbl">All Rows</span></button>`;
        const palette = ["#0ea5e9", "#8b5cf6", "#16a34a", "#ef4444", "#d97706", "#2563eb", "#0891b2"];
        Object.entries(counts).sort((a, b) => Number(a[0]) - Number(b[0])).forEach(([days, count], index) => {
            const value = Number(days);
            const color = palette[index % palette.length];
            chips += `<button type="button" class="ops-kpi-chip onr-gap-chip${active(value)}" data-gap-days="${value}" style="color:${color};border-color:${color};" title="Show updates after ${value} missed working day${value === 1 ? "" : "s"}"><span class="ops-kpi-chip-val">${count}</span><span class="ops-kpi-chip-lbl">${value} Day${value === 1 ? "" : "s"} Missed</span></button>`;
        });
        kpiBar.innerHTML = chips;
        kpiBar.querySelectorAll(".onr-gap-chip").forEach((chip) => chip.addEventListener("click", () => {
            onrGapFilter = chip.dataset.gapDays === "all" ? null : Number(chip.dataset.gapDays);
            renderOnrRows();
            renderOnrGapChips();
        }));
    }

    function renderOnr(rows, totalVersions, payload) {
        rows = rows || [];
        const kpiRows = wmDashboardRangeRows(rows, "kpi_days", "onr_doc");
        const miniRows = wmDashboardRangeRows(rows, "mini_card_days", "onr_doc");
        const gaps = payload?.cache_gaps || payload?.onr_doc_cache_gaps || [];
        const defaultLookbackDays = payload?.gap_lookback_days || payload?.onr_doc_gap_lookback_days || 30;
        const lookbackDays = wmDashboardEffectiveDays("onr_doc", "mini_card_days", defaultLookbackDays);
        const filteredGaps = wmPrefs?.dashboard_data_ranges?.onr_doc?.mode === "manual"
            ? wmDashboardRangeRows(gaps.map((gap) => ({...gap, last_modified: gap.next_update})), "mini_card_days", "onr_doc")
            : gaps;
        const gapByUpdateDate = new Map(gaps.map((gap) => [gap.next_update, Number(gap.missed_workdays)]));
        const renderedDates = new Set();
        onrRowsWithGaps = rows.map((row) => {
            const updateDate = String(row.last_modified || "").slice(0, 10);
            const isFirstForDate = Boolean(updateDate) && !renderedDates.has(updateDate);
            if (isFirstForDate) renderedDates.add(updateDate);
            const storedMissed = String(row.missed_workdays ?? "").trim();
            const storedMissedNumber = storedMissed === "" ? null : Number(storedMissed);
            return {
                ...row,
                // A calendar date counts once even when several versions were
                // created that day. Normal update dates explicitly show zero;
                // duplicate same-date versions do not create another gap.
                missed_workdays: isFirstForDate
                    ? (Number.isFinite(storedMissedNumber)
                        ? storedMissedNumber
                        : (gapByUpdateDate.get(updateDate) ?? 0))
                    : null,
            };
        });
        onrGapFilter = null;
        const latest = kpiRows.length ? parseDate(kpiRows[0].last_modified) : null;
        const latestStamp = kpiRows.length ? formatOnrStamp(kpiRows[0].last_modified) : null;
        const ageHours = latest ? Math.max(0, (Date.now() - latest.getTime()) / 3600000) : null;
        setEl("kpiOnrCache", ageHours == null ? "—" : ageHours < 24 ? `${Math.round(ageHours)}h` : `${Math.floor(ageHours / 24)}d`);
        setEl("kpiOnrCacheSub", latest
            ? `Latest update ${latestStamp.date} · ${latestStamp.time}`
            : "No cache history available");
        renderOnrRows();
        renderOnrGapCard(filteredGaps, miniRows, lookbackDays);
        renderOnrGapChips();
    }

    function renderPayload(data, timestamps) {
        if (!data) return;
        if (Object.prototype.hasOwnProperty.call(data, "change_report")) {
            page2Source.changeReport = data.change_report || [];
            page2Meta.changeReport = data;
            refreshDistributionTargets();
            applyPage2Filters();
            const raw = timestamps?.change_report || data.change_report_last_run || latestRawTime(data.change_report);
            setPage2FooterTime("changeReportFooterTime", raw, rowTime(data.change_report));
        }
        if (Object.prototype.hasOwnProperty.call(data, "pending_esi_transactions")) {
            page2Source.pendingEsi = data.pending_esi_transactions || [];
            page2Meta.pendingEsi = data;
            refreshDistributionTargets();
            applyPage2Filters();
            const raw = timestamps?.distribution_targets || data.pending_esi_transactions_last_run
                || latestRawTime(data.pending_esi_transactions);
            setPage2FooterTime("distTargetFooterTime", raw, rowTime(data.pending_esi_transactions));
        }
        if (Object.prototype.hasOwnProperty.call(data, "onr_doc_history")) {
            renderOnr(data.onr_doc_history, data.onr_doc_total_versions, data);
            const raw = timestamps?.onr_doc || data.onr_doc_last_run || latestRawTime(data.onr_doc_history);
            setPage2FooterTime("onrCacheFooterTime", raw, rowTime(data.onr_doc_history));
        }
    }

    async function loadHistory() {
        try {
            const response = await fetch("/api/windchill-monitoring/page2/refresh", {cache: "no-store"});
            const result = await response.json();
            if (response.ok && result.success) renderPayload(result.data);
        } catch (error) {
            console.debug("[WM Page 2 refresh]", error);
        }
    }

    function isPage2Context() {
        if (dashboardPage === 1 && document.getElementById("dashboardSection")?.style.display !== "none") return true;
        return ["changeReportSection", "distributionTargetSection", "onrDocSection"]
            .some((id) => document.getElementById(id)?.style.display !== "none");
    }

    async function refresh() {
        setBtn("btnRefreshCSV", "⏳ Loading…", true);
        updateLocalStatus("Processing", "Loading Page 2 tracker history…", "processing");
        try {
            await loadHistory();
            updateLocalStatus("Completed", "Page 2 tracker data refreshed.", "completed");
        } finally {
            setBtn("btnRefreshCSV", "🔄 Refresh Data", false);
        }
    }

    async function run(endpoint, buttonId, renderer, totalKey, footerId) {
        if (typeof wmAutomationBlocked === "function" && wmAutomationBlocked("Run tracker")) return;
        setBtn(buttonId, "⏳ Running…", true);
        try {
            const response = await fetch(endpoint, {method: "POST"});
            const result = await response.json();
            if (!response.ok || !result.success) throw new Error(result.message || "Automation failed.");
            renderer(result.rows || [], result[totalKey], result);
            setPage2FooterTime(
                footerId,
                result.completed_at || latestRawTime(result.rows),
                rowTime(result.rows) || (typeof footerNowTime === "function" ? footerNowTime() : "")
            );
            return result;
        } catch (error) {
            updateLocalStatus("Failed", error.message, "failed");
            throw error;
        } finally {
            setBtn(buttonId, "▶ Run", false);
        }
    }

    const runChangeReportAutomation = async () => {
        const result = await run("/api/windchill-monitoring/change-report", "btnRunChangeReport", renderChangeReport, "grid_count", "changeReportFooterTime");
        await loadHistory();
        return result;
    };
    const runDistributionTargetAutomation = async () => {
        const result = await run("/api/windchill-monitoring/pending-esi-transactions", "btnRunDistributionTarget", renderPendingEsiTransactions, "grid_count", "distTargetFooterTime");
        await loadHistory();
        return result;
    };
    const runOnrDocAutomation = () => run("/api/windchill-monitoring/onr-doc-history", "btnRunOnrDoc", renderOnr, "total_versions", "onrCacheFooterTime");
    const kpiAutomations = {
        changeReport: runChangeReportAutomation,
        distributionTarget: runDistributionTargetAutomation,
        onrDoc: runOnrDocAutomation,
    };

    const paintUpdatedTracker = () => new Promise((resolve) => {
        requestAnimationFrame(() => requestAnimationFrame(resolve));
    });

    async function runAll() {
        if (typeof wmAutomationBlocked === "function" && wmAutomationBlocked("Run Now")) return;
        setBtn("btnRunAutomation", "⏳ Running…", true);
        setBtn("btnRunAutomationTb", "⏳ Running…", true);
        updateLocalStatus("Processing", "Running Page 2 automations…", "processing");
        const failures = [];
        let sequence = ["changeReport", "distributionTarget", "onrDoc"];
        try {
            const response = await fetch("/api/admin/automations", {cache: "no-store"});
            if (response.ok) {
                const payload = await response.json();
                const wm = (payload.modules || []).find(module => module.key === "wm");
                const page2Names = {
                    change_report: "changeReport",
                    distribution_targets: "distributionTarget",
                    onr_doc: "onrDoc",
                };
                const saved = (wm?.trackers || [])
                    .map(tracker => page2Names[tracker.key])
                    .filter(Boolean);
                if (saved.length === sequence.length) sequence = saved;
            }
        } catch (error) {
            console.debug("[WM automation order] Using default Page 2 sequence", error);
        }
        for (const name of sequence) {
            const automation = kpiAutomations[name];
            try {
                await automation();
                // Paint this tracker's rows and footer before the next long run.
                await paintUpdatedTracker();
            } catch (error) {
                failures.push(`${name}: ${error.message}`);
            }
        }
        if (failures.length) {
            updateLocalStatus("Failed", `Page 2 completed with errors: ${failures.join("; ")}`, "failed");
        } else {
            updateLocalStatus("Completed", "All Page 2 automations completed.", "completed");
        }
        setBtn("btnRunAutomation", "▶ Run Now", false);
        setBtn("btnRunAutomationTb", "▶ Run Now", false);
    }

    window.runChangeReportAutomation = runChangeReportAutomation;
    window.runDistributionTargetAutomation = runDistributionTargetAutomation;
    window.runOnrDocAutomation = runOnrDocAutomation;
    window.slideDashTo = slideDashTo;
    window.WMPage2 = {
        loadHistory, renderPayload, syncSection, isPage2Context, refresh, runAll,
        applyFilters: applyPage2Filters, clearFilters: clearPage2Filters, setDatePreset: setPage2DatePreset,
    };
    document.addEventListener("DOMContentLoaded", () => {
        renderTabPage(0);
        document.querySelectorAll("[data-page2-kpi]").forEach((tile) => {
            tile.addEventListener("click", () => {
                const section = tile.dataset.page2Kpi;
                wmKpiClick(section, kpiAutomations[section]);
            });
        });
        loadHistory();
    });
    document.addEventListener("wm:section-change", (event) => syncSection(event.detail?.button));
}());
