"""
Gantt Chart — Standalone
Run: python app.py  →  http://localhost:6016
"""
import os
from flask import Flask
from common.common_blueprint import common_bp
from gantt.gantt_routes import gantt_bp
from gantt.help.gantt_help import gantt_help_bp

app = Flask(__name__)
app.secret_key = "ops_platform_secret"
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0

for f in ("uploads", "outputs"):
    os.makedirs(f, exist_ok=True)
app.config["UPLOAD_FOLDER"] = "uploads"
app.config["OUTPUT_FOLDER"] = "outputs"

app.register_blueprint(common_bp)
app.register_blueprint(gantt_bp)
app.register_blueprint(gantt_help_bp)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=6016, debug=True, use_reloader=False)
