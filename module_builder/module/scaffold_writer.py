"""
module_builder/module/scaffold_writer.py
==========================================
Orchestrates: validate the wizard spec -> build every generated file's
content in memory -> either return a preview (files + unified diffs,
nothing written) or actually write everything to disk and apply the
app.py / home_tiles.py patches.
"""

import difflib
import os

from module_builder.module import file_templates as tpl
from module_builder.module import patchers
from module_builder.module.spec import PROJECT_ROOT, check_collision, normalize

APP_PY_PATH = os.path.join(PROJECT_ROOT, "app.py")
HOME_TILES_PATH = os.path.join(PROJECT_ROOT, "common", "home_tiles.py")


def build_files(spec):
    """Returns {relative_path: content} for every file this spec generates."""
    slug = spec["id"]
    files = {
        f"{slug}/__init__.py": "",
        f"{slug}/{slug}_routes.py": tpl.build_routes_py(spec),
        f"{slug}/statics/{slug}.css": tpl.build_css(spec),
        f"{slug}/statics/{slug}.js": tpl.build_js(spec),
        f"{slug}/templates/{slug}.html": tpl.build_html(spec),
        f"{slug}/logs/.gitkeep": "",
    }
    if spec["gen_service"]:
        files[f"{slug}/module/__init__.py"] = ""
        files[f"{slug}/module/{slug}_service.py"] = tpl.build_service_py(spec)
    if spec["gen_help"]:
        files[f"{slug}/help/__init__.py"] = ""
        files[f"{slug}/help/{slug}_help.py"] = tpl.build_help_py(spec)
    if spec["gen_standalone_app"] and spec["port"]:
        files[f"{slug}/app.py"] = tpl.build_standalone_app_py(spec)
    return files


def _diff(old_text, new_text, filename):
    return "".join(difflib.unified_diff(
        old_text.splitlines(keepends=True),
        new_text.splitlines(keepends=True),
        fromfile=f"{filename} (current)",
        tofile=f"{filename} (after)",
    ))


def preview(payload):
    spec = normalize(payload)
    collisions = check_collision(spec["id"])

    files = build_files(spec)

    with open(APP_PY_PATH, "r", encoding="utf-8") as f:
        app_py_old = f.read()
    app_py_new, app_warnings = patchers.patch_app_py(app_py_old, spec)

    with open(HOME_TILES_PATH, "r", encoding="utf-8") as f:
        home_tiles_old = f.read()
    home_tiles_new, tiles_warnings = patchers.patch_home_tiles_py(home_tiles_old, spec)

    return {
        "spec": spec,
        "files": files,
        "app_py_diff": _diff(app_py_old, app_py_new, "app.py"),
        "home_tiles_diff": _diff(home_tiles_old, home_tiles_new, "common/home_tiles.py"),
        "collisions": collisions,
        "warnings": app_warnings + tiles_warnings,
    }


def create(payload):
    spec = normalize(payload)
    collisions = check_collision(spec["id"])
    if collisions:
        raise ValueError("Cannot create module: " + " ".join(collisions))

    files = build_files(spec)

    written = []
    for rel_path, content in files.items():
        abs_path = os.path.join(PROJECT_ROOT, rel_path.replace("/", os.sep))
        os.makedirs(os.path.dirname(abs_path), exist_ok=True)
        with open(abs_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
        written.append(rel_path)

    with open(APP_PY_PATH, "r", encoding="utf-8") as f:
        app_py_old = f.read()
    app_py_new, app_warnings = patchers.patch_app_py(app_py_old, spec)
    with open(APP_PY_PATH, "w", encoding="utf-8", newline="\n") as f:
        f.write(app_py_new)

    with open(HOME_TILES_PATH, "r", encoding="utf-8") as f:
        home_tiles_old = f.read()
    home_tiles_new, tiles_warnings = patchers.patch_home_tiles_py(home_tiles_old, spec)
    with open(HOME_TILES_PATH, "w", encoding="utf-8", newline="\n") as f:
        f.write(home_tiles_new)

    return {
        "success": True,
        "files_written": written,
        "warnings": app_warnings + tiles_warnings,
        "restart_required": True,
    }
