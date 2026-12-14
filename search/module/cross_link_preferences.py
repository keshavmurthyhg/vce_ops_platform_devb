"""Admin-managed policy for shared Search cross-link previews and exports."""

from copy import deepcopy

from common.utils.preferences import load_preferences, save_preferences


PREFERENCE_KEY = "search_cross_link"
SECTION_KEYS = (
    "information", "linked_records", "windchill_references", "description",
    "rca", "incident_activity",
)
FORMAT_KEYS = ("html", "docx", "pdf", "xlsx")
MODULE_KEYS = ("search", "command_center", "operations_center")
RCA_TOOL_KEYS = ("rca_generator", "converter", "bulk_rca_generator")
RCA_SECTION_KEYS = ("problem", "root_cause", "resolution")
DEFAULTS = {
    "enabled": True,
    "modules": {key: True for key in MODULE_KEYS},
    "preview_sections_by_module": {
        module: {key: True for key in SECTION_KEYS} for module in MODULE_KEYS
    },
    "export_sections_by_module": {
        module: {key: True for key in SECTION_KEYS} for module in MODULE_KEYS
    },
    "exports": {key: True for key in FORMAT_KEYS},
    "rca_tools": {key: True for key in RCA_TOOL_KEYS},
    "rca_preview_sections_by_tool": {
        tool: {key: True for key in RCA_SECTION_KEYS} for tool in RCA_TOOL_KEYS
    },
    "rca_export_sections_by_tool": {
        tool: {key: True for key in RCA_SECTION_KEYS} for tool in RCA_TOOL_KEYS
    },
    "rca_cross_link_sections_by_tool": {
        tool: {key: True for key in SECTION_KEYS} for tool in RCA_TOOL_KEYS
    },
    "rca_exports_by_tool": {
        tool: {key: True for key in FORMAT_KEYS} for tool in RCA_TOOL_KEYS
    },
}


def get_cross_link_preferences():
    return load_preferences(PREFERENCE_KEY, deepcopy(DEFAULTS))


def update_cross_link_preferences(data):
    if not isinstance(data, dict):
        raise ValueError("Preferences must be a JSON object")
    cleaned = {}
    if "enabled" in data:
        cleaned["enabled"] = bool(data["enabled"])
    for group, allowed in (
        ("modules", MODULE_KEYS), ("exports", FORMAT_KEYS),
        ("rca_tools", RCA_TOOL_KEYS),
    ):
        if group not in data:
            continue
        if not isinstance(data[group], dict):
            raise ValueError(f"{group} must be an object")
        cleaned[group] = {
            key: bool(data[group][key]) for key in allowed if key in data[group]
        }
    for group in ("preview_sections_by_module", "export_sections_by_module"):
        if group not in data:
            continue
        source = data[group]
        if not isinstance(source, dict):
            raise ValueError(f"{group} must be an object")
        cleaned[group] = {}
        for module in MODULE_KEYS:
            if module not in source:
                continue
            if not isinstance(source[module], dict):
                raise ValueError(f"{group}.{module} must be an object")
            cleaned[group][module] = {
                key: bool(source[module][key]) for key in SECTION_KEYS if key in source[module]
            }
    for group in ("rca_preview_sections_by_tool", "rca_export_sections_by_tool"):
        if group not in data:
            continue
        source = data[group]
        if not isinstance(source, dict):
            raise ValueError(f"{group} must be an object")
        cleaned[group] = {}
        for tool in RCA_TOOL_KEYS:
            if tool not in source:
                continue
            if not isinstance(source[tool], dict):
                raise ValueError(f"{group}.{tool} must be an object")
            cleaned[group][tool] = {
                key: bool(source[tool][key])
                for key in RCA_SECTION_KEYS if key in source[tool]
            }
    for group, allowed in (
        ("rca_cross_link_sections_by_tool", SECTION_KEYS),
        ("rca_exports_by_tool", FORMAT_KEYS),
    ):
        if group not in data:
            continue
        source = data[group]
        if not isinstance(source, dict):
            raise ValueError(f"{group} must be an object")
        cleaned[group] = {}
        for tool in RCA_TOOL_KEYS:
            if tool not in source:
                continue
            if not isinstance(source[tool], dict):
                raise ValueError(f"{group}.{tool} must be an object")
            cleaned[group][tool] = {
                key: bool(source[tool][key]) for key in allowed if key in source[tool]
            }
    return save_preferences(PREFERENCE_KEY, cleaned)


def module_enabled(module, preferences=None):
    preferences = preferences or get_cross_link_preferences()
    return bool(preferences.get("enabled", True)) and bool(
        preferences.get("modules", {}).get(module, True)
    )


def export_enabled(export_format, preferences=None):
    preferences = preferences or get_cross_link_preferences()
    return bool(preferences.get("exports", {}).get(export_format, True))


def rca_tool_enabled(tool, preferences=None):
    preferences = preferences or get_cross_link_preferences()
    return bool(preferences.get("enabled", True)) and bool(
        preferences.get("rca_tools", {}).get(tool, True)
    )


def rca_export_enabled(tool, export_format, preferences=None):
    preferences = preferences or get_cross_link_preferences()
    return export_enabled(export_format, preferences) and bool(
        preferences.get("rca_exports_by_tool", {}).get(tool, {}).get(export_format, True)
    )


def effective_rca_cross_link_sections(tool, preferences=None):
    preferences = preferences or get_cross_link_preferences()
    return preferences.get("rca_cross_link_sections_by_tool", {}).get(
        tool, {key: True for key in SECTION_KEYS}
    )


def effective_rca_sections(tool, preferences=None, export=False):
    preferences = preferences or get_cross_link_preferences()
    group = "rca_export_sections_by_tool" if export else "rca_preview_sections_by_tool"
    return preferences.get(group, {}).get(
        tool, {key: True for key in RCA_SECTION_KEYS}
    )


def apply_rca_section_policy(data, tool, preferences=None, export=False):
    """Return a copy with disabled RCA narratives removed at the service boundary."""
    result = deepcopy(data or {})
    sections = effective_rca_sections(tool, preferences, export)
    for preference_key, data_keys in {
        "problem": ("problem", "problem_statement"),
        "root_cause": ("analysis", "root_cause"),
        "resolution": ("resolution",),
    }.items():
        if not sections.get(preference_key, True):
            for key in data_keys:
                result[key] = ""
    return result


def apply_rca_export_values(tool, root, l2, resolution, images=None, preferences=None):
    """Filter edited RCA text and its images before Word/PDF/PPT generation."""
    sections = effective_rca_sections(tool, preferences, export=True)
    values = {"problem": root, "root_cause": l2, "resolution": resolution}
    filtered_images = deepcopy(images or {})
    image_keys = {"problem": "problem", "root_cause": "root", "resolution": "resolution"}
    for key, image_key in image_keys.items():
        if not sections.get(key, True):
            values[key] = ""
            filtered_images[image_key] = []
    filtered_images["_enabled_sections"] = deepcopy(sections)
    return values["problem"], values["root_cause"], values["resolution"], filtered_images


def effective_sections(module, preferences=None, group="preview_sections_by_module"):
    preferences = preferences or get_cross_link_preferences()
    return preferences.get(group, {}).get(
        module, {key: True for key in SECTION_KEYS}
    )


def sanitize_export_payload(payload, preferences=None, module="search"):
    """Remove disabled sections server-side so hidden data cannot leak in exports."""
    preferences = preferences or get_cross_link_preferences()
    sections = effective_sections(module, preferences, "export_sections_by_module")
    result = deepcopy(payload or {})
    requested_sections = result.pop("export_sections", {})
    selectable_keys = SECTION_KEYS + (("communication_history",) if module == "command_center" else ())
    if isinstance(requested_sections, dict):
        sections = {
            key: bool(sections.get(key, True)) and requested_sections.get(key, True) is not False
            for key in selectable_keys
        }
    allowed_blocks = {
        "links": "linked_records", "windchill_references": "windchill_references",
        "text": "description", "cards": "incident_activity",
    }
    result["blocks"] = [
        block for block in result.get("blocks") or []
        if sections.get(block.get("section_key") or allowed_blocks.get(block.get("kind"), block.get("kind")), True)
    ]
    if not sections.get("information", True):
        result["fields"] = []
    if not sections.get("rca", True):
        for report in result.get("incident_reports") or []:
            for key in ("problem", "analysis", "resolution"):
                report[key] = ""
        report = result.get("incident_report") or {}
        for key in ("problem", "analysis", "resolution"):
            report[key] = ""
    return result


def sanitize_rca_cross_link_payload(payload, tool, preferences=None):
    """Apply a tool's shared Search-builder section choices to an RCA payload."""
    preferences = preferences or get_cross_link_preferences()
    sections = effective_rca_cross_link_sections(tool, preferences)
    scoped = deepcopy(preferences)
    scoped.setdefault("export_sections_by_module", {})[tool] = sections
    return sanitize_export_payload(payload, scoped, tool)


def sanitize_preview_result(result, preferences=None, module="search"):
    preferences = preferences or get_cross_link_preferences()
    sections = effective_sections(module, preferences, "preview_sections_by_module")
    result = deepcopy(result or {})
    if not sections.get("linked_records", True):
        result["linked_records"] = []
    for report in result.get("incident_reports") or []:
        if not sections.get("windchill_references", True):
            report["windchill_references"] = []
        if not sections.get("description", True):
            report["description"] = ""
        if not sections.get("incident_activity", True):
            report["work_notes"] = []
            report["additional_comments"] = []
        if not sections.get("rca", True):
            report["problem"] = report["analysis"] = report["resolution"] = ""
    result["incident_report"] = (
        result.get("incident_reports") or [result.get("incident_report")]
    )[0]
    public_preferences = deepcopy(preferences)
    public_preferences["sections"] = sections
    result["preferences"] = public_preferences
    return result

