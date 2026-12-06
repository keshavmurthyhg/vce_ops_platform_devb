"""
debug_studio/module/rca.py
Orchestrates root-cause analysis: gathers context (explicitly selected files
plus any files mentioned in a pasted traceback), calls the LLM, and stages
each proposed fix as a working copy via fixer.stage_fix().
"""

import re
from pathlib import Path

from . import fixer
from .llm_client import analyze_and_fix
from .workspace import get_workspace, resolve_file

_TRACEBACK_FILE_RE = re.compile(r'File "([^"]+)", line (\d+)')
MAX_CONTEXT_FILES = 8


def _extract_traceback_paths(issue_description: str, workspace_root: str) -> list[str]:
    """Best-effort: pull relative paths out of a pasted Python traceback that
    fall inside the loaded workspace root."""
    root = Path(workspace_root)
    found = []
    for match in _TRACEBACK_FILE_RE.finditer(issue_description):
        raw_path = Path(match.group(1))
        try:
            rel = raw_path.resolve().relative_to(root)
        except (ValueError, OSError):
            continue
        rel_str = rel.as_posix()
        if rel_str not in found:
            found.append(rel_str)
    return found


def run_analysis(workspace_id: str, issue_description: str, target_paths: list[str]) -> dict:
    ws = get_workspace(workspace_id)

    issue_description = (issue_description or "").strip()
    if not issue_description:
        raise ValueError("Describe the problem before running analysis.")

    paths = list(dict.fromkeys(target_paths or []))
    for extra in _extract_traceback_paths(issue_description, ws["root"]):
        if extra not in paths:
            paths.append(extra)

    if not paths:
        raise ValueError(
            "No target files selected, and none could be inferred from the problem description."
        )

    files = []
    for rel_path in paths[:MAX_CONTEXT_FILES]:
        try:
            fpath = resolve_file(workspace_id, rel_path)
        except ValueError:
            continue
        if not fpath.is_file():
            continue
        files.append({
            "path": rel_path,
            "content": fpath.read_text(encoding="utf-8", errors="replace"),
        })

    if not files:
        raise ValueError("None of the target files could be read.")

    result = analyze_and_fix(issue_description=issue_description, files=files)

    diffs = [
        fixer.stage_fix(workspace_id, fixed["path"], fixed["content"])
        for fixed in result.get("fixed_files", [])
        if fixed.get("path")
    ]

    return {
        "root_cause": result.get("root_cause", ""),
        "explanation": result.get("explanation", ""),
        "diffs": diffs,
    }
