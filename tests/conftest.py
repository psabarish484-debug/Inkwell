"""Shared pytest fixtures for the NEXLOG test-suite."""

from __future__ import annotations

import pytest

from app import create_app
from app.extensions import db
from app.models import Post, User
from app.utils import unique_post_slug

DEFAULT_CONTENT = (
    "## Overview\n\n"
    "This is a detailed test post about building Flask applications with a clean "
    "architecture, a JSON API and a friendly reading experience for developers.\n\n"
    "- Session based authentication\n"
    "- Markdown rendering with syntax highlighting\n"
    "- Comments stored in SQLite\n"
)


@pytest.fixture()
def app(tmp_path):
    database_path = tmp_path / "nexlog-test.db"
    application = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "AUTO_INIT": False,
            "SECRET_KEY": "test-secret-key",
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + database_path.as_posix(),
        }
    )
    with application.app_context():
        db.create_all()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def make_user(app):
    def _make(
        username: str = "writer",
        password: str = "password123",
        email: str | None = None,
        display_name: str | None = None,
        bio: str = "Test writer bio.",
    ) -> User:
        user = User(
            username=username,
            display_name=display_name or username.replace("_", " ").title(),
            email=email or f"{username}@example.com",
            bio=bio,
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        return user

    return _make


@pytest.fixture()
def make_post(app):
    def _make(
        owner: User | None = None,
        title: str = "A Test Post About Flask",
        content: str | None = None,
        published: bool = True,
        slug: str | None = None,
        excerpt: str = "A short excerpt for the test post.",
        cover_image: str | None = None,
        tags: list | None = None,
    ) -> Post:
        if owner is None:
            owner = User.query.filter_by(username="writer").first()
        if owner is None:
            owner = User(
                username="writer",
                display_name="Writer",
                email="writer@example.com",
                bio="Default test writer.",
            )
            owner.set_password("password123")
            db.session.add(owner)
            db.session.flush()

        post = Post(
            title=title,
            slug=slug or unique_post_slug(title),
            excerpt=excerpt,
            content=content or DEFAULT_CONTENT,
            cover_image=cover_image,
            published=published,
            author=owner,
        )
        db.session.add(post)
        if tags:
            from app.utils import clean_tag_pairs, resolve_tags

            pairs, _ = clean_tag_pairs(tags)
            post.tags = resolve_tags(pairs or [])
        db.session.commit()
        return post

    return _make


@pytest.fixture()
def register_and_login(client):
    """Register through the JSON API and keep the session cookie."""

    def _register(username: str = "writer", password: str = "password123", email: str | None = None):
        response = client.post(
            "/api/auth/register",
            json={
                "username": username,
                "display_name": username.title(),
                "email": email or f"{username}@example.com",
                "password": password,
                "confirm_password": password,
            },
        )
        assert response.status_code == 201, response.get_json()
        return response.get_json()["user"]

    return _register


@pytest.fixture()
def login(client):
    def _login(identifier: str, password: str = "password123", **extra):
        payload = {"identifier": identifier, "password": password}
        payload.update(extra)
        return client.post("/api/auth/login", json=payload)

    return _login
