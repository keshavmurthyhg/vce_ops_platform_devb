"""
debug_studio/module/fixer.py
Copy-then-edit fix workflow: proposed fixes are written to a working copy
under this module's own storage (never the target codebase), diffed against
the current original, and only overwrite the real file on explicit
apply_fix() — which first backs up the original.
"""

import difflib
import time
from pathlib import Path

from .workspace import resolve_file

_STORE_ROOT = Path(__file__).resolve().parent.parent / "workspace_store"


def _working_copy_path(workspace_id: str, rel_path: str) -> Path:
    return _STORE_ROOT / workspace_id / rel_path


def stage_fix(workspace_id: str, rel_path: str, new_content: str) -> dict:
    """Write new_content to a working copy and return a diff against the
    current original file. Never touches the original."""
    original_path = resolve_file(workspace_id, rel_path)
    original_text = (
        original_path.read_text(encoding="utf-8", errors="replace")
        if original_path.is_file() else ""
    )

    working_path = _working_copy_path(workspace_id, rel_path)
    working_path.parent.mkdir(parents=True, exist_ok=True)
    working_path.write_text(new_content, encoding="utf-8")

    diff_lines = list(difflib.unified_diff(
        original_text.splitlines(keepends=True),
        new_content.splitlines(keepends=True),
        fromfile=f"a/{rel_path}",
        tofile=f"b/{rel_path}",
    ))
    return {
        "path": rel_path,
        "diff": "".join(diff_lines),
        "unchanged": new_content == original_text,
    }


def get_working_copy(workspace_id: str, rel_path: str) -> str:
    working_path = _working_copy_path(workspace_id, rel_path)
    if not working_path.is_file():
        raise FileNotFoundError(rel_path)
    return working_path.read_text(encoding="utf-8", errors="replace")


def apply_fix(workspace_id: str, rel_path: str) -> dict:
    """Promote the staged working copy over the real file. Backs up the
    original first (<file>.bak.<unix-ts> next to it) if it already existed."""
    working_path = _working_copy_path(workspace_id, rel_path)
    if not working_path.is_file():
        raise FileNotFoundError(f"No staged fix for {rel_path}")

    original_path = resolve_file(workspace_id, rel_path)
    backup_path = None
    if original_path.is_file():
        backup_path = original_path.with_name(f"{original_path.name}.bak.{int(time.time())}")
        backup_path.write_text(
            original_path.read_text(encoding="utf-8", errors="replace"), encoding="utf-8"
        )

    original_path.parent.mkdir(parents=True, exist_ok=True)
    original_path.write_text(
        working_path.read_text(encoding="utf-8", errors="replace"), encoding="utf-8"
    )

    return {"path": rel_path, "backup": str(backup_path) if backup_path else None}


def discard_fix(workspace_id: str, rel_path: str) -> None:
    working_path = _working_copy_path(workspace_id, rel_path)
    if working_path.is_file():
        working_path.unlink()
