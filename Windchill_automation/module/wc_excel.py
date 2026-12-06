"""
wc_excel.py — Parse Excel/CSV files to extract part numbers for test scenarios.

Supports .xlsx / .xls / .xlsm / .csv.
Auto-detects the part-number column by matching common header keywords;
falls back to a heuristic check on cell values if headers are non-standard.
"""
import io
import re


_PART_COLUMN_KEYWORDS = [
    "partnumber", "partno", "partnum",
    "itemnumber", "itemno",
    "number", "pn", "part", "item",
    "componentnumber", "componentno",
    "materialcode", "material",
]


def parse_part_numbers(file_bytes: bytes, filename: str, column_hint: str = None) -> dict:
    """
    Extract part numbers from an uploaded Excel or CSV file.

    Args:
        file_bytes:   Raw file content as bytes.
        filename:     Original filename (used to detect format).
        column_hint:  Optional exact column name to read; if omitted, auto-detects.

    Returns:
        {
            "success":      bool,
            "part_numbers": [str, ...],
            "column":       str,        # detected or specified column name
            "rows_parsed":  int,        # total rows in sheet
            "message":      str,
            "columns":      [str, ...]  # all column names (only when auto-detect fails)
        }
    """
    try:
        import pandas as pd
    except ImportError:
        return {"success": False, "message": "pandas is not installed — run: pip install pandas openpyxl"}

    try:
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

        if ext in ("xlsx", "xls", "xlsm"):
            df = pd.read_excel(io.BytesIO(file_bytes), dtype=str, sheet_name=0)
        elif ext == "csv":
            df = pd.read_csv(io.BytesIO(file_bytes), dtype=str)
        else:
            return {
                "success": False,
                "message": f"Unsupported file type: .{ext}. Please use .xlsx, .xls, or .csv",
            }

        # Normalise column names (strip whitespace)
        df.columns = [str(c).strip() for c in df.columns]

        col = _find_column(df, column_hint)
        if col is None:
            return {
                "success": False,
                "message": (
                    "Could not auto-detect a part-number column. "
                    f"Available columns: {list(df.columns)}. "
                    "Enter the exact column name in the 'Column hint' field and try again."
                ),
                "columns": list(df.columns),
            }

        raw = df[col].dropna().astype(str).str.strip()
        part_numbers = [p for p in raw if p and p.lower() not in ("nan", "none", "")]

        return {
            "success":      True,
            "part_numbers": part_numbers,
            "column":       col,
            "rows_parsed":  len(df),
            "message": (
                f"Extracted {len(part_numbers)} part number(s) from column '{col}' "
                f"({len(df)} rows scanned)"
            ),
        }

    except Exception as exc:
        return {"success": False, "message": f"Parse error: {exc}"}


# ── Internal helpers ──────────────────────────────────────────────────────────

def _find_column(df, hint: str = None):
    """Return the best-matching column name, or None."""
    if hint:
        # Exact match
        if hint in df.columns:
            return hint
        # Case-insensitive match
        for col in df.columns:
            if col.lower().strip() == hint.lower().strip():
                return col
        # Hint given but not found — don't fall through to auto-detect
        return None

    # Auto-detect by normalising header text and matching keywords
    for col in df.columns:
        norm = _norm(col)
        for kw in _PART_COLUMN_KEYWORDS:
            if norm == kw or norm.startswith(kw):
                return col

    # Heuristic: first column whose values look like part numbers
    for col in df.columns:
        sample = df[col].dropna().astype(str).head(10)
        hits = sum(1 for v in sample if _looks_like_part_number(v))
        if hits >= min(3, len(sample)):
            return col

    return None


def _norm(text: str) -> str:
    return re.sub(r'[\s_\-]+', '', text).lower()


def _looks_like_part_number(value: str) -> bool:
    v = value.strip()
    if len(v) < 3 or len(v) > 40:
        return False
    return bool(re.match(r'^[A-Za-z0-9][\w\-\.\/]+$', v))
