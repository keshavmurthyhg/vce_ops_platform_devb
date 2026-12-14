(function () {
    "use strict";
    const moduleName = window.CROSS_LINK_CONSUMER || "search";
    const sectionKeys = [
        "information", "linked_records", "windchill_references",
        "description", "rca", "incident_activity",
        ...(moduleName === "command_center" ? ["communication_history"] : [])
    ];
    const storageKey = `ops.crossLinkExportSections.${moduleName}`;

    function storedSections() {
        try { return JSON.parse(localStorage.getItem(storageKey) || "{}") || {}; }
        catch (_error) { return {}; }
    }
    function selectedSections() {
        const saved = storedSections();
        return Object.fromEntries(sectionKeys.map(key => [key, saved[key] !== false]));
    }
    function bindSectionSettings() {
        const controls = document.querySelectorAll("[data-export-section-setting]");
        const selected = selectedSections();
        controls.forEach(control => {
            const key = control.dataset.exportSectionSetting;
            control.checked = selected[key] !== false;
            control.addEventListener("change", () => {
                const next = selectedSections();
                next[key] = control.checked;
                localStorage.setItem(storageKey, JSON.stringify(next));
                document.querySelectorAll(`[data-export-section-setting="${key}"]`)
                    .forEach(peer => { peer.checked = control.checked; });
            });
        });
    }

    window.getCrossLinkExportSections = selectedSections;
    bindSectionSettings();
    fetch("/api/search/cross-link-preferences").then(response => response.json()).then(data => {
        const preferences = data.preferences || {};
        window.CROSS_LINK_PREFERENCES = preferences;
        const enabled = preferences.enabled !== false && preferences.modules?.[moduleName] !== false;
        if (!enabled) document.querySelectorAll("[data-cross-link-preview],.ops-ticket-preview,[data-preview-number]").forEach(node => { node.hidden = true; });
        const selectors = {
            html: '[data-cross-link-export="html"],[data-search-preview-export="html"],[data-preview-export="html"]',
            docx: '[data-cross-link-export="docx"],[data-search-preview-export="docx"],[data-preview-export="docx"]',
            pdf: '[data-cross-link-export="pdf"],[data-search-preview-export="pdf"],[data-preview-export="pdf"]',
            xlsx: '[data-cross-link-export="xlsx"],[data-search-preview-export="xlsx"],[data-preview-export="xlsx"]'
        };
        Object.entries(selectors).forEach(([format, selector]) => {
            if (preferences.exports?.[format] === false) document.querySelectorAll(selector).forEach(node => { node.hidden = true; });
        });
    }).catch(error => console.warn("Cross-link preferences could not be loaded", error));
})();
