"""
common/common_blueprint.py
==========================
Provides the `common_bp` Flask Blueprint that serves shared static assets
(common.css, common.js, images/) and the shared layout template (main.html).

Register this blueprint ONCE in app.py before any module blueprint:

    from common.common_blueprint import common_bp
    app.register_blueprint(common_bp)

Flask automatically creates a static endpoint named:
    "<blueprint_name>.static"

So with blueprint name "common_static", the endpoint is "common_static.static".
Templates must reference assets with:

    {{ url_for('common_static.static', filename='css/common.css') }}
    {{ url_for('common_static.static', filename='js/common.js') }}
    {{ url_for('common_static.static', filename='images/filter.png') }}

DO NOT register this blueprint more than once — duplicate registration
causes the endpoint to be overwritten and url_for() will raise BuildError.
"""

import os
from datetime import datetime
from flask import Blueprint

from common.config import ENV
from common.utils.windchill_env import get_environments_for_frontend
from common.utils.version_manager import (
    get_current as get_current_version,
    parse_semver,
)
from common.utils.brand_settings import load_brand_settings, find_brand_asset

_HERE = os.path.dirname(os.path.abspath(__file__))
_MONTH_ABBREVIATIONS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)

common_bp = Blueprint(
    "common_static",                              # blueprint name
    __name__,
    template_folder=os.path.join(_HERE, "templates"),
    static_folder=os.path.join(_HERE, "static"),
    static_url_path="/common/static",
)


def _inject_wc_environments():
    """Makes wc_environments available to every template rendered by any
    app this blueprint is registered on (main.html injects it as
    window.WC_ENVIRONMENTS for common/static/js/badges.js)."""
    return {"wc_environments": get_environments_for_frontend()}


def _inject_platform_version():
    """Makes this box's own release version/notes available to every
    template (main.html's version badge) — reads release_manager's
    versions_<ENV>.json directly via common.utils.version_manager, so this
    works even when the release_manager blueprint itself isn't registered
    (e.g. a standalone single-module app.py)."""
    release = get_current_version(ENV)
    semver = parse_semver(release["platform_version"])
    if semver:
        release["core_version"] = ".".join(
            str(semver[key]) for key in ("major", "minor", "patch")
        )
        release["prerelease_label"] = (
            f'{semver["stage"]}.{semver["stage_number"]}'
            if semver["stage"] else None
        )
    else:
        # Preserve a useful display for an unexpected legacy manifest value.
        release["core_version"] = release["platform_version"]
        release["prerelease_label"] = None
    release["show_prerelease_badge"] = (
        ENV.upper() in {"TEST", "DEVA", "DEVB"}
        and release["prerelease_label"] is not None
    )
    release["release_date"] = None
    if release.get("released_at"):
        try:
            released_at = datetime.fromisoformat(
                str(release["released_at"]).replace("Z", "+00:00")
            )
            release["release_date"] = (
                f"{released_at.day:02d}-"
                f"{_MONTH_ABBREVIATIONS[released_at.month - 1]}-"
                f"{released_at.year:04d}"
            )
        except (TypeError, ValueError):
            pass
    return {"platform_env": ENV, "platform_release": release}


def _inject_brand_settings():
    return {
        "brand": load_brand_settings(),
        "brand_has_logo": bool(find_brand_asset("logo")),
        "brand_has_icon": bool(find_brand_asset("icon")),
    }


@common_bp.record_once
def _register_app_wide_context_processor(state):
    # A context_processor registered directly on a Blueprint only fires for
    # requests routed through that same blueprint (Flask scopes them to the
    # blueprint's own routes / nested blueprints) — main.html is rendered by
    # every OTHER module's blueprint (search_bp, report_bp, ...), so that
    # would leave wc_environments Undefined there. Registering on state.app
    # (the actual Flask app this blueprint is being attached to, via
    # record_once) makes it truly app-wide instead.
    state.app.context_processor(_inject_wc_environments)
    state.app.context_processor(_inject_platform_version)
    state.app.context_processor(_inject_brand_settings)
