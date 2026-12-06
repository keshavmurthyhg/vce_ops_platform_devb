"""
common/account_routes.py
==========================
Self-service account management: change my own password, edit my own display
name, upload my own profile picture, and a heartbeat endpoint that stamps
last_active for the Manage Users online/away dot.

Every route here only ever reads/writes the CALLING user's own record
(current_user()) — never a username taken from the request — which is what
lets a read-only viewer account use these despite having no module_access
grants. See SELF_SCOPED_WRITE_ENDPOINTS in common/access_control.py, where
each POST endpoint below must be listed.
"""

import os

from flask import Blueprint, request, jsonify, send_from_directory
from werkzeug.utils import secure_filename
from PIL import Image, UnidentifiedImageError

from common.utils.auth import (
    current_user, change_own_password, update_display_name, set_avatar,
    remove_avatar, touch_last_active,
)
from notification_controls.settings import user_subscription, save_user_subscription

account_bp = Blueprint("account", __name__)

AVATAR_DIR = os.path.join("data", "avatars")
AVATAR_SIZE = 256
ALLOWED_AVATAR_EXTS = {"png", "jpg", "jpeg", "gif", "webp"}


@account_bp.route("/api/account/password", methods=["POST"])
def change_password():
    data = request.get_json(silent=True) or {}
    current_password = data.get("current_password") or ""
    new_password = data.get("new_password") or ""

    user = current_user()
    try:
        change_own_password(user["username"], current_password, new_password)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"success": True})


@account_bp.route("/api/account/profile", methods=["POST"])
def update_profile():
    data = request.get_json(silent=True) or {}
    user = current_user()
    try:
        display_name = update_display_name(user["username"], data.get("display_name"))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"success": True, "display_name": display_name})


@account_bp.route("/api/account/avatar", methods=["POST"])
def upload_avatar():
    file = request.files.get("avatar")
    if not file or not file.filename:
        return jsonify({"error": "No image selected."}), 400

    ext = secure_filename(file.filename).rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED_AVATAR_EXTS:
        return jsonify({"error": "Image must be one of: " + ", ".join(sorted(ALLOWED_AVATAR_EXTS))}), 400

    user = current_user()
    try:
        image = Image.open(file.stream)
        image = image.convert("RGB")
    except UnidentifiedImageError:
        return jsonify({"error": "That file isn't a valid image."}), 400

    # Center-crop to square, then resize down to a fixed avatar size.
    width, height = image.size
    side = min(width, height)
    left = (width - side) // 2
    top = (height - side) // 2
    image = image.crop((left, top, left + side, top + side))
    image = image.resize((AVATAR_SIZE, AVATAR_SIZE), Image.LANCZOS)

    os.makedirs(AVATAR_DIR, exist_ok=True)
    filename = f"{secure_filename(user['username'])}.png"
    image.save(os.path.join(AVATAR_DIR, filename), format="PNG")

    set_avatar(user["username"], filename)
    return jsonify({"success": True, "avatar": filename})


@account_bp.route("/api/account/avatar", methods=["DELETE"])
def delete_avatar():
    user = current_user()
    # Clear the record first — this is what the UI actually depends on.
    # Deleting the file itself is best-effort cleanup: on Windows a just-
    # finished GET of this same file can briefly hold its handle open, and
    # an orphaned file with no user record pointing at it is harmless.
    remove_avatar(user["username"])
    filename = f"{secure_filename(user['username'])}.png"
    path = os.path.join(AVATAR_DIR, filename)
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass
    return jsonify({"success": True})


@account_bp.route("/account/avatar/<username>")
def get_avatar(username):
    filename = f"{secure_filename(username)}.png"
    if not os.path.exists(os.path.join(AVATAR_DIR, filename)):
        return jsonify({"error": "No avatar."}), 404
    return send_from_directory(AVATAR_DIR, filename)


@account_bp.route("/api/account/heartbeat", methods=["POST"])
def heartbeat():
    user = current_user()
    touch_last_active(user["username"])
    return jsonify({"success": True})


@account_bp.route("/api/account/notification-subscription", methods=["GET", "POST"])
def notification_subscription():
    user = current_user()
    if request.method == "GET":
        return jsonify({"success": True, "preference": user_subscription(user["username"])})
    data = request.get_json(silent=True) or {}
    try:
        preference = save_user_subscription(
            user["username"], data.get("email"), data.get("notifications")
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"success": True, "preference": preference})
