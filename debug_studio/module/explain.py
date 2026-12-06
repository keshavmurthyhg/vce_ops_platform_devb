"""
debug_studio/module/explain.py
Local, offline code understanding: break any previewed file into logical
groups (via code_groupers) and, for each one, work out what it does and why
it's there — using only the file itself and the rest of the loaded
workspace (a single bulk text scan finds cross-file references). No network
calls, no LLM, so it works with zero credentials and for every file type.

Two distinct outputs come out of this, on purpose:
  - what/why: a short, self-contained description of the block in isolation
    (signature, docstring, decorators, how many other places reference it).
  - linked: the *other* files this block actually depends on, resolved to
    their full code — the CSS rule styling an HTML element, the JS reacting
    to its data-role/data-action/id, and (best-effort) the Flask route that
    JS calls. That chain is what the "Linked Code" tab shows; "why" doesn't
    repeat it, it just points there.

For HTML files, also resolves the page's CSS (inline <style> blocks, linked
stylesheets, and — since Flask/Jinja child templates rarely carry their own
<link> tags — one level of {% extends %} up into the base template) so the
UI can render a real, styled preview of whichever group the user clicks.
"""

import re
from pathlib import Path, PurePosixPath

from .code_groupers import GROUPERS_BY_EXT, groups_for, groups_from_chunks
from .preview import _LANGUAGE_BY_EXT
from .workspace import MAX_FILE_BYTES_FOR_SEARCH, get_workspace, resolve_file

MAX_CALLERS = 6
RAW_CALLER_CAP = 20  # collected per key before module-priority sort + truncate to MAX_CALLERS
MAX_LINKED = 8
MIN_CALL_NAME_LEN = 4

# Common stdlib/builtin-ish method names that show up in `calls` all the time
# but are essentially never a workspace-local definition worth chasing down —
# excluding them cuts both noise (irrelevant "linked" entries) and cost (one
# fewer term the whole-workspace scan has to search for).
_COMMON_CALL_NAMES = {
    "get", "set", "add", "pop", "append", "join", "split", "strip", "lower",
    "upper", "format", "read", "write", "close", "open", "sort", "copy",
    "update", "remove", "clear", "count", "index", "insert", "extend",
    "reverse", "put", "send", "start", "stop", "run", "call", "init",
    "decode", "encode", "dumps", "loads", "print", "len", "str", "int",
    "list", "dict", "range", "map", "filter", "sorted", "enumerate", "zip",
    "match", "search", "compile", "keys", "values", "items",
}

_EXTENDS_RE = re.compile(r'\{%-?\s*extends\s+["\']([^"\']+)["\']\s*-?%\}')
_STYLE_BLOCK_RE = re.compile(r'<style\b[^>]*>(.*?)</style>', re.IGNORECASE | re.DOTALL)
_LINK_STYLESHEET_RE = re.compile(
    r'<link\b(?=[^>]*\brel=["\']stylesheet["\'])[^>]*\bhref=(["\'])(.*?)\1',
    re.IGNORECASE,
)
_URL_FOR_STATIC_RE = re.compile(r"url_for\(\s*['\"]static['\"]\s*,\s*filename\s*=\s*['\"]([^'\"]+)['\"]\s*\)")
MAX_PREVIEW_CSS_CHARS = 200_000

# Best-effort JS -> backend route chaining: extract URL-looking strings out
# of a JS handler's body, normalize both that and every Flask route's own
# decorator (collapsing <var> and ${var} segments to a wildcard), and look
# for an exact pattern match. This is deliberately conservative — no match
# just means no PY entry gets added, not an error.
_JS_URL_CALL_RE = re.compile(r"""(?:fetch|axios\.\w+|\$\.(?:get|post|ajax))\s*\(\s*[`'"]([^`'"]+)[`'"]""")
_HTML_URL_ATTR_RE = re.compile(r'\b(?:action|href)=["\'](/[^"\']*)["\']')
_PY_ROUTE_DECORATOR_RE = re.compile(r"@[\w.]+\.route\(\s*['\"]([^'\"]+)['\"]")
_URL_WILDCARD_RE = re.compile(r"<[^>]+>|\$\{[^}]+\}")
MAX_URL_CANDIDATES = 3

# Flask blueprints in this codebase each own a templates/ and statics/
# subfolder (see debug_studio_bp's own template_folder="templates",
# static_folder="statics") — so "same module" has to mean "same ancestor
# above one of these," not just "same first path segment," or a module's
# own CSS/JS in statics/ would rank no better than an unrelated sibling app.
_MODULE_BOUNDARY_SEGMENTS = {"templates", "statics", "static", "module", "modules", "help"}


def _module_root(path: str) -> str:
    parts = path.split("/")
    for i, p in enumerate(parts):
        if p in _MODULE_BOUNDARY_SEGMENTS:
            return "/".join(parts[:i])
    return "/".join(parts[:-1])


# ── Cross-file reference lookup + linked-code resolution ──────────────────
# One pass over the workspace does three things at once:
#   1. finds text references to each group's search_keys (id/class/data-*
#      for HTML, the bare selector for CSS, the name for functions/classes)
#   2. runs the same code_groupers used on the previewed file against every
#      other (language-supported) file too, building a per-path group index
#   3. that index lets a reference — or an outgoing `calls` name — resolve to
#      its *full* enclosing block elsewhere (the exact CSS rule, the exact
#      function body, etc.) instead of just the one matching line. That's
#      what powers the "Linked Code" tab.

def _scan_workspace(workspace_id: str, own_path: str, groups: list[dict]):
    keys_to_group_idx: dict[str, list[int]] = {}
    for i, g in enumerate(groups):
        for key in g.get("search_keys", []):
            keys_to_group_idx.setdefault(key, []).append(i)

    call_names = {
        c for g in groups for c in g.get("calls", [])
        if len(c) >= MIN_CALL_NAME_LEN and c not in _COMMON_CALL_NAMES
    }

    all_names = set(keys_to_group_idx) | call_names
    callers_by_idx: dict[int, list[dict]] = {i: [] for i, g in enumerate(groups) if g.get("search_keys")}
    groups_by_path: dict[str, list[dict]] = {}
    def_index: dict[str, list[tuple[str, dict]]] = {}
    if not all_names:
        return callers_by_idx, groups_by_path, def_index

    pattern = re.compile(r'\b(' + "|".join(re.escape(k) for k in all_names) + r')\b')

    ws = get_workspace(workspace_id)
    root = Path(ws["root"])

    for f in ws["files"]:
        if f["size"] > MAX_FILE_BYTES_FOR_SEARCH:
            continue
        try:
            text = (root / f["path"]).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        # One finditer pass over the whole file (not splitlines() + a
        # per-line .search()) — cheap to reject files with zero matches, and
        # for files that do match, line numbers/text are derived from the
        # match offset instead of re-scanning line by line. This is what
        # keeps large workspaces fast, since most files won't mention any of
        # one particular file's names at all.
        matches = list(pattern.finditer(text))
        if not matches:
            continue

        for m in matches:
            group_idxs = keys_to_group_idx.get(m.group(1))
            if not group_idxs:
                continue
            offset = m.start()
            lineno = text.count("\n", 0, offset) + 1
            line_start = text.rfind("\n", 0, offset) + 1
            line_end = text.find("\n", offset)
            if line_end == -1:
                line_end = len(text)
            line_text = text[line_start:line_end].strip()[:300]
            for idx in group_idxs:
                if f["path"] == own_path and lineno == groups[idx]["line"]:
                    continue
                bucket = callers_by_idx[idx]
                if len(bucket) >= RAW_CALLER_CAP:
                    continue
                bucket.append({"path": f["path"], "line": lineno, "text": line_text})

        if f["ext"] in GROUPERS_BY_EXT:
            try:
                file_groups = groups_for(f["ext"], text)
            except Exception:
                file_groups = []
            if file_groups:
                file_lines = text.split("\n")
                for g in file_groups:
                    g["snippet"] = "\n".join(file_lines[g["line"] - 1:g["end_line"]])
                    if g["name"] in call_names:
                        def_index.setdefault(g["name"], []).append((f["path"], g))
                groups_by_path[f["path"]] = file_groups

    own_module = _module_root(own_path)

    def _priority(c: dict) -> tuple:
        module_rank = 0 if _module_root(c["path"]) == own_module else (1 if c["path"].split("/")[0] == "common" else 2)
        resolved = _resolve_group_at(groups_by_path, c["path"], c["line"])
        # Prefer a match that resolves to real code (a CSS rule, a function)
        # over "another element happens to share this class/id" noise.
        kind_rank = 0 if resolved and resolved["kind"] in ("rule", "function", "class") else 1
        return (module_rank, kind_rank)

    for idx, bucket in callers_by_idx.items():
        bucket.sort(key=_priority)
        callers_by_idx[idx] = bucket[:MAX_CALLERS]

    return callers_by_idx, groups_by_path, def_index


def _resolve_group_at(groups_by_path: dict, path: str, line: int) -> dict | None:
    """Smallest group in `path` whose range contains `line`, or None."""
    best = None
    for g in groups_by_path.get(path, []):
        if g["line"] <= line <= g["end_line"]:
            if not best or (g["end_line"] - g["line"]) < (best["end_line"] - best["line"]):
                best = g
    return best


def _extract_urls(*texts: str) -> list[str]:
    urls = []
    for text in texts:
        for u in _JS_URL_CALL_RE.findall(text) + _HTML_URL_ATTR_RE.findall(text):
            if u.startswith("/") and u not in urls:
                urls.append(u)
    return urls[:MAX_URL_CANDIDATES]


def _find_py_route(workspace_id: str, url: str) -> dict | None:
    """Best-effort: the Flask route function whose @...route(...) matches url
    (both sides normalized: Flask's <var> and JS's ${var} both -> wildcard)."""
    target = _URL_WILDCARD_RE.sub("*", url).rstrip("/")
    ws = get_workspace(workspace_id)
    root = Path(ws["root"])
    for f in ws["files"]:
        if f["ext"] != "py" or f["size"] > MAX_FILE_BYTES_FOR_SEARCH:
            continue
        try:
            text = (root / f["path"]).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if "@" not in text or ".route(" not in text:
            continue
        for g in groups_for("py", text):
            for dec in g.get("decorators", []):
                m = _PY_ROUTE_DECORATOR_RE.search(dec)
                if not m:
                    continue
                if _URL_WILDCARD_RE.sub("*", m.group(1)).rstrip("/") == target:
                    lines = text.split("\n")
                    return {
                        "path": f["path"], "kind": g["kind"], "name": g["name"],
                        "line": g["line"], "end_line": g["end_line"],
                        "snippet": "\n".join(lines[g["line"] - 1:g["end_line"]]),
                    }
    return None


MAX_ELEMENT_LINKS = 2  # "another element also uses this class" is low-value; leave room for CSS/JS/PY


def _build_linked(group: dict, callers: list[dict], groups_by_path: dict, def_index: dict,
                   own_path: str, workspace_id: str) -> list[dict]:
    linked = []
    seen = set()
    n_element = 0

    def add(path, kind, name, line, end_line, snippet, relation):
        nonlocal n_element
        key = (path, line, end_line)
        if key in seen or len(linked) >= MAX_LINKED:
            return None
        if kind in ("element", "line"):
            if n_element >= MAX_ELEMENT_LINKS:
                return None
            n_element += 1
        seen.add(key)
        entry = {"relation": relation, "path": path, "kind": kind, "name": name,
                  "line": line, "end_line": end_line, "snippet": snippet}
        linked.append(entry)
        return entry

    # Outgoing: things this block calls, resolved to their real definition.
    js_entries = []

    def _track_if_js(entry):
        if entry and entry["path"].rsplit(".", 1)[-1] in ("js", "jsx", "ts", "tsx"):
            js_entries.append(entry)

    for name in group.get("calls", [])[:8]:
        if len(linked) >= MAX_LINKED:
            break
        for def_path, def_group in def_index.get(name, [])[:2]:
            if def_path == own_path and def_group["line"] == group["line"]:
                continue
            _track_if_js(add(def_path, def_group["kind"], def_group["name"], def_group["line"],
                              def_group["end_line"], def_group["snippet"], f"defines `{name}`, called above"))

    # Incoming: other places that reference this block's name/id/class/data-*,
    # resolved to their full enclosing block rather than just one line.
    for c in callers:
        if len(linked) >= MAX_LINKED:
            break
        resolved = _resolve_group_at(groups_by_path, c["path"], c["line"])
        if resolved:
            kind_label = "styles this" if resolved["kind"] == "rule" else "references this"
            _track_if_js(add(c["path"], resolved["kind"], resolved["name"], resolved["line"],
                              resolved["end_line"], resolved["snippet"], kind_label))
        else:
            _track_if_js(add(c["path"], "line", c["text"][:60], c["line"], c["line"], c["text"], "references this"))

    # For HTML elements specifically: chase any URL the element's own markup
    # or a linked JS handler calls, and see if it matches a Flask route.
    if group["kind"] == "element" and len(linked) < MAX_LINKED:
        texts = [group.get("snippet", "")] + [e["snippet"] for e in js_entries]
        for url in _extract_urls(*texts):
            if len(linked) >= MAX_LINKED:
                break
            route = _find_py_route(workspace_id, url)
            if route:
                add(route["path"], route["kind"], route["name"], route["line"], route["end_line"],
                    route["snippet"], f"backend route for `{url}`, called by the JS above")

    return linked


# ── What/why text, per group kind ──────────────────────────────────────────

def _what_text(group: dict) -> str:
    kind = group["kind"]
    if kind in ("function", "class"):
        doc_first_line = group["doc"].strip().splitlines()[0] if group["doc"].strip() else ""
        parts = [f"{group['signature']}."]
        if doc_first_line:
            parts.append(doc_first_line)
        if group["calls"]:
            shown = group["calls"][:8]
            more = f" (+{len(group['calls']) - 8} more)" if len(group["calls"]) > 8 else ""
            parts.append(f"Calls: {', '.join(shown)}{more}.")
        return " ".join(parts)
    if kind == "rule":
        n_lines = group["end_line"] - group["line"] - 1
        return f"CSS rule for `{group['name']}`, spanning {max(n_lines, 0)} declaration line(s)."
    if kind == "element":
        n_children = len(re.findall(r"<[A-Za-z]", group.get("snippet", ""))) - 1
        return f"HTML block {group['signature']}, containing roughly {max(n_children, 0)} nested element(s)."
    return f'Plain-text block starting with: "{group["signature"][:80]}".'


def _why_text(group: dict, callers: list[dict], n_linked: int) -> str:
    """Short, self-contained summary — the exact cross-file code lives in the
    Linked Code tab, so this deliberately doesn't repeat that list here."""
    kind = group["kind"]
    bits = []
    if group.get("decorators"):
        bits.append(f"Decorated with {', '.join(group['decorators'])}, which drives how it's wired into the app.")

    if callers:
        n = len(callers)
        plural = "s" if n != 1 else ""
        bits.append(f"Referenced in {n} other place{plural} in this workspace.")
        if n_linked:
            bits.append("See the Linked Code tab for the exact CSS/JS/code involved.")
        return " ".join(bits)

    if kind in ("function", "class"):
        bits.append("No other references found in this workspace — likely an entry point, "
                     "test-only helper, called dynamically, or unused.")
    elif kind == "rule":
        bits.append("No HTML/JS in this workspace references this selector by name — "
                     "may be unused, a base/reset style, or applied dynamically.")
    elif kind == "element":
        if group.get("search_keys"):
            bits.append("No script or stylesheet in this workspace references this element's "
                         "id/class/data attributes — likely styled generically or purely structural.")
        else:
            bits.append("This element has no id/class/data attribute to trace, so no cross-file "
                         "reference lookup was possible.")
    else:
        bits.append("This file type doesn't have a dedicated analyzer yet, so it's shown as a "
                     "plain block with no cross-file reference lookup.")
    return " ".join(bits)


# ── CSS resolution for the HTML render card ────────────────────────────────

def _resolve_workspace_asset(workspace_id: str, candidate: str, own_dir: str) -> str | None:
    if not candidate or candidate.startswith(("http://", "https://", "//", "data:")):
        return None
    ws = get_workspace(workspace_id)
    root = Path(ws["root"])
    all_paths = {f["path"] for f in ws["files"]}

    if candidate.startswith("/"):
        candidates = [candidate.lstrip("/")]
    else:
        candidates = [str(PurePosixPath(own_dir) / candidate) if own_dir else candidate]

    for c in candidates:
        norm = PurePosixPath(c).as_posix()
        if norm in all_paths:
            try:
                return (root / norm).read_text(encoding="utf-8", errors="ignore")
            except OSError:
                return None

    basename = PurePosixPath(candidate).name
    for p in all_paths:
        if PurePosixPath(p).name == basename:
            try:
                return (root / p).read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
    return None


def _collect_css_from_html(workspace_id: str, own_dir: str, content: str) -> list[str]:
    css_blobs = [m.group(1) for m in _STYLE_BLOCK_RE.finditer(content)]

    static_filenames = set()
    for _quote, href in _LINK_STYLESHEET_RE.findall(content):
        m = _URL_FOR_STATIC_RE.search(href)
        if m:
            static_filenames.add(m.group(1))
            continue
        text = _resolve_workspace_asset(workspace_id, href, own_dir)
        if text:
            css_blobs.append(text)

    for filename in static_filenames:
        text = (
            _resolve_workspace_asset(workspace_id, filename, "static")
            or _resolve_workspace_asset(workspace_id, PurePosixPath(filename).name, "")
        )
        if text:
            css_blobs.append(text)

    return css_blobs


def _collect_preview_css(workspace_id: str, rel_path: str, content: str) -> str:
    own_dir = str(PurePosixPath(rel_path).parent)
    if own_dir == ".":
        own_dir = ""

    css_blobs = _collect_css_from_html(workspace_id, own_dir, content)

    extends_m = _EXTENDS_RE.search(content)
    if extends_m:
        base_text = _resolve_workspace_asset(workspace_id, extends_m.group(1), own_dir)
        if base_text:
            css_blobs = _collect_css_from_html(workspace_id, own_dir, base_text) + css_blobs

    return "\n\n".join(css_blobs)[:MAX_PREVIEW_CSS_CHARS]


# ── Orchestration ───────────────────────────────────────────────────────────

def explain_file(workspace_id: str, rel_path: str) -> dict:
    fpath = resolve_file(workspace_id, rel_path)
    if not fpath.is_file():
        raise FileNotFoundError(rel_path)

    try:
        content = fpath.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise ValueError(f"Cannot read {rel_path}: {e}")

    ext = fpath.suffix.lstrip(".").lower()
    language = _LANGUAGE_BY_EXT.get(ext, "text")
    lines = content.split("\n")

    raw_groups = groups_for(ext, content) or groups_from_chunks(content)
    for g in raw_groups:
        g["snippet"] = "\n".join(lines[g["line"] - 1:g["end_line"]])

    callers_by_idx, groups_by_path, def_index = _scan_workspace(workspace_id, rel_path, raw_groups)

    groups = []
    for i, g in enumerate(raw_groups):
        callers = callers_by_idx.get(i, [])
        linked = _build_linked(g, callers, groups_by_path, def_index, rel_path, workspace_id)
        groups.append({
            "kind": g["kind"],
            "name": g["name"],
            "line": g["line"],
            "end_line": g["end_line"],
            "signature": g["signature"],
            "snippet": g["snippet"],
            "what": _what_text(g),
            "why": _why_text(g, callers, len(linked)),
            "linked": linked,
        })

    n_func = sum(1 for g in groups if g["kind"] in ("function", "class"))
    n_other = len(groups) - n_func
    if groups:
        if n_func and not n_other:
            overview = f"This file defines {n_func} function(s)/class(es)."
        elif n_other and not n_func:
            overview = f"This file breaks into {n_other} top-level block(s) ({groups[0]['kind']}-style)."
        else:
            overview = f"This file defines {n_func} function(s)/class(es) and {n_other} other block(s)."
    else:
        overview = "No groupable blocks were found in this file — see the raw content in the preview."

    result = {
        "path": rel_path,
        "language": language,
        "overview": overview,
        "groups": groups,
    }

    if ext in ("html", "htm"):
        result["preview_css"] = _collect_preview_css(workspace_id, rel_path, content)

    return result
