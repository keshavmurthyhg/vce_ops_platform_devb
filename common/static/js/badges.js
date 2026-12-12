/* =========================================================================
   badges.js — shared environment/DCN/Part badge rendering.

   Single source of truth for the ENV_COLORS map and env/DCN/Part chip HTML,
   used by search.js and report.js (previously each had its own duplicated
   copy of ENV_COLORS). window.WC_ENVIRONMENTS is injected server-side by
   common/templates/main.html from common/utils/windchill_env.py, so the
   environment -> Windchill URL mapping has one source of truth shared with
   the Python side.
========================================================================= */

(function (global) {
    "use strict";

    const ENV_COLORS = {
        PROD: "#16a34a", QA: "#d97706", QB: "#b45309",
        TEST: "#0891b2", TESTA: "#0284c7", TESTB: "#2563eb",
        MBM: "#0e7490", DEVA: "#64748b", DEVB: "#4f46e5",
        DEVC: "#7c3aed", DEVMA: "#a21caf", DEVWCU: "#be123c",
        INTVCE: "#0369a1", EDU2: "#ca8a04", AOMDEV: "#c2410c",
        WC13: "#0f766e", WCU: "#0d9488",
    };

    function normalizeEnvKey(env) {
        const key = (env || "").replace(/[^A-Za-z0-9]+/g, "").toUpperCase();
        return key === "DEV" ? "DEVA" : key;
    }

    function envColor(env) {
        return ENV_COLORS[normalizeEnvKey(env)] || "#64748b";
    }

    function renderEnvBadge(env) {
        if (!env) return "";
        const label = normalizeEnvKey(env);
        return `<span class="env-badge" style="background:${envColor(label)}">${label}</span>`;
    }

    /**
     * Resolve an environment label to its Windchill homepage URL. Falls back
     * to PROD when the label is missing or doesn't map to a known
     * environment — badges should always be clickable, defaulting to PROD
     * when the environment can't be pinned down (mirrors
     * common/utils/windchill_env.py::get_windchill_home_url).
     */
    function windchillUrlForEnv(env) {
        const envs = global.WC_ENVIRONMENTS || {};
        return (env && envs[normalizeEnvKey(env)]) || envs.PROD || null;
    }

    /** Copy text to the clipboard, best-effort. Delegates to common.js's
     * copyToClipboard() (execCommand fallback for plain-HTTP origins, where
     * navigator.clipboard doesn't exist at all) when it's loaded; falls
     * back to a best-effort direct attempt otherwise. */
    function copyToClipboard(text) {
        if (typeof global.copyToClipboard === "function") {
            return global.copyToClipboard(text);
        }
        if (global.navigator && navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(text).catch(() => {});
        }
    }

    /**
     * Render a DCN/Part-number badge. Clicking it copies the number to the
     * clipboard (best-effort) and opens the Windchill homepage for the
     * detected environment in a new tab.
     * @param {string} number - the DCN (e.g. "125873WC") or part number
     *   (may include a CAD file extension, e.g. "14680944.CATPart").
     * @param {string} env - environment label detected from surrounding text, may be "".
     * @param {string} kind - "dcn" or "part".
     */
    function renderWcBadge(number, env, kind) {
        if (!number) return "";
        const url = windchillUrlForEnv(env);
        const environment = normalizeEnvKey(env);
        const envBadge = renderEnvBadge(environment);
        const cls = `wc-badge wc-badge--${kind}`;
        const title = `Click to copy "${number}" and open ${environment || "PROD"} in Windchill`;
        const chip = url
            ? `<a href="${url}" target="_blank" class="${cls}" title="${title}" onclick="WcBadges.copyToClipboard('${number}')">${number}</a>`
            : `<span class="${cls} wc-badge--nolink">${number}</span>`;
        return `${chip}${envBadge}`;
    }

    global.WcBadges = {
        ENV_COLORS,
        envColor,
        renderEnvBadge,
        renderWcBadge,
        windchillUrlForEnv,
        copyToClipboard,
    };
})(window);
