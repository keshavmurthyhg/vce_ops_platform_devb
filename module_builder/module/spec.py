"""
module_builder/module/spec.py
==============================
Validates + normalizes the wizard's JSON payload into a plain dict with
every key file_templates.py/patchers.py expect, and checks it doesn't
collide with anything already in the platform (folder name, HOME_TILES
id, blueprint name).
"""

import keyword
import os
import re

from common.home_tiles import HOME_TILES_BY_ID

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_SLUG_RE = re.compile(r"^[a-z][a-z0-9_]*$")


class SpecError(ValueError):
    """Raised for a validation failure — message is safe to show the user."""


def slugify(title):
    s = re.sub(r"[^a-zA-Z0-9]+", "_", title.strip()).strip("_").lower()
    s = re.sub(r"_+", "_", s)
    return s


def validate_slug(slug):
    if not slug or not _SLUG_RE.match(slug):
        raise SpecError(
            "Module id must start with a lowercase letter and contain only "
            "lowercase letters, digits and underscores."
        )
    if keyword.iskeyword(slug):
        raise SpecError(f"'{slug}' is a reserved Python keyword — pick a different id.")
    return slug


def check_collision(slug):
    """Returns a list of human-readable collision warnings (empty if clear)."""
    problems = []
    module_dir = os.path.join(PROJECT_ROOT, slug)
    if os.path.isdir(module_dir):
        problems.append(f"A folder named '{slug}/' already exists in the project root.")
    if slug in HOME_TILES_BY_ID:
        problems.append(f"'{slug}' is already registered as a module id in common/home_tiles.py.")
    return problems


def normalize(payload):
    """Validate + fill defaults. Raises SpecError on anything invalid.
    Returns a normalized dict ready for file_templates.py / patchers.py."""
    if not isinstance(payload, dict):
        raise SpecError("Invalid request body.")

    title = (payload.get("title") or "").strip()
    if not title:
        raise SpecError("Module title is required.")

    slug = (payload.get("id") or slugify(title)).strip().lower()
    validate_slug(slug)

    description = (payload.get("description") or "").strip()
    category = (payload.get("category") or "Operations").strip()
    icon_id = payload.get("icon_id") or "box"
    color_bg = (payload.get("color_bg") or "#eceff1").strip()
    color_fg = (payload.get("color_fg") or "#37474f").strip()

    try:
        port = int(payload.get("port") or 0)
    except (TypeError, ValueError):
        raise SpecError("Port must be a number.")
    if port and not (1024 <= port <= 65535):
        raise SpecError("Port must be between 1024 and 65535.")

    linked_modules = [m for m in (payload.get("linked_modules") or []) if m in HOME_TILES_BY_ID]

    page_spec = normalize_page_spec(payload.get("page_spec"))

    return {
        "title": title,
        "id": slug,
        "description": description or f"{title} module",
        "category": category,
        "icon_id": icon_id,
        "color_bg": color_bg,
        "color_fg": color_fg,
        "quick_launch": bool(payload.get("quick_launch")),
        "featured": bool(payload.get("featured")),
        "port": port,
        "gen_service": bool(payload.get("gen_service", True)),
        "gen_help": bool(payload.get("gen_help", True)),
        "gen_standalone_app": bool(payload.get("gen_standalone_app", True)),
        "linked_modules": linked_modules,
        "page_spec": page_spec,
    }


_VALID_BLOCK_TYPES = {"title", "table", "cards", "chips", "toolbar", "switches", "rail_panel"}


def normalize_page_spec(raw):
    """Light validation of the canvas's block list — each block just needs
    a recognized type and a config dict; per-field validation happens in
    file_templates.py at codegen time, where a missing/odd value degrades
    to a sensible default rather than rejecting the whole spec."""
    blocks_in = (raw or {}).get("blocks") or []
    blocks = []
    for b in blocks_in:
        btype = b.get("type")
        if btype not in _VALID_BLOCK_TYPES:
            continue
        blocks.append({
            "id": b.get("id") or slugify(btype) + "_" + str(len(blocks)),
            "type": btype,
            "x": b.get("x", 0), "y": b.get("y", 0),
            "w": b.get("w", 6), "h": b.get("h", 2),
            "config": b.get("config") or {},
        })
    return {"blocks": blocks}
