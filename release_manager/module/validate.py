"""
release_manager/module/validate.py
=====================================
Static-only validation of newly deployed files — this process has no way to
actually drive a separate deployment's running Flask app, so it cannot claim
automated functional testing. What it CAN do cheaply and honestly:

  - every deployed .py file at least parses (py_compile / doraise)
  - every deployed .html file's Jinja {% %} / {{ }} tags are balanced

Callers must pair this with a mandatory manual sign-off checkbox in the UI
before a release is finalized — see release_manager_routes.py.
"""

import py_compile
import tempfile
from pathlib import Path

from jinja2 import Environment, TemplateSyntaxError


def _check_python(path: Path):
    try:
        with tempfile.TemporaryDirectory() as tmp:
            py_compile.compile(str(path), cfile=str(Path(tmp) / "out.pyc"), doraise=True)
        return True, None
    except py_compile.PyCompileError as exc:
        return False, str(exc.exc_value)
    except OSError as exc:
        return False, str(exc)


def _check_html_braces(path: Path):
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return False, str(exc)

    try:
        Environment().parse(text)
    except TemplateSyntaxError as exc:
        return False, f"Jinja syntax error on line {exc.lineno}: {exc.message}"
    return True, None


def validate_files(target_root, rel_paths):
    """Returns {"ok": bool, "results": [{"path", "ok", "error"}]}."""
    target_root = Path(target_root)
    results = []

    for rel in rel_paths:
        full = target_root / rel
        if not full.is_file():
            results.append({"path": rel, "ok": False, "error": "file missing after deploy"})
            continue

        if rel.endswith(".py"):
            ok, error = _check_python(full)
        elif rel.endswith(".html"):
            ok, error = _check_html_braces(full)
        else:
            ok, error = True, None  # no static check defined — treated as pass

        results.append({"path": rel, "ok": ok, "error": error})

    return {"ok": all(r["ok"] for r in results), "results": results}
