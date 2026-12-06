"""
PPT Converter — Standalone App
================================
Run this file to launch ONLY the Converter module.

    python converter/app.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask, redirect, url_for
from converter.converter_routes import converter_bp
from converter.help.converter_help import converter_help_bp
from common.common_blueprint import common_bp

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_HERE)

app = Flask(__name__)
app.secret_key = "converter_app_secret"

UPLOAD_FOLDER = os.path.join(_HERE, "uploads")
OUTPUT_FOLDER = os.path.join(_PROJECT_ROOT, "outputs", "converter")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["OUTPUT_FOLDER"] = OUTPUT_FOLDER

app.register_blueprint(common_bp)
app.register_blueprint(converter_bp)
app.register_blueprint(converter_help_bp)


@app.route("/")
def home_redirect():
    return redirect(url_for("converter.converter_page"))


if __name__ == "__main__":
    print("Running PPT Converter as a Standalone Web Application...")
    app.run(debug=True, use_reloader=False, port=6004)
