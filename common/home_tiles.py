"""
common/home_tiles.py
=====================
Data-driven registry for the home page (common/templates/index.html).
Each tile can appear in the "Quick Launch" panel (quick_launch=True) and/or
the "All Modules" panel (grouped by category). From the All Modules drawer,
users can also pin a tile into Quick Launch even if quick_launch=False
(stored per-user as preferences.quick_launch — independent of "favorite"),
favorite a tile (stored as preferences.favorites — only surfaces it in the
waffle menu's Favorites section, no effect on Quick Launch), or hide it
entirely — see /api/home/preferences and the Settings > Dashboard tab.
"""

HOME_TILES = [
    {
        "id": "admin_preferences", "href": "/admin/preferences",
        "title": "Admin Preferences",
        "desc": "Manage accounts, access control, platform health, automation, and credentials",
        "icon": '<path d="M12 15.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z"/><path d="M19.4 15a1.7 1.7 0 0 0 .34 1.88l.06.06-2.12 2.12-.06-.06a1.7 1.7 0 0 0-1.88-.34 1.7 1.7 0 0 0-1.03 1.56V20.3h-3v-.08a1.7 1.7 0 0 0-1.03-1.56 1.7 1.7 0 0 0-1.88.34l-.06.06-2.12-2.12.06-.06A1.7 1.7 0 0 0 7 15a1.7 1.7 0 0 0-1.56-1.03H5.3v-3h.14A1.7 1.7 0 0 0 7 9.94a1.7 1.7 0 0 0-.34-1.88L6.6 8l2.12-2.12.06.06a1.7 1.7 0 0 0 1.88.34A1.7 1.7 0 0 0 11.7 4.7v-.08h3v.08a1.7 1.7 0 0 0 1.03 1.56 1.7 1.7 0 0 0 1.88-.34l.06-.06L19.8 8l-.06.06a1.7 1.7 0 0 0-.34 1.88A1.7 1.7 0 0 0 20.96 11h.14v3h-.14A1.7 1.7 0 0 0 19.4 15z"/>',
        "color": {"bg": "#e8eef9", "fg": "#315ea8"}, "category": "Admin", "quick_launch": True, "featured": False,
    },
    {
        "id": "automation_controls", "href": "/admin/automations",
        "title": "Automation Controls",
        "desc": "Enable or disable scheduled PROD automation by module and tracker",
        "icon": '<path d="M12 2v4"/><path d="M12 18v4"/><path d="m4.93 4.93 2.83 2.83"/><path d="m16.24 16.24 2.83 2.83"/><path d="M2 12h4"/><path d="M18 12h4"/><path d="m4.93 19.07 2.83-2.83"/><path d="m16.24 7.76 2.83-2.83"/><circle cx="12" cy="12" r="3"/>',
        "color": {"bg": "#fff4e5", "fg": "#a15c00"}, "category": "Admin", "quick_launch": True, "featured": False,
    },
    {
        "id": "notification_controls", "href": "/notification-controls",
        "title": "Notification Controls",
        "desc": "Manage member email subscriptions and manually trigger individual OPS notifications",
        "icon": '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9"/><path d="M10 21h4"/>',
        "color": {"bg": "#e8f1fb", "fg": "#0f6cbd"}, "category": "Admin", "quick_launch": True, "featured": False,
    },
    {
        "id": "command_center", "href": "/command-center",
        "title": "Command Center",
        "desc": "Unified KPI dashboard and work queue across ServiceNow, Azure DevOps and the support mailbox, with a Backlog/In Progress/Blocked/Done team board",
        "icon": '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
        "color": {"bg": "#e8eaf6", "fg": "#283593"}, "category": "Operations", "quick_launch": True, "featured": False,
    },
    {
        "id": "operations_center", "href": "/operations-center",
        "title": "Operations Center",
        "desc": "Monitor incidents, support emails and daily operations. Recommended starting point for most users.",
        "icon": '<rect x="3" y="3" width="8" height="8" rx="1.5"/><rect x="13" y="3" width="8" height="8" rx="1.5"/><rect x="3" y="13" width="8" height="8" rx="1.5"/><rect x="13" y="13" width="8" height="8" rx="1.5"/>',
        "color": None, "category": "Operations", "quick_launch": True, "featured": False,
    },
    {
        "id": "windchill_monitoring", "href": "/windchill-monitoring",
        "title": "Windchill Monitoring",
        "desc": "System performance tracking and Windchill health logs",
        "icon": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 3"/>',
        "color": {"bg": "#fde8e8", "fg": "#c4314b"}, "category": "Operations", "quick_launch": True, "featured": False,
    },
    {
        "id": "trend_analytics", "href": "/trend-analytics",
        "title": "Trend Analytics",
        "desc": "Explore Ops and Windchill tracker trends with chart-specific filters",
        "icon": '<polyline points="3 17 8 11 12 14 20 5"/><path d="M20 5v6M20 5h-6"/><line x1="3" y1="21" x2="21" y2="21"/>',
        "color": {"bg": "#e0f2f1", "fg": "#087b75"}, "category": "Analytics", "quick_launch": True, "featured": False,
    },
    {
        "id": "windchill_automation", "href": "/windchill-automation",
        "title": "Windchill Automation",
        "desc": "Search TEST Windchill for parts, run Where Used, and create Change Notices to reproduce PROD issues",
        "icon": '<path d="M12 20h9"/><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/>',
        "color": {"bg": "#e0f7fa", "fg": "#00695c"}, "category": "Operations", "quick_launch": True, "featured": False,
    },
    {
        "id": "gantt", "href": "/gantt",
        "title": "Gantt Chart",
        "desc": "Track daily progress on incidents, Azure, PTC, integration failures and support emails — export as Gantt report",
        "icon": '<rect x="3" y="4" width="18" height="3" rx="1"/><rect x="3" y="10" width="13" height="3" rx="1"/><rect x="3" y="16" width="8" height="3" rx="1"/>',
        "color": {"bg": "#e8f5e9", "fg": "#1e8449"}, "category": "Operations", "quick_launch": True, "featured": False,
    },
    {
        "id": "checklist", "href": "/checklist",
        "title": "Incident Checklists",
        "desc": "Auto-generated pass/fail checklists for tracked incidents, by type (Access, CAD Data, Workflow, Integration, Vendor, etc.)",
        "icon": '<path d="M9 3h6a2 2 0 0 1 2 2v1H7V5a2 2 0 0 1 2-2z"/><rect x="5" y="5" width="14" height="16" rx="2"/><line x1="9" y1="11" x2="15" y2="11"/><line x1="9" y1="15" x2="15" y2="15"/>',
        "color": {"bg": "#fff3e0", "fg": "#e65100"}, "category": "Operations", "quick_launch": False, "featured": False,
    },
    {
        "id": "leave_tracker", "href": "/leave-tracker",
        "title": "Leave Tracker",
        "desc": "Track team working hours, planned/sick/comp-off leave, and the RH/CH holiday calendar year on year",
        "icon": '<rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/><path d="M8 14h2M8 18h2M14 14h2M14 18h2"/>',
        "color": {"bg": "#e1f5fe", "fg": "#0277bd"}, "category": "Operations", "quick_launch": True, "featured": False,
    },
    {
        "id": "dcn_analytics", "href": "/dcn-analytics",
        "title": "DCN Analytics Dashboard",
        "desc": "Historical analytics and trends for skipped DCN sequences",
        "icon": '<polyline points="3 17 8 12 13 15 21 7"/><line x1="3" y1="21" x2="21" y2="21"/>',
        "color": {"bg": "#e3f2fd", "fg": "#1565c0"}, "category": "Analytics", "quick_launch": True, "featured": False,
    },
    {
        "id": "search", "href": "/search",
        "title": "Search Module",
        "desc": "Cross-tracker search across incidents, bugs and cases",
        "icon": '<circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
        "color": {"bg": "#fff8e1", "fg": "#8b6914"}, "category": "Analytics", "quick_launch": False, "featured": False,
    },
    {
        "id": "report", "href": "/report",
        "title": "RCA Report Generator",
        "desc": "Create, preview and download root cause analysis reports",
        "icon": '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 3 14 8 19 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="12" y2="17"/>',
        "color": {"bg": "#f3e5f5", "fg": "#7b1fa2"}, "category": "Reports & Documents", "quick_launch": True, "featured": False,
    },
    {
        "id": "rca_diagram", "href": "/rca-diagram",
        "title": "RCA Diagram Builder",
        "desc": "Build interactive 5-Why and Fishbone/Ishikawa diagrams — auto-seeded from an incident's RCA text, then fully editable",
        "icon": '<circle cx="12" cy="12" r="2.5"/><path d="M12 9.5V4M9 12H4M12 14.5V20M15 12h5"/>',
        "color": {"bg": "#e8eaf6", "fg": "#3949ab"}, "category": "Reports & Documents", "quick_launch": False, "featured": False,
    },
    {
        "id": "bulk", "href": "/bulk",
        "title": "Bulk Generator",
        "desc": "Generate bulk change/document packages",
        "icon": '<rect x="3" y="3" width="18" height="18" rx="2"/><line x1="8" y1="9" x2="16" y2="9"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="12" y2="17"/>',
        "color": {"bg": "#e0f2f1", "fg": "#00695c"}, "category": "Reports & Documents", "quick_launch": False, "featured": False,
    },
    {
        "id": "converter", "href": "/converter",
        "title": "Document Converter",
        "desc": "Convert between PPT, Word and PDF formats",
        "icon": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
        "color": {"bg": "#fbe9e7", "fg": "#e65100"}, "category": "Reports & Documents", "quick_launch": False, "featured": False,
    },
    {
        "id": "excel_compare", "href": "/excel-compare",
        "title": "Excel Compare",
        "desc": "Diff two Excel workbooks side by side",
        "icon": '<rect x="3" y="3" width="18" height="18" rx="2"/><line x1="9" y1="3" x2="9" y2="21"/><line x1="15" y1="3" x2="15" y2="21"/>',
        "color": {"bg": "#e8f5e9", "fg": "#217346"}, "category": "Compare & Merge", "quick_launch": False, "featured": False,
    },
    {
        "id": "word_compare", "href": "/word-compare",
        "title": "Word Compare",
        "desc": "Diff two Word documents side by side",
        "icon": '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 3 14 8 19 8"/>',
        "color": {"bg": "#e3f2fd", "fg": "#1565c0"}, "category": "Compare & Merge", "quick_launch": False, "featured": False,
    },
    {
        "id": "excel_merge", "href": "/excel-merge",
        "title": "Excel Merge",
        "desc": "Merge multiple Excel workbooks into one",
        "icon": '<path d="M3 6h18M3 12h18M3 18h18"/>',
        "color": {"bg": "#f1f8e9", "fg": "#558b2f"}, "category": "Compare & Merge", "quick_launch": False, "featured": False,
    },
    {
        "id": "log_analyzer", "href": "/log-analyzer",
        "title": "Log Analyzer",
        "desc": "Parse Windchill MethodServer log4j files directly in the browser",
        "icon": '<rect x="3" y="3" width="18" height="18" rx="2"/><line x1="7" y1="8" x2="17" y2="8"/><line x1="7" y1="12" x2="14" y2="12"/><line x1="7" y1="16" x2="11" y2="16"/>',
        "color": {"bg": "#fbe9e7", "fg": "#bf360c"}, "category": "Diagnostics", "quick_launch": True, "featured": False,
    },
    {
        "id": "gz_reader", "href": "/gz-reader",
        "title": "GZ Reader",
        "desc": "Read and search compressed .gz log archives",
        "icon": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="M7 10l5 5 5-5"/><line x1="12" y1="15" x2="12" y2="3"/>',
        "color": {"bg": "#ede7f6", "fg": "#4527a0"}, "category": "Diagnostics", "quick_launch": False, "featured": False,
    },
    {
        "id": "event_viewer", "href": "/event-viewer",
        "title": "Event Viewer",
        "desc": "Search activity logs across every module by timestamp, user and machine — plus a read-only view of active environment variables",
        "icon": '<path d="M3 12h4l3 8 4-16 3 8h4"/>',
        "color": {"bg": "#eceff1", "fg": "#37474f"}, "category": "Diagnostics", "quick_launch": False, "featured": False,
    },
    {
        "id": "debug_studio", "href": "/debug-studio",
        "title": "Debug Studio",
        "desc": "Load any local codebase, search it by keyword, preview a file's structure, then get an AI-assisted root cause and fix — staged as a reviewable diff before it ever touches your files",
        "icon": '<path d="M9 3h6l3 3v12a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M9 12l2 2 4-4"/>',
        "color": {"bg": "#e0f2f1", "fg": "#00695c"}, "category": "Diagnostics", "quick_launch": False, "featured": False,
    },
    {
        "id": "module_map", "href": "/module-map",
        "title": "Module Map",
        "desc": "Static import-graph scan of every module — see which .py files are actually reachable from app.py and move dead ones to unused/",
        "icon": '<circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="6" r="2.5"/><circle cx="12" cy="18" r="2.5"/><path d="M8.2 7.2L11 16M15.8 7.2L13 16M8.3 6h7.4"/>',
        "color": {"bg": "#eceff1", "fg": "#37474f"}, "category": "Diagnostics", "quick_launch": False, "featured": False,
    },
    {
        "id": "env_data_sync", "href": "/env-data-sync",
        "title": "Data Rehost",
        "desc": "Admin only — diff PROD's operational data against TEST/DEVA and selectively pull changed files over, with an automatic pre-overwrite backup",
        "icon": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="M7 10l5 5 5-5"/><line x1="12" y1="15" x2="12" y2="3"/><circle cx="19" cy="5" r="3"/>',
        "color": {"bg": "#fde8e8", "fg": "#9a1f36"}, "category": "Admin", "quick_launch": False, "featured": False,
    },
    {
        "id": "release_manager", "href": "/release-manager",
        "title": "Release Manager",
        "desc": "Admin only — promote code from DEV to TEST/PROD with a diff-and-select view, then Deploy → Validate → Finalize into a versioned, rollback-able release",
        "icon": '<path d="M12 2l3 6 6 1-4.5 4.5L17.5 20 12 17l-5.5 3 1-6.5L3 9l6-1z"/>',
        "color": {"bg": "#fde8e8", "fg": "#9a1f36"}, "category": "Admin", "quick_launch": False, "featured": False,
    },
]

HOME_TILES_BY_ID = {t["id"]: t for t in HOME_TILES}
