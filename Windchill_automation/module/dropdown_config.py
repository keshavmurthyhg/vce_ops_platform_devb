"""Excel-backed configuration for Windchill automation dropdowns."""
from functools import lru_cache
from pathlib import Path
import re

from openpyxl import load_workbook


CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "windchill_dropdowns.xlsx"

SHEETS = {
    "products": ("Products", 1),
    "type": ("Types", 1),
    "template": ("Templates", 1),
    "degree_of_urgency": ("Degrees of Urgency", 1),
    "affects_machine_spec": ("Affects Machine Spec", 1),
    "affects_regulatory_compliance": ("Regulatory Compliance", 1),
    "design_location": ("Design Locations", 1),
    "release_target": ("Release Targets", 1),
    "method3_lifecycle_state": ("Lifecycle States", 1),
    "method3_part_category": ("Part Categories", 1),
}

TEMPLATE_RULE_COLUMNS = {
    "type": 1, "template": 2, "default_name": 3, "default_description": 4,
    "notes": 5, "part_selection_rule": 6, "mcn_planned_date_required": 7,
}


def _values(sheet, column):
    result = []
    seen = set()
    for row in sheet.iter_rows(min_row=2, min_col=column, max_col=column, values_only=True):
        value = str(row[0] or "").strip()
        key = value.casefold()
        if value and key not in seen:
            seen.add(key)
            result.append(value)
    return result


@lru_cache(maxsize=4)
def _load(path_text, modified_ns):
    workbook = load_workbook(path_text, data_only=True, read_only=True)
    try:
        options = {
            key: _values(workbook[sheet_name], column)
            for key, (sheet_name, column) in SHEETS.items()
        }
        reason_sheet = workbook["Reason Codes"]
        reasons = {}
        for stage, reason in reason_sheet.iter_rows(min_row=2, min_col=1, max_col=2, values_only=True):
            stage = str(stage or "").strip().upper()
            reason = str(reason or "").strip()
            if stage and reason:
                reasons.setdefault(stage, [])
                if reason not in reasons[stage]:
                    reasons[stage].append(reason)
        options["reason_code_by_stage"] = reasons
        options["reason_code"] = [reason for stage in reasons.values() for reason in stage]
        rules = []
        if "Template Rules" in workbook.sheetnames:
            sheet = workbook["Template Rules"]
            for row in sheet.iter_rows(min_row=2, max_col=7, values_only=True):
                notice_type, template, name, description, notes, selection, planned = row
                if not str(notice_type or "").strip() or not str(template or "").strip():
                    continue
                rules.append({
                    "type": str(notice_type).strip(),
                    "template": str(template).strip(),
                    "default_name": str(name or "").strip(),
                    "default_description": str(description or "").strip(),
                    "notes": str(notes or "").strip(),
                    "part_selection_rule": str(selection or "").strip(),
                    "mcn_planned_date_required": bool(planned),
                })
        options["template_rules"] = rules
        return options
    finally:
        workbook.close()


def load_dropdown_config(path=CONFIG_PATH):
    """Load dropdown values, automatically invalidating the cache after Excel edits."""
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(f"Windchill dropdown workbook not found: {target}")
    return _load(str(target), target.stat().st_mtime_ns)


def template_stage(template):
    """Return A/B/C/P/NP from a configured Stage ... DCN template label."""
    match = re.search(r"\bStage\s+(NP|[ABCP])\s+DCN\b", str(template or ""), re.I)
    return match.group(1).upper() if match else ""


def field_options(template=None, notice_type=None):
    """Return UI field options; reason codes are filtered by the selected template."""
    config = load_dropdown_config()
    result = {
        key: list(config[key]) for key in SHEETS
        if key not in {"products", "method3_lifecycle_state", "method3_part_category"}
    }
    rules = list(config.get("template_rules") or [])
    by_type = {}
    by_key = {}
    for rule in rules:
        by_type.setdefault(rule["type"], []).append(rule["template"])
        by_key[f'{rule["type"]}\u0000{rule["template"]}'] = dict(rule)
    if notice_type and notice_type in by_type:
        result["template"] = list(by_type[notice_type])
    result["templates_by_type"] = by_type
    result["template_rules"] = by_key
    result["fields_by_type"] = {
        "Design Change Notice": [
            "reason_code", "degree_of_urgency", "affects_machine_spec",
            "affects_regulatory_compliance", "design_location", "release_target",
        ],
        "Manufacturing Change Notice": ["degree_of_urgency"],
    }
    stage = template_stage(template)
    result["reason_code"] = list(config["reason_code_by_stage"].get(stage, []))
    result["reason_code_by_stage"] = {
        key: list(values) for key, values in config["reason_code_by_stage"].items()
    }
    return result


def template_rule(notice_type, template):
    """Return captured Windchill defaults and routing guidance for a type/template."""
    config = load_dropdown_config()
    wanted_type = str(notice_type or "").strip().casefold()
    wanted_template = str(template or "").strip().casefold()
    return next((dict(rule) for rule in config.get("template_rules", [])
                 if rule["type"].casefold() == wanted_type
                 and rule["template"].casefold() == wanted_template), {})


def is_selectable_product(value):
    """Reject workbook placeholders and products explicitly marked unusable."""
    compact = re.sub(r"[^a-z0-9]+", "", str(value or "").casefold())
    if not compact or compact in {"select", "selectproduct", "selectaproduct"}:
        return False
    return not compact.startswith("xdonotuse")


def products():
    return [
        value for value in load_dropdown_config()["products"]
        if is_selectable_product(value)
    ]


def method3_lifecycle_states():
    """Return lifecycle refinements maintained in the shared Excel workbook."""
    return list(load_dropdown_config().get("method3_lifecycle_state") or [])


def method3_part_categories():
    """Return Method 3 category records, including icon and product guidance."""
    workbook = load_workbook(CONFIG_PATH, data_only=True, read_only=True)
    try:
        if "Part Categories" not in workbook.sheetnames:
            return []
        result = []
        rows = workbook["Part Categories"].iter_rows(min_row=2, max_col=8, values_only=True)
        for category, windchill_type, icon_tokens, version_view, notice, product, attributes, notes in rows:
            label = str(category or "").strip()
            if label:
                result.append({
                    "category": label,
                    "windchill_type": str(windchill_type or "").strip(),
                    "icon_tokens": str(icon_tokens or "").strip(),
                    "version_view": str(version_view or "").strip(),
                    "change_notice": str(notice or "").strip(),
                    "product_scope": str(product or "").strip(),
                    "attributes": str(attributes or "").strip(),
                    "notes": str(notes or "").strip(),
                })
        return result
    finally:
        workbook.close()


def method3_category_rule(category):
    wanted = str(category or "").strip().casefold()
    return next((row for row in method3_part_categories()
                 if row["category"].casefold() == wanted), {})
