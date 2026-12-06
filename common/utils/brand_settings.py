"""Persistent, admin-managed Ops Platform branding settings."""

from pathlib import Path

from common.utils.preferences import load_preferences, save_preferences

BRAND_DEFAULTS = {
    "product_name": "Ops Platform",
    "client_label": "VCE",
    "login_eyebrow": "Welcome to",
    "login_tagline": "Everything you need to keep operations moving.",
    "welcome_title": "Welcome to Ops Platform",
    "welcome_note": "Preparing your workspace and operational insights…",
    "slide_delay_ms": 3000,
    "slide_transition": "fade",
    "news_transition": "fade",
    "news_scroll_speed_ms": 45,
    "news_pause_ms": 1800,
    "slides": [
        {"title": "One operational workspace", "text": "Monitor incidents, support mail, system health, and active work from one place."},
        {"title": "Faster investigation", "text": "Move from alerts to diagnostics, logs, and related records without losing context."},
        {"title": "Built for continuous improvement", "text": "New modules and workflows become available through the same familiar platform."},
    ],
    "news": [
        {"title": "Welcome to the refreshed Ops Platform", "text": "A new sign-in and personalized welcome experience is now available."},
        {"title": "More improvements are coming", "text": "Watch this space for new modules, automation, and operational insights."},
    ],
    "section_styles": {
        "branding": {"background": "", "font_family": "Segoe UI", "font_color": "", "font_size": 17, "bold": False, "italic": False, "underline": False},
        "slides": {"background": "", "font_family": "Segoe UI", "font_color": "", "font_size": 13, "bold": False, "italic": False, "underline": False},
        "news": {"background": "", "font_family": "Segoe UI", "font_color": "", "font_size": 11, "bold": False, "italic": False, "underline": False},
    },
    "text_styles": {
        "login_eyebrow": {"font_family": "Segoe UI", "font_color": "#9dccf4", "font_size": 24, "bold": False, "italic": False, "underline": False},
        "product_name": {"font_family": "Segoe UI", "font_color": "#ffffff", "font_size": 48, "bold": True, "italic": False, "underline": False},
        "client_label": {"font_family": "Segoe UI", "font_color": "#9dc3e8", "font_size": 18, "bold": False, "italic": False, "underline": False},
        "login_tagline": {"font_family": "Segoe UI", "font_color": "#d3e4f5", "font_size": 17, "bold": False, "italic": False, "underline": False},
        "welcome_title": {"font_family": "Segoe UI", "font_color": "#12304a", "font_size": 24, "bold": False, "italic": False, "underline": False},
        "welcome_note": {"font_family": "Segoe UI", "font_color": "#667085", "font_size": 17, "bold": False, "italic": False, "underline": False},
        "slide_title": {"font_family": "Segoe UI", "font_color": "#ffffff", "font_size": 19, "bold": True, "italic": False, "underline": False},
        "slide_text": {"font_family": "Segoe UI", "font_color": "#c5d9ee", "font_size": 13, "bold": False, "italic": False, "underline": False},
        "news_heading": {"font_family": "Segoe UI", "font_color": "#242424", "font_size": 14, "bold": True, "italic": False, "underline": False},
        "news_label": {"font_family": "Segoe UI", "font_color": "#0f6cbd", "font_size": 10, "bold": True, "italic": False, "underline": False},
        "news_title": {"font_family": "Segoe UI", "font_color": "#242424", "font_size": 12, "bold": True, "italic": False, "underline": False},
        "news_text": {"font_family": "Segoe UI", "font_color": "#616161", "font_size": 11, "bold": False, "italic": False, "underline": False},
    },
}

BRAND_ASSET_DIR = Path("data") / "branding"
ALLOWED_ASSET_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".svg"}


def load_brand_settings():
    return load_preferences("brand_studio", BRAND_DEFAULTS)


def save_brand_settings(values):
    clean = {}
    for key, default in BRAND_DEFAULTS.items():
        if key in {"slides", "news"}:
            items = values.get(key, default)
            if not isinstance(items, list):
                items = default
            clean[key] = [
                {
                    "title": str(item.get("title", "")).strip()[:100],
                    "text": str(item.get("text", "")).strip()[:240],
                }
                for item in items[:8]
                if isinstance(item, dict) and (str(item.get("title", "")).strip() or str(item.get("text", "")).strip())
            ]
            continue
        if key in {"section_styles", "text_styles"}:
            submitted = values.get(key, {})
            clean[key] = {}
            allowed_fonts = {"Segoe UI", "Arial", "Calibri", "Georgia", "Verdana", "Consolas"}
            for section, defaults in default.items():
                source = submitted.get(section, {}) if isinstance(submitted, dict) else {}
                background = str(source.get("background", "")).strip()
                font_color = str(source.get("font_color", "")).strip()
                try:
                    font_size = int(source.get("font_size", defaults["font_size"]))
                except (TypeError, ValueError):
                    font_size = defaults["font_size"]
                clean[key][section] = {
                    "font_family": source.get("font_family") if source.get("font_family") in allowed_fonts else defaults["font_family"],
                    "font_color": font_color if font_color.startswith("#") and len(font_color) in {4, 7} else "",
                    "font_size": min(max(font_size, 10), 36),
                    "bold": bool(source.get("bold", False)),
                    "italic": bool(source.get("italic", False)),
                    "underline": bool(source.get("underline", False)),
                }
                if key == "section_styles":
                    clean[key][section]["background"] = background if background.startswith("#") and len(background) in {4, 7} else ""
            continue
        if key in {"slide_transition", "news_transition"}:
            allowed = {"default", "none", "fade", "flash", "zoom-in", "zoom-out", "up", "down", "left", "right", "diagonal-nw", "diagonal-ne", "diagonal-sw", "diagonal-se"}
            clean[key] = values.get(key) if values.get(key) in allowed else default
            continue
        if key in {"slide_delay_ms", "news_scroll_speed_ms", "news_pause_ms"}:
            try:
                number = int(values.get(key, default))
            except (TypeError, ValueError):
                number = default
            limits = {"slide_delay_ms": (1000, 15000), "news_scroll_speed_ms": (15, 250), "news_pause_ms": (500, 10000)}
            clean[key] = min(max(number, limits[key][0]), limits[key][1])
            continue
        value = str(values.get(key, default)).strip()
        clean[key] = value[:180] or default
    save_preferences("brand_studio", clean)
    return load_brand_settings()


def find_brand_asset(kind):
    if kind not in {"logo", "icon"}:
        return None
    for extension in ALLOWED_ASSET_EXTENSIONS:
        candidate = BRAND_ASSET_DIR / f"{kind}{extension}"
        if candidate.is_file():
            return candidate
    return None


def save_brand_asset(kind, upload):
    if kind not in {"logo", "icon"}:
        raise ValueError("Unknown brand asset type.")
    extension = Path(upload.filename or "").suffix.lower()
    if extension not in ALLOWED_ASSET_EXTENSIONS:
        raise ValueError("Use an SVG, PNG, JPG, or WebP image.")
    BRAND_ASSET_DIR.mkdir(parents=True, exist_ok=True)
    for candidate in BRAND_ASSET_DIR.glob(f"{kind}.*"):
        if candidate.is_file():
            candidate.unlink()
    destination = BRAND_ASSET_DIR / f"{kind}{extension}"
    upload.save(destination)
    return destination
