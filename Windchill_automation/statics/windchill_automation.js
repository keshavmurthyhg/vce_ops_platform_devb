/* windchill_automation.js — Windchill Automation Test Automation */

"use strict";

// ── State ────────────────────────────────────────────────────────────────────
let _searchResults   = [];   // [{number, name, state, type, version, oid}, ...]
let _whereUsedData   = {};   // {part_number: [rows]}
let _activeJob       = null;
let _pollTimer       = null;
let _jobStepCount    = 0;
let _currentProduct  = "";
let _activeEnv       = "TEST";

// Per-scenario parsed part numbers (keyed 1/2/3)
const _scenarioParts = { 1: [], 2: [], 3: [] };
const _scenarioSource = { 1: "", 2: "", 3: "" };
const _pipelineOrder = ["excel", "environment", "lookup", "route", "approve", "compose", "review"];
let _approvalJobId = null;
const _dcnHistoryKey = "windchillAutomationDcnHistory";

function classifyExcelObjects(values) {
    const seen = new Set();
    const wtparts = [];
    const documents = [];
    (values || []).forEach(raw => {
        const value = String(raw || "").trim();
        if (!value) return;
        if (!/^\d+$/.test(value)) {
            documents.push(value);
            return;
        }
        const key = value.toLowerCase();
        if (!seen.has(key)) { seen.add(key); wtparts.push(value); }
    });
    return { wtparts, documents };
}

function setPipelineStage(stage, state, message) {
    const index = _pipelineOrder.indexOf(stage);
    document.querySelectorAll(".wc-pipe-step").forEach(node => {
        const nodeIndex = _pipelineOrder.indexOf(node.dataset.stage);
        node.classList.remove("active", "complete", "error");
        if (state === "error" && nodeIndex === index) node.classList.add("error");
        else if (nodeIndex < index || (state === "complete" && nodeIndex === index)) node.classList.add("complete");
        else if (nodeIndex === index) node.classList.add("active");
    });
    document.querySelectorAll(".wc-stage-card").forEach(node => {
        const nodeIndex = _pipelineOrder.indexOf(node.dataset.stageCard);
        if (nodeIndex < index && !node.classList.contains("error")) {
            node.classList.remove("active");
            node.classList.add("complete");
            const badge = node.querySelector(".wc-stage-card-head span");
            if (badge) badge.textContent = "Complete";
        }
    });
    const summary = document.getElementById("pipelineSummary");
    if (summary && message) summary.textContent = message;
    const live = document.getElementById("pipelineLive");
    if (live) {
        live.className = "wc-live-indicator " + (state === "error" ? "error" : state === "complete" && stage === "review" ? "done" : "running");
        live.innerHTML = `<span></span> ${state === "error" ? "Action required" : state === "complete" && stage === "review" ? "Ready for review" : "Live"}`;
    }
    const action = document.getElementById("pipelineMessage");
    if (action && message) {
        action.className = "wc-pipeline-message " + (state === "error" ? "error" : "");
        action.innerHTML = `<strong>${state === "error" ? "Action required:" : "Current stage:"}</strong> ${_escapeHtml(message)}`;
    }
    const card = document.querySelector(`[data-stage-card="${stage}"]`);
    if (card) {
        card.classList.remove("active", "complete", "error");
        card.classList.add(state === "error" ? "error" : state === "complete" ? "complete" : "active");
        const badge = card.querySelector(".wc-stage-card-head span");
        if (badge) badge.textContent = state === "error" ? "Action required" : state === "complete" ? "Complete" : "Running";
        if (message) appendStageDetail(stage, message);
    }
}

function appendStageDetail(stage, message) {
    const body = document.querySelector(`[data-stage-card="${stage}"] .wc-stage-card-body`);
    if (!body || !message) return;
    if (body.textContent === "No information collected yet.") body.innerHTML = "";
    const last = body.lastElementChild;
    if (last && last.textContent === message) return;
    const line = document.createElement("div");
    line.textContent = message;
    body.appendChild(line);
    body.scrollTop = body.scrollHeight;
}

function resetStageCards() {
    document.querySelectorAll(".wc-stage-card").forEach(card => {
        card.classList.remove("active", "complete", "error");
        const badge = card.querySelector(".wc-stage-card-head span");
        const body = card.querySelector(".wc-stage-card-body");
        if (badge) badge.textContent = "Waiting";
        if (body) body.textContent = "No information collected yet.";
    });
}

function resetPipelineRun() {
    resetStageCards();
    document.querySelectorAll(".wc-pipe-step").forEach(step =>
        step.classList.remove("active", "complete", "error")
    );
    const summary = document.getElementById("pipelineSummary");
    if (summary) summary.textContent = "Ready — reading the selected Change Summary workbook.";
    const message = document.getElementById("pipelineMessage");
    if (message) {
        message.className = "wc-pipeline-message";
        message.innerHTML = "<strong>Current stage:</strong> Reading Excel input.";
    }
    const live = document.getElementById("pipelineLive");
    if (live) {
        live.className = "wc-live-indicator running";
        live.innerHTML = "<span></span> Live";
    }
    const result = document.getElementById("dcnScenarioResult");
    if (result) {
        result.style.display = "none";
        result.className = "scenario-result";
        result.innerHTML = "";
    }
    const status = document.getElementById("logStatus");
    if (status) {
        status.className = "wc-log-status";
        status.textContent = "";
    }
    sessionStorage.removeItem("windchillActiveDcnJob");
}

function _escapeHtml(value) {
    const node = document.createElement("div");
    node.textContent = String(value || "");
    return node.innerHTML;
}

function _safeHttpUrl(value) {
    try {
        const url = new URL(String(value || ""), window.location.href);
        return url.protocol === "http:" || url.protocol === "https:" ? url.href : "";
    } catch (_) {
        return "";
    }
}

function _dcnHistory() {
    try { return JSON.parse(localStorage.getItem(_dcnHistoryKey) || "[]"); } catch (_) { return []; }
}

function copyDcnNumber(number) {
    navigator.clipboard.writeText(String(number || ""))
        .then(() => log("Copied DCN " + number + " to clipboard.", "success"));
}

function _renderDcnRows(target, rows) {
    const node = document.getElementById(target);
    if (!node) return;
    node.innerHTML = (rows || []).map(item => {
        const url = _safeHttpUrl(item.url || item.environment_url);
        const environment = String(item.environment || _activeEnv || "TEST").trim().toUpperCase();
        const environmentKey = ["QA", "TEST", "DEVA"].includes(environment) ? environment.toLowerCase() : "other";
        const encodedNumber = JSON.stringify(String(item.number || ""));
        const number = _escapeHtml(item.number);
        const numberDisplay = url
            ? `<a class="wc-dcn-number" href="${_escapeHtml(url)}" target="_blank" rel="noopener noreferrer" onclick='copyDcnNumber(${encodedNumber})' title="Copy ${number} and open it in Windchill">${number}</a>`
            : `<strong>${number}</strong>`;
        const name = _escapeHtml(item.name || "Created Change Notice");
        return `<article class="wc-dcn-row wc-dcn-env-${environmentKey}">` +
            `<span class="wc-env-badge wc-env-${environmentKey}">${_escapeHtml(environment)}</span>` +
            numberDisplay +
            `<span class="wc-dcn-name" title="${name}">${name}</span>` +
            `<span class="wc-dcn-product">${_escapeHtml(item.product || "")}</span>` +
            `<time class="wc-dcn-created">${_escapeHtml(item.created_at || "")}</time>` +
            `</article>`;
    }).join("") || `<div class="wc-empty-state">No verified DCNs have been collected yet.</div>`;
}

function _recordDcns(result) {
    const source = (result.latest_dcns || []).length
        ? result.latest_dcns
        : (result.cn_number && result.cn_number !== "auto-generated" ? [{number: result.cn_number, url: result.cn_url, name: result.cn_name}] : []);
    const createdAt = new Date().toLocaleString();
    const latest = source.map(item => ({...item, environment_url: result.environment_url || "", environment: result.environment || _activeEnv, product: result.product || "", created_at: createdAt}));
    const additions = latest.filter(item => item.number === result.cn_number);
    if (!additions.length && result.cn_number && result.cn_number !== "auto-generated") additions.push({number: result.cn_number, name: result.cn_name, url: result.cn_url, environment_url: result.environment_url || "", environment: result.environment || _activeEnv, product: result.product || "", created_at: createdAt});
    const merged = [...additions, ..._dcnHistory()].filter((item, index, all) =>
        item.number && index === all.findIndex(other => other.number === item.number && other.environment === item.environment));
    localStorage.setItem(_dcnHistoryKey, JSON.stringify(merged.slice(0, 100)));
    _renderDcnRows("dcnHistoryList", merged);
}

function openDcnHistory() {
    _renderDcnRows("dcnHistoryList", _dcnHistory());
    document.getElementById("dcnHistoryModal").hidden = false;
    loadDcnHistory(false);
}

function closeDcnHistory() { document.getElementById("dcnHistoryModal").hidden = true; }

function loadDcnHistory(showFeedback) {
    fetch("/api/windchill-automation/dcn-history?limit=100", {cache: "no-store"})
        .then(async response => {
            const data = await response.json();
            if (!response.ok || !data.success) throw new Error(data.message || "History request failed");
            localStorage.setItem(_dcnHistoryKey, JSON.stringify(data.dcns || []));
            _renderDcnRows("dcnHistoryList", data.dcns || []);
            if (showFeedback) log(`Loaded ${data.count || 0} DCN history record(s).`, "success");
        })
        .catch(error => {
            _renderDcnRows("dcnHistoryList", _dcnHistory());
            if (showFeedback) log("Could not load DCN history: " + error.message, "error");
        });
}

// ── Step navigation ──────────────────────────────────────────────────────────
function showStep(n) {
    for (let i = 1; i <= 4; i++) {
        const content   = document.getElementById("step" + i);
        const indicator = document.getElementById("step" + i + "Indicator");
        if (content)   content.style.display   = (i === n) ? "block" : "none";
        if (indicator) indicator.classList.toggle("active", i === n);
    }
    document.querySelectorAll(".wc-toolbar-step").forEach(button => {
        button.classList.toggle("active", Number(button.dataset.workflowStep) === n);
    });
}

// ── Environment ───────────────────────────────────────────────────────────────
function setEnvironment(env) {
    _activeEnv = env;
    const pipelineEnv = document.getElementById("pipelineEnvLabel");
    if (pipelineEnv) pipelineEnv.textContent = env;
    const environmentCard = document.querySelector('[data-stage-card="environment"] .wc-stage-card-head strong');
    if (environmentCard) environmentCard.textContent = env + " connection";

    // Update info panel
    const infoEnv = document.getElementById("infoEnv");
    if (infoEnv) infoEnv.textContent = env;
    const targetEnv = document.getElementById("targetEnvBadge");
    if (targetEnv) targetEnv.textContent = env;
    const toolbarEnv = document.getElementById("toolbarEnvBadge");
    if (toolbarEnv) toolbarEnv.textContent = env;
    const toolbarSelect = document.getElementById("toolbarEnvSelect");
    if (toolbarSelect && Array.from(toolbarSelect.options).some(o => o.value === env)) toolbarSelect.value = env;
    const panelSelect = document.getElementById("envSelect");
    if (panelSelect && Array.from(panelSelect.options).some(o => o.value === env)) panelSelect.value = env;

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
        const targetPort = document.getElementById("targetPortBadge");
        if (targetPort && d.debug_port) targetPort.textContent = d.debug_port;
        const toolbarPort = document.getElementById("toolbarPortBadge");
        if (toolbarPort && d.debug_port) toolbarPort.textContent = d.debug_port;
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
            const active = (d.environments || []).find(env => env.active);
            if (active) {
                _activeEnv = active.key;
                const pipelineEnv = document.getElementById("pipelineEnvLabel");
                if (pipelineEnv) pipelineEnv.textContent = active.key;
                const environmentCard = document.querySelector('[data-stage-card="environment"] .wc-stage-card-head strong');
                if (environmentCard) environmentCard.textContent = active.key + " connection";
                const toolbarSelect = document.getElementById("toolbarEnvSelect");
                if (toolbarSelect && Array.from(toolbarSelect.options).some(o => o.value === active.key)) toolbarSelect.value = active.key;
                const toolbarPort = document.getElementById("toolbarPortBadge");
                if (toolbarPort) toolbarPort.textContent = active.debug_port;
                const targetEnv = document.getElementById("targetEnvBadge");
                if (targetEnv) targetEnv.textContent = active.key;
                const targetPort = document.getElementById("targetPortBadge");
                if (targetPort) targetPort.textContent = active.debug_port;
            }
            const sel = document.getElementById("envSelect");
            if (sel) {
                const current = active ? active.key : (sel.value || _activeEnv);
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
            document.querySelectorAll(".wc-product-select").forEach(select => {
                const current = select.value;
                select.innerHTML = '<option value="">Select a product…</option>';
                (d.products || []).filter(p => {
                    const compact = String(p || "").toLowerCase().replace(/[^a-z0-9]+/g, "");
                    return compact && !["select", "selectproduct", "selectaproduct"].includes(compact)
                        && !compact.startsWith("xdonotuse");
                }).forEach(p => {
                    const option = document.createElement("option");
                    option.value = p;
                    option.textContent = p;
                    select.appendChild(option);
                });
                if (Array.from(select.options).some(option => option.value === current)) {
                    select.value = current;
                }
            });
            const stateSelect = document.getElementById("method3State");
            if (stateSelect) {
                stateSelect.innerHTML = "";
                (d.method3_lifecycle_states || []).forEach(value => {
                    const option = document.createElement("option");
                    option.value = value; option.textContent = value; stateSelect.appendChild(option);
                });
            }
            const categorySelect = document.getElementById("method3Category");
            if (categorySelect) {
                categorySelect.innerHTML = "";
                (d.method3_part_categories || []).forEach(row => {
                    const option = document.createElement("option");
                    option.value = row.category; option.textContent = row.category;
                    option.title = row.notes || row.attributes || ""; categorySelect.appendChild(option);
                });
            }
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
    _parseExcelFile(slot, file, colHint, false);
}

function _parseExcelFile(slot, file, colHint, autoStart) {
    const dropzone = document.getElementById("mainExcelDropzone");
    if (autoStart && dropzone) dropzone.classList.add("busy");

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
            if (autoStart && dropzone) { dropzone.classList.remove("busy"); dropzone.classList.add("error"); }
            return;
        }
        _scenarioParts[slot] = d.part_numbers || [];
        _scenarioSource[slot] = file.name;
        log(d.message, "success");
        _showExcelPreview(slot, d);
        if (slot === 1) {
            const classified = classifyExcelObjects(d.part_numbers);
            appendStageDetail("excel", `File: ${file.name}`);
            appendStageDetail("excel", `Column: ${d.column}; rows scanned: ${d.rows_parsed}`);
            appendStageDetail("excel", `WTPart lookup list (${classified.wtparts.length}): ${classified.wtparts.join(", ") || "none"}`);
            appendStageDetail("excel", `CAD/documents with extensions (${classified.documents.length}): ${classified.documents.join(", ") || "none"}`);
            setPipelineStage(
                "excel", "complete",
                `${classified.wtparts.length} WTPart number(s) parsed; ${classified.documents.length} CAD/document file(s) separated.`
            );
            if (autoStart) {
                const product = document.getElementById("dcnProduct");
                if (product) {
                    const option = Array.from(product.options).find(o => /^CMP-Soil(?:,|$)/i.test(o.textContent.trim()) || /^CMP-Soil(?:,|$)/i.test(o.value));
                    if (option) product.value = option.value;
                    else {
                        const fallback = new Option("CMP-Soil", "CMP-Soil", true, true);
                        product.add(fallback);
                        product.value = "CMP-Soil";
                    }
                }
                appendStageDetail("validate", `Product context: ${(product || {}).value || "CMP-Soil"}`);
                appendStageDetail("environment", `Selected toolbar environment: ${_activeEnv}`);
                if (dropzone) dropzone.classList.remove("busy", "error");
                runScenarioDCNFromExcel();
            }
        }
    })
    .catch(err => {
        log("Parse error: " + err, "error");
        setPipelineStage("excel", "error", "The workbook could not be parsed: " + err);
        if (autoStart && dropzone) { dropzone.classList.remove("busy"); dropzone.classList.add("error"); }
    });
}

function processMainExcelFile(file) {
    if (!file) return;
    resetPipelineRun();
    if (!/\.(xlsx|xls|xlsm|csv)$/i.test(file.name)) {
        setPipelineStage("excel", "error", "Unsupported file type. Use XLSX, XLS, XLSM, or CSV.");
        return;
    }
    setPipelineStage("excel", "active", `Reading ${file.name} for ${_activeEnv}.`);
    _parseExcelFile(1, file, "", true);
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
let _dcnWorkflowMethod = sessionStorage.getItem("windchillDcnMethod") || "method1";

function selectDcnMethod(method, openCriteria = true) {
    _dcnWorkflowMethod = ["method1", "method2", "method3"].includes(method) ? method : "method1";
    sessionStorage.setItem("windchillDcnMethod", _dcnWorkflowMethod);
    document.querySelectorAll("[data-dcn-method]").forEach(button =>
        button.classList.toggle("active", button.dataset.dcnMethod === _dcnWorkflowMethod));
    const hint = document.getElementById("dcnMethodHint");
    if (hint) hint.textContent = _dcnWorkflowMethod === "method3"
        ? "Random lifecycle-based Parts → DCN"
        : (_dcnWorkflowMethod === "method2" ? "Validated search results → DCN" : "DCT object entry");
    const criteriaModal = document.getElementById("method3CriteriaModal");
    if (criteriaModal) criteriaModal.hidden = !(_dcnWorkflowMethod === "method3" && openCriteria);
    const dropzone = document.getElementById("mainExcelDropzone");
    if (dropzone) dropzone.hidden = _dcnWorkflowMethod === "method3";
}

function closeMethod3Criteria() {
    const modal = document.getElementById("method3CriteriaModal");
    if (modal) modal.hidden = true;
}

function runMethod3() {
    const product = (document.getElementById("method3Product") || {}).value || "";
    const state = (document.getElementById("method3State") || {}).value || "";
    const category = (document.getElementById("method3Category") || {}).value || "";
    const count = Number((document.getElementById("method3Count") || {}).value || 0);
    const errors = [];
    if (!product) errors.push("Select a product.");
    if (!state) errors.push("Select a lifecycle state.");
    if (!category) errors.push("Select a part category.");
    if (!Number.isInteger(count) || count < 1 || count > 200) errors.push("Number of objects must be between 1 and 200.");
    if (!["QA", "TEST", "DEVA"].includes(_activeEnv)) errors.push("Method 3 supports QA, TEST, and DEVA.");
    if (errors.length) {
        errors.forEach(message => log("Method 3 preflight: " + message, "error"));
        setPipelineStage("validate", "error", errors.join(" "));
        return;
    }
    showLogPanel(true);
    closeMethod3Criteria();
    const config = {environment: _activeEnv, product, state, category, count};
    sessionStorage.setItem("windchillMethod3Config", JSON.stringify(config));
    setPipelineStage("environment", "active", `Connecting to ${_activeEnv} for Method 3.`);
    fetch("/api/windchill-automation/scenario/method3-sample", {
        method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(config),
    })
    .then(async response => {
        const data = await response.json();
        if (!response.ok) throw new Error(data.message || `Request failed (${response.status})`);
        return data;
    })
    .then(data => {
        sessionStorage.setItem("windchillMethod3SampleJob", data.job_id);
        sessionStorage.setItem("windchillActiveDcnJob", data.job_id);
        pollJob(data.job_id, result => _onMethod3Sampled(result, config));
    })
    .catch(error => {
        setPipelineStage("environment", "error", error.message);
        log("Method 3 failed to start: " + error.message, "error");
    });
}

function _onMethod3Sampled(result, config) {
    sessionStorage.removeItem("windchillMethod3SampleJob");
    if (!result || !result.success) {
        const message = (result && result.message) || "Method 3 folder sampling failed.";
        setPipelineStage("lookup", "error", message);
        log(message, "error");
        return;
    }
    const parts = result.parts || [];
    log(`Method 3 selected ${parts.length} random ${config.category} / ${config.state} Parts inside ${config.product}; Edge selection is paused for approval.`, "success");
    sessionStorage.removeItem("windchillMethod3Config");
    _onScenarioDCNDone(result);
}

function runScenarioDCNFromExcel() {
    const pasted  = ((document.getElementById("dcnPartNumbers") || {}).value || "")
        .split(/[\s,;]+/).map(v => v.trim()).filter(Boolean);
    const parts   = Array.from(new Map(
        [...pasted, ..._scenarioParts[1]].map(v => [v.toLowerCase(), v])
    ).values());
    const product = (document.getElementById("dcnProduct") || {}).value || "";
    const cnName = "";
    const cnDesc = "";
    const summary = _scenarioSource[1] ? `Automated ${_activeEnv} DCN from ${_scenarioSource[1]}` : "";

    const validationErrors = [];
    if (!parts.length) validationErrors.push("Paste part numbers or parse an Excel file first.");
    if (!product) validationErrors.push("Select a product.");
    if (validationErrors.length) {
        validationErrors.forEach(message => log("Preflight: " + message, "error"));
        setPipelineStage("validate", "error", validationErrors.join(" "));
        return;
    }

    setPipelineStage("environment", "active", `Preflight passed. Connecting to ${_activeEnv} for ${parts.length} part(s).`);

    showLogPanel(true);
    log("Scenario 1: Create DCN from Excel — " + parts.length + " part(s) | env: " + _activeEnv, "info");

    const startController = new AbortController();
    const startTimeout = setTimeout(() => startController.abort(), 20000);
    fetch("/api/windchill-automation/scenario/dcn-from-parts", {
        method:  "POST",
        headers: { "Content-Type": "application/json" },
        signal: startController.signal,
        body:    JSON.stringify({
            environment: _activeEnv, product, cn_name: cnName,
            cn_description: cnDesc, change_summary: summary, part_numbers: parts,
            source_name: _scenarioSource[1]
            ,workflow_method: _dcnWorkflowMethod
        }),
    })
    .then(async r => {
        clearTimeout(startTimeout);
        const data = await r.json();
        if (!r.ok) throw new Error(data.message || `Request failed (${r.status})`);
        return data;
    })
    .then(d => {
        if (!d.job_id) {
            const message = d.message || "The server did not return a job ID.";
            setPipelineStage("environment", "error", message);
            log("Scenario failed to start: " + message, "error");
            return;
        }
        sessionStorage.setItem("windchillActiveDcnJob", d.job_id);
        pollJob(d.job_id, result => _onScenarioDCNDone(result));
    })
    .catch(err => {
        clearTimeout(startTimeout);
        const message = err.name === "AbortError"
            ? "The server did not acknowledge the DCN job within 20 seconds. Restart the service and try again."
            : "Could not start the DCN job: " + err.message;
        setPipelineStage("environment", "error", message);
        log(message, "error");
    });
}

function _onScenarioDCNDone(result) {
    const box = document.getElementById("dcnScenarioResult");
    if (!result || !box) return;

    box.style.display = "block";
    if (result.requires_approval) {
        showDcnApproval(_activeJob || sessionStorage.getItem("windchillActiveDcnJob"), result);
    } else if (result.success && result.held_before_submit) {
        log("Testing completed successfully — all validation and DCT processing passed; no DCN was submitted.", "success");
        box.className = "scenario-result ok";
        box.innerHTML =
            `<strong>Testing completed successfully</strong><br>` +
            `All workflow validation and DCT processing steps completed and passed.<br>` +
            `The Change Notice was intentionally not submitted, so no DCN number was created.`;
    } else if (result.success) {
        log("Scenario 1 complete — CN created: " + (result.cn_number || "auto"), "success");
        box.className = "scenario-result ok";
        const revisionRows = (result.revision_results || []).map(item =>
            `<tr><td>${_escapeHtml(item.number || "—")}</td>` +
            `<td>${_escapeHtml(item.revision || "Not displayed")}</td>` +
            `<td>${_escapeHtml(item.version || "Not displayed")}</td>` +
            `<td>${_escapeHtml(item.state || "Unknown")}</td></tr>`
        ).join("");
        const cnUrl = _safeHttpUrl(result.cn_url);
        const cnDisplay = _escapeHtml(result.cn_number || "auto-generated");
        _recordDcns(result);
        box.innerHTML =
            `<strong>DCN Created</strong><br>` +
            `Environment: <strong>${result.environment || _activeEnv}</strong><br>` +
            `CN: <strong>${cnUrl ? `<a href="${_escapeHtml(cnUrl)}" target="_blank" rel="noopener noreferrer">${cnDisplay}</a>` : cnDisplay}</strong><br>` +
            `Parts added: ${result.added || 0}  |  Not found: ${(result.not_found || []).join(", ") || "none"}` +
            (result.search_export
                ? `<br>Compared with Windchill export: ${_escapeHtml(result.search_export)} (${result.search_exported_rows || 0} rows)`
                : "") +
            ((result.excluded_documents || []).length
                ? `<br>Excluded non-WTPart files: ${_escapeHtml(result.excluded_documents.join(", "))}`
                : "") +
            (revisionRows ? `<div class="wc-revision-results"><strong>Exact WTPart revisions found</strong>` +
                `<table><thead><tr><th>WTPart</th><th>Revision</th><th>Version</th><th>State</th></tr></thead>` +
                `<tbody>${revisionRows}</tbody></table></div>` : "");
    } else {
        log("Scenario 1 failed: " + (result.message || "unknown"), "error");
        box.className = "scenario-result error";
        box.textContent = "Error: " + (result.message || "DCN creation failed.");
    }
}

function showDcnApproval(jobId, result) {
    _approvalJobId = jobId;
    const modal = document.getElementById("dcnApprovalModal");
    const summary = document.getElementById("dcnApprovalSummary");
    const approveButton = document.getElementById("approveDcnButton");
    if (approveButton) approveButton.disabled = false;
    const reportButton = document.getElementById("downloadDcnReportButton");
    if (reportButton) {
        reportButton.hidden = !result.precreation_report_url;
        reportButton.href = result.precreation_report_url || "#";
    }
    const fields = result.mandatory_fields || {};
    const options = result.field_options || {};
    const fieldLabels = {
        type: "Type", template: "Template", reason_code: "Reason Code",
        degree_of_urgency: "Degree of Urgency",
        affects_machine_spec: "Affects Machine Spec",
        affects_regulatory_compliance: "Affects Regulatory Compliance",
        design_location: "Design Location",
        release_target: "Release Target",
    };
    const fieldEditors = Object.keys(fieldLabels).map(key => {
        const choices = options[key] || [];
        const optionHtml = choices.map(value =>
            `<option value="${_escapeHtml(value)}"${value === fields[key] ? " selected" : ""}>${_escapeHtml(value)}</option>`
        ).join("");
        const handler = key === "type" ? ` onchange="updateDcnType(this.value)"` :
            key === "template" ? ` onchange="updateDcnTemplate(this.value)"` : "";
        const primary = key === "type" || key === "template";
        const editor = `<label data-field-wrapper="${key}"${primary ? ' class="wc-approval-primary-field"' : ""}><span>${fieldLabels[key]}${primary ? ' <strong class="wc-required-marker" aria-label="required">*</strong>' : ""}</span><select class="wc-approval-field" data-field="${key}"${primary ? " required" : ""}${handler}>${optionHtml}</select></label>`;
        const plannedDate = key === "degree_of_urgency"
            ? `<label class="wc-mcn-planned-date" id="dcnMcnPlannedDate" hidden><span>MCN Planned Date</span><input type="date" id="dcnApprovalMcnPlannedDate" aria-label="MCN Planned Date"></label>`
            : "";
        return editor + plannedDate;
    }).join("");
    const parts = result.parts || [];
    const actionLabel = part => part.action === "revise" ? "Revise and add to Resulting Objects" : "Add to Resulting Objects";
    const rows = parts.map(part => {
        const partUrl = _safeHttpUrl(part.url);
        const number = _escapeHtml(part.number || "—");
        const numberCell = partUrl
            ? `<a href="${_escapeHtml(partUrl)}" target="_blank" rel="noopener noreferrer">${number}</a>`
            : number;
        const state = part.state || "Unknown";
        const action = actionLabel(part);
        return `<tr data-state="${_escapeHtml(state)}" data-action="${_escapeHtml(action)}" data-base-action="${_escapeHtml(action)}"><td>${numberCell}</td><td>${_escapeHtml(part.version || "—")}</td><td>${_escapeHtml(state)}</td><td>${_escapeHtml(part.context || "—")}</td><td>${_escapeHtml(part.created || "—")}</td><td>${_escapeHtml(part.modified || "—")}</td><td class="wc-routing-action">${_escapeHtml(action)}</td></tr>`;
    }).join("");
    const chipGroup = (label, group, values) => {
        const counts = new Map();
        values.forEach(value => counts.set(value, (counts.get(value) || 0) + 1));
        const chips = Array.from(counts.entries()).map(([value, count]) =>
            `<button type="button" class="wc-filter-chip" data-filter-group="${group}" data-filter-value="${_escapeHtml(value)}" onclick="filterDcnApprovalParts('${group}', this.dataset.filterValue, this)">${_escapeHtml(value)} <strong>${count}</strong></button>`
        ).join("");
        return `<div class="wc-filter-group"><span>${label}</span>${chips}</div>`;
    };
    const filters = chipGroup("State", "state", parts.map(part => part.state || "Unknown")) +
        chipGroup("Planned action", "action", parts.map(actionLabel));
    const knownProducts = Array.from(new Set([
        result.product, ...(result.product_options || []),
        ...Array.from(document.querySelectorAll(".wc-product-select option")).map(option => option.value)
    ].filter(Boolean)));
    const productOptions = knownProducts.map(product =>
        `<option value="${_escapeHtml(product)}"${product === result.product ? " selected" : ""}>${_escapeHtml(product)}</option>`
    ).join("");
    const namePrefix = result.name_prefix || `Automated ${result.environment || _activeEnv || "TEST"} DCN`;
    const nameSuffix = String(result.cn_name || "").startsWith(namePrefix) ? String(result.cn_name).slice(namePrefix.length) : "";
    const reportLink = result.precreation_report_url
        ? `<div class="wc-precreation-report"><strong>Pre-creation report ${_escapeHtml(result.precreation_report_id || "")}</strong><span>Review the generated routing workbook before creating the DCN.</span></div>`
        : "";
    summary.innerHTML = reportLink + `<label class="wc-approval-product"><span>Product</span><select id="dcnApprovalProduct" required>${productOptions}</select></label>` +
        `<label class="wc-approval-name"><span>Name</span><span class="wc-name-prefix">${_escapeHtml(namePrefix)}</span><input id="dcnApprovalNameSuffix" value="${_escapeHtml(nameSuffix)}" maxlength="${Math.max(0, 256 - namePrefix.length)}" aria-label="Editable change notice name after required prefix"></label>` +
        `<label class="wc-approval-description"><span>Description preview<small>Optional override</small></span><textarea id="dcnApprovalDescription" rows="3" oninput="markDcnDescriptionEdited(this)">${_escapeHtml(result.description || "")}</textarea></label>` +
        `<div class="wc-approval-fields"><strong>DCN values</strong><div class="wc-approval-field-grid">${fieldEditors}</div></div>` +
        `<div class="wc-template-guidance" id="dcnTemplateGuidance"></div>` +
        `<div class="wc-approval-table-tools"><div class="wc-approval-filters">${filters}</div><div class="wc-approval-count"><span id="dcnApprovalVisibleCount">${parts.length}</span> of <strong>${parts.length}</strong> parts</div></div>` +
        `<div class="wc-approval-table"><table><thead><tr><th>Part number</th><th>Version</th><th>Current state</th><th>Context</th><th>Created</th><th>Modified</th><th>Planned DCT action</th></tr></thead><tbody>${rows}</tbody></table></div>`;
    summary.dataset.namePrefix = namePrefix;
    summary.dataset.automaticDescription = result.description || "";
    summary.dataset.descriptionEdited = "false";
    modal.hidden = false;
    window._dcnReasonCodesByStage = options.reason_code_by_stage || {};
    window._dcnTemplatesByType = options.templates_by_type || {};
    window._dcnTemplateRules = options.template_rules || {};
    window._dcnFieldsByType = options.fields_by_type || {};
    updateDcnType(fields.type || "Design Change Notice", true);
    setPipelineStage("approve", "active", "Waiting for your approval before any DCN/DCT creation or part revision.");
}

function filterDcnApprovalParts(group, value, button) {
    const summary = document.getElementById("dcnApprovalSummary");
    if (!summary) return;
    const active = button.classList.toggle("active");
    summary.querySelectorAll(`.wc-filter-chip[data-filter-group="${group}"]`).forEach(chip => {
        if (chip !== button) chip.classList.remove("active");
    });
    summary.dataset[`${group}Filter`] = active ? value : "";
    let visible = 0;
    summary.querySelectorAll(".wc-approval-table tbody tr").forEach(row => {
        const show = (!summary.dataset.stateFilter || row.dataset.state === summary.dataset.stateFilter) &&
            (!summary.dataset.actionFilter || row.dataset.action === summary.dataset.actionFilter);
        row.hidden = !show;
        if (show) visible += 1;
    });
    const count = document.getElementById("dcnApprovalVisibleCount");
    if (count) count.textContent = visible;
}

function updateDcnType(noticeType, keepTemplate=false) {
    const templateSelect = document.querySelector('#dcnApprovalSummary .wc-approval-field[data-field="template"]');
    if (!templateSelect) return;
    const templates = (window._dcnTemplatesByType || {})[noticeType] || [];
    const previous = templateSelect.value;
    templateSelect.innerHTML = templates.map(value => `<option value="${_escapeHtml(value)}">${_escapeHtml(value)}</option>`).join("");
    if (keepTemplate && templates.includes(previous)) templateSelect.value = previous;
    const visibleFields = new Set(["type", "template", ...((window._dcnFieldsByType || {})[noticeType] || [])]);
    document.querySelectorAll('#dcnApprovalSummary [data-field-wrapper]').forEach(wrapper => {
        wrapper.hidden = !visibleFields.has(wrapper.dataset.fieldWrapper);
        const select = wrapper.querySelector("select");
        if (select) select.required = ["type", "template"].includes(wrapper.dataset.fieldWrapper);
    });
    updateDcnTemplate(templateSelect.value);
}

function updateDcnTemplate(template) {
    updateDcnReasonCodes(template);
    const typeSelect = document.querySelector('#dcnApprovalSummary .wc-approval-field[data-field="type"]');
    const noticeType = typeSelect ? typeSelect.value : "";
    const rule = (window._dcnTemplateRules || {})[`${noticeType}\u0000${template}`] || {};
    const suffix = document.getElementById("dcnApprovalNameSuffix");
    if (suffix) suffix.value = rule.default_name ? ` - ${rule.default_name}` : "";
    const guidance = document.getElementById("dcnTemplateGuidance");
    if (guidance) guidance.innerHTML = rule.part_selection_rule ?
        `<strong>Part selection rule</strong><span>${_escapeHtml(rule.part_selection_rule)}</span>` : "";
    const planned = document.getElementById("dcnMcnPlannedDate");
    if (planned) planned.hidden = noticeType !== "Manufacturing Change Notice";
}

function markDcnDescriptionEdited(textarea) {
    const summary = document.getElementById("dcnApprovalSummary");
    if (!summary) return;
    summary.dataset.descriptionEdited = String(textarea.value !== (summary.dataset.automaticDescription || ""));
}

function updateDcnReasonCodes(template) {
    const match = String(template || "").match(/\bStage\s+(NP|[ABCP])\s+DCN\b/i);
    const stage = match ? match[1].toUpperCase() : "";
    const reasons = (window._dcnReasonCodesByStage || {})[stage] || [];
    const select = document.querySelector('#dcnApprovalSummary .wc-approval-field[data-field="reason_code"]');
    if (!select) return;
    const previous = select.value;
    const suffix = previous.includes(" - ") ? previous.slice(previous.indexOf(" - ") + 3) : "";
    select.innerHTML = reasons.map(reason =>
        `<option value="${_escapeHtml(reason)}">${_escapeHtml(reason)}</option>`
    ).join("");
    const equivalent = reasons.find(reason => suffix && reason.endsWith(` - ${suffix}`));
    if (equivalent) select.value = equivalent;
    const isNp = stage === "NP";
    const releaseTarget = document.querySelector('#dcnApprovalSummary .wc-approval-field[data-field="release_target"]');
    if (releaseTarget) releaseTarget.value = isNp ? "Non Production" : "Change";
    document.querySelectorAll("#dcnApprovalSummary .wc-approval-table tbody tr").forEach(row => {
        const action = isNp ? "Add directly to Resulting Objects (outcome: P - Non Production)" : row.dataset.baseAction;
        row.dataset.action = action;
        const cell = row.querySelector(".wc-routing-action");
        if (cell) cell.textContent = action;
    });
}

function approveDcnGeneration() {
    if (!_approvalJobId) return;
    const button = document.getElementById("approveDcnButton");
    const mandatoryFields = {};
    document.querySelectorAll("#dcnApprovalSummary .wc-approval-field").forEach(select => {
        mandatoryFields[select.dataset.field] = select.value;
    });
    button.disabled = true;
    const approvalSummary = document.getElementById("dcnApprovalSummary");
    const descriptionChanged = !!approvalSummary && approvalSummary.dataset.descriptionEdited === "true";
    fetch(`/api/windchill-automation/job/${_approvalJobId}/approve`, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
            mandatory_fields: mandatoryFields,
            product: (document.getElementById("dcnApprovalProduct") || {}).value || "",
            cn_name: ((document.getElementById("dcnApprovalSummary") || {}).dataset || {}).namePrefix +
                ((document.getElementById("dcnApprovalNameSuffix") || {}).value || ""),
            cn_description: descriptionChanged ? ((document.getElementById("dcnApprovalDescription") || {}).value || "") : "",
            description_changed: descriptionChanged,
            mcn_planned_date: (document.getElementById("dcnApprovalMcnPlannedDate") || {}).value || "",
            hold_before_submit: !!(document.getElementById("dcnApprovalHoldBeforeSubmit") || {}).checked,
        }),
    })
        .then(async response => { const data = await response.json(); if (!response.ok) throw new Error(data.message || "Approval failed"); return data; })
        .then(data => {
            const reportUrl = `/api/windchill-automation/job/${data.job_id}/precreation-report`;
            const download = document.createElement("a");
            download.href = reportUrl;
            download.download = "";
            document.body.appendChild(download);
            download.click();
            download.remove();
            document.getElementById("dcnApprovalModal").hidden = true;
            sessionStorage.setItem("windchillActiveDcnJob", data.job_id);
            pollJob(data.job_id, result => _onScenarioDCNDone(result));
        })
        .catch(error => { button.disabled = false; log("Approval failed: " + error.message, "error"); });
}

function cancelDcnGeneration() {
    if (!_approvalJobId) return;
    const jobId = _approvalJobId;
    const button = document.getElementById("cancelDcnButton");
    if (button) button.disabled = true;
    fetch(`/api/windchill-automation/job/${jobId}/cancel`, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
    })
        .then(async response => { const data = await response.json(); if (!response.ok) throw new Error(data.message || "Cancellation failed"); return data; })
        .then(() => {
            document.getElementById("dcnApprovalModal").hidden = true;
            sessionStorage.removeItem("windchillActiveDcnJob");
            _approvalJobId = null;
            _activeJob = null;
            setPipelineStage("approve", "complete", "Workflow cancelled; no DCN/DCT was created.");
            log("DCN/DCT workflow cancelled before generation.", "info");
        })
        .catch(error => {
            if (button) button.disabled = false;
            log("Cancellation failed: " + error.message, "error");
        });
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
    _jobStepCount = 0;
    if (_pollTimer) clearInterval(_pollTimer);

    const statusEl = document.getElementById("logStatus");
    if (statusEl) { statusEl.className = "wc-log-status running"; statusEl.textContent = "Running..."; }

    let pollFailures = 0;
    let authenticationPaused = false;
    let lastPipelineStage = "lookup";
    _pollTimer = setInterval(() => {
        fetch("/api/windchill-automation/job/" + jobId, {
            credentials: "same-origin",
            cache: "no-store",
        })
            .then(async r => {
                const data = await r.json();
                if (!r.ok) {
                    const error = new Error(data.message || data.error || `Status request failed (${r.status})`);
                    error.status = r.status;
                    throw error;
                }
                return data;
            })
            .then(job => {
                pollFailures = 0;
                if (authenticationPaused) {
                    authenticationPaused = false;
                    log("OPS Platform authentication restored; live job monitoring resumed.", "success");
                    if (statusEl) {
                        statusEl.className = "wc-log-status running";
                        statusEl.textContent = "Running...";
                    }
                }
                if (job.pipeline && job.pipeline.stage) {
                    lastPipelineStage = job.pipeline.stage;
                    setPipelineStage(job.pipeline.stage, job.pipeline.state || "active", job.pipeline.message || "");
                }
                const body = document.getElementById("logBody");
                if (body && job.steps) {
                    job.steps.slice(_jobStepCount).forEach(s => {
                        _appendLog(body, s);
                        const match = /^\[([A-Z]+)\]\s*(.*)$/.exec(s);
                        if (match) appendStageDetail(match[1].toLowerCase(), match[2]);
                    });
                    _jobStepCount = job.steps.length;
                }

                if (job.status === "done" || job.status === "error" || job.status === "awaiting_approval" || job.status === "cancelled") {
                    clearInterval(_pollTimer);
                    _pollTimer = null;
                    if (job.status !== "awaiting_approval") {
                        _activeJob = null;
                        sessionStorage.removeItem("windchillActiveDcnJob");
                    }

                    if (statusEl) {
                        statusEl.className = "wc-log-status " + job.status;
                        statusEl.textContent = job.status === "awaiting_approval" ? "Approval required" : job.status === "cancelled" ? "Cancelled" : job.status === "done" ? "Done" : "Error";
                    }
                    if (job.status === "error") {
                        log("Job error: " + (job.error || "unknown"), "error");
                    }
                    if (onDone) onDone(job.result);
                }
            })
            .catch(err => {
                if (err.status === 401) {
                    if (!authenticationPaused) {
                        authenticationPaused = true;
                        log(
                            "OPS Platform session expired. Edge automation is still running. " +
                            "Sign in to OPS Platform in another tab; monitoring will resume automatically.",
                            "warning"
                        );
                        if (statusEl) {
                            statusEl.className = "wc-log-status warning";
                            statusEl.textContent = "Sign-in required — job still running";
                        }
                    }
                    return;
                }
                pollFailures += 1;
                log(`Status check ${pollFailures}/3 failed: ${err.message}`, "warning");
                if (pollFailures >= 3) {
                    clearInterval(_pollTimer);
                    _pollTimer = null;
                    _activeJob = null;
                    setPipelineStage(lastPipelineStage, "error", "Lost contact with the automation service after three status checks.");
                    log("Job monitoring stopped. Check that the OPS Platform service is running, then retry.", "error");
                }
            });
    }, 3000);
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
    body.insertBefore(line, body.firstChild);
    body.scrollTop = 0;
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
    resetStageCards();
    resetProcessingStatus();
}

// ── Init ──────────────────────────────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", () => {
    showStep(1);
    selectDcnMethod(_dcnWorkflowMethod, false);
    loadEnvironmentOptions();
    loadDcnHistory(false);
    const method3SampleJob = sessionStorage.getItem("windchillMethod3SampleJob");
    const recoverJob = sessionStorage.getItem("windchillActiveDcnJob");
    if (method3SampleJob) {
        showLogPanel(true);
        let method3Config = {};
        try { method3Config = JSON.parse(sessionStorage.getItem("windchillMethod3Config") || "{}"); } catch (_) {}
        log("Recovering Method 3 folder sampling job " + method3SampleJob + "...", "info");
        pollJob(method3SampleJob, result => _onMethod3Sampled(result, method3Config));
    } else if (recoverJob) {
        showLogPanel(true);
        log("Recovering monitoring for DCN job " + recoverJob + "...", "info");
        pollJob(recoverJob, result => _onScenarioDCNDone(result));
    } else {
        loadProducts();
    }

    const dropzone = document.getElementById("mainExcelDropzone");
    const mainFile = document.getElementById("mainExcelFile");
    if (mainFile) mainFile.addEventListener("change", () => processMainExcelFile(mainFile.files[0]));
    if (dropzone) {
        ["dragenter", "dragover"].forEach(type => dropzone.addEventListener(type, event => {
            event.preventDefault();
            dropzone.classList.add("dragover");
        }));
        ["dragleave", "drop"].forEach(type => dropzone.addEventListener(type, event => {
            event.preventDefault();
            dropzone.classList.remove("dragover");
        }));
        dropzone.addEventListener("drop", event => processMainExcelFile(event.dataTransfer.files[0]));
    }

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
