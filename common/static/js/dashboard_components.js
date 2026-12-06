/* Shared normalization for Ops Center and Windchill tracker tables. */
(function (global) {
    "use strict";
    const TEXT_HEADERS = /^(description|subject|error message|name|reason(?: for failure)?|notes|comments)$/i;
    const DATE_HEADERS = /(date|time|timestamp|modified|received|created|checkout)/i;
    const NAME_HEADERS = /^(name|assigned to|created by|modified by|user|owner|submitted by|checked out by)$/i;
    const BADGE_HEADERS = /^(status|state|category|categories|environment|type)$/i;
    const MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];

    function cleanPersonName(value) {
        let text = String(value == null ? "" : value).trim();
        text = text.replace(/<[^>]*@[^>]*>/g, "");
        text = text.replace(/\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b/g, "");
        text = text.replace(/\s*[\[(][^\])]*[\])]\s*/g, " ");
        text = text.replace(/\s*[\/|]\s*(?:consultant|supplier|vendor)\b.*$/i, "");
        return text.replace(/\s{2,}/g, " ").replace(/^[,;\s]+|[,;\s]+$/g, "").trim();
    }

    function parseDate(value) {
        const raw = String(value == null ? "" : value).trim().replace(/\s+(CET|CEST|UTC)$/i, "");
        if (!raw || raw === "—" || raw === "-") return null;
        let m = raw.match(/^(\d{4})[-/](\d{2})[-/](\d{2})(?:[T\s]+(\d{1,2}):(\d{2})(?::(\d{2}))?)?/);
        if (m) return {y:+m[1], mo:+m[2], d:+m[3], h:+(m[4]||0), mi:+(m[5]||0), hasTime:!!m[4]};
        m = raw.match(/^(\d{1,2})-([A-Za-z]{3})-(\d{2,4})(?:[T\s·]+(\d{1,2}):(\d{2}))?/);
        if (m) {
            const mo = MONTHS.findIndex(x => x.toLowerCase() === m[2].toLowerCase()) + 1;
            return {y:m[3].length === 2 ? 2000 + +m[3] : +m[3], mo, d:+m[1], h:+(m[4]||0), mi:+(m[5]||0), hasTime:!!m[4]};
        }
        return null;
    }

    function formatDateTime(value) {
        const p = parseDate(value);
        if (!p || !p.mo) return String(value == null ? "" : value);
        const pad = n => String(n).padStart(2, "0");
        const date = `${pad(p.d)}-${MONTHS[p.mo-1]}-${p.y}`;
        return p.hasTime ? `${date} ${pad(p.h)}:${pad(p.mi)} CET` : date;
    }

    function badgeTone(value, header) {
        const v = String(value || "").toLowerCase();
        if (/environment/i.test(header)) return "env";
        if (/(fail|error|critical|cancel|hold|blocked|bug)/.test(v)) return "danger";
        if (/(success|complete|resolved|closed|ready|released|active|approved)/.test(v)) return "success";
        if (/(pending|progress|new|execut|warn|await|in work)/.test(v)) return "warning";
        if (/(story|verify|info|normal)/.test(v)) return "info";
        return "neutral";
    }

    function standardizeTable(table) {
        const headers = Array.from(table.querySelectorAll("thead th"));
        headers.forEach((th, index) => {
            const label = th.textContent.trim();
            const isText = TEXT_HEADERS.test(label);
            th.classList.toggle("dashboard-text-column", isText);
            const kind = /^(#|s\/?n|serial(?: number)?|index)$/i.test(label) ? "index"
                : DATE_HEADERS.test(label) ? "date"
                : NAME_HEADERS.test(label) ? "name"
                : isText ? "narrative"
                : /^(status|category|categories|environment|type)$/i.test(label) ? "status"
                : /^state$/i.test(label) ? "state"
                : /(^|\s)(number|id|version|ver|size|attempts?|att\.?|priority|missed workdays)(\s|$)/i.test(label) ? "number" : "";
            ["index","date","name","narrative","status","state","number"].forEach(value => th.classList.toggle(`dashboard-col-${value}`, kind === value));
            table.querySelectorAll(`tbody tr > td:nth-child(${index + 1})`).forEach(td => {
                td.classList.toggle("dashboard-text-column", isText);
                ["index","date","name","narrative","status","state","number"].forEach(value => td.classList.toggle(`dashboard-col-${value}`, kind === value));
                if (td.dataset.dashboardNormalized === label) return;
                if (NAME_HEADERS.test(label) && td.children.length === 0) td.textContent = cleanPersonName(td.textContent);
                if (DATE_HEADERS.test(label) && td.children.length === 0 && td.textContent.trim()) td.textContent = formatDateTime(td.textContent);
                if (BADGE_HEADERS.test(label) && td.children.length === 0 && td.textContent.trim()) {
                    const value = td.textContent.trim();
                    td.innerHTML = `<span class="dashboard-badge dashboard-badge--${badgeTone(value, label)}"></span>`;
                    td.firstElementChild.textContent = value;
                }
                td.dataset.dashboardNormalized = label;
            });
        });
    }

    function standardize(root) { (root || document).querySelectorAll(".ops-table").forEach(standardizeTable); }
    const observer = new MutationObserver(records => {
        if (records.some(r => r.addedNodes.length)) standardize(document);
    });
    document.addEventListener("DOMContentLoaded", () => {
        standardize(document);
        observer.observe(document.body, {childList:true, subtree:true});
    });
    global.DashboardUI = {cleanPersonName, formatDateTime, standardize};
})(window);
