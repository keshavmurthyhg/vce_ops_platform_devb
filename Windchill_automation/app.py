"""
Windchill Automation Test Automation — Standalone
Run: python app.py  →  http://localhost:6015
"""
import os
from flask import Flask
from common.common_blueprint import common_bp
from Windchill_automation.windchill_automation_routes import windchill_automation_bp
from Windchill_automation.help.windchill_automation_help import windchill_automation_help_bp

app = Flask(__name__)
app.secret_key = "ops_platform_secret"
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0

for folder in ("uploads", "outputs"):
    os.makedirs(folder, exist_ok=True)
app.config["UPLOAD_FOLDER"] = "uploads"
app.config["OUTPUT_FOLDER"] = "outputs"

app.register_blueprint(common_bp)
app.register_blueprint(windchill_automation_bp)
app.register_blueprint(windchill_automation_help_bp)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=6015, debug=True, use_reloader=False)
