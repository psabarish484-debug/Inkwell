"""Posts REST API: CRUD, ownership, validation, drafts, sanitization and live data."""

from __future__ import annotations

from app.extensions import db
from app.models import Comment, Post, Tag

VALID_POST = {
    "title": "Designing a Clean Flask API",
    "content": "## Why an API\n\nA clean JSON API keeps the front-end honest and makes the platform pleasant to extend over time.\n",
    "tags": ["Python", "API Design"],
}


def test_list_posts_only_returns_published_and_omits_content(client, make_user, make_post):
    writer = make_user(username="ada")
    make_post(owner=writer, title="Published One", published=True, tags=["Python"])
    make_post(owner=writer, title="Secret Draft", published=False)
    make_post(owner=writer, title="Published Two", published=True)

    response = client.get("/api/posts")
    assert response.status_code == 200
    data = response.get_json()
    assert data["total"] == 2
    assert data["page"] == 1
    assert data["pages"] == 1
    assert data["has_next"] is False
    assert data["has_prev"] is False
    titles = [item["title"] for item in data["items"]]
    assert titles == ["Published Two", "Published One"]
    assert all("content" not in item for item in data["items"])
    assert data["items"][1]["tags_detail"] == [{"name": "Python", "slug": "python"}]


def test_list_posts_pagination_and_bounds(client, make_post, make_user):
    writer = make_user(username="ada")
    for index in range(7):
        make_post(owner=writer, title=f"Paged Post Number {index}")

    first = client.get("/api/posts?per_page=3").get_json()
    assert first["total"] == 7
    assert first["pages"] == 3
    assert len(first["items"]) == 3
    assert first["has_next"] is True
    assert first["has_prev"] is False

    second = client.get("/api/posts?per_page=3&page=2").get_json()
    assert second["page"] == 2
    assert second["has_prev"] is True
    assert len(second["items"]) == 3

    third = client.get("/api/posts?per_page=3&page=3").get_json()
    assert len(third["items"]) == 1
    assert third["has_next"] is False

    # per_page is clamped, bad page handled.
    clamped = client.get("/api/posts?per_page=999&page=0").get_json()
    assert clamped["per_page"] == 12
    assert clamped["page"] == 1


def test_list_posts_search_and_tag_filter(client, make_user, make_post):
    writer = make_user(username="ada")
    make_post(
        owner=writer,
        title="Postgres Indexing Notes",
        content="Deep dive into database indexes and query planning for large tables.",
        tags=["Databases", "Python"],
    )
    make_post(
        owner=writer,
        title="CSS Grid Patterns",
        content="A tour of layout grids and responsive design ideas for modern interfaces.",
        tags=["Frontend"],
    )

    by_query = client.get("/api/posts?q=index").get_json()
    assert [item["title"] for item in by_query["items"]] == ["Postgres Indexing Notes"]

    by_content = client.get("/api/posts?q=responsive").get_json()
    assert [item["title"] for item in by_content["items"]] == ["CSS Grid Patterns"]

    by_tag = client.get("/api/posts?tag=python").get_json()
    assert [item["title"] for item in by_tag["items"]] == ["Postgres Indexing Notes"]

    unknown_tag = client.get("/api/posts?tag=does-not-exist").get_json()
    assert unknown_tag["items"] == []
    assert unknown_tag["total"] == 0


def test_create_post_requires_login(client):
    response = client.post("/api/posts", json=VALID_POST)
    assert response.status_code == 401
    assert response.get_json()["error"] == "Authentication required. Log in and try again."
    assert Post.query.count() == 0


def test_create_post_validation_errors(client, register_and_login, make_user):
    register_and_login(username="ada")

    empty = client.post("/api/posts", json={})
    assert empty.status_code == 400
    errors = empty.get_json()["errors"]
    assert "title" in errors and "content" in errors
    assert empty.get_json()["error"] == "Please fix the highlighted fields."

    cases = [
        ({"title": "ab", "content": VALID_POST["content"]}, "title"),
        ({"title": "x" * 141, "content": VALID_POST["content"]}, "title"),
        ({"title": "Valid title", "content": "too short"}, "content"),
        ({"title": "Valid title", "content": "x" * 30001}, "content"),
        ({"title": "Valid title", "content": VALID_POST["content"], "excerpt": "y" * 281}, "excerpt"),
        ({"title": "Valid title", "content": VALID_POST["content"], "excerpt": 5}, "excerpt"),
        ({"title": "Valid title", "content": VALID_POST["content"], "published": "yes"}, "published"),
        ({"title": "Valid title", "content": VALID_POST["content"], "tags": ["a", "b", "c", "d", "e", "f"]}, "tags"),
        ({"title": "Valid title", "content": VALID_POST["content"], "tags": ["x" * 25]}, "tags"),
        ({"title": "Valid title", "content": VALID_POST["content"], "tags": [1, 2]}, "tags"),
        ({"title": "Valid title", "content": VALID_POST["content"], "tags": 42}, "tags"),
        ({"title": "Valid title", "content": VALID_POST["content"], "cover_image": "javascript:alert(1)"}, "cover_image"),
        ({"title": "Valid title", "content": VALID_POST["content"], "cover_image": "data:image/svg+xml;base64,xyz"}, "cover_image"),
        ({"title": "Valid title", "content": VALID_POST["content"], "cover_image": "ftp://example.com/a.png"}, "cover_image"),
        ({"title": "Valid title", "content": VALID_POST["content"], "cover_image": "/static/../secret.txt"}, "cover_image"),
        ({"title": "Valid title", "content": VALID_POST["content"], "cover_image": 123}, "cover_image"),
    ]
    for payload, field in cases:
        response = client.post("/api/posts", json=payload)
        assert response.status_code == 400, payload
        assert field in response.get_json()["errors"], (payload, response.get_json())

    # Malformed / non-object bodies are rejected cleanly.
    assert client.post("/api/posts", data="nope", content_type="text/plain").status_code == 400
    assert client.post("/api/posts", json=["not", "an", "object"]).status_code == 400
    assert Post.query.count() == 0


def test_create_post_success_generates_slug_excerpt_and_tags(client, register_and_login, app):
    user = register_and_login(username="ada")
    payload = {
        "title": "  Building   a Flask API!  ",
        "content": "\n## Intro\n\nThis is a long enough body that talks about **APIs**, tools and tests.\n\n- one\n- two\n",
        "tags": ["Python", " python ", "#API Design", "API-Design", "Databases"],
    }
    response = client.post("/api/posts", json=payload)
    assert response.status_code == 201
    post = response.get_json()["post"]

    assert post["title"] == "Building a Flask API!"
    assert post["slug"] == "building-a-flask-api"
    assert post["published"] is True
    assert post["views"] == 0
    assert post["excerpt"].startswith("Intro This is a long enough body")
    assert len(post["excerpt"]) <= 181
    assert "**" not in post["excerpt"]
    assert post["tags"] == ["Python", "API Design", "Databases"]
    assert [tag["slug"] for tag in post["tags_detail"]] == ["python", "api-design", "databases"]
    assert post["author"]["username"] == "ada"
    assert post["author"]["id"] == user["id"]
    assert post["content"].startswith("## Intro")
    assert post["reading_time"] >= 1

    # Same title twice -> unique slug.
    second = client.post("/api/posts", json={"title": payload["title"], "content": VALID_POST["content"]})
    assert second.status_code == 201
    assert second.get_json()["post"]["slug"] == "building-a-flask-api-2"

    # A previously used tag keeps one row and its original display name.
    third = client.post(
        "/api/posts",
        json={"title": "Another Python Post", "content": VALID_POST["content"], "tags": ["python", "API design"]},
    )
    assert third.status_code == 201
    assert third.get_json()["post"]["tags"] == ["Python", "API Design"]
    assert Tag.query.filter_by(slug="python").count() == 1
    assert Post.query.count() == 3


def test_create_post_accepts_safe_cover_urls_and_explicit_draft(client, register_and_login):
    register_and_login(username="ada")

    for cover in ("https://images.example.com/hero.jpg", "http://example.com/a.png", "/static/img/covers/cover-01.svg"):
        response = client.post(
            "/api/posts",
            json={"title": f"Cover {abs(hash(cover)) % 1000}", "content": VALID_POST["content"], "cover_image": cover},
        )
        assert response.status_code == 201, (cover, response.get_json())
        assert response.get_json()["post"]["cover_image"] == cover

    draft = client.post(
        "/api/posts",
        json={
            "title": "My Private Draft",
            "content": VALID_POST["content"],
            "published": False,
            "cover_image": "   ",
            "excerpt": "   ",
        },
    )
    assert draft.status_code == 201
    body = draft.get_json()["post"]
    assert body["published"] is False
    assert body["cover_image"] is None
    assert body["excerpt"]  # auto-generated even when blank input is given


def test_draft_visibility_and_view_counting(client, register_and_login, make_post, make_user):
    owner = make_user(username="owner_writer")
    other = make_user(username="other_writer")
    draft = make_post(owner=owner, title="Private Draft", published=False)

    # Anonymous visitors cannot see drafts anywhere.
    assert client.get(f"/api/posts/{draft.slug}").status_code == 404
    assert client.get("/api/posts").get_json()["total"] == 0

    # Another logged-in writer cannot see or edit it.
    register_and_login(username="intruder")
    assert client.get(f"/api/posts/{draft.slug}").status_code == 404
    assert client.patch(f"/api/posts/{draft.slug}", json={"title": "Hijacked title"}).status_code == 403
    assert client.delete(f"/api/posts/{draft.slug}").status_code == 403
    client.post("/api/auth/logout")

    # Owner does see the draft in detail and in their own list, without inflating views.
    login = client.post("/api/auth/login", json={"identifier": "owner_writer", "password": "password123"})
    assert login.status_code == 200
    mine = client.get("/api/posts/mine").get_json()["items"]
    assert [item["title"] for item in mine] == ["Private Draft"]
    fetched = client.get(f"/api/posts/{draft.slug}")
    assert fetched.status_code == 200
    fetched_post = fetched.get_json()["post"]
    assert fetched_post["published"] is False
    assert fetched_post["views"] == 0

    # API reads never inflate the view counter (views are counted on the HTML page).
    published = make_post(owner=owner, title="Public Post", published=True)
    for _ in range(2):
        read = client.get(f"/api/posts/{published.slug}")
        assert read.status_code == 200
        assert read.get_json()["post"]["views"] == 0
    client.post("/api/auth/logout")
    assert client.get(f"/api/posts/{published.slug}").get_json()["post"]["views"] == 0

    # Missing post and missing auth on "mine".
    assert client.get("/api/posts/no-such-post").status_code == 404
    assert client.get("/api/posts/no-such-post").get_json()["error"] == "Post not found."
    assert client.get("/api/posts/mine").status_code == 401


def test_update_post_owner_partial_and_validation(client, make_post, make_user, login):
    owner = make_user(username="owner_writer")
    make_user(username="other_writer")
    post = make_post(owner=owner, title="Original Title", published=True, tags=["Old"])
    slug = post.slug

    assert login("owner_writer").status_code == 200

    # Partial update keeps untouched fields and replaces tags when supplied.
    response = client.patch(
        f"/api/posts/{slug}",
        json={"title": "  Updated   Title  ", "tags": ["Python", "Flask"], "published": False},
    )
    assert response.status_code == 200
    updated = response.get_json()["post"]
    assert updated["title"] == "Updated Title"
    assert updated["slug"] == slug  # slugs stay stable for shared links
    assert updated["tags"] == ["Python", "Flask"]
    assert updated["published"] is False
    assert updated["excerpt"] == post.excerpt

    # Clearing the excerpt regenerates it from the existing content.
    regen = client.patch(f"/api/posts/{slug}", json={"excerpt": "  "})
    assert regen.status_code == 200
    assert regen.get_json()["post"]["excerpt"] == post.excerpt

    # Validation failures leave the row untouched.
    bad = client.patch(f"/api/posts/{slug}", json={"title": "x"})
    assert bad.status_code == 400
    assert bad.get_json()["errors"]["title"]
    db.session.expire_all()
    assert db.session.get(Post, post.id).title == "Updated Title"

    empty = client.patch(f"/api/posts/{slug}", json={})
    assert empty.status_code == 400
    assert "No valid fields" in empty.get_json()["errors"]["form"]

    missing = client.patch("/api/posts/does-not-exist", json={"title": "Valid Title"})
    assert missing.status_code == 404

    client.post("/api/auth/logout")
    assert client.patch(f"/api/posts/{slug}", json={"title": "Valid Title"}).status_code == 401

    # Non-owner is forbidden.
    client.post("/api/auth/logout")
    assert login("other_writer").status_code == 200
    forbidden = client.patch(f"/api/posts/{slug}", json={"title": "Valid Title"})
    assert forbidden.status_code == 403
    assert "author" in forbidden.get_json()["error"].lower()


def test_delete_post_owner_cascades_comments(client, register_and_login, make_user, app):
    owner = make_user(username="owner_writer")
    author = register_and_login(username="commenter")
    post = Post(
        title="Soon Deleted",
        slug="soon-deleted",
        excerpt="Short excerpt.",
        content=VALID_POST["content"],
        published=True,
        author_id=owner.id,
    )
    db.session.add(post)
    db.session.commit()
    comment = client.post(f"/api/posts/{post.slug}/comments", json={"body": "Nice write-up!"})
    assert comment.status_code == 201
    assert comment.get_json()["comment"]["author"]["id"] == author["id"]
    slug = post.slug
    post_id = post.id

    # Commenter is not the post owner.
    assert client.delete(f"/api/posts/{slug}").status_code == 403
    assert client.delete("/api/posts/missing-post").status_code == 404

    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"identifier": "owner_writer", "password": "password123"})
    response = client.delete(f"/api/posts/{slug}")
    assert response.status_code == 200
    assert response.get_json() == {"ok": True, "message": "Post deleted."}
    db.session.expire_all()
    assert db.session.get(Post, post_id) is None
    assert Comment.query.count() == 0
    assert client.get(f"/api/posts/{slug}").status_code == 404

    client.post("/api/auth/logout")
    assert client.delete(f"/api/posts/{slug}").status_code == 401


def test_markdown_preview_requires_auth_sanitizes_and_highlights(client, register_and_login):
    payload = {"content": "## Heading\n\nHello **world**\n\n```python\nprint('hi')\n```"}
    assert client.post("/api/markdown", json=payload).status_code == 401

    register_and_login(username="ada")
    response = client.post("/api/markdown", json=payload)
    assert response.status_code == 200
    html = response.get_json()["html"]
    assert "<h2" in html and "Heading" in html
    assert "<strong>world</strong>" in html
    assert 'class="highlight"' in html
    assert "<table" not in html

    table = client.post("/api/markdown", json={"content": "| A | B |\n| - | - |\n| 1 | 2 |"})
    assert '<div class="table-scroll"><table>' in table.get_json()["html"]

    xss = client.post(
        "/api/markdown",
        json={
            "content": (
                "Safe **text**\n\n<script>alert('xss')</script>\n\n"
                "<img src=x onerror=alert(1)>\n\n[bad](javascript:alert(1))\n\n"
                "<a href=\"https://example.com\" onclick=\"steal()\">ok</a>"
            )
        },
    )
    html = xss.get_json()["html"]
    assert "<script" not in html.lower()
    assert "onerror" not in html.lower()
    assert "onclick" not in html.lower()
    assert "javascript:" not in html.lower()
    assert "<strong>text</strong>" in html
    assert "Safe" in html

    assert client.post("/api/markdown", json={"content": 123}).status_code == 400
    assert client.post("/api/markdown", json={"content": "x" * 30001}).status_code == 400
    assert client.post("/api/markdown", data="nope", content_type="text/plain").status_code == 400


def test_activity_stream_mixes_posts_and_comments_and_hides_drafts(client, make_user, make_post):
    writer = make_user(username="ada")
    make_user(username="grace")
    first = make_post(owner=writer, title="First Published", published=True)
    second = make_post(owner=writer, title="Second Published", published=True)
    make_post(owner=writer, title="Hidden Draft", published=False)

    login = client.post("/api/auth/login", json={"identifier": "grace", "password": "password123"})
    assert login.status_code == 200
    comment = client.post(
        f"/api/posts/{first.slug}/comments",
        json={"body": "This is a really useful explanation, thanks for sharing it. " + "x" * 120},
    )
    assert comment.status_code == 201
    client.post("/api/auth/logout")

    response = client.get("/api/activity?limit=8")
    assert response.status_code == 200
    data = response.get_json()
    assert "generated_at" in data
    items = data["items"]
    assert len(items) == 3

    types = [item["type"] for item in items]
    assert types.count("comment") == 1
    assert types.count("post") == 2

    comment_item = next(item for item in items if item["type"] == "comment")
    assert set(comment_item) == {"id", "type", "actor", "message", "target", "slug", "snippet", "timestamp"}
    assert comment_item["id"].startswith("comment-")
    assert comment_item["actor"]["username"] == "grace"
    assert comment_item["actor"]["initials"] == "GR"
    assert "email" not in comment_item["actor"]
    assert comment_item["message"] == "joined the discussion on"
    assert comment_item["target"] == "First Published"
    assert comment_item["slug"] == first.slug
    assert comment_item["snippet"].endswith("…")
    assert 84 <= len(comment_item["snippet"]) <= 96
    assert comment_item["timestamp"].endswith("Z")

    post_items = [item for item in items if item["type"] == "post"]
    assert {item["target"] for item in post_items} == {"First Published", "Second Published"}
    for item in post_items:
        assert "snippet" not in item
        assert item["message"] == "published a new post"
        assert item["actor"]["username"] == "ada"
        assert item["slug"] in {first.slug, second.slug}

    # Limit is clamped and drafts never appear.
    limited = client.get("/api/activity?limit=1").get_json()["items"]
    assert len(limited) == 1
    big = client.get("/api/activity?limit=999").get_json()["items"]
    assert all(item["target"] != "Hidden Draft" for item in big)
    assert all(not item["slug"].startswith("hidden-draft") for item in big)


def test_stats_endpoint_reflects_public_content_only(client, make_user, make_post, app):
    writer = make_user(username="ada")
    reader = make_user(username="grace")
    published = make_post(owner=writer, title="Public One", published=True, tags=["Python"])
    make_post(owner=writer, title="Public Two", published=True, tags=["Python", "Web"])
    make_post(owner=writer, title="Private Draft", published=False, tags=["Secret"])

    login = client.post("/api/auth/login", json={"identifier": "grace", "password": "password123"})
    assert login.status_code == 200
    assert client.post(f"/api/posts/{published.slug}/comments", json={"body": "Public comment"}).status_code == 201
    draft = Post.query.filter_by(published=False).first()
    # Comments cannot be created on drafts, so inject one directly to prove stats ignore it.
    db.session.add(Comment(body="Hidden comment", post=draft, author_id=reader.id))
    db.session.commit()
    client.post("/api/auth/logout")

    data = client.get("/api/stats").get_json()
    assert data["posts"] == 2
    assert data["comments"] == 1
    assert data["writers"] == 2
    assert data["views"] == 0
    assert data["tags"] == 3  # Python, Web, Secret (all Tag rows)
    assert data["generated_at"].endswith("Z")


def test_unknown_api_routes_return_json_errors(client):
    response = client.get("/api/definitely-not-a-route")
    assert response.status_code == 404
    assert response.is_json
    assert response.get_json()["code"] == 404
    assert response.headers["Cache-Control"] == "no-store"
