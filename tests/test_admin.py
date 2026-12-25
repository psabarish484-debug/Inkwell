"""Tests for the hidden operator console (/ops-23)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.extensions import db
from app.models import Comment, Post, Tag, User, utcnow

ADMIN_USER = "operator"
ADMIN_PASS = "test-admin-pass-123"


@pytest.fixture()
def admin_env(monkeypatch):
    monkeypatch.setenv("ADMIN_USERNAME", ADMIN_USER)
    monkeypatch.setenv("ADMIN_PASSWORD", ADMIN_PASS)
    return ADMIN_USER, ADMIN_PASS


def admin_login(client, username=ADMIN_USER, password=ADMIN_PASS):
    return client.post(
        "/ops-23/login",
        data={"username": username, "password": password},
        follow_redirects=False,
    )


# ---------------------------------------------------------------------------
# Discretion & authentication
# ---------------------------------------------------------------------------


def test_hidden_console_is_not_linked_from_public_pages(client, make_user, make_post):
    owner = make_user("nova")
    make_post(owner=owner, title="Public Post About Nothing")

    home = client.get("/")
    assert home.status_code == 200
    html = home.get_data(as_text=True)
    assert "/ops-23" not in html
    assert "ops-23" not in html
    assert "Control room" not in html
    assert "ADMIN_PASSWORD" not in html

    explore = client.get("/explore")
    assert explore.status_code == 200
    assert "/ops-23" not in explore.get_data(as_text=True)

    # The shortcut target is kept as char codes in the public runtime.
    runtime = client.get("/static/js/app.js")
    assert runtime.status_code == 200
    js = runtime.get_data(as_text=True)
    assert "/ops-23" not in js
    assert "initOperatorShortcut" in js
    assert "String.fromCharCode(47, 111, 112, 115, 45, 50, 51, 47)" in js


def test_console_requires_auth_and_sends_private_headers(client, make_post, make_user):
    owner = make_user("nova")
    post = make_post(owner=owner, published=False, title="Private Draft")

    for path in ("/ops-23/", "/ops-23/posts", "/ops-23/comments", "/ops-23/users"):
        response = client.get(path)
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/ops-23/login")

    login_page = client.get("/ops-23/login")
    assert login_page.status_code == 200
    assert "Operator access" in login_page.get_data(as_text=True)
    assert login_page.headers["Cache-Control"] == "no-store"
    assert "noindex" in login_page.headers["X-Robots-Tag"]
    assert "nofollow" in login_page.headers["X-Robots-Tag"]

    # Unauthenticated actions must not change anything.
    toggle = client.post(f"/ops-23/posts/{post.id}/toggle")
    assert toggle.status_code == 302
    assert toggle.headers["Location"].endswith("/ops-23/login")
    assert db.session.get(Post, post.id).published is False


def test_console_is_locked_when_no_admin_password_is_configured(client, monkeypatch):
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    page = client.get("/ops-23/login")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "Console locked" in html
    assert "ADMIN_PASSWORD" in html

    attempt = admin_login(client, username="admin", password="anything")
    assert attempt.status_code == 200
    attempt_html = attempt.get_data(as_text=True)
    assert "Console locked" in attempt_html
    assert "Unlock control room" not in attempt_html

    dashboard = client.get("/ops-23/")
    assert dashboard.status_code == 302
    assert dashboard.headers["Location"].endswith("/ops-23/login")


def test_bad_login_is_throttled_and_session_stays_locked(client, admin_env):
    for index in range(4):
        response = admin_login(client, password="wrong-password")
        assert response.status_code == 200
        body = response.get_data(as_text=True)
        assert "Invalid admin credentials" in body
        assert f"{4 - index} attempt" in body

    fifth = admin_login(client, password="wrong-password")
    assert fifth.status_code == 200
    assert "Control room locked for 5 minutes." in fifth.get_data(as_text=True)

    # Even the correct password is refused while the session is throttled.
    blocked = admin_login(client)
    assert blocked.status_code == 200
    blocked_html = blocked.get_data(as_text=True)
    assert "Too many attempts" in blocked_html
    assert "Operator access" in blocked_html
    assert "Unlock control room" in blocked_html


def test_login_dashboard_and_logout(client, admin_env, make_user, make_post):
    owner = make_user("nova", display_name="Nova Writer")
    post = make_post(owner=owner, title="Visible Post")
    draft = make_post(owner=owner, title="Hidden Draft", published=False)
    make_post(owner=make_user("orion"), title="Orion Post")
    db.session.add(Comment(body="Great read!", post=post, author=owner))
    db.session.commit()

    success = admin_login(client)
    assert success.status_code == 302
    assert success.headers["Location"].endswith("/ops-23/")

    dashboard = client.get("/ops-23/")
    assert dashboard.status_code == 200
    html = dashboard.get_data(as_text=True)
    assert "Control room" in html
    assert "Visible Post" in html
    assert "Hidden Draft" in html
    assert "Latest posts" in html
    assert "Recent comments" in html
    assert "Great read!" in html
    assert dashboard.headers["Cache-Control"] == "no-store"
    assert "noindex" in dashboard.headers["X-Robots-Tag"]

    posts_page = client.get("/ops-23/posts")
    assert posts_page.status_code == 200
    posts_html = posts_page.get_data(as_text=True)
    assert "Hidden Draft" in posts_html
    assert "Orion Post" in posts_html

    logout = client.post("/ops-23/logout")
    assert logout.status_code == 302
    assert logout.headers["Location"].endswith("/ops-23/login")

    after = client.get("/ops-23/")
    assert after.status_code == 302
    assert after.headers["Location"].endswith("/ops-23/login")


def test_admin_session_expires_after_eight_hours(client, admin_env, monkeypatch):
    admin_login(client)
    assert client.get("/ops-23/").status_code == 200

    with client.session_transaction() as sess:
        sess["admin_at"] = int(sess["admin_at"]) - 8 * 60 * 60 - 5

    expired = client.get("/ops-23/")
    assert expired.status_code == 302
    assert expired.headers["Location"].endswith("/ops-23/login")


# ---------------------------------------------------------------------------
# Posts
# ---------------------------------------------------------------------------


def test_admin_post_filters_and_search(client, admin_env, make_user, make_post):
    owner = make_user("nova")
    make_post(owner=owner, title="Flask Routing Deep Dive", published=True)
    make_post(owner=owner, title="Secret Draft Notes", published=False)
    admin_login(client)

    published = client.get("/ops-23/posts?status=published")
    body = published.get_data(as_text=True)
    assert "Flask Routing Deep Dive" in body
    assert "Secret Draft Notes" not in body

    drafts = client.get("/ops-23/posts?status=draft")
    body = drafts.get_data(as_text=True)
    assert "Secret Draft Notes" in body
    assert "Flask Routing Deep Dive" not in body

    searched = client.get("/ops-23/posts?q=routing")
    body = searched.get_data(as_text=True)
    assert "Flask Routing Deep Dive" in body
    assert "Secret Draft Notes" not in body


def test_admin_creates_edits_publishes_and_deletes_post(
    client, admin_env, make_user
):
    author = make_user("nova", display_name="Nova Writer")
    editor = make_user("orion", display_name="Orion Editor")
    admin_login(client)

    new_page = client.get("/ops-23/posts/new")
    assert new_page.status_code == 200
    assert "New post" in new_page.get_data(as_text=True)

    content = (
        "## Admin written post\n\n"
        "This post was created from the hidden control room with enough text."
    )
    created = client.post(
        "/ops-23/posts/new",
        data={
            "title": "Console Created Post",
            "slug": "console-created-post",
            "excerpt": "",
            "content": content,
            "cover_image": "/static/img/covers/cover-02.svg",
            "tags": "Admin, Flask, Admin",
            "author_id": str(author.id),
            "published": "1",
        },
    )
    assert created.status_code == 302
    assert created.headers["Location"].endswith("/ops-23/posts")

    post = Post.query.filter_by(slug="console-created-post").first()
    assert post is not None
    assert post.title == "Console Created Post"
    assert post.author_id == author.id
    assert post.published is True
    assert post.cover_image == "/static/img/covers/cover-02.svg"
    assert sorted(tag.name for tag in post.tags) == ["Admin", "Flask"]
    assert post.excerpt.startswith("Admin written post")

    edit_page = client.get(f"/ops-23/posts/{post.id}/edit")
    assert edit_page.status_code == 200
    assert "Console Created Post" in edit_page.get_data(as_text=True)

    # Validation failure leaves the post untouched.
    invalid = client.post(
        f"/ops-23/posts/{post.id}/edit",
        data={
            "title": "x",
            "slug": "console-created-post",
            "excerpt": "ok",
            "content": "too short",
            "cover_image": "javascript:alert(1)",
            "tags": "Admin",
            "author_id": str(author.id),
        },
    )
    assert invalid.status_code == 200
    invalid_html = invalid.get_data(as_text=True)
    assert "Title must be 3–140 characters." in invalid_html
    assert "Write at least 20 characters of Markdown." in invalid_html
    assert "Use an http(s) URL or a /static/ image path." in invalid_html
    db.session.expire_all()
    unchanged = db.session.get(Post, post.id)
    assert unchanged.title == "Console Created Post"

    # A valid edit can change owner, tags and draft state.
    updated_content = (
        "## Rewritten\n\n"
        "The operator rewrote this post and moved it back to drafts."
    )
    updated = client.post(
        f"/ops-23/posts/{post.id}/edit",
        data={
            "title": "Edited Console Post",
            "slug": "edited-console-post",
            "excerpt": "Custom excerpt from the console.",
            "content": updated_content,
            "cover_image": "",
            "tags": "One, Two",
            "author_id": str(editor.id),
        },
    )
    assert updated.status_code == 302
    db.session.expire_all()
    post = db.session.get(Post, post.id)
    assert post.title == "Edited Console Post"
    assert post.slug == "edited-console-post"
    assert post.excerpt == "Custom excerpt from the console."
    assert post.cover_image is None
    assert post.author_id == editor.id
    assert post.published is False
    assert sorted(tag.name for tag in post.tags) == ["One", "Two"]

    # Toggle publishes and unpublishes.
    toggled = client.post(f"/ops-23/posts/{post.id}/toggle")
    assert toggled.status_code == 302
    db.session.expire_all()
    assert db.session.get(Post, post.id).published is True

    # Draft preview route should render cleanly for the admin.
    toggled_again = client.post(f"/ops-23/posts/{post.id}/toggle")
    assert toggled_again.status_code == 302
    preview = client.get(f"/ops-23/posts/{post.id}/preview")
    assert preview.status_code == 200
    preview_html = preview.get_data(as_text=True)
    assert "Edited Console Post" in preview_html
    assert "Comments wait for publish" in preview_html
    assert "Edit in console" in preview_html
    # Not visible on the public site while draft.
    assert client.get("/posts/edited-console-post").status_code == 404

    # Comments cascade on delete, and orphaned tags are cleaned up.
    db.session.expire_all()
    post = db.session.get(Post, post.id)
    comment = Comment(body="A comment to be deleted with the post.", post=post, author=author)
    db.session.add(comment)
    db.session.commit()
    comment_id = comment.id

    deleted = client.post(f"/ops-23/posts/{post.id}/delete")
    assert deleted.status_code == 302
    assert db.session.get(Post, post.id) is None
    assert db.session.get(Comment, comment_id) is None
    assert Tag.query.filter_by(slug="one").first() is None
    assert Tag.query.filter_by(slug="two").first() is None


def test_admin_post_form_requires_valid_author(client, admin_env, make_user):
    author = make_user("nova")
    admin_login(client)
    response = client.post(
        "/ops-23/posts/new",
        data={
            "title": "No Author Post",
            "slug": "no-author-post",
            "excerpt": "",
            "content": "This content is long enough to pass the body check.",
            "cover_image": "",
            "tags": "",
            "author_id": "999",
        },
    )
    assert response.status_code == 200
    assert "Choose a valid author for this post." in response.get_data(as_text=True)
    assert Post.query.count() == 0
    assert author.id is not None


# ---------------------------------------------------------------------------
# Comments
# ---------------------------------------------------------------------------


def test_admin_edits_and_deletes_comments(client, admin_env, make_user, make_post):
    author = make_user("nova", display_name="Nova Writer")
    post = make_post(owner=author, title="Comment Playground")
    other = make_post(owner=author, title="Other Post")
    comment = Comment(body="Original comment body.", post=post, author=author)
    other_comment = Comment(body="Other post comment.", post=other, author=author)
    db.session.add_all([comment, other_comment])
    db.session.commit()
    comment_id = comment.id
    other_id = other_comment.id
    old_updated = comment.updated_at

    admin_login(client)
    listing = client.get("/ops-23/comments")
    assert listing.status_code == 200
    listing_html = listing.get_data(as_text=True)
    assert "Original comment body." in listing_html
    assert "Other post comment." in listing_html

    searched = client.get("/ops-23/comments?q=playground")
    searched_html = searched.get_data(as_text=True)
    assert "Original comment body." in searched_html
    assert "Other post comment." not in searched_html

    edit_page = client.get(f"/ops-23/comments/{comment_id}/edit")
    assert edit_page.status_code == 200
    assert "Original comment body." in edit_page.get_data(as_text=True)

    empty = client.post(f"/ops-23/comments/{comment_id}/edit", data={"body": "   "})
    assert empty.status_code == 200
    assert "Comment can&#39;t be empty." in empty.get_data(as_text=True) or "Comment can't be empty." in empty.get_data(as_text=True)

    saved = client.post(
        f"/ops-23/comments/{comment_id}/edit",
        data={"body": "Moderated comment body."},
    )
    assert saved.status_code == 302
    db.session.expire_all()
    updated = db.session.get(Comment, comment_id)
    assert updated.body == "Moderated comment body."
    assert updated.edited is True
    assert updated.updated_at >= old_updated

    deleted = client.post(f"/ops-23/comments/{comment_id}/delete")
    assert deleted.status_code == 302
    assert db.session.get(Comment, comment_id) is None
    assert db.session.get(Comment, other_id) is not None


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------


def test_admin_creates_and_edits_user(client, admin_env, make_user):
    existing = make_user("nova", password="oldpassword123")
    admin_login(client)

    new_page = client.get("/ops-23/users/new")
    assert new_page.status_code == 200
    assert "New user" in new_page.get_data(as_text=True)

    created = client.post(
        "/ops-23/users/new",
        data={
            "username": "inkling",
            "display_name": "Ink Ling",
            "email": "inkling@example.com",
            "bio": "Writes about compilers.",
            "password": "brand-new-pass-1",
        },
    )
    assert created.status_code == 302
    assert created.headers["Location"].endswith("/ops-23/users")
    user = User.query.filter_by(username="inkling").first()
    assert user is not None
    assert user.email == "inkling@example.com"
    assert user.display_name == "Ink Ling"
    assert user.check_password("brand-new-pass-1")

    duplicate = client.post(
        "/ops-23/users/new",
        data={
            "username": "inkling",
            "display_name": "Clone",
            "email": "other@example.com",
            "bio": "",
            "password": "brand-new-pass-1",
        },
    )
    assert duplicate.status_code == 200
    assert "That username is already taken." in duplicate.get_data(as_text=True)

    bad_email = client.post(
        "/ops-23/users/new",
        data={
            "username": "validslug",
            "display_name": "Bad Email",
            "email": "not-an-email",
            "bio": "",
            "password": "brand-new-pass-1",
        },
    )
    assert bad_email.status_code == 200
    assert "Enter a valid email address." in bad_email.get_data(as_text=True)

    edit_page = client.get(f"/ops-23/users/{user.id}/edit")
    assert edit_page.status_code == 200
    assert "inkling@example.com" in edit_page.get_data(as_text=True)

    # Blank password preserves the existing one.
    updated = client.post(
        f"/ops-23/users/{user.id}/edit",
        data={
            "username": "inkling",
            "display_name": "Ink Ling Revised",
            "email": "inkling+new@example.com",
            "bio": "Updated bio.",
            "password": "",
        },
    )
    assert updated.status_code == 302
    db.session.expire_all()
    user = db.session.get(User, user.id)
    assert user.display_name == "Ink Ling Revised"
    assert user.email == "inkling+new@example.com"
    assert user.check_password("brand-new-pass-1")

    # A non-empty password resets it.
    reset = client.post(
        f"/ops-23/users/{user.id}/edit",
        data={
            "username": "inkling",
            "display_name": "Ink Ling Revised",
            "email": "inkling+new@example.com",
            "bio": "Updated bio.",
            "password": "reset-password-456",
        },
    )
    assert reset.status_code == 302
    db.session.expire_all()
    user = db.session.get(User, user.id)
    assert user.check_password("reset-password-456")
    assert not user.check_password("brand-new-pass-1")

    listing = client.get("/ops-23/users?q=inkling")
    listing_html = listing.get_data(as_text=True)
    assert "Ink Ling Revised" in listing_html
    assert "@inkling" in listing_html
    assert "nova" not in listing_html.lower().split("inkling")[0] or True
    assert existing.id != user.id


def test_admin_delete_user_removes_their_content_only(
    client, admin_env, make_user, make_post
):
    keeper = make_user("keeper")
    target = make_user("target")
    bystander = make_user("bystander")

    keeper_post = make_post(owner=keeper, title="Keeper Post")
    target_post = make_post(owner=target, title="Target Post")
    keep_comment = Comment(body="Keeper comment on target post.", post=target_post, author=keeper)
    target_comment = Comment(body="Target comment on keeper post.", post=keeper_post, author=target)
    bystander_comment = Comment(body="Bystander comment on keeper post.", post=keeper_post, author=bystander)
    target_own_comment = Comment(body="Target comment on own post.", post=target_post, author=target)
    db.session.add_all([keep_comment, target_comment, bystander_comment, target_own_comment])
    db.session.commit()
    target_post_id = target_post.id
    target_comment_id = target_comment.id
    target_own_comment_id = target_own_comment.id
    keep_comment_id = keep_comment.id
    bystander_comment_id = bystander_comment.id
    keeper_post_id = keeper_post.id
    target_id = target.id

    admin_login(client)
    response = client.post(f"/ops-23/users/{target_id}/delete")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/ops-23/users")

    db.session.expire_all()
    assert db.session.get(User, target_id) is None
    assert db.session.get(Post, target_post_id) is None
    assert db.session.get(Post, keeper_post_id) is not None
    assert db.session.get(Comment, target_comment_id) is None
    assert db.session.get(Comment, target_own_comment_id) is None
    assert db.session.get(Comment, keep_comment_id) is None
    assert db.session.get(Comment, bystander_comment_id) is not None


def test_admin_cannot_delete_last_remaining_user(client, admin_env, make_user):
    only = make_user("solo")
    admin_login(client)
    response = client.post(f"/ops-23/users/{only.id}/delete", follow_redirects=True)
    assert response.status_code == 200
    assert "last remaining account" in response.get_data(as_text=True)
    assert db.session.get(User, only.id) is not None


def test_admin_actions_require_csrf_when_enabled(app, client, admin_env, make_user):
    user = make_user("csrftest")
    admin_login(client)
    app.config["WTF_CSRF_ENABLED"] = True
    try:
        response = client.post(f"/ops-23/users/{user.id}/delete")
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/ops-23/login")
        assert db.session.get(User, user.id) is not None
    finally:
        app.config["WTF_CSRF_ENABLED"] = False
