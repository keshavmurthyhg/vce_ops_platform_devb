"""
common/auth_routes.py
=======================
Login / logout / signup routes. Registered in app.py alongside the other
blueprints; common/access_control.py treats "auth.login", "auth.logout" and
"auth.signup" as the only endpoints reachable while logged out.
"""

import os

from flask import Blueprint, render_template, request, redirect, url_for, jsonify, send_file, abort

from common.utils.auth import (
    verify_credentials, login_user, logout_user, current_user,
    is_locked_out, record_failed_login, clear_lockout, log_login_attempt,
    create_user, verify_invite_code, is_signup_enabled, load_auth_settings,
    change_own_password,
)
from common.utils.role_defaults import get_role_default, seed_home_preferences_for_role
from common.utils.brand_settings import find_brand_asset

auth_bp = Blueprint("auth", __name__, template_folder=os.path.join(os.path.dirname(__file__), "templates"))


def _safe_next_url(value):
    """Keep post-login navigation on this application."""
    return value if value and value.startswith("/") and not value.startswith("//") else url_for("home")


def _notify_admin_of_signup(username, display_name):
    """Best-effort email to the configured admin notify address. Never
    raises — the admin console's user list (sorted newest-first) is the
    guaranteed notification path; email is a bonus if SMTP is configured."""
    notify_email = load_auth_settings().get("notify_email")
    if not notify_email:
        return
    try:
        from common.utils.email_notifier import send_alert_email
        send_alert_email(
            subject="Ops Platform — new account request",
            html=(f"<p><b>{display_name}</b> ({username}) just created a viewer account "
                  f"via self sign-up. They've been given the default viewer module access — "
                  f"review or adjust it in Admin &rarr; Manage Users.</p>"),
            to=[notify_email],
        )
    except Exception:
        pass


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user():
        return redirect(url_for("home"))

    error = None
    next_url = request.values.get("next") or url_for("home")

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        remember = request.form.get("remember") == "on"

        locked_until = is_locked_out(username)
        if locked_until:
            error = "This account is temporarily locked due to repeated failed sign-in attempts. Try again later."
            log_login_attempt(username, False, request.remote_addr, reason="locked_out")
        else:
            user = verify_credentials(username, password)
            if user:
                clear_lockout(username)
                log_login_attempt(username, True, request.remote_addr)
                login_user(user, remember=remember)
                return redirect(url_for("auth.welcome", next=_safe_next_url(next_url)))
            record_failed_login(username)
            log_login_attempt(username, False, request.remote_addr, reason="bad_credentials")
            error = "Incorrect username or password."

    return render_template("login.html", error=error, next=next_url, signup_enabled=is_signup_enabled())


@auth_bp.route("/welcome")
def welcome():
    user = current_user()
    if not user:
        return redirect(url_for("auth.login"))
    return render_template(
        "welcome.html",
        display_name=user.get("display_name") or user.get("username") or "there",
        next_url=_safe_next_url(request.args.get("next")),
    )


@auth_bp.route("/brand-assets/<kind>")
def brand_asset(kind):
    asset = find_brand_asset(kind)
    if not asset:
        abort(404)
    return send_file(asset, conditional=True, max_age=0)


@auth_bp.route("/forgot-password", methods=["POST"])
def forgot_password():
    """Self-service password change reachable from the login page itself
    (no session yet — the app has no SMTP-based reset-link flow, see
    common/utils/auth.py's module docstring, so "forgot password" here
    still means "prove you know the current one"). Shares the same
    lockout policy as /login so this can't be used to brute-force a
    password any more easily than the login form itself."""
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    current_password = data.get("current_password") or ""
    new_password = data.get("new_password") or ""
    confirm = data.get("confirm_password") or ""

    if not username or not current_password:
        return jsonify({"error": "Username and current password are required."}), 400
    if new_password != confirm:
        return jsonify({"error": "New passwords do not match."}), 400
    if len(new_password) < 4:
        return jsonify({"error": "New password must be at least 4 characters."}), 400

    locked_until = is_locked_out(username)
    if locked_until:
        log_login_attempt(username, False, request.remote_addr, reason="locked_out")
        return jsonify({"error": "This account is temporarily locked due to repeated failed attempts. Try again later."}), 403

    try:
        # new_password's length was already validated above, so any
        # ValueError here is "no such user" or "wrong password" — collapsed
        # to one generic message (matches /login's "Incorrect username or
        # password") so this endpoint can't be used to enumerate usernames.
        change_own_password(username, current_password, new_password)
    except ValueError:
        record_failed_login(username)
        log_login_attempt(username, False, request.remote_addr, reason="forgot_password_bad_credentials")
        return jsonify({"error": "Incorrect username or current password."}), 400

    clear_lockout(username)
    log_login_attempt(username, True, request.remote_addr, reason="password_self_reset")
    return jsonify({"success": True})


@auth_bp.route("/logout", methods=["GET", "POST"])
def logout():
    logout_user()
    return redirect(url_for("auth.login"))


@auth_bp.route("/signup", methods=["GET", "POST"])
def signup():
    if current_user():
        return redirect(url_for("home"))
    if not is_signup_enabled():
        return render_template("signup.html", error="Self sign-up is currently disabled. Ask your admin for an account.",
                                disabled=True)

    error = None
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        display_name = (request.form.get("display_name") or "").strip()
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm") or ""
        invite_code = request.form.get("invite_code") or ""

        if not verify_invite_code(invite_code):
            error = "Invalid invite code. Ask your admin for the current code."
        elif not username or not password:
            error = "Username and password are required."
        elif password != confirm:
            error = "Passwords do not match."
        else:
            try:
                role_default = get_role_default("viewer")
                create_user(username, password, role="viewer", display_name=display_name or username,
                            module_access=role_default["module_access"], created_by="self-signup")
                seed_home_preferences_for_role(username, "viewer")
                _notify_admin_of_signup(username, display_name or username)
                return render_template("signup.html", success=True)
            except ValueError as e:
                error = str(e)

    return render_template("signup.html", error=error, disabled=False)
