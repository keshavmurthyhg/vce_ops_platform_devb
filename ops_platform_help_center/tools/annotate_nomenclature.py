"""
ops_platform_help_center/tools/annotate_nomenclature.py
===========================================================
Draws labeled callout boxes over real screenshots to build a "UI
Nomenclature" reference (numbered region -> name), the same way the
reference PTC Windchill architecture diagram labels its own regions.

Region boundaries for the shell (top bar height, icon rail width, fly panel
width) are pixel-detected from the actual screenshot rather than
hand-guessed, so this stays correct if spacing ever changes — only the
*labels* are hand-authored. Run after capture_screenshots.py:

    python ops_platform_help_center/tools/annotate_nomenclature.py
"""

import os
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCREENSHOTS = os.path.join(ROOT, "assets", "screenshots")
OUT_DIR = os.path.join(ROOT, "assets", "diagrams")

ACCENT = (15, 108, 189)      # matches --accent in help-center.css
LABEL_BG = (31, 31, 31)
LABEL_FG = (255, 255, 255)

FLY_PANEL_WIDTH = 240  # main.html comment: "Fly Panel (240 px, slides in..."


def _font(size):
    for path in (
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
    ):
        if os.path.isfile(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _detect_top_bar_height(img, dark_threshold=60):
    """Scan column x=10 downward; the top bar is a solid near-black band."""
    w, h = img.size
    for y in range(h):
        r, g, b = img.getpixel((10, y))[:3]
        if (r + g + b) / 3 > dark_threshold:
            return y
    return 48


RAIL_WIDTH_CSS = 48  # common/static/css/common.css: .icon-rail { width: 48px }


def _detect_rail_width(img, top_bar_h, light_gray=(243, 242, 241), dark_gray=(30, 30, 30), tol=20):
    """Scan row just below the top bar rightward; the icon rail is a solid
    light-gray (or dark-theme near-black) band bordered by white/near-white
    main content."""
    w, h = img.size
    y = top_bar_h + 20
    base = img.getpixel((5, y))[:3]

    def close(c1, c2, tol=tol):
        return all(abs(a - b) <= tol for a, b in zip(c1, c2))

    detected = RAIL_WIDTH_CSS
    for x in range(5, min(200, w)):
        px = img.getpixel((x, y))[:3]
        if not close(px, base):
            detected = x
            break

    # Sanity-clamp against the known CSS value. The sample row can land on
    # a *highlighted/active* rail button's background (blue tint, or its
    # 3px left accent bar) instead of the rail's own plain gray — that
    # happened on the "Filters" screenshot specifically, since the Filters
    # rail button is active there, and it collapsed the detected width down
    # to a few pixels, which then threw off every badge whose x-position
    # was computed from rail_w.
    if not (36 <= detected <= 64):
        return RAIL_WIDTH_CSS
    return detected


def _badge(draw, canvas_w, canvas_h, bx, by, number, font):
    """Numbered circle at an explicit, hand-chosen (bx, by) center — not
    derived from a box's corner. Two boxes that share nearly the same
    top-left corner (e.g. Top Bar containing Waffle, both near (0,0)) would
    put their auto-derived badges on top of each other; picking each
    badge's position by hand per call site avoids that entirely, and still
    gets clamped so it never clips off a canvas edge."""
    tag_r = 13
    cx = min(max(bx, tag_r + 3), canvas_w - tag_r - 3)
    cy = min(max(by, tag_r + 3), canvas_h - tag_r - 3)
    draw.ellipse([cx - tag_r, cy - tag_r, cx + tag_r, cy + tag_r], fill=ACCENT, outline="white", width=2)
    draw.text((cx, cy), str(number), font=font, fill="white", anchor="mm")


def _legend(draw, x, y, entries, font_num, font_text, line_h=44):
    circle_d = 28
    for i, (num, name, desc) in enumerate(entries):
        ly = y + i * line_h
        cy = ly + circle_d // 2
        draw.ellipse([x, ly, x + circle_d, ly + circle_d], fill=ACCENT)
        draw.text((x + circle_d // 2, cy), str(num), font=font_num, fill="white", anchor="mm")
        draw.text((x + circle_d + 14, cy), f"{name} — {desc}", font=font_text, fill=(20, 20, 20), anchor="lm")


def build_shell_nomenclature(src_path, out_path, title, extra_top_bar_labels=None):
    img = Image.open(src_path).convert("RGB")
    w, h = img.size
    top_bar_h = _detect_top_bar_height(img)
    rail_w = _detect_rail_width(img, top_bar_h)

    legend_h = 300  # 4 entries at the new, larger line_h=44
    canvas = Image.new("RGB", (w, h + legend_h), "white")
    canvas.paste(img, (0, 0))
    draw = ImageDraw.Draw(canvas)

    font_title = _font(24)
    font_num = _font(14)          # small — must fit inside the 26px on-image pin
    font_legend_num = _font(17)   # bigger — the 28px legend circle has room to spare
    font_legend_text = _font(19)  # legend body text — this was the "too small to read" complaint

    entries = []
    n = 1

    # Numbered pins only — no boxes. An earlier version outlined every
    # region with a rectangle, but adjacent regions share edges, so their
    # outlines doubled up into a dense grid across the whole screenshot
    # (reported as making the image "completely distracting"). A small pin
    # + the legend below is the same style real product docs use (Apple/
    # Google annotated screenshots) and reads far more cleanly.
    _badge(draw, w, h, int(w * 0.30), top_bar_h // 2, n, font_num)
    entries.append((n, "Top Bar", "48px dark bar — waffle menu, brand/environment badge, global search, action icons, avatar"))
    n += 1

    _badge(draw, w, h, 24, top_bar_h // 2, n, font_num)
    entries.append((n, "Waffle Menu", "module switcher — Quick Launch + \"Explore all modules\""))
    n += 1

    right_w = 260
    _badge(draw, w, h, w - right_w + 20, top_bar_h // 2, n, font_num)
    entries.append((n, "Top-Right Action Icons", "Help (?), Settings (gear), Event Viewer, Download (admin), Avatar chip"))
    n += 1

    _badge(draw, w, h, 24, top_bar_h + 24, n, font_num)
    entries.append((n, "Icon Rail", "48px, always visible — one button per module panel + Help Center + Clear workspace"))
    n += 1

    if extra_top_bar_labels:
        for label_n, (name, desc) in extra_top_bar_labels.items():
            entries.append((label_n, name, desc))

    draw.text((16, h + 12), title, font=font_title, fill=(20, 20, 20))
    _legend(draw, 16, h + 52, entries, font_legend_num, font_legend_text)

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    canvas.save(out_path)
    print(f"saved {out_path}")


def build_module_page_nomenclature(src_path, out_path, title):
    img = Image.open(src_path).convert("RGB")
    w, h = img.size
    top_bar_h = _detect_top_bar_height(img)
    rail_w = _detect_rail_width(img, top_bar_h)

    # Fly panel open? detect by checking if a 240px-wide near-white band
    # follows the rail (vs. main content's sub-toolbar starting right after).
    fly_open = False
    try:
        sample = img.getpixel((rail_w + 10, top_bar_h + 200))[:3]
        if all(c > 235 for c in sample):
            fly_open = True
    except Exception:
        pass

    legend_h = 330  # up to 5 entries (fly_open adds one) at line_h=44
    canvas = Image.new("RGB", (w, h + legend_h), "white")
    canvas.paste(img, (0, 0))
    draw = ImageDraw.Draw(canvas)

    font_title = _font(24)
    font_num = _font(14)          # small — must fit inside the 26px on-image pin
    font_legend_num = _font(17)   # bigger — the 28px legend circle has room to spare
    font_legend_text = _font(19)  # legend body text — this was the "too small to read" complaint

    entries = []
    n = 1

    # Numbered pins only — see the comment in build_shell_nomenclature()
    # for why boxes were dropped.
    _badge(draw, w, h, 20, top_bar_h // 2, n, font_num)
    entries.append((n, "Top Bar", "waffle, module name, global search, action icons"))
    n += 1

    _badge(draw, w, h, 24, top_bar_h + 24, n, font_num)
    entries.append((n, "Icon Rail", "module-specific panel buttons + Help Center + Clear workspace"))
    n += 1

    content_x = rail_w
    if fly_open:
        _badge(draw, w, h, rail_w + 20, top_bar_h + 24, n, font_num)
        entries.append((n, "Fly Panel", "slides in from the rail — filters/settings/actions for the active rail button"))
        n += 1
        content_x = rail_w + FLY_PANEL_WIDTH

    sub_toolbar_h = 46
    _badge(draw, w, h, content_x + 20, top_bar_h + sub_toolbar_h // 2, n, font_num)
    entries.append((n, "Sub-Toolbar", "module-level actions — tabs, refresh, export buttons"))
    n += 1

    _badge(draw, w, h, content_x + 20, top_bar_h + sub_toolbar_h + 24, n, font_num)
    entries.append((n, "Main Content Area", "the module's own page content — scrolls independently"))
    n += 1

    draw.text((16, h + 12), title, font=font_title, fill=(20, 20, 20))
    _legend(draw, 16, h + 52, entries, font_legend_num, font_legend_text)

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    canvas.save(out_path)
    print(f"saved {out_path}")


if __name__ == "__main__":
    build_shell_nomenclature(
        os.path.join(SCREENSHOTS, "home", "home-quicklaunch.png"),
        os.path.join(OUT_DIR, "nomenclature-home.png"),
        "Home Page — UI Nomenclature",
    )
    build_module_page_nomenclature(
        os.path.join(SCREENSHOTS, "operations_center", "rail-filters.png"),
        os.path.join(OUT_DIR, "nomenclature-module-page.png"),
        "Module Page (with Fly Panel open) — UI Nomenclature",
    )
