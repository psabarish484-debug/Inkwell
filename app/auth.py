"""Authentication pages and JSON endpoints."""

from __future__ import annotations

import re

from email_validator import EmailNotValidError, validate_email
from flask import Blueprint, flash, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError

from .extensions import db
from .models import User
from .utils import safe_next_url

auth_bp = Blueprint("auth", __name__)

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,24}$")
DEFAULT_BIO = "Curious builder writing about code, systems and the web."


# ---------------------------------------------------------------------------
# Shared validation / auth helpers
# ---------------------------------------------------------------------------


def _register_user(data) -> tuple[User | None, dict]:
    errors: dict[str, str] = {}

    def text(key: str) -> str:
        value = data.get(key, "")
        return value.strip() if isinstance(value, str) else ""

    username = text("username")
    display_name = " ".join(text("display_name").split())
    email_input = text("email").lower()
    password = data.get("password") if isinstance(data.get("password"), str) else ""
    confirm = data.get("confirm_password")

    if not username:
        errors["username"] = "Choose a username."
    elif not USERNAME_RE.fullmatch(username):
        errors["username"] = "Use 3–24 letters, numbers or underscores."

    if not display_name:
        display_name = username
    elif len(display_name) > 60:
        errors["display_name"] = "Display name must be 60 characters or fewer."

    email = ""
    if not email_input:
        errors["email"] = "Enter your email address."
    else:
        try:
            email = validate_email(email_input, check_deliverability=False).normalized.lower()
        except EmailNotValidError:
            errors["email"] = "Enter a valid email address."

    if not password:
        errors["password"] = "Choose a password."
    elif len(password) < 8:
        errors["password"] = "Password must be at least 8 characters."
    elif len(password) > 128:
        errors["password"] = "Password must be 128 characters or fewer."

    if confirm is not None:
        if not isinstance(confirm, str) or confirm != password:
            errors["confirm_password"] = "Passwords don't match."

    if "username" not in errors:
        existing = User.query.filter(func.lower(User.username) == username.lower()).first()
        if existing:
            errors["username"] = "That username is already taken."

    if "email" not in errors and email:
        existing = User.query.filter(func.lower(User.email) == email.lower()).first()
        if existing:
            errors["email"] = "An account with that email already exists."

    if errors:
        return None, errors

    user = User(
        username=username,
        display_name=display_name,
        email=email,
        bio=DEFAULT_BIO,
    )
    user.set_password(password)
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return None, {"form": "That username or email was just taken. Please try another."}

    return user, {}


def _authenticate(data) -> tuple[User | None, dict]:
    identifier = data.get("identifier")
    if not isinstance(identifier, str) or not identifier.strip():
        identifier = data.get("username") or data.get("email") or ""
    password = data.get("password") if isinstance(data.get("password"), str) else ""

    identifier = identifier.strip().lower() if isinstance(identifier, str) else ""
    if not identifier or not password:
        return None, {"form": "Enter your username or email and your password."}

    user = User.query.filter(
        or_(func.lower(User.username) == identifier, func.lower(User.email) == identifier)
    ).first()

    if user is None or not user.check_password(password):
        return None, {"form": "Invalid username/email or password."}

    return user, {}


def _request_data() -> tuple[dict | None, tuple | None]:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None, (jsonify(error="Send a valid JSON object in the request body."), 400)
    return data, None


# ---------------------------------------------------------------------------
# HTML auth pages (standard form POST + redirect)
# ---------------------------------------------------------------------------


@auth_bp.route("/register", methods=["GET", "POST"])
def register_page():
    next_url = request.values.get("next", "")

    if current_user.is_authenticated:
        return redirect(safe_next_url(next_url, url_for("pages.dashboard")))

    errors: dict[str, str] = {}
    if request.method == "POST":
        user, errors = _register_user(request.form)
        if user is not None:
            login_user(user)
            flash(f"Welcome to NEXLOG, {user.display_name}. Your account is live.", "success")
            return redirect(safe_next_url(next_url, url_for("pages.dashboard")))

    return render_template(
        "register.html",
        errors=errors,
        form=request.form if request.method == "POST" else {},
        next_url=next_url,
    )


@auth_bp.route("/login", methods=["GET", "POST"])
def login_page():
    next_url = request.values.get("next", "")

    if current_user.is_authenticated:
        return redirect(safe_next_url(next_url, url_for("pages.dashboard")))

    errors: dict[str, str] = {}
    if request.method == "POST":
        user, errors = _authenticate(request.form)
        if user is not None:
            remember = request.form.get("remember") in {"on", "true", "1", "yes"}
            login_user(user, remember=remember)
            flash(f"Welcome back, {user.display_name}.", "success")
            return redirect(safe_next_url(next_url, url_for("pages.dashboard")))

    return render_template(
        "login.html",
        errors=errors,
        form=request.form if request.method == "POST" else {},
        next_url=next_url,
    )


@auth_bp.post("/logout")
@login_required
def logout_page():
    logout_user()
    session.clear()
    flash("You've been signed out. See you in the next commit.", "info")
    return redirect(url_for("pages.home"))


# ---------------------------------------------------------------------------
# REST API: /api/auth/*
# ---------------------------------------------------------------------------


@auth_bp.post("/api/auth/register")
def api_register():
    data, error_response = _request_data()
    if error_response:
        return error_response

    user, errors = _register_user(data)
    if errors:
        return jsonify(error="Please fix the highlighted fields.", errors=errors), 400

    login_user(user)
    return jsonify(user=user.to_dict(include_email=True)), 201


@auth_bp.post("/api/auth/login")
def api_login():
    data, error_response = _request_data()
    if error_response:
        return error_response

    identifier = data.get("identifier") or data.get("username") or data.get("email") or ""
    password = data.get("password") if isinstance(data.get("password"), str) else ""
    if not isinstance(identifier, str) or not identifier.strip() or not password:
        return (
            jsonify(
                error="Enter your username or email and your password.",
                errors={"form": "Enter your username or email and your password."},
            ),
            400,
        )

    user, errors = _authenticate(data)
    if user is None:
        return jsonify(error=errors["form"], errors=errors), 401

    remember = data.get("remember", False)
    login_user(user, remember=bool(remember) if isinstance(remember, bool) else False)
    return jsonify(user=user.to_dict(include_email=True))


@auth_bp.post("/api/auth/logout")
def api_logout():
    logout_user()
    session.clear()
    return jsonify(ok=True, message="Signed out.")


@auth_bp.get("/api/auth/me")
def api_me():
    if not current_user.is_authenticated:
        return jsonify(error="Authentication required."), 401
    return jsonify(user=current_user.to_dict(include_email=True))
