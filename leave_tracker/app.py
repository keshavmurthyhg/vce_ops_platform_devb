"""
Leave Tracker — Standalone
Run: python app.py  →  http://localhost:6022
"""
import os
from flask import Flask
from common.common_blueprint import common_bp
from leave_tracker.leave_tracker_routes import leave_tracker_bp
from leave_tracker.help.leave_tracker_help import leave_tracker_help_bp

app = Flask(__name__)
app.secret_key = "ops_platform_secret"
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0

for f in ("uploads", "outputs"):
    os.makedirs(f, exist_ok=True)
app.config["UPLOAD_FOLDER"] = "uploads"
app.config["OUTPUT_FOLDER"] = "outputs"

app.register_blueprint(common_bp)
app.register_blueprint(leave_tracker_bp)
app.register_blueprint(leave_tracker_help_bp)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=6022, debug=True, use_reloader=False)
