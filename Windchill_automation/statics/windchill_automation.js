/* windchill_automation.js — Windchill Automation Test Automation */

"use strict";

// ── State ────────────────────────────────────────────────────────────────────
let _searchResults   = [];   // [{number, name, state, type, version, oid}, ...]
let _whereUsedData   = {};   // {part_number: [rows]}
let _activeJob       = null;
let _pollTimer       = null;
let _currentProduct  = "";
let _activeEnv       = "TEST";

// Per-scenario parsed part numbers (keyed 1/2/3)
const _scenarioParts = { 1: [], 2: [], 3: [] };

// ── Step navigation ──────────────────────────────────────────────────────────
function showStep(n) {
    for (let i = 1; i <= 4; i++) {
        const content   = document.getElementById("step" + i);
        const indicator = document.getElementById("step" + i + "Indicator");
        if (content)   content.style.display   = (i === n) ? "block" : "none";
        if (indicator) indicator.classList.toggle("active", i === n);
    }
}

// ── Environment ───────────────────────────────────────────────────────────────
function setEnvironment(env) {
    _activeEnv = env;

    // Update info panel
    const infoEnv = document.getElementById("infoEnv");
    if (infoEnv) infoEnv.textContent = env;

    // Update env badge in connection panel (PROD keeps its own color; every
    // other environment — TEST plus anything registered later — shares one)
    const dot   = document.getElementById("envDot");
    const label = document.getElementById("envLabel");
    if (dot)   dot.className   = "env-dot " + (env === "PROD" ? "env-dot-prod" : "env-dot-test");
    if (label) label.textContent = env + " environment";

    // Notify backend
    fetch("/api/windchill-automation/set-environment", {
        method:  "POST",
        headers: { "Content-Type": "application/json" },
        body:    JSON.stringify({ environment: env }),
    })
    .then(r => r.json())
    .then(d => {
        const infoPort = document.getElementById("infoPort");
        if (infoPort && d.debug_port) infoPort.textContent = d.debug_port;
        log(d.message || "Environment changed to " + env + ".", d.success ? "info" : "error");
    })
    .catch(err => log("Env switch error: " + err, "error"));
}

// ── Environment registry (Environments settings tab) ──────────────────────────
function loadEnvironmentOptions() {
    fetch("/api/windchill-automation/environments")
        .then(r => r.json())
        .then(d => {
            if (!d.success) return;
            const sel = document.getElementById("envSelect");
            if (sel) {
                const current = sel.value || _activeEnv;
                sel.innerHTML = "";
                d.environments.forEach(env => {
                    const opt = document.createElement("option");
                    opt.value = env.key;
                    opt.textContent = env.label;
                    sel.appendChild(opt);
                });
                if (Array.from(sel.options).some(o => o.value === current)) sel.value = current;
            }
            renderEnvironmentRegistryList(d.environments);
        })
        .catch(err => log("Could not load environments: " + err, "error"));
}

function renderEnvironmentRegistryList(environments) {
    const box = document.getElementById("envRegistryList");
    if (!box) return;
    box.innerHTML = "";
    (environments || []).forEach(env => {
        const row = document.createElement("div");
        row.className = "env-row" + (env.active ? " env-row-active" : "");

        const info = document.createElement("div");
        info.className = "env-row-info";
        info.innerHTML = `<div class="env-row-name">${env.label}</div>
                           <div class="env-row-url">${env.base_url} · port ${env.debug_port}</div>`;
        row.appendChild(info);

        if (!env.builtin) {
            const btn = document.createElement("button");
            btn.className = "env-row-remove";
            btn.textContent = "Remove";
            btn.onclick = () => removeEnvironment(env.key);
            row.appendChild(btn);
        }
        box.appendChild(row);
    });
}

function seedDefaultEnvironments() {
    fetch("/api/windchill-automation/environments/seed-defaults", { method: "POST" })
        .then(r => r.json())
        .then(d => {
            log(d.count ? `Added ${d.count} default environment(s).` : "Default environments are already registered.", "success");
            loadEnvironmentOptions();
        })
        .catch(err => log("Seed default environments error: " + err, "error"));
}

function addCustomEnvironment() {
    const nameInput = document.getElementById("newEnvName");
    const urlInput  = document.getElementById("newEnvUrl");
    const name = (nameInput || {}).value || "";
    const url  = (urlInput  || {}).value || "";

    if (!name.trim() || !url.trim()) {
        log("Environment name and base URL are both required.", "warning");
        return;
    }

    fetch("/api/windchill-automation/environments", {
        method:  "POST",
        headers: { "Content-Type": "application/json" },
        body:    JSON.stringify({ name, base_url: url }),
    })
    .then(r => r.json())
    .then(d => {
        if (d.success) {
            log(`Environment '${name}' registered.`, "success");
            if (nameInput) nameInput.value = "";
            if (urlInput)  urlInput.value  = "";
            loadEnvironmentOptions();
        } else {
            log(d.message || "Could not add environment.", "error");
        }
    })
    .catch(err => log("Add environment error: " + err, "error"));
}

function removeEnvironment(key) {
    fetch("/api/windchill-automation/environments/" + encodeURIComponent(key), { method: "DELETE" })
        .then(r => r.json())
        .then(d => {
            log(d.success ? `Environment '${key}' removed.` : (d.message || "Could not remove environment."),
                d.success ? "success" : "error");
            loadEnvironmentOptions();
        })
        .catch(err => log("Remove environment error: " + err, "error"));
}

// ── Dashboard panel ────────────────────────────────────────────────────────────
function jumpToScenario(key) {
    openFlyPanel("panel-scenarios", null, "Test Scenarios");
    const body = document.getElementById("sbody-" + key);
    const chev = document.getElementById("chev-" + key);
    if (body && body.style.display === "none") {
        body.style.display = "block";
        if (chev) chev.textContent = "▾";
    }
    setTimeout(() => {
        document.getElementById("sb-" + key)?.scrollIntoView({ behavior: "smooth", block: "start" });
    }, 50);
}

function refreshDashboardData() {
    log("Refreshing environment list and connection status...", "info");
    loadEnvironmentOptions();
    testConnection();
}

// ── Connection ────────────────────────────────────────────────────────────────
function launchEdge() {
    log("Launching Edge for " + _activeEnv + " Windchill...", "info");
    fetch("/api/windchill-automation/launch-edge", {
        method:  "POST",
        headers: { "Content-Type": "application/json" },
        body:    JSON.stringify({ environment: _activeEnv }),
    })
    .then(r => r.json())
    .then(d => log(d.message || (d.success ? "Edge launched." : "Launch failed."),
                   d.success ? "success" : "error"))
    .catch(err => log("Launch error: " + err, "error"));
}

function testConnection() {
    log("Testing connection to Edge / Windchill (" + _activeEnv + ")...", "info");
    const box = document.getElementById("connStatus");
    if (box) { box.style.display = "block"; box.className = "wc-status-box"; box.textContent = "Connecting..."; }

    fetch("/api/windchill-automation/test-connection", { method: "POST" })
        .then(r => r.json())
        .then(d => {
            const dot   = document.getElementById("connDot");
            const label = document.getElementById("connLabel");

            if (d.success && d.connected) {
                if (dot)   { dot.className   = "dot dot-green"; }
                if (label) { label.textContent = "Connected — " + (d.title || d.url || "Windchill"); }
                if (box)   { box.className = "wc-status-box ok"; box.textContent = "✓ " + d.url; }
                log("Connected (" + (d.environment || _activeEnv) + "): " + (d.title || d.url), "success");
            } else if (d.success && !d.connected) {
                if (dot)   { dot.className   = "dot dot-yellow"; }
                if (label) { label.textContent = "Edge open but not on Windchill yet."; }
                if (box)   { box.className = "wc-status-box"; box.textContent = "URL: " + d.url + "\nLog in to Windchill in the Edge window."; }
                log("Edge connected — navigate to Windchill and log in first.", "warning");
            } else {
                if (dot)   { dot.className   = "dot dot-red"; }
                if (label) { label.textContent = "Not connected"; }
                if (box)   { box.className = "wc-status-box error"; box.textContent = d.message || d.hint || "Could not connect."; }
                log("Connection failed: " + (d.message || "Is Edge running with the correct debug port?"), "error");
            }
        })
        .catch(err => {
            if (box) { box.className = "wc-status-box error"; box.textContent = "Error: " + err; }
            log("Connection error: " + err, "error");
        });
}

// ── Product suggestions ───────────────────────────────────────────────────────
function loadProducts() {
    log("Loading product list from " + _activeEnv + " Windchill...", "info");
    fetch("/api/windchill-automation/get-products", { method: "POST" })
        .then(r => r.json())
        .then(d => {
            if (!d.success) { log("Could not load products: " + d.message, "error"); return; }
            const box = document.getElementById("productSuggestions");
            if (!box) return;
            box.innerHTML = "";
            (d.products || []).forEach(p => {
                const item = document.createElement("div");
                item.className = "wc-suggestion-item";
                item.textContent = p;
                item.onclick = () => {
                    const inp = document.getElementById("productInput");
                    if (inp) inp.value = p;
                    box.style.display = "none";
                };
                box.appendChild(item);
            });
            box.style.display = d.products.length ? "block" : "none";
            log("Loaded " + d.products.length + " product(s).", "success");
        })
        .catch(err => log("Product load error: " + err, "error"));
}

// ── Search ───────────────────────────────────────────────────────────────────
function runSearch() {
    const product = (document.getElementById("productInput") || {}).value || "";
    if (!product) { log("Enter a product name first.", "warning"); return; }

    const partTypes = _checkedValues("partTypeGroup");
    const states    = _checkedValues("stateGroup");
    const keyword   = (document.getElementById("keywordInput") || {}).value || "";

    _currentProduct = product;

    showLogPanel(true);
    log("Starting search in " + _activeEnv + "...", "info");
    log("Product: " + product + "  Types: " + partTypes.join(", ") + "  States: " + (states.join(", ") || "any"), "info");

    fetch("/api/windchill-automation/search", {
        method:  "POST",
        headers: { "Content-Type": "application/json" },
        body:    JSON.stringify({ product, part_types: partTypes, lifecycle_states: states, keyword }),
    })
    .then(r => r.json())
    .then(d => {
        if (!d.job_id) { log("Search failed to start: " + (d.message || "unknown error"), "error"); return; }
        pollJob(d.job_id, _onSearchDone);
    })
    .catch(err => log("Search error: " + err, "error"));
}

function _onSearchDone(result) {
    if (!result) { log("Search returned no result.", "error"); return; }
    _searchResults = result.parts || [];
    _renderResultsTable(_searchResults);
    showStep(3);
    log("Search complete — " + _searchResults.length + " item(s) found.", "success");
}

// ── Where Used ────────────────────────────────────────────────────────────────
function runWhereUsed() {
    const selected = _getSelectedParts();
    if (!selected.length) { log("Select at least one part first.", "warning"); return; }

    showLogPanel(true);
    log("Running Where Used for " + selected.length + " part(s)...", "info");

    fetch("/api/windchill-automation/where-used", {
        method:  "POST",
        headers: { "Content-Type": "application/json" },
        body:    JSON.stringify({ parts: selected }),
    })
    .then(r => r.json())
    .then(d => {
        if (!d.job_id) { log("Where Used failed to start.", "error"); return; }
        pollJob(d.job_id, _onWhereUsedDone);
    })
    .catch(err => log("Where Used error: " + err, "error"));
}

function _onWhereUsedDone(result) {
    if (!result) return;
    _whereUsedData = result.where_used || {};
    _renderWhereUsed(_whereUsedData);
    log("Where Used complete.", "success");
}

// ── Create CN ────────────────────────────────────────────────────────────────
function createCN() {
    const cnName  = (document.getElementById("cnName") || {}).value || "";
    const cnDesc  = (document.getElementById("cnDesc") || {}).value || "";
    const product = _currentProduct || (document.getElementById("productInput") || {}).value || "";

    if (!product) { log("No product selected. Run a search first.", "warning"); return; }
    if (!cnName)  { log("CN Name is required.", "warning"); return; }

    const selected = _getSelectedParts();
    if (!selected.length) { log("Select at least one part to add as Resulting Object.", "warning"); return; }

    showLogPanel(true);
    log("Creating Change Notice: " + cnName, "info");
    log("Product: " + product + "  Parts: " + selected.map(p => p.number).join(", "), "info");

    const doWhereUsed = (document.getElementById("includeWhereUsed") || {}).checked;

    const go = () => fetch("/api/windchill-automation/create-cn", {
        method:  "POST",
        headers: { "Content-Type": "application/json" },
        body:    JSON.stringify({ product, cn_name: cnName, cn_description: cnDesc, parts: selected }),
    })
    .then(r => r.json())
    .then(d => {
        if (!d.job_id) { log("CN creation failed to start.", "error"); return; }
        pollJob(d.job_id, _onCNDone);
    })
    .catch(err => log("Create CN error: " + err, "error"));

    if (doWhereUsed && selected.length && !Object.keys(_whereUsedData).length) {
        log("Running Where Used first...", "info");
        fetch("/api/windchill-automation/where-used", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ parts: selected }),
        })
        .then(r => r.json())
        .then(d => {
            if (d.job_id) {
                pollJob(d.job_id, result => {
                    _whereUsedData = (result || {}).where_used || {};
                    _renderWhereUsed(_whereUsedData);
                    go();
                });
            } else { go(); }
        })
        .catch(() => go());
    } else {
        go();
    }
}

function _onCNDone(result) {
    const box = document.getElementById("cnResult");
    if (!result) {
        if (box) { box.className = "wc-cn-result error"; box.textContent = "CN creation failed."; box.style.display = "block"; }
        return;
    }
    if (result.success) {
        const msg = `Change Notice created!\nCN: ${result.cn_number || "auto"}\nParts added: ${result.added || 0}`;
        log(msg, "success");
        if (box) {
            box.className = "wc-cn-result ok";
            box.innerHTML = `<strong>Change Notice Created</strong><br>
                             CN Number: <strong>${result.cn_number || "auto-generated"}</strong><br>
                             Resulting Objects added: ${result.added || 0}`;
            box.style.display = "block";
        }
        showStep(4);
    } else {
        log("CN creation failed: " + (result.message || "unknown"), "error");
        if (box) {
            box.className = "wc-cn-result error";
            box.textContent = "Error: " + (result.message || "CN creation failed.");
            box.style.display = "block";
        }
    }
}

// ── Test Scenarios ─────────────────────────────────────────────────────────────

function toggleScenario(key) {
    const body  = document.getElementById("sbody-" + key);
    const chev  = document.getElementById("chev-" + key);
    if (!body) return;
    const open = body.style.display !== "none";
    body.style.display = open ? "none" : "block";
    if (chev) chev.textContent = open ? "▸" : "▾";
}

// Parse Excel for a specific scenario slot (1 / 2 / 3)
function parseExcelForScenario(slot) {
    const fileInput = document.getElementById("excelFile" + slot);
    const colInput  = document.getElementById("excelCol" + slot);
    if (!fileInput || !fileInput.files.length) {
        log("Select an Excel file first.", "warning");
        return;
    }

    const file   = fileInput.files[0];
    const colHint = colInput ? colInput.value.trim() : "";

    const formData = new FormData();
    formData.append("file", file);
    if (colHint) formData.append("column", colHint);

    log("Parsing " + file.name + "...", "info");

    fetch("/api/windchill-automation/parse-excel", { method: "POST", body: formData })
    .then(r => r.json())
    .then(d => {
        if (!d.success) {
            log("Parse failed: " + d.message, "error");
            if (d.columns) log("Available columns: " + d.columns.join(", "), "info");
            return;
        }
        _scenarioParts[slot] = d.part_numbers || [];
        log(d.message, "success");
        _showExcelPreview(slot, d);
    })
    .catch(err => log("Parse error: " + err, "error"));
}

function _showExcelPreview(slot, data) {
    const preview = document.getElementById("excelPreview" + slot);
    const list    = document.getElementById("excelPartList" + slot);
    const stats   = document.getElementById("excelStats" + slot);

    if (!preview) return;

    const parts = data.part_numbers || [];
    if (list) {
        list.innerHTML = "";
        parts.slice(0, 20).forEach(pn => {
            const chip = document.createElement("span");
            chip.className = "part-chip";
            chip.textContent = pn;
            list.appendChild(chip);
        });
        if (parts.length > 20) {
            const more = document.createElement("span");
            more.className = "part-chip part-chip-more";
            more.textContent = "+" + (parts.length - 20) + " more";
            list.appendChild(more);
        }
    }
    if (stats) {
        stats.textContent = `Column: "${data.column}"  |  ${parts.length} part(s) from ${data.rows_parsed} rows`;
    }
    preview.style.display = "block";
}

// Scenario 1 — Create DCN from Excel
function runScenarioDCNFromExcel() {
    const parts   = _scenarioParts[1];
    const product = (document.getElementById("dcnProduct") || {}).value || "";
    const cnName  = (document.getElementById("dcnName")    || {}).value || "";
    const cnDesc  = (document.getElementById("dcnDesc")    || {}).value || "";

    if (!parts.length)  { log("Parse an Excel file first (Scenario 1).", "warning"); return; }
    if (!product)       { log("Enter product name (Scenario 1).", "warning"); return; }
    if (!cnName)        { log("Enter DCN name (Scenario 1).", "warning"); return; }

    showLogPanel(true);
    log("Scenario 1: Create DCN from Excel — " + parts.length + " part(s) | env: " + _activeEnv, "info");

    fetch("/api/windchill-automation/scenario/dcn-from-excel", {
        method:  "POST",
        headers: { "Content-Type": "application/json" },
        body:    JSON.stringify({ product, cn_name: cnName, cn_description: cnDesc, part_numbers: parts }),
    })
    .then(r => r.json())
    .then(d => {
        if (!d.job_id) { log("Scenario failed to start: " + (d.message || "?"), "error"); return; }
        pollJob(d.job_id, result => _onScenarioDCNDone(result));
    })
    .catch(err => log("Scenario error: " + err, "error"));
}

function _onScenarioDCNDone(result) {
    const box = document.getElementById("dcnScenarioResult");
    if (!result || !box) return;

    box.style.display = "block";
    if (result.success) {
        log("Scenario 1 complete — CN created: " + (result.cn_number || "auto"), "success");
        box.className = "scenario-result ok";
        box.innerHTML =
            `<strong>DCN Created</strong><br>` +
            `CN: <strong>${result.cn_number || "auto-generated"}</strong><br>` +
            `Parts added: ${result.added || 0}  |  Not found: ${(result.not_found || []).join(", ") || "none"}`;
    } else {
        log("Scenario 1 failed: " + (result.message || "unknown"), "error");
        box.className = "scenario-result error";
        box.textContent = "Error: " + (result.message || "DCN creation failed.");
    }
}

// Scenario 2 — Validate Part Existence
function runScenarioValidateParts() {
    const parts   = _scenarioParts[2];
    const product = (document.getElementById("validateProduct") || {}).value || "";

    if (!parts.length) { log("Parse an Excel file first (Scenario 2).", "warning"); return; }
    if (!product)      { log("Enter product name (Scenario 2).", "warning"); return; }

    showLogPanel(true);
    log("Scenario 2: Validate Parts — " + parts.length + " part(s) | env: " + _activeEnv, "info");

    fetch("/api/windchill-automation/scenario/validate-parts", {
        method:  "POST",
        headers: { "Content-Type": "application/json" },
        body:    JSON.stringify({ product, part_numbers: parts }),
    })
    .then(r => r.json())
    .then(d => {
        if (!d.job_id) { log("Scenario failed to start: " + (d.message || "?"), "error"); return; }
        pollJob(d.job_id, result => _onScenarioValidateDone(result));
    })
    .catch(err => log("Scenario error: " + err, "error"));
}

function _onScenarioValidateDone(result) {
    const box = document.getElementById("validateScenarioResult");
    if (!result || !box) return;

    box.style.display = "block";
    if (result.success) {
        log("Scenario 2 complete — " + result.summary, "success");
        const notFoundList = (result.not_found || []);
        box.className = notFoundList.length ? "scenario-result warning" : "scenario-result ok";
        box.innerHTML =
            `<strong>Validation Result</strong><br>` +
            `Found: <strong>${result.found_count}</strong> / ${result.total}<br>` +
            (notFoundList.length
                ? `<span class="missing-label">Not found:</span> ${notFoundList.join(", ")}`
                : `<span style="color:#2e7d32">All parts found.</span>`);
    } else {
        log("Scenario 2 failed: " + (result.message || "unknown"), "error");
        box.className = "scenario-result error";
        box.textContent = "Error: " + (result.message || "Validation failed.");
    }
}

// Scenario 3 — Bulk Where-Used
function runScenarioBulkWhereUsed() {
    const parts   = _scenarioParts[3];
    const product = (document.getElementById("whereusedProduct") || {}).value || "";

    if (!parts.length) { log("Parse an Excel file first (Scenario 3).", "warning"); return; }
    if (!product)      { log("Enter product name (Scenario 3).", "warning"); return; }

    showLogPanel(true);
    log("Scenario 3: Bulk Where-Used — " + parts.length + " part(s) | env: " + _activeEnv, "info");

    fetch("/api/windchill-automation/scenario/bulk-where-used", {
        method:  "POST",
        headers: { "Content-Type": "application/json" },
        body:    JSON.stringify({ product, part_numbers: parts }),
    })
    .then(r => r.json())
    .then(d => {
        if (!d.job_id) { log("Scenario failed to start: " + (d.message || "?"), "error"); return; }
        pollJob(d.job_id, result => _onScenarioBulkWUDone(result));
    })
    .catch(err => log("Scenario error: " + err, "error"));
}

function _onScenarioBulkWUDone(result) {
    const box = document.getElementById("whereusedScenarioResult");
    if (!result || !box) return;

    box.style.display = "block";
    if (result.success || result.where_used) {
        const wu = result.where_used || {};
        const count = Object.keys(wu).length;
        log("Scenario 3 complete — Where-Used for " + count + " part(s).", "success");
        box.className = "scenario-result ok";
        box.innerHTML = `<strong>Bulk Where-Used Complete</strong><br>Parts checked: ${result.checked_count || count}`;
        if ((result.not_found || []).length) {
            box.innerHTML += `<br><span class="missing-label">Not found:</span> ${result.not_found.join(", ")}`;
        }
        // Render the where-used data into the main Step 3 panel and navigate there
        _whereUsedData = wu;
        _renderWhereUsed(wu);
        showStep(3);
    } else {
        log("Scenario 3 failed: " + (result.message || "unknown"), "error");
        box.className = "scenario-result error";
        box.textContent = "Error: " + (result.message || "Bulk Where-Used failed.");
    }
}

// ── Job polling ───────────────────────────────────────────────────────────────
function pollJob(jobId, onDone) {
    _activeJob = jobId;
    if (_pollTimer) clearInterval(_pollTimer);

    const statusEl = document.getElementById("logStatus");
    if (statusEl) { statusEl.className = "wc-log-status running"; statusEl.textContent = "Running..."; }

    _pollTimer = setInterval(() => {
        fetch("/api/windchill-automation/job/" + jobId)
            .then(r => r.json())
            .then(job => {
                const body = document.getElementById("logBody");
                if (body && job.steps) {
                    const existing = body.querySelectorAll(".log-line").length;
                    job.steps.slice(existing).forEach(s => _appendLog(body, s));
                }

                if (job.status === "done" || job.status === "error") {
                    clearInterval(_pollTimer);
                    _pollTimer = null;
                    _activeJob = null;

                    if (statusEl) {
                        statusEl.className = "wc-log-status " + job.status;
                        statusEl.textContent = job.status === "done" ? "Done" : "Error";
                    }
                    if (job.status === "error") {
                        log("Job error: " + (job.error || "unknown"), "error");
                    }
                    if (onDone) onDone(job.result);
                }
            })
            .catch(err => { clearInterval(_pollTimer); log("Poll error: " + err, "error"); });
    }, 1500);
}

// ── Table rendering ───────────────────────────────────────────────────────────
function _renderResultsTable(parts) {
    const wrap  = document.getElementById("resultsTableWrap");
    const empty = document.getElementById("resultsEmpty");
    const tbody = document.getElementById("resultsTbody");
    const badge = document.getElementById("resultsCount");

    if (!parts.length) {
        if (wrap)  wrap.style.display = "none";
        if (empty) { empty.style.display = "block"; empty.textContent = "No parts found matching the criteria."; }
        if (badge) badge.textContent = "0";
        return;
    }

    if (empty) empty.style.display = "none";
    if (wrap)  wrap.style.display  = "block";
    if (badge) badge.textContent   = parts.length;

    tbody.innerHTML = "";
    parts.forEach((p, i) => {
        const stateClass = "state-" + (p.state || "").replace(/\s/g, "").toUpperCase();
        const typShort   = (p.type || "").split(".").pop() || "—";
        const tr = document.createElement("tr");
        tr.dataset.idx = i;
        tr.innerHTML = `
            <td><input type="checkbox" class="part-cb" data-idx="${i}"></td>
            <td title="${p.oid || ""}">${p.number || "—"}</td>
            <td title="${p.name || ""}">${p.name || "—"}</td>
            <td><span class="state-badge ${stateClass}">${p.state || "—"}</span></td>
            <td title="${p.type || ""}">${typShort}</td>
            <td>${p.version || "—"}</td>`;
        tr.querySelector(".part-cb").addEventListener("change", () => {
            tr.classList.toggle("selected", tr.querySelector(".part-cb").checked);
            _updateSelectedSummary();
        });
        tbody.appendChild(tr);
    });
    _updateSelectedSummary();
}

function _renderWhereUsed(data) {
    const card    = document.getElementById("whereUsedCard");
    const content = document.getElementById("whereUsedContent");
    if (!card || !content) return;

    card.style.display = "block";
    content.innerHTML  = "";

    Object.entries(data).forEach(([num, rows]) => {
        const block = document.createElement("div");
        block.className = "wu-part-block";
        block.innerHTML = `<div class="wu-part-title">${num}</div>`;

        if (!rows.length) {
            block.innerHTML += `<div class="wu-empty">Not found in any assemblies / documents.</div>`;
        } else {
            const table = document.createElement("table");
            table.className = "wc-table";
            table.innerHTML = `<thead><tr><th>Number</th><th>Name</th><th>State</th><th>Type</th></tr></thead>`;
            const tb = document.createElement("tbody");
            rows.forEach(r => {
                const tr2 = document.createElement("tr");
                tr2.innerHTML = `<td>${r.number||"—"}</td><td>${r.name||"—"}</td><td>${r.state||"—"}</td><td>${(r.type||"").split(".").pop()||"—"}</td>`;
                tb.appendChild(tr2);
            });
            table.appendChild(tb);
            block.appendChild(table);
        }
        content.appendChild(block);
    });
}

// ── Helpers ───────────────────────────────────────────────────────────────────
function selectAll(checked) {
    document.querySelectorAll(".part-cb").forEach(cb => {
        cb.checked = checked;
        const tr = cb.closest("tr");
        if (tr) tr.classList.toggle("selected", checked);
    });
    const allCb = document.getElementById("selectAllCb");
    if (allCb) allCb.checked = checked;
    _updateSelectedSummary();
}

function _getSelectedParts() {
    const selected = [];
    document.querySelectorAll(".part-cb:checked").forEach(cb => {
        const idx = parseInt(cb.dataset.idx, 10);
        if (!isNaN(idx) && _searchResults[idx]) selected.push(_searchResults[idx]);
    });
    return selected;
}

function _updateSelectedSummary() {
    const sel    = _getSelectedParts();
    const summEl = document.getElementById("selectedSummary");
    if (summEl) {
        summEl.textContent = sel.length
            ? sel.length + " part(s) selected: " + sel.map(p => p.number).join(", ")
            : "No parts selected.";
    }
}

function _checkedValues(groupId) {
    const group = document.getElementById(groupId);
    if (!group) return [];
    return Array.from(group.querySelectorAll("input[type=checkbox]:checked"))
                .map(cb => cb.value);
}

// ── Log ───────────────────────────────────────────────────────────────────────
function showLogPanel(show) {
    const panel = document.getElementById("logPanel");
    if (panel) panel.style.display = show ? "block" : "none";
}

function log(msg, level) {
    showLogPanel(true);
    const body = document.getElementById("logBody");
    if (!body) return;
    _appendLog(body, msg, level);
}

function _appendLog(body, msg, level) {
    const line = document.createElement("div");
    let cls = level === "success" ? "success"
            : level === "error"   ? "error"
            : level === "warning" ? "warning"
            : "";

    // Auto-detect level from message text if not provided
    if (!cls) {
        if (/error|fail/i.test(msg))           cls = "error";
        else if (/warn|not found/i.test(msg))   cls = "warning";
        else if (/complete|✓|success|created/i.test(msg)) cls = "success";
    }

    line.className = "log-line " + cls;
    const ts = new Date().toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    line.textContent = "[" + ts + "] " + msg;
    body.appendChild(line);
    body.scrollTop = body.scrollHeight;
}

function clearLog() {
    const body = document.getElementById("logBody");
    if (body) body.innerHTML = "";
    const statusEl = document.getElementById("logStatus");
    if (statusEl) { statusEl.className = "wc-log-status"; statusEl.textContent = ""; }
}

// Global rail "Clear workspace" broom button (common/templates/main.html) calls
// clearWorkspace() — the generic common.js version misses checkboxes, the
// textarea, and the search-results table, so override it here.
function clearWorkspace() {
    const productInput = document.getElementById("productInput");
    if (productInput) productInput.value = "";
    const keywordInput = document.getElementById("keywordInput");
    if (keywordInput) keywordInput.value = "";
    const suggestions = document.getElementById("productSuggestions");
    if (suggestions) suggestions.innerHTML = "";

    document.querySelectorAll("#partTypeGroup input[type=checkbox]")
        .forEach(cb => { cb.checked = cb.value === "wt.part.WTPart"; });
    document.querySelectorAll("#stateGroup input[type=checkbox]")
        .forEach(cb => { cb.checked = cb.value === "RELEASED"; });

    const cnName = document.getElementById("cnName");
    if (cnName) cnName.value = "";
    const cnDesc = document.getElementById("cnDesc");
    if (cnDesc) cnDesc.value = "";
    const includeWhereUsed = document.getElementById("includeWhereUsed");
    if (includeWhereUsed) includeWhereUsed.checked = true;

    _searchResults = [];
    _renderResultsTable([]);

    clearLog();
    resetProcessingStatus();
}

// ── Init ──────────────────────────────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", () => {
    showStep(1);
    loadEnvironmentOptions();

    // All scenario bodies start collapsed except scenario 1
    ["validate", "whereused"].forEach(k => {
        const body = document.getElementById("sbody-" + k);
        const chev = document.getElementById("chev-" + k);
        if (body) body.style.display = "none";
        if (chev) chev.textContent = "▸";
    });

    // Hide product suggestions when clicking outside
    document.addEventListener("click", e => {
        const box = document.getElementById("productSuggestions");
        const inp = document.getElementById("productInput");
        if (box && inp && !box.contains(e.target) && e.target !== inp) {
            box.style.display = "none";
        }
    });
});
