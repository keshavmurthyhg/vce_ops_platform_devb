// =============================================================================
//  OPS CENTER — EXCEL / POWER QUERY REFRESH
//  ops_power_query.js
//
//  Handles triggering Power Query refresh on the operations_tracker.xlsx file.
//  Requires the Flask route: POST /api/operations-center/refresh-power-query
//
//  Included by operations_center.html AFTER operations_center.js
// =============================================================================

async function refreshPowerQuery() {
    if (opsAutomationBlocked("Power Query refresh")) return;
    updateProcessingStatus(STATUS_MESSAGES.PROCESSING, "Triggering Power Query refresh...", "processing");
    try {
        const resp = await fetch("/api/operations-center/refresh-power-query");
        const data = await resp.json();
        if (data.success) {
            updateProcessingStatus(STATUS_MESSAGES.COMPLETED, "Power Query refresh complete", "completed");
        } else {
            updateProcessingStatus(STATUS_MESSAGES.FAILED, data.message || "Unknown error", "failed");
        }
    } catch (err) {
        updateProcessingStatus(STATUS_MESSAGES.FAILED, String(err), "failed");
    }
}
