"""
debug_studio/module/preview.py
Static code preview: file content plus a lightweight structural summary
(functions/classes + first docstring line for Python) so an engineer can see
what a file does without executing it.
"""

import ast

from .workspace import resolve_file

MAX_PREVIEW_BYTES = 2 * 1024 * 1024  # 2 MB

_LANGUAGE_BY_EXT = {
    "py": "python", "js": "javascript", "jsx": "javascript", "ts": "typescript",
    "tsx": "typescript", "html": "html", "htm": "html", "css": "css",
    "json": "json", "md": "markdown", "java": "java", "go": "go", "rb": "ruby",
    "sql": "sql", "sh": "bash", "bash": "bash", "ps1": "powershell",
    "yml": "yaml", "yaml": "yaml", "xml": "xml", "c": "c", "h": "c",
    "cpp": "cpp", "hpp": "cpp", "cs": "csharp", "bat": "batch", "txt": "text",
}


def preview_file(workspace_id: str, rel_path: str) -> dict:
    fpath = resolve_file(workspace_id, rel_path)
    if not fpath.is_file():
        raise FileNotFoundError(rel_path)

    size = fpath.stat().st_size
    truncated = size > MAX_PREVIEW_BYTES
    try:
        content = fpath.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise ValueError(f"Cannot read {rel_path}: {e}")

    if truncated:
        content = content[:MAX_PREVIEW_BYTES] + "\n\n… [truncated — file too large for full preview] …"

    ext = fpath.suffix.lstrip(".").lower()
    result = {
        "path": rel_path,
        "content": content,
        "size": size,
        "truncated": truncated,
        "language": _LANGUAGE_BY_EXT.get(ext, "text"),
        "outline": [],
    }

    if ext == "py" and not truncated:
        result["outline"] = _python_outline(content)

    return result


def _python_outline(content: str) -> list[dict]:
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return []

    outline = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            doc = ast.get_docstring(node)
            outline.append({
                "kind": kind,
                "name": node.name,
                "line": node.lineno,
                "end_line": getattr(node, "end_lineno", node.lineno),
                "doc": doc.strip().splitlines()[0] if doc else None,
            })
    outline.sort(key=lambda o: o["line"])
    return outline
