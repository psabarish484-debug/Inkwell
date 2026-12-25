"""WSGI entry point detected by Vercel's Flask runtime.

`wsgi.py` is one of the root-level names Vercel checks for a Flask `app`
instance. Locally, `run.py` remains the development entry point.
"""

from __future__ import annotations

from app import create_app

app = create_app()
