(function (global) {
    "use strict";
    const esc = value => String(value == null ? "" : value)
        .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
    const note = value => esc(value || "").replace(/\n/g, "<br>");
    const tracker = source => source === "PTC" ? "ptc_case" : source === "AOM" ? "azure_story" : source === "AZURE" ? "azure_bug" : source === "SUPPORT_EMAIL" ? "support_email" : "incident";
    const archiveUrl = number => /^INC\d+$/i.test(String(number || ""))
        ? `https://volvoitsm.service-now.com/now/nav/ui/classic/params/target/ar_incident.do%3Fsysparm_query%3Dnumber%3D${encodeURIComponent(number)}` : "";

    function archiveLink(number, url) {
        const href = url || archiveUrl(number);
        return href ? `<a href="${esc(href)}" target="_blank" rel="noopener noreferrer" class="snow-archive-retry cc-preview-archive-retry" title="Active record not found? Try archived incident" aria-label="Try archived incident"><span class="common-archive-icon" aria-hidden="true"></span></a>` : "";
    }

    function ticketCell(source, number, url, archive) {
        const value = esc(number || "");
        const primary = url ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer" class="number-link">${value}</a>` : value;
        return `<button type="button" class="preview-btn ops-ticket-preview" title="Preview ticket" data-cross-link-preview data-source="${esc(source)}" data-number="${value}">&#128065;</button>${primary}${source === "SNOW" ? archiveLink(number, archive) : ""}`;
    }

    function linkedRows(records) {
        if (!records.length) return "";
        return `<section class="cc-preview-section"><h3>Linked Records</h3><div class="cc-preview-linked-list">${records.map(record => `<div class="cc-preview-linked-row"><a href="${esc(record.url || "#")}" target="_blank" rel="noopener noreferrer"><strong>${esc(record.type || "Record")}</strong> ${esc(record.number || "")}</a>${archiveLink(record.number, record.archive_url)}<span>${esc(record.status || "")}</span><span>${esc(record.subject || "")}</span></div>`).join("")}</div></section>`;
    }

    function activity(report, base) {
        const items = [
            ...(report?.additional_comments?.length ? report.additional_comments : base.additional_comments || []).map(item => ({...item, kind: "Additional comment"})),
            ...(report?.work_notes?.length ? report.work_notes : base.work_notes || []).map(item => ({...item, kind: "Work note"})),
        ];
        if (!items.length) return "";
        return `<section class="cc-preview-section"><h3>Incident Activity (${items.length})</h3>${items.map(item => `<article class="cc-preview-note"><div class="cc-preview-note-meta"><strong>${esc(item.author || "Unknown")}</strong><span>${esc(item.kind)}${item.timestamp ? ` &bull; ${esc(item.timestamp)}` : ""}</span></div><div class="cc-preview-note-content">${note(item.text)}</div></article>`).join("")}</section>`;
    }

    function render(base, enriched) {
        const report = enriched.incident_report || null;
        const title = report?.short_description || base.description || base.subject || "Details";
        const fields = [["Priority", report?.priority || base.priority], ["Status", report?.status || base.status || base.category], ["Created By", report?.created_by || base.created_by || base.name], ["Created Date", report?.created_date || base.created_date || base.date_received], ["Assigned To", report?.assigned_to || base.assigned_to], ["Resolved Date", report?.resolved_date || base.resolved_date]];
        const sections = enriched.preferences?.sections || {};
        const description = sections.description === false ? "" : (report?.description || base.full_description || base.description || base.subject || "");
        const information = sections.information === false ? "" : `<h3 class="cc-preview-info-heading">Information</h3><div class="cc-preview-fields">${fields.map(([label, value]) => `<div><span>${label}</span><strong>${esc(value || "—")}</strong></div>`).join("")}</div>`;
        const links = sections.linked_records === false ? "" : linkedRows(enriched.linked_records || []);
        const incidentActivity = sections.incident_activity === false ? "" : activity(report, base);
        document.getElementById("tpvBody").innerHTML = `<div class="cc-preview-title">${esc(title)}</div>${information}${links}${description ? `<section class="cc-preview-section"><h3>Description</h3><div class="cc-preview-text">${note(description)}</div></section>` : ""}${incidentActivity}`;
        return {source: base.source, number: base.number, title, record_url: base.url || "", fields: fields.map(([label, value]) => ({label, value: value || "—"})), blocks: [...((enriched.linked_records || []).length ? [{kind: "links", heading: "Linked Records", items: enriched.linked_records}] : []), ...(description ? [{kind: "text", heading: "Description", text: description}] : []), ...(activity ? [] : [])], incident_report: report, incident_reports: enriched.incident_reports || []};
    }

    async function open(source, number, seed) {
        const modal = document.getElementById("ticketPreviewModal");
        const base = Object.assign({source, number}, seed || {});
        base.subject ||= base.Subject || "";
        base.description ||= base.Description || base.subject;
        base.name ||= base.Name || "";
        base.date_received ||= base["Date Received"] || "";
        base.category ||= base.Categories || base.Category || "";
        base.url ||= base.number_url || "";
        modal.dataset.tracker = tracker(source);
        document.getElementById("tpvSourceBadge").textContent = source;
        document.getElementById("tpvNumber").textContent = number;
        document.getElementById("tpvBody").innerHTML = '<div class="cc-preview-loading">Loading&hellip;</div>';
        const external = document.getElementById("tpvExternalLink");
        external.hidden = !base.url; external.href = base.url || "#";
        modal.classList.add("visible");
        try {
            if (source !== "SUPPORT_EMAIL") {
                const response = await fetch(`/search/preview?source=${encodeURIComponent(source)}&number=${encodeURIComponent(number)}`);
                if (response.ok) Object.assign(base, await response.json());
            }
            const response = await fetch(`/api/search/cross-link-preview?module=operations_center&communication=0&source=${encodeURIComponent(source)}&number=${encodeURIComponent(number)}`);
            const enriched = response.ok ? await response.json() : {linked_records: []};
            modal._crossLinkPayload = render(base, enriched);
            if (base.url) { external.href = base.url; external.hidden = false; }
        } catch (error) {
            document.getElementById("tpvBody").innerHTML = `<div class="cc-preview-empty">Failed to load preview: ${esc(error.message || error)}</div>`;
        }
    }

    async function exportPreview(format) {
        const modal = document.getElementById("ticketPreviewModal");
        const response = await fetch(`/api/search/preview-export/${format}?module=operations_center`, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(modal._crossLinkPayload || {})});
        if (!response.ok) throw new Error((await response.json()).error || "Export failed");
        const blob = await response.blob();
        const disposition = response.headers.get("Content-Disposition") || "";
        const filename = disposition.match(/filename\*?=(?:UTF-8''|\")?([^\";]+)/i)?.[1] || `cross-link-preview.${format}`;
        const anchor = document.createElement("a"); anchor.href = URL.createObjectURL(blob); anchor.download = decodeURIComponent(filename.replace(/^\"|\"$/g, "")); anchor.click(); setTimeout(() => URL.revokeObjectURL(anchor.href), 1000);
    }

    function close() { document.getElementById("ticketPreviewModal")?.classList.remove("visible"); }
    document.addEventListener("click", event => {
        const trigger = event.target.closest("[data-cross-link-preview]");
        if (trigger) open(trigger.dataset.source, trigger.dataset.number);
        const button = event.target.closest("[data-cross-link-export]");
        if (button) exportPreview(button.dataset.crossLinkExport).catch(error => alert(error.message));
    });
    global.CrossLinkPreview = {open, close, exportPreview, ticketCell, archiveLink};
})(window);
