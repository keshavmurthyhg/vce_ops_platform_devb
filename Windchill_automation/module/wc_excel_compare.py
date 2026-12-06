"""Parse a Windchill XLSX export and compare it with requested WTParts."""
import re
from Windchill_automation.module.wc_search import _revision_from_version

_HEADER_ALIASES = {
    "number": "number", "part number": "number", "name": "name",
    "state": "state", "lifecycle state": "state", "version": "version",
    "revision": "revision", "type": "type", "object type": "type",
    "object type indicator": "type",
    "context": "context", "product": "context", "location": "context",
}


def compare_requested_with_export(requested, export_path, product_name=""):
    exported = parse_windchill_export(export_path)
    wanted = {str(n).strip().casefold(): str(n).strip() for n in requested}
    matches = {}
    for source in exported:
        key = str(source.get("number") or "").strip().casefold()
        if key not in wanted:
            continue
        object_type = str(source.get("type") or "").casefold()
        if object_type and any(label in object_type for label in ("cad", "epm", "document")):
            continue
        row = dict(source)
        row["number"] = wanted[key]
        row["revision"] = row.get("revision") or _revision_from_version(row.get("version"))
        if key not in matches or _version_key(row.get("version")) > _version_key(matches[key].get("version")):
            matches[key] = row
    return {
        "success": True,
        "parts": [matches[k] for k in wanted if k in matches],
        "not_found": [wanted[k] for k in wanted if k not in matches],
        "exported_rows": len(exported),
    }


def parse_windchill_export(path):
    import openpyxl
    workbook = openpyxl.load_workbook(path, data_only=True, read_only=True)
    headers, rows = None, []
    for values in workbook.active.iter_rows(values_only=True):
        cells = [" ".join(str(v or "").split()) for v in values]
        if not any(cells):
            continue
        if headers is None:
            normalized = [cell.casefold() for cell in cells]
            if not any(_HEADER_ALIASES.get(cell) == "number" for cell in normalized):
                continue
            headers = [_HEADER_ALIASES.get(cell, cell) for cell in normalized]
            continue
        record = {h: cells[i] for i, h in enumerate(headers)
                  if h in set(_HEADER_ALIASES.values()) and i < len(cells)}
        if record.get("number"):
            record.setdefault("name", "")
            record.setdefault("state", "")
            record.setdefault("version", "")
            record.setdefault("revision", _revision_from_version(record["version"]))
            record.setdefault("type", "wt.part.WTPart")
            record.setdefault("oid", "")
            rows.append(record)
    workbook.close()
    if headers is None:
        raise RuntimeError("The exported XLSX did not contain a Number column")
    return rows


def _version_key(version):
    return tuple(int(piece) for piece in re.findall(r"\d+", str(version or "")))
