"""Local development entry point.

Usage:
    python run.py
    flask --app run.py run --debug
    flask --app run.py seed-demo --reset
"""

from __future__ import annotations

import os

from app import create_app

app = create_app()


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG") == "1"
    app.run(host="127.0.0.1", port=port, debug=debug)
