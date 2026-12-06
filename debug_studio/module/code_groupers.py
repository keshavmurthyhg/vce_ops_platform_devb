"""
debug_studio/module/code_groupers.py
Per-language "break this file into logical groups" strategies used by
explain.py. Every grouper returns a list of dicts with the same shape:
    {kind, name, line, end_line, signature, calls, doc, decorators, search_keys}
so explain.py can treat any file type uniformly. `search_keys` is the list of
tokens explain.py cross-references against the rest of the workspace to find
this block's dependents/dependencies — for HTML elements that's the id, every
class, and every data-* attribute value (not just the first class), since
this codebase's actual event-wiring pattern is `data-role="x"` / `data-
action="x"` picked up by delegated JS listeners, not inline onclick=. Python
uses the stdlib `ast` module; everything else uses regex/brace-matching
heuristics — these are deliberately best-effort (no external parser
dependency), not full grammars, since the goal is "give the reader a useful
breakdown," not a lint-grade parser.
"""

import ast
import re

_VOID_HTML_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}
_SECTION_HTML_TAGS = {
    "section", "div", "header", "footer", "nav", "main", "article",
    "aside", "form", "table", "ul", "ol", "script", "style",
    "button", "a", "select", "textarea",
}
_HTML_MAX_GROUP_DEPTH = 8

_JS_FUNCTION_RE = re.compile(r'^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s*\*?\s+([A-Za-z_$][\w$]*)\s*\(')
_JS_CLASS_RE = re.compile(r'^\s*(?:export\s+(?:default\s+)?)?class\s+([A-Za-z_$][\w$]*)')
_JS_ARROW_RE = re.compile(r'^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?\([^={]*\)\s*=>\s*\{')
_JS_FUNC_EXPR_RE = re.compile(r'^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?function\b')
_JS_CALL_RE = re.compile(r'\b([A-Za-z_$][\w$]*)\s*\(')
_JS_KEYWORDS = {
    "if", "for", "while", "switch", "catch", "function", "return", "typeof",
    "new", "in", "of", "instanceof", "else", "do", "yield", "await", "throw",
}

_CSS_RULE_RE = re.compile(r'^\s*([^{}\n]+?)\s*\{')

_PS_FUNCTION_RE = re.compile(r'^\s*function\s+([A-Za-z_][\w-]*)', re.IGNORECASE)
_PS_CALL_RE = re.compile(r'\b([A-Za-z]+-[A-Za-z][\w]*)\b')


def _match_brace_end(lines: list[str], start_line_idx: int) -> int:
    """Scan forward from start_line_idx tracking `{`/`}` depth (best-effort
    skipping of string/comment contents) and return the 1-based line number
    where the block that opens closes. Falls back to EOF if unbalanced."""
    depth = 0
    started = False
    in_str = None
    in_block_comment = False
    for i in range(start_line_idx, len(lines)):
        line = lines[i]
        j = 0
        while j < len(line):
            ch = line[j]
            nxt = line[j + 1] if j + 1 < len(line) else ""
            if in_block_comment:
                if ch == "*" and nxt == "/":
                    in_block_comment = False
                    j += 1
            elif in_str:
                if ch == "\\":
                    j += 1
                elif ch == in_str:
                    in_str = None
            else:
                if ch == "/" and nxt == "/":
                    break
                if ch == "/" and nxt == "*":
                    in_block_comment = True
                    j += 1
                elif ch in ("'", '"', "`"):
                    in_str = ch
                elif ch == "{":
                    depth += 1
                    started = True
                elif ch == "}":
                    depth -= 1
                    if started and depth <= 0:
                        return i + 1
            j += 1
    return len(lines)


def _call_name(node: ast.Call) -> str | None:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _py_decorator_text(node: ast.expr) -> str:
    try:
        return "@" + ast.unparse(node)
    except Exception:
        return "@…"


def _py_signature(node) -> str:
    if isinstance(node, ast.ClassDef):
        bases = ", ".join(ast.unparse(b) for b in node.bases) if node.bases else ""
        return f"class {node.name}({bases})" if bases else f"class {node.name}"
    try:
        args = ast.unparse(node.args)
    except Exception:
        args = "…"
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    return f"{prefix} {node.name}({args})"


def groups_from_python(content: str) -> list[dict]:
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return []

    groups = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        kind = "class" if isinstance(node, ast.ClassDef) else "function"
        calls = sorted({
            name
            for child in ast.walk(node)
            if isinstance(child, ast.Call) and (name := _call_name(child))
        })
        groups.append({
            "kind": kind,
            "name": node.name,
            "line": node.lineno,
            "end_line": getattr(node, "end_lineno", node.lineno),
            "signature": _py_signature(node),
            "calls": calls,
            "doc": ast.get_docstring(node) or "",
            "decorators": [_py_decorator_text(d) for d in getattr(node, "decorator_list", [])],
            "search_keys": [node.name],
        })
    groups.sort(key=lambda g: g["line"])
    return groups


def groups_from_js(content: str) -> list[dict]:
    lines = content.split("\n")
    groups = []
    claimed = set()
    for kind, pattern in (
        ("function", _JS_FUNCTION_RE),
        ("class", _JS_CLASS_RE),
        ("function", _JS_ARROW_RE),
        ("function", _JS_FUNC_EXPR_RE),
    ):
        for i, line in enumerate(lines):
            if i in claimed:
                continue
            m = pattern.match(line)
            if not m:
                continue
            name = m.group(1)
            end = _match_brace_end(lines, i)
            body = "\n".join(lines[i:end])
            calls = sorted({
                c for c in _JS_CALL_RE.findall(body)
                if c not in _JS_KEYWORDS and c != name
            })[:40]
            groups.append({
                "kind": kind,
                "name": name,
                "line": i + 1,
                "end_line": end,
                "signature": line.strip(),
                "calls": calls,
                "doc": "",
                "decorators": [],
                "search_keys": [name],
            })
            claimed.add(i)
    groups.sort(key=lambda g: g["line"])
    return groups


def groups_from_css(content: str) -> list[dict]:
    lines = content.split("\n")
    groups = []
    i = 0
    while i < len(lines):
        m = _CSS_RULE_RE.match(lines[i])
        if m:
            selector = m.group(1).strip()
            if selector and not selector.startswith("/*") and "}" not in selector:
                end = _match_brace_end(lines, i)
                bare = selector.lstrip(".#").split()[0].split(":")[0] if selector else selector
                groups.append({
                    "kind": "rule",
                    "name": selector,
                    "line": i + 1,
                    "end_line": end,
                    "signature": selector,
                    "calls": [],
                    "doc": "",
                    "decorators": [],
                    "search_keys": [bare] if bare else [],
                })
                i = max(end, i + 1)
                continue
        i += 1
    return groups


def groups_from_ps1(content: str) -> list[dict]:
    lines = content.split("\n")
    groups = []
    for i, line in enumerate(lines):
        m = _PS_FUNCTION_RE.match(line)
        if not m:
            continue
        name = m.group(1)
        end = _match_brace_end(lines, i)
        body = "\n".join(lines[i:end])
        calls = sorted(set(_PS_CALL_RE.findall(body)))[:40]
        groups.append({
            "kind": "function",
            "name": name,
            "line": i + 1,
            "end_line": end,
            "signature": line.strip(),
            "calls": calls,
            "doc": "",
            "decorators": [],
            "search_keys": [name],
        })
    return groups


_TAG_RE = re.compile(r'<(/?)([A-Za-z][A-Za-z0-9]*)\b([^>]*?)(/?)>')
_ID_ATTR_RE = re.compile(r'\bid=["\']([^"\']+)["\']')
_CLASS_ATTR_RE = re.compile(r'\bclass=["\']([^"\']+)["\']')
_DATA_ATTR_RE = re.compile(r'\bdata-[\w-]+=["\']([^"\']+)["\']')
_EVENT_ATTR_RE = re.compile(
    r'\bon(?:click|change|submit|keyup|keydown|input|mouseover|mouseenter)\s*=\s*["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_HANDLER_CALL_RE = re.compile(r'([A-Za-z_$][\w$]*)\s*\(')
MIN_HTML_SEARCH_KEY_LEN = 3

# Generic utility/modifier class names that show up on unrelated elements
# throughout a codebase (and, worse, as ordinary English words inside
# completely unrelated Python/JS — "accent" as a PowerPoint color, "active"
# as a boolean flag name, ...) — used as a search key alone they produce
# false-positive "linked code" with no real connection to this element. id
# and data-* values are exempt: those are specific identifiers even when
# short, not shared modifiers.
_GENERIC_CLASS_NAMES = {
    "accent", "active", "hidden", "disabled", "enabled", "primary", "secondary",
    "container", "wrapper", "content", "header", "footer", "title", "text",
    "label", "icon", "btn", "button", "small", "large", "left", "right", "top",
    "bottom", "center", "row", "col", "flex", "block", "inline", "visible",
    "selected", "checked", "open", "closed", "loading", "error", "success",
    "warning", "danger", "info", "dark", "light", "item", "list", "link",
}


def _html_search_keys(attrs_str: str) -> list[str]:
    """id + every non-generic class + every data-* value — a button's real
    CSS/JS wiring can be via a shared class, a unique id, or a delegated
    data-role="x"/data-action="x" listener, so any single one of these alone
    misses most of the real links."""
    keys = []
    id_m = _ID_ATTR_RE.search(attrs_str)
    if id_m:
        keys.append(id_m.group(1))
    class_m = _CLASS_ATTR_RE.search(attrs_str)
    if class_m:
        keys.extend(c for c in class_m.group(1).split() if c.lower() not in _GENERIC_CLASS_NAMES)
    keys.extend(_DATA_ATTR_RE.findall(attrs_str))
    seen = set()
    out = []
    for k in keys:
        if k and len(k) >= MIN_HTML_SEARCH_KEY_LEN and k not in seen:
            seen.add(k)
            out.append(k)
    return out


def _html_handler_calls(attrs_str: str) -> list[str]:
    """Function names called from inline event-handler attributes, e.g.
    onclick="generateWithRCA()" -> ["generateWithRCA"]. Fed into the same
    `calls` field code_groupers already uses for functions/classes, so
    explain.py's existing "resolve a call to its real definition" logic
    picks these up for free — a direct, high-precision link straight to the
    handler's actual JS source, no text-overlap guessing needed."""
    names = []
    for m in _EVENT_ATTR_RE.finditer(attrs_str):
        cm = _HANDLER_CALL_RE.search(m.group(1))
        if cm and cm.group(1) not in names:
            names.append(cm.group(1))
    return names


def _html_tag_label(tag: str, attrs_str: str) -> str:
    id_m = _ID_ATTR_RE.search(attrs_str)
    if id_m:
        return f'<{tag} id="{id_m.group(1)}">'
    class_m = _CLASS_ATTR_RE.search(attrs_str)
    if class_m:
        return f'<{tag} class="{class_m.group(1).split()[0]}">'
    return f"<{tag}>"


def groups_from_html(content: str) -> list[dict]:
    """Single-pass tag grouper using a general open-tag stack (every non-void
    tag is pushed/popped, not just tracked ones), so nesting depth is always
    derived from real stack state rather than hand-tracked counters — this
    naturally supports nested groups (e.g. a <section class="card"> inside a
    <main>) and stays correct even with same-named tags nested inside each
    other. Tolerant of mismatched/unclosed tags, common in hand-written or
    Jinja-templated HTML: an out-of-order close implicitly closes (and
    records) whatever it was nested inside, similar to how browsers recover."""
    lines = content.split("\n")
    groups = []
    stack: list[dict] = []  # [{"tag": str, "group": dict | None}]

    for lineno, line in enumerate(lines, start=1):
        for m in _TAG_RE.finditer(line):
            closing, tag, attrs_str, selfclose = m.groups()
            tag_l = tag.lower()
            is_void = tag_l in _VOID_HTML_TAGS or bool(selfclose)

            if closing:
                if not stack:
                    continue
                if stack[-1]["tag"] != tag_l:
                    if not any(f["tag"] == tag_l for f in stack):
                        continue  # unmatched closing tag; ignore
                    while stack and stack[-1]["tag"] != tag_l:
                        leftover = stack.pop()
                        if leftover["group"] is not None:
                            leftover["group"]["end_line"] = lineno
                            groups.append(leftover["group"])
                frame = stack.pop() if stack else None
                if frame and frame["group"] is not None:
                    frame["group"]["end_line"] = lineno
                    groups.append(frame["group"])
                continue

            if is_void:
                continue

            depth = len(stack) + 1
            group = None
            if tag_l in _SECTION_HTML_TAGS and depth <= _HTML_MAX_GROUP_DEPTH:
                label = _html_tag_label(tag_l, attrs_str)
                group = {
                    "kind": "element",
                    "name": label,
                    "line": lineno,
                    "end_line": lineno,
                    "signature": label,
                    "calls": _html_handler_calls(attrs_str),
                    "doc": "",
                    "decorators": [],
                    "search_keys": _html_search_keys(attrs_str),
                }
            stack.append({"tag": tag_l, "group": group})
    return groups


def groups_from_chunks(content: str, max_groups: int = 40) -> list[dict]:
    """Generic fallback for file types with no dedicated grouper: chunk on
    blank-line boundaries so every file type gets *some* breakdown."""
    lines = content.split("\n")
    groups = []
    i = 0
    n = len(lines)
    while i < n and len(groups) < max_groups:
        while i < n and not lines[i].strip():
            i += 1
        if i >= n:
            break
        start = i
        while i < n and lines[i].strip():
            i += 1
        first_line = lines[start].strip()
        name = (first_line[:60] + "…") if len(first_line) > 60 else first_line
        groups.append({
            "kind": "chunk",
            "name": name or f"block @ line {start + 1}",
            "line": start + 1,
            "end_line": i,
            "signature": first_line,
            "calls": [],
            "doc": "",
            "decorators": [],
            "search_keys": [],
        })
    return groups


GROUPERS_BY_EXT = {
    "py": groups_from_python,
    "js": groups_from_js,
    "jsx": groups_from_js,
    "ts": groups_from_js,
    "tsx": groups_from_js,
    "css": groups_from_css,
    "ps1": groups_from_ps1,
    "html": groups_from_html,
    "htm": groups_from_html,
}


def groups_for(ext: str, content: str) -> list[dict]:
    grouper = GROUPERS_BY_EXT.get(ext, groups_from_chunks)
    return grouper(content)
