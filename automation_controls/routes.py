"""Compatibility route for the consolidated automation administration UI."""

from flask import Blueprint, redirect, url_for

automation_controls_bp = Blueprint(
    "automation_controls", __name__, template_folder="templates", static_folder="static",
    static_url_path="/automation-controls/static",
)


@automation_controls_bp.route("/automation-controls")
def page():
    # Automation controls used to have a separate, reduced view here.  Keep
    # bookmarked links working, but send every entry point to the canonical
    # Admin Preferences implementation so its fields and layout cannot drift.
    return redirect(url_for("admin.admin_automations_page"))
