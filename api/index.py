"""Vercel serverless entry point.

`vercel.json` rewrites every request to this WSGI callable, so the whole
Flask application (pages, static assets and JSON API) runs as one function.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402

app = create_app()
