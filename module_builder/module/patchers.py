"""
module_builder/module/patchers.py
===================================
Text-insertion patches for app.py and common/home_tiles.py, anchored on
those files' existing stable "# ── ... ──" section-comment markers and
bracket-matched insertion points — never a full rewrite, so everything
else in either file is left byte-for-byte untouched. Every patch function
returns (new_text, warnings) so a missing anchor degrades to a warning
instead of a crash; scaffold_writer surfaces those warnings to the wizard.
"""

from module_builder.module.icon_library import ICONS_BY_ID

_MODULE_IMPORT_END_MARKER = "# env_data_sync and release_manager are DEV-only orchestration tools"
_HELP_IMPORT_END_MARKER = "# ── App init "
_MODULE_REGISTER_END_MARKER = "# ── Register help blueprints "
_HELP_REGISTER_END_MARKER = "# ── Home page "


def _insert_before_line_containing(text, marker, new_line):
    idx = text.find(marker)
    if idx == -1:
        return text, False
    line_start = text.rfind("\n", 0, idx) + 1
    insertion = new_line if new_line.endswith("\n") else new_line + "\n"
    return text[:line_start] + insertion + text[line_start:], True


def _insert_before_matching_close(text, opening_snippet, open_char, close_char, new_entry_text):
    idx = text.find(opening_snippet)
    if idx == -1:
        return text, False
    brace_start = text.find(open_char, idx)
    if brace_start == -1:
        return text, False
    depth = 0
    close_idx = None
    for i in range(brace_start, len(text)):
        c = text[i]
        if c == open_char:
            depth += 1
        elif c == close_char:
            depth -= 1
            if depth == 0:
                close_idx = i
                break
    if close_idx is None:
        return text, False
    insertion = new_entry_text if new_entry_text.endswith("\n") else new_entry_text + "\n"
    return text[:close_idx] + insertion + text[close_idx:], True


def patch_app_py(text, spec):
    slug = spec["id"]
    warnings = []

    text, ok = _insert_before_line_containing(
        text, _MODULE_IMPORT_END_MARKER,
        f"from {slug}.{slug}_routes import {slug}_bp",
    )
    if not ok:
        warnings.append("Could not find the module-import anchor in app.py — blueprint import not added.")

    if spec["gen_help"]:
        text, ok = _insert_before_line_containing(
            text, _HELP_IMPORT_END_MARKER,
            f"from {slug}.help.{slug}_help import {slug}_help_bp",
        )
        if not ok:
            warnings.append("Could not find the help-import anchor in app.py — help blueprint import not added.")

    text, ok = _insert_before_line_containing(
        text, _MODULE_REGISTER_END_MARKER,
        f"app.register_blueprint({slug}_bp)",
    )
    if not ok:
        warnings.append("Could not find the register_blueprint anchor in app.py — blueprint not registered.")

    if spec["gen_help"]:
        text, ok = _insert_before_line_containing(
            text, _HELP_REGISTER_END_MARKER,
            f"app.register_blueprint({slug}_help_bp)",
        )
        if not ok:
            warnings.append("Could not find the help-register anchor in app.py — help blueprint not registered.")

    text, ok = _insert_before_matching_close(
        text, "_AVAILABLE_MODULE_IDS = {", "{", "}", f'    "{slug}",'
    )
    if not ok:
        warnings.append("Could not find _AVAILABLE_MODULE_IDS in app.py — the new module's home tile would stay hidden.")

    # Best-effort, non-critical: keep the "download module package" feature's
    # lookup tables in sync too, same append-only approach as every other module.
    text, ok = _insert_before_matching_close(
        text, "_VALID_MODULES = {", "{", "}", f"    '{slug}',"
    )
    if not ok:
        warnings.append("Could not update _VALID_MODULES in app.py (non-critical — module still works).")

    if spec["gen_help"]:
        text, ok = _insert_before_matching_close(
            text, "_MODULE_HELP = {", "{", "}",
            f"    '{slug}':               ('{slug}/help/{slug}_help.py',            '{slug}_help_bp'),",
        )
        if not ok:
            warnings.append("Could not update _MODULE_HELP in app.py (non-critical — module still works).")

    if spec["gen_standalone_app"] and spec["port"]:
        text, ok = _insert_before_matching_close(
            text, "port_map = {", "{", "}", f"        '{slug}': {spec['port']},"
        )
        if not ok:
            warnings.append("Could not update port_map in app.py (non-critical).")

        text, ok = _insert_before_matching_close(
            text, "bp_map = {", "{", "}",
            f"        '{slug}':                 ('{slug}.{slug}_routes',               '{slug}_bp'),",
        )
        if not ok:
            warnings.append("Could not update bp_map in app.py (non-critical).")

    return text, warnings


def build_home_tile_entry(spec):
    slug = spec["id"]
    icon_svg = ICONS_BY_ID.get(spec["icon_id"], ICONS_BY_ID["box"])["svg"]
    href = "/" + slug.replace("_", "-")
    return (
        "    {\n"
        f'        "id": "{slug}", "href": "{href}",\n'
        f'        "title": "{spec["title"]}",\n'
        f'        "desc": "{spec["description"]}",\n'
        f"        \"icon\": '{icon_svg}',\n"
        f'        "color": {{"bg": "{spec["color_bg"]}", "fg": "{spec["color_fg"]}"}}, '
        f'"category": "{spec["category"]}", '
        f'"quick_launch": {spec["quick_launch"]}, "featured": {spec["featured"]},\n'
        "    },\n"
    )


def patch_home_tiles_py(text, spec):
    entry = build_home_tile_entry(spec)
    new_text, ok = _insert_before_matching_close(text, "HOME_TILES = [", "[", "]", entry)
    warnings = [] if ok else ["Could not find HOME_TILES = [ ... ] in common/home_tiles.py — tile not added."]
    return new_text, warnings
