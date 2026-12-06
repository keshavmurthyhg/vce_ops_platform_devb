def _matches(row_value, op, value):
    row_value = "" if row_value is None else str(row_value)
    value = "" if value is None else str(value)

    if op == "equals":
        return row_value.strip().lower() == value.strip().lower()
    if op == "not_equals":
        return row_value.strip().lower() != value.strip().lower()
    if op == "contains":
        return value.strip().lower() in row_value.lower()
    if op == "not_contains":
        return value.strip().lower() not in row_value.lower()
    return True


def apply_custom_filters(rows, filters, tracker=None):
    """Filter a list of dict rows using user-defined filters.

    Each filter: {"tracker": "azure", "field": "status", "op": "equals" |
    "not_equals" | "contains" | "not_contains", "value": "..."}. A filter
    only applies when its `tracker` matches the `tracker` argument (or the
    filter has no tracker set, meaning it applies to every view). A row is
    kept only if it passes every applicable filter.
    """
    if not filters:
        return rows

    applicable = [
        f for f in filters
        if f.get("field") and (not f.get("tracker") or f.get("tracker") == tracker)
    ]
    if not applicable:
        return rows

    return [
        row for row in rows
        if all(_matches(row.get(f["field"]), f.get("op", "contains"), f.get("value", "")) for f in applicable)
    ]
