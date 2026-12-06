"""
common/utils/env_ignore.py
=============================
Content that is EXPECTED to differ between DEV/TEST/PROD/DEVA and must never
be treated as a promotable change or clobbered by a promotion/rollback copy:
each environment's own port/host binding, its module-docstring header (name,
port list, hand-written description of that environment's role), and
common/config.py's own ENV flag (the literal value each deployment uses to
identify itself — see common/config.py:ENV, read by
common/common_blueprint.py's version-badge context processor and by
release_manager's version manifest lookup; if a promotion ever overwrote
this with the source environment's value, the target would start reporting
its own version history under the wrong environment name).

Guiding rule (per user direction, 2026-07-13): in app.py files, only actual
CODE differences are promotable — comments, the module docstring, and
per-environment operational tuning (the app.run() call, the standalone-
package port_map) are documentation/config ABOUT this specific environment
and are never diffed or copied, even when the file also has a real change.

Two kinds of rule, combined by ignorable_line_indices():
  - STATELESS (`LINE_RULES`): a (path_matcher, line_matcher) pair evaluated
    one line at a time — cheap, no need to see the rest of the file. Covers
    single-line patterns like "ENV = ..." or a bare "port=5000" constant.
  - STATEFUL (`SPAN_RULES`): a (path_matcher, span_finder) pair that parses
    the whole file with `ast` and returns line ranges — needed for anything
    that spans multiple lines (the module docstring, a multi-line
    app.run(...) call, a multi-line dict literal like port_map) where no
    single line in isolation reveals it's part of that construct.

Used by release_manager/module/scope.py (masks these lines out of the
sha256 used for diff status, so a file differing ONLY in ignored lines never
shows as "modified"), release_manager/module/service.py (recolors the same
lines in the file-content-diff preview, and preserves the target's own
value for them when a file DOES have a real change elsewhere and gets
copied) and backup_manager.py (same preservation on rollback).

To ignore another environment-specific value in the future, add an entry to
LINE_RULES (single line) or SPAN_RULES (multi-line construct) below — or, for
a one-off value in a file that doesn't warrant a hardcoded rule (a per-module
debug port, an environment-specific banner comment, ...), use the
user-defined custom rules at the bottom of this file: an admin checks the
line in Release Manager's compare popup and it's stored in
data/preferences/release_manager_ignore_patterns.json, scoped to that exact
file path, with any digit run generalized to \\d+ so one click covers every
environment's numeric variant of that same line.
"""

import ast
import difflib
import hashlib
import re
import uuid
from datetime import datetime

from common.utils.preferences import load_preferences, save_preferences

_IGNORE_PREFS_KEY = "release_manager_ignore_patterns"


def _is_any_app_py(rel_path):
    return rel_path.rsplit("/", 1)[-1] == "app.py"


def _is_root_app_py(rel_path):
    return rel_path == "app.py"


def _is_root_config(rel_path):
    return rel_path == "common/config.py"


def _is_edge_manager(rel_path):
    return rel_path.replace("\\", "/") == "windchill_monitoring/module/edge_manager.py"


# ── Stateless, single-line rules ────────────────────────────────────────

def _is_comment_line(line):
    return line.strip().startswith("#")


# Belt-and-suspenders for a bare port/host constant that ISN'T inside an
# app.run(...) call or a comment (those are already covered by the span/
# comment rules below) — e.g. a bare `PORT = 5017` module-level constant.
_PORT_HOST_RE = re.compile(
    r"(?<![A-Za-z_])(port|host)\s*[:=]"  # port=5000, host="0.0.0.0"
    r"|localhost:\d+"                     # http://localhost:5000
    r"|:\d{2,5}(?!\d)"                     # "<this-pc-ip>:7020" style host:port
    r"|\bport\s+\d+",                     # "→ port 5005" (docstring/comment style)
    re.IGNORECASE,
)
_ENV_ASSIGN_RE = re.compile(r"^\s*ENV\s*=")
_EDGE_DEBUG_PORT_ASSIGN_RE = re.compile(r"^\s*DEBUG_PORT\s*=")

LINE_RULES = [
    (_is_any_app_py, _is_comment_line, "any # comment in app.py"),
    (_is_any_app_py, _PORT_HOST_RE.search, "bare port/host value in app.py"),
    (_is_root_config, _ENV_ASSIGN_RE.match, "common/config.py ENV flag"),
    (_is_edge_manager, _EDGE_DEBUG_PORT_ASSIGN_RE.match, "environment Edge debug port"),
]


# ── Stateful, multi-line (AST-based) rules ──────────────────────────────

def _parse(lines):
    try:
        return ast.parse("\n".join(lines))
    except SyntaxError:
        return None


def _leading_docstring_span(lines):
    """Line span (0-based, inclusive) of the file's module-level docstring
    — each environment's app.py hand-describes itself here (name, port
    list, role), so none of it is ever a promotable code change."""
    tree = _parse(lines)
    if not tree or not tree.body:
        return []
    first = tree.body[0]
    if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)):
        return [(first.lineno - 1, first.end_lineno - 1)]
    return []


def _dot_run_call_spans(lines):
    """Line spans of every `<anything>.run(...)` call (matches app.run(...)
    regardless of formatting/argument set) — the whole call is this
    process's own server-binding/runtime tuning (host, port, debug,
    threaded, use_reloader, ...), not portable application behavior."""
    tree = _parse(lines)
    if not tree:
        return []
    return [
        (node.lineno - 1, node.end_lineno - 1)
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "run"
    ]


# Top-level variable names whose ENTIRE assigned value is per-environment
# configuration, not application code — e.g. root app.py's `port_map` in
# _make_standalone_app(), which lists a different port per module for EVERY
# environment. Add more names here as they come up.
# Keep the complete environment-to-port mapping with the target as well as
# the app.run(...) call that consumes it. Preserving only the run call can
# leave an expression such as environment_ports.get(...) behind after the
# source release removes the mapping, which makes the promoted app fail at
# startup with NameError.
_ENV_SPECIFIC_ASSIGNMENT_NAMES = {"port_map", "environment_ports"}


def _named_assignment_spans(lines, names):
    tree = _parse(lines)
    if not tree:
        return []
    spans = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in names:
                    spans.append((node.lineno - 1, node.end_lineno - 1))
    return spans


SPAN_RULES = [
    (_is_any_app_py, _leading_docstring_span),
    (_is_any_app_py, _dot_run_call_spans),
    (_is_root_app_py, lambda lines: _named_assignment_spans(lines, _ENV_SPECIFIC_ASSIGNMENT_NAMES)),
]


# ── User-defined custom rules ────────────────────────────────────────────
# Unlike LINE_RULES/SPAN_RULES above (hardcoded, apply platform-wide), these
# are admin-created at runtime from Release Manager's compare popup or
# Settings tab, scoped to one exact file path each, and persisted via
# common/utils/preferences.py so they survive restarts. See
# release_manager/module/ignore_rules.py for the CRUD wrappers around
# load/save below.

_DIGIT_RUN_RE = re.compile(r"\d+")


def build_ignore_pattern(line_text):
    """Turns a literal line of text into a regex that still matches it after
    any run of digits is swapped for a different number — e.g.
    "DEBUG_PORT = 9223" -> "DEBUG_PORT\\ =\\ \\d+", which also matches
    "DEBUG_PORT = 9222" and "DEBUG_PORT = 9224". This is what lets marking
    one environment's copy of a line as ignorable also cover every other
    environment's numeric variant of that same line, without the admin
    having to click through each environment separately."""
    parts = _DIGIT_RUN_RE.split(line_text.strip())
    return r"\d+".join(re.escape(p) for p in parts)


def load_custom_rules():
    """Returns the list of {"id", "path", "pattern", "label", "created_by",
    "created_at"} custom rules, newest last."""
    return load_preferences(_IGNORE_PREFS_KEY, {"rules": []})["rules"]


def save_custom_rules(rules):
    save_preferences(_IGNORE_PREFS_KEY, {"rules": rules})
    return rules


def add_custom_rule(rel_path, line_text, actor):
    """Adds and persists a new custom rule for `rel_path` derived from
    `line_text`, returning the full updated rule list. A no-op (returns the
    list unchanged) if an identical (path, pattern) rule already exists —
    the diff popup lets an admin check a "modified" line's ignore box on
    EITHER side of the compare (or bulk-select a whole added/modified
    category), both of which routinely resubmit the same generalized
    pattern more than once."""
    rules = load_custom_rules()
    pattern = build_ignore_pattern(line_text)
    if any(r["path"] == rel_path and r["pattern"] == pattern for r in rules):
        return rules
    rules.append({
        "id": uuid.uuid4().hex,
        "path": rel_path,
        "pattern": pattern,
        "label": line_text.strip(),
        "created_by": actor,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    })
    return save_custom_rules(rules)


def delete_custom_rule(rule_id):
    """Removes the rule with this id, if present, returning the updated
    list."""
    rules = [r for r in load_custom_rules() if r["id"] != rule_id]
    return save_custom_rules(rules)


def _compiled_custom_rules_for_path(rel_path):
    return [re.compile(r["pattern"]) for r in load_custom_rules() if r["path"] == rel_path]


# ── Public API ───────────────────────────────────────────────────────────

def is_env_specific_line(rel_path, line):
    """Stateless single-line check — use ignorable_line_indices() instead
    whenever the whole file's lines are available, since it also covers the
    multi-line SPAN_RULES this function can't see (a line like
    'debug=True,' only looks environment-specific in the context of being
    inside an app.run(...) call), as well as custom per-path rules."""
    if any(path_ok(rel_path) and line_ok(line) for path_ok, line_ok, _label in LINE_RULES):
        return True
    return any(p.search(line) for p in _compiled_custom_rules_for_path(rel_path))


def has_env_specific_rule(rel_path):
    """Cheap pre-check so callers can skip the masking/merge machinery
    entirely for the (vast majority of) files no rule applies to."""
    return (any(path_ok(rel_path) for path_ok, _line_ok, _label in LINE_RULES)
            or any(path_ok(rel_path) for path_ok, _span_finder in SPAN_RULES)
            or bool(_compiled_custom_rules_for_path(rel_path)))


def ignorable_line_indices(rel_path, lines):
    """Returns the set of 0-based line indices in `lines` that are
    environment-specific — the union of every LINE_RULES match, every
    SPAN_RULES span, and every custom rule scoped to this path (both folded
    in via is_env_specific_line's per-line check)."""
    indices = {i for i, line in enumerate(lines) if is_env_specific_line(rel_path, line)}
    for path_ok, span_finder in SPAN_RULES:
        if not path_ok(rel_path):
            continue
        for start, end in span_finder(lines):
            indices.update(range(start, end + 1))
    return indices


def masked_sha256(rel_path, lines):
    """sha256 of `lines` with every environment-specific line replaced by a
    fixed placeholder — two files identical except for those lines hash the
    same, so a diff built from this hash treats them as unchanged.

    Consecutive placeholder lines are collapsed into a single one before
    hashing: two environments' own copies of the "same" ignorable block
    (a hand-written banner comment, a docstring) routinely span a different
    NUMBER of physical lines even when every one of those lines is
    individually flagged ignorable — without collapsing, that line-count
    difference alone would keep the file count differing and the file would
    still hash as "modified" even though nothing but ignorable content
    differs."""
    ignorable = ignorable_line_indices(rel_path, lines)
    masked = ["<<ENV-SPECIFIC-LINE>>" if i in ignorable else line for i, line in enumerate(lines)]
    collapsed = []
    for line in masked:
        if line == "<<ENV-SPECIFIC-LINE>>" and collapsed and collapsed[-1] == "<<ENV-SPECIFIC-LINE>>":
            continue
        collapsed.append(line)
    h = hashlib.sha256()
    h.update("\n".join(collapsed).encode("utf-8", errors="replace"))
    return h.hexdigest()


def merge_preserving_env_lines(rel_path, source_lines, target_lines):
    """Returns the content to actually WRITE to the target when copying/
    restoring a file that has real changes: source's content everywhere,
    except any environment-specific line keeps the target's own value.
    Uses difflib's alignment (same technique as common/utils/text_diff) so
    this still works correctly around insertions/deletions elsewhere in the
    file, not just same-length edits.

    Substitution happens line-by-line WITHIN a changed block, not block-by-
    block — a "replace" opcode can bundle an unrelated new line (e.g. a
    line added right next to the port binding) together with an
    environment-specific line into one block. Only swapping out flagged
    lines and leaving the rest of the block as source wrote it avoids
    silently dropping that unrelated new line."""
    source_ignorable = ignorable_line_indices(rel_path, source_lines)
    target_ignorable = ignorable_line_indices(rel_path, target_lines)

    matcher = difflib.SequenceMatcher(None, target_lines, source_lines, autojunk=False)
    merged = []
    for opcode, i1, i2, j1, j2 in matcher.get_opcodes():
        if opcode == "equal":
            merged.extend(source_lines[j1:j2])
        elif opcode == "insert":
            merged.extend(source_lines[j1:j2])
        elif opcode == "delete":
            merged.extend(target_lines[i] for i in range(i1, i2) if i in target_ignorable)
        elif opcode == "replace":
            t_env_values = iter(target_lines[i] for i in range(i1, i2) if i in target_ignorable)
            for j in range(j1, j2):
                if j in source_ignorable:
                    # Prefer the target's own value for this line; if the
                    # target didn't have a corresponding env-specific line
                    # in this block, fall back to source's (nothing to
                    # preserve).
                    merged.append(next(t_env_values, source_lines[j]))
                else:
                    merged.append(source_lines[j])
    return merged
