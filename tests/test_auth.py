"""Authentication: HTML forms, JSON endpoints, sessions and CSRF."""

from __future__ import annotations

import re

from app.extensions import db
from app.models import User


def test_register_form_creates_session(client, app):
    response = client.post(
        "/register",
        data={
            "username": "nova_lin",
            "display_name": "Nova Lin",
            "email": "nova@example.com",
            "password": "correct-horse",
            "confirm_password": "correct-horse",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Welcome to NEXLOG, Nova Lin" in response.data
    assert b"COMMAND CENTER" in response.data

    user = User.query.filter_by(username="nova_lin").first()
    assert user is not None
    assert user.email == "nova@example.com"
    assert user.password_hash != "correct-horse"

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.get_json()["user"]["username"] == "nova_lin"


def test_register_form_validation_errors(client, app):
    response = client.post(
        "/register",
        data={
            "username": "ab",
            "email": "not-an-email",
            "password": "short",
            "confirm_password": "different",
        },
    )
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "3–24 letters, numbers or underscores" in body
    assert "Enter a valid email address" in body
    assert "at least 8 characters" in body
    assert "Passwords don&#39;t match" in body or "Passwords don't match" in body
    assert User.query.count() == 0


def test_register_form_rejects_duplicate_username(client, make_user):
    make_user(username="taken", email="taken@example.com")
    response = client.post(
        "/register",
        data={
            "username": "Taken",
            "email": "other@example.com",
            "password": "password123",
            "confirm_password": "password123",
        },
    )
    assert response.status_code == 200
    assert b"That username is already taken" in response.data


def test_login_and_logout_flow(client, make_user):
    make_user(username="writer", email="writer@example.com")

    bad = client.post("/login", data={"identifier": "writer", "password": "wrong-password"})
    assert bad.status_code == 200
    assert b"Invalid username/email or password" in bad.data

    ok = client.post(
        "/login",
        data={"identifier": "WRITER@example.com", "password": "password123", "remember": "on"},
        follow_redirects=False,
    )
    assert ok.status_code == 302
    assert ok.headers["Location"].endswith("/dashboard")
    assert "nexlog_remember" in ok.headers.get("Set-Cookie", "") or "nexlog_remember" in "".join(
        value for key, value in ok.headers if key == "Set-Cookie"
    )

    dashboard = client.get("/dashboard")
    assert dashboard.status_code == 200
    assert b"Welcome back" in dashboard.data

    out = client.post("/logout", follow_redirects=True)
    assert out.status_code == 200
    assert b"You&#39;ve been signed out" in out.data or b"You've been signed out" in out.data
    assert client.get("/api/auth/me").status_code == 401


def test_login_next_redirect_only_allows_local_paths(client, make_user):
    make_user(username="writer")

    unsafe = client.post(
        "/login",
        data={"identifier": "writer", "password": "password123", "next": "//evil.example/steal"},
    )
    assert unsafe.status_code == 302
    assert unsafe.headers["Location"].endswith("/dashboard")

    client.post("/logout")
    safe = client.post(
        "/login",
        data={"identifier": "writer", "password": "password123", "next": "/write"},
    )
    assert safe.status_code == 302
    assert safe.headers["Location"].endswith("/write")


def test_api_login_username_or_email(client, make_user):
    make_user(username="orion", email="orion@example.com")

    wrong = client.post("/api/auth/login", json={"identifier": "orion", "password": "nope-nope"})
    assert wrong.status_code == 401
    assert "Invalid" in wrong.get_json()["error"]

    missing = client.post("/api/auth/login", json={"identifier": "", "password": ""})
    assert missing.status_code == 400

    ok = client.post("/api/auth/login", json={"identifier": "orion@example.com", "password": "password123"})
    assert ok.status_code == 200
    payload = ok.get_json()
    assert payload["user"]["username"] == "orion"
    assert payload["user"]["email"] == "orion@example.com"

    assert client.get("/api/auth/me").status_code == 200

    out = client.post("/api/auth/logout")
    assert out.status_code == 200
    assert out.get_json()["ok"] is True
    assert client.get("/api/auth/me").status_code == 401


def test_api_register_validation_and_success(client, app):
    cases = [
        ({"username": "x", "email": "a@example.com", "password": "password123", "confirm_password": "password123"}, "username"),
        ({"username": "valid_name", "email": "bad", "password": "password123", "confirm_password": "password123"}, "email"),
        ({"username": "valid_name", "email": "v@example.com", "password": "short", "confirm_password": "short"}, "password"),
        ({"username": "valid_name", "email": "v@example.com", "password": "password123", "confirm_password": "password999"}, "confirm_password"),
    ]
    for payload, field in cases:
        response = client.post("/api/auth/register", json=payload)
        assert response.status_code == 400, payload
        assert field in response.get_json()["errors"]

    bad_json = client.post("/api/auth/register", data="not json", content_type="text/plain")
    assert bad_json.status_code == 400

    created = client.post(
        "/api/auth/register",
        json={
            "username": "fresh_dev",
            "email": "Fresh@Example.com",
            "password": "password123",
            "confirm_password": "password123",
        },
    )
    assert created.status_code == 201
    body = created.get_json()["user"]
    assert body["username"] == "fresh_dev"
    assert body["display_name"] == "fresh_dev"
    assert body["email"] == "fresh@example.com"

    duplicate = client.post(
        "/api/auth/register",
        json={
            "username": "fresh_dev",
            "email": "another@example.com",
            "password": "password123",
            "confirm_password": "password123",
        },
    )
    assert duplicate.status_code == 400
    assert "already taken" in duplicate.get_json()["errors"]["username"]
    assert User.query.count() == 1


def test_api_login_validation_errors(client, app):
    assert client.post("/api/auth/login", json={"identifier": "ghost", "password": "password123"}).status_code == 401
    assert client.post("/api/auth/login", data="nope", content_type="text/plain").status_code == 400

    client.post(
        "/api/auth/register",
        json={
            "username": "ghost",
            "email": "ghost@example.com",
            "password": "password123",
            "confirm_password": "password123",
        },
    )
    # Already authenticated: logging in again just switches identity.
    second = client.post("/api/auth/login", json={"identifier": "ghost", "password": "password123"})
    assert second.status_code == 200


def test_csrf_protection_on_api_and_forms(client, make_user, app):
    make_user(username="writer")
    app.config["WTF_CSRF_ENABLED"] = True
    try:
        page = client.get("/login")
        assert page.status_code == 200
        match = re.search(r'<meta name="csrf-token" content="([^"]+)"', page.get_data(as_text=True))
        assert match, "CSRF meta tag missing from the login page"
        token = match.group(1)

        blocked = client.post("/api/auth/login", json={"identifier": "writer", "password": "password123"})
        assert blocked.status_code == 400
        assert "security token" in blocked.get_json()["error"].lower()

        form_blocked = client.post("/login", data={"identifier": "writer", "password": "password123"})
        assert form_blocked.status_code == 302  # redirected home with an "expired" flash

        allowed = client.post(
            "/api/auth/login",
            json={"identifier": "writer", "password": "password123"},
            headers={"X-CSRFToken": token},
        )
        assert allowed.status_code == 200
        assert allowed.get_json()["user"]["username"] == "writer"

        # Write endpoints are protected too.
        create = client.post("/api/posts", json={"title": "No token", "content": "x" * 40})
        assert create.status_code == 400

        created = client.post(
            "/api/posts",
            json={
                "title": "With a token",
                "content": "A perfectly valid piece of content for CSRF testing.",
                "tags": ["Python"],
                "published": True,
            },
            headers={"X-CSRFToken": token},
        )
        assert created.status_code == 201
    finally:
        app.config["WTF_CSRF_ENABLED"] = False


def test_password_is_hashed_and_session_cookie_is_httponly(client, app, make_user):
    user = make_user(username="secure_user")
    assert user.password_hash.startswith("scrypt:") or user.password_hash.startswith("pbkdf2:")
    assert user.check_password("password123")
    assert not user.check_password("wrong")

    response = client.post("/api/auth/login", json={"identifier": "secure_user", "password": "password123"})
    assert response.status_code == 200
    cookies = [value for key, value in response.headers if key == "Set-Cookie"]
    session_cookie = next(c for c in cookies if c.startswith("nexlog_session="))
    assert "HttpOnly" in session_cookie
    assert "SameSite=Lax" in session_cookie

    db.session.expire_all()
    assert User.query.filter_by(username="secure_user").count() == 1
