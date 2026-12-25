"""Comments REST API: listing, creating, editing, deleting and permissions."""

from __future__ import annotations

from app.extensions import db
from app.models import Comment, Post


def test_list_comments_is_public_and_ordered(client, make_user, make_post, login):
    make_user(username="ada")
    make_user(username="grace")
    post = make_post(owner=None, title="Discussion Post", published=True)

    assert login("ada").status_code == 200
    first = client.post(f"/api/posts/{post.slug}/comments", json={"body": "First thought."})
    assert first.status_code == 201
    client.post("/api/auth/logout")

    assert login("grace").status_code == 200
    second = client.post(f"/api/posts/{post.slug}/comments", json={"body": "  Second thought.  "})
    assert second.status_code == 201
    client.post("/api/auth/logout")

    response = client.get(f"/api/posts/{post.slug}/comments")
    assert response.status_code == 200
    data = response.get_json()
    assert data["total"] == 2
    bodies = [item["body"] for item in data["items"]]
    assert bodies == ["First thought.", "Second thought."]
    assert data["items"][0]["author"]["username"] == "ada"
    assert data["items"][1]["author"]["username"] == "grace"
    assert set(data["items"][0]) == {
        "id",
        "body",
        "post_id",
        "author",
        "created_at",
        "updated_at",
        "edited",
    }
    assert data["items"][0]["edited"] is False
    assert "email" not in data["items"][0]["author"]
    assert data["items"][0]["author"]["initials"] == "AD"
    assert data["items"][0]["author"]["avatar_class"].startswith("avatar--c")


def test_comments_on_missing_or_draft_posts(client, make_user, make_post, login):
    owner = make_user(username="ada")
    make_user(username="grace")
    draft = make_post(owner=owner, title="Draft With No Comments", published=False)

    assert client.get("/api/posts/missing/comments").status_code == 404
    assert client.get(f"/api/posts/{draft.slug}/comments").status_code == 404

    # Creating on a missing post is a 404, and requires login first.
    assert client.post("/api/posts/missing/comments", json={"body": "Hello"}).status_code == 401

    # Another user cannot see or comment on someone else's draft.
    assert login("grace").status_code == 200
    assert client.get(f"/api/posts/{draft.slug}/comments").status_code == 404
    hidden = client.post(f"/api/posts/{draft.slug}/comments", json={"body": "Sneaky comment"})
    assert hidden.status_code == 404
    client.post("/api/auth/logout")

    # The owner can read the (empty) list but cannot comment until published.
    assert login("ada").status_code == 200
    listed = client.get(f"/api/posts/{draft.slug}/comments")
    assert listed.status_code == 200
    assert listed.get_json() == {"items": [], "total": 0}
    paused = client.post(f"/api/posts/{draft.slug}/comments", json={"body": "Talking to myself"})
    assert paused.status_code == 400
    assert "published" in paused.get_json()["error"].lower()
    assert Comment.query.count() == 0

    # Publishing the draft opens comments.
    published = client.patch(f"/api/posts/{draft.slug}", json={"published": True})
    assert published.status_code == 200
    now_open = client.post(f"/api/posts/{draft.slug}/comments", json={"body": "Now I can comment."})
    assert now_open.status_code == 201


def test_create_comment_validation(client, make_user, make_post, login):
    make_user(username="ada")
    post = make_post(owner=None, title="Validation Post", published=True)
    assert login("ada").status_code == 200

    for payload in ({}, {"body": ""}, {"body": "   \n\t  "}, {"body": 123}, {"body": ["hi"]}):
        response = client.post(f"/api/posts/{post.slug}/comments", json=payload)
        assert response.status_code == 400, payload
        assert "body" in response.get_json()["errors"]
        assert response.get_json()["error"]

    too_long = client.post(f"/api/posts/{post.slug}/comments", json={"body": "x" * 2001})
    assert too_long.status_code == 400
    assert "2,000" in too_long.get_json()["error"]
    assert Comment.query.count() == 0

    malformed = client.post(f"/api/posts/{post.slug}/comments", data="not json", content_type="text/plain")
    assert malformed.status_code == 400

    # Exactly 2000 characters is allowed.
    ok = client.post(f"/api/posts/{post.slug}/comments", json={"body": "x" * 2000})
    assert ok.status_code == 201
    assert len(ok.get_json()["comment"]["body"]) == 2000

    missing = client.post("/api/posts/no-such-post/comments", json={"body": "Hello"})
    assert missing.status_code == 404


def test_comment_body_is_returned_as_plain_text_not_html(client, make_user, make_post, login):
    make_user(username="ada")
    post = make_post(owner=None, title="XSS Comment Post", published=True)
    assert login("ada").status_code == 200
    payload = "<img src=x onerror=alert(1)> & <script>alert('x')</script>"
    response = client.post(f"/api/posts/{post.slug}/comments", json={"body": payload})
    assert response.status_code == 201
    assert response.get_json()["comment"]["body"] == payload
    # JSON is served with a non-sniffable JSON content type; the front-end
    # renders bodies with textContent, never innerHTML.
    assert response.mimetype == "application/json"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Cache-Control"] == "no-store"


def test_edit_comment_only_by_owner_and_marks_edited(client, make_user, make_post, login):
    make_user(username="ada")
    make_user(username="grace")
    post = make_post(owner=None, title="Editable Comments", published=True)

    assert login("ada").status_code == 200
    created = client.post(f"/api/posts/{post.slug}/comments", json={"body": "Original body."}).get_json()["comment"]
    comment_id = created["id"]
    assert created["edited"] is False

    updated = client.patch(f"/api/comments/{comment_id}", json={"body": "  Updated body.  "})
    assert updated.status_code == 200
    body = updated.get_json()["comment"]
    assert body["body"] == "Updated body."
    assert body["edited"] is True
    assert body["id"] == comment_id

    # A second edit keeps edited = True and updates content.
    again = client.patch(f"/api/comments/{comment_id}", json={"body": "Third version."})
    assert again.status_code == 200
    assert again.get_json()["comment"]["edited"] is True

    for payload in ({}, {"body": ""}, {"body": "   "}, {"body": "y" * 2001}, {"body": None}):
        bad = client.patch(f"/api/comments/{comment_id}", json=payload)
        assert bad.status_code == 400, payload
        assert "body" in bad.get_json()["errors"]
    db.session.expire_all()
    assert db.session.get(Comment, comment_id).body == "Third version."

    assert client.patch("/api/comments/99999", json={"body": "Valid body"}).status_code == 404
    client.post("/api/auth/logout")

    assert login("grace").status_code == 200
    forbidden = client.patch(f"/api/comments/{comment_id}", json={"body": "Not mine."})
    assert forbidden.status_code == 403
    assert "your own" in forbidden.get_json()["error"].lower()
    client.post("/api/auth/logout")

    assert client.patch(f"/api/comments/{comment_id}", json={"body": "Anonymous edit"}).status_code == 401


def test_delete_comment_permissions_and_cascade(client, make_user, make_post, login):
    owner = make_user(username="ada")
    make_user(username="grace")
    post = make_post(owner=owner, title="Deletable Comments", published=True)

    assert login("grace").status_code == 200
    created = client.post(f"/api/posts/{post.slug}/comments", json={"body": "Will be deleted."}).get_json()["comment"]
    comment_id = created["id"]

    # The post author cannot delete someone else's comment through the API.
    client.post("/api/auth/logout")
    assert login("ada").status_code == 200
    forbidden = client.delete(f"/api/comments/{comment_id}")
    assert forbidden.status_code == 403
    assert "your own" in forbidden.get_json()["error"].lower()
    assert db.session.get(Comment, comment_id) is not None

    client.post("/api/auth/logout")
    assert login("grace").status_code == 200
    deleted = client.delete(f"/api/comments/{comment_id}")
    assert deleted.status_code == 200
    assert deleted.get_json() == {"ok": True, "message": "Comment deleted."}
    db.session.expire_all()
    assert db.session.get(Comment, comment_id) is None
    assert client.get(f"/api/posts/{post.slug}/comments").get_json() == {"items": [], "total": 0}

    assert client.delete("/api/comments/99999").status_code == 404
    client.post("/api/auth/logout")
    assert client.delete(f"/api/comments/{comment_id}").status_code == 401


def test_post_deletion_removes_its_comments(client, make_user, make_post, login):
    owner = make_user(username="ada")
    make_user(username="grace")
    post = make_post(owner=owner, title="Post With Comments", published=True)

    assert login("grace").status_code == 200
    client.post(f"/api/posts/{post.slug}/comments", json={"body": "Comment one."})
    client.post(f"/api/posts/{post.slug}/comments", json={"body": "Comment two."})
    client.post("/api/auth/logout")

    assert Comment.query.filter_by(post_id=post.id).count() == 2
    assert login("ada").status_code == 200
    assert client.delete(f"/api/posts/{post.slug}").status_code == 200
    db.session.expire_all()
    assert db.session.get(Post, post.id) is None
    assert Comment.query.filter_by(post_id=post.id).count() == 0
