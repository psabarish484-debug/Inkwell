"""NEXLOG application factory."""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

import click
from dotenv import load_dotenv
from flask import Flask, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user
from flask_wtf.csrf import CSRFError
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import HTTPException

load_dotenv()

from .extensions import csrf, db, login_manager  # noqa: E402
from .models import User, iso_utc, utcnow  # noqa: E402
from .utils import get_public_stats  # noqa: E402

__all__ = ["create_app", "db"]


def _database_uri(app: Flask) -> str:
    """Pick the database: DATABASE_URL, Vercel /tmp fallback, or local SQLite."""

    env_url = (os.getenv("DATABASE_URL") or "").strip()
    if env_url:
        if env_url.startswith("postgres://"):
            env_url = "postgresql+psycopg://" + env_url[len("postgres://") :]
        elif env_url.startswith("postgresql://"):
            env_url = "postgresql+psycopg://" + env_url[len("postgresql://") :]
        return env_url

    # Vercel's filesystem is read-only except /tmp. This SQLite copy gives a
    # fully working demo, but writes persist only for the life of the instance.
    if os.getenv("VERCEL"):
        return "sqlite:///" + Path("/tmp/nexlog.db").as_posix()

    return "sqlite:///" + (Path(app.instance_path) / "nexlog.db").as_posix()


def _initialize_database(app: Flask) -> None:
    with app.app_context():
        try:
            db.create_all()
            from .seed import seed_if_empty

            if seed_if_empty():
                app.logger.info("NEXLOG demo content seeded.")
        except Exception:
            db.session.rollback()
            app.logger.exception("Database initialization failed.")
            if not os.getenv("VERCEL"):
                raise


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)

    secure_cookies = bool(os.getenv("VERCEL")) or os.getenv("FLASK_ENV") == "production"
    app.config.from_mapping(
        SECRET_KEY=os.getenv("SECRET_KEY", "dev-nexlog-secret-change-me"),
        SQLALCHEMY_DATABASE_URI=_database_uri(app),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SESSION_COOKIE_NAME="nexlog_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=secure_cookies,
        REMEMBER_COOKIE_NAME="nexlog_remember",
        REMEMBER_COOKIE_HTTPONLY=True,
        REMEMBER_COOKIE_SAMESITE="Lax",
        REMEMBER_COOKIE_SECURE=secure_cookies,
        REMEMBER_COOKIE_DURATION=timedelta(days=30),
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        WTF_CSRF_TIME_LIMIT=28800,
        MAX_CONTENT_LENGTH=1_000_000,
        AUTO_INIT=True,
        SEND_FILE_MAX_AGE_DEFAULT=0 if os.getenv("FLASK_DEBUG") == "1" else 3600,
    )
    if test_config:
        app.config.update(test_config)

    if app.config["SQLALCHEMY_DATABASE_URI"].startswith("postgresql"):
        # Hosted Postgres (Neon) over the network: keep the per-instance pool
        # small for serverless concurrency and survive dropped connections.
        app.config.setdefault(
            "SQLALCHEMY_ENGINE_OPTIONS",
            {
                "pool_pre_ping": True,
                "pool_recycle": 300,
                "pool_size": 2,
                "max_overflow": 3,
            },
        )

    app.json.sort_keys = False
    app.json.ensure_ascii = False

    try:
        os.makedirs(app.instance_path, exist_ok=True)
    except OSError:
        # Serverless filesystems can be read-only; SQLite there lives in /tmp.
        pass

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    login_manager.login_view = "auth.login_page"
    login_manager.login_message = None
    login_manager.session_protection = "basic"

    @login_manager.user_loader
    def load_user(user_id: str):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    from .admin import admin_bp
    from .api import api_bp
    from .auth import auth_bp
    from .pages import pages_bp

    app.register_blueprint(pages_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(admin_bp)
    app.jinja_env.filters["iso_utc"] = iso_utc

    @app.context_processor
    def inject_globals():
        try:
            stats = get_public_stats()
        except SQLAlchemyError:
            db.session.rollback()
            stats = {"posts": 0, "comments": 0, "writers": 0, "views": 0, "tags": 0}
        return {
            "current_year": utcnow().year,
            "site_stats": stats,
        }

    # ------------------------------------------------------------------
    # Error handling
    # ------------------------------------------------------------------
    _http_errors = {
        400: ("Bad request", "The request could not be understood. Please check it and try again."),
        403: ("Access denied", "You don't have permission to do that."),
        404: ("Lost in the network", "That page doesn't exist, was moved, or is still a private draft."),
        405: ("Method not allowed", "That action isn't supported on this endpoint."),
        413: ("Payload too large", "That request is too large. Keep posts under 30,000 characters."),
    }

    @app.errorhandler(CSRFError)
    def handle_csrf_error(error):
        if request.path.startswith("/api/"):
            return (
                jsonify(
                    error="Your security token is missing or expired. Refresh the page and try again.",
                    code=400,
                ),
                400,
            )
        if request.path.startswith("/ops-23"):
            flash("Your admin security token expired. Please sign in again.", "error")
            return redirect(url_for("admin.login"))
        flash("Your session expired. Please try again.", "error")
        return redirect(url_for("pages.home"))

    @app.errorhandler(HTTPException)
    def handle_http_exception(error):
        code = error.code or 500
        title, message = _http_errors.get(
            code, (error.name or "Request failed", error.description or "Something went wrong.")
        )
        if request.path.startswith("/api/"):
            return jsonify(error=message, code=code), code
        return render_template("error.html", code=code, title=title, message=message), code

    @app.errorhandler(500)
    def handle_server_error(error):
        db.session.rollback()
        if request.path.startswith("/api/"):
            return (
                jsonify(
                    error="Something went wrong on our side. Please try again in a moment.",
                    code=500,
                ),
                500,
            )
        return (
            render_template(
                "error.html",
                code=500,
                title="Internal error",
                message="We hit an unexpected snag while processing that. Please try again.",
            ),
            500,
        )

    # ------------------------------------------------------------------
    # Security headers
    # ------------------------------------------------------------------
    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "img-src 'self' data: https:; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "script-src 'self'; "
            "connect-src 'self'; "
            "base-uri 'self'; form-action 'self'; frame-ancestors 'none'",
        )
        if request.path.startswith("/api/") or request.path == "/healthz":
            response.headers.setdefault("Cache-Control", "no-store")
        if request.path.startswith("/ops-23"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Pragma"] = "no-cache"
            response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        return response

    # ------------------------------------------------------------------
    # CLI helpers
    # ------------------------------------------------------------------
    @app.cli.command("seed-demo")
    @click.option("--reset", is_flag=True, help="Drop all tables first, then reseed.")
    def seed_demo_command(reset: bool) -> None:
        """Seed the demo writers, posts and comments."""

        from .seed import seed_if_empty

        if reset:
            db.drop_all()
            db.create_all()
        if seed_if_empty():
            click.echo("Demo data seeded. Demo login: demo / demo1234")
        else:
            click.echo("Database already has users. Use --reset to wipe and reseed.")

    if app.config.get("AUTO_INIT", True):
        _initialize_database(app)

    return app
