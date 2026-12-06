"""
Release Manager — Standalone
Run: python app.py  →  http://localhost:6019
"""
import os
from flask import Flask
from common.common_blueprint import common_bp
from release_manager.release_manager_routes import release_manager_bp

app = Flask(__name__)
app.secret_key = "ops_platform_secret"
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0

for f in ("uploads", "outputs"):
    os.makedirs(f, exist_ok=True)
app.config["UPLOAD_FOLDER"] = "uploads"
app.config["OUTPUT_FOLDER"] = "outputs"

app.register_blueprint(common_bp)
app.register_blueprint(release_manager_bp)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=6019, debug=True, use_reloader=False)
