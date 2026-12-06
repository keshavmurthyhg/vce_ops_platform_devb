"""
Debug Studio — Standalone App
================================
Run this file to launch ONLY the Debug Studio module.

    python debug_studio/app.py
"""

import os
import sys

# Allow absolute imports from project root when run as standalone
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask, redirect, url_for

from common.common_blueprint import common_bp
from debug_studio.debug_studio_routes import debug_studio_bp

app = Flask(__name__)
app.secret_key = "standalone_secret"

app.register_blueprint(common_bp)
app.register_blueprint(debug_studio_bp, url_prefix="")


@app.route("/")
def home_redirect():
    return redirect(url_for("debug_studio.index"))


if __name__ == "__main__":
    print("Running Debug Studio as a Standalone Web Application...")
    app.run(debug=True, use_reloader=False, port=6023)
