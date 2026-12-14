// ── Click-to-open: Windchill (PROD Failures) / Outlook (Support Emails) ──────
const WINDCHILL_HOME_URL = "https://vcewindchill.got.volvo.net/Windchill";

function _jsEsc(s) { return String(s == null ? "" : s).replace(/'/g, "\\'"); }

// No number->OID mapping is available from the Outlook-collected failure
// data, so we can't deep-link straight to the object. Instead: copy the
// number to the clipboard and open Windchill's home page, where the user
// pastes it into the global search box (their existing manual workflow).
// Search-by-number can match several related objects (part, drawing, CAD
// file, version report), so the search box alone never resolves straight
// to one object — the matching row in the results table still has to be
// clicked to land on the real object with its resolved OID.
function opsOpenInWindchill(number) {
    if (!number || number === "—" || number === "-" || number === "N/A") return;
    // Copy BEFORE opening the new tab — window.open() shifts focus away
    // from this page, and the execCommand('copy') fallback (used on
    // plain-HTTP origins where navigator.clipboard doesn't exist) only
    // works while this document still has focus.
    const copyPromise = copyToClipboard(number);
    window.open(WINDCHILL_HOME_URL, "_blank");
    copyPromise.then(ok => {
        if (typeof _showToast !== "function") return;
        _showToast(ok
            ? `Copied "${number}" — paste into Windchill's search box, press Enter, then click the matching row in the results`
            : `Couldn't copy "${number}" automatically — select and copy it manually, then paste into Windchill's search box`,
        ok ? "info" : "warning");
    });
}

// A server-side "open in Outlook" (COM automation) used to handle this, but
// that only ever opened Outlook on whichever machine runs the Flask server
// — broken for every other user on a shared/remote deployment. mailto:
// opens in *this* browser's own configured mail client instead, which works
// the same for everyone; the tradeoff is it composes a new email to the
// sender rather than reopening the original received item/thread.
function opsOpenEmailInOutlook(email, subject) {
    if (!email) {
        if (typeof _showToast === "function") {
            _showToast("No sender address captured for this email. Re-run the Support Emails collector.", "warning");
        }
        return;
    }
    const params = subject ? `?subject=${encodeURIComponent("RE: " + subject)}` : "";
    window.location.href = `mailto:${email}${params}`;
}

function getUniqueValues(data, field) {
    if (!Array.isArray(data)) {
        return [];
    }

    const values = data
        .map(item => {
            const value = item[field];

            if (value === null || value === undefined) {
                return "";
            }

            return String(value).trim();
        })
        .filter(value => value !== "")
        .filter((value, index, array) => {
            return array.indexOf(value) === index;
        })
        .sort((a, b) => a.localeCompare(b));

    console.log("UNIQUE VALUES:", field, values);

    return values;
}

function buildOptions(values) {

    let html = '<option value="All">All</option>';

    values.forEach(v => {

        html += `<option value="${v}">${v}</option>`;

    });

    return html;
}

function getAzureStatusesForType(data, selectedType) {
    const rows = Array.isArray(data) ? data : [];
    const type = selectedType || "All";

    return getUniqueValues(
        rows.filter(item => {
            const itemType = String(
                item.item_type || item.Type || "Bug"
            ).trim();

            return type === "All" || itemType === type;
        }),
        "Status"
    );
}

function updateAzureStatusFilter() {
    const typeFilter = document.getElementById("azureTypeFilter");
    const statusFilter = document.getElementById("azureStatusFilter");

    if (!statusFilter) return;

    const previousStatus = statusFilter.value || "All";
    const statuses = getAzureStatusesForType(
        window.azureData || [],
        typeFilter?.value || "All"
    );

    statusFilter.innerHTML = buildOptions(statuses);
    statusFilter.value = statuses.includes(previousStatus)
        ? previousStatus
        : "All";
}



function updateStatus(message) {

    const statusElement =
        document.getElementById(
            "statusMessage"
        );

    if (statusElement) {
        statusElement.innerText =
            message;
    }
}

// Minimal self-contained toast (no dependency on external CSS) used by
// preference/settings save confirmations across this module.
function _showToast(message, type) {
    const el = document.createElement("div");
    const bg = type === "error" ? "#dc2626" : "#16a34a";
    el.textContent = message;
    el.style.cssText = `position:fixed;bottom:20px;right:20px;z-index:100000;background:${bg};color:#fff;padding:10px 16px;border-radius:6px;font-size:12px;box-shadow:0 4px 12px rgba(0,0,0,.2);opacity:0;transition:opacity .2s;`;
    document.body.appendChild(el);
    requestAnimationFrame(() => { el.style.opacity = "1"; });
    setTimeout(() => {
        el.style.opacity = "0";
        setTimeout(() => el.remove(), 250);
    }, 2500);
}


let supportLoaded = false;
let failuresLoaded = false;

async function refreshOperationsData() {
    return loadOperationsDashboardData();
}


function populateServerDropdown() {

    const env =
        document.getElementById(
            "failureEnvironmentFilter"
        )?.value || "All";

    const serverDropdown =
        document.getElementById(
            "failureServerFilter"
        );

    if(!serverDropdown) return;

    const servers = new Set();

    document
        .querySelectorAll(
            "#failureTableBody tr"
        )
        .forEach(row => {

            const rowEnv =
                row.cells[4]
                    .innerText
                    .trim();

            const rowServer =
                row.cells[5]
                    .innerText
                    .trim();

            if(
                env === "All" ||
                rowEnv === env
            ){
                servers.add(rowServer);
            }
        });

    serverDropdown.innerHTML =
        '<option value="All">All</option>';

    [...servers]
        .sort()
        .forEach(server => {

            serverDropdown.innerHTML +=
                `<option value="${server}">
                    ${server}
                </option>`;
        });
}

// silent=true is used by the scheduled background automation — it still
// refreshes the Excel-backed data, but skips the disruptive full-page
// reload so it doesn't interrupt whatever the user is doing.
async function refreshPowerQuery(silent) {

    console.log("refreshPowerQuery called", silent ? "(silent)" : "");

    if (!silent) updateStatus(
        "Refreshing Power Query... this may take 1-5 minutes."
    );

    try {

        const response =
            await fetch(
                "/api/operations-center/refresh-power-query"
            );

        const result =
            await response.json();

        if (result.success) {

            if (silent) {
                console.log("[AutoRefresh:powerquery] " + result.message + " at " + new Date().toLocaleTimeString());
            } else {
                updateStatus(
                    result.message
                );

                setTimeout(() => {

                    location.reload();

                }, 2000);
            }

        } else {

            if (!silent) updateStatus(
                result.message
            );
        }

    } catch (error) {

        console.error(error);

        if (!silent) updateStatus(
            "Power Query refresh failed"
        );
    }
}

function showSidebarSection(sectionId, element){

    document
        .querySelectorAll(".dock-section")
        .forEach(section => {
            section.classList.remove("active-dock-section");
        });

    document
        .getElementById(sectionId)
        .classList.add("active-dock-section");

    document
        .querySelectorAll(".dock-item")
        .forEach(item => {
            item.classList.remove("active-dock");
        });

    element.classList.add("active-dock");
}

// =============================================================================
//  OPS CENTER — DETAIL PANEL (slide-over dashboard)
//  opsOpenDetail(section) slides the detail panel over the dashboard.
//  opsCloseDetail() restores the dashboard view.
//  opsShowDashboard() resets to dashboard (toolbar Dashboard button).
// =============================================================================

// KPI bar definitions per section
const OPS_KPI_DEFS = {
    support: (d) => [
        { label: "Total", val: (d||[]).length, color: "#3b82f6" },
        { label: "Pending Actions", val: (d||[]).filter(x=>String(x["Categories"]||x["Category"]||x.category||"").includes("Action Required")).length, color: "#ef4444" },
        { label: "Awaiting Caller", val: (d||[]).filter(x=>String(x["Categories"]||x["Category"]||x.category||"").toLowerCase().includes("awaiting caller")).length, color: "#06b6d4" },
    ],
    failure: (d) => [
        { label: "Total Failed", val: (d||[]).length, color: "#ef4444" },
        ...Object.entries((d||[]).reduce((a,r)=>{a[r.Target||r.integration||"?"]=(a[r.Target||r.integration||"?"]||0)+1;return a},{}))
              .sort((a,b)=>b[1]-a[1]).slice(0,4)
              .map(([k,v])=>({label:k, val:v, color:"#f97316"}))
    ],
    incident: (d) => [
        { label: "Total", val: (d||[]).length, color: "#f28c38" },
        { label: "On Hold", val: (d||[]).filter(r=>r.Status==="On Hold").length, color: "#ef4444" },
        { label: "In Progress", val: (d||[]).filter(r=>r.Status==="In Progress").length, color: "#f59e0b" },
        { label: "Working", val: (d||[]).filter(r=>r.Status==="Working").length, color: "#22c55e" },
    ],
    azure: (d) => [
        { label: "Total", val: (d||[]).length, color: "#0ea5e9" },
        { label: "New", val: (d||[]).filter(r=>r.Status==="New").length, color: "#3b82f6" },
        { label: "Active", val: (d||[]).filter(r=>r.Status==="Active").length, color: "#f59e0b" },
        { label: "On Hold", val: (d||[]).filter(r=>r.Status==="On Hold").length, color: "#ef4444" },
        { label: "Verification", val: (d||[]).filter(r=>r.Status==="Verification").length, color: "#06b6d4" },
        { label: "Resolved", val: (d||[]).filter(r=>r.Status==="Resolved").length, color: "#22c55e" },
    ],
    ptc: (d) => [
        { label: "Total", val: (d||[]).length, color: "#8b5cf6" },
        { label: "Working", val: (d||[]).filter(r=>r.Status==="Working").length, color: "#22c55e" },
        { label: "Info Received", val: (d||[]).filter(r=>r.Status==="Information Received").length, color: "#f59e0b" },
        { label: "SPR Filed", val: (d||[]).filter(r=>r.Status==="SPR Filed").length, color: "#3b82f6" },
        { label: "Closed", val: (d||[]).filter(r=>r.Status==="Closed").length, color: "#22c55e" },
    ],
};

// Data map: section name → window data variable
const OPS_DATA_MAP = {
    support: () => window.supportData,
    failure: () => window.failureData,
    incident: () => window.incidentData,
    azure: () => window.azureData,
    ptc: () => window.ptcData,
};

let _opsCurrentDetail = null;

function opsShowDashboard() {
    const panel = document.getElementById("opsDetailPanel");
    const dash  = document.getElementById("opsDashboard");
    if (panel) { panel.classList.add("ops-detail-hidden"); panel.classList.remove("ops-detail-visible"); }
    if (dash)  { dash.style.opacity = "1"; dash.style.pointerEvents = ""; }
    // Highlight dashboard tab, deactivate others
    document.querySelectorAll(".tracker-btn").forEach(b => b.classList.remove("active"));
    const db = document.getElementById("dashboardToolbarBtn");
    if (db) db.classList.add("active");
    _opsCurrentDetail = null;
}

async function opsOpenDetail(section) {
    _opsCurrentDetail = section;

    // ── 1. Build KPI chip bar ─────────────────────────────────────────────
    const data   = OPS_DATA_MAP[section] ? OPS_DATA_MAP[section]() : null;
    const kpiFn  = OPS_KPI_DEFS[section];
    const kpiBar = document.getElementById("opsDetailKpiBar");
    if (kpiBar && kpiFn) {
        kpiBar.innerHTML = kpiFn(data).map(k =>
            `<div class="ops-dkpi-chip" style="border-color:${k.color};color:${k.color};">
                <span class="ops-dkpi-val">${k.val}</span>
                <span class="ops-dkpi-lbl">${k.label}</span>
             </div>`
        ).join("");
    }

    // ── 2. Hide all table wraps, show the right one ───────────────────────
    document.querySelectorAll(".ops-detail-table-wrap")
            .forEach(el => el.style.display = "none");
    const key       = section.charAt(0).toUpperCase() + section.slice(1);
    const tableWrap = document.getElementById("opsDetail" + key);
    if (tableWrap) tableWrap.style.display = "";

    // ── 3. Render rows directly from window data (always fresh) ──────────
    _opsRenderTable(section, data);

    // ── 4. Slide panel in over dashboard ─────────────────────────────────
    const panel = document.getElementById("opsDetailPanel");
    const dash  = document.getElementById("opsDashboard");
    if (panel) { panel.classList.remove("ops-detail-hidden"); panel.classList.add("ops-detail-visible"); }
    if (dash)  { dash.style.opacity = "0.3"; dash.style.pointerEvents = "none"; }

    // ── 5. Highlight the active tab ───────────────────────────────────────
    document.querySelectorAll(".tracker-btn").forEach(b => b.classList.remove("active"));
    const tabBtn = document.getElementById(section + "ToolbarBtn");
    if (tabBtn) tabBtn.classList.add("active");
}

// ─────────────────────────────────────────────────────────────────────────────
//  _opsRenderTable — renders window.*Data into the correct tbody.
//  All 5 sections use window data set by Jinja tojson in page_js block.
//  Called every time a tab is clicked so data stays fresh after Refresh Data.
// ─────────────────────────────────────────────────────────────────────────────
function _opsRenderTable(section, data) {
    data = data || [];

    // Helper: escape quotes in title attributes
    const esc = s => (s || "").toString().replace(/"/g, "&quot;");
    const pill = s => `<span class="ops-status-pill ops-status-${(s||"").toLowerCase().replace(/ /g,"-")}">${s||""}</span>`;
    const link = (url, txt) => url ? `<a href="${url}" target="_blank" class="number-link">${txt||""}</a>` : (txt||"");
    const archiveRetry = url => url ? `<a href="${url}" target="_blank" rel="noopener noreferrer" class="snow-archive-retry" title="Active record not found? Try archived incident" aria-label="Try archived incident"><span class="common-archive-icon" aria-hidden="true"></span></a>` : "";
    const desc = s => `<div class="desc-cell" title="${esc(s)}">${s||""}</div>`;
    // mailto: composes a NEW email to the sender rather than reopening the
    // actual received item — a real but accepted limitation for admin (see
    // gantt.js/operations_center.js history). Not worth it for non-admins:
    // it's confusing without a clear win, so the link is admin-only; rows
    // collected before "email" was tracked, or viewed by a non-admin, just
    // render as plain (non-clickable) text.
    const emailLink = (subject, email) => {
        if (!subject) return "";
        return (email && window.IS_ADMIN)
            ? `<span class="email-open-link" title="Email ${esc(subject)}" onclick="opsOpenEmailInOutlook('${_jsEsc(email)}','${_jsEsc(subject)}')">${subject}</span>`
            : `<span title="${esc(subject)}">${subject}</span>`;
    };

    if (section === "support") {
        const tbody = document.getElementById("supportTableBody");
        if (!tbody) return;
        // window.supportData from Jinja has Excel column names: "Date Received", "Name", etc.
        // Outlook API data uses lowercase: date_received, name, subject, importance, category
        tbody.innerHTML = data.map((r, index) => { const subject = r["Subject"] || r.subject || ""; const ref = (subject.match(/INC\d+|C?\d{6,}/i) || [subject.slice(0, 40)])[0]; return `<tr>
            <td${r.date_source === "capture_timestamp" ? ' title="Legacy email: received time unavailable; showing first capture time"' : ""}>${r["Date Received"] || r.date_received || ""}</td>
            <td>${r["Name"]          || r.name          || ""}</td>
            <td><div class="desc-cell"><button type="button" class="preview-btn ops-ticket-preview" title="Preview support email" onclick="CrossLinkPreview.open('SUPPORT_EMAIL','${_jsEsc(ref)}',window.supportData[${index}])">&#128065;</button>${emailLink(subject, r["email"] || r.email || "")}</div></td>
            <td>${r["Importance"]    || r.importance     || ""}</td>
            <td>${r["Categories"]    || r["Category"]   || r.category || ""}</td><td></td>
        </tr>`; }).join("");
        opsAddInvestigationActions(tbody, "SUPPORT_EMAIL", data);

    } else if (section === "failure") {
        const tbody = document.getElementById("failureTableBody");
        if (!tbody) return;
        tbody.innerHTML = data.map(r => {
            const objNum = r["Object Number"]|| r.object_number|| r["Object"] || "";
            const objHtml = objNum
                ? `<span class="wc-open-link" title="Click to open in Windchill" onclick="opsOpenInWindchill('${_jsEsc(objNum)}')">${objNum}</span>`
                : "";
            return `<tr>
            <td>${r["Failure Time"] || r.failure_time || ""}</td>
            <td>${r["Integration"]  || r.integration  || r["Target"] || ""}</td>
            <td>${objHtml}</td>
            <td>${desc(r["Error Message"] || r.error_message || r["Notes"] || "")}</td>
            <td>${r["Environment"]  || r.environment  || ""}</td>
            <td>${r["Windchill Server"] || r.wc_server || r["Status"] || ""}</td><td></td>
        </tr>`;
        }).join("");
        opsAddInvestigationActions(tbody, "INTEGRATION_FAILURE", data);

    } else if (section === "incident") {
        const tbody = document.getElementById("opsIncidentTableBody");
        if (!tbody) return;
        // Multi-vendor ticket: "18088970, 18095807" or "C1234567" → individual PTC links
        const ptcLinks = (tickets) => {
            if (!tickets || !String(tickets).trim()) return "";
            return String(tickets).split(/[,;]/).map(t => t.trim()).filter(Boolean).map(t => {
                const numId = t.replace(/[^0-9]/g, "");
                if (!numId) return t;
                const url = `https://support.ptc.com/appserver/cs/view/case.jsp?n=${numId}`;
                return `<a href="${url}" target="_blank" class="number-link" title="PTC Case ${t}">${t}</a>`;
            }).join(" · ");
        };
        tbody.innerHTML = data.map(r => `<tr>
            <td class="ops-ticket-number-cell">${CrossLinkPreview.ticketCell("SNOW", r.Number, r.number_url, r.archive_url)}</td>
            <td>${ptcLinks(r["Vendor Ticket"] || "")}</td>
            <td>${desc(r.Description)}</td>
            <td>${r["Assigned To"] || ""}</td>
            <td>${pill(r.Status)}</td>
            <td>${r.Priority || ""}</td>
            <td>${r["Created Date"] || ""}</td><td></td>
        </tr>`).join("");
        opsAddInvestigationActions(tbody, "SNOW", data);

    } else if (section === "azure") {
        const tbody = document.getElementById("opsAzureTableBody");
        if (!tbody) return;
        const typePill = (t) => {
            const cls = (t||"").toLowerCase().includes("story") ? "pill-story" : "pill-bug";
            return `<span class="ops-type-pill ${cls}">${t||"Bug"}</span>`;
        };
        tbody.innerHTML = data.map(r => `<tr>
            <td>${CrossLinkPreview.ticketCell(r.item_type === "User Story" ? "AOM" : "AZURE", r.Number, r.number_url)}</td>
            <td>${typePill(r.item_type)}</td>
            <td>${desc(r.Description)}</td>
            <td>${r["Assigned To"] || ""}</td>
            <td>${pill(r.Status)}</td>
            <td>${r.Priority || ""}</td>
            <td>${r["Created By"] || ""}</td>
            <td>${r["Created Date"] || ""}</td><td></td>
        </tr>`).join("");
        opsAddInvestigationActions(tbody, "AZURE", data);

    } else if (section === "ptc") {
        const tbody = document.getElementById("opsPtcTableBody");
        if (!tbody) return;
        tbody.innerHTML = data.map(r => `<tr>
            <td>${CrossLinkPreview.ticketCell("PTC", r.Number, r.number_url)}</td>
            <td>${desc(r.Description)}</td>
            <td>${r["Assigned To"] || ""}</td>
            <td>${pill(r.Status)}</td>
            <td>${r.Priority || ""}</td>
            <td>${r["Created By"] || ""}</td>
            <td>${r["Created Date"] || ""}</td><td></td>
        </tr>`).join("");
        opsAddInvestigationActions(tbody, "PTC", data);
    }
}

async function opsSourceKey(type, row) {
    if (["SNOW","AZURE","PTC"].includes(type)) return String(row.Number || row.number || row.id || "").trim();
    const pick = (...names) => { for (const name of names) { const value=row[name]; if(value!==undefined && value!==null && String(value).trim()) return String(value).trim(); } return ""; };
    const parts = type === "SUPPORT_EMAIL"
        ? [pick("Date Received","date_received"), pick("Subject","subject"), pick("Categories","Category","category")]
        : [pick("Failure Time","failure_time"), pick("Integration","integration","Target"), pick("Object Number","object_number","Object"), pick("Environment","environment"), pick("Error Message","error_message","Notes")];
    const canonical=parts.map(value=>value.trim().toLowerCase()).join("\x1f");
    const bytes=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(canonical));
    return [...new Uint8Array(bytes)].map(value=>value.toString(16).padStart(2,"0")).join("").slice(0,24);
}
async function opsAddInvestigationActions(tbody, type, rows) {
    const tableRows=[...tbody.querySelectorAll("tr")];
    await Promise.all(tableRows.map(async (tr,index)=>{ const cell=tr.lastElementChild; const key=await opsSourceKey(type,rows[index]||{}); if(!cell||!key)return; const create=document.createElement("a"); create.className="ops-investigation-action"; create.textContent="Create"; create.href=`/investigations/new?source_type=${encodeURIComponent(type)}&source_key=${encodeURIComponent(key)}`; const link=document.createElement("button"); link.type="button"; link.className="ops-investigation-action"; link.textContent="Link"; link.onclick=async()=>{const investigation=prompt("Investigation key (for example INV-2026-000001)");if(!investigation)return;link.disabled=true;try{const response=await fetch(`/api/investigations/${encodeURIComponent(investigation.trim())}/sources`,{method:"POST",headers:{"Content-Type":"application/json","Accept":"application/json"},body:JSON.stringify({source_type:type,source_key:key})});const payload=await response.json();if(!response.ok)throw new Error(payload.message||"Link failed");updateStatus(`${type} source linked to ${investigation.trim()}`);}catch(error){updateStatus(error.message);link.disabled=false;}}; cell.append(create," ",link); }));
}

function escapeHtml(str) {
    if (str === null || str === undefined) return "";
    return String(str).replace(/&/g, "&amp;").replace(/</g, "&lt;")
        .replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function formatNoteBody(text) {
    const escaped = escapeHtml(text || "").trim();
    if (!escaped) return `<span class="tpv-empty-inline">—</span>`;
    const linked = escaped.replace(/(https?:\/\/[^\s<]+)/g, '<a href="$1" target="_blank" rel="noopener">$1</a>');
    return linked.replace(/\n/g, "<br>");
}

function openTicketPreview(source, number) {
    if (window.CrossLinkPreview) return CrossLinkPreview.open(source, number);
    const modal = document.getElementById("ticketPreviewModal");
    const body = document.getElementById("tpvBody");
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
        .then(r => r.json()).then(data => {
            if (data.error) { body.innerHTML = `<div class="tpv-error">${escapeHtml(data.error)}</div>`; return; }
            if (data.url) { linkEl.href = data.url; linkEl.style.visibility = "visible"; }
            renderTicketPreview(data);
        }).catch(err => { body.innerHTML = `<div class="tpv-error">Failed to load preview: ${escapeHtml(err.message || err)}</div>`; });
}

function closeTicketPreview() { document.getElementById("ticketPreviewModal").classList.remove("tpv-visible"); }
function closeTicketPreviewOutside(event) { if (event.target.id === "ticketPreviewModal") closeTicketPreview(); }

function renderNoteThread(entries) {
    if (!entries || !entries.length) return `<div class="tpv-empty">No entries.</div>`;
    return entries.map(e => `<div class="tpv-note-card"><div class="tpv-note-meta"><span class="tpv-note-author">${escapeHtml(e.author) || "Unknown"}</span>${e.timestamp ? `<span class="tpv-note-time">${escapeHtml(e.timestamp)}</span>` : ""}</div><div class="tpv-note-text">${formatNoteBody(e.text)}</div></div>`).join("");
}

function renderTicketPreview(data) {
    const body = document.getElementById("tpvBody");
    const fields = [["Priority", data.priority], ["Status", data.status], ["Created By", data.created_by], ["Created Date", data.created_date], ["Assigned To", data.assigned_to], ["Resolved Date", data.resolved_date]];
    const fieldsHtml = fields.map(([label, val]) => `<div class="tpv-field"><span class="tpv-field-label">${label}</span><span class="tpv-field-value">${escapeHtml(val) || "—"}</span></div>`).join("");
    const hasFullDesc = data.full_description && data.full_description.trim();
    const hasResolution = data.resolution_notes && data.resolution_notes.trim();
    body.innerHTML = `<div class="tpv-title">${escapeHtml(data.description)}</div><div class="tpv-fields-grid">${fieldsHtml}</div>
        ${hasFullDesc ? `<div class="tpv-section"><div class="tpv-section-heading">Description</div><div class="tpv-plain-text">${formatNoteBody(data.full_description)}</div></div>` : ""}
        <div class="tpv-section"><div class="tpv-section-heading">Resolution Notes</div>${hasResolution ? `<div class="tpv-plain-text">${formatNoteBody(data.resolution_notes)}</div>` : `<div class="tpv-empty">No resolution notes.</div>`}</div>
        ${data.source === "SNOW" ? `<div class="tpv-section"><div class="tpv-section-heading">Additional Comments <span class="tpv-count-badge">${(data.additional_comments || []).length}</span></div>${renderNoteThread(data.additional_comments)}</div><div class="tpv-section"><div class="tpv-section-heading">Work Notes <span class="tpv-count-badge">${(data.work_notes || []).length}</span></div>${renderNoteThread(data.work_notes)}</div>` : ""}`;
}

function opsCloseDetail() { opsShowDashboard(); }

// Legacy showSection alias — used by remaining code references
// ── KPI chip definitions injected above each table ───────────────────────────
// ── KPI System ──
// Total always uses the full dataset. Chips are visible-row counts by default;
// incident chips provide full-dataset count functions so table filters do not
// hide historical state totals.
function _visibleRows(section) {
    const sec = document.querySelector(".operations-section[data-active='true']");
    if (!sec) return [];
    return [...sec.querySelectorAll("tbody tr")].filter(r => r.style.display !== "none");
}

function _cellText(row, idx) {
    return (row.cells[idx] ? row.cells[idx].innerText.trim() : "");
}

function _incidentStatusCount(...states) {
    const wanted = new Set(states.map(s => String(s).trim().toLowerCase()));
    return (window.incidentData || []).filter(row =>
        wanted.has(String(row.Status || "").trim().toLowerCase())
    ).length;
}

function _opsDataCount(section, predicate) {
    const rows = OPS_DATA_MAP[section]?.() || [];
    return rows.filter(predicate).length;
}

function _opsValue(row, ...keys) {
    for (const key of keys) {
        const value = row?.[key];
        if (value != null && String(value).trim() !== "") return String(value).trim();
    }
    return "";
}

function _opsStatusIs(row, ...states) {
    const actual = _opsValue(row, "Status", "status").toLowerCase();
    return states.some(state => actual === String(state).toLowerCase());
}

// One optional KPI filter per tracker. It is combined with the existing
// date/sidebar filters; clicking the active chip or Total clears it.
const _opsKpiSelection = {};

async function filterByKpi(section, chipIndex) {
    const cfg = OPS_KPI_CONFIG[section];
    if (!cfg) return;
    const nextIndex = chipIndex == null ? null : Number(chipIndex);
    _opsKpiSelection[section] = Number.isInteger(nextIndex) &&
        _opsKpiSelection[section] !== nextIndex ? nextIndex : null;
    if (section === "failure") {
        const selected = _opsKpiSelection.failure;
        const environments = selected == null
            ? "ALL"
            : ["PROD", "QA", "TEST", "TESTB", "DEVA", "DEVB"][selected];
        const environmentFilter = document.getElementById("failureEnvironmentFilter");
        if (environmentFilter) {
            const singleEnvironment = environments && !environments.includes(",") && environments !== "UNKNOWN"
                ? environments : "All";
            environmentFilter.value = singleEnvironment;
        }
        const serverFilter = document.getElementById("failureServerFilter");
        if (serverFilter) serverFilter.value = "All";
        await loadFailureTableEnvironment(environments || "ALL");
        return;
    }
    if (section === "support") {
        const selected = _opsKpiSelection.support;
        const categories = [
            "Action Required", "Awaiting Caller", "Awaiting AOM", "Awaiting Vendor", "Awaiiting L3"
        ];
        const requested = selected == null ? "ALL" : categories[selected];
        const categoryFilter = document.getElementById("supportCategoryFilter");
        if (categoryFilter) {
            const matchingOption = [...categoryFilter.options].find(
                option => option.value.toLowerCase() === String(requested).toLowerCase()
            );
            categoryFilter.value = matchingOption ? matchingOption.value : "All";
        }
        const importanceFilter = document.getElementById("supportImportanceFilter");
        if (importanceFilter) importanceFilter.value = "All";
        await loadSupportTableCategory(requested || "ALL");
        return;
    }
    if (section === "incident") {
        const selected = _opsKpiSelection.incident;
        const statuses = selected == null
            ? "ALL"
            : ["ON HOLD", "IN PROGRESS", "RESOLVED", "CLOSED", "CANCELLED,CANCELED"][selected];
        const statusFilter = document.getElementById("incidentStatusFilter");
        if (statusFilter) {
            const singleStatus = statuses && !statuses.includes(",") && statuses !== "ALL"
                ? statuses : "All";
            const matchingOption = [...statusFilter.options].find(
                option => option.value.toUpperCase() === singleStatus
            );
            statusFilter.value = matchingOption ? matchingOption.value : "All";
        }
        await loadIncidentTableStatus(statuses || "ALL");
        return;
    }
    if (chipIndex == null) {
        // Total means the full tracker table, not the tracker's opinionated
        // landing view (for example PTC's On Hold + Information Received).
        ["supportImportanceFilter", "supportCategoryFilter",
         "failureEnvironmentFilter", "failureServerFilter",
         "incidentStatusFilter", "incidentPriorityFilter", "incidentAssignedFilter",
         "azureTypeFilter", "azureStatusFilter", "azureCreatedByFilter",
         "ptcStatusFilter", "ptcCreatedByFilter"].forEach(id => {
            const input = document.getElementById(id);
            if (input && [...input.options].some(option => option.value === "All")) input.value = "All";
        });
        ["incidentGroupFilter", "azureGroupFilter", "ptcGroupFilter"].forEach(id => {
            const input = document.getElementById(id);
            if (input) input.value = "All";
        });
        const dateFilter = document.getElementById("dateFilterType");
        if (dateFilter) dateFilter.value = "none";
    }
    applyFilters();
}

// For each section: { total: fn(fullData), chips: [{label,color,col,match}] }
// col = column index in the rendered table for dynamic counting
const OPS_KPI_CONFIG = {
    support: {
        total: () => (window.supportData||[]).length,
        totalLabel: "Total", totalColor: "#3b82f6",
        showTotal: false,
        chips: [
            { label: "Pending Actions", color: "#ef4444",
              count: () => _opsDataCount("support", r => _opsValue(r, "Categories", "Category", "category").toLowerCase().includes("action required")),
              match: r => _cellText(r,4).toLowerCase().includes("action required") },
            { label: "Awaiting Caller", color: "#06b6d4",
              count: () => _opsDataCount("support", r => _opsValue(r, "Categories", "Category", "category").toLowerCase().includes("awaiting caller")),
              match: r => _cellText(r,4).toLowerCase().includes("awaiting caller") },
            { label: "Awaiting AOM", color: "#f59e0b",
              count: () => _opsDataCount("support", r => _opsValue(r, "Categories", "Category", "category").toLowerCase().includes("awaiting aom")),
              match: r => _cellText(r,4).toLowerCase().includes("awaiting aom") },
            { label: "Awaiting Vendor", color: "#8b5cf6",
              count: () => _opsDataCount("support", r => _opsValue(r, "Categories", "Category", "category").toLowerCase().includes("awaiting vendor")),
              match: r => _cellText(r,4).toLowerCase().includes("awaiting vendor") },
            { label: "Awaiting L3", color: "#ec4899",
              count: () => _opsDataCount("support", r => {
                  const category = _opsValue(r, "Categories", "Category", "category").toLowerCase();
                  return category.includes("awaiting l3") || category.includes("awaiiting l3");
              }),
              match: r => {
                  const category = _cellText(r,4).toLowerCase();
                  return category.includes("awaiting l3") || category.includes("awaiiting l3");
              } }
        ]
    },
    failure: {
        total: () => (window.failureData||[]).length,
        totalLabel: "Total Failed", totalColor: "#ef4444",
        chips: [
            { label: "PROD", color: "#f59e0b", count: () => _opsDataCount("failure", r => _opsValue(r,"Environment","environment").toUpperCase()==="PROD"), match: r => _cellText(r,4).toUpperCase()==="PROD" },
            { label: "QA", color: "#06b6d4", count: () => _opsDataCount("failure", r => _opsValue(r,"Environment","environment").toUpperCase()==="QA"), match: r => _cellText(r,4).toUpperCase()==="QA" },
            { label: "TEST", color: "#3b82f6", count: () => _opsDataCount("failure", r => _opsValue(r,"Environment","environment").toUpperCase()==="TEST"), match: r => _cellText(r,4).toUpperCase()==="TEST" },
            { label: "TESTB", color: "#0ea5e9", count: () => _opsDataCount("failure", r => _opsValue(r,"Environment","environment").toUpperCase()==="TESTB"), match: r => _cellText(r,4).toUpperCase()==="TESTB" },
            { label: "DEVA", color: "#8b5cf6", count: () => _opsDataCount("failure", r => _opsValue(r,"Environment","environment").toUpperCase()==="DEVA"), match: r => _cellText(r,4).toUpperCase()==="DEVA" },
            { label: "DEVB", color: "#ec4899", count: () => _opsDataCount("failure", r => _opsValue(r,"Environment","environment").toUpperCase()==="DEVB"), match: r => _cellText(r,4).toUpperCase()==="DEVB" }
        ]
    },
    incident: {
        total: () => (window.incidentData||[]).length,
        totalLabel: "Total", totalColor: "#f28c38",
        chips: [
            { label: "On Hold",     color: "#ef4444", count: () => _incidentStatusCount("On Hold"), match: r => _cellText(r,4)==="On Hold" },
            { label: "In Progress", color: "#3b82f6", count: () => _incidentStatusCount("In Progress"), match: r => _cellText(r,4)==="In Progress" },
            { label: "Resolved",    color: "#16a34a", count: () => _incidentStatusCount("Resolved"), match: r => _cellText(r,4)==="Resolved" },
            { label: "Closed",      color: "#6b7280", count: () => _incidentStatusCount("Closed"), match: r => _cellText(r,4)==="Closed" },
            { label: "Cancelled",   color: "#9ca3af", count: () => _incidentStatusCount("Cancelled", "Canceled"), match: r => ["Cancelled","Canceled"].includes(_cellText(r,4)) }
        ]
    },
    azure: {
        total: () => (window.azureData||[]).length,
        totalLabel: "Total", totalColor: "#0ea5e9",
        chips: [
            { label: "Bugs",         color: "#dc2626", match: r => !_cellText(r,1).toLowerCase().includes("story") },
            { label: "User Stories", color: "#2563eb", match: r => _cellText(r,1).toLowerCase().includes("story") },
            { label: "New",          color: "#8b5cf6", match: r => _cellText(r,4)==="New" },
            { label: "Active",       color: "#22c55e", match: r => _cellText(r,4)==="Active" },
            { label: "Approved",     color: "#f59e0b", match: r => _cellText(r,4)==="Approved" },
            { label: "On Hold",      color: "#ef4444", match: r => _cellText(r,4)==="On Hold" },
            { label: "Verification", color: "#06b6d4", match: r => _cellText(r,4)==="Verification" },
            { label: "Resolved",     color: "#16a34a", match: r => _cellText(r,4)==="Resolved" },
            { label: "Closed",       color: "#6b7280", match: r => _cellText(r,4)==="Closed" }
        ]
    },
    ptc: {
        total: () => (window.ptcData||[]).length,
        totalLabel: "Total", totalColor: "#8b5cf6",
        chips: [
            { label: "Working", color: "#22c55e", count: () => _opsDataCount("ptc", r => _opsStatusIs(r,"Working")), match: r => _cellText(r,3)==="Working" },
            { label: "On Hold", color: "#ef4444", count: () => _opsDataCount("ptc", r => _opsStatusIs(r,"On Hold")), match: r => _cellText(r,3)==="On Hold" },
            { label: "Info Received", color: "#f59e0b", count: () => _opsDataCount("ptc", r => _opsStatusIs(r,"Information Received")), match: r => _cellText(r,3)==="Information Received" },
            { label: "In Progress", color: "#3b82f6", count: () => _opsDataCount("ptc", r => _opsStatusIs(r,"In Progress","Active","Approved","Committed")), match: r => ["In Progress","Active","Approved","Committed"].includes(_cellText(r,3)) },
            { label: "Closed", color: "#6b7280", count: () => _opsDataCount("ptc", r => _opsStatusIs(r,"Closed")), match: r => _cellText(r,3)==="Closed" },
            { label: "Cancelled", color: "#9ca3af", count: () => _opsDataCount("ptc", r => _opsStatusIs(r,"Cancelled","Canceled")), match: r => ["Cancelled","Canceled"].includes(_cellText(r,3)) }
        ]
    }
};

// Legacy OPS_KPIS reference kept to avoid any stale calls
const OPS_KPIS = {
    support:  () => [],
    failure:  () => [],
    incident: () => [],
    azure:    () => [],
    ptc:      () => []
};

// ── Group filter helper ───────────────────────────────────────────────────────
// Reads user_group_mapping from server or localStorage
var _OPS_GROUP_MAP = {};   // normalized name -> group
var _OPS_GROUP_MAP_READY = null;

function _normalizeGroupUser(name) {
    return String(name || "")
        .replace(/\s*<[^<>]*>\s*$/, "")
        .replace(/\s+\([^()]*\)\s*$/, "")
        .replace(/\s+/g, " ")
        .trim()
        .toLocaleLowerCase();
}

async function _loadGroupMap() {
    try {
        const r = await fetch("/api/operations-center/user-groups");
        if (r.ok) {
            const d = await r.json();
            _OPS_GROUP_MAP = {};
            Object.entries(d.groups || {}).forEach(function(entry) {
                _OPS_GROUP_MAP[_normalizeGroupUser(entry[0])] = String(entry[1] || "").toUpperCase();
            });
        }
    } catch(e) {}
}
_OPS_GROUP_MAP_READY = _loadGroupMap();

function buildGroupOptions(data) {
    // Collect unique groups from current data via group map — checks both
    // Created By and Assigned To (same OR-logic as common/utils/user_group.py
    // extract_users_from_dataframe / filter_dataframe_by_group).
    const groups = new Set(["All"]);
    data.forEach(function(r) {
        [r["Created By"], r["Assigned To"]].forEach(function(name) {
            const grp = _getGroupFor(name);
            if (grp) groups.add(grp);
        });
    });
    return [...groups].map(function(g) {
        return `<option value="${g}">${g}</option>`;
    }).join("");
}

function _getGroupFor(name) {
    return _OPS_GROUP_MAP[_normalizeGroupUser(name)] || "";
}

// True if either Created By or Assigned To on this row maps to `group`.
function _rowMatchesGroup(createdBy, assignedTo, group) {
    return _getGroupFor(createdBy) === group || _getGroupFor(assignedTo) === group;
}

function renderKpiBar(section, countRows) {
    const bar = document.getElementById(section + "KpiBar");
    if (!bar) return;
    const cfg = OPS_KPI_CONFIG[section];
    if (!cfg) { bar.innerHTML = ""; return; }

    // Total chip — FIXED, always shows full dataset size
    const selected = _opsKpiSelection[section];
    let html = cfg.showTotal === false ? "" : `<div class="ops-kpi-chip ops-kpi-chip-total" style="color:${cfg.totalColor};border-color:${cfg.totalColor};" aria-label="${cfg.totalLabel}: ${cfg.total()}">
        <span class="ops-kpi-chip-val">${cfg.total()}</span>
        <span class="ops-kpi-chip-lbl">${cfg.totalLabel}</span>
    </div>`;

    // Dynamic chips — count currently VISIBLE table rows matching condition
    const visRows = countRows || _visibleRows(section);
    cfg.chips.forEach(function(chip, index) {
        const count = chip.count ? chip.count() : visRows.filter(chip.match).length;
        html += `<button type="button" class="ops-kpi-chip ${selected === index ? "active" : ""}" style="color:${chip.color};border-color:${chip.color};" onclick="filterByKpi('${section}', ${index})" aria-pressed="${selected === index}">
            <span class="ops-kpi-chip-val">${count}</span>
            <span class="ops-kpi-chip-lbl">${chip.label}</span>
        </button>`;
    });

    bar.innerHTML = html;
}


async function showSection(section) {
    // A table request may still be downloading when the user returns to the
    // dashboard.  Invalidate/cancel it before changing the view so a late
    // PROD response cannot build thousands of hidden DOM rows and lock Edge.
    if (section !== "failure") {
        _failureTableRequest += 1;
        if (_failureTableAbortController) {
            _failureTableAbortController.abort();
            _failureTableAbortController = null;
        }
    }
    if (section === "support" && _opsKpiSelection.support === undefined) {
        _opsKpiSelection.support = 0;
    }
    if (section === "failure" && _opsKpiSelection.failure === undefined) {
        _opsKpiSelection.failure = 0;
    }
    if (section === "incident" && _opsKpiSelection.incident === undefined) {
        _opsKpiSelection.incident = 0;
    }
    // Hide all .operations-section elements
    document.querySelectorAll(".operations-section").forEach(el => {
        el.style.display = "none";
        el.removeAttribute("data-active");
    });
    // Deactivate all nav tab buttons (both .ops-tab and .tracker-btn)
    document.querySelectorAll(".ops-tab, .tracker-btn").forEach(b => b.classList.remove("active"));

    // dashboardSection is NOT in .operations-section — toggle it explicitly
    const dashEl = document.getElementById("dashboardSection");

    if (section === "dashboard") {
        // Restore dashboard: remove inline override so CSS (#dashboardSection { display:flex }) takes over
        if (dashEl) dashEl.style.display = "";
        const db = document.getElementById("dashboardToolbarBtn");
        if (db) db.classList.add("active");
        closeFlyPanel();
        // Dashboard counts are populated by loadOperationsDashboardData() and
        // refresh flows. Recalculating them here walks the complete failure
        // history synchronously, which can make this button appear hung.
        return;
    }

    // Hide dashboard when showing a table section
    if (dashEl) dashEl.style.display = "none";

    const sec = document.getElementById(section + "Section");
    const btn = document.getElementById(section + "ToolbarBtn");
    if (sec) {
        sec.style.display = "flex";
        sec.setAttribute("data-active", "true");
    }
    if (btn) btn.classList.add("active");

    // KPI chips in title bar
    renderKpiBar(section);

    // Build group options only after the shared mapping is available.
    await _OPS_GROUP_MAP_READY;

    // Build sidebar filters with correct defaults, wire onChange
    buildFilters(section);

    if (section === "support") {
        await loadSupportTableCategory("Action Required");
    } else if (section === "failure") {
        await loadFailureTableEnvironment("PROD");
        if (!document.getElementById("failureSection")?.hasAttribute("data-active")) return;
        populateServerDropdown();
    } else if (section === "incident") {
        await loadIncidentTableStatus("ON HOLD");
    } else {
        _opsRenderTable(section, OPS_DATA_MAP[section]?.() || []);
    }

    applyFilters();
}

let _supportTableRequest = 0;
async function loadSupportTableCategory(category) {
    const requested = category || "Action Required";
    const requestId = ++_supportTableRequest;
    updateStatus("Loading " + requested + " support emails...");
    try {
        const response = await fetch(
            "/api/operations-center/support-email-table?category=" + encodeURIComponent(requested)
        );
        const result = await response.json();
        if (!response.ok || !result.success) throw new Error(result.message || "Unable to load support emails");
        if (requestId !== _supportTableRequest) return;
        window.supportTableData = result.data || [];
        _opsRenderTable("support", window.supportTableData);
        applyFilters();
    } catch (error) {
        console.error(error);
        if (requestId === _supportTableRequest) updateStatus("Unable to load " + requested + " support emails");
    }
}

let _incidentTableRequest = 0;
async function loadIncidentTableStatus(status) {
    const requested = status || "ON HOLD";
    const requestId = ++_incidentTableRequest;
    updateStatus("Loading " + requested + " incidents...");
    try {
        const response = await fetch(
            "/api/operations-center/snow-incident-table?status=" + encodeURIComponent(requested)
        );
        const result = await response.json();
        if (!response.ok || !result.success) throw new Error(result.message || "Unable to load incidents");
        if (requestId !== _incidentTableRequest) return;
        window.incidentTableData = result.data || [];
        _opsRenderTable("incident", window.incidentTableData);
        applyFilters();
    } catch (error) {
        console.error(error);
        if (requestId === _incidentTableRequest) updateStatus("Unable to load " + requested + " incidents");
    }
}

let _failureTableRequest = 0;
let _failureTableAbortController = null;
async function loadFailureTableEnvironment(environment) {
    const requested = environment || "PROD";
    const requestId = ++_failureTableRequest;
    if (_failureTableAbortController) _failureTableAbortController.abort();
    const controller = new AbortController();
    _failureTableAbortController = controller;
    updateStatus("Loading " + requested + " failures...");
    try {
        const response = await fetch(
            "/api/operations-center/integration-failure-table?environment=" + encodeURIComponent(requested),
            { signal: controller.signal }
        );
        const result = await response.json();
        if (!response.ok || !result.success) throw new Error(result.message || "Unable to load failures");
        if (requestId !== _failureTableRequest ||
            !document.getElementById("failureSection")?.hasAttribute("data-active")) return;
        window.failureTableData = result.data || [];
        _opsRenderTable("failure", window.failureTableData);
        populateServerDropdown();
        applyFilters();
    } catch (error) {
        if (error.name === "AbortError") return;
        console.error(error);
        if (requestId === _failureTableRequest) updateStatus("Unable to load " + requested + " failures");
    } finally {
        if (_failureTableAbortController === controller) _failureTableAbortController = null;
    }
}


// ─────────────────────────────────────────────
//  DASHBOARD OVERVIEW — update counts from live data
// ─────────────────────────────────────────────
function updateDashboardCounts() {

    if (window.OPS_DATA_LOADING) return;

    const set = (id, val) => {
        const el = document.getElementById(id);
        if (el) el.textContent = val;
    };

    if (window.supportData) {
        const actionRequired = opsDashboardRangeRows(window.supportData, "kpi_days", "support").filter(
            x => String(x["Categories"] || x["Category"] || x.category || "").includes("Action Required")
        );
        set("dash-support-count", actionRequired.length);
        set("dash-pending-actions",
            actionRequired.length + " pending action" + (actionRequired.length !== 1 ? "s" : ""));
    }

    if (window.failureData) {
        const prodFailures = opsDashboardRangeRows(window.failureData, "kpi_days", "failure").filter(
            x => String(x["Environment"] || x.environment || "").toUpperCase() === "PROD"
        );
        set("dash-failure-count", prodFailures.length);
    }

    if (window.incidentData) {
        const onHold = opsDashboardRangeRows(window.incidentData, "kpi_days", "incident").filter(r => r.Status === "On Hold");
        set("dash-incident-count", onHold.length);
    }

    if (window.azureData) {
        const azureActive = opsDashboardRangeRows(window.azureData, "kpi_days", "azure").filter(
            r => !["closed", "resolved"].includes(String(r.Status || "").trim().toLowerCase())
        );
        set("dash-azure-count", azureActive.length);
    }

    if (window.ptcData) {
        const ptcDefault = opsDashboardRangeRows(window.ptcData, "kpi_days", "ptc").filter(
            r => r.Status === "Working" || r.Status === "On Hold" || r.Status === "Information Received"
        );
        set("dash-ptc-count", ptcDefault.length);
    }
}

function passesDateFilter(rowDate) {

    const filterType =
        document.getElementById(
            "dateFilterType"
        )?.value || "none";

    if(filterType === "none"){
        return true;
    }

    const recordDate = opsParseTableDate(rowDate);

    if(isNaN(recordDate)){
        return true;
    }

    if(filterType === "range"){

        const start =
            document.getElementById(
                "startDate"
            )?.value;

        const end =
            document.getElementById(
                "endDate"
            )?.value;

        if(start){

            if(
                recordDate <
                new Date(start)
            ){
                return false;
            }
        }

        if(end){

            const endDate =
                new Date(end);

            endDate.setHours(
                23,59,59,999
            );

            if(
                recordDate >
                endDate
            ){
                return false;
            }
        }

        return true;
    }

    if(filterType === "quick"){

        const qVal =
            document.getElementById(
                "quickDateFilter"
            )?.value || "7";

        const today = new Date();
        const cutoff = new Date();

        if (qVal === "today") {
            // Today only: same calendar day
            cutoff.setHours(0, 0, 0, 0);
            const todayEnd = new Date();
            todayEnd.setHours(23, 59, 59, 999);
            return recordDate >= cutoff && recordDate <= todayEnd;
        } else if (qVal === "yesterday_today") {
            cutoff.setDate(today.getDate() - 1);
            cutoff.setHours(0, 0, 0, 0);
        } else {
            const days = parseInt(qVal) || 7;
            cutoff.setDate(today.getDate() - days);
            cutoff.setHours(0, 0, 0, 0);
        }

        return recordDate >= cutoff;
    }

    return true;
}


function buildFilters(section){
    console.log(
        "buildFilters",
        section,
        window.supportData?.length
    );
    const container =
        document.getElementById(
            "dynamicFilters"
        );

    if(!container) return;

    let html = "";

    switch(section){

        case "support":

            html = `

                <div class="filter-group">

                    <div class="filter-label">
                        Date Filter
                    </div>

                    <select
                        id="dateFilterType"
                        class="sidebar-filter"
                        onchange="
                            var v=this.value;
                            var rs=document.getElementById('dateRangeSection');
                            var qs=document.getElementById('quickDateSection');
                            if(rs) rs.style.display=(v==='range')?'block':'none';
                            if(qs) qs.style.display=(v==='quick')?'block':'none';
                            applyFilters();
                        ">

                        <option value="none">
                            No Filter
                        </option>

                        <option value="range">
                            Date Range
                        </option>

                        <option value="quick">
                            Quick Select
                        </option>

                    </select>

                </div>

                <div
                    id="dateRangeSection"
                    class="date-sub-section">

                    <input
                        type="date"
                        id="startDate"
                        class="sidebar-date">

                    <input
                        type="date"
                        id="endDate"
                        class="sidebar-date">

                </div>

                <div
                    id="quickDateSection"
                    class="date-sub-section">

                    <select
                        id="quickDateFilter"
                        class="sidebar-filter">

                        <option value="today">
                            Today
                        </option>

                        <option value="yesterday_today" selected>
                            Today &amp; Yesterday
                        </option>

                        <option value="7">
                            Last 7 Days
                        </option>

                        <option value="30">
                            Last 30 Days
                        </option>

                        <option value="90">
                            Last 90 Days
                        </option>

                    </select>

                </div>

                <div class="filter-group">

                    <div class="filter-label">
                        Importance
                    </div>

                    <select
                        id="supportImportanceFilter"
                        class="sidebar-filter">

                        ${buildOptions(
                            getUniqueValues((window.supportData||[]).map(r=>({importance:r.importance||r["Importance"]||""})),"importance")
                        )}

                    </select>

                    <div class="filter-label">
                        Category
                    </div>

                    <select
                        id="supportCategoryFilter"
                        class="sidebar-filter">

                        ${buildOptions(
                            getUniqueValues((window.supportData||[]).map(r=>({category:r.category||r["Category"]||r["Categories"]||""})),"category")
                        )}

                    </select>

                </div>

            `;
            break;

        case "failure":

            html = `

                <div class="filter-group">

                    <div class="filter-label">
                        Date Filter
                    </div>

                    <select
                        id="dateFilterType"
                        class="sidebar-filter"
                        onchange="
                            var v=this.value;
                            var rs=document.getElementById('dateRangeSection');
                            var qs=document.getElementById('quickDateSection');
                            if(rs) rs.style.display=(v==='range')?'block':'none';
                            if(qs) qs.style.display=(v==='quick')?'block':'none';
                            applyFilters();
                        ">

                        <option value="none">
                            No Filter
                        </option>

                        <option value="range">
                            Date Range
                        </option>

                        <option value="quick">
                            Quick Select
                        </option>

                    </select>

                </div>

                <div
                    id="dateRangeSection"
                    class="date-sub-section">

                    <input
                        type="date"
                        id="startDate"
                        class="sidebar-date">

                    <input
                        type="date"
                        id="endDate"
                        class="sidebar-date">

                </div>

                <div
                    id="quickDateSection"
                    class="date-sub-section">

                    <select
                        id="quickDateFilter"
                        class="sidebar-filter">

                        <option value="today">
                            Today
                        </option>

                        <option value="yesterday_today" selected>
                            Today &amp; Yesterday
                        </option>

                        <option value="7">
                            Last 7 Days
                        </option>

                        <option value="30">
                            Last 30 Days
                        </option>

                        <option value="90">
                            Last 90 Days
                        </option>

                    </select>

                </div>

                <div class="filter-group">

                    <div class="filter-label">
                        Environment
                    </div>

                    <select
                        id="failureEnvironmentFilter"
                        class="sidebar-filter">

                        <option value="All">All</option>
                        <option value="PROD">PROD</option>
                        <option value="TEST">TEST</option>
                        <option value="TESTB">TESTB</option>
                        <option value="QA">QA</option>
                        <option value="QB">QB</option>
                        <option value="DEVA">DEVA</option>
                        <option value="DEVB">DEVB</option>
                        <option value="DEVC">DEVC</option>
                        <option value="MBM">MBM</option>
                        <option value="INT-VCE">INT-VCE</option>

                    </select>

                    <div class="filter-label">
                        Windchill Server
                    </div>

                    <select
                        id="failureServerFilter"
                        class="sidebar-filter">

                        <option value="All">All</option>

                    </select>

                </div>

            `;
            break;

        case "incident":

            html = `

                <div class="filter-group">

                    <div class="filter-label">
                        Date Filter
                    </div>

                    <select
                        id="dateFilterType"
                        class="sidebar-filter"
                        onchange="
                            var v=this.value;
                            var rs=document.getElementById('dateRangeSection');
                            var qs=document.getElementById('quickDateSection');
                            if(rs) rs.style.display=(v==='range')?'block':'none';
                            if(qs) qs.style.display=(v==='quick')?'block':'none';
                            applyFilters();
                        ">

                        <option value="none">
                            No Filter
                        </option>

                        <option value="range">
                            Date Range
                        </option>

                        <option value="quick">
                            Quick Select
                        </option>

                    </select>

                </div>

                <div
                    id="dateRangeSection"
                    class="date-sub-section">

                    <input
                        type="date"
                        id="startDate"
                        class="sidebar-date">

                    <input
                        type="date"
                        id="endDate"
                        class="sidebar-date">

                </div>

                <div
                    id="quickDateSection"
                    class="date-sub-section">

                    <select
                        id="quickDateFilter"
                        class="sidebar-filter">

                        <option value="today">
                            Today
                        </option>

                        <option value="yesterday_today" selected>
                            Today &amp; Yesterday
                        </option>

                        <option value="7">
                            Last 7 Days
                        </option>

                        <option value="30">
                            Last 30 Days
                        </option>

                        <option value="90">
                            Last 90 Days
                        </option>

                    </select>

                </div>

                <div class="filter-group">

                    <div class="filter-label">
                        Status
                    </div>

                    <select
                        id="incidentStatusFilter"
                        class="sidebar-filter">

                        ${buildOptions(
                            getUniqueValues(
                                incidentData,
                                "Status"
                            )
                        )}

                    </select>

                    <div class="filter-label">
                        Priority
                    </div>

                    <select
                        id="incidentPriorityFilter"
                        class="sidebar-filter">

                        ${buildOptions(
                            getUniqueValues(
                                incidentData,
                                "Priority"
                            )
                        )}

                    </select>

                    <div class="filter-label">
                        Group
                    </div>

                    <select id="incidentGroupFilter" class="sidebar-filter"
                            onchange="applyFilters()">
                        ${buildGroupOptions(window.incidentData||[])}
                    </select>

                    <div class="filter-label">
                        Assigned To
                    </div>

                    <select
                        id="incidentAssignedFilter"
                        class="sidebar-filter">

                        ${buildOptions(
                            getUniqueValues(
                                incidentData,
                                "Assigned To"
                            )
                        )}

                    </select>

                </div>

            `;
            break;

        case "azure":

            html = `

                <div class="filter-group">
                    <div class="filter-label">Type</div>
                    <select id="azureTypeFilter" class="sidebar-filter"
                            onchange="updateAzureStatusFilter(); applyFilters()">
                        <option value="All">All Types</option>
                        <option value="Bug">Bug</option>
                        <option value="User Story">User Story</option>
                    </select>
                </div>

                <div class="filter-group">
                    <div class="filter-label">Group</div>
                    <select id="azureGroupFilter" class="sidebar-filter"
                            onchange="applyFilters()">
                        ${buildGroupOptions(window.azureData||[])}
                    </select>
                </div>

                <div class="filter-group">

                    <div class="filter-label">
                        Date Filter
                    </div>

                    <select
                        id="dateFilterType"
                        class="sidebar-filter"
                        onchange="
                            var v=this.value;
                            var rs=document.getElementById('dateRangeSection');
                            var qs=document.getElementById('quickDateSection');
                            if(rs) rs.style.display=(v==='range')?'block':'none';
                            if(qs) qs.style.display=(v==='quick')?'block':'none';
                            applyFilters();
                        ">

                        <option value="none">
                            No Filter
                        </option>

                        <option value="range">
                            Date Range
                        </option>

                        <option value="quick">
                            Quick Select
                        </option>

                    </select>

                </div>

                <div
                    id="dateRangeSection"
                    class="date-sub-section">

                    <input
                        type="date"
                        id="startDate"
                        class="sidebar-date">

                    <input
                        type="date"
                        id="endDate"
                        class="sidebar-date">

                </div>

                <div
                    id="quickDateSection"
                    class="date-sub-section">

                    <select
                        id="quickDateFilter"
                        class="sidebar-filter">

                        <option value="today">
                            Today
                        </option>

                        <option value="yesterday_today" selected>
                            Today &amp; Yesterday
                        </option>

                        <option value="7">
                            Last 7 Days
                        </option>

                        <option value="30">
                            Last 30 Days
                        </option>

                        <option value="90">
                            Last 90 Days
                        </option>

                    </select>

                </div>

                <div class="filter-group">

                    <div class="filter-label">
                        Status
                    </div>

                    <select
                        id="azureStatusFilter"
                        class="sidebar-filter">

                        ${buildOptions(
                            getAzureStatusesForType(
                                window.azureData || [],
                                "All"
                            )
                        )}

                    </select>

                    <div class="filter-label">
                        Created By
                    </div>

                    <select
                        id="azureCreatedByFilter"
                        class="sidebar-filter">

                        ${buildOptions(
                            getUniqueValues(
                                azureData,
                                "Created By"
                            )
                        )}

                    </select>

                </div>

            `;
            break;

        case "ptc":

            html = `

                <div class="filter-group">

                    <div class="filter-label">
                        Date Filter
                    </div>

                    <select
                        id="dateFilterType"
                        class="sidebar-filter"
                        onchange="
                            var v=this.value;
                            var rs=document.getElementById('dateRangeSection');
                            var qs=document.getElementById('quickDateSection');
                            if(rs) rs.style.display=(v==='range')?'block':'none';
                            if(qs) qs.style.display=(v==='quick')?'block':'none';
                            applyFilters();
                        ">

                        <option value="none">
                            No Filter
                        </option>

                        <option value="range">
                            Date Range
                        </option>

                        <option value="quick">
                            Quick Select
                        </option>

                    </select>

                </div>

                <div
                    id="dateRangeSection"
                    class="date-sub-section">

                    <input
                        type="date"
                        id="startDate"
                        class="sidebar-date">

                    <input
                        type="date"
                        id="endDate"
                        class="sidebar-date">

                </div>

                <div
                    id="quickDateSection"
                    class="date-sub-section">

                    <select
                        id="quickDateFilter"
                        class="sidebar-filter">

                        <option value="today">
                            Today
                        </option>

                        <option value="yesterday_today" selected>
                            Today &amp; Yesterday
                        </option>

                        <option value="7">
                            Last 7 Days
                        </option>

                        <option value="30">
                            Last 30 Days
                        </option>

                        <option value="90">
                            Last 90 Days
                        </option>

                    </select>

                </div>

                <div class="filter-group">

                    <div class="filter-label">
                        Status
                    </div>

                    <select
                        id="ptcStatusFilter"
                        class="sidebar-filter">

                        <option value="__onhold_info__" selected>
                            Working + On Hold + Information Received
                        </option>

                        ${buildOptions(
                            getUniqueValues(
                                ptcData,
                                "Status"
                            )
                        )}

                    </select>

                    <div class="filter-label">
                        Group
                    </div>

                    <select id="ptcGroupFilter" class="sidebar-filter"
                            onchange="applyFilters()">
                        ${buildGroupOptions(window.ptcData||[])}
                    </select>

                    <div class="filter-label">
                        Created By
                    </div>

                    <select
                        id="ptcCreatedByFilter"
                        class="sidebar-filter">

                        ${buildOptions(
                            getUniqueValues(
                                ptcData,
                                "Created By"
                            )
                        )}

                    </select>

                </div>

            `;
            break;
    }

    container.innerHTML = html;
    if(section === "failure") {

        populateServerDropdown();

        document
            .getElementById(
                "failureEnvironmentFilter"
            )
            .addEventListener(
                "change",
                async event => {
                    _opsKpiSelection.failure = null;
                    await loadFailureTableEnvironment(event.target.value);
                }
            );
    }
    if(section === "support") {
        const categoryFilter = document.getElementById("supportCategoryFilter");
        if (categoryFilter) {
            categoryFilter.addEventListener("change", async event => {
                _opsKpiSelection.support = null;
                await loadSupportTableCategory(event.target.value === "All" ? "ALL" : event.target.value);
            });
        }
    }
    if(section === "incident") {
        const statusFilter = document.getElementById("incidentStatusFilter");
        if (statusFilter) {
            statusFilter.addEventListener("change", async event => {
                _opsKpiSelection.incident = null;
                const status = event.target.value === "All" ? "ALL" : event.target.value;
                await loadIncidentTableStatus(status);
            });
        }
    }
    
    // =========================================
    // DEFAULT FILTER VALUES
    // =========================================

    if(section === "support") {

        const importanceFilter =
            document.getElementById(
                "supportImportanceFilter"
            );

        const categoryFilter =
            document.getElementById(
                "supportCategoryFilter"
            );

        if(importanceFilter) {

            importanceFilter.value = "All";
        }

        if(categoryFilter) {
            console.log("[buildFilters] category options:", [...categoryFilter.options].map(o=>o.value));
            const actionOption =
                [...categoryFilter.options]
                    .find(option =>
                        option.value
                            .toLowerCase()
                            .includes("action required")
                    );

            if(actionOption) {
                categoryFilter.value = actionOption.value;
                console.log("[buildFilters] set category to:", categoryFilter.value);
            } else {
                console.log("[buildFilters] Action Required option NOT FOUND in dropdown");
            }
        }

        console.log("[buildFilters] calling applyFilters after support defaults");
        applyFilters();
    }


    // =========================================

    if(section === "failure") {

        const envFilter =
            document.getElementById(
                "failureEnvironmentFilter"
            );

        const serverFilter =
            document.getElementById(
                "failureServerFilter"
            );

        if(envFilter) {

            envFilter.value = "PROD";
        }

        if(serverFilter) {

            serverFilter.value = "All";
        }

        applyFilters();
    }

    if(section === "incident") {

        const statusFilter =
            document.getElementById(
                "incidentStatusFilter"
            );

        if(statusFilter) {
            // Default to "On Hold" — show active issues
            const onHoldOpt = [...statusFilter.options]
                .find(o => o.value.toLowerCase().includes("on hold"));
            if(onHoldOpt) {
                statusFilter.value = onHoldOpt.value;
            }
        }

        // The dashboard's active-incident KPI is an all-groups count. Start
        // the tracker with the same scope; otherwise a stale browser-selected
        // group/assignee can make (for example) 8 On Hold incidents look like
        // only 3 or 4. Users can still narrow these controls afterwards.
        ["incidentPriorityFilter", "incidentGroupFilter", "incidentAssignedFilter"]
            .forEach(id => {
                const filter = document.getElementById(id);
                if (filter && [...filter.options].some(option => option.value === "All")) {
                    filter.value = "All";
                }
            });

        applyFilters();
    }

    if(section === "ptc") {

        // Default: show active PTC cases, Created By = All
        const ptcStatus =
            document.getElementById("ptcStatusFilter");
        if(ptcStatus) {
            ptcStatus.value = "__onhold_info__";
        }

        const ptcCreatedBy =
            document.getElementById("ptcCreatedByFilter");
        if(ptcCreatedBy) {
            ptcCreatedBy.value = "All";
        }

        applyFilters();
    }
    
    container
        .querySelectorAll("select")
        .forEach(select => {

            select.addEventListener(
                "change",
                applyFilters
            );

        });
    }

function applyFilters() {

    // Use data-active attribute set by showSection — avoids browser style normalization
    // (browser writes "display: flex;" with space, so style*="display:flex" fails)
    const activeSection =
        document.querySelector(
            ".operations-section[data-active='true']"
        );

    console.log("[applyFilters] activeSection:", activeSection?.id || "NONE");
    if (!activeSection) return;

    const sectionId = activeSection.id;
    const rows = activeSection.querySelectorAll("tbody tr");
    console.log("[applyFilters] rows found:", rows.length, "section:", sectionId);

    let visibleCount = 0;
    const section = sectionId.replace("Section", "").toLowerCase();
    const baseVisibleRows = [];

    rows.forEach(row => {

        let visible = true;

        // SUPPORT
        if (sectionId === "supportSection") {

            const rowDate =
                row.cells[0].innerText.trim();

            if(!passesDateFilter(rowDate)){
                visible = false;
            }
            const importance =
                row.cells[3].innerText.trim();

            const category =
                row.cells[4].innerText.trim();

            const importanceFilter =
                document.getElementById(
                    "supportImportanceFilter"
                )?.value || "All";

            const categoryFilter =
                document.getElementById(
                    "supportCategoryFilter"
                )?.value || "All";

            if (visibleCount === 0) {
                console.log("[applyFilters] support sample - importance:", importance,
                    "| category:", category,
                    "| importanceFilter:", importanceFilter,
                    "| categoryFilter:", categoryFilter);
            }

            if (
                importanceFilter !== "All" &&
                importance !== importanceFilter
            ) {
                visible = false;
            }

            if (categoryFilter !== "All") {
                const categories =
                    category.split(",").map(v => v.trim());
                if (!categories.includes(categoryFilter)) {
                    visible = false;
                }
            }
        }

        // FAILURES
        else if (
            sectionId === "failureSection"
        ) {

            const rowDate =
                row.cells[0].innerText.trim();

            if(
                !passesDateFilter(rowDate)
            ){
                visible = false;
            }
            const environment =
                row.cells[4].innerText.trim();

            const server =
                row.cells[5].innerText.trim();

            const environmentFilter =
                document.getElementById(
                    "failureEnvironmentFilter"
                )?.value || "All";

            const serverFilter =
                document.getElementById(
                    "failureServerFilter"
                )?.value || "All";

            if (
                environmentFilter !== "All" &&
                environment !== environmentFilter
            ) {
                visible = false;
            }

            if (
                serverFilter !== "All" &&
                server !== serverFilter
            ) {
                visible = false;
            }
        }

        // INCIDENTS
        else if (
            sectionId === "incidentSection"
        ) {

            const rowDate =
                row.cells[6].innerText.trim();

            if(
                !passesDateFilter(rowDate)
            ){
                visible = false;
            }

            const status =
                row.cells[4].innerText.trim();

            const priority =
                row.cells[5].innerText.trim();

            const statusFilter =
                document.getElementById(
                    "incidentStatusFilter"
                )?.value || "All";

            const priorityFilter =
                document.getElementById(
                    "incidentPriorityFilter"
                )?.value || "All";

            if (
                statusFilter !== "All" &&
                status !== statusFilter
            ) {
                visible = false;
            }

            if (
                priorityFilter !== "All" &&
                priority !== priorityFilter
            ) {
                visible = false;
            }

            // Assigned To filter
            const assignedCell = row.cells[3]?.innerText.trim() || "";
            const assignedFilter =
                document.getElementById("incidentAssignedFilter")?.value || "All";
            if (assignedFilter !== "All") {
                if (assignedCell !== assignedFilter) {
                    visible = false;
                }
            }

            // Group filter (incident has no Created By column — Assigned To only)
            const incidentGrpFilter = document.getElementById("incidentGroupFilter")?.value || "All";
            if (incidentGrpFilter !== "All" && _getGroupFor(assignedCell) !== incidentGrpFilter) {
                visible = false;
            }
        }

        // AZURE
        else if (
            sectionId === "azureSection"
        ) {
            // Columns: 0=Number, 1=Type, 2=Description, 3=AssignedTo, 4=Status, 5=Priority, 6=CreatedBy, 7=Date
            const rowDate =
                row.cells[7]?.innerText.trim() || "";

            if(
                !passesDateFilter(rowDate)
            ){
                visible = false;
            }
            const itemType =
                row.cells[1]?.innerText.trim() || "";

            const status =
                row.cells[4]?.innerText.trim() || "";

            const createdBy =
                row.cells[6]?.innerText.trim() || "";

            const assignedTo =
                row.cells[3]?.innerText.trim() || "";

            const statusFilter =
                document.getElementById(
                    "azureStatusFilter"
                )?.value || "All";

            const typeFilter =
                document.getElementById(
                    "azureTypeFilter"
                )?.value || "All";

            const createdByFilter =
                document.getElementById(
                    "azureCreatedByFilter"
                )?.value || "All";

            if (typeFilter !== "All" && !itemType.includes(typeFilter)) {
                visible = false;
            }

            // Group filter — matches either Created By or Assigned To
            const grpFilter = document.getElementById("azureGroupFilter")?.value || "All";
            if (grpFilter !== "All" && !_rowMatchesGroup(createdBy, assignedTo, grpFilter)) {
                visible = false;
            }

            if (
                statusFilter !== "All" &&
                status !== statusFilter
            ) {
                visible = false;
            }

            if (
                createdByFilter !== "All" &&
                createdBy !== createdByFilter
            ) {
                visible = false;
            }
        }

        // PTC
        else if (
            sectionId === "ptcSection"
        ) {

            const rowDate =
                row.cells[6].innerText.trim();

            if(
                !passesDateFilter(rowDate)
            ){
                visible = false;
            }

            const status =
                row.cells[3].innerText.trim();

            const createdBy =
                row.cells[5].innerText.trim();

            const ptcAssignedTo =
                row.cells[2]?.innerText.trim() || "";

            const statusFilter =
                document.getElementById(
                    "ptcStatusFilter"
                )?.value || "All";

            const createdByFilter =
                document.getElementById(
                    "ptcCreatedByFilter"
                )?.value || "All";

            if (statusFilter === "__onhold_info__") {
                if (
                    status !== "Working" &&
                    status !== "On Hold" &&
                    status !== "Information Received"
                ) {
                    visible = false;
                }
            } else if (
                statusFilter !== "All" &&
                status !== statusFilter
            ) {
                visible = false;
            }

            if (
                createdByFilter !== "All" &&
                createdBy !== createdByFilter
            ) {
                visible = false;
            }

            // Group filter — matches either Created By or Assigned To
            const ptcGrpFilter = document.getElementById("ptcGroupFilter")?.value || "All";
            if (ptcGrpFilter !== "All" && !_rowMatchesGroup(createdBy, ptcAssignedTo, ptcGrpFilter)) {
                visible = false;
            }
        }

        const selectedKpi = _opsKpiSelection[section];
        if (Number.isInteger(selectedKpi)) {
            const chip = OPS_KPI_CONFIG[section]?.chips[selectedKpi];
            // A KPI is an exact lens over the full tracker dataset. Do not let
            // a section's opinionated defaults (PTC On Hold + Info Received,
            // SNOW On Hold, PROD environment, etc.) hide the selected status.
            visible = !!chip?.match?.(row);
        }

        if (visible) baseVisibleRows.push(row);

        row.style.display =
            visible ? "" : "none";

        if (visible) {
            visibleCount++;
        }

    });

    updateStatus(visibleCount + " records found");

    // Re-render dynamic KPI chips after filter (Total stays fixed, others count visible rows)
    if (activeSection) {
        if (OPS_KPI_CONFIG[section]) {
            renderKpiBar(section, baseVisibleRows);
        }
    }
}


// ── Preferences-driven per-tracker scheduler ──────────────────────────────────
// Replaces the old fixed 5-min setInterval (previously disabled for Outlook
// mode). Each tracker runs on its own recursive setTimeout so a preference
// change (interval, enabled, pause) takes effect on the tracker's next tick
// without a page reload. Background runs are silent (no page reload — see
// opsCollect/opsRefreshTrackerData silent param).
let _opsPrefs = null;

const OPS_FOOTER_IDS = {
    failure: "failureFooterTime",
    incident: "incidentFooterTime",
    azure: "azureFooterTime",
    ptc: "ptcFooterTime",
};

function opsFormatCompletionTime(raw) {
    if (!raw) return null;
    const value = String(raw).trim();
    if (value.includes(" CET") && value.includes(" IST")) return value;
    let parseValue = value
        .replace(/\s+CEST$/i, "+02:00")
        .replace(/\s+CET$/i, "+01:00")
        .replace(/\s+IST$/i, "+05:30")
        .replace(/\s+UTC$/i, "Z");
    const legacy = parseValue.match(/^(\d{1,2})\s+([A-Za-z]{3})\s+(\d{4}),\s+(\d{2}):(\d{2})$/);
    if (legacy) {
        const months = {Jan:"01",Feb:"02",Mar:"03",Apr:"04",May:"05",Jun:"06",Jul:"07",Aug:"08",Sep:"09",Oct:"10",Nov:"11",Dec:"12"};
        const month = months[legacy[2]];
        if (month) parseValue = `${legacy[3]}-${month}-${String(legacy[1]).padStart(2, "0")}T${legacy[4]}:${legacy[5]}:00+05:30`;
    } else {
        parseValue = parseValue.replace(" ", "T");
        if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?$/.test(parseValue)) parseValue += "+05:30";
    }
    const date = new Date(parseValue);
    if (Number.isNaN(date.getTime())) return null;
    const zoneParts = timeZone => Object.fromEntries(
        new Intl.DateTimeFormat("en-GB", {
            timeZone, day:"2-digit", month:"2-digit", year:"numeric",
            hour:"2-digit", minute:"2-digit", hour12:false
        }).formatToParts(date).map(({type, value}) => [type, value])
    );
    const eu = zoneParts("Europe/Berlin");
    const ist = zoneParts("Asia/Kolkata");
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    const previousDay = `${eu.year}-${eu.month}-${eu.day}` < `${ist.year}-${ist.month}-${ist.day}` ? " −1d" : "";
    return `${ist.day}-${months[Number(ist.month) - 1]}-${ist.year} · ${eu.hour}:${eu.minute} CET${previousDay} | ${ist.hour}:${ist.minute} IST`;
}

function _opsHtml(value) {
    return String(value == null ? "" : value)
        .replace(/&/g, "&amp;").replace(/</g, "&lt;")
        .replace(/>/g, "&gt;").replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

function _opsMiniStatusClass(status) {
    return String(status || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
}

function _renderOpsMiniCards(data) {
    const empty = '<div class="ops-notif-empty">No data loaded</div>';
    const failureBody = document.getElementById("failureMiniBody");
    const incidentBody = document.getElementById("incidentMiniBody");
    const azureBody = document.getElementById("azureMiniBody");
    const ptcBody = document.getElementById("ptcMiniBody");

    const failures = (data.failure_dashboard || []).slice(0, 15);
    if (failureBody) failureBody.innerHTML = failures.map(row => {
        const integration = row.Integration || row.integration || row.Target || "—";
        const objectNumber = row["Object Number"] || row.object_number || row.Object || "—";
        const shortObject = row._mini_id || objectNumber;
        const when = row._mini_date || row["Failure Time"] || row.failure_time || row.Time || "";
        const message = String(row["Error Message"] || row.error_message || row.Notes || "").slice(0, 80);
        return `<div class="ops-fail-item"><div class="ops-fail-row1">
            <span class="ops-fail-obj wc-open-link" title="${_opsHtml(objectNumber)} — click to open in Windchill" onclick="opsOpenInWindchill(decodeURIComponent('${encodeURIComponent(String(objectNumber))}'))">${_opsHtml(shortObject)}</span>
            <span class="ops-fail-target" title="${_opsHtml(integration)}">${_opsHtml(String(integration).split("-")[0])}</span>
            <span class="ops-fail-time">${_opsHtml(when)}</span></div>
            <div class="ops-fail-row2"><span class="ops-fail-badge">Failed</span><span class="ops-fail-msg">${_opsHtml(message)}</span></div></div>`;
    }).join("") || empty;

    function notificationRows(rows, kind, limit = 15) {
        const visibleRows = limit == null ? rows : rows.slice(0, limit);
        return visibleRows.map(row => {
            const status = row.Status || "";
            const number = row.Number || "";
            const person = row["Assigned To"] || "";
            const description = String(row.Title || row["Short Description"] || row.Summary || row.Description || "").slice(0, 100);
            const url = row.number_url || "#";
            const isStory = kind === "azure" && String(row.item_type || "").toLowerCase().includes("story");
            const type = kind === "azure" ? `<span class="ops-type-pill pill-${isStory ? "story" : "bug"}">${isStory ? "US" : "B"}</span>` : "";
            return `<div class="ops-notif-item ops-notif-${kind}"><div class="ops-notif-top">
                <span class="ops-notif-id">${type}<a href="${_opsHtml(url)}" target="_blank" class="notif-link ops-notif-num">${_opsHtml(row._mini_id || number)}</a></span>
                ${person ? `<span class="notif-person" title="${_opsHtml(person)}">${_opsHtml(person)}</span>` : ""}
                ${status ? `<span class="ops-status-pill ops-status-${_opsMiniStatusClass(status)}" title="${_opsHtml(status)}">${_opsHtml(status === "Information Received" ? "Info Received" : status === "Verification" ? "Verify" : status)}</span>` : ""}
                </div><div class="ops-notif-desc">${_opsHtml(description)}</div></div>`;
        }).join("") || empty;
    }

    if (incidentBody) incidentBody.innerHTML = notificationRows(data.incident_dashboard || [], "snow", null);
    if (azureBody) azureBody.innerHTML = notificationRows(data.azure_dashboard || [], "azure");
    if (ptcBody) ptcBody.innerHTML = notificationRows(data.ptc_dashboard || [], "ptc");
}

let _opsDashboardLoadInProgress = false;
async function loadOperationsDashboardData() {
    if (_opsDashboardLoadInProgress) return false;
    _opsDashboardLoadInProgress = true;
    const refreshButton = document.getElementById("opsRefreshDataBtn");
    if (refreshButton) {
        refreshButton.textContent = "\u23f3 Loading\u2026";
        refreshButton.disabled = true;
    }
    ["failureMiniBody", "incidentMiniBody", "azureMiniBody", "ptcMiniBody"].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.innerHTML = '<div class="ops-notif-empty">Loading data…</div>';
    });
    try {
        const response = await fetch("/api/operations-center/dashboard-data", { cache: "no-store" });
        const result = await response.json();
        if (!response.ok || !result.success) throw new Error(result.message || "Unable to load dashboard data");

        window.supportData = result.support_data || [];
        window.failureData = result.failure_data || [];
        window.incidentData = result.incident_data || [];
        window.azureData = result.azure_data || [];
        window.ptcData = result.ptc_data || [];
        window.dataSummary = result.summary || {};
        window.dataAges = result.data_ages || {};
        window.OPS_DATA_LOADING = false;

        updateDashboardCounts();
        const critical = document.getElementById("dash-critical-servers");
        if (critical) {
            const count = Number(window.dataSummary.critical_servers || 0);
            critical.textContent = count + " critical server" + (count === 1 ? "" : "s");
        }
        _renderOpsMiniCards(result);
        [["failureFooterTime", "failure"], ["incidentFooterTime", "incident"],
         ["azureFooterTime", "azure"], ["ptcFooterTime", "ptc"]].forEach(([id, key]) => {
            const el = document.getElementById(id);
            if (el) {
                const raw = window.dataAges[key];
                el.textContent = opsFormatCompletionTime(raw) || raw || "—";
            }
        });

        const active = document.querySelector(".operations-section[data-active='true']");
        if (active) {
            const section = active.id.replace(/Section$/, "");
            if (["azure", "ptc"].includes(section)) _opsRenderTable(section, OPS_DATA_MAP[section]() || []);
            renderKpiBar(section);
            applyFilters();
        }
        updateStatus("Dashboard data loaded");
        return true;
    } catch (error) {
        window.OPS_DATA_LOADING = false;
        console.error("Operations Center dashboard load failed:", error);
        ["failureMiniBody", "incidentMiniBody", "azureMiniBody", "ptcMiniBody"].forEach(id => {
            const el = document.getElementById(id);
            if (el) el.innerHTML = '<div class="ops-notif-empty">Unable to load data. Use Refresh Data to retry.</div>';
        });
        updateStatus("Dashboard data could not be loaded");
        return false;
    } finally {
        _opsDashboardLoadInProgress = false;
        if (refreshButton) {
            refreshButton.textContent = "\ud83d\udd04 Refresh Data";
            refreshButton.disabled = false;
        }
    }
}

function opsDashboardRangeRows(rows, key) {
    const tracker = arguments[2];
    const config = _opsPrefs?.dashboard_data_ranges?.[tracker] || {};
    const defaultDays = tracker === "failure" ? 7 : 0;
    const days = config.mode === "manual" ? Number(config[key] || 0) : defaultDays;
    if (!days) return rows || [];
    const cutoff = new Date();
    cutoff.setHours(0, 0, 0, 0);
    cutoff.setDate(cutoff.getDate() - days);
    const fields = ["raw_created_date", "Created Date", "created_date", "Date Received", "date_received", "Failure Time", "failure_time", "Opened", "opened_at", "Created", "created", "Modified Date", "modified_date"];
    return (rows || []).filter(row => {
        const raw = fields.map(field => row?.[field]).find(Boolean);
        if (!raw) return false;
        const date = opsParseTableDate(raw);
        return !Number.isNaN(date.getTime()) && date >= cutoff;
    });
}

function setOpsFooterTime(section, raw) {
    const formatted = opsFormatCompletionTime(raw);
    if (!formatted) return;
    const id = OPS_FOOTER_IDS[section];
    if (id) {
        const footer = document.getElementById(id);
        if (footer) footer.textContent = formatted;
    }
    try { localStorage.setItem("ops_ft_" + section, formatted); } catch (_) {}
}

function applyOpsCompletionTimes(times) {
    Object.entries(times || {}).forEach(([section, timestamp]) => setOpsFooterTime(section, timestamp));
}

async function syncOpsCompletionTimes() {
    try {
        const response = await fetch("/api/operations-center/completion-times", { cache: "no-store" });
        const result = await response.json();
        if (result.success) applyOpsCompletionTimes(result.completion_times);
    } catch (error) {
        console.error("[CompletionTimes] sync failed", error);
    }
}

window.addEventListener("storage", event => {
    if (!event.key || !event.key.startsWith("ops_ft_") || !event.newValue) return;
    const section = event.key.slice("ops_ft_".length);
    const id = OPS_FOOTER_IDS[section];
    const footer = id ? document.getElementById(id) : null;
    if (footer) footer.textContent = event.newValue;
});

// Incident and PTC refreshes first download their portal exports. Azure
// resolves live-API-vs-CSV-fallback
// inside load_azure_tracker() — none of these are Excel Power Query
// connections, so refreshing them just means re-reading whatever's on disk /
// the API right now via the plain dashboard-refresh endpoint. This replaces
// the old behaviour of launching Excel COM (refreshPowerQuery) for these
// three tiles, which only ever applied to operations_tracker.xlsx.
async function opsRefreshTrackerData(section, label, silent) {
    if (!silent) updateProcessingStatus(label, "Reading latest data…", "processing");
    try {
        // Retain the ServiceNow export in Downloads, merge its latest rows
        // into data/Snow.xlsx by Number, then reload the dashboard source.
        if (section === "incident") {
            if (!silent) updateProcessingStatus(label, "Downloading ServiceNow report…", "processing");
            const downloadResponse = await fetch("/api/operations-center/download-snow-report", { method: "POST" });
            const downloadResult = await downloadResponse.json();
            if (!downloadResponse.ok || !downloadResult.success) {
                throw new Error(downloadResult.message || "ServiceNow report download failed");
            }
            if (!silent) updateProcessingStatus("Downloaded", "Retained at " + downloadResult.file, "completed");
        }
        if (section === "ptc") {
            if (!silent) updateProcessingStatus(label, "Downloading PTC case export…", "processing");
            const downloadResponse = await fetch("/api/operations-center/download-ptc-report", { method: "POST" });
            const downloadResult = await downloadResponse.json();
            if (!downloadResponse.ok || !downloadResult.success) {
                throw new Error(downloadResult.message || "PTC case export failed");
            }
            // Reflect the actual successful automation completion immediately;
            // the following dashboard reload must not leave the old file time
            // visible while its response is being prepared.
            setOpsFooterTime("ptc", downloadResult.completed_at);
            if (!silent) updateProcessingStatus("Downloaded", "Saved to " + downloadResult.file, "completed");
        }
        const response = await fetch("/api/operations-center/refresh?tracker=" + encodeURIComponent(section), { cache: "no-store" });
        const result = await response.json();
        if (result.success) {
            window.supportData  = result.support_data;
            window.failureData  = result.failure_data;
            window.incidentData = result.incident_data;
            window.azureData    = result.azure_data;
            window.ptcData      = result.ptc_data;
            window.dataAges     = result.data_ages || window.dataAges || {};
            applyOpsCompletionTimes(result.completion_times);

            // The KPI reads from the refreshed tracker arrays, while the
            // dashboard mini-cards use their separately filtered datasets.
            // Rerender both from this same response so automation runs do not
            // leave the cards stale until a manual Refresh Data click.
            _renderOpsMiniCards(result);

            // Server-rendered mini-card footers do not rerender when the
            // in-memory tracker arrays change, so update the refreshed
            // tracker's timestamp explicitly.
            setOpsFooterTime(section, result.completed_at);

            if (silent) {
                console.log(`[AutoRefresh:${section}] refreshed at ` + new Date().toLocaleTimeString());
            } else {
                updateProcessingStatus("Completed", (result[section + "_data"] || []).length + " " + label.toLowerCase() + " loaded", "completed");
            }

            updateDashboardCounts();
            if (document.querySelector(".operations-section[data-active='true']")?.id === section + "Section") {
                _opsRenderTable(section, OPS_DATA_MAP[section] ? OPS_DATA_MAP[section]() : null);
                applyFilters();
            }
            if (_opsCurrentDetail === section) {
                opsOpenDetail(section);
            }
            return true;
        } else if (!silent) {
            updateProcessingStatus("Failed", result.message || "Refresh failed", "failed");
        }
        return false;
    } catch (error) {
        console.error(error);
        if (!silent) updateProcessingStatus("Failed", String(error), "failed");
        return false;
    }
}

const OPS_TRACKER_RUNNERS = {
    support:  () => opsCollect("support-emails", "collectSupportBtn", "Support Emails", true),
    failure:  () => opsCollect("integration-failures", "collectFailureBtn", "Integration Failures", true),
    incident: () => opsRefreshTrackerData("incident", "SNOW Incidents", true),
    azure:    () => opsRefreshTrackerData("azure", "Azure Bugs & Stories", true),
    ptc:      () => opsRefreshTrackerData("ptc", "PTC Cases", true),
};

let _opsRunAllInProgress = false;

async function runAllOpsAutomationNow() {
    if (opsAutomationBlocked("Full Operations Center automation") || _opsRunAllInProgress) return;

    const button = document.getElementById("opsRunNowBtn");
    const originalHtml = button ? button.innerHTML : "";
    _opsRunAllInProgress = true;
    if (button) {
        button.disabled = true;
        button.textContent = "⏳ Running…";
    }

    const entries = Object.entries(OPS_TRACKER_RUNNERS);
    const failed = [];
    try {
        for (let index = 0; index < entries.length; index += 1) {
            const [key, runTracker] = entries[index];
            const label = OPS_TRACKER_LABELS[key] || key;
            updateSegmentedAutomationProgress(
                `Running ${index + 1} of ${entries.length}`,
                `${label} automation is in progress…`,
                index,
                entries.length,
                "processing"
            );
            if (await runTracker() === false) failed.push(label);
        }

        if (failed.length) {
            updateSegmentedAutomationProgress(
                "Automation completed with errors",
                `Failed: ${failed.join(", ")}.`,
                entries.length,
                entries.length,
                "failed"
            );
        } else {
            updateSegmentedAutomationProgress(
                "Automation completed",
                "All Operations Center trackers have been run.",
                entries.length,
                entries.length,
                "completed"
            );
        }
    } catch (error) {
        console.error("[RunNow] full automation failed", error);
        updateSegmentedAutomationProgress("Automation failed", String(error), 0, entries.length, "failed");
    } finally {
        _opsRunAllInProgress = false;
        if (button) {
            button.disabled = false;
            button.innerHTML = originalHtml;
        }
    }
}

function opsTrackerIsActive(key) {
    if (!_opsPrefs || !_opsPrefs.automation || !_opsPrefs.automation.master_enabled) return false;
    const t = _opsPrefs.automation.trackers && _opsPrefs.automation.trackers[key];
    if (!t || !t.enabled) return false;
    if (t.paused_until && new Date(t.paused_until).getTime() > Date.now()) return false;
    return true;
}

function scheduleOpsTracker(key) {
    const runFn = OPS_TRACKER_RUNNERS[key];
    const tick = async () => {
        const t = _opsPrefs && _opsPrefs.automation && _opsPrefs.automation.trackers[key];
        if (opsTrackerIsActive(key)) {
            if (claimOpsBoundary(key)) {
                console.log(`[AutoRefresh:${key}] running at ` + new Date().toLocaleTimeString());
                try { await runFn(); } catch (e) { console.error(`[AutoRefresh:${key}]`, e); }
            }
        }
        const intervalMin = (t && t.interval_minutes) || 60;
        setTimeout(tick, opsMillisecondsUntilBoundary(intervalMin));
    };
    const initialTracker = _opsPrefs && _opsPrefs.automation && _opsPrefs.automation.trackers[key];
    const initialInterval = (initialTracker && initialTracker.interval_minutes) || 60;
    setTimeout(tick, opsMillisecondsUntilBoundary(initialInterval));
}

function opsMillisecondsUntilBoundary(intervalMinutes, nowMs = Date.now()) {
    const intervalMs = Math.max(1, Number(intervalMinutes) || 60) * 60 * 1000;
    const next = new Date(nowMs);
    next.setHours(0, 0, 0, 0);
    const elapsed = nowMs - next.getTime();
    next.setTime(next.getTime() + (Math.floor(elapsed / intervalMs) + 1) * intervalMs);
    return Math.max(1, next.getTime() - nowMs);
}

function claimOpsBoundary(key) {
    const now = new Date();
    const slot = `${now.getFullYear()}-${now.getMonth()}-${now.getDate()}-${now.getHours()}-${now.getMinutes()}`;
    const storageKey = `ops_boundary_slot_${key}`;
    if (localStorage.getItem(storageKey) === slot) return false;
    localStorage.setItem(storageKey, slot);
    return true;
}

function opsParseTableDate(value) {
    const raw = String(value || "").trim().replace(/ (CEST|CET|UTC)$/i, "");
    const standard = raw.match(/^(\d{1,2})-([A-Za-z]{3})-(\d{4})\s+(\d{1,2}):(\d{2})/);
    if (standard) {
        const months = {jan:0,feb:1,mar:2,apr:3,may:4,jun:5,jul:6,aug:7,sep:8,oct:9,nov:10,dec:11};
        const month = months[standard[2].toLowerCase()];
        if (month !== undefined) return new Date(Number(standard[3]), month, Number(standard[1]), Number(standard[4]), Number(standard[5]));
    }
    const numeric = raw.match(/^(\d{1,2})-(\d{1,2})-(\d{2})\s+(\d{1,2}):(\d{2})/);
    if (numeric) return new Date(2000 + Number(numeric[3]), Number(numeric[2]) - 1, Number(numeric[1]), Number(numeric[4]), Number(numeric[5]));
    return new Date(raw.replace(" ", "T"));
}

async function loadOpsPreferences() {
    try {
        const r = await fetch("/api/operations-center/preferences");
        const j = await r.json();
        if (j.success) _opsPrefs = j.preferences;
    } catch (e) { console.error("[Preferences] load failed", e); }
    Object.keys(OPS_TRACKER_RUNNERS).forEach(scheduleOpsTracker);
    syncOpsCompletionTimes();
    setInterval(syncOpsCompletionTimes, 15000);
    _renderOpsAutomationUI();
    _renderOpsFilteringUI();
    _applyOpsWidgetVisibility();
    _renderOpsDashboardUI();
}

// ── Dashboard tab — show/hide KPI tiles ──────────────────────────────────────
const OPS_WIDGET_LABELS = {
    kpi_support:  "Support Emails tile",
    kpi_failure:  "PROD Failures tile",
    kpi_incident: "SNOW Incidents tile",
    kpi_azure:    "Azure Bugs & Stories tile",
    kpi_ptc:      "PTC Cases tile",
};
const OPS_DASHBOARD_DEFAULT_LABELS = {
    support: "KPI and mini cards: all available history",
    failure: "KPI and mini cards: last 7 days",
    incident: "KPI and mini cards: all available tracker data",
    azure: "KPI and mini cards: all available tracker data",
    ptc: "KPI and mini cards: all available tracker data",
};

function _applyOpsWidgetVisibility() {
    const widgets = (_opsPrefs && _opsPrefs.dashboard_widgets) || {};
    document.querySelectorAll("[data-widget]").forEach(function(el) {
        const key = el.dataset.widget;
        el.style.display = (widgets[key] === false) ? "none" : "";
    });
}

async function _opsCloseWidget(key) {
    if (!_opsPrefs) _opsPrefs = {};
    if (!_opsPrefs.dashboard_widgets) _opsPrefs.dashboard_widgets = {};
    _opsPrefs.dashboard_widgets[key] = false;
    _applyOpsWidgetVisibility();
    try {
        const r = await fetch("/api/operations-center/preferences", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ dashboard_widgets: { [key]: false } })
        });
        const j = await r.json();
        if (j.success) { _opsPrefs = j.preferences; _renderOpsDashboardUI(); }
    } catch (e) { console.error("[Dashboard] close widget failed", e); }
}

function _renderOpsDashboardUI() {
    const el = document.getElementById("opsDashboardSectionBody");
    if (!el) return;
    const widgets = (_opsPrefs && _opsPrefs.dashboard_widgets) || {};
    const ranges = (_opsPrefs && _opsPrefs.dashboard_data_ranges) || {};
    const rangeRows = Object.entries(OPS_TRACKER_LABELS).map(function(entry) {
        const key = entry[0], label = entry[1], value = ranges[key] || {};
        const manual = value.mode === "manual";
        return '<div class="settings-subgroup ops-dashboard-range-row" data-tracker="' + key + '"><label class="settings-sublabel">' + label + '</label>'
            + '<select class="settings-input ops-range-mode" onchange="opsToggleRangeMode(this)"><option value="default"' + (!manual?' selected':'') + '>Default (current behavior)</option><option value="manual"' + (manual?' selected':'') + '>Manual</option></select>'
            + '<div class="ops-default-range-label settings-hint" style="margin:6px 0 0;' + (manual?'display:none;':'') + '">Default: ' + OPS_DASHBOARD_DEFAULT_LABELS[key] + '</div>'
            + '<div class="ops-manual-range-fields" style="' + (!manual?'display:none;':'') + '"><span class="settings-hint">KPI days</span><input type="number" class="settings-input ops-kpi-days" min="0" max="3650" value="' + (value.kpi_days || 0) + '" ' + (!manual?'disabled':'') + '>'
            + '<span class="settings-hint">Mini-card days</span><input type="number" class="settings-input ops-mini-days" min="0" max="3650" value="' + (value.mini_card_days || 0) + '" ' + (!manual?'disabled':'') + '></div></div>';
    }).join("");
    el.innerHTML = rangeRows + Object.keys(OPS_WIDGET_LABELS).map(function(key) {
        const visible = widgets[key] !== false;
        return '<label class="settings-radio-option" style="display:flex;align-items:center;gap:6px;">'
            + '<input type="checkbox" ' + (visible ? "checked" : "") + ' onchange="_opsSetWidgetVisible(\'' + key + '\', this.checked)"> '
            + OPS_WIDGET_LABELS[key] + '</label>';
    }).join("") + '<button class="settings-save-btn" style="margin-top:14px" onclick="_saveOpsDashboardRange()">Save dashboard settings</button>';
}

function opsToggleRangeMode(select) {
    const row = select.closest(".ops-dashboard-range-row");
    const manual = select.value === "manual";
    row.querySelector(".ops-default-range-label").style.display = manual ? "none" : "";
    row.querySelector(".ops-manual-range-fields").style.display = manual ? "" : "none";
    row.querySelectorAll("input").forEach(input => { input.disabled = !manual; });
}

async function _saveOpsDashboardRange() {
    const dashboard_data_ranges = {};
    for (const row of document.querySelectorAll(".ops-dashboard-range-row")) {
        const mode = row.querySelector(".ops-range-mode").value;
        const kpi_days = Number(row.querySelector(".ops-kpi-days").value);
        const mini_card_days = Number(row.querySelector(".ops-mini-days").value);
        if (![kpi_days, mini_card_days].every(v => Number.isInteger(v) && v >= 0 && v <= 3650)) return;
        dashboard_data_ranges[row.dataset.tracker] = {mode, kpi_days, mini_card_days};
    }
    const r = await fetch("/api/operations-center/preferences", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({dashboard_data_ranges})});
    const j = await r.json();
    if (j.success) { _opsPrefs = j.preferences; location.reload(); }
}

async function _opsSetWidgetVisible(key, visible) {
    if (!_opsPrefs) _opsPrefs = {};
    if (!_opsPrefs.dashboard_widgets) _opsPrefs.dashboard_widgets = {};
    _opsPrefs.dashboard_widgets[key] = visible;
    _applyOpsWidgetVisibility();
    try {
        const r = await fetch("/api/operations-center/preferences", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ dashboard_widgets: { [key]: visible } })
        });
        const j = await r.json();
        if (j.success) _opsPrefs = j.preferences;
    } catch (e) { console.error("[Dashboard] save widget visibility failed", e); }
}
loadOpsPreferences();

// ── KPI tile click — gated by preferences ────────────────────────────────────
function opsKpiClick(section, automationFn) {
    const kc = (_opsPrefs && _opsPrefs.kpi_click) || { trigger_automation: true, open_table: true };
    if (kc.open_table !== false) showSection(section);
    if (kc.trigger_automation !== false && typeof automationFn === "function") automationFn();
}

const OPS_TRACKER_LABELS = {
    support:  "Support Emails",
    failure:  "PROD Failures",
    incident: "SNOW Incidents",
    azure:    "Azure Bugs & Stories",
    ptc:      "PTC Cases",
};

// Trackers that support a per-tracker date-range preset on top of the
// shared "Records to collect" count cap (Outlook-backed collectors only).
const OPS_DATE_PRESET_TRACKERS = ["support", "failure"];
const OPS_DATE_PRESETS = [
    ["none",         "None — most recent by count only"],
    ["last_7_days",  "Last 7 Days"],
    ["last_30_days", "Last 30 Days"],
    ["last_60_days", "Last 60 Days"],
    ["last_90_days", "Last 90 Days"],
    ["this_week",    "This Week"],
    ["last_week",    "Last Week"],
    ["this_month",   "This Month"],
    ["last_month",   "Last Month"],
];

async function _opsResumeTracker(key) {
    try {
        const r = await fetch("/api/operations-center/preferences", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ automation: { trackers: { [key]: { paused_until: null } } } })
        });
        const j = await r.json();
        if (j.success) _opsPrefs = j.preferences;
    } catch (e) { console.error("[Preferences] resume failed", e); }
    _renderOpsAutomationUI();
}

async function _opsPauseTracker(key, minutes) {
    if (!minutes) return;
    const paused_until = new Date(Date.now() + Number(minutes) * 60000).toISOString();
    try {
        const r = await fetch("/api/operations-center/preferences", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ automation: { trackers: { [key]: { paused_until } } } })
        });
        const j = await r.json();
        if (j.success) _opsPrefs = j.preferences;
    } catch (e) { console.error("[Preferences] pause failed", e); }
    _renderOpsAutomationUI();
}

function _opsAutomationFormHtml() {
    const p = _opsPrefs || { automation: { master_enabled: true, trackers: {} }, kpi_click: { trigger_automation: true, open_table: true } };
    const trackers = p.automation.trackers || {};
    const rows = Object.keys(OPS_TRACKER_LABELS).map(function(key) {
        const t = trackers[key] || {};
        const pausedActive = t.paused_until && new Date(t.paused_until).getTime() > Date.now();
        const pausedText = pausedActive
            ? "Paused until " + new Date(t.paused_until).toLocaleTimeString("en-GB", {hour:"2-digit",minute:"2-digit"})
            : "";
        const activePreset = t.date_range_preset || "none";
        const presetHtml = OPS_DATE_PRESET_TRACKERS.indexOf(key) === -1 ? "" :
            '<div style="margin-top:6px;">'
            + '<div style="font-size:10px;color:#6b7280;margin-bottom:3px;">Date range</div>'
            + OPS_DATE_PRESETS.map(function(preset) {
                return '<label class="settings-radio-option" style="gap:5px;font-size:11px;display:inline-flex;align-items:center;margin-right:10px;">'
                    + '<input type="radio" name="ops-pref-date-preset-' + key + '" value="' + preset[0] + '" '
                    + (activePreset === preset[0] ? "checked" : "") + '> ' + preset[1]
                    + '</label>';
            }).join("")
            + '</div>';
        return '<div class="ops-pref-row" data-tracker="' + key + '" style="border:1px solid #e5e7eb;border-radius:8px;padding:8px 10px;margin-bottom:8px;">'
            + '<label style="font-size:12px;font-weight:600;display:flex;align-items:center;gap:6px;">'
            + '<input type="checkbox" class="ops-pref-enabled" ' + (t.enabled ? "checked" : "") + '> ' + OPS_TRACKER_LABELS[key]
            + '</label>'
            + '<div style="display:flex;align-items:center;gap:6px;margin-top:6px;font-size:11px;">'
            + '<span>Every</span>'
            + '<input type="number" class="ops-pref-interval" min="5" step="5" value="' + (t.interval_minutes || 60) + '" style="width:56px;">'
            + '<span>min</span>'
            + '<select class="ops-pref-pause" style="margin-left:auto;font-size:11px;" onchange="_opsPauseTracker(\'' + key + '\', this.value)">'
            + '<option value="">Pause…</option>'
            + '<option value="30">30 min</option>'
            + '<option value="60">1 hour</option>'
            + '<option value="240">4 hours</option>'
            + '</select>'
            + (pausedActive ? '<button type="button" class="orm-btn orm-btn-secondary" style="padding:2px 8px;" onclick="_opsResumeTracker(\'' + key + '\')">Resume</button>' : '')
            + '</div>'
            + presetHtml
            + (pausedText ? '<div style="font-size:10px;color:#d97706;margin-top:4px;">' + pausedText + '</div>' : '')
            + '</div>';
    }).join("");

    return `
      <label class="orm-chk" style="display:flex;align-items:center;gap:6px;">
        <input type="checkbox" id="ops-pref-master" ${p.automation.master_enabled !== false ? "checked" : ""}> Automation Enabled (all trackers)
      </label>
      <div class="orm-field-row" style="margin-top:8px;align-items:center;gap:8px;">
        <label class="orm-label" style="margin:0;">Records to collect</label>
        <input type="number" id="ops-pref-records-limit" min="50" step="50" value="${p.automation.records_limit || 500}" style="width:90px;font-size:11px;">
      </div>
      <div style="font-size:10px;color:#6b7280;margin:2px 0 8px;">How many items to pull from Outlook per collection run (Support Emails / PROD Failures), and how many history rows to load for display &amp; filtering. Raise this if a high-volume period (e.g. a weekend outage) produced more rows than the default — otherwise a "Last 90 Days" filter can come up empty even though the data exists in history.</div>
      <div id="opsPrefTrackerRows" style="margin-top:8px;">${rows}</div>
      <div class="orm-field-row" style="margin-top:4px;flex-direction:column;align-items:flex-start;gap:6px;">
        <label class="orm-chk"><input type="checkbox" id="ops-pref-kpi-trigger" ${p.kpi_click.trigger_automation !== false ? "checked" : ""}> Trigger automation on KPI click</label>
        <label class="orm-chk"><input type="checkbox" id="ops-pref-kpi-open" ${p.kpi_click.open_table !== false ? "checked" : ""}> Open table on KPI click</label>
      </div>
      <button class="settings-save-btn" style="margin-top:14px;" onclick="_saveOpsPreferences()">💾 Save Automation</button>`;
}

function _renderOpsAutomationUI() {
    var el = document.getElementById("opsAutomationSectionBody");
    if (el) el.innerHTML = _opsAutomationFormHtml();
}

function _collectOpsPreferencesFromUI() {
    const trackers = {};
    document.querySelectorAll("#opsPrefTrackerRows .ops-pref-row").forEach(function(row) {
        const key = row.dataset.tracker;
        const existing = (_opsPrefs && _opsPrefs.automation.trackers[key]) || {};
        trackers[key] = {
            enabled: row.querySelector(".ops-pref-enabled").checked,
            interval_minutes: Number(row.querySelector(".ops-pref-interval").value) || existing.interval_minutes || 60,
            paused_until: existing.paused_until || null
        };
        if (OPS_DATE_PRESET_TRACKERS.indexOf(key) !== -1) {
            const checkedPreset = row.querySelector('input[name="ops-pref-date-preset-' + key + '"]:checked');
            trackers[key].date_range_preset = checkedPreset ? checkedPreset.value : (existing.date_range_preset || "none");
        }
    });
    return {
        automation: {
            master_enabled: document.getElementById("ops-pref-master")?.checked ?? true,
            records_limit: Number(document.getElementById("ops-pref-records-limit")?.value) || 500,
            trackers: trackers
        },
        kpi_click: {
            trigger_automation: document.getElementById("ops-pref-kpi-trigger")?.checked ?? true,
            open_table: document.getElementById("ops-pref-kpi-open")?.checked ?? true
        }
    };
}

async function _saveOpsPreferences() {
    const payload = _collectOpsPreferencesFromUI();
    try {
        const r = await fetch("/api/operations-center/preferences", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });
        const j = await r.json();
        if (j.success) {
            _opsPrefs = j.preferences;
            _renderOpsAutomationUI();
            _showToast("✅ Automation preferences saved", "success");
        }
    } catch (e) { console.error("[Preferences] save failed", e); }
}

// ── Filtering tab — user-defined output filters per tracker ─────────────────
const OPS_FILTER_OPS = [
    { value: "contains",     label: "contains" },
    { value: "not_contains", label: "does not contain" },
    { value: "equals",       label: "equals" },
    { value: "not_equals",   label: "does not equal" },
];

function _opsFilteringFormHtml() {
    const filters = (_opsPrefs && _opsPrefs.custom_filters) || [];
    const trackerOptions = Object.keys(OPS_TRACKER_LABELS)
        .map(k => `<option value="${k}">${OPS_TRACKER_LABELS[k]}</option>`).join("");
    const opOptions = OPS_FILTER_OPS
        .map(o => `<option value="${o.value}">${o.label}</option>`).join("");

    const rows = filters.map(function(f, i) {
        return '<div class="ops-pref-row" data-index="' + i + '" style="display:flex;gap:6px;align-items:center;margin-bottom:6px;">'
            + '<select class="ops-filter-tracker" style="font-size:11px;">' + trackerOptions.replace(
                '<option value="' + f.tracker + '">', '<option value="' + f.tracker + '" selected>') + '</select>'
            + '<input type="text" class="ops-filter-field" placeholder="field, e.g. Status" value="' + (f.field || "") + '" style="width:110px;font-size:11px;">'
            + '<select class="ops-filter-op" style="font-size:11px;">' + opOptions.replace(
                '<option value="' + f.op + '">', '<option value="' + f.op + '" selected>') + '</select>'
            + '<input type="text" class="ops-filter-value" placeholder="value" value="' + (f.value || "") + '" style="width:100px;font-size:11px;">'
            + '<button type="button" class="orm-btn orm-btn-secondary" style="padding:2px 8px;" onclick="_opsRemoveFilterRow(this)">✕</button>'
            + '</div>';
    }).join("");

    return `
      <div id="opsFilterRows">${rows}</div>
      <button type="button" class="orm-btn orm-btn-secondary" style="margin-top:4px;" onclick="_opsAddFilterRow()">+ Add filter</button>
      <div><button class="settings-save-btn" style="margin-top:14px;" onclick="_saveOpsFilters()">💾 Save Filters</button></div>`;
}

function _opsAddFilterRow() {
    if (!_opsPrefs) _opsPrefs = { custom_filters: [] };
    if (!_opsPrefs.custom_filters) _opsPrefs.custom_filters = [];
    _opsPrefs.custom_filters.push({ tracker: Object.keys(OPS_TRACKER_LABELS)[0], field: "", op: "contains", value: "" });
    _renderOpsFilteringUI();
}

function _opsRemoveFilterRow(btn) {
    const row = btn.closest(".ops-pref-row");
    const index = Number(row.dataset.index);
    _opsPrefs.custom_filters.splice(index, 1);
    _renderOpsFilteringUI();
}

function _renderOpsFilteringUI() {
    var el = document.getElementById("opsFilteringSectionBody");
    if (el) el.innerHTML = _opsFilteringFormHtml();
}

function _collectOpsFiltersFromUI() {
    const filters = [];
    document.querySelectorAll("#opsFilterRows .ops-pref-row").forEach(function(row) {
        filters.push({
            tracker: row.querySelector(".ops-filter-tracker").value,
            field:   row.querySelector(".ops-filter-field").value.trim(),
            op:      row.querySelector(".ops-filter-op").value,
            value:   row.querySelector(".ops-filter-value").value,
        });
    });
    return filters.filter(f => f.field);
}

async function _saveOpsFilters() {
    const custom_filters = _collectOpsFiltersFromUI();
    try {
        const r = await fetch("/api/operations-center/preferences", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ custom_filters })
        });
        const j = await r.json();
        if (j.success) {
            _opsPrefs = j.preferences;
            _renderOpsFilteringUI();
            _showToast("✅ Filters saved", "success");
        }
    } catch (e) { console.error("[Filters] save failed", e); }
}

async function loadIncidentTracker() {

    try {

        const response =
            await fetch(
                "/api/operations-center/refresh"
            );

        const result =
            await response.json();

        if (!result.success) {

            updateProcessingStatus(
                "Failed",
                result.message || "Unable to load failures",
                "failed"
            );

            return;
        }

        const incidentData =
            result.incident_data || [];

        const tbody =
            document.querySelector(
                "#incidentSection tbody"
            );

        if (!tbody) {
            return;
        }

        tbody.innerHTML = "";

        incidentData.forEach(row => {

            tbody.innerHTML += `

                <tr>

                    <td>${row["Number"] || ""}</td>

                    <td>${row["Vendor Ticket"] || ""}</td>

                    <td>${row["Description"] || ""}</td>

                    <td>${row["Assigned To"] || ""}</td>

                    <td>${row["Status"] || ""}</td>

                    <td>${row["Priority"] || ""}</td>

                    <td>${row["Created Date"] || ""}</td>

                </tr>

            `;
        });

        updateStatus(
            incidentData.length +
            " incidents found"
        );

    }

    catch(error) {

        console.error(error);

        updateStatus(
            "Incident load failed"
        );
    }
}

document.addEventListener(
    "DOMContentLoaded",
    async () => {

        loadRefreshStatus();

        // Register apply-filters button
        const applyBtn =
            document.querySelector(
                ".btn-apply-filters"
            );

        if (applyBtn) {

            applyBtn.addEventListener(
                "click",
                applyFilters
            );
        }

        // Show Dashboard tab by default — do NOT load support/failures
        // Those are loaded lazily when the user clicks their tab.
        await showSection("dashboard");
        loadOperationsDashboardData();
    }
);



async function loadRefreshStatus() {

    try {

        const response = await fetch(
            "/api/refresh-status"
        );

        const data = await response.json();

        const el =
            document.getElementById(
                "lastRefreshTime"
            );

        if (el) {

            el.textContent =
                `Last Refresh: ${data.last_refresh}`;
        }

    } catch (err) {

        console.error(err);
    }
}

window.clearWorkspace = function () {

    Object.keys(_opsKpiSelection).forEach(section => {
        _opsKpiSelection[section] = null;
    });

    // reset dropdowns
    document
        .querySelectorAll(".sidebar-filter")
        .forEach(filter => {
            filter.value = "All";
        });

    document
        .querySelectorAll(
            '.sidebar-date'
        )
        .forEach(input => {

            input.value = '';

        });

    const type =
        document.getElementById(
            "dateFilterType"
        );

    if(type){
        type.value = "none";
    }
    
    const range =
        document.getElementById(
            "dateRangeSection"
        );

    const quick =
        document.getElementById(
            "quickDateSection"
        );

    if(range){
        range.style.display = "none";
    }

    if(quick){
        quick.style.display = "none";
    }    
    

    // show all rows in current tracker
    document
        .querySelectorAll(
            ".operations-section tbody tr"
        )
        .forEach(row => {
            row.style.display = "";
        });

    updateProcessingStatus(
        "Ready",
        "",
        "completed"
    );

    console.log(
        "Operations Center workspace cleared"
    );
};


// updateKpis — replaced by renderKpiBar; kept as stub to avoid ReferenceError
function updateKpis(section) { renderKpiBar(section); }

async function loadSupportEmails() {

    try {

        updateProcessingStatus(
            "Support Emails",
            "Connecting to Outlook...",
            "processing"
        );

        const response =
            await fetch(
                "/api/operations-center/support-emails"
            );

        const result =
            await response.json();
        
        console.log("SUPPORT EMAIL SAMPLE:", result.data[0]);
        console.log("SUPPORT EMAIL COUNT:", result.data.length);

        if (!result.success) {

            updateStatus(
                result.message
            );

            return;
        }

        const tbody =
            document.getElementById(
                "supportTableBody"
            );

        if (!tbody) return;

        tbody.innerHTML = "";

        let pendingCount = 0;

        result.data.forEach(row => {

            if (
                row.category &&
                row.category.includes(
                    "Action Required"
                )
            ) {
                pendingCount++;
            }

            tbody.innerHTML += `

                <tr>

                    <td>${row.date_received || ""}</td>

                    <td>${row.name || ""}</td>

                    <td>${row.subject || ""}</td>

                    <td>${row.importance || ""}</td>

                    <td>${row.category || ""}</td>

                </tr>

            `;
        });

        const supportCard =
            document.getElementById(
                "supportCountCard"
            );

        if (supportCard) {

            supportCard.innerText =
                result.data.length;
        }

        const pendingCard =
            document.getElementById(
                "pendingActionCard"
            );

        if (pendingCard) {

            pendingCard.innerText =
                pendingCount;
        }

        updateProcessingStatus(
            "Completed",
            result.data.length +
            " support emails loaded",
            "completed"
        );

        window.supportData = result.data || [];
        
        console.log(
            "WINDOW SUPPORT DATA:",
            window.supportData
        );
        
        if (
            document
                .getElementById("supportSection")
                .style.display === "flex"
        ) {
            buildFilters("support");
            applyFilters();
        }
        updateKpis("support");
    }

    catch(error) {

        console.error(error);

        updateProcessingStatus(
            "Failed",
            "Support email load failed",
            "failed"
        );
    }
}



async function loadIntegrationFailures() {

    try {

        updateProcessingStatus(
            "Integration Failures",
            "Loading RAPID / ODC failures...",
            "processing"
        );

        const response =
            await fetch(
                "/api/operations-center/integration-failures"
            );

        const result =
            await response.json();

        if (!result.success) {

            updateProcessingStatus(
                "Failed",
                result.message ||
                "Unable to load failures",
                "failed"
            );
            
            return;
        }

        const tbody =
            document.getElementById(
                "failureTableBody"
            );

        if (!tbody) return;

        tbody.innerHTML = "";

        result.data.forEach(row => {

            tbody.innerHTML += `

                <tr>

                    <td>${row["Failure Time"] || ""}</td>

                    <td>${row["Integration"] || ""}</td>

                    <td>${row["Object Number"] || ""}</td>

                    <td>${row["Error Message"] || ""}</td>

                    <td>${row["Environment"] || ""}</td>

                    <td>${row["Windchill Server"] || ""}</td>

                </tr>

            `;

        });

        updateProcessingStatus(
            "Completed",
            result.data.length +
            " integration failures loaded",
            "completed"
        );

        const failFooterEl = document.getElementById("failureFooterTime");
        if (failFooterEl) {
            failFooterEl.textContent = opsFormatCompletionTime(new Date().toISOString());
        }

        populateFailureFiltersFromTable();

        if (
            document
                .getElementById("failureSection")
                .style.display === "flex"
        ) {
            buildFilters("failure");
            populateFailureFiltersFromTable();
            applyFilters();
        }
    }

    catch(error) {

        console.error(error);

        updateProcessingStatus(
            "Failed",
            "Integration failure load failed",
            "failed"
        );
    }
}

function populateFailureFiltersFromTable() {

    const envSet = new Set();
    const serverSet = new Set();

    document
        .querySelectorAll(
            "#failureTableBody tr"
        )
        .forEach(row => {

            envSet.add(
                row.cells[4].innerText.trim()
            );

            serverSet.add(
                row.cells[5].innerText.trim()
            );
        });

    const envDropdown =
        document.getElementById(
            "failureEnvironmentFilter"
        );

    const serverDropdown =
        document.getElementById(
            "failureServerFilter"
        );

    if(envDropdown){

        envDropdown.innerHTML =
            '<option value="All">All</option>';

        [...envSet]
            .sort()
            .forEach(env => {

                envDropdown.innerHTML +=
                    `<option value="${env}">
                        ${env}
                    </option>`;
            });
    }

    if(serverDropdown){

        serverDropdown.innerHTML =
            '<option value="All">All</option>';

        [...serverSet]
            .sort()
            .forEach(server => {

                serverDropdown.innerHTML +=
                    `<option value="${server}">
                        ${server}
                    </option>`;
            });
    }
}

function exportCurrentViewCSV() {

    const activeSection =
        document.querySelector(
            ".operations-section[data-active='true']"
        );

    if(!activeSection) {
        return;
    }

    const table =
        activeSection.querySelector(
            "table"
        );

    if(!table) {
        return;
    }

    let csv = [];

    table.querySelectorAll("tr")
        .forEach(row => {

            let rowData = [];

            row.querySelectorAll("th,td")
                .forEach(cell => {

                    rowData.push(
                        '"' +
                        cell.innerText
                            .replace(/"/g,'""') +
                        '"'
                    );

                });

            csv.push(
                rowData.join(",")
            );
        });

    // Leading BOM so Excel detects UTF-8 instead of guessing cp1252 and
    // mangling em-dashes/ellipses (e.g. "—" -> "â€"") in cell text.
    const blob =
        new Blob(
            ["﻿" + csv.join("\n")],
            {type:"text/csv;charset=utf-8;"}
        );

    const url =
        URL.createObjectURL(blob);

    const a =
        document.createElement("a");

    a.href = url;

    a.download =
        "operations_export.csv";

    document.body.appendChild(a);

    a.click();

    document.body.removeChild(a);

    URL.revokeObjectURL(url);
}

async function exportCurrentViewXLSX() {

    try {

        const activeSection =
            document.querySelector(
                ".operations-section[data-active='true']"
            );

        if (!activeSection) {

            alert(
                "No active tracker found."
            );

            return;
        }

        const tracker =
            activeSection.id
                .replace("Section", "");

        const table =
            activeSection.querySelector(
                "table"
            );

        const headers = [];

        table.querySelectorAll(
            "thead th"
        ).forEach(th => {

            headers.push(
                th.innerText.trim()
            );

        });

        const rows = [];

        table.querySelectorAll(
            "tbody tr"
        ).forEach(tr => {

            if (
                tr.style.display === "none"
            ) {
                return;
            }

            const row = {};

            tr.querySelectorAll("td")
                .forEach(
                    (td, index) => {

                        row[
                            headers[index]
                        ] =
                            td.innerText.trim();

                    }
                );

            rows.push(row);

        });

        if (rows.length === 0) {

            alert(
                "No records to export."
            );

            return;
        }

        updateStatus(
            "Creating Excel export..."
        );

        const response =
            await fetch(
                "/api/operations-center/export",
                {
                    method: "POST",

                    headers: {
                        "Content-Type":
                        "application/json"
                    },

                    body: JSON.stringify({

                        tracker: tracker,

                        rows: rows

                    })
                }
            );

        if (!response.ok) {

            const msg = await response.text();

            throw new Error(msg);
        }

        const blob = await response.blob();

        const url =
            window.URL.createObjectURL(
                blob
            );

        const a =
            document.createElement("a");

        a.href = url;

        a.download =
            `${tracker}.xlsx`;

        document.body.appendChild(a);

        a.click();

        a.remove();

        window.URL.revokeObjectURL(
            url
        );

        updateStatus(
            rows.length +
            " rows exported"
        );

    }

    catch(error) {

        console.error(error);

        updateStatus(
            "Export failed"
        );
    }
}
// =============================================================================
//  REPORTS ADDON — Daily Report, Weekly Report, Summary Report,
//                  Date-Range Report, Multi-sheet Excel, PDF, Settings
//  Appended to operations_center.js — zero changes to existing functions
// =============================================================================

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

// ── Settings store ────────────────────────────────────────────────────────────
var _OPS_SETTINGS = (function() {
    var defaults = {
        theme          : "light",
        defaultDateRange: "today_yesterday",
        alertThresholds: {
            failure_total: 5, failure_prod: 1, support_pending: 3,
            incident_on_hold: 2, azure_new: 3, ptc_open: 3,
            wm_tx_failed: 3, wm_worker_fail_pct: 10
        },
        reportLogoText : "Ops Platform",
        reportFromEmail: "keshavamurthy.hg@consultant.volvo.com",
        reportToEmail  : "keshavamurthy.hg@consultant.volvo.com",
        defaultExportFormat: "excel",
        showBadgesInReport : true,
        rowsPerPageExport  : 500
    };
    try {
        var saved = JSON.parse(localStorage.getItem("ops_settings")||"{}");
        return Object.assign({}, defaults, saved);
    } catch(e) { return defaults; }
})();

function _saveSettings() {
    try { localStorage.setItem("ops_settings", JSON.stringify(_OPS_SETTINGS)); } catch(e) {}
}
_renderOpsReportSettingsUI();

// ── Date helpers ──────────────────────────────────────────────────────────────
function _dateRange(preset) {
    var today = new Date();
    var fmt   = function(d){ return d.toISOString().split("T")[0]; };
    switch(preset) {
        case "today":
            return { from: fmt(today), to: fmt(today), label: "Today" };
        case "today_yesterday":
            var y = new Date(today); y.setDate(y.getDate()-1);
            return { from: fmt(y), to: fmt(today), label: "Today & Yesterday" };
        case "this_week":
            var mon = new Date(today); mon.setDate(today.getDate()-today.getDay()+1);
            return { from: fmt(mon), to: fmt(today), label: "This Week (Mon–today)" };
        case "last_7":
            var l7 = new Date(today); l7.setDate(l7.getDate()-6);
            return { from: fmt(l7), to: fmt(today), label: "Last 7 Days" };
        case "last_30":
            var l30 = new Date(today); l30.setDate(l30.getDate()-29);
            return { from: fmt(l30), to: fmt(today), label: "Last 30 Days" };
        case "this_month":
            var m = new Date(today.getFullYear(), today.getMonth(), 1);
            return { from: fmt(m), to: fmt(today), label: "This Month" };
        default:
            return { from: fmt(today), to: fmt(today), label: "Today" };
    }
}

function _filterByDate(rows, dateKeys, fromStr, toStr) {
    if (!fromStr && !toStr) return rows;
    var from = fromStr ? new Date(fromStr) : null;
    var to   = toStr   ? new Date(toStr + "T23:59:59") : null;
    return rows.filter(function(r) {
        var val = "";
        for (var i=0; i<dateKeys.length; i++) {
            val = r[dateKeys[i]] || "";
            if (val) break;
        }
        if (!val) return true; // keep undated rows (open items)
        var d = new Date(String(val).replace(" CEST","").replace(" CET","").trim());
        if (isNaN(d.getTime())) return true;
        if (from && d < from) return false;
        if (to   && d > to)   return false;
        return true;
    });
}

// ── Get all 8 tracker datasets ────────────────────────────────────────────────
function _getAllData() {
    return {
        support  : window.supportData  || [],
        failure  : window.failureData  || [],
        incident : window.incidentData || [],
        azure    : window.azureData    || [],
        ptc      : window.ptcData      || [],
        // WM data comes from server via fetch
    };
}

// ═══════════════════════════════════════════════════════════════════════════════
//  REPORT MODAL — shared UI for all 3 report types + date-range picker
// ═══════════════════════════════════════════════════════════════════════════════

function _openReportModal(reportType) {
    document.getElementById("opsReportModal")?.remove();

    var modal = document.createElement("div");
    modal.id  = "opsReportModal";
    modal.style.cssText = "position:fixed;inset:0;z-index:99998;display:flex;align-items:center;justify-content:center;background:rgba(0,0,0,.45);backdrop-filter:blur(2px);";

    var titles = {
        daily  : "📋 Daily Report",
        weekly : "📅 Weekly Report",
        summary: "📊 Summary Report",
        range  : "📆 Date Range Report"
    };

    var presets = [
        {v:"today",          l:"Today"},
        {v:"today_yesterday",l:"Today & Yesterday"},
        {v:"this_week",      l:"This Week"},
        {v:"last_7",         l:"Last 7 Days"},
        {v:"last_30",        l:"Last 30 Days"},
        {v:"this_month",     l:"This Month"},
        {v:"custom",         l:"Custom Range"}
    ];

    var defaultPreset = reportType === "daily"   ? "today_yesterday"
                      : reportType === "weekly"  ? "this_week"
                      : reportType === "summary" ? "last_30"
                      : "today_yesterday";

    var presetOptions = presets.map(function(p){
        return '<option value="'+p.v+'"'+(p.v===defaultPreset?" selected":"")+'>'+p.l+'</option>';
    }).join("");

    var today = new Date().toISOString().split("T")[0];
    var aWeekAgo = new Date(); aWeekAgo.setDate(aWeekAgo.getDate()-6);
    var weekAgoStr = aWeekAgo.toISOString().split("T")[0];

    var bodyContent = `
      <div class="orm-field-row">
        <label class="orm-label">Date Preset</label>
        <select id="orm-preset" class="orm-select" onchange="_ormPresetChange()">
          ${presetOptions}
        </select>
      </div>
      <div id="orm-custom-range" style="display:none;" class="orm-field-row orm-date-row">
        <div>
          <label class="orm-label">From</label>
          <input type="date" id="orm-from" class="orm-input" value="${weekAgoStr}">
        </div>
        <div>
          <label class="orm-label">To</label>
          <input type="date" id="orm-to" class="orm-input" value="${today}">
        </div>
      </div>
      <div class="orm-field-row">
        <label class="orm-label">Include Trackers</label>
        <div class="orm-checkboxes">
          ${["Integration Failures","Support Emails","Incidents","Azure Bugs","PTC Cases","WM Transactions","WVS Queue","Worker Stats"].map(function(t,i){
              var keys=["failure","support","incident","azure","ptc","wm_tx","wvs","workers"];
              return '<label class="orm-chk"><input type="checkbox" class="orm-tracker-chk" value="'+keys[i]+'" checked> '+t+'</label>';
          }).join("")}
        </div>
      </div>
      <div class="orm-field-row">
        <label class="orm-label">Export Format</label>
        <div style="display:flex;gap:10px;flex-wrap:wrap;">
          <label class="orm-chk"><input type="radio" name="orm-fmt" value="html" checked> HTML (preview)</label>
          <label class="orm-chk"><input type="radio" name="orm-fmt" value="excel"> Excel (multi-sheet)</label>
          <label class="orm-chk"><input type="radio" name="orm-fmt" value="pdf"> PDF (print)</label>
        </div>
      </div>`;

    modal.innerHTML = `
      <div class="orm-panel">
        <div class="orm-header">
          <span>${titles[reportType]||"Report"}</span>
          <button class="orm-close" onclick="document.getElementById('opsReportModal').remove()">✕</button>
        </div>
        <div class="orm-body">${bodyContent}</div>
        <div class="orm-footer">
          <button class="orm-btn orm-btn-secondary" onclick="document.getElementById('opsReportModal').remove()">Cancel</button>
          <button class="orm-btn orm-btn-primary" onclick="_generateReport('${reportType}')">⚡ Generate</button>
        </div>
      </div>`;

    document.body.appendChild(modal);
    modal.addEventListener("click", function(e){ if(e.target===modal) modal.remove(); });
}

function _ormPresetChange() {
    var v = document.getElementById("orm-preset").value;
    document.getElementById("orm-custom-range").style.display = v==="custom" ? "flex" : "none";
}

// ── Server Mapping popup — view/add/edit the Environment <-> Server
//    lookup backing environment classification for PROD Failures. Saves
//    to operations_center/module/ops_server_mapping.py via the API below.
let _opsServerMapEntries = [];

async function openServerMappingModal() {
    document.getElementById("opsServerMapModal")?.remove();

    try {
        const r = await fetch("/api/operations-center/server-mapping");
        const j = await r.json();
        _opsServerMapEntries = (j.success && j.entries) ? j.entries : [];
    } catch (e) {
        console.error("[ServerMapping] load failed", e);
        _opsServerMapEntries = [];
    }

    const modal = document.createElement("div");
    modal.id = "opsServerMapModal";
    modal.style.cssText = "position:fixed;inset:0;z-index:99998;display:flex;align-items:center;justify-content:center;background:rgba(0,0,0,.45);backdrop-filter:blur(2px);";

    modal.innerHTML = `
      <div class="orm-panel" style="width:640px;max-width:92vw;">
        <div class="orm-header">
          <span>🖧 Server Mapping</span>
          <button class="orm-close" onclick="document.getElementById('opsServerMapModal').remove()">✕</button>
        </div>
        <div class="orm-body">
          <div style="font-size:11px;color:#6b7280;margin-bottom:10px;">
            Maps a Windchill server to an Environment for PROD Failures classification.
            <strong>Actual Server</strong> is the full server name (FQDN); <strong>Parsed Server</strong> is the
            short hostname Outlook failure emails often use instead — both are matched, so fill in whichever
            forms you expect to see.
          </div>
          <div id="opsServerMapRows"></div>
          <button type="button" class="orm-btn orm-btn-secondary" style="margin-top:8px;" onclick="_opsAddServerMapRow()">+ Add server</button>
        </div>
        <div class="orm-footer">
          <button class="orm-btn orm-btn-secondary" onclick="document.getElementById('opsServerMapModal').remove()">Cancel</button>
          <button class="orm-btn orm-btn-primary" onclick="_saveServerMapping()">💾 Save</button>
        </div>
      </div>`;

    document.body.appendChild(modal);
    modal.addEventListener("click", function(e){ if (e.target === modal) modal.remove(); });

    _renderServerMapRows();
}

function _renderServerMapRows() {
    const el = document.getElementById("opsServerMapRows");
    if (!el) return;

    if (_opsServerMapEntries.length === 0) {
        el.innerHTML = '<div style="font-size:11px;color:#9ca3af;padding:8px 0;">No servers yet — click "+ Add server".</div>';
        return;
    }

    el.innerHTML = '<div style="display:flex;gap:6px;font-size:10px;font-weight:600;color:#6b7280;padding:0 0 4px;">'
        + '<span style="width:110px;">Environment</span>'
        + '<span style="flex:1;">Actual Server</span>'
        + '<span style="flex:1;">Parsed Server</span>'
        + '<span style="width:26px;"></span></div>'
        + _opsServerMapEntries.map(function(entry, i) {
            return '<div class="ops-pref-row" data-index="' + i + '" style="display:flex;gap:6px;align-items:center;margin-bottom:6px;">'
                + '<input type="text" class="ops-srvmap-env" placeholder="PROD" value="' + (entry.environment || "").replace(/"/g, "&quot;") + '" style="width:110px;font-size:11px;">'
                + '<input type="text" class="ops-srvmap-actual" placeholder="segotl2689.got.volvo.net" value="' + (entry.actual_server || "").replace(/"/g, "&quot;") + '" style="flex:1;font-size:11px;">'
                + '<input type="text" class="ops-srvmap-parsed" placeholder="segotl2689" value="' + (entry.parsed_server || "").replace(/"/g, "&quot;") + '" style="flex:1;font-size:11px;">'
                + '<button type="button" class="orm-btn orm-btn-secondary" style="padding:2px 8px;" onclick="_opsRemoveServerMapRow(this)">✕</button>'
                + '</div>';
        }).join("");
}

function _opsSyncServerMapFromUI() {
    const rows = document.querySelectorAll("#opsServerMapRows .ops-pref-row");
    _opsServerMapEntries = [...rows].map(row => ({
        environment: row.querySelector(".ops-srvmap-env").value.trim(),
        actual_server: row.querySelector(".ops-srvmap-actual").value.trim(),
        parsed_server: row.querySelector(".ops-srvmap-parsed").value.trim(),
    }));
}

function _opsAddServerMapRow() {
    _opsSyncServerMapFromUI();
    _opsServerMapEntries.push({ environment: "", actual_server: "", parsed_server: "" });
    _renderServerMapRows();
}

function _opsRemoveServerMapRow(btn) {
    _opsSyncServerMapFromUI();
    const index = Number(btn.closest(".ops-pref-row").dataset.index);
    _opsServerMapEntries.splice(index, 1);
    _renderServerMapRows();
}

async function _saveServerMapping() {
    _opsSyncServerMapFromUI();
    const entries = _opsServerMapEntries.filter(e => e.environment && (e.actual_server || e.parsed_server));
    try {
        const r = await fetch("/api/operations-center/server-mapping", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ entries })
        });
        const j = await r.json();
        if (j.success) {
            _opsServerMapEntries = j.entries;
            _renderServerMapRows();
            _showToast("✅ Server mapping saved", "success");
        } else {
            _showToast("❌ " + (j.message || "Save failed"), "error");
        }
    } catch (e) {
        console.error("[ServerMapping] save failed", e);
        _showToast("❌ Server mapping save failed", "error");
    }
}

// ── Reports & Alerts settings form (Report Identity + Alert Thresholds +
//    Appearance) — populates #opsReportSectionBody in the shared settings
//    modal's "ops-report" tab. Separate from Automation (own tab/section).
function _opsReportSettingsFormHtml() {
    var s = _OPS_SETTINGS;
    var thr = s.alertThresholds;
    return `
      <div class="orm-section-title">📧 Report Identity</div>
      <div class="orm-field-row">
        <label class="orm-label">Report Title</label>
        <input type="text" id="s-logo" class="orm-input" value="${s.reportLogoText}">
      </div>
      <div class="orm-field-row">
        <label class="orm-label">From Email</label>
        <input type="text" id="s-from" class="orm-input" value="${s.reportFromEmail}">
      </div>
      <div class="orm-field-row">
        <label class="orm-label">To Email</label>
        <input type="text" id="s-to" class="orm-input" value="${s.reportToEmail}">
      </div>
      <div class="orm-section-title" style="margin-top:14px;">⚠ Alert Thresholds</div>
      ${[
          ["failure_total",      "Integration Failures Total",    thr.failure_total],
          ["failure_prod",       "PROD Failures",                 thr.failure_prod],
          ["support_pending",    "Support Action Required",       thr.support_pending],
          ["incident_on_hold",   "Incidents On Hold",             thr.incident_on_hold],
          ["azure_new",          "New Azure Bugs",                thr.azure_new],
          ["ptc_open",           "Open PTC Cases",                thr.ptc_open],
          ["wm_tx_failed",       "WM Transaction Failures",       thr.wm_tx_failed],
          ["wm_worker_fail_pct", "Worker Fail % threshold",       thr.wm_worker_fail_pct],
      ].map(function(r){
          return '<div class="orm-field-row orm-thr-row">'
              + '<label class="orm-label">'+r[1]+'</label>'
              + '<input type="number" id="thr-'+r[0]+'" class="orm-input orm-thr-input" value="'+r[2]+'" min="0">'
              + '</div>';
      }).join("")}
      <div class="orm-section-title" style="margin-top:14px;">🎨 Appearance</div>
      <div class="orm-field-row">
        <label class="orm-label">Default Date Range</label>
        <select id="s-daterange" class="orm-select">
          ${[["today_yesterday","Today & Yesterday"],["this_week","This Week"],["last_7","Last 7 Days"]].map(function(o){
              return '<option value="'+o[0]+'"'+(o[0]===s.defaultDateRange?" selected":"")+'>'+o[1]+'</option>';
          }).join("")}
        </select>
      </div>
      <div class="orm-field-row">
        <label class="orm-label">Show Status Badges</label>
        <input type="checkbox" id="s-badges" ${s.showBadgesInReport?"checked":""} style="width:18px;height:18px;cursor:pointer;">
      </div>
      <button class="settings-save-btn" style="margin-top:14px;" onclick="_saveOpsReportSettingsForm()">💾 Save</button>`;
}

function _renderOpsReportSettingsUI() {
    var el = document.getElementById("opsReportSectionBody");
    if (el) el.innerHTML = _opsReportSettingsFormHtml();
}

function _saveOpsReportSettingsForm() {
    _OPS_SETTINGS.reportLogoText       = document.getElementById("s-logo").value;
    _OPS_SETTINGS.reportFromEmail      = document.getElementById("s-from").value;
    _OPS_SETTINGS.reportToEmail        = document.getElementById("s-to").value;
    _OPS_SETTINGS.defaultDateRange     = document.getElementById("s-daterange").value;
    _OPS_SETTINGS.showBadgesInReport   = document.getElementById("s-badges").checked;
    ["failure_total","failure_prod","support_pending","incident_on_hold",
     "azure_new","ptc_open","wm_tx_failed","wm_worker_fail_pct"].forEach(function(k){
        var el = document.getElementById("thr-"+k);
        if (el) _OPS_SETTINGS.alertThresholds[k] = parseFloat(el.value)||0;
    });
    _saveSettings();
    _showToast("✅ Report & alert settings saved", "success");
}

// ═══════════════════════════════════════════════════════════════════════════════
//  GENERATE REPORT — calls server, handles HTML/Excel/PDF
// ═══════════════════════════════════════════════════════════════════════════════

function _generateReport(reportType) {
    var preset = document.getElementById("orm-preset")?.value || "today_yesterday";
    var dr;
    if (preset === "custom") {
        dr = {
            from : document.getElementById("orm-from")?.value || "",
            to   : document.getElementById("orm-to")?.value   || "",
            label: "Custom"
        };
    } else {
        dr = _dateRange(preset);
    }

    var checkedTrackers = [];
    document.querySelectorAll(".orm-tracker-chk:checked").forEach(function(cb){ checkedTrackers.push(cb.value); });

    var fmt = document.querySelector("input[name='orm-fmt']:checked")?.value || "html";

    document.getElementById("opsReportModal").remove();

    var reportTypeMap = {
        daily  : "daily_report",
        weekly : "weekly_report",
        summary: "summary_report",
        range  : "range_report"
    };

    _showToast("⏳ Generating " + reportType + " report…", "info");

    fetch("/api/operations-center/generate-report", {
        method : "POST",
        headers: { "Content-Type": "application/json" },
        body   : JSON.stringify({
            report_type    : reportTypeMap[reportType] || "daily_report",
            from_date      : dr.from,
            to_date        : dr.to,
            date_label     : dr.label,
            trackers       : checkedTrackers,
            format         : fmt,
            settings       : _OPS_SETTINGS,
        })
    })
    .then(function(r) {
        if (fmt === "html") return r.text().then(function(html) {
            var w = window.open("","_blank");
            w.document.write(html);
            w.document.close();
            _showToast("✅ Report opened in new tab", "success");
        });
        if (!r.ok) return r.text().then(function(t){ throw new Error(t); });
        var cd = r.headers.get("Content-Disposition") || "";
        var fn = (cd.match(/filename="?([^";\n]+)"?/)||[])[1] || ("ops_report."+fmt);
        return r.blob().then(function(blob){
            var a = document.createElement("a");
            a.href = URL.createObjectURL(blob);
            a.download = fn;
            a.click();
            _showToast("✅ " + fn + " downloaded", "success");
        });
    })
    .catch(function(e){ _showToast("❌ " + e.message, "error"); });
}

// ── Public buttons wired to sidebar + dock ────────────────────────────────────
function openDailyReport()   { _openReportModal("daily");    }
function openWeeklyReport()  { _openReportModal("weekly");   }
function openSummaryReport() { _openReportModal("summary");  }
function openRangeReport()   { _openReportModal("range");    }

// ── Prepare digest (unchanged from before) ────────────────────────────────────
var _digestResults = [];
function prepareAllDigests() {
    var btn = document.getElementById("opsDigestBtn");
    if (btn) { btn.disabled=true; btn.textContent="⏳ Preparing…"; }
    _showToast("Preparing daily alert digests…","info");
    fetch("/api/operations-center/prepare-all-digests",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"})
    .then(function(r){return r.json();})
    .then(function(data){
        if(btn){btn.disabled=false;btn.textContent="📨 Prepare Digest";}
        if(!data.success){_showToast("❌ "+(data.message||"Failed"),"error");return;}
        _digestResults=data.results||[];
        var alerts=data.alert_types||[];
        if(alerts.length){
            _showToast("🔔 "+data.total+" digests ready — "+alerts.length+" with alerts!","warning");
            if(btn){btn.style.background="#fef9c3";btn.style.borderColor="#f59e0b";}
        } else {
            _showToast("✅ "+data.total+" digests saved","success");
        }
        _openDigestPanel(data);
    })
    .catch(function(e){if(btn){btn.disabled=false;btn.textContent="📨 Prepare Digest";}_showToast("❌ "+e.message,"error");});
}

function _openDigestPanel(data) {
    var panel=document.getElementById("digestPanel"),overlay=document.getElementById("digestOverlay");
    if(!panel)return;
    var results=data.results||_digestResults,alertTypes=data.alert_types||[],folder=data.folder||"data/email_digests/";
    var today=new Date().toLocaleDateString("en-GB",{day:"2-digit",month:"short",year:"numeric"});
    var rows=results.map(function(r){
        if(!r.success)return'<div class="dp-row"><div class="dp-row-left"><span class="dp-badge dp-badge-alert">❌</span><span class="dp-type">'+(r.digest_type||"?").replace(/_/g," ")+'</span></div><span style="font-size:11px;color:#6b7280;">'+(r.message||"")+'</span></div>';
        var isAlert=!!r.is_alert,label=(r.digest_type||"").replace(/_/g," ").replace(/\b\w/g,function(c){return c.toUpperCase();});
        var viewUrl="/api/operations-center/view-digest?file="+encodeURIComponent(r.html_file||""),subj=(r.subject||"").replace(/\\/g,"\\\\").replace(/'/g,"\\'");
        return'<div class="dp-row'+(isAlert?" dp-row-alert":"")+'"><div class="dp-row-left">'
            +(isAlert?'<span class="dp-badge dp-badge-alert">⚠ Alert</span>':'<span class="dp-badge dp-badge-ok">✓ Ready</span>')
            +'<span class="dp-type">'+label+'</span></div><div class="dp-row-right">'
            +'<button class="dp-btn dp-btn-view" onclick="window.open(\''+viewUrl+'\',\'_blank\')">👁 Open</button>'
            +'<button class="dp-btn dp-btn-copy" onclick="_copySubject(\''+subj+'\',this)">📋 Subject</button>'
            +'</div></div>';
    }).join("");
    var alertBanner=alertTypes.length?'<div class="dp-alert-banner">⚠ <strong>'+alertTypes.length+' tracker'+(alertTypes.length>1?"s":"")+'</strong>: '+alertTypes.map(function(t){return'<span class="dp-tag">'+t.replace(/_/g," ")+'</span>';}).join(" ")+'</div>':"";
    panel.innerHTML='<div class="dp-header"><div class="dp-header-left"><span class="dp-header-icon">'+(alertTypes.length?"🔔":"📋")+'</span><div><div class="dp-header-title">'+(alertTypes.length?"Alert Digests Ready":"Email Digests Ready")+'</div><div class="dp-header-sub">'+today+' · '+results.length+' digests · today & yesterday</div></div></div><button class="dp-close" onclick="closeDigestPanel()">✕</button></div>'+alertBanner+'<div class="dp-instructions"><strong>To send:</strong> 1. <strong>👁 Open</strong> to preview &nbsp;·&nbsp; 2. <strong>📋 Subject</strong> to copy &nbsp;·&nbsp; 3. Paste into Outlook</div><div class="dp-folder">📁 <code>'+folder+'</code></div><div class="dp-list">'+rows+'</div><div class="dp-footer"><button class="dp-btn dp-btn-primary" onclick="prepareAllDigests()">🔄 Refresh</button><button class="dp-btn dp-btn-secondary" onclick="closeDigestPanel()">Close</button></div>';
    panel.style.display="flex"; overlay.style.display="block";
}
function closeDigestPanel(){var p=document.getElementById("digestPanel"),o=document.getElementById("digestOverlay");if(p)p.style.display="none";if(o)o.style.display="none";var btn=document.getElementById("opsDigestBtn");if(btn){btn.style.background="";btn.style.borderColor="";btn.textContent="📨 Prepare Digest";}}
function _copySubject(s,btn){copyToClipboard(s).then(function(ok){var o=btn.textContent;if(ok){btn.textContent="✅ Copied!";btn.style.background="#dcfce7";setTimeout(function(){btn.textContent=o;btn.style.background="";},2000);}else{prompt("Copy subject:",s);}});}
