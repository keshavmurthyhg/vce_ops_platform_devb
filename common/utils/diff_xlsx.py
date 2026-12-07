"""
common/utils/diff_xlsx.py
============================
Exports an environment diff to a downloadable .xlsx workbook — shared by
env_data_sync (data rehost diff) and release_manager (code promotion diff),
since both are built on common.utils.fs_diff.diff_scans and produce the
exact same row shape: {"path", "status", "source_meta", "target_meta"}.
"""

import io
import re
from datetime import datetime

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

_STATUS_FILLS = {
    "added":    PatternFill("solid", fgColor="DFF6DD"),
    "removed":  PatternFill("solid", fgColor="FDE8E8"),
    "modified": PatternFill("solid", fgColor="FFF4CE"),
}
_HEADER_FILL = PatternFill("solid", fgColor="222222")
_HEADER_FONT = Font(color="FFFFFF", bold=True)
_TITLE_FONT = Font(bold=True)

# Per-line-diff-row css (see common/utils/text_diff.build_diff_rows and
# release_manager/module/service._demote_env_specific_rows) -> fill color.
_ROW_CSS_FILLS = {
    "added":        PatternFill("solid", fgColor="DFF6DD"),
    "removed":      PatternFill("solid", fgColor="FDE8E8"),
    "updated":      PatternFill("solid", fgColor="FFF4CE"),
    "env-specific": PatternFill("solid", fgColor="E8E8E8"),
}
_ROW_CSS_LABELS = {
    "normal": "", "blank": "", "added": "Added", "removed": "Removed",
    "updated": "Modified", "env-specific": "Environment-specific",
}


def _fmt_meta(meta, field):
    if not meta:
        return None
    if field == "size":
        return meta["size"]
    if field == "mtime":
        return datetime.fromtimestamp(meta["mtime"]).strftime("%Y-%m-%d %H:%M:%S")
    return None


def _source_release_cells(source_release):
    """Return compact workbook headings for a finalized source release."""
    if not source_release:
        return None
    version = source_release.get("version")
    released_at = source_release.get("released_at")
    commit = source_release.get("short_commit") or source_release.get("commit")
    try:
        released = datetime.fromisoformat(str(released_at).replace("Z", "+00:00"))
        released_label = (
            f"{released.strftime('%b')} {released.day:02d}, {released.year:04d}, "
            f"{released.strftime('%I:%M %p')}"
        )
    except (TypeError, ValueError):
        released_label = released_at
    return [
        f"Source release: v{version}" if version else "Source release",
        f"Released: {released_label}" if released_label else None,
        f"Commit: {commit}" if commit else None,
    ]


def build_diff_workbook(rows, source_env, target_env, sheet_title="Diff",
                        source_release=None):
    """rows: list of {"path", "status", "source_meta", "target_meta"} (see
    common.utils.fs_diff.diff_scans). Returns a BytesIO positioned at 0,
    ready for send_file."""
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_title[:31]  # Excel sheet-name length limit

    ws.append([f"Source: {source_env}", f"Target: {target_env}",
               f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"])
    for cell in ws[1]:
        cell.font = _TITLE_FONT
    release_cells = _source_release_cells(source_release)
    if release_cells:
        ws.append(release_cells)
        for cell in ws[ws.max_row]:
            cell.font = _TITLE_FONT
    ws.append([f"Added: {sum(1 for r in rows if r['status'] == 'added')}",
               f"Removed: {sum(1 for r in rows if r['status'] == 'removed')}",
               f"Modified: {sum(1 for r in rows if r['status'] == 'modified')}"])
    ws.append([])

    headers = ["Path", "Status", f"{source_env} Size", f"{source_env} Modified",
               f"{target_env} Size", f"{target_env} Modified"]
    ws.append(headers)
    header_row_idx = ws.max_row
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=header_row_idx, column=col_idx)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL

    for row in sorted(rows, key=lambda r: r["path"]):
        ws.append([
            row["path"],
            row["status"],
            _fmt_meta(row.get("source_meta"), "size"),
            _fmt_meta(row.get("source_meta"), "mtime"),
            _fmt_meta(row.get("target_meta"), "size"),
            _fmt_meta(row.get("target_meta"), "mtime"),
        ])
        fill = _STATUS_FILLS.get(row["status"])
        if fill:
            for col_idx in range(1, len(headers) + 1):
                ws.cell(row=ws.max_row, column=col_idx).fill = fill

    ws.freeze_panes = f"A{header_row_idx + 1}"
    ws.auto_filter.ref = f"A{header_row_idx}:F{header_row_idx}"
    for i, width in enumerate((60, 12, 14, 20, 14, 20), start=1):
        ws.column_dimensions[get_column_letter(i)].width = width

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def _write_text_cell(ws, row, col, value):
    """Writes `value` as a literal string cell, never as a formula. A raw
    line of source code that happens to start with "=" (very common in this
    codebase: docstring separator lines look like "====...===") makes
    openpyxl auto-detect data_type="f" (formula) purely from that leading
    character — the resulting <f> element isn't valid formula syntax, so
    Excel refuses to open the file until it "repairs" it by deleting that
    record. Setting data_type back to "s" after assigning the value forces
    a plain inline string regardless of what the text starts with. Also
    strips ASCII control characters (e.g. a stray NUL/vertical-tab in a
    minified JS diff line) that openpyxl's IllegalCharacterError otherwise
    rejects outright, aborting the whole download."""
    if isinstance(value, str):
        value = ILLEGAL_CHARACTERS_RE.sub("", value)
    cell = ws.cell(row=row, column=col, value=value)
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
        cell.data_type = "s"
    return cell


_INVALID_SHEET_CHARS = re.compile(r"[\[\]:\*\?/\\]")


def _safe_sheet_name(path, used):
    """Excel sheet names: no [ ] : * ? / \\, max 31 chars, unique within the
    workbook — de-duped with a numeric suffix on collision (common after
    truncating two long, similarly-prefixed paths down to 31 chars)."""
    base = _INVALID_SHEET_CHARS.sub("_", path)[:31] or "sheet"
    name = base
    n = 2
    while name in used:
        suffix = f"~{n}"
        name = base[:31 - len(suffix)] + suffix
        n += 1
    used.add(name)
    return name


def build_detailed_diff_workbook(rows, source_env, target_env, file_diffs,
                                 source_release=None):
    """Line-level code-changes report: a Summary sheet (same shape as
    build_diff_workbook) followed by one sheet per MODIFIED file — added/
    removed files are skipped here since there's nothing to line-diff (a
    new file, or one no longer present, isn't a "change" to review line by
    line). `file_diffs`: {rel_path: result of
    release_manager.module.service.file_content_diff()} for every modified
    path. Returns a BytesIO positioned at 0, ready for send_file."""
    wb = Workbook()
    summary = wb.active
    summary.title = "Summary"

    modified_rows = [r for r in rows if r["status"] == "modified"]
    summary.append([f"Source: {source_env}", f"Target: {target_env}",
                     f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"])
    for cell in summary[1]:
        cell.font = _TITLE_FONT
    release_cells = _source_release_cells(source_release)
    if release_cells:
        summary.append(release_cells)
        for cell in summary[summary.max_row]:
            cell.font = _TITLE_FONT
    summary.append([f"Modified files: {len(modified_rows)}"])
    summary.append([])
    summary.append(["Path", "Status"])
    header_row_idx = summary.max_row
    for col_idx in (1, 2):
        cell = summary.cell(row=header_row_idx, column=col_idx)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
    for row in sorted(modified_rows, key=lambda r: r["path"]):
        summary.append([row["path"], row["status"]])
    summary.column_dimensions["A"].width = 70
    summary.column_dimensions["B"].width = 14

    used_names = {"Summary"}
    for row in sorted(modified_rows, key=lambda r: r["path"]):
        path = row["path"]
        result = file_diffs.get(path) or {}
        if not result.get("available"):
            continue

        ws = wb.create_sheet(_safe_sheet_name(path, used_names))
        ws.append([path])
        ws["A1"].font = _TITLE_FONT
        ws.append([])
        headers = ["Line", f"{target_env} (current)", f"{source_env} (incoming)", "Change"]
        ws.append(headers)
        header_row_idx = ws.max_row
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=header_row_idx, column=col_idx)
            cell.font = _HEADER_FONT
            cell.fill = _HEADER_FILL

        old_rows, new_rows = result["old_rows"], result["new_rows"]
        for i, (old_row, new_row) in enumerate(zip(old_rows, new_rows), start=1):
            # An "added" row pair's current-side is "blank" padding (nothing
            # was there before) — falling back to the OLD side's css here
            # would pick that "blank" instead of the new side's real
            # "added" status, leaving Change empty. Prefer whichever side
            # isn't just padding; "normal"/"env-specific" agree on both
            # sides already, so this only changes behavior for added/removed.
            css = new_row["css"] if new_row["css"] != "blank" else old_row["css"]
            row_idx = header_row_idx + i
            ws.cell(row=row_idx, column=1, value=i)
            _write_text_cell(ws, row_idx, 2, old_row["text"])
            _write_text_cell(ws, row_idx, 3, new_row["text"])
            ws.cell(row=row_idx, column=4, value=_ROW_CSS_LABELS.get(css, ""))
            fill = _ROW_CSS_FILLS.get(css)
            if fill:
                for col_idx in range(1, len(headers) + 1):
                    ws.cell(row=row_idx, column=col_idx).fill = fill

        ws.freeze_panes = f"A{header_row_idx + 1}"
        for i, width in enumerate((8, 60, 60, 20), start=1):
            ws.column_dimensions[get_column_letter(i)].width = width

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
