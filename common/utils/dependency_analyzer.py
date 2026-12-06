"""
common/utils/dependency_analyzer.py
=====================================
Static import-graph analyzer backing the Module Map tool (module_map/).

Parses every first-party .py file under the registered Flask module folders
(see SCOPE_DIRS) with `ast` — no code is executed — and walks Import /
ImportFrom nodes to build a file-level dependency graph. Reachability is then
computed via BFS from every legitimate entry point: the combined app.py plus
each module's own standalone app.py / app_desktop.py (see the "Individual
modules can also be run standalone" block at the top of app.py). A file with
zero incoming edges and that isn't itself an entry point is a strong "unused"
candidate — safe to move to unused/ — but should still be read before moving,
since the analyzer only sees import statements (subprocess calls to other
.py files or importlib.import_module()/__import__() string dynamic loads are
NOT executed and are only surfaced as "review" flags — this codebase was
audited to have none of the former, see module_map's help page).

Cascade rule: a directory's __init__.py is marked reachable as soon as ANY
sibling file in that package is reached, since Python always executes a
package's __init__ when importing any of its submodules — matching real
import semantics even though no direct edge to __init__.py may exist.
"""

import ast
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

# Same set of module folders registered as Flask blueprints in app.py, plus
# "common" (shared framework code, not a blueprint itself but imported by
# every module). Utility folders that aren't Flask modules (drivers/, jobs/,
# scripts/, test_ui/, data/, uploads/, outputs/, logs/, dist/, build/,
# nltk_data/, unused/) are intentionally out of scope.
SCOPE_DIRS = [
    "bulk", "converter", "dcn_analytics", "excel_compare",
    "excel_merge", "operations_center", "report", "search", "word_compare",
    "windchill_monitoring", "gz_reader", "log_analyzer", "Windchill_automation",
    "gantt", "checklist", "event_viewer", "incident_closure", "module_map", "common",
    "env_data_sync", "release_manager", "debug_studio", "leave_tracker", "rca_diagram",
    "command_center", "automation_controls", "notification_controls",
]


def _path_to_module(p: Path) -> str:
    rel = p.relative_to(PROJECT_ROOT)
    parts = list(rel.parts)
    if parts[-1] == "__init__.py":
        parts = parts[:-1]
    else:
        parts[-1] = parts[-1][:-3]
    return ".".join(parts)


def _resolve_relative(cur_mod, is_pkg_init, level, mod_name):
    cur_parts = cur_mod.split(".")
    base = cur_parts if is_pkg_init else cur_parts[:-1]
    up = level - 1
    if up > 0:
        base = base[:-up] if up <= len(base) else []
    if mod_name:
        base = base + mod_name.split(".")
    return ".".join(base)


def _analyze_file(p: Path, cur_mod: str, is_pkg_init: bool):
    """Returns (raw_import_targets: set[str], dynamic_calls: list[str], error: str|None, loc: int)."""
    try:
        src = p.read_text(encoding="utf-8", errors="replace")
        loc = src.count("\n") + 1
        tree = ast.parse(src, filename=str(p))
    except SyntaxError as e:
        return set(), [], f"SyntaxError: {e.msg} (line {e.lineno})", 0

    targets = set()
    dyn = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                targets.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            base = (_resolve_relative(cur_mod, is_pkg_init, node.level, node.module)
                    if node.level and node.level > 0 else (node.module or ""))
            if not base:
                continue
            for alias in node.names:
                if alias.name == "*":
                    targets.add(base)
                else:
                    targets.add(f"{base}.{alias.name}")
        elif isinstance(node, ast.Call):
            fname = node.func.attr if isinstance(node.func, ast.Attribute) else (
                node.func.id if isinstance(node.func, ast.Name) else None)
            if fname in ("import_module", "__import__"):
                for a in node.args:
                    if isinstance(a, ast.Constant) and isinstance(a.value, str):
                        dyn.append(a.value)
    return targets, dyn, None, loc


def _longest_match(target: str, module_to_path: dict) -> Path | None:
    """Resolve an import target string to the most specific known file,
    e.g. 'report.module.doc_generator' -> report/module/doc_generator.py,
    falling back to the containing package's __init__.py if only the
    package (not the named attribute) is a real file — covers
    'from report.module import doc_generator' where doc_generator is a
    function, not a submodule."""
    if target in module_to_path:
        return module_to_path[target]
    parts = target.split(".")
    for i in range(len(parts) - 1, 0, -1):
        candidate = ".".join(parts[:i])
        if candidate in module_to_path:
            return module_to_path[candidate]
    return None


def build_graph():
    all_files = []
    for d in SCOPE_DIRS:
        for p in (PROJECT_ROOT / d).rglob("*.py"):
            if "__pycache__" in p.parts:
                continue
            all_files.append(p)
    root_app = PROJECT_ROOT / "app.py"
    all_files.append(root_app)

    module_to_path = {}
    path_to_mod = {}
    for p in all_files:
        mod = _path_to_module(p)
        module_to_path[mod] = p
        path_to_mod[p] = mod

    file_info = {}   # path -> dict(targets, dyn, error, loc)
    for p in all_files:
        cur_mod = path_to_mod[p]
        is_pkg_init = p.name == "__init__.py"
        targets, dyn, error, loc = _analyze_file(p, cur_mod, is_pkg_init)
        file_info[p] = {"targets": targets, "dyn": dyn, "error": error, "loc": loc}

    # Direct edges (for the diagram) — resolve each raw target to one file.
    direct_edges = {p: set() for p in all_files}   # p -> set of files it imports
    for p, info in file_info.items():
        for tgt in info["targets"]:
            dest = _longest_match(tgt, module_to_path)
            if dest and dest != p:
                direct_edges[p].add(dest)

    reverse_edges = {p: set() for p in all_files}
    for p, dests in direct_edges.items():
        for d in dests:
            reverse_edges[d].add(p)

    # Entry points: root app.py + each module's own standalone app.py/app_desktop.py
    entry_points = {root_app}
    for d in SCOPE_DIRS:
        for name in ("app.py", "app_desktop.py"):
            fp = PROJECT_ROOT / d / name
            if fp.exists():
                entry_points.add(fp)

    visited = set()
    queue = list(entry_points)
    while queue:
        cur = queue.pop()
        if cur in visited:
            continue
        visited.add(cur)
        for dest in direct_edges.get(cur, ()):
            if dest not in visited:
                queue.append(dest)

    # A visited submodule implies Python executed every ancestor package's
    # __init__.py on the way to importing it (dcn_analytics.module.logic.x
    # requires dcn_analytics/__init__.py AND dcn_analytics/module/__init__.py
    # AND dcn_analytics/module/logic/__init__.py to run) — walk up to the
    # scope root for every visited file, not just its immediate parent.
    changed = True
    while changed:
        changed = False
        for p in list(visited):
            d = p.parent
            while True:
                initp = d / "__init__.py"
                if initp in module_to_path.values() and initp not in visited:
                    visited.add(initp)
                    changed = True
                if d == PROJECT_ROOT:
                    break
                d = d.parent

    dynamic_calls = {p: info["dyn"] for p, info in file_info.items() if info["dyn"]}

    modules = {}
    for p in all_files:
        if p == root_app:
            top = "app.py"
        else:
            top = p.relative_to(PROJECT_ROOT).parts[0]
        modules.setdefault(top, []).append(p)

    return {
        "all_files": all_files,
        "file_info": file_info,
        "direct_edges": direct_edges,
        "reverse_edges": reverse_edges,
        "entry_points": entry_points,
        "visited": visited,
        "dynamic_calls": dynamic_calls,
        "modules": modules,
        "path_to_mod": path_to_mod,
    }


def _rel(p: Path) -> str:
    return str(p.relative_to(PROJECT_ROOT)).replace("\\", "/")


def get_module_map():
    """Public entry point — returns a JSON-serializable dependency map."""
    from common.home_tiles import HOME_TILES_BY_ID

    g = build_graph()
    out_modules = []
    total = used = unused = errors = 0

    for top, files in sorted(g["modules"].items()):
        if top == "app.py":
            continue
        entry = HOME_TILES_BY_ID.get(top)
        label = entry["title"] if entry else top.replace("_", " ").title()

        file_rows = []
        mod_used = mod_unused = mod_err = 0
        for p in sorted(files):
            info = g["file_info"][p]
            is_entry = p in g["entry_points"]
            if info["error"]:
                status = "syntax_error"
                mod_err += 1
            elif p in g["visited"]:
                status = "used"
                mod_used += 1
            else:
                status = "unused"
                mod_unused += 1

            file_rows.append({
                "path": _rel(p),
                "name": p.name,
                "status": status,
                "is_entry": is_entry,
                "error": info["error"],
                "loc": info["loc"],
                "imports": sorted(_rel(d) for d in g["direct_edges"].get(p, ())),
                "imported_by": sorted(_rel(d) for d in g["reverse_edges"].get(p, ())),
            })

        total += len(file_rows)
        used += mod_used
        unused += mod_unused
        errors += mod_err

        out_modules.append({
            "id": top,
            "label": label,
            "total": len(file_rows),
            "used": mod_used,
            "unused": mod_unused,
            "syntax_error": mod_err,
            "files": file_rows,
        })

    dyn_calls = [
        {"file": _rel(p), "calls": calls}
        for p, calls in sorted(g["dynamic_calls"].items(), key=lambda kv: _rel(kv[0]))
    ]

    return {
        "entry_points": sorted(_rel(p) for p in g["entry_points"]),
        "modules": out_modules,
        "dynamic_import_calls": dyn_calls,
        "summary": {
            "total_files": total,
            "used": used,
            "unused": unused,
            "syntax_error": errors,
            "modules_scanned": len(out_modules),
        },
    }
