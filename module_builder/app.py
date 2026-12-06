"""
Module Builder — Standalone
Run: python app.py  ->  http://localhost:6025
"""
import os
from flask import Flask, redirect, url_for
from common.common_blueprint import common_bp
from module_builder.module_builder_routes import module_builder_bp
from module_builder.help.module_builder_help import module_builder_help_bp

app = Flask(__name__)
app.secret_key = "ops_platform_secret"
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
for f in ("uploads", "outputs"): os.makedirs(f, exist_ok=True)
app.config["UPLOAD_FOLDER"] = "uploads"
app.config["OUTPUT_FOLDER"] = "outputs"
app.register_blueprint(common_bp)
app.register_blueprint(module_builder_bp)
app.register_blueprint(module_builder_help_bp)


@app.route("/")
def home_redirect():
    return redirect(url_for("module_builder.module_builder_home"))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=6025, debug=True, use_reloader=False)
