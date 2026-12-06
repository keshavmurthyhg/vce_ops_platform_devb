"""
debug_studio/module/workspace.py
Loads a local codebase folder into an in-memory workspace: a flat file index
plus a nested tree for the sidebar. Workspaces are process-local (no DB) —
they live only for the life of the running server, same as this platform's
other single-session tools (see excel_compare's current_app.config usage).
"""

import os
import time
import uuid
from pathlib import Path

DEFAULT_IGNORE_DIRS = {
    ".git", "node_modules", "venv", ".venv", "env", "__pycache__", "dist",
    "build", ".idea", ".vscode", ".mypy_cache", ".pytest_cache", "target",
    ".next", ".nuxt", "vendor", ".tox", "site-packages", "webview_data",
}

MAX_FILE_BYTES_FOR_SEARCH = 2 * 1024 * 1024   # 2 MB — skip content search on bigger files
MAX_FILES_PER_WORKSPACE = 20000

_WORKSPACES: dict[str, dict] = {}


def _is_ignored_dir(name: str) -> bool:
    return name in DEFAULT_IGNORE_DIRS or name.endswith(".egg-info")


def load_codebase(root_path: str) -> dict:
    """Scan root_path and register a new workspace. Returns the workspace dict."""
    root = Path(root_path).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"Not a directory: {root}")

    files = []
    truncated = False
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not _is_ignored_dir(d))
        for fname in sorted(filenames):
            fpath = Path(dirpath) / fname
            try:
                size = fpath.stat().st_size
            except OSError:
                continue
            rel = fpath.relative_to(root).as_posix()
            files.append({"path": rel, "ext": fpath.suffix.lstrip(".").lower(), "size": size})
            if len(files) >= MAX_FILES_PER_WORKSPACE:
                truncated = True
                break
        if truncated:
            break

    workspace_id = uuid.uuid4().hex[:12]
    _WORKSPACES[workspace_id] = {
        "id": workspace_id,
        "root": str(root),
        "files": files,
        "loaded_at": time.time(),
        "truncated": truncated,
    }
    return _WORKSPACES[workspace_id]


def get_workspace(workspace_id: str) -> dict:
    ws = _WORKSPACES.get(workspace_id)
    if not ws:
        raise KeyError(f"Unknown or expired workspace: {workspace_id}")
    return ws


def resolve_file(workspace_id: str, rel_path: str) -> Path:
    """Resolve rel_path against the workspace root, rejecting any path that
    escapes the root (traversal via '..', absolute paths, symlinks, etc.)."""
    ws = get_workspace(workspace_id)
    root = Path(ws["root"]).resolve()
    candidate = (root / rel_path).resolve()
    if candidate != root and os.path.commonpath([str(root), str(candidate)]) != str(root):
        raise ValueError(f"Path escapes workspace root: {rel_path}")
    return candidate


def build_tree(files: list[dict]) -> list[dict]:
    """Nest the flat file list into a folder tree for the sidebar."""
    root_children: dict = {}

    for f in files:
        parts = f["path"].split("/")
        children = root_children
        for i, part in enumerate(parts):
            is_leaf = i == len(parts) - 1
            if is_leaf:
                children[part] = {
                    "name": part, "type": "file",
                    "path": f["path"], "size": f["size"], "ext": f["ext"],
                }
            else:
                node = children.setdefault(part, {"name": part, "type": "dir", "children": {}})
                children = node["children"]

    def _finalize(children: dict) -> list[dict]:
        items = []
        for node in children.values():
            if node["type"] == "dir":
                node = {**node, "children": _finalize(node["children"])}
            items.append(node)
        items.sort(key=lambda n: (n["type"] != "dir", n["name"].lower()))
        return items

    return _finalize(root_children)
