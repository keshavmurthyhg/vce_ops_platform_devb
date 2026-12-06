"""
Windchill Debugger — Standalone App
=====================================
Run this file to launch ONLY the Windchill Debugger module.

    python windchill_debugger/app.py
"""

import os
import sys

# Allow absolute imports from project root when run as standalone
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask, redirect, url_for
from windchill_debugger.windchill_debugger_routes import windchill_debugger_bp
from windchill_debugger.help.windchill_debugger_help import windchill_debugger_help_bp
from common.common_blueprint import common_bp

_HERE = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__)
app.secret_key = "standalone_secret"

UPLOAD_FOLDER = os.path.join(_HERE, "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

app.register_blueprint(common_bp)
app.register_blueprint(windchill_debugger_bp, url_prefix="")
app.register_blueprint(windchill_debugger_help_bp)


@app.route("/")
def home_redirect():
    return redirect(url_for("windchill_debugger.index"))


if __name__ == "__main__":
    print("Running Windchill Debugger as a Standalone Web Application...")
    app.run(debug=True, port=6024)
